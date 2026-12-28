# Sources panel, project items, and the Panels menu

What building `sp_backend.py` / `qml/Sources.qml` taught. Read it before changing that panel,
or before anything that lists, moves, duplicates or drags project items, or touches the
Panels menu. Evidence labels as in `references/AGENTS.md`; everything is **tested** in
Autograph 2027.0.0 on 2026-12-01 unless a line says otherwise. Test: `tools\test-sources.ps1`.
Probe: `probes/probe_sources.py`, dump `probes/out/sources_dump.txt`.

## What the Python API gives, and what it lacks

| Wanted | Python API | Otherwise |
|---|---|---|
| List the tree | `project.getRootItem()`, `item.getChildren()`, `getParentItem()`, `getDisplayName()`, `getUniqueName()` | |
| What an item is | `item.getMainEffectInstance()`: `None` for a folder, a `Composition`, else an `Effect` (footage: data type Image, a `FileParam` `inputFile`) | type, size, resolution, duration, frame rate, file path as text: the native model's columns |
| Create | `createFolder(parent, True)`, `createComposition(parent, True)`, `createAudioMix(parent, True)`, `importFootage(path, asSequence, parent, True)` | |
| Rename | `item.setDisplayName(name)` (no check for a name that is taken: the panel checks) | |
| Remove | `project.removeItem(item)` | the Project panel's `removeSelectedProjectItems()` asks first when an item is in use |
| **Move to another folder** | **nothing** | `projectPanel.projectItemAcceptsDragDrop(target, source, data, drop)` |
| **Duplicate** | **nothing** | `projectPanel.duplicateSelectedProjectItems()` |
| **Selection** | nothing | the tree's `QItemSelectionModel` |
| Import dialog | nothing | `projectPanel.importMediaAction()`; files by url: `importFilesFromUrls(urls, target, drop)` |
| A layer from an item | `Autograph.Layer2D(projectItem)` (the layer is called "Null": name it) | |

- An item imported through the API is called "Footage", "Footage 2"..., not after its file.
- Autograph keeps **no order** of the items in a folder: its tree is sorted by a column. The
  panel's order is its own (`Backend._order`, saved in the project).

## The native Project panel as the engine

The QML item of class `ProjectPanelContent*` has:

- `projectPanel` (`LA_1_0::ProjectPanel`): the invokables below, and `project`.
- `projectItemTreeModel` (`ProjectItemTreeModel`): every item. `itemFromIndex(index)` and
  `indexFromItem(item, column)`. Roles: `name` (266), `projectItemPluginID` (258),
  `thumbnailSource` (259, an icon url), `projectItem` (257, not convertible in Python).
- `projectItemTreeProxyModel`: the same, filtered and sorted as the tree shows it.
- `projectItemTreeSelectionModel`: the tree's selection, on the proxy.

Sixteen columns; a cell's text is read through the **`name` role**, as the native delegate
does (`display` is empty): Name, Type, File Size, Start TC, End TC, Duration, Resolution,
Framerate, Sample-Rate, Format, Video Codec, Image Bit-Depth, Audio Channels, Audio
Bit-Depth, Audio Codec, File Path. "-" means not applicable; a still has "Still" as duration.

Plug-in IDs: `com.leftangle.AppLib.ProjectItemGroup` (folder), `...CompositionProjectItem`,
`...AVItem` (footage).

A QML-side `ProjectItem` has `displayName`, `uniqueName`, `internalEffect`. Printed in QML it
reads `LA_1_0::AVItem(0x17e2544c210)`: the address is what the drag data is made of.

All of this is done in `qml/components/SpNativeBridge.qml`, an object created **from
Python** with `QQmlComponent` (no QML file of the panel involved): Python sets its `content`,
calls a function with `QMetaObject.invokeMethod` and reads the answer from its `out`
property. Calling `itemFromIndex` and keeping the items in a JS map looked harmless at first
and was not: see "Who owns an item that a function hands to QML" below.

### Moving items

`projectPanel.projectItemAcceptsDragDrop(targetItem, projectPanel, data, false)` asks,
the same with `true` drops, then `onDragEnded()`. `targetItem` is a folder or
`project.rootItem`. Autograph refuses a folder dropped into itself or its own child.

