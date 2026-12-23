"""End-to-end check of the Outliner panel, run inside Autograph with --exe_script.

Builds a composition with four layers, opens the panel from the Panels menu, drives the backend
slots the UI calls (time, selection, switches, parenting, strips, keyframes, filters, viewer
link), does two real mouse drags with synthetic events, writes screenshots and report.json to
probes/out/outliner, then closes the project without saving and quits.
"""
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QObject, QPointF, Qt, QTimer, Q_ARG, Q_RETURN_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtQuick import QQuickItem  # noqa: F401

PANEL_LABEL = "Outliner"
# Replace mode (AG4D_TAKEOVER=1 in the environment): the panel is not opened from the Panels
# menu, Autograph's own Timeline shows it (ap_takeover.py). The test then runs on that one.
HOSTED = os.environ.get("AG4D_TAKEOVER", "") in ("1", "all")
TAB_LABEL = "Timeline" if HOSTED else PANEL_LABEL
ROOT_NAME = "outlinerRoot"
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "outliner")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
INV = Autograph.KeyFrame.InvalidTime

report = {"steps": [], "errors": [], "checks": {}}
K = []
S = {"v2027_1": Autograph.VERSION >= 20270100}


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def step(t):
    report["steps"].append(t)
    flush()


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": detail}
    try:
        report.setdefault("tree_log", []).append((name, str(tree())))
    except Exception:
        pass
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
        if p.displayName == TAB_LABEL:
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


def rows():
    return [dict(r) for r in call("debugRows")]


def layers():
    return [r for r in rows() if r["kind"] == "layer"]


def by_name(name):
    return next((r for r in layers() if r["name"] == name), None)


def uid(name):
    return by_name(name)["uid"]


def set_comp(comp):
    """The dropdown's choice is applied on the next event-loop turn; the test does it at once."""
    call("setComposition", comp.getUniqueName())
    backend()._apply_composition()


def refresh(n=2):
    for _ in range(n):
        call("refreshNow")


def wait_for(done, seconds=4.0):
    """Let Autograph work (its timers, its drawing) until done() is true or the time is over.
    For what a held mouse does by itself, like a list that scrolls at its edge: how long that
    takes depends on the computer, so a fixed pause is sometimes too short."""
    import time
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    return bool(done())


def tree():
    return [(r["name"], r["depth"]) for r in layers()]


def key_rows(text=None, layer=None):
    """Rows with keyframes on the strip side: a value row of a layer's parameter tree, or a row of
    the keyframes-only view; optionally only those whose label holds `text`, of one layer."""
    return [r for r in rows() if r["kind"] in ("key", "param") and r.get("times")
            and (text is None or text in r["label"]) and (layer is None or r["uid"] == uid(layer))]


def param_rows(layer):
    """The rows of a layer's parameter tree (its folder open)."""
    return [r for r in rows() if r["kind"] in ("param", "pgroup") and r["uid"] == uid(layer)]


def param_row(layer, label, pdepth=None):
    return next((r for r in param_rows(layer) if r["label"] == label and (pdepth is None or r["pdepth"] == pdepth)), None)


def segs(name):
    return [[round(a, 3), round(b, 3)] for a, b in by_name(name)["segs"]]


def row_item(row_id):
    for it in all_items():
        if it.objectName() != "olRow":
            continue
        row = it.property("row")
        try:
            row = row.toVariant() if hasattr(row, "toVariant") else row
            if int(dict(row).get("id", -1)) == row_id:
                return it
        except Exception:
            pass
    return None


def mouse(win, kind, pos, button, buttons):
    ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, Qt.NoModifier)
    QCoreApplication.sendEvent(win, ev)


def press_key(win, key, mods=Qt.NoModifier):
    """A key as the window gets it from the keyboard. QTest sends it through Qt's shortcut
    handling first (so a key that an application shortcut takes away never arrives); without
    QTest it goes straight to the focused item."""
    try:
        from PySide6.QtTest import QTest
        QTest.keyClick(win, key, mods)
        report["key_path"] = "QTest: shortcuts first, then the focused item"
    except Exception as e:
        report["key_path"] = "sendEvent to the window (no QTest: %s)" % e
        for t in (QEvent.KeyPress, QEvent.KeyRelease):
            QCoreApplication.sendEvent(win, QKeyEvent(t, key, mods))


def arrow_keys(expect_first, selected, names):
    """Runs the arrow keys over the list. Real key events when they arrive (the window must be
    the active one); else the backend's keyNav is called, and report["keys_real"] says so.
    Returns press(name, shift) -> None."""
    root = find(object_name=ROOT_NAME)
    win = root.window()
    win.requestActivate()
    QMetaObject.invokeMethod(root, "focusList")
    focus = win.activeFocusItem()
    report["key_focus"] = "%s active=%s" % (focus.objectName() if focus is not None else None, win.isActive())
    codes = {"up": Qt.Key_Up, "down": Qt.Key_Down, "left": Qt.Key_Left, "right": Qt.Key_Right}
    call("clearSelection")
    # Qt asks the focused item before a shortcut takes a key: the list must claim its keys
    claimed = {}
    for label, code in (("down", Qt.Key_Down), ("delete", Qt.Key_Delete), ("space", Qt.Key_Space)):
        ev = QKeyEvent(QEvent.ShortcutOverride, code, Qt.NoModifier)
        ev.setAccepted(False)
        QCoreApplication.sendEvent(win, ev)
        claimed[label] = ev.isAccepted()
    report["keys_claimed"] = claimed
    press_key(win, Qt.Key_Down)
    real = selected() == expect_first
    report["keys_real"] = real
    call("clearSelection")

    def press(name, shift=False):
        if real:
            press_key(win, codes[name], Qt.ShiftModifier if shift else Qt.NoModifier)
        else:
            call("keyNav", name, shift)
    return press


def drag(src, src_pt, dst, dst_pt):
    win = src.window()
    p0, p1 = src.mapToScene(src_pt), dst.mapToScene(dst_pt)
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.2, 0.5, 0.8, 1.0, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)


# ---------------------------------------------------------------- steps

def s_scene():
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    comp.duration = 10.0
    made = {}
    for name in ("A", "B", "C", "D"):
        layer = Autograph.Layer2D()
        comp.addLayer(layer, True)
        layer.setDisplayName(name)
        if name in ("A", "B"):
            layer.param("source").setGeneratorEffect(Autograph.Effect("Autograph.ConstantGenerator"), 0, True)
        made[name] = layer
    op = made["A"].param("opacity")
    op.setValue(0.2, 1.0, 0, True)
    op.setValue(1.0, 3.0, 0, True)
    second = proj.createComposition(None, True)
    second.setDisplayName("Second")
    second.duration = 4.0
    x = Autograph.Layer2D()
    second.addLayer(x, True)
    x.setDisplayName("X")
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    K.extend([proj, comp, second, x, tl] + list(made.values()))
    S.update(proj=proj, comp=comp, second=second, tl=tl, L=made)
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
    if HOSTED:
        # The Timeline is the front tab of its group in the factory layout. Its tab is not
        # clicked: the viewer has a dropdown with the same text, which would open instead.
        step("replace mode: the Timeline panel shows the Outliner (%s)" % p)
        return
    if p is not None:
        tab = find(text=TAB_LABEL, menu_bar=False)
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
        raise RuntimeError("Panels > Outliner not found")
    QMetaObject.invokeMethod(clickable(entry), "click")


def s_escape():
    if not S.get("menu"):
        return
    for win in QGuiApplication.topLevelWindows():
        if win.isVisible():
            for t in (QEvent.KeyPress, QEvent.KeyRelease):
                QCoreApplication.sendEvent(win, QKeyEvent(t, Qt.Key_Escape, Qt.NoModifier))


def s_maximize():
    p = panel()
    if p is None:
        raise RuntimeError("panel not found in project.getPanels()")
    p.maximized = True
    check("panel_type", type(p).__name__ == ("TimelinePanel" if HOSTED else "OutlinerPanel"), type(p).__name__)
    root = find(object_name=ROOT_NAME)
    check("qml_root_loaded", root is not None, "root %s" % ("found" if root else "missing: error panel?"))
    if root is not None:
        root.setProperty("debugWidth", 1200)


def s_basic():
    b = backend()
    set_comp(S["comp"])
    refresh(3)
    check("composition", b.property("compName") == "Main" and b.property("hasTimeline") is True, b.property("compName"))
    check("layers_listed", tree() == [("D", 0), ("C", 0), ("B", 0), ("A", 0)], str(tree()))
    check("render_numbers", [r["number"] for r in layers()] == ["001", "002", "003", "004"], str([r["number"] for r in layers()]))
    check("strips_default", all(segs(n) == [[0.0, 10.0]] for n in "ABCD"), str([segs(n) for n in "ABCD"]))
    report["row_A"] = {k: v for k, v in by_name("A").items()}
    check("row_fields", by_name("A")["visible"] is True and by_name("A")["blend"] == "Normal" and abs(by_name("A")["opacity"] - 1.0) < 0.81
          and by_name("A")["icon"] != "", str(by_name("A")))
    call("setTime", 2.5)
    refresh()
    tl = S["tl"]
    # New compositions take the user's default frame rate (24 fps on one machine, 30 on
    # another), so the expected frame and timecode come from it. 2.5 s is a whole frame at
    # 24, 25 and 30 fps.
    fps = float(b.property("fps"))
    want_frame = int(round(2.5 * fps))
    want_tc = "0:00:02:%02d" % int(round(0.5 * fps))
    check("set_time", abs(b.property("time") - 2.5) < 1e-6 and abs(tl.timecodeToSeconds(tl.currentTime) - 2.5) < 1e-6
          and b.property("timecode") == want_tc and b.property("frame") == want_frame,
          "%s %s %s (fps %s, want %s / %s)" % (b.property("time"), b.property("timecode"), b.property("frame"), fps, want_tc, want_frame))
    tl.currentTime = tl.secondsToTimecode(1.0)
    refresh()
    check("time_follows_timeline", abs(b.property("time") - 1.0) < 1e-6, str(b.property("time")))
    check("view_fits", b.property("viewStart") < 0 < 10 < b.property("viewEnd"), "%s..%s" % (b.property("viewStart"), b.property("viewEnd")))


def s_select():
    tl, L = S["tl"], S["L"]
    call("select", uid("B"), False, False)
    sel = [r.model[0].getDisplayName() for r in tl.getSelectedRows()]
    check("select_to_timeline", sel == ["B"] and by_name("B")["selected"], str(sel))
    call("select", uid("D"), True, False)
    sel = sorted(r.model[0].getDisplayName() for r in tl.getSelectedRows())
    check("ctrl_select", sel == ["B", "D"], str(sel))
    tl.setSelectedRows([tl.getRow(L["A"])])
    refresh()
    check("selection_from_timeline", [r["name"] for r in layers() if r["selected"]] == ["A"], str([r["name"] for r in layers() if r["selected"]]))
    # switches, on one layer and on a selection
    call("toggleFlag", uid("B"), "visible")
    refresh()
    check("toggle_visible", by_name("B")["visible"] is False and L["B"].param("visible").getValues(INV)[0] is False
          and by_name("A")["visible"] is True, str(by_name("B")["visible"]))
    call("toggleFlag", uid("B"), "visible")
    call("select", uid("B"), False, False)
    call("select", uid("C"), True, False)
    call("toggleFlag", uid("C"), "locked")
    refresh()
    check("toggle_on_selection", by_name("B")["locked"] and by_name("C")["locked"] and not by_name("A")["locked"],
          str([(r["name"], r["locked"]) for r in layers()]))
    call("toggleFlag", uid("C"), "locked")
    modes = [dict(m) for m in call("blendModes", uid("B"))]
    report["blend_modes"] = [m["id"] for m in modes if not m.get("sep")][:12]
    check("blend_list", any(m["id"] == "Screen" for m in modes) and len(modes) > 10, str(len(modes)))
    check("blend_normal_first", modes[0]["id"] == "SourceOver" and modes[0]["label"] == "Normal", str(modes[:2]))
    call("select", uid("B"), False, False)
    call("setBlend", uid("B"), "Screen")
    call("setOpacity", uid("B"), 0.5)
    refresh()
    check("blend_and_opacity", by_name("B")["blend"] == "Screen" and abs(by_name("B")["opacity"] - 0.5) < 1e-6
          and L["B"].param("blendMode").getValues(INV)[0] == "Screen", "%s %s" % (by_name("B")["blend"], by_name("B")["opacity"]))
    call("rename", uid("C"), "Charlie")
    refresh()
    check("rename", by_name("Charlie") is not None and S["L"]["C"].getDisplayName() == "Charlie", str(tree()))
    call("rename", uid("Charlie"), "C")
    refresh()


def parent_name(layer):
    for mod in layer.param("transform").getModifiersList(0).getModifiers():
        p = mod.param("parent")
        if p is not None:
            link = p.getDriverParam(0)
            if link and link[0] is not None:
                return link[0].getParentEffect().getDisplayName()
    return None


def s_parent():
    import ap_parent
    L, comp = S["L"], S["comp"]
    stack = lambda: [x.getDisplayName() for x in comp.getLayers()]     # noqa: E731
    before = stack()
    # A sits somewhere, turned and scaled: B must stay where it is on screen when it is parented
    ta, tb = L["A"].param("transform"), L["B"].param("transform")
    ta.position.setValues([300.0, 100.0], INV, True)
    ta.rotation.setValue(25.0, INV, 0, True)
    ta.scale.setValues([0.5] * len(ta.scale.getValues(INV)), INV, True)
    tb.position.setValues([50.0, 20.0], INV, True)
    tb.rotation.setValue(10.0, INV, 0, True)
    w0 = ap_parent.world(L["B"])
    near = lambda m, n: m is not None and n is not None and max(abs(x - y) for x, y in zip(m, n)) < 1e-4    # noqa: E731
    call("select", uid("B"), False, False)
    call("dropLayer", uid("B"), uid("A"), "into")
    refresh()
    w1 = ap_parent.world(L["B"])
    own = [round(x, 2) for x in tb.position.getValues(INV)] + [round(tb.rotation.getValues(INV)[0], 2)]
    check("parenting_keeps_place", near(w0, w1) and own != [50.0, 20.0, 10.0], "%s -> %s own %s" % (w0, w1, own))
    S["w0"] = w0
    check("parent_into", tree() == [("D", 0), ("C", 0), ("A", 0), ("B", 1)] and parent_name(L["B"]) == "A" and by_name("A")["hasKids"],
          "%s parent=%s" % (tree(), parent_name(L["B"])))
    call("dropLayer", uid("C"), uid("B"), "after")
    refresh()
    check("drop_after_child", tree() == [("D", 0), ("A", 0), ("B", 1), ("C", 1)] and parent_name(L["C"]) == "A", "%s parent=%s" % (tree(), parent_name(L["C"])))
    call("toggleExpanded", uid("A"))
    refresh()
    check("collapse", tree() == [("D", 0), ("A", 0)], str(tree()))
    call("toggleExpanded", uid("A"))
    refresh()
    call("dropLayer", uid("A"), uid("B"), "into")
    refresh()
    check("no_parent_loop", tree() == [("D", 0), ("A", 0), ("B", 1), ("C", 1)] and parent_name(L["A"]) is None, str(tree()))
    # arrow keys: up / down walk the layers, right opens a layer's children, left closes them
    sel = lambda: [r["name"] for r in layers() if r["selected"]]     # noqa: E731
    names = lambda: [r["name"] for r in layers()]     # noqa: E731
    press = arrow_keys(["D"], sel, names)
    seen = []
    for name, shift in (("down", False), ("down", False), ("left", False), ("left", False), ("right", False), ("right", False),
                        ("down", False), ("left", False), ("down", True), ("down", True), ("up", False)):
        press(name, shift)
        refresh(1)
        seen.append((name + ("+shift" if shift else ""), sel(), len(names())))
    want = [("down", ["D"], 4), ("down", ["A"], 4), ("left", ["A"], 2), ("left", ["A"], 2), ("right", ["A"], 4), ("right", ["B"], 4),
            ("down", ["C"], 4), ("left", ["A"], 4), ("down+shift", ["A", "B"], 4), ("down+shift", ["A", "B", "C"], 4), ("up", ["B"], 4)]
    check("keys_claimed_before_shortcuts", report["keys_claimed"] == {"down": True, "delete": True, "space": False}, str(report["keys_claimed"]))
    check("arrow_keys", seen == want, "real keys: %s (%s; %s) %s" % (report.get("keys_real"), report.get("key_focus"), report.get("key_path"), seen))
    call("select", uid("B"), False, False)
    call("dropLayer", uid("B"), uid("D"), "before")
    refresh()
    check("unparent_before", tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)] and parent_name(L["B"]) is None, "%s parent=%s" % (tree(), parent_name(L["B"])))
    w2 = ap_parent.world(L["B"])
    tbv = [round(x, 2) for x in L["B"].param("transform").position.getValues(INV)] + [round(L["B"].param("transform").rotation.getValues(INV)[0], 2)]
    check("unparenting_keeps_place", near(S["w0"], w2) and tbv == [50.0, 20.0, 10.0], "%s -> %s own %s" % (S["w0"], w2, tbv))
    check("render_order_follows_tree", stack() == ["C", "A", "D", "B"] and [by_name(n)["number"] for n in "BDAC"] == ["001", "002", "003", "004"],
          "%s | %s" % (stack(), [(r["name"], r["number"]) for r in layers()]))
    saved = backend().save_project()
    report["save_project"] = saved
    check("no_own_order_saved", "order" not in saved and "organised" in saved, str(saved))
    # the toolbar arrows change the render order; brothers in the tree follow it
    call("select", uid("A"), False, False)
    call("moveInRender", 1)
    refresh()
    check("render_order_up", stack() == ["C", "D", "A", "B"] and by_name("A")["number"] == "002" and tree() == [("B", 0), ("A", 0), ("C", 1), ("D", 0)],
          "%s | %s" % (stack(), tree()))
    call("moveInRender", -1)
    refresh()
    check("render_order_down", stack() == ["C", "A", "D", "B"] and tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)], "%s | %s" % (stack(), tree()))
    # a change of the render order in the Timeline (here through the API) shows in the rows
    comp.moveLayer(comp.getLayerIndex(L["D"]), 3, True)
    refresh()
    check("rows_follow_timeline_order", tree() == [("D", 0), ("B", 0), ("A", 0), ("C", 1)], "%s | %s" % (stack(), tree()))
    comp.moveLayer(comp.getLayerIndex(L["D"]), 2, True)
    refresh()
    check("rows_follow_timeline_order_back", stack() == ["C", "A", "D", "B"] and tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)],
          "%s | %s" % (stack(), tree()))


