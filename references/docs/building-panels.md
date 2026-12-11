# Building panels and tree lists in this project

How the three panels of `plugins/autograph_4d` are put together, written so that a fourth
can be added, or a new tree list built, without reading 12,000 lines first. Everything here
is **tested** in Autograph 2027.0.0 unless a line says otherwise: it describes code that the
three end-to-end tests run (`tools\test-panel.ps1`, `test-render-queue.ps1`,
`test-outliner.ps1`).

Read [python-panels.md](python-panels.md) first for the crash rules of `init.py`. This file
does not repeat them; it shows where they are applied.

## Two ways to add a panel

| Way | When | How |
|---|---|---|
| A panel inside `plugins/autograph_4d` | It shares components, icons or backend code with the existing panels (all three so far). | The steps below. |
| A plugin of its own | It has nothing in common with them. | Copy `references/plugins/panel_template` to the root `plugins/<name>` and follow "Making a new panel plugin" in `references/AGENTS.md`. The root `tools/` scripts install from the root `plugins/`. |

One plugin with several panels was chosen because `sys.path` is shared by every start-up
script (module names must be unique across plugins, hence the `ap_` / `rq_` / `ol_` prefixes)
and because QML components can only be shared by relative import inside one folder.

## Adding a panel to `plugins/autograph_4d`, step by step

Use the Outliner as the model for a panel with a list, and the Tool Settings panel
(`tp_backend.py`, 300 lines, no list) for the smallest complete example. Pick a two-letter
prefix (`xx` below).

### 1. Backend: `xx_backend.py`

A `QObject` that QML gets as its `backend` property. `Autograph.CustomPanel` cannot also be a
`QObject`, so the panel class only owns the backend. The skeleton every backend here follows:

```python
import traceback
import Autograph
from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot
from ap_backend import Row, RowModel          # the shared flat row model
from ap_log import log

POLL_MS = 150

class Backend(QObject):
    changed = Signal()
    message = Signal(str)                      # shown by the QML as a short notice

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = RowModel(self)
        self._row_sig = None
        self._active = True
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)   # a bound method, never a lambda
        self._timer.start()

    rows = Property(QObject, lambda self: self._rows, constant=True)

    def _set_active(self, v):
        if bool(v) != self._active:
            self._active = bool(v)
            if self._active:
                self._poll()
    active = Property(bool, lambda self: self._active, _set_active, notify=changed)

    # -- the five methods init.py calls
    def release_handles(self): ...   # project closes: drop every Autograph object, reset the model
    def shutdown(self): ...          # Autograph quits: stop the timer, then release_handles()
    def save_state(self): ...        # -> dict, saved in the workspace (layout: splitters, toggles)
    def load_state(self, data): ...
    def save_project(self): ...      # optional -> dict, saved in the project file
    def load_project(self, data): ...

    def _poll(self):
        if self._active:
            self._guard("poll", self._poll_impl)
```

Rules the three backends keep, each learned from a crash or a hang:

- **Poll, do not subscribe.** A callback handed to Autograph cannot be unregistered and must
  outlive everything it touches. A timer (120 to 200 ms) reads the state instead.
- **A hidden panel does not poll.** QML binds `backend.active` to the root item's `visible`.
- **Skip the poll while the project loads.** `project.loadingSerialization` is also true for
  the rest of the event-loop turn after a paste; return early, do not release handles. Check
  `project.isClosingProject()` too.
- **Wrap every call into Autograph** (`_guard`): an exception leaving a slot is shown nowhere.
  Log with `ap_log.log` (file `%LOCALAPPDATA%\Maxon\Autograph-autograph_4d.log`).
- **Hold no Autograph object across a project close.** `release_handles` empties everything.
- **Undo**: pass `True` as the last argument of setters that take `pushUndoCommand`, and
  group several edits with `project.beginUndoMacro(name)` / `endUndoMacro()`.
- **Slots for the test**: `debugRows()` (returns `[dict(static, state=...)]`) and
  `refreshNow()` (one poll). The tests drive the panel through them.

### 2. QML: `qml/Xx.qml`

```qml
import QtQuick
import QtQuick.Controls
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "xxPanelRoot"                 // the test finds the panel by this
    property QtObject backend: null
    readonly property real u: UICore.Theme.guiScaleFactor   // multiply EVERY pixel size by it
    Binding { target: root.backend; property: "active"; value: root.visible }
    ...
}
```

- Controls and colours: `UICore.Text`, `UICore.TextLineInput`, `UICore.ToolButton`,
  `UICore.Popup`, `UICore.ToolTip`, `UICore.DesktopListView`, `UICore.Theme.*`
  ([qml-uicore-controls.md](qml-uicore-controls.md)). Shared small controls are in
  `qml/components` (`IconBtn`, `NumField`, `Chevron`, `SlotButton`, `KeyButton`,
  `EffectPopup`).
