# Replacing Autograph's own panels ("replace mode")

How `plugins/autograph_4d` makes Autograph's own Timeline, Inspector, Project panel and Render
Manager show the plugin's panels, what else was tried to get there, and what a plugin can and
cannot do to a native panel. Everything marked **tested** was run inside Autograph 2027.1.0 on
Windows 11 on 2026-12-20 / 22 (Python 3.14, PySide6 6.11, Qt 6.11); the evidence labels are those
of [AGENTS.md](../AGENTS.md).

Code: `plugins/autograph_4d/ap_takeover.py` (the hub), `qml/takeover/Host.qml` (the item put
into a native panel), the hooks at the end of `init.py`. Test: `tools\test-takeover.ps1`
(`probes/test_takeover.py`, 54 checks). The Viewer is not covered but rearranged:
`vw_backend.py`, `qml/takeover/ViewerHost.qml`, `tools\test-viewer.ps1`
(`probes/test_viewer.py`, 63 checks), section "The viewer layout" below.

## What a plugin can do to a native panel

| Route | Result | Label |
|---|---|---|
| Register a Python panel under a native panel's plugin ID (`registerPanelClass(f, "com.leftangle.AppLib.CompositionPanel", ...)`) | Refused: `ValueError: Another Panel class with pluginID ... is already registered` | tested |
| Put an item of the plugin's own into the native panel's content item | Works; this is what replace mode uses | tested |
| Give a native panel's own controls another visual parent (an item of the plugin's), fold its bars, add a bar to its layout | Works, and the controls keep working; this is what the viewer layout uses | tested |
| Change the QML file a native panel is built from while it loads (a `QQmlAbstractUrlInterceptor` on the engine) | Works, and hangs Autograph when written in Python: see "The URL interceptor" | tested |
| Replace the native content file with a different root (a wrapper, or any other item) through the same interceptor | Autograph crashed (0xC0000005) right after the redirect, twice out of two | tested |
| A web panel bundle (`manifest.json`, HTML / JS) | A new panel only, cannot take a native ID; not loaded from disk in the 2027.1.0 release | observed / tested, see the last section |

The plugin IDs of the native panels, as the workspace files spell them: `com.leftangle.AppLib.`
+ `CompositionPanel` (Timeline), `PropertiesPanel` (Inspector), `ProjectPanel`, `ExportPanel`
(Render Manager), `ViewerPanel`, `StudioPanel` (**observed**).

## Two editions of one plugin (tested 2026-12-27, Autograph 2027.1.0)

Replace mode is not for everyone who wants the panels, so a release is built twice from the
same source (`tools/build_release.py`): the **standard** edition without it, the **plus**
edition with it. How that is kept simple:

- **One switch, in one file.** `ap_build.py` holds `EDITION`, `VERSION` and `COMMIT`; the build
  writes it anew for each edition. `init.py` imports `ap_takeover` only behind
  `if ap_build.REPLACE_MODE:`; everything else in `init.py` already asked `ap_takeover is not
  None` (the menu entries, the hooks), and no other module imports it (`ap_backend` looks it up
  in `sys.modules`). The source tree is the plus edition.
