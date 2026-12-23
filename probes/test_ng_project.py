"""Node graphs in the Project panel (icon in the list and in the grid), and dropping project items
and files on the graph. An OS drag cannot be scripted: the drag events are sent to the window with
the data a real one carries. Needs the installed plug-in (-Install autograph_4d)."""
import base64, os, struct
HERE = os.path.dirname(os.environ["AG_PROBE_OUT"])
src = open(os.path.join(HERE, "test_ng_panel.py"), encoding="utf8").read().split("\nsequence(w")[0]
exec(compile(src.replace('"test_ng_panel.txt"', '"test_ng_project.txt"').replace('"ng_panel")', '"ng_project")'), "helpers", "exec"))
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
ASSETS = "C:/Program Files/Maxon Autograph 2027/resources/BuiltinAssets/"


def find(name):
    """The item of that name; the one that is shown when several carry it."""
    found = [i for i in items() if i.objectName() == name]
    return next((i for i in found if i.isVisible()), found[0] if found else None)


def ui():
    return __import__("ng_plugin")._ui


def panel_content():
    return next(i for i in items() if i.metaObject().className().startswith("ProjectPanelContent"))


def own_stores():
    """The preset stores and the Presets panel's library read and write files of the test's own."""
    __import__("ap_presets").shared().use_file(os.path.join(OUTD, "presets.json"))
    __import__("pp_library").shared().use_file(os.path.join(OUTD, "library.json"))
    __import__("rq_presets").shared().use_file(os.path.join(OUTD, "rq_presets.json"))


def create():
    own_stores()        # first: the Sources panel, the Outliner and the Presets panel open later in this test
    e = proj.importFootage(ASSETS + "Car_Chase.mp4", False, None, True); K.append(e); e.getProjectItem().setDisplayName("Film")
    f = proj.createFolder(None, True); K.append(f); f.setDisplayName("Folder")
    c = proj.createComposition(f, True); K.append(c); c.getProjectItem().setDisplayName("In a folder"); S["deep"] = c
    c.setFormat(640, 360, 1.0); layer(c, "X", eff("Autograph.NoiseGenerator"))
    a = proj.importFootage(ASSETS + "Music.wav", False, None, True); K.append(a); a.getProjectItem().setDisplayName("Sound")
    backend().create(S["src"].getProjectItem().getUniqueName())
    S["graph"] = next(i for i, c in ((i, i.getMainEffectInstance()) for i in proj.getAllProjectItems()) if i.getDisplayName() == "Shot 010 Graph"); K.append(S["graph"])


def icons(kind="list"):
    """{item name: file name of its icon} as the panel shows them."""
    out = {}
    if kind == "list":
        for r in [i for i in items() if i.metaObject().className() == "ProjectPanelTreeViewDelegate"]:
            lab = [i for i in items_below(r) if i.metaObject().className().startswith("IconLabel")]
            text = [i for i in items_below(r) if isinstance(i.property("text"), str) and i.property("text")]
            img = [i for i in items_below(lab[0]) if "IconImage" in i.metaObject().className()] if lab else []
            if img and text and r.isVisible():
                out[text[0].property("text")] = img[0].property("source").toString().split("/")[-1]
    else:
        for c in [i for i in items() if i.metaObject().indexOfProperty("typeIcon") >= 0]:
            img = [i for i in items_below(c) if i.objectName() == "ngIcon"]
            out[c.property("name")] = img[0].property("source").toString().split("/")[-1] if img else "untouched"
    return out


def items_below(root):
    out, stack = [], list(root.childItems())
    while stack:
        it = stack.pop(0); K.append(it); out.append(it); stack[:0] = it.childItems()
    return out


def list_icons():
    got = icons(); check("only the graph has the icon", got.get("Shot 010 Graph") == "icon_node_graph.svg" and list(got.values()).count("icon_node_graph.svg") == 1, got)


def add_many():
    """Rows are used again for other items when the list changes."""
    for n in ("Aaa", "Bbb", "Ccc"):
        c = proj.createComposition(None, True); K.append(c); c.getProjectItem().setDisplayName(n)
    S["graph"].setDisplayName("Aab Graph")


def list_icons2():
    got = icons(); check("still right after items came in above", got.get("Aab Graph") == "icon_node_graph.svg" and list(got.values()).count("icon_node_graph.svg") == 1, got)
    S["graph"].setDisplayName("Shot 010 Graph")


