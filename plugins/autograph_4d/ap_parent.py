"""Parenting of layers, shared by the Outliner and the Attributes panel.

Two things are kept apart:

- The **real parent**: a "Parent Transform" modifier on the child's ``transform`` whose
  ``parent`` Param is linked (setDriverParam) to the other layer's ``transform``. That is what
  Autograph renders and what its own Timeline shows.
- The **place in the tree** (the Outliner's rows): normally the real parent. A layer keeps a
  place of its own in ``PLACES`` when it has **Reset Parent** ticked in Attributes (it then
  follows no layer, or the layer chosen as its New Parent, and stays where it was put in the
  tree, for order's sake), and when it cannot be parented to where it was put (a layer without
  a transform, such as a material, or any layer put below one).

Reset Parent is a tick the user sets and clears (``RESET``): nothing here clears it as a side
effect, not even a New Parent that is the tree parent again.

``PLACES`` and ``RESET`` belong to the project: the Outliner and the Attributes panel both
save them in the project file (``save`` / ``load``), so they are kept whichever of the two is
open.

Parenting and un-parenting keep the layer where it is on screen: its own position, rotation
and scale take up the difference (``set_parent``). That works for 2D layers without keyframes
or generators on those values; the others jump, as with a plain link.
"""
import math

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
# parented (below a material, or materials themselves).
PLACES = {}
# composition unique name -> set of layer unique names with Reset Parent ticked
RESET = {}
# composition unique name -> set of layer unique names with Inherit Dimension on (default off)
INHERIT = {}
_SEEN = {}          # (composition, layer) -> (parent name, parent 3D) at the last sync_dimensions
PENDING = {}        # layer unique name -> time until which sync_dimensions leaves it alone
_GEN = [0]          # grows when the project closes: a staged switch still waiting then does nothing
_ASK = object()     # "read the real parent yourself"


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


# ------------------------------------------------------------------ the store

def places(comp):
    """The tree places of a composition's layers (a dict that may be changed)."""
    return PLACES.setdefault(_key(comp), {})


def resets(comp):
    """The layers of a composition with Reset Parent ticked (a set that may be changed)."""
    return RESET.setdefault(_key(comp), set())


def save():
    """What goes into the project file: {"organised": tree places, "resetParent": ticks,
    "inheritDimension": layers with Inherit Dimension on}."""
    return {"organised": {k: dict(v) for k, v in PLACES.items() if v},
            "resetParent": {k: sorted(v) for k, v in RESET.items() if v},
            "inheritDimension": {k: sorted(v) for k, v in INHERIT.items() if v}}


def load(data):
    """Take them from a panel's project data (what save() gave, among the panel's other keys).
    Several panels hand over the same data; a panel without any changes nothing."""
    if not isinstance(data, dict) or not isinstance(data.get("organised"), dict):
        return
    clear()
    for k, v in data["organised"].items():
        if isinstance(v, dict):
            PLACES[str(k)] = {str(a): str(b) for a, b in v.items()}
    for key, store in (("resetParent", RESET), ("inheritDimension", INHERIT)):
        for k, v in (data.get(key) or {}).items():
            if isinstance(v, list):
                store[str(k)] = {str(x) for x in v}


def clear():
    """The project closed (or another is loaded): forget everything, and let no switch that
    is still waiting run."""
    PLACES.clear()
    RESET.clear()
    INHERIT.clear()
    _SEEN.clear()
    PENDING.clear()
    _GEN[0] += 1


# ------------------------------------------------------------------ reading

def parent_layer(layer):
    """The layer this one is really parented to: the driver of a Parent Transform's 'parent'."""
    for pname in ("transform", "transform3D"):
        tr = layer.param(pname)
        if tr is None:
            continue
        for mod in tr.getModifiersList(0).getModifiers():
            p = mod.param("parent")
            if p is None:
                continue
            link = p.getDriverParam(0)
            driver = link[0] if link else None
            if driver is not None:
                return driver.getParentEffect()
    return None


def is_reset(comp, layer):
    """True when the layer has Reset Parent ticked."""
    # the name first: the Outliner asks this for every layer on every poll
    return _name(layer) in resets(comp) and layer.param("transform") is not None


