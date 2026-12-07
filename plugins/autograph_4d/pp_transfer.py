"""Presets as a file to hand on: what the Presets panel exports and imports.

One file holds any mix of presets (output settings, layers, generators, modifiers). It is JSON:

    {"format": "autograph-4d-presets", "version": 1,
     "presets": [{"type": "layer" | "gen" | "mod", "name": ..., "key": ..., "icon": ..., "data": {...},
                  "folders": [["Folder", "Sub-folder"], ...]},
                 {"type": "render", "name": ..., "preset": {...}, "folders": [...]}]}

`key`, `icon` and `data` are what ap_presets keeps for a layer or effect preset, `preset` what
rq_presets keeps for an output preset. `folders` lists the user's folders of the Presets panel
that hold the preset, each as its path of names; an import makes those folders again. Favourite
stars are not exported: they are the choice of whoever uses the presets.

An import never replaces a preset. One that is already there (same kind, name and settings) is
left alone and only filed into the folders; one whose name is taken by different settings comes
in as "Name 2".
"""
import json

from ap_files import write_json

FORMAT = "autograph-4d-presets"
VERSION = 1
EXTENSION = "ag4dpresets"
EFFECT_TYPES = ("layer", "gen", "mod")


def _folder_paths(lib, ref, cat):
    """The user's folders that hold a preset, each as its path of names from the top."""
    out = []
    for f in lib.all_folders():
        if f["cat"] != cat or ref not in f["items"]:
            continue
        names, at, guard = [f["name"]], f, 0
        while at and at["parent"] and guard < 64:
            at = lib.folder(at["parent"])
            guard += 1
            if at:
                names.insert(0, at["name"])
        out.append(names)
    return out


def document(infos, ap, rq, lib):
    """The export file's content for these presets (the Presets panel's infos)."""
    presets = []
    for info in infos:
        cat = info["cat"]
        if cat == "render":
            p = rq.get(info["name"])
            if p is None:
                continue
            entry = {"type": "render", "name": p["name"], "preset": json.loads(json.dumps(p))}
        else:
            p = ap.get(info.get("pid"))
            if p is None:
                continue
            entry = {"type": cat, "name": p["name"], "key": p["key"], "icon": p.get("icon", ""),
                     "data": json.loads(json.dumps(p["data"]))}
        folders = _folder_paths(lib, info["ref"], cat)
        if folders:
            entry["folders"] = folders
        presets.append(entry)
    return {"format": FORMAT, "version": VERSION, "presets": presets}


def write(path, infos, ap, rq, lib):
    """Write the presets to a file. Returns how many it holds; raises OSError when the file
    cannot be written."""
    doc = document(infos, ap, rq, lib)
    write_json(path, doc)
    return len(doc["presets"])


def read(path):
    """The entries of an export file that are complete presets. Raises OSError when the file
    cannot be read and ValueError when it is not a preset file of this plugin."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or doc.get("format") != FORMAT or not isinstance(doc.get("presets"), list):
        raise ValueError("not a preset file of Autograph 4D")
    out = []
    for e in doc["presets"]:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not e["name"].strip():
            continue
        if e.get("type") == "render":
            p = e.get("preset")
            if not isinstance(p, dict) or not p.get("container"):
                continue
        elif e.get("type") in EFFECT_TYPES:
            if not isinstance(e.get("key"), str) or not e["key"] or not isinstance(e.get("data"), dict):
                continue
        else:
            continue
        out.append(e)
    return out


def _free_name(name, taken):
    """`name`, or "name 2", "name 3"... whichever is not in `taken` (lower case)."""
    if name.lower() not in taken:
        return name
    n = 2
    while ("%s %d" % (name, n)).lower() in taken:
        n += 1
    return "%s %d" % (name, n)


def _folder_for(lib, cat, names):
    """The user's folder at this path of names in a category, made where it is missing.
    Returns its id (0 for an unusable path)."""
    parent = 0
    for name in names:
        if not isinstance(name, str) or not name.strip():
            return 0
        name = name.strip()
        found = next((f for f in lib.folders(cat, parent) if f["name"].lower() == name.lower()), None)
        parent = found["id"] if found else lib.add_folder(cat, name, parent)
    return parent


def take_in(entries, ap, rq, lib, into=0):
    """Add the entries of an export file to the stores. `into`: a user's folder (id) that gets
    every imported preset of its category as well. Returns (refs of the presets, in the file's
    order, how many of them were new, how many were there already)."""
    refs, new, old = [], 0, 0
    into_cat = (lib.folder(into) or {}).get("cat", "") if into else ""
    for e in entries:
        name = e["name"].strip()
        if e["type"] == "render":
            cat = "render"
            preset = json.loads(json.dumps(e["preset"]))
            same = rq.get(name)
            preset["name"] = name
            if same is not None and same == preset:
                old += 1
            else:
                preset["name"] = name = _free_name(name, {n.lower() for n in rq.names()})
                rq.store(preset)
                if rq.get(name) is None:
                    continue
                new += 1
            ref = "r:" + name
        else:
            cat = e["type"]
            peers = [p for p in ap.all() if p["key"] == e["key"]]
            same = next((p for p in peers if p["name"].lower() == name.lower()), None)
            if same is not None and same["data"] == e["data"]:
                pid = same["id"]
                old += 1
            else:
                name = _free_name(name, {p["name"].lower() for p in peers})
                kind = cat if cat in ("gen", "mod") else ""
                pid = ap.add(e["key"], name, e.get("icon") if isinstance(e.get("icon"), str) else "",
                             json.loads(json.dumps(e["data"])), kind)
                if not pid:
                    continue
                new += 1
            ref = "a:%d" % pid
        refs.append(ref)
        for names in e.get("folders") or ():
            if isinstance(names, list) and names:
                fid = _folder_for(lib, cat, names)
                if fid:
                    lib.add_items(fid, [ref])
        if into and cat == into_cat:
            lib.add_items(into, [ref])
    return refs, new, old
