"""End-to-end check of the Sources panel, run inside Autograph with --exe_script.

Makes a few image files, builds a project with folders, footage and a composition, opens the
panel and checks: the tree with types and sizes, the selection going to the Project panel,
moving items between folders and re-ordering them, Ctrl + drag duplicating compositions only,
one composition per selected source, rename, new items, filters, "show only this folder",
sorting, a real mouse drag and a real rectangle selection (synthetic events), files dropped
in, and that the panel's entry sits in the "Autograph 4D" sub-menu of the Panels menu.
The right-click menu: its entries for the empty area and for a selection, the "Import Files"
side list (a real click, the dialog itself is replaced), one composition from the selection,
a composition from the passes of a multi-layer EXR sequence that the test writes itself (by
Autograph's own command and by the panel's own code), compositions added to the render queue.
Screenshots and report.json go to probes/out/sources.
"""
import json
import os
import shutil
import struct
import traceback

import Autograph
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QObject, QPointF, Qt, QTimer, Q_ARG, Q_RETURN_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtQuick import QQuickItem  # noqa: F401

PANEL_LABEL = "Sources"
# Replace mode (AG4D_TAKEOVER=1 in the environment): the panel is not opened from the Panels
# menu, Autograph's own Project shows it (ap_takeover.py). The test then runs on that one.
HOSTED = os.environ.get("AG4D_TAKEOVER", "") in ("1", "all")
TAB_LABEL = "Project" if HOSTED else PANEL_LABEL
ROOT_NAME = "sourcesRoot"
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "sources")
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


def state():
    return dict(backend().debugState())


def rows():
    return [dict(r) for r in backend().debugRows()]


def tree():
    return [(r["state"]["name"], r["depth"]) for r in rows()]


def by_name(name):
    for r in rows():
        if r["state"]["name"] == name:
            return r
    return None


def uid(name):
    r = by_name(name)
    return r["uid"] if r else -1


def py_tree(item=None, depth=0, out=None):
    """The project as the Python API sees it: [(name, depth)], in Autograph's own order."""
    out = [] if out is None else out
    item = item or S["proj"].getRootItem()
    for c in item.getChildren():
        out.append((c.getDisplayName(), depth))
        py_tree(c, depth + 1, out)
    return out


def py_parent(name):
    for it in S["proj"].getAllProjectItems():
        if it.getDisplayName() == name:
            p = it.getParentItem()
            return p.getDisplayName() if p is not None else None
    return "?"


def refresh(n=2):
    for _ in range(n):
        call("refreshNow")


def row_item(row_uid):
    for it in all_items():
        if it.objectName() != "spRow":
            continue
        row = it.property("row")
        try:
            row = row.toVariant() if hasattr(row, "toVariant") else row
            if int(dict(row).get("uid", -1)) == row_uid:
                return it
        except Exception:
            pass
    return None


def name_area(row_uid):
    return find(object_name="spName_%d" % row_uid)


# ---------------------------------------------------------------- steps

def s_scene():
    from PySide6.QtGui import QColor, QImage
    proj = Autograph.app.getActiveProject()
    media = os.path.join(OUT, "media")
    os.makedirs(media, exist_ok=True)
    paths = {}
    for name, size, col in (("Plate A.png", (640, 360), "#aa3322"), ("Plate B.png", (320, 240), "#2255aa"),
                            ("Seq.png", (200, 100), "#118833"), ("Dropped.png", (128, 64), "#ccaa11")):
        img = QImage(size[0], size[1], QImage.Format_RGB32)
        img.fill(QColor(col))
        paths[name] = os.path.join(media, name)
        img.save(paths[name])
    folder = proj.createFolder(None, True)
    folder.setDisplayName("Footage")
    sub = proj.createFolder(folder, True)
    sub.setDisplayName("Video")
    comp = proj.createComposition(None, True)
    comp.getProjectItem().setDisplayName("Main")
    K.extend([proj, folder, sub, comp])
    for name, parent in (("Plate A.png", None), ("Plate B.png", sub), ("Seq.png", None)):
        eff = proj.importFootage(paths[name], False, parent, True)
        eff.getProjectItem().setDisplayName(name)      # an import through the API is called "Footage"
        K.append(eff)
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    K.append(tl)
    S.update(proj=proj, comp=comp, tl=tl, paths=paths)
    report["py_tree_start"] = py_tree()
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
        raise RuntimeError("Panels > Sources not found")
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
    p.maximized = True
    check("panel_type", type(p).__name__ == ("Panel" if HOSTED else "SourcesPanel"), type(p).__name__)
    root = find(object_name=ROOT_NAME)
    check("qml_root_loaded", root is not None, "root %s" % ("found" if root else "missing: error panel?"))
    where = menu_entry(PANEL_LABEL, False)
    others = [menu_entry(x, False) for x in ("Attributes", "Render Queue", "Outliner")]
    # the Tool Settings panel is not offered for now (init.py TOOL_PANEL_ENABLED)
    tool = menu_entry("Tool Settings", False)
    # in replace mode the panels that Autograph's own panels show sit one level deeper
    home = "found in: " + ("Replacement Panels" if HOSTED else "Autograph 4D")
    check("panels_menu_nested", where == home and all(o == home for o in others) and menu_entry("Presets", False) == "found in: Autograph 4D"
          and menu_entry("Render Manager", False) == "found in: " and tool == "not found", "%s %s, Tool Settings: %s" % (where, others, tool))
    b = backend()
    b._order, b._expanded = {}, set()       # a workspace or project of an earlier run must not decide
    refresh(3)
    st = state()
    report["state_start"] = st
    check("native_bridge", st["native"] is True and "Resolution" in st["header"] and "File Size" in st["header"], str(st))
    check("tree_collapsed", tree() == [("Footage", 0), ("Main", 0), ("Plate A.png", 0), ("Seq.png", 0)], str(tree()))
    a, m, f = by_name("Plate A.png"), by_name("Main"), by_name("Footage")
    check("types_and_sizes", a["state"]["type"] == "Footage" and a["state"]["size"] != "" and m["state"]["type"] == "Composition"
          and f["state"]["type"] == "Folder" and f["folder"] is True and "640x360" in a["state"]["info"],
          str([(r["state"]["name"], r["state"]["type"], r["state"]["size"], r["state"]["info"]) for r in rows()]))
    check("type_list", "Footage" in st["types"] and "Composition" in st["types"], str(st["types"]))


