# Outliner panel: what building it taught us

Read this before changing `ol_backend.py` or `qml/Outliner.qml`. Everything is **tested** in
Autograph 2027.0.0 on 2026-11-25 unless labelled. Probe: `probes/probe_outliner.py`, output
`probes/out/outliner_dump.txt`. Test: `tools	est-outliner.ps1` (`probes/test_outliner.py`,
output `probes/out/outliner`), which also does real mouse drags with synthetic events.

## What the Python API gives

- **Layer strip.** There is no in / out point. The strip is the Param `animatedVisibility`
  (`LayerBase.animatedEnable`): keyframes True (start) and False (end), in layer time. A layer
  made with `Layer2D()` and no source has **no** such keyframes and is visible for ever; one
  with a source gets (0, True) and (duration, False). Trim = `getCurve(0).moveKeyFrame(old,
  new)` (returns True; no undo flag).
- **Moving a layer in time**: Param `time_offset` (`LayerBase.timeOffset`). Comp time = layer
  time - offset, so +2 s on the timeline is offset -2. It shifts the visibility keys and every
  other keyframe of the layer with it.
- `TimelinePanel.mapParamToTimelineTime(param, t)` converts layer time to comp time; the
  backend reads it at 0 and 1 per layer and treats the mapping as linear.
- **Parenting**: add `Autograph.ParentTransform2DModifier` to the child's `transform`
  modifiers list, then `mod.param("parent").setDriverParam(parent.param("transform"), -1, -1,
  True)`. Read back: `getDriverParam(0)[0].getParentEffect()` is the parent layer. The 3D and
  mixed variants (`PARENT_MODS` in `ol_backend.py`) are **inferred**, not run. The layer does
  not keep its place on screen when parented (no compensation).
- **Timeline panel as engine**: `project.getLastFocusedTimelinePanel()` exists even when the
  panel is a hidden tab. `activeComposition` and `currentTime` are settable
  (`tl.secondsToTimecode`), `setSelectedRows([tl.getRow(layer)])` selects, and the Inspector /
  Attributes follow. Selection only works in the timeline's active composition, so the
  Outliner sets that to its own composition.
- **Viewer**: `ViewerPanel.mainSource` is readable and settable; setting it does not change
  the timeline's composition.
- Layer switches are Params: `visible`, `solo`, `locked`, `enable3D`, `blendMode` (default id
  `SourceOver`), `opacity`, `uiColor`. Render order: `comp.getLayers()` is bottom to top;
  `moveLayer(old, new, True)`.
- A layer with a source has a keyframed `timeRemap` curve (0 and duration) even when
  `enableTimeRemap` is off: skip it when looking for keyframes.
- Searching a layer for keyframed Params means walking all its Params (`hasKeyFrames()`), too
  slow for every layer on every poll: `_scan_keys` does a few layers per poll.

## Parenting has a memory (tested 2026-11-25, `probes/probe_parent3d.py`)

Autograph remembers every layer that was ever parented to a layer A. When A's `enable3D`
is switched, a moment later (next event-loop turn) it rebuilds the parent modifier of all of
them (as "Parent Transform (3D -> 2D)", and back to "Parent Transform" when A returns to 2D),
**including layers un-parented since**. Removing the modifier with or without undo, cutting
the link first (`setDriverParam(None)`), or keeping the modifier with the link cut: all come
back. No API clears that memory. `Backend._drop_ghost_parents` therefore watches for an
`enable3D` change and un-parents again any layer that had no parent before the switch and
now hangs below the switched layer. It only works while the panel is polling (visible).
Switching the *child* between 2D and 3D changes nothing.

## The Timeline's "new layer" menu

The Timeline header's button has `objectName: "newLayerButton"`; its `model` is a menu whose
entries (`entries`, `text`, `entryID`, `icon.source`, nested for Light and Mesh) can be read
in QML JavaScript, and `entry.trigger()` creates that layer in the Timeline's active
composition. The Outliner's plus lists them and triggers the chosen one
(`Outliner.qml` `addMenuEntries` / `triggerAdd`).

**The entries (tested 2026-12-02, `probes/probe_addmenu.py`, dump in
`probes/out/addmenu_dump.txt`).** Top level, in Autograph's order: `newEmptyLayer`,
`newAdjustmentLayer` twice (plain and "Infinite": the same entryID, told apart by their
place), a heading "3D" (entryID ""), `newCameraLayer`, `newSceneLayer` ("3D Asset"),
`newMaterialLayer`, the sub-menus `newLightMenu` (point, directional, dome, sun, spot) and
`newMeshMenu` (plane, cube, sphere, cylinder, cone), a heading "Image Generators", then one
entry per image generator in alphabetical order whose entryID is the generator's plug-in ID
(`com.leftangle.AppLib.ConstantGenerator`, `...Instancer` = Cloner, `...Designer` = Text,
`...ShapeLayerRenderEffect` = Shapes, `...ReadImageEffect` = Image/Video Reader,
`...SpectrumToImageGenerator`, `...TransformToVectorsModifier`...; `additionalData` holds the
same ID as `effectPluginID`).

**The Outliner's own order** (the user's, 2026-12-02) is `addPlan` in `Outliner.qml`: a list
of entryIDs, `{label, items}` for a list beside the entry made of generators (Shape,
Generator, Utility) and `{menu}` for one of Autograph's sub-menus kept as it is (Light,
Mesh). Entries are found by entryID, not by their text, so another language does not break
it; what Autograph offers and the plan does not name is collected under "More". To move an
entry or add a group, edit `addPlan` only. The list is drawn by `components/MenuPopup.qml`.

## Viewer link

A viewer that is not locked follows the Timeline's active composition by itself, so choosing
a composition in the Outliner only sets the Timeline's (`_viewer_want` sets
`viewer.mainSource` only if the viewer has not followed after a few polls; in the test that
never happened). The user reported occasional crashes when the composition was switched with
the viewer linked, while the code still set `mainSource` inside the popup's click handler;
**not reproduced**, changed to the above plus applying the choice on the next event-loop turn.

## Round 3 findings (tested 2026-11-28)

- **Duplicate layers**: `tl.setSelectedRows(rows)`, then
  `tl.applyClipboardToSelection(tl.getClipboardFromSelection())` pastes copies just above the
  selected rows and selects them ("B 2"). `probes/probe_duplicate.py`.
- **`project.loadingSerialization` is True for the rest of that event-loop turn after such a
  paste** (False on the next turn). All three backends used to treat it like a closing project
  and dropped everything; they now just skip the poll.
