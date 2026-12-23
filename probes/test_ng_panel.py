"""Drives the Node Graph panel like a user: the new-layer menu's entry, the picker, dragging
wires and nodes with mouse events, adding and deleting nodes. Run it with
tools\\test-ng-panel.ps1 (installs the plugin and prints the verdict). The result is
probes\\out\\test_ng_panel.txt: a line per check ("ok" / "FAIL"), then "ALL OK" or "FAILED: ...",
then "DONE".
"""
import json, os, sys, time
HERE = os.path.dirname(os.environ["AG_PROBE_OUT"])
sys.path.insert(0, HERE)
from ng_common import *
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QPoint, QPointF, Qt, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401
w = Log("test_ng_panel.txt")
OUTD = os.path.join(OUT, "ng_panel"); shutil.rmtree(OUTD, ignore_errors=True); os.makedirs(OUTD)
proj = Autograph.app.getActiveProject(); K.append(proj)
S, fails = {}, []

_HELPER = b"""
import QtQuick
QtObject {
    property string out: ""
    function panels(button, label) {
        out = "not found"
        function look(m) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.toggle) { if (!e.checked) e.toggle(); out = "toggled"; return true }
                if (e.entries && look(e)) return true
            }
            return false
        }
        look(button.model)
    }
    function layerMenu(button) {
        var t = []
        for (var i = 0; i < button.model.entries.length; ++i) t.push("" + button.model.entries[i].text)
        out = t.join(" | ")
        for (var k = 0; k < button.model.entries.length; ++k)
            if (button.model.entries[k].text === "Node Graph...") { button.model.entries[k].trigger(); return }
        out = "MISSING in " + out
    }
}
"""


def check(name, ok, info=""):
    if not ok:
        fails.append(name)
    w("%s %s %s" % ("ok  " if ok else "FAIL", name, str(info)[:600]))


def items():
    out = []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        stack = [root] if root is not None else []
        while stack:
            it = stack.pop(); K.append(it); out.append(it)
            stack.extend(it.childItems())
    return out


def find(name):
    return next((i for i in items() if i.objectName() == name), None)


def backend():
    """The plug-in's Backend, through its module (QML properties give no Python object back)."""
    return __import__("ng_plugin").backend()


def graph():
    backend().refresh()
    return json.loads(backend().property("graph"))


def wires():
    g = graph()
    t = {n["id"]: n["title"] for n in g["nodes"]}
    return sorted("%s>%s.%s" % (t[x["from"]], t[x["to"]], x["key"]) for x in g["wires"])


def titles():
    return sorted(n["title"] for n in graph()["nodes"])


def centre(it):
    return it.mapToScene(QPointF(it.width() / 2, it.height() / 2))


def mouse(win, kind, p, button=Qt.LeftButton, buttons=Qt.LeftButton, mods=Qt.NoModifier):
    QCoreApplication.sendEvent(win, QMouseEvent(kind, p, QPointF(win.mapToGlobal(p.toPoint())), button, buttons, mods))


def drag(a, b, n=8, mods=Qt.NoModifier, before_release=None):
    win = find("nodeGraphRoot").window()
    mouse(win, QEvent.MouseButtonPress, a, mods=mods)
    for i in range(1, n + 1):
        mouse(win, QEvent.MouseMove, a + (b - a) * (i / n), Qt.NoButton, mods=mods)
    if before_release: before_release()
    mouse(win, QEvent.MouseButtonRelease, b, Qt.LeftButton, Qt.NoButton, mods)


def click(p):
    win = find("nodeGraphRoot").window()
    mouse(win, QEvent.MouseButtonPress, p); mouse(win, QEvent.MouseButtonRelease, p, Qt.LeftButton, Qt.NoButton)


def double_click(p):
    """As Windows sends it: press, release, press, double click, release, with times."""
    win = find("nodeGraphRoot").window()
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton), (QEvent.MouseButtonPress, Qt.LeftButton),
                          (QEvent.MouseButtonDblClick, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        S["time"] = S.get("time", 100000) + 40
        e = QMouseEvent(kind, p, p, QPointF(win.mapToGlobal(p.toPoint())), Qt.LeftButton, buttons, Qt.NoModifier); e.setTimestamp(S["time"]); QCoreApplication.sendEvent(win, e)


def capture(name, window=False):
    def f():
        panel = next((p for p in proj.getPanels() if p.displayName == "Node Graph"), None)
        K.append(panel)
        c = proj.screenCaptureMainWindow() if window or panel is None else proj.screenCapturePanel(panel)
        K.append(c); c.waitUntilCaptured(10.0)
        if c.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
            c.writeToFile(os.path.join(OUTD, name + ".png"))
        else:
            w("capture %s failed: %s" % (name, c.getErrorString()))
    f.__name__ = "capture " + name
    return f


def build():
    c = proj.createComposition(None, True); K.append(c); S["src"] = c
    c.setFormat(1280, 720, 1.0); c.param("duration").setValue(4.0, INV, 0, True); c.getProjectItem().setDisplayName("Shot 010")
    layer(c, "Background", eff("Autograph.GradientGenerator"))
    g = eff("Autograph.CircleGenerator"); d = layer(c, "Sun", g); setv(g, "color", [1.0, 0.45, 0.1, 1.0]); setv(g, "radius", 190.0)
    d.param("transform").param("position").setValue(-220.0, INV, 0, True)
    for cid, kw in (("Autograph.BlurModifier", {"size": [30.0, 30.0]}), ("Autograph.HueShiftModifier", {})):
        m = eff(cid); d.param("source").getModifiersList(0).addModifier(m, True)
        for k, v in kw.items(): setv(m, k, v)
    g = eff("Autograph.PolygonGenerator"); q = layer(c, "Logo", g); setv(g, "color", [0.2, 0.9, 0.5, 1.0])
    setv(q, "blendMode", "Screen"); setv(q, "opacity", 0.8)
    q.param("transform").param("position").setValue(250.0, INV, 0, True)
    t = proj.createComposition(None, True); K.append(t); S["main"] = t
    t.setFormat(1280, 720, 1.0); t.param("duration").setValue(4.0, INV, 0, True); t.getProjectItem().setDisplayName("Main")
    show(t)


def keep_front():
    """Autograph opens its own Text panel now and then (seen when nodes were grouped), as a tab of
    the container that the Node Graph is in with the factory layout, and in front of it. A hidden
    panel takes no mouse events and cannot be captured, so it is brought back before every step,
    unless a test wants it behind (S["behind"])."""
    r = find("nodeGraphRoot")
    if r is not None and not r.isVisible() and not S.get("behind"):
        w("   the panel was behind another tab:", __import__("ng_plugin").show_panel()); settle(150)
BEFORE.append(keep_front)


def helper():
    if "helper" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine()); comp.setData(QByteArray(_HELPER), QUrl("ng_test_helper.qml"))
        S["helper"] = comp.create(); K.extend([comp, S["helper"]])
    return S["helper"]


