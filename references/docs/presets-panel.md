# Presets panel: findings

Read this before changing `pp_backend.py`, `pp_library.py`, `qml/Presets.qml`, the preset
stores (`ap_presets.py`, `rq_presets.py`) or anything that lets one panel act on another
(`ap_live.py`). Built 2026-12-04 on Autograph 2027.0.1; the claims below carry the labels of
`references/AGENTS.md`. The user's own description is in `documentation/panels-overview.md`,
"Presets panel". Test: `tools\test-presets.ps1` (`probes/test_presets.py`, 74 checks).

## What is where

| Piece | What |
|---|---|
| `ap_presets.py` | Layer / generator / modifier presets (one JSON file). `shared()` is the one store of every panel; `version` grows on each change; `use_file(path)` for tests. A preset may carry `kind` ("layer", "gen", "mod"); older ones do not |
| `rq_presets.py` | Output presets of the Render Queue (built-in list + the user's file), the same `shared()` / `version` / `use_file` |
| `pp_library.py` | The panel's own file: favourites and the user's folders, holding **refs** ("a:<id>", "r:<name>"), never copies |
| `ap_live.py` | Registry of the panels' backends (`init.py` registers each one it makes); `get(kind)` prefers the one on screen |
| `pp_backend.py` | The panel. Also two module functions other panels use: `layer_from_preset` and `snap_layer` (a non-polling Attributes backend does the work) |
| `qml/Presets.qml` | Two `RowModel` lists side by side, the Sources panel's look and mouse rules |

Hooks in the other panels:

- Attributes (`ap_backend.py`, "presets of the Presets panel"): `setSelectedRows` (Main.qml
  `onSelRowsChanged`), `selected_slots`, `presetFits`, `dropPreset`, `apply_preset_to_selection`,
  `moveTag`; QML: `SlotButton.acceptPresets` / `presetFits` / `presetDropped`, the tag drop
  area and the tag drag in `TreeRow.qml`.
- Outliner: `saveLayerPreset`, `presetIsLayer`, `dropLayerPreset` (reuses the Project-panel drop
  placement: `externalDropBegin` / `externalDropEnd`), the "savePreset" menu entry; QML:
  `OlDropArea.presetCheck` / `presetDropped`.
- Render Queue: `preset_targets`, `preset_to_selection`.
- Sources: `selected_compositions`.

## Autograph's Generators / Modifiers menus (2026-12-04, **tested**)

`probes/probe_effect_menus.py` dumps every menu-bar menu (`probes/out/effect_menus.json`).
The menu bar's buttons are `MenuBarButton` items; `button.text` is the menu's title, and
`button.model` a tree of `MenuEntry` objects with `text`, `entryID`, `icon.source`, `entries`
(the same objects `init.py` uses for the Panels menu).

- Generators and Modifiers: top level = data type ("Image", "Numeric", "Numeric 2D", ...,
  "2D Geometry", "Multi-type"), each with its own icon (`EffectsCategories/Mod_Main_Cat_*`).
  Image modifiers have one more level, the category ("Blur And Sharpen", "Channels", "Color",
  "Distort", "Filter", "Keyer", "Matte", "Stylize", "Time", "Others"), each with an icon
  (`EffectsCategories/Mod_Cat_*`; "Filter" has none). Other data types list the effects
  directly.
- A leaf's `entryID` is the effect's class ID with Autograph's own prefix:
  "com.leftangle.AppLib.BlurModifier". The Python API names the same class
  "Autograph.BlurModifier" (`getModifiersClassID`, the catalog). **Match by the part after the
  last dot.**
- The same effect name can be a generator and a modifier ("Gradient": GradientGenerator,
  GradientModifier), so a preset's kind matters.
- `EffectMenus` (pp_backend) reads the two menus once, when the panel first polls (the QML
  engine is not touched at import), and builds `(kind, class name) -> path` with each step's
  text, icon and menu order. The "All" sub-folders are that path; an effect the menus do not
  know falls back to [data type, effect name].

## Telling generator presets from modifier presets (**tested**)

A preset of `ap_presets` says "fx:<name>|<data type>|<arity>" and stores the effect's class
IDs (`data.classIds`), but before this panel not whether it is a generator. `_ap_kind`: the
stored `kind`; else the menus (`kind_of(classIds)`); else
`Autograph.app.getGeneratorsClassID(et)` / `getModifiersClassID(et)` membership; then the result
is stored with `set_kind`. The test saves two presets without a kind and checks both are found.
New presets get the kind when saved (Attributes `savePreset`: from the breadcrumb's entry;
Outliner: "layer").

## Fits and darker presets (**tested**)

A generator / modifier preset fits a value when its data type equals the value's slot type
in its current dimension mode (`ap_backend._slot_type`: "Image", "Numeric", "Numeric2D" for a
unified 2D value, ...) and the value takes that kind (`canGen` / `canMod`). The Presets panel
polls `selected_slots()` of the Attributes backend and draws the presets that fit none of them
darker. Applying still asks Autograph (`canSetGeneratorEffect`; for a modifier the list's
count before and after `insertModifier` / `addModifier`).

## Making effects and layers from presets

- An effect is made by name and data type (`Catalog.make_like`), then the preset's snapshot is
  applied (`_apply_snap`, the code of the Attributes panel's own presets). A modifier goes in at
  an index with `ModifierList.insertModifier(effect, index, pushUndo)` (**tested**: a drop at 0
  puts it first).
- A layer preset: `getattr(Autograph, data["cls"])()` (Layer2D...), then
  `Composition.insertLayer(layer, index, True)`. **Indices count from the bottom** (0 = the
  bottom; documented in the API's docstring, **tested**). Layer number N as the Timeline shows
  it (1 = top) is index `count + 1 - N`; a number past the last layer goes to index 0.
  `layer_index` in pp_backend.
- The work is done by a non-polling Attributes backend (`pp_backend._apply_engine`), told the
  Timeline, the time and the target for the one call (`_tl`, `_secs`, `_targets`), then reset.
- Created layers are kept referenced (`_keep`) until the project closes.

## Reordering modifiers (**tested**)

`ModifierList.moveModifier(oldIndex, newIndex, pushUndo)`: `newIndex` is where the modifier
ends up. A tag's `index` is its index in that list (parent modifiers included), so QML computes
the insertion place ("before tag i") and turns it into the final index (`to > from ? to - 1 :
to`). Tag selection is by identity (`_tag_sel`), so it survives the move.

## Drags between panels

- A preset dragged out of the panel is a system drag (`dragProxy`) with the mime type
  `application/x-ag4d-preset`: the refs, one per line (`text/plain` carries the same). The drop
  areas read it with `getDataAsString` while the drag is still moving, so an input that does not
  fit refuses it at once. **Not tried with a real mouse** between panels (cannot be scripted);
  the test calls the drop slots and `presetFits` directly.
- Inside the panel the drag stays a QML drag (`itemDragMoved`), as in the Sources panel:
  onto a folder on the left, or between presets of the user's folder shown.

## Testing several panels at once (2026-12-04, **tested**)

All six panels opened by `menu_entry` land as tabs of one narrow container, whose tab bar
cannot show every title. `Panel.maximized = True` enlarges the container but **keeps whichever
tab was in front**, so it does not show a hidden panel by itself. What works
(`test_presets.front`): maximize, which makes the tab bar as wide as the window, then click the
panel's tab title (synthetic press / release), then let the event loop run until the panel's
root is visible. A hidden panel does not poll, and its delegates are not on screen for mouse
events.

The Presets backend's `refreshNow` polls even while hidden (its poll only reads the stores and
the other panels), so the test only brings it forward for screenshots and mouse events.

## Not done / open

- Children of a layer (parenting) are not part of a layer preset.
- No import / export, no rename of the built-in output presets, no thumbnails.
- A layer preset cannot be dropped on the native Timeline or viewer (they take Project-panel
  items only).
- The darker drawing follows only the Properties values selected by name, not tags or tree
  rows.

## Several presets used at once; rectangle selection (2026-12-05, **tested** by script)

- `_use_infos(info)`: the selected presets of the clicked one's category in the list's order
  (`_listed`), or the one preset when it is not part of a multi-selection. `activate` and
  `itemAction` hand that list to `_use_render` / `_use_layer` / `_use_effect`.
- **A double click arrives as click, then activate.** The click (`selectItem` without Ctrl) would
  reduce the selection to one preset, so it remembers the selection it replaced (`_was_sel`, with
  the time) and `activate` puts it back when it comes within a second for a preset of that set.
- Modifiers: `ap_backend.apply_presets_to_selection(pids)` (per selected value: the first fitting
  generator, then every fitting modifier in order). Drops: `_preset_infos(refs, row, kind)` and
  `_drop_preset` insert at `index + k`. Layers: `_use_layer` makes them in reversed order at
  "top" / a number so that the first of the list ends on top. Outputs:
  `rq_backend.presets_to_selection(names, mode)`; "replace" uses the first name only.
- **Seen in the test:** with the Render Queue behind another tab, "Add to All Selected Queue
  Items" added no output that the test could see; with it in front it did. Not looked into (a
  hidden panel does not poll; the single-preset path was always tested with it in front).
- Rectangle: `Presets.qml` `marqueeBegin/Move/End` (the Sources panel's), backend
  `marqueeBegin/Select/End`. A row has two areas now: `ppItemArea_<ref>` over the icon and the
  name (select, drag) and `ppBand_<ref>` behind it over the rest (rectangle; a press without a
  move selects the preset; right click and double click as on the name).

## An adjustment layer made by the API renders black until the stack changes (2026-12-06)

**tested** (2027.0.1, `probes/probe_adjpreset.py`, the viewer's centre pixel after every step;
logs `probes/out/adjpreset_*.txt`). The user: "Adding an adjustment layer from a preset makes the
composition black. If i then add another layer it fixes it."

- Autograph's own "Adjustment Layer" command makes a `Layer2D` with a white Constant as its
  source (format: the composition's), blend mode `Copy` and `isAdjustmentLayer` true.
- Setting `isAdjustmentLayer` to true with `Param.setValue` on a layer that is **already in the
  composition** leaves the whole composition black, whatever the order of the three settings.
  A change of time, of the layer's visibility, or the flag off and on again does not help;
  any change of the stack does (a layer added, or the layer taken out and put back), and after
  that the flag can be switched freely.
- Setting everything on the layer **before** `insertLayer` is fine as well.
- The cure used: `ap_backend.refresh_stack(comp)` puts an empty layer into the stack at the
  bottom and takes it out again, in the undo step that is open. `Backend._write` does it
  whenever it sets `isAdjustmentLayer` to true, which covers the Attributes checkbox, a layer
  preset applied to an existing layer and `pp_backend.layer_from_preset` (which tells the
  engine its composition through `_stack_comp` and that the caller's undo step is open through
  `_macro`). The temporary layers stay referenced (`_stack_kept`): the undo stack holds them.
- Not covered: a script or another panel of ours that sets the flag without `_write` (none
  today; the Outliner's Switches menu runs the Timeline's own command).
- Not in a test: it needs the viewer's picture. Re-run the probe (`AG_ADJ_MODE=native` for the
  preset, `native_attr` for the checkbox, `native_flaglast` for the bare API with the cures
  tried one by one) after touching this.

## Export and import (2026-12-07)

The user: "a way to export and import presets from the presets panel". Built as
`pp_transfer.py` (the file format is in its docstring) and four slots of `pp_backend`:
`exportSelection(url)`, `exportFolder(uid, url)`, `importPresets(url, folder_uid)`,
`exportName()`. Tested by `test_presets.py` `s_transfer` through the slots; **the dialogs were
never opened** (`Qt.labs.platform` `FileDialog`, as in the Render Queue).

- One file for any mix of presets: the entries of `ap_presets` (layer, generator, modifier) and
  of `rq_presets` (output) differ only in their `type`.
- A preset carries the paths of the user's folders it sits in (names, not ids: ids are per
  machine), and `take_in` makes missing folders again. Favourites are left out on purpose.
- **Never replace.** `ap_presets.add` replaces a preset of the same key and name, so the import
  compares first: same key, name and data = already there (only filed into folders); same name
  with other data = added as "Name 2". Output presets likewise, compared as whole dicts; a
  built-in one therefore counts as already there and is not copied into the user's file.
- A layer or effect preset is only useful where the effect exists: an imported preset of an
  effect that is not installed shows in the list and reports what is missing when it is used,
  as any preset does.
- The effect kind (`gen` / `mod`) travels as the entry's `type` and is stored as `kind`, so the
  importing side need not work it out from the menus.
- Choices made without asking, to confirm with the user: the extension `.ag4dpresets`; folders
  travel, stars do not; an export with nothing selected takes what the list shows; after an
  import of one category the panel goes to that category's All folder and selects what came
  in; built-in output presets are exported like any other.

## The tree arrow needed a double click (2026-12-07)

The arrow (`Tri`) of a folder row was declared before the row's `MouseArea`, which fills the
row, so the area lay above it and took every click; only the area's own double-click handler
opened the folder. The arrow now has `z: 2`. **A small item that must be clickable inside a row
with a full-size MouseArea goes above that area** (declared after it, or with a higher `z`).
Tested with a real (synthetic) click on `ppTri_all:mod`.


## Presets dropped on a node graph (2026-12-22, **tested** with drop events sent by a script)

The Node Graph's drop area takes the panel's drags too (`PRESET_MIME`), for modifier, generator
and layer presets; what each becomes depends on where it is dropped, and is in
[node-graph.md](node-graph.md) ("Layers from the Outliner, presets from the Presets panel").
It reuses the engine of the layer presets (`_apply_engine`): `Catalog.make_like` for the
effect, `_apply_snap` for its settings, with `_macro` set because the graph's own undo step is
open. `ng_drops.preset_kind` is what the drop area asks while a drag is over it.
