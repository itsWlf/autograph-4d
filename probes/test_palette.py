"""End-to-end check of the palettes (pal_backend.py, qml/palette; plus edition), run inside
Autograph with --exe_script by tools\\test-palette.ps1.

Opens palettes through the Panels menu and checks that they dock themselves as strips without a
tab bar, that every button makes the layer it names, that the right-click menu adds, removes and
restyles, that a drag moves a button, that the tab bar is there when it is asked for or when a
second tab needs it, that two palettes hold their own buttons, that all of it is in the file and
the workspace, and that closing a palette leaves Autograph's tab bars as they were. Screenshots,
report.json and the palettes' file go to probes/out/palette.
"""
import ast
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or ".", "palette")
os.makedirs(OUT, exist_ok=True)
STORE = os.path.join(OUT, "palettes_test.json")
PRESETS = os.path.join(OUT, "presets_test.json")
for _f in [STORE, STORE + ".unreadable", PRESETS] + [os.path.join(OUT, n) for n in os.listdir(OUT) if n[:1].isdigit() and n.endswith(".png")]:
    if os.path.exists(_f):
        os.remove(_f)

import ap_live  # noqa: E402
import ap_presets  # noqa: E402
import pal_backend  # noqa: E402
import pal_commands  # noqa: E402
import pal_store  # noqa: E402
import pp_backend  # noqa: E402

pal_store.shared().use_file(STORE)
ap_presets.shared().use_file(PRESETS)

G = "com.leftangle.AppLib."
report = {"steps": [], "errors": [], "checks": {}}
K = []      # everything made here stays referenced
S = {"said": []}

_HELPER = b"""
import QtQuick
import com.leftangle.UICore 1.0 as UICore
QtObject {
    property string out: ""
    property Item button: null
    function isPanels() { out = "no"; try { var m = button.model
        for (var i = 0; m && i < m.entries.length; ++i) if (("" + m.entries[i].entryID).indexOf("com.leftangle.AppLib.ProjectPanel") === 0) out = "yes" } catch (e) { out = "ERR " + e } }
    // open a new panel of the class: the first entry of its sub-menu, inside the plugin's own
    function open(id) { out = "not found"; try { var m = button.model
        for (var i = 0; i < m.entries.length; ++i) { var s = m.entries[i]
            for (var k = 0; s.entries && k < s.entries.length; ++k) { var e = s.entries[k]
                if (("" + e.entryID).indexOf(id) === 0 && e.entries && e.entries.length) { e.entries[0].trigger(); out = s.text + " > " + e.text + " > " + e.entries[0].text; return } } } } catch (e2) { out = "ERR " + e2 } }
    function openNative(id) { out = "not found"; var m = button.model; for (var i = 0; i < m.entries.length; ++i) if (("" + m.entries[i].entryID).indexOf(id) === 0) { m.entries[i].toggle(); out = "opened " + id } }
    function view(o) { for (var p = o; p; p = p.parent) if (("" + p).indexOf("WorkspacePanelTabView_") === 0) return p; return null }
    function info(o) { try { var v = view(o); if (!v) { out = "{}"; return } var sl = v.UICore.SplitLayout
        out = JSON.stringify({ tabs: v.tabs.length, bar: v.tabBarVisible, w: v.width, h: v.height, minimized: sl.minimized, label: v.currentPanel ? v.currentPanel.label : "",
                               orient: sl.layout ? sl.layout.orientation : 0, index: sl.index, drag: sl.layout ? sl.layout.dragState : -1 }) } catch (e) { out = JSON.stringify({ err: "" + e }) } }
    function moveInto(o, other) { try { var v = view(other); var p = o; while (p && !(p.panel !== undefined && p.panel && p.panel.label !== undefined)) p = p.parent
        v.workspace.movePanel(p.panel, v.containerUINode, 1); out = "moved" } catch (e) { out = "ERR " + e } }
    function front(o, i) { view(o).currentIndex = i; out = "" + i }
    function bar(v) { out = v.tabBarVisible + " " + (v.currentPanel ? v.currentPanel.label : "") }
}
"""


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def step(text):
    report["steps"].append(text)
    flush()


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": str(detail)}
    if not ok:
        report["errors"].append("CHECK FAILED %s: %s" % (name, detail))
    flush()