def s_tree():
    call("expandAll", True)
    full = [("Footage", 0), ("Video", 1), ("Plate B.png", 2), ("Main", 0), ("Plate A.png", 0), ("Seq.png", 0)]
    check("tree_expanded", tree() == full, str(tree()))
    v, b2 = by_name("Video"), by_name("Plate B.png")
    check("tree_lines", v["last"] is True and b2["lines"] == [False, False] and by_name("Footage")["state"]["hasKids"] is True, "%s %s" % (v, b2["lines"]))
    call("toggleExpanded", uid("Footage"))
    check("folder_closes", tree() == [("Footage", 0), ("Main", 0), ("Plate A.png", 0), ("Seq.png", 0)], str(tree()))
    call("toggleExpanded", uid("Footage"))
    # arrow keys: up / down walk the rows, right opens a folder, left closes it
    sel = lambda: [n for n, _d in tree() if by_name(n)["state"]["selected"]]     # noqa: E731
    names = lambda: [n for n, _d in tree()]     # noqa: E731
    press = arrow_keys(["Footage"], sel, names)
    seen = []
    for name, shift in (("down", False), ("down", False), ("up", False), ("left", False), ("left", False), ("right", False),
                        ("right", False), ("right", False), ("left", False), ("down", True), ("down", True), ("up", False)):
        press(name, shift)
        seen.append((name + ("+shift" if shift else ""), sel(), len(names())))
    want = [("down", ["Footage"], 6), ("down", ["Video"], 6), ("up", ["Footage"], 6), ("left", ["Footage"], 4), ("left", ["Footage"], 4),
            ("right", ["Footage"], 6), ("right", ["Video"], 6), ("right", ["Plate B.png"], 6), ("left", ["Video"], 6),
            ("down+shift", ["Video", "Plate B.png"], 6), ("down+shift", ["Video", "Plate B.png", "Main"], 6), ("up", ["Plate B.png"], 6)]
    check("keys_claimed_before_shortcuts", report["keys_claimed"] == {"down": True, "delete": True, "space": False}, str(report["keys_claimed"]))
    check("arrow_keys", seen == want, "real keys: %s (%s; %s) %s" % (report.get("keys_real"), report.get("key_focus"), report.get("key_path"), seen))
    native = json.loads(backend()._call("selected"))
    check("arrow_keys_selection_pushed", native == [by_name("Plate B.png")["unique"]], str(native))
    call("clearSelection")
    # selection goes to the Project panel
    call("select", uid("Plate A.png"), False, False)
    native = json.loads(backend()._call("selected"))
    check("selection_pushed", state()["sel"] == [by_name("Plate A.png")["unique"]] and native == state()["sel"], "%s native %s" % (state()["sel"], native))
    call("select", uid("Seq.png"), True, False)
    call("select", uid("Main"), True, False)
    native = set(json.loads(backend()._call("selected")))
    check("multi_selection_pushed", len(state()["sel"]) == 3 and native == set(state()["sel"]), "%s native %s" % (state()["sel"], native))
    call("select", uid("Footage"), False, False)
    call("select", uid("Main"), False, True)
    check("shift_selection", [n for n, _d in tree() if by_name(n)["state"]["selected"]] == ["Footage", "Video", "Plate B.png", "Main"],
          str([(r["state"]["name"], r["state"]["selected"]) for r in rows()]))
    call("clearSelection")
    # move into a folder (through the Project panel), and back out next to a row
    call("dropItems", uid("Plate A.png"), uid("Video"), "into")
    refresh()
    check("move_into_folder", py_parent("Plate A.png") == "Video" and tree() == [("Footage", 0), ("Video", 1), ("Plate B.png", 2), ("Plate A.png", 2), ("Main", 0), ("Seq.png", 0)],
          "%s %s" % (py_parent("Plate A.png"), tree()))
    call("dropItems", uid("Plate A.png"), uid("Main"), "before")
    refresh()
    check("move_out_before", py_parent("Plate A.png") is not None and py_parent("Plate A.png") != "Video"
          and tree() == [("Footage", 0), ("Video", 1), ("Plate B.png", 2), ("Plate A.png", 0), ("Main", 0), ("Seq.png", 0)], "%s %s" % (py_parent("Plate A.png"), tree()))
    # an order of its own inside a folder
    call("dropItems", uid("Seq.png"), uid("Footage"), "before")
    refresh()
    check("reorder", tree() == [("Seq.png", 0), ("Footage", 0), ("Video", 1), ("Plate B.png", 2), ("Plate A.png", 0), ("Main", 0)], str(tree()))
    before = tree()
    call("dropItems", uid("Footage"), uid("Video"), "into")       # a folder into its own child
    refresh()
    check("no_drop_into_itself", tree() == before and py_parent("Footage") != "Video", str(tree()))
    # several at once, to the end
    call("select", uid("Seq.png"), False, False)
    call("select", uid("Plate A.png"), True, False)
    call("dropItems", uid("Seq.png"), uid("Video"), "into")
    refresh()
    check("move_several", py_parent("Seq.png") == "Video" and py_parent("Plate A.png") == "Video"
          and tree() == [("Footage", 0), ("Video", 1), ("Plate B.png", 2), ("Seq.png", 2), ("Plate A.png", 2), ("Main", 0)], str(tree()))
    call("dropItems", uid("Seq.png"), -1, "end")
    refresh()
    check("move_to_end", tree() == [("Footage", 0), ("Video", 1), ("Plate B.png", 2), ("Main", 0), ("Seq.png", 0), ("Plate A.png", 0)], str(tree()))
    # Ctrl + drag: only the composition is duplicated
    call("select", uid("Main"), False, False)
    call("select", uid("Plate A.png"), True, False)
    S["n_before"] = len(S["proj"].getAllProjectItems())
    call("dropItemsCopy", uid("Main"), uid("Video"), "into")


def s_copy():
    refresh(3)
    names = [n for n, _d in tree()]
    n_now = len(S["proj"].getAllProjectItems())
    copies = [n for n in names if n.startswith("Main") and n != "Main"]
    check("ctrl_drag_duplicates_compositions", n_now == S["n_before"] + 1 and len(copies) == 1 and py_parent(copies[0]) == "Video"
          and names.count("Plate A.png") == 1 and state()["pending"] is False, "%d -> %d items; %s" % (S["n_before"], n_now, tree()))
    S["copy"] = copies[0] if copies else ""
    check("copy_selected", [by_name(S["copy"])["unique"]] == state()["sel"] if S["copy"] else False, str(state()["sel"]))
    msgs = []
    backend().message.connect(msgs.append)
    S["msgs"] = msgs
    call("select", uid("Plate A.png"), False, False)
    call("dropItemsCopy", uid("Plate A.png"), uid("Video"), "into")
    refresh(2)
    check("sources_not_duplicated", len(S["proj"].getAllProjectItems()) == n_now and len(msgs) == 1, "%d items, messages %s" % (len(S["proj"].getAllProjectItems()), msgs))
    # one composition per selected source
    call("select", uid("Plate A.png"), False, False)
    call("select", uid("Plate B.png"), True, False)
    call("select", uid("Seq.png"), True, False)
    made = call("compsFromSelection")
    refresh(2)
    t = tree()
    names = [n for n, _d in t]
    ok_names = all(x in names for x in ("Plate A", "Plate B", "Seq"))
    detail = {}
    good = made == 3 and ok_names
    for comp_name, src, size in (("Plate A", "Plate A.png", (640, 360)), ("Plate B", "Plate B.png", (320, 240)), ("Seq", "Seq.png", (200, 100))):
        item = next((it for it in S["proj"].getAllProjectItems() if it.getDisplayName() == comp_name), None)
        comp = item.getMainEffectInstance() if item is not None else None
        if not isinstance(comp, Autograph.Composition):
            good = False
            detail[comp_name] = "no composition"
            continue
        layers = list(comp.getLayers())
        gen = layers[0].param("source").getGeneratorEffect(0) if layers else None
        gi = gen.getProjectItem() if gen is not None else None
        fmt = comp.getFormat()
        detail[comp_name] = (tuple(fmt[:2]), len(layers), gi.getDisplayName() if gi is not None else None, py_parent(comp_name), py_parent(src),
                             names.index(comp_name) - names.index(src))
        good = (good and tuple(fmt[:2]) == size and len(layers) == 1 and gi is not None and gi.getDisplayName() == src
                and py_parent(comp_name) == py_parent(src) and names.index(comp_name) == names.index(src) + 1)
    check("compositions_from_sources", good, "made %s %s tree %s" % (made, detail, t))
    check("new_compositions_selected", len(state()["sel"]) == 3, str(state()["sel"]))
    menu = [dict(m) for m in call("itemMenu", uid("Plate A.png"))]
    ids = [m["id"] for m in menu if not m.get("sep")]
    check("item_menu", all(x in ids for x in ("rename", "remove", "newComp", "newFolder", "import", "sortAll")), str(ids))
    call("select", uid("Plate A.png"), False, False)
    call("select", uid("Seq.png"), True, False)
    labels = [m["label"] for m in call("itemMenu", uid("Plate A.png"))]
    check("menu_offers_compositions", any("Compositions from Sources (2)" in x for x in labels), str(labels))


