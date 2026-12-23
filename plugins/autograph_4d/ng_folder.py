"""Node folders: a node that holds a graph of its own; what is dropped on a graph; copying nodes.

The graph inside is a composition with its own data on its own parameters, and every node that
shows it is an instance: a change inside shows in all of them. Autograph's name for the composition
is the folder's name.

Each instance has its own pictures on its upper edge. They go into a small composition of its own,
the instance's feed, because that is the only way that works:

- The folder's composition has an image parameter, which its "Folder In" layer shows. A layer that
  shows the composition has that parameter too, once it is no longer shared with the others.
- A Layer Image of the outer graph right on that parameter makes Autograph recurse until it
  crashes. Inside a composition of its own it does not.

Autograph passes an instance's parameter on for one level only: a folder in a folder would not see
what comes into the outer one. So a folder with a single instance takes that instance's feed
directly (_sync), and only one with several uses the parameter.

Compositions are made and duplicated outside the undo steps: Autograph fails to undo or redo a step
that did. What an undo leaves over is an unused composition; the next folder takes it (_left_over).
"""
import collections
import os

import Autograph

import ng_graph as G
import ng_wires as W
from ng_graph import GraphError, keep
from ng_log import log
from ng_nodes import Graph
from ng_read import (FOLDER, INPUT, OUTPUT, PARENT, SOURCES, TRANSFORM, feed_of, folder_data, inner, input_param, is_folder)

PROJECT_FOLDER = "Node Folders"

# A node that shows a folder: the graph that it is in, its layer, and the unique names of the folder
# and of the node's feed ('' when that is gone).
Use = collections.namedtuple("Use", "comp layer folder feed")


# ------------------------------------------------------------------ looking at the project

def _name_of(comp):
    return comp.getProjectItem().getUniqueName() if comp is not None else ""


def survey(graphs):
    """[Use] of every folder node; ``graphs`` as G.graphs() gives them. A folder node that the user
    gave another source in the Inspector, or whose folder lost its input, is left out."""
    insides = {item.getUniqueName() for item, comp, data in graphs if folder_data(data) and input_param(comp) is not None}
    out = []
    for _item, comp, data in graphs:
        for uid, e in data["nodes"].items():
            l = comp.getLayerByUniqueName(uid) if e["k"] == FOLDER else None
            folder = _name_of(inner(l)) if l is not None else ""
            if folder in insides:
                out.append(Use(comp, l, folder, _name_of(feed_of(l))))
    for name in (name for u in out for name in (u.folder, u.feed)):
        if name in _made:
            _made[name] = True
    return out


def count(found):
    """{folder: how many nodes show it}."""
    return collections.Counter(u.folder for u in found)


def uses_of(comp):
    """[Use] of the nodes that show the folder ``comp``."""
    name = _name_of(comp)
    return [u for u in survey(G.graphs(comp.getProject())) if u.folder == name]


def folders(project):
    """[item] of every node folder, by name."""
    items = [i for i, _c, data in G.graphs(project) if folder_data(data)]
    return sorted(items, key=lambda i: i.getDisplayName().lower())


def feeds(project):
    """Unique names of the compositions that only feed folder nodes: nothing for the user to choose."""
    home = [i for i in project.getAllProjectItems() if _is_home(i)]
    left_over = {i.getUniqueName() for i, c in G.compositions(project) if i.getParentItem() in home and not G.is_graph(c)}
    return left_over | {u.feed for u in survey(G.graphs(project))}


def _is_home(item):
    return item.getDisplayName() == PROJECT_FOLDER and item.getMainEffectInstance() is None


def _home(project):
    """The project folder that the compositions of node folders are kept in."""
    for i in project.getAllProjectItems():
        if _is_home(i):
            return i
    f = keep(project.createFolder(None, False))
    f.setDisplayName(PROJECT_FOLDER)
    return f


# ------------------------------------------------------------------ the compositions of a folder

# {unique name of a composition that was made here since the project was opened: whether a node has shown
# it since it was last given out}
_made = {}


def forget():
    """The project is closing. (Not called release(): that is the name of the edit further
    down, which would take its place.)"""
    _made.clear()


