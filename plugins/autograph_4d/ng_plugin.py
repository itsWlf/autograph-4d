"""Node Graph as a part of Autograph 4D: what its panel needs around it, and what the other
panels ask of it.

The Node Graph modules (ng_*.py, qml/nodegraph) came from a plug-in of its own, ``node_graph``.
This file is what that plug-in's init.py was, without the registration (init.py does that):

- one Backend for the panel, the window that asks for a composition and the new-layer entry;
- a timer that adds "Node Graph..." to the Timeline's new-layer menu and gives node graphs
  their icon in Autograph's own Project panel (the Sources panel asks ``kinds()`` instead);
- ``open_graph``: show a graph in the panel, opening the panel or bringing its tab to the front
  first (the Outliner's double click on a layer that shows a node graph).

Where to begin reading the node graph itself: ng_graph.py (how a graph is stored), ng_wires.py
and ng_read.py (what nodes and wires are in Autograph), ng_nodes.py (editing), ng_folder.py,
ng_convert.py; then ng_backend.py, which is what qml/nodegraph/Main.qml talks to.
"""
import os
import time
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QMetaObject, Q_ARG, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

import ng_backend
import ng_folder
import ng_graph
import ng_icons
import ng_native
import ng_read
from ng_log import log

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
QML_DIR = os.path.join(PLUGIN_DIR, "qml", "nodegraph")
MAIN_QML = os.path.join(QML_DIR, "Main.qml")
ICON = os.path.join(PLUGIN_DIR, "icon_node_graph.svg")
# The id the separate Node Graph plug-in registered its panel with: a layout that was saved with
# that plug-in keeps its Node Graph panel.
PANEL_ID = "com.wolfnimations.nodegraph.NodeGraphPanel"
PANEL_LABEL = "Node Graph"
MIN_VERSION = 20270100      # the calls that duplicate compositions and link layers came with 2027.1
TICK_MS = 1000
SEARCH_EVERY = 5            # ticks between two searches for Autograph's panels
PAUSE = 30                  # ticks without a try after one that failed
OPEN_TRIES = 20             # looks for the panel after its menu entry was toggled
OPEN_WAIT_MS = 150

