"""End-to-end check of the Attributes panel, run inside Autograph with --exe_script.

Builds a small scene, selects layers, opens the panel from the Panels menu, exercises the
backend slots the UI calls, writes screenshots and report.json to probes/out/panel, then closes
the project without saving and quits.
"""
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QObject, Qt, QTimer, Q_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtQuick import QQuickItem  # noqa: F401

PANEL_LABEL = "Attributes"
# Replace mode (AG4D_TAKEOVER=1 in the environment): the panel is not opened from the Panels
# menu, Autograph's own Inspector shows it (ap_takeover.py). The test then runs on that one.
HOSTED = os.environ.get("AG4D_TAKEOVER", "") in ("1", "all")
TAB_LABEL = "Inspector" if HOSTED else PANEL_LABEL
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "panel")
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
    backend()   # brings the panel to the front if Autograph's Text panel covered it
    p = panel()
    cap = Autograph.app.getActiveProject().screenCapturePanel(p)
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name))
        step("captured " + name)
    else:
        report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))


def to_front():
    """Click the panel's tab title. Since Autograph 2027.0.1, selecting a text layer opens
    Autograph's own Text panel as a tab in the container that holds it, in front of this
    panel; a hidden panel does not poll (probes/probe_text_layer.py)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    for it in all_items():
        try:
            if it.property("text") != TAB_LABEL or not it.isVisible():
                continue
            x, tabbed = it, False
            for _ in range(8):
                x = x.parentItem()
                if x is None:
                    break
                if "Tab" in x.metaObject().className():
                    tabbed = True
                    break
            if not tabbed:
                continue
            win = it.window()
            pt = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
            for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
                QCoreApplication.sendEvent(win, QMouseEvent(kind, pt, QPointF(win.mapToGlobal(pt.toPoint())), Qt.LeftButton, buttons, Qt.NoModifier))
            report.setdefault("to_front", 0)
            report["to_front"] += 1
            return True
        except Exception:
            pass
    return False


def backend():
    root = find(object_name="attributesPanelRoot")
    if root is not None and not root.isVisible() and to_front():
        root.property("backend").refreshNow()
    return root.property("backend") if root is not None else None


def rows():
    return list(backend().debugRows())


def row(label, kind=None, nth=0):
    hits = [r for r in rows() if r["label"] == label and (kind is None or r["kind"] == kind)]
    return hits[nth] if len(hits) > nth else None


def call(name, *args):
    b = backend()
    return getattr(b, name)(*args)


# ---------------------------------------------------------------- steps

def s_scene():
    # The presets this test saves go to a file of its own, from the first step on: every panel
    # shares one store (ap_presets.shared()), and steps run alone with AG_ONLY save presets too.
    import ap_presets
    ap_presets.shared().use_file(os.path.join(OUT, "presets_test.json"))
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    a = Autograph.Layer2D()
    comp.addLayer(a, True)
    a.setDisplayName("Plate")
    gen = Autograph.Effect("Autograph.ConstantGenerator")
    a.param("source").setGeneratorEffect(gen, 0, True)
    blur = Autograph.Effect("Autograph.BlurModifier")
    a.param("source").getModifiersList(0).addModifier(blur, True)
    b = Autograph.Layer2D()
    comp.addLayer(b, True)
    b.setDisplayName("Title")
    b.param("source").setGeneratorEffect(Autograph.TextGenerator(), 0, True)
    c = Autograph.Layer2D()
    comp.addLayer(c, True)
    a.param("opacity").setValue(0.25, 0.0, 0, True)
    a.param("opacity").setValue(0.75, 1.0, 0, True)
    cam = Autograph.CameraLayer()
    comp.addLayer(cam, True)
    comp2 = proj.createComposition(None, True)
    K.extend([proj, comp, a, b, c, gen, blur, cam, comp2])
    S.update(proj=proj, comp=comp, a=a, b=b, c=c, cam=cam, comp2=comp2)
    tl = proj.getLastFocusedTimelinePanel()
    S["tl"] = tl
    report["active_comp"] = tl.activeComposition.getUniqueName() if tl.activeComposition is not None else None
    tl.setSelectedRows([tl.getRow(a)])
    step("scene built; selected Plate")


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
    if panel() is not None:
        step("panel already open")
        return
    step("Panels menu: %s" % menu_entry(PANEL_LABEL, True))


def s_entry():
    if not S.get("menu"):
        return
    entry = find(text=PANEL_LABEL, menu_bar=False)
    if entry is None:
        raise RuntimeError("Panels > Attributes not found")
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
    check("panel_type", type(p).__name__ == ("Panel" if HOSTED else "AttributesPanel"), type(p).__name__)
    root = find(object_name="attributesPanelRoot")
    check("qml_root_loaded", root is not None, "attributesPanelRoot %s" % ("found" if root else "missing: error panel?"))
    if root is not None:
        root.setProperty("debugWidth", 540)


def s_position():
    b = backend()
    check("target", b.property("targetName") == "Plate" and b.property("targetCount") == 1,
          "%s / %s" % (b.property("targetName"), b.property("targetCount")))
    report["tabs"] = [dict(t) for t in b.property("tabs")]
    report["rows_position"] = [(r["kind"], r["depth"], r["label"], r["hidden"]) for r in rows()]
    pos = row("Position", "value")
    check("position_row", pos is not None and pos["state"].get("vals") == [0.0, 0.0], str(pos))
    call("setValue", pos["id"], 0, 120.0)
    call("setValue", pos["id"], 1, -40.0)
    got = list(S["a"].param("transform").param("position").getValues(0.0))
    check("set_position", got == [120.0, -40.0], str(got))
    sc = row("Scale", "value")
    call("setValue", sc["id"], 0, 0.5)
    got = list(S["a"].param("transform").param("scale").getValues(0.0))
    check("set_scale_single_mode", got == [0.5, 0.5], "%s (mode %s)" % (got, sc["state"].get("mode")))
    rot = row("Rotation", "value")
    call("beginEdit", rot["id"])
    for v in (5.0, 10.0, 15.0):
        call("setValue", rot["id"], 0, v)
    call("endEdit")
    check("set_rotation_in_macro", list(S["a"].param("transform").param("rotation").getValues(0.0)) == [15.0])
    call("toggleKey", rot["id"])
    curve = S["a"].param("transform").param("rotation").getCurve(0)
    check("key_added", curve.getKeyFrameCount() == 1, "count %s" % curve.getKeyFrameCount())
    call("refreshNow")
    check("key_state_on_key", row("Rotation", "value")["state"].get("key") == 2, str(row("Rotation", "value")["state"]))
    call("toggleKey", rot["id"])
    check("key_removed", curve.getKeyFrameCount() == 0, "count %s" % curve.getKeyFrameCount())


def s_dimension_mode():
    pos = row("Position", "value")
    call("setDimensionMode", pos["id"], 1)
    p = S["a"].param("transform").param("position")
    check("separated", p.getDimensionMode() == Autograph.Param.DimensionMode.Separated, p.getDimensionMode().name)
    call("refreshNow")
    pos = row("Position", "value")
    info = dict(call("slotInfo", pos["id"]))
    check("slot_info_separated", info.get("ok") and len(info.get("dims", [])) == 2 and info.get("slotType") == "Numeric", str(info))
    # separated: one row per dimension below the value, each edited and keyed on its own
    subs = [r for r in rows() if r["parent"] == pos["id"] and r["subDim"] >= 0]
    check("separated_sub_rows", pos["separated"] and [(r["label"], r["subDim"]) for r in subs] == [("X", 0), ("Y", 1)],
          str([(r["label"], r["subDim"]) for r in subs]))
    call("setValue", subs[1]["id"], 0, 5.0)
    call("toggleKey", subs[1]["id"])
    check("sub_row_edit", list(p.getValues(0.0))[1] == 5.0 and p.getCurve(1).getKeyFrameCount() == 1
          and p.getCurve(0).getKeyFrameCount() == 0, "%s %s %s" % (list(p.getValues(0.0)), p.getCurve(0).getKeyFrameCount(), p.getCurve(1).getKeyFrameCount()))
    call("toggleKey", subs[1]["id"])
    call("setValue", subs[1]["id"], 0, -40.0)
    call("setGenerator", subs[1]["id"], 0, "Autograph.Noise1DGenerator")
    call("refreshNow")
    call("refreshNow")
    pos = row("Position", "value")
    suby = [r for r in rows() if r["parent"] == pos["id"] and r["subDim"] == 1][0]
    subx = [r for r in rows() if r["parent"] == pos["id"] and r["subDim"] == 0][0]
    check("generator_on_y", "Noise" in suby["state"].get("gen", "") and not subx["state"].get("gen") and suby["hasKids"], str(suby["state"]))
    report["rows_after_generator"] = [(r["kind"], r["depth"], r["label"], r["hidden"]) for r in rows()]
    call("setGenerator", pos["id"], 1, "")
    call("setDimensionMode", pos["id"], 0)
    call("refreshNow")
    check("generator_removed", not row("Position", "value")["state"].get("gen"), str(row("Position", "value")["state"]))


def s_modifier():
    rot = row("Rotation", "value")
    call("addModifier", rot["id"], 0, "Autograph.MathOpModifier")
    call("refreshNow")
    rot = row("Rotation", "value")
    check("modifier_added", rot["state"].get("nmods") == 1, str(rot["state"]))
    eff = row("Math", "effect")
    check("modifier_row", eff is not None, str(eff))
    if eff:
        call("setEffectEnabled", eff["id"], False)
        call("refreshNow")
        check("modifier_disabled", row("Math", "effect")["state"].get("enabled") is False, str(row("Math", "effect")["state"]))
        call("toggleCollapsed", eff["id"])


def s_cap_position():
    capture("01_position.png")


def s_tabs():
    call("removeEffect", row("Math", "effect")["id"])
    call("refreshNow")
    check("modifier_removed", row("Math", "effect") is None)
    call("clickTab", "source", False)
    report["rows_source"] = [(r["kind"], r["depth"], r["label"], r["hidden"]) for r in rows()]
    check("source_generator_row", row("Constant", "effect") is not None)
    check("source_modifier_row", row("Blur", "effect") is not None)
    blur = row("Blur", "effect")
    if blur:
        call("toggleCollapsed", blur["id"])


def s_cap_source():
    capture("02_source.png")


def s_blend():
    call("clickTab", "blend", False)
    call("clickTab", "time", True)
    op = row("Opacity", "value")
    check("opacity_animated", op is not None and op["state"].get("key") in (1, 2), str(op))
    mode = row("Mode", "value")
    call("setValue", mode["id"], 0, "Screen")
    check("blend_mode_set", list(S["a"].param("blendMode").getValues(0.0)) == ["Screen"])
    S["tl"].currentTime = S["tl"].secondsToTimecode(0.5)
    call("refreshNow")
    op = row("Opacity", "value")
    check("opacity_at_half", abs(op["state"]["vals"][0] - 0.5) < 1e-6 and op["state"]["key"] == 1, str(op["state"]))
    call("setValue", op["id"], 0, 0.9)
    c = S["a"].param("opacity").getCurve(0)
    check("edit_on_animated_adds_key", c.getKeyFrameCount() == 3, "count %s" % c.getKeyFrameCount())


def s_cap_blend():
    capture("03_blend_time.png")


def s_multi():
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["a"]), tl.getRow(S["b"]), tl.getRow(S["c"])])
    call("refreshNow")
    b = backend()
    check("multi_count", b.property("targetCount") == 3, str(b.property("targetCount")))
    call("clickTab", "position", False)
    call("clickTab", "mask", True)
    pos = row("Position", "value")
    check("mixed_flag", pos["state"].get("mixed") is True, str(pos["state"]))
    call("setValue", pos["id"], 0, 77.0)
    xs = [l.param("transform").param("position").getValues(0.5)[0] for l in (S["a"], S["b"], S["c"])]
    check("multi_edit", xs == [77.0, 77.0, 77.0], str(xs))
    dim = row("Dimension", "value")
    check("dimension_row", dim is not None and dim["state"].get("vals") == [False], str(dim))
    report["overview"] = [dict(o) for o in b.property("overview")]


def s_front():
    # Selecting the text layer Title makes Autograph bring its Text panel to the front a moment
    # later, after s_multi already brought this panel back: once more, in a step of its own.
    backend()


def s_cap_multi():
    capture("04_multi_position_mask.png")


def s_filter():
    b = backend()
    b.setProperty("filterText", "anchor")
    visible = [r["label"] for r in rows() if not r["hidden"] and r["kind"] == "value"]
    check("filter_text", visible == ["Anchor Point"], str(visible))


def s_cap_filter():
    capture("05_filter.png")


def s_toggles():
    b = backend()
    b.setProperty("filterText", "")
    b.setProperty("showOverview", False)


def s_cap_no_overview():
    capture("06_properties_only.png")


def s_toggles2():
    b = backend()
    b.setProperty("showOverview", True)
    b.setProperty("showProperties", False)


def s_cap_no_props():
    capture("07_overview_only.png")
    b = backend()
    b.setProperty("showProperties", True)


def s_3d():
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["b"])])
    call("refreshNow")
    call("clickTab", "position", False)
    dim = row("Dimension", "value")
    call("setValue", dim["id"], 0, True)
    call("refreshNow")
    call("refreshNow")
    labels = [r["label"] for r in rows() if r["kind"] == "group"]
    check("transform3d_shown", "Transform 3D" in labels and "Transform" not in labels, str(labels))


def s_cap_3d():
    capture("08_title_3d.png")


def _open_popup(kind, mode, label="Rotation"):
    from PySide6.QtCore import Q_ARG
    root = find(object_name="attributesPanelRoot")
    r = row(label, "value") or row(label, "group")
    return QMetaObject.invokeMethod(root, "openEffectPopup", Q_ARG("QVariant", root), Q_ARG("QVariant", r["id"] if r else -1),
                                    Q_ARG("QVariant", kind), Q_ARG("QVariant", mode))


def _close_popups():
    root = find(object_name="attributesPanelRoot")
    for child in root.findChildren(QObject):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith(("EffectPopup", "Popup")):
            QMetaObject.invokeMethod(child, "close")


def _cap_window(name):
    cap = Autograph.app.getActiveProject().screenCaptureMainWindow()
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name))
        step("captured " + name)


def s_popup():
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["a"])])
    call("refreshNow")
    call("clickTab", "position", False)
    rot = row("Rotation", "value")
    call("addModifier", rot["id"], 0, "Autograph.MathOpModifier")
    call("addModifier", rot["id"], 0, "Autograph.Noise1DModifier")
    call("refreshNow")
    call("refreshNow")
    step("openEffectPopup add/mod: %s" % _open_popup("mod", "add"))


def s_cap_popup():
    _cap_window("09_modifier_add_popup.png")
    report["catalog_numeric_mods"] = dict(call("catalog", "mod", "Numeric"))
    _close_popups()


def s_popup_applied():
    step("openEffectPopup applied/mod: %s" % _open_popup("mod", "applied"))


def s_cap_popup_applied():
    _cap_window("09b_modifier_applied_popup.png")
    rot = row("Rotation", "value")
    idx = call("revealEffect", rot["id"], "mod", 0, 1)
    check("reveal_modifier_row", idx >= 0, str(idx))
    _close_popups()


def s_popup_gen():
    call("clickTab", "source", False)
    step("openEffectPopup add/gen on Source: %s" % _open_popup("gen", "add", "Source"))


def s_cap_popup_gen():
    _cap_window("09c_generator_add_popup.png")
    src = row("Source", "group")
    report["project_sources"] = [dict(x) for x in call("projectSources", src["id"])]
    _close_popups()


def s_composition():
    S["tl"].setSelectedRows([])
    call("refreshNow")
    b = backend()
    check("composition_fallback", b.property("targetKind") == "Active composition" and b.property("targetCount") == 1,
          "%s / %s / %s" % (b.property("targetName"), b.property("targetKind"), b.property("targetCount")))
    report["tabs_composition"] = [dict(t) for t in b.property("tabs")]
    for t in report["tabs_composition"][1:]:
        call("clickTab", t["id"], True)
    report["rows_composition"] = [(r["kind"], r["depth"], r["label"], r["editor"]) for r in rows()]
    check("composition_rows", len([r for r in rows() if r["kind"] == "value"]) > 0, "%d rows" % len(rows()))


def s_cap_composition():
    capture("11_composition.png")


def s_project_selection():
    # Select the second composition in the Project panel, the way a click would.
    from PySide6.QtCore import QItemSelectionModel, QModelIndex
    b = backend()
    sel = b._projsel
    sel.paths()
    ok = False
    for sm, role in sel._models:
        model = sm.model()
        for r in range(model.rowCount(QModelIndex())):
            idx = model.index(r, 0, QModelIndex())
            if model.data(idx, role) == S["comp2"].getDisplayName():
                sm.select(idx, QItemSelectionModel.ClearAndSelect)
                ok = True
    check("project_panel_model_found", ok, "models: %d" % len(sel._models))
    call("refreshNow")
    check("project_selection_target", b.property("targetName") == S["comp2"].getDisplayName() and b.property("targetKind") == "Composition",
          "%s / %s" % (b.property("targetName"), b.property("targetKind")))


def s_camera():
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["cam"])])
    call("refreshNow")
    b = backend()
    check("camera_target", b.property("targetKind") == "Camera", "%s / %s" % (b.property("targetName"), b.property("targetKind")))
    report["tabs_camera"] = [dict(t) for t in b.property("tabs")]
    report["rows_camera"] = [(r["kind"], r["depth"], r["label"], r["editor"]) for r in rows()]
    check("camera_rows", len([r for r in rows() if r["kind"] == "value"]) > 0, "%d rows" % len(rows()))


def s_cap_camera():
    capture("12_camera.png")


def s_text_generator():
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["b"])])
    call("refreshNow")
    call("clickTab", "source", False)
    report["rows_text_source"] = [(r["kind"], r["depth"], r["label"], r["editor"]) for r in rows()]
    b = backend()
    b.setProperty("overviewRatio", 0.18)


def s_cap_text():
    capture("13_text_source.png")


def tree():
    return list(backend().debugTree())


def crumbs():
    return [dict(c)["label"] for c in backend().property("crumbs")]


def menu(rid):
    return {dict(e)["arg"]: dict(e)["enabled"] for e in call("valueMenu", rid) if not dict(e)["sep"]}


def s_menu():
    # The value menu on the Null layer's rotation: copy / paste / reset / link / animation.
    tl = S["tl"]
    rb = S["b"].param("transform").param("rotation")
    rc = S["c"].param("transform").param("rotation")
    tl.setSelectedRows([tl.getRow(S["b"])])
    call("refreshNow")
    call("clickTab", "position", False)
    call("setValue", row("Rotation", "value")["id"], 0, 45.0)
    call("refreshNow")
    call("menuAction", row("Rotation", "value")["id"], "copy")
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("refreshNow")
    rot = row("Rotation", "value")
    m = menu(rot["id"])
    report["value_menu"] = [dict(e) for e in call("valueMenu", rot["id"])]
    order = [e["arg"] for e in report["value_menu"] if not e["sep"]]
    check("menu_copy_above_keys", order.index("copy") < order.index("key") and order.index("paste") < order.index("key"), str(order))
    check("menu_entries", m.get("reset") and m.get("copy") and m.get("paste") and m.get("reveal")
          and m.get("clearanim") is False, str(m))
    call("menuAction", rot["id"], "paste")
    check("menu_paste", list(rc.getValues(0.0)) == [45.0], str(list(rc.getValues(0.0))))
    call("menuAction", rot["id"], "reset")
    check("menu_reset", list(rc.getValues(0.0)) == [0.0], str(list(rc.getValues(0.0))))
    call("toggleKey", rot["id"])
    call("refreshNow")
    check("menu_clearanim_enabled", menu(row("Rotation", "value")["id"]).get("clearanim") is True, str(menu(row("Rotation", "value")["id"])))
    call("menuAction", row("Rotation", "value")["id"], "clearanim")
    check("menu_clearanim", rc.getCurve(0).getKeyFrameCount() == 0, str(rc.getCurve(0).getKeyFrameCount()))
    # link the Null's opacity to the Title's (Title is a 3D layer, so its rotation has 3 values)
    oc = S["c"].param("opacity")
    tl.setSelectedRows([tl.getRow(S["b"])])
    call("refreshNow")
    call("clickTab", "blend", False)
    call("setValue", row("Opacity", "value")["id"], 0, 0.5)
    call("refreshNow")
    call("menuAction", row("Opacity", "value")["id"], "copy")
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("refreshNow")
    op = row("Opacity", "value")
    check("menu_link_offered", menu(op["id"]).get("pastelink") is True, str(menu(op["id"])))
    call("menuAction", op["id"], "pastelink")
    call("refreshNow")
    call("refreshNow")
    op = row("Opacity", "value")
    check("menu_link", list(oc.getValues(0.0)) == [0.5] and op["state"].get("gen", "").startswith("Link: Title"),
          "%s %s" % (list(oc.getValues(0.0)), op["state"]))
    check("menu_unlink_offered", menu(op["id"]).get("unlink") is True, str(menu(op["id"])))
    call("menuAction", op["id"], "unlink")
    call("refreshNow")
    call("refreshNow")
    check("menu_unlink", list(oc.getValues(0.0)) == [1.0] and not row("Opacity", "value")["state"].get("gen"),
          "%s %s" % (list(oc.getValues(0.0)), row("Opacity", "value")["state"]))
    call("clickTab", "position", False)
    # separated layout for the screenshot
    call("setDimensionMode", row("Position", "value")["id"], 1)
    call("refreshNow")
    call("refreshNow")


def s_cap_menu():
    capture("17_separated.png")
    call("setDimensionMode", row("Position", "value")["id"], 0)
    call("refreshNow")
    # collapse arrow of a value: Plate's rotation carries modifiers
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["a"])])
    call("refreshNow")
    call("refreshNow")
    rot = row("Rotation", "value")
    eff = row("Math", "effect")
    check("value_has_kids", rot["hasKids"] and eff is not None and not eff["hidden"], str(rot))
    call("toggleCollapsed", rot["id"])
    check("value_collapsed", row("Math", "effect")["hidden"] is True, str(row("Math", "effect")))
    call("toggleCollapsed", rot["id"])
    check("value_expanded", row("Math", "effect")["hidden"] is False, str(row("Math", "effect")))
    # the list of applied modifiers opens one in the breadcrumb
    call("focusSlot", rot["id"], "mod", 0, 0)
    check("focus_from_popup", crumbs() == ["Plate", "Math"], str(crumbs()))
    call("focusUp")
    # a generator selected on its own (click on the source in the Inspector) shows inside its layer
    gen = S["a"].param("source").getGeneratorEffect(0)
    tl.setSelectedRows([tl.getRow(gen)])
    call("refreshNow")
    call("refreshNow")
    b = backend()
    check("owner_crumbs", crumbs() == ["Plate", "Constant"] and b.property("targetKind") == "Generator",
          "%s / %s" % (crumbs(), b.property("targetKind")))
    report["rows_owner_focus"] = [(r["kind"], r["depth"], r["label"]) for r in rows()][:12]


def s_cap_owner():
    capture("18_selected_generator.png")
    b = backend()
    call("focusLevel", 0)
    call("refreshNow")
    check("owner_back_to_layer", crumbs() == ["Plate"] and b.property("targetKind") == "Layer"
          and any(r["kind"] == "group" and r["label"] == "Transform" for r in rows()), "%s / %s" % (crumbs(), b.property("targetKind")))


def s_tree():
    # Plate (source: Constant + Blur) with a driven opacity and a rotation modifier; Title; Null.
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["a"])])
    call("refreshNow")
    call("clickTab", "blend", False)
    call("addModifier", row("Opacity", "value")["id"], 0, "Autograph.MathOpModifier")
    # a modifier on a two-dimensional value, and a generator on the Transform itself
    call("clickTab", "position", False)
    call("addModifier", row("Anchor Point", "value")["id"], 0, "Autograph.MathOp2DModifier")
    call("refreshNow")
    call("refreshNow")
    ap = row("Anchor Point", "value")
    check("modifier_2d_counted", ap["state"].get("nmods") == 1, str(ap["state"]))
    tr = row("Transform", "group")
    info = dict(call("slotInfo", tr["id"]))
    check("transform_takes_generator", info.get("canGen") and info.get("slotType") == "Transform2D", str(info))
    call("setGenerator", tr["id"], 0, "Autograph.AffineTransform2DParamSwitchGenerator")
    call("refreshNow")
    call("refreshNow")
    check("transform_generator_set", row("Transform", "group")["state"].get("gen") == "Switch", str(row("Transform", "group")["state"]))
    tl.setSelectedRows([tl.getRow(S["a"]), tl.getRow(S["b"]), tl.getRow(S["c"])])
    call("refreshNow")
    call("refreshNow")
    rows_ = tree()
    report["tree"] = [(r["kind"], r["depth"], r["label"], r["hidden"]) for r in rows_]
    layers = [r for r in rows_ if r["kind"] == "tlayer"]
    check("tree_layers", [r["label"] for r in layers] == ["Null_3", "Title", "Plate"], str([r["label"] for r in layers]))
    plate = [r for r in layers if r["label"] == "Plate"][0]
    check("tree_layer_state", plate["state"].get("gen") == "Constant" and "blend" in plate["state"] and "opacity" in plate["state"],
          str({k: v for k, v in plate["state"].items() if k not in ("blend", "opacity")}))
    slots = [r["label"] for r in rows_ if r["kind"] == "tslot" and r["depth"] == 1]
    check("tree_slots", slots == ["Source", "Mask", "Transform"] * 3, str(slots))
    check("tree_source_modifier", any(r["kind"] == "effect" and r["label"] == "Blur" for r in rows_), "no Blur row")
    src = [r for r in rows_ if r["kind"] == "tslot" and r["label"] == "Source"][-1]
    check("tree_tags", [t["name"] for t in src["state"].get("tags", [])] == ["Blur"], str(src["state"]))
    drv = [(r["kind"], r["depth"], r["label"]) for r in rows_ if r["kind"] in ("tgroup", "tparam")]
    check("tree_other", drv[:1] == [("tgroup", 1, "Other")]
          and sorted(d[2] for d in drv[1:]) == ["Anchor Point", "Opacity", "Rotation"] and all(d[1] == 2 for d in drv[1:]), str(drv))
    anchor = [r for r in rows_ if r["kind"] == "tparam" and r["label"] == "Anchor Point"][0]
    check("tree_tags_2d", [t["name"] for t in anchor["state"].get("tags", [])] == ["Math"], str(anchor["state"]))
    trs = [r for r in rows_ if r["kind"] == "tslot" and r["label"] == "Transform"][-1]
    check("tree_transform_generator", trs["state"].get("gen") == "Switch", str(trs["state"]))
    # FX toggle on the Source slot disables its modifiers
    def plate_source():     # row ids change whenever the tree is rebuilt
        return [r for r in tree() if r["kind"] == "tslot" and r["label"] == "Source" and r["depth"] == 1][-1]
    call("setAllModifiersEnabled", plate_source()["id"], False)
    call("refreshNow")
    src2 = plate_source()
    check("tree_fx_off", src2["state"].get("fx") is False, str(src2["state"]))
    call("setAllModifiersEnabled", plate_source()["id"], True)
    # expand everything for the screenshot
    for r in tree():
        if r["kind"] in ("tslot", "tparam") and r["label"] in ("Transform", "Rotation", "Opacity"):
            call("toggleTreeCollapsed", r["id"])
    backend().setProperty("overviewRatio", 0.45)


def s_cap_tree():
    capture("14_layer_tree.png")
    b = backend()
    idx = [o["index"] for o in b.property("overview") if o["name"] == "Title"][0]
    call("toggleTreeShown", idx)
    check("tree_chip_hides", [r["label"] for r in tree() if r["kind"] == "tlayer"] == ["Null_3", "Plate"],
          str([r["label"] for r in tree() if r["kind"] == "tlayer"]))
    call("toggleTreeShown", idx)
    before = b.property("targetName")
    call("stepPrimary", 1)
    check("step_primary", b.property("targetName") != before, "%s -> %s" % (before, b.property("targetName")))


def s_focus():
    # Click the Blur tag on Plate's Source: the Properties show the modifier, "Plate > Blur".
    b = backend()
    src = [r for r in tree() if r["kind"] == "tslot" and r["label"] == "Source" and r["depth"] == 1][-1]
    tag = src["state"]["tags"][0]
    call("focusTag", src["id"], tag["dim"], tag["index"])
    check("focus_crumbs", crumbs() == ["Plate", "Blur"] and b.property("focused") is True, str(crumbs()))
    check("focus_kind", b.property("targetKind") == "Modifier", b.property("targetKind"))
    labels = [r["label"] for r in rows() if r["kind"] == "value"]
    check("focus_rows", len(labels) > 0 and "Opacity" not in labels and not any(r["kind"] == "group" and r["label"] == "Transform" for r in rows()), str(labels))
    report["rows_focus"] = [(r["kind"], r["depth"], r["label"], r["editor"]) for r in rows()]
    report["tabs_focus"] = [dict(t)["label"] for t in b.property("tabs")]
    b.setProperty("treeSplit", 120)


def s_cap_focus():
    capture("16_focus_modifier.png")
    b = backend()
    call("refreshNow")
    check("focus_survives_poll", crumbs() == ["Plate", "Blur"], str(crumbs()))
    call("focusLevel", 0)
    check("focus_back", crumbs() == ["Plate"] and b.property("focused") is False and b.property("targetKind") == "Layer", str(crumbs()))
    check("focus_tabs_restored", any(r["kind"] == "group" and r["label"] == "Transform" for r in rows()),
          str([dict(t) for t in b.property("tabs")]))
    eff = [r for r in tree() if r["kind"] == "effect" and r["label"] == "Blur"][0]
    call("focusEffect", eff["id"])
    check("focus_from_row", crumbs() == ["Plate", "Blur"], str(crumbs()))
    call("focusUp")
    check("focus_up", crumbs() == ["Plate"], str(crumbs()))
    b.setProperty("treeSplit", 170)


def s_custom_tabs():
    S["tl"].setSelectedRows([])
    call("refreshNow")
    b = backend()
    check("can_customize", b.property("canCustomize") is True, str(b.property("canCustomize")))
    n0 = len(b.property("tabs"))
    call("addTab")
    tabs = [dict(t) for t in b.property("tabs")]
    check("tab_added", len(tabs) == n0 + 1 and tabs[-1].get("custom") and tabs[-1].get("active"), str(tabs))
    tab_id = tabs[-1]["id"]
    call("renameTab", tab_id, "Controls")
    tabs = [dict(t) for t in b.property("tabs")]
    check("tab_renamed", tabs[-1]["label"] == "Controls", str(tabs[-1]))
    tab_id = tabs[-1]["id"]
    for pid in ("NumericParam", "CheckBoxParam", "ColorParam", "ComboBoxParam", "Numeric2DParam", "TextFieldParam"):
        call("addParam", tab_id, pid)
    vals = [r for r in rows() if r["kind"] == "value"]
    check("custom_params_added", [r["label"] for r in vals] == ["Number", "Checkbox", "Color", "Drop-Down Menu", "2D Number", "Text"],
          str([r["label"] for r in vals]))
    call("setValue", vals[0]["id"], 0, 42.0)
    call("renameParam", vals[0]["id"], "Speed")
    call("removeParam", [r for r in rows() if r["kind"] == "value"][1]["id"])
    vals = [r for r in rows() if r["kind"] == "value"]
    check("custom_param_edit", vals[0]["label"] == "Speed" and vals[0]["state"]["vals"] == [42.0] and len(vals) == 5,
          str([(r["label"], r["state"].get("vals")) for r in vals]))
    report["rows_custom_tab"] = [(r["kind"], r["depth"], r["label"], r["editor"]) for r in rows()]


def s_cap_custom():
    capture("15_custom_tab.png")
    b = backend()
    tab_id = [dict(t) for t in b.property("tabs")][-1]["id"]
    call("removeTab", tab_id)
    check("tab_removed", not any(dict(t).get("custom") for t in b.property("tabs")), str([dict(t) for t in b.property("tabs")]))


def s_nested_tabs():
    # A Cloner as the Null's source: its long list is split into tabs, shown inside the list.
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("clickTab", "source", False)
    call("setGenerator", row("Source", "group")["id"], 0, "Autograph.Instancer")
    call("refreshNow")
    call("refreshNow")
    call("refreshNow")
    eff = row("Cloner", "effect")
    check("cloner_icon", eff is not None and eff["icon"].endswith("Generators/Instancer"), str(eff and eff["icon"]))
    bar = [r for r in rows() if r["kind"] == "tabs"]
    want = ["General", "Transform", "Index", "Time", "Blend", "Motion Blur"]
    check("nested_tab_bar", len(bar) == 1 and bar[0]["tabs"] == want and bar[0]["state"].get("active") == ["form:_mainForm/general"],
          str([(b["tabs"], b["state"]) for b in bar]))

    def shown():
        return [r["label"] for r in rows() if r["kind"] == "value" and not r["hidden"]]
    check("nested_first_tab", "Instance Mode" in shown() and "Instance Opacity" not in shown() and "Shutter Angle" not in shown(), str(shown()))
    call("clickNestedTab", bar[0]["id"], "form:_mainForm/blend", False)
    check("nested_switch", "Instance Opacity" in shown() and "Instance Mode" not in shown(), str(shown()))
    call("clickNestedTab", bar[0]["id"], "form:_mainForm/time", True)
    check("nested_multi", "Instance Opacity" in shown() and "Instance Time Offset" in shown(), str(shown()))
    report["rows_cloner"] = [(r["kind"], r["depth"], r["label"], r["hidden"]) for r in rows()]
    backend().setProperty("overviewRatio", 0.2)


def s_cap_nested():
    capture("19_nested_tabs.png")
    b = backend()
    call("focusSlot", row("Source", "group")["id"], "gen", 0, 0)
    labels = [dict(t)["label"] for t in b.property("tabs")]
    check("focus_effect_tabs", crumbs() == ["Null_3", "Cloner"] and labels == ["General", "Transform", "Index", "Time", "Blend", "Motion Blur"],
          "%s %s" % (crumbs(), labels))
    call("clickTab", "form:_mainForm/transform", False)
    check("focus_effect_tab_rows", any(r["label"] == "Instance Transform 1" for r in rows()), str([r["label"] for r in rows()][:8]))


def s_cap_nested2():
    capture("20_cloner_focus.png")
    b = backend()
    call("focusUp")
    # a Circle falls under the common split: General / Format / Motion Blur
    call("setGenerator", row("Source", "group")["id"], 0, "Autograph.CircleGenerator")
    call("refreshNow")
    call("refreshNow")
    call("refreshNow")
    bar = [r for r in rows() if r["kind"] == "tabs"]
    check("circle_tabs", len(bar) == 1 and bar[0]["tabs"] == ["General", "Format", "Motion Blur"], str([x["tabs"] for x in bar]))
    math = None
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["a"])])
    call("refreshNow")
    call("refreshNow")
    call("clickTab", "position", False)
    math = row("Math", "effect")
    check("math_icon", math is not None and math["icon"].endswith("Modifiers/Num_Math"), str(math and math["icon"]))


def s_layer_list():
    # The generator popup's layer list: a Layer Image linked to a layer of the composition.
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("clickTab", "source", False)
    src = row("Source", "group")
    layers = [dict(x) for x in call("layerSources", src["id"])]
    report["layer_sources"] = layers
    names = [x["name"].split("|")[-1].strip() for x in layers]
    check("layer_list", "Plate" in names and "Title" in names and S["c"].getDisplayName() not in names
          and all(x["name"][:3].isdigit() and x["color"].startswith("#") for x in layers), str(layers))
    info = dict(call("slotInfo", src["id"]))
    check("layer_image_id", info.get("layerImageId") == "Autograph.GetLayerImageGenerator", str(info.get("layerImageId")))
    title = [x for x in layers if x["name"].endswith("Title")][0]
    call("setLayerImageFrom", src["id"], 0, title["id"])
    call("refreshNow")
    g = S["c"].param("source").getGeneratorEffect(0)
    link = g.param("layer").getGeneratorEffect(0) if g is not None and g.param("layer") is not None else None
    got = (g.getDisplayName() if g is not None else None, link.getDisplayName() if link is not None else None,
           g.param("layerSource").getValues(INV)[0] if g is not None else None, g.param("which").getValues(INV)[0] if g is not None else None)
    check("layer_image_linked", got == ("Layer Image", "Title", "LinkedLayer", "SourceWithEffects"), str(got))
    step("openEffectPopup add/gen with layers: %s" % _open_popup("gen", "add", "Source"))
    root = find(object_name="attributesPanelRoot")
    for child in root.findChildren(QObject):
        if child.metaObject().className().startswith("EffectPopup"):
            child.setProperty("showLayers", True)


def s_cap_layer_list():
    _cap_window("21_layer_list_popup.png")
    root = find(object_name="attributesPanelRoot")
    box = [c for c in root.findChildren(QObject) if c.objectName() == "layerBox"]
    check("layer_box_shown", len(box) == 1 and box[0].property("visible") is True and len(box[0].property("items")) >= 2,
          str([(c.property("visible"), len(c.property("items") or [])) for c in box]))
    _close_popups()


def _close_popups():
    root = find(object_name="attributesPanelRoot")
    for child in root.findChildren(QObject):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith(("EffectPopup", "Popup")):
            QMetaObject.invokeMethod(child, "close")


def s_parenting():
    from PySide6.QtCore import Q_ARG
    # Reset Parent / New Parent in the Parenting group (Position tab). Three fresh 2D layers:
    # Kid hangs below Mother; Other is a second layer to follow. Every change keeps Kid where
    # it is on screen.
    import ap_parent
    _close_popups()
    comp, tl = S["comp"], S["tl"]
    made = {}
    for name, pos, rot, scale in (("Mother", [300.0, 120.0], 30.0, 0.5), ("Other", [-200.0, 40.0], -15.0, 2.0), ("Kid", [40.0, 10.0], 5.0, 1.0)):
        x = Autograph.Layer2D()
        comp.addLayer(x, True)
        x.setDisplayName(name)
        tr = x.param("transform")
        tr.position.setValues(pos, INV, True)
        tr.rotation.setValue(rot, INV, 0, True)
        tr.scale.setValues([scale] * len(tr.scale.getValues(INV)), INV, True)
        made[name] = x
    K.extend(made.values())
    S["par"] = made
    kid, mother, other = made["Kid"], made["Mother"], made["Other"]
    real = lambda: (ap_parent.parent_layer(kid).getDisplayName() if ap_parent.parent_layer(kid) is not None else None)    # noqa: E731
    near = lambda m, n: m is not None and n is not None and max(abs(a - b) for a, b in zip(m, n)) < 1e-3    # noqa: E731
    ap_parent.set_parent(kid, mother)
    w0 = ap_parent.world(kid)
    tl.setSelectedRows([tl.getRow(kid)])
    call("refreshNow")
    call("clickTab", "position", False)
    call("refreshNow")
    reset, new = row("Reset Parent", "value"), row("New Parent", "value")
    check("parent_rows", reset is not None and new is not None and reset["state"].get("vals") == [False]
          and new["state"].get("tree") == "Mother" and not new["state"].get("on"),
          "%s | %s" % (reset and reset["state"], new and new["state"]))
    if reset is None or new is None:
        return
    # Reset Parent: no parent in practice, still listed below Mother
    call("setValue", reset["id"], 0, True)
    call("refreshNow")
    reset, new = row("Reset Parent", "value"), row("New Parent", "value")
    places = dict(ap_parent.places(comp))
    check("reset_parent", real() is None and places.get(kid.getUniqueName()) == mother.getUniqueName()
          and reset["state"].get("vals") == [True] and new["state"].get("on") and new["state"].get("text") == "",
          "real %s places %s | %s" % (real(), places, new["state"]))
    check("reset_keeps_place", near(w0, ap_parent.world(kid)), "%s -> %s" % (w0, ap_parent.world(kid)))
    saved = backend().save_project()
    check("reset_saved_in_project", saved.get("organised", {}).get(comp.getUniqueName(), {}).get(kid.getUniqueName()) == mother.getUniqueName()
          and kid.getUniqueName() in saved.get("resetParent", {}).get(comp.getUniqueName(), []), str(saved))
    call("setValue", reset["id"], 0, False)
    call("refreshNow")
    check("reset_off", real() == "Mother" and kid.getUniqueName() not in ap_parent.places(comp) and near(w0, ap_parent.world(kid)),
          "real %s places %s" % (real(), dict(ap_parent.places(comp))))
    # New Parent from the layer list: candidates and the choice
    new = row("New Parent", "value")
    cands = [dict(x) for x in call("parentCandidates", new["id"])]
    report["parent_candidates"] = cands
    names = [x["name"].split("|")[-1].strip() for x in cands[1:]]
    check("parent_candidates", cands and cands[0]["id"] == "" and "Other" in names and "Mother" in names and "Kid" not in names,
          str([x["name"] for x in cands]))
    oid = [x["id"] for x in cands if x["name"].endswith("Other")]
    call("setNewParent", new["id"], oid[0] if oid else "")
    call("refreshNow")
    new, reset = row("New Parent", "value"), row("Reset Parent", "value")
    check("new_parent", real() == "Other" and ap_parent.tree_parent_name(comp, kid) == mother.getUniqueName()
          and new["state"].get("text") == "Other" and reset["state"].get("vals") == [True],
          "real %s tree %s | %s" % (real(), ap_parent.tree_parent_name(comp, kid), new["state"]))
    check("new_parent_keeps_place", near(w0, ap_parent.world(kid)), "%s -> %s" % (w0, ap_parent.world(kid)))
    # a layer dropped on the field (the Outliner says which layer it drags)
    import ap_backend
    import time as _time
    ap_backend.DRAGGED["layers"] = [mother]
    ap_backend.DRAGGED["time"] = _time.monotonic()
    call("dropNewParent", new["id"])
    call("refreshNow")
    reset = row("Reset Parent", "value")
    check("new_parent_drop", real() == "Mother" and ap_parent.is_reset(comp, kid) and reset["state"].get("vals") == [True]
          and near(w0, ap_parent.world(kid)),
          "real %s reset %s | %s" % (real(), ap_parent.is_reset(comp, kid), reset["state"]))
    # Reset Parent is the user's to clear: choosing the tree parent as New Parent left it ticked
    call("setValue", reset["id"], 0, False)
    call("refreshNow")
    check("reset_cleared_by_user", real() == "Mother" and not ap_parent.is_reset(comp, kid)
          and row("Reset Parent", "value")["state"].get("vals") == [False], str(row("Reset Parent", "value")["state"]))
    # ticked on a top-level layer, it stays ticked
    tl.setSelectedRows([tl.getRow(other)])
    call("refreshNow")
    call("clickTab", "position", False)
    call("setValue", row("Reset Parent", "value")["id"], 0, True)
    call("refreshNow")
    check("reset_sticks_on_top_level", ap_parent.is_reset(comp, other) and row("Reset Parent", "value")["state"].get("vals") == [True],
          str(row("Reset Parent", "value")["state"]))
    call("setValue", row("Reset Parent", "value")["id"], 0, False)
    # A layer dropped on the Transform button. Not ticked: it becomes the parent, in the tree too.
    # Ticked: it becomes the New Parent; the tick and the tree place stay.
    tl.setSelectedRows([tl.getRow(kid)])
    call("refreshNow")
    call("clickTab", "position", False)

    def drop_on_transform(layer):
        ap_backend.DRAGGED["layers"] = [layer]
        ap_backend.DRAGGED["time"] = _time.monotonic()
        xf_row = row("Transform", "group")
        call("setLayerImage", xf_row["id"] if xf_row else -1, 0)
        call("refreshNow")
    drop_on_transform(other)
    check("transform_drop_parents", real() == "Other" and not ap_parent.is_reset(comp, kid)
          and ap_parent.tree_parent_name(comp, kid) == other.getUniqueName() and near(w0, ap_parent.world(kid)),
          "real %s reset %s tree %s" % (real(), ap_parent.is_reset(comp, kid), ap_parent.tree_parent_name(comp, kid)))
    drop_on_transform(mother)       # back below Mother, then tick Reset Parent
    call("setValue", row("Reset Parent", "value")["id"], 0, True)
    call("refreshNow")
    drop_on_transform(other)
    check("transform_drop_is_new_parent", real() == "Other" and ap_parent.is_reset(comp, kid)
          and ap_parent.tree_parent_name(comp, kid) == mother.getUniqueName()
          and row("Reset Parent", "value")["state"].get("vals") == [True] and near(w0, ap_parent.world(kid)),
          "real %s reset %s tree %s" % (real(), ap_parent.is_reset(comp, kid), ap_parent.tree_parent_name(comp, kid)))
    call("setValue", row("Reset Parent", "value")["id"], 0, False)
    call("refreshNow")
    # a loop is refused: Mother cannot follow Kid
    tl.setSelectedRows([tl.getRow(mother)])
    call("refreshNow")
    call("clickTab", "position", False)
    new = row("New Parent", "value")
    call("setNewParent", new["id"], kid.getUniqueName())
    call("refreshNow")
    check("new_parent_no_loop", ap_parent.parent_layer(mother) is None, str(ap_parent.parent_layer(mother)))
    # the popup in "parent" mode: only the layer list
    tl.setSelectedRows([tl.getRow(kid)])
    call("refreshNow")
    call("clickTab", "position", False)
    call("setValue", row("Reset Parent", "value")["id"], 0, True)
    call("refreshNow")
    root = find(object_name="attributesPanelRoot")
    field = find(object_name="newParentField")
    QMetaObject.invokeMethod(root, "openParentPopup", Q_ARG("QVariant", field if field is not None else root),
                             Q_ARG("QVariant", row("New Parent", "value")["id"]))


def s_cap_parenting():
    _cap_window("29_parenting.png")
    root = find(object_name="attributesPanelRoot")
    box = [c for c in root.findChildren(QObject) if c.objectName() == "layerBox"]
    check("parent_popup", len(box) == 1 and box[0].property("visible") is True and len(box[0].property("items")) >= 3,
          str([(c.property("visible"), len(c.property("items") or [])) for c in box]))
    _close_popups()


def _par():
    import ap_parent
    m = S["par"]
    return ap_parent, S["comp"], S["tl"], m["Kid"], m["Mother"], m["Other"]


def _select(layer):
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(layer)])
    call("refreshNow")
    call("clickTab", "position", False)
    call("refreshNow")


def s_dim_roundtrip1():
    # A layer alone (no parent, no children), shown here: 2D -> 3D through the Dimension row
    ap_parent, comp, tl, kid, mother, other = _par()
    _select(other)
    step("roundtrip: Other to 3D")
    call("setValue", row("Dimension", "value")["id"], 0, True)
    call("refreshNow")


def s_dim_roundtrip2():
    ap_parent, comp, tl, kid, mother, other = _par()
    _select(other)
    step("roundtrip: Other back to 2D")
    call("setValue", row("Dimension", "value")["id"], 0, False)
    call("refreshNow")
    step("roundtrip: switched")


def s_dim_roundtrip3():
    ap_parent, comp, tl, kid, mother, other = _par()
    check("dimension_roundtrip_alone", not ap_parent.is3d(other), str(ap_parent.is3d(other)))


def s_inherit1():
    # Inherit Dimension: off by default; on, Kid follows Mother's 2D / 3D.
    ap_parent, comp, tl, kid, mother, other = _par()
    _select(kid)
    call("setValue", row("Reset Parent", "value")["id"], 0, False)      # Kid follows Mother again
    call("refreshNow")
    inh = row("Inherit Dimension", "value")
    labels = [r["label"] for r in rows() if r["kind"] == "value" and r["label"] in ("Inherit Dimension", "Dimension", "Reset Parent", "New Parent")]
    check("inherit_row_default_off", inh is not None and inh["state"].get("vals") == [False]
          and labels == ["Inherit Dimension", "Dimension", "Reset Parent", "New Parent"]
          and ap_parent.parent_layer(kid) is not None and ap_parent.parent_layer(kid).getDisplayName() == "Mother",
          "%s %s parent %s" % (inh and inh["state"], labels, ap_parent.parent_layer(kid)))
    if inh is None:
        return
    call("setValue", inh["id"], 0, True)
    call("refreshNow")
    check("inherit_row_on", row("Inherit Dimension", "value")["state"].get("vals") == [True] and ap_parent.inherits(comp, kid),
          str(row("Inherit Dimension", "value")["state"]))
    ap_parent.use_comp(comp)
    S["kid_w0"] = ap_parent.world(kid)      # where Kid is on screen: it must stay there through every switch
    S["inh_saved"] = backend().save_project().get("inheritDimension", {})
    # Mother to 3D through the panel's own switch (Mother has no 3D child: switched at once)
    _select(mother)
    call("setValue", row("Dimension", "value")["id"], 0, True)
    call("refreshNow")
    _select(kid)


def _same_place(w0, w1):
    return w0 is not None and w1 is not None and all(abs(x - y) < 0.5 for x, y in zip(w0, w1))


def _pname(layer):
    import ap_parent
    p = ap_parent.parent_layer(layer)
    return p.getDisplayName() if p is not None else None


def s_inherit2():
    ap_parent, comp, tl, kid, mother, other = _par()
    check("inherit_saved", kid.getUniqueName() in S.get("inh_saved", {}).get(comp.getUniqueName(), []), str(S.get("inh_saved")))
    check("inherit_follows_3d", ap_parent.is3d(mother) and ap_parent.is3d(kid), "Mother 3D %s, Kid 3D %s" % (ap_parent.is3d(mother), ap_parent.is3d(kid)))
    # the link went along onto the 3D transform, as a 3D parent modifier, and Kid did not move
    mods = [(m.getDisplayName(), d is not None) for m, d in ap_parent._pmods(kid.param("transform3D"))]
    check("link_follows_to_3d", _pname(kid) == "Mother" and ap_parent.active_name(kid) == "transform3D"
          and ("Parent Transform 3D", True) in mods and not [1 for m, d in ap_parent._pmods(kid.param("transform")) if d is not None],
          "parent %s on %s, mods %s, on transform %s; Kid %s, Mother %s" % (
              _pname(kid), ap_parent.active_name(kid), mods,
              [(m.getDisplayName(), d.getParentEffect().getDisplayName() if d is not None else None) for m, d in ap_parent._pmods(kid.param("transform"))],
              ap_parent.xf(kid), ap_parent.xf(mother)))
    check("inherit_keeps_place_3d", _same_place(S.get("kid_w0"), ap_parent.world(kid)), "%s -> %s" % (S.get("kid_w0"), ap_parent.world(kid)))
    # Mother back to 2D through the Dimension row, Mother shown here, while Kid is 3D below it:
    # switched at once (this crashed Autograph while Kid's link sat on its 2D transform)
    _select(mother)
    step("inherit2: Mother to 2D through the Dimension row")
    S["messages"] = []
    call("setValue", row("Dimension", "value")["id"], 0, False)
    S["inh_staged"] = (ap_parent.is3d(mother), ap_parent.is3d(kid))
    step("inherit2: switched")
    tl.setSelectedRows([tl.getRow(kid)])


def s_inherit2b():
    ap_parent, comp, tl, kid, mother, other = _par()
    step("inherit2b: (busy %s)" % ap_parent.busy())
    _select(kid)


def s_inherit3():
    ap_parent, comp, tl, kid, mother, other = _par()
    check("parent_switch_with_3d_child", S.get("inh_staged") == (False, True) and not S.get("messages"),
          "right after the click (Mother 3D, Kid 3D): %s; messages %s" % (S.get("inh_staged"), S.get("messages")))
    check("inherit_follows_back_to_2d", not ap_parent.is3d(mother) and not ap_parent.is3d(kid) and _pname(kid) == "Mother"
          and ap_parent.active_name(kid) == "transform",
          "Mother 3D %s, Kid 3D %s, parent %s" % (ap_parent.is3d(mother), ap_parent.is3d(kid), _pname(kid)))
    check("inherit_keeps_place_2d", _same_place(S.get("kid_w0"), ap_parent.world(kid)), "%s -> %s" % (S.get("kid_w0"), ap_parent.world(kid)))
    # Inherit off: Kid no longer follows
    call("setValue", row("Inherit Dimension", "value")["id"], 0, False)
    call("refreshNow")
    _select(mother)
    call("setValue", row("Dimension", "value")["id"], 0, True)
    call("refreshNow")
    _select(kid)


def s_inherit4():
    ap_parent, comp, tl, kid, mother, other = _par()
    check("inherit_off_stays", ap_parent.is3d(mother) and not ap_parent.is3d(kid), "Mother 3D %s, Kid 3D %s" % (ap_parent.is3d(mother), ap_parent.is3d(kid)))
    # a 2D layer below a 3D one: Autograph made the link a "3D -> 2D" one; Kid is where it was
    mods = [(m.getDisplayName(), d is not None) for m, d in ap_parent._pmods(kid.param("transform"))]
    check("mixed_2d_below_3d", _pname(kid) == "Mother" and ("Parent Transform (3D -> 2D)", True) in mods
          and _same_place(S.get("kid_w0"), ap_parent.world(kid)), "parent %s mods %s place %s -> %s" % (_pname(kid), mods, S.get("kid_w0"), ap_parent.world(kid)))
    # Kid 3D by hand, then Mother to 2D on the next step: a 3D layer below a 2D one
    call("setValue", row("Dimension", "value")["id"], 0, True)
    call("refreshNow")


def s_inherit5():
    ap_parent, comp, tl, kid, mother, other = _par()
    _select(mother)
    S["messages"] = []
    call("setValue", row("Dimension", "value")["id"], 0, False)
    call("refreshNow")
    _select(kid)


def s_inherit6():
    ap_parent, comp, tl, kid, mother, other = _par()
    mods = [(m.getDisplayName(), d is not None) for m, d in ap_parent._pmods(kid.param("transform3D"))]
    check("mixed_3d_below_2d", not ap_parent.is3d(mother) and ap_parent.is3d(kid) and _pname(kid) == "Mother"
          and ("Parent Transform (2D -> 3D)", True) in mods and not S.get("messages")
          and _same_place(S.get("kid_w0"), ap_parent.world(kid)),
          "Mother 3D %s, Kid 3D %s, parent %s, mods %s, messages %s, place %s -> %s"
          % (ap_parent.is3d(mother), ap_parent.is3d(kid), _pname(kid), mods, S.get("messages"), S.get("kid_w0"), ap_parent.world(kid)))
    # a 3D layer gets another parent (this was refused before: it crashed Autograph)
    S["messages"] = []
    call("setNewParent", row("New Parent", "value")["id"], other.getUniqueName())
    call("refreshNow")
    check("reparent_3d_layer", _pname(kid) == "Other" and ap_parent.is3d(kid) and not S.get("messages")
          and _same_place(S.get("kid_w0"), ap_parent.world(kid)),
          "parent %s, Kid 3D %s, messages %s, place %s -> %s" % (_pname(kid), ap_parent.is3d(kid), S.get("messages"), S.get("kid_w0"), ap_parent.world(kid)))
    check("no_red_number_state", not ap_parent.unlinked(comp, kid) and not ap_parent._STALE and not any(ap_parent.UNLINKED.values()),
          "%s %s" % (ap_parent._STALE, ap_parent.UNLINKED))
    # back to 2D for the steps that follow
    call("setValue", row("Dimension", "value")["id"], 0, False)
    call("refreshNow")


def s_parenting_done():
    ap_parent, comp, tl, kid, mother, other = _par()
    check("inherit_cleanup_2d", not ap_parent.is3d(mother) and not ap_parent.is3d(kid), "Mother 3D %s, Kid 3D %s" % (ap_parent.is3d(mother), ap_parent.is3d(kid)))
    check("back_in_2d_same_place", _pname(kid) == "Other" and _same_place(S.get("kid_w0"), ap_parent.world(kid)),
          "parent %s, place %s -> %s" % (_pname(kid), S.get("kid_w0"), ap_parent.world(kid)))
    ap_parent.UNLINKED.pop(comp.getUniqueName(), None)
    for x in S["par"].values():
        ap_parent.set_parent(x, None, False)
    ap_parent.places(comp).clear()
    ap_parent.resets(comp).clear()
    ap_parent.INHERIT.pop(comp.getUniqueName(), None)
    for x in S["par"].values():
        comp.removeLayer(x, True)      # later steps count the scene's layers
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")


def s_presets():
    import ap_presets
    b = backend()
    ap_presets.shared().use_file(os.path.join(OUT, "presets_test.json"))     # not the user's file (s_scene did it already)
    b._presets = ap_presets.shared()
    # a fresh layer: Constant with a Blur, a Math on Rotation
    tl = S["tl"]
    a = Autograph.Layer2D()
    S["comp"].addLayer(a, True)
    a.setDisplayName("Fresh")
    made = [Autograph.Effect(c) for c in ("Autograph.ConstantGenerator", "Autograph.BlurModifier", "Autograph.MathOpModifier",
                                          "Autograph.CircleGenerator", "Autograph.Noise1DModifier")]
    tr = a.param("transform")
    rot = tr.rotation
    K.extend([a, tr, rot] + made)
    S["fresh"] = a
    a.param("source").setGeneratorEffect(made[0], 0, True)
    a.param("source").getModifiersList(0).addModifier(made[1], True)
    rot.getModifiersList(0).addModifier(made[2], True)
    tr.position.setValues([40.0, -15.0], INV, True)
    tl.setSelectedRows([tl.getRow(a)])
    call("refreshNow")
    call("refreshNow")
    call("clickTab", "position", False)
    check("can_preset", b.property("canPreset") is True and b.property("targetName") == "Fresh", "%s %s" % (b.property("canPreset"), b.property("targetName")))

    def look():
        src = a.param("source")
        g = src.getGeneratorEffect(0)
        return {"gen": g.getDisplayName() if g is not None else None,
                "mods": [m.getDisplayName() for m in src.getModifiersList(0).getModifiers()],
                "pos": [round(x, 2) for x in tr.position.getValues(INV)],
                "rotmods": [m.getDisplayName() for m in rot.getModifiersList(0).getModifiers()],
                "blend": a.param("blendMode").getValues(INV)[0]}
    saved = look()
    name = call("savePreset", "Look A")
    listed = [dict(x) for x in call("presets")]
    check("preset_saved", name == "Look A" and [x["name"] for x in listed] == ["Look A"], "%s %s" % (name, listed))
    # change the layer: other source, no blur, other position and blend mode, one more modifier
    # on Rotation (so applying has to remove and rebuild that list)
    a.param("source").setGeneratorEffect(made[3], 0, True)
    a.param("source").getModifiersList(0).removeModifier(0, True)
    tr.position.setValues([0.0, 0.0], INV, True)
    a.param("blendMode").setValue("Multiply", INV, 0, True)
    rot.getModifiersList(0).addModifier(made[4], True)
    call("refreshNow")
    changed = look()
    step("preset: changed %s" % changed)
    msgs = S.setdefault("preset_msgs", [])
    call("applyPreset", listed[0]["id"])
    step("preset: applied")
    call("refreshNow")
    check("preset_applied", look() == saved and changed != saved, "saved %s changed %s now %s msgs %s" % (saved, changed, look(), msgs))
    # a modifier's own presets: open the Blur, save, change, apply
    src = [r for r in tree() if r["kind"] == "tslot" and r["label"] == "Source" and r["depth"] == 1][-1]
    tag = src["state"]["tags"][0]
    call("focusTag", src["id"], tag["dim"], tag["index"])
    check("preset_scope_effect", crumbs() == ["Fresh", "Blur"] and [dict(x) for x in call("presets")] == [], "%s %s" % (crumbs(), call("presets")))
    num = [r for r in rows() if r["kind"] == "value" and r["editor"] == "num" and not r["hidden"]][0]
    v0 = list(num["state"]["vals"])
    call("setValue", num["id"], 0, float(v0[0]) + 7.0)
    auto = call("savePreset", "")
    call("setValue", num["id"], 0, float(v0[0]))
    call("refreshNow")
    fx = [dict(x) for x in call("presets")]
    check("preset_auto_name", auto == "Blur 1" and [x["name"] for x in fx] == ["Blur 1"] and fx[0]["icon"] != "", "%s %s" % (auto, fx))
    call("applyPreset", fx[0]["id"])
    call("refreshNow")
    num2 = [r for r in rows() if r["kind"] == "value" and r["label"] == num["label"]][0]
    check("effect_preset_applied", crumbs() == ["Fresh", "Blur"] and abs(num2["state"]["vals"][0] - (float(v0[0]) + 7.0)) < 1e-6,
          "%s %s: %s -> %s" % (crumbs(), num["label"], v0, num2["state"]["vals"]))
    call("savePreset", "Soft")
    root = find(object_name="attributesPanelRoot")
    QMetaObject.invokeMethod(root, "openPresetPopup")
    pop = [c for c in root.findChildren(QObject) if c.objectName() == "presetPopup"]
    report["preset_popup_open_at_once"] = bool(pop and pop[0].property("opened"))
    report["attributes_visible_at_open"] = bool(root.isVisible())


def s_cap_presets():
    root = find(object_name="attributesPanelRoot")
    pop = [c for c in root.findChildren(QObject) if c.objectName() == "presetPopup"]
    # A popup is "opened" only once it has been shown on screen, which may take longer than the
    # step's delay (the check failed in about half the runs without this). Wait for it.
    import time
    for _ in range(100):
        if not pop or pop[0].property("opened"):
            break
        QCoreApplication.processEvents()
        time.sleep(0.02)
    report["preset_popup_open_before_capture"] = bool(pop and pop[0].property("opened"))
    report["attributes_visible_before_capture"] = bool(root.isVisible())
    _cap_window("22_presets_popup.png")
    b = backend()
    root = find(object_name="attributesPanelRoot")
    pop = [c for c in root.findChildren(QObject) if c.objectName() == "presetPopup"]
    check("preset_popup", len(pop) == 1 and pop[0].property("opened") is True and len(pop[0].property("items")) == 2,
          str([(c.property("opened"), c.property("items")) for c in pop]))
    _close_popups()
    fx = [dict(x) for x in call("presets")]
    call("removePreset", fx[0]["id"])
    check("preset_removed", len(call("presets")) == 1, str(call("presets")))
    call("focusUp")
    check("preset_scope_layer", [dict(x)["name"] for x in call("presets")] == ["Look A"], str(call("presets")))
    # the file survives a reload
    import ap_presets
    again = ap_presets.Presets(os.path.join(OUT, "presets_test.json"))
    check("preset_file", len(again.for_key("item:Layer2D")) == 1 and len(again._items) == 2, str([(x["key"], x["name"]) for x in again._items]))
    check("preset_no_misses", S.get("preset_msgs") == [], str(S.get("preset_msgs")))


def s_color():
    # The colour picker on the Constant's colour: one drag is one change of all channels.
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["fresh"])])
    call("refreshNow")
    call("clickTab", "source", False)
    call("refreshNow")
    col = [r for r in rows() if r["kind"] == "value" and r.get("isColor")]
    check("color_row", len(col) >= 1, str([(r["label"], r["editor"]) for r in rows() if r["kind"] == "value"][:12]))
    if not col:
        return
    S["color_row"] = col[0]
    root = find(object_name="attributesPanelRoot")
    from PySide6.QtCore import Q_ARG
    QMetaObject.invokeMethod(root, "openColorPicker", Q_ARG("QVariant", root), Q_ARG("QVariant", col[0]),
                             Q_ARG("QVariant", list(col[0]["state"]["vals"])))
    pick = [c for c in root.findChildren(QObject) if c.objectName() == "colorPicker"][0]
    S["picker"] = pick
    pick.setProperty("h", 0.0)
    pick.setProperty("s", 1.0)
    pick.setProperty("v", 0.5)
    pick.setProperty("a", 0.25)
    QMetaObject.invokeMethod(pick, "push")
    call("refreshNow")
    now = [r for r in rows() if r["id"] == col[0]["id"]][0]["state"]["vals"]
    check("color_picked", [round(x, 3) for x in now] == [0.5, 0.0, 0.0, 0.25] , "%s -> %s" % (col[0]["state"]["vals"], now))
    ok = QMetaObject.invokeMethod(pick, "applyHex", Q_ARG("QVariant", "#00ff80"))
    call("refreshNow")
    now = [r for r in rows() if r["id"] == col[0]["id"]][0]["state"]["vals"]
    check("color_hex", [round(x, 2) for x in now[:3]] == [0.0, 1.0, 0.5], "%s %s" % (ok, now))


def s_cap_color():
    _cap_window("23_color_picker.png")
    _close_popups()
    QMetaObject.invokeMethod(S["picker"], "close")
    # a layer with a Gradient: its gradient is drawn by Autograph's own editor
    tl = S["tl"]
    g = Autograph.Layer2D()
    S["comp"].addLayer(g, True)
    g.setDisplayName("Grad")
    gen = Autograph.Effect("Autograph.GradientGenerator")
    g.param("source").setGeneratorEffect(gen, 0, True)
    K.extend([g, gen])
    S["grad"] = g
    tl.setSelectedRows([tl.getRow(g)])
    call("refreshNow")
    call("clickTab", "source", False)


def s_native():
    b = backend()
    call("refreshNow")
    call("clickTab", "source", False)
    call("refreshNow")
    report["native_host"] = b.property("nativeHost") is not None
    report["native_docks"] = len(b.property("nativeDocks") or [])
    info = [r for r in rows() if r["kind"] == "info"]
    report["info_rows"] = [(r["label"], r.get("nativePath"), r["hidden"]) for r in info]
    grad = [r for r in info if r.get("nativePath") and r["nativePath"][-1] == "gradient"]
    check("native_row", b.property("nativeHost") is not None and len(grad) == 1
          and grad[0]["nativePath"][0] == "source" and grad[0]["nativePath"][1].startswith("@"), str(report["info_rows"]))
    # open the generator's rows so that the gradient row is on screen
    for r in rows():
        if r["kind"] == "effect" and r["label"] == "Gradient" and r.get("collapsed"):
            call("toggleCollapsed", r["id"])
    call("refreshNow")
    backend().setProperty("overviewRatio", 0.12)


def s_cap_native():
    root = find(object_name="attributesPanelRoot")
    everything = all_items()
    trees = [c for c in everything if c.objectName() == "nativeParamTree"]
    loaders = [c for c in everything if c.objectName() == "nativeLoader" and c.property("active")]
    state = []
    for ld in loaders:
        it = ld.property("item")
        if it is not None:
            state.append((it.property("ok"), it.property("problem"), it.property("implicitHeight")))
    report["native_state"] = state
    check("native_tree", any(s[0] for s in state) and any(t.property("rows") > 0 for t in trees),
          "loaders %s trees %s" % (state, [(t.property("rows"), t.property("contentHeight")) for t in trees]))
    capture("24_native_gradient.png")
    backend().setProperty("overviewRatio", 0.3)


def mouse(win, kind, pos, button, buttons):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, Qt.NoModifier)
    QCoreApplication.sendEvent(win, ev)


def tag_item(rid, index):
    return find(object_name="tag_%d_%d" % (rid, index))


def tag_rows():
    """The tree's rows that carry tags: {label: row}."""
    return {r["label"]: r for r in tree() if r["kind"] in ("tslot", "tparam") and (r["state"] or {}).get("tags")}


