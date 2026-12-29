# Autograph 4D

Panels for Maxon Autograph 2027 that work more like the managers in Cinema 4D. One Python + QML plugin, six panels:

| Panel | Use it in place of | In short |
|---|---|---|
| **Attributes** | Inspector | The selected layers' parameters in tabs, like Cinema 4D's Attribute Manager |
| **Outliner** | Timeline | Layers as a parent tree, with bars, keyframes and audio tracks |
| **Render Queue** | Render Manager | Entries, outputs and folders in one list, with presets |
| **Sources** | Project panel | The project's items as a tree you order yourself, with a preview |
| **Presets** | (new) | Every saved preset, with favourites and folders of your own |
| **Node Graph** | (new) | Compositing with nodes. Needs Autograph 2027.1 |

Unofficial: not affiliated with or endorsed by Maxon. In active development, so expect rough edges and read "Known limits".

![Autograph 4D+ on Autograph's Cyber City demo project: Sources at the left, Attributes at the right, a palette of layer buttons below the Viewer, the Outliner with an audio track at the bottom, each inside Autograph's own panel](readme_assets/overview.png)

## Install

Needs Autograph 2027 (tested with 2027.0 and 2027.1 on Windows 11; macOS untried; 2026 is not supported). Nothing else to install.

A release comes in two editions. Take one:

| Download | What it is |
|---|---|
| `autograph_4d_<version>.zip` | **Autograph 4D**: the panels, used beside Autograph's own |
| `autograph_4d_plus_<version>.zip` | **Autograph 4D+**: the same panels, shown inside Autograph's own panels (replace mode), plus a new Viewer layout and palettes |

1. Unzip it into `Documents\Maxon\Autograph\Python` (create the folder if needed), so that `Documents\Maxon\Autograph\Python\autograph_4d\init.py` exists.
2. Restart Autograph and open the panels from **Panels > Autograph 4D**.

Both editions are the same folder, so install one at a time; they share your presets and settings. To update or switch edition, replace the folder. To uninstall, delete it. If you have the separate **Node Graph** plugin (`node_graph` in the same folder), delete it: it is part of this plugin now.

**Keep Autograph's Timeline, Inspector, Project panel and Render Manager somewhere in the workspace** (a hidden tab is enough). The panels work through them where the scripting API ends.

## Autograph 4D+ (experimental)

Everything in this section is in the plus edition only, and has been run by the automated tests but not yet much by hand. The plus edition adds a menu **4D** to the menu bar.

- **Replace mode.** Autograph's Timeline shows the Outliner, the Inspector shows Attributes, the Project panel shows Sources and the Render Manager shows the Render Queue, in every layout. Nothing of Autograph's is removed: a **4D** button in each panel's tab bar switches that panel to Autograph's own view and back, and **4D > Toggle Panels** switches all panels of a kind. Switch the whole mode off or on with **4D > Replace Autograph's Panels** (takes effect at the next start). In this mode the panels keep their per-project data in files of their own (see "Files the plugin writes"), so it does not travel with a project.
- **Viewer layout.** Autograph's own Viewer controls, rearranged into a top bar (tools fold button, 2D / 3D, sources, zoom), a bottom bar (timeline, time, playback, frame rate, format) and an options card for the rest. The 4D button in the Viewer's tab bar switches back to Autograph's arrangement.
- **Palettes.** Strips of buttons without a tab bar, as in Cinema 4D: one click makes a layer, adds a generator or modifier, applies a preset or switches a Viewer tool. Open one with **Panels > Autograph 4D > Palette > New Palette Panel**; right-click it to add buttons and dividers, move it to another edge, or manage palettes. Your palettes are kept for all projects.

## What the panels do

### Attributes

![Attributes panel](readme_assets/attributes.png)

- Follows the selection in the Timeline and the Project panel; with nothing selected it shows the open composition.
- **Selection Overview**: a strip per layer with blend mode, opacity and switches, its Source, Mask and Transform inputs, and its modifiers as tags you can select, reorder, move to another value or Ctrl + drag to copy. Shapes generators list their folders, shapes, fills and strokes.
- **Properties** in tabs (Ctrl-click or drag along the bar for several at once; the tabs you had open are remembered). Several selected layers are edited together. Every kind of object has tabs of its own.
- Keyframe, generator and modifier buttons on every value; click a modifier to open it, a breadcrumb leads back. Right-click a value for copy / paste, links, sharing, reset, keyframe commands and exposing it to the composition.
- **Mask box** on a 2D layer's Mask tab: drag in layers or sources as masks, each with on / off, mode (Subtract, Union, Intersect, Exclude), follow-the-layer and channel (Alpha or Luma, also inverted). Select several to edit, reorder or delete them together. The masks are plain Autograph, so the project renders without the plugin.
- **Parenting**: Reset Parent, New Parent and Inherit Dimension; 2D and 3D layers can be parented to each other, and a layer stays where it is on screen.
- Presets for layers and effects, a colour picker, a code editor for the Shadertoy, layer fields for values that point at a layer, custom tabs and parameters on compositions, and a button that opens curve values in the curve editor.

