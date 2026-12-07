"""The Presets panel's own data: favourites and the user's folders.

The presets themselves stay where they were (ap_presets: layer, generator and modifier presets;
rq_presets: output presets). This file only refers to them, so a preset in a folder is not a
copy, and taking it out of a folder does not delete it. A reference ("ref") is a string:

    "a:<id>"     a layer / generator / modifier preset (ap_presets, by id)
    "r:<name>"   an output preset of the Render Queue (rq_presets, by name; the built-in ones too)

Favourites are a set of refs. Folders belong to one category ("render", "layer", "gen",
"mod"), can sit inside another folder of the same category, keep their own order, and hold
refs in an order of their own:

    {"id": 3, "cat": "mod", "name": "Modifiers I like", "parent": 0, "items": ["a:12"]}

Kept for all projects in %LOCALAPPDATA%\\Maxon\\Autograph-autograph_4d-preset-library.json.
`shared()` is the one store; a test points it at a file of its own with `use_file(path)`.
"""
import json
import os

from ap_files import write_json
from ap_log import DATA_DIR, log

_FILE = os.path.join(DATA_DIR, "Autograph-autograph_4d-preset-library.json")
CATEGORIES = ("render", "layer", "gen", "mod")


class Library:
    """The favourites and user folders of the Presets panel, kept in one JSON file."""

    def __init__(self, path=None):
        self._file = path or _FILE
        self._favs = []
        self._folders = []
        self.version = 0
        self._load()

    def use_file(self, path):
        """Read and write another file from now on (tests)."""
        self._file = path or _FILE
        self._load()
        self.version += 1

    def _load(self):
        """Read the file. Folders of an unknown category, or whose parent is gone (at any depth),
        are dropped."""
        try:
            with open(self._file, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        self._favs = [str(r) for r in data.get("favorites", []) if isinstance(r, str)]
        folders = []
        for f in data.get("folders", []):
            if isinstance(f, dict) and f.get("id") and f.get("cat") in CATEGORIES and f.get("name"):
                folders.append({"id": int(f["id"]), "cat": f["cat"], "name": str(f["name"]),
                                "parent": int(f.get("parent") or 0),
                                "items": [str(r) for r in f.get("items", []) if isinstance(r, str)]})
        while True:     # dropping a folder orphans its sub-folders: repeat until nothing changes
            ids = {f["id"] for f in folders}
            kept = [f for f in folders if f["parent"] == 0 or f["parent"] in ids]
            if len(kept) == len(folders):
                break
            folders = kept
        self._folders = folders

    def _save(self):
        """Write the file; a failure is logged and leaves the file as it was (write_json)."""
        self.version += 1
        try:
            write_json(self._file, {"favorites": self._favs, "folders": self._folders})
        except (OSError, TypeError, ValueError) as e:
            log("preset library: could not save: %s" % e)

    # ------------------------------------------------------------------ favourites

    def is_fav(self, ref):
        return ref in self._favs

    def set_fav(self, refs, on):
        """Mark presets as favourites, or not."""
        changed = False
        for ref in refs:
            if on and ref not in self._favs:
                self._favs.append(ref)
                changed = True
            elif not on and ref in self._favs:
                self._favs.remove(ref)
                changed = True
        if changed:
            self._save()

    # ------------------------------------------------------------------ folders

    def folder(self, fid):
        return next((f for f in self._folders if f["id"] == fid), None)

    def folders(self, cat, parent=0):
        """The folders of a category directly inside `parent` (0: the top), in their order."""
        return [f for f in self._folders if f["cat"] == cat and f["parent"] == parent]

    def all_folders(self):
        return list(self._folders)

    def descendants(self, fid):
        """A folder's sub-folders at every depth."""
        out = []
        for f in self._folders:
            if f["parent"] == fid:
                out.append(f)
                out.extend(self.descendants(f["id"]))
        return out

    def add_folder(self, cat, name, parent=0):
        """A new folder at the end of its parent. Returns its id."""
        fid = 1 + max([f["id"] for f in self._folders] or [0])
        self._folders.append({"id": fid, "cat": cat, "name": name, "parent": int(parent or 0), "items": []})
        self._save()
        return fid

    def free_name(self, cat, parent=0, base="New Folder"):
        """``base``, or "base 2", "base 3"... whichever is not taken among the folders beside it."""
        names = {f["name"].lower() for f in self.folders(cat, parent)}
        if base.lower() not in names:
            return base
        n = 2
        while ("%s %d" % (base, n)).lower() in names:
            n += 1
        return "%s %d" % (base, n)

    def rename_folder(self, fid, name):
        """Rename a folder; False for an unknown id or an empty name."""
        f = self.folder(fid)
        name = (name or "").strip()
        if f is None or not name:
            return False
        f["name"] = name
        self._save()
        return True

    def remove_folder(self, fid):
        """Delete a folder and its sub-folders. The presets in them stay."""
        gone = {fid} | {f["id"] for f in self.descendants(fid)}
        before = len(self._folders)
        self._folders = [f for f in self._folders if f["id"] not in gone]
        if len(self._folders) != before:
            self._save()

    def move_folder(self, fid, target, where):
        """Move a folder before / after another folder (taking its parent), or into it (at the
        end). Refused for a folder of another category and for a drop into its own sub-tree."""
        f, t = self.folder(fid), self.folder(target)
        if f is None or t is None or f is t or t["cat"] != f["cat"]:
            return False
        if t["id"] in {x["id"] for x in self.descendants(fid)}:
            return False
        self._folders.remove(f)
        if where == "into":
            f["parent"] = t["id"]
            self._folders.append(f)
        else:
            f["parent"] = t["parent"]
            at = self._folders.index(t) + (1 if where == "after" else 0)
            self._folders.insert(at, f)
        self._save()
        return True

    def move_folder_to_top(self, fid):
        """Out of every folder, to the end of its category."""
        f = self.folder(fid)
        if f is None or f["parent"] == 0:
            return False
        self._folders.remove(f)
        f["parent"] = 0
        self._folders.append(f)
        self._save()
        return True

    def add_items(self, fid, refs, before=None):
        """Put presets into a folder (each once); ``before``: the ref they go in front of.
        Returns how many were new there."""
        f = self.folder(fid)
        if f is None:
            return 0
        refs = [r for r in refs if r]
        moving = [r for r in refs if r in f["items"]]
        new = [r for r in refs if r not in f["items"]]
        f["items"] = [r for r in f["items"] if r not in moving]
        at = f["items"].index(before) if before in f["items"] else len(f["items"])
        f["items"][at:at] = moving + new
        self._save()
        return len(new)

    def remove_items(self, fid, refs):
        """Take refs out of a folder (the presets stay)."""
        f = self.folder(fid)
        if f is None:
            return
        before = len(f["items"])
        f["items"] = [r for r in f["items"] if r not in refs]
        if len(f["items"]) != before:
            self._save()

    # ------------------------------------------------------------------ presets that change

    def forget(self, refs):
        """Presets that were deleted: out of the favourites and out of every folder."""
        refs = set(refs)
        changed = False
        if any(r in refs for r in self._favs):
            self._favs = [r for r in self._favs if r not in refs]
            changed = True
        for f in self._folders:
            if any(r in refs for r in f["items"]):
                f["items"] = [r for r in f["items"] if r not in refs]
                changed = True
        if changed:
            self._save()

    def rename_ref(self, old, new):
        """An output preset was renamed: its ref is its name."""
        changed = False
        if old in self._favs:
            self._favs[self._favs.index(old)] = new
            changed = True
        for f in self._folders:
            if old in f["items"]:
                f["items"][f["items"].index(old)] = new
                changed = True
        if changed:
            self._save()


_shared = []


def shared():
    """The one store every panel uses."""
    if not _shared:
        _shared.append(Library())
    return _shared[0]
