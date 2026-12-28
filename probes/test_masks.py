"""End-to-end check of the mask box (the list in the Attributes panel's Mask tab), run inside
Autograph with --exe_script.

Scene: a red layer over a blue one, and two white layers A (0.2 to 0.6 of the frame's width) and B
(0.4 to 0.8). Layers and a composition are dropped on the box (synthetic drop events with the data
that the Outliner and the Sources panel put into their drags), the masks are switched, given
another mode and channel, dragged into another order and removed, partly with real mouse events.
Every result is checked three times: what the box shows, what the project holds (through the
API), and what the viewer shows: how much of the red layer there is in five places of a capture.
Screenshots and report.json go to probes/out/masks.
"""
import json
import os
import shutil
import time
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QMimeData, QPointF, Qt, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QGuiApplication, QImage, QKeyEvent, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or ".", "masks")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
INV = Autograph.KeyFrame.InvalidTime

report = {"steps": [], "errors": [], "checks": {}, "zones": {}, "finished": False,
          "part": {k: os.environ[k] for k in ("AG_UNTIL", "AG_FROM") if os.environ.get(k)}}
K = []
S = {}
ROOTS = {"Attributes": "attributesPanelRoot", "Sources": "sourcesRoot"}
# Not on the middle line: the viewer draws the selected layer's handles there.
PLACES = (("out", .08, .12), ("A", .3, .42), ("AB", .5, .42), ("B", .7, .42), ("right", .93, .42))


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": detail}
    if not ok:
        report["errors"].append("CHECK FAILED %s: %s" % (name, detail))
    flush()


def all_items():
    out = []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        stack = [root] if root is not None else []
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
    spare = None
    for it in all_items():
        if object_name is not None and it.objectName() == object_name:
            # an item of rows that were just rebuilt can still be there for a moment, hidden
            if it.isVisible():
                return it
            spare = spare or it
            continue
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
    return spare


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
    // Make the tab that holds `item` the one in front. The tab view is the item with
    // `currentTabContent`. (A click on the tab's title is no way: in a narrow container the
    // title is partly hidden and the click lands beside it.)
    function front(item) {
        out = "no tabs"
        try {
            var above = []
            for (var p = item; p; p = p.parent) {
                if (p.tabs !== undefined && p.currentIndex !== undefined && p.currentTabContent !== undefined) {
                    for (var i = 0; i < p.tabs.length; ++i) {
                        if (above.indexOf(p.tabs[i]) >= 0) {
                            out = "front"
                            if (p.currentIndex !== i)
                                p.currentIndex = i
                            return
                        }
                    }
                    out = "tab not found"
                    return
                }
                above.push(p)
            }
        } catch (err) { out = "ERR " + err }
    }
}
"""


def helper_object():
    if "helper" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_MENU_HELPER), QUrl("test_menu_helper.qml"))
        S["helper"] = comp.create()
        K.extend([comp, S["helper"]])
    return S["helper"]


def menu_entry(label, toggle):
    btn = find(text="Panels", menu_bar=True)
    helper = helper_object()
    helper.setProperty("button", clickable(btn))
    QMetaObject.invokeMethod(helper, "toggle", Q_ARG("QVariant", label), Q_ARG("QVariant", bool(toggle)))
    return str(helper.property("out"))


def panel(label):
    for p in Autograph.app.getActiveProject().getPanels():
        if p.displayName == label:
            K.append(p)
            return p
    return None


def root_item(label):
    return find(object_name=ROOTS[label])


def mouse(win, kind, pos, button, buttons, mods=Qt.NoModifier):
    QCoreApplication.sendEvent(win, QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, mods))


def click(item, x=None, y=None, double=False):
    """A click with the mouse moved there first, as a real one is: the move tells the item that was
    under the last click that the mouse left, and its tooltip closes. Left open, a tooltip takes
    the next press that falls on it."""
    win = item.window()
    pt = item.mapToScene(QPointF(item.width() / 2 if x is None else x, item.height() / 2 if y is None else y))
    mouse(win, QEvent.MouseMove, pt, Qt.NoButton, Qt.NoButton)
    QCoreApplication.processEvents()
    mouse(win, QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    if double:
        mouse(win, QEvent.MouseButtonDblClick, pt, Qt.LeftButton, Qt.LeftButton)
        mouse(win, QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)


def wait_shown(label):
    """Let the event loop run until the panel is on screen (or give up)."""
    import time
    r = None
    for _ in range(60):
        QCoreApplication.processEvents()
        r = root_item(label)
        if r is not None and r.isVisible() and r.width() > 0:
            return True
        time.sleep(0.02)
    return False


def front(label):
    """Bring a panel's tab to the front (a hidden panel does not poll)."""
    r = root_item(label)
    if r is not None and not (r.isVisible() and r.width() > 0):
        QMetaObject.invokeMethod(helper_object(), "front", Q_ARG("QVariant", r))
        wait_shown(label)


