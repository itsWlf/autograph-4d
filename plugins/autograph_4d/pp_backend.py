"""The Presets panel: every preset the user has saved, in four categories, with folders.

Two lists side by side. On the left the folders: per category
(Render settings, Layer Presets, Generators, Modifiers) a "Favorited" folder, an "All ...
Presets" folder and, below a line, the user's own folders. For generators and modifiers "All"
has sub-folders that follow Autograph's Generators / Modifiers menus (data type, category,
effect), each with the icon the menu shows, and only where presets exist. On the right the
presets of the folder chosen on the left, each with a star (favourite).

The presets live where the other panels keep them (ap_presets: layers, generators,
modifiers; rq_presets: Render Queue outputs). The favourites and the user's folders are this
panel's own (pp_library), and refer to presets by "ref" ("a:<id>" / "r:<name>").

What a preset does when it is used depends on its category and is done by the panel that
owns what it acts on, reached through ap_live:
- an output preset goes to the Render Queue's selected entries (a new output) or replaces the
  settings of its selected outputs (rq_backend.presets_to_selection);
- a layer preset makes a new layer in the open composition or in the compositions selected in
  the Sources panel (layer_from_preset, here);
- a generator / modifier preset goes onto the value selected in the Attributes panel
  (ap_backend.apply_preset_to_selection), or onto the input it is dropped on.

Drags out of the panel carry the refs under the mime type PRESET_MIME, one per line.
"""
import json
import time
import os
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QMetaObject, QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtQml import QQmlComponent

import ap_backend
import ap_catalog
import ap_live
import ap_native
import ap_parent
import ap_presets
import pp_library
import pp_transfer
import rq_presets
from ap_backend import Row, RowModel
from ap_log import log

POLL_MS = 250
MENU_READ_TRIES = 20        # polls (~5 s) that try to read the effect menus; the menu bar may not exist yet
HISTORY_MAX = 50            # folders remembered for Back
OPEN_ALL_DEPTH = 6          # levels of never-shown sub-folders that Expand All opens
DOUBLE_CLICK_S = 1.0        # a double click this soon after a click keeps the multi-selection
OTHER_ORDER = 999           # menu order of the fallback "Other" folder: after every real one
SPLIT_MIN, SPLIT_MAX, SPLIT_DEFAULT = 0.15, 0.85, 0.45     # share of the width taken by the folders
ICONS ="image://plugin-res/com.leftangle.AppLib/Icons/"
PRESET_MIME = "application/x-ag4d-preset"
CATS = ("render", "layer", "gen", "mod")
CAT_LABEL = {"render": "Render settings", "layer": "Layer Presets", "gen": "Generators", "mod": "Modifiers"}
ALL_LABEL = {"render": "All Render Presets", "layer": "All Layer Presets", "gen": "All Generator Presets",
             "mod": "All Modifier Presets"}
TYPE_LABEL = {"render": "Render Settings", "layer": "Layer Preset", "gen": "Generator", "mod": "Modifier"}
ALL_ICON = {"render": ICONS + "Panels/Panel_Renderer", "layer": ICONS + "Layer/Layer_2D",
            "gen": ICONS + "Params/Preset_Including_Generator", "mod": ICONS + "Params/Preset_Including_Modifiers"}
ITEM_ICON = {"render": ICONS + "RenderWindow/Start_Render", "layer": ICONS + "Panels/Presets/Apply_Preset",
             "gen": ICONS + "Panels/Presets/Apply_Preset", "mod": ICONS + "Panels/Presets/Apply_Preset"}
FOLDER_ICON = ICONS + "ProjectWindow/Folder"


def _norm(text):
    return "".join(str(text or "").split()).lower()


# ---------------------------------------------------------------------------------------------
# Autograph's Generators and Modifiers menus: where an effect sits, and with which icons.
#
# The menu bar's buttons are MenuBarButton items whose `model` is a tree of MenuEntry objects
# (text, entryID, icon.source, entries). Generators and Modifiers are organised by data type
# ("Image", "Numeric 2D"...), image modifiers also by category ("Blur And Sharpen"...), and a
# leaf's entryID is the effect's class ID with Autograph's own prefix
# ("com.leftangle.AppLib.BlurModifier" for the API's "Autograph.BlurModifier"). Read once, when
# the panel first needs it.

_MENU_QML = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function walk(m, depth) {
        var res = []
        var e = m ? m.entries : null
        for (var i = 0; e && i < e.length; ++i) {
            var x = e[i]
            var kids = (x.entries !== undefined && x.entries && x.entries.length > 0 && depth < 5) ? walk(x, depth + 1) : []
            res.push({ t: "" + x.text, i: "" + x.entryID, c: (x.icon && x.icon.source) ? "" + x.icon.source : "", k: kids })
        }
        return res
    }
    function dump() {
        try {
            var t = ""
            try { t = "" + button.text } catch (e0) {}
            out = JSON.stringify({ text: t, entries: walk(button.model, 0) })
        } catch (e) { out = "" }
    }
}
"""


class EffectMenus:
    """The two menus as {kind: [entry]}, entry = {t, i, c, k}, plus an index from a class
    name (the part after the last dot) to its path: [(text, icon, order), ...] from the data
    type down to the effect."""

    def __init__(self):
        self.menus = {}
        self._index = {}
        self._tries = 0
        self._keep = []

    @property
    def loaded(self):
        return bool(self.menus)

    def load(self):
        """Read the menus; tried on a few polls (the menu bar may not exist yet)."""
        if self.menus or self._tries > MENU_READ_TRIES:
            return bool(self.menus)
        self._tries += 1
        try:
            comp = QQmlComponent(Autograph.app.getQmlEngine())
            comp.setData(QByteArray(_MENU_QML), QUrl("autograph4d_effect_menus.qml"))
            helper = None if comp.isError() else comp.create()
            if helper is None:
                return False
            self._keep = [comp, helper]
            for it in ap_native.window_items():
                if not ap_native.class_name(it).startswith("MenuBarButton"):
                    continue
                helper.setProperty("button", it)
                QMetaObject.invokeMethod(helper, "dump")
                raw = str(helper.property("out") or "")
                if not raw:
                    continue
                data = json.loads(raw)
                kind = {"generators": "gen", "modifiers": "mod"}.get(_norm(data.get("text")))
                if kind:
                    self.menus[kind] = data.get("entries", [])
            helper.setProperty("button", None)
        except Exception:
            log("presets: reading the effect menus failed:\n" + traceback.format_exc())
        if self.menus:
            self._build_index()
        return bool(self.menus)

    def _build_index(self):
        """Index every leaf of the two menus by (kind, class name) -> its path from the data type
        down."""
        self._index = {}

        def walk(kind, entries, path):
            for order, e in enumerate(entries):
                step = (e["t"], e["c"], order)
                if e["k"]:
                    walk(kind, e["k"], path + [step])
                elif e["i"]:
                    self._index.setdefault((kind, e["i"].rsplit(".", 1)[-1]), path + [step])
        for kind, entries in self.menus.items():
            walk(kind, entries, [])

    def kind_of(self, class_ids):
        """"gen" or "mod" for an effect by its class IDs, when the menus know it."""
        for cid in class_ids or ():
            name = str(cid).rsplit(".", 1)[-1]
            for kind in ("mod", "gen"):
                if (kind, name) in self._index:
                    return kind
        return ""

    def path(self, kind, data):
        """The folders a preset of this effect goes into below "All": [(text, icon, order)]."""
        for cid in data.get("classIds") or ():
            hit = self._index.get((kind, str(cid).rsplit(".", 1)[-1]))
            if hit:
                return hit
        name, dtype = data.get("name", ""), data.get("dtype", "")
        # by name, in the data type's sub-menu first
        best = None
        for (k, _cls), path in self._index.items():
            if k == kind and path and path[-1][0] == name:
                if _norm(path[0][0]) == _norm(dtype):
                    return path
                best = best or path
        if best:
            return best
        return [(dtype or "Other", "", OTHER_ORDER), (name or "?", ap_catalog.effect_icon(kind, name, dtype), 0)]


# ---------------------------------------------------------------------------------------------
# Making a layer from a layer preset. The work is done by an Attributes backend that never
# polls (the same code that applies a preset in the Attributes panel); it is told the time and
# the Timeline for the call only.

_engine = []


def _apply_engine():
    """The Attributes backend (its timer stopped) that makes and snapshots layers for layer
    presets; made once."""
    if not _engine:
        eng = ap_backend.Backend()
        eng._timer.stop()
        _engine.append(eng)
    return _engine[0]


def layer_index(comp, where):
    """Where a new layer goes in the composition's stack (index 0 is the bottom): "top",
    "bottom", or a layer number as the Timeline shows it (1 = the top). A number past the last
    layer means the bottom."""
    n = comp.getNumLayers()
    if where == "top":
        return n
    if where == "bottom":
        return 0
    num = max(1, int(where))
    return n + 1 - num if num <= n else 0


def layer_from_preset(project, comp, preset, where="top", tl=None, keep=None):
    """A new layer in ``comp`` made from a layer preset, at ``where`` (see layer_index), with
    the preset's settings. Returns (layer, [what could not be made]). The caller opens the undo
    macro."""
    data = preset["data"]
    maker = getattr(Autograph, data.get("cls") or "Layer2D", None)
    if maker is None:
        return None, [data.get("cls") or "layer"]
    layer = maker()
    if keep is not None:
        keep.append(layer)
    comp.insertLayer(layer, layer_index(comp, where), True)
    if data.get("name"):
        layer.setDisplayName(data["name"])
    miss = []
    eng = _apply_engine()
    tl = tl or project.getLastFocusedTimelinePanel()
    try:
        eng._tl = tl
        eng._secs = tl.timecodeToSeconds(tl.currentTime) if tl is not None else 0.0
        eng._targets = [layer]
        eng._stack_comp = comp
        eng._macro = True           # the caller's undo step is open: the engine opens none
        eng._apply_snap(layer, data, 0, miss)
    finally:
        eng._tl = None
        eng._targets = []
        eng._stack_comp = None
        eng._macro = False
    return layer, miss


def snap_layer(layer, tl=None):
    """A layer preset's data for a layer (what the Attributes panel stores for a layer)."""
    eng = _apply_engine()
    try:
        eng._tl = tl
        eng._secs = tl.timecodeToSeconds(tl.currentTime) if tl is not None else 0.0
        return eng._snap_effect(layer)
    finally:
        eng._tl = None