def open_panel():
    if find("nodeGraphRoot") is None:
        for it in items():
            if it.metaObject().className().startswith("MenuBarButton") and it.property("text") == "Panels":
                QMetaObject.invokeMethod(helper(), "panels", Q_ARG("QVariant", it), Q_ARG("QVariant", "Node Graph"))
                w("panels menu:", helper().property("out"))
    for _ in range(10):
        QCoreApplication.processEvents()


def to_front():
    """Click the panel's tab, in case another tab hides it."""
    root = find("nodeGraphRoot")
    check("panel made", root is not None)
    if root.isVisible():
        return
    def icon(it):
        for n in ("source", "iconSource", "iconUrl"):
            v = safe(lambda: it.property(n))
            v = v.toString() if hasattr(v, "toString") else v
            if isinstance(v, str) and "autograph_4d/icon_node_graph.svg" in v.replace("\\", "/"):
                return True
        return False
    for it in items():      # the tab, or the icon in the strip of collapsed panels
        if it.isVisible() and it.width() > 0 and icon(it):
            p = centre(it); w("   icon at", p, it.metaObject().className())
            mouse(it.window(), QEvent.MouseButtonPress, p); mouse(it.window(), QEvent.MouseButtonRelease, p, Qt.LeftButton, Qt.NoButton)
            return
    w("   no tab or icon found")


def enlarge():
    panel = next(p for p in proj.getPanels() if p.displayName == "Node Graph"); K.append(panel)
    check("panel visible", find("nodeGraphRoot").isVisible())
    panel.maximized = True


def layer_menu():
    b = find("newLayerButton")
    QMetaObject.invokeMethod(helper(), "layerMenu", Q_ARG("QVariant", b))
    check("entry in the new-layer menu", not helper().property("out").startswith("MISSING"), helper().property("out"))


def picker():
    win = next((x for x in QGuiApplication.topLevelWindows() if x.objectName() == "ngPicker"), None)
    check("picker opened", win is not None and win.isVisible())
    S["picker"] = win; K.append(win)
    lst = find("ngPickerList")
    names = [e["label"] for e in json.loads(backend().compositions())]
    check("picker lists an empty graph and the compositions", names[0] == "Empty Node Graph" and "Shot 010" in names and "Main" in names, names)
    im = win.grabWindow() if hasattr(win, "grabWindow") else None
    if im is not None and not im.isNull(): im.save(os.path.join(OUTD, "picker.png"))
    s = next(i for i in items() if i.objectName() == "ngSearch" and i.window() is win)
    S["picker_list"], S["picker_search"] = lst, s; choose_in_picker("shot")


def choose_in_picker(text):
    S["picker_search"].setProperty("text", text); QMetaObject.invokeMethod(S["picker_list"], "pick")


def root(): return find("nodeGraphRoot")
def nodes(): return {n["id"]: n for n in graph()["nodes"]}
def node(title): return next(n for n in graph()["nodes"] if n["title"] == title)
def ws():
    g = graph(); t = {n["id"]: n["title"] for n in g["nodes"]}
    return sorted("%s>%s.%s" % (t[x["from"]], t[x["to"]], x["key"].split(":")[0]) for x in g["wires"])


def body(title): n = find("ngNode_" + title); return n.mapToScene(QPointF(n.width() * 0.75, 14))
def mods(title): return [m["label"] for m in node(title)["mods"]]
def top(title, f=0.5): n = find("ngTop_" + title); return n.mapToScene(QPointF(n.width() * f, n.height() / 2))
def settle(ms=60):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms: QCoreApplication.processEvents()


def hover(title):
    p = body(title); win = root().window()
    for d in (QPointF(-3, 0), QPointF(0, 0)): mouse(win, QEvent.MouseMove, p + d, Qt.NoButton, Qt.NoButton)
    settle()


def tool(name):
    click(centre(find(name))); settle()


def made():
    S["picker"].close(); backend().refresh()
    check("layer added", S["main"].getNumLayers() == 1, [l.getDisplayName() for l in S["main"].getLayers()])
    check("a node for each layer, modifiers on it", titles() == ["Background", "Graph Out", "Logo", "Merge", "Sun"] and mods("Sun") == ["Blur", "Hue Shift"], titles())
    S["w0"] = ws(); w("   wires", S["w0"]); t = time.perf_counter(); backend().refresh(); w("   one poll takes %.1f ms" % ((time.perf_counter() - t) * 1000))


def buttons():
    hover("Sun"); check("buttons appear", find("ngTools").isVisible() and root().property("hovered") == node("Sun")["id"], root().property("hovered"))
    a = find("ngEye"); S["size"] = a.mapToScene(QPointF(a.width(), 0)).x() - a.mapToScene(QPointF(0, 0)).x()
    check("plug on a layer", find("ngPlug").isVisible()); capture("2_buttons")()
    z = root().property("zoom"); root().setProperty("zoom", 0.4); QMetaObject.invokeMethod(root(), "frameAll"); root().setProperty("zoom", z * 0.5); settle(); hover("Sun")
    a = find("ngEye"); check("they keep their size", abs(a.mapToScene(QPointF(a.width(), 0)).x() - a.mapToScene(QPointF(0, 0)).x() - S["size"]) < 0.1); capture("3_zoomed_out")()
    tool("ngEye"); check("eye", node("Sun")["off"]); hover("Sun"); tool("ngEye"); check("eye again", not node("Sun")["off"])
    QMetaObject.invokeMethod(root(), "frameAll"); settle()


def solo():
    hover("Logo"); tool("ngSolo"); check("solo", node("Logo")["solo"]); hover("Logo"); tool("ngSolo"); check("solo off", not node("Logo")["solo"])


