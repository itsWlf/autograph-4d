"""End-to-end check of the Tool Settings panel, run inside Autograph with --exe_script.

Builds a composition with three layers, opens the panel from the Panels menu, and checks:
the viewer's tool items are found; every button of the Align tab does what the same button of
Autograph's Layout tool does (both are run on the same layers and the boxes compared); the
other frames and edges; a native switch and the native anchor menu driven from the panel; the
tab following the viewer's tool. Screenshots and report.json go to probes/out/toolpanel.
"""
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QObject, QPointF, Qt, QTimer, Q_ARG, Q_RETURN_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtQuick import QQuickItem  # noqa: F401

PANEL_LABEL = "Tool Settings"
ROOT_NAME = "toolPanelRoot"
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "toolpanel")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
INV = Autograph.KeyFrame.InvalidTime

report = {"steps": [], "errors": [], "checks": {}}
K = []
S = {}


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def step(t):
    report["steps"].append(t)
    flush()


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": detail}
    if not ok:
        report["errors"].append("CHECK FAILED %s: %s" % (name, detail))
    flush()


def all_items():
    out = []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        if root is None:
            continue
        stack = [root]
        while stack:
            it = stack.pop()
            K.append(it)
            out.append(it)
            try:
                stack.extend(it.childItems())
            except Exception:
                pass
    return out


def clickable(it):
    while it is not None:
        if it.metaObject().indexOfMethod("click()") >= 0:
            return it
        it = it.parentItem()
    return None


def find(object_name=None, text=None, menu_bar=None):
    for it in all_items():
        if object_name is not None and it.objectName() == object_name:
            return it
        if text is not None:
            try:
                if it.property("text") != text or not it.isVisible():
                    continue
                c = clickable(it)
                is_bar = c is not None and c.metaObject().className().startswith("MenuBarButton")
                if menu_bar is None or menu_bar == is_bar:
                    return it
            except Exception:
                pass
    return None


def panel():
    for p in Autograph.app.getActiveProject().getPanels():
        if p.displayName == PANEL_LABEL:
            return p
    return None


def capture(name):
    cap = Autograph.app.getActiveProject().screenCapturePanel(panel())
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name))
        step("captured " + name)
    else:
        report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))


def backend():
    root = find(object_name=ROOT_NAME)
    return root.property("backend") if root is not None else None


def call(name, *args):
    return getattr(backend(), name)(*args)


def mouse(win, kind, pos, button, buttons):
    ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, Qt.NoModifier)
    QCoreApplication.sendEvent(win, ev)


def drag(src, src_pt, dst, dst_pt):
    win = src.window()
    p0, p1 = src.mapToScene(src_pt), dst.mapToScene(dst_pt)
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.2, 0.5, 0.8, 1.0, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)



START = {"A": ([300.0, 150.0], 1.0), "B": ([-200.0, -100.0], 1.0), "C": ([50.0, 400.0], 0.5)}
# our op -> the Layout tool's button (objectName "LayoutToolUI_<name>")
OPS = [("alignLeft", "alignLeft"), ("alignHCenter", "alignHCenter"), ("alignRight", "alignRight"), ("alignTop", "alignTop"),
       ("alignVCenter", "alignVCenter"), ("alignBottom", "alignBottom"),
       ("distHSpacing", "distributeHSpacing"), ("distHCenter", "distributeHCenter"), ("distHLeft", "distributeHLeft"), ("distHRight", "distributeHRight"),
       ("distVSpacing", "distributeVSpacing"), ("distVCenter", "distributeVCenter"), ("distVBottom", "distributeVLeft"), ("distVTop", "distributeVRight"),
       ("stackLeft", "stackLeft"), ("stackHCenter", "stackHCenter"), ("stackRight", "stackRight"),
       ("stackBottom", "stackBottom"), ("stackVCenter", "stackVCenter"), ("stackTop", "stackVTop"), ("mirrorH", "mirrorH"), ("mirrorV", "mirrorV")]


def state():
    return dict(backend().debugState())


def qml(name, *args):
    root = find(object_name=ROOT_NAME)
    return QMetaObject.invokeMethod(root, name, *[Q_ARG("QVariant", a) for a in args])


def boxes():
    T = Autograph.Layer2D.BBoxType.SourceWithEffects
    return {n: [round(x, 1) for x in L.getBoundingBox(T, 0.0)] for n, L in S["L"].items()}


