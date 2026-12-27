"""Panels for Maxon Autograph: Attributes (a replacement for the Inspector), Render Queue
(an alternative to the Render Manager), Outliner (an alternative to the Timeline), Sources (an
alternative to the Project panel), Presets (every saved preset, in folders) and Node Graph
(compositing with nodes; Autograph 2027.1 or newer). One more, Tool Settings (the viewer's tool
options in a panel of their own), is registered only when the environment variable
AG4D_TOOL_PANEL is 1. In the Panels menu they sit together in an "Autograph 4D" sub-menu.
The plus edition (ap_build.py says which one this is) also shows four of them inside
Autograph's own panels (replace mode, ap_takeover.py) and rearranges the controls of
Autograph's own Viewer (the viewer layout, vw_backend.py), and it has the palettes: panels
without a tab bar that hold buttons to create things (pal_backend.py; several can be open).

Autograph runs this file at start-up because it is ``<scripts dir>/autograph_4d/init.py``.
This file follows three rules, and breaking one crashes Autograph:
- the factory handed to registerPanelClass is a module-level function, and every panel it
  makes stays referenced in ``_live_panels`` (Autograph keeps no reference of its own to the
  Python object);
- the QML engine is not touched while this file is being imported, only later (in
  createMainItem, or on a timer);
- when the project closes or Autograph quits, every backend drops its Autograph objects first
  (the two hooks at the end).
"""
import os
import sys
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QMetaObject, QTimer, QUrl, Q_ARG
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

# The panels need Autograph 2027. An older Autograph (2026 shares the same scripts folder, so
# it runs this file too) lacks API they are built on: Effect.getForms, the classes of 3D
# values, custom composition parameters, Application.getScriptDirPath... There the plugin
# registers nothing and says so in the log, instead of failing on its first line.
MIN_VERSION = 2027
SUPPORTED = getattr(Autograph, "VERSION_MAJOR", 0) >= MIN_VERSION

PLUGIN_DIR = Autograph.app.getScriptDirPath() if SUPPORTED else os.path.dirname(os.path.abspath(__file__))
if PLUGIN_DIR not in sys.path:
    sys.path.insert(0, PLUGIN_DIR)

# sys.path is shared by every start-up script, so module names carry the "ap_" prefix.
import ap_build  # noqa: E402
from ap_log import log  # noqa: E402

# the first line of the log: which build this is
log("%s (%s edition%s)" % (ap_build.title(), ap_build.EDITION, ", commit " + ap_build.COMMIT if ap_build.COMMIT else ""))

ap_backend = ap_native = ap_parent = ap_store = ap_live = ap_takeover = rq_backend = ol_backend = tp_backend = sp_backend = pp_backend = None
ng_plugin = None
vw_backend = None
pal_backend = None
if SUPPORTED:
    import ap_backend  # noqa: E402
    import ap_live  # noqa: E402
    import ap_native  # noqa: E402
    import ap_parent  # noqa: E402
    import ap_store  # noqa: E402

    try:    # a fault in one panel's module must not take the others down
        import rq_backend  # noqa: E402
    except Exception:
        rq_backend = None
        log("render queue: import failed:" + chr(10) + traceback.format_exc())

    try:
        import ol_backend  # noqa: E402
    except Exception:
        ol_backend = None
        log("outliner: import failed:" + chr(10) + traceback.format_exc())

    try:
        import tp_backend  # noqa: E402
    except Exception:
        tp_backend = None
        log("tool panel: import failed:" + chr(10) + traceback.format_exc())

    try:
        import sp_backend  # noqa: E402
    except Exception:
        sp_backend = None
        log("sources: import failed:" + chr(10) + traceback.format_exc())

    try:
        import pp_backend  # noqa: E402
    except Exception:
        pp_backend = None
        log("presets: import failed:" + chr(10) + traceback.format_exc())

    # The separate Node Graph plug-in registers the same panel, and its modules have the same
    # names as ours (ng_*.py). sys.path and sys.modules are shared by all start-up scripts, so
    # with that one installed none of ours is imported: each plug-in would get the other's.
    NG_SEPARATE_DIR = os.path.join(os.path.dirname(PLUGIN_DIR), "node_graph")
    if os.path.isfile(os.path.join(NG_SEPARATE_DIR, "init.py")):
        log("node graph: the separate Node Graph plug-in is installed too (%s); it is used, and the one "
            "inside Autograph 4D stays off. Remove that folder to use this one." % NG_SEPARATE_DIR)
    else:
        try:    # Node Graph needs calls that came with Autograph 2027.1
            import ng_plugin  # noqa: E402
            if not ng_plugin.supported():
                ng_plugin = None
                log("node graph: needs Autograph 2027.1 or newer, so there is no Node Graph panel")
        except Exception:
            ng_plugin = None
            log("node graph: import failed:" + chr(10) + traceback.format_exc())

    if ap_build.REPLACE_MODE:       # the plus edition; the standard one does not hold the module
        try:
            import ap_takeover  # noqa: E402
        except Exception:
            ap_takeover = None
            log("takeover: import failed:" + chr(10) + traceback.format_exc())
        try:    # the viewer layout, which the takeover's hub puts into Autograph's own Viewer
            import vw_backend  # noqa: E402
        except Exception:
            vw_backend = None
            log("viewer layout: import failed:" + chr(10) + traceback.format_exc())

    if ap_build.PLUS:       # the palettes: not in the standard edition either
        try:
            import pal_backend  # noqa: E402
        except Exception:
            pal_backend = None
            log("palettes: import failed:" + chr(10) + traceback.format_exc())

