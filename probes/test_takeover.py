"""End-to-end check of replace mode (ap_takeover.py), run inside Autograph with --exe_script.

Started with AG4D_TAKEOVER=1 (tools\\test-takeover.ps1 sets it), so Autograph's own Timeline,
Inspector, Project panel and Render Manager are built with the plugin's host in them. Checks
that each host got its backend and shows the plugin's panel, that the panels work on a small
scene, that a panel flips to Autograph's own view and back (by the hub and by a real click on
the "4D" button in its tab bar), that a second Timeline gets a host and an Outliner of its own,
that the Timeline's graph button switches the hosted Outliner, that a closed panel's backend
stops and a reopened one is hosted again, and that the hosted panels' state and project data
reach the takeover's own files (AG4D_TAKEOVER_DIR, never the user's). Writes screenshots and
report.json to probes/out/takeover_test, closes the project without saving and quits.
"""
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "takeover_test")
for _old in ("report.json", "1_replaced.png", "2_timeline_classic.png", "3_all_back.png", "4_scene.png", "5_reopened.png",
             "2b_inspector_classic.png", "6_two_timelines.png", "7_inspector_classic.png",
             "8_curves_by_timeline_button.png"):
    try:
        os.remove(os.path.join(OUT, _old))
    except OSError:
        pass
os.makedirs(OUT, exist_ok=True)
STORE_DIR = os.environ.get("AG4D_TAKEOVER_DIR", "")
PROJ_DIR = os.path.join(OUT, "proj")
shutil.rmtree(PROJ_DIR, ignore_errors=True)
os.makedirs(PROJ_DIR, exist_ok=True)

KINDS = {"timeline": "outlinerRoot", "inspector": "attributesPanelRoot", "project": "sourcesRoot", "render": "renderQueueRoot"}
report = {"steps": [], "errors": [], "checks": {}}
K = []      # everything made here stays referenced
S = {}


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


def named(prefix):
    """{objectName: item} of the items whose name starts with prefix."""
    out = {}
    for it in all_items():
        try:
            n = it.objectName()
        except Exception:
            continue
        if n.startswith(prefix) and n not in out:
            out[n] = it
    return out


def capture(name):
    try:
        cap = Autograph.app.getActiveProject().screenCaptureMainWindow()
        cap.waitUntilCaptured(10.0)
        if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
            cap.writeToFile(os.path.join(OUT, name))
            step("captured " + name)
        else:
            report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))
    except Exception:
        report["errors"].append("capture %s: %s" % (name, traceback.format_exc()))


def click(item):
    win = item.window()
    pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), Qt.LeftButton, buttons, Qt.NoModifier)
        QCoreApplication.sendEvent(win, ev)


def hub():
    import ap_takeover
    return ap_takeover.hub()


def tab_button(kind):
    """The "4D" button in the tab bar above the panel of this kind."""
    want = "ag4dTabButton"
    for it in all_items():
        if it.objectName() != "ag4dTabToggle":
            continue
        host = it.property("host")
        if host is None or host.property("kind") != kind:
            continue
        stack = list(it.childItems())
        while stack:
            c = stack.pop()
            K.append(c)
            if c.objectName() == want:
                return c
            stack.extend(c.childItems())
    return None