def s_reset_parent():
    # Reset Parent and New Parent (set in the Attributes panel, ap_parent): the layer keeps its
    # place in the tree, follows another layer or none, and its number turns yellow.
    import ap_parent
    L, comp = S["L"], S["comp"]
    stack = lambda: [x.getDisplayName() for x in comp.getLayers()]     # noqa: E731
    near = lambda m, n: m is not None and n is not None and max(abs(x - y) for x, y in zip(m, n)) < 1e-4    # noqa: E731
    w0 = ap_parent.world(L["C"])
    ap_parent.set_reset(comp, L["C"], True)
    refresh()
    c = by_name("C")
    check("reset_keeps_tree", tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)] and parent_name(L["C"]) is None
          and c["differs"] is True and c["follows"] == "", "%s parent=%s %s" % (tree(), parent_name(L["C"]), c))
    check("reset_keeps_place_outliner", near(w0, ap_parent.world(L["C"])), "%s -> %s" % (w0, ap_parent.world(L["C"])))
    check("reset_number_not_for_others", by_name("A")["differs"] is False and by_name("B")["differs"] is False, str(by_name("A")))
    ap_parent.set_new_parent(comp, L["C"], L["D"])
    refresh()
    c = by_name("C")
    check("new_parent_keeps_tree", tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)] and parent_name(L["C"]) == "D"
          and c["differs"] is True and c["follows"] == "D", "%s parent=%s %s" % (tree(), parent_name(L["C"]), c))
    # moving it in the tree only changes its place; it keeps following D
    call("select", uid("C"), False, False)
    call("dropLayer", uid("C"), uid("B"), "into")
    refresh()
    check("tree_move_keeps_new_parent", tree() == [("B", 0), ("C", 1), ("D", 0), ("A", 0)] and parent_name(L["C"]) == "D"
          and by_name("C")["differs"] is True and stack() == ["A", "D", "C", "B"], "%s parent=%s %s" % (tree(), parent_name(L["C"]), stack()))
    S["reset_w0"] = w0


def s_cap_reset_parent():
    capture("02b_reset_parent.png")


def s_reset_parent2():
    import ap_parent
    L, comp = S["L"], S["comp"]
    stack = lambda: [x.getDisplayName() for x in comp.getLayers()]     # noqa: E731
    near = lambda m, n: m is not None and n is not None and max(abs(x - y) for x, y in zip(m, n)) < 1e-4    # noqa: E731
    w0 = S["reset_w0"]
    # dropped on the layer it follows: listed there, no longer yellow, Reset Parent still ticked
    # (only the user clears it)
    call("select", uid("C"), False, False)
    call("dropLayer", uid("C"), uid("D"), "into")
    refresh()
    check("drop_on_followed_keeps_reset", tree() == [("B", 0), ("D", 0), ("C", 1), ("A", 0)] and parent_name(L["C"]) == "D"
          and ap_parent.is_reset(comp, L["C"]) and by_name("C")["differs"] is False and stack() == ["A", "C", "D", "B"],
          "%s parent=%s reset=%s %s" % (tree(), parent_name(L["C"]), ap_parent.is_reset(comp, L["C"]), stack()))
    call("dropLayer", uid("C"), uid("B"), "into")
    refresh()
    check("reset_still_yellow_elsewhere", tree() == [("B", 0), ("C", 1), ("D", 0), ("A", 0)] and parent_name(L["C"]) == "D"
          and by_name("C")["differs"] is True, "%s parent=%s" % (tree(), parent_name(L["C"])))
    saved = backend().save_project()
    check("reset_tick_saved", L["C"].getUniqueName() in saved.get("resetParent", {}).get(comp.getUniqueName(), []), str(saved.get("resetParent")))
    # following the tree parent again: the user clears the tick
    ap_parent.set_reset(comp, L["C"], False)
    refresh()
    check("reset_off_follows_tree", parent_name(L["C"]) == "B" and by_name("C")["differs"] is False
          and L["C"].getUniqueName() not in ap_parent.places(comp) and near(w0, ap_parent.world(L["C"])),
          "parent=%s places %s" % (parent_name(L["C"]), dict(ap_parent.places(comp))))
    # back to the state the next steps expect: C below A
    call("dropLayer", uid("C"), uid("A"), "into")
    refresh()
    check("back_below_a", tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)] and parent_name(L["C"]) == "A" and stack() == ["C", "A", "D", "B"],
          "%s parent=%s %s" % (tree(), parent_name(L["C"]), stack()))


def _mixed():
    import ap_parent
    L, comp = S["L"], S["comp"]
    ap_parent.use_comp(comp)
    pn = lambda x: (ap_parent.parent_layer(x).getDisplayName() if ap_parent.parent_layer(x) is not None else None)     # noqa: E731
    links = lambda x: [m.getDisplayName() for m, d in ap_parent._pmods(ap_parent.active(x)) if d is not None]          # noqa: E731
    near = lambda m, n: m is not None and n is not None and max(abs(x - y) for x, y in zip(m, n)) < 1e-2                # noqa: E731
    return ap_parent, L, comp, pn, links, near


def s_mixed1():
    # 2D and 3D layers parented to each other (C hangs below A). Every step keeps C where it is.
    ap_parent, L, comp, pn, links, near = _mixed()
    S["mixed_msgs"] = []
    backend().message.connect(S["mixed_msgs"].append)
    S["mixed_w0"] = ap_parent.world(L["C"])
    call("toggleFlag", uid("A"), "threeD")          # the parent to 3D


def s_mixed2():
    ap_parent, L, comp, pn, links, near = _mixed()
    refresh()
    check("parent_to_3d_keeps_child", ap_parent.is3d(L["A"]) and not ap_parent.is3d(L["C"]) and pn(L["C"]) == "A"
          and links(L["C"]) == ["Parent Transform (3D -> 2D)"] and near(S["mixed_w0"], ap_parent.world(L["C"])),
          "A 3D %s, parent %s, links %s, %s -> %s" % (ap_parent.is3d(L["A"]), pn(L["C"]), links(L["C"]), S["mixed_w0"], ap_parent.world(L["C"])))
    call("toggleFlag", uid("C"), "threeD")          # the child to 3D as well


def s_mixed3():
    ap_parent, L, comp, pn, links, near = _mixed()
    refresh()
    check("child_to_3d_takes_link_along", ap_parent.is3d(L["C"]) and pn(L["C"]) == "A" and ap_parent.active_name(L["C"]) == "transform3D"
          and links(L["C"]) == ["Parent Transform 3D"] and near(S["mixed_w0"], ap_parent.world(L["C"])),
          "C 3D %s, parent %s, links %s, %s -> %s" % (ap_parent.is3d(L["C"]), pn(L["C"]), links(L["C"]), S["mixed_w0"], ap_parent.world(L["C"])))
    # a 3D layer dragged below a 2D one
    call("select", uid("C"), False, False)
    call("dropLayer", uid("C"), uid("D"), "into")
    refresh()
    check("drag_3d_below_2d", pn(L["C"]) == "D" and links(L["C"]) == ["Parent Transform (2D -> 3D)"] and by_name("C")["unlinked"] is False
          and by_name("C")["depth"] == 1 and near(S["mixed_w0"], ap_parent.world(L["C"])) and not S["mixed_msgs"],
          "parent %s, links %s, row %s, messages %s, %s -> %s" % (pn(L["C"]), links(L["C"]), by_name("C"), S["mixed_msgs"], S["mixed_w0"], ap_parent.world(L["C"])))
    # a link that cannot be made: the layer still takes its place, with a red number, no message
    real = ap_parent.set_parent
    ap_parent.set_parent = lambda *a, **k: False
    try:
        call("dropLayer", uid("C"), uid("B"), "into")
    finally:
        ap_parent.set_parent = real
    refresh()
    saved = backend().save_project()
    check("red_number_when_not_linked", [t for t in tree() if t[0] in ("B", "C")] == [("B", 0), ("C", 1)] and by_name("C")["unlinked"] is True
          and pn(L["C"]) == "D" and L["C"].getUniqueName() in saved.get("unlinked", {}).get(comp.getUniqueName(), []) and not S["mixed_msgs"],
          "%s unlinked %s parent %s saved %s messages %s" % (tree(), by_name("C")["unlinked"], pn(L["C"]), saved.get("unlinked"), S["mixed_msgs"]))
    call("dropLayer", uid("C"), uid("A"), "into")
    refresh()
    check("red_number_gone_when_linked", pn(L["C"]) == "A" and by_name("C")["unlinked"] is False
          and L["C"].getUniqueName() not in ap_parent.places(comp) and near(S["mixed_w0"], ap_parent.world(L["C"])),
          "parent %s unlinked %s places %s" % (pn(L["C"]), by_name("C")["unlinked"], dict(ap_parent.places(comp))))
    call("toggleFlag", uid("C"), "threeD")          # the child back to 2D, below its 3D parent


def s_mixed4():
    ap_parent, L, comp, pn, links, near = _mixed()
    refresh()
    check("child_back_to_2d", not ap_parent.is3d(L["C"]) and pn(L["C"]) == "A" and links(L["C"]) == ["Parent Transform (3D -> 2D)"]
          and near(S["mixed_w0"], ap_parent.world(L["C"])),
          "C 3D %s, parent %s, links %s, %s -> %s" % (ap_parent.is3d(L["C"]), pn(L["C"]), links(L["C"]), S["mixed_w0"], ap_parent.world(L["C"])))
    call("clearSelection")
    call("toggleFlag", uid("A"), "threeD")          # the parent back to 2D


def s_mixed5():
    ap_parent, L, comp, pn, links, near = _mixed()
    refresh()
    stack = [x.getDisplayName() for x in comp.getLayers()]
    check("mixed_back_to_2d", not ap_parent.is3d(L["A"]) and not ap_parent.is3d(L["C"]) and pn(L["C"]) == "A"
          and links(L["C"]) == ["Parent Transform"] and near(S["mixed_w0"], ap_parent.world(L["C"]))
          and tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)] and stack == ["C", "A", "D", "B"]
          and not S["mixed_msgs"] and not ap_parent._STALE and not any(ap_parent.UNLINKED.values()),
          "A 3D %s, C 3D %s, parent %s, links %s, %s -> %s, %s %s, messages %s" % (
              ap_parent.is3d(L["A"]), ap_parent.is3d(L["C"]), pn(L["C"]), links(L["C"]), S["mixed_w0"], ap_parent.world(L["C"]), tree(), stack, S["mixed_msgs"]))


def s_strips():
    L = S["L"]
    off = lambda n: round(L[n].param("time_offset").getValues(INV)[0], 3)      # noqa: E731
    call("clearSelection")
    call("stripBegin", uid("B"), "move")
    call("stripDrag", 2.0, 0.0)
    call("stripEnd")
    refresh()
    check("strip_move", segs("B") == [[2.0, 12.0]] and segs("A") == [[0.0, 10.0]] and off("B") == -2.0, "%s offset %s" % (segs("B"), off("B")))
    call("stripBegin", uid("B"), "in")
    call("stripDrag", 1.0, 0.0)
    call("stripEnd")
    refresh()
    check("strip_trim_in", segs("B") == [[3.0, 12.0]], str(segs("B")))
    call("stripBegin", uid("B"), "out")
    call("stripDrag", -4.0, 0.0)
    call("stripEnd")
    refresh()
    check("strip_trim_out", segs("B") == [[3.0, 8.0]], str(segs("B")))
    # Shift: the end snaps to the playhead
    call("setTime", 5.0)
    call("stripBegin", uid("B"), "out")
    call("stripDrag", -2.8, 0.4)
    call("stripEnd")
    refresh()
    check("strip_snap_playhead", segs("B") == [[3.0, 5.0]], str(segs("B")))
    # D has no visibility keyframes: it is visible for ever and drawn over the whole composition.
    # Several selected layers move together; trimming D gives it its two ends.
    check("endless_layer", segs("D") == [[0.0, 10.0]] and len(list(L["D"].param("animatedVisibility").getCurve(0).getKeyFrames())) == 0, str(segs("D")))
    call("select", uid("D"), False, False)
    call("select", uid("B"), True, False)
    call("stripBegin", uid("D"), "move")
    call("stripDrag", 1.0, 0.0)
    call("stripEnd")
    refresh()
    check("strips_move_together", segs("B") == [[4.0, 6.0]] and off("D") == -1.0 and off("B") == -3.0 and segs("A") == [[0.0, 10.0]],
          "%s D offset %s" % (segs("B"), off("D")))
    call("stripBegin", uid("B"), "out")
    call("stripDrag", -1.0, 0.0)
    call("stripEnd")
    refresh()
    check("strips_trim_together", segs("B") == [[4.0, 5.0]] and segs("D") == [[0.0, 9.0]], "%s %s" % (segs("B"), segs("D")))
    call("clearSelection")


