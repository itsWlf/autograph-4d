"""Parenting of layers, shared by the Outliner and the Attributes panel.

Two things are kept apart:

- The **real parent**: a parent modifier (class by the pair, ``PARENT_MODS``) on the
  transform the child uses, whose ``parent`` Param is linked (setDriverParam) to the
  transform the other layer uses. That is what
  Autograph renders and what its own Timeline shows.
- The **place in the tree** (the Outliner's rows): normally the real parent. A layer keeps a
  place of its own in ``PLACES`` when it has **Reset Parent** ticked in Attributes (it then
  follows no layer, or the layer chosen as its New Parent, and stays where it was put in the
  tree, for order's sake), and when it cannot be parented to where it was put (a layer without
  a transform, such as a material, or any layer put below one).

Reset Parent is a tick the user sets and clears (``RESET``): nothing here clears it as a side
effect, not even a New Parent that is the tree parent again.

``PLACES``, ``RESET``, ``INHERIT`` and ``UNLINKED`` belong to the project: the Outliner and the
Attributes panel both save them in the project file (``save`` / ``load``), so they are kept
whichever of the two is open.

Parenting and un-parenting keep the layer where it is on screen: its own position, rotation
and scale take up the difference (``set_parent``). That works for layers without keyframes or
generators on those values, and for 3D layers that are only turned around z; the others jump,
as with a plain link.

**2D and 3D.** A 2D layer switched to 3D uses its
``transform3D`` instead of its ``transform``. The link always sits on the transform the child
uses, with the modifier class for the pair (``PARENT_MODS``), and points at the transform the
parent uses. What Autograph does, and what crashes it:

- When the *parent* is switched, Autograph replaces the children's modifiers itself (also the
  ones on ``transform3D``) and rewrites each child's own values as if it had just been
  parented from nowhere, so the child jumps. It does so some time later (seen: at once, and
  more than half a second later), so nothing here waits a fixed time for it: the rebuild is
  over when the child's link points at the transform its parent uses now (``_current``).
  ``sync_dimensions`` then puts the children's own values back and holds them for a second.
  A child switched before its link was rebuilt got a second link from the late rebuild, on
  the transform it had just left, and Autograph crashed on the parent's next switch.
- When the *child* is switched, Autograph leaves its link on the transform it no longer uses.
  Removing a parent modifier that sat on ``transform`` while the layer went to 3D crashes
  Autograph, and so does Autograph's own replacing of it when the parent is switched later.
  It can be removed once the layer is 2D again and a turn of the event loop has passed.
  So a switch made here takes the link off first, switches, and links again on the other
  transform, in one call (``_switch_one``); a switch made in the Timeline is repaired by
  switching back and doing just that (``_heal``).
- A parent modifier is only ever removed from the transform in use, and not in the turn of a
  switch (what is in the way then is cut and removed later, ``_DEAD``).

A layer that was put below another in the tree but could not be linked keeps its place
(``UNLINKED``); the Outliner shows its number in red (``unlinked``).
"""
import math
import time
import traceback

import Autograph

from ap_log import log

INV = Autograph.KeyFrame.InvalidTime
PARENT_MODS = {      # (child transform class, parent transform class) -> modifier class
    ("Transform2DParam", "Transform2DParam"): "Autograph.ParentTransform2DModifier",
    ("Transform2DParam", "Transform3DParam"): "Autograph.ParentTransform3DTo2DModifier",
    ("Transform3DParam", "Transform2DParam"): "Autograph.ParentTransform2DTo3DModifier",
    ("Transform3DParam", "Transform3DParam"): "Autograph.ParentTransform3DModifier",
}

# composition unique name -> {layer unique name: unique name of its parent in the tree, "" for
# the top level}. Listed: layers with Reset Parent, and layers placed where they cannot be
# parented (below a material, or materials themselves), or could not be linked (UNLINKED).
PLACES = {}
# composition unique name -> set of layer unique names with Reset Parent ticked
RESET = {}
# composition unique name -> set of layer unique names with Inherit Dimension on (default off)
INHERIT = {}
# composition unique name -> set of layer unique names placed in the tree (PLACES) below a
# layer they could not be linked to: the Outliner's red number
UNLINKED = {}
_SEEN = {}          # (composition, layer) -> ((parent name, parent 3D), since, changed) at the last
#                     sync_dimensions; a key (composition, layer, "now") means "apply once, without
#                     waiting for a change" (set_inherit)
PENDING = {}        # layer unique name -> time until which a staged switch of it is running
_GEN = [0]          # grows when the project closes: a staged switch still waiting then does nothing
_ASK = object()     # "read the real parent yourself"
_STALE = {}         # (composition, layer) -> name of the parent of a link left on the unused transform
_DIM = {}           # (composition, layer) -> 3D? at the last sync_dimensions
_OWN = {}           # (composition, layer) -> [parent name, parent 3D, own 3D, own values, rebuild seen
#                     at (or None)], plus a 6th entry, the time the link vanished, while Autograph
#                     is rebuilding the link (_watch, _unsettled)
_TOUCHED = {}       # layer unique name -> time of its last 2D / 3D switch (ours, or one seen)
_LINKED_AT = {}     # layer unique name -> time of the last link made here
_HEALED = {}        # layer unique name -> time of the last repair after a Timeline switch
_WANT = {}          # (composition, layer) -> the dimension a switch that is still waiting will set
_DEAD = []          # [layer, modifier, time]: links cut in the turn of a switch, to remove later
_U = [960.0]        # composition pixels per unit of a 3D position: half the composition's width
SETTLED = 0.35      # s after a switch before a parent modifier may be removed
HEAL_EVERY = 10.0   # s: a layer is repaired on its own at most this often (an undo would fight it)
SETTLE = 0.4        # s: how long a parent's new dimension must stand before a child follows
STAGE_MS = 450      # ms between the steps of a staged switch
HOLD = 1.0          # s after Autograph rebuilt a child's link: its own values are held that long
RETRIES = 12        # how often a switch waits (STAGE_MS each) for Autograph's rebuild of its link
OWN_SWITCH_GRACE = 1.0  # s: a 2D / 3D change this soon after a switch of ours is not a foreign one
REBUILD_GRACE = 1.0     # s: remembered own values survive a vanished parent link this long
LATER_MARGIN = 0.15     # s: a staged step keeps its layers busy this much past its timer
HEAL_BUSY_STAGES = 2.5  # a repair of stale children keeps the layer busy this many STAGE_MS
LONG_AGO = -1e9


