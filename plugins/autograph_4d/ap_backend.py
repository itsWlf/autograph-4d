"""Backend of the Attributes panel: follows the timeline selection, turns the selected
layers' Params into a flat row model for QML, and applies edits back to Autograph.

Design notes:
- State is polled on a timer rather than through Param callbacks: callbacks handed to Autograph
  cannot be unregistered and must outlive every object they touch.
- Wrappers are borrowed views. Rows are rebuilt from the selection whenever a handle goes stale
  (empty unique name) or the structure changes; nothing is cached across a rebuild.
- A multi-dimensional Param's modifier list is only read when the user asks for it: the first
  read fixes the list's arity for the Param's current dimension mode.
"""
import os
import re
import sys
import time
import traceback

import Autograph
from PySide6.QtCore import (QAbstractListModel, QByteArray, QCoreApplication, QMetaObject, QModelIndex, QObject,
                            Property, Qt, QTimer, QUrl, Q_ARG, Q_RETURN_ARG, Signal, Slot)
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent

import ap_hints as hints
import ap_icons
import ap_masks
import ap_native
from ap_catalog import Catalog, effect_icon, make_effect
from ap_log import log
import ap_parent
import ap_presets
from ap_projsel import ProjectSelection, resolve_item

INV = Autograph.KeyFrame.InvalidTime
DM = Autograph.Param.DimensionMode
MODE_UNIFIED, MODE_SEPARATED, MODE_SINGLE = 0, 1, 2
_MODES = {MODE_UNIFIED: DM.Unified, MODE_SEPARATED: DM.Separated, MODE_SINGLE: DM.Single}

NUMERIC_CLASSES = {"DoubleParamBase", "DoubleParam2DBase", "DoubleParam3DBase", "DoubleParam4DBase",
                   "Numeric2DParam", "Numeric3DParam"}
VALUE_CLASSES = NUMERIC_CLASSES | {"BoolParamBase", "StringParamBase", "ChoiceParam", "FileParam"}
TRANSFORM_CLASSES = {"Transform2DParam", "Transform3DParam"}
SLOT_TYPES = {"Numeric", "Image", "Boolean", "String", "Transform2D", "Transform3D"}
MAX_EFFECT_DEPTH = 12       # how deep modifiers on modifiers are followed (a guard against endless nesting)
LAYER_IMAGE_ID = "Autograph.GetLayerImageGenerator"
# the code editor of a text value (the Shadertoy's source code): its height at 100 % UI scale
CODE_HEIGHT_DEFAULT, CODE_HEIGHT_MIN, CODE_HEIGHT_MAX = 260.0, 80.0, 2000.0
MASK_LINE = 26.0            # px at 100 %: one line of the mask box (MaskBox.qml lineHeight)
MASK_HEIGHT_DEFAULT, MASK_HEIGHT_MIN, MASK_HEIGHT_MAX = 3 * MASK_LINE, MASK_LINE, 30 * MASK_LINE
LINK_PREFIX = "Link: "      # how a link to another Param is named where a generator's name goes
DEPENDENT_SCAN_STEP = 60    # Params read per tick by the search for linked-to values (about 5 ms)
MEDIA_ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/Medias_Types/"
# Layers being dragged out of the Outliner (set by ol_backend when the drag starts). The drop
# on a generator button reads it; a drag from the Timeline carries the Timeline's selection.
# "time" is time.monotonic() at the start of the drag; "layers" the layers dragged.
DRAGGED = {"time": 0.0, "layers": [], "comp": None}     # comp: the composition they are in
DRAG_MAX_AGE = 120          # seconds: a DRAGGED note older than this is stale and ignored
MAX_PARAM_DEPTH = 9         # how deep nested Params (groups in groups) are turned into rows
# Params shown with Autograph's own editors (qml/components/NativeParam.qml) instead of rows
# of ours: what they hold is edited by a widget, not by a few values.
NATIVE_CLASSES = {"GradientParam", "FCurveParam", "Path2DParam", "Geom2DParam", "DashPatternParam",
                  "TextAnimatorListParam", "TextSelectorListParam"}
# What the list of a Shapes generator holds, by Param class: folders ("group"), shapes with their
# paths, fill and stroke styles, cloners. Only ShapeGroupParam and ShapeInstancerParam can be
# made from Python; the rest comes from Autograph's own add menu (qml/components/ShapeMenu.qml).
SHAPE_KINDS = {"ShapeGroupParam": "group", "GeomGroup2DParam": "shape", "Geom2DParam": "shape", "Path2DParam": "path",
               "FillStyleParam": "fill", "StrokeStyleParam": "stroke", "ShapeInstancerParam": "cloner"}
SHAPE_ICONS = {"group": "General/NewFolder", "shape": "Medias_Types/PathGroup", "path": "Generators/Position_to_Path",
               "fill": "Text/Foreground_Color", "stroke": "Text/Outline_Color", "cloner": "Generators/Instancer",
               "item": "Params/Modifiers_Button"}
APP_ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
# Not part of a preset: where the layer sits in time (its strip), which belongs to the
# composition it is in, not to the layer's look.
PRESET_SKIP = {"animatedVisibility", "time_offset", "timeRemap"}
POLL_MS = 120
NL = chr(10)
# The bridge to the Timeline's own right-click menu, for the commands of a parameter's row
# that have no Python API (Paste as Shared, Unshare, Expose as Composition Parameter).
TL_MENU_QML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml", "components", "OlNativeMenu.qml")
TL_COMMANDS = {"unshare": "unshare", "expose": "exposeAsCompositionParam"}


def _cls(obj):
    return type(obj).__name__


def _alive(obj):
    try:
        return obj is not None and obj.getUniqueName() != ""
    except Exception:
        return False


def _dtype(param):
    try:
        return param.dataType.name
    except Exception:
        return ""


_class_names = {}      # class ID -> the name Autograph gives a new effect of that class


def _class_name(eff):
    """The UI name of an effect's class, for one that was renamed (icons go by that name).
    Autograph 2027.1 tells an effect's class; the name is read off a new effect of it, once."""
    try:
        cid = eff.getClassID()
    except Exception:
        return ""
    if not cid:
        return ""
    if cid not in _class_names:
        fresh = make_effect(cid)
        try:
            _class_names[cid] = fresh.getDisplayName() if fresh is not None else ""
        except Exception:
            _class_names[cid] = ""
    return _class_names[cid]


def _eff_icon(kind, eff):
    """Icon of an applied generator / modifier, also when it was given another name."""
    try:
        dtype = eff.dataType.name
        return effect_icon(kind, eff.getDisplayName(), dtype) or effect_icon(kind, _class_name(eff), dtype)
    except Exception:
        return ""


_node_graph = []       # [ng_plugin or None], once init.py has imported it


def node_graph():
    """The Node Graph part of the plugin (ng_plugin.py), or None when init.py did not take it
    (not imported: it failed, or the separate Node Graph plug-in is installed; imported, but
    this Autograph is too old). Never imported from here, so that this follows init.py's
    choice. The other panels ask it which compositions are node graphs, and to show one in
    its panel."""
    if not _node_graph:
        ng = sys.modules.get("ng_plugin")
        if ng is None:
            return None     # not imported: init.py said why in the log
        try:
            here = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
            ours = os.path.normcase(os.path.dirname(os.path.abspath(ng.__file__))) == here
            _node_graph.append(ng if ours and ng.supported() else None)
        except Exception as e:
            _node_graph.append(None)
            log("node graph: not available to the other panels: %s: %s" % (type(e).__name__, e))
    return _node_graph[0]


def source_icon(gen):
    """Icon of what feeds an image slot: a generator's own icon, or the media icon when it is
    a project item (a composition, footage), which the plug-in list has no icon for. A
    composition that is a node graph has Node Graph's icon."""
    if gen is None:
        return ""
    try:
        if not (gen.getDisplayName() or gen.getUniqueName()):
            return ""
        icon = effect_icon("gen", gen.getDisplayName(), gen.dataType.name)
        if icon:
            return icon
        if isinstance(gen, Autograph.Composition):
            ng = node_graph()
            if ng is not None and ng.is_graph(gen):
                return ng.GRAPH_ICON
            return MEDIA_ICONS + "Composition"
        if gen.getProjectItem() is not None:
            return MEDIA_ICONS + "Video"
        return effect_icon("gen", _class_name(gen), gen.dataType.name)      # a renamed generator
    except Exception:
        pass
    return ""


def _children(param):
    """Child Params in display order. Form tabs and groups keep theirs in a ParamList; other
    list-like Params (path groups, animator lists) have fixed children plus list entries."""
    try:
        if _cls(param) in ("FormParam", "FormGroupParam"):
            return list(param.getParamList())
        kids = list(param.getParams())
        if hasattr(param, "getParamList"):
            names = {k.getUniqueName() for k in kids}
            kids.extend(k for k in param.getParamList() if k.getUniqueName() not in names)
        return kids
    except Exception:
        return []


def _shape_kind(p):
    """What a Param is inside a Shapes generator ("group", "shape", "path", "fill", "stroke",
    "cloner"), or "" for any other Param."""
    return SHAPE_KINDS.get(_cls(p), "")


def _shape_items(p):
    """The entries of a shape list, in order: a folder's shapes, styles and sub-folders; a
    shape's paths. [] for anything else."""
    try:
        if _cls(p) in ("ShapeGroupParam", "GeomGroup2DParam") and hasattr(p, "getParamList"):
            return list(p.getParamList())
    except Exception:
        pass
    return []


def _shape_switch(p):
    """The checkbox that turns a shape entry on and off: "enabled" (folders, styles), else
    "visible" (shapes, paths). None when it has neither."""
    try:
        for c in p.getParams():
            if c.getUniqueName() == "enabled" and _cls(c) == "BoolParamBase":
                return c
        for c in p.getParams():
            if c.getUniqueName() == "visible" and _cls(c) == "BoolParamBase":
                return c
    except Exception:
        pass
    return None


def _shape_sig(p):
    """The entries of a shape list as names, to notice one being added, removed or moved."""
    try:
        return [c.getUniqueName() for c in _shape_items(p)]
    except Exception:
        return []


def _child(owner, name):
    """The child Param of an Effect or a Param with this unique name, or None. Asks the owner
    first; a Param that is only a group does not always answer, so its children are searched as
    well."""
    try:
        found = owner.param(name)
        if found is not None:
            return found
    except Exception:
        pass
    for c in _children(owner) if not isinstance(owner, Autograph.Effect) else []:
        try:
            if c.getUniqueName() == name:
                return c
        except Exception:
            pass
    return None


def _resolve(effect, path):
    """Walk a path recorded on the primary target on another target. None when it does not fit."""
    cur = effect
    try:
        for step in path:
            if cur is None:
                return None
            if isinstance(step, str):
                cur = _child(cur, step)
            elif step[0] == "gen":
                cur = cur.getGeneratorEffect(step[1])
            elif step[0] == "mod":
                cur = cur.getModifiersList(step[1]).getModifierAtIndex(step[2])
        return cur
    except Exception:
        return None


def _owning_effect(param):
    """The Effect a Param belongs to (a layer, a generator, a modifier), found by walking up its
    parents."""
    p = param
    for _ in range(32):
        if p is None:
            return None
        try:
            eff = p.getParentEffect()
            if eff is not None:
                return eff
            p = p.getParentParam()
        except Exception:
            return None
    return None


class Row:
    """One row of the Properties or the layer tree: static data for QML, polled state, and the
    Params / Effects it edits (one per target)."""
    __slots__ = ("id", "kind", "depth", "parent", "key", "static", "state", "params", "effects",
                 "collapsed", "hidden", "match", "sig", "tabkey")

    def __init__(self, rid, kind, depth, parent, key, static):
        self.id = rid
        self.kind = kind          # section | group | value | effect | info
        self.depth = depth
        self.parent = parent      # Row or None
        self.key = key            # stable string for collapse state
        self.static = static      # dict handed to QML once
        self.state = {}           # dict refreshed by polling
        self.params = []          # one Param per target (None where it does not resolve)
        self.effects = []         # effect rows: one Effect per target
        self.collapsed = False
        self.hidden = False
        self.match = True
        self.sig = None           # (generator names, modifier count) seen at build time
        self.tabkey = None        # (tab bar key, tab id) for a row that sits in a nested tab


class RowModel(QAbstractListModel):
    """Flat list model of Rows with the roles row, st and rowHidden."""
    RowRole = Qt.UserRole + 1
    StateRole = Qt.UserRole + 2
    HiddenRole = Qt.UserRole + 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def roleNames(self):
        return {self.RowRole: QByteArray(b"row"), self.StateRole: QByteArray(b"st"),
                self.HiddenRole: QByteArray(b"rowHidden")}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        """The three roles QML reads for a row: what never changes (row), what the poll
        refreshes (st), and whether it is folded away."""
        if not index.isValid() or not (0 <= index.row() < len(self.rows)):
            return None
        row = self.rows[index.row()]
        if role == self.RowRole:
            return row.static
        if role == self.StateRole:
            return row.state
        if role == self.HiddenRole:
            return row.hidden
        return None

    def reset(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def touch(self, i, role):
        idx = self.index(i, 0)
        self.dataChanged.emit(idx, idx, [role])


_stack_kept = []
_fresh_kept = {}        # kind of object -> one fresh instance, to read default values from
_link_probe = []        # one layer outside any composition, offered to a Param to ask whether it links to layers

# Autograph 2027.1 gave the list Params classes of their own, each with a call that adds an
# entry. In 2027.0 they are plain Params and the panel adds through the Inspector's object
# (NativeList.qml).
LIST_CLASSES = {"ImageParamList", "UserParamList", "PinListParam"}
# Built-in footage of Autograph 2027.1 that can feed an image input, by file extension.
ASSET_IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".mp4", ".mov")
ASSET_PREFIX = "asset:"     # id of a built-in asset in the generator popup's source list
_SPACED = re.compile(r"(?<=[a-z])(?=[A-Z0-9])")


def _list_adders(p):
    """What can be added to a list Param through the scripting API (Autograph 2027.1):
    [{id, label}], empty for anything else. The ids are read by Backend.listAdd."""
    cls = _cls(p)
    try:
        if cls == "ImageParamList":
            return [{"id": "api:image", "label": "Input"}]
        if cls == "UserParamList":
            return [{"id": "api:type:" + t, "label": _SPACED.sub(" ", t)} for t in p.getParamTypes()]
        if cls == "PinListParam":
            return [{"id": "api:pin:" + n, "label": n + " Pin"} for n in Autograph.PinParam.Type.__members__]
    except Exception:
        log("list: what can be added could not be read:" + NL + traceback.format_exc())
    return []


def _with_undo(fn, *args):
    """Call a Curve edit with its undo step where Autograph has the flag (2027.1), else
    without (2027.0, where these calls cannot be undone)."""
    try:
        return fn(*args, True)
    except TypeError:
        return fn(*args)


def assets_dir():
    """The folder of Autograph's built-in assets (2027.1), or "" when there is none."""
    path = os.path.normpath(os.path.join(QCoreApplication.applicationDirPath(), "..", "resources", "BuiltinAssets"))
    return path if os.path.isdir(path) else ""


def _same_file(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))



def refresh_stack(comp):
    """Make Autograph rebuild a composition's layer stack: an empty layer goes in at the bottom
    and comes out again, in the undo step the caller has open.

    Needed after a layer that is already in the composition was made an adjustment layer by the
    scripting API: until the stack changes, the whole composition renders black (Autograph
    2027.0.1; a change of time or of the layer's visibility does not help). The layer made here
    stays referenced, because the undo stack still holds it."""
    if comp is None:
        return
    tmp = Autograph.Layer2D()
    _stack_kept.append(tmp)
    comp.insertLayer(tmp, 0, True)
    comp.removeLayer(tmp, True)


