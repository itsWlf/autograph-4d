"""Backend of the Sources panel, an alternative to Autograph's Project panel.

The project's items (folders, footage, compositions...) as a tree with the Outliner's
mechanics: an order of its own, rectangle selection, drops before / after / into a row.

Two sources of truth:
- the Python API lists, creates, renames and removes items (``Project.getRootItem``,
  ``createFolder``, ``createComposition``, ``ProjectItem.setDisplayName``);
- everything else comes from the native Project panel through qml/components/
  SpNativeBridge.qml: an item's type, size and icon, moving items to another folder,
  duplicating, the selection (so that the Inspector and the Attributes panel follow), the
  import dialogs, "Create Composition from EXR passes", and the data of a drag that the
  Timeline accepts.
The Project panel therefore has to be in the workspace; a hidden tab is enough.

The order of the rows is the panel's own, kept per folder in the project. Autograph itself
keeps no order (its tree is sorted by a column).
"""
import base64
import json
import os
import re
import struct
import time
import traceback
import weakref

import Autograph
from PySide6.QtCore import QByteArray, QMetaObject, QObject, Property, Qt, QTimer, QUrl, Signal, Slot, Q_ARG
from PySide6.QtQml import QQmlComponent, QQmlEngine

import ap_backend
import ap_native
from ap_backend import Row, RowModel
from ap_log import log

POLL_MS = 200
SCAN_SECONDS = 3.0          # the native rows are read again at least this often
BRIDGE_QML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml", "components", "SpNativeBridge.qml")
FOLDER_PLUGIN = "com.leftangle.AppLib.ProjectItemGroup"
COMP_PLUGIN = "com.leftangle.AppLib.CompositionProjectItem"
FOOTAGE_PLUGIN = "com.leftangle.AppLib.AVItem"
ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
EXR_PASSES_ENTRY = "createCompFromEXR"      # the Project panel's "Create Composition from EXR passes"
_PTR = re.compile(r"\((0x[0-9a-fA-F]+)\)")


_LIVE = weakref.WeakSet()       # every Sources backend, for names_for_drag
ROOT_KEY = "<root>"             # the project's top level in saved data (it is "" in self._order)


