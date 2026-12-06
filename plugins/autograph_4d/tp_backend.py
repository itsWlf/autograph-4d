"""Backend of the Tool Settings panel: the settings of the viewer's tools in a panel of their own.

Two very different halves:

1. The viewer's tools and their options have no Python API. They exist as QML items of the
   Viewer panel: one ViewerToolButton per tool, and the option controls of the tool that is
   ACTIVE (objectName "<Tool>ToolUI_<what>"). This backend only finds those items and hands
   them to QML (``toolButtons``, ``controls``); qml/ToolPanel.qml reads their properties and
   calls ``click()`` on them. Buttons and checkable buttons obey ``click()``; the tools'
   dropdowns cannot be set from a plugin, so those are shown read-only.
2. The Align tab is our own arithmetic on the layers' bounding boxes, because the Layout
   tool's two dropdowns (frame, edge) could not be driven. It reproduces what the tool's 22
   buttons do with frame "composition" and edge "centered" (measured against the tool itself)
   and adds the other frames and edges.
"""
import math
import time
import traceback

import Autograph
from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

import ap_native
from ap_log import log

POLL_MS = 250
SCAN_SECONDS = 1.5
INV = Autograph.KeyFrame.InvalidTime
TABS = ["selected", "color", "text", "anchor", "align"]
FRAMES = ["composition", "selection", "activeLayer"]
EDGES = ["interior", "exterior", "centered"]
# A control only one tool has -> that tool is the active one.
TOOL_MARKS = (("Transform2DToolUI_snapToPixels", "select"), ("ShapeToolUI_fillColor", "pen"), ("TextToolUI_newTextOption", "text"),
              ("LayoutToolUI_alignLeft", "layout"), ("MotionPathToolUI_easeInSB", "motion"), ("Transform3DToolUI_space", "select3d"))
PARENT_CLASSES = ("Transform2DParam",)
MAX_PARENT_DEPTH = 30       # parent levels followed at most: guards against a parent loop


def _alive(obj):
    """True while an Autograph object is still part of the project (a removed one has an empty
    unique name)."""
    try:
        return obj is not None and obj.getUniqueName() != ""
    except Exception:
        return False


def _mat(pos, rot, scale, anchor):
    """2D affine [a, b, c, d, tx, ty] of a layer transform: a point x goes to
    pos + R * S * (x - anchor)."""
    th = math.radians(rot)
    cs, sn = math.cos(th), math.sin(th)
    a, b, c, d = cs * scale[0], sn * scale[0], -sn * scale[1], cs * scale[1]
    return [a, b, c, d, pos[0] - (a * anchor[0] + c * anchor[1]), pos[1] - (b * anchor[0] + d * anchor[1])]