def layout(grid):
    """As the Project panel's own view button does."""
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(b"""import QtQuick
import com.leftangle.AppLib 1.0 as AppLib
QtObject { function go(c, grid) { c.projectPanel.layoutMode = grid ? AppLib.ProjectPanel.Grid : AppLib.ProjectPanel.Tree } }"""), QUrl("ng_layout.qml"))
    h = comp.create(); K.extend([comp, h])
    QMetaObject.invokeMethod(h, "go", Q_ARG("QVariant", panel_content()), Q_ARG("QVariant", grid))


def to_grid(): layout(True)


def grid_icons():
    got = icons("grid"); w("   grid", got)
    check("grid: only the graph has the icon", got.get("Shot 010 Graph") == "icon_node_graph.svg" and list(got.values()).count("icon_node_graph.svg") == 1)


def back(): layout(False)


def data(names):
    """What a Project panel drag of these items carries."""
    br = __import__("ng_plugin").bridge()
    QMetaObject.invokeMethod(br, "addresses", Q_ARG("QVariant", panel_content().property("projectItemTreeModel")))
    at = {u: int(p.split("(0x")[1].rstrip(")").split(",")[0], 16) for p, u in json.loads(br.property("out"))}
    S["pairs"] = at
    by = {i.getDisplayName(): i.getUniqueName() for i in proj.getAllProjectItems()}
    return base64.b64encode(struct.pack(">i", len(names)) + b"".join(struct.pack(">Q", at[by[n]]) for n in names))


def drop(mime, dx=0.5, dy=0.85):
    v = find("ngView"); win = v.window(); p = v.mapToScene(QPointF(v.width() * dx, v.height() * dy))
    S["at"] = p; K.append(mime)
    dr = find("ngDrop")
    if not dr.contains(dr.mapFromScene(p)): w("      NOT ON THE GRAPH:", (round(p.x()), round(p.y())), "view", (round(v.width()), round(v.height())))
    for ev in (QDragEnterEvent(p.toPoint(), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier),
               QDragMoveEvent(p.toPoint(), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier),
               QDropEvent(p, Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)):
        K.append(ev); QCoreApplication.sendEvent(win, ev)
    return ev


def item_mime(names):
    m = QMimeData(); m.setData("ProjectPanelDragMimeTypeKey", QByteArray(data(names))); return m


def drop_items():
    S["t0"] = titles()
    ev = drop(item_mime(["Film", "In a folder"]))
    check("drop accepted as a copy", ev.isAccepted() and ev.dropAction() == Qt.CopyAction, ev.dropAction())
    w("   ", S["at"]); check("every item has an address", len(S["pairs"]) == len(proj.getAllProjectItems()) - 1, (len(S["pairs"]), len(proj.getAllProjectItems())))
    new = [t for t in titles() if t not in S["t0"]]
    check("film and composition are nodes", sorted(new) == ["Film", "In a folder"], new)
    v = find("ngView"); r = find("nodeGraphRoot"); n = find("ngNode_Film"); q = n.mapToScene(QPointF(75, 15))
    check("where it was dropped", abs(q.x() - S["at"].x()) < 40 and abs(q.y() - S["at"].y()) < 12, (q, S["at"]))


def undo_drop():
    proj.undo(); backend().refresh(); check("one undo removes both", titles() == S["t0"], titles()); proj.redo(); backend().refresh()


def drop_bad():
    S["t0"] = titles(); drop(item_mime(["Sound", "Folder", "Shot 010 Graph"]), 0.2)
    check("sound, folder and the graph itself are refused", titles() == S["t0"], find("ngNote").property("text"))
    m = QMimeData(); m.setData("ProjectPanelDragMimeTypeKey", QByteArray(base64.b64encode(struct.pack(">iQ", 1, 0x1234)))); drop(m, 0.2)
    check("an unknown address is refused", titles() == S["t0"], find("ngNote").property("text"))


def drop_files():
    n = len(proj.getAllProjectItems()); S["t0"] = titles()
    m = QMimeData(); m.setUrls([QUrl.fromLocalFile(ASSETS + f) for f in ("Forest.jpg", "Car_Chase.mp4", "20_people.csv")]); drop(m, 0.8, 0.6)
    new = [t for t in titles() if titles().count(t) > S["t0"].count(t)]
    check("files: the picture and the known film", "Forest.jpg" in new and "Film" in titles(), (new, find("ngNote").property("text")))
    check("the film was not imported twice", len(proj.getAllProjectItems()) == n + 1, [i.getDisplayName() for i in proj.getAllProjectItems()])