ID_PREFIX = "com.wolfnimations.autograph."      # every panel of this plugin; the menu code relies on it
MENU_TITLE = "Autograph 4D"
PANEL_ID = "com.wolfnimations.autograph.AttributesPanel"
PANEL_LABEL = "Attributes"

MAIN_QML = os.path.join(PLUGIN_DIR, "qml", "Main.qml")
ICON = os.path.join(PLUGIN_DIR, "icon.svg")

RQ_PANEL_ID = "com.wolfnimations.autograph.RenderQueuePanel"
RQ_PANEL_LABEL = "Render Queue"
RQ_QML = os.path.join(PLUGIN_DIR, "qml", "RenderQueue.qml")
RQ_ICON = os.path.join(PLUGIN_DIR, "icon_render_queue.svg")

OL_PANEL_ID = "com.wolfnimations.autograph.OutlinerPanel"
OL_PANEL_LABEL = "Outliner"
OL_QML = os.path.join(PLUGIN_DIR, "qml", "Outliner.qml")
OL_ICON = os.path.join(PLUGIN_DIR, "icon_outliner.svg")

TP_PANEL_ID = "com.wolfnimations.autograph.ToolPanel"
TP_PANEL_LABEL = "Tool Settings"
TP_QML = os.path.join(PLUGIN_DIR, "qml", "ToolPanel.qml")
TP_ICON = os.path.join(PLUGIN_DIR, "icon_tool_panel.svg")
# The Tool Settings panel is switched off: it does not work well enough, because Autograph
# gives scripts no access to the viewer's tools (see tp_backend.py). Its code is kept. It is
# registered only when the environment variable AG4D_TOOL_PANEL is 1 (the panel's test sets
# it); to bring it back for everyone, set this to True.
TOOL_PANEL_ENABLED = os.environ.get("AG4D_TOOL_PANEL") == "1"

SP_PANEL_ID = "com.wolfnimations.autograph.SourcesPanel"
SP_PANEL_LABEL = "Sources"
SP_QML = os.path.join(PLUGIN_DIR, "qml", "Sources.qml")
SP_ICON = os.path.join(PLUGIN_DIR, "icon_sources.svg")

PP_PANEL_ID = "com.wolfnimations.autograph.PresetsPanel"
PP_PANEL_LABEL = "Presets"
PP_QML = os.path.join(PLUGIN_DIR, "qml", "Presets.qml")
PP_ICON = os.path.join(PLUGIN_DIR, "icon_presets.svg")

PAL_PANEL_ID = "com.wolfnimations.autograph.PalettePanel"
PAL_PANEL_LABEL = "Palette"
PAL_QML = os.path.join(PLUGIN_DIR, "qml", "palette", "Main.qml")
PAL_ICON = os.path.join(PLUGIN_DIR, "qml", "icons", "pal_panel.svg")