def s_keys():
    refresh(4)      # the keyframe search takes a few polls
    a = by_name("A")
    check("keyed_flag", a["keyed"] is True and by_name("C")["keyed"] is False, "A=%s C=%s" % (a["keyed"], by_name("C")["keyed"]))
    call("toggleKeys", uid("A"))
    refresh()
    # The folder opens the parameter tree; the group holding a keyframed value (Blend Mode, with
    # Opacity) starts unfolded, so its row is there with its keyframes, as the key row was.
    keys = key_rows("Opacity")
    report["key_rows"] = [(r["kind"], r["label"], r["times"]) for r in keys]
    check("key_rows", len(keys) == 1 and "Opacity" in keys[0]["label"] and [round(t, 3) for t in keys[0]["times"]] == [1.0, 3.0], str(report["key_rows"]))
    if keys:
        call("moveKey", keys[0]["id"], 3.0, 4.0)
        refresh()
        keys = key_rows("Opacity")
        times = sorted(round(k.time, 3) for k in S["L"]["A"].param("opacity").getCurve(0).getKeyFrames())
        check("key_moved", [round(t, 3) for t in keys[0]["times"]] == [1.0, 4.0] and times == [1.0, 4.0], "%s | %s" % (keys[0]["times"], times))
        # two keyframes selected (as a rectangle would): dragging one moves both
        rid = keys[0]["id"]
        call("marqueeBegin", False)
        call("marqueeSelect", [uid("A")], json.dumps([[rid, [1.0, 4.0]]]))
        call("marqueeEnd")
        k = key_rows("Opacity")[0]
        check("keys_selected", [round(t, 3) for t in k["sel"]] == [1.0, 4.0], str(k.get("sel")))
        call("moveKey", rid, 1.0, 1.5)
        refresh()
        k = key_rows("Opacity")[0]
        check("selected_keys_move_together", [round(t, 3) for t in k["times"]] == [1.5, 4.5] and [round(t, 3) for t in k["sel"]] == [1.5, 4.5],
              "%s sel %s" % (k["times"], k["sel"]))
    # a rectangle over layer rows selects those layers
    call("marqueeBegin", False)
    call("marqueeSelect", [uid("D"), uid("A")], "")
    call("marqueeEnd")
    sel = sorted(r.model[0].getDisplayName() for r in S["tl"].getSelectedRows())
    check("marquee_layers", sel == ["A", "D"] and sorted(r["name"] for r in layers() if r["selected"]) == ["A", "D"], str(sel))
    # locked: no strip move, no tree move
    call("select", uid("B"), False, False)
    call("toggleFlag", uid("B"), "locked")
    s0, t0 = segs("B"), tree()
    call("stripBegin", uid("B"), "move")
    call("stripDrag", 1.0, 0.0)
    call("stripEnd")
    call("dropLayer", uid("B"), uid("A"), "into")
    refresh()
    check("locked_stays", segs("B") == s0 and tree() == t0 and by_name("B")["locked"] is True, "%s %s" % (segs("B"), tree()))
    call("toggleFlag", uid("B"), "locked")
    # 2D / 3D: the tree stays as it is
    t0 = tree()
    call("toggleFlag", uid("A"), "threeD")
    refresh(3)
    a3 = (tree(), by_name("A")["threeD"])
    call("toggleFlag", uid("C"), "threeD")
    refresh(3)
    c3 = tree()
    check("tree_survives_3d", a3 == (t0, True) and c3 == t0, "%s | %s | %s" % (t0, a3, c3))
    call("toggleFlag", uid("C"), "threeD")
    call("toggleFlag", uid("A"), "threeD")
    refresh()
    call("select", uid("A"), False, False)
    refresh()


def s_cap_keys():
    capture("01_outliner.png")
    # Autograph re-creates the parent link of B (un-parented earlier) a moment after A was
    # switched between 2D and 3D; the Outliner removes it again.
    refresh(3)
    check("unparented_stays_after_3d_switch", parent_name(S["L"]["B"]) is None and tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)]
          and parent_name(S["L"]["C"]) == "A", "%s parent of B: %s" % (tree(), parent_name(S["L"]["B"])))
    call("toggleKeys", uid("A"))
    refresh()
    check("key_folder_closed", not any(r["kind"] != "layer" for r in rows()), str([r["kind"] for r in rows()]))
    call("setFilter", "c")
    refresh()
    check("filter_name", tree() == [("A", 0), ("C", 1)], str(tree()))
    call("setFilter", "")
    call("setKeyOnly", True)
    refresh()
    check("filter_keyed", tree() == [("A", 0)], str(tree()))
    call("setKeyOnly", False)
    refresh()
    # add and remove
    n = S["comp"].getNumLayers()
    call("addLayer")
    refresh()
    new = [r for r in layers() if r["selected"]]
    check("add_layer", S["comp"].getNumLayers() == n + 1 and len(new) == 1 and new[0]["number"] == "001", str(tree()))
    call("removeSelected")
    refresh()
    check("remove_layer", S["comp"].getNumLayers() == n and len(layers()) == 4, str(tree()))


def curve_state():
    pane = find(object_name="olCurvePane")
    raw = QMetaObject.invokeMethod(pane, "debugState", Q_RETURN_ARG("QVariant")) if pane is not None else None
    state = json.loads(str(raw)) if raw else {}
    state["paneWidth"] = pane.width() if pane is not None else -1
    state["paneVisible"] = bool(pane.isVisible()) if pane is not None else False
    return state


def s_curves1():
    """Curve mode: Autograph's curve editor is borrowed from the Timeline and shown in place of
    the strips; the keyframed values of the selected layers are selected in the Timeline."""
    S["curves_sel"] = [r["name"] for r in layers() if r["selected"]]
    call("select", uid("A"), False, False)
    call("toggleKeys", uid("A"))
    refresh()
    call("setCurveMode", True)
    refresh()


def s_curves2():
    b = backend()
    st = curve_state()
    sel = S["tl"].getSelectedRows()
    names = sorted(set(r.model[0].getDisplayName() for r in sel if r.model[0] is not None))
    check("curve_editor_shown", b.property("curveMode") is True and st.get("shown") and st.get("inPane") and st.get("visible")
          and st.get("paneVisible") and abs(st.get("width", 0) - st["paneWidth"]) < 1 and st.get("type") == st.get("curveType")
          and not st.get("error"), str(st))
    check("curve_rows_selected", len(sel) >= 2 and by_name("A")["selected"], "%d rows of %s" % (len(sel), names))
    capture("04_curves.png")
    key = next(iter(key_rows("Opacity")), None)
    if key is None:
        check("curve_pick", False, "no Opacity key row")
        return
    n_all = len(sel)
    call("curvePick", key["id"], False)
    refresh()
    key = next(r for r in rows() if r["id"] == key["id"])
    n_one = len(S["tl"].getSelectedRows())
    call("curvePick", key["id"], False)     # the same again: all curves
    refresh()
    n_back = len(S["tl"].getSelectedRows())
    # the tools above the editor work Autograph's own curve toolbar
    pane = find(object_name="olCurvePane")

    def tool(fn, *args):
        QMetaObject.invokeMethod(pane, fn, *[Q_ARG("QVariant", a) for a in args])
        for _ in range(4):
            QCoreApplication.processEvents()
        refresh()
        return curve_state()
    st0 = curve_state()
    call("setTime", 0.0)
    refresh()
    t0 = b.property("time")
    tool("tool", "goToNext")
    t1 = b.property("time")
    g1 = tool("setGraph", "retimeGraph")["graph"]
    g2 = tool("setGraph", "valueGraph")["graph"]
    c1 = tool("setConstrain", not st0["constrain"])["constrain"]
    c2 = tool("setConstrain", st0["constrain"])["constrain"]
    bar = find(object_name="olCurveTools")
    check("curve_tools", st0.get("hasTools") and st0.get("hasGraphBox") and st0.get("prev") and st0.get("next")
          and bar is not None and bar.isVisible() and find(object_name="olUp") is None
          and t1 > t0 and (g1, g2) == ("retimeGraph", "valueGraph") and c1 != st0["constrain"] and c2 == st0["constrain"],
          "tools %s, time %s -> %s, graph %s %s, constrain %s %s %s, error %r" % (
              {k: st0.get(k) for k in ("hasTools", "hasGraphBox", "prev", "next")}, t0, t1, g1, g2, st0["constrain"], c1, c2, curve_state().get("error")))
    # a curve put into the editor by another panel stays: the Outliner does not select its own rows over it
    mod = Autograph.Effect("Autograph.ColorLookupModifier")     # Color Curves: its channels are curve values
    K.append(mod)
    S["L"]["D"].param("source").getModifiersList(0).addModifier(mod, True)
    master = mod.param("master")
    K.append(master)
    call("showCurveEditor")
    S["tl"].setSelectedRows([S["tl"].getRow(master, 0)])
    refresh(8)
    for _ in range(6):
        QCoreApplication.processEvents()
    capture("05_curve_value.png")
    held = len(S["tl"].getSelectedRows())
    call("select", uid("A"), False, False)
    refresh()
    check("curve_hold", held == 1 and b.property("curveMode") is True and len(S["tl"].getSelectedRows()) == n_all,
          "held %d rows, then %d" % (held, len(S["tl"].getSelectedRows())))
    check("curve_pick", key.get("picked") is True and n_one == 2 and n_back == n_all,
          "all %d, picked %d, back %d, picked flag %s" % (n_all, n_one, n_back, key.get("picked")))


def s_curves3():
    b = backend()
    call("setCurveMode", False)
    refresh()
    for _ in range(5):
        QCoreApplication.processEvents()
    st = curve_state()
    sel = S["tl"].getSelectedRows()
    check("curve_editor_given_back", b.property("curveMode") is False and not st.get("shown") and not st.get("paneVisible")
          and st.get("type") != st.get("curveType") and len(sel) == 1, "%s, %d rows selected" % (st, len(sel)))
    call("toggleKeys", uid("A"))
    call("clearSelection")
    for k, name in enumerate(S["curves_sel"]):
        call("select", uid(name), k > 0, False)
    refresh()


def click_item(it, x=None, y=None):
    """A left click with synthetic events in the middle of an item (or at x, y in it)."""
    pt = it.mapToScene(QPointF(it.width() / 2 if x is None else x, it.height() / 2 if y is None else y))
    win = it.window()
    mouse(win, QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)


def s_ptree1():
    """The key folder opens the layer's whole parameter tree: groups that fold, value rows with
    their value and an editor, the source's generator, keyframes on the strip side."""
    L, tl = S["L"], S["tl"]
    report["poll_before_tree"] = dict(call("pollStats", True))
    report["outliner_roots"] = sum(1 for it in all_items() if it.objectName() == ROOT_NAME)
    call("setKeyOnly", False)
    call("select", uid("A"), False, False)
    if by_name("A")["keysOpen"]:
        call("toggleKeys", uid("A"))
    call("toggleKeys", uid("A"))
    call("setTime", 0.0)
    refresh(2)
    top = [r for r in param_rows("A") if r["pdepth"] == 0]
    report["ptree_top"] = [(r["kind"], r["label"], r.get("hasKids"), r.get("open")) for r in top]
    labels = [r["label"] for r in top]
    tr, blend = param_row("A", "Transform", 0), param_row("A", "Blend Mode", 0)
    check("ptree_groups", all(x in labels for x in ("Source", "Transform", "Blend Mode", "Retiming")) and "Transform 3D" not in labels
          and tr is not None and tr["kind"] == "pgroup" and tr["hasKids"] and not tr["open"]
          and blend is not None and blend["open"], str(report["ptree_top"]))
    op = param_row("A", "Opacity", 1)
    p_op = L["A"].param("opacity")
    want = p_op.getValues(tl.mapTimelineToParamTime(p_op, 0.0))[0]
    check("ptree_value", op is not None and op["kind"] == "param" and op["editor"] == "num" and op.get("scale") == 100.0
          and abs(op["vals"][0] - want) < 1e-6 and [round(t, 3) for t in op["times"]] == [1.5, 4.5] and op["key"] == 1,
          str(op and {k: op.get(k) for k in ("editor", "scale", "vals", "times", "key")}) + " want %s" % want)
    # fold / unfold a group
    call("toggleParam", tr["id"])
    refresh()
    pos = param_row("A", "Position", 1)
    rot = param_row("A", "Rotation", 1)
    unfolded = pos is not None and pos["editor"] == "num" and pos["nd"] == 2 and rot is not None and param_row("A", "Transform", 0)["open"]
    call("toggleParam", tr["id"])
    refresh()
    check("ptree_fold", unfolded and param_row("A", "Position", 1) is None and not param_row("A", "Transform", 0)["open"],
          "unfolded %s, then %s" % (unfolded, [r["label"] for r in param_rows("A")][:20]))
    # edits through the rows' slots: a number, a checkbox, a dropdown
    call("toggleParam", tr["id"])
    refresh()
    rot = param_row("A", "Rotation", 1)
    p_rot = L["A"].param("transform").rotation
    old = p_rot.getValues(INV)[0]
    call("setValue", rot["id"], 0, 33.0)
    refresh()
    got = p_rot.getValues(INV)[0]
    shown = param_row("A", "Rotation", 1)["vals"][0]
    call("setValue", rot["id"], 0, old)
    check("ptree_edit_num", abs(got - 33.0) < 1e-6 and abs(shown - 33.0) < 1e-6 and abs(p_rot.getValues(INV)[0] - old) < 1e-6,
          "set %s shown %s back %s" % (got, shown, p_rot.getValues(INV)[0]))
    tbm = param_row("A", "Transform Before Modifiers", 0)
    p_tbm = L["A"].param("transformBeforeModifiers")
    call("setValue", tbm["id"], 0, True)
    refresh()
    on = (p_tbm.getValues(INV)[0], param_row("A", "Transform Before Modifiers", 0)["vals"][0])
    call("setValue", tbm["id"], 0, False)
    check("ptree_edit_bool", on == (True, True) and p_tbm.getValues(INV)[0] is False and tbm["editor"] == "bool", "%s then %s" % (on, p_tbm.getValues(INV)[0]))
    so = param_row("A", "Skew Order", 1)
    choices = [dict(c)["id"] for c in call("paramChoices", so["id"])] if so else []
    if so:
        call("setValue", so["id"], 0, "YX")
        refresh()
    p_so = next(c for c in L["A"].param("transform").getParams() if c.getUniqueName() == "skewOrder")
    K.extend([p_op, p_rot, p_tbm, p_so])
    now = (p_so.getValues(INV)[0], param_row("A", "Skew Order", 1)["text"]) if so else None
    if so:
        call("setValue", so["id"], 0, "XY")
    check("ptree_choice", so is not None and so["editor"] == "choice" and "XY" in choices and "YX" in choices and now == ("YX", "YX")
          and p_so.getValues(INV)[0] == "XY", "%s %s" % (choices, now))
    # the keyframe button of a value row: add at the current time, then remove
    call("setTime", 2.0)
    refresh()
    rot = param_row("A", "Rotation", 1)
    call("toggleParamKey", rot["id"])
    refresh()
    added = (p_rot.getCurve(0).getKeyFrameCount(), param_row("A", "Rotation", 1)["times"], param_row("A", "Rotation", 1)["key"])
    call("toggleParamKey", rot["id"])
    refresh()
    check("ptree_key_toggle", added[0] == 1 and [round(t, 3) for t in added[1]] == [2.0] and added[2] == 2
          and p_rot.getCurve(0).getKeyFrameCount() == 0 and param_row("A", "Rotation", 1)["times"] == [],
          "added %s, then %d keys" % (added, p_rot.getCurve(0).getKeyFrameCount()))
    # the source's generator and its values
    src = param_row("A", "Source", 0)
    call("toggleParam", src["id"])
    refresh()
    gen = next((r for r in param_rows("A") if r["pkind"] == "effect" and r["pdepth"] == 1), None)
    check("ptree_source_gen", gen is not None and gen["label"] == "Constant" and gen["kind"] == "pgroup" and gen["hasKids"],
          str([(r["label"], r["pkind"], r["pdepth"]) for r in param_rows("A") if r["pdepth"] <= 1]))
    if gen is not None and not gen["open"]:
        call("toggleParam", gen["id"])
        refresh()
    stats = dict(call("paramTreeStats", uid("A")))
    report["ptree_stats"] = stats
    report["ptree_stats_all"] = {r["name"]: dict(call("paramTreeStats", r["uid"])) for r in layers()}
    check("ptree_walk_cost", stats.get("nodes", 0) > 50 and stats.get("ms", 1e9) < 150, str(stats))
    call("setTime", 0.0)
    refresh()


