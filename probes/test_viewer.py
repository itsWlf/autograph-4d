"""End-to-end check of the viewer layout (plus edition: vw_backend.py, qml/takeover/ViewerHost.qml),
run inside Autograph with --exe_script.

Started with AG4D_TAKEOVER=viewer (tools\\test-viewer.ps1 sets it), so only Autograph's own
Viewer gets a host. Checks that the two bars are in the Viewer's column and the native bars are
folded, that Autograph's controls sit where the layout puts them and still work under a real
(synthetic) click, that the tool settings row and the options card open and close, that the 3D
view swaps the controls it should, that the "4D" button puts every control back in the row and
the place it came from, that the layout comes back after that, and that its state reaches the
takeover's own file (AG4D_TAKEOVER_DIR, never the user's). Writes screenshots and report.json
to probes/out/viewer_test, closes the project without saving and quits.

AG_UNTIL=<step name> stops after that step (AG_UNTIL=s_start: no layer is made, so the exit
code tells whether the layout itself lets Autograph quit cleanly).
"""
import json
import os
import re
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "viewer_test")
os.makedirs(OUT, exist_ok=True)
for _old in os.listdir(OUT):
    if _old == "report.json" or _old.endswith(".png"):
        try:
            os.remove(os.path.join(OUT, _old))
        except OSError:
            pass
STORE_DIR = os.environ.get("AG4D_TAKEOVER_DIR", "")
N = "__ViewerPanelContent_"
report = {"steps": [], "errors": [], "checks": {}}
K = []      # everything made here stays referenced
S = {}

# What the native rows hold in Autograph 2027.1.0, in their order: the object name of a child,
# or its QML type where it has none. The layout has to give every row back like this.
ROWS = {
    "top": [N + "channelsComboBox", "PostProcessingContainer", N + "displayColorspaceComboBox", "QQuickItem",
            "ViewerSwipeWidgetOptionsContainer", "_upstreamCompPopupButton", "_downstreamCompPopupButton", "QQuickItem",
            "_FreezeViewportButton", N + "createSnapshotTestConfigButton", "ToolPopupButton", N + "frame3DScene",
            N + "exportScene", N + "lookAt3DScene", N + "comp3DSelector", N + "renderDelegateSelector",
            N + "aovOverrideSelector", "ZoomContainer", "CameraSettings"],
    "bottom": ["ToolPopupButton", "Control", "QQuickItem", N + "timelineComboBox", "QQuickItem", "QQuickRowLayout",
               "QQuickItem", N + "fpsText", "QQuickItem", "QQuickRowLayout"],
    "time": [N + "toggleMiniTimelineButton", N + "timecodeInput", "QQuickRowLayout"],
    "playback": [N + "fastBackwardButton", N + "oneStepBackwardButton", N + "playBackwardButton",
                 N + "playForwardButton", N + "oneStepForwardButton", N + "fastForwardButton"],
    "zoom": ["QQuickRowLayout", N + "toggleFitToFormatLocked", N + "resetZoomButton"],
}

