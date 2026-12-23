"""What the other panels of Autograph 4D drop on a node graph: layers out of the Outliner and
presets out of the Presets panel. (Project items and files are ng_folder.drop.)

Layers come in as copies, through the Timeline's clipboard, so that everything on them is kept:
keyframes, modifiers, generators. The original stays where it is. A copy becomes what
ng_convert makes of such a layer when it takes a composition apart: a layer node with its mask
as a node on its left, a Transform node for a layer without a picture, an Adjustment node for an
adjustment layer. Dropped on a wire, a layer is laid over the picture there with its own blend
mode and opacity; on the board those are not used (a wire leaves them out), and the user is told.

Presets: a modifier preset goes among the modifiers of the node it is dropped on, or becomes a
modifier node (several: a row of them, wired in their order; on a wire they go into it). A
generator preset becomes a layer node, or the new source of the layer node it is dropped on. A
layer preset becomes a node like a dragged layer. The effects are made and filled in by the code
that does it for the Attributes panel (pp_backend's engine).
"""
import Autograph

import ng_convert
import ng_graph as G
import ng_wires as W
from ng_graph import GraphError, LANE, STEP, keep, put, value
from ng_log import log
from ng_read import ADJUST, LAYER, PARENT, TRANSFORM

IMAGE_TYPE = "Image"        # the data type's name in a preset


def _name_of(comp):
    """The unique name of a composition's project item; '' for none (or one that is gone)."""
    item = comp.getProjectItem() if comp is not None else None
    return item.getUniqueName() if item is not None else ""


class _Taker(ng_convert._Converter):
    """The converter's handling of one layer (its mask, its blending), for layers that come into
    a graph that exists: they stand in a row from where they were dropped."""

    def __init__(self, graph, x, y):
        self.comp, self.g, self.notes = graph.comp, graph, []
        self.lane, self.trunk, self.merge_node = 0, [], None
        self.x, self.y = round(x), round(y)

    def place(self, layer, kind, step=0):
        return self.g.place(layer.getUniqueName(), kind, self.x + self.lane * LANE, self.y + round(step * STEP))

    def blend(self, m, layer, name):
        """Give the Merge ``m`` of a picture the layer's blend mode, opacity and in and out point
        (what ng_convert._Converter.merge does for a composition's layers)."""
        mode = value(layer, "blendMode", "SourceOver")
        if value(layer, "preserveUnderlyingTransparency", False):
            if mode == "SourceOver":
                mode = "SourceAtop"
            else:
                self.notes.append("%s: Preserve Underlying Transparency is not kept" % name)
        m.setDisplayName(name)
        put(m, "mode", mode)
        put(m, "use_alpha_screen", bool(value(layer, "maskAlpha", True)))
        ng_convert._follow(m.param("mix_with_source"), layer.param("opacity"))
        if self.comes_and_goes(layer):
            x = keep(Autograph.Effect("Autograph.MathOpModifier"))
            m.param("mix_with_source").getModifiersList(0).addModifier(x, True)
            put(x, "op", "Multiply")
            x.param("other").setDriverParam(layer.param("animatedVisibility"), -1, -1, True)


def _cut_outside_links(layers, notes):
    """Take off every link from these layers to a value on a layer that is not among them: they
    were copied out of another composition, and a link back into it can make Autograph take the
    two compositions for dependent on each other in a circle (ng_group.py). A parent that stayed
    behind goes too."""
    cut = set()
    for layer, p, d, other, _q, _e in W.value_links(layers):
        if other is None:
            keep(p).setDriverParam(None, d, -1, True)
            cut.add(layer.getDisplayName())
    for layer in layers:
        mods = layer.param("transform").getModifiersList(0)
        for m in mods.getModifiers():
            p = m.param("parent") if m.getClassID() == PARENT else None
            if p is not None and not (p.getDriverParam(0) or [None])[0]:
                mods.removeModifier(keep(m), True)
                cut.add(layer.getDisplayName())
    for name in sorted(cut):
        notes.append("%s: its links to layers that were not dragged along are gone" % name)


def _in_graph(graph, layer):
    return layer is not None and graph.comp.getLayerByUniqueName(layer.getUniqueName()) is layer