**The drag data** (the mime type `ProjectPanelDragMimeTypeKey`): base64 text of a big-endian
int32 count followed by one big-endian 64-bit address per item. Seen by calling
`beforeTreeStartDrag(pos)`, which encodes the item under `pos` of the native tree, and
confirmed by building the data ourselves (`sp_backend.drag_bytes`) and moving items with it.
`beforeTreeStartDrag` itself is of no use: it depends on where the native tree's rows are.

The same data, set as `Drag.mimeData` with `Drag.source` = the native `projectPanel`, is what
a drag out of the Sources panel carries. **Not tested**: that the Timeline, the viewer or the
Outliner accept it (no drag between panels can be scripted).

After a move the Project panel changes its own selection; the panel pushes its selection
again (`_push_selection`).

### Duplicating

`duplicateSelectedProjectItems()` acts on the native selection, is done when it returns, and
puts the copy ("Main 2") in the same folder. `project.loadingSerialization` is true for the
rest of that turn, so the copies are placed on a later poll (`Backend._pending`,
`_place_copies`: the new items are those whose unique name was not there before).

### Selection, both ways

Pushed with `selectionModel.select(proxy.mapFromSource(model.indexFromItem(item, 0)),
Select | Rows)`; a single plain click also calls `handleClickOnProjectItem(item)`, as the
native tree does. Read back each poll (`selected()`); a selection made in the Project panel is
taken over. The Attributes panel reads the Project panel's selection, so it follows the
Sources panel without knowing it.

### Not tested

`importMediaAction()` and the import entries' dialogs (file dialogs; the test replaces the
call), `removeSelectedProjectItems()` on an item that is in use (it may ask),
`handleDoubleClickOnProjectItem` on footage, and real drags out of and into the panel. `importFilesFromUrls` with one PNG was tested and imported without a dialog; an
image sequence or a format with an import dialog was not.

## Compositions from sources

`Backend.compsFromSelection`: per selected source one composition in the same folder, named
after the source without its extension, with `Layer2D(projectItem)` as its only layer, placed
right behind the source in the panel's order. Size from the "Resolution" column (else the
layer's `Source` bounding box), frame rate from "Framerate", duration from "Duration"
(`HH:MM:SS:FF`); a still keeps the default duration. One undo macro. A selected folder stands
for the sources inside it. **Tested with stills only**; no video file was at hand.

## The Panels menu: a sub-menu for the plugin's panels

`registerPanelClass` only takes a label, and a "/" in it would end up on the panel's tab.
The menu is a tree of `MenuEntry` objects on the QML side: the `model` of the `MenuBarButton`
whose text is "Panels". Entry IDs are the plugin ID plus ".1.0"; panels that can exist more
than once (Inspector, Project, Timeline, Viewer) are sub-menus (`kind` 2), the rest checkable
entries.

- `model.removeAndRetainEntry(entry)` then `sub.insertEntry(i, entry)` moves an entry into a
  `MenuEntry` created with a `Component { UICore.MenuEntry {} }`; `model.insertEntry(i, sub)`
  adds the sub-menu.
- A moved entry still works: `entry.toggle()` opened and closed its panel (`trigger()` does
  nothing on a checkable entry, as with the anchor modes in tool-panel.md).
- Done by `init.py` `_nest_panels_menu` on a `QTimer` (never at import: the QML engine must
  not be touched then, and the menu is filled later). The Panels button is recognised by
  holding Autograph's own Project panel entry, not by its text. The timer keeps running
  slowly in case the menu is rebuilt (**inferred** that it can be; not seen).
- Entries are recognised by the ID prefix `com.wolfnimations.autograph.` (`init.ID_PREFIX`):
  a new panel only has to keep that prefix.
- **Consequence for tests**: a panel's entry is no longer found by clicking through the
  menu. Every test opens its panel with `menu_entry(label, True)`, which finds the entry in
  the model, sub-menus included, and toggles it.
- **A second level works the same way** (**tested** 2026-12-27, 2027.1.0): in the plus edition
  with replace mode on, the four panels that Autograph's own panels show already are moved on
  into "Replacement Panels" inside the sub-menu (`tuck` in the helper; the ids come from
  `_menu["tucked"]`, filled where the panels are registered). A sub-menu made this way has no
  icon; it gets the arrow at the right like Autograph's own.