- Icons: Autograph's own as `image://plugin-res/com.leftangle.AppLib/Icons/<path without .svg>`
  (the list is `probes/out/qrc_files.txt`); our own as SVG files in `qml/icons/`, loaded with
  `Qt.resolvedUrl("icons/name.svg")`.
- Give every item a test reads or clicks an `objectName`.
- No lambdas or JS closures handed to Autograph objects. Never call an invokable of an
  Autograph QML object that returns a QObject from JavaScript; reading a property is fine.

### 3. Register it in `init.py`

Copy the Outliner's three blocks:

1. `try: import xx_backend` / `except: xx_backend = None` (a fault in one panel must not take
   the others down).
2. A `XxPanel(_Panel)` class (or `_ProjectPanel` when something belongs to the project): it
   only names its QML file and makes its backend. The base classes do `createMainItem` (QML
   engine fetched there, never at import; a failure shows the red error panel) and the four
   save / load callbacks, which call the backend's `save_state` / `load_state` and
   `save_project` / `load_project` **through `ap_store.pack` / `unpack`: Autograph loses every
   text value it is handed there** (python-panels.md "Persisting panel state"). Never return
   a backend's state to Autograph any other way.
3. A **module-level** factory `_make_xx_panel()` that appends the instance to `_live_panels`,
   and `Autograph.app.registerPanelClass(_make_xx_panel, XX_PANEL_ID, XX_PANEL_LABEL, XX_ICON, True)`.

`_live_panels` is what the two close hooks walk (`release_handles` on project close,
`shutdown` on quit), so a registered panel gets both for free. The panel then appears under
**Panels > \<label\>**. Add an `icon_xx.svg` beside `init.py`.

Keep the plugin ID under `com.wolfnimations.autograph.` (`init.ID_PREFIX`): the timer that
moves the plugin's entries into the "Autograph 4D" sub-menu of the Panels menu
(`_nest_panels_menu`, [sources-panel.md](sources-panel.md)) recognises them by it.

### 4. Test it inside Autograph

Copy `probes/test_outliner.py` to `probes/test_xx.py` and `tools/test-outliner.ps1` to
`tools/test-xx.ps1` (change the script name and the `probes\out\<folder>`). The test:

