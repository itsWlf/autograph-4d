"""Backend of the Outliner panel, an alternative to Autograph's Timeline.

Left: the layers of one composition as a tree (a layer sits below the layer it is parented
to), with the timeline's per-layer switches. Right: one strip per layer on a time axis. An
opened folder shows the layer's whole parameter tree below it (groups that fold, values with an
editor, their keyframes on the strip side; _walk_layer), or with the keyframes-only filter one
row per keyframed parameter.

Everything goes through the Python API:
- the strip is the layer's ``animatedVisibility`` Param (keyframes on / off) shifted by
  ``time_offset``; ``TimelinePanel.mapParamToTimelineTime`` converts layer time to comp time;
- a parent is a parent modifier on the transform the layer uses (``transform``, or
  ``transform3D`` for a layer switched to 3D) whose ``parent`` Param is linked (setDriverParam)
  to the transform the other layer uses (``ap_parent.py``). A layer's
  place in the tree is its real parent, unless ``ap_parent.PLACES`` gives it another one (a
  material; a layer with Reset Parent or a New Parent set in Attributes);
- current time, selection and the active composition are the native Timeline panel's
  (``project.getLastFocusedTimelinePanel()``); that panel only has to exist in the workspace.

The order of the rows is the render order: brothers are listed top of the stack first, and a
reorder in the Outliner rewrites the composition's stack so that it reads like the tree, top
row first (``_apply_order``). The number on a row is the layer's place in the render order.

Below the layers come the tracks of the audio mix the composition plays (``_refresh_audio``;
``ol_audio.py`` says what Autograph's audio is made of). A track is a ``_Layer`` with ``audio``
set and a row of the same kind as a layer's: the same tree, switches, bar and folder, read and
written through the names of ``NAMES``. What differs: a track follows nothing (its place in the
tree is the Outliner's own, ``_audio_places``), the Timeline can neither select it nor say
where its bar is, and its sections are ordered apart from the layers' (``AUDIO_SECTIONS``, the
bar in the head row of the audio part).
"""
import json
import math
import os
import time
import traceback

import Autograph
from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

try:
    from shiboken6 import isValid as _is_valid
except Exception:  # pragma: no cover
    def _is_valid(obj):
        return obj is not None

import ap_backend
from ap_backend import Row, RowModel, _children, _cls
from ap_log import log
import ap_hints as hints
import ap_parent
import ap_shortcuts
import ol_audio
import ol_wave

POLL_MS = 150
INV = Autograph.KeyFrame.InvalidTime
ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
FLAGS = {"visible": "visible", "solo": "solo", "locked": "locked", "threeD": "enable3D"}
# The Params behind a row, by what the Outliner calls them: of a layer, and of an audio track
# (ol_audio.py says what an audio track is made of). "vis": the on / off keyframes that are the
# ends of the bar; "offset": what moves the bar in time.
NAMES = {False: dict(FLAGS, vis="animatedVisibility", offset="time_offset"),
         True: dict(ol_audio.FLAGS, vis=ol_audio.VIS, offset=ol_audio.OFFSET)}
AUDIO_KEY = "a:"            # an audio track's key begins with it: tracks and layers can share a unique name
AUDIO_HEIGHT = (60.0, 132.0, 2000.0)    # the audio pane's rows: least, default and most height in unscaled pixels

# The layer menu (right click on a layer): which entries go into which of its lists. The
# names are entryIDs of the Timeline's own layer menu, which components/OlNativeMenu.qml reads:
# its sub-menus are edit, actions, switches ("Options"), retimingMenu, modesMenu, motionBlur,
# filterMenu, superSamplingMenu, addTrackerMenu. Backend.layerMenuNative lays them out.
def _move_key(curve, old, new):
    """Move a keyframe, as an undo step where Autograph has the flag for it (2027.1)."""
    try:
        return curve.moveKeyFrame(old, new, True)
    except TypeError:
        return curve.moveKeyFrame(old, new)


_made = []      # layers the Outliner made itself, kept referenced


# ---------------------------------------------------------------------- multi-edit (distribution)
# The Timeline's "Uniform" dropdown (compositionPanel.multiEditController) decides how several
# selected things move when one of them is dragged. The arithmetic is Autograph's own and not
# reachable; it was measured by dragging bars in the native Timeline (probes/probe_multiedit.py,
# outliner.md "Distribution modes"). Items are taken in list order; e is the dragged one.
MULTI_MODES = ["Uniform", "Linear", "Delta", "Additive", "Multiply", "Periodic", "Random"]
MULTI_LABELS = {"Delta": "Relative"}       # what the Timeline's dropdown calls it
MULTI_DEFAULT = {"mode": 0, "proportional": False, "multiplier": 0.5, "frequency": 0.5, "seed": 0,
                 "signedRange": True, "amplitude": 1.0}


def _rand01(seed, k):
    """A number in [0, 1) that depends only on seed and k (Random mode). Autograph's own
    generator could not be identified, so the numbers differ from the Timeline's."""
    x = (int(seed) * 374761393 + int(k) * 668265263 + 1442695041) & 0xFFFFFFFF
    x = ((x ^ (x >> 13)) * 1274126177) & 0xFFFFFFFF
    x = (x ^ (x >> 16)) & 0xFFFFFFFF
    return x / 4294967296.0


def multi_ratio(st, n, e, i):
    """How far item i of n moves when item e is dragged by 1, under the multi-edit state st
    (MULTI_DEFAULT's keys). The dragged item always moves by exactly the drag. Always a finite
    number: a ratio that cannot be worked out (a multiplier to a power too large for a float)
    is 1."""
    try:
        r = _multi_ratio(st, n, e, i)
    except (OverflowError, ValueError, TypeError, ZeroDivisionError):
        return 1.0
    return r if math.isfinite(r) else 1.0


def _multi_ratio(st, n, e, i):
    if i == e or n <= 1:
        return 1.0
    k = abs(i - e)
    mode = int(st.get("mode", 0))
    if mode == 1:                       # Linear: down to 0 at the far end
        if st.get("proportional"):
            span = e if i < e else (n - 1 - e)      # each side reaches 0 at its own end
        else:
            span = max(e, n - 1 - e)
        return 1.0 - k / float(span) if span > 0 else 1.0
    if mode == 3:                       # Additive
        return 1.0 + k
    if mode == 4:                       # Multiply
        return float(st.get("multiplier", 0.5)) ** k
    if mode == 5:                       # Periodic (the amplitude is not used)
        c = math.cos(2.0 * math.pi * float(st.get("frequency", 0.5)) * k)
        return c if st.get("signedRange", True) else (c + 1.0) / 2.0
    if mode == 6:                       # Random
        r = _rand01(st.get("seed", 0), k)
        return float(st.get("amplitude", 1.0)) * ((2.0 * r - 1.0) if st.get("signedRange", True) else r)
    return 1.0                          # Uniform, Delta ("Relative")


LM_EDIT = ["copy", "paste", "pasteShared", "duplicate", "duplicateShared", "unshare", "reset", "remove"]
LM_ACTIONS = ["resetTimeOffset", "moveLayersUp", "moveLayersDown", "reverseLayers", "createLayerGroupFromSelection",
              "removeMask", "maskFromActive", "parentFromActive", "followActiveTrack"]
LM_SWITCHES = ["enableSourceModifiers", "adjustmentLayer", "preserveTransparency", "blendPassThrough", "enableMask",
               "invertMask", "useMaskBbox", "transformMask", "transformBeforeModifiers", "orientAlongPath",
               "vectorMaterial", "guideLayer"]
LM_TOGGLES = ["toggle3D"]       # of Autograph's Options; shown in "Toggles" behind the Outliner's own three
LM_TIMELINE = ["splitLayer", "setInPoint", "setOutPoint", "moveLayerInPoint", "moveLayerOutPoint"]   # in Autograph: under Actions
LM_WHOLE = ["filterMenu", "superSamplingMenu", "retimingMenu", "motionBlur", "modesMenu", "addTrackerMenu"]
LM_SUBCOMP = "createSubCompositionFromSelection"
# Autograph's entries that the Outliner does itself: its own slot respects locked layers and
# its own bookkeeping (the tree places, the ghost parents after a 2D / 3D switch).
LM_OWN = {"remove": "remove", "toggle3D": "threeD"}
KEY_SCAN_PER_POLL = 4       # layers whose params are searched for keyframes per poll
OPEN_WALK_EVERY = 3         # polls between two walks of the parameters of a layer whose folder is open
CURVE_PUSH_GAP = 4          # polls between two pushes of the curve rows (curve mode)
MAX_KEY_ROWS = 60           # rows of the keyframes-only view per layer
# The parameter tree of an open folder: how much of a layer is walked.
MAX_PARAM_NODES = 3000      # groups, values and effects per layer
MAX_SLOT_DEPTH = 3          # generators / modifiers followed below a value (a modifier's modifier: 2)
# Row ids: a layer row is uid * ROW_ID_STRIDE; the rows of its parameters follow it, one id per
# parameter path, handed out once per layer and session (_pid), so an id stays the same while a
# folder is open, folded or shown in the keyframes-only view. ROW_ID_STRIDE * the highest uid must
# stay below 2**31 (QML slots take a 32-bit int): about 21,000 layers per session.
ROW_ID_STRIDE = 100000
LANE_KINDS = ("key", "param")       # rows with keyframes on the strip side
PARAM_KINDS = ("param", "pgroup")   # rows of the parameter tree
EDITABLE = ("num", "bool", "choice", "string")
# Waits counted in polls (POLL_MS each).
LISTS_EVERY = 6             # the composition and viewer lists are read again every 6th poll (~0.9 s)
GHOST_WATCH_TICKS = 14      # after a 2D / 3D switch, ghost parent links are undone for ~2 s
EXT_DROP_TICKS = 20         # a drop from the Project panel waits ~3 s for its new layer
VIEWER_WAIT_TICKS = 4       # a linked viewer gets ~0.6 s to follow the Timeline by itself
HISTORY_MAX = 30            # compositions the back button remembers
NO_SNAP = -1e9              # snap time meaning "no edge snapped"


def _val(p, default=None):
    try:
        return p.getValues(INV)[0]
    except Exception:
        return default


def _has_keys(p):
    """Whether a Param has keyframes. Some list Params have no such call (a layer's Trackers is
    an Autograph.TrackerList): they have none."""
    try:
        return bool(p.hasKeyFrames())
    except Exception:
        return False


_failed_once = set()        # what the polls could not read, logged once per session


def _log_once(what, key):
    if key not in _failed_once:
        _failed_once.add(key)
        log("outliner: %s (logged once):\n%s" % (what, traceback.format_exc()))


class _Layer:
    """One layer of the shown composition as the Outliner sees it: its tree place, real
    parent, strip and keyframed values (rebuilt by _refresh_layers)."""
    __slots__ = ("uid", "layer", "audio", "key", "name", "parent", "real", "differs", "unlinked", "kids", "depth", "index", "keyed",
                 "keyed_params", "pnodes", "a", "scale", "segs", "local_keys", "last")

    def __init__(self, uid, layer, audio=False):
        self.uid = uid
        self.layer = layer
        self.audio = audio          # a track of the composition's audio mix (an Autograph.AudioLayer)
        self.key = ""               # what the folds are kept by: the unique name (an audio track's behind AUDIO_KEY)
        self.name = ""
        self.parent = None          # _Layer: the parent in the tree
        self.real = None            # _Layer: the layer it is really parented to
        self.differs = False        # follows another layer than its tree parent (or none)
        self.unlinked = False       # placed below a layer it should follow but is not linked to
        self.kids = []
        self.depth = 0
        self.index = 0              # place in the composition's stack, 0 = bottom
        self.keyed = False
        self.keyed_params = []      # [(label, Param, path)]: the keyframes-only view
        self.pnodes = []            # [_PNode]: the whole parameter tree (Backend._walk_layer)
        self.a = 0.0                # comp time of layer time 0
        self.scale = 1.0            # comp seconds per layer second
        self.segs = []              # visible ranges in comp time
        self.local_keys = []        # [(layer time, bool)] of animatedVisibility
        self.last = False

    def pname(self, what):
        """The unique name of the Param behind `what` (NAMES), or None when this kind of row
        has none (an audio track has no lock and no 2D / 3D)."""
        return NAMES[self.audio].get(what)

    def p(self, what):
        """That Param, or None."""
        name = NAMES[self.audio].get(what)
        if not name:
            return None
        try:
            return self.layer.param(name)
        except Exception:
            return None


class _PNode:
    """One entry of a layer's parameter tree, as Backend._walk_layer finds it.

    kind: "group" (a Param with Params below it), "effect" (a generator or modifier applied to
    the Param above it), "value" (a Param that holds a value) or "info" (any other Param: a
    curve, a gradient, a link to a layer, a list without entries). path: the unique names from
    the layer down ("/compOpts/opacity", "/source/@gen/color", "/transform/@mod0/amount"); it
    names the row's id (Backend._pid)."""
    __slots__ = ("kind", "path", "label", "obj", "depth", "parent", "pcls", "counts", "lane", "kids", "keyed_below", "flat")

    def __init__(self, kind, path, label, obj, depth, parent, pcls=""):
        self.kind = kind
        self.path = path
        self.label = label
        self.obj = obj              # the Param (the Effect for "effect")
        self.depth = depth          # 0 = directly below the layer
        self.parent = parent        # index of the node above it in the list, -1 = the layer
        self.pcls = pcls            # class of the Param above (units of a transform's values)
        self.counts = False         # has keyframes that count (makes the layer "keyed")
        self.lane = False           # its keyframes are drawn (not the default curve of an unused time remap)
        self.kids = False           # has nodes below it
        self.keyed_below = False    # a node below it counts: the group starts unfolded
        self.flat = label           # its label in the keyframes-only view ("Blend Mode > Opacity")


# The sections of a layer's row on the tree side, in their default order: id, title, width in
# unscaled pixels (0 = takes what is left), whether it can be hidden, the icon the title bar
# shows where the title does not fit, and (min, max) width when the user can resize it. The user reorders and hides them in the bar above
# the rows; Outliner.qml has one block per id in its row (search "section:"). To add one: a
# line here and a block there.
SECTIONS = [("keys", "Keys", 25, True, ICONS + "ProjectWindow/Folder", None),
            ("tree", "Tree", 0, False, "", None),
            ("source", "Source", 27, True, ICONS + "Medias_Types/Video", None),
            ("settings", "Settings", 158, True, "", (86, 600)),     # blend mode, opacity (takes the width), 2D / 3D
            ("switches", "Switches", 80, True, "", None)]           # visible, solo, lock
# The same for the rows of the audio tracks, which have a bar of sections of their own (the head
# row of the audio part): the user orders and hides them apart from the layers'.
AUDIO_SECTIONS = [("keys", "Keys", 25, True, ICONS + "ProjectWindow/Folder", None),
                  ("tree", "Audio Tracks", 0, False, "", None),
                  ("source", "Source", 27, True, ICONS + "Params/Sound", None),
                  ("settings", "Volume", 158, True, "", (86, 600)),     # the volume box takes the width
                  ("switches", "Switches", 80, True, "", None)]         # on / off, solo (as wide as the layers', so that both line up)


def _guide_param(layer):
    """The Param that makes a layer a guide layer (shown in the viewer, left out of renders),
    or None for a layer that has none (only 2D layers have it)."""
    try:
        p = layer.param("isGuideLayer")
        if p is None:
            p = getattr(layer, "isGuideLayer", None)
        return p
    except Exception:
        return None