# Open a panel through its entry of the Panels menu, make a panel's tab the front one, and find
# the items of Autograph's own panels that Node Graph adds to.
_PANELS_QML = b"""
import QtQuick
QtObject {
    property string out: ""
    // Walk through a window: every new-layer button gets the menu's entry (LayerMenu.qml), every
    // list or grid of a Project panel is looked after by the bridge (ProjectBridge.qml). Done
    // here and not in Python: for a window of 8,000 items that is 10 to 25 ms instead of 130.
    function scan(root, menu, bridge) {
        var n = 0, stack = [root]
        try {
            while (stack.length) {
                var kids = stack.pop().children
                for (var i = 0; i < kids.length; ++i) {
                    var k = kids[i], name = k.objectName
                    // one item that is not what its name says must not end the walk
                    if (name === "newLayerButton") {
                        try { menu.extend(k); ++n } catch (e1) { }
                    } else if (name === "projectPanelTreeView" || ("" + k).indexOf("DesktopGridView") === 0) {
                        try { bridge.attach(k); ++n } catch (e2) { }
                    }
                    stack.push(k)
                }
            }
            out = "" + n
        } catch (e) { out = "ERR " + e }
    }
    // The Panels menu is the menu bar button whose menu holds Autograph's own Project panel.
    function isPanels(button) {
        out = "no"
        try {
            var m = button.model
            for (var i = 0; m && m.entries && i < m.entries.length; ++i)
                if (("" + m.entries[i].entryID).indexOf("com.leftangle.AppLib.ProjectPanel") === 0)
                    out = "yes"
        } catch (e) { out = "ERR " + e }
    }
    // Tick the entry whose id starts with `id` (the plugin id plus a version), wherever it sits.
    function open(button, id) {
        out = "not found"
        function look(m) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if (("" + e.entryID).indexOf(id) === 0 && e.checkable) {
                    out = e.checked ? "open" : "opened"
                    if (!e.checked)
                        e.toggle()
                    return true
                }
                if (e.entries && e.entries.length && look(e))
                    return true
            }
            return false
        }
        try { look(button.model) } catch (err) { out = "ERR " + err }
    }
    // Make the tab that holds `item` the one in front. The tab view is the item with
    // `currentTabContent` (a layout inside it has `tabs` and `currentIndex` too: with that one
    // the panel shows, but Autograph still takes it for hidden). The tabs are read as a list
    // property: a function that returns an item would hand it to the JavaScript engine.
    function front(item) {
        out = "no tabs"
        try {
            var above = []
            for (var p = item; p; p = p.parent) {
                if (p.tabs !== undefined && p.currentIndex !== undefined && p.currentTabContent !== undefined) {
                    for (var i = 0; i < p.tabs.length; ++i) {
                        if (above.indexOf(p.tabs[i]) >= 0) {
                            out = p.currentIndex === i ? "front" : "brought to front"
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

# Everything Autograph or QML holds is referenced from here; otherwise Autograph crashes on quit.
_ui = {"backend": None, "components": [], "picker": None, "menu": None, "bridge": None, "timer": None,
       "ticks": 0, "pause": 0, "failure": "", "panels": None, "button": None, "opening": None, "kinds": None}


def supported():
    return getattr(Autograph, "VERSION", 0) >= MIN_VERSION


_logged = set()     # texts that log_once() has written


def log_once(text):
    """log() for what the other panels ask at every look: each text is written once."""
    if text not in _logged:
        _logged.add(text)
        log(text)


def backend():
    """The one Backend: the panel, the picker and the new-layer entry share it."""
    if _ui["backend"] is None:
        _ui["backend"] = ng_backend.Backend(dragged_names)
        _ui["backend"].pickerWanted.connect(ask_for_composition)
        _ui["backend"].graphMade.connect(tick)      # its icon at once
    return _ui["backend"]


def started():
    return _ui["timer"] is not None


def _load(name, properties):
    """An object made from qml/nodegraph/<name>; raises with QML's own message when it cannot be
    made."""
    comp = QQmlComponent(Autograph.app.getQmlEngine(), QUrl.fromLocalFile(os.path.join(QML_DIR, name)))
    _ui["components"].append(comp)
    if comp.isError():
        raise RuntimeError(comp.errorString())
    obj = comp.createWithInitialProperties(properties)
    if obj is None:
        raise RuntimeError(comp.errorString() or "nothing was created")
    return obj


def ask_for_composition():
    """Open the window that asks which composition the new graph is made from (menu entry, the
    panel's plus, the new-layer menu)."""
    try:
        if _ui["picker"] is None:
            _ui["picker"] = _load("Picker.qml", {"backend": backend()})
        QMetaObject.invokeMethod(_ui["picker"], "ask")
    except Exception:
        log("the composition picker failed:\n" + traceback.format_exc())


def tick():
    """Timer callback: what Node Graph adds to Autograph's own panels.

    - "Node Graph..." in the Timeline's new-layer menu. Plug-ins have no official way to do that;
      the menu is a QML object that takes more entries. The Outliner's add list reads that menu,
      so the entry shows there too.
    - An icon of their own for node graphs in the Project panel.

    The panels are looked for again every few seconds, because a change of workspace makes new
    ones; which compositions are graphs is checked every time."""
    if _ui["pause"] > 0:
        _ui["pause"] -= 1
        return
    if backend().busy:
        return
    try:
        project = Autograph.app.getActiveProject()
        if project is None or project.isClosingProject() or project.loadingSerialization:
            return
        if _ui["menu"] is None:
            _ui["menu"] = _load("LayerMenu.qml", {"backend": backend()})
        if _ui["ticks"] % SEARCH_EVERY == 0:
            helper = _panels_helper()
            for win in QGuiApplication.topLevelWindows():
                root = win.property("contentItem")
                if root is not None:
                    QMetaObject.invokeMethod(helper, "scan", Q_ARG("QVariant", root), Q_ARG("QVariant", _ui["menu"]),
                                             Q_ARG("QVariant", bridge()))
                    if str(helper.property("out")).startswith("ERR"):
                        raise RuntimeError(str(helper.property("out")))
        _ui["ticks"] += 1
        graphs, names = ng_graph.graph_names(project)
        ng_native.show_icons(bridge(), [], graphs, names)
    except Exception as e:
        _ui["pause"] = PAUSE
        if str(e) != _ui["failure"]:
            _ui["failure"] = str(e)
            log("adding to Autograph's panels failed:\n" + traceback.format_exc())


def bridge():
    if _ui["bridge"] is None:
        _ui["bridge"] = _load("ProjectBridge.qml", {"graphIcon": QUrl.fromLocalFile(ICON)})
    return _ui["bridge"]


def dragged_names(text):
    """The unique names of the project items in a drag's data. A Sources panel that has read the
    items knows their addresses; otherwise Autograph's Project panel is asked."""
    try:
        import sp_backend
        names = sp_backend.names_for_drag(text)
        if names:
            return names
    except Exception as e:
        log("the Sources panels could not read a drag: %s: %s" % (type(e).__name__, e))
    return ng_native.dragged_names(bridge(), text)


def start():
    """Start the timer (init.py, once the panel is registered)."""
    if _ui["timer"] is None:
        _ui["timer"] = QTimer()
        _ui["timer"].setInterval(TICK_MS)
        _ui["timer"].timeout.connect(tick)
        _ui["timer"].start()


def project_closing():
    """No object of the project may be used after this."""
    _ui["kinds"] = None
    if _ui["backend"] is not None:
        _ui["backend"].project_closing()


def closing():
    """Autograph quits."""
    for key in ("timer", "opening"):
        if _ui[key] is not None:
            _ui[key].stop()
    _ui["button"] = None
    if _ui["backend"] is not None:
        _ui["backend"].shutdown()


# ---------------------------------------------------------------------------------------------
# For the other panels

GRAPH, FOLDER, FEED = "graph", "folder", "feed"
GRAPH_ICON, FOLDER_ICON = ng_icons.GRAPH_ICON, ng_icons.FOLDER_ICON
KIND_LABELS = {GRAPH: "Node Graph", FOLDER: "Node Folder", FEED: "Node Folder Input"}
KIND_ICONS = {GRAPH: GRAPH_ICON, FOLDER: FOLDER_ICON, FEED: FOLDER_ICON}
KINDS_SECONDS = 1.0


def kinds(project):
    """{unique name of a composition's project item: GRAPH, FOLDER or FEED} for what Node Graph
    keeps in the project: its graphs, the insides of node folders, and the small compositions
    that bring pictures into a folder. Read at most once a second (it costs about a
    millisecond; the Sources panel asks at every look). Empty before Autograph 2027.1, where
    the Node Graph is left out."""
    if not supported():
        return {}
    kept = _ui["kinds"]
    now = time.monotonic()
    if kept is not None and kept[0] is project and now - kept[1] < KINDS_SECONDS:
        return kept[2]
    out = {}
    try:
        if project is not None and not project.isClosingProject() and not project.loadingSerialization:
            graphs = ng_graph.graphs(project)
            for item, _comp, data in graphs:
                out[item.getUniqueName()] = FOLDER if ng_read.folder_data(data) else GRAPH
            for use in ng_folder.survey(graphs):
                out.setdefault(use.feed, FEED)
        elif kept is not None and kept[0] is project:
            return kept[2]
    except Exception as e:
        log_once("the project's node graphs could not be listed: %s: %s" % (type(e).__name__, e))
    _ui["kinds"] = (project, now, out)
    return out


def graph_of(layer):
    """The unique name of the node graph (or node folder) that a layer shows, else ''."""
    if not supported():
        return ""
    try:
        if not isinstance(layer, Autograph.Layer2D):
            return ""
        comp = ng_read.inner(layer)
        if comp is not None and ng_graph.is_graph(comp):
            return comp.getProjectItem().getUniqueName()
    except Exception as e:
        log_once("graph_of failed: %s: %s" % (type(e).__name__, e))
    return ""


def is_graph(effect):
    """Whether a composition is a node graph or the inside of a node folder."""
    if not supported():
        return False
    try:
        return ng_graph.is_comp(effect) and ng_graph.is_graph(effect)
    except Exception as e:
        log_once("is_graph failed: %s: %s" % (type(e).__name__, e))
        return False


def _alive(item):
    """Whether a QML item is still there and in a window (a deleted one raises: not alive)."""
    try:
        return item is not None and item.metaObject() is not None and item.window() is not None
    except Exception:
        return False


def _panels_helper():
    if _ui["panels"] is None:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_PANELS_QML), QUrl("autograph4d_nodegraph_panels.qml"))
        _ui["components"].append(comp)
        obj = comp.create()
        if obj is None:
            raise RuntimeError(comp.errorString())
        _ui["panels"] = obj
    return _ui["panels"]


