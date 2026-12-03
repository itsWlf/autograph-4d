"""Layer and effect presets of the Attributes panel: the file they are kept in.

A preset is a snapshot of one object's settings (a layer, a generator, a modifier), taken and
applied by ap_backend (`_snap_effect` / `_apply_snap`). It belongs to a kind of object (`key`,
for example "item:Layer2D" or "fx:Blur|Image|1") and is offered for objects of that kind only.
Presets are the user's, not the project's: one file for every project, in
%LOCALAPPDATA%\\Maxon\\Autograph-autograph_4d-presets.json.
"""
import json
import os

from ap_log import DATA_DIR, log

_FILE = os.path.join(DATA_DIR, "Autograph-autograph_4d-presets.json")


class Presets:
    def __init__(self, path=None):
        self._file = path or _FILE
        self._items = []
        self._load()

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
        """Write every preset back. Returns False (and logs) when the file cannot be written."""
        try:
            with open(self._file, "w", encoding="utf-8") as f:
                json.dump({"presets": self._items}, f, indent=1)
            return True
        except (OSError, TypeError, ValueError) as e:
            log("presets: could not save: %s" % e)
            return False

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

    def add(self, key, name, icon, data):
        """Store a preset; one of the same kind and name is replaced. Returns its id."""
        old = next((p for p in self._items if p["key"] == key and p["name"].lower() == name.lower()), None)
        if old is not None:
            old.update(name=name, icon=icon, data=data)
            pid = old["id"]
        else:
            pid = 1 + max([int(p["id"]) for p in self._items] or [0])
            self._items.append({"id": pid, "key": key, "name": name, "icon": icon, "data": data})
        return pid if self._save() else 0

    def remove(self, pid):
        """Delete the preset with this id."""
        before = len(self._items)
        self._items = [p for p in self._items if p["id"] != pid]
        if len(self._items) != before:
            self._save()
