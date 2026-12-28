# The plugin's code

All panels of Autograph 4D are one Autograph start-up plugin. Autograph runs `init.py` of every folder in `Documents\Maxon\Autograph\Python` when it starts; this folder is the one to copy there. The folder's name is also part of the names of the files the plugin writes (its log, the presets, the cache), so keep it as it is.

For what the panels do and how to install them, see the [README at the top of the repository](../../README.md).

## How it is built

- **Python + QML.** Each panel is an `Autograph.CustomPanel` registered in `init.py`. A panel owns a backend object (a `QObject`) and hands it to its QML file as `backend`. The QML draws; the backend reads and edits the project through the `Autograph` Python module. In replace mode the same QML and backend sit in a host item inside Autograph's own panel instead (`ap_takeover.py`).
- **Polling, not callbacks.** A backend polls the selection and the visible rows on a timer (120 ms). Callbacks handed to Autograph cannot be unregistered and must outlive everything they touch, so they are avoided.
- **A flat row model.** Trees are flattened into one list model (`RowModel` in `ap_backend.py`). Each row is a dict that is set once (`static`) plus a state dict that is refreshed; nothing is cached across a change of structure.
- **Autograph's own panels as engines.** What the Python API cannot do is done by finding the QML items of the built-in panels in the window and calling their functions. That is why those panels must be in the workspace. The bridges are `RqNativeBridge.qml`, `SpNativeBridge.qml`, `OlNativeMenu.qml`, `OlDropArea.qml` and `NativeParam.qml`.
- **UI scale.** Every pixel size in QML is multiplied by `UICore.Theme.guiScaleFactor` (`u`).

## Files

