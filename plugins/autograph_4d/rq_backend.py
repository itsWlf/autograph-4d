"""Backend of the Render Queue panel, an alternative to Autograph's Render Manager.

It shows the project's render list (Autograph.RenderManager) as two levels, composition
entries and their outputs, plus folders of its own for organisation. What each side does:

- The Python API (RenderManager / CompRender / CompRenderInstance / CompRenderFile) builds and
  edits the list: add, remove, reorder, enable, change composition, set encoder parameters.
- The native Render Manager panel's QML objects, reached through qml/components/
  RqNativeBridge.qml, give everything else: the node object behind each entry (every setting,
  the resolved file path, progress), the choice lists, the encoder parameters, and the only
  way to start a render without a command-line licence.

Rules learnt the hard way:
- Never construct a CompRenderInstance by hand: insertFile on it deadlocks Autograph. Entries
  are made with RenderManager.createRenderForComposition and then inserted.
- The objects createRenderForComposition returns are not the wrappers the manager hands out
  afterwards; always fetch entries again from the manager.
- A CompRenderFile made by hand is half set up too (no name, no folder): outputs are added
  with the instance node's addRenderFile(), and the container is changed with the file node's
  updateFormat(), as the Render Manager does.
- An image sequence whose file name has no '#' makes Autograph open a blocking question box
  when the render starts. The panel adds "_####" itself.
"""
import json
import os
import re
import string
import time
import traceback

import Autograph
from PySide6.QtCore import (QAbstractItemModel, QMetaObject, QModelIndex, QObject, Property, QTimer, QUrl, Signal,
                            Slot, Q_ARG, Q_RETURN_ARG)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

from ap_backend import Row, RowModel, _children
from ap_log import log
import rq_presets
from ap_projsel import ProjectSelection, resolve_item

try:
    from shiboken6 import isValid as _is_valid
except Exception:  # pragma: no cover
    def _is_valid(obj):
        return obj is not None

try:
    from shiboken6 import getCppPointer as _cpp_pointer
except Exception:  # pragma: no cover
    _cpp_pointer = None

POLL_MS = 200
HOLD_TICKS = 15             # polls that keep 100 % shown after a render (~3 s)
START_GRACE_TICKS = 6       # polls a requested render gets to begin (~1.2 s)
NATIVE_SEARCH_S = 3.0       # how often the Render Manager's item is looked for while missing
MIRROR_REBUILD_S = 0.8      # the bridge's mirror of the native tree is rebuilt at most this often
MAX_ENCODER_ROWS = 60       # encoder parameters read per model, at most
MAX_NAME_SUFFIX = 100       # "_v2" ... "_v99" tried for a new output whose file collides
MAX_PASTED_PATH = 400       # longer clipboard text is not taken for a path
SPLIT_MIN, SPLIT_MAX, SPLIT_DEFAULT = 0.2, 0.8, 0.42    # share of the width taken by the list
SEQ_SUFFIX = "_####"
_FRAME_COUNTER = re.compile(r"[_.\- ]?#+")     # a "#" run and the separator before it
_WORD_CHARS = string.ascii_letters + string.digits + "_"
# File extension of a container where it differs from the container's id.
EXTENSIONS = {"matroska": "mkv", "mpeg": "mpg", "jp2000": "jp2", "mxf_opatom": "mxf"}
RANGE_MODES = [{"id": "source", "label": "Composition Range"}, {"id": "custom", "label": "Custom Range"},
               {"id": "workAreas", "label": "Composition Work Areas"}]
INTERLACE = [{"id": "None", "label": "No"}, {"id": "Upper", "label": "Upper Field First"},
             {"id": "Lower", "label": "Lower Field First"}]
CUSTOM_PRESET = "(custom)"
# Settings of a render instance (Format tab) and the naming of an output, copied when an
# entry or an output is duplicated.
INST_PROPS = ("custom_format_id", "custom_format_width", "custom_format_height", "custom_format_par", "frame_range_mode_id",
              "custom_start_time", "custom_end_time", "frame_step", "override_framerate", "framerate_override")
# What the File Name field understands, for the list beside it: (token, what it stands for).
# "$comp" follows the composition's name as long as it leads or ends the name; "#" is
# Autograph's own (one per digit of the frame number); the others are the panel's and are
# filled in at the moment the name is set (Autograph keeps a plain name).
NAME_TOKENS = (("$comp", "Composition name"),
               ("####", "Frame number (image sequences)"),
               ("$project", "Project file name"),
               ("$width", "Composition width"),
               ("$height", "Composition height"),
               ("$fps", "Frame rate"),
               ("$date", "Today's date (YYYY-MM-DD)"),
               ("$time", "Time now (HHMM)"))

NAME_PROPS = ("inherit_basename", "is_prefix", "presufix", "name")
# "params": the composition's custom parameters. That tab has no fields of ours: QML shows
# Autograph's own parameter tree on the render instance's compositionCustomParamsModel.
TABS = ("format", "output", "params")
BUILTIN_FORMS = {"_mainForm", "renderParams", "colorManagementForm"}


def _norm(path):
    return os.path.normcase(os.path.normpath(path)) if path else ""


def _ptr(obj):
    """Address of the C++ object behind a QObject wrapper: tells two nodes apart for certain."""
    try:
        return int(_cpp_pointer(obj)[0]) if _cpp_pointer is not None else id(obj)
    except Exception:
        return id(obj)


def _strip_tags(text):
    return re.sub(r"<[^>]+>", "", text or "").strip()


def _fraction(percent):
    """A progress value of the Render Manager as 0..1 for a bar. Autograph counts in percent
    (0..100) while a render runs and gives -1 when none does; -1 stays -1."""
    try:
        v = float(percent)
    except (TypeError, ValueError):
        return -1.0
    return -1.0 if v < 0.0 else min(1.0, v / 100.0)


class _Out:
    """One output file of an entry (a CompRenderFile), with its native nodes and what the panel
    adds to it (preset, relative folder)."""
    __slots__ = ("uid", "file", "inst", "node", "inst_node", "path", "preset", "modified", "rel", "rel_abs")

    def __init__(self, uid, f):
        self.uid = uid
        self.file = f
        self.inst = None
        self.node = None        # VideoRenderFileModel (QObject) once the bridge has it
        self.inst_node = None   # CompInstancerModel of its render instance
        self.path = ()          # (render, instance, file) indices in the native tree
        self.preset = ""        # name of the preset last applied here
        self.modified = False   # changed through this panel since
        self.rel = ""           # the export folder as typed relative to the project file ("./renders")
        self.rel_abs = ""       # the folder that stood for when it was last applied


class _Comp:
    """One entry of the render list (a CompRender): its instances, outputs and native nodes."""
    __slots__ = ("uid", "render", "insts", "outs", "node", "inst_node", "inst_nodes", "expanded", "index", "rel", "rel_abs")

    def __init__(self, uid, render):
        self.uid = uid
        self.render = render
        self.insts = []
        self.outs = []
        self.node = None        # CompRenderModel
        self.inst_node = None   # CompInstancerModel of the first instance
        self.inst_nodes = []    # of every instance, in order
        self.expanded = True
        self.index = 0
        self.rel = ""           # as for an output
        self.rel_abs = ""


class _Folder:
    """A folder of the panel's own (not in Autograph's render list), saved in the project."""
    __slots__ = ("uid", "name", "collapsed", "items")

    def __init__(self, uid, name):
        self.uid = uid
        self.name = name
        self.collapsed = False
        self.items = []


