"""What a button of a palette can do (plus edition), and doing it.

A command is a text, kept in the palettes' file:

    layer:<entryID>[#n][/<entryID>]   an entry of the Timeline's new-layer menu ("layer:newMeshMenu/cube")
    gen:<entryID>, mod:<entryID>      an entry of the menu bar's Generators / Modifiers menu
    tool:<name>                       one of the Viewer's tools, by its icon's name ("tool:Pen_Tool")
    preset:<id>                       one of the user's layer, generator or modifier presets
    project:comp|folder|audio         a new project item
    project:import[:<kind>]           Autograph's import dialog

Nothing here makes a layer by itself: Autograph's own menu entries are triggered
(qml/palette/PalNative.qml), so a button does what the menu does, undo included. A tool button
clicks the Viewer's own button for that tool (in every Viewer), and is lit while it is on. Presets go
through the Presets panel's code and imports through the Sources panel's, each by the panel that
is open or by an engine: a backend of that kind which never polls.
"""
import json
import os
import time
import traceback

import Autograph
from PySide6.QtCore import QMetaObject, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

import ap_live
import ap_presets
from ap_log import log

try:
    import pp_backend
except Exception:
    pp_backend = None       # init.py has logged why
try:
    import sp_backend
except Exception:
    sp_backend = None

_QML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml", "palette", "PalNative.qml")
_ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
SCAN_SECONDS = 4.0          # between two looks through the windows while a menu is missing
MENU_TEXT = {"gen": "generators", "mod": "modifiers"}
NO_TIMELINE = "This needs Autograph's Timeline panel in the layout (a tab that is not in front is enough)."
NO_VIEWER = "This needs Autograph's Viewer panel in the layout (a tab that is not in front is enough)."
# The Viewer's tools by their icons' names, as the buttons should read; a tool that is not
# listed here gets its button's tooltip, or its icon's name.
TOOL_LABELS = {"Select_Layer": "Select Layers", "Select_Shape": "Select Shapes", "Select_Move": "Move, Scale, Rotate",
               "Transform_3D": "3D Transform", "Text_Tool": "Text Tool", "Pen_Tool": "Pen Tool",
               "Motion_Lines": "Motion Path Tool", "Layout_Tool": "Layout Tool (Align)"}
NO_COMP = "Open a composition in the Timeline first."

# Everything QML holds is referenced from here; otherwise Autograph crashes on quit.
_s = {"native": None, "comp": None, "failed": False, "scanned": 0.0, "tools_scanned": 0.0, "pp": None, "pp_version": None,
      "sp": None, "said": [], "keep": [], "gone": False}

# How the new-layer menu is divided over the lists of "Add Button". A text is an entryID; [menu]
# is one of Autograph's sub-menus, under a heading. What is not named goes to the end of the first.
_G = "com.leftangle.AppLib."
LAYER_LISTS = [
    ("Layers", ["newEmptyLayer", "newAdjustmentLayer", "newAdjustmentLayer#1", "com.wolfnimations.nodegraph.newLayer",
                _G + "ShapeLayerRenderEffect", _G + "Designer", _G + "GetLayerImageGenerator"]),
    ("Shapes and Patterns", [_G + x for x in ("ConstantGenerator", "GradientGenerator", "MeshGradientGenerator", "CircleGenerator",
                                              "PolygonGenerator", "GridGenerator", "CheckerboardGenerator", "NoiseGenerator")]),
    ("3D", ["newCameraLayer", "newSceneLayer", "newMaterialLayer", ["newLightMenu"], ["newMeshMenu"]])]


def native():
    """The shared QML helper, or None (its load failure is logged once)."""
    if _s["native"] is None and not _s["failed"] and not _s["gone"]:
        comp = QQmlComponent(Autograph.app.getQmlEngine(), QUrl.fromLocalFile(_QML))
        obj = None if comp.isError() else comp.create()
        _s["comp"] = comp
        if obj is None:
            _s["failed"] = True
            log("palettes: the helper did not load: %s" % comp.errorString())
        _s["native"] = obj
    return _s["native"]


