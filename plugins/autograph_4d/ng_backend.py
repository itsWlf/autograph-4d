"""What the panel and the composition picker talk to. One Backend serves both; it polls the
project while the panel can be seen, because the graph may change from the Timeline, the
Inspector or by an undo at any time."""
import functools
import json
import time
import traceback

import Autograph
from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot

import ng_convert
import ng_folder
import ng_graph as G
import ng_group
import ng_icons
import ng_read as R
import ng_wires as W
from ng_log import log
from ng_nodes import Graph
from ng_read import folder_data, inner

POLL_MS, SOON_MS, FAILED_MS = 400, 60, 3000
POLL_SHARE = 15     # a look at the project may take 1/15 of the time; a large graph is looked at less often


def guarded(fn):
    """A slot's errors are shown in the panel; an exception that leaves a slot is shown nowhere. The
    panel may have shown the result of the edit already, so it gets the graph anew."""
    @functools.wraps(fn)
    def run(self, *args):
        try:
            return fn(self, *args)
        except G.GraphError as e:
            self.message.emit(str(e), True)
        except Exception as e:
            log("%s failed:\n%s" % (fn.__name__, traceback.format_exc()))
            self.message.emit("%s: %s" % (type(e).__name__, e), True)
        self._graph = ""
        self._soon.start()
        return None
    return run


def _entry(uid, label, section, icon, info=""):
    """One row of a list to choose from (qml/ChoiceList.qml)."""
    return {"id": uid, "label": label, "section": section, "icon": icon, "info": info}