def _left_over(like, is_empty):
    """A composition that was made here, that nodes have shown and none does now, and that
    ``is_empty()`` accepts; or None. A step that had to do with it lies before the next one in the undo
    stack, so whenever that step is undone or done again the composition is as it was then."""
    project = like.getProject()
    shown = {name for u in survey(G.graphs(project)) for name in (u.folder, u.feed)}
    for name in [name for name, was_shown in _made.items() if was_shown and name not in shown | {_name_of(like)}]:
        item = project.getItemByName(name)
        c = item.getMainEffectInstance() if item is not None else None
        if G.is_comp(c) and (c.getFormat(), c.framerate, c.duration) == (like.getFormat(), like.framerate, like.duration) \
                and is_empty(c):
            _made[name] = False
            return c
    return None


def _is_empty_folder(comp):
    if comp.getNumLayers() != 2 or not is_folder(comp):
        return False
    g = Graph(comp)
    a, b = g.of_kind(INPUT), g.of_kind(OUTPUT)
    return len(a) == len(b) == 1 and g.wired(b[0]) == [("0", a[0])] and not g.user_mods(a[0]) + g.user_mods(b[0])


def _is_empty_feed(comp):
    if comp.getNumLayers() != 1 or G.is_graph(comp):
        return False
    q = W.Parts(comp.getLayers()[0].param("source"))
    return q.param.getGeneratorEffect(0) is None and not q.stack + q.mods


def _new_comp(like, name):
    """An empty composition of the format, length and frame rate of ``like``."""
    project = like.getProject()
    c = keep(project.createComposition(_home(project), False))
    G.copy_format(like, c)
    c.getProjectItem().setDisplayName(name)
    _made[_name_of(c)] = False
    return c


def _duplicate(comp):
    project = comp.getProject()
    item = keep(project.duplicateProjectItems([comp.getProjectItem()], _home(project), False)[0])
    return keep(item.getMainEffectInstance())


def make(like):
    """An empty folder, "Node Folder": its input wired to its output."""
    c = _left_over(like, _is_empty_folder)
    name = free_name(like.getProject(), "Node Folder", _name_of(c))
    if c is not None:
        c.getProjectItem().setDisplayName(name)
        return c
    c = _new_comp(like, name)
    form = keep(c.createAndAppendForm(-1, False))
    form.setDisplayName("Folder Inputs")
    p = keep(form.createAndAddParam("ImageParam", "In", False))
    a, b = keep(Autograph.Layer2D()), keep(Autograph.Layer2D())
    for l, title in ((a, "Folder In"), (b, "Folder Out")):
        c.addLayer(l, False)
        l.setDisplayName(title)
        l.setUniqueName(title.replace("Folder ", "ng"))     # as no node is called; see ng_group.py
    a.param("visible").setValue(False, G.INV, 0, False)
    a.param("source").setDriverParam(p, -1, -1, False)
    b.param("source").setGeneratorEffect(W.ref(a, False), 0, False)
    G.store(c, {"v": G.VERSION, "out": b.getUniqueName(), "nodes": {
        a.getUniqueName(): {"k": INPUT, "x": 0, "y": 0}, b.getUniqueName(): {"k": OUTPUT, "x": 0, "y": 2 * G.STEP}}}, False)
    return c


def new_feed(graph_comp, name, fresh=False):
    """What comes into one node that shows a folder; see above. ``fresh``: not one that is left over,
    because what is done with it will not be undone."""
    feed = _left_over(graph_comp, _is_empty_feed) if not fresh else None
    if feed is not None:
        feed.getProjectItem().setDisplayName(name + " Input")
        return feed
    feed = _new_comp(graph_comp, name + " Input")
    l = keep(Autograph.Layer2D())
    feed.addLayer(l, False)
    l.setDisplayName("In")
    return feed


def _plug_feed(layer, feed, undo=True):
    p = input_param(layer.param("source").getGeneratorEffect(0))
    p.unshare(-1)
    p.setGeneratorEffect(feed.getProjectItem(), 0, undo)


def _show(layer, comp, feed):
    """Make ``layer`` an instance of the folder ``comp`` that is fed by the composition ``feed``."""
    layer.param("source").setGeneratorEffect(comp.getProjectItem(), 0, True)
    _plug_feed(layer, feed)


def _pictures_in(p):
    """[(unique name of the layer, its Merge or None)] of the pictures in a Param, from the lowest up.
    The name is '' when the layer was deleted."""
    q = W.Parts(p)
    found = [(q.first, None)] * q.direct + [(l, m) for _i, m, l in q.stack]
    return [(l.getUniqueName() if l is not None else "", m) for l, m in found]