def tag_flags():
    return {label: [bool(t.get("selected")) for t in r["state"]["tags"]] for label, r in tag_rows().items()}


def s_tags():
    # A layer with two Blurs on its source and a Math on its opacity: tags are selected by a
    # click, Ctrl + click and a rectangle; the same modifiers are edited together; Delete
    # removes the selected ones.
    tl = S["tl"]
    a = Autograph.Layer2D()
    S["comp"].addLayer(a, True)
    a.setDisplayName("Tags")
    made = [Autograph.Effect(c) for c in ("Autograph.ConstantGenerator", "Autograph.BlurModifier", "Autograph.BlurModifier",
                                          "Autograph.MathOpModifier")]
    src, op = a.param("source"), a.param("opacity")
    K.extend([a, src, op] + made)
    S["tags_layer"], S["tags_made"] = a, made
    src.setGeneratorEffect(made[0], 0, True)
    src.getModifiersList(0).addModifier(made[1], True)
    src.getModifiersList(0).addModifier(made[2], True)
    op.getModifiersList(0).addModifier(made[3], True)
    tl.setSelectedRows([tl.getRow(a)])
    call("refreshNow")
    call("refreshNow")
    backend().setProperty("overviewRatio", 0.45)
    b = backend()
    tr = tag_rows()
    check("tags_listed", len(tr.get("Source", {"state": {"tags": []}})["state"]["tags"]) == 2 and "Opacity" in tr
          and tag_flags() == {"Source": [False, False], "Opacity": [False]}, str(tag_flags()))
    if "Source" not in tr or "Opacity" not in tr:
        return
    t0, t1 = tr["Source"]["state"]["tags"]
    call("selectTag", tr["Source"]["id"], t0["dim"], t0["index"], False)
    check("tag_click_selects", crumbs() == ["Tags", "Blur"] and tag_flags() == {"Source": [True, False], "Opacity": [False]}
          and b.property("tagSelCount") == 1 and b.property("focusCount") == 1, "%s %s" % (crumbs(), tag_flags()))
    # Ctrl + click on the second Blur: both selected, and both edited by one field
    tr = tag_rows()
    call("selectTag", tr["Source"]["id"], t1["dim"], t1["index"], True)
    check("tag_ctrl_adds", crumbs() == ["Tags", "Blur"] and tag_flags() == {"Source": [True, True], "Opacity": [False]}
          and b.property("tagSelCount") == 2 and b.property("focusCount") == 2,
          "%s %s sel %s edited %s" % (crumbs(), tag_flags(), b.property("tagSelCount"), b.property("focusCount")))
    num = [r for r in rows() if r["kind"] == "value" and r["editor"] == "num" and not r["hidden"]]
    if num:
        def values(eff):
            out = {}
            for p in eff.getParams():
                try:
                    out[p.getUniqueName()] = [round(float(x), 4) for x in p.getValues(INV)]
                except Exception:
                    pass
            return out
        before = [values(made[1]), values(made[2])]
        v0 = float(num[0]["state"]["vals"][0])
        call("setValue", num[0]["id"], 0, v0 + 3.0)
        call("refreshNow")
        after = [values(made[1]), values(made[2])]
        changed = [sorted(k for k in after[i] if after[i][k] != before[i].get(k)) for i in (0, 1)]
        check("same_modifiers_edited_together", changed[0] == changed[1] and len(changed[0]) >= 1, "%s: %s" % (num[0]["label"], changed))
        call("setValue", num[0]["id"], 0, v0)
    # a third, different modifier: all three selected, the Properties show the last one alone
    tr = tag_rows()
    t2 = tr["Opacity"]["state"]["tags"][0]
    call("selectTag", tr["Opacity"]["id"], t2["dim"], t2["index"], True)
    check("tag_other_kind", len(crumbs()) == 2 and crumbs()[1] != "Blur" and tag_flags() == {"Source": [True, True], "Opacity": [True]}
          and b.property("tagSelCount") == 3 and b.property("focusCount") == 1,
          "%s %s sel %s edited %s" % (crumbs(), tag_flags(), b.property("tagSelCount"), b.property("focusCount")))
    # Ctrl + click takes one out again; the one shown is the last that is left
    tr = tag_rows()
    call("selectTag", tr["Opacity"]["id"], t2["dim"], t2["index"], True)
    check("tag_ctrl_removes", crumbs() == ["Tags", "Blur"] and tag_flags() == {"Source": [True, True], "Opacity": [False]}, "%s %s" % (crumbs(), tag_flags()))
    # a click on an empty spot: nothing selected, back to the layer
    call("clearTagSelection")
    check("tag_clear", crumbs() == ["Tags"] and tag_flags() == {"Source": [False, False], "Opacity": [False]} and b.property("tagSelCount") == 0,
          "%s %s" % (crumbs(), tag_flags()))


