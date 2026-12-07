# Running and checking code inside Autograph

How an agent can run Python inside Autograph 2027, look at the result, and quit again, with no human clicking. Everything here is **tested** on 2026-11-25 unless labelled otherwise.

## Safety first

- Before launching, check for a running `Autograph` or `Autograph-bin` process. If one is running, it is the user's and may hold unsaved work: never close or kill it. Launching `Autograph.exe` while it runs forwards the arguments to that instance (**observed**), so do not launch at all; ask the user to close it.
- Autograph rewrites `%LOCALAPPDATA%\Maxon\Autograph\Workspaces\Default.workspace` on quit, and it changed during test runs (window size, and opened panels added). Back the folder up before a test session and restore it afterwards. `tools/run-smoke-test.ps1` does this.
- No standalone interpreter has the API: `bin\autograph-python.exe` is plain Python 3.14.5, and `import Autograph` fails there with `ModuleNotFoundError` (**tested**). Introspection has to happen inside Autograph.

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
