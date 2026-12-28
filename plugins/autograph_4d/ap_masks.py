"""The masks of a 2D layer as a list: what the mask box of the Attributes panel reads and edits.

Autograph gives a layer one mask picture (its ``mask`` Param), of which it reads the alpha. Several
masks are combined inside that picture:

- the Param's generator is a Constant named "Mask Base", all opaque or all transparent;
- every mask is a Merge modifier on the Param, in the order of the list. Its Foreground is the
  mask's picture (a Layer Image for a layer, a project item, a generator), its Mode says how the
  mask works on what is above it in the list (MODES), its Enabled switch turns it on and off;
- a mask that is read by its brightness, or inverted, has a Shuffle, or an Invert, at the end of
  the modifiers of that Foreground.

What the list starts from is one rule for every list (START): the whole layer, so that a mask
does the same wherever it stands (a Subtract cuts its area out, an Intersect keeps only its area,
a Union brings back what a mask above it took away). The earlier rule, by the first mask that is
on, is still there to switch back to (``settle``).

A mask can move with the masked layer or stay where it is in the composition. Autograph has one
switch for the whole mask (Transform Mask). For single masks that switch is off and each mask that
follows has a "Transform (Raster)" modifier named "Mask Follow" on its picture, whose transform is
driven by the layer's own: measured in captures of the viewer, that moves and scales the picture
exactly as Transform Mask does. When every mask follows, it is Autograph's switch again and no
modifier (``set_follow``).

All of this is plain Autograph: the Inspector shows and edits it, and it renders without the
plugin. Nothing is recognised by where it came from, so a mask made in the Inspector is listed as
well: a picture put straight onto the mask Param is the first mask, and it only gets a Merge of its
own when an edit needs one (``_own_merge``); modifiers of other kinds (a Blur) are listed too.

An entry is told by ``at``: its place in the Param's modifier list, or GENERATOR for the picture
put straight onto the Param. The functions that edit push undo commands and leave it to the caller
to put them into one step.
"""
import Autograph

INV = Autograph.KeyFrame.InvalidTime
GENERATOR = -1
BASE_NAME = "Mask Base"

# How a mask works on the ones above it: (id, label, the Merge's mode, whether a list that starts
# with it starts from nothing (True) or from the whole layer; only for START = "first"), the icon
# among Autograph's own). To offer another way, add a line; the mode is an entry of the Merge's
# Mode menu, and has to give the wanted alpha.
MODES = [
    ("union", "Union", "SourceOver", True, "Path/PathUnion"),
    ("subtract", "Subtract", "DestinationOut", False, "Path/PathDifference"),
    ("intersect", "Intersect", "DestinationIn", False, "Path/PathIntersect"),
    ("exclude", "Exclude", "XOR", True, "Path/PathExclude"),
]
# What of a mask's picture counts: (id, label, by its brightness, inverted).
CHANNELS = [
    ("alpha", "Alpha", False, False),
    ("alphaInv", "Alpha Inverted", False, True),
    ("luma", "Luma", True, False),
    ("lumaInv", "Luma Inverted", True, True),
]
LUMA = "LuminanceRec709"
# What a list of masks starts from: "whole" = always the whole layer; "first" = the whole layer
# when the first mask that is on takes away (Subtract, Intersect), nothing when it adds.
START = "whole"
DEFAULT_MODE = "subtract"       # of a new mask
# a picture put straight onto the Param shows the layer only where it is: over the whole layer
# that is an Intersect
NATIVE_MODE = "intersect" if START == "whole" else "union"
FOLLOW, FOLLOW_NAME = "Autograph.Transform2DModifier", "Mask Follow"
_COLOR_SWITCHES = ("process_red", "process_green", "process_blue")

_kept = []      # effects made here: Autograph crashes when one it still uses is collected


def release():
    """The project is closing: none of its objects may be used any more."""
    del _kept[:]


# ------------------------------------------------------------------ reading

def _has(effect, *names):
    try:
        return all(effect.param(n) is not None for n in names)
    except Exception:
        return False


def _value(effect, name, default=None):
    p = effect.param(name) if effect is not None else None
    if p is None:
        return default
    try:
        return p.getValues(INV)[0]
    except Exception:
        return default