def _cls(o):
    return type(o).__name__


def _name(layer):
    """The unique name of a layer, "" for None."""
    try:
        return layer.getUniqueName() if layer is not None else ""
    except Exception:
        return ""


def _key(comp):
    return comp if isinstance(comp, str) else _name(comp)


_LOGGED = set()     # what _log_once has logged already


def _log_once(what):
    """Log the exception being handled, once per `what` (some callers run on every poll)."""
    if what not in _LOGGED:
        _LOGGED.add(what)
        log("parenting: %s failed:%s%s" % (what, chr(10), traceback.format_exc()))


# ------------------------------------------------------------------ the store

def use_comp(comp):
    """Tell the transform math which composition it works in (3D positions are in units of half
    its width)."""
    try:
        if comp is not None and not isinstance(comp, str):
            wd = float(comp.getFormat()[0])
            if wd > 0:
                _U[0] = wd / 2.0
    except Exception:
        # the 3D keep-in-place math then uses the previous composition's width
        _log_once("reading the composition's width")


def places(comp):
    """The tree places of a composition's layers (a dict that may be changed)."""
    return PLACES.setdefault(_key(comp), {})


def resets(comp):
    """The layers of a composition with Reset Parent ticked (a set that may be changed)."""
    return RESET.setdefault(_key(comp), set())


def save():
    """What goes into the project file: {"organised": tree places, "resetParent": ticks,
    "inheritDimension": layers with Inherit Dimension on, "unlinked": layers placed below a
    layer they could not be linked to}."""
    return {"organised": {k: dict(v) for k, v in PLACES.items() if v},
            "resetParent": {k: sorted(v) for k, v in RESET.items() if v},
            "inheritDimension": {k: sorted(v) for k, v in INHERIT.items() if v},
            "unlinked": {k: sorted(v) for k, v in UNLINKED.items() if v}}


def load(data):
    """Take them from a panel's project data (what save() gave, among the panel's other keys).
    Several panels hand over the same data; a panel without any changes nothing."""
    if not isinstance(data, dict) or not isinstance(data.get("organised"), dict):
        return
    clear()
    for k, v in data["organised"].items():
        if isinstance(v, dict):
            PLACES[str(k)] = {str(a): str(b) for a, b in v.items()}
    for key, store in (("resetParent", RESET), ("inheritDimension", INHERIT), ("unlinked", UNLINKED)):
        for k, v in (data.get(key) or {}).items():
            if isinstance(v, list):
                store[str(k)] = {str(x) for x in v}


def clear():
    """The project closed (or another is loaded): forget everything, and let no switch that
    is still waiting run."""
    for d in (PLACES, RESET, INHERIT, UNLINKED, _SEEN, PENDING, _STALE, _DIM, _OWN, _TOUCHED, _LINKED_AT, _HEALED, _WANT):
        d.clear()
    del _DEAD[:]
    _GEN[0] += 1


# ------------------------------------------------------------------ reading

def is3d(layer):
    """True for a 2D layer switched to 3D (its enable3D is on)."""
    try:
        p = layer.param("enable3D")
        return p is not None and bool(p.getValues(INV)[0])
    except Exception:
        return False


def active_name(layer):
    """The name of the transform the layer uses: "transform3D" for a 2D layer switched to 3D."""
    return "transform3D" if is3d(layer) and layer.param("transform3D") is not None else "transform"


def active(layer):
    """The transform the layer uses."""
    return layer.param(active_name(layer))


def _unused_name(layer):
    """The transform a layer with a 2D / 3D switch does not use now; None for other layers."""
    if layer.param("enable3D") is None or layer.param("transform3D") is None:
        return None
    return "transform" if is3d(layer) else "transform3D"