# Opening a panel: its entry in the Panels menu is triggered (there is no API).
_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function isPanels() {
        out = "no"
        try {
            var m = button.model
            for (var i = 0; m && i < m.entries.length; ++i)
                if (("" + m.entries[i].entryID).indexOf("com.leftangle.AppLib.ProjectPanel") === 0)
                    out = "yes"
        } catch (e) { out = "ERR " + e }
    }
    function closeAbove(host) {
        out = "no tab view"
        try {
            var panelItem = host.parent ? host.parent.parent : null     // content item -> Panel item
            var view = panelItem
            for (var up = 0; view && up < 12 && ("" + view).indexOf("WorkspacePanelTabView_") !== 0; ++up)
                view = view.parent
            if (!view || !panelItem || !panelItem.panel) { out = "no tab view or panel: " + view + " " + panelItem; return }
            view.workspace.closePanel(panelItem.panel)
            out = "asked the workspace to close " + panelItem.panel.label
        } catch (e) { out = "ERR " + e }
    }
    // What the graph button in the Timeline's tab bar does: the Timeline panel of this host
    // shows its curve editor (type 1) or its bars (type 0).
    function setModule(host, type) {
        try { host.nativeRoot.compositionPanel.activeModuleType = type; out = "module type " + host.nativeRoot.compositionPanel.activeModuleType }
        catch (e) { out = "ERR " + e }
    }
    function open(prefix) {
        out = "not found"
        try {
            var m = button.model
            for (var i = 0; m && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if (prefix !== "" && ("" + e.entryID).indexOf(prefix) === 0) {
                    // a panel that can be open more than once has a sub-menu: its first
                    // entry makes a new one
                    if (typeof e.trigger !== "function" && e.entries && e.entries.length)
                        e = e.entries[0]
                    if (typeof e.trigger === "function") { e.trigger(); out = "triggered " + e.text }
                    else if (typeof e.toggle === "function") { e.toggle(); out = "toggled " + e.text }
                    else out = "ERR nothing to trigger in " + e.text
                    return
                }
            }
        } catch (e2) { out = "ERR " + e2 }
    }
}
"""


def close_panel(kind):
    """Close the native panel that hosts this kind, as its tab's close button does: the
    workspace is asked to close the panel of the tab its host sits in."""
    host = named("ag4dHost_" + kind).get("ag4dHost_" + kind)
    if host is None:
        return "no host for " + kind
    if "menu" not in S:
        open_panel("")      # makes the helper
    QMetaObject.invokeMethod(S["menu"], "closeAbove", Q_ARG("QVariant", host))
    return "close: " + str(S["menu"].property("out"))


def open_panel(entry_prefix):
    """Trigger the Panels menu entry whose id starts with entry_prefix; what happened, as text."""
    if "menu" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_MENU_HELPER), QUrl("test_takeover_menu.qml"))
        helper = comp.create()
        K.extend([comp, helper])
        for it in all_items():
            if it.metaObject().className().startswith("MenuBarButton"):
                helper.setProperty("button", it)
                QMetaObject.invokeMethod(helper, "isPanels")
                if helper.property("out") == "yes":
                    S["menu"] = helper
                    break
        if "menu" not in S:
            return "no Panels menu"
    QMetaObject.invokeMethod(S["menu"], "open", Q_ARG("QVariant", entry_prefix))
    return str(S["menu"].property("out"))


# ---------------------------------------------------------------- steps

def s_hosts():
    import ap_takeover
    check("takeover_on", ap_takeover.active(), "ap_takeover.active() after start-up")
    hosts = named("ag4dHost_")
    S["hosts"] = hosts
    # the four panels that are replaced, and the Viewer with its layout (test_viewer.py is its test)
    check("four_hosts", sorted(hosts) == sorted(["ag4dHost_" + k for k in KINDS] + ["ag4dHost_viewer"]), sorted(hosts))
    for kind, root_name in KINDS.items():
        host = hosts.get("ag4dHost_" + kind)
        if host is None:
            check("host_" + kind, False, "no host item in the native panel")
            continue
        backend = host.property("backend")
        panel = host.property("panelItem")
        ok = backend is not None and panel is not None and panel.objectName() == root_name
        check("host_" + kind, ok, "backend %r, panel %r" % (backend, panel.objectName() if panel is not None else None))
        check("replaced_" + kind, bool(host.property("replaced")), "the host covers the native panel")
        check("hub_backend_" + kind, hub().backend(kind) is backend or (hub().backend(kind) is not None and backend is not None),
              "the hub has a backend for this kind")
    # the native panels are still there, complete, under the hosts
    names = [it.metaObject().className() for it in all_items()]
    for cls in ("CompositionPanelContent", "PropertiesPanelContent", "ProjectPanelContent", "ExportPanelContent"):
        check("native_" + cls, any(n.startswith(cls) for n in names), "the native content item exists")
    panels = [(type(p).__name__, p.displayName) for p in Autograph.app.getActiveProject().getPanels()]
    check("no_own_panels_needed", not any(n in ("Outliner", "Attributes", "Sources", "Render Queue") for _t, n in panels), panels)


def s_scene():
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    comp.duration = 10.0
    made = {}
    for name in ("A", "B", "C"):
        layer = Autograph.Layer2D()
        comp.addLayer(layer, True)
        layer.setDisplayName(name)
        gen = Autograph.Effect("Autograph.ConstantGenerator")
        K.append(gen)
        layer.param("source").setGeneratorEffect(gen, 0, True)
        made[name] = layer
    op = made["A"].param("opacity")
    op.setValue(0.2, 1.0, 0, True)
    op.setValue(1.0, 3.0, 0, True)
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    K.extend([proj, comp, tl] + list(made.values()))
    S.update(proj=proj, comp=comp, tl=tl, L=made)
    step("scene built")


def s_panels_work():
    ol = hub().backend("timeline")
    ol.refreshNow()
    rows = ol.debugRows()
    names = [r.get("name") for r in rows if r.get("kind") == "layer"]
    check("outliner_lists_layers", sorted(names) == ["A", "B", "C"], names)
    sp = hub().backend("project")
    sp.refreshNow()
    srows = sp.debugRows()
    snames = [(r.get("state") or {}).get("name") for r in srows]
    check("sources_lists_composition", "Main" in snames, snames)
    # select a layer in the Outliner: the Timeline below takes it, and Attributes shows it
    uid = next(r["uid"] for r in rows if r.get("name") == "B")
    ol.select(uid, False, False)
    S["uid_b"] = uid


def s_selection():
    sel = [x.getDisplayName() for x in S["tl"].getSelectedLayers()] if hasattr(S["tl"], "getSelectedLayers") else None
    ap = hub().backend("inspector")
    ap.refreshNow()
    tree = ap.debugTree()
    text = json.dumps(tree, default=str)
    check("attributes_follows_outliner", '"B"' in text, "Timeline selection %s; tree %s" % (sel, text[:300]))
    rq = hub().backend("render")
    check("render_queue_alive", rq is not None and isinstance(rq.debugRows(), list), "debugRows of the hosted Render Queue")
    capture("1_replaced.png")


def s_scan_cost():
    """What one look through the window for native panels costs (it runs once a second)."""
    import time
    t0 = time.perf_counter()
    for _ in range(5):
        hub()._scan()
    ms = (time.perf_counter() - t0) * 1000.0 / 5
    report["scan_ms"] = round(ms, 2)
    # 9 to 11 ms on a quiet machine, 25 ms right after a restart; the walk it replaced took 129 ms
    check("scan_is_cheap", ms < 50.0, "%.1f ms per scan, with %d items in the window" % (ms, len(all_items())))
    check("scan_adds_no_second_host", len(named("ag4dHost_")) == len(KINDS) + 1, sorted(named("ag4dHost_")))     # + the Viewer's


def s_classic():
    hub().setClassic("timeline", True)


def s_classic_check():
    host = S["hosts"]["ag4dHost_timeline"]
    check("timeline_classic", host.property("classic") is True and not host.property("replaced"), "after setClassic(True)")
    capture("2_timeline_classic.png")
    hub().setClassic("timeline", False)
    # the "4D" button in each tab bar: one per group of panels, for the panel in front
    seen = {}
    for kind in ("timeline", "inspector", "project"):
        cell = tab_button(kind)
        host = S["hosts"]["ag4dHost_" + kind]
        seen[kind] = (cell is not None and cell.isVisible(), bool(host.property("tabToggle")),
                      bool(cell.property("on")) if cell is not None else None)
    check("tab_buttons", all(a and b and on for a, b, on in seen.values()),
          "kind: (button in the tab bar, host knows it, button is on) %s" % seen)
    corner = named("ag4dFlip_inspector").get("ag4dFlip_inspector")
    check("corner_switch_hidden", corner is not None and not corner.isVisible(), "the corner switch gives way to the tab bar's")
    # a real click on the Inspector's "4D" button
    cell = tab_button("inspector")
    if cell is None:
        check("flip_click", False, "no 4D button in the Inspector's tab bar")
    else:
        click(cell)


def s_flip_check():
    host = S["hosts"]["ag4dHost_inspector"]
    cell = tab_button("inspector")
    check("flip_click", host.property("classic") is True and cell is not None and cell.isVisible() and not cell.property("on"),
          "after a click on its 4D button the Inspector shows Autograph's view and the button is off")
    capture("2b_inspector_classic.png")
    if cell is not None:
        click(cell)


def s_back_check():
    for kind in KINDS:
        host = S["hosts"]["ag4dHost_" + kind]
        check("back_" + kind, bool(host.property("replaced")), "replaced again")
    capture("3_all_back.png")


def s_store():
    """State and project data of hosted panels go to the takeover's own files."""
    if not STORE_DIR:
        check("store_dir", False, "AG4D_TAKEOVER_DIR is not set")
        return
    ol = hub().backend("timeline")
    ol.setSectionWidth("settings", 222)
    path = os.path.join(PROJ_DIR, "takeover_test.agp")
    S["path"] = path
    try:
        S["proj"].save(path, False)
    except Exception:
        report["errors"].append("project save: " + traceback.format_exc())
    rq = hub().backend("render")
    try:
        rq.addFolder()
    except Exception:
        report["errors"].append("render queue addFolder: " + traceback.format_exc())