# Effects are recognised by the Params that only their class has (an Effect tells its class only
# since Autograph 2027.1).
def is_merge(effect):
    return _has(effect, "foreground", "rod_type", "mode")


def is_layer_image(effect):
    return _has(effect, "layerSource", "which", "layer")


def is_base(effect):
    """Whether a generator is the Constant that a list of masks starts from. It is told by its name,
    which a copied layer and a preset keep."""
    return effect is not None and effect.getDisplayName() == BASE_NAME and _has(effect, "color", "output_format_mode")


def _is_luma(effect):
    return _has(effect, "source_b", "output_premult") and str(_value(effect, "alpha", "")).startswith("Luminance")


def _is_invert(effect):
    return _has(effect, "infinite", "process_alpha") and bool(_value(effect, "process_alpha")) \
        and not any(_value(effect, n) for n in _COLOR_SWITCHES)


def _is_follow(effect):
    return effect.getDisplayName() == FOLLOW_NAME and _has(effect, "transform", "motionBlurSettings")


def _follow_mods(fg):
    return [m for m in _mods(fg).getModifiers() if _is_follow(m) and m.enabled]


def linked_layer(gen):
    """The layer that a Layer Image shows, or None."""
    link = gen.param("layer")
    try:
        return link.getLinkedLayer()
    except AttributeError:          # 2027.0
        return link.getGeneratorEffect(0)


def _mods(p):
    return p.getModifiersList(0)


def _channel_mods(fg):
    """([Shuffles that read the brightness], [Inverts of the alpha]) of a mask's picture."""
    mods = _mods(fg).getModifiers()
    return [m for m in mods if _is_luma(m) and m.enabled], [m for m in mods if _is_invert(m) and m.enabled]


def _channel(fg):
    luma, inverts = _channel_mods(fg)
    want = bool(luma), len(inverts) % 2 == 1
    return next(c[0] for c in CHANNELS if (c[2], c[3]) == want)


class Entry:
    """One line of the box. ``kind``: "mask", or "modifier" for one that is no mask (a Blur, which
    works on the masks above it). ``source``: the generator that gives the picture (None: empty).
    ``mode``: an id of MODES, or the Merge's own mode when it is another one."""
    __slots__ = ("at", "kind", "effect", "source", "enabled", "mode", "channel", "follow")

    def __init__(self, at, kind, effect, source, enabled, mode="", channel="", follow=False):
        self.at, self.kind, self.effect, self.source = at, kind, effect, source
        self.enabled, self.mode, self.channel = bool(enabled), mode, channel
        self.follow = bool(follow)      # has a Mask Follow of its own (Transform Mask is apart)


def entries(p):
    """What the mask Param ``p`` holds, in the order in which it works. Changes nothing."""
    out = []
    g = p.getGeneratorEffect(0)
    if g is not None and not is_base(g):
        out.append(Entry(GENERATOR, "mask", g, g, _value(g, "enabled", True), NATIVE_MODE, "alpha"))
    for i, m in enumerate(_mods(p).getModifiers()):
        if is_merge(m):
            fg = m.param("foreground")
            mode = _value(m, "mode", "")
            out.append(Entry(i, "mask", m, fg.getGeneratorEffect(0), m.enabled,
                             next((x[0] for x in MODES if x[2] == mode), mode), _channel(fg), bool(_follow_mods(fg))))
        else:
            out.append(Entry(i, "modifier", m, None, m.enabled))
    return out


# ------------------------------------------------------------------ editing

def _make(class_id):
    e = Autograph.Effect(class_id)
    _kept.append(e)
    return e


def _put(effect, name, value, undo=True):
    """``undo`` is False for an effect that is not in the project yet: putting it there is the step."""
    effect.param(name).setValue(value, INV, 0, undo)


def layer_picture(layer):
    """A Layer Image of ``layer`` with its transform and modifiers. It shows a hidden layer too."""
    g = _make("Autograph.GetLayerImageGenerator")
    _put(g, "layerSource", "LinkedLayer", False)
    _put(g, "which", "SourceWithEffects", False)
    link = g.param("layer")
    if hasattr(link, "setLinkedLayer"):
        link.setLinkedLayer(layer, False)
    else:
        link.setGeneratorEffect(layer, 0, False)
    return g