_QML = b"""
import QtQuick
QtObject {
    property string out: ""
    // Triggers the entry of a menu-bar menu whose id starts with `prefix`. A panel that can be
    // open more than once has a sub-menu there: its first entry makes a new one.
    function openPanel(button, prefix) {
        out = "not found"
        try {
            var m = button.model
            for (var i = 0; m && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if (("" + e.entryID).indexOf(prefix) !== 0)
                    continue
                if (typeof e.trigger !== "function" && e.entries && e.entries.length)
                    e = e.entries[0]
                if (typeof e.trigger === "function") { e.trigger(); out = "triggered " + e.text }
                else if (typeof e.toggle === "function") { e.toggle(); out = "toggled " + e.text }
                else out = "nothing to trigger in " + e.text
                return
            }
        } catch (err) { out = "ERR " + err }
    }
    function hasEntry(button, prefix) {
        out = "no"
        try {
            var m = button.model
            for (var i = 0; m && i < m.entries.length; ++i)
                if (("" + m.entries[i].entryID).indexOf(prefix) === 0)
                    out = "yes"
        } catch (err) { out = "ERR " + err }
    }
    function get(o, path) {
        try {
            var v = o
            var parts = path.split(".")
            for (var i = 0; i < parts.length; ++i) v = v[parts[i]]
            out = "" + v
        } catch (e) { out = "ERR " + e }
    }
    function set(o, path, value) {
        try {
            var v = o
            var parts = path.split(".")
            for (var i = 0; i < parts.length - 1; ++i) v = v[parts[i]]
            v[parts[parts.length - 1]] = value
            out = "" + v[parts[parts.length - 1]]
        } catch (e) { out = "ERR " + e }
    }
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


def helper():
    if "helper" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_QML), QUrl("test_viewer_helper.qml"))
        S["helper"] = comp.create()
        K.extend([comp, S["helper"]])
        if S["helper"] is None:
            raise RuntimeError(comp.errorString())
    return S["helper"]


def get(obj, path):
    """A property of a QML object as text ("viewerPanel.showViewerUI"): some of Autograph's
    types cannot be read from Python."""
    QMetaObject.invokeMethod(helper(), "get", Q_ARG("QVariant", obj), Q_ARG("QVariant", path))
    return str(helper().property("out"))


def put(obj, path, value):
    QMetaObject.invokeMethod(helper(), "set", Q_ARG("QVariant", obj), Q_ARG("QVariant", path), Q_ARG("QVariant", value))
    return str(helper().property("out"))


def tree(root):
    out = []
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


def all_items():
    out = []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        if root is not None:
            out.extend(tree(root))
    return out


def find(name, root=None):
    return next((it for it in (tree(root) if root is not None else all_items()) if it.objectName() == name), None)


def kind_of(item):
    """What ROWS calls an item: its object name, or its QML type without the generated tail."""
    return item.objectName() or re.sub(r"_QML(TYPE)?_\d+.*$", "", item.metaObject().className())


def under(item, ancestor):
    while item is not None:
        if item is ancestor or item == ancestor:
            return True
        item = item.parentItem()
    return False


def scene_x(item):
    return item.mapToScene(QPointF(0, 0)).x()


def shown(item):
    return item is not None and item.isVisible() and item.width() > 0 and item.height() > 0


def click(item):
    win = item.window()
    pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), Qt.LeftButton, buttons, Qt.NoModifier)
        QCoreApplication.sendEvent(win, ev)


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


def hub():
    import ap_takeover
    return ap_takeover.hub()


def part(name):
    """A control of the Viewer by its object name, wherever it is drawn now."""
    return find(name, S["content"])


def rows():
    """The native rows by the names ROWS uses, looked up while Autograph's own arrangement
    shows: each is the parent of a control that belongs in it (for the top row one that the
    layout never moves)."""
    content = S["content"]
    zoom = next((it for it in tree(content) if it.metaObject().className().startswith("ZoomContainer")), None)
    anchors = {"top": N + "createSnapshotTestConfigButton", "bottom": N + "timelineComboBox",
               "time": N + "timecodeInput", "playback": N + "playForwardButton"}
    got = {"zoom": zoom} if zoom is not None else {}
    for name, anchor in anchors.items():
        item = part(anchor)
        if item is not None and item.parentItem() is not None:
            got[name] = item.parentItem()
    K.extend(got.values())
    return got


def back(item):
    """The colour of a bar's background, "#rrggbb"."""
    rect = item.property("background") if item is not None else None
    K.append(rect)
    return rect.property("color").name() if rect is not None else None


def timecode(viewer):
    t = viewer.currentTime
    return (t.hour, t.minute, t.second, t.frame)


# ---------------------------------------------------------------- steps

