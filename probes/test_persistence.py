"""Test: what the panels keep in the workspace file and in the project file comes back as it
was, through real files, and choosing a workspace in the title bar does not end Autograph.

Why it exists: Autograph 2027.0 loses every text value a panel hands it in saveInWorkspace /
saveInProject (it comes back as random bytes) and can end over one when a workspace is loaded.
The plugin therefore packs its data into numbers (plugins/autograph_4d/ap_store.py). No other
test sends panel data through a real save, a real reopen or a real workspace switch.

What it does: opens the four panels, checks that each backend's own state can be packed,
then makes every backend save a known state full of text and records what Autograph hands
back: after a workspace switch (dropdown, "Standard"), after saving and reopening the project,
and after a second switch. Run: tools\\test-persistence.ps1. Output: probes/out/persistence."""
import copy
import json
import os
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or ".", "persistence")
os.makedirs(OUT, exist_ok=True)
FILE = os.path.join(OUT, "persistence.agp").replace(os.sep, "/")
WS_FILE = os.path.join(os.environ["LOCALAPPDATA"], "Maxon", "Autograph", "Workspaces", "Default.workspace")
LABELS = ["Attributes", "Outliner", "Sources", "Render Queue"]
ID_PREFIX = "com.wolfnimations.autograph."

report = {"steps": [], "errors": [], "checks": {}}
K = []
S = {"loads": {}}

# The states the backends are made to save: every kind of value, and texts of every kind
# (empty, short, longer than sixteen characters, not ASCII, inside lists and dicts).
WS_STATE = {"ratio": 0.25, "on": True, "count": 3, "name": "Übung 漢字", "empty": "",
            "long": "a text of more than sixteen characters " * 3, "list": ["position", "", "scale"],
            "nested": {"a key": ["b", 1, 2.5, False], "": "empty key"}}
PJ_STATE = {"order": {"<root>": ["Footage", "Main é"], "Footage": []}, "expanded": ["Footage"],
            "composition": "Main é", "items": [0, 1, 2], "flag": False}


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
        stack = [root] if root is not None else []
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


_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function toggle(label) {
        out = "not found"
        function walk(m, inside) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.checkable) {
                    e.toggle()
                    out = "toggled in: " + inside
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


def menu_toggle(label):
    """Toggle a panel's entry in the Panels menu (the plugin's sit in a sub-menu)."""
    btn = None
    for it in all_items():
        try:
            if it.property("text") == "Panels" and it.isVisible():
                c = clickable(it)
                if c is not None and c.metaObject().className().startswith("MenuBarButton"):
                    btn = c
                    break
        except Exception:
            pass
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(_MENU_HELPER), QUrl("test_persistence_menu.qml"))
    helper = comp.create()
    K.extend([comp, helper])
    helper.setProperty("button", btn)
    QMetaObject.invokeMethod(helper, "toggle", Q_ARG("QVariant", label))
    return str(helper.property("out"))


def click_item(it):
    """A left click in the middle of an item (synthetic mouse events to its window)."""
    win = it.window()
    pos = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
    for kind, buttons in ((QEvent.MouseMove, Qt.NoButton), (QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), Qt.LeftButton if kind != QEvent.MouseMove else Qt.NoButton, buttons, Qt.NoModifier)
        QCoreApplication.sendEvent(win, ev)


def panels_now():
    return [p.displayName for p in Autograph.app.getActiveProject().getPanels()]


def live():
    """The plugin's panel objects (init.py keeps them in _live_panels)."""
    return list(S["init"]["_live_panels"])


def name_of(p):
    return type(p).__name__


# ---------------------------------------------------------------------------------------------

def s_scene():
    proj = Autograph.app.getActiveProject()
    K.append(proj)
    S["proj"] = proj
    base = next(c for c in Autograph.CustomPanel.__subclasses__() if c.__name__ == "_Panel")
    S["init"] = base.__init__.__globals__
    S["store"] = S["init"]["ap_store"]
    for name in ("Main é", "Intro"):
        comp = proj.createComposition()
        comp.getProjectItem().setDisplayName(name)
        K.append(comp)
    step("panels at the start: %s" % panels_now())


def open_next():
    """Open the next of the four panels that is not in the layout yet (one per step)."""
    have = panels_now()
    for label in LABELS:
        if label not in have:
            step("Panels menu, %s: %s" % (label, menu_toggle(label)))
            return