HOST_QML = os.path.join(PLUGIN_DIR, "qml", "takeover", "Host.qml")
VIEWER_HOST_QML = os.path.join(PLUGIN_DIR, "qml", "takeover", "ViewerHost.qml")
VIEWER_LABEL = "Viewer Layout"

_ERROR_QML = b"""
import QtQuick
Rectangle {
    property string message
    color: "#3a1d1d"
    Text {
        anchors.fill: parent; anchors.margins: 12
        color: "#ffb4b4"; wrapMode: Text.Wrap; font.family: "Consolas"
        text: "The panel failed to load:\\n\\n" + parent.message
    }
}
"""


class _Panel(Autograph.CustomPanel):
    """What every panel of the plugin is made of.

    Autograph asks a CustomPanel for three things: its QML item (createMainItem), and its
    state to keep in the workspace file and to take back from it (saveInWorkspace /
    loadFromWorkspace). A CustomPanel cannot also be a QObject, so everything QML talks to
    lives in a backend object (a QObject from one of the ``*_backend`` modules), which the
    panel owns and hands to its QML file as the property ``backend``.

    A subclass names its QML file and makes its backend. Nothing may raise out of these
    methods: an exception that leaves a method Autograph called is shown nowhere, or ends
    Autograph. So each one catches, logs, and returns something harmless.
    """
    NAME = ""       # for log lines
    QML = ""        # the panel's QML file

    def __init__(self):
        super().__init__()
        self._backend = self.new_backend()
        ap_live.register(self.NAME, self._backend)   # so that the other panels can reach it
        self._component = None  # what createMainItem() builds stays referenced here
        self._item = None

    def new_backend(self):
        """The panel's backend object. Each panel class makes its own."""
        raise NotImplementedError

    def createMainItem(self):
        """Autograph asks for the panel's QML item: load the panel's QML file and give it the
        backend. If that fails, the panel shows the traceback instead of staying empty."""
        try:
            engine = Autograph.app.getQmlEngine()  # only here; at import time it crashes Autograph
            comp = QQmlComponent(engine, QUrl.fromLocalFile(self.QML))
            if comp.isError():
                raise RuntimeError(comp.errorString())
            item = comp.createWithInitialProperties({"backend": self._backend})
            if item is None:
                raise RuntimeError(comp.errorString() or "createWithInitialProperties returned None")
        except Exception:
            # Show the traceback in the panel itself: it would be seen nowhere else.
            msg = traceback.format_exc()
            log("%s: createMainItem failed:%s%s" % (self.NAME, chr(10), msg))
            comp = QQmlComponent(Autograph.app.getQmlEngine())
            comp.setData(QByteArray(_ERROR_QML), QUrl("%s_error.qml" % self.NAME.replace(" ", "_")))
            item = comp.createWithInitialProperties({"message": msg})
        self._component, self._item = comp, item
        return item

    def saveInWorkspace(self):
        """The panel's state to keep in the workspace file (divider positions and the like).
        Autograph asks when the layout changes and when a project is saved or closed, not on
        quit. The state goes through ap_store.pack: Autograph loses every text it is handed
        here, and can end over one when the workspace is loaded again (see ap_store.py)."""
        try:
            return ap_store.pack(ap_store.WORKSPACE, self._backend.save_state())
        except Exception:
            log("%s: saveInWorkspace failed:%s%s" % (self.NAME, chr(10), traceback.format_exc()))
            return {}

    def loadFromWorkspace(self, data):
        """The state saveInWorkspace returned, given back when a workspace is loaded: at
        start-up, and when the user chooses a workspace (the panel object stays the same).
        Autograph also calls this with the panel's PROJECT data when a project is opened;
        ap_store.unpack tells the two apart, and then nothing is loaded here."""
        try:
            state = ap_store.unpack(ap_store.WORKSPACE, data)
            if state is None:
                state = ap_store.old_numbers(data, self._backend.save_state())
            if state is not None:
                self._backend.load_state(state)
        except Exception:
            log("%s: loadFromWorkspace failed:%s%s" % (self.NAME, chr(10), traceback.format_exc()))