def s_store_check():
    import ap_takeover
    st = ap_takeover.store()
    try:
        with open(st.settings_file, encoding="utf-8") as f:
            settings = json.load(f)
    except Exception as e:
        settings = {"error": repr(e)}
    state = (settings.get("state") or {}).get("timeline")
    check("state_written", isinstance(state, dict) and "222" in json.dumps(state), json.dumps(settings)[:400])
    try:
        with open(st.projects_file, encoding="utf-8") as f:
            projects = json.load(f)
    except Exception as e:
        projects = {"error": repr(e)}
    key = os.path.normcase(os.path.normpath(S.get("path", "")))
    per = projects.get(key) or {}
    check("project_data_written", "render" in per, "keys %s, kinds %s" % (list(projects)[:3], list(per)))
    capture("4_scene.png")


def s_second_timeline():
    """A second Timeline panel: its own host, backend and "4D" button."""
    S["first_ol"] = hub().backend("timeline")
    step("Panels menu: " + open_panel("com.leftangle.AppLib.CompositionPanel"))


def s_second_check():
    pairs = hub().hosted("timeline")
    names = sorted(str(p.displayName) for p in S["proj"].getPanels() if isinstance(p, Autograph.TimelinePanel))
    check("second_timeline_hosted", len(pairs) == 2 and pairs[0][0] is S["first_ol"] and pairs[1][0] is not pairs[0][0],
          "%d Outliner backend(s) for the Timelines %s" % (len(pairs), names))
    if len(pairs) < 2:
        return
    first, second = pairs[0][0], pairs[1][0]
    S["second_host"] = pairs[1][1]
    K.extend([first, second, pairs[0][1], pairs[1][1]])
    proj = S["proj"]
    got = []
    for b in (first, second):
        b._tl_first = None      # look the Timeline up now, not at the next slow poll
        tl = b._first_timeline(proj)
        K.append(tl)
        got.append(str(tl.displayName) if tl is not None else None)
    check("each_outliner_has_its_timeline", len(set(got)) == 2 and None not in got and sorted(got) == names,
          "the Timelines the two Outliners work through: %s (all Timelines: %s)" % (got, names))
    check("second_timeline_item_is_its_own", second._bound_item is not None and first._bound_item is not None
          and second._bound_item is not first._bound_item, "each backend is bound to its own Timeline item")
    # one panel flips without the other
    pairs[1][1].setProperty("classic", True)
    check("flip_is_per_panel", bool(pairs[1][1].property("classic")) and not bool(pairs[0][1].property("classic")),
          "the second Timeline shows Autograph's view, the first still the Outliner")
    pairs[1][1].setProperty("classic", False)
    capture("6_two_timelines.png")


