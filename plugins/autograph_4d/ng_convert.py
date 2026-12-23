"""New graphs: empty ones, and compositions taken apart into nodes.

Each layer becomes one node that keeps its transform, animation and modifiers. Its blend mode,
opacity and in and out point go to a Merge node, its mask and its parent become nodes on its left.
"""
import Autograph

import ng_graph as G
import ng_wires as W
from ng_graph import GraphError, IMAGE, INV, LANE, STEP, keep, put, undo_step, value
from ng_nodes import Graph
from ng_read import ADJUST, HIDDEN, LAYER, MERGED, OUTPUT, PARENT, TRANSFORM
from ng_log import log


def _follow(param, other):
    """Give ``param`` the value of ``other``, and a link to it when it changes over time."""
    if G.is_animated(other):
        param.setDriverParam(other, -1, -1, True)
    else:
        param.setValue(other.getValues(0.0)[0], INV, 0, True)


def _moves(layer):
    """Whether a 2D layer's transform does anything (a parent counts)."""
    t = layer.param("transform")
    if t.getModifiersList(0).getNumModifiers():
        return True
    rest = {"position": 0.0, "scale": 1.0, "anchorPoint": 0.0, "rotation": 0.0, "skew": 0.0}
    for name, r in rest.items():
        p = t.param(name)
        for d in range(p.numDimensions):
            if p.getValues(0.0)[d] != r or p.getCurve(d).getKeyFrameCount() or p.getGeneratorEffect(d) is not None:
                return True
    return False


def _is_flat(layer):
    p = layer.param("source")
    return p is not None and p.dataType == IMAGE and not value(layer, "enable3D", False)


