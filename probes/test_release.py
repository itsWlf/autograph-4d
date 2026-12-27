"""A built edition of a release, tried inside Autograph. tools/test-release.ps1 builds the
release, installs one edition and runs this with --exe_script, then does the same for the other.

What is checked is what makes an edition, not what the panels do (their own tests do that, and
can be run on a build: see tools/install-plugin.ps1):

- its name and version (ap_build.py), and the line that says so in the plugin's log;
- every panel's module loaded without an error, and the panels are offered in
  Panels > Autograph 4D; one of them is opened and loads;
- replace mode. The standard edition has nothing of it: no module, no files, no entry in the
  Autograph 4D menu, no host in Autograph's own panels. The plus edition has all of it, and
  on without a settings file: AG4D_TAKEOVER is "default" (as a user gets it) and
  AG4D_TAKEOVER_DIR an empty folder, so the user's own settings are neither read nor written.

Wanted: AG4D_EXPECT_EDITION ("standard" or "plus") and AG4D_EXPECT_VERSION. Writes
report_<edition>.json and <edition>.png to probes/out/release, closes the project without
saving and quits.
"""
import importlib.util
import json
import os
import sys
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QMetaObject, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

EDITION = os.environ.get("AG4D_EXPECT_EDITION", "")
VERSION = os.environ.get("AG4D_EXPECT_VERSION", "")
STORE_DIR = os.environ.get("AG4D_TAKEOVER_DIR", "")
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(sys.argv[0])), "release")
os.makedirs(OUT, exist_ok=True)
REPORT = os.path.join(OUT, "report_%s.json" % (EDITION or "unknown"))
for _old in (REPORT, os.path.join(OUT, "%s.png" % EDITION)):
    try:
        os.remove(_old)
    except OSError:
        pass

PANELS = ["Attributes", "Render Queue", "Outliner", "Sources", "Presets"]
NODE_GRAPH = "Node Graph"       # Autograph 2027.1 or newer
MODULES = ["ap_backend", "rq_backend", "ol_backend", "sp_backend", "pp_backend"]
MENU = "Autograph 4D"           # the sub-menu of the Panels menu, and the plugin's own menu in the menu bar
# what replace mode puts into the window, and into the plugin's menu
HOSTS = {"timeline": "outlinerRoot", "inspector": "attributesPanelRoot", "project": "sourcesRoot", "render": "renderQueueRoot"}
VIEWER_HOST = "ag4dHost_viewer"                 # the viewer layout's host inside Autograph's own Viewer
PLUS_MODULES = ("ap_takeover", "vw_backend", "pal_backend", "pal_commands", "pal_store")     # what the standard edition does not hold
PALETTE = "Palette"                             # the plus edition's panel that can be open several times
HOST_PREFIX, TOGGLE_NAME = "ag4dHost_", "ag4dTabToggle"
STOP_ENTRY = "Stop Replacing Autograph's Panels (from the next start)"
OPENED = ("Presets", "presetsRoot")     # the panel that is opened: no edition shows it inside a panel of Autograph's

report = {"edition": EDITION, "version": VERSION, "steps": [], "errors": [], "checks": {}}
K = []      # everything made here stays referenced
S = {}


def flush():
    with open(REPORT, "w", encoding="utf-8") as f:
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


def names(prefix):
    """The objectNames in the window that start with prefix."""
    found = set()
    for it in all_items():
        try:
            n = it.objectName()
        except Exception:
            continue
        if n.startswith(prefix):
            found.add(n)
    return sorted(found)


def named(name):
    return next((it for it in all_items() if it.objectName() == name), None)