- **So does a menu made by `registerMenuItem`** (**tested**, same date): the plugin's own menu
  in the menu bar ("4D", plus edition only) is a `MenuBarButton` whose `model` holds
  `MenuActionEntry` objects with their text as `entryID`. `registerMenuItem` cannot make a
  sub-menu there (python-panels.md), so the entries that flip one kind of replaced panel are
  registered flat and moved into a `MenuEntry` "Toggle Panels" by the same timer (`group`,
  `_group_own_menu`). A moved entry still runs its Python function: `entry.trigger()` from the
  sub-menu flipped the panels, and a second time flipped them back (the release test's
  `plus_flip_entry_works`).
- **Seen in captures, opened by synthetic clicks** (2026-12-27): both sub-menus open beside
  their entry like Autograph's own. Not tried with a real mouse.

## Arrow keys (2026-12-01)

`Backend.keyNav(key, shift)`, tested by `test_sources.py` with key events sent to the window.
Up / down walk the visible rows from the last selected item through `select()` (so the
Project panel's selection follows, including its "clicked" item for a single one). Right
opens the selected folders, or goes to the first item inside when they are open; left closes
them, or goes to the folder the item is in. With a filter every folder is shown open and
right / left only move.

## Who owns an item that a function hands to QML (2026-12-02, **tested**)

`treeModel.itemFromIndex(index)` is a function call (a `Q_INVOKABLE`). Qt's rule: a QObject
that a function returns to JavaScript, and that has no QObject parent, becomes the JavaScript
engine's to delete when no JavaScript value refers to it any more. Project items have no
parent. `QQmlEngine.objectOwnership(item)` said `JavaScriptOwnership` for every item the bridge
had scanned.

Consequence: an item that leaves the bridge's `found` map while Autograph still holds it (a
removed item is kept for undo) is deleted at the next garbage collection of the QML engine.
Autograph then crashed **on quit** with `0xC0000374` (heap corruption) or `0xC0000005`, and
only in some runs, because a short session may never collect. Found because the longer
Sources test crashed at random; pinned down by repeating single calls inside one run (120
forced refreshes, or 120 row-model resets, each made the crash certain; neither touches the
item, both make garbage).

The fix, all three parts needed:

1. `SpNativeBridge.scan()` is the only caller of `itemFromIndex` and keeps every item in `found`.
2. Right after every scan Python sets each new item to C++ ownership
   (`sp_backend.Backend._pin`: the bridge's `pick(u)` puts the item into a property, Python
   reads it as a `QObject` and calls `QQmlEngine.setObjectOwnership(obj, CppOwnership)`).
   Explicit ownership is kept whatever QML does with the object later. Every scan goes
   through `Backend._scan()`; do not call the bridge's `scan` directly.
3. `selected()` no longer asks for the item: `scan()` records `"<internalId>:<row>"` of each
   item's model index, and `selected()` looks the selected rows up there.

`probes/test_sources.py` `s_ownership` checks that every item is `CppOwnership` and then
forces 80 refreshes; a regression shows as a "crashed" Exit line.

**The same rule applies to every native function that returns an object to our QML**, not
only here. Property reads and model roles through a delegate do not change ownership; function
calls do. Not yet checked: `NativeParam.qml` (`getChildNodeByPathElement`,
`getChildParamNode`, `getOrCreateFormGroupParamQAIM`) and `RqNativeBridge.qml`. To check one:
get the object into Python (a property of a helper object) and print
`QQmlEngine.objectOwnership(obj)` and `obj.parent()`; `JavaScriptOwnership` without a parent
needs pinning.

## The kinds of import (2026-12-02)

The Project panel's "Import Files" button (QML `objectName: "importButton"`, a
`UICore.MenuButton`) has a `model` whose `entries` are `MenuActionEntry` objects: `entryID`,
`text` (translated), `icon.source`, `trigger()`. **Tested** (listing): `importImageVideo`
"Import Still Image/Video/Audio", `importImageSequence` "Import Image Sequence",
`import3DAssets`, `connectTable` "Import Tables", `importFonts`, `importSubProject`. Each calls
`projectPanel.project.askUserToImportAssets(AppLib.Project.<Kind>)`, a file dialog.
`SpNativeBridge.importEntries()` lists them, `importAs(id)` triggers one; the backend runs it
on the next event-loop turn (`Backend.importAs`), after our menu has closed. **Not tested**: the
dialogs (a test cannot answer them; it sets `Backend._import_hook`).

