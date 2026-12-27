"""The palettes (plus edition): which buttons each of them holds, in one file for every project.

A palette is {"id", "name", "size", "buttons"}; `size` is one of SIZES; a button is
{"cmd", "label", "icon"}, where cmd says what a click does (pal_commands.py) and label and icon
are what the button shows (kept here, so that a palette looks the same while Autograph's panels
are not there to be asked). A line between two groups of buttons is {"cmd": "-"}.

File: %LOCALAPPDATA%\\Maxon\\Autograph-autograph_4d-palettes.json. It is first written when the
user changes something; until then there is the one palette DEFAULT_NAME. `shared()` is the
store every palette panel uses; `version` grows with every change. A test points it at a file of
its own with `use_file(path)`, or from the start with the environment variable AG4D_PALETTES.
"""
import copy
import json
import os
import shutil

from ap_files import write_json
from ap_log import DATA_DIR, log

_FILE = os.environ.get("AG4D_PALETTES") or os.path.join(DATA_DIR, "Autograph-autograph_4d-palettes.json")
SIZES = ("small", "medium", "large")
LINE = "-"
DEFAULT_NAME = "Create"

_ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
_GEN = "layer:com.leftangle.AppLib."


def _b(cmd, label, icon):
    return {"cmd": cmd, "label": label, "icon": _ICONS + icon}


_LINE = {"cmd": LINE}
_LAYERS = [
    _b("layer:newEmptyLayer", "Null (Empty Layer)", "Generators/Null"),
    _b("layer:newAdjustmentLayer", "Adjustment Layer", "Generators/Get_Layer_Image"), _LINE,
    _b(_GEN + "ShapeLayerRenderEffect", "Shapes", "Medias_Types/Vector_Still_Image"),
    _b(_GEN + "Designer", "Text", "Generators/Text"),
    _b(_GEN + "ConstantGenerator", "Constant", "Generators/Constant"),
    _b(_GEN + "GradientGenerator", "Gradient", "Generators/Gradient"),
    _b(_GEN + "CircleGenerator", "Circle", "Viewer/Tools/Shape/Path_Gen_Circle"),
    _b(_GEN + "PolygonGenerator", "Polygon", "Generators/Polygon"),
    _b(_GEN + "GridGenerator", "Grid", "Generators/Grid"),
    _b(_GEN + "CheckerboardGenerator", "Checkerboard", "Generators/Checkerboard"),
    _b(_GEN + "NoiseGenerator", "Noise", "Generators/2D_Noise"), _LINE,
    _b(_GEN + "Instancer", "Cloner", "Generators/Instancer")]
_3D = [
    _b("layer:newCameraLayer", "Camera", "Medias_Types/Camera"),
    _b("layer:newSceneLayer", "3D Asset", "Layer/Geometry_Layer"),
    _b("layer:newMaterialLayer", "Material", "Medias_Types/3D_Material"), _LINE,
    _b("layer:newLightMenu/point", "Point Light", "Medias_Types/Light_3D"),
    _b("layer:newLightMenu/directional", "Directional Light", "Medias_Types/Light_Distant"),
    _b("layer:newLightMenu/dome", "Dome Light", "Medias_Types/Light_Dome"),
    _b("layer:newLightMenu/spot", "Spot Light", "Medias_Types/Light_Disk"), _LINE,
    _b("layer:newMeshMenu/plane", "Plane", "Medias_Types/3D_Plane"),
    _b("layer:newMeshMenu/cube", "Cube", "Medias_Types/3D_Cube"),
    _b("layer:newMeshMenu/sphere", "Sphere", "Medias_Types/3D_Sphere"),
    _b("layer:newMeshMenu/cylinder", "Cylinder", "Medias_Types/3D_Cylinder"),
    _b("layer:newMeshMenu/cone", "Cone", "Medias_Types/3D_Cone")]
# What a new palette can start with: id -> (label in the menu, name of the palette, buttons)
SETS = {"all": ("Every Kind of Layer", DEFAULT_NAME, _LAYERS + [_LINE] + _3D),
        "2d": ("2D Layers", "2D Layers", _LAYERS),
        "3d": ("3D Objects and Lights", "3D", _3D),
        "empty": ("Empty", "Palette", [])}