| File | Role |
|---|---|
| `init.py` | Registers the panels and puts them in the "Autograph 4D" sub-menu of the Panels menu; in the plus edition also the menu bar's "4D" menu. Holds the rules that keep Autograph from crashing on quit (module-level factories, live-panel list, close hooks) |
| `ap_backend.py` / `qml/Main.qml` | **Attributes**: selection sources, Properties rows, edit slots, generators and modifiers, the layer tree, custom tabs, presets |
| `ol_backend.py` / `qml/Outliner.qml` | **Outliner**: layers, parent tree in render order, bars, keyframe rows, selection and time through the Timeline panel; below them the tracks of the composition's audio mix, as rows of the same kind in a pane of their own |
| `ol_audio.py`, `ol_wave.py` | What Autograph's API says about audio mixes and audio layers (no Qt, no state); the waveform of a WAV file, read by the plugin for the bars |
| `qml/components/PickPopup.qml` | A popup to choose by name from one or more lists with a search field (the Outliner's composition box, audio box and a track's source) |
| `rq_backend.py` / `qml/RenderQueue.qml` | **Render Queue**: entries, outputs and folders, kept in step with Autograph's render manager |
| `sp_backend.py` / `qml/Sources.qml` | **Sources**: project items as a tree with an order of its own |
| `pp_backend.py` / `qml/Presets.qml` | **Presets**: every saved preset in four categories, with favourites and folders; sends a preset to the panel it belongs to |
| `tp_backend.py` / `qml/ToolPanel.qml` | **Tool Settings** (switched off, see below) |
| `ng_backend.py` / `qml/nodegraph/Main.qml` | **Node Graph**: the slots of the panel, polling, the path into node folders. The graph itself: `ng_graph.py` (how it is stored in a composition), `ng_wires.py` and `ng_read.py` (what nodes and wires are in Autograph), `ng_nodes.py` (every edit), `ng_folder.py` and `ng_group.py` (node folders), `ng_convert.py` (compositions taken apart), `ng_icons.py`, `ng_native.py` |
| `ng_drops.py` | What the other panels drop on a node graph: layers from the Outliner (copies, as nodes), presets from the Presets panel (modifiers, generators, layers) |
| `ng_plugin.py` | The Node Graph's place in the plugin: its one backend, the entry in the Timeline's new-layer menu, the icon of graphs in the Project panel, and what the other panels ask of it (which compositions are graphs, open one in the panel) |
| `ng_log.py` | The Node Graph's `log()`: `ap_log` with a prefix |
| `ap_build.py` | Which build this is: the edition (`standard` or `plus`), the version and the commit. `tools/build_release.py` writes it anew for each edition of a release; in the source it says `plus`, `dev` |
| `ap_takeover.py` / `qml/takeover/` | **Plus edition only** (the standard edition's release does not hold them, and `init.py` loads the module only when `ap_build.REPLACE_MODE` is set). **Replace mode**: puts `Host.qml` into Autograph's own Timeline, Inspector, Project panel and Render Manager to show the plugin's panels there, the "4D" button of their tab bars (`TabToggle.qml`), and the two files that keep the hosted panels' state (see [takeover.md](../../references/docs/takeover.md)) |
| `vw_backend.py` / `qml/takeover/ViewerHost.qml` | **Plus edition only. The viewer layout**: Autograph's own Viewer with its controls moved into two bars of the plugin's and a card of options, the native bars folded away. The host is put into each Viewer by the takeover's hub like the hosts of the replaced panels; the backend keeps what the layout remembers and orders items, which QML cannot (see [takeover.md](../../references/docs/takeover.md), "The viewer layout") |
| `pal_backend.py`, `pal_commands.py`, `pal_store.py` / `qml/palette/` | **Plus edition only. Palettes**: panels without a tab bar that hold buttons (the one panel class that can be open several times). The store is the user's file of palettes; the commands are texts (`layer:...`, `gen:...`, `mod:...`, `tool:...`, `preset:...`, `project:...`) that trigger Autograph's own menu entries and tool buttons through `PalNative.qml`; `Main.qml` also hides the tab bar and docks and sizes the panel (see [palettes.md](../../references/docs/palettes.md)) |
| `ap_shortcuts.py` | The panels' own keys (Alt + G in the Outliner) and the user's file that re-binds them |
| `ap_native.py` | Finds Autograph's own QML items in the window |
| `ap_projsel.py` | Reads the Project panel's selection (there is no API for it) |
| `ap_catalog.py`, `ap_icons.py` | Names and icons of generators and modifiers |
| `ap_masks.py` | The masks of a 2D layer as a list: what a mask is made of in Autograph (a Merge modifier on the layer's Mask input over a Constant named "Mask Base") and every edit of the list (no Qt, no state) |
| `qml/components/MaskBox.qml` | The mask box at the top of a 2D layer's Mask tab: lines with switch, mode and channel, drops of layers and sources, reordering by drag |
| `ap_hints.py` | What the API does not tell: tab grouping, units, ranges, dimension labels, tabs per effect |
| `ap_presets.py`, `rq_presets.py` | The preset files (one shared store each, used by every panel) |
| `qml/components/NativeList.qml` | What can be added to a list Param (a Switch's inputs, uniform parameters, pins) and adding it, through Autograph's own Param object |
| `pp_library.py` | The Presets panel's favourites and folders |
| `pp_transfer.py` | Presets as a file: what the Presets panel exports and imports (the format is in its docstring) |
| `ap_live.py` | Which panels are open: how one panel reaches another |
| `ap_parent.py` | Parenting for the Outliner and Attributes: the real parent, the place in the tree (Reset / New Parent, materials), keeping a layer in place on screen |
| `ap_store.py` | Packs what a panel keeps in the workspace and project files into numbers (Autograph loses text there) |
| `ap_files.py` | Writes the plugin's JSON files (presets, library, replace mode) so that a failed write never empties them |
| `ap_log.py` | `log()`: writes to Autograph's log and to the plugin's own log file |
| `qml/components/` | Shared pieces: rows, popups, small controls, and the bridges to the built-in panels |
| `qml/icons/` | The plugin's own icons; all others are Autograph's |

## Things to know before changing it

- **Python changes need an Autograph restart.**
- **Keep Autograph objects referenced.** A Python wrapper that is collected while Autograph still uses the object can crash it. The same goes for QML: an object that a native function returns to our QML becomes the QML engine's to delete, so the bridges pin such objects or avoid keeping them.
- **Never hand Autograph a text in a panel's saved state.** Autograph 2027.0 gives every text value from `saveInWorkspace` / `saveInProject` back as random bytes, and can end over one when a workspace is loaded. `init.py` therefore packs each backend's state into numbers (`ap_store.py`); a backend's `save_state` / `save_project` may hold any plain values, as long as they go through there.
- **The Tool Settings panel** is only registered when the environment variable `AG4D_TOOL_PANEL` is `1` (`TOOL_PANEL_ENABLED` in `init.py`).
