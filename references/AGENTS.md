# Autograph plugin development

Notes for building plugins for Maxon Autograph, a motion design and compositing application, on Windows.

**About these notes.** They were written while building the Autograph 4D panels (`plugins/autograph_4d` in this repository) and are published so that others can build Autograph plugins with less trial and error. They point at some files that are **not in the repository**: one-off probe scripts and their dumps (`probes/probe_*.py`, `probes/out/...`), the mockups (`designs/`), the project's working notes (`CLAUDE.md`, `documentation/`), and the two example plugins with their smoke test (`plugins/panel_template`, `plugins/widget_gallery`, `tools/run-smoke-test.ps1`). Where a note names one of those as evidence, the finding stands on its own; the file only shows how it was measured. The end-to-end tests (`probes/test_*.py`) and the scripts that run them (`tools/`) are in the repository. "The user" in these notes is the project's owner, a motion designer, whose requests are quoted where they explain a choice.

Autograph has two extension routes:

- **Python + QML** for dockable panels, menu items, start-up scripts and project automation.
- **OFX (C++)** for image effects. An OFX plugin adds a modifier with host-drawn parameters; panels and other interface elements belong to the Python route.

Autograph 2027.1 also carries a third route, **web panel bundles** (HTML / JavaScript with a `manifest.json`), which its release build does not load from disk yet; what is known about it is at the end of [docs/takeover.md](docs/takeover.md).

Target Autograph 2027 unless the task says otherwise.

## Making a new panel plugin

In this project the panels live together in the root `plugins/autograph_4d`; to add one
there, or to build a tree list, follow [docs/building-panels.md](docs/building-panels.md).
The steps below make a separate plugin from the template, which is in `references/plugins`
(copy it to the root `plugins/`; the root `tools/` scripts install from there).

This path was followed end to end on 2026-11-25: the template opened in Autograph 2027.0.0, its button called Python, and Autograph quit with exit code 0.

1. **Copy the template.** Copy `plugins/panel_template` to `plugins/<name>` (lowercase with underscores). In the copy, rename `pt_backend.py` to `<prefix>_backend.py` and update its import in `init.py`, set `PANEL_ID` and `PANEL_LABEL` in `init.py`, and replace the "Panel Template" heading in `qml/Main.qml`.
2. **Read the rules.** Read "Gotchas" in [docs/python-panels.md](docs/python-panels.md) before editing `init.py`. The template already obeys them; each one that is broken crashes Autograph or hides your errors.
3. **Build.** Put the interface in `qml/Main.qml` and the Python logic in the backend class. Give every item you want to check an `objectName`. For controls, read [docs/qml-uicore-controls.md](docs/qml-uicore-controls.md); for your own widgets, [docs/custom-widgets.md](docs/custom-widgets.md); for project edits, [docs/scripting-api.md](docs/scripting-api.md). `plugins/widget_gallery` has a working example of each control and of QML reloading.
4. **Run it in Autograph.** The script installs the plugin, opens its panel, clicks and reads the named items, and quits:

   ```
   powershell -ExecutionPolicy Bypass -File tools\run-smoke-test.ps1 -Name <name> -PanelLabel "<PANEL_LABEL>" -Click <objectNames> -Read <objectNames>
   ```

   It refuses to start while Autograph is open. That instance is the user's: ask them to close it, and leave it running until they do.
5. **Check the result.** The plugin is done when all of these hold:
   - the `Exit:` line says `"finished" with exit code: 0`;
   - `"errors"` in the printed report is empty and `"finished"` is true;
   - the Autograph.log lines printed for the plugin hold only your own log messages;
   - the `-Read` texts are the values you expect;
   - you have opened `%TEMP%\widget_gallery_smoke\panel_after.png` and it shows the intended interface. A dark red panel with a traceback means `createMainItem` failed.
6. **Hand over.** The plugin stays installed. Tell the user to restart Autograph and choose **Panels > \<PANEL_LABEL\>**. The smoke test proves the panel loads and its logic runs; how a control feels under a real mouse is something only the user can check, so ask them to try anything they drag or type into. To remove it: `tools\install-plugin.ps1 -Name <name> -Uninstall`.

## Docs

Read the one that matches the task before writing code.