def backend():
    return root_item("Attributes").property("backend")


def refresh():
    front("Attributes")
    b = backend()
    b.refreshNow()
    b.refreshNow()      # the first one may only rebuild the rows
    QCoreApplication.processEvents()
    return b


def box():
    """The box's row as the backend holds it (None: not there)."""
    return next((r for r in refresh().debugRows() if r["kind"] == "masks"), None)


def lines():
    return box()["state"]["masks"]


def brief():
    return [(m["name"].split("|")[-1].strip(), m["mode"], m["channel"], m["on"]) for m in lines()]


def effect(cid, **values):
    e = Autograph.Effect("Autograph." + cid)
    K.append(e)
    for k, v in values.items():
        for i, x in enumerate(v if isinstance(v, (list, tuple)) else [v]):
            e.param(k).setValue(x, INV, i, False)
    return e


def layer(comp, name, gen):
    l = Autograph.Layer2D()
    K.append(l)
    comp.addLayer(l, True)
    l.setDisplayName(name)
    l.param("source").setGeneratorEffect(gen, 0, True)
    return l


def value(owner, name):
    return owner.param(name).getValues(INV)[0]


def option(l, name):
    return next(q for q in l.param("maskOptions").getParamList() if q.getUniqueName() == name).getValues(INV)[0]


def held(l):
    """What the project holds on the layer's mask: (base or generator, its alpha, the modifiers)."""
    p = l.param("mask")
    g = p.getGeneratorEffect(0)
    mods = []
    for m in p.getModifiersList(0).getModifiers():
        fg = m.param("foreground")
        s = fg.getGeneratorEffect(0) if fg is not None else None
        link = s.param("layer").getLinkedLayer() if s is not None and s.param("layerSource") is not None else None
        mods.append((m.getDisplayName(), value(m, "mode") if fg is not None else "", bool(m.enabled),
                     link.getDisplayName() if link is not None else (s.getDisplayName() if s is not None else ""),
                     [x.getClassID().split(".")[-1] for x in fg.getModifiersList(0).getModifiers()] if fg is not None else []))
    return (g.getDisplayName() if g is not None else "", g.param("color").getValues(INV)[3] if g is not None and g.param("color") is not None else None, mods)


def viewer_image(name):
    proj = S["proj"]
    cap = proj.screenCapturePanel(proj.getLastFocusedViewerPanel())
    K.append(cap)
    cap.waitUntilCaptured(10.0)
    path = os.path.join(OUT, name + ".png")
    if cap.getStatus() != Autograph.ScreenCaptureResult.Status.Success:
        return QImage()
    cap.writeToFile(path)
    return QImage(path)


def look(name, **want):
    """Wait until the viewer shows this much (in percent) of the red layer in the five places. A
    step yields from it, so that Autograph can render meanwhile."""
    got = {}
    for _ in range(14):
        yield 450
        im = viewer_image("view_" + name)
        if im.isNull():
            continue
        x0, y0, x1, y1 = S["frame"]
        for k, fx, fy in PLACES:
            c = im.pixelColor(int(x0 + fx * (x1 - x0)), int(y0 + fy * (y1 - y0)))
            got[k] = round(100 * c.red() / max(1, c.red() + c.blue()))
        if all(abs(got[k] - want[k]) <= 3 for k in want):
            break
    report["zones"][name] = got
    check("view_" + name, got and all(abs(got[k] - want[k]) <= 3 for k in want), "%s, wanted %s" % (got, want))


def shows(o, a, ab, b):
    return {"out": o, "A": a, "AB": ab, "B": b, "right": o}


def drop(item, mime, y=None):
    """The events of a drag that ends on ``item``, at its lower edge (in the box: after the last
    mask) unless ``y`` says where."""
    K.append(mime)
    win = item.window()
    p = item.mapToScene(QPointF(item.width() / 3, item.height() - 3 if y is None else y))
    acts = Qt.CopyAction | Qt.MoveAction
    for ev in (QDragEnterEvent(p.toPoint(), acts, mime, Qt.LeftButton, Qt.NoModifier),
               QDragMoveEvent(p.toPoint(), acts, mime, Qt.LeftButton, Qt.NoModifier),
               QDropEvent(p, acts, mime, Qt.LeftButton, Qt.NoModifier)):
        K.append(ev)
        QCoreApplication.sendEvent(win, ev)
    return ev.isAccepted()


def drop_layers(*layers, y=None):
    """As ol_backend.beginExternalDrag does it: the layers are noted, the drag only has a key."""
    import ap_backend
    ap_backend.DRAGGED.update(layers=list(layers), comp=S["comp"], time=time.monotonic())
    m = QMimeData()
    m.setData("application/x-ag4d-layers", QByteArray(b"selection"))
    return drop(find("maskDrop"), m, y)


def select(*layers):
    tl = S["proj"].getLastFocusedTimelinePanel()
    tl.setSelectedRows([tl.getRow(x) for x in layers])
    refresh()