def s_edit():
    msgs = S["msgs"]
    n = len(msgs)
    call("rename", uid("Seq"), "Hero")
    refresh()
    check("rename", by_name("Hero") is not None and by_name("Seq") is None, str(tree()))
    call("rename", uid("Hero"), "Main")        # taken in the same folder
    refresh()
    check("rename_refused_when_taken", by_name("Hero") is not None and len(msgs) == n + 1, "%s %s" % (tree(), msgs[n:]))
    call("select", uid("Video"), False, False)
    new_comp = call("newComposition")
    refresh()
    r = [x for x in rows() if x["uid"] == new_comp]
    check("new_composition_in_selected_folder", len(r) == 1 and py_parent(r[0]["state"]["name"]) == "Video" and r[0]["state"]["selected"], str(r))
    call("clearSelection")
    new_folder = call("newFolder")
    refresh()
    r = [x for x in rows() if x["uid"] == new_folder]
    check("new_folder", len(r) == 1 and r[0]["folder"] and r[0]["depth"] == 0 and r[0]["state"]["selected"], str(r))
    S["new_folder"] = new_folder
    call("rename", new_folder, "Bin")
    refresh()
    # filters
    call("setFilter", "plate")
    names = [n for n, _d in tree()]
    check("filter_name", "Plate A.png" in names and "Plate B.png" in names and "Video" in names and "Footage" in names and "Hero" not in names and "Bin" not in names, str(tree()))
    call("setFilter", "")
    call("setFilterType", "Composition")
    names = [n for n, _d in tree()]
    check("filter_type", "Main" in names and "Plate A" in names and "Plate A.png" not in names and "Bin" not in names, str(tree()))
    call("setFilterType", "")
    # show only one folder
    call("enterFolder", uid("Footage"))
    b = backend()
    check("enter_folder", tree()[0] == ("Video", 0) and b.property("rootName") == "Footage" and b.property("canUp") is True, "%s %s" % (tree(), b.property("rootName")))
    call("goHome")
    check("go_home", tree()[0][1] == 0 and b.property("rootName") == "" and b.property("canBack") is True, str(tree()))
    call("goBack")
    check("go_back", b.property("rootName") == "Footage", b.property("rootName"))
    call("goUp")
    # one-time sort: folders first, then by name
    call("sortByName", 0)
    top = [n for n, d in tree() if d == 0]
    folders = [n for n in top if by_name(n)["folder"]]
    rest = [n for n in top if not by_name(n)["folder"]]
    check("sort_by_name", top == folders + rest and folders == sorted(folders, key=str.lower) and rest == sorted(rest, key=str.lower), str(top))
    # the data of a drag that leaves the panel: one item = count 1 + one address
    import base64
    data = call("beginDrag", uid("Main"))
    raw = base64.b64decode(data) if data else b""
    call("endDrag")
    check("drag_data", len(raw) == 12 and raw[:4] == bytes([0, 0, 0, 1]) and backend().property("nativePanel") is not None, "%r %r" % (data, raw))
    # the same data read back (the Outliner does this for a source dropped on a layer's source input)
    import sys
    names = sys.modules["sp_backend"].names_for_drag(data)
    check("drag_data_names", names == [by_name("Main")["unique"]] and sys.modules["sp_backend"].names_for_drag("AAAAAQAAAAAAAAAB") == [], str(names))
    saved = backend().save_project()
    check("project_state_no_empty_text", "" not in saved["order"] and "<root>" in saved["order"] and "" not in saved["expanded"], str(list(saved["order"])))
    call("clearSelection")
    call("expandAll", True)
    refresh()


def s_cap():
    capture("01_tree.png")
    # a real drag with the mouse: Hero into the folder Bin (the middle of a folder row = into)
    src, dst = name_area(uid("Hero")), row_item(uid("Bin"))
    S["mouse_ok"] = src is not None and dst is not None
    if S["mouse_ok"]:
        drag(src, QPointF(12, src.height() / 2), dst, QPointF(60, dst.height() / 2))