## The Project panel's right-click menu can be used (2026-12-02, **tested**)

It is built in C++, but `projectPanel.handleRightPress(view, projectItem, rowItem)` is
invokable and shows it as a QML `UICore.Menu` with `objectName: "contextMenu"` (inside a
`ContextMenuPopup`; the menu item has `popup`), whose `model.entries` are the same kind of
entry objects (sub-menus have `entries` of their own).

- With `rowItem` null the menu is short: Rename, Copy, Cut, Duplicate, Paste, Remove,
  Import Files. **With any item as `rowItem`** (the panel's content item is enough, the
  Project panel may be a hidden tab) it is complete: also `seeInViewer` "Show in..." with one
  entry per viewer view, `revealExplorer`, `createComp` "Create Composition from Footage",
  `createCompFromEXR` "Create Composition from EXR passes".
- `createCompFromEXR` is offered for every EXR, also one with a single pass.
- The entries exist as soon as `handleRightPress` returns. `SpNativeBridge.contextAction(u,
  id)` opens the menu, triggers the entry and closes the popup in one call; in the test no
  menu was left open. Whether it can be seen for a frame is not known.
- The command acts on the item given (the bridge also makes it the native selection first).

## EXR passes (2026-12-02, **tested** with hand-written files and the Freeway demo sequence)

- A footage item's effect has a ChoiceParam `outputPart`. Its menu lists the passes: the
  layers of a multi-layer file ("diffuse.R" channel naming; the unnamed RGBA layer is
  `color`) and the parts of a multi-part file. A plain EXR has one entry.
  `Backend._passes` reads it for `.exr` files only. Keep the Param and the menu referenced
  while reading the entries (attributes-panel.md has the same rule).
- **Every layer has a reader of its own**: `Layer2D(projectItem)` gets a source generator
  that is a separate Effect with the same Params as the item's (`getProjectItem()` gives the
  item). Setting `outputPart` on a layer's generator changes only that layer; seen in the
  viewer with three layers of one file showing three passes. No extra project items needed.
- Autograph's command makes a composition named after the file (a sequence: "shot.####",
  which the panel tidies to "shot"), sized like the file, with one layer per pass named
  `<pass>.<channels>` ("Beauty.rgba", "Depth.v", "Vectors.xyzw"), first pass at the bottom.
  `Backend.compFromPasses` runs it and waits for the composition on later polls
  (`_pending_passes`, `_passes_arrived`); without the Project panel, or when the entry is
  missing, it builds the composition itself (`_native_passes = False` forces that; the test
  runs both).

## Image sequences through the API (2026-12-02, **tested**)

`project.importFootage(firstFrame, True)` made a **still** in every try (PNG and EXR; the
"Duration" column says "Still"), and a path with `####` or `%04d` returned None. Setting the
reader's `inputFile` to the path with one `#` per digit afterwards makes it a sequence
(3 frames: Start TC 00:00:00:01, Duration 00:00:00:03 at 30 fps). The Resolution column may
hold a name ("HD") instead of numbers; `Backend._specs` then uses the layer's bounding box.

## One composition from the selection; render entries (2026-12-02, **tested**)

- `Backend.compFromSelection`: `Layer2D(projectItem)` works for a composition's item as for
  footage. `comp.addLayer` puts the new layer on top (`getLayers()` is bottom to top), so
  the items are added in reverse selection order. `Backend._sel` is in selection order
  (Ctrl-clicks append; a Shift range and a rectangle are in row order).
- `Backend.addToRenderQueue`: `project.getRenderManager().createRenderForComposition(comp)`
  then `insertRender(render)`, as the Render Queue panel does; the Render Queue picks the
  entries up on its next poll. The returned objects are kept in `Backend._keep` until the
  project closes.