def _panels_button(helper):
    """The menu bar's Panels button (kept; looked for again when a workspace change made a new
    menu bar)."""
    if _alive(_ui["button"]):
        return _ui["button"]
    _ui["button"] = None
    seen = []       # every wrapper is kept until the walk is over (ng_native.find_items)
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        stack = [root] if root is not None else []
        while stack:
            it = stack.pop()
            seen.append(it)
            if it.metaObject().className().startswith("MenuBarButton"):
                QMetaObject.invokeMethod(helper, "isPanels", Q_ARG("QVariant", it))
                if helper.property("out") == "yes":
                    _ui["button"] = it
                    return it
                continue
            stack.extend(it.childItems())
    return None


def _to_front():
    """Timer callback after the panel's menu entry was toggled: once its item is in the window,
    make it the front tab. Gives up after OPEN_TRIES looks."""
    try:
        state = _ui["opening"]
        item = backend().panel_item()
        if _alive(item):
            QMetaObject.invokeMethod(_panels_helper(), "front", Q_ARG("QVariant", item))
            state.stop()
            return
        state.setProperty("tries", int(state.property("tries") or 0) + 1)
        if int(state.property("tries")) >= OPEN_TRIES:
            state.stop()
            log("the Node Graph panel did not open")
    except Exception:
        _ui["opening"].stop()
        log("bringing the Node Graph panel to the front failed:\n" + traceback.format_exc())