def s_inspector_button():
    """The button of a value Attributes cannot edit: the value is selected in the Timeline and
    the Inspector flips to Autograph's own view."""
    ap = hub().backend("inspector")
    ap.refreshNow()
    rows = [r for r in ap.debugRows() if r.get("kind") == "value" and not r.get("hidden")]
    S["insp_host"] = named("ag4dHost_inspector").get("ag4dHost_inspector")
    if not rows or S["insp_host"] is None:
        check("inspector_button", False, "no value row (%d) or no host" % len(rows))
        return
    S["insp_row"] = rows[0]
    ap.editInInspector(rows[0]["id"])


def s_inspector_check():
    host = S.get("insp_host")
    if host is None:
        return
    sel = []
    try:
        sel = [type(r).__name__ for r in S["tl"].getSelectedRows()]
    except Exception as e:
        sel = [repr(e)]
    check("inspector_button", bool(host.property("classic")) and len(sel) == 1,
          "row %r: the Inspector shows Autograph's view (%s), rows selected in the Timeline: %s" % (
              S["insp_row"].get("label"), host.property("classic"), sel))
    capture("7_inspector_classic.png")
    host.setProperty("classic", False)


def s_graph_button():
    """The Timeline's own graph button (its panel goes into curve mode): the Outliner inside
    it shows the curve editor, and the bars again when the Timeline goes back."""
    if "menu" not in S:
        open_panel("")
    S["tl_host"] = named("ag4dHost_timeline").get("ag4dHost_timeline")
    S["ol_curve_before"] = bool(hub().backend("timeline").property("curveMode"))
    QMetaObject.invokeMethod(S["menu"], "setModule", Q_ARG("QVariant", S["tl_host"]), Q_ARG("QVariant", 1))
    step("graph button: " + str(S["menu"].property("out")))