def s_ptree2():
    """Real (synthetic) clicks on a fold arrow and a checkbox of the tree, the screenshot, the
    arrow keys in the tree, and the keyframes-only view."""
    L = S["L"]
    src = param_row("A", "Source", 0)
    if src["open"]:         # the rows below it would push Transform out of sight (no delegate there)
        call("toggleParam", src["id"])
        refresh()
    tr = param_row("A", "Transform", 0)
    if tr["open"]:
        call("toggleParam", tr["id"])
        refresh()
    for _ in range(4):
        QCoreApplication.processEvents()
    arrow = find(object_name="olParamFold_%d" % tr["id"])
    if arrow is not None:
        click_item(arrow)
        refresh()
    check("ptree_fold_click", arrow is not None and param_row("A", "Transform", 0)["open"] and param_row("A", "Position", 1) is not None,
          "arrow %s" % arrow)
    for _ in range(4):
        QCoreApplication.processEvents()
    tbm = param_row("A", "Transform Before Modifiers", 0)
    box = find(object_name="olParamBool_%d" % tbm["id"]) if tbm else None
    p_tbm = L["A"].param("transformBeforeModifiers")
    if box is not None:
        click_item(box)
        refresh()
    clicked = p_tbm.getValues(INV)[0]
    call("setValue", tbm["id"], 0, False)
    check("ptree_bool_click", box is not None and clicked is True and p_tbm.getValues(INV)[0] is False, "box %s value %s" % (box, clicked))
    refresh()
    for _ in range(6):
        QCoreApplication.processEvents()
    capture("06_param_tree.png")
    # arrow keys: D has no children; right opens its folder, right again goes into the tree,
    # down to the next row, left at the top level back to the layer
    call("select", uid("D"), False, False)
    if by_name("D")["keysOpen"]:
        call("toggleKeys", uid("D"))
    call("keyNav", "right", False)
    refresh()
    opened = by_name("D")["keysOpen"]
    call("keyNav", "right", False)
    refresh()
    cur1 = next((r for r in rows() if r.get("cursor")), None)
    call("keyNav", "down", False)
    refresh()
    cur2 = next((r for r in rows() if r.get("cursor")), None)
    call("keyNav", "left", False)
    refresh()
    cur3 = next((r for r in rows() if r.get("cursor")), None)
    first = param_rows("D")[0] if param_rows("D") else None
    check("ptree_arrow_keys", opened and cur1 is not None and first is not None and cur1["id"] == first["id"]
          and cur2 is not None and cur2["id"] != cur1["id"] and cur2["uid"] == uid("D") and cur3 is None
          and [r["name"] for r in layers() if r["selected"]] == ["D"],
          "opened %s, %s -> %s -> %s" % (opened, cur1 and cur1["label"], cur2 and cur2["label"], cur3 and cur3["label"]))
    call("toggleKeys", uid("D"))
    # the keyframes-only view: the flat rows as before the tree, with the same ids
    op_tree = param_row("A", "Opacity", 1)
    call("setKeyOnly", True)
    refresh()
    flat = [r for r in rows() if r["uid"] == uid("A") and r["kind"] != "layer"]
    report["ptree_flat"] = [(r["kind"], r["label"]) for r in flat]
    op_flat = next((r for r in flat if r["label"] == "Blend Mode > Opacity"), None)
    check("ptree_keyonly_flat", flat and all(r["kind"] == "key" for r in flat) and op_flat is not None and op_tree is not None
          and op_flat["id"] == op_tree["id"] and [round(t, 3) for t in op_flat["times"]] == [1.5, 4.5], str(report["ptree_flat"]))
    call("setKeyOnly", False)
    refresh()
    check("ptree_back_to_tree", param_row("A", "Opacity", 1) is not None and all(r["kind"] in ("param", "pgroup") for r in param_rows("A")),
          str([r["label"] for r in param_rows("A")][:8]))


def s_ptree3():
    # the polls while A's tree was open (A's walk every third poll, a value read per row shown)
    report["poll_tree_open"] = dict(call("pollStats", True))
    if by_name("A")["keysOpen"]:
        call("toggleKeys", uid("A"))
    call("clearSelection")
    refresh()


# ---------------------------------------------------------------- multi-edit (distribution modes)
# The Timeline's "Uniform" dropdown sets compositionPanel.multiEditController; the Outliner reads
# it from there. The test sets it the same way (as probes/probe_multiedit.py did) and compares
# the bars' and keyframes' shifts with the measured rules (references/docs/outliner.md).

_MULTI_HELPER = b"""
import QtQuick
QtObject {
    property var item: null
    property string out: ""
    function set(name, value) {
        try { item.compositionPanel.multiEditController[name] = value; out = "ok" } catch (e) { out = "ERR " + e }
    }
}
"""


def multi_set(**values):
    """Set the Timeline's multi-edit controller (mode and the mode's settings)."""
    from PySide6.QtCore import QByteArray, QUrl
    from PySide6.QtQml import QQmlComponent
    if "multi_helper" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_MULTI_HELPER), QUrl("test_multi_helper.qml"))
        h = comp.create()
        K.extend([comp, h])
        S["multi_helper"] = h
    h = S["multi_helper"]
    h.setProperty("item", backend().property("nativeTimelineItem"))
    for name, value in values.items():
        QMetaObject.invokeMethod(h, "set", Q_ARG("QVariant", name), Q_ARG("QVariant", value))
    for _ in range(3):
        QCoreApplication.processEvents()
    return str(h.property("out"))


def expected_ratio(st, n, e, i):
    """The measured rules, written out again (independent of the plugin's code); None for
    Random, whose numbers are the plugin's own."""
    import math
    if i == e:
        return 1.0
    k = abs(i - e)
    m = st.get("mode", 0)
    if m == 1:
        span = (e if i < e else n - 1 - e) if st.get("proportional") else max(e, n - 1 - e)
        return 1.0 - k / span
    if m == 3:
        return 1.0 + k
    if m == 4:
        return st["multiplier"] ** k
    if m == 5:
        c = math.cos(2 * math.pi * st["frequency"] * k)
        return c if st["signedRange"] else (c + 1) / 2
    if m == 6:
        return None
    return 1.0


MULTI_CASES = [
    ("uniform", dict(mode=0)),
    ("linear", dict(mode=1, proportional=False)),
    ("linear_prop", dict(mode=1, proportional=True)),
    ("relative", dict(mode=2)),
    ("additive", dict(mode=3)),
    ("multiply_half", dict(mode=4, multiplier=0.5)),
    ("multiply_two", dict(mode=4, multiplier=2.0)),
    ("periodic", dict(mode=5, frequency=0.25, signedRange=False)),
    ("periodic_signed", dict(mode=5, frequency=0.5, signedRange=True)),
    ("random", dict(mode=6, seed=3, amplitude=1.0, signedRange=True)),
]


def s_multi1():
    """A composition of six layers, all selected; a bar dragged under every mode."""
    proj = S["proj"]
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Multi")
    comp.duration = 10.0
    made = []
    for i in range(6):
        layer = Autograph.Layer2D()
        comp.addLayer(layer, True)
        layer.setDisplayName("M%d" % i)
        made.append(layer)
    K.extend([comp] + made)
    S["multi_comp"], S["M"] = comp, {x.getDisplayName(): x for x in made}
    refresh(7)          # the composition list is read again every few polls
    set_comp(comp)
    refresh(3)


def s_multi2():
    names = [r["name"] for r in layers()]
    report["multi_rows"] = names
    M = S["M"]
    fps = backend().property("fps")
    tol = 0.5 / fps + 1e-6
    # selected in another order than the rows: the order of the rows is what counts
    for k, name in enumerate(reversed(names)):
        call("select", uid(name), k > 0, False)
    out = {}
    pushed = []
    for label, st in MULTI_CASES:
        full = dict(mode=0, proportional=False, multiplier=0.5, frequency=0.5, seed=0, signedRange=True, amplitude=1.0)
        full.update(st)
        multi_set(**full)
        got = dict(backend().property("multiEdit"))
        pushed.append(got.get("mode") == full["mode"] and all(abs(float(got[k]) - float(v)) < 1e-6 for k, v in st.items()))
        for e in (0, 2):
            lead = names[e]
            off0 = {n: float(M[n].param("time_offset").getValues(INV)[0]) for n in names}
            call("stripBegin", uid(lead), "move")
            call("stripDrag", 1.0, 0.0)
            call("stripEnd")
            shifts = [off0[n] - float(M[n].param("time_offset").getValues(INV)[0]) for n in names]
            want = [expected_ratio(full, len(names), e, i) for i in range(len(names))]
            plugin = [call("multiRatio", len(names), e, i) for i in range(len(names))]
            ok = True
            for i, s in enumerate(shifts):
                w = want[i] if want[i] is not None else plugin[i]
                if abs(s - round(w * fps) / fps) > tol and not (i == e and abs(s - 1.0) < 1e-6):
                    ok = False
            if full["mode"] == 6:       # random: the dragged one exactly, the same k on both sides
                ok = ok and abs(shifts[e] - 1.0) < 1e-6 and (e == 0 or abs(plugin[e - 1] - plugin[e + 1]) < 1e-9)
            out["%s_e%d" % (label, e)] = (ok, [round(s, 4) for s in shifts], [None if w is None else round(w, 4) for w in want])
            for n in names:     # back to where they were
                M[n].param("time_offset").setValue(off0[n], INV, 0, True)
            refresh(1)
    report["multi_bars"] = out
    check("multi_pushed_from_timeline", all(pushed), str(pushed))
    for label, _st in MULTI_CASES:
        res = [out["%s_e%d" % (label, e)] for e in (0, 2)]
        check("multi_bars_" + label, all(r[0] for r in res), str(res))
    multi_set(mode=0)


def s_multi3():
    """Keyframes: on several layers, each layer is one item; on several rows of one layer,
    each row is one."""
    M = S["M"]
    for n in ("M0", "M1", "M2"):
        op = M[n].param("opacity")
        op.setValue(0.5, 1.0, 0, True)
        op.setValue(1.0, 2.0, 0, True)
        K.append(op)
    rot = M["M3"].param("transform").rotation
    op3 = M["M3"].param("opacity")
    rot.setValue(0.0, 1.0, 0, True)
    rot.setValue(30.0, 2.0, 0, True)
    op3.setValue(0.5, 1.0, 0, True)
    op3.setValue(1.0, 2.0, 0, True)
    K.extend([rot, op3])
    call("setKeyOnly", True)        # the flat rows: one per keyframed value
    refresh(6)
    for n in ("M0", "M1", "M2", "M3"):
        if not by_name(n)["keysOpen"]:
            call("toggleKeys", uid(n))
    refresh(2)

    def keyrow(n, text):
        return next((r for r in rows() if r["kind"] == "key" and r["uid"] == uid(n) and text in r["label"]), None)

    def times(p):
        return [round(k.time, 3) for k in p.getCurve(0).getKeyFrames()]
    # across layers, Additive: the dragged layer (M1) by the drag, its neighbours by twice that
    multi_set(mode=3)
    rows3 = [keyrow(n, "Opacity") for n in ("M0", "M1", "M2")]
    call("marqueeBegin", False)
    call("marqueeSelect", [], json.dumps([[r["id"], [1.0, 2.0]] for r in rows3 if r]))
    call("marqueeEnd")
    call("moveKey", rows3[1]["id"], 1.0, 1.5)
    refresh()
    got = [times(M[n].param("opacity")) for n in ("M0", "M1", "M2")]
    check("multi_keys_layers", got == [[2.0, 3.0], [1.5, 2.5], [2.0, 3.0]], "%s rows %s" % (got, [bool(r) for r in rows3]))
    # the selection follows the keyframes
    sel_now = [r for r in rows() if r["kind"] == "key" and r.get("sel")]
    check("multi_keys_stay_selected", len(sel_now) == 3 and all(len(r["sel"]) == 2 for r in sel_now), str([(r["label"], r["sel"]) for r in sel_now]))
    # across rows of one layer, Additive: Rotation (row above) by twice the drag of Opacity
    r_rot, r_op = keyrow("M3", "Rotation"), keyrow("M3", "Opacity")
    call("marqueeBegin", False)
    call("marqueeSelect", [], json.dumps([[r_rot["id"], [1.0, 2.0]], [r_op["id"], [1.0, 2.0]]]))
    call("marqueeEnd")
    plan = json.loads(call("keyPlan", "drag", r_op["id"], 1.0, 0.5))
    call("moveKey", r_op["id"], 1.0, 1.5)
    refresh()
    check("multi_keys_rows", times(rot) == [2.0, 3.0] and times(op3) == [1.5, 2.5] and len(plan) == 4,
          "rotation %s opacity %s plan %s" % (times(rot), times(op3), plan))
    multi_set(mode=0)
    S["key_rows_multi"] = (r_rot["id"], r_op["id"])


def s_box1():
    """The keyframe box: shown around the selected keyframes, its sides scale, inside moves."""
    M = S["M"]
    rot, op3 = M["M3"].param("transform").rotation, M["M3"].param("opacity")
    op3.setValue(0.8, 3.5, 0, True)         # opacity 1.5, 2.5, 3.5; rotation 2.0, 3.0
    refresh(3)
    r_rot = next(r for r in rows() if r["kind"] == "key" and r["uid"] == uid("M3") and "Rotation" in r["label"])
    r_op = next(r for r in rows() if r["kind"] == "key" and r["uid"] == uid("M3") and "Opacity" in r["label"])
    call("marqueeBegin", False)
    call("marqueeSelect", [], json.dumps([[r_rot["id"], [2.0, 3.0]], [r_op["id"], [1.5, 2.5, 3.5]]]))
    call("marqueeEnd")
    refresh()
    box = dict(backend().property("keyBox"))
    report["key_box"] = box
    check("box_shown", box.get("on") and abs(box["t0"] - 1.5) < 1e-6 and abs(box["t1"] - 3.5) < 1e-6 and box["count"] == 5, str(box))

    def times(p):
        return [round(k.time, 4) for k in p.getCurve(0).getKeyFrames()]
    # right side to 5.5: scaled about 1.5 by 2
    call("applyKeyPlan", "right", -1, 0.0, 5.5)
    refresh()
    a = (times(op3), times(rot))
    # left side to 3.5: scaled about 5.5 by a half
    call("applyKeyPlan", "left", -1, 0.0, 3.5)
    refresh()
    b = (times(op3), times(rot))
    # inside: all of them by -1 s
    call("applyKeyPlan", "move", -1, 0.0, -1.0)
    refresh()
    c = (times(op3), times(rot))
    check("box_scale_right", a == ([1.5, 3.5, 5.5], [2.5, 4.5]), str(a))
    check("box_scale_left", b == ([3.5, 4.5, 5.5], [4.0, 5.0]), str(b))
    check("box_move", c == ([2.5, 3.5, 4.5], [3.0, 4.0]), str(c))
    box = dict(backend().property("keyBox"))
    check("box_follows", box.get("on") and abs(box["t0"] - 2.5) < 1e-6 and abs(box["t1"] - 4.5) < 1e-6, str(box))
    # squeezed to almost nothing: the keyframes of a row keep a frame between them, in order
    fps = backend().property("fps")
    call("applyKeyPlan", "left", -1, 0.0, 4.49)
    refresh()
    d = times(op3)
    gaps_ok = all(d[i + 1] - d[i] >= 1.0 / fps - 1e-4 for i in range(len(d) - 1))
    check("box_squeeze_keeps_order", len(d) == 3 and gaps_ok and abs(d[-1] - 4.5) < 1e-6, str(d))
    S["box_rows"] = (r_rot["id"], r_op["id"])


def s_box2():
    """The box with synthetic mouse events: its right side dragged, then a drag inside."""
    M = S["M"]
    op3 = M["M3"].param("opacity")
    r_rot, r_op = S["box_rows"]
    # a clean selection: opacity 1.5 / 2.5 / 3.5 again
    for k in list(op3.getCurve(0).getKeyFrames()):
        op3.getCurve(0).removeKeyFrame(k.time)
    for t, v in ((1.5, 0.5), (2.5, 1.0), (3.5, 0.8)):
        op3.setValue(v, t, 0, True)
    refresh(3)
    call("marqueeBegin", False)
    call("marqueeSelect", [], json.dumps([[r_op, [1.5, 2.5, 3.5]]]))
    call("marqueeEnd")
    refresh()
    for _ in range(4):
        QCoreApplication.processEvents()
    capture("09_key_box.png")
    S["box_before"] = [round(k.time, 4) for k in op3.getCurve(0).getKeyFrames()]


def s_box3():
    M = S["M"]
    op3 = M["M3"].param("opacity")
    handle = find(object_name="olKeyBoxRight")
    box = find(object_name="olKeyBox")
    px = 0.0
    if handle is not None and handle.isVisible():
        root = find(object_name=ROOT_NAME)
        pps = float(root.property("pxPerSec"))
        win = handle.window()
        p0 = handle.mapToScene(QPointF(handle.width() / 2, handle.height() / 2))
        p1 = QPointF(p0.x() + pps * 1.0, p0.y())       # 1 s to the right
        mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
        for t in (0.3, 0.7, 1.0):
            mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
        mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
        px = pps
    refresh()
    after = [round(k.time, 4) for k in op3.getCurve(0).getKeyFrames()]
    check("box_mouse_scale", handle is not None and box is not None and box.isVisible() and px > 0
          and after[0] == S["box_before"][0] and abs(after[-1] - 4.5) < 0.1 and after == sorted(after) and len(after) == 3,
          "before %s after %s (handle %s)" % (S["box_before"], after, handle))
    S["box_after_scale"] = after