def show_panel():
    """Make the Node Graph panel visible: its tab to the front when it is in the layout, else
    opened through its entry of the Panels menu. A word for what was done ("front", "brought to
    front", "opened"), or one that says why not."""
    helper = _panels_helper()
    item = backend().panel_item()
    if _alive(item):
        QMetaObject.invokeMethod(helper, "front", Q_ARG("QVariant", item))
        return str(helper.property("out"))
    button = _panels_button(helper)
    if button is None:
        return "no Panels menu"
    QMetaObject.invokeMethod(helper, "open", Q_ARG("QVariant", button), Q_ARG("QVariant", PANEL_ID))
    result = str(helper.property("out"))
    if result in ("opened", "open"):
        # Autograph makes the panel's item on its own time: look for it for a few seconds.
        if _ui["opening"] is None:
            _ui["opening"] = QTimer()
            _ui["opening"].setInterval(OPEN_WAIT_MS)
            _ui["opening"].timeout.connect(_to_front)
        _ui["opening"].setProperty("tries", 0)
        _ui["opening"].start()
    return result


def open_graph(uid):
    """Show the node graph with this unique name in the Node Graph panel, and the panel itself.
    True when the panel exists (is registered); the caller does what it did before otherwise."""
    if not started():
        return False
    try:
        result = show_panel()
        backend().show(uid)
        if result.startswith(("ERR", "no ", "not ", "tab not")):
            log("showing the Node Graph panel: %s" % result)
        return True
    except Exception:
        log("open_graph failed:\n" + traceback.format_exc())
        return False