def mask_tab():
    refresh().clickTab("mask", False)
    refresh()


def set_at(i, what, v):
    b = box()
    backend().setMask(b["id"], b["state"]["masks"][i]["at"], what, v)
    refresh()


def the_box():
    """The MaskBox item."""
    return find("maskDrop").parentItem()


def scale():
    """The UI scale of Autograph's preferences, as the box has it."""
    return float(find("maskDrop").parentItem().property("u"))


def drag_grip(lines_down):
    """Drag the grip below the list by so many lines (up: negative), with the mouse."""
    grip = find("maskGrip")
    win = grip.window()
    step = 26 * scale() * lines_down
    p0 = grip.mapToScene(QPointF(grip.width() / 2, grip.height() / 2))
    mouse(win, QEvent.MouseMove, p0, Qt.NoButton, Qt.NoButton)
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 7):
        mouse(win, QEvent.MouseMove, QPointF(p0.x(), p0.y() + step * k / 6), Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, QPointF(p0.x(), p0.y() + step), Qt.LeftButton, Qt.NoButton)


def shot(name):
    front("Attributes")
    p = next(x for x in S["proj"].getPanels() if x.displayName == "Attributes")
    K.append(p)
    cap = S["proj"].screenCapturePanel(p)
    K.append(cap)
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name + ".png"))
    else:
        report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))


# ---------------------------------------------------------------- steps (a yield lets Autograph run)

def s_scene():
    import ap_presets
    ap_presets.shared().use_file(os.path.join(OUT, "presets.json"))
    proj = Autograph.app.getActiveProject()
    green = proj.createComposition(None, False)
    green.setDisplayName("Grid Comp")
    green.setFormat(320, 180, 1.0)
    layer(green, "White", effect("ConstantGenerator", color=(1, 1, 1, 1)))
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    comp.setFormat(640, 360, 1.0)
    K.extend([proj, comp, green])
    S.update(proj=proj, comp=comp, green=green)
    S["back"] = layer(comp, "Back", effect("ConstantGenerator", color=(0, 0, 1, 1)))
    S["red"] = layer(comp, "Red", effect("ConstantGenerator", color=(1, 0, 0, 1)))
    for name, x in (("A", -.1), ("B", .1)):
        l = S[name] = layer(comp, name, effect("ConstantGenerator", color=(1, 1, 1, 1), output_format_mode="compFormat"))
        t = l.param("transform")
        t.param("scale").setValue(0.4, INV, 0, True)
        t.param("scale").setValue(0.4, INV, 1, True)
        t.param("position").setValue(x * 640, INV, 0, True)
        l.param("visible").setValue(False, INV, 0, True)
    S["red"].param("visible").setValue(False, INV, 0, True)
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    proj.getLastFocusedViewerPanel().mainSource = comp
    pts = []
    for _ in range(30):         # the first picture of a new composition can take seconds on a busy machine
        yield 700
        im = viewer_image("frame")
        pts = [(x, y) for y in range(0, im.height(), 3) for x in range(0, im.width(), 3)
               if im.pixelColor(x, y).blue() > 200 and im.pixelColor(x, y).red() < 40 and im.pixelColor(x, y).green() < 40]
        if len(pts) > 200:
            break
    S["frame"] = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    report["frame"] = S["frame"]
    for n in ("red", "A", "B"):
        S[n].param("visible").setValue(True, INV, 0, True)


def s_open():
    for label in ("Sources", "Attributes"):
        report["open_" + label] = menu_entry(label, True)
        yield 1500
    select(S["red"])
    yield 600
    mask_tab()
    yield 500
    b = box()
    rows = [r["label"] for r in refresh().debugRows()]
    check("box_is_there", b is not None and b["state"]["masks"] == [] and rows.index("Masks") == 1, rows)
    high = find("maskFlick").height()
    check("empty_box_is_three_lines", abs(high - 3 * 26 * scale()) < 1.5, high)
    check("old_rows_are_there", "Mask Options" in rows and "Enable Mask" in rows and "Mask" in rows, rows)
    shot("01_empty")


def s_drop_layer():
    red, a = S["red"], S["A"]
    S["before"] = held(red)
    check("drop_accepted", drop_layers(a))
    yield 400
    check("layer_is_a_mask", brief() == [("A", "subtract", "alpha", True)] and lines()[0]["color"] != "", lines())
    check("project_holds_it", held(red) == ("Mask Base", 1.0, [("A", "DestinationOut", True, "A", [])]), held(red))
    check("its_layer_is_hidden", not value(a, "visible") and lines()[0]["shown"] is False)
    check("masks_stay_in_place", option(red, "transformMask") is False)
    S["B"].param("visible").setValue(False, INV, 0, False)
    yield from look("minus_A", **shows(100, 0, 0, 100))
    red.param("transform").param("position").setValue(130.0, INV, 0, False)
    yield from look("layer_moved_mask_stays", **shows(100, 0, 0, 100))     # (the red Constant has no edges)
    red.param("transform").param("position").setValue(0.0, INV, 0, False)
    S["proj"].undo()
    refresh()
    check("one_undo_for_the_drop", held(red) == S["before"] and value(a, "visible") and option(red, "transformMask") is True and lines() == [],
          (held(red), value(a, "visible"), option(red, "transformMask")))
    S["proj"].redo()
    yield 400
    check("redo", brief() == [("A", "subtract", "alpha", True)] and not value(a, "visible"), brief())