def s_box4():
    """A drag inside the box, on no keyframe: they all move."""
    op3 = S["M"]["M3"].param("opacity")
    box = find(object_name="olKeyBox")
    before = [round(k.time, 4) for k in op3.getCurve(0).getKeyFrames()]
    if box is not None and box.isVisible():
        root = find(object_name=ROOT_NAME)
        pps = float(root.property("pxPerSec"))
        win = box.window()
        # between the first two keyframes, half way
        t_mid = (before[0] + before[1]) / 2.0
        pad = 7 * float(root.property("u"))           # the box reaches this far past its keyframes
        p0 = box.mapToScene(QPointF(pad + (t_mid - before[0]) * pps, box.height() / 2))
        p1 = QPointF(p0.x() - pps * 0.5, p0.y())       # half a second to the left
        mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
        for t in (0.3, 0.7, 1.0):
            mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
        mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    refresh()
    after = [round(k.time, 4) for k in op3.getCurve(0).getKeyFrames()]
    check("box_mouse_move", box is not None and len(after) == 3 and all(abs((a - b) + 0.5) < 0.05 for a, b in zip(after, before)),
          "before %s after %s" % (before, after))


def s_box5():
    """A layer's bar that lies inside the box is still the bar. The box reaches over every row
    from its first keyframe's to its last one's, and with keyframes of two layers selected a
    layer's own row is among them: a press on its bar moves that layer, not the keyframes."""
    rs = rows()
    keyed = [(i, r) for i, r in enumerate(rs) if r["kind"] == "key" and r.get("times")]
    pair = next(((a, b) for i, a in keyed for j, b in keyed if j > i and a["uid"] != b["uid"]
                 and any(x["kind"] == "layer" and x["uid"] == b["uid"] for x in rs[i + 1:j])
                 and abs(min(a["times"]) - max(b["times"])) > 0.5), None)
    if pair is None:
        check("box_leaves_bars", False, "no two keyed rows of two layers with different times: %s" % [(r["label"], r["times"]) for _i, r in keyed])
        return
    a, b = pair
    ta, tb = min(a["times"]), max(b["times"])
    call("marqueeBegin", False)
    call("marqueeSelect", [], json.dumps([[a["id"], [ta]], [b["id"], [tb]]]))
    call("marqueeEnd")
    refresh()
    for _ in range(4):
        QCoreApplication.processEvents()
    root, box = find(object_name=ROOT_NAME), find(object_name="olKeyBox")
    # the layer's own row, by its id: the names inside a row ("olName_<uid>" and the like) are
    # the same on a layer's row and on the rows of its values, they carry the layer's uid
    name = row_item(next(r for r in layers() if r["uid"] == b["uid"])["id"])
    seg0 = next(r for r in layers() if r["uid"] == b["uid"])["segs"][0]
    if box is None or not box.isVisible() or name is None:
        check("box_leaves_bars", False, "box %s, the layer's row %s" % (box, name))
        return
    pps, pad = float(root.property("pxPerSec")), 7 * float(root.property("u"))
    t0, t_mid = min(ta, tb), (ta + tb) / 2.0
    y = name.mapToScene(QPointF(0, name.height() / 2)).y()
    p0 = QPointF(box.mapToScene(QPointF(pad + (t_mid - t0) * pps, 0)).x(), y)
    p1 = QPointF(p0.x() + pps * 0.5, y)             # half a second to the right
    top = box.mapToScene(QPointF(0, 0)).y()
    inside = top < y < top + box.height() and seg0[0] + 0.3 < t_mid < seg0[1] - 0.3
    # (the bar of a layer without a source reaches over the whole composition wherever it is
    # moved to: what tells is the layer's time offset, as in s_multi2)
    layer = next(r for r in layers() if r["uid"] == b["uid"])
    offset = S["M"][layer["name"]].param("time_offset")
    off0 = float(offset.getValues(INV)[0])
    win = box.window()
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    # what the press began, for reading a failure: a drag of the bar, or the box's own gesture
    began = "bar drag %s (in the backend %s), box gesture %r" % (
        bool(root.property("stripDragging")), backend()._drag is not None, root.property("keyGesture"))
    for t in (0.3, 0.7, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    refresh()
    shift = off0 - float(offset.getValues(INV)[0])
    a_now = next((r["times"] for r in rows() if r.get("id") == a["id"]), None)
    check("box_leaves_bars", inside and abs(shift - 0.5) < 0.1 and a_now == a["times"],
          "the press was inside the box and on the bar of %s: %s; it began: %s; the layer moved by %.3f s; the other layer's keyframes %s -> %s" % (
              layer["name"], inside, began, shift, a["times"], a_now))
    offset.setValue(off0, INV, 0, True)         # back to where it was
    refresh(1)


def s_multi_done():
    multi_set(mode=0)
    # Close the folders opened here: the Outliner keeps open folders by the layers' unique
    # names, which repeat across compositions (B of Main would stay open otherwise).
    for n in ("M0", "M1", "M2", "M3"):
        r = by_name(n)
        if r is not None and r["keysOpen"]:
            call("toggleKeys", r["uid"])
    call("setKeyOnly", False)
    call("clearSelection")
    set_comp(S["comp"])
    refresh(3)


def s_link():
    b = backend()
    viewers = [dict(v)["id"] for v in b.property("viewers")]
    report["viewers"] = viewers
    name = next((v for v in viewers if v), "")
    check("viewer_listed", name != "", str(viewers))
    if not name:
        return
    viewer = next(p for p in S["proj"].getPanels() if isinstance(p, Autograph.ViewerPanel) and p.displayName == name)
    call("setLink", name)
    viewer.mainSource = S["second"]
    refresh(3)
    check("follows_viewer", b.property("compName") == "Second" and tree() == [("X", 0)]
          and S["tl"].activeComposition.getDisplayName() == "Second", "%s %s" % (b.property("compName"), tree()))
    set_comp(S["comp"])
    refresh(1)
    check("choice_holds_while_viewer_catches_up", b.property("compName") == "Main", b.property("compName"))
    refresh(7)
    report["viewer_set_directly"] = b._viewer_forced
    check("linked_choice_sets_viewer", viewer.mainSource.getDisplayName() == "Main" and b.property("compName") == "Main", viewer.mainSource.getDisplayName())
    # the Outliner and its Timeline always show the same composition. Linked: a composition
    # opened in the viewer opens in the Timeline too ...
    viewer.mainSource = S["second"]
    refresh(3)
    check("viewer_opens_in_timeline", b.property("compName") == "Second" and S["tl"].activeComposition.getDisplayName() == "Second",
          "outliner %s, timeline %s" % (b.property("compName"), S["tl"].activeComposition.getDisplayName()))
    # ... and one opened in the Timeline is followed by the Outliner and, a moment later, the viewer
    S["tl"].activeComposition = S["comp"]
    refresh(2)
    now = b.property("compName")
    refresh(7)
    check("timeline_switch_followed", now == "Main" and b.property("compName") == "Main" and viewer.mainSource.getDisplayName() == "Main"
          and S["tl"].activeComposition.getDisplayName() == "Main",
          "outliner %s then %s, viewer %s, timeline %s" % (now, b.property("compName"), viewer.mainSource.getDisplayName(),
                                                           S["tl"].activeComposition.getDisplayName()))
    call("setLink", "")
    refresh()
    # not linked: the Timeline switched to another composition is followed as well
    S["tl"].activeComposition = S["second"]
    refresh(3)
    unlinked = b.property("compName")
    set_comp(S["comp"])
    refresh(3)
    check("unlinked_follows_timeline", unlinked == "Second" and b.property("compName") == "Main"
          and S["tl"].activeComposition.getDisplayName() == "Main", "%s then %s" % (unlinked, b.property("compName")))
    check("order_kept_per_composition", tree() == [("B", 0), ("D", 0), ("A", 0), ("C", 1)], str(tree()))


def s_mouse():
    """Real mouse drags: a strip to the right, and a layer onto another in the tree."""
    root = find(object_name=ROOT_NAME)
    b = backend()
    # what the panel was in before the drags, for reading a failure in the report
    try:
        report["state_before_mouse"] = {
            "timeline": S["tl"].activeComposition.getDisplayName() if S["tl"].activeComposition else None,
            "outliner": b.property("compName"), "link": b.property("link"), "keyOnly": b.property("keyOnly"),
            "selected_tl": [r.model[0].getDisplayName() for r in S["tl"].getSelectedRows() if r.model and r.model[0] is not None],
            "rows": [(r["kind"], r.get("name") or r.get("label")) for r in rows()][:12],
            "keyDragOn": root.property("keyDragOn"), "stripDragging": root.property("stripDragging"),
            "hosted": root.property("hosted"), "curve": b.property("curveMode")}
    except Exception as e:      # only a note: the step's checks must not depend on it
        report["state_before_mouse"] = "not read: %r" % e
    pps = root.property("pxPerSec")
    strip_x = root.property("stripX")
    a = by_name("A")
    item = row_item(a["id"])
    if item is None:
        check("mouse_row_found", False, "row item of A")
        return
    s0 = segs("A")
    x_mid = strip_x + (5.0 - b.property("viewStart")) * pps
    drag(item, QPointF(x_mid, item.height() / 2), item, QPointF(x_mid + 2.0 * pps, item.height() / 2))
    refresh()
    report["mouse_strip"] = [s0, segs("A"), pps]
    check("mouse_strip_move", abs(segs("A")[0][0] - 2.0) < 0.05 and abs(segs("A")[0][1] - 12.0) < 0.05, "%s -> %s" % (s0, segs("A")))
    # a rectangle dragged from an empty spot over the first three rows selects those layers
    first, third = layers()[0], layers()[2]
    fi, ti = row_item(first["id"]), row_item(third["id"])
    x_free = strip_x + (b.property("viewEnd") - 0.15 - b.property("viewStart")) * pps
    drag(fi, QPointF(x_free, fi.height() / 2), ti, QPointF(x_free - 60, ti.height() / 2))
    refresh()
    picked = [r["name"] for r in layers() if r["selected"]]
    check("mouse_rectangle_select", picked == [r["name"] for r in layers()[:3]], str(picked))
    # a click on an empty spot of the tree side clears the selection
    drag(fi, QPointF(118.0, fi.height() / 2), fi, QPointF(118.0, fi.height() / 2))
    refresh()
    check("mouse_click_empty_clears", not any(r["selected"] for r in layers()), str([r["name"] for r in layers() if r["selected"]]))
    # the tree: D dragged by its name onto B (its middle) becomes B's child
    d_item, b_item = row_item(by_name("D")["id"]), row_item(by_name("B")["id"])
    d_name = find(object_name="olName_%d" % uid("D"))
    press = d_item.mapFromItem(d_name, QPointF(d_name.width() / 2, d_name.height() / 2))
    drag(d_item, press, b_item, QPointF(press.x(), b_item.height() / 2))
    refresh()
    check("mouse_tree_parent", parent_name(S["L"]["D"]) == "B" and tree()[:2] == [("B", 0), ("D", 1)], "%s parent=%s" % (tree(), parent_name(S["L"]["D"])))
    # the ruler: a click sets the time
    ruler = find(object_name="olRuler")
    pt = ruler.mapToScene(QPointF((7.0 - b.property("viewStart")) * pps, 10))
    mouse(ruler.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(ruler.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    refresh()
    check("mouse_ruler_time", abs(b.property("time") - 7.0) < 0.05, str(b.property("time")))
    # the plus: the Timeline's own list of layer kinds, and one of them added
    check("native_add_button", b.property("nativeAddButton") is not None, str(b.property("nativeAddButton")))
    raw = QMetaObject.invokeMethod(root, "addMenuJson", Q_RETURN_ARG("QVariant"))
    entries = json.loads(raw) if isinstance(raw, str) else []
    report["add_menu"] = [(e["id"], e["label"], e["sep"], [x["label"] for x in e.get("sub") or []]) for e in entries]
    null = next((e for e in entries if e["label"].startswith("Null")), None)
    # the order the user asked for; Light and Mesh, and three groups of generators, as lists beside the entry
    tops = [e["label"] for e in entries if not e["sep"]]
    subs = {e["label"]: [x["label"] for x in e["sub"]] for e in entries if e.get("sub")}
    check("add_menu_order", tops == ["Null (Empty Layer)", "Adjustment Layer", "Adjustment Layer (Infinite)", "Node Graph...", "Shapes", "Shape", "Text", "Generator",
                                     "Layer Image", "Utility", "Camera", "3D Asset", "Material", "Light", "Mesh"], str(tops))
    check("add_menu_groups", subs.get("Shape") in (["Constant", "Gradient", "Circle", "Polygon", "Grid", "Noise"],      # Autograph 2027.0
                                              ["Constant", "Gradient", "Mesh Gradient", "Circle", "Polygon", "Grid", "Checkerboard", "Noise"])
          and subs.get("Generator") == ["Cloner", "Shadertoy", "Audio Spectrum Height-Map"]
          and subs.get("Utility") == ["Switch", "Image/Video Reader", "Transform To Vectors", "Transition"]
          and subs.get("Light") == ["Point", "Directional", "Dome Light", "Sun", "Spot"]
          and subs.get("Mesh") == ["Plane", "Cube", "Sphere", "Cylinder", "Cone"] and "More" not in subs, str(subs))
    check("add_menu_icons", all(e["icon"] for e in entries if not e["sep"]) and len({e["id"] for e in entries if not e["sep"]}) == len(tops),
          str([(e["label"], e["icon"][-30:]) for e in entries if not e["sep"] and not e["icon"]]))
    if null is not None:
        n = S["comp"].getNumLayers()
        QMetaObject.invokeMethod(root, "triggerAdd", Q_ARG("QVariant", null["id"]))
        refresh(3)
        check("add_menu_adds_layer", S["comp"].getNumLayers() == n + 1 and len(layers()) == n + 1, "%d -> %d" % (n, S["comp"].getNumLayers()))
    call("toggleKeys", uid("A"))
    call("select", uid("C"), False, False)
    refresh()


def s_extra():
    """Round 3: materials in the tree, Ctrl + drag copies, the source popup's slots, drop area."""
    b, comp, L = backend(), S["comp"], S["L"]
    S["messages"] = []
    mat = Autograph.MaterialLayer()
    comp.addLayer(mat, True)
    mat.setDisplayName("Mat")
    K.append(mat)
    refresh(3)
    # a material has no transform: it takes a place in the tree without being parented
    call("select", uid("Mat"), False, False)
    call("dropLayer", uid("Mat"), uid("A"), "into")
    refresh()
    toast = find(object_name="olToast")
    check("material_in_tree", by_name("Mat")["depth"] == 1 and ("A", 0) in tree() and tree()[tree().index(("A", 0)) + 1][1] == 1
          and (toast is None or "parent" not in str(toast.property("text")).lower()), "%s toast=%s" % (tree(), toast.property("text") if toast else None))
    # and a layer can sit below a material, also only in the Outliner
    call("select", uid("C"), False, False)
    call("dropLayer", uid("C"), uid("Mat"), "into")
    refresh()
    check("layer_below_material", by_name("C")["depth"] == 2 and parent_name(L["C"]) is None, "%s parent=%s" % (tree(), parent_name(L["C"])))
    saved = b.save_project()
    check("tree_places_saved", len(saved.get("organised", {}).get(comp.getUniqueName(), {})) == 2, str(saved.get("organised")))
    call("dropLayer", uid("C"), uid("A"), "into")
    refresh()
    check("back_to_real_parent", parent_name(L["C"]) == "A" and by_name("C")["depth"] == 1, "%s parent=%s" % (tree(), parent_name(L["C"])))
    # Ctrl + drag: the copy lands where it was dropped, the original stays
    n = comp.getNumLayers()
    t0 = tree()
    call("select", uid("C"), False, False)
    call("dropLayerCopy", uid("C"), uid("A"), "before")
    S["after_copy"] = (n, t0)
    report["loading_flag_same_turn"] = S["proj"].loadingSerialization


def s_extra2():
    b, comp, L = backend(), S["comp"], S["L"]
    n, t0 = S["after_copy"]
    report["loading_flag_next_turn"] = S["proj"].loadingSerialization
    refresh(3)
    names = [r["name"] for r in layers()]
    copy = [x for x in names if x.startswith("C") and x != "C"]
    check("ctrl_drag_copies", comp.getNumLayers() == n + 1 and len(copy) == 1 and by_name(copy[0])["depth"] == 0
          and names.index(copy[0]) == names.index("A") - 1 and by_name("C")["depth"] == 1 and by_name(copy[0])["selected"],
          "%s -> %s" % (t0, tree()))
    # the source slot: the Attributes panel's popup works on a layer's source
    info = dict(call("slotInfo", uid("C")))
    cat = dict(call("catalog", "gen", info.get("slotType", "")))
    report["slot_info"] = {k: v for k, v in info.items() if k != "mods"}
    check("source_slot_info", info.get("ok") is True and info.get("canGen") is True and info.get("slotType") == "Image"
          and (cat.get("loading") or len(cat.get("entries", [])) > 5), "%s | %d entries" % (info, len(cat.get("entries", []))))
    call("setGenerator", uid("C"), 0, "Autograph.ConstantGenerator")
    refresh(3)
    gen = L["C"].param("source").getGeneratorEffect(0)
    check("source_set_from_outliner", gen is not None and gen.getDisplayName() == "Constant" and by_name("C")["icon"] != ""
          and len(dict(call("slotInfo", uid("C"))).get("gens", [])) == 1, "%s icon=%s" % (gen.getDisplayName() if gen else None, by_name("C")["icon"]))
    call("setGenerator", uid("C"), 0, "")
    refresh(3)
    check("source_removed", by_name("C")["icon"] == "", by_name("C")["icon"])
    # drops from the Project panel go to the Timeline's own drop handling
    drop = find(object_name="olDrop")
    check("drop_area_loaded", b.property("nativeTimelineItem") is not None and drop is not None and drop.property("item") is not None,
          "item=%s loaded=%s" % (b.property("nativeTimelineItem"), drop.property("item") if drop else None))
    call("select", uid("C"), False, False)
    refresh()


def s_round4():
    """Composition layers (icon, double click, back), Ctrl + drag with children, layer image."""
    b, comp, L = backend(), S["comp"], S["L"]
    lay = lambda name: b._by_uid[uid(name)].layer      # noqa: E731
    sub = Autograph.Layer2D()
    comp.addLayer(sub, True)
    sub.setDisplayName("SubComp")
    sub.param("source").setGeneratorEffect(S["second"].getProjectItem(), 0, True)
    K.append(sub)
    refresh(3)
    row = by_name("SubComp")
    check("composition_layer_icon", row["icon"].endswith("Medias_Types/Composition") and row["compId"] == S["second"].getUniqueName(), str((row["icon"], row["compId"])))
    call("openLayer", row["uid"])
    refresh(3)
    check("double_click_opens", b.property("compName") == "Second" and b.property("canGoBack") is True, b.property("compName"))
    call("goBack")
    refresh(3)
    check("back_button", b.property("compName") == "Main" and b.property("canGoBack") is False, b.property("compName"))
    # Ctrl + drag of a composition layer: the copy shows the composition too
    n = comp.getNumLayers()
    call("select", uid("SubComp"), False, False)
    call("dropLayerCopy", uid("SubComp"), uid("SubComp"), "after")
    S["r4"] = n


def s_round4b():
    b, comp, L = backend(), S["comp"], S["L"]
    refresh(3)
    copies = [r for r in layers() if r["name"].startswith("SubComp") and r["name"] != "SubComp"]
    check("copy_of_composition_layer", comp.getNumLayers() == S["r4"] + 1 and len(copies) == 1
          and copies[0]["compId"] == S["second"].getUniqueName(), str([(r["name"], r.get("compId")) for r in layers()]))
    # Ctrl + drag of a layer with children: the children are copied and hang below the copy
    t = tree()
    at = t.index(("A", 0))
    kids = []
    for name, depth in t[at + 1:]:
        if depth == 0:
            break
        kids.append((name, depth))
    S["r4kids"] = kids
    S["r4n"] = comp.getNumLayers()
    call("select", uid("A"), False, False)
    call("dropLayerCopy", uid("A"), uid("B"), "before")


def s_round4c():
    b, comp, L = backend(), S["comp"], S["L"]
    refresh(3)
    kids = S["r4kids"]
    t = tree()
    copy = next((r for r in layers() if r["name"].startswith("A ") and r["depth"] == 0), None)
    got = []
    if copy is not None:
        at = [r["name"] for r in layers()].index(copy["name"])
        for name, depth in t[at + 1:]:
            if depth == 0:
                break
            got.append((name, depth))
    real = [parent_name(b._by_uid[uid(name)].layer) for name, _ in got if b._by_uid[uid(name)].layer.param("transform") is not None]
    import ap_parent
    report["copy_children_debug"] = {"tree": t, "stack": [x.getDisplayName() for x in comp.getLayers()],
                                     "real": {r["name"]: (parent_name(b._by_uid[r["uid"]].layer) if b._by_uid[r["uid"]].layer.param("transform") is not None else "-")
                                              for r in layers()},
                                     "places": {k: v for k, v in ap_parent.places(comp).items()}, "messages": S.get("messages")}
    check("copy_takes_children", copy is not None and len(kids) > 0 and len(got) == len(kids) and [d for _, d in got] == [d for _, d in kids]
          and comp.getNumLayers() == S["r4n"] + 1 + len(kids) and all(x == copy["name"] for x in real),
          "kids %s copy %s -> %s real parents %s" % (kids, copy["name"] if copy else None, got, real))
    # a layer dropped on a generator button: a Layer Image that points at it
    S["tl"].setSelectedRows([S["tl"].getRow(L["B"])])
    eng = b._slot_engine(uid("C"))
    eng.setLayerImage(uid("C"), 0)
    eng._rows_by_id = {}
    refresh(3)
    gen = L["C"].param("source").getGeneratorEffect(0)
    linked = gen.param("layer").getGeneratorEffect(0) if gen is not None and gen.param("layer") is not None else None
    check("layer_image_reference", gen is not None and gen.getDisplayName() == "Layer Image" and linked is not None
          and linked.getDisplayName() == "B", "%s -> %s" % (gen.getDisplayName() if gen else None, linked.getDisplayName() if linked else None))
    which = gen.param("which").getValues(INV)[0] if gen is not None and gen.param("which") is not None else None
    report["layer_image_which"] = which
    check("layer_image_source_with_effects", which is not None and "effect" in str(which).lower(), str(which))
    # a layer dropped on a transform becomes the parent (the Outliner says which layer it drags)
    import ap_backend
    ap_backend.DRAGGED["layers"] = [L["B"]]
    ap_backend.DRAGGED["time"] = __import__("time").monotonic()
    eng = b._slot_engine(uid("D"))
    eng._rows_by_id[uid("D")].params = [L["D"].param("transform")]
    eng.setLayerImage(uid("D"), 0)
    eng._rows_by_id = {}
    refresh(3)
    check("layer_on_transform_parents", parent_name(L["D"]) == "B", str(parent_name(L["D"])))
    # right-click menu
    menu = [dict(m) for m in call("layerMenu", uid("D"))]
    ids = [m["id"] for m in menu if not m.get("sep")]
    check("layer_menu", all(x in ids for x in ("rename", "duplicate", "remove", "visible", "locked", "unparent", "reveal")), str(ids))
    call("layerAction", uid("D"), "unparent")
    refresh(3)
    check("menu_unparent", parent_name(L["D"]) is None and by_name("D")["depth"] == 0, "%s %s" % (parent_name(L["D"]), by_name("D")["depth"]))
    # visibility keyframes get a row once there are more than the strip's two
    vis = L["B"].param("animatedVisibility")
    n_keys = vis.getCurve(0).getKeyFrameCount()
    vis.setValue(False, 0.5, 0, True)
    vis.setValue(True, 0.75, 0, True)
    refresh(5)
    if not by_name("B")["keysOpen"]:
        call("toggleKeys", uid("B"))
    refresh(2)
    # the keyframes-only view: the flat key rows, "Visible" first
    call("setKeyOnly", True)
    refresh(2)
    keys = [r for r in rows() if r["kind"] == "key" and r["uid"] == uid("B")]
    check("visibility_key_row", by_name("B")["keyed"] is True and len(keys) >= 1 and keys[0]["label"] == "Visible"
          and len(keys[0]["times"]) == n_keys + 2, "%d keys before, rows %s" % (n_keys, [(r["label"], r["times"]) for r in keys]))
    # the parameter tree: the Visible row sits in Blend Mode, unfolded because it has more keys
    # than the strip's two
    call("setKeyOnly", False)
    refresh(2)
    vis_row = param_row("B", "Visible")
    check("visibility_tree_row", vis_row is not None and keys and vis_row["id"] == keys[0]["id"] and len(vis_row["times"]) == n_keys + 2,
          str(vis_row and (vis_row["id"], vis_row["times"], keys and keys[0]["id"])))
    # arrow keys on a layer without children: left closes its key rows, right opens them
    if not by_name("B")["hasKids"]:
        call("select", uid("B"), False, False)
        call("keyNav", "left", False)
        refresh()
        closed = by_name("B")["keysOpen"]
        call("keyNav", "right", False)
        refresh()
        check("arrow_keys_key_rows", closed is False and by_name("B")["keysOpen"] is True, "%s then %s" % (closed, by_name("B")["keysOpen"]))
    if by_name("B")["keysOpen"]:
        call("toggleKeys", uid("B"))     # its parameter tree would push the rows of later steps down
    # Shift-drag: the time it snaps to is published (the strips colour that edge)
    call("setTime", 5.0)
    snap_uid = uid("A")
    call("stripBegin", snap_uid, "move")
    s0 = by_name("A")["segs"][0][0]
    call("stripDrag", (5.0 - s0) + 0.2, 0.4)
    snapped = b.property("snapTime")
    call("stripEnd")
    check("snap_published", abs(snapped - 5.0) < 1e-6 and b.property("snapTime") < -1e8, "%s then %s" % (snapped, b.property("snapTime")))
    call("select", uid("C"), False, False)
    refresh()


def s_switch_drag():
    """A press on a switch and a drag down gives the same switch of the layers
    passed the same value; the other switches stay."""
    ls = layers()[:3]
    names = [r["name"] for r in ls]

    def flags(key):
        return [by_name(n)[key] for n in names]
    call("select", ls[0]["uid"], False, False)       # a single selection: only the drag reaches the others
    refresh()
    for prefix, key in (("olVisible_", "visible"), ("olSolo_", "solo"), ("olLock_", "locked")):
        before = {k: flags(k) for k in ("visible", "solo", "locked")}
        a, c = find(object_name=prefix + str(ls[0]["uid"])), find(object_name=prefix + str(ls[2]["uid"]))
        if a is None or c is None:
            check("switch_drag_" + key, False, "buttons not found")
            continue
        mid = QPointF(a.width() / 2, a.height() / 2)
        drag(a, mid, c, mid)
        refresh()
        after = {k: flags(k) for k in ("visible", "solo", "locked")}
        want = not before[key][0]
        others = all(after[k] == before[k] for k in after if k != key)
        check("switch_drag_" + key, after[key] == [want] * 3 and others, "%s -> %s" % (before, after))
        # and back up: from the third to the first
        drag(c, mid, a, mid)
        refresh()
        back = flags(key)
        check("switch_drag_back_" + key, back == [not want] * 3, "%s" % back)
    # a plain click still switches one
    a = find(object_name="olVisible_" + str(ls[1]["uid"]))
    v0 = flags("visible")
    click(a)
    refresh()
    v1 = flags("visible")
    check("switch_click_one", v1 == [v0[0], not v0[1], v0[2]], "%s -> %s" % (v0, v1))
    click(a)
    refresh()


def _press(item, mods=Qt.NoModifier, release=True):
    """A press (and release) in the middle of an item, with keyboard modifiers."""
    win = item.window()
    pt = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QCoreApplication.sendEvent(win, QMouseEvent(QEvent.MouseButtonPress, pt, QPointF(win.mapToGlobal(pt.toPoint())), Qt.LeftButton, Qt.LeftButton, mods))
    if release:
        QCoreApplication.sendEvent(win, QMouseEvent(QEvent.MouseButtonRelease, pt, QPointF(win.mapToGlobal(pt.toPoint())), Qt.LeftButton, Qt.NoButton, mods))


def s_guide():
    """Alt + click on the eye makes a guide layer, again a normal one; a plain
    click on a guide layer hides it. Ctrl + click takes the layer's children along."""
    call("clearSelection")
    refresh()
    a = layers()[0]          # not A: its visibility is keyframed
    N = a["name"]
    eye = find(object_name="olVisible_%d" % a["uid"])
    g = backend()._by_uid[a["uid"]].layer.param("isGuideLayer")
    K.append(g)
    check("guide_param", g is not None and a.get("guide") is False and a["visible"] is True, "%s %s" % (g, (a.get("guide"), a["visible"])))

    def state(n=N):
        r = by_name(n)
        return (r["visible"], r["guide"])
    _press(eye, Qt.AltModifier)
    refresh()
    s1 = state()
    check("guide_alt_click", s1 == (True, True), str(s1))
    capture("guide.png")
    _press(eye, Qt.AltModifier)
    refresh()
    s2 = state()
    check("guide_alt_click_again", s2 == (True, False), str(s2))
    _press(eye, Qt.AltModifier)
    refresh()
    _press(eye)
    refresh()
    s3 = state()
    check("guide_click_hides", s3 == (False, True), str(s3))
    _press(eye)
    refresh()
    s4 = state()
    check("guide_click_shows_guide_again", s4 == (True, True), str(s4))
    _press(eye)
    refresh()
    _press(eye, Qt.AltModifier)
    refresh()
    s5 = state()
    check("guide_alt_on_hidden_guide_is_normal", s5 == (True, False), str(s5))
    # Ctrl: B and its child D
    kids = [r["name"] for r in layers() if r["depth"] > 0]
    report["guide_tree"] = tree()
    if by_name("D")["depth"] != by_name("B")["depth"] + 1 or [n for n, _ in tree()].index("D") != [n for n, _ in tree()].index("B") + 1:
        check("ctrl_click_children", False, "tree %s" % tree())
        return
    for prefix, key in (("olVisible_", "visible"), ("olSolo_", "solo"), ("olLock_", "locked")):
        btn = find(object_name=prefix + str(uid("B")))
        b0 = (by_name("B")[key], by_name("D")[key], by_name(N)[key])
        _press(btn, Qt.ControlModifier)
        refresh()
        b1 = (by_name("B")[key], by_name("D")[key], by_name(N)[key])
        check("ctrl_click_children_" + key, b1 == (not b0[0], not b0[0], b0[2]), "%s -> %s" % (b0, b1))
        _press(btn, Qt.ControlModifier)
        refresh()
        # without Ctrl: the child stays
        _press(btn)
        refresh()
        b2 = (by_name("B")[key], by_name("D")[key])
        check("click_leaves_children_" + key, b2 == (not b0[0], b0[1]), "%s -> %s" % (b0, b2))
        _press(btn)
        refresh()
    # Alt + Ctrl: guide for the children too
    btn = find(object_name="olVisible_%d" % uid("B"))
    _press(btn, Qt.ControlModifier | Qt.AltModifier)
    refresh()
    gg = (state("B"), state("D"))
    check("ctrl_alt_guide_children", gg == ((True, True), (True, True)), str(gg))
    _press(btn, Qt.ControlModifier | Qt.AltModifier)
    refresh()


def _secs():
    return [x["id"] for x in backend().property("sections")]


def _shdr(sid):
    return find(object_name="olHeader_" + sid)


def s_sections1():
    """The titles above the rows (Keys, Tree, Source, Switches) reorder the rows'
    sections; a right click hides and shows them in a list that stays open."""
    check("sections_default", _secs() == ["keys", "tree", "source", "settings", "switches"], str(_secs()))
    first = layers()[0]
    eye = find(object_name="olVisible_%d" % first["uid"])
    name = find(object_name="olName_%d" % first["uid"])
    x0 = (eye.mapToScene(QPointF(0, 0)).x(), name.mapToScene(QPointF(0, 0)).x())
    sw, k = _shdr("switches"), _shdr("keys")
    check("section_titles", all(_shdr(i) is not None for i in _secs()), "title items")
    # Switches dragged to the very left
    drag(sw, QPointF(sw.width() / 2, sw.height() / 2), k, QPointF(2, k.height() / 2))
    eye = find(object_name="olVisible_%d" % first["uid"])
    name = find(object_name="olName_%d" % first["uid"])
    x1 = (eye.mapToScene(QPointF(0, 0)).x(), name.mapToScene(QPointF(0, 0)).x())
    check("section_drag_reorders", _secs() == ["switches", "keys", "tree", "source", "settings"] and x1[0] < x0[0] and x1[1] > x0[1] + 50,
          "%s eye/name x %s -> %s" % (_secs(), x0, x1))
    # the switch still works where it is now
    v0 = by_name(first["name"])["visible"]
    click(eye)
    refresh()
    check("section_moved_switch_works", by_name(first["name"])["visible"] == (not v0), str(by_name(first["name"])["visible"]))
    click(eye)
    refresh()
    capture("06_sections_moved.png")
    t = _shdr("tree")
    pt = t.mapToScene(QPointF(t.width() / 2, t.height() / 2))
    mouse(t.window(), QEvent.MouseButtonPress, pt, Qt.RightButton, Qt.RightButton)
    mouse(t.window(), QEvent.MouseButtonRelease, pt, Qt.RightButton, Qt.NoButton)
    menu = [(e["id"], e["checked"], e["off"]) for e in call("sectionMenu")]
    check("section_menu", menu == [("switches", True, False), ("keys", True, False), ("tree", True, True), ("source", True, False), ("settings", True, False)], str(menu))


def _sec_click(sid):
    e = find(object_name="olMenu_" + sid)
    if e is None:
        return False
    click(e)
    return True


def s_sections2():
    ok = _sec_click("keys")
    check("section_menu_hides", ok and _secs() == ["switches", "tree", "source", "settings"], "%s %s" % (ok, _secs()))


def s_sections3():
    ok = _sec_click("source")
    first = layers()[0]
    src = find(object_name="olSource_%d" % first["uid"])
    check("section_menu_stays_open", ok and _secs() == ["switches", "tree", "settings"] and (src is None or not src.isVisible()), "%s %s" % (ok, _secs()))
    capture("07_sections_hidden.png")
    saved = backend().save_state()
    check("sections_saved", [e[0] for e in saved.get("sections", []) if e[1]] == ["switches", "tree", "settings"], str(saved.get("sections")))
    # Settings resized: the opacity box takes the width
    box = find(object_name="olOpacity_%d" % first["uid"])
    w0 = box.width()
    call("setSectionWidth", "settings", 258.0)
    w1 = box.width()
    call("moveSection", "settings", 0)       # to the left, where the narrow test panel shows its right edge
    sh = _shdr("settings")
    edge = QPointF(sh.width() - 1, sh.height() / 2)
    drag(sh, edge, sh, QPointF(sh.width() - 61, sh.height() / 2))
    w2 = box.width()
    u = find(object_name=ROOT_NAME).property("u")
    check("settings_resize_sizes_opacity", abs((w1 - w0) - 100 * u) < 2 and abs((w1 - w2) - 60) < 3, "box %s -> %s -> %s (u %s)" % (w0, w1, w2, u))
    capture("08_settings_wide.png")
    # right of the tree, the section is resized at its LEFT edge, which follows the mouse
    backend().load_state({"sections": [["keys", True], ["tree", True], ["source", True], ["settings", True], ["switches", True]], "sectionWidths": {}})
    refresh()
    sh = _shdr("settings")
    x0, wb0 = sh.mapToScene(QPointF(0, 0)).x(), find(object_name="olOpacity_%d" % first["uid"]).width()
    drag(sh, QPointF(1, sh.height() / 2), sh, QPointF(41, sh.height() / 2))
    sh = _shdr("settings")
    x1, wb1 = sh.mapToScene(QPointF(0, 0)).x(), find(object_name="olOpacity_%d" % first["uid"]).width()
    check("settings_left_edge_follows_mouse", abs((x1 - x0) - 40) < 3 and abs((wb0 - wb1) - 40) < 3, "x %s -> %s, box %s -> %s" % (x0, x1, wb0, wb1))
    # dragged far to the left: it grows only as far as the tree can give room, and stays under the mouse's side
    sh = _shdr("settings")
    drag(sh, QPointF(1, sh.height() / 2), sh, QPointF(-400, sh.height() / 2))
    tr = _shdr("tree")
    check("settings_resize_keeps_tree", tr.width() >= 59, "tree %s wide" % tr.width())
    call("setSectionWidth", "settings", 158.0)
    # a layout saved before Settings existed: it appears right behind Source
    backend().load_state({"sections": [["switches", True], ["keys", True], ["tree", True], ["source", True]]})
    check("sections_old_layout_gets_settings", _secs() == ["switches", "keys", "tree", "source", "settings"], str(_secs()))
    for child in find(object_name=ROOT_NAME).findChildren(QObject):
        if child.objectName() == "olListPopup":
            QMetaObject.invokeMethod(child, "close")
    backend().load_state(dict(saved, sections=[["keys", True], ["tree", True], ["source", True], ["settings", True], ["switches", True]], sectionWidths={}))
    refresh()
    check("sections_loaded", _secs() == ["keys", "tree", "source", "settings", "switches"], str(_secs()))


def s_ext_drop_end():
    """Something dropped from the Project panel below the last row goes to the end
    of the rows = the bottom of the stack (it stayed on top). The Timeline's part of the drop
    is played by addLayer."""
    set_comp(S["comp"])
    refresh()
    call("externalDropBegin")
    layer = Autograph.Layer2D()
    S["comp"].addLayer(layer, True)
    layer.setDisplayName("DroppedLast")
    K.append(layer)
    call("externalDropEnd", -1, "end")
    refresh(3)
    names = [r["name"] for r in layers()]
    bottom = S["comp"].getLayerAtIndex(0).getDisplayName()
    check("external_drop_at_end", names[-1] == "DroppedLast" and bottom == "DroppedLast" and by_name("DroppedLast")["depth"] == 0,
          "rows end %s, stack bottom %s" % (names[-3:], bottom))


def s_scroll1():
    """Auto-scroll: many layers, then a switch drag held at the lower edge of the list."""
    set_comp(S["comp"])
    for i in range(45):
        layer = Autograph.Layer2D()
        S["comp"].addLayer(layer, True)
        layer.setDisplayName("Fill%02d" % i)
        K.append(layer)
    refresh(3)


def _list():
    return find(object_name="olList")


def s_scroll2():
    lst = _list()
    first = layers()[0]
    S["scroll_names"] = [r["name"] for r in layers()]
    S["scroll_y0"] = lst.property("contentY")
    report["scroll_list"] = [lst.height(), lst.property("contentHeight"), len(layers())]
    eye = find(object_name="olVisible_%d" % first["uid"])
    win = eye.window()
    p0 = eye.mapToScene(QPointF(eye.width() / 2, eye.height() / 2))
    p1 = QPointF(p0.x(), lst.mapToScene(QPointF(0, lst.height() - 4)).y())
    S["scroll_pt"] = p1
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.3, 0.7, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)


def s_scroll3():
    lst = _list()
    wait_for(lambda: lst.property("contentY") > S["scroll_y0"] + 5)
    y1 = lst.property("contentY")
    mouse(lst.window(), QEvent.MouseButtonRelease, S["scroll_pt"], Qt.LeftButton, Qt.NoButton)
    refresh()
    hidden = [r["name"] for r in layers() if r["visible"] is False]
    fit = int(lst.height() / max(1.0, lst.property("contentHeight") / max(1, len(layers()))))
    check("scroll_overflow", lst.property("contentHeight") > lst.height() + 100, str(report["scroll_list"]))
    # (how far it gets in the time of this step depends on how fast Autograph hides the layers
    # passed: 2027.1 is slower at that than 2027.0, so only that it scrolls is asked)
    check("switch_drag_scrolls", y1 > S["scroll_y0"] + 5, "contentY %s -> %s" % (S["scroll_y0"], y1))
    check("switch_drag_reaches_scrolled_rows", len(hidden) > fit + 2 and hidden == S["scroll_names"][:len(hidden)],
          "%d hidden, %d fit in the list; %s" % (len(hidden), fit, hidden[-3:]))
    for r in layers():
        if r["visible"] is False:
            call("toggleFlag", r["uid"], "visible")
    lst.setProperty("contentY", lst.property("originY"))
    refresh()


def s_scroll4():
    """A layer dragged by its name to the lower edge: the list scrolls."""
    lst = _list()
    first = layers()[0]
    S["scroll_first"] = first["name"]
    S["scroll_y0"] = lst.property("contentY")
    name = find(object_name="olName_%d" % first["uid"])
    win = name.window()
    p0 = name.mapToScene(QPointF(name.width() / 2, name.height() / 2))
    p1 = QPointF(p0.x(), lst.mapToScene(QPointF(0, lst.height() - 4)).y())
    S["scroll_pt"] = p1
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.1, 0.3, 0.7, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)


def s_scroll5():
    lst = _list()
    wait_for(lambda: lst.property("contentY") > S["scroll_y0"] + 50)
    y1 = lst.property("contentY")
    root = find(object_name=ROOT_NAME)
    mark = (root.property("dropWhere"), root.property("dragging"))
    mouse(lst.window(), QEvent.MouseButtonRelease, S["scroll_pt"], Qt.LeftButton, Qt.NoButton)
    refresh(3)
    names = [r["name"] for r in layers()]
    at = names.index(S["scroll_first"]) if S["scroll_first"] in names else -1
    check("layer_drag_scrolls", y1 > S["scroll_y0"] + 50 and mark[1] is True, "contentY %s -> %s, %s" % (S["scroll_y0"], y1, mark))
    check("layer_drag_drops_far_down", at > 12, "%s is now row %d of %d" % (S["scroll_first"], at, len(names)))


def shown(object_name):
    for it in all_items():
        if it.objectName() == object_name and it.isVisible():
            return it
    return None


def click(item, button=Qt.LeftButton):
    win = item.window()
    pt = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    mouse(win, QEvent.MouseButtonPress, pt, button, button)
    mouse(win, QEvent.MouseButtonRelease, pt, button, Qt.NoButton)


def qml(fn, *args):
    """Call a function of the panel's root item; JSON answers are decoded."""
    root = find(object_name=ROOT_NAME)
    raw = QMetaObject.invokeMethod(root, fn, Q_RETURN_ARG("QVariant"), *[Q_ARG("QVariant", a) for a in args])
    try:
        return json.loads(raw) if isinstance(raw, str) and raw[:1] in "[{" else raw
    except ValueError:
        return raw


def sub_of(entries, label):
    return next((e.get("sub") or [] for e in entries if e["label"] == label), [])


def entry_of(entries, group, label):
    return next((x for x in sub_of(entries, group) if x["label"] == label and not x["sep"]), None)


def s_layer_menu():
    """The layer menu: the Timeline's own commands in the Outliner's order, read and run through
    the Timeline's menu while that panel is hidden."""
    target = next(r for r in layers() if not r.get("compId") and r["name"] != "C")
    name = target["name"]
    S["menu_layer"] = name
    call("select", uid("C"), False, False)
    entries = qml("layerMenuJson", uid(name))
    report["layer_menu"] = [(e["id"], e["label"], [x["label"] for x in e.get("sub") or []]) for e in entries]
    tops = [e["label"] for e in entries if not e["sep"]]
    # (Markers: a list of Autograph 2027.1, which the Outliner passes on as it is)
    check("layer_menu_order", [t for t in tops if t != "Markers"] == ["Edit", "Sub-Composition From Selection", "Actions", "Switches", "Timeline", "Toggles",
                                                                     "Filter", "Supersampling", "Retiming", "Motion-Blur", "Mode", "Add Tracker",
                                                                     "Save as Layer Preset…", "Rename"]
          and (S["v2027_1"] is False or tops.index("Markers") == tops.index("Add Tracker") + 1), str(tops))
    labels = lambda g: [x["label"] for x in sub_of(entries, g) if not x["sep"]]     # noqa: E731
    check("layer_menu_edit", labels("Edit") == ["Copy", "Paste", "Paste (Shared)", "Duplicate", "Duplicate (Shared)", "Unshare", "Reset To Default", "Remove"]
          and entry_of(entries, "Edit", "Remove")["id"] == "remove", str(sub_of(entries, "Edit")))
    check("layer_menu_actions", labels("Actions")[:9] == ["Reset Time Offset", "Move Layer(s) Up", "Move Layer(s) Down", "Reverse Layers", "Layer Group From Selection",
                                                         "Remove Mask", "Create Mask From Active Layer", "Parent To Active Layer", "Follow Active Tracker"], str(labels("Actions")))
    check("layer_menu_switches", labels("Switches") == ["Toggle Source Modifiers", "Adjustment Layer", "Preserve Underlying Transparency", "Blend Pass-Through Sub-Comp",
                                                        "Enable Mask", "Invert Mask", "Use Mask Bounding Box", "Transform Mask", "Transform Before Modifiers",
                                                        "Orient Along Trajectory", "3D Vector Material", "Guide Layer"], str(labels("Switches")))
    # the layer's own toggles: checked when on, done by the Outliner
    tog = sub_of(entries, "Toggles")
    check("layer_menu_toggles", [x["label"] for x in tog] == ["Visibility", "Solo Layer", "Lock Layer", "Toggle 3D"]
          and [x["id"] for x in tog] == ["visible", "solo", "locked", "threeD"] and [bool(x["checked"]) for x in tog] == [True, False, False, False],
          str([(x["id"], x["label"], x["checked"]) for x in tog]))
    call("layerAction", uid(name), "solo")
    refresh()
    solo = entry_of(qml("layerMenuJson", uid(name)), "Toggles", "Solo Layer")
    check("layer_menu_toggle_runs", solo["checked"] is True and by_name(name)["solo"] is True, "%s row solo %s" % (solo, by_name(name).get("solo")))
    call("layerAction", uid(name), "solo")
    refresh()
    check("layer_menu_timeline", labels("Timeline") == ["Split Layer", "Set In Point", "Set Out Point", "Move In Point to Playhead", "Move Out Point to Playhead",
                                                        "Show in Timeline"], str(labels("Timeline")))
    filt, mode = sub_of(entries, "Filter"), sub_of(entries, "Mode")
    check("layer_menu_lists", len(filt) >= 30 and sum(1 for x in filt if x.get("checked")) == 1 and len(labels("Supersampling")) == 5
          and sum(1 for x in mode if x.get("checked")) == 1 and any(x["sep"] and x["label"] for x in mode)
          and len(labels("Retiming")) >= 4 and len(labels("Motion-Blur")) == 3 and len(labels("Add Tracker")) == 2 and not sub_of(entries, "More"),
          "filter %d, mode %d, more %s" % (len(filt), len(mode), [x["label"] for x in sub_of(entries, "More")]))
    check("layer_menu_icons", all(e["icon"] for e in entries if not e["sep"]), str([e["label"] for e in entries if not e["sep"] and not e["icon"]]))
    sel = [r["name"] for r in layers() if r["selected"]]
    check("layer_menu_selects_its_layer", sel == [name] and str(qml("nativeMenuState")).startswith("ready idle"), "%s %s" % (sel, qml("nativeMenuState")))
    # a switch of Autograph's menu
    guide = entry_of(entries, "Switches", "Guide Layer")
    qml("nativeAct", True, guide["id"])
    now = entry_of(qml("layerMenuJson", uid(name)), "Switches", "Guide Layer")
    check("layer_menu_switch", guide["checked"] is False and now["checked"] is True, "%s -> %s" % (guide, now))
    qml("nativeAct", True, now["id"])
    # one of a set: the blend mode
    add = entry_of(entries, "Mode", "Add")
    qml("nativeAct", True, add["id"])
    refresh()
    mode = [x["label"] for x in sub_of(qml("layerMenuJson", uid(name)), "Mode") if x.get("checked")]
    check("layer_menu_mode", mode == ["Add"] and by_name(name)["blend"] == "Add", "%s row %s" % (mode, by_name(name).get("blend")))
    qml("nativeAct", True, entry_of(entries, "Mode", "Normal")["id"])
    refresh()
    check("layer_menu_mode_back", by_name(name)["blend"] == "Normal" and "does not offer" not in str(qml("nativeMenuState")),
          "%s %s" % (by_name(name)["blend"], qml("nativeMenuState")))
    # a command: duplicate. Its layer arrives a turn later (Autograph loads it like a paste,
    # and the Outliner does not poll while that goes on), so each command has a step of its own.
    S["menu_n"] = len(layers())
    qml("nativeAct", True, entry_of(entries, "Edit", "Duplicate")["id"])


def s_layer_menu_copy():
    refresh(3)
    name = S["menu_layer"]
    S["menu_n1"] = len(layers())
    call("select", uid(name), False, False)
    qml("nativeAct", True, entry_of(qml("layerMenuJson", uid(name)), "Edit", "Copy")["id"])


def s_layer_menu_paste():
    # Paste of the empty space's menu
    empty = qml("emptyMenuJson")
    paste = next((e for e in empty if str(e["id"]).startswith("n:")), None)
    check("empty_menu_paste", [e["label"] for e in empty][:2] == ["Add Layer…", "Paste"] and paste is not None and not paste.get("off")
          and [e["id"] for e in empty][2:] == ["", "all", "none", "fit"], str(empty))
    if paste is not None:
        qml("nativeAct", False, paste["id"])


def s_layer_menu_done():
    refresh(3)
    n, n1 = S["menu_n"], S["menu_n1"]
    check("layer_menu_commands", n1 == n + 1 and len(layers()) == n + 2 and str(qml("nativeMenuState")).startswith("ready idle"),
          "%d -> %d -> %d layers; %s" % (n, n1, len(layers()), qml("nativeMenuState")))
    # a real right click on the layer's name
    call("select", uid("C"), False, False)
    refresh()
    click(find(object_name="olName_%d" % uid(S["menu_layer"])), Qt.RightButton)


def s_layer_menu_click():
    group = shown("olMenu_sub:switches")
    S["layer_menu_open"] = group is not None and shown("olMenu_sub:edit") is not None and shown("olMenu_rename") is not None
    if group is not None:
        click(group)


def s_layer_menu_side():
    cap = S["proj"].screenCaptureMainWindow()
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, "05_layer_menu_window.png"))
    name = S["menu_layer"]
    names = [x.objectName() for x in all_items() if x.objectName().startswith("olSub_") and x.objectName().endswith("|guideLayer") and x.isVisible()]
    check("layer_menu_side_list", S["layer_menu_open"] and len(names) == 1, "menu %s, entries %s" % (S["layer_menu_open"], names))
    if names:
        click(shown(names[0]))
    now = entry_of(qml("layerMenuJson", uid(name)), "Switches", "Guide Layer")
    check("layer_menu_click_runs", bool(names) and now["checked"] is True and shown("olMenu_sub:switches") is None,
          "guide layer %s, menu still open %s" % (now, shown("olMenu_sub:switches") is not None))
    if now["checked"]:
        qml("nativeAct", True, now["id"])
    call("select", uid("C"), False, False)
    refresh()


