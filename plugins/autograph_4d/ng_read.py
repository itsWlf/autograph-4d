"""Reading a graph: what each kind of layer means as a node, and what is wired to what.

A node takes pictures on its upper edge and data on its left one:

- **Pictures** lie on top of each other from left to right (ng_wires.py says how they are kept). A
  layer has no such input: it brings its own picture.
- **Data.** What is plugged in decides: a Transform node becomes the parent of the node's
  transform; a modifier node gives the node a modifier of its own whose values are shared with it;
  the picture of any other node is a mask.

GraphReader changes nothing; Graph in ng_nodes.py builds on it.
"""
import functools
import heapq

import Autograph

import ng_graph as G
import ng_wires as W
from ng_graph import GraphError, value

PARENT = "Autograph.ParentTransform2DModifier"
MODE_NAMES = {"SourceOver": "Normal", "DestinationIn": "Mask", "DestinationOut": "Inverted Mask"}

LAYER, FX, MERGED, ADJUST, TRANSFORM = "layer", "fx", "merge", "adjust", "transform"
FOLDER, INPUT, OUTPUT, HIDDEN = "folder", "input", "output", "hidden"
KINDS = (LAYER, FX, MERGED, ADJUST, TRANSFORM, FOLDER, INPUT, OUTPUT, HIDDEN)

SOURCES = (LAYER, INPUT)                # these take no pictures
PASSIVE = (FX, ADJUST, TRANSFORM)       # hidden, these let the picture through instead of showing nothing


# ------------------------------------------------------------------ the layer of a folder node

# The graph inside a folder is a composition. Each node that shows it has a small composition of its
# own, the feed, that holds the pictures on its upper edge (ng_folder.py).

def input_param(effect):
    """The picture input of a folder's composition, or of a generator that shows one."""
    found = G.first_params(effect, "FormGroupParam")
    return next((p for p in found if p.getDisplayName() == "In"), found[-1] if found else None)


def comp_in(p):
    """The composition that an image Param shows, or None."""
    g = p.getGeneratorEffect(0) if p is not None else None
    item = g.getProjectItem() if g is not None else None
    e = item.getMainEffectInstance() if item is not None else None
    return e if G.is_comp(e) else None


def inner(layer):
    """The composition inside a folder node, or None."""
    return comp_in(layer.param("source"))


def feed_of(layer):
    """The feed of a folder node, or None."""
    g = layer.param("source").getGeneratorEffect(0)
    return comp_in(input_param(g)) if g is not None else None


def is_folder(comp):
    """Whether a composition is the inside of a folder."""
    data = G.load(comp)
    return data is not None and folder_data(data)


def folder_data(data):
    return any(e["k"] == INPUT for e in data["nodes"].values())


# ------------------------------------------------------------------ the graph

def looking(method):
    """For methods that only look at the graph: while one runs, each layer is taken apart once."""
    @functools.wraps(method)
    def run(self, *args):
        if self._looked is not None:
            return method(self, *args)
        self._looked = {}
        try:
            return method(self, *args)
        finally:
            self._looked = None
    return run


