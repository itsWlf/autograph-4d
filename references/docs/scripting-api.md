# Scripting API: projects, layers, params, effects

For code that reads or edits an Autograph project through the `Autograph` Python module.

## Sources, in the order to consult them

1. **Docstrings.** The module is compiled, so `SomeClass.method.__doc__` is the cheapest way to get a signature, and `dir()` shows what exists.
2. **`api_guide.md`** in the 2027 install: `C:\Program Files\Maxon Autograph 2027\resources\autograph-mcp\api_guide.md`. About 1,200 lines of cases where a call succeeds and the result is silently wrong. Sections are addressed by `## ` heading; grep the headings, then read the section that matches the task. It was written by Maxon against a running Autograph (**documented**, 2027).
3. **API reference** online, for 2026.0: https://maxon-computer.github.io/AutographPythonDoc/

## Five rules to hold before reading further (documented, from `api_guide.md`)

- Every time value is in **seconds**. Convert frames once: `t = frame / fps`.
- The origin `(0, 0)` is the **centre** of a composition. 2D positions are in pixels; in 3D, one unit is half the composition width.
- Pass `pushUndoCommand=True` on every edit and wrap a sequence in `project.beginUndoMacro(...)` / `project.endUndoMacro()`, so the user can undo it in one step.
- A Python wrapper is a borrowed view of a C++ object. After any structural change, look the object up again by name. Keep the owner of a `ChoiceParam` in a variable while reading its menu; a stale menu read crashes Autograph.
- Lookups take the **unique name**; users quote the **display name**. Scan and compare `getDisplayName()` when resolving a name a person gave you.

## Findings from this project

Tested inside Autograph 2027.0.0 on 2026-11-25:

- Version: `Autograph.VERSION_STRING` and `Autograph.__version__` are both `"2027.0.0"`. `VERSION` is `20270000`, and `VERSION_MAJOR`, `VERSION_MINOR` and `VERSION_PATCH` also exist. `IS_WINDOWS`, `IS_MAC` and `IS_LINUX` are flags.
- `Autograph.Project` has **no** `getDisplayName()` (AttributeError), although project items do. For a label, use `os.path.basename(project.getProjectFilePath())`; the path is `''` until the project is saved.
- A fresh untitled project already holds 1 item in `getAllProjectItems()`, and 0 of them are `Autograph.Composition`.
- `Autograph.app.panels` is an undocumented `PanelApi` with `getPanelNames()` and `request(panel, method, path, body=None, on_done=None, allow_closed=False)`. Its docstring says it drives the resource API of Autograph's web-based surfaces ("Studio", "Welcome"). It is not a way to open or list workspace panels; use `project.getPanels()` for that.
- `project.getPanels()` returns `Panel`, `ViewerPanel` and `TimelinePanel` objects, plus your own `CustomPanel` subclass instances. `panel.visible` is False for a panel behind another tab.
- `Project.screenCaptureMainWindow()` and `Project.screenCapturePanel(panel)` work from Python. See [testing-in-autograph.md](testing-in-autograph.md).