def names_for_drag(text):
    """Unique names of the project items a Project panel drag carries. Its data is base64 of a
    count and one address per item (see drag_bytes); the addresses are known to a Sources
    panel that has read the items. [] when none does (the caller then has to guess)."""
    try:
        raw = base64.b64decode(str(text or ""), validate=False)
        count = struct.unpack(">i", raw[:4])[0]
        pointers = [struct.unpack(">Q", raw[4 + 8 * i:12 + 8 * i])[0] for i in range(max(0, min(count, (len(raw) - 4) // 8)))]
    except Exception:
        return []
    for backend in list(_LIVE):
        by_ptr = {it.ptr: it.u for it in backend._items.values() if it.ptr}
        names = [by_ptr[p] for p in pointers if p in by_ptr]
        if names and len(names) == len(pointers):
            return names
    return []


def items_for_drag(project, text, selection=None):
    """The project items of a Project panel drag (from the Sources panel or from Autograph's
    own Project panel), for whoever takes the drop: by the addresses in the drag's data when a
    Sources panel knows them; otherwise ``selection()`` is asked, a callable that gives the
    items selected in the Project panel (a drag from there drags its selection)."""
    items = []
    for name in names_for_drag(text):
        try:
            item = project.getItemByName(name)
        except Exception:
            item = None
        if item is not None:
            items.append(item)
    if not items and selection is not None:
        items = [i for i in (selection() or []) if i is not None]
    return items


def drag_bytes(pointers):
    """The data of a Project panel drag: base64 of a big-endian int32 count followed by one
    64-bit address per dragged item (the format Autograph's Project panel uses). The Timeline, the
    viewer and the Project panel's own drop code read it."""
    raw = struct.pack(">i", len(pointers)) + b"".join(struct.pack(">Q", p) for p in pointers)
    return QByteArray(base64.b64encode(raw))


# Stills into image sequences: the file types Autograph reads frame by frame, and a file name
# that ends in a frame number (head, digits, extension).
SEQUENCE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".tga", ".dpx", ".cin", ".bmp",
                       ".hdr", ".sgi", ".rgb", ".jp2", ".j2k", ".webp", ".psd")
_FRAME_NUMBER = re.compile(r"^(.*?)(\d+)(\.[^.]+)$")


class _Item:
    """One project item as the panel sees it. ``uid`` is the row id (kept for the session),
    ``u`` the unique name, ``parent`` the unique name of its folder, ``up`` the item of the
    row it hangs below (set while the rows are built)."""
    __slots__ = ("uid", "u", "name", "parent", "plugin", "icon", "cols", "ptr", "kids", "depth", "last", "up")

    def __init__(self, uid, u):
        self.uid = uid
        self.u = u              # unique name
        self.name = ""
        self.parent = ""        # unique name of the folder it is in ("" = the project)
        self.plugin = ""
        self.icon = ""
        self.cols = []          # Type, File Size, Start TC, End TC, Duration, Resolution, Framerate, ...
        self.ptr = 0
        self.kids = []
        self.depth = 0
        self.last = False
        self.up = None

    @property
    def folder(self):
        return self.plugin == FOLDER_PLUGIN

    @property
    def comp(self):
        return self.plugin == COMP_PLUGIN

    @property
    def kind(self):
        return "folder" if self.folder else ("comp" if self.comp else ("footage" if self.plugin == FOOTAGE_PLUGIN else "other"))


# The columns of the list. The titles are the native Project panel's (its model has these
# sixteen; "Name" is the tree itself and always shown). A column is known by its title.
ALL_COLUMNS = ["Name", "Type", "File Size", "Start TC", "End TC", "Duration", "Resolution", "Framerate", "Sample-Rate",
               "Format", "Video Codec", "Image Bit-Depth", "Audio Channels", "Audio Bit-Depth", "Audio Codec", "File Path"]
# [title, width]. The widths are shares of the panel's width (the columns always fill it); a
# new column gets COLUMN_WIDTHS[title], else COLUMN_DEFAULT.
DEFAULT_COLUMNS = [["Name", 280], ["Type", 110], ["File Size", 110]]
COLUMN_WIDTHS = {"Name": 280, "File Path": 220}
COLUMN_DEFAULT = 110
COLUMN_MIN, COLUMN_MAX = 30, 4000
PENDING_POLLS = 25          # polls (POLL_MS each, ~5 s) to wait for the items Autograph makes
CONTENT_RETRY_SECONDS = 2.0  # how often the Project panel's item is looked for while it is missing
# The details beside the preview: [native column, label], in this order.
PREVIEW_LINES = [["Type", "Type"], ["Resolution", "Size"], ["Duration", "Duration"], ["Framerate", "Framerate"],
                 ["File Size", "File size"], ["Format", "Format"], ["Video Codec", "Codec"], ["Image Bit-Depth", "Bit depth"],
                 ["Start TC", "Start"], ["End TC", "End"], ["Sample-Rate", "Sample rate"], ["Audio Channels", "Channels"],
                 ["Audio Codec", "Audio codec"], ["Audio Bit-Depth", "Audio depth"], ["File Path", "Path"]]
NEEDS_PROJECT_PANEL = "%s needs Autograph's Project panel in the workspace (a hidden tab is enough)."


class Backend(QObject):
    changed = Signal()
    message = Signal(str)
    previewChanged = Signal()
    renameRequested = Signal(int)       # a new item: the row should open its name editor

    def __init__(self, parent=None):
        super().__init__(parent)
        _LIVE.add(self)
        self._rows = RowModel(self)
        self._row_sig = None
        self._active = True
        self._ng_kinds = {}         # unique name -> what Node Graph says a composition is (ng_plugin.kinds)
        self._bound_item = None     # replace mode: the Project panel's content item this panel sits in (bind_native)
        self._items = {}            # unique name -> _Item
        self._kids = None           # folder unique name -> its items in order (see _children)
        self._by_uid = {}
        self._uids = {}
        self._uid = 0
        self._flat = []             # visible items in row order
        self._order = {}            # folder unique name ("" = project) -> [unique names]
        self._expanded = set()      # unique names of open folders
        self._root = ""             # folder shown as the top ("" = the whole project)
        self._back, self._forward = [], []
        self._sel = []
        self._anchor = -1
        self._filter = ""
        self._type = ""             # "" = every type
        self._types = []
        self._bridge = None
        self._bridge_comp = None
        self._bridge_failed = False
        self._content = None        # the Project panel's QML item
        self._content_at = 0.0
        self._header = {}           # column title -> index in _Item.cols
        self._cols = [list(c) for c in DEFAULT_COLUMNS]     # the columns shown: [title, width], in order
        self._py_sig = None
        self._scan_at = 0.0
        self._pinned = set()        # (unique name, address) of the items already set to C++ ownership
        self._pending = None        # a duplicate whose new items still have to be placed
        self._pending_passes = None  # "Create Composition from EXR passes" whose composition is awaited
        self._imports = None        # the Project panel's kinds of import, read once
        self._import_hook = None    # used by the tests: set, it is called instead of opening a dialog
        self._native_passes = True  # used by the tests: False builds the passes composition here
        # Render entries made here stay referenced until the project closes: a collected wrapper
        # of an object that Autograph goes on using crashes it (seen as a crash on quit).
        self._keep = []
        self._pending_project = None
        self._marquee_base = None
        self._pushed = None         # the selection last sent to the Project panel
        self._drag = False
        self._preview_on = True     # the preview of the selected item is shown
        self._preview = {"count": 0}
        self._preview_key = None    # the item whose thumbnail the bridge holds
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties for QML

    rows = Property(QObject, lambda self: self._rows, constant=True)

    def _set_active(self, v):
        """QML says whether the panel is on screen; a hidden panel does not poll."""
        if bool(v) != self._active:
            self._active = bool(v)
            if self._active:
                self._poll()

    active = Property(bool, lambda self: self._active, _set_active, notify=changed)
    hasNative = Property(bool, lambda self: self._native(), notify=changed)
    nativePanel = Property(QObject, lambda self: self._native_panel(), notify=changed)
    filterText = Property(str, lambda self: self._filter, notify=changed)
    filterType = Property(str, lambda self: self._type, notify=changed)
    types = Property("QVariantList", lambda self: list(self._types), notify=changed)
    canBack = Property(bool, lambda self: bool(self._back), notify=changed)
    canForward = Property(bool, lambda self: bool(self._forward), notify=changed)
    canUp = Property(bool, lambda self: self._root != "", notify=changed)
    rootName = Property(str, lambda self: self._items[self._root].name if self._root in self._items else "", notify=changed)
    selCount = Property(int, lambda self: len(self._sel), notify=changed)
    previewOn = Property(bool, lambda self: self._preview_on, notify=changed)
    previewInfo = Property("QVariantMap", lambda self: self._preview, notify=previewChanged)
    bridge = Property(QObject, lambda self: self._bridge, notify=changed)
    itemCount = Property(int, lambda self: len(self._items), notify=changed)

    # ------------------------------------------------------------------ lifetime and persistence

    def bind_native(self, item, label_of):
        """Replace mode: this panel sits inside the Project panel whose content item is `item`,
        and works through that one (its bridge takes it instead of the first Project panel of
        the window)."""
        self._bound_item = item

    def release_handles(self):
        """Drop everything that belongs to the project (called when it closes): items,
        selection, and the Project panel's objects."""
        self._items, self._by_uid, self._flat = {}, {}, []
        self._kids = None
        self._sel = []
        self._content = None
        self._content_at = 0.0
        self._py_sig = None
        self._pending = None
        self._pending_passes = None
        self._pinned = set()
        self._keep = []
        self._pushed = None
        self._row_sig = None
        self._preview, self._preview_key = {"count": 0}, None
        self.previewChanged.emit()
        if self._bridge is not None:
            try:
                self._call("noThumb")       # it holds on to a composition of this project
                self._bridge.setProperty("content", None)
            except Exception:
                pass
        self._rows.reset([])
        self.changed.emit()

    def shutdown(self):
        """Autograph is quitting: stop polling, drop the handles and the bridge."""
        self._timer.stop()
        self.release_handles()
        self._bridge = None
        self._bridge_comp = None

    def save_state(self):
        """What the workspace keeps: the columns shown, in their order, with their widths, and
        whether the preview is shown."""
        return {"columns": [list(c) for c in self._cols], "preview": self._preview_on}

    def load_state(self, data):
        """Take back what the workspace kept (the columns)."""
        data = data or {}
        cols = []
        for c in data.get("columns") or []:
            try:
                title, width = str(c[0]), max(COLUMN_MIN, min(COLUMN_MAX, float(c[1])))
            except Exception:
                continue
            if title in ALL_COLUMNS and title not in [x[0] for x in cols]:
                cols.append([title, width])
        self._preview_on = bool(data.get("preview", True))
        if cols:
            if "Name" not in [x[0] for x in cols]:
                cols.insert(0, list(DEFAULT_COLUMNS[0]))
            self._cols = cols
        self.changed.emit()
        self._refresh_all()

    # ------------------------------------------------------------------ columns

    def _all_columns(self):
        """Every column there is: "Name" and the native model's, in its order (the known list
        while the Project panel has not been read)."""
        if self._header:
            return ["Name"] + [t for t, _i in sorted(self._header.items(), key=lambda kv: kv[1])]
        return list(ALL_COLUMNS)

    columns = Property("QVariantList", lambda self: [{"id": t, "title": t, "width": w} for t, w in self._cols], notify=changed)

    @Slot(result="QVariantList")
    def columnMenu(self):
        """The list behind a right click on the column titles: every column, checked when
        shown. "Name" cannot be hidden."""
        shown = [c[0] for c in self._cols]
        return [{"id": t, "label": t, "checked": t in shown, "off": t == "Name"} for t in self._all_columns()]

    @Slot(str, result="QVariantList")
    def toggleColumn(self, title):
        """Show a column (at the end) or hide it. Returns the menu as it is now."""
        shown = [c[0] for c in self._cols]
        if title in shown:
            if title != "Name":
                self._cols = [c for c in self._cols if c[0] != title]
        elif title in self._all_columns():
            self._cols.append([title, COLUMN_WIDTHS.get(title, COLUMN_DEFAULT)])
        self.changed.emit()
        self._refresh_all()
        return self.columnMenu()

    @Slot(str, int)
    def moveColumn(self, title, to):
        """Put a column at place `to` among the shown ones."""
        cur = next((c for c in self._cols if c[0] == title), None)
        if cur is None:
            return
        rest = [c for c in self._cols if c is not cur]
        to = max(0, min(len(rest), int(to)))
        rest.insert(to, cur)
        if [c[0] for c in rest] != [c[0] for c in self._cols]:
            self._cols = rest
            self.changed.emit()

    @Slot(str, float)
    def setColumnWidth(self, title, width):
        """A column's width (a share, as the widths are kept). What it gains or loses comes
        from the column to its right, so the others stay as they are."""
        for i, c in enumerate(self._cols[:-1]):
            if c[0] == title:
                nxt = self._cols[i + 1]
                d = float(width) - c[1]
                d = max(COLUMN_MIN - c[1], min(nxt[1] - COLUMN_MIN, d))
                if abs(d) > 0.5:
                    c[1] += d
                    nxt[1] -= d
                    self.changed.emit()
                return

    def _refresh_all(self):
        """Give every row its state anew (the columns changed)."""
        self._guard("refresh rows", self._refresh_rows)

    def save_project(self):
        """What the project file keeps: the panel's own order of the items, per folder, and the
        open folders. The top level's key is "" here and ROOT_KEY in the file. (init.py packs
        this before Autograph gets it: see ap_store.py.)"""
        return {"order": {(k if k else ROOT_KEY): list(v) for k, v in self._order.items()}, "expanded": sorted(x for x in self._expanded if x)}

    def load_project(self, data):
        """Keep the order and the open folders until the items exist (applied in _poll_impl)."""
        self._pending_project = data if isinstance(data, dict) else None

    def forget_project(self):
        """The project was closed (File > New, or before another one is opened): its order of
        the items and its open folders are not the next project's. Unique names repeat from
        one project to the next ("Composition_2"), so an order that stayed would be applied
        to the new items and saved with them."""
        self._order = {}
        self._expanded = set()
        self._pending_project = None
        self._kids = None
        self._py_sig = None

    # ------------------------------------------------------------------ the native Project panel

    def _guard(self, what, fn, *args):
        """Call fn(*args); an exception is logged and None returned, so that one failing call
        does not stop the panel."""
        try:
            return fn(*args)
        except Exception:
            log("sources: %s failed:%s%s" % (what, chr(10), traceback.format_exc()))
            return None

    def _native(self):
        """True when the bridge has found Autograph's Project panel, which does what the Python
        API cannot."""
        try:
            return self._bridge is not None and bool(self._bridge.property("ready"))
        except Exception:
            return False

    def _native_panel(self):
        """The Project panel's own object (for a drag that leaves this panel), or None."""
        try:
            return self._bridge.property("pp") if self._native() else None
        except Exception:
            return None

    def _ensure_bridge(self):
        """Make the bridge (components/SpNativeBridge.qml) on first use, and keep it pointed at
        the Project panel's QML item. That item is looked up every two seconds while it is
        missing; when it is found, the roles and columns of the Project panel's model are read
        once, so that the bridge knows where the name, the icon and each column are."""
        if self._bridge is None and not self._bridge_failed:
            comp = QQmlComponent(Autograph.app.getQmlEngine(), QUrl.fromLocalFile(BRIDGE_QML))
            obj = None if comp.isError() else comp.create()
            if obj is None:
                self._bridge_failed = True
                log("sources: the bridge to the Project panel did not load: %s" % comp.errorString())
                return
            self._bridge_comp, self._bridge = comp, obj
        if self._bridge is None:
            return
        if ap_native.alive(self._content):
            return
        now = time.monotonic()
        if now < self._content_at:
            return
        self._content_at = now + CONTENT_RETRY_SECONDS
        if ap_native.alive(self._bound_item):
            content = self._bound_item      # replace mode: the Project panel this panel sits in
        else:
            content = next((it for it in ap_native.window_items() if ap_native.class_name(it).startswith("ProjectPanelContent")), None)
        self._content = content
        self._bridge.setProperty("content", content)
        self._header = {}
        if content is not None:
            try:
                model = self._bridge.property("treeModel")
                for prop, m in (("treeRoles", model), ("gridRoles", content.property("projectItemGridModel"))):
                    self._bridge.setProperty(prop, {bytes(v).decode(): int(k) for k, v in m.roleNames().items()})
                for key, name in model.roleNames().items():
                    prop = {"name": "nameRole", "projectItemPluginID": "pluginRole", "thumbnailSource": "iconRole"}.get(bytes(name).decode())
                    if prop:
                        self._bridge.setProperty(prop, int(key))
                for c in range(1, model.columnCount()):
                    self._header[str(model.headerData(c, Qt.Horizontal, Qt.DisplayRole))] = c - 1
            except Exception:
                log("sources: reading the Project panel's model failed:%s%s" % (chr(10), traceback.format_exc()))
        self._py_sig = None
        self.changed.emit()

    def _call(self, fn, *args):
        """Call a function of the bridge and return what it left in ``out``."""
        if self._bridge is None:
            return ""
        QMetaObject.invokeMethod(self._bridge, fn, *[Q_ARG("QVariant", a) for a in args])
        return str(self._bridge.property("out") or "")

    # ------------------------------------------------------------------ polling

    def _poll(self):
        if self._active:
            self._guard("poll", self._poll_impl)

    def _poll_impl(self):
        """One tick of the timer. Drops everything when the project is gone, waits while it is
        loading, then: takes over the order and the open folders a project file brought
        (load_project only stores them, because it is called before the items exist), reads the
        items again when they changed, and finishes a duplicate that was started."""
        project = Autograph.app.getActiveProject()
        if project is None or project.isClosingProject():
            if self._items or self._content is not None:
                self.release_handles()
            return
        if project.loadingSerialization:
            return          # true for the turn after a duplicate; wait, do not reset
        self._ensure_bridge()
        ng = ap_backend.node_graph()
        self._ng_kinds = ng.kinds(project) if ng is not None else {}
        if self._pending_project is not None:
            data, self._pending_project = self._pending_project, None
            self._order = {}
            for k, v in (data.get("order") or {}).items():
                if isinstance(v, list):
                    k = str(k)
                    # ROOT_KEY, and a key that is not printable text, mean the top level
                    self._order["" if k == ROOT_KEY or not k.isprintable() else k] = [str(x) for x in v]
            self._kids = None
            self._expanded = set(str(x) for x in data.get("expanded") or [])
            self._py_sig = None
        self._refresh(project)
        if self._pending is not None:
            self._guard("place copies", self._place_copies, project)
        if self._pending_passes is not None:
            self._guard("passes composition", self._passes_arrived, project)
        if not self._drag and self._marquee_base is None:
            self._pull_selection()

    def _walk_python(self, project):
        """The project's items as the Python API lists them: [(unique name, display name,
        parent's unique name, item)]."""
        out = []

        def walk(item, pu):
            for c in item.getChildren():
                u = c.getUniqueName()
                if not u:
                    continue
                out.append((u, c.getDisplayName(), pu, c))
                walk(c, u)
        walk(project.getRootItem(), "")
        return out

    def _refresh(self, project, force=False):
        """Read the items again when the Python API's list changed (or after a few seconds, for
        what only the Project panel knows, such as a file's size), then rebuild the rows."""
        listed = self._walk_python(project)
        sig = tuple((u, name, pu) for u, name, pu, _c in listed)
        now = time.monotonic()
        if force or sig != self._py_sig or now >= self._scan_at:
            self._py_sig = sig
            self._scan_at = now + SCAN_SECONDS
            self._read_items(listed)
        self._refresh_rows()

    def _scan(self):
        """Let the bridge read the Project panel's items: {unique name: entry}. Every use of
        the bridge's item map goes through here, because the items it holds must be pinned."""
        native = {}
        if self._native():
            try:
                for e in json.loads(self._call("scan") or "[]"):
                    if "u" in e:
                        native[e["u"]] = e
                    elif "err" in e:
                        log("sources: scan: %s" % e["err"])
            except ValueError:
                log("sources: the Project panel's scan returned data that is not JSON")
            self._guard("pin", self._pin, native)
        return native

    def _pin(self, native):
        """Set the project items the bridge holds to C++ ownership. The scan gets them from a
        function call, which makes them the QML engine's to delete at a garbage collection
        (they have no parent) although Autograph still uses them: a crash on quit, at random.
        Explicit C++ ownership stays, whatever QML does with the object later."""
        cpp = getattr(QQmlEngine, "CppOwnership", None) or QQmlEngine.ObjectOwnership.CppOwnership
        now = {(u, e.get("ptr", "")) for u, e in native.items()}
        new = [key for key in now if key not in self._pinned]
        for key in new:
            self._call("pick", key[0])
            obj = self._bridge.property("picked")
            if obj is not None:
                QQmlEngine.setObjectOwnership(obj, cpp)
                self._pinned.add(key)
        if new:
            self._call("pick", "")
            self._pinned &= now

    def _read_items(self, listed):
        """Bring self._items up to date from the Python API's list, filled in with what the
        Project panel knows about each item: its type, its icon, its columns and its address
        (the address is what a drag carries). An item keeps its row id for the whole session."""
        native = self._scan()
        items = {}
        for u, name, pu, pyitem in listed:
            it = self._items.get(u)
            if it is None:
                uid = self._uids.get(u)
                if uid is None:
                    self._uid += 1
                    uid = self._uids[u] = self._uid
                it = _Item(uid, u)
            it.name, it.parent = name, pu
            e = native.get(u)
            if e is not None:
                it.plugin, it.icon, it.cols = e.get("plugin", ""), e.get("icon", ""), list(e.get("cols") or [])
                m = _PTR.search(e.get("ptr", ""))
                it.ptr = int(m.group(1), 16) if m else 0
            elif not it.plugin:
                # without the Project panel: what the Python API can tell
                eff = self._guard("effect", pyitem.getMainEffectInstance)
                it.plugin = FOLDER_PLUGIN if eff is None else (COMP_PLUGIN if isinstance(eff, Autograph.Composition) else FOOTAGE_PLUGIN)
                it.ptr = 0
            items[u] = it
        self._items = items
        self._kids = None
        self._by_uid = {it.uid: it for it in items.values()}
        types = sorted({it.cols[0] for it in items.values() if it.cols and it.cols[0] and it.cols[0] != "-"})
        if types != self._types:
            self._types = types
            if self._type and self._type not in types:
                self._type = ""
        if self._root and (self._root not in items or not items[self._root].folder):
            self._root = ""
        self._sel = [u for u in self._sel if u in self._by_uid]
        self._row_sig = None
        self.changed.emit()

    def _children(self, pu):
        """Items of a folder in the panel's order: the saved order first, new ones after it.
        Cached until _kids is cleared (items read again, an order changed, an item moved)."""
        if self._kids is None:
            by_parent = {}
            for it in self._items.values():         # the project's own order
                by_parent.setdefault(it.parent, []).append(it)
            for parent, kids in by_parent.items():
                pos = {u: k for k, u in enumerate(self._order.get(parent) or [])}
                base = {it.u: k for k, it in enumerate(kids)}
                kids.sort(key=lambda it: (pos.get(it.u, len(pos)), base[it.u]))
            self._kids = by_parent
        return list(self._kids.get(pu) or [])

    def _matches(self, it):
        """True when the item passes the name and type filters, or something inside it does."""
        text = self._filter.strip().lower()
        ok = (not text or text in it.name.lower()) and (not self._type or (it.cols and it.cols[0] == self._type))
        return ok or any(self._matches(k) for k in self._children(it.u))

    # ------------------------------------------------------------------ preview

    @Slot(bool)
    def setPreview(self, on):
        """Show or hide the preview of the selected item."""
        self._preview_on = bool(on)
        self.changed.emit()
        self._guard("preview", self._refresh_preview)

    def _refresh_preview(self):
        """Bring the preview up to date with the selection: the picture (looked up by the bridge
        only when another item is selected, or its file or size changed) and the details."""
        if not self._preview_on:
            info, key = {"count": 0}, None
        else:
            sel = [self._by_uid[u] for u in self._sel if u in self._by_uid]
            info, key = {"count": len(sel)}, None
            if len(sel) == 1:
                it = sel[0]
                lines, aspect = self._preview_details(it)
                info.update(title=it.name, icon=self._icon_of(it), lines=lines, aspect=aspect)
                if not it.folder:
                    key = (it.u, it.parent, self._col(it, "File Path"), self._col(it, "Resolution"))
            elif sel:
                kinds = {}
                for it in sel:
                    kind = (it.cols[0] if it.cols else "") or it.kind.capitalize()
                    kinds[kind] = kinds.get(kind, 0) + 1
                info.update(title="%d items selected" % len(sel),
                            lines=[{"k": k, "v": str(n)} for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))])
        if key != self._preview_key and self._native():
            self._preview_key = key
            if key is None:
                self._call("noThumb")
            else:
                said = self._call("thumb", *key[:3])
                if said.startswith("ERR"):
                    log("sources: thumbnail of %s: %s" % (key[0], said))
        if info != self._preview:
            self._preview = info
            self.previewChanged.emit()

    def _preview_details(self, it):
        """(the details of one item, its proportions): what the Project panel's columns say about
        it, and what a composition or a folder holds. The column calls a usual size by its name
        ("HD"), so a composition's size comes from the composition; footage with such a name has
        proportions 0, not known, and is drawn over the whole frame."""
        texts = {title: self._col(it, title) for title, _label in PREVIEW_LINES}
        for title in ("Start TC", "End TC"):
            if texts[title] == "Still":
                texts[title] = ""       # the duration says so already
        aspect, extra = 0.0, None
        m = re.match(r"\s*(\d+)\s*x\s*(\d+)", texts["Resolution"])
        if m and int(m.group(1)) and int(m.group(2)):
            aspect = int(m.group(1)) / int(m.group(2))
        if it.folder:
            n = len(self._children(it.u))
            extra = {"k": "Holds", "v": "%d item%s" % (n, "" if n == 1 else "s")}
        elif it.comp:
            item = self._project_item(it)
            comp = item.getMainEffectInstance() if item is not None else None
            if isinstance(comp, Autograph.Composition):
                w, h, par = comp.getFormat()[:3]
                if w and h:
                    aspect = w * (par or 1.0) / h
                    size = "%dx%d" % (w, h)
                    if size not in texts["Resolution"]:
                        texts["Resolution"] = "%s (%s)" % (texts["Resolution"], size) if texts["Resolution"] else size
                extra = {"k": "Layers", "v": str(comp.getNumLayers())}
        lines = [{"k": label, "v": texts[title]} for title, label in PREVIEW_LINES if texts[title]]
        if extra:
            lines.insert(4 if it.comp else 1, extra)
        return lines, float(aspect)

    def _refresh_rows(self):
        """The rows, and the preview of what is selected among them."""
        self._build_rows()
        self._guard("preview", self._refresh_preview)

    def _build_rows(self):
        """Flatten the tree into rows: the shown folder's items, depth first, open folders only
        (every folder while a filter is on). The model is reset only when the rows themselves
        changed; otherwise each row just gets its new state."""
        filtering = bool(self._filter.strip() or self._type)
        flat = []

        def walk(pu, depth, up):
            """Append the items of folder pu and, for open folders, their items below them."""
            kids = [k for k in self._children(pu) if not filtering or self._matches(k)]
            for i, it in enumerate(kids):
                it.depth, it.last, it.up = depth, i == len(kids) - 1, up
                it.kids = self._children(it.u) if it.folder else []
                flat.append(it)
                if it.folder and (filtering or it.u in self._expanded):
                    walk(it.u, depth + 1, it)
        walk(self._root, 0, None)
        self._flat = flat
        entries = []
        for it in flat:
            lines, p = [], it
            while p.up is not None:
                lines.append(not p.last)
                p = p.up
            entries.append((it, tuple(reversed(lines))))
        sig = tuple((it.uid, it.depth, it.last, lines, it.folder) for it, lines in entries)
        if sig != self._row_sig:
            self._row_sig = sig
            rows = []
            for it, lines in entries:
                row = Row(it.uid, "item", it.depth, None, str(it.uid),
                          {"id": it.uid, "kind": "item", "uid": it.uid, "depth": it.depth, "last": it.last, "lines": list(lines), "folder": it.folder})
                row.params = [it]
                row.state = self._row_state(it)
                rows.append(row)
            self._rows.reset(rows)
            self.changed.emit()
            return
        for i, row in enumerate(self._rows.rows):
            row.params = [entries[i][0]]
            state = self._row_state(entries[i][0])
            if state != row.state:
                row.state = state
                self._rows.touch(i, RowModel.StateRole)

    def _col(self, it, title):
        """The text of a native column for an item ("" when unknown or "-")."""
        i =self._header.get(title)
        v = it.cols[i] if i is not None and i < len(it.cols) else ""
        return "" if v == "-" else v

    def _icon_of(self, it):
        """An item's icon: the Project panel's, or Node Graph's for a composition that is a node
        graph or belongs to a node folder (the Project panel's model has no icon for those)."""
        kind = self._ng_kinds.get(it.u) if it.comp else None
        if kind:
            return ap_backend.node_graph().KIND_ICONS[kind]
        return it.icon

    def _row_state(self, it):
        """What a row shows right now: name, type, size, icon, selection, and the line of
        details for its tooltip."""
        filtering = bool(self._filter.strip() or self._type)
        info = [x for x in (self._col(it, "Resolution"), self._col(it, "Duration"),
                            (self._col(it, "Framerate") + " fps") if self._col(it, "Framerate") else "", self._col(it, "File Path")) if x]
        kind = it.cols[0] if it.cols else {"folder": "Folder", "comp": "Composition"}.get(it.kind, "")
        cells = {t: (kind if t == "Type" else self._col(it, t)) for t, _w in self._cols if t != "Name"}
        return {"name": it.name, "type": kind, "cells": cells,
                "size": self._col(it, "File Size"), "icon": self._icon_of(it), "kind": it.kind,
                "selected": it.uid in self._sel, "primary": bool(self._sel) and self._sel[-1] == it.uid,
                "expanded": it.folder and (filtering or it.u in self._expanded), "hasKids": bool(it.kids), "info": "   ".join(info)}

    # ------------------------------------------------------------------ selection

    def _push_selection(self, click=False):
        """Make the panel's selection the Project panel's."""
        names = [self._by_uid[uid].u for uid in self._sel if uid in self._by_uid]
        self._pushed = set(names)
        if self._native():
            self._call("selectItems", json.dumps(names), names[-1] if click and len(names) == 1 else "")

    def _pull_selection(self):
        """Take over a selection made in the Project panel itself."""
        if not self._native():
            return
        try:
            native = [u for u in json.loads(self._call("selected") or "[]") if u in self._items]
        except ValueError:
            return
        if set(native) == (self._pushed if self._pushed is not None else set()):
            return
        self._pushed = set(native)
        sel = [self._items[u].uid for u in native]
        if set(sel) != set(self._sel):
            self._sel = sel
            self._anchor = sel[-1] if sel else -1
            self._refresh_rows()
            self.changed.emit()

    def _set_sel(self, uids, click=False):
        """Set the selection (row ids) and make it the Project panel's selection too."""
        self._sel = [u for u in uids if u in self._by_uid]
        self._refresh_rows()
        self._push_selection(click)
        self.changed.emit()

    @Slot(int, bool, bool)
    def select(self, uid, ctrl, shift):
        """A click on a row: alone, with Ctrl (toggle) or with Shift (the range from the last
        clicked row)."""
        if uid not in self._by_uid:
            return
        order = [it.uid for it in self._flat]
        if shift and self._anchor in order and uid in order:
            a, b = sorted((order.index(self._anchor), order.index(uid)))
            sel = order[a:b + 1]
            if uid in sel:
                sel.remove(uid)
            sel.append(uid)
        elif ctrl:
            sel = list(self._sel)
            if uid in sel:
                sel.remove(uid)
            else:
                sel.append(uid)
            self._anchor = uid
        else:
            sel = [uid]
            self._anchor = uid
        self._set_sel(sel, click=not ctrl and not shift)

    @Slot()
    def clearSelection(self):
        """Deselect every item."""
        if self._sel:
            self._set_sel([])

    @Slot()
    def selectAll(self):
        """Select every item that is shown."""
        self._set_sel([it.uid for it in self._flat])

    @Slot(bool)
    def marqueeBegin(self, additive):
        """A selection rectangle starts; with Ctrl it adds to what is selected now."""
        self._marquee_base = list(self._sel) if additive else []

    @Slot("QVariantList")
    def marqueeSelect(self, uids):
        """The rows a selection rectangle covers right now, added to what was selected when it
        started."""
        base = self._marquee_base or []
        hit = [int(u) for u in uids]
        sel = [u for u in base if u not in hit] + hit
        if sel != self._sel:
            self._sel = [u for u in sel if u in self._by_uid]
            self._refresh_rows()
            self.changed.emit()

    @Slot()
    def marqueeEnd(self):
        """The rectangle was let go: the selection becomes the Project panel's too."""
        self._marquee_base = None
        self._anchor = self._sel[-1] if self._sel else -1
        self._push_selection()

    # ------------------------------------------------------------------ tree

    @Slot(int)
    def toggleExpanded(self, uid):
        """Open or close a folder."""
        it = self._by_uid.get(uid)
        if it is None or not it.folder:
            return
        if it.u in self._expanded:
            self._expanded.discard(it.u)
        else:
            self._expanded.add(it.u)
        self._refresh_rows()

    @Slot(str, bool, result=int)
    def keyNav(self, key, shift):
        """Arrow keys, as in the Project panel. "up" / "down" select the row above / below the
        last selected one (Shift extends the selection); "right" opens the selected folders and,
        when they are open, goes to the first item inside; "left" closes them and, when there is
        nothing to close, goes to the folder the item is in. Returns the row to bring into view,
        or -1."""
        flat = self._flat
        order = [it.uid for it in flat]
        if not order:
            return -1
        cur = self._sel[-1] if self._sel and self._sel[-1] in order else None
        if key in ("up", "down"):
            if cur is None:
                i = 0 if key == "down" else len(order) - 1
            else:
                i = max(0, min(len(order) - 1, order.index(cur) + (1 if key == "down" else -1)))
            self.select(order[i], False, bool(shift) and cur is not None)
            return i
        if cur is None or key not in ("left", "right"):
            return -1
        filtering = bool(self._filter.strip() or self._type)     # a filter shows every folder open
        chosen = [self._by_uid[u] for u in self._sel if u in order]
        folders = [it for it in chosen if it.folder and it.kids and not filtering]
        it = self._by_uid[cur]
        if key == "right":
            closed = [f for f in folders if f.u not in self._expanded]
            if closed:
                self._expanded.update(f.u for f in closed)
                self._refresh_rows()
            else:
                i = order.index(cur) + 1
                if i < len(order) and flat[i].up is it:
                    self.select(order[i], False, False)
        else:
            opened = [f for f in folders if f.u in self._expanded]
            if opened:
                self._expanded.difference_update(f.u for f in opened)
                self._refresh_rows()
            elif it.up is not None:
                self.select(it.up.uid, False, False)
        order = [x.uid for x in self._flat]
        last = self._sel[-1] if self._sel else cur
        return order.index(last) if last in order else -1

    @Slot(bool)
    def expandAll(self, on):
        """Open every folder, or close them all."""
        self._expanded = {it.u for it in self._items.values() if it.folder} if on else set()
        self._refresh_rows()

    @Slot(str)
    def setFilter(self, text):
        """The name filter at the bottom of the panel."""
        if text != self._filter:
            self._filter = text
            self._refresh_rows()
            self.changed.emit()

    @Slot(str)
    def setFilterType(self, name):
        """The type filter ("" shows every type)."""
        name = name if name in self._types else ""
        if name != self._type:
            self._type = name
            self._refresh_rows()
            self.changed.emit()

    def _go(self, u, remember=True):
        """Show one folder as the top of the list ("" is the whole project), remembering where
        we came from."""
        if u == self._root:
            return
        if remember:
            self._back.append(self._root)
            self._forward = []
        self._root = u
        self._refresh_rows()
        self.changed.emit()

    @Slot(int)
    def enterFolder(self, uid):
        """Show only this folder's content (the arrows above the list lead back)."""
        it = self._by_uid.get(uid)
        if it is not None and it.folder:
            self._go(it.u)

    @Slot()
    def goUp(self):
        """Show the folder that holds the one shown now."""
        if self._root in self._items:
            self._go(self._items[self._root].parent)

    @Slot()
    def goHome(self):
        """Show the whole project again."""
        self._go("")

    @Slot()
    def goBack(self):
        """Back to the folder shown before (skipping folders that no longer exist)."""
        while self._back:
            u = self._back.pop()
            if u == "" or u in self._items:
                self._forward.append(self._root)
                self._go(u, remember=False)
                return
        self.changed.emit()

    @Slot()
    def goForward(self):
        """Forward again after goBack."""
        while self._forward:
            u = self._forward.pop()
            if u == "" or u in self._items:
                self._back.append(self._root)
                self._go(u, remember=False)
                return
        self.changed.emit()

    def _top_most(self, uids):
        """The items of a set that are not inside another item of the set, in row order."""
        chosen = {uid for uid in uids if uid in self._by_uid}
        names = {self._by_uid[uid].u for uid in chosen}
        place = {it.uid: k for k, it in enumerate(self._flat)}
        out = []
        for uid in sorted(chosen, key=lambda x: place.get(x, len(place))):
            it = self._by_uid[uid]
            p, inside = it.parent, False
            while p:
                if p in names:
                    inside = True
                    break
                p = self._items[p].parent if p in self._items else ""
            if not inside:
                out.append(it)
        return out

    def _moving(self, drag_uid):
        """The items a drag of this row moves: the selection when the row is in it, else the
        row; top-most only."""
        return self._top_most(self._sel if drag_uid in self._sel else [drag_uid])

    def _inside(self, folder_u, names):
        """True when folder_u is one of names or lies inside one of them."""
        p = folder_u
        while p:
            if p in names:
                return True
            p = self._items[p].parent if p in self._items else ""
        return False

    def _destination(self, target_uid, where):
        """(folder unique name, item to place next to or None, before?) for a drop."""
        target = self._by_uid.get(target_uid)
        if target is None or where == "end":
            return self._root, None, False
        if where == "into" and target.folder:
            return target.u, None, False
        return target.parent, target, where == "before"

    def _place(self, items, dest, beside, before):
        """Move items into folder dest (through the Project panel) and give them their place
        in the panel's order. Returns False when Autograph refused the move."""
        names = [it.u for it in items]
        to_move = [it for it in items if it.parent != dest]
        if to_move:
            if not self._native() or any(not it.ptr for it in to_move):
                self.message.emit(NEEDS_PROJECT_PANEL % "Moving items between folders")
                return False
            self._scan()       # the bridge's item map must be current
            if self._call("moveTo", drag_bytes([it.ptr for it in to_move]), dest) != "true":
                self.message.emit("Autograph did not accept this move.")
                return False
            for it in to_move:
                it.parent = dest
            self._kids = None
        order = [k.u for k in self._children(dest) if k.u not in names]
        if beside is not None and beside.u in order:
            at = order.index(beside.u) + (0 if before else 1)
        else:
            at = len(order)
        order[at:at] = names
        self._order[dest] = order
        self._kids = None
        if dest:
            self._expanded.add(dest)
        return True

    @Slot(int, int, str)
    def dropItems(self, drag_uid, target_uid, where):
        """A drag inside the panel ended. where: before / after / into / end."""
        items = self._moving(drag_uid)
        dest, beside, before = self._destination(target_uid, where)
        names = {it.u for it in items}
        if not items or self._inside(dest, names) or (beside is not None and beside.u in names):
            return
        if self._guard("drop", self._place, items, dest, beside, before):
            self._after_edit()
            self._push_selection()      # the Project panel drops its selection when items move

    @Slot(int, int, str)
    def dropItemsCopy(self, drag_uid, target_uid, where):
        """Ctrl + drag: duplicate the compositions of the drag and put the copies there.
        Sources are not duplicated: a copy of footage would only be the same file twice."""
        items = [it for it in self._moving(drag_uid) if it.comp]
        if not items:
            self.message.emit("Only compositions are duplicated with Ctrl + drag. Drag without Ctrl to move sources.")
            return
        dest, beside, before = self._destination(target_uid, where)
        self._duplicate(items, dest, beside.u if beside is not None else "", before)

    def _duplicate(self, items, dest, beside_u, before):
        """Duplicate items with the Project panel's own command (the API has none). The copies
        only exist a turn later, so the rest (finding them, placing them) is left to the poll
        through self._pending."""
        if not self._native():
            self.message.emit(NEEDS_PROJECT_PANEL % "Duplicating")
            return
        before_names = set(self._items)
        self._scan()
        self._call("selectItems", json.dumps([it.u for it in items]), "")
        self._pushed = None
        if self._call("duplicate") != "ok":
            self.message.emit("Autograph could not duplicate the selection.")
            return
        # dest None: a plain "Duplicate", the copies stay in their folder
        self._pending = {"before": before_names, "dest": dest, "beside": beside_u, "first": before, "tries": PENDING_POLLS}

    def _place_copies(self, project):
        """The copies of a duplicate exist now: move them to where they were dropped."""
        p = self._pending
        new = [it for it in self._items.values() if it.u not in p["before"]]
        if not new:
            p["tries"] -= 1
            if p["tries"] <= 0:
                self._pending = None
            return
        self._pending = None
        new = self._top_most([it.uid for it in new]) or new
        if p["dest"] is not None:
            beside = self._items.get(p["beside"])
            self._place(new, p["dest"], beside, p["first"])
        else:
            for it in new:      # a plain "Duplicate": behind what it copies, where possible
                order = [k.u for k in self._children(it.parent) if k.u != it.u]
                self._order[it.parent] = order + [it.u]
                self._kids = None
        self._sel = [it.uid for it in new]
        self._py_sig = None
        self._refresh(project, force=True)
        self._push_selection()
        self.changed.emit()

    def _after_edit(self):
        """Read the project again right after an edit of ours, instead of waiting for the next
        tick."""
        project = Autograph.app.getActiveProject()
        if project is not None and not project.loadingSerialization:
            self._py_sig = None
            self._refresh(project, force=True)
        self.changed.emit()

    # ------------------------------------------------------------------ create, rename, remove

    def _project_item(self, it):
        project = Autograph.app.getActiveProject()
        return project.getItemByName(it.u) if project is not None and it is not None else None

    def _target_folder(self):
        """Where a new item goes: the selected folder, the folder of the selected item, or the
        folder shown as the top."""
        it = self._by_uid.get(self._sel[-1]) if self._sel else None
        if it is None:
            return self._root
        return it.u if it.folder else it.parent

    def _created(self, project, pyitem, rename=True):
        """After making an item: open its folder, select it, and (by default) start renaming it."""
        u = pyitem.getUniqueName()
        parent = pyitem.getParentItem()
        pu = parent.getUniqueName() if parent is not None else ""
        if pu in self._items:
            self._expanded.add(pu)
        self._py_sig = None
        self._refresh(project, force=True)
        it = self._items.get(u)
        if it is not None:
            self._set_sel([it.uid])
            if rename:
                self.renameRequested.emit(it.uid)
        return it

    def _create(self, what):
        """Make a folder, an audio mix or a composition in the selected folder. Returns its row
        id."""
        project = Autograph.app.getActiveProject()
        if project is None:
            return 0
        pu = self._target_folder()
        parent = project.getItemByName(pu) if pu else None
        if what == "folder":
            new = project.createFolder(parent, True)
        elif what == "audio":
            new = project.createAudioMix(parent, True).getProjectItem()
        else:
            new = project.createComposition(parent, True).getProjectItem()
        it = self._created(project, new)
        return it.uid if it is not None else 0

    @Slot(result=int)
    def newFolder(self):
        """The folder button. With several items selected: a new folder that holds them (see
        folderFromSelection). Else an empty folder in the selected folder. Returns its row id
        (0 on failure), as the next two do."""
        if len(self._top_most(self._sel)) > 1:
            return self.folderFromSelection()
        return self._guard("new folder", self._create, "folder") or 0

    @Slot(result=int)
    def folderFromSelection(self):
        """"Add to New Folder": a new folder where the first selected item is, with every
        selected item moved into it, in the order of the rows. Returns the folder's row id."""
        items = self._top_most(self._sel)
        project = Autograph.app.getActiveProject()
        if project is None or not items:
            return 0
        if not self._native() or any(not it.ptr for it in items):
            self.message.emit(NEEDS_PROJECT_PANEL % "Moving items into a folder")
            return 0
        first = items[0]
        made = []

        def run():
            parent = project.getItemByName(first.parent) if first.parent else None
            folder = project.createFolder(parent, True)
            u = folder.getUniqueName()
            made.append(u)
            # the folder takes the first item's place in the panel's order
            order = [x for x in (self._order.get(first.parent) or []) if x != u]
            order += [k.u for k in self._children(first.parent) if k.u != u and k.u not in order]
            order.insert(order.index(first.u) if first.u in order else len(order), u)
            self._order[first.parent] = order
            self._kids = None
            self._py_sig = None
            self._refresh(project, force=True)
            if u in self._items:
                self._place(items, u, None, False)
        self._guard("folder from selection", self._macro, project, "Add to new folder", run)
        self._py_sig = None
        self._refresh(project, force=True)
        it = self._items.get(made[0]) if made else None
        if it is None:
            return 0
        self._expanded.add(it.u)
        self._set_sel([it.uid])
        self._refresh_rows()
        self.changed.emit()
        self.renameRequested.emit(it.uid)
        return it.uid

    def _rows_in_order(self):
        """The selected sources and compositions in the order of the rows (a selected folder
        stands for what is in it)."""
        place = {it.uid: k for k, it in enumerate(self._flat)}
        chosen = self._selection_in_order()
        return sorted(chosen, key=lambda it: place.get(it.uid, len(place) + chosen.index(it)))

    @Slot(result=int)
    def newComposition(self):
        """The composition button. With several sources / compositions selected: one new
        composition that holds them as layers, in the order of the rows (the top row is the
        top layer). Else an empty composition in the selected folder."""
        if sum(1 for it in self._top_most(self._sel) if not it.folder) > 1:
            items = self._rows_in_order()
            if len(items) > 1:
                self._comp_from(items)
                return self._sel[-1] if self._sel else 0
        return self._guard("new composition", self._create, "comp") or 0

    @Slot(result=int)
    def newAudioMix(self):
        """Make an audio mix in the selected folder."""
        return self._guard("new audio mix", self._create, "audio") or 0

    @Slot(int, str)
    def rename(self, uid, name):
        """Rename an item; two items of one folder may not share a name."""
        it = self._by_uid.get(uid)
        name = str(name).strip()
        if it is None or not name or name == it.name:
            return
        if any(k.name == name for k in self._children(it.parent) if k is not it):
            self.message.emit("Another item in this folder is already called \"%s\"." % name)
            return
        pyitem = self._project_item(it)
        if pyitem is not None:
            self._guard("rename", pyitem.setDisplayName, name)
            self._after_edit()

    @Slot()
    def removeSelected(self):
        """Remove the selected items: through the Project panel when it is there (it asks before
        removing something that is in use), else through the API."""
        items = self._top_most(self._sel)
        if not items:
            return
        project = Autograph.app.getActiveProject()
        if self._native():
            # the Project panel's own command: it asks before removing something that is in use
            self._scan()
            self._call("selectItems", json.dumps([it.u for it in items]), "")
            self._call("removeSelected")
        else:
            for it in items:
                pyitem = self._project_item(it)
                if pyitem is not None:
                    self._guard("remove", project.removeItem, pyitem)
        self._sel = []
        self._pushed = None
        self._after_edit()

    @Slot()
    def duplicateSelected(self):
        """Duplicate the selected items (folders cannot be duplicated)."""
        items = [it for it in self._top_most(self._sel) if not it.folder]
        if items:
            self._duplicate(items, None, "", False)

    @Slot()
    def importFiles(self):
        """Autograph's own import dialog; the files land in the Project panel's selected folder."""
        if not self._native():
            self.message.emit(NEEDS_PROJECT_PANEL % "Importing")
            return
        self._call("importMedia")
        self._py_sig = None

    def _import_kinds(self):
        """The kinds of import the Project panel's "Import Files" button offers (stills and
        video, image sequences, 3D assets, tables, fonts, sub-projects): [{id, label, icon}]."""
        if not self._imports and self._native():
            try:
                self._imports = [e for e in json.loads(self._call("importEntries") or "[]") if e.get("id")]
            except ValueError:
                self._imports = None
        return list(self._imports or [])

    @Slot(result="QVariantList")
    def importMenu(self):
        """Entries for a list of the kinds of import ([] without the Project panel)."""
        return [{"id": "import:" + e["id"], "label": e.get("label", ""), "icon": e.get("icon", ""), "sep": False, "sub": []}
                for e in self._import_kinds()]

    @Slot(str)
    def importAs(self, kind):
        """Autograph's import dialog for one kind of file (an id of _import_kinds). An image
        sequence can only be imported this way: the plain dialog takes single files."""
        if not self._native():
            self.message.emit(NEEDS_PROJECT_PANEL % "Importing")
            return
        if self._import_hook is not None:
            self._import_hook(kind)
            return

        def run():
            if self._call("importAs", kind) != "ok":
                self.message.emit("Autograph's Project panel does not offer this kind of import.")
            self._py_sig = None
        # on the next turn: the menu closes first, and the dialog may not return until it is answered
        QTimer.singleShot(0, lambda: self._guard("import", run))

    @Slot("QVariantList", int, bool, result=bool)
    def importUrls(self, urls, target_uid, drop):
        """Files dragged in from the file manager. drop = False only asks whether they fit."""
        if not self._native():
            return False
        target = self._by_uid.get(target_uid)
        pu = self._root if target is None else (target.u if target.folder else target.parent)
        ok = self._call("importUrls", list(urls), pu, bool(drop)) == "true"
        if drop:
            if pu:
                self._expanded.add(pu)
            self._py_sig = None
        return ok

    @Slot(int)
    def openItem(self, uid):
        """Double click: a folder opens or closes, a composition opens in the Timeline, anything
        else does what a double click in the Project panel does."""
        it = self._by_uid.get(uid)
        if it is None:
            return
        if it.folder:
            self.toggleExpanded(uid)
            return
        if it.comp:
            # a node graph opens in the Node Graph panel: in the Timeline it is a stack of
            # hidden layers
            ng = ap_backend.node_graph()
            if ng is not None and self._ng_kinds.get(it.u) in (ng.GRAPH, ng.FOLDER) and ng.open_graph(it.u):
                return

            def run():
                project = Autograph.app.getActiveProject()
                comp = self._project_item(it).getMainEffectInstance()
                tl = project.getLastFocusedTimelinePanel()
                if tl is not None and isinstance(comp, Autograph.Composition):
                    tl.activeComposition = comp
            self._guard("open composition", run)
        elif self._native():
            self._call("doubleClick", it.u)

    # ------------------------------------------------------------------ compositions from sources

    def _seconds(self, text, fps):
        """A duration as the Project panel writes it ("0:00:03:12", the last part frames) in
        seconds."""
        parts = re.split(r"[:;]", text.strip())
        try:
            nums = [int(p) for p in parts]
        except ValueError:
            return 0.0
        if len(nums) != 4:
            return 0.0
        return nums[0] * 3600 + nums[1] * 60 + nums[2] + (nums[3] / fps if fps > 0 else 0.0)

    def _bare(self, name):
        """A source's name without its file extension."""
        return os.path.splitext(name)[0] if "." in name[1:] else name

    def _free_name(self, parent_u, name, used=None):
        """``name``, or "name 2"..., whichever no item of the folder has yet. ``used``: names
        given earlier in the same run, per folder."""
        taken = {k.name for k in self._children(parent_u)}
        if used is not None:
            taken |= used.setdefault(parent_u, set())
        final, n = name, 2
        while final in taken:
            final, n = "%s %d" % (name, n), n + 1
        if used is not None:
            used[parent_u].add(final)
        return final

    def _specs(self, it, pyitem, layer=None):
        """(width, height, frames per second, seconds) of a source or a composition; 0 where
        it is not known. A source's come from the Project panel's columns."""
        if it.comp:
            comp = pyitem.getMainEffectInstance()
            fmt = comp.getFormat()
            return int(fmt[0]), int(fmt[1]), float(comp.framerate), float(comp.duration)
        w = h = 0
        m = re.match(r"\s*(\d+)\s*x\s*(\d+)", self._col(it, "Resolution"))
        if m:
            w, h = int(m.group(1)), int(m.group(2))
        elif layer is not None:
            try:
                b = layer.getBoundingBox(Autograph.Layer2D.BBoxType.Source, 0.0)
                w, h = int(round(b[2] - b[0])), int(round(b[3] - b[1]))
            except Exception:
                pass
        fps = 0.0
        try:
            fps = float(self._col(it, "Framerate") or 0)
        except ValueError:
            pass
        return w, h, fps, self._seconds(self._col(it, "Duration"), fps if fps > 0 else 30.0)

    def _shape(self, comp, w, h, fps, secs):
        """Give a composition a size, frame rate and duration (each only when it is known)."""
        if w > 0 and h > 0:
            comp.setFormat(w, h, 1.0)
        if fps > 0:
            comp.framerate = fps
        if secs > 0:
            comp.duration = secs

    def _behind(self, it, new_u):
        """Give a new item its place in the panel's order: right behind ``it``."""
        # The saved order (which may already hold items made a moment ago that the panel has
        # not read yet), then the items that came after it was saved: the rows as shown.
        order = [u for u in (self._order.get(it.parent) or []) if u != new_u]
        order += [k.u for k in self._children(it.parent) if k.u != new_u and k.u not in order]
        if it.u in order:
            order.insert(order.index(it.u) + 1, new_u)
            self._order[it.parent] = order
            self._kids = None

    def _leaves(self, folder_u):
        """Every item inside a folder that is not a folder itself, depth first in the panel's
        order."""
        out, stack = [], list(self._children(folder_u))
        while stack:
            k = stack.pop(0)
            if k.folder:
                stack[0:0] = self._children(k.u)
            else:
                out.append(k)
        return out

    def _selection_in_order(self, sources=True, comps=True):
        """The selected sources and compositions in the order they were selected. A selected
        folder stands for what is in it, in row order."""
        top = {it.uid for it in self._top_most(self._sel)}
        out = []
        for uid in self._sel:
            it = self._by_uid.get(uid)
            if it is None or uid not in top:
                continue
            group = self._leaves(it.u) if it.folder else [it]
            for k in group:
                if k not in out and ((comps and k.comp) or (sources and not k.comp and not k.folder)):
                    out.append(k)
        return out

    def selected_compositions(self):
        """For the Presets panel: the selected compositions (those in selected folders too), in
        the order they were selected."""
        out = []
        for it in self._selection_in_order(sources=False):
            item = self._project_item(it)
            eff = item.getMainEffectInstance() if item is not None else None
            if isinstance(eff, Autograph.Composition):
                out.append(eff)
        return out

    def _macro(self, project, title, fn):
        """Run fn as one undo step. Exceptions are not caught here (unlike the Outliner's
        _macro): the callers wrap it in _guard."""
        began = False
        try:
            project.beginUndoMacro(title)
            began = True
        except Exception:
            pass
        try:
            return fn()
        finally:
            if began:
                project.endUndoMacro()

    @Slot(result=int)
    def compsFromSelection(self):
        """One composition per selected source or composition, with its name, size, frame rate
        and duration and the item as its only layer. Returns how many were made."""
        project = Autograph.app.getActiveProject()
        sources = [it for it in self._top_most(self._sel) if not it.folder]
        # a selected folder stands for the sources in it (not for its compositions)
        for folder in [it for it in self._top_most(self._sel) if it.folder]:
            for k in self._leaves(folder.u):
                if not k.comp and k not in sources:
                    sources.append(k)
        if project is None or not sources:
            self.message.emit("Select one or more sources or compositions first.")
            return 0
        made = []
        used = {}       # folder -> names given in this run

        def run():
            """One composition per source: named after it, shaped like it, with the source as
            its only layer."""
            for it in sources:
                pyitem = self._project_item(it)
                if pyitem is None:
                    continue
                parent = project.getItemByName(it.parent) if it.parent else None
                comp = project.createComposition(parent, True)
                comp_item = comp.getProjectItem()
                comp_item.setDisplayName(self._free_name(it.parent, self._bare(it.name), used))
                layer = Autograph.Layer2D(pyitem)
                comp.addLayer(layer, True)
                layer.setDisplayName(it.name)
                w, h, fps, secs = self._specs(it, pyitem, layer)
                if not it.comp:
                    secs = self._seconds(self._col(it, "Duration"), fps if fps > 0 else float(comp.framerate))
                self._shape(comp, w, h, fps, secs)
                made.append(comp_item.getUniqueName())
                self._behind(it, made[-1])      # the composition right behind its source
        self._guard("compositions from sources", self._macro, project, "Compositions from sources", run)
        self._py_sig = None
        self._refresh(project, force=True)
        self._set_sel([self._items[u].uid for u in made if u in self._items])
        return len(made)

    @Slot(result=int)
    def compFromSelection(self):
        """One composition that holds every selected source and composition as a layer, in
        the order they were selected: the first one is the top layer. Size and frame rate are
        the first one's, the duration the longest one's. Returns the number of layers."""
        return self._comp_from(self._selection_in_order())

    def _comp_from(self, items):
        """One composition with these sources and compositions as its layers, the first one
        on top. The composition ends up selected. Returns the number of layers."""
        project = Autograph.app.getActiveProject()
        if project is None or not items:
            self.message.emit("Select the sources and compositions that should go into the composition first.")
            return 0
        first = items[0]
        made = []
        layers = []

        def run():
            """One composition with every selected item as a layer, the first selected on top."""
            parent = project.getItemByName(first.parent) if first.parent else None
            comp = project.createComposition(parent, True)
            comp_item = comp.getProjectItem()
            comp_item.setDisplayName(self._free_name(first.parent, self._bare(first.name)))
            made.append(comp_item.getUniqueName())
            shape, longest = None, 0.0
            # addLayer puts a layer on top of the others: add the last selected one first
            for it in reversed(items):
                pyitem = self._project_item(it)
                if pyitem is None:
                    continue
                try:
                    layer = Autograph.Layer2D(pyitem)
                    comp.addLayer(layer, True)
                except Exception:
                    log("sources: %s cannot be a layer: %s" % (it.name, traceback.format_exc().strip().splitlines()[-1]))
                    continue
                layer.setDisplayName(it.name)
                layers.append(it.name)
                w, h, fps, secs = self._specs(it, pyitem, layer)
                longest = max(longest, secs)
                if it is first:
                    shape = (w, h, fps)
            if shape is not None:
                self._shape(comp, shape[0], shape[1], shape[2], longest)
            elif longest > 0:
                comp.duration = longest
            self._behind(first, made[-1])
        self._guard("composition from selection", self._macro, project, "Composition from selection", run)
        self._py_sig = None
        self._refresh(project, force=True)
        self._set_sel([self._items[u].uid for u in made if u in self._items])
        if made and not layers:
            self.message.emit("None of the selected items can be a layer; the composition is empty.")
        return len(layers)

    # ------------------------------------------------------------------ composition from EXR passes

    # -- stills into image sequences

    def _read_file(self, it):
        """(reader, file path) of a source that reads a file; (None, "") for anything else."""
        if it is None or it.folder or it.comp:
            return None, ""
        try:
            pyitem = self._project_item(it)
            eff = pyitem.getMainEffectInstance() if pyitem is not None else None
            param = eff.param("inputFile") if eff is not None else None
            path = str(param.getValues(Autograph.KeyFrame.InvalidTime)[0]) if param is not None else ""
        except Exception:
            return None, ""
        return (eff, path) if path else (None, "")

    def _still_file(self, it):
        """(reader, file path) of a source that reads one image file; (None, "") for anything
        else, a sequence included."""
        eff, path = self._read_file(it)
        if eff is None or "#" in path or os.path.splitext(path)[1].lower() not in SEQUENCE_EXTENSIONS:
            return None, ""
        return eff, path

    def _sequence_plan(self):
        """The selected stills that can become image sequences (the stills inside selected
        folders too): [(item, reader, the sequence's path, how many frames are on the disk)].
        A still qualifies when its file name ends in a frame number and the folder holds more
        files that differ in that number only. Of several stills of one sequence only the first
        is taken, and none when the project already has that sequence: the others would become
        copies of it."""
        items = []
        for k in self._top_most(self._sel):
            for x in (self._leaves(k.u) if k.folder else [k]):
                if x not in items:
                    items.append(x)
        plan, listed = [], {}
        seen = {os.path.normcase(os.path.normpath(p)) for p in (self._read_file(k)[1] for k in self._items.values()) if "#" in p}
        for it in items:
            eff, path = self._still_file(it)
            if eff is None:
                continue
            folder, name = os.path.split(path)
            m = _FRAME_NUMBER.match(name)
            if m is None:
                continue
            head, digits, tail = m.group(1), m.group(2), m.group(3)
            pattern = os.path.join(folder, head + "#" * len(digits) + tail)
            key = os.path.normcase(os.path.normpath(pattern))
            if key in seen:
                continue
            if folder not in listed:
                try:
                    listed[folder] = os.listdir(folder)
                except OSError:
                    listed[folder] = []
            lo_head, lo_tail = head.lower(), tail.lower()
            frames = sum(1 for n in listed[folder]
                         if len(n) == len(name) and n.lower().startswith(lo_head) and n.lower().endswith(lo_tail)
                         and n[len(head):len(head) + len(digits)].isdigit())
            if frames < 2:
                continue
            seen.add(key)
            plan.append((it, eff, pattern, frames))
        return plan

    @Slot(result=int)
    def toImageSequences(self):
        """Turn the selected stills into image sequences: each reader is pointed at its file
        name with the frame number replaced by one "#" per digit, which is how Autograph writes
        a sequence. The item keeps its place; when it was named after its file, the name gets
        the "#"s too, as Autograph names an imported sequence. One undo step. Returns how many
        were converted."""
        plan = self._sequence_plan()
        if not plan:
            self.message.emit("None of the selected images is a frame of an image sequence.")
            return 0
        project = Autograph.app.getActiveProject()
        done = []

        def run():
            for it, eff, pattern, _frames in plan:
                old = os.path.basename(str(eff.param("inputFile").getValues(Autograph.KeyFrame.InvalidTime)[0]))
                eff.param("inputFile").setValue(pattern, Autograph.KeyFrame.InvalidTime, 0, True)
                new = os.path.basename(pattern)
                pyitem = self._project_item(it)
                if pyitem is not None:
                    for was, now in ((old, new), (os.path.splitext(old)[0], os.path.splitext(new)[0])):
                        if it.name == was:
                            pyitem.setDisplayName(self._free_name(it.parent, now))
                            break
                done.append(it)
        self._guard("to image sequences", self._macro, project, "Sources: convert to image sequences", run)
        self._py_sig = None
        self._poll()
        if done:
            self.message.emit("Converted 1 image to an image sequence." if len(done) == 1
                              else "Converted %d images to image sequences." % len(done))
        return len(done)

    def _passes(self, it):
        """The passes of an EXR source (the entries of its reader's "Output Part": the layers
        of a multi-layer file or the parts of a multi-part one); [] for anything else."""
        if it is None or it.folder or it.comp:
            return []
        try:
            eff = self._project_item(it).getMainEffectInstance()
            path = str(eff.param("inputFile").getValues(Autograph.KeyFrame.InvalidTime)[0])
            if not path.lower().endswith(".exr"):
                return []
            # The Param and its menu stay referenced until the entries are read: a menu whose
            # owner was collected in between is a stale read, and that crashed Autograph on quit.
            param = eff.param("outputPart")
            menu = param.getMenu()
            entries = list(menu.getEntries())
            return [e.entryID for e in entries if e.entryID]
        except Exception:
            return []

    @Slot(result=int)
    def compFromPasses(self):
        """A composition with one layer per pass of the selected EXR source. It is Autograph's
        own "Create Composition from EXR passes" (a command of the Project panel's right-click
        menu); when that cannot be reached the composition is built here. Returns the number
        of passes, 0 when nothing was made."""
        project = Autograph.app.getActiveProject()
        sel = self._top_most(self._sel)
        it = sel[0] if len(sel) == 1 else None
        parts = self._passes(it)
        if project is None or len(parts) < 2:
            self.message.emit("Select one EXR source that holds more than one pass.")
            return 0
        before = set(self._items)
        if self._native() and self._native_passes:
            self._scan()
            self._call("selectItems", json.dumps([it.u]), it.u)
            self._pushed = {it.u}
            if self._call("contextAction", it.u, EXR_PASSES_ENTRY) == "ok":
                # the composition may only be there a moment later: _passes_arrived
                self._pending_passes = {"before": before, "src": it.u, "tries": PENDING_POLLS}
                self._py_sig = None
                self._refresh(project, force=True)
                self._passes_arrived(project)
                return len(parts)
            log("sources: the Project panel's menu has no \"%s\"; building the passes composition here" % EXR_PASSES_ENTRY)
        made = []

        def run():
            """The panel's own version: one layer per pass, each reading its pass of the same
            file."""
            pyitem = self._project_item(it)
            parent = project.getItemByName(it.parent) if it.parent else None
            comp = project.createComposition(parent, True)
            comp_item = comp.getProjectItem()
            comp_item.setDisplayName(self._free_name(it.parent, self._bare(it.name).rstrip("#").rstrip("._- ") or it.name))
            made.append(comp_item.getUniqueName())
            layer = None
            for part in parts:      # as Autograph does it: the first pass is the bottom layer
                layer = Autograph.Layer2D(pyitem)
                comp.addLayer(layer, True)
                layer.setDisplayName(part)
                # every layer has a reader of its own; its "Output Part" chooses the pass
                reader = layer.param("source").getGeneratorEffect(0)
                reader.param("outputPart").setValue(part, Autograph.KeyFrame.InvalidTime, 0, True)
            self._shape(comp, *self._specs(it, pyitem, layer))
        self._guard("composition from passes", self._macro, project, "Composition from passes", run)
        self._pending_passes = {"before": before, "src": it.u, "tries": 1}
        self._py_sig = None
        self._refresh(project, force=True)
        self._passes_arrived(project)
        return len(parts) if made else 0

    def _passes_arrived(self, project):
        """The composition of compFromPasses exists now (or never will): tidy its name, put it
        behind its source and select it."""
        p = self._pending_passes
        new = [k for k in self._items.values() if k.u not in p["before"] and k.comp]
        if not new:
            p["tries"] -= 1
            if p["tries"] <= 0:
                self._pending_passes = None
                self.message.emit("Autograph made no composition from this file's passes.")
            return
        self._pending_passes = None
        src = self._items.get(p["src"])
        for k in new:
            # a sequence's file name carries its frame placeholder ("shot.####"): drop it
            tidy = k.name.rstrip("#").rstrip("._- ")
            if tidy and tidy != k.name:
                pyitem = self._project_item(k)
                if pyitem is not None:
                    self._guard("rename", pyitem.setDisplayName, self._free_name(k.parent, tidy))
            if src is not None and src.parent == k.parent:
                self._behind(src, k.u)
        self._py_sig = None
        self._refresh(project, force=True)
        self._set_sel([k.uid for k in new if k.uid in self._by_uid])

    # ------------------------------------------------------------------ render queue

    @Slot(result=int)
    def addToRenderQueue(self):
        """A render entry for every selected composition (and for those in selected folders),
        in the order they were selected. Returns how many were added."""
        project = Autograph.app.getActiveProject()
        items = self._selection_in_order(sources=False)
        if project is None or not items:
            self.message.emit("Select one or more compositions first.")
            return 0
        added = []

        def run():
            """A render entry for each selected composition."""
            manager = project.getRenderManager()
            for it in items:
                comp = self._project_item(it).getMainEffectInstance()
                if not isinstance(comp, Autograph.Composition):
                    continue
                made = manager.createRenderForComposition(comp)     # (render, instance, file)
                self._keep.extend(made)
                manager.insertRender(made[0])
                added.append(it.name)
        self._guard("add to render queue", run)
        if added:
            self.message.emit("\"%s\" added to the Render Queue." % added[0] if len(added) == 1
                              else "%d compositions added to the Render Queue." % len(added))
        else:
            self.message.emit("Nothing could be added to the Render Queue.")
        return len(added)

    # ------------------------------------------------------------------ order

    @Slot(int)
    def sortByName(self, uid):
        """Put a folder's content (0 = everything shown) in name order, folders first. It is a
        one-time sort: the order stays the panel's own afterwards."""
        it = self._by_uid.get(uid)
        tops = [it.u] if it is not None and it.folder else [self._root]
        while tops:
            pu = tops.pop()
            kids = self._children(pu)
            kids.sort(key=lambda k: (not k.folder, k.name.lower()))
            self._order[pu] = [k.u for k in kids]
            tops.extend(k.u for k in kids if k.folder)
        self._kids = None
        self._refresh_rows()

    # ------------------------------------------------------------------ drags that leave the panel

    @Slot(int, result=str)
    def beginDrag(self, drag_uid):
        """A drag starts. Returns the Project panel's drag data for the dragged items, which
        the Timeline, the viewer and the Outliner take ("" when it cannot be made)."""
        self._drag = True
        items = self._moving(drag_uid)
        if not self._native() or not items or any(not it.ptr for it in items):
            return ""
        return bytes(drag_bytes([it.ptr for it in items])).decode("ascii")

    @Slot(int)
    def externalDrag(self, drag_uid):
        """The drag left the panel. Nothing is selected for it, as in the Outliner: an item is
        selected when a click on it is over, not when it is dragged. A selection made here
        would become the Project panel's, the Attributes panel would switch to the dragged
        item, and the layer whose source input the drag is meant for would be gone from it.
        Whoever takes the drop reads the drag's data (items_for_drag)."""

    @Slot()
    def endDrag(self):
        """A drag is over, wherever it ended."""
        self._drag = False
        self._py_sig = None

    # ------------------------------------------------------------------ right-click menu

    @Slot(int, result="QVariantList")
    def itemMenu(self, uid):
        """Entries of the right-click menu: [{id, label, sep, sub}], ``sub`` a list of the same
        for a side list. uid 0 = the empty area: only what makes or imports something."""
        it = self._by_uid.get(uid)
        sel = self._top_most(self._sel) if it is not None else []
        n_src = sum(1 for k in sel if not k.folder)      # sources and compositions
        n_fold = sum(1 for k in sel if k.folder)
        out = []

        def add(i, label, sub=None):
            out.append({"id": i, "label": label, "icon": "", "sep": False, "sub": sub or []})

        def sep():
            if out and not out[-1]["sep"]:
                out.append({"id": "", "label": "", "icon": "", "sep": True, "sub": []})
        if it is not None:
            if n_src or n_fold:
                add("comps", "Composition from Source" if n_src == 1 and not n_fold
                    else ("Compositions from Sources (%d)" % n_src if not n_fold else "Compositions from Sources in Selection"))
            if self._selection_in_order():
                add("compSel", "Composition from Selection")
            if len(sel) == 1 and len(self._passes(sel[0])) > 1:
                add("compPasses", "Create Composition from Passes")
            n_seq = len(self._sequence_plan())
            if n_seq:
                add("toSequence", "Convert to Image Sequence" if n_seq == 1 else "Convert to Image Sequences (%d)" % n_seq)
            sep()
            n_comp = len(self._selection_in_order(sources=False))
            if n_comp:
                add("renderQueue", "Add Composition to Render Queue" if n_comp == 1 else "Add Compositions to Render Queue (%d)" % n_comp)
                sep()
            if it.comp:
                add("open", "Open in Timeline")
            if it.folder:
                add("enter", "Show Only This Folder")
            add("toFolder", "Add to New Folder")
            add("rename", "Rename")
            if any(not k.folder for k in sel):
                add("duplicate", "Duplicate")
            add("remove", "Remove")
            sep()
        add("newComp", "New Composition")
        kinds = self.importMenu()
        add("import", "Import Files" if kinds else "Import Files…", kinds)
        add("newFolder", "New Folder")
        add("newAudio", "New Audio Mix")
        sep()
        if it is not None and it.folder:
            add("sortFolder", "Sort This Folder By Name")
        add("sortAll", "Sort Everything By Name")
        add("selectAll", "Select All")
        return out

    @Slot(int, str)
    def itemAction(self, uid, action):
        """Run the entry of the right-click menu that was chosen (the ids are the ones itemMenu
        gave)."""
        if action == "open":
            self.openItem(uid)
        elif action == "enter":
            self.enterFolder(uid)
        elif action == "comps":
            self.compsFromSelection()
        elif action == "compSel":
            self.compFromSelection()
        elif action == "compPasses":
            self.compFromPasses()
        elif action == "toSequence":
            self.toImageSequences()
        elif action == "renderQueue":
            self.addToRenderQueue()
        elif action == "duplicate":
            self.duplicateSelected()
        elif action == "remove":
            self.removeSelected()
        elif action == "newComp":
            self._guard("new composition", self._create, "comp")
        elif action == "newAudio":
            self.newAudioMix()
        elif action == "newFolder":
            self._guard("new folder", self._create, "folder")
        elif action == "toFolder":
            self.folderFromSelection()
        elif action == "import":
            self.importFiles()
        elif action.startswith("import:"):
            self.importAs(action[len("import:"):])
        elif action == "sortFolder":
            self.sortByName(uid)
        elif action == "sortAll":
            self.sortByName(0)
        elif action == "selectAll":
            self.selectAll()

    @Slot(int)
    def menuOn(self, uid):
        """A right click on a row that is not selected selects it first, as everywhere."""
        if uid in self._by_uid and uid not in self._sel:
            self._anchor = uid
            self._set_sel([uid])

    # ------------------------------------------------------------------ for the test script

    @Slot(result="QVariantList")
    def debugRows(self):
        """A plain snapshot of the rows (used by the tests)."""
        return [dict(r.static, state=r.state, unique=r.params[0].u, parentUnique=r.params[0].parent) for r in self._rows.rows]

    @Slot()
    def refreshNow(self):
        """Read the project again now instead of on the next tick (used by the tests)."""
        self._py_sig = None
        self._poll()

    @Slot(result="QVariantMap")
    def debugState(self):
        """A plain snapshot of the panel's state (used by the tests)."""
        return {"native": self._native(), "items": len(self._items), "sel": [self._by_uid[u].u for u in self._sel if u in self._by_uid],
                "root": self._root, "pending": self._pending is not None, "header": dict(self._header), "types": list(self._types), "columns": [list(c) for c in self._cols],
                "previewOn": self._preview_on, "preview": dict(self._preview),
                "order": {k: list(v) for k, v in self._order.items()}}
