"""Output presets of the Render Queue panel.

A preset is a snapshot of one output's settings: container, encoders and the encoder
parameters by their command-line names (the names Autograph shows in the Render Manager's
tooltips and accepts in CompRenderFile.setProperty). A few ship with the panel; the user's own
are kept in %LOCALAPPDATA%\\Maxon\\Autograph-render_queue-presets.json.
"""
import json
import os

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
    def __init__(self):
        self._user = []
        self._load()

    def _load(self):
        """Read the user's presets; no file means none."""
        try:
            with open(_FILE, encoding="utf-8") as f:
                data = json.load(f)
            self._user = [p for p in data.get("presets", []) if isinstance(p, dict) and p.get("name") and p.get("container")]
        except (OSError, ValueError):
            self._user = []

    def _save(self):
        """Write the user's presets (the built-in ones are not stored)."""
        try:
            with open(_FILE, "w", encoding="utf-8") as f:
                json.dump({"presets": self._user}, f, indent=1)
        except OSError as e:
            log("presets: could not save: %s" % e)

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

    def remove(self, name):
        """Delete one of the user's presets. Returns False for a built-in one or an unknown
        name."""
        before = len(self._user)
        self._user = [p for p in self._user if p["name"] != name]
        if len(self._user) != before:
            self._save()
            return True
        return False