class _Converter:
    """Takes the copy ``comp`` of a composition apart into nodes. The layers stand in a row, the
    lowest on the left, with masks and parents beside them; the merges stand below the row."""

    def __init__(self, comp):
        self.comp = comp
        G.store(comp, {"v": G.VERSION, "nodes": {}})
        self.g = Graph(comp)
        self.notes = []             # what could not be kept, for the user
        self.lane = 0
        self.trunk = []             # the nodes that stand in one column below the layers
        self.merge_node = None      # the Merge that the next layer can simply be added to

    def place(self, layer, kind, step=0):
        return self.g.place(layer.getUniqueName(), kind, self.lane * LANE, step * STEP)

    def parents(self, layers):
        """Unique names of the layers without a picture that others are parented to."""
        out = set()
        for l in layers:
            if not _is_flat(l):
                continue
            for m in l.param("transform").getModifiersList(0).getModifiers():
                p = m.param("parent")
                driver = p.getDriverParam(0) if p is not None and m.getClassID() == PARENT else None
                owner = driver[0].getParentEffect() if driver and driver[0] is not None else None
                if owner is not None:
                    out.add(owner.getUniqueName())
        return {l.getUniqueName() for l in layers if l.getUniqueName() in out and _is_flat(l) and G.source_of(l) is None}

    def mask(self, layer, name):
        """The layer's mask as a node plugged into its left. Returns the node to use from here on."""
        uid = layer.getUniqueName()
        p = layer.param("mask")
        shape = p.getGeneratorEffect(0)
        if shape is None or not value(layer, "enableMask", True):
            return uid
        keep(shape)
        p.setGeneratorEffect(None, 0, True)
        m = W.new_layer(self.comp, name + " Mask")
        m.param("source").setGeneratorEffect(shape, 0, True)
        mods = p.getModifiersList(0)
        for x in mods.getModifiers():
            mods.removeModifier(keep(x), True)
            W.mods_of(m.param("source")).addModifier(x, True)
        self.place(m, LAYER, -0.8)
        mode = "DestinationOut" if value(layer, "invertMask", False) else "DestinationIn"
        with_layer, early = value(layer, "transformMask", True), not value(layer, "transformBeforeModifiers", True)
        if with_layer or not _moves(layer):
            if _moves(layer) and not early:
                m.param("transform").setDriverParam(layer.param("transform"), -1, -1, True)
            # else it is laid on before the layer is moved, and moves along
            self.g.set_mask(uid, m.getUniqueName(), mode)
            return uid
        # the mask stays where it is while the layer moves: it has to come after the layer
        new = self.place(W.new_layer(self.comp, name + " Masked"), MERGED, 1)
        self.g.add_picture(new, uid)
        self.g.set_mask(new, m.getUniqueName(), mode)
        return new

    def merge(self, under, over, layer, name, mode=None):
        """The layer's blending with everything below it: mode, opacity, in and out point."""
        if mode is None:
            mode = value(layer, "blendMode", "SourceOver")
            if value(layer, "preserveUnderlyingTransparency", False):
                if mode == "SourceOver":
                    mode = "SourceAtop"
                else:
                    self.notes.append("%s: Preserve Underlying Transparency is not kept" % name)
        if self.merge_node is None or self.merge_node != under:
            self.merge_node = self.place(W.new_layer(self.comp, "Merge"), MERGED)
            if under:
                self.g.add_picture(self.merge_node, under)
            self.trunk.append(self.merge_node)
        m = self.g.add_picture(self.merge_node, over, own=True)
        m.setDisplayName(name)
        put(m, "mode", mode)
        put(m, "use_alpha_screen", bool(value(layer, "maskAlpha", True)))
        _follow(m.param("mix_with_source"), layer.param("opacity"))
        if self.comes_and_goes(layer):
            # Linking the Merge's own "enabled" changes its value but not the picture.
            x = keep(Autograph.Effect("Autograph.MathOpModifier"))
            m.param("mix_with_source").getModifiersList(0).addModifier(x, True)
            put(x, "op", "Multiply")
            x.param("other").setDriverParam(layer.param("animatedVisibility"), -1, -1, True)
        return self.merge_node

    def comes_and_goes(self, layer):
        """Whether the layer is missing during a part of the composition (a Layer Image shows it
        all the same)."""
        p = layer.param("animatedVisibility")
        if p.getGeneratorEffect(0) is not None or p.getCurve(0).getKeyFrameCount() > 2:
            return True
        shift = layer.param("time_offset")
        if G.is_animated(shift) or value(layer, "enableTimeRemap", False) or value(layer, "outputSpeed", 1.0) != 1.0:
            return True
        start = -shift.getValues(0.0)[0]
        end = start + self.comp.duration - 0.5 / (self.comp.framerate or 25.0)
        return not (p.getValues(start)[0] and p.getValues((start + end) / 2)[0] and p.getValues(end)[0])

    def plain(self, layer):
        """Whether the layer goes into the picture as it is: full opacity, all the time."""
        o = layer.param("opacity")
        return (value(layer, "blendMode", "SourceOver") in ("SourceOver", "Copy") and not G.is_animated(o)
                and o.getValues(0.0)[0] == 1.0 and not self.comes_and_goes(layer))

    def region(self, layer, name):
        """The node whose picture limits an adjustment layer, or '' when it covers everything."""
        g = G.source_of(layer)
        everything = g is None or (g.getClassID() == "Autograph.ConstantGenerator" and not _moves(layer)
                                   and value(g, "output_format_mode") in ("unbounded", "compFormat"))
        masked = layer.param("mask").getGeneratorEffect(0) is not None and value(layer, "enableMask", True)
        if everything and not masked:
            self.place(layer, HIDDEN)
            return ""
        self.place(layer, LAYER)
        put(layer, "isAdjustmentLayer", False)      # as a Layer Image it would show nothing
        uid = self.mask(layer, name)
        self.lane += 1
        return uid

    def adjustment(self, layer, name, running):
        """An adjustment layer: a node with its modifiers that the picture so far runs through."""
        uid = self.place(W.new_layer(self.comp, name), ADJUST)
        self.trunk.append(uid)
        self.g.add_picture(uid, running)
        mods = W.mods_of(layer.param("source"))
        for m in mods.getModifiers():
            mods.removeModifier(keep(m), True)
            self.g.put_modifier(uid, m)
        region = self.region(layer, name)
        if region and len(self.g.user_mods(uid)) == 1 and self.g.mask_params(uid) and self.plain(layer):
            self.g.set_mask(uid, region)
            return uid
        if not region and self.plain(layer):
            return uid
        if region:
            # several modifiers: what they made is cut out as a whole and laid over the picture
            new = self.place(W.new_layer(self.comp, name + " Area"), MERGED)
            self.trunk.append(new)
            self.g.add_picture(new, uid)
            self.g.set_mask(new, region)
            uid = new
        self.merge_node = None
        return self.merge(running, uid, layer, name, "SourceOver" if region else "Copy")

    def run(self):
        """Make nodes of all layers, from the lowest up, and wire them."""
        comp, g = self.comp, self.g
        layers = [keep(l) for l in comp.getLayers()]        # bottom to top
        parents = self.parents(layers)
        running = ""            # the node that holds the picture so far
        for layer in layers:
            name, uid = layer.getDisplayName(), layer.getUniqueName()
            shown = bool(value(layer, "visible", True)) and not value(layer, "isGuideLayer", False)
            flat, source = _is_flat(layer), None
            put(layer, "visible", False)
            if flat:
                source = G.source_of(layer)
            if uid in parents:
                self.place(layer, TRANSFORM)
                self.lane += 1
                continue
            adjust = flat and bool(value(layer, "isAdjustmentLayer", False))
            if adjust and shown and running and W.mods_of(layer.param("source")).getNumModifiers():
                running = self.adjustment(layer, name, running)
                continue
            if not flat or adjust or source is None:
                if not flat:
                    self.notes.append("%s: 3D layers are left out of the graph" % name)
                self.place(layer, HIDDEN)
                continue
            self.place(layer, LAYER)
            top = self.mask(layer, name)
            if shown:
                running = top if not running and self.plain(layer) else self.merge(running, top, layer, name)
            self.lane += 1
        me = self.place(W.new_layer(comp, "Graph Out"), OUTPUT)
        if running:
            g.add_picture(me, running)
        g.show_out(me)
        # What comes after the layers stands in one column below the middle of them.
        x, below = max(0, self.lane - 1) / 2 * LANE, max([e["y"] for e in g.nodes.values()] or [0])
        for i, u in enumerate(self.trunk + [me]):
            g.nodes[u].update(x=round(x), y=round(below + (i + 1.2) * STEP))
        g.store()