def tree_parent_name(comp, layer, real=_ASK):
    """The unique name of the layer's parent in the tree ("" = top level): its own place when
    it has Reset Parent, cannot be parented, or has no real parent and was placed below a
    layer that cannot be one; otherwise its real parent."""
    m = places(comp)
    n = _name(layer)
    rn = _name(parent_layer(layer) if real is _ASK else real)
    if n in m and (is_reset(comp, layer) or layer.param("transform") is None or not rn):
        return m[n]
    return rn


def differs(comp, layer, real=_ASK):
    """True when the layer follows another layer than the one it is listed under (the
    Outliner's yellow number): Reset Parent ticked, and its real parent is not its tree
    parent."""
    if not is_reset(comp, layer):
        return False
    real = parent_layer(layer) if real is _ASK else real
    return tree_parent_name(comp, layer, real) != _name(real)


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
# counter-clockwise; a parented layer is  parent * own  (checked against the layers' bounding
# boxes in a test script). Autograph gives scripts no matrix: getMatrix needs numpy.
IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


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
    """Position, rotation, scale and anchor of a 2D layer, or None when they cannot simply be
    rewritten (3D, a skew, keyframes or a generator on one of them)."""
    tr = layer.param("transform")
    if tr is None or _cls(tr) != "Transform2DParam":
        return None
    try:
        out = {}
        for key, p in (("pos", tr.position), ("rot", tr.rotation), ("scale", tr.scale), ("anchor", tr.anchorPoint), ("skew", tr.skew)):
            if p.hasKeyFrames():
                return None
            gen = p.getGeneratorEffect(0)
            if gen is not None and (gen.getDisplayName() or gen.getUniqueName()):
                return None
            out[key] = [float(x) for x in p.getValues(INV)]
        if any(abs(x) > 1e-9 for x in out["skew"]):
            return None
        out["rot"] = out["rot"][0]
        if len(out["scale"]) == 1:
            out["scale"] = out["scale"] * 2
        return out
    except Exception:
        return None


def world(layer, depth=0):
    """The layer's matrix in the composition: its own, times its real parents'. None when a
    layer on the way cannot be read by xf."""
    v = xf(layer)
    if v is None or depth > 40:
        return None
    m = mat(v)
    parent = parent_layer(layer)
    if parent is None:
        return m
    pm = world(parent, depth + 1)
    return mul(pm, m) if pm is not None else None


def keep_place(layer, wm, parent):
    """Rewrite the layer's own position, rotation and scale so that, below parent (None = no
    parent), it is on screen where the matrix wm says."""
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
    tr = layer.param("transform")
    tr.position.setValues([m[4] + m[0] * ax + m[2] * ay, m[5] + m[1] * ax + m[3] * ay], INV, True)
    tr.rotation.setValue(math.degrees(math.atan2(m[1], m[0])), INV, 0, True)
    n = len(tr.scale.getValues(INV))
    tr.scale.setValues([sx, sy][:n] if n > 1 else [sx], INV, True)
    return True


# ------------------------------------------------------------------ writing the real parent

def is3d(layer):
    """True for a 2D layer switched to 3D (its enable3D is on)."""
    try:
        p = layer.param("enable3D")
        return p is not None and bool(p.getValues(INV)[0])
    except Exception:
        return False


def why_refused(layer, parent):
    """Why set_parent(layer, parent) would refuse, in words for the panel's message; "" when
    it would not."""
    if layer.param("transform") is None:
        return "%s has no transform" % layer.getDisplayName()
    if _name(parent_layer(layer)) == _name(parent):
        return ""
    if is3d(layer):
        return ("%s is 3D: changing the parent of a 3D layer crashed Autograph in a test, so it is "
                "not done here. Switch it to 2D first." % layer.getDisplayName())
    if parent is not None and parent.param("transform") is None:
        return "%s cannot be a parent (no transform)" % parent.getDisplayName()
    if parent is not None and _in_real_chain(parent, layer):
        return "a layer cannot follow itself or one of the layers that follow it"
    return ""