def all_items(root=None):
    out = []
    stack = [root] if root is not None else [r for r in (w.property("contentItem") for w in QGuiApplication.topLevelWindows()) if r is not None]
    while stack:
        it = stack.pop()
        K.append(it)
        out.append(it)
        stack.extend(it.childItems())
    return out


def named(name, root=None):
    return next((i for i in all_items(root) if i.objectName() == name and i.isVisible()), None)


def call(name, *args):
    if "h" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_HELPER), QUrl("test_palette_helper.qml"))
        S["h"] = comp.create()
        K.extend([comp, S["h"]])
        for it in all_items():
            if it.metaObject().className().startswith("MenuBarButton"):
                S["h"].setProperty("button", it)
                QMetaObject.invokeMethod(S["h"], "isPanels")
                if S["h"].property("out") == "yes":
                    break
    QMetaObject.invokeMethod(S["h"], name, *[Q_ARG("QVariant", a) for a in args])
    return str(S["h"].property("out"))


def info(backend):
    return json.loads(call("info", backend._item))


def mouse(kind, item, x, y, button=Qt.LeftButton, held=None):
    win = item.window()
    pos = item.mapToScene(QPointF(x, y))
    if held is None:
        held = button if kind == QEvent.MouseButtonPress else Qt.NoButton
    ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), Qt.NoButton if kind == QEvent.MouseMove else button, held, Qt.NoModifier)
    QCoreApplication.sendEvent(win, ev)


def click(item, button=Qt.LeftButton):
    x, y = item.width() / 2, item.height() / 2
    mouse(QEvent.MouseMove, item, x, y, held=Qt.NoButton)
    mouse(QEvent.MouseButtonPress, item, x, y, button)
    mouse(QEvent.MouseButtonRelease, item, x, y, button)


def capture(name):
    try:
        cap = Autograph.app.getActiveProject().screenCaptureMainWindow()
        cap.waitUntilCaptured(10.0)
        if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
            cap.writeToFile(os.path.join(OUT, name))
        else:
            report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))
    except Exception:
        report["errors"].append("capture %s: %s" % (name, traceback.format_exc()))


def cmds(b):
    return [x["cmd"] for x in b._buttons]


def button(b, cmd):
    return named("palButton_%d" % cmds(b).index(cmd), b._item)


def in_file():
    with open(STORE, encoding="utf-8") as f:
        return {p["id"]: p for p in json.load(f)["palettes"]}


def layers():
    found = list(S["comp"].getLayers())
    K.extend(found)
    return found


def said(b):
    b.message.connect(S["said"].append)


# ---------------------------------------------------------------- steps

def s_open():
    root = os.path.dirname(os.path.abspath(pal_backend.__file__))
    with open(os.path.join(root, "init.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    guarded = {id(n) for i in ast.walk(tree) if isinstance(i, ast.If) and isinstance(i.test, ast.Attribute) and i.test.attr == "PLUS"
               for n in ast.walk(i)}
    loose = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Import) and any(a.name.startswith("pal_") for a in n.names) and id(n) not in guarded]
    others = []
    for f in os.listdir(root):
        if f.endswith(".py") and f != "init.py" and not f.startswith("pal_"):
            with open(os.path.join(root, f), encoding="utf-8") as fh:
                if any(isinstance(n, (ast.Import, ast.ImportFrom)) and any(str(a).startswith("pal_") for a in [getattr(n, "module", "")] + [x.name for x in n.names])
                       for n in ast.walk(ast.parse(fh.read()))):
                    others.append(f)
    reg = [ast.unparse(i.test) for i in ast.walk(tree) if isinstance(i, ast.If)
           for c in i.body if isinstance(c, ast.Expr) and "_make_palette_panel" in ast.unparse(c)]
    check("only_in_plus", not loose and not others and reg == ["pal_backend is not None"],
          "imports outside `if ap_build.PLUS`: %s, in other modules: %s; registered if %s" % (loose, others, reg))
    S["views"] = len([v for v in all_items() if v.metaObject().className().startswith("WorkspacePanelTabView_")])
    step("menu: " + call("open", "com.wolfnimations.autograph.PalettePanel"))
    check("menu_entry", S["h"].property("out") == "Autograph 4D > Palette > New Palette Panel", S["h"].property("out"))