def s_real_states():
    """Each backend's own state, as it is now, must go through the packing unharmed."""
    have = panels_now()
    check("four_panels_open", all(label in have for label in LABELS), str(have))
    store = S["store"]
    bad = []
    seen = {}

    def keys_are_text(v):
        if isinstance(v, dict):
            return all(isinstance(k, str) and keys_are_text(x) for k, x in v.items())
        if isinstance(v, (list, tuple)):
            return all(keys_are_text(x) for x in v)
        return True

    for p in live():
        states = [("workspace", store.WORKSPACE, p._backend.save_state())]
        if hasattr(p._backend, "save_project"):
            states.append(("project", store.PROJECT, p._backend.save_project()))
        for what, kind, state in states:
            seen["%s %s" % (name_of(p), what)] = state
            try:
                back = store.unpack(kind, json.loads(json.dumps(store.pack(kind, state))))
                if back != json.loads(json.dumps(state)):
                    bad.append("%s %s: came back as %r" % (name_of(p), what, back))
                if not keys_are_text(state):
                    bad.append("%s %s: a dict key that is no text (JSON turns it into one): %r" % (name_of(p), what, state))
            except Exception as e:
                bad.append("%s %s: %s: %s  (%r)" % (name_of(p), what, type(e).__name__, e, state))
    report["real_states"] = seen
    check("real_states_pack", not bad and len(seen) >= 7, "; ".join(bad) or str(sorted(seen)))


def s_fake():
    """From here on every backend saves the known states, and what it is given back is noted."""
    for p in live():
        who = name_of(p)
        b = p._backend
        S["loads"][who] = {"state": [], "project": []}
        ws, pj = dict(copy.deepcopy(WS_STATE), who=who), dict(copy.deepcopy(PJ_STATE), who=who)

        def make(who=who, ws=ws, pj=pj):
            return (lambda: copy.deepcopy(ws), lambda: copy.deepcopy(pj),
                    lambda data: S["loads"][who]["state"].append(copy.deepcopy(data)),
                    lambda data: S["loads"][who]["project"].append(copy.deepcopy(data)))
        b.save_state, save_project, b.load_state, load_project = make()
        if hasattr(b, "save_project"):
            b.save_project, b.load_project = save_project, load_project
        K.append(b)
    step("known states installed on %s" % sorted(S["loads"]))
    # a layout change makes Autograph save the workspace file now: close and reopen a panel of its own
    step("Panels menu, Text: %s" % menu_toggle("Text"))


def s_fake2():
    step("Panels menu, Text: %s" % menu_toggle("Text"))


def s_ws_file():
    """The workspace file must hold the packed states: no text value anywhere in our data."""
    data = json.load(open(WS_FILE, encoding="utf-8"))
    found, texts = [], []

    def text_values(v, path):
        if isinstance(v, str):
            texts.append(path)
        elif isinstance(v, dict):
            for k, x in v.items():
                text_values(x, path + "/" + k)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                text_values(x, "%s[%d]" % (path, i))

    def walk(v):
        if isinstance(v, dict):
            if str(v.get("PluginID", "")).startswith(ID_PREFIX):
                d = v.get("PyData")
                state = S["store"].unpack(S["store"].WORKSPACE, d)
                found.append((v["PluginID"][len(ID_PREFIX):], state))
                text_values(d, v["PluginID"][len(ID_PREFIX):])
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(data)
    ok = len(found) >= 4 and not texts and all(st is not None and st == dict(WS_STATE, who=n) for n, st in found)
    check("workspace_file_packed", ok, "panels %s, text values at %s" % ([(n, st is not None) for n, st in found], texts))


def counts():
    return {who: (len(v["state"]), len(v["project"])) for who, v in S["loads"].items()}


def click_dropdown():
    combo = next((it for it in all_items() if it.objectName() == "__TitleBar_workspacesComboBox"), None)
    if combo is None:
        raise RuntimeError("the workspace dropdown was not found")
    S["shown"] = combo.property("currentText")
    S["before"] = counts()
    click_item(combo)