def drop_on_wire():
    """Onto the wire from the merge to the output: one more layer of the merge."""
    v = find("ngView"); a, b = centre(find("ngBottom_Merge")), top("Graph Out"); q = v.mapFromScene((a + b) / 2)
    S["t0"] = ws()
    drop(item_mime(["Film"]), q.x() / v.width(), q.y() / v.height())
    new = [x for x in ws() if x not in S["t0"]]
    check("dropped on a wire", new == ["Film>Graph Out.1"], (new, ws()))


def make_folder():
    backend().addNode("util:folder", 900, 500, "[]")


def drop_folder():
    """A node folder out of the Project panel is a node of that folder, not a layer with its picture."""
    drop(item_mime(["Node Folder"]), 0.15, 0.4); f = [n for n in graph()["nodes"] if n["title"] == "Node Folder"]; check("a dropped node folder is a folder node", [n["kind"] for n in f] == ["folder", "folder"] and [n["links"] for n in f] == [2, 2], [(n["kind"], n["links"]) for n in f]); settle(200); capture("3b_folder")()



# ------------------------------------------------------------------ with the other panels of Autograph 4D

_PANELS = b"""
import QtQuick
QtObject {
    property string out: ""
    function set(button, label, on) {
        out = "not found"
        function look(m) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.toggle) { if (e.checked !== on) e.toggle(); out = on ? "opened" : "closed"; return true }
                if (e.entries && look(e)) return true
            }
            return false
        }
        look(button.model)
    }
}
"""


def panel_menu(label, on):
    """Tick or untick a panel's entry of the Panels menu."""
    if "panels" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine()); comp.setData(QByteArray(_PANELS), QUrl("ng_test_panels.qml"))
        S["panels"] = comp.create(); K.extend([comp, S["panels"]])
    for it in items():
        if it.metaObject().className().startswith("MenuBarButton") and it.property("text") == "Panels":
            QMetaObject.invokeMethod(S["panels"], "set", Q_ARG("QVariant", it), Q_ARG("QVariant", label), Q_ARG("QVariant", on))
            w("   Panels > %s: %s" % (label, S["panels"].property("out")))


def live(kind): return __import__("ap_live").get(kind)
def shown(): r = find("nodeGraphRoot"); return r is not None and r.isVisible()
def path(): return [p["label"] for p in graph()["path"]]


def open_others():
    """The Sources panel and the Outliner, as tabs beside the Node Graph."""
    S["behind"] = True; panel_menu("Sources", True); panel_menu("Outliner", True)


def sources_icons():
    sp = live("sources"); check("Sources panel made", sp is not None)
    w("   the Node Graph panel is %s now" % ("still in front" if shown() else "behind another tab"))
    sp._poll_impl()
    icon = {it.name: sp._icon_of(it).replace("\\", "/").split("/")[-1].replace(".svg", "") for it in sp._items.values()}
    check("Sources: the node graph has Node Graph's icon", icon.get("Shot 010 Graph") == "icon_node_graph", icon)
    check("Sources: a node folder has the folder's", icon.get("Node Folder") == "ng_folder" and icon.get("Node Folder Input") == "ng_folder", icon)
    check("Sources: other compositions keep theirs", icon.get("Main") == "Composition" and icon.get("Shot 010") == "Composition" and icon.get("Film") == "Video", icon)
    rows = {r.state["name"]: r.state["icon"].replace("\\", "/").split("/")[-1].replace(".svg", "") for r in sp._rows.rows}
    check("Sources: the row shows it", rows.get("Shot 010 Graph") == "icon_node_graph" and rows.get("Main") == "Composition", rows)
    S["kinds"] = dict(__import__("ng_plugin").kinds(proj)); w("   kinds", sorted(S["kinds"].values()))


def host_layer():
    """The layer of Main that shows the graph, as the Outliner knows it."""
    ol = live("outliner"); show(S["main"]); ol._poll_impl()
    N = __import__("ng_plugin")
    return ol, next((L for L in ol._layers if N.graph_of(L.layer)), None)


def away():
    """Into the node folder, so that showing the graph again can be told."""
    f = next(n for n in graph()["nodes"] if n["kind"] == "folder"); backend().enter(f["id"])
    check("inside the folder", len(path()) == 2, path())


def outliner_icon():
    ol, L = host_layer(); check("Outliner made, and it lists the node graph layer", ol is not None and L is not None, [x.name for x in ol._layers] if ol else None)
    S["host"] = L.uid
    check("Outliner: the layer's source has Node Graph's icon", ol._icon(L.layer).replace("\\", "/").endswith("icon_node_graph.svg"), ol._icon(L.layer))