def _pmods(tr):
    """The parent modifiers on a transform: [(modifier, the transform it is linked to or None)]."""
    out = []
    if tr is None:
        return out
    for mod in tr.getModifiersList(0).getModifiers():
        p = mod.param("parent")
        if p is None:
            continue
        link = p.getDriverParam(0)
        out.append((mod, link[0] if link else None))
    return out


def _linked(layer, pname):
    """The layer that a parent modifier on the transform `pname` is linked to, or None."""
    for _, driver in _pmods(layer.param(pname) if pname else None):
        if driver is not None:
            return driver.getParentEffect()
    return None


def parent_layer(layer):
    """The layer this one is really parented to: the driver of a parent modifier's 'parent' on
    the transform the layer uses."""
    return _linked(layer, active_name(layer))


def recently_linked(layer, within=3.0):
    """True when a link of this layer was made here a moment ago (the Outliner's clean-up of
    links that Autograph brings back must leave it alone)."""
    return time.monotonic() - _LINKED_AT.get(_name(layer), LONG_AGO) < within


def _current(layer):
    """False while the layer's link still points at the transform its parent no longer uses:
    the parent was switched and Autograph has not rebuilt the link yet."""
    for _, driver in _pmods(active(layer)):
        if driver is not None:
            p = driver.getParentEffect()
            return p is None or driver.getUniqueName() == active_name(p)
    return True


def _unsettled(comp, layer):
    """True while the layer's link is being rebuilt by Autograph, or its own values are still
    held after that (sync_dimensions): it must not be switched yet."""
    c = _OWN.get((_key(comp), _name(layer)))
    # len(c) > 5: its parent link vanished a moment ago (Autograph is in the middle of a rebuild)
    return not _current(layer) or (c is not None and (c[4] is not None or len(c) > 5))


def wants_3d(comp, layer):
    """Whether the layer is 3D, or will be once a switch that is still waiting has run (what a
    switch button toggles from)."""
    return _WANT.get((_key(comp), _name(layer)), is3d(layer))


def is_reset(comp, layer):
    """True when the layer has Reset Parent ticked."""
    # the name first: the Outliner asks this for every layer on every poll
    return _name(layer) in resets(comp) and layer.param("transform") is not None


def tree_parent_name(comp, layer, real=_ASK):
    """The unique name of the layer's parent in the tree ("" = top level): its own place when
    it has Reset Parent, cannot be parented, could not be linked, or has no real parent and was
    placed below a layer that cannot be one; otherwise its real parent (or the parent of a link
    left on the transform it no longer uses)."""
    m = places(comp)
    n = _name(layer)
    rn = _name(parent_layer(layer) if real is _ASK else real)
    if n in m and (is_reset(comp, layer) or layer.param("transform") is None or not rn
                   or n in UNLINKED.get(_key(comp), ())):
        return m[n]
    return rn or _STALE.get((_key(comp), n), "")


def differs(comp, layer, real=_ASK):
    """True when the layer follows another layer than the one it is listed under (the
    Outliner's yellow number): Reset Parent ticked, and its real parent is not its tree
    parent."""
    if not is_reset(comp, layer):
        return False
    real = parent_layer(layer) if real is _ASK else real
    return tree_parent_name(comp, layer, real) != _name(real)


def unlinked(comp, layer, real=_ASK):
    """True when the layer hangs below a layer in the tree that it should follow but does not
    (the Outliner's red number): it could not be linked, or its link was left on the transform
    it no longer uses. Not meant: Reset Parent (yellow) and layers without a transform, such
    as materials. Not a pure query: it also forgets the red mark (and the tree place) of a
    layer that is linked after all, or that moved to the top level."""
    if layer.param("transform") is None or is_reset(comp, layer):
        return False
    key, n = _key(comp), _name(layer)
    real = parent_layer(layer) if real is _ASK else real
    bad = UNLINKED.get(key)
    if bad and n in bad:
        want = places(comp).get(n, "")
        if want and want != _name(real):
            return True
        bad.discard(n)              # linked after all, or moved to the top level
        if _name(real):
            places(comp).pop(n, None)
    return real is None and bool(_STALE.get((key, n)))


def _in_real_chain(layer, anc, depth=0):
    """True when anc is layer or one of its real parents, grand-parents..."""
    x = layer
    while x is not None and depth < 64:
        if _name(x) == _name(anc):
            return True
        x = parent_layer(x)
        depth += 1
    return False


# ------------------------------------------------------------------ transform math
# 2D affine matrices as [a, b, c, d, tx, ty]: x' = a x + c y + tx, y' = b x + d y + ty.
# A layer's transform is  pos + R(rotation) * S(scale) * (x - anchor), rotation in degrees,
# counter-clockwise; a parented layer is  parent * own  (verified against the layers' bounding
# boxes and, for 3D layers, against the rendered result). Autograph gives scripts no
# matrix: getMatrix needs numpy. A 3D layer is taken as flat here: its x and y in pixels (its
# values are in units of half the composition's width), its turn around z, and its z apart.
IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
XF_PARAMS = (("pos", "position"), ("rot", "rotation"), ("scale", "scale"), ("anchor", "anchorPoint"), ("skew", "skew"))