_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    // every entry below the button, as "sub-menu / entry"
    function list() {
        var found = []
        function walk(m, path) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                var name = (path ? path + " / " : "") + e.text
                found.push(name)
                if (e.entries && e.entries.length)
                    walk(e, name)
            }
        }
        try { walk(button.model, ""); out = JSON.stringify(found) } catch (err) { out = "ERR " + err }
    }
    // tick the checkable entry of that text
    function toggle(label) {
        out = "not found"
        function walk(m) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.checkable) {
                    e.toggle()
                    out = "toggled"
                    return true
                }
                if (e.entries && e.entries.length && walk(e))
                    return true
            }
            return false
        }
        try { walk(button.model) } catch (err) { out = "ERR " + err }
    }
}
"""


def menu_button(title):
    """The button of that title in the menu bar, or None."""
    for it in all_items():
        try:
            if it.property("text") != title:
                continue
        except Exception:
            continue
        up = it
        while up is not None:
            if up.metaObject().className().startswith("MenuBarButton"):
                return up
            up = up.parentItem()
    return None


def menu(title, method="list", *args):
    """What the helper says about the menu of that title: its entries ("list"), or the result
    of ticking one ("toggle", label). None when the menu bar has no such menu."""
    button = menu_button(title)
    if button is None:
        return None
    if "helper" not in S:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_MENU_HELPER), QUrl("test_release_menu.qml"))
        S["helper"] = comp.create()
        K.extend([comp, S["helper"]])
    S["helper"].setProperty("button", button)
    QMetaObject.invokeMethod(S["helper"], method, *[Q_ARG("QVariant", a) for a in args])
    out = str(S["helper"].property("out"))
    return json.loads(out) if method == "list" and out.startswith("[") else out


# ---------------------------------------------------------------- steps

def s_edition():
    """The build says what it is, and everything it holds loaded."""
    import ap_build
    import ap_log
    check("edition", ap_build.EDITION == EDITION and EDITION in ("standard", "plus"), "built as %r, expected %r" % (ap_build.EDITION, EDITION))
    check("version", ap_build.VERSION == VERSION and VERSION != "", "built as %r, expected %r" % (ap_build.VERSION, VERSION))
    check("replace_mode_flag", ap_build.REPLACE_MODE == (EDITION == "plus"), ap_build.REPLACE_MODE)
    missing = [m for m in MODULES if m not in sys.modules]
    new_enough = (Autograph.VERSION_MAJOR, Autograph.VERSION_MINOR) >= (2027, 1)
    if new_enough and "ng_plugin" not in sys.modules:
        missing.append("ng_plugin")
    check("modules_loaded", not missing, "not loaded: %s" % missing)
    try:
        with open(ap_log.LOG_FILE, encoding="utf-8", errors="replace") as f:
            lines = [ln.rstrip() for ln in f]
    except (OSError, TypeError) as e:
        lines = ["log not read: %r" % e]
    bad = [ln[:200] for ln in lines if "import failed" in ln or "Traceback" in ln or "could not be started" in ln]
    check("log_clean", not bad, bad[:5])
    check("log_names_the_build", any(ap_build.title() in ln and EDITION in ln for ln in lines), lines[:4])
    S["new_enough"] = new_enough


def s_menus():
    """The panels are in Panels > Autograph 4D; the plugin's own menu has replace mode's entries
    in the plus edition only."""
    panels = menu("Panels") or []
    want = PANELS + ([NODE_GRAPH] if S.get("new_enough") else [])
    listed = [p for p in want if "%s / %s" % (MENU, p) in panels]
    check("panels_in_menu", listed == want, "in Panels > %s: %s of %s; the menu: %s" % (MENU, listed, want, [e for e in panels if MENU in e][:12]))
    palettes = [e for e in panels if PALETTE in e]
    if EDITION == "plus":
        check("plus_has_palettes", bool(palettes) and all(MENU in e for e in palettes), "the Panels menu's entries for palettes: %s" % palettes)
    else:
        check("standard_has_no_palettes", not palettes, palettes)
    own = menu(MENU)
    replace_entries = [e for e in (own or []) if "Replac" in e or "Autograph's View" in e]
    if EDITION == "plus":
        # the switch for the next start, and one entry per replaced panel and for the Viewer
        check("plus_menu_entries", STOP_ENTRY in replace_entries and len(replace_entries) == 6, "%s (the menu: %s)" % (replace_entries, own))
    else:
        check("standard_menu_has_no_replace_mode", not replace_entries, "%s (the menu: %s)" % (replace_entries, own))


def s_replace_mode():
    hosts, toggles = names(HOST_PREFIX), names(TOGGLE_NAME)
    folder = os.path.join(os.path.dirname(os.path.abspath(sys.modules["ap_build"].__file__)), "qml", "takeover")
    if EDITION != "plus":
        absent = {m: importlib.util.find_spec(m) is None and m not in sys.modules for m in PLUS_MODULES}
        check("standard_has_no_module", all(absent.values()), "modules of the plus edition that are not there: %s" % absent)
        check("standard_has_no_files", not os.path.exists(folder), folder)
        check("standard_replaces_nothing", not hosts and not toggles, "hosts %s, buttons %s" % (hosts, toggles))
        return
    import ap_takeover
    st, hub = ap_takeover.store(), ap_takeover.hub()
    check("plus_on_by_default", hub is not None and ap_takeover.active() and st.on(), "hub %r, on %s, data %s" % (hub, st.on(), st.data.get("on")))
    inside = bool(STORE_DIR) and os.path.normcase(os.path.abspath(st.settings_file)).startswith(os.path.normcase(os.path.abspath(STORE_DIR)))
    check("plus_test_keeps_out_of_the_users_files", st.files and inside and os.environ.get("AG4D_TAKEOVER") == "default",
          "files %s, settings %s, AG4D_TAKEOVER %r" % (st.files, st.settings_file, os.environ.get("AG4D_TAKEOVER")))
    check("plus_has_files", os.path.isfile(os.path.join(folder, "Host.qml")) and os.path.isfile(os.path.join(folder, "TabToggle.qml")), folder)
    check("plus_replaces_the_four_panels", [h for h in hosts if h != VIEWER_HOST] == sorted(HOST_PREFIX + k for k in HOSTS), hosts)
    viewer = named(VIEWER_HOST)
    check("plus_has_the_viewer_layout", viewer is not None and bool(viewer.property("arranged")) and named("ag4dViewerTop") is not None,
          "host %r, arranged %s, failure %r" % (viewer, viewer.property("arranged") if viewer is not None else None,
                                                viewer.property("failure") if viewer is not None else None))
    shown = {k: named(root) is not None for k, root in HOSTS.items()}
    check("plus_panels_loaded_inside", all(shown.values()), shown)
    check("plus_has_the_4d_buttons", len(toggles) >= 1 and sum(1 for it in all_items() if it.objectName() == TOGGLE_NAME) >= 1,
          "%d buttons named %s" % (sum(1 for it in all_items() if it.objectName() == TOGGLE_NAME), TOGGLE_NAME))


def s_open():
    """A panel of the plugin's own, opened from the Panels menu."""
    S["before"] = sum(1 for it in all_items() if it.objectName() == OPENED[1])
    step("Panels > %s: %s" % (OPENED[0], menu("Panels", "toggle", OPENED[0])))


