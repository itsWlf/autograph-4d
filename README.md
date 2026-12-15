# Autograph 4D

Panels for Maxon Autograph 2027 that work more like the managers in Cinema 4D. One Python + QML plugin adds five panels: four meant to be used in place of a built-in one, and a library for all your presets:

| Panel | Use it in place of | In short |
|---|---|---|
| **Attributes** | Inspector | The selected layers' parameters in tabs, modelled on Cinema 4D's Attribute Manager |
| **Outliner** | Timeline | Layers as a parent tree, with their bars and keyframes beside them |
| **Render Queue** | Render Manager | Render entries, outputs and folders in one list, with presets |
| **Sources** | Project panel | The project's items as a tree you can order yourself |
| **Presets** | (new) | Every saved preset (output settings, layers, generators, modifiers) with favourites and folders of your own |

This is an unofficial project. It is not affiliated with or endorsed by Maxon.

It is in active development: the panels are usable, but expect rough edges, and read "Known limits" before relying on it.

![The four panels in an Autograph workspace: Sources on the left, Attributes on the right, the Outliner below the viewer](readme_assets/overview.png)

## Requirements

- Maxon Autograph 2027. It was built with 2027.0 and is tested with 2027.0 and 2027.1 on Windows 11 (on 2027.1 it uses that version's newer scripting calls, and lists its built-in footage). macOS has not been tried.
- Autograph 2026 is not supported: it lacks parts of the scripting API the panels are built on. Installed there, the plugin adds no panels and says so in its log.
- Nothing else to install: the plugin uses the Python and PySide6 that ship with Autograph.

## Install

1. Download this repository (**Code > Download ZIP**) or clone it.
2. Copy the folder `plugins/autograph_4d` into Autograph's start-up scripts folder, `Documents\Maxon\Autograph\Python`. Create the `Python` folder if it is not there. The result must be `Documents\Maxon\Autograph\Python\autograph_4d\init.py`.
3. Restart Autograph.
4. Open the panels from **Panels > Autograph 4D**.

To update, replace the folder with the new one and restart Autograph. To uninstall, delete the folder.

## Keep the built-in panels in the workspace

Autograph's scripting API does not cover everything these panels do, so they drive Autograph's own panels behind the scenes. Each built-in panel below has to be somewhere in the workspace. A hidden tab is enough.

| Built-in panel | Needed by |
|---|---|
| Timeline | Outliner; Attributes (it follows the Timeline's selection) |
| Inspector | Autograph's own editors shown inside Attributes (gradients, curves, paths) |
| Render Manager | Render Queue |
| Project | Sources |

## What the panels do

### Attributes

![Attributes panel](readme_assets/attributes.png)

- Follows the selection in the Timeline and the Project panel. With nothing selected it shows the composition that is open.
- **Selection Overview**: one strip per selected layer with its blend mode, opacity and switches, the Source, Mask and Transform inputs below it, and the applied modifiers as tags. Other objects (cameras, lights, meshes, compositions with custom parameters) get the rows that apply to them.
- **Shapes**: the folders, shapes, fills and strokes of a Shapes generator are listed below Source and in the Properties, each with an on / off button; a plus on every folder adds to it with Autograph's own list.
- **Properties**: tabs such as Source, Position, Mask, Blend, Time and Misc (Ctrl-click, or press and drag along the bar, shows several at once). Several selected layers are edited together.
- Keyframe button (press and drag down to set keyframes on several values), unified or separated dimensions, and generator and modifier buttons on every value that takes them. Click a modifier to open it; a breadcrumb leads back to the layer.
- Right-click on a value: copy and paste, paste as link, paste as shared, unshare, reset, keyframe commands, show in timeline, expose as composition parameter. With several values selected, the entry runs on all of them.
- A resizable code editor for the Shadertoy's source, fields with the layer list for values that point at a layer (the Transition's Before / After, Layer Image, Distance), and a plus that adds inputs to a Switch and uniform parameters to a Shadertoy.
- Presets for layers and effects (also from a star on each generator's and modifier's own row), a colour picker, and custom tabs and parameters on compositions.
- Tabs for every kind of object: a camera has Camera, Transform, Time; a light Light, Transform, Shadow, Environment, Time; a mesh Mesh, Transform, Material, Time; a media file Source, Video, Aspect.
- Parenting: Reset Parent (follow no layer) and New Parent (follow another layer, chosen from a list or dragged onto the field). The layer stays where it is on screen and keeps its place in the Outliner's tree.
- Inherit Dimension (off by default): a layer takes the 2D / 3D of the layer it is parented to.
- 2D and 3D layers can be parented to each other in any mix. The panels use the matching kind of parent link, change it when one of the two layers is switched between 2D and 3D, and keep the layer where it is on screen.

### Outliner

![Outliner panel](readme_assets/outliner.png)

- The layers of a composition as a tree by parenting, in render order. Drag a layer onto another to parent it, between two to reorder: the render order follows the rows, top row on top. A layer stays where it is on screen when it is parented or unparented (2D layers, and 3D layers that are only turned around z).
- A layer given Reset Parent or a New Parent in Attributes stays where it is in the tree, with its number in yellow. A red number marks a layer that is listed below another but could not be linked to it.
- A title bar above the rows (Keys, Tree, Source, Settings, Switches): drag a title to reorder the parts of a row, right-click to hide or show them; Settings can be made wider for a longer opacity bar.
- Per layer: source, blend mode and opacity, 2D / 3D, visible, solo, lock. Press visible, solo or lock and drag down to switch several layers; Ctrl + click includes the children, Alt + click on the eye makes a guide layer.
- Bars to move and trim layers in time, keyframe rows with keyframes you can drag, rectangle selection, a time ruler and a zoom bar.
- An add-layer list, and a right-click menu with the Timeline's own layer commands.
- Double-click a layer that shows a composition to go into it. The panel can follow a viewer.

### Render Queue

![Render Queue panel](readme_assets/render-queue.png)

- Entries, their outputs, and folders in one list. Drag to reorder, Ctrl + drag to duplicate, drag a rectangle to select. Markers decide what renders.
- File name pattern, path and container per output, with Format and Output settings and presets.
- Render, quick render and cancel, with progress. Press a render marker and drag over the rows to mark or unmark several.
- Export paths relative to the project file (`./renders`, `../renders`), and a list of file-name tokens that are inserted at the text cursor.
- A Parameters tab for compositions that have custom parameters.

### Sources

![Sources panel](readme_assets/sources.png)

- A preview of the selected item with its details (size, duration, frame rate, codec...) above the list, on or off with a button. Move the mouse over the picture to scrub through a composition or a film.
- The project's items as a tree with folders, in an order of your own that is saved with the project.
- Make one composition per selected source or composition, one composition from the whole selection, or one from the passes of a multi-layer EXR. Add compositions to the render queue.
- With several items selected, the composition button makes one composition from them (layers in the order of the rows) and the folder button puts them into a new folder; "Add to New Folder" is also in the right-click menu.
- Import with the same kinds as the Project panel, image sequences included.
- Right-click still images to turn them into the image sequences they are frames of, one or many at once.
- Filters by name and type, and "Show Only This Folder" with back and forward.

### Presets

- Four categories: render settings (the Render Queue's output presets), layer presets (saved from the Outliner's right-click menu), generators and modifiers (saved in Attributes).
- In each, a Favorited folder (click a preset's star), an All folder (for generators and modifiers sorted like Autograph's Generators and Modifiers menus, with their icons), and folders of your own: drag presets in, they stay everywhere else too.
- Double-click a preset to use it: an output on the selected Render Queue entries, a layer on top of the open composition, a generator or modifier on the value selected in Attributes. Presets that do not fit that value are drawn darker. Right-click for more (layers into the compositions selected in Sources at the top, the bottom or a given layer number).
- Drag a generator or modifier preset onto an input in Attributes, or among a layer's modifier tags; drag a layer preset onto the Outliner.
- Select several presets (Ctrl, Shift or a rectangle) to use them together: modifiers as a stack, layers as several layers, render presets as several outputs.
- Export presets to a file and import them again (the buttons at the top, or right-click): for a backup, another machine or someone else. An import adds, it never replaces.

The Attributes panel's modifier tags can also be dragged sideways to change the order the modifiers are applied in.

### Tool Settings (switched off)

The code of a sixth panel, for the options of the viewer's tools, is in the plugin but not offered in the menu: Autograph gives scripts no access to those tools, and the panel does not work well enough without it.

## Known limits

- **It leans on Autograph's internals.** Where the scripting API ends, the plugin calls into the QML items of Autograph's own panels. An Autograph update can break parts of it.
- **Not everything can be undone.** Trimming a bar and moving keyframes in the Outliner, removing a keyframe in Attributes, and edits in the Render Queue have no undo.
- **Drags from one panel to another are largely untried**, as are some dialogs. The automated tests drive the panels by script; they cannot judge how a control feels under a real mouse.
- The Outliner has no work area, audio or curve editing. Parenting with cameras, lights and meshes is untested.
- Autograph crashes when a layer is switched between 2D and 3D while a layer parented to it was itself switched in the Timeline. The panels repair such a layer when they see it, but only while one of them is visible.
- The Sources panel has no grid view; it shows a picture of the selected item only.

## Files the plugin writes

Besides the project file and the workspace, the plugin keeps a few files in `%LOCALAPPDATA%\Maxon`:

| File | What |
|---|---|
| `Autograph-autograph_4d-presets.json` | Your layer and effect presets (Attributes, Outliner, Presets) |
| `Autograph-render_queue-presets.json` | Your output presets (Render Queue, Presets) |
| `Autograph-autograph_4d-preset-library.json` | Your favourites and preset folders (Presets) |
| `Autograph-autograph_4d-catalog.json` | A cache of generator and modifier names; safe to delete |
| `Autograph-autograph_4d.log` | The plugin's log, started fresh each session |

One more file is read when you make it yourself, and never written by the plugin: `Autograph-autograph_4d-shortcuts.json` gives a panel command another key, for example `{"outliner.groupUnderNull": "Ctrl+G"}` (the default is Alt + G: group the selected layers under a new null; `""` switches the key off).

If a panel misbehaves, that log and `%LOCALAPPDATA%\Maxon\Autograph.log` are the first places to look, and worth attaching to a bug report.

## Repository layout

| Path | What |
|---|---|
| `plugins/autograph_4d/` | The plugin: all panels live in this one folder so they can share components. See its [README](plugins/autograph_4d/README.md) for how the code is organised |
| `readme_assets/` | Pictures used by this page |
| `probes/test_*.py` | The end-to-end tests, one per panel. Each runs inside Autograph |
| `tools/` | PowerShell scripts that install the plugin and run the tests |
| `references/` | Notes on building Autograph plugins: start at [AGENTS.md](references/AGENTS.md) |

## Notes for building Autograph plugins

[references/AGENTS.md](references/AGENTS.md) and the files in `references/docs/` record what building these panels taught about Autograph 2027's Python and QML side: how a panel is registered, the rules that prevent crashes on quit, the scripting API and its gaps, using Autograph's own panels as engines, drag and drop, saving panel state, and testing inside Autograph. Each claim says whether it was tested, observed, documented or inferred. They were written as working notes for coding agents and are published as they are, so they also point at a few files that are not in this repository; the top of `AGENTS.md` says which.

## Running the tests

The tests need Windows and Autograph 2027 installed in `C:\Program Files\Maxon Autograph 2027`.
Each one installs the plugin from `plugins/autograph_4d` into
`Documents\Maxon\Autograph\Python`, starts a fresh Autograph with a test script, drives the
panel (its backend slots, and synthetic mouse and key events), writes screenshots and a
`report.json` to `probes/out/<name>/`, closes the project without saving and quits.

- **Close Autograph first.** The scripts refuse to start while one is running.
- **Keep the screen unlocked.** With a locked screen the screenshots and every mouse check fail.
- One test, about a minute:

  ```
  powershell -ExecutionPolicy Bypass -File tools\test-panel.ps1
  ```

  `test-panel` is the Attributes panel; the others are `test-outliner`, `test-render-queue`,
  `test-sources`, `test-presets` and `test-toolpanel`. Two more cover what crosses panels:
  `test-persistence` (what the panels keep in the workspace and project files, through a
  real workspace switch and a real save and reopen) and `test-new-features` (the features
  added after 0.1.0, with one regression check per fault fixed after the code review).
- All six, one after another, with Autograph's factory window layout (your own workspace files
  are set aside and put back, and their hashes compared):

  ```
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1 -Tests outliner,sources -Repeat 3
  ```

  It prints one line per run: the exit line, the number of checks, the failed checks and errors.

A run passes when the report says `finished: True`, the list of failed checks and `ERRORS:` are
empty, and the `Exit:` line says `"finished" with exit code: 0`. Read that line: a crash while
quitting leaves every check green. When Autograph crashes the line can be missing; it is then in
`%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log` a few seconds later.

What the tests do not show: how a control feels under a real mouse, and real drags between
panels. They call the panels' slots and send synthetic events. The tests point the preset
stores at files under `probes/out`, so your own presets are not touched.

## Author

Wolf (<wolf@wolfnimations.com>)

## License

MIT. See [LICENSE](LICENSE).