def mat(v):
    """The 2D matrix of a layer's transform values (position, rotation in degrees, scale,
    anchor point): a point x goes to pos + R * S * (x - anchor)."""
    th = math.radians(v["rot"])
    cs, sn = math.cos(th), math.sin(th)
    sx, sy = v["scale"]
    a, b, c, d = cs * sx, sn * sx, -sn * sy, cs * sy
    ax, ay = v["anchor"]
    return [a, b, c, d, v["pos"][0] - (a * ax + c * ay), v["pos"][1] - (b * ax + d * ay)]


def mul(m, n):
    """The product m * n of two such matrices (n is applied first)."""
    return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
            m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]]


def inv(m):
    """The inverse of such a matrix, or None when it cannot be inverted (a scale of zero)."""
    det = m[0] * m[3] - m[2] * m[1]
    if abs(det) < 1e-12:
        return None
    a, b, c, d = m[3] / det, -m[1] / det, -m[2] / det, m[0] / det
    return [a, b, c, d, -(a * m[4] + c * m[5]), -(b * m[4] + d * m[5])]


def xf(layer):
    """Position, rotation, scale and anchor of a layer as 2D values in composition pixels, or
    None when they cannot simply be rewritten (a skew, keyframes or a generator on one of
    them, a 3D layer turned around x or y). "three" says the layer uses a 3D transform; its z
    goes into "z"."""
    tr = active(layer)
    three = tr is not None and _cls(tr) == "Transform3DParam"
    if tr is None or not (three or _cls(tr) == "Transform2DParam"):
        return None
    try:
        out = {"three": three, "z": 0.0}
        for key, attr in XF_PARAMS:
            p = getattr(tr, attr)
            if p is None:           # a 3D transform has no skew
                out[key] = [0.0, 0.0]
                continue
            if p.hasKeyFrames():
                return None
            gen = p.getGeneratorEffect(0)
            if gen is not None and (gen.getDisplayName() or gen.getUniqueName()):
                return None
            out[key] = [float(x) for x in p.getValues(INV)]
        if any(abs(x) > 1e-9 for x in out["skew"]):
            return None
        if three:
            rot, u = out["rot"], _U[0]
            if len(rot) != 3 or abs(rot[0]) > 1e-6 or abs(rot[1]) > 1e-6:
                return None
            out["z"] = out["pos"][2] - (out["anchor"][2] if len(out["anchor"]) > 2 else 0.0)
            out["pos"] = [out["pos"][0] * u, out["pos"][1] * u]
            out["anchor"] = [out["anchor"][0] * u, out["anchor"][1] * u]
            out["rot"] = rot[2]
            out["scale"] = out["scale"][:2] if len(out["scale"]) > 1 else out["scale"] * 2
        else:
            out["rot"] = out["rot"][0]
            if len(out["scale"]) == 1:
                out["scale"] = out["scale"] * 2
        return out
    except Exception:
        return None


def world(layer, depth=0):
    """The layer's matrix in the composition (pixels): its own, times its real parents'. None
    when a layer on the way cannot be read by xf."""
    v = xf(layer)
    if v is None or depth > 40:
        return None
    m = mat(v)
    parent = parent_layer(layer)
    if parent is None:
        return m
    pm = world(parent, depth + 1)
    return mul(pm, m) if pm is not None else None


def world_z(layer, depth=0):
    """The layer's depth: the z of 3D layers, summed up the parents; 0 for 2D layers."""
    v = xf(layer)
    if v is None or depth > 40:
        return 0.0
    parent = parent_layer(layer)
    return v["z"] + (world_z(parent, depth + 1) if parent is not None else 0.0)


def keep_place(layer, wm, parent, wz=None):
    """Rewrite the layer's own position, rotation and scale so that, below parent (None = no
    parent), it is on screen where the matrix wm says (and, a 3D layer, at the depth wz)."""
    v = xf(layer)
    pm = IDENTITY if parent is None else world(parent)
    im = inv(pm) if pm is not None else None
    if v is None or wm is None or im is None:
        return False
    m = mul(im, wm)
    sx = math.hypot(m[0], m[1])
    if sx < 1e-12:
        return False
    sy = (m[0] * m[3] - m[2] * m[1]) / sx
    ax, ay = v["anchor"]
    px, py = m[4] + m[0] * ax + m[2] * ay, m[5] + m[1] * ax + m[3] * ay
    deg = math.degrees(math.atan2(m[1], m[0]))
    tr = active(layer)
    old = [float(x) for x in tr.scale.getValues(INV)]
    if v["three"]:
        u = _U[0]
        pos = [float(x) for x in tr.position.getValues(INV)]
        if wz is not None:
            anchor = [float(x) for x in tr.anchorPoint.getValues(INV)]
            pos[2] = wz - (world_z(parent) if parent is not None else 0.0) + (anchor[2] if len(anchor) > 2 else 0.0)
        tr.position.setValues([px / u, py / u, pos[2]], INV, True)
        tr.rotation.setValues([0.0, 0.0, deg], INV, True)
        tr.scale.setValues(([sx, sy] + old[2:]) if len(old) > 1 else [sx], INV, True)
    else:
        tr.position.setValues([px, py], INV, True)
        tr.rotation.setValue(deg, INV, 0, True)
        tr.scale.setValues([sx, sy] if len(old) > 1 else [sx], INV, True)
    return True