def s_docked():
    found = pal_backend._backends
    check("one_palette", len(found) == 1 and found[0]._shown() and ap_live.get("palette") is found[0], found)
    b = S["b"] = found[0]
    said(b)
    i = info(b)
    check("docked_without_tab_bar", i["tabs"] == 1 and i["bar"] is False and not i["minimized"], i)
    check("narrow_as_its_buttons", i["orient"] == 1 and i["index"] > 0 and 30 < i["w"] < 45, i)
    check("starts_with_the_layer_kinds", b.debugState()["name"] == "Create" and len([c for c in cmds(b) if c != "-"]) == 24
          and not os.path.exists(STORE), b.debugState())
    check("tab_named_after_it", i["label"] == "Create", i)
    capture("1_docked.png")
    click(button(b, "layer:newEmptyLayer"))


def s_no_comp():
    check("no_composition_is_said", S["said"][-1:] == [pal_commands.NO_COMP], S["said"])
    n = named("palNotice") or next((o for o in S["b"]._item.findChildren(__import__("PySide6.QtCore", fromlist=["QObject"]).QObject) if o.objectName() == "palNotice"), None)
    check("notice_shown", n is not None and bool(n.property("visible")), n)
    capture("2_notice.png")
    check("project_buttons", pal_commands.run("project:comp") == "" and pal_commands.run("project:folder") != "", "")
    proj = Autograph.app.getActiveProject()
    tl = proj.getLastFocusedTimelinePanel()
    S.update(proj=proj, tl=tl, comp=tl.activeComposition)
    K.extend([proj, tl, S["comp"]])
    names = [i.getDisplayName() for i in proj.getAllProjectItems()]
    check("new_composition_is_open", S["comp"] is not None and len(names) >= 3, names)
    S["todo"] = [c for c in cmds(S["b"]) if c not in ("-")]
    S["made"], S["bad"] = 0, []


def s_every_button():
    """One real click per call: every button of the default palette."""
    now = layers()
    if S.get("last"):
        if len(now) != S["made"] + 1:
            S["bad"].append("%s: %d -> %d layers" % (S["last"], S["made"], len(now)))
        else:
            old = {x.getUniqueName() for x in S["before"]}
            new = next(x for x in now if x.getUniqueName() not in old)
            S.setdefault("names", []).append((S["last"].split("/")[-1].split(".")[-1], type(new).__name__, new.getDisplayName()))
    S["made"], S["before"], S["last"] = len(now), now, ""
    if S["todo"]:
        it = button(S["b"], S["todo"][0])
        if it is None:      # the Text panel is in front for a moment (see text_panel_sent_on)
            report.setdefault("button_out_of_sight", []).append((S["todo"][0], info(S["b"]), S["b"]._item.isVisible()))
            return
        S["last"] = S["todo"].pop(0)
        step("click " + S["last"])
        click(it)


def s_layers_made():
    got = [n for _c, _t, n in S.get("names", [])]
    want = ["Null", "Adjustment", "Shapes", "Text", "Constant", "Circle", "Camera", "Geometry", "Material", "Dome", "Cube", "Sphere", "Cone"]
    check("every_button_makes_its_layer", not S["bad"] and len(got) == 24, "%s | %s" % (S["bad"], S.get("names")))
    check("layers_are_the_named_ones", all(any(w.lower() in n.lower() for n in got) for w in want), got)
    i = info(S["b"])
    text = [str(p.displayName) for p in S["proj"].getPanels() if str(p.displayName) == "Text"]
    check("text_panel_opened_elsewhere", i["tabs"] == 1 and i["bar"] is False and 30 < i["w"] < 45 and len(text) == 1,
          "Autograph's Text panel opened (%s) and is not in the palette's strip: %s, %s" % (text, i, report.get("button_out_of_sight")))
    click(button(S["b"], "layer:newCameraLayer"), Qt.RightButton)