def several():
    click(body("Sun")); win = root().window(); p = body("Logo")
    mouse(win, QEvent.MouseButtonPress, p, mods=Qt.ShiftModifier); mouse(win, QEvent.MouseButtonRelease, p, Qt.LeftButton, Qt.NoButton, Qt.ShiftModifier)
    hover("Logo"); tool("ngFlask"); check("flask opens all selected nodes", node("Sun")["open"] and node("Logo")["open"] and not node("Background")["open"]); settle(); capture("4_open")()


def add_to_both(): click(centre(find("ngAddTo_Logo")))
def pick(text):
    def f():
        s2 = next(i for i in items_under(find("ngAddList")) if i.objectName() == "ngSearch"); s2.setProperty("text", text); QMetaObject.invokeMethod(find("ngAddList"), "pick")
    f.__name__ = "pick " + text; return f


def items_under(r):
    out, stack = [], [r]
    while stack:
        it = stack.pop(); K.append(it); out.append(it); stack.extend(it.childItems())
    return out


def added_to_both(): check("the flask on the node adds to all selected", mods("Sun") == ["Blur", "Hue Shift", "Invert"] and mods("Logo") == ["Invert"], (mods("Sun"), mods("Logo")))


def fx():
    hover("Sun"); tool("ngFx"); check("FX off on both", not node("Sun")["fx"] and not node("Logo")["fx"]); hover("Sun"); tool("ngFx"); check("FX on", node("Sun")["fx"] and node("Logo")["fx"])


def tag(title, label): return centre(find("ngTag_%s_%s" % (title, label)))
def pick_tag(): click(tag("Sun", "Hue Shift"))
def picked():
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl); rows = [r.model[0].getDisplayName() for r in tl.getSelectedRows()]
    check("a tag selects its modifier", rows == ["Hue Shift"] and picked_tags() == ["Hue Shift"], rows); capture("5_picked", True)()


def tags():
    a = tag("Sun", "Invert"); b = tag("Sun", "Blur"); drag(a, b - QPointF(8, 0)); check("order of tags", mods("Sun") == ["Invert", "Blur", "Hue Shift"], mods("Sun"))
    drag(tag("Sun", "Invert"), tag("Logo", "Invert") + QPointF(30, 0)); check("a tag to another node", mods("Sun") == ["Blur", "Hue Shift"] and mods("Logo") == ["Invert", "Invert"], (mods("Sun"), mods("Logo")))
    p = find("ngView").mapToScene(QPointF(90, 300)); drag(tag("Sun", "Hue Shift"), p, before_release=capture("6_tag_drag")); n = node("Hue Shift")
    check("a tag onto the board becomes a node", n["kind"] == "fx" and mods("Sun") == ["Blur"]); settle(); q = body("Hue Shift"); check("where it was dropped", abs(q.y() - p.y()) < 40 and abs(q.x() - p.x()) < 120, (q, p))


def share():
    drag(centre(find("ngRight_Hue Shift")), centre(find("ngLeft_Sun"))); drag(centre(find("ngRight_Hue Shift")), centre(find("ngLeft_Logo")))
    check("a modifier plugged into two nodes", {"Hue Shift>Sun.mod", "Hue Shift>Logo.mod"} <= set(ws()) and mods("Sun") == ["Blur", "Hue Shift"], ws()); settle(); capture("7_shared")()
    p = centre(find("ngLeft_Logo")); drag(p, p + QPointF(60, -120)); check("and taken off", "Hue Shift>Logo.mod" not in ws() and mods("Logo") == ["Invert", "Invert"], ws())
    p = centre(find("ngLeft_Sun")); drag(p, p + QPointF(60, -120)); check("both", mods("Sun") == ["Blur"], ws())


def back_in():
    n = find("ngNode_Sun"); drag(body("Hue Shift"), n.mapToScene(QPointF(60, 55))); check("a modifier node onto a node's modifiers", mods("Sun") == ["Blur", "Hue Shift"] and "Hue Shift" not in titles(), (mods("Sun"), titles()))


def masks():
    drag(centre(find("ngRight_Logo")), centre(find("ngLeft_Sun"))); check("a picture on the left side is a mask", "Logo>Sun.mask" in ws(), ws()); proj.undo(); backend().refresh()
    drag(centre(find("ngBottom_Logo")), top("Graph Out", 0.95)); check("a second picture in a node", "Logo>Graph Out.1" in ws(), ws()); settle()
    drag(top("Graph Out", 0.8), top("Graph Out", 0.02)); check("the pictures change places", "Logo>Graph Out.0" in ws() and "Merge>Graph Out.1" in ws(), ws())
    settle(); p = top("Graph Out", 0.2); drag(p, p + QPointF(-150, 60)); check("and taken off", ws() == S["w0"], ws())


def alt_drag():
    b = backend(); b.addNode("fx:Autograph.InvertEffect", 800, 100, "[]"); settle(); a, c = centre(find("ngBottom_Merge")), top("Graph Out"); n = find("ngNode_Invert")
    to = (a + c) / 2 - n.mapToScene(QPointF(n.width() / 2, n.height() / 2)); drag(body("Invert"), body("Invert") + to, mods=Qt.AltModifier, before_release=capture("8_into_wire"))
    check("Alt + drag into a wire", {"Merge>Invert.0", "Invert>Graph Out.0"} <= set(ws()), ws()); settle()


def press_click(p, mods_): win = root().window(); mouse(win, QEvent.MouseButtonPress, p, mods=mods_); mouse(win, QEvent.MouseButtonRelease, p, Qt.LeftButton, Qt.NoButton, mods_); settle()
def picked_titles(): t = {n["id"]: n["title"] for n in graph()["nodes"]}; QMetaObject.invokeMethod(root(), "placeArrows"); s = safe(lambda: root().property("selected").toVariant()); return sorted(t[i] for i in s)
def arrow(side): return centre(find("ngArrow_" + side))


def arrows():
    w0 = ws(); click(body("Logo")); settle(); click(arrow("bottom")); check("a click on an arrow connects nothing", ws() == w0, ws())
    n = find("ngNode_Invert"); to = n.mapToScene(QPointF(n.width() * 0.9, -25)); seen = []
    def look(): g = find("ngArrow_goal"); seen.extend([g.isVisible(), find("ngNode_Invert").property("wireGoal")]); capture("8b_arrow")()
    drag(arrow("bottom"), to, before_release=look); check("an arrow to a place near a node; the node lights up", seen == [True, True] and "Logo>Invert.1" in ws(), (seen, ws())); settle(); check("its arrow is gone", not find("ngArrow_goal").isVisible()); proj.undo(); backend().refresh(); settle()
    n = find("ngNode_Logo"); click(body("Sun")); settle(); drag(arrow("left"), n.mapToScene(QPointF(n.width() + 25, n.height() / 2))); check("the left arrow takes from another node", "Logo>Sun.mask" in ws(), ws()); proj.undo(); backend().refresh(); check("as before", ws() == w0, ws()); settle()