def s_tags_mouse():
    # real mouse (synthetic events): a click on a tag, then a rectangle over both Source tags
    from PySide6.QtCore import QEvent, QPointF
    b = backend()
    tr = tag_rows()
    if "Source" not in tr:
        check("tag_mouse_click", False, "no Source tags")
        return
    rid = tr["Source"]["id"]
    one = tag_item(rid, 1)
    check("tag_items", one is not None and tag_item(rid, 0) is not None, "tag items of row %s" % rid)
    if one is None:
        return
    win = one.window()
    c = one.mapToScene(QPointF(one.width() / 2, one.height() / 2))
    mouse(win, QEvent.MouseButtonPress, c, Qt.LeftButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, c, Qt.LeftButton, Qt.NoButton)
    check("tag_mouse_click", crumbs() == ["Tags", "Blur"] and tag_flags().get("Source") == [False, True], "%s %s" % (crumbs(), tag_flags()))
    # the rows are new after the click (the tree is rebuilt): look the tags up again, once
    # the new rows are laid out
    import time
    for _ in range(30):
        QCoreApplication.processEvents()
        time.sleep(0.01)
    tr = tag_rows()
    rid = tr["Source"]["id"]
    first, second = tag_item(rid, 0), tag_item(rid, 1)
    if first is None or second is None:
        check("tag_rectangle", False, "tag items gone after the click")
        return
    p0 = second.mapToScene(QPointF(second.width() + 30, second.height() + 2))      # empty spot right of the tags
    p1 = first.mapToScene(QPointF(-3, -2))
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.3, 0.6, 1.0, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    S["tags_during"] = (tag_flags(), find(object_name="tagMarquee").property("visible"))
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)
    check("tag_rectangle", S["tags_during"] == ({"Source": [True, True], "Opacity": [False]}, True)
          and tag_flags() == {"Source": [True, True], "Opacity": [False]} and b.property("tagSelCount") == 2
          and crumbs() == ["Tags", "Blur"] and find(object_name="tagMarquee").property("visible") is False,
          "during %s after %s %s" % (S["tags_during"], tag_flags(), crumbs()))