def popup_item(name):
    return next((i for i in all_items() if i.objectName() == name and i.isVisible()), None)


def s_menu():
    capture("3_menu.png")
    ids = [e["id"] for e in S["b"].menu(-1)]
    # the generators and the modifiers are too many for one list: a menu of their categories follows
    check("menu_lists", [i for i in ids if i.startswith(("list:", "cats:"))] == [
        "list:Layers", "list:Shapes and Patterns", "list:3D", "list:Tools", "cats:gen", "cats:mod", "list:Project"], ids)
    it = popup_item("palMenu_list:3D")
    win = it.window() if it is not None else None
    q = it.mapToScene(QPointF(0, 0)) if it is not None else QPointF()
    check("menu_by_right_click", it is not None and popup_item("palMenu_remove") is not None and q.x() >= 0 and q.x() + it.width() <= win.width(), q)
    if it is not None:
        click(it)


def s_side_list():
    capture("4_add_list.png")
    it = popup_item("palSub_add:layer:newMeshMenu/cube")
    check("side_list", it is not None, "the 3D list has Cube")
    if it is not None:
        click(it)


def s_added():
    b = S["b"]
    at = cmds(b).index("layer:newCameraLayer")
    f = [x["cmd"] for x in in_file()[1]["buttons"]]
    check("added_behind_the_button", cmds(b)[at + 1] == "layer:newMeshMenu/cube" and f == cmds(b), cmds(b)[at:at + 3])
    b.menu(at + 1)
    b.action("remove", at + 1)
    f = [x["cmd"] for x in in_file()[1]["buttons"]]
    check("removed", cmds(b)[at + 1] == "layer:newSceneLayer" and f == cmds(b), f[at:at + 3])
    b.menu(-1)
    b.action("add:mod:" + G + "BlurModifier", -1)
    b.action("line", -1)
    b.action("add:gen:" + G + "ConstantGenerator", -1)
    check("effects_added", cmds(b)[-3:] == ["mod:" + G + "BlurModifier", "-", "gen:" + G + "ConstantGenerator"], cmds(b)[-3:])
    # a layer to put the modifier on
    layer = next(x for x in layers() if "Constant" in x.getDisplayName())
    S["plate"] = layer
    S["tl"].setSelectedRows([S["tl"].getRow(layer)])


def s_drag():
    b = S["b"]
    b.press(cmds(b).index("mod:" + G + "BlurModifier"))
    S["order"] = cmds(b)
    first, target = named("palButton_0", b._item), named("palButton_3", b._item)
    mouse(QEvent.MouseButtonPress, first, 10, 10)
    end = target.mapToItem(first, QPointF(10, target.height() * 0.9))
    for k in range(1, 9):
        mouse(QEvent.MouseMove, first, 10 + (end.x() - 10) * k / 8, 10 + (end.y() - 10) * k / 8, held=Qt.LeftButton)
    capture("5_drag.png")
    mouse(QEvent.MouseButtonRelease, first, end.x(), end.y())


def s_dragged():
    b = S["b"]
    o = S["order"]
    check("drag_moves_a_button", cmds(b) == o[1:4] + o[:1] + o[4:], "%s -> %s" % (o[:5], cmds(b)[:5]))
    mods = [m.getDisplayName() for m in S["plate"].param("source").getModifiersList(0).getModifiers()]
    check("modifier_on_the_selected_layer", mods == ["Blur"], mods)
    b.moveButton(3, 0)
    # presets: one of a layer, one of a modifier
    ap = ap_presets.shared()
    S["lp"] = ap.add("item:Layer2D", "Test Plate", "", pp_backend.snap_layer(S["plate"], S["tl"]), "layer")
    S["rows"] = len(layers())
    n = b.addPresets("a:%d\nr:Something" % S["lp"], -1)
    check("presets_become_buttons", n == 1 and cmds(b)[-1] == "preset:%d" % S["lp"] and b._buttons[-1]["badge"] == "Te", (n, b._buttons[-1]))
    b.press(len(cmds(b)) - 1)


