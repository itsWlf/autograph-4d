# Python panels, menu items and start-up scripts

How to add a panel (a dockable window) or a menu item to Autograph 2027 with a Python start-up script and QML. Everything marked **tested** was run inside Autograph 2027.0.0 on 2026-11-25 (Python 3.14.5, PySide6 6.11.1, Qt 6.11.1).

To make a new plugin, follow "Making a new panel plugin" in [AGENTS.md](../AGENTS.md); this file explains why the template is built the way it is. Two working plugins live in this project:

- [`plugins/panel_template`](../plugins/panel_template): the smallest complete panel (4 files). Start every new plugin from a copy of it.
- [`plugins/widget_gallery`](../plugins/widget_gallery): a larger example with every control, custom widgets and in-place QML reloading.

Start from these rather than from Maxon's snippets, because both already work around the crashes described under "Gotchas" below. For what you can put inside a panel, read [custom-widgets.md](custom-widgets.md) and [qml-uicore-controls.md](qml-uicore-controls.md). For running and checking code inside Autograph, read [testing-in-autograph.md](testing-in-autograph.md).

## Primary source

Maxon's guide now has a 2027.0 version (**documented**, checked 2026-11-25). Read both pages in full before changing the recipe:

- Start-up scripts: https://maxon-computer.github.io/AutographPythonDoc/Guide/startupscripts.html
- Custom panels: https://maxon-computer.github.io/AutographPythonDoc/Guide/customPanels.html
- API reference (one long page): https://maxon-computer.github.io/AutographPythonDoc/reference.html

The `Settings` example on the custom panels page will not run as written: it is missing `self` and a colon. The API signatures below were checked with `__doc__` inside Autograph and match the 2027.0 reference (**tested**).

## Working recipe

### File layout (tested)

```
Documents\Maxon\Autograph\Python\          <- Autograph.app.getPythonScriptsDirPath()
  widget_gallery\                           <- one folder per plugin
    init.py                                 <- Autograph runs this at start-up
    wg_backend.py, wg_items.py, wg_log.py   <- your own modules, plugin-prefixed names
    icon.svg                                <- shown next to the panel's name in the Panels menu and on its tab
    qml\PanelShell.qml, qml\Gallery.qml, qml\pages\*.qml, qml\components\*.qml
```

- The scripts folder is `%USERPROFILE%\Documents\Maxon\Autograph\Python` (**tested**: `getPythonScriptsDirPath()` returns it and a sub-folder `init.py` there ran at start-up).
- Autograph runs every loose `*.py` in that folder, then `init.py` in each direct sub-folder. It does not search deeper (**documented**, 2027.0). Use a sub-folder.
- In `init.py`, `__name__` is `autograph_scripts.<folder>`, and both `__file__` and `Autograph.app.getScriptDirPath()` give the plugin's own folder (**tested**). The docs prefer `getScriptDirPath()`.
- `sys.path` is shared by every start-up script and already contains the scripts folder (**tested**). Prefix your module names (`wg_*.py`), or package them, so two plugins cannot import each other's `backend.py` (**inferred**).
- Plugin sources live in `plugins/<folder>/` in this project. To install one, run `powershell -ExecutionPolicy Bypass -File tools\install-plugin.ps1 -Name <folder>`, which replaces the installed copy and strips `__pycache__` (**tested**). `-Name` defaults to `widget_gallery`; add `-Uninstall` to remove the installed copy.

### The minimal plugin (tested)

`plugins/panel_template` is the minimal code, and it is the reference for the pattern; read its three source files rather than a snippet here. It was run in Autograph 2027.0.0 on 2026-11-25: the panel opened, the button's slot returned `Untitled project, 1 project item(s)`, the signal updated a label, and Autograph quit with exit code 0.

| File | What it shows |
|---|---|
| `init.py` | A `CustomPanel` subclass, `createMainItem()` loading QML with the backend as an initial property, the error fallback, workspace persistence, the module-level factory and `_live_panels` list, and the two `register...` calls |
| `pt_backend.py` | A `QObject` with a constant property, a read/write property with a notify signal, a slot that returns a value, a signal for Python-to-QML messages, and the `log()` function |
| `qml/Main.qml` | A root with `required property QtObject backend`, a binding to `backend.value`, a call to `backend.describeProject()`, and `Connections { target: backend; function onMessage(text) {...} }` |

`CustomPanel` cannot also inherit `QObject` (**documented**), which is why the properties, signals and slots sit in a separate backend object. More bridge examples are in `plugins/widget_gallery/qml/pages/PythonBridgePage.qml`.

Signatures (**tested** with `__doc__`, 2027.0.0):