def _call(name, *args):
    """Call a function of the helper; its answer as text ("" when it raised or is not there)."""
    obj = native()
    if obj is None:
        return ""
    obj.setProperty("out", "")
    QMetaObject.invokeMethod(obj, name, *[Q_ARG("QVariant", a) for a in args])
    return str(obj.property("out") or "")


def _timeline():
    project = Autograph.app.getActiveProject()
    if project is None or project.isClosingProject() or project.loadingSerialization:
        return None
    return project.getLastFocusedTimelinePanel()


def _label():
    """The name of the Timeline used last: its menu acts on its own composition."""
    tl = _timeline()
    return str(tl.displayName) if tl is not None else ""


def look(now=False):
    """Find Autograph's menus when they are not known. (has a Timeline, has the effect menus)."""
    state = _call("state", _label())
    if ("timeline" not in state or "menus" not in state) and (now or time.monotonic() - _s["scanned"] > SCAN_SECONDS):
        _s["scanned"] = time.monotonic()
        first = True
        for win in QGuiApplication.topLevelWindows():
            root = win.property("contentItem")
            if root is not None:
                _call("scan", root, first)
                first = False
        state = _call("state", _label())
    return "timeline" in state, "menus" in state


# ------------------------------------------------------------------ engines of the other panels

def _say(text):
    _s["said"].append(str(text))


def _presets():
    """A Presets backend that knows every preset, up to date; None without that module."""
    if pp_backend is None or _s["gone"]:
        return None
    if _s["pp"] is None:
        eng = pp_backend.Backend()
        eng._timer.stop()
        eng._active = False
        eng.message.connect(_say)
        _s["pp"] = eng
    eng = _s["pp"]
    version = (ap_presets.shared().version, eng._menus.load())
    if version != _s["pp_version"]:
        eng._build_infos()
        _s["pp_version"] = version
    return eng


def _sources():
    """The open Sources panel's backend, else one of our own, looking at the Project panel."""
    if sp_backend is None or _s["gone"]:
        return None
    eng = ap_live.get("sources")
    if eng is None:
        if _s["sp"] is None:
            _s["sp"] = sp_backend.Backend()
            _s["sp"]._timer.stop()
            _s["sp"]._active = False
        eng = _s["sp"]
    eng._ensure_bridge()
    return eng


def release():
    """The project closes: nothing of it may be kept."""
    _s["keep"] = []
    for key in ("pp", "sp"):
        if _s[key] is not None:
            _s[key].release_handles()


def closing():
    """Autograph quits (every palette's backend calls this; the first one does it)."""
    if _s["gone"]:
        return
    _s["gone"] = True
    for key in ("pp", "sp"):
        if _s[key] is not None:
            _s[key].shutdown()
    if _s["native"] is not None:
        _s["native"].setProperty("addButtons", [])
        _s["native"].setProperty("menuButtons", [])
        _s["native"].setProperty("toolButtons", [])


# ------------------------------------------------------------------ what there is

def _item(cmd, label, icon, tip=""):
    return {"cmd": cmd, "label": label, "icon": icon, "tip": tip or label}


def _heading(label):
    return {"cmd": "", "label": label, "icon": "", "tip": ""}


def _layer_lists():
    tree = json.loads(_call("layers", _label()) or "[]")
    flat, seen = {}, {}
    for x in tree:
        n = seen.get(x["e"], 0)
        seen[x["e"]] = n + 1
        x["id"] = x["e"] + ("#%d" % n if n else "")
        if x["e"]:                  # "" = a heading of Autograph's
            flat[x["id"]] = x

    def kids(x, name):
        # "Point" alone says little on a button: the lights are "Point Light"
        light = x["e"] == "newLightMenu"
        return [_heading(name)] + [_item("layer:%s/%s" % (x["id"], k["e"]),
                                         k["t"] + " Light" if light and "light" not in k["t"].lower() else k["t"], k["i"])
                                   for k in x["k"]]
    out = []
    for title, plan in LAYER_LISTS:
        items = []
        for p in plan:
            x = flat.pop(p[0] if isinstance(p, list) else p, None)
            if x is not None:
                items += kids(x, x["t"]) if x["k"] else [_item("layer:" + x["id"], x["t"], x["i"])]
        out.append((title, items))
    rest = []
    for x in flat.values():
        rest += kids(x, x["t"]) if x["k"] else [_item("layer:" + x["id"], x["t"], x["i"])]
    if rest:
        out[0][1].extend([_heading("More")] + rest)
    return out