def s_mouse():
    refresh()
    check("mouse_drag_into_folder", S["mouse_ok"] and py_parent("Hero") == "Bin", "%s parent %s tree %s" % (S["mouse_ok"], py_parent("Hero"), tree()))
    # a click on a name selects on release
    area = name_area(uid("Main"))
    pt = area.mapToScene(QPointF(10, area.height() / 2))
    mouse(area.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    pressed_sel = list(state()["sel"])
    mouse(area.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    check("click_selects_on_release", pressed_sel == [] and state()["sel"] == [by_name("Main")["unique"]], "%s then %s" % (pressed_sel, state()["sel"]))
    # a rectangle drawn over three rows, starting right of the names
    all_rows = rows()
    first, third = row_item(all_rows[1]["uid"]), row_item(all_rows[3]["uid"])
    x = first.width() - 30
    drag(first, QPointF(x, first.height() / 2), third, QPointF(x - 80, third.height() / 2))
    want = [r["unique"] for r in all_rows[1:4]]
    check("rectangle_selection", set(state()["sel"]) == set(want), "%s want %s" % (state()["sel"], want))
    native = set(json.loads(backend()._call("selected")))
    check("rectangle_selection_pushed", native == set(want), str(native))


def s_cap2():
    capture("02_rectangle_selected.png")
    # files dropped from the file manager onto a folder
    from PySide6.QtCore import QUrl
    n = len(S["proj"].getAllProjectItems())
    ok = call("importUrls", [QUrl.fromLocalFile(S["paths"]["Dropped.png"])], uid("Bin"), True)
    S["dropped"] = (ok, n)


def s_dropped():
    refresh(2)
    ok, n = S["dropped"]
    now = len(S["proj"].getAllProjectItems())
    new = [r for r in rows() if "Dropped" in r["state"]["name"]]
    check("files_dropped_in", ok is True and now == n + 1 and len(new) == 1 and py_parent(new[0]["state"]["name"]) == "Bin",
          "%s %d -> %d %s" % (ok, n, now, [(r["state"]["name"], r["depth"]) for r in new]))
    # remove: an empty folder
    call("clearSelection")
    gone = call("newFolder")
    refresh()
    S["n_remove"] = len(S["proj"].getAllProjectItems()) - 1
    S["gone"] = gone
    call("select", gone, False, False)
    call("removeSelected")


def s_removed():
    refresh(2)
    check("remove", len(S["proj"].getAllProjectItems()) == S["n_remove"] and not any(r["uid"] == S["gone"] for r in rows()),
          "%d items, wanted %d; %s" % (len(S["proj"].getAllProjectItems()), S["n_remove"], tree()))
    # the order and the open folders are what the project keeps
    saved = backend().save_project()
    check("project_state", isinstance(saved.get("order"), dict) and len(saved["order"]) >= 2 and len(saved.get("expanded", [])) >= 2, str(saved)[:300])


# ---------------------------------------------------------------- a small EXR writer
# Uncompressed scanline OpenEXR, 16-bit float, one part. Layers are channel name prefixes
# ("diffuse.R"), which is how render engines store passes in a multi-layer file.

def _exr_attr(name, kind, data):
    return name.encode() + b"\0" + kind.encode() + b"\0" + struct.pack("<i", len(data)) + data


def write_exr(path, layers, width=64, height=36, tint=0.0):
    """layers: {layer name or "": (r, g, b[, a])}."""
    values = {}
    for layer, col in layers.items():
        for c, v in zip("RGBA", col):
            values[(layer + "." if layer else "") + c] = min(1.0, v + tint)
    channels = sorted(values)
    chlist = b"".join(n.encode() + b"\0" + struct.pack("<iB3xii", 1, 0, 1, 1) for n in channels) + b"\0"
    box = struct.pack("<4i", 0, 0, width - 1, height - 1)
    head = b"\x76\x2f\x31\x01" + struct.pack("<i", 2)
    head += _exr_attr("channels", "chlist", chlist) + _exr_attr("compression", "compression", b"\0")
    head += _exr_attr("dataWindow", "box2i", box) + _exr_attr("displayWindow", "box2i", box)
    head += _exr_attr("lineOrder", "lineOrder", b"\0") + _exr_attr("pixelAspectRatio", "float", struct.pack("<f", 1.0))
    head += _exr_attr("screenWindowCenter", "v2f", struct.pack("<2f", 0.0, 0.0))
    head += _exr_attr("screenWindowWidth", "float", struct.pack("<f", 1.0)) + b"\0"
    line = b"".join(struct.pack("<%de" % width, *([values[c]] * width)) for c in channels)
    rows_ = [struct.pack("<ii", y, len(line)) + line for y in range(height)]
    at = len(head) + 8 * height
    table = b""
    for r in rows_:
        table += struct.pack("<Q", at)
        at += len(r)
    with open(path, "wb") as f:
        f.write(head + table + b"".join(rows_))


def comp_named(name):
    item = next((it for it in S["proj"].getAllProjectItems() if it.getDisplayName() == name), None)
    comp = item.getMainEffectInstance() if item is not None else None
    K.extend([item, comp])
    return comp if isinstance(comp, Autograph.Composition) else None


def layer_info(comp):
    """[(layer name, name of the project item it shows, its reader's output part)], bottom layer first."""
    out = []
    for L in comp.getLayers():
        gen = L.param("source").getGeneratorEffect(0)
        K.extend([L, gen])
        item = gen.getProjectItem() if gen is not None else None
        part = None
        try:
            part = str(gen.param("outputPart").getValues(INV)[0])
        except Exception:
            pass
        out.append((L.getDisplayName(), item.getDisplayName() if item is not None else None, part))
    return out


def click(item, button=Qt.LeftButton):
    win = item.window()
    pt = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    mouse(win, QEvent.MouseButtonPress, pt, button, button)
    mouse(win, QEvent.MouseButtonRelease, pt, button, Qt.NoButton)


def shown(object_name):
    for it in all_items():
        if it.objectName() == object_name and it.isVisible():
            return it
    return None


def s_exr_scene():
    proj = S["proj"]
    media = os.path.join(OUT, "media")
    passes = {"": (0.8, 0.2, 0.1, 1.0), "diffuse": (0.1, 0.6, 0.1), "specular": (0.1, 0.1, 0.7), "emission": (0.5, 0.5, 0.0)}
    for i in (0, 1, 2):      # from frame 0: Autograph reports a missing file for the frame at time 0 otherwise
        write_exr(os.path.join(media, "Beauty.%04d.exr" % i), passes, tint=0.05 * i)
    write_exr(os.path.join(media, "Flat.exr"), {"": (0.2, 0.3, 0.4, 1.0)})
    beauty = proj.importFootage(os.path.join(media, "Beauty.0000.exr"), True, None, True)
    # the API imports one frame; a path with a # per digit makes the reader a sequence
    beauty.param("inputFile").setValue(os.path.join(media, "Beauty.####.exr"), INV, 0, True)
    beauty.getProjectItem().setDisplayName("Beauty.####.exr")
    flat = proj.importFootage(os.path.join(media, "Flat.exr"), False, None, True)
    flat.getProjectItem().setDisplayName("Flat.exr")
    K.extend([beauty, flat])
    S["imports"] = []
    backend()._import_hook = S["imports"].append


def s_menus():
    refresh(2)
    b = backend()
    names = [n for n, _d in tree()]
    # the empty area: only what makes or imports something, "Import Files" with its kinds
    menu = [dict(m) for m in call("itemMenu", 0)]
    ids = [m["id"] for m in menu]
    imp = next((m for m in menu if m["id"] == "import"), {})
    kinds = [dict(k)["id"] for k in imp.get("sub") or []]
    check("menu_empty_area", ids[:4] == ["newComp", "import", "newFolder", "newAudio"] and "rename" not in ids and "comps" not in ids, str(ids))
    check("menu_import_kinds", "import:importImageSequence" in kinds and "import:importImageVideo" in kinds and len(kinds) >= 5
          and all(dict(k)["label"] for k in imp.get("sub") or []), str(imp.get("sub")))
    # one source
    call("select", uid("Plate A.png"), False, False)
    menu = [dict(m) for m in call("itemMenu", uid("Plate A.png"))]
    ids = [m["id"] for m in menu]
    labels = {m["id"]: m["label"] for m in menu}
    check("menu_one_source", ids[:3] == ["comps", "compSel", ""] and labels["comps"] == "Composition from Source" and "compPasses" not in ids
          and "renderQueue" not in ids and ids.index("rename") < ids.index("newComp") < ids.index("import") < ids.index("newFolder") < ids.index("newAudio"),
          str([(m["id"], m["label"]) for m in menu]))
    # a source, a composition, a source: selected in this order
    call("select", uid("Plate A.png"), False, False)
    call("select", uid("Main"), True, False)
    call("select", uid("Plate B.png"), True, False)
    menu = [dict(m) for m in call("itemMenu", uid("Plate B.png"))]
    ids = [m["id"] for m in menu]
    labels = {m["id"]: m["label"] for m in menu}
    check("menu_mixed_selection", ids[:5] == ["comps", "compSel", "", "renderQueue", ""] and labels["comps"] == "Compositions from Sources (3)" and "toFolder" in ids
          and labels["compSel"] == "Composition from Selection" and labels["renderQueue"] == "Add Composition to Render Queue",
          str([(m["id"], m["label"]) for m in menu]))
    # the passes entry: only for the EXR that has more than one
    seen = {}
    for name in ("Beauty.####.exr", "Flat.exr", "Plate A.png", "Main"):
        call("select", uid(name), False, False)
        seen[name] = "compPasses" in [dict(m)["id"] for m in call("itemMenu", uid(name))]
    beauty = b._by_uid.get(uid("Beauty.####.exr"))
    S["parts"] = list(b._passes(beauty))
    check("menu_passes_only_for_multi_pass_exr", seen == {"Beauty.####.exr": True, "Flat.exr": False, "Plate A.png": False, "Main": False}
          and len(S["parts"]) == 4, "%s parts %s" % (seen, S["parts"]))
    check("exr_is_a_sequence", "64x36" in by_name("Beauty.####.exr")["state"]["info"] and "00:00:00:03" in by_name("Beauty.####.exr")["state"]["info"],
          by_name("Beauty.####.exr")["state"]["info"])
    # one composition from the selection: the first selected is the top layer
    call("select", uid("Plate A.png"), False, False)
    call("select", uid("Main"), True, False)
    call("select", uid("Plate B.png"), True, False)
    before = set(n for n, _d in tree())
    made = call("compFromSelection")
    refresh(2)
    new = [n for n, _d in tree() if n not in before]
    comp = comp_named(new[0]) if len(new) == 1 else None
    info = layer_info(comp) if comp is not None else []
    order = [n for n, _d in tree()]
    check("composition_from_selection", made == 3 and comp is not None and [x[1] for x in info] == ["Plate B.png", "Main", "Plate A.png"]
          and tuple(comp.getFormat()[:2]) == (640, 360) and order.index(new[0]) == order.index("Plate A.png") + 1
          and state()["sel"] == [by_name(new[0])["unique"]],
          "made %s new %s layers %s format %s sel %s" % (made, new, info, comp.getFormat() if comp is not None else None, state()["sel"]))
    S["sel_comp"] = new[0] if new else ""
    # the selected compositions into the render queue
    rm = S["proj"].getRenderManager()
    K.append(rm)
    n0 = rm.getNumRenders()
    msgs = S["msgs"]
    m0 = len(msgs)
    call("select", uid("Main"), False, False)
    if S["sel_comp"]:
        call("select", uid(S["sel_comp"]), True, False)
    call("select", uid("Plate A.png"), True, False)
    added = call("addToRenderQueue")
    check("add_to_render_queue", added == 2 and rm.getNumRenders() == n0 + 2 and len(msgs) == m0 + 1 and "2 compositions" in msgs[-1],
          "added %s renders %d -> %d messages %s" % (added, n0, rm.getNumRenders(), msgs[m0:]))
    # Autograph's own "Create Composition from EXR passes", through the Project panel's menu
    call("select", uid("Beauty.####.exr"), False, False)
    S["before_passes"] = set(n for n, _d in tree())
    S["passes_made"] = call("compFromPasses")


def s_passes():
    refresh(2)
    b = backend()
    new = [n for n, _d in tree() if n not in S["before_passes"]]
    comp = comp_named(new[0]) if len(new) == 1 else None
    info = layer_info(comp) if comp is not None else []
    order = [n for n, _d in tree()]
    check("composition_from_passes_native", S["passes_made"] == 4 and comp is not None and new == ["Beauty"]
          and sorted(x[2] for x in info) == sorted(S["parts"]) and all(x[1] == "Beauty.####.exr" for x in info)
          and tuple(comp.getFormat()[:2]) == (64, 36) and order.index("Beauty") == order.index("Beauty.####.exr") + 1
          and state()["sel"] == [by_name("Beauty")["unique"]] and b._pending_passes is None,
          "made %s new %s layers %s format %s sel %s order %s pending %s" % (S["passes_made"], new, info, comp.getFormat() if comp is not None else None,
                                                                            state()["sel"], order, b._pending_passes))
    report["passes_native_layers"] = info
    # the same built by the panel (what happens when the Project panel's command is not there)
    b._native_passes = False
    call("select", uid("Beauty.####.exr"), False, False)
    before = set(order)
    made = call("compFromPasses")
    b._native_passes = True
    refresh(2)
    new = [n for n, _d in tree() if n not in before]
    comp = comp_named(new[0]) if len(new) == 1 else None
    info = layer_info(comp) if comp is not None else []
    check("composition_from_passes_own", made == 4 and comp is not None and new == ["Beauty 2"]
          and [x[2] for x in info] == S["parts"] and [x[0] for x in info] == S["parts"] and all(x[1] == "Beauty.####.exr" for x in info)
          and tuple(comp.getFormat()[:2]) == (64, 36) and state()["sel"] == [by_name("Beauty 2")["unique"]],
          "made %s new %s layers %s sel %s" % (made, new, info, state()["sel"]))
    # a real right click on a source, then a real click on "Import Files"
    call("select", uid("Plate A.png"), False, False)
    area = name_area(uid("Plate A.png"))
    click(area, Qt.RightButton)


def s_menu_click():
    entry = shown("spMenu_import")
    S["menu_open"] = entry is not None and shown("spMenu_comps") is not None and shown("spMenu_compSel") is not None
    if entry is not None:
        click(entry)


def s_menu_sub():
    cap = S["proj"].screenCaptureMainWindow()
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, "05_menu_window.png"))
    sub = shown("spSub_import:importImageSequence")
    check("menu_opens_with_side_list", S["menu_open"] and sub is not None and shown("spMenu_import") is not None,
          "menu %s sub entry %s" % (S["menu_open"], sub is not None))
    if sub is not None:
        click(sub)
    check("import_kind_chosen_by_click", S["imports"] == ["importImageSequence"] and shown("spMenu_import") is None
          and shown("spSub_import:importImageSequence") is None,
          "%s list open %s side list open %s" % (S["imports"], shown("spMenu_import") is not None, shown("spSub_import:importImageSequence") is not None))
    # the toolbar's button opens the same kinds
    click(find(object_name="spImport"))


