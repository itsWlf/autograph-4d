"""Grouping: nodes go into a new node folder, which takes their place.

The layers themselves move into the folder's composition, so whatever is on them stays, and so does
every wire between them (Autograph keeps those links). Only what crosses the border is made anew:

- A folder takes one picture, or several that lie on each other. So one node outside may feed the
  group at any number of places, and several may when their pictures lie on each other in one node.
- It puts out one picture. So one node of the group may be used outside at any number of places, and
  several may when their pictures lie on each other in one node.
- A Transform node that is followed across the border gets a stand-in on the other side, which is
  linked to it and looks like it there. A modifier that is shared across it keeps its values for
  itself.

No value may be linked to one on a layer that moves at the moment when it moves, or shared with one:
Autograph then takes the compositions for dependent on each other in a circle, and froze at the next
picture. So all such links are taken off before and put on again after, also those that the user made
and those on layers that are no nodes; they work across compositions too.

A layer keeps its unique name, which is the node's id, when it moves. (When the name is taken there,
Autograph gives it another but does not find it by that one. So nothing is added to the folder before.)
"""
import ng_folder as F
import ng_graph as G
import ng_wires as W
from ng_graph import GraphError, keep, put
from ng_nodes import Graph
from ng_read import FOLDER, FX, HIDDEN, INPUT, OUTPUT, SOURCES, TRANSFORM, feed_of


def group(graph, uids):
    """Returns (id of the folder node, note)."""
    uids = [u for u in graph.ids() if u in uids and graph.kind(u) not in (INPUT, OUTPUT)]
    if not uids:
        raise GraphError("Select the nodes that go into the folder. Graph Out and Folder In stay where they are.")
    comes, goes = graph.border(uids)
    sources = _check_way_in(graph, uids, [x for x in comes if not _is_link(x[1])])
    exits = _check_way_out(graph, [x for x in goes if not _is_link(x[2])])
    comp = F.make(graph.comp)
    feed = F.new_feed(graph.comp, comp.getProjectItem().getDisplayName())
    with graph.step("Group into Node Folder"):
        return _Grouping(graph, Graph(comp), uids, comes, goes).run(feed, sources, exits)


def _is_link(key):
    """Whether a wire is a link between values and not a picture."""
    return key == "transform" or key.startswith("mod:")


def _is_retimed(layer):
    usual = {"time_offset": 0.0, "enableTimeRemap": False, "outputSpeed": 1.0}
    return any(G.value(layer, name, v) != v for name, v in usual.items())


def _names(graph, uids):
    return ", ".join(graph.title(u) for u in uids)


def _each_once(uids):
    """``uids``, each once, in the order in which they come."""
    return list(dict.fromkeys(uids))


def _check_way_in(graph, uids, comes):
    """The nodes outside whose pictures the group takes; raises when a folder cannot take them."""
    sources = _each_once(s for _u, _k, s in comes)
    if len(sources) > 1 and not (all(k.isdigit() for _u, k, _s in comes) and len({u for u, _k, _s in comes}) == 1):
        raise GraphError("These nodes take the pictures of %d others (%s), and a node folder has one input. "
                         "Select all but one of those too." % (len(sources), _names(graph, sources)))
    between = [s for s in sources if graph.upstream(s) & set(uids)]
    if between:
        raise GraphError("%s lies between these nodes. Select it too." % _names(graph, between))
    return sources


def _check_way_out(graph, goes):
    """The nodes of the group whose pictures are used outside; raises when a folder cannot put them out."""
    exits = _each_once(s for s, _u, _k in goes)
    if len(exits) > 1 and not (all(k.isdigit() for _s, _u, k in goes) and len({u for _s, u, _k in goes}) == 1):
        raise GraphError("The pictures of %d of these nodes (%s) are used in different places, and a node folder "
                         "puts out one." % (len(exits), _names(graph, exits)))
    return exits