class Backend(QObject):
    changed = Signal()          # tab, switches, selection summary
    toolsChanged = Signal()     # the native items were looked up again
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._active = True
        self._tab = "align"
        self._follow = True
        self._locked = False
        self._frame = "composition"
        self._edge = "centered"
        self._buttons = []          # the viewer's tool buttons (QML items of Autograph)
        self._bar = None            # the viewer's tool options bar
        self._controls = {}         # objectName -> native control of the active tool
        self._ctl_sig = None
        self._active_tool = ""
        self._serial = 0
        self._scan_at = 0.0
        self._host = None           # the Inspector's items, for the Text tab's native tree
        self._docks = []
        self._count = 0             # selected layers the Align tab can move
        self._text_layer = ""       # unique name of the selected layer when its source is a Text
        self._has_viewer = True
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ------------------------------------------------------------------ properties for QML

    def _set_active(self, v):
        """QML says whether the panel is on screen; a hidden panel does not poll, and looks at
        once when it is shown again."""
        if bool(v) != self._active:
            self._active = bool(v)
            if self._active:
                self._scan_at = 0.0
                self._poll()

    active = Property(bool, lambda self: self._active, _set_active, notify=changed)

    def _set_tab(self, v):
        if v in TABS and v != self._tab:
            self._tab = v
            self.changed.emit()

    def _set_follow(self, v):
        if bool(v) != self._follow:
            self._follow = bool(v)
            self.changed.emit()

    def _set_locked(self, v):
        if bool(v) != self._locked:
            self._locked = bool(v)
            self.changed.emit()

    def _set_frame(self, v):
        if v in FRAMES and v != self._frame:
            self._frame = v
            self.changed.emit()

    def _set_edge(self, v):
        if v in EDGES and v != self._edge:
            self._edge = v
            self.changed.emit()

    tab = Property(str, lambda self: self._tab, _set_tab, notify=changed)
    # follow: the tab follows the viewer's active tool, and choosing a tab switches the tool.
    follow = Property(bool, lambda self: self._follow, _set_follow, notify=changed)
    # locked: the tab stays where it is whatever the viewer's tool does.
    locked = Property(bool, lambda self: self._locked, _set_locked, notify=changed)
    frame = Property(str, lambda self: self._frame, _set_frame, notify=changed)
    edge = Property(str, lambda self: self._edge, _set_edge, notify=changed)
    layerCount = Property(int, lambda self: self._count, notify=changed)
    textLayer = Property(str, lambda self: self._text_layer, notify=changed)
    hasViewer = Property(bool, lambda self: self._has_viewer, notify=toolsChanged)

    toolButtons = Property("QVariantList", lambda self: [b for b in self._buttons if ap_native.alive(b)], notify=toolsChanged)
    controls = Property("QVariantMap", lambda self: {k: v for k, v in self._controls.items() if ap_native.alive(v)}, notify=toolsChanged)
    activeTool = Property(str, lambda self: self._active_tool, notify=toolsChanged)
    toolSerial = Property(int, lambda self: self._serial, notify=toolsChanged)
    nativeHost = Property(QObject, lambda self: self._host if ap_native.alive(self._host) else None, notify=toolsChanged)
    nativeDocks = Property("QVariantList", lambda self: [d for d in self._docks if ap_native.alive(d)], notify=toolsChanged)

    # ------------------------------------------------------------------ lifetime and persistence

    def release_handles(self):
        """Drop everything that belongs to Autograph (called when the project closes)."""
        self._buttons, self._bar, self._controls = [], None, {}
        self._ctl_sig = None
        self._active_tool = ""
        self._host, self._docks = None, []
        self._count = 0
        self._text_layer = ""
        self._serial += 1
        self.toolsChanged.emit()
        self.changed.emit()

    def shutdown(self):
        """Autograph is quitting: stop polling, then drop the handles."""
        self._timer.stop()
        self.release_handles()

    def save_state(self):
        """What the workspace keeps for this panel: the chosen tab and the Align tab's choices."""
        return {"tab": self._tab, "follow": self._follow, "locked": self._locked, "frame": self._frame, "edge": self._edge}

    def load_state(self, data):
        """Take that state back; values the panel does not know are ignored."""
        data = data or {}
        if data.get("tab") in TABS:
            self._tab = data["tab"]
        if data.get("frame") in FRAMES:
            self._frame = data["frame"]
        if data.get("edge") in EDGES:
            self._edge = data["edge"]
        self._follow = bool(data.get("follow", True))
        self._locked = bool(data.get("locked", False))
        self.changed.emit()

    # ------------------------------------------------------------------ polling

    def _guard(self, what, fn, *args):
        """Call fn(*args); an exception is logged and None returned, so that one failing read
        does not stop the panel."""
        try:
            return fn(*args)
        except Exception:
            log("tool panel: %s failed:%s%s" % (what, chr(10), traceback.format_exc()))
            return None

    def _poll(self):
        """The timer's tick. Nothing in it may raise: an exception in a timer callback is lost."""
        if self._active:
            self._guard("poll", self._poll_impl)

    def _poll_impl(self):
        """One tick: look the viewer's tool items up again now and then (Autograph rebuilds
        them), see which tool is active, and count the selected layers."""
        project = Autograph.app.getActiveProject()
        if project is None or project.isClosingProject():
            if self._buttons or self._controls:
                self.release_handles()
            return
        if project.loadingSerialization:
            return
        now = time.monotonic()
        if now >= self._scan_at or not self._buttons or not ap_native.alive(self._bar):
            self._scan_at = now + SCAN_SECONDS
            self._scan()
        self._refresh_controls()
        self._refresh_selection(project)

    def _scan(self):
        """Look Autograph's own items up again: they are rebuilt when a panel is."""
        items = ap_native.window_items()
        buttons, bar = ap_native.find_viewer_tools(items)
        host, docks = ap_native.find_inspector(items)
        same = (len(buttons) == len(self._buttons) and all(a is b for a, b in zip(buttons, self._buttons)) and bar is self._bar
                and host is self._host and len(docks) == len(self._docks) and all(a is b for a, b in zip(docks, self._docks)))
        if not same:
            self._buttons, self._bar, self._host, self._docks = buttons, bar, host, docks
            self._has_viewer = bool(buttons) and bar is not None
            self._ctl_sig = None
            self._serial += 1
            self.toolsChanged.emit()

    def _refresh_controls(self):
        """Collect the option controls of the active tool (the named items in the viewer's
        options bar) and work out which tool they belong to. QML is only told when the set of
        controls changed."""
        layout = None
        if ap_native.alive(self._bar):
            try:
                layout = self._bar.property("activeToolOptionsLayout")
            except Exception:
                layout = None
        named = ap_native.named_children(layout) if layout is not None else {}
        sig = (id(layout), tuple(sorted(named)))
        if sig == self._ctl_sig:
            return
        self._ctl_sig = sig
        self._controls = named
        self._active_tool = next((tool for mark, tool in TOOL_MARKS if mark in named), "")
        self._serial += 1
        self.toolsChanged.emit()

    def _timeline(self, project=None):
        """The Timeline panel that was used last: it knows the selection, the composition and
        the time."""
        project = project or Autograph.app.getActiveProject()
        return project.getLastFocusedTimelinePanel() if project is not None else None

    def _selected_layers(self, project=None):
        """The Layer2D objects selected in the last focused Timeline, without duplicates."""
        tl = self._timeline(project)
        out = []
        if tl is None:
            return out
        for r in tl.getSelectedRows():
            eff = r.model[0]
            if isinstance(eff, Autograph.Layer2D) and _alive(eff) and not any(eff is o for o in out):
                out.append(eff)
        return out

    def _refresh_selection(self, project):
        """How many layers are selected, and whether the last one is a text layer (for the Text
        tab)."""
        layers = self._guard("selection", self._selected_layers, project) or []
        text = ""
        if layers:
            try:
                gen = layers[-1].param("source").getGeneratorEffect(0)
                if isinstance(gen, Autograph.TextGenerator):
                    text = layers[-1].getUniqueName()
            except Exception:
                pass
        if len(layers) != self._count or text != self._text_layer:
            self._count, self._text_layer = len(layers), text
            self.changed.emit()

    @Slot()
    def refreshNow(self):
        """Read the native items again right away (after QML clicked a tool button)."""
        self._guard("refresh", self._refresh_controls)

    @Slot()
    def rescan(self):
        """Look for the viewer's tool items now (used by the test)."""
        self._scan_at = 0.0
        self._poll()

    # ------------------------------------------------------------------ Align tab: our own arithmetic

    def _time(self, tl, param):
        """The current time in the Param's own time (a layer's offset shifts it)."""
        try:
            return tl.mapTimelineToParamTime(param, tl.timecodeToSeconds(tl.currentTime))
        except Exception:
            return 0.0

    def _is_2d(self, layer):
        """True for a 2D layer; Align leaves 3D layers alone."""
        try:
            e3 = layer.param("enable3D")
            if e3 is not None and bool(e3.getValues(INV)[0]):
                return False
            return type(layer.param("transform")).__name__ == "Transform2DParam"
        except Exception:
            return False

    def _box(self, tl, layer):
        """[left, bottom, right, top] of the layer itself in the composition (y up)."""
        t = self._time(tl, layer.param("transform").position)
        b = [float(x) for x in layer.getBoundingBox(Autograph.Layer2D.BBoxType.SourceWithEffects, t)]
        if b[2] <= b[0] and b[3] <= b[1]:
            return None
        return b

    def _parent_transform(self, layer):
        """The transform Param the layer is parented to, or None."""
        try:
            tr = layer.param("transform")
            for mod in tr.getModifiersList(0).getModifiers():
                link = mod.param("parent")
                if link is None:
                    continue
                drv = link.getDriverParam(0)
                if drv and drv[0] is not None:
                    return drv[0]
        except Exception as e:
            log("tool panel: reading a layer's parent failed (taken as none): %s" % e)
        return None

    def _parent_linear(self, layer, depth=0):
        """[a, b, c, d] of the parents above the layer (identity without a parent): a move
        wanted in the composition has to be divided by it."""
        ident = [1.0, 0.0, 0.0, 1.0]
        if depth > MAX_PARENT_DEPTH:
            return ident
        tr = layer.param("transform")
        if tr is None:
            return ident
        try:
            for mod in tr.getModifiersList(0).getModifiers():
                link = mod.param("parent")
                if link is None:
                    continue
                drv = link.getDriverParam(0)
                ptr = drv[0] if drv else None
                if ptr is None or type(ptr).__name__ not in PARENT_CLASSES:
                    continue
                m = _mat([0.0, 0.0], float(ptr.rotation.getValues(INV)[0]), ([float(x) for x in ptr.scale.getValues(INV)] * 2)[:2], [0.0, 0.0])
                up = self._parent_linear(ptr.getParentEffect(), depth + 1)
                return [up[0] * m[0] + up[2] * m[1], up[1] * m[0] + up[3] * m[1], up[0] * m[2] + up[2] * m[3], up[1] * m[2] + up[3] * m[3]]
        except Exception as e:
            log("tool panel: reading a parent's rotation and scale failed (taken as none): %s" % e)
        return ident

    def _move(self, tl, layer, dx, dy):
        """Shift a layer by (dx, dy) in composition pixels. The shift is first turned into the
        parent's space (the inverse of the parent's rotation and scale), then added to the
        position: as a keyframe at the current time when the position is animated, else to its
        constant."""
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return
        a, b, c, d = self._parent_linear(layer)
        det = a * d - c * b
        if abs(det) > 1e-12:
            dx, dy = (d * dx - c * dy) / det, (-b * dx + a * dy) / det
        pos = layer.param("transform").position
        t = self._time(tl, pos)
        cur = [float(x) for x in pos.getValues(t)]
        for dim, delta in ((0, dx), (1, dy)):
            if abs(delta) > 1e-9:
                pos.setValue(cur[dim] + delta, t if pos.hasKeyFrames(dim) else INV, dim, True)

    @Slot(str)
    def align(self, op):
        """op: alignLeft / alignHCenter / alignRight / alignTop / alignVCenter / alignBottom,
        distHSpacing / distHCenter / distHLeft / distHRight, distVSpacing / distVCenter /
        distVBottom / distVTop, stackLeft / stackHCenter / stackRight, stackBottom /
        stackVCenter / stackTop, mirrorH / mirrorV. Acts on the selected 2D layers."""
        project = Autograph.app.getActiveProject()
        tl = self._timeline(project)
        if project is None or tl is None:
            return
        skipped = []

        def run():
            """The alignment itself. Collects the selected 2D layers with their bounding boxes,
            works out the frame they are aligned to (the composition, the last selected layer,
            or the box around all of them), computes one shift per layer along one axis, and
            applies them. A layer whose parent is moved too gets only the difference."""
            layers = []
            for layer in self._selected_layers(project):
                locked = layer.param("locked")
                if not self._is_2d(layer) or (locked is not None and bool(locked.getValues(INV)[0])):
                    skipped.append(layer.getDisplayName())
                    continue
                box = self._box(tl, layer)
                if box is None:
                    skipped.append(layer.getDisplayName())
                    continue
                layers.append([layer, box])
            if not layers:
                return
            comp = tl.activeComposition
            fmt = comp.getFormat() if comp is not None else (1920, 1080, 1.0)     # fallback: the Timeline shows no composition
            if self._frame == "composition":
                frame = [-fmt[0] / 2.0, -fmt[1] / 2.0, fmt[0] / 2.0, fmt[1] / 2.0]
                moving = layers
            elif self._frame == "activeLayer":
                frame = list(layers[-1][1])       # the layer selected last; it stays
                moving = layers[:-1] if op.startswith("align") else layers
            else:
                frame = [min(b[0] for _l, b in layers), min(b[1] for _l, b in layers), max(b[2] for _l, b in layers), max(b[3] for _l, b in layers)]
                moving = layers
            horizontal = op in ("alignLeft", "alignHCenter", "alignRight", "mirrorH", "stackLeft", "stackHCenter", "stackRight") or op.startswith("distH")
            lo, hi = (0, 2) if horizontal else (1, 3)       # indices of the near and far edge
            f0, f1 = frame[lo], frame[hi]
            moves = []                                      # (layer, delta along the axis)

            def size(b):
                return b[hi] - b[lo]

            def centre(b):
                return (b[lo] + b[hi]) / 2.0

            if op in ("alignLeft", "alignBottom", "alignRight", "alignTop"):
                near = op in ("alignLeft", "alignBottom")
                edge = f0 if near else f1
                for layer, b in moving:
                    if self._edge == "centered":
                        delta = edge - centre(b)
                    elif (self._edge == "interior") == near:
                        delta = edge - b[lo]            # the layer's near side on the edge
                    else:
                        delta = edge - b[hi]
                    moves.append((layer, delta))
            elif op in ("alignHCenter", "alignVCenter"):
                moves = [(layer, (f0 + f1) / 2.0 - centre(b)) for layer, b in moving]
            elif op in ("mirrorH", "mirrorV"):
                moves = [(layer, (f0 + f1) - 2.0 * centre(b)) for layer, b in moving]
            else:
                order = sorted(moving, key=lambda it: centre(it[1]))
                n = len(order)
                total = sum(size(b) for _l, b in order)
                if op in ("distHSpacing", "distVSpacing"):
                    gap = (f1 - f0 - total) / (n - 1) if n > 1 else 0.0
                    at = f0 if n > 1 else (f0 + f1 - total) / 2.0
                    for layer, b in order:
                        moves.append((layer, at - b[lo]))
                        at += size(b) + gap
                elif op.startswith("dist"):
                    # the layers' centres / near sides / far sides at equal steps inside the frame
                    which = {"distHCenter": "c", "distVCenter": "c", "distHLeft": "lo", "distVBottom": "lo", "distHRight": "hi", "distVTop": "hi"}[op]
                    for i, (layer, b) in enumerate(order):
                        want = f0 + (f1 - f0) * (i + 1) / (n + 1)
                        have = centre(b) if which == "c" else (b[lo] if which == "lo" else b[hi])
                        moves.append((layer, want - have))
                else:       # stack: side by side without gaps
                    if op in ("stackLeft", "stackBottom"):
                        at = f0
                    elif op in ("stackRight", "stackTop"):
                        at = f1 - total
                    else:
                        at = (f0 + f1 - total) / 2.0
                    for layer, b in order:
                        moves.append((layer, at - b[lo]))
                        at += size(b)
            began = False
            try:
                project.beginUndoMacro("Align layers")
                began = True
            except Exception as e:
                log("tool panel: no undo step for the alignment: %s" % e)
            # A layer whose parent (or grandparent...) is moved too is carried along by it:
            # take that off its own move.
            wanted = {layer.getUniqueName(): delta for layer, delta in moves}

            def carried(layer):
                """How far a layer is carried along by a parent that is moved in the same go."""
                up, guard = self._parent_transform(layer), 0
                while up is not None and guard < MAX_PARENT_DEPTH:
                    owner = up.getParentEffect()
                    if owner is None:
                        break
                    if owner.getUniqueName() in wanted:
                        return wanted[owner.getUniqueName()]
                    up, guard = self._parent_transform(owner), guard + 1
                return 0.0
            try:
                for layer, delta in moves:
                    delta -= carried(layer)
                    self._move(tl, layer, delta if horizontal else 0.0, 0.0 if horizontal else delta)
            finally:
                if began:
                    project.endUndoMacro()
        self._guard("align " + op, run)
        if skipped:
            self.message.emit("Not moved (3D, locked or empty): %s" % ", ".join(skipped[:4]))

    # ------------------------------------------------------------------ for the test script

    @Slot(result="QVariantMap")
    def debugState(self):
        """A plain snapshot of the panel's state, for the test."""
        return {"tab": self._tab, "follow": self._follow, "locked": self._locked, "frame": self._frame, "edge": self._edge,
                "tool": self._active_tool, "buttons": len(self._buttons), "controls": sorted(self._controls),
                "count": self._count, "textLayer": self._text_layer, "docks": len(self._docks)}