def s_menu_button():
    kind = shown("spMenu_import:importImageVideo")
    if kind is not None:
        click(kind)
    check("import_button_lists_kinds", kind is not None and S["imports"] == ["importImageSequence", "importImageVideo"], str(S["imports"]))
    backend()._import_hook = None
    call("setFilter", "plate")


_OWN_HELPER = b"""
import QtQuick
QtObject {
    property QtObject bridge: null
    property QtObject item: null
    property string out: ""
    function pick(u) { item = bridge.found[u] ? bridge.found[u] : null; out = "" + item }
}
"""


def s_ownership():
    """The project items the bridge holds must not be the QML engine's to delete (see
    SpNativeBridge.qml, OWNERSHIP)."""
    from PySide6.QtCore import QByteArray, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    bk = backend()
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(_OWN_HELPER), QUrl("test_own_helper.qml"))
    helper = comp.create()
    K.extend([comp, helper])
    helper.setProperty("bridge", bk._bridge)
    seen = []
    for r in rows():
        QMetaObject.invokeMethod(helper, "pick", Q_ARG("QVariant", r["unique"]))
        obj = helper.property("item")
        K.append(obj)
        try:
            seen.append((r["state"]["name"], str(QQmlEngine.objectOwnership(obj)), obj.parent() is not None, str(helper.property("out"))[:40]))
        except Exception as e:
            seen.append((r["state"]["name"], "ERR %s" % e))
    report["ownership"] = seen
    bad = [x for x in seen if "CppOwnership" not in x[1]]
    check("items_owned_by_cpp", len(seen) > 5 and not bad, str(bad or seen[:2]))
    # Many forced refreshes make the QML engine collect its garbage. With items it may delete,
    # Autograph crashed on quit after this: the Exit line of the run then says "crashed".
    for _ in range(80):
        call("refreshNow")


