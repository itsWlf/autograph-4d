"""Output presets of the Render Queue panel.

A preset is a snapshot of one output's settings: container, encoders and the encoder
parameters by their command-line names (the names Autograph shows in the Render Manager's
tooltips and accepts in CompRenderFile.setProperty). A few ship with the panel; the user's own
are kept in %LOCALAPPDATA%\\Maxon\\Autograph-render_queue-presets.json.

The Render Queue and the Presets panel use the same store, `shared()`; `version` grows with
every change. A test points it at a file of its own with `shared().use_file(path)`.
"""
import json
import os

from ap_files import write_json
from ap_log import DATA_DIR, log

_FILE = os.path.join(DATA_DIR, "Autograph-render_queue-presets.json")

# Only settings that differ from Autograph's defaults for the container are listed.
BUILTIN = [
    {"name": "MP4 - H.264", "container": "mp4", "params": {}},
    {"name": "MOV - ProRes 422 HQ", "container": "mov", "video_encoder": "prores",
     "params": {"prores_profile": "PR_422HQ"}},
    {"name": "PNG sequence", "container": "png", "params": {}},
    {"name": "EXR sequence", "container": "exr", "params": {}},
    {"name": "WAV audio", "container": "wav", "params": {}},
]


class Presets:
    """The store: the built-in presets plus the user's, in memory and in their file; every panel
    uses shared()."""

    def __init__(self, path=None):
        self._file = path or _FILE
        self._user = []
        self.version = 0
        self._load()

    def use_file(self, path):
        """Read and write another file from now on (tests)."""
        self._file = path or _FILE
        self._load()
        self.version += 1

    def _load(self):
        """Read the user's presets; no file means none."""
        try:
            with open(self._file, encoding="utf-8") as f:
                data = json.load(f)
            self._user = [p for p in data.get("presets", []) if isinstance(p, dict) and p.get("name") and p.get("container")]
        except (OSError, ValueError):
            self._user = []

    def _save(self):
        """Write the user's presets (the built-in ones are not stored). A failure is logged
        and leaves the file as it was (write_json); a change whose values cannot be written as
        JSON is dropped by reading the file again, as in ap_presets."""
        self.version += 1
        try:
            write_json(self._file, {"presets": self._user})
        except OSError as e:
            log("presets: could not save: %s" % e)
        except (TypeError, ValueError) as e:
            log("presets: could not save, the change is dropped: %s" % e)
            self._load()

    def all(self):
        """User presets first (they may replace a built-in one of the same name)."""
        names = {p["name"] for p in self._user}
        return list(self._user) + [p for p in BUILTIN if p["name"] not in names]

    def names(self):
        """The names of all presets, the user's own first."""
        return [p["name"] for p in self.all()]

    def get(self, name):
        """The preset of this name, or None."""
        for p in self.all():
            if p["name"] == name:
                return p
        return None

    def is_user(self, name):
        """True for a preset the user saved (only those can be removed)."""
        return any(p["name"] == name for p in self._user)

    def store(self, preset):
        """Save a preset under its name, replacing one of the same name."""
        self._user = [p for p in self._user if p["name"] != preset["name"]]
        self._user.insert(0, preset)
        self._save()

    def rename(self, name, new):
        """Rename one of the user's presets. Refused ("") for a built-in one, an unknown name or
        a name that is taken; returns the new name."""
        new = (new or "").strip()
        p = next((x for x in self._user if x["name"] == name), None)
        if p is None or not new or (new != name and self.get(new) is not None):
            return ""
        p["name"] = new
        self._save()
        return new

    def duplicate(self, name):
        """A copy of any preset (a built-in one included) as a preset of the user's. Returns
        the new name."""
        p = self.get(name)
        if p is None:
            return ""
        n = 2
        while self.get("%s %d" % (name, n)) is not None:
            n += 1
        copy = json.loads(json.dumps(p))
        copy["name"] = "%s %d" % (name, n)
        self.store(copy)
        return copy["name"]

    def remove(self, name):
        """Delete one of the user's presets. Returns False for a built-in one or an unknown
        name."""
        before = len(self._user)
        self._user = [p for p in self._user if p["name"] != name]
        if len(self._user) != before:
            self._save()
            return True
        return False


_shared = []


def shared():
    """The one store every panel uses."""
    if not _shared:
        _shared.append(Presets())
    return _shared[0]