### Outliner

![Outliner panel](readme_assets/outliner.png)

- The layers as a tree by parenting, in render order. Drag onto a layer to parent, between two to reorder, Ctrl + drag to duplicate.
- Per layer: source, blend mode, opacity, 2D / 3D, visible, solo, lock. Press a switch and drag down to set several; Alt + click the eye makes a guide layer. The parts of a row can be reordered and hidden in the title bar.
- Bars to move and trim, keyframes to drag, a selection box for keyframes, and Autograph's Multi-Edit modes on several layers.
- A layer's folder opens its whole parameter tree with editors and keyframe buttons.
- **Audio tracks** in a pane of their own below the layers: add sounds from a popup or by dragging, reorder, rename, solo, set volume, move and trim. WAV files show their waveform.
- Autograph's curve editor inside the panel, the Timeline's own layer commands on right click, an add-layer list, and Alt + G to group layers under a null.

### Render Queue

![Render Queue panel](readme_assets/render-queue.png)

- Entries, outputs and folders in one list: drag to reorder, Ctrl + drag to duplicate, markers decide what renders.
- File name with tokens, path (also relative to the project file) and container per output, Format and Output settings, presets.
- Render, quick render and cancel, with progress. A Parameters tab for compositions with custom parameters.

### Sources

![Sources panel](readme_assets/sources.png)

- The project's items as a tree with folders, in your own order, with a preview and details of the selected item.
- Compositions from sources, from the selection or from the passes of a multi-layer EXR; add compositions to the render queue; turn still images into the image sequences they belong to.
- Columns you choose and reorder, filters by name and type, "Show Only This Folder".

### Presets

![Presets panel](readme_assets/presets.png)

- Render settings, layer presets, generators and modifiers, each with Favorited, All and folders of your own.
- Double-click to use a preset on what is selected, or drag it onto an input or tag in Attributes, the Outliner or the Node Graph. Several selected presets are used together.
- Export presets to a file and import them again.

### Node Graph

![The demo composition as a node graph: layers, masks and merges down to Graph Out](readme_assets/node_graph.png)

- A graph is an ordinary composition underneath, so Autograph renders, saves and undoes it as usual. Convert a composition (as a copy) or start empty.
- Layer nodes carry their modifiers as tags; modifiers can be nodes of their own; Merge and Transform nodes; masks and shared values through a node's left side.
- Add nodes from the bar, by right click, or by dragging in footage, compositions, Outliner layers and presets.
- Node folders (a graph inside a node, reusable), Ctrl + drag to duplicate, copy / paste, one undo step per action.

## Known limits

- **It leans on Autograph's internals.** Where the scripting API ends, the plugin calls into the QML of Autograph's own panels, so an Autograph update can break parts of it.
- **Not everything can be undone**: trims in the Outliner, some keyframe edits, and edits in the Render Queue.
- The Outliner has no work area; audio tracks are not shown in Attributes; waveforms are for WAV only.
- Autograph may not close after a layer was used as a mask (seen in scripted scenes only; please report it if you see it).
- Autograph crashes when a layer is switched between 2D and 3D while a layer parented to it was itself switched in the Timeline.
- Node Graph: 3D layers, cameras and lights are left out when a composition is converted; long chains of Merges get slow; image sequences, audio and third-party effects as nodes are untried.

## Files the plugin writes

Besides the project file and the workspace, in `%LOCALAPPDATA%\Maxon`:

| File | What |
|---|---|
| `Autograph-autograph_4d-presets.json` | Layer and effect presets |
| `Autograph-render_queue-presets.json` | Output presets |
| `Autograph-autograph_4d-preset-library.json` | Favourites and preset folders |
| `Autograph-autograph_4d-catalog.json` | A cache of effect names; safe to delete |
| `Autograph-autograph_4d.log` | The plugin's log, fresh each session. Attach it to bug reports |
| `Autograph-autograph_4d-palettes.json` | Plus edition: your palettes |
| `Autograph-autograph_4d-takeover.json` | Plus edition: replace-mode settings |
| `Autograph-autograph_4d-takeover-projects.json` | Plus edition: the replaced panels' data per project file |

`Autograph-autograph_4d-shortcuts.json` is read if you make it, to give a panel command another key, for example `{"outliner.groupUnderNull": "Ctrl+G"}`.

## For developers

| Path | What |
|---|---|
| `plugins/autograph_4d/` | The plugin. Its [README](plugins/autograph_4d/README.md) says how the code is organised. As it is in the repository it is the plus edition |
| `probes/test_*.py`, `tools/` | End-to-end tests that run inside Autograph, and the scripts that run them and build a release: see [tools/README.md](tools/README.md) |
| `references/` | Notes on building Autograph plugins (the scripting API and its gaps, crash rules, testing): start at [AGENTS.md](references/AGENTS.md) |

## Author

Wolf (<wolf@wolfnimations.com>)

## License

MIT. See [LICENSE](LICENSE).