- **The standard edition does not hold the code.** Its zip leaves out `ap_takeover.py` and
  `qml/takeover/`. So that this cannot break it unnoticed, the build refuses when a Python file
  imports the module outside that `if`, or when a QML file names the folder in a quoted text
  (an import, a Loader's source). [tested: both planted, both caught]
- **Same folder, same files.** Both zips hold one folder `autograph_4d`: the panel ids, the
  module names and the names of the settings and preset files follow the folder, so two
  folders could not be installed side by side anyway, and with one name the user's presets
  stay when the edition is changed.
- **On by default where it exists.** With the plus edition installed and no settings file,
  replace mode is on (`ap_takeover.ON_BY_DEFAULT`); the menu entry "Replace Autograph's Panels
  (from the next start)" then has its check mark set. Before the editions it was off until
  switched on. (The check mark: an entry made by `registerMenuItem` can be made checkable from
  QML, `entry.checkable = true`; a click then gives `toggled` and no longer runs the Python
  function it was registered with, so `init.py` connects to `toggled` and calls a slot of a
  small QObject of its own. **tested** 2026-12-27)
- **The menu in the menu bar is the plus edition's** (the user's rule, 2026-12-27: "The menu
  item is only for the plus version"). It is called "4D" and holds "New Node Graph Layer...",
  the replace-mode switch and the sub-menu "Toggle Panels" with one entry per replaced kind.
  The standard edition registers no menu item at all (`init.py` asks `ap_build.PLUS` for the
  one entry that is not replace mode's). While replace mode is on, the four panels it shows
  sit one level deeper in the Panels menu: Panels > Autograph 4D > Replacement Panels.
  [tested: `standard_adds_no_menu`, `plus_flips_are_a_sub_menu`,
  `plus_tucks_the_replaced_panels` in the release test]
- **Testing a build, not the source.** `tools/install-plugin.ps1` installs the folder that
  `AG4D_PLUGIN_SOURCE` names, so every test launcher runs on a built edition unchanged.
  `tools/test-release.ps1` does that for a short test of its own (`probes/test_release.py`:
  the edition's name and version, the panels in the menu, a panel opened, and replace mode
  absent or present). For the plus edition it sets `AG4D_TAKEOVER=default`: the hub behaves
  as for a user (on without a settings file) but keeps its files in `AG4D_TAKEOVER_DIR`.
  [tested: 28 checks; the Sources and Attributes tests on the standard build, the replace-mode
  test on the plus build]

## How replace mode works

Each native panel builds its content from one QML file inside Autograph's resources, and the
root item of that content is found in the main window by its QML type name (**tested**):

| Panel | Content file under `qrc:/com/leftangle/AppLib/QtResources/qml/` | Type name starts with |
|---|---|---|
| Timeline | `CompositionPanelContent.qml` | `CompositionPanelContent` |
| Inspector | `PropertiesPanel/PropertiesPanelContent.qml` | `PropertiesPanelContent` |
| Project panel | `ProjectPanel/ProjectPanelContent.qml` | `ProjectPanelContent` |
| Render Manager | `ExportPanel/ExportPanelContent.qml` | `ExportPanelContent` |

1. `ap_takeover.Hub._scan` runs on a timer (every 100 ms for the first 15 s after the window
   exists, then every second). A small QML helper walks the window's items and tells the hub
   each content item of the four kinds that has no host among its children; for each, the hub
   creates `Host.qml` with `QQmlComponent.createWithInitialProperties` and makes the content
   item both its visual parent (`setParentItem`) and its QObject parent (`setParent`, so the
   host dies with the panel). **The walk is in QML because the same walk in Python cost 129 ms**
   for the 8,569 items of the factory layout (PySide makes a wrapper per item); the QML one
   does not look inside a native panel, where most of those items are (**tested**; its cost is
   the takeover test's `scan_ms`).
2. `Host.qml` fills its parent with a high `z`. It asks the hub for the backend of its kind
   (`attach`) and loads the plugin's panel QML over an opaque rectangle that also swallows
   hover, clicks and the wheel. The native panel is untouched below it.
3. A **"4D" button in the panel's tab bar** flips that one panel between the plugin's view (on)
   and Autograph's own (off); the entries of "Toggle Panels" in the plugin's menu-bar menu "4D"
   flip every panel of a kind (`setClassic`; how that sub-menu is made is in sources-panel.md
   "The Panels menu"). In Autograph's view the host is transparent to the mouse and the
   plugin's panel is hidden, which pauses its polling where the panel binds `backend.active` to
   its visibility. The button is `takeover/TabToggle.qml`, put into the row at the right end of
   the tab bar (`WorkspacePanelTabViewTabBarRightArea`, a `RowLayout`: a child given to it takes
   part in the layout, and `stackBefore` its first child puts it left of the sandwich button;
   **tested**). The tab bar belongs to a group of panels, so the button looks at the panel in
   front (`tabView.currentTabContent`) and shows only when that one has a host with a backend.
   A host hides its own corner switch (the first version of the control) while its tab bar has
   the button.
4. **Every native panel gets a host and a backend of its own** (there can be several
   Timelines, Inspectors and Project panels; the Render Manager cannot be opened twice). The
   backend is told which native panel it sits in before anything is loaded into it
   (`bind_native(item, label_of)`): the Outliner then works through that Timeline, Attributes
   takes Autograph's own editors from that Inspector, Sources drives that Project panel. The
   first living panel of a kind is its main one: only its state goes to the files.
5. The hub's second timer (2 s) notices a host whose wrapper has gone (the native panel was
   closed) and shuts that backend down.
   It is done on a timer and not from the dying item: at quit, QML items are destroyed after
   Python has shut down, so a call into Python from `Component.onDestruction` would crash.

Why this is safe to leave on: the native panel's own items, models and controllers are never
changed, hidden or re-parented by it. The plugin's panels need those native panels as their
engines anyway (see building-panels.md "Using a native panel as an engine"), and in replace mode
the engine is always there, in the same panel.

**Tested**: with replace mode on, the complete tests of the four panels were run against the
hosted panels and pass (Attributes 241 checks, Outliner 222, Sources 101, Render Queue 136; the
tests pick the hosted panel when `AG4D_TAKEOVER=1`), plus the takeover test itself: hosts made
in all four panels of the factory layout, the panels working on a scene, flipping by the hub and
by a (synthetic) click on the "4D" button in the tab bar, a second Timeline with a host and an
Outliner of its own, the Timeline's graph button switching the hosted Outliner, a native panel
closed and opened again, state written.

### Traps met on the way (each cost a run or more)

- **A PySide wrapper of a child ends with its parent's wrapper.** After `host.setParent(native)`
  the Python wrapper of `host` became invalid ("was closed" in the log) a second later, although
  both items lived on: the wrapper of `native` was a temporary from the window walk, and when
  Python collected it, Shiboken ended the wrappers of its children. Keep the parent's wrapper
  referenced for as long as the child's is used (`Hub._hosts` holds pairs). **tested**
- **A wrapper handed to a slot as an argument is no reference to keep.** `attach(kind, host)` is
  called from the host's `Component.onCompleted`, before `createWithInitialProperties` has
  returned; the hub stores the wrapper that call returns, not the argument. **tested**
- **A copy of a QML file must keep the file's base name.** A QML type is named after its file
  (`PropertiesPanelContent_QMLTYPE_283`), and this plugin finds Autograph's items by those names.
  A patched copy saved as `PropertiesPanel_PropertiesPanelContent.qml` made every finder miss.
  **tested** (only matters for the interceptor route below)
- **A `TapHandler` over Autograph's view loses its tap.** The first version of the corner switch
  worked over the plugin's panel and not over the native one: an item below takes the press and
  the tap handler gives up. A `MouseArea` gets it. **tested** (synthetic clicks)
- **A native panel that can be open several times has a sub-menu in the Panels menu**
  ("Project" > "New Project Panel"); its entry has no `trigger()` or `toggle()` of its own.
  A tab is closed as its close button does it: the tab view's `workspace.closePanel(panel)`,
  with the `panel` of the `Panel` item the content sits in (`closeAbove` in the takeover test;
  it is not always obeyed, see "Not done, not tried"). The `closeRequested()` signal of the
  `WorkspacePanelTabButton` whose `text` is the panel's label leads there too. **tested**

### Which Python panel belongs to a native QML panel (tested 2026-12-22, 2027.1.0)

`Project.getPanels()` gives Python objects (`TimelinePanel`, `ViewerPanel`, plain `Panel`), the
window holds QML items; nothing links the two by reference. They are matched by name: **a
Python panel's `displayName` is the `label` of the native panel object**, which QML reaches from
a content item as `content.parent.panel.label` (the content's parent is the `Panel` item of the
tab). Seen with two of each: "Timeline" / "Timeline 1", "Inspector" / "Inspector 1", "Project" /
"Project 1"; Autograph keeps labels unique, and the user can rename a tab, so the label is read
again whenever the panel object is looked up. The Panels menu shows which panels can be open
more than once: their entry is a sub-menu with "New ... Panel" (`new-com.leftangle.AppLib.CompositionPanel.1.0`),
the Render Manager's is a plain toggle.

### A value Attributes cannot edit

An info row ("Edit in the Inspector", or one drawn by Autograph's own editor) has an
**Inspector** button (`ap_backend.editInInspector`): it selects the value's row in the Timeline
(`getRow`, `revealItem`, `setSelectedRows`), which makes Autograph's Inspector show it, and in
replace mode flips the panel it sits in to Autograph's own view (`Hub.show_classic`). **Tested**
by script: one row selected in the Timeline, the Inspector showing its own view.

## State of a hosted panel

A hosted panel is not an `Autograph.CustomPanel`, so Autograph never calls `saveInWorkspace` /
`saveInProject` for it. The hub does both itself, into two JSON files of the plugin's own in
`%LOCALAPPDATA%\Maxon`:

- `Autograph-autograph_4d-takeover.json`: whether replace mode is on, per kind whether it is
  replaced and which view it shows, and each hosted panel's `save_state()` (what would go into
  the workspace). One state per kind for all layouts, not one per workspace.
- `Autograph-autograph_4d-takeover-projects.json`: each hosted panel's `save_project()` per
  project **file path** (the newest 300). Written when it changes and the project has a file;
  loaded when a project is opened (`onProjectLoaded`) and when a host attaches.

Consequences, all **inferred** from the design and not from a test: a project copied to another
machine arrives without that data (the Outliner's tree places of layers without a real parent,
the Render Queue's folders, the Sources panel's order); data is written when it changes, also if
the project itself is then closed without saving; a project moved or renamed outside Autograph
loses its entry. Putting this data into the project file needs a panel of the plugin's own in
the workspace, or an API for project metadata, which Autograph does not have.

### A project is closed, a new one begins (tested 2026-12-23, 2027.1.0, `probes/probe_newproject.py`)

- **`Project.close()` is File > New**: the same `Project` object is reset to an empty project.
  The application calls back `onProjectAboutToClose` (the path is still the old one), then
  `onProjectClosed` (the path is `''`). **`onProjectCreated` does not come**, and neither does
  `onProjectLoaded`. Opening a file is a close followed by `onProjectAboutToLoad` and, three
  seconds later for a small project, `onProjectLoaded` (the path is the file's by then).
  **[tested]**
- **Unique names repeat between projects**: the first three compositions of any project are
  `Composition`, `Composition_2`, `Composition_3`. Whatever a panel keeps by unique name
  therefore fits the next project's items as well. **Observed**: the Sources panel kept the
  closed project's order of the items, showed the new project's compositions in that order
  and, at the first Save As, the hub wrote it under the new project's path. The Outliner and
  the Render Queue drop their project data in `release_handles()`; the Sources backend did
  not. Now `init.py` hears `onProjectClosed` and calls `forget_project()` on every backend
  that has one (the Sources backend: order, open folders), for the panels of the plugin's own
  too. After the close, not before it: a save that the close asked for has been made by then.
- **Nothing is written between `onProjectAboutToLoad` and `onProjectLoaded`**
  (`Hub.project_loading` / `project_loaded`). When the load itself is over the path is the new
  project's, while the panels do not have its data yet: a look of the save timer in that gap
  would write what they hold over the new project's stored data. Not seen to happen (the
  callback came in the same moment as `Project.open()` returned); the guard costs nothing.
  Should `onProjectLoaded` never come, the hub takes the project as loaded after five looks
  (ten seconds) and logs that.

## The viewer layout: a native panel's controls moved, not covered (tested 2026-12-27, Autograph 2027.1.0)

The Viewer cannot be covered like the other four panels: its picture is what it is for, and
the plugin has no viewer of its own. What the project's owner asked for was a tidier
arrangement of the Viewer's controls (a mockup: one bar above the picture, one below, the rest
behind a button). It is built without imitating a single control: Autograph's own are moved.

What the Viewer's content is made of (**observed** in
`qrc:/com/leftangle/AppLib/QtResources/qml/Viewer/ViewerPanelContent.qml`, **tested** by walking
it): a `Control` whose `contentItem` is a `ColumnLayout` holding, in this order,