def outliner_opens():
    ol, L = host_layer(); S["was_shown"] = shown()
    ol.openLayer(L.uid); settle(200)
    check("Outliner: a double click shows the graph in the Node Graph panel", path() == ["Shot 010 Graph"], path())
    check("Outliner: and stays in its own composition", ol.property("compId") == S["main"].getUniqueName() or not ol._history, (ol.property("compId"), ol._history))


def outliner_opened():
    check("the Node Graph panel is in front", shown(), "it was %s before" % ("in front" if S["was_shown"] else "behind another tab"))
    panel = next((p for p in proj.getPanels() if p.displayName == "Node Graph"), None); K.append(panel)
    check("and Autograph knows that it is", panel is not None and panel.visible, panel.visible if panel is not None else None)


def close_graph_panel(): away(); panel_menu("Node Graph", False)


def closed():
    S["closed"] = not shown(); w("   Node Graph panel closed: %s" % S["closed"])


def sources_opens():
    sp = live("sources"); sp._poll_impl()
    it = next(i for i in sp._items.values() if i.name == "Shot 010 Graph")
    sp.openItem(it.uid); settle(200)
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl)
    check("Sources: a double click on a node graph shows it in the panel", __import__("ng_plugin").backend()._path == [it.u], __import__("ng_plugin").backend()._path)
    check("Sources: the Timeline stays where it was", tl.activeComposition == S["main"], tl.activeComposition.getProjectItem().getDisplayName())


def sources_opened():
    if not S["closed"]:
        w("   SKIPPED: the panel could not be closed by script, so opening it was not seen"); check("the Node Graph panel is in front", shown())
        return
    check("the closed Node Graph panel was opened again", shown() and path() == ["Shot 010 Graph"], (shown(), path() if shown() else ""))


def drop_from_sources():
    """A drag out of the Sources panel carries the data that the panel makes itself."""
    sp = live("sources"); sp._poll_impl(); S["t0"] = titles()
    it = next(i for i in sp._items.values() if i.name == "In a folder")
    text = sp.beginDrag(it.uid); sp.endDrag()
    check("Sources makes the drag's data", bool(text), text)
    check("and knows whose address it holds", __import__("sp_backend").names_for_drag(text) == [it.u], __import__("sp_backend").names_for_drag(text))
    m = QMimeData(); m.setData("ProjectPanelDragMimeTypeKey", QByteArray(text.encode("ascii")))
    ev = drop(m, 0.3, 0.25)
    new = sorted({t for t in titles() if titles().count(t) > S["t0"].count(t)})
    check("a composition dragged from the Sources panel is a node", ev.isAccepted() and new == ["In a folder"], (new, find("ngNote").property("text")))



# ------------------------------------------------------------------ layers from the Outliner, presets from the Presets panel

def drop_scene(mime, p):
    """Drop at a point of the window."""
    v = find("ngView"); q = v.mapFromScene(p); return drop(mime, q.x() / v.width(), q.y() / v.height())


def look_at(gx, gy, zoom=0.6):
    """Put a place of the graph in the middle of the view. (frameAll would not do: it frames the selected nodes only,
    and nodes that earlier steps dropped far away do not all fit at the smallest zoom.)"""
    r = find("nodeGraphRoot"); r.setProperty("zoom", zoom); QMetaObject.invokeMethod(r, "centreOn", Q_ARG("QVariant", float(gx)), Q_ARG("QVariant", float(gy))); settle(200)


def places():
    v = find("nodeGraphRoot").property("places"); return v.toVariant() if hasattr(v, "toVariant") else v


def look_at_node(title): x, y = places()[node(title)["id"]][:2]; look_at(x + 95, y + 23)


def look_between(a, b):
    """The middle of the wire from one node down to another."""
    pl = places(); (ax, ay), (bx, by) = pl[node(a)["id"]][:2], pl[node(b)["id"]][:2]; look_at((ax + bx) / 2 + 95, (ay + by) / 2 + 23)


def free_board():
    """An empty stretch of the board in the middle of the view; another one each time."""
    S["free"] = S.get("free", 0) + 1; look_at(-30000, -30000 - 4000 * S["free"])


def layer_mime():
    m = QMimeData(); m.setData("application/x-ag4d-layers", QByteArray(b"selection")); return m


def preset_mime(*names):
    pp = live("presets"); pp._poll_impl()
    refs = [i["ref"] for n in names for i in pp._infos if i["name"] == n]
    m = QMimeData(); m.setData("application/x-ag4d-preset", QByteArray("\n".join(refs).encode())); return m