- [docs/environment.md](docs/environment.md): locating or launching anything Autograph-related on a Windows install (install folders, bundled Python, script folder, logs).
- [docs/python-panels.md](docs/python-panels.md): how a panel, menu item or start-up script works, the crash-on-quit gotchas, reloading, where errors appear, and saving panel state.
- [docs/custom-widgets.md](docs/custom-widgets.md): putting your own widgets in a panel (QML components, Python-drawn QML items).
- [docs/qml-uicore-controls.md](docs/qml-uicore-controls.md): using Autograph's own styled QML controls (`com.leftangle.UICore`) or its theme colours in panel QML.
- [docs/testing-in-autograph.md](docs/testing-in-autograph.md): running Python inside Autograph, taking screenshots, or checking a panel without a human (`--exe_script`, screenshots, driving the UI from a script), or when the smoke test in step 4 is not enough.
- [docs/scripting-api.md](docs/scripting-api.md): code that reads or edits compositions, layers, params, keyframes or effects.
- [docs/ofx.md](docs/ofx.md): building or installing an image effect.
- [docs/attributes-panel.md](docs/attributes-panel.md): changing `plugins/autograph_4d`, or writing any panel that reads the selection or edits Params, generators or modifiers.
- [docs/render-queue.md](docs/render-queue.md): changing the Render Queue panel, or anything that builds render entries, reads export settings or starts a render.
- [docs/building-panels.md](docs/building-panels.md): adding a panel to `plugins/autograph_4d`, the shared flat row model, the four kinds of tree list (scene-derived, panel-owned folders, Param tree, Autograph's embedded tree view), drag and drop, menus, native panels as engines.
- [docs/tool-panel.md](docs/tool-panel.md): changing the Tool Settings panel, or anything that needs the viewer's tools, a tool's option controls, or aligning / distributing layers.
- [docs/sources-panel.md](docs/sources-panel.md): changing the Sources panel, or anything that lists, moves, duplicates, selects or drags project items, or that changes the Panels menu.
- [docs/presets-panel.md](docs/presets-panel.md): changing the Presets panel or the preset stores, reading Autograph's Generators / Modifiers menus, making effects or layers from presets, one panel acting on another (`ap_live`), or testing several panels at once.
- [docs/release-0.1.0.md](docs/release-0.1.0.md): what the published GitHub release (folder `plugins/autograph_4d`) changed against the earlier local `plugins/attributes_panel`, and why; read it before relying on older notes about saved panel state or drags from the Project panel.
- [docs/review-prep.md](docs/review-prep.md): before cleaning up or reviewing `plugins/autograph_4d`: what the review passes of 2026-12-06 and 2026-12-23 changed, and the findings they left open.
- [docs/autograph-2027.1.md](docs/autograph-2027.1.md): moving a plugin to Autograph 2027.1, or wondering whether a call exists there: what broke, the new API calls and what they replace, the built-in assets, and a crash on quit that is Autograph's own.
- [docs/autograph-2026.md](docs/autograph-2026.md): anyone asks for Autograph 2026 support, or something has to run in 2026 (what it lacks, what was decided, how to start it).
- [docs/node-graph.md](docs/node-graph.md): changing the Node Graph panel (`ng_*.py`, `qml/nodegraph`), or wiring layers with Layer Image and Merge, moving or sharing modifiers, feeding different pictures into several layers that show one composition, pasting layers by script or moving them into another composition, finding links between values, adding to the Timeline's new-layer menu, changing icons in the Project panel, or opening a panel and bringing its tab to the front by script.
- [docs/palettes.md](docs/palettes.md): changing the palettes (`pal_*.py`, `qml/palette`), or opening several panels of one Python class, hiding a panel's tab bar, docking a panel at an edge of the window or setting its size by script, triggering the entries of the Timeline's new-layer menu or of the menu bar's Generators / Modifiers menus, or switching the Viewer's tools.
- [docs/takeover.md](docs/takeover.md): changing replace mode (Autograph's own Timeline, Inspector, Project panel and Render Manager showing the plugin's panels), or wondering what a plugin can do to a native panel: putting an item into one, patching Autograph's QML while it loads and why that hangs from Python, the panel registry, web panel bundles.
- [docs/outliner.md](docs/outliner.md): changing the Outliner panel, or anything that reads or edits layer timing (strips), parenting, the timeline's time or selection, or a viewer's composition.

## Evidence labels

Every factual claim in `docs/` carries one of these labels, with a date or version where it applies:

- **tested**: run inside Autograph on the authors' test machine (Windows 11), with the result seen.
- **observed**: seen on disk or in a log on that machine.
- **documented**: stated in Maxon's documentation for the version named.
- **inferred**: a reasoned guess awaiting a test.

When you test a claim, upgrade its label in place and add the date. When a test contradicts a claim, replace the claim.

## Adding docs

One topic per file in `docs/`, plus one line in the list above saying when to read it. Record what took effort to find: the gotcha, the working recipe, the reason behind a choice. For anything Maxon's docs or the install already state, link to it.