def _clean(p):
    """A palette as read from the file with everything unusable left out, or None."""
    if not isinstance(p, dict) or isinstance(p.get("id"), bool) or not isinstance(p.get("id"), int) or p["id"] <= 0:
        return None
    buttons = []
    for b in p.get("buttons") if isinstance(p.get("buttons"), list) else []:
        if isinstance(b, dict) and b.get("cmd") == LINE:
            buttons.append({"cmd": LINE})
        elif isinstance(b, dict) and isinstance(b.get("cmd"), str) and b["cmd"]:
            buttons.append({"cmd": b["cmd"], "label": str(b.get("label") or b["cmd"]), "icon": str(b.get("icon") or "")})
    return {"id": p["id"], "name": str(p.get("name") or "Palette"),
            "size": p["size"] if p.get("size") in SIZES else "medium", "buttons": buttons}


class Palettes:
    """Every palette, in memory and in the file."""

    def __init__(self, path=None):
        self._file = path or _FILE
        self._items = []
        self.version = 0
        self._load()

    def use_file(self, path):
        """Read and write another file from now on (tests)."""
        self._file = path or _FILE
        self._load()
        self.version += 1

    def _load(self):
        self._items = []
        try:
            with open(self._file, encoding="utf-8") as f:
                data = json.load(f)
            seen = set()
            for p in data["palettes"]:
                p = _clean(p)
                if p is not None and p["id"] not in seen:
                    seen.add(p["id"])
                    self._items.append(p)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            # The next change writes the file anew: what could not be read is kept beside it.
            log("palettes: %s could not be read (%s: %s)" % (self._file, type(e).__name__, e))
            try:
                shutil.copyfile(self._file, self._file + ".unreadable")
            except OSError:
                pass
        if not self._items:
            self._items = [{"id": 1, "name": DEFAULT_NAME, "size": "medium", "buttons": copy.deepcopy(SETS["all"][2])}]

    def _save(self):
        self.version += 1
        try:
            write_json(self._file, {"palettes": self._items})
        except (OSError, TypeError, ValueError) as e:
            log("palettes: could not save: %s" % e)

    # ------------------------------------------------------------------ palettes

    def all(self):
        return list(self._items)

    def get(self, pid):
        return next((p for p in self._items if p["id"] == pid), None)

    def _free_name(self, base, but=None):
        names = {p["name"].lower() for p in self._items if p is not but}
        name, n = base, 2
        while name.lower() in names:
            name, n = "%s %d" % (base, n), n + 1
        return name

    def add(self, which="all"):
        """A new palette holding one of SETS. Returns its id."""
        _label, name, buttons = SETS.get(which) or SETS["all"]
        return self._append(name, "medium", buttons)

    def _append(self, name, size, buttons):
        pid = 1 + max(p["id"] for p in self._items)
        self._items.append({"id": pid, "name": self._free_name(name), "size": size, "buttons": copy.deepcopy(buttons)})
        self._save()
        return pid

    def duplicate(self, pid):
        p = self.get(pid)
        return self._append(p["name"], p["size"], p["buttons"]) if p is not None else 0

    def rename(self, pid, name):
        """Give a palette a name (a number is added when another one has it). Returns the name
        used, "" when nothing was changed."""
        p = self.get(pid)
        name = str(name or "").strip()
        if p is None or not name or name == p["name"]:
            return ""
        p["name"] = self._free_name(name, p)
        self._save()
        return p["name"]

    def remove(self, pid):
        """Delete a palette; the last one stays."""
        p = self.get(pid)
        if p is None or len(self._items) < 2:
            return False
        self._items.remove(p)
        self._save()
        return True

    def set_size(self, pid, size):
        p = self.get(pid)
        if p is not None and size in SIZES and p["size"] != size:
            p["size"] = size
            self._save()

    # ------------------------------------------------------------------ buttons

    def insert(self, pid, button, at=-1):
        """Add a button (or a line) at a place, at the end when `at` is outside the list."""
        p = self.get(pid)
        button = _clean({"id": 1, "buttons": [button]})["buttons"]
        if p is None or not button:
            return False
        p["buttons"].insert(at if 0 <= at <= len(p["buttons"]) else len(p["buttons"]), button[0])
        self._save()
        return True

    def take_out(self, pid, at):
        p = self.get(pid)
        if p is None or not 0 <= at < len(p["buttons"]):
            return False
        del p["buttons"][at]
        self._save()
        return True

    def move(self, pid, at, to):
        """Move the button at `at` in front of the one now at `to` (the length: to the end)."""
        p = self.get(pid)
        if p is None or not 0 <= at < len(p["buttons"]) or not 0 <= to <= len(p["buttons"]) or to in (at, at + 1):
            return False
        button = p["buttons"].pop(at)
        p["buttons"].insert(to - 1 if to > at else to, button)
        self._save()
        return True


_shared = []


def shared():
    """The one store every palette panel uses."""
    if not _shared:
        _shared.append(Palettes())
    return _shared[0]
