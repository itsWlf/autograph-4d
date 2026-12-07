# Autograph 2026: why the plugin does not support it

Looked at on 2026-12-03 with Autograph 2026.1.0 (installed beside 2027.0.0), because the user
asked for 2026 support and then said to leave it if it was too much work. It was: this file
records what was found, so that nobody has to look again without a reason. Probe:
`probes/probe_2026.py` (output `probes/out/probe_2026.txt`); API dump of 2026 in
`probes/out/ag2026/api_dump.txt` (the 2027 one is `probes/out/api_dump.txt`).

## What is the same (**tested**)

- Python 3.14.5, PySide6 6.11.1, Qt 6.11.1, as in 2027.
- The scripts folder is the same one, `Documents\Maxon\Autograph\Python`: **both versions run
  the same installed plugin.** 2026 runs `init.py` of a sub-folder too.
- `--exe_script` and `--no-splashscreen` exist. `--no-activate-window` does not: 2026 quits at
  once with exit code 1 when it is given (`tools\run-in-autograph.ps1` leaves it out for
  2026, so a 2026 test instance takes the focus).
- The UICore pieces the plugin's QML uses load (Text, ToolButton, CheckToolButton,
  TextLineInput, SpinBox, ToolTip, Popup, the Theme and Style colours, `guiScaleFactor`).
- QML items found by class name: `CompositionPanelContent`, `PropertiesPanelContent`,
  `ProjectPanelContent`, `MenuBarButton`, `ViewerToolButton`,
  `ViewerActiveToolHorizontalLayout`; objects named `newLayerButton`, `importButton`,
  `detailListView`. Their functions (what the bridges call) were **not tested**.

## What 2026 lacks (**tested**: `hasattr`, and the two API dumps compared)

- **`Effect.getForms` / `getFormByName` / `getNumForms`, `FormParam`, `FormGroupParam`.**
  `Effect.getParams()` is one flat list instead: the forms (`_mainForm`, `renderParams`) and
  the groups (`maskOptions`, `threeDOptions`, `compOpts`, `motionBlur`...) are plain `Param`
  objects **with no children**, mixed into the list (a layer's groups all come at its end).
  Which value belongs to which tab or group cannot be read. The Attributes panel builds its
  tabs, groups and the layer tree from forms; the Outliner's keyframe rows and the Render
  Queue's Parameters tab use them as well.
- **The classes of 3D values**: `Numeric3DParam` does not exist; a 3D layer's position, scale,
  rotation and anchor point are bare `Param` objects (3 dimensions, no value API). Also
  missing: `FileParam`, `FCurveParam`, `MaterialLayer`, `MeshLayer`.
- **Custom parameters**: `Effect.supportsCustomParams`, `createAndAppendForm`, `removeForm`,
  `FormParam.createAndAddParam`.
- `Autograph.GetLayerImageGenerator` (the class the Layer Image drop makes).
- `Application.getScriptDirPath` (`init.py` used it on its first line), `runOnMainThread`.
- `Project.screenCaptureMainWindow` / `screenCapturePanel` (the tests' screenshots),
  `Panel.visible`, `ParamList.getParamList` (2026 calls it `getParams`), the `Curve.onKeyFrame*`
  callbacks, the Illustrator / SVG importers.
- In 2026 only: `Project.create3DScene`, `ParamList.getParams`.

## What was decided

No 2026 support. It would be a port, not a fix: another way to find the Inspector's structure
(none is known), no editing of 3D values, no custom parameters, every bridge into the
built-in panels checked again against 2026's QML, and a test harness without screenshots; and
the Attributes panel would be a weaker one at the end.

Instead `init.py` checks `Autograph.VERSION_MAJOR` first (`MIN_VERSION = 2027`): in an older
Autograph it imports nothing but `ap_log`, registers nothing and writes one line to the log
("Autograph 4D needs Autograph 2027 or newer..."). **Tested** in 2026.1.0: that line, no error,
exit code 0. Before this the plugin raised `AttributeError` on its first line at every start
of 2026.

To run something in 2026: `tools\run-in-autograph.ps1 -Script ... -Version 2026`, or set
`$env:AG_VERSION = "2026"` before a test script. `-OutDir` keeps a probe's output apart.
