"""End-to-end check of the Render Queue panel, run inside Autograph with --exe_script.

Builds two compositions, opens the panel from the Panels menu, drives the backend slots the UI
calls (add, outputs, naming, presets, markers, folders, settings), renders a few frames through
the native Render Manager, writes screenshots and report.json to probes/out/rq, then closes the
project without saving and quits.
"""
import json
import os
import shutil
import tempfile
import traceback

import Autograph
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QObject, QPointF, Qt, QTimer, Q_ARG, Q_RETURN_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtQuick import QQuickItem  # noqa: F401

PANEL_LABEL = "Render Queue"
# Replace mode (AG4D_TAKEOVER=1 in the environment): the panel is not opened from the Panels
# menu, Autograph's own Render Manager shows it (ap_takeover.py). The test then runs on that one.
HOSTED = os.environ.get("AG4D_TAKEOVER", "") in ("1", "all")
TAB_LABEL = "Render Manager" if HOSTED else PANEL_LABEL
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "rq")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
RENDER_DIR = os.path.join(tempfile.gettempdir(), "ag_rq_test").replace(os.sep, "/")
shutil.rmtree(RENDER_DIR, ignore_errors=True)
os.makedirs(RENDER_DIR, exist_ok=True)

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
    root = find(object_name="renderQueueRoot")
    return root.property("backend") if root is not None else None


def call(name, *args):
    return getattr(backend(), name)(*args)


def rows():
    return [dict(r) for r in call("debugRows")]


def fields():
    return [dict(f) for f in call("debugFields")]


def field(key):
    return next((f for f in fields() if f["key"] == key), None)


def refresh(n=2):
    for _ in range(n):
        call("refreshNow")


def comps():
    return [r for r in rows() if r["kind"] == "comp"]


def outs():
    return [r for r in rows() if r["kind"] == "out"]


def nodes_ok(name):
    """Every entry and output must hold its own native node (proved by flipping 'enabled')."""
    bad = list(call("debugCheckNodes"))
    check(name, bad == [], str(bad))


def row_item(uid):
    for it in all_items():
        if it.objectName() != "rqRow":
            continue
        row = it.property("row")
        try:
            row = row.toVariant() if hasattr(row, "toVariant") else row
            if int(dict(row).get("id", -1)) == uid:
                return it
        except Exception:
            pass
    return None


def mouse(win, kind, pos, button, buttons):
    ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, Qt.NoModifier)
    QCoreApplication.sendEvent(win, ev)


def drag(src, src_pt, dst, dst_pt):
    """A real mouse drag (synthetic events) from a point of one item to a point of another.
    Returns what the panel showed as the drop just before the release."""
    win = src.window()
    p0, p1 = src.mapToScene(src_pt), dst.mapToScene(dst_pt)
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.2, 0.5, 0.8, 1.0, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    root = find(object_name="renderQueueRoot")
    seen = [root.property("dragging"), root.property("dragKind"), root.property("dropWhere"), root.property("dropTarget")]
    S["drop_root"] = root
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    return seen


def files_in(directory):
    found = []
    for root, _dirs, names in os.walk(directory):
        for n in sorted(names):
            found.append(os.path.relpath(os.path.join(root, n), directory).replace(os.sep, "/"))
    return sorted(found)


# ---------------------------------------------------------------- steps

def s_scene():
    # the output presets this test saves go to a file of its own, not the user's (every
    # panel shares one store, rq_presets.shared())
    import rq_presets
    rq_presets.shared().use_file(os.path.join(OUT, "rq_presets_test.json"))
    proj = Autograph.app.getActiveProject()
    a = proj.createComposition(None, True)
    a.setDisplayName("Shot A")
    layer = Autograph.Layer2D()
    a.addLayer(layer, True)
    gen = Autograph.Effect("Autograph.ConstantGenerator")
    layer.param("source").setGeneratorEffect(gen, 0, True)
    a.duration = 1.0
    # custom parameters on Shot A, for the Parameters tab
    form = a.createAndAppendForm(-1, True)
    form.setDisplayName("Shot Settings")
    K.append(form)
    for plugin_id, label in (("NumericParam", "Speed"), ("CheckBoxParam", "Show Logo"), ("TextFieldParam", "Title")):
        K.append(form.createAndAddParam(plugin_id, label, True))
    b = proj.createComposition(None, True)
    b.setDisplayName("Shot B")
    b.duration = 1.0
    K.extend([proj, a, b, layer, gen])
    S.update(proj=proj, a=a, b=b, rm=proj.getRenderManager())
    step("scene built: %s / %s" % (a.getUniqueName(), b.getUniqueName()))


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
        # The saved workspace already holds the panel, maybe as a tab behind another one, and
        # a hidden panel does not poll. Click its tab title (Panel.visible is read-only).
        tab = find(text=TAB_LABEL, menu_bar=False)
        step("panel already in the workspace (visible=%s): clicking its tab %s" % (p.visible, tab))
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
        raise RuntimeError("Panels > Render Queue not found")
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
    check("panel_type", type(p).__name__ == ("Panel" if HOSTED else "RenderQueuePanel"), type(p).__name__)
    root = find(object_name="renderQueueRoot")
    check("qml_root_loaded", root is not None, "renderQueueRoot %s" % ("found" if root else "missing: error panel?"))
    if root is not None:
        root.setProperty("debugWidth", 1010)


def s_add():
    b = backend()
    refresh()
    check("bridge_ready", b.property("bridgeReady") is True, str(b.property("bridgeReady")))
    check("empty_at_start", b.property("hasEntries") is False and rows() == [], str(rows()))
    call("addEntry")
    call("addEntry")
    refresh()
    r = rows()
    report["rows_after_add"] = [(x["kind"], x["depth"], x.get("name")) for x in r]
    check("two_entries", [x["kind"] for x in r] == ["comp", "out", "comp", "out"], str([x["kind"] for x in r]))
    check("manager_has_them", S["rm"].getNumRenders() == 2, str(S["rm"].getNumRenders()))
    c = comps()
    call("setComposition", c[0]["id"], S["a"].getUniqueName())
    call("setComposition", c[1]["id"], S["b"].getUniqueName())
    refresh()
    check("compositions_set", [x["name"] for x in comps()] == ["Shot A", "Shot B"], str([x["name"] for x in comps()]))
    check("composition_list", sorted(dict(x)["label"] for x in b.property("compositions"))[-2:] == ["Shot A", "Shot B"],
          str(b.property("compositions")))
    # where things go
    call("select", comps()[0]["id"], False, False)
    call("setPath", RENDER_DIR)
    call("select", comps()[1]["id"], False, False)
    call("setPath", RENDER_DIR)
    refresh()
    o = outs()
    check("default_output", o[0]["name"] == "Shot A.mov" and o[0]["path"].replace("\\", "/") == RENDER_DIR + "/Shot A.mov", str(o[0]))