def _cut_outside_pictures(graph, layers, notes):
    """A Layer Image on a copied layer that shows a layer which stayed behind in the other
    composition: the graph has no node for it, and a picture taken from the composition that shows
    the graph would run in a circle. The source gets an empty picture, any other input none."""
    cut = set()
    for layer in layers:
        src = layer.param("source")
        spots = [(src, True), (layer.param("mask"), False)]
        for m in W.mods_of(src).getModifiers():
            has_mask, names = W.image_inputs(m)
            spots += [(m.param(n), False) for n in names] + ([(m.param("mask"), False)] if has_mask else [])
        for p, main in spots:
            g = p.getGeneratorEffect(0) if p is not None else None
            if W.is_wire(g) and not _in_graph(graph, W.linked(p)):
                keep(g)
                p.setGeneratorEffect(W.nothing() if main else None, 0, True)
                cut.add(layer.getDisplayName())
    for name in sorted(cut):
        notes.append("%s: it showed a layer that was not dragged along; that picture is gone" % name)


def _take_in(graph, layers, x, y, wire, notes):
    """Make nodes of layers that are in the graph's composition already and are no nodes yet.
    ``wire``: (node, key of the picture) they were dropped on. Returns the ids to select."""
    taker = _Taker(graph, x, y)
    ids, tops = [], []          # tops: (node whose picture stands for the layer, the layer, its name)
    for layer in layers:
        name = layer.getDisplayName()
        put(layer, "visible", False)
        if value(layer, "isAdjustmentLayer", False):
            mods = W.mods_of(layer.param("source"))
            if not mods.getNumModifiers():
                notes.append("%s: an adjustment layer without modifiers does nothing in a graph" % name)
                graph.comp.removeLayer(layer, True)
                continue
            uid = taker.place(W.new_layer(graph.comp, name), ADJUST)
            for m in mods.getModifiers():
                mods.removeModifier(keep(m), True)
                graph.put_modifier(uid, m)
            if layer.param("mask").getGeneratorEffect(0) is not None or G.source_of(layer) is not None:
                notes.append("%s: the area of the adjustment layer is not kept; plug a mask into the node" % name)
            graph.comp.removeLayer(layer, True)
            ids.append(uid)
            tops.append((uid, None, name))
        elif G.source_of(layer) is None:
            ids.append(taker.place(layer, TRANSFORM))
        else:
            uid = taker.place(layer, LAYER)
            top = taker.mask(layer, name)
            ids.append(uid)
            tops.append((top, layer, name))
            if not wire and not taker.plain(layer):
                notes.append("%s: its blend mode, opacity and in and out point are not used on the board; "
                             "drop it on a wire, or set them on the Merge it goes into" % name)
        taker.lane += 1
    over = int(wire[1]) + 1 if wire else 0
    for top, layer, name in tops if wire else ():
        if layer is None:               # an Adjustment passes the picture on: into the wire
            graph.insert([top], *wire)
            continue
        m = graph.add_picture(wire[0], top, over)
        if m is not None:
            taker.blend(m, layer, name)
        over += 1
    notes.extend(taker.notes)
    return ids


def _loops(graph, layer):
    """Whether a layer shows this graph, directly or deeper."""
    me = _name_of(graph.comp)
    item = G.source_item(layer)
    e = item.getMainEffectInstance() if item is not None else None
    return item is not None and (item.getUniqueName() == me or (G.is_comp(e) and G.uses(e, me)))