def ordered():
    w0 = ws(); click(body("Logo")); press_click(body("Background"), Qt.ControlModifier); press_click(body("Sun"), Qt.ShiftModifier); check("Ctrl and Shift add", picked_titles() == ["Background", "Logo", "Sun"], picked_titles())
    press_click(body("Background"), Qt.ControlModifier); check("Ctrl takes out", picked_titles() == ["Logo", "Sun"], picked_titles()); press_click(body("Background"), Qt.ShiftModifier); capture("8c_several")()
    i = {n["title"]: n["id"] for n in graph()["nodes"]}; backend().addNode("util:merge", 1300, 300, "[]"); settle(); new = next(n for n in graph()["nodes"] if n["kind"] == "merge" and n["id"] != i["Merge"]); backend().renameNode(new["id"], "All"); settle(); QMetaObject.invokeMethod(root(), "frameAll"); settle()
    for k, t in enumerate(("Logo", "Background", "Sun")): press_click(body(t), Qt.ControlModifier if k else Qt.NoModifier)
    drag(centre(find("ngBottom_Background")), top("All"), before_release=capture("8d_three_wires")); check("all selected nodes, in the order of selection", {"Logo>All.0", "Background>All.1", "Sun>All.2"} <= set(ws()), ws()); backend().removeNodes(json.dumps([new["id"]])); check("as before", ws() == w0, ws()); settle()


def duplicate():
    S["n0"] = len(graph()["nodes"]); click(body("Background")); p = body("Logo"); drag(p, p + QPointF(60, -120), mods=Qt.ControlModifier, before_release=capture("8e_duplicate"))


def duplicated():       # a step of its own: Autograph says that it is loading until it has the event loop back
    l = json.loads(backend().property("graph"))["nodes"]; l = [n for n in l if n["title"].startswith("Logo")]
    check("Ctrl + drag duplicates", len(l) == 2 and len(l[0]["mods"]) == len(l[1]["mods"]) == 2 and l[0]["y"] != l[1]["y"], [(n["title"], n["x"], n["y"], len(n["mods"])) for n in l])
    check("the copy is selected and has the arrows", nodes()[root().property("arrowsOn")]["title"] == "Logo 2"); rows = [r.model[0].getDisplayName() for r in proj.getLastFocusedTimelinePanel().getSelectedRows()]; check("and is in the Inspector", rows == ["Logo 2"], rows); capture("8e_duplicated")(); proj.undo()


def undone(): check("one undo takes the duplicate back", len(graph()["nodes"]) == S["n0"], titles()); proj.redo()
def redone(): l = [n for n in graph()["nodes"] if n["title"] == "Logo 2"]; check("one redo brings it back as it was", len(l) == 1 and (l[0]["x"], l[0]["y"]) == (500, -120), [(n["title"], n["x"], n["y"]) for n in l]); proj.undo()
def undone2(): check("and undo again", len(graph()["nodes"]) == S["n0"], titles())


def chain():
    b = backend(); S["w_chain"] = ws(); b.addNode("fx:Autograph.BlurModifier", 1250, 300, "[]"); a = node("Blur")["id"]; b.addNode("fx:Autograph.SaturationModifier", 1250, 410, json.dumps([a])); settle(); QMetaObject.invokeMethod(root(), "frameAll"); settle()
    click(body("Blur")); press_click(body("Saturation"), Qt.ControlModifier); check("two connected nodes", "Blur>Saturation.0" in ws() and picked_titles() == ["Blur", "Saturation"], ws())
    a, c = centre(find("ngBottom_Invert")), top("Graph Out"); n = find("ngNode_Blur"); by = (a + c) / 2 - n.mapToScene(QPointF(n.width() / 2, n.height() / 2))
    drag(body("Blur"), body("Blur") + by, mods=Qt.AltModifier, before_release=capture("8f_chain")); check("Alt + drag puts both into the wire", {"Invert>Blur.0", "Blur>Saturation.0", "Saturation>Graph Out.0"} <= set(ws()), ws()); settle(); capture("8g_chain_in")()


def unchain():
    backend().removeNodes(json.dumps([node("Blur")["id"], node("Saturation")["id"]])); check("as before", ws() == S["w_chain"], ws()); QMetaObject.invokeMethod(root(), "frameAll"); settle()


def hand_wires(): return len([i for i in items_under(find("ngView")) if i.objectName() == "ngHandWire" and i.isVisible()])
def move(a, b, mods_=Qt.NoModifier, n=6):
    for i in range(1, n + 1): mouse(root().window(), QEvent.MouseMove, a + (b - a) * (i / n), Qt.NoButton, mods=mods_)
def rows_now(): tl = proj.getLastFocusedTimelinePanel(); K.append(tl); return [("layer" if isinstance(r.model[0], Autograph.Layer2D) else "modifier", r.model[0].getDisplayName()) for r in tl.getSelectedRows()]