| Child | What |
|---|---|
| `VisualizationHorizontalLayout` | The display options bar (channels, exposure, sources, overlays, 2D / 3D, zoom) |
| `ViewerActiveToolHorizontalLayout`, object name `_ViewerActiveToolHorizontalLayout` | The settings of the active tool, and the side panels button |
| a `RowLayout` | The tools (`_ViewerVerticalToolBar`), the picture, the audio meter |
| `__ViewerPanelContent_miniTimeline` and its scroll bar | The mini timeline |
| `ViewerPlaybackHorizontalLayout` | Render settings, format, Timeline choice, time, playback, frame rate, colour picker |

Most controls carry an object name that starts with `__ViewerPanelContent_`
(`playForwardButton`, `timecodeInput`, `timelineComboBox`, `formatsComboBox`,
`comp3DSelector`, `zoomSpinBox`...); the others are told by their QML type
(`ViewerSwipeWidgetOptionsContainer`, `PostProcessingContainer`, `ZoomContainer`,
`CameraSettings`) or by being the one unnamed `ToolPopupButton` of their row (overlays, render
settings).

What was learned (each **tested**, by `probes/test_viewer.py` unless said):

- **A native control that is given another visual parent keeps working.** `control.parent =
  ourSlot` in QML. The play buttons start and stop playback under a click where they sit now,
  the step and first-frame buttons move the time, dropdowns open their own lists. What
  Autograph connected to a control when it built the panel does not care where the control is
  drawn, and the control's QObject parent does not change, only its visual one. This is the
  way around "dropdowns cannot be set" ([tool-panel.md](tool-panel.md)): do not imitate a
  native dropdown, move it.