def s_start():
    import ap_takeover
    check("takeover_on", ap_takeover.active(), "ap_takeover.active() after start-up")
    hosts = sorted(it.objectName() for it in all_items() if it.objectName().startswith("ag4dHost_"))
    check("only_the_viewer_is_hosted", hosts == ["ag4dHost_viewer"], hosts)
    host = find("ag4dHost_viewer")
    S["host"] = host
    if host is None:
        raise RuntimeError("no viewer host")
    content = host.parentItem()
    S["content"] = content
    K.extend([host, content])
    check("host_in_the_viewer", content.metaObject().className().startswith("ViewerPanelContent"), content.metaObject().className())
    check("host_has_backend", host.property("backend") is not None and hub().backend("viewer") is not None,
          "backend %r, failure %r" % (host.property("backend"), host.property("failure")))
    check("layout_ready", bool(host.property("ready")) and bool(host.property("arranged")) and not host.property("failure"),
          "ready %s arranged %s failure %r" % (host.property("ready"), host.property("arranged"), host.property("failure")))
    column = content.property("contentItem")
    kids = column.childItems()
    K.extend([column] + kids)
    S["column"] = column
    S["top"], S["bottom"] = find("ag4dViewerTop", column), find("ag4dViewerBottom", column)
    check("top_bar_first", kids and kids[0] is not None and kids[0].objectName() == "ag4dViewerTop", [kind_of(k) for k in kids])
    check("bottom_bar_last", kids and kids[-1].objectName() == "ag4dViewerBottom", [kind_of(k) for k in kids])
    natives = {kind_of(k): k for k in kids}
    S["native_top"] = natives.get("VisualizationHorizontalLayout")
    S["native_tools"] = natives.get("_ViewerActiveToolHorizontalLayout")
    S["native_bottom"] = natives.get("ViewerPlaybackHorizontalLayout")
    heights = [round(S[n].height()) if S[n] is not None else None for n in ("native_top", "native_tools", "native_bottom")]
    # the tools (their settings row, their buttons at the left) show until the fold button hides them
    check("native_bars_folded", heights[0] == 0 and heights[2] == 0 and heights[1] > 10,
          "heights of Autograph's display, tool settings and playback bars: %s" % heights)
    check("own_bars_shown", shown(S["top"]) and shown(S["bottom"]),
          "top %sx%s bottom %sx%s" % (S["top"].width(), S["top"].height(), S["bottom"].width(), S["bottom"].height()))
    tools = find("_ViewerVerticalToolBar", content)
    check("tool_bar_stays_left", shown(tools) and scene_x(tools) <= scene_x(S["top"]) + 1, "the Viewer's tools at the left edge")
    check("tab_bar_button", tab_button() is not None and bool(host.property("tabToggle")), "the 4D button in the Viewer's tab bar")
    # every bar of the Viewer in the dark of the plugin's panels; Autograph's own grey is lighter
    S["tool_bar"] = tools
    dark = host.property("barColor").name()
    colours = [back(S["top"]), back(S["bottom"]), back(S["native_tools"]), back(tools)]
    check("bars_are_dark", colours == [dark] * 4 and back(S["native_top"]) != dark,
          "top, bottom, tool settings row, tools at the left: %s; the layout's dark %s; Autograph's toolbars %s" % (colours, dark, back(S["native_top"])))


def s_scene():
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    comp.duration = 10.0
    layer = Autograph.Layer2D()
    comp.addLayer(layer, True)
    layer.setDisplayName("Plate")
    gen = Autograph.Effect("Autograph.ConstantGenerator")
    layer.param("source").setGeneratorEffect(gen, 0, True)
    # a 3D layer, so that the Viewer can show the composition in 3D
    solid = Autograph.Layer2D()
    comp.addLayer(solid, True)
    solid.setDisplayName("Solid 3D")
    gen2 = Autograph.Effect("Autograph.ConstantGenerator")
    solid.param("source").setGeneratorEffect(gen2, 0, True)
    solid.param("enable3D").setValue(True, Autograph.KeyFrame.InvalidTime, 0, True)
    camera = Autograph.CameraLayer()
    comp.addLayer(camera, True)
    camera.setDisplayName("Camera")
    K.append(camera)
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    viewer = proj.getLastFocusedViewerPanel()
    K.extend([proj, comp, layer, gen, solid, gen2, tl, viewer])
    S.update(proj=proj, comp=comp, viewer=viewer, tl=tl)