class _ProjectPanel(_Panel):
    """A panel that also keeps data in the project file (saveInProject / loadFromProject):
    the Render Queue's folders, the Outliner's and Attributes' layer tree places, the Sources panel's item
    order."""

    def saveInProject(self):
        """The panel's data to keep in the project file, packed like the workspace state."""
        try:
            return ap_store.pack(ap_store.PROJECT, self._backend.save_project())
        except Exception:
            log("%s: saveInProject failed:%s%s" % (self.NAME, chr(10), traceback.format_exc()))
            return {}

    def loadFromProject(self, data):
        """That data, given back when the project is opened. The backend gets None for a
        project that has none, and for one saved before the data was packed: what such a
        project holds is names, and Autograph did not keep them."""
        try:
            state = ap_store.unpack(ap_store.PROJECT, data)
            if state is None and isinstance(data, dict) and data and "ag4d" not in data:
                log("%s: this project's panel data was saved by an earlier version of the plugin and is not used" % self.NAME)
            self._backend.load_project(state)
        except Exception:
            log("%s: loadFromProject failed:%s%s" % (self.NAME, chr(10), traceback.format_exc()))


class AttributesPanel(_ProjectPanel):
    """The Attributes panel (ap_backend.py, qml/Main.qml). Its project data: the layers' tree
    places set by Reset Parent / New Parent (ap_parent.py; the Outliner keeps the same)."""
    NAME, QML = "attributes", MAIN_QML

    def new_backend(self):
        return ap_backend.Backend()


class RenderQueuePanel(_ProjectPanel):
    """The Render Queue panel (rq_backend.py, qml/RenderQueue.qml)."""
    NAME, QML = "render queue", RQ_QML

    def new_backend(self):
        return rq_backend.Backend()


class OutlinerPanel(_ProjectPanel):
    """The Outliner panel (ol_backend.py, qml/Outliner.qml)."""
    NAME, QML = "outliner", OL_QML

    def new_backend(self):
        return ol_backend.Backend()


class ToolPanel(_Panel):
    """The Tool Settings panel (tp_backend.py, qml/ToolPanel.qml); switched off, see TOOL_PANEL_ENABLED."""
    NAME, QML = "tool panel", TP_QML

    def new_backend(self):
        return tp_backend.Backend()


class SourcesPanel(_ProjectPanel):
    """The Sources panel (sp_backend.py, qml/Sources.qml)."""
    NAME, QML = "sources", SP_QML

    def new_backend(self):
        return sp_backend.Backend()


class PresetsPanel(_Panel):
    """The Presets panel (pp_backend.py, qml/Presets.qml). Its presets, favourites and folders
    are the user's, for every project (files in %LOCALAPPDATA%), so nothing goes into the
    project."""
    NAME, QML = "presets", PP_QML

    def new_backend(self):
        return pp_backend.Backend()


class NodeGraphPanel(_Panel):
    """The Node Graph panel (ng_plugin.py, ng_backend.py, qml/nodegraph/Main.qml). Its backend
    is the one that the new-layer entry and the composition picker use too, so it is not made
    here; a graph lives in its composition, so nothing goes into the project from here."""
    NAME, QML = "node graph", ""

    def __init__(self):
        self.QML = ng_plugin.MAIN_QML
        super().__init__()

    def new_backend(self):
        return ng_plugin.backend()

    def createMainItem(self):
        item = super().createMainItem()
        try:
            # The backend looks at the project only while its panel can be seen.
            if item is not None and item.objectName() == "nodeGraphRoot":
                self._backend.set_panel_item(item)
        except Exception:
            log("node graph: createMainItem failed:" + chr(10) + traceback.format_exc())
        return item


class PalettePanel(_Panel):
    """A palette (pal_backend.py, qml/palette/Main.qml; plus edition). The one panel class here
    that can be open more than once. Its buttons are the user's (a file in %LOCALAPPDATA%); the
    workspace holds which palette a panel shows."""
    NAME, QML = "palette", PAL_QML

    def new_backend(self):
        return pal_backend.Backend()

    def createMainItem(self):
        item = super().createMainItem()
        try:
            self._backend.set_panel_item(item)
        except Exception:
            log("palette: createMainItem failed:" + chr(10) + traceback.format_exc())
        return item