def s_multi():
    """The composition and folder buttons with several items selected,
    "Add to New Folder", a composition from a composition."""
    call("setFilter", "")
    call("setFilterType", "")
    call("goHome")
    call("expandAll", True)
    refresh(2)
    report["multi_rows"] = tree()
    order = [n for n, _d in tree()]
    top, low = sorted(("Plate A.png", "Plate B.png"), key=order.index)
    # selected bottom row first: the rows' order must win
    call("select", uid(low), False, False)
    call("select", uid(top), True, False)
    before = set(order)
    call("newComposition")
    refresh(2)
    new = [n for n, _d in tree() if n not in before]
    comp = comp_named(new[0]) if len(new) == 1 else None
    info = layer_info(comp) if comp is not None else []
    check("comp_button_selection_in_row_order", comp is not None and [x[1] for x in info] == [low, top]
          and state()["sel"] == [by_name(new[0])["unique"]], "new %s layers %s (rows: %s above %s)" % (new, info, top, low))
    # one selected item: still an empty composition
    call("select", uid(top), False, False)
    one = call("newComposition")
    call("expandAll", True)
    refresh(2)
    r1 = [x for x in rows() if x["uid"] == one]
    i1 = S["proj"].getItemByName(r1[0]["unique"]) if r1 else None
    c1 = i1.getMainEffectInstance() if i1 is not None else None
    K.extend([i1, c1])
    check("comp_button_one_selected_is_empty", isinstance(c1, Autograph.Composition) and len(list(c1.getLayers())) == 0, "new %s" % r1)
    # a composition of its own for a selected composition
    call("select", uid("Main"), False, False)
    labels = {dict(m)["id"]: dict(m)["label"] for m in call("itemMenu", uid("Main"))}
    before = set(x["unique"] for x in rows())
    made = call("compsFromSelection")
    refresh(2)
    new2 = [x["unique"] for x in rows() if x["unique"] not in before]
    i2 = S["proj"].getItemByName(new2[0]) if len(new2) == 1 else None
    c2 = i2.getMainEffectInstance() if i2 is not None else None
    K.extend([i2, c2])
    info2 = layer_info(c2) if c2 is not None else []
    main = comp_named("Main")
    check("composition_from_composition", made == 1 and c2 is not None and [x[1] for x in info2] == ["Main"] and "comps" in labels
          and tuple(c2.getFormat()[:2]) == tuple(main.getFormat()[:2]) and abs(float(c2.duration) - float(main.duration)) < 1e-6,
          "made %s new %s layers %s menu %s main %s sel %s" % (made, new2, info2, labels, uid("Main"), state()["sel"]))
    # the folder button with several selected: they go into the new folder, which takes the first one's place
    order = [n for n, _d in tree()]
    was_parent = py_parent(top)
    at = order.index(top)
    call("select", uid(low), False, False)
    call("select", uid(top), True, False)
    fid = call("newFolder")
    refresh(2)
    r = [x for x in rows() if x["uid"] == fid]
    fname = r[0]["state"]["name"] if r else "?"
    order2 = [n for n, _d in tree()]
    check("folder_button_takes_selection", len(r) == 1 and r[0]["folder"] and py_parent(top) == fname and py_parent(low) == fname
          and py_parent(fname) == was_parent and order2.index(fname) == at and order2[at + 1:at + 3] == [top, low]
          and state()["sel"] == [r[0]["unique"]], "folder %s parents %s %s rows %s" % (r, py_parent(top), py_parent(low), order2))
    if r:
        call("rename", fid, "Plates")
    # the right-click entry, also with one item
    call("select", uid("Main"), False, False)
    n0 = len(S["proj"].getAllProjectItems())
    call("itemAction", uid("Main"), "toFolder")
    refresh(2)
    sel = state()["sel"]
    f2 = next((x for x in rows() if [x["unique"]] == sel), None)
    check("add_to_new_folder_menu", f2 is not None and f2["folder"] and py_parent("Main") == f2["state"]["name"]
          and len(S["proj"].getAllProjectItems()) == n0 + 1, "parent of Main %s items %d -> %d selected %s" % (py_parent("Main"), n0, len(S["proj"].getAllProjectItems()), f2))
    if f2 is not None:
        call("rename", f2["uid"], "Main bin")
    # one selected folder: the folder button still makes an empty folder inside it
    call("select", uid("Plates"), False, False)
    f3 = call("newFolder")
    refresh(2)
    r3 = [x for x in rows() if x["uid"] == f3]
    i3 = S["proj"].getItemByName(r3[0]["unique"]) if r3 else None
    p3 = i3.getParentItem() if i3 is not None else None
    K.extend([i3, p3])
    check("folder_button_one_selected_is_empty", p3 is not None and p3.getDisplayName() == "Plates" and py_parent(top) == "Plates",
          "%s in %s" % (r3, p3.getDisplayName() if p3 is not None else None))
    if r3:
        call("rename", f3, "Empty bin")
    call("clearSelection")
    refresh()


def s_cap3():
    capture("03_filtered.png")
    call("setFilter", "")
    p = panel()
    if p is not None:
        p.maximized = False


def s_cap_docked():
    root = find(object_name=ROOT_NAME)
    report["docked_size"] = [root.width(), root.height()]
    capture("04_docked.png")


def s_finish():
    report["messages"] = list(S.get("msgs", []))
    report["finished"] = True
    flush()
    b = backend()
    before = b.save_project() if b is not None else {}
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    # The closed project's order of the items is not the next project's (its items have the
    # same unique names): the panel drops it with the project.
    after = b.save_project() if b is not None else {}
    check("order_dropped_with_the_project", bool(before.get("order")) and after.get("order") == {} and after.get("expanded") == [],
          "before the close %s, after it %s" % (str(before)[:200], str(after)[:200]))
    QTimer.singleShot(800, QCoreApplication.quit)


def _cols():
    return [c[0] for c in state()["columns"]]


def _hdr(title):
    return find(object_name="spHeader_" + title)


def s_sequences1():
    """Stills into image sequences: two sequences of three frames, one of them in a folder, a
    lone numbered file and a second frame of the first sequence. Each is imported as one still."""
    from PySide6.QtGui import QColor, QImage
    proj = S["proj"]
    media = os.path.join(OUT, "media", "seq")
    os.makedirs(media, exist_ok=True)
    names = ["walk.%04d.png" % i for i in (1, 2, 3)] + ["run_%02d.png" % i for i in (7, 8, 9)] + ["lonely.0001.png"]
    for n in names:
        img = QImage(96, 54, QImage.Format_RGB32)
        img.fill(QColor("#335577"))
        img.save(os.path.join(media, n))
    folder = proj.createFolder(None, True)
    folder.setDisplayName("Shots")
    K.append(folder)
    for n, parent, label in (("walk.0001.png", None, "walk.0001.png"), ("walk.0002.png", None, "walk.0002.png"),
                             ("run_07.png", folder, "My Run"), ("lonely.0001.png", None, "lonely.0001.png")):
        eff = proj.importFootage(os.path.join(media, n), False, parent, True)
        eff.getProjectItem().setDisplayName(label)
        K.append(eff)
        S.setdefault("seq_effs", {})[label] = eff
    S["seq_media"] = media


def _input_file(label):
    return str(S["seq_effs"][label].param("inputFile").getValues(INV)[0]).replace(os.sep, "/")


def s_sequences2():
    refresh(2)
    b = backend()
    media = S["seq_media"].replace(os.sep, "/")

    def label_for(*picked):
        call("clearSelection")
        for i, n in enumerate(picked):
            call("select", uid(n), i > 0, False)
        entry = [dict(e) for e in call("itemMenu", uid(picked[0])) if dict(e)["id"] == "toSequence"]
        return entry[0]["label"] if entry else ""
    seen = {"one": label_for("walk.0001.png"), "lonely": label_for("lonely.0001.png"), "plain": label_for("Plate A.png"),
            "comp": label_for("Main"), "many": label_for("walk.0001.png", "walk.0002.png", "Shots", "lonely.0001.png")}
    check("sequence_menu", seen == {"one": "Convert to Image Sequence", "lonely": "", "plain": "", "comp": "",
                                    "many": "Convert to Image Sequences (2)"}, str(seen))
    # the whole selection at once: two frames of one sequence, a folder with another, a lone file
    S["seq_messages"] = []
    b.message.connect(S["seq_messages"].append)
    n = call("toImageSequences")
    files = {k: _input_file(k) for k in ("walk.0001.png", "walk.0002.png", "My Run", "lonely.0001.png")}
    check("sequence_files", n == 2 and files == {"walk.0001.png": media + "/walk.####.png", "walk.0002.png": media + "/walk.0002.png",
                                                 "My Run": media + "/run_##.png", "lonely.0001.png": media + "/lonely.0001.png"},
          "%s %s" % (n, files))