def s_preset():
    now = layers()
    new = next((x for x in now if x.getUniqueName() not in {y.getUniqueName() for y in S["before"]} and x.getUniqueName() != S["plate"].getUniqueName()), None)
    mods = [m.getDisplayName() for m in new.param("source").getModifiersList(0).getModifiers()] if new is not None else None
    check("layer_preset_button", len(now) == S["rows"] + 1 and mods == ["Blur"], "%d -> %d layers, modifiers of the new one %s; said %s" % (S["rows"], len(now), mods, S["said"][-1:]))
    S["b"].menu(-1)
    S["b"].action("search", -1)


def s_search():
    b = S["b"]
    f = popup_item("palSearch")
    check("search_opens", f is not None, f)
    if f is not None:
        f.setProperty("text", "glow")


def s_search2():
    b = S["b"]
    capture("6_search.png")
    first = popup_item("palFound_0")
    hits = b.find("glow")
    if first is not None:
        click(first)
    check("search_adds", bool(hits) and cmds(b)[-1] == hits[0]["cmd"], "%s | %s" % (hits[:3], cmds(b)[-1]))
    check("search_every_kind", b.find("test plate") and b.find("cube") and b.find("new folder"),
          [len(b.find(x)) for x in ("test plate", "cube", "new folder", "")])


def s_cats():
    """Dividers are as wide as half a button; generators and modifiers are added from a menu of
    Autograph's categories, each with its effects in the list beside it."""
    b = S["b"]
    S["before_new"] = cmds(b)
    root = b._item
    along, u = float(root.property("lineAlong")), float(root.property("u"))
    line = named("palButton_%d" % cmds(b).index("-"), root)
    check("divider_is_wide", line is not None and along >= 13 * u and abs(min(line.width(), line.height()) - along) < 0.6,
          "a divider takes %.1f (asked %.1f) of a %.1f button" % (min(line.width(), line.height()) if line is not None else -1, along, float(root.property("cell"))))
    groups = pal_commands.effect_groups("mod")
    S["groups"] = groups
    flat = [x["cmd"] for t, items in pal_commands.catalogue() if t == "Modifiers" for x in items if x["cmd"]]
    check("effects_in_categories", len(groups) >= 4 and all(items for _t, items in groups)
          and sorted(x["cmd"] for _t, items in groups for x in items) == sorted(flat),
          "%d categories of the modifiers (%s...), %d effects, %d in the search list" % (
              len(groups), [t for t, _i in groups][:4], sum(len(i) for _t, i in groups), len(flat)))
    gens = pal_commands.effect_groups("gen")
    check("generators_in_categories", len(gens) >= 2 and all(x["cmd"].startswith("gen:") for _t, items in gens for x in items),
          [(t, len(i)) for t, i in gens])
    b.menu(-1)
    b.action("cats:mod", -1)


def s_cats2():
    it = popup_item("palMenu_category:0")
    check("category_menu_opens", it is not None, "the menu of the modifiers' categories, after \"Modifiers...\"")
    if it is not None:
        click(it)


def s_cats3():
    S["first_effect"] = S["groups"][0][1][0]["cmd"]
    it = popup_item("palSub_add:" + S["first_effect"])
    capture("15_categories.png")
    check("category_side_list", it is not None, "the first category's list has %s" % S["first_effect"])
    if it is not None:
        click(it)


def s_tools():
    """The Viewer's tools as buttons: a click switches the Viewer's tool, and the button of the
    tool that is on is lit."""
    b = S["b"]
    check("category_adds_button", cmds(b)[-1] == S["first_effect"] and len(cmds(b)) == len(S["before_new"]) + 1, cmds(b)[-2:])
    names = [x["cmd"] for t, items in pal_commands.catalogue() if t == "Tools" for x in items]
    check("tools_offered", "tool:Pen_Tool" in names and "tool:Select_Move" in names and len(names) >= 5, names)
    b.menu(-1)
    b.action("add:tool:Select_Move", -1)
    b.action("add:tool:Pen_Tool", -1)


def s_tools2():
    b = S["b"]
    pen = button(b, "tool:Pen_Tool") if "tool:Pen_Tool" in cmds(b) else None
    check("tool_buttons_added", pen is not None and cmds(b)[-2:] == ["tool:Select_Move", "tool:Pen_Tool"], cmds(b)[-3:])
    if pen is not None:
        click(pen)