def takes(p, picture):
    """Whether Autograph lets this picture (a generator, a project item) mask the layer: not when
    it uses the layer itself, however indirectly."""
    effect = picture if isinstance(picture, Autograph.Effect) else picture.getMainEffectInstance()
    return effect is not None and bool(p.canSetGeneratorEffect(effect, 0))


def _set_base(p, empty):
    """Make the base transparent (``empty``) or opaque; without one it is made."""
    want = 0.0 if empty else 1.0
    g = p.getGeneratorEffect(0)
    if g is None:
        g = _make("Autograph.ConstantGenerator")
        g.setDisplayName(BASE_NAME)
        for i in range(4):
            g.param("color").setValue(want, INV, i, False)
        p.setGeneratorEffect(g, 0, True)
        return
    color = g.param("color")
    for i, v in enumerate(color.getValues(INV)):
        if v != want:
            color.setValue(want, INV, i, True)


def settle(p):
    """After an edit: give the list the base that its first mask needs, and take the base away with
    the last entry."""
    g = p.getGeneratorEffect(0)
    if g is not None and not is_base(g):
        return                      # a picture put straight onto the Param is what the list starts from
    found = entries(p)
    if not found:
        if g is not None:
            _kept.append(g)
            p.setGeneratorEffect(None, 0, True)
        return
    if START == "whole":
        _set_base(p, False)
        return
    first = next((e for e in found if e.kind == "mask" and e.enabled), None)
    _set_base(p, first is not None and next((x[3] for x in MODES if x[0] == first.mode), True))


def _merge(p, picture, at, mode, name, on=True):
    """Insert a Merge with this picture at the place ``at``."""
    m = _make("Autograph.MergeModifier")
    m.setDisplayName(name)
    _put(m, "mode", next(x[2] for x in MODES if x[0] == mode), False)
    if not on:
        _put(m, "enabled", False, False)
    _mods(p).insertModifier(m, at, True)
    m.param("foreground").setGeneratorEffect(picture, 0, True)


def _own_merge(p):
    """Give a picture that was put straight onto the Param a Merge like every other mask has; the
    picture itself moves over, with all its settings."""
    g = p.getGeneratorEffect(0)
    if g is None or is_base(g):
        return
    _kept.append(g)
    on = bool(_value(g, "enabled", True))
    p.setGeneratorEffect(None, 0, True)
    _set_base(p, True)
    if not on:                      # the switch of the mask is the Merge's now
        _put(g, "enabled", True)
    _merge(p, g, 0, NATIVE_MODE, g.getDisplayName(), on)


def add(p, picture, name, before=None, mode=DEFAULT_MODE, layer=None, follow=None):
    """Add a mask: ``picture`` is a generator or a project item that the Param ``takes``.
    ``before``: the ``at`` of the entry to put it in front of, None for the end. ``follow``
    (with the masked ``layer``): whether it moves with that layer. Returns the new entry's
    ``at``."""
    if before == GENERATOR:
        _own_merge(p)
        before = 0
    if p.getGeneratorEffect(0) is None:
        _set_base(p, True)
    at = _mods(p).getNumModifiers() if before is None else before
    _merge(p, picture, at, mode, name)
    settle(p)
    if layer is not None and follow is not None:
        set_follow(layer, p, at, follow)
    return at


def _option(layer, name):
    group = layer.param("maskOptions")
    if group is None:
        return None
    try:
        kids = group.getParamList()         # a form group keeps its Params in a list
    except AttributeError:
        kids = group.getParams()
    return next((q for q in kids if q.getUniqueName() == name), None)


def follows_all(layer):
    """Autograph's own switch: every mask moves with the layer."""
    q = _option(layer, "transformMask")
    return bool(q.getValues(INV)[0]) if q is not None else False