class Backend(QObject):
    changed = Signal()          # composition, lists, switches of the panel
    timeChanged = Signal()
    viewChanged = Signal()
    message = Signal(str)
    catalogChanged = Signal(str)    # for the generator popup shared with the Attributes panel
    snapChanged = Signal()
    multiChanged = Signal()     # the multi-edit (distribution) state
    keyBoxChanged = Signal()    # the box around the selected keyframes

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = RowModel(self)
        self._arows = RowModel(self)        # the rows of the audio tracks: a pane of their own below the layers
        self._project = None
        self._tl = None
        self._tl_first = None
        self._tl_comp_prev = None
        self._comp = None
        self._comp_id = ""
        self._compositions = []
        self._comp_objs = {}
        self._viewers = []
        self._projsel = None        # the Project panel's selection, made when a drop needs it
        self._link = ""             # viewer panel the composition follows ("" = none)
        self._layers = []           # _Layer in display order
        self._by_uid = {}
        self._uids = {}             # layer unique name -> uid
        self._uid = 0
        self._row_sig = None
        self._collapsed = set()     # layer names
        self._keys_open = set()     # layer names
        # Both are per composition: layer names repeat from one composition to the next, so
        # each composition has its own pair, kept here by the composition's unique name. The
        # two attributes above are the pair of the composition shown.
        self._fold = {"": (self._collapsed, self._keys_open)}
        self._sel = []
        self._anchor = -1
        self._time = 0.0
        self._fps = 30.0
        self._start = 0.0
        self._duration = 10.0
        self._timecode = "0:00:00:00"
        self._view = [0.0, 10.0]
        self._view_comp = None
        self._filter = ""
        self._key_only = False
        self._split = 0.36
        self._sections = [[x[0], True] for x in SECTIONS]     # [id, shown] in the user's order
        self._sec_widths = {}       # id -> width, for the sections the user resized
        self._asections = [[x[0], True] for x in AUDIO_SECTIONS]    # the same for the rows of the audio tracks
        self._asec_widths = {}
        self._mix = None            # the audio mix the composition plays (Autograph.AudioMix) ...
        self._mix_item = None       # ... its project item ...
        self._mix_id = ""           # ... and that item's unique name ("": the composition has no audio)
        self._mixes = []            # [{id, name}] of the project's audio mixes, for the audio popup
        self._audio = []            # _Layer of the mix's tracks, in display order
        self._audio_open = True     # the audio pane shows its tracks (the footer's button, the arrow in its head)
        self._audio_height = AUDIO_HEIGHT[1]    # height of the pane's rows, in unscaled pixels (its head is dragged)
        self._audio_places = {}     # mix id -> {track unique name: unique name of the track it hangs below}
        self._audio_keep = []       # audio layers made here, kept referenced (as _keep)
        self._audio_recopy = []     # (when, original, copy): bars of copied tracks to set once more
        self._arow_sig = None
        self._tick = 0
        self._scan_at = 0
        self._drag = None
        self._has_timeline = True
        self._active = True
        self._pending_project = None
        self._blend_menu = []
        self._key_sel = set()       # selected keyframes: (key row id, comp time rounded)
        self._marquee_base = None   # (layer uids, keys) selected when a rectangle selection began
        self._pending_comp = None   # composition chosen in the dropdown, applied outside the click
        self._viewer_want = None    # (composition, poll tick) the linked viewer should reach
        self._tl_first = None       # the workspace's first Timeline panel, looked up now and then
        self._tl_comp_prev = None   # the composition that Timeline showed at the last poll
        self._viewer_forced = 0
        self._add_button = None     # the Timeline's "new layer" button (its menu is reused)
        self._engine = None         # an Attributes backend, used for its generator popup slots
        self._keep = []             # layers made from layer presets, kept referenced: a collected wrapper of an object Autograph still uses crashes it
        self._timeline_item = None  # the Timeline's QML item (drops from the Project panel)
        # Replace mode: the Timeline panel this Outliner is shown in (its content item, and a
        # function that gives that panel's label). The Outliner then works through that
        # Timeline and no other.
        self._bound_item = None
        self._bound_label = None
        self._history = []          # composition ids to go back to (double click on a composition layer)
        self._menu_unknown = ()     # entries of Autograph's layer menu the plan did not name, as last logged
        self._snap_time = NO_SNAP   # comp time a Shift-drag of a strip is snapped to (NO_SNAP: none)
        self._ext_drop = None       # (layer names before, target uid, where, last poll tick) of a
        #                             drop from the Project panel whose new layers are still to be placed
        self._3d_prev = {}          # layer name -> enable3D at the last poll
        self._parents_prev = None   # layer name -> parent name (or None) at the last poll
        self._ghost_watch = None    # (switched layer names, parents before, last poll tick)
        self._next_add_search = 0.0
        self._paint = None          # (flag, value, with children) of a switch drag (flagPaintBegin)
        self._paint_macro = False   # that drag opened an undo macro
        self._curve_mode = False    # the strip side shows Autograph's curve editor (OlCurvePane.qml)
        self._curve_pick = set()    # ids of the key rows chosen to be the only curves shown
        self._curve_seen = -1       # how many rows the Timeline had selected right after our last push
        self._curve_pushed = 0      # poll tick of that push
        self._curve_hold = False    # another panel put a curve into the editor: leave the Timeline's selection alone
        self._pids = {}             # uid -> {parameter path: number}: the ids of a layer's parameter rows
        self._pfold = {}            # (composition, layer unique name, parameter path) -> unfolded, as the user left it
        self._pcur = None           # id of the parameter row the arrow keys are on (None: on the layers)
        self._walk_now = set()      # uids whose parameters are walked again on the next poll
        self._prow = {}             # id -> Row of the parameter rows shown
        self._choice_cache = {}     # id -> the entries of a dropdown value
        self._edit_macro = False    # a drag on a number field opened an undo step (beginEdit)
        self._poll_stats = (0, 0.0, 0.0)    # polls, their total and longest time in ms (pollStats)
        self._multi = dict(MULTI_DEFAULT)   # the Timeline's multi-edit state, as QML hands it over
        self._key_box = {"on": False}       # the box around the selected keyframes (keyBox)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties for QML

    rows = Property(QObject, lambda self: self._rows, constant=True)
    audioRows = Property(QObject, lambda self: self._arows, constant=True)
    compId = Property(str, lambda self: self._comp_id, notify=changed)
    compName = Property(str, lambda self: self._comp_name(), notify=changed)
    compositions = Property("QVariantList", lambda self: self._compositions, notify=changed)
    viewers = Property("QVariantList", lambda self: self._viewers, notify=changed)
    link = Property(str, lambda self: self._link, notify=changed)
    hasTimeline = Property(bool, lambda self: self._has_timeline, notify=changed)
    hasComposition = Property(bool, lambda self: self._comp is not None, notify=changed)
    selectionCount = Property(int, lambda self: len(self._sel), notify=changed)
    nativeAddButton = Property(QObject, lambda self: self._add_button, notify=changed)
    canGoBack = Property(bool, lambda self: bool(self._history), notify=changed)
    curveMode = Property(bool, lambda self: self._curve_mode, notify=changed)
    snapTime = Property(float, lambda self: self._snap_time, notify=snapChanged)
    multiEdit = Property("QVariantMap", lambda self: dict(self._multi), notify=multiChanged)
    hasAudio = Property(bool, lambda self: self._mix is not None, notify=changed)
    audioName = Property(str, lambda self: self._mix_name(), notify=changed)
    audioId = Property(str, lambda self: self._mix_id, notify=changed)
    audioOpen = Property(bool, lambda self: self._audio_open, notify=changed)
    audioCount = Property(int, lambda self: len(self._audio), notify=changed)
    audioHeight = Property(float, lambda self: self._audio_height, notify=changed)
    keyBox = Property("QVariantMap", lambda self: dict(self._key_box), notify=keyBoxChanged)

    def _set_snap(self, t):
        if abs(t - self._snap_time) > 1e-9:
            self._snap_time = t
            self.snapChanged.emit()
    nativeTimelineItem = Property(QObject, lambda self: self._timeline_item, notify=changed)
    filterText = Property(str, lambda self: self._filter, notify=changed)
    keyOnly = Property(bool, lambda self: self._key_only, notify=changed)
    time = Property(float, lambda self: self._time, notify=timeChanged)
    timecode = Property(str, lambda self: self._timecode, notify=timeChanged)
    frame = Property(int, lambda self: int(round(self._time * self._fps)), notify=timeChanged)
    fps = Property(float, lambda self: self._fps, notify=changed)
    compStart = Property(float, lambda self: self._start, notify=changed)
    compDuration = Property(float, lambda self: self._duration, notify=changed)
    viewStart = Property(float, lambda self: self._view[0], notify=viewChanged)
    viewEnd = Property(float, lambda self: self._view[1], notify=viewChanged)

    def _set_split(self, v):
        v = max(0.15, min(0.8, float(v)))
        if abs(v - self._split) > 1e-4:
            self._split = v
            self.changed.emit()

    split = Property(float, lambda self: self._split, _set_split, notify=changed)

    def _set_active(self, v):
        if bool(v) != self._active:
            self._active = bool(v)
            if self._active:
                self._poll()

    active = Property(bool, lambda self: self._active, _set_active, notify=changed)

    # ------------------------------------------------------------------ lifetime and persistence

    def release_handles(self):
        """Drop everything that belongs to the project (called when it closes)."""
        if self._projsel is not None:
            self._guard("project selection", self._projsel.release)
            self._projsel = None
        self._project = None
        self._tl = None
        self._tl_first = None
        self._tl_comp_prev = None
        self._comp = None
        self._comp_id = ""
        # the folds belong to the project's compositions
        self._collapsed, self._keys_open = set(), set()
        self._fold = {"": (self._collapsed, self._keys_open)}
        self._comp_objs = {}
        self._compositions = []
        self._layers = []
        self._by_uid = {}
        self._mix = self._mix_item = None
        self._mix_id = ""
        self._mixes = []
        self._audio = []
        self._audio_places = {}
        self._audio_keep = []
        self._sel = []
        self._key_sel = set()
        self._marquee_base = None
        self._pending_comp = None
        self._viewer_want = None
        self._drag = None
        self._keep = []
        self._row_sig = self._arow_sig = None
        self._prow = {}
        self._pcur = None
        self._choice_cache = {}
        self._walk_now = set()
        self._edit_macro = False    # the project that held it is gone
        self._pfold = {}
        self._pids = {}
        self._key_box = {"on": False}
        self.keyBoxChanged.emit()
        self._rows.reset([])
        self._arows.reset([])
        self.changed.emit()

    def shutdown(self):
        """Autograph is quitting: stop polling, drop the handles and the Timeline's items."""
        self._timer.stop()
        self.release_handles()
        self._add_button = None
        self._timeline_item = None
        if self._engine is not None:
            try:
                self._engine.shutdown()
            except Exception:
                pass
            self._engine = None

    def save_state(self):
        """What the workspace keeps: the divider, the sections of a row (order, shown, widths),
        and the viewer the panel follows when it follows one. (init.py packs this before
        Autograph gets it: see ap_store.py.)"""
        state = {"split": self._split, "sections": [[i, bool(on)] for i, on in self._sections],
                 "sectionWidths": dict(self._sec_widths),
                 "audioSections": [[i, bool(on)] for i, on in self._asections],
                 "audioSectionWidths": dict(self._asec_widths), "audioOpen": bool(self._audio_open),
                 "audioHeight": round(float(self._audio_height), 1)}
        if self._link:
            state["link"] = self._link
        return state

    def load_state(self, data):
        """Take back what the workspace kept: the divider, the sections of a row and the viewer
        the panel follows. Only printable text counts as a viewer's name."""
        data = data or {}
        try:
            self._split = max(0.15, min(0.8, float(data.get("split", 0.36))))
        except (TypeError, ValueError):
            pass
        link = data.get("link")
        self._link = link if isinstance(link, str) and link.strip() and link.isprintable() else ""
        self._sections, self._sec_widths = self._load_sections(data.get("sections"), data.get("sectionWidths"), SECTIONS)
        self._asections, self._asec_widths = self._load_sections(data.get("audioSections"), data.get("audioSectionWidths"),
                                                                 AUDIO_SECTIONS)
        self._audio_open = bool(data.get("audioOpen", True))
        try:
            self._audio_height = max(AUDIO_HEIGHT[0], min(AUDIO_HEIGHT[2], float(data.get("audioHeight", AUDIO_HEIGHT[1]))))
        except (TypeError, ValueError):
            self._audio_height = AUDIO_HEIGHT[1]
        self.changed.emit()

    def _load_sections(self, saved, saved_widths, table):
        """([[id, shown]], {id: width}) of the sections of `table`, from what the workspace kept."""
        known = [x[0] for x in table]
        got = []
        for e in saved or []:
            try:
                if e[0] in known and e[0] not in [g[0] for g in got]:
                    got.append([e[0], bool(e[1]) or not self._section(e[0], table)[3]])
            except Exception:
                pass
        # a section this version has and the saved data has not: shown, right behind the one
        # it follows by default
        for k, sid in enumerate(known):
            if sid not in [g[0] for g in got]:
                before = [g[0] for g in got]
                at = before.index(known[k - 1]) + 1 if k > 0 and known[k - 1] in before else len(got)
                got.insert(at, [sid, True])
        widths = {}
        for sid, w in (saved_widths.items() if isinstance(saved_widths, dict) else []):
            sec = self._section(sid, table)
            try:
                if sec is not None and sec[5]:
                    widths[sid] = max(sec[5][0], min(sec[5][1], float(w)))
            except (TypeError, ValueError):
                pass
        return got, widths

    # ------------------------------------------------------------------ sections of a row
    # Two sets: of the layers' rows, and (audio=True) of the audio tracks' rows.

    @staticmethod
    def _section(sid, table=SECTIONS):
        return next((x for x in table if x[0] == sid), None)

    def _secs(self, audio):
        """(the table, [[id, shown]], {id: width}) of one of the two sets."""
        return (AUDIO_SECTIONS, self._asections, self._asec_widths) if audio else (SECTIONS, self._sections, self._sec_widths)

    def _section_list(self, audio=False):
        table, shown, widths = self._secs(audio)
        return [{"id": i, "title": self._section(i, table)[1], "width": widths.get(i, self._section(i, table)[2]),
                 "icon": self._section(i, table)[4], "resizable": bool(self._section(i, table)[5])}
                for i, on in shown if on]

    sections = Property("QVariantList", lambda self: self._section_list(), notify=changed)
    audioSections = Property("QVariantList", lambda self: self._section_list(True), notify=changed)

    def _section_menu(self, audio):
        table, shown, _widths = self._secs(audio)
        return [{"id": i, "label": self._section(i, table)[1], "checked": bool(on), "off": not self._section(i, table)[3]}
                for i, on in shown]

    def _toggle_section(self, sid, audio):
        table, shown, _widths = self._secs(audio)
        for e in shown:
            if e[0] == sid and self._section(sid, table)[3]:
                e[1] = not e[1]
                self.changed.emit()
        return self._section_menu(audio)

    def _set_section_width(self, sid, width, audio):
        table, _shown, widths = self._secs(audio)
        sec = self._section(sid, table)
        if sec is None or not sec[5]:
            return
        w = max(sec[5][0], min(sec[5][1], float(width)))
        if abs(w - widths.get(sid, sec[2])) > 0.5:
            widths[sid] = w
            self.changed.emit()

    def _move_section(self, sid, to, audio):
        _table, secs, _widths = self._secs(audio)
        cur = next((e for e in secs if e[0] == sid), None)
        if cur is None:
            return
        shown = [e for e in secs if e[1] and e is not cur]
        hidden = [e for e in secs if not e[1] and e is not cur]
        to = max(0, min(len(shown), int(to)))
        shown.insert(to, cur)
        new = shown + hidden
        if [e[0] for e in new] != [e[0] for e in secs]:
            secs[:] = new
            self.changed.emit()

    @Slot(result="QVariantList")
    def sectionMenu(self):
        """The list behind a right click on the titles above the rows: every section, checked
        when shown. The tree itself cannot be hidden."""
        return self._section_menu(False)

    @Slot(str, result="QVariantList")
    def toggleSection(self, sid):
        """Show or hide a section of the rows. Returns the menu as it is now."""
        return self._toggle_section(sid, False)

    @Slot(str, float)
    def setSectionWidth(self, sid, width):
        """The width of a section that can be resized, in unscaled pixels."""
        self._set_section_width(sid, width, False)

    @Slot(str, int)
    def moveSection(self, sid, to):
        """Put a section at place `to` among the shown ones."""
        self._move_section(sid, to, False)

    @Slot(result="QVariantList")
    def audioSectionMenu(self):
        """sectionMenu for the rows of the audio tracks."""
        return self._section_menu(True)

    @Slot(str, result="QVariantList")
    def toggleAudioSection(self, sid):
        """toggleSection for the rows of the audio tracks."""
        return self._toggle_section(sid, True)

    @Slot(str, float)
    def setAudioSectionWidth(self, sid, width):
        """setSectionWidth for the rows of the audio tracks."""
        self._set_section_width(sid, width, True)

    @Slot(str, int)
    def moveAudioSection(self, sid, to):
        """moveSection for the rows of the audio tracks."""
        self._move_section(sid, to, True)

    def save_project(self):
        """What the project file keeps: the tree places that are not the real parents (shared
        with the Attributes panel, ap_parent.PLACES), the folded layers, and the composition
        shown. (The layer order is the render order, which the project holds itself.)"""
        state = {"collapsed": sorted(self._collapsed),
                 "collapsedBy": {cid: sorted(c) for cid, (c, _k) in self._fold.items() if cid and c}}
        state.update(ap_parent.save())      # "organised", "resetParent", "inheritDimension", "unlinked"
        if self._comp_id:
            state["composition"] = self._comp_id
        places = {mix: dict(p) for mix, p in self._audio_places.items() if p}
        if places:
            state["audioPlaces"] = places       # where audio tracks hang in the tree (only the Outliner knows)
        return state

    def load_project(self, data):
        """Keep the project's data until the compositions are listed (applied in _poll_impl);
        the tree places are loaded at once."""
        self._pending_project = data if isinstance(data, dict) else None
        ap_parent.load(self._pending_project)

    # ------------------------------------------------------------------ helpers

    def _guard(self, what, fn, *args):
        """Call fn(*args); an exception is logged and None returned, so that one failing call
        does not stop the panel."""
        try:
            return fn(*args)
        except Exception:
            log("outliner: %s failed:\n%s" % (what, traceback.format_exc()))
            return None

    def _comp_name(self):
        try:
            return self._comp.getDisplayName() if self._comp is not None else ""
        except Exception:
            return ""

    def _macro(self, name, fn):
        """Run fn as one undo step where the project offers it."""
        proj = self._project
        began = False
        try:
            proj.beginUndoMacro(name)
            began = True
        except Exception:
            pass
        try:
            return fn()
        except Exception:
            log("outliner: %s failed:\n%s" % (name, traceback.format_exc()))
        finally:
            if began:
                try:
                    proj.endUndoMacro()
                except Exception:
                    pass

    def _frame(self, t):
        return round(t * self._fps) / self._fps if self._fps > 0 else t

    # ------------------------------------------------------------------ polling

    def _poll(self):
        if self._active:
            t0 = time.perf_counter()
            self._guard("poll", self._poll_impl)
            ms = (time.perf_counter() - t0) * 1000.0
            n, total, top = self._poll_stats
            self._poll_stats = (n + 1, total + ms, max(top, ms))

    def _poll_impl(self):
        """One tick of the timer: wait while the project loads, drop everything when it is gone,
        then follow the Timeline and the linked viewer, read the layers, the time and the
        selection again, and refresh the rows."""
        project = Autograph.app.getActiveProject()
        if project is not None and not project.isClosingProject() and project.loadingSerialization:
            # Also true for a moment after a paste in the Timeline (seen after
            # applyClipboardToSelection). Wait; do not drop everything as for a closing project.
            return
        if project is None or project.isClosingProject():
            if self._project is not None:
                self.release_handles()
            return
        if ap_parent.busy():
            return      # a staged 2D / 3D switch is running (ap_parent.busy says why)
        if project is not self._project:
            self.release_handles()
            self._project = project
        self._tick += 1
        tl = self._first_timeline(project)
        if (tl is None) == self._has_timeline:
            self._has_timeline = tl is not None
            self.changed.emit()
        self._tl = tl
        self._find_add_button()
        if self._tick % LISTS_EVERY == 1 or not self._compositions:
            self._refresh_lists()
        if self._pending_project is not None and self._comp_objs:
            data, self._pending_project = self._pending_project, None
            by = data.get("collapsedBy")
            self._fold = {}
            if isinstance(by, dict):
                for cid, names in by.items():
                    self._fold[str(cid)] = (set(str(x) for x in names or []), set())
            else:   # a project saved before the folds were kept per composition
                self._fold[str(data.get("composition") or self._comp_id)] = (set(str(x) for x in data.get("collapsed") or []), set())
            self._collapsed, self._keys_open = self._fold.setdefault(self._comp_id, (set(), set()))
            # where the audio tracks hang in the tree (applied here, not when the data arrives:
            # the first poll of a project drops what belonged to the one before)
            places = data.get("audioPlaces")
            self._audio_places = {str(mix): {str(k): str(v) for k, v in p.items()}
                                  for mix, p in (places.items() if isinstance(places, dict) else []) if isinstance(p, dict)}
            want = self._comp_objs.get(str(data.get("composition") or ""))
            if want is not None and not self._link:
                self._use_composition(want)
        self._pick_composition()
        self._refresh_time()
        if self._drag is None or self._tick % 2 == 0:
            self._refresh_layers()
        self._guard("dimensions", ap_parent.sync_dimensions, self._comp)    # Inherit Dimension
        self._place_external_drop()
        self._refresh_selection()
        if self._curve_mode:
            self._curve_upkeep()
        self._scan_keys()
        if ol_wave.busy():
            ol_wave.work()          # a sound file's waveform is read a slice per poll
        self._audio_recopy_tick()
        self._refresh_rows()

    def bind_native(self, item, label_of):
        """Replace mode: this Outliner sits inside the Timeline panel whose content item is
        `item`; label_of(item) gives that panel's label, which is the displayName of its
        TimelinePanel object. Called before anything is loaded into the backend."""
        self._bound_item, self._bound_label = item, label_of

    def _find_add_button(self):
        """The Timeline's "new layer" button. Its menu model lists every kind of layer and
        each entry can be triggered, so the Outliner's plus shows the same list."""
        if (self._add_button is not None and _is_valid(self._add_button)
                and self._timeline_item is not None and _is_valid(self._timeline_item)):
            return
        if time.monotonic() < self._next_add_search:
            return
        self._next_add_search = time.monotonic() + 3.0
        found = panel_item = None
        try:
            bound = self._bound_item if self._bound_item is not None and _is_valid(self._bound_item) else None
            # bound: only this Timeline's own items; else the first Timeline of the windows
            for root in ([bound] if bound is not None else [w.property("contentItem") for w in QGuiApplication.topLevelWindows()]):
                stack = [root] if root is not None else []
                while stack and (found is None or panel_item is None):
                    it = stack.pop()
                    if it.objectName() == "newLayerButton":
                        found = it
                        continue
                    if panel_item is None and it.metaObject().className().startswith("CompositionPanelContent"):
                        panel_item = it     # its compositionPanel takes drops from the Project panel
                    stack.extend(it.childItems())
                if found is not None:
                    break
        except Exception as e:
            log("outliner: looking for the Timeline's items failed: %s" % e)
        if found is not self._add_button or panel_item is not self._timeline_item:
            self._add_button, self._timeline_item = found, panel_item
            self.changed.emit()

    def _refresh_lists(self):
        """List the project's compositions and its viewers, for the two dropdowns."""
        comps, objs = [], {}
        try:
            for item in self._project.getAllProjectItems():
                eff = item.getMainEffectInstance()
                if isinstance(eff, Autograph.Composition):
                    uid = eff.getUniqueName()
                    if uid and uid not in objs:
                        objs[uid] = eff
                        comps.append({"id": uid, "label": eff.getDisplayName()})
        except Exception:
            log("outliner: listing compositions failed:\n" + traceback.format_exc())
            return
        mixes = self._guard("audio mixes", lambda: [{"id": item.getUniqueName(), "name": item.getDisplayName()}
                                                    for item, _mix in ol_audio.mixes(self._project)]) or []
        if mixes != self._mixes:
            self._mixes = mixes
            self.changed.emit()
        viewers = [{"id": "", "label": "Not linked"}]
        for p in self._project.getPanels():
            if isinstance(p, Autograph.ViewerPanel):
                viewers.append({"id": p.displayName, "label": p.displayName})
        self._comp_objs = objs
        if comps != self._compositions or viewers != self._viewers:
            self._compositions, self._viewers = comps, viewers
            self.changed.emit()

    def _first_timeline(self, project):
        """The Timeline the Outliner works through and keeps in step: the first one of the
        workspace ("Timeline 1"), whichever Timeline had the focus last. Looked up again every
        few polls (panels come and go with the layout); without any, the one Autograph names
        as last focused."""
        if self._tl_first is None or self._tick % LISTS_EVERY == 1:
            found = None
            try:
                tls = [p for p in project.getPanels() if isinstance(p, Autograph.TimelinePanel)]
                if tls and self._bound_item is not None and _is_valid(self._bound_item):
                    # replace mode: the Timeline this Outliner sits in, told by its label
                    label = self._bound_label(self._bound_item)
                    found = next((p for p in tls if str(p.displayName) == label), None)
                if tls and found is None:
                    found = min(tls, key=lambda p: (len(str(p.displayName)), str(p.displayName)))
            except Exception:
                log("outliner: looking for the first Timeline failed:\n" + traceback.format_exc())
            if found is not self._tl_first:
                self._tl_first = found
                self._tl_comp_prev = None
        return self._tl_first if self._tl_first is not None else project.getLastFocusedTimelinePanel()

    def _show_in_timeline(self, comp):
        """Make the Outliner's Timeline show this composition."""
        if comp is None or self._tl is None:
            return
        try:
            if self._tl.activeComposition is not comp:
                self._tl.activeComposition = comp
            self._tl_comp_prev = comp
        except Exception:
            log("outliner: setting the Timeline's composition failed:\n" + traceback.format_exc())

    def _viewer(self):
        """The viewer panel the Outliner is linked to, or None."""
        if not self._link:
            return None
        for p in self._project.getPanels():
            if isinstance(p, Autograph.ViewerPanel) and p.displayName == self._link:
                return p
        return None

    def _pick_composition(self):
        """Which composition the Outliner shows, and with it its Timeline (the first one):
        the two always show the same.
          - Linked to a viewer: what the viewer shows. Opening a composition in that viewer
            therefore opens it in the Timeline too.
          - The Timeline was switched to another composition (in the Timeline itself, by a
            double click in the Project panel): the Outliner follows, and a linked viewer is
            given a moment to follow as well before it is set.
          - Otherwise the chosen composition stays, and a Timeline that shows another one is
            put back on it."""
        want = None
        tl_comp = self._guard("timeline composition", lambda: self._tl.activeComposition) if self._tl is not None else None
        switched = tl_comp is not None and self._tl_comp_prev is not None and tl_comp is not self._tl_comp_prev
        self._tl_comp_prev = tl_comp
        viewer = self._viewer()
        if switched and tl_comp is not self._comp and self._guard("alive", lambda: tl_comp.getUniqueName() in self._comp_objs):
            self._use_composition(tl_comp)
            if viewer is not None:
                self._viewer_want = (tl_comp, self._tick + VIEWER_WAIT_TICKS)
        if viewer is not None:
            src = self._guard("viewer source", lambda: viewer.mainSource)
            if self._viewer_want is not None:
                # A composition was just chosen here. A viewer that follows the Timeline gets
                # there by itself; only one that has not after a few polls is set directly.
                comp, deadline = self._viewer_want
                if src is comp:
                    self._viewer_want = None
                elif self._tick >= deadline:
                    self._viewer_want = None
                    self._viewer_forced += 1
                    self._guard("viewer source", setattr, viewer, "mainSource", comp)
                    src = comp
                else:
                    src = None
            if isinstance(src, Autograph.Composition):
                want = src
        if want is None:
            want = self._comp
            alive = want is not None and self._guard("alive", lambda: want.isInProject() and want.getUniqueName() in self._comp_objs)
            if not alive:
                want = None
                if self._tl is not None:
                    want = self._guard("timeline composition", lambda: self._tl.activeComposition)
                if want is None and self._comp_objs:
                    want = next(iter(self._comp_objs.values()))
        if want is not self._comp:
            self._use_composition(want)
        elif want is not None and tl_comp is not want:
            self._show_in_timeline(want)        # the Timeline drifted: the Outliner decides

    def _use_composition(self, comp):
        """Show another composition: forget the layers of the old one and make the Timeline show
        the new one too."""
        self._comp = comp
        self._comp_id = comp.getUniqueName() if comp is not None else ""
        self._collapsed, self._keys_open = self._fold.setdefault(self._comp_id, (set(), set()))
        self._layers, self._by_uid, self._uids, self._sel = [], {}, {}, []
        self._audio, self._mix, self._mix_item, self._mix_id = [], None, None, ""      # read again for the new composition
        self._key_sel = set()
        self._3d_prev, self._parents_prev, self._ghost_watch = {}, None, None
        self._row_sig = None
        self._drop_drag()
        self._pids = {}             # the layers get new uids, so the old ids are never asked for again
        # The Timeline is the engine for time and selection, so it shows the same composition.
        self._show_in_timeline(comp)
        self.changed.emit()

    def _refresh_time(self):
        """Read the composition's frame rate, start and length, and the Timeline's current time."""
        comp, tl = self._comp, self._tl
        if comp is None:
            return
        fps, start, dur = float(comp.framerate or 30.0), float(comp.startingTime), float(comp.duration)
        if (fps, start, dur) != (self._fps, self._start, self._duration):
            self._fps, self._start, self._duration = fps, start, dur
            self.changed.emit()
        if self._view_comp != (self._comp_id, start, dur):
            self._view_comp = (self._comp_id, start, dur)
            self.fitView()
        if tl is None:
            return
        tc = tl.currentTime
        t = float(tl.timecodeToSeconds(tc))
        code = "%d:%02d:%02d:%02d" % (tc.hour, tc.minute, tc.second, tc.frame)
        if abs(t - self._time) > 1e-9 or code != self._timecode:
            self._time, self._timecode = t, code
            self.timeChanged.emit()

    # ------------------------------------------------------------------ layers

    def _parent_layer(self, layer):
        """The layer this one is really parented to."""
        return ap_parent.parent_layer(layer)

    def _drop_ghost_parents(self, items):
        """Autograph remembers every layer that was ever parented to a layer. When that layer
        is switched between 2D and 3D it rebuilds the parent modifier of all of them a moment
        later, also of layers that were un-parented since. So after
        a switch, a layer that had no parent before it and now hangs below the switched layer
        is un-parented again. Works on the real parents (L.real), before the tree is made."""
        names = {id(L): L.layer.getUniqueName() for L in items}
        now3d = {names[id(L)]: bool(_val(L.layer.param("enable3D"), False)) for L in items}
        switched = {n for n, v in now3d.items() if n in self._3d_prev and self._3d_prev[n] != v}
        self._3d_prev = now3d
        if switched and self._parents_prev is not None:
            old = self._ghost_watch
            base = old[1] if old is not None else dict(self._parents_prev)
            self._ghost_watch = (switched | (old[0] if old is not None else set()), base, self._tick + GHOST_WATCH_TICKS)
        watch = self._ghost_watch
        if watch is not None:
            who, base, until = watch
            if self._tick > until:
                self._ghost_watch = None
            else:
                for L in items:
                    n = names[id(L)]
                    if (L.real is not None and names[id(L.real)] in who and n in base and base[n] is None
                            and not ap_parent.recently_linked(L.layer)):
                        # relink, not set_parent: the layer jumped when the ghost link came, so
                        # it is not kept in place (it jumps back)
                        if self._guard("ghost parent", ap_parent.relink, L.layer, None):
                            L.real = None
        self._parents_prev = {names[id(L)]: (names[id(L.real)] if L.real is not None else None) for L in items}

    def _locked(self, L):
        return bool(_val(L.p("locked"), False))        # an audio track has no lock

    def _unlocked(self, layers, what):
        """Layers that may be changed; says so when a locked one was left out."""
        free = [L for L in layers if not self._locked(L)]
        if len(free) != len(layers):
            self.message.emit("Locked layers cannot be %s. Unlock them first." % what)
        return free

    def _refresh_layers(self):
        """Read the composition's layers and build the tree. A layer's place in the tree is its
        real parent (the parent modifier on its transform), unless ap_parent.PLACES gives it
        another (a material; a layer with Reset Parent or a New Parent). Brothers are ordered
        by their place in the composition's stack, top first."""
        comp = self._comp
        if comp is None:
            if self._layers or self._audio or self._mix is not None:
                self._layers, self._by_uid, self._audio = [], {}, []
                self._mix = self._mix_item = None
                self._mix_id = ""
            return
        raw = list(comp.getLayers())
        known = {id(L.layer): L for L in self._layers}
        items = []
        for i, layer in enumerate(raw):
            L = known.get(id(layer))
            uname = layer.getUniqueName()
            if L is None or L.layer is not layer:
                uid = self._uids.get(uname)
                if uid is None:
                    self._uid += 1
                    uid = self._uids[uname] = self._uid
                L = _Layer(uid, layer)
            L.key = uname
            L.index = i
            L.name = layer.getDisplayName()
            L.kids = []
            L.parent = None
            L.real = None
            L.differs = False
            L.unlinked = False
            items.append(L)
        # Matched by unique name: the wrapper a link hands back is not always the one the
        # composition lists (switching a layer between 2D and 3D broke the tree).
        by_name = {L.key: L for L in items}
        for L in items:
            p = self._guard("parent", self._parent_layer, L.layer)
            P = by_name.get(self._guard("parent name", p.getUniqueName)) if p is not None else None
            if P is not None and P is not L:
                L.real = P
        self._drop_ghost_parents(items)
        for L in items:
            # the real parent, or a place of its own (materials, Reset Parent)
            real = L.real.layer if L.real is not None else None
            P = by_name.get(ap_parent.tree_parent_name(self._comp, L.layer, real) or "")
            L.parent = P if P is not L else None
            L.differs = ap_parent.differs(self._comp, L.layer, real)
            L.unlinked = ap_parent.unlinked(self._comp, L.layer, real)
        for L in items:         # a loop of parents shows flat instead of vanishing
            seen, p = set(), L.parent
            while p is not None:
                if p is L or id(p) in seen:
                    L.parent = None
                    break
                seen.add(id(p))
                p = p.parent
        # brothers in render order, top of the stack first
        items.sort(key=lambda L: -L.index)
        for L in items:
            if L.parent is not None:
                L.parent.kids.append(L)
        flat = []

        def walk(L, depth):
            """Flatten the tree depth first, noting each layer's depth and whether it is its
            parent's last child."""
            L.depth = depth
            flat.append(L)
            for k, kid in enumerate(L.kids):
                kid.last = k == len(L.kids) - 1
                walk(kid, depth + 1)
        for L in items:
            if L.parent is None:
                walk(L, 0)
        self._layers = flat
        tl = self._tl
        for L in flat:
            self._guard("strip", self._read_strip, L, tl)
        self._guard("audio tracks", self._refresh_audio)
        self._by_uid = {L.uid: L for L in flat + self._audio}

    def _mix_name(self):
        try:
            return self._mix_item.getDisplayName() if self._mix_item is not None else ""
        except Exception:
            return ""

    def _refresh_audio(self):
        """Read the audio mix the composition plays (ol_audio.linked_name) and its tracks, top
        of the mix first, as _refresh_layers reads the layers. An audio track follows nothing:
        the track it hangs below in the tree is a place the Outliner keeps (_audio_places, saved
        in the project)."""
        name = ol_audio.linked_name(self._comp)
        if name != self._mix_id or (name and not ap_backend._alive(self._mix)):
            item = self._project.getItemByName(name) if name else None
            mix = item.getMainEffectInstance() if item is not None else None
            if not isinstance(mix, Autograph.AudioMix):
                item = mix = None
            self._mix, self._mix_item, self._mix_id = mix, item, (name if mix is not None else "")
            self._audio = []
            self._row_sig = None
            self.changed.emit()
        mix = self._mix
        if mix is None:
            self._audio = []
            return
        raw = list(mix.getLayers())                     # bottom to top
        known = {id(L.layer): L for L in self._audio}
        items = []
        for i, layer in enumerate(raw):
            L = known.get(id(layer))
            key = AUDIO_KEY + layer.getUniqueName()
            if L is None or L.layer is not layer:
                uid = self._uids.get(key)
                if uid is None:
                    self._uid += 1
                    uid = self._uids[key] = self._uid
                L = _Layer(uid, layer, True)
            L.key = key
            L.index = i
            L.name = layer.getDisplayName()
            L.kids = []
            L.parent = None
            items.append(L)
        places = self._audio_places.get(self._mix_id) or {}
        by_name = {L.key[len(AUDIO_KEY):]: L for L in items}
        for L in items:
            P = by_name.get(places.get(L.key[len(AUDIO_KEY):], ""))
            L.parent = P if P is not L else None
        for L in items:         # a loop of places shows flat
            seen, p = set(), L.parent
            while p is not None:
                if p is L or id(p) in seen:
                    L.parent = None
                    break
                seen.add(id(p))
                p = p.parent
        items.sort(key=lambda L: -L.index)
        for L in items:
            if L.parent is not None:
                L.parent.kids.append(L)
        flat = []

        def walk(L, depth):
            L.depth = depth
            flat.append(L)
            for k, kid in enumerate(L.kids):
                kid.last = k == len(L.kids) - 1
                walk(kid, depth + 1)
        for L in items:
            if L.parent is None:
                walk(L, 0)
        self._audio = flat
        for L in flat:
            self._guard("audio bar", self._read_strip, L, None)

    def _read_strip(self, L, tl):
        """Read a layer's bar: where its time 0 sits in the composition and how fast its time
        runs (asked from the Timeline for two points), and the ranges in which it is visible,
        from the on / off keyframes of its animatedVisibility Param. An audio track: the same
        from its on / off keyframes (Autograph sets them to the sound's length), placed by its
        time offset and speed, which the Timeline cannot be asked for (ol_audio.bar)."""
        vis = L.p("vis")
        if vis is None:
            L.segs, L.local_keys = [], []
            return
        if L.audio:
            a, L.scale = ol_audio.bar(L.layer)
            L.a = a
        else:
            a, b = 0.0, 1.0
            if tl is not None:
                a = float(tl.mapParamToTimelineTime(vis, 0.0))
                b = float(tl.mapParamToTimelineTime(vis, 1.0))
            L.a, L.scale = a, (b - a) if abs(b - a) > 1e-9 else 1.0
        keys = sorted((float(k.time), bool(k.value)) for k in vis.getCurve(0).getKeyFrames())
        L.local_keys = keys
        lo, hi = self._start, self._start + self._duration
        segs = []
        if not keys:
            # a track without keyframes has no sound yet: no bar, where a layer's fills the composition
            if _val(vis, True) and not L.audio:
                segs.append([lo, hi])
        else:
            on_from = None
            for t, v in keys:
                ct = a + L.scale * t
                if v and on_from is None:
                    on_from = ct
                elif not v and on_from is not None:
                    segs.append([on_from, ct])
                    on_from = None
            if on_from is not None:
                segs.append([on_from, max(hi, on_from)])
        L.segs = [[min(s, e), max(s, e)] for s, e in segs]

    def _refresh_selection(self):
        """Take over the Timeline's selection (the layer selected last stays the primary one)."""
        tl = self._tl
        if tl is None or self._drag is not None:
            return
        try:
            effects = [r.model[0] for r in tl.getSelectedRows()]
        except Exception:
            return
        sel = [L.uid for L in self._layers if any(e is L.layer for e in effects)]
        # audio tracks are no rows of the Timeline's selection (ol_audio.py): theirs stays as it is
        sel += [u for u in self._sel if u in self._by_uid and self._by_uid[u].audio]
        if set(sel) != set(self._sel):
            primary = [u for u in self._sel if u in sel]
            self._sel = [u for u in sel if u not in primary] + primary
            self.changed.emit()

    def _push_selection(self):
        """Make the Outliner's selection the Timeline's, so that the Inspector and the
        Attributes panel follow."""
        tl = self._tl
        if tl is None:
            return
        self._curve_hold = False
        rows = []
        for uid in self._sel:
            L = self._by_uid.get(uid)
            if L is not None and not L.audio:
                row = self._guard("row", tl.getRow, L.layer)
                if row is not None:
                    rows.append(row)
        if self._curve_mode:
            rows.extend(self._guard("curve rows", self._curve_rows, tl) or [])
        self._guard("select", tl.setSelectedRows, rows)
        self._curve_seen = self._selected_count(tl)
        self._curve_pushed = self._tick

    # ------------------------------------------------------------------ curve editor

    def _selected_count(self, tl):
        try:
            return len(tl.getSelectedRows())
        except Exception:
            return -1

    def _curve_rows(self, tl):
        """The Timeline rows of the curves to draw: the keyframed values of the selected layers,
        or of those only the key rows picked by a click on their name (curvePick). The curve
        editor draws what is selected in the Timeline, and a layer row alone draws nothing."""
        self._curve_pick = {rid for rid in self._curve_pick if rid // ROW_ID_STRIDE in self._sel}
        out = []
        for uid in self._sel:
            L = self._by_uid.get(uid)
            if L is None or L.audio:
                continue        # an audio track's values have no rows in the Timeline's selection
            if L.key not in self._keys_open:
                # closed key rows are only rescanned now and then
                self._walk_soft(L)
            for _label, p, path in L.keyed_params[:MAX_KEY_ROWS]:
                if self._curve_pick and self._pid(L.uid, path) not in self._curve_pick:
                    continue
                if p.getUniqueName() == "animatedVisibility":
                    continue    # on / off: nothing to draw
                try:
                    dims = int(getattr(p, "numDimensions", 1) or 1)
                except Exception:
                    dims = 1
                for d in range(dims):
                    try:
                        if p.getCurve(d).getKeyFrameCount() == 0:
                            continue
                        row = tl.getRow(p, d)
                    except Exception:
                        continue
                    if row is not None:
                        out.append(row)
        return out

    def _curve_upkeep(self):
        """In curve mode: when the Timeline's selection is no longer what we made it (a layer
        picked in the viewer, a new keyframed value), select the curves' rows again."""
        tl = self._tl
        if tl is None or self._drag is not None or self._curve_hold or self._tick - self._curve_pushed < CURVE_PUSH_GAP:
            return
        if self._selected_count(tl) != self._curve_seen:
            self._push_selection()

    @Slot(bool)
    def setCurveMode(self, on):
        """Show Autograph's curve editor in place of the strips, or the strips again."""
        on = bool(on)
        if on == self._curve_mode:
            return
        self._curve_mode = on
        self._curve_pick = set()
        self._push_selection()
        self.changed.emit()
        self._row_sig = None
        self._refresh_rows()

    @Slot()
    def adoptCurveMode(self):
        """The Timeline this Outliner sits in went into curve mode by itself: its own graph
        button was pressed, or another panel put a curve there (the Attributes panel's curve
        button). Show the editor here. When values are selected in the Timeline, they are the
        curves somebody asked for and stay selected; with layers selected, or nothing, the
        Outliner selects the curves of its layers as its own button would."""
        if self._curve_mode:
            return
        values = False
        try:
            values = self._tl is not None and any(r.model[1] is not None for r in self._tl.getSelectedRows())
        except Exception:
            values = False
        if not values:
            self.setCurveMode(True)
            return
        self._curve_mode = True
        self._curve_pick = set()
        self._curve_hold = True
        self._curve_seen = self._selected_count(self._tl)
        self.changed.emit()
        self._row_sig = None
        self._refresh_rows()

    @Slot()
    def showCurveEditor(self):
        """Another panel is about to put a curve into Autograph's curve editor (the Attributes
        panel's button on a curve value such as a Color Curves channel): show the editor here,
        and keep the Timeline's selection as that panel makes it until a layer or a key row is
        chosen in the Outliner again."""
        self.setCurveMode(True)
        self._curve_hold = True

    @Slot(int, bool)
    def curvePick(self, rid, ctrl):
        """A click on a key row's name in curve mode: draw only this value's curve (with Ctrl:
        add it to, or take it from, the ones drawn). No key row picked = all of them."""
        uid = rid // ROW_ID_STRIDE
        if uid not in self._by_uid:
            return
        if uid not in self._sel:
            self._sel = [uid]
            self._anchor = uid
            self._curve_pick = set()
        if ctrl:
            self._curve_pick.symmetric_difference_update({rid})
        else:
            self._curve_pick = set() if self._curve_pick == {rid} else {rid}
        self._push_selection()
        self.changed.emit()
        self._refresh_rows()

    # ------------------------------------------------------------------ keyframes

    def _pid(self, uid, path):
        """The row id of a layer's parameter: uid * ROW_ID_STRIDE + a number given to the path the
        first time it is seen and kept for the session, so that the id survives a folder being
        folded, re-walked or shown as the keyframes-only view (the keyframe selection and the
        picked curves hold ids)."""
        known = self._pids.setdefault(uid, {})
        n = known.get(path)
        if n is None:
            n = len(known) + 1
            if n >= ROW_ID_STRIDE:
                log("outliner: more than %d parameter paths seen on one layer; its row ids start again" % ROW_ID_STRIDE)
                known.clear()
                n = 1
            known[path] = n
        return uid * ROW_ID_STRIDE + n

    def _walk_layer(self, L):
        """Walk a layer's parameters, as Autograph's Timeline unfolds a layer: the Params of its
        forms in their order (groups with their Params below them), and below a Param that takes
        a generator or modifiers (the source, an image input, a transform, a value with one
        dimension) the generator and each modifier with their own Params. The rules are the
        Attributes panel's (ap_backend._add_param): what holds a value is a value, what has
        children a group, anything else is shown but not edited; ap_hints.HIDDEN is left out, and
        so is the transform a 2D layer does not use (transform or transform3D).

        Sets L.pnodes (the whole tree, [_PNode] in display order), L.keyed_params (the
        keyframes-only view: [(label, Param, path)]) and L.keyed.

        Not read: the modifier lists of a Param with several dimensions (reading one pins how
        many lists it has, see ap_backend._mod_dims), so a modifier on a Position is not listed;
        the generator of such a Param is not listed either."""
        nodes = []
        layer = L.layer
        vis_path = [None]
        vis_name = L.pname("vis")       # the on / off keyframes that are the bar's ends

        def add(kind, path, label, obj, depth, parent, pcls=""):
            nodes.append(_PNode(kind, path, label, obj, depth, parent, pcls))
            return len(nodes) - 1

        def walk_effect(eff, prefix, depth, parent, eff_depth):
            """The Params of a layer, generator or modifier, form by form (an object with
            several forms gets a group per form)."""
            try:
                forms = list(eff.getForms())
            except Exception:
                log("outliner: forms of %s not read:\n%s" % (_cls(eff), traceback.format_exc()))
                return
            try:
                remap = False if isinstance(eff, Autograph.AudioLayer) else bool(_val(eff.param("enableTimeRemap"), False))
                skip = set()
                if isinstance(eff, Autograph.Layer2D):
                    skip = {"transform"} if bool(_val(eff.param("enable3D"), False)) else {"transform3D"}
            except Exception:
                log("outliner: switches of %s not read:\n%s" % (_cls(eff), traceback.format_exc()))
                remap, skip = False, set()
            several = len(forms) > 1
            for form in forms:
                fprefix, fdepth, fparent = prefix, depth, parent
                if several:
                    fname = form.getUniqueName() or "form"
                    flabel = form.getDisplayName() or hints.humanize(fname)
                    fprefix = "%s/#%s" % (prefix, fname)
                    fparent = add("group", fprefix, flabel, form, depth, parent)
                    fdepth = depth + 1
                for p in _children(form):
                    try:
                        if p.getUniqueName() in skip:
                            continue
                    except Exception:
                        continue
                    walk_param(p, fprefix, fdepth, fparent, _cls(form), remap, eff_depth)

        def walk_param(p, prefix, depth, parent, pcls, remap, eff_depth):
            """One Param: a value, a group with its Params, or an "info" entry."""
            if len(nodes) >= MAX_PARAM_NODES:
                return
            try:
                name = p.getUniqueName()
            except Exception:
                return
            if not name or name in hints.HIDDEN:
                return
            cls = _cls(p)
            path = "%s/%s" % (prefix, name)
            label = p.getDisplayName() or name
            if cls in ap_backend.VALUE_CLASSES:
                i = add("value", path, label, p, depth, parent, pcls)
                # the default curve of a time remap that is off is not drawn; the visibility's
                # two default keyframes are the strip's ends, which do not count
                nodes[i].lane = not (name == "timeRemap" and not remap)
                if name == vis_name:
                    try:
                        nodes[i].counts = p.getCurve(0).getKeyFrameCount() > 2
                    except Exception:
                        nodes[i].counts = False
                    if eff_depth == 0 and vis_path[0] is None:
                        vis_path[0] = path
                else:
                    nodes[i].counts = nodes[i].lane and _has_keys(p)
                if cls in ap_backend.NUMERIC_CLASSES or cls in ("BoolParamBase", "StringParamBase"):
                    walk_slot(p, path, depth + 1, i, eff_depth)
                return
            kids = _children(p) if depth < ap_backend.MAX_PARAM_DEPTH else []
            slot = ap_backend._dtype(p) in ap_backend.SLOT_TYPES
            if not kids and not slot:
                i = add("info", path, label, p, depth, parent, pcls)
                nodes[i].lane = True
                nodes[i].counts = _has_keys(p)
                return
            i = add("group", path, label, p, depth, parent, pcls)
            if slot:
                walk_slot(p, path, depth + 1, i, eff_depth)
            for k in kids:
                walk_param(k, path, depth + 1, i, cls, remap, eff_depth)

        def walk_slot(p, path, depth, parent, eff_depth):
            """The generator and the modifiers applied to a Param with one dimension."""
            if eff_depth >= MAX_SLOT_DEPTH or len(nodes) >= MAX_PARAM_NODES:
                return
            try:
                if int(p.numDimensions) != 1:
                    return      # its modifier lists must not be read passively (ap_backend._mod_dims)
                gen = p.getGeneratorEffect(0)
                if gen is not None and gen.getDisplayName():
                    i = add("effect", path + "/@gen", gen.getDisplayName(), gen, depth, parent)
                    walk_effect(gen, path + "/@gen", depth + 1, i, eff_depth + 1)
                lst = p.getModifiersList(0)
                for k, mod in enumerate(lst.getModifiers() if lst is not None else []):
                    mpath = "%s/@mod%d" % (path, k)
                    i = add("effect", mpath, mod.getDisplayName() or "Modifier", mod, depth, parent)
                    walk_effect(mod, mpath, depth + 1, i, eff_depth + 1)
            except Exception:
                log("outliner: generator / modifiers of %s not read:\n%s" % (path, traceback.format_exc()))

        walk_effect(layer, "", 0, -1, 0)
        # what is below what: folds, and the labels of the keyframes-only view
        for n in reversed(nodes):
            if n.parent >= 0:
                up = nodes[n.parent]
                up.kids = True
                if n.counts or n.keyed_below:
                    up.keyed_below = True
        for n in nodes:
            # an effect starts the label afresh ("Constant > Color", "Parent Transform >
            # Amount"), and the group of a form is not named (as in the key rows before the tree)
            base = nodes[n.parent].flat if n.parent >= 0 else ""
            if n.kind == "effect":
                n.flat = n.label
            elif n.path.rsplit("/", 1)[-1].startswith("#"):
                n.flat = base
            else:
                n.flat = "%s > %s" % (base, n.label) if base else n.label
        keyed = [(n.flat, n.obj, n.path) for n in nodes
                 if n.counts and not (n.kind == "value" and n.path == vis_path[0])][:MAX_KEY_ROWS]
        # The layer's visibility. Its two default keyframes are just the strip's ends, so alone
        # they do not make the layer "keyframed"; with other rows, or more keys, it is listed.
        try:
            vis = L.p("vis")
            n = vis.getCurve(0).getKeyFrameCount() if vis is not None else 0
            if n > 2 or (n > 0 and keyed):
                keyed.insert(0, ("Enabled" if L.audio else "Visible", vis, vis_path[0] or "/@visible"))
        except Exception:
            log("outliner: visibility keyframes not read:\n" + traceback.format_exc())
        L.pnodes = nodes
        L.keyed_params = keyed
        L.keyed = bool(keyed)

    def _any_keys(self, L):
        """Whether a layer has keyframes that count (the red folder), by the rules of
        _walk_layer, without building its tree: it stops at the first one found, and it does not
        look at the generators and modifiers of single values (those of the source, an image
        input or a transform it does)."""
        layer = L.layer
        vis_name = L.pname("vis")
        try:
            vis = L.p("vis")
            if vis is not None and vis.getCurve(0).getKeyFrameCount() > 2:
                return True
        except Exception:
            # runs for a few layers on every poll: one line is enough
            _log_once("visibility keyframes not read", "visibility")

        def found(owner, depth):
            """True when a Param below this layer / generator / modifier counts."""
            try:
                remap = False if isinstance(owner, Autograph.AudioLayer) else bool(_val(owner.param("enableTimeRemap"), False))
                forms = list(owner.getForms())
                skip = set()        # the transform a 2D layer does not use, as in _walk_layer
                if isinstance(owner, Autograph.Layer2D):
                    skip = {"transform"} if bool(_val(owner.param("enable3D"), False)) else {"transform3D"}
            except Exception:
                return False
            stack = [p for form in forms for p in reversed(_children(form))]
            while stack:
                p = stack.pop()
                try:
                    name = p.getUniqueName()
                    if (not name or name in hints.HIDDEN or name in skip or name == vis_name
                            or (name == "timeRemap" and not remap)):
                        continue
                    if _cls(p) in ap_backend.VALUE_CLASSES:
                        if _has_keys(p):
                            return True
                        continue
                    kids = _children(p)
                    if not kids and _has_keys(p):
                        return True
                    stack.extend(reversed(kids))
                    if depth < MAX_SLOT_DEPTH and ap_backend._dtype(p) in ap_backend.SLOT_TYPES and int(p.numDimensions) == 1:
                        gen = p.getGeneratorEffect(0)
                        if gen is not None and gen.getDisplayName() and found(gen, depth + 1):
                            return True
                        lst = p.getModifiersList(0)
                        if any(found(m, depth + 1) for m in (lst.getModifiers() if lst is not None else [])):
                            return True
                except Exception:
                    # runs for a few layers on every poll: one line per kind of failure is enough
                    _log_once("keyframes of a %s not read" % _cls(p), _cls(p))
            return False
        return found(layer, 0)

    def _scan_keys(self):
        """Searching every layer for keyframes each poll is too slow: a few layers per poll, the
        layers whose folder is open every OPEN_WALK_EVERY polls, and those an edit asked for. A
        layer whose folder is closed is only asked whether it has keyframes (_any_keys); its
        tree is walked when the folder opens."""
        rows = self._layers + self._audio
        if not rows or self._drag is not None:
            return
        is_open = {L.uid for L in rows if L.key in self._keys_open}
        todo = [L for L in rows if L.uid in self._walk_now]
        if self._tick % OPEN_WALK_EVERY == 0:
            todo += [L for L in rows if L.uid in is_open and L not in todo]
        self._walk_now = set()
        n = len(rows)
        for k in range(min(KEY_SCAN_PER_POLL, n)):
            L = rows[(self._scan_at + k) % n]
            # an open folder is walked on its own beat above, not by this round as well
            if L.uid not in is_open and L not in todo:
                todo.append(L)
        self._scan_at = (self._scan_at + KEY_SCAN_PER_POLL) % max(1, n)
        for L in todo:
            if L.uid in is_open:
                self._walk_soft(L)
            else:
                L.keyed = bool(self._guard("keyframes", self._any_keys, L))

    def _walk_soft(self, L):
        """_walk_layer for the polls and the rows: a layer whose parameters cannot be walked
        keeps what it had, and each kind of failure is logged once (it would come again every
        few polls)."""
        try:
            self._walk_layer(L)
        except Exception as e:
            _log_once("parameters of a layer not read", "walk %s: %s" % (type(e).__name__, e))

    def _key_times(self, L, p):
        """The composition times of a Param's keyframes (all dimensions together), for the
        diamonds of its row."""
        times = set()
        try:
            dims = int(getattr(p, "numDimensions", 1) or 1)
        except Exception:
            dims = 1
        for d in range(max(1, dims)):
            try:
                for k in p.getCurve(d).getKeyFrames():
                    times.add(round(L.a + L.scale * float(k.time), 6))
            except Exception:
                break
        return sorted(times)

    # ------------------------------------------------------------------ rows

    def _icon(self, layer):
        """The icon of a layer's source (its generator, footage or composition), or '' for a
        layer without one."""
        try:
            src = layer.param("source")
            gen = src.getGeneratorEffect(0) if src is not None else None
            if gen is not None and gen.getDisplayName():
                return ap_backend.source_icon(gen)
        except Exception:
            pass
        return ""

    def _source_comp(self, layer):
        """Unique name of the composition a layer shows, or ''."""
        try:
            src = layer.param("source")
            gen = src.getGeneratorEffect(0) if src is not None else None
            if isinstance(gen, Autograph.Composition):
                return gen.getUniqueName()
        except Exception:
            pass
        return ""

    def _below(self, x, anc):
        """True when layer x is anc itself or hangs somewhere below it in the tree."""
        while x is not None:
            if x is anc:
                return True
            x = x.parent
        return False

    def _blend_entries(self, p):
        """[{id, label, sep}] of the blend mode menu (the same for every layer, read once)."""
        if self._blend_menu:
            return self._blend_menu
        out = []

        def collect(menu, depth):
            """Flatten the blend mode dropdown, sub-menus included, into entries with headings."""
            for entry in menu.getEntries():
                eid = entry.entryID
                label = getattr(entry, "label", None)
                if hasattr(entry, "getEntries"):
                    out.append({"id": "", "label": label or hints.humanize(eid), "sep": True})
                    if depth < 3:
                        collect(entry, depth + 1)
                    continue
                sep = _cls(entry) == "ChoiceParamSeparator" or (label is None and hints.looks_like_separator(eid))
                text = "Normal" if eid == "SourceOver" else (label or hints.humanize(eid[3:] if sep else eid))
                out.append({"id": "" if sep else eid, "label": text, "sep": bool(sep)})
        try:
            collect(p.getMenu(), 0)
        except Exception:
            log("outliner: blend modes failed: " + traceback.format_exc())
        # "Normal" (SourceOver) leads the list, as in the Timeline
        normal = [e for e in out if e["id"] == "SourceOver"] or [{"id": "SourceOver", "label": "Normal", "sep": False}]
        out = normal + [e for e in out if e["id"] != "SourceOver"]
        self._blend_menu = out
        return out

    def _blend_label(self, layer):
        """The name of a layer's blend mode as the list shows it ("Normal" for SourceOver)."""
        p = layer.param("blendMode")
        cur = _val(p)
        if p is None or cur is None:
            return ""
        if cur == "SourceOver":
            return "Normal"
        for e in self._blend_entries(p):
            if e["id"] == cur:
                return e["label"]
        return str(cur)

    def _layer_state(self, L):
        """What a layer's row shows right now: name, colour, number, switches, blend mode,
        opacity and its bar."""
        if L.audio:
            return self._audio_state(L)
        layer = L.layer
        color = self._color(layer)
        uname = L.key
        st = {"name": L.name, "color": color, "number": "%03d" % (len(self._layers) - L.index),
              "hasKids": bool(L.kids), "expanded": uname not in self._collapsed,
              "selected": L.uid in self._sel, "primary": bool(self._sel) and self._sel[-1] == L.uid,
              "keyed": L.keyed, "keysOpen": uname in self._keys_open, "segs": L.segs,
              "icon": self._icon(layer), "hasSource": layer.param("source") is not None,
              "compId": self._source_comp(layer),
              "blend": self._blend_label(layer),
              # parented to another layer than the one it hangs below (Reset / New Parent)
              "differs": L.differs, "follows": L.real.name if L.real is not None else "",
              "unlinked": L.unlinked,
              "isAdjustment": bool(_val(layer.param("isAdjustmentLayer"), False))}
        op = layer.param("opacity")
        st["opacity"] = float(self._value_now(op, 1.0)) if op is not None else -1.0
        for flag, pname in FLAGS.items():
            p = layer.param(pname)
            st[flag] = bool(_val(p, False)) if p is not None else None
        g = _guide_param(layer)
        st["guide"] = bool(_val(g, False)) if g is not None else False
        return st

    @staticmethod
    def _color(layer):
        """A layer's (or audio track's) colour as "#rrggbb"."""
        try:
            c = layer.param("uiColor").getValues(INV)
            return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(float(x) * 255)))) for x in c[:3])
        except Exception:
            return "#808080"

    def _audio_state(self, L):
        """What an audio track's row shows right now. The keys are those of a layer's row
        (_layer_state), so that the same row draws both; what a track does not have is None or
        empty there. "visible" is its on / off switch, "volume" its gain in dB and "volumeShare"
        how far that fills the volume box."""
        layer = L.layer
        item = ol_audio.source_item(layer)
        db = float(self._value_now(layer.param(ol_audio.VOLUME), 0.0, L) or 0.0)
        # the waveform, once ol_wave has read the file (WAV only): "wave" changes when there
        # is one to ask for (the waveform slot), "a" and "scale" place it in the bar
        wave = self._guard("waveform", ol_wave.peaks, item.getFilePath()) if item is not None else None
        return {"name": L.name, "color": self._color(layer), "number": "%03d" % (len(self._audio) - L.index),
                "wave": "%d:%d" % (L.uid, len(wave["peaks"])) if wave else "", "a": L.a, "scale": L.scale,
                "hasKids": bool(L.kids), "expanded": L.key not in self._collapsed,
                "selected": L.uid in self._sel, "primary": bool(self._sel) and self._sel[-1] == L.uid,
                "keyed": L.keyed, "keysOpen": L.key in self._keys_open, "segs": L.segs,
                "icon": (ol_audio.ICON_FILM if self._guard("item", item.hasVideo) else ol_audio.ICON_SOUND) if item is not None else "",
                "hasSource": True, "sourceName": item.getDisplayName() if item is not None else "",
                "compId": "", "blend": "", "differs": False, "follows": "", "unlinked": False, "isAdjustment": False,
                "opacity": -1.0, "volume": db, "volumeShare": ol_audio.volume01(db),
                "visible": bool(_val(L.p("visible"), True)), "solo": bool(_val(L.p("solo"), False)),
                "locked": None, "threeD": None, "guide": False}

    def _value_now(self, p, default=None, L=None):
        """A Param's first value as it is at the current time. A keyframed Param has to be
        asked at a time (in its own time, which a layer's offset shifts); asked for its
        constant it answers with a value that is not the one on screen."""
        try:
            if p.hasKeyFrames() and (self._tl is not None or (L is not None and L.audio)):
                return p.getValues(self._ptime(p, L))[0]
        except Exception:
            pass
        return _val(p, default)

    def _visible_layers(self):
        """The layers to show, in order: without the children of folded layers, and with a
        filter on, only the matches and the layers they hang below."""
        return self._visible(self._layers)

    def _visible_audio(self):
        """The same for the audio tracks (none while the audio part is folded away)."""
        return self._visible(self._audio) if self._mix is not None and self._audio_open else []

    def _visible(self, layers):
        text = self._filter.strip().lower()
        out = []
        hidden_below = None
        for L in layers:
            if hidden_below is not None:
                if L.depth > hidden_below:
                    continue
                hidden_below = None
            if text or self._key_only:
                # a filter flattens nothing: a match keeps its ancestors visible
                def matches(x):
                    ok = (not text or text in x.name.lower()) and (not self._key_only or x.keyed)
                    return ok or any(matches(k) for k in x.kids)
                if not matches(L):
                    continue
            out.append(L)
            if L.key in self._collapsed and L.kids:
                hidden_below = L.depth
        return out

    def _open(self, L, node):
        """Whether a group of the parameter tree is unfolded: as the user left it (kept per
        composition: layer unique names repeat from one to the next), else unfolded when
        keyframed values are below it."""
        return self._pfold.get((self._comp_id, L.key, node.path), node.keyed_below)

    def _param_rows(self, L):
        """The parameter rows of an open folder: (kind, node, id) for every node whose groups
        above it are unfolded. In the keyframes-only view: one "key" row per keyframed value."""
        if self._key_only:
            return [("key", (label, p, path), self._pid(L.uid, path)) for label, p, path in L.keyed_params[:MAX_KEY_ROWS]]
        out = []
        hide_below = None
        for node in L.pnodes:
            if hide_below is not None:
                if node.depth > hide_below:
                    continue
                hide_below = None
            out.append(("pgroup" if node.kind in ("group", "effect") else "param", node, self._pid(L.uid, node.path)))
            if node.kids and not self._open(L, node):
                hide_below = node.depth
        return out

    def _all_rows(self):
        """Every row: the layers' (with their folders), then the audio tracks'. An index into
        this list tells QML a row of either pane (Outliner.qml rowIntoView)."""
        return self._rows.rows + self._arows.rows

    def _flat_rows(self, layers):
        """(what the rows of these layers are, what makes them different ones): one per layer,
        followed, when its folder is open, by its parameter tree (or, in the keyframes-only
        view, one row per keyframed value). The state (values, keyframes) is not in the
        signature."""
        flat = []
        for L in layers:
            # tree lines: for each ancestor level, whether a line continues below this row
            lines, p = [], L
            while p.parent is not None:
                lines.append(not p.last)
                p = p.parent
            flat.append(("layer", L, None, L.uid * ROW_ID_STRIDE, tuple(reversed(lines))))
            if L.key in self._keys_open:
                for kind, extra, rid in self._param_rows(L):
                    flat.append((kind, L, extra, rid, ()))
        sig = []
        for kind, L, extra, rid, lines in flat:
            if kind in PARAM_KINDS:
                sig.append((kind, rid, L.depth, L.last, lines, extra.label, extra.kind, extra.depth, extra.kids,
                            bool(extra.kids and self._open(L, extra)), _cls(extra.obj)))
            else:
                sig.append((kind, rid, L.depth, L.last, lines, extra[0] if extra else ""))
        return flat, tuple(sig)

    def _make_rows(self, flat):
        rows = []
        for kind, L, extra, rid, lines in flat:
            static = {"id": rid, "kind": kind, "uid": L.uid, "depth": L.depth, "last": L.last, "lines": list(lines),
                      "label": extra[0] if kind == "key" else "", "audio": L.audio}
            if kind in PARAM_KINDS:
                static.update(self._guard("parameter row", self._param_static, L, extra) or {"label": extra.label})
            row = Row(rid, kind, L.depth, None, str(rid), static)
            row.params = self._row_params(L, kind, extra)
            row.state = self._row_state(row)
            rows.append(row)
            if kind in PARAM_KINDS:
                self._prow[rid] = row
        return rows

    def _refresh_rows(self):
        """Build the rows of the two panes: the layers (self._rows) and, below them in a pane of
        their own, the tracks of the audio mix (self._arows). A model is reset only when its
        rows themselves changed (both at once, since the parameter rows of both are kept in one
        place); otherwise each row just gets its new state."""
        flat, sig = self._flat_rows(self._visible_layers())
        aflat, asig = self._flat_rows(self._visible_audio())
        if sig != self._row_sig or asig != self._arow_sig:
            self._row_sig, self._arow_sig = sig, asig
            self._prow = {}
            self._choice_cache = {}
            rows, arows = self._make_rows(flat), self._make_rows(aflat)
            if self._pcur is not None and self._pcur not in self._prow:
                self._pcur = None
            # A reset makes every row's items anew: a number field or a bar that was being
            # dragged is gone and will not report its release, so its undo step is closed here.
            if self._edit_macro:
                self.endEdit()
            self._drop_drag()
            self._rows.reset(rows)
            self._arows.reset(arows)
            self.changed.emit()
            self._update_key_box()
            return
        for model, what in ((self._rows, flat), (self._arows, aflat)):
            for i, row in enumerate(model.rows):
                kind, L, extra, _rid, _lines = what[i]
                row.params = self._row_params(L, kind, extra)
                state = self._row_state(row)
                if state != row.state:
                    row.state = state
                    model.touch(i, RowModel.StateRole)
        self._update_key_box()

    def _update_key_box(self):
        """The box around the selected keyframes (as the Timeline draws one): from the earliest
        to the latest selected keyframe in time, over the rows they are on (the layers' pane
        only: keyframes selected on audio tracks move without a box). Shown when they are
        on two or more different times. Its rows are given as counts of the tall (layer, key)
        and low (parameter) rows above its top and its bottom, since only QML knows the
        heights in pixels."""
        box = {"on": False}
        if self._key_sel and not self._curve_mode:
            times = {}
            for i, r in enumerate(self._rows.rows):
                if r.kind not in LANE_KINDS:
                    continue
                got = [t for t in (r.state or {}).get("sel") or []]
                if got:
                    times[i] = got
            allt = [t for ts in times.values() for t in ts]
            if allt and max(allt) - min(allt) > 1e-6:
                first, last = min(times), max(times)
                tall = lambda rows: sum(1 for r in rows if r.kind not in PARAM_KINDS)      # noqa: E731
                low = lambda rows: sum(1 for r in rows if r.kind in PARAM_KINDS)          # noqa: E731
                above, upto = self._rows.rows[:first], self._rows.rows[:last + 1]
                box = {"on": True, "t0": min(allt), "t1": max(allt), "count": len(allt),
                       "tall0": tall(above), "low0": low(above), "tall1": tall(upto), "low1": low(upto)}
        if box != self._key_box:
            self._key_box = box
            self.keyBoxChanged.emit()

    @staticmethod
    def _row_params(L, kind, extra):
        """A row's [layer, Param] (the Effect of a generator / modifier row; None for a layer row)."""
        if kind == "key":
            return [L, extra[1]]
        if kind in PARAM_KINDS:
            return [L, extra.obj]
        return [L, None]

    def _param_static(self, L, node):
        """What a parameter row shows that does not change while it exists: its name, place in
        the tree, fold, icon, and for a value the editor it gets (with the Attributes panel's
        units: ap_hints.numeric_hint)."""
        p = node.obj
        st = {"label": node.label, "pdepth": node.depth, "pkind": node.kind, "hasKids": node.kids,
              "open": bool(node.kids and self._open(L, node)), "icon": "", "editor": "", "nd": 1, "canKey": False,
              "lane": node.lane, "path": node.path}
        if node.kind == "effect":
            st["icon"] = ap_backend.source_icon(p) if node.path.endswith("/@gen") else ap_backend._eff_icon("mod", p)
            return st
        if node.kind != "value":
            return st
        cls = _cls(p)
        name = p.getUniqueName()
        nd = int(p.numDimensions or 1)
        st["nd"] = nd
        st["canKey"] = True
        if cls in ap_backend.NUMERIC_CLASSES:
            st["editor"] = "num"
            st.update(hints.numeric_hint(name, node.pcls, nd))
            labels = None
            if nd > 1:
                try:
                    got = [str(x).strip() for x in p.getDimensionLabels()]     # Autograph 2027.1
                    labels = [g[:1].upper() for g in got] if len(got) == nd and all(got) else None
                except Exception:
                    labels = None
            st["dimLabels"] = labels or hints.dim_labels(name, node.label, nd, node.pcls)
            st["isColor"] = hints.is_color(name, node.label, nd)
        elif cls == "BoolParamBase":
            st["editor"] = "bool"
        elif cls == "ChoiceParam":
            st["editor"] = "choice"
        elif cls == "StringParamBase" and name not in hints.CODE_PARAMS and "\n" not in str(_val(p, "")):
            st["editor"] = "string"
        else:
            st["editor"] = "text"           # code, a file: shown, edited in the Inspector / Attributes
        if name == "enable3D":
            st["editor"] = "text"           # a 2D / 3D switch goes through ap_parent (the Settings switch)
        return st

    def _row_state(self, row):
        """The state of a row: a layer's; for a key row or a value row the times of its
        keyframes and which are selected; a value row also its value now."""
        L, p = row.params
        if row.kind == "layer":
            return self._guard("layer state", self._layer_state, L) or {}
        if row.kind == "pgroup":
            return {"selected": L.uid in self._sel, "cursor": row.id == self._pcur}
        if row.kind == "param" and not ap_backend._alive(p):
            self._walk_now.add(L.uid)       # removed meanwhile: walk the layer again
            return {"times": [], "sel": [], "selected": L.uid in self._sel, "cursor": False}
        times = []
        if row.kind == "key" or row.static.get("lane"):
            times = self._guard("key times", self._key_times, L, p) or []
        state = {"times": times, "selected": L.uid in self._sel, "picked": row.id in self._curve_pick,
                 "sel": [t for t in times if (row.id, round(t, 5)) in self._key_sel]}
        if row.kind == "param":
            state["cursor"] = row.id == self._pcur
            if row.static.get("pkind") == "value":
                try:
                    state.update(self._value_state(row, p))
                except Exception:
                    # read on every poll for every row shown: one line per class is enough
                    _log_once("value of a %s not read" % _cls(p), "value " + _cls(p))
            else:
                state["text"] = "…"
        return state

    def _ptime(self, p, L=None):
        """The current time in a Param's own time (a layer's offset and speed shift it). For a
        Param of an audio track (L) the Outliner works it out: the Timeline does not know them."""
        try:
            if L is not None and L.audio:
                return (self._time - L.a) / (L.scale or 1.0)
            if self._tl is not None:
                return self._tl.mapTimelineToParamTime(p, self._time)
        except Exception:
            log("outliner: time of a value not mapped:\n" + traceback.format_exc())
        return self._time

    def _value_state(self, row, p):
        """A value row's value now, as the Attributes panel reads it (ap_backend._value_state):
        vals (after generators and modifiers) and stored (what an edit changes), the keyframe
        state (0 none, 1 animated, 2 a key now), the generator's name, and for a dropdown or a
        text the text it shows."""
        editor = row.static.get("editor")
        t = self._ptime(p, row.params[0])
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
        gen = ""
        try:
            g = p.getGeneratorEffect(0)
            gen = g.getDisplayName() if g is not None else ""
            if g is not None and not gen:
                gen = "Link"
        except Exception:
            gen = ""
        state = {"key": 2 if (keys and onkey == keys) else (1 if keys else 0), "gen": gen}
        if editor == "num":
            vals = [float(v) for v in vals]
            stored = [float(v) for v in stored]
            if nd > 1 and p.getDimensionMode() == ap_backend.DM.Single:
                stored = [stored[0]] * nd       # one value drives every dimension
            state["driven"] = any(abs(a - b) > 1e-9 for a, b in zip(vals, stored))
            state["vals"], state["stored"] = vals, stored
        elif editor == "bool":
            state["vals"], state["stored"] = [bool(vals[0])], [bool(stored[0])]
            state["driven"] = state["vals"] != state["stored"]
        elif editor == "choice":
            cur = str(vals[0]) if vals else ""
            state["text"] = next((e["label"] for e in self._choices(row.id, p) if e["id"] == cur), hints.humanize(cur))
            state["stored"] = [cur]
        else:
            text = str(vals[0]) if vals else ""
            state["text"] = (text.split("\n", 1)[0] + (" …" if "\n" in text else ""))[:120] or ("…" if editor == "text" else "")
            state["stored"] = [text if editor == "string" else ""]
        return state

    def _choices(self, rid, p):
        """The entries of a dropdown value, [{id, label, icon, sep, sub}] (MenuPopup's form), read
        once per row."""
        got = self._choice_cache.get(rid)
        if got is not None:
            return got
        out = []

        def collect(menu, depth):
            """Flatten a dropdown's menu; a sub-menu becomes a heading with its entries."""
            for entry in menu.getEntries():
                eid = entry.entryID
                label = getattr(entry, "label", None)
                if hasattr(entry, "getEntries"):
                    out.append({"id": "", "label": label or hints.humanize(eid), "icon": "", "sep": True, "sub": []})
                    if depth < 3:
                        collect(entry, depth + 1)
                    continue
                sep = _cls(entry) == "ChoiceParamSeparator" or (label is None and hints.looks_like_separator(eid))
                out.append({"id": "" if sep else eid, "label": label or hints.humanize(eid[3:] if sep else eid),
                            "icon": "", "sep": bool(sep), "sub": []})
        try:
            menu = p.getMenu()      # held while its entries are read: a menu whose wrapper is gone crashes Autograph
            collect(menu, 0)
        except Exception:
            log("outliner: entries of a dropdown not read:\n" + traceback.format_exc())
        self._choice_cache[rid] = out
        return out

    # ------------------------------------------------------------------ slots: composition, time, view

    @Slot(str)
    def setComposition(self, comp_id):
        """The composition dropdown. Applied on the next turn of the event loop, not inside
        the popup's click (switching the linked viewer from inside the click crashed Autograph)."""
        if comp_id in self._comp_objs:
            self._pending_comp = comp_id
            QTimer.singleShot(0, self._apply_composition)

    def _apply_composition(self):
        """Show the composition that setComposition asked for (and, when linked, tell the viewer
        a few ticks later)."""
        cid, self._pending_comp = self._pending_comp, None
        comp = self._comp_objs.get(cid) if cid else None
        if comp is None or self._project is None:
            return
        self._use_composition(comp)         # also switches the Timeline
        if self._viewer() is not None:
            self._viewer_want = (comp, self._tick + VIEWER_WAIT_TICKS)
        self._poll()

    @Slot(int)
    def openLayer(self, uid):
        """Double click on a layer that shows a composition: go into that composition. A layer
        that shows a node graph opens it in the Node Graph panel instead (a graph's composition
        holds its nodes as hidden layers, which is nothing to work on here)."""
        L = self._by_uid.get(uid)
        if L is not None and L.audio:
            return
        try:
            ng = ap_backend.node_graph()
            graph = ng.graph_of(L.layer) if ng is not None and L is not None else ""
            if graph and ng.open_graph(graph):
                return
        except Exception:
            # the Node Graph failed: go into the composition, as without it
            log("outliner: opening a node graph failed:\n" + traceback.format_exc())
        cid = self._source_comp(L.layer) if L is not None else ""
        if not cid or cid not in self._comp_objs or cid == self._comp_id:
            return
        if self._comp_id:
            self._history.append(self._comp_id)
            del self._history[:-HISTORY_MAX]
        self._pending_comp = cid
        self._apply_composition()
        self.changed.emit()

    @Slot()
    def goBack(self):
        """The back button: the composition the last double click came from."""
        while self._history:
            cid = self._history.pop()
            if cid in self._comp_objs and cid != self._comp_id:
                self._pending_comp = cid
                self._apply_composition()
                break
        self.changed.emit()

    @Slot()
    def externalDropBegin(self):
        """Something from the Project panel is about to be dropped (the Timeline makes the
        layer): remember which layers exist."""
        self._ext_drop = ({L.layer.getUniqueName() for L in self._layers}, -1, "", self._tick + EXT_DROP_TICKS)

    @Slot(int, str)
    def externalDropEnd(self, target_uid, where):
        """The drop was handed to the Timeline: the new layers go where the line was."""
        if self._ext_drop is not None:
            self._ext_drop = (self._ext_drop[0], int(target_uid), where, self._tick + EXT_DROP_TICKS)
            self._poll()

    def _place_external_drop(self):
        """After a drop from the Project panel, which the Timeline's own code turned into a new
        layer: once that layer exists, select it and move it to where the drop was made
        (before / after a row, or "end": below the last row, which is the bottom of the stack)."""
        if self._ext_drop is None:
            return
        before, target, where, until = self._ext_drop
        if self._tick > until:
            self._ext_drop = None
            return
        new = [L for L in self._layers if L.layer.getUniqueName() not in before]
        if not new or not where:
            return
        self._ext_drop = None
        self._sel = [L.uid for L in new]
        self._push_selection()
        if where == "end" or (where in ("before", "after") and target in self._by_uid):
            self.dropLayer(new[0].uid, target, where)
        self.changed.emit()

    @Slot(str)
    def setLink(self, viewer_name):
        """Follow a viewer: the Outliner then shows the composition that viewer shows (""
        follows none)."""
        self._link = viewer_name or ""
        self.changed.emit()
        self._poll()

    @Slot(float)
    def setTime(self, seconds):
        """Set the current time (snapped to a frame) through the Timeline."""
        tl = self._tl
        if tl is None:
            return
        t = self._frame(float(seconds))
        self._guard("setTime", setattr, tl, "currentTime", tl.secondsToTimecode(t))
        self._refresh_time()

    @Slot(float, float)
    def setView(self, start, end):
        """The range of time the bars show (the zoom bar and the ruler set it)."""
        span = max(0.05, float(end) - float(start))
        if abs(start - self._view[0]) > 1e-9 or abs(span - (self._view[1] - self._view[0])) > 1e-9:
            self._view = [float(start), float(start) + span]
            self.viewChanged.emit()

    @Slot()
    def fitView(self):
        """Show the whole composition, with a little room at both ends."""
        d = max(0.1, self._duration)
        self._view = [self._start - d * 0.02, self._start + d * 1.12]
        self.viewChanged.emit()

    @Slot(str)
    def setFilter(self, text):
        """The name filter at the bottom of the panel."""
        if text != self._filter:
            self._filter = text
            self.changed.emit()
            self._poll()

    @Slot(bool)
    def setKeyOnly(self, on):
        """The keyframes-only filter: show only layers that have keyframes, and in an open
        folder only the keyframed values, one flat row each ("Blend Mode > Opacity"), instead of
        the whole parameter tree."""
        if bool(on) != self._key_only:
            self._key_only = bool(on)
            self.changed.emit()
            self._poll()

    # ------------------------------------------------------------------ slots: selection and tree

    @Slot(int, bool, bool)
    def select(self, uid, ctrl, shift):
        """A click on a layer: alone, with Ctrl (toggle) or with Shift (the range from the last
        clicked layer)."""
        if uid not in self._by_uid:
            return
        order = [L.uid for L in self._visible_layers() + self._visible_audio()]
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
        self._key_sel = set()
        self._pcur = None
        self._push_selection()
        self.changed.emit()
        self._refresh_rows()

    @Slot()
    def clearSelection(self):
        """Deselect every layer and keyframe."""
        self._sel = []
        self._key_sel = set()
        self._pcur = None
        self._push_selection()
        self.changed.emit()
        self._refresh_rows()

    @Slot(bool)
    def marqueeBegin(self, additive):
        """A rectangle selection starts; with Ctrl it adds to what is selected now."""
        self._marquee_base = (list(self._sel), set(self._key_sel)) if additive else ([], set())

    @Slot("QVariantList", str)
    def marqueeSelect(self, uids, keys_json):
        """What the rectangle covers now: layer rows (uids) and keyframes ([[row id, [times]]]).
        Keyframes win: a rectangle that covers some selects those and leaves the layers."""
        base_layers, base_keys = self._marquee_base if self._marquee_base is not None else ([], set())
        try:
            keys = json.loads(keys_json) if keys_json else []
        except ValueError:
            keys = []
        caught = {(int(rid), round(float(t), 5)) for rid, times in keys for t in times}
        if caught:
            new_keys = set(base_keys) | caught
            new_sel = list(base_layers)
        else:
            new_keys = set(base_keys)
            new_sel = list(base_layers) + [int(u) for u in uids if int(u) in self._by_uid and int(u) not in base_layers]
        if new_keys == self._key_sel and new_sel == self._sel:
            return
        layers_changed = new_sel != self._sel
        self._sel, self._key_sel = new_sel, new_keys
        if layers_changed:
            self._push_selection()
            self.changed.emit()
        self._refresh_rows()

    @Slot()
    def marqueeEnd(self):
        """The selection rectangle was let go."""
        self._marquee_base = None

    @Slot(int, float, bool)
    def selectKey(self, rid, t, additive):
        """A click on a keyframe: select it alone, or with Ctrl toggle it."""
        key = (int(rid), round(float(t), 5))
        if additive:
            self._key_sel.symmetric_difference_update({key})
        elif key not in self._key_sel:
            self._key_sel = {key}
        self._refresh_rows()

    @Slot()
    def selectAll(self):
        """Select every visible layer; every audio track instead when one was selected last."""
        last = self._by_uid.get(self._sel[-1]) if self._sel else None
        self._sel = [L.uid for L in (self._visible_audio() if last is not None and last.audio else self._visible_layers())]
        self._key_sel = set()
        self._push_selection()
        self.changed.emit()
        self._refresh_rows()

    @Slot(int)
    def toggleExpanded(self, uid):
        """Fold or unfold a layer's children."""
        L = self._by_uid.get(uid)
        if L is not None:
            self._collapsed.symmetric_difference_update({L.key})
            self._refresh_rows()

    @Slot(result=bool)
    def hasSelection(self):
        """True when a layer is selected (the list asks before it takes the left and right arrow
        keys)."""
        return bool(self._sel)

    @Slot(str, bool, result=int)
    def keyNav(self, key, shift):
        """Arrow keys, as in the Sources panel. "up" / "down" select the layer above / below
        the last selected one (Shift extends the selection). "right" opens the selected layers:
        their children, or the key rows of a layer that has none; when they are open it goes to
        the first child. "left" closes them; when there is nothing to close it goes to the
        parent. A layer without children: "right" opens its folder, and once it is open goes
        into its parameter tree (_param_nav takes over there). Returns the row to bring into
        view, or -1."""
        if self._pcur is not None:
            got = self._param_nav(key)
            if got is not None:
                return got
        vis = self._visible_layers() + self._visible_audio()
        order = [L.uid for L in vis]
        if not order:
            return -1
        cur = self._sel[-1] if self._sel and self._sel[-1] in order else None

        def row_of(uid):
            for i, row in enumerate(self._all_rows()):
                if row.kind == "layer" and row.static.get("uid") == uid:
                    return i
            return -1
        if key in ("up", "down"):
            if cur is None:
                i = 0 if key == "down" else len(order) - 1
            else:
                i = max(0, min(len(order) - 1, order.index(cur) + (1 if key == "down" else -1)))
            self.select(order[i], False, bool(shift) and cur is not None)
            return row_of(order[i])
        if cur is None or key not in ("left", "right"):
            return -1
        chosen = [self._by_uid[u] for u in self._sel if u in order]
        name = lambda L: L.key
        me = self._by_uid[cur]
        if key == "right":
            closed = [L for L in chosen if L.kids and name(L) in self._collapsed]
            # in the parameter tree every layer has something to open
            keys = [L for L in chosen if not L.kids and (L.keyed or not self._key_only) and name(L) not in self._keys_open]
            if closed:
                self._collapsed.difference_update(name(L) for L in closed)
                self._refresh_rows()
            elif keys:
                for L in keys:
                    self.toggleKeys(L.uid)
            elif me.kids:
                i = order.index(cur) + 1
                if i < len(order) and vis[i].parent is me:
                    self.select(order[i], False, False)
            elif not self._key_only and name(me) in self._keys_open:
                first = next((r for r in self._all_rows() if r.kind in PARAM_KINDS and r.static.get("uid") == me.uid), None)
                if first is not None:
                    self._set_cursor(first.id)
                    return self._all_rows().index(first)
        else:
            opened = [L for L in chosen if L.kids and name(L) not in self._collapsed]
            keys = [L for L in chosen if not L.kids and name(L) in self._keys_open]
            if opened:
                self._collapsed.update(name(L) for L in opened)
                self._refresh_rows()
            elif keys:
                for L in keys:
                    self.toggleKeys(L.uid)
            elif me.parent is not None and me.parent.uid in order:
                self.select(me.parent.uid, False, False)
        return row_of(self._sel[-1] if self._sel else cur)

    @Slot(int)
    def toggleKeys(self, uid):
        """The key folder: open or close a layer's parameter tree (in the keyframes-only view,
        its keyframed values)."""
        L = self._by_uid.get(uid)
        if L is None:
            return
        name = L.key
        self._keys_open.symmetric_difference_update({name})
        if name in self._keys_open:
            self._guard("parameters", self._walk_layer, L)
        self._refresh_rows()

    # ------------------------------------------------------------------ slots: the parameter tree

    def _layer_row_index(self, uid):
        return next((i for i, r in enumerate(self._all_rows()) if r.kind == "layer" and r.static.get("uid") == uid), -1)

    def _set_cursor(self, rid):
        """Put the arrow keys' mark on a parameter row (None: back on the layers)."""
        self._pcur = rid
        self._refresh_rows()

    def _param_nav(self, key):
        """The arrow keys while the mark is on a parameter row: up / down to the row above /
        below within the same layer (up from the first row: back to the layer), right unfolds
        a group and then goes to its first row, left folds it and then goes to the group above
        (from the top level: back to the layer). Returns the row to bring into view, or None
        when the mark is gone."""
        rows = self._all_rows()
        i = next((k for k, r in enumerate(rows) if r.id == self._pcur), -1)
        if i < 0:
            self._pcur = None
            return None
        row = rows[i]
        uid = row.static.get("uid")
        mine = lambda r: r.kind in PARAM_KINDS and r.static.get("uid") == uid      # noqa: E731

        def index_of(rid):
            return next((k for k, r in enumerate(self._all_rows()) if r.id == rid), -1)

        def to_layer():
            self._set_cursor(None)
            return self._layer_row_index(uid)
        if key == "up":
            if i > 0 and mine(rows[i - 1]):
                self._set_cursor(rows[i - 1].id)
                return i - 1
            return to_layer()
        if key == "down":
            if i + 1 < len(rows) and mine(rows[i + 1]):
                self._set_cursor(rows[i + 1].id)
                return i + 1
            return i
        kids, is_open = row.static.get("hasKids"), row.static.get("open")
        if key == "right":
            if kids and not is_open:
                self.toggleParam(row.id)
                return index_of(row.id)
            if kids and i + 1 < len(rows) and mine(rows[i + 1]):
                self._set_cursor(rows[i + 1].id)
                return i + 1
            return i
        if key == "left":
            if kids and is_open:
                self.toggleParam(row.id)
                return index_of(row.id)
            pd = row.static.get("pdepth", 0)
            for k in range(i - 1, -1, -1):
                if not mine(rows[k]):
                    break
                if rows[k].static.get("pdepth", 0) < pd:
                    self._set_cursor(rows[k].id)
                    return k
            return to_layer()
        return i

    @Slot(int)
    def toggleParam(self, rid):
        """Fold or unfold a group of the parameter tree (kept for the session)."""
        row = self._prow.get(rid)
        if row is None or not row.static.get("hasKids"):
            return
        L = row.params[0]
        self._pfold[(self._comp_id, L.key, row.static.get("path", ""))] = not row.static.get("open")
        self._refresh_rows()

    @Slot(int)
    def selectParam(self, rid):
        """A click on a parameter's name: its layer is selected and the arrow keys go on from
        that row."""
        row = self._prow.get(rid)
        if row is None:
            return
        uid = row.static.get("uid")
        if uid not in self._sel:
            self.select(uid, False, False)
        self._set_cursor(rid)

    def _param_target(self, rid, what):
        """(row, layer, Param) of a value row that may be changed; None (with a message for a
        locked layer) otherwise."""
        row = self._prow.get(int(rid))
        if row is None or row.kind != "param" or row.static.get("pkind") != "value":
            return None
        L, p = row.params
        if not ap_backend._alive(p) or not self._unlocked([L], what):
            return None
        return row, L, p

    @Slot(int, int, "QVariant")
    def setValue(self, rid, dim, value):
        """An edit in a value row (number field, checkbox, dropdown, text): written as the
        Attributes panel and the Inspector write it (ap_backend._write): on a dimension with
        keyframes as a key at the current time, else as the constant. One undo step."""
        got = self._param_target(rid, "changed")
        if got is None:
            return
        row, L, p = got
        editor = row.static.get("editor")
        if editor not in EDITABLE:
            return
        try:
            v = float(value) if editor == "num" else (bool(value) if editor == "bool" else str(value))
        except (TypeError, ValueError):
            return
        name = p.getUniqueName()

        def run():
            d = int(dim)
            if p.numDimensions > 1 and p.getDimensionMode() == ap_backend.DM.Single:
                d = 0
            t = self._ptime(p, L) if p.hasKeyFrames(d) else INV
            p.setValue(v, t, d, True)
            if v is True and name == "isAdjustmentLayer":
                ap_backend.refresh_stack(self._comp)    # with the flag alone the composition renders black
        def guarded():
            try:
                run()
            except Exception as e:
                log("outliner: setValue %s failed:\n%s" % (row.static.get("label"), traceback.format_exc()))
                self.message.emit("%s: %s" % (row.static.get("label"), e))
        if self._edit_macro:
            guarded()
        else:
            self._macro("Edit %s" % row.static.get("label", "value"), guarded)
        self._walk_now.add(L.uid)       # a value may decide what is below it
        self._refresh_rows()

    @Slot(int)
    def beginEdit(self, rid):
        """A drag on a number field starts: what it writes until endEdit is one undo step."""
        if self._edit_macro or self._project is None:
            return
        row = self._prow.get(int(rid))
        try:
            self._project.beginUndoMacro("Edit %s" % (row.static.get("label", "value") if row else "value"))
            self._edit_macro = True
        except Exception:
            log("outliner: could not open an undo step:\n" + traceback.format_exc())

    @Slot()
    def endEdit(self):
        """The drag on a number field is over: close its undo step."""
        if self._edit_macro:
            self._edit_macro = False
            if self._project is not None:
                self._guard("end edit", self._project.endUndoMacro)

    @Slot(int, result="QVariantList")
    def paramChoices(self, rid):
        """The entries of a dropdown value, for the list a click on it opens."""
        row = self._prow.get(int(rid))
        if row is None or row.static.get("editor") != "choice" or not ap_backend._alive(row.params[1]):
            return []
        return self._choices(row.id, row.params[1])

    @Slot(int)
    def toggleParamKey(self, rid):
        """The keyframe button of a value row: add a keyframe at the current time in every
        dimension, or remove the one there (ap_backend._set_key). One undo step."""
        got = self._param_target(rid, "changed")
        if got is None:
            return
        row, L, p = got

        def run():
            t = self._ptime(p, L)
            dims = range(max(1, int(p.numDimensions or 1)))
            on_key = all(p.getCurve(d).hasKeyFrameAtTime(t) for d in dims)
            for d in dims:
                curve = p.getCurve(d)
                if on_key:
                    if curve.hasKeyFrameAtTime(t):
                        ap_backend._with_undo(curve.removeKeyFrame, t)
                elif not curve.hasKeyFrameAtTime(t):
                    p.setValue(curve.getValueAtTime(t), t, d, True)
        self._macro("Keyframe %s" % row.static.get("label", ""), run)
        self._walk_now.add(L.uid)
        self._refresh_rows()

    @Slot(int, int)
    def jumpParamKey(self, rid, direction):
        """Right / middle click on a value's keyframe button: go to its previous / next
        keyframe."""
        row = self._prow.get(int(rid))
        if row is None:
            return
        times = (row.state or {}).get("times") or []
        if direction < 0:
            t = max((x for x in times if x < self._time - 1e-6), default=None)
        else:
            t = min((x for x in times if x > self._time + 1e-6), default=None)
        if t is not None:
            self.setTime(t)
            self._refresh_rows()

    @Slot(int, result="QVariantMap")
    def paramTreeStats(self, uid):
        """How big a layer's parameter tree is and how long a walk takes (used by the tests)."""
        L = self._by_uid.get(uid)
        if L is None:
            return {}
        t0 = time.perf_counter()
        keyed = self._any_keys(L)
        quick = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        self._walk_layer(L)
        ms = (time.perf_counter() - t0) * 1000.0
        kinds = {}
        for n in L.pnodes:
            kinds[n.kind] = kinds.get(n.kind, 0) + 1
        return {"nodes": len(L.pnodes), "ms": round(ms, 2), "msAnyKeys": round(quick, 2), "anyKeys": bool(keyed),
                "keyed": len(L.keyed_params), "kinds": kinds}

    def _scope(self, uid):
        """The layer of a row, or every selected layer when that row is part of the selection."""
        L = self._by_uid.get(uid)
        if L is None:
            return []
        if uid in self._sel and len(self._sel) > 1:
            return [self._by_uid[u] for u in self._sel if u in self._by_uid]
        return [L]

    @Slot(int, str)
    def toggleFlag(self, uid, flag):
        """Switch one of a layer's toggles (visible, solo, locked, 2D / 3D). All selected layers
        take the new value when the layer is one of them."""
        L = self._by_uid.get(uid)
        if flag not in FLAGS or L is None or L.pname(flag) is None:
            return
        cur = _val(L.p(flag), False)
        if flag == "threeD":
            cur = ap_parent.wants_3d(self._comp, L.layer)      # a switch may still be waiting

        def run():
            for x in self._scope(uid):
                p = x.p(flag)       # None: this kind of row has no such switch
                if p is None:
                    continue
                if flag == "threeD":
                    # 2D / 3D with the parent links taken along (ap_parent)
                    ap_parent.switch_dimension(self._comp, x.layer, not bool(cur))
                else:
                    p.setValue(not bool(cur), INV, 0, True)
        self._macro("Outliner: " + flag, run)
        self._refresh_rows()

    @Slot(int, str, bool, bool, result=bool)
    def flagPaintBegin(self, uid, flag, ctrl, alt):
        """A switch (visible, solo, locked) is pressed. It is switched, on the whole selection
        when the layer is part of it, with Ctrl also on the children of those layers. Alt on
        the visible switch makes the layer a (visible) guide layer, or a normal visible one
        again; a plain press on a guide layer hides or shows it and it stays a guide, as in
        the Timeline. The switch and its new value are
        remembered for the rows the mouse is dragged over next (flagPaintRange). Everything
        until flagPaintEnd is one undo step."""
        self.flagPaintEnd()
        L = self._by_uid.get(uid)
        if L is None or flag not in ("visible", "solo", "locked") or L.pname(flag) is None:
            return False
        cur = bool(_val(L.p(flag), False))
        if flag == "visible":
            g = None if L.audio else _guide_param(L.layer)
            guide = bool(_val(g, False)) if g is not None else False
            if alt:
                if g is None:
                    return False                    # not a layer that can be a guide
                value = (True, not guide)
            else:
                # None: a plain press leaves "guide layer" alone on every layer it reaches (it
                # used to copy the pressed layer's guide state onto all of them)
                value = (not cur, None)
        else:
            value = not cur
        try:
            self._project.beginUndoMacro("Outliner: " + flag)
            self._paint_macro = True
        except Exception:
            self._paint_macro = False
        self._paint = (flag, value, bool(ctrl))
        for x in self._scope(uid):
            self._paint_apply(x)
        self._refresh_rows()
        return True

    def _paint_apply(self, L):
        """Give a layer (with Ctrl: and the layers below it in the tree) the value of the
        switch drag."""
        flag, value, deep = self._paint
        todo = [x for x in (self._audio if L.audio else self._layers) if self._below(x, L)] if deep else [L]
        for x in todo:
            try:
                p = x.p(flag)
                if p is None:
                    continue
                on = value[0] if flag == "visible" else value
                if bool(_val(p, False)) != on:
                    p.setValue(on, INV, 0, True)
                if flag == "visible" and value[1] is not None and not x.audio:      # an Alt press: guide on or off
                    g = _guide_param(x.layer)
                    if g is not None and bool(_val(g, False)) != value[1]:
                        g.setValue(value[1], INV, 0, True)
            except Exception:
                log("outliner: switch drag failed:\n%s" % traceback.format_exc())

    @Slot(int, int)
    def flagPaintRange(self, first, last):
        """The drag started on a switch passed the rows first..last of the list (by index, so
        rows that are scrolled out of sight count too): their layers take the same value."""
        self.flagPaintRangeIn(False, first, last)

    @Slot(bool, int, int)
    def flagPaintRangeIn(self, audio, first, last):
        """flagPaintRange for one of the two panes: the layers' rows, or (audio) the tracks'."""
        if self._paint is None:
            return
        rows = self._arows.rows if audio else self._rows.rows
        lo, hi = max(0, min(first, last)), min(len(rows) - 1, max(first, last))
        for i in range(lo, hi + 1):
            if rows[i].kind == "layer":
                L = self._by_uid.get(rows[i].static.get("uid"))
                if L is not None:
                    self._paint_apply(L)
        self._refresh_rows()

    @Slot()
    def flagPaintEnd(self):
        """The drag over the switches is over."""
        self._paint = None
        if self._paint_macro:
            self._paint_macro = False
            try:
                self._project.endUndoMacro()
            except Exception:
                pass

    @Slot(int, result="QVariantList")
    def blendModes(self, uid):
        """The blend modes of a layer for the list, "Normal" first."""
        L = self._by_uid.get(uid)
        p = L.layer.param("blendMode") if L is not None else None
        return list(self._blend_entries(p)) if p is not None else []

    @Slot(int, str)
    def setBlend(self, uid, mode):
        """Set the blend mode, on the whole selection when the layer is part of it."""
        def run():
            for x in self._scope(uid):
                p = x.layer.param("blendMode")
                if p is not None:
                    p.setValue(mode, INV, 0, True)
        self._macro("Outliner: blend mode", run)
        self._refresh_rows()

    @Slot(int, float)
    def setOpacity(self, uid, value):
        """Set the opacity (0 to 1), on the whole selection when the layer is part of it. One
        undo step."""
        value = max(0.0, min(1.0, float(value)))

        def run():
            """On a keyframed opacity the value goes into a keyframe at the current time, else
            into the constant."""
            for x in self._scope(uid):
                p = x.layer.param("opacity")
                if p is not None:
                    try:
                        keyed = p.hasKeyFrames()
                    except Exception:
                        keyed = False
                    t = self._tl.mapTimelineToParamTime(p, self._time) if (keyed and self._tl is not None) else INV
                    p.setValue(value, t, 0, True)
        self._macro("Outliner: opacity", run)
        self._refresh_rows()

    @Slot(int, float)
    def setVolume(self, uid, db):
        """Set an audio track's volume in dB, on every selected track when the track is part of
        the selection. One undo step; on a keyframed volume the value goes into a keyframe at
        the current time."""
        lo, hi = ol_audio.VOLUME_RANGE
        db = max(lo, min(hi, round(float(db), 1)))

        def run():
            for x in self._scope(uid):
                p = x.layer.param(ol_audio.VOLUME) if x.audio else None
                if p is not None:
                    try:
                        keyed = p.hasKeyFrames()
                    except Exception:
                        keyed = False
                    p.setValue(db, self._ptime(p, x) if keyed else INV, 0, True)
        self._macro("Outliner: volume", run)
        self._refresh_rows()

    @Slot(int, float)
    def setVolumeShare(self, uid, share):
        """The volume box was dragged: `share` is how far it is filled (0 to 1 over
        ol_audio.VOLUME_RANGE)."""
        self.setVolume(uid, ol_audio.db_of(share))

    @Slot(int, str)
    def rename(self, uid, name):
        """Rename a layer."""
        L = self._by_uid.get(uid)
        if L is not None and name.strip():
            self._guard("rename", L.layer.setDisplayName, name.strip())
            self._poll()

    # ------------------------------------------------------------------ slots: add, remove, order

    @Slot()
    def addLayer(self):
        """Add an empty 2D layer on top and select it."""
        comp = self._comp
        if comp is None:
            self.message.emit("There is no composition to add a layer to.")
            return
        before = {L.uid for L in self._layers}
        self._guard("addLayer", comp.addLayer, Autograph.Layer2D(), True)
        self._refresh_layers()
        new = [L.uid for L in self._layers if L.uid not in before]
        if new:
            self._sel = new
            self._push_selection()
        self._poll()

    @Slot()
    def removeSelected(self):
        """Remove the selected layers, except locked ones. One undo step."""
        comp = self._comp
        chosen = [self._by_uid[u] for u in self._sel if u in self._by_uid]
        layers = [L.layer for L in self._unlocked([L for L in chosen if not L.audio], "removed")]
        tracks = [L for L in chosen if L.audio] if self._mix is not None else []
        if (comp is None or not layers) and not tracks:
            return

        def run():
            for layer in layers:
                comp.removeLayer(layer, True)
            places = self._audio_places.get(self._mix_id) or {}
            for L in tracks:
                self._mix.removeLayer(L.layer, True)
                # what hung below it comes up to where it was
                name = L.key[len(AUDIO_KEY):]
                up = places.pop(name, None)
                for kid, parent in list(places.items()):
                    if parent == name:
                        if up:
                            places[kid] = up
                        else:
                            del places[kid]
        self._macro("Outliner: remove layers", run)
        self._sel = []
        self._poll()

    @Slot(int)
    def moveInRender(self, step):
        """The two arrows of the toolbar: selected layers one place up (+1) or down (-1) in
        the render order. The rows follow: brothers are listed in render order."""
        comp = self._comp
        chosen = [self._by_uid[u] for u in self._sel if u in self._by_uid and not self._by_uid[u].audio]
        if comp is None or not chosen:
            return
        n = comp.getNumLayers()

        def run():
            """Move each chosen layer one place in the composition's stack. They are taken in
            the order that keeps them from jumping over each other, and one that is already at
            the end stays."""
            for L in sorted(chosen, key=lambda x: x.index, reverse=step > 0):
                cur = comp.getLayerIndex(L.layer)
                new = max(0, min(n - 1, cur + (1 if step > 0 else -1)))
                blocked = any(x is not L and comp.getLayerIndex(x.layer) == new for x in chosen)
                if new != cur and not blocked:
                    comp.moveLayer(cur, new, True)
        self._macro("Outliner: render order", run)
        self._poll()

    def _apply_order(self, names):
        """Make the composition's render order the given order of unique names, top of the stack
        first (the Outliner's rows, depth first). Layers not named keep their place below."""
        comp = self._comp
        if comp is None:
            return
        layers = list(comp.getLayers())                 # bottom to top
        by_name = {x.getUniqueName(): x for x in layers}
        want = [by_name[n] for n in names if n in by_name]
        named = {x.getUniqueName() for x in want}
        rest = [x for x in layers if x.getUniqueName() not in named]
        target = rest + list(reversed(want))            # bottom to top
        for i, layer in enumerate(target):
            cur = comp.getLayerIndex(layer)
            if cur != i and cur >= 0:
                comp.moveLayer(cur, i, True)

    @Slot(result=bool)
    def groupUnderNull(self):
        """Group the selected layers under a new null (Cinema 4D's Alt + G): an empty layer is
        made where the topmost of them sits in the tree, below the same parent when they all
        share one, and they become its children. They stay where they are on screen. One undo
        step; the null ends up selected."""
        comp = self._comp
        if comp is None:
            return False
        below = self._below
        moving = self._unlocked([L for L in self._layers if L.uid in self._sel], "grouped")
        # children of a selected layer travel with it
        moving = [m for m in moving if not any(below(m.parent, o) for o in moving if o is not m)]
        if not moving:
            self.message.emit("Select the layers to group first.")
            return False
        parents = {id(m.parent) for m in moving}
        new_parent = moving[0].parent if len(parents) == 1 else None
        names = [L.layer.getUniqueName() for L in self._layers]
        block = []
        for m in moving:
            block.extend(L.layer.getUniqueName() for L in self._layers if below(L, m))
        rest = [n for n in names if n not in block]
        at = len([n for n in names[:names.index(moving[0].layer.getUniqueName())] if n not in block])
        made = []

        def run():
            null = Autograph.Layer2D()
            _made.append(null)          # kept: an object made here and let go has crashed Autograph
            comp.addLayer(null, True)
            null.setDisplayName("Null")
            made.append(null.getUniqueName())
            if new_parent is not None:
                ap_parent.place_in_tree(comp, null, new_parent.layer)
            for m in moving:
                ap_parent.place_in_tree(comp, m.layer, null)
            self._apply_order(rest[:at] + made + block + rest[at:])
        self._macro("Outliner: group under a null", run)
        self._ghost_watch = None
        self._refresh_layers()
        new = [L for L in self._layers if made and L.layer.getUniqueName() == made[0]]
        if new:
            self._collapsed.discard(made[0])
            self._sel = [new[0].uid]
            self._key_sel = set()
            self._push_selection()
        self.changed.emit()
        self._refresh_rows()
        return bool(new)

    # ---- the panel's own shortcuts (ap_shortcuts: one table, re-bindable)

    SHORTCUTS = {"outliner.groupUnderNull": "groupUnderNull"}

    @Slot(int, int, result=str)
    def shortcutAction(self, key, modifiers):
        """The command of the Outliner that this key press is bound to ("" for none)."""
        return ap_shortcuts.action_for("outliner", key, modifiers)

    @Slot(str, result=bool)
    def runShortcut(self, command):
        """Run a command of ap_shortcuts by its id."""
        name = self.SHORTCUTS.get(str(command))
        if not name:
            return False
        self._guard(command, getattr(self, name))
        return True

    @Slot(int, int, str)
    def dropLayer(self, drag_uid, target_uid, where):
        """A drag in the tree. 'into': the dragged layers (the selection when the dragged row
        is part of it) become children of the target, after its other children. 'before' /
        'after': they get the target's parent and that place. 'end': top level, last. The
        render order then follows the tree: the composition's stack is rewritten so that it
        reads like the rows, top row first."""
        dragged = self._by_uid.get(drag_uid)
        target = self._by_uid.get(target_uid) if where != "end" else None
        if dragged is None or (target is None and where != "end"):
            return
        if dragged.audio or (target is not None and target.audio):
            self._drop_audio(dragged, target, where)
            return
        moving = [self._by_uid[u] for u in self._sel if u in self._by_uid] if drag_uid in self._sel else [dragged]
        moving = self._unlocked([L for L in self._layers if L in moving], "moved in the tree")
        if not moving:
            return

        below = self._below     # a layer cannot become the child of one of its own children
        if target is not None and any(below(target, m) for m in moving):
            self.message.emit("A layer cannot be parented to itself or to one of its children.")
            return
        # children of a moving layer travel with it and keep their parent
        moving = [m for m in moving if not any(below(m.parent, o) for o in moving if o is not m)]
        new_parent = target if where == "into" else (target.parent if target is not None else None)
        self._ghost_watch = None
        # the new order of the rows, top first: the moved blocks taken out and put back where
        # the drop was made
        order = self._order_after_drop(self._layers, moving, target, where)

        def run():
            """Give every moved layer its new place in the tree (and its new parent when it
            follows the tree; a layer that cannot be linked keeps the place and gets a red
            number), then put the render order in step with the rows."""
            for m in moving:
                if m.parent is new_parent:
                    continue
                np = new_parent.layer if new_parent is not None else None
                ap_parent.place_in_tree(self._comp, m.layer, np)
            self._apply_order(order)
        self._macro("Outliner: move layers", run)
        if where == "into" and target is not None:
            self._collapsed.discard(target.key)
        if drag_uid not in self._sel:
            self._sel = [m.uid for m in moving]
            self._key_sel = set()
            self._push_selection()
            self.changed.emit()
        self._refresh_layers()
        self._refresh_rows()

    def _order_after_drop(self, rows, moving, target, where):
        """The keys of `rows` (layers, or audio tracks) in their order after a drop: the moved
        blocks (each with what hangs below it) taken out and put back where the drop was made."""
        below = self._below
        names = [L.key for L in rows]
        block = []
        for m in moving:
            block.extend(L.key for L in rows if below(L, m))
        rest = [n for n in names if n not in block]
        if where == "end" or target is None:
            at = len(rest)
        else:
            at = rest.index(target.key)
            if where != "before":
                # after the target and everything below it
                sub = [L.key for L in rows if below(L, target)]
                at = max(rest.index(n) for n in sub if n in rest) + 1
        return rest[:at] + block + rest[at:]

    def _drop_audio(self, dragged, target, where):
        """dropLayer for audio tracks. A track follows nothing, so "into" only gives it a place
        in the tree (kept in _audio_places); the mix's order then follows the rows, top row on
        top, as the composition's does for layers."""
        if self._mix is None or not dragged.audio or (target is not None and not target.audio):
            self.message.emit("Audio tracks stay among the audio tracks, and layers among the layers.")
            return
        moving = [self._by_uid[u] for u in self._sel if u in self._by_uid] if dragged.uid in self._sel else [dragged]
        moving = [L for L in self._audio if L in moving]
        if not moving:
            return
        below = self._below
        if target is not None and any(below(target, m) for m in moving):
            self.message.emit("An audio track cannot be put below itself or one of the tracks below it.")
            return
        moving = [m for m in moving if not any(below(m.parent, o) for o in moving if o is not m)]
        new_parent = target if where == "into" else (target.parent if target is not None else None)
        order = self._order_after_drop(self._audio, moving, target, where)
        cut = len(AUDIO_KEY)
        places = dict(self._audio_places.get(self._mix_id) or {})
        for m in moving:
            if new_parent is None:
                places.pop(m.key[cut:], None)
            else:
                places[m.key[cut:]] = new_parent.key[cut:]
        self._audio_places[self._mix_id] = places
        mix = self._mix

        def run():
            """The mix's stack in the order of the rows, top row on top."""
            layers = list(mix.getLayers())                  # bottom to top
            by_name = {x.getUniqueName(): x for x in layers}
            want = [by_name[k[cut:]] for k in order if k[cut:] in by_name]
            named = {x.getUniqueName() for x in want}
            target_order = [x for x in layers if x.getUniqueName() not in named] + list(reversed(want))
            for i, layer in enumerate(target_order):
                cur = mix.getLayerIndex(layer)
                if cur != i and cur >= 0:
                    mix.moveLayer(cur, i, True)
        self._macro("Outliner: move audio tracks", run)
        if where == "into" and target is not None:
            self._collapsed.discard(target.key)
        if dragged.uid not in self._sel:
            self._sel = [m.uid for m in moving]
            self._key_sel = set()
            self._push_selection()
            self.changed.emit()
        self._refresh_layers()
        self._refresh_rows()

    @Slot(int, int, str)
    def dropLayerCopy(self, drag_uid, target_uid, where):
        """Ctrl + drag in the tree: duplicate the dragged layers (the selection when the dragged
        row is part of it) and drop the copies. Copies are made through the Timeline's
        clipboard, which pastes above the selected rows and selects what it pasted."""
        tl = self._tl
        dragged = self._by_uid.get(drag_uid)
        if tl is None or dragged is None:
            return
        if dragged.audio:
            self._copy_audio(dragged, self._by_uid.get(target_uid), where)
            return
        moving = [self._by_uid[u] for u in self._sel if u in self._by_uid] if drag_uid in self._sel else [dragged]
        tops = [m for m in moving if not any(self._below(m.parent, o) for o in moving if o is not m)]
        group = [L for L in self._layers if any(self._below(L, t) for t in tops)]     # tops and everything below them
        before = {L.layer.getUniqueName() for L in self._layers}

        def run():
            tl.setSelectedRows([tl.getRow(L.layer) for L in group])
            tl.applyClipboardToSelection(tl.getClipboardFromSelection())
        self._macro("Outliner: duplicate layers", run)
        self._refresh_layers()
        new = [L for L in self._layers if L.layer.getUniqueName() not in before]
        if not new:
            self.message.emit("The layers could not be duplicated.")
            return
        # Which copy belongs to which original: Autograph names a copy "<name> <n>". Where the
        # stack does not say it (the paste does not always keep the originals' stack order:
        # seen with a parent rendered above its children), the names do; the stack order is
        # only the fallback.
        originals = sorted(group, key=lambda L: L.index)
        copies = sorted(new, key=lambda L: L.index)
        pairs = []
        if len(originals) == len(copies):
            free = list(originals)
            rest = []
            for c in copies:
                base = c.name.rsplit(" ", 1)[0] if c.name.rsplit(" ", 1)[-1].isdigit() else c.name
                o = next((x for x in free if x.name == base), None)
                if o is None:
                    rest.append(c)
                    continue
                free.remove(o)
                pairs.append((o, c))
            pairs.extend(zip(free, rest))
        copy_of = {id(o): c for o, c in pairs}

        def fix():
            """Once the copies exist: give each copy its original's source, and hang copied
            children below the copied parent (tree places and Reset Parent included)."""
            for o, c in pairs:
                # a copy shows what its original shows (a composition, footage)
                try:
                    og = o.layer.param("source").getGeneratorEffect(0) if o.layer.param("source") is not None else None
                    cg = c.layer.param("source").getGeneratorEffect(0) if c.layer.param("source") is not None else None
                    if og is not None and og.getDisplayName() and (cg is None or not cg.getDisplayName()):
                        item = og.getProjectItem()
                        if item is not None:
                            c.layer.param("source").setGeneratorEffect(item, 0, True)
                except Exception:
                    log("outliner: copying a source failed: " + traceback.format_exc())
                places, resets = ap_parent.places(self._comp_id), ap_parent.resets(self._comp_id)
                oname, cname = o.layer.getUniqueName(), c.layer.getUniqueName()
                if oname in resets:
                    resets.add(cname)       # a copy has Reset Parent when its original has
                if o in tops:
                    # a copy follows what its original follows and takes its place in the tree
                    if oname in places:
                        places[cname] = places[oname]
                    continue
                # a child of a copied layer hangs below the copy, not below the original
                want = copy_of.get(id(o.parent))
                if want is None:
                    continue
                if oname in resets:
                    # it follows another layer than its tree parent: only its tree place changes
                    places[cname] = want.layer.getUniqueName()
                else:
                    places.pop(cname, None)
                    ap_parent.place_in_tree(self._comp, c.layer, want.layer)
        self._macro("Outliner: duplicate layers", fix)
        self._ghost_watch = None
        top_copies = [copy_of[id(t)] for t in tops if id(t) in copy_of] or new
        self._sel = [L.uid for L in top_copies]
        self._push_selection()
        self._refresh_layers()
        if self._sel:
            self.dropLayer(self._sel[0], target_uid, where)
        self.changed.emit()

    # ------------------------------------------------------------------ generator popup (shared with Attributes)
    # qml/components/EffectPopup.qml talks to a backend through these slots. Here the "row" is
    # a layer (its uid) and the slot is the layer's source. The work is done by an Attributes
    # backend that never polls: it is handed a row for the source Param for one call.

    def _slot_engine(self, uid):
        """The Attributes backend, used here as an engine for one thing: the generator popup of
        a layer's source. It gets a single row for that source and never polls."""
        L = self._by_uid.get(uid)
        src = L.layer.param("source") if L is not None else None
        if src is None:
            return None
        if self._engine is None:
            eng = ap_backend.Backend(self)
            eng._timer.stop()
            eng.catalogChanged.connect(self.catalogChanged)
            eng.message.connect(self.message)
            self._engine = eng
        row = Row(uid, "value", 0, None, "ol:%d" % uid, {"id": uid, "label": "%s: Source" % L.name, "nd": 1,
                                                          "canGen": True, "canMod": True})
        row.params = [src]
        self._engine._rows_by_id = {uid: row}
        return self._engine

    def _slot_call(self, uid, name, *args, **kw):
        """Call one of that engine's slots for a layer's source; the engine keeps no Param
        afterwards."""
        eng = self._slot_engine(uid)
        if eng is None:
            return kw.get("default")
        try:
            return getattr(eng, name)(uid, *args)
        except Exception:
            log("outliner: %s failed:\n%s" % (name, traceback.format_exc()))
            return kw.get("default")
        finally:
            eng._rows_by_id = {}        # keep no Param alive between calls

    def _slot_edit(self, uid, name, *args):
        """The same for a slot that changes the layer, which a locked layer refuses."""
        L = self._by_uid.get(uid)
        if L is None or not self._unlocked([L], "changed"):
            return
        self._slot_call(uid, name, *args)
        self._poll()

    @Slot(int, result="QVariantMap")
    def slotInfo(self, uid):
        """What the generator popup needs to know about a layer's source (asked from the
        Attributes engine, as are the next ones)."""
        return self._slot_call(uid, "slotInfo", default={}) or {}

    @Slot(int, result="QVariantList")
    def projectSources(self, uid):
        """The project items that can be the layer's source."""
        return self._slot_call(uid, "projectSources", default=[]) or []

    @Slot(int, result="QVariantList")
    def layerSources(self, uid):
        """The layers of the composition that a Layer Image can show."""
        return self._slot_call(uid, "layerSources", default=[]) or []

    @Slot(int, int, str)
    def setLayerImageFrom(self, uid, dim, layer_id):
        """Make the layer's source a Layer Image of another layer."""
        self._slot_edit(uid, "setLayerImageFrom", dim, layer_id)

    @Slot(str, str, result="QVariantMap")
    def catalog(self, kind, slot_type):
        """The generators that fit the source, for the popup's list."""
        if self._engine is None:
            return {"entries": [], "loading": False}
        return self._engine.catalog(kind, slot_type)

    @Slot(int, int, str)
    def setGenerator(self, uid, dim, class_id):
        """Set the layer's source to a generator of this class."""
        self._slot_edit(uid, "setGenerator", dim, class_id)

    @Slot(int, int, str)
    def setGeneratorFromItem(self, uid, dim, item_name):
        """Set the layer's source to a project item."""
        self._slot_edit(uid, "setGeneratorFromItem", dim, item_name)

    def _dragged_items(self, drag_text):
        """The project items of a Project panel drag: by the addresses in its data when a
        Sources panel knows them, else what is selected in the Project panel (a drag from
        there drags the selection)."""
        import sp_backend
        from ap_projsel import resolve_item

        def selected():
            """The items selected in the Project panel (read through its QML view; the API has
            no call for it)."""
            if self._projsel is None:
                from ap_projsel import ProjectSelection
                self._projsel = ProjectSelection()
            return [self._guard("project item", resolve_item, self._project, path)
                    for path in self._guard("project selection", self._projsel.paths) or []]
        return sp_backend.items_for_drag(self._project, drag_text, selected)

    @Slot(int, str, result=int)
    def dropSourceOn(self, uid, drag_text):
        """A source (a project item: footage, a composition) was dropped on a layer's source
        input: it becomes that layer's source, and the source of every selected layer when the
        layer is part of the selection. Returns how many layers got it."""
        if self._project is None or uid not in self._by_uid:
            return 0
        if self._by_uid[uid].audio:
            return self._drop_sound_on(uid, drag_text)
        items = [i for i in (self._guard("dragged items", self._dragged_items, drag_text) or [])
                 if self._guard("item effect", i.getMainEffectInstance) is not None]
        if not items:
            self.message.emit("This drag holds nothing that can be a layer's source.")
            return 0
        item = items[0]
        eff = item.getMainEffectInstance()
        if self._comp is not None and isinstance(eff, Autograph.Composition) and eff.getUniqueName() == self._comp.getUniqueName():
            self.message.emit("A composition cannot be the source of one of its own layers.")
            return 0
        scope = [L for L in self._unlocked(self._scope(uid), "given another source")
                 if not L.audio and L.layer.param("source") is not None]
        done = []

        def run():
            for L in scope:
                L.layer.param("source").setGeneratorEffect(item, 0, True)
                done.append(L)
        keep = list(self._sel)
        self._macro("Outliner: set source", run)
        # Autograph drops the layer selection when a source is replaced: put it back
        self._sel = [u for u in keep if u in self._by_uid]
        self._push_selection()
        if len(items) > 1:
            self.message.emit("Several items were dragged; \"%s\" is the new source." % item.getDisplayName())
        self._poll()
        return len(done)

    @Slot(int, int, str)
    def addModifier(self, uid, dim, class_id):
        """Add a modifier to the layer's source."""
        self._slot_edit(uid, "addModifier", dim, class_id)

    @Slot(int, int, int)
    def removeModifier(self, uid, dim, index):
        """Remove a modifier from the layer's source."""
        self._slot_edit(uid, "removeModifier", dim, index)

    @Slot(int, str, int, int)
    def focusSlot(self, uid, kind, dim, index):
        """A click in the popup's "applied" list: select the layer, so that the Inspector or
        the Attributes panel shows it."""
        self.select(uid, False, False)

    @Slot(int)
    def beginExternalDrag(self, uid):
        """A tree drag left the panel and became a system drag: tell the Attributes panel
        which layers it carries (the selection when the dragged row is part of it)."""
        L = self._by_uid.get(uid)
        if L is None or L.audio:
            return
        layers = ([self._by_uid[u].layer for u in self._sel if u in self._by_uid and not self._by_uid[u].audio]
                  if uid in self._sel else [L.layer])
        ap_backend.DRAGGED["layers"] = layers
        ap_backend.DRAGGED["comp"] = self._comp        # for the Node Graph, which copies them over
        ap_backend.DRAGGED["time"] = time.monotonic()

    # ------------------------------------------------------------------ layer presets (Presets panel)

    @Slot(int, result=str)
    def layerName(self, uid):
        L = self._by_uid.get(uid)
        return L.name if L is not None else ""

    @Slot(int, str, result=str)
    def saveLayerPreset(self, uid, name):
        """The layer menu's "Save as Layer Preset": the layer's settings, its generators and
        modifiers and its place (position, rotation, scale) as a preset, shown in the Presets
        panel under Layer Presets. A preset of the same name and kind of layer is replaced.
        Returns the name used."""
        import ap_presets
        import pp_backend
        L = self._by_uid.get(uid)
        if L is None or L.audio:
            return ""
        store = ap_presets.shared()
        key = "item:" + _cls(L.layer)
        name = str(name or "").strip() or store.free_name(key, L.name or "Layer")
        snap = self._guard("layer preset", pp_backend.snap_layer, L.layer, self._tl)
        if not snap:
            self.message.emit("The layer could not be read.")
            return ""
        icon = self._guard("icon", self._icon, L.layer) or ""
        if not store.add(key, name, icon, snap, "layer"):
            self.message.emit("The preset could not be saved.")
            return ""
        self.message.emit("Saved \"%s\" as a layer preset." % name)
        return name

    @Slot(str, result=bool)
    def presetIsLayer(self, refs_text):
        """For the drop area: a drag from the Presets panel that holds a layer preset."""
        import ap_live
        pp = ap_live.get("presets")
        return pp is not None and pp.refsCategory(refs_text) == "layer"

    @Slot(str, int, str, result=int)
    def dropLayerPreset(self, refs_text, target_uid, where):
        """Layer presets dropped on the Outliner: a layer for each, placed where the line was
        (the same way as a drop from the Project panel: made at the top, then moved). Returns
        how many layers were made."""
        import ap_live
        import ap_presets
        import pp_backend
        pp = ap_live.get("presets")
        if pp is None or self._comp is None or self._project is None:
            return 0
        presets = []
        for r in str(refs_text or "").splitlines():
            info = pp._by_ref.get(r.strip())
            if info is not None and info["cat"] == "layer":
                p = ap_presets.shared().get(info["pid"])
                if p is not None:
                    presets.append(p)
        if not presets:
            return 0
        self.externalDropBegin()
        made, miss = [], []

        def run():
            for p in presets:
                layer, m = pp_backend.layer_from_preset(self._project, self._comp, p, "top", self._tl, self._keep)
                if layer is not None:
                    made.append(layer)
                miss.extend(m)
        self._macro("Outliner: add layer preset", run)
        self.externalDropEnd(target_uid, where)
        if miss:
            self.message.emit("Added, except: %s." % ", ".join(sorted(set(miss))[:5]))
        return len(made)

    # ------------------------------------------------------------------ right-click menu

    @Slot(int, result="QVariantList")
    def layerMenu(self, uid):
        """Entries of a layer's right-click menu: [{id, label, sep}]. They act on the whole
        selection when the layer is part of it."""
        L = self._by_uid.get(uid)
        if L is None:
            return []
        st = self._guard("layer state", self._layer_state, L) or {}
        many = uid in self._sel and len(self._sel) > 1
        out = []

        def add(label, arg):
            out.append({"id": arg, "label": label, "sep": False})

        def sep(label=""):
            out.append({"id": "", "label": label, "sep": True})
        if L.audio:
            add("Rename\u2026", "rename")
            add("Remove", "remove")
            sep("Switches")
            add("Switch Off" if st.get("visible") else "Switch On", "visible")
            add("Solo off" if st.get("solo") else "Solo", "solo")
            sep("Tree")
            if L.parent is not None or many:
                add("Unparent", "unparent")
            if L.kids:
                add("Select Children", "children")
            sep("Timeline")
            add("Move Start to Playhead", "start")
            add("Trim Start at Playhead", "trimIn")
            add("Trim End at Playhead", "trimOut")
            return out
        if st.get("compId") and not many:
            add("Open Composition", "open")
        add("Save as Layer Preset\u2026", "savePreset")
        add("Rename\u2026", "rename")
        add("Duplicate", "duplicate")
        add("Remove", "remove")
        sep("Switches")
        add("Hide" if st.get("visible") else "Show", "visible")
        add("Solo off" if st.get("solo") else "Solo", "solo")
        add("Unlock" if st.get("locked") else "Lock", "locked")
        if st.get("threeD") is not None:
            add("Make 2D" if st.get("threeD") else "Make 3D", "threeD")
        sep("Tree")
        if L.parent is not None or many:
            add("Unparent", "unparent")
        if L.kids:
            add("Select Children", "children")
        add("One Place Up in Render Order", "up")
        add("One Place Down in Render Order", "down")
        sep("Timeline")
        add("Move Start to Playhead", "start")
        add("Trim Start at Playhead", "trimIn")
        add("Trim End at Playhead", "trimOut")
        add("Show in Timeline", "reveal")
        return out

    @Slot(int)
    def menuOn(self, uid):
        """A right click on a layer that is not selected selects it first: the menu acts on
        the selection, and Autograph's commands on the Timeline's, which is the same."""
        if uid in self._by_uid and uid not in self._sel:
            self.select(uid, False, False)

    @Slot(int, str, result="QVariantList")
    def layerMenuNative(self, uid, native_json):
        """The layer menu built from the Timeline's own (``native_json``: what
        OlNativeMenu.read gave), in the Outliner's order, with the Outliner's own entries added:
        [{id, label, icon, sep, off, checked, sub}]. An id "n:<path>|<entryID>" is Autograph's
        entry and is run by QML. Without the Timeline's menu: the short menu of layerMenu."""
        L = self._by_uid.get(uid)
        try:
            native = json.loads(native_json or "[]")
        except ValueError:
            native = []
        if L is not None and L.audio:
            native = []         # the Timeline's layer menu is for layers: an audio track gets the Outliner's own
        if L is None or not native:
            return self.layerMenu(uid)
        st = self._guard("layer state", self._layer_state, L) or {}
        many = uid in self._sel and len(self._sel) > 1
        top = {e["eid"]: e for e in native if e.get("eid")}
        used = set()
        out = []

        def entry(i, label, icon="", off=False, checked=False, sub=None):
            return {"id": i, "label": label, "icon": icon, "sep": False, "off": bool(off), "checked": bool(checked), "sub": sub or []}

        def line(items, label=""):
            if items and not (items[-1]["sep"] and not label):
                items.append({"id": "", "label": label, "icon": "", "sep": True, "off": False, "checked": False, "sub": []})

        def leaf(e):
            """One entry of the Timeline's menu as an entry of ours. Its id says how to run it:
            "n:<path>|<entryID>" goes back to the Timeline's menu, a plain id is one of the
            Outliner's own commands (LM_OWN)."""
            used.add(e["path"])
            if e.get("heading"):
                return {"id": "", "label": e["label"], "icon": "", "sep": True, "off": False, "checked": False, "sub": []}
            own = LM_OWN.get(e["eid"])
            return entry(own if own else "n:%s|%s" % (e["path"], e["eid"]), e["label"], e["icon"], not e["enabled"], e["checked"])

        def kids(group):
            return {k["eid"]: k for k in (top.get(group) or {}).get("kids", []) if k.get("eid")}

        def some(group, names):
            have = kids(group)
            return [leaf(have[n]) for n in names if n in have]

        def group(gid, label, icon, items):
            """Append a sub-menu entry holding items (trailing separators dropped; none when
            empty). Its icon is the first item's when none is given."""
            while items and items[-1]["sep"]:
                items.pop()
            if items:
                out.append(entry("sub:" + gid, label, icon or next((x["icon"] for x in items if x["icon"]), ""), sub=items))

        def native_group(gid):
            e = top.get(gid)
            if e is not None and e.get("kids"):
                used.add(e["path"])
                group(gid, e["label"], e["icon"], [leaf(k) for k in e["kids"]])

        def info(gid):
            e = top.get(gid) or {}
            if e:
                used.add(e["path"])
            return e.get("label", ""), e.get("icon", "")

        if st.get("compId") and not many:
            out.append(entry("open", "Open Composition", ICONS + "Medias_Types/Composition"))
            line(out)
        label, icon = info("edit")
        group("edit", label or "Edit", icon, some("edit", LM_EDIT))
        out.extend(some("actions", [LM_SUBCOMP]))
        label, icon = info("actions")
        items = some("actions", LM_ACTIONS)
        line(items)
        # Autograph 2027.1 has an Unparent of its own here; the Outliner's keeps the tree places
        native_unparent = kids("actions").get("unparent")
        if native_unparent is not None:
            used.add(native_unparent["path"])
        if L.parent is not None or many:
            items.append(entry("unparent", "Unparent", ICONS + "Timeline/Parenting"))
        if L.kids:
            items.append(entry("children", "Select Children"))
        key = ap_shortcuts.key_of("outliner.groupUnderNull")
        items.append(entry("groupNull", "Group Under Null" + ("   (%s)" % key if key else ""), ICONS + "Generators/Null"))
        group("actions", label or "Actions", icon, items)
        _label, icon = info("switches")
        group("switches", "Switches", icon, some("switches", LM_SWITCHES))
        items = some("actions", LM_TIMELINE)
        items.append(entry("reveal", "Show in Timeline", ICONS + "Timeline/Reveal_In_Timeline"))
        group("timeline", "Timeline", "", items)
        # the layer's own toggles (the buttons of its row), checked when on
        items = [entry("visible", "Visibility", ICONS + "Layer/Visibility", checked=st.get("visible")),
                 entry("solo", "Solo Layer", ICONS + "Layer/Solo", checked=st.get("solo")),
                 entry("locked", "Lock Layer", ICONS + "Layer/Lock", checked=st.get("locked"))]
        items.extend(some("switches", LM_TOGGLES))
        group("toggles", "Toggles", "", items)
        for gid in LM_WHOLE:
            native_group(gid)
        # What Autograph offers and this plan does not name (a later version): a list of its
        # own stays a list (2027.1: Markers), single entries go to "More".
        rest = []
        unknown = []
        for e in native:
            if e["path"] in used or not e.get("eid") or e["eid"] == "rename":
                continue
            unknown.append(e["eid"])
            if e.get("kids"):
                native_group(e["eid"])
            else:
                rest.append(leaf(e))
        for e in native:
            for k in e.get("kids") or []:
                if k["path"] not in used and k.get("eid"):
                    unknown.append("%s/%s" % (e.get("eid"), k["eid"]))
                    x = leaf(k)
                    x["label"] = "%s: %s" % (e["label"], x["label"])
                    rest.append(x)
        group("more", "More", "", rest)
        if unknown and tuple(unknown) != self._menu_unknown:
            self._menu_unknown = tuple(unknown)     # said once, not at every right click
            log("layer menu: entries of Autograph that the Outliner's plan does not name: %s" % ", ".join(unknown))
        line(out)
        out.append(entry("savePreset", "Save as Layer Preset…", ICONS + "Panels/Presets/Add_Presets"))
        rename = top.get("rename") or {}
        out.append(entry("rename", rename.get("label") or "Rename", rename.get("icon", "")))
        return out

    @Slot(int, str)
    def layerAction(self, uid, arg):
        """Run one of the Outliner's own commands from the layer menu, on the layer (which is
        selected first if it was not)."""
        L = self._by_uid.get(uid)
        if L is None:
            return
        if uid not in self._sel:
            self.select(uid, False, False)
        if arg in FLAGS:
            self.toggleFlag(uid, arg)
        elif arg == "open":
            self.openLayer(uid)
        elif arg == "duplicate":
            self.dropLayerCopy(uid, uid, "before")
        elif arg == "remove":
            self.removeSelected()
        elif arg == "unparent" and L.audio:
            places = self._audio_places.get(self._mix_id) or {}
            for x in self._scope(uid):
                places.pop(x.key[len(AUDIO_KEY):], None)
        elif arg == "unparent":
            scope = self._unlocked([x for x in self._scope(uid) if not x.audio], "moved in the tree")

            def run():
                """No parent at all: top level in the tree, and following no layer (Reset Parent
                stays as it is)."""
                for x in scope:
                    ap_parent.unparent(self._comp, x.layer)
            self._macro("Outliner: unparent", run)
            self._ghost_watch = None
        elif arg == "groupNull":
            self.groupUnderNull()
        elif arg == "children":
            self._sel = [x.uid for x in (self._audio if L.audio else self._layers) if self._below(x, L) and x is not L]
            self._push_selection()
            self.changed.emit()
        elif arg in ("up", "down"):
            self.moveInRender(1 if arg == "up" else -1)
        elif arg in ("start", "trimIn", "trimOut"):
            self._strip_to_playhead(uid, arg)
        elif arg == "reveal" and self._tl is not None and not L.audio:
            self._guard("reveal", lambda: self._tl.revealItem(self._tl.getRow(L.layer)))
        self._poll()

    def _strip_to_playhead(self, uid, what):
        """Menu: move the strip so that it starts at the playhead, or trim an end to it."""
        L = self._by_uid.get(uid)
        if L is None or not L.segs:
            return
        mode = {"start": "move", "trimIn": "in", "trimOut": "out"}[what]
        edge = L.segs[-1][1] if what == "trimOut" else L.segs[0][0]
        self.stripBegin(uid, mode)
        if self._drag is not None:
            try:
                for it in self._drag["items"]:
                    # a selected layer without a strip moves by the clicked layer's amount
                    own = (it["segs"][-1][1] if what == "trimOut" else it["segs"][0][0]) if it["segs"] else edge
                    self._guard("strip", self._apply_strip, it, mode, self._time - own)
            finally:
                self.stripEnd()     # always: it closes the undo step and ends the drag

    # ------------------------------------------------------------------ slots: strips

    def _snap_points(self, moving):
        """The times a dragged bar can snap to: the playhead, the composition's ends and the
        edges of the other layers' bars."""
        pts = [self._time, self._start, self._start + self._duration]
        for L in self._layers + self._audio:
            if L not in moving:
                for s, e in L.segs:
                    pts.extend((s, e))
        return pts

    @Slot(int, str)
    def stripBegin(self, uid, mode):
        """Start dragging a strip: mode is 'move', 'in' or 'out'. Every selected layer takes
        part when the strip's layer is selected."""
        if uid not in self._by_uid:
            return
        self._drop_drag()       # a drag that never reported its end
        scope = self._unlocked(self._scope(uid), "moved or trimmed")
        if self._by_uid[uid] not in scope:
            return
        snap = []
        # in list order: the multi-edit ratios count the layers from the top row down
        place = {L.uid: i for i, L in enumerate(self._layers + self._audio)}
        scope = sorted(scope, key=lambda L: place.get(L.uid, 0))
        for L in scope:
            self._guard("strip", self._read_strip, L, self._tl)
            off = L.p("offset")
            snap.append({"L": L, "offset": float(_val(off, 0.0) or 0.0), "a": L.a, "segs": [list(s) for s in L.segs],
                         "keys": list(L.local_keys), "in": None, "out": None, "ratio": 1.0})
        self._drag = {"mode": mode, "items": snap, "lead": self._by_uid[uid], "points": self._snap_points(scope),
                      "dt": 0.0, "snap": 0.0}
        self._strip_ratios()
        try:
            self._project.beginUndoMacro("Outliner: move layers")
            self._drag["macro"] = True
        except Exception:
            self._drag["macro"] = False

    def _snapped(self, dt, edges, threshold):
        """dt adjusted so that one of the dragged edges lands on a snap point."""
        best = None
        hit = NO_SNAP
        for e in edges:
            for p in self._drag["points"]:
                d = p - (e + dt)
                if abs(d) <= threshold and (best is None or abs(d) < abs(best)):
                    best = d
                    hit = p
        self._set_snap(hit if best is not None else NO_SNAP)
        return dt + best if best is not None else dt

    @Slot(float, float)
    def stripDrag(self, dt, snap):
        """The mouse is dt seconds from where the drag began. snap > 0 (Shift): snap edges to
        the playhead, the composition's ends and other strips within that many seconds."""
        drag = self._drag
        if drag is None:
            return
        drag["dt"], drag["snap"] = float(dt), float(snap)
        mode = drag["mode"]
        lead = next((it for it in drag["items"] if it["L"] is drag["lead"]), drag["items"][0])
        edges = []
        if lead["segs"]:
            if mode in ("move", "in"):
                edges.append(lead["segs"][0][0])
            if mode in ("move", "out"):
                edges.append(lead["segs"][-1][1])
        dt = float(dt)
        if snap > 0 and edges:
            dt = self._snapped(dt, edges, float(snap))
        else:
            self._set_snap(NO_SNAP)
            dt = self._frame(dt)
        for it in drag["items"]:
            # the dragged bar follows the mouse; the others by the multi-edit ratio, to a frame
            own = dt if (it is lead or mode != "move") else self._frame(dt * it["ratio"])
            self._guard("strip drag", self._apply_strip, it, mode, own)
        for it in drag["items"]:
            self._guard("strip", self._read_strip, it["L"], self._tl)
        self._refresh_rows()

    def _strip_ratios(self):
        """Each dragged bar's share of the drag, by the multi-edit mode (only for "move"; a
        trim moves every bar's end by the same amount, as before)."""
        drag = self._drag
        if drag is None:
            return
        items = drag["items"]
        e = next((i for i, it in enumerate(items) if it["L"] is drag["lead"]), 0)
        for i, it in enumerate(items):
            it["ratio"] = multi_ratio(self._multi, len(items), e, i) if drag["mode"] == "move" else 1.0

    @Slot()
    def stripRedo(self):
        """The multi-edit mode changed during a drag (C, Up / Down): apply the drag again."""
        if self._drag is not None:
            self._strip_ratios()
            self.stripDrag(self._drag["dt"], self._drag["snap"])

    # ------------------------------------------------------------------ slots: multi-edit

    @Slot(str)
    def setMultiEdit(self, state_json):
        """The Timeline's multi-edit state (QML reads compositionPanel.multiEditController and
        hands it over whenever it changes): mode, proportional, multiplier, frequency, seed,
        signedRange, amplitude."""
        try:
            got = json.loads(state_json) if state_json else {}
        except ValueError:
            return
        new = dict(self._multi)
        for k, default in MULTI_DEFAULT.items():
            if k in got and got[k] is not None:
                try:
                    v = type(default)(got[k]) if not isinstance(default, bool) else bool(got[k])
                except (TypeError, ValueError, OverflowError):
                    continue
                if isinstance(v, float) and not math.isfinite(v):
                    continue
                new[k] = v
        if new != self._multi:
            self._multi = new
            self.multiChanged.emit()

    @Slot(str, "QVariant")
    def setMultiEditValue(self, name, value):
        """Set one value of the multi-edit state here (when there is no Timeline to hold it)."""
        if name in MULTI_DEFAULT:
            self.setMultiEdit(json.dumps({name: value}))

    @Slot(result="QVariantList")
    def multiModes(self):
        """The modes for the Outliner's own dropdown: [{id, label, icon}]."""
        return [{"id": str(i), "label": MULTI_LABELS.get(m, m), "sep": False, "sub": [],
                 # Autograph names a "Uniform" icon that its resources do not hold
                 "icon": ICONS + "Params/MultiEditParams/" + ("MultiEdit" if m == "Uniform" else m),
                 "checked": i == int(self._multi.get("mode", 0))}
                for i, m in enumerate(MULTI_MODES)]

    @Slot(int, int, int, result=float)
    def multiRatio(self, n, e, i):
        """multi_ratio for the current state (used by the tests)."""
        return multi_ratio(self._multi, n, e, i)

    def _apply_strip(self, it, mode, dt):
        """Apply a drag of dt seconds to one layer's bar: "move" shifts its time offset, the
        other modes move the keyframe at its start or end. Works from the values the layer had
        when the drag began, so that it can be called for every mouse move."""
        L = it["L"]
        layer = L.layer
        if mode == "move":
            off = L.p("offset")
            if off is None:
                return
            if L.audio:
                # the bar starts at minus the offset, in the track's own seconds (ol_audio.bar)
                off.setValue(it["offset"] - dt / (L.scale or 1.0), INV, 0, True)
                return
            # comp time = layer time - offset (speed 1); checked after setting, corrected once
            off.setValue(it["offset"] - dt, INV, 0, True)
            if abs(dt) > 1e-9 and self._tl is not None:
                vis = layer.param("animatedVisibility")
                got = float(self._tl.mapParamToTimelineTime(vis, 0.0)) - it["a"]
                if abs(got - dt) > 1e-6 and abs(got) > 1e-9:
                    off.setValue(it["offset"] - dt * (dt / got), INV, 0, True)
            return
        vis = L.p("vis")
        if vis is None or not it["segs"]:
            return
        curve = vis.getCurve(0)
        scale = L.scale or 1.0
        frame = 1.0 / self._fps if self._fps > 0 else 0.01
        seg_in, seg_out = it["segs"][0][0], it["segs"][-1][1]
        # local times of the two ends; made into keyframes when the layer had none there
        key = "in" if mode == "in" else "out"
        if it[key] is None:
            # A layer without visibility keys is visible for ever (its strip is drawn over the
            # whole composition). Trimming gives it both ends as keyframes.
            for end, comp_t, value in (("in", seg_in, True), ("out", seg_out, False)):
                local = (comp_t - it["a"]) / scale
                if not any(abs(t - local) < 1e-6 and v == value for t, v in it["keys"]) and (end == mode or not it["keys"]):
                    vis.setValue(value, local, 0, True)
                if end == mode:
                    it[key] = local
                    it[key + "_now"] = local
        if mode == "in":
            new = min(seg_in + dt, seg_out - frame)
        else:
            new = max(seg_out + dt, seg_in + frame)
        new_local = (new - it["a"]) / scale
        cur = it[key + "_now"]
        if abs(new_local - cur) > 1e-9:
            if _move_key(curve, cur, new_local):
                it[key + "_now"] = new_local

    @Slot()
    def stripEnd(self):
        """The drag of a bar is over: close its undo step and read the layers again."""
        self._drop_drag()
        self._poll()

    def _drop_drag(self):
        """End the drag of a bar, if there is one: close its undo step and drop the snap mark.
        Also where a drag ends that cannot report it (the composition was switched or the rows
        were rebuilt under the mouse)."""
        drag, self._drag = self._drag, None
        if drag is None:
            return
        self._set_snap(NO_SNAP)
        if drag.get("macro") and self._project is not None:
            self._guard("end of a bar's drag", self._project.endUndoMacro)

    # ------------------------------------------------------------------ slots: keyframes

    @Slot(int, float, float)
    def moveKey(self, rid, old_time, new_time):
        """A keyframe of a key row was dragged from old_time to new_time (comp seconds). When
        it is one of the selected keyframes, all of them move, by the multi-edit ratios
        (_key_plan "drag")."""
        self.applyKeyPlan("drag", int(rid), float(old_time), float(new_time) - float(old_time))

    def _key_targets(self, kind, rid, t):
        """The keyframes a gesture moves: [(row id, time, row index, row)], and whether locked
        layers' keyframes were left out. A keyframe drag moves the selection when the dragged
        keyframe is part of it (else that one alone); the box always moves the selection."""
        dragged = (int(rid), round(float(t), 5))
        if kind == "drag":
            targets = set(self._key_sel) if dragged in self._key_sel else {dragged}
        else:
            targets = set(self._key_sel)
        rows = {r.id: (i, r) for i, r in enumerate(self._all_rows()) if r.kind in LANE_KINDS}
        out, locked = [], False
        for krid, kt in targets:
            got = rows.get(krid)
            if got is None:
                continue
            if self._locked(got[1].params[0]):
                locked = True
                continue
            out.append((krid, kt, got[0], got[1]))
        return out, locked

    def _key_plan(self, kind, rid, t, value):
        """Where each keyframe of a gesture lands: {(row id, time): new time}, comp seconds.

        "drag": a keyframe at t dragged by value seconds. The others move by the multi-edit
          ratios: one item per layer when the keyframes are on several layers, else one per row
          when on several rows of a layer, else they all move together; items in list order.
        "move": the box dragged by value seconds: all of them by the same amount.
        "left" / "right": a side of the box dragged to time value: the times are scaled about
          the other side.
        Every time is on a frame; on one row two keyframes never meet (they keep at least a
        frame between them, in their order)."""
        entries, _locked = self._key_targets(kind, rid, t)
        plan = {}
        if not entries:
            return plan
        frame = 1.0 / self._fps if self._fps > 0 else 0.01
        if kind == "drag":
            t = round(float(t), 5)
            dt = self._frame(t + float(value)) - t
            place = {L.uid: i for i, L in enumerate(self._layers)}
            layers = sorted({row.params[0].uid for _k, _t, _i, row in entries}, key=lambda u: place.get(u, 0))
            rows = sorted({i for _k, _t, i, _r in entries})
            if len(layers) > 1:
                items, item_of = layers, lambda en: en[3].params[0].uid
            elif len(rows) > 1:
                items, item_of = rows, lambda en: en[2]
            else:
                items, item_of = [0], lambda en: 0
            lead = next((en for en in entries if en[0] == int(rid) and abs(en[1] - t) < 1e-6), entries[0])
            e = items.index(item_of(lead))
            for en in entries:
                i = items.index(item_of(en))
                shift = dt if i == e else self._frame(dt * multi_ratio(self._multi, len(items), e, i))
                plan[(en[0], en[1])] = en[1] + shift
            return plan
        if kind == "move":
            shift = self._frame(float(value))
            return {(en[0], en[1]): en[1] + shift for en in entries}
        lo, hi = min(en[1] for en in entries), max(en[1] for en in entries)
        if hi - lo < 1e-9:
            return {}
        if kind == "left":
            anchor, edge = hi, lo
            new_edge = min(self._frame(float(value)), hi - frame)
        else:
            anchor, edge = lo, hi
            new_edge = max(self._frame(float(value)), lo + frame)
        s = (new_edge - anchor) / (edge - anchor)
        by_row = {}
        for en in entries:
            by_row.setdefault(en[0], []).append(en[1])
        for krid, ts in by_row.items():
            # from the anchor outwards: each keyframe keeps a frame from the one before it
            prev = None
            for kt in sorted(ts, key=lambda x: abs(x - anchor)):
                new = self._frame(anchor + (kt - anchor) * s)
                if prev is not None:
                    new = min(new, prev - frame) if kind == "left" else max(new, prev + frame)
                plan[(krid, kt)] = new
                prev = new
        return plan

    @Slot(str, int, float, float, result=str)
    def keyPlan(self, kind, rid, t, value):
        """_key_plan for QML's preview while dragging: JSON [[row id, time, new time]]."""
        plan = self._guard("key plan", self._key_plan, kind, rid, t, value) or {}
        return json.dumps([[k[0], k[1], v] for k, v in plan.items()])

    @Slot(str, int, float, float)
    def applyKeyPlan(self, kind, rid, t, value):
        """Carry out a keyframe gesture (_key_plan) as one undo step; the moved keyframes stay
        selected at their new times."""
        plan = self._guard("key plan", self._key_plan, kind, rid, t, value) or {}
        _entries, locked = self._key_targets(kind, rid, t)
        if locked:
            self.message.emit("Keyframes of locked layers cannot be moved. Unlock them first.")
        plan = {k: v for k, v in plan.items() if abs(v - k[1]) > 1e-9}
        if not plan:
            return
        rows = {r.id: r for r in self._all_rows() if r.kind in LANE_KINDS}
        by_row = {}
        for (krid, kt), new in plan.items():
            by_row.setdefault(krid, []).append((kt, new))

        def run():
            for krid, moves in by_row.items():
                row = rows.get(krid)
                if row is None:
                    continue
                L, p = row.params
                scale = L.scale or 1.0
                # in the direction of the row's moves, the far end first, so that a keyframe
                # never lands on one that has yet to move
                forward = sum(new - kt for kt, new in moves) > 0
                for kt, new in sorted(moves, key=lambda m: m[0], reverse=forward):
                    self._guard("move keyframe", self._move_keys_at, p, L, scale, kt, new)
        self._macro("Outliner: move keyframes", run)
        dragged = (int(rid), round(float(t), 5))
        if kind != "drag" or dragged in self._key_sel:
            moved = {k: (k[0], round(v, 5)) for k, v in plan.items()}
            self._key_sel = {moved.get(k, k) for k in self._key_sel}
        self._refresh_rows()

    @staticmethod
    def _move_keys_at(p, L, scale, t, new):
        """Move a Param's keyframe at comp time t to comp time new, in every dimension that
        has one there."""
        dims = int(getattr(p, "numDimensions", 1) or 1)
        for d in range(max(1, dims)):
            try:
                curve = p.getCurve(d)
            except Exception:
                break
            for k in list(curve.getKeyFrames()):
                if abs(L.a + scale * float(k.time) - t) < 2e-5:
                    _move_key(curve, float(k.time), (new - L.a) / scale)

    # ------------------------------------------------------------------ audio: the mix and its tracks

    @Slot(result="QVariantList")
    def compositionList(self):
        """The project's compositions for the composition popup: [{id, name, icon, current}]."""
        ng = ap_backend.node_graph()
        out = []
        for e in self._compositions:
            comp = self._comp_objs.get(e["id"])
            graph = bool(ng is not None and comp is not None and self._guard("graph", ng.is_graph, comp))
            out.append({"id": e["id"], "name": e["label"], "current": e["id"] == self._comp_id,
                        "icon": ng.GRAPH_ICON if graph else ap_backend.MEDIA_ICONS + "Composition"})
        return out

    @Slot(result="QVariantList")
    def audioMixList(self):
        """The audio popup's first list: no audio, the project's audio mixes (the one the
        composition plays is marked), and a new one."""
        out = [{"id": "", "name": "No Audio", "icon": ol_audio.ICON_NONE, "current": self._mix is None}]
        out += [{"id": m["id"], "name": m["name"], "icon": ol_audio.ICON_MIX, "current": m["id"] == self._mix_id}
                for m in self._mixes]
        out.append({"id": "+", "name": "New Audio Mix", "icon": ol_audio.ICON_NEW, "action": True})
        return out

    @Slot(result="QVariantList")
    def audioSources(self):
        """The audio popup's second list, and the list behind a track's source: the project's
        items that have sound, then Autograph's own sounds (an id that begins with
        ap_backend.ASSET_PREFIX: the file is imported when it is chosen)."""
        out = []
        if self._project is None:
            return out
        have = set()
        for item, film in self._guard("sounds", ol_audio.sounds, self._project) or []:
            out.append({"id": item.getUniqueName(), "name": item.getDisplayName(),
                        "icon": ol_audio.ICON_FILM if film else ol_audio.ICON_SOUND})
            try:
                have.add(os.path.normcase(os.path.normpath(item.getFilePath() or "")))
            except Exception:
                pass
        base = ap_backend.assets_dir()
        for name in sorted(os.listdir(base), key=str.lower) if base else []:
            stem, ext = os.path.splitext(name)
            if ext.lower() in ol_audio.SOUND_TYPES and os.path.normcase(os.path.normpath(os.path.join(base, name))) not in have:
                out.append({"id": ap_backend.ASSET_PREFIX + name, "name": stem.replace("_", " ") + "  (Autograph's)",
                            "icon": ol_audio.ICON_SOUND})
        return out

    def _sound_item(self, item_id):
        """The project item behind an id of audioSources; a sound of Autograph's own is
        imported first (into the project's root, in the undo step the caller has open)."""
        if not str(item_id).startswith(ap_backend.ASSET_PREFIX):
            return self._project.getItemByName(item_id)
        base = ap_backend.assets_dir()
        path = os.path.join(base, os.path.basename(str(item_id)[len(ap_backend.ASSET_PREFIX):])) if base else ""
        if not path or not os.path.isfile(path):
            return None
        for item in self._project.getAllProjectItems():
            try:
                if item.getFilePath() and os.path.normcase(os.path.normpath(item.getFilePath())) == os.path.normcase(os.path.normpath(path)):
                    return item
            except Exception:
                continue
        eff = self._project.importFootage(path, False, None, True)
        item = eff.getProjectItem() if eff is not None else None
        if item is not None:
            self._guard("name", item.setDisplayName, os.path.splitext(os.path.basename(path))[0].replace("_", " "))
        return item

    def _link_mix(self, item):
        """Make the composition play this mix item (None: no audio), and show the audio part."""
        ol_audio.link(self._comp, item)
        self._audio_open = True

    @Slot(str)
    def setAudioMix(self, mix_id):
        """The audio popup's first list: the composition plays that mix ("": none; "+": a new
        one, made in the project's root and named after the composition). One undo step."""
        comp = self._comp
        if comp is None or self._project is None:
            self.message.emit("There is no composition to give audio to.")
            return

        def run():
            if mix_id == "+":
                mix = self._project.createAudioMix(None, True)
                self._audio_keep.append(mix)
                item = mix.getProjectItem()
                self._guard("name", item.setDisplayName, "%s Audio" % (self._comp_name() or "Composition"))
                self._link_mix(item)
            else:
                self._link_mix(self._project.getItemByName(mix_id) if mix_id else None)
        self._macro("Outliner: audio mix", run)
        self._refresh_lists()
        self._poll()

    @Slot(str)
    def addAudioTrack(self, item_id):
        """The audio popup's second list: the sound of that project item becomes a new track on
        top of the composition's audio mix, starting at the current time. A composition without
        a mix gets a new one first. One undo step; the new track is selected."""
        comp = self._comp
        if comp is None or self._project is None:
            self.message.emit("There is no composition to add an audio track to.")
            return
        made = []

        def run():
            item = self._sound_item(item_id)
            if item is None:
                self.message.emit("That sound is not in the project any more.")
                return
            if self._mix is None:
                mix = self._project.createAudioMix(None, True)
                self._audio_keep.append(mix)
                mix_item = mix.getProjectItem()
                self._guard("name", mix_item.setDisplayName, "%s Audio" % (self._comp_name() or "Composition"))
                self._link_mix(mix_item)
            else:
                mix, mix_item = self._mix, self._mix_item
            layer = ol_audio.add_track(mix_item, mix, item)
            self._audio_keep.append(layer)
            if abs(self._time) > 1e-9:
                layer.param(ol_audio.OFFSET).setValue(-self._time, INV, 0, True)       # the bar starts at minus the offset
            made.append(layer)
        self._macro("Outliner: add audio track", run)
        self._audio_open = True
        self._refresh_lists()
        self._refresh_layers()
        new = [L.uid for L in self._made_tracks(made)]
        if new:
            self._sel = new
            self._key_sel = set()
            self._push_selection()
        self._poll()
        self.changed.emit()

    @Slot(int, str)
    def setAudioSource(self, uid, item_id):
        """A track's source slot: that project item's sound plays on the track, and on every
        selected track when the track is part of the selection. One undo step."""
        done = []

        def run():
            item = self._sound_item(item_id)
            if item is None:
                self.message.emit("That sound is not in the project any more.")
                return
            for L in self._scope(uid):
                if L.audio:
                    ol_audio.set_source(L.layer, item)
                    done.append(L)
        self._macro("Outliner: set audio source", run)
        self._poll()
        return len(done)

    def _drop_sound_on(self, uid, drag_text):
        """dropSourceOn for an audio track: the first dragged item that has sound."""
        items = [i for i in (self._guard("dragged items", self._dragged_items, drag_text) or [])
                 if isinstance(i, Autograph.AVProjectItem) and self._guard("sound", i.hasAudio)]
        if not items:
            self.message.emit("This drag holds nothing with sound in it.")
            return 0
        return self.setAudioSource(uid, items[0].getUniqueName()) or 0

    AUDIO_RECOPY = (1.0, 3.0)       # seconds after a copy at which its bar is copied once more

    def _copy_audio(self, dragged, target, where):
        """Ctrl + drag of audio tracks: copies of the dragged tracks (the selected ones when the
        dragged one is selected), dropped where the line is. A copy below a copied track stays
        below that track's copy."""
        if self._mix is None or self._mix_item is None or (target is not None and not target.audio):
            self.message.emit("Audio tracks stay among the audio tracks, and layers among the layers.")
            return
        moving = [self._by_uid[u] for u in self._sel if u in self._by_uid] if dragged.uid in self._sel else [dragged]
        moving = [L for L in self._audio if L in moving]
        if not moving:
            return
        mix, mix_item, cut = self._mix, self._mix_item, len(AUDIO_KEY)
        made = []       # (original's unique name, the copy)

        def run():
            for L in moving:
                new = ol_audio.copy_track(mix_item, mix, L.layer)
                self._audio_keep.append(new)
                made.append((L.key[cut:], new))
        self._macro("Outliner: duplicate audio tracks", run)
        if not made:
            self.message.emit("The audio tracks could not be duplicated.")
            return
        twin = {old: self._guard("name", new.getUniqueName) for old, new in made}
        places = dict(self._audio_places.get(self._mix_id) or {})
        for old, new in twin.items():
            if new and places.get(old) in twin:
                places[new] = twin[places[old]]
        self._audio_places[self._mix_id] = places
        due = time.monotonic()
        self._audio_recopy = [(due + wait, old, new) for wait in self.AUDIO_RECOPY for old, new in twin.items() if new]
        self._refresh_layers()
        copies = self._made_tracks([new for _old, new in made])
        if not copies:
            return
        self._sel = [L.uid for L in copies]
        self._key_sel = set()
        lead = next((L for L in copies if L.key[cut:] == twin.get(dragged.key[cut:])), copies[0])
        self._drop_audio(lead, target, where)
        self._push_selection()
        self._refresh_rows()

    def _audio_recopy_tick(self):
        """Autograph gives a new audio layer's bar the length of its sound a moment after the
        layer got its source: a copy's bar is set to the original's again when that is over."""
        todo = getattr(self, "_audio_recopy", None)
        if not todo or self._mix is None:
            return
        now = time.monotonic()
        ready = [x for x in todo if x[0] <= now]
        if not ready:
            return
        self._audio_recopy = [x for x in todo if x[0] > now]
        by_name = {x.getUniqueName(): x for x in self._guard("audio layers", self._mix.getLayers) or []}
        for _due, old, new in ready:
            if old in by_name and new in by_name:
                self._guard("copy the bar", ol_audio.copy_values, by_name[old], by_name[new], (ol_audio.VIS,))

    def _made_tracks(self, layers):
        """The rows of audio layers that were just made (matched by unique name: the wrapper
        the mix hands back is not the one that was put in)."""
        names = set()
        for layer in layers:
            name = self._guard("name", layer.getUniqueName)
            if name:
                names.add(AUDIO_KEY + name)
        return [L for L in self._audio if L.key in names]

    def _dragged_sounds(self, drag_text):
        """The project items of a Project / Sources panel drag that have sound."""
        return [i for i in (self._guard("dragged items", self._dragged_items, drag_text) or [])
                if isinstance(i, Autograph.AVProjectItem) and self._guard("sound", i.hasAudio)]

    @Slot(str, result=bool)
    def dragHasSound(self, drag_text):
        """Whether a drag from the Project or Sources panel holds something with sound (asked
        while it is over the audio tracks)."""
        return bool(self._mix is not None and self._project is not None and self._dragged_sounds(drag_text))

    @Slot(str, int, str, result=int)
    def dropSounds(self, drag_text, target_uid, where):
        """Sounds dragged from the Project or Sources panel were dropped on the audio tracks:
        each becomes a track, placed where the line was ('before' / 'after' a track, 'end').
        One undo step; returns how many tracks were made."""
        if self._mix is None or self._project is None:
            return 0
        items = self._dragged_sounds(drag_text)
        made = []

        def run():
            for item in items:
                layer = ol_audio.add_track(self._mix_item, self._mix, item)
                self._audio_keep.append(layer)
                made.append(layer)
        if not items:
            self.message.emit("This drag holds nothing with sound in it.")
            return 0
        self._macro("Outliner: add audio tracks", run)
        self._refresh_layers()
        new = self._made_tracks(made)
        if new:
            self._sel = [L.uid for L in new]
            self._key_sel = set()
            self._push_selection()
            target = self._by_uid.get(int(target_uid))
            if where == "end" or (where in ("before", "after") and target is not None and target.audio and target not in new):
                self._drop_audio(new[0], target if where != "end" else None, where)
        self._poll()
        self.changed.emit()
        return len(new)

    @Slot(int, result="QVariantMap")
    def waveform(self, uid):
        """The waveform of an audio track's sound: {"rate": peaks per second, "peaks": [0..1]},
        or {} when there is none (ol_wave.py says which files have one)."""
        L = self._by_uid.get(uid)
        item = ol_audio.source_item(L.layer) if L is not None and L.audio else None
        got = self._guard("waveform", ol_wave.peaks, item.getFilePath()) if item is not None else None
        return dict(got) if got else {}

    @Slot(float)
    def setAudioHeight(self, height):
        """The head of the audio pane was dragged: the height of its rows, in unscaled pixels."""
        h = max(AUDIO_HEIGHT[0], min(AUDIO_HEIGHT[2], float(height)))
        if abs(h - self._audio_height) > 0.5:
            self._audio_height = h
            self.changed.emit()

    @Slot(bool)
    def setAudioOpen(self, on):
        """The footer's audio button, and the arrow in the pane's head: show the audio tracks or
        fold them away (the head stays)."""
        if bool(on) != self._audio_open:
            self._audio_open = bool(on)
            self.changed.emit()
            self._refresh_rows()

    @Slot(result="QVariantMap")
    def audioState(self):
        """A snapshot of the audio part (used by the tests)."""
        return {"mix": self._mix_id, "name": self._mix_name(), "open": self._audio_open,
                "tracks": [{"uid": L.uid, "name": L.name, "depth": L.depth, "index": L.index, "segs": L.segs,
                            "parent": L.parent.name if L.parent is not None else ""} for L in self._audio],
                "places": dict(self._audio_places.get(self._mix_id) or {})}

    # ------------------------------------------------------------------ for the test script

    @Slot(result="QVariantList")
    def debugRows(self):
        """A plain snapshot of the rows (used by the tests)."""
        return [dict(r.state, **r.static) for r in self._all_rows()]

    @Slot(bool, result="QVariantMap")
    def pollStats(self, reset):
        """How long the polls took since the last reset: count, average and longest in ms (used
        by the tests)."""
        n, total, top = self._poll_stats
        if reset:
            self._poll_stats = (0, 0.0, 0.0)
        return {"count": n, "avgMs": round(total / n, 2) if n else 0.0, "maxMs": round(top, 2)}

    @Slot()
    def refreshNow(self):
        """Poll now instead of on the next tick (used by the tests)."""
        self._poll()