def click_standard():
    hits = []
    for it in all_items():
        try:
            t = it.property("text")
        except Exception:
            continue
        if isinstance(t, str) and t.strip("* ") == "Standard" and it.isVisible():
            chain, q = [], it
            while q is not None and len(chain) < 6:
                chain.append(q.metaObject().className().split("_QMLTYPE")[0])
                q = q.parentItem()
            if any("Menu" in x for x in chain) and not any(x in ("ComboBox", "FloatingComboBox") for x in chain):
                hits.append(it)
    if not hits:
        raise RuntimeError("no \"Standard\" entry in the open list")
    step("dropdown showed %r; clicking \"Standard\"" % S.get("shown"))
    click_item(hits[0])
    step("the click returned")


def switched(name):
    """After a workspace switch: still alive (or this would not run), the panels are there,
    and every panel was handed its own workspace state again, unchanged."""
    have = panels_now()
    bad = []
    for who, v in S["loads"].items():
        got = v["state"][S["before"][who][0]:]
        if not got:
            bad.append("%s: not loaded" % who)
        elif any(g != dict(WS_STATE, who=who) for g in got):
            bad.append("%s: got %r" % (who, got[-1]))
    check(name, not bad and all(label in have for label in LABELS), "; ".join(bad) or str(have))


def s_switch1_check():
    switched("workspace_switch")


def s_save():
    S["before"] = counts()
    S["proj"].save(FILE, True)
    step("project saved: %d bytes" % os.path.getsize(FILE))
    S["proj"].close(False)
    step("project closed")


def s_open():
    Autograph.app.getActiveProject().open(FILE)
    step("project opened again; panels: %s" % panels_now())


def s_open_check():
    bad = []
    for who, v in S["loads"].items():
        ws = v["state"][S["before"][who][0]:]
        pj = [x for x in v["project"][S["before"][who][1]:] if x is not None]
        if any(g != dict(WS_STATE, who=who) for g in ws):
            bad.append("%s: workspace loader got %r" % (who, [g for g in ws if g != dict(WS_STATE, who=who)][-1]))
        if who in ("AttributesPanel", "PresetsPanel"):
            continue        # keep nothing in the project
        if not pj:
            bad.append("%s: no project data came back" % who)
        elif any(g != dict(PJ_STATE, who=who) for g in pj):
            bad.append("%s: project data came back as %r" % (who, pj[-1]))
    check("project_reopen", not bad, "; ".join(bad) or str(counts()))


def s_switch2_check():
    switched("workspace_switch_after_open")


def s_old():
    """Data of the time before the packing: the workspace loader takes its numbers, the
    project loader gets nothing, and neither is given one of the lost texts."""
    bad = []
    for p in live():
        who = name_of(p)
        v = S["loads"][who]
        n = len(v["state"])
        p.loadFromWorkspace({"ratio": 0.6, "on": False, "name": "\x00\x7f junk", "list": ["junk"], "unknown": 4})
        if v["state"][n:] != [{"ratio": 0.6, "on": False}]:
            bad.append("%s: old workspace data gave %r" % (who, v["state"][n:]))
        p.loadFromWorkspace({"order": {"a": ["junk"]}, "expanded": ["junk"]})      # old project data, handed to the wrong function
        p.loadFromWorkspace(None)
        p.loadFromWorkspace({})
        if len(v["state"]) != n + 1:
            bad.append("%s: the workspace loader took data that is not its own: %r" % (who, v["state"][n + 1:]))
        if hasattr(type(p._backend), "save_project"):      # the Attributes panel keeps nothing in the project
            m = len(v["project"])
            p.loadFromProject({"order": {"a": ["junk"]}, "expanded": ["junk"]})
            p.loadFromProject(None)
            if v["project"][m:] != [None, None]:
                bad.append("%s: old project data gave %r" % (who, v["project"][m:]))
    check("old_data", not bad, "; ".join(bad))


def s_finish():
    report["loads"] = counts()
    report["finished"] = True
    flush()
    try:
        Autograph.app.getActiveProject().close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(5000, s_scene), (500, open_next), (900, open_next), (900, open_next), (900, open_next), (1500, s_real_states),
         (300, s_fake), (900, s_fake2), (1200, s_ws_file),
         (300, click_dropdown), (900, click_standard), (3000, s_switch1_check),
         (500, s_save), (1500, s_open), (3000, s_open_check),
         (300, click_dropdown), (900, click_standard), (3000, s_switch2_check),
         (300, s_old), (300, s_finish)]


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
            if fn is s_finish:
                QCoreApplication.quit()
        run(i + 1)
    QTimer.singleShot(delay, go)


run()