class Backend(QObject):
    """Everything RenderQueue.qml talks to: the entries, outputs and folders as rows, the
    settings of the selection, and rendering."""
    changed = Signal()          # toolbar state, bridge, rendering
    detailChanged = Signal()
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = RowModel(self)
        self._fields = RowModel(self)
        self._presets = rq_presets.shared()
        self._uid = 0
        self._rm = None
        self._project = None
        self._comps = []            # _Comp in the manager's order
        self._root = []             # _Folder and _Comp in the panel's order
        self._by_uid = {}
        self._sel = []              # selected uids, primary last
        self._anchor = -1
        self._row_sig = None
        self._field_sig = None
        self._detail = {}
        self._tab = "output"
        self._collapsed_groups = set()
        self._bridge = None
        self._native_item = None
        self._next_native_search = 0.0
        self._bridge_ready = False
        self._menus = {}
        self._menu_sig = None
        self._compositions = []
        self._comp_objs = {}
        self._comps_tick = 0
        self._rendering = False
        self._progress = 0.0
        self._mark_paint = None     # what a drag over the render markers sets (True / False), while it runs
        self._plan = {}             # comp uid -> 0 waiting / 1 running / 2 done, for the progress bar
        self._restore = None        # enabled flags to put back after a quick render
        self._start_ticks = 0
        self._mirror_rebuilt = 0.0
        self._hold = 0
        self._fresh = set()         # ids of outputs added here that still need a unique name
        self._path_clip = ""
        self._pending_layout = None
        self._marquee_base = []     # the selection a rectangle selection adds to
        self._split = SPLIT_DEFAULT
        self._active = True
        self._projsel = ProjectSelection()
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties for QML

    rows = Property(QObject, lambda self: self._rows, constant=True)
    fields = Property(QObject, lambda self: self._fields, constant=True)
    detail = Property("QVariantMap", lambda self: self._detail, notify=detailChanged)
    nativeItem = Property(QObject, lambda self: self._native_item, notify=changed)
    bridgeReady = Property(bool, lambda self: self._bridge_ready, notify=changed)
    rendering = Property(bool, lambda self: self._rendering, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    hasEntries = Property(bool, lambda self: bool(self._comps) or bool(self._root), notify=changed)
    selectionCount = Property(int, lambda self: len(self._sel), notify=detailChanged)
    compositions = Property("QVariantList", lambda self: self._compositions, notify=changed)
    presetNames = Property("QVariantList", lambda self: self._presets.names(), notify=detailChanged)

    def _set_tab(self, v):
        """The settings tab on the right (Format, Output, Parameters)."""
        if v in TABS and v != self._tab:
            self._tab = v
            self._field_sig = None
            self.detailChanged.emit()
            self._refresh_detail()

    tab = Property(str, lambda self: self._tab, _set_tab, notify=detailChanged)

    def _set_split(self, v):
        v = max(SPLIT_MIN, min(SPLIT_MAX, float(v)))
        if abs(v - self._split) > 1e-4:
            self._split = v
            self.changed.emit()

    # Share of the panel's width taken by the list.
    split = Property(float, lambda self: self._split, _set_split, notify=changed)

    def _set_active(self, v):
        if bool(v) != self._active:
            self._active = bool(v)
            if self._active:
                self._poll()

    active = Property(bool, lambda self: self._active, _set_active, notify=changed)

    # ------------------------------------------------------------------ lifetime and persistence

    def release_handles(self):
        """The project is closing: drop every Autograph object."""
        self._rm = None
        self._project = None
        self._comps = []
        self._root = []
        self._by_uid = {}
        self._sel = []
        self._restore = None
        self._plan = {}
        self._comp_objs = {}
        self._compositions = []
        self._row_sig = None
        self._field_sig = None
        self._menu_sig = None
        self._rows.reset([])
        self._fields.reset([])
        self._detail = {}
        if self._bridge is not None and _is_valid(self._bridge):
            try:
                self._bridge.setProperty("fileNode", None)
                self._bridge.setProperty("instNode", None)
            except Exception:
                pass
        self.detailChanged.emit()
        self.changed.emit()

    def shutdown(self):
        """Autograph is quitting: stop polling, drop the handles and the bridge."""
        self._timer.stop()
        self.release_handles()
        self._bridge = None
        self._native_item = None
        self._projsel.release()

    def save_state(self):
        return {"split": self._split, "tab": self._tab}

    def load_state(self, data):
        """Take back what the workspace kept: where the divider sits and which tab is open."""
        data = data or {}
        try:
            self._split = max(SPLIT_MIN, min(SPLIT_MAX, float(data.get("split", SPLIT_DEFAULT))))
        except (TypeError, ValueError):
            self._split = SPLIT_DEFAULT
        if data.get("tab") in TABS:
            self._tab = data["tab"]
        self.changed.emit()

    def save_project(self):
        """Folders and applied presets, keyed by position in the render list."""
        index = {c.uid: i for i, c in enumerate(self._comps)}
        layout = []
        for item in self._root:
            if isinstance(item, _Folder):
                layout.append({"folder": item.name, "collapsed": item.collapsed,
                               "items": [index[c.uid] for c in item.items if c.uid in index]})
            elif item.uid in index:
                layout.append(index[item.uid])
        presets = {}
        for c in self._comps:
            for o in c.outs:
                if o.preset:
                    presets["/".join(str(x) for x in o.path)] = [o.preset, o.modified]
        rel = {}
        for i, c in enumerate(self._comps):
            if c.rel:
                rel["c:%d" % i] = c.rel
            for o in c.outs:
                if o.rel:
                    rel["o:" + "/".join(str(x) for x in o.path)] = o.rel
        return {"layout": layout, "presets": presets, "relPaths": rel,
                "collapsed": [index[c.uid] for c in self._comps if not c.expanded]}

    def load_project(self, data):
        self._pending_layout = data if isinstance(data, dict) else None
        self._row_sig = None

    # ------------------------------------------------------------------ helpers

    def _guard(self, what, fn, *args):
        """Call fn(*args); an exception is logged and None returned, so that one failing call
        does not stop the panel."""
        try:
            return fn(*args)
        except Exception:
            log("render queue: %s failed:\n%s" % (what, traceback.format_exc()))
            return None

    def _new_uid(self):
        self._uid += 1
        return self._uid

    def _np(self, node, name, default=None):
        """Read a property of a native node."""
        if node is None or not _is_valid(node):
            return default
        try:
            v = node.property(name)
            return default if v is None else v
        except Exception:
            return default

    def _ns(self, node, name, value):
        """Set a property on one of the Render Manager's own nodes (a QObject). That is how
        settings are changed that the Python API does not reach. False when the node is gone or
        refuses the value."""
        if node is None or not _is_valid(node):
            return False
        try:
            return bool(node.setProperty(name, value))
        except Exception:
            log("render queue: setting %s failed:\n%s" % (name, traceback.format_exc()))
            return False

    def _js(self, fn, *args):
        """Call a function of the bridge (components/RqNativeBridge.qml) and return what it
        returns, None on any failure."""
        if self._bridge is None or not _is_valid(self._bridge):
            return None
        try:
            return QMetaObject.invokeMethod(self._bridge, fn, Q_RETURN_ARG("QVariant"), *[Q_ARG("QVariant", a) for a in args])
        except Exception:
            log("render queue: bridge.%s failed:\n%s" % (fn, traceback.format_exc()))
            return None

    @Slot(QObject)
    def setBridge(self, bridge):
        """QML hands over the bridge item (components/RqNativeBridge.qml) once it exists."""
        self._bridge = bridge
        self._menu_sig = None
        self._poll()

    # ------------------------------------------------------------------ polling

    def _poll(self):
        if not self._active:
            return
        self._guard("poll", self._poll_impl)

    def _read_now(self):
        """Read the render list again whether the panel is on screen or not. For commands that
        must see their own result at once and can come from another panel (an output preset
        from the Presets panel, while the Render Queue is a hidden tab and does not poll)."""
        self._guard("poll", self._poll_impl)

    def _poll_impl(self):
        """One tick of the timer: wait while the project loads, drop everything when it is gone,
        otherwise find the Render Manager's item, read the entries again and refresh the rows
        and the settings shown."""
        project = Autograph.app.getActiveProject()
        if project is not None and not project.isClosingProject() and project.loadingSerialization:
            # Also true for a moment after a paste in the Timeline (seen after
            # applyClipboardToSelection). Wait; do not drop everything as for a closing project.
            return
        if project is None or project.isClosingProject():
            if self._rm is not None:
                self.release_handles()
            return
        if self._rm is None or project is not self._project:
            self._project = project
            self._rm = project.getRenderManager()
        self._find_native_item()
        ready = bool(self._bridge is not None and _is_valid(self._bridge) and self._bridge.property("ready"))
        if ready != self._bridge_ready:
            self._bridge_ready = ready
            self.changed.emit()
        self._sync()
        self._guard("relative paths", self._sync_relative)
        self._refresh_compositions()
        self._refresh_rendering()
        self._refresh_rows()
        self._refresh_detail()

    def _find_native_item(self):
        """The Render Manager panel's QML item. It exists whenever that panel is part of the
        workspace, even as a hidden tab."""
        if self._native_item is not None and _is_valid(self._native_item):
            return
        if time.monotonic() < self._next_native_search:
            return
        self._next_native_search = time.monotonic() + NATIVE_SEARCH_S
        found = None
        try:
            for win in QGuiApplication.topLevelWindows():
                root = win.property("contentItem")
                if root is None:
                    continue
                stack = [root]
                while stack and found is None:
                    it = stack.pop()
                    if it.metaObject().className().startswith("ExportPanelContent"):
                        found = it
                    else:
                        stack.extend(it.childItems())
                if found is not None:
                    break
        except Exception as e:
            log("render queue: looking for the Render Manager failed: %s" % e)
        if found is not self._native_item:
            self._native_item = found
            self.changed.emit()

    def _collect_nodes(self):
        """The native tree as [(render node, [(instance node, [file nodes])])], in its order."""
        bridge = self._bridge
        if not self._bridge_ready or bridge is None or not _is_valid(bridge):
            return []

        def level(item):
            """The Render Manager's node items directly below an item, in row order: [(row,
            node, item)]."""
            found = []
            for c in item.childItems():
                if c.objectName() != "rqNode":
                    continue
                node = c.property("node")
                if isinstance(node, QObject):
                    found.append((int(c.property("row")), node, c))
            found.sort(key=lambda t: t[0])
            return found
        out = []
        try:
            root = bridge.property("mirrorRoot")
            if root is None or not _is_valid(root):
                return []
            for _r, node, item in level(root):
                insts = []
                for _i, inode, iitem in level(item):
                    insts.append((inode, [fnode for _k, fnode, _it in level(iitem)]))
                out.append((node, insts))
        except Exception:
            log("render queue: reading the native tree failed:\n" + traceback.format_exc())
            return []
        return out

    def _attach_nodes(self, comps, retry=False):
        """Give every entry its native node. Position alone is not enough: after
        RenderManager.moveRender the native tree keeps its old order. So an entry first keeps
        the node it has, and only new entries are matched by what they contain (composition,
        outputs' format, name and path)."""
        tops = self._collect_nodes()
        if not self._bridge_ready:
            retry = True        # nothing to rebuild yet
        if len(tops) != len(comps) and not retry:
            # the mirror lost rows (after a removal or a move through the API): build it again
            if self._rebuild_mirror():
                return self._attach_nodes(comps, True)

        # Files are compared as a set: after moveFile the mirror may still have the old order.
        def node_sig(top):
            node, insts = top
            return (str(self._np(node, "comp_name", "")),
                    tuple(tuple(sorted((str(self._np(f, "container", "")), str(self._np(f, "name", "")),
                                        str(self._np(f, "output_file_override", ""))) for f in files))
                          for _n, files in insts))

        def comp_sig(c):
            return (self._comp_name(c),
                    tuple(tuple(sorted((str(o.file.fileFormat), str(o.file.nameOverride), str(o.file.filePathOverride))
                                       for o in c.outs if o.inst is inst)) for inst in c.insts))
        try:
            nsigs = [node_sig(t) for t in tops]
            csigs = [comp_sig(c) for c in comps]
        except Exception:
            log("render queue: matching the native tree failed:\n" + traceback.format_exc())
            nsigs, csigs = [None] * len(tops), [None] * len(comps)
        by_ptr = {_ptr(t[0]): k for k, t in enumerate(tops)}
        used = set()
        match = {}
        # 1. An entry keeps the node it already had. A node belongs to the entry's data, not to
        #    a row, so this stays right when rows move; matching by content alone mixed up two
        #    entries of the same composition (the plus button then added to the wrong one).
        for c in comps:
            n = c.node
            if n is None or not _is_valid(n):
                continue
            k = by_ptr.get(_ptr(n))
            if k is not None and k not in used and str(self._np(n, "comp_name", "")) == self._comp_name(c):
                match[c.uid] = k
                used.add(k)
        for i, c in enumerate(comps):       # 2. new entries: same place first
            if c.uid not in match and i < len(tops) and i not in used and nsigs[i] == csigs[i]:
                match[c.uid] = i
                used.add(i)
        for i, c in enumerate(comps):       # 3. then anywhere
            if c.uid in match:
                continue
            for k in range(len(tops)):
                if k not in used and nsigs[k] == csigs[i]:
                    match[c.uid] = k
                    used.add(k)
                    break
        if len(match) < len(comps) and not retry:
            # an entry found no node: the mirror may be stale, build it again (not every poll)
            if self._rebuild_mirror():
                return self._attach_nodes(comps, True)
        for c in comps:
            top = tops[match[c.uid]] if c.uid in match else None
            c.node = top[0] if top else None
            insts = top[1] if top else []
            # Instances as entries: one keeps the node its outputs already hold (the mirror
            # keeps the old order after moveInstance), the rest pair up in order.
            by_inode = {_ptr(n): k for k, (n, _files) in enumerate(insts)}
            assign, taken = {}, set()
            for j, inst in enumerate(c.insts):
                for o in c.outs:
                    if o.inst is inst and o.inst_node is not None and _is_valid(o.inst_node):
                        k = by_inode.get(_ptr(o.inst_node))
                        if k is not None and k not in taken:
                            assign[j] = k
                            taken.add(k)
                        break
            free = [k for k in range(len(insts)) if k not in taken]
            for j in range(len(c.insts)):
                if j not in assign and free:
                    assign[j] = free.pop(0)
            c.inst_nodes = [insts[assign[j]][0] if j in assign else None for j in range(len(c.insts))]
            c.inst_node = c.inst_nodes[0] if c.inst_nodes else None
            for j, inst in enumerate(c.insts):
                mine = [o for o in c.outs if o.inst is inst]
                self._attach_files(mine, insts[assign[j]][1] if j in assign else [])
                for o in mine:
                    o.inst_node = c.inst_nodes[j]

    def _rebuild_mirror(self):
        """Ask the bridge to rebuild its mirror of the native tree, at most once per
        MIRROR_REBUILD_S. True when it did."""
        now = time.monotonic()
        if now - self._mirror_rebuilt <= MIRROR_REBUILD_S:
            return False
        self._mirror_rebuilt = now
        self._js("rebuild")
        return True

    def _attach_files(self, outs, nodes):
        """The same for the outputs of one render instance: keep, then content, then order."""
        by_ptr = {_ptr(n): k for k, n in enumerate(nodes)}
        used = set()
        pending = []
        for o in outs:
            n = o.node
            k = by_ptr.get(_ptr(n)) if n is not None and _is_valid(n) else None
            if k is not None and k not in used and str(self._np(n, "container", "")) == str(o.file.fileFormat):
                used.add(k)
            else:
                pending.append(o)
        free = [k for k in range(len(nodes)) if k not in used]
        for o in pending:
            sig = (str(o.file.fileFormat), str(o.file.nameOverride), str(o.file.filePathOverride))
            k = next((k for k in free if (str(self._np(nodes[k], "container", "")), str(self._np(nodes[k], "name", "")),
                                          str(self._np(nodes[k], "output_file_override", ""))) == sig), None)
            if k is None and free:
                k = free[0]
            if k is None:
                o.node = None
            else:
                free.remove(k)
                o.node = nodes[k]

    def _comp_name(self, c):
        comp = c.render.getComposition()
        return comp.getDisplayName() if comp is not None else ""

    def _sync(self):
        """Bring the entities in line with the manager's list."""
        renders = list(self._rm.getRenders())
        known = {id(c.render): c for c in self._comps}
        comps = []
        for i, r in enumerate(renders):
            c = known.get(id(r))
            if c is None or c.render is not r:
                c = _Comp(self._new_uid(), r)
            c.index = i
            insts = list(r.getInstances())
            old = {id(o.file): o for o in c.outs}
            outs = []
            for j, inst in enumerate(insts):
                for k, f in enumerate(inst.getFiles()):
                    o = old.get(id(f))
                    if o is None or o.file is not f:
                        o = _Out(self._new_uid(), f)
                    o.inst = inst
                    o.path = (i, j, k)
                    outs.append(o)
            c.insts = insts
            c.outs = outs
            comps.append(c)
        self._comps = comps
        alive = {c.uid for c in comps}
        if self._pending_layout is not None and comps:
            self._apply_saved_layout(self._pending_layout)
            self._pending_layout = None
        # layout: drop what is gone, append what is new
        placed = set()
        root = []
        for item in self._root:
            if isinstance(item, _Folder):
                item.items = [c for c in item.items if c.uid in alive]
                placed.update(c.uid for c in item.items)
                root.append(item)
            elif item.uid in alive:
                placed.add(item.uid)
                root.append(item)
        root.extend(c for c in comps if c.uid not in placed)
        self._root = root
        self._by_uid = {}
        for item in root:
            self._by_uid[item.uid] = item
            for c in (item.items if isinstance(item, _Folder) else [item]):
                self._by_uid[c.uid] = c
                for o in c.outs:
                    self._by_uid[o.uid] = o
        sel = [u for u in self._sel if u in self._by_uid]
        if sel != self._sel:
            self._sel = sel
        self._attach_nodes(comps)
        self._name_fresh_outputs()

    def _apply_saved_layout(self, data):
        """Put the entries into the folders the project file remembers. The file names entries
        by their place in the render manager's list; one that no longer exists is skipped and
        new ones go to the end."""
        comps = self._comps
        used = set()
        root = []
        for entry in data.get("layout", []):
            if isinstance(entry, dict):
                folder = _Folder(self._new_uid(), str(entry.get("folder", "Render Folder")))
                folder.collapsed = bool(entry.get("collapsed"))
                for i in entry.get("items", []):
                    if isinstance(i, int) and 0 <= i < len(comps) and i not in used:
                        used.add(i)
                        folder.items.append(comps[i])
                root.append(folder)
            elif isinstance(entry, int) and 0 <= entry < len(comps) and entry not in used:
                used.add(entry)
                root.append(comps[entry])
        self._root = root
        for i in data.get("collapsed", []):
            if isinstance(i, int) and 0 <= i < len(comps):
                comps[i].expanded = False
        by_path = {"/".join(str(x) for x in o.path): o for c in comps for o in c.outs}
        for key, val in (data.get("presets") or {}).items():
            o = by_path.get(key)
            if o is not None and isinstance(val, list) and len(val) == 2:
                o.preset, o.modified = str(val[0]), bool(val[1])
        # folders typed relative to the project file: they are worked out again for where
        # the project lies now
        for key, val in (data.get("relPaths") or {}).items():
            try:
                x = comps[int(key[2:])] if key.startswith("c:") else by_path.get(key[2:])
            except (ValueError, IndexError):
                x = None
            if x is not None and isinstance(val, str) and val:
                x.rel, x.rel_abs = val, ""

    def _refresh_compositions(self):
        """List the project's compositions for the dropdowns (every fifth tick is often enough)."""
        self._comps_tick += 1
        if self._compositions and self._comps_tick % 5:
            return
        out, objs = [], {}
        try:
            for item in self._project.getAllProjectItems():
                eff = item.getMainEffectInstance()
                if isinstance(eff, Autograph.Composition):
                    uid = eff.getUniqueName()
                    if uid and uid not in objs:
                        objs[uid] = eff
                        out.append({"id": uid, "label": eff.getDisplayName()})
        except Exception:
            log("render queue: listing compositions failed:\n" + traceback.format_exc())
            return
        self._comp_objs = objs
        if out != self._compositions:
            self._compositions = out
            self.changed.emit()

    # ------------------------------------------------------------------ rendering state

    def _refresh_rendering(self):
        """Follow a render: whether one runs, how far it is (the mean over the entries that were
        started), and when it is over, so that the marks changed for a quick render can be put
        back."""
        rendering = bool(self._rm.isRendering())
        if self._start_ticks > 0:
            self._start_ticks -= 1      # grace period: a render we asked for may not have begun
        if self._hold > 0:
            self._hold -= 1             # keep showing 100 % for a moment after a render
        progress = self._progress if self._hold > 0 else 0.0
        if self._plan:
            total = 0.0
            for c in self._comps:
                if c.uid not in self._plan:
                    continue
                p = _fraction(c.render.getProgress())
                if p >= 0.0:
                    self._plan[c.uid] = 1
                    total += p
                elif self._plan[c.uid]:
                    self._plan[c.uid] = 2
                    total += 1.0
            progress = total / len(self._plan)
        elif rendering:
            # started from the native panel: show what the manager reports
            vals = [_fraction(c.render.getProgress()) for c in self._comps]
            vals = [v for v in vals if v >= 0.0]
            progress = sum(vals) / len(vals) if vals else 0.0
        finished = self._rendering and not rendering
        gave_up = (not rendering and not self._rendering and self._start_ticks == 0
                   and (bool(self._plan) or self._restore is not None))
        if finished or gave_up:
            self._plan = {}
            self._restore_flags()
            if finished:
                progress = 1.0
                self._hold = HOLD_TICKS
                self.message.emit("Render finished.")
        if rendering != self._rendering or abs(progress - self._progress) > 1e-4:
            self._rendering = rendering
            self._progress = progress
            self.changed.emit()

    def _restore_flags(self):
        """Put back the marks that a render of a few chosen outputs had switched off."""
        if self._restore is None:
            return
        saved, self._restore = self._restore, None
        for c in self._comps:
            if c.uid in saved:
                self._guard("restore", setattr, c.render, "enabled", saved[c.uid])
            for o in c.outs:
                if o.uid in saved:
                    self._guard("restore", setattr, o.file, "enabled", saved[o.uid])

    # ------------------------------------------------------------------ naming

    def _abs_path(self, o):
        return str(self._np(o.node, "absoluteFilePath", "") or "")

    def _display_name(self, o):
        """The file name a row shows for an output, with the frame counter of a sequence written
        as zeros."""
        path = self._abs_path(o)
        if not path:
            return "%s output" % (o.file.fileFormat or "")
        name = os.path.basename(path)
        return re.sub(r"#+", lambda m: "0" * len(m.group(0)), name)

    def _is_image(self, o):
        return bool(self._np(o.node, "containerIsImage", False))

    def _ext(self, container):
        return EXTENSIONS.get(container, container)

    def _template(self, o):
        """The File Name field: '$comp' stands for the composition's name."""
        n = o.node
        override = str(self._np(n, "output_file_override", "") or "")
        if override:
            return os.path.splitext(os.path.basename(override))[0]
        if self._np(n, "inherit_basename", True):
            fix = str(self._np(n, "presufix", "") or "")
            return (fix + "$comp") if self._np(n, "is_prefix", False) else ("$comp" + fix)
        return str(self._np(n, "name", "") or "")

    def _comp_name_of(self, o):
        """The name of the composition an output belongs to."""
        c = self._comp_of(o)
        try:
            return c.render.getComposition().getDisplayName() if c is not None else ""
        except Exception:
            return ""

    def _set_template(self, o, text):
        """Set an output's file name from the panel's pattern, where $comp stands for the
        composition's name. Autograph itself only knows "the composition's name with a prefix or
        a suffix", or a full path that overrides everything; the pattern is translated to
        whichever fits."""
        text = self._fill_tokens(o, text.strip())
        if not text or o.node is None:
            return
        n = o.node
        override = str(self._np(n, "output_file_override", "") or "")
        if override:
            ext = os.path.splitext(override)[1]
            name = text.replace("$comp", self._comp_name_of(o))
            self._ns(n, "output_file_override", os.path.dirname(override).replace("\\", "/") + "/" + name + ext)
        elif text.startswith("$comp") and "$comp" not in text[5:]:
            self._ns(n, "inherit_basename", True)
            self._ns(n, "is_prefix", False)
            self._ns(n, "presufix", text[5:])
        elif text.endswith("$comp") and "$comp" not in text[:-5]:
            self._ns(n, "inherit_basename", True)
            self._ns(n, "is_prefix", True)
            self._ns(n, "presufix", text[:-5])
        else:
            self._ns(n, "inherit_basename", False)
            self._ns(n, "name", text.replace("$comp", self._comp_name_of(o)))
        self._fix_sequence_name(o)

    def _fill_tokens(self, o, text):
        """Replace the tokens that are filled in once ($project, $width, $height, $fps, $date,
        $time) by what they stand for now. $comp and # are left to _set_template."""
        if "$" not in text:
            return text
        values = {"$date": time.strftime("%Y-%m-%d"), "$time": time.strftime("%H%M")}
        try:
            path = self._project.getProjectFilePath() if self._project is not None else ""
            values["$project"] = os.path.splitext(os.path.basename(path))[0] if path else "Untitled"
        except Exception:
            values["$project"] = "Untitled"
        try:
            c = self._comp_of(o)
            comp = c.render.getComposition() if c is not None else None
            fmt = comp.getFormat()
            fps = float(comp.framerate)
            values["$width"], values["$height"] = str(int(fmt[0])), str(int(fmt[1]))
            values["$fps"] = ("%g" % round(fps, 3)).replace(".", "-")
        except Exception as e:
            log("render queue: the composition's size and frame rate could not be read for the file name: %s" % e)
        # longest first, so that no token is cut by a shorter one
        for token in sorted(values, key=len, reverse=True):
            text = text.replace(token, values[token])
        return text

    def _fix_sequence_name(self, o):
        """Image sequences need '#' in the file name (frame number); other outputs must not
        have it. Without this Autograph asks a blocking question when the render starts."""
        n = o.node
        if n is None or not _is_valid(n):
            return False
        image = self._is_image(o)
        has = "#" in os.path.basename(self._abs_path(o))
        if image == has:
            return False
        override = str(self._np(n, "output_file_override", "") or "")
        if override:
            base, ext = os.path.splitext(override)
            base = base + SEQ_SUFFIX if image else _FRAME_COUNTER.sub("", base)
            self._ns(n, "output_file_override", base + ext)
        elif self._np(n, "inherit_basename", True):
            fix = str(self._np(n, "presufix", "") or "")
            if image:
                if self._np(n, "is_prefix", False):
                    # a prefix cannot carry the frame number: switch to an own name
                    self._ns(n, "inherit_basename", False)
                    self._ns(n, "name", fix + self._comp_name_of(o) + SEQ_SUFFIX)
                else:
                    self._ns(n, "presufix", fix + SEQ_SUFFIX)
            else:
                self._ns(n, "presufix", _FRAME_COUNTER.sub("", fix))
        else:
            name = str(self._np(n, "name", "") or "")
            self._ns(n, "name", name + SEQ_SUFFIX if image else _FRAME_COUNTER.sub("", name))
        return True

    def _name_fresh_outputs(self):
        """Outputs added with the panel's '+' get a suffix when their file would collide."""
        if not self._fresh:
            return
        for c in self._comps:
            for o in c.outs:
                if id(o.file) not in self._fresh or o.node is None:
                    continue
                self._fresh.discard(id(o.file))
                mine = _norm(self._abs_path(o))
                others = {_norm(self._abs_path(x)) for x in c.outs if x is not o}
                k = 2
                while mine and mine in others and k < MAX_NAME_SUFFIX:
                    self._ns(o.node, "presufix", "_v%d" % k)
                    mine = _norm(self._abs_path(o))
                    k += 1
        self._fresh = {i for i in self._fresh if any(id(o.file) == i for c in self._comps for o in c.outs)}

    def _set_container(self, o, container):
        """Change an output's file format the way the Render Manager does (updateFormat also
        picks the format's default codecs), then put the output's naming back, which that call
        resets."""
        n = o.node
        if n is None or not _is_valid(n):
            self._guard("fileFormat", setattr, o.file, "fileFormat", container)
            return
        naming = [(k, self._np(n, k)) for k in NAME_PROPS]
        try:
            QMetaObject.invokeMethod(n, "updateFormat", Q_ARG("QString", container))
        except Exception:
            self._ns(n, "container", container)
        for k, v in naming:     # changing the format resets the output's naming
            if v is not None and self._np(n, k) != v:
                self._ns(n, k, v)
        override = str(self._np(n, "output_file_override", "") or "")
        if override:
            self._ns(n, "output_file_override", os.path.splitext(override)[0] + "." + self._ext(container))
        self._fix_sequence_name(o)

    def _dir_of(self, o):
        path = self._abs_path(o)
        return os.path.dirname(path).replace("\\", "/") if path else ""

    # ---- folders relative to the project file (as in Cinema 4D's render settings) ----
    # "./renders" lies beside the project file, "../renders" one folder up, and a path that is
    # not a full one ("renders") counts from the project's folder too. Autograph itself takes
    # such a text as it is (relative to nothing in particular), so the panel keeps the text
    # (_Comp.rel / _Out.rel, saved in the project) and hands Autograph the full folder.

    @staticmethod
    def _is_relative(text):
        t = (text or "").replace("\\", "/")
        return bool(t) and not (t.startswith("/") or (len(t) > 1 and t[1] == ":"))

    def _project_dir(self):
        """The folder of the project file, "" while the project was never saved."""
        try:
            path = self._project.getProjectFilePath() if self._project is not None else ""
        except Exception:
            path = ""
        return os.path.dirname(path).replace("\\", "/") if path else ""

    def _resolve(self, rel):
        """The full folder a relative one stands for, "" while the project has no file."""
        base = self._project_dir()
        if not base:
            return ""
        return os.path.normpath(os.path.join(base, rel)).replace("\\", "/")

    def _comp_dir(self, c):
        """An entry's export folder: its node's, else the API's."""
        return str(self._np(c.node, "directory", "") or c.render.exportDirectory or "")

    def _current_dir(self, x):
        """The folder an entry or an output exports to now, with forward slashes."""
        if isinstance(x, _Out):
            return self._dir_of(x)
        return self._comp_dir(x).replace("\\", "/")

    def _apply_dir(self, x, directory):
        """Give an entry or an output a (full) folder."""
        if isinstance(x, _Out):
            self._set_dir(x, directory)
        elif not self._ns(x.node, "directory", directory):
            self._guard("exportDirectory", setattr, x.render, "exportDirectory", directory)

    def _set_folder(self, x, text):
        """The Path field's text for one entry or output: a full folder, or one relative to the
        project file, which is remembered and applied as the folder it stands for."""
        text = text.strip().replace("\\", "/")
        if not self._is_relative(text):
            x.rel = x.rel_abs = ""
            self._apply_dir(x, text)
            return
        x.rel = text.rstrip("/") or "."
        full = self._resolve(x.rel)
        x.rel_abs = full
        if full:
            self._apply_dir(x, full)
        else:
            self.message.emit("Save the project first: \"%s\" is counted from the project file's folder and takes effect then." % x.rel)

    def _sync_relative(self):
        """Keep the relative folders true: work them out again when the project file has
        moved (saved, saved under another name), and forget one whose folder was changed
        somewhere else since."""
        for c in self._comps:
            for x in [c] + list(c.outs):
                if not x.rel:
                    continue
                if isinstance(x, _Out) and (x.node is None or not _is_valid(x.node)):
                    # No node right now (the Render Manager's list is being read again, or the
                    # panel is not in the workspace): the output's folder can neither be read
                    # nor set. Wait; taking the empty answer for "changed somewhere else" made
                    # the output forget its relative folder.
                    continue
                full = self._resolve(x.rel)
                if full and full != x.rel_abs:      # the project file moved, or this was never applied
                    self._apply_dir(x, full)
                    x.rel_abs = full
                    continue
                cur = self._current_dir(x)
                if cur and x.rel_abs and _norm(cur) != _norm(x.rel_abs):
                    x.rel = x.rel_abs = ""

    def _shown_dir(self, x):
        """(text for the Path field, the full folder): the relative text where one is kept."""
        cur = self._current_dir(x)
        if x.rel:
            return x.rel, (x.rel_abs or "")
        if isinstance(x, _Out):
            c = self._comp_of(x)
            if c is not None and c.rel and _norm(cur) == _norm(c.rel_abs):
                return c.rel, c.rel_abs
        return cur, cur

    def _set_dir(self, o, directory):
        """Send one output to a folder. Outputs follow their entry's folder; only a full path
        can send one somewhere else, so that is what is set (and cleared again when the folder
        is the entry's own)."""
        directory = directory.strip().replace("\\", "/").rstrip("/")
        n = o.node
        c = self._comp_of(o)
        if not directory or n is None or c is None:
            return
        comp_dir = self._comp_dir(c)
        current = self._abs_path(o)
        if _norm(directory) == _norm(comp_dir):
            self._ns(n, "output_file_override", "")
        else:
            # only a full path can send one output somewhere else than its siblings
            name = os.path.basename(current) or ("output." + self._ext(str(self._np(n, "container", "mov"))))
            self._ns(n, "output_file_override", directory + "/" + name)

    # ------------------------------------------------------------------ rows

    def _comp_of(self, o):
        for c in self._comps:
            if o in c.outs:
                return c
        return None

    def _mark(self, item):
        """0 nothing, 1 part, 2 everything of the item is set to render."""
        if isinstance(item, _Out):
            c = self._comp_of(item)
            return 2 if (item.file.enabled and c is not None and c.render.enabled) else 0
        if isinstance(item, _Comp):
            if not item.render.enabled:
                return 0
            if not item.outs:
                return 2
            n = sum(1 for o in item.outs if o.file.enabled)
            return 2 if n == len(item.outs) else (1 if n else 0)
        marks = [self._mark(c) for c in item.items]
        if not marks or all(m == 0 for m in marks):
            return 0
        return 2 if all(m == 2 for m in marks) else 1

    def _preset_label(self, o):
        """What the preset box of an output shows: the preset's name, with (*) once it was
        changed, or the format with "(custom)"."""
        container = str(self._np(o.node, "container", "") or o.file.fileFormat or "")
        if o.preset:
            p = self._presets.get(o.preset)
            if p is None or p.get("container") != container:
                o.preset, o.modified = "", False
            else:
                return o.preset + (" (*)" if o.modified else "")
        return "%s (custom)" % container if container else CUSTOM_PRESET

    def _row_state(self, item):
        """What a row shows right now, by kind: a folder, an entry (a composition to render) or
        an output file."""
        sel = item.uid in self._sel
        base = {"selected": sel, "primary": sel and self._sel[-1] == item.uid, "mark": self._mark(item)}
        if isinstance(item, _Folder):
            base.update(name=item.name, collapsed=item.collapsed, count=len(item.items))
        elif isinstance(item, _Comp):
            comp = item.render.getComposition()
            base.update(name=comp.getDisplayName() if comp is not None else "(no composition)",
                        compId=comp.getUniqueName() if comp is not None else "",
                        expanded=item.expanded, count=len(item.outs),
                        childSelected=not sel and any(o.uid in self._sel for o in item.outs),
                        progress=_fraction(item.render.getProgress()))
        else:
            base.update(name=self._display_name(item), path=self._abs_path(item), preset=self._preset_label(item),
                        progress=_fraction(self._np(item.node, "progress", -1.0)))
        return base

    def _refresh_rows(self):
        """Rebuild the list's rows when its shape changed (folders, entries, outputs, folding);
        otherwise refresh only the state of the rows that changed."""
        # (item, depth, owner uid, folder uid, last entry of its folder, stripe)
        flat = []
        stripe = 0
        for item in self._root:
            if isinstance(item, _Folder):
                flat.append((item, 0, 0, 0, False, stripe % 2))
                stripe += 1
                if not item.collapsed:
                    for c in item.items:
                        last = c is item.items[-1]
                        flat.append((c, 1, item.uid, item.uid, last, stripe % 2))
                        stripe += 1
                        if c.expanded:
                            flat.extend((o, 2, c.uid, item.uid, last, 0) for o in c.outs)
            else:
                flat.append((item, 0, 0, 0, False, stripe % 2))
                stripe += 1
                if item.expanded:
                    flat.extend((o, 1, item.uid, 0, False, 0) for o in item.outs)
        sig = tuple((entry[0].uid,) + entry[1:] for entry in flat)
        if sig != self._row_sig:
            self._row_sig = sig
            rows = []
            for it, depth, owner, folder, last, alt in flat:
                kind = "folder" if isinstance(it, _Folder) else ("comp" if isinstance(it, _Comp) else "out")
                row = Row(it.uid, kind, depth, None, str(it.uid),
                          {"id": it.uid, "kind": kind, "depth": depth, "owner": owner, "folder": folder,
                           "lastInFolder": last, "alt": alt})
                row.params = [it]
                row.state = self._guard("row state", self._row_state, it) or {}
                rows.append(row)
            self._rows.reset(rows)
            self.changed.emit()
            return
        for i, row in enumerate(self._rows.rows):
            state = self._guard("row state", self._row_state, row.params[0])
            if state is not None and state != row.state:
                row.state = state
                self._rows.touch(i, RowModel.StateRole)

    # ------------------------------------------------------------------ details

    def _selected(self):
        return [self._by_uid[u] for u in self._sel if u in self._by_uid]

    def _scope_outs(self):
        return [x for x in self._selected() if isinstance(x, _Out)]

    def _scope_comps(self):
        """The entries an edit applies to: the selected ones, those of selected outputs, and
        those in selected folders."""
        out = []
        for x in self._selected():
            c = x if isinstance(x, _Comp) else (self._comp_of(x) if isinstance(x, _Out) else None)
            if c is not None and c not in out:
                out.append(c)
            if isinstance(x, _Folder):
                out.extend(c for c in x.items if c not in out)
        return out

    def _scope_insts(self):
        """(render instance, its native node) of what is selected. Every output added here
        has an instance of its own, so that format, range and framerate are per output: an
        output stands for its instance, an entry or folder for all of theirs."""
        out, seen = [], set()
        for x in self._selected():
            outs = [x] if isinstance(x, _Out) else [o for c in ([x] if isinstance(x, _Comp) else x.items) for o in c.outs]
            for o in outs:
                if id(o.inst) not in seen:
                    seen.add(id(o.inst))
                    out.append((o.inst, o.inst_node))
        return out

    def _detail_inst(self, comp):
        """(instance, node) whose settings the Format tab shows: the primary output's."""
        primary = self._primary()
        if isinstance(primary, _Out):
            return primary.inst, primary.inst_node
        if comp is not None and comp.insts:
            return comp.insts[0], comp.inst_node
        return None, None

    def _primary(self):
        sel = self._selected()
        return sel[-1] if sel else None

    def _update_menus(self, out, comp):
        """Ask the bridge for the choice lists of the shown output and instance (formats,
        codecs, frame ranges...). They depend on the format and the codec, so they are read
        again only when one of those changed."""
        sig = (out.uid if out else 0, comp.uid if comp else 0, _ptr(self._detail_inst(comp)[1]) if comp else 0,
               self._np(out.node, "container") if out else None,
               self._np(out.node, "video_encoder") if out else None, self._bridge_ready)
        if sig == self._menu_sig:
            return
        self._menu_sig = sig
        bridge = self._bridge
        if not self._bridge_ready or bridge is None or not _is_valid(bridge):
            self._menus = {}
            return
        try:
            bridge.setProperty("fileNode", out.node if out is not None and out.node is not None and _is_valid(out.node) else None)
            inst = self._detail_inst(comp)[1]
            bridge.setProperty("instNode", inst if inst is not None and _is_valid(inst) else None)
            raw = self._js("menus")
            self._menus = json.loads(raw) if isinstance(raw, str) else {}
        except Exception:
            log("render queue: reading the choice lists failed:\n" + traceback.format_exc())
            self._menus = {}

    def _encoder_params(self, which):
        """[(name, label, type, value, min, max, options, tip, enabled)] of one of the bridge's
        encoder parameter models (video / audio / muxer) for the current output."""
        out = []
        bridge = self._bridge
        if not self._bridge_ready or bridge is None or not _is_valid(bridge):
            return out
        model = bridge.property(which)
        if not isinstance(model, QAbstractItemModel):
            return out
        roles = {bytes(v).decode(): int(k) for k, v in model.roleNames().items()}
        root = QModelIndex()
        for r in range(min(model.rowCount(root), MAX_ENCODER_ROWS)):
            idx = model.index(r, 0, root)

            def get(name, default=None):
                """One value of the encoder parameter in row idx, by the name of its model role."""
                try:
                    v = model.data(idx, roles[name])
                    return default if v is None else v
                except Exception:
                    return default
            name = get("paramName", "")
            if not name:
                continue
            value = get("paramValue")
            desc = _strip_tags(str(get("paramDescription", "")))
            options = []
            m = re.search(r"Possible values: \[([^\]]*)\]", desc)
            if m:
                options = [{"id": x.strip(), "label": x.strip()} for x in m.group(1).split(",") if x.strip()]
            lo, hi = get("paramMin", -1e12), get("paramMax", 1e12)
            try:
                lo = max(-1e12, float(lo))
                hi = min(1e12, float(hi))
            except (TypeError, ValueError):
                lo, hi = -1e12, 1e12
            if isinstance(value, bool):
                ptype = "bool"
            elif options or isinstance(value, str):
                ptype = "enum" if options else "text"
                value = str(value)
            elif isinstance(value, int):
                ptype = "int"
            else:
                ptype = "double"
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    value = 0.0
            out.append((str(name), str(get("paramLabel", name)), ptype, value, lo, hi, options, desc, bool(get("paramEnabled", True))))
        return out

    def _field(self, rows, key, label, ftype, value, depth=1, enabled=True, **extra):
        """Append one settings row (static part, state part) to rows."""
        static = {"key": key, "label": label, "type": ftype, "depth": depth}
        static.update(extra)
        rows.append((static, {"value": value, "enabled": bool(enabled)}))

    def _group(self, rows, key, label):
        """Append a group header row; True when the group is unfolded (its rows should follow)."""
        collapsed = key in self._collapsed_groups
        rows.append(({"key": key, "label": label, "type": "group", "depth": 0}, {"value": collapsed, "enabled": True}))
        return not collapsed

    def _format_fields(self, comp):
        """The rows of the Format tab: resolution, frame range, frame rate and the other
        settings of a render instance."""
        rows = []
        inst, n = self._detail_inst(comp)
        if n is None or not _is_valid(n):
            return rows
        g = lambda name, default=None: self._np(n, name, default)   # noqa: E731
        if self._group(rows, "g.res", "Resolution"):
            fid = str(g("custom_format_id", "source"))
            self._field(rows, "inst.custom_format_id", "Format", "enum", fid, options=self._menus.get("instFormats", []))
            custom = fid == "custom"
            self._field(rows, "inst.custom_format_width", "Width", "int", int(g("custom_format_width", 0)), enabled=custom,
                        min=1, max=32768, suffix="px")
            self._field(rows, "inst.custom_format_height", "Height", "int", int(g("custom_format_height", 0)), enabled=custom,
                        min=1, max=32768, suffix="px")
            self._field(rows, "inst.custom_format_par", "Pixel Aspect Ratio", "double", float(g("custom_format_par", 1.0)),
                        enabled=custom, min=0.0001, max=10.0, decimals=3)
        if self._group(rows, "g.range", "Frame Range"):
            mode = str(g("frame_range_mode_id", "source"))
            self._field(rows, "inst.frame_range_mode_id", "Range", "enum", mode, options=RANGE_MODES)
            if mode == "custom":
                self._field(rows, "inst.custom_start_time", "Start Time", "double", float(g("custom_start_time", 0.0)),
                            min=-1e6, max=1e6, decimals=3, suffix="s")
                self._field(rows, "inst.custom_end_time", "End Time", "double", float(g("custom_end_time", 0.0)),
                            min=-1e6, max=1e6, decimals=3, suffix="s")
            self._field(rows, "inst.frame_step", "Frame Step", "int", int(g("frame_step", 1)), min=1, max=1000)
        if self._group(rows, "g.fps", "Framerate"):
            override = bool(g("override_framerate", False))
            self._field(rows, "inst.override_framerate", "Override Framerate", "bool", override)
            self._field(rows, "inst.framerate_override", "Framerate", "double", float(g("framerate_override", 30.0)),
                        enabled=override, min=0.01, max=1000.0, decimals=3, suffix="fps")
        if self._group(rows, "g.video", "Video"):
            mode = "None"
            try:
                mode = inst.interlaceMode.name if inst is not None else "None"
            except Exception:
                pass
            self._field(rows, "py.interlace", "Interlace Video", "enum", mode, options=INTERLACE)
        if self._group(rows, "g.naming", "Naming"):
            c = comp.node
            over = bool(self._np(c, "override_comp_name", False))
            self._field(rows, "comp.override_comp_name", "Override Composition Name", "bool", over)
            self._field(rows, "comp.name", "Name", "text", str(self._np(c, "name", "")), enabled=over)
        return rows

    def _output_fields(self, out):
        """The rows of the Output tab: preset, format, codecs and whatever parameters the chosen
        encoder has."""
        rows = []
        n = out.node if out is not None else None
        if n is None or not _is_valid(n):
            return rows
        g = lambda name, default=None: self._np(n, name, default)   # noqa: E731
        image = bool(g("containerIsImage", False))
        has_video = bool(g("containerCanHaveVideoOrImage", True))
        has_audio = bool(g("containerCanHaveAudio", False))
        if self._group(rows, "g.out", "Format Options" if image else "Video"):
            names = [{"id": x, "label": x} for x in self._presets.names()]
            current = out.preset if out.preset and not out.modified else CUSTOM_PRESET
            self._field(rows, "preset", "Preset", "preset", current,
                        options=[{"id": CUSTOM_PRESET, "label": CUSTOM_PRESET}] + names)
            self._field(rows, "file.container", "Format", "enum", str(g("container", "")), options=self._menus.get("formats", []))
            for p in self._encoder_params("mparams"):
                self._param_field(rows, p)
            if has_video and not image:
                self._field(rows, "file.video_encoder", "Codec", "enum", str(g("video_encoder", "")),
                            options=self._menus.get("vcodecs", []))
            if has_video:
                for p in self._encoder_params("vparams"):
                    self._param_field(rows, p)
                conv = bool(g("enable_colorspace_convert", False))
                self._field(rows, "file.enable_colorspace_convert", "Colorspace Conversion", "bool", conv)
                self._field(rows, "file.colorspace", "Output Colorspace", "enum", str(g("colorspace", "")).replace("/", "<LVL_SEP>"),
                            enabled=conv, options=self._menus.get("colorspaces", []))
                self._field(rows, "file.enable_dither", "Dithering", "bool", bool(g("enable_dither", False)))
        if has_audio and self._group(rows, "g.audio", "Audio"):
            on = bool(g("enable_audio", False))
            self._field(rows, "file.enable_audio", "Enabled", "bool", on)
            self._field(rows, "file.audio_encoder", "Codec", "enum", str(g("audio_encoder", "")), enabled=on,
                        options=self._menus.get("acodecs", []))
            for p in self._encoder_params("aparams"):
                self._param_field(rows, p, on)
        if self._group(rows, "g.file", "File"):
            self._field(rows, "file.overwrite_file", "Overwrite Files", "bool", bool(g("overwrite_file", True)))
        return rows

    def _param_field(self, rows, p, enabled=True):
        """One row for an encoder parameter, as the Render Manager describes it (type, range,
        choices, tooltip)."""
        name, label, ptype, value, lo, hi, options, tip, on = p
        extra = {"tip": tip}
        if ptype in ("int", "double"):
            extra.update(min=lo, max=hi, decimals=0 if ptype == "int" else 2)
        if options:
            extra["options"] = options
        self._field(rows, "enc." + name, label, ptype, value, enabled=enabled and on, **extra)

    def _has_custom_params(self, c):
        """Whether the entry's composition has parameters of its own (a form that is not one of
        Autograph's, with something in it). The node's compHasCustomParams was true for a
        composition without any, so the forms are read instead."""
        comp = c.render.getComposition()
        if comp is None or c.inst_node is None:
            return False
        for form in comp.getForms():
            if form.getUniqueName() in BUILTIN_FORMS:
                continue
            if _children(form):
                return True
        return False

    def _refresh_detail(self):
        """Work out what the settings side shows for the selection (which entry, which output,
        which tabs) and rebuild its rows when they changed."""
        primary = self._primary()
        out = primary if isinstance(primary, _Out) else None
        comps = self._scope_comps()
        comp = (self._comp_of(out) if out is not None else (comps[-1] if comps else None))
        if isinstance(primary, _Comp):
            comp = primary
        self._update_menus(out, comp)
        has_params = bool(comp is not None and self._guard("custom params", self._has_custom_params, comp))
        tab = self._tab if (self._tab != "params" or has_params) else "format"
        detail = {"kind": "", "count": len(self._sel), "tab": tab, "hasParams": has_params,
                  "uid": primary.uid if primary is not None else -1}
        if primary is not None:
            detail["kind"] = "folder" if isinstance(primary, _Folder) else ("comp" if isinstance(primary, _Comp) else "out")
        if comp is not None:
            c = comp.render.getComposition()
            detail["compId"] = c.getUniqueName() if c is not None else ""
            detail["compName"] = c.getDisplayName() if c is not None else ""
            detail["path"], detail["pathFull"] = self._shown_dir(comp)
        if out is not None:
            detail["fileName"] = self._template(out)
            if self._dir_of(out) or out.rel:
                detail["path"], detail["pathFull"] = self._shown_dir(out)
            detail["container"] = str(self._np(out.node, "container", "") or out.file.fileFormat or "")
            detail["containers"] = self._menus.get("formats", [])
            detail["absPath"] = self._abs_path(out)
        if detail.get("path"):
            detail["pathRelative"] = self._is_relative(detail["path"])
        if isinstance(primary, _Folder):
            detail["folderName"] = primary.name
            detail["folderCount"] = len(primary.items)
        if detail != self._detail:
            self._detail = detail
            self.detailChanged.emit()
        # the tab's fields
        if tab == "format":
            fields = self._guard("format fields", self._format_fields, comp) or []
        elif tab == "params":
            fields = []
        else:
            fields = self._guard("output fields", self._output_fields, out) or []
        sig = tuple((s["key"], s["type"], s["label"], s["depth"], json.dumps(s.get("options", []), sort_keys=True),
                     s.get("min"), s.get("max")) for s, _ in fields)
        if sig != self._field_sig:
            self._field_sig = sig
            rows = []
            for i, (static, state) in enumerate(fields):
                row = Row(i + 1, "field", static["depth"], None, static["key"], dict(static, id=i + 1, kind="field"))
                row.state = state
                rows.append(row)
            self._fields.reset(rows)
            return
        for i, (row, (_s, state)) in enumerate(zip(self._fields.rows, fields)):
            if state != row.state:
                row.state = state
                self._fields.touch(i, RowModel.StateRole)

    # ------------------------------------------------------------------ slots: selection and tree

    def _flat_uids(self):
        return [r.id for r in self._rows.rows]

    @Slot(int, bool, bool)
    def select(self, uid, ctrl, shift):
        """A click on a row: alone, with Ctrl (toggle) or with Shift (the range from the last
        clicked row)."""
        if uid not in self._by_uid:
            return
        order = self._flat_uids()
        if shift and self._anchor in order and uid in order:
            a, b = sorted((order.index(self._anchor), order.index(uid)))
            self._sel = [u for u in order[a:b + 1] if u != uid] + [uid]
        elif ctrl:
            if uid in self._sel:
                self._sel.remove(uid)
            else:
                self._sel.append(uid)
            self._anchor = uid
        else:
            self._sel = [uid]
            self._anchor = uid
        self._after_edit()

    @Slot()
    def clearSelection(self):
        """Deselect every row."""
        self._sel = []
        self._after_edit()

    @Slot()
    def selectAll(self):
        """Select every entry."""
        self._sel = [u for u in self._flat_uids() if isinstance(self._by_uid.get(u), _Comp)]
        self._after_edit()

    def _after_edit(self):
        self.detailChanged.emit()
        self._poll()

    @Slot(int)
    def toggleExpanded(self, uid):
        """Open or close a folder or an entry in the list. When the row is one of several
        selected rows, every selected folder and entry gets the state this one gets."""
        item = self._by_uid.get(uid)
        if isinstance(item, _Folder):
            opened = item.collapsed
        elif isinstance(item, _Comp):
            opened = not item.expanded
        else:
            return
        for x in (self._selected() if uid in self._sel else [item]):
            if isinstance(x, _Folder):
                x.collapsed = not opened
            elif isinstance(x, _Comp):
                x.expanded = opened
        self._poll()

    @Slot(str)
    def toggleGroup(self, key):
        """Fold or unfold a group of settings."""
        if key in self._collapsed_groups:
            self._collapsed_groups.discard(key)
        else:
            self._collapsed_groups.add(key)
        self._poll()

    # ------------------------------------------------------------------ slots: render markers

    def _set_comp_mark(self, c, on):
        """Mark an entry and all its outputs for rendering, or unmark them."""
        for o in c.outs:
            o.file.enabled = on
        for inst in c.insts:
            inst.enabled = True
        c.render.enabled = on

    def _set_marks(self, items, on):
        """Set the render marks of rows. A folder or an entry takes everything below it along; a
        single output only itself, and its entry is marked while any of its outputs is."""
        whole = []
        for x in items:
            if isinstance(x, _Folder):
                whole.extend(c for c in x.items if c not in whole)
            elif isinstance(x, _Comp) and x not in whole:
                whole.append(x)
        for c in whole:
            self._set_comp_mark(c, on)
        touched = []
        for o in items:
            c = self._comp_of(o) if isinstance(o, _Out) else None
            if c is None or c in whole:
                continue
            if c not in touched:
                touched.append(c)
                if on and not c.render.enabled:
                    # the entry was off as a whole: only the outputs asked for come back on
                    for x in c.outs:
                        x.file.enabled = False
            o.file.enabled = on
            if on:
                o.inst.enabled = True
        for c in touched:
            if on:
                c.render.enabled = True
            elif not any(o.file.enabled for o in c.outs):
                c.render.enabled = False

    @Slot(int)
    def toggleMark(self, uid):
        """A row's render marker. Clicked on one of several selected rows, it sets them all."""
        item = self._by_uid.get(uid)
        if item is None or self._rendering:
            return
        items = self._selected() if (uid in self._sel and len(self._sel) > 1) else [item]
        self._guard("toggleMark", self._set_marks, items, self._mark(item) != 2)
        self._poll()

    @Slot(int, result=bool)
    def markPaintBegin(self, uid):
        """A render marker is pressed: toggle it (as toggleMark does, the whole selection when
        the row is part of it) and remember what it became, for the rows the mouse is dragged
        over next (markPaintRange). Returns False when nothing can be marked now."""
        self._mark_paint = None
        item = self._by_uid.get(uid)
        if item is None or self._rendering:
            return False
        on = self._mark(item) != 2
        self.toggleMark(uid)
        self._mark_paint = on
        return True

    @Slot(int, int)
    def markPaintRange(self, first, last):
        """The drag passed these rows of the list (indexes, either order): give their markers
        the state the pressed one got. A folder or an entry takes everything below it along."""
        if self._mark_paint is None or self._rendering:
            return
        rows = self._rows.rows
        lo, hi = max(0, min(first, last)), min(len(rows) - 1, max(first, last))
        items = [self._by_uid.get(rows[i].id) for i in range(lo, hi + 1)]
        want = 2 if self._mark_paint else 0
        items = [x for x in items if x is not None and self._mark(x) != want]
        if items:
            self._guard("markPaint", self._set_marks, items, self._mark_paint)
            self._poll()

    @Slot()
    def markPaintEnd(self):
        """The drag over the render markers is over."""
        self._mark_paint = None

    @Slot(bool)
    def markAll(self, on):
        """Mark or unmark everything (the toolbar button)."""
        if self._rendering:
            return
        for c in self._comps:
            self._guard("markAll", self._set_comp_mark, c, bool(on))
        self._poll()

    # ------------------------------------------------------------------ slots: add / remove / folders

    def _default_composition(self):
        """The composition a new entry renders: the one open in the Timeline, else the first of
        the project."""
        try:
            tl = self._project.getLastFocusedTimelinePanel()
            comp = tl.activeComposition if tl is not None else None
            if comp is not None and comp.getUniqueName():
                return comp
        except Exception:
            pass
        self._comps_tick = 0
        self._refresh_compositions()
        return next(iter(self._comp_objs.values()), None)

    @Slot()
    def addEntry(self):
        """The plus button: a new entry for the composition open in the timeline."""
        if self._rm is None:
            return

        def run():
            """Make a render entry for that composition."""
            comp = self._default_composition()
            if comp is None:
                self.message.emit("The project has no composition to render.")
                return
            render, _inst, _file = self._rm.createRenderForComposition(comp)
            self._rm.insertRender(render)
        primary = self._primary()
        if isinstance(primary, _Out):
            primary = self._comp_of(primary)
        dest = primary if isinstance(primary, _Folder) else self._folder_of(primary)
        before = {c.uid for c in self._comps}
        self._guard("addEntry", run)
        self._poll()
        new = [c for c in self._comps if c.uid not in before]
        if new:
            if dest is not None and dest in self._root:
                # a folder (or something in it) was selected: the new entry goes into that folder
                for c in new:
                    if c in self._root:
                        self._root.remove(c)
                        dest.items.append(c)
                dest.collapsed = False
                self._apply_native_order()
            self._sel = [new[-1].uid]
            self._anchor = new[-1].uid
            self._poll()

    def _folder_of(self, c):
        return next((f for f in self._root if isinstance(f, _Folder) and c in f.items), None)

    @Slot(int)
    def addOutput(self, uid):
        """Add an output file to an entry. Each output gets a render instance of its own, so
        that its Format settings are its own too."""
        c = self._by_uid.get(uid)
        if not isinstance(c, _Comp):
            return
        if not c.insts:
            self.message.emit("This entry has no render instance; add one in the Render Manager.")
            return

        before = {id(o.file) for o in c.outs}
        # an instance that was left without an output (its last one was removed) is filled first
        empty = next((n for inst, n in zip(c.insts, c.inst_nodes) if inst.getNumFiles() == 0 and n is not None and _is_valid(n)), None)

        def run():
            # Each output gets a render instance of its own (the render node's
            # addRenderInstance), so that its format, range and framerate are its own. Without
            # the node: a file in the first instance, through that node's addRenderFile (a
            # CompRenderFile made by hand has no name and no folder).
            if empty is not None:
                QMetaObject.invokeMethod(empty, "addRenderFile")
            elif c.node is not None and _is_valid(c.node):
                QMetaObject.invokeMethod(c.node, "addRenderInstance")
            elif c.inst_node is not None and _is_valid(c.inst_node):
                QMetaObject.invokeMethod(c.inst_node, "addRenderFile")
            else:
                c.insts[0].insertFile(Autograph.CompRenderFile())
        self._guard("addOutput", run)
        c.expanded = True
        # the mirror may be stale (after a move it does not show new rows): build it again
        self._js("rebuild")
        self._read_now()        # not _poll: the new output must be found also while the panel is hidden
        # a new instance that came without a file gets one (only when nothing was added yet:
        # filling every empty instance made the plus add two outputs)
        for j, inst in enumerate(c.insts):
            if any(id(o.file) not in before for o in c.outs):
                break
            node = c.inst_nodes[j] if j < len(c.inst_nodes) else None
            if inst.getNumFiles() == 0 and node is not None and _is_valid(node):
                self._guard("addRenderFile", QMetaObject.invokeMethod, node, "addRenderFile")
                self._js("rebuild")
                self._read_now()
        for o in c.outs:
            if id(o.file) not in before:
                self._fresh.add(id(o.file))
                self._sel = [o.uid]
                self._anchor = o.uid
        self._read_now()

    @Slot()
    def addFolder(self):
        """A new folder; selected top-level entries move into it."""
        names = {f.name for f in self._root if isinstance(f, _Folder)}
        name, k = "Render Folder", 2
        while name in names:
            name = "Render Folder %d" % k
            k += 1
        folder = _Folder(self._new_uid(), name)
        # selected entries that sit at the top level move into the new folder
        picked = [x for x in self._selected() if isinstance(x, _Comp) and x in self._root]
        at = len(self._root)
        if picked:
            at = min(self._root.index(x) for x in picked)
            for x in picked:
                self._root.remove(x)
            folder.items = picked
        self._root.insert(at, folder)
        self._by_uid[folder.uid] = folder
        self._apply_native_order()
        self._poll()

    @Slot(int, str)
    def renameFolder(self, uid, name):
        """Rename a folder (folders exist only in this panel and are saved with the project)."""
        item = self._by_uid.get(uid)
        if isinstance(item, _Folder) and name.strip():
            item.name = name.strip()
            self.detailChanged.emit()
            self._poll()

    @Slot()
    def removeSelected(self):
        """Remove the selected rows: entries, outputs, and folders with everything in them."""
        if self._rendering:
            return
        items = self._selected()

        def run():
            """Remove outputs first, then whole entries, so that nothing is removed twice."""
            doomed = []     # entries: the selected ones and everything in a selected folder
            for x in items:
                if isinstance(x, _Comp) and x not in doomed:
                    doomed.append(x)
                elif isinstance(x, _Folder):
                    doomed.extend(c for c in x.items if c not in doomed)
            for x in items:
                if isinstance(x, _Out):
                    c = self._comp_of(x)
                    if c is not None and c not in doomed:
                        x.inst.removeFile(x.file)
                        if x.inst.getNumFiles() == 0 and c.render.getNumInstances() > 1:
                            c.render.removeInstance(x.inst)     # an instance is only there for its outputs
            for c in doomed:
                self._rm.removeRender(c.render)
            for x in items:
                if isinstance(x, _Folder) and x in self._root:
                    self._root.remove(x)
        self._guard("removeSelected", run)
        self._sel = []
        self._poll()

    @Slot(int)
    def moveSelectionTo(self, target_uid):
        """Move the selected entries (and folders) into a folder, or before an entry.
        -1 moves them to the end of the list. (Menu entry; drags use moveRows.)"""
        target = self._by_uid.get(target_uid)
        if isinstance(target, _Out):
            target = self._comp_of(target)
        where = "end" if target is None else ("into" if isinstance(target, _Folder) else "before")
        self._move_entries(None, target, where)
        self._poll()

    @Slot(int, int, str)
    def moveRows(self, drag_uid, target_uid, where):
        """A drag in the list. drag_uid is the row that was dragged; the rest of the selection
        of its kind comes along. where: 'before' / 'after' / 'into' the target row, or 'end'."""
        if self._rendering:
            self.message.emit("The list cannot be reordered while it renders.")
            return
        dragged = self._by_uid.get(drag_uid)
        target = self._by_uid.get(target_uid) if where != "end" else None
        if isinstance(dragged, _Out):
            self._guard("move outputs", self._move_outputs, dragged, target, where)
        elif dragged is not None:
            self._move_entries(dragged, target, where)
        self._poll()

    def _move_outputs(self, dragged, target, where):
        """Reorder outputs below their composition (they cannot change composition)."""
        if not isinstance(target, _Out) or where not in ("before", "after"):
            return
        c = self._comp_of(dragged)
        if c is None or self._comp_of(target) is not c:
            return
        if target.inst is not dragged.inst:
            # outputs with an instance each: the instances are what gets reordered
            moving = [o for o in c.outs if (o is dragged or o.uid in self._sel) and o is not target]
            rest = [o for o in c.outs if o not in moving]
            at = rest.index(target) + (1 if where == "after" else 0)
            order = []
            for o in rest[:at] + moving + rest[at:]:
                if not any(o.inst is i for i in order):
                    order.append(o.inst)
            for i, inst in enumerate(order):
                cur = c.render.getInstanceIndex(inst)
                if cur != i and cur >= 0:
                    c.render.moveInstance(cur, i)
            return
        inst = dragged.inst
        mine = [o for o in c.outs if o.inst is inst]
        moving = [o for o in mine if (o is dragged or o.uid in self._sel) and o is not target]
        if not moving:
            return
        rest = [o for o in mine if o not in moving]
        at = rest.index(target) + (1 if where == "after" else 0)
        wanted = rest[:at] + moving + rest[at:]
        for i, o in enumerate(wanted):      # always moves an output up, to its final place
            cur = inst.getFileIndex(o.file)
            if cur != i and cur >= 0:
                inst.moveFile(cur, i)

    def _move_entries(self, dragged, target, where):
        """A drop of entries or folders: before or after a row, into a folder, or to the end.
        The render manager's order is then made to follow the list (_apply_native_order)."""
        moving = [x for x in self._selected() if isinstance(x, (_Comp, _Folder))]
        if isinstance(dragged, (_Comp, _Folder)) and dragged not in moving:
            moving.append(dragged)
        if isinstance(target, _Out):
            target, where = self._comp_of(target), "after"
        if target is None:
            where = "end"
        target_folder = self._folder_of(target) if isinstance(target, _Comp) else None
        if not moving or target in moving or (target_folder is not None and target_folder in moving):
            return
        order = []
        for item in self._root:
            order.append(item)
            if isinstance(item, _Folder):
                order.extend(item.items)
        # entries of a folder that moves travel with it
        moving = [x for x in moving if not (isinstance(x, _Comp) and self._folder_of(x) in moving)]
        moving.sort(key=order.index)
        dest = target if (isinstance(target, _Folder) and where == "into") else target_folder
        for x in moving:
            if x in self._root:
                self._root.remove(x)
            else:
                f = self._folder_of(x)
                if f is not None:
                    f.items.remove(x)
        if dest is not None:
            entries = [x for x in moving if isinstance(x, _Comp)]
            folders = [x for x in moving if isinstance(x, _Folder)]     # folders do not nest
            if target is dest:
                dest.items.extend(entries)
                dest.collapsed = False
            else:
                at = dest.items.index(target) + (1 if where == "after" else 0)
                dest.items[at:at] = entries
            at = self._root.index(dest) + (0 if where == "before" else 1)
            self._root[at:at] = folders
        elif where == "end":
            self._root.extend(moving)
        else:
            at = self._root.index(target) + (1 if where == "after" else 0)
            self._root[at:at] = moving
        self._apply_native_order()

    def _copy_out(self, src, dst):
        """Make dst an output like src: format, codecs and their settings, naming, and the
        settings of its render instance."""
        if src.node is None or dst.node is None:
            return
        bridge = self._bridge
        if bridge is not None and _is_valid(bridge):
            bridge.setProperty("fileNode", src.node)       # the encoder parameters are read through the bridge
        snap = self._snapshot(src, "")
        self._menu_sig = None
        self._apply_settings(dst, snap)
        for k in NAME_PROPS:
            v = self._np(src.node, k)
            if v is not None:
                self._ns(dst.node, k, v)
        if src.inst_node is not None and dst.inst_node is not None and dst.inst is not src.inst:
            for k in INST_PROPS:
                v = self._np(src.inst_node, k)
                if v is not None:
                    self._ns(dst.inst_node, k, v)
            try:
                dst.inst.interlaceMode = src.inst.interlaceMode
            except Exception:
                pass
        dst.file.enabled = bool(src.file.enabled)
        dst.preset, dst.modified = src.preset, src.modified
        self._fresh.add(id(dst.file))      # same name as the original: gets a suffix

    def _duplicate_out(self, o, into=None):
        """A copy of an output, in its own entry or in another one. Returns the new output."""
        c = into or self._comp_of(o)
        if c is None:
            return None
        before = {x.uid for x in c.outs}
        self.addOutput(c.uid)
        new = [x for x in c.outs if x.uid not in before]
        if not new:
            return None
        self._guard("copy output", self._copy_out, o, new[-1])
        return new[-1]

    def _duplicate_comp(self, c):
        """A copy of an entry with copies of all its outputs. Returns the new entry."""
        comp = c.render.getComposition()
        if comp is None:
            return None
        before = {x.uid for x in self._comps}

        def run():
            render, _inst, _file = self._rm.createRenderForComposition(comp)
            self._rm.insertRender(render)
        self._guard("duplicate entry", run)
        self._poll()
        new = [x for x in self._comps if x.uid not in before]
        if not new:
            return None
        n = new[-1]
        for k in ("directory", "override_comp_name", "name"):
            v = self._np(c.node, k)
            if v is not None:
                self._ns(n.node, k, v)
        for i, o in enumerate(c.outs):
            if i == 0 and n.outs:
                self._guard("copy output", self._copy_out, o, n.outs[0])
            else:
                self._duplicate_out(o, n)
        n.render.enabled = bool(c.render.enabled)
        n.expanded = c.expanded
        return n

    @Slot(int, int, str)
    def moveRowsCopy(self, drag_uid, target_uid, where):
        """Ctrl + drag in the list: duplicate the dragged rows (the selection when the dragged
        row is part of it) and drop the copies. Entries of a dragged folder are copied too."""
        if self._rendering:
            self.message.emit("The list cannot be changed while it renders.")
            return
        dragged = self._by_uid.get(drag_uid)
        if dragged is None:
            return
        chosen = self._selected() if drag_uid in self._sel else [dragged]
        new = []
        if isinstance(dragged, _Out):
            c = self._comp_of(dragged)
            for o in [x for x in chosen if isinstance(x, _Out) and self._comp_of(x) is c]:
                d = self._duplicate_out(o)
                if d is not None:
                    new.append(d)
        else:
            comps = []
            for x in chosen:
                for c in ([x] if isinstance(x, _Comp) else (x.items if isinstance(x, _Folder) else [])):
                    if c not in comps:
                        comps.append(c)
            for c in comps:
                d = self._duplicate_comp(c)
                if d is not None:
                    new.append(d)
        if not new:
            self.message.emit("Nothing could be duplicated.")
            return
        self._poll()
        self._sel = [x.uid for x in new]
        self._anchor = new[-1].uid
        self.moveRows(new[0].uid, target_uid, where)
        self._after_edit()

    def _comps_in_drag(self, data):
        """Compositions named in the Project panel's drag data. The format is Autograph's own;
        the items' unique names were expected in it as text, so each composition's unique name
        is searched as a whole word in UTF-8 and UTF-16."""
        found = []
        word = _WORD_CHARS
        for item in self._project.getAllProjectItems():
            eff = item.getMainEffectInstance()
            if not isinstance(eff, Autograph.Composition):
                continue
            hit = None
            for name in {item.getUniqueName(), eff.getUniqueName()}:
                for enc, step in (("utf-8", 1), ("utf-16-le", 2), ("utf-16-be", 2)):
                    needle = name.encode(enc)
                    at = data.find(needle) if needle else -1
                    while at >= 0 and hit is None:
                        after = data[at + len(needle):at + len(needle) + step].decode(enc, "ignore")
                        before = data[max(0, at - step):at].decode(enc, "ignore")
                        if not (after and after in word) and not (before and before in word):
                            hit = at
                        at = data.find(needle, at + 1)
            if hit is not None and eff not in [e for _a, e in found]:
                found.append((hit, eff))
        return [e for _a, e in sorted(found, key=lambda t: t[0])]

    @Slot(str, result=int)
    def addProjectDrop(self, hex_data):
        """Compositions dropped from the Project panel (hex_data: the drag's data)."""
        try:
            data = bytes.fromhex(hex_data or "")
        except ValueError:
            data = b""
        comps = []
        if data and self._project is not None:
            # the drag's data names its items by address; a Sources panel knows the addresses
            import sp_backend
            for item in self._guard("drag items", sp_backend.items_for_drag, self._project, data.decode("ascii", "ignore")) or []:
                eff = self._guard("item effect", item.getMainEffectInstance)
                if isinstance(eff, Autograph.Composition) and eff not in comps:
                    comps.append(eff)
            if not comps:
                comps = self._guard("drag data", self._comps_in_drag, data) or []
        if not comps:
            # not understood: say so in the log (for whoever looks next) and use the selection
            log("render queue: no composition found in the Project panel's drag data (%d bytes): %s" % (len(data), data[:160].hex()))
        return self.addProjectSelection(comps)

    def addProjectSelection(self, comps=None):
        """An entry for each composition: the ones given, else the Project panel's selection."""
        if self._rm is None or self._project is None:
            return 0
        comps = list(comps or [])
        for path in ([] if comps else self._guard("project selection", self._projsel.paths) or []):
            item = self._guard("project item", resolve_item, self._project, path)
            eff = self._guard("item effect", item.getMainEffectInstance) if item is not None else None
            if isinstance(eff, Autograph.Composition) and eff not in comps:
                comps.append(eff)
        if not comps:
            self.message.emit("Drag compositions from the Project panel to add them to the queue.")
            return 0
        before = {c.uid for c in self._comps}

        def run():
            for comp in comps:
                render, _inst, _file = self._rm.createRenderForComposition(comp)
                self._rm.insertRender(render)
        self._guard("add compositions", run)
        self._poll()
        new = [c.uid for c in self._comps if c.uid not in before]
        if new:
            self._sel = new
            self._anchor = new[-1]
            self._after_edit()
        return len(new)

    def _apply_native_order(self):
        """Make the manager's order (the order things render in) follow the list."""
        if self._rm is None:
            return
        wanted = []
        for item in self._root:
            wanted.extend(item.items if isinstance(item, _Folder) else [item])

        def run():
            for at, c in enumerate(wanted):
                cur = self._rm.getRenderIndex(c.render)
                if cur != at and cur >= 0:
                    self._rm.moveRender(cur, at)
        self._guard("reorder", run)

    # ------------------------------------------------------------------ slots: details

    @Slot(int, str)
    def setComposition(self, uid, comp_id):
        """The composition dropdown of a row (uid) or of the details (uid < 0: the selection)."""
        comp = self._comp_objs.get(comp_id)
        if comp is None:
            return
        target = self._by_uid.get(uid)
        if isinstance(target, _Comp):
            # a row's own dropdown: that row, and with it every other selected entry
            comps = [target]
            if uid in self._sel:
                comps += [x for x in self._selected() if isinstance(x, _Comp) and x is not target]
        else:
            comps = self._scope_comps()
        for c in comps:
            self._guard("setComposition", setattr, c.render, "composition", comp)
        self._poll()

    @Slot(str)
    def setFileName(self, text):
        """The File Name field: a pattern in which $comp stands for the composition's name."""
        for o in self._scope_outs():
            self._guard("setFileName", self._set_template, o, text)
        self._poll()

    @Slot(result="QVariantList")
    def nameTokens(self):
        """The list beside the File Name field: every token the field understands."""
        return [{"label": "%s      %s" % (t, what), "arg": t} for t, what in NAME_TOKENS]

    @Slot(str, str, int, int, result=str)
    def insertNameToken(self, text, token, start, end):
        """Put a token into the File Name field's text: in place of the characters start..end
        (the text cursor, or the selected text), or at the end when start is negative. Sets the
        name and returns the field's text as it is afterwards."""
        text = text or ""
        if start < 0 or start > len(text):
            new = text + token
        else:
            end = max(start, min(len(text), end))
            new = text[:start] + token + text[end:]
        self.setFileName(new)
        primary = self._primary()
        try:
            return self._template(primary) if isinstance(primary, _Out) else new
        except Exception:
            return new

    @Slot(str)
    def setPath(self, text):
        """The Path field: the export folder of the selected outputs, or of the selected
        entries."""
        text = (text or "").strip()
        if text.startswith("file:"):
            text = QUrl(text).toLocalFile()
        if not text:
            return
        for x in (self._scope_outs() or self._scope_comps()):
            self._guard("setPath", self._set_folder, x, text)
        self._poll()

    @Slot()
    def makePathRelative(self):
        """Turn the folder of the selected outputs / entries into one relative to the project
        file ("./renders", "../out"). The files stay where they were going."""
        base = self._project_dir()
        if not base:
            self.message.emit("Save the project first: a relative path is counted from the project file's folder.")
            return
        for x in (self._scope_outs() or self._scope_comps()):
            cur = self._current_dir(x)
            if not cur:
                self.message.emit("This has no export folder yet.")
                continue
            try:
                rel = os.path.relpath(cur, base).replace("\\", "/")
            except ValueError:          # another drive: there is no relative path
                rel = ""
            if not rel:
                self.message.emit("%s is on another drive than the project file." % cur)
                continue
            x.rel = rel if rel.startswith(".") else "./" + rel
            x.rel_abs = self._resolve(x.rel)
        self._poll()

    @Slot()
    def makePathAbsolute(self):
        """Forget the relative text: the folder stays, written in full. An output that has no
        relative folder of its own but shows its entry's (it exports to the entry's folder)
        makes the entry's absolute, since that is the text the field shows."""
        for x in (self._scope_outs() or self._scope_comps()):
            if x.rel:
                x.rel = x.rel_abs = ""
            elif isinstance(x, _Out):
                c = self._comp_of(x)
                if c is not None and c.rel and _norm(self._current_dir(x)) == _norm(c.rel_abs):
                    c.rel = c.rel_abs = ""
        self._poll()

    @Slot(int, str)
    def setOutputFile(self, uid, url):
        """Quick output: the file picked in the save dialog becomes folder and name."""
        o = self._by_uid.get(uid)
        if not isinstance(o, _Out):
            return
        path = QUrl(url).toLocalFile() if "://" in url else url
        if not path:
            return
        directory, base = os.path.split(path.replace("\\", "/"))
        name, ext = os.path.splitext(base)

        def run():
            """Take a chosen file apart: its extension sets the format, its folder the path, its
            name the pattern."""
            ext_id = ext[1:].lower()
            ids = {x["id"] for x in self._menus.get("formats", []) if not x.get("sep")}
            by_ext = {self._ext(i): i for i in ids}
            if ext_id in by_ext and by_ext[ext_id] != self._np(o.node, "container"):
                self._set_container(o, by_ext[ext_id])
                self._touch(o)
            self._set_dir(o, directory)
            if name:
                self._set_template(o, name)
        self._guard("setOutputFile", run)
        self._poll()

    @Slot(int)
    def copyPath(self, uid):
        """Copy the export folder of a row (also to the system clipboard)."""
        o = self._by_uid.get(uid)
        directory = self._dir_of(o) if isinstance(o, _Out) else ""
        if isinstance(o, _Comp):
            directory = self._comp_dir(o)
        if directory:
            self._path_clip = directory
            try:
                QGuiApplication.clipboard().setText(directory)
            except Exception:
                pass

    @Slot(int)
    def pastePath(self, uid):
        """Paste the export path onto the row and every other selected output."""
        directory = self._path_clip
        if not directory:
            try:
                directory = QGuiApplication.clipboard().text().strip().strip('"')
            except Exception:
                directory = ""
        if not directory or len(directory) > MAX_PASTED_PATH or "\n" in directory:
            self.message.emit("There is no export path to paste.")
            return
        o = self._by_uid.get(uid)
        outs = self._scope_outs()
        if isinstance(o, _Out) and o not in outs:
            outs = [o]
        for x in outs:
            self._guard("pastePath", self._set_dir, x, directory)
        if isinstance(o, _Comp) and not outs:
            self._ns(o.node, "directory", directory)
        self._poll()

    def _touch(self, o):
        """An output changed through the panel: its preset label gets "(*)"."""
        if o.preset:
            o.modified = True

    @Slot(str, "QVariant")
    def setField(self, key, value):
        """A field of the Format or Output tab was edited: applied to everything selected."""
        outs = self._scope_outs()
        comps = self._scope_comps()
        ftype = next((r.static.get("type") for r in self._fields.rows if r.static.get("key") == key), "")
        try:
            if ftype == "int":
                value = int(round(float(value)))
            elif ftype == "double":
                value = float(value)
            elif ftype == "bool":
                value = bool(value)
            elif ftype in ("enum", "text", "preset"):
                value = str(value)
        except (TypeError, ValueError):
            return

        def run():
            """Write one changed setting to everything it applies to. The key's prefix says
            where it lives: inst. (a render instance), comp. (the entry), file. (the output's
            node), py. (set through the Python API: interlace), enc. (an encoder parameter)."""
            if key == "preset":
                for o in outs:
                    self._apply_preset(o, str(value))
                return
            ns, name = key.split(".", 1)
            if ns == "inst":
                for _inst, node in self._scope_insts():
                    self._ns(node, name, value)
            elif ns == "comp":
                for c in comps:
                    self._ns(c.node, name, value)
            elif ns == "py" and name == "interlace":
                mode = getattr(Autograph.CompRenderInstance.InterlaceMode, str(value), None)
                for inst, _node in self._scope_insts():
                    if mode is not None:
                        inst.interlaceMode = mode
            elif ns == "file":
                for o in outs:
                    if name == "container":
                        self._set_container(o, str(value))
                    elif name == "colorspace":
                        self._ns(o.node, name, str(value).replace("<LVL_SEP>", "/"))
                    else:
                        self._ns(o.node, name, value)
                    self._touch(o)
            elif ns == "enc":
                refused = 0
                for o in outs:
                    if not o.file.setProperty(name, value):
                        refused += 1
                    self._touch(o)
                if refused:
                    self.message.emit("%s was not accepted by %d output(s)." % (name, refused))
        self._guard("setField " + key, run)
        self._menu_sig = None
        self._poll()

    # ------------------------------------------------------------------ presets

    def _snapshot(self, o, name):
        """An output's settings as a preset: format, codecs, switches and every encoder
        parameter."""
        n = o.node
        preset = {"name": name, "container": str(self._np(n, "container", "")),
                  "video_encoder": str(self._np(n, "video_encoder", "")),
                  "audio_encoder": str(self._np(n, "audio_encoder", "")),
                  "enable_audio": bool(self._np(n, "enable_audio", False)),
                  "enable_dither": bool(self._np(n, "enable_dither", False)),
                  "enable_colorspace_convert": bool(self._np(n, "enable_colorspace_convert", False)),
                  "colorspace": str(self._np(n, "colorspace", "")), "params": {}}
        for which in ("mparams", "vparams", "aparams"):
            for p in self._encoder_params(which):
                preset["params"][p[0]] = p[3]
        return preset

    def _apply_preset(self, o, name):
        """Apply a preset to an output and remember which one it was."""
        preset = self._presets.get(name)
        if preset is None or o.node is None:
            return
        self._apply_settings(o, preset)
        o.preset, o.modified = name, False

    def _apply_settings(self, o, preset):
        """Write a preset's settings to an output: the format first, since it resets the rest."""
        self._set_container(o, preset["container"])
        for key in ("video_encoder", "audio_encoder"):
            if preset.get(key):
                self._ns(o.node, key, preset[key])
        for key in ("enable_audio", "enable_dither", "enable_colorspace_convert", "colorspace"):
            if key in preset:
                self._ns(o.node, key, preset[key])
        for pname, value in (preset.get("params") or {}).items():
            try:
                o.file.setProperty(pname, value)
            except Exception as e:
                log("render queue: preset parameter %s not applied: %s" % (pname, e))

    @Slot(int, str)
    def applyPreset(self, uid, name):
        """The preset dropdown of an output row: applied to that row and the selected outputs."""
        o = self._by_uid.get(uid)
        outs = self._scope_outs()
        if isinstance(o, _Out) and o not in outs:
            outs = [o]
        for x in outs:
            self._guard("applyPreset", self._apply_preset, x, name)
        self._menu_sig = None
        self._poll()

    @Slot(str)
    def savePreset(self, name):
        """Store the primary output's settings as a preset."""
        name = (name or "").strip()
        primary = self._primary()
        if not name or name == CUSTOM_PRESET or not isinstance(primary, _Out) or primary.node is None:
            return
        preset = self._guard("snapshot", self._snapshot, primary, name)
        if preset:
            self._presets.store(preset)
            for o in self._scope_outs():
                o.preset, o.modified = name, False
            self._field_sig = None
            self.detailChanged.emit()
            self._poll()

    @Slot(str)
    def removePreset(self, name):
        """Delete one of the user's presets."""
        if self._presets.remove(name):
            self._field_sig = None
            self.detailChanged.emit()
            self._poll()
        else:
            self.message.emit("Only your own presets can be removed.")

    # ---- for the Presets panel (pp_backend)

    def preset_targets(self):
        """(selected entries, selected outputs): what an output preset from the Presets panel
        would go to."""
        sel = self._selected()
        return (sum(1 for x in sel if isinstance(x, _Comp)), sum(1 for x in sel if isinstance(x, _Out)))

    def preset_to_selection(self, name, mode):
        """One output preset from the Presets panel (see presets_to_selection); kept for the
        tests."""
        return self.presets_to_selection([name], mode)

    def presets_to_selection(self, names, mode):
        """Output presets from the Presets panel. "add": a new output for each preset on every
        selected entry, with the preset's settings, in the order given. "replace": the first
        preset's settings on every selected output. Returns (how many outputs, a message)."""
        names = [n for n in names if self._presets.get(n) is not None]
        if not names:
            return 0, "The preset is gone."
        title = "\"%s\"" % names[0] if len(names) == 1 else "%d presets" % len(names)
        sel = self._selected()
        done = []
        if mode == "add":
            comps = [x for x in sel if isinstance(x, _Comp)]
            if not comps:
                return 0, "Select one or more entries in the Render Queue first."
            for c in comps:
                for name in names:
                    before = {id(o.file) for o in c.outs}
                    self.addOutput(c.uid)
                    for o in c.outs:
                        if id(o.file) not in before:
                            self._guard("applyPreset", self._apply_preset, o, name)
                            done.append(o)
            self._sel = [c.uid for c in comps if c.uid in self._by_uid]
            text = "%s: %s on %d entr%s." % (title, "a new output" if len(names) == 1 else "%d new outputs" % len(names),
                                             len(comps), "y" if len(comps) == 1 else "ies")
        else:
            name = names[0]
            outs = [x for x in sel if isinstance(x, _Out)]
            if not outs:
                return 0, "Select one or more outputs in the Render Queue first."
            for o in outs:
                self._guard("applyPreset", self._apply_preset, o, name)
                done.append(o)
            text = "\"%s\" applied to %d output%s." % (name, len(outs), "" if len(outs) == 1 else "s")
        self._menu_sig = None
        self._field_sig = None
        self.detailChanged.emit()
        self._read_now()
        if not done:
            return 0, "No output could take %s." % title
        return len(done), text

    # ---- rectangle selection

    @Slot(bool)
    def marqueeBegin(self, additive):
        """A selection rectangle starts; with Ctrl it adds to what is selected."""
        self._marquee_base = list(self._sel) if additive else []

    @Slot("QVariantList")
    def marqueeSelect(self, uids):
        """The rows the rectangle covers right now (row ids, top to bottom)."""
        base = list(self._marquee_base or [])
        uids = [int(u) for u in uids or [] if int(u) in self._by_uid]
        sel = base + [u for u in uids if u not in base]
        if sel != self._sel:
            self._sel = sel
            if uids:
                self._anchor = uids[-1]
            self._after_edit()

    @Slot()
    def marqueeEnd(self):
        """The selection rectangle is done."""
        self._marquee_base = []

    # ------------------------------------------------------------------ rendering

    def _start(self, only=None):
        """Start a render through the Render Manager. With `only`, just those outputs: every
        other mark is switched off for the length of the render and put back afterwards."""
        if self._rm is None or self._rendering:
            return
        if not self._bridge_ready:
            self.message.emit("Open Panels > Render Manager once: this panel starts renders through it.")
            return
        saved = None
        if only is not None:
            saved = {}
            wanted = {o.uid for o in only}
            for c in self._comps:
                saved[c.uid] = bool(c.render.enabled)
                any_on = False
                for o in c.outs:
                    saved[o.uid] = bool(o.file.enabled)
                    on = o.uid in wanted
                    o.file.enabled = on
                    any_on = any_on or on
                c.render.enabled = any_on
                if any_on:
                    for inst in c.insts:
                        inst.enabled = True
        plan = {}
        fixed = 0
        for c in self._comps:
            outs = [o for o in c.outs if o.file.enabled] if c.render.enabled else []
            if outs:
                plan[c.uid] = 0
                for o in outs:
                    if self._fix_sequence_name(o):
                        fixed += 1
        if not plan:
            self._restore = saved
            self._restore_flags()
            self.message.emit("Nothing is marked to render." if only is None else "Select the outputs to render first.")
            return
        if fixed:
            self.message.emit("Added a frame number (####) to %d image sequence name(s)." % fixed)
        self._restore = saved
        self._plan = plan
        self._start_ticks = START_GRACE_TICKS
        if self._js("start") != "ok":
            self._plan = {}
            self._restore_flags()
            self.message.emit("The render could not be started.")
        self._poll()

    @Slot()
    def render(self):
        """Render everything that is marked."""
        self._guard("render", self._start)

    @Slot()
    def quickRender(self):
        """Render only what is selected, whatever its marker says."""
        outs = []
        for x in self._selected():
            if isinstance(x, _Out):
                outs.append(x)
            elif isinstance(x, _Comp):
                outs.extend(x.outs)
            else:
                for c in x.items:
                    outs.extend(c.outs)
        self._guard("quickRender", self._start, outs)

    @Slot()
    def cancel(self):
        """Stop the render that is running."""
        if self._rm is not None:
            self._guard("cancel", self._rm.cancelRenders)
        self._poll()

    # ------------------------------------------------------------------ for the test script

    @Slot(result="QVariantList")
    def debugRows(self):
        """A plain snapshot of the list's rows (the tests; RenderQueue.qml also looks the
        primary row up in it)."""
        return [dict(r.state, id=r.id, kind=r.kind, depth=r.depth) for r in self._rows.rows]

    @Slot(result="QVariantList")
    def debugNative(self):
        """What the native tree holds, next to what the manager holds."""
        tops = self._collect_nodes()
        native = [[str(self._np(n, "comp_name", "")), [[str(self._np(f, "absoluteFilePath", "")) for f in files] for _i, files in insts]]
                  for n, insts in tops]
        mine = [[c.render.getComposition().getDisplayName(), [str(o.file.fileFormat) + "|" + str(o.file.nameOverride) for o in c.outs],
                 c.node is not None] for c in self._comps]
        count = -1
        try:
            tree = self._bridge.property("tree")
            count = tree.rowCount(QModelIndex()) if isinstance(tree, QAbstractItemModel) else -2
        except Exception:
            pass
        return [native, mine, count]

    @Slot(result="QVariantList")
    def debugCheckNodes(self):
        """For the test: flip 'enabled' through the API and see which node follows. Returns what
        is wrong (empty = every entry and output holds its own node)."""
        bad = []
        comps = self._comps
        outs = [o for c in comps for o in c.outs]
        for kind, items, obj in (("entry", comps, lambda x: x.render), ("output", outs, lambda x: x.file)):
            for i, x in enumerate(items):
                if x.node is None or not _is_valid(x.node):
                    bad.append("%s %d has no node" % (kind, i))
                    continue
                before = [self._np(y.node, "enabled") for y in items]
                obj(x).enabled = not obj(x).enabled
                after = [self._np(y.node, "enabled") for y in items]
                obj(x).enabled = not obj(x).enabled
                flipped = [k for k, (p, q) in enumerate(zip(before, after)) if p != q]
                if flipped != [i]:
                    bad.append("%s %d: nodes %s followed" % (kind, i, flipped))
        return bad

    @Slot(result="QVariantList")
    def debugFields(self):
        """A plain snapshot of the settings rows, for the test."""
        return [dict(r.static, **r.state) for r in self._fields.rows]

    @Slot()
    def refreshNow(self):
        """Poll now instead of on the next tick (used by the tests)."""
        self._poll()