def effect_groups(kind):
    """The Generators ("gen") or Modifiers ("mod") menu as Autograph divides it:
    [(the category, its items)], in the menu's order."""
    groups = []

    def walk(entries, path):
        leaves = [e for e in entries if not e["k"] and e["e"]]
        if leaves:
            title = " › ".join(path) if path else "General"
            groups.append((title, [_item("%s:%s" % (kind, e["e"]), e["t"], e["i"], "%s (%s)" % (e["t"], title)) for e in leaves]))
        for e in entries:
            if e["k"]:
                walk(e["k"], path + [e["t"]])
    walk(json.loads(_call("effects", MENU_TEXT[kind]) or "[]"), [])
    return groups


def look_tools(now=False):
    """Find the Viewers' tool buttons when none is known. True when there are some."""
    if "tools" in _call("state", _label()):
        return True
    if now or time.monotonic() - _s["tools_scanned"] > SCAN_SECONDS:
        _s["tools_scanned"] = time.monotonic()
        first = True
        for win in QGuiApplication.topLevelWindows():
            root = win.property("contentItem")
            if root is not None:
                _call("scan", root, first)
                first = False
    return "tools" in _call("state", _label())


def tools_on():
    """The names of the Viewer's tools that are on right now."""
    return {n for n in _call("toolState").split(",") if n}


def _tool_list():
    if not look_tools(now=True):
        return []
    out = []
    for t in json.loads(_call("tools") or "[]"):
        label = TOOL_LABELS.get(t["n"]) or t["t"].strip() or t["n"].replace("_", " ")
        out.append(_item("tool:" + t["n"], label, t["i"], label + " (the Viewer's tool)"))
    return out


def _effect_list(kind):
    out = []

    def walk(entries, path):
        leaves = [e for e in entries if not e["k"] and e["e"]]
        if leaves:
            out.append(_heading(" › ".join(path)))
            out.extend(_item("%s:%s" % (kind, e["e"]), e["t"], e["i"], "%s (%s)" % (e["t"], path[0]) if path else e["t"]) for e in leaves)
        for e in entries:
            if e["k"]:
                walk(e["k"], path + [e["t"]])
    walk(json.loads(_call("effects", MENU_TEXT[kind]) or "[]"), [])
    return out


def preset_item(ref):
    """The button for a preset ("a:<id>", as the Presets panel names them), or None."""
    eng = _presets()
    info = eng._by_ref.get(ref) if eng is not None else None
    if info is None or info["cat"] not in ("layer", "gen", "mod"):
        return None
    return _item("preset:%d" % info["pid"], info["name"], info["icon"], info["tip"])


def _preset_list():
    eng = _presets()
    out = []
    for cat, title in (("layer", "Layer Presets"), ("gen", "Generator Presets"), ("mod", "Modifier Presets")):
        found = sorted((i for i in (eng._infos if eng is not None else []) if i["cat"] == cat), key=lambda i: i["name"].lower())
        if found:
            out.append(_heading(title))
            out.extend(preset_item(i["ref"]) for i in found)
    return out


def _project_list():
    out = [_item("project:comp", "New Composition", _ICONS + "Medias_Types/Composition"),
           _item("project:folder", "New Folder", _ICONS + "General/NewFolder"),
           _item("project:audio", "New Audio Mix", _ICONS + "ProjectWindow/Audio_Mix"),
           _item("project:import", "Import Files", _ICONS + "General/Import")]
    eng = _sources()
    kinds = eng.importMenu() if eng is not None else []
    if kinds:
        out.append(_heading("Import"))
        out.extend(_item("project:" + k["id"], k["label"], k["icon"] or _ICONS + "General/Import", "Import: " + k["label"]) for k in kinds)
    return out