def s_places():
    """Every control sits in the bar the layout gives it, in the order of the design."""
    top, bottom, host = S["top"], S["bottom"], S["host"]
    card = find("ag4dViewerOptions", host)
    S["card"] = card
    in_top = [N + "comp3DSelector", N + "zoomSpinBox", N + "resetZoomButton", N + "toggleFitToFormatLocked"]
    in_bottom = [N + "timelineComboBox", N + "toggleMiniTimelineButton", N + "timecodeInput", N + "fastBackwardButton",
                 N + "oneStepBackwardButton", N + "playBackwardButton", N + "playForwardButton", N + "oneStepForwardButton",
                 N + "fastForwardButton", N + "fpsText", N + "formatsComboBox"]
    in_card = [N + "channelsComboBox", N + "displayColorspaceComboBox", "_upstreamCompPopupButton", "_downstreamCompPopupButton",
               "_FreezeViewportButton"]
    wrong = [n for n in in_top if not under(part(n), top)] + [n for n in in_bottom if not under(part(n), bottom)] \
        + [n for n in in_card if not under(part(n), card)]
    check("controls_in_their_bars", not wrong, "not where the layout puts them: %s" % wrong)
    hidden = [n for n in in_top + in_bottom if not shown(part(n))]
    check("controls_shown", not hidden, "in a bar but not shown: %s" % hidden)
    xs = [scene_x(part(n)) for n in in_bottom]
    check("bottom_bar_order", xs == sorted(xs), "left edges of timeline, clock, time, six playback buttons, fps, format: %s" % [round(x) for x in xs])
    tools = find("ag4dViewerTools", top)
    options = find("ag4dViewerOptionsButton", bottom)
    S["tools_button"], S["options_button"] = tools, options
    wipe = next((it for it in tree(top) if kind_of(it) == "ViewerSwipeWidgetOptionsContainer"), None)
    S["wipe"] = wipe
    order = [tools, part(N + "comp3DSelector"), wipe, part(N + "zoomSpinBox"), part(N + "resetZoomButton"), part(N + "toggleFitToFormatLocked")]
    xs = [scene_x(it) if it is not None else -1 for it in order]
    check("top_bar_order", None not in order and xs == sorted(xs),
          "left edges of tool settings button, 2D / 3D, sources, zoom, 100 %%, fit: %s" % [round(x) for x in xs])
    if wipe is not None:
        middle = scene_x(wipe) + wipe.width() / 2
        centre = scene_x(top) + top.width() / 2
        left_end = scene_x(part(N + "comp3DSelector")) + part(N + "comp3DSelector").width()
        right_start = scene_x(part(N + "zoomSpinBox"))
        room = (right_start - left_end) >= wipe.width() + 2 * abs(centre - (left_end + right_start) / 2)
        check("sources_centred", abs(middle - centre) <= 2 or not room,
              "middle of the source controls %.0f, of the bar %.0f (room to centre: %s)" % (middle, centre, room))
    # the two fold buttons do not scroll away with the controls when the Viewer is narrow
    right = scene_x(bottom) + bottom.width()
    check("options_button_right_end", options is not None and right - 40 * options.width() / 16 <= scene_x(options) <= right - options.width(),
          "the options button at %.0f, the bar ends at %.0f" % (scene_x(options) if options is not None else -1, right))
    check("tools_button_left_end", tools is not None and scene_x(top) <= scene_x(tools) <= scene_x(top) + 2 * tools.width(),
          "the tool settings button at %.0f, the bar starts at %.0f" % (scene_x(tools) if tools is not None else -1, scene_x(top)))
    check("options_closed", card is not None and not card.isVisible(), "the options card is closed at the start")
    # what ends a bar reaches its edge: the fit button at the right, the Timeline choice at the left
    fit, timeline = part(N + "toggleFitToFormatLocked"), part(N + "timelineComboBox")
    gaps = (scene_x(top) + top.width() - scene_x(fit) - fit.width(), scene_x(timeline) - scene_x(bottom))
    check("ends_reach_the_edges", 0 <= gaps[0] <= 12 and 0 <= gaps[1] <= 12,
          "room right of the fit button %.1f, left of the Timeline choice %.1f" % gaps)
    capture("1_layout.png")