def release_engine():
    """Let that engine drop its Autograph objects (Autograph is quitting)."""
    if _engine:
        try:
            _engine[0].release_handles()
        except Exception:
            log("presets: releasing the layer engine failed:\n" + traceback.format_exc())


# ---------------------------------------------------------------------------------------------

class Backend(QObject):
    """Everything Presets.qml talks to: the folder tree, the preset list, the selection, and
    using presets through the other panels."""
    changed = Signal()
    message = Signal(str)
    renameRequested = Signal(int, bool)      # uid, is a folder (left list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ap = ap_presets.shared()
        self._rq = rq_presets.shared()
        self._lib = pp_library.shared()
        self._menus = EffectMenus()
        self._tree = RowModel(self)
        self._items = RowModel(self)
        self._tsig = None
        self._isig = None
        self._key_uid = {}          # tree key -> uid
        self._ref_uid = {}          # preset ref -> uid
        self._uid = 0
        self._infos = []
        self._by_ref = {}
        self._info_ver = None
        self._open = {"cat:render", "cat:layer", "cat:gen", "cat:mod"}
        self._folder = ""           # key of the folder shown on the right
        self._isel = []             # selected refs, primary last
        self._anchor = ""
        self._back, self._fwd = [], []
        self._filter = ""
        self._ftype = ""
        self._split = SPLIT_DEFAULT
        self._ver = None
        self._compat = None         # what the Attributes panel has selected
        self._keep = []
        self._marquee_base = []     # the selection a rectangle selection adds to
        self._was_sel = None        # (time, selection) of a click that may start a double click
        self._active = True
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties

    treeRows = Property(QObject, lambda self: self._tree, constant=True)
    itemRows = Property(QObject, lambda self: self._items, constant=True)

    def _set_active(self, v):
        if bool(v) != self._active:
            self._active = bool(v)
            if self._active:
                self._poll()
    active = Property(bool, lambda self: self._active, _set_active, notify=changed)

    def _set_split(self, v):
        v = max(SPLIT_MIN, min(SPLIT_MAX, float(v)))
        if abs(v - self._split) > 1e-4:
            self._split = v
            self.changed.emit()
    split = Property(float, lambda self: self._split, _set_split, notify=changed)

    canBack = Property(bool, lambda self: bool(self._back), notify=changed)
    canForward = Property(bool, lambda self: bool(self._fwd), notify=changed)
    canUp = Property(bool, lambda self: bool(self._parent_key(self._folder)), notify=changed)
    folderPath = Property(str, lambda self: self._path_label(self._folder), notify=changed)
    folderKey = Property(str, lambda self: self._folder, notify=changed)
    folderIsCustom = Property(bool, lambda self: self._folder.startswith("folder:"), notify=changed)
    filterText = Property(str, lambda self: self._filter, notify=changed)
    filterType = Property(str, lambda self: self._ftype, notify=changed)
    types = Property("QVariantList", lambda self: self._types(), notify=changed)
    presetCount = Property(int, lambda self: len(self._infos), notify=changed)
    selectionCount = Property(int, lambda self: len(self._isel), notify=changed)
    targetHint = Property(str, lambda self: self._target_hint(), notify=changed)

    # ------------------------------------------------------------------ the methods init.py calls

    def release_handles(self):
        """The project closes: keep nothing of it."""
        self._keep = []

    def shutdown(self):
        self._timer.stop()
        self.release_handles()
        release_engine()

    def save_state(self):
        return {"split": self._split, "open": sorted(self._open), "folder": self._folder}

    def load_state(self, data):
        """Take back the workspace state: divider, open folders, the folder shown."""
        data = data or {}
        try:
            self._split = max(SPLIT_MIN, min(SPLIT_MAX, float(data.get("split", self._split))))
        except (TypeError, ValueError):
            pass
        if isinstance(data.get("open"), list):
            self._open = {str(k) for k in data["open"] if isinstance(k, str)}
        if isinstance(data.get("folder"), str) and self._valid_key(data["folder"]):
            self._folder = data["folder"]
        self._ver = None
        self.changed.emit()

    # ------------------------------------------------------------------ helpers

    def _guard(self, what, fn, *args):
        try:
            return fn(*args)
        except Exception:
            log("presets: %s failed:\n%s" % (what, traceback.format_exc()))
            return None

    def _project(self):
        try:
            return Autograph.app.getActiveProject()
        except Exception:
            return None

    def _next_uid(self):
        self._uid += 1
        return self._uid

    def _key_id(self, key):
        if key not in self._key_uid:
            self._key_uid[key] = self._next_uid()
        return self._key_uid[key]

    def _ref_id(self, ref):
        if ref not in self._ref_uid:
            self._ref_uid[ref] = self._next_uid()
        return self._ref_uid[ref]

    def _uid_key(self, uid):
        return next((k for k, u in self._key_uid.items() if u == uid), "")

    def _uid_ref(self, uid):
        return next((r for r, u in self._ref_uid.items() if u == uid), "")

    # ------------------------------------------------------------------ what the presets are

    def _ap_kind(self, p):
        """"layer", "gen" or "mod" for a preset of ap_presets."""
        if p["key"].startswith("item:"):
            return "layer"
        kind = p.get("kind")
        if kind in ("gen", "mod"):
            return kind
        data = p.get("data") or {}
        kind = self._menus.kind_of(data.get("classIds"))
        if not kind:
            kind = self._kind_by_class(data)
        if kind:
            self._ap.set_kind(p["id"], kind)
        return kind or "mod"

    def _kind_by_class(self, data):
        """"gen" / "mod" by asking Autograph which list holds the effect's class."""
        try:
            et = getattr(Autograph.Application.EffectType, data.get("dtype", ""))
            ids = set(data.get("classIds") or ())
            if ids & set(Autograph.app.getGeneratorsClassID(et)):
                return "gen"
            if ids & set(Autograph.app.getModifiersClassID(et)):
                return "mod"
        except Exception:
            pass
        return ""

    def _build_infos(self):
        """Every preset as a dict: ref, cat, name, icon, builtin, and for an effect its kind,
        data type and folder path."""
        infos = []
        for p in self._ap.all():
            cat = self._ap_kind(p)
            data = p.get("data") or {}
            info = {"ref": "a:%d" % p["id"], "cat": cat, "name": p["name"], "pid": p["id"],
                    "icon": p.get("icon") or ITEM_ICON[cat], "builtin": False, "dtype": data.get("dtype", ""),
                    "arity": data.get("arity", 1), "effect": data.get("name", "")}
            if cat in ("gen", "mod"):
                info["path"] = self._menus.path(cat, data)
                info["tip"] = "%s preset: %s (%s)" % (TYPE_LABEL[cat], info["effect"], info["dtype"])
                if not p.get("icon"):
                    info["icon"] = info["path"][-1][1] or ITEM_ICON[cat]
            else:
                info["tip"] = "Layer preset: %s" % (data.get("name") or p["name"])
            infos.append(info)
        for p in self._rq.all():
            user = self._rq.is_user(p["name"])
            infos.append({"ref": "r:" + p["name"], "cat": "render", "name": p["name"], "icon": ITEM_ICON["render"],
                          "builtin": not user, "dtype": "", "effect": "",
                          "tip": "Output preset: %s%s" % (p.get("container", ""), "" if user else " (comes with the panel)")})
        self._infos = infos
        self._by_ref = {i["ref"]: i for i in infos}

    def _types(self):
        out = [TYPE_LABEL[c] for c in CATS]
        dts = sorted({i["dtype"] for i in self._infos if i["dtype"]})
        return out + dts

    def _matches(self, info):
        if self._filter and self._filter.lower() not in info["name"].lower():
            return False
        if self._ftype:
            if self._ftype in TYPE_LABEL.values():
                return TYPE_LABEL[info["cat"]] == self._ftype
            return info["dtype"] == self._ftype
        return True

    # ------------------------------------------------------------------ the folders (left)

    def _cat_of_key(self, key):
        if key.startswith("folder:"):
            f = self._lib.folder(int(key[7:]))
            return f["cat"] if f else ""
        parts = key.split(":")
        return parts[1] if len(parts) > 1 else ""

    def _parent_key(self, key):
        """The folder around a folder, for "Up"."""
        if key.startswith("node:"):
            _n, cat, path = key.split(":", 2)
            if "/" in path:
                return "node:%s:%s" % (cat, path.rsplit("/", 1)[0])
            return "all:" + cat
        if key.startswith("folder:"):
            f = self._lib.folder(int(key[7:]))
            return "folder:%d" % f["parent"] if f and f["parent"] else ""
        return ""

    def _path_label(self, key):
        if not key:
            return ""
        parts = []
        k = key
        while k:
            parts.insert(0, self._folder_label(k))
            k = self._parent_key(k)
        return "%s  ›  %s" % (CAT_LABEL.get(self._cat_of_key(key), ""), "  ›  ".join(parts))

    def _folder_label(self, key):
        if key.startswith("fav:"):
            return "Favorited"
        if key.startswith("all:"):
            return ALL_LABEL.get(key[4:], "All")
        if key.startswith("node:"):
            return key.split(":", 2)[2].rsplit("/", 1)[-1]
        if key.startswith("folder:"):
            f = self._lib.folder(int(key[7:]))
            return f["name"] if f else ""
        return ""

    def _node_tree(self, cat):
        """The "All" sub-folders of generators or modifiers: nested dicts by path, each with
        its icon and menu order, made only for paths that hold presets."""
        root = {}
        for info in self._infos:
            if info["cat"] != cat:
                continue
            level = root
            for text, icon, order in info.get("path", []):
                node = level.setdefault(text, {"icon": icon, "order": order, "kids": {}, "count": 0})
                node["count"] += 1
                level = node["kids"]
        return root

    def _tree_flat(self):
        """(key, kind, cat, depth, label, icon, has_kids, extra) for every row on the left."""
        flat = []
        for cat in CATS:
            ckey = "cat:" + cat
            flat.append((ckey, "cat", cat, 0, CAT_LABEL[cat], "", True, 0))
            if ckey not in self._open:
                continue
            n_fav = sum(1 for i in self._infos if i["cat"] == cat and self._lib.is_fav(i["ref"]))
            n_all = sum(1 for i in self._infos if i["cat"] == cat)
            flat.append(("fav:" + cat, "fav", cat, 0, "Favorited", "", False, n_fav))
            nodes = self._node_tree(cat) if cat in ("gen", "mod") else {}
            akey = "all:" + cat
            flat.append((akey, "all", cat, 0, ALL_LABEL[cat], ALL_ICON[cat], bool(nodes), n_all))
            if nodes and akey in self._open:
                def walk(level, path, depth):
                    for text in sorted(level, key=lambda t: (level[t]["order"], t.lower())):
                        node = level[text]
                        p = path + [text]
                        key = "node:%s:%s" % (cat, "/".join(p))
                        flat.append((key, "node", cat, depth, text, node["icon"] or FOLDER_ICON, bool(node["kids"]), node["count"]))
                        if node["kids"] and key in self._open:
                            walk(node["kids"], p, depth + 1)
                walk(nodes, [], 1)
            flat.append(("line:" + cat, "line", cat, 0, "", "", False, 0))

            def folders(parent, depth):
                for f in self._lib.folders(cat, parent):
                    key = "folder:%d" % f["id"]
                    kids = bool(self._lib.folders(cat, f["id"]))
                    count = sum(1 for r in f["items"] if r in self._by_ref)
                    flat.append((key, "folder", cat, depth, f["name"], FOLDER_ICON, kids, count))
                    if kids and key in self._open:
                        folders(f["id"], depth + 1)
            folders(0, 0)
            flat.append(("space:" + cat, "space", cat, 0, "", "", False, 0))
        return flat

    def _refresh_tree(self):
        """Rebuild the folder list when its rows changed, else refresh only the row states that
        changed."""
        flat = self._tree_flat()
        sig = tuple((k, kind, d, lab, icon, kids) for k, kind, _c, d, lab, icon, kids, _n in flat)
        if sig != self._tsig:
            rows = []
            for k, kind, cat, depth, label, icon, kids, n in flat:
                uid = self._key_id(k)
                rows.append(Row(uid, kind, depth, None, k, {"id": uid, "key": k, "kind": kind, "cat": cat, "depth": depth,
                                                             "label": label, "icon": icon,
                                                             "custom": kind == "folder",
                                                             "takesDrop": kind in ("folder", "fav")}))
            for r, item in zip(rows, flat):
                r.state = self._tree_state(item)
            self._tree.reset(rows)
            self._tsig = sig
            return
        for i, (r, item) in enumerate(zip(self._tree.rows, flat)):
            st = self._tree_state(item)
            if st != r.state:
                r.state = st
                self._tree.touch(i, RowModel.StateRole)

    def _tree_state(self, item):
        key, kind, _cat, _d, label, _icon, kids, n = item
        return {"selected": key == self._folder, "expanded": key in self._open, "hasKids": kids,
                "count": n, "name": label}

    # ------------------------------------------------------------------ the presets (right)

    def _folder_infos(self, key):
        """The presets a folder shows, in its order (the user's folders) or by name."""
        if key.startswith("folder:"):
            f = self._lib.folder(int(key[7:]))
            return [self._by_ref[r] for r in (f["items"] if f else []) if r in self._by_ref]
        cat = self._cat_of_key(key)
        if key.startswith("fav:"):
            out = [i for i in self._infos if i["cat"] == cat and self._lib.is_fav(i["ref"])]
        elif key.startswith("all:"):
            out = [i for i in self._infos if i["cat"] == cat]
        elif key.startswith("node:"):
            path = key.split(":", 2)[2].split("/")
            out = [i for i in self._infos if i["cat"] == cat and [t for t, _c, _o in i.get("path", [])][:len(path)] == path]
        else:
            out = []
        return sorted(out, key=lambda i: i["name"].lower())

    def _shown_infos(self):
        return [i for i in self._folder_infos(self._folder) if self._matches(i)]

    def _refresh_items(self):
        """Rebuild the preset list when its rows changed, else refresh only the row states that
        changed."""
        infos = self._shown_infos()
        refs = [i["ref"] for i in infos]
        self._isel = [r for r in self._isel if r in self._by_ref]
        sig = tuple(refs)
        if sig != self._isig:
            rows = []
            for i in infos:
                uid = self._ref_id(i["ref"])
                rows.append(Row(uid, "preset", 0, None, i["ref"], {"id": uid, "ref": i["ref"], "cat": i["cat"]}))
            for r, i in zip(rows, infos):
                r.state = self._item_state(i)
            self._items.reset(rows)
            self._isig = sig
            return
        for k, (r, i) in enumerate(zip(self._items.rows, infos)):
            st = self._item_state(i)
            if st != r.state:
                r.state = st
                self._items.touch(k, RowModel.StateRole)

    def _item_state(self, i):
        sel = i["ref"] in self._isel
        return {"name": i["name"], "icon": i["icon"], "fav": self._lib.is_fav(i["ref"]), "builtin": i["builtin"],
                "selected": sel, "primary": sel and self._isel[-1] == i["ref"], "dim": self._dimmed(i),
                "tip": i.get("tip", "")}

    # ------------------------------------------------------------------ what the Attributes panel has selected

    def _attrs(self):
        return ap_live.get("attributes")

    def _poll_compat(self):
        """The inputs selected in the Attributes panel: [(slot type, takes a generator, takes
        modifiers)]; presets that fit none of them are shown darker."""
        b = self._attrs()
        sel = self._guard("attributes selection", b.selected_slots) if b is not None else None
        return tuple((s["slotType"], bool(s["canGen"]), bool(s["canMod"])) for s in (sel or []))

    def _fits(self, info, slot):
        stype, can_gen, can_mod = slot
        if (info["cat"] == "gen" and not can_gen) or (info["cat"] == "mod" and not can_mod):
            return False
        return bool(stype) and info["dtype"] == stype

    def _dimmed(self, info):
        if info["cat"] not in ("gen", "mod") or not self._compat:
            return False
        return not any(self._fits(info, s) for s in self._compat)

    def _target_hint(self):
        """A line under the list that says where a double click sends the chosen preset."""
        info = self._by_ref.get(self._isel[-1]) if self._isel else None
        cat = info["cat"] if info else self._cat_of_key(self._folder)
        if cat == "render":
            rq = ap_live.get("render queue")
            if rq is None:
                return "Open the Render Queue to use output presets."
            n_c, n_o = rq.preset_targets()
            return ("Double click: a new output on the %d selected entr%s." % (n_c, "y" if n_c == 1 else "ies")) if n_c else \
                   ("Double click: replaces the settings of the %d selected output%s." % (n_o, "" if n_o == 1 else "s")) if n_o else \
                   "Select entries or outputs in the Render Queue to use an output preset."
        if cat == "layer":
            return "Double click: a new layer on top of the open composition. Drag onto the Outliner to place it."
        if cat in ("gen", "mod"):
            if not self._compat:
                return "Select a value in the Attributes panel, or drag a preset onto an input."
            return "Double click: onto the value selected in the Attributes panel."
        return ""

    # ------------------------------------------------------------------ poll

    def _poll(self):
        if not self._active:
            return
        self._guard("poll", self._poll_impl)

    def _poll_impl(self):
        """One tick: re-read the preset stores and menus when they changed, keep the shown folder
        valid, read the Attributes selection, refresh both lists."""
        project = self._project()
        if project is not None and (project.loadingSerialization or project.isClosingProject()):
            return
        if ap_parent.busy():
            return      # a staged 2D / 3D switch is running: no panel reads Params meanwhile (ap_parent.busy)
        if not self._menus.loaded:
            self._menus.load()
        info_ver = (self._ap.version, self._rq.version, self._menus.loaded)
        if info_ver != self._info_ver:
            self._build_infos()
            self._info_ver = info_ver
        if not self._folder or not self._valid_key(self._folder):
            self._folder = "all:" + next((c for c in CATS if any(i["cat"] == c for i in self._infos)), "render")
        self._compat = self._poll_compat()
        ver = (info_ver, self._lib.version, self._folder, self._filter, self._ftype, tuple(sorted(self._open)),
               tuple(self._isel), self._compat)
        if ver != self._ver:
            self._ver = ver
            self._refresh_tree()
            self._refresh_items()
            self.changed.emit()

    @Slot()
    def refreshNow(self):
        """Read everything again now, shown or not (the tests; the poll only reads the stores and
        the other panels, so a hidden panel can do it too)."""
        self._ver = None
        self._info_ver = None
        self._guard("poll", self._poll_impl)

    # ------------------------------------------------------------------ slots: the folders

    @Slot(int)
    def selectFolder(self, uid):
        key = self._uid_key(uid)
        if key and not key.startswith(("cat:", "line:", "space:")):
            self._go(key)

    def _go(self, key, record=True):
        """Show a folder on the right (recorded for Back unless record is False) and open the
        folders around it."""
        if key == self._folder:
            return
        if record and self._folder:
            self._back.append(self._folder)
            del self._back[:-HISTORY_MAX]
            self._fwd = []
        self._folder = key
        self._isel = []
        # show it: open what is around it
        k = self._parent_key(key)
        while k:
            self._open.add(k)
            k = self._parent_key(k)
        self._open.add("cat:" + self._cat_of_key(key))
        self._poll()

    @Slot()
    def goBack(self):
        if self._back:
            self._fwd.append(self._folder)
            self._go(self._back.pop(), record=False)

    @Slot()
    def goForward(self):
        if self._fwd:
            self._back.append(self._folder)
            self._go(self._fwd.pop(), record=False)

    @Slot()
    def goUp(self):
        k = self._parent_key(self._folder)
        if k:
            self._go(k)

    @Slot()
    def goHome(self):
        """The category's "All" folder."""
        cat = self._cat_of_key(self._folder) or "render"
        self._go("all:" + cat)

    @Slot(int)
    def toggleOpen(self, uid):
        key = self._uid_key(uid)
        if key:
            if key in self._open:
                self._open.discard(key)
            else:
                self._open.add(key)
            self._poll()

    @Slot(bool)
    def openAll(self, on):
        """Expand or collapse every folder (the categories stay as they are)."""
        cats = {k for k in self._open if k.startswith("cat:")}
        if on:
            self._open = cats | {k for k in self._key_uid if k.startswith(("all:", "node:", "folder:"))}
            # nodes and folders that were never shown: open them through their tree
            for _ in range(OPEN_ALL_DEPTH):
                flat = self._tree_flat()
                more = {k for k, kind, _c, _d, _l, _i, kids, _n in flat if kids and kind != "cat"}
                if more <= self._open:
                    break
                self._open |= more
        else:
            self._open = cats
        self._poll()

    @Slot(int, result="QVariantList")
    def folderMenu(self, uid):
        """The right-click menu of a row on the left (0: nowhere in particular)."""
        key = self._uid_key(uid)
        kind = key.split(":", 1)[0] if key else ""
        out = []

        def add(i, label, icon="", off=False):
            out.append({"id": i, "label": label, "icon": icon, "sep": False, "off": off})
        if kind == "folder":
            add("new", "New Folder", ICONS + "General/NewFolder")
            add("newInside", "New Folder Inside", ICONS + "General/NewFolder")
            out.append({"id": "", "label": "", "sep": True})
            add("rename", "Rename…")
            f = self._lib.folder(int(key[7:]))
            if f and f["parent"]:
                add("toTop", "Move Out of Its Folder")
            add("delete", "Delete Folder…")
        elif kind in ("cat", "line", "space", "fav", "all", "node"):
            add("new", "New Folder", ICONS + "General/NewFolder")
        if kind in ("all", "node", "folder", "cat"):
            if out:
                out.append({"id": "", "label": "", "sep": True})
            add("expand", "Expand All")
            add("collapse", "Collapse All")
        if kind in ("cat", "fav", "all", "node", "folder"):
            out.append({"id": "", "label": "", "sep": True})
            n = len(self._export_infos(key))
            add("export", "Export Presets… (%d)" % n if n else "Export Presets…", ICONS + "General/Export", off=not n)
            add("import", "Import Presets Into This Folder…" if kind == "folder" else "Import Presets…", ICONS + "General/Import")
        return out

    @Slot(int, str)
    def folderAction(self, uid, arg):
        """Run an entry of the folder menu (folderMenu)."""
        key = self._uid_key(uid)
        cat = self._cat_of_key(key) if key else ""
        if arg in ("new", "newInside") and cat in CATS:
            parent = int(key[7:]) if arg == "newInside" and key.startswith("folder:") else 0
            if arg == "new" and key.startswith("folder:"):
                f = self._lib.folder(int(key[7:]))
                parent = f["parent"] if f else 0
            self.newFolder(cat, parent)
        elif arg == "toTop" and key.startswith("folder:"):
            self._lib.move_folder_to_top(int(key[7:]))
            self._poll()
        elif arg == "delete" and key.startswith("folder:"):
            self.deleteFolder(uid)
        elif arg in ("expand", "collapse"):
            self.openAll(arg == "expand")

    def newFolder(self, cat, parent=0):
        """Make a folder with a free name, open its parents and ask QML to start renaming it.
        Returns its id."""
        fid =self._lib.add_folder(cat, self._lib.free_name(cat, parent), parent)
        key = "folder:%d" % fid
        self._open.add("cat:" + cat)
        if parent:
            self._open.add("folder:%d" % parent)
        self._poll()
        self.renameRequested.emit(self._key_id(key), True)
        return fid

    @Slot(str, result=int)
    def newFolderIn(self, cat):
        """A new folder at the top of a category (used by the tests)."""
        return self.newFolder(cat) if cat in CATS else 0

    @Slot(int, str)
    def renameFolder(self, uid, name):
        key = self._uid_key(uid)
        if key.startswith("folder:") and self._lib.rename_folder(int(key[7:]), name):
            self._poll()

    @Slot(int)
    def deleteFolder(self, uid):
        """Delete one of the user's folders (and the folders in it). The presets stay."""
        key = self._uid_key(uid)
        if not key.startswith("folder:"):
            return
        if self._folder == key or self._folder in {"folder:%d" % f["id"] for f in self._lib.descendants(int(key[7:]))}:
            self._folder = "all:" + self._cat_of_key(key)
        self._lib.remove_folder(int(key[7:]))
        self._back = [k for k in self._back if self._valid_key(k)]
        self._fwd = [k for k in self._fwd if self._valid_key(k)]
        self._poll()

    def _valid_key(self, key):
        """False for a key of the user's folders whose folder is gone, or that does not parse
        (a damaged saved state)."""
        if not key.startswith("folder:"):
            return True
        try:
            return self._lib.folder(int(key[7:])) is not None
        except ValueError:
            return False

    @Slot(int, int, str, result=bool)
    def moveFolder(self, drag_uid, target_uid, where):
        """A folder dragged on the left: before / after / into another of the user's folders, or
        "top" (onto the line or the empty space of its category)."""
        a, b = self._uid_key(drag_uid), self._uid_key(target_uid)
        if not a.startswith("folder:"):
            return False
        if where == "top" or b.startswith(("line:", "space:")):
            if self._cat_of_key(b) != self._cat_of_key(a):
                return False
            ok = self._lib.move_folder_to_top(int(a[7:]))
        elif b.startswith("folder:"):
            ok = self._lib.move_folder(int(a[7:]), int(b[7:]), where)
        else:
            ok = False
        if ok and where == "into":
            self._open.add(b)
        self._poll()
        return bool(ok)

    @Slot(int, str, result=int)
    def dropOnFolder(self, uid, refs_text):
        """Presets dragged onto a row on the left: into one of the user's folders (they stay
        where they were too), or onto "Favorited". Only presets of the folder's category are
        taken. Returns how many."""
        key = self._uid_key(uid)
        refs = self._refs(refs_text)
        cat = self._cat_of_key(key)
        fits = [r for r in refs if r in self._by_ref and self._by_ref[r]["cat"] == cat]
        if refs and not fits:
            self.message.emit("These presets belong to another category.")
            return 0
        if key.startswith("fav:"):
            self._lib.set_fav(fits, True)
        elif key.startswith("folder:"):
            self._lib.add_items(int(key[7:]), fits)
        else:
            return 0
        self._poll()
        return len(fits)

    @Slot(int, str, result=bool)
    def canDropOnFolder(self, uid, refs_text):
        key = self._uid_key(uid)
        cat = self._cat_of_key(key)
        return key.startswith(("fav:", "folder:")) and any(
            r in self._by_ref and self._by_ref[r]["cat"] == cat for r in self._refs(refs_text))

    # ------------------------------------------------------------------ slots: the presets

    def _refs(self, text):
        return [r.strip() for r in str(text or "").splitlines() if r.strip()]

    def _sel_infos(self):
        return [self._by_ref[r] for r in self._isel if r in self._by_ref]

    def _listed(self, refs):
        """These presets in the order the list shows them (what is not shown goes last)."""
        place = {i["ref"]: k for k, i in enumerate(self._shown_infos())}
        return sorted(refs, key=lambda r: place.get(r, len(place)))

    def _use_infos(self, info):
        """What a use of this preset stands for: every selected preset of its category when it
        is one of several selected ones, in the list's order; else the preset alone."""
        if info["ref"] in self._isel and len(self._isel) > 1:
            return [self._by_ref[r] for r in self._listed(self._isel)
                    if r in self._by_ref and self._by_ref[r]["cat"] == info["cat"]]
        return [info]

    @Slot(bool)
    def marqueeBegin(self, additive):
        """A selection rectangle starts; with Ctrl it adds to what is selected."""
        self._marquee_base = list(self._isel) if additive else []

    @Slot("QVariantList")
    def marqueeSelect(self, uids):
        """The presets the rectangle covers right now (row ids, top to bottom)."""
        base = list(self._marquee_base or [])
        refs = [self._uid_ref(int(u)) for u in uids or []]
        sel = base + [r for r in refs if r and r not in base]
        if sel != self._isel:
            self._isel = sel
            if refs and refs[-1]:
                self._anchor = refs[-1]
            self._poll()

    @Slot()
    def marqueeEnd(self):
        self._marquee_base = []

    @Slot(int, bool, bool)
    def selectItem(self, uid, ctrl, shift):
        """A click on a preset: alone, Ctrl toggles, Shift selects the range from the anchor."""
        ref = self._uid_ref(uid)
        if not ref:
            return
        shown = [i["ref"] for i in self._shown_infos()]
        if shift and self._anchor in shown and ref in shown:
            a, b = sorted((shown.index(self._anchor), shown.index(ref)))
            self._isel = [r for r in shown[a:b + 1] if r != ref] + [ref]
        elif ctrl:
            if ref in self._isel:
                self._isel.remove(ref)
            else:
                self._isel.append(ref)
            self._anchor = ref
        else:
            # the first click of a double click on one of several selected presets: activate()
            # takes the selection back, so that the double click uses all of them
            self._was_sel = (time.monotonic(), list(self._isel)) if ref in self._isel and len(self._isel) > 1 else None
            self._isel = [ref]
            self._anchor = ref
        self._poll()

    @Slot()
    def clearSelection(self):
        if self._isel:
            self._isel = []
            self._poll()

    @Slot()
    def selectAll(self):
        self._isel = [i["ref"] for i in self._shown_infos()]
        self._poll()

    @Slot(str, bool, result=int)
    def keyNav(self, key, shift):
        """Up / Down in the list on the right. Returns the row to show."""
        shown = [i["ref"] for i in self._shown_infos()]
        if not shown:
            return -1
        cur = shown.index(self._isel[-1]) if self._isel and self._isel[-1] in shown else -1
        at = max(0, cur - 1) if key == "up" else min(len(shown) - 1, cur + 1)
        if shift and self._isel:
            self._isel = [r for r in self._isel if r != shown[at]] + [shown[at]]
        else:
            self._isel = [shown[at]]
            self._anchor = shown[at]
        self._poll()
        return at

    @Slot(int)
    def toggleFav(self, uid):
        """The star: favourite or not; with several selected (this one among them), all of them."""
        ref = self._uid_ref(uid)
        if not ref:
            return
        refs = list(self._isel) if ref in self._isel else [ref]
        self._lib.set_fav(refs, not self._lib.is_fav(ref))
        self._poll()

    @Slot(int, str)
    def renameItem(self, uid, name):
        """Rename a preset (layer / effect presets by id, the user's output presets by name;
        built-in ones are refused)."""
        ref = self._uid_ref(uid)
        info = self._by_ref.get(ref)
        if info is None or not str(name or "").strip():
            return
        if ref.startswith("a:"):
            if not self._ap.rename(info["pid"], name):
                self.message.emit("Another preset of this kind is already called \"%s\"." % name.strip())
        elif info["builtin"]:
            self.message.emit("The presets that come with the Render Queue cannot be renamed. Duplicate it first.")
        else:
            new = self._rq.rename(info["name"], name)
            if not new:
                self.message.emit("There is already an output preset called \"%s\"." % name.strip())
            else:
                self._lib.rename_ref(ref, "r:" + new)
                self._isel = ["r:" + new if r == ref else r for r in self._isel]
                self._ref_uid["r:" + new] = self._ref_uid.pop(ref, None) or self._next_uid()
                self._isig = None
        self._poll()

    @Slot(result="QVariantMap")
    def deleteQuestion(self):
        """What Delete would do to the selection: {"count", "remove": True when the presets are
        only taken out of the user's folder shown, "text": the question to ask, "builtin": how
        many built-in presets are left alone (when remove is False)}."""
        infos = self._sel_infos()
        own = [i for i in infos if not i["builtin"]]
        if self._folder.startswith("folder:"):
            return {"count": len(infos), "remove": True, "text": ""}
        names = ", ".join("\"%s\"" % i["name"] for i in own[:3]) + (" and %d more" % (len(own) - 3) if len(own) > 3 else "")
        return {"count": len(own), "remove": False, "builtin": len(infos) - len(own),
                "text": "Delete %s? It is removed from every folder. This cannot be undone." % names if own else ""}

    @Slot()
    def removeFromFolder(self):
        """Take the selected presets out of the user's folder shown on the right (they stay in
        "All")."""
        if self._folder.startswith("folder:") and self._isel:
            self._lib.remove_items(int(self._folder[7:]), list(self._isel))
            self._isel = []
            self._poll()

    @Slot(result=int)
    def deleteSelected(self):
        """Delete the selected presets for good (the built-in output presets cannot be)."""
        gone = []
        kept = 0
        for info in self._sel_infos():
            if info["ref"].startswith("a:"):
                self._ap.remove(info["pid"])
                gone.append(info["ref"])
            elif info["builtin"]:
                kept += 1
            elif self._rq.remove(info["name"]):
                gone.append(info["ref"])
        if gone:
            self._lib.forget(gone)
        if kept:
            self.message.emit("The presets that come with the Render Queue cannot be deleted.")
        self._isel = []
        self._poll()
        return len(gone)

    @Slot(result=int)
    def duplicateSelected(self):
        """Copy the selected presets (into the user's folder shown, too) and select the copies.
        Returns how many."""
        new = []
        for info in self._sel_infos():
            if info["ref"].startswith("a:"):
                pid = self._ap.duplicate(info["pid"])
                if pid:
                    new.append("a:%d" % pid)
            else:
                name = self._rq.duplicate(info["name"])
                if name:
                    new.append("r:" + name)
        self._poll()
        if self._folder.startswith("folder:") and new:
            self._lib.add_items(int(self._folder[7:]), new)
        self._isel = [r for r in new if r in self._by_ref] or self._isel
        self._poll()
        return len(new)

    @Slot(int, result=str)
    def beginDrag(self, uid):
        """A preset starts being dragged: the selection when it is part of it. Returns the
        drag's data (refs, one per line)."""
        ref = self._uid_ref(uid)
        if not ref:
            return ""
        refs = self._listed(self._isel) if ref in self._isel else [ref]
        return "\n".join(refs)

    @Slot()
    def endDrag(self):
        """A drag out of the list is over (QML says so; nothing is kept for it here)."""

    @Slot(str, int, str, result=bool)
    def moveInFolder(self, refs_text, target_uid, where):
        """Presets dragged inside the user's folder shown on the right: put them before / after
        another one."""
        if not self._folder.startswith("folder:"):
            return False
        refs = [r for r in self._refs(refs_text) if r in self._by_ref]
        target = self._uid_ref(target_uid)
        f = self._lib.folder(int(self._folder[7:]))
        if not refs or f is None or target not in f["items"] or target in refs:
            return False
        rest = [r for r in f["items"] if r not in refs]
        at = rest.index(target) + (1 if where == "after" else 0)
        before = rest[at] if at < len(rest) else None
        self._lib.remove_items(f["id"], refs)
        self._lib.add_items(f["id"], refs, before)
        self._poll()
        return True

    @Slot(str, result=str)
    def refsCategory(self, refs_text):
        """The category of the first preset in a drag's data (for the drop areas)."""
        for r in self._refs(refs_text):
            if r in self._by_ref:
                return self._by_ref[r]["cat"]
        return ""

    # ------------------------------------------------------------------ using a preset

    @Slot(int, result="QVariantList")
    def itemMenu(self, uid):
        """The right-click menu of a preset (acting on the selection when it is part of it)."""
        ref = self._uid_ref(uid)
        info = self._by_ref.get(ref)
        if info is None:
            return []
        if ref not in self._isel:
            self._isel = [ref]
            self._anchor = ref
            self._poll()
        many = len(self._isel) > 1
        out = []

        def add(i, label, icon="", off=False, sub=None):
            out.append({"id": i, "label": label, "icon": icon, "sep": False, "off": bool(off), "sub": sub or []})

        def line():
            if out and not out[-1]["sep"]:
                out.append({"id": "", "label": "", "sep": True})
        cat = info["cat"]
        if cat == "render":
            rq = ap_live.get("render queue")
            n_c, n_o = rq.preset_targets() if rq is not None else (0, 0)
            add("rqAdd", "Add to All Selected Queue Items" + (" (%d Outputs Each)" % len(self._use_infos(info)) if many else ""),
                ICONS + "Params/Add_Element", off=not n_c)
            add("rqReplace", "Replace Current Selected Outputs", ICONS + "Panels/Presets/Apply_Preset", off=not n_o or many)
        elif cat == "layer":
            comps = self._sources_comps()
            add("layerTop", "Add to Top of Open Composition", ICONS + "Medias_Types/Composition", off=self._open_comp() is None)
            line()
            add("compsTop", "Add to Top of Selected Comps", off=not comps)
            add("compsBottom", "Add to Bottom of Selected Comps", off=not comps)
            add("compsAt", "Add as Layer # of Selected Comps…", off=not comps)
        else:
            use = self._use_infos(info) if cat == "mod" else [info]
            fits = bool(self._compat) and any(not self._dimmed(i) for i in use)
            add("apply", "Apply to Selected Value" if len(use) == 1 else "Apply to Selected Value as a Stack (%d)" % len(use),
                ICONS + "Panels/Presets/Apply_Preset", off=not fits)
        line()
        fav = self._lib.is_fav(ref)
        add("fav", "Remove from Favorites" if fav else "Add to Favorites", _star_url(not fav))
        add("rename", "Rename…", off=many or info["builtin"])
        add("duplicate", "Duplicate")
        folders = [f for f in self._lib.all_folders() if f["cat"] == cat]
        if folders:
            add("toFolder", "Add to Folder", FOLDER_ICON,
                sub=[{"id": "into:%d" % f["id"], "label": self._folder_path_name(f), "icon": FOLDER_ICON, "sep": False,
                      "off": False} for f in folders])
        line()
        add("export", "Export Preset…" if not many else "Export Presets… (%d)" % len(self._isel), ICONS + "General/Export")
        line()
        if self._folder.startswith("folder:"):
            add("removeFromFolder", "Remove from This Folder")
        add("delete", "Delete Preset…" if not many else "Delete Presets…", off=all(i["builtin"] for i in self._sel_infos()))
        return out

    def _folder_path_name(self, f):
        names = [f["name"]]
        while f and f["parent"]:
            f = self._lib.folder(f["parent"])
            if f:
                names.insert(0, f["name"])
        return " › ".join(names)

    @Slot(int, str)
    def itemAction(self, uid, arg):
        """Run an entry of the preset menu (itemMenu); Rename, Delete and "Add as Layer #" are
        handled in QML."""
        ref = self._uid_ref(uid)
        info = self._by_ref.get(ref)
        if info is None:
            return
        if arg == "fav":
            self.toggleFav(uid)
        elif arg == "duplicate":
            self.duplicateSelected()
        elif arg == "removeFromFolder":
            self.removeFromFolder()
        elif arg.startswith("into:"):
            self._lib.add_items(int(arg[5:]), [r for r in self._isel if self._by_ref.get(r, {}).get("cat") == info["cat"]])
            self.message.emit("Added to the folder.")
            self._poll()
        elif arg == "rqAdd":
            self._use_render(self._use_infos(info), "add")
        elif arg == "rqReplace":
            self._use_render([info], "replace")
        elif arg == "layerTop":
            self._use_layer(self._use_infos(info), None, "top")
        elif arg in ("compsTop", "compsBottom"):
            self._use_layer(self._use_infos(info), self._sources_comps(), "top" if arg == "compsTop" else "bottom")
        elif arg == "apply":
            self._use_effect(self._use_infos(info))

    @Slot(int, int)
    def addAsLayerNumber(self, uid, number):
        """"Add as Layer # of Selected Comps": the number the new layer gets (1 = the top); the
        layer that had it moves down one. Past the last layer: the bottom."""
        info = self._by_ref.get(self._uid_ref(uid))
        if info is not None and info["cat"] == "layer":
            self._use_layer(self._use_infos(info), self._sources_comps(), str(max(1, int(number))))

    @Slot(int)
    def activate(self, uid):
        """A double click: use the preset where it belongs (see the module's docstring). When
        it is one of several selected presets, all of them are used: modifiers as a stack,
        layers as several layers, output presets as several outputs. A generator input takes
        one generator, so of generators only what fits is used once per value."""
        info = self._by_ref.get(self._uid_ref(uid))
        if info is None:
            return
        was = self._was_sel
        if was and time.monotonic() - was[0] < DOUBLE_CLICK_S and info["ref"] in was[1]:
            self._isel = [r for r in was[1] if r in self._by_ref]
            self._poll()
        self._was_sel = None
        infos = self._use_infos(info)
        if info["cat"] == "render":
            rq = ap_live.get("render queue")
            n_c, n_o = rq.preset_targets() if rq is not None else (0, 0)
            if n_c or not n_o:
                self._use_render(infos, "add")
            else:
                self._use_render([info], "replace")
        elif info["cat"] == "layer":
            self._use_layer(infos, None, "top")
        else:
            self._use_effect(infos if info["cat"] == "mod" else [info])

    def _use_render(self, infos, mode):
        """Output presets onto the Render Queue's selection; several: an output for each."""
        rq = ap_live.get("render queue")
        if rq is None:
            self.message.emit("Open the Render Queue panel first: output presets go to its selection.")
            return
        _done, text = rq.presets_to_selection([i["name"] for i in infos], mode)
        self.message.emit(text)

    def _open_comp(self):
        project = self._project()
        tl = project.getLastFocusedTimelinePanel() if project is not None else None
        try:
            return tl.activeComposition if tl is not None else None
        except Exception:
            return None

    def _sources_comps(self):
        """The compositions selected in the Sources panel (else in the Project panel)."""
        sp = ap_live.get("sources")
        comps = self._guard("sources selection", sp.selected_compositions) if sp is not None else None
        if comps:
            return comps
        try:
            from ap_projsel import ProjectSelection, resolve_item
            project = self._project()
            out = []
            for path in ProjectSelection().paths() or []:
                item = resolve_item(project, path)
                eff = item.getMainEffectInstance() if item is not None else None
                if isinstance(eff, Autograph.Composition):
                    out.append(eff)
            return out
        except Exception:
            log("presets: reading the Project panel's selection failed:\n" + traceback.format_exc())
            return []

    def _use_layer(self, infos, comps, where):
        """Make the layers of layer presets: in the open composition (comps None) or in each of
        ``comps``, at ``where`` (top, bottom or a layer number). Several presets end up in the
        list's order, the first one on top."""
        project = self._project()
        infos = [i for i in infos if self._ap.get(i["pid"]) is not None]
        if project is None or not infos:
            return
        info = infos[0]
        # each new layer goes above the one made before it (except at the bottom)
        todo = [self._ap.get(i["pid"]) for i in (infos if where == "bottom" else reversed(infos))]
        tl = project.getLastFocusedTimelinePanel()
        if comps is None:
            comp = self._open_comp()
            if comp is None:
                self.message.emit("Open a composition first.")
                return
            comps = [comp]
        if not comps:
            self.message.emit("Select one or more compositions in the Sources panel first.")
            return
        made, miss = [], []

        def run():
            project.beginUndoMacro("Add layer preset %s" % info["name"] if len(todo) == 1 else "Add %d layer presets" % len(todo))
            try:
                for comp in comps:
                    for preset in todo:
                        layer, m = layer_from_preset(project, comp, preset, where, tl, self._keep)
                        if layer is not None:
                            made.append((comp, layer))
                        miss.extend(m)
            finally:
                project.endUndoMacro()
        self._guard("add layer preset", run)
        if made and tl is not None and len(comps) == 1:
            # the new layer is selected, so that the Attributes panel shows it
            comp = made[0][0]
            try:
                if tl.activeComposition is not None and tl.activeComposition.getUniqueName() == comp.getUniqueName():
                    tl.setSelectedRows([tl.getRow(layer) for _, layer in made])
            except Exception:
                pass
        what = "\"%s\"" % info["name"] if len(todo) == 1 else "%d layers" % len(todo)
        text = ("%s added to %s." % (what, "\"%s\"" % comps[0].getDisplayName() if len(comps) == 1
                                     else "%d compositions" % len(comps))) if made else "The layer could not be made."
        if miss:
            seen = []
            for m in miss:
                if m not in seen:
                    seen.append(m)
            text += " Not found: %s." % ", ".join(seen[:5])
        self.message.emit(text)

    def _use_effect(self, infos):
        """Generator / modifier presets onto the values selected in the Attributes panel."""
        b = self._attrs()
        if b is None:
            self.message.emit("Open the Attributes panel and select a value there first.")
            return
        _done, text = b.apply_presets_to_selection([i["pid"] for i in infos])
        self.message.emit(text)

    # ------------------------------------------------------------------ filters

    @Slot(str)
    def setFilter(self, text):
        self._filter = str(text or "")
        self._poll()

    @Slot(str)
    def setFilterType(self, t):
        self._ftype = str(t or "")
        self._poll()

    # ------------------------------------------------------------------ export / import

    def _export_infos(self, key):
        """The presets an export of a row on the left holds: what that folder shows (without
        the filters), for a category everything in it."""
        if key.startswith("cat:"):
            return [i for i in self._infos if i["cat"] == key[4:]]
        return self._folder_infos(key)

    def _local_path(self, url, extension=""):
        """A file dialog's answer as a path; the extension is added when the name has none."""
        url = str(url or "")
        path = QUrl(url).toLocalFile() if "://" in url else url
        if path and extension and not os.path.splitext(path)[1]:
            path += "." + extension
        return path

    def _export(self, infos, url):
        """Write presets to the file a save dialog gave. Returns how many were written."""
        path = self._local_path(url, pp_transfer.EXTENSION)
        if not path or not infos:
            self.message.emit("There is nothing to export.")
            return 0
        try:
            n = pp_transfer.write(path, infos, self._ap, self._rq, self._lib)
        except (OSError, TypeError, ValueError) as e:
            log("presets panel: export to %s failed: %s" % (path, e))
            self.message.emit("The presets could not be exported: %s" % e)
            return 0
        self.message.emit("Exported %s to %s." % ("1 preset" if n == 1 else "%d presets" % n, os.path.basename(path)))
        return n

    @Slot(result=str)
    def exportName(self):
        """A file name to suggest for an export of the selection, or of the folder shown."""
        infos = self._sel_infos()
        if len(infos) == 1:
            name = infos[0]["name"]
        else:
            name = self._folder_label(self._folder) if self._folder else "Presets"
        name = "".join(c for c in str(name or "Presets") if c not in '\\/:*?"<>|').strip() or "Presets"
        return name + "." + pp_transfer.EXTENSION

    @Slot(str, result=int)
    def exportSelection(self, url):
        """Export the selected presets; with none selected, the presets the list shows."""
        infos = [self._by_ref[r] for r in self._listed(self._isel) if r in self._by_ref] or self._shown_infos()
        return self._export(infos, url)

    @Slot(int, str, result=int)
    def exportFolder(self, uid, url):
        """Export everything a row on the left holds (a category, All, Favorited, a folder)."""
        key = self._uid_key(uid)
        return self._export(self._export_infos(key) if key else [], url)

    @Slot(str, int, result=int)
    def importPresets(self, url, folder_uid):
        """Import a file written by an export. The presets are added, never replaced (see
        pp_transfer); with a folder of the user's as `folder_uid` they are also put into it.
        The imported presets are then shown selected when they are of one category. Returns
        how many presets the file brought (new ones and ones that were there already)."""
        path = self._local_path(url)
        if not path:
            return 0
        key = self._uid_key(folder_uid) if folder_uid >= 0 else ""
        into = int(key[7:]) if key.startswith("folder:") else 0
        try:
            entries = pp_transfer.read(path)
        except (OSError, ValueError) as e:
            log("presets panel: import of %s failed: %s" % (path, e))
            self.message.emit("%s could not be imported: %s" % (os.path.basename(path), e))
            return 0
        if not entries:
            self.message.emit("%s holds no presets." % os.path.basename(path))
            return 0
        got = self._guard("import", pp_transfer.take_in, entries, self._ap, self._rq, self._lib, into)
        refs, new, old = got if got else ([], 0, 0)
        self._ver = None
        self._info_ver = None
        self._guard("poll", self._poll_impl)
        cats = {self._by_ref[r]["cat"] for r in refs if r in self._by_ref}
        if len(cats) == 1 and not into:
            self._go("all:" + cats.pop())
        self._isel = [r for r in refs if r in {i["ref"] for i in self._shown_infos()}]
        self._anchor = self._isel[-1] if self._isel else ""
        self._poll()
        text = "Imported %s" % ("1 preset" if new == 1 else "%d presets" % new)
        if old:
            text += "; %d %s already there" % (old, "was" if old == 1 else "were")
        if len(entries) > new + old:
            text += "; %d could not be added" % (len(entries) - new - old)
        self.message.emit(text + ".")
        return new + old

    # ------------------------------------------------------------------ for the test

    @Slot(result="QVariantList")
    def debugTree(self):
        return [dict(r.static, state=dict(r.state)) for r in self._tree.rows]

    @Slot(result="QVariantList")
    def debugItems(self):
        return [dict(r.static, state=dict(r.state)) for r in self._items.rows]

    @Slot(str, result=int)
    def uidOfKey(self, key):
        return self._key_uid.get(key, -1)

    @Slot(str, result=int)
    def uidOfRef(self, ref):
        return self._ref_uid.get(ref, -1)


def _star_url(filled):
    """The star icon of a menu entry (ours: Autograph has none)."""
    return QUrl.fromLocalFile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml", "icons",
                                           "pp_star_full.svg" if filled else "ap_star.svg")).toString()