def reset():
    for n, (pos, sc) in START.items():
        tr = S["tr"][n]
        tr.position.setValues(pos, INV, True)
        tr.scale.setValues([sc, sc], INV, True)
        tr.anchorPoint.setValues([0.0, 0.0], INV, True)


def click_item(name):
    it = find(object_name=name)
    if it is None:
        return False
    pt = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
    mouse(it.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(it.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    return True


# ---------------------------------------------------------------- steps

def s_scene():
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    made, trs = {}, {}
    for name in START:
        layer = Autograph.Layer2D()
        comp.addLayer(layer, True)
        layer.setDisplayName(name)
        gen = Autograph.Effect("Autograph.CircleGenerator")
        layer.param("source").setGeneratorEffect(gen, 0, True)
        tr = layer.param("transform")
        K.extend([layer, gen, tr])
        made[name] = layer
        trs[name] = tr
    text = Autograph.Layer2D()
    comp.addLayer(text, True)
    text.setDisplayName("Words")
    tg = Autograph.TextGenerator()
    text.param("source").setGeneratorEffect(tg, 0, True)
    K.extend([proj, comp, tl, text, tg])
    S.update(proj=proj, comp=comp, tl=tl, L=made, tr=trs, text=text)
    reset()
    tl.setSelectedRows([tl.getRow(made[n]) for n in ("A", "B", "C")])
    step("scene built")


# The panels of this plugin sit in a sub-menu of the Panels menu ("Autograph 4D"), so the
# entry is not found by clicking through the menu: it is looked up in the menu's own entries,
# sub-menus included, and toggled, which is what a click on it does.
_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function toggle(label, really) {
        out = "not found"
        function walk(m, inside) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.checkable) {
                    if (really)
                        e.toggle()
                    out = (really ? "toggled in: " : "found in: ") + inside
                    return true
                }
                if (e.entries && e.entries.length && walk(e, "" + e.text))
                    return true
            }
            return false
        }
        try { walk(button.model, "") } catch (e) { out = "ERR " + e }
    }
}
"""


def menu_entry(label, toggle):
    """Find a panel's entry in the Panels menu; toggle it when asked. Returns "found in: <sub-menu>"."""
    from PySide6.QtCore import QByteArray, QUrl, Q_ARG
    from PySide6.QtQml import QQmlComponent
    btn = find(text="Panels", menu_bar=True)
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(_MENU_HELPER), QUrl("test_menu_helper.qml"))
    helper = comp.create()
    K.extend([comp, helper])
    helper.setProperty("button", clickable(btn))
    QMetaObject.invokeMethod(helper, "toggle", Q_ARG("QVariant", label), Q_ARG("QVariant", bool(toggle)))
    return str(helper.property("out"))