# ------------------------------------------------------------------ writing the real parent

def _settled(layer):
    """True when the layer's last 2D / 3D switch is long enough ago for a parent modifier to be
    removed from it."""
    return time.monotonic() - _TOUCHED.get(_name(layer), LONG_AGO) > SETTLED


def _take_off(layer, pname, remove=True):
    """Cut the links of the parent modifiers on one transform and, with remove, take the
    modifiers out. Without it they stay in the list for sweep_dead (the turn of a switch)."""
    tr = layer.param(pname)
    if tr is None:
        return
    ml = tr.getModifiersList(0)
    for mod, driver in _pmods(tr):
        # The link is cut before the modifier is removed: a removed modifier that still
        # pointed at its parent came back as a new parent link when that parent was later
        # switched between 2D and 3D.
        if driver is not None:
            try:
                mod.param("parent").setDriverParam(None, -1, -1, True)
            except Exception:
                log("parenting: cutting the link of %s failed:%s%s" % (_name(layer), chr(10), traceback.format_exc()))
        if remove:
            ml.removeModifier(mod, True)
        elif driver is not None:
            _DEAD.append([layer, mod, time.monotonic()])


def _add_link(layer, parent):
    """A parent modifier on the transform the layer uses, linked to the transform the parent
    uses; the class follows from the two."""
    tr, ptr = active(layer), active(parent)
    cid = PARENT_MODS.get((_cls(tr), _cls(ptr))) if tr is not None and ptr is not None else None
    if cid is None:
        return False
    ml = tr.getModifiersList(0)
    n = ml.getNumModifiers()
    ml.addModifier(Autograph.Effect(cid), True)
    if ml.getNumModifiers() != n + 1:
        return False
    ml.getModifierAtIndex(n).param("parent").setDriverParam(ptr, -1, -1, True)
    _LINKED_AT[_name(layer)] = time.monotonic()
    return True


def relink(layer, parent):
    """Make `parent` the real parent of `layer` (None: no parent), on the transform the layer
    uses. Returns False when no link could be made."""
    if layer.param("transform") is None:
        return False
    _take_off(layer, active_name(layer), remove=_settled(layer))
    if parent is None:
        return True
    return _add_link(layer, parent)


def sweep_dead():
    """Remove the parent modifiers that were only cut in the turn of a switch, once their
    layer has settled and uses the transform they are on."""
    now = time.monotonic()
    for item in list(_DEAD):
        layer, mod, at = item
        try:
            if now - at < SETTLED or not _settled(layer):
                continue
            _DEAD.remove(item)
            tr = active(layer)
            want = _name(mod)
            for m, driver in _pmods(tr):
                if driver is None and _name(m) == want:
                    tr.getModifiersList(0).removeModifier(m, True)
                    break
        except Exception:
            if item in _DEAD:
                _DEAD.remove(item)


def set_parent(layer, parent, keep=True):
    """Parent the layer for real (None: un-parent). With keep, the layer stays where it is on
    screen: its own transform takes up the difference. Returns False when that cannot be: no
    transform on one of the two, or the parent is the layer itself or one that follows it."""
    if layer.param("transform") is None:
        return False
    if parent is not None and (parent.param("transform") is None or _in_real_chain(parent, layer)):
        return False
    if _name(parent_layer(layer)) == _name(parent):
        return True
    wm = world(layer) if keep else None
    wz = world_z(layer) if keep else None
    try:
        done = relink(layer, parent)
    except Exception:
        log("parenting %s failed:%s%s" % (_name(layer), chr(10), traceback.format_exc()))
        return False
    if done and wm is not None:
        try:
            keep_place(layer, wm, parent, wz)
        except Exception:
            log("parenting: keeping %s in place failed:%s%s" % (_name(layer), chr(10), traceback.format_exc()))
    return done


# ------------------------------------------------------------------ tree place and real parent together

def place_in_tree(comp, layer, parent):
    """The Outliner moved the layer below `parent` in the tree (None: top level). A layer that
    follows its tree parent is parented to it for real; one with Reset Parent, or without a
    transform, only changes its place (Reset Parent stays as it is). When the link cannot be
    made, the layer still takes its place and is marked (``unlinked``, the red number). Always
    True: the tree never refuses."""
    use_comp(comp)
    m = places(comp)
    n = _name(layer)
    bad = UNLINKED.setdefault(_key(comp), set())
    _STALE.pop((_key(comp), n), None)
    has_xf = layer.param("transform") is not None
    if has_xf and not is_reset(comp, layer):
        bad.discard(n)
        if parent is None or parent.param("transform") is not None:
            if set_parent(layer, parent):
                m.pop(n, None)
            else:
                m[n] = _name(parent)
                bad.add(n)
            return True
        # below a layer that cannot be a parent (a material): no parent, a place of our own
        set_parent(layer, None)
        m[n] = _name(parent)
        return True
    m[n] = _name(parent)
    if not has_xf and not m[n]:
        m.pop(n)
    return True


