# Environment

Where Autograph lives on a Windows install (default folders). Everything here is **observed** by directory listing on 2026-11-25 unless labelled otherwise. Re-list a folder when a path fails; installs change.

## Installs

| Version | Folder |
|---|---|
| 2027 | `C:\Program Files\Maxon Autograph 2027` |
| 2026 | `C:\Program Files\Maxon Autograph 2026` |

Inside each: `bin`, `plugins` (Qt and USD runtime plugins, not user plugins), `resources`.

## Bundled Python (2027)

- Python 3.14.5 at `bin\python314`, with PySide6 6.11.1 on Qt 6.11.1 (**tested** inside Autograph, 2026-11-25). The PySide6 modules are QtCore, QtGui, QtNetwork, QtOpenGL, QtOpenGLWidgets, QtQml, QtQuick, QtUiTools and QtWidgets (there is no QtQuickControls2 binding).
- `bin\autograph-python.exe` is a plain Python 3.14.5 interpreter **without** the `Autograph` module: `import Autograph` raises `ModuleNotFoundError` (**tested**, 2026-11-25). Introspect inside Autograph instead; see [testing-in-autograph.md](testing-in-autograph.md).
- The `Autograph` module is a compiled pybind11 extension built into the application, so there is no Python source to read. Use `__doc__` and `dir()` (see [scripting-api.md](scripting-api.md)).
- Qt 6 QML modules sit in `plugins\Qt\qml`, including QtQuick Controls (Basic, Fusion, Material, Universal, Windows, FluentWinUI3, Imagine styles), Shapes, Effects and QtWebEngine. The QML engine's import path is `bin`, `qrc:/qt-project.org/imports`, `qrc:/qt/qml` and `plugins/Qt/qml` (**tested**). Autograph's own controls are in qrc, not on disk; see [qml-uicore-controls.md](qml-uicore-controls.md).
- `bin\Autograph.exe` is a crash-reporter wrapper that starts `bin\Autograph-bin.exe`, the real application (**observed**).

## User folders

| Purpose | Folder | Label |
|---|---|---|
| Start-up scripts | `%USERPROFILE%\Documents\Maxon\Autograph\Python` | **tested** 2026-11-25: `init.py` in a sub-folder runs at start-up, and `Autograph.app.getPythonScriptsDirPath()` returns this path |
| Settings JSON | `%USERPROFILE%\Documents\Maxon\Autograph\Settings` | observed |
| Workspaces, caches | `%LOCALAPPDATA%\Maxon\Autograph` (`Workspaces\Default.workspace` is JSON, rewritten on quit) | observed |
| Application log | `%LOCALAPPDATA%\Maxon\Autograph.log`, rewritten at each launch | observed |
| How the last run ended | `%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log` (`... exit code: N`) | observed |
| A plugin's own log | `%LOCALAPPDATA%\Maxon\Autograph-<plugin folder>.log` | written by this project's plugins, fresh each session |
| MCP server log | `%LOCALAPPDATA%\Maxon\Autograph-mcp.log` | observed |

Read `Autograph.log` first when a script or panel fails to load. It receives QML errors and `qWarning()`, but not `print()`. After a crash it may be empty, so check the crash reporter log as well.

## OFX

- System plugin folder: `C:\Program Files\Common Files\OFX\Plugins`. Writing there needs administrator rights.
- Autograph's OFX settings: `Documents\Maxon\Autograph\Settings\com.leftangle.OpenFXSettings.json`.
- Autograph's OFX load cache: `AppData\Local\Maxon\Autograph\cache\OFXLoadCache`.

## MCP server (2027 only)

`C:\Program Files\Maxon Autograph 2027\resources\autograph-mcp` holds an MCP server that drives Autograph through its Python API, plus `api_guide.md`. It is itself a start-up plugin: Autograph runs `<Resources>\<name>\init.py` for bundled plugins too, after the user folder (**documented** in its `init.py`). According to its `host_api.py`, the server starts only when the user enables it in **Preferences > MCP**; its tools include `exec_python` (gated by a separate setting) and `screenshot_panel`. Enabling and connecting to it is untested here. For running code without it, see [testing-in-autograph.md](testing-in-autograph.md).