def s_outputs():
    c0 = comps()[0]
    call("addOutput", c0["id"])
    refresh(3)
    call("addOutput", c0["id"])
    refresh(3)
    o = [x for x in outs()][:3]
    report["outputs"] = [(x["name"], x["preset"], x["mark"]) for x in outs()]
    check("three_outputs", len(outs()) == 4 and len({x["name"] for x in o}) == 3, str([x["name"] for x in outs()]))
    check("unique_names", [x["name"] for x in o] == ["Shot A.mov", "Shot A_v2.mov", "Shot A_v3.mov"], str([x["name"] for x in o]))
    # second output: mp4 through the Output tab's Format field
    backend().setProperty("tab", "output")
    call("select", o[1]["id"], False, False)
    call("setField", "file.container", "mp4")
    refresh()
    check("container_mp4", outs()[1]["name"] == "Shot A_v2.mp4", outs()[1]["name"])
    # third output: PNG sequence gets a frame number by itself
    call("select", o[2]["id"], False, False)
    call("setField", "file.container", "png")
    refresh()
    o3 = outs()[2]
    check("sequence_name", o3["name"] == "Shot A_v3_0000.png" and o3["path"].endswith("Shot A_v3_####.png"), "%s | %s" % (o3["name"], o3["path"]))
    # file name pattern
    call("select", o[0]["id"], False, False)
    refresh()
    d = dict(backend().property("detail"))
    check("detail_of_output", d.get("kind") == "out" and d.get("fileName") == "$comp" and d.get("compName") == "Shot A"
          and d.get("container") == "mov", str({k: v for k, v in d.items() if k != "containers"}))
    check("container_choices", len([x for x in d.get("containers", []) if not dict(x).get("sep")]) >= 15, str(len(d.get("containers", []))))
    call("setFileName", "$comp_final")
    refresh()
    check("file_name_pattern", outs()[0]["name"] == "Shot A_final.mov" and dict(backend().property("detail")).get("fileName") == "$comp_final",
          outs()[0]["name"])
    call("setFileName", "master")
    refresh()
    check("file_name_own", outs()[0]["name"] == "master.mov", outs()[0]["name"])
    call("setFileName", "$comp")
    # the list beside the field holds tokens; one goes to the cursor, or to the end
    refresh()
    toks = [dict(t)["arg"] for t in call("nameTokens")]
    check("name_tokens", toks[:2] == ["$comp", "####"] and "$project" in toks and "$date" in toks, str(toks))
    r1 = call("insertNameToken", "$comp", "_v1", -1, -1)
    refresh()
    check("token_at_end", r1 == "$comp_v1" and outs()[0]["name"] == "Shot A_v1.mov", "%s %s" % (r1, outs()[0]["name"]))
    r2 = call("insertNameToken", "shot__v1", "$comp", 5, 5)
    refresh()
    check("token_at_cursor", outs()[0]["name"] == "shot_Shot A_v1.mov", "%s %s" % (r2, outs()[0]["name"]))
    r3 = call("insertNameToken", "abcXXXdef", "$width", 3, 6)
    refresh()
    w = outs()[0]["name"]
    check("token_replaces_selection", w.startswith("abc") and w.endswith("def.mov") and w[3:-7].isdigit() and r3 == w[:-4], "%s %s" % (r3, w))
    import time as _t
    r4 = call("insertNameToken", "x_", "$date", -1, -1)
    check("token_date_filled", r4 == "x_" + _t.strftime("%Y-%m-%d"), r4)
    # by mouse and keyboard focus: the cursor in the middle of the field, then the list
    from PySide6.QtCore import QPointF
    call("setFileName", "AB")
    refresh()
    field = find(object_name="rqDetailFileName")
    field.forceActiveFocus()
    field.setProperty("text", "AB")
    field.setProperty("cursorPosition", 1)
    place = QMetaObject.invokeMethod(field, "tokenPlace", Q_RETURN_ARG("QVariant"))
    place = place.toVariant() if hasattr(place, "toVariant") else place
    QMetaObject.invokeMethod(field, "addToken", Q_ARG("QVariant", "_T_"), Q_ARG("QVariant", list(place)))
    refresh()
    check("token_field_cursor", [int(x) for x in place] == [1, 1] and field.property("text") == "A_T_B" and outs()[0]["name"] == "A_T_B.mov"
          and field.property("cursorPosition") == 4, "%s %s %s" % (list(place), field.property("text"), outs()[0]["name"]))
    call("setFileName", "$comp")
    refresh()
    # presets
    names = list(backend().property("presetNames"))
    check("preset_names", "MOV - ProRes 422 HQ" in names and "PNG sequence" in names, str(names))
    call("applyPreset", o[1]["id"], "MOV - ProRes 422 HQ")
    refresh()
    o2 = outs()[1]
    check("preset_applied", o2["preset"] == "MOV - ProRes 422 HQ" and o2["name"] == "Shot A_v2.mov", str(o2))
    call("select", o[1]["id"], False, False)
    refresh()


def s_fields():
    f = fields()
    report["output_fields"] = [(x["key"], x["type"], x.get("value")) for x in f]
    keys = [x["key"] for x in f]
    check("output_fields", "preset" in keys and "file.container" in keys and "file.video_encoder" in keys
          and any(k.startswith("enc.") for k in keys), str(keys))
    codec = field("file.video_encoder")
    check("codec_choices", codec is not None and len(codec.get("options", [])) >= 3 and codec["value"] == "prores", str(codec and (codec["value"], len(codec.get("options", [])))))
    prof = field("enc.prores_profile")
    check("preset_param_applied", prof is not None and prof["value"] == "PR_422HQ", str(prof and prof["value"]))
    if prof is not None and len(prof.get("options", [])) > 1:
        other = [dict(x)["id"] for x in prof["options"] if dict(x)["id"] != prof["value"]][0]
        call("setField", "enc.prores_profile", other)
        refresh()
        check("encoder_param_edit", field("enc.prores_profile")["value"] == other, str(field("enc.prores_profile")["value"]))
        check("preset_marked_modified", outs()[1]["preset"] == "MOV - ProRes 422 HQ (*)", outs()[1]["preset"])
    call("savePreset", "RQ test preset")
    check("preset_saved", "RQ test preset" in list(backend().property("presetNames")) and outs()[1]["preset"] == "RQ test preset",
          "%s | %s" % (list(backend().property("presetNames")), outs()[1]["preset"]))
    call("toggleGroup", "g.audio")
    refresh()
    check("group_collapse", not any(x["key"] == "file.audio_encoder" for x in fields()), str([x["key"] for x in fields()]))
    call("toggleGroup", "g.audio")