def relink(layer, parent):
    """Make `parent` the real parent of `layer` (None: no parent). Parenting is a modifier on
    the child's transform whose "parent" Param is linked to the parent's transform; which
    modifier class depends on whether child and parent are 2D or 3D. Refused (False) for a
    layer switched to 3D: removing or adding the link of a 3D child crashed Autograph
    (probes/probe_parent3d_crash.py, variant link3d, 2026-12-04)."""
    if is3d(layer):
        return False
    tr = layer.param("transform")
    if tr is None:
        return False
    # Old parent links go first, from both transforms. The link is cut before the modifier
    # is removed: a removed modifier that still pointed at its parent came back as a new
    # parent link when that parent was later switched between 2D and 3D.
    for pname in ("transform", "transform3D"):
        old = layer.param(pname)
        if old is None:
            continue
        oml = old.getModifiersList(0)
        for mod in list(oml.getModifiers()):
            pp = mod.param("parent")
            if pp is not None:
                try:
                    pp.setDriverParam(None, -1, -1, True)
                except Exception:
                    pass
                oml.removeModifier(mod, True)
    ml = tr.getModifiersList(0)
    if parent is None:
        return True
    ptr = parent.param("transform")
    cid = PARENT_MODS.get((_cls(tr), _cls(ptr))) if ptr is not None else None
    if cid is None:
        return False
    n = ml.getNumModifiers()
    ml.addModifier(Autograph.Effect(cid), True)
    if ml.getNumModifiers() != n + 1:
        return False
    ml.getModifierAtIndex(n).param("parent").setDriverParam(ptr, -1, -1, True)
    return True


def set_parent(layer, parent, keep=True):
    """Parent the layer for real (None: un-parent). With keep, the layer stays where it is on
    screen: its own transform takes up the difference. Refused (False) when the parent has no
    transform or is the layer itself or one of its real children, and for a 3D layer
    (why_refused says which)."""
    if layer.param("transform") is None:
        return False
    if parent is not None and (parent.param("transform") is None or _in_real_chain(parent, layer)):
        return False
    if _name(parent_layer(layer)) == _name(parent):
        return True
    wm = world(layer) if keep else None
    done = relink(layer, parent)
    if done and wm is not None:
        try:
            keep_place(layer, wm, parent)
        except Exception:
            pass
    return done


# ------------------------------------------------------------------ tree place and real parent together

def place_in_tree(comp, layer, parent):
    """The Outliner moved the layer below `parent` in the tree (None: top level). A layer that
    follows its tree parent is parented to it for real; one with Reset Parent, or without a
    transform, only changes its place (Reset Parent stays as it is). Returns False when
    Autograph refused."""
    m = places(comp)
    n = _name(layer)
    has_xf = layer.param("transform") is not None
    if has_xf and not is_reset(comp, layer):
        if parent is None or parent.param("transform") is not None:
            if not set_parent(layer, parent):
                return False
            m.pop(n, None)
            return True
        # below a layer that cannot be a parent (a material): no parent, a place of our own
        if not set_parent(layer, None):
            return False
        m[n] = _name(parent)
        return True
    m[n] = _name(parent)
    if not has_xf and not m[n]:
        m.pop(n)
    return True


def set_reset(comp, layer, on):
    """Reset Parent, ticked or cleared by the user. Ticked: the layer follows no layer but
    keeps its place in the tree. Cleared: it follows its tree parent again. Returns False when
    Autograph refused."""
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
    return True


def unparent(comp, layer):
    """The Outliner's Unparent: top level in the tree, and following no layer. Reset Parent
    stays as it is."""
    m = places(comp)
    n = _name(layer)
    if layer.param("transform") is not None and not set_parent(layer, None):
        return False
    if is_reset(comp, layer):
        m[n] = ""
    else:
        m.pop(n, None)
    return True


# ------------------------------------------------------------------ Inherit Dimension
# A layer with Inherit Dimension on (off by default; the user's choice, 2026-12-04) takes the
# 2D / 3D of the layer it really follows. Probes (probes/probe_parent3d_crash.py, 2026-12-04)
# set the rules every switch here keeps to:
# - switching a layer between 2D and 3D while a layer linked to it is 3D crashes Autograph a
#   moment later, also when the child is switched in the same call;
# - safe: the parent to 3D first and its children on a later turn; the children to 2D first and
#   the parent on a later turn.
SETTLE = 0.4        # s: how long a parent's new dimension must stand before a child follows
STAGE_MS = 500      # ms between the steps of a staged switch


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