- builds a scene through the Python API, opens the panel with `menu_entry(PANEL_LABEL, True)`
  (the entry sits in a sub-menu, so it is toggled in the menu's model, not clicked), finds the root
  item by `objectName` and its `backend` property (a real Python object: private attributes
  can be read and replaced, as the preset test does);
- calls slots, reads `debugRows()`, records `check(name, ok, detail)` in `report.json`;
- sends synthetic `QMouseEvent`s to the window for real drags inside the panel
  (`drag()` in `test_outliner.py`); drags between panels cannot be scripted;
- captures PNGs (`project.screenCapturePanel` or `screenCaptureMainWindow`);
- ends with `project.close(False)` and `QCoreApplication.quit()`, or Autograph waits on a
  save prompt forever;
- brings the panel to the front by clicking its tab title when the saved workspace holds it
  behind another tab (a hidden panel does not poll).

Every Autograph object the script creates goes into a module-level list (`K`), including
effects handed to `setGeneratorEffect`: an object collected while Autograph still uses it
crashes. Pass means: exit code 0, no errors, no failed checks, no QML warnings, and the PNGs
looked at.

### 5. Write it down

A status paragraph in the root `CLAUDE.md`, a row in its code map, a findings file
`references/docs/<panel>.md` with a line in `references/AGENTS.md`, and a section in
`documentation/panels-overview.md` (the user's document).

## Using a native panel as an engine

Much of what a panel needs has no Python API but is reachable through the built-in panel that
already does it. Both newer panels depend on one being in the workspace (hidden is fine) and
show a note when it is missing.

| Need | Engine | Where |
|---|---|---|
| Current time, active composition, selection | `project.getLastFocusedTimelinePanel()` (`activeComposition`, `currentTime`, `getSelectedRows` / `setSelectedRows`, `getRow`) | `ol_backend.py`, `ap_backend.py` |
| Duplicate layers | `tl.applyClipboardToSelection(tl.getClipboardFromSelection())` | `ol_backend.dropLayerCopy` |
| The "new layer" menu | the Timeline's QML button `objectName: "newLayerButton"`; its `MenuEntry` objects are read and triggered in QML | `ol_backend._find_add_button`, `Outliner.qml` |
| Drops from the Project panel | the Timeline's QML item `.compositionPanel.isDropAccepted / onDrop / dragExited` | `components/OlDropArea.qml` |
| The Timeline's right-click menus (every layer command, with its state) | `compositionPanel.onClick` with a right button, the tree view borrowed for a size | `components/OlNativeMenu.qml`, [outliner.md](outliner.md) |
| The commands of a parameter's row (Paste (Shared), Unshare, Expose as Composition Parameter...) | the same menu, with the parameter's row selected for the length of the call | `ap_backend._timeline_run`, [attributes-panel.md](attributes-panel.md) "Shared and exposed parameters" |
| Start a render, encoder lists, per-output nodes | the Render Manager's QML objects | `components/RqNativeBridge.qml`, [render-queue.md](render-queue.md) |
| The Project panel's selection | its QML view | `ap_projsel.py` |
| Moving / duplicating project items, their type and size, the import dialogs, commands of its right-click menu | the Project panel's QML item and models | `components/SpNativeBridge.qml`, [sources-panel.md](sources-panel.md) |
| Effect icons | Autograph's QML-side plug-in model | `ap_icons.py` |
| Autograph's own parameter editors for any Param | the Inspector's docks and the project's tree pool | `components/NativeParam.qml`, `ap_native.find_inspector` |
| The viewer's tools and each tool's options | the Viewer's tool buttons and options bar | `ap_native.find_viewer_tools`, `ToolPanel.qml`, [tool-panel.md](tool-panel.md) |

The pattern: Python finds the native QML item by walking `QGuiApplication.topLevelWindows()`
items (`ap_native.window_items`; class names are matched by their start, popups' contents
through `findChildren`), hands it to our QML as a property, and QML reads its properties or calls its methods.
Objects taken this way go stale when the native side rebuilds (see "The mirror goes stale" in
render-queue.md); match by identity (`shiboken6.getCppPointer`) and re-read, never cache by
index.

**Crash rule (tested 2026-12-02): an object that a native function returns to our QML may
be deleted by the QML engine.** A QObject without a parent that comes out of a function call
(not a property read) is owned by JavaScript from then on and is deleted at a garbage
collection once nothing in JavaScript refers to it, while Autograph still uses it. The result
was a crash on quit in some runs only. Either never let such an object become unreferenced,
or set it to C++ ownership from Python (`QQmlEngine.setObjectOwnership`). The Sources bridge
does both; the full story, and which other bridges are still unchecked, is in
sources-panel.md "Who owns an item that a function hands to QML".

## Tree structures

There are **four** kinds of tree in the project. Three are the same technique (a tree
flattened into a list model); the fourth embeds Autograph's own tree view.

### The shared technique: a flattened tree in `RowModel`

`ap_backend.RowModel` is a `QAbstractListModel` with three roles, and `Row` is one entry:

| Role | Row field | Meaning |
|---|---|---|
| `row` | `static` | A dict set once when the row is built: `id`, `kind`, `depth`, labels, flags. Changing it means rebuilding. |
| `st` | `state` | A dict refreshed by the poll: values, selection, names, anything live. |
| `rowHidden` | `hidden` | Filtered or collapsed away (Attributes only; the other two leave hidden rows out). |

A tree is walked depth-first into a flat list and each row carries its `depth`. Nothing in
QML knows about children: the delegate indents by `row.depth`. This is deliberate. A QML
`TreeView` needs a `QAbstractItemModel` with parent indexes, which is far more code and much
harder to keep right while the underlying objects change under a poll.

The refresh loop is the same in all three backends (`_refresh_rows`):

1. Walk the entities into `flat`, a list of tuples.
2. Build a **signature** from what decides the structure (ids, depths, kinds, "last child").
3. Signature changed: build new `Row`s and `model.reset(rows)`. The view rebuilds.
4. Signature equal: recompute each row's `state`; where it differs, `model.touch(i, StateRole)`.
   Only that delegate's `st` bindings update, so a drag or a text edit in progress survives.

Row ids must be stable across rebuilds (selection, drag targets and collapse state refer to
them): keep a `unique name -> uid` dict in the backend, as `ol_backend._uids` does. Collapse
state is kept in the backend by a stable key (a name), never in the delegate, because
delegates are destroyed on every reset.

The delegate:

```qml
UICore.DesktopListView {
    model: root.backend.rows
    delegate: Item {
        id: r
        required property var row      // static
        required property var st       // state
        required property int index
        readonly property real indent: 26 * root.u + row.depth * 18 * root.u
        ...
    }
}
```

### Tree 1: Outliner, a tree that follows the scene (parenting)

`ol_backend._refresh_layers` then `_refresh_rows`. The tree is **derived**: Autograph has no
layer hierarchy, only a `ParentTransform*Modifier` on a layer's `transform` whose `parent`
Param is linked to another layer's transform.

- Entities: `_Layer` (uid, layer, `parent`, `kids`, `depth`, `last`), rebuilt each poll from
  `comp.getLayers()`, wrappers reused by identity.
- Parent: `_parent_layer` reads the modifier's link. Layers are matched **by unique name**,
  because the wrapper a link returns is not always the one the composition lists.
- A second parent source, `_org` (`{comp id: {layer: parent}}`): a tree place that is only
  the Outliner's, for layers without a transform (materials). Saved in the project.
- Loops are broken (a layer in a parent loop is shown flat).
- Sibling order is the panel's own (`_order`, per composition, saved in the project), since
  render order and tree order are different things. The row shows the render number.
- Row kinds: `layer`, and `key` rows below a layer whose key folder is open (ids
  `uid * 1000 + 1 + k`).
- Tree lines: `static.lines` holds, per ancestor level, whether a vertical line continues
  below this row; `static.last` draws the elbow. See `Outliner.qml` near `r.row.lines`.
- Filter: a match keeps its ancestors (`_visible_layers`); collapsed layers hide their
  subtree by skipping rows deeper than the collapsed one.
- Editing the tree: `dropLayer(drag_uid, target_uid, where)` with `where` one of `before`,
  `after`, `into`, `end`. `into` calls `_set_parent`; the others re-order and take the
  target's parent. `_set_parent(layer, parent, keep=True)` rewrites position, rotation and
  scale so the layer stays in place ([outliner.md](outliner.md) "Transform math").
  `dropLayerCopy` is the Ctrl + drag variant.
- Trap: Autograph re-creates old parent links when a parent is switched between 2D and 3D
  (`_drop_ghost_parents`, outliner.md "Parenting has a memory").

A second tree of this kind is the Sources panel (`sp_backend.py`): the project's folders
are real, the order inside a folder is the panel's own (`_order`), and moving an item to
another folder goes through the native Project panel. Its `_refresh_rows` is the shortest
complete example of the shared loop, and its QML (`Sources.qml`) of the Outliner's mouse
rules without the time axis.

### Tree 2: Render Queue, a tree the panel owns (folders)

`rq_backend._sync` then `_refresh_rows`. Here the hierarchy is **partly invented**: Autograph
knows renders, instances and files; folders exist only in the panel.

- Entities: `_Folder` (`items`: entries), `_Comp` (an entry: a native `CompRender`, `outs`),
  `_Out` (a native `CompRenderFile`). `self._root` is the ordered top level (folders and
  entries mixed).
- `_sync` reconciles with the native `RenderManager` every poll: new native renders become
  entries, removed ones disappear, and the native order is rewritten to follow the list.
  Entities are matched to native objects **by identity**, never by index.
- Folders, their order, names and collapse state are saved in the project (`save_project`),
  with entries referred to by position.
- Depth is 0 to 2 (folder, entry, output). `static` also carries `owner` (the parent's uid),
  `folder`, `lastInFolder` and `alt` (stripe), which the drop logic and the drawing need.
- Editing: `moveRows(drag_uid, target_uid, where)` (`before` / `after` / `into` / `end`),
  `moveRowsCopy` for Ctrl + drag. Outputs only move inside their own entry.

### Tree 3: Attributes, trees built from the Param tree

Two models in `ap_backend.py`, both through `_new_row(rows, kind, depth, parent, key, static)`:

- **Properties** (`_build_rows` / `_add_param`): the Param tree of the target, walked through
  `effect.getForms()` and `_children(param)`. Row kinds `section`, `group`, `value`,
  `effect`, `info`, `tabs`. A value's generator and modifiers hang below it as `effect` rows
  with their own Params (`_add_slot_effects`, depth limit `MAX_EFFECT_DEPTH`).
- **Selection Overview** (`_build_tree`, model `treeModel`): not a mirror of the Param tree.
  Per layer: Source, Mask, Transform slots (`_tree_slot`), their modifiers as child rows
  (`_tree_modifiers`, recursive on a modifier's image inputs), then "Other" with every driven
  value (`_driven_params`). Row kinds `tlayer`, `tslot`, `tgroup` ("Other"), `tparam`, `effect`.

Differences from the other two:

- Rows keep a `parent` Row and a stable string `key`; collapse state is `self._collapse[key]`
  and collapsed or filtered rows stay in the model with `hidden = True`
  (`_apply_visibility`), so opening a group needs no rebuild.
- Every row of both models is registered in `_rows_by_id`, so one set of slots (`setValue`,
  `addModifier`, `slotInfo`, `setGenerator`...) serves Properties and tree alike. A control
  embedded in a tree row is backed by `_helper_value_row`, a row that lives in no model.
- With several targets, `row.params` holds one Param per target, found on the others by the
  path recorded on the first (`_resolve`). An edit loops over them inside one undo macro.
- A structural change (generator set, modifier added, dimension mode) sets
  `_rebuild_wanted` through `_structural_edit()`; the next poll rebuilds both models.
- Trap: the modifier list of a multi-dimensional Param must not be read passively
  (`_mod_dims`, attributes-panel.md "Generator and modifier slots").

### Tree 4: Autograph's own tree view, embedded

`qml/components/RqCompParams.qml`:

```qml
import com.leftangle.AppLib.Delegates 1.0 as AppLib_D
AppLib_D.FrontendObjectTreeViewWithoutHeader {
    model: instNode.compositionCustomParamsModel    // a native model, taken from a native node
    project: null
    showOnlyParamValueEditorHint: true
}
```

It gives Autograph's real parameter editors (colour picker, gradients) for free, but only
where a **native model object** can be reached from QML; Python cannot build one. Two
sources are known: a render instance's `compositionCustomParamsModel`, and, for any Param of
the layer the Inspector shows, the project's tree pool (`components/NativeParam.qml`,
attributes-panel.md "Native editors"). It edits one object
(no multi-selection), does not announce a change of its source (reload it through a `Loader`
with a key, as `RenderQueue.qml` `paramsLoader` does), and must sit in a `Loader` so that a
failure stays inside it. The Inspector's own components cannot be reused this way: their
C++ controller types do not convert in PySide (a hard limit, see the root `CLAUDE.md`).

### Drag and drop inside a tree list

Same shape in `Outliner.qml` and `RenderQueue.qml`:

1. A `MouseArea` on the row's handle sets `preventStealing: true`, records the press, and
   starts the drag after a few pixels of movement. Selection changes on **release**, so an
   unselected row can be dragged without changing the selection first.
2. While dragging it maps the mouse into the list and calls the root's `dragMoved(...)`,
   which finds the row with `list.indexAt(x, y + list.contentY)` and `list.itemAtIndex(i)`
   and turns the position inside the row into a zone. Outliner: top sixth `before`, bottom
   sixth `after`, the middle `into`. Render Queue: depends on the row kind; below the last
   entry of a folder the horizontal position decides "inside" or "out of" the folder.
3. Root properties (`dropRow` / `dropTarget` / `dropWhere`) are what delegates bind to for
   the drop line or highlight.
4. On release the root calls one backend slot (`dropLayer`, `moveRows`), with Ctrl held the
   copy variant. The backend validates (no drop into its own subtree, locked rows) and edits.

Drags that leave the panel become a system drag through a `Drag`-attached proxy item
(`dragProxy` in `Outliner.qml`, mime `application/x-ag4d-layers`; in `Sources.qml` with the
Project panel's own mime type and data, so that Autograph's panels take it); what the drag carries is
told to the receiver through `ap_backend.DRAGGED`, because the drag's data is not read.
Drops from native panels are received by a `DropArea` (`OlDropArea.qml`, `SlotButton.qml`,
the Render Queue's project drop). **Not tested**: none of the cross-panel drags has been done
with a real mouse; the format Autograph packs dragged Project items in was never seen.

### Rectangle selection, right-click menus, popups

- Rectangle selection (`Outliner.qml` `marqueeBegin` / `marqueeMove`): whichever `MouseArea`
  got the press on an empty spot keeps reporting the mouse; the root collects the rows the
  rectangle covers and calls `marqueeSelect`.
- Menus: the backend returns entries as a list of dicts (`layerMenu(uid)`,
  `valueMenu(rid)`), QML shows them in a `UICore.Popup`, a click calls one action slot with
  the entry's id (`layerAction`, `menuAction`). Autograph's own context menus are built in
  C++; the Inspector's cannot be opened from a plugin, the Project panel's can, and a single
  command of it can be run (sources-panel.md "The Project panel's right-click menu").
- `components/MenuPopup.qml` is the list popup of the Outliner and the Sources panel
  (dropdown lists, right-click menus, the add-layer list): `MenuPopup { id: listPopup }` and
  `listPopup.show(item, entries, current, done, above)`. Entries are `{id, label, sep, icon,
  sub, depth, off, checked}` (`off`: greyed, cannot be chosen; `checked`: a check mark). An entry with `sub` (a list of entries) shows a triangle and opens a second
  popup next to it, on hover after 200 ms or on a click; to the left when the window has no
  room on the right. The side list is a popup of its own and must not be closed by the first
  one closing: a press inside it is "outside" for the first popup, which closes on that
  press, before the click arrives. The lists are as wide as their longest label, and take the
  panel's font (a popup otherwise inherits the font of the item it hangs on; a toolbar's is
  larger). A popup's delegates do not exist in the same turn it opens; a test clicks an
  entry (`<prefix>Menu_<id>`, `<prefix>Sub_<id>`) one step after opening the menu. The
  Attributes panel and the Render Queue still have list popups of their own.
- A popup shared by several panels takes a `backend` property and calls a fixed set of slots
  on it: `EffectPopup.qml` works with `ap_backend.Backend` and with `ol_backend.Backend`,
  which forwards the calls to a non-polling Attributes backend (`_slot_engine`).

## Checklist for a new tree list

1. Entities in the backend with a stable uid and a stable key for collapse state.
2. One `_refresh_rows` with signature, reset, touch.
3. `static` holds everything the delegate needs to draw structure (`depth`, `kind`, `last`,
   owner ids); `state` everything that changes.
4. Drop logic in the root QML item, one slot `move(drag, target, where)` in the backend.
5. What the tree invents (order, folders, collapse) goes into `save_project`; layout
   (splitter positions) into `save_state`.
6. `debugRows()` and a test that checks the tree as `[(name, depth)]` after every edit.

## Keys

Tested 2026-12-01 (`test_sources.py`, `test_outliner.py`, `test_panel.py`).

- A list handles keys in `Keys.onPressed` of the `ListView`; it gets them when it has active
  focus, which a click gives it (`focusList()` / `forceActiveFocus()`). A rename field takes
  the focus while it is open, so the list's keys do not fire then.
- Autograph has shortcuts on the same keys (Delete, arrows). Qt asks the focused item first
  with a `ShortcutOverride` event: **every list also has `Keys.onShortcutOverride`** and
  accepts exactly the keys it handles (`ownKey(event)` in `Outliner.qml` / `Sources.qml`).
  Without it the shortcut may win and the key never reaches `Keys.onPressed`. **Inferred**
  that Autograph's shortcuts go through Qt's shortcut handling; the tests send the
  `ShortcutOverride` event themselves and check that it comes back accepted, a real keyboard
  was not used.
- Arrow keys of a tree: `keyNav(key, shift)` in the backend returns the row to bring into
  view; QML calls `list.positionViewAtIndex(row, ListView.Contain)` through `Qt.callLater`
  (the model may just have been reset). Accepting the event also stops the `ListView`'s own
  up / down handling.
- Tests: `PySide6.QtTest` is **not available** in Autograph's Python. A `QKeyEvent` sent to
  the window with `QCoreApplication.sendEvent` reaches the focused item, if the window is the
  active one (`win.requestActivate()`, check `win.activeFocusItem()`); the tests fall back to
  calling `keyNav` and say so in `report["keys_real"]`.

## One look for all panels

The panels are one plugin and must look like one. Shared today, as plain colour values at the
top of each panel's QML (there is no common file yet): a chosen tab is
`UICore.Theme.highlightColor` with white text (Attributes, Render Queue, Tool Settings); the
band at the bottom with the filter is `#181818` with a `UICore.TextLineInput`, boxes `#080808`
with border `#2c2c2c` and buttons `#444444` (Attributes, Outliner, Sources); a selected row
is `#183952`; a rectangle selection is `Qt.rgba(0.23, 0.5, 0.85, 0.18)` with a `#3b7fd9`
border. A new panel copies these; when one changes, change it everywhere.

A layer's switches look the same wherever they appear (the Outliner's rows, the layer strips
of the Attributes panel's Selection Overview): `IconBtn` with `icons/ol_blend.svg` for the
list of blend modes, `components/OpacityBox.qml` for the mode's name with the opacity behind
it (it only draws and reports `dragBegin` / `moved(value)` / `dragEnd` / `typeRequested`; the
panel sets the value), `IconBtn` with `Layer/Layer_3D` or `Layer/Layer_2D` (`lit` when 3D), a
1 px line `#0a0a0a`, then eye, solo and lock with `tint: false` (the lock at 0.55 opacity
while open). "SourceOver" is called "Normal" and leads the list in both
(`ol_backend._blend_entries`, `ap_backend._strip_blend_choices`).

## A press and a drag over one kind of switch (2026-12-05)

The user's request: as in After Effects and Cinema 4D, press a switch, keep the button down and
drag over the rows; the same switch of each row passed takes the value the first one got. Built
for the Outliner's visible / solo / lock, the Attributes keyframe button and the Attributes tabs
(top bar and the bar inside an effect).

- **The button acts on the press and only reports the drag.** `IconBtn` has `paint: true` plus
  `paintBegin` / `paintMove(wx, wy)` / `paintEnd` (a MouseArea over the ToolButton takes the left
  button, so `clicked` is no longer emitted for such a button); `KeyButton` has the same three
  signals. Coordinates are the window's (`mapToItem(null, ...)`).
- **The panel finds the rows, by y only.** `Outliner.qml` `flagPaintBegin/Move/End`,
  `Main.qml` `keyPaintBegin/Move/End`: `list.indexAt(contentX + 2, y)` and then every index
  between the last one handled and this one (`itemAtIndex`), so rows skipped by a fast move
  are taken too, and the x of the mouse does not matter (which is what keeps a drag inside one
  kind of switch).
- **The backend remembers the value and holds one undo step open** from the press to the
  release: `ol_backend.flagPaintBegin(uid, flag)` (toggles as a click does, the selection
  included) / `flagPaintOver(uid)` (one layer, only when it differs) / `flagPaintEnd`;
  `ap_backend.keyPaintBegin(rid)` / `keyPaintOver(rid)` / `keyPaintEnd`, on the new
  `_set_key(rid, on)` (None = toggle) that `toggleKey` now also uses. `onCanceled` ends it too.
  [Verified by test] the Outliner's nested undo macro (the toggle's own inside the drag's) does
  no harm.
- **Tabs:** one MouseArea over the whole bar (`tabArea` in `Main.qml`) instead of one per tab;
  it finds the tab with `tabFlow.childAt`, refuses the press elsewhere (so the add button below
  it still gets its click) and handles right click and double click for the tab under it. The
  shown tabs are computed in QML as "the range from the pressed tab to the one under the mouse"
  (plain), or the tabs shown at the press plus / minus that range (Ctrl / Shift), and set with
  `setTabs(ids)` / `setNestedTabs(rid, ids)`.
- **Trap found: a Repeater on `backend.tabs` made every tab anew on each change.** A newly made
  tab sits at 0, 0 until the Flow is polished on the next frame, so `childAt` right after a
  change returned the last tab (seen in the test, where events come without frames between
  them; that run also crashed on quit, once, not seen again in two runs after the fix). The
  Repeater now counts the tabs and each delegate looks its data up, as the tags do.
- Tests: `test_outliner.py` `s_switch_drag` (7 checks), `test_panel.py` `s_paint_keys` and
  `s_paint_tabs` (8 checks), all with synthetic press / move / release.
- Not done: the 2D / 3D switch (a switch of a parented layer is
  staged by `ap_parent`); the eye / solo / lock of the Attributes layer strips; the FX buttons.

## Auto-scroll while dragging (2026-12-05)

`components/AutoScroll.qml` is a Timer: the panel gives it the list, sets `y` (the mouse in the
list's coordinates) on every move and `active` while its drag runs. Inside 26 px of the upper
or lower edge, or past it, the Timer changes `contentY` every 16 ms (0.4 px per px of distance,
1 to 36 px a step) and emits `scrolled`; the panel then works out anew what is under the mouse,
which did not move. Used by the Outliner (layer drag: `dragMoved(scroller.y)`; switch drag),
the Sources panel (item drag) and Attributes (keyframe drag).

Two things had to change for it:

- **The row a drag started on must stay alive.** The MouseArea that holds the mouse belongs to
  a row; scrolled out of the list's cache it would be destroyed and the drag would end without
  a release. While a scroller is `active` the list's `cacheBuffer` is 200000.
- **A switch / keyframe drag tells the backend row indexes, not items**
  (`ol_backend.flagPaintRange(first, last)`, `ap_backend.keyPaintRange`): `itemAtIndex` is null
  for rows that are not made yet, and a drag that scrolls passes many of those.

[Verified by test] with 45 extra layers / compositions: a press held 4 px above the lower edge
scrolls (contentY grows by more than 50 px in 1.5 s), a switch drag reaches rows that were out
of sight, a dragged layer / item lands far down. Not built: scrolling during a rectangle
selection (its corner is kept in view coordinates), and in the Render Queue and Presets lists.

## Title bars with movable columns (2026-12-05)

`components/ColumnBar.qml` is the bar of titles above the Sources list and the Outliner's rows.
It only draws and reports; the panel owns the columns.

- The panel gives it `columns`: `[{id, title, x, width, icon, tip, sortMark, fixedWidth}]` in
  pixels, the same list its rows are laid out by (`Sources.qml` `colLayout`, `Outliner.qml`
  `secLayout`). Signals: `clicked(id)`, `moved(id, to)` (the place among the shown columns),
  `resized(id, width)` (only with `resizable`), `menuRequested(item, x, y)`.
- The titles are a Repeater over a **count**, each looking its column up, so a new order keeps
  the title a drag started on (see "A press and a drag over one kind of switch" for the trap).
- The right-click list is `MenuPopup.showSticky(item, entries, done)`: `done(id)` is called on
  every click and returns the entries as they are now; the popup closes on a press outside.
- **Sources**: `sp_backend` keeps `_cols` = `[title, width]` in order (`columns`, `columnMenu`,
  `toggleColumn`, `moveColumn`, `setColumnWidth`; saved in the workspace). A column is known by
  the title of the native Project panel's model column; all sixteen are offered. A row's state
  has `cells` = {title: text} for the shown ones. **Widths are shares**: the columns always
  fill the panel together (`colScale`), and a resize moves share between a column and its right
  neighbour. A first version with fixed pixel widths put columns out of reach in a narrow
  docked panel (seen in the test: the panel was 340 px wide, the third title at 420).
- **Outliner**: `ol_backend.SECTIONS` lists the parts of a row's tree side (id, title, width,
  hideable, icon); `_sections` is the user's order with a shown flag (`sections`,
  `sectionMenu`, `toggleSection`, `moveSection`; saved in the workspace). `Outliner.qml` has one
  block per id in the row, marked "section: <id>", placed at `root.secKeys.x` and so on; the
  tree has no width of its own and takes what is left. A section with a (min, max) pair as its
  last field can be resized in the bar (`setSectionWidth`, `_sec_widths`, saved as
  "sectionWidths"); today that is Settings, whose opacity box is the section's width minus 58.
  **The edge to drag is the one facing the tree** (`resizeLeft` in `secLayout` for sections right
  of it): the tree pays for the change, so only that edge can follow the mouse. A first version
  always used the right edge; right of the tree that edge does not move, the user: "it doesn't
  respond properly. It should drag with the mouse". The width is capped so the tree keeps 60 px.
  A section missing from a saved layout is put right behind its default predecessor. **To add a part: a line in `SECTIONS`,
  a `sec<Name>` property and a block in the row.** The header is 20 px taller for the bar; the
  ruler and the playhead start below that band.
- Tests: `test_sources.py` `s_columns1..3` (drag a title, right click, two clicks in the open
  list, cells, save / load, resize), `test_outliner.py` `s_sections1..3` (drag Switches to the
  front and click the eye there, hide two parts through the open list, save / load).

## Arrow keys and Enter in menus and popups

Autograph's own menus are driven with the arrow keys and Enter; the plugin's lists do the same
since 2026-12-11.

- **`components/ListKeys.qml`** is the shared piece: a `cursor` index over a list's entries
  (lines, headings and greyed entries are skipped, the ends wrap), `handle(event)` for Up /
  Down / Home / End / Enter, `owns(event)` for `Keys.onShortcutOverride`, and `chosen(entry)`.
  A popup that uses it has `focus: true`, its ListView has `focus: true` and hands key presses
  to `handle`, and its delegates draw the entry at `cursor` like a hovered one. The mouse sets
  the same cursor, so there is one mark, not two.
- **`MenuPopup.qml`** (Outliner, Sources, Presets): Right or Enter on an entry with a list
  beside it goes into that list, Left or Escape comes back. [tested] The side list is a popup
  of its own and **takes the keyboard when it opens**, although it never asks for it: keys
  must be handled in both ListViews (both call `mainPopup.key`), or Enter is lost inside the
  side list.
- **`EffectPopup.qml`**: the search field of each list already moved the mark with Up / Down.
  Left / Right in an EMPTY search field now go to the list beside it (`sideways`); from the
  generator list, Left on "Layer Image" opens the layer list. The applied list (middle click)
  has no text field, so an empty item keeps the keyboard there (`appliedKeys`): Up / Down,
  Enter opens the effect, Delete removes it.
- **The presets popup of the Attributes panel**: `cursor` -1 means the plus (Enter saves a
  preset, the default, drawn with a frame around the plus); Down / Up move it into the
  presets, where Enter applies the marked one. Typing puts it back on the plus.
- **The Properties' values**: `Backend.rowStep(rid, "up" | "down" | "left" | "right")` answers
  which row to select next (and folds / unfolds), `Main.qml` `rowKey` applies it. The list has
  the keyboard after a click on a value's name.

Traps met on the way:

- [tested] `UICore.TextLineInput` is a `TextField` with `Keys.priority: Keys.AfterItem`: a
  `Keys.onReturnPressed` on it never runs, because the field takes Return itself. Use its
  `onAccepted`. Up and Down reach `Keys.onUpPressed` / `onDownPressed` (the field ignores
  them); Left and Right only while the field is empty or the cursor is at that end.
- [tested] A text field reports Enter (`accepted`) only when its window is the ACTIVE one. A
  test instance started with `--no-activate-window` is not, so a script cannot send Enter to a
  text field; the tests call what Enter runs instead and say so. Keys sent to a ListView
  arrive either way.
- [tested] **Do not name a function of a Popup `enter`**: `enter` is the Popup's opening
  transition, the function is silently not what gets called.