def _copy_feed(graph_comp, layer, pictures, undo=True):
    """Give a folder node that was copied a feed of its own. ``pictures``: [(id of the node, the Merge
    whose settings it has or None)]; what is not in the graph is left out."""
    feed = new_feed(graph_comp, layer.getDisplayName(), not undo)
    _plug_feed(layer, feed, undo)
    p = feed.getLayers()[0].param("source")
    there = [(l, m) for l, m in ((graph_comp.getLayerByUniqueName(u) if u else None, m) for u, m in pictures) if l is not None]
    if len(there) == 1 and (there[0][1] is None or W.is_plain(there[0][1])):
        p.setGeneratorEffect(W.ref(there[0][0], undo), 0, undo)
    elif there:
        p.setGeneratorEffect(W.nothing(undo), 0, undo)
        for n, (l, merge) in enumerate(there):
            if merge is None:
                W.lay_on(p, l, n, undo)
                continue
            m = keep(W.copy_of(merge))
            m.param("foreground").setGeneratorEffect(W.ref(l, undo), 0, undo)
            W.mods_of(p).insertModifier(m, n, undo)


def _pictures_of(layer):
    """_pictures_in() of what comes into a folder node."""
    feed = feed_of(layer)
    layers = feed.getLayers() if feed is not None else []
    return _pictures_in(layers[0].param("source")) if layers else []


# ------------------------------------------------------------------ how many show a folder

def _sync(comp, found, undo=True):
    """One instance: the folder's input takes its feed directly. Several: each has its own through
    the parameter. Returns a note when a folder inside cannot be reached then."""
    g = Graph(comp)
    ins = g.of_kind(INPUT)
    if not ins:
        return ""
    p = g.layer(ins[0]).param("source")
    if len(found) == 1:
        feed = feed_of(found[0].layer)
        if feed is not None and _name_of(inner(g.layer(ins[0]))) != _name_of(feed):
            p.setDriverParam(None, -1, -1, undo)
            p.setGeneratorEffect(feed.getProjectItem(), 0, undo)
        return ""
    driver = p.getDriverParam(0)
    if not driver or driver[0] is None:
        p.setGeneratorEffect(None, 0, undo)
        p.setDriverParam(input_param(comp), -1, -1, undo)
    if len(found) > 1 and any(ins[0] in g.upstream(u) for u in g.of_kind(FOLDER)):
        return ("%s is used %d times now, so the folder inside it no longer gets what comes into it: "
                "Autograph passes that on one level deep" % (comp.getProjectItem().getDisplayName(), len(found)))
    return ""


def sync(comps):
    """The number of nodes that show the folders ``comps`` may have changed. Returns a note."""
    notes = {_name_of(c): _sync(c, uses_of(c)) for c in comps if c is not None}
    return "; ".join(n for n in notes.values() if n)


def heal(project, found):
    """Put right what copying or deleting in Autograph's own panels did to folder nodes: one whose
    feed is gone, or that shares the feed of another, gets one of its own. Not undo steps, as in
    Graph.heal(). ``found``: what survey() gave. What cannot be put right is left and logged: this
    runs from the panel's look at the project, which would come back to it every time."""
    def soft(what, fn, *args):
        try:
            return fn(*args)
        except Exception as e:
            log("heal: %s failed: %s: %s" % (what, type(e).__name__, e))
            return None

    by_feed = collections.defaultdict(list)
    for u in found:
        by_feed[u.feed].append(u)
    for u in by_feed.pop("", []):
        soft("a feed for %s" % u.layer.getUniqueName(), _copy_feed, u.comp, u.layer, [], False)
    for sharing in by_feed.values():
        if len(sharing) > 1:
            # pictures() counts only those of the graph itself, not of one that it is a copy of
            own = soft("the owner of the feed %s" % sharing[0].feed, lambda: next(
                (u for u in sharing if Graph(u.comp).pictures(u.layer.getUniqueName())), None)) or sharing[0]
            for u in sharing:
                if u is not own:
                    soft("a feed for %s" % u.layer.getUniqueName(),
                         lambda u=u: _copy_feed(u.comp, u.layer, _pictures_of(u.layer), False))
    for comp in {u.comp for u in found}:
        soft("the order of the layers", lambda comp=comp: Graph(comp).sort_layers(False))
    for name in {u.folder for u in found}:
        soft("the input of %s" % name, lambda name=name: _sync(
            project.getItemByName(name).getMainEffectInstance(), [u for u in found if u.folder == name], False))


# ------------------------------------------------------------------ making and linking

def free_name(project, name, but=""):
    return G.free_name(name, {i.getDisplayName() for i in folders(project) if i.getUniqueName() != but})