def s_sequences3():
    if not (by_name("Shots") or {}).get("state", {}).get("expanded"):
        call("toggleExpanded", uid("Shots"))
    refresh(3)
    b = backend()
    names = [r["state"]["name"] for r in rows()]
    cells = {r["state"]["name"]: dict(r["state"].get("cells") or {}) for r in rows()}
    info = {k: (by_name(k) or {}).get("state", {}).get("info", "") for k in ("walk.####.png", "My Run", "walk.0002.png")}
    check("sequence_named_and_read", "walk.####.png" in names and "walk.0001.png" not in names and "My Run" in names
          and "00:00:00:03" in info["walk.####.png"] and "00:00:00:03" in info["My Run"] and "00:00:00:03" not in info["walk.0002.png"],
          "%s | %s" % ([n for n in names if "walk" in n or "Run" in n], info))
    check("sequence_message", any("2 images" in m for m in S.get("seq_messages", [])), str(S.get("seq_messages")))
    # nothing left to convert in that selection (the second frame's sequence is in the project
    # already); a second go changes nothing
    again = call("toImageSequences")
    check("sequence_only_once", again == 0 and _input_file("walk.0002.png").endswith("walk.0002.png"), str(again))
    report["sequence_cells"] = {k: cells.get(k) for k in ("walk.####.png", "My Run")}
    call("clearSelection")


def _preview():
    """What the preview shows: SpPreview.qml's debugState."""
    from PySide6.QtCore import Q_RETURN_ARG
    loader = find(object_name="spPreview")
    item = loader.childItems()[0] if loader is not None and loader.childItems() else None
    raw = QMetaObject.invokeMethod(item, "debugState", Q_RETURN_ARG("QVariant")) if item is not None else None
    st = json.loads(str(raw)) if raw else {}
    st["keys"] = {x["k"]: x["v"] for x in st.get("lines", [])}
    return st


def s_preview1():
    """The preview: a composition inside a folder for later, then a still at the top level."""
    folder = S["proj"].createFolder(None, True)
    folder.setDisplayName("Comps")
    comp = S["proj"].createComposition(folder, True)
    comp.getProjectItem().setDisplayName("Inner")
    layer = Autograph.Layer2D()
    comp.addLayer(layer, True)
    gen = Autograph.Effect("Autograph.CheckerboardGenerator")
    layer.param("source").setGeneratorEffect(gen, 0, True)
    K.extend([folder, comp, layer, gen])
    S["inner"] = (comp, layer)
    call("setFilter", "")
    call("setFilterType", "")
    call("goHome")
    refresh(2)
    call("expandAll", True)
    refresh()
    call("select", uid("Plate A.png"), False, False)
    refresh()


def s_preview2():
    st = _preview()
    check("preview_still", st.get("picture") and st["drawn"] and st["title"] == "Plate A.png" and st["keys"].get("Size", "").startswith("640")
          and st["source"].endswith("Plate A.png") and abs(st["w"] / st["h"] - 640 / 360) < 0.05 and not st["icon"], str(st))
    capture("10_preview_still.png")
    call("select", uid("Inner"), False, False)
    refresh(3)


def s_preview3():
    st = _preview()
    s2 = state()
    check("preview_nested_comp", st.get("picture") and st["drawn"] and "Functor" in st["source"] and st["keys"].get("Layers") == "1"
          and "1920x1080" in st["keys"].get("Size", ""), str(st))
    check("preview_keeps_selection", s2["sel"] == [by_name("Inner")["unique"]], str(s2["sel"]))
    capture("11_preview_comp.png")
    # opened in the Timeline, as when somebody works on it
    S["tl"].activeComposition = S["inner"][0]


def s_preview3a():
    refresh()
    st = _preview()
    S["preview_renders"] = st["renders"]
    S["inner"][1].param("opacity").setValue(0.2, INV, 0, True)


def s_preview3b():
    st = _preview()
    check("preview_follows_edit", st["renders"] > S["preview_renders"] and st["drawn"], "%s then %s" % (S["preview_renders"], st["renders"]))
    capture("14_preview_after_edit.png")
    S["tl"].activeComposition = S["comp"]
    S["inner"][0].setFormat(1080, 1920, 1.0)        # portrait: the picture takes that shape
    call("select", uid("Plate B.png"), False, False)
    refresh(3)


def s_preview4():
    st = _preview()
    check("preview_nested_still", st.get("picture") and st["drawn"] and st["source"].replace("\\", "/").endswith("Plate B.png"), str(st))
    seq = next((r["state"]["name"] for r in rows() if "walk" in r["state"]["name"] and "#" in r["state"]["name"]), None)
    S["preview_seq"] = seq
    call("select", uid(seq or "Inner"), False, False)
    refresh(3)


def s_preview5():
    st = _preview()
    check("preview_sequence", S["preview_seq"] is not None and st.get("picture") and st["drawn"], str(st))
    capture("12_preview_sequence.png")
    S["preview_nested_seq"] = "My Run"
    call("select", uid("My Run"), False, False)
    refresh(3)


def s_preview6():
    st = _preview()
    check("preview_nested_sequence", st.get("picture") and st["drawn"], str(st))
    call("select", uid("Plate A.png"), False, False)
    call("select", uid("Main"), True, False)
    call("select", uid("Inner"), True, False)
    refresh()


def s_preview7():
    st = _preview()
    check("preview_several", st.get("multi") is True and not st["picture"] and not st["icon"] and st["title"] == "3 items selected"
          and st["keys"].get("Composition") == "2", str(st))
    capture("13_preview_several.png")
    call("select", uid("Comps"), False, False)
    refresh()
    st = _preview()
    check("preview_folder", st["icon"] and not st["picture"] and st["keys"].get("Holds") == "1 item", str(st))
    call("clearSelection")
    refresh()
    st = _preview()
    check("preview_nothing", st["count"] == 0 and st["title"] == "Nothing selected" and not st["icon"] and not st["multi"], str(st))
    lst, b = find(object_name="spList"), backend()
    top = lst.y()
    click(find(object_name="spPreviewToggle"))
    refresh()
    off = (b.property("previewOn"), lst.y() < top - 50, b.save_state()["preview"])
    b.load_state({"columns": [list(c) for c in b._cols], "preview": True})
    refresh()
    check("preview_toggle", off == (False, True, False) and b.property("previewOn") is True and abs(lst.y() - top) < 1, "%s, list at %s then %s" % (off, top, lst.y()))
    refresh()
    call("select", uid("Inner"), False, False)
    refresh(3)
    for _ in range(6):
        QCoreApplication.processEvents()
    st = _preview()
    check("preview_portrait", abs(st["w"] / st["h"] - 1080 / 1920) < 0.05 and "1080x1920" in st["keys"].get("Size", ""), str(st))
    call("select", uid("Inner"), False, False)      # left selected, with its picture, until the project closes
    refresh()


def s_columns1():
    """The column titles are reordered by dragging; a right click opens a list
    with check marks that stays open."""
    call("goHome")
    refresh()
    check("columns_default", _cols() == ["Name", "Type", "File Size"], str(_cols()))
    t, f = _hdr("Type"), _hdr("File Size")
    check("column_titles", t is not None and f is not None and _hdr("Name") is not None, "title items")
    # Type dragged to the right half of File Size: it goes behind it
    drag(t, QPointF(t.width() / 2, t.height() / 2), f, QPointF(f.width() * 0.8, f.height() / 2))
    check("column_drag_reorders", _cols() == ["Name", "File Size", "Type"], str(_cols()))
    # Name dragged to the far right: the tree moves with it
    n = _hdr("Name")
    last = _hdr("Type")
    drag(n, QPointF(40, n.height() / 2), last, QPointF(last.width() - 4, last.height() / 2))
    root = find(object_name=ROOT_NAME)
    check("column_name_moves", _cols() == ["File Size", "Type", "Name"] and root.property("nameX") > 100, "%s nameX %s" % (_cols(), root.property("nameX")))
    capture("06_columns_moved.png")
    call("moveColumn", "Name", 0)
    call("moveColumn", "Type", 1)
    check("columns_back", _cols() == ["Name", "Type", "File Size"], str(_cols()))
    # right click on a title
    t = _hdr("Type")
    pt = t.mapToScene(QPointF(t.width() / 2, t.height() / 2))
    mouse(t.window(), QEvent.MouseButtonPress, pt, Qt.RightButton, Qt.RightButton)
    mouse(t.window(), QEvent.MouseButtonRelease, pt, Qt.RightButton, Qt.NoButton)
    menu = [(e["label"], e["checked"], e["off"]) for e in call("columnMenu")]
    report["column_menu"] = menu
    check("column_menu_all", [m[0] for m in menu] == ["Name", "Type", "File Size", "Start TC", "End TC", "Duration", "Resolution", "Framerate",
                                                    "Sample-Rate", "Format", "Video Codec", "Image Bit-Depth", "Audio Channels", "Audio Bit-Depth",
                                                    "Audio Codec", "File Path"] and menu[0] == ("Name", True, True) and menu[3][1] is False, str(menu))