def s_play():
    viewer = S["viewer"]
    S["t0"] = timecode(viewer)
    check("not_playing_at_start", not viewer.isDuringPlayback(), "playback before the click")
    click(part(N + "playForwardButton"))


def s_play_check():
    viewer = S["viewer"]
    check("play_button_plays", viewer.isDuringPlayback(), "isDuringPlayback after a click on the moved play button")
    capture("2_playing.png")
    click(part(N + "playForwardButton"))


def s_play_back():
    viewer = S["viewer"]
    check("play_button_stops", not viewer.isDuringPlayback() and timecode(viewer) != S["t0"],
          "playing %s, time %s (was %s)" % (viewer.isDuringPlayback(), timecode(viewer), S["t0"]))
    S["t1"] = timecode(viewer)
    click(part(N + "playBackwardButton"))


def s_play_back_check():
    viewer = S["viewer"]
    check("backward_button_plays", viewer.isDuringPlayback(), "isDuringPlayback after a click on the play-backwards button")
    viewer.stopPlayback()


def s_step():
    viewer = S["viewer"]
    # playback loops, so going back from near the start ends near the end
    check("backward_went_back", timecode(viewer) != S["t1"], "time %s after playing backwards from %s" % (timecode(viewer), S["t1"]))
    click(part(N + "fastBackwardButton"))


def s_step_check():
    viewer = S["viewer"]
    check("first_frame_button", timecode(viewer) == (0, 0, 0, 0), "time %s after the first-frame button" % (timecode(viewer),))
    click(part(N + "oneStepForwardButton"))


def s_tools():
    viewer = S["viewer"]
    check("step_button", timecode(viewer) == (0, 0, 0, 1), "time %s after one step forward" % (timecode(viewer),))
    click(S["tools_button"])


def s_tools_check():
    """The fold button hides the tools: the column of tool buttons and the settings row."""
    backend = hub().backend("viewer")
    sizes = (round(S["native_tools"].height()), round(S["tool_bar"].width()))
    check("tools_fold_away", not backend.toolsOpen and sizes == (0, 0),
          "toolsOpen %s, height of the tool settings row and width of the tool buttons: %s" % (backend.toolsOpen, sizes))
    capture("3_tools_hidden.png")
    click(S["tools_button"])


def s_tools_back():
    backend = hub().backend("viewer")
    sizes = (round(S["native_tools"].height()), round(S["tool_bar"].width()))
    check("tools_show_again", backend.toolsOpen and sizes[0] > 10 and sizes[1] >= 20,
          "toolsOpen %s, height of the tool settings row and width of the tool buttons: %s" % (backend.toolsOpen, sizes))
    kids = S["column"].childItems()
    K.extend(kids)
    check("tools_row_below_top_bar", [kind_of(k) for k in kids][:3] == ["ag4dViewerTop", "VisualizationHorizontalLayout", "_ViewerActiveToolHorizontalLayout"],
          [kind_of(k) for k in kids])
    capture("3_tool_settings.png")