def s_graph_check():
    on = bool(hub().backend("timeline").property("curveMode"))
    check("timeline_graph_button_switches_outliner", on and not S["ol_curve_before"],
          "Outliner curve mode before %s, after the Timeline went into curve mode %s" % (S["ol_curve_before"], on))
    capture("8_curves_by_timeline_button.png")
    QMetaObject.invokeMethod(S["menu"], "setModule", Q_ARG("QVariant", S["tl_host"]), Q_ARG("QVariant", 0))


def s_graph_back_check():
    check("timeline_graph_button_back", not bool(hub().backend("timeline").property("curveMode")),
          "the Outliner shows its bars again when the Timeline leaves curve mode")
    panel = S["tl_host"].property("panelItem")
    graph = None
    stack = [panel] if panel is not None else []
    while stack and graph is None:
        it = stack.pop()
        K.append(it)
        if it.objectName() == "olCurves":
            graph = it
        else:
            stack.extend(it.childItems())
    check("outliner_graph_button_left_out", graph is not None and not graph.isVisible(),
          "the Outliner's own graph button is hidden inside the Timeline panel")


def s_close_panel():
    """The user closes the Project panel: its hosted Sources backend must stop."""
    S["sources_before"] = hub().backend("project")
    step(close_panel("project"))


def s_after_close():
    """Autograph does not always close a panel when asked (seen with the Maxon Studio panel in
    the layout): ask again while the panel is still there."""
    panels = [p.displayName for p in Autograph.app.getActiveProject().getPanels()]
    report.setdefault("after_close", []).append(panels)
    if "Project" in panels:
        step("still open, asking again: " + close_panel("project"))


def s_closed_check():
    panels = [p.displayName for p in Autograph.app.getActiveProject().getPanels()]
    if "Project" in panels:
        check("closed_panel_backend_stopped", False,
              "Autograph did not close the Project panel after four requests (its own doing: nothing to stop): %s" % panels)
    else:
        check("closed_panel_backend_stopped", hub().backend("project") is None and S["sources_before"] is not None,
              "the hub's Sources backend after the Project panel was closed: %r" % hub().backend("project"))
    step("Panels menu: " + open_panel("com.leftangle.AppLib.ProjectPanel"))


def s_reopened_check():
    new = hub().backend("project")
    host = named("ag4dHost_project").get("ag4dHost_project")
    check("reopened_panel_hosted", new is not None and new is not S["sources_before"] and host is not None
          and bool(host.property("replaced")), "backend %r, host %r" % (new, host))
    if new is not None:
        new.refreshNow()
        snames = [(r.get("state") or {}).get("name") for r in new.debugRows()]
        check("reopened_panel_works", "Main" in snames, snames)
    capture("5_reopened.png")


def _sources():
    sp = hub().backend("project")
    sp.refreshNow()
    return sp


def _source_names(sp):
    return [(r.get("state") or {}).get("name") for r in sp.debugRows()]