def through():
    b = backend(); S["w_thr"] = ws(); b.addNode("fx:Autograph.BlurModifier", 1250, 300, "[]"); b.addNode("fx:Autograph.SaturationModifier", 1250, 450, "[]"); b.addNode("util:merge", 1250, 600, "[]"); settle()
    new = next(n for n in graph()["nodes"] if n["kind"] == "merge" and n["title"] == "Merge" and not n["pictures"]); b.renameNode(new["id"], "All"); settle(); QMetaObject.invokeMethod(root(), "frameAll"); settle()
    win = root().window(); a = centre(find("ngBottom_Logo")); p, q, r = body("Blur"), body("Saturation"), top("All"); seen = []
    mouse(win, QEvent.MouseButtonPress, a); move(a, p - QPointF(0, 4)); seen.append(hand_wires()); move(p - QPointF(0, 4), p, Qt.ShiftModifier, 2); move(p, q - QPointF(0, 4)); move(q - QPointF(0, 4), q, Qt.ShiftModifier, 2); move(q, r); settle()
    seen += [hand_wires(), find("ngNode_Blur").property("wireGoal"), find("ngNode_Saturation").property("wireGoal"), find("ngNode_All").property("wireGoal")]; capture("8f2_through")()
    mouse(win, QEvent.MouseButtonRelease, r, Qt.LeftButton, Qt.NoButton); settle()
    check("Shift takes a wire through the nodes it is dragged over, in that order", set(ws()) - set(S["w_thr"]) == {"Logo>Blur.0", "Blur>Saturation.0", "Saturation>All.0"}, (seen, ws()))
    check("it is drawn through them while it is dragged", seen == [1, 3, True, True, True], seen); proj.undo(); backend().refresh(); settle(); check("one undo for all of it", ws() == S["w_thr"], ws())
    a = top("All"); p, q = body("Saturation"), body("Blur"); mouse(win, QEvent.MouseButtonPress, a); move(a, p - QPointF(0, 4)); move(p - QPointF(0, 4), p, Qt.ShiftModifier, 2); move(p, q); key(Qt.Key_Shift, Qt.ShiftModifier); settle()
    end = q + QPointF(260, 0); move(q, end); seen = hand_wires(); mouse(win, QEvent.MouseButtonRelease, end, Qt.LeftButton, Qt.NoButton); settle()
    check("from an input it runs up through them, and ends at the last one; Shift pressed on a node picks it too", set(ws()) - set(S["w_thr"]) == {"Saturation>All.0", "Blur>Saturation.0"} and seen == 3, (seen, ws())); proj.undo(); backend().refresh(); settle()
    a = centre(find("ngBottom_Logo")); p = body("Blur"); mouse(win, QEvent.MouseButtonPress, a); move(a, p); move(p, end); mouse(win, QEvent.MouseButtonRelease, end, Qt.LeftButton, Qt.NoButton); settle(); check("without Shift a wire over a node and on connects nothing", ws() == S["w_thr"], ws())
    click(body("Blur"))
def through2(): rows = rows_now(); check("a modifier node selects its modifier, not its layer", rows == [("modifier", "Blur")], rows); press_click(body("Logo"), Qt.ControlModifier)
def through3():
    rows = rows_now(); check("with a layer node, both are selected", sorted(rows) == [("layer", "Logo"), ("modifier", "Blur")], rows)
    backend().removeNodes(json.dumps([node(t)["id"] for t in ("Blur", "Saturation", "All")])); settle(); check("as before", ws() == S["w_thr"], ws()); QMetaObject.invokeMethod(root(), "frameAll"); settle()


def off_by_double_click():
    w0 = ws(); it = cpp(find("ngNode_Sun")); a, b = centre(find("ngBottom_Invert")), top("Graph Out"); double_click((a + b) / 2); check("a double click on a wire takes it off", "Invert>Graph Out.0" not in ws() and len(ws()) == len(w0) - 1, ws())
    check("the items of the nodes stayed", cpp(find("ngNode_Sun")) == it); proj.undo(); backend().refresh(); settle(); check("undo", ws() == w0, ws())
    v = find("ngView"); double_click(v.mapToScene(QPointF(60, 400))); check("beside a wire nothing happens", ws() == w0, ws())


def cpp(it): import shiboken6; return shiboken6.getCppPointer(it)[0]


def colors():
    click(body("Sun")); press_click(body("Logo"), Qt.ControlModifier); click(centre(find("ngIcon_Logo"))); settle(300); sq = find("ngColorSquare"); check("a click on the icon opens the picker, the selection stays", sq is not None and sq.isVisible() and picked_titles() == ["Logo", "Sun"], picked_titles())


def colors2():
    h, sq = find("ngColorHue"), find("ngColorSquare"); p = h.mapToScene(QPointF(h.width() * 0.1, h.height() / 2)); drag(p, h.mapToScene(QPointF(h.width() * 0.55, h.height() / 2))); click(sq.mapToScene(QPointF(sq.width() * 0.7, sq.height() * 0.4))); settle(); capture("8h_colors")()
    check("not in the project yet", node("Sun")["color"] == ""); v = find("ngView"); click(v.mapToScene(QPointF(v.width() - 400, 40)))


def colors3():
    c = node("Sun")["color"]; check("both nodes have the color", c.startswith("#") and c == node("Logo")["color"] and node("Merge")["color"] == "", (c, node("Logo")["color"])); sq = find("ngColorSquare"); check("the picker is closed", sq is None or not sq.isVisible()); settle(); capture("8i_colored")()
    proj.undo(); backend().refresh(); check("one undo for both", node("Sun")["color"] == "" == node("Logo")["color"], (node("Sun")["color"], node("Logo")["color"]))


def middle_click(p):
    win = root().window(); mouse(win, QEvent.MouseButtonPress, p, Qt.MiddleButton, Qt.MiddleButton); mouse(win, QEvent.MouseButtonRelease, p, Qt.MiddleButton, Qt.NoButton); settle()


def tag_switch():
    on = lambda: [m["on"] for m in node("Sun")["mods"]]; w0 = on(); middle_click(tag("Sun", "Hue Shift")); check("a middle click switches a modifier off", w0 == [True, True] and on() == [True, False], on()); middle_click(tag("Sun", "Hue Shift")); check("and on again", on() == w0, on())


def tag_row():
    for c in ("InvertEffect", "SaturationModifier", "BlurModifier", "HueShiftModifier", "InvertEffect"): backend().addModifier(json.dumps([node("Sun")["id"]]), "fx:Autograph." + c)
    settle(300); uid = node("Sun")["id"]; at = lambda: root().property("tagShift").toVariant().get(uid, 0); check("the newest modifier is in sight", at() == 7 * 28 - 2 - 138, at()); capture("8j_row_end")()
    s = find("ngTags_Sun"); p = centre(s); z = root().property("zoom"); win = root().window(); seen = []
    for dy in (120, 120, 120, -120):
        e = QWheelEvent(p, QPointF(win.mapToGlobal(p.toPoint())), QPoint(), QPoint(0, dy), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False); QCoreApplication.sendEvent(win, e); settle(200); seen.append(at())
    check("the wheel scrolls the row and not the view", seen == [28, 0, 0, 28] and root().property("zoom") == z, (seen, z)); capture("8k_row")()
    for _ in range(5): proj.undo()
    backend().refresh(); settle(); check("as before", mods("Sun") == ["Blur", "Hue Shift"], mods("Sun"))