# Everything handed to Autograph must also be referenced from module globals, or Autograph
# crashes on quit: module-level functions as callbacks (no lambdas), and every panel instance
# kept in this list.
_live_panels = []


def _make_panel():
    """The factory Autograph calls for a new Attributes panel. The new panel goes into
    _live_panels: Autograph keeps no reference to the Python object, and a collected panel
    crashes it. The factories below do the same for the other panels."""
    panel = AttributesPanel()
    _live_panels.append(panel)
    return panel


def _make_render_queue_panel():
    panel = RenderQueuePanel()
    _live_panels.append(panel)
    return panel


def _make_outliner_panel():
    panel = OutlinerPanel()
    _live_panels.append(panel)
    return panel


def _make_tool_panel():
    panel = ToolPanel()
    _live_panels.append(panel)
    return panel


def _make_sources_panel():
    panel = SourcesPanel()
    _live_panels.append(panel)
    return panel


def _make_presets_panel():
    panel = PresetsPanel()
    _live_panels.append(panel)
    return panel


def _make_node_graph_panel():
    panel = NodeGraphPanel()
    _live_panels.append(panel)
    return panel


def _make_palette_panel():
    panel = PalettePanel()
    _live_panels.append(panel)
    return panel


def _new_node_graph_layer():
    """Menu entry: ask which composition the new node graph layer is made from."""
    ng_plugin.ask_for_composition()


# ---------------------------------------------------------------------------------------------
# The Panels menu: our panels in one "Autograph 4D" sub-menu.
#
# registerPanelClass has no way to say where the entry goes, and a "/" in the label would also
# end up on the panel's tab. The menu itself is a tree of MenuEntry objects on the QML side
# (the "Panels" MenuBarButton's ``model``). Its entries can be taken out and put into a new
# MenuEntry (removeAndRetainEntry / insertEntry); an entry still opens and closes its panel
# from there, because Autograph listens to the entry, not to its place (tested: toggling a
# nested entry opened and closed its panel). The entries are told by
# their entryID, which is the panel's plugin ID plus a version ("...AttributesPanel.1.0").
#
# Done on a timer, not at import: the QML engine must not be touched while this file is being
# imported, and the menu is filled after it. The timer keeps looking, slowly, because Autograph
# may rebuild the menu (it is cheap: one QML call once the button is known).
_MENU_QML = b"""
import QtQuick
import com.leftangle.UICore 1.0 as UICore
QtObject {
    property Item button: null
    property QtObject sub: null
    property Component maker: Component { UICore.MenuEntry { } }
    property string out: ""
    // "yes" when the button's menu lists panels (it has Autograph's own Project panel entry)
    function isPanels() {
        out = "no"
        try {
            var m = button.model
            for (var i = 0; m && i < m.entries.length; ++i)
                if (("" + m.entries[i].entryID).indexOf("com.leftangle.AppLib.ProjectPanel") === 0)
                    out = "yes"
        } catch (e) { out = "ERR " + e }
    }
    // Move every top-level entry whose id starts with prefix into the sub-menu `title`.
    function nest(prefix, title, subId) {
        out = "0"
        try {
            var m = button.model
            var mine = []
            var found = null
            for (var i = 0; i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.entryID === subId)
                    found = e
                else if (("" + e.entryID).indexOf(prefix) === 0)
                    mine.push(e)
            }
            if (mine.length === 0)
                return
            if (!found) {
                found = maker.createObject(m, { text: title, entryID: subId })
                // where the first of our entries was: the menu is in name order
                m.insertEntry(Math.max(0, m.getEntryIndex(mine[0])), found)
            }
            sub = found
            for (var k = 0; k < mine.length; ++k) {
                m.removeAndRetainEntry(mine[k])
                // keep the sub-menu in name order
                var at = 0
                while (at < sub.entries.length && ("" + sub.entries[at].text).toLowerCase() < ("" + mine[k].text).toLowerCase())
                    ++at
                sub.insertEntry(at, mine[k])
            }
            out = "" + mine.length
        } catch (e2) { out = "ERR " + e2 }
    }
}
"""