def s_open():
    p = panel()
    if p is not None:
        tab = find(text=PANEL_LABEL, menu_bar=False)
        step("panel already in the workspace: clicking its tab %s" % tab)
        if tab is not None:
            pt = tab.mapToScene(QPointF(tab.width() / 2, tab.height() / 2))
            mouse(tab.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
            mouse(tab.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        return
    step("Panels menu: %s" % menu_entry(PANEL_LABEL, True))


def s_entry():
    if not S.get("menu"):
        return
    entry = find(text=PANEL_LABEL, menu_bar=False)
    if entry is None:
        raise RuntimeError("Panels > Tool Settings not found")
    QMetaObject.invokeMethod(clickable(entry), "click")


def s_escape():
    if not S.get("menu"):
        return
    for win in QGuiApplication.topLevelWindows():
        if win.isVisible():
            for t in (QEvent.KeyPress, QEvent.KeyRelease):
                QCoreApplication.sendEvent(win, QKeyEvent(t, Qt.Key_Escape, Qt.NoModifier))


def s_ready():
    p = panel()
    if p is None:
        raise RuntimeError("panel not found in project.getPanels()")
    check("panel_type", type(p).__name__ == "ToolPanel", type(p).__name__)
    root = find(object_name=ROOT_NAME)
    check("qml_root_loaded", root is not None, "root %s" % ("found" if root else "missing: error panel?"))
    b = backend()
    b.setProperty("locked", False)
    b.setProperty("follow", True)
    b.setProperty("frame", "composition")
    b.setProperty("edge", "centered")
    b.setProperty("tab", "align")
    call("rescan")
    st = state()
    report["state_start"] = st
    check("viewer_tools_found", st["buttons"] >= 6 and st["tool"] == "select" and "Transform2DToolUI_snapToPixels" in st["controls"], str(st))
    check("selection_counted", st["count"] == 3, str(st["count"]))
    S["i"] = 0
    S["diff"] = {}


def s_cap_align():
    capture("01_align.png")
    # the Layout tool, so that its buttons exist: ours are compared with them
    qml("activate", "layout")
    call("refreshNow")
    check("layout_tool_active", state()["tool"] == "layout" and "LayoutToolUI_alignLeft" in state()["controls"], str(state()["tool"]))
    backend().setProperty("locked", True)       # keep the Align tab whatever the tool


def native_press():
    i = S["i"]
    if i >= len(OPS):
        return
    reset()
    ctl = backend()._controls.get("LayoutToolUI_" + OPS[i][1])
    S["native_ok"] = ctl is not None
    if ctl is not None:
        QMetaObject.invokeMethod(ctl, "click")


def ours_compare():
    i = S["i"]
    if i >= len(OPS):
        return
    S["i"] = i + 1
    native = boxes()
    reset()
    start = boxes()
    call("align", OPS[i][0])
    ours = boxes()
    worst = max(abs(a - b) for n in native for a, b in zip(native[n], ours[n]))
    S["diff"][OPS[i][0]] = {"worst": worst, "native": native, "ours": ours, "moved": ours != start, "had_native": S.get("native_ok")}


def s_align_verdict():
    bad = {k: v for k, v in S["diff"].items() if v["worst"] > 0.6 or not v["had_native"]}
    report["align"] = S["diff"]
    check("align_matches_layout_tool", len(S["diff"]) == len(OPS) and not bad,
          "%d ops compared; differing: %s" % (len(S["diff"]), {k: (v["worst"], v["native"], v["ours"]) for k, v in bad.items()}))
    check("align_moves_layers", all(v["moved"] for v in S["diff"].values()), str([k for k, v in S["diff"].items() if not v["moved"]]))
    # the other frames and edges (ours only: the tool's dropdowns cannot be driven)
    b = backend()
    reset()
    b.setProperty("frame", "selection")
    b.setProperty("edge", "interior")
    call("align", "alignLeft")
    bx = boxes()
    check("frame_selection_interior", all(abs(bx[n][0] + 300.0) < 0.6 for n in bx), str(bx))
    reset()
    b.setProperty("frame", "composition")
    b.setProperty("edge", "exterior")
    call("align", "alignLeft")
    bx = boxes()
    check("edge_exterior", all(abs(bx[n][2] + 960.0) < 0.6 for n in bx), str(bx))
    reset()
    b.setProperty("edge", "interior")
    call("align", "alignTop")
    bx = boxes()
    check("edge_interior_top", all(abs(bx[n][3] - 540.0) < 0.6 for n in bx), str(bx))
    reset()
    b.setProperty("frame", "activeLayer")
    b.setProperty("edge", "centered")
    before = boxes()
    sel = [r.model[0].getDisplayName() for r in S["tl"].getSelectedRows()]
    call("align", "alignHCenter")
    bx = boxes()
    active = sel[-1]
    cx = (before[active][0] + before[active][2]) / 2.0
    check("frame_active_layer", bx[active] == before[active] and all(abs((bx[n][0] + bx[n][2]) / 2.0 - cx) < 0.6 for n in bx),
          "active %s before %s after %s" % (active, before, bx))
    # a parented layer is moved in the composition, not in its parent's space
    reset()
    b.setProperty("frame", "composition")
    ml = S["tr"]["C"].getModifiersList(0)
    mod = Autograph.Effect("Autograph.ParentTransform2DModifier")
    K.append(mod)
    ml.addModifier(mod, True)
    ml.getModifierAtIndex(0).param("parent").setDriverParam(S["tr"]["A"], -1, -1, True)
    S["tr"]["A"].rotation.setValue(90.0, INV, 0, True)
    S["tr"]["A"].scale.setValues([2.0, 2.0], INV, True)


def s_parented():
    call("align", "alignHCenter")
    bx = boxes()
    check("align_parented", all(abs((bx[n][0] + bx[n][2]) / 2.0) < 0.6 for n in bx), str(bx))
    ml = S["tr"]["C"].getModifiersList(0)
    ml.getModifierAtIndex(0).param("parent").setDriverParam(None, -1, -1, True)
    ml.removeModifier(0, True)
    S["tr"]["A"].rotation.setValue(0.0, INV, 0, True)
    reset()
    b = backend()
    b.setProperty("locked", False)
    # choosing a tab switches the viewer's tool (linked)
    qml("setTab", "selected")
    call("refreshNow")
    check("tab_switches_tool", state()["tab"] == "selected" and state()["tool"] == "select", str(state()))


def s_selected():
    capture("02_selected.png")
    ctl = backend()._controls.get("Transform2DToolUI_snapToPixels")
    was = bool(ctl.property("checked"))
    qml("press", "select", "Transform2DToolUI_snapToPixels")
    now = bool(ctl.property("checked"))
    check("native_switch", now != was, "%s -> %s" % (was, now))
    qml("press", "select", "Transform2DToolUI_snapToPixels")
    qml("setTab", "anchor")


def s_anchor():
    capture("03_anchor.png")
    root = find(object_name=ROOT_NAME)
    report["anchor_entries_before"] = QMetaObject.invokeMethod(root, "debugAnchor", Q_RETURN_ARG("QVariant"))
    before = boxes()
    a0 = {n: [round(x, 1) for x in S["tr"][n].anchorPoint.getValues(INV)] for n in S["tr"]}
    S["anchor_click"] = (click_item("anchorMode_anchorIndividualBbox"), click_item("anchor_BottomLeft"))
    S["anchor_before"] = (before, a0)


def s_anchor_check():
    before, a0 = S["anchor_before"]
    report["anchor_entries_after"] = QMetaObject.invokeMethod(find(object_name=ROOT_NAME), "debugAnchor", Q_RETURN_ARG("QVariant"))
    a1 = {n: [round(x, 1) for x in S["tr"][n].anchorPoint.getValues(INV)] for n in S["tr"]}
    after = boxes()
    check("anchor_menu_from_panel", S["anchor_click"] == (True, True) and a1 != a0 and after == before
          and a1["A"] == [-100.0, -100.0], "clicks %s anchors %s -> %s boxes %s -> %s" % (S["anchor_click"], a0, a1, before, after))
    reset()
    qml("setTab", "color")
    call("refreshNow")
    check("color_tab_pen_tool", state()["tool"] == "pen" and "ShapeToolUI_fillColor" in state()["controls"], str(state()["tool"]))


def s_color():
    capture("04_color.png")
    # the tab follows the tool chosen in the viewer
    qml("activate", "text")
    call("refreshNow")


def s_follow():
    check("tab_follows_tool", state()["tab"] == "text" and state()["tool"] == "text", str(state()))
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["text"])])
    call("refreshNow")
    call("rescan")