def _stored_projects():
    import ap_takeover
    try:
        with open(ap_takeover.store().projects_file, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        return {"error": repr(e)}


def _path_key(path):
    return os.path.normcase(os.path.normpath(path))


def s_new1():
    """File > New in replace mode (Project.close: the project is empty again). What the Sources
    panel kept for the closed project, its own order of the items, must not come along: the
    items of the next project have the same unique names."""
    for name in ("N1", "N2"):
        comp = S["proj"].createComposition(None, True)
        comp.setDisplayName(name)
        K.append(comp)


def s_new2():
    sp = _sources()
    names = _source_names(sp)
    uid = {(r.get("state") or {}).get("name"): r["uid"] for r in sp.debugRows()}
    sp.dropItems(uid.get("N2", -1), uid.get(names[0], -1), "before")      # the newest item to the top
    sp.refreshNow()
    S["order_a"] = _source_names(sp)
    check("sources_own_order", S["order_a"][:1] == ["N2"] and S["order_a"] != names, "%s -> %s" % (names, S["order_a"]))
    S["proj"].save(S["path"], False)


def s_new3():
    per = _stored_projects().get(_path_key(S["path"])) or {}
    S["stored_a"] = (per.get("project") or {}).get("order")
    check("order_stored", bool(S["stored_a"]), str(per.get("project")))
    S["proj"].close(False)


def s_new4():
    sp = _sources()
    check("new_project_forgets_order", sp.save_project().get("order") == {} and hub()._project_key == "",
          "order %s, key %r" % (sp.save_project().get("order"), hub()._project_key))
    for name in ("X1", "X2", "X3"):
        comp = Autograph.app.getActiveProject().createComposition(None, True)
        comp.setDisplayName(name)
        K.append(comp)


def s_new5():
    sp = _sources()
    check("new_project_own_order", _source_names(sp) == ["X1", "X2", "X3"], str(_source_names(sp)))
    S["path_b"] = os.path.join(PROJ_DIR, "takeover_new.agp")
    Autograph.app.getActiveProject().save(S["path_b"], False)


def s_new6():
    stored = _stored_projects()
    a = ((stored.get(_path_key(S["path"])) or {}).get("project") or {}).get("order")
    b = ((stored.get(_path_key(S["path_b"])) or {}).get("project") or {}).get("order")
    check("old_project_data_kept", a == S["stored_a"], "%s (was %s)" % (a, S["stored_a"]))
    check("new_project_data_clean", b is not None and b != S["stored_a"] and not any(b.values()), "stored for the new project: %s" % b)
    proj = Autograph.app.getActiveProject()
    proj.close(False)
    proj.open(S["path"])


def s_new7():
    sp = _sources()
    check("reopened_project_order", _source_names(sp) == S["order_a"], "%s (was %s)" % (_source_names(sp), S["order_a"]))
    check("load_announced", hub()._loading is False and hub()._project_key == _path_key(S["path"]),
          "loading %s, key %r" % (hub()._loading, hub()._project_key))


STEPS = [(s_hosts, 6000), (s_scene, 500), (s_panels_work, 1500), (s_selection, 1200), (s_scan_cost, 300), (s_classic, 300),
         (s_classic_check, 700), (s_flip_check, 700), (s_back_check, 700), (s_store, 300), (s_store_check, 5000),
         (s_second_timeline, 300), (s_second_check, 3500), (s_inspector_button, 500), (s_inspector_check, 1200),
         (s_graph_button, 500), (s_graph_check, 1500), (s_graph_back_check, 1500),
         (s_close_panel, 300), (s_after_close, 1500), (s_after_close, 1500), (s_after_close, 1500), (s_closed_check, 3000), (s_reopened_check, 3000),
         (s_new1, 500), (s_new2, 1500), (s_new3, 3500), (s_new4, 2500), (s_new5, 2500), (s_new6, 3500), (s_new7, 5000)]


SKIP = [x for x in os.environ.get("AG_SKIP", "").split(",") if x]     # steps to leave out (to find which one matters)


def run(i=0):
    if i >= len(STEPS):
        finish()
        return
    fn, _delay = STEPS[i]
    try:
        if fn.__name__ in SKIP:
            step("skipped " + fn.__name__)
        else:
            fn()
            step(fn.__name__)
    except Exception:
        report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
        flush()
    nxt = STEPS[i + 1][1] if i + 1 < len(STEPS) else 300
    QTimer.singleShot(nxt, lambda: run(i + 1))


def finish():
    try:
        Autograph.app.getActiveProject().close(False)
    except Exception as e:
        report["errors"].append("close: %r" % e)
    report["finished"] = True
    flush()
    QTimer.singleShot(1000, QCoreApplication.quit)


QTimer.singleShot(STEPS[0][1], run)