def add(graph, x, y, after="", item=None):
    """A folder node: a new empty folder, or one more instance of ``item``. Returns (id, note)."""
    after = graph.usable(after)
    comp = make(graph.comp) if item is None else _linkable(graph, item)
    feed = new_feed(graph.comp, comp.getProjectItem().getDisplayName())
    with graph.step("Add Node Folder"):
        uid = instance(graph, comp, feed, x, y)
        if after:
            graph.add_picture(uid, after)
            graph.put_behind(uid, after)
        graph.store()
        note = sync([comp])
    return uid, note


def instance(graph, comp, feed, x, y):
    """A node that shows the folder ``comp``. Part of an undo step. Returns its id."""
    l = W.new_layer(graph.comp, comp.getProjectItem().getDisplayName())
    _show(l, comp, feed)
    return graph.place(l.getUniqueName(), FOLDER, x, y)


def drop(graph, names, files, x, y, wire=None):
    """Nodes for project items (unique names) and files, side by side, as one undo step: folder nodes
    for node folders, layers for everything else. A file that the project has already is not imported
    again. ``wire``: the node and the place of the picture whose wire they were dropped on; layers are
    laid over that picture, a folder that takes one goes into the wire. Returns (ids, [what was refused
    or is to be told])."""
    project, ids, notes, names = graph.project, [], [], list(names)
    feeds = {}          # {name: the feed of the node}, made before the undo step
    for name in names:
        item = project.getItemByName(name)
        comp = item.getMainEffectInstance() if item is not None else None
        if G.is_comp(comp) and is_folder(comp):
            try:
                _linkable(graph, item)
                feeds[name] = new_feed(graph.comp, item.getDisplayName())
            except GraphError as e:
                feeds[name] = None
                notes.append(str(e).rstrip("."))
    with graph.step("Add to Node Graph"):
        for path in files:
            item = G.import_file(project, path)
            if item is None:
                notes.append("%s is no picture or film that Autograph can read" % os.path.basename(path))
            else:
                names.append(item.getUniqueName())
        for name in names:
            item = project.getItemByName(name)
            at = x + len(ids) * G.LANE
            if name in feeds:
                ids += [instance(graph, item.getMainEffectInstance(), feeds[name], at, y)] if feeds[name] is not None else []
            elif item is None or not G.has_picture(item):
                notes.append("%s has no picture" % (item.getDisplayName() if item is not None else "An item"))
            else:
                try:
                    ids.append(graph.add_source("item:" + name, at, y))
                except GraphError as e:
                    notes.append(str(e).rstrip("."))
        over = int(wire[1]) + 1 if wire else 0
        for uid in ids if wire else ():
            if graph.kind(uid) == FOLDER and _passes_on(inner(graph.layer(uid))):
                graph.insert([uid], *wire)
            else:
                graph.add_picture(wire[0], uid, over)
                over += 1
        graph.store()
        note = sync([inner(graph.layer(u)) for u in ids if graph.kind(u) == FOLDER])
    return ids, notes + ([note] if note else [])


def _passes_on(comp):
    """Whether what comes into a folder is in what it puts out."""
    g = Graph(comp)
    return any(g.kind(u) == INPUT for u in g.upstream(g.out()))


def _linkable(graph, item):
    """The folder ``item``; raises when it cannot be put into ``graph``."""
    c = item.getMainEffectInstance() if item is not None else None
    if not G.is_comp(c) or not is_folder(c):
        raise GraphError("That node folder is no longer there.")
    me = _name_of(graph.comp)
    if item.getUniqueName() == me or G.uses(c, me):
        raise GraphError("%s holds this graph, so it cannot be inside it." % item.getDisplayName())
    return c


def link(graph, uids, item):
    """Make folder nodes instances of another folder. Their own wires stay. Returns a note."""
    c = _linkable(graph, item)
    with graph.step("Link Node Folder"):
        old = []
        for l in (graph.layer(u) for u in uids if graph.kind(u) == FOLDER):
            if _name_of(inner(l)) != item.getUniqueName():
                old.append(inner(l))
                keep(l.param("source").getGeneratorEffect(0))
                _show(l, c, feed_of(l) or new_feed(graph.comp, item.getDisplayName()))
                G.rename(graph.project, l, item.getDisplayName())
        return sync([c] + old)