def _menu_click(title):
    e = find(object_name="spMenu_" + title)
    if e is None:
        return False
    pt = e.mapToScene(QPointF(e.width() / 2, e.height() / 2))
    mouse(e.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(e.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    return True


def _popup_open():
    p = find(object_name="spListPopup")
    return bool(p is not None and p.property("visible"))


def s_columns2():
    ok = _menu_click("Resolution")
    check("column_menu_click_adds", ok and _cols() == ["Name", "Type", "File Size", "Resolution"], "%s %s" % (ok, _cols()))


def s_columns3():
    # the list is still there: a second and a third click without opening it again
    ok = _menu_click("File Path")
    ok2 = _menu_click("File Size")
    check("column_menu_stays_open", ok and ok2 and _cols() == ["Name", "Type", "Resolution", "File Path"], "%s %s %s" % (ok, ok2, _cols()))
    cells = {r["state"]["name"]: r["state"].get("cells") for r in rows()}
    png = next((v for k, v in cells.items() if k.endswith(".png")), None)
    report["column_cells"] = png
    check("column_cells", png is not None and "x" in (png.get("Resolution") or "") and (png.get("File Path") or "").lower().endswith(".png")
          and "File Size" not in png, str(png))
    capture("07_columns_menu.png")
    saved = backend().save_state()
    check("columns_saved", [c[0] for c in saved.get("columns", [])] == _cols(), str(saved))
    lp = find(object_name=ROOT_NAME)
    QMetaObject.invokeMethod(lp, "closeLists")
    w0 = dict(state()["columns"])
    call("setColumnWidth", "Type", w0["Type"] + 40)
    w1 = dict(state()["columns"])
    check("column_resize_takes_from_next", abs(w1["Type"] - w0["Type"] - 40) < 1 and abs(w1["Resolution"] - w0["Resolution"] + 40) < 1
          and w1["Name"] == w0["Name"], "%s -> %s" % (w0, w1))
    backend().load_state({"columns": [["Name", 280], ["Type", 110], ["File Size", 110]]})
    refresh()
    check("columns_loaded", _cols() == ["Name", "Type", "File Size"], str(_cols()))


def s_scroll1():
    """The list scrolls while an item is dragged at its lower edge."""
    call("setFilter", "")
    call("goHome")
    for i in range(45):
        c = S["proj"].createComposition(None, True)
        c.setDisplayName("Fill%02d" % i)
        K.append(c)
    refresh(3)


def s_scroll2():
    from PySide6.QtCore import QPointF
    lst = find(object_name="spList")
    lst.setProperty("contentY", lst.property("originY"))
    first = rows()[0]
    S["scroll_first"] = first["uid"]
    S["scroll_y0"] = lst.property("contentY")
    report["scroll_list"] = [lst.height(), lst.property("contentHeight"), len(rows())]
    name = find(object_name="spName_%d" % first["uid"])
    win = name.window()
    p0 = name.mapToScene(QPointF(name.width() / 2, name.height() / 2))
    p1 = QPointF(p0.x(), lst.mapToScene(QPointF(0, lst.height() - 4)).y())
    S["scroll_pt"] = p1
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.1, 0.3, 0.7, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)


def s_scroll3():
    lst = find(object_name="spList")
    y1 = lst.property("contentY")
    root = find(object_name=ROOT_NAME)
    mark = (root.property("dropWhere"), root.property("dragging"))
    mouse(lst.window(), QEvent.MouseButtonRelease, S["scroll_pt"], Qt.LeftButton, Qt.NoButton)
    refresh(3)
    uids = [r["uid"] for r in rows()]
    at = uids.index(S["scroll_first"]) if S["scroll_first"] in uids else -1
    check("scroll_overflow", report["scroll_list"][1] > report["scroll_list"][0] + 100, str(report["scroll_list"]))
    check("item_drag_scrolls", y1 > S["scroll_y0"] + 50 and mark[1] is True, "contentY %s -> %s, %s" % (S["scroll_y0"], y1, mark))
    check("item_drag_drops_far_down", at > 12, "row %d of %d" % (at, len(uids)))


STEPS = [(5000, s_scene), (500, s_open), (800, s_entry), (300, s_escape), (2500, s_ready), (500, s_tree), (1200, s_copy), (600, s_edit),
         (900, s_cap), (600, s_mouse), (900, s_cap2), (1200, s_dropped), (900, s_removed), (900, s_exr_scene), (1500, s_menus), (1500, s_passes), (700, s_menu_click), (900, s_menu_sub), (700, s_menu_button), (500, s_ownership), (900, s_multi), (900, s_cap3), (500, s_sequences1), (1200, s_sequences2), (1500, s_sequences3), (500, s_preview1), (1500, s_preview2), (1800, s_preview3), (1500, s_preview3a), (2500, s_preview3b), (1500, s_preview4), (1500, s_preview5), (1500, s_preview6), (700, s_preview7), (500, s_columns1), (700, s_columns2), (700, s_columns3), (500, s_scroll1), (900, s_scroll2), (1500, s_scroll3), (1200, s_cap_docked), (400, s_finish)]


# Optional: AG_REAL_EXR=<first frame of a real multi-layer EXR sequence> also runs "Create
# Composition from Passes" on that file (it is only read) and notes the result in the report.
REAL_EXR = os.environ.get("AG_REAL_EXR") or ""


def s_real_exr():
    import re
    folder, name = os.path.split(REAL_EXR)
    m = re.search(r"(\d+)(\.exr)$", name, re.I)
    eff = S["proj"].importFootage(REAL_EXR, True, None, True)
    if m:
        eff.param("inputFile").setValue(os.path.join(folder, name[:m.start(1)] + "#" * len(m.group(1)) + m.group(2)), INV, 0, True)
    eff.getProjectItem().setDisplayName("Real.exr")
    K.append(eff)
    call("setFilter", "")
    refresh(2)
    call("select", uid("Real.exr"), False, False)
    b = backend()
    parts = list(b._passes(b._by_uid.get(uid("Real.exr"))))
    report["real_exr"] = {"file": name, "parts": parts, "info": by_name("Real.exr")["state"]["info"],
                          "menu": [dict(x)["label"] for x in call("itemMenu", uid("Real.exr"))][:4]}
    S["real_before"] = set(n for n, _d in tree())
    report["real_exr"]["made"] = call("compFromPasses")
    flush()


def s_real_exr_check():
    refresh(2)
    new = [n for n, _d in tree() if n not in S["real_before"]]
    comp = comp_named(new[0]) if new else None
    report["real_exr"].update(new=new, layers=layer_info(comp) if comp is not None else [], format=str(comp.getFormat()) if comp is not None else "",
                              duration=comp.duration if comp is not None else 0)
    flush()


if REAL_EXR:
    STEPS[-1:-1] = [(800, s_real_exr), (3000, s_real_exr_check)]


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