def set_reset(comp, layer, on):
    """Reset Parent, ticked or cleared by the user. Ticked: the layer follows no layer but
    keeps its place in the tree. Cleared: it follows its tree parent again. Returns False when
    that cannot be (a loop of parents)."""
    use_comp(comp)
    m, r = places(comp), resets(comp)
    n = _name(layer)
    if layer.param("transform") is None:
        return False
    if on:
        if n in r:
            return True
        m[n] = tree_parent_name(comp, layer)
        r.add(n)
        if not set_parent(layer, None):
            r.discard(n)
            return False
        return True
    if n not in r:
        return True
    tree = m.get(n, "")
    target = comp.getLayerByUniqueName(tree) if tree else None
    if target is not None and target.param("transform") is None:
        target = None       # below a material: a tree place, never a real parent
    if not set_parent(layer, target):
        return False
    r.discard(n)
    if target is not None or not tree:
        m.pop(n, None)
    return True


def set_new_parent(comp, layer, parent):
    """New Parent: the layer follows `parent` (None: none) and keeps its place in the tree.
    Ticks Reset Parent when it is not ticked yet (it no longer follows its tree parent);
    never clears it. Returns False when that is refused (no transform, or a loop)."""
    use_comp(comp)
    m, r = places(comp), resets(comp)
    n = _name(layer)
    if layer.param("transform") is None:
        return False
    ticked = n not in r
    if ticked:
        m[n] = tree_parent_name(comp, layer)
        r.add(n)
    if not set_parent(layer, parent):
        if ticked:
            r.discard(n)
        return False
    UNLINKED.get(_key(comp), set()).discard(n)
    _STALE.pop((_key(comp), n), None)
    return True


def unparent(comp, layer):
    """The Outliner's Unparent: top level in the tree, and following no layer. Reset Parent
    stays as it is."""
    use_comp(comp)
    m = places(comp)
    n = _name(layer)
    if layer.param("transform") is not None and not set_parent(layer, None):
        return False
    UNLINKED.get(_key(comp), set()).discard(n)
    _STALE.pop((_key(comp), n), None)
    if is_reset(comp, layer):
        m[n] = ""
    else:
        m.pop(n, None)
    return True


# ------------------------------------------------------------------ 2D / 3D switches
# The rules are in the module's docstring. A layer with Inherit Dimension on (off by default)
# takes the 2D / 3D of the layer it really follows.

def inherits(comp, layer):
    """True when the layer has Inherit Dimension on."""
    return _name(layer) in INHERIT.get(_key(comp), ())


def set_inherit(comp, layer, on):
    """Inherit Dimension on or off. Turned on, the layer takes its parent's dimension at the
    next sync_dimensions."""
    s = INHERIT.setdefault(_key(comp), set())
    n = _name(layer)
    if on:
        s.add(n)
        _SEEN.pop((_key(comp), n), None)
        _SEEN[(_key(comp), n, "now")] = 0.0     # apply once, without waiting for a change
    else:
        s.discard(n)


def _children(comp, layer):
    """The layers of the composition really parented to layer."""
    n = _name(layer)
    out = []
    for x in comp.getLayers():
        try:
            if _name(parent_layer(x)) == n:
                out.append(x)
        except Exception:
            pass
    return out


def _set_3d(layer, on):
    layer.param("enable3D").setValue(bool(on), INV, 0, True)
    _TOUCHED[_name(layer)] = time.monotonic()


def _own_values(layer):
    """The layer's own position, rotation, scale and anchor on the transform it uses, as they
    are stored; None when one of them has keyframes."""
    tr = active(layer)
    out = {}
    try:
        for _, attr in XF_PARAMS[:4]:
            p = getattr(tr, attr)
            if p.hasKeyFrames():
                return None
            out[attr] = [float(x) for x in p.getValues(INV)]
    except Exception:
        return None
    return out


def _switch_one(comp, layer, on, hint=""):
    """Switch one layer and take its parent link along, in one call: the link comes off the
    transform in use, the layer is switched (Autograph converts its own values), and the link
    goes onto the other transform with the class for the new pair. A link that Autograph left
    on that other transform is only cut here (removing it in this turn crashed Autograph)."""
    key, n = _key(comp), _name(layer)
    parent = parent_layer(layer)
    if parent is None and hint:
        parent = comp.getLayerByUniqueName(hint)    # its link was away for a moment (a rebuild)
    _take_off(layer, active_name(layer), remove=True)
    _set_3d(layer, on)
    _DIM[(key, n)] = bool(on)
    _OWN.pop((key, n), None)
    _STALE.pop((key, n), None)
    _take_off(layer, active_name(layer), remove=False)
    if parent is not None and parent.param("transform") is not None:
        if not _add_link(layer, parent):
            places(comp)[n] = _name(parent)
            UNLINKED.setdefault(key, set()).add(n)