def s_opened():
    now = sum(1 for it in all_items() if it.objectName() == OPENED[1])
    root = named(OPENED[1])
    check("panel_opens", S.get("before") == 0 and now == 1 and root is not None and root.property("backend") is not None,
          "%s items named %s before, %d after" % (S.get("before"), OPENED[1], now))
    try:
        cap = Autograph.app.getActiveProject().screenCaptureMainWindow()
        cap.waitUntilCaptured(10.0)
        if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
            cap.writeToFile(os.path.join(OUT, "%s.png" % EDITION))
            step("captured %s.png" % EDITION)
        else:
            step("no capture: %s" % cap.getErrorString())      # a picture for the eye: not a check
    except Exception:
        step("no capture: %s" % traceback.format_exc())


def s_stop():
    """Plus: "Stop Replacing..." is kept for the next start, in the settings file."""
    if EDITION != "plus":
        return
    import ap_takeover
    now = ap_takeover.toggle_setting()
    try:
        with open(ap_takeover.store().settings_file, encoding="utf-8") as f:
            saved = json.load(f)
    except Exception as e:
        saved = {"error": repr(e)}
    check("plus_stop_is_kept", now is False and saved.get("on") is False, "toggle gave %r, the file holds %s" % (now, str(saved)[:200]))


STEPS = [(s_edition, 9000), (s_menus, 500), (s_replace_mode, 2500), (s_open, 500), (s_opened, 3000), (s_stop, 500)]


def run(i=0):
    if i >= len(STEPS):
        finish()
        return
    fn = STEPS[i][0]
    try:
        fn()
        step(fn.__name__)
    except Exception:
        report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
        flush()
    QTimer.singleShot(STEPS[i + 1][1] if i + 1 < len(STEPS) else 300, lambda: run(i + 1))


def finish():
    report["finished"] = True
    flush()
    try:
        Autograph.app.getActiveProject().close(False)
    except Exception as e:
        report["errors"].append("close: %r" % e)
        flush()
    QTimer.singleShot(1000, QCoreApplication.quit)


flush()
QTimer.singleShot(STEPS[0][1], run)