def gcomp(): return S["graph"].getMainEffectInstance()
def glayer(title): return next(l for l in gcomp().getLayers() if l.getDisplayName() == title)
def kinds_of(): return {n["title"]: n["kind"] for n in graph()["nodes"]}
def note(): return find("ngNote").property("text")


def more_layers():
    """Layers of Main to drag: animated, with a parent that comes along, with one that stays, an
    adjustment layer, a camera."""
    c = S["main"]; show(c)
    g = eff("Autograph.CircleGenerator"); a = layer(c, "Animated", g); setv(g, "radius", 60.0)
    px = a.param("transform").param("position")
    for t, v in ((0.0, -300.0), (2.0, 300.0)): px.setValue(v, t, 0, True)
    setv(a, "blendMode", "Screen"); setv(a, "opacity", 0.5)
    n = layer(c, "Lead", None); ch = layer(c, "Child", eff("Autograph.PolygonGenerator"))
    st = layer(c, "Stay", None); lo = layer(c, "Lonely", eff("Autograph.GridGenerator"))
    for kid, par in ((ch, n), (lo, st)):
        m = eff("Autograph.ParentTransform2DModifier"); kid.param("transform").getModifiersList(0).addModifier(m, True)
        m.param("parent").setDriverParam(par.param("transform"), -1, -1, True)
    ad = layer(c, "Adjust", None); setv(ad, "isAdjustmentLayer", True)
    ad.param("source").getModifiersList(0).addModifier(eff("Autograph.BlurModifier"), True)
    cam = Autograph.CameraLayer(); K.append(cam); c.addLayer(cam, True); cam.setDisplayName("Cam")
    S["main_layers"] = c.getNumLayers()


def drag_from_outliner(*names):
    """What the Outliner does when a drag of these layers leaves it."""
    ol = live("outliner"); show(S["main"]); ol._poll_impl()
    by = {L.name: L.uid for L in ol._layers}
    ol.select(by[names[0]], False, False)
    for n in names[1:]: ol.select(by[n], True, False)
    ol.beginExternalDrag(by[names[0]])
    return ol


def drop_layers():
    S["behind"] = False; __import__("ng_plugin").show_panel(); settle(300)
    S["t0"] = titles(); ol = drag_from_outliner("Animated", "Lead", "Child", "Lonely", "Adjust", "Cam"); free_board()
    ev = drop(layer_mime(), 0.3, 0.5); check("a drag of layers is accepted", ev.isAccepted(), ev.dropAction())


def dropped_layers():
    k = kinds_of(); new = sorted(t for t in titles() if t not in S["t0"]); w("   new", new, "|", note())
    check("layers from the Outliner are nodes", [k.get(t) for t in ("Animated", "Lead", "Child", "Lonely", "Adjust")] == ["layer", "transform", "layer", "layer", "adjust"], {t: k.get(t) for t in new})
    check("the camera is left out, and the panel says so", "Cam" not in k and "3D layers" in note(), note())
    px = glayer("Animated").param("transform").param("position")
    check("the copy kept its keyframes", px.getCurve(0).getKeyFrameCount() == 2 and abs(px.getValues(2.0)[0] - 300.0) < 0.01, (px.getCurve(0).getKeyFrameCount(), px.getValues(2.0)))
    check("a parent that came along is a wire", "Lead>Child.transform" in ws(), [x for x in ws() if "transform" in x])
    lo = glayer("Lonely"); cls = [m.getClassID() for m in lo.param("transform").getModifiersList(0).getModifiers()]
    check("a parent that stayed behind is taken off, and the panel says so", not cls and "Lonely" in note(), (cls, note()))
    check("the modifiers of the adjustment layer are on its node", mods("Adjust") == ["Blur"], mods("Adjust"))
    check("blend mode and opacity on the board: the panel says so", "Animated: its blend mode" in note(), note())
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl); ol = live("outliner"); ol._poll_impl()
    check("the originals stay, and the Timeline is back in their composition", S["main"].getNumLayers() == S["main_layers"] and tl.activeComposition == S["main"], (S["main"].getNumLayers(), S["main_layers"]))
    check("the Outliner stays where it was", ol.property("compId") == S["main"].getUniqueName(), ol.property("compId"))
    sel = find("nodeGraphRoot").property("selected"); sel = sel.toVariant() if hasattr(sel, "toVariant") else sel
    check("the new nodes are selected", sorted(n["title"] for n in graph()["nodes"] if (sel or {}).get(n["id"])) == sorted(t for t in new if "Mask" not in t), sel)


def undo_layers():
    proj.undo(); backend().refresh(); settle(200); backend().refresh()


