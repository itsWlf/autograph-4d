# Running and checking code inside Autograph

How an agent can run Python inside Autograph 2027, look at the result, and quit again, with no human clicking. Everything here is **tested** on 2026-11-25 unless labelled otherwise.

## Safety first

- Before launching, check for a running `Autograph` or `Autograph-bin` process. If one is running, it is the user's and may hold unsaved work: never close or kill it. Launching `Autograph.exe` while it runs forwards the arguments to that instance (**observed**), so do not launch at all; ask the user to close it.
- Autograph rewrites `%LOCALAPPDATA%\Maxon\Autograph\Workspaces\Default.workspace` on quit, and it changed during test runs (window size, and opened panels added). Back the folder up before a test session and restore it afterwards. `tools/run-smoke-test.ps1` does this.
- No standalone interpreter has the API: `bin\autograph-python.exe` is plain Python 3.14.5, and `import Autograph` fails there with `ModuleNotFoundError` (**tested**). Introspection has to happen inside Autograph.

- **A run does not follow the user's replace mode.** `run-in-autograph.ps1` sets
  `AG4D_TAKEOVER=0` unless the caller set that variable, so a panel's test runs on the panels of
  its own whatever the user has switched on (in the plus edition replace mode is on unless it
  was switched off), and the takeover's two files are not read or written. The values: `0`
  none, `1` every kind (the four replaced panels and the viewer layout), a comma list of kinds
  (`timeline`, `inspector`, `project`, `render`, `viewer`; the viewer layout's test runs with
  `viewer` alone), or `default` = as a user gets it, with the files in `AG4D_TAKEOVER_DIR` (the
  release test uses that).
- **A test runs on a built edition when `AG4D_PLUGIN_SOURCE` names its folder**
  (`dist\standard\autograph_4d` after `tools\build-release.ps1`): `install-plugin.ps1` installs
  that folder instead of `plugins\autograph_4d`. The installed plugin is then the build:
  install the source again afterwards (`tools\test-release.ps1` does that itself). (Seen 2026-12-22: the user had switched replace mode on, and the next test run
  started with all four native panels replaced.)
- **Each run has disk caches of its own** (`set-test-env.ps1`: `AG_MAIN_DISK_CACHE_PATH`,
  `AG_MEDIA_DISK_CACHE_PATH`, a new folder under `%TEMP%\ag_test_cache`). A picture that is only
  right because Autograph still has it would hide a fault, and a test's pictures do not belong
  in the user's cache. `AG_TEST_CACHE` names the folder; a script may call
  `Autograph.app.clearCaches()` only when its caches are there (`probes/ng_common.py` `cold`).
- **A run also changes Autograph's settings** (`Documents\Maxon\Autograph\Settings`): the name of
  the layout used last (`lastUsedWorkspace` in `com.leftangle.AppLib.AutographAppSettings.json`),
  the list of recent projects and the effect usage counts (**observed** 2026-12-22: after test
  runs with the factory layout the user's "last used" layout had become "Default", and test
  projects were in the recent list). `tools/run-in-autograph.ps1` copies that folder and the
  workspace folder to `%TEMP%\ag4d_run_backup` before a run and puts them back afterwards (also
  after a time-out, an error or Ctrl+C; a copy left by a killed run is put back at the start of
  the next one, or by `-RestoreOnly`); `tools/run-all-factory.ps1` also names "Default" as the
  layout for its runs, and puts back what a killed run of its own had set aside, at its next
  start or by `tools\run-all-factory.ps1 -RestoreOnly`, which starts nothing (**tested**
  2026-12-23 after a computer was shut down in the middle of a run: the layout files, the saved
  layouts and the settings came back identical to a copy made before the runs). A copy of a
  killed run that is put back later never deletes what the folders hold by then: that goes to
  `%TEMP%\ag4d_run_replaced_<time>`, because the user may have worked in Autograph since. The
  locks of both scripts hold the owner's PID and its start time: after a restart of the
  computer the same PID belongs to another process.