def release(graph, uids):
    """Give folder nodes a folder of their own, with copies of the nodes inside."""
    with graph.step("Release Node Folder"):
        for l in (graph.layer(u) for u in uids if graph.kind(u) == FOLDER):
            old = inner(l)
            if old is None or len(uses_of(old)) < 2:
                continue
            c = _duplicate(old)
            item = c.getProjectItem()
            item.setDisplayName(free_name(graph.project, old.getProjectItem().getDisplayName(), item.getUniqueName()))
            g = Graph(c)
            inside = [g.layer(u) for u in g.of_kind(FOLDER)]
            for x in inside:
                _copy_feed(c, x, _pictures_of(x))
            keep(l.param("source").getGeneratorEffect(0))
            _show(l, c, feed_of(l) or new_feed(graph.comp, item.getDisplayName()))
            G.rename(graph.project, l, item.getDisplayName())
            sync([c, old] + [inner(x) for x in inside])


def rename(graph, uid, name):
    """A node's name; of a folder, the name of the folder itself and so of every instance."""
    name = name.strip()
    if not name:
        return
    c = inner(graph.layer(uid)) if graph.kind(uid) == FOLDER else None
    if c is None:
        G.rename(graph.project, graph.layer(uid), name)
        return
    item = c.getProjectItem()
    name = free_name(graph.project, name, item.getUniqueName())
    with graph.step("Rename Node Folder"):
        for what in [item] + [u.layer for u in uses_of(c)]:
            G.rename(graph.project, what, name)


# ------------------------------------------------------------------ delete, copy and paste

def remove(graph, uids, text="Delete Nodes"):
    """Delete nodes. Returns a note."""
    comps = [inner(graph.layer(u)) for u in uids if graph.has(u) and graph.kind(u) == FOLDER]
    with graph.step(text):
        graph.remove(uids)
        return sync(comps)


def cut(graph, timeline, uids):
    """Copy nodes and delete them. Returns (what paste() needs, note)."""
    uids = graph.removable(uids)
    return copy(graph, timeline, uids), remove(graph, uids, "Cut Nodes")


def _wires_of(graph, uid):
    """{(name of a modifier or '', name of a Param): id} of the nodes whose pictures a node's own
    layer takes. What the layer itself says is gone once they are deleted."""
    p = graph.layer(uid).param("source")
    params = {("", "source"): p}
    for m in W.mods_of(p).getModifiers():
        mask, others = W.image_inputs(m)
        params.update({(m.getUniqueName(), n): m.param(n) for n in others + ["mask"] * mask})
    found = {key: graph.uid_of(W.linked(q)) for key, q in params.items()}
    return {key: src for key, src in found.items() if src}


def copy(graph, timeline, uids):
    """What paste() needs, or None. Uses the Timeline's clipboard format, which holds everything of
    a layer; it needs the graph in the Timeline."""
    uids = [u for u in graph.ids() if u in uids and graph.kind(u) != INPUT]
    if not uids:
        return None
    folders = [_name_of(inner(graph.layer(u))) for u in uids if graph.kind(u) == FOLDER]
    for name in folders:
        _made.pop(name, None)       # paste() will look for it
    timeline.activeComposition = graph.comp
    text = timeline.getClipboard([timeline.getRow(graph.layer(u)) for u in uids], []).getText()
    x, y = (min(graph.nodes[u][axis] for u in uids) for axis in "xy")
    return {"text": text, "ids": uids, "at": (x, y),
            "nodes": {u: dict(graph.nodes[u], x=graph.nodes[u]["x"] - x, y=graph.nodes[u]["y"] - y) for u in uids},
            "titles": {u: graph.title(u) for u in uids},
            "links": {u: graph.links(u) for u in uids}, "wires": {u: _wires_of(graph, u) for u in uids},
            "feeds": {u: [(src, keep(W.copy_of(m)) if m is not None else None) for src, m in _pictures_of(graph.layer(u))]
                      for u in uids if graph.kind(u) == FOLDER},
            "folders": folders}


def duplicate(graph, timeline, uids, dx, dy):
    """Copies of nodes, moved by that much. Returns ([id] in the order of ``uids``, note)."""
    clip = copy(graph, timeline, uids)
    if clip is None:
        raise GraphError("The input of a folder cannot be duplicated.")
    ids, note = paste(graph, timeline, clip, clip["at"][0] + dx, clip["at"][1] + dy, "Duplicate Nodes")
    new = dict(zip(clip["ids"], ids))
    return [new[u] for u in uids if u in new], note