def sync_dimensions(comp):
    """Called by the panels on every poll: a layer with Inherit Dimension on takes the
    dimension of the layer it follows once that has changed (a new parent, or the parent
    switched) and stood for SETTLE seconds, or once the option was just turned on. It reacts to
    a change, not to a mismatch, so that undoing the child's switch is not done again. A layer
    with 3D children is never switched here (that crashes Autograph)."""
    key = _key(comp)
    names = INHERIT.get(key)
    if not names or comp is None:
        return
    import time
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
        if not dirty or now - since < SETTLE:
            continue
        _SEEN[(key, n)] = (cur, since, False)
        if p is None or p.param("enable3D") is None or is3d(layer) == cur[1]:
            continue
        if any(is3d(k) for k in _children(comp, layer)):
            continue        # switching it would crash Autograph
        log("dimension: %s follows its parent to %s" % (n, "3D" if cur[1] else "2D"))
        _set_3d(layer, cur[1])


def switch_dimension(comp, layer, on):
    """A panel's 2D / 3D switch of a layer. With no 3D layer linked below it, it is switched at
    once. Otherwise, when all those layers have Inherit Dimension on, they go to 2D first, the
    deepest first, one step every STAGE_MS, and the layer last (the order that does not crash
    Autograph); they follow it again afterwards by sync_dimensions. Returns "" when done or
    started, else why not (some 3D layer below does not inherit)."""
    if layer.param("enable3D") is None or is3d(layer) == bool(on):
        return ""
    levels, todo, seen = [], [layer], {_name(layer)}
    while todo:
        nxt = []
        for x in todo:
            for k in _children(comp, x):
                if _name(k) not in seen:
                    seen.add(_name(k))
                    nxt.append(k)
        lvl = [k for k in nxt if is3d(k)]
        if lvl:
            levels.append(lvl)
        todo = nxt
    if not levels:
        _set_3d(layer, on)
        return ""
    stuck = [k.getDisplayName() for lvl in levels for k in lvl if not inherits(comp, k)]
    if stuck:
        return ("%s cannot be switched while %s, parented below it, is 3D and does not inherit the "
                "dimension (Autograph crashes on that). Switch %s to 2D first."
                % (layer.getDisplayName(), ", ".join(stuck), "it" if len(stuck) == 1 else "them"))
    import time
    from PySide6.QtCore import QTimer
    stages = [[_name(k) for k in lvl] for lvl in reversed(levels)] + [[_name(layer)]]
    until = time.monotonic() + (len(stages) + 1) * STAGE_MS / 1000.0 + SETTLE
    for st in stages:
        for n in st:
            PENDING[n] = until
    gen = _GEN[0]
    last = len(stages) - 1

    def run(i):
        if gen != _GEN[0]:
            return
        try:
            proj = Autograph.app.getActiveProject()
            if proj is None or proj.isClosingProject():
                return
            log("dimension: stage %d of %d: %s -> %s" % (i, last, stages[i], "3D" if (on and i == last) else "2D"))
            for n in stages[i]:
                x = comp.getLayerByUniqueName(n)
                if x is not None and x.param("enable3D") is not None:
                    _set_3d(x, on if i == last else False)
            log("dimension: stage %d done" % i)
        except Exception:
            pass
    run(0)
    for i in range(1, len(stages)):
        QTimer.singleShot(i * STAGE_MS, lambda i=i: run(i))
    return ""


def busy():
    """True while a staged switch of switch_dimension is running. The panels skip their polls
    meanwhile: with the Attributes panel polling, the staged switch back to 2D crashed
    Autograph in five test runs out of five; with it paused, in none (2026-12-04; the read that
    does it was not found)."""
    if not PENDING:
        return False
    import time
    now = time.monotonic()
    return any(t > now for t in PENDING.values())