_menu = {"timer": None, "comp": None, "helper": None, "button": None, "failed": False, "runs": 0}


def _nest_panels_menu():
    """Timer callback: move the plugin's entries of the Panels menu into the "Autograph 4D"
    sub-menu. It first has to find the menu bar's Panels button (the one whose menu holds
    Autograph's own Project panel entry), then the QML helper above moves the entries. It keeps
    running, slowly, because Autograph rebuilds the menu now and then."""
    try:
        _menu["runs"] += 1
        if _menu["runs"] == 12:
            _menu["timer"].setInterval(5000)        # the start-up is over: look less often
        project = Autograph.app.getActiveProject()
        if _menu["failed"] or project is None or project.isClosingProject():
            return
        if _menu["helper"] is None:
            comp = QQmlComponent(Autograph.app.getQmlEngine())
            comp.setData(QByteArray(_MENU_QML), QUrl("autograph4d_menu.qml"))
            helper = None if comp.isError() else comp.create()
            if helper is None:
                _menu["failed"] = True
                log("panels menu: helper did not load: %s" % comp.errorString())
                return
            _menu["comp"], _menu["helper"] = comp, helper
        helper = _menu["helper"]
        button = _menu["button"]
        if not ap_native.alive(button):
            button = None
            for it in ap_native.window_items():
                if ap_native.class_name(it).startswith("MenuBarButton"):
                    helper.setProperty("button", it)
                    QMetaObject.invokeMethod(helper, "isPanels")
                    if helper.property("out") == "yes":
                        button = it
                        break
            _menu["button"] = button
            if button is None:
                helper.setProperty("button", None)
                return
        helper.setProperty("button", button)
        # The Node Graph panel keeps the id of the plug-in it came from, which begins otherwise.
        for prefix in [ID_PREFIX] + ([ng_plugin.PANEL_ID] if ng_plugin is not None else []):
            QMetaObject.invokeMethod(helper, "nest", Q_ARG("QVariant", prefix), Q_ARG("QVariant", MENU_TITLE),
                                     Q_ARG("QVariant", ID_PREFIX + "menu"))
            result = str(helper.property("out"))
            if result.startswith("ERR"):
                _menu["failed"] = True
                log("panels menu: %s" % result)
                break
            if result != "0":
                log("panels menu: %s panel(s) moved into \"%s\"" % (result, MENU_TITLE))
    except Exception:
        _menu["failed"] = True
        log("panels menu: failed:" + chr(10) + traceback.format_exc())


def _start_menu_timer():
    """Start the timer that keeps the Panels menu tidy (kept in _menu so that it is not
    collected)."""
    timer = QTimer()
    timer.setInterval(1000)
    timer.timeout.connect(_nest_panels_menu)
    timer.start()
    _menu["timer"] = timer


# ---------------------------------------------------------------------------------------------
# Replace mode (ap_takeover.py): Autograph's own Timeline, Inspector, Project panel and Render
# Manager show the plugin's panels. The table says which panel goes into which native panel.
def _takeover_panels():
    """kind of native panel -> what ap_takeover.install needs to show the plugin's panel there
    (only the panels whose module was imported)."""
    table = {"inspector": {"name": "attributes", "make": ap_backend.Backend, "qml": MAIN_QML,
                           "label": PANEL_LABEL, "project": True}}
    if ol_backend is not None:
        table["timeline"] = {"name": "outliner", "make": ol_backend.Backend, "qml": OL_QML,
                             "label": OL_PANEL_LABEL, "project": True}
    if sp_backend is not None:
        table["project"] = {"name": "sources", "make": sp_backend.Backend, "qml": SP_QML,
                            "label": SP_PANEL_LABEL, "project": True}
    if rq_backend is not None:
        table["render"] = {"name": "render queue", "make": rq_backend.Backend, "qml": RQ_QML,
                           "label": RQ_PANEL_LABEL, "project": True}
    if vw_backend is not None:
        # No panel of the plugin's goes into the Viewer: a host of its own rearranges the
        # Viewer's controls ("host"), and the log names it differently ("shows").
        table["viewer"] = {"name": "viewer layout", "make": vw_backend.Backend, "qml": "",
                           "label": VIEWER_LABEL, "project": False, "host": VIEWER_HOST_QML,
                           "shows": "the Autograph 4D viewer layout"}
    return table