def _host(target, item, name):
    host = keep(Autograph.Layer2D(item))
    target.addLayer(host, True)
    host.setDisplayName("Node Graph: " + name)
    return host


def create(project, item, target=None):
    """Make a graph from the composition ``item`` and, with ``target``, a layer there that shows it.

    Returns (graph composition, host layer or None, notes). The composition itself is not changed:
    the graph works on a copy. One undo removes the layer and turns the copy back into a plain
    composition, which stays in the Project panel."""
    if item is None or not G.is_comp(item.getMainEffectInstance()):
        raise GraphError("Choose a composition first.")
    if G.is_graph(item.getMainEffectInstance()):
        raise GraphError("%s is a node graph already." % item.getDisplayName())
    name = item.getDisplayName()
    # The copy is made outside the undo step: undoing a duplication fails once something in the
    # copy was changed. Everything else has to be recorded, because the undo stack is what keeps a
    # modifier alive between two lists.
    copy = keep(project.duplicateProjectItems([item], None, False)[0])
    copy.setDisplayName(name + " Graph")
    comp = keep(copy.getMainEffectInstance())
    with undo_step(project, "New Node Graph Layer") as step:
        conv = _Converter(comp)
        step.reverts = True
        conv.run()
        host = _host(target, copy, name) if target is not None else None
    log("graph made from %r: %d nodes%s" % (name, len(conv.g.nodes), "".join("; " + n for n in conv.notes)))
    return comp, host, conv.notes


def create_empty(project, target=None):
    """A graph with only a Graph Out, in the format of ``target``, and a layer there that shows it."""
    name = G.free_name("Node Graph", {i.getDisplayName() for i in project.getAllProjectItems()})
    comp = keep(project.createComposition(None, False))
    if target is not None:
        G.copy_format(target, comp)
    comp.getProjectItem().setDisplayName(name)
    with undo_step(project, "New Node Graph Layer") as step:
        G.store(comp, {"v": G.VERSION, "nodes": {}})
        step.reverts = True
        g = Graph(comp)
        g.show_out(g.place(W.new_layer(comp, "Graph Out").getUniqueName(), OUTPUT, 0, 3 * STEP))
        g.store()
        host = _host(target, comp.getProjectItem(), name) if target is not None else None
    return comp, host, []