def s_cap_tags():
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    capture("25_tags_selected.png")
    a, b = S["tags_layer"], backend()
    mods = lambda p: [m.getDisplayName() for m in p.getModifiersList(0).getModifiers()]     # noqa: E731
    src, op = a.param("source"), a.param("opacity")
    before = (mods(src), mods(op))
    # Delete, as a real key when the tree has the keyboard, else through the slot
    tree_list = find(object_name="treeList")
    win = tree_list.window()
    focus = win.activeFocusItem()
    report["tags_key_focus"] = "%s active=%s" % (focus.objectName() if focus is not None else None, win.isActive())
    try:
        from PySide6.QtTest import QTest
        QTest.keyClick(win, Qt.Key_Delete)
        report["tags_key_path"] = "QTest"
    except Exception as e:
        report["tags_key_path"] = "sendEvent (%s)" % e
        for t in (QEvent.KeyPress, QEvent.KeyRelease):
            QCoreApplication.sendEvent(win, QKeyEvent(t, Qt.Key_Delete, Qt.NoModifier))
    call("refreshNow")
    report["tags_delete_real_key"] = mods(src) == []
    if mods(src) != []:
        call("removeSelectedTags")
        call("refreshNow")
    still = [x.getDisplayName() for x in S["comp"].getLayers()]
    check("tags_deleted", before == (["Blur", "Blur"], mods(op)) and mods(src) == [] and len(mods(op)) == 1 and crumbs() == ["Tags"]
          and "Tags" in still and b.property("tagSelCount") == 0,
          "real key: %s (%s) before %s now %s %s crumbs %s layers %s" % (report["tags_delete_real_key"], report["tags_key_focus"], before, mods(src), mods(op), crumbs(), still))