def _hosted_backends():
    """The backends of the panels shown inside Autograph's own (none outside replace mode)."""
    hub = ap_takeover.hub() if ap_takeover is not None else None
    return hub.backends() if hub is not None else []


def _toggle_takeover():
    """Menu entry: replace mode on or off, from the next start of Autograph."""
    try:
        ap_takeover.toggle_setting()
    except Exception:
        log("takeover: toggle failed:" + chr(10) + traceback.format_exc())


def _flip(kind):
    """Menu entries: every replaced panel of the kind flips to the view not chosen last."""
    try:
        hub = ap_takeover.hub()
        if hub is not None:
            hub.setClassic(kind, not hub.classic(kind))
    except Exception:
        log("takeover: flip failed:" + chr(10) + traceback.format_exc())


def _flip_timeline():
    _flip("timeline")


def _flip_inspector():
    _flip("inspector")


def _flip_project():
    _flip("project")


def _flip_render():
    _flip("render")


def _flip_viewer():
    _flip("viewer")


def _on_project_loaded(project):
    """A project was opened: the hosted panels take their data for it (a panel of the
    plugin's own gets it from Autograph, through loadFromProject)."""
    try:
        hub = ap_takeover.hub() if ap_takeover is not None else None
        if hub is not None:
            hub.project_loaded()
    except Exception:
        log("takeover: project_loaded failed:" + chr(10) + traceback.format_exc())


def _on_project_about_to_close(project):
    """Autograph is about to close the project: every backend drops its layers, Params and other
    Autograph objects now. Using one of them after the project is gone crashes. The layers'
    tree places (ap_parent) belong to that project too."""
    hub = ap_takeover.hub() if ap_takeover is not None else None
    if hub is not None:
        hub.flush()         # the hosted panels' project data, while the project is still there
    ap_parent.clear()
    for backend in [panel._backend for panel in _live_panels] + _hosted_backends():
        try:
            backend.release_handles()
        except Exception:
            log("release_handles failed:\n" + traceback.format_exc())
    if ng_plugin is not None:
        try:    # its backend is there without a panel too (the new-layer entry, the icons)
            ng_plugin.project_closing()
        except Exception:
            log("node graph: project_closing failed:\n" + traceback.format_exc())


def _on_project_closed(project):
    """The project is closed and empty again (File > New, or just before another one is opened):
    what a panel kept for the closed project's items by their names is dropped, so that it is
    not applied to the next project's items of the same names. After the close, not before
    it: a save that the close asked for has been made by now."""
    for backend in [panel._backend for panel in _live_panels] + _hosted_backends():
        forget = getattr(backend, "forget_project", None)
        if forget is not None:
            try:
                forget()
            except Exception:
                log("forget_project failed:\n" + traceback.format_exc())
    try:
        hub = ap_takeover.hub() if ap_takeover is not None else None
        if hub is not None:
            hub.project_closed()
    except Exception:
        log("takeover: project_closed failed:" + chr(10) + traceback.format_exc())


def _on_project_about_to_load(project):
    """A project file is about to be opened: the hosted panels write nothing until its data
    has been given to them (_on_project_loaded)."""
    try:
        hub = ap_takeover.hub() if ap_takeover is not None else None
        if hub is not None:
            hub.project_loading()
    except Exception:
        log("takeover: project_loading failed:" + chr(10) + traceback.format_exc())


def _on_application_closing():
    """Autograph is quitting: stop every timer first, then drop the Autograph objects."""
    if _menu["timer"] is not None:
        _menu["timer"].stop()
    _menu["button"] = None
    hosted = _hosted_backends()
    hub = ap_takeover.hub() if ap_takeover is not None else None
    if hub is not None:
        hub.closing()
    for backend in [panel._backend for panel in _live_panels] + hosted:
        try:
            backend.shutdown()
        except Exception:
            log("shutdown failed:\n" + traceback.format_exc())
    if ng_plugin is not None:
        try:
            ng_plugin.closing()
        except Exception:
            log("node graph: closing failed:\n" + traceback.format_exc())


