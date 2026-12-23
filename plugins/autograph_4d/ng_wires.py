"""What wires, masks and shared modifiers are made of in Autograph.

The pictures that run into a node are kept in one Param (its layer's source). A single one is the
Param's generator, a Layer Image. As soon as there are several, the generator is an empty picture
and each of them a Merge modifier at the start of the Param's modifier list, from the lowest up. So
all are alike.

When the user deletes a layer in the Timeline, the Layer Images that show it stay, without a layer,
and Autograph then renders nothing at all of whatever uses one, directly or further down. cut() puts
something harmless in the place of such a dead wire, and revive() puts the wire back when an undo
has brought the layer back.

The modifiers that the user sees on a node follow those. Two more that they do not see are told by
their names: MASK keeps of the picture what the mask covers, HIDE keeps nothing of it. Parts is the
one place that takes such a list apart.
"""
import Autograph

import ng_graph as G
from ng_graph import IMAGE, INV, LAYER_IMAGE, keep, make_effect, put, value
from ng_log import log

MERGE = "Autograph.MergeModifier"
MASK, HIDE = "ngMask", "ngHide"
GONE = "ngGone"         # the empty picture that stands in for a wire whose layer was deleted


# ------------------------------------------------------------------ a wire

def ref(layer, undo=True):
    """A Layer Image that shows ``layer`` with its transform and modifiers."""
    g = keep(Autograph.Effect(LAYER_IMAGE))
    put(g, "layerSource", "LinkedLayer", undo)
    put(g, "which", "SourceWithEffects", undo)
    g.param("layer").setLinkedLayer(layer, undo)
    return g


def is_wire(effect):
    """Whether a generator is a wire, also when its layer was deleted."""
    return effect is not None and effect.getClassID() == LAYER_IMAGE and value(effect, "layerSource") == "LinkedLayer"


def linked(p):
    """The layer whose picture is wired into the image Param ``p``, or None."""
    g = p.getGeneratorEffect(0) if p is not None else None
    return g.param("layer").getLinkedLayer() if is_wire(g) else None


def nothing(undo=True):
    """A picture with nothing in it. Without any picture a layer's modifiers would not run."""
    g = make_effect("Autograph.ConstantGenerator")
    put(g, "output_format_mode", "compFormat", undo)
    for i in range(4):
        g.param("color").setValue(0.0, INV, i, undo)
    return g


def mods_of(p):
    return p.getModifiersList(0)


# [(graph, Param, the modifier to switch off meanwhile or None, the wire)] of what cut() took out in
# this session. An undo that brings a layer back links the old wire to it again, wherever it is.
_cut = []


def is_dead(p):
    g = p.getGeneratorEffect(0)
    return is_wire(g) and g.param("layer").getLinkedLayer() is None


def cut(comp, p, modifier, empty):
    """Take a dead wire out of ``p``; ``empty``: a picture is needed there. Not an undo step."""
    _cut.append((comp, p, modifier, keep(p.getGeneratorEffect(0))))
    g = nothing(False) if empty else None
    if g is not None:
        g.setUniqueName(GONE)
    p.setGeneratorEffect(g, 0, False)
    if modifier is not None:
        put(modifier, "enabled", False, False)


def revived(comp):
    """What cut() took out of the graph ``comp`` and has its layer again."""
    return [x for x in _cut if x[0] is comp and x[3].param("layer").getLinkedLayer() is not None]


def revive(comp):
    """Put those wires back, unless something else is there now. Not an undo step."""
    for x in revived(comp):
        _cut.remove(x)
        _comp, p, modifier, wire = x
        now = p.getGeneratorEffect(0)
        if now is None or now.getUniqueName().startswith(GONE):
            p.setGeneratorEffect(ref(wire.param("layer").getLinkedLayer(), False), 0, False)
            if modifier is not None:
                put(modifier, "enabled", True, False)


def release():
    """The project is closing."""
    del _cut[:]
    _couples.clear()


def _shown(p):
    """(whether ``p`` holds a wire or what stands in for one, the layer that it shows or None)."""
    g = p.getGeneratorEffect(0)
    if is_wire(g):
        return True, g.param("layer").getLinkedLayer()
    return g is not None and g.getUniqueName().startswith(GONE), None