class Backend(QObject):
    graphChanged = Signal()
    graphsChanged = Signal()
    message = Signal(str, bool)         # text, is it an error
    nodesAdded = Signal(str)            # JSON list of ids
    tagsAdded = Signal(str)             # JSON list of [id, name of a modifier]
    nodesDropped = Signal(str)          # the same, for nodes the Timeline is not to be told of
    graphMade = Signal()
    mapChanged = Signal()
    clipChanged = Signal()
    pickerWanted = Signal()

    def __init__(self, dragged_names):
        """``dragged_names``: gives the unique names of the project items in a drag's data."""
        super().__init__()
        self._dragged_names = dragged_names
        self._graph = "{}"              # the shown graph as JSON
        self._graphs = "[]"
        self._path = []                 # unique names of the shown graph's project item, after those of
                                        # the graphs around it when it is the inside of a folder
        self._clip = ("", None)         # what was copied: "nodes" (ng_folder.copy) or "modifiers"
        self._pasted = {}               # {graph: ids of nodes that were pasted into it}
        self._seen = {}                 # {graph: ids of its nodes at the last look}
        self._folder_nodes = None       # what _survey() found at the last look
        self._hopeless = ""             # a graph that Graph.heal() could not put right
        self._broken = set()            # (graph, node, why) of the nodes that the user was told could not be read
        self._failure = ""              # why the last look failed
        self._followed = None           # what the Timeline showed at the last look
        self._panel_item = None
        self._busy = False
        self._map = True
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(SOON_MS)
        self._soon.timeout.connect(self._poll)
        self._jobs = []                 # what a drop asked for, done once its own call is over
        self._after = QTimer(self)
        self._after.setSingleShot(True)
        self._after.setInterval(SOON_MS)
        self._after.timeout.connect(self._do_jobs)

    def _get_graph(self):
        return self._graph

    def _get_graphs(self):
        return self._graphs

    def _get_busy(self):
        return self._busy

    def _set_busy(self, on):
        self._busy = on

    def _get_map(self):
        return self._map

    def _set_map(self, on):
        if on != self._map:
            self._map = on
            self.mapChanged.emit()

    def _get_clip(self):
        what, clip = self._clip
        n = len(clip["ids"] if what == "nodes" else clip or ())
        return "%d %s%s" % (n, what.capitalize()[:-1], "" if n == 1 else "s") if n else ""

    def _set_clip(self, what, clip):
        self._clip = (what, clip)
        self.clipChanged.emit()

    clip = Property(str, _get_clip, notify=clipChanged)         # what can be pasted, as "2 Nodes"
    mapOn = Property(bool, _get_map, _set_map, notify=mapChanged)
    busy = Property(bool, _get_busy, _set_busy)     # the mouse is dragging something: do not poll
    graph = Property(str, _get_graph, notify=graphChanged)
    graphs = Property(str, _get_graphs, notify=graphsChanged)

    def set_panel_item(self, item):
        self._panel_item = item

    def panel_item(self):
        """The panel's QML item, or None before the panel was opened."""
        return self._panel_item

    # What init.py asks of every panel's backend (its _Panel class).

    def save_state(self):
        """The panel's state for the workspace file."""
        return {"map": bool(self._map)}

    def load_state(self, data):
        if isinstance(data, dict) and "map" in data:
            self.mapOn = bool(data["map"])

    def release_handles(self):
        self.project_closing()

    def project_closing(self):
        """No object of the project may be used after this."""
        self._path, self._pasted, self._seen = [], {}, {}
        self._followed = self._folder_nodes = None
        self._after.stop()              # a drop that waits would land in the next project
        self._jobs = []
        self._broken = set()
        self._set_clip("", None)
        G.release()
        W.release()
        ng_folder.forget()

    def shutdown(self):
        self._timer.stop()
        self._soon.stop()
        self._after.stop()
        self._jobs = []
        self._panel_item = None

    # -------------------------------------------------------------- looking at the project

    @staticmethod
    def _project():
        p = Autograph.app.getActiveProject()
        return None if p is None or p.isClosingProject() else p

    def _graph_now(self):
        """The shown graph, for an edit."""
        project = self._project()
        item = project.getItemByName(self._path[-1]) if project is not None and self._path else None
        comp = item.getMainEffectInstance() if item is not None else None
        if not G.is_comp(comp):
            raise G.GraphError("Choose a node graph first.")
        return Graph(comp)

    def _say(self, note):
        if note:
            self.message.emit(note, True)

    def _shown(self):
        """Whether the panel can be seen. A closed panel may have taken its item along, and with
        it the binding that ends ``busy``."""
        try:
            return self._panel_item is not None and self._panel_item.isVisible()
        except RuntimeError:            # the item is deleted
            self._panel_item, self._busy = None, False
            return False

    def _poll(self):
        if not self._shown() or self._busy:
            return
        t, wait = time.perf_counter(), POLL_MS
        try:
            self.refresh()
            self._failure = ""
        except Exception as e:
            # Tried again, less often: what went wrong may be over by then, or after an undo.
            wait = FAILED_MS
            if str(e) != self._failure:
                self._failure = str(e)
                log("a look at the project failed:\n" + traceback.format_exc())
                self.message.emit("The node graph could not be read: %s" % e, True)
        self._timer.setInterval(max(wait, int((time.perf_counter() - t) * 1000 * POLL_SHARE)))

    def _follow_timeline(self, project):
        """Show the graph that the Timeline is in, or that its selected layer shows. Only when
        that changes, so that a graph chosen in the panel stays."""
        tl = project.getLastFocusedTimelinePanel()
        comp = tl.activeComposition if tl is not None else None
        if comp is None:
            return
        found = ""
        if G.is_graph(comp):
            found = comp.getProjectItem().getUniqueName()
        else:
            for layer in (row.model[0] for row in tl.getSelectedRows()):
                shown = inner(layer) if isinstance(layer, Autograph.Layer2D) else None
                if shown is not None and G.is_graph(shown):
                    found = shown.getProjectItem().getUniqueName()
        if found != self._followed:
            self._followed = found
            if found in self._path:
                del self._path[self._path.index(found) + 1:]
            elif found:
                self._path = [found]

    def _whole_paste(self, graph):
        """A paste is two undo steps (ng_folder.paste). After an undo or a redo of one of them the
        copies are layers that are no nodes: take the other step too. True when that was done."""
        name = graph.comp.getProjectItem().getUniqueName()
        half = {l.getUniqueName() for l in graph.strangers()} & self._pasted.get(name, set())
        if not half:
            return False
        # After an undo there is something to redo. Where there is nothing, the user has done
        # something else since: the copies stay, as loose nodes.
        if graph.project.canRedo():
            if half & self._seen.get(name, set()):
                graph.project.undo()
            else:
                graph.project.redo()
            half &= {l.getUniqueName() for l in Graph(graph.comp).strangers()}
        self._pasted[name] -= half
        return True

    def _pasted_into(self, graph, ids):
        name = graph.comp.getProjectItem().getUniqueName()
        self._pasted.setdefault(name, set()).update(ids)
        self._seen.setdefault(name, set()).update(ids)

    def _survey(self, project, graphs):
        """What ng_folder.survey() finds. When it is not what it was at the last look, folder nodes
        that were copied or deleted outside the panel are put right first."""
        def key(found):
            return [(u.comp.getProjectItem().getUniqueName(), u.layer.getUniqueName(), u.folder, u.feed) for u in found]
        found = ng_folder.survey(graphs)
        if key(found) != self._folder_nodes:
            ng_folder.heal(project, found)
            found = ng_folder.survey(graphs)
            self._folder_nodes = key(found)
        return found

    def refresh(self):
        """Look at the project and tell the panel what is new."""
        project = self._project()
        if project is None:
            return
        if project.loadingSerialization:        # also for a moment after nodes were pasted
            self._soon.start()
            return
        self._follow_timeline(project)
        graphs = G.graphs(project)
        by_name = {i.getUniqueName(): (i, c, folder_data(data)) for i, c, data in graphs}
        names = json.dumps([{"id": u, "label": i.getDisplayName()} for u, (i, _c, folder) in by_name.items() if not folder])
        if names != self._graphs:
            self._graphs = names
            self.graphsChanged.emit()
        self._path = [u for u in self._path if u in by_name] or [u for u, x in by_name.items() if not x[2]][:1]
        data = {}
        if self._path:
            me = self._path[-1]
            graph = Graph(by_name[me][1])
            if self._whole_paste(graph):
                self._soon.start()
                return
            uses = ng_folder.count(self._survey(project, graphs))
            ails, data = graph.look(uses)
            if ails and json.dumps(data) != self._hopeless:
                graph.heal()
                ails, data = Graph(graph.comp).look(uses)
                self._hopeless = json.dumps(data) if ails else ""
                self._soon.start()              # new folder nodes are not in the survey yet
            self._seen[me] = {n["id"] for n in data["nodes"]}
            self._tell_broken(me, data["nodes"])
            ng_icons.add_to(data["nodes"])
            data["id"] = me
            data["path"] = [{"label": by_name[u][0].getDisplayName(), "folder": by_name[u][2]} for u in self._path]
        text = json.dumps(data)
        if text != self._graph:
            self._graph = text
            self.graphChanged.emit()

    def _tell_broken(self, graph, nodes):
        """Say once which nodes of the shown graph could not be read (GraphReader.read() gives
        them without the wires that go into them), and again when the reason changes."""
        now = {(graph, n["id"], n["broken"]) for n in nodes if n.get("broken")}
        titles = {n["id"]: n["title"] for n in nodes}
        for _graph, uid, why in sorted(now - self._broken):
            log("the node %s (%s) could not be read: %s" % (titles[uid], uid, why))
            self.message.emit("The node %s could not be read. It is shown without the wires that go into it. (%s)"
                              % (titles[uid], why), True)
        self._broken = {b for b in self._broken if b[0] != graph} | now

    # -------------------------------------------------------------- making and choosing graphs

    @Slot(result=str)
    @guarded
    def compositions(self):
        """The compositions a graph can be made from."""
        p = self._project()
        feeds = ng_folder.feeds(p) if p else set()
        comps = [(i, c) for i, c in (G.compositions(p) if p else []) if not G.is_graph(c) and i.getUniqueName() not in feeds]
        return json.dumps([_entry("", "Empty Node Graph", "New", ng_icons.GRAPH_ICON)]
                          + [_entry(i.getUniqueName(), i.getDisplayName(), "From a Composition", ng_icons.COMP_ICON,
                                    "%d layers" % c.getNumLayers()) for i, c in comps])

    @Slot(str)
    @guarded
    def create(self, uid):
        """Make a graph, from a composition or ('') an empty one, and a layer that shows it in the
        Timeline's composition."""
        p = self._project()
        tl = p.getLastFocusedTimelinePanel()
        target = tl.activeComposition if tl is not None else None
        if target is not None and G.is_graph(target):
            target = None       # a graph's composition holds nodes, not layers that show graphs
        comp, host, notes = ng_convert.create(p, p.getItemByName(uid), target) if uid else ng_convert.create_empty(p, target)
        self._path = [comp.getProjectItem().getUniqueName()]
        if host is not None:
            tl.setSelectedRows([tl.getRow(host)])
        self.refresh()
        self.graphMade.emit()
        if host is None:
            notes = ["The Timeline shows no composition that a layer could be added to"] + notes
        self.message.emit("; ".join(notes) or "Node graph layer added.", bool(notes))

    @Slot()
    def askForComposition(self):
        self.pickerWanted.emit()

    def _go(self, path):
        self._follow_timeline(self._project())      # else what it was set to just now would be followed next
        self._path = path
        self.refresh()

    @Slot(str)
    @guarded
    def show(self, uid):
        self._go([uid])

    @Slot(int)
    @guarded
    def goUp(self, index):
        """Back to the graph at a place of the path."""
        self._go(self._path[:index + 1])

    @Slot(str)
    @guarded
    def enter(self, uid):
        """Show the graph in a folder node, or the node graph that a layer shows."""
        comp = inner(self._graph_now().layer(uid))
        if comp is None or not G.is_graph(comp):
            raise G.GraphError("There is no node graph in it any more.")
        self._go(self._path + [comp.getProjectItem().getUniqueName()])

    # -------------------------------------------------------------- wires and nodes

    @Slot(str, str, str)
    @guarded
    def connectNodes(self, srcs, dsts, key):
        """``srcs``, ``dsts``: JSON lists of ids, in the order in which they are wired."""
        refused = self._graph_now().connect(json.loads(srcs), json.loads(dsts), key)
        self.refresh()
        self._say("; ".join(refused))

    @Slot(str)
    @guarded
    def connectThrough(self, legs):
        """``legs``: a JSON list of [srcs, dsts, key], what connectNodes() takes, wired in that order
        as one undo step."""
        refused = self._graph_now().connect_through([tuple(leg) for leg in json.loads(legs)])
        self.refresh()
        self._say("; ".join(refused))

    @Slot(str, str, str, str, str)
    @guarded
    def rewire(self, src, old_dst, old_key, dst, key):
        self._graph_now().rewire(src, old_dst, old_key, dst, key)
        self.refresh()

    @Slot(str, str)
    @guarded
    def disconnectNode(self, dst, key):
        self._graph_now().disconnect(dst, key)
        self.refresh()

    @Slot(str)
    @guarded
    def moveNodes(self, places):
        """``places``: JSON {id: [x, y]}. The panel shows them already; the next look confirms, and
        would also tell when the move was undone before it."""
        self._graph_now().move(json.loads(places))
        self._graph = ""

    @Slot(str, str, str, str)
    @guarded
    def insertNodes(self, ids, dst, key, places):
        """Nodes were dropped on the wire that brings picture ``key`` to ``dst``."""
        self._graph_now().insert(json.loads(ids), dst, key, json.loads(places))
        self._graph = ""            # the panel moved them already: make it look again
        self.refresh()

    @Slot(str, str)
    @guarded
    def takeOutNodes(self, ids, places):
        """Nodes were dragged out of their wires and dropped on the board."""
        self._graph_now().take_out(json.loads(ids), json.loads(places))
        self._graph = ""
        self.refresh()

    @Slot(str)
    @guarded
    def removeNodes(self, ids):
        self._say(ng_folder.remove(self._graph_now(), json.loads(ids)))
        self.refresh()

    @Slot(str)
    @guarded
    def groupNodes(self, ids):
        uid, note = ng_group.group(self._graph_now(), json.loads(ids))
        self.refresh()
        self.nodesAdded.emit(json.dumps([uid]))
        self._say(note)

    @Slot(str, float, float, str)
    @guarded
    def addNode(self, entry, x, y, after):
        """``entry``: an id of catalog(); ``after``: JSON list of the selected nodes, the new one
        goes behind it."""
        g = self._graph_now()
        kind, _, what = entry.partition(":")
        after = [u for u in json.loads(after) if g.has(u)]      # in the order they were selected
        behind = after[0] if len(after) == 1 else ""
        if kind == "fx":
            uid = g.add_modifier_node(what, x, y, behind)
        elif what == R.FOLDER:
            uid, note = ng_folder.add(g, x, y, behind)
            self._say(note)
        elif kind == "util":
            uid = g.add_utility(what, x, y, after if what in (R.MERGED, R.OUTPUT) else [behind])
        else:
            uid = g.add_source(what, x, y)
        self.refresh()
        self.nodesAdded.emit(json.dumps([uid]))

    @Slot(str, str, float, float, str)
    @guarded
    def dropItems(self, data, urls, x, y, wire):
        """Something was dropped on the graph: ``data`` of a Project panel drag, or ``urls`` (JSON)
        of files from outside. ``wire``: JSON [id, key] of the wire it was dropped on, or ''."""
        g = self._graph_now()
        files = [QUrl(u).toLocalFile() for u in json.loads(urls)]
        names = self._dragged_names(data) if data else []
        if data and not names:
            raise G.GraphError("The dragged items could not be read. They can be added with the Generator button.")
        ids, notes = ng_folder.drop(g, names, files, x, y, json.loads(wire) if wire else None)
        self.refresh()
        if ids:
            self.nodesAdded.emit(json.dumps(ids))
        self._say("; ".join(notes))

    # Layers out of the Outliner and presets out of the Presets panel (ng_drops.py). They are
    # taken in a moment after the drop: the panel that the drag came from is still inside its
    # own drag call then, and a drop of layers switches the Timeline's composition.

    def _do_jobs(self):
        jobs, self._jobs = self._jobs, []
        for job in jobs:
            job()

    def _later(self, job):
        self._jobs.append(job)
        self._after.start()

    @Slot(str, result=str)
    def presetDropKind(self, refs):
        """For the drop area: what a drag from the Presets panel would do here ("mod", "gen",
        "layer"), or '' when the graph takes none of its presets."""
        try:
            import ng_drops
            return ng_drops.preset_kind(refs)
        except Exception as e:
            log("presetDropKind failed: %s: %s" % (type(e).__name__, e))
            return ""

    @Slot(str, float, float, str, int, str)
    def dropPresets(self, refs, x, y, node, at, wire):
        """Presets were dropped: on the node ``node`` (``at``: the place among its modifiers, -1
        the end), on the wire ``wire`` (JSON [id, key]), or on the board."""
        self._later(lambda: self._drop_presets(refs, x, y, node, at, wire))

    @guarded
    def _drop_presets(self, refs, x, y, node, at, wire):
        import ng_drops
        g = self._graph_now()
        ids, tags, notes = ng_drops.drop_presets(g, self._timeline(g.project), refs, x, y, node, at,
                                                 json.loads(wire) if wire else None)
        log("presets dropped (%s; on %r at %d; wire %s): %d nodes, %d modifiers%s"
            % (" ".join(str(refs).split()), node, at, wire or "-", len(ids), len(tags), "".join("; " + n for n in notes)))
        self.refresh()
        if ids:
            self.nodesAdded.emit(json.dumps(ids))
        if tags:
            self.tagsAdded.emit(json.dumps(tags))
        self._say("; ".join(notes))

    @Slot(float, float, str)
    def dropLayers(self, x, y, wire):
        """Layers were dragged in from the Outliner (which told ap_backend.DRAGGED what it
        drags): copies of them become nodes."""
        self._later(lambda: self._drop_layers(x, y, wire))

    @guarded
    def _drop_layers(self, x, y, wire):
        import ap_backend
        import ng_drops
        note = ap_backend.DRAGGED
        fresh = time.monotonic() - note.get("time", 0.0) < ap_backend.DRAG_MAX_AGE
        layers, comp = (note.get("layers") or [], note.get("comp")) if fresh else ([], None)
        note["layers"], note["comp"] = [], None
        if not layers:
            raise G.GraphError("The dragged layers could not be read.")
        g = self._graph_now()
        ids, pasted, notes = ng_drops.drop_layers(g, self._timeline(g.project), layers, comp, x, y,
                                                  json.loads(wire) if wire else None)
        log("%d layers dropped (wire %s): %d nodes%s" % (len(layers), wire or "-", len(ids), "".join("; " + n for n in notes)))
        self._pasted_into(g, pasted)
        self.refresh()
        if ids:
            # selected here but not in the Timeline: that would take the Timeline, and the
            # Outliner with it, into the graph's composition and away from the layers
            self.nodesDropped.emit(json.dumps(ids))
        self._say("; ".join(notes))

    @Slot(str, str, bool)
    @guarded
    def switchNodes(self, what, ids, on):
        """``what``: "visible", "solo", "fx" or "open"."""
        g = self._graph_now()
        switch = {"visible": g.set_visible, "solo": g.set_solo, "fx": g.set_fx, "open": g.set_open}[what]
        switch([u for u in json.loads(ids) if g.has(u)], on)
        self.refresh()

    @Slot(str, str)
    @guarded
    def setColor(self, ids, color):
        """``color``: "#rrggbb", or '' for the usual one."""
        g = self._graph_now()
        g.set_color([u for u in json.loads(ids) if g.has(u)], color)
        self.refresh()

    @Slot(str)
    @guarded
    def chooseOut(self, uid):
        self._graph_now().choose_out(uid)
        self.refresh()

    @Slot(str, str)
    @guarded
    def setSource(self, ids, entry):
        self._graph_now().set_generator(json.loads(ids), entry.partition(":")[2])
        self.refresh()

    @Slot(str, str)
    @guarded
    def renameNode(self, uid, name):
        ng_folder.rename(self._graph_now(), uid, name)
        self.refresh()

    # -------------------------------------------------------------- modifiers on nodes

    # ``tags``: JSON list of [id of the node, name of the modifier]

    @staticmethod
    def _tags(text):
        return [tuple(t) for t in json.loads(text)]

    @Slot(str, str)
    @guarded
    def addModifier(self, ids, entry):
        self._graph_now().add_modifier(json.loads(ids), entry.partition(":")[2])
        self.refresh()

    @Slot(str, str, int, bool)
    @guarded
    def moveModifiers(self, tags, dst, at, copy):
        """To another place, or copies of them there."""
        new = self._graph_now().move_modifiers(self._tags(tags), dst, at, copy)
        self.refresh()
        self.tagsAdded.emit(json.dumps(new))

    @Slot(str, float, float, bool)
    @guarded
    def pullModifiers(self, tags, x, y, copy):
        """Make nodes of them, or of copies of them."""
        new = self._graph_now().pull_modifiers(self._tags(tags), x, y, copy)
        self.refresh()
        self.nodesAdded.emit(json.dumps(new))

    @Slot(str, str, int)
    @guarded
    def absorbNode(self, uid, dst, at):
        """A modifier node was dropped on the modifiers of another node."""
        self._graph_now().absorb(uid, dst, at)
        self.refresh()

    @Slot(str, bool)
    @guarded
    def switchModifiers(self, tags, on):
        self._graph_now().switch_modifiers(self._tags(tags), on)
        self.refresh()

    @Slot(str)
    @guarded
    def removeModifiers(self, tags):
        self._graph_now().remove_modifiers(self._tags(tags))
        self.refresh()

    # -------------------------------------------------------------- folders, copy and paste

    @Slot(str, result=str)
    @guarded
    def folderChoices(self, uid):
        """What the link button of a folder node offers."""
        g = self._graph_now()
        comp = inner(g.layer(uid))
        now = comp.getProjectItem() if comp is not None else None
        links = len(ng_folder.uses_of(comp)) if comp is not None else 0
        out = []
        if links > 1:
            out.append(_entry("release", "Release Link", "%d linked as %s" % (links, now.getDisplayName()), ng_icons.LINK_ICON))
        but = self._path + ([now.getUniqueName()] if now is not None else [])
        return json.dumps(out + [_entry(i.getUniqueName(), i.getDisplayName(), "Link to", ng_icons.FOLDER_ICON)
                                 for i in ng_folder.folders(g.project) if i.getUniqueName() not in but])

    @Slot(str, str)
    @guarded
    def linkFolders(self, ids, choice):
        g = self._graph_now()
        ids = [u for u in json.loads(ids) if g.has(u)]
        if choice == "release":
            ng_folder.release(g, ids)
        else:
            self._say(ng_folder.link(g, ids, g.project.getItemByName(choice)))
        self.refresh()

    def _copied(self, what, clip, verb):
        self._set_clip(what, clip)
        self.message.emit("%s %s" % (self._get_clip(), verb), False)

    @Slot(str, bool)
    @guarded
    def copyNodes(self, ids, cut):
        g, ids, note = self._graph_now(), json.loads(ids), ""
        if cut:
            clip, note = ng_folder.cut(g, self._timeline(g.project), ids)
            self.refresh()
        else:
            clip = ng_folder.copy(g, self._timeline(g.project), ids)
        if clip:
            self._copied("nodes", clip, "cut" if cut else "copied")
        self._say(note)

    @Slot(str, bool)
    @guarded
    def copyModifiers(self, tags, cut):
        g, tags = self._graph_now(), self._tags(tags)
        clip = g.copy_modifiers(tags)
        if cut:
            g.remove_modifiers(tags)
            self.refresh()
        self._copied("modifiers", clip, "cut" if cut else "copied")

    @Slot(float, float, str)
    @guarded
    def paste(self, x, y, ids):
        """Copied nodes at a place, copied modifiers on the nodes ``ids`` or, without any, as nodes."""
        what, clip = self._clip
        if not what:
            return
        g, note = self._graph_now(), ""
        if what == "nodes":
            new, note = ng_folder.paste(g, self._timeline(g.project), clip, x, y)
            self._pasted_into(g, new)
            tags = []
        else:
            tags, new = g.paste_modifiers(clip, [u for u in json.loads(ids) if g.has(u)], x, y)
        self.refresh()
        if new:
            self.nodesAdded.emit(json.dumps(new))
        if tags:
            self.tagsAdded.emit(json.dumps(tags))
        self._say(note)

    @Slot(str, float, float)
    @guarded
    def duplicateNodes(self, ids, dx, dy):
        g = self._graph_now()
        new, note = ng_folder.duplicate(g, self._timeline(g.project), json.loads(ids), dx, dy)
        self._pasted_into(g, new)
        self.refresh()
        self.nodesAdded.emit(json.dumps(new))
        self._say(note)

    # -------------------------------------------------------------- into the Inspector

    @staticmethod
    def _timeline(project):
        tl = project.getLastFocusedTimelinePanel()
        if tl is None:
            raise G.GraphError("This needs a Timeline panel in the layout.")
        return tl

    def _select(self, comp, effects):
        """Select layers or modifiers in the Timeline, which brings their settings into the
        Inspector. That needs the graph's composition in the Timeline; the Viewer keeps showing
        what it showed."""
        p = comp.getProject()
        tl, viewer = self._timeline(p), p.getLastFocusedViewerPanel()
        source = viewer.mainSource if viewer is not None else None
        if tl.activeComposition != comp:
            tl.activeComposition = comp
        tl.setSelectedRows([tl.getRow(e) for e in effects])
        if source is not None and viewer.mainSource != source:
            viewer.mainSource = source

    @Slot(str)
    @guarded
    def selectNodes(self, ids):
        """A modifier node is a layer with one modifier, and that is what the user means: its
        settings come into the Inspector, not those of the layer around it."""
        g = self._graph_now()
        ids = [u for u in json.loads(ids) if g.has(u)]
        self._select(g.comp, [(g.own(u) if g.kind(u) == R.FX else None) or g.layer(u) for u in ids])

    @Slot(str)
    @guarded
    def selectModifiers(self, tags):
        g = self._graph_now()
        self._select(g.comp, [g.mod(u, n) for u, n in self._tags(tags) if g.has(u)])

    # -------------------------------------------------------------- what can be added

    @Slot(str, result=str)
    @guarded
    def catalog(self, which):
        """What can be added, as a list to choose from. ``which``: "layer" (the project's pictures and
        the generators), "modifier", "utility", or "all"."""
        ng_icons.load()
        out, everything = [], which == "all"
        if everything or which == "utility":
            out += [_entry("util:" + kind, label, "Utility" if everything else "", icon) for kind, label, icon in (
                (R.MERGED, "Merge", ng_icons.MERGE_ICON), (R.ADJUST, "Adjustment Layer", ng_icons.ADJUST_ICON),
                (R.TRANSFORM, "Transform", ng_icons.TRANSFORM_ICON), (R.FOLDER, "Node Folder", ng_icons.FOLDER_ICON),
                (R.OUTPUT, "Graph Out", ng_icons.GRAPH_ICON))]
        if everything or which == "layer":
            p = self._project()
            hide = ng_folder.feeds(p) | {i.getUniqueName() for i in ng_folder.folders(p)} | set(self._path)
            items = [i for i in p.getAllProjectItems() if i.getUniqueName() not in hide and G.has_picture(i)]
            out += [_entry("src:item:" + i.getUniqueName(), i.getDisplayName(), "From the Project", ng_icons.of_item(i))
                    for i in items]
            out += self._effects("Generators", "src", Autograph.app.getGeneratorsClassID(G.IMAGE))
        if everything or which == "modifier":
            # a Merge is a node of its own kind here
            out += self._effects("Modifiers" if everything else "", "fx",
                                 [c for c in Autograph.app.getModifiersClassID(G.IMAGE) if c != W.MERGE])
        return json.dumps(out)

    @staticmethod
    def _effects(section, kind, ids):
        # a Layer Image is what a wire is made of, so it is no choice
        rows = [_entry("%s:%s" % (kind, c), ng_icons.label(c), section, ng_icons.of_effect(c, kind == "src"))
                for c in ids if c != G.LAYER_IMAGE]
        return sorted(rows, key=lambda r: r["label"].lower())