def _later(comp, names, ms, fn, failed=None):
    """Run fn(layers) after ms as one undo step, unless the project closed meanwhile. The
    layers are busy until then: the panels do not poll (busy). `failed`, when given, is called
    if the step does not run to its end, for whoever waits for it."""
    from PySide6.QtCore import QTimer
    until = time.monotonic() + ms / 1000.0 + LATER_MARGIN
    for n in names:
        PENDING[n] = max(PENDING.get(n, 0.0), until)
    gen = _GEN[0]

    def drop_wants():
        """The step did not run to its end: forget the switches it was to make, or every later
        switch of these layers would only update a wish that nothing carries out."""
        key = _key(comp)
        for n in names:
            _WANT.pop((key, n), None)
        if failed is not None:
            try:
                failed()
            except Exception:
                log("staged switch: clean-up failed:%s%s" % (chr(10), traceback.format_exc()))

    def run():
        """The delayed step: skipped when the project closed or changed, else fn(layers) as
        one undo step."""
        if gen != _GEN[0]:
            return
        try:
            proj = Autograph.app.getActiveProject()
            if proj is None or proj.isClosingProject():
                drop_wants()
                return
            layers = [x for x in (comp.getLayerByUniqueName(n) for n in names) if x is not None]
            proj.beginUndoMacro("2D / 3D")
            try:
                fn(layers)
            finally:
                proj.endUndoMacro()
        except Exception:
            log("staged switch failed:%s%s" % (chr(10), traceback.format_exc()))
            drop_wants()
    QTimer.singleShot(ms, run)


def _heal(comp, layer, then=None, failed=None):
    """The layer was switched in the Timeline while it was parented: its link is on the
    transform it no longer uses, where Autograph crashes on it. Switch it back now and, a
    moment later, switch it again the way _switch_one does. `then` is called after that second
    switch, `failed` when it could not be made."""
    key, n = _key(comp), _name(layer)
    want = is3d(layer)
    _HEALED[n] = time.monotonic()
    log("dimension: %s was switched to %s while parented; moving its link" % (n, "3D" if want else "2D"))
    _set_3d(layer, not want)
    _DIM[(key, n)] = not want
    _OWN.pop((key, n), None)
    _STALE.pop((key, n), None)

    def again(layers):
        for x in layers:
            if is3d(x) != want:
                _switch_one(comp, x, want)
        if then is not None:
            then()
    _later(comp, [n], STAGE_MS, again, failed)


def switch_dimension(comp, layer, on):
    """A panel's 2D / 3D switch of a layer: its own parent link goes along (_switch_one), and
    its children's links are converted by Autograph (their own values are put back by
    sync_dimensions). The switch runs a little later when the layer was switched a moment ago,
    when Autograph is still rebuilding its link after its parent's switch, or when children
    carry their link on the wrong transform (they are repaired first); a second call meanwhile
    only changes what that waiting switch will set. Returns "" (nothing is refused; no caller
    reads it)."""
    if layer.param("enable3D") is None:
        return ""
    key, n = _key(comp), _name(layer)
    k = (key, n)
    if k in _WANT:
        _WANT[k] = bool(on)
        return ""
    if is3d(layer) == bool(on):
        return ""
    use_comp(comp)
    _prime(comp, _children(comp, layer))
    c = _OWN.get(k)
    hint = _name(parent_layer(layer)) or (c[0] if c is not None and len(c) > 5 else "")
    # children whose link was left on the wrong transform by a Timeline switch
    stale = [x for x in comp.getLayers() if _STALE.get((key, _name(x))) == n and parent_layer(x) is None]

    def do(_layers=None):
        """The switch itself, to the latest wanted dimension; the children's own values are
        remembered first."""
        want = _WANT.pop(k, bool(on))
        x = comp.getLayerByUniqueName(n)
        if x is not None and x.param("enable3D") is not None and is3d(x) != want:
            _prime(comp, _children(comp, x))
            _switch_one(comp, x, want, hint)
    if stale:
        left = [len(stale)]
        _WANT[k] = bool(on)

        def one_done():
            left[0] -= 1
            if left[0] == 0:
                _later(comp, [n], STAGE_MS, do)

        def gave_up():
            """A child could not be repaired, so one_done never counts down to the switch:
            forget this layer's wish, or every later switch of it would only update a wish
            that nothing carries out."""
            _WANT.pop(k, None)
        PENDING[n] = time.monotonic() + HEAL_BUSY_STAGES * STAGE_MS / 1000.0
        for x in stale:
            _heal(comp, x, one_done, gave_up)
        return ""
    if _STALE.get(k) and parent_layer(layer) is None:
        # its own link sits on the other transform: after this switch it is in use again
        _set_3d(layer, on)
        _DIM[k] = bool(on)
        _STALE.pop(k, None)
        return ""
    if not _settled(layer) or _unsettled(comp, layer):
        tries = [RETRIES]
        _WANT[k] = bool(on)

        def wait(_layers=None):
            x = comp.getLayerByUniqueName(n)
            if x is None:
                _WANT.pop(k, None)
                return
            tries[0] -= 1
            if tries[0] > 0 and _WANT.get(k) != is3d(x) and (not _settled(x) or _unsettled(comp, x)):
                sync_dimensions(comp)       # the panels do not poll meanwhile
                _later(comp, [n], STAGE_MS, wait)
            else:
                do()
        _later(comp, [n], STAGE_MS, wait)
        return ""
    do()
    return ""