- `registerPanelClass(createFunction, pluginID, label, iconFilePath, isSingleton)`
- `registerMenuItem(callback, hierarchy, iconFilePath, keySequence)`. `"My Plugin/Hello"` adds a top-level **My Plugin** menu to the menu bar with a **Hello** entry. The callback ran when the entry was clicked (**tested**).
  - **A hierarchy of three levels makes no sub-menu** (**tested**, 2027.1.0, 2026-12-27), whatever the docstring's example `'My Company/Addon/My Action'` suggests: five entries registered as `"<menu>/Toggle Panels/<entry>"` gave five more menus in the menu bar, each titled "Toggle Panels" and holding one entry, and none of them was in the menu named first. To get a sub-menu, register the entries flat and move them into a `MenuEntry` of your own on the QML side: [sources-panel.md](sources-panel.md) "The Panels menu".
  - An entry's `entryID` is its text. Entries registered from a script run with `--exe_script` (after start-up) did not show in the menu bar at all (**tested** once, same date): register at plugin load.
- `CustomPanel` has `createMainItem`, `saveInWorkspace`, `loadFromWorkspace`, `saveInProject`, `loadFromProject`, and the `Panel` properties `displayName`, `maximized`, `visible`.

### Opening the panel (tested)

1. Install the plugin, then start Autograph, or restart it if it is already running.
2. In the menu bar, open **Panels**, then choose the panel's label (**Widget Gallery**, **Panel Template**). The entry has a check mark, and choosing it again closes the panel.
3. The panel opened as a tab in the container that holds the Project panel (**observed** with the default "Standard" workspace). Drag the tab to dock it elsewhere.

Once the panel is in a workspace, Autograph creates it again at the next launch and calls `loadFromWorkspace()` after `createMainItem()` (**tested**).

### Reloading after a change

- **Python** (`init.py`, any `.py`): restart Autograph. Start-up scripts run once, at launch (**documented**). No reload mechanism was found.
- **QML**: the example's **Reload QML** button (in `PanelShell.qml`) destroys the content, calls `engine.trimComponentCache()`, and recreates the content with a `?v=<n>` query on the file URL. **Tested**: edits to `Gallery.qml` and to the page files (loaded by URL) are picked up. Edits to files imported as types through `import "../components"` were **not** picked up, so restart for those. Never call `engine.clearComponentCache()`, because the engine is Autograph's own and holds its live UI (**inferred** from the Qt docs).

### Where errors appear (tested)

| What | Where |
|---|---|
| QML compile/runtime errors, `console.log/warn` | `%LOCALAPPDATA%\Maxon\Autograph.log`, e.g. `[warning] default: file:///.../Page.qml?v=0:31:60: Cannot assign to non-existent property "onClicked"`; `console.warn` shows as `[warning] qml: ...` |
| `qWarning()` from Python | `Autograph.log`, as `[warning] default: ...` |
| `print()` from a start-up script or callback | **Nowhere visible.** `sys.stdout` is `__main__.StreamCatcher`, a buffer with `value`/`clear()`/`write()`. Its text did not appear in `Autograph.log` or in the **Python Console** panel. |
| Python exception or QML load failure in `createMainItem` | Both plugins catch it, log it and return a dark red item showing the traceback. **Tested** 2026-11-25 with a deliberate QML error in the template: the panel showed `Main.qml:15:5: Cannot assign to non-existent property`, the same text reached `Autograph.log` and the plugin log, and Autograph still quit with exit code 0. What Autograph does with an exception that escapes `createMainItem` is untested. |
| `QQmlComponent` failure | `comp.isError()` / `comp.errorString()` |
| Autograph crashed | `%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log` says `Spawned process "crashed" with exit code: ...`. `Autograph.log` is rewritten at every launch and was empty or cut short after crashes. |

Because of this, both plugins log through their own `log()` function (`pt_backend.log`, `wg_log.log`), which writes to `qWarning` and to a file of the plugin's own, `%LOCALAPPDATA%\Maxon\Autograph-<plugin folder>.log`, opened and closed on every line.

### Persisting panel state (tested)

- `saveInWorkspace()` must return a dict. Autograph stores it in the workspace JSON (`%LOCALAPPDATA%\Maxon\Autograph\Workspaces\Default.workspace`) under the panel's entry as `"PyData": {...}`, next to `"PluginID"`.
- Autograph calls `saveInWorkspace()` when the layout changes (the panel opens, it is maximized or un-maximized, another panel is added), **not when Autograph quits**. Switching tabs inside your own QML is not a layout change. A value changed after the last layout change was lost on quit. If state matters, change it through something that triggers a save, or keep it in an `Autograph.Settings` subclass or in the project instead. Settings and project storage are **untested**.
- `loadFromWorkspace(data)` ran after `createMainItem()` when the panel was restored at launch. The restored tab index and value both came back (both were numbers).
- **Autograph 2027.0.0 loses every text VALUE in these dicts, and can end over one** (2026-12-03, **tested**, `probes/probe_ws_crash.py`, `probes/probe_project_strings.py`). What was seen:
  - A text of up to 15 characters is already junk in the workspace file (same length, random bytes, invalid ones written as U+FFFD); a longer one is written correctly. Read back, **both** come as random bytes of the same length. In the project file (binary, starts with `LRES`) texts come back as junk too.
  - When a workspace is loaded by choosing it in the title bar's dropdown (`SetWorkspaceByIDCommand` -> `Workspace::loadFromFile` -> `Workspace::decodeJSON`), the random bytes are decoded as UTF-8 inside Autograph; if they are not valid, a `pybind11::error_already_set` ("UnicodeDecodeError: 'utf-8' codec can't decode byte ...") leaves the event handler, Qt logs "Qt has caught an exception thrown from an event handler", and Autograph exits (exit code 1, or an access violation / 0xC0000409 / heap corruption on the way down). None of the plugin's code runs before that. This was the user's crash "picking the Standard layout crashes when a panel of the plugin is in the layout".
  - At start-up the same file loads without ending Autograph (why is **not known**), and the texts are junk there too.
  - **What does survive, both ways, in both files**: integers (tried up to 2**53 - 1), floats, booleans, lists, nested dicts, and dict KEYS (long ones, with spaces, non-ASCII; an empty key was not tried).
  - Rule, and what the plugin does: **never hand Autograph a text value**. `plugins/autograph_4d/ap_store.py` packs a backend's state (JSON, zlib, six bytes per number) into `{"ag4d": 1, "kind": 1|2, "size": n, "data": [numbers]}`; `init.py`'s `_Panel` / `_ProjectPanel` pack and unpack, so a backend's `save_state` / `save_project` may hold anything JSON can.