def labels():
    """What each input is for: as a tooltip on a port, and beside the arrow while a wire is dragged."""
    i = node("Invert")["id"]; b = backend(); S["w_labels"] = ws(); b.addModifier(json.dumps([node("Logo")["id"]]), "fx:Autograph.DisplaceModifier"); settle(300); e = node("Logo")["extras"]; check("the maps of a modifier on a layer are inputs", [x["label"] for x in e] == ["Displace: Displacement Map", "Displace: Depth Map"], e)
    p = centre(find("ngExtra_Logo_Displace: Depth Map")); win = root().window()
    for d in (QPointF(-2, 0), QPointF(0, 0)): mouse(win, QEvent.MouseMove, p + d, Qt.NoButton, Qt.NoButton)


def labels2():
    tips = [(t.property("text"), t.property("visible")) for t in children_named("ngExtra_Logo_Displace: Depth Map", "ToolTip")]; check("its tooltip is open", ("Displace: Depth Map", True) in tips, tips); capture("8l_tooltip", True)()
    click(body("Background")); a = arrow("bottom"); seen = []
    def at_map(): seen.append(root().property("goalName")); capture("8m_goal")()
    drag(a, centre(find("ngExtra_Logo_Displace: Depth Map")), before_release=at_map); check("the wire says where it goes, and goes there", seen == ["Displace: Depth Map"] and "Background>Logo.x" in ws(), (seen, ws())); settle()
    for t, side, want in (("Sun", "ngLeft_", "Mask"), ("Merge", "ngTop_", "Picture 2 of 4")):
        q = centre(find(side + t)) + (QPointF(-10, 0) if side == "ngLeft_" else QPointF(-18, -14)); drag(arrow("bottom"), q, before_release=lambda: seen.append(root().property("goalName"))); check(want, seen[-1] == want, seen[-1]); proj.undo(); backend().refresh(); settle()
    proj.undo(); proj.undo(); backend().refresh(); settle(); check("as before", ws() == S["w_labels"] and len(node("Logo")["extras"]) == 0, ws())


def children_named(name, kind):
    """QObjects below an item that are no items themselves, such as tooltips."""
    from PySide6.QtCore import QObject
    out, stack = [], [find(name)]
    while stack:
        o = stack.pop(); K.append(o)
        if kind in o.metaObject().className(): out.append(o)
        stack.extend(o.children())
    return out


def undone_at_once():
    """Ctrl + Z right after a drop, before the panel has looked again."""
    p0 = node("Sun"); settle(); x0 = find("ngNode_Sun").x(); drag(body("Sun"), body("Sun") + QPointF(40, 30)); check("moved", abs(find("ngNode_Sun").x() - x0) > 5); proj.undo()


def undone_at_once2():
    settle(); n = node("Sun"); check("the panel shows it where it is again", abs(find("ngNode_Sun").x() - n["x"]) < 1, (find("ngNode_Sun").x(), n["x"]))
    click(tag("Sun", "Hue Shift")); settle(120); win = root().window(); find("ngView").forceActiveFocus(); n0 = len(titles())
    for repeat in (False, True, True): QCoreApplication.sendEvent(win, QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier, "", repeat))
    check("Delete held down takes the modifier alone", mods("Sun") == ["Blur"] and len(titles()) == n0, (mods("Sun"), titles())); proj.undo(); backend().refresh(); settle()


def picked_tags():
    n = nodes(); return [next(m["label"] for m in n[t["uid"]]["mods"] if m["name"] == t["name"]) for t in root().property("picked").toVariant()]


def alt_out():
    w0 = ws(); p = body("Invert"); seen = []
    def look(): seen.append(len([i for i in items_under(find("ngView")) if i.metaObject().className().startswith("Wire") and i.isVisible()])); capture("8n_alt_out")()
    drag(p, p + QPointF(-230, 25), mods=Qt.AltModifier, before_release=look); check("Alt + drag takes a node out of its wire, which goes on without it", ws() == sorted([x for x in w0 if "Invert" not in x] + ["Merge>Graph Out.0"]), (seen, ws())); check("that showed while it was dragged", seen == [len(w0) - 1], (seen, len(w0))); proj.undo(); backend().refresh(); settle(); check("one undo", ws() == w0, ws())
    p = body("Invert"); drag(p, p + QPointF(12, 6), mods=Qt.AltModifier); check("a little Alt + drag leaves it in its wire", ws() == w0, ws()); proj.undo(); backend().refresh(); settle()


def many_tags():
    m0 = mods("Sun"), mods("Logo"); click(tag("Sun", "Blur")); press_click(tag("Sun", "Hue Shift"), Qt.ControlModifier); check("Ctrl + click selects a second tag", picked_tags() == ["Blur", "Hue Shift"] and picked_titles() == ["Sun"], picked_tags())
    drag(tag("Sun", "Hue Shift"), tag("Logo", "Invert") - QPointF(8, 0), mods=Qt.ControlModifier, before_release=capture("8o_tags")); check("Ctrl + drag copies both onto a node", mods("Sun") == m0[0] and [x for x in mods("Logo") if x != "Invert"] == ["Blur", "Hue Shift"], mods("Logo")); check("the copies are selected", picked_tags() == ["Blur", "Hue Shift"] and picked_titles() == ["Logo"], (picked_tags(), picked_titles())); settle(); capture("8p_tags_copied")()
    key(Qt.Key_Delete); check("Delete takes both", (mods("Sun"), mods("Logo")) == m0, mods("Logo")); proj.undo(); proj.undo(); backend().refresh(); settle()
    click(tag("Sun", "Hue Shift")); press_click(tag("Sun", "Blur"), Qt.ShiftModifier); middle_click(tag("Sun", "Blur")); check("a middle click switches both", [x["on"] for x in node("Sun")["mods"]] == [False, False]); proj.undo(); backend().refresh(); settle()
    click(tag("Sun", "Hue Shift")); press_click(tag("Sun", "Blur"), Qt.ShiftModifier); p = find("ngView").mapToScene(QPointF(90, 300)); drag(tag("Sun", "Blur"), p); check("both onto the board: two nodes in their order", mods("Sun") == [] and "Blur>Hue Shift.0" in ws(), ws()); settle(); capture("8q_tags_out")()