def _prime(comp, kids):
    """Remember the children's own values before their parent is switched."""
    key = _key(comp)
    for k in kids:
        p = parent_layer(k)
        v = _own_values(k)
        if p is not None and v is not None:
            _OWN[(key, _name(k))] = [_name(p), is3d(p), is3d(k), v, None]


def _watch(comp):
    """One pass over the layers, on every poll: repair a layer that was switched in the
    Timeline while parented, and put a child's own values back after its parent was switched
    (Autograph moves the child by the parent's position when it rebuilds the link)."""
    now = time.monotonic()
    key = _key(comp)
    for layer in comp.getLayers():
        if layer.param("transform") is None:
            continue
        n = _name(layer)
        k = (key, n)
        if layer.param("enable3D") is not None and layer.param("transform3D") is not None:
            d = is3d(layer)
            prev = _DIM.get(k)
            _DIM[k] = d
            if prev is not None and prev != d and now - _TOUCHED.get(n, LONG_AGO) > OWN_SWITCH_GRACE:
                # switched by someone else (the Timeline, an undo)
                _TOUCHED[n] = now
                _OWN.pop(k, None)
                left = _linked(layer, _unused_name(layer))
                if left is not None:
                    if now - _HEALED.get(n, LONG_AGO) > HEAL_EVERY:
                        _heal(comp, layer)
                        return
                    if parent_layer(layer) is None:
                        _STALE[k] = _name(left)     # not repaired again so soon: the red number
            elif k in _STALE and parent_layer(layer) is not None:
                _STALE.pop(k, None)
        p = parent_layer(layer)
        c = _OWN.get(k)
        if p is None:
            # While Autograph rebuilds a link the layer has no parent for a moment: the
            # remembered values are kept for a second before they are dropped.
            if c is not None:
                if len(c) < 6:
                    c.append(now)
                elif now - c[5] > REBUILD_GRACE:
                    _OWN.pop(k, None)
            continue
        if c is not None and len(c) > 5:
            del c[5:]
        if not _current(layer):
            continue        # Autograph has not rebuilt the link yet: the remembered values stay
        cur = [_name(p), is3d(p), is3d(layer)]
        if c is not None and c[0] == cur[0] and c[2] == cur[2]:
            if c[1] != cur[1]:
                c[1], c[4] = cur[1], now        # rebuilt after the parent's switch
            if c[4] is not None:
                if now - c[4] < HOLD:
                    # Autograph rewrote the child's values with the rebuild (or does so a
                    # moment later): put them back
                    tr = active(layer)
                    try:
                        for attr, vals in c[3].items():
                            q = getattr(tr, attr)
                            if not q.hasKeyFrames() and [float(x) for x in q.getValues(INV)] != vals:
                                q.setValues(vals, INV, False)
                    except Exception:
                        _log_once("putting back the own values of " + n)
                    continue
                c[4] = None
        v = _own_values(layer)
        if v is None:
            _OWN.pop(k, None)
        else:
            _OWN[k] = cur + [v, None]


def sync_dimensions(comp):
    """Called by the panels on every poll. First the upkeep of parent links around 2D / 3D
    switches (sweep_dead, _watch). Then Inherit Dimension: a layer with it on takes the
    dimension of the layer it follows once that has changed (a new parent, or the parent
    switched) and stood for SETTLE seconds, or once the option was just turned on. It reacts to
    a change, not to a mismatch, so that undoing the child's switch is not done again."""
    if comp is None:
        return
    use_comp(comp)
    key = _key(comp)
    sweep_dead()
    _watch(comp)
    names = INHERIT.get(key)
    if not names or busy():
        return
    now = time.monotonic()
    for n in list(names):
        if PENDING.get(n, 0.0) > now:
            continue
        layer = comp.getLayerByUniqueName(n)
        if layer is None or layer.param("enable3D") is None:
            continue
        p = parent_layer(layer)
        cur = (_name(p), is3d(p) if p is not None else None)
        seen = _SEEN.get((key, n))
        force = _SEEN.pop((key, n, "now"), None) is not None
        if seen is None or seen[0] != cur:
            _SEEN[(key, n)] = (cur, now, force or seen is not None)    # first sight: no change
            continue
        _, since, dirty = seen
        if not dirty or now - since < SETTLE or _unsettled(comp, layer):
            continue
        _SEEN[(key, n)] = (cur, since, False)
        if p is None or p.param("enable3D") is None or is3d(layer) == cur[1]:
            continue
        log("dimension: %s follows its parent to %s" % (n, "3D" if cur[1] else "2D"))
        switch_dimension(comp, layer, cur[1])


def busy():
    """True while a staged switch (_later) is waiting. The panels skip their polls meanwhile:
    while a panel polls during a staged switch, Autograph crashes; which read causes it is not
    known."""
    if not PENDING:
        return False
    now = time.monotonic()
    return any(t > now for t in PENDING.values())