def s_modes():
    drop_layers(S["B"])
    yield 400
    check("second_goes_to_the_end", [x[0] for x in brief()] == ["A", "B"], brief())
    yield from look("minus_A_minus_B", **shows(100, 0, 0, 0))
    for mode, native, want in (("union", "SourceOver", (100, 0, 100, 100)), ("intersect", "DestinationIn", (0, 0, 0, 100)),
                               ("exclude", "XOR", (100, 0, 100, 0))):
        set_at(1, "mode", mode)
        check("mode_" + mode, brief()[1][1] == mode and held(S["red"])[2][1][1] == native, held(S["red"]))
        yield from look("minus_A_then_%s_B" % mode, **shows(*want))
    S["proj"].undo()
    refresh()
    check("one_undo_for_a_mode", brief()[1][1] == "intersect", brief())
    set_at(1, "mode", "union")
    # whatever the first mask is, the list starts from the whole layer: the others do the same
    set_at(0, "mode", "union")
    check("starts_from_the_whole_layer", held(S["red"])[1] == 1.0, held(S["red"]))
    yield from look("whole_union_A_union_B", **shows(100, 100, 100, 100))
    set_at(0, "mode", "subtract")
    check("and_still_does", held(S["red"])[1] == 1.0, held(S["red"]))
    yield from look("minus_A_union_B", **shows(100, 0, 100, 100))


def s_dropdown():
    """The mode's dropdown and the checkbox, with the mouse."""
    refresh()
    yield 300
    click(find("maskMode_0"))
    yield 500
    pop = find("valueMenuPopup")
    texts = [it for it in all_items() if it.isVisible() and it.property("text") == "Intersect"]
    shot("02_modes")
    check("dropdown_lists_the_modes", bool(texts), len(texts))
    if texts:
        click(texts[-1])
    yield 400
    check("dropdown_sets_the_mode", brief()[0][1] == "intersect", (brief(), pop is not None))
    click(find("maskOn_1"))
    yield 400
    check("checkbox_switches_off", [x[3] for x in brief()] == [True, False] and held(S["red"])[2][1][2] is False, brief())
    yield from look("intersect_A_alone", **shows(0, 100, 100, 0))
    click(find("maskOn_0"))
    yield 400
    yield from look("all_off", **shows(100, 100, 100, 100))
    click(find("maskOn_0"))
    yield 300
    click(find("maskOn_1"))
    yield 400
    check("checkbox_switches_on", [x[3] for x in brief()] == [True, True], brief())


def s_order():
    set_at(0, "mode", "union")
    set_at(1, "mode", "subtract")
    yield 400
    a, b = find("maskName_0"), find("maskName_1")
    win = b.window()
    p0, p1 = b.mapToScene(QPointF(10, b.height() / 2)), a.mapToScene(QPointF(10, 2))
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 9):
        mouse(win, QEvent.MouseMove, QPointF(p0.x(), p0.y() + (p1.y() - p0.y()) * k / 8), Qt.NoButton, Qt.LeftButton)
    shot("03_dragging")
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    yield 400
    check("dragged_to_the_top", [x[0] for x in brief()] == ["B", "A"] and [m[0] for m in held(S["red"])[2]] == ["B", "A"], brief())
    yield from look("minus_B_union_A", **shows(100, 100, 100, 0))
    S["proj"].undo()
    refresh()
    check("one_undo_for_the_order", [x[0] for x in brief()] == ["A", "B"] and held(S["red"])[1] == 1.0, held(S["red"]))


def s_channels():
    """B is made dark grey: by its brightness it lets a part of the layer through."""
    set_at(0, "mode", "intersect")      # only A, and then B added to it
    set_at(1, "mode", "union")
    for i in range(3):
        S["B"].param("source").getGeneratorEffect(0).param("color").setValue(0.0, INV, i, False)
    yield from look("black_by_alpha", **shows(0, 100, 100, 100))
    for ch, mods, want in (("luma", ["ShuffleModifier"], (0, 100, 100, 0)), ("lumaInv", ["ShuffleModifier", "InvertEffect"], (100, 100, 100, 100)),
                           ("alphaInv", ["InvertEffect"], (100, 100, 100, 0))):
        set_at(1, "channel", ch)
        check("channel_" + ch, brief()[1][2] == ch and held(S["red"])[2][1][4] == mods, held(S["red"]))
        yield from look("B_" + ch, **shows(*want))
    set_at(1, "channel", "alpha")
    check("channel_back", held(S["red"])[2][1][4] == [], held(S["red"]))