def drop_layers(graph, timeline, layers, source_comp, x, y, wire=None):
    """Copies of layers of another composition as nodes of the graph. Returns (ids, [layer names
    that were pasted, for the caller's record of the two undo steps], notes).

    Autograph's own paste is an undo step of its own and would end one that is open, so the rest
    is a second one (as in ng_folder.paste). The Timeline has to show the composition that is
    copied from and then the graph; it is put back to what it showed, with its selection."""
    notes, good = [], []
    source_comp = source_comp or timeline.activeComposition
    source = _name_of(source_comp)
    if not source or graph.project.getItemByName(source) is None:
        raise GraphError("The composition of the dragged layers is not there any more.")
    if source == _name_of(graph.comp):
        raise GraphError("These layers are nodes of this graph already.")
    for l in layers:
        name = l.getDisplayName()
        if source_comp.getLayerByUniqueName(l.getUniqueName()) is None:
            notes.append("%s is not in its composition any more" % name)
        elif not isinstance(l, Autograph.Layer2D) or not ng_convert._is_flat(l):
            notes.append("%s: 3D layers, cameras and lights are left out of a graph" % name)
        elif _loops(graph, l):
            notes.append("%s shows this graph, so the graph cannot show it" % name)
        else:
            good.append(l)
    if not good:
        return [], [], notes
    project, was = graph.project, timeline.activeComposition
    selected = [r.model[0] for r in timeline.getSelectedRows()] if was is not None else []
    new = []
    try:
        if was is None or _name_of(was) != _name_of(source_comp):
            timeline.activeComposition = source_comp
        text = timeline.getClipboard([timeline.getRow(l) for l in good], []).getText()
        timeline.activeComposition = graph.comp
        before = {l.getUniqueName() for l in graph.comp.getLayers()}
        timeline.setSelectedRows([])
        timeline.applyClipboardToSelection(Autograph.TimelineClipboard(text))
        new = [keep(l) for l in graph.comp.getLayers() if l.getUniqueName() not in before]
        if len(new) != len(good):
            raise GraphError("Autograph pasted %d of %d layers." % (len(new), len(good)))
        pasted = [l.getUniqueName() for l in new]
        with graph.step("Add Layers to Node Graph"):
            _cut_outside_links(new, notes)
            _cut_outside_pictures(graph, new, notes)
            ids = _take_in(graph, new, x, y, wire, notes)
            graph.store()
        pasted = [u for u in pasted if graph.has(u)]        # those that are nodes now
    except Exception:
        if new:
            project.undo()          # the paste itself; the second step has taken itself back
        raise
    finally:
        # back to what the Timeline showed, so that the Outliner stays where the drag began
        try:
            if was is not None and _name_of(timeline.activeComposition) != _name_of(was):
                timeline.activeComposition = was
                rows = [timeline.getRow(l) for l in selected if isinstance(l, Autograph.LayerBase)]
                timeline.setSelectedRows([r for r in rows if r is not None])
        except Exception as e:
            log("the Timeline could not be put back after a drop of layers: %s: %s" % (type(e).__name__, e))
    return ids, pasted, notes


# ------------------------------------------------------------------ presets

class _engine:
    """pp_backend's engine (an Attributes backend that never polls), set up for one edit of the
    graph: it makes an effect like the one of a preset, and gives an effect a preset's settings."""

    def __init__(self, graph, timeline):
        import pp_backend
        self.eng = pp_backend._apply_engine()
        self.graph, self.tl = graph, timeline

    def __enter__(self):
        e, tl = self.eng, self.tl
        e._tl = tl
        e._secs = tl.timecodeToSeconds(tl.currentTime) if tl is not None else 0.0
        e._targets = []
        e._stack_comp = self.graph.comp
        e._macro = True         # the graph's undo step is open: the engine opens none
        return self

    def __exit__(self, *_):
        e = self.eng
        e._tl, e._targets, e._stack_comp, e._macro = None, [], None, False

    def make(self, kind, data, miss):
        """A new effect like the preset's ("gen" / "mod"), or None (its name goes to ``miss``)."""
        new = self.eng._catalog.make_like(kind, data.get("name", ""), data.get("dtype", ""), data.get("arity", 1),
                                         data.get("classIds") or ())
        if new is None:
            miss.append(data.get("name", "?"))
        return keep(new) if new is not None else None

    def fill(self, effect, data, miss):
        self.eng._apply_snap(effect, data, 1, miss)


def _presets(refs_text):
    """[(category, preset, info)] of a drag from the Presets panel, in its order."""
    import ap_live
    import ap_presets
    pp = ap_live.get("presets")
    out = []
    for r in str(refs_text or "").splitlines():
        info = pp._by_ref.get(r.strip()) if pp is not None else None
        if info is None:
            continue
        preset = ap_presets.shared().get(info["pid"]) if "pid" in info else None
        out.append((info["cat"], preset, info))
    return out


def preset_kind(refs_text):
    """What a drag from the Presets panel would do on a graph: "mod", "gen", "layer", or '' when
    nothing in it can go into one (for the panel's drop area)."""
    for cat, preset, info in _presets(refs_text):
        if preset is not None and (cat == "layer" or (cat in ("gen", "mod") and info.get("dtype") == IMAGE_TYPE)):
            return cat
    return ""


def _is_3d(data):
    for e in data.get("params", []):
        if (e.get("path") or [""])[-1] == "enable3D" and (e.get("values") or [False])[0]:
            return True
    return False