- **A slot must be a layout** (`RowLayout { onContentChanged: content.parent = this }`): a
  control that leaves a layout keeps the size it last had, and inside a layout of ours it is
  sized by its own implicit size and `Layout.*` values again.
- **Never bind a slot's `visible` to its control's `visible`.** An item inside a hidden parent
  reads `false`, so a slot that hides itself with its control never shows again. Repeat
  Autograph's condition instead: the content item has `is3DView` and `sourceIsComp` (the
  composition, or null).
- **A native bar is folded without touching a binding**: `bar.Layout.maximumHeight = 0` and
  `bar.clip = true`; `Number.POSITIVE_INFINITY` unfolds it. The attached `Layout` object of a
  foreign item is reachable as `item.Layout` from a file that imports QtQuick.Layouts. Setting
  `visible` would replace the native binding (`visible: viewerPanel.showViewerUI`) for good.
- **An item added to a native layout** (`ourBar.parent = column`) is appended at the end.
  Putting it first needs `QQuickItem.stackBefore(sibling)`, which QML cannot call and PySide
  can; the layout follows the new order at once (`vw_backend.Backend.stackFirst`).
- **A control that is given back** (`control.parent = itsOldRow`) is appended too, so the row's
  order is put back the same way: note the row's children before anything is taken, and
  afterwards call `order[i].stackBefore(order[i + 1])` from the last pair to the first
  (`restoreOrder`). The test compares each of the five rows with the order Autograph builds
  them in, after a switch off, and runs the layout a second time after that.