def s_link_and_drop():
    """The viewer link survives junk from the workspace file; a source dropped on a layer's
    source input replaces the source of every selected layer."""
    import sys
    b = backend()
    keep = b.save_state()
    b.load_state({"split": keep.get("split", 0.36), "link": chr(0) * 8 + chr(4) + chr(0) * 7})    # what Autograph made of ""
    junk = b.property("link")
    b.setLink("")
    saved = b.save_state()
    b.load_state({"split": keep.get("split", 0.36), "link": "Viewer 1"})
    named = b.property("link")
    b.load_state(keep)
    check("viewer_link_no_junk", junk == "" and "link" not in saved and named == "Viewer 1" and "composition" in b.save_project(),
          "junk -> %r, saved %s, named %r" % (junk, saved, named))
    # the source input is found under a drag
    probe = {n: qml("sourceSlotProbe", uid(n)) for n in ("A", "B")}
    check("source_input_found", probe == {"A": uid("A"), "B": uid("B")} and qml("sourceSlotAt", 2.0, 2.0) == -1, "%s, corner %s" % (probe, qml("sourceSlotAt", 2.0, 2.0)))
    # a composition dropped on the input of one of two selected layers: both get it; a third does not
    item = next(i for i in S["proj"].getAllProjectItems() if i.getDisplayName() == "Second")
    K.append(item)
    b._dragged_items = lambda text: [item]

    def source_of(n):
        layer = next(L for L in S["comp"].getLayers() if L.getDisplayName() == n)
        g = layer.param("source").getGeneratorEffect(0)
        K.extend([layer, g])
        it = g.getProjectItem() if g is not None else None
        return it.getDisplayName() if it is not None else None
    before = {n: source_of(n) for n in ("A", "B", "C")}
    call("select", uid("A"), False, False)
    call("select", uid("B"), True, False)
    n = call("dropSourceOn", uid("B"), "")
    refresh()
    after = {n2: source_of(n2) for n2 in ("A", "B", "C")}
    kept = sorted(r["name"] for r in layers() if r["selected"])
    check("source_drop_on_selection", n == 2 and after["A"] == "Second" and after["B"] == "Second" and after["C"] == before["C"] and kept == ["A", "B"],
          "%s layers; %s -> %s; selected afterwards %s" % (n, before, after, kept))
    # on a layer that is not selected: only that one
    call("select", uid("A"), False, False)
    n = call("dropSourceOn", uid("C"), "")
    refresh()
    report["source_drop_selection_after"] = [r["name"] for r in layers() if r["selected"]]
    check("source_drop_on_one", n == 1 and source_of("C") == "Second" and source_of("A") == "Second",
          "%s layers, C shows %s, selected %s" % (n, source_of("C"), report["source_drop_selection_after"]))
    # a composition cannot be put into itself
    main = next(i for i in S["proj"].getAllProjectItems() if i.getDisplayName() == "Main")
    K.append(main)
    b._dragged_items = lambda text: [main]
    msgs = []
    b.message.connect(msgs.append)
    n = call("dropSourceOn", uid("C"), "")
    check("source_drop_not_into_itself", n == 0 and len(msgs) == 1 and source_of("C") == "Second", "%s %s" % (n, msgs))
    del b._dragged_items
    report["sp_names_for_drag"] = sys.modules["sp_backend"].names_for_drag("AAAAAQAAAAAAAAAB")
    call("select", uid("C"), False, False)
    refresh()