def undone_layers():
    check("one undo takes all of them out again", titles() == S["t0"], [t for t in titles() if t not in S["t0"]])
    proj.redo(); backend().refresh(); settle(200); backend().refresh()


def redone_layers():
    check("and a redo brings them back", "Animated" in titles() and kinds_of().get("Adjust") == "adjust", titles())


def drop_layer_on_wire():
    S["t0"] = ws(); drag_from_outliner("Animated"); look_between("Merge", "Graph Out"); a, b = centre(find("ngBottom_Merge")), top("Graph Out")
    drop_scene(layer_mime(), (a + b) / 2)


def dropped_on_wire():
    new = [x for x in ws() if x not in S["t0"]]; w("   ", new, "|", note())
    check("a layer dropped on a wire is laid over the picture", len([x for x in new if x.startswith("Animated") and ">Graph Out." in x]) == 1, new)   # (the copy is "Animated 2"; the pictures above it have a new place)
    G = __import__("ng_nodes").Graph(gcomp()); out = next(n["id"] for n in graph()["nodes"] if n["title"] == "Graph Out")
    merges = [m for _s, m in G.pictures(out) if m is not None and m.getDisplayName().startswith("Animated")]; K.extend(merges)
    got = (merges[0].param("mode").getValues(0.0)[0], round(merges[0].param("mix_with_source").getValues(0.0)[0], 3)) if merges else None
    check("with its blend mode and opacity", got == ("Screen", 0.5), got)


def presets():
    """Presets of the test's own, in a file of its own, and the Presets panel."""
    own_stores()
    A = __import__("ap_presets"); P = __import__("pp_backend"); store = A.shared()
    eng = P._apply_engine(); c = S["src"]
    b = eff("Autograph.BlurModifier"); sun = next(l for l in c.getLayers() if l.getDisplayName() == "Sun"); sun.param("source").getModifiersList(0).addModifier(b, True); setv(b, "size", [77.0, 77.0])
    store.add("fx:Blur|Image|1", "Soft 77", "", eng._snap_effect(b), "mod")
    cid = next(e["id"] for e in json.loads(backend().catalog("modifier")) if e["label"] == "Invert").split(":", 1)[1]
    i = eff(cid); sun.param("source").getModifiersList(0).addModifier(i, True)
    store.add("fx:Invert|Image|1", "Negative", "", eng._snap_effect(i), "mod")
    g = sun.param("source").getGeneratorEffect(0); K.append(g); setv(g, "radius", 123.0)
    store.add("fx:Circle|Image|1", "Big Circle", "", eng._snap_effect(g), "gen")
    store.add("item:Layer2D", "Sun Layer", "", P.snap_layer(sun, proj.getLastFocusedTimelinePanel()), "layer")
    S["behind"] = True; panel_menu("Presets", True)


def presets2():
    S["behind"] = False; __import__("ng_plugin").show_panel(); settle(300)
    pp = live("presets"); pp._poll_impl(); names = sorted(i["name"] for i in pp._infos if i["cat"] != "render"); S["render"] = next(i["name"] for i in pp._infos if i["cat"] == "render")
    check("the Presets panel lists the test's presets", names == ["Big Circle", "Negative", "Soft 77", "Sun Layer"], names)
    kinds = [backend().presetDropKind(bytes(preset_mime(n).data("application/x-ag4d-preset")).decode()) for n in ("Soft 77", "Big Circle", "Sun Layer", S["render"])]
    check("what a drag of each would do", kinds == ["mod", "gen", "layer", ""], kinds)
    look_at_node("Logo"); S["m0"] = mods("Logo"); drop_scene(preset_mime("Soft 77", "Negative"), body("Logo"))


def preset_on_node():
    got = mods("Logo"); new = got[len(S["m0"]):]; w("   ", got, "|", note())
    check("modifier presets dropped on a node are its last modifiers, in their order", new == ["Blur", "Invert"], got)
    b = next(m for m in glayer("Logo").param("source").getModifiersList(0).getModifiers() if m.getDisplayName() == "Blur"); K.append(b)
    check("with the preset's values", [round(x) for x in b.param("size").getValues(0.0)] == [77, 77], b.param("size").getValues(0.0))
    free_board(); S["t0"] = titles(); drop(preset_mime("Soft 77", "Negative"), 0.3, 0.3)


