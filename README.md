# Autograph 4D

Panels for Maxon Autograph 2027 that work more like the managers in Cinema 4D. One Python + QML plugin adds six panels: four meant to be used in place of a built-in one, a library for all your presets, and a node graph to composite in:

| Panel | Use it in place of | In short |
|---|---|---|
| **Attributes** | Inspector | The selected layers' parameters in tabs, modelled on Cinema 4D's Attribute Manager |
| **Outliner** | Timeline | Layers as a parent tree, with their bars and keyframes beside them |
| **Render Queue** | Render Manager | Render entries, outputs and folders in one list, with presets |
| **Sources** | Project panel | The project's items as a tree you can order yourself |
| **Presets** | (new) | Every saved preset (output settings, layers, generators, modifiers) with favourites and folders of your own |
| **Node Graph** | (new) | Compositing with nodes: layers, generators and modifiers wired together top to bottom. Needs Autograph 2027.1 |

This is an unofficial project. It is not affiliated with or endorsed by Maxon.

It is in active development: the panels are usable, but expect rough edges, and read "Known limits" before relying on it.

![The four panels in an Autograph workspace: Sources on the left, Attributes on the right, the Outliner below the viewer](readme_assets/overview.png)

## Requirements

- Maxon Autograph 2027. It was built with 2027.0 and is tested with 2027.0 and 2027.1 on Windows 11 (on 2027.1 it uses that version's newer scripting calls, and lists its built-in footage). macOS has not been tried.
- The Node Graph panel needs Autograph 2027.1 or newer (it is built on scripting calls that came with it). On 2027.0 the other panels work and the Node Graph is left out.
- Autograph 2026 is not supported: it lacks parts of the scripting API the panels are built on. Installed there, the plugin adds no panels and says so in its log.
- Nothing else to install: the plugin uses the Python and PySide6 that ship with Autograph.

## Install

A release comes in two editions. Take one of them:

| Download | What it is |
|---|---|
| `autograph_4d_<version>.zip` | **Autograph 4D**: the panels, opened from **Panels > Autograph 4D** and used beside Autograph's own |
| `autograph_4d_plus_<version>.zip` | **Autograph 4D+**: the same panels, and replace mode. Autograph's own Timeline, Inspector, Project panel and Render Manager show them, with a **4D** button in each tab bar that switches a panel back to Autograph's own view, Autograph's own Viewer gets a tidier arrangement of its controls, and there are palettes: strips of buttons without a tab bar. See "Replace mode", "Viewer layout" and "Palettes" below |

1. Download one of the two zips of a release. (Without a release: download or clone this repository and run `tools\build-release.ps1`, see "Building a release". The folder `plugins/autograph_4d` as it is in the repository is the plus edition.)
2. Unzip it into Autograph's start-up scripts folder, `Documents\Maxon\Autograph\Python`. Create the `Python` folder if it is not there. The result must be `Documents\Maxon\Autograph\Python\autograph_4d\init.py`.
3. Restart Autograph.
4. Open the panels from **Panels > Autograph 4D**.

Both editions are the same plugin folder, `autograph_4d`, so one of them is installed at a time, and they share your presets and settings. To update, or to change the edition, replace the folder with the new one and restart Autograph. To uninstall, delete the folder. Which one is installed is the first line the plugin writes to its log (`Autograph 4D+ 0.5.0 (plus edition)`).

If you have the separate **Node Graph** plugin (`Documents\Maxon\Autograph\Python\node_graph`), delete that folder: the Node Graph is part of this plugin now. While both are installed the separate one is used and this one's stays off. Graphs made with either are the same, and a layout that held the Node Graph panel keeps it.

## Keep the built-in panels in the workspace

Autograph's scripting API does not cover everything these panels do, so they drive Autograph's own panels behind the scenes. Each built-in panel below has to be somewhere in the workspace. A hidden tab is enough.

| Built-in panel | Needed by |
|---|---|
| Timeline | Outliner; Attributes (it follows the Timeline's selection); Node Graph (selection, copy and paste) |
| Inspector | Autograph's own editors shown inside Attributes (gradients, curves, paths) |
| Render Manager | Render Queue |
| Project | Sources; Node Graph (drops from the Project panel are read from it) |

## Replace mode (Autograph 4D+, experimental)

The plus edition does more than open the panels beside Autograph's own: Autograph's own panels show them. The **Timeline** shows the Outliner, the **Inspector** shows Attributes, the **Project** panel shows Sources and the **Render Manager** shows the Render Queue, in every layout. The standard edition does not have this.

- It is on once the plus edition is installed. The plus edition adds a menu **4D** to the menu bar: **4D > Replace Autograph's Panels (from the next start)** has a check mark; click it to switch replace mode off, and again to switch it on. Either takes effect when Autograph is started the next time.
- Nothing of Autograph's is removed: the built-in panel stays complete underneath. A **4D** button in each replaced panel's tab bar switches that panel between the two views (on = Autograph 4D, off = Autograph's own); the entries of **4D > Toggle Panels** switch all panels of a kind. A value Attributes cannot edit has an **Inspector** button that selects it and switches to Autograph's Inspector.
- The four panels can still be opened as panels of their own. While replace mode shows them in Autograph's panels they sit one level deeper in the Panels menu, in **Panels > Autograph 4D > Replacement Panels**.
- In this mode the panels cannot store anything in the workspace or the project file. They keep their layout settings and their per-project data (per project file path) in two files of their own, listed under "Files the plugin writes"; that data does not travel with a project to another computer.
- Every Timeline, Inspector and Project panel you open gets its own panel and its own 4D button, and each works through the built-in panel it sits in.

It has been run by the automated tests only, not yet by hand.

## Viewer layout (Autograph 4D+, experimental)

The plus edition also rearranges Autograph's own **Viewer**. Nothing of it is rebuilt: the Viewer's own controls are moved into two tidier bars, so each of them works exactly as before.

- **Top bar**: a fold button that shows and hides the tools (the tool buttons at the left of the picture and the row with the settings of the active tool), the 2D / 3D choice, in the middle the sources that are shown and compared, at the right the zoom. In the 3D view the renderer, the pass, the frame and look-at buttons and the camera take the zoom's place.
- **Bottom bar**: the Timeline the Viewer follows, the time, the playback buttons (backwards and forwards), the frame rate, the format and the render settings.
- **Viewer options**: the button at the right end of the bottom bar opens a card with everything that has no place in the bars: channels, exposure and gamma, display colour space, parent and used compositions, freeze, overlays, the colour picker, and the composition tree, layer stack and audio meter beside the picture.
- The tools are at the left of the picture until you fold them away; they can also be buttons of a palette. All bars of the Viewer take the darker colour of the Autograph 4D panels.
- The **4D** button in the Viewer's tab bar switches to Autograph's own arrangement and back; every control then sits where Autograph has it. Each Viewer panel has its own button, and **4D > Toggle Panels > Viewer: Autograph 4D Layout or Autograph's View** in the menu bar switches all of them.
- It comes with replace mode: on when replace mode is on, and off with it.

It has been run by the automated tests only, not yet by hand. In a narrow Viewer the bars scroll sideways like Autograph's own.

## Palettes (Autograph 4D+, experimental)

A palette is a strip of buttons without a tab bar, as in Cinema 4D: one click makes a layer, adds an effect, switches a tool. Open one with **Panels > Autograph 4D > Palette > New Palette Panel**; you can have several.

- **Where it sits**: a new palette docks at the right edge of the window, as narrow as its buttons. **Move To** in its menu puts it at another edge. A wide palette is a row, a tall one a column, and the buttons wrap when they do not fit.
- **Its menu**: right-click anywhere on it, or click the dotted grip at its start. **Show Tab Bar** brings Autograph's tab bar back for as long as you need it (to drag the palette somewhere, rename or close it the usual way).
- **Add Button**: every kind of layer of the Timeline's new-layer menu, the **tools** of the Viewer, the **generators** and **modifiers** (a menu of Autograph's categories, each with its effects beside it), your layer, generator and modifier **presets** (also by dragging them in from the Presets panel), and project items (new composition, folder, audio mix, import). **Search…** finds any of them by name. **Divider** puts a line between two groups of buttons.
- A button of a tool is lit while that tool is on, as in the Viewer. Drag a button to move it; its menu removes it.
- **Palette** in the menu: show another palette in this strip, make a new one (every kind of layer, 2D layers, 3D objects and lights, or empty), copy, rename or delete it. Icon size: small, medium, large.
- Which buttons a palette holds is yours, not a project's: it is kept in one file for all projects (see "Files the plugin writes"). A layout remembers which palette each strip shows.
- Layer and effect buttons work through Autograph's own menus, so the Timeline has to be somewhere in the layout, and the Viewer for the tool buttons (a tab that is not in front is enough).

It has been run by the automated tests only, not yet by hand.

## What the panels do

### Attributes

![Attributes panel](readme_assets/attributes.png)

- Follows the selection in the Timeline and the Project panel. With nothing selected it shows the composition that is open.
- **Selection Overview**: one strip per selected layer with its blend mode, opacity and switches, the Source, Mask and Transform inputs below it, and the applied modifiers as tags. Other objects (cameras, lights, meshes, compositions with custom parameters) get the rows that apply to them.
- **Shapes**: the folders, shapes, fills and strokes of a Shapes generator are listed below Source and in the Properties, each with an on / off button; a plus on every folder adds to it with Autograph's own list.
- **Properties**: tabs such as Source, Position, Mask, Blend, Time and Misc (Ctrl-click, or press and drag along the bar, shows several at once). Several selected layers are edited together.
- **Mask box** on a 2D layer's Mask tab: one line per mask with an on / off checkbox, how it masks (Subtract, Union, Intersect, Exclude), whether it moves with the layer or stays in the composition, and what of its picture counts (Alpha or Luma, also inverted). Several masks can be selected and edited, moved or removed (Delete) together. Drag layers in from the Outliner or the Timeline and sources from the Sources or the Project panel, or use the plus; drag a line to change the order. A layer used as a mask is hidden. The masks are plain Autograph (Merge modifiers on the layer's Mask input), so the project renders without the plugin.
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
- Bars to move and trim layers in time, rectangle selection, a time ruler and a zoom bar.
- Autograph's Multi-Edit modes (Uniform, Linear, Relative, Additive, Multiply, Periodic, Random) apply to the bars and the keyframes of several selected layers, as in the Timeline; a selection box around several selected keyframes stretches, squeezes or moves them.
- A layer's folder opens its whole parameter tree, as the Timeline does: groups that fold, every value with its editor (numbers, checkboxes, dropdowns, one-line texts) and a keyframe button, keyframes on the time side that you can drag. With the footer's "keyframes only" button on, the folder lists only the keyframed values.
- An add-layer list, and a right-click menu with the Timeline's own layer commands.
- Double-click a layer that shows a composition to go into it. The panel can follow a viewer.
- The composition box opens a list of the project's compositions with a search field.
- **Audio**: the box beside it chooses the audio mix the composition plays (or makes one) and lists the project's sounds; choosing a sound adds it as an audio track at the current time. The tracks sit in a pane of their own below the layers. Its head is a divider: drag it up or down for the pane's height, double-click it (or use the footer's audio button) to fold the tracks away.
- An audio track is a row like a layer's: drag it to reorder or to put it below another track (a place in the tree only; a track follows nothing), rename it, switch it on / off or solo, set its volume in dB in the box, move and trim its bar, open its folder for all of its values with their keyframes. The pane has a title bar of its own (Keys, Audio Tracks, Source, Volume, Switches) to reorder and hide those parts apart from the layers'. Sounds dragged in from the Sources or Project panel become tracks; dropped on a track's source they replace its sound.
- The bars of WAV files show their waveform. Other formats have a plain bar: Autograph does not hand its own waveform to a plugin.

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

### Node Graph

![A small graph: three layers merged, then a Graph Out](readme_assets/node_graph.png)

A graph is an ordinary composition underneath, so Autograph renders, saves and undoes it like any other. You can turn an existing composition into a graph (it is copied; the original stays), or start with an empty one.

- **New graph:** the plus in the panel's bar, "Node Graph..." in the add-layer list of the Timeline and of the Outliner, or, in Autograph 4D+, **4D > New Node Graph Layer...** in the menu bar (the standard edition adds no menu to the menu bar).
- **Nodes:** a layer node carries its modifiers as tags; a modifier can also be a node of its own in the wire. A Merge takes any number of pictures, a Transform moves every node that follows it. The left side of a node takes a mask, a Transform to follow, or a modifier node to share values with. **Graph Out** is what the graph shows.
- **Add nodes** with the Generator, Modifier and Utility buttons, a right-click on the board, or by dragging footage and compositions in from the Sources panel, the Project panel or Explorer.
- **Drag layers in from the Outliner:** each becomes a node, as a copy with its keyframes, modifiers and mask; the original stays in its composition. Dropped on a wire, it is laid over the picture there with its blend mode and opacity.
- **Drag presets in from the Presets panel:** a modifier preset onto a node (it joins that node's modifiers), onto the board (a modifier node) or onto a wire (a modifier node inside it); a generator preset onto the board (a new node) or onto a layer node (its new source); a layer preset anywhere (a new node).
- **Wires:** drag from a port or from the arrows beside a node; with several nodes selected all are wired, in the order you selected them. Shift while dragging runs the wire through the nodes you move over. Double-click a wire to take it off.
- **Drags:** Ctrl + drag duplicates nodes, Alt + drag takes them out of their wires (dropped on another wire, they go in there). A tag dragged to another node moves the modifier, onto the board it becomes a node; with Ctrl it is copied.
- **Node folders:** a graph inside a node, with one input and one output; "Group into Node Folder" makes one from the selected nodes. A folder can be used several times, and every use shows the same inside with its own input.
- Selecting a node brings its settings into the Inspector (and into Attributes): the layer's, or the modifier's for a modifier node.
- Ctrl+X, Ctrl+C, Ctrl+V and Delete for nodes and tags. Everything is one undo step in Autograph's own undo history.
- **With the other panels:** node graphs and node folders have their own icons in the Sources panel and in Autograph's Project panel, and a layer that shows a graph has that icon in the Outliner. A double click on such a layer in the Outliner, or on a graph in the Sources panel, opens the graph in the Node Graph panel (it is opened, or its tab brought to the front).

### Tool Settings (switched off)

The code of one more panel, for the options of the viewer's tools, is in the plugin but not offered in the menu: Autograph gives scripts no access to those tools, and the panel does not work well enough without it.

## Known limits

- **It leans on Autograph's internals.** Where the scripting API ends, the plugin calls into the QML items of Autograph's own panels. An Autograph update can break parts of it.
- **Not everything can be undone.** Trimming a bar and moving keyframes in the Outliner, removing a keyframe in Attributes, and edits in the Render Queue have no undo.
- **Drags from one panel to another are largely untried**, as are some dialogs. The automated tests drive the panels by script; they cannot judge how a control feels under a real mouse.
- The Outliner has no work area. Its audio tracks are not shown in Attributes or the Inspector when selected (their values are in their folder), and show a waveform for WAV files only. Parenting with cameras, lights and meshes is untested.
- Autograph crashes when a layer is switched between 2D and 3D while a layer parented to it was itself switched in the Timeline. The panels repair such a layer when they see it, but only while one of them is visible.
- The Sources panel has no grid view; it shows a picture of the selected item only.
- **Node Graph:** 3D layers, cameras and lights are left out when a composition is taken apart (the panel says so). Grouping is refused when the selection takes pictures from several nodes outside, or is used outside in several places. A node folder cuts its picture to the composition's frame; a folder inside a folder that is used several times does not get the outer folder's pictures. A value link across a folder's border ignores the time offset of a retimed layer, and a modifier shared across it becomes a copy. A long chain in which each Merge shows the previous picture plus a modified copy of it gets slow to edit (3 s at five levels, 40 s at eight; the time is spent inside Autograph). Adjustment layers: a blur differs in a rim along the picture's border. Not tried: image sequences, audio, graphs of more than about 50 nodes, third-party effects as nodes.

## Files the plugin writes

Besides the project file and the workspace, the plugin keeps a few files in `%LOCALAPPDATA%\Maxon`:

| File | What |
|---|---|
| `Autograph-autograph_4d-presets.json` | Your layer and effect presets (Attributes, Outliner, Presets) |
| `Autograph-render_queue-presets.json` | Your output presets (Render Queue, Presets) |
| `Autograph-autograph_4d-preset-library.json` | Your favourites and preset folders (Presets) |
| `Autograph-autograph_4d-catalog.json` | A cache of generator and modifier names; safe to delete |
| `Autograph-autograph_4d.log` | The plugin's log, started fresh each session |
| `Autograph-autograph_4d-palettes.json` | Palettes (plus edition): your palettes and their buttons, written at the first change |
| `Autograph-autograph_4d-takeover.json` | Replace mode (plus edition): whether it is on, which view each panel shows, the replaced panels' layout settings |
| `Autograph-autograph_4d-takeover-projects.json` | Replace mode (plus edition): the replaced panels' data per project file (tree places, render folders, the Sources order) |

One more file is read when you make it yourself, and never written by the plugin: `Autograph-autograph_4d-shortcuts.json` gives a panel command another key, for example `{"outliner.groupUnderNull": "Ctrl+G"}` (the default is Alt + G: group the selected layers under a new null; `""` switches the key off).

If a panel misbehaves, that log and `%LOCALAPPDATA%\Maxon\Autograph.log` are the first places to look, and worth attaching to a bug report.

## Repository layout

| Path | What |
|---|---|
| `plugins/autograph_4d/` | The plugin: all panels live in this one folder so they can share components. See its [README](plugins/autograph_4d/README.md) for how the code is organised |
| `readme_assets/` | Pictures used by this page |
| `probes/test_*.py` | The end-to-end tests, one per panel (three for the Node Graph, with `ng_common.py`). Each runs inside Autograph |
| `tools/` | PowerShell scripts that install the plugin, run the tests and build a release |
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
  `test-outliner-audio` covers the Outliner's audio tracks and its composition and audio popups,
  `test-masks` the mask box of the Attributes panel (it compares captures of the viewer).
  `test-takeover` runs replace mode, `test-viewer` the viewer layout and `test-palette` the palettes. The panel tests run on the replaced panels when the
  environment has `AG4D_TAKEOVER=1` (`$env:AG4D_TAKEOVER = "1"` before the command); without
  it a test runs with replace mode off, whatever you have switched on for yourself.
  The Node Graph has three: `test-ng-panel` (the panel, by mouse and key events),
  `test-ng-project` (icons, drops, and what the Outliner and the Sources panel do with a
  graph) and `test-ng-graph -Scenes "plain,tbm,mask"` (pictures of converted compositions,
  edits, folders, undo; too long for one run, so it is run in parts). They write a line per
  check to `probes/out/test_ng_*.txt`, then the verdict (`ALL OK` or `FAILED: ...`) and `DONE`;
  the script prints the verdict.
- All six, one after another, with Autograph's factory window layout (your own workspace files
  are set aside and put back, and their hashes compared):

  ```
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1 -Tests outliner,sources -Repeat 3
  ```

  It prints one line per run: the exit line, the number of checks, the failed checks and errors.
  `-Tests` also takes `takeover`, `viewer`, `palette`, `release`, `ng-panel`, `ng-project` and `ng-graph`. Its exit code is 0
  when every run passed, 1 when a check failed or a run left no new result, 3 when it stopped
  on an error or could not put all your files back (it says which, and where they are). If a
  run is killed before it ends, the next run puts your files back before anything else, and
  `tools\run-all-factory.ps1 -RestoreOnly` does only that.

A run passes when the report says `finished: True`, the list of failed checks and `ERRORS:` are
empty, and the `Exit:` line says `"finished" with exit code: 0`. Read that line: a crash while
quitting leaves every check green. When Autograph crashes the line can be missing; it is then in
`%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log` a few seconds later.

What the tests do not show: how a control feels under a real mouse, and real drags between
panels. They call the panels' slots and send synthetic events. The tests point the preset
stores at files under `probes/out`, so your own presets are not touched, and every run copies
`%LOCALAPPDATA%\Maxon\Autograph\Workspaces` and `Documents\Maxon\Autograph\Settings` before
Autograph starts and puts them back after it quit.

## Building a release

A release is the plugin in its two editions, built from the same source. Autograph is not needed for the build, only its Python (or any Python 3.9 or newer on the PATH):

```
powershell -ExecutionPolicy Bypass -File tools\build-release.ps1 -Version 0.5.0
```

That writes to `dist\`:

| File | What |
|---|---|
| `autograph_4d_0.5.0.zip` | The standard edition: everything but replace mode (`ap_takeover.py`, `qml/takeover`) |
| `autograph_4d_plus_0.5.0.zip` | The plus edition: everything |
| `standard\autograph_4d`, `plus\autograph_4d` | The two editions unpacked, to install and to test |
| `SHA256SUMS.txt` | The zips' checksums |

Each zip holds one folder, `autograph_4d`, whose `ap_build.py` names the edition, the version and the commit it was built from. Without `-Version` the version is taken from a tag at the current commit (`v0.5.0`). The build stops when a Python file does not parse, or when something in the standard edition needs a file that only the plus edition holds, and it reads each zip back before it reports.

To try both editions in Autograph (it installs each in turn, checks what makes the edition, and installs the source again):

```
powershell -ExecutionPolicy Bypass -File tools\test-release.ps1                  # a trial build in dist\test
powershell -ExecutionPolicy Bypass -File tools\test-release.ps1 -Version 0.5.0   # builds the release into dist\ and tries it
powershell -ExecutionPolicy Bypass -File tools\test-release.ps1 -NoBuild         # tries what dist\ holds
```

A panel's own test runs on a built edition when `AG4D_PLUGIN_SOURCE` names its folder (`$env:AG4D_PLUGIN_SOURCE = "dist\standard\autograph_4d"` before the command). Install the source again afterwards: `tools\install-plugin.ps1 -Name autograph_4d` without that variable.

## Author

Wolf (<wolf@wolfnimations.com>)

## License

MIT. See [LICENSE](LICENSE).
