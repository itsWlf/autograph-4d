"""Backend of the Outliner panel, an alternative to Autograph's Timeline.

Left: the layers of one composition as a tree (a layer sits below the layer it is parented
to), with the timeline's per-layer switches. Right: one strip per layer on a time axis, and
below an opened "key folder" one row per keyframed parameter with its keyframes.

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
"""
import json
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

POLL_MS = 150
INV = Autograph.KeyFrame.InvalidTime
ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
FLAGS = {"visible": "visible", "solo": "solo", "locked": "locked", "threeD": "enable3D"}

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
CURVE_PUSH_GAP = 4          # polls between two pushes of the curve rows (curve mode)
MAX_KEY_ROWS = 60
# Row ids: a layer row is uid * ROW_ID_STRIDE, its key rows follow it (+ 1 + index), so
# MAX_KEY_ROWS must stay below the stride.
ROW_ID_STRIDE = 1000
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


class _Layer:
    """One layer of the shown composition as the Outliner sees it: its tree place, real
    parent, strip and keyframed values (rebuilt by _refresh_layers)."""
    __slots__ = ("uid", "layer", "name", "parent", "real", "differs", "unlinked", "kids", "depth", "index", "keyed", "keyed_params",
                 "a", "scale", "segs", "local_keys", "last")

    def __init__(self, uid, layer):
        self.uid = uid
        self.layer = layer
        self.name = ""
        self.parent = None          # _Layer: the parent in the tree
        self.real = None            # _Layer: the layer it is really parented to
        self.differs = False        # follows another layer than its tree parent (or none)
        self.unlinked = False       # placed below a layer it should follow but is not linked to
        self.kids = []
        self.depth = 0
        self.index = 0              # place in the composition's stack, 0 = bottom
        self.keyed = False
        self.keyed_params = []      # [(label, Param)]
        self.a = 0.0                # comp time of layer time 0
        self.scale = 1.0            # comp seconds per layer second
        self.segs = []              # visible ranges in comp time
        self.local_keys = []        # [(layer time, bool)] of animatedVisibility
        self.last = False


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

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = RowModel(self)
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
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties for QML

    rows = Property(QObject, lambda self: self._rows, constant=True)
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
        self._comp_objs = {}
        self._compositions = []
        self._layers = []
        self._by_uid = {}
        self._sel = []
        self._key_sel = set()
        self._marquee_base = None
        self._pending_comp = None
        self._viewer_want = None
        self._drag = None
        self._keep = []
        self._row_sig = None
        self._rows.reset([])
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
                 "sectionWidths": dict(self._sec_widths)}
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
        known = [x[0] for x in SECTIONS]
        got = []
        for e in data.get("sections") or []:
            try:
                if e[0] in known and e[0] not in [g[0] for g in got]:
                    got.append([e[0], bool(e[1]) or not self._section(e[0])[3]])
            except Exception:
                pass
        # a section this version has and the saved data has not: shown, right behind the one
        # it follows by default
        for k, sid in enumerate(known):
            if sid not in [g[0] for g in got]:
                before = [g[0] for g in got]
                at = before.index(known[k - 1]) + 1 if k > 0 and known[k - 1] in before else len(got)
                got.insert(at, [sid, True])
        self._sections = got
        self._sec_widths = {}
        widths = data.get("sectionWidths")
        for sid, w in (widths.items() if isinstance(widths, dict) else []):
            sec = self._section(sid)
            try:
                if sec is not None and sec[5]:
                    self._sec_widths[sid] = max(sec[5][0], min(sec[5][1], float(w)))
            except (TypeError, ValueError):
                pass
        self.changed.emit()

    # ------------------------------------------------------------------ sections of a row

    @staticmethod
    def _section(sid):
        return next((x for x in SECTIONS if x[0] == sid), None)

    def _section_list(self):
        return [{"id": i, "title": self._section(i)[1], "width": self._sec_widths.get(i, self._section(i)[2]),
                 "icon": self._section(i)[4], "resizable": bool(self._section(i)[5])}
                for i, on in self._sections if on]

    sections = Property("QVariantList", lambda self: self._section_list(), notify=changed)

    @Slot(result="QVariantList")
    def sectionMenu(self):
        """The list behind a right click on the titles above the rows: every section, checked
        when shown. The tree itself cannot be hidden."""
        return [{"id": i, "label": self._section(i)[1], "checked": bool(on), "off": not self._section(i)[3]}
                for i, on in self._sections]

    @Slot(str, result="QVariantList")
    def toggleSection(self, sid):
        """Show or hide a section of the rows. Returns the menu as it is now."""
        for e in self._sections:
            if e[0] == sid and self._section(sid)[3]:
                e[1] = not e[1]
                self.changed.emit()
        return self.sectionMenu()

    @Slot(str, float)
    def setSectionWidth(self, sid, width):
        """The width of a section that can be resized, in unscaled pixels."""
        sec = self._section(sid)
        if sec is None or not sec[5]:
            return
        w = max(sec[5][0], min(sec[5][1], float(width)))
        if abs(w - self._sec_widths.get(sid, sec[2])) > 0.5:
            self._sec_widths[sid] = w
            self.changed.emit()

    @Slot(str, int)
    def moveSection(self, sid, to):
        """Put a section at place `to` among the shown ones."""
        cur = next((e for e in self._sections if e[0] == sid), None)
        if cur is None:
            return
        shown = [e for e in self._sections if e[1] and e is not cur]
        hidden = [e for e in self._sections if not e[1] and e is not cur]
        to = max(0, min(len(shown), int(to)))
        shown.insert(to, cur)
        new = shown + hidden
        if [e[0] for e in new] != [e[0] for e in self._sections]:
            self._sections = new
            self.changed.emit()

    def save_project(self):
        """What the project file keeps: the tree places that are not the real parents (shared
        with the Attributes panel, ap_parent.PLACES), the folded layers, and the composition
        shown. (The layer order is the render order, which the project holds itself.)"""
        state = {"collapsed": sorted(self._collapsed)}
        state.update(ap_parent.save())      # "organised", "resetParent", "inheritDimension", "unlinked"
        if self._comp_id:
            state["composition"] = self._comp_id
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
            self._guard("poll", self._poll_impl)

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
            self._collapsed = set(str(x) for x in data.get("collapsed") or [])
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
        self._refresh_rows()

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
            for win in QGuiApplication.topLevelWindows():
                root = win.property("contentItem")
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
                if tls:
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
        self._layers, self._by_uid, self._uids, self._sel = [], {}, {}, []
        self._key_sel = set()
        self._3d_prev, self._parents_prev, self._ghost_watch = {}, None, None
        self._row_sig = None
        self._drag = None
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
        return bool(_val(L.layer.param("locked"), False))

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
            if self._layers:
                self._layers, self._by_uid = [], {}
            return
        raw = list(comp.getLayers())
        known = {id(L.layer): L for L in self._layers}
        items = []
        for i, layer in enumerate(raw):
            L = known.get(id(layer))
            if L is None or L.layer is not layer:
                uname = layer.getUniqueName()
                uid = self._uids.get(uname)
                if uid is None:
                    self._uid += 1
                    uid = self._uids[uname] = self._uid
                L = _Layer(uid, layer)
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
        by_name = {L.layer.getUniqueName(): L for L in items}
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
        self._by_uid = {L.uid: L for L in flat}
        tl = self._tl
        for L in flat:
            self._guard("strip", self._read_strip, L, tl)

    def _read_strip(self, L, tl):
        """Read a layer's bar: where its time 0 sits in the composition and how fast its time
        runs (asked from the Timeline for two points), and the ranges in which it is visible,
        from the on / off keyframes of its animatedVisibility Param."""
        vis = L.layer.param("animatedVisibility")
        if vis is None:
            L.segs, L.local_keys = [], []
            return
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
            if _val(vis, True):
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
            if L is not None:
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
            if L is None:
                continue
            if L.layer.getUniqueName() not in self._keys_open:
                # closed key rows are only rescanned now and then
                L.keyed_params = self._guard("keyed params", self._keyed_params, L.layer) or []
                L.keyed = bool(L.keyed_params)
            for k, (_label, p) in enumerate(L.keyed_params[:MAX_KEY_ROWS]):
                if self._curve_pick and L.uid * ROW_ID_STRIDE + 1 + k not in self._curve_pick:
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

    def _walk_keyed(self, owner, prefix, out, depth=0):
        """Collect (label, Param) of every keyframed value below an Effect."""
        if owner is None or depth > 6 or len(out) >= MAX_KEY_ROWS:
            return
        remap = bool(_val(owner.param("enableTimeRemap"), False))

        def visit(p, label, d):
            """Collect p when it has keyframes, else look at the Params below it."""
            if len(out) >= MAX_KEY_ROWS or d > 8:
                return
            name = p.getUniqueName()
            if name == "animatedVisibility" or (name == "timeRemap" and not remap):
                return      # the strip itself; the default curve of a time remap that is off
            try:
                keyed = bool(p.hasKeyFrames())
            except Exception:
                keyed = False
            here = (label + " > " if label else "") + (p.getDisplayName() or name)
            if keyed:
                out.append((here, p))
                return
            for kid in _children(p):
                visit(kid, here if _cls(p) not in ("FormParam",) else label, d + 1)
        for form in owner.getForms():
            for p in _children(form):
                visit(p, prefix, 0)

    def _keyed_params(self, layer):
        """Every keyframed value of a layer, as (label, Param): its own Params, and those of its
        source generator and of the modifiers on its source."""
        out = []
        self._walk_keyed(layer, "", out)
        src = layer.param("source")
        if src is not None:
            try:
                gen = src.getGeneratorEffect(0)
                if gen is not None and gen.getDisplayName():
                    self._walk_keyed(gen, gen.getDisplayName(), out, 1)
                for mod in src.getModifiersList(0).getModifiers():
                    self._walk_keyed(mod, mod.getDisplayName(), out, 1)
            except Exception:
                log("outliner: keyed params of the source failed:\n" + traceback.format_exc())
        # The layer's visibility. Its two default keyframes are just the strip's ends, so alone
        # they do not make the layer "keyframed"; with other rows, or more keys, it is listed.
        try:
            vis = layer.param("animatedVisibility")
            n = vis.getCurve(0).getKeyFrameCount() if vis is not None else 0
            if n > 2 or (n > 0 and out):
                out.insert(0, ("Visible", vis))
        except Exception:
            pass
        return out

    def _scan_keys(self):
        """Searching every layer for keyframes each poll is too slow: a few layers per poll,
        and the layers whose key folder is open every time."""
        if not self._layers or self._drag is not None:
            return
        todo = [L for L in self._layers if L.layer.getUniqueName() in self._keys_open]
        n = len(self._layers)
        for k in range(min(KEY_SCAN_PER_POLL, n)):
            L = self._layers[(self._scan_at + k) % n]
            if L not in todo:
                todo.append(L)
        self._scan_at = (self._scan_at + KEY_SCAN_PER_POLL) % max(1, n)
        for L in todo:
            found = self._guard("keyed params", self._keyed_params, L.layer) or []
            L.keyed_params = found
            L.keyed = bool(found)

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
        layer = L.layer
        color = "#808080"
        try:
            c = layer.param("uiColor").getValues(INV)
            color = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(float(x) * 255)))) for x in c[:3])
        except Exception:
            pass
        uname = layer.getUniqueName()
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

    def _value_now(self, p, default=None):
        """A Param's first value as it is at the current time. A keyframed Param has to be
        asked at a time (in its own time, which a layer's offset shifts); asked for its
        constant it answers with a value that is not the one on screen."""
        try:
            if self._tl is not None and p.hasKeyFrames():
                return p.getValues(self._tl.mapTimelineToParamTime(p, self._time))[0]
        except Exception:
            pass
        return _val(p, default)

    def _visible_layers(self):
        """The layers to show, in order: without the children of folded layers, and with a
        filter on, only the matches and the layers they hang below."""
        text = self._filter.strip().lower()
        out = []
        hidden_below = None
        for L in self._layers:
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
            if L.layer.getUniqueName() in self._collapsed and L.kids:
                hidden_below = L.depth
        return out

    def _refresh_rows(self):
        """Build the rows: one per visible layer, followed by one per keyframed value when the
        layer's key rows are open. The model is reset only when the rows themselves changed;
        otherwise each row just gets its new state."""
        flat = []
        for L in self._visible_layers():
            # tree lines: for each ancestor level, whether a line continues below this row
            lines, p = [], L
            while p.parent is not None:
                lines.append(not p.last)
                p = p.parent
            flat.append(("layer", L, None, L.uid * ROW_ID_STRIDE, tuple(reversed(lines))))
            if L.layer.getUniqueName() in self._keys_open:
                for k, (label, p) in enumerate(L.keyed_params[:MAX_KEY_ROWS]):
                    flat.append(("key", L, (label, p), L.uid * ROW_ID_STRIDE + 1 + k, ()))
        sig = tuple((kind, rid, L.depth, L.last, lines, extra[0] if extra else "") for kind, L, extra, rid, lines in flat)
        if sig != self._row_sig:
            self._row_sig = sig
            rows = []
            for kind, L, extra, rid, lines in flat:
                static = {"id": rid, "kind": kind, "uid": L.uid, "depth": L.depth, "last": L.last, "lines": list(lines),
                          "label": extra[0] if extra else ""}
                row = Row(rid, kind, L.depth, None, str(rid), static)
                row.params = [L, extra[1] if extra else None]
                row.state = self._row_state(row)
                rows.append(row)
            self._rows.reset(rows)
            self.changed.emit()
            return
        for i, row in enumerate(self._rows.rows):
            _kind, L, extra, _rid, _lines = flat[i]
            row.params = [L, extra[1] if extra else None]
            state = self._row_state(row)
            if state != row.state:
                row.state = state
                self._rows.touch(i, RowModel.StateRole)

    def _row_state(self, row):
        """The state of a row: a layer's, or for a key row the times of its keyframes and which
        are selected."""
        L, p = row.params
        if row.kind == "layer":
            return self._guard("layer state", self._layer_state, L) or {}
        times = self._guard("key times", self._key_times, L, p) or []
        return {"times": times, "selected": L.uid in self._sel, "picked": row.id in self._curve_pick,
                "sel": [t for t in times if (row.id, round(t, 5)) in self._key_sel]}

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
        """Double click on a layer that shows a composition: go into that composition."""
        L = self._by_uid.get(uid)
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
        """Show only layers that have keyframes."""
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
        order = [L.uid for L in self._visible_layers()]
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
        self._push_selection()
        self.changed.emit()
        self._refresh_rows()

    @Slot()
    def clearSelection(self):
        """Deselect every layer and keyframe."""
        self._sel = []
        self._key_sel = set()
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
        """Select every visible layer."""
        self._sel = [L.uid for L in self._visible_layers()]
        self._key_sel = set()
        self._push_selection()
        self.changed.emit()
        self._refresh_rows()

    @Slot(int)
    def toggleExpanded(self, uid):
        """Fold or unfold a layer's children."""
        L = self._by_uid.get(uid)
        if L is not None:
            self._collapsed.symmetric_difference_update({L.layer.getUniqueName()})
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
        parent. Returns the row to bring into view, or -1."""
        vis = self._visible_layers()
        order = [L.uid for L in vis]
        if not order:
            return -1
        cur = self._sel[-1] if self._sel and self._sel[-1] in order else None

        def row_of(uid):
            for i, row in enumerate(self._rows.rows):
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
        name = lambda L: L.layer.getUniqueName()
        me = self._by_uid[cur]
        if key == "right":
            closed = [L for L in chosen if L.kids and name(L) in self._collapsed]
            keys = [L for L in chosen if not L.kids and L.keyed and name(L) not in self._keys_open]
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
        """Open or close a layer's key rows (the rows with its keyframed values)."""
        L = self._by_uid.get(uid)
        if L is None:
            return
        name = L.layer.getUniqueName()
        self._keys_open.symmetric_difference_update({name})
        if name in self._keys_open:
            L.keyed_params = self._guard("keyed params", self._keyed_params, L.layer) or []
            L.keyed = bool(L.keyed_params)
        self._refresh_rows()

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
        pname = FLAGS.get(flag)
        L = self._by_uid.get(uid)
        if pname is None or L is None:
            return
        cur = _val(L.layer.param(pname), False)
        if flag == "threeD":
            cur = ap_parent.wants_3d(self._comp, L.layer)      # a switch may still be waiting

        def run():
            for x in self._scope(uid):
                p = x.layer.param(pname)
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
        if L is None or flag not in ("visible", "solo", "locked"):
            return False
        cur = bool(_val(L.layer.param(FLAGS[flag]), False))
        if flag == "visible":
            g = _guide_param(L.layer)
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
        todo = [x for x in self._layers if self._below(x, L)] if deep else [L]
        for x in todo:
            try:
                p = x.layer.param(FLAGS[flag])
                if p is None:
                    continue
                on = value[0] if flag == "visible" else value
                if bool(_val(p, False)) != on:
                    p.setValue(on, INV, 0, True)
                if flag == "visible" and value[1] is not None:      # an Alt press: guide on or off
                    g = _guide_param(x.layer)
                    if g is not None and bool(_val(g, False)) != value[1]:
                        g.setValue(value[1], INV, 0, True)
            except Exception:
                log("outliner: switch drag failed:\n%s" % traceback.format_exc())

    @Slot(int, int)
    def flagPaintRange(self, first, last):
        """The drag started on a switch passed the rows first..last of the list (by index, so
        rows that are scrolled out of sight count too): their layers take the same value."""
        if self._paint is None:
            return
        rows = self._rows.rows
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
        layers = [L.layer for L in self._unlocked(chosen, "removed")]
        if comp is None or not layers:
            return

        def run():
            for layer in layers:
                comp.removeLayer(layer, True)
        self._macro("Outliner: remove layers", run)
        self._sel = []
        self._poll()

    @Slot(int)
    def moveInRender(self, step):
        """The two arrows of the toolbar: selected layers one place up (+1) or down (-1) in
        the render order. The rows follow: brothers are listed in render order."""
        comp = self._comp
        chosen = [self._by_uid[u] for u in self._sel if u in self._by_uid]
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
        names = [L.layer.getUniqueName() for L in self._layers]
        block = []
        for m in moving:
            block.extend(L.layer.getUniqueName() for L in self._layers if below(L, m))
        rest = [n for n in names if n not in block]
        if where == "end" or target is None:
            at = len(rest)
        else:
            at = rest.index(target.layer.getUniqueName())
            if where != "before":
                # after the target and everything below it
                sub = [L.layer.getUniqueName() for L in self._layers if below(L, target)]
                at = max(rest.index(n) for n in sub if n in rest) + 1
        order = rest[:at] + block + rest[at:]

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
            self._collapsed.discard(target.layer.getUniqueName())
        if drag_uid not in self._sel:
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
        scope = [L for L in self._unlocked(self._scope(uid), "given another source") if L.layer.param("source") is not None]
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
        if L is None:
            return
        layers = [self._by_uid[u].layer for u in self._sel if u in self._by_uid] if uid in self._sel else [L.layer]
        ap_backend.DRAGGED["layers"] = layers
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
        if L is None:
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
        elif arg == "unparent":
            scope = self._unlocked(self._scope(uid), "moved in the tree")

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
            self._sel = [x.uid for x in self._layers if self._below(x, L) and x is not L]
            self._push_selection()
            self.changed.emit()
        elif arg in ("up", "down"):
            self.moveInRender(1 if arg == "up" else -1)
        elif arg in ("start", "trimIn", "trimOut"):
            self._strip_to_playhead(uid, arg)
        elif arg == "reveal" and self._tl is not None:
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
        for L in self._layers:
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
        scope = self._unlocked(self._scope(uid), "moved or trimmed")
        if self._by_uid[uid] not in scope:
            return
        snap = []
        for L in scope:
            self._guard("strip", self._read_strip, L, self._tl)
            off = L.layer.param("time_offset")
            snap.append({"L": L, "offset": float(_val(off, 0.0) or 0.0), "a": L.a, "segs": [list(s) for s in L.segs],
                         "keys": list(L.local_keys), "in": None, "out": None})
        self._drag = {"mode": mode, "items": snap, "lead": self._by_uid[uid], "points": self._snap_points(scope)}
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
            self._guard("strip drag", self._apply_strip, it, mode, dt)
        for it in drag["items"]:
            self._guard("strip", self._read_strip, it["L"], self._tl)
        self._refresh_rows()

    def _apply_strip(self, it, mode, dt):
        """Apply a drag of dt seconds to one layer's bar: "move" shifts its time offset, the
        other modes move the keyframe at its start or end. Works from the values the layer had
        when the drag began, so that it can be called for every mouse move."""
        L = it["L"]
        layer = L.layer
        if mode == "move":
            off = layer.param("time_offset")
            if off is None:
                return
            # comp time = layer time - offset (speed 1); checked after setting, corrected once
            off.setValue(it["offset"] - dt, INV, 0, True)
            if abs(dt) > 1e-9 and self._tl is not None:
                vis = layer.param("animatedVisibility")
                got = float(self._tl.mapParamToTimelineTime(vis, 0.0)) - it["a"]
                if abs(got - dt) > 1e-6 and abs(got) > 1e-9:
                    off.setValue(it["offset"] - dt * (dt / got), INV, 0, True)
            return
        vis = layer.param("animatedVisibility")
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
        drag, self._drag = self._drag, None
        self._set_snap(NO_SNAP)
        if drag is not None and drag.get("macro"):
            try:
                self._project.endUndoMacro()
            except Exception:
                pass
        self._poll()

    # ------------------------------------------------------------------ slots: keyframes

    @Slot(int, float, float)
    def moveKey(self, rid, old_time, new_time):
        """A keyframe of a key row was dragged from old_time to new_time (comp seconds). When
        it is one of the selected keyframes, all of them move by the same amount."""
        rid = int(rid)
        dt = self._frame(float(new_time)) - float(old_time)
        if abs(dt) < 1e-9:
            return
        dragged = (rid, round(float(old_time), 5))
        targets = set(self._key_sel) if dragged in self._key_sel else {dragged}
        rows = {r.id: r for r in self._rows.rows if r.kind == "key"}
        locked = False
        moved = set()
        macro = False
        try:
            self._project.beginUndoMacro("Outliner: move keyframes")
            macro = True
        except Exception:
            pass
        # the far end first, so that a keyframe never lands on one that has yet to move
        for krid, t in sorted(targets, key=lambda k: k[1], reverse=dt > 0):
            row = rows.get(krid)
            if row is None:
                continue
            L, p = row.params
            if self._locked(L):
                locked = True
                continue
            scale = L.scale or 1.0

            def run():
                """Move the keyframe at time t, in every dimension that has one there."""
                dims = int(getattr(p, "numDimensions", 1) or 1)
                for d in range(max(1, dims)):
                    try:
                        curve = p.getCurve(d)
                    except Exception:
                        break
                    for k in list(curve.getKeyFrames()):
                        if abs(L.a + scale * float(k.time) - t) < 2e-5:
                            _move_key(curve, float(k.time), (t + dt - L.a) / scale)
            self._guard("moveKey", run)
            moved.add((krid, round(t + dt, 5)))
        if macro:
            self._guard("moveKey", self._project.endUndoMacro)
        if locked:
            self.message.emit("Keyframes of locked layers cannot be moved. Unlock them first.")
        if dragged in self._key_sel:
            self._key_sel = moved
        self._refresh_rows()

    # ------------------------------------------------------------------ for the test script

    @Slot(result="QVariantList")
    def debugRows(self):
        """A plain snapshot of the rows (used by the tests)."""
        return [dict(r.state, **r.static) for r in self._rows.rows]

    @Slot()
    def refreshNow(self):
        """Poll now instead of on the next tick (used by the tests)."""
        self._poll()