class _Grouping:
    """One group: ``outer`` is the graph, ``inner`` the one in the new folder."""

    def __init__(self, outer, inner, uids, comes, goes):
        self.outer, self.inner, self.uids, self.comes, self.goes = outer, inner, uids, comes, goes
        self.folder_in, self.folder_out = inner.of_kind(INPUT)[0], inner.of_kind(OUTPUT)[0]
        self.notes = []

    def run(self, feed, sources, exits):
        outer, inner, uids = self.outer, self.inner, self.uids
        places = [(outer.nodes[u]["x"], outer.nodes[u]["y"]) for u in uids]
        self.left, self.right = min(x for x, _y in places), max(x for x, _y in places)
        self.top, self.bottom = min(y for _x, y in places), max(y for _x, y in places)
        middle = (self.left + self.right) / 2
        me = F.instance(outer, inner.comp, feed, middle, (self.top + self.bottom) / 2)
        inner.nodes[self.folder_in].update(x=round(middle), y=self.top - G.STEP)
        inner.nodes[self.folder_out].update(x=round(middle), y=self.bottom + G.STEP)

        couples = self._part_couples()
        self.comes, self.goes = outer.border(uids)      # what was shared may be called otherwise now
        link = self._take_links_off()
        merges = self._use_outside(me, exits)
        take_in = self._take_from_outside(me, sources)
        self._move()
        take_in()
        link()
        for uid, name, src in couples:
            W.share(inner.own(src), inner.mod(uid, name))
            inner.nodes[uid].setdefault("mods", {})[name] = src
        self._put_out(exits, merges)

        outer.show_out(outer.out())
        outer.store()
        inner.store()
        # a graph that is the inside of a folder itself may be shown by several nodes
        note = F.sync([inner.comp] + ([outer.comp] if outer.of_kind(INPUT) else []))
        return me, "; ".join(_each_once(self.notes + ([note] if note else [])))

    # -------------------------------------------------------------- links between values

    def _part_couples(self):
        """End what modifiers share across the border: those that were plugged into a node become copies.
        Returns [(id, name of its modifier, id of the modifier node)] of the couples that are in the
        group as a whole. Those have to be joined again, because Autograph parts them when they move."""
        outer = self.outer
        outer.note_deleted(self.uids)
        across = [(u, k[4:]) for u, k, _s in self.comes if k.startswith("mod:")]
        across += [(u, k[4:]) for _s, u, k in self.goes if k.startswith("mod:")]
        for u, name in across:
            at = [m.getUniqueName() for _i, m in outer.user_mods(u)].index(name)
            copy = keep(W.copy_of(outer.mod(u, name)))
            outer.unplug(u, "mod:" + name)
            outer.put_modifier(u, copy, at)
            self.notes.append("%s on %s no longer shares its values with the modifier node on the other side of the folder"
                              % (copy.getDisplayName(), outer.title(u)))
        # a layer that was deleted in the panel is still there, and may share something from before
        own = [outer.own(u) for u in self.uids if outer.kind(u) == FX and outer.own(u) is not None]
        for p in [l.param("source") for l in outer.comp.getLayers() if outer.kind(l.getUniqueName()) == HIDDEN] if own else ():
            for m in W.mods_of(p).getModifiers() if p is not None else ():
                if any(m.getClassID() == o.getClassID() and W.shares(m, o) for o in own):
                    W.mods_of(p).removeModifier(keep(m), True)
        return [(u, name, src) for u in self.uids for name, src in outer.shared(u).items()]

    def _take_links_off(self):
        """Take off every link to or from a value on the layers that move. Returns a function that puts
        them on again."""
        outer, inner = self.outer, self.inner
        wires = [(u, s, inner) for u, k, s in self.comes if k == "transform"]
        wires += [(u, s, outer) for s, u, k in self.goes if k == "transform"]
        across = {}         # {the Param that follows: (the Transform node, the graph that it needs one in)}
        for u, s, graph in wires:
            mods, i, _src = outer.parent(u)
            across[mods.getModifierAtIndex(i).param("parent")] = s, graph
        nodes = {s: (outer.layer(s), dict(outer.nodes[s])) for s, _graph in across.values()}

        moving = {outer.layer(u) for u in self.uids}
        graphs = G.graphs(outer.project)
        comps = [comp for _item, comp, _data in graphs] + [feed_of(u.layer) for u in F.survey(graphs) if u.feed]
        found = [x for x in W.value_links([l for c in comps for l in c.getLayers()]) if x[0] in moving or x[3] in moving]
        links = [(p, d, other, e) for _layer, p, d, _source, other, e in found]
        if any((layer in moving) != (source in moving) and source is not None and _is_retimed(source)
               for layer, _p, _d, source, _other, _e in found):
            self.notes.append("The picture can look different: a link across the border of the folder does not "
                              "follow the time offset of its layer")
        for p, d, _other, _e in links:
            keep(p).setDriverParam(None, d, -1, True)       # (an undo restores it only with the dimension)

        def again():
            made = {}
            for p, d, other, e in links:
                if p in across:
                    s, graph = across[p]
                    if (s, graph) not in made:
                        made[s, graph] = self._stand_in(graph, *nodes[s], len(made))
                    other = made[s, graph]
                p.setDriverParam(keep(other), d, e, True)
        return again

    def _stand_in(self, graph, layer, node, n):
        """A Transform node in ``graph`` that is linked to the one on ``layer`` in the other graph. Returns
        its transform."""
        l = W.new_layer(graph.comp, layer.getDisplayName())
        x, y = (node["x"], node["y"]) if graph is self.outer else (self.left - G.LANE, self.top + n * G.STEP)
        uid = graph.place(l.getUniqueName(), TRANSFORM, x, y)
        if node.get("color"):
            graph.nodes[uid]["color"] = node["color"]
        l.param("transform").setDriverParam(layer.param("transform"), -1, -1, True)
        self.notes.append("%s is in both graphs now; the one %s the folder follows the other"
                          % (layer.getDisplayName(), "outside" if graph is self.outer else "in"))
        return l.param("transform")

    # -------------------------------------------------------------- pictures

    def _use_outside(self, me, exits):
        """Wire the folder ``me`` to where the nodes ``exits`` were used. Returns the Merges of their
        pictures when they were laid on each other there, for the Folder Out."""
        outer = self.outer
        if len(exits) > 1:
            reader = next(u for _s, u, k in self.goes if not _is_link(k))
            at, merges = self._lift(reader, exits)
            W.lay_on(outer.main(reader), outer.layer(me), at)
            W.settle(outer.main(reader))
            return merges
        for _s, u, k in self.goes:
            if k.isdigit():
                outer.replace_picture(u, int(k), me)
            elif k == "mask":
                outer.set_mask(u, me)
            elif k.startswith("x:"):
                outer.plug(me, u, k)
        return []

    def _take_from_outside(self, me, sources):
        """Wire what came into the group to the folder ``me``. Returns a function that wires the group
        to the Folder In once it is in there."""
        outer, inner = self.outer, self.inner
        wired = [(u, k) for u, k, _s in self.comes if not _is_link(k)]
        if len(sources) > 1:
            reader = wired[0][0]
            p = outer.main(reader)
            at, merges = self._lift(reader, sources)
            self._lay(outer.main(me), merges)

            def wire():
                W.lay_on(p, inner.layer(self.folder_in), at)
                W.settle(p)
            return wire
        ends = []
        for u, k in wired:
            ends += self._ends_of(u, k)
        for p, _merge in ends:
            p.setGeneratorEffect(None, 0, True)
        for u, k in wired:
            if k == "mask" and "mask" in outer.nodes[u]:
                outer.nodes[u]["mask"] = self.folder_in
        if sources:
            outer.add_picture(me, sources[0])

        def wire():
            for p, merge in ends:
                p.setGeneratorEffect(W.ref(inner.layer(self.folder_in)), 0, True)
                if merge is not None:
                    G.rename(outer.project, merge, inner.title(self.folder_in))
        return wire

    def _ends_of(self, uid, key):
        """[(the Param that the wire ``key`` goes into, the Merge that is named after it or None)]."""
        outer = self.outer
        if key.isdigit():
            m = outer.pictures(uid)[int(key)][1]
            return [(outer.main(uid) if m is None else m.param("foreground"), m)]
        if key == "mask":
            own = outer.parts(uid).mask
            return [(own[1].param("foreground"), None)] if own else [(p, None) for p in outer.mask_params(uid)]
        return [(p, None) for k, _label, p in outer.extras(uid) if k == key]

    def _put_out(self, exits, merges):
        """Wire the group to the Folder Out. What is used nowhere is laid on each other there."""
        inner = self.inner
        if not exits:
            exits = [u for u in inner.ids() if inner.kind(u) not in (INPUT, OUTPUT)
                     and (inner.kind(u) in SOURCES + (FOLDER,) or inner.pictures(u)) and not any(inner.readers(u))]
            exits.sort(key=lambda u: (inner.nodes[u]["x"], inner.nodes[u]["y"]))
        if exits:
            inner.drop_picture(self.folder_out, 0)      # a new folder passes on what comes in
        if merges:
            self._lay(inner.main(self.folder_out), merges)
        else:
            for u in exits:
                inner.add_picture(self.folder_out, u)

    # -------------------------------------------------------------- pictures that lie on each other

    def _lift(self, uid, srcs):
        """Take the pictures of the nodes ``srcs`` off a node. Returns (the place in the modifier list
        where one that stands for them has to go, their Merges from the lowest up)."""
        graph = self.outer
        p = graph.main(uid)
        W.sweep(p)
        W.spread(p)
        stack = [(i, m, graph.uid_of(l) in srcs) for i, m, l in W.Parts(p).stack]
        mine = [(i, m) for i, m, is_mine in stack if is_mine]
        first = [is_mine for _i, _m, is_mine in stack].index(True)
        together = mine[-1][0] - mine[0][0] == len(mine) - 1
        # laid on each other first and then on the rest, only normal pictures look the same
        if not together or (first > 0 and any(G.value(m, "mode") != "SourceOver" for _i, m in mine)):
            self.notes.append("The picture can look different: the pictures of %s in %s are now laid on each other "
                              "before they meet the others there" % (_names(graph, srcs), graph.title(uid)))
        for _i, m in mine:
            W.mods_of(p).removeModifier(keep(m), True)
        return mine[-1][0] - len(mine) + 1, [m for _i, m in mine]

    def _lay(self, p, merges):
        """Put the pictures of these Merges below those that the Param ``p`` has."""
        W.spread(p)
        for n, m in enumerate(merges):
            W.mods_of(p).insertModifier(m, n, True)
        W.settle(p)

    # -------------------------------------------------------------- the layers

    def _move(self):
        """Move the layers into the folder."""
        outer, inner = self.outer, self.inner
        layers = {u: keep(outer.layer(u)) for u in self.uids}
        for l in layers.values():
            if G.value(l, "visible"):
                put(l, "visible", False)        # it was soloed
        for l in layers.values():
            outer.comp.removeLayer(l, True)
        for u, l in layers.items():
            inner.comp.addLayer(l, True)
            inner.nodes[u] = outer.nodes.pop(u)
            inner.nodes[u].pop("mods", None)        # run() stores those that stay