class Parts:
    """What a layer's picture Param holds.

    ``direct``: its only picture is the generator itself; ``first`` is the layer that it shows.
    ``stack``: [(place, Merge, layer)] of the pictures that have a Merge, from the lowest up. A layer
    is None when it was deleted, also after cut(). ``mods``: [(place, modifier)] of what the user sees. ``mask``:
    (place, Merge, layer) or None; ``hide``: (place, Merge) or None. With ``wired`` False the Param
    takes no pictures, and all modifiers but the last two are the user's."""

    def __init__(self, p, wired=True):
        self.param, self.list = p, mods_of(p)
        self.direct, self.first = _shown(p) if wired else (False, None)
        self.stack, self.mods, self.mask, self.hide = [], [], None, None
        for i, m in enumerate(self.list.getModifiers()):
            name = m.getUniqueName()
            if name.startswith(MASK):
                self.mask = i, m, linked(m.param("foreground"))
            elif name.startswith(HIDE):
                self.hide = i, m
            else:
                may_be = wired and not self.mods and m.getClassID() == MERGE
                is_one, layer = _shown(m.param("foreground")) if may_be else (False, None)
                if is_one:
                    self.stack.append((i, m, layer))
                else:
                    self.mods.append((i, m))

    def place(self, n):
        """Where in the list a modifier has to go to be the user's n-th."""
        if n < len(self.mods):
            return self.mods[n][0]
        before = self.mods or self.stack
        return before[-1][0] + 1 if before else 0


# ------------------------------------------------------------------ several pictures in a Param

def lay_on(p, layer, at, undo=True):
    """Insert the picture of ``layer`` at the place ``at`` of the modifier list. The Merge is named
    after the layer, so that the Inspector shows which one it is for."""
    m = make_effect(MERGE)
    m.setDisplayName(layer.getDisplayName())
    m.param("foreground").setGeneratorEffect(ref(layer, undo), 0, undo)
    mods_of(p).insertModifier(m, at, undo)
    put(m, "mode", "SourceOver", undo)
    return m


def sweep(p):
    """Take out the pictures whose layer was deleted."""
    q = Parts(p)
    for _i, m, layer in q.stack:
        if layer is None:
            q.list.removeModifier(keep(m), True)


def spread(p, undo=True):
    """Give every picture a Merge of its own, which is what several need."""
    q = Parts(p)
    if q.direct or p.getGeneratorEffect(0) is None:
        p.setGeneratorEffect(nothing(undo), 0, undo)
        if q.first is not None:
            lay_on(p, q.first, 0, undo)


def settle(p):
    """After pictures were taken out: wire the only one that is left straight in, unless its Merge
    has settings."""
    q = Parts(p)
    if q.direct:
        return
    if not q.stack:
        p.setGeneratorEffect(None, 0, True)
    elif len(q.stack) == 1 and is_plain(q.stack[0][1]):
        _i, m, layer = q.stack[0]
        q.list.removeModifier(keep(m), True)
        p.setGeneratorEffect(ref(layer), 0, True)
    elif p.getGeneratorEffect(0) is None:
        p.setGeneratorEffect(nothing(), 0, True)


def is_plain(merge):
    mix = merge.param("mix_with_source")
    return value(merge, "mode") == "SourceOver" and value(merge, "enabled", True) and not G.is_animated(mix) \
        and mix.getValues(0.0)[0] == 1.0 and merge.param("mask").getGeneratorEffect(0) is None


# ------------------------------------------------------------------ modifiers

_inputs = {}        # class id -> (whether it takes a mask, names of its other picture inputs)


def image_inputs(m):
    """(whether the modifier ``m`` takes a mask, [names of the other Params that take a picture]).
    The same for every modifier of a class, and slow to find out."""
    cls = m.getClassID()
    if cls not in _inputs:
        mask = m.param("mask")
        _inputs[cls] = mask is not None and mask.dataType == IMAGE, [
            p.getUniqueName() for p in m.getParams()
            if type(p).__name__ == "FormGroupParam" and p.getUniqueName() != "mask" and p.dataType == IMAGE
            and p.param("cropAndRasterize") is not None]
    return _inputs[cls]


def _own_params(m):
    """The Params of a modifier that it can share. Whether it is on, and its mask, are its own."""
    return [p for p in m.getParams() if type(p).__name__ != "FormParam" and p.getUniqueName() not in ("enabled", "mask")]


