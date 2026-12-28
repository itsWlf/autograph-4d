# Node graph (`plugins/autograph_4d`: `ng_*.py`, `qml/nodegraph`)

Read before changing the Node Graph panel, or for anything that wires layers together with Layer Image and Merge, moves or shares modifiers, feeds pictures into a composition from outside, pastes layers by script or moves them into another composition, adds an entry to the Timeline's new-layer menu, changes icons in the Project panel, or brings a panel's tab to the front by script.
Everything marked tested was run in Autograph 2027.1.0 between 2026-12-15 and 2026-12-17, as a plug-in of its own (`node_graph`). On 2026-12-22 it became a part of Autograph 4D; "Inside Autograph 4D" below says what changed with that, and everything in that section was tested that day. The look and the behaviour follow the user's mockups (`designs/Node Graph/`; V2 is the current one).

## Inside Autograph 4D (tested 2026-12-22)

Node Graph was a plug-in of its own. Its modules and QML were moved into `plugins/autograph_4d` almost unchanged, so that the two can be compared file by file: the Python modules keep their names (`ng_*.py`), the QML sits in `qml/nodegraph` (it has a `Main.qml` and a `ColorPicker.qml` of its own), its icons are `qml/icons/ng_*.svg` and `icon_node_graph.svg`.

- **Registration.** `init.py` has a `NodeGraphPanel` like every other panel, whose backend is the one shared `ng_plugin.backend()`. The panel keeps the id of the old plug-in (`com.wolfnimations.nodegraph.NodeGraphPanel`), so a layout saved with that plug-in keeps its panel; the Panels-menu code moves that id into the "Autograph 4D" sub-menu too. "New Node Graph Layer..." is in the menu bar's "4D" menu, which only the plus edition has (the standard edition adds nothing to the menu bar; a graph is made there from the panel's plus or the add-layer lists).
- **Both installed.** When a folder `node_graph` with an `init.py` lies beside the plugin's, the part inside Autograph 4D stays off and says so in the log: both would register the same panel id (the second `registerPanelClass` raises), and their modules have the same names in a `sys.path` that all start-up scripts share.
- **Needs Autograph 2027.1.** Autograph 4D runs on 2027.0 too; there `init.py` leaves the Node Graph out.
- **Sources panel.** The Sources panel reads each item's icon from the Project panel's model, which knows nothing of node graphs. `ng_plugin.kinds(project)` tells which compositions are graphs, insides of node folders, or the small compositions that feed a folder (asked at every look, answered from a copy that is at most a second old); `sp_backend._icon_of` shows Node Graph's icon for those, in the row and in the preview. A double click on a graph or folder there opens it in the Node Graph panel and leaves the Timeline alone.
- **Drags out of the Sources panel** carry the data that Autograph's Project panel sends, made by the Sources panel itself. `ng_plugin.dragged_names` first asks the Sources panels, which know the address of every item they have read (`sp_backend.names_for_drag`), and only then Autograph's Project panel.
- **Outliner.** The source icon of a layer that shows a graph is Node Graph's (`ap_backend.source_icon`, which the Attributes panel uses too). A double click on such a layer calls `ng_plugin.open_graph` instead of going into the composition: a graph's composition is a stack of hidden layers. "Node Graph..." has a fixed place in the add-layer list (`Outliner.qml` `addPlan`: after the adjustment layers); before, as an entry that the list did not know, it landed under "More".
- **A fault found on the way**, in the old plug-in too: `ng_folder.py` had two functions called `release`, and the second (an edit) replaced the first (what the project's closing calls), so closing a project raised a `TypeError` inside the close hook and the list of compositions made in that project was never emptied. The first is `forget()` now.

- **Another fault of the move, found a day later**: `Look.tint()` told the plug-in's own icons (drawn in the node's ink colour) from others by `/node_graph/` in their path, the old plug-in's folder. Here they are `qml/icons/ng_*.svg` and `icon_node_graph.svg`, so the icon of a folder node or of a graph used as a node kept its own grey on a node with a light colour. The check names the new places. **[read in the code; in a capture the icons on dark nodes look as before, a node with a light colour was not looked at]** A check that names a folder is one to look for when a plug-in moves.

### Layers from the Outliner, presets from the Presets panel (`ng_drops.py`, tested 2026-12-22)

The graph's drop area (`qml/nodegraph/Main.qml` `ngDrop`) takes two more kinds of drag. Both are taken in 60 ms after the drop (`Backend._later`): the panel the drag came from is still inside its own drag call then.

**Layers** (mime `application/x-ag4d-layers`; the Outliner tells `ap_backend.DRAGGED` which layers and which composition when a drag leaves it). `drop_layers` copies them into the graph through the Timeline's clipboard, as `ng_folder.paste` does for nodes, so everything on them is kept: keyframes, generators, modifiers. The originals stay.