def drop_presets(graph, timeline, refs_text, x, y, node="", at=-1, wire=None):
    """Presets dropped on the graph, as one undo step. ``node``: the node they were dropped on,
    ``at``: the place among its modifiers (-1: the end); ``wire``: (node, key) of the wire they
    were dropped on. Returns (ids of new nodes, [(node, name of a new modifier)], notes)."""
    found = _presets(refs_text)
    notes, mods, gens, layers = [], [], [], []
    for cat, preset, info in found:
        name = info["name"]
        if cat == "render":
            notes.append("%s is an output preset: those go to the Render Queue" % name)
        elif preset is None:
            notes.append("%s is not there any more" % name)
        elif cat == "layer":
            data = preset["data"]
            if (data.get("cls") or "Layer2D") != "Layer2D" or _is_3d(data):
                notes.append("%s: 3D layers, cameras and lights are left out of a graph" % name)
            else:
                layers.append(preset)
        elif info.get("dtype") != IMAGE_TYPE:
            notes.append("%s is for %s values, and a graph works on pictures" % (name, (info.get("dtype") or "other").lower()))
        else:
            (mods if cat == "mod" else gens).append(preset)
    if not (mods or gens or layers):
        return [], [], notes
    on_node = node if node and graph.has(node) else ""
    ids, tags, miss = [], [], []
    with graph.step("Add Presets to Node Graph" if len(mods) + len(gens) + len(layers) > 1 else "Add Preset to Node Graph"), \
            _engine(graph, timeline) as eng:
        col = 0                 # new nodes stand side by side
        # modifiers: on the node they were dropped on, else nodes in a row, wired in their order
        if mods and on_node and graph._takes_mods(on_node):
            for k, preset in enumerate(mods):
                m = eng.make("mod", preset["data"], miss)
                if m is None:
                    continue
                graph.put_modifier(on_node, m, None if at < 0 else at + k)
                eng.fill(m, preset["data"], miss)
                tags.append((on_node, m.getUniqueName()))
            graph.nodes[on_node]["open"] = True
        elif mods:
            # on a node that takes no modifiers (a modifier node): behind it, in its wires
            chain, behind = [], graph.usable(on_node)
            if behind:
                x, y, wire = graph.nodes[behind]["x"], graph.nodes[behind]["y"] + STEP, None
            for preset in mods:
                m = eng.make("mod", preset["data"], miss)
                if m is None:
                    continue
                uid = graph._modifier_node(m, x, y + len(chain) * STEP, chain[-1] if chain else behind)
                eng.fill(m, preset["data"], miss)
                G.rename(graph.project, graph.layer(uid), preset["name"])
                chain.append(uid)
            if chain and wire:
                graph.insert(chain, *wire)
            ids += chain
            col += 1 if chain else 0
        # generators: the source of the layer node they were dropped on (the first one), else nodes
        over = int(wire[1]) + 1 if wire else 0
        for k, preset in enumerate(gens):
            gen = eng.make("gen", preset["data"], miss)
            if gen is None:
                continue
            if k == 0 and on_node and graph.kind(on_node) == LAYER and not mods:
                p = graph.layer(on_node).param("source")
                keep(p.getGeneratorEffect(0))
                p.setGeneratorEffect(gen, 0, True)
                eng.fill(p.getGeneratorEffect(0), preset["data"], miss)
                continue
            l = W.new_layer(graph.comp, preset["name"])
            l.param("source").setGeneratorEffect(gen, 0, True)
            eng.fill(l.param("source").getGeneratorEffect(0), preset["data"], miss)
            uid = graph.place(l.getUniqueName(), LAYER, x + col * LANE, y)
            col += 1
            ids.append(uid)
            if wire and not mods:
                graph.add_picture(wire[0], uid, over)
                over += 1
        # layers: made in the graph's composition, then nodes like dragged layers
        if layers:
            import pp_backend
            made = []
            for preset in layers:
                layer, m = pp_backend.layer_from_preset(graph.project, graph.comp, preset, "top", timeline, G._keep)
                miss.extend(m)
                if layer is not None:
                    made.append(layer)
            ids += _take_in(graph, made, x + col * LANE, y, wire if not (mods or gens) else None, notes)
        graph.store()
    if miss:
        seen = []
        for m in miss:
            if m not in seen:
                seen.append(m)
        notes.append("not there or not made: %s" % ", ".join(str(m) for m in seen[:6]))
    return ids, tags, notes