def s_options():
    click(S["options_button"])


def s_options_check():
    card, host = S["card"], S["host"]
    check("options_open", bool(host.property("optionsOpen")) and shown(card), "optionsOpen %s, card shown %s" % (host.property("optionsOpen"), shown(card)))
    inside = [N + "channelsComboBox", "_FreezeViewportButton"]
    check("options_controls_shown", all(shown(part(n)) for n in inside), [(n, shown(part(n))) for n in inside])
    check("card_inside_the_viewer", card.y() >= S["top"].height() and card.y() + card.height() <= S["bottom"].y() + 1
          and card.x() >= 0, "card at %.0f,%.0f %.0fx%.0f" % (card.x(), card.y(), card.width(), card.height()))
    capture("4_options.png")
    box = find("ag4dViewerTree", card)
    S["tree_before"] = get(S["content"], "viewerPanel.showOverviewTree")
    click(box)


def s_options_close():
    now = get(S["content"], "viewerPanel.showOverviewTree")
    check("option_checkbox_works", S["tree_before"] == "false" and now == "true", "composition tree shown: %s -> %s" % (S["tree_before"], now))
    put(S["content"], "viewerPanel.showOverviewTree", False)
    # a press on the picture, beside the card
    middle = S["column"].childItems()[3]
    K.append(middle)
    win = middle.window()
    pos = middle.mapToScene(QPointF(middle.width() * 0.3, middle.height() * 0.3))
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        QCoreApplication.sendEvent(win, QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), Qt.LeftButton, buttons, Qt.NoModifier))


def s_3d():
    check("press_beside_closes_options", not S["host"].property("optionsOpen") and not S["card"].isVisible(),
          "optionsOpen %s after a press on the picture" % S["host"].property("optionsOpen"))
    viewer = S["viewer"]
    took = viewer.setViewMode("3D")
    check("view_3d_accepted", took, "setViewMode('3D') %s, is3DEnabled %s, main source %r" % (took, viewer.is3DEnabled, viewer.mainSource))


def s_3d_check():
    host = S["host"]
    check("layout_knows_3d", bool(host.property("is3D")), "is3D %s, view mode %s" % (host.property("is3D"), S["viewer"].getViewMode()))
    gone = [N + "zoomSpinBox", N + "resetZoomButton", N + "toggleFitToFormatLocked", N + "formatsComboBox"]
    there = [N + "renderDelegateSelector", N + "frame3DScene", N + "lookAt3DScene", N + "comp3DSelector"]
    check("3d_hides_the_2d_controls", not any(shown(part(n)) for n in gone), [(n, shown(part(n))) for n in gone])
    check("3d_shows_its_controls", all(shown(part(n)) and under(part(n), S["top"]) for n in there), [(n, shown(part(n))) for n in there])
    capture("5_3d.png")
    S["viewer"].setViewMode("2D")


def s_classic():
    check("back_in_2d", shown(part(N + "zoomSpinBox")) and not shown(part(N + "renderDelegateSelector")), "the zoom is back, the 3D controls are gone")
    button = tab_button()
    if button is None:
        raise RuntimeError("no 4D button above the Viewer")
    click(button)