if SUPPORTED:
    Autograph.app.onProjectAboutToClose(_on_project_about_to_close)
    Autograph.app.onProjectClosed(_on_project_closed)
    Autograph.app.onApplicationClosing(_on_application_closing)
    if ng_plugin is not None:
        Autograph.app.registerMenuItem(_new_node_graph_layer, MENU_TITLE + "/New Node Graph Layer...", ng_plugin.ICON, "")
    if ap_takeover is not None:
        # Starts a timer that puts the plugin's panels into Autograph's own once they exist.
        Autograph.app.onProjectAboutToLoad(_on_project_about_to_load)
        Autograph.app.onProjectLoaded(_on_project_loaded)
        _replaced = _takeover_panels()
        _replacing = ap_takeover.install(_replaced, HOST_QML)
        Autograph.app.registerMenuItem(_toggle_takeover, MENU_TITLE + "/" + (
            "Stop Replacing Autograph's Panels (from the next start)" if _replacing
            else "Replace Autograph's Panels (from the next start)"), "", "")
        if _replacing:
            for _kind, _fn, _text in (("timeline", _flip_timeline, "Timeline: Outliner or Autograph's View"),
                                      ("inspector", _flip_inspector, "Inspector: Attributes or Autograph's View"),
                                      ("project", _flip_project, "Project Panel: Sources or Autograph's View"),
                                      ("render", _flip_render, "Render Manager: Render Queue or Autograph's View"),
                                      ("viewer", _flip_viewer, "Viewer: Autograph 4D Layout or Autograph's View")):
                if _kind in _replaced and ap_takeover.store().on(_kind):
                    Autograph.app.registerMenuItem(_fn, MENU_TITLE + "/" + _text, "", "")
    Autograph.app.registerPanelClass(_make_panel, PANEL_ID, PANEL_LABEL, ICON, True)
    log("registered panel %s from %s (Autograph %s)" % (PANEL_ID, PLUGIN_DIR, Autograph.VERSION_STRING))
    if rq_backend is not None:
        Autograph.app.registerPanelClass(_make_render_queue_panel, RQ_PANEL_ID, RQ_PANEL_LABEL, RQ_ICON, True)
        log("registered panel %s" % RQ_PANEL_ID)
    if ol_backend is not None:
        Autograph.app.registerPanelClass(_make_outliner_panel, OL_PANEL_ID, OL_PANEL_LABEL, OL_ICON, True)
        log("registered panel %s" % OL_PANEL_ID)
    if tp_backend is not None and TOOL_PANEL_ENABLED:
        Autograph.app.registerPanelClass(_make_tool_panel, TP_PANEL_ID, TP_PANEL_LABEL, TP_ICON, True)
        log("registered panel %s" % TP_PANEL_ID)
    if sp_backend is not None:
        Autograph.app.registerPanelClass(_make_sources_panel, SP_PANEL_ID, SP_PANEL_LABEL, SP_ICON, True)
        log("registered panel %s" % SP_PANEL_ID)
    if pp_backend is not None:
        Autograph.app.registerPanelClass(_make_presets_panel, PP_PANEL_ID, PP_PANEL_LABEL, PP_ICON, True)
        log("registered panel %s" % PP_PANEL_ID)
    if ng_plugin is not None:
        Autograph.app.registerPanelClass(_make_node_graph_panel, ng_plugin.PANEL_ID, ng_plugin.PANEL_LABEL, ng_plugin.ICON, True)
        ng_plugin.start()       # the new-layer entry, the icons in the Project panel
        log("registered panel %s" % ng_plugin.PANEL_ID)
    if pal_backend is not None:
        # False: not a singleton, so its menu entry is a sub-menu that opens one more each time
        Autograph.app.registerPanelClass(_make_palette_panel, PAL_PANEL_ID, PAL_PANEL_LABEL, PAL_ICON, False)
        log("registered panel %s" % PAL_PANEL_ID)
    _start_menu_timer()
else:
    log("Autograph 4D needs Autograph %d or newer; this is %s, so no panel was added." % (MIN_VERSION, getattr(Autograph, "VERSION_STRING", "?")))