def _share(params, b, undo):
    for p in params:
        q = b.param(p.getUniqueName())
        try:
            if q is not None:
                q.shareParamWith(p, -1, -1, undo)
        except (ValueError, RuntimeError, TypeError) as e:
            log("%s: %s is not shared: %s" % (b.getDisplayName(), p.getUniqueName(), e))


def share(a, b, undo=True):
    """Give the modifier ``b`` the values of ``a`` and keep them the same from now on, in both
    directions."""
    _share(_own_params(a), b, undo)


def shares(a, b):
    """Whether share() was done for two modifiers of a class."""
    for p in _own_params(a):
        group = p.getSharedParams()
        if group:
            q = b.param(p.getUniqueName())
            return any(other is q for other, _dimension in group)
    return False


# Deleting a layer ends what its modifiers share with others, and an undo does not bring that back.
# {(graph, id of the node, name of its modifier): [the modifier, the one that it shares its values
# with, whether a layer of the two was deleted since]}, for as long as the project is open.
_couples = {}


def note_couple(key, m, own):
    """``m`` was seen to share its values with ``own``."""
    known = _couples.get(key)
    if known is None or known[0] is not m or known[1] is not own:
        _couples[key] = [m, own, False]


def note_deletion(key):
    if key in _couples:
        _couples[key][2] = True


def were_parted(key, m, own):
    """Whether the two shared their values until a layer was deleted, and are both there again."""
    known = _couples.get(key)
    return known is not None and known[2] and known[0] is m and known[1] is own and not shares(m, own)


def copy_values(a, b):
    """Give ``b``, a layer's transform or a loose modifier, the values, animation and pictures of
    ``a``. Not an undo step. (Sharing and parting again is the one way that copies everything.)"""
    _share([p for p in a.getParams() if type(p).__name__ != "FormParam"], b, False)
    unshare(b)


def copy_of(m):
    """A loose modifier that is like ``m`` in everything and shared with nothing."""
    new = make_effect(m.getClassID())
    copy_values(m, new)
    new.setDisplayName(m.getDisplayName())
    return new


def unshare(owner):
    for p in owner.getParams():
        if type(p).__name__ != "FormParam":
            try:
                p.unshare(-1)
            except (ValueError, RuntimeError, TypeError):
                pass        # it was not shared


def value_links(layers):
    """[(layer, Param, dimension, layer, Param, its dimension)]: every value on the ``layers`` that is
    linked to another, whoever made the link: the second drives the first. On generators and modifiers
    too. The second layer is None when it is not among ``layers``. Slow: some 25 ms for each layer."""
    links, home = [], {}
    for layer in layers:
        todo = [layer]
        while todo:
            owner = todo.pop()
            if isinstance(owner, Autograph.Effect):
                home[owner] = layer
            for p in owner.getParams():
                kind, dims = type(p).__name__, p.numDimensions
                if kind in ("FormParam", "Transform3DParam"):
                    continue
                todo += [p] if p.getParams() else []
                drivers = [p.getDriverParam(d) for d in range(dims)]
                links += [(layer, p, d, *x) for d, x in enumerate(drivers) if x and x[0] is not None]
                for g in (p.getGeneratorEffect(d) for d in range(dims)):
                    # (what a Layer Image shows is a layer too, and is looked at by itself)
                    if g is not None and g not in home and g.getProjectItem() is None and not isinstance(g, Autograph.LayerBase):
                        todo.append(g)
                # Not all lists of modifiers may be read: that of a value with several dimensions gets its
                # form by it, and after that of a switch Autograph brought back a modifier elsewhere that
                # had been taken off.
                if dims == 1 and kind in ("DoubleParamBase", "FormGroupParam", "Transform2DParam"):
                    mods = p.getModifiersList(0)
                    todo += mods.getModifiers() if mods is not None else []

    def home_of(p):
        while p is not None and p.getParentEffect() is None:
            p = p.getParentParam()
        return home.get(p.getParentEffect()) if p is not None else None
    return [(layer, p, d, home_of(other), other, e) for layer, p, d, other, e in links]


def new_layer(comp, name):
    """A hidden layer without a picture, for a new node."""
    l = keep(Autograph.Layer2D())
    comp.addLayer(l, True)
    l.setDisplayName(name)
    l.setUniqueName("ng " + name)
    put(l, "visible", False)
    return l