class Backend(QObject):
    targetChanged = Signal()
    tabsChanged = Signal()
    overviewChanged = Signal()
    sectionsChanged = Signal()
    filterChanged = Signal()
    activeChanged = Signal()
    catalogChanged = Signal(str)
    message = Signal(str)
    nativeChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = RowModel(self)
        self._tree = RowModel(self)
        self._tree_hidden = set()      # target keys switched off with the chips
        self._tree_scan_ticks = 0
        self._made = []                 # Params made or removed here: kept referenced
        self._shape_add = None          # (top list, its entries before, own undo step, Timeline selection to restore) while an add menu entry runs
        self._tree_driven_sig = {}
        self._can_customize = False
        self._catalog = Catalog(self)
        self._catalog.changed.connect(self.catalogChanged)
        self._presets = ap_presets.shared()
        self._native_host = None    # the Inspector's QML items (ap_native.find_inspector)
        self._native_docks = []
        self._native_serial = 0
        self._native_scans = 0      # look-ups left after the targets changed
        self._native_at = 0.0
        self._targets = []          # selected Effects, primary first
        self._target_sig = None
        self._primary_name = ""
        self._tabs = []             # [{id, label}]
        self._active_tabs = ["position"]
        self._tab_memory = {}       # tab ids of a kind of object -> the tabs last shown of them
        self._tab_items = {}        # tab id -> [top-level Params of the primary]
        self._collapse = {}         # row key -> bool, user overrides
        self._rows_by_id = {}
        self._next_id = 1
        self._filter_text = ""
        self._filter_type = "all"
        self._show_overview = True
        self._show_properties = True
        self._overview = []
        self._title = ""
        self._count = 0
        self._active = True
        self._macro = False
        self._stack_comp = None     # the composition refresh_stack works on, when it is not the Timeline's
        self._code_heights = {}     # Param unique name -> height (px at 100 %) of its code editor, when resized
        self._mask_height = MASK_HEIGHT_DEFAULT     # of the mask box's list (px at 100 %), for every layer
        self._dep = {}              # id -> Param that another Param of the composition is linked to
        self._dep_new = {}          # the same, of the scan that is running
        self._dep_walk = None       # that scan: a generator over the composition's Params
        self._dep_comp = None
        self._secs = 0.0
        self._tl = None
        self._rebuild_wanted = False
        self._projsel = ProjectSelection()
        self._source = "timeline"   # timeline | project | composition: where the targets come from
        self._last_tl_sig = ()
        self._last_pj_sig = ()
        self._kind = ""
        self._icon = ""
        self._overview_ratio = 0.3
        self._reselect_ticks = 0    # >0: an edit of ours may have cleared the timeline selection
        self._focus = []            # breadcrumb below the primary target: [{effect, label, icon, kind}]
        self._focus_owner = ""      # unique name of the target the focus belongs to
        self._tag_sel = []          # modifiers selected in the Selection Overview (the last one is the focus)
        self._tag_base = None       # the selection a rectangle started from, while one is drawn
        self._sel_rows = []         # ids of the value rows selected by a click on their name (Main.qml selRows)
        self._saved_tabs = None     # the target's active tabs while a modifier is focused
        self._ptargets = []         # what the Properties show: the focused effect, or the targets
        self._tree_split = 170.0    # width of the tree's name column (unscaled pixels)
        self._label_split = 0.0     # width of the names in the Properties (unscaled pixels); 0: automatic
        self._read_lists = set()    # multi-dimensional Params whose modifier lists are safe to read
        self._remap = None          # layer shown in place of a selected generator / modifier
        self._sel_targets = []      # the selection as it was read, before that replacement
        self._clip = None           # "Copy" of the value menu: {vals, editor, param, dim}
        self._tl_menu = None        # components/OlNativeMenu.qml, made on first use (_timeline_menu)
        self._tl_menu_comp = None
        self._tl_menu_failed = False
        self._tl_item = None        # the Timeline's QML item the bridge works on
        self._defaults = {}         # (effect kind, Param path) -> default values, or None
        self._nested = {}           # nested tab bar key -> ids of its active tabs
        self._focus_count = 0       # how many modifiers the Properties edit at once (focusCount)
        self._key_paint = None      # state a drag over the keyframe buttons gives (None: no drag)
        self._key_paint_own = False  # keyPaintBegin opened the undo step, so keyPaintEnd closes it
        self._bound_item = None     # replace mode: the Inspector's content item this panel sits in (bind_native)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties for QML

    def _get_model(self):
        return self._model

    model = Property(QObject, _get_model, constant=True)

    targetName = Property(str, lambda self: self._title, notify=targetChanged)
    targetCount = Property(int, lambda self: self._count, notify=targetChanged)
    # how many selected modifiers the Properties edit at once (0 when a layer is shown)
    focusCount = Property(int, lambda self: self._focus_count, notify=targetChanged)
    targetKind = Property(str, lambda self: self._kind, notify=targetChanged)
    targetIcon = Property(str, lambda self: self._icon, notify=targetChanged)

    def _set_overview_ratio(self, v):
        v = max(0.05, min(0.9, float(v)))
        if abs(v - self._overview_ratio) > 1e-4:
            self._overview_ratio = v
            self.sectionsChanged.emit()

    # Share of the panel's height given to the Selection Overview (the divider's position).
    overviewRatio = Property(float, lambda self: self._overview_ratio, _set_overview_ratio, notify=sectionsChanged)
    tabs = Property("QVariantList", lambda self: [dict(t, active=t["id"] in self._active_tabs) for t in self._tabs],
                    notify=tabsChanged)
    overview = Property("QVariantList", lambda self: self._overview, notify=overviewChanged)

    def _set_show_overview(self, v):
        if bool(v) != self._show_overview:
            self._show_overview = bool(v)
            self.sectionsChanged.emit()

    def _set_show_properties(self, v):
        if bool(v) != self._show_properties:
            self._show_properties = bool(v)
            self.sectionsChanged.emit()

    def _set_tree_split(self, v):
        v = max(60.0, min(2000.0, float(v)))
        if abs(v - self._tree_split) > 0.01:
            self._tree_split = v
            self.sectionsChanged.emit()

    # Width of the layer tree's name column (the vertical divider), in unscaled pixels.
    treeSplit = Property(float, lambda self: self._tree_split, _set_tree_split, notify=sectionsChanged)

    def _set_label_split(self, v):
        v = float(v)
        v = 0.0 if v <= 0 else max(60.0, min(2000.0, v))
        if abs(v - self._label_split) > 0.01:
            self._label_split = v
            self.sectionsChanged.emit()

    # Width of the names in the Properties, in unscaled pixels; 0: automatic (a share of the
    # panel's width).
    labelSplit = Property(float, lambda self: self._label_split, _set_label_split, notify=sectionsChanged)

    def _get_crumbs(self):
        out = [{"label": self._title, "icon": ""}]
        out.extend({"label": f["label"], "icon": f["icon"]} for f in self._focus)
        return out

    # The path shown above the tabs: the target, then the generator / modifier opened inside it.
    crumbs = Property("QVariantList", _get_crumbs, notify=targetChanged)
    focused = Property(bool, lambda self: bool(self._focus), notify=targetChanged)
    # The Inspector's own items, for rows drawn with Autograph's editors (NativeParam.qml).
    nativeHost = Property(QObject, lambda self: self._native_host if ap_native.alive(self._native_host) else None, notify=nativeChanged)
    nativeDocks = Property("QVariantList", lambda self: [d for d in self._native_docks if ap_native.alive(d)], notify=nativeChanged)
    nativeSerial = Property(int, lambda self: self._native_serial, notify=nativeChanged)
    targetUnique = Property(str, lambda self: self._target_unique(), notify=targetChanged)

    def _target_unique(self):
        try:
            return self._targets[0].getUniqueName() if self._targets else ""
        except Exception:
            return ""

    def bind_native(self, item, label_of):
        """Replace mode: this panel sits inside the Inspector whose content item is `item`.
        Autograph's own editors shown in the panel are then taken from that Inspector."""
        self._bound_item = item

    @Slot(int)
    def editInInspector(self, rid):
        """The button of a value this panel has no editor for: select the value in the
        Timeline, which makes Autograph's Inspector show it, and, when this panel sits inside
        the Inspector (replace mode), flip that panel to Autograph's own view, where the value
        can be edited at once. The "4D" button of the panel brings this panel back."""
        row = self._rows_by_id.get(rid)
        if row is None or not row.params or not _alive(row.params[0]):
            return
        p = row.params[0]
        sd = row.static.get("subDim")

        def run():
            if self._tl is None:
                return
            trow = self._tl.getRow(p, sd if sd is not None else 0)
            if trow is not None:
                self._tl.revealItem(trow)
                self._tl.setSelectedRows([trow])

        def flip():
            takeover = sys.modules.get("ap_takeover")     # only loaded by init.py, never from here
            hub = takeover.hub() if takeover is not None else None
            if hub is not None:
                hub.show_classic(self)
        self._guard("edit in the Inspector", run)
        self._guard("edit in the Inspector: to Autograph's view", flip)

    def _native_scan(self):
        """Look the Inspector's items up again (they are rebuilt when its selection changes)."""
        if ap_native.alive(self._bound_item):
            # replace mode: the Inspector this panel sits in, and only its docks
            host, docks = ap_native.find_inspector(ap_native.items_below(self._bound_item))
        else:
            host, docks = ap_native.find_inspector()
        if (host is None) != (self._native_host is None):
            self._rebuild_wanted = True     # rows are built differently with the Inspector there
        self._native_host, self._native_docks = host, docks
        self._native_serial += 1
        self.nativeChanged.emit()

    def _native_tick(self):
        """Run the next pending Inspector look-up when its time has come (one every 0.6 s,
        _native_scans times)."""
        if self._native_scans > 0 and time.monotonic() >= self._native_at:
            self._native_scans -= 1
            self._native_at = time.monotonic() + 0.6
            self._guard("native scan", self._native_scan)

    def _native_steps(self, parent, p):
        """Steps from the primary target to Param p in the Inspector's node tree (see
        NativeParam.qml), or None when the way is not known. ``parent`` is p's parent row."""
        try:
            if not self._targets or not isinstance(self._targets[0], Autograph.LayerBase):
                return None
            steps = [p.getUniqueName()]
            a = parent
            while a is not None:
                if a.kind == "effect" and a.effects:
                    owner = self._rows_by_id.get(a.static.get("owner"))
                    e = a.effects[0]
                    if owner is None or not owner.params:
                        return None
                    steps[0:0] = [owner.params[0].getUniqueName(), "@%s|%s" % (e.getUniqueName(), e.getDisplayName())]
                a = a.parent
            prefix = []
            for f in self._focus:
                if not f.get("owner"):
                    return None
                e = f["effect"]
                prefix += [f["owner"], "@%s|%s" % (e.getUniqueName(), e.getDisplayName())]
            return prefix + steps
        except Exception:
            return None

    def _shape_steps(self, parent, p):
        """As _native_steps, for an entry of a Shapes generator: the folders above it are steps
        too (the Inspector's node of a list entry is only found through its list)."""
        try:
            if not self._targets or not isinstance(self._targets[0], Autograph.LayerBase):
                return None
            steps = [p.getUniqueName()]
            a = parent
            while a is not None:
                if a.kind == "group" and a.static.get("shapeKind") and a.params:
                    steps.insert(0, a.params[0].getUniqueName())
                elif a.kind == "effect" and a.effects:
                    owner = self._rows_by_id.get(a.static.get("owner"))
                    e = a.effects[0]
                    if owner is None or not owner.params:
                        return None
                    steps[0:0] = [owner.params[0].getUniqueName(), "@%s|%s" % (e.getUniqueName(), e.getDisplayName())]
                a = a.parent
            prefix = []
            for f in self._focus:
                if not f.get("owner"):
                    return None
                e = f["effect"]
                prefix += [f["owner"], "@%s|%s" % (e.getUniqueName(), e.getDisplayName())]
            return prefix + steps
        except Exception:
            return None

    # Whether the star button has something to save: a layer, a generator or a modifier.
    canPreset = Property(bool, lambda self: bool(self._preset_key()), notify=targetChanged)

    showOverview = Property(bool, lambda self: self._show_overview, _set_show_overview, notify=sectionsChanged)
    showProperties = Property(bool, lambda self: self._show_properties, _set_show_properties, notify=sectionsChanged)

    def _set_filter_text(self, v):
        v = str(v or "")
        if v != self._filter_text:
            self._filter_text = v
            self.filterChanged.emit()
            self._apply_visibility(refresh_all=self._filter_type != "all")

    def _set_filter_type(self, v):
        v = str(v or "all")
        if v != self._filter_type:
            self._filter_type = v
            self.filterChanged.emit()
            self._apply_visibility(refresh_all=True)

    filterText = Property(str, lambda self: self._filter_text, _set_filter_text, notify=filterChanged)
    filterType = Property(str, lambda self: self._filter_type, _set_filter_type, notify=filterChanged)

    def _set_active(self, v):
        if bool(v) != self._active:
            self._active = bool(v)
            self.activeChanged.emit()
            if self._active:
                self._poll()

    # QML sets this to the panel's visibility, so a hidden panel costs nothing.
    active = Property(bool, lambda self: self._active, _set_active, notify=activeChanged)

    # ------------------------------------------------------------------ workspace state

    def save_state(self):
        """What the workspace keeps: which sections show, where the dividers sit, the chosen
        tabs (the layer's own while an effect is focused)."""
        return {"showOverview": self._show_overview, "showProperties": self._show_properties,
                "activeTabs": list(self._saved_tabs if self._saved_tabs is not None else self._active_tabs),
                "overviewRatio": self._overview_ratio, "treeSplit": self._tree_split,
                "labelSplit": self._label_split,
                "codeHeights": dict(self._code_heights), "maskHeight": self._mask_height}

    def load_state(self, data):
        """Take back what the workspace kept: which sections show, where the dividers sit, the
        chosen tabs."""
        data = data or {}
        self._show_overview = bool(data.get("showOverview", True))
        self._show_properties = bool(data.get("showProperties", True))
        try:
            self._overview_ratio = max(0.05, min(0.9, float(data.get("overviewRatio", 0.3))))
        except (TypeError, ValueError):
            self._overview_ratio = 0.3
        try:
            self._tree_split = max(60.0, min(2000.0, float(data.get("treeSplit", 170.0))))
        except (TypeError, ValueError):
            self._tree_split = 170.0
        try:
            v = float(data.get("labelSplit", 0.0))
            self._label_split = 0.0 if v <= 0 else max(60.0, min(2000.0, v))
        except (TypeError, ValueError):
            self._label_split = 0.0
        heights = data.get("codeHeights")
        if isinstance(heights, dict):
            self._code_heights = {}
            for k, v in heights.items():
                try:
                    self._code_heights[str(k)] = max(CODE_HEIGHT_MIN, min(CODE_HEIGHT_MAX, float(v)))
                except (TypeError, ValueError):
                    pass
        try:
            self._mask_height = max(MASK_HEIGHT_MIN, min(MASK_HEIGHT_MAX, float(data.get("maskHeight", MASK_HEIGHT_DEFAULT))))
        except (TypeError, ValueError):
            self._mask_height = MASK_HEIGHT_DEFAULT
        tabs = data.get("activeTabs")
        if isinstance(tabs, list) and tabs:
            self._active_tabs = [str(t) for t in tabs]
        self.sectionsChanged.emit()
        self._rebuild_wanted = True

    # ------------------------------------------------------------------ project state

    def save_project(self):
        """What the project file keeps: ap_parent's per-composition state (tree places, Reset
        Parent, Inherit Dimension, unlinked layers). The Outliner saves the same, so it is kept
        whichever of the two panels is open."""
        return ap_parent.save()

    def load_project(self, data):
        ap_parent.load(data)

    # ------------------------------------------------------------------ lifetime

    def release_handles(self):
        """Drop every Autograph handle. Called when the project closes, so nothing here outlives it."""
        self._end_macro()
        DRAGGED.update(time=0.0, layers=[], comp=None)      # a drag's note holds layers of this project
        self._tl = None
        self._projsel.release()
        self._last_tl_sig = ()
        self._last_pj_sig = ()
        self._source = "timeline"
        self._targets = []
        self._ptargets = []
        self._remap = None
        self._sel_targets = []
        self._clip = None
        self._shape_add = None
        ap_masks.release()
        self._tag_base = None
        self._sel_rows = []
        self._key_paint, self._key_paint_own = None, False     # its undo step was closed above
        self._native_host, self._native_docks = None, []
        self._native_scans = 0
        self._tl_item = None
        if self._tl_menu is not None:
            try:
                self._tl_menu.setProperty("timelineItem", None)
                self._tl_menu.setParentItem(None)
            except Exception:
                pass
        self._clear_focus()
        self._target_sig = None
        self._tab_items = {}
        self._tabs = []
        self._rows_by_id = {}
        self._overview = []
        self._title = ""
        self._count = 0
        self._model.reset([])
        self._tree.reset([])
        self._tree_driven_sig = {}
        self.tabsChanged.emit()
        self.overviewChanged.emit()
        self.targetChanged.emit()

    def shutdown(self):
        """Autograph is quitting: stop the timers before the handles go away."""
        self._timer.stop()
        self._catalog.stop()
        self.release_handles()
        self._tl_menu = None
        self._tl_menu_comp = None

    # ------------------------------------------------------------------ polling

    def _guard(self, what, fn, *args):
        """Call fn(*args); on an exception, log the traceback under ``what`` and return None."""
        try:
            return fn(*args)
        except Exception:
            log("%s failed:\n%s" % (what, traceback.format_exc()))
            return None

    def _timeline(self, project):
        """The Timeline panel to follow: the one used last, else any."""
        try:
            tl = project.getLastFocusedTimelinePanel()
            if tl is not None:
                return tl
            for p in project.getPanels():
                if isinstance(p, Autograph.TimelinePanel):
                    return p
        except Exception:
            pass
        return None

    def _poll(self):
        if not self._active:
            return
        self._guard("poll", self._poll_impl)

    def _poll_impl(self):
        """One tick of the timer, and the heart of the panel. It decides what the panel shows:
        the layers selected in the Timeline, else the items selected in the Project panel
        (whichever selection changed last wins), else the composition that is open. A generator
        or modifier selected on its own is shown inside its layer. When the targets changed, or
        something asked for a rebuild, every row is built anew; otherwise only the rows' values
        are read again."""
        project = Autograph.app.getActiveProject()
        if project is not None and not project.isClosingProject() and project.loadingSerialization:
            # Also true for a moment after a paste in the Timeline (seen after
            # applyClipboardToSelection). Wait; do not drop everything as for a closing project.
            return
        if project is None or project.isClosingProject():
            if self._target_sig != ():
                self._set_targets([])
            return
        if ap_parent.busy():
            return      # a staged 2D / 3D switch is running (ap_parent.busy says why)
        if ap_icons.load():
            self._rebuild_wanted = True     # rows drawn before the list was read get their icons
        self._native_tick()
        tl = self._timeline(project)
        self._tl = tl
        if tl is not None:
            # parent links around 2D / 3D switches, and Inherit Dimension
            self._guard("dimensions", ap_parent.sync_dimensions, tl.activeComposition)
            self._guard("dependents", self._dependents_tick, tl.activeComposition)
        targets = []
        if tl is not None:
            try:
                self._secs = tl.timecodeToSeconds(tl.currentTime)
            except Exception:
                self._secs = 0.0
            seen = set()
            for row in tl.getSelectedRows():
                eff, par = row.model
                if eff is None and par is not None:
                    eff = _owning_effect(par)
                if eff is None or not _alive(eff):
                    continue
                key = (_cls(eff), eff.getUniqueName())
                if key not in seen:
                    seen.add(key)
                    targets.append(eff)
        # The Project panel is the second place a selection can come from (compositions,
        # footage). Whichever selection changed last is the one shown, as in the Inspector.
        proj_targets = self._project_targets(project)
        tl_sig = tuple((_cls(t), t.getUniqueName()) for t in targets)
        pj_sig = tuple((_cls(t), t.getUniqueName()) for t in proj_targets)
        if pj_sig != self._last_pj_sig:
            self._last_pj_sig = pj_sig
            if pj_sig:
                self._source = "project"
        if tl_sig != self._last_tl_sig:
            self._last_tl_sig = tl_sig
            if tl_sig:
                self._source = "timeline"
        if self._source == "project" and proj_targets and self._reselect_ticks <= 0:
            targets = proj_targets
        elif targets or self._reselect_ticks > 0:
            self._source = "timeline"
        elif proj_targets:
            self._source = "project"
            targets = proj_targets
        else:
            # Nothing selected anywhere: show the composition the timeline has open.
            self._source = "composition"
            try:
                comp = tl.activeComposition if tl is not None else None
            except Exception:
                comp = None
            if comp is not None and _alive(comp):
                targets = [comp]
        if self._reselect_ticks > 0:
            # Adding or removing a generator / modifier rebuilds timeline rows, which can drop the
            # selection. Put it back so the panel keeps showing what the user is working on.
            self._reselect_ticks -= 1
            sel = self._sel_targets or self._targets
            if not targets and tl is not None and sel and all(_alive(t) for t in sel):
                try:
                    tl.setSelectedRows([tl.getRow(t) for t in sel])
                    targets = list(sel)
                    self._rebuild_wanted = True
                    log("restored the timeline selection after an edit")
                except Exception:
                    log("could not restore the selection:\n" + traceback.format_exc())
            if targets:
                self._reselect_ticks = 0
        sig = (self._source,) + tuple((_cls(t), t.getUniqueName()) for t in targets)
        # A generator or modifier selected on its own (a click on the source in the Inspector, a
        # modifier row in the timeline) is shown inside its layer: the layer becomes the target
        # and the effect the focus, so the breadcrumb leads back to the layer.
        raw = targets
        pending = None
        if sig != self._target_sig:
            self._remap = None
            if (len(targets) == 1 and self._source == "timeline"
                    and not isinstance(targets[0], (Autograph.LayerBase, Autograph.Composition))):
                found = self._guard("find owner", self._find_owner, targets[0])
                if found:
                    self._remap, pending = found
        if self._remap is not None:
            if len(targets) == 1 and _alive(self._remap):
                targets = [self._remap]
            else:
                self._remap = None
        if sig != self._target_sig:
            self._sel_targets = list(raw)
            if pending:
                self._clear_focus()
                self._remember_tabs()
                self._saved_tabs = list(self._active_tabs)
                self._focus = pending
                self._focus_owner = targets[0].getUniqueName()
                self._primary_name = self._focus_owner
                self._active_tabs = []
            self._set_targets(targets, sig)
        elif (self._rebuild_wanted or any(not _alive(t) for t in self._targets)
              or any(not _alive(f["effect"]) for f in self._focus)):
            self._set_targets(targets, sig)
        else:
            self._refresh_states()
            self._refresh_overview()
            if self._rebuild_wanted:
                self._set_targets(targets, sig)

    # ------------------------------------------------------------------ targets and rows

    def _project_targets(self, project):
        """The effects of the items selected in the Project panel (compositions, footage)."""
        out = []
        try:
            for path in self._projsel.paths():
                item = resolve_item(project, path)
                eff = item.getMainEffectInstance() if item is not None else None
                if eff is not None and _alive(eff):
                    out.append(eff)
        except Exception:
            log("project selection failed:\n" + traceback.format_exc())
        return out

    def _describe_target(self):
        """Kind label and icon for the name row."""
        primary = self._targets[0] if self._targets else None
        icons = APP_ICONS
        if primary is None:
            return "", ""
        if self._focus:
            f = self._focus[-1]
            return f["kind"], f["icon"] or icons + ("Params/Generators_Button" if f["kind"] == "Generator"
                                                    else "Params/Modifiers_Button")
        if isinstance(primary, Autograph.Composition):
            return ("Composition" if self._source != "composition" else "Active composition"), icons + "Medias_Types/Composition"
        if isinstance(primary, Autograph.Layer2D):
            icon = icons + "Generators/Null"
            try:
                gen = primary.param("source").getGeneratorEffect(0)
                if gen is not None:
                    icon = _eff_icon("gen", gen) or icons + "Layer/Layer_2D"
            except Exception:
                pass
            return "Layer", icon
        if isinstance(primary, Autograph.CameraLayer):
            return "Camera", icons + "Medias_Types/Camera"
        if isinstance(primary, Autograph.LightLayer):
            return "Light", icons + "Medias_Types/Light_3D"
        if isinstance(primary, Autograph.LayerBase):
            return "3D layer", icons + "Layer/Layer_3D"
        return "Effect", (_eff_icon("mod", primary) or _eff_icon("gen", primary))

    def _structural_edit(self):
        """Call after an edit that changes the Param tree."""
        self._rebuild_wanted = True
        self._reselect_ticks = 8 if self._source == "timeline" else 0

    def _set_targets(self, targets, sig=()):
        """Show these objects: remember them, work out what the Properties show (the targets, or
        the generator / modifier opened in the breadcrumb), then build the tabs, the rows and
        the layer tree from scratch."""
        self._end_macro()
        self._rebuild_wanted = False
        # Keep the user's primary pick when it is still part of the selection.
        if self._primary_name:
            for i, t in enumerate(targets):
                if t.getUniqueName() == self._primary_name:
                    targets.insert(0, targets.pop(i))
                    break
        self._targets = targets
        if self._focus and (not targets or targets[0].getUniqueName() != self._focus_owner
                            or any(not _alive(f["effect"]) for f in self._focus)):
            self._clear_focus()
        if self._focus:
            shown = self._focus[-1]["effect"]
            self._tag_sel = self._guard("selected tags", self._present_tags) or []
            key = self._preset_key(shown)
            # Selected modifiers of the same kind are edited together with the one shown.
            self._ptargets = [shown] + [e for e in self._tag_sel
                                        if e is not shown and key and self._preset_key(e) == key]
        else:
            self._ptargets = targets
        self._target_sig = tuple(sig)
        self._count = len(targets)
        self._focus_count = len(self._ptargets) if self._focus else 0
        self._title = targets[0].getDisplayName() if targets else ""
        self._kind, self._icon = self._guard("describe target", self._describe_target) or ("", "")
        # the Inspector follows the selection a moment later: look its items up a few times
        self._native_scans = 4
        self._native_at = time.monotonic() + 0.25
        self._build_tabs()
        self._build_rows()
        self._refresh_overview(force=True)
        self.targetChanged.emit()
        self.tagSelChanged.emit()

    def _remember_tabs(self):
        """Note which of the present tabs are shown, under the tabs' ids: the next object with
        the same tabs starts with them."""
        old = tuple(t["id"] for t in self._tabs)
        kept = [t for t in self._active_tabs if t in old]
        if kept:
            self._tab_memory[old] = kept

    def _build_tabs(self):
        """The tabs of the Properties. Autograph groups an object's Params into "forms". A 2D
        layer has one long form, so its Params are sorted into tabs like the Inspector's by the
        tables in ap_hints; any other object gets one tab per form, and an effect may get the
        tabs ap_hints defines for it."""
        # What was shown of the tabs that are being left is remembered for the next object with
        # the same tabs (a layer selected again after a composition or a camera was shown).
        self._remember_tabs()
        self._tab_items = {}
        tabs = []
        primary = self._ptargets[0] if self._ptargets else None
        self._can_customize = bool(primary is not None and self._guard("supportsCustomParams", primary.supportsCustomParams))
        if primary is not None:
            forms = self._guard("getForms", primary.getForms) or []
            if isinstance(primary, Autograph.Layer2D):
                top = []
                for form in forms:
                    top.extend(_children(form))
                claimed = set()
                for tab_id, label, names in hints.LAYER2D_TABS:
                    if names is None:
                        items = [p for p in top if p.getUniqueName() not in claimed]
                    else:
                        items = [p for p in top if p.getUniqueName() in names]
                        claimed.update(names)
                    tabs.append({"id": tab_id, "label": label, "custom": False})
                    self._tab_items[tab_id] = items
            else:
                for tab_id, label, items, whole in self._effect_tabs(primary):
                    tabs.append({"id": tab_id, "label": label,
                                 "custom": whole and tab_id[5:] not in Backend.BUILTIN_FORMS})
                    self._tab_items[tab_id] = items
        ids = [t["id"] for t in tabs]
        if tabs and not any(t in ids for t in self._active_tabs):
            self._active_tabs = (list(self._tab_memory.get(tuple(ids)) or [])
                                 or ["position" if "position" in ids else ids[0]])
        self._tabs = tabs
        self.tabsChanged.emit()

    def _effect_tabs(self, eff):
        """Tabs of an Effect that is not a 2D layer: [(tab id, label, [Params], whole form)].
        One per form, except that ap_hints splits the main form of a generator / modifier /
        media file (effect_tabs) and of a layer (layer_tabs: base settings, Transform, Time...)."""
        out = []
        is_layer = isinstance(eff, Autograph.LayerBase)
        splittable = not isinstance(eff, (Autograph.LayerBase, Autograph.Composition))
        for i, form in enumerate(self._guard("getForms", eff.getForms) or []):
            fname = form.getUniqueName()
            kids = _children(form)
            spec = None
            if i == 0 and splittable:
                spec = hints.effect_tabs([k.getUniqueName() for k in kids])
            elif i == 0 and is_layer:
                spec = hints.layer_tabs([k.getUniqueName() for k in kids],
                                        [k.getUniqueName() for k in kids if _cls(k) in TRANSFORM_CLASSES])
            if spec:
                for tid, tlabel, names in spec:
                    out.append(("form:%s/%s" % (fname, tid), tlabel,
                                [k for k in kids if k.getUniqueName() in names], False))
                continue
            label = form.getDisplayName() or "General"
            if " " not in label:   # some built-in tabs only carry an internal name
                label = hints.humanize(label)
                if label.endswith(" Form"):
                    label = label[:-5]
            out.append(("form:" + fname, label, kids, True))
        if splittable and out:
            # A Shapes generator keeps its list of shapes (and a few switches) outside its
            # form: the Inspector draws them itself. They go first on its first tab.
            try:
                content = eff.param("content")
                if content is not None and _cls(content) == "ShapeGroupParam":
                    seen = {k.getUniqueName() for t in out for k in t[2]} | {"content", "enabled"}
                    rest = [c for c in eff.getParams()
                            if c.getUniqueName() not in seen and _cls(c) not in ("FormParam", "FormGroupParam")]
                    out[0] = (out[0][0], out[0][1], [content] + list(out[0][2]) + rest, out[0][3])
            except Exception:
                log("shape list of %s not read:%s%s" % (_cls(eff), NL, traceback.format_exc()))
        return out

    def _new_row(self, rows, kind, depth, parent, key, static):
        """Make a row, give it the next id and register it, so that the slots QML calls can find
        it by that id."""
        rid = self._next_id
        self._next_id += 1
        static = dict(static)
        static.update({"id": rid, "kind": kind, "depth": depth})
        row = Row(rid, kind, depth, parent, key, static)
        rows.append(row)
        self._rows_by_id[rid] = row
        return row

    def _build_rows(self):
        """Build the rows of the Properties: for each active tab a heading and the Params of
        that tab."""
        self._rows_by_id = {}
        rows = []
        primary = self._ptargets[0] if self._ptargets else None
        if primary is not None:
            is_layer2d = isinstance(primary, Autograph.Layer2D)
            enable3d = False
            if is_layer2d:
                p3 = _child(primary, "enable3D")
                try:
                    enable3d = bool(p3.getValues(INV)[0]) if p3 is not None else False
                except Exception:
                    enable3d = False
            for tab in self._tabs:
                if tab["id"] not in self._active_tabs:
                    continue
                custom = bool(tab.get("custom")) and self._can_customize
                section = self._new_row(rows, "section", 0, None, "tab:" + tab["id"], {
                    "label": tab["label"], "customTab": tab["id"] if custom else ""})
                items = []
                for p in self._tab_items.get(tab["id"], []):
                    name = p.getUniqueName()
                    if is_layer2d and ((name == "transform" and enable3d) or (name == "transform3D" and not enable3d)):
                        continue
                    items.append(p)

                def added(first, rows=rows, custom=custom, tab=tab):
                    if custom and len(rows) > first:
                        rows[first].static["customTab"] = tab["id"]
                if is_layer2d and tab["id"] == "mask":
                    self._add_mask_box(rows, primary, section)
                self._add_params(rows, items, 0, section, (), tab["id"], "", 0, added)
                if is_layer2d and tab["id"] == "position":
                    self._add_parenting(rows, primary, section)
        for row in rows:
            row.collapsed = self._collapse.get(row.key, row.static.get("defaultCollapsed", False))
            row.static["collapsed"] = row.collapsed
        self._model.reset(rows)
        self._apply_visibility(refresh_all=True)
        self._guard("build tree", self._build_tree)

    def _add_parenting(self, rows, layer, section):
        """The Parenting group of the Position tab: Inherit Dimension, the 2D / 3D switch, Reset
        Parent and New Parent. Inherit Dimension, Reset
        Parent and New Parent have no Param: they go through ap_parent. The 2D / 3D switch
        does too (ap_parent.switch_dimension), because some orders of switches crash Autograph."""
        p3 = _child(layer, "enable3D")
        if p3 is None:
            return
        group = self._new_row(rows, "group", 0, section, "position/parenting", {"label": "Parenting"})
        if layer.param("transform") is not None:
            self._new_row(rows, "value", 1, group, "position/parenting/inherit", {
                "label": "Inherit Dimension", "editor": "bool", "nd": 1, "parentCtl": "inherit",
                "canKey": False, "canGen": False, "canMod": False, "canDim": False})
        row = self._new_row(rows, "value", 1, group, "position/parenting/dimension", {
            "label": "Dimension", "editor": "seg", "nd": 1, "options": [
                {"label": "2D", "value": False}, {"label": "3D", "value": True}],
            "canKey": False, "canGen": False, "canMod": False, "canDim": False, "structural": True})
        row.params = [_child(t, "enable3D") for t in self._targets]
        if layer.param("transform") is None:
            return
        self._new_row(rows, "value", 1, group, "position/parenting/reset", {
            "label": "Reset Parent", "editor": "bool", "nd": 1, "parentCtl": "reset",
            "canKey": False, "canGen": False, "canMod": False, "canDim": False})
        self._new_row(rows, "value", 1, group, "position/parenting/new", {
            "label": "New Parent", "editor": "layerRef", "nd": 1, "parentCtl": "new",
            "canKey": False, "canGen": False, "canMod": False, "canDim": False})

    # ------------------------------------------------------------------ parenting (Reset / New Parent)
    # A layer's place in the tree (the Outliner) and the layer it really follows are kept apart by
    # ap_parent: Reset Parent makes it follow none, New Parent another one; it stays where it was
    # put in the tree. Both keep the layer where it is on screen.

    def _parent_layers(self):
        """The targets that can have a parent: layers with a transform."""
        return [t for t in self._targets if isinstance(t, Autograph.LayerBase) and _alive(t) and t.param("transform") is not None]

    def _parent_state(self, row):
        """State of the Inherit Dimension / Reset Parent / New Parent rows, for every target layer."""
        comp = self._layers_comp()
        layers = self._parent_layers()
        if comp is None or not layers:
            return {"vals": [False], "stored": [False], "text": "", "tree": "", "on": False}
        if row.static.get("parentCtl") == "inherit":
            ons = [ap_parent.inherits(comp, x) for x in layers]
            return {"vals": [ons[0]], "stored": [ons[0]], "mixed": any(o != ons[0] for o in ons)}
        info = []
        for layer in layers:
            real = ap_parent.parent_layer(layer)
            tree = ap_parent.tree_parent_name(comp, layer, real)
            tl = comp.getLayerByUniqueName(tree) if tree else None
            info.append((ap_parent.is_reset(comp, layer),
                         real.getDisplayName() if real is not None else "",
                         tl.getDisplayName() if tl is not None else ""))
        on, text, tree = info[0]
        mixed = any(x != info[0] for x in info[1:])
        return {"vals": [on], "stored": [on], "mixed": mixed, "on": on,
                "text": text if on else "", "tree": tree}

    def _parent_edit(self, what, fn):
        """Run fn(comp, layer) for every target layer, as one undo step; says which refused."""
        comp = self._layers_comp()
        layers = self._parent_layers()
        if comp is None or not layers:
            return
        refused = []
        own = self._begin_macro(what)
        try:
            for layer in layers:
                try:
                    if not fn(comp, layer):
                        refused.append("%s: a layer cannot follow itself or one of the layers that follow it" % layer.getDisplayName())
                except Exception:
                    log("%s failed:%s%s" % (what, NL, traceback.format_exc()))
                    refused.append(layer.getDisplayName())
        finally:
            if own:
                self._end_macro()
        if refused:
            self.message.emit("%s: not possible. %s." % (what, "; ".join(refused)))
        for r in self._model.rows:
            if r.static.get("parentCtl"):
                self._refresh_one(r)
        self._structural_edit()

    def _set_reset_parent(self, on):
        self._parent_edit("Reset Parent", lambda comp, layer: ap_parent.set_reset(comp, layer, bool(on)))

    def _set_inherit(self, on):
        """Inherit Dimension: the layer takes the 2D / 3D of the layer it follows (applied by
        ap_parent.sync_dimensions on the next polls)."""
        self._parent_edit("Inherit Dimension", lambda comp, layer: ap_parent.set_inherit(comp, layer, bool(on)) or True)

    def _switch_dimension(self, layers, on):
        """The 2D / 3D switches of this panel: through ap_parent.switch_dimension, which takes
        the parent links along and keeps to the orders that do not crash Autograph."""
        comp = self._layers_comp()
        for layer in layers:
            if not _alive(layer) or layer.param("enable3D") is None:
                continue
            if comp is not None:
                ap_parent.switch_dimension(comp, layer, bool(on))
            else:
                layer.param("enable3D").setValue(bool(on), INV, 0, True)

    @Slot(int, result="QVariantList")
    def parentCandidates(self, rid):
        """The layers that a New Parent can be, for the layer list popup: [{id, name: "003 |
        Grid", color, order}], top first, without the targets; the first entry is "None" (with
        an icon)."""
        row = self._rows_by_id.get(rid)
        link = row is not None and bool(row.static.get("linkCtl"))
        out = [{"id": "", "name": "None" if link else "None (follow no layer)", "color": "", "icon": APP_ICONS + "Params/Link_OFF"}]

        def run():
            comp = self._layers_comp()
            if comp is None:
                return
            own = set() if link else {t.getUniqueName() for t in self._parent_layers()}
            layers = list(comp.getLayers())
            for layer in layers:
                u = layer.getUniqueName()
                if not u or u in own:
                    continue
                if link:
                    if not row.params or not _alive(row.params[0]) or not row.params[0].canSetGeneratorEffect(layer, 0):
                        continue
                elif layer.param("transform") is None:
                    continue
                color = "#808080"
                try:
                    c = layer.param("uiColor").getValues(INV)
                    color = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v * 255)))) for v in c[:3])
                except Exception:
                    pass
                number = len(layers) - layer.getIndexInComposition()
                out.append({"id": u, "name": "%03d  |  %s" % (number, layer.getDisplayName()), "color": color, "order": number})
            out[1:] = sorted(out[1:], key=lambda e: e["order"])
        self._guard("parentCandidates", run)
        return out

    @Slot(int, str)
    def setNewParent(self, rid, layer_id):
        """New Parent chosen in the layer list ("": none): the targets follow that layer and keep
        their place in the tree."""
        comp = self._layers_comp()
        parent = comp.getLayerByUniqueName(layer_id) if (comp is not None and layer_id) else None
        if layer_id and parent is None:
            return
        row = self._rows_by_id.get(rid)
        if row is not None and row.static.get("linkCtl"):
            self._set_link(row, parent)
            return
        self._parent_edit("New Parent", lambda comp, layer: ap_parent.set_new_parent(comp, layer, parent))

    @Slot(int)
    def dropNewParent(self, rid):
        """A layer dragged from the Timeline or the Outliner onto the New Parent field."""
        layer = self._dropped_layer()
        row = self._rows_by_id.get(rid)
        if row is not None and row.static.get("linkCtl"):
            if layer is None:
                self.message.emit("Select the layer in the Timeline or the Outliner, then drag it here.")
            else:
                self._set_link(row, layer)
            return
        if layer is None:
            self.message.emit("Select the layer to follow in the Timeline or the Outliner, then drag it here.")
            return
        self._parent_edit("New Parent", lambda comp, child: ap_parent.set_new_parent(comp, child, layer))

    # ---- links to a layer, code editors, lists

    def _is_link(self, p):
        """True for a Param that takes a layer as its value (Autograph's LinkParam). The
        scripting API has no class for it, and offering it a layer is not enough of a test: a
        list of user parameters says yes to that as well. So the Param must also be named as a
        link ("...Link", "link0") or labelled as a layer ("Layer", "Before Layer Reference",
        "Layer/Path/Transform A")."""
        try:
            p.getLinkedLayer()      # 2027.1: a Param that is no link raises TypeError
            return True
        except TypeError:
            return False
        except AttributeError:
            pass                    # 2027.0: no such call, so by name and by asking
        try:
            if "link" not in p.getUniqueName().lower() and "layer" not in (p.getDisplayName() or "").lower():
                return False
            # not one of the targets: a layer cannot be linked to itself. With no other layer
            # in the composition, a layer made for the question (kept referenced) stands in.
            own = {t.getUniqueName() for t in self._targets if isinstance(t, Autograph.LayerBase) and _alive(t)}
            comp = self._layers_comp()
            layer = next((x for x in (comp.getLayers() if comp is not None else ()) if x.getUniqueName() not in own), None)
            if layer is None:
                if not _link_probe:
                    _link_probe.append(Autograph.Layer2D())
                layer = _link_probe[0]
            return bool(p.canSetGeneratorEffect(layer, 0))
        except Exception:
            return False

    def _link_state(self, row):
        """What a layer-link field shows: the linked layer as the layer lists write it
        ("003  |  Grid"), "" for none; with several targets, whether they differ."""
        names = []
        for p in row.params:
            if not _alive(p):
                continue
            text = ""
            try:
                g = p.getLinkedLayer() if hasattr(p, "getLinkedLayer") else p.getGeneratorEffect(0)
                if _alive(g):
                    text = g.getDisplayName()
                    if isinstance(g, Autograph.LayerBase):
                        comp = self._layers_comp()
                        if comp is not None and comp.getLayerByUniqueName(g.getUniqueName()) is not None:
                            text = "%03d  |  %s" % (comp.getNumLayers() - g.getIndexInComposition(), text)
            except Exception:
                text = ""
            names.append(text)
        if not names:
            return None
        return {"vals": [names[0]], "stored": [names[0]], "text": names[0], "tree": "", "on": True,
                "mixed": any(n != names[0] for n in names)}

    def _set_link(self, row, layer):
        """Point a layer-link field at a layer (None: at nothing), in every target. One undo
        step."""
        params = [p for p in row.params if _alive(p)]
        refused = []

        def run():
            own = len(params) > 1 and self._begin_macro("Link %s" % row.static.get("label", "layer"))
            try:
                for p in params:
                    if hasattr(p, "setLinkedLayer"):
                        try:
                            p.setLinkedLayer(layer, True)
                        except ValueError:      # a layer this link does not take
                            refused.append(p)
                        continue
                    if layer is not None and not p.canSetGeneratorEffect(layer, 0):
                        refused.append(p)
                        continue
                    p.setGeneratorEffect(layer, 0, True)
            finally:
                if own:
                    self._end_macro()
        self._guard("set link", run)
        if refused:
            self.message.emit("%s cannot be linked to that layer." % row.static.get("label", "This value"))
        self._refresh_one(row)

    def _is_multiline(self, p):
        """True for a text value that holds line breaks now."""
        try:
            return "\n" in str(p.getValues(INV)[0])
        except Exception:
            return False

    @Slot(str, result=float)
    def codeHeight(self, key):
        """The height of a code editor (px at 100 % UI scale): what the user dragged it to, or
        the default."""
        return float(self._code_heights.get(str(key), CODE_HEIGHT_DEFAULT))

    @Slot(str, float)
    def setCodeHeight(self, key, height):
        """Remember a code editor's height (kept in the workspace)."""
        self._code_heights[str(key)] = max(CODE_HEIGHT_MIN, min(CODE_HEIGHT_MAX, float(height)))

    @Slot(int, str, result=bool)
    def listAdd(self, rid, what):
        """The plus of a list row: add an entry through the scripting API (Autograph 2027.1;
        ``what`` is an id of _list_adders). One undo step. Returns whether it was added."""
        row = self._rows_by_id.get(int(rid))
        params = [p for p in (row.params if row is not None else []) if _alive(p)]
        what = str(what)
        done = [0]

        def run():
            own = self._begin_macro("Add to %s" % row.static.get("label", "list"))
            try:
                for p in params:
                    if what == "api:image":
                        p.createAndAddParam("", True)
                    elif what.startswith("api:type:"):
                        p.createAndAddParam(what[len("api:type:"):], "", True)
                    elif what.startswith("api:pin:"):
                        p.addPin(getattr(Autograph.PinParam.Type, what[len("api:pin:"):]), -1, True)
                    else:
                        continue
                    done[0] += 1
            finally:
                if own:
                    self._end_macro()
        self._guard("listAdd", run)
        if done[0]:
            self.listChanged()
        return bool(done[0])

    @Slot()
    def listChanged(self):
        """Something was added to a list Param (listAdd, or NativeList.qml through Autograph's
        own object): build the rows again, and look the Inspector's items up again, which it
        rebuilds.

        Autograph selects the new entry in the Timeline, and the Inspector then shows that
        entry instead of the layer, so the plus (which needs the Inspector's object of the
        layer) would be gone after the first use. The Timeline's selection is therefore put
        back to what the panel shows."""
        sel = [t for t in (self._sel_targets or self._targets) if _alive(t)]
        tl = self._tl
        if tl is not None and sel and self._source == "timeline":
            try:
                tl.setSelectedRows([tl.getRow(t) for t in sel])
            except Exception:
                log("list: could not put the selection back:" + NL + traceback.format_exc())
        self._rebuild_wanted = True
        self._native_scans = 4
        self._native_at = time.monotonic() + 0.25
        self._structural_edit()
        self._poll()

    def _dim_labels(self, p, name, label, nd, parent_class):
        """The letters in front of a Param's fields. Autograph 2027.1 tells its own labels
        ("x" "y", "Width" "Height", "R" "G" "B" "A"): they are used as one capital each, which
        is what the fields have room for. Otherwise, and in 2027.0, the guess of ap_hints."""
        if nd > 1:
            try:
                got = [str(x).strip() for x in p.getDimensionLabels()]
                if len(got) == nd and all(got):
                    return [g[:1].upper() for g in got]
            except Exception:
                pass
        return hints.dim_labels(name, label, nd, parent_class)

    def _slot_type(self, param, mode):
        """EffectType name of the generators/modifiers that fit this Param in its current mode."""
        dt = _dtype(param)
        if dt not in SLOT_TYPES:
            return ""
        if dt == "Numeric":
            nd = param.numDimensions
            return "Numeric" if nd == 1 or mode != MODE_UNIFIED else "Numeric%dD" % nd
        return dt

    def _add_param(self, rows, p, depth, parent, path, key_prefix, parent_class, eff_depth):
        """Add the row or rows for one Param. A Param that holds a value becomes a value row;
        anything else becomes a group with its children below it, or a row drawn by Autograph's
        own editor when the panel has none for it."""
        name = p.getUniqueName()
        if (not name and not _shape_kind(p)) or name in hints.HIDDEN:
            return
        cls = _cls(p)
        key = "%s/%s" % (key_prefix, "/".join(str(s) for s in path))
        label = p.getDisplayName() or name or "(unnamed)"
        if cls in VALUE_CLASSES:
            self._add_value(rows, p, cls, depth, parent, path, key, label, key_prefix, parent_class, eff_depth)
            return
        # Anything else is shown as a group when it has children or takes a generator /
        # modifiers (image inputs, transforms, path groups, animator lists, materials...).
        kids = _children(p) if depth < MAX_PARAM_DEPTH else []
        slot = _dtype(p) in SLOT_TYPES
        steps = self._native_steps(parent, p) if (cls in NATIVE_CLASSES or (not kids and not slot)) else None
        if cls in NATIVE_CLASSES and steps and self._native_host is not None:
            # drawn by Autograph's own editors; our rows for its children would only repeat them
            row = self._new_row(rows, "info", depth, parent, key, {
                "label": label, "nativePath": steps, "curve": cls == "FCurveParam", "toInspector": cls != "FCurveParam",
                "text": "A curve: the button opens it in the curve editor" if cls == "FCurveParam" else "Shown when the Inspector shows this layer"})
            row.params = [p]
            return
        if not kids and not slot and cls == "Param" and self._is_link(p):
            # a reference to a layer (the Transition's Before / After layer, a Layer Image's
            # layer, the two ends of a Distance): a field with the layer list
            row = self._new_row(rows, "value", depth, parent, key, {
                "label": label, "editor": "layerRef", "nd": 1, "linkCtl": True,
                "canKey": False, "canGen": False, "canMod": False})
            row.params = [p] + [_resolve(t, path) for t in self._ptargets[1:]]
            return
        if not kids and not slot:
            # listPath: for a Param that is a list (a Switch's inputs, uniform parameters, warp
            # pins) the row gets a plus that adds through Autograph's own object (NativeList.qml)
            adders = _list_adders(p)
            row = self._new_row(rows, "info", depth, parent, key, {
                "label": label, "text": "Empty: add with the plus" if adders else (
                    "A curve: the button opens it in the curve editor" if cls == "FCurveParam" else "Edit in the Inspector"),
                "nativePath": steps or [], "listApi": adders, "curve": cls == "FCurveParam",
                "toInspector": cls != "FCurveParam",
                "listPath": (steps or []) if cls == "Param" else []})
            row.params = [p]
            return
        static = {"label": label, "canGen": slot, "canMod": slot,
                  "slotType": _dtype(p) if slot else "", "nd": 1,
                  "defaultCollapsed": depth > 0}
        if cls in LIST_CLASSES:
            static["listApi"] = _list_adders(p)
            static["defaultCollapsed"] = False
        elif cls == "Param" and not slot:
            # a list that has entries: they are the rows below; the plus adds more
            static["listPath"] = self._native_steps(parent, p) or []
            static["defaultCollapsed"] = False
        shape = _shape_kind(p)
        if not shape and parent is not None and parent.static.get("shapeKind") == "group" \
                and name in (parent.static.get("shapeSig") or ()):
            shape = "item"          # an entry of a kind this panel has no name for
        if shape:
            # An entry of a Shapes generator: a folder, a shape, a fill, a stroke... It gets the
            # Inspector's two buttons (on / off, and for a folder the plus that adds to it).
            sw = _shape_switch(p)
            pk = parent.static.get("shapeKey") if parent is not None else None
            static.update({
                "shapeKind": shape, "icon": APP_ICONS + SHAPE_ICONS.get(shape, SHAPE_ICONS["item"]),
                "canAddShape": shape == "group", "hasSwitch": sw is not None,
                "shapeSig": _shape_sig(p), "shapeKey": ("%s/%s" % (pk, name)) if pk else name,
                "shapePath": self._shape_steps(parent, p) or [],
                "canRemoveShape": bool(pk), "canGen": False, "canMod": False})
            if sw is not None and sw.getUniqueName() == "enabled":
                kids = [k for k in kids if k.getUniqueName() != "enabled"]
        row = self._new_row(rows, "group", depth, parent, key, static)
        row.params = [p] + [_resolve(t, path) for t in self._ptargets[1:]]
        self._add_params(rows, kids, depth + 1, row, path, key_prefix, cls, eff_depth)
        if slot:
            self._add_slot_effects(rows, row, p, depth + 1, path, key_prefix, eff_depth, 1)

    # ---- siblings, and the "Channels" row

    def _channel_run(self, params, i):
        """The Params from index ``i`` on that are channel checkboxes (Red, Green, Blue, Alpha
        following each other), or [] when there are fewer than hints.CHANNEL_RUN_MIN."""
        run, seen = [], set()
        for p in params[i:]:
            try:
                label = (p.getDisplayName() or "").strip().lower()
                if _cls(p) != "BoolParamBase" or label not in hints.CHANNEL_LABELS or label in seen or not p.getUniqueName():
                    break
            except Exception:
                break
            seen.add(label)
            run.append(p)
        return run if len(run) >= hints.CHANNEL_RUN_MIN else []

    def _add_params(self, rows, params, depth, parent, path, key_prefix, parent_class, eff_depth, added=None):
        """Sibling Params in order; ``path`` is the path of what holds them. A run of channel
        checkboxes becomes one "Channels" row. ``added(first)`` is called after each Param with
        the index of its first row."""
        i = 0
        while i < len(params):
            first = len(rows)
            run = self._guard("channel run", self._channel_run, params, i) or []
            if run:
                self._guard("add channels", self._add_channels, rows, run, depth, parent, path, key_prefix, parent_class, eff_depth)
                i += len(run)
            else:
                c = params[i]
                i += 1
                try:
                    name = c.getUniqueName() or ("#%d" % i if _shape_kind(c) else "")
                except Exception:
                    continue
                self._guard("add " + name, self._add_param, rows, c, depth, parent, path + (name,), key_prefix, parent_class, eff_depth)
            if added is not None:
                added(first)

    def _add_channels(self, rows, run, depth, parent, path, key_prefix, parent_class, eff_depth):
        """One row with a button per channel, to save height. The
        checkboxes themselves hang below it, folded away by default: unfolded they are the
        usual rows with keyframe, generator and modifier buttons. Their keys and paths are
        what they would be without the Channels row."""
        key = "%s/%s" % (key_prefix, "/".join(str(s) for s in path + ("@channels:" + run[0].getUniqueName(),)))
        row = self._new_row(rows, "value", depth, parent, key, {
            "label": "Channels", "editor": "channels", "nd": 1, "canKey": False, "canGen": False, "canMod": False,
            "canDim": False, "defaultCollapsed": True, "hasKids": True})
        first = len(rows)
        for c in run:
            self._add_param(rows, c, depth + 1, row, path + (c.getUniqueName(),), key_prefix, parent_class, eff_depth)
        kids = [r for r in rows[first:] if r.parent is row and r.kind == "value"]
        row.params = kids       # the checkbox Rows, not Params: _channels_state reads them
        row.static["chans"] = [{"id": r.id, "label": r.static["label"]} for r in kids]
        row.static["filterLabel"] = "Channels " + " ".join(r.static["label"] for r in kids)

    def _channels_state(self, row):
        """The state of a Channels row, put together from its Red / Green / Blue / Alpha
        checkbox rows."""
        chans = []
        for kid in row.params:
            st = self._value_state(kid)
            if st is None:
                return None
            chans.append({"on": bool(st["vals"][0]), "stored": bool(st["stored"][0]), "mixed": bool(st["mixed"]),
                          "key": st["key"],
                          "driven": bool(st["driven"] or st.get("gen") or (st.get("nmods") or 0) > 0)})
        return {"chans": chans, "vals": [c["on"] for c in chans], "stored": [c["stored"] for c in chans],
                "key": max([c["key"] for c in chans] or [0]), "driven": any(c["driven"] for c in chans),
                "mixed": any(c["mixed"] for c in chans), "mode": MODE_SINGLE, "gen": "", "nmods": 0}

    @Slot(int, int, bool)
    def setChannel(self, rid, index, on):
        """A button of a Channels row: set that channel's checkbox."""
        row = self._rows_by_id.get(rid)
        if row is None or row.static.get("editor") != "channels" or not (0 <= index < len(row.params)):
            return
        self.setValue(row.params[index].id, 0, bool(on))
        self._refresh_one(row)

    def _add_value(self, rows, p, cls, depth, parent, path, key, label, key_prefix, parent_class, eff_depth):
        """A value row: which editor it gets (number, checkbox, dropdown, text), how its numbers
        are shown, whether it can be keyframed and take a generator or modifiers, and below it
        the rows of what is applied to it."""
        name = p.getUniqueName()
        nd = p.numDimensions
        separated = False
        if nd > 1 and cls in NUMERIC_CLASSES:
            try:
                separated = p.getDimensionMode() == DM.Separated
            except Exception:
                separated = False
        static = {"label": label, "nd": nd, "canKey": True, "canDim": nd > 1 and cls in NUMERIC_CLASSES,
                  "separated": separated}
        slot = cls in NUMERIC_CLASSES or cls in ("BoolParamBase", "StringParamBase")
        # Separated: every dimension gets its own row below, with its own keyframe, generator
        # and modifier buttons.
        static["canGen"] = slot and not separated
        static["canMod"] = slot and not separated
        if cls in NUMERIC_CLASSES:
            static["editor"] = "num"
            static.update(hints.numeric_hint(name, parent_class, nd))
            static["dimLabels"] = self._dim_labels(p, name, label, nd, parent_class)
            static["isColor"] = hints.is_color(name, label, nd)
        elif cls == "BoolParamBase":
            static["editor"] = "bool"
        elif cls == "ChoiceParam":
            static["editor"] = "choice"
            static["choices"] = self._choices(p)
        else:
            static["editor"] = "string"
            if cls == "StringParamBase" and (name in hints.CODE_PARAMS or self._is_multiline(p)):
                static["editor"] = "code"
                static["codeKey"] = name
        row = self._new_row(rows, "value", depth, parent, key, static)
        row.params = [p] + [_resolve(t, path) for t in self._ptargets[1:]]
        first = len(rows)
        if separated:
            labels = static.get("dimLabels") or []
            for d in range(nd):
                dl = labels[d] if d < len(labels) and labels[d] else ("XYZW"[d] if d < 4 else str(d + 1))
                sub = self._new_row(rows, "value", depth + 1, row, "%s/d%d" % (key, d), dict(
                    static, label=dl, nd=1, canDim=False, canGen=True, canMod=True, separated=False,
                    subDim=d, dimLabels=[""], isColor=False, filterLabel="%s %s" % (label, dl),
                    fullLabel="%s %s" % (label, dl)))
                sub.params = row.params
                n = len(rows)
                self._add_slot_effects(rows, sub, p, depth + 2, path, key_prefix, eff_depth, nd, d)
                sub.static["hasKids"] = len(rows) > n
        elif slot:
            self._add_slot_effects(rows, row, p, depth + 1, path, key_prefix, eff_depth, nd)
        row.static["hasKids"] = len(rows) > first

    def _choices(self, param):
        """The entries of a dropdown Param: [{id, label, sep}], headings and separators marked
        with sep."""
        out = []
        if not _alive(param):
            return out
        # Hold the menu in a local while its entries are read: reading a menu whose wrapper is
        # gone crashes Autograph.
        menu = param.getMenu()
        self._collect_entries(menu, out, 0)
        return out

    def _collect_entries(self, menu, out, depth):
        """Flatten one level of a dropdown's menu into `out`; a sub-menu becomes a heading
        followed by its entries."""
        if depth > 3:
            return
        for entry in menu.getEntries():
            eid = entry.entryID
            label = getattr(entry, "label", None)
            if hasattr(entry, "getEntries"):
                out.append({"id": eid, "label": label or hints.humanize(eid), "sep": True})
                self._collect_entries(entry, out, depth + 1)
                continue
            sep = _cls(entry) == "ChoiceParamSeparator" or (label is None and hints.looks_like_separator(eid))
            text = label or hints.humanize(eid[3:] if sep else eid)
            out.append({"id": eid, "label": text, "sep": bool(sep)})

    def _slot_signature(self, p, nd, only=None):
        """What sits on the Param's generator/modifier slots, as far as it can be read safely.
        ``only`` limits it to one dimension (the sub-rows of a separated Param)."""
        gens = []
        try:
            mode = p.getDimensionMode().value if nd > 1 else MODE_SINGLE
            dims = range(nd) if (nd > 1 and mode == MODE_SEPARATED) else (0,)
            if only is not None:
                dims = (only,)
            for d in dims:
                gens.append((d, self._gen_name(p, d)))
        except Exception:
            gens = []
        nmods = -1
        try:
            mdims = self._mod_dims(p, nd)
            if only is not None and mdims is not None:
                mdims = (only,) if only in mdims else None
            if mdims is not None:
                nmods = 0
                for d in mdims:
                    lst = p.getModifiersList(d)
                    nmods += lst.getNumModifiers() if lst is not None else 0
        except Exception:
            nmods = -1
        return tuple(gens), nmods

    def _gen_name(self, p, d):
        """Name of what feeds dimension ``d``: a generator, or a link to another Param (which
        shows up as a nameless generator)."""
        try:
            drv = p.getDriverParam(d)[0]
            if drv is not None:
                eff = _owning_effect(drv)
                return LINK_PREFIX + "%s > %s" % (eff.getDisplayName() if eff is not None else "?",
                                          drv.getDisplayName() or drv.getUniqueName())
        except Exception:
            pass
        g = p.getGeneratorEffect(d)
        if g is None:
            return ""
        return g.getDisplayName() or "Link"

    def _param_key(self, p):
        """Identity of a layer's or composition's Param across rebuilds; None for anything else."""
        parts = []
        cur = p
        try:
            for _ in range(32):
                parts.append(cur.getUniqueName())
                eff = cur.getParentEffect()
                if eff is not None:
                    if not isinstance(eff, (Autograph.LayerBase, Autograph.Composition)):
                        return None
                    parts.append("%s:%s" % (_cls(eff), eff.getUniqueName()))
                    return "/".join(reversed(parts))
                cur = cur.getParentParam()
                if cur is None:
                    return None
        except Exception:
            return None
        return None

    def _mark_read(self, p):
        """Remember that the panel has read this multi-dimensional Param's modifier lists. The
        first read fixes how many lists the Param has for its current dimension mode, so the
        panel only reads them when the user asks (a popup, an edit), and only shows the tags of
        Params noted here."""
        try:
            if p.numDimensions > 1:
                key = self._param_key(p)
                if key:
                    self._read_lists.add(key)
        except Exception:
            pass

    def _mod_dims(self, p, nd):
        """Dimensions whose modifier list may be read now; None when reading would pin the list
        of a multi-dimensional Param the panel has not touched yet."""
        if nd == 1:
            return (0,)
        if self._param_key(p) in self._read_lists:
            return tuple(range(nd)) if p.getDimensionMode() == DM.Separated else (0,)
        return None

    def _add_slot_effects(self, rows, owner, p, depth, path, key_prefix, eff_depth, nd, only=None):
        """Below a value's row: a row for its generator and one for each of its modifiers, each
        with its own Params below it."""
        owner.sig = self._slot_signature(p, nd, only)
        if eff_depth >= MAX_EFFECT_DEPTH:
            return
        gens, nmods = owner.sig
        for d, gname in gens:
            if not gname:
                continue
            g = p.getGeneratorEffect(d)
            if _alive(g):       # a link to another Param has no settings of its own
                self._add_effect(rows, owner, g, "gen", d, 0, depth, path + (("gen", d),), key_prefix, eff_depth)
        if nmods > 0:
            for d in self._mod_dims(p, nd) or ():
                if only is not None and d != only:
                    continue
                lst = p.getModifiersList(d)
                for i, m in enumerate(lst.getModifiers() if lst is not None else []):
                    self._add_effect(rows, owner, m, "mod", d, i, depth, path + (("mod", d, i),), key_prefix, eff_depth)

    def _add_effect(self, rows, owner, eff, kind, dim, index, depth, path, key_prefix, eff_depth):
        """A row for one generator or modifier, with the rows of its Params below it. With
        several targets, the same effect is looked up on each of them by its path, so that an
        edit reaches them all."""
        if eff is None:
            return
        name = eff.getDisplayName() or eff.getUniqueName()
        key = "%s/%s" % (key_prefix, "/".join(str(s) for s in path))
        row = self._new_row(rows, "effect", depth, owner, key, {
            "label": name, "effKind": kind, "dim": dim, "index": index, "owner": owner.id,
            "icon": _eff_icon(kind, eff), "defaultCollapsed": kind == "mod" or eff_depth > 0})
        row.effects = [eff]
        for t in self._ptargets[1:]:
            other = _resolve(t, path)
            if other is not None and _alive(other) and other.getDisplayName() == name:
                row.effects.append(other)
        tabs = self._effect_tabs(eff)
        nested = len(tabs) > 1
        if nested:
            # Tabs inside the list, as Cinema 4D shows an object that is opened in place.
            ids = [t[0] for t in tabs]
            if not any(a in ids for a in self._nested.get(key, ())):
                self._nested[key] = [ids[0]]
            self._new_row(rows, "tabs", depth + 1, row, key + "/tabs", {
                "label": "", "group": key, "tabs": [{"id": t[0], "label": t[1]} for t in tabs]})
        for tab_id, _label, items, _whole in tabs:
            def added(first, tab_id=tab_id):
                if nested:
                    for r in rows[first:]:
                        if r.parent is row:
                            r.tabkey = (key, tab_id)
            self._add_params(rows, [c for c in items if c.getUniqueName() != "enabled"], depth + 1, row, path,
                             key_prefix, "", eff_depth + 1, added)

    # ------------------------------------------------------------------ visibility

    def _apply_visibility(self, refresh_all=False):
        """Decide which rows are shown: a row is hidden when something above it is folded, or
        when a filter is on and neither it nor anything below it matches. Only rows whose
        visibility changed are reported to QML."""
        rows = self._model.rows
        if refresh_all:
            for i, row in enumerate(rows):
                if self._refresh_row(row):
                    self._model.touch(i, RowModel.StateRole)
        text = self._filter_text.strip().lower()
        ftype = self._filter_type
        filtering = bool(text) or ftype != "all"
        # A value/info row matches the filter itself; containers match through their children.
        for row in rows:
            if row.kind in ("value", "info", "masks"):
                ok = (not text) or text in row.static.get("filterLabel", row.static["label"]).lower()
                if ok and ftype == "animated":
                    ok = row.state.get("key", 0) > 0
                elif ok and ftype == "driven":
                    ok = bool(row.state.get("driven"))
                row.match = ok
            else:
                row.match = False
        if filtering:
            for row in rows:
                if row.kind in ("value", "info", "masks") and row.match:
                    a = row.parent
                    while a is not None and not a.match:
                        a.match = True
                        a = a.parent
        changed = []
        for i, row in enumerate(rows):
            if filtering:
                hidden = not row.match
            else:
                hidden = self._tab_hidden(row)
                a = row.parent
                while a is not None and not hidden:
                    if a.collapsed or self._tab_hidden(a):
                        hidden = True
                    a = a.parent
            if hidden != row.hidden:
                row.hidden = hidden
                changed.append(i)
        for i in changed:
            self._model.touch(i, RowModel.HiddenRole)

    def _tab_hidden(self, row):
        return row.tabkey is not None and row.tabkey[1] not in self._nested.get(row.tabkey[0], ())

    @Slot(int, str, bool)
    def clickNestedTab(self, rid, tab_id, additive):
        """A tab of a tab bar inside the list. Ctrl / Shift + click shows several, as on top."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "tabs":
            return
        group = row.static["group"]
        ids = [t["id"] for t in row.static["tabs"]]
        if tab_id not in ids:
            return
        active = [a for a in self._nested.get(group, []) if a in ids]
        if additive:
            if tab_id in active:
                if len(active) > 1:
                    active.remove(tab_id)
            else:
                active.append(tab_id)
        else:
            active = [tab_id]
        self._nested[group] = active
        self._apply_visibility(refresh_all=True)

    # ------------------------------------------------------------------ live state

    def _ptime(self, param):
        """The current time in a Param's own time (a layer's offset and speed shift it)."""
        try:
            if self._tl is not None:
                return self._tl.mapTimelineToParamTime(param, self._secs)
        except Exception:
            pass
        return self._secs

    def _value_state(self, row):
        """What a value row shows right now: the value at the current time (after generators and
        modifiers), the stored value an edit changes, the keyframe state, the dimension mode,
        and what is applied to it. With several targets, whether they differ."""
        p = row.params[0]
        if not _alive(p):
            return None
        sd = row.static.get("subDim")
        if sd is not None:
            return self._sub_state(row, p, sd)
        t = self._ptime(p)
        vals = list(p.getValues(t))
        nd = len(vals)
        stored, keys, onkey = [], 0, 0
        for d in range(nd):
            curve = p.getCurve(d)
            stored.append(curve.getValueAtTime(t))
            if curve.getKeyFrameCount() > 0:
                keys += 1
                if curve.hasKeyFrameAtTime(t):
                    onkey += 1
        numeric = row.static.get("editor") == "num"
        mode = p.getDimensionMode().value if nd > 1 else MODE_SINGLE
        if nd > 1 and "separated" in row.static and (mode == MODE_SEPARATED) != bool(row.static["separated"]):
            self._rebuild_wanted = True     # the rows below follow the dimension mode
        if numeric and mode == MODE_SINGLE:
            # One value drives every dimension; only the first curve holds it.
            driven = abs(float(vals[0]) - float(stored[0])) > 1e-9
            stored = [stored[0]] * nd
        elif numeric:
            driven = any(abs(float(a) - float(b)) > 1e-9 for a, b in zip(vals, stored))
        else:
            driven = vals != stored
        mixed = False
        for other in row.params[1:]:
            if other is None or not _alive(other):
                continue
            try:
                ov = list(other.getValues(self._ptime(other)))
            except Exception:
                continue
            if numeric:
                if any(abs(float(a) - float(b)) > 1e-9 for a, b in zip(vals, ov)):
                    mixed = True
            elif ov != vals:
                mixed = True
        # "key": 0 no keyframes, 1 animated but not on a key now, 2 on a key in every dimension
        state = {"vals": vals, "stored": stored, "key": 2 if (keys and onkey == keys) else (1 if keys else 0),
                 "driven": driven, "mixed": mixed, "mode": mode}
        self._slot_state(row, p, nd, state)
        return state

    def _sub_state(self, row, p, sd):
        """State of one dimension of a separated Param."""
        nd = p.numDimensions
        if sd >= nd or p.getDimensionMode() != DM.Separated:
            self._rebuild_wanted = True
            return row.state
        t = self._ptime(p)
        val = p.getValues(t)[sd]
        curve = p.getCurve(sd)
        stored = curve.getValueAtTime(t)
        key = 0
        if curve.getKeyFrameCount() > 0:
            key = 2 if curve.hasKeyFrameAtTime(t) else 1
        mixed = False
        for other in row.params[1:]:
            if other is None or not _alive(other):
                continue
            try:
                if abs(float(other.getValues(self._ptime(other))[sd]) - float(val)) > 1e-9:
                    mixed = True
            except Exception:
                continue
        state = {"vals": [val], "stored": [stored], "key": key,
                 "driven": abs(float(val) - float(stored)) > 1e-9, "mixed": mixed, "mode": MODE_SINGLE}
        self._slot_state(row, p, nd, state)
        return state

    def _slot_state(self, row, p, nd, state):
        """Add to a row's state what sits on its generator and modifier slots (names, icon,
        count)."""
        if row.sig is None:
            state["gen"] = ""
            state["nmods"] = 0
            return
        sig = self._slot_signature(p, nd, row.static.get("subDim"))
        gens, nmods = sig
        names = [n for _, n in gens if n]
        state["gen"] = ", ".join(names)
        state["genIcon"] = (effect_icon("gen", names[0], _dtype(p))
                            or source_icon(self._guard("source", p.getGeneratorEffect, 0))) if names else ""
        state["nmods"] = nmods
        # what the Inspector's source button shows besides a generator: the value is linked to
        # another one, shares its value, or has other values linked to it
        state["glink"] = any(n.startswith(LINK_PREFIX) for n in names)
        state["shared"] = self._shares(p, row.static.get("subDim"))
        state["dependent"] = self._dep.get(id(p)) is p
        if sig != row.sig:
            self._rebuild_wanted = True

    def _shares(self, p, only=None):
        """True when the Param shares its value with another one (Autograph's "Paste as
        Shared")."""
        try:
            dims = (only,) if only is not None else range(p.numDimensions)
            return any(p.getSharedParams(d) for d in dims)
        except Exception:
            return False

    def _dependents_tick(self, comp):
        """Which Params of the composition have another Param linked to them: the Inspector
        marks those, and the API only tells the other direction (getDriverParam). Reading every
        Param of a composition takes too long for one tick (0.3 s for 40 layers), so each tick
        reads DEPENDENT_SCAN_STEP of them; a finished round replaces `_dep`. A link made
        elsewhere therefore shows up some seconds later."""
        if comp is None or not _alive(comp):
            self._dep, self._dep_walk, self._dep_comp = {}, None, None
            return
        if comp is not self._dep_comp or self._dep_walk is None:
            self._dep_comp = comp
            self._dep_new = {}
            self._dep_walk = self._composition_params(comp)
        for _ in range(DEPENDENT_SCAN_STEP):
            try:
                p = next(self._dep_walk)
            except StopIteration:
                self._dep, self._dep_walk = self._dep_new, None
                return
            except Exception:
                self._dep_walk = None       # a layer went away under the scan: start again
                return
            try:
                for d in range(max(1, p.numDimensions)):
                    drv = p.getDriverParam(d)[0]
                    if drv is not None:
                        self._dep_new[id(drv)] = drv
            except Exception:
                pass

    def _composition_params(self, comp):
        """Every Param of the composition's layers, one after another."""
        for i in range(comp.getNumLayers()):
            layer = comp.getLayerAtIndex(i)
            for form in layer.getForms():
                yield from self._walk(form)

    def _row_state(self, row):
        """The state of a row of any kind. None means the row's object is gone and the rows must
        be rebuilt."""
        if row.kind == "value":
            if row.static.get("parentCtl"):
                return self._parent_state(row)
            if row.static.get("linkCtl"):
                return self._link_state(row)
            if row.static.get("editor") == "channels":
                return self._channels_state(row)
            return self._value_state(row)
        if row.kind == "group":
            if not row.params:
                return {}
            p = row.params[0]
            if not _alive(p):
                return None
            state = {}
            if row.static.get("shapeKind"):
                if _shape_sig(p) != row.static.get("shapeSig"):
                    return None         # an entry was added, removed or moved: build again
                sw = _shape_switch(p)
                state["enabled"] = bool(sw.getValues(INV)[0]) if sw is not None else True
                return state
            self._slot_state(row, p, 1, state)
            return state
        if row.kind == "effect":
            eff = row.effects[0]
            if not _alive(eff):
                return None
            return {"enabled": bool(eff.enabled)}
        if row.kind == "masks":
            return self._masks_state(row)
        if row.kind == "tabs":
            return {"active": list(self._nested.get(row.static["group"], []))}
        return {}

    def _refresh_row(self, row):
        """Read a row's state again. True when it changed (QML is then told); a vanished object
        asks for a rebuild."""
        try:
            state = self._row_state(row)
        except Exception:
            log("state of %r failed:\n%s" % (row.static.get("label"), traceback.format_exc()))
            state = row.state
        if state is None:
            self._rebuild_wanted = True
            return False
        if state != row.state:
            row.state = state
            return True
        return False

    def _refresh_states(self):
        """Read the state of every visible row again: the regular work of a tick."""
        check_filter = self._filter_type != "all"
        for i, row in enumerate(self._model.rows):
            if row.hidden and not check_filter:
                continue
            if self._refresh_row(row):
                self._model.touch(i, RowModel.StateRole)
        if check_filter:
            self._apply_visibility()
        self._guard("tree states", self._refresh_tree_states)

    def _refresh_overview(self, force=False):
        """The chips at the top of the Selection Overview: one per selected object, with its
        colour, name and number."""
        out = []
        comp = None
        try:
            comp = self._tl.activeComposition if self._tl is not None else None
            total = comp.getNumLayers() if comp is not None else 0
        except Exception:
            total = 0
        for i, t in enumerate(self._targets):
            if not _alive(t):
                continue
            item = {"index": i, "name": t.getDisplayName(), "primary": i == 0, "number": "",
                    "color": "#808080", "isLayer": isinstance(t, Autograph.LayerBase),
                    "shown": self._target_key(t) not in self._tree_hidden, "order": self._overview_order(t)}
            if item["isLayer"]:
                try:
                    item["number"] = "%03d" % (total - t.getIndexInComposition()) if total else ""
                    c = t.param("uiColor").getValues(INV)
                    item["color"] = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v * 255)))) for v in c[:3])
                    for flag in ("visible", "solo", "locked"):
                        fp = t.param(flag)
                        item[flag] = bool(fp.getValues(INV)[0]) if fp is not None else False
                except Exception:
                    pass
            out.append(item)
        out.sort(key=lambda item: item["order"])
        if force or out != self._overview:
            self._overview = out
            title = next((o["name"] for o in out if o["primary"]), "")
            if title != self._title:
                self._title = title
                self.targetChanged.emit()
            self.overviewChanged.emit()

    # ------------------------------------------------------------------ undo grouping

    def _project(self):
        return Autograph.app.getActiveProject()

    def _begin_macro(self, text):
        """Open an undo step that the next edits go into. Returns True when this call opened it
        (the caller then closes it); False when one is already open, so that steps do not nest."""
        if not self._macro:
            try:
                self._project().beginUndoMacro(text)
                self._macro = True
            except Exception:
                log("could not open the undo step %r:%s%s" % (text, NL, traceback.format_exc()))
                self._macro = False
            return self._macro
        return False

    def _end_macro(self):
        """Close the undo step opened by _begin_macro."""
        if self._macro:
            self._macro = False
            try:
                self._project().endUndoMacro()
            except Exception:
                log("could not close the undo step:%s%s" % (NL, traceback.format_exc()))

    @Slot(int)
    def beginEdit(self, rid):
        """A drag on a control starts: everything written until endEdit is one undo step."""
        row = self._rows_by_id.get(rid)
        self._begin_macro("Edit %s" % (row.static["label"] if row else "value"))

    @Slot()
    def endEdit(self):
        """The drag is over: close its undo step."""
        self._end_macro()

    # ------------------------------------------------------------------ slots: tabs, groups, overview

    @Slot(str, bool)
    def clickTab(self, tab_id, additive):
        """A click on a tab: show it alone, or with Ctrl add it to or take it from the tabs
        shown."""
        ids = [t["id"] for t in self._tabs]
        if tab_id not in ids:
            return
        if additive:
            if tab_id in self._active_tabs:
                if len([t for t in self._active_tabs if t in ids]) > 1:
                    self._active_tabs.remove(tab_id)
            else:
                self._active_tabs.append(tab_id)
        else:
            self._active_tabs = [tab_id]
        self.tabsChanged.emit()
        self._guard("build rows", self._build_rows)

    @Slot("QVariantList")
    def setTabs(self, tab_ids):
        """Show exactly these tabs (a drag across the tab bar). At least one stays."""
        ids = [t["id"] for t in self._tabs]
        want = [t for t in ids if t in set(tab_ids or [])]
        if not want or want == [t for t in ids if t in self._active_tabs]:
            return
        self._active_tabs = want
        self.tabsChanged.emit()
        self._guard("build rows", self._build_rows)

    @Slot(int, "QVariantList")
    def setNestedTabs(self, rid, tab_ids):
        """Show exactly these tabs of a tab bar inside the list (a drag across it)."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "tabs":
            return
        ids = [t["id"] for t in row.static["tabs"]]
        want = [t for t in ids if t in set(tab_ids or [])]
        group = row.static["group"]
        if not want or want == [t for t in ids if t in self._nested.get(group, [])]:
            return
        self._nested[group] = want
        self._apply_visibility(refresh_all=True)

    @Slot(int)
    def toggleCollapsed(self, rid):
        """Fold or unfold a group, an effect or a value's rows. The choice is remembered by the
        row's key, across rebuilds."""
        row = self._rows_by_id.get(rid)
        if row is None:
            return
        row.collapsed = not row.collapsed
        self._collapse[row.key] = row.collapsed
        row.static = dict(row.static, collapsed=row.collapsed)
        i = self._model.rows.index(row)
        self._model.touch(i, RowModel.RowRole)
        if not row.collapsed:
            for r in self._model.rows:
                if r.parent is row:
                    self._refresh_row(r)
        self._apply_visibility()

    @Slot(int, str, result=int)
    def rowStep(self, rid, what):
        """Arrow keys in the Properties: the id of the row to select next, from row ``rid``
        (-1: none selected). "up" / "down": the value, group or other named row above / below;
        "right": unfold the row, or when it is open go to its first row; "left": fold it, or go
        to the row it hangs below. -1 when there is nowhere to go; the same id when the key
        only folded or unfolded."""
        rows = [r for r in self._model.rows if not r.hidden and r.kind in ("value", "group", "info")]
        row = self._rows_by_id.get(int(rid))
        if row not in rows:
            row = None
        if not rows:
            return -1
        if what in ("up", "down"):
            if row is None:
                return (rows[0] if what == "down" else rows[-1]).id
            i = rows.index(row) + (1 if what == "down" else -1)
            return rows[i].id if 0 <= i < len(rows) else row.id
        if row is None:
            return -1
        kids = bool(row.static.get("hasKids")) or row.kind == "group"
        if what == "right":
            if kids and row.collapsed:
                self.toggleCollapsed(row.id)
                return row.id
            below = [r for r in self._model.rows if r.parent is row and not r.hidden and r.kind in ("value", "group", "info")]
            return below[0].id if below else row.id
        if kids and not row.collapsed:
            self.toggleCollapsed(row.id)
            return row.id
        up = row.parent
        while up is not None and (up.hidden or up.kind not in ("value", "group", "info")):
            up = up.parent
        return up.id if up is not None else row.id

    @Slot(int, result=int)
    def rowIndex(self, rid):
        """The place of a row in the Properties' list, -1 when it is not there."""
        row = self._rows_by_id.get(int(rid))
        try:
            return self._model.rows.index(row)
        except ValueError:
            return -1

    @Slot(int)
    def setPrimary(self, index):
        """A click on a layer's strip: the Properties show that layer first (edits still reach
        every selected layer)."""
        if 0 <= index < len(self._targets):
            self._clear_focus()
            self._primary_name = self._targets[index].getUniqueName()
            self._rebuild_wanted = True
            self._poll()

    # ------------------------------------------------------------------ focus (breadcrumb)
    #
    # Clicking a modifier's tag or row in the layer tree opens that modifier alone in the
    # Properties: "Layer > Blur". The stack can go deeper (a modifier on a modifier's input).

    def _clear_focus(self):
        """Leave the breadcrumb: show the layer again, with the tabs it had."""
        self._tag_sel = []
        if self._focus:
            self._remember_tabs()
            self._focus = []
            self._focus_owner = ""
            if self._saved_tabs is not None:
                self._active_tabs = self._saved_tabs
        self._saved_tabs = None

    def _focus_entry(self, eff, kind, owner=None):
        """owner: the Param the effect sits on (its unique name is needed to find the effect
        in the Inspector's node tree)."""
        name = eff.getDisplayName() or eff.getUniqueName()
        oname = ""
        try:
            oname = owner.getUniqueName() if owner is not None else ""
        except Exception:
            pass
        return {"effect": eff, "label": name, "icon": _eff_icon(kind, eff),
                "kind": "Generator" if kind == "gen" else "Modifier", "owner": oname}

    def _row_owner(self, row):
        o = self._rows_by_id.get(row.static.get("owner")) if row is not None else None
        return o.params[0] if o is not None and o.params else None

    def _enter_focus(self, target_index, entries):
        """Open a generator or modifier in the breadcrumb: the Properties then show that effect
        instead of the layer. `entries` is the path from the layer down to it."""
        if not entries or not (0 <= target_index < len(self._targets)):
            return
        self._remember_tabs()
        if not self._focus:
            self._saved_tabs = list(self._active_tabs)
        owner = self._targets[target_index].getUniqueName()
        self._primary_name = owner
        self._focus = entries
        self._focus_owner = owner
        self._active_tabs = []
        self._rebuild_wanted = True
        self._poll()

    def _row_chain(self, row):
        """(index of the tree's layer or None, focus entries of the effect rows above ``row``)."""
        entries, index = [], None
        a = row.parent
        while a is not None:
            if a.kind == "effect" and a.effects and _alive(a.effects[0]):
                entries.insert(0, self._focus_entry(a.effects[0], a.static.get("effKind", "mod"), self._row_owner(a)))
            elif a.kind == "tlayer":
                index = a.static.get("index")
            a = a.parent
        return index, entries

    @Slot(int, int, int)
    def focusTag(self, rid, dim, index):
        """A tag in the layer tree was clicked: show that modifier in the Properties. Used by
        the tests; QML calls focusSlot or selectTag."""
        self.focusSlot(rid, "mod", dim, index)

    @Slot(int, str, int, int)
    def focusSlot(self, rid, kind, dim, index):
        """Open the generator ("gen") or the index-th modifier ("mod") of a row's slot on its
        own in the Properties. Used by the tags and by the list of applied effects."""
        row = self._rows_by_id.get(rid)
        p = self._slot_param(row)
        if p is None:
            return
        dim = self._dim(row, dim)
        self._tag_sel = []

        def run():
            if kind == "gen":
                eff = p.getGeneratorEffect(dim)
            else:
                lst = p.getModifiersList(dim)
                eff = lst.getModifierAtIndex(index) if lst is not None and 0 <= index < lst.getNumModifiers() else None
            if not _alive(eff):         # nothing there, or a link (which has no settings)
                return
            layer_index, entries = self._row_chain(row)
            entries.append(self._focus_entry(eff, kind, p))
            if layer_index is None:     # a row of the Properties: go deeper from where we are
                self._enter_focus(0, list(self._focus) + entries)
            else:
                self._enter_focus(layer_index, entries)
        self._guard("focusSlot", run)

    # ---- selected tags
    #
    # The modifiers picked in the Selection Overview: a click on a tag or on a modifier's row,
    # Ctrl + click, or a rectangle. Kept by identity (the API hands out one wrapper per object).
    # The last one is what the Properties show; the others of the same kind are edited with
    # it; Delete removes them all.

    tagSelChanged = Signal()
    # how many modifiers are marked as selected (the one shown counts when nothing else is)
    tagSelCount = Property(int, lambda self: len(self._tag_sel) or (1 if self._focus_mod() is not None else 0),
                           notify=tagSelChanged)

    def _mod_rows(self):
        """(tree row, dimension, index, modifier) of every modifier the tree shows as a tag."""
        out = []
        for row in self._tree.rows:
            if row.kind not in ("tslot", "tparam") or not row.params or not _alive(row.params[0]):
                continue
            p = row.params[0]
            try:
                for d in self._mod_dims(p, row.static.get("nd", 1)) or ():
                    lst = p.getModifiersList(d)
                    out.extend((row, d, i, m) for i, m in enumerate(lst.getModifiers() if lst is not None else []))
            except Exception:
                continue
        return out

    def _present_tags(self):
        """The selected modifiers that still exist, in the order they were picked."""
        if not self._tag_sel:
            return []
        there = [m for _, _, _, m in self._mod_rows()]
        return [e for e in self._tag_sel if any(e is m for m in there)]

    def _focus_mod(self):
        """The modifier the Properties show, when it is one."""
        if self._focus and self._focus[-1]["kind"] == "Modifier":
            return self._focus[-1]["effect"]
        return None

    def _tag_selected(self, m):
        if self._tag_sel or self._tag_base is not None:
            return any(m is e for e in self._tag_sel)
        return m is self._focus_mod()

    def _touch_tags(self):
        """Refresh the tag state of the visible tree rows and tell QML that the selection
        changed."""
        for i, row in enumerate(self._tree.rows):
            if not row.hidden and row.kind in ("tslot", "tparam", "effect") and self._refresh_tree_row(row):
                self._tree.touch(i, RowModel.StateRole)
        self.tagSelChanged.emit()

    def _show_selected_tag(self):
        """Make the last selected modifier the one the Properties show."""
        sel = self._present_tags()
        self._tag_sel = sel
        if sel:
            for row, d, i, m in self._mod_rows():
                if m is sel[-1]:
                    layer_index, entries = self._row_chain(row)
                    if layer_index is None:
                        break
                    entries.append(self._focus_entry(m, "mod", row.params[0]))
                    self._enter_focus(layer_index, entries)     # rebuilds; _set_targets reads _tag_sel
                    self.tagSelChanged.emit()
                    return
            self._tag_sel = []
        if self._focus_mod() is not None:
            self.focusLevel(0)          # nothing selected: back to the layer
        else:
            self._touch_tags()
        self.tagSelChanged.emit()

    def _tag_at(self, rid, dim, index):
        """The modifier behind a tag: the index-th of the row's modifier list in that dimension."""
        row = self._rows_by_id.get(int(rid))
        p = self._slot_param(row)
        if p is None:
            return None
        lst = p.getModifiersList(self._dim(row, int(dim)))
        m = lst.getModifierAtIndex(int(index)) if lst is not None and 0 <= int(index) < lst.getNumModifiers() else None
        return m if _alive(m) else None

    def _pick_mod(self, m, ctrl):
        """Select a modifier (a click on its tag or row): alone, or with Ctrl toggled in the
        selection."""
        if ctrl:
            base = list(self._tag_sel) or ([self._focus_mod()] if self._focus_mod() is not None else [])
            if any(m is e for e in base):
                base = [e for e in base if e is not m]
            else:
                base.append(m)
            self._tag_sel = base
        else:
            self._tag_sel = [m]
        self._show_selected_tag()

    @Slot(int, int, int, bool)
    def selectTag(self, rid, dim, index, ctrl):
        """A tag was clicked: select its modifier and show it in the Properties. Ctrl adds it
        to the selection, or takes it out."""
        def run():
            m = self._tag_at(rid, dim, index)
            if m is not None:
                self._pick_mod(m, bool(ctrl))
        self._guard("selectTag", run)

    @Slot(int, bool)
    def selectEffectRow(self, rid, ctrl):
        """A modifier's own row in the tree was clicked: the same as a click on its tag."""
        row = self._rows_by_id.get(rid)
        if (row is not None and row.kind == "effect" and row in self._tree.rows
                and row.static.get("effKind") == "mod" and row.effects and _alive(row.effects[0])):
            self._guard("selectEffectRow", self._pick_mod, row.effects[0], bool(ctrl))
        else:
            self.focusEffect(rid)

    @Slot("QVariantList", bool)
    def marqueeTags(self, picks, additive):
        """What a rectangle covers now: the tags as a flat list (row id, dimension, index, row
        id, ...). With ``additive`` (Ctrl) they are added to what was selected when the
        rectangle started."""
        def run():
            if self._tag_base is None:
                had = list(self._tag_sel) or ([self._focus_mod()] if self._focus_mod() is not None else [])
                self._tag_base = had if additive else []
            hit = []
            flat = [int(v) for v in picks]
            for k in range(0, len(flat) - 2, 3):
                m = self._tag_at(flat[k], flat[k + 1], flat[k + 2])
                if m is not None and not any(m is h for h in hit):
                    hit.append(m)
            sel = [e for e in self._tag_base if not any(e is h for h in hit)] + hit
            if len(sel) != len(self._tag_sel) or any(a is not b for a, b in zip(sel, self._tag_sel)):
                self._tag_sel = sel
                self._touch_tags()
        self._guard("marqueeTags", run)

    @Slot()
    def marqueeTagsEnd(self):
        """The rectangle over the tags was let go: show the modifier selected last in the
        Properties."""
        if self._tag_base is None:
            return
        self._tag_base = None
        self._guard("marqueeTagsEnd", self._show_selected_tag)

    @Slot()
    def clearTagSelection(self):
        """A click on an empty spot of the tree."""
        if self._tag_sel or self._focus_mod() is not None:
            self._tag_sel = []
            self._guard("clearTagSelection", self._show_selected_tag)

    @Slot(result=int)
    def removeSelectedTags(self):
        """Delete: remove every selected modifier in one undo step. Returns how many."""
        sel = list(self._tag_sel) or ([self._focus_mod()] if self._focus_mod() is not None else [])
        found = [(row, d, m) for row, d, _, m in self._mod_rows() if any(m is e for e in sel)]
        if not found:
            return 0
        self._clear_focus()
        done = [0]

        def run():
            own = len(found) > 1 and self._begin_macro("Remove modifiers")
            try:
                # from the bottom up: a modifier on another modifier's input goes first
                for row, d, m in reversed(found):
                    try:
                        p = row.params[0]
                        lst = p.getModifiersList(d) if _alive(p) else None
                        for i, x in enumerate(lst.getModifiers() if lst is not None else []):
                            if x is m:
                                lst.removeModifier(i, True)
                                done[0] += 1
                                break
                    except Exception:
                        log("removing a selected modifier failed:" + NL + traceback.format_exc())
            finally:
                if own:
                    self._end_macro()
        self._guard("removeSelectedTags", run)
        self._structural_edit()
        self._poll()
        self.tagSelChanged.emit()
        return done[0]

    # ---- where a generator / modifier lives

    def _slot_effects(self, p):
        """(kind, Effect) for everything applied to a Param, as far as it can be read safely."""
        out = []
        try:
            if _dtype(p) not in SLOT_TYPES:
                return out
            nd = p.numDimensions
            dims = range(nd) if (nd > 1 and p.getDimensionMode() == DM.Separated) else (0,)
            for d in dims:
                g = p.getGeneratorEffect(d)
                if _alive(g):
                    out.append(("gen", g))
            for d in self._mod_dims(p, nd) or ():
                lst = p.getModifiersList(d)
                out.extend(("mod", m) for m in (lst.getModifiers() if lst is not None else []))
        except Exception:
            log("reading what is applied to a Param failed:%s%s" % (NL, traceback.format_exc()))
        return out

    def _walk(self, container, depth=0):
        for c in _children(container):
            yield c
            if depth < 6 and _cls(c) not in VALUE_CLASSES:
                yield from self._walk(c, depth + 1)

    def _find_in(self, effect, target, depth):
        """The path from an effect down to `target` through generators and modifiers, as
        breadcrumb entries, or None."""
        if depth > 3:
            return None
        for form in self._guard("forms", effect.getForms) or []:
            for p in self._walk(form):
                for kind, e in self._slot_effects(p):
                    if e is target:     # the API hands out one wrapper per object
                        return [self._focus_entry(e, kind, p)]
                    sub = self._find_in(e, target, depth + 1)
                    if sub is not None:
                        return [self._focus_entry(e, kind, p)] + sub
        return None

    def _find_owner(self, target):
        """(layer, focus entries) for a generator / modifier of the active composition."""
        comp = self._tl.activeComposition if self._tl is not None else None
        if comp is None:
            return None
        for layer in comp.getLayers():
            chain = self._find_in(layer, target, 0)
            if chain:
                return layer, chain
        return None

    @Slot(int)
    def focusEffect(self, rid):
        """Open the generator / modifier of an effect row (tree or Properties) on its own."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "effect" or not row.effects or not _alive(row.effects[0]):
            return
        self._tag_sel = []

        def run():
            layer_index, entries = self._row_chain(row)
            entries.append(self._focus_entry(row.effects[0], row.static.get("effKind", "mod"), self._row_owner(row)))
            if layer_index is None:          # a row of the Properties: go deeper from where we are
                self._enter_focus(0, list(self._focus) + entries)
            else:
                self._enter_focus(layer_index, entries)
        self._guard("focusEffect", run)

    @Slot(int)
    def focusLevel(self, level):
        """A breadcrumb was clicked: 0 is the target itself, 1 the first effect below it..."""
        if level < 0 or level >= len(self._focus):
            return
        if level == 0:
            self._clear_focus()
        else:
            self._tag_sel = []
            self._focus = self._focus[:level]
            self._active_tabs = []
        self._rebuild_wanted = True
        self._poll()

    @Slot()
    def focusUp(self):
        """One level up in the breadcrumb."""
        self.focusLevel(len(self._focus) - 1)

    @Slot(int, str)
    def toggleLayerFlag(self, index, flag):
        """A switch on a layer's strip: visible, solo or locked."""
        if not (0 <= index < len(self._targets)) or flag not in ("visible", "solo", "locked"):
            return

        def run():
            p = self._targets[index].param(flag)
            p.setValue(not bool(p.getValues(INV)[0]), INV, 0, True)
        self._guard("toggle " + flag, run)
        self._refresh_overview()

    # ------------------------------------------------------------------ slots: values

    def _dim(self, row, dim):
        """The dimension an edit goes to: a separated Param's sub-row always edits its own."""
        sd = row.static.get("subDim") if row is not None else None
        return dim if sd is None else sd

    def _dims(self, row, p):
        sd = row.static.get("subDim")
        return (sd,) if sd is not None else tuple(range(p.numDimensions))

    def _coerce(self, row, value):
        """Turn the value QML sent into the type the row's editor stands for."""
        editor = row.static.get("editor")
        if editor == "num":
            return float(value)
        if editor in ("bool", "seg"):
            return bool(value)
        return str(value)

    def _write(self, param, value, dim):
        """Set a value the way the Inspector does: on a keyed dimension it sets a key at the
        current time, otherwise it sets the constant."""
        t = self._ptime(param) if param.hasKeyFrames(dim) else INV
        if value is True and param.getUniqueName() == "isAdjustmentLayer":
            # with the flag alone the composition renders black: see refresh_stack
            own = self._begin_macro("Adjustment layer")
            try:
                param.setValue(value, t, dim, True)
                refresh_stack(self._stack_comp or self._layers_comp())
            finally:
                if own:
                    self._end_macro()
            return
        param.setValue(value, t, dim, True)

    @Slot(int, int, "QVariant")
    def setValue(self, rid, dim, value):
        """An edit of a value row: write the value to dimension `dim` of every target's Param.
        One undo step when there are several targets."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "value":
            return
        if row.static.get("linkCtl"):
            return                  # a layer link is set through its field (setNewParent)
        if row.static.get("parentCtl") == "reset":
            self._set_reset_parent(bool(value))
            return
        if row.static.get("parentCtl") == "inherit":
            self._set_inherit(bool(value))
            return
        if row.key == "position/parenting/dimension":
            self._guard("dimension", self._switch_dimension, [t for t in self._targets if isinstance(t, Autograph.LayerBase)], bool(value))
            self._structural_edit()
            self._refresh_one(row)
            return

        def run():
            v = self._coerce(row, value)
            params = self._each_slot_param(row)
            own = len(params) > 1 and self._begin_macro("Edit %s" % row.static["label"])
            try:
                for p in params:
                    d = self._dim(row, dim)
                    if p.numDimensions > 1 and p.getDimensionMode() == DM.Single:
                        d = 0
                    self._write(p, v, d)
            finally:
                if own:
                    self._end_macro()
        try:
            run()
        except Exception as e:
            log("setValue %s failed:\n%s" % (row.static.get("label"), traceback.format_exc()))
            self.message.emit("%s: %s" % (row.static.get("label"), e))
        if row.static.get("structural"):
            self._structural_edit()
        self._refresh_one(row)

    def _refresh_one(self, row):
        """Read one Properties row's state again and tell QML when it changed."""
        if self._refresh_row(row):
            try:
                self._model.touch(self._model.rows.index(row), RowModel.StateRole)
            except ValueError:
                pass

    @Slot(int)
    def toggleKey(self, rid):
        """The keyframe button: add a keyframe at the current time, or remove the one that is
        there, on every target and every dimension the row stands for."""
        self._set_key(rid, None)

    @Slot(int, result=bool)
    def keyPaintBegin(self, rid):
        """The keyframe button is pressed: toggle it, and remember what it became for the rows
        the drag passes next (keyPaintRange). Everything until keyPaintEnd is one undo step.
        Returns whether the row now has a keyframe at the current time."""
        self._key_paint = None
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "value" or not row.static.get("canKey"):
            return False
        # only the undo step opened here is closed by keyPaintEnd, not one opened by someone else
        self._key_paint_own = self._begin_macro("Keyframes") or self._key_paint_own
        self._key_paint = self._set_key(rid, None)
        return bool(self._key_paint)

    @Slot(int, int)
    def keyPaintRange(self, first, last):
        """The drag started on a keyframe button passed the rows first..last of the list (by
        index, so rows scrolled out of sight count too): every value there that shows a
        keyframe button gets the same state."""
        if self._key_paint is None:
            return
        rows = self._model.rows
        lo, hi = max(0, min(first, last)), min(len(rows) - 1, max(first, last))
        for r in rows[lo:hi + 1]:
            if r.kind == "value" and not r.hidden and r.static.get("canKey") and not (r.state or {}).get("gen"):
                self._set_key(r.id, self._key_paint)

    @Slot()
    def keyPaintEnd(self):
        """The drag over the keyframe buttons is over: close the undo step keyPaintBegin
        opened."""
        self._key_paint = None
        if self._key_paint_own:
            self._key_paint_own = False
            self._end_macro()

    def _set_key(self, rid, on):
        """Add (on = True) or remove (False) the keyframe at the current time, or toggle it
        (None), on every target and every dimension the row stands for. Returns whether there
        is a keyframe afterwards, None when nothing could be done."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "value":
            return None
        result = [None]

        def run():
            params = self._each_slot_param(row)
            if not params:
                return
            first = params[0]
            t0 = self._ptime(first)
            on_key = all(first.getCurve(d).hasKeyFrameAtTime(t0) for d in self._dims(row, first))
            if on is not None:
                result[0] = bool(on)
                if on_key == bool(on):
                    return
            result[0] = not on_key
            own = self._begin_macro("%s keyframe" % ("Remove" if on_key else "Add"))
            try:
                for p in params:
                    t = self._ptime(p)
                    for d in self._dims(row, p):
                        curve = p.getCurve(d)
                        if on_key:
                            if curve.hasKeyFrameAtTime(t):
                                _with_undo(curve.removeKeyFrame, t)
                        elif not curve.hasKeyFrameAtTime(t):
                            p.setValue(curve.getValueAtTime(t), t, d, True)
            finally:
                if own:
                    self._end_macro()
        self._guard("toggleKey", run)
        self._refresh_one(row)
        return result[0]

    @Slot(int, int)
    def gotoKey(self, rid, direction):
        """Move the playhead to the previous (-1) or next (+1) keyframe of the row's Param."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "value" or self._tl is None:
            return

        def run():
            p = row.params[0]
            t = self._ptime(p)
            best = None
            for d in self._dims(row, p):
                curve = p.getCurve(d)
                k = curve.getNextKeyFrame(t) if direction > 0 else curve.getPreviousKeyFrame(t)
                kt = getattr(k, "time", None)
                if kt is None or kt == INV or abs(kt - t) < 1e-9:
                    continue
                if (direction > 0 and kt > t) or (direction < 0 and kt < t):
                    if best is None or abs(kt - t) < abs(best - t):
                        best = kt
            if best is not None:
                secs = self._tl.mapParamToTimelineTime(p, best)
                self._tl.currentTime = self._tl.secondsToTimecode(secs)
        self._guard("gotoKey", run)

    @Slot(int, int)
    def setDimensionMode(self, rid, mode):
        """Switch a multi-dimensional value between unified, separated and single."""
        row = self._rows_by_id.get(rid)
        if row is None or mode not in _MODES:
            return

        def run():
            params = [p for p in row.params if p is not None and _alive(p) and p.numDimensions > 1]
            own = len(params) > 1 and self._begin_macro("Dimension mode")
            try:
                for p in params:
                    p.setDimensionMode(_MODES[mode], True)
            finally:
                if own:
                    self._end_macro()
        self._guard("setDimensionMode", run)
        self._structural_edit()
        self._refresh_one(row)

    # ------------------------------------------------------------------ value context menu
    #
    # The Inspector's right-click menu is built in C++ and cannot be opened from a plugin. This
    # is our own, made of what the Python API can do.

    def _param_path(self, p):
        """A Param as (the effect it belongs to, the unique names from that effect down to it)."""
        parts = []
        cur = p
        for _ in range(32):
            parts.append(cur.getUniqueName())
            eff = cur.getParentEffect()
            if eff is not None:
                return eff, tuple(reversed(parts))
            cur = cur.getParentParam()
            if cur is None:
                break
        return None, ()

    def _default_values(self, p):
        """Default values of a Param, read from a freshly made object of the same kind
        (Param.resetToDefault does nothing from Python). None when no such object can be made."""
        try:
            eff, path = self._param_path(p)
            if eff is None:
                return None
            is_item = isinstance(eff, (Autograph.LayerBase, Autograph.Composition))
            kind = _cls(eff) if is_item else "%s|%s|%s" % (eff.getDisplayName(), eff.dataType, eff.dataTypeArity)
            key = (kind, path)
            if key in self._defaults:
                return self._defaults[key]
            # One fresh object per kind, kept for the session: an object made here and let go
            # at once has crashed Autograph 2027.1.
            fresh = _fresh_kept.get(kind)
            if fresh is None and is_item:
                fresh = type(eff)()
            elif fresh is None:
                for cid in self._class_ids(eff):
                    cand = make_effect(cid)
                    if cand is not None and cand.dataType == eff.dataType and cand.dataTypeArity == eff.dataTypeArity:
                        fresh = cand
                        break
            if fresh is not None:
                _fresh_kept[kind] = fresh
            vals = None
            if fresh is not None:
                q = _resolve(fresh, path)
                if q is not None and _cls(q) == _cls(p):
                    vals = list(q.getValues(0.0))
            self._defaults[key] = vals
            return vals
        except Exception:
            return None

    def _write_values(self, row, values, title):
        """values: {dimension: value}, written to every target's Param as one undo step."""
        params = self._each_slot_param(row)
        own = self._begin_macro(title)
        try:
            for p in params:
                single = p.numDimensions > 1 and p.getDimensionMode() == DM.Single
                for d, v in sorted(values.items()):
                    if d < p.numDimensions and not (single and d > 0):
                        self._write(p, v, d)
        finally:
            if own:
                self._end_macro()

    @Slot(int, result="QVariantList")
    def valueMenu(self, rid):
        """Entries of the right-click menu of a value row: [{label, arg, enabled, sep}]."""
        row = self._rows_by_id.get(rid)
        out = []
        if row is None or not row.params or not _alive(row.params[0]):
            return out
        if row.static.get("linkCtl"):
            return out              # a layer link: its field has "None" to clear it
        if row.kind != "value":
            # a custom parameter that is not a plain value (an image, a group): rename / remove
            if row.static.get("customTab") and row.kind in ("group", "info"):
                return [{"label": "Rename\u2026", "arg": "rename", "enabled": True, "sep": False},
                        {"label": "Remove parameter", "arg": "remove", "enabled": True, "sep": False}]
            return out

        def add(label, arg, enabled=True):
            out.append({"label": label, "arg": arg, "enabled": bool(enabled), "sep": False})

        def sep():
            if out and not out[-1]["sep"]:
                out.append({"label": "", "arg": "", "enabled": False, "sep": True})

        def run():
            """Build the entries for a value; each is offered greyed when it does not apply
            right now."""
            p, st, s = row.params[0], row.state, row.static
            editor = s.get("editor")
            if editor not in ("num", "bool", "string", "choice"):
                return
            whole = s.get("subDim") is None
            clip = self._clip
            add("Copy", "copy")
            add("Paste value", "paste", clip is not None and clip["editor"] == editor)
            # Autograph's own commands on the parameter's Timeline row; a composition's own
            # parameters have no row there
            native = self._tl is not None and not (self._targets and isinstance(self._targets[0], Autograph.Composition))
            src = clip["param"] if clip else None
            add("Paste as Shared", "pasteshared", native and clip is not None and _alive(src) and src is not p
                and _cls(src) == _cls(p) and (clip["dim"] is None) == whole)
            if s.get("canGen") and whole:
                ok = (clip is not None and clip["dim"] is None and clip["editor"] == editor and _alive(src)
                      and src is not p and src.numDimensions == p.numDimensions)
                add("Paste as link", "pastelink", ok)
                linked = False
                try:
                    linked = p.getDriverParam(0)[0] is not None
                except Exception:
                    pass
                if linked:
                    add("Remove link", "unlink")
            add("Unshare", "unshare", native and self._is_shared(row))
            sep()
            add("Reset to default", "reset", self._default_values(p) is not None)
            sep()
            if s.get("canKey"):
                key = st.get("key", 0)
                add("Remove keyframe" if key == 2 else "Set keyframe", "key", not st.get("gen"))
                add("Go to previous keyframe", "prevkey", key > 0)
                add("Go to next keyframe", "nextkey", key > 0)
                add("Remove animation", "clearanim", key > 0)
                sep()
            if st.get("nmods", 0) > 0:
                add("Remove all modifiers", "clearmods")
                sep()
            add("Show in timeline", "reveal", self._tl is not None)
            add("Expose as Composition Parameter", "expose", native)
            if s.get("customTab"):
                sep()
                add("Rename\u2026", "rename")
                add("Remove parameter", "remove")
        self._guard("valueMenu", run)
        return out

    # the entries of the value menu that go to every selected value when the row that was
    # clicked is one of several selected ones (the others act on that row alone)
    MENU_MULTI = ("reset", "paste", "pasteshared", "pastelink", "unlink", "unshare", "key", "clearanim",
                  "clearmods", "expose", "remove", "reveal")

    def _menu_rows(self, rid, arg):
        """The rows an entry of the value menu acts on: the clicked one, and with it every
        other selected value that offers the same entry right now."""
        rids = [rid]
        if rid in self._sel_rows and len(self._sel_rows) > 1 and arg in self.MENU_MULTI:
            for r in self._sel_rows:
                if r != rid and any(e["arg"] == arg and e["enabled"] for e in self.valueMenu(r)):
                    rids.append(r)
        return rids

    @Slot(int, str)
    def menuAction(self, rid, arg):
        """Run the entry of a value's right-click menu that was chosen (the args are the ones
        valueMenu gave). When the row is one of several selected values, the entry runs on
        every selected value that offers it, as one undo step."""
        rids = self._menu_rows(rid, arg)
        if len(rids) == 1:
            self._menu_action(rid, arg)
            return
        if arg == "remove":
            self.removeParams(rids)
            return
        if arg == "reveal":
            self._reveal_rows(rids)
            return
        if arg == "key":
            # all of them end up like the clicked one: with a keyframe here, or without
            on = self._rows_by_id[rid].state.get("key", 0) == 2
            rids = [r for r in rids if (self._rows_by_id[r].state.get("key", 0) == 2) == on]
        own = self._begin_macro("%s (%d values)" % (self.MENU_TITLES.get(arg, "Edit"), len(rids)))
        try:
            for r in rids:
                self._menu_action(r, arg)
        finally:
            if own:
                self._end_macro()

    MENU_TITLES = {"reset": "Reset", "paste": "Paste", "pasteshared": "Paste as shared", "pastelink": "Link",
                   "unlink": "Unlink", "unshare": "Unshare", "key": "Keyframe", "clearanim": "Remove animation",
                   "clearmods": "Remove modifiers", "expose": "Expose"}

    def _reveal_rows(self, rids):
        """Show in timeline, for several values: all their rows are revealed and selected."""
        if self._tl is None:
            return

        def run():
            rows = []
            for r in rids:
                row = self._rows_by_id.get(r)
                if row is None or row.kind != "value" or not row.params or not _alive(row.params[0]):
                    continue
                sd = row.static.get("subDim")
                trow = self._tl.getRow(row.params[0], sd if sd is not None else 0)
                self._tl.revealItem(trow)
                rows.append(trow)
            if rows:
                self._tl.setSelectedRows(rows)
        self._guard("reveal", run)

    def _menu_action(self, rid, arg):
        """One entry of the value menu on one row."""
        row = self._rows_by_id.get(rid)
        if row is not None and arg == "remove" and row.static.get("customTab"):
            self.removeParam(rid)
            return
        if row is None or row.kind != "value" or not row.params or not _alive(row.params[0]):
            return
        p = row.params[0]
        sd = row.static.get("subDim")
        label = row.static.get("fullLabel", row.static["label"])
        structural = False

        def run():
            nonlocal structural
            if arg == "reset":
                vals = self._default_values(p)
                if vals is not None:
                    dims = (sd,) if sd is not None else range(len(vals))
                    self._write_values(row, {d: vals[d] for d in dims if d < len(vals)}, "Reset %s" % label)
            elif arg == "key":
                self.toggleKey(rid)
            elif arg in ("prevkey", "nextkey"):
                self.gotoKey(rid, -1 if arg == "prevkey" else 1)
            elif arg == "clearanim":
                # The value at the current time is kept.
                for q in self._each_slot_param(row):
                    t = self._ptime(q)
                    for d in self._dims(row, q):
                        curve = q.getCurve(d)
                        if curve.getKeyFrameCount() > 0:
                            v = curve.getValueAtTime(t)
                            _with_undo(curve.clear)
                            q.setValue(v, INV, d, True)
            elif arg == "copy":
                stored = list(row.state.get("stored") or [])
                self._clip = {"vals": stored, "editor": row.static.get("editor"), "param": p, "dim": sd}
                try:
                    QGuiApplication.clipboard().setText(", ".join(str(v) for v in stored))
                except Exception:
                    pass
            elif arg == "paste":
                clip = self._clip
                if clip is not None and clip["editor"] == row.static.get("editor"):
                    vals = clip["vals"]
                    if sd is not None:
                        values = {sd: vals[0]}
                    elif len(vals) == 1 and row.static.get("nd", 1) > 1:
                        values = {d: vals[0] for d in range(row.static["nd"])}
                    else:
                        values = dict(enumerate(vals))
                    self._write_values(row, values, "Paste %s" % label)
            elif arg == "pastelink":
                src = self._clip["param"] if self._clip else None
                if _alive(src):
                    own = self._begin_macro("Link %s" % label)
                    try:
                        for q in self._each_slot_param(row):
                            if q is not src and q.numDimensions == src.numDimensions:
                                q.setDriverParam(src, -1, -1, True)
                    finally:
                        if own:
                            self._end_macro()
                    structural = True
            elif arg == "unlink":
                own = self._begin_macro("Unlink %s" % label)
                try:
                    for q in self._each_slot_param(row):
                        q.setDriverParam(None, -1, -1, True)
                finally:
                    if own:
                        self._end_macro()
                structural = True
            elif arg in ("pasteshared", "unshare", "expose"):
                why = self._row_command(row, arg)
                if why:
                    self.message.emit("%s: %s" % (label, why))
                structural = True
            elif arg == "clearmods":
                own = self._begin_macro("Remove modifiers of %s" % label)
                try:
                    for q in self._each_slot_param(row):
                        for d in self._mod_dims(q, q.numDimensions) or ():
                            if sd is not None and d != sd:
                                continue
                            lst = q.getModifiersList(d)
                            for i in reversed(range(lst.getNumModifiers() if lst is not None else 0)):
                                lst.removeModifier(i, True)
                finally:
                    if own:
                        self._end_macro()
                structural = True
            elif arg == "reveal" and self._tl is not None:
                trow = self._tl.getRow(p, sd if sd is not None else 0)
                self._tl.revealItem(trow)
                self._tl.setSelectedRows([trow])
            elif arg == "remove":
                self.removeParam(rid)
        try:
            run()
        except Exception as e:
            log("menu %s on %s failed:\n%s" % (arg, label, traceback.format_exc()))
            self.message.emit("%s: %s" % (label, e))
        if structural:
            self._structural_edit()
        elif arg in ("reset", "paste", "clearanim"):
            self._refresh_one(row)

    # ------------------------------------------------------------------ commands of the Timeline's row menu

    def _timeline_menu(self):
        """The bridge to the Timeline's own right-click menu, placed in the Timeline's
        window; None when the Timeline panel is not in the workspace. Made from Python like
        the Sources panel's bridge, so the panel's QML does not depend on it."""
        if self._tl_menu is None and not self._tl_menu_failed:
            comp = QQmlComponent(Autograph.app.getQmlEngine(), QUrl.fromLocalFile(TL_MENU_QML))
            obj = None if comp.isError() else comp.create()
            if obj is None:
                self._tl_menu_failed = True
                log("the bridge to the Timeline's menu did not load: %s" % comp.errorString())
                return None
            self._tl_menu_comp, self._tl_menu = comp, obj
        b = self._tl_menu
        if b is None:
            return None
        if not ap_native.alive(self._tl_item):
            self._tl_item = ap_native.find_timeline()
            b.setProperty("timelineItem", self._tl_item)
            if self._tl_item is not None:
                b.setParentItem(self._tl_item.window().contentItem())
        return b if self._tl_item is not None and b.property("ready") else None

    def _timeline_run(self, eid, pairs):
        """Run the entry ``eid`` of the Timeline's own menu on the rows of the (Param,
        dimension) pairs. Autograph builds that menu for the selected rows, so the rows are
        revealed and selected for the length of this call; the selection (and the scroll
        position) is what it was when the call returns, before any poll sees it. Returns ""
        or the reason it did not run."""
        tl = self._tl
        b = self._timeline_menu() if tl is not None else None
        if b is None:
            return "Autograph's Timeline panel is needed for this (a hidden tab is enough)."
        keep = list(tl.getSelectedRows())
        tree = scroll = None
        try:
            tree = b.property("tree")
            scroll = tree.property("contentY") if tree is not None else None
        except Exception:
            pass
        try:
            rows = []
            for p, d in pairs:
                r = tl.getRow(p, d)
                tl.revealItem(r)
                rows.append(r)
            tl.setSelectedRows(rows)
            why = QMetaObject.invokeMethod(b, "run", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", True), Q_ARG("QVariant", eid))
            return str(why or "")
        except Exception:
            log("Timeline command %s failed:%s%s" % (eid, NL, traceback.format_exc()))
            return "the Timeline has no row for it (is its composition the one open there?)"
        finally:
            try:
                tl.setSelectedRows(keep)
                if scroll is not None:
                    tree.setProperty("contentY", scroll)
            except Exception:
                log("could not put the Timeline's selection back:%s%s" % (NL, traceback.format_exc()))

    def _row_pairs(self, p, sd):
        """The Timeline rows of a Param as (Param, dimension): its own row, or every
        dimension's row when it is shown separated."""
        if sd is not None:
            return [(p, sd)]
        try:
            if p.numDimensions > 1 and p.getDimensionMode() == DM.Separated:
                return [(p, d) for d in range(p.numDimensions)]
        except Exception:
            pass
        return [(p, 0)]

    def _is_shared(self, row):
        """True when a value of the row shares its value with another Param (Autograph's
        "shared" paste)."""
        for q in self._each_slot_param(row):
            for d in self._dims(row, q):
                try:
                    if q.getSharedParams(d):
                        return True
                except Exception:
                    pass
        return False

    def _row_command(self, row, arg):
        """Paste as Shared, Unshare, Expose as Composition Parameter: Autograph's own
        commands (Param.shareParamWith does nothing, exposing has no API), each one undo step
        of Autograph's. "Paste as Shared" first runs Autograph's Copy on the row that this
        panel's Copy remembered, which replaces what Autograph had copied."""
        sd = row.static.get("subDim")
        pairs = [x for q in self._each_slot_param(row) for x in self._row_pairs(q, sd)]
        if arg == "pasteshared":
            clip = self._clip
            src = clip["param"] if clip else None
            if not _alive(src):
                return "nothing was copied."
            pairs = [x for x in pairs if x[0] is not src]
            if not pairs:
                return "a parameter cannot be shared with itself."
            return self._timeline_run("copy", self._row_pairs(src, clip["dim"])) or self._timeline_run("pasteShared", pairs)
        return self._timeline_run(TL_COMMANDS[arg], pairs)

    # ------------------------------------------------------------------ slots: generators and modifiers

    def _slot_param(self, row):
        if row is None or not row.params or not _alive(row.params[0]):
            return None
        return row.params[0]

    @Slot(int, result="QVariantMap")
    def slotInfo(self, rid):
        """Everything the generator/modifier popup needs. Reads the modifier lists, which for a
        multi-dimensional Param is only done here, on request."""
        row = self._rows_by_id.get(rid)
        p = self._slot_param(row)
        info = {"ok": False, "label": row.static["label"] if row else "", "dims": [], "slotType": "",
                "gens": [], "mods": [], "canGen": False, "canMod": False}
        if p is None:
            return info

        def run():
            """Fill `info`: the dimensions the popup offers, the kind of slot, and what is
            applied in each dimension."""
            nd = p.numDimensions
            mode = p.getDimensionMode().value if nd > 1 else MODE_SINGLE
            separated = nd > 1 and mode == MODE_SEPARATED
            labels = row.static.get("dimLabels") or ["X", "Y", "Z", "W"]
            dims = list(range(nd)) if separated else [0]
            if row.static.get("subDim") is not None:
                dims = [row.static["subDim"]]
                info["label"] = row.static.get("fullLabel", info["label"])
            info["dims"] = [{"dim": d, "label": labels[d] if separated and d < len(labels) else ""} for d in dims]
            info["slotType"] = self._slot_type(p, mode)
            info["canGen"] = bool(row.static.get("canGen")) and bool(info["slotType"])
            info["canMod"] = bool(row.static.get("canMod")) and bool(info["slotType"])
            self._mark_read(p)
            for d in dims:
                gname = self._gen_name(p, d)
                if gname:
                    info["gens"].append({"dim": d, "index": 0, "name": gname,
                                         "icon": effect_icon("gen", gname, _dtype(p)) or source_icon(self._guard("source", p.getGeneratorEffect, d))})
                lst = p.getModifiersList(d)
                if lst is not None:
                    for i, m in enumerate(lst.getModifiers()):
                        info["mods"].append({"dim": d, "index": i, "name": m.getDisplayName(),
                                             "enabled": bool(m.enabled),
                                             "icon": _eff_icon("mod", m)})
            if row.kind == "masks":     # the popup adds one more mask, it does not replace what is there
                info["gens"], info["mods"] = [], []
            info["driven"] = bool(row.state.get("driven"))
            info["layerImageId"] = LAYER_IMAGE_ID if info["slotType"] == "Image" else ""
            info["ok"] = True
        self._guard("slotInfo", run)
        return info

    @Slot(str, str, result="QVariantMap")
    def catalog(self, kind, slot_type):
        """The generators or modifiers that fit a slot, for the add list; `loading` is true
        while their names are still being looked up."""
        if not slot_type:
            return {"entries": [], "loading": False}
        entries, loading = self._catalog.entries(kind, slot_type)
        return {"entries": entries, "loading": loading}

    def _each_slot_param(self, row):
        return [p for p in row.params if p is not None and _alive(p)]

    @Slot(int, int, str)
    def setGenerator(self, rid, dim, class_id):
        """Put a generator of this class on the row's value, in every target ("" removes what is
        there, a link to another Param included). One undo step."""
        row = self._rows_by_id.get(rid)
        if self._slot_param(row) is None:
            return
        if row.kind == "masks":
            self._add_mask_effect(row, class_id)
            return
        dim = self._dim(row, dim)

        def run():
            params = self._each_slot_param(row)
            own = self._begin_macro("Set generator")
            refused = 0
            try:
                for p in params:
                    eff = make_effect(class_id) if class_id else None
                    if class_id and eff is None:
                        refused += 1
                        continue
                    if eff is not None and not p.canSetGeneratorEffect(eff, dim):
                        refused += 1
                        continue
                    if eff is None:
                        try:    # a link to another Param is removed through the driver
                            if p.getDriverParam(dim)[0] is not None:
                                p.setDriverParam(None, -1, -1, True)
                        except Exception:
                            pass
                    p.setGeneratorEffect(eff, dim, True)
            finally:
                if own:
                    self._end_macro()
            if refused:
                self.message.emit("The generator does not fit %s in its current dimension mode." % row.static["label"])
        self._guard("setGenerator", run)
        self._structural_edit()

    @Slot(int)
    def openCurveEditor(self, rid):
        """The curve button of a curve value (a Color Curves channel, a Remap Curve): show its
        curve in Autograph's curve editor. The editor draws the rows selected in the Timeline,
        so the value's row is selected there; an Outliner that is showing switches to its curve
        editor, otherwise the Timeline panel itself does."""
        import ap_live
        row = self._rows_by_id.get(rid)
        p = row.params[0] if row is not None and row.params else None
        tl = self._tl
        if p is None or not _alive(p) or tl is None:
            self.message.emit("Autograph's Timeline panel is needed for this (a hidden tab is enough).")
            return
        ol = ap_live.get("outliner")
        shown = ol is not None and getattr(ol, "_active", False) and hasattr(ol, "showCurveEditor")
        if shown:
            self._guard("curve editor", ol.showCurveEditor)

        def select():
            r = tl.getRow(p, 0)
            self._keep_rows = [r]
            tl.revealItem(r)
            tl.setSelectedRows([r])
            return True
        if not self._guard("curve row", select):
            self.message.emit("The Timeline does not list this value.")
            return
        if not shown:
            b = self._timeline_menu()
            if b is None:
                self.message.emit("Autograph's Timeline panel is needed for this (a hidden tab is enough).")
            else:
                QMetaObject.invokeMethod(b, "showCurves")

    @Slot(int, int, str)
    def addModifier(self, rid, dim, class_id):
        """Add a modifier of this class to the end of the value's modifier list, in every
        target. One undo step."""
        row = self._rows_by_id.get(rid)
        if self._slot_param(row) is None:
            return
        dim = self._dim(row, dim)

        def run():
            params = self._each_slot_param(row)
            own = self._begin_macro("Add modifier")
            refused = 0
            try:
                for p in params:
                    self._mark_read(p)
                    lst = p.getModifiersList(dim)
                    eff = make_effect(class_id)
                    if lst is None or eff is None:
                        refused += 1
                        continue
                    before = lst.getNumModifiers()
                    lst.addModifier(eff, True)
                    if lst.getNumModifiers() <= before:   # addModifier has no useful return
                        refused += 1
            finally:
                if own:
                    self._end_macro()
            if refused:
                self.message.emit("The modifier was not accepted by %s in its current dimension mode." % row.static["label"])
        self._guard("addModifier", run)
        self._structural_edit()

    @Slot(int, int, int)
    def removeModifier(self, rid, dim, index):
        """Remove the index-th modifier of the value's list, in every target."""
        row = self._rows_by_id.get(rid)
        if self._slot_param(row) is None:
            return
        dim = self._dim(row, dim)

        def run():
            params = self._each_slot_param(row)
            own = len(params) > 1 and self._begin_macro("Remove modifier")
            try:
                for p in params:
                    lst = p.getModifiersList(dim)
                    if lst is not None and 0 <= index < lst.getNumModifiers():
                        lst.removeModifier(index, True)
            finally:
                if own:
                    self._end_macro()
        self._guard("removeModifier", run)
        self._structural_edit()

    @Slot(int, bool)
    def setAllModifiersEnabled(self, rid, enabled):
        """The FX toggle: enable or disable every modifier on the row's Param."""
        row = self._rows_by_id.get(rid)
        if self._slot_param(row) is None:
            return

        def run():
            """Switch the value's whole modifier list on or off (the list's own switch, so that
            the modifiers keep their own on / off state)."""
            own = self._begin_macro("Toggle modifiers")
            try:
                for p in self._each_slot_param(row):
                    nd = p.numDimensions
                    separated = nd > 1 and p.getDimensionMode() == DM.Separated
                    dims = range(nd) if separated else (0,)
                    if row.static.get("subDim") is not None:
                        dims = (row.static["subDim"],)
                    for d in dims:
                        lst = p.getModifiersList(d)
                        if lst is None:
                            continue
                        # the list's own switch: single modifiers keep their own state
                        self._set_effect_enabled(lst, enabled)
            finally:
                if own:
                    self._end_macro()
        self._guard("setAllModifiersEnabled", run)

    def _set_effect_enabled(self, eff, enabled):
        """Switch an effect or a modifier list on or off: through its "enabled" Param (one
        undo step) when it has one, else through the attribute."""
        p = eff.param("enabled")
        if p is not None:
            p.setValue(bool(enabled), INV, 0, True)
        else:
            eff.enabled = bool(enabled)

    @Slot(int, bool)
    def setEffectEnabled(self, rid, enabled):
        """The FX button of a generator's or modifier's row: switch that effect on or off, in
        every target."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "effect":
            return

        def run():
            effs = [e for e in row.effects if _alive(e)]
            own = len(effs) > 1 and self._begin_macro("Toggle effect")
            try:
                for e in effs:
                    self._set_effect_enabled(e, enabled)
            finally:
                if own:
                    self._end_macro()
        self._guard("setEffectEnabled", run)
        if row in self._model.rows:
            self._refresh_one(row)
        else:
            # A row of the selection overview: its state must go through the tree's own
            # refresh, or the tree is never told and the button keeps its old look.
            try:
                i = self._tree.rows.index(row)
            except ValueError:
                return
            if self._refresh_tree_row(row):
                self._tree.touch(i, RowModel.StateRole)

    @Slot(int)
    def removeEffect(self, rid):
        """The remove button of an effect's row: clear the generator, or remove that modifier."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "effect":
            return
        owner = self._rows_by_id.get(row.static["owner"])
        if owner is None:
            return
        if row.static["effKind"] == "gen":
            self.setGenerator(owner.id, row.static["dim"], "")
        else:
            self.removeModifier(owner.id, row.static["dim"], row.static["index"])

    @Slot(int, result="QVariantList")
    def projectSources(self, rid):
        """Project items that can feed an image input, for the left list of the generator popup."""
        row = self._rows_by_id.get(rid)
        p = self._slot_param(row)
        out = []
        if p is None or _dtype(p) != "Image":
            return out

        def run():
            """List every project item that can be a source, except the selected objects
            themselves."""
            icons = MEDIA_ICONS
            for item in self._project().getAllProjectItems():
                eff = item.getMainEffectInstance()
                if eff is None or not item.getUniqueName():
                    continue
                if any(eff.getUniqueName() == t.getUniqueName() and _cls(eff) == _cls(t) for t in self._targets):
                    continue
                is_comp = isinstance(eff, Autograph.Composition)
                out.append({"id": item.getUniqueName(), "name": item.getDisplayName(),
                            "icon": icons + ("Composition" if is_comp else "Video")})
            out.sort(key=lambda e: e["name"].lower())
            out.extend(self._asset_sources())
        self._guard("projectSources", run)
        return out

    def _asset_sources(self):
        """Autograph's built-in footage (2027.1) for the generator popup's source list: the
        files of its assets folder that are pictures or films, marked ``asset`` so that the
        popup lists them below the project's own sources, under a heading that folds."""
        base = assets_dir()
        out = []
        if base:
            for name in sorted(os.listdir(base), key=str.lower):
                stem, ext = os.path.splitext(name)
                if ext.lower() in ASSET_IMAGE_TYPES:
                    film = ext.lower() in (".mp4", ".mov")
                    out.append({"id": ASSET_PREFIX + name, "name": stem.replace("_", " "), "asset": True,
                                "icon": MEDIA_ICONS + ("Video" if film else "Raster_Still_Image")})
        return out

    def _asset_item(self, name):
        """The project item of a built-in asset: the one that already reads that file, else
        the file is imported (into the project's root, as one undo step with what follows)."""
        base = assets_dir()
        path = os.path.join(base, os.path.basename(name)) if base else ""
        if not path or not os.path.isfile(path):
            return None
        project = self._project()
        for item in project.getAllProjectItems():
            try:
                if item.getFilePath() and _same_file(item.getFilePath(), path):
                    return item
            except Exception:
                continue
        eff = project.importFootage(path, False, None, True)
        item = eff.getProjectItem() if eff is not None else None
        if item is not None:
            try:
                item.setDisplayName(os.path.splitext(os.path.basename(path))[0].replace("_", " "))
            except Exception:
                pass
        return item

    def _dropped_layer(self):
        """The layer a drop on a slot button brings: what the Outliner said it drags, else
        the first layer selected in the Timeline (a drag from the Timeline drags those)."""
        if DRAGGED["layers"] and time.monotonic() - DRAGGED["time"] < DRAG_MAX_AGE:
            layers, DRAGGED["layers"] = DRAGGED["layers"], []
            for layer in layers:
                if _alive(layer):
                    return layer
        try:
            tl = self._tl or self._project().getLastFocusedTimelinePanel()
            for r in (tl.getSelectedRows() if tl is not None else []):
                eff = r.model[0]
                if isinstance(eff, Autograph.LayerBase):
                    return eff
        except Exception:
            pass
        return None

    def _layers_comp(self):
        """The composition whose layers a Layer Image can point at: the one the targets are
        in (the Timeline's, unless they were picked elsewhere)."""
        tl = self._tl or self._project().getLastFocusedTimelinePanel()
        comp = tl.activeComposition if tl is not None else None
        layer = next((t for t in self._targets if isinstance(t, Autograph.LayerBase) and _alive(t)), None)
        if layer is None:
            return comp
        cands = [comp] if comp is not None else []
        for item in self._project().getAllProjectItems():
            eff = item.getMainEffectInstance()
            if isinstance(eff, Autograph.Composition) and eff is not comp:
                cands.append(eff)
        for c in cands:
            try:
                if c.getLayerIndex(layer) >= 0 and c.getLayerByUniqueName(layer.getUniqueName()) is not None:
                    return c
            except Exception:
                pass
        return comp

    @Slot(int, result="QVariantList")
    def layerSources(self, rid):
        """Layers of the same composition, for the generator popup's layer list (the button
        on its "Layer Image" entry): [{id, name: "003 | Grid", color, order}], top layer first."""
        row = self._rows_by_id.get(rid)
        p = self._slot_param(row)
        out = []
        if p is None or _dtype(p) != "Image":
            return out

        def run():
            """List the layers of the same composition, top layer first, except the ones the row
            belongs to."""
            comp = self._layers_comp()
            if comp is None:
                return
            own = {t.getUniqueName() for t in self._targets if isinstance(t, Autograph.LayerBase) and _alive(t)}
            eff = _owning_effect(p)
            if isinstance(eff, Autograph.LayerBase):
                own.add(eff.getUniqueName())
            layers = list(comp.getLayers())
            for layer in layers:
                u = layer.getUniqueName()
                if not u or u in own:
                    continue
                color = "#808080"
                try:
                    c = layer.param("uiColor").getValues(INV)
                    color = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v * 255)))) for v in c[:3])
                except Exception:
                    pass
                number = len(layers) - layer.getIndexInComposition()
                out.append({"id": u, "name": "%03d  |  %s" % (number, layer.getDisplayName()), "color": color, "order": number})
            out.sort(key=lambda e: e["order"])
        self._guard("layerSources", run)
        return out

    @Slot(int, int, str)
    def setLayerImageFrom(self, rid, dim, layer_id):
        """The popup's layer list: a Layer Image linked to that layer of the composition."""
        layer = None
        try:
            comp = self._layers_comp()
            layer = comp.getLayerByUniqueName(layer_id) if comp is not None else None
        except Exception:
            log("setLayerImageFrom: no layer %s:%s%s" % (layer_id, NL, traceback.format_exc()))
        row = self._rows_by_id.get(rid)
        if layer is not None and row is not None and row.kind == "masks":
            self._add_mask_layers(row, [layer])
        elif layer is not None:
            self._link_layer(rid, dim, layer)

    @Slot(int, int)
    def setLayerImage(self, rid, dim):
        """A layer was dropped on a slot button."""
        layer = self._dropped_layer()
        if layer is None:
            self.message.emit("Select the layer to reference in the Timeline or the Outliner, then drag it here.")
            return
        self._link_layer(rid, dim, layer)

    def _link_layer(self, rid, dim, layer):
        """On an image input (a source, a mask) the slot gets a Layer Image generator set to
        "Linked Layer" and pointing at the layer, showing its source with its effects. On a
        transform the layer becomes the parent."""
        row = self._rows_by_id.get(rid)
        if self._slot_param(row) is None:
            return
        dim = self._dim(row, dim)

        def as_parent(p):
            """On a transform: make the dropped layer the parent (in the tree as well), keeping
            the layer where it is on screen (ap_parent)."""
            owner = p.getParentEffect()
            if not isinstance(owner, Autograph.LayerBase) or owner.getUniqueName() == layer.getUniqueName():
                return False
            comp = self._layers_comp()
            if p.getUniqueName() not in ("transform", "transform3D"):
                return False
            # With Reset Parent ticked, the dropped layer becomes the New Parent (the tick
            # and the tree place stay); otherwise it becomes the parent in the tree as well.
            # The link goes onto the transform the layer uses (2D or 3D), whichever of the
            # two rows took the drop.
            ap_parent.use_comp(comp)
            if not ap_parent.set_parent(owner, layer):
                return False
            if comp is not None and not ap_parent.is_reset(comp, owner):
                ap_parent.places(comp).pop(owner.getUniqueName(), None)
                ap_parent.UNLINKED.get(comp.getUniqueName(), set()).discard(owner.getUniqueName())
            return True

        def as_image(p):
            """On an image input: a Layer Image generator that is linked to the dropped layer."""
            gen = make_effect(LAYER_IMAGE_ID)
            if gen is None or not p.canSetGeneratorEffect(gen, dim):
                return False
            p.setGeneratorEffect(gen, dim, True)
            g = p.getGeneratorEffect(dim)
            link = g.param("layer")
            if link is None or not link.canSetGeneratorEffect(layer, 0):
                return False
            link.setGeneratorEffect(layer, 0, True)
            # The generator's defaults are "Previous Layer" and "Post Blend": without these two
            # it ignores the link (the values are the entry IDs of the generator's two dropdowns).
            for name, value in (("layerSource", "LinkedLayer"), ("which", "SourceWithEffects")):
                try:
                    g.param(name).setValue(value, INV, 0, True)
                except Exception:
                    log("layer image: setting %s=%s failed:%s%s" % (name, value, NL, traceback.format_exc()))
            return True

        def run():
            """Do one or the other for every target's Param, as one undo step."""
            own = self._begin_macro("Drop layer")
            done = 0
            try:
                for p in self._each_slot_param(row):
                    if _cls(p) in TRANSFORM_CLASSES:
                        done += 1 if as_parent(p) else 0
                    else:
                        done += 1 if as_image(p) else 0
            finally:
                if own:
                    self._end_macro()
            if not done:
                self.message.emit("This input does not take a layer.")
        self._guard("link layer", run)
        self._structural_edit()

    # ------------------------------------------------------------------ the mask box
    # The list at the top of a 2D layer's Mask tab (qml/components/MaskBox.qml): every mask of the
    # layer with its switch, its picture and the way it masks. What a mask is made of, and every
    # edit of the list, is ap_masks. With several layers selected the box shows the primary's
    # masks; a new mask goes onto every one of them, and any other edit onto those that have the
    # same mask at the same place.

    MASK_SWITCHES = {"on": "enableMask", "invert": "invertMask", "follow": "transformMask"}
    MASK_END = -2       # "at the end of the list", where QML names a place in it

    @Slot(result=float)
    def maskHeight(self):
        """The height of the box's list (px at 100 % UI scale): three lines, or what the user
        dragged it to. One height for every layer."""
        return float(self._mask_height)

    @Slot(float)
    def setMaskHeight(self, height):
        """Remember the height of the box's list (kept in the workspace)."""
        self._mask_height = max(MASK_HEIGHT_MIN, min(MASK_HEIGHT_MAX, float(height)))

    def _add_mask_box(self, rows, layer, section):
        if _child(layer, "mask") is None:
            return
        row = self._new_row(rows, "masks", 0, section, "mask/box", {
            "label": "Masks", "filterLabel": "Masks", "canGen": True, "canMod": False, "nd": 1,
            "owner": layer.getUniqueName(),       # QML keeps the selected lines by it
            "modes": [{"id": m[0], "label": m[1], "icon": APP_ICONS + m[4]} for m in ap_masks.MODES],
            "channels": [{"id": c[0], "label": c[1]} for c in ap_masks.CHANNELS]})
        row.params = [_child(t, "mask") if isinstance(t, Autograph.Layer2D) else None for t in self._targets]

    def _mask_option(self, layer, name):
        group = _child(layer, "maskOptions")
        return _child(group, name) if group is not None else None

    def _mask_source(self, entry, comp):
        """How the box writes what an entry shows: {name, icon, color, dead, shown}. ``dead``: the
        layer was deleted (Autograph then renders nothing of the masked layer). ``shown``: whether
        that layer itself is visible (None when the entry is no layer)."""
        out = {"name": "", "icon": "", "color": "", "dead": False, "shown": None}
        if entry.kind == "modifier":
            out.update(name=entry.effect.getDisplayName(), icon=_eff_icon("mod", entry.effect))
            return out
        g = entry.source
        if g is None:
            out.update(name="(no picture)", dead=True)
            return out
        out.update(name=g.getDisplayName() or "Link", icon=source_icon(g))
        if ap_masks.is_layer_image(g) and str(g.param("layerSource").getValues(INV)[0]) == "LinkedLayer":
            layer = ap_masks.linked_layer(g)
            if not _alive(layer):
                out.update(name="(deleted layer)", dead=True)
                return out
            out["name"] = layer.getDisplayName()
            if comp is not None and comp.getLayerByUniqueName(layer.getUniqueName()) is not None:
                out["name"] = "%03d  |  %s" % (comp.getNumLayers() - layer.getIndexInComposition(), out["name"])
            c = layer.param("uiColor").getValues(INV)
            out["color"] = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v * 255)))) for v in c[:3])
            out["shown"] = bool(layer.param("visible").getValues(INV)[0])
        return out

    def _masks_state(self, row):
        """The list as QML draws it, and the three switches of the layer's mask as a whole."""
        p = row.params[0]
        if not _alive(p):
            return None
        comp = self._layers_comp()

        def listed(q):
            out = []
            for e in ap_masks.entries(q):
                mode = next((m[1] for m in ap_masks.MODES if m[0] == e.mode), hints.humanize(e.mode) if e.mode else "")
                out.append(dict(self._mask_source(e, comp), at=e.at, kind=e.kind, on=e.enabled, mode=e.mode, modeLabel=mode,
                                modeIcon=next((APP_ICONS + m[4] for m in ap_masks.MODES if m[0] == e.mode), ""),
                                channel=e.channel, channelLabel=next((c[1] for c in ap_masks.CHANNELS if c[0] == e.channel), "")))
            return out
        everyone = ap_masks.follows_all(self._targets[0])

        def listed(q, listed=listed):
            out = listed(q)
            for m, e in zip(out, ap_masks.entries(q)):
                m["follow"] = e.kind == "mask" and (everyone or e.follow)
            return out
        masks = listed(p)
        state = {"masks": masks, "mixed": any(listed(q) != masks for q in row.params[1:] if _alive(q))}
        for key, name in self.MASK_SWITCHES.items():
            q = self._mask_option(self._targets[0], name)
            state[key] = bool(q.getValues(INV)[0]) if q is not None else False
        return state

    def _mask_edit(self, row, title, fn, rebuild=True):
        """Run fn(layer, its mask Param) for every target, as one undo step."""
        def run():
            own = self._begin_macro(title)
            try:
                for t, p in zip(self._targets, row.params):
                    if _alive(t) and _alive(p):
                        fn(t, p)
            except ValueError:
                # a switch or a mode with keyframes: Autograph wants a time for those
                log("%s failed:%s%s" % (title, NL, traceback.format_exc()))
                self.message.emit("%s: Autograph refused this. A value with keyframes is edited in the rows below." % title)
            finally:
                if own:
                    self._end_macro()
        self._guard(title, run)
        if rebuild:
            self._structural_edit()
        else:
            self._refresh_one(row)

    def _mask_twin(self, row, at, p):
        """Whether the mask Param ``p`` has the primary's entry ``at`` as well."""
        def look(q):
            e = next((x for x in ap_masks.entries(q) if x.at == at), None)
            return (e.kind, self._mask_source(e, None)["name"]) if e is not None else None
        mine = look(row.params[0])
        return mine is not None and (p is row.params[0] or look(p) == mine)

    def _mask_row(self, rid):
        row = self._rows_by_id.get(int(rid))
        return row if row is not None and row.kind == "masks" and self._slot_param(row) is not None else None

    def _mask_before(self, row, p, before):
        """The entry of ``p`` that a new one goes in front of (None: the end): the primary's
        entry ``before`` where this layer has it too."""
        return before if before != self.MASK_END and self._mask_twin(row, before, p) else None

    def _add_masks(self, row, title, pictures, before, follow):
        """Add masks to every target. ``pictures(layer)``: [(picture, name)] for that layer.
        ``follow``: whether the new masks move with the layer they mask. Returns which
        of the pictures (by their place in the list) mask a layer now."""
        refused, used = [], set()

        def one(layer, p):
            place = self._mask_before(row, p, before)
            for i, (picture, name) in enumerate(pictures(layer)):
                if not ap_masks.takes(p, picture):
                    refused.append(name)
                    continue
                at = ap_masks.add(p, picture, name, place, layer=layer, follow=follow)
                used.add(i)
                if place is not None:
                    place = at + 1
        self._mask_edit(row, title, one)
        if refused:
            self.message.emit("%s cannot mask this layer: it uses the layer itself." % ", ".join(sorted(set(refused))))
        return used

    def _add_mask_layers(self, row, layers, before=MASK_END):
        """Layers become masks, each as a Layer Image linked to it, and are hidden: a mask is there
        to be looked through. They stay where they are on screen, also when the masked layer moves
        (Transform Mask goes off with the first of them)."""
        own = {t.getUniqueName() for t in self._targets if isinstance(t, Autograph.LayerBase)}
        comp = self._layers_comp()
        # by name: two wrappers of one layer are not the same Python object
        usable = [x for x in layers if _alive(x) and isinstance(x, Autograph.Layer2D) and comp is not None
                  and x.getUniqueName() not in own and comp.getLayerByUniqueName(x.getUniqueName()) is not None]
        if not usable:
            self.message.emit("Only other 2D layers of the same composition can mask a layer.")
            return
        own_step = self._begin_macro("Add mask")
        try:
            used = self._add_masks(row, "Add mask", lambda _t: [(ap_masks.layer_picture(x), x.getDisplayName()) for x in usable], before, False)
            for i, x in enumerate(usable):
                if i in used:
                    self._guard("hide the mask's layer", x.param("visible").setValue, False, INV, 0, True)
        finally:
            if own_step:
                self._end_macro()

    def _add_mask_items(self, row, names, before=MASK_END):
        """Project items (by unique name, or a built-in asset) become masks."""
        comp = self._layers_comp()
        own_step = self._begin_macro("Add mask")
        try:
            items = []
            for name in names:
                item = self._asset_item(name[len(ASSET_PREFIX):]) if name.startswith(ASSET_PREFIX) else self._project().getItemByName(name)
                eff = item.getMainEffectInstance() if item is not None else None
                if eff is not None and isinstance(eff, Autograph.Composition) and comp is not None \
                        and eff.getUniqueName() == comp.getUniqueName():
                    self.message.emit("A composition cannot mask one of its own layers.")
                elif eff is not None:
                    items.append((item, item.getDisplayName()))
            if items:
                self._add_masks(row, "Add mask", lambda _t: items, before, True)
        finally:
            if own_step:
                self._end_macro()

    def _add_mask_effect(self, row, class_id):
        """A generator chosen in the popup becomes a mask."""
        def fresh(_layer):
            eff = make_effect(class_id)
            return [(eff, eff.getDisplayName())] if eff is not None else []
        if class_id:
            self._add_masks(row, "Add mask", fresh, self.MASK_END, True)

    @Slot(int, int)
    def dropMaskLayers(self, rid, before):
        """Layers were dropped on the box, in front of the entry ``before`` (MASK_END: at the
        end). Which ones: what the Outliner said it drags, else the Timeline's selection."""
        row = self._mask_row(rid)
        if row is None:
            return
        layers = []
        if DRAGGED["layers"] and time.monotonic() - DRAGGED["time"] < DRAG_MAX_AGE:
            layers, DRAGGED["layers"] = list(DRAGGED["layers"]), []
            # layer names repeat between compositions: the drag has to come out of this one
            here, there = self._layers_comp(), DRAGGED.get("comp")
            if _alive(there) and here is not None and there.getUniqueName() != here.getUniqueName():
                layers = []
        elif self._tl is not None:
            layers = [r.model[0] for r in self._guard("selected rows", self._tl.getSelectedRows) or []]
        self._guard("dropMaskLayers", self._add_mask_layers, row, layers, before)

    @Slot(int, int, str)
    def dropMaskSource(self, rid, before, drag_text):
        """Sources from the Sources or the Project panel were dropped on the box. Added a moment
        later, as in dropSource."""
        def run():
            row = self._mask_row(rid)
            if row is None:
                return
            items = [i for i in self._dragged_items(drag_text) if i.getMainEffectInstance() is not None]
            if items:
                self._add_mask_items(row, [i.getUniqueName() for i in items], before)
            else:
                self.message.emit("This drag holds nothing that can be a mask.")
        QTimer.singleShot(0, lambda: self._guard("dropMaskSource", run))

    def _mask_many(self, row, title, ats, fn, rebuild=True):
        """Run fn(layer, mask Param, [at...]) for every target that has all these entries of the
        primary's, as one undo step. A picture put straight onto the Param gets its Merge first,
        and the places are counted from there."""
        ats = sorted({int(a) for a in ats})
        if not ats:
            return

        def one(layer, p):
            if not all(self._mask_twin(row, a, p) for a in ats):
                return
            grew = ap_masks.own(p) if ap_masks.GENERATOR in ats or len(ats) > 1 else 0
            fn(layer, p, [a + grew for a in ats] if grew else ats)
        self._mask_edit(row, title, one, rebuild=rebuild or ap_masks.GENERATOR in ats)

    @Slot(int, "QVariantList", str, "QVariant")
    def setMasks(self, rid, ats, what, value):
        """Change masks (the selected ones of the box, or one): ``what`` is "on" (true / false),
        "mode" or "channel" (an id of ap_masks.MODES / CHANNELS), or "follow" (true: they move
        with the masked layer)."""
        row = self._mask_row(rid)
        if row is None or what not in ("on", "mode", "channel", "follow"):
            return
        if what == "follow":
            def fn(layer, p, places):
                for a in places:
                    ap_masks.set_follow(layer, p, a, bool(value))
            self._mask_many(row, "Mask follows the layer", ats, fn)
            return
        title, edit = {"on": ("Switch mask", ap_masks.set_enabled), "mode": ("Mask mode", ap_masks.set_mode),
                       "channel": ("Mask channel", ap_masks.set_channel)}[what]

        def fn(_layer, p, places):
            for a in places:
                edit(p, a, value)
        self._mask_many(row, title, ats, fn, rebuild=what == "channel" or len(list(ats)) > 1)

    @Slot(int, int, str, "QVariant")
    def setMask(self, rid, at, what, value):
        """setMasks for one mask."""
        self.setMasks(rid, [at], what, value)

    @Slot(int, "QVariantList")
    def removeMasks(self, rid, ats):
        """The remove button, for the selected masks or one. A layer that was a mask's picture
        stays hidden."""
        row = self._mask_row(rid)
        if row is None:
            return
        gone = [m for m in row.state.get("masks", []) if m["at"] in [int(a) for a in ats]]

        def fn(_layer, p, places):
            for a in sorted(places, reverse=True):
                ap_masks.remove(p, a)
        self._mask_many(row, "Remove mask", ats, fn)
        hidden = [m["name"].split("|")[-1].strip() for m in gone if m["shown"] is False]
        if hidden:
            self.message.emit("%s still hidden: show with the eye in the Outliner or the Timeline." %
                              (", ".join(hidden) + (" is" if len(hidden) == 1 else " are")))

    @Slot(int, int)
    def removeMask(self, rid, at):
        """removeMasks for one mask."""
        self.removeMasks(rid, [at])

    @Slot(int, "QVariantList", int)
    def moveMasks(self, rid, ats, before):
        """Masks were dragged in front of the entry ``before`` (MASK_END: to the end); they keep
        their order among themselves."""
        row = self._mask_row(rid)
        ats = [int(a) for a in ats]
        if row is None or not ats:
            return
        to = None if before == self.MASK_END else int(before)

        def fn(_layer, p, places):
            grew = places[0] - sorted(ats)[0]
            grew2 = ap_masks.own(p)         # in front of a picture put straight onto the Param
            ap_masks.move_many(p, [a + grew2 for a in places], None if to is None else to + grew + grew2)
        if to is not None and not self._mask_twin(row, to, row.params[0]):
            return
        self._mask_many(row, "Move mask", ats, fn)

    @Slot(int, int, int)
    def moveMask(self, rid, at, before):
        """moveMasks for one mask."""
        if at != before:
            self.moveMasks(rid, [at], before)

    @Slot(int, str)
    def toggleMaskOption(self, rid, key):
        """The switches in the box's title: "on" (Enable Mask), "invert" (Invert Mask) and
        "follow" (Transform Mask), on every target."""
        row = self._mask_row(rid)
        if row is None or key not in self.MASK_SWITCHES:
            return
        want = not row.state.get(key)

        def one(layer, _p):
            q = self._mask_option(layer, self.MASK_SWITCHES[key])
            if q is not None:
                q.setValue(want, INV, 0, True)
        self._mask_edit(row, "Mask options", one, rebuild=False)

    @Slot(int, int)
    def toggleMaskLayer(self, rid, at):
        """The eye of a mask that is a layer: show or hide that layer itself."""
        row = self._mask_row(rid)
        entry = next((e for e in ap_masks.entries(row.params[0]) if e.at == at), None) if row is not None else None
        if entry is None or entry.source is None or not ap_masks.is_layer_image(entry.source):
            return
        layer = ap_masks.linked_layer(entry.source)
        if _alive(layer):
            q = layer.param("visible")
            self._guard("show the mask's layer", lambda: q.setValue(not q.getValues(INV)[0], INV, 0, True))
            self._refresh_one(row)

    # ------------------------------------------------------------------ presets
    # A preset is a snapshot of what the Properties show (a layer, or the generator / modifier
    # opened in the breadcrumb): the values of its Params at the current time, their dimension
    # modes, and the generators and modifiers on them, recursively. Keyframes are not stored.

    def _preset_key(self, t=None):
        """What kind of object a preset is for: "item:<layer class>" for a layer, or
        "fx:<name>|<data type>|<arity>" for a generator or modifier. A preset is only offered
        for objects with the same key. Compositions have no presets ("")."""
        t = t if t is not None else (self._ptargets[0] if self._ptargets else None)
        try:
            if t is None or not _alive(t):
                return ""
            if isinstance(t, Autograph.LayerBase):
                return "item:" + _cls(t)
            if isinstance(t, Autograph.Composition) or not isinstance(t, Autograph.Effect):
                return ""
            return "fx:%s|%s|%s" % (t.getDisplayName(), t.dataType.name, int(t.dataTypeArity))
        except Exception:
            return ""

    def _walk_params(self, eff):
        """(path, Param) of every Param below an effect's forms; path = unique names."""
        out = []

        def walk(p, path, depth):
            path = path + (p.getUniqueName(),)
            out.append((path, p))
            if depth < MAX_PARAM_DEPTH + 4:
                for c in _children(p):
                    walk(c, path, depth + 1)
        for form in eff.getForms():
            walk(form, (), 0)
        return out

    def _snap_time(self, p):
        try:
            return self._ptime(p) if p.hasKeyFrames() else INV
        except Exception:
            return INV

    def _snap_source(self, g, depth):
        """What a preset keeps of a generator: a layer or project item by name, an effect whole."""
        if isinstance(g, Autograph.LayerBase):
            return {"layer": g.getUniqueName(), "name": g.getDisplayName()}
        item = None
        try:
            item = g.getProjectItem()
        except Exception:
            pass
        if item is not None or isinstance(g, Autograph.Composition):
            return {"item": item.getUniqueName() if item is not None else "", "name": g.getDisplayName()}
        return self._snap_effect(g, depth + 1)

    def _class_ids(self, eff):
        """The class IDs to make an effect like this one again: its own (Autograph 2027.1 tells
        it), then, as before, the classes that carry its name."""
        ids = []
        try:
            ids.append(eff.getClassID())
        except Exception:
            pass
        return ids + [c for c in self._catalog.ids_named(eff.getDisplayName()) if c not in ids]

    def _snap_effect(self, eff, depth=0):
        """A snapshot of an object for a preset: for each of its Params the values at the
        current time, the dimension mode, and what sits on its slots (a generator and the
        modifiers, each snapshot the same way, to MAX_EFFECT_DEPTH). Keyframes and links are not
        kept."""
        snap = {"name": eff.getDisplayName(), "cls": _cls(eff), "params": []}
        if not isinstance(eff, (Autograph.LayerBase, Autograph.Composition)):
            snap.update(dtype=eff.dataType.name, arity=int(eff.dataTypeArity), classIds=self._class_ids(eff))
        if depth > MAX_EFFECT_DEPTH:
            return snap
        for path, p in self._walk_params(eff):
            if path[-1] in PRESET_SKIP:
                continue
            e = {}
            cls = _cls(p)
            nd = 1
            try:
                nd = p.numDimensions
            except Exception:
                pass
            separated = False
            if cls in VALUE_CLASSES:
                try:
                    if nd > 1:
                        e["mode"] = p.getDimensionMode().value
                        separated = e["mode"] == MODE_SEPARATED
                    e["values"] = list(p.getValues(self._snap_time(p)))
                except Exception:
                    e.pop("values", None)
            gens = {}
            for d in (range(nd) if separated else (0,)):
                try:
                    if p.getDriverParam(d)[0] is not None:
                        continue                 # a link to another Param is not part of a preset
                    g = p.getGeneratorEffect(d)
                except Exception:
                    break
                gens[str(d)] = self._snap_source(g, depth) if _alive(g) else None
            if gens:
                e["gens"] = gens                 # "no generator" is a setting too
            mods = {}
            try:
                for d in self._mod_dims(p, nd) or ():
                    lst = p.getModifiersList(d)
                    if lst is None:
                        continue
                    # a parent link belongs to the scene, not to the layer's settings
                    mods[str(d)] = {"enabled": bool(lst.enabled),
                                    "list": [self._snap_effect(m, depth + 1) for m in lst.getModifiers() if m.param("parent") is None]}
            except Exception:
                log("preset: modifiers of %s not read:%s%s" % ("/".join(path), NL, traceback.format_exc()))
                mods = {}
            if mods:
                e["mods"] = mods
            if e:
                e["path"] = list(path)
                e["cls"] = cls
                snap["params"].append(e)
        return snap

    def _same_effect(self, eff, snap):
        """True when an applied effect is the kind a snapshot describes, so that its values can
        simply be overwritten."""
        try:
            return (_alive(eff) and not isinstance(eff, (Autograph.LayerBase, Autograph.Composition)) and eff.getProjectItem() is None
                    and eff.getDisplayName() == snap.get("name") and eff.dataType.name == snap.get("dtype")
                    and int(eff.dataTypeArity) == int(snap.get("arity", -1)))
        except Exception:
            return False

    def _apply_source(self, p, d, want, depth, miss):
        """Make a value's generator what a preset wants: keep and overwrite the one that is
        there when it is the same kind, else replace it (or remove it). A source that is a
        project item or a layer is left alone: a preset does not carry footage."""
        cur = p.getGeneratorEffect(d)
        cur = cur if _alive(cur) else None
        cur_item = None
        if cur is not None:
            try:
                cur_item = cur.getProjectItem()
            except Exception:
                pass
        linked = cur is not None and (cur_item is not None or isinstance(cur, (Autograph.LayerBase, Autograph.Composition)))
        if want is None:
            if cur is not None and not linked:      # footage and compositions stay
                p.setGeneratorEffect(None, d, True)
        elif "item" in want:
            item = self._project().getItemByName(want["item"]) if want["item"] else None
            if item is None:
                miss.append(want.get("name") or want["item"])
            elif cur_item is None or cur_item.getUniqueName() != want["item"]:
                p.setGeneratorEffect(item, d, True)
        elif "layer" in want:
            comp = self._layers_comp()
            layer = comp.getLayerByUniqueName(want["layer"]) if comp is not None else None
            if layer is None or not p.canSetGeneratorEffect(layer, d):
                miss.append(want.get("name") or want["layer"])
            else:
                p.setGeneratorEffect(layer, d, True)
        else:
            if not self._same_effect(cur, want):
                new = self._catalog.make_like("gen", want["name"], want["dtype"], want["arity"], want.get("classIds") or ())
                if new is None or not p.canSetGeneratorEffect(new, d):
                    miss.append(want["name"])
                    return
                p.setGeneratorEffect(new, d, True)
                cur = p.getGeneratorEffect(d)
            self._apply_snap(cur, want, depth + 1, miss)

    def _apply_mods(self, p, d, want, depth, miss):
        """Make a value's modifier list what a preset wants. When the list already holds the
        same effects in the same order they are overwritten in place; otherwise it is rebuilt.
        Parent modifiers are not a preset's business and stay."""
        self._mark_read(p)
        lst = p.getModifiersList(d)
        if lst is None:
            return
        own = [(i, m) for i, m in enumerate(lst.getModifiers()) if m.param("parent") is None]
        snaps = want.get("list", [])
        if len(own) == len(snaps) and all(self._same_effect(m, sn) for (_i, m), sn in zip(own, snaps)):
            for (_i, m), sn in zip(own, snaps):
                self._apply_snap(m, sn, depth + 1, miss)
        else:
            for i, _m in reversed(own):
                lst.removeModifier(i, True)
            for sn in snaps:
                new = self._catalog.make_like("mod", sn["name"], sn["dtype"], sn["arity"], sn.get("classIds") or ())
                n = lst.getNumModifiers()
                if new is not None:
                    lst.addModifier(new, True)
                if new is None or lst.getNumModifiers() != n + 1:
                    miss.append(sn["name"])
                    continue
                self._apply_snap(lst.getModifierAtIndex(n), sn, depth + 1, miss)
        try:
            if bool(lst.enabled) != bool(want.get("enabled", True)):
                self._set_effect_enabled(lst, bool(want.get("enabled", True)))
        except Exception:
            log("preset: switching a modifier list failed:%s%s" % (NL, traceback.format_exc()))

    def _apply_snap(self, eff, snap, depth, miss):
        """Make eff's settings those of the snapshot. Names of what could not be made or
        found (an effect that is not installed, footage of another project) go to miss."""
        if eff is None or depth > MAX_EFFECT_DEPTH:
            return
        params = dict(self._walk_params(eff))
        for e in snap.get("params", []):
            p = params.get(tuple(e.get("path", ())))
            if p is None or _cls(p) != e.get("cls"):
                continue
            if (e.get("path") or [""])[-1] == "enable3D" and isinstance(eff, Autograph.LayerBase) and e.get("values"):
                # 2D / 3D only through ap_parent: some orders of switches crash Autograph
                comp = self._layers_comp()
                if comp is not None:
                    ap_parent.switch_dimension(comp, eff, bool(e["values"][0]))
                    continue
            try:
                nd = p.numDimensions
                if "mode" in e and nd > 1 and e["mode"] in _MODES and p.getDimensionMode().value != e["mode"]:
                    p.setDimensionMode(_MODES[e["mode"]], True)
                for d, want in sorted(e.get("gens", {}).items()):
                    if int(d) < nd:
                        self._apply_source(p, int(d), want, depth, miss)
                if "values" in e:
                    single = nd > 1 and p.getDimensionMode() == DM.Single
                    now = list(p.getValues(self._snap_time(p)))
                    for d, v in enumerate(e["values"]):
                        if d < nd and not (single and d > 0) and (d >= len(now) or now[d] != v):
                            self._write(p, v, d)
                for d, want in sorted(e.get("mods", {}).items()):
                    if int(d) < nd:
                        self._apply_mods(p, int(d), want, depth, miss)
            except Exception:
                log("preset: %s failed:%s%s" % ("/".join(e.get("path", [])), NL, traceback.format_exc()))
                miss.append(e.get("path", ["?"])[-1])

    @Slot(result="QVariantList")
    def presets(self):
        """The presets that fit what the Properties show: [{id, name, icon}]."""
        key = self._preset_key()
        return [{"id": p["id"], "name": p["name"], "icon": p.get("icon", "")} for p in self._presets.for_key(key)] if key else []

    # ---- presets of a generator / modifier shown in place (the star on its row)

    def _row_effects(self, rid):
        """(row, [its generator / modifier in every target]) for an effect row; (None, []) for
        any other row."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "effect":
            return None, []
        return row, [e for e in row.effects if _alive(e)]

    @Slot(int, result="QVariantList")
    def presetsFor(self, rid):
        """The presets that fit the generator / modifier of this row: [{id, name, icon}]."""
        row, effs = self._row_effects(rid)
        key = self._preset_key(effs[0]) if effs else ""
        return [{"id": p["id"], "name": p["name"], "icon": p.get("icon", "")} for p in self._presets.for_key(key)] if key else []

    @Slot(int, str, result=str)
    def savePresetFor(self, rid, name):
        """Save the generator / modifier of this row as a preset (as savePreset does for what
        the Properties show). Returns the name used."""
        row, effs = self._row_effects(rid)
        key = self._preset_key(effs[0]) if effs else ""
        if not key:
            return ""
        eff = effs[0]
        name = str(name or "").strip() or self._presets.free_name(key, eff.getDisplayName() or "Preset")
        snap = self._guard("savePresetFor", self._snap_effect, eff)
        if not snap:
            self.message.emit("The preset could not be read.")
            return ""
        kind = "gen" if row.static.get("effKind") == "gen" else "mod"
        if not self._presets.add(key, name, row.static.get("icon") or "", snap, kind):
            self.message.emit("The preset could not be saved.")
            return ""
        return name

    @Slot(int, int)
    def applyPresetTo(self, rid, pid):
        """Apply a preset to the generator / modifier of this row, in every target. One undo
        step; what could not be re-created is reported."""
        preset = self._presets.get(pid)
        row, effs = self._row_effects(rid)
        if preset is None or not effs:
            return
        targets = [e for e in effs if self._preset_key(e) == preset["key"]]
        miss = []

        def run():
            own = self._begin_macro("Apply preset %s" % preset["name"])
            try:
                for t in targets:
                    self._apply_snap(t, preset["data"], 0, miss)
            finally:
                if own:
                    self._end_macro()
        self._guard("applyPresetTo", run)
        if not targets:
            self.message.emit("This preset is for another kind of effect.")
        elif miss:
            seen = []
            for m in miss:
                if m not in seen:
                    seen.append(m)
            self.message.emit("Preset applied, except: %s." % ", ".join(seen[:6]))
        self._structural_edit()
        self._poll()

    @Slot(str, result=str)
    def savePreset(self, name):
        """Save what the Properties show as a preset. An empty name gets "<Name> <n>"; a name
        that exists for this kind of object replaces that preset. Returns the name used."""
        key = self._preset_key()
        if not key:
            return ""
        t = self._ptargets[0]
        name = str(name or "").strip() or self._presets.free_name(key, t.getDisplayName() or "Preset")
        snap = self._guard("savePreset", self._snap_effect, t)
        if not snap:
            self.message.emit("The preset could not be read.")
            return ""
        icon = self._focus[-1]["icon"] if self._focus else self._icon
        kind = "layer" if key.startswith("item:") else ""
        if not kind and self._focus:
            kind = "gen" if self._focus[-1].get("kind") == "Generator" else "mod"
        if not self._presets.add(key, name, icon or "", snap, kind):
            self.message.emit("The preset could not be saved.")
            return ""
        return name

    # ---- presets of the Presets panel (pp_backend): onto a value's inputs

    @Slot("QVariantList")
    def setSelectedRows(self, ids):
        """Main.qml tells which values are selected (a click on a value's name)."""
        self._sel_rows = [int(i) for i in ids or []]

    def selected_slots(self):
        """For the Presets panel: the inputs of the selected values, as [{rid, slotType, canGen,
        canMod}]. Presets that fit none of them are drawn darker there."""
        out = []
        for rid in self._sel_rows:
            row = self._rows_by_id.get(rid)
            p = self._slot_param(row)
            if p is None or not (row.static.get("canGen") or row.static.get("canMod")):
                continue
            stype = self._row_slot_type(row)
            if stype:
                out.append({"rid": rid, "slotType": stype, "canGen": bool(row.static.get("canGen")),
                            "canMod": bool(row.static.get("canMod"))})
        return out

    def _preset_infos(self, refs_text, row, kind):
        """Every preset of a drag's data that fits this input, in the drag's order. A generator
        input takes one generator, so only the first fitting one; modifiers stack."""
        import ap_live
        pp = ap_live.get("presets")
        out = []
        for r in str(refs_text or "").splitlines():
            info = pp._by_ref.get(r.strip()) if pp is not None else None
            if info is not None and info not in out and self._preset_fits_row(info, row, kind):
                out.append(info)
        return out[:1] if kind == "gen" else out

    def _row_slot_type(self, row):
        """The EffectType name the row's input takes in its current dimension mode ("" when
        none)."""
        p = self._slot_param(row)
        if p is None:
            return ""
        try:
            nd = p.numDimensions
            mode = p.getDimensionMode().value if nd > 1 else MODE_SINGLE
            if row.static.get("subDim") is not None:
                mode = MODE_SEPARATED
            return self._slot_type(p, mode)
        except Exception:
            return ""

    def _preset_fits_row(self, info, row, kind):
        """A generator preset onto a generator input, a modifier preset onto modifiers, of the
        same data type as the value takes in its current mode."""
        if info is None or row is None or info["cat"] != kind or info["cat"] not in ("gen", "mod"):
            return False
        if not row.static.get("canGen" if kind == "gen" else "canMod"):
            return False
        return info["dtype"] == self._row_slot_type(row)

    @Slot(int, str, str, result=bool)
    def presetFits(self, rid, kind, refs_text):
        """For a drop area: whether a preset dragged from the Presets panel fits this value's
        generator ("gen") or modifier ("mod") input. The drag is refused when it does not."""
        return bool(self._preset_infos(refs_text, self._rows_by_id.get(int(rid)), kind))

    @Slot(int, int, str, str, int)
    def dropPreset(self, rid, dim, kind, refs_text, index):
        """A preset was dropped on an input (index: where a modifier goes in the list, -1 the
        end). Done on the next turn of the event loop, out of the drop's own call."""
        QTimer.singleShot(0, lambda: self._guard("dropPreset", self._drop_preset, int(rid), int(dim), kind, refs_text, int(index)))

    def _drop_preset(self, rid, dim, kind, refs_text, index):
        """Apply the dropped presets that fit the row (one generator, or modifiers stacked from
        ``index`` on) as one undo step, and report what was missing."""
        row = self._rows_by_id.get(rid)
        presets = [self._presets.get(i["pid"]) for i in self._preset_infos(refs_text, row, kind)]
        presets = [p for p in presets if p is not None]
        if not presets:
            self.message.emit("This preset does not fit %s." % (row.static.get("label", "this value") if row else "this value"))
            return
        own = self._begin_macro("Apply preset %s" % presets[0]["name"] if len(presets) == 1 else "Apply %d presets" % len(presets))
        try:
            # several modifiers: a stack in the drag's order, from where the drop was
            for k, preset in enumerate(presets):
                done, miss = self._apply_effect_preset(row, dim, preset, kind, index + k if index >= 0 else -1)
                self._report_preset(preset, done, miss)
        finally:
            if own:
                self._end_macro()
        self._structural_edit()
        self._poll()

    def _report_preset(self, preset, done, miss):
        """Tell the user that a preset could not be applied, or which parts of it were
        missing."""
        if not done:
            self.message.emit("\"%s\" could not be applied here." % preset["name"])
        elif miss:
            seen = []
            for m in miss:
                if m not in seen:
                    seen.append(m)
            self.message.emit("\"%s\" applied, except: %s." % (preset["name"], ", ".join(seen[:6])))

    def _apply_effect_preset(self, row, dim, preset, kind, index=-1, like=None):
        """Make the effect of a generator / modifier preset on a value, in every target: the
        generator replaces what is there; a modifier goes into the list at ``index`` (-1: the
        end). Then the preset's settings, and the keyframes of ``like`` when the preset is a
        snapshot of that modifier (a dragged tag). Returns (how many targets, [what was
        missing])."""
        data = preset["data"]
        dim = self._dim(row, dim)
        miss = []
        done = 0
        for p in self._each_slot_param(row):
            new = self._catalog.make_like(kind, data.get("name", ""), data.get("dtype", ""), data.get("arity", 1),
                                          data.get("classIds") or ())
            if new is None:
                miss.append(data.get("name", "?"))
                continue
            if kind == "gen":
                if not p.canSetGeneratorEffect(new, dim):
                    continue
                try:
                    if p.getDriverParam(dim)[0] is not None:
                        p.setDriverParam(None, -1, -1, True)
                except Exception:
                    pass
                p.setGeneratorEffect(new, dim, True)
                self._apply_snap(p.getGeneratorEffect(dim), data, 1, miss)
                done += 1
            else:
                self._mark_read(p)
                lst = p.getModifiersList(dim)
                if lst is None:
                    continue
                n = lst.getNumModifiers()
                at = index if 0 <= index < n else n
                if at < n:
                    lst.insertModifier(new, at, True)
                else:
                    lst.addModifier(new, True)
                if lst.getNumModifiers() != n + 1:
                    continue
                self._apply_snap(lst.getModifierAtIndex(at), data, 1, miss)
                if like is not None:
                    self._copy_animation(like, lst.getModifierAtIndex(at))
                done += 1
        return done, miss

    def apply_preset_to_selection(self, pid):
        """One generator / modifier preset onto every selected value it fits (see below)."""
        return self.apply_presets_to_selection([pid])

    def apply_presets_to_selection(self, pids):
        """The Presets panel's double click on generator / modifier presets: onto every
        selected value they fit. Several modifier presets become a stack, in the order given;
        of several generator presets only the first one that fits a value is used on it (an
        input has one generator). Returns (how many values, a message)."""
        import ap_live
        pp = ap_live.get("presets")
        pairs = []
        for pid in pids:
            preset = self._presets.get(pid)
            info = pp._by_ref.get("a:%d" % pid) if pp is not None else None
            if preset is not None and info is not None and info["cat"] in ("gen", "mod"):
                pairs.append((preset, info))
        if not pairs:
            return 0, "This preset is gone."
        title = "\"%s\"" % pairs[0][0]["name"] if len(pairs) == 1 else "%d presets" % len(pairs)
        plan = []       # (row, [(preset, info)]) for every selected value that takes any of them
        for rid in self._sel_rows:
            row = self._rows_by_id.get(rid)
            fits = [(p, i) for p, i in pairs if self._preset_fits_row(i, row, i["cat"])]
            gens = [x for x in fits if x[1]["cat"] == "gen"][:1]
            fits = gens + [x for x in fits if x[1]["cat"] == "mod"]
            if fits:
                plan.append((row, fits))
        if not plan:
            if not self._sel_rows:
                return 0, "Select a value in the Attributes panel first (click its name)."
            return 0, "%s %s not fit the selected value%s." % (title, "does" if len(pairs) == 1 else "do",
                                                              "" if len(self._sel_rows) == 1 else "s")
        count, miss = [0], []

        def run():
            own = self._begin_macro("Apply preset %s" % pairs[0][0]["name"] if len(pairs) == 1 else "Apply %d presets" % len(pairs))
            try:
                for row, fits in plan:
                    got = 0
                    for preset, info in fits:
                        d, m = self._apply_effect_preset(row, 0, preset, info["cat"], -1)
                        got += 1 if d else 0
                        miss.extend(m)
                    count[0] += 1 if got else 0
            finally:
                if own:
                    self._end_macro()
        self._guard("apply preset", run)
        total = count[0]
        self._structural_edit()
        self._poll()
        if not total:
            return 0, "%s could not be applied." % title
        names = ", ".join(r.static.get("label", "") for r, _ in plan[:3]) + (" and %d more" % (len(plan) - 3) if len(plan) > 3 else "")
        text = "%s applied to %s." % (title, names)
        if miss:
            text += " Missing: %s." % ", ".join(sorted(set(miss))[:5])
        return total, text

    @Slot(int, int, int, int, result=bool)
    def moveTag(self, rid, dim, src, dst):
        """A tag dragged along its row: the modifier moves in its list (the order modifiers are
        applied in). ``dst`` is the index it ends up at."""
        row = self._rows_by_id.get(int(rid))
        p = self._slot_param(row)
        if p is None:
            return False
        ok = [False]

        def run():
            lst = p.getModifiersList(self._dim(row, int(dim)))
            n = lst.getNumModifiers() if lst is not None else 0
            a, b = int(src), max(0, min(n - 1, int(dst)))
            if lst is None or not (0 <= a < n) or a == b:
                return
            lst.moveModifier(a, b, True)
            ok[0] = True
        self._guard("moveTag", run)
        if ok[0]:
            self._structural_edit()
            self._poll()
        return ok[0]

    def _tag_modifier(self, rid, dim, index):
        """(row, modifier list, modifier) of a tag, or (row, None, None)."""
        row = self._rows_by_id.get(int(rid))
        p = self._slot_param(row)
        if p is None:
            return row, None, None
        lst = p.getModifiersList(self._dim(row, int(dim)))
        if lst is None or not (0 <= int(index) < lst.getNumModifiers()):
            return row, None, None
        return row, lst, lst.getModifierAtIndex(int(index))

    def _dragged_tags(self, rid, dim, index):
        """What a drag of this tag carries: [(row, dimension, modifier)] in the tree's order.
        A selected tag takes the other selected ones with it; an unselected one goes alone."""
        row, _, mod = self._tag_modifier(rid, dim, index)
        if mod is None:
            return []
        if len(self._tag_sel) > 1 and any(mod is e for e in self._tag_sel):
            found = [(r, d, m) for r, d, _, m in self._mod_rows() if any(m is e for e in self._tag_sel)]
            if any(m is mod for _, _, m in found):
                return found
        return [(row, self._dim(row, int(dim)), mod)]

    def _tags_fitting(self, rid, dim, index, dst):
        """Of the dragged tags, those the value of row ``dst`` takes: it has a modifier input
        for the modifier's data type in its current mode."""
        if dst is None or not dst.static.get("canMod"):
            return []
        stype = self._row_slot_type(dst)
        return [x for x in self._dragged_tags(rid, dim, index) if x[2].dataType.name == stype]

    @Slot(int, int, int, int, result=bool)
    def tagFits(self, rid, dim, index, dst_rid):
        """For a tag being dragged: whether the value of row ``dst_rid`` takes that modifier
        (of several dragged tags: any of them)."""
        return bool(self._guard("tagFits", self._tags_fitting, rid, dim, index, self._rows_by_id.get(int(dst_rid))))

    @Slot(int, int, int, int, int, int, bool)
    def dropTag(self, rid, dim, index, dst_rid, dst_dim, dst_index, copy):
        """A tag was let go on a value's tag row: the modifier is made again there, before the
        ``dst_index``-th modifier (-1: at the end), with its settings, keyframes and what sits
        on its inputs; unless ``copy`` (Ctrl), the dragged one is then removed. A selected tag
        takes the other selected tags with it, those that fit the value, in the tree's order.
        One undo step. Done on the next turn of the event loop: the rows are rebuilt, the
        dragged tag with them."""
        args = (int(rid), int(dim), int(index), int(dst_rid), int(dst_dim), int(dst_index), bool(copy))
        QTimer.singleShot(0, lambda: self._guard("dropTag", self._drop_tag, *args))

    def _drop_tag(self, rid, dim, index, dst_rid, dst_dim, dst_index, copy):
        drow = self._rows_by_id.get(dst_rid)
        dragged = self._dragged_tags(rid, dim, index)
        if not dragged or drow is None:
            return
        fits = self._tags_fitting(rid, dim, index, drow)
        label = drow.static.get("label", "this value")
        if not fits:
            self.message.emit("%s not fit %s." % ("%s does" % (dragged[0][2].getDisplayName() or "This modifier") if len(dragged) == 1
                                                  else "These modifiers do", label))
            return
        dp = self._slot_param(drow)
        ddim = self._dim(drow, dst_dim)
        self._mark_read(dp)
        dlst = dp.getModifiersList(ddim)
        if dlst is None:
            return
        # The place is kept as "before this modifier": indexes shift as modifiers come and go.
        # A dragged modifier cannot be that anchor, it may be about to leave.
        mods = list(dlst.getModifiers())
        anchor = None
        if 0 <= dst_index < len(mods):
            anchor = next((m for m in mods[dst_index:] if not any(m is x for _, _, x in fits)), None)

        def place(lst):
            return next((i for i, m in enumerate(lst.getModifiers()) if m is anchor), -1) if anchor is not None else -1

        def where(lst, mod):
            return next((i for i, m in enumerate(lst.getModifiers()) if m is mod), -1)
        names = [m.getDisplayName() or "modifier" for _, _, m in fits]
        title = names[0] if len(fits) == 1 else "%d modifiers" % len(fits)
        own = self._begin_macro(("Duplicate %s" if copy else "Move %s") % title)
        report = []
        try:
            for srow, sdim, mod in fits:
                sp = self._slot_param(srow)
                slst = sp.getModifiersList(sdim) if sp is not None else None
                if slst is None or where(slst, mod) < 0:
                    continue
                if not copy and sp is dp and sdim == ddim:
                    # inside its own list the modifier itself moves: nothing is lost
                    a, b = where(dlst, mod), place(dlst)
                    to = dlst.getNumModifiers() - 1 if b < 0 else (b - 1 if a < b else b)
                    if a != to:
                        dlst.moveModifier(a, to, True)
                    continue
                name = mod.getDisplayName()
                done, miss = self._apply_effect_preset(drow, ddim, {"name": name, "data": self._snap_effect(mod)}, "mod", place(dlst), mod)
                report.append(({"name": name}, done, miss))
                if done and not copy:
                    i = where(slst, mod)
                    if i >= 0:
                        slst.removeModifier(i, True)
        finally:
            if own:
                self._end_macro()
        for preset, done, miss in report:
            self._report_preset(preset, done, miss)
        if len(fits) < len(dragged):
            self.message.emit("%d of the %d modifiers do not fit %s and stayed where they were." % (len(dragged) - len(fits), len(dragged), label))
        self._structural_edit()
        self._poll()

    def _copy_animation(self, src, dst):
        """What a snapshot leaves out of a modifier and a copy should have: the keyframes of
        its values and whether it is switched on."""
        try:
            if bool(dst.enabled) != bool(src.enabled):
                dst.enabled = bool(src.enabled)
        except Exception:
            pass
        there = dict(self._walk_params(dst))
        for path, p in self._walk_params(src):
            q = there.get(path)
            if q is None or _cls(p) not in VALUE_CLASSES or _cls(q) != _cls(p):
                continue
            try:
                for d in range(p.numDimensions):
                    if p.hasKeyFrames(d):
                        q.getCurve(d).copy(p.getCurve(d))
            except Exception:
                log("copy modifier: keyframes of %s not copied:%s%s" % ("/".join(path), NL, traceback.format_exc()))

    @Slot(int)
    def applyPreset(self, pid):
        """Apply a preset to every shown object of its kind. One undo step; what could not be
        re-created is reported."""
        preset = self._presets.get(pid)
        if preset is None:
            return
        targets = [t for t in self._ptargets if self._preset_key(t) == preset["key"]]
        miss = []

        def run():
            own = self._begin_macro("Apply preset %s" % preset["name"])
            try:
                for t in targets:
                    self._apply_snap(t, preset["data"], 0, miss)
            finally:
                if own:
                    self._end_macro()
        self._guard("applyPreset", run)
        if not targets:
            self.message.emit("This preset is for another kind of object.")
        elif miss:
            seen = []
            for m in miss:
                if m not in seen:
                    seen.append(m)
            self.message.emit("Preset applied, except: %s." % ", ".join(seen[:6]))
        self._structural_edit()
        self._poll()

    @Slot(int)
    def removePreset(self, pid):
        """Delete a preset."""
        self._presets.remove(pid)

    @Slot(int, int, str)
    def setGeneratorFromItem(self, rid, dim, item_name):
        """Make a project item (footage, a composition) the source of the row's value, in every
        target. A name that starts with ASSET_PREFIX is one of Autograph's built-in assets: it
        is imported first when the project does not have it yet."""
        row = self._rows_by_id.get(rid)
        if self._slot_param(row) is None:
            return
        if row.kind == "masks":
            self._add_mask_items(row, [str(item_name)])
            return
        dim = self._dim(row, dim)

        def run():
            own = self._begin_macro("Set source")
            try:
                if str(item_name).startswith(ASSET_PREFIX):
                    item = self._asset_item(str(item_name)[len(ASSET_PREFIX):])
                else:
                    item = self._project().getItemByName(item_name)
                if item is None:
                    return
                for p in self._each_slot_param(row):
                    p.setGeneratorEffect(item, dim, True)
            finally:
                if own:
                    self._end_macro()
        self._guard("setGeneratorFromItem", run)
        self._structural_edit()

    def _dragged_items(self, drag_text):
        """The project items of a Project panel drag (sp_backend.items_for_drag); without a
        Sources panel that knows them, what is selected in the Project panel."""
        import sp_backend
        project = self._project()

        def selected():
            return [resolve_item(project, path) for path in self._projsel.paths()]
        return sp_backend.items_for_drag(project, drag_text, selected)

    @Slot(int, int, str)
    def dropSource(self, rid, dim, drag_text):
        """What the drop areas call: the source is set a moment later, once the drop itself
        is over. (Autograph rebuilds its own rows when a source changes; inside the drop's
        handler that happens in the middle of the drag.)"""
        QTimer.singleShot(0, lambda: self._guard("dropSource", self.setGeneratorFromDrag, rid, dim, drag_text))

    @Slot(int, int, str, result=int)
    def setGeneratorFromDrag(self, rid, dim, drag_text):
        """A source (footage, a composition) dragged from the Sources or the Project panel
        was dropped on a generator button: it becomes the source of that image input, for
        every target the row stands for. Returns 1 when it was set."""
        row = self._rows_by_id.get(rid)
        p = self._slot_param(row)
        if p is None:
            return 0
        if _dtype(p) != "Image":
            self.message.emit("%s is not an image input: a source cannot be dropped on it." % row.static.get("label", "This value"))
            return 0
        items = [i for i in (self._guard("dragged items", self._dragged_items, drag_text) or [])
                 if self._guard("item effect", i.getMainEffectInstance) is not None]
        if not items:
            self.message.emit("This drag holds nothing that can be a source.")
            return 0
        item = items[0]
        eff = item.getMainEffectInstance()
        comp = self._guard("layers' composition", self._layers_comp)
        if comp is not None and isinstance(eff, Autograph.Composition) and eff.getUniqueName() == comp.getUniqueName():
            self.message.emit("A composition cannot be the source of one of its own layers.")
            return 0
        self.setGeneratorFromItem(rid, dim, item.getUniqueName())
        if len(items) > 1:
            self.message.emit("Several items were dragged; \"%s\" is the new source." % item.getDisplayName())
        return 1

    @Slot(int, str, int, int, result=int)
    def revealEffect(self, rid, kind, dim, index):
        """Go to the settings of an applied generator / modifier. Returns the list index of its
        row when the panel shows it; otherwise selects the effect in the timeline, which makes
        it the panel's target, and returns -1. Used by the tests."""
        owner = self._rows_by_id.get(rid)
        if owner is None:
            return -1
        for i, row in enumerate(self._model.rows):
            s = row.static
            if (row.kind == "effect" and s.get("owner") == rid and s.get("effKind") == kind
                    and s.get("dim") == dim and (kind == "gen" or s.get("index") == index)):
                chain = [row]
                a = row.parent
                while a is not None:
                    chain.append(a)
                    a = a.parent
                for r in chain:
                    if r.collapsed:
                        r.collapsed = False
                        self._collapse[r.key] = False
                        r.static = dict(r.static, collapsed=False)
                        self._model.touch(self._model.rows.index(r), RowModel.RowRole)
                self._apply_visibility(refresh_all=True)
                return i

        def run():
            """Select the effect's row in the Timeline, which makes the panel show it."""
            p = self._slot_param(owner)
            if p is None or self._tl is None:
                return
            if kind == "gen":
                eff = p.getGeneratorEffect(dim)
            else:
                lst = p.getModifiersList(dim)
                eff = lst.getModifierAtIndex(index) if lst is not None else None
            if _alive(eff):
                self._tl.setSelectedRows([self._tl.getRow(eff)])
        self._guard("revealEffect", run)
        return -1

    # ------------------------------------------------------------------ Selection Overview: layer tree
    #
    # A second flat row model. It does not mirror the Param tree: per layer it lists Source, Mask
    # and Transform first (each a generator / modifier slot), then "Other" with every remaining
    # value that has a generator or modifiers. Tree rows are registered in _rows_by_id like the
    # Properties rows, so the same slots (popups, FX toggles, setValue) serve both.

    treeModel = Property(QObject, lambda self: self._tree, constant=True)

    def _target_key(self, t):
        return "%s:%s" % (_cls(t), t.getUniqueName())

    def _tree_row(self, rows, kind, depth, parent, key, static, default_collapsed=False):
        """A row of the layer tree whose fold state is remembered by key across rebuilds."""
        row = self._new_row(rows, kind, depth, parent, key, dict(static, defaultCollapsed=default_collapsed))
        row.collapsed = self._collapse.get(key, default_collapsed)
        row.static["collapsed"] = row.collapsed
        return row

    def _helper_value_row(self, label, param, static):
        """A value row that lives in no model: it backs a control embedded in a tree row."""
        rid = self._next_id
        self._next_id += 1
        static = dict(static, id=rid, kind="value", depth=0, label=label)
        row = Row(rid, "value", 0, None, "", static)
        row.params = [param]
        self._rows_by_id[rid] = row
        return row

    def _is_driven(self, p, nd):
        """True when something other than the stored value decides what a Param shows: a
        generator, modifiers, or (where the modifier lists may not be read) a value that differs
        from its own curve."""
        gens, nmods = self._slot_signature(p, nd)
        if nmods > 0 or any(n for _, n in gens):
            return True
        if nd > 1:
            try:
                t = self._ptime(p)
                vals = list(p.getValues(t))
                dims = (0,) if p.getDimensionMode() == DM.Single else range(nd)
                return any(abs(float(vals[d]) - float(p.getCurve(d).getValueAtTime(t))) > 1e-9 for d in dims)
            except Exception:
                return False
        return False

    def _driven_params(self, container, depth=0, out=None):
        """Value Params below ``container`` that a generator or modifier drives."""
        if out is None:
            out = []
        if depth > 6:
            return out
        for c in _children(container):
            try:
                name = c.getUniqueName()
                if not name or name in hints.HIDDEN:
                    continue
                cls = _cls(c)
                if cls in NUMERIC_CLASSES or cls in ("BoolParamBase", "StringParamBase"):
                    if self._is_driven(c, c.numDimensions):
                        out.append(c)
                elif cls not in VALUE_CLASSES:
                    self._driven_params(c, depth + 1, out)
            except Exception:
                continue
        return out

    def _tree_slot(self, rows, parent, depth, key, label, icon, p, can_gen, default_collapsed=True):
        """A row of the layer tree for an image input or a transform (Source, Mask, Transform)."""
        row = self._tree_row(rows, "tslot", depth, parent, key, {
            "label": label, "icon": icon, "canGen": can_gen, "canMod": True, "nd": 1,
            "slotType": _dtype(p)}, default_collapsed)
        row.params = [p]
        row.sig = self._slot_signature(p, 1)
        return row

    def _tree_modifiers(self, rows, owner, p, depth, key):
        """The modifiers on a slot, as child rows (where the lists may be read)."""
        mods = []
        try:
            for d in self._mod_dims(p, p.numDimensions) or ():
                lst = p.getModifiersList(d)
                mods.extend((d, j, m) for j, m in enumerate(lst.getModifiers() if lst is not None else []))
        except Exception:
            mods = []
        for i, (d, j, m) in enumerate(mods):
            name = m.getDisplayName() or m.getUniqueName()
            row = self._tree_row(rows, "effect", depth, owner, "%s/mod%d" % (key, i), {
                "label": name, "effKind": "mod", "dim": d, "index": j, "owner": owner.id,
                "icon": _eff_icon("mod", m), "leaf": True}, True)
            row.effects = [m]
            # Image inputs of the modifier (a blur's mask, a merge's foreground) are slots too.
            for c in self._guard("modifier params", m.getParams) or []:
                try:
                    if _dtype(c) == "Image" and _cls(c) not in VALUE_CLASSES and c.getUniqueName():
                        row.static["leaf"] = False
                        sub_key = "%s/mod%d/%s" % (key, i, c.getUniqueName())
                        sub = self._tree_slot(rows, row, depth + 1, sub_key,
                                              c.getDisplayName() or c.getUniqueName(),
                                              APP_ICONS + "Params/Image_Raster", c, True)
                        before = len(rows)
                        if depth < 40:
                            self._tree_modifiers(rows, sub, c, depth + 2, sub_key)
                        sub.static["leaf"] = len(rows) == before
                except Exception:
                    continue

    def _tree_param(self, rows, parent, depth, key, p):
        """A row of the layer tree for another value that carries a generator or modifiers (the
        "Other" group)."""
        nd = p.numDimensions
        cls = _cls(p)
        icon = "Params/Numeric" if cls in NUMERIC_CLASSES else ("Params/String" if cls == "StringParamBase" else "Params/Types/Param_Type_Checkbox")
        row = self._tree_row(rows, "tparam", depth, parent, key, {
            "label": p.getDisplayName() or p.getUniqueName(),
            "icon": APP_ICONS + icon,
            "canGen": True, "canMod": True, "nd": nd, "leaf": nd > 1,
            "dimLabels": self._dim_labels(p, p.getUniqueName(), p.getDisplayName(), nd, "")}, True)
        row.params = [p]
        row.sig = self._slot_signature(p, nd)
        self._tree_modifiers(rows, row, p, depth + 1, key)
        row.static["leaf"] = not any(r.parent is row for r in rows)
        return row

    def _strip_blend_choices(self, blend):
        """The blend modes as the Outliner (and the Timeline) lists them: SourceOver is
        called "Normal" and comes first."""
        out = [dict(c, label="Normal") if c["id"] == "SourceOver" and not c["sep"] else c for c in self._choices(blend)]
        normal = [c for c in out if c["id"] == "SourceOver" and not c["sep"]]
        return normal + [c for c in out if not (c["id"] == "SourceOver" and not c["sep"])]

    def _shapes_of(self, p):
        """(generator, its list of shapes) when the image input p is fed by a Shapes generator,
        else None."""
        try:
            g = p.getGeneratorEffect(0)
            if not _alive(g):
                return None
            c = g.param("content")
            if c is not None and _cls(c) == "ShapeGroupParam":
                return g, c
        except Exception:
            pass
        return None

    def _tree_shapes(self, rows, parent, depth, key, p, steps, owner, shape_key, label=None):
        """The rows of a Shapes generator's content in the layer tree: one per folder, shape,
        path, fill, stroke and cloner, nested as they are. ``steps`` is the way to the Param in
        the Inspector's tree (for Autograph's own add menu, ShapeMenu.qml)."""
        kind = _shape_kind(p) or "item"
        items = _shape_items(p) if depth < 40 else []
        row = self._tree_row(rows, "tshape", depth, parent, key, {
            "label": label or p.getDisplayName() or p.getUniqueName() or "(unnamed)", "shapeKind": kind,
            "icon": APP_ICONS + SHAPE_ICONS.get(kind, SHAPE_ICONS["item"]),
            "canAddShape": kind == "group", "hasSwitch": _shape_switch(p) is not None,
            "leaf": not items, "shapePath": list(steps), "shapeOwner": owner, "shapeKey": shape_key,
            "canRemoveShape": label is None}, True)
        row.params = [p]
        row.sig = _shape_sig(p)
        for i, c in enumerate(items):
            name = c.getUniqueName()
            self._tree_shapes(rows, row, depth + 1, "%s/%s" % (key, name or "#%d" % i), c, list(steps) + [name],
                              owner, "%s/%s" % (shape_key, name))
        return row

    def _driven_names(self, target, skip=()):
        """The values of a layer, a composition or any other object that a generator or modifier
        drives, apart from the top-level Params named in ``skip``: what "Other" lists."""
        out = []
        for form in self._guard("forms", target.getForms) or []:
            for top in _children(form):
                try:
                    tname = top.getUniqueName()
                    if tname in skip:
                        continue
                    cls = _cls(top)
                    if cls in NUMERIC_CLASSES or cls in ("BoolParamBase", "StringParamBase"):
                        if self._is_driven(top, top.numDimensions):
                            out.append(top)
                    elif cls not in VALUE_CLASSES:
                        self._driven_params(top, 0, out)
                except Exception:
                    continue
        return out

    def _tree_target(self, rows, target, index):
        """The rows of one selected object in the layer tree. Any object gets them: its strip
        (a 2D layer's has blend mode and opacity as helper rows that are edited like any
        value), a slot for each image input and transform at its top level with their modifiers
        (Source, Mask, Transform on a layer; a Shapes generator's content below Source), and the
        other values that a generator or modifier drives. A composition's are its custom
        parameters ("Parameters")."""
        key = "tree/" + self._target_key(target)
        icons = APP_ICONS
        is2d = isinstance(target, Autograph.Layer2D)
        is_comp = isinstance(target, Autograph.Composition)
        static = {"label": target.getDisplayName(), "index": index, "isLayer2D": is2d}
        blend = _child(target, "blendMode") if is2d else None
        opacity = _child(target, "opacity") if is2d else None
        helpers = {}
        if blend is not None:
            helpers["blend"] = self._helper_value_row("Blend mode", blend, {
                "editor": "choice", "nd": 1, "choices": self._strip_blend_choices(blend)})
            static["blendRow"] = helpers["blend"].static
        if opacity is not None:
            h = dict(hints.numeric_hint("opacity", "", 1), editor="num", nd=1, dimLabels=[""], showRange=False)
            helpers["opacity"] = self._helper_value_row("Opacity", opacity, h)
            static["opacityRow"] = helpers["opacity"].static
        row = self._tree_row(rows, "tlayer", 0, None, key, static)
        row.effects = [target]
        row.params = [helpers.get("blend"), helpers.get("opacity")]   # helper Rows, not Params
        enable3d = False
        try:
            enable3d = is2d and bool(target.param("enable3D").getValues(INV)[0])
        except Exception:
            pass
        # The slots: Source, Mask and Transform on a 2D layer; on anything else every image input
        # and transform found at its top level.
        slots = []
        if is2d:
            slots = [("source", "Source", "Params/Generators_Button"), ("mask", "Mask", "Layer/Enable_Mask"),
                     ("transform3D" if enable3d else "transform", "Transform", "Params/Transform")]
        elif not is_comp:
            for form in self._guard("forms", target.getForms) or []:
                for top in _children(form):
                    try:
                        n = top.getUniqueName()
                        if not n or n in hints.HIDDEN or any(n == x[0] for x in slots):
                            continue
                        if _cls(top) in TRANSFORM_CLASSES:
                            slots.append((n, top.getDisplayName() or "Transform", "Params/Transform"))
                        elif _dtype(top) == "Image" and _cls(top) not in VALUE_CLASSES:
                            slots.append((n, top.getDisplayName() or n, "Params/Generators_Button"))
                    except Exception:
                        continue
        claimed = set()
        for name, label, icon in slots:
            p = _child(target, name)
            if p is None:
                continue
            if _cls(p) not in TRANSFORM_CLASSES:
                claimed.add(name)       # a transform's own values still count for "Other"
            shapes = self._shapes_of(p) if _dtype(p) == "Image" else None
            # every value starts closed: one line per value, its modifiers as tags
            slot = self._tree_slot(rows, row, 1, "%s/%s" % (key, name), label, icons + icon, p, True)
            if name == "source":
                row.static["sourceRow"] = slot.id
            if shapes:
                g, content = shapes
                self._tree_shapes(rows, slot, 2, "%s/%s/shapes" % (key, name), content,
                                  [name, "@%s|%s" % (g.getUniqueName(), g.getDisplayName()), "content"],
                                  target.getUniqueName(), "content", label="Shapes")
            self._tree_modifiers(rows, slot, p, 2, "%s/%s" % (key, name))
            slot.static["leaf"] = not any(r.parent is slot for r in rows)
        if is2d:
            claimed.add("transform" if enable3d else "transform3D")
        # Everything else that is driven goes under "Other".
        other = self._driven_names(target, claimed)
        if other:
            group = self._tree_row(rows, "tgroup", 1, row, key + "/other", {"label": "Parameters" if is_comp else "Other"})
            for i, dp in enumerate(other):
                self._tree_param(rows, group, 2, "%s/other/%s#%d" % (key, dp.getUniqueName(), i), dp)
        row.static["leaf"] = not any(r.parent is row for r in rows)
        row.static["skip"] = sorted(claimed)
        return tuple(dp.getUniqueName() for dp in other)

    def _build_tree(self):
        """Build the layer tree of the Selection Overview: the selected objects, top layer first."""
        rows = []
        order = list(enumerate(self._targets))
        order.sort(key=lambda pair: self._overview_order(pair[1]))
        for index, t in order:
            if not _alive(t) or self._target_key(t) in self._tree_hidden:
                continue
            before = len(rows)
            sig = self._guard("tree rows", self._tree_target, rows, t, index) if hasattr(t, "getForms") else None
            if sig is None:
                # nothing could be read: the strip alone
                del rows[before:]
                row = self._tree_row(rows, "tlayer", 0, None, "tree/" + self._target_key(t), {
                    "label": t.getDisplayName(), "index": index, "isLayer2D": False, "leaf": True})
                row.effects = [t]
                row.params = [None, None]
            else:
                self._tree_driven_sig[self._target_key(t)] = sig
        self._tree.reset(rows)
        self._apply_tree_visibility(refresh_all=True)

    def _apply_tree_visibility(self, refresh_all=False):
        """Hide the tree rows that sit below a folded row."""
        for i, row in enumerate(self._tree.rows):
            hidden = False
            a = row.parent
            while a is not None:
                if a.collapsed:
                    hidden = True
                    break
                a = a.parent
            if hidden != row.hidden:
                row.hidden = hidden
                self._tree.touch(i, RowModel.HiddenRole)
            if refresh_all and not hidden and self._refresh_tree_row(row):
                self._tree.touch(i, RowModel.StateRole)

    def _tags(self, p, nd):
        """Icons of the modifiers on a slot, shown next to its name. Only read where it is safe."""
        out = []
        try:
            for d in self._mod_dims(p, nd) or ():
                lst = p.getModifiersList(d)
                for i, m in enumerate(lst.getModifiers() if lst is not None else []):
                    name = m.getDisplayName()
                    out.append({"name": name, "icon": _eff_icon("mod", m), "enabled": bool(m.enabled),
                                "dim": d, "index": i, "selected": self._tag_selected(m)})
        except Exception:
            log("tags of %s not read:%s%s" % (p.getUniqueName() if _alive(p) else "?", NL, traceback.format_exc()))
        return out

    def _lists_enabled(self, p, nd):
        """The FX switch of a value: whether its modifier list(s) are on."""
        try:
            for d in self._mod_dims(p, nd) or ():
                lst = p.getModifiersList(d)
                if lst is not None and not bool(lst.enabled):
                    return False
        except Exception:
            pass
        return True

    def _tree_state(self, row):
        """What a tree row shows right now: a layer's switches and values, or a slot's
        generator, tags and FX state."""
        if row.kind == "tlayer":
            t = row.effects[0]
            if not _alive(t):
                return None
            state = {"name": t.getDisplayName(), "primary": bool(self._targets) and t is self._targets[0],
                     "color": "#808080", "number": ""}
            if isinstance(t, Autograph.LayerBase):
                try:
                    comp = self._tl.activeComposition if self._tl is not None else None
                    total = comp.getNumLayers() if comp is not None else 0
                    state["number"] = "%03d" % (total - t.getIndexInComposition()) if total else ""
                    c = t.param("uiColor").getValues(INV)
                    state["color"] = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v * 255)))) for v in c[:3])
                    for flag in ("visible", "solo", "locked", "enable3D"):
                        fp = t.param(flag)
                        state[flag] = bool(fp.getValues(INV)[0]) if fp is not None else False
                except Exception:
                    pass
            for name, helper in zip(("blend", "opacity"), row.params):
                if helper is not None:
                    hs = self._value_state(helper)
                    if hs is None:
                        return None
                    helper.state = hs
                    state[name] = hs
            src = self._rows_by_id.get(row.static.get("sourceRow", -1))
            if src is not None and src.params and _alive(src.params[0]):
                gens, _ = self._slot_signature(src.params[0], 1)
                names = [n for _, n in gens if n]
                state["gen"] = names[0] if names else ""
                state["genIcon"] = (effect_icon("gen", names[0], "Image") or
                                    source_icon(self._guard("source", src.params[0].getGeneratorEffect, 0))) if names else ""
            return state
        if row.kind in ("tslot", "tparam"):
            p = row.params[0]
            if not _alive(p):
                return None
            nd = row.static.get("nd", 1)
            state = {}
            self._slot_state(row, p, nd, state)
            tags = self._tags(p, nd)
            state["tags"] = tags
            state["fx"] = self._lists_enabled(p, nd)
            if row.kind == "tparam":
                state["driven"] = self._is_driven(p, nd)
            return state
        if row.kind == "effect":
            eff = row.effects[0]
            if not _alive(eff):
                return None
            return {"enabled": bool(eff.enabled),
                    "selected": row.static.get("effKind") == "mod" and self._tag_selected(eff)}
        if row.kind == "tshape":
            p = row.params[0]
            if not _alive(p) or _shape_sig(p) != row.sig:
                return None             # gone, or its entries changed: build the tree again
            sw = _shape_switch(p)
            return {"enabled": bool(sw.getValues(INV)[0]) if sw is not None else True}
        return {}

    def _refresh_tree_row(self, row):
        """Read a tree row's state again. True when it changed; a vanished object asks for a
        rebuild."""
        try:
            state = self._tree_state(row)
        except Exception:
            log("tree state of %r failed:\n%s" % (row.static.get("label"), traceback.format_exc()))
            state = row.state
        if state is None:
            self._rebuild_wanted = True
            return False
        if state != row.state:
            row.state = state
            return True
        return False

    def _refresh_tree_states(self):
        """Refresh the visible tree rows. Every tenth tick it also checks whether a value
        started or stopped being driven outside the panel, which changes the tree's rows."""
        if not self._show_overview:
            return
        for i, row in enumerate(self._tree.rows):
            if not row.hidden and self._refresh_tree_row(row):
                self._tree.touch(i, RowModel.StateRole)
        # Now and then, look for values that became driven (or stopped being) elsewhere.
        self._tree_scan_ticks += 1
        if self._tree_scan_ticks >= 10:
            self._tree_scan_ticks = 0
            for row in self._tree.rows:
                if row.kind != "tlayer" or "skip" not in row.static:
                    continue
                target = row.effects[0]
                if not _alive(target):
                    continue
                names = tuple(d.getUniqueName() for d in self._driven_names(target, row.static["skip"]))
                tkey = self._target_key(target)
                if names != self._tree_driven_sig.get(tkey):
                    known = tkey in self._tree_driven_sig
                    self._tree_driven_sig[tkey] = names
                    if known:
                        self._rebuild_wanted = True
                # a Shapes generator connected or taken away changes the rows below Source
                src = self._rows_by_id.get(row.static.get("sourceRow", -1))
                if src is not None and src.params and _alive(src.params[0]):
                    has = self._shapes_of(src.params[0]) is not None
                    had = any(r.kind == "tshape" and r.parent is src for r in self._tree.rows)
                    if has != had:
                        self._rebuild_wanted = True

    # ---- shapes (a Shapes generator's folders, shapes, fills, strokes)

    def _shape_row(self, rid):
        """(row, Param) of a shape row of the tree or of the Properties, or (None, None)."""
        row = self._rows_by_id.get(rid)
        if row is None or not row.static.get("shapeKind") or not row.params or not _alive(row.params[0]):
            return None, None
        return row, row.params[0]

    def _shape_changed(self):
        """A shape was added, removed or switched: read everything again now."""
        self._rebuild_wanted = True
        self._poll()

    @Slot(int, bool)
    def setShapeEnabled(self, rid, on):
        """The on / off button of a shape row (where a modifier's FX button sits)."""
        row, p = self._shape_row(rid)
        if row is None:
            return

        def run():
            for q in [x for x in row.params if _alive(x)]:
                sw = _shape_switch(q)
                if sw is not None:
                    sw.setValue(bool(on), INV, 0, True)
        own = self._begin_macro("Shape on / off")
        try:
            self._guard("setShapeEnabled", run)
        finally:
            if own:
                self._end_macro()
        for model in (self._model, self._tree):
            for i, r in enumerate(model.rows):
                if r.static.get("shapeKind"):
                    changed = self._refresh_row(r) if model is self._model else self._refresh_tree_row(r)
                    if changed:
                        model.touch(i, RowModel.StateRole)

    @Slot(int, result="QVariantList")
    def shapeAddChoices(self, rid):
        """What the plus of a folder can add without Autograph's own menu (the Inspector is not
        there, or does not show this layer): only what a script can make."""
        row, p = self._shape_row(rid)
        if row is None or row.static.get("shapeKind") != "group":
            return []
        return [{"label": "Group", "arg": "group"}, {"label": "Shape Cloner", "arg": "cloner"}]

    @Slot(int, str)
    def addShape(self, rid, what):
        """Add a folder or a cloner to a folder of shapes (the entries of shapeAddChoices)."""
        row, p = self._shape_row(rid)
        if row is None or _cls(p) != "ShapeGroupParam":
            return

        def run():
            item = Autograph.ShapeGroupParam() if what == "group" else Autograph.ShapeInstancerParam()
            self._made.append(item)
            p.addParam(item, True)
            if what == "group":
                taken = {c.getDisplayName() for c in _shape_items(p)}
                n = 1
                while "Group %d" % n in taken:
                    n += 1
                for setter in ("setUniqueName", "setDisplayName"):
                    try:
                        getattr(item, setter)("Group %d" % n)
                    except Exception:
                        pass
        self._guard("addShape", run)
        self._shape_changed()

    @Slot(int)
    def removeShape(self, rid):
        """Remove an entry of a Shapes generator from the folder (or shape) that holds it."""
        row, p = self._shape_row(rid)
        if row is None or not row.static.get("canRemoveShape"):
            return

        def run():
            holder = p.getParentParam()
            if holder is not None and hasattr(holder, "removeParam"):
                self._made.append(p)
                holder.removeParam(p, True)
        self._guard("removeShape", run)
        self._shape_changed()

    @Slot(result=str)
    def layersCompUnique(self):
        """The unique name of the composition the shown layers are in ("" when unknown)."""
        comp = self._guard("layers' composition", self._layers_comp)
        try:
            return comp.getUniqueName() if comp is not None else ""
        except Exception:
            return ""

    @Slot(int, result="QVariantMap")
    def shapeInfo(self, rid):
        """A shape row's static data (for the add menu when only the row's id is known)."""
        row, p = self._shape_row(rid)
        return dict(row.static) if row is not None else {}

    def _shape_root(self, p):
        """The top list of the Shapes generator that the entry p belongs to."""
        cur, top = p, p if _cls(p) == "ShapeGroupParam" else None
        for _ in range(64):
            cur = cur.getParentParam()
            if cur is None:
                break
            if _cls(cur) == "ShapeGroupParam":
                top = cur
        return top

    @Slot(int)
    def beginShapeAdd(self, rid):
        """Before an entry of Autograph's own add menu is run for the folder of this row.
        That menu is the top list's (the only one the panel can reach, ShapeMenu.qml), so it
        adds to the top list; endShapeAdd moves what came into this folder. One undo step."""
        self._shape_add = None
        row, p = self._shape_row(rid)
        top = self._guard("shape root", self._shape_root, p) if row is not None else None
        if top is None:
            return
        keep = None
        try:
            keep = list(self._tl.getSelectedRows()) if self._tl is not None else None
        except Exception:
            pass
        self._shape_add = (top, _shape_sig(top), self._begin_macro("Add shape"), keep)

    @Slot(int)
    def endShapeAdd(self, rid):
        """After that entry was run: move what it added into the row's folder when that is not
        the top list, and read the rows again."""
        pending, self._shape_add = self._shape_add, None
        if pending is None:
            return
        top, before, own, keep = pending
        row, p = self._shape_row(rid)

        def run():
            if row is None or _cls(p) != "ShapeGroupParam" or not _alive(top):
                return
            holder = p.getParentParam()
            if holder is None or _cls(holder) != "ShapeGroupParam":
                return      # the row is the top list itself
            for c in [c for c in _shape_items(top) if c.getUniqueName() not in before]:
                self._made.append(c)
                top.removeParam(c, True)
                p.addParam(c, True)
        try:
            self._guard("endShapeAdd", run)
        finally:
            if own:
                self._end_macro()
        # Autograph selects what it added in the Timeline; the panel would then show that
        # entry alone. The layer stays the selection.
        if keep is not None and self._tl is not None:
            self._guard("selection back", self._tl.setSelectedRows, keep)
        self._shape_changed()

    @Slot(int, result=int)
    def revealShape(self, rid):
        """A click on a shape's name in the layer tree: show that entry in the Properties (its
        layer becomes the one shown, the Source tab is opened, the rows above it unfolded).
        Returns the index of its row there, -1 when it is not shown."""
        row = self._rows_by_id.get(rid)
        if row is None or row.kind != "tshape":
            return -1
        top = row
        while top.parent is not None:
            top = top.parent
        owner = top.effects[0] if top.effects else None
        key = row.static.get("shapeKey")

        def find():
            for i, r in enumerate(self._model.rows):
                if r.kind == "group" and r.static.get("shapeKey") == key:
                    return i
            return -1
        if owner is None or not _alive(owner):
            return -1
        if self._focus or not self._ptargets or self._ptargets[0].getUniqueName() != owner.getUniqueName():
            self.setPrimary(top.static.get("index", 0))
        i = find()
        if i < 0 and any(t["id"] == "source" for t in self._tabs):
            self.clickTab("source", False)
            i = find()
        if i < 0:
            return -1
        chain, a = [], self._model.rows[i].parent
        while a is not None:
            chain.append(a)
            a = a.parent
        for r in chain:
            if r.collapsed:
                r.collapsed = False
                self._collapse[r.key] = False
                r.static = dict(r.static, collapsed=False)
                self._model.touch(self._model.rows.index(r), RowModel.RowRole)
        self._apply_visibility(refresh_all=True)
        return i

    @Slot(int)
    def toggleTreeCollapsed(self, rid):
        """Fold or unfold a row of the layer tree."""
        row = self._rows_by_id.get(rid)
        if row is None or row not in self._tree.rows:
            return
        row.collapsed = not row.collapsed
        self._collapse[row.key] = row.collapsed
        row.static = dict(row.static, collapsed=row.collapsed)
        self._tree.touch(self._tree.rows.index(row), RowModel.RowRole)
        self._apply_tree_visibility(refresh_all=True)

    @Slot(int)
    def toggleTreeShown(self, index):
        """A chip was clicked: show or hide that item in the tree."""
        if not (0 <= index < len(self._targets)):
            return
        key = self._target_key(self._targets[index])
        if key in self._tree_hidden:
            self._tree_hidden.discard(key)
        else:
            self._tree_hidden.add(key)
        self._guard("build tree", self._build_tree)
        self._refresh_overview(force=True)

    @Slot(int)
    def stepPrimary(self, direction):
        """The arrows in the overview header: show the previous / next selected item's properties."""
        n = len(self._targets)
        if n < 2:
            return
        order = sorted(range(n), key=lambda i: self._overview_order(self._targets[i]))
        pos = order.index(0)
        self.setPrimary(order[(pos + (1 if direction > 0 else -1)) % n])

    def _overview_order(self, t):
        try:
            return -t.getIndexInComposition() if isinstance(t, Autograph.LayerBase) else 0
        except Exception:
            return 0

    @Slot(int, bool)
    def setLayer3D(self, index, enabled):
        """The 2D / 3D switch on a layer's strip."""
        if not (0 <= index < len(self._targets)):
            return

        self._guard("setLayer3D", self._switch_dimension, [self._targets[index]], bool(enabled))
        self._structural_edit()

    # ------------------------------------------------------------------ custom tabs and parameters
    #
    # Autograph lets the user add tabs and parameters to an Effect whose supportsCustomParams()
    # is True (today: compositions). The Inspector's "+" tab and "Add parameter" menu are
    # reproduced with Effect.createAndAppendForm / FormParam.createAndAddParam.

    PARAM_TYPES = [("NumericParam", "Number"), ("Numeric2DParam", "2D Number"), ("Numeric3DParam", "3D Number"),
                   ("CheckBoxParam", "Checkbox"), ("ComboBoxParam", "Drop-Down Menu"), ("ColorParam", "Color"),
                   ("TextFieldParam", "Text"), ("TimeParam", "Time"), ("FileParam", "File"),
                   ("RectParam", "Rectangle"), ("ImageParam", "Image"), ("GradientParam", "Gradient"),
                   ("AudioParam", "Audio"), ("LinkParam", "Layer Reference"), ("GeomGroup2DParam", "Path Group"),
                   ("AffineTransform2DParam", "2D Transform"), ("AffineTransform3DParam", "3D Transform"),
                   ("Scene3DParam", "3D Scene"), ("CameraParam", "Camera"), ("FormGroupParam", "Group")]
    BUILTIN_FORMS = {"_mainForm", "renderParams", "colorManagementForm"}

    canCustomize = Property(bool, lambda self: self._can_customize, notify=tabsChanged)
    paramTypes = Property("QVariantList", lambda self: [{"id": i, "label": l} for i, l in Backend.PARAM_TYPES], constant=True)

    def _form_of_tab(self, tab_id):
        if not tab_id.startswith("form:") or not self._targets:
            return None
        return self._targets[0].getFormByName(tab_id[5:])

    @Slot()
    def addTab(self):
        """Add a custom tab to the shown object (compositions take custom tabs and parameters)."""
        def run():
            form = self._targets[0].createAndAppendForm(-1, True)
            self._active_tabs = ["form:" + form.getUniqueName()]
        if self._targets and self._can_customize:
            self._guard("addTab", run)
            self._rebuild_wanted = True
            self._poll()

    @Slot(str, str)
    def renameTab(self, tab_id, name):
        """Rename a custom tab."""
        def run():
            form = self._form_of_tab(tab_id)
            if form is not None and name.strip():
                form.setDisplayName(name.strip())
        self._guard("renameTab", run)
        self._rebuild_wanted = True
        self._poll()

    @Slot(str)
    def removeTab(self, tab_id):
        """Remove a custom tab with its parameters; Autograph's own tabs cannot be removed."""
        def run():
            form = self._form_of_tab(tab_id)
            if form is not None and form.getUniqueName() not in Backend.BUILTIN_FORMS:
                self._targets[0].removeForm(form, True)
                if tab_id in self._active_tabs:
                    self._active_tabs.remove(tab_id)
        self._guard("removeTab", run)
        self._rebuild_wanted = True
        self._poll()

    @Slot(str, str)
    def addParam(self, tab_id, plugin_id):
        """Add a parameter of the chosen type to a custom tab."""
        def run():
            form = self._form_of_tab(tab_id)
            if form is None:
                return
            label = dict(Backend.PARAM_TYPES).get(plugin_id, plugin_id)
            form.createAndAddParam(plugin_id, label, True)
        try:
            run()
        except Exception as e:
            log("addParam failed:\n" + traceback.format_exc())
            self.message.emit("Could not add the parameter: %s" % e)
        self._rebuild_wanted = True
        self._poll()

    @Slot("QVariantList")
    def removeParams(self, rids):
        """Delete key: remove the selected custom parameters in one undo step."""
        pairs = [self._custom_owner(self._rows_by_id.get(int(r))) for r in rids]
        pairs = [(f, p) for f, p in pairs if f is not None and p is not None]
        if not pairs:
            return

        def run():
            """Remove the selected custom parameters, as one undo step."""
            own = len(pairs) > 1 and self._begin_macro("Remove parameters")
            try:
                for form, p in pairs:
                    form.removeParam(p, True)
            finally:
                if own:
                    self._end_macro()
        self._guard("removeParams", run)
        self._rebuild_wanted = True
        self._poll()

    def _custom_owner(self, row):
        """(form, param) when the row is a top-level parameter of a custom tab."""
        tab_id = row.static.get("customTab") if row is not None else None
        if not tab_id or not row.params or not _alive(row.params[0]):
            return None, None
        return self._form_of_tab(tab_id), row.params[0]

    @Slot(int, str)
    def renameParam(self, rid, name):
        """Rename a custom parameter."""
        def run():
            form, p = self._custom_owner(self._rows_by_id.get(rid))
            if p is not None and name.strip():
                p.setDisplayName(name.strip())
        self._guard("renameParam", run)
        self._rebuild_wanted = True
        self._poll()

    @Slot(int)
    def removeParam(self, rid):
        """Remove one custom parameter."""
        def run():
            form, p = self._custom_owner(self._rows_by_id.get(rid))
            if form is not None and p is not None:
                form.removeParam(p, True)
        self._guard("removeParam", run)
        self._rebuild_wanted = True
        self._poll()

    # ------------------------------------------------------------------ test hook

    @Slot(result="QVariantList")
    def debugRows(self):
        """Plain snapshot of the rows, for the end-to-end tests."""
        return [{"id": r.id, "kind": r.kind, "depth": r.depth, "label": r.static.get("label"),
                 "hidden": r.hidden, "state": r.state, "editor": r.static.get("editor", ""),
                 "subDim": r.static.get("subDim", -1), "hasKids": bool(r.static.get("hasKids")),
                 "separated": bool(r.static.get("separated")), "parent": r.parent.id if r.parent else -1,
                 "tabs": [t["label"] for t in r.static.get("tabs", [])], "icon": r.static.get("icon", ""),
                 "isColor": bool(r.static.get("isColor")), "nd": r.static.get("nd", 1), "collapsed": bool(r.collapsed),
                 "nativePath": list(r.static.get("nativePath") or []),
                 "listPath": list(r.static.get("listPath") or []), "link": bool(r.static.get("linkCtl")),
                 "chans": list(r.static.get("chans") or []), "shape": r.static.get("shapeKind", ""),
                 "curve": bool(r.static.get("curve"))}
                for r in self._model.rows]

    @Slot(result="QVariantList")
    def debugTree(self):
        """Plain snapshot of the layer tree, for the end-to-end tests."""
        return [{"id": r.id, "kind": r.kind, "depth": r.depth, "label": r.static.get("label"),
                 "hidden": r.hidden, "state": r.state, "shape": r.static.get("shapeKind", ""),
                 "collapsed": bool(r.collapsed), "canAdd": bool(r.static.get("canAddShape")), "shapeKey": r.static.get("shapeKey", "")}
                for r in self._tree.rows]

    @Slot()
    def refreshNow(self):
        """Poll now instead of on the next tick (used by the tests)."""
        self._poll()