def s_cap_output():
    capture("01_output_tab.png")
    call("removePreset", "RQ test preset")
    check("preset_removed", "RQ test preset" not in list(backend().property("presetNames")), str(list(backend().property("presetNames"))))
    # Format tab: a short custom range so the render below is quick
    backend().setProperty("tab", "format")
    call("select", comps()[0]["id"], False, False)      # the entry: every output's instance
    refresh()
    f = fields()
    report["format_fields"] = [(x["key"], x["type"], x.get("value")) for x in f]
    keys = [x["key"] for x in f]
    check("format_fields", "inst.custom_format_id" in keys and "inst.frame_range_mode_id" in keys and "inst.override_framerate" in keys, str(keys))
    fmt = field("inst.custom_format_id")
    check("format_choices", fmt is not None and len(fmt.get("options", [])) > 10 and fmt["value"] == "source", str(fmt and fmt["value"]))
    call("setField", "inst.frame_range_mode_id", "custom")
    refresh()
    call("setField", "inst.custom_start_time", 0.0)
    call("setField", "inst.custom_end_time", 0.2)
    refresh()
    check("custom_range", field("inst.custom_end_time") is not None and abs(field("inst.custom_end_time")["value"] - 0.2) < 1e-6
          and S["rm"].getRenderAtIndex(0).getInstanceAtIndex(0).frameRangeOverrideEnabled is True, str(field("inst.custom_end_time")))
    call("setField", "inst.custom_format_id", "custom")
    refresh()
    call("setField", "inst.custom_format_width", 640)
    call("setField", "inst.custom_format_height", 360)
    refresh()
    r0 = S["rm"].getRenderAtIndex(0)
    sizes = lambda: [i.getFormat()[:2] for i in r0.getInstances()]      # noqa: E731
    check("custom_format", r0.getNumInstances() == 3 and sizes() == [(640, 360)] * 3, str(sizes()))
    # one output selected: only its own instance changes
    call("select", outs()[1]["id"], False, False)
    refresh()
    call("setField", "inst.custom_format_width", 320)
    refresh()
    check("format_per_output", sizes() == [(640, 360), (320, 360), (640, 360)] and field("inst.custom_format_width")["value"] == 320, str(sizes()))
    call("select", outs()[0]["id"], False, False)
    refresh()
    check("format_tab_follows_output", field("inst.custom_format_width")["value"] == 640, str(field("inst.custom_format_width")["value"]))
    call("select", outs()[1]["id"], False, False)
    call("setField", "inst.custom_format_width", 640)
    refresh()


def s_paths():
    capture("02_format_tab.png")
    o = outs()
    # one output goes somewhere else; the path is then pasted onto the other two
    call("select", o[0]["id"], False, False)
    call("setPath", RENDER_DIR + "/sub")
    refresh()
    check("own_path", outs()[0]["path"].replace("\\", "/") == RENDER_DIR + "/sub/Shot A.mov", outs()[0]["path"])
    call("copyPath", o[0]["id"])
    call("select", o[1]["id"], False, False)
    call("select", o[2]["id"], True, False)
    call("pastePath", o[1]["id"])
    refresh()
    paths = [x["path"].replace("\\", "/") for x in outs()[:3]]
    check("paste_path", paths == [RENDER_DIR + "/sub/Shot A.mov", RENDER_DIR + "/sub/Shot A_v2.mov", RENDER_DIR + "/sub/Shot A_v3_####.png"], str(paths))
    # with an own path, format and name changes still keep the file name right
    call("select", o[1]["id"], False, False)
    call("setField", "file.container", "mp4")
    call("setFileName", "preview")
    refresh()
    check("override_follows", outs()[1]["path"].replace("\\", "/") == RENDER_DIR + "/sub/preview.mp4", outs()[1]["path"])
    call("select", o[0]["id"], False, False)
    call("setPath", RENDER_DIR)
    refresh()
    check("back_to_entry_path", outs()[0]["path"].replace("\\", "/") == RENDER_DIR + "/Shot A.mov", outs()[0]["path"])


def s_params():
    """A composition with custom parameters gets a Parameters tab with Autograph's own editor."""
    c = comps()
    call("select", c[0]["id"], False, False)
    backend().setProperty("tab", "params")
    refresh()
    d = dict(backend().property("detail"))
    check("params_tab_offered", d.get("hasParams") is True and d.get("tab") == "params", str({k: v for k, v in d.items() if k != "containers"}))
    check("params_tab_button", find(object_name="rqTab_params") is not None, "tab button")


def s_cap_params():
    tree = find(object_name="rqParamsTree")
    size = [tree.width(), tree.height(), tree.property("contentHeight")] if tree is not None else None
    report["params_tree"] = size
    check("params_tree_shown", tree is not None and tree.isVisible() and (size[2] or 0) > 20, str(size))
    capture("07_params_tab.png")
    # a composition without custom parameters has no such tab: Format is shown instead
    c = comps()
    call("select", c[1]["id"], False, False)
    refresh()
    d = dict(backend().property("detail"))
    check("params_tab_only_when_needed", d.get("hasParams") is False and d.get("tab") == "format" and len(fields()) > 3, str(d.get("tab")))
    # switching that entry to the composition with parameters brings the tab and its content
    call("setComposition", c[1]["id"], S["a"].getUniqueName())
    backend().setProperty("tab", "params")
    refresh()
    S["switched"] = c[1]["id"]
    return