def s_classic_check():
    host = S["host"]
    check("button_flips_to_autograph", bool(host.property("classic")) and not host.property("arranged"),
          "classic %s arranged %s" % (host.property("classic"), host.property("arranged")))
    check("own_bars_hidden", not S["top"].isVisible() and not S["bottom"].isVisible(), "the layout's two bars are hidden")
    heights = [round(S[n].height()) for n in ("native_top", "native_tools", "native_bottom")]
    check("native_bars_unfolded", all(h > 10 for h in heights), "heights of Autograph's three bars: %s" % heights)
    found = rows()
    nested = len(found) == len(ROWS) and under(found["time"], found["bottom"]) and under(found["playback"], found["time"]) \
        and under(found["zoom"], found["top"]) and under(found["top"], S["native_top"]) and under(found["bottom"], S["native_bottom"])
    check("native_rows_found", nested, "rows %s; each inside the one it belongs to: %s" % (sorted(found), nested))
    wrong = {}
    for name, want in ROWS.items():
        row = found.get(name)
        got = [kind_of(c) for c in row.childItems()] if row is not None else None
        if got != want:
            wrong[name] = got
    check("controls_back_in_their_order", not wrong, "rows that differ from Autograph's own order: %s" % wrong)
    names = [N + "playForwardButton", N + "comp3DSelector", N + "zoomSpinBox", N + "channelsComboBox", N + "timelineComboBox"]
    check("controls_shown_in_autograph_bars", all(shown(part(n)) for n in names) and not any(under(part(n), host) for n in names),
          [(n, shown(part(n))) for n in names])
    dark = host.property("barColor").name()
    colours = [back(S["native_tools"]), back(S["tool_bar"])]
    check("native_colours_back", colours[0] == back(S["native_top"]) and dark not in colours,
          "tool settings row and tools at the left: %s; Autograph's toolbars %s" % (colours, back(S["native_top"])))
    capture("6_autographs_own.png")
    S["t2"] = timecode(S["viewer"])
    click(part(N + "oneStepForwardButton"))


def s_back():
    check("controls_work_after_return", timecode(S["viewer"]) != S["t2"], "time %s after a step with the returned button (was %s)" % (timecode(S["viewer"]), S["t2"]))
    hub().setClassic("viewer", False)


def s_back_check():
    host = S["host"]
    check("layout_returns", not host.property("classic") and bool(host.property("arranged")) and shown(S["top"]) and shown(S["bottom"]),
          "classic %s arranged %s" % (host.property("classic"), host.property("arranged")))
    check("controls_in_bars_again", under(part(N + "playForwardButton"), S["bottom"]) and under(part(N + "zoomSpinBox"), S["top"])
          and shown(part(N + "playForwardButton")), "play button and zoom are in the layout's bars again")
    heights = [round(S[n].height()) for n in ("native_top", "native_bottom")]
    check("native_bars_folded_again", heights == [0, 0], heights)
    S["t3"] = timecode(S["viewer"])
    click(part(N + "oneStepForwardButton"))


def s_ui():
    check("controls_work_in_second_layout", timecode(S["viewer"]) != S["t3"], "time %s after a step (was %s)" % (timecode(S["viewer"]), S["t3"]))
    put(S["content"], "viewerPanel.showViewerUI", False)


def s_ui_check():
    check("hides_with_viewer_ui", not S["top"].isVisible() and not S["bottom"].isVisible(), "the bars follow the Viewer's Show Viewer UI")
    put(S["content"], "viewerPanel.showViewerUI", True)


def s_store():
    check("shows_with_viewer_ui", shown(S["top"]) and shown(S["bottom"]), "the bars are back with Show Viewer UI")
    backend = hub().backend("viewer")
    check("state_saved_by_backend", backend.save_state() == {"toolsOpen": True}, backend.save_state())
    user = hub()._store.settings_file
    check("user_file_untouched", bool(STORE_DIR) and os.path.normcase(os.path.dirname(user)) == os.path.normcase(STORE_DIR), user)
    click(S["tools_button"])