def s_switches():
    b = box()
    click(find("maskInvert"))
    yield 300
    check("invert_all", option(S["red"], "invertMask") is True and box()["state"]["invert"] is True)
    yield from look("all_inverted", **shows(100, 0, 0, 0))
    click(find("maskInvert"))
    click(find("maskAll"))
    yield 300
    check("enable_mask_off", option(S["red"], "enableMask") is False and option(S["red"], "invertMask") is False)
    click(find("maskAll"))
    yield 300
    check("enable_mask_on_again", option(S["red"], "enableMask") is True)
    # one mask follows the layer (A), the other stays: A's picture gets a transform driven by the layer's
    red = S["red"]
    click(find("maskFollow_0"))
    yield 400
    check("one_mask_follows", [m["follow"] for m in lines()] == [True, False] and option(red, "transformMask") is False
          and held(red)[2][0][4] == ["Transform2DModifier"] and held(red)[2][1][4] == [], (lines(), held(red)))
    red.param("transform").param("position").setValue(130.0, INV, 0, False)
    yield from look("A_follows_B_stays", out=0, A=0, AB=100, B=100, right=0)
    red.param("transform").param("position").setValue(0.0, INV, 0, False)
    click(find("maskFollow_1"))
    yield 400
    check("all_follow_is_autographs_switch", [m["follow"] for m in lines()] == [True, True] and option(red, "transformMask") is True
          and held(red)[2][0][4] == [] and held(red)[2][1][4] == [], held(red))
    S["proj"].undo()
    refresh()
    check("one_undo_for_follow", [m["follow"] for m in lines()] == [True, False] and option(red, "transformMask") is False, lines())
    backend().setMask(box()["id"], lines()[0]["at"], "follow", False)
    refresh()
    check("none_follows", [m["follow"] for m in lines()] == [False, False] and option(red, "transformMask") is False
          and held(red)[2][0][4] == [] and held(red)[2][1][4] == [], held(red))
    click(find("maskEye_0"))
    yield 300
    check("eye_shows_the_layer", value(S["A"], "visible") is True and lines()[0]["shown"] is True)
    click(find("maskEye_0"))
    yield 300
    check("eye_hides_the_layer", value(S["A"], "visible") is False)


