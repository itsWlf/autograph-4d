"""Autograph's own panels showing the plugin's panels ("replace mode").

A plugin cannot register a panel under the ID of one of Autograph's (registerPanelClass
refuses), and it cannot close or swap a native panel. But a native panel's content is a QML
item in the main window like any other, and a plugin may put an item of its own into it:

- ``Hub._scan`` (on a timer; the walk itself is done in QML) looks through the window for
  the content items of the Timeline, the Inspector, the Project panel and the Render Manager
  (told by their QML type names) and gives each one a child: ``qml/takeover/Host.qml``, which
  fills the panel and lies on top.
- Host.qml asks the hub for the backend and the QML file of the plugin's panel that belongs
  to that native panel, and loads it over an opaque background.
- Nothing of the native panel is taken away: it is complete and working below the host. The
  plugin's panels need it as their engine anyway, and the user can flip a panel back to
  Autograph's own view: the "4D" button the hub puts into the panel's tab bar
  (``qml/takeover/TabToggle.qml``; a switch in the host's corner where a tab bar has none), or
  the menu bar's entries for a whole kind (``setClassic``).

So the Timeline panel shows the Outliner, the Inspector shows Attributes, the Project panel
shows Sources and the Render Manager shows the Render Queue: in every layout, with no panel of
the plugin's own in the workspace.

The Viewer is a fifth kind with a host of another sort (``qml/takeover/ViewerHost.qml``,
``vw_backend.py``): it covers nothing and shows no panel of the plugin's, it rearranges the
Viewer's own controls. For the hub it is a kind like the others: found by the same scan, one
host and one backend per Viewer panel, the same "4D" button, its state kept in the same file.

The other way that was tried and is NOT used: changing the native panel's QML file while it
loads, with a URL interceptor on the QML engine. It works, but an interceptor written in
Python hangs Autograph as soon as an Autograph API call makes the engine load a QML file (the
engine's loader thread then waits for Python's lock, which the calling thread holds while it
waits for the loader). Never install a Python QQmlAbstractUrlInterceptor in Autograph.

A hosted panel is no Autograph.CustomPanel, so Autograph never asks it for its state. The hub
keeps both kinds of state in files of the plugin's own (``_Store``): the workspace state per
kind of panel, and the project data per project file path.

This module is part of the plus edition only (ap_build.py; init.py does not load it in the
standard one, whose release does not hold it). There replace mode is on until the user
switches it off: the check mark of ``4D > Replace Autograph's Panels (from the next start)`` in
the menu bar writes that to the settings file, and it takes effect at the next start. The environment variable
AG4D_TAKEOVER decides instead when it is set ("1" = every kind, "0" = none, a comma list of
kinds such as "timeline,viewer", or "default" = as a user gets it). The tests use it, and it keeps the user's files out
of it: nothing is read or written then, unless AG4D_TAKEOVER_DIR names a folder for the two
files.
"""
import json
import os
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QMetaObject, QObject, QTimer, QUrl, Q_ARG, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

import ap_files
import ap_live
from ap_log import log, DATA_DIR

_PLUGIN = os.path.basename(os.path.dirname(os.path.abspath(__file__)))
SETTINGS_FILE = os.path.join(DATA_DIR, "Autograph-%s-takeover.json" % _PLUGIN)
PROJECTS_FILE = os.path.join(DATA_DIR, "Autograph-%s-takeover-projects.json" % _PLUGIN)
PROJECTS_KEPT = 300         # project files whose panel data is remembered
ON_BY_DEFAULT = True        # replace mode without a settings file: the edition that holds this module is the one for it
SAVE_EVERY_MS = 2000
LOAD_GRACE_TICKS = 5        # looks (of SAVE_EVERY_MS) to wait for onProjectLoaded after a load is over
SCAN_FAST_MS = 100          # while Autograph starts: a native panel is covered as it appears
SCAN_SLOW_MS = 1000         # afterwards: a panel the user opens is covered within a second
SCAN_FAST_RUNS = 150        # fast scans after the first one that found a window (15 s)