- **How long a test takes depends on the computer more than on the test.** The first start of
  Autograph after a restart of the computer took 80 s to the window (**observed** 2026-12-23), and the Attributes test ran into its time limit at check 142 of
  241. A run that stops part-way with `finished` empty in its report hit the launcher's limit:
  look at the report's time before looking for a crash. A check on something a held mouse does
  by itself (a list that scrolls at its edge) waits for it (`wait_for` in `test_outliner.py`)
  and does not sample after a fixed pause: the pause was too short about one run in three.
- **Three ways a new test step was wrong while the code was right** (**observed** 2026-12-23,
  each cost a run of nine minutes). (1) An item found by its `objectName` was another item of
  the same name: the Outliner's `olName_<uid>` is on a layer's row and on the rows of its
  values, which carry the layer's uid; look the row up by its id (`row_item`). (2) What was
  measured could not change: the bar of a layer without a source reaches over the whole
  composition wherever it is moved to; read the layer's `time_offset`. (3) A helper added to
  the test had the name of one that was there already (`row_item`), so every older step that
  used it failed: a second `def` replaces the first without a word. After adding helpers, list
  the module's function names and look for one that comes twice. And run the new step once
  **with the fix taken out**: a step that passes either way tests nothing.
- **`AG_UNTIL=<step>`** (the Outliner test) stops after that step; with `AG_SKIP` for the parts
  it does not need, a look at one part takes two minutes instead of nine.

## Run a script in a fresh Autograph: `--exe_script`

```
"C:\Program Files\Maxon Autograph 2027\bin\Autograph.exe" --exe_script "D:\path\script.py"
```

- The script runs once, after the start-up scripts and after the main project exists. `__name__` is `"__main__"` there (**tested**).
- To act later, after the window is up, use `QTimer.singleShot(ms, fn)` from PySide6. Autograph's event loop runs PySide timers (**tested**).
- To quit cleanly, call `QTimer.singleShot(500, QCoreApplication.quit)`. Autograph then exits with code 0 (**tested**). Closing the main `QWindow` also quits.
- Learn how the run ended from `%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log`: `Spawned process "finished" with exit code: 0` or `"crashed" with exit code: -1073741819 / -1073740940`. This log and `Autograph.log` are both rewritten at every launch.
- Write your results to your own file, opened and closed per write. `print()` goes nowhere visible (see python-panels.md).

## Screenshots without a screen grabber

- `Autograph.app.getActiveProject().screenCaptureMainWindow()` and `.screenCapturePanel(panel)` return a `ScreenCaptureResult`. Call `waitUntilCaptured(10.0)`, check that `getStatus()` is `Status.Success`, then `writeToFile("x.png")` (**tested**). This works even when the Autograph window sits behind other windows. A panel behind another tab cannot be captured; check `panel.visible`.
- Find panels with `project.getPanels()` and match on `displayName`. A Python panel comes back as your own `CustomPanel` subclass instance (**tested**).
- Setting `panel.maximized = True` gives a full-window capture of one panel (**tested**).

## Opening a panel and pressing buttons from a script

There is no API to open a panel. `tools/smoke_test.py` drives the UI instead: it walks the QML item tree of `QGuiApplication.topLevelWindows()` (start from `window.property("contentItem")`, then `childItems()`) to find the menu-bar button whose `text` is `Panels`, and calls `QMetaObject.invokeMethod(item, "click")`. It then clicks the entry with the panel's label and sends Escape to close the menu, which stays open after an entry is toggled (**tested**). Give your own QML items an `objectName` so tests can find them, then read them with `item.property("text")`, set them with `item.setProperty(...)`, and call QML functions with `QMetaObject.invokeMethod(item, "fn", Q_ARG("QVariant", v))`.

Pitfalls:

- The Panels menu entry is a toggle. Once a panel is in the saved workspace (the user opened it by hand and Autograph saved the layout), it is already open at launch, and clicking its entry closes it. Check `project.getPanels()` first; `smoke_test.py` does this since 2026-11-25 (**tested**).
- `import PySide6.QtQuick` first, or every item access fails with `Can't find converter for 'QQuickItem*'`.
- Keep the PySide wrappers you get from `childItems()` alive in a list while walking the tree. Temporary wrappers are freed and their `id()` values reused, so an `id()`-based "seen" set silently prunes most of the tree.
- Many properties have types PySide cannot convert (`QQmlListProperty`, enums such as `QQuickLoader::Status`, Autograph's `la_QtQuick::*`). Reading them raises `RuntimeError: Can't find converter`. Read a different property instead (for example `loader.property("item")` rather than `status`).
- **Clicks made of mouse events** (`QMouseEvent` press and release sent to the window) work, with three traps (**tested**, 2026-12-27, `probes/test_masks.py`):
  - A press leaves the mouse "over" the item for Qt Quick, because no move follows it. A hover-enabled `MouseArea` or a button then opens its tooltip after its delay, and **an open tooltip takes the next press that falls inside it** (the press goes to the window's overlay and the button under it never sees it). One click was lost after every drag that way. Send a `MouseMove` to the target before the press, as a real mouse does: the item under the last click learns that the mouse left and its tooltip closes.
  - A click on a tab's title does not bring the tab to the front when the container is narrow: the title is partly hidden and the press lands on another item. Set `currentIndex` on the tab view instead (the item above the panel that has `tabs`, `currentIndex` and `currentTabContent`).
  - To learn where a lost press went: read `window.mouseGrabberItem()` between the press and the release.
- **Two wrappers of one Autograph object are not the same Python object** (**tested** for layers and effects): `comp.getLayerByUniqueName(name) is layer` is False for the very layer, and so is `==`. Compare `getUniqueName()`, or for effects a value you set on purpose.
- **Captures of the viewer**: the first picture of a new composition can take seconds on a busy machine, and the viewer can lag behind a script's edits by several captures: wait for the expected picture in a loop. The viewer draws the selected layer's handles over the picture (a frame, arrows and a cross around the layer's middle): sample away from the middle line.

## The ready-made harness

```
powershell -ExecutionPolicy Bypass -File tools\run-smoke-test.ps1 -Name <plugin folder> -PanelLabel "<label>" [-Click a,b] [-Read c,d]
powershell -ExecutionPolicy Bypass -File tools\run-smoke-test.ps1 [-Mode full|noreload|minimal|persist_write|persist_read] [-KeepWorkspace]
```

The script refuses to run while Autograph is open. It installs `plugins/<Name>`, backs up the workspaces, launches Autograph with `tools/smoke_test.py`, waits for it to quit, restores the workspaces, and prints the exit code, the `Autograph.log` lines that mention the plugin, and `report.json`. Output goes to `%TEMP%\widget_gallery_smoke`, which is emptied at the start of each run: the PNGs, `report.json`, a copy of `Autograph.log`, the plugin's own log as `plugin.log`, and the workspace Autograph saved.

- **Any plugin (mode `open`, the default when `-Name` is given):** opens the panel from the Panels menu, writes `panel.png`, clicks each item whose QML `objectName` is in `-Click`, puts the `text` of each item in `-Read` under `"texts"` in the report, and writes `panel_after.png`. A run takes about 25 s (**tested** 2026-11-25 with `panel_template`). A name that matches no item is listed under `"errors"`.
- **`widget_gallery` only (the other modes):** `full` screenshots every tab, exercises the bridge and the custom widgets, tests QML reload, and takes about 45 s. The first line of the usage above, without `-Name`, runs it.

The script's own exit status is not a verdict; read the `Exit:` line and the report. The pass criteria are in step 5 of "Making a new panel plugin" in [AGENTS.md](../AGENTS.md).

To check something the `open` mode cannot (a slider value, a property other than `text`, a sequence of steps), add a step function to `tools/smoke_test.py` using its `find()`, `click()` and `capture()` helpers.

Note on the user's desktop: everything above runs through Autograph's own APIs, with no mouse or keyboard injection into Windows, so it does not disturb whatever the user is doing. The Autograph window does appear on screen while the test runs.

## Pictures for the README, and what opening a project does to the workspace (2026-12-03)

`probes/make_readme_shots.py` makes `readme_assets/*.png`: it builds a small scene in the
workspace Autograph starts with (the user's saved layout, which holds the plugin's panels),
captures the main window, then each panel on its own (the panel maximized, the window sized
for it). Run it as its docstring says; `AG_SHOT_MEDIA` names a folder with footage (a copy of
a demo project's `Resources` folder was used). Things it had to get right, all **tested**:

- **`Project.screenCapturePanel` only captures a panel that is the front tab of its group.**
  Bring it to the front with a real click on its tab title (`click_tab`); `Panel.visible`
  cannot be set. A panel behind another tab also **does not poll**: the Render Queue got no
  entries (`addProjectSelection` returned 0) until its tab was in front.
- **A project file on Autograph's command line starts it without a window** ("the project has
  no main window", only a Render Manager panel). Open a project from the script instead:
  `Autograph.app.getActiveProject().open(path)` works on the empty start-up project.
- **`Project.open` brings the project's own workspace** ("(Project)" in the title bar's
  workspace dropdown): the plugin's panels are gone from the window. Toggling them on from
  the Panels menu puts them into one tab group, which is no layout to show.
- The dropdown is `__TitleBar_workspacesComboBox` (a `la_QtQuick::ComboBox`; its model lists
  `Default` = "Standard *" and `currentProjectWorkspace`). `entry.trigger()` and setting
  `currentEntryID` only change the label. A real click on the dropdown and then on the
  "Standard" entry does switch (**tested** with `--no_init_scripts`: no crash, the built-in
  panels), but **with the plugin loaded Autograph crashed during that click** (exit code
  0xC0000409, twice out of two; `probes/probe_workspace.py` with `AG_WORKSPACE_HOW=click`).
  That is why the pictures use a scene the script builds and no project file. **Explained
  and fixed the same day**: the user had the same crash by hand; the cause was a text value
  in the panels' saved state (python-panels.md "Persisting panel state"). With the fix the
  scripted click works, so `make_readme_shots.py` could open a project now.
- A Constant generator has no bounds: scaled down it still fills the picture. A Glow on a
  layer that is added washes the whole picture out. (Both cost a round of pictures.)
- The export folder shown in the Render Queue defaults to the user's Videos folder, which
  has their account name in it: the script sets a neutral one before the picture is taken.
  Look at every picture for such things before it goes into `readme_assets/`.

## Catching a C++ exception inside Autograph (2026-12-03, **tested**)

When Autograph's log only says "Qt has caught an exception thrown from an event handler" and
the process exits (code 1) or dies, a probe can find out what was thrown and from where,
without a debugger. `probes/probe_ws_crash.py` does it:

- `kernel32.AddVectoredExceptionHandler(1, callback)` with a ctypes callback: Windows calls
  it first for every exception of the process. A C++ `throw` has the code `0xE06D7363`; its
  `ExceptionInformation` holds the thrown object [1], the compiler's throw information [2]
  and the image base [3]. The throw information lists the type names of the object
  (`.?AVerror_already_set@pybind11@@`, `.?AVexception@std@@`); for a `std::exception` the
  second entry of its vtable is `what()`, callable through ctypes.
- `RtlCaptureStackBackTrace` from inside the handler gives the call stack, through the
  exception dispatcher down to the thrower; `GetModuleHandleExW` (from address) + dbghelp's
  `SymFromAddr` name each frame as module + offset + nearest EXPORTED name. Autograph has no
  symbols, but its DLLs export enough C++ names to read the path
  (`Workspace::decodeJSON`, `AGProject::setCurrentWorkspaceByID`...).
- Arm the handler only around the suspicious call and cap the count: C++ exceptions are also
  thrown and caught in normal operation. Return 0 (continue search); the handler only looks.
- Python's `faulthandler` wrote nothing for these crashes; the Windows event log
  (`Get-WinEvent`, Application, id 1000) names the faulting module but that was ntdll (heap
  corruption) or Qt6Core, which said little.
- To learn where a crash is relative to the plugin's code, the same probe wraps every method
  Autograph calls on the panel classes (`Autograph.CustomPanel.__subclasses__()`, then
  `setattr` on the class: Autograph looks the method up at each call) and writes a line to a
  file before and after each call, flushed: the last line is where it died. The plugin's
  module globals (`_live_panels`...) are reachable as `_Panel.__init__.__globals__`.
- Experiments on the saved workspace file: the runner restores the user's file after the
  run, and **Autograph rewrites the file at start-up**, so editing the file before a run does
  not control what it holds at the time of a later click. Control what the panels SAVE
  instead (a temporary patch of the installed copy, read from an environment variable).