def s_channels():
    # Red / Green / Blue / Alpha of a Blur are one "Channels" row of four buttons; the single
    # checkboxes hang below it, folded away.
    from PySide6.QtCore import QEvent, QPointF
    tl = S["tl"]
    a = S["tags_layer"]
    blur = Autograph.Effect("Autograph.BlurModifier")
    K.append(blur)
    a.param("source").getModifiersList(0).addModifier(blur, True)
    tl.setSelectedRows([tl.getRow(a)])
    call("refreshNow")
    call("refreshNow")
    tr = tag_rows()
    t0 = tr["Source"]["state"]["tags"][0]
    call("selectTag", tr["Source"]["id"], t0["dim"], t0["index"], False)
    call("refreshNow")
    params = {x.getDisplayName(): x for x in blur.getParams()}
    S["chan_params"] = params
    val = lambda n: bool(params[n].getValues(INV)[0])     # noqa: E731
    all_rows = rows()
    ch = [r for r in all_rows if r["editor"] == "channels"]
    check("channels_row", len(ch) == 1 and [c["label"] for c in ch[0]["chans"]] == ["Red", "Green", "Blue", "Alpha"]
          and ch[0]["hasKids"] and ch[0]["collapsed"] and not ch[0]["hidden"],
          str([(r["label"], r["editor"], r.get("chans")) for r in all_rows if r["kind"] == "value"][:8]))
    if len(ch) != 1:
        return
    ch = ch[0]
    S["chan_row"] = ch["id"]
    kids = [r for r in all_rows if r["parent"] == ch["id"]]
    check("channel_rows_folded", [r["label"] for r in kids] == ["Red", "Green", "Blue", "Alpha"] and all(r["hidden"] and r["editor"] == "bool" for r in kids)
          and [c["id"] for c in ch["chans"]] == [r["id"] for r in kids], str([(r["label"], r["hidden"], r["editor"]) for r in kids]))
    before = [val(n) for n in ("Red", "Green", "Blue", "Alpha")]
    call("setChannel", ch["id"], 3, False)
    now = [r for r in rows() if r["id"] == ch["id"]][0]["state"]["chans"]
    check("channel_button_sets", before == [True, True, True, True] and val("Alpha") is False and [c["on"] for c in now] == [True, True, True, False],
          "%s -> alpha %s, row %s" % (before, val("Alpha"), [c["on"] for c in now]))
    # a real click on the Red button
    item = find(object_name="channel_%d_0" % ch["id"])
    if item is not None:
        win = item.window()
        c = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        mouse(win, QEvent.MouseButtonPress, c, Qt.LeftButton, Qt.LeftButton)
        mouse(win, QEvent.MouseButtonRelease, c, Qt.LeftButton, Qt.NoButton)
    now = [r for r in rows() if r["id"] == ch["id"]][0]["state"]["chans"]
    check("channel_button_click", item is not None and val("Red") is False and [c["on"] for c in now] == [False, True, True, False],
          "item %s red %s row %s" % (item is not None, val("Red"), [c["on"] for c in now]))
    # a keyframe on Green shows on its button
    params["Green"].setValue(True, 0.0, 0, True)
    call("refreshNow")
    now = [r for r in rows() if r["id"] == ch["id"]][0]["state"]
    check("channel_shows_keys", [c["key"] > 0 for c in now["chans"]] == [False, True, False, False] and now["key"] > 0, str(now["chans"]))
    # the filter finds a channel by its own name
    backend().setProperty("filterText", "alpha")
    shown = [(r["label"], r["editor"]) for r in rows() if r["kind"] == "value" and not r["hidden"]]
    backend().setProperty("filterText", "")
    check("channel_filter", shown == [("Channels", "channels"), ("Alpha", "bool")], str(shown))
    S["chan_shot"] = True


def s_cap_channels():
    capture("26_channels.png")
    rid = S.get("chan_row")
    if rid is None:
        return
    # unfold: the four checkboxes with their own buttons
    btns = [it for it in all_items() if it.objectName() == "channelsFold" and it.property("visible") is True]   # every value row has one, hidden
    check("channels_fold_button", len(btns) == 1, "%d visible" % len(btns))
    if btns:
        QMetaObject.invokeMethod(btns[0], "click")
        call("refreshNow")
        S["fold_clicked"] = [r for r in rows() if r["id"] == rid][0]["collapsed"] is False
    if not S.get("fold_clicked"):
        call("toggleCollapsed", rid)
    call("refreshNow")
    kids = [r for r in rows() if r["parent"] == rid]
    check("channels_unfold", S.get("fold_clicked") is True and [r["hidden"] for r in kids] == [False] * 4 and [bool(r["state"]["vals"][0]) for r in kids] == [False, True, True, False]
          and kids[1]["state"]["key"] > 0, str([(r["label"], r["hidden"], r["state"].get("vals"), r["state"].get("key")) for r in kids]))


def s_cap_channels2():
    capture("27_channels_unfolded.png")
    rid = S.get("chan_row")
    if rid is not None:
        call("toggleCollapsed", rid)
    call("clearTagSelection")
    backend().setProperty("overviewRatio", 0.3)


def s_strip():
    """The layer strip of the Selection Overview carries the Outliner's switches: the blend
    icon, the mode + opacity box (components/OpacityBox.qml), 2D / 3D, eye, solo, lock."""
    from PySide6.QtCore import Q_ARG
    tl, c = S["tl"], S["c"]
    tl.setSelectedRows([tl.getRow(c)])
    call("refreshNow")
    call("refreshNow")
    S["strip_wait"] = True


def s_strip2():
    from PySide6.QtCore import Q_ARG
    c = S["c"]
    op = c.param("opacity")
    K.append(op)
    capture("24_layer_strip.png")
    box, btn = find(object_name="apOpacity_0"), find(object_name="apBlend_0")
    ok = box is not None and btn is not None
    info = {}
    if ok:
        info = {"class": box.metaObject().className().split("_")[0], "label": box.property("label"), "value": round(float(box.property("value")), 3),
                "size": [round(box.width()), round(box.height())], "visible": box.isVisible(), "icon": str(btn.property("iconPath"))[-12:]}
        before = list(op.getValues(0.0))
        QMetaObject.invokeMethod(box, "dragBegin")
        QMetaObject.invokeMethod(box, "moved", Q_ARG("double", 0.42))
        QMetaObject.invokeMethod(box, "dragEnd")
        info["dragged"] = [before, list(op.getValues(0.0))]
        call("refreshNow")
        info["value_after"] = round(float(box.property("value")), 3)
        QMetaObject.invokeMethod(box, "moved", Q_ARG("double", 1.7))      # clamped
        info["clamped"] = list(op.getValues(0.0))
        op.setValue(before[0], Autograph.KeyFrame.InvalidTime, 0, False)
    u = float(box.property("u") or 1.0) if ok else 1.0
    check("strip_outliner_switches", ok and info["class"] == "OpacityBox" and info["label"] == "Normal" and info["visible"]
          and abs(info["size"][0] - 100 * u) <= 1 and abs(info["size"][1] - 18 * u) <= 1 and info["icon"] == "ol_blend.svg"
          and info["dragged"][1] == [0.42] and info["value_after"] == 0.42 and info["clamped"] == [1.0], str(info))
    report["strip"] = info


def _sel_names():
    return [x.model[0].getDisplayName() if x.model[0] is not None else "param:" + x.model[1].getDisplayName() for x in S["tl"].getSelectedRows()]


def _shared(p):
    out = p.getSharedParams(0)
    K.extend(out)
    return len(out)


def s_share():
    """Paste as Shared, Unshare, Expose as Composition Parameter: Autograph's own commands,
    run through the Timeline's row menu while the Timeline's selection stays what it was."""
    tl, comp = S["tl"], S["comp"]
    x, y = Autograph.Layer2D(), Autograph.Layer2D()
    for layer, name in ((x, "ShareFrom"), (y, "ShareTo")):
        comp.addLayer(layer, True)
        layer.setDisplayName(name)
    ox, oy = x.param("opacity"), y.param("opacity")
    K.extend([x, y, ox, oy])
    S.update(sx=x, sy=y, ox=ox, oy=oy)
    ox.setValue(0.4, Autograph.KeyFrame.InvalidTime, 0, False)
    tl.setSelectedRows([tl.getRow(x)])
    call("refreshNow")
    call("refreshNow")
    call("clickTab", "blend", False)
    call("menuAction", row("Opacity", "value")["id"], "copy")
    tl.setSelectedRows([tl.getRow(y)])
    call("refreshNow")
    call("refreshNow")
    op = row("Opacity", "value")
    entries = [dict(e) for e in call("valueMenu", op["id"])]
    order = [e["arg"] for e in entries if not e["sep"]]
    labels = {e["arg"]: e["label"] for e in entries}
    m = menu(op["id"])
    check("menu_share_entries", order[:3] == ["copy", "paste", "pasteshared"] and "unshare" in order and order.index("expose") == order.index("reveal") + 1
          and m["pasteshared"] is True and m["unshare"] is False and m["expose"] is True
          and (labels["pasteshared"], labels["unshare"], labels["expose"]) == ("Paste as Shared", "Unshare", "Expose as Composition Parameter"),
          "%s %s" % (order, m))
    msgs = S.setdefault("share_msgs", [])
    backend().message.connect(msgs.append)
    call("menuAction", op["id"], "pasteshared")
    check("menu_paste_shared", list(oy.getValues(0.0)) == [0.4] and _shared(oy) == 1 and _shared(ox) == 1 and _sel_names() == ["ShareTo"] and not msgs,
          "value %s, shared %d / %d, selection %s, messages %s" % (list(oy.getValues(0.0)), _shared(oy), _shared(ox), _sel_names(), msgs))
    ox.setValue(0.6, Autograph.KeyFrame.InvalidTime, 0, False)


def s_share2():
    oy = S["oy"]
    call("refreshNow")
    op = row("Opacity", "value")
    m = menu(op["id"])
    check("menu_shared_follows", list(oy.getValues(0.0)) == [0.6] and m["unshare"] is True and crumbs() == ["ShareTo"],
          "value %s, menu %s, crumbs %s" % (list(oy.getValues(0.0)), m, crumbs()))
    # a shared value is marked on its source button as in the Inspector: a border (in the
    # colour for shared values) and the icon undimmed, with no generator on it
    btn = find(object_name="genBtn_%d" % op["id"])
    check("shared_marked", op["state"].get("shared") is True and not op["state"].get("gen") and btn is not None
          and btn.property("lit") is True and btn.property("ownColors") is True and btn.property("applied") is False,
          "state %s, button %s" % (op["state"], btn))
    S["share_color"] = btn.property("appliedColor").name() if btn is not None else ""
    call("menuAction", op["id"], "unshare")
    S["ox"].setValue(0.2, Autograph.KeyFrame.InvalidTime, 0, False)
    check("menu_unshare", _shared(oy) == 0 and list(oy.getValues(0.0)) == [0.6] and _sel_names() == ["ShareTo"] and not S["share_msgs"],
          "shared %d, value %s, selection %s, messages %s" % (_shared(oy), list(oy.getValues(0.0)), _sel_names(), S["share_msgs"]))


def s_share3():
    comp, oy = S["comp"], S["oy"]
    call("refreshNow")
    before = [f.getUniqueName() for f in comp.getForms()]
    call("menuAction", row("Opacity", "value")["id"], "expose")
    forms = comp.getForms()
    K.extend(forms)
    new = [f for f in forms if f.getUniqueName() not in before]
    kids = new[0].getParamList() if new else []
    K.extend(kids)
    driver = oy.getDriverParam(0)
    K.append(driver)
    check("menu_expose", len(new) == 1 and [k.getDisplayName() for k in kids] == ["Opacity"] and driver[0] is not None
          and _sel_names() == ["ShareTo"] and not S["share_msgs"],
          "new tabs %s, parameters %s, driver %s, selection %s, messages %s" % (
              [f.getDisplayName() for f in new], [k.getDisplayName() for k in kids], driver[0], _sel_names(), S["share_msgs"]))
    S["share_new"] = new


def s_share5():
    """A value linked to another one has the link icon; the value it is linked to gets a
    border of its own colour, found by the scan in the background."""
    tl, ox, oy = S["tl"], S["ox"], S["oy"]
    oy.setDriverParam(ox, 0, 0, False)
    tl.setSelectedRows([tl.getRow(S["sy"])])
    for _ in range(3):
        call("refreshNow")
    call("clickTab", "blend", False)
    call("refreshNow")
    op = row("Opacity", "value")
    btn = find(object_name="genBtn_%d" % op["id"])
    check("link_marked", op["state"].get("glink") is True and btn is not None and str(btn.property("iconUrl")).endswith("Params/Link_From")
          and btn.property("lit") is True, "state %s, icon %s" % (op["state"], btn.property("iconUrl") if btn is not None else None))
    link_color = btn.property("appliedColor").name() if btn is not None else ""
    tl.setSelectedRows([tl.getRow(S["sx"])])
    for _ in range(150):         # the scan reads a few Params per tick
        call("refreshNow")
    op = row("Opacity", "value")
    btn = find(object_name="genBtn_%d" % op["id"])
    dep_color = btn.property("appliedColor").name() if btn is not None else ""
    check("linked_to_marked", op["state"].get("dependent") is True and not op["state"].get("gen") and btn is not None
          and btn.property("lit") is True and btn.property("ownColors") is False
          and len({link_color, dep_color, S.get("share_color", "")}) == 3,
          "state %s, colours link %s / linked-to %s / shared %s" % (op["state"], link_color, dep_color, S.get("share_color")))
    oy.setDriverParam(None, -1, -1, False)
    for _ in range(150):
        call("refreshNow")
    op = row("Opacity", "value")
    check("linked_to_cleared", op["state"].get("dependent") is False, "%s" % op["state"])
    tl.setSelectedRows([])
    call("refreshNow")
    call("refreshNow")


def s_share4():
    """The row shows the link to the composition's parameter; then the scene is put back."""
    comp, oy = S["comp"], S["oy"]
    call("refreshNow")
    call("refreshNow")
    op = row("Opacity", "value")
    check("menu_expose_shown", op is not None and str(op["state"].get("gen", "")).startswith("Link:") and crumbs() == ["ShareTo"],
          "%s, crumbs %s" % (op["state"] if op else None, crumbs()))
    # a composition's own parameters have no row in the Timeline: the three are greyed there
    oy.setDriverParam(None, -1, -1, False)
    for f in S.get("share_new", []):
        comp.removeForm(f, False)
    S["tl"].setSelectedRows([])
    call("refreshNow")
    call("refreshNow")
    b = backend()
    val = next((r for r in rows() if r["kind"] == "value" and r["editor"] in ("num", "bool", "string", "choice") and not r["hidden"]), None)
    m = menu(val["id"]) if val is not None else {}
    check("menu_share_not_on_composition", b.property("targetKind") == "Active composition" and val is not None
          and m.get("pasteshared") is False and m.get("unshare") is False and m.get("expose") is False,
          "%s: %s %s" % (b.property("targetKind"), val["label"] if val else None, m))


