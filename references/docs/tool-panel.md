# Tool Settings panel, and reaching the viewer's tools

> **Switched off since 2026-12-02** (the user's decision: not up to standard, because of the
> API limits described below). `init.py` registers the panel only when the environment
> variable `AG4D_TOOL_PANEL` is `1`; `tools\test-toolpanel.ps1` sets it for the test run.

What building `tp_backend.py` / `qml/ToolPanel.qml` taught. Read it before changing that panel,
or before anything that needs the viewer's tools, a tool's options, or aligning layers.
Evidence labels as in `references/AGENTS.md`; everything is **tested** in Autograph 2027.0.0 on
2026-11-30 unless a line says otherwise. Test: `tools\test-toolpanel.ps1`.

## The viewer's tools have no Python API

`probes/out/api_dump.txt` has nothing about tools. They exist only as QML items of the Viewer
panel (sources under `probes/out/qml_src/com/leftangle/AppLib/qml`: `Viewer/ViewerToolBar.qml`,
`Viewer/ViewerActiveToolHorizontalLayout.qml`, `<Name>ToolUI.qml` per tool).

- **Tool buttons**: items whose class starts with `ViewerToolButton`, eight of them, no
  `objectName`. They are told apart by `icon.source`, which only QML can read (the type does
  not convert in PySide): `Select_Shape`, `Select_Layer`, `Transform_3D` (hidden in a 2D
  composition), `Text_Tool`, `Pen_Tool`, `Motion_Lines`, `Layout_Tool`, `Select_Move`. The
  first two are one exclusive group (what a click in the viewer selects), the rest another
  (the tool). `checked` tells which are on; `click()` switches.
- **Options of the active tool**: the item of class `ViewerActiveToolHorizontalLayout` has the
  property `activeToolOptionsLayout` (an Item, readable from Python). Its descendants are the
  controls of the tool that is active **and only of that one**; they carry object names:
  `Transform2DToolUI_*`, `ShapeToolUI_*`, `TextToolUI_*`, `LayoutToolUI_*`,
  `MotionPathToolUI_*`, plus the unprefixed `goToPrevButton`, `setOrRemoveKeyButton`,
  `goToNextButton`, `removeAnimationButton`, `resetToDefault` of the Transform tool. Controls
  inside the tool's popups are QObject children, not visual children: use
  `findChildren(QObject)`, not `childItems()` (`ap_native.named_children`).
- The layout is swapped **in the same turn** as the `click()` on a tool button, so a tool can
  be activated and its control used in one go (`ToolPanel.qml` `activate` then `press`).
- Full list of controls per tool with their classes: `probes/out/native2_dump.txt` (end).

## What can be driven, and what cannot

| Control | Works | How |
|---|---|---|
| Push buttons (`ToolButton`) | yes | `click()`. Checked against the result: `LayoutToolUI_alignLeft` moved the layers |
| Checkable buttons (`CheckToolButton`) | yes | `click()`; `checked` reads back |
| `ToggableSpinBox` (angle snap) | switch: yes (**inferred**, not checked against the tool) | `ctl.button.click()` in QML; `value` reads |
| Menu entries that are actions (the nine anchor places) | yes | in QML: `button.model.entries[i].trigger()` |
| Menu entries that are checkable (the three anchor modes) | yes | `entry.toggle()`; `trigger()` does nothing. The other entries' `checked` is not cleared, so the panel remembers the last choice itself |
| `ToolComboBox` dropdowns (frame, edge, widget mode, transform space...) | **no** | see below |
| `SpinBox` (stroke width), `EyeDropper` colour | value reads; setting **not tested** | `EyeDropper.openDialog()` opens Autograph's colour dialog (**inferred** from its method list, not clicked in a test) |

**Dropdowns cannot be set.** Tried on `LayoutToolUI_frameMode`, judged by whether a following
Align Left used the new frame (`probes/probe_tools.py`): setting `currentEntryID` (the text
changes, the tool does not notice); then emitting `entryTriggered()`; `setCurrentEntry(entry)`;
`entry.trigger()`, `entry.toggle()`, `entry.checked = true`, `entry.triggered()`; the same with
the dropdown expanded first (`expanded = true`, or `toggleByUser` invoked from Python). `ctl.menu`
stays null. The tool listens to `entryActivated(reason, data)`, whose argument types cannot be
built from QML. Not tried: synthetic mouse clicks on the opened popup's items.
So dropdowns are shown read-only (`currentText`), and the Align tab does not use the tool.

## The Align tab is our own arithmetic

`tp_backend.Backend.align(op)`. It reproduces the Layout tool because its two dropdowns cannot
be driven. What each of the tool's 22 buttons does was measured with frame "composition" and
edge "centered" (`probes/probe_align.py`, `probes/out/align_dump.txt`), and the test runs each
native button and ours on the same three layers and compares the boxes: all 22 equal.

- A layer's own box in the composition: `layer.getBoundingBox(BBoxType.SourceWithEffects, t)`
  = `[left, bottom, right, top]`, **y up**, origin at the composition's centre (a 1920x1080
  composition spans -960..960, -540..540). `Source` is in layer space; `PostBlend` includes
  the layers below it (`probes/out/bbox_dump.txt`).
- Align left / right / top / bottom, edge "centered": the layer's **centre** goes on the
  frame's edge. Ours adds "interior" (the layer inside, touching) and "exterior" (outside).
  **Inferred**: that is what the tool's own Interior / Exterior do; it could not be measured.
- Distribute Spacing: sorted along the axis, first at the frame's near edge, last at the far
  edge, equal gaps. Distribute Center / Left / Right (and V): that point of layer *i* of *n*
  goes to `near + size * (i + 1) / (n + 1)`. The tool's `distributeVLeft` distributes the
  bottoms and `distributeVRight` the tops.
- Stack: side by side without gaps, starting at the near edge, centred, or ending at the far edge.
- Mirror: the centre is mirrored about the frame's centre; the layer itself is not flipped.
- A move is divided by the parents' rotation and scale (`_parent_linear`), and a layer whose
  parent is moved in the same action gets that taken off (`carried`).
- Not handled: 3D layers and locked layers are skipped with a notice; a parent with skew.

## The anchor menu

`Transform2DToolUI_anchorPositioning` is a `ToolMenuButton`; its `model.entries` are
`anchorIndividualBbox`, `anchorSelectionBbox`, `anchorComp` (checkable modes; default seen:
`anchorComp`), a separator, then `Center`, `BottomLeft`, `Bottom`, `BottomRight`, `Right`,
`TopRight`, `Top`, `TopLeft`, `Left`. Triggering a place moves the anchor point and corrects
the position, so the layer stays where it is. With `anchorComp` the place is a place of the
composition; with `anchorIndividualBbox` of each layer's own box.

## Follow and lock

`follow`: the tab follows the viewer's tool (`activeTool`, derived from which controls exist:
`TOOL_MARKS`) and choosing a tab clicks the matching tool button. `locked`: the tab stays.
These are a reading of the two icons in the mockup; the user has not confirmed them.

## Native items: rules

`ap_native.py` finds the items (`window_items`, `find_viewer_tools`, `find_inspector`,
`named_children`). A walk of every window item costs a few milliseconds: the Tool panel does
it every 1.5 s, not per poll. Items are Autograph's and are destroyed when a panel is rebuilt:
properties handing them to QML filter with `ap_native.alive`, and QML nulls a destroyed
QObject by itself. Reading properties of these objects in QML and calling their void slots
was stable over every test run; no crash on quit was seen with any of it.