def s_text():
    call("rescan")
    st = state()
    check("text_layer_seen", st["textLayer"] != "" and st["count"] == 1, str(st))
    S["text_state"] = None
    for it in all_items():
        if it.objectName() == "textNative":
            item = it.property("item")
            S["text_state"] = (it.property("active"), item.property("ok") if item is not None else None,
                               item.property("problem") if item is not None else None)
    report["text_native"] = S["text_state"]
    check("text_native_tree", S["text_state"] is not None and S["text_state"][1] is True, str(S["text_state"]))


def s_cap_text():
    capture("05_text.png")
    b = backend()
    b.setProperty("locked", True)
    qml("activate", "select")
    call("refreshNow")


def s_locked():
    check("locked_tab_stays", state()["tab"] == "text" and state()["tool"] == "select", str(state()))
    b = backend()
    b.setProperty("locked", False)
    b.setProperty("tab", "align")
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["L"][n]) for n in ("A", "B", "C")])


def s_finish():
    report["finished"] = True
    flush()
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(5000, s_scene), (500, s_open), (800, s_entry), (300, s_escape), (2500, s_ready), (900, s_cap_align)]
for _ in OPS:
    STEPS += [(150, native_press), (300, ours_compare)]
STEPS += [(300, s_align_verdict), (500, s_parented), (900, s_selected), (900, s_anchor), (500, s_anchor_check), (900, s_color),
          (900, s_follow), (1900, s_text), (700, s_cap_text), (900, s_locked), (400, s_finish)]


def run(i=0):
    if i >= len(STEPS):
        return
    delay, fn = STEPS[i]

    def go():
        try:
            fn()
        except Exception:
            report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
            flush()
        run(i + 1)
    QTimer.singleShot(delay, go)


run()