- `Backend._behind` (a new item's place right behind another): the saved order of a folder
  does not list items that arrived after it was saved; they are appended as the rows show them.

## Buttons that take the selection (2026-12-05, **tested** by script)

- `newComposition`: with more than one selected non-folder item it calls `_comp_from(_rows_in_order())`,
  the worker of `compFromSelection` with the items sorted by their row (`_flat`), not by the order
  of selection. The right-click "Composition from Selection" still uses the order of selection.
- `newFolder`: with more than one selected item it calls `folderFromSelection`: `createFolder` in
  the first item's folder, the folder put at that item's place in `_order`, a forced refresh (the
  bridge must know the folder), then `_place(items, folder)`, which moves through the Project
  panel (`moveTo`). So it needs the native Project panel like every move between folders. Both
  calls sit in one `beginUndoMacro`; **whether the native move joins that undo step was not tried**.
- The menu's "New Composition" / "New Folder" (`itemAction` `newComp` / `newFolder`) always make
  an empty one; only the toolbar buttons and "Add to New Folder" (`toFolder`) take the selection.
- `compsFromSelection` takes compositions too (a folder still stands for its sources only). A
  composition's duration comes from `_specs` (the API); a source's from the Project panel's column.
- Test trap: a step that looks rows up by name must first clear the filters and `expandAll`
  (`s_multi`); an earlier step leaves the list filtered.

## A drag selects nothing; who reads the drag (2026-12-03)

Until this day `externalDrag` (a drag leaving the panel) made the dragged item the selection,
here and in the Project panel, because the Render Queue read the selection instead of the
drag's data. That made the Attributes panel switch to the dragged item (it follows whichever
selection changed last), so the layer whose source input the drag was meant for vanished from
it. Now `externalDrag` does nothing, as in the Outliner (an item is selected when a click on
it is over), and every receiver reads the data:
`sp_backend.items_for_drag(project, text, selection=None)` gives the project items of a
Project panel drag: by the addresses in the data when a Sources backend is alive
(`names_for_drag`), else `selection()` (the Project panel's selection, for a drag from the
native panel without a Sources panel). Used by `ol_backend._dragged_items`,
`ap_backend._dragged_items` and `rq_backend.addProjectDrop` (which keeps its old guess as a
second try). **Tested**: `externalDrag` leaves both selections alone, `items_for_drag` gives
the item back (`test_sources.py`). **Not tested**: a real drag.

## Stills into image sequences (2026-12-08, **tested**)

The user: "There needs to be a way to import multiple image sequences more easily ... a right
click option to convert an image to an image sequence (when possible)", "Also have it work on
multi select". It rests on the finding above ("Image sequences through the API"): a reader
whose `inputFile` gets one `#` per digit of the frame number becomes a sequence, in place.

- `Backend._sequence_plan()` decides what qualifies: a source whose `inputFile` has an image
  extension (`SEQUENCE_EXTENSIONS`) and no `#`, whose file name ends in digits before the
  extension (`_FRAME_NUMBER`: the last run of digits), and whose folder holds at least one more
  file of the same length with the same head and tail and digits in that place. The folder is
  listed once per menu.
- It takes the selection and the items inside selected folders. Of several stills of one
  sequence it takes the first; a still whose pattern another project item already reads is left
  out (otherwise a second go on the same selection turned frame 2 into a copy of the sequence:
  seen in the test before this rule).
- `toImageSequences()` sets `inputFile` with undo, in one macro. Layers that use the item keep
  using it: it is the same project item. The item's name follows only when it was the file's
  name (with or without extension), because Autograph names an imported sequence
  "shot.####.png" and a name the user gave should stay.
- After the change the panel's row shows the duration (3 frames at 24 fps: "00:00:00:03") where
  it said "Still" (`sequence_named_and_read` in `test_sources.py`).
- Not handled: frame numbers without padding (1, 2, ... 10: the files differ in length), a
  number that is not the last thing before the extension (`shot_0001_final.png`), videos.
- Not tried: a real right click, undo, an item imported through Autograph's own dialog (the
  test imports with `importFootage`, which names the item "Footage"), very large folders.

## The preview: the Project panel's thumbnails in another panel (2026-12-15, Autograph 2027.1, **tested**)

`components/SpPreview.qml`, `SpNativeBridge.thumb`, `Backend._refresh_preview`.