- **A workspace switch keeps the panel object**: no factory call, no `createMainItem`; Autograph calls `loadFromWorkspace` on the existing panel with the data from the file (**tested**).
- **`loadFromWorkspace` is also called with the panel's PROJECT data** when a project is opened: first twice with the workspace data, then once with what `saveInProject` returned, then `loadFromProject` with the same (**tested**, `probe_project_strings.py`). Before the packing this reset every divider to its default on each open. Packed data carries its kind, and the wrong kind is ignored.
- Autograph calls `saveInWorkspace` also on project save (before and after `saveInProject`) and on project close, and writes the workspace file at start-up (**observed** in the same traces).
- Data written before the packing (plain dicts): the workspace loader takes its top-level numbers and booleans when their keys are ones the backend still saves (`ap_store.old_numbers`); old project data is not used (it was names, so junk).
- Regression test: `tools\test-persistence.ps1` (workspace switch, save and reopen, old data).

## Gotchas (each cost time)

1. **Crash on quit unless Python objects are referenced from module globals** (**tested**, deterministic over repeated runs). Autograph releases the Python objects it holds only after the interpreter has shut down. Any object that Autograph alone keeps alive is freed at that point, and Autograph crashes on exit with `0xC0000005` or heap corruption `0xC0000374`. The quit then shows as a crash in `Autograph_crash_reporter.log`. Observed triggers:
   - `registerPanelClass(lambda: MyPanel(), ...)` crashed on quit even when the panel was never opened. A module-level `def` factory did not.
   - Opening a panel built from Maxon's docs example (def factory) crashed on quit. Keeping each instance in a module-level list (`_live_panels`) fixed it, at the cost of keeping closed panels in memory.
   - Maxon's own docs show `onApplicationClosing(lambda: ...)`. Callbacks passed to `onProjectCreated` and the other hooks are **inferred** to need the same treatment, so pass module-level functions.
2. **Do not touch the QML engine at import time.** A start-up script that called `Autograph.app.getQmlEngine()` and `importPathList()` at module level crashed Autograph in `Qt6Core.dll` (**tested** once). The same calls work inside `createMainItem()` and later.
3. **Import `PySide6.QtQuick`** even if you never name it. Without it, PySide raised `Can't find converter for 'QQuickItem*'` when handling items (**tested**).
4. **`print()` is invisible**; see the table above.
5. **Launching `Autograph.exe` while Autograph is open forwards the arguments to the running instance** ("Could not forward arguments to main process" in the crash reporter log; **observed**). A test launch can therefore end up in the user's session. Check for a running `Autograph`/`Autograph-bin` process first.
6. `Autograph.exe` is a crash-reporter wrapper that starts `Autograph-bin.exe`. `sys.executable` is `Autograph-bin.exe` (**observed**).
7. Initial properties passed through `Loader.setSource(url, {...})` or `createObject(parent, {...})` are not set when the first bindings run, and they are cleared again during teardown. Guard handlers that use them: `if (page.backend) ...`. Otherwise `Autograph.log` gets `TypeError: Cannot read property 'value' of null` (**observed**).
8. `Autograph.Project` has no `getDisplayName()` (AttributeError, **tested**). Use `getProjectFilePath()`, which returns `''` for an unsaved project.

## Answered questions (were open)

- *Does the 2027 API match the 2026.0 docs?* Yes for everything used here. The docs site now has 2027.0 pages, which add `getScriptDirPath()`, `runOnMainThread()`, `Project.screenCapturePanel()`/`screenCaptureMainWindow()` and `Panel.visible` (**tested**).
- *Folder layout?* One sub-folder per plugin with an `init.py`. Loose scripts also run, but share the folder (**tested**/**documented**).
- *Restart or reload?* Restart for Python. QML can be reloaded in place, with the limit described under "Reloading after a change".
- *Where do errors surface?* See "Where errors appear".