- **Materials** (`MaterialLayer`) have no `transform` Param, so they cannot be parented. The
  Outliner keeps such places itself (since 2026-12-04 in `ap_parent.PLACES`, see "The rows are
  the render order" below; still saved in the project as "organised").
- **Generator popup**: `EffectPopup.qml` only needs a backend with `slotInfo`, `catalog`,
  `projectSources`, `setGenerator`... The Outliner implements those by handing a one-row
  Attributes backend (`_slot_engine`, timer stopped) the layer's `source` Param for one call.
- **Drops from the Project panel**: `components/OlDropArea.qml` puts Autograph's own
  `AppLib_D.CompositionPanelDropArea` over the rows with the Timeline's `compositionPanel`.
  It loads (**tested**); an actual drag from the Project panel is **untested** (an OS-level
  drag cannot be scripted here), and the drop position is whatever the hidden Timeline decides.

## Transform math, and parenting that keeps the layer in place (tested 2026-11-30)

`Transform2DParam.getMatrix` needs numpy, which Autograph's Python does not have. The 2D
transform was modelled and checked against bounding boxes (`probes/probe_compensate.py`,
error 0.00 px): a point x of the layer lands at `pos + R(rotation) * S(scale) * (x - anchor)`,
rotation in degrees and counter-clockwise, scale as a factor (1.0), y up; a parented layer is
`parent * own`. `ap_parent.py` (since 2026-12-04; it was in `ol_backend`) uses this (`mat`, `world`, `keep_place`, for the Outliner and the Attributes panel): on parenting or
un-parenting it rewrites the layer's own position, rotation and scale so that it stays where
it is. Not covered, so those layers still jump: 3D layers, a skew anywhere in the chain,
keyframes or a generator on position / rotation / scale / anchor (`ap_parent.xf` returns None).
A non-uniform parent scale with a rotated child would need a skew; the result is then only
close. Layer Image: the `which` Param decides what is shown; the entry whose id / label says
"source with effects" is picked by text (`ap_backend.setLayerImage`).

## The rows are the render order; tree place and real parent apart (2026-12-04)

Until 2026-12-04 the Outliner kept an order of its own per composition (`_order`, saved in
the project as "order") and never touched the stack. The user asked for the two to be one:

- **Reading.** Brothers are sorted by stack index, top first (`_refresh_layers`). A change of
  order in the Timeline shows at once. Nothing is saved for the order any more; an "order" key
  in an older project is ignored.
- **Writing.** Every reorder made in the Outliner (`dropLayer`, which `dropLayerCopy`, drops
  from the Project panel and layer presets go through) computes the rows' new depth-first order
  and rewrites the stack to match, top row = top of the stack (`_apply_order`, inside the same
  undo macro as the parenting). So a parent renders above its children.
- `comp.moveLayer(old, new, True)` moves the layer to index `new` and shifts the ones between
  (**tested** 2026-12-04 by `test_outliner.py` `render_order_follows_tree`,
  `rows_follow_timeline_order`). `_apply_order` fills the stack from the bottom, one move per
  layer that is not yet in place.
- The arrows (`moveInRender`) still move single layers in the stack; the rows follow.
- Not enforced: after a reorder in the Timeline that splits a parent from its children, the
  rows keep the tree and the stack is not put back until the next drag in the Outliner.

**Tree place and real parent** (`plugins/autograph_4d/ap_parent.py`, shared with the
Attributes panel). The real parent is the Parent Transform link (as before). The place in the
tree is the real parent unless `ap_parent.PLACES[comp][layer]` names another ("" = top level):
for a material (no transform, cannot be parented; this was `_org` before), a layer placed below
one, and every layer with **Reset Parent** ticked (`ap_parent.RESET[comp]`, a set of names).
**The tick is the user's** (their rule, 2026-12-04): it is set by Reset Parent or by choosing a
New Parent and cleared only by Reset Parent; no other action clears it, not a New Parent that is
the tree parent, not a drop on the layer it follows, not Unparent, not a drop on the Transform
button (with the tick, the dropped layer becomes the New Parent; without, the parent in the
tree too). A ticked layer whose real parent is not its tree parent has `differs` in its row state
(`ap_parent.differs`), and QML draws its number yellow (`Outliner.qml` `numberText`). A tree
drag of a ticked layer only changes its place (`ap_parent.place_in_tree`). Both are saved as
"organised" and "resetParent" by the Outliner **and** the Attributes panel (both are
`_ProjectPanel`s; whichever is open keeps them; `ap_parent.save` / `load`), loaded by either
(data with "organised" replaces the store, anything else changes nothing) and cleared in
`init.py` when the project closes. (A first version worked the tick out from whether the real
parent was the tree parent, so it went away by itself; the user asked for it not to.) The ghost-parent check
(`_drop_ghost_parents`) works on real parents (`_Layer.real`), before the tree is made.

**Ctrl + drag and the paste order** (**tested** 2026-12-04): with the parent rendered above its
children, the Timeline's paste of [parent, child, material] put the parent's copy right above
the parent but the children's copies elsewhere in the stack, so pairing copies to originals by
stack order matched the wrong ones (the copied children ended up below the wrong copy).
`dropLayerCopy` now pairs by name (Autograph names a copy "<name> <n>") and falls back to the
stack order.

## Not available or not done

- **Work area**: no Python API. The native panel's `settings` object (QML side) has
  `timelineVisibleRange` and `workAreaSameAsVisibleRange` but the work-area list itself was
  not found (**observed**: `workAreaList` appears on the native DopeSheet item; not tried).
- **Audio dropdown / audio mix** of the timeline header: not looked into.
- Playback controls live in the viewer; none here.
- Trimming and keyframe moves use `Curve.moveKeyFrame`, which has no undo flag.
- The native Timeline's own pieces (`AppLib_D.DopeSheet`, layer rows) are C++ items tied to
  the native tree's row order; they cannot show the Outliner's tree order, so strips and
  keyframes are drawn by the panel itself.
- Native QML-side objects seen for later ideas (dump in `outliner_dump.txt`):
  `compositionPanel` (`createEmptyLayer()`, `selectAllLayers(bool)`,
  `toggleVisibleOfAllOrSelectedLayers()`), `layerStackUserFilterModel`
  (`applyParamFilterToLayers`, `keyframedParamsIndexes`), `timeline.userCurrentTimeSeek`.

## Arrow keys (2026-12-01)

`Backend.keyNav(key, shift)`, tested by `test_outliner.py` with key events sent to the
window. Up / down walk `_visible_layers()` from the last selected layer and go through
`select()`, so the Timeline's selection follows. Right / left act on every selected layer:
first the children (`_collapsed`), then, for layers without children, the key rows
(`toggleKeys`); with nothing to open or close they move to the first child / the parent.
Left / right are only claimed while a layer is selected (`hasSelection`), so that they stay
Autograph's otherwise.

## The Timeline's right-click menus (2026-12-02, **tested**)

Probes: `probes/probe_layermenu.py` (dump in `probes/out/layermenu_dump.txt`: every entry of
the layer menu with id, icon, shortcut, state). Code: `qml/components/OlNativeMenu.qml`,
`Outliner.qml` (`nativeMenu`, `nativeAct`, `layerMenuEntries`, `emptyMenuEntries`),
`ol_backend.Backend.layerMenuNative`.

**How the menu is opened.** The Timeline's QML sends every click on its layer tree to
`compositionPanel.onClick(video, button, modifiers, x, y)` (x, y in the tree view,
`compositionPanel.activeLayerStackTreeView`). With `Qt.RightButton` the menu exists when the
call returns: a `UICore.Menu` with `objectName: "contextMenu"` in the window, `menu.popup` to
close it, `menu.model.entries` the entries (as for the Project panel, sources-panel.md).
A click on a row of a selected layer gives the layer menu for the whole selection and keeps
the selection; a click that hits no row gives the short menu (`paste`, `newLayerMenu`).

**A hidden Timeline has no rows.** As a hidden tab or squeezed to nothing the tree view is
`351x0`, `itemAtCell` gives nothing and every click is "no row". Neither `panel.maximized`
(stays False) nor setting the tree's height helps. What works: **put the tree view into an
item of our own for the length of the call** (`tree.parent = holder; tree.anchors.fill =
holder; tree.forceLayout()`), which is how Autograph's own `UICore.Frame { content: tree }`
places it. It then has rows at once; afterwards parent and `anchors.fill` are set back (the
old parent is the Frame's content item) and the geometry is as before (`351x0`, seen).
The row of a selected layer: `compositionPanel.activeLayerStackSelectionModel.selectedRows(0)`
(its model is the tree's model), `tree.rowAtIndex(index)`, `tree.itemAtCell(Qt.point(0, row))`.
**Not tested: a Timeline that is visible on screen** (the probe for it,
`probe_layermenu_visible.py`, hung when it closed the Outliner through the Panels menu).

**The layer menu's entries** (entryIDs; sub-menus have `entries`, headings have entryID ""):
`rename`; `edit` (copy, paste, pasteShared, remove, duplicate, duplicateShared, unshare,
reset); `actions` (splitLayer, setInPoint, setOutPoint, moveLayerInPoint, moveLayerOutPoint,
resetTimeOffset, moveLayersUp, moveLayersDown, reverseLayers,
createSubCompositionFromSelection, createLayerGroupFromSelection, removeMask, maskFromActive,
parentFromActive, followActiveTrack); `switches` (text "Options": enableSourceModifiers,
adjustmentLayer, preserveTransparency, blendPassThrough, enableMask, invertMask, useMaskBbox,
transformMask, transformBeforeModifiers, orientAlongPath, toggle3D, vectorMaterial,
guideLayer); `retimingMenu`; `modesMenu` (the blend modes, under headings); `motionBlur`;
`filterMenu` (35); `superSamplingMenu`; `addTrackerMenu` (manualTracker, planarTracker).

**Running an entry.** `entry.trigger()` for a command; **`entry.toggle()` for a checkable
one** (`trigger()` on a switch or on one of a set did nothing). Seen working: duplicate,
copy then paste (from the short menu), moveLayersUp, splitLayer, guideLayer, a filter, a
blend mode, supersampling, motion blur, time remapping. `createSubCompositionFromSelection`
and `createLayerGroupFromSelection` open a dialog ("Name this new Composition:", a QML popup,
not blocking). Duplicate and paste arrive a turn later (`project.loadingSerialization`, the
Outliner does not poll meanwhile): a test gives each its own step.

**The Outliner's layout** is in `ol_backend.py` (`LM_EDIT`, `LM_ACTIONS`, `LM_SWITCHES`,
`LM_TIMELINE`, `LM_WHOLE`, `LM_OWN`) and `layerMenuNative`: QML reads the native menu
(`nativeMenu.read(true)`, JSON) on every right click, the backend arranges it and adds the
Outliner's own entries, QML shows it and runs an entry with id `n:<path>|<entryID>` through
`nativeMenu.trigger`. `LM_OWN` names native entries that the Outliner does itself (remove:
locked layers; toggle3D: the ghost parents). To move or add an entry, edit those lists.

## An empty string saved by a panel comes back as junk (2026-12-02, **observed**)

> **Superseded by release 0.1.0 (2026-12-03):** not only empty strings: every text VALUE in a
> panel's saved dict comes back as random bytes of the same length, and invalid bytes can end
> Autograph when a workspace is chosen in the title bar (per the docstring of
> `plugins/autograph_4d/ap_store.py`; **tested**, the evidence is in
> [python-panels.md](python-panels.md) "Persisting panel state"). Numbers, booleans, lists, dicts and dict KEYS survive. `init.py` now packs every
> backend's state into a list of numbers (`ap_store.pack` / `unpack`), so the rules below
> are no longer needed for new keys. See `release-0.1.0.md`.

`CustomPanel.saveInWorkspace` returned `{"split": ..., "link": ""}` and the workspace file
(`%LOCALAPPDATA%/Maxon/Autograph/Workspaces/Default.workspace`, the panel's `PyData`) held
`"link": "\u0000\u0000\u0000\u0000\u0000\u0000\u0000\u0000\u0004\u0000..."`: sixteen bytes
of junk for the empty Python string. Loaded again it was a non-empty "viewer name": the link
dropdown showed garbage (different in every run), and the saved composition was not restored
because the Outliner thought it was linked. Rule for every `save_state` / `save_project`:
**never return an empty string**; leave the key out, and on load accept only printable text
(`ol_backend.load_state`). Applied to the Outliner's `link` and `composition` and to the
Sources panel's order, whose top-level key was `""` and is `<root>` in the file now
(`sp_backend.ROOT_KEY`; whether a KEY suffers the same was **not tested**).

## A source dropped on a layer's source input (2026-12-02)

`OlDropArea.qml` covers the whole list and hands Project panel drags to the Timeline's drop
code (a new layer). Over a source input it now keeps the drop: `Outliner.qml`
`sourceSlotAt(x, y)` finds the layer (the row delegate's `sourceSlotItem`), `dropSourceOn(uid,
data)` in the backend sets the source: `layer.param("source").setGeneratorEffect(projectItem,
0, True)` for the layer, or for every selected layer when it is one of them (`_scope`), in
one undo macro. **Tested** by script with the item given. Setting a source clears the
Timeline's selection (**tested**); the Outliner puts its own back.
Which items a drag carries (`_dragged_items`): its data is base64 of a count and addresses
(sources-panel.md); `sp_backend.names_for_drag(text)` turns it into unique names when a
Sources panel has read the items' addresses (**tested** in `test_sources.py`), otherwise the
Project panel's selection is taken (`ap_projsel`), as the Render Queue does. **Not tested**:
a real drag from either panel.

## 3D layers and parenting (2026-12-04, second round the same day; **tested** unless marked)

Probe `probes/probe_xdim.py` (a small step language, run by `tools\xdim.ps1 -Tag x -Scn "..."`;
dumps `probes/out/xdim_<tag>.txt`, viewer captures in `probes/out/xdim/`, blob positions read from
them by `probes/blobs.py`). It replaced the first round's conclusions ("a 3D layer is never
re-parented", "switches are staged children-first"): those rules avoided a state that the new
code no longer creates. "3D" means a `Layer2D` with `enable3D` on.

**The model.** A layer switched to 3D uses `transform3D` (a `Transform3DParam`) instead of
`transform`. There are four parent modifiers, one per pair (child's transform, parent's
transform): `ParentTransform2DModifier` ("Parent Transform"), `ParentTransform3DTo2DModifier`
("Parent Transform (3D -> 2D)", on a 2D child, linked to the parent's `transform3D`),
`ParentTransform2DTo3DModifier` ("(2D -> 3D)", on a 3D child's `transform3D`, linked to the
parent's `transform`), `ParentTransform3DModifier` ("Parent Transform 3D"). All four have only
`enabled`, `parent`, `amount`. All four mean parent x own (seen in viewer captures: position,
turn around z, and with a turned parent). A link must sit on the transform the child **uses**
and point at the transform the parent **uses**; `ap_parent._add_link` picks the class.

**Units.** A 3D position / anchor is in units of half the composition's width (1920 wide: 960
px per unit; 1000 wide: 500), same origin (the frame's centre) and same directions as 2D.
`Transform3DParam.skew` is None. When a layer is switched, Autograph converts its own values at
once, in the same call: to 3D it writes x, y, the turn (as z rotation), scale and anchor; to 2D
it writes x, y and the z rotation back; z and the x / y rotations stay in `transform3D` for the
next time. So a layer keeps its place through its own switch when its link is carried over.

**What Autograph does on a switch.**
- *The parent is switched*: Autograph replaces the children's modifiers itself, also those on
  `transform3D` (3D child: "Parent Transform 3D" <-> "(2D -> 3D)"; 2D child: "Parent Transform"
  <-> "(3D -> 2D)"). **When** is not fixed: within 120 ms in the probes, more than 0.5 s later
  in `test_panel.py` (Attributes maximized). With the rebuild it rewrites each child's own
  values as if the child had just been parented from nowhere (own' = parent^-1 x own), so the
  child jumps; it also re-creates the link of every layer ever parented to that layer ("ghosts",
  see "Parenting has a memory"), on both transforms of a child that was linked on both.
- *The child is switched*: nothing. Its link stays on the transform it no longer uses, so it
  stops following (this is "parenting 2D to 3D does not work" as the user saw it).

**What crashes Autograph** (all 0xC0000005, each seen in a probe run that ends at that line):
- Removing a parent modifier from `transform` when that modifier was there while the layer
  went from 2D to 3D: while the layer is 3D (`xdim_s2`), and also in the same call right after
  switching it back to 2D (`xdim_heal`, `xdim_heal2`). After switching back **and one turn of
  the event loop** it can be removed (`xdim_heal2`, first part).
- Autograph's own rebuild hitting such a modifier: the parent is switched while the 3D child
  still has its old link on `transform`, linked or cut (`xdim_s2b`; this is the first round's
  "switching the parent while a linked child is 3D crashes").
- A modifier added to `transform` while the layer was 3D (a ghost of Autograph's) can be removed
  while it is 3D (`xdim_s1`), and one turn after the layer became 2D; **not** in the call that
  switches the layer back (`xdim_heal2`, end).
- Not a crash: a 3D child with its link on `transform3D`, whatever the parent does
  (`xdim_t1`, `xdim_sw`, `xdim_v2`); a ghost link of Autograph's on the unused transform.

**What `ap_parent.py` does with that.**
- `_switch_one` (every 2D / 3D switch of our panels, and Inherit Dimension): in one call, one
  undo step: take the link off the transform in use, switch, cut (not remove) whatever sits
  on the other transform, add the link there with the class for the new pair. The cut ones go
  to `_DEAD` and are removed by `sweep_dead` once the layer has settled.
- `relink` / `set_parent`: on the transform in use; keep-in-place for any mix (`xf` reads a 3D
  transform as flat: x, y in pixels, z rotation, z apart; None when turned around x or y).
- `_watch` (from `sync_dimensions`, on every poll of the Outliner and of Attributes):
  - a layer whose `enable3D` changed without us (Timeline, undo) and that has a link on the
    transform it left is repaired by `_heal`: switch it back now, `_switch_one` it 450 ms later
    (at most once per 10 s per layer, so an undo does not fight it; refused repairs show the
    red number through `_STALE`);
  - after a parent's switch, the children's own values are put back (`_OWN` remembers them)
    once the child's link points at the transform the parent uses now (`_current`: that is how
    the end of Autograph's rebuild is recognised), and held for `HOLD` = 1 s. Set without undo.
- A child must not be switched before Autograph has rebuilt its link after its parent's switch:
  the late rebuild then put a second link on the transform the child had just left, and the
  parent's next switch crashed (seen in `test_panel.py`, 2 runs of 4, before `_unsettled` was
  added). So `switch_dimension` waits (`_later`, up to 12 x 450 ms, panels paused by `busy`),
  and Inherit Dimension follows only when `_unsettled` is False. `_WANT` holds what a waiting
  switch will set, so a second click meanwhile only changes that (`wants_3d`).
- Nothing is refused any more. `place_in_tree` always gives the tree place; when the link
  cannot be made the layer goes into `UNLINKED` (saved as "unlinked"), and `unlinked()` gives
  the Outliner's **red number** (the user's request). `why_refused` is gone.

**Probing notes.** A 3D layer renders in the viewer only when the composition has a camera
layer above it, and the first 3D render takes several seconds: add the camera last, wait, and
read positions from a capture (`screenCapturePanel` of the `ViewerPanel`; `blobs.py`).
`getBoundingBox` of a 3D layer is the whole frame and ignores a (3D -> 2D) link. numpy is not in
Autograph's Python, so `getMatrix` cannot be called. **Our own installed plugin runs in every
probe**: the Outliner's ghost clean-up removed links a probe had just made by hand (taken for
Autograph's doing at first); `ap_parent.recently_linked` now keeps it off links made through
`ap_parent`. `Project` has no undo / redo call.

**Not tested:** undo of each of these steps (no API; an undo that changes `enable3D` is treated
like a Timeline switch); cameras, lights, meshes (their `transform` is a `Transform3DParam`
without a switch; the code path is the same); chains of three or more levels; several
compositions at once; whether `HOLD` = 1 s is always enough for Autograph's value rewrite.

## Guide layers, and Ctrl on a switch (2026-12-05)

- **[Verified by test]** A 2D layer has a bool Param `isGuideLayer` (`layer.param("isGuideLayer")`;
  `Layer2D.isGuideLayer` in the API dump); `setValue(True, INV, 0, True)` sets it and the
  Timeline's "Guide Layer" entry shows it. Other layer classes have none
  (`ol_backend._guide_param` returns None; Alt + click then does nothing).
- The Outliner's eye: Alt + press = guide on (and visible), Alt again = normal and visible; a
  plain press toggles `visible` and leaves the guide flag (the Timeline does the same, and has
  an icon for a hidden guide). The row's state has `guide`. The icon is ours
  (`icons/ol_guide.svg`, an eye without the dot, tinted `mainYellowColor`): the user asked for
  exactly that; Autograph's own `Layer/Guide_Layer_Visibility_ON` is a small eye in a blue frame.
  A hidden guide shows the normal crossed eye in yellow.
- Ctrl + press on visible / solo / lock: `flagPaintBegin(uid, flag, ctrl, alt)` keeps `ctrl` in
  `_paint`, and `_paint_apply` then takes every layer below the pressed one in the tree
  (`_below`), also for the rows a drag passes.
- Seen in the test scene: a layer whose `visible` is keyframed (layer A) does not react to the
  switch as expected; the switch writes the constant. That was so before this round.
- Autograph's own Timeline switches have `clickDragActionEnabled`
  (`Layer2DStackRowEditor.qml`): the drag over switches exists there natively.

## One composition for the Outliner and its Timeline

The Outliner works through a Timeline panel (time, selection, menus), so the two must show the
same composition. Since 2026-12-12 that Timeline is **the first one of the workspace**
(`Backend._first_timeline`: the `TimelinePanel` with the lowest name among `getPanels()`, looked
up every few polls), not the one that had the focus last: with two Timelines open the old rule
made the Outliner jump between them. `_pick_composition` then keeps the three in step:

- **Linked to a viewer**: the viewer's composition wins. Opening a composition in that viewer
  opens it in the Outliner and in the Timeline. [tested]
- **The Timeline was switched** (in the Timeline itself, by a double click in the Project
  panel): seen as "its composition is another one than at the last poll". The Outliner follows;
  a linked viewer gets `VIEWER_WAIT_TICKS` to follow by itself and is set after that. Without
  this wait the viewer's old composition would be written back into the Timeline at the next
  poll, and the Timeline could not be switched at all. [tested]
- **Nothing changed but the Timeline shows another composition**: it is put back on the
  Outliner's (`_show_in_timeline`).

Every write to `activeComposition` also updates `_tl_comp_prev`, so the Outliner's own switch is
not taken for the user's.

## Group under a null, and the shortcuts table

`Backend.groupUnderNull` (Alt + G, as in Cinema 4D; also "Group Under Null" in the layer menu's
Actions): a `Layer2D()` named "Null" is made where the topmost selected layer sits in the tree,
below the same parent when the selected layers share one; the selected layers (those whose
ancestor is not selected too) get it as their place in the tree through
`ap_parent.place_in_tree`, which keeps them where they are on screen; `_apply_order` puts the
stack in step. One undo macro. [tested with a real key press]

`ap_shortcuts.py` holds the panels' own shortcuts: `COMMANDS` maps an id
(`"outliner.groupUnderNull"`) to a label and a default key in Qt's spelling (`"Alt+G"`). A JSON
file `%LOCALAPPDATA%\Maxon\Autograph-autograph_4d-shortcuts.json` may give a command another
key or `""` (none); it is read again when its time changes and never written by the plugin.
A panel asks `action_for(panel, key, modifiers)` in its `Keys.onShortcutOverride` (to claim the
key before Autograph's own shortcuts) and in `Keys.onPressed` (to run it), and `key_of(id)` for
the text beside a menu entry. To add a command: a line in `COMMANDS`, a line in the backend's
`SHORTCUTS` (id to method name). A shortcuts manager only has to write that file.

- Keys are compared as numbers: `QKeySequence(text)[0]` gives a `QKeyCombination`; its
  `key().value` and `keyboardModifiers().value` (masked to Shift / Ctrl / Alt / Meta) against
  the event's `key` and `modifiers`.
- [inferred] Alt + a letter is also how Windows opens a menu of the menu bar by its
  underlined letter. The list claims the key in `ShortcutOverride`, which a script can check
  only by sending that event itself; a real keyboard has not been tried.

## The folder opens the whole parameter tree (2026-12-20, Autograph 2027.1)

Until then the key folder of a layer listed one flat row per keyframed value ("Blend Mode >
Opacity"). It now unfolds the layer the way Autograph's Timeline does: every Param, in groups
that fold, with a value editor per row and the keyframes on the strip side. The flat rows are
still there: the footer's keyframes-only filter (`setKeyOnly`) shows them instead of the tree
(and, as before, hides the layers without keyframes). [tested by `test_outliner.py`
`s_ptree1` / `s_ptree2`, real (synthetic) clicks on a fold arrow and a checkbox]

**How the tree is walked** (`ol_backend.Backend._walk_layer`, one walk gives both views):

- The layer's forms in their order (`getForms()`, then `ap_backend._children` of each form);
  an object with several forms gets a group per form. A Layer2D leaves out the transform it does
  not use (`transform` when `enable3D` is on, else `transform3D`), as the Attributes panel does.
  `ap_hints.HIDDEN` is left out.
- The Attributes panel's rules decide what a Param is (`ap_backend._add_param`): a class in
  `ap_backend.VALUE_CLASSES` is a value; anything with children is a group (down to
  `ap_backend.MAX_PARAM_DEPTH`); anything else (a curve, a gradient, a link to a layer, a list
  without entries) is an "info" row without editor.
- Below a Param that takes a generator or modifiers and has **one** dimension (the source, an
  image input such as the mask, a transform, a single number, a checkbox, a text): the
  generator and each modifier, as groups of their own with their Params, down to
  `MAX_SLOT_DEPTH` = 3 levels (a modifier's modifier is level 2). So the source shows its
  generator ("Constant" with its values) and its modifiers, and a parented layer's Transform
  shows its Parent Transform modifier.
- **Not read: the generator and the modifier lists of a Param with several dimensions** (a
  Position, a Scale, a colour). Reading a modifier list of such a Param passively pins how many
  lists it has (see attributes-panel.md, `_mod_dims`); the Attributes panel only reads them after
  the user touched them. A Wiggle on a Position is therefore not listed in the tree.
- Not walked: a Shapes generator's list of shapes (`content` is outside its forms; the Attributes
  panel adds it by hand), the hierarchy of a 3D asset (not reachable at all).
- A layer holds at most `MAX_PARAM_NODES` = 3000 entries. A Layer2D with a Constant generator
  gave 158 (140 values, 13 groups, 1 effect, 4 info), walked in about 11 ms.

**Which keyframes count.** As for the key rows before: the visibility's two default keyframes
(the strip's ends) do not make a layer "keyed", more than two do; the default curve of a time
remap that is off (`enableTimeRemap`) is not drawn. In the tree the Visible row (in Blend Mode)
draws all its keyframes, which are the strip's ends. A group starts unfolded when a value that
counts is somewhere below it, otherwise folded; what the user folds or unfolds is kept for the
session (`_pfold`, by composition, layer and path), not saved.

**Row ids.** A layer row is `uid * ROW_ID_STRIDE` (100,000); every parameter path of the layer
("/compOpts/opacity", "/source/@gen/color", "/transform/@mod0/amount") gets the next number the
first time it is seen (`_pid`), kept for the session. So a row keeps its id while its folder is
open, folded around it, walked again, or shown in the keyframes-only view: the keyframe selection
(`_key_sel`), the picked curves (`_curve_pick`) and the moves (`moveKey`) hold ids. A value row
is kind "param" (a group or a generator / modifier: "pgroup"), a row of the keyframes-only view
is "key"; everything that worked on key rows (drag, rectangle selection, selected keys moving
together, `curvePick` in curve mode) works on "param" rows with keyframes.

**Cost.** A layer whose folder is open is walked every `OPEN_WALK_EVERY` = 3 polls (and at once
after an edit); every poll reads the value of each row shown. The other layers are not walked:
the search for keyframes (`_scan_keys`, `KEY_SCAN_PER_POLL` layers per poll) only asks
`_any_keys`, which stops at the first keyframe that counts and does not look at the generators
and modifiers of single values (those of the source, an image input, a transform it does). A
keyframe that sits only on such a modifier makes the folder red once the folder has been
opened. Each Python call into a Param costs microseconds: a full walk of a layer of about 160
entries took 11 to 37 ms, `_any_keys` 3 to 10 ms, so walking every layer on every poll (as the
first version of this did for the search) slowed the whole panel down. Measured in
`test_outliner.py` (`pollStats`, average per poll): 38 ms with all folders closed, as before
this change (39 ms), 47 ms with one layer's tree open. [tested]

- A layer's `trackers` Param is an `Autograph.TrackerList`, which has no `hasKeyFrames` (it
  raises AttributeError). Logging that on every poll for every layer doubled the poll time;
  `_has_keys` treats such Params as having no keyframes. [tested]
- The QML of a parameter row is made by a Loader only for those rows, so that layer rows do
  not carry its items (a tooltip per row is costly when the model is reset). [inferred: done
  together with the fix above, its share was not measured apart]

**Editing in a row** (`setValue`, `toggleParamKey`; written as the Attributes panel writes,
`ap_backend._write` / `_set_key`): numbers with one to four dimensions (`NumField.qml`, the
Attributes panel's units from `ap_hints.numeric_hint`, a colour also gets a swatch), checkboxes,
dropdowns (the Outliner's list popup with the Param's own entries) and single-line texts (a
small text field). On a dimension with keyframes an edit sets a key at the current time,
otherwise the constant. One undo step each; a drag on a number field is one step
(`beginEdit` / `endEdit`). A locked layer refuses edits. The keyframe button in front of a value
adds a key at the current time in every dimension or removes the one there; right / middle click
on it goes to the previous / next key. **Read-only** (the value is shown, "…" where it has no
short text): texts with line breaks and code (`ap_hints.CODE_PARAMS`), files, curves, gradients,
links to layers, lists, `enable3D` (a 2D / 3D switch must go through `ap_parent`, use the row's
Settings switch). A text cannot be emptied from the row (the field ignores an empty entry). A
value with a generator on it shows its result and cannot be edited. Not done: the separated
dimension mode (a Position in Separated mode still shows one row with its fields), the summary
diamonds of a group, the enable switch of a generator / modifier, the keyframe drag over
several buttons (the Attributes panel has it).

**Arrow keys.** On a layer without children, Right opens its folder; Right again puts a mark on
the first parameter row (`_pcur`). Then Up / Down move it within the layer (Up from the first
row goes back to the layer), Right unfolds a group and then goes into it, Left folds it and then
goes to the group above (from the top level back to the layer). A click on a value's name puts
the mark there too. [tested by calling `keyNav`]

## Distribution modes and the keyframe box (2026-12-22, Autograph 2027.1)

The Timeline's tab bar has a dropdown that reads "Uniform" (Autograph's
`MultiParamEditPopUp.qml`). It decides how several selected bars or keyframes move when one of
them is dragged. It sets `compositionPanel.multiEditController` on the Timeline's panel item;
every property has a change signal: `mode`, `proportional`, `multiplier`, `frequency`, `seed`,
`signedRange`, `amplitude`. Mode numbers (`AppLib.MultiParamsEditingController`): Uniform 0,
Linear 1, Delta 2 (the dropdown calls it "Relative"), Additive 3, Multiply 4, Periodic 5,
Random 6. The icons are `Params/MultiEditParams/<name>`; the "Uniform" icon that Autograph's
QML names is not among the resources (`MultiEdit` is). While dragging in the Timeline, C goes to
the next mode and Up / Down change the mode's main setting (its tooltip says so).

**The arithmetic is inside Autograph, so it was measured** [tested 2026-12-21,
`probes/probe_multiedit.py`]: six layers in a composition, all selected, one bar dragged in the
native dope sheet with synthetic mouse events for every mode and setting, each layer's shift read
back from its `time_offset`. The selected layers are taken in **list order** (top row first; the
order in which they were selected does not matter; unselected layers do not count). With n
selected, e the place of the dragged one and k = |i - e|, every layer i shifts by the dragged
layer's shift times:

| Mode | Ratio |
|---|---|
| Uniform, Delta ("Relative") | 1 |
| Linear | 1 - k / max(e, n-1-e); with `proportional`: 1 - k/e before the dragged one, 1 - k/(n-1-e) after it (each side reaches 0 at its own end) |
| Additive | 1 + k |
| Multiply | multiplier ** k |
| Periodic | c = cos(2 pi frequency k); `signedRange` on: c, off: (c + 1) / 2 (`amplitude` is not used) |
| Random | amplitude * r(seed, k), r in [0, 1) with `signedRange` off, 2r - 1 with it on |

The dragged one always moves by exactly the mouse's shift. Random's r depends only on the seed
and k (the same number k steps above and below the dragged one); Autograph's generator could not
be identified (seed 0, k = 1..5: 0.806, 0.0954, 0.8145, 0.4874, 0.4331), so **the Outliner uses
a hash of its own and its Random numbers differ from the Timeline's**.

**In the Outliner** (`ol_backend.multi_ratio`, `Outliner.qml` "multi-edit"):

- The state is read from the Timeline's controller in QML (`multiCtl`, every access guarded:
  the Timeline may be missing) and handed to the backend whenever a property changes
  (`setMultiEdit`), and again when a drag starts. So the Outliner uses whatever the Timeline's
  dropdown shows. Without a Timeline the backend keeps its own copy (`setMultiEditValue`).
- Inside the Timeline panel (`hosted`) the Timeline's own dropdown is used; otherwise the
  Outliner's header has a button `olMulti` with the modes and the chosen mode's setting
  (proportional, multiplier, frequency, seed, amplitude, signed range). It sets the Timeline's
  controller, so the two stay the same.
- **Bars**: a "move" drag of several selected layers gives each layer its ratio, the result
  rounded to a frame (`stripBegin` / `stripDrag`, `_strip_ratios`). Trims are as before: every
  end by the same amount.
- **Keyframes** (`_key_plan` "drag", `moveKey`): one item per layer when the selected
  keyframes sit on more than one layer (all of a layer's keyframes shift together: that is how
  an animation is staggered across layers), else one item per row when on more than one row of
  that layer, else they all move together; items in list order. On a row the keyframes are
  moved in the direction of that row's shift, the far end first, so that none lands on one that
  has yet to move. QML draws each keyframe where the plan puts it while dragging (`keyPlan`,
  `plannedTime`); the release carries it out as one undo step (`applyKeyPlan`).
- C / Up / Down during a drag do what they do in the Timeline (`multiKey`): next mode; Linear
  proportional on / off, multiplier +-0.1, frequency +-0.05, seed +-1. The drag is shown again
  with the new ratios (`stripRedo`, the plan asked again).

**The keyframe box** (as in the Timeline): around the selected keyframes when they are on two
or more different times, from the earliest to the latest and over their rows
(`Backend.keyBox`; the rows are given as counts of tall and low rows above its top and bottom,
QML turns them into pixels). Its left / right side scales the times about the other side
(`_key_plan` "left" / "right"): every time is put on a frame, a side cannot cross the other one,
and two keyframes of one row keep at least a frame between them, in their order. A drag inside
the box that does not start on a keyframe moves all of them by the same amount (a plain move,
not by the ratios); one that starts on a keyframe drags that keyframe as usual. One undo step per
gesture, locked layers' keyframes are left out with a message, live preview. Not in curve mode.

**The box lies over rows that are not its own.** It reaches from the row of its first keyframe
to the row of its last one, and with keyframes of two layers selected a layer's own row is
among them. Its mouse area took every press that was not on a keyframe, so that layer's bar
could not be moved or trimmed while the box was there. A press on a bar is handed on now
(`mouse.accepted = false` in `olKeyBoxMove`, as for a keyframe; `root.stripPart(segs, x)` is the
one hit test for the row's own mouse area and the box). **[tested 2026-12-23: `box_leaves_bars`
with synthetic mouse events; the same step fails with the hand-over taken out: the box's
"move" gesture begins and the keyframes go]** Left as it was: a drag on an empty spot inside the
box moves the keyframes and starts no rectangle, and the box's two sides lie over the outer
half of its first and last keyframe (a press there scales).

**Tested** by `test_outliner.py` (`s_multi*`, `s_box*`): every mode's ratios on bars against
the table (the mode set through the Timeline's controller, as the probe did), keyframes across
layers and across the rows of a layer, the box shown, scaled by each side, moved, squeezed to
almost nothing, one synthetic-mouse drag of a side, one inside it, and one on a layer's bar
inside it. Not tested: the undo
steps (no API reads the undo stack), C / Up / Down under a real keyboard, the `olMulti` menu by
a real click.

Found on the way [tested]: the open folders (`_keys_open`) and folded layers (`_collapsed`) are kept
by the layers' unique names, which repeat across compositions: opening the folder of a layer in
one composition opened the folder of the layer with the same unique name in another one.
Fixed the same day: each composition has its own pair of sets (`Backend._fold`, by the
composition's unique name; `_collapsed` and `_keys_open` are the pair of the composition shown),
and the project keeps the folded layers per composition (`collapsedBy`; a project saved before
still loads its one list for the composition it names).

## Layers that show a node graph (2026-12-22, Autograph 2027.1, **tested**)

- **Double click** (`openLayer`): a layer whose source is a node graph (`ng_plugin.graph_of`)
  opens that graph in the Node Graph panel (`ng_plugin.open_graph`: the panel is opened or its
  tab brought to the front) and the Outliner stays in its composition. Going into the graph's
  composition would show its nodes as a stack of hidden layers. Without a Node Graph panel
  (Autograph 2027.0) the double click goes into the composition as before.
- **Icon**: `ap_backend.source_icon` gives such a source the Node Graph's icon.
- **Add-layer list**: "Node Graph..." is an entry that the plugin itself puts into the
  Timeline's new-layer menu (`qml/nodegraph/LayerMenu.qml`, entryID
  `com.wolfnimations.nodegraph.newLayer`). `addPlan` names it after the adjustment layers; an
  entry the plan does not name lands under "More", which is where this one was while Node
  Graph was a plug-in of its own. The entry comes into the menu a second or so after the
  Timeline exists, so a list opened in that first moment does not have it yet.
- How a panel is opened and brought to the front by script: [node-graph.md](node-graph.md).
- **A drag onto a node graph** (same day): `beginExternalDrag` now also notes the composition
  the dragged layers are in (`ap_backend.DRAGGED["comp"]`); the Node Graph copies them from
  there ([node-graph.md](node-graph.md), "Layers from the Outliner...").

## Audio tracks, and the two popups in the header (2026-12-27, Autograph 2027.1.0)

The user: "there should be a second popup for adding an audio track to the outliner. Also make
the outliner support audio track editing like in the normal timeline", then "The interface for
the audio tracks should be made with the components of the regular outliner layers. So give the
audio tracks also top parts that you can re-order ... and have the audio layers act similarly to
the regular outliner layers so you can visually parent them as well", and "the audio track part
... should be able to be dragged up and down like a divider".

### What audio is in Autograph [tested, by probes]

- An **audio mix** is a project item of its own (`Project.createAudioMix`; the item's main
  effect is an `Autograph.AudioMix`). It holds **audio layers** (`Autograph.AudioLayer`) as a
  composition holds layers: `getLayers()` is bottom first, `addLayer` puts one on top,
  `moveLayer(old, new, True)`, `removeLayer(layer, True)`, `getLayerIndex`.
- **A composition plays one mix**: its Param `audioCompLink` ("Audio Source" in the
  composition's properties), a choice whose value is the **unique name of the mix's project
  item**; `"None"` is no audio and a new composition has `""`. `getMenu().getEntries()` lists
  `("None", "None")` and one `(unique name, display name)` per mix. Setting the display name is
  refused ("is not a selectable Choice option"). The Timeline's second selector
  (`activeAudioCompositionComboBox`, a `ProjectItemSelector`) sets the same Param; after
  `setValue` the Timeline shows its audio part at once (`compositionPanel.hasActiveAudioComposition`).
- **Making an audio layer**: `AudioLayer(the mix's project item)`. With the sound's own item
  the constructor raises "factory function returned nullptr". Its sound is the generator of its
  `audioSource` Param: `setGeneratorEffect(item.createAudioEffectSharedInstance(), 0, True)`
  (or `getMainAudioEffectInstance()`; both are an `Autograph.ReadAudioEffect`). The project item
  itself is refused there ("incompatible generator type, arity or dependency"), unlike on a
  layer's `source`. `AVProjectItem.hasAudio()` says whether an item has sound.
- **Its Params**: `enable` (the Timeline's speaker switch), `solo`, `animatedEnabled`,
  `audioSource` (with the channel remapping below it), `volumeGain` in dB, and in the group
  `retiming`: `timeOffset` and `outputSpeed`; `uiColor`. No lock, no 2D / 3D.
- **The bar is the on / off keyframes of `animatedEnabled`**, as `animatedVisibility` is for a
  layer: `(0, on)` and `(length, off)`. Autograph sets them when the source is given, at first
  to the mix's duration (30 s) and **a moment later** to the sound's length; a test has to wait
  for that. The bar starts at **minus `timeOffset`** (an offset of -8 starts it at 8 s).
- **The Timeline's API does not know audio layers**: `mapParamToTimelineTime(param, t)`
  answers `t` for a Param of an audio layer whatever its offset, and
  `setSelectedRows([getRow(audioLayer)])` leaves `getSelectedRows()` empty (the audio tree has
  a selection model of its own, `compositionPanel.activeLayerStackAudioSelectionModel`).
- **The waveform** is drawn by Autograph in a row of its own deep in the audio tree (layer >
  Audio Source > the reader > "Waveform"); no call hands out the samples or the picture.
- [tested, not used] Autograph's own audio part can be shown elsewhere: the audio tree view
  (`compositionPanel.activeLayerStackAudioTreeView`) and the audio dope sheet (the item named
  `audioDopesheet`) draw in a new visual parent. The tree view keeps `anchors.fill` on the
  frame it came from (set `anchors.fill` to the new parent) and goes back to that frame when
  the composition's audio mix changes. The dope sheet's `viewport.sceneRect` is the visible
  range **in frames**; `viewport.fitX(a, b)` sets it for that sheet alone (the layers' sheet
  kept its range); `zoomXAroundPoint` with guessed arguments left it at NaN. This was the
  first plan, as for the curve editor; the user asked for rows of the Outliner's own instead.

### How the Outliner shows them

- **Rows of the same kind.** A track is a `_Layer` with `audio` set, and its row is a "layer"
  row whose static data says `audio`. The backend reads and writes both kinds through the
  names in `NAMES` (`L.p("vis")`, `L.p("offset")`, `L.p("visible")`...), so the tree, the
  switches (also dragged over several rows), the bar (move, trim, snap, the multi-edit modes),
  the folder with the whole parameter tree and its keyframes, rename, remove and the
  right-click menu are the layers' code. What a track does not have is `None` in its state
  (`locked`, `threeD`) and its row leaves that control out. `ol_audio.py` holds what the API
  needs (no Qt, no state).
- **A pane of its own, with a divider.** The tracks have a second row model
  (`Backend.audioRows`) and a second list below the layers'; the same delegate draws both.
  The pane's head is pinned: it holds the titles of the tracks' sections, the fold arrow, the
  mix's name, and it is the divider (`olAudioDivider`): dragged up or down it sets the pane's
  height (`audioHeight`, kept in the workspace; the layers keep at least three rows); a double
  click folds the tracks away, as the footer's audio button does. `Backend._all_rows()` is
  both models in a row: an index into it tells QML a row of either pane (`rowIntoView`).
- **Sections of their own.** `AUDIO_SECTIONS` (Keys, Audio Tracks, Source, Volume, Switches)
  with their own order, visibility and widths (`audioSections`, kept in the workspace), set in
  the bar of the pane's head exactly as the layers' are set in theirs. A row takes its
  section places from the layout of its kind (`r.lay`, `r.sTree`... in `Outliner.qml`).
- **The tree is the Outliner's own.** An audio layer follows nothing, so "below another
  track" is only a place: `_audio_places` (mix -> {track: the track above it}), saved with the
  project (`audioPlaces`). A drop in the tree writes the place and then puts the mix's stack
  in the order of the rows, top row on top (`_drop_audio`), as a drop among layers does for
  the composition. Tracks stay among tracks and layers among layers.
- **Selection is the Outliner's own** for tracks (the Timeline cannot hold it):
  `_refresh_selection` keeps the selected tracks when it takes over the Timeline's selection,
  `_push_selection` leaves them out. So the Inspector and the Attributes panel do not show a
  selected track; its values are in its folder.
- **Time**: `_read_strip` places a track's bar with `ol_audio.bar` (minus the offset; the
  speed's part is by reasoning, not seen in Autograph), and `_ptime(p, L)` works out the time
  of a track's Param itself. A keyframe of a track is drawn where the bar puts it and moves
  with the bar [tested].
- **Volume** sits where a layer has blend mode and opacity: the same box, filled from -48 dB
  to +12 dB (`ol_audio.VOLUME_RANGE`), drag or click to type dB.
- **Waveform**: read by the plugin from the file (`ol_wave.py`): **WAV only** (integers and
  floats; the standard library's `wave` refuses float files, so the header is parsed there),
  a slice per poll, cached by file, drawn by a `Canvas` in the bar. Other formats have a
  plain bar.
- **Drops**: a sound dragged from the Sources or Project panel onto the pane becomes a track
  where the line is (`dropSounds`), on a track's source input it replaces that track's sound
  (`dropSourceOn` -> `_drop_sound_on`). The pane has a drop area of its own; the layers' drop
  area still hands its drops to the Timeline.

### The two popups

`components/PickPopup.qml`: one or more lists side by side, each with a search field, in the
look of the generator popup. The composition box opens it with the project's compositions
(`compositionList`); the audio box beside it with the audio mixes ("No Audio", the mixes, "New
Audio Mix": `setAudioMix`) and the project's sounds (`audioSources` -> `addAudioTrack`: a new
track at the current time; a composition without a mix gets one, named "<composition> Audio").
A track's source slot opens it with the sounds. Autograph's own sounds are listed too and
imported when chosen.

### Choices made here, and what is not there

- Tested by `probes/test_outliner_audio.py` (launcher `tools/test-outliner-audio.ps1`; in
  `run-all-factory.ps1` it is `-Tests outliner-audio`), with real (synthetic) clicks on the
  popups, the speaker, the fold arrow and the footer button, and real drags of a track's name
  and of the divider. **Not tried**: a real mouse; a real drag of a sound from another panel
  (the test tells the backend what the drag holds); a speed other than 1; sounds inside films;
  undo.
- **Ctrl + drag duplicates tracks** (`_copy_audio`, `ol_audio.copy_track`): a new `AudioLayer` with the same
  source, name, `timeOffset`, `outputSpeed`, `volumeGain`, switches and the keyframes of
  `animatedEnabled`. [tested] Autograph sets a new layer's `animatedEnabled` keys to the sound's
  length a moment after the layer got its source, which would undo a copied trim: the bar is
  copied once more one and three seconds later (`_audio_recopy_tick`).
- **Not built**: the keyframe selection box over
  tracks (keyframes of tracks select and move without it); curves of a track's values in the
  curve editor; a track shown in the Attributes panel; waveforms of anything but WAV; snapping
  to beats or markers.