def _key(key, mods=Qt.NoModifier):
    """A key press and release, sent to the window: it goes to the item that has the keyboard."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    win = find(object_name="attributesPanelRoot").window()
    for t in (QEvent.KeyPress, QEvent.KeyRelease):
        QCoreApplication.sendEvent(win, QKeyEvent(t, key, mods))
    for _ in range(10):
        QCoreApplication.processEvents()


def _sel_rows(root):
    v = root.property("selRows")
    return [int(x) for x in (v.toVariant() if hasattr(v, "toVariant") else v)]


def _popup(name):
    root = find(object_name="attributesPanelRoot")
    return next((c for c in root.findChildren(QObject) if c.objectName() == name), None)


def s_keys1():
    """Arrow keys, as in the Inspector and Autograph's menus. First the values of the
    Properties: Up / Down select, Left / Right fold and go to the parent / first child."""
    from PySide6.QtCore import Q_ARG
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("refreshNow")
    call("clickTab", "position", False)
    call("refreshNow")
    root = find(object_name="attributesPanelRoot")
    named = [r for r in rows() if r["kind"] in ("value", "group", "info") and not r["hidden"]]
    group, pos = row("Transform", "group"), row("Position", "value")
    first = call("rowStep", -1, "down")
    up = call("rowStep", pos["id"], "left")              # to the group it hangs below
    fold = call("rowStep", group["id"], "left")          # folds the open group
    folded = next(r for r in rows() if r["id"] == group["id"])["collapsed"]
    unfold = call("rowStep", group["id"], "right")
    open_again = not next(r for r in rows() if r["id"] == group["id"])["collapsed"]
    into = call("rowStep", group["id"], "right")         # open: to its first row
    check("row_keys_backend", first == named[0]["id"] and up == group["id"] and fold == group["id"] and folded and unfold == group["id"]
          and open_again and into == pos["id"] and call("rowIndex", pos["id"]) >= 0,
          "first %s (%s), left of Position %s (group %s), folded %s, unfolded %s, into %s (Position %s)" % (
              first, named[0]["id"], up, group["id"], folded, open_again, into, pos["id"]))
    # real keys: the name of Position is clicked (the list then has the keyboard), then Down, Shift + Down, Up
    QMetaObject.invokeMethod(root, "selectRow", Q_ARG("QVariant", pos["id"]), Q_ARG("QVariant", False))
    at = [r["id"] for r in named].index(pos["id"])
    _key(Qt.Key_Down)
    one = _sel_rows(root)
    _key(Qt.Key_Down, Qt.ShiftModifier)
    two = _sel_rows(root)
    _key(Qt.Key_Up)
    back = _sel_rows(root)
    ids = [r["id"] for r in named]
    check("row_keys_real", one == [ids[at + 1]] and two == [ids[at + 1], ids[at + 2]] and back == [ids[at + 1]],
          "Down %s, Shift + Down %s, Up %s; rows %s" % (one, two, back, ids[at:at + 3]))
    # the right-click menu of a value, for the next step
    QMetaObject.invokeMethod(root, "openValueMenu", Q_ARG("QVariant", root), Q_ARG("QVariant", {"id": pos["id"], "label": "Position"}),
                             Q_ARG("QVariant", 40), Q_ARG("QVariant", 40))


def s_keys2():
    """The value menu: Down marks the first entry (Copy), Enter runs it and closes the menu."""
    b = backend()
    b._clip = None
    pop = _popup("valueMenuPopup")
    was = bool(pop is not None and pop.property("opened"))
    _key(Qt.Key_Down)
    _key(Qt.Key_Return)
    check("menu_keys", was and b._clip is not None and not pop.property("opened"),
          "menu open %s, copied %s, open after Enter %s" % (was, b._clip is not None, pop.property("opened") if pop is not None else None))
    # the presets popup, for the next step
    call("setSelectedRows", [])
    S["keys_presets"] = [dict(x)["name"] for x in call("presets")]
    QMetaObject.invokeMethod(find(object_name="attributesPanelRoot"), "openPresetPopup")


def s_keys3():
    """The presets popup: the plus is marked, so Enter saves a preset; Down goes to the
    presets, and Enter then uses the marked one (nothing is saved)."""
    pop = _popup("presetPopup")
    mark = _popup("presetAddMark")
    was = bool(pop is not None and pop.property("opened"))
    start = (pop.property("cursor"), bool(mark is not None and mark.property("visible")))
    _key(Qt.Key_Down)
    down = (pop.property("cursor"), bool(mark.property("visible")))
    _key(Qt.Key_Up)
    up = pop.property("cursor")
    _key(Qt.Key_Down)
    # Enter in the name field: Qt only reports it from a text field of the ACTIVE window, which
    # a test instance is not, so what Enter runs is called here
    QMetaObject.invokeMethod(pop, "enterKey")
    used = not pop.property("opened")
    # the preset was applied; in this scene that drops the Timeline's selection: put it back
    S["tl"].setSelectedRows([S["tl"].getRow(S["c"])])
    for _ in range(4):
        call("refreshNow")
    after_use = [dict(x)["name"] for x in call("presets")]
    closed = used
    check("preset_popup_arrows", was and start == (-1, True) and down == (0, False) and up == -1 and closed and after_use == S["keys_presets"],
          "open %s, start %s, after Down %s, after Up %s, closed by Enter %s, presets %s -> %s" % (
              was, start, down, up, closed, S["keys_presets"], after_use))
    QMetaObject.invokeMethod(find(object_name="attributesPanelRoot"), "openPresetPopup")


def s_keys4():
    """Enter with the plus marked (the default) saves a preset."""
    from PySide6.QtCore import Q_ARG
    pop = _popup("presetPopup")
    was = bool(pop is not None and pop.property("opened"))
    QMetaObject.invokeMethod(pop, "enterKey")
    now = [dict(x) for x in call("presets")]
    check("preset_popup_enter_saves", pop.property("cursor") == -1 and len(now) == len(S["keys_presets"]) + 1,
          "open %s, presets %s -> %s" % (was, S["keys_presets"], [p["name"] for p in now]))
    for p in now:
        if p["name"] not in S["keys_presets"]:
            call("removePreset", p["id"])
    _close_popups()
    # the generator popup of the layer's Source, for the next step
    call("clickTab", "source", False)
    call("refreshNow")
    step("openEffectPopup for the keys: %s" % _open_popup("gen", "add", "Source"))


def s_keys5():
    """The generator popup: Left in the empty search field goes to the source list, Right
    comes back; Down then Enter in the generator list sets that generator."""
    main = _popup("mainBox")
    src = _popup("sourceBox")
    focus = lambda box: bool(box is not None and box.property("hasKeys"))    # noqa: E731
    start = (focus(main), focus(src))
    _key(Qt.Key_Left)
    left = (focus(main), focus(src))
    _key(Qt.Key_Right)
    right = (focus(main), focus(src))
    check("effect_popup_sideways", start == (True, False) and left == (False, True) and right == (True, False),
          "start %s, after Left %s, after Right %s" % (start, left, right))
    _close_popups()
    _all_tabs()


def s_curve1():
    """A curve value (a Color Curves channel) has a button that opens its curve in Autograph's
    curve editor."""
    tl = S["tl"]
    layer, _eff = S["inputs"]["Backdrop"]
    tl.setSelectedRows([])
    tl.activeComposition = S["inputs_comp"]
    mod = Autograph.Effect("Autograph.ColorLookupModifier")
    K.append(mod)
    layer.param("source").getModifiersList(0).addModifier(mod, True)
    _pick(layer)
    _all_tabs()


def s_curve2():
    r = row("Master")
    S["curve_row"] = r
    check("curve_row_marked", r is not None and r.get("curve") is True, str(r and {k: r.get(k) for k in ("kind", "curve", "nativePath")}))
    _scroll_to("Master")


CURVE_HELPER = b"""
import QtQuick
QtObject {
    property Item content: null
    function type() { try { return content.compositionPanel.activeModuleType } catch (e) { return -1 } }
    function strips() { try { content.compositionPanel.activeModuleType = 0 } catch (e) {} }
}
"""


def _module_type(reset=False):
    """The Timeline panel's mode: 0 = strips, 1 = curve editor (-1: not found)."""
    from PySide6.QtCore import QByteArray, QUrl, Q_RETURN_ARG
    from PySide6.QtQml import QQmlComponent
    h = S.get("curve_helper")
    if h is None:
        c = QQmlComponent(Autograph.app.getQmlEngine())
        c.setData(QByteArray(CURVE_HELPER), QUrl("test_panel_curve_helper.qml"))
        h = c.create()
        K.extend([c, h])
        S["curve_helper"] = h
        h.setProperty("content", next((it for it in all_items() if it.metaObject().className().startswith("CompositionPanelContent")), None))
    if reset:
        QMetaObject.invokeMethod(h, "strips")
    return int(QMetaObject.invokeMethod(h, "type", Q_RETURN_ARG("QVariant")))


def s_curve3():
    r = S.get("curve_row")
    btn = find(object_name="curveBtn_%s" % r["id"]) if r else None
    S["curve_msgs"] = []
    backend().message.connect(lambda text: S["curve_msgs"].append(text))
    S["curve_before"] = _module_type()
    if btn is not None:
        QMetaObject.invokeMethod(btn, "clicked")
    for _ in range(6):
        QCoreApplication.processEvents()
    S["curve_btn"] = btn is not None


def s_curve4():
    after = _module_type()
    sel = S["tl"].getSelectedRows()
    par = sel[0].model[1] if len(sel) == 1 else None
    check("curve_button_opens_editor", S.get("curve_btn") and S.get("curve_before") == 0 and after == 1 and not S.get("curve_msgs")
          and par is not None and par.getUniqueName() == "master",
          "button %s, Timeline mode before %s, after %s, messages %s, %d rows selected (%s)" % (
              S.get("curve_btn"), S.get("curve_before"), after, S.get("curve_msgs"), len(sel), par and par.getUniqueName()))
    capture("35_curve_value.png")
    _module_type(reset=True)


def s_label_split():
    """The line between names and values: dragging it sets the width of the names (kept in the
    workspace); 0 is the automatic width again."""
    root = find(object_name="attributesPanelRoot")
    b = backend()
    u = root.property("u")
    auto = root.property("labelWidth")
    b.setProperty("labelSplit", 230.0)
    wide = root.property("labelWidth")
    kept = b.save_state().get("labelSplit")
    line = find(object_name="labelDivider")
    at = line.property("x") + line.property("width") / 2 if line is not None else -1
    S["label_split"] = (auto, wide, kept, at, u)
    capture("34_label_split.png")
    b.setProperty("labelSplit", 0.0)
    check("label_split", abs(wide - 230.0 * u) < 1 and wide > auto and kept == 230.0 and abs(at - (wide + 27 * u)) < 2
          and abs(root.property("labelWidth") - auto) < 0.5,
          "automatic %s, dragged %s, kept %s, line at %s, back to %s" % (auto, wide, kept, at, root.property("labelWidth")))


def s_assets():
    """Autograph 2027.1's built-in footage in the generator popup's source list: below the
    project's own sources; choosing one imports it once and makes it the source."""
    layer = S["inputs"]["Shader"][0]
    src = row("Source", "group")
    srcs = [dict(x) for x in call("projectSources", src["id"])] if src else []
    assets = [s for s in srcs if s.get("asset")]
    report["default_footage"] = [s["name"] for s in assets]
    if Autograph.VERSION < 20270100:
        check("default_footage", not assets, str(assets))
        return
    if not assets:
        check("default_footage", False, "none listed")
        return
    at = srcs.index(assets[0])
    below = at > 0 and not any(s.get("asset") for s in srcs[:at]) and all(s.get("asset") for s in srcs[at:])
    proj = Autograph.app.getActiveProject()
    count = lambda: len(proj.getAllProjectItems())      # noqa: E731
    n0 = count()
    call("setGeneratorFromItem", src["id"], 0, assets[0]["id"])
    call("refreshNow")
    n1 = count()
    call("setGeneratorFromItem", src["id"], 0, assets[0]["id"])
    call("refreshNow")
    n2 = count()
    items = proj.getAllProjectItems()
    K.extend(items)
    made = [i for i in items if i.getDisplayName() == assets[0]["name"] and os.path.basename(i.getFilePath()) == assets[0]["id"].split(":", 1)[1]]
    g = layer.param("source").getGeneratorEffect(0)
    K.append(g)
    check("default_footage", len(assets) >= 5 and below and n1 == n0 + 1 and n2 == n1 and len(made) == 1 and g is not None,
          "%d assets, below the project's %s, items %d -> %d -> %d, item %s, source %s" % (len(assets), below, n0, n1, n2, [i.getDisplayName() for i in made], g))


def s_docked():
    root = find(object_name="attributesPanelRoot")
    for child in root.findChildren(QObject):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith(("EffectPopup", "Popup")):
            QMetaObject.invokeMethod(child, "close")
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["a"])])
    call("refreshNow")
    call("clickTab", "position", False)
    call("clickTab", "blend", True)
    panel().maximized = False


def s_cap_docked():
    root = find(object_name="attributesPanelRoot")
    report["docked_size"] = [root.width(), root.height()]
    capture("10_docked.png")


def _qml(name, *args):
    """Call a function of the panel's QML root and return what it gives back."""
    from PySide6.QtCore import Q_ARG, Q_RETURN_ARG
    root = find(object_name="attributesPanelRoot")
    out = QMetaObject.invokeMethod(root, name, Q_RETURN_ARG("QVariant"), *[Q_ARG("QVariant", a) for a in args])
    return out


def _trows(kind=None):
    return [r for r in tree() if kind is None or r["kind"] == kind]


def s_object_tabs():
    # Tabs of the objects that are not 2D layers: base settings, Transform, their own, Time.
    b = backend()
    comp, tl = S["comp"], S["tl"]
    made = {}
    for name, make in (("light", Autograph.LightLayer), ("mesh", Autograph.MeshLayer), ("material", Autograph.MaterialLayer),
                       ("asset", Autograph.Layer3D)):
        layer = make()
        comp.addLayer(layer, True)
        K.append(layer)
        made[name] = layer
    S["object_layers"] = made
    labels = lambda eff: [t[1] for t in b._effect_tabs(eff)]      # noqa: E731
    got = {"camera": labels(S["cam"])}
    got.update({k: labels(v) for k, v in made.items()})
    png = os.path.join(OUT, "tabs_media.png")
    from PySide6.QtGui import QImage
    img = QImage(64, 36, QImage.Format_RGB32)
    img.fill(0xff336699)
    img.save(png)
    eff = S["proj"].importFootage(png, False, None, True)
    K.append(eff)
    got["media"] = labels(eff)
    report["object_tabs"] = got
    check("tabs_camera", got["camera"] == ["Camera", "Transform", "Time"], str(got["camera"]))
    check("tabs_light", got["light"] == ["Light", "Transform", "Shadow", "Environment", "Time"], str(got["light"]))
    check("tabs_mesh", got["mesh"] == ["Mesh", "Transform", "Material", "Time"], str(got["mesh"]))
    check("tabs_material_layer", got["material"] == ["Material", "Time"], str(got["material"]))
    check("tabs_3d_asset", got["asset"] == ["Scene", "Transform", "Time"], str(got["asset"]))
    check("tabs_media_file", got["media"][:3] == ["Source", "Video", "Aspect"], str(got["media"]))
    # what each tab of the light holds
    tabs = b._effect_tabs(made["light"])
    held = {t[1]: [k.getUniqueName() for k in t[2]] for t in tabs}
    check("tabs_light_content", held.get("Transform") == ["transform"] and held.get("Shadow") == ["enable_shadow", "shadowOptions"]
          and held.get("Environment") == ["texture_map"] and held.get("Time") == ["retiming"] and "light_type" in held.get("Light", []),
          str(held))
    # shown in the panel: the mesh, its tabs, the Transform tab alone
    tl.setSelectedRows([tl.getRow(made["mesh"])])
    call("refreshNow")
    shown = [dict(t)["label"] for t in b.property("tabs")]
    tid = next((dict(t)["id"] for t in b.property("tabs") if dict(t)["label"] == "Transform"), "")
    call("clickTab", tid, False)
    call("refreshNow")
    top = [r["label"] for r in rows() if r["depth"] == 0 and r["kind"] in ("group", "value")]
    check("tabs_shown_for_mesh", shown == ["Mesh", "Transform", "Material", "Time"] and top == ["Transform"], "%s %s" % (shown, top))


def s_cap_object_tabs():
    _cap_window("31_object_tabs.png")
    comp, tl = S["comp"], S["tl"]
    for layer in S.get("object_layers", {}).values():
        comp.removeLayer(layer, True)      # later steps count the scene's layers
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")


def s_row_preset():
    # The star on a generator's / modifier's own row in the Properties (left of its FX button):
    # the presets of that effect, without opening it in the breadcrumb.
    tl = S["tl"]
    fresh = next(x for x in S["comp"].getLayers() if x.getDisplayName() == "Fresh")
    tl.setSelectedRows([tl.getRow(fresh)])
    call("refreshNow")
    call("focusLevel", 0)
    call("clickTab", "source", False)
    call("refreshNow")
    blur = next((r for r in rows() if r["kind"] == "effect" and r["label"] == "Blur"), None)
    names = [dict(x)["name"] for x in call("presetsFor", blur["id"])] if blur else None
    S["row_presets_before"] = names
    check("row_presets_listed", blur is not None and bool(names) and "Soft" in names, "%s %s" % (blur and blur["label"], names))
    if blur is None:
        return
    if blur.get("collapsed"):
        call("toggleCollapsed", blur["id"])
    num = lambda: [r for r in rows() if r["kind"] == "value" and r["editor"] == "num" and r["parent"] == blur["id"]][0]   # noqa: E731
    v0 = float(num()["state"]["vals"][0])
    call("setValue", num()["id"], 0, v0 + 3.0)
    used = call("savePresetFor", blur["id"], "From the row")
    call("setValue", num()["id"], 0, v0)
    call("refreshNow")
    pid = next(dict(x)["id"] for x in call("presetsFor", blur["id"]) if dict(x)["name"] == "From the row")
    call("applyPresetTo", blur["id"], pid)
    call("refreshNow")
    blur = next(r for r in rows() if r["kind"] == "effect" and r["label"] == "Blur")
    v1 = float(num()["state"]["vals"][0])
    check("row_preset_saved_and_applied", used == "From the row" and abs(v1 - (v0 + 3.0)) < 1e-6 and crumbs() == ["Fresh"],
          "%s: %s -> %s, crumbs %s" % (used, v0, v1, crumbs()))


def s_row_preset2():
    import ap_native
    from PySide6.QtCore import Q_ARG
    blur = next(r for r in rows() if r["kind"] == "effect" and r["label"] == "Blur")
    btn = [c for c in ap_native.window_items() if c.objectName() == "rowPreset_%d" % blur["id"]]
    fxs = [c for c in ap_native.window_items() if c.objectName() == "rowFx_%d" % blur["id"]]
    left = bool(btn and fxs and btn[0].property("x") < fxs[0].property("x"))
    check("row_preset_button", len(btn) == 1 and bool(btn[0].property("visible")) and left,
          "%d button(s), %d FX, left of FX %s" % (len(btn), len(fxs), left))
    root = find(object_name="attributesPanelRoot")
    QMetaObject.invokeMethod(root, "openRowPresetPopup", Q_ARG("QVariant", btn[0] if btn else root), Q_ARG("QVariant", blur["id"]))


def s_cap_row_preset():
    _cap_window("32_row_presets.png")
    root = find(object_name="attributesPanelRoot")
    pop = [c for c in root.findChildren(QObject) if c.objectName() == "presetPopup"]
    items = [dict(x)["name"] for x in (pop[0].property("items") or [])] if pop else None
    check("row_preset_popup", bool(pop) and pop[0].property("opened") is True and pop[0].property("rowId") >= 0
          and items == sorted(S.get("row_presets_before", []) + ["From the row"]), "%s" % items)
    _close_popups()


def s_overview1():
    # The Selection Overview for a Shapes generator: a composition made from an SVG with a group
    # (a rectangle with fill and stroke, a circle with a fill) and a path with a stroke.
    proj, tl = S["proj"], S["tl"]
    svg = os.path.join(OUT, "overview_shapes.svg")
    with open(svg, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
                '<g id="grp"><rect id="r" x="10" y="10" width="100" height="80" fill="#ff0000" stroke="#000" stroke-width="4"/>'
                '<circle id="c" cx="200" cy="150" r="50" fill="#00ff00"/></g>'
                '<path id="p" d="M 300 50 L 380 50 L 340 120 Z" fill="none" stroke="#0000ff" stroke-width="6"/></svg>')
    c2 = proj.createCompositionFromSVG(svg)
    S["shape_comp"] = c2
    S["shape_layer"] = list(c2.getLayers())[0]
    K.extend([c2, S["shape_layer"]])
    tl.activeComposition = c2


