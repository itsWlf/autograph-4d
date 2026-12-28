# Attributes panel: what building it taught us

Read this before changing `plugins/autograph_4d` or building another panel that edits
Params. Everything is **tested** in Autograph 2027.0.0 on 2026-11-25 unless labelled. The probe
scripts that produced these facts are in `probes/`; their raw output is in `probes/out/`
(`api_dump.txt` is the whole Python API with docstrings, `qml_src/` is Autograph's own QML).

## Running the panel's test

```
powershell -ExecutionPolicy Bypass -File tools\test-panel.ps1
```

Installs the plugin, builds a scene, opens the panel, drives the backend slots the UI calls,
and writes screenshots plus `report.json` to `probes/out/panel`. Pass = exit code 0, no errors,
no QML warnings, every check True, and the PNGs look right. `tools\run-in-autograph.ps1 -Script x.py`
runs any other script the same way. A script that edited the project must call
`project.close(False)` before `QCoreApplication.quit()`, or Autograph waits on a save prompt.

## Where the Inspector's structure comes from

- `effect.getForms()` returns the Inspector's tabs (`FormParam`). `form.getParamList()` gives the
  rows in display order; a `FormGroupParam` is a collapsible group with its own `getParamList()`.
  `Transform2DParam` / `Transform3DParam` keep their children in `getParams()`.
- A 2D layer has one form, "General". The panel's Source / Position / Mask / Blend / Time / Misc
  tabs are our own grouping of its top-level items (`ap_hints.LAYER2D_TABS`).
- Selection: `project.getLastFocusedTimelinePanel().getSelectedRows()`, each row's `.model` is
  `(Effect, None)` for a layer row or `(None, Param)` for a Param row. Walk
  `getParentEffect()` / `getParentParam()` to find a Param's owner.
- The API has **no** unit, range, step, visibility or "is colour" for a Param, and menu entries
  come back as bare `ChoiceParamEntry` (ID only, no label). `ap_hints.py` supplies these by
  unique name. Internally opacity and scale are 0..1, rotation is degrees.
- A layer's parent is not a Param. Parenting is a `Autograph.ParentTransform2DModifier` on the
  `transform` Param, whose `parent` child is a `Transform2DParam` (linking it is **untested**).

## What the panel shows (selection sources)

- Timeline rows, as above. Any `Effect` works as a target: 2D layers get the six tabs, everything
  else (cameras, lights, 3D layers, a generator or modifier row, compositions) gets one tab per
  form.
- **Project panel selection** has no API. `ap_projsel.py` finds the Project panel's tree view in
  the QML item tree (class name starts with `ProjectPanelContent`), takes its `selectionModel`
  (a plain `QItemSelectionModel`) and reads the model's `name` role (display name) for each
  selected index and its parents. That path is matched against `project.getRootItem()` children
  by display name; `item.getMainEffectInstance()` is the target. Autograph's own QObject types
  (`LA_1_0::AGProject*`, `PropertiesPanel*`) cannot be converted by PySide, so the Inspector's
  own model is out of reach.
- Whichever of the two selections changed last wins. With nothing selected the timeline's
  `activeComposition` is shown.
- A Param that is not a plain value is shown as a group when it has children or a data type
  that takes a generator / modifiers; only childless unknown Params say "Edit in the Inspector".

## The Inspector's own buttons (what the panel copies)

Read from `probes/out/qml_src/.../ParamSourceButton.qml`, `ParamModifierGroupButton.qml` and the
two popup files. Generator button: icon `Params/Link_OFF` dimmed while empty, the generator's own
icon and a coloured border (`Style.param_source_button_with_generator_border_color`) when set;
click opens two filter-plus-list boxes, existing project sources and generators. Modifier
button: `Params/Modifiers_Button`, border `Style.param_modifier_button_with_modifiers_border_color`;
click opens one filter-plus-list box and choosing an entry appends it and closes. The native
popups are driven by C++ controllers a plugin cannot construct, so `EffectPopup.qml` rebuilds
them; middle click opens the "applied" list from the design.

## Custom tabs and parameters (compositions)

- `effect.supportsCustomParams()` is True for a composition, False for a layer.
- `effect.createAndAppendForm(-1, True)` adds a tab ("Tab 1"); `form.setDisplayName()` renames
  it; `effect.removeForm(form, True)` removes it. **`removeForm` also removes built-in tabs** and
  `createAndAddParam` also adds to built-in tabs, so the panel only offers both on tabs whose
  unique name is not `_mainForm`, `renderParams` or `colorManagementForm`.
- `form.createAndAddParam(pluginID, label, True)` with the IDs listed in its docstring. What
  comes back: `NumericParam`/`TimeParam` -> `DoubleParamBase`, `ColorParam`/`RectParam` ->
  `DoubleParam4DBase`, `ComboBoxParam` -> `ChoiceParam` (empty menu), `ImageParam` ->
  `FormGroupParam` with data type Image, `LinkParam` -> bare `Param`.
- `form.removeParam(param, True)` and `param.setDisplayName()` work on custom parameters.

## Layer tree (Selection Overview)

`Backend._build_tree` builds a second flat model: per 2D layer the rows Source, Mask, Transform
(modifiers as children, a modifier's image inputs below it), then "Other" with every other value
that is driven, including the values inside the Transform (they used to sit under the collapsed
Transform row, where the user did not find them). "Driven" for a multi-dimensional Param is resolved != stored; in **Single** mode
only dimension 0 holds the value, so compare that one alone or Scale reads as driven.
Tree rows share `_rows_by_id` with the Properties rows, so the same slots serve both.

## UI scale

`UICore.Theme.guiScaleFactor` is 1.0 at 100 %. The panel multiplies its own pixel sizes by it
(`u` in each QML file); the theme's fonts and `Theme.buttonHeight` (20), `mediumIconSize` (18)
are **inferred** to follow the preference on their own. Not checked at another scale.

## Generator and modifier slots

| Mode of a multi-dimensional Param | Generator | Modifiers |
|---|---|---|
| Unified | N-D effect at dimension 0 | N-D effects in `getModifiersList(0)` |
| Separated | 1D effect per dimension | 1D effects in `getModifiersList(d)` |
| Single | 1D effect at dimension 0 | 1D effects in `getModifiersList(0)` |

- `getModifiersList(numDimensions)` returns `None`, despite the docstring.
- **Reading a modifier list fixes its arity.** After `getModifiersList(0)` on a Unified
  position, switching to Separated and adding a 1D modifier is silently refused. A Param never
  read accepts it. So the panel reads the list of a multi-dimensional Param only when the user
  opens its modifier popup, and uses "resolved value differs from stored value" to mark it as
  driven. One-dimensional Params have no such problem and are read freely.
- `getGeneratorEffect(d)` returns `None` in Unified mode even when a generator drives the Param.
- Nothing else reveals a multi-dimensional Param's modifiers: `param.getParams()` and
  `getSharedParams()` stay empty after a modifier is added (`probes/probe_transform.py`). The
  pin also survives a Unified -> Separated -> Unified round trip. So the backend remembers which
  Params' lists it has already read (`_read_lists`, keyed by layer + Param path) and reads only
  those passively.
- A `Transform2DParam` / `Transform3DParam` takes a generator: the only class is
  `Autograph.AffineTransform2DParamSwitchGenerator` / `...3D...` ("Switch"), and
  `canSetGeneratorEffect` is True for it. Transform modifiers: Transform, Card 3D, Change Anchor
  Point, CornerPin, Follow Path, Follow Point Track, Parent Transform, Parent Transform (3D -> 2D).
- `a.setDriverParam(b, -1, -1, True)` links Param `a` to `b` (tested transform to transform of
  another layer). Afterwards `getDriverParam(0)` is `(b, 0)` and `getGeneratorEffect(0)` returns
  an Effect with **empty** display and unique name, so "alive" checks fail on it.
  `setDriverParam(None, -1, -1, True)` removes the link.
- `canSetGeneratorEffect(effect, d)` is accurate; `addModifier` has no return, so compare
  `getNumModifiers()` before and after.
- A modifier's `.enabled` attribute and its `enabled` Param are the same switch; setting the
  Param is undoable.
- Building the UI names of all ~200 image modifiers takes about 12 s (`Effect(classID)` once
  each). `ap_catalog.py` does it a few per event-loop turn and caches the names in
  `%LOCALAPPDATA%\Maxon\Autograph-autograph_4d-catalog.json`.

## Editing

- `setValue(v, InvalidTime, d, True)` raises `ValueError` on a keyed dimension; pass the Param's
  time there, which adds or updates a key. Param time is
  `timeline.mapTimelineToParamTime(param, timeline.timecodeToSeconds(timeline.currentTime))`.
- In Single mode, setting dimension 0 sets every dimension.
- `Curve.removeKeyFrame(t)` has no undo flag: removing a key from the panel cannot be undone.
- `param.resetToDefault()` did not restore a value set with `setValue` (cause unknown).
- Adding or removing a generator can clear the timeline selection. The backend puts it back
  (`_structural_edit`).
- `timeline.currentTime` is writable with a `Timecode`.

- `param.resetToDefault()` does nothing from Python (retested on rotation, opacity, position).
  Defaults are read from a fresh, unattached object instead: `Autograph.Layer2D()` params are
  readable without adding the layer; an effect is rebuilt from a class ID with the same display
  name, `dataType` and `dataTypeArity` (the API gives no class ID for an existing Effect).
- Links: `a.setDriverParam(b, -1, -1, True)` works numeric to numeric with equal dimension
  counts (value follows, `getDriverParam(d)` reports it, also in Unified mode). The
  per-dimension form `(b, 0, 0)` gave an unexpected value in `probes/probe_menu.py`; unused.
- `Curve.clear()` removes all keys (no undo flag); the constant value stays.
- The API returns the same Python wrapper for the same object (`getGeneratorEffect(0) is
  timelineRow.model[0]`), so `is` finds a selected generator inside a layer. A wrapper you
  constructed yourself (`Autograph.Effect(id)`, `Layer2D()`) is **not** identical to the one the
  API returns for it later.
- Effects have no parent accessor. `Backend._find_owner` walks the active composition's layers
  to find the layer and slot a selected generator / modifier belongs to.
- The Inspector's right-click menu is not QML; its English texts are in the translation file
  (`:/com/leftangle/AppLib/localization/Autograph_en_US.qm`, dumped to `probes/out/qm_strings.txt`).

## Reaching Autograph's QML-side objects (icons)

- PySide cannot convert `LA_1_0::AGProject*` from `item.property("project")`, but a QML helper
  can: `property QtObject model: target.project.effectPluginModifierFlatModel` read back from
  Python arrives as a usable `QAbstractProxyModel`. Any item with a `project` property works
  (title bar, timeline, Inspector).
- That proxy is filtered (0 rows until a popup opens); `proxy.sourceModel()` is
  `EffectPluginFlatModel` with one row per effect plug-in (371 here, OFX included) and the
  roles `displayText` (0) and `iconUrl` (258). Icon files are not named after the effects
  (Cloner = `Generators/Instancer`, Math = `Modifiers/Num_Math`, OFX = a PNG in the bundle).
- Four UI names carry two icons (Transform, Noise, Oscillate, Polygon); `ap_icons.lookup`
  settles them by generator / modifier folder and data type.
- **Do not fetch role 257 (`plugin`) from JavaScript.** `model.data(idx, 257)` in QML gave the
  plug-in's properties (`pluginID` = `com.leftangle.AppLib.<class>`, `label`, `categories`...),
  and Autograph then crashed on quit with 0xC0000374: the engine takes ownership of the returned
  objects. From Python the role is simply not convertible. Dump: `probes/out/plugins_dump.txt`.
- An Effect instance has no class or plug-in ID, so a renamed effect loses its icon.

## Lifetime

- Register `onProjectAboutToClose` and `onApplicationClosing` (module-level functions) and drop
  every handle / stop every timer there. Without them the test run ended in `0xC0000005` on quit.

## QML

- Autograph's icons: `image://plugin-res/com.leftangle.AppLib/Icons/<folder>/<name>` (no
  extension). The full list is in `probes/out/qrc_files.txt`.
- `UICore.SpinBox` signals: `editingStarted`, `editingFinished`, `fastEditBegin`, `fastEditEnd`
  (drag). A `value` assigned before `minimum`/`maximum` are set is clamped to the default range
  and shows 0; start the value binding in `Component.onCompleted`.
- `UICore.Popup` is a `QQuickPopup`: `dim` is a FINAL property, so a component based on it
  cannot declare its own `dim`.
- `UICore.DesktopListView` is a `ListView` with Autograph's scroll bars; it worked as the panel's
  row list. Delegates take `width: ListView.view.width - ListView.view.rightMargin`.
- A new panel opens as a small tab beside the Project panel; the user has to dock it somewhere
  larger.

## Not found

- A way to launch Autograph without OFX plugins. The command line has `no_init_scripts`,
  `no_server`, `exe_script` and `show_console` only. `tools/set-test-env.ps1` sets
  `AG_OPENFX_PLUGIN_BLACKLIST` for test runs, but whether Autograph honours the format used is
  **unverified**: the log shows nothing either way.

## Layer Image and presets (2026-11-30)

- **Verified** (`probes/probe_layerimage.py`, dump `probes/out/layerimage_dump.txt`): the
  Layer Image generator (`Autograph.GetLayerImageGenerator`) has `layerSource` (entry IDs
  `PreviousLayer`, `NextLayer`, `LinkedLayer`, `ThisLayer`; default `PreviousLayer`) and
  `which` (`Source`, `SourceWithTransform`, `SourceWithEffects`, `PostBlend`; default
  `PostBlend`). Setting the `layer` Param's generator to a layer does not change
  `layerSource`: it has to be set to `LinkedLayer` or the link is ignored.
- **Verified**: a `ChoiceParamEntry` exposes only `entryID`, no label.
- **Verified**: a layer has `getIndexInComposition()` but no way to ask for its composition.
  Layer unique names are unique per composition only (two source-less layers in different
  compositions are both `Null`).
- **Verified**: `getValues(INV)` of every value Param of a Layer2D is plain JSON (floats,
  bools, strings). The image inputs `source` and `mask` are `FormGroupParam`s.
- **Verified** (`probes/probe_removemods.py`): `ModifiersList.removeModifier` by index or by
  object, in either order, does not crash in a clean scene, also after reading the modifiers'
  own Params, lists, generators and drivers. **Unexplained**: it crashed in the long
  `test_panel.py` scene on Plate's Rotation.
- **Inferred**: an Effect instance has no class ID accessor; presets find the class again by
  UI name, data type and arity (`Catalog.make_like`). A renamed effect cannot be re-made.

## Native editors: the Inspector's parameter tree inside our rows (2026-11-30)

- **Tested** (`probes/probe_native.py`, `probe_native2.py`; dumps `native_dump.txt`,
  `native2_dump.txt`): the QML-side project has `propertiesPanelFrontendObjectTreeUIPool` with
  `getOrCreateFormParamQAIM(formParam, node)`, `getOrCreateFormGroupParamQAIM(param, node)`,
  `getOrCreateEffectQAIM(effect, node)`, `getOrCreateOverviewQAIM(node)`. Each returns a
  `FrontendObjectTreeFilterModel` that `AppLib_D.FrontendObjectTreeViewWithoutHeader` shows
  with Autograph's own editors. Calling them from QML and keeping the result did not crash,
  also not on quit (the earlier rule about invokables returning QObjects came from the
  plug-in model's `plugin` role, whose objects the engine took ownership of; these are owned
  by the pool).
- The arguments are QML-side objects that Python cannot make. They come from the Inspector:
  an item of class `EffectDockContent*` has `effect` (with `uniqueName`, `getFormAtIndexQml`),
  `frontendObjectTreeNode` and `propertiesPanel`; the item `PropertiesPanelContent*` has
  `project`. A node has `param`, `getChildParamNode(uniqueName)` (finds a Param anywhere
  below the node's effect, groups are skipped) and `getChildNodeByPathElement(element)`
  (a generator's element is its name: `source` node, then `"Gradient"`).
- **Tested**: the model lists the CHILDREN of the node. A layer's form model has no Source
  (the Inspector shows it in another dock); `getOrCreateFormGroupParamQAIM` on the `source`
  node gives the generator with all its rows; on a Gradient's `gradient` node the gradient
  editor and the stops; on a plain value (`opacity`) nothing.
- **Tested**: the Inspector's dock exists while the Inspector is a hidden tab (`isVisible()`
  is then false: do not ask for visibility). There can be several docks; the one whose
  `effect.uniqueName` equals our target's is picked in QML.
- **Inferred**: the path element of a modifier is its unique or display name too
  (`NativeParam.qml` tries both). Not tested with a modifier.
- The tree view expects `propertiesPanel`, `rowBackgroundOpacity` and `itemOnPressEnabled`
  on itself (the Inspector declares them inline, `PropertiesPanel/PropertiesDockTreeView.qml`).
- Autograph's own colour selector (`ColorPanel/ColorSelector.qml`) needs a C++
  `ColorSelectorController` and cannot be instantiated by a plugin; hence our `ColorPicker.qml`.

## Selected tags (2026-12-01)

Tested by `probes/test_panel.py` (`s_tags`, `s_tags_mouse`, `s_cap_tags`).

- **Identity is enough to keep a selection of modifiers.** `lst.getModifiers()` hands out the
  same Python wrapper for the same modifier on every call, also after the tree was rebuilt:
  `Backend._tag_sel` is a list of those wrappers and is compared with `is`. Row ids are not
  usable for this, they are new after every rebuild (and selecting a tag rebuilds).
- Where a selected modifier sits is looked up when needed (`_mod_rows`: every tag the tree
  shows, as tree row / dimension / index / modifier), never stored: indices shift when a
  modifier above is removed.
- Removing several: from the bottom of the tree up, each one found again in its list by
  identity just before `removeModifier(i, True)`, all in one undo macro. A modifier on
  another selected modifier's input therefore goes first.
- Several modifiers of the same kind in `_ptargets` are edited together by the same path
  mechanism as several layers (`_resolve`); "same kind" is `_preset_key` (display name, data
  type, arity). Seen for two Blurs: one edit of Size changed both.
- A `Repeater` over a JS array from a model role re-creates all its delegates whenever the
  role changes. A delegate that is under the mouse then loses the press (no release, no
  cancel). The tags use `model: tags.length` and read `tags[index]`, so they survive a
  change of state; do the same for anything inside a row that must take a drag.
- The crash on removing modifiers recorded on 2026-11-30 did not show here (two Blurs
  removed from a fresh layer's source late in the run, by a real Delete key).

## Channels row (2026-12-01)

Tested by `probes/test_panel.py` (`s_channels`, `s_cap_channels`): a Blur's Red / Green / Blue
/ Alpha are four `BoolParamBase` Params next to each other in its main form, with exactly
those display names. `Backend._channel_run` recognises such a run by class and display name
(the unique names were not relied on). The Channels row is a value row without a Param of
its own: its `params` are the four child Rows. That is safe because every slot checks
`_alive(row.params[0])`, which is False for a Row. A row built this way must set
`canKey / canGen / canMod / canDim` to False and give a `filterLabel` that names its
children, so that the name filter finds it.

## Shared and exposed parameters (2026-12-02)

Probe: `probes/probe_expose.py` (dump `probes/out/expose_dump.txt`). Code: `ap_backend.py`
`_timeline_menu`, `_timeline_run`, `_row_command`, `_row_pairs`, `_is_shared`;
`qml/components/OlNativeMenu.qml` `run(onLayer, entryID)`.

**What the Python API does not do.**
- `Param.shareParamWith(other, thisDim, otherDim, pushUndo)`: **tested**, does nothing, in
  either direction and with every combination of arguments tried (no share, no undo entry,
  no exception).
- `TimelinePanel.getClipboard(rows, []).storeInSystemClipboard()` does not switch on the
  Paste entries of Autograph's menus (**tested**): they want Autograph's own Copy.
- Exposing a Param to the composition has no API.
- `Param.getSharedParams(dim)` works (**tested**): after a native share it lists the other
  Params (each of three shared ones lists the two others), after an expose also the
  composition's new Param. `getDriverParam(dim)` gives the composition's Param after an
  expose. `Param.unshare()` has no undo flag and was not needed.

**The menu of a parameter row.** Both the Inspector and the Timeline build it in C++, as a
`UICore.Menu` named `contextMenu`, like the Timeline's layer menu (outliner.md).
- Timeline: select the row (`tl.getRow(param, dim)`, `tl.revealItem(row)` so that the tree
  has it, `tl.setSelectedRows`), then `compositionPanel.onClick` with the right button on
  the selected row. This is what `OlNativeMenu.qml` does for any selected row.
- Inspector (**tested**, menu read; not used): the items whose class name starts with
  `PropertiesDockTreeView` have `handler` (a `FormTableViewHandler`) with
  `onClick(button, modifiers, x, y)`, x and y in the tree view from `getTreeView()`. Not used
  because the row must be one the Inspector shows (its tab, its fold state).
- Entries (entryIDs): `rename`, `copy`, `paste`, `pasteReplace`, `mirrorPasteKeyframes`,
  `selectAllKeyframes` (Timeline only), `pasteShared`, `pasteLinked`, `unshare`, `disconnect`
  ("Remove Generator" / "Remove Link"), `followTime` (checkable), `exposeAsCompositionParam`,
  `resetToDefault` (twice: "Reset" and "Apply Default Value"), `removeAnimation`,
  `revealTimeline` (Inspector only), `jumpToController`, `showDepsList`, `showSharesList`.

**Tested through the Timeline's menu** (all on a 2D layer's Opacity and Position):
- `copy` on one row, then `pasteShared` on one or two rows at once: the Params share one
  value (set one, read the others); undo entry "Paste"; one undo step.
- `unshare`: undo entry "Unshare Param", undo shares again. On a two-dimensional Param in
  unified mode the row of dimension 0 is the whole Param; `unshare` on the row of dimension 1
  unshared both dimensions.
- `exposeAsCompositionParam` on one or two rows at once: the composition gets a form "Tab 1"
  with Params named like the originals, and each original gets that Param as its driver. One
  undo step ("Expose Parameter(s) to Composition"), which removes the tab again. No dialog.
- **The commands run inside `trigger()`**: the Timeline's selection can be set for the
  command and put back in the same Python call, before any poll or the user sees it
  (`_timeline_run`). The copy and the paste can also be in one call.

**How the panel uses it.** "Paste as Shared" runs Autograph's `copy` on the row of the Param
that the panel's own Copy remembered (`_clip["param"]`), then `pasteShared` on the rows of
every target's Param. "Unshare" and "Expose as Composition Parameter" run their entry on
those rows. Enabled states are the panel's own guess (same Param class copied; `_is_shared`;
not on a composition's own Params, which have no Timeline row); when Autograph's entry is
greyed or the row is not there, the reason is shown as a message.
Side effects: `revealItem` unfolds the layer in the Timeline and it stays unfolded; the
scroll position is put back; Autograph's clipboard holds the copied Param afterwards.

**Not tested:** separated dimensions (`_row_pairs` selects every dimension's row), Params
inside generators and modifiers, other kinds than numbers, a Timeline visible on screen.

**A probe that dies while loading looks like a hang.** `__file__` is not defined for a
script run with `--exe_script`; a module-level use of it raises, nothing quits Autograph, and
the runner closes it after its timeout with an empty dump. `probe_layermenu_visible.py`
"hung" for this reason. Derive paths from `AG_PROBE_OUT` (`OUT`).

## Parenting group: Reset Parent and New Parent (2026-12-04)

Design: `designs/Attribute Manager/Attributes Panel_Details.png` (Parenting: Inherit Dimension,
Dimension, Reset parent, New Parent). Built: Dimension (before), Reset Parent and New Parent;
Inherit Dimension is not (the user did not ask for it, and no Param for it was found).

- Neither row has a Param: their static dict carries `parentCtl` ("reset" / "new"), `_row_state`
  sends them to `_parent_state`, `setValue` on the reset row to `_set_reset_parent`, and the New
  Parent field (`editor: "layerRef"`, `ParamRow.qml` `layerRefEditor`) calls `parentCandidates`,
  `setNewParent` (through `EffectPopup.qml` in mode "parent": only the layer list) and
  `dropNewParent` (a layer dragged onto it; which layer: `_dropped_layer`, as for Layer Image).
  `valueMenu` returns nothing for them (no Param), so they have no right-click menu.
- The work is `ap_parent.set_reset` / `set_new_parent` on every target layer, in one undo macro
  (`_parent_edit`). The meaning (the user's): the layer stays where it was put in the Outliner's
  tree, but follows no layer / another layer. That tree place is `ap_parent.PLACES`, saved in
  the project by this panel too (`save_project` / `load_project`; `AttributesPanel` became a
  `_ProjectPanel`). The Reset Parent tick is a flag of its own (`ap_parent.RESET`): only the
  user clears it (choosing a New Parent ticks it; nothing clears it but the checkbox). See
  outliner.md "The rows are the render order".
- Both keep the layer in place on screen (`ap_parent.set_parent`), so does a layer dropped on
  the Transform button now (`_link_layer` `as_parent`; that drop also puts the layer below its new
  parent in the tree, unless Reset Parent is ticked: then it is a New Parent). A drop on the 3D transform row does the same (since the
  second round of 2026-12-04 `ap_parent` links on the transform the layer uses).
- A loop is refused by `ap_parent.set_parent`, which walks the parent's real parents.
- **Tested** 2026-12-04 by `test_panel.py` `s_parenting` (three fresh 2D layers, turned and
  scaled; world matrices compared before and after every step): rows, reset on / off, candidates,
  choice from the list, drop, loop refused, the popup in mode "parent". Not tried by a real mouse:
  the field, the popup and a real drag onto it.

## Inherit Dimension (2026-12-04)

The design's last Parenting row, built at the user's request, **off by default** (their choice
after the crash findings in outliner.md "3D layers and parenting"). A `parentCtl: "inherit"`
row (bool editor) above Dimension; `_set_inherit` -> `ap_parent.set_inherit` (the set
`ap_parent.INHERIT`, saved as "inheritDimension" with the other parenting data). The poll calls
`ap_parent.sync_dimensions(tl.activeComposition)` while any layer has it on. The Dimension row
and the layer strip's 2D / 3D switch go through `_switch_dimension` ->
`ap_parent.switch_dimension`, and the poll returns at once while `ap_parent.busy()` (a switch
is waiting): with the poll running, a staged switch crashed Autograph in every run of the first
round. **Second round, same day:** the poll now calls `sync_dimensions` always (it also repairs
links and puts children's values back, outliner.md "3D layers and parenting"); nothing is
refused; a 3D layer can get a New Parent. **Tested** by `test_panel.py` `s_inherit1`..`s_inherit6`:
default off, saved, the child follows to 3D with its link on `transform3D` and stays in place,
the parent switched while its child is 3D, the child follows back, a 2D layer below a 3D one, a
3D layer below a 2D one, a 3D layer re-parented, no message anywhere; and `s_dim_roundtrip*`.
Not tried by a real mouse; not tried: chains of three or more levels.

## Selection Overview for every object, and shapes (2026-12-04, branch `selection-overview`)

Probes `probes/probe_shapes.py` (dump `shapes_dump.txt`) and `probes/probe_usd.py` (`usd_dump.txt`);
tests `test_panel.py` `s_overview1`..`7` (run alone with `AG_ONLY=s_overview,s_cap_overview`).

**Every target gets tree rows** (`_tree_target`, was `_tree_layer` for `Layer2D` only): the strip,
a slot per top-level transform / image input (on a 2D layer still Source, Mask, Transform), and
the driven values (`_driven_names`) under "Other", for a composition under "Parameters" (its
custom parameters). The ten-tick scan for values that became driven now covers every strip.
**Known gap (tested):** a modifier on a multi-dimension custom parameter is not seen unless it
changes the value (the old rule about modifier lists that must not be read passively).

**Shapes, what the API gives (tested).** The Shapes generator (`Autograph.ShapeLayerRenderEffect`)
has `content`, a `ShapeGroupParam` (a `Param` and a `ParamList`); **`content` and the generator's
other switches are not in its form**, only `enabled` is (so `_effect_tabs` adds them by hand).
The list's entries (`getParamList()`): `ShapeGroupParam` (a folder: `enabled`, `blendMode`,
`opacity`, `mask`, `transform`, and its own list), `GeomGroup2DParam` (a shape: `visible`,
`animatedVisibility`, `transform`, `booleanOp`, retiming; its list holds `Path2DParam`s),
`FillStyleParam`, `StrokeStyleParam` (both: `enabled`, colours, extrude...), `ShapeInstancerParam`
("Shape Cloner"). **Only `ShapeGroupParam()` and `ShapeInstancerParam()` can be constructed from
Python** (the style and geometry classes are not in the module), and a Param made that way has an
**empty unique name** that cannot be set (`setUniqueName` exists on Effects only). `addParam` /
`removeParam` / `moveParam` work with undo; an entry can be moved to another list by
`removeParam` + `addParam` of the same object (tested, that is how a new entry gets into a folder).
`createCompositionFromSVG(path)` gives a layer with a filled Shapes generator (everything in one
folder); it is how the test gets shapes.

**Rows.** Tree: `_tree_shapes` makes `tshape` rows below Source (`TreeRow.qml` `shapeComp`: eye
at the FX button's place, plus at the add-modifier button's place). Properties: `ShapeGroupParam`,
`GeomGroup2DParam` and `ShapeInstancerParam` left `NATIVE_CLASSES`; `_add_param` gives a shape
entry a `group` row with `shapeKind`, `shapeKey` (names from `content` down; the tree row has the
same, `revealShape` matches them), `shapeSig` (the entries' names: a change means rebuild) and
the buttons (`ParamRow.qml` `groupComp`). `SHAPE_KINDS` / `SHAPE_ICONS` name the classes; an
unknown class in a folder becomes kind "item".

**The plus: Autograph's own add menu (tested).** The Inspector's delegate fills it with
`param.populateUIMenuModel(menuEntry)` on the QML-side Param; `ShapeMenu.qml` does the same with a
`UICore.MenuEntry` of its own and reads `entries` (text, `trigger()`): Add Path Group, Add Fill,
Add Stroke, Add Shape Group, Add Shape Cloner. The Param comes from the Inspector's node tree:
dock of the layer, `getChildParamNode("source")`, `getChildNodeByPathElement("Shapes")`,
`getChildParamNode("content")`.
- **Only the top list can be reached.** The entries of the list have no nodes in the Inspector:
  not by name, not in the model of the `content` node (0 rows), of the `source` node (the
  generator row has only its three switches) or in the overview model (which has no Source at
  all). They belong to the Timeline's tree. So the menu is always the top list's, and
  `beginShapeAdd` / `endShapeAdd` move what it added into the folder the plus was on.
- Running an entry **selects the new entry in the Timeline**; the selection is put back.
- **The dock must be matched by composition too**: layers of two compositions can share a unique
  name ("Null"), and the Inspector's docks are looked up again only some 0.6 s after a target change.
- The node model's roles (seen by reading them once): 257 the row's text, 258 the node, 271
  `{param, rowDimension, node, timeProvider}`, 273 the Param, 278 the effect, **279 the plug-in:
  reading it crashed Autograph on quit** (the known rule about the `plugin` role; a sweep over
  all roles or all properties of such an object must not be written again).

**3D assets: no hierarchy (tested, not solved).** A `Layer3D` made from `importUSDAsset` (a USD
file with nested transforms and meshes) shows the API only `scene` (an opaque `Param`: no children,
no generator, no driver) and `Object3DList` ("Edited Primitives", empty until primitives are edited
in the Inspector). The Inspector lists the hierarchy with `AppLib.SceneGraphTreeModel { project;
rootItem: effect.sgRootItem }` in `Scene3DEffectPropertiesDockContent.qml`, a dock made for the
**scene effect**, not for the layer: with the layer selected, the layer's QML effect has no
`sgRootItem` (it has `updateScene`, `createPrimParam`, `editSelectedPrimitives`), its `scene`
Param has no generator, and no scene-graph model exists among the window's objects. Not tried:
selecting the asset in the Project panel so that the Inspector shows the scene effect and then
taking `sgRootItem` from that dock; the Timeline's tree of the layer.

## Tabs for objects that are not 2D layers, and presets from an effect's row (2026-12-04, branch `properties-tabs`)

**Tested** (`probes/probe_forms.py`, dump `forms_dump.txt`): camera, light, mesh, material and 3D
asset layers each have ONE form, `_mainForm` "General". Markers and contents: camera `camera`
("Projection" group), `transform`, `importChan`, `animatedVisibility`, `retiming`; light
`light_type`, `intensity`, `color`, `texture_map` ("Environment Map"), `enable_shadow`,
`shadowOptions`, cone / sun values, `transform`, `retiming` (all light kinds are one class,
`LightLayer`, told apart by `light_type`); mesh `meshParam`, `transform`, `material`; material
layer `materialParam` (no transform); 3D asset `scene`, `transform`, `Object3DList`; audio layer
`audioSource`, `volumeGain`. A media file imported from a still or a sequence is an `Effect`
"Footage" with one form too (marker `inputFile`; a file with sound has a second form, per the
user, not seen here). A composition has three forms (General, 3D Settings, colorManagementForm).

`ap_hints.layer_tabs(names, transforms)` splits a non-2D layer's main form: base tab (label from
`LAYER_KINDS` by marker, else "General"), "Transform" (every Transform-class Param at the top:
**the user's rule, transform is always its own tab next to the base settings**), the kind's own
tabs, "Time" (`LAYER_TIME`). `effect_tabs` got `EFFECT_REST` (what the rest of a split is called
and where it goes): a media file is Source / Video / Aspect. `Backend._effect_tabs` calls
`layer_tabs` for a `LayerBase`, `effect_tabs` for other effects; compositions are not split. To
give another kind its tabs: one line in `LAYER_KINDS`.

**Presets on an effect row.** `ParamRow.qml` `effectComp` has a star left of the FX button
(`rowPreset_<id>`, `rowFx_<id>`); it opens the same `presetPopup` with `rowId` set
(`Main.qml` `openRowPresetPopup`), which then calls `presetsFor` / `savePresetFor` /
`applyPresetTo` (the row's effect in every target) instead of the three slots that work on what
the Properties show. **Tested** by `test_panel.py` `s_object_tabs`, `s_row_preset*`. Test note:
QML delegates of rebuilt rows exist one frame later; look for their items in the next step.

## The value menu on several selected values (2026-12-05, **tested** by script)

`menuAction(rid, arg)`: when `rid` is one of several ids in `_sel_rows` (Main.qml `selRows`) and
`arg` is in `MENU_MULTI`, the entry runs on the clicked row and on every other selected row whose
own `valueMenu` offers it enabled (`_menu_rows`), inside one undo macro; the single-row code is
`_menu_action`. Special cases: `remove` goes to `removeParams`, `reveal` selects all the rows in
the Timeline (`_reveal_rows`), `key` only toggles the rows that are in the clicked row's state.
`_structural_edit` only sets a flag, so the row ids stay valid through the loop. Tested: reset,
key, clearanim, reveal on Rotation + Scale of a Null. **Not tried with several rows:**
pasteshared / unshare / expose (each runs Autograph's Timeline command once per row), pastelink,
clearmods, sub-rows of separated dimensions.

## A source dropped on a generator button (2026-12-03)

`SlotButton.qml` takes two kinds of drag: layers (`acceptLayers`, signal `layerDropped`) and
Project panel drags (`acceptSources`, key `ProjectPanelDragMimeTypeKey`, signal
`sourceDropped(data)`). `TreeRow.qml` (the strip's source button `apSource_<index>`, the slot
rows) and `ParamRow.qml` (a value's generator button) send the data to
`Backend.dropSource(rid, dim, data)`, which calls `setGeneratorFromDrag` on the next turn of
the event loop: the items come from `sp_backend.items_for_drag`, the first one with an effect
is set through `setGeneratorFromItem`. Refused with a message: a value that is not an image
input (`_dtype(p) != "Image"`), the composition the layers are in. **Why a turn later:** when
a source changes, Autograph rebuilds rows of its own panels and logs warnings of its own
(`FrontendObjectTreeViewDelegate.qml:90`); called from inside our drop handler they carry our
file name as a stack frame and the test counts them as the plugin's QML warnings. It also
keeps the project edit out of the drop event. **Tested** by script (`test_panel.py`
`s_source_drop`: the button's signal, the two refusals). **Not tested**: a real drag.

## Code, links to a layer, and lists that can be added to (2026-12-08, **tested**)

The user's list: the Shadertoy's Source code "bigger and able to be resized vertically"; "on the
switch there is normally a way to add inputs ... make this work in the attributes panel", also
for "other layer sources like the Shadertoy", "similar ... to how values are added to composition
custom tabs"; the Transition's before and after layer reference with "the same popup used for the
layer image ... Dragging and dropping a layer can be an additional way"; and the same for other
effects with such values.

**What the survey found** (every built-in generator and modifier, 174 effects, was made and
walked). Besides the classes the panel edits or embeds, the leaf Params of the plain class
`Param` are of four kinds, which the scripting API cannot tell apart (same class, data type
"Any" or none):

| Kind | Autograph's class (seen in QML) | Where |
|---|---|---|
| a link to a layer | `LinkParam` | Layer Image `layer`, Layer Size / Layer Source Time `layer`, Transition `beforeClipLink` / `afterClipLink`, Distance 2D and Orientation `link0` / `link1`, Speed `source` |
| a list of image inputs | `ImageParamList` | Switch `Inputs` |
| a list of user parameters | `UserParamList` | Shadertoy (generator and modifier) `userParams`, `preprocessorParams`; Channel Math `userParams` |
| other lists and bindings | `PinListParam`, `TriggerEventListParam`, crypto matte list, `Material3D`, `Table` | Spline Warp `PinList`, Replay Animation `events`, the reader's `cryptoMatteList`, the Text generator's materials, the table generators |

**Code.** The Shadertoy's `shader_source` is a `StringParamBase` (natively a `TextFieldParam`):
a row with `editor: "code"` when the name is in `ap_hints.CODE_PARAMS` or the value holds a line
break (`Backend._is_multiline`). `ParamRow.qml` `codeEditor` is a `TextEdit` in a `Flickable`
below the row (the row grows through `extraHeight`, as for embedded native editors); the grip
changes `boxHeight` and `setCodeHeight(name, px at 100 %)` keeps it (`codeHeights` in the
workspace state). **A QML font has no `styleHint`**: asking for it makes the whole component
fail to load ("Cannot assign to non-existent property"); the family is named instead.

**Links.** `p.setGeneratorEffect(layer, 0, True)` sets one, `getGeneratorEffect(0)` reads it back
as the layer, `setGeneratorEffect(None, ...)` clears it (**tested** on the Transition). The row is
a value row with `editor: "layerRef"` and `linkCtl`, which reuses the New Parent field and its
popup (`parentCandidates`, `setNewParent`, `dropNewParent` branch on `linkCtl`; `_set_link`,
`_link_state`). **`canSetGeneratorEffect(layer)` is not a test for a link**: a `UserParamList`
answers True as well, and every Param answers False for its own layer. `_is_link` therefore asks
with another layer of the composition (or a layer kept for the question) and also wants the name
to hold "link" or the label to hold "layer". Speed's "Source Transform or Position" is left out
by that rule: it wants a Param, which the layer list cannot give.

**Lists.** The scripting API lists the entries (`getParams()` of the list Param) but cannot make
one. The Inspector's object of the same Param can, and QML reaches it as NativeParam.qml reaches
a node (`node.param`):

- `ImageParamList.addImageParam()`: a new `FormGroupParam` of data type Image named "Source 1",
  "Source 2"... below the list; the panel then draws it as any image input.
- `UserParamList.paramTypes` (each with `entryID`, `pluginID`, `labelOverride`) and
  `addParam(entryID)`: the Shadertoy offers Float, Float 2D / 3D / 4D, Integer (1 to 4D), Color,
  Rect, Transform 2D, Transform 3D; the preprocessor list one type. A Float arrives in Python as
  a `DoubleParamBase` named "param_1", shown as "Float_1".
- `PinListParam.addSinglePin()` and four more; an expression list has `addFloatParam()` etc.

`components/NativeList.qml` finds the object and offers `adders` ([{id, label}]: the types of a
user-parameter list, else every `add...()` function of the object) and `add(id)`. `ParamRow.qml`
`ListAdd` is the plus; rows carry `listPath` (info rows of class `Param`, and group rows of that
class once they have entries). After an add, `Backend.listChanged()` rebuilds.

**An add changes the Timeline's selection** to the new entry, and the Inspector then shows that
entry instead of the layer: its dock for the layer is gone (seen for six seconds, until the layer
was selected again), so the plus would vanish after its first use. `listChanged` puts the
selection back at once; the dock is there again on the next look.

**Not done / not tried:** removing an entry (no command found: the scripting API has no list
functions on these Params, and the QML sources show no remove call); the plus for pins, replay
events, the other Switch generators and Channel Math (the generic rule should find their add
functions; the probe did not reach a modifier's node by the path it guessed, the panel's own
path was not tried for them); materials and tables; a real mouse on the editor, the grip and the
plus; undo of an add.


## The source button of a linked or shared value

The Inspector's source button (`ParamSourceButton.qml`) tells three things besides a generator,
and the panel's `SlotButton` now shows the same:

| State | Icon | Border (`UICore.Style`) |
|---|---|---|
| nothing | `Params/Link_OFF`, tinted `Theme.iconSecondaryBackgroundColor` | none |
| generator | the generator's icon, untinted | `param_source_button_with_generator_border_color` |
| linked to another Param | `Params/Link_From` (`Link_From_No_Follow_Time` when Follow Time is off) | the generator colour |
| other Params are linked to it | as above | `param_source_button_with_dependent_border_color` |
| shared | `Params/Link_OFF`, untinted | `param_source_button_with_share_border_color` |

Shared wins over linked-to, which wins over generator, as in the Inspector.

What the API gives (measured):

- A link shows up as a nameless generator (`getGeneratorEffect` returns an `Effect` with an empty
  display name and no Params); `getDriverParam(d)[0]` is the Param it is linked to.
- **Follow Time cannot be read**: nothing on the Param or on that Effect carries it. The panel
  always shows `Link_From`.
- Shared: `getSharedParams(d)` is not empty.
- **"Other Params are linked to this one" has no call.** The Inspector's controller has
  `slaveCount`; from Python only the other direction exists. Reading `getDriverParam` of every
  Param of a composition took about 0.3 s for 40 plain layers (3,360 Params), too long for a
  tick. `Backend._dependents_tick` therefore reads `DEPENDENT_SCAN_STEP` Params per tick and
  swaps the result in when a round is done, so a link made elsewhere is marked some seconds
  later. It covers the layers of the Timeline's composition only: not Params inside generators
  and modifiers, and not links from other compositions.

## Dragging a tag to duplicate it or to another value

A tag (a modifier's icon in the Selection Overview) can be dragged in any direction. Along its
own row it reorders (`moveTag`, as before). Onto the tag row of another value it moves there,
and with Ctrl held at the release it is duplicated instead of moved, also inside its own row
(`Backend.dropTag`, `tagFits`; QML: the tag's `MouseArea` and `tagTargetAt` in `TreeRow.qml`).
A rectangle selection therefore no longer starts on a tag, only beside the tags.

- **There is no call that clones an Effect, and an Effect cannot be asked for its class ID.**
  The copy is made the way a preset is applied: `_snap_effect` of the dragged modifier,
  `Catalog.make_like` by UI name, `_apply_snap`. That carries values, dimension modes and the
  generators / modifiers on its inputs, but no keyframes.
- **Keyframes are copied with `Curve.copy(otherCurve)`**, Param by Param along the same paths
  (`Backend._copy_animation`), and `enabled` is carried over. Checked: a modifier with two
  keyframes arrives with both. Not carried: links to other Params, and keyframes of effects
  nested inside the modifier.
- A move is "make it there, then remove the dragged one", in one undo macro. When the copy
  goes into the same list before the dragged modifier, that one has moved one index on.
- A row takes the modifier when it has a modifier input of the modifier's data type in its
  current dimension mode (`mod.dataType.name == _row_slot_type(row)`), the test that presets
  use. The QML asks once per row and drag, and shows the mark only on rows that fit.
- The row under the mouse is found with the ListView's `itemAt` in content coordinates; a
  mouse beside the tree has no target (rows scrolled out of sight would be hit otherwise).
- **Several tags**: a selected tag takes the other selected tags with it
  (`Backend._dragged_tags`: the selection in the tree's order; an unselected tag goes alone).
  Those that fit the value go, the others stay and a message says how many. The place is kept
  as "before this modifier" (an object, not an index), because indexes shift with every
  insert and removal. A modifier that only changes place inside its own list is moved with
  `moveModifier`, so it stays the same object and loses nothing.
- **Scrolling**: the tag's `MouseArea` keeps the mouse in window coordinates and tells the
  panel (`Main.qml` `tagDragMove`), whose `AutoScroll` scrolls the tree at its upper and lower
  edge and calls the tag's `retarget` after every step. While a drag runs the tree's
  `cacheBuffer` is raised so that the row of the pressed tag is not destroyed when it scrolls
  out of sight; with it the drag would end silently.
- The tag's tooltip opens beside the tags, where a selection rectangle starts. Keep it short.

## The Selection Overview starts closed

Every value's row, every modifier's row and every shape entry starts folded
(`default_collapsed` of `_tree_slot`, the modifier rows in `_tree_modifiers`, `_tree_shape`):
one line per value with its modifiers as tags. Layers and the "Other" / "Parameters" group stay
open. What the user opens is remembered as before (`Backend._collapse`, by row key).

A test trap that showed with this: right after a click that rebuilds the tree, the new rows'
items exist but are not laid out (two tags reported the same position). Let the event loop run
before reading positions.

## Cut-off text and the width of the names

- `components/CutTip.qml` goes inside any `Text` that elides: while the mouse rests on it and
  `truncated` is true, a tooltip shows the whole text (plus an optional `note`, which the value
  rows use for "the selected items have different values"). It is in the names of values,
  groups, effects and info rows, in a dropdown's current entry, a layer link's field and the
  one-line summaries.
- The width of the names was a share of the panel's width (27 %, between 96 and 170 px). It can
  now be dragged: `Backend.labelSplit` (unscaled px, 0 = automatic, kept in the workspace),
  `Main.qml` `labelWidth` / `valueX`, and the handle `labelDivider`, drawn only under the mouse.
  Double click goes back to automatic. The values keep at least 90 px.
- [tested] The handle is declared inside the ListView. **A child of a ListView (a Flickable)
  becomes a child of its content item and scrolls with the rows**: it is held in place with
  `y: rowList.contentY`.

## The mask box

The list at the top of a 2D layer's Mask tab (`ap_masks.py`, `ap_backend.py` "the mask box",
`qml/components/MaskBox.qml`; test `tools\test-masks.ps1`), after the "Masks" tab of Cavalry's
shapes. The rows `mask` and `maskOptions` are still below it and show the same things in full.

**What Autograph has (tested, `probes/probe_mask1.py` to `probe_mask3.py`, measured in captures of
the viewer).** A layer has one mask picture, the image input `mask`, and four switches in
`maskOptions`: `enableMask`, `invertMask`, `useMaskBbox`, `transformMask`.

- **Only the alpha of the picture counts.** Opaque black shows the whole layer, white with alpha 0.5
  half of it. There is no switch for the brightness.
- `transformMask` on (Autograph's default): the mask moves with the layer. Off: it stays where it is
  in the composition, which is what a Layer Image of another layer needs to mask where that layer
  is seen.
- **Several masks are Merge modifiers on `mask`**, the picture in `foreground`. What their modes do to
  the alpha of what is above them:

| In the box | Merge `mode` | Picture A, then B |
|---|---|---|
| Union | `SourceOver` | A and B |
| Subtract | `DestinationOut` | A without B |
| Intersect | `DestinationIn` | only where both are |
| Exclude | `XOR` | where one of them is, not both |

- **What the list starts from matters.** The generator below the Merges is a Constant named "Mask
  Base" (its output is unbounded by default, so it reaches past the frame). It is transparent when the
  first mask that is on is Union or Exclude, opaque when it is Subtract or Intersect or when
  everything is off. `ap_masks.settle` sees to it after every edit. The base is told by its display
  name, which copies and presets keep.
- **One mask read by its brightness or inverted**: a Shuffle with `alpha` = `LuminanceRec709`, an
  Invert with only `process_alpha` on and `infinite` on, at the end of the modifiers of that
  Merge's `foreground`. Without `infinite` only the picture's own rectangle is inverted (Autograph's
  own description). Brightness is measured in linear light: pure red counts as 21 %.
- A generator can be taken off `mask` and put on a Merge's `foreground` in one undo step: it is the
  same object afterwards, with its settings, and one undo puts it back.
- `canSetGeneratorEffect(layerImage)` says False when the picture uses the layer itself, directly or
  through other layers' masks, also through a Merge. It wants an Effect: for a project item ask with
  `getMainEffectInstance()`.
- A mask whose layer was deleted (a Layer Image without a layer) makes the whole masked layer
  disappear. The box writes "(deleted layer)" in red.
- The viewer can lag behind edits made by a script by several captures in a row: wait for the picture
  that is expected (`look` in the test), do not capture after a fixed pause.

**What the box does.** It reads whatever is on `mask`, however it was made, and changes nothing by
reading. A picture put straight onto the Param (in the Inspector) is the first line; it gets a Merge of
its own only when an edit needs one (`_own_merge`). A Merge in another mode is listed with that
mode's name, a modifier that is no Merge as a line without a mode. An added layer is a Layer Image
(`LinkedLayer`, `SourceWithEffects`), the layer is hidden (it masks either way), and `transformMask`
goes off when it is the first mask; with a source or a generator as the first mask it goes on.

- The box is a row of the kind `masks` whose `params` are the `mask` Params of the targets, so the
  generator popup works on it unchanged: `setGenerator`, `setGeneratorFromItem` and
  `setLayerImageFrom` add a mask when the row is a box.
- Slots: `dropMaskLayers`, `dropMaskSource`, `setMask(rid, at, "on" | "mode" | "channel", value)`,
  `moveMask`, `removeMask`, `toggleMaskOption`, `toggleMaskLayer`. `at` is the place in the modifier
  list, -1 for a picture put straight onto the Param. `_mask_edit` makes each of them one undo step.
- Several layers selected: the primary's list is shown (yellow title when the others differ). A new
  mask goes onto all of them, any other edit onto those that have the same mask at the same place.
- **Height.** The list is a window of three lines over the lines (a `Flickable` that is not
  interactive, because the lines are dragged to change their order; the wheel is taken by a
  `MouseArea` below it, which leaves the event to the Properties' list when there is nothing to
  scroll). A grip below it changes the height in whole lines; `maskHeight` / `setMaskHeight`
  keep it (px at 100 %, one value for every layer, in the workspace state as `maskHeight`).
- [tested] **The box is made anew with the rows after every change of its list**, so what has to
  survive that is kept by the panel (`Main.qml` `maskScroll`, `maskGrowFrom`): how far the list
  is scrolled, and that a mask was added at the end, so that the new box shows it.
- **Another mode**: one line in `ap_masks.MODES` (id, label, the Merge's mode, whether a list that
  starts with it starts from nothing). Measure first what the mode does to the alpha.

**Testing it** (`probes/test_masks.py`): [tested] `comp.getLayerByUniqueName(name) is layer` is
False for one and the same layer, and `==` too: two wrappers of one Autograph object are not the
same Python object, so compare unique names (the box refused every dropped layer until then).
The viewer draws the selected layer's handles over the picture: sample a capture away from the
middle line. More in testing-in-autograph.md.

**Second round (what changed, and why).**

- **What the list starts from is one rule** (`ap_masks.START`): `"whole"`, the base is always opaque,
  so a mask does the same wherever it stands and changing the first mask's mode no longer changes
  what the others seem to do. `"first"` is the earlier rule described above (transparent when the
  first mask that is on adds). A picture put straight onto the Param is an Intersect under the
  new rule (`NATIVE_MODE`), which is what it does over the whole layer. A new mask is a Subtract
  (`DEFAULT_MODE`).
- [tested] **One mask can follow the layer while the others stay** (`set_follow`,
  `probes/probe_maskfollow.py`): with `transformMask` off, a "Transform (Raster)" modifier
  (`Autograph.Transform2DModifier`) on the mask's picture whose `transform` is driven by the
  layer's (`setDriverParam(layer.param("transform"), -1, -1, undo)`) moves and scales the picture
  exactly as `transformMask` on does (compared in captures, moved and scaled). When all masks
  follow it is `transformMask` again and no modifier.
- **Several masks**: `setMasks` / `moveMasks` / `removeMasks` take a list of places; the old single
  slots call them. `ap_masks.own` gives a native picture its Merge first and says by how much the
  places grew; `move_many` keeps the moved entries' order. The selection lives in QML (line
  numbers, kept by the panel across the box being made anew, with the layer's name).
- [tested] **The handle between names and values lay over the box** (`Main.qml` `labelDivider`: a
  child of the ListView itself, 7 px wide, down the whole list) and took presses on a mask's
  name at that x. A delegate's `z` does not help against a child of the view; the handle now
  refuses the press when the row under it is the box (`mouse.accepted = false` in `onPressed`
  lets it through to the items below).
- [tested] **Icons of renamed effects**: icons go by UI name, so "Mask Base" and a Merge named
  after its layer had none. `_class_name` reads the name of a fresh effect of `getClassID()`
  (2027.1), once per class, as the fallback in `_eff_icon` and `source_icon`.
- **Ending the test**: `test_masks.py` ends the process outright (`os._exit`) after closing the
  project, because of the next point.

[tested] **Autograph 2027.1 does not come to an end when it quits while a Layer Image sits on a
layer's `mask`**, in a scene whose layers a script made: the process stays, without using the
processor. Measured from "about to quit" in the log to the end of the process, one case per
run: no mask 2 s; a Layer Image put on `mask` with the API alone (no plugin code involved):
never; the same on `source`: 10 s; put on `mask` and taken off again: 11 s. A test therefore
takes its masks off before it quits. [untested] Whether a project made by hand does the same.

**Not done / not tried:** feather (Cavalry has one for all masks; here a Blur on `mask` or on a Merge's
`foreground`); animated switches and modes (the box shows and sets the constant value and says so when
Autograph refuses; keyframe them in the rows below); a masked 3D layer; adjustment layers as masks
(a Layer Image shows nothing of them, node-graph.md); a real mouse, and real drags out of the
Outliner, the Sources panel and Autograph's own Timeline and Project panel.

## Tabs remembered between objects

The tabs shown are one list of ids (`Backend._active_tabs`). An object with other tabs (the
active composition when nothing is selected, a camera, an effect opened in the breadcrumb)
replaced that list, so the next 2D layer started on Position again. `_remember_tabs` now notes
the shown tabs under the tuple of the present tabs' ids (`_tab_memory`) whenever the tabs are
rebuilt and when the breadcrumb is entered or left, and `_build_tabs` takes them back when the
tabs it built are the same set and none of the current ids fits. Going from one layer straight
to another of the same kind never dropped the tabs and still does not use the memory. The
memory is per kind of object (same tab ids), not per object, and lives for the session.
Test: `tabs_remembered` in `test_panel.py`.