# kind -> the QML type name of the native panel's content item (names carry a suffix such as
# "_QMLTYPE_753", so they are matched by their start), Autograph's name for the panel
NATIVE = {
    "timeline": ("CompositionPanelContent", "Timeline"),
    "inspector": ("PropertiesPanelContent", "Inspector"),
    "project": ("ProjectPanelContent", "Project panel"),
    "render": ("ExportPanelContent", "Render Manager"),
    "viewer": ("ViewerPanelContent", "Viewer"),
}
KINDS = list(NATIVE)
HOST_PREFIX = "ag4dHost_"   # objectName of a host: this prefix and its kind
TOGGLE_NAME = "ag4dTabToggle"   # objectName of the switch in a tab bar (takeover/TabToggle.qml)

# The look through the window is done in QML: walking the main window's eight thousand items
# from Python costs over 100 ms (a wrapper is made for each), in QML a few. `scan` tells the hub
# every native panel content that has no host among its children, and does not look inside a
# native panel (most of the window's items are in there).
_SCAN_QML = b"""
import QtQuick
QtObject {
    property string label: ""
    // Tells the hub each native panel content that has no host, or whose host sees no "4D"
    // button in the tab bar above it.
    function scan(root, hub, names, kinds, hostPrefix) {
        var stack = [root]
        while (stack.length) {
            var kids = stack.pop().children
            for (var i = 0; i < kids.length; ++i) {
                var k = kids[i]
                var text = "" + k
                var hit = -1
                for (var j = 0; j < names.length; ++j)
                    if (text.indexOf(names[j]) === 0) { hit = j; break }
                if (hit < 0) { stack.push(k); continue }
                var host = null
                var inside = k.children
                for (var c = 0; c < inside.length && !host; ++c)
                    if (("" + inside[c].objectName).indexOf(hostPrefix) === 0)
                        host = inside[c]
                var needsButton = !host || (host.backend !== null && !host.tabToggle)
                if (!host || needsButton)
                    hub.noteNative(kinds[hit], k, host !== null, needsButton)
            }
        }
    }
    // The tab bar a native panel sits under: tells the hub the row at the right end of that
    // bar (beside the sandwich button) and the tab view, when the row has no button yet.
    function tabBar(nativeRoot, hub, toggleName) {
        var view = nativeRoot.parent
        for (var up = 0; view && up < 12 && ("" + view).indexOf("WorkspacePanelTabView_") !== 0; ++up)
            view = view.parent
        if (!view || ("" + view).indexOf("WorkspacePanelTabView_") !== 0)
            return
        var stack = [view]
        while (stack.length) {
            var kids = stack.pop().children
            for (var i = 0; i < kids.length; ++i) {
                var k = kids[i]
                var text = "" + k
                if (text.indexOf("WorkspacePanelTabViewTabBarRightArea") === 0) {
                    var inside = k.children
                    for (var c = 0; c < inside.length; ++c)
                        if (inside[c].objectName === toggleName)
                            return
                    hub.noteTabBar(k, view)
                    return
                }
                if (text.indexOf("Panel_") !== 0)      // not into the panels themselves
                    stack.push(k)
            }
        }
    }
    // The label of the panel a native content item belongs to ("Timeline 1").
    function labelOf(nativeRoot) {
        label = ""
        try {
            var p = nativeRoot.parent ? nativeRoot.parent.panel : null
            label = p ? "" + p.label : ""
        } catch (e) { label = "" }
    }
}
"""