def s_overview2():
    tl = S["tl"]
    layer = S["shape_layer"]
    tl.setSelectedRows([tl.getRow(layer)])
    call("refreshNow")
    call("refreshNow")
    shapes = _trows("tshape")
    report["tree_shapes"] = [(r["depth"], r["shape"], r["label"], r["canAdd"]) for r in shapes]
    kinds = [r["shape"] for r in shapes]
    check("tree_lists_shapes", bool(shapes) and shapes[0]["label"] == "Shapes" and shapes[0]["canAdd"] and shapes[0]["depth"] == 2
          and "grp" in [r["label"] for r in shapes] and all(k in kinds for k in ("group", "shape", "path", "fill", "stroke")),
          str(report["tree_shapes"]))
    grp = next((r for r in shapes if r["label"] == "grp"), None)
    fill = next((r for r in shapes if r["shape"] == "fill"), None)
    check("tree_shape_nesting", grp is not None and fill is not None and grp["depth"] == 3 and fill["depth"] == 4 and grp["canAdd"] and not fill["canAdd"],
          "%s %s" % (grp, fill))
    S["shape_ids"] = {"root": shapes[0]["id"], "grp": grp["id"] if grp else -1, "fill": fill["id"] if fill else -1}
    # on / off, where the FX button of a modifier sits
    if fill:
        call("setShapeEnabled", fill["id"], False)
        off = next(r for r in _trows("tshape") if r["id"] == fill["id"])["state"].get("enabled")
        call("setShapeEnabled", fill["id"], True)
        on = next(r for r in _trows("tshape") if r["id"] == fill["id"])["state"].get("enabled")
        check("shape_on_off", off is False and on is True, "%s %s" % (off, on))


def s_overview2b():
    # the plus: Autograph's own add menu (needs the Inspector to show the layer: a moment after
    # the selection changed)
    shapes = _trows("tshape")
    grp = next((r for r in shapes if r["label"] == "grp"), None)
    menu_ = json.loads(_qml("shapeMenuJson", grp["id"])) if grp else {}
    report["shape_menu"] = menu_
    labels = [e["label"] for e in menu_.get("entries", []) if not e.get("sep")]
    S["shape_menu_native"] = any(e.get("native") for e in menu_.get("entries", []))
    check("shape_add_menu", len(labels) >= 2, str(menu_))


def s_overview3():
    before = [(r["depth"], r["label"]) for r in _trows("tshape")]
    menu_ = report.get("shape_menu", {})
    native = [e for e in menu_.get("entries", []) if e.get("native") and not e.get("sep")]
    if native:
        # into the folder "grp" (the entry is added to the top list by Autograph and moved), ...
        pick = next((e for e in native if "ill" in e["label"]), native[0])
        grp = next(r for r in _trows("tshape") if r["label"] == "grp")
        ok = _qml("shapeMenuPick", grp["id"], pick["label"])
        call("refreshNow")
        after = [(r["depth"], r["label"]) for r in _trows("tshape")]
        new = [x for x in after if x not in before]
        check("shape_added_by_own_menu", bool(ok) and len(after) == len(before) + 1 and len(new) == 1 and new[0][0] == 4,
              "picked %r: new %s; %s -> %s" % (pick["label"], new, before, after))
        # ... and into the top list
        before = after
        top = next(r for r in _trows("tshape") if r["label"] == "Shapes")
        ok = _qml("shapeMenuPick", top["id"], pick["label"])
        call("refreshNow")
        after = [(r["depth"], r["label"]) for r in _trows("tshape")]
        new = [x for x in after if x not in before]
        check("shape_added_to_top_list", bool(ok) and len(new) == 1 and new[0][0] == 3, "new %s" % new)
    else:
        report["shape_menu_note"] = "Autograph's own add menu was not available: %s" % menu_.get("problem")
    # what a script can add: a folder
    before = [r["label"] for r in _trows("tshape")]
    root_row = next(r for r in _trows("tshape") if r["label"] == "Shapes")
    call("addShape", root_row["id"], "group")
    call("refreshNow")
    after = _trows("tshape")
    new = [r for r in after if r["label"] not in before]
    check("shape_folder_added", len(after) == len(before) + 1 and len(new) == 1 and new[0]["shape"] == "group" and new[0]["depth"] == 3,
          "%s -> %s" % (before, [(r["depth"], r["label"]) for r in after]))
    S["shape_new"] = new[0]["id"] if new else -1


def s_overview4():
    # the same entries in the Properties, as groups with their values below
    call("clickTab", "source", False)
    call("refreshNow")
    report["rows_shapes_tab"] = [(r["kind"], r["depth"], r["label"], r["hidden"], r.get("shape")) for r in rows()][:80]
    report["tabs_shapes"] = [dict(t) for t in backend().property("tabs")]
    groups = [r for r in rows() if r["kind"] == "group" and r.get("shape")]
    report["prop_shapes"] = [(r["depth"], r["shape"], r["label"]) for r in groups]
    labels = [r["label"] for r in rows()]
    check("properties_list_shapes", [r["shape"] for r in groups][:1] == ["group"] and "grp" in [r["label"] for r in groups]
          and any(r["shape"] == "fill" for r in groups) and "Fill Color" in labels,
          "%s; has Fill Color: %s" % (report["prop_shapes"], "Fill Color" in labels))
    fill = next((r for r in groups if r["shape"] == "fill"), None)
    if fill:
        call("setShapeEnabled", fill["id"], False)
        st = next(r for r in rows() if r["id"] == fill["id"])["state"].get("enabled")
        tree_st = next(r for r in _trows("tshape") if r["shape"] == "fill")["state"].get("enabled")
        call("setShapeEnabled", fill["id"], True)
        check("properties_shape_on_off", st is False and tree_st is False, "%s %s" % (st, tree_st))
    # the buttons on the rows: on / off on every entry, the plus on folders (Properties and tree)
    # (the tree starts closed: open the source and the shape folders first)
    import time
    for _ in range(6):
        closed = [r for r in tree() if r["kind"] in ("tslot", "tshape") and r["collapsed"] and not r["hidden"]
                  and (r["kind"] == "tshape" or r["label"] == "Source")]
        if not closed:
            break
        for r in closed:
            call("toggleTreeCollapsed", r["id"])
    for _ in range(30):
        QCoreApplication.processEvents()
        time.sleep(0.01)
    root = find(object_name="attributesPanelRoot")
    import ap_native
    names = {c.objectName(): c for c in ap_native.window_items() if c.objectName().startswith(("propShape", "shapeOn_", "shapeAdd_"))}
    grp_p = next((r for r in groups if r["label"] == "grp"), None)
    grp_t = next((r for r in _trows("tshape") if r["label"] == "grp"), None)
    fill_t = next((r for r in _trows("tshape") if r["shape"] == "fill"), None)

    def shown(name):
        o = names.get(name)
        return bool(o is not None and o.property("visible") and o.property("opacity") > 0.5)
    got = {"prop on": shown("propShapeOn_%d" % grp_p["id"]) if grp_p else None,
           "prop plus": shown("propShapeAdd_%d" % grp_p["id"]) if grp_p else None,
           "tree on": shown("shapeOn_%d" % grp_t["id"]) if grp_t else None,
           "tree plus": shown("shapeAdd_%d" % grp_t["id"]) if grp_t else None,
           "tree fill plus": shown("shapeAdd_%d" % fill_t["id"]) if fill_t else None}
    rl = find(object_name="rowList")
    report["shape_button_names"] = [(n, bool(o.property("visible")), round(float(o.property("opacity")), 2), round(float(o.property("width")), 1))
                                    for n, o in sorted(names.items()) if n.startswith("prop")]
    report["shape_prop_ids"] = [(r["id"], r["label"], r["hidden"]) for r in groups]
    got["prop on"] = any(shown(n) for n in names if n.startswith("propShapeOn_"))
    got["prop plus"] = any(shown(n) for n in names if n.startswith("propShapeAdd_"))
    report["shape_buttons"] = dict(got, list_width=rl.property("width") if rl is not None else None, panel_width=root.property("width"))
    # (in the Properties only the top list is unfolded here: it has the plus and no on / off)
    check("shape_row_buttons", got["prop plus"] and got["tree on"] and got["tree plus"] and got["tree fill plus"] is False,
          str(report["shape_buttons"]))
    # a click on a shape's name in the tree shows it in the Properties
    i = call("revealShape", next(r for r in _trows("tshape") if r["shape"] == "fill")["id"])
    shown = rows()[i] if 0 <= i < len(rows()) else None
    check("shape_revealed", shown is not None and shown.get("shape") == "fill" and not shown["hidden"], "%s %s" % (i, shown))
    # remove the folder added before
    n0 = len(_trows("tshape"))
    new = next((r for r in _trows("tshape") if r["shape"] == "group" and r["label"] not in ("Shapes", "grp")), None)
    if new:
        call("removeShape", new["id"])
        call("refreshNow")
    check("shape_removed", new is not None and len(_trows("tshape")) == n0 - 1, "%s -> %s" % (n0, len(_trows("tshape"))))


def s_cap_overview():
    _cap_window("30_shapes.png")


def s_overview5():
    # A composition with custom parameters that have modifiers: listed under "Parameters".
    tl = S["tl"]
    tl.setSelectedRows([])
    call("refreshNow")
    b = backend()
    call("addTab")
    tabs = [dict(t) for t in b.property("tabs")]
    tab_id = tabs[-1]["id"]
    call("addParam", tab_id, "NumericParam")
    call("addParam", tab_id, "NumericParam")
    vals = [r for r in rows() if r["kind"] == "value"]
    call("addModifier", vals[0]["id"], 0, "Autograph.MathOpModifier")
    call("refreshNow")
    call("refreshNow")
    t = tree()
    report["tree_composition"] = [(r["kind"], r["depth"], r["label"]) for r in t]
    kinds = [(r["kind"], r["label"]) for r in t]
    par = [r for r in t if r["kind"] == "tparam"]
    check("composition_custom_params_in_tree", ("tgroup", "Parameters") in kinds and len(par) == 1 and par[0]["label"] == vals[0]["label"]
          and len(par[0]["state"].get("tags", [])) == 1, str(report["tree_composition"]))
    # a second modifier elsewhere shows up without the selection changing
    numbers = [r for r in rows() if r["kind"] == "value" and r["label"] == "Number"]
    top = min(r["depth"] for r in numbers)
    numbers = [r for r in numbers if r["depth"] == top]
    report["composition_numbers"] = [(r["depth"], r["label"], r["parent"]) for r in rows() if r["kind"] == "value"]
    call("addModifier", numbers[1]["id"], 0, "Autograph.MathOpModifier")
    for _ in range(12):
        call("refreshNow")
    check("composition_tree_follows", len([r for r in tree() if r["kind"] == "tparam"]) == 2, str([(r["kind"], r["label"]) for r in tree()]))


def s_overview6():
    # Any other object gets rows too: a mesh layer (its Transform slot, a driven value under Other)
    tl, comp = S["tl"], S["shape_comp"]
    mesh = Autograph.MeshLayer()
    comp.addLayer(mesh, True)
    K.append(mesh)
    S["mesh"] = mesh
    tl.setSelectedRows([tl.getRow(mesh)])
    call("refreshNow")
    call("refreshNow")
    t = tree()
    report["tree_mesh"] = [(r["kind"], r["depth"], r["label"]) for r in t]
    slots = [r for r in t if r["kind"] == "tslot"]
    check("other_object_has_slots", len([r for r in t if r["kind"] == "tlayer"]) == 1 and [r["label"] for r in slots] == ["Transform"], str(report["tree_mesh"]))
    call("addModifier", slots[0]["id"], 0, "Autograph.Transform3DModifier") if slots else None
    call("refreshNow")
    call("refreshNow")
    slot = next((r for r in tree() if r["kind"] == "tslot"), None)
    report["tree_mesh_tags"] = slot["state"].get("tags") if slot else None


def _all_tabs():
    call("setTabs", [t["id"] for t in backend().property("tabs")])
    call("refreshNow")
    for r in rows():
        if r["kind"] in ("effect", "group") and r.get("collapsed"):
            call("toggleCollapsed", r["id"])
    call("refreshNow")


def _pick(layer):
    S["tl"].setSelectedRows([S["tl"].getRow(layer)])
    call("refreshNow")
    call("refreshNow")


def _list_add(row_id):
    """The plus of a list row (ParamRow's ListAdd): the item that holds it, or None. The list
    only makes the rows near its visible part, so it is scrolled to the row when the button
    is not there."""
    name = "listAdd_%s" % row_id
    btn = find(object_name=name)
    if btn is None:
        lst = find(object_name="rowList")
        ids = [r["id"] for r in rows() if not r["hidden"]]
        if lst is not None and row_id in ids:
            lst.setProperty("contentY", max(0.0, ids.index(row_id) * 26.0 * (lst.property("u") or 1.0) - lst.height() / 2))
            for _ in range(6):
                QCoreApplication.processEvents()
            btn = find(object_name=name)
    return btn.parentItem() if btn is not None else None


def _scroll_to(label):
    """Scroll the Properties so that the row with this label is near the top; its delegate
    exists by the next step."""
    lst = find(object_name="rowList")
    shown = [r for r in rows() if not r["hidden"]]
    at = next((i for i, r in enumerate(shown) if r["label"] == label), -1)
    if lst is not None and at >= 0:
        lst.setProperty("contentY", max(0.0, (at - 3) * 26.0))


def _adders(row_id):
    import json as _json
    from PySide6.QtCore import Q_RETURN_ARG
    it = _list_add(row_id)
    if it is None:
        return None
    text = QMetaObject.invokeMethod(it, "addersJson", Q_RETURN_ARG("QVariant"))
    text = text.toVariant() if hasattr(text, "toVariant") else text
    return _json.loads(str(text))


def s_inputs1():
    """A code editor for the Shadertoy's source, a field with the layer list for links
    to a layer (the Transition's Before / After), a plus for lists (the Switch's inputs, the
    Shadertoy's uniform parameters)."""
    proj, tl = S["proj"], S["tl"]
    comp = proj.createComposition(None, True)
    comp.getProjectItem().setDisplayName("Inputs")
    K.append(comp)
    made = {}
    for name, cid in (("Backdrop", "Autograph.ConstantGenerator"), ("Sw", "Autograph.SwitchGenerator"),
                      ("Shader", "Autograph.ShadertoyGenerator"), ("Trans", "Autograph.TransitionGenerator")):
        layer = Autograph.Layer2D()
        comp.addLayer(layer, True)
        layer.setDisplayName(name)
        layer.param("source").setGeneratorEffect(Autograph.Effect(cid), 0, True)
        eff = layer.param("source").getGeneratorEffect(0)
        K.extend([layer, eff])
        made[name] = (layer, eff)
    S["inputs"] = made
    S["inputs_comp"] = comp
    tl.activeComposition = comp


def s_inputs2():
    layer, eff = S["inputs"]["Shader"]
    _pick(layer)
    _all_tabs()
    code = row("Source code")
    check("code_row", code is not None and code["editor"] == "code", str(code and code["editor"]))
    S["code_id"] = code["id"] if code else -1