- **The thumbnail is a QML type a plugin can use**: `AppHelper_T.ImageUIItem`
  (`com.leftangle.AppHelper.Templates`), what `ProjectPanelGridCell.qml` draws. It needs
  `project` and `source`, plus `inputColorSpace`, `ocioDisplayName`, `ocioViewName`,
  `colorCorrectionEnabled` for right colours. It renders by itself and scrubs under the mouse
  (`timeScrubbingEnabled`).
- **`source`** is a file path (footage; a sequence with its `####`) or, for a composition, an opaque
  value (`ImageUIItemSourceFunctor`) that only the **grid** model gives
  (`content.projectItemGridModel`, role `thumbnailSource`). The tree model has a role of that name
  too, but there it is the icon. Keep the value in a `property var`.
- **The grid model lists only the folder the Project panel is in.** `projectPanel.currentItem` is
  read-only, a grid model of one's own cannot be made ("Internal type"). What works:
  `projectPanel.goTo(folder)`, read, `goBack()`, all in one call; the model is filled at once and
  the Project panel's selection stays. Side effect: its Forward button becomes active. The panel
  does this only for a composition in a folder the Project panel is not in; footage takes its path.
- The tree model does have `thumbnailProvider` (`AppLib.ProjectItemGridModel.GraphRender` = there
  is a picture) and the colour roles for every item.
- **It fits its picture only when its size changes**, and a first render comes out cropped. So
  after `imageRendered` the height goes one pixel down and back.
- **Redrawing**: `effect.mustRefreshViews` (the item's `internalEffect`), then `refreshImage()`.
  Autograph sends that signal only for a composition that is open in a view; one changed by a
  script alone keeps its old picture until it is selected again.
- The Resolution column names usual sizes ("HD"), so a composition's size is read from
  `getFormat()`.
- The bridge drops the source when the project closes (`noThumb`), since it refers to a
  composition of that project.
- Not tried: films, sound files, missing files, a real mouse (scrubbing, the wheel over the
  details), a Project panel visible beside it while a nested composition is selected.

## Node graphs in the list (2026-12-22, Autograph 2027.1, **tested**)

A node graph is a composition, and the Project panel's model gives it the composition icon
(that model takes no other: `setData` returns False). So the panel asks the plugin's Node Graph
which compositions are its own: `ng_plugin.kinds(project)` gives `{unique name: "graph" |
"folder" | "feed"}` (a graph, the inside of a node folder, a composition that brings pictures
into a folder), read from the project at most once a second. `Backend._icon_of(it)` shows the
Node Graph's icon for those, in the row and in the preview; everything else keeps the model's.
The Type column still says "Composition", and so does the type filter.

A double click on a graph or a node folder (`openItem`) calls `ng_plugin.open_graph` and leaves
the Timeline alone; it falls back to opening the composition when there is no Node Graph panel
(Autograph 2027.0). A drag out of the panel onto a graph needed nothing new: the graph reads the
drag's data with `names_for_drag`. More in [node-graph.md](node-graph.md) "Inside Autograph 4D".

## The order belongs to one project (2026-12-23, Autograph 2027.1, **tested**)

The panel's own order of the items and its open folders are kept by the items' unique names
(`_order`, `_expanded`). **Unique names repeat between projects**: the first compositions of
any project are `Composition`, `Composition_2`, `Composition_3`. `Project.close()` (File > New)
resets the same project object, and `load_project(None)`, which a project without data gives,
changes nothing. So the order of the closed project stayed and was applied to the new project's
items of the same names: three new compositions came out in the old project's order, and that
order was saved with the new project (**observed** in replace mode, `probes/probe_newproject.py`;
the panel of the plugin's own keeps its order the same way). `Backend.forget_project()` drops
both; `init.py` calls it from `onProjectClosed`, which comes after the close (and after a save
that the close asked for), not from `release_handles()`, which the poll also calls when it
finds no project. A backend that keeps something by unique name across a project's close needs
the same. Tested in replace mode by `test_takeover.py` (`s_new1` to `s_new7`: the order is
dropped, the new project has its own, the old project's stored data stays and comes back when
it is opened again). More in [takeover.md](takeover.md) "A project is closed, a new one begins".