def s_tools3():
    b = S["b"]
    on, lit = sorted(pal_commands.tools_on()), b.debugState()["lit"]
    check("tool_button_switches_the_viewer", "Pen_Tool" in on and lit == ["tool:Pen_Tool"], "tools on in the Viewer %s, lit buttons %s" % (on, lit))
    capture("16_tools.png")
    move = button(b, "tool:Select_Move") if "tool:Select_Move" in cmds(b) else None
    if move is not None:
        click(move)


def s_tools4():
    b = S["b"]
    on, lit = sorted(pal_commands.tools_on()), b.debugState()["lit"]
    check("tool_button_switches_back", "Select_Move" in on and "Pen_Tool" not in on and lit == ["tool:Select_Move"],
          "tools on in the Viewer %s, lit buttons %s" % (on, lit))
    while len(cmds(b)) > len(S["before_new"]):      # the palette as it was, for the steps that follow
        last = len(cmds(b)) - 1
        b.menu(last)
        b.action("remove", last)
    check("palette_as_before", cmds(b) == S["before_new"], cmds(b)[-4:])


def s_guest():
    """At the left edge the palette is in the first container, where Autograph opens panels."""
    S["b"].action("dock:Left", -1)


def s_guest1():
    i = info(S["b"])
    # one column of buttons, or two when the palette is longer than the window is high
    check("dock_left", i["index"] == 0 and i["bar"] is False and 30 < i["w"] < 80, i)
    step("menu: " + call("openNative", "com.leftangle.AppLib.TrackerPanel"))


def s_guest2():
    i = info(S["b"])
    names = [str(p.displayName) for p in S["proj"].getPanels()]
    check("guest_sent_on", "Tracker" in names and i["tabs"] == 1 and i["bar"] is False and S["b"]._item.isVisible(), (i, names))


def s_bar():
    b = S["b"]
    # a press beside the search list closes it
    click(named("palGrip", b._item))


def s_bar1():
    it = popup_item("palMenu_tabBar")
    if it is None:
        click(named("palGrip", S["b"]._item))     # the first click only closed the search list
    step("menu open after the first click: %s" % (it is not None))


def s_bar2():
    it = popup_item("palMenu_tabBar")
    check("grip_opens_menu", it is not None, it)
    if it is not None:
        click(it)


def s_bar3():
    b = S["b"]
    i = info(b)
    check("tab_bar_shown", i["bar"] is True and b.debugState()["tabBar"], i)
    capture("7_tab_bar.png")
    b.action("tabBar", -1)
    b.action("size:large", -1)
    step("menu: " + call("open", "com.wolfnimations.autograph.PalettePanel"))


def s_second():
    b = S["b"]
    i = info(b)
    check("tab_bar_hidden_again", i["bar"] is False, i)
    check("size_large_in_two_columns", abs(i["w"] - 89) < 1.5 and in_file()[1]["size"] == "large", i)
    b2 = S["b2"] = pal_backend._backends[-1]
    said(b2)
    j = info(b2)
    check("second_palette", b2 is not b and b2._pid not in (0, b._pid) and j["tabs"] == 1 and j["bar"] is False, (b2.debugState(), j))
    b2.action("new:empty", -1)
    b2.menu(-1)
    b2.action("add:project:comp", -1)
    b2.action("add:layer:newMeshMenu/sphere", -1)
    f = in_file()
    check("own_buttons", cmds(b2) == ["project:comp", "layer:newMeshMenu/sphere"] and [x["cmd"] for x in f[b2._pid]["buttons"]] == cmds(b2)
          and len(cmds(b)) > 25, cmds(b2))
    b2.rename("Mine")
    b2.action("dock:Top", -1)


def s_top():
    i, j = info(S["b"]), info(S["b2"])
    check("dock_top", j["orient"] == 2 and j["bar"] is False and 30 < j["h"] < 45 and j["w"] > 1000 and j["label"] == "Mine", j)
    check("first_keeps_its_place", abs(i["w"] - 89) < 1.5 and i["bar"] is False, i)
    capture("8_two_palettes.png")
    step(call("moveInto", S["b2"]._item, S["b"]._item))