def s_add_open():
    """The plus with real clicks: the list, the list beside "Shape", "Constant" in it."""
    S["add_n"] = len(layers())
    S["add_names"] = [r["name"] for r in layers()]
    click(find(object_name="olAdd"))


def s_add_group():
    group = shown("olMenu_sub:Shape")
    S["add_open"] = group is not None and shown("olMenu_sub:newLightMenu") is not None
    if group is not None:
        click(group)


def s_add_pick():
    cap = S["proj"].screenCaptureMainWindow()
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, "04_add_menu_window.png"))
    root = find(object_name=ROOT_NAME)
    entries = json.loads(QMetaObject.invokeMethod(root, "addMenuJson", Q_RETURN_ARG("QVariant")))
    shape = next((e for e in entries if e["label"] == "Shape"), {"sub": []})
    const = next((x for x in shape["sub"] if x["label"] == "Constant"), None)
    item = shown("olSub_%s" % const["id"]) if const is not None else None
    check("add_menu_side_list", S["add_open"] and item is not None, "list %s, Constant in the side list %s" % (S["add_open"], item is not None))
    if item is not None:
        click(item)


def s_add_done():
    refresh(3)
    new = [r["name"] for r in layers() if r["name"] not in S["add_names"]]
    check("add_menu_click_adds_layer", len(layers()) == S["add_n"] + 1 and len(new) == 1 and shown("olMenu_sub:Shape") is None,
          "%d -> %d layers, new %s, list still open %s" % (S["add_n"], len(layers()), new, shown("olMenu_sub:Shape") is not None))
    call("select", uid("C"), False, False)
    refresh()