def set_follow(layer, p, at, on):
    """Make one mask move with the masked layer, or stay in the composition; the others keep
    what they do."""
    m, at = _merge_at(p, at)
    if not is_merge(m):
        return
    everyone = follows_all(layer)
    want = {e.at: (everyone or e.follow) for e in entries(p) if e.kind == "mask" and e.at != GENERATOR}
    want[at] = bool(on)
    together = all(want.values())
    q = _option(layer, "transformMask")
    if q is not None and bool(q.getValues(INV)[0]) != together:
        q.setValue(together, INV, 0, True)
    for i, yes in want.items():
        fg = _mods(p).getModifierAtIndex(i).param("foreground")
        have = _follow_mods(fg)
        if yes and not together and not have:
            t = _make(FOLLOW)
            t.setDisplayName(FOLLOW_NAME)
            _mods(fg).addModifier(t, True)
            t.param("transform").setDriverParam(layer.param("transform"), -1, -1, True)
        elif have and (together or not yes):
            for old in have:
                _kept.append(old)
                _mods(fg).removeModifier(old, True)


def _merge_at(p, at):
    """The Merge of an entry, and its place now."""
    if at == GENERATOR:
        _own_merge(p)
        at = 0
    return _mods(p).getModifierAtIndex(at), at


def remove(p, at):
    if at == GENERATOR:
        _kept.append(p.getGeneratorEffect(0))
        p.setGeneratorEffect(None, 0, True)
        if _mods(p).getNumModifiers():
            _set_base(p, True)
    else:
        _kept.append(_mods(p).getModifierAtIndex(at))
        _mods(p).removeModifier(at, True)
    settle(p)


def set_enabled(p, at, on):
    m, _at = _merge_at(p, at)
    _put(m, "enabled", bool(on))
    settle(p)


def set_mode(p, at, mode):
    m, _at = _merge_at(p, at)
    if is_merge(m):
        _put(m, "mode", next(x[2] for x in MODES if x[0] == mode))
    settle(p)


def set_channel(p, at, channel):
    _id, _label, luma, inverted = next(c for c in CHANNELS if c[0] == channel)
    m, _at = _merge_at(p, at)
    if not is_merge(m):
        return
    fg = m.param("foreground")
    if _channel(fg) == channel:
        return
    mods = _mods(fg)
    for old in [x for group in _channel_mods(fg) for x in group]:
        _kept.append(old)
        mods.removeModifier(old, True)
    if luma:
        s = _make("Autograph.ShuffleModifier")
        s.setDisplayName("Mask Luma")
        _put(s, "alpha", LUMA, False)
        mods.addModifier(s, True)
    if inverted:
        v = _make("Autograph.InvertEffect")
        v.setDisplayName("Mask Invert")
        for n in _COLOR_SWITCHES:
            _put(v, n, False, False)
        _put(v, "process_alpha", True, False)
        _put(v, "infinite", True, False)       # else only the picture's own rectangle is inverted
        mods.addModifier(v, True)


def own(p):
    """Before an edit of several entries: give a picture put straight onto the Param its Merge.
    Returns by how much every ``at`` grew (GENERATOR becomes 0 with it)."""
    g = p.getGeneratorEffect(0)
    if g is None or is_base(g):
        return 0
    _own_merge(p)
    return 1


def move_many(p, ats, before):
    """Put several entries, in their order, in front of the entry ``before`` (None: at the end).
    No GENERATOR among them (``own`` first). Returns their new places."""
    mods = _mods(p)
    n = mods.getNumModifiers()
    moving = sorted(a for a in set(ats) if 0 <= a < n)
    rest = [i for i in range(n) if i not in moving]
    pos = len(rest) if before is None else len([i for i in rest if i < before])
    want = rest[:pos] + moving + rest[pos:]
    now = list(range(n))
    for j, which in enumerate(want):
        cur = now.index(which)
        if cur != j:
            mods.moveModifier(cur, j, True)
            now.insert(j, now.pop(cur))
    settle(p)
    return list(range(pos, pos + len(moving)))


def move(p, at, before):
    """Put an entry in front of the entry ``before`` (None: at the end)."""
    if GENERATOR in (at, before):
        _own_merge(p)                   # everything after it moves on by one
        at = at + 1
        before = before + 1 if before is not None else None
    n = _mods(p).getNumModifiers()
    to = n if before is None else before
    if to > at:
        to -= 1
    if to != at:
        _mods(p).moveModifier(at, to, True)
    settle(p)
