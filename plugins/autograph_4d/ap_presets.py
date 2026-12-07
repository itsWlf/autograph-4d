"""Layer and effect presets: the file they are kept in.

A preset is a snapshot of one object's settings (a layer, a generator, a modifier), taken and
applied by ap_backend (`_snap_effect` / `_apply_snap`). It belongs to a kind of object (`key`,
for example "item:Layer2D" or "fx:Blur|Image|1") and is offered for objects of that kind only.
Since the Presets panel, a preset also says what it is (`kind`: "layer", "gen" or "mod"); older
presets do not, and the Presets panel works it out from the effect's class.
Presets are the user's, not the project's: one file for every project, in
%LOCALAPPDATA%\\Maxon\\Autograph-autograph_4d-presets.json.

Every panel uses the same store, `shared()`, so that a preset saved in one panel shows in the
others at once; `version` grows with every change, for panels that poll. A test points it at a
file of its own with `shared().use_file(path)`.
"""
import json
import os

from ap_files import write_json
from ap_log import DATA_DIR, log

_FILE = os.path.join(DATA_DIR, "Autograph-autograph_4d-presets.json")


class Presets:
    """The store: the presets in memory and in their file; every panel uses shared()."""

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
        """Read the file; entries that are not complete presets are dropped. No file means no
        presets."""
        try:
            with open(self._file, encoding="utf-8") as f:
                data = json.load(f)
            self._items = [p for p in data.get("presets", [])
                           if isinstance(p, dict) and p.get("id") and p.get("key") and p.get("name") and isinstance(p.get("data"), dict)]
        except (OSError, ValueError):
            self._items = []

    def _save(self):
        """Write every preset back. Returns False (and logs) when that fails; the file is then
        as it was (write_json). When the file system refused, the presets stay in memory and
        work until Autograph closes. When a value cannot be written as JSON, the change that
        brought it is dropped by reading the file again: left in memory it would make every
        later save fail too."""
        self.version += 1
        try:
            write_json(self._file, {"presets": self._items})
            return True
        except OSError as e:
            log("presets: could not save: %s" % e)
            return False
        except (TypeError, ValueError) as e:
            log("presets: could not save, the change is dropped: %s" % e)
            self._load()
            return False

    def all(self):
        """Every preset, in the order they were made."""
        return list(self._items)

    def for_key(self, key):
        """The presets for one kind of object, by name."""
        return sorted((p for p in self._items if p["key"] == key), key=lambda p: p["name"].lower())

    def get(self, pid):
        """The preset with this id, or None."""
        for p in self._items:
            if p["id"] == pid:
                return p
        return None

    def free_name(self, key, base):
        """A name not yet taken for this kind of object: "Blur 1", "Blur 2"..."""
        names = {p["name"].lower() for p in self._items if p["key"] == key}
        n = 1
        while ("%s %d" % (base, n)).lower() in names:
            n += 1
        return "%s %d" % (base, n)

    def add(self, key, name, icon, data, kind=""):
        """Store a preset; one of the same kind and name is replaced. Returns its id."""
        old = next((p for p in self._items if p["key"] == key and p["name"].lower() == name.lower()), None)
        if old is not None:
            old.update(name=name, icon=icon, data=data)
            if kind:
                old["kind"] = kind
            pid = old["id"]
        else:
            pid = 1 + max([int(p["id"]) for p in self._items] or [0])
            entry = {"id": pid, "key": key, "name": name, "icon": icon, "data": data}
            if kind:
                entry["kind"] = kind
            self._items.append(entry)
        return pid if self._save() else 0

    def set_kind(self, pid, kind):
        """Remember what a preset is ("layer", "gen", "mod") once it has been worked out."""
        p = self.get(pid)
        if p is not None and kind and p.get("kind") != kind:
            p["kind"] = kind
            self._save()

    def rename(self, pid, name):
        """Give a preset another name. Refused ("") when another preset of the same kind has
        it; returns the name used."""
        p = self.get(pid)
        name = (name or "").strip()
        if p is None or not name:
            return ""
        if any(q is not p and q["key"] == p["key"] and q["name"].lower() == name.lower() for q in self._items):
            return ""
        p["name"] = name
        self._save()
        return name

    def duplicate(self, pid):
        """A copy of a preset under a free name. Returns the new id (0: none)."""
        p = self.get(pid)
        if p is None:
            return 0
        base = p["name"].rstrip("0123456789").rstrip() or p["name"]
        return self.add(p["key"], self.free_name(p["key"], base), p.get("icon", ""), json.loads(json.dumps(p["data"])), p.get("kind", ""))

    def remove(self, pid):
        """Delete the preset with this id."""
        before = len(self._items)
        self._items = [p for p in self._items if p["id"] != pid]
        if len(self._items) != before:
            self._save()


_shared = []


def shared():
    """The one store every panel uses."""
    if not _shared:
        _shared.append(Presets())
    return _shared[0]