class _Store:
    """The takeover's files: which panels are replaced, each kind's workspace state, and the
    project data per project file. With AG4D_TAKEOVER set the user's files are not used: the
    files are those in AG4D_TAKEOVER_DIR, or none at all (tests). Its value says which kinds
    are replaced, or with "default" leaves that to the settings, as without it."""

    def __init__(self):
        env = os.environ.get("AG4D_TAKEOVER")
        folder = os.environ.get("AG4D_TAKEOVER_DIR") if env is not None else None
        self.files = env is None or bool(folder)
        self.settings_file = os.path.join(folder, os.path.basename(SETTINGS_FILE)) if folder else SETTINGS_FILE
        self.projects_file = os.path.join(folder, os.path.basename(PROJECTS_FILE)) if folder else PROJECTS_FILE
        self.data = {"on": ON_BY_DEFAULT, "kinds": {}, "state": {}}
        self.projects = {}
        if self.files:
            self.data = self._clean_settings(self._read(self.settings_file, self.data))
            self.projects = {k: v for k, v in self._read(self.projects_file, {}).items()
                             if isinstance(k, str) and isinstance(v, dict)}
        if env is not None and env.strip().lower() != "default":
            names = [k.strip() for k in env.split(",") if k.strip()]
            if env.strip() in ("1", "all"):
                names = KINDS
            self.data["on"] = any(k in KINDS for k in names)
            kinds = self.data.setdefault("kinds", {})
            for k in KINDS:
                kinds.setdefault(k, {})["on"] = k in names

    @staticmethod
    def _read(path, default):
        try:
            with open(path, encoding="utf-8") as f:
                got = json.load(f)
            if isinstance(got, dict):
                merged = dict(default)
                merged.update(got)
                return merged
        except FileNotFoundError:
            pass
        except Exception as e:
            log("takeover: %s is not readable (%s); starting without it" % (path, e))
        return default

    @staticmethod
    def _clean_settings(data):
        """The settings file's content in the shape the hub reads it: a file written by hand or
        by another version may hold anything, and a value of the wrong type would raise at
        every look (and while init.py is imported, which would take every panel down)."""
        on = data.get("on")
        kinds = data.get("kinds")
        state = data.get("state")
        return dict(data,
                    on=on if isinstance(on, bool) else ON_BY_DEFAULT,
                    kinds={k: v for k, v in kinds.items() if isinstance(v, dict)} if isinstance(kinds, dict) else {},
                    state=state if isinstance(state, dict) else {})

    def on(self, kind=None):
        if not self.data.get("on"):
            return False
        if kind is None:
            return True
        return bool((self.data.get("kinds") or {}).get(kind, {}).get("on", True))

    def kind(self, kind):
        return self.data.setdefault("kinds", {}).setdefault(kind, {})

    def save(self):
        if not self.files:
            return
        try:
            ap_files.write_json(self.settings_file, self.data)
        except Exception as e:
            log("takeover: settings not written: %s" % e)

    def save_projects(self):
        if not self.files:
            return
        try:
            keys = list(self.projects)
            for old in keys[:-PROJECTS_KEPT]:       # dicts keep insertion order: oldest first
                del self.projects[old]
            ap_files.write_json(self.projects_file, self.projects)
        except Exception as e:
            log("takeover: project data not written: %s" % e)