class GraphReader:
    """One graph, for the length of one call (see ng_graph.py). A node's id is the unique name of
    its layer."""

    def __init__(self, comp):
        self.comp = comp
        self.project = comp.getProject()
        self.data = G.load(comp)
        if self.data is None:
            raise GraphError("This composition holds no node graph that this version of the plug-in can read.")
        self.nodes = self.data["nodes"]
        self._looked = None             # {("own" or "in", id): Parts} while a method is looking()
        self.broken = {}                # {id: why} of nodes that could not be looked at (see _any, read)
        # A node is a 2D layer of a kind that is known. An entry that says otherwise (the text was
        # changed by hand) is none: such a layer has no picture Param to read. Graph.store()
        # then writes the data without it.
        no_nodes = {l.getUniqueName() for l in comp.getLayers() if not isinstance(l, Autograph.Layer2D)}
        for uid in [u for u, e in self.nodes.items() if e["k"] not in KINDS or u in no_nodes]:
            del self.nodes[uid]
        if self.data.pop("v2", None):
            for uid, e in self.nodes.items():       # the first version called a merge an effect
                if e["k"] == FX and self.has(uid) and not self.user_mods(uid):
                    e["k"] = MERGED

    # -------------------------------------------------------------- nodes and their layers

    def layer(self, uid):
        l = self.comp.getLayerByUniqueName(uid) if uid else None
        if l is None:
            raise GraphError("That node is no longer there.")
        return l

    def has(self, uid):
        return uid in self.nodes and self.comp.getLayerByUniqueName(uid) is not None

    def kind(self, uid):
        return self.nodes.get(uid, {}).get("k", HIDDEN)

    def ids(self):
        """Every node, from the lowest layer to the highest."""
        return [u for u in (l.getUniqueName() for l in self.comp.getLayers()) if self.kind(u) != HIDDEN]

    def of_kind(self, kind):
        return [u for u in self.ids() if self.kind(u) == kind]

    def uid_of(self, layer):
        """The id of a layer that a link names, or '' when it is no node of this graph. A copy of
        the graph has layers of the same names, so the name alone does not tell."""
        if layer is None:
            return ""
        name = layer.getUniqueName()
        return name if self.kind(name) != HIDDEN and self.comp.getLayerByUniqueName(name) is layer else ""

    def title(self, uid):
        return self.layer(uid).getDisplayName()

    def _parts(self, key, find):
        if self._looked is None:
            return find()
        if key not in self._looked:
            self._looked[key] = find()
        return self._looked[key]

    def parts(self, uid):
        """What the node's own layer holds."""
        wired = self.kind(uid) not in SOURCES + (FOLDER,)
        return self._parts(("own", uid), lambda: W.Parts(self.layer(uid).param("source"), wired))

    def source(self, uid):
        """The generator of the node's own layer, or None."""
        return self._parts(("source", uid), lambda: self.layer(uid).param("source").getGeneratorEffect(0))

    def main(self, uid):
        """The Param that a node's pictures go into, or None."""
        kind = self.kind(uid)
        if kind in SOURCES:
            return None
        if kind != FOLDER:
            return self.layer(uid).param("source")
        feed = feed_of(self.layer(uid))
        layers = feed.getLayers() if feed is not None else []
        return layers[0].param("source") if layers else None

    def inputs(self, uid):
        """What the Param of main() holds, or None."""
        if self.kind(uid) != FOLDER:
            return None if self.kind(uid) in SOURCES else self.parts(uid)

        def find():
            p = self.main(uid)
            return W.Parts(p) if p is not None else None
        return self._parts(("in", uid), find)

    # -------------------------------------------------------------- what is wired in

    def pictures(self, uid):
        """[(id of the node, its Merge or None when it is the only one)] from the lowest up."""
        q = self.inputs(uid)
        if q is None:
            return []
        found = [(self.uid_of(q.first), None)] + [(self.uid_of(l), m) for _i, m, l in q.stack]
        return [(src, m) for src, m in found if src]

    def extras(self, uid):
        """[(key, label, Param)]: pictures that a node's modifiers take besides the node's own and
        their masks, such as the map of a Displace."""
        out, alone = [], self.kind(uid) == FX
        for _i, m in self.user_mods(uid)[:1 if alone else None]:
            for n in W.image_inputs(m)[1]:
                p = m.param(n)
                if alone:
                    out.append(("x:" + n, p.getDisplayName(), p))
                else:
                    label = "%s: %s" % (m.getDisplayName(), p.getDisplayName())
                    out.append(("x:%s:%s" % (m.getUniqueName(), n), label, p))
        return out

    def mask(self, uid):
        """The node that is plugged in as a mask. Modifier nodes and Adjustments are limited by
        their modifiers' own masks; an Adjustment that has none yet remembers it in its data."""
        if self.kind(uid) not in (FX, ADJUST):
            q = self.parts(uid).mask
            return self.uid_of(q[2]) if q else ""
        params = self.mask_params(uid)
        for p in params:
            src = self.uid_of(W.linked(p))
            if src:
                return src
        src = self.nodes[uid].get("mask", "")
        return src if src and self.has(src) and not params else ""

    def mask_params(self, uid):
        return [m.param("mask") for _i, m in self.user_mods(uid) if W.image_inputs(m)[0]]

    def parent(self, uid):
        """(the modifier list of the node's transform, place, id) of the Transform node that it
        follows; place -1 when there is none."""
        mods = W.mods_of(self.layer(uid).param("transform"))
        for i, m in enumerate(mods.getModifiers()):
            if m.getClassID() == PARENT:
                driver = m.param("parent").getDriverParam(0)
                src = self.uid_of(driver[0].getParentEffect()) if driver and driver[0] is not None else ""
                if self.kind(src) == TRANSFORM:
                    return mods, i, src
        return mods, -1, ""

    def _couples(self, uid):
        """[(name of a modifier, the modifier, id of a modifier node, its modifier)] that share their
        values according to the data. It may speak of a modifier that the user has deleted, and
        another may have its name now."""
        known = self.nodes[uid].get("mods")
        if not known:
            return []
        there = {m.getUniqueName(): m for _i, m in self.user_mods(uid)}
        pairs = [(n, there[n], s, self.own(s)) for n, s in known.items() if n in there and self.has(s) and self.kind(s) == FX]
        return [(n, m, s, own) for n, m, s, own in pairs if own is not None and m.getClassID() == own.getClassID()]

    def shared(self, uid):
        """{name of a modifier: the modifier node that it is shared with}."""
        out = {}
        for n, m, s, own in self._couples(uid):
            if W.shares(m, own):
                W.note_couple((self.comp, uid, n), m, own)
                out[n] = s
        return out

    def parted(self, uid):
        """[(modifier, the one that it has to share its values with again)] after an undo brought a
        deleted layer back."""
        return [(m, own) for n, m, _s, own in self._couples(uid) if W.were_parted((self.comp, uid, n), m, own)]

    def note_deleted(self, uids=()):
        """Remember which modifiers stop sharing their values because the layers of ``uids`` go, or
        others are gone already."""
        for uid, e in self.nodes.items():
            if uids and e.get("mods") and self.has(uid):
                self.shared(uid)        # notes the couples
            for n, s in e.get("mods", {}).items():
                if uid in uids or s in uids or not (self.has(uid) and self.has(s)):
                    W.note_deletion((self.comp, uid, n))

    def links(self, uid):
        """[(key, id)] of the data plugged into a node."""
        out = []
        if any(e["k"] == TRANSFORM for e in self.nodes.values()):       # spares a slow look in most graphs
            src = self.parent(uid)[2]
            out += [("transform", src)] if src else []
        src = self.mask(uid)
        out += [("mask", src)] if src else []
        return out + [("mod:" + n, s) for n, s in self.shared(uid).items()]

    def feeds(self, uid):
        """[(key, id)] of everything whose picture ``uid`` needs."""
        out = [(str(i), s) for i, (s, _m) in enumerate(self.pictures(uid))]
        out += [(k, self.uid_of(W.linked(p))) for k, _label, p in self.extras(uid)] + [("mask", self.mask(uid))]
        return [(k, s) for k, s in out if s]

    def wired(self, uid):
        """[(key, id)] of everything that is plugged into a node, on its upper edge and its left."""
        return list(dict.fromkeys(self.feeds(uid) + self.links(uid)))

    @looking
    def border(self, uids):
        """([(id, key, id outside)] of what comes into the nodes ``uids`` from others, [(id, id
        outside, key)] of what goes out of them)."""
        comes = [(u, k, s) for u in uids for k, s in self.wired(u) if s not in uids]
        goes = [(s, u, k) for u in self.ids() if u not in uids for k, s in self.wired(u) if s in uids]
        return comes, goes

    @looking
    def way_in(self, uid, uids):
        """(node, id outside) where a picture from outside the nodes ``uids`` comes in that reaches
        ``uid``, one of them: the lowest one. With '' for the second, a node that could take one; with
        '' for both, there is no way in."""
        free, seen, todo = "", set(), [(uid, "")]
        while todo:
            u, reader = todo.pop()
            if u not in uids:
                return reader, u
            if u not in seen:           # once: the number of paths can double with every Merge
                seen.add(u)
                pictures = self.pictures(u)
                if not pictures and not free and self.kind(u) not in SOURCES:
                    free = u
                todo += [(s, u) for s, _m in reversed(pictures)]
        return free, ""

    @looking
    def upstream(self, uid, transforms=False):
        """``uid`` and every node whose picture it needs, or (``transforms``) that it follows."""
        seen, todo = set(), [uid]
        while todo:
            u = todo.pop()
            if u not in seen and self.has(u):
                seen.add(u)
                todo += [self.parent(u)[2]] if transforms else [s for _k, s in self.feeds(u)]
        return seen

    @looking
    def readers(self, uid):
        """([(id, index)] of the pictures, [(id, key)] of the other inputs) that ``uid`` is in."""
        pics, others = [], []
        for u in self.ids():
            pics += [(u, i) for i, (s, _m) in enumerate(self.pictures(u)) if s == uid]
            others += [(u, k) for k, _label, p in self.extras(u) if self.uid_of(W.linked(p)) == uid]
            others += [(u, k) for k, s in self.links(u) if s == uid]
        return pics, others

    @looking
    def layer_order(self):
        """[unique name] of the layers from the lowest up, as they have to be: every node above those
        whose pictures it takes. In another order Autograph sometimes leaves a picture out, or shows
        the graph as if nothing in it moved, as soon as it has nothing of it in its cache. Folders make
        that happen."""
        now = [l.getUniqueName() for l in self.comp.getLayers()]
        nodes = [u for u in now if self.kind(u) != HIDDEN]
        place = {u: i for i, u in enumerate(nodes)}

        def needs(u):
            try:
                return {s for _k, s in self.feeds(u)}
            except Exception as e:      # a node that cannot be looked at waits for nothing (see _any)
                self._note_broken(u, e)
                return set()
        waits = {u: needs(u) for u in nodes}
        ready, order = [place[u] for u in nodes if not waits[u]], []
        while ready:                        # the lowest first, so that as little as possible moves
            u = nodes[heapq.heappop(ready)]
            order.append(u)
            for r in nodes:
                if u in waits[r]:
                    waits[r].remove(u)
                    if not waits[r]:
                        heapq.heappush(ready, place[r])
        todo = iter(order if len(order) == len(nodes) else nodes)
        return [next(todo) if u in place else u for u in now]

    # -------------------------------------------------------------- modifiers and switches

    def user_mods(self, uid):
        """[(place in the list, modifier)] of what the user sees as a node's modifiers."""
        return self.parts(uid).mods

    def mod(self, uid, name):
        for _i, m in self.user_mods(uid):
            if m.getUniqueName() == name:
                return m
        raise GraphError("That modifier is no longer there.")

    def own(self, uid):
        """The modifier of a modifier node."""
        mods = self.user_mods(uid)
        return mods[0][1] if mods else None

    def visible(self, uid):
        return bool(value(self.layer(uid), "visible", False))

    def soloed(self):
        return [u for u in self.ids() if self.kind(u) != OUTPUT and self.visible(u)]

    def out(self):
        """The Graph Out that shows its picture."""
        u, outs = self.data.get("out", ""), self.of_kind(OUTPUT)
        return u if u in outs else outs[0] if outs else ""

    def hidden(self, uid):
        kind = self.kind(uid)
        if kind == TRANSFORM:
            return value(self.layer(uid).param("transform"), "amount", 1.0) == 0.0
        if kind in PASSIVE:
            return bool(self.user_mods(uid)) and not self.fx_on(uid)
        return self.parts(uid).hide is not None

    def fx_on(self, uid):
        return any(value(m, "enabled", True) for _i, m in self.user_mods(uid))

    # -------------------------------------------------------------- changes from outside

    def strangers(self):
        """Layers with a picture that are no nodes yet: they were made in the Timeline."""
        return [l for l in self.comp.getLayers() if l.getUniqueName() not in self.nodes and G.source_of(l) is not None]

    @looking
    def ails(self):
        """Whether something was changed outside the panel that Graph.heal() has to see to."""
        out, outs = self.out(), self.of_kind(OUTPUT)
        self.note_deleted()
        if self.strangers() or self.data.get("out", "") != out or any(u != out and self.visible(u) for u in outs):
            return True
        if self._any(lambda u: self.right_kind(u) != self.kind(u)):
            return True
        if self.layer_order() != [l.getUniqueName() for l in self.comp.getLayers()]:
            return True
        return bool(W.revived(self.comp)) or self._any(lambda u: self.uneven(u) or self.dead(u) or self.parted(u))

    def _any(self, test):
        """Whether ``test`` holds for one of the nodes. A node that cannot be looked at (an effect
        that refuses a question) is passed over and noted in ``broken``: it must not keep the
        others from being shown and put right."""
        for u in self.ids():
            try:
                if test(u):
                    return True
            except Exception as e:
                self._note_broken(u, e)
        return False

    def _note_broken(self, uid, error):
        self.broken.setdefault(uid, "%s: %s" % (type(error).__name__, error))

    def right_kind(self, uid):
        """What a node is by what its layer shows now: a layer that shows the inside of a folder is a
        folder node, and a folder node that was given another source is a layer."""
        kind = self.kind(uid)
        if kind not in (LAYER, FOLDER):
            return kind
        source = self.source(uid)
        if source is None:
            return kind             # its folder was deleted
        item = source.getProjectItem()
        comp = item.getMainEffectInstance() if item is not None else None
        if G.is_comp(comp) and G.is_graph(comp):
            return FOLDER if is_folder(comp) else kind      # (another graph, or one of a newer version)
        return LAYER

    def dead(self, uid):
        """[(Param, modifier to switch off or None, whether a picture is needed there)] of a node's
        wires whose layer was deleted."""
        q, own = self.inputs(uid), self.parts(uid)
        out = [(q.param, None, False)] if q is not None and q.direct and q.first is None else []
        out += [(m.param("foreground"), None, True) for _i, m, l in (q.stack if q is not None else ()) if l is None]
        if own.mask and own.mask[2] is None:
            out.append((own.mask[1].param("foreground"), own.mask[1], True))
        others = [p for _k, _label, p in self.extras(uid)] + (self.mask_params(uid) if self.kind(uid) in (FX, ADJUST) else [])
        return [x for x in out + [(p, None, False) for p in others] if W.is_dead(x[0])]

    def uneven(self, uid):
        """One of several pictures has no Merge, as in graphs of the first versions."""
        q = self.inputs(uid)
        return q is not None and q.direct and bool(q.stack)

    # -------------------------------------------------------------- as plain values, for the panel

    def picture_kind(self, uid):
        """(class id of a layer's generator, "" or "comp", "graph", "video", "still" for an item)."""
        g = self.source(uid)
        item = g.getProjectItem() if g is not None else None
        if item is None:
            return (g.getClassID() if g is not None else ""), ""
        e = item.getMainEffectInstance()
        if G.is_comp(e):
            return "", "graph" if G.is_graph(e) else "comp"
        return "", G.file_kind(item.getFilePath())

    def _describe_picture(self, src, m):
        if m is None:
            return self.title(src)
        mode = value(m, "mode")
        return "%s: %s, %d %%" % (self.title(src), MODE_NAMES.get(mode, mode), round(100 * value(m, "mix_with_source", 1.0)))

    @looking
    def look(self, uses=None):
        """(ails(), read()) in one go."""
        return self.ails(), self.read(uses)

    @looking
    def read(self, uses=None):
        """{"nodes": [...], "wires": [...]}. The ``key`` of a wire is what Graph.unplug() takes.
        ``uses``: {folder: how many nodes show it}, as ng_folder.count() gives it. A node that
        cannot be looked at is there all the same, with ``broken`` saying why and without the
        wires that go into it (those that leave it are found at the nodes they go to)."""
        nodes, wires, out = [], [], self.out()
        for uid in self.ids():
            try:
                node, own = self._read_node(uid, out, uses)
                if uid in self.broken:          # ails() could not look at it
                    node["broken"] = self.broken[uid]
            except Exception as e:
                self._note_broken(uid, e)
                node, own = self._unread_node(uid), []
            nodes.append(node)
            wires += own
        return {"nodes": nodes, "wires": wires}

    def _read_node(self, uid, out, uses):
        """(the node as read() gives it, the wires that go into it)."""
        e, kind, mods = self.nodes[uid], self.kind(uid), self.user_mods(uid)
        pictures, extras, links, shared = self.pictures(uid), [], self.links(uid), self.shared(uid)
        wires = [{"from": s, "to": uid, "key": str(i), "port": i, "data": False} for i, (s, _m) in enumerate(pictures)]
        for n, (key, label, p) in enumerate(self.extras(uid)):
            extras.append({"key": key, "label": label})
            src = self.uid_of(W.linked(p))
            if src:
                wires.append({"from": src, "to": uid, "key": key, "port": n, "data": False})
        wires += [{"from": s, "to": uid, "key": k, "port": 0, "data": True} for k, s in links]
        cls, item = self.picture_kind(uid) if kind == LAYER else (mods[0][1].getClassID() if kind == FX and mods else "", "")
        node = {"id": uid, "kind": kind, "title": self.title(uid), "cls": cls, "item": item,
                "x": e["x"], "y": e["y"], "color": e.get("color", ""), "open": bool(e.get("open")),
                "top": kind not in SOURCES, "pictures": [self._describe_picture(*p) for p in pictures], "extras": extras,
                "off": self.hidden(uid), "fx": self.fx_on(uid), "solo": kind != OUTPUT and self.visible(uid), "active": uid == out,
                "mods": [{"name": m.getUniqueName(), "label": m.getDisplayName(), "cls": m.getClassID(),
                          "on": bool(value(m, "enabled", True)), "shared": m.getUniqueName() in shared} for _i, m in mods]}
        if kind == FOLDER:
            comp = inner(self.layer(uid))
            name = comp.getProjectItem().getUniqueName() if comp is not None else ""
            node.update(folder=name, links=(uses or {}).get(name, 0),
                        title=comp.getProjectItem().getDisplayName() if comp is not None else "Missing Folder")
        return node, wires

    def _unread_node(self, uid):
        """A node that could not be looked at, as the panel shows it: in its place, with nothing
        on it."""
        e, kind = self.nodes[uid], self.kind(uid)
        try:
            title = self.title(uid)
        except Exception:
            title = uid
        node = {"id": uid, "kind": kind, "title": title, "cls": "", "item": "", "x": e["x"], "y": e["y"],
                "color": e.get("color", ""), "open": False, "top": kind not in SOURCES, "pictures": [], "extras": [],
                "off": False, "fx": False, "solo": False, "active": False, "mods": [], "broken": self.broken[uid]}
        if kind == FOLDER:
            node.update(folder="", links=0)
        return node