def s_shared():
    i = info(S["b"])
    check("second_tab_brings_the_bar", i["tabs"] == 2 and i["bar"] is True, i)
    capture("9_two_tabs.png")
    S["b2"].action("dock:Bottom", -1)


def s_apart():
    i, j = info(S["b"]), info(S["b2"])
    check("apart_again", i["tabs"] == 1 and i["bar"] is False and j["tabs"] == 1 and j["bar"] is False and 30 < j["h"] < 45, (i, j))
    capture("10_bottom.png")
    marks = [m for m in all_items() if m.metaObject().className().startswith("TabViewCurrentTabBorder")]
    over = [m for m in marks if m.isVisible() and (S["b"]._item in all_items(m.parentItem()) or S["b2"]._item in all_items(m.parentItem()))]
    check("no_outline_over_the_buttons", len(marks) > 3 and not over, "%d outlines, %d on a palette" % (len(marks), len(over)))
    # a real drag of the splitter between the first palette and its neighbour
    item = next(w.property("contentItem") for w in QGuiApplication.topLevelWindows() if w.property("contentItem") is not None)
    q = S["b"]._item.mapToItem(item, QPointF(S["b"]._item.width() + 3, S["b"]._item.height() / 2))
    S.update(w0=i["w"], split=(item, q.x(), q.y()), k=0)
    mouse(QEvent.MouseMove, item, q.x(), q.y(), held=Qt.NoButton)
    mouse(QEvent.MouseButtonPress, item, q.x(), q.y())


def s_split():
    """One move of that drag per call, so that frames come in between, as with a real mouse."""
    item, x, y = S["split"]
    S["k"] += 1
    if S["k"] <= 12:
        mouse(QEvent.MouseMove, item, x + 10 * S["k"], y, held=Qt.LeftButton)
        report["drag_state"] = info(S["b"])["drag"]
    else:
        mouse(QEvent.MouseButtonRelease, item, x + 120, y)


def s_wide():
    i = info(S["b"])
    check("own_width_is_kept", i["w"] > S["w0"] + 80 and not S["b"].debugState()["fitted"], (S["w0"], i, report["drag_state"]))
    capture("11_grid.png")
    S["b"].action("fit", -1)


def s_state():
    i = info(S["b"])
    check("narrow_again", abs(i["w"] - S["w0"]) < 2, i)
    import ap_store
    panels = [p for p in S["proj"].getPanels() if type(p).__name__ == "PalettePanel"]
    K.extend(panels)
    p = next(x for x in panels if x._backend is S["b2"])
    data = p.saveInWorkspace()
    b = p._backend
    want = b.save_state()
    b._pid, b._fitted, b._bar = 1, False, True
    p.loadFromWorkspace(json.loads(json.dumps(data)))
    check("state_through_the_workspace", b.save_state() == want and cmds(b)[0] == "project:comp" and ap_store.unpack(ap_store.PROJECT, data) is None, (want, b.save_state()))
    ws = os.path.join(os.environ["LOCALAPPDATA"], "Maxon", "Autograph", "Workspaces")
    held = []
    for f in os.listdir(ws):
        with open(os.path.join(ws, f), encoding="utf-8", errors="replace") as fh:
            held.append((f, fh.read().count("PalettePanel")))
    report["workspace_files"] = held
    if os.path.exists(os.path.join(ws, "Default.workspace")):      # for a start with this layout (probe_palette5.py)
        shutil.copyfile(os.path.join(ws, "Default.workspace"), os.path.join(OUT, "seed.workspace"))
        shutil.copyfile(STORE, os.path.join(OUT, "seed_palettes.json"))
    combo = next((it for it in all_items() if it.objectName() == "__TitleBar_workspacesComboBox"), None)
    S["states"] = [S["b"].save_state(), S["b2"].save_state()]
    click(combo)