def paste(graph, timeline, clip, x, y, step="Paste Nodes"):
    """Paste copied nodes with the wires between them. Folders stay instances of the same folder.
    Returns (ids, note).

    Autograph's own paste is an undo step of its own and would end one that is open, so the rest is
    a second one. Backend._whole_paste() keeps the user from stopping between the two."""
    for name in clip["folders"]:
        _linkable(graph, graph.project.getItemByName(name))
    old_ids = clip["ids"]
    timeline.activeComposition = graph.comp
    before = {l.getUniqueName() for l in graph.comp.getLayers()}
    timeline.setSelectedRows([])
    timeline.applyClipboardToSelection(Autograph.TimelineClipboard(clip["text"]))
    new = [keep(l) for l in graph.comp.getLayers() if l.getUniqueName() not in before]
    if len(new) != len(old_ids):
        if new:
            graph.project.undo()
        raise GraphError("Autograph pasted %d of %d layers." % (len(new), len(old_ids)))
    names = {o: l.getUniqueName() for o, l in zip(old_ids, new)}
    try:
        with graph.step(step):
            note = _take_in(graph, clip, dict(zip(old_ids, new)), names, round(x), round(y))
    except Exception:
        graph.project.undo()        # the paste itself; its second step has taken itself back
        raise
    return [names[o] for o in old_ids], note


def _take_in(graph, clip, new, names, x, y):
    """Make nodes of pasted layers. ``new``: {id of the original: the layer}. Returns a note."""
    taken = {graph.title(u) for u in graph.ids()}
    for o, l in new.items():
        e = {k: v for k, v in clip["nodes"][o].items() if k != "mods"}
        graph.nodes[names[o]] = dict(e, x=e["x"] + x, y=e["y"] + y)
        G.put(l, "visible", False)
        if clip["titles"][o] not in taken:      # else it has a number, also for one that was deleted
            G.rename(graph.project, l, clip["titles"][o])
            taken.add(clip["titles"][o])
    inside = {o: l for o, l in new.items() if graph.kind(names[o]) == FOLDER}
    for o, l in inside.items():
        _copy_feed(graph.comp, l, [(names.get(src, ""), m) for src, m in clip["feeds"][o]])
    for o, l in new.items():
        _mend(graph, l, names, clip["links"][o], clip["wires"][o])
    graph.store()
    return sync([inner(l) for l in inside.values()])


def _mend(graph, layer, names, links, wires):
    """Point the wires of a pasted node at the pasted nodes; take the others off. ``wires``: what
    _wires_of() gave for the original."""
    uid, p = layer.getUniqueName(), layer.param("source")

    def again(q, key):
        """Wire ``q`` to the copy of the node that the original is wired to. False when that was not
        copied."""
        if key not in wires and not W.is_wire(q.getGeneratorEffect(0)):
            return True
        src = graph.comp.getLayerByUniqueName(names.get(wires.get(key), ""))
        if src is None:
            q.setGeneratorEffect(None, 0, True)
        elif W.linked(q) is not src:        # Autograph did some of them already
            q.setGeneratorEffect(W.ref(src), 0, True)
        return src is not None

    mods = W.mods_of(p)
    for m in mods.getModifiers():
        mask, others = W.image_inputs(m)
        for name in others + ["mask"] * mask:
            if not again(m.param(name), (m.getUniqueName(), name)) and m.getClassID() == W.MERGE and name == "foreground":
                mods.removeModifier(keep(m), True)
                break
    if graph.kind(uid) not in SOURCES + (FOLDER,):
        again(p, ("", "source"))
        W.settle(p)
    for key, src in links:
        if key == "transform":
            _follow_copy(graph, layer, names.get(src, ""))
        elif key.startswith("mod:"):
            m = next((m for _i, m in graph.user_mods(uid) if m.getUniqueName() == key[4:]), None)
            if m is not None:
                W.unshare(m)
                own = graph.own(names[src]) if src in names else None
                if own is not None:
                    W.share(own, m)
                    graph.nodes[uid].setdefault("mods", {})[key[4:]] = names[src]
    if graph.nodes[uid].get("mask"):
        graph.nodes[uid]["mask"] = names.get(graph.nodes[uid]["mask"], "")


def _follow_copy(graph, layer, src):
    """Let a pasted layer follow the copy ``src`` of the Transform node that the original followed,
    or none."""
    mods = W.mods_of(layer.param("transform"))
    m = next((m for m in mods.getModifiers() if m.getClassID() == PARENT), None)
    if m is not None and src and graph.kind(src) == TRANSFORM:
        m.param("parent").setDriverParam(graph.layer(src).param("transform"), -1, -1, True)
    elif m is not None:
        mods.removeModifier(keep(m), True)