class Hub(QObject):
    """What Host.qml talks to: which panels are replaced, their backends, classic view.

    Every native panel that is replaced gets a host and a backend of its own (there can be
    several Timelines, Inspectors and Project panels), so each has its own "4D" button and
    each backend works through the native panel it sits in (``bind_native``). The first living
    one of a kind is that kind's main one: its state is the one kept in the files."""

    changed = Signal()              # hosts came or went: the tab bars' buttons look again
    classicSet = Signal(str, bool)  # every panel of a kind is to show Autograph's view, or not

    def __init__(self, store, panels, host_qml):
        super().__init__()
        self._store = store
        # the kinds replaced in this session: the menu entry that switches replace mode
        # changes the setting for the next start only
        self._on = {k for k in KINDS if k in panels and store.on(k)}
        self._panels = panels       # kind -> {"name", "make", "qml", "label", "project"} and, for a kind with a host of its own, "host", "shows"
        self._host_qml = host_qml
        self._components = {}       # a host's QML file -> its component, compiled when first needed
        self._scanner = None        # (component, object) of _SCAN_QML
        self._noted = []            # (kind, native content item, has a host, needs a button) of the running scan
        self._toggle_qml = os.path.join(os.path.dirname(host_qml), "TabToggle.qml")
        self._toggle_component = None
        self._toggle_failed = False     # TabToggle.qml could not be made: the corner switches stay
        self._toggles = []          # (button, its tab bar row, its tab view) of every living "4D" button
        self._tab_bar = None        # (row, tab view) the helper found for the panel being asked about
        self._hosts = []            # (host, its native panel's item) of every living host
        self._hosted = []           # one entry per replaced panel: kind, backend, host, native, state, project
        self._pending = None        # (kind, native item) of the host being made right now
        self._made = None           # the entry attach() made for it
        self._closing = False
        self._failed = False
        self._project_key = None
        self._loading = False       # a project file is being opened and project_loaded() has not come yet
        self._loading_ticks = 0     # looks of _tick since then with the load itself over
        self._fast_left = None      # fast scans left; None until a window was seen
        self._timer = QTimer(self)
        self._timer.setInterval(SAVE_EVERY_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(SCAN_FAST_MS)
        self._scan_timer.timeout.connect(self._scan)
        self._scan_timer.start()

    # ---- putting hosts into the native panels

    def _helper(self):
        """The QML helper that walks the window (made at the first use)."""
        if self._scanner is None:
            comp = QQmlComponent(Autograph.app.getQmlEngine())
            comp.setData(QByteArray(_SCAN_QML), QUrl("autograph4d_takeover_scan.qml"))
            scanner = None if comp.isError() else comp.create()
            if scanner is None:
                raise RuntimeError("the scan helper did not load: %s" % comp.errorString())
            self._scanner = (comp, scanner)
        return self._scanner[1]

    def _scan(self):
        """Timer: give every native panel that is to be replaced, and has no host yet, its
        host, and every tab bar above one its "4D" button. The QML engine is first touched
        here, never while init.py is imported."""
        if self._closing or self._failed:
            return
        try:
            project = Autograph.app.getActiveProject()
            if project is None or project.isClosingProject():
                return
            roots = [w.property("contentItem") for w in QGuiApplication.topLevelWindows()]
            roots = [r for r in roots if r is not None]
            if not roots:
                return
            if self._fast_left is None:
                self._fast_left = SCAN_FAST_RUNS
            elif self._fast_left > 0:
                self._fast_left -= 1
                if self._fast_left == 0:
                    self._scan_timer.setInterval(SCAN_SLOW_MS)
            helper = self._helper()
            kinds = [k for k in KINDS if self.wants(k)]
            names = [NATIVE[k][0] for k in kinds]
            self._noted = []
            for root in roots:
                QMetaObject.invokeMethod(helper, "scan", Q_ARG("QVariant", root), Q_ARG("QVariant", self),
                                         Q_ARG("QVariant", names), Q_ARG("QVariant", kinds), Q_ARG("QVariant", HOST_PREFIX))
            noted, self._noted = self._noted, []
            if any(not hosted for _k, _i, hosted, _b in noted):
                # A workspace switch rebuilds the native panels: the backends of the old ones
                # stop first, so that a new panel is not taken for a further one of its kind.
                self._drop_dead_hosts()
            for kind, item, hosted, needs_button in noted:
                if not hosted:
                    self._add_host(kind, item)
                if needs_button:
                    self._ensure_toggle(item)
        except Exception:
            self._failed = True
            log("takeover: scanning for Autograph's panels failed; they stay as they are:\n" + traceback.format_exc())

    @Slot(str, QObject, bool, bool)
    def noteNative(self, kind, item, hosted, needs_button):
        """Called by the scan for each native panel content that has no host, or whose host
        sees no "4D" button in the tab bar above it. Only written down here; hosts and
        buttons are made when the scan is over."""
        self._noted.append((kind, item, bool(hosted), bool(needs_button)))

    @Slot(QObject, QObject)
    def noteTabBar(self, row, tab_view):
        """Called by the helper's tabBar(): this tab bar row has no button yet."""
        self._tab_bar = (row, tab_view)

    def _ensure_toggle(self, native_root):
        """Give the tab bar above a replaced panel its "4D" button when it has none (a tab can
        be dragged to another group at any time). A host whose tab bar has the button hides
        its own corner switch. A button that cannot be made is logged once, and the hosts keep
        their corner switches: the panels are hosted all the same."""
        if self._toggle_failed:
            return
        self._tab_bar = None
        QMetaObject.invokeMethod(self._helper(), "tabBar", Q_ARG("QVariant", native_root), Q_ARG("QVariant", self),
                                 Q_ARG("QVariant", TOGGLE_NAME))
        found, self._tab_bar = self._tab_bar, None
        if found is not None:
            try:
                self._add_toggle(*found)
            except Exception:
                self._toggle_failed = True
                log("takeover: no \"4D\" button in the tab bars (the corner switches stay):\n" + traceback.format_exc())
                return
        for host, _native in self._hosts:           # the hosts look again for a button above them
            if _alive(host):
                host.setProperty("tabToggleCheck", int(host.property("tabToggleCheck") or 0) + 1)

    def _add_toggle(self, row, tab_view):
        """Put a "4D" button into this tab bar row, left of Autograph's own buttons there."""
        if self._toggle_component is None:
            comp = QQmlComponent(Autograph.app.getQmlEngine(), QUrl.fromLocalFile(self._toggle_qml))
            if comp.isError():
                raise RuntimeError(comp.errorString())
            self._toggle_component = comp
        toggle = self._toggle_component.createWithInitialProperties({"tabView": tab_view, "hub": self})
        if toggle is None:
            raise RuntimeError(self._toggle_component.errorString() or "TabToggle.qml gave no item")
        # the row's wrapper stays referenced with the button's (see _add_host)
        self._toggles = [t for t in self._toggles if _alive(t[0])] + [(toggle, row, tab_view)]
        first = row.childItems()
        toggle.setParentItem(row)
        toggle.setParent(row)
        if first:
            toggle.stackBefore(first[0])

    def _add_host(self, kind, native_root):
        qml = self._panels[kind].get("host") or self._host_qml     # most kinds share Host.qml
        component = self._components.get(qml)
        if component is None:
            component = QQmlComponent(Autograph.app.getQmlEngine(), QUrl.fromLocalFile(qml))
            if component.isError():
                raise RuntimeError(component.errorString())
            self._components[qml] = component
        self._pending, self._made = (kind, native_root), None
        try:
            host = component.createWithInitialProperties({"kind": kind, "nativeRoot": native_root, "hub": self})
        finally:
            self._pending = None
        if host is None:
            raise RuntimeError(component.errorString() or "%s gave no item" % os.path.basename(qml))
        # The wrapper of the native item stays referenced with the host's: once the host is
        # its child, PySide ends the host's wrapper when the parent's wrapper is collected,
        # although both items live on.
        self._hosts = [pair for pair in self._hosts if _alive(pair[0])] + [(host, native_root)]
        host.setParentItem(native_root)     # drawn inside the native panel, on top (its z)
        host.setParent(native_root)         # and destroyed with it
        # The host asked for its backend while it was being made (attach). What attach was
        # handed is a wrapper made for that one call, which does not stay valid: the entry
        # keeps this one, which does.
        made, self._made = self._made, None
        if made is not None:
            made["host"] = host
        self.changed.emit()     # the buttons in the tab bars look for their host again

    def native_label(self, native_root):
        """The label of the native panel a content item belongs to ("Timeline 1"): what the
        Python API calls that panel's displayName. '' when it cannot be read."""
        try:
            helper = self._helper()
            QMetaObject.invokeMethod(helper, "labelOf", Q_ARG("QVariant", native_root))
            return str(helper.property("label") or "")
        except Exception:
            return ""

    # ---- for Host.qml

    @Slot(str, result=bool)
    def wants(self, kind):
        """Whether the native panels of this kind are to show the plugin's panel."""
        return (not self._closing) and kind in self._on

    def _of_kind(self, kind):
        return [e for e in self._hosted if e["kind"] == kind]

    @Slot(str, QObject, result=QObject)
    def attach(self, kind, host):
        """A host is being made for a native panel of this kind and asks for its backend: a
        new one, told which native panel it belongs to before anything is loaded into it.
        Never raises (it is called from QML). A saved state or project data that cannot be
        taken back is logged and the panel starts without it; a backend that cannot be made
        or bound leaves no trace (the host then shows nothing)."""
        backend = None
        try:
            if not self.wants(kind):
                return None
            spec = self._panels[kind]
            native = self._pending[1] if self._pending is not None and self._pending[0] == kind else None
            backend = spec["make"]()
            bind = getattr(backend, "bind_native", None)
            if bind is not None and native is not None:
                bind(native, self.native_label)
        except Exception:
            log("takeover: attach(%s) failed:\n%s" % (kind, traceback.format_exc()))
            if backend is not None:
                _retired.append(backend)        # Autograph objects may already point at it
                try:
                    backend.shutdown()
                except Exception:
                    log("takeover: shutdown after the failed attach failed:\n" + traceback.format_exc())
            return None
        main = next(iter(self._of_kind(kind)), None)
        entry = {"kind": kind, "backend": backend, "host": host, "native": native, "state": None, "project": None}
        try:
            state = (self._store.data.get("state") or {}).get(kind)
            if isinstance(state, dict):
                backend.load_state(state)
        except Exception:
            log("takeover: the saved state of the %s panel was not taken back:\n%s" % (spec["label"], traceback.format_exc()))
        entry["state"] = _dump(_call(backend.save_state))
        if spec["project"]:
            try:
                if main is None:
                    self._load_project(entry)
                else:       # a further panel of the kind starts with what the main one has
                    backend.load_project(main["backend"].save_project())
            except Exception:
                log("takeover: project data for the %s panel not loaded:\n%s" % (spec["label"], traceback.format_exc()))
        ap_live.register(spec["name"], backend)
        self._hosted.append(entry)
        self._made = entry
        log("takeover: %s %s now shows %s" % (
            "the" if main is None else "another", NATIVE[kind][1], spec.get("shows") or "the %s panel" % spec["label"]))
        return backend

    def _drop_dead_hosts(self):
        """A native panel that was closed took its host along: its backend stops. Found here,
        on the timer, and not by a call from the dying item: at quit QML items die after
        Python has gone."""
        for entry in list(self._hosted):
            if _alive(entry["host"]):
                continue
            self._hosted.remove(entry)
            spec = self._panels[entry["kind"]]
            ap_live.unregister(spec["name"], entry["backend"])
            _retired.append(entry["backend"])       # Autograph objects may still point at it
            try:
                entry["backend"].shutdown()
            except Exception:
                log("takeover: shutdown of %s failed:\n%s" % (entry["kind"], traceback.format_exc()))
            log("takeover: a %s was closed; %s stopped" % (
                NATIVE[entry["kind"]][1], spec.get("shows") or "its %s panel" % spec["label"]))

    @Slot(str, result=str)
    def panelUrl(self, kind):
        return QUrl.fromLocalFile(self._panels[kind]["qml"]).toString() if kind in self._panels else ""

    @Slot(str, result=str)
    def label(self, kind):
        return self._panels[kind]["label"] if kind in self._panels else ""

    @Slot(str, result=str)
    def nativeLabel(self, kind):
        return NATIVE[kind][1] if kind in NATIVE else ""

    @Slot(str, result=bool)
    def classic(self, kind):
        """What a new panel of this kind starts with: Autograph's own view (True) or the
        plugin's. It is what was chosen last for a panel of the kind."""
        return bool(self._store.kind(kind).get("classic", False))

    @Slot(str, bool)
    def rememberClassic(self, kind, classic):
        """A panel was flipped with its own button: remembered as the kind's starting view."""
        self._store.kind(kind)["classic"] = bool(classic)
        self._store.save()

    @Slot(str, bool)
    def setClassic(self, kind, classic):
        """Every panel of the kind shows Autograph's own view, or the plugin's (the menu bar's
        entries)."""
        self.rememberClassic(kind, classic)
        self.classicSet.emit(kind, bool(classic))

    def show_classic(self, backend):
        """The panel this backend belongs to shows Autograph's own view (an "Edit in the
        Inspector" button). False when the backend is not one of a replaced panel."""
        for entry in self._hosted:
            if entry["backend"] is backend and _alive(entry["host"]):
                entry["host"].setProperty("classic", True)
                self.rememberClassic(entry["kind"], True)
                return True
        return False

    # ---- state

    def backends(self):
        """The backends of the hosted panels (for init.py's project-close and quit hooks)."""
        return [e["backend"] for e in self._hosted]

    def backend(self, kind):
        """The backend of the kind's main panel (the first living one), or None."""
        entry = next(iter(self._of_kind(kind)), None)
        return entry["backend"] if entry else None

    def hosted(self, kind):
        """(backend, host item) of every living replaced panel of the kind, the main one first."""
        return [(e["backend"], e["host"]) for e in self._of_kind(kind)]

    @staticmethod
    def _key():
        """What the open project's data is kept under: its file path, "" while it has none."""
        try:
            project = Autograph.app.getActiveProject()
            if project is None or project.isClosingProject():
                return None
            return os.path.normcase(os.path.normpath(project.getProjectFilePath())) if project.getProjectFilePath() else ""
        except Exception:
            return None

    def _load_project(self, entry):
        key = self._key()
        data = (self._store.projects.get(key) or {}).get(entry["kind"]) if key else None
        entry["backend"].load_project(data if isinstance(data, dict) else None)
        entry["project"] = _dump(entry["backend"].save_project())

    def project_loading(self):
        """A project file is about to be opened. Until project_loaded() nothing is written: as
        soon as the load is over the path is the new project's, while the panels do not have
        its data yet, and what they hold would be written over it."""
        self._loading, self._loading_ticks = True, 0

    def project_closed(self):
        """The project was closed and is empty again (File > New, or just before another one is
        opened), and the backends have dropped what they kept for it. What they hold now
        belongs to a project without a file: the starting point for what changes in it."""
        self._loading = False
        self._project_key = ""
        for entry in self._hosted:
            if self._panels[entry["kind"]]["project"]:
                entry["project"] = _dump(_call(entry["backend"].save_project))

    def project_loaded(self):
        """A project was opened: every hosted panel that keeps data in projects takes its own
        (a kind's further panels take what its main one got)."""
        self._loading = False
        self._project_key = self._key()
        for kind in KINDS:
            entries = self._of_kind(kind)
            if not entries or not self._panels[kind]["project"]:
                continue
            try:
                self._load_project(entries[0])
                for other in entries[1:]:
                    other["backend"].load_project(entries[0]["backend"].save_project())
            except Exception:
                log("takeover: project data for %s not loaded:\n%s" % (kind, traceback.format_exc()))

    def _save(self, entry):
        """Write the state of a kind's main panel when it changed since the last look."""
        kind = entry["kind"]
        if self._of_kind(kind)[0] is not entry:
            return
        backend = entry["backend"]
        state = backend.save_state()
        text = _dump(state)
        if text != entry["state"]:
            entry["state"] = text
            self._store.data.setdefault("state", {})[kind] = state
            self._store.save()
        if not self._panels[kind]["project"]:
            return
        key = self._key()
        if key is None:
            return
        data = backend.save_project()
        text = _dump(data)
        if text != entry["project"] or (key and key != self._project_key and data):
            entry["project"] = text
            if key:     # a project without a file keeps its data in the backend only
                per = self._store.projects.pop(key, {})
                per[kind] = data
                self._store.projects[key] = per     # moved to the end: the newest
                self._store.save_projects()

    def _tick(self):
        if self._closing:
            return
        try:
            project = Autograph.app.getActiveProject()
            if project is None or project.isClosingProject() or project.loadingSerialization:
                return
            if self._loading:
                # The load is over and project_loaded() has not come. Should it never come, the
                # panels take the project's data now: without that nothing would be kept again.
                self._loading_ticks += 1
                if self._loading_ticks < LOAD_GRACE_TICKS:
                    return
                log("takeover: no word that the project was loaded; its data is taken now")
                self.project_loaded()
            self._drop_dead_hosts()
            for entry in list(self._hosted):
                self._save(entry)
            self._project_key = self._key()
        except Exception:
            log("takeover: saving state failed:\n" + traceback.format_exc())

    def flush(self):
        """Before the project closes, while the backends still hold its data: write what
        changed. Nothing once Autograph quits (closing): the backends have dropped their data
        then, and writing it would replace what the files hold with empty lists."""
        if self._closing:
            return
        for entry in list(self._hosted):
            try:
                self._save(entry)
            except Exception:
                log("takeover: saving %s failed:\n%s" % (entry["kind"], traceback.format_exc()))

    def closing(self):
        """Autograph quits (called before the backends shut down): what changed is written,
        then no host gets a backend any more and nothing is written."""
        self.flush()
        self._closing = True
        self._timer.stop()
        self._scan_timer.stop()


def _call(fn):
    """fn(); an exception is logged and None returned."""
    try:
        return fn()
    except Exception:
        log("takeover: %s failed:\n%s" % (getattr(fn, "__qualname__", fn), traceback.format_exc()))
        return None


def _dump(value):
    try:
        return json.dumps(value, sort_keys=True, default=str)
    except Exception:
        return ""


def _alive(obj):
    try:
        return obj is not None and obj.objectName() is not None
    except Exception:
        return False


# Everything Autograph or the engine holds must stay referenced from module globals.
_state = {"store": None, "hub": None, "on": False}
_retired = []


def store():
    if _state["store"] is None:
        _state["store"] = _Store()
    return _state["store"]


def hub():
    return _state["hub"]


def active():
    """True when this session replaces native panels."""
    return _state["on"]


def install(panels, host_qml):
    """Called by init.py while it is imported. `panels`: kind -> {"name": ap_live name, "make":
    backend factory, "qml": the panel's QML file, "label": the panel's name, "project":
    whether it keeps data in projects}. Only starts the hub's timers: the window does not
    exist yet, and the QML engine must not be touched during the import. Never raises."""
    try:
        st = store()
        if not st.on() or not any(st.on(k) for k in KINDS if k in panels):
            return False
        _state["hub"] = Hub(st, panels, host_qml)
        _state["on"] = True
        log("takeover: on for %s" % ", ".join(sorted(k for k in KINDS if k in panels and st.on(k))))
        return True
    except Exception:
        log("takeover: could not be started:\n" + traceback.format_exc())
        return False


def setting():
    """Whether replace mode is on from the next start (what the menu entry's check mark shows)."""
    return bool(store().data.get("on"))


def set_setting(on):
    """The menu entry's check mark was clicked: replace mode on or off from the next start."""
    if setting() != bool(on):
        toggle_setting()
    return setting()


def toggle_setting():
    """Switch replace mode on or off for the next start."""
    st = store()
    st.data["on"] = not st.data.get("on")
    st.save()
    if st.files:
        log("takeover: replace mode will be %s at the next start of Autograph" % ("ON" if st.data["on"] else "off"))
    else:
        log("takeover: AG4D_TAKEOVER is set, so the setting was not written and the next start follows that variable")
    return st.data["on"]