- The Timeline has to show the composition that is copied from, then the graph; it is put back to what it showed, with its selection, in the same call, so the Outliner (which follows the Timeline) never sees the graph. For the same reason the new nodes are selected in the panel only (`nodesDropped`), not in the Timeline as after every other edit: that would take the Outliner into the graph's composition and away from the layers the user is dragging.
- A copy becomes what `ng_convert` makes of such a layer (`_Taker`, a `_Converter` without the reset of the graph): a layer node with its mask as a node on its left; a Transform node for a layer without a picture; an Adjustment node with its modifiers for an adjustment layer (its area is not kept, the panel says so). A parent that was dragged along is a wire, because the paste points the copy's parent modifier at the copy.
- **Links that leave the graph are cut** (`_cut_outside_links`, `_cut_outside_pictures`): a value linked to a layer that stayed behind, a parent that stayed behind, a Layer Image that shows a layer that stayed behind. The graph is usually shown by a layer of the very composition the layers come from, and a link back into it would make the two compositions depend on each other in a circle (what froze Autograph in "Node folders" above). The panel names the layers it did this to.
- 3D layers, cameras and lights are left out before anything is copied, and so is a layer that shows this graph.
- Dropped on a wire, a layer is laid over the picture there and its Merge gets the layer's blend mode, opacity and in and out point (`_Taker.blend`, the tail of `_Converter.merge`). On the board those are not used, as a wire leaves them out; the panel says so when they are not the plain ones.
- Two undo steps (Autograph's paste, then the rest), which `Backend._whole_paste` keeps together as for pasted nodes. Only the layers that are nodes afterwards are given to it: an adjustment layer is replaced by a new layer, and after an undo of the second step alone its pasted layer would be taken for a node (one more undo removes it).

**Presets** (mime `application/x-ag4d-preset`, the refs of the Presets panel, one per line). `preset_kind` tells the drop area what the drag would do, so that it can refuse it while it is dragged (an output preset, a modifier for numbers) and show where a modifier would go. The effects are made and filled in by the Attributes panel's code, through the engine that layer presets use (`pp_backend._apply_engine`: `Catalog.make_like`, `_apply_snap`), inside the graph's one undo step.

| Preset | Dropped on | Becomes |
|---|---|---|
| Modifier (for pictures) | a node that takes modifiers | its modifier, at the place the mouse is at among the tags (`modsAt`), several in their order |
| | a modifier node | a modifier node behind it, in its wires |
| | the board | a modifier node; several are a column, wired in their order |
| | a wire | the same, put into the wire (`Graph.insert`) |
| Generator (for pictures) | a layer node | that node's source (the first of several; the rest are nodes) |
| | the board, a wire | a layer node; on a wire it is laid over the picture there |
| Layer | anywhere | a node like a dragged layer (`layer_from_preset`, then the same taking-in); 3D layers, cameras and lights are refused |
| Output | | refused: those go to the Render Queue |

Not tried: a real drag of either kind (the test sends the drop events with the data the panels put into their drags); a modifier preset dropped on a modifier node, several generator presets at once, a layer with a mask, an adjustment layer or a null as a layer preset (the code is there, the test has no step for them); a layer with a link to a layer of a third composition; retimed layers.

**A test trap**: `frameAll()` frames the selected nodes only when several are selected (and a drop selects what it made), and it does not zoom out below 0.15, so nodes that were dropped far apart do not all fit. A step that aims at a node or a wire therefore centres the view on it first (`look_at` in `probes/test_ng_project.py`); aimed at an item that is outside the view, a drop event lands outside the window and nothing happens, without any error.

### Bringing a panel to the front (`ng_plugin.show_panel`)

There is no call for it; `Panel.visible` and `Panel.maximized` cannot be set to that end.

- **Open a panel**: tick its entry of the Panels menu. The entry is found by its `entryID`, which begins with the panel's plugin id, wherever it sits (the plugin's own entries are in a sub-menu). The panel's item exists a moment later, so a timer looks for it.
- **Make its tab the front one**: walk up from the panel's item to the tab view and set `currentIndex`. **The tab view is the item that has `currentTabContent`** (class `WorkspacePanelTabView`). A layout inside it (`StackedLayout`) is met first on the way up and has `tabs` and `currentIndex` too: set there, the panel shows on screen, but Autograph still takes it for hidden (`Panel.visible` stays false and a screen capture of the panel is refused with "the panel is not the tab in front of its container"). Set on the tab view, the view, the tab bar and the layout's own record (`containerUINode.currentIndex`) all follow; five other ways that were tried (`containerUINode.currentIndex`, the tab bar's `setCurrentIndex`, `click()` on the tab button, each with or without the `...ChangedByUser` signals) did the same (`probes/probe_tabfront.py`).
- The tabs are read as the list property `tabs`, not with `getTabContentAtIndex(i)`: an object that a function returns to JavaScript can become the JavaScript engine's to delete ([sources-panel.md](sources-panel.md)).
- **Autograph's own Text panel opens by itself** now and then (seen when nodes were grouped into a folder, with no text layer anywhere), as a tab in front of whatever else is in its container. With the factory layout that container is the one a newly opened panel of a plug-in lands in, so a test of such a panel has to bring it back before every step (`keep_front` in `probes/test_ng_panel.py`).

### Looking through the window

The timer that adds the new-layer entry and looks after the Project panel's icons walked through every item of the window in Python (18 to 45 ms then; about 130 ms once the window holds the Autograph 4D panels as well). That walk is done in QML now (`ng_plugin._PANELS_QML` `scan`: 10 to 25 ms), which calls `LayerMenu.extend` and `ProjectBridge.attach` itself.

## Can a plug-in add a layer type?

No: the Python API has no call that registers a layer, generator or modifier class (checked in `probes/out/api_dump.txt`). An OFX plug-in adds an effect whose only interface is a parameter list, and it could not hold Autograph's own modifiers as nodes (**inferred**).

What the plug-in does instead looks like a layer type to the user: "Node Graph..." in the new-layer menu offers an empty graph or a composition, and adds a `Layer2D` whose source is a generated composition, the graph.

## The files

| File | What |
|---|---|
| `ng_graph.py` | Storage, undo steps, small readers, project items |
| `ng_wires.py` | What wires, masks and shared modifiers are in Autograph; `Parts`, the one place that takes a modifier list apart |
| `ng_read.py` | `GraphReader`: what each kind of layer means as a node, what is wired to what, what was changed from outside |
| `ng_nodes.py` | `Graph`: every edit, and `heal` |
| `ng_folder.py` | Node folders, their instances and feeds; what is dropped on a graph; delete, copy and paste |
| `ng_group.py` | Several nodes into a new folder |
| `ng_convert.py` | Empty graphs, and compositions taken apart |
| `ng_backend.py` | The slots of the panel; polling; the path into folders |
| `ng_icons.py`, `ng_native.py` | Icons and names of effects; Autograph's Project panel |
| `ng_plugin.py` | What the panel needs around it (one backend, the timer that adds to Autograph's own panels, the picker) and what the other panels ask of it; `init.py` registers the panel |
| `ng_log.py` | `log()` for these modules: the plugin's log with a prefix |
| `ng_drops.py` | What the other panels of the plugin drop on a graph: layers out of the Outliner, presets out of the Presets panel |
| `qml/nodegraph/Main.qml` | The shape of nodes, dragging, wiring, lists. Its parts: `GraphBar`, `Breadcrumb`, `GraphNode` with `ModifierTag`, `Wire` with `curve.js`, `NodeTools` (the buttons around a node), `NodeArrows` (the arrows on its sides), `NodeMap`, `ColorPicker`, `Look` (colours) |

## How a graph is stored

A graph is a composition, so Autograph renders, saves and undoes it.

| In the panel | In the project |
|---|---|
| Node | One hidden `Layer2D`; its id is the layer's unique name |
| The pictures on its upper edge | One: a Layer Image (`LinkedLayer`, `SourceWithEffects`) on the layer's source. Several: an empty Constant on the source and a Merge modifier for each at the start of the modifier list, named after its layer |
| Modifiers on a node | The rest of that list, without the two below |
| Mask (any picture plugged into the left) | A Merge `ngMask` in mode `DestinationIn` at the end of the list. For a modifier node and an Adjustment: the `mask` of their modifiers |
| Transform plugged into the left | A `ParentTransform2DModifier` driven by the Transform node's transform |
| A map or matte that a modifier takes besides (`extras`) | A Layer Image on that Param of the modifier; a port of its own on the node, also for modifiers on ordinary nodes |
| Modifier node plugged into the left | A modifier of the same class whose Params are shared with it (`shareParamWith`); which one it is stands in the data (`mods`) |
| Eye | A Merge `ngHide` with an empty picture. Modifier nodes, Adjustments and Transforms let the picture through instead |
| Solo, chosen Graph Out | The layers' own `visible`: only those are on |
| Order of the layers | The order of the wires: every node above those whose pictures it takes, see below |
| Kinds, places, colours, open nodes | JSON in a `TextFieldParam` on a "Node Graph" tab of the composition, told by what it begins with and not by its name. `v` 1 and 2 are brought up to date when read |

**The order of the layers matters** (tested 2026-12-17, `layer_order`). With a layer below one whose picture it takes, Autograph can leave a picture out or show the whole graph as if nothing in it moved. It does so every time, but only when it has nothing of the picture in its cache, so it looks right at first and breaks later:

- The layer of a folder node above a node that takes its picture through one more node: what comes into the folder is missing.
- The layer of a mask above the one that it masks, after a group with that mask was undone: every frame shows second 0, with all values and links as they should be. Wiring everything anew did not help, sorting the layers did.

`Graph.store` sorts the layers after every edit, `Graph.heal` those of the graph that is shown, and `ng_folder.heal` those of every graph with folder nodes after a project was opened. Only pictures count, not transforms that are followed. It may be behind some of the odd single pictures under "Known limits" too (**inferred**).

## Changes that are made outside the panel (tested: `outside`, `dead` and `twins` in `test_ng_graph.py`)

The user can delete, copy and undo in the Timeline and the Project panel. `GraphReader.ails()` looks for what does not fit together, `Graph.heal()` and `ng_folder.heal()` put it right. Neither makes undo steps: those would lie on top of the user's own and come again after each undo. Both go on when one node or folder cannot be put right (a log line; the look at the project would otherwise fail again every few seconds), and graph data that is damaged (the text can be typed into in the Inspector) reads as "no graph".

- **A layer is deleted**: the Layer Images that show it stay, without a layer, and Autograph then renders **nothing at all of everything that uses one, directly or further down the graph**. Switching off the Layer Image, or the Merge that uses it, does not help; only something else in its place does. `W.cut` swaps it for an empty picture (or for nothing, where a modifier would work on the empty picture: Invert makes white of it) and keeps the old one. When an undo brings the layer back, Autograph links the kept one to it again, wherever it is; that is how `W.revive` knows that the wire can go back. The `dead` scene compares the pictures with those after a deletion in the panel.
- **A mask's layer is deleted**: the same, and `ngMask` is switched off meanwhile, since an empty mask would leave nothing of the node.
- **The chosen Graph Out is deleted**: another takes over.
- **Nodes are copied in the Timeline**: the kind of the copy is read off its layer (`_kind_of`).
- **A layer whose modifier shares its values is deleted and brought back by an undo**: Autograph ends the sharing with the deletion and the undo does not restore it. `W.note_couple` remembers who shared with whom and `note_deleted` which of them lost their layer; `parted` finds those that are back, and they are joined again. The same after an undo of a deletion or of a group in the panel.
- **A layer shows the inside of a node folder** (put there in the Timeline or the Inspector, or dropped on the graph before the panel knew better): it becomes a folder node, and a folder node that is given another source becomes a layer (`right_kind`).
- **A graph is duplicated in the Project panel**: layers keep their unique names, and the feeds of its folder nodes still show the layers of the *original*. `uid_of` therefore compares the layer itself and not its name; `ng_folder.heal` gives the copy feeds of its own.
- **The graph's text is changed by hand.** It is a text value on the composition's "Node Graph" tab, and the Inspector lets the user type into it. Text that is no JSON, or has no `v` or `nodes`, reads as "no graph" (`G.load` gives None). A node's entry without a kind is left out and a place that is no number becomes 0 (`G._sound`: everything that reads a graph takes `k`, `x` and `y` for granted); an entry of a kind that is not known, or whose layer is no 2D layer, is left out by the reader (`GraphReader.__init__`). A layer whose entry went is a layer made in the Timeline from then on, `heal()` takes it in again, and the stored text is sound after that. **[tested 2026-12-23: `damaged` in `test_ng_project.py`]**
- **One node cannot be read** (an effect that refuses a question the reader asks). Before, that was the whole graph: "could not be read", again every three seconds. Now `ails()` passes such a node over (`_any`), `layer_order()` lets it wait for nothing, and `read()` gives it in its place with `broken` saying why and without the wires that go into it (those that leave it are found at the nodes they go to). The panel draws it with a red edge and says once which node it is (`Backend._tell_broken`). **[tested 2026-12-23 with a reader made to fail for one node: `unreadable`]** Not soft: an edit of such a node (it fails with the reason, as before), and what edits ask about the whole graph (`readers`, `border`).

All of this happens when the panel looks at the graph, so a graph that is not shown stays as it is until it is.

An edit is done as a whole or not at all: `undo_step` undoes its macro when an error leaves the block. It begins by setting the data to what it is already, because **an empty macro is no undo step**: undoing it would take back the user's last action (tested). What can be refused is checked before the step is opened (`Graph.check`), so that it costs the user no redo.

## Wires and drags

- A selected node is selected in the Timeline, which brings it into the Inspector: its layer, and for a modifier node its modifier (`selectNodes`). Rows of layers and of modifiers can be selected together (tested 2026-12-18).
- `selected` keeps the order of the selection; `Graph.connect(srcs, dsts, key)` wires in that order, as one undo step. A picture that the node has already changes its place.
- A wire starts at a port or an arrow (`newWire`), from all selected nodes when the node is one of them. From the right side only modifier nodes go together, because a node takes one mask and follows one transform. With one node, a drag from a wired input takes that wire off instead.
- `targetOf` gives the nearest node within 36 pixels and the side of it; a click without a move connects nothing.
- With Shift, a wire in hand runs through the node that the mouse is on (`via`; also when Shift is pressed there without a move) and goes on from its other side, so a row of nodes is wired in the order in which the mouse came over them. The mouse has to be on the node for that, not only near it, and a node that passes nothing on (a Graph Out, or a layer for a wire that runs upwards) is where the wire ends. It ends at the last of them when it is let go beside the nodes. One undo step (`Graph.connect_through`); a stretch that would close a loop is left out and named. Not for the end of a wire that was taken off an input (tested 2026-12-18, `through` in `test_ng_panel.py`).
- Ctrl + drag duplicates (`ng_folder.duplicate`: copy and paste, so only the wires between the copies are kept).
- Alt + drag takes nodes out of their wires: what came in goes on to what they fed, as when they are deleted. Dropped on the board they are free of every wire but those between them (`Graph.take_out`). Dropped on a wire they go into that (`Graph.insert`): it goes into the node where pictures came in before (`way_in`) and comes out of the one that feeds none of the others; masks and other inputs stay, and nodes that begin with layers only are laid over it. The wires are drawn as they will be while Alt is down (`sourceOf`, the same rules in JavaScript), so their own old wire is a target too.
- A double click on a wire takes it off (`wireAt`, within 7 pixels). Windows sends press, release, press, double click, release; an event without the second press does not arrive.
- The modifiers on a node stand in one row. When they do not fit the wheel scrolls it (`tagShift`); a new one is scrolled into sight. Ctrl or Shift + click selects several (`picked`), on any number of nodes. Delete, a middle click (off or on), cut, copy and a drag work on all of them, in the order in which they stand (`affectedMods`). A drag with Ctrl makes copies (`W.copy_of`). On the board each becomes a node; those of one node are wired in their order, so that they still do the same.
- A right click opens the list of what can be added with cut, copy, paste and "Group into Node Folder" on top (`openMenu`). Copied modifiers go on the selected nodes, or become nodes on the board.
- A node that shows another node graph has a button that opens it (`enter`, the same as for folders).
- A click on a node's icon asks for its colour, for all selected nodes; on a Graph Out that is not the output it makes it the output first. The colour is shown while it is picked (`paint`) and stored when the picker closes, as one undo step.
- Every port says what it is for (`portTip`), and so does a label beside the arrow while a wire is dragged (`goalName`): "Mask", "Picture 2 of 4", "Displace: Depth Map".
- Arrows and buttons lie over the graph and keep their size. While a wire is dragged the arrows have opacity 0 and stay `visible`: a hidden item loses the mouse.

## Node folders

The inside of a folder is a composition with its own data entry on its own parameters; each node that shows it is an instance, so a change inside shows everywhere. They are kept in the project folder "Node Folders". The name of the composition is the name of the folder.

**Different pictures for each instance** took the longest to find (`probes/probe_ng5.py`, `_ng7.py`, `_ng8.py`, tested):

- The folder's composition has an `ImageParam`; its "Folder In" layer is linked to it (`setDriverParam`). Every layer that shows the composition has that Param too, **shared** with the others: setting one sets all. `param.unshare(-1)` on the instance first.
- A Layer Image with `SourceWithEffects` of a layer of the same composition on that Param makes Autograph **recurse until it crashes** (stack overflow, 0xC00000FD), also through a linked layer or a Switch. With `Source`, or with a layer of another composition, it renders.
- So each instance has a small composition of its own, its feed, that holds its pictures and is the Param's generator.
- Autograph passes an instance's Param on **one level**. A folder inside a folder gets nothing of what comes into the outer one. With a single instance the outer folder's input takes the feed directly instead, and then nesting works (`_sync`); with several, the panel says that it does not.

A folder's picture is cut to the composition's frame, going in and coming out, like that of any composition. A layer that reaches beyond the frame and is moved back into it behind the folder has a cut edge.

**Grouping** (`ng_group.py`) moves the layers themselves: `comp.removeLayer(l, True)`, then `other.addLayer(l, True)`, inside one undo step. Everything on them and the Layer Images between them survive, also an undo and a redo. What does not, and what froze Autograph (tested):

- Values that are linked or shared. With a link to or from a value on a layer that moves, also between two layers that move together, Autograph can take the compositions for dependent on each other in a circle. Then the next picture never came: the main thread recursed until it ran out of memory or stack; once `setGeneratorEffect` raised "incompatible generator type, arity or dependency" instead. It needs more folders in the same wire. Taking every link off before (`setDriverParam(None, dimension, -1, True)`; with -1 for the dimension an undo does not bring it back) and putting it on after helps, and a link works across compositions then: values, whole transforms and parents, in both directions. Only the time offset of the layer that drives is not followed there.
- `W.value_links` finds all links, whoever made them, by walking through every Param. **Do not read the modifier list of a switch** (`BoolParamBase`) for that: soon after, Autograph put a modifier back that had been taken off another layer before. Lists of numbers, choices, pictures and transforms are harmless.
- A shared modifier cannot stay shared across the border like that: sharing would not be seen at the next group.
- A layer whose unique name is taken in the other composition gets another, and `getLayerByUniqueName` does not find it by that. The layers of the folder itself are therefore called `ngIn` and `ngOut`, and nothing else is added before the move.
- An undo of `setDriverParam` finds the old source only when its layer is back by then. So links are changed while the layers are where the undo will have them.

A Transform node that is followed across the border gets a stand-in on the other side: a Transform node whose whole transform is linked to it. So the wire is seen in both graphs, and moving the one still moves what follows the other.

A folder has one input and one output. Several pictures from outside are possible when they lie on each other in one node (their Merges move to the folder's input), several to outside likewise. Otherwise the panel says which nodes to select as well. Laid on each other first they look the same only from the bottom of a stack or with Normal blending; the panel says when neither is the case.

**Leftovers.** An undo of a new folder leaves its two compositions in the project. The next folder takes them when they are empty (`_left_over`): whatever brings them back into use lies before that step in the undo stack.

Copying uses the Timeline's clipboard text (`getClipboard(rows, []).getText()`, `TimelineClipboard(text)`, `applyClipboardToSelection`). It works across compositions and keeps the order of the layers; Autograph points links between layers that are copied together at the copies, not always all (`ng_folder._mend` sees to the rest), and numbers their names ("Logo 2"). A cut is a copy and a deletion, and the links in the text are dead when the originals are gone, so `copy` writes down what was wired to what (`_wires_of`, `_pictures_of`) and `_mend` goes by that. The graph has to be the Timeline's active composition for it.

## Findings (tested)

- `shareParamWith` works in 2027.1 for values, keyframes, choices, switches, image inputs and whole modifiers such as Color Curves or Spline Warp, in both directions. (In 2027.0 it did nothing, see [attributes-panel.md](attributes-panel.md).)
- `modifierList.removeModifier(m, True)` then `otherList.addModifier(m, True)` moves a modifier with its keyframes. With `pushUndoCommand=False` the removed modifier is destroyed at once: the undo stack is what keeps it alive. The same holds for a generator taken off with `setGeneratorEffect(None, ...)`.
- A Layer Image with `SourceWithEffects` shows hidden layers, includes transform and parenting, and leaves out the layer's **mask**, **opacity**, **blend mode** and **in / out points**. The converter moves those to the Merge and the mask node. In / out points: a Math modifier (Multiply) on the Merge's Mix, linked to `animatedVisibility`; linking the Merge's own `enabled` changes its value but not the picture.
- With no source at all a layer's modifiers do not run, and with a Layer Image whose layer was deleted neither; a transparent Constant stands in.
- A layer flagged `isAdjustmentLayer` shows nothing through a Layer Image; the flag has to go off.
- `setGeneratorEffect` raises "incompatible generator type, arity or dependency" for a Layer Image that would close a loop.
- Undoing `duplicateProjectItems` leaves the copy in the project when it was changed in the same macro (`probes/probe_ng3.py`), and a **redo** of `createComposition` raised `bad_weak_ptr` (`probe_ng8.py`). So compositions are made outside the undo steps: after an undo, a plain copy, an unused folder or an unused feed stays in the project.
- After a composition was duplicated, `project.loadingSerialization` is True for a moment; the panel shows the result with its next look.
- `setDisplayName` is no undo step. A subclass of `Autograph.UndoCommand` with `doUndo` and `doRedo`, given to `project.pushUndoCommand`, works, also inside a macro (`G.rename`).
- **Autograph's cache hides faults.** A picture can be right only because parts of it were rendered before. `Application.clearCaches()` before a capture tells; it also empties the disk cache, so never with the user's own (`ng_common.cold` checks that, `tools/set-test-env.ps1` gives every test run a cache of its own).
- `unshare` cannot be undone. To take a shared modifier out of its group, share a new loose one with it, unshare that one, and use it (`W.copy_of`): it keeps values, keyframes, modifiers on Params and pictures, a mask included. The same copies a layer's transform, Param by Param (`W.copy_values`); done with the whole transform it copies its parent too. A modifier that is taken off a list and put on another one shares its values again by itself, a deleted layer's does not. `param.getSharedParams()` tells who shares, in 11 us.
- The unique name of a deleted modifier or layer is given out again, so what is stored under a name is checked or cleared before it is believed.
- `setValue(v, INV, ...)` raises when the Param has keyframes; INV is `Autograph.KeyFrame.InvalidTime`.
- `startRenders` needs the command-line licence, so pictures are compared through Viewer captures.
- **Closing a large project and opening another in the same step can freeze Autograph for good** (twice in about 12 runs of `test_ng_graph.py`, then examined in the frozen process). Closing queues an event for every curve and Param of the project (215,000 there: `NumericCurve`, `BoolCurve`, `NumericParam`...). A short precise timer of Qt runs in a thread of its own, searches that whole queue for a tick of its own with the queue locked, and the main thread never gets the lock. Not the plug-in's doing. A script has to close in one step and open in a later one. **That timer was the test's own** (seen again on 2026-12-18, in the middle of a test, with the main thread waiting in the same place): `QTimer.singleShot(ms, fn)` is a precise timer below two seconds, and so is every timer below 20 ms. `ng_common.later` uses a coarse one, which Windows delivers as a message. The plug-in's own timers are coarse and 60 ms or longer.
- The new-layer menu takes more entries: `button.model.insertEntry(1, <MenuActionEntry>)` on the item named `newLayerButton`.
- QML: `data`, `left`, `top` are taken names in an `Item` ("Cannot override FINAL property"); a `ListView` with a JavaScript array as its model shows no `section` headings.
- `applyClipboardToSelection` is an undo step of its own and ends an open macro: what follows it falls into single steps. Layers kept from an undone paste cannot be added again (their Params are gone). So a paste is two steps, and `Backend._whole_paste` takes the second one when it finds the state between them.

## Keeping the panel fast (tested)

**Looking at the project.** There is no signal for a change, so the panel polls. One look costs about 25 ms for 35 nodes and 18 ms for a graph of 17 nodes with 8 linked folders, in a project of 70 compositions (`probes/probe_ng_cost.py`; it was 82 and 222 ms, then 20 and 17 before the order of the layers, the kinds and the shared modifiers were checked at every look). What that took:

| Call | Time | What is done about it |
|---|---|---|
| A tab's `getDisplayName()`, `getUniqueName()` | 65 us | Not called. The data is found by content (`first_params`), and compositions whose tabs hold nothing of the plug-in are remembered (`_plain`) |
| `param.dataType` | 65 us | Once for each class of modifier (`image_inputs`) |
| `getModifiersList()`, `getGeneratorEffect()` | 65 us | Once for each layer and look: `@looking` keeps the `Parts` of every layer while a method only reads |
| Anything else (`param`, `getValues`, `getLayerByUniqueName`, names of layers and effects) | 0.5 to 15 us | |

How often a folder is used is counted once for the whole project (`ng_folder.survey`), not for each folder node.

**Showing it.** A change of one node in a graph of 60 is on the screen after 17 ms (it was 165): the items of nodes and wires stay (`nodeRows`, `wireRows`), a node that did not change keeps its JavaScript object, and lists inside a node are compared as text. The mouse also keeps the node that it is on.

**Dragging** (13 nodes with 26 modifiers, `probes/probe_ng_drag.py`): a mouse move is drawn after 6 ms, pan 6 ms, a press 31 ms. With 46 nodes, before the modifiers moved onto them, a move took 6 ms too.

- Setting `activeComposition` to a large graph blocks the window for over 3 s the first time, and selecting a layer for 0.3 to 0.6 s afterwards (with the other Autograph 4D panels open). So only a click does it, after the highlight is drawn, and never a drag.
- Wires are `Shape`s inside the scaled `world` item, not a `Canvas`. During a drag only `dragBy` changes, and only selected nodes and their wires read it.
- The backend does not poll while `busy` (mouse down), and polls a large graph less often (`POLL_SHARE`). A look that fails is tried again later.

**Pictures that are used twice at every step** (tested). Wiring makes Autograph look through everything upstream along every path. A Merge that shows the picture before it and a modified copy of that (a glow, say) has two, the next one four, and so on: adding one such step took 0.8 s at the third, 3 s at the fifth, 7 s at the sixth and 40 s at the eighth. The time is in `setLinkedLayer`, `setGeneratorEffect` and `insertModifier`, and undo and redo take longer still. Attaching the Layer Image first and linking it last saves a fifth, which was not worth it. Looking at the graph, changing values and showing the picture stay fast, and eight folders in a row make no difference.

Making a graph from 24 layers with 3 modifiers each takes 2.9 s, nearly all of it inside Autograph (copying the composition, `setLinkedLayer`, adding layers).

## The icon in the Project panel (tested, list and grid)

There is no call for it, and the panel's model refuses another icon (`setData` returns False). In `qml/ProjectBridge.qml` the binding of each row's icon is replaced by one that asks whether the row's item is a graph. A view reuses its rows and the binding goes along, so each row is treated once; `childrenChanged` of the view's `contentItem` reports new rows.

- List: `projectPanelTreeView`; a row has `model.projectItem.uniqueName`. Grid: a class that starts with `DesktopGridView`; a cell only knows its item's display name, so a graph that shares its name with a plain composition keeps the normal icon there.
- `ng_plugin.tick` looks for the views every 5 s and for new graphs every second (about 1 ms), and not while something is dragged.
- The Sources panel of Autograph 4D reads the icon from the model, so it asks `ng_plugin.kinds` instead ("Inside Autograph 4D" above).

## Icons of effects (`ng_icons.py`)

From Autograph's own list of effect plug-ins (roles `displayText` and `iconUrl`), as in `ap_icons.py`. The model is only valid while the helper's `target` is set. Third-party effects are matched by class id, which is the file name of their icon; that also gives their real names (**untested**: the test runs start without third-party plug-ins).

## Dropping footage and compositions (tested with drag events sent by a script)

- A drag from the Project panel has the key `ProjectPanelDragMimeTypeKey` with the items' addresses ([sources-panel.md](sources-panel.md)). `ng_native.dragged_names` compares them with the addresses that QML prints for the items of the panel's model, and never follows one. The items are read through a `DelegateModel`, so the JavaScript engine does not come to own them; this needs a Project panel in the layout.
- A node folder becomes a folder node, linked to the others that show it (`ng_folder.drop`). On a wire it goes into that when it passes a picture on; everything else is laid over the picture there.
- The drop is accepted as a **copy**. As a move, the native panel may take the items out of their folder (**inferred**).
- Files from outside are imported as stills or films, not as image sequences, unless an item reads that file already.

## Known limits

- 3D layers, cameras and lights are left out (the panel says so).
- A folder inside a folder that is used several times does not get the outer folder's pictures (above).
- A group is refused when its nodes take pictures from several nodes outside, or are used outside in several places, and these do not lie on each other in one node.
- A mask moves with the node it is on, as Autograph's own layer masks do by default.
- Adjustment layers: a blur differs in a rim along the picture's border, because the original is cut to the format first.
- An Adjustment with a mask gives each of its modifiers that mask; a modifier without a `mask` is not limited.
- Preserve Underlying Transparency is only kept with the Normal blend mode.
- A new copy of a composition is now and then shown without one of its modifiers, until a value in it is changed or the cache is cleared (Edit menu). The values are right; the cached picture is wrong. **Autograph's own**: a plain `duplicateProjectItems` copy with no graph involved did it too (`probes/probe_ng10.py` with `NG_NEW=1`: 1 of 45 copies; graphs 0 of 90 there, 3 of 17 in other runs). Setting the same value again does not help. So a single odd picture in `test_ng_graph.py` ("edge", "maskmove") is no proof of a fault; repeat the scene with `NG_REPEAT`.

Not tried: image sequences, audio, retimed layers, graphs of more than 46 nodes, third-party effects as nodes, and everything the mouse does by a real hand.

## Trying the panel without Autograph (tested)

`bin\autograph-python.exe` has PySide6, so `Main.qml` runs in a `QQuickView` with a small stand-in for `com.leftangle.UICore`, an image provider for `plugin-res` and a fake backend object; mouse events work as in `test_ng_panel.py`. Useful while the user has Autograph open. The window has to be on the screen (opacity 0.01 will do): off the screen `Shape`s are missing from grabbed pictures.

## Tests

```
tools\test-ng-panel.ps1                              # the panel, by mouse and key events (130 checks)
tools\test-ng-project.ps1                            # icons in the Project panel and the Sources panel, drops from them, from the Outliner and from the Presets panel, the Outliner's double click (64 checks)
tools\test-ng-graph.ps1 -Scenes "plain,tbm,mask"     # conversion, pictures, edits, folders, undo, reopen; in parts
```

**A part needs the scene it builds on in the same run** (tested 2026-12-22: without it the steps break off with `KeyError: 'plain'` and every comparison fails): `dead` and `group` build on `plain`, `save`, `outside`, `several` and `newer` on `folders`. The selections that were run that day: `"plain,tbm,mask,time,adjust"` (20 checks), `"folders"` (74), `"plain,dead"` (24), `"folders,save"` (76), `"folders,outside,several,newer"` (260), `"plain,group"` (167). All passed but the last, which had one odd picture in each of two runs, a different one each time: the reference picture of the `chained` scene in the first (so all 16 comparisons with it failed), `grp_0` in the second; see the last entry of "Known limits".

Each installs the plugin and runs `probes\test_ng_*.py` in a fresh Autograph; `tools\run-all-factory.ps1 -Tests ng-panel,ng-project` runs them with the factory layout, as the other panels' tests are run. `probes\ng_common.py` holds what they share.

Every picture is taken with an empty cache (`cold`). The scene `fuzz` builds random graphs, puts folders into their wires and groups parts of them, and compares the picture each time. They hold masks, Transforms that follow each other, shared modifiers, links made by hand and deleted layers. `$env:NG_FUZZ` says how many and `$env:NG_SEED` where to begin. A run of 30 takes about 15 minutes and up to 20 GB of memory, so do it in parts. `$env:NG_WATCH = "90"` writes where Python is after that many seconds to `probes\out\watch.txt`, for freezes and crashes.

The launchers install the plugin first: Autograph has loaded the installed copy's modules before the script runs, so without that a test sees the old ones.

The results in `probes\out\test_ng_*.txt` hold a line per check, then the verdict (`ALL OK` or `FAILED: ...`; a step that breaks off counts as a failure), then `DONE` once the project is closed; the launchers print the verdict and exit with 1 unless it is `ALL OK`. `-Scenes "mask,time"` (the environment variable `NG_SCENES`) runs only those scenes (`several`, `outside`, `newer`, `group`, `fuzz`, `folders`, `dead` and `save` are the parts after them), `$env:NG_REPEAT` each scene that often. Most runs end with the quit crash described in [autograph-2027.1.md](autograph-2027.1.md).

`probe_ng_cost.py` measures a look at the project, `probe_ng_drag.py` the mouse. `probe_ng1.py` to `probe_ng8.py` are the records of how Autograph was found to behave; they were written against the helpers of the first version (`G._ref` is `ng_wires.ref` now) and do not run as they are. `probe_ng11.py` (moving layers, copying modifiers) and `probe_ng12.py` (what ends sharing) are later and do.