def preset_on_board():
    k = kinds_of(); new = sorted(t for t in titles() if t not in S["t0"]); w("   ", new, "|", note())
    check("on the board they are modifier nodes, wired in their order", new == ["Negative", "Soft 77"] and k["Soft 77"] == "fx" and "Soft 77>Negative.0" in ws(), (new, [x for x in ws() if "Soft" in x]))
    # right below Background, where its wire to the Merge still runs straight down (the layer of the step before lies on the other wire)
    look_at_node("Background"); S["t0"] = titles(); S["w0"] = ws()
    drop_scene(preset_mime("Negative"), centre(find("ngBottom_Background")) + QPointF(0, 9))


def preset_on_wire():
    new = [x for x in ws() if x not in S["w0"]]; gone = [x for x in S["w0"] if x not in ws()]; w("   ", new, gone, "|", note())
    check("a modifier preset dropped on a wire goes into it", len([t for t in titles() if t == "Negative"]) == 2 and "Background>Negative.0" in new and any(x.startswith("Negative>Merge.") for x in new) and any(x.startswith("Background>Merge.") for x in gone), (new, gone))
    free_board(); S["t0"] = titles(); drop(preset_mime("Big Circle"), 0.5, 0.5)


def gen_preset():
    new = [t for t in titles() if t not in S["t0"]]; w("   ", new, "|", note())
    check("a generator preset is a layer node", new == ["Big Circle"] and kinds_of()["Big Circle"] == "layer", new)
    g = glayer("Big Circle").param("source").getGeneratorEffect(0); K.append(g)
    check("with the preset's values", g is not None and g.getDisplayName() == "Circle" and round(g.param("radius").getValues(0.0)[0]) == 123, g.param("radius").getValues(0.0) if g is not None else None)
    look_at_node("Background"); S["t0"] = titles(); drop_scene(preset_mime("Big Circle"), body("Background"))


def gen_on_node():
    g = glayer("Background").param("source").getGeneratorEffect(0); K.append(g); w("   ", note())
    check("dropped on a layer node it is that node's source", titles() == S["t0"] and g.getDisplayName() == "Circle" and round(g.param("radius").getValues(0.0)[0]) == 123, (g.getDisplayName(), [t for t in titles() if t not in S["t0"]]))
    proj.undo(); backend().refresh()
    g = glayer("Background").param("source").getGeneratorEffect(0); K.append(g); check("one undo brings the old source back", g.getDisplayName() != "Circle", g.getDisplayName())
    free_board(); S["t0"] = titles(); drop(preset_mime("Sun Layer"), 0.5, 0.5)


def layer_preset():
    new = sorted({t for t in titles() if titles().count(t) > S["t0"].count(t)}); w("   ", new, "|", note())
    suns = sorted([m["label"] for m in n["mods"]] for n in graph()["nodes"] if n["title"] == "Sun" and n["kind"] == "layer")
    check("a layer preset is a layer node with its modifiers", new == ["Sun"] and ["Blur", "Hue Shift", "Blur", "Invert"] in suns and len(suns) == 2, (new, suns))
    S["t0"] = titles(); ev = drop(preset_mime(S["render"]), 0.8, 0.5); settle(300)
    check("an output preset is refused", titles() == S["t0"] and not ev.isAccepted(), (ev.isAccepted(), note()))


def damaged():
    """The graph's text can be typed into in the Inspector. Entries that were damaged there (no
    kind, a kind that is not known, a place that is no number) do not cost the graph: it is
    shown with all its nodes, and the text is sound again afterwards."""
    G, R = __import__("ng_graph"), __import__("ng_read")
    g = graph(); S["titles"] = sorted(n["title"] for n in g["nodes"]); S["wires"] = len(g["wires"])
    pasted = backend()._pasted.get(g["id"], set())         # (those have a rule of their own after an undo)
    plain = [n["id"] for n in g["nodes"] if n["kind"] == "layer" and n["id"] not in pasted]
    if len(plain) < 3:
        check("damaged entries: three layer nodes to damage", False, plain); return
    a, b, c = plain[:3]
    data = G.load(gcomp())
    del data["nodes"][a]["k"]; data["nodes"][b]["x"] = "left"; data["nodes"][c]["k"] = "banana"
    G.store(gcomp(), data, False)
    graph(); settle(300); g = graph()
    now = {n["id"]: n for n in g["nodes"]}
    check("damaged entries: every node is still shown", sorted(n["title"] for n in g["nodes"]) == S["titles"] and backend()._failure == "",
          "%s (were %s), failure %r" % (sorted(n["title"] for n in g["nodes"]), S["titles"], backend()._failure))
    check("damaged entries: kinds and places are put right", a in now and c in now and now[a]["kind"] == "layer" and now[c]["kind"] == "layer" and now[b]["x"] == 0,
          [(u, now.get(u, {}).get("kind"), now.get(u, {}).get("x")) for u in (a, b, c)])
    stored = G.load(gcomp())["nodes"]
    check("damaged entries: the text is sound again", all(e.get("k") in R.KINDS and isinstance(e.get("x"), (int, float)) for e in stored.values())
          and {a, b, c} <= set(stored), [(u, stored.get(u)) for u in (a, b, c)])
    check("damaged entries: the wires are as they were", len(g["wires"]) == S["wires"], "%d (were %d)" % (len(g["wires"]), S["wires"]))