def s_source():
    """A composition dragged out of the Sources panel, dropped between the two."""
    sp = root_item("Sources").property("backend")
    front("Sources")
    yield 800
    sp.refreshNow()
    uid = next(r["uid"] for r in sp.debugRows() if r["unique"] == S["green"].getProjectItem().getUniqueName())
    data = sp.beginDrag(uid)
    sp.endDrag()
    front("Attributes")
    yield 500
    refresh()
    m = QMimeData()
    m.setData("ProjectPanelDragMimeTypeKey", QByteArray(data.encode("ascii")))
    place = find("maskList").y() + find("maskLine_1").y() + 2
    check("source_drop_accepted", bool(data) and drop(find("maskDrop"), m, place), data)
    yield 700
    check("source_between_the_two", [x[0] for x in brief()] == ["A", "Grid Comp", "B"], brief())
    check("source_is_the_composition", held(S["red"])[2][1][3] == "Grid Comp", held(S["red"]))
    shot("04_three")
    # select the line by a click on its name, then the Delete key
    name = find("maskName_1")
    pt = name.mapToScene(QPointF(name.width() / 2, name.height() / 2))
    mouse(name.window(), QEvent.MouseMove, pt, Qt.NoButton, Qt.NoButton)
    mouse(name.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    g = name.window().mouseGrabberItem()
    took = []
    x = g
    while x is not None and len(took) < 7:
        took.append((x.objectName(), x.metaObject().className().split("_QMLTYPE")[0], round(x.width()), round(x.height())))
        x = x.parentItem()
    mouse(name.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    at_once = the_box().property("selectedText")
    yield 300
    check("click_selects", the_box().property("selectedText") == "1", (at_once, the_box().property("selectedText"), took, name.width(), name.isVisible()))
    win = the_box().window()
    for kind in (QEvent.ShortcutOverride, QEvent.KeyPress, QEvent.KeyRelease):
        ev = QKeyEvent(kind, Qt.Key_Delete, Qt.NoModifier)
        K.append(ev)
        target = win.activeFocusItem() or win
        QCoreApplication.sendEvent(target, ev)
    yield 400
    check("delete_key_removes", [x[0] for x in brief()] == ["A", "B"], brief())
    if [x[0] for x in brief()] != ["A", "B"]:
        backend().removeMask(box()["id"], lines()[1]["at"])
        refresh()


def s_size():
    """The list is three lines high whatever it holds; the grip below it changes that, and more
    masks than fit are scrolled. Two masks (A, B) at the start and at the end."""
    line = 26 * scale()
    check("box_stays_three_lines", abs(find("maskFlick").height() - 3 * line) < 1.5 and len(lines()) == 2, find("maskFlick").height())
    drag_grip(2)
    yield 300
    kept = backend().save_state().get("maskHeight")
    check("grip_makes_it_taller", abs(find("maskFlick").height() - 5 * line) < 1.5 and abs(kept - 5 * 26) < 0.5, (find("maskFlick").height(), kept))
    shot("04b_taller")
    drag_grip(-3)
    yield 300
    kept = backend().save_state().get("maskHeight")
    check("grip_makes_it_smaller", abs(find("maskFlick").height() - 2 * line) < 1.5 and abs(kept - 2 * 26) < 0.5, (find("maskFlick").height(), kept))
    drag_grip(-5)
    yield 300
    check("one_line_is_the_least", abs(find("maskFlick").height() - line) < 1.5, find("maskFlick").height())
    drag_grip(1)
    yield 300
    # a third mask in a list of two lines: dropped at the end, it is scrolled into view
    check("drop_at_the_end", drop_layers(S["back"]))
    yield 500
    flick = find("maskFlick")
    check("more_masks_than_fit_scroll", [x[0] for x in brief()] == ["A", "B", "Back"] and abs(flick.height() - 2 * line) < 1.5
          and abs(flick.property("contentHeight") - 3 * line) < 1.5 and abs(flick.property("contentY") - line) < 1.5,
          (brief(), flick.height(), flick.property("contentHeight"), flick.property("contentY")))
    shot("04c_scrolled")
    S["proj"].undo()
    refresh()
    yield 300
    check("undone_and_back_at_the_top", [x[0] for x in brief()] == ["A", "B"] and find("maskFlick").property("contentY") == 0
          and value(S["back"], "visible") is True, (brief(), find("maskFlick").property("contentY")))
    # what a workspace hands back is kept within the limits (the box reads it when it is made)
    b = backend()
    state = b.save_state()
    b.load_state(dict(state, maskHeight=5000))
    most = b.maskHeight()
    b.load_state({k: v for k, v in state.items() if k != "maskHeight"})
    usual = b.maskHeight()
    b.load_state(state)
    check("height_is_kept_within_limits", most == 30 * 26 and usual == 3 * 26 and b.maskHeight() == 2 * 26, (most, usual, b.maskHeight()))
    drag_grip(1)
    yield 300
    check("three_lines_again", abs(find("maskFlick").height() - 3 * line) < 1.5 and backend().save_state().get("maskHeight") == 78.0, find("maskFlick").height())


def s_many():
    """Several masks at once: selected by a drag beside the controls, switched together with the
    mouse, given a mode and moved together through the slots. Three masks: A, B, Circle."""
    b = backend()
    b.setGenerator(box()["id"], 0, "Autograph.CircleGenerator")
    yield 400
    check("three_masks", [x[0] for x in brief()] == ["A", "B", "Circle"], brief())
    u = scale()
    sweep = find("maskSweep")
    win = sweep.window()
    p0, p1 = sweep.mapToScene(QPointF(33 * u, 13 * u)), sweep.mapToScene(QPointF(33 * u, 39 * u))
    mouse(win, QEvent.MouseMove, p0, Qt.NoButton, Qt.NoButton)
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 5):
        mouse(win, QEvent.MouseMove, QPointF(p0.x(), p0.y() + (p1.y() - p0.y()) * k / 4), Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    yield 300
    check("drag_selects_two", the_box().property("selectedText") == "0,1", the_box().property("selectedText"))
    shot("04d_selected")
    was = [x[3] for x in brief()]
    click(find("maskOn_0"))
    yield 400
    check("switch_goes_to_the_selected", [x[3] for x in brief()] == [not was[0], not was[0], was[2]], (was, brief()))
    click(find("maskOn_0"))
    yield 400
    rid, ats = box()["id"], [m["at"] for m in lines()]
    modes = [x[1] for x in brief()]
    b.setMasks(rid, ats[:2], "mode", "exclude")
    refresh()
    check("mode_for_two", [x[1] for x in brief()] == ["exclude", "exclude", modes[2]], brief())
    S["proj"].undo()
    refresh()
    check("one_undo_for_two", [x[1] for x in brief()] == modes, brief())
    rid, ats = box()["id"], [m["at"] for m in lines()]
    b.moveMasks(rid, ats[:2], -2)
    refresh()
    check("two_moved_together", [x[0] for x in brief()] == ["Circle", "A", "B"] and [m[3] for m in held(S["red"])[2]] == ["Circle", "A", "B"], brief())
    S["proj"].undo()
    refresh()
    check("one_undo_for_the_move", [x[0] for x in brief()] == ["A", "B", "Circle"], brief())
    rid, ats = box()["id"], [m["at"] for m in lines()]
    b.moveMasks(rid, ats[1:], ats[0])
    refresh()
    check("two_moved_up", [x[0] for x in brief()] == ["B", "Circle", "A"], brief())
    rid = box()["id"]
    b.removeMasks(rid, [m["at"] for m in lines() if "Circle" in m["name"]])
    refresh()
    rid, ats = box()["id"], [m["at"] for m in lines()]
    b.moveMasks(rid, ats[1:], ats[0])
    refresh()
    check("back_to_two", [x[0] for x in brief()] == ["A", "B"], brief())


def s_popup():
    click(find("maskAdd"))
    yield 900
    boxes = {n: find(n) for n in ("layerBox", "sourceBox", "mainBox")}
    check("plus_opens_the_lists", all(b is not None and b.isVisible() for b in boxes.values()), {n: b is not None for n, b in boxes.items()})
    layers = [x["name"].split("|")[-1].strip() for x in backend().layerSources(box()["id"])]
    check("the_layer_itself_is_not_offered", "Red" not in layers and "A" in layers, layers)
    shot("05_plus")
    rid = box()["id"]
    backend().setGenerator(rid, 0, "Autograph.CircleGenerator")
    yield 400
    check("generator_added", [x[0] for x in brief()] == ["A", "B", "Circle"] and held(S["red"])[2][2][3] == "Circle", brief())
    backend().setLayerImageFrom(box()["id"], 0, next(x["id"] for x in backend().layerSources(box()["id"]) if x["name"].endswith("Back")))
    yield 400
    check("layer_added_from_the_list", [x[0] for x in brief()][-1] == "Back", brief())
    S["proj"].undo()
    S["proj"].undo()
    refresh()
    check("undone", [x[0] for x in brief()] == ["A", "B"], brief())


def s_loop():
    """A uses the red layer: then A cannot mask it. Nothing may change."""
    red, a = S["red"], S["A"]
    for _ in range(2):
        backend().removeMask(box()["id"], lines()[0]["at"])
        refresh()
    check("empty_again", lines() == [] and held(red) == ("", None, []), held(red))
    a.param("visible").setValue(True, INV, 0, False)
    select(a)
    mask_tab()
    drop_layers(red)
    yield 400
    check("red_masks_A", brief() == [("Red", "subtract", "alpha", True)], brief())
    red.param("visible").setValue(True, INV, 0, False)
    select(red)
    mask_tab()
    drop_layers(a)
    yield 400
    said = find("toastText").property("text")
    check("a_loop_is_refused", held(red) == ("", None, []) and value(a, "visible") is True and "cannot mask" in said, (held(red), said))
    select(a)
    mask_tab()
    backend().removeMask(box()["id"], 0)
    a.param("visible").setValue(False, INV, 0, False)
    S["B"].param("visible").setValue(False, INV, 0, False)
    yield 300


def s_native():
    """A mask made without the box: a picture put straight onto the Param, a Blur, a Merge in a mode
    that the box has no name for."""
    red = S["red"]
    import ap_masks
    p = red.param("mask")
    g = ap_masks.layer_picture(S["A"])
    g.setDisplayName("Own Picture")     # told by its name: two wrappers of one effect are not the same object
    p.setGeneratorEffect(g, 0, True)
    m = effect("MergeModifier", mode="Screen")
    m.param("foreground").setGeneratorEffect(ap_masks.layer_picture(S["B"]), 0, False)
    p.getModifiersList(0).addModifier(m, True)
    p.getModifiersList(0).addModifier(effect("BlurModifier"), True)
    before = held(red)
    select(red)
    mask_tab()
    yield 500
    got = [(x["at"], x["kind"], x["name"].split("|")[-1].strip(), x["mode"], x["modeLabel"]) for x in lines()]
    check("native_masks_listed", got == [(-1, "mask", "A", "intersect", "Intersect"), (0, "mask", "B", "Screen", "Screen"), (1, "modifier", "Blur", "", "")], got)
    check("reading_changes_nothing", held(red) == before, (before, held(red)))
    shot("06_native")
    set_at(1, "on", False)
    set_at(2, "on", False)
    set_at(0, "mode", "subtract")
    check("native_picture_gets_a_merge", held(red)[:2] == ("Mask Base", 1.0) and held(red)[2][0][:4] == ("Own Picture", "DestinationOut", True, "A"), held(red))
    moved = p.getModifiersList(0).getModifierAtIndex(0).param("foreground").getGeneratorEffect(0)
    check("the_picture_itself_moved", moved is not None and moved.getDisplayName() == "Own Picture" and value(moved, "which") == "SourceWithEffects",
          moved and moved.getDisplayName())
    yield from look("native_subtract_A", **shows(100, 0, 0, 100))
    S["proj"].undo()
    refresh()
    check("one_undo_brings_it_back", held(red)[0] == before[0] == "Own Picture" and len(held(red)[2]) == 2, held(red))


def s_settings():
    r = box()
    backend().focusSlot(r["id"], "mod", 0, 0)
    yield 500
    crumbs = [c["label"] for c in backend().property("crumbs")]
    check("settings_open_in_the_breadcrumb", crumbs == ["Red", "Merge"], crumbs)
    backend().focusLevel(0)
    yield 300
    mask_tab()
    for _ in range(3):
        backend().removeMask(box()["id"], lines()[-1]["at"])
        refresh()
    check("all_removed", held(S["red"]) == ("", None, []), held(S["red"]))


def s_several():
    """Two layers selected: a new mask goes onto both, and so does a change of it."""
    two = S["two"] = layer(S["comp"], "Two", effect("ConstantGenerator", color=(1, 0, 0, 1)))
    two.param("visible").setValue(False, INV, 0, False)
    select(S["red"], two)
    mask_tab()
    drop_layers(S["A"], S["B"])
    yield 500
    check("masks_on_both", held(S["red"]) == held(two) and [m[3] for m in held(two)[2]] == ["A", "B"] and not box()["state"]["mixed"], (held(S["red"]), held(two)))
    set_at(1, "mode", "union")
    check("a_change_reaches_both", held(two)[2][1][1] == "SourceOver" == held(S["red"])[2][1][1], held(two))
    S["proj"].undo()
    refresh()
    check("one_undo_for_both", held(two)[2][1][1] == "DestinationOut" == held(S["red"])[2][1][1], held(two))
    select(two)
    mask_tab()
    backend().removeMask(box()["id"], lines()[0]["at"])
    select(S["red"], two)
    mask_tab()
    check("difference_is_told", box()["state"]["mixed"] is True)


def s_deleted():
    """The layer of a mask is deleted: the line says so and can be removed."""
    red = S["red"]
    select(red)
    mask_tab()
    S["comp"].removeLayer(S["B"], True)
    refresh()
    yield 300
    check("deleted_layer_is_told", lines()[1]["dead"] is True and lines()[1]["name"] == "(deleted layer)", lines())
    shot("07_deleted")
    backend().removeMask(box()["id"], lines()[1]["at"])
    refresh()
    yield from look("after_the_dead_one_is_gone", **shows(100, 0, 0, 100))


def s_catch_up():
    """In place of the steps that AG_FROM leaves out: the two masks they end with."""
    drop_layers(S["A"])
    yield 500
    drop_layers(S["B"])
    yield 500
    check("caught_up", brief() == [("A", "subtract", "alpha", True), ("B", "subtract", "alpha", True)], brief())


STEPS = [s_scene, s_open, s_drop_layer, s_modes, s_dropdown, s_order, s_channels, s_switches, s_source, s_size, s_many, s_popup, s_loop,
         s_native, s_settings, s_several, s_deleted]
# The whole test takes eight minutes on a busy machine. It can be run in two halves:
# AG_UNTIL names the last step to run, AG_FROM the first one after the scene is made and the
# panels are open (every step from s_source on starts from the two masks A and B).
_until, _from = os.environ.get("AG_UNTIL", ""), os.environ.get("AG_FROM", "")
_names = [f.__name__ for f in STEPS]
if _from in _names[2:]:
    STEPS = STEPS[:2] + [s_catch_up] + STEPS[_names.index(_from):]
if _until in [f.__name__ for f in STEPS]:
    STEPS = STEPS[:[f.__name__ for f in STEPS].index(_until) + 1]


def later(ms, fn):
    t = QTimer()
    K.append(t)
    t.setSingleShot(True)
    t.setTimerType(Qt.CoarseTimer)
    t.timeout.connect(fn)
    t.start(max(20, int(ms)))


def flow():
    for s in STEPS:
        report["steps"].append(s.__name__)
        flush()
        try:
            for ms in s() or ():
                yield ms
        except Exception:
            report["errors"].append("%s: %s" % (s.__name__, traceback.format_exc()))
            flush()
            if s in (s_scene, s_open):
                break
        yield 300


def go(it):
    ms = next(it, None)
    if ms is not None:
        later(ms, lambda: go(it))
        return
    report["finished"] = True
    flush()
    # Autograph 2027.1 does not come to an end when it quits while a Layer Image sits on a mask
    # (also one put there with the API alone, without the plugin): the masks go first.
    try:
        for l in S["comp"].getLayers():
            p = l.param("mask") if isinstance(l, Autograph.Layer2D) else None
            if p is None:
                continue
            mods = p.getModifiersList(0)
            while mods.getNumModifiers():
                mods.removeModifier(0, False)
            p.setGeneratorEffect(None, 0, False)
    except Exception:
        report["errors"].append("clearing the masks before the end: " + traceback.format_exc())
        flush()
    Autograph.app.getActiveProject().close(False)
    # The process is ended outright: after this test Autograph 2027.1 often does not come to an
    # end on a normal quit (it stays, doing nothing; also with the masks taken off, as long as
    # the undo history holds them), and the runner would wait for its time limit.
    later(800, lambda: os._exit(0))


later(4000, lambda: go(flow()))