def s_inputs3():
    layer, eff = S["inputs"]["Shader"]
    boxes = [c for c in all_items() if c.objectName() == "codeBox"]
    h0 = boxes[0].property("boxHeight") if boxes else -1
    host = boxes[0].parentItem().parentItem().parentItem() if boxes else None
    report["code_box"] = {"count": len(boxes), "height": h0}
    check("code_editor_shown", len(boxes) == 1 and 200 <= h0 <= 400, str(report["code_box"]))
    # the grip, by a real drag: 90 px taller (the list is scrolled so that the grip is on screen)
    grip = find(object_name="codeGrip")
    lst = find(object_name="rowList")
    if grip is not None and lst is not None:
        from PySide6.QtCore import QPointF
        at = grip.mapToItem(lst, QPointF(0, grip.height())).y()
        if at > lst.height() - 120:
            lst.setProperty("contentY", lst.property("contentY") + at - (lst.height() - 120))
    if grip is not None:
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        win = grip.window()
        p0 = grip.mapToScene(QPointF(grip.width() / 2, grip.height() / 2))

        def send(kind, pt, button, buttons):
            QCoreApplication.sendEvent(win, QMouseEvent(kind, pt, QPointF(win.mapToGlobal(pt.toPoint())), button, buttons, Qt.NoModifier))
        send(QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
        for k in (30, 60, 90):
            send(QEvent.MouseMove, QPointF(p0.x(), p0.y() + k), Qt.NoButton, Qt.LeftButton)
        send(QEvent.MouseButtonRelease, QPointF(p0.x(), p0.y() + 90), Qt.LeftButton, Qt.NoButton)
        h1 = boxes[0].property("boxHeight")
        kept = call("codeHeight", "shader_source")
        check("code_editor_resizes", abs(h1 - h0 - 90) < 3 and abs(kept - h1) < 3 and "codeHeights" in backend().save_state(),
              "%s -> %s, kept %s" % (h0, h1, kept))
    else:
        check("code_editor_resizes", False, "no grip")
    # several lines go in and come back
    text = "void mainImage(out vec4 c, in vec2 p)" + chr(10) + "{" + chr(10) + "    c = vec4(1.0, 0.5, 0.0, 1.0);" + chr(10) + "}" + chr(10)
    call("setValue", S["code_id"], 0, text)
    call("refreshNow")
    got = str(eff.param("shader_source").getValues(INV)[0])
    areas = [c for c in all_items() if c.objectName() == "codeArea"]
    shown = str(areas[0].property("text")) if areas else ""
    check("code_roundtrip", got == text and shown == text, "%r | %r" % (got[:50], shown[:50]))


def s_cap_inputs():
    capture("31_code_editor.png")
    layer, eff = S["inputs"]["Trans"]
    _pick(layer)
    _all_tabs()


def s_inputs4():
    layer, eff = S["inputs"]["Trans"]
    back = S["inputs"]["Backdrop"][0]
    before = row("Before Layer Reference")
    after = row("After Layer Reference")
    check("link_rows", before is not None and after is not None and before["kind"] == "value" and before["editor"] == "layerRef"
          and before["link"] and after["link"], str((before and before["editor"], after and after["editor"])))
    if before is None:
        return
    cands = [dict(c) for c in call("parentCandidates", before["id"])]
    names = [c["name"] for c in cands]
    check("link_candidates", names[0] == "None" and any(n.endswith("Backdrop") for n in names) and any(n.endswith("Sw") for n in names),
          str(names))
    call("setNewParent", before["id"], back.getUniqueName())
    call("refreshNow")
    g = eff.param("beforeClipLink").getGeneratorEffect(0)
    st = row("Before Layer Reference")["state"]
    check("link_set", g is not None and g.getUniqueName() == back.getUniqueName() and str(st.get("text", "")).endswith("Backdrop")
          and st.get("text", "")[:3].isdigit(), "%s | %s" % (g.getDisplayName() if g is not None else None, st.get("text")))
    # a layer dropped on the field: the one the Timeline has selected
    S["tl"].setSelectedRows([S["tl"].getRow(S["inputs"]["Sw"][0])])
    call("dropNewParent", after["id"])
    S["tl"].setSelectedRows([S["tl"].getRow(layer)])
    call("refreshNow")
    call("refreshNow")
    g2 = eff.param("afterClipLink").getGeneratorEffect(0)
    check("link_dropped", g2 is not None and g2.getDisplayName() == "Sw", str(g2.getDisplayName() if g2 is not None else None))
    field = find(object_name="linkField_%s" % before["id"])
    check("link_field_shown", field is not None, "")


def s_cap_inputs2():
    capture("32_layer_links.png")
    before = row("Before Layer Reference")
    lst = find(object_name="rowList")
    if lst is not None:
        lst.setProperty("contentY", 0.0)
    eff = S["inputs"]["Trans"][1]
    call("setNewParent", before["id"], "")
    call("refreshNow")
    g = eff.param("beforeClipLink").getGeneratorEffect(0)
    check("link_cleared", g is None and row("Before Layer Reference")["state"].get("text") == "", str(g))
    _pick(S["inputs"]["Sw"][0])
    _all_tabs()


def s_inputs5():
    layer, eff = S["inputs"]["Sw"]
    call("refreshNow")
    inputs = row("Inputs")
    report["switch_inputs_row"] = inputs and {k: inputs[k] for k in ("kind", "listPath", "nativePath")}
    add = _adders(inputs["id"]) if inputs else None
    report["switch_adders"] = add
    # (Autograph 2027.1 adds through the scripting API; before that through the Inspector, by listPath)
    by_api = bool(add and add["adders"] and add["adders"][0]["id"].startswith("api:"))
    check("list_plus_offered", inputs is not None and inputs["kind"] == "info" and (bool(inputs["listPath"]) or by_api)
          and add is not None and [a["label"] for a in add["adders"]] == ["Input"], "%s | %s" % (report["switch_inputs_row"], add))
    btn = find(object_name="listAdd_%s" % inputs["id"]) if inputs else None
    if btn is not None:
        QMetaObject.invokeMethod(clickable(btn), "click")


def s_inputs6():
    layer, eff = S["inputs"]["Sw"]
    call("refreshNow")
    call("refreshNow")
    kids = [k.getUniqueName() for k in eff.param("Inputs").getParams()]
    inputs = row("Inputs")
    first = row("Source 1")
    check("list_plus_adds", kids == ["Source 1"] and inputs is not None and inputs["kind"] == "group" and first is not None
          and first["kind"] == "group" and first["parent"] == inputs["id"], "%s | %s | %s" % (kids, inputs and inputs["kind"], first and first["kind"]))
    # the new input is an image input like any other: it takes a generator
    if first is not None:
        call("setGenerator", first["id"], 0, "Autograph.ConstantGenerator")
        call("refreshNow")
        src = next((k for k in eff.param("Inputs").getParams() if k.getUniqueName() == "Source 1"), None)
        g = src.getGeneratorEffect(0) if src is not None else None
        check("list_entry_takes_generator", g is not None and g.getDisplayName() == "Constant", str(g.getDisplayName() if g is not None else None))
    # and the plus is still there, on the row that now has entries
    inputs = row("Inputs")
    report["list_buttons"] = {"names": sorted(c.objectName() for c in all_items() if c.objectName().startswith("listAdd_")),
                              "inputs_id": inputs and inputs["id"],
                              "rows": [(r["id"], r["kind"], r["label"], r["hidden"]) for r in rows() if r["label"] in ("Inputs", "Source 1", "Switch")]}
    report["switch_group_row"] = inputs and {"listPath": inputs["listPath"], "adders": _adders(inputs["id"]),
                                            "docks": len(backend().property("nativeDocks") or [])}
    btn = find(object_name="listAdd_%s" % inputs["id"]) if inputs else None
    if btn is not None:
        QMetaObject.invokeMethod(clickable(btn), "click")


def s_inputs7():
    layer, eff = S["inputs"]["Sw"]
    call("refreshNow")
    call("refreshNow")
    kids = [k.getUniqueName() for k in eff.param("Inputs").getParams()]
    check("list_plus_adds_again", kids == ["Source 1", "Source 2"] and row("Source 2") is not None, str(kids))
    _pick(S["inputs"]["Shader"][0])
    _all_tabs()
    _scroll_to("Uniform Parameters")


def s_cap_inputs3():
    layer, eff = S["inputs"]["Shader"]
    call("refreshNow")
    uni = row("Uniform Parameters")
    add = _adders(uni["id"]) if uni else None
    labels = [a["label"] for a in add["adders"]] if add else []
    report["uniform_adders"] = add
    check("uniform_types_offered", len(labels) >= 10 and "Float" in labels and "Color" in labels, str(labels))
    it = _list_add(uni["id"]) if uni else None
    if it is not None:
        QMetaObject.invokeMethod(it, "run", Q_ARG("QVariant", next((a["id"] for a in add["adders"] if a["label"] == "Float"), "type:Float")))


def s_inputs8():
    layer, eff = S["inputs"]["Shader"]
    call("refreshNow")
    call("refreshNow")
    kids = [(k.getUniqueName(), type(k).__name__) for k in eff.param("userParams").getParams()]
    uni = row("Uniform Parameters")
    below = [r for r in rows() if uni is not None and r["parent"] == uni["id"]]
    report["uniform_kids"] = kids
    check("uniform_added", len(kids) == 1 and uni is not None and uni["kind"] == "group" and len(below) == 1 and below[0]["kind"] == "value",
          "%s | %s | %s" % (kids, uni and uni["kind"], [(r["label"], r["kind"], r["editor"]) for r in below]))


def s_cap_inputs4():
    capture("33_lists.png")
    S["tl"].activeComposition = S["comp"]


def s_multi_menu():
    """An entry of the value menu chosen on one of several selected values
    runs on all of them."""
    tl = S["tl"]
    tr = S["c"].param("transform")
    rot, sc = tr.param("rotation"), tr.param("scale")
    K.extend([tr, rot, sc])
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("refreshNow")
    call("clickTab", "position", False)
    call("refreshNow")
    r_rot, r_sc = row("Rotation", "value"), row("Scale", "value")
    if r_rot is None or r_sc is None:
        check("multi_menu_rows", False, str([(r["label"], r["kind"]) for r in rows()][:20]))
        return
    call("menuAction", r_sc["id"], "reset")
    call("menuAction", r_rot["id"], "reset")
    d_sc, d_rot = list(sc.getValues(0.0)), list(rot.getValues(0.0))
    call("setValue", r_rot["id"], 0, 33.0)
    call("setValue", r_sc["id"], 0, 1.75)
    call("refreshNow")
    changed = (list(rot.getValues(0.0)), list(sc.getValues(0.0)))
    # not selected: the entry acts on its row alone
    call("setSelectedRows", [])
    call("menuAction", r_rot["id"], "reset")
    alone = (list(rot.getValues(0.0)), list(sc.getValues(0.0)))
    call("setValue", r_rot["id"], 0, 33.0)
    # both selected: reset on one resets both
    call("setSelectedRows", [r_rot["id"], r_sc["id"]])
    call("menuAction", r_rot["id"], "reset")
    both = (list(rot.getValues(0.0)), list(sc.getValues(0.0)))
    check("menu_reset_every_selected_value", changed[0] != d_rot and changed[1] != d_sc and alone == (d_rot, changed[1]) and both == (d_rot, d_sc),
          "defaults %s %s changed %s alone %s both %s" % (d_rot, d_sc, changed, alone, both))
    # keyframes on both, then the animation removed from both
    call("refreshNow")
    call("menuAction", r_rot["id"], "key")
    keys = (rot.getCurve(0).getKeyFrameCount(), sc.getCurve(0).getKeyFrameCount())
    call("refreshNow")
    call("menuAction", r_sc["id"], "clearanim")
    gone = (rot.getCurve(0).getKeyFrameCount(), sc.getCurve(0).getKeyFrameCount())
    check("menu_keys_every_selected_value", keys == (1, 1) and gone == (0, 0), "keys %s after remove %s" % (keys, gone))
    # paste: the copied rotation goes to itself only (scale has another editor layout? both are numbers: both take it)
    call("menuAction", r_rot["id"], "reveal")
    sel = list(tl.getSelectedRows())
    K.extend(sel)
    check("menu_reveal_every_selected_value", len(sel) >= 2, "%d rows selected in the timeline" % len(sel))
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("setSelectedRows", [])
    call("refreshNow")


def _drag(a, b, mods=Qt.NoModifier):
    """Press in the middle of item a, move to the middle of item b, release (synthetic)."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    win = a.window()
    p0 = a.mapToScene(QPointF(a.width() / 2, a.height() / 2))
    p1 = b.mapToScene(QPointF(b.width() / 2, b.height() / 2))

    def send(kind, pos, button, buttons):
        QCoreApplication.sendEvent(win, QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, mods))
    send(QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.2, 0.5, 0.8, 1.0, 1.0):
        send(QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    send(QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)


def s_paint_keys():
    """A press on a keyframe button and a drag down gives the keyframe buttons of
    the values passed the same state."""
    to_front()
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")
    call("clickTab", "position", False)
    call("refreshNow")
    vals = [r for r in rows() if r["kind"] == "value" and not r["hidden"]]
    items = [(r, find(object_name="keyBtn_%d" % r["id"])) for r in vals]
    items = [(r, it) for r, it in items if it is not None and it.isVisible() and it.property("shown")]
    report["paint_key_rows"] = [r["label"] for r, _ in items]
    if len(items) < 3:
        check("key_drag_rows", False, str(report["paint_key_rows"]))
        return
    items = items[:3]
    ids = [r["id"] for r, _ in items]

    def keys():
        st = {r["id"]: r["state"].get("key") for r in rows()}
        return [st.get(i) for i in ids]
    for i in ids:                                    # start without keyframes at this time
        if keys()[ids.index(i)] == 2:
            call("toggleKey", i)
    k0 = keys()
    _drag(items[0][1], items[2][1])
    call("refreshNow")
    k1 = keys()
    check("key_drag_adds", k1 == [2, 2, 2], "%s -> %s (%s)" % (k0, k1, [r["label"] for r, _ in items]))
    _drag(items[2][1], items[0][1])
    call("refreshNow")
    k2 = keys()
    check("key_drag_removes", all(k != 2 for k in k2), "%s" % k2)
    # a press alone switches one
    _drag(items[1][1], items[1][1])
    call("refreshNow")
    k3 = keys()
    check("key_click_one", k3[1] == 2 and k3[0] != 2 and k3[2] != 2, "%s" % k3)
    _drag(items[1][1], items[1][1])
    call("refreshNow")
    for i in ids:
        call("menuAction", i, "clearanim")
    call("refreshNow")


def s_paint_tabs():
    """A press on a tab and a drag along the bar shows the tabs passed."""
    def active():
        return [t["id"] for t in backend().property("tabs") if t["active"]]
    ids = [t["id"] for t in backend().property("tabs")]
    report["paint_tabs"] = ids
    if len(ids) < 3:
        check("tab_drag", False, str(ids))
        return
    a, c = find(object_name="tab_" + ids[0]), find(object_name="tab_" + ids[2])
    _drag(a, c)
    check("tab_drag", active() == ids[:3], "%s of %s" % (active(), ids))
    # back to the second one: the range shrinks
    a, b = find(object_name="tab_" + ids[0]), find(object_name="tab_" + ids[1])
    _drag(a, b)
    check("tab_drag_range", active() == ids[:2], "%s" % active())
    # a plain press shows one
    c = find(object_name="tab_" + ids[2])
    _drag(c, c)
    check("tab_press_one", active() == [ids[2]], "%s" % active())
    # Ctrl: the drag adds to what is shown
    a, b = find(object_name="tab_" + ids[0]), find(object_name="tab_" + ids[1])
    _drag(a, b, Qt.ControlModifier)
    check("tab_ctrl_drag_adds", active() == ids[:3], "%s" % active())
    # Ctrl on a shown tab: the drag takes away (one always stays)
    a, b = find(object_name="tab_" + ids[0]), find(object_name="tab_" + ids[1])
    _drag(a, b, Qt.ControlModifier)
    check("tab_ctrl_drag_removes", active() == [ids[2]], "%s" % active())
    call("clickTab", ids[0], False)
    call("refreshNow")


def s_paint_scroll1():
    """The Properties scroll while keyframe buttons are dragged over at the lower edge."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    ids = [t["id"] for t in backend().property("tabs")]
    call("setTabs", ids)                 # every tab: a long list
    call("refreshNow")
    lst = find(object_name="rowList")
    lst.setProperty("contentY", lst.property("originY"))
    vals = [r for r in rows() if r["kind"] == "value" and not r["hidden"]]
    items = [(r, find(object_name="keyBtn_%d" % r["id"])) for r in vals[:12]]
    items = [(r, it) for r, it in items if it is not None and it.isVisible() and it.property("shown")]
    report["paint_scroll_list"] = [lst.height(), lst.property("contentHeight"), len(vals)]
    if not items:
        check("key_drag_scrolls", False, "no keyframe button")
        return
    first, btn = items[0]
    S["ks_first"] = first["id"]
    S["ks_y0"] = lst.property("contentY")
    win = btn.window()
    p0 = btn.mapToScene(QPointF(btn.width() / 2, btn.height() / 2))
    p1 = QPointF(p0.x(), lst.mapToScene(QPointF(0, lst.height() - 4)).y())
    S["ks_pt"], S["ks_win"] = p1, win

    def send(kind, pos, button, buttons):
        QCoreApplication.sendEvent(win, QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, Qt.NoModifier))
    S["ks_send"] = send
    send(QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.3, 0.7, 1.0):
        send(QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)


def s_paint_scroll2():
    from PySide6.QtCore import QEvent
    if "ks_send" not in S:
        return
    lst = find(object_name="rowList")
    y1 = lst.property("contentY")
    S["ks_send"](QEvent.MouseButtonRelease, S["ks_pt"], Qt.LeftButton, Qt.NoButton)
    call("refreshNow")
    keyed = [r["label"] for r in rows() if r["kind"] == "value" and not r["hidden"] and (r["state"] or {}).get("key") == 2]
    fit = int(lst.height() / 26)
    check("key_drag_scrolls", y1 > S["ks_y0"] + 50, "contentY %s -> %s, list %s" % (S["ks_y0"], y1, report["paint_scroll_list"]))
    check("key_drag_reaches_scrolled_rows", len(keyed) > 8, "%d values with a keyframe: %s" % (len(keyed), keyed[-4:]))
    for r in rows():
        if r["kind"] == "value" and (r["state"] or {}).get("key"):
            call("menuAction", r["id"], "clearanim")
    ids = [t["id"] for t in backend().property("tabs")]
    call("clickTab", ids[0], False)
    call("refreshNow")


def s_cap_paint():
    capture("28_paint.png")


def s_overview7():
    tl = S["tl"]
    # Nothing selected before the Timeline goes back to the first composition: with the mesh
    # layer of the step before still selected, Autograph 2027.1 crashed in that switch in
    # about half the runs (inside its own call).
    tl.setSelectedRows([])
    call("refreshNow")
    call("refreshNow")
    tl.activeComposition = S["comp"]
    tl.setSelectedRows([tl.getRow(S["c"])])
    call("refreshNow")


def s_finish():
    root = find(object_name="attributesPanelRoot")
    for child in root.findChildren(QObject):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith(("EffectPopup", "Popup")):
            QMetaObject.invokeMethod(child, "close")
    p = panel()
    if p is not None:
        p.maximized = False
    report["finished"] = True
    flush()
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(5000, s_scene), (500, s_open), (800, s_entry), (300, s_escape), (2000, s_maximize),
         (800, s_position), (300, s_dimension_mode), (300, s_modifier), (700, s_cap_position),
         (300, s_tabs), (700, s_cap_source), (300, s_blend), (700, s_cap_blend),
         (300, s_multi), (600, s_front), (700, s_cap_multi), (300, s_filter), (600, s_cap_filter),
         (200, s_toggles), (600, s_cap_no_overview), (200, s_toggles2), (600, s_cap_no_props),
         (300, s_3d), (700, s_cap_3d), (300, s_popup), (900, s_cap_popup), (300, s_popup_applied), (700, s_cap_popup_applied), (300, s_popup_gen), (900, s_cap_popup_gen),
         (300, s_composition), (700, s_cap_composition), (300, s_project_selection), (300, s_camera), (700, s_cap_camera),
         (300, s_text_generator), (700, s_cap_text), (300, s_menu), (900, s_cap_menu), (900, s_cap_owner), (300, s_tree), (900, s_cap_tree), (300, s_focus), (900, s_cap_focus), (300, s_custom_tabs), (800, s_cap_custom),
         (300, s_nested_tabs), (900, s_cap_nested), (900, s_cap_nested2),
         (300, s_layer_list), (900, s_cap_layer_list), (300, s_parenting), (900, s_cap_parenting), (300, s_dim_roundtrip1), (1200, s_dim_roundtrip2), (1200, s_dim_roundtrip3), (300, s_inherit1), (3500, s_inherit2), (4000, s_inherit2b), (900, s_inherit3), (3000, s_inherit4), (1500, s_inherit5), (3000, s_inherit6), (2500, s_parenting_done), (300, s_presets), (900, s_cap_presets),
         (300, s_color), (900, s_cap_color), (1800, s_native), (1500, s_cap_native), (300, s_tags), (900, s_tags_mouse), (900, s_cap_tags), (300, s_channels), (900, s_cap_channels), (900, s_cap_channels2), (300, s_strip), (600, s_strip2), (300, s_share), (500, s_share2), (500, s_share3), (500, s_share4), (500, s_share5), (300, s_object_tabs), (900, s_cap_object_tabs), (300, s_row_preset), (700, s_row_preset2), (900, s_cap_row_preset),
         (300, s_overview1), (1500, s_overview2), (2500, s_overview2b), (600, s_overview3), (600, s_overview4), (900, s_cap_overview), (300, s_overview5), (600, s_overview6), (600, s_overview7),
         (300, s_multi_menu), (500, s_paint_keys), (500, s_paint_tabs), (700, s_cap_paint), (500, s_paint_scroll1), (1500, s_paint_scroll2), (300, s_inputs1), (1500, s_inputs2), (900, s_inputs3), (700, s_cap_inputs), (1500, s_inputs4), (700, s_cap_inputs2), (1800, s_inputs5), (1800, s_inputs6), (2500, s_inputs7), (1800, s_cap_inputs3), (1800, s_inputs8), (700, s_cap_inputs4), (500, s_keys1), (700, s_keys2), (700, s_keys3), (700, s_keys4), (900, s_keys5), (500, s_label_split), (600, s_assets), (500, s_curve1), (1500, s_curve2), (800, s_curve3), (1000, s_curve4), (600, s_docked), (1200, s_cap_docked), (300, s_finish)]

# AG_ONLY: run only the first five steps (scene, panel), the steps whose names start with one of
# these prefixes (comma separated), and the last one
_only = [x for x in os.environ.get("AG_ONLY", "").split(",") if x]
if _only:
    STEPS = STEPS[:5] + [(d, f) for d, f in STEPS[5:-1] if any(f.__name__.startswith(x) for x in _only)] + STEPS[-1:]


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


step("test_panel.py started")
run()