- **A native bar's colour**: its `background` is a Rectangle bound to a constant of
  `UICore.Style`; set `bar.background.color` and keep the old value to put it back.
- The content item's `viewerPanel` is an object PySide cannot hand to Python (`Can't find
  converter for 'LA_1_0::ViewerPanel*'`). Its properties (`showViewerUI`, `showMiniTimeline`,
  `showOverviewTree`, `showMiniLayerStack`, `showAudioMeter`, `fullScreen`) are read and set in
  QML. The audio meter's own checkbox also starts the content item's `audioMeterAnim`.
- `ViewerPanel.setViewMode("3D")` (Python API) returned False for a composition whose only 3D
  thing was a 2D layer switched to 3D, and True once the composition held a camera layer.

How the plugin uses it. The Viewer is a fifth kind for the hub: the panel table that
`init.py` hands to `ap_takeover.install` may name a host file of its own (`"host"`), and
`ViewerHost.qml` is that for the Viewer. It has what the hub and `TabToggle.qml` expect of a
host (`kind`, `nativeRoot`, `hub`, `backend`, `classic`, `flip()`, `tabToggle`), covers
nothing, and does this once the Viewer's parts are found (it looks every 200 ms until then):

| Where | What goes there |
|---|---|
| Top bar | A fold button for the tools (outside the part that scrolls), the 2D / 3D choice, in 3D the renderer and the pass; in the middle the sources (Autograph's whole container: compare switch, second source, blend, main source, lock); at the right the zoom with the 100 % button, the fit button, in 3D the frame and look-at buttons and the camera |
| Bottom bar | The Timeline choice; in the middle the mini-timeline switch, the time, the six playback buttons on boxes of the layout's own, the frame rate; at the right the format, the render settings, and the button for the options (outside the part that scrolls) |
| Options card | Channels, exposure and gamma, display colour space, parent and used compositions, freeze, overlays, colour picker; checkboxes of the layout's own for the composition tree, the layer stack and the audio meter, which set the `viewerPanel` properties |
| Left as it is | The picture, the mini timeline, everything in the tab bar. The tools at the left stay too, until the fold button hides them |

The three native bars are folded. The top bar's button shows and hides the tools, both the
row with the active tool's settings (its height) and the column of tool buttons at the left of
the picture (its width: `Layout.maximumWidth = 0` and `Layout.minimumWidth = 0`, the column's
own least width of 30 kept to be put back). They show until the user folds them away, which
is remembered in the takeover's settings file (`state.viewer.toolsOpen`); with them hidden the
tools are still switched by the buttons of a palette ([palettes.md](palettes.md)). What ends a
bar reaches its edge: the fold buttons sit outside the part that scrolls, and the middle group
is centred in the bar, not in what a button leaves (`Zones.shift`). The four bars take the
dark of the plugin's panels (`barColor`): Autograph's toolbar grey is lighter. The options
card is a plain item inside the host, not a `Popup`: the native controls in it open popups of
their own, and a press inside one of those would count as a press outside ours and close it.
`AG4D_TAKEOVER=viewer` switches the layout on alone (the test does).

Limits and what was not tried:

- A control that a later Autograph adds to one of these bars is unknown to the layout and
  stays in the folded bar: the "4D" button reaches it. The test lists every child of the five
  rows (`ROWS`), so it fails as soon as the bars change.
- In a narrow Viewer the bars scroll sideways, as Autograph's do. The bottom bar needs about
  800 px before nothing is cut.
- Not tried: a real mouse and keyboard, the Viewer in full screen, another UI scale, a
  workspace switch with the layout on, a project that brings its own workspace.

## The URL interceptor: works, and must not be written in Python

`QQmlEngine.addUrlInterceptor` is in the bundled PySide6, and
`Autograph.app.getQmlEngine()` works while a start-up script is imported on 2027.1.0, which is
before Autograph builds its window (a timer started there fires only after the window and all
panels of the layout exist). **Tested**, with a probe plugin:

- An interceptor that only logged saw about 4,000 URLs during start-up, among them every native
  QML file (`...PanelContent.qml`, `LayerStackHeader.qml`, `Layer2DStackRowLabel.qml`,
  `PropertiesDock.qml`); roughly half the calls came from the engine's type loader thread.
  Autograph ran and quit cleanly.
- Redirecting `CompositionPanelContent.qml` to a copy on disk (Autograph's own text read from
  `QFile(":/com/leftangle/...")`, two properties changed, one `import "qrc:/..."` line added for
  the folder the file left) gave a Timeline with the change in it, a clean run and a clean
  quit. The same for the two sub-components. So Autograph's own QML can be patched as it loads.
- Redirecting it to a file with another root (a plain item, or a wrapper that loads the
  original through a `Loader`) crashed Autograph at once: the native side expects the items of
  its own file.
- **The hang.** With the interceptor installed, a Python call into the Autograph API that makes
  the engine load QML (`Project.createComposition`, with a Timeline open) never returned; the
  process had to be killed. The calling thread holds Python's lock while it waits for the type
  loader thread, and the loader thread waits for that lock to call the interceptor. Calls made
  through PySide (`QQmlComponent(...)` from a panel's `createMainItem`) did not hang, because
  PySide gives the lock up around them; the Autograph module (pybind11) does not. Nothing in a
  plugin can prevent this, since any plugin's API call can be the one.

So: **never install a Python `QQmlAbstractUrlInterceptor` in Autograph.** An interceptor in C++
(a small DLL built against the same Qt and loaded by the plugin) would have no lock to wait
for; that was not built. It would be the way to change how a native panel looks from the
inside (its rows, its header) instead of covering it.

## Web panel bundles (2027.1)

Autograph 2027.1 carries a third kind of extension next to Python scripts and OFX: panels made
of HTML and JavaScript, shown in a web view, described by a `manifest.json` (**observed** in
`AppLib.dll`'s texts and in `Autograph.log`, where the built-in "Maxon Review" panel logs
`Web extension net.maxon.internal.maxon.review asks for: host=project.read,project.write,render
network=... filesystem=none clipboard=yes notifications=no panels=no nativeAddon=no (not
enforced in this build)`):

- A bundle is a folder with `manifest.json` at its root: `schemaVersion`, `id` (like
  `com.yourname.mypanel`), `version`, `name`, `panels` (each with `id`, `title`, `entry` = an
  HTML file in the bundle, optional `menuCategory`, `defaultSize`, `view`), `permissions`
  (`host` scopes such as `project.read` / `project.write` / `render`, `network` origins,
  `filesystem` = none / pluginDir / userPicked / full, `clipboard`, `notifications`, `panels`,
  `nativeAddon`), `devTools`.
- The page gets an `autograph` object (the SDK script is in Autograph's resources as
  `:/com/leftangle/AppLib/WebPanel/autograph.js`): a proxy of the host's classes, batched
  calls with one undo label, and project data of its own.
- Folders are looked up through the environment variable `AG_WEB_EXTENSIONS_PATH` and a folder
  under `ProgramData`. Registered panel IDs get the prefix `com.leftangle.AppLib.webpanel.`,
  and an ID that "belongs to an internal Autograph panel" is refused, so a bundle cannot take
  the place of a native panel either.
- **Tested**: a minimal bundle in a folder named by `AG_WEB_EXTENSIONS_PATH` was not loaded by
  the 2027.1.0 release, and the log has no "Web extensions: looking in" line. The binary names a
  feature switch `autograph.webpanels.disk.loading`; loading from disk appears to be off in
  release builds.

For this plugin the route would be a step back even when it opens: a web page cannot reach the
QML items of the native panels, which is what every panel here is built on.

## Not done, not tried

- Several panels of a kind: tested with two Timelines (two backends, each resolving its own
  `TimelinePanel`, one flipped without the other). Two Inspectors and two Project panels go
  the same way in the code and were not run. The Attributes panel in a second Inspector follows
  the Timeline that had the focus last, as before; a second Sources panel has its own order of
  items until the project is saved through the first.
- **Closing a panel from a script does not always work.** `workspace.closePanel(panel)` (what a
  tab's close button calls) was ignored in most runs with the factory layout, which holds the
  Maxon Studio panel, and never in a layout without it (**observed**, 2026-12-22; the project's
  owner had seen the Studio panel get in the way of closing before). The takeover test asks up
  to four times and says so when Autograph still has the panel.
- Switching workspaces, opening a project that brings its own workspace, a second window: the
  scan should pick the new content items up, not run.
- A real mouse and keyboard on any hosted panel: everything above was driven by script.
- Drags that end on an empty part of a hosted panel fall through to the native panel's drop
  areas below (files dropped on the Project panel still import); whether that is wanted
  everywhere was not looked at.
- The tools a native panel keeps in its tab bar (the Timeline's snapping, curve and fit buttons)
  stay visible in replace mode and act on the native panel below. For the graph button that is
  meant: the hosted Outliner follows the Timeline into curve mode and back, and hides its own
  graph button (`timeline_graph_button_*` in the takeover test). The others were not looked at.