def many_tags2():
    proj.undo(); backend().refresh(); settle(); check("one undo puts them back", mods("Sun") == ["Blur", "Hue Shift"] and "Blur" not in titles(), mods("Sun"))


def right_click(p):
    win = root().window(); mouse(win, QEvent.MouseButtonPress, p, Qt.RightButton, Qt.RightButton); mouse(win, QEvent.MouseButtonRelease, p, Qt.RightButton, Qt.NoButton); settle(300)


def menu_rows():
    l = find("ngAddList"); return [(e["label"], e["info"]) for e in l.property("entries").toVariant() if e["section"] == "Edit"] if l is not None and l.isVisible() else None


def menu():
    S["w_menu"] = ws(); click(body("Sun")); press_click(body("Logo"), Qt.ControlModifier); right_click(body("Logo")); r = menu_rows(); check("a right click on one of two selected nodes", r == [("Cut 2 Nodes", "Ctrl+X"), ("Copy 2 Nodes", "Ctrl+C"), ("Group into Node Folder", "")] and picked_titles() == ["Logo", "Sun"], r); capture("8r_menu", True)()


def grouped():
    n = node("Node Folder"); check("grouped", n["kind"] == "folder" and "Sun" not in titles() and "Logo" not in titles() and "Node Folder>Merge.1" in ws(), ws()); check("the folder is selected", picked_titles() == ["Node Folder"], picked_titles()); w("   ", find("ngNote").property("text")); capture("8s_grouped")(); click(centre(find("ngEnter_Node Folder"))); settle(300)


def grouped2():
    check("both are in it", titles() == ["Folder In", "Folder Out", "Logo", "Sun"] and ws() == ["Logo>Folder Out.1", "Sun>Folder Out.0"], (titles(), ws())); capture("8t_group_inside")(); click(centre(find("ngCrumb_0"))); settle(300)


def ungrouped(): proj.undo(); backend().refresh(); settle()
def ungrouped2():
    check("one undo takes the group apart", ws() == S["w_menu"] and mods("Sun") == ["Blur", "Hue Shift"], ws())
    right_click(tag("Sun", "Blur")); r = menu_rows(); check("a right click on a tag", [x[0] for x in r or []][:2] == ["Cut 1 Modifier", "Copy 1 Modifier"] and picked_tags() == ["Blur"], r); QMetaObject.invokeMethod(next(i for i in items_under(find("ngAddList")) if i.objectName() == "ngSearch"), "forceActiveFocus"); QCoreApplication.sendEvent(root().window(), QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)); settle(200)


def cut_key():
    click(body("Sun")); check("Ctrl + X is claimed", key(Qt.Key_X, Qt.ControlModifier)); check("cut", "Sun" not in titles() and not any("Sun" in x for x in ws()), titles()); key(Qt.Key_V, Qt.ControlModifier)
def cut_key2(): settle(200); check("pasted under its own name with its modifiers", "Sun" in titles() and mods("Sun") == ["Blur", "Hue Shift"], titles()); click(tag("Sun", "Blur")); key(Qt.Key_X, Qt.ControlModifier); check("a tag is cut", mods("Sun") == ["Hue Shift"] and "Sun" in titles(), mods("Sun")); click(body("Logo")); key(Qt.Key_V, Qt.ControlModifier); check("and pasted on the selected node", mods("Logo")[-1] == "Blur", mods("Logo")); proj.undo(); proj.undo(); proj.undo()
def cut_key3(): proj.undo()
def cut_key4(): check("all undone", ws() == S["w_menu"] and mods("Sun") == ["Blur", "Hue Shift"], ws())


def second_out():
    click(body("Merge")); b = backend(); b.addNode("util:output", 900, 500, json.dumps([node("Merge")["id"]])); settle(); outs = [n for n in graph()["nodes"] if n["kind"] == "output"]
    check("two Graph Outs, one of them on", len(outs) == 2 and [n["active"] for n in outs].count(True) == 1); new = next(n for n in outs if not n["active"]); S["old_out"] = next(n for n in outs if n["active"])["id"]
    it = next(i for i in items() if i.objectName() == "ngNode_Graph Out" and abs(i.x() - 900) < 60); ch = next(i for i in items_under(it) if i.objectName() == "ngIcon_Graph Out"); click(centre(ch)); settle()
    check("a click on its icon makes it the output", nodes()[new["id"]]["active"] and not nodes()[S["old_out"]]["active"]); capture("9_outs")(); b.chooseOut(S["old_out"]); b.removeNodes(json.dumps([new["id"]]))


def node_folder():
    b = backend(); b.addNode("util:folder", 520, 620, json.dumps([node("Logo")["id"]])); settle(); check("a folder in the wire", {"Logo>Node Folder.0", "Node Folder>Merge.2"} <= set(ws()), ws())
    QMetaObject.invokeMethod(root(), "frameAll"); settle(); hover("Node Folder"); check("its buttons", find("ngEnter_Node Folder").isVisible() and find("ngLink").isVisible()); capture("10_folder")(); tool("ngEnter_Node Folder"); settle(200)


def inside():
    check("inside the folder", titles() == ["Folder In", "Folder Out"] and [p["label"] for p in graph()["path"]] == ["Shot 010 Graph", "Node Folder"], (titles(), graph()["path"]))
    backend().addNode("fx:Autograph.InvertEffect", 0, 110, json.dumps([node("Folder In")["id"]])); settle(); capture("11_inside")(); click(centre(find("ngCrumb_0"))); settle(200)


def outside():
    check("back by the breadcrumb", "Node Folder" in titles() and len(graph()["path"]) == 1, titles()); settle(); click(body("Node Folder")); settle(300)


def key(k, mods_=Qt.NoModifier):
    win = root().window(); find("ngView").forceActiveFocus()
    o = QKeyEvent(QEvent.ShortcutOverride, k, mods_); o.setAccepted(False); QCoreApplication.sendEvent(win, o); QCoreApplication.sendEvent(win, QKeyEvent(QEvent.KeyPress, k, mods_)); return o.isAccepted()