def catalogue():
    """Everything a button can be: [(title of the list, [item or heading])]; a list with nothing
    in it is left out. A list that cannot be read is logged and left out too."""
    look(now=True)
    out = []
    for name, read in (("layers", _layer_lists), ("tools", lambda: [("Tools", _tool_list())]),
                       ("generators", lambda: [("Generators", _effect_list("gen"))]),
                       ("modifiers", lambda: [("Modifiers", _effect_list("mod"))]),
                       ("presets", lambda: [("Presets", _preset_list())]), ("project", lambda: [("Project", _project_list())])):
        try:
            out += [(title, items) for title, items in read() if items]
        except Exception:
            log("palettes: listing the %s failed:\n%s" % (name, traceback.format_exc()))
    return out


# ------------------------------------------------------------------ doing it

def needs_timeline(cmd):
    return cmd.startswith(("layer:", "gen:", "mod:"))


def is_tool(cmd):
    return cmd.startswith("tool:")


def run(cmd):
    """Do what a button says. Returns a message for the user, "" when there is nothing to say."""
    kind, _, arg = cmd.partition(":")
    if kind in ("layer", "gen", "mod"):
        return _run_menu(kind, arg)
    if kind == "tool":
        return _run_tool(arg)
    if kind == "preset":
        return _run_preset(arg)
    if kind == "project":
        return _run_project(arg)
    return "This version of the plugin does not know this button."


def _run_menu(kind, arg):
    has_timeline, _menus = look(now=True)
    if not has_timeline:
        return NO_TIMELINE
    tl = _timeline()
    if tl is None or tl.activeComposition is None:
        return NO_COMP
    if kind == "layer":
        result = _call("runLayer", _label(), arg)
    else:
        result = _call("runEffect", MENU_TEXT[kind], arg)
    if result == "ok":
        return ""
    if result == "off":
        return "Autograph does not offer this right now."
    log("palettes: %s:%s: %s" % (kind, arg, result or "failed"))
    return "Autograph's menu does not have this entry (any more)."


def _run_tool(arg):
    if not look_tools(now=True):
        return NO_VIEWER
    result = _call("runTool", arg)
    if result == "ok":
        return ""
    if result == "off":
        return "The Viewer does not offer this tool right now."
    log("palettes: tool:%s: %s" % (arg, result or "failed"))
    return "The Viewer does not have this tool (any more)."


def _run_preset(arg):
    eng = _presets()
    info = eng._by_ref.get("a:" + arg) if eng is not None else None
    if info is None:
        return "This preset was deleted."
    del _s["said"][:]
    if info["cat"] == "layer":
        eng._use_layer([info], None, "top")
    else:
        # The Attributes panel asks the Presets panel what the preset is: the engine stands in
        # for that panel when it is not open.
        stand_in = ap_live.get("presets") is None
        if stand_in:
            ap_live.register("presets", eng)
        try:
            eng._use_effect([info])
        finally:
            if stand_in:
                ap_live.unregister("presets", eng)
    return _s["said"][-1] if _s["said"] else ""


def _run_project(arg):
    project = Autograph.app.getActiveProject()
    if project is None or project.isClosingProject() or project.loadingSerialization:
        return "There is no project."
    if arg == "comp":
        comp = project.createComposition(None, True)
        _s["keep"].append(comp)     # a collected wrapper of something Autograph uses can crash it
        tl = project.getLastFocusedTimelinePanel()
        if tl is not None:
            tl.activeComposition = comp     # so that the next button has somewhere to put its layer
        return ""
    if arg == "folder":
        _s["keep"].append(project.createFolder(None, True))
        return "A new folder was added to the project."
    if arg == "audio":
        _s["keep"].append(project.createAudioMix(None, True))
        return "A new audio mix was added to the project."
    if arg.startswith("import"):
        eng = _sources()
        kinds = [k["id"].partition(":")[2] for k in eng.importMenu()] if eng is not None else []
        wanted = arg.partition(":")[2] or (kinds[0] if kinds else "")
        if wanted not in kinds:
            return "Importing needs Autograph's Project panel in the layout (a tab that is not in front is enough)."
        eng.importAs(wanted)
        return ""
    return "This version of the plugin does not know this button."
