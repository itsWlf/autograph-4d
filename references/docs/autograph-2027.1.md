# Autograph 2027.1: what changed for plugins

Read against 2027.0 with `probes/probe_api.py` (the whole API dump, diffed), `probes/probe_qmldump.py`
(Autograph's own QML, diffed) and `probes/probe_2027_1.py`. Evidence labels as in `AGENTS.md`.
The plugin keeps working on 2027.0: every new call is used only where it exists.

## What broke, and why

- **List Params got classes of their own** [tested, 2027.1.0]. A Switch's `Inputs` is an
  `ImageParamList`, a Shadertoy's `userParams` / `preprocessorParams` are `UserParamList`, warp
  pins are a `PinListParam` (each also a `ParamList`). In 2027.0 all three were plain `Param`.
  Code that recognised a list by `type(p).__name__ == "Param"` stops seeing them.
- **The Timeline's menus have new entries** [tested, 2027.1.0]: the new-layer button has `Checkerboard`
  and `Mesh Gradient` (`com.leftangle.AppLib.CheckerboardGenerator`, `...MeshGradientGenerator`);
  the layer menu has a `markers` list (Add Marker at Current Time, Unlink from Markers) and
  `actions/unparent`. A menu rebuilt from a fixed plan of entry IDs must have a place for what
  it does not name. The Outliner logs such entries once
  ("layer menu: entries of Autograph that the Outliner's plan does not name").
- **Default arguments changed** [observed, 2027.1.0 API dump]: `getGeneratorEffect`,
  `setGeneratorEffect` and `canSetGeneratorEffect` default to `dimension=-1` ("the whole slot in
  Unified mode and component 0 otherwise") instead of 0. Calls with an explicit dimension
  behave as before. `Curve.getKeyFrames` / `getKeyFramesInRange` return a list, not a set.

- **Hiding layers is slower** [tested, 2027.1.0]: the Outliner's drag over the visibility
  switches scrolls its list while it hides the layers it passes. In the same 1.5 s the list
  scrolled 36 px on 2027.1, where a drag that changes nothing scrolled 162 px.

## Autograph crashes on quit after a script made a layer

[tested, 2027.1.0, `probes/probe_quitcrash.py`, no plugin loaded (`--no_init_scripts`)]

| What the script did before `project.close(False)` and quit | Exit |
|---|---|
| nothing | clean |
| `createFolder` | clean |
| `importFootage` | clean |
| `createComposition` + `addLayer(Layer2D())` | **crash, 0xC0000005** |
| the same, quitting with `Autograph.app.quit()` | crash |
| the same without closing the project | hangs on the save prompt |

The minidumps (`%TEMP%\*.dmp`, read with `tools/read-minidump.py`) all show the same place: a
read of address 0x10 at `Engine.dll+0xb4b30`, called from Autograph's own shutdown.

So a test run on 2027.1 can end with `Spawned process "crashed"` while every check passed, and
it says nothing about the plugin. It does not happen in every run of the longer tests (two of
six test scripts exited cleanly in the same session). No way around it was found.

## New calls, and what the plugin does with them

| Call (2027.1) | Used for | Before |
|---|---|---|
| `Effect.getClassID()` | Copies of a modifier and presets make the effect again by its class, so a renamed instance works too (`ap_backend._class_ids`, `Catalog.make_like`) | the class was searched by UI name |
| `ImageParamList.createAndAddParam(name, undo)` | the plus on a Switch's Inputs (`Backend.listAdd`) | the Inspector's QML object (`NativeList.qml`), which needs the Inspector to show the layer |
| `UserParamList.getParamTypes()`, `createAndAddParam(type, name, undo)` | the plus on a Shadertoy's Uniform / Preprocessor Parameters | the same |
| `PinListParam.addPin(PinParam.Type.X, index, undo)` | the plus on warp pins (not tried on a real layer) | the same |
| `Param.getLinkedLayer()`, `setLinkedLayer(layer, undo)` | layer-link fields (a Transition's Before / After layer). `getLinkedLayer` raises `TypeError` on a Param that is no link, which is the test for "is this a link" | a guess by name plus `canSetGeneratorEffect` |
| `Param.getDimensionLabels()` | the letters in front of a value's fields | a guess by name |
| `Effect.getClassID()` again | "Reset to default" of a value inside a generator or modifier reads the defaults from a fresh effect of that class | only for effects whose class the name catalog had resolved |
| `Curve.removeKeyFrame(t, undo)`, `clear(undo)`, `moveKeyFrame(a, b, undo)` | removing a keyframe, Remove animation, moving keyframes and trimming in the Outliner are undo steps | no undo |

Details (tested, 2027.1.0):

- `createAndAddParam` on an `ImageParamList` leaves the Timeline's selection alone; on a
  `UserParamList` Autograph selects the new entry, as its own button does. The panel puts the
  selection back (`Backend.listChanged`).
- `getParamTypes()` of a Shadertoy's uniforms: `Float`, `Float2D`, `Float3D`, `Float4D`,
  `Integer`..`Integer4D`, `Color`, `Rect`, `Transform2D`, `Transform3D`; of its preprocessor
  list: `PreprocessorDefine`.
- `getDimensionLabels()`: `['x', 'y']` for a position, `['Width', 'Height']` for a size,
  `['R', 'G', 'B', 'A']`, `['L', 'B', 'R', 'T']`; empty for one dimension.
- A layer's class ID is `Autograph.Layer2DEffect`; a generator's is what `Effect(classID)` takes
  (`Autograph.SwitchGenerator`).

Not used yet, and worth a look: `Project.getSelectedProjectItems` ("the selected items in the
last focused Project panel"; the plugin still reads the panel's own selection model, which
does not depend on which panel had the focus), `Project.setSelectedProjectItems`, `duplicateProjectItems`,
`removeItem(item, undo)`, `ProjectItem.getFilePath`, `Project.undo` / `redo` / `canUndo` (tests
of undo), `ShapeGroupParam.addStyle`, `BoolParamBase.trigger` (buttons), the whole `Marker` API
(composition and layer markers), `Tracker` / `TrackerList`, `RenderManager.getEncoders`,
`CompRenderInstance.frameRangeMode`, `DoubleParam4DBase.colorspace`, `ViewerPanel.getViewMode`.

## Built-in assets ("default footage")

[tested, 2027.1.0] Autograph 2027.1 ships footage in `<install>/resources/BuiltinAssets` (pictures, EXR
files, three films, CSV tables, LUTs, a sound, a USD scene). Its own UI offers them in the
Project panel's import menu ("import built-in asset", a popup with previews:
`BuiltinAssetsPopup.qml`) and in the Inspector's source popup
(`ParamSourceController.setGeneratorEffectFromBuiltinAsset(filePath)` with a `res:/` path).

- **The scripting API has nothing for them.** `Project.importFootage("res:/Car.exr")` and the
  spellings tried next to it return None.
- `importFootage(<the file's real path>, False, None, True)` works; the item's display name is
  "Footage" (the plugin renames it to the file's name) and `getFilePath()` is the real path.
  **So a project that uses one this way stores the path into the install folder**, where
  Autograph's own route stores a `res:/` path. On another machine with the same Autograph in
  the same place it opens; elsewhere the file is missing.
- The folder is found from `QCoreApplication.applicationDirPath() + "/../resources/BuiltinAssets"`.
- The plugin lists the pictures and films (`ASSET_IMAGE_TYPES`) in the source list of the
  generator popup, below the project's own sources, under a heading that folds
  (`Backend._asset_sources`, `EffectPopup.qml` `sourceItems`). Choosing one imports it, unless an
  item of the project already reads that file (`Backend._asset_item`).
