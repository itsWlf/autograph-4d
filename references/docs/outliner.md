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