def s_params_switched():
    c = comps()
    d = dict(backend().property("detail"))
    tree = find(object_name="rqParamsTree")
    size = [tree.width(), tree.height(), tree.property("contentHeight")] if tree is not None else None
    check("params_after_composition_switch", d.get("tab") == "params" and tree is not None and (size[2] or 0) > 40, "%s %s" % (d.get("tab"), size))
    capture("08_params_switched.png")
    # the dropdown of a row that is part of a selection changes all selected entries
    call("select", c[0]["id"], False, False)
    call("select", c[1]["id"], True, False)
    call("setComposition", c[1]["id"], S["b"].getUniqueName())
    refresh()
    check("row_dropdown_multi", [x["name"] for x in comps()] == ["Shot B", "Shot B"], str([x["name"] for x in comps()]))
    call("setComposition", c[0]["id"], S["a"].getUniqueName())
    refresh()
    call("select", c[1]["id"], False, False)
    call("setComposition", c[1]["id"], S["b"].getUniqueName())
    refresh()
    check("row_dropdown_single", [x["name"] for x in comps()] == ["Shot A", "Shot B"], str([x["name"] for x in comps()]))
    # a click below the rows clears the selection (real mouse events)
    lst = find(object_name="rqList")
    pt = lst.mapToScene(QPointF(60, lst.height() - 30))
    win = lst.window()
    n0 = backend().property("selectionCount")
    mouse(win, QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    refresh()
    check("click_empty_deselects", n0 == 1 and backend().property("selectionCount") == 0, "%s -> %s" % (n0, backend().property("selectionCount")))
    backend().setProperty("tab", "output")
    call("select", outs()[0]["id"], False, False)
    refresh()


def s_marks():
    c, o = comps(), outs()
    check("marks_start", [x["mark"] for x in rows()] == [2, 2, 2, 2, 2, 2], str([x["mark"] for x in rows()]))
    call("toggleMark", o[1]["id"])
    refresh()
    check("mark_partial", comps()[0]["mark"] == 1 and outs()[1]["mark"] == 0, str([x["mark"] for x in rows()]))
    call("toggleMark", c[0]["id"])
    refresh()
    check("mark_entry_on", [x["mark"] for x in rows()][:4] == [2, 2, 2, 2], str([x["mark"] for x in rows()]))
    call("toggleMark", c[0]["id"])
    refresh()
    r0 = S["rm"].getRenderAtIndex(0)
    check("mark_entry_off", [x["mark"] for x in rows()][:4] == [0, 0, 0, 0] and r0.enabled is False, str([x["mark"] for x in rows()]))
    call("toggleMark", o[2]["id"])
    refresh()
    check("mark_one_output", [x["mark"] for x in rows()][:4] == [1, 0, 0, 2] and r0.enabled is True, str([x["mark"] for x in rows()]))
    call("markAll", False)
    refresh()
    check("unmark_all", all(x["mark"] == 0 for x in rows()), str([x["mark"] for x in rows()]))
    call("markAll", True)
    refresh()
    check("mark_all", all(x["mark"] == 2 for x in rows()), str([x["mark"] for x in rows()]))
    # several outputs selected: a click on the marker of one of them sets them all
    call("select", o[0]["id"], False, False)
    call("select", o[1]["id"], True, False)
    call("toggleMark", o[1]["id"])
    refresh()
    check("mark_selection_off", [x["mark"] for x in rows()][:4] == [1, 0, 0, 2], str([x["mark"] for x in rows()]))
    call("toggleMark", o[0]["id"])
    refresh()
    check("mark_selection_on", [x["mark"] for x in rows()][:4] == [2, 2, 2, 2], str([x["mark"] for x in rows()]))
    # the same on an entry that is off as a whole: only the selected outputs come back on
    call("toggleMark", c[0]["id"])
    call("toggleMark", o[0]["id"])
    refresh()
    check("mark_selection_on_off_entry", [x["mark"] for x in rows()][:4] == [1, 2, 2, 0], str([x["mark"] for x in rows()]))
    # a marker outside the selection only sets its own row
    call("toggleMark", o[2]["id"])
    refresh()
    check("mark_outside_selection", [x["mark"] for x in rows()][:4] == [2, 2, 2, 2], str([x["mark"] for x in rows()]))
    call("markAll", True)
    refresh()


def s_reorder():
    """Outputs are reordered below their composition; every row keeps its own settings."""
    o = outs()[:3]
    ids = [x["id"] for x in o]
    names = {x["id"]: x["name"] for x in o}
    r0 = S["rm"].getRenderAtIndex(0)

    def formats():
        return [f.fileFormat for i in r0.getInstances() for f in i.getFiles()]
    f0 = formats()
    nodes_ok("nodes_before_reorder")
    call("select", ids[2], False, False)
    call("moveRows", ids[2], ids[0], "before")
    refresh()
    now = outs()[:3]
    check("output_moved_up", [x["id"] for x in now] == [ids[2], ids[0], ids[1]] and formats() == [f0[2], f0[0], f0[1]]
          and all(names[x["id"]] == x["name"] for x in now), "%s | %s | %s" % ([x["name"] for x in now], formats(), f0))
    nodes_ok("nodes_after_reorder")
    # the two others, selected together, dragged above it: the first order again
    call("select", ids[0], False, False)
    call("select", ids[1], True, False)
    call("moveRows", ids[0], ids[2], "before")
    refresh()
    now = outs()[:3]
    check("outputs_moved_together", [x["id"] for x in now] == ids and formats() == f0
          and all(names[x["id"]] == x["name"] for x in now), "%s | %s" % ([x["name"] for x in now], formats()))
    # "after" the last one, and an output cannot leave its composition
    call("select", ids[0], False, False)
    call("moveRows", ids[0], ids[2], "after")
    refresh()
    check("output_moved_to_end", [x["id"] for x in outs()[:3]] == [ids[1], ids[2], ids[0]], str([x["name"] for x in outs()]))
    call("moveRows", ids[0], ids[1], "before")
    call("moveRows", ids[0], outs()[3]["id"], "before")
    refresh()
    check("output_stays_in_its_entry", [x["id"] for x in outs()[:3]] == ids and len(outs()) == 4, str([x["name"] for x in outs()]))
    nodes_ok("nodes_after_reorder_back")


def s_folders():
    c = comps()
    call("select", c[1]["id"], False, False)
    call("addFolder")
    refresh()
    r = rows()
    report["rows_with_folder"] = [(x["kind"], x["depth"], x.get("name")) for x in r]
    folder = [x for x in r if x["kind"] == "folder"]
    check("folder_made", len(folder) == 1 and folder[0]["name"] == "Render Folder" and folder[0]["count"] == 1
          and [x["depth"] for x in r if x["kind"] == "comp"] == [0, 1], str(report["rows_with_folder"]))
    call("renameFolder", folder[0]["id"], "Deliveries")
    call("toggleMark", folder[0]["id"])
    refresh()
    check("folder_rename_and_mark", [x for x in rows() if x["kind"] == "folder"][0]["name"] == "Deliveries"
          and comps()[1]["mark"] == 0, str(rows()[-3:]))
    call("toggleMark", folder[0]["id"])
    # drag the first entry into the folder: it lands after "Shot B", and the manager follows
    call("select", c[0]["id"], False, False)
    call("moveSelectionTo", folder[0]["id"])
    refresh()
    check("moved_into_folder", [x["name"] for x in comps()] == ["Shot B", "Shot A"] and all(x["depth"] == 1 for x in comps())
          and S["rm"].getRenderAtIndex(0).getComposition().getDisplayName() == "Shot B", str([(x["name"], x["depth"]) for x in comps()]))
    saved = backend().save_project()
    report["save_project"] = saved
    check("save_project", saved.get("layout") == [{"folder": "Deliveries", "collapsed": False, "items": [0, 1]}], str(saved))
    call("toggleExpanded", folder[0]["id"])
    refresh()
    check("folder_collapsed", [x["kind"] for x in rows()] == ["folder"], str([x["kind"] for x in rows()]))
    call("toggleExpanded", folder[0]["id"])
    refresh()
    call("select", [x for x in comps() if x["name"] == "Shot A"][0]["id"], False, False)
    call("moveSelectionTo", -1)
    refresh()
    check("moved_out", [(x["name"], x["depth"]) for x in comps()] == [("Shot B", 1), ("Shot A", 0)], str([(x["name"], x["depth"]) for x in comps()]))
    # drop positions: above a folder that is the first row, after an entry inside it, below it
    a = [x for x in comps() if x["name"] == "Shot A"][0]
    bq = [x for x in comps() if x["name"] == "Shot B"][0]
    first = lambda: S["rm"].getRenderAtIndex(0).getComposition().getDisplayName()   # noqa: E731
    order = lambda: [(x["name"], x["depth"]) for x in comps()]                      # noqa: E731
    call("select", a["id"], False, False)
    call("moveRows", a["id"], folder[0]["id"], "before")
    refresh()
    check("drop_above_top_folder", rows()[0]["kind"] == "comp" and order() == [("Shot A", 0), ("Shot B", 1)] and first() == "Shot A",
          "%s first=%s" % (order(), first()))
    call("moveRows", a["id"], bq["id"], "after")
    refresh()
    check("drop_after_entry_in_folder", order() == [("Shot B", 1), ("Shot A", 1)] and first() == "Shot B", "%s first=%s" % (order(), first()))
    call("moveRows", a["id"], folder[0]["id"], "after")
    refresh()
    check("drop_below_folder", order() == [("Shot B", 1), ("Shot A", 0)] and rows()[0]["kind"] == "folder", str(order()))
    nodes_ok("nodes_after_moves")
    # a selected folder shows its name in the details, where it can be changed
    call("select", folder[0]["id"], False, False)
    refresh()
    d = dict(backend().property("detail"))
    check("detail_of_folder", d.get("kind") == "folder" and d.get("uid") == folder[0]["id"] and d.get("folderName") == "Deliveries"
          and d.get("folderCount") == 1, str(d))
    backend().setProperty("tab", "output")
    call("select", outs()[1]["id"], False, False)
    refresh()


def s_render():
    capture("03_queue.png")
    # only Shot A renders: Shot B is an empty composition
    folder = [x for x in rows() if x["kind"] == "folder"][0]
    call("toggleMark", folder["id"])
    refresh()
    check("before_render", comps()[0]["mark"] == 0 and [x["name"] for x in comps()] == ["Shot B", "Shot A"], str([(x["name"], x["mark"]) for x in comps()]))
    S["messages"] = []
    call("render")
    S["render_started"] = bool(S["rm"].isRendering())
    step("render started: %s progress=%s" % (S["render_started"], backend().property("progress")))


def s_after_render():
    refresh()
    found = files_in(RENDER_DIR)
    report["rendered"] = found
    pngs = [f for f in found if f.endswith(".png")]
    check("rendered_files", "Shot A.mov" in found and "sub/preview.mp4" in found and len(pngs) >= 3
          and all("Shot A_v3_" in f for f in pngs), str(found))
    check("render_finished", S["rm"].isRendering() is False and backend().property("rendering") is False,
          "isRendering=%s" % S["rm"].isRendering())
    check("nothing_of_shot_b", not any("Shot B" in f for f in found), str(found))
    # quick render: only the selected output, whatever is marked; markers come back afterwards
    shutil.rmtree(RENDER_DIR, ignore_errors=True)
    os.makedirs(RENDER_DIR, exist_ok=True)
    S["marks_before_quick"] = [x["mark"] for x in rows()]
    report["rows_after_render"] = [(x["kind"], x.get("name"), x.get("path"), x["mark"]) for x in rows()]
    flush()
    o = [x for x in outs() if x["name"].endswith(".mp4")][0]
    call("select", o["id"], False, False)
    call("quickRender")
    step("quick render started: %s" % S["rm"].isRendering())


def s_after_quick():
    refresh(3)
    found = files_in(RENDER_DIR)
    report["quick_rendered"] = found
    check("quick_render_files", found == ["sub/preview.mp4"], str(found))
    check("marks_restored", [x["mark"] for x in rows()] == S["marks_before_quick"], "%s vs %s" % ([x["mark"] for x in rows()], S["marks_before_quick"]))
    call("cancel")
    check("progress_bar", 0.0 <= backend().property("progress") <= 1.0, str(backend().property("progress")))
    # the Render Manager counts in percent; the bar wants 0..1 (it showed 100 % at 1 %)
    import rq_backend
    fr = [rq_backend._fraction(v) for v in (-1.0, 0.0, 1.5, 50.0, 100.0, 120.0, None)]
    check("progress_is_percent", fr == [-1.0, 0.0, 0.015, 0.5, 1.0, 1.0, -1.0], str(fr))


def s_remove():
    capture("04_after_render.png")
    n = len(outs())
    o = [x for x in outs() if x["name"].endswith(".png")][0]
    call("select", o["id"], False, False)
    call("removeSelected")
    refresh()
    report["native_after_output_removed"] = call("debugNative")
    check("output_removed", len(outs()) == n - 1 and not any(x["name"].endswith(".png") for x in outs()), str([x["name"] for x in outs()]))
    c = [x for x in comps() if x["name"] == "Shot B"][0]
    call("select", c["id"], False, False)
    call("removeSelected")
    refresh()
    check("entry_removed", [x["name"] for x in comps()] == ["Shot A"] and S["rm"].getNumRenders() == 1, str([x["name"] for x in comps()]))
    folder = [x for x in rows() if x["kind"] == "folder"][0]
    call("select", folder["id"], False, False)
    call("removeSelected")
    refresh()
    check("folder_removed", [x["kind"] for x in rows()][0] == "comp" and not any(x["kind"] == "folder" for x in rows()), str([x["kind"] for x in rows()]))
    report["native_after_remove"] = call("debugNative")
    check("names_after_remove", [x["name"] for x in outs()] == ["Shot A.mov", "preview.mp4"], str([x["name"] for x in outs()]))
    call("select", comps()[0]["id"], False, False)
    refresh()
    d = dict(backend().property("detail"))
    check("detail_of_entry", d.get("kind") == "comp" and d.get("compName") == "Shot A" and "fileName" not in d, str({k: v for k, v in d.items() if k != "containers"}))


def s_twins():
    """Two entries of the same composition with the same output cannot be told apart by what
    they contain. The plus button must still add to the entry it belongs to."""
    b = backend()
    rm = S["rm"]
    call("clearSelection")
    call("addEntry")
    call("addEntry")
    refresh()
    c = comps()
    t1, t2 = c[-2], c[-1]
    check("twins_added", len(c) == 3 and t1["name"] == t2["name"], str([x["name"] for x in c]))
    # the second twin goes to the top: the manager's order changes under the native tree
    call("select", t2["id"], False, False)
    call("moveRows", t2["id"], c[0]["id"], "before")
    refresh()
    check("twin_on_top", [x["id"] for x in comps()] == [t2["id"], c[0]["id"], t1["id"]]
          and rm.getRenderIndex(b._by_uid[t2["id"]].render) == 0, str([x["id"] for x in comps()]))
    nodes_ok("nodes_with_twins")

    def count(uid):
        return sum(i.getNumFiles() for i in b._by_uid[uid].render.getInstances())
    call("addOutput", t1["id"])
    refresh(3)
    check("plus_adds_to_its_entry", count(t1["id"]) == 2 and count(t2["id"]) == 1, "t1=%d t2=%d" % (count(t1["id"]), count(t2["id"])))
    call("addOutput", t2["id"])
    refresh(3)
    check("plus_adds_to_its_entry_2", count(t1["id"]) == 2 and count(t2["id"]) == 2, "t1=%d t2=%d" % (count(t1["id"]), count(t2["id"])))
    nodes_ok("nodes_after_plus")
    # with a folder selected the plus still adds to the row it was clicked on
    call("select", t1["id"], False, False)
    call("addFolder")
    refresh()
    folder = [x for x in rows() if x["kind"] == "folder"][0]
    call("select", folder["id"], False, False)
    call("addOutput", t2["id"])
    refresh(3)
    check("plus_with_folder_selected", count(t1["id"]) == 2 and count(t2["id"]) == 3, "t1=%d t2=%d" % (count(t1["id"]), count(t2["id"])))
    # a new entry goes into the selected folder; deleting the folder deletes what is in it
    call("select", folder["id"], False, False)
    call("addEntry")
    refresh()
    f = [x for x in rows() if x["kind"] == "folder"][0]
    check("entry_into_selected_folder", f["count"] == 2 and [x["depth"] for x in comps()].count(1) == 2, str([(x["name"], x["depth"]) for x in comps()]))
    nodes_ok("nodes_after_folder_add")
    n = rm.getNumRenders()
    call("select", folder["id"], False, False)
    call("removeSelected")
    refresh()
    check("folder_delete_takes_entries", rm.getNumRenders() == n - 2 and not any(x["kind"] == "folder" for x in rows())
          and [x["id"] for x in comps()] == [t2["id"], c[0]["id"]], "%d renders, rows %s" % (rm.getNumRenders(), [x["kind"] for x in rows()]))
    nodes_ok("nodes_after_folder_delete")
    call("clearSelection")
    refresh()


def s_copies():
    """Ctrl + drag duplicates; compositions dropped from the Project panel become entries."""
    b, rm = backend(), S["rm"]
    c = comps()
    src = c[-1]
    src_outs = [x for x in rows() if x["kind"] == "out"]
    n, n_rows = rm.getNumRenders(), len(rows())
    call("select", src["id"], False, False)
    call("moveRowsCopy", src["id"], c[0]["id"], "before")
    refresh(3)
    c2 = comps()
    check("ctrl_drag_entry", rm.getNumRenders() == n + 1 and c2[0]["name"] == src["name"] and c2[0]["id"] != src["id"]
          and c2[0]["count"] == src["count"] and c2[0]["selected"], "%d -> %d, %s" % (n, rm.getNumRenders(), [(x["name"], x["count"]) for x in c2]))
    nodes_ok("nodes_after_entry_copy")
    # an output: the copy has the same format and sits where it was dropped
    o = [x for x in rows() if x["kind"] == "out"]
    last = o[-1]
    k = len(o)
    call("select", last["id"], False, False)
    call("moveRowsCopy", last["id"], last["id"], "after")
    refresh(3)
    o2 = [x for x in rows() if x["kind"] == "out"]
    fresh = [x for x in o2 if x["id"] not in [y["id"] for y in o]]
    at = [x["id"] for x in o2].index(last["id"])
    check("ctrl_drag_output", len(o2) == k + 1 and len(fresh) == 1 and fresh[0]["preset"].split(" ")[0] == last["preset"].split(" ")[0]
          and at + 1 < len(o2) and o2[at + 1]["id"] == fresh[0]["id"] and fresh[0]["selected"],
          "%s | %s" % ([(x["id"], x["name"], x["preset"]) for x in o2], [x["id"] for x in fresh]))
    nodes_ok("nodes_after_output_copy")
    # the Project panel's selection is what a drag from it carries
    # the drag's data names the composition; the Project panel's selection is something else
    b._projsel.paths = lambda: [("Shot A",)]
    n = rm.getNumRenders()
    name_b = S["b"].getProjectItem().getUniqueName()
    blob = b"\x00\x00\x00\x01" + name_b.encode("utf-16-le") + b"\x00\x00"
    added = call("addProjectDrop", blob.hex())
    refresh(2)
    check("project_drop_adds", added == 1 and rm.getNumRenders() == n + 1 and comps()[-1]["name"] == "Shot B" and comps()[-1]["selected"],
          "added %s, %s" % (added, [x["name"] for x in comps()]))
    check("project_drop_area", find(object_name="rqProjectDrop") is not None, "drop area")
    solo = comps()[-1]
    only = [x for x in rows() if x["kind"] == "out"][-1]
    call("select", only["id"], False, False)
    call("removeSelected")
    refresh(2)
    check("entry_left_without_output", comps()[-1]["count"] == 0, str(comps()[-1]))
    call("addOutput", solo["id"])
    refresh(3)
    check("plus_adds_one_to_empty_entry", comps()[-1]["count"] == 1, str(comps()[-1]["count"]))
    # leave the list as the next step expects it: remove what this step added
    for x in comps():
        if x["id"] not in [y["id"] for y in c]:
            call("select", x["id"], False, False)
            call("removeSelected")
    extra = [x for x in rows() if x["kind"] == "out" and x["id"] not in [y["id"] for y in src_outs]]
    for x in extra:
        call("select", x["id"], False, False)
        call("removeSelected")
    refresh(3)
    check("copies_removed", len(rows()) == n_rows, "%d vs %d" % (len(rows()), n_rows))
    nodes_ok("nodes_after_copy_cleanup")
    call("clearSelection")
    refresh()


def s_drag():
    """Real mouse drags, sent as events: an entry to the top of the list, an output above
    its sibling. This is the part the backend calls above cannot prove."""
    c = comps()
    top, second = c[0], c[1]
    src, dst = row_item(second["id"]), row_item(top["id"])
    plus = find(object_name="addOutput_%d" % second["id"])
    if src is None or dst is None or plus is None:
        check("drag_items_found", False, "%s %s %s" % (src, dst, plus))
        return
    # press on the composition dropdown (the free part right of it draws a rectangle)
    press = QPointF(90, src.height() / 2)
    seen = drag(src, press, dst, QPointF(press.x(), 3))
    refresh()
    report["drag_entry_seen"] = seen
    check("mouse_drag_entry_to_top", seen[:3] == [True, "entry", "before"] and [x["id"] for x in comps()] == [second["id"], top["id"]],
          "seen %s, order %s" % (seen, [x["name"] for x in comps()]))
    # an output of the entry now on top: the second one above the first
    o = [x for x in rows() if x["kind"] == "out"][:2]
    src, dst = row_item(o[1]["id"]), row_item(o[0]["id"])
    if src is None or dst is None:
        check("drag_outputs_found", False, "%s %s" % (src, dst))
        return
    seen = drag(src, QPointF(4, src.height() / 2), dst, QPointF(4, 3))
    refresh()
    report["drag_output_seen"] = seen
    check("mouse_drag_output", seen[:3] == [True, "out", "before"]
          and [x["id"] for x in rows() if x["kind"] == "out"][:2] == [o[1]["id"], o[0]["id"]],
          "seen %s, order %s" % (seen, [x["name"] for x in rows() if x["kind"] == "out"]))
    nodes_ok("nodes_after_mouse_drags")
    # show a drop mark for the screenshot
    root = find(object_name="renderQueueRoot")
    root.setProperty("dropUid", comps()[1]["id"])
    root.setProperty("dropWhere", "before")
    root.setProperty("dragging", True)
    call("select", comps()[0]["id"], False, False)
    call("select", [x for x in rows() if x["kind"] == "out"][2]["id"], False, False)
    refresh()


def s_cap_drag():
    capture("06_drop_mark.png")
    root = find(object_name="renderQueueRoot")
    root.setProperty("dragging", False)
    root.setProperty("dropWhere", "")
    # A real rectangle (synthetic events) from the free part of the first row down over the
    # third: those rows are selected.
    call("clearSelection")
    refresh()
    all_rows = rows()
    src = row_item(all_rows[0]["id"])
    dst = row_item(all_rows[2]["id"])
    plus = find(object_name="addOutput_%d" % all_rows[0]["id"]) if all_rows[0]["kind"] == "comp" else None
    if src is None or dst is None or plus is None:
        check("marquee_items_found", False, "%s %s %s %s" % (src, dst, plus, [x["kind"] for x in all_rows[:3]]))
        return
    press = src.mapFromItem(plus, QPointF(-14, plus.height() / 2))
    win = src.window()
    p0, p1 = src.mapToScene(press), dst.mapToScene(QPointF(press.x() - 40, dst.height() / 2))
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    shown = False
    for t in (0.2, 0.5, 0.8, 1.0, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
        m = find(object_name="rqMarquee")
        shown = shown or (m is not None and m.isVisible())
    S["marquee_shown"] = shown
    S["marquee_want"] = [x["id"] for x in all_rows[:3]]
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)


def s_marquee():
    refresh()
    sel = [x["id"] for x in rows() if x.get("selected")]
    root = find(object_name="renderQueueRoot")
    check("marquee_selects_rows", sel == S.get("marquee_want") and S.get("marquee_shown") and not root.property("dragging"),
          "selected %s want %s shown %s" % (sel, S.get("marquee_want"), S.get("marquee_shown")))
    # a plain click on the free part of a row still selects that row alone
    all_rows = rows()
    src = row_item(all_rows[1]["id"])
    if src is not None:
        pt = src.mapToScene(QPointF(src.width() * 0.6, src.height() / 2))
        mouse(src.window(), QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
        mouse(src.window(), QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
        refresh()
        sel = [x["id"] for x in rows() if x.get("selected")]
        check("click_on_free_part_selects_row", sel == [all_rows[1]["id"]], "%s kind %s" % (sel, all_rows[1]["kind"]))
    # an arrow on one of several selected rows opens / closes them all
    cs = comps()
    if len(cs) >= 2:
        call("select", cs[0]["id"], False, False)
        call("select", cs[1]["id"], True, False)
        refresh()
        was = [bool(x.get("expanded")) for x in comps()[:2]]
        call("toggleExpanded", cs[0]["id"])
        refresh()
        now = [bool(x.get("expanded")) for x in comps()[:2]]
        call("toggleExpanded", cs[1]["id"])
        refresh()
        back = [bool(x.get("expanded")) for x in comps()[:2]]
        check("arrow_folds_selection", now == [not was[0]] * 2 and back == [was[0]] * 2, "%s -> %s -> %s" % (was, now, back))
        call("select", cs[0]["id"], False, False)
        call("toggleExpanded", cs[1]["id"])
        refresh()
        alone = [bool(x.get("expanded")) for x in comps()[:2]]
        check("arrow_outside_selection_folds_one", alone == [back[0], not back[1]], "%s -> %s" % (back, alone))
        call("toggleExpanded", cs[1]["id"])
        refresh()
    # a press on a render marker switches it, a drag from it does the same for the
    # rows it passes. First by the slots, then by a real press and drag.
    rws = rows()
    if len(rws) >= 3:
        start = rws[0]["mark"]
        began = call("markPaintBegin", rws[0]["id"])
        call("markPaintRange", 1, len(rws) - 1)
        call("markPaintEnd")
        refresh()
        one = [x["mark"] for x in rows()]
        call("markPaintBegin", rws[0]["id"])
        call("markPaintRange", len(rws) - 1, 1)
        call("markPaintEnd")
        refresh()
        two = [x["mark"] for x in rows()]
        want1, want2 = (0, 2) if start == 2 else (2, 0)
        check("marker_drag_slots", began is True and one == [want1] * len(rws) and two == [want2] * len(rws), "%s -> %s -> %s" % (start, one, two))
        a, b2 = row_item(rws[0]["id"]), row_item(rws[2]["id"])
        if a is not None and b2 is not None:
            u = a.property("u") or 1.0
            p0 = a.mapToScene(QPointF(a.width() - 17 * u, a.height() / 2))
            p1 = b2.mapToScene(QPointF(b2.width() - 17 * u, b2.height() / 2))
            win = a.window()
            mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
            for t in (0.25, 0.5, 0.75, 1.0):
                mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
            mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
            refresh()
            three = [x["mark"] for x in rows()][:3]
            check("marker_drag_mouse", three == [want1] * 3 and root.property("markIndex") == -1, "%s (was %s)" % (three, two[:3]))
    # the list claims its keys before Autograph's shortcuts (sent as Qt would ask)
    QMetaObject.invokeMethod(root, "focusList")
    claimed = {}
    for label, code, mod in (("delete", Qt.Key_Delete, Qt.NoModifier), ("ctrl_a", Qt.Key_A, Qt.ControlModifier), ("space", Qt.Key_Space, Qt.NoModifier)):
        ev = QKeyEvent(QEvent.ShortcutOverride, code, mod)
        ev.setAccepted(False)
        QCoreApplication.sendEvent(root.window(), ev)
        claimed[label] = ev.isAccepted()
    check("list_claims_its_keys", claimed == {"delete": True, "ctrl_a": True, "space": False}, str(claimed))
    panel().maximized = False


def s_cap_docked():
    root = find(object_name="renderQueueRoot")
    root.setProperty("debugWidth", 0)
    report["docked_size"] = [root.width(), root.height()]
    capture("05_docked.png")


def _detail():
    return dict(backend().property("detail"))


def s_relative1():
    """Export folders relative to the project file, as in Cinema 4D."""
    b = backend()
    proj = Autograph.app.getActiveProject()
    c = comps()[0]
    call("select", c["id"], False, False)
    refresh()
    S["rel_before"] = _detail().get("path")
    # the project has no file yet: the text is kept, the folder stays
    msgs = []
    b.message.connect(msgs.append)
    call("setPath", "./renders")
    refresh()
    d = _detail()
    check("relative_unsaved_kept", d.get("path") == "./renders" and d.get("pathRelative") is True and not d.get("pathFull")
          and any("Save the project" in m for m in msgs) and str(b._primary().render.exportDirectory).replace("\\", "/") == S["rel_before"],
          "%s msgs %s dir %s" % ({k: d.get(k) for k in ("path", "pathFull", "pathRelative")}, msgs, b._primary().render.exportDirectory))
    # saved: it takes effect
    base = os.path.join(OUT, "proj", "one").replace(os.sep, "/")
    os.makedirs(base, exist_ok=True)
    proj.save(base + "/rel_test.agp", False)
    S["rel_base"] = base


def s_relative2():
    b = backend()
    base = S["rel_base"]
    refresh()
    d = _detail()
    o = outs()[0]
    check("relative_resolves_after_save", d.get("path") == "./renders" and d.get("pathFull") == base + "/renders"
          and str(b._primary().render.exportDirectory).replace("\\", "/") == base + "/renders",
          "%s dir %s (project %s)" % ({k: d.get(k) for k in ("path", "pathFull")}, b._primary().render.exportDirectory, b._project.getProjectFilePath()))
    call("setPath", "../up")
    refresh()
    d = _detail()
    check("relative_parent_folder", d.get("path") == "../up" and d.get("pathFull") == os.path.dirname(base) + "/up", str({k: d.get(k) for k in ("path", "pathFull")}))
    call("setPath", "bare")
    refresh()
    d = _detail()
    check("relative_bare_name", d.get("path") == "bare" and d.get("pathFull") == base + "/bare", str({k: d.get(k) for k in ("path", "pathFull")}))
    # an output that goes to its entry's folder shows the entry's relative text too (this one
    # had a folder of its own from an earlier step: send it to the entry's first)
    call("select", o["id"], False, False)
    refresh()
    call("setPath", base + "/bare")
    refresh()
    d = _detail()
    check("relative_output_follows_entry", d.get("path") == "bare" and d.get("absPath", "").replace("\\", "/").startswith(base + "/bare/"),
          str({k: d.get(k) for k in ("path", "pathFull", "absPath")}))
    # an output with a relative folder of its own
    call("setPath", "./own")
    refresh()
    d = _detail()
    check("relative_output_own", d.get("path") == "./own" and d.get("absPath", "").replace("\\", "/").startswith(base + "/own/"),
          str({k: d.get(k) for k in ("path", "pathFull", "absPath")}))
    saved = b.save_project()
    check("relative_saved", sorted((saved.get("relPaths") or {}).values()) == ["./own", "bare"], str(saved.get("relPaths")))
    # a full path ends it; Make Relative brings one back
    call("setPath", base + "/sub/deep")
    refresh()
    d = _detail()
    check("absolute_ends_relative", d.get("path") == base + "/sub/deep" and not d.get("pathRelative"), str({k: d.get(k) for k in ("path", "pathRelative")}))
    call("makePathRelative")
    refresh()
    d = _detail()
    check("make_relative", d.get("path") == "./sub/deep" and d.get("pathFull") == base + "/sub/deep", str({k: d.get(k) for k in ("path", "pathFull")}))
    # the project moves: the folders move with it
    call("select", comps()[0]["id"], False, False)
    refresh()
    two = os.path.join(OUT, "proj", "two").replace(os.sep, "/")
    os.makedirs(two, exist_ok=True)
    Autograph.app.getActiveProject().save(two + "/rel_test.agp", False)
    S["rel_two"] = two


def s_relative3():
    b = backend()
    two = S["rel_two"]
    refresh()
    d = _detail()
    check("relative_follows_project", d.get("path") == "bare" and d.get("pathFull") == two + "/bare"
          and str(b._primary().render.exportDirectory).replace("\\", "/") == two + "/bare", str({k: d.get(k) for k in ("path", "pathFull")}))
    call("select", outs()[0]["id"], False, False)
    refresh()
    d = _detail()
    check("relative_output_follows_project", d.get("path") == "./sub/deep" and d.get("absPath", "").replace("\\", "/").startswith(two + "/sub/deep/"),
          str({k: d.get(k) for k in ("path", "absPath")}))
    # changed somewhere else: the relative text is dropped
    call("select", comps()[0]["id"], False, False)
    refresh()
    b._ns(b._primary().node, "directory", RENDER_DIR)
    refresh()
    d = _detail()
    check("relative_dropped_when_changed_elsewhere", d.get("path") == RENDER_DIR and not d.get("pathRelative"), str({k: d.get(k) for k in ("path", "pathRelative")}))


def s_finish():
    root = find(object_name="renderQueueRoot")
    for child in (root.findChildren(QObject) if root is not None else []):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith("Popup"):
            QMetaObject.invokeMethod(child, "close")
    report["finished"] = True
    flush()
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(5000, s_scene), (500, s_open), (800, s_entry), (300, s_escape), (2000, s_maximize),
         (800, s_add), (500, s_outputs), (500, s_fields), (600, s_cap_output), (600, s_paths), (400, s_params), (900, s_cap_params), (900, s_params_switched), (400, s_marks), (400, s_reorder),
         (400, s_folders), (700, s_render), (6000, s_after_render), (5000, s_after_quick), (500, s_remove), (500, s_twins), (600, s_copies), (600, s_drag), (600, s_cap_drag), (500, s_marquee),
         (1200, s_cap_docked), (500, s_relative1), (1500, s_relative2), (1500, s_relative3), (400, s_finish)]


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