def copy_paste():
    check("Ctrl + C is claimed", key(Qt.Key_C, Qt.ControlModifier)); key(Qt.Key_V, Qt.ControlModifier); settle(300)
    f = [n for n in graph()["nodes"] if n["kind"] == "folder"]; check("pasted as the same folder", len(f) == 2 and [n["links"] for n in f] == [2, 2], [(n["title"], n["links"]) for n in f]); S["f"] = f
    icons = [i.property("source").toString().split("/")[-1] for e in items() if e.objectName() == "ngEnter_Node Folder" for i in items_under(e) if "IconImage" in i.metaObject().className()]; check("their buttons show the link", icons == ["ng_folder_linked.svg"] * 2, icons)


def links():
    ids = [n["id"] for n in S["f"]]; c = json.loads(backend().folderChoices(ids[1])); check("release is offered", c[0]["id"] == "release", c)
    root().setProperty("hovered", ids[1]); settle(); capture("12_linked")(); click(centre(find("ngLink"))); settle(400); capture("13_link_list")(); l = find("ngAddList"); w("   list", l.isVisible(), [e["label"] for e in json.loads(json.dumps(l.property("shown").toVariant()))], [i.property("currentIndex") for i in items_under(l) if i.metaObject().indexOfProperty("currentIndex") >= 0]); QMetaObject.invokeMethod(l, "pick")


def released():
    # Autograph says it is loading for a moment after a composition was duplicated; the panel waits
    ids = [n["id"] for n in S["f"]]
    check("released", sorted(n["title"] for n in graph()["nodes"] if n["kind"] == "folder") == ["Node Folder", "Node Folder 2"], titles())
    QMetaObject.invokeMethod(root(), "rename", Q_ARG("QVariant", ids[0])); settle(200); f = find("ngName"); f.setProperty("text", "Look"); QCoreApplication.sendEvent(root().window(), QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier)); settle()
    check("renamed", "Look" in titles(), titles())


def source():
    hover("Background"); tool("ngPlug")
def sourced(): check("the plug changes the generator", node("Noise")["cls"] == "Autograph.NoiseGenerator", titles())


def keys():
    click(tag("Sun", "Blur")); settle(120); check("Delete is claimed", key(Qt.Key_Delete)); check("Delete on a tag removes the modifier", mods("Sun") == ["Hue Shift"] and "Sun" in titles(), mods("Sun"))
    click(body("Sun")); key(Qt.Key_Delete); check("Delete on a node removes the node", "Sun" not in titles(), titles()); proj.undo(); backend().refresh(); check("undo", "Sun" in titles())


def map_button():
    check("the map shows", find("ngMap").isVisible()); click(centre(find("ngMapButton"))); check("the button hides it", not find("ngMap").isVisible()); click(centre(find("ngMapButton"))); check("and shows it", find("ngMap").isVisible())


def empty(): backend().askForComposition()
def empty2():
    show(S["main"]); choose_in_picker("empty")
def empty3():
    S["picker"].close(); check("an empty node graph", titles() == ["Graph Out"] and graph()["path"][0]["label"] == "Node Graph" and S["main"].getNumLayers() == 2, (titles(), graph()["path"])); capture("14_empty")()
    for n in range(7): backend().addNode("src:Autograph.%s" % ("CircleGenerator" if n % 2 else "PolygonGenerator"), 220 * n, 0, "[]")
    backend().addNode("util:merge", 600, 200, json.dumps([x["id"] for x in graph()["nodes"] if x["kind"] == "layer"])); settle(); check("a Merge takes all selected", len(node("Merge")["pictures"]) == 7); QMetaObject.invokeMethod(root(), "frameAll"); settle(); capture("15_wide")()


def other_graph():
    """Another node graph as a node of this one: its button opens it."""
    u_ = next(i for i in proj.getAllProjectItems() if i.getDisplayName() == "Shot 010 Graph").getUniqueName(); backend().addNode("src:item:" + u_, 1800, 0, "[]"); settle(); root().setProperty("zoom", 1.0); QMetaObject.invokeMethod(root(), "frameAll"); settle(300); e = find("ngEnter_Shot 010 Graph"); check("a node graph has a button", e is not None and e.isVisible() and node("Shot 010 Graph")["kind"] == "layer"); capture("15b_other_graph")(); click(centre(e)); settle(400)
def other_graph2(): check("it opens the graph", [p["label"] for p in graph()["path"]] == ["Node Graph", "Shot 010 Graph"] and "Merge" in titles() and "Graph Out" in titles(), graph()["path"]); capture("15c_other_open")(); click(centre(find("ngCrumb_0"))); settle(300); check("and back", [p["label"] for p in graph()["path"]] == ["Node Graph"], graph()["path"])


def small():
    panel = next(p for p in proj.getPanels() if p.displayName == "Node Graph"); K.append(panel); panel.maximized = False


def errors():
    log_ = open(os.path.join(os.environ["LOCALAPPDATA"], "Maxon", "Autograph.log"), encoding="utf8", errors="replace").read().splitlines()
    bad = sorted({l.split("autograph_4d/qml/nodegraph/")[-1][:200] for l in log_ if "autograph_4d/qml/nodegraph" in l and "warning" in l and "default: \t" not in l}); check("no QML warnings", not bad, bad)


def summary():
    result(w, fails)


sequence(w, [build, 500, open_panel, 1500, to_front, 800, enlarge, 1000, capture("0_empty"), layer_menu, 800, picker, 1500, made, 800, capture("1_graph"), buttons, solo, several, add_to_both, 700, pick("invert"), 500, added_to_both, fx,
             pick_tag, 1500, picked, tags, 300, share, 300, back_in, 300, masks, 300, alt_drag, 300, arrows, 300, ordered, 300, duplicate, 400, duplicated, 800, undone, 800, redone, 800, undone2, chain, 300, unchain, 300, through, 1500, through2, 1500, through3, 300, off_by_double_click, 300, colors, 600, colors2, 600, colors3, 300, tag_switch, 300, tag_row, 300, labels, 900, labels2, 300, undone_at_once, 900, undone_at_once2, 300, alt_out, 300, many_tags, 300, many_tags2, 300, menu, 300, pick("group"), 900, grouped, 600, grouped2, 600, ungrouped, 900, ungrouped2, 300, cut_key, 700, cut_key2, 900, cut_key3, 900, cut_key4, 300, second_out, 500, node_folder, 300, inside, 300, outside, 300, copy_paste, 500, links, 1500, released, 300, source, 700, pick("noise"), 500, sourced,
             keys, map_button, empty, 900, empty2, 1200, empty3, other_graph, 700, other_graph2, small, 1500, capture("16_window", True), errors, summary])