def s_add_keys_open():
    """The same with the keyboard: arrows to "Shape", Right into its list, Enter on the first
    entry there (Constant)."""
    S["add_n"] = len(layers())
    S["add_names"] = [r["name"] for r in layers()]
    click(find(object_name="olAdd"))


def s_add_keys():
    root = find(object_name=ROOT_NAME)
    win = root.window()
    entries = [e for e in json.loads(QMetaObject.invokeMethod(root, "addMenuJson", Q_RETURN_ARG("QVariant"))) if not e.get("sep")]
    at = next((i for i, e in enumerate(entries) if e["label"] == "Shape"), -1)
    S["keys_open"] = shown("olMenu_sub:Shape") is not None and at >= 0
    for _ in range(at + 1):
        press_key(win, Qt.Key_Down)
    press_key(win, Qt.Key_Right)
    for _ in range(20):
        QCoreApplication.processEvents()
    const = next((x for x in entries[at]["sub"] if x["label"] == "Constant"), None) if at >= 0 else None
    S["keys_side"] = const is not None and shown("olSub_%s" % const["id"]) is not None
    press_key(win, Qt.Key_Return)


def s_add_keys_done():
    refresh(3)
    new = [r["name"] for r in layers() if r["name"] not in S["add_names"]]
    check("add_menu_keys", S.get("keys_open") and S.get("keys_side") and len(new) == 1 and "Constant" in new[0] and shown("olMenu_sub:Shape") is None,
          "list open %s, side list after Right %s, new layers %s, list still open %s (%s)" % (
              S.get("keys_open"), S.get("keys_side"), new, shown("olMenu_sub:Shape") is not None, report.get("key_path")))
    # Escape closes a list that nothing was chosen from
    click(find(object_name="olAdd"))
    for _ in range(20):
        QCoreApplication.processEvents()
    was = shown("olMenu_sub:Shape") is not None
    press_key(find(object_name=ROOT_NAME).window(), Qt.Key_Escape)
    wait_for(lambda: shown("olMenu_sub:Shape") is None, 2.0)
    check("menu_escape_closes", was and shown("olMenu_sub:Shape") is None and len(layers()) == S["add_n"] + len(new),
          "open %s, still open after Escape %s, layers %d (expected %d)" % (
              was, shown("olMenu_sub:Shape") is not None, len(layers()), S["add_n"] + len(new)))
    call("select", uid("C"), False, False)
    refresh()


def s_group():
    """Alt + G (a real key press): the selected layers go below a new null, which is selected.
    The key comes from ap_shortcuts and can be bound to another one."""
    import ap_shortcuts
    root = find(object_name=ROOT_NAME)
    b = backend()
    before = tree()
    names = [n for n, depth in before if depth == 0][:2]
    if len(names) < 2:
        check("group_under_null", False, str(before))
        return
    call("select", uid(names[0]), False, False)
    call("select", uid(names[1]), True, False)
    refresh()
    n = S["comp"].getNumLayers()
    QMetaObject.invokeMethod(root, "focusList")
    alt = Qt.AltModifier.value if hasattr(Qt.AltModifier, "value") else int(Qt.AltModifier)
    bound = b.shortcutAction(Qt.Key_G.value if hasattr(Qt.Key_G, "value") else int(Qt.Key_G), alt)
    press_key(root.window(), Qt.Key_G, Qt.AltModifier)
    refresh(3)
    after = tree()
    sel = [r["name"] for r in layers() if r["selected"]]
    at = next((i for i, (name, depth) in enumerate(after) if name == "Null"), -1)
    kids = [name for name, depth in after[at + 1:at + 3]] if at >= 0 else []
    depths = [depth for name, depth in after[at + 1:at + 3]] if at >= 0 else []
    check("group_under_null", bound == "outliner.groupUnderNull" and S["comp"].getNumLayers() == n + 1 and sel == ["Null"]
          and at == [nm for nm, _ in before].index(names[0]) and kids[0] == names[0] and names[1] in [nm for nm, dp in after if dp == 1]
          and depths[0] == 1 and after[at][1] == 0,
          "key bound to %r, %d -> %d layers, selected %s, tree %s" % (bound, n, S["comp"].getNumLayers(), sel, after))
    # another key from the user's file; "" switches the shortcut off
    old = ap_shortcuts.FILE
    ap_shortcuts.FILE = os.path.join(OUT, "shortcuts_test.json")
    try:
        with open(ap_shortcuts.FILE, "w", encoding="utf-8") as f:
            json.dump({"outliner.groupUnderNull": "Ctrl+Shift+N"}, f)
        g = Qt.Key_G.value if hasattr(Qt.Key_G, "value") else int(Qt.Key_G)
        nkey = Qt.Key_N.value if hasattr(Qt.Key_N, "value") else int(Qt.Key_N)
        mods = (Qt.ControlModifier | Qt.ShiftModifier)
        mods = mods.value if hasattr(mods, "value") else int(mods)
        rebound = (b.shortcutAction(g, alt), b.shortcutAction(nkey, mods), ap_shortcuts.key_of("outliner.groupUnderNull"))
    finally:
        ap_shortcuts.FILE = old
    check("shortcut_rebinds", rebound == ("", "outliner.groupUnderNull", "Ctrl+Shift+N")
          and b.shortcutAction(g, alt) == "outliner.groupUnderNull", str(rebound))


def s_cap_final():
    capture("02_parented.png")
    panel().maximized = False


def s_cap_docked():
    report["poll_after_tree"] = dict(call("pollStats", False))
    root = find(object_name=ROOT_NAME)
    root.setProperty("debugWidth", 0)
    report["docked_size"] = [root.width(), root.height()]
    capture("03_docked.png")


def s_finish():
    root = find(object_name=ROOT_NAME)
    for child in (root.findChildren(QObject) if root is not None else []):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith("Popup"):
            QMetaObject.invokeMethod(child, "close")
    # the plugin's QML warnings of this run, read before another run can replace the log
    try:
        with open(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Maxon", "Autograph.log"), encoding="utf-8", errors="replace") as f:
            report["qml_warnings"] = [ln.strip()[:300] for ln in f if "autograph_4d/qml" in ln][:40]
    except OSError as e:
        report["qml_warnings"] = ["log not read: %s" % e]
    # and what the Outliner logged (a failure it caught and went on from)
    try:
        with open(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Maxon", "Autograph-autograph_4d.log"), encoding="utf-8", errors="replace") as f:
            report["outliner_log"] = [ln.rstrip()[:300] for ln in f if "outliner:" in ln][:40]
    except OSError as e:
        report["outliner_log"] = ["log not read: %s" % e]
    report["finished"] = True
    flush()
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(5000, s_scene), (500, s_open), (800, s_entry), (300, s_escape), (2000, s_maximize),
         (800, s_basic), (400, s_select), (400, s_parent), (500, s_reset_parent), (800, s_cap_reset_parent), (300, s_reset_parent2), (500, s_mixed1), (3000, s_mixed2), (2000, s_mixed3), (2000, s_mixed4), (3000, s_mixed5), (400, s_strips), (800, s_keys), (700, s_cap_keys), (400, s_curves1), (1200, s_curves2), (600, s_curves3), (500, s_ptree1), (800, s_ptree2), (400, s_ptree3),
         (500, s_multi1), (600, s_multi2), (500, s_multi3), (500, s_box1), (500, s_box2), (800, s_box3), (600, s_box4), (600, s_box5), (500, s_multi_done),
         (400, s_link), (500, s_mouse), (500, s_switch_drag), (500, s_guide), (500, s_extra), (700, s_extra2), (500, s_round4), (700, s_round4b), (700, s_round4c), (500, s_link_and_drop), (600, s_layer_menu), (800, s_layer_menu_copy), (600, s_layer_menu_paste), (800, s_layer_menu_done), (700, s_layer_menu_click), (800, s_layer_menu_side), (500, s_add_open), (600, s_add_group), (700, s_add_pick), (700, s_add_done), (500, s_add_keys_open), (700, s_add_keys), (800, s_add_keys_done), (600, s_group), (700, s_cap_final), (500, s_sections1), (700, s_sections2), (700, s_sections3), (500, s_ext_drop_end), (500, s_scroll1), (800, s_scroll2), (1500, s_scroll3), (600, s_scroll4), (1500, s_scroll5), (1200, s_cap_docked), (400, s_finish)]


# AG_SKIP: names of steps to leave out, comma separated (to bisect a crash)
_skip = [x for x in os.environ.get("AG_SKIP", "").split(",") if x]
if _skip:
    STEPS = [(d, f) for d, f in STEPS if not any(f.__name__.startswith(x) for x in _skip)]
# AG_UNTIL: the name of the last step to run before the end (to look at one part of the test)
_until = os.environ.get("AG_UNTIL", "")
if _until in [f.__name__ for _d, f in STEPS]:
    STEPS = STEPS[:[f.__name__ for _d, f in STEPS].index(_until) + 1] + [STEPS[-1]]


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