def unreadable():
    """One node that cannot be read (here: its modifiers refuse a question) is shown in its
    place, marked, without the wires that go into it. The others are as they were, and the
    panel says so once."""
    R = __import__("ng_read")
    g = graph()
    victim = next((n for n in g["nodes"] if n["kind"] in ("fx", "merge", "adjust") and any(x["to"] == n["id"] for x in g["wires"])), None)
    if victim is None:
        check("an unreadable node: a node with a wire into it", False, [(n["title"], n["kind"]) for n in g["nodes"]]); return
    into = sum(1 for x in g["wires"] if x["to"] == victim["id"])
    said = []
    def hear(text, _is_error): said.append(text)
    K.append(hear); backend().message.connect(hear)
    real = R.GraphReader.extras
    def extras(self, uid):
        if uid == victim["id"]: raise RuntimeError("incompatible effect")
        return real(self, uid)
    R.GraphReader.extras = extras
    try:
        g2 = graph(); graph(); settle(100)
    finally:
        R.GraphReader.extras = real
    n = next((x for x in g2["nodes"] if x["id"] == victim["id"]), {})
    check("an unreadable node is shown, and marked", "incompatible effect" in str(n.get("broken")) and n.get("title") == victim["title"]
          and (n.get("x"), n.get("y")) == (victim["x"], victim["y"]) and len(g2["nodes"]) == len(g["nodes"]) and backend()._failure == "",
          "%s, %d nodes (were %d), failure %r" % (n, len(g2["nodes"]), len(g["nodes"]), backend()._failure))
    check("an unreadable node: only the wires into it are missing", not any(x["to"] == victim["id"] for x in g2["wires"])
          and len(g2["wires"]) == len(g["wires"]) - into, "%d wires (were %d, %d into it)" % (len(g2["wires"]), len(g["wires"]), into))
    told = [t for t in said if "could not be read" in t]
    check("an unreadable node: the panel says it once", len(told) == 1 and victim["title"] in told[0], said)
    backend().message.disconnect(hear)
    g3 = graph(); n3 = next(x for x in g3["nodes"] if x["id"] == victim["id"])
    check("an unreadable node: read again when it can be", not n3.get("broken") and len(g3["wires"]) == len(g["wires"]), n3.get("broken"))


def draws():
    """A picture of the graph after all of it: Autograph froze before when compositions came to depend on each other."""
    show(gcomp()); settle(800); S["shot"] = shot(os.path.join(OUTD, "viewer_at_the_end.png")); check("Autograph still draws the graph", S["shot"] == "ok", S["shot"])


sequence(w, [build, 500, open_panel, 1500, to_front, 1200, create, 2500, list_icons, capture("1_window", True), add_many, 1500, list_icons2, 500,
             to_grid, 1500, grid_icons, capture("2_grid", True), back, 800, enlarge, 1000, drop_items, undo_drop, drop_bad, drop_files, drop_on_wire, 300, capture("3_drops"), make_folder, 900, drop_folder, 500, small, 2500, capture("4_window", True),
             open_others, 3000, sources_icons, outliner_icon, away, 300, outliner_opens, 1500, outliner_opened, capture("5_from_outliner", True),
             close_graph_panel, 2000, closed, sources_opens, 3000, sources_opened, 500, drop_from_sources, 500, capture("6_from_sources", True),
             enlarge, 1200, more_layers, 800, drop_layers, 2500, dropped_layers, capture("7_layers"), undo_layers, 1200, undone_layers, 1200, redone_layers,
             drop_layer_on_wire, 2500, dropped_on_wire, capture("8_layer_on_wire"), presets, 3000, presets2, 1200, preset_on_node, 1200, preset_on_board, 1200, preset_on_wire, 1200,
             gen_preset, 1200, gen_on_node, 1200, layer_preset, 500, capture("9_presets"), damaged, 800, unreadable, 500, small, 1500, draws, capture("10_window", True), summary])