def s_end():
    sizes = (round(S["native_tools"].height()), round(S["tool_bar"].width()))
    check("tools_row_closes", not hub().backend("viewer").toolsOpen and sizes == (0, 0),
          "toolsOpen %s, settings row height and tool buttons width %s" % (hub().backend("viewer").toolsOpen, sizes))
    # the hub writes a panel's state when it differs from what it was: the tools are hidden now
    path = os.path.join(STORE_DIR, os.path.basename(hub()._store.settings_file)) if STORE_DIR else ""
    data = {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        data = {"error": repr(e)}
    check("state_in_takeover_file", bool(STORE_DIR) and (data.get("state") or {}).get("viewer") == {"toolsOpen": False}
          and (data.get("kinds") or {}).get("viewer", {}).get("classic") is False,
          "state %r, kinds %r in the test's own settings file" % ((data.get("state") or {}).get("viewer"), (data.get("kinds") or {}).get("viewer")))
    capture("7_end.png")


VIEWER_ENTRY = "com.leftangle.AppLib.ViewerPanel"     # the Viewer in the Panels menu


def s_second():
    """A second Viewer panel gets a host, a backend and bars of its own."""
    S["first_backend"] = hub().backend("viewer")
    result = "no Panels menu"
    for it in all_items():
        if not it.metaObject().className().startswith("MenuBarButton"):
            continue
        QMetaObject.invokeMethod(helper(), "hasEntry", Q_ARG("QVariant", it), Q_ARG("QVariant", VIEWER_ENTRY))
        if str(helper().property("out")) == "yes":
            QMetaObject.invokeMethod(helper(), "openPanel", Q_ARG("QVariant", it), Q_ARG("QVariant", VIEWER_ENTRY))
            result = str(helper().property("out"))
            break
    step("Panels menu: " + result)


def s_second_check():
    pairs = hub().hosted("viewer")
    K.extend([x for pair in pairs for x in pair])
    viewers = sorted(str(p.displayName) for p in S["proj"].getPanels() if isinstance(p, Autograph.ViewerPanel))
    check("second_viewer_hosted", len(pairs) == 2 and pairs[0][0] is S["first_backend"] and pairs[1][0] is not pairs[0][0],
          "%d viewer layout(s) for the Viewers %s" % (len(pairs), viewers))
    if len(pairs) < 2:
        return
    second = pairs[1][1]
    bars = [it for it in all_items() if it.objectName() == "ag4dViewerTop"]
    check("second_viewer_arranged", bool(second.property("arranged")) and len(bars) == 2 and second.parentItem() is not S["content"],
          "arranged %s, failure %r, %d top bars" % (second.property("arranged"), second.property("failure"), len(bars)))
    second.setProperty("classic", True)
    check("flip_is_per_viewer", not second.property("arranged") and bool(S["host"].property("arranged")),
          "the second Viewer shows Autograph's arrangement, the first still the layout")
    second.setProperty("classic", False)
    check("second_viewer_back", bool(second.property("arranged")), "the second Viewer has the layout again")
    capture("8_two_viewers.png")


def tab_button():
    """The "4D" button in the tab bar above the Viewer."""
    for it in all_items():
        if it.objectName() != "ag4dTabToggle":
            continue
        host = it.property("host")
        if host is None or host.property("kind") != "viewer":
            continue
        return find("ag4dTabButton", it)
    return None


STEPS = [(s_start, 7000), (s_scene, 500), (s_places, 2500), (s_play, 500), (s_play_check, 1200), (s_play_back, 800),
         (s_play_back_check, 1000), (s_step, 600), (s_step_check, 800), (s_tools, 800), (s_tools_check, 800), (s_tools_back, 800),
         (s_options, 400), (s_options_check, 800), (s_options_close, 800), (s_3d, 800), (s_3d_check, 2500),
         (s_classic, 2500), (s_classic_check, 1000), (s_back, 800), (s_back_check, 1000), (s_ui, 800), (s_ui_check, 700),
         (s_store, 2600), (s_end, 4500), (s_second, 500), (s_second_check, 3500)]
UNTIL = os.environ.get("AG_UNTIL", "")


def run(i=0):
    if i >= len(STEPS):
        finish()
        return
    fn, _delay = STEPS[i]
    try:
        fn()
        step(fn.__name__)
    except Exception:
        report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
        flush()
    if UNTIL and fn.__name__ == UNTIL:
        finish()
        return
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


flush()
QTimer.singleShot(STEPS[0][1], run)