def s_switch():
    """A real workspace switch: the title bar's list, the entry of the layout in use."""
    hits = []
    for it in all_items():
        t = it.property("text")
        if isinstance(t, str) and t.strip("* ") == "Standard" and it.isVisible():
            chain, q = [], it
            while q is not None and len(chain) < 6:
                chain.append(q.metaObject().className().split("_QMLTYPE")[0])
                q = q.parentItem()
            if any("Menu" in x for x in chain) and not any("ComboBox" in x for x in chain):
                hits.append(it)
    step("entries for Standard: %d" % len(hits))
    if hits:
        click(hits[0])


def s_switched():
    live = [b for b in pal_backend._backends if b._shown()]
    got = [b.save_state() for b in live]
    places = [info(b) for b in live]
    check("workspace_switch", sorted(map(str, got)) == sorted(map(str, S["states"])) and all(p["tabs"] == 1 and p["bar"] is False for p in places), (S["states"], got, places))
    capture("12_after_switch.png")
    S["live"] = live
    for b in live:
        if b._pid != 1:
            b.action("close", -1)


def s_closed():
    left = [b for b in pal_backend._backends if b._shown()]
    check("closed_from_its_menu", len(left) == len(S["live"]) - 1 and all(b._pid == 1 for b in left), left)
    for b in left:
        S["del"] = b
        b.action("delete", -1)


def s_delete():
    b = S["del"]
    yes = popup_item("palConfirmYes")
    check("delete_asks", yes is not None and 1 in in_file(), yes)
    capture("13_delete.png")
    if yes is not None:
        click(yes)
    check("delete_shows_another", b._pid not in (0, 1) and 1 not in in_file(), (b.debugState(), list(in_file())))
    b.action("close", -1)


def s_end():
    views = [v for v in all_items() if v.metaObject().className().startswith("WorkspacePanelTabView_")]
    bars = [call("bar", v) for v in views]
    check("no_empty_container_left", len(views) == S["views"], "%d tab views, %d before the first palette" % (len(views), S["views"]))
    check("autographs_bars_untouched", bars and all(x.startswith("true") for x in bars), bars)
    check("none_left", not any(b._shown() for b in pal_backend._backends), "")
    with open(STORE, "w", encoding="utf-8") as f:
        f.write("{ broken")
    pal_store.shared().use_file(STORE)
    check("broken_file_is_kept", os.path.exists(STORE + ".unreadable") and [p["name"] for p in pal_store.shared().all()] == ["Create"], "")
    capture("14_closed.png")


STEPS = [(s_open, 6000), (s_docked, 4000), (s_no_comp, 900)] + [(s_every_button, 700)] * 27 + [
    (s_layers_made, 500), (s_menu, 900), (s_side_list, 900), (s_added, 900), (s_drag, 700), (s_dragged, 900), (s_preset, 1200),
    (s_search, 900), (s_search2, 700), (s_cats, 900), (s_cats2, 900), (s_cats3, 900), (s_tools, 900), (s_tools2, 900),
    (s_tools3, 900), (s_tools4, 900), (s_guest, 700), (s_guest1, 2000), (s_guest2, 2500), (s_bar, 500), (s_bar1, 700), (s_bar2, 700), (s_bar3, 700), (s_second, 4500), (s_top, 2500),
    (s_shared, 1500), (s_apart, 2500), (s_split, 60)] + [(s_split, 60)] * 12 + [(s_wide, 1200), (s_state, 1500), (s_switch, 1200), (s_switched, 5000), (s_closed, 1500), (s_delete, 900), (s_end, 1500)]


def run(i=0):
    if i >= len(STEPS):
        finish()
        return
    fn = STEPS[i][0]
    try:
        fn()
        if fn is not s_every_button:
            step(fn.__name__)
    except Exception:
        report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
        flush()
    QTimer.singleShot(STEPS[i + 1][1] if i + 1 < len(STEPS) else 500, lambda: run(i + 1))


def finish():
    report["said"] = S["said"]
    try:
        Autograph.app.getActiveProject().close(False)
    except Exception as e:
        report["errors"].append("close: %r" % e)
    report["finished"] = True
    flush()
    QTimer.singleShot(1000, QCoreApplication.quit)


QTimer.singleShot(STEPS[0][1], run)
