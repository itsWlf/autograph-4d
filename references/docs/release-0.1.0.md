# Release 0.1.0: what the published plugin changed against the local copy

Written 2026-12-04, when this folder was connected to https://github.com/itsWlf/autograph-4d.
The repository (commit `ba9060c` "Add the Autograph 4D plugin", 2026-12-03, tag `v0.1.0`,
on top of an "Initial commit" holding only a README) was made in a session whose notes did not
come back into this folder. Everything below is read from a diff of
`plugins/autograph_4d` (published) against `plugins/attributes_panel` (the local state of the
seventh batch of 2026-12-02). Where a reason is given, it is taken from the published code's
own docstrings and comments. **The user confirmed on 2026-12-04 that the published version
was tested and works as expected**, so the behaviour described here is the known-good
baseline. The reasons are still the code's own account; the evidence behind them (for example
the workspace crash of item 3) is not in this folder.

How the diff was made, to repeat it later: compare the two folders ignoring line endings
(`diff -r --strip-trailing-cr`), and for Python compare `ast.unparse` of both files with
docstrings removed, which separates code changes from the many new docstrings.

## What the repository holds

The repo's `.gitignore` publishes only `plugins/autograph_4d/`, `README.md`, `LICENSE` (MIT)
and `readme_assets/` (five screenshots). Everything else in this folder (CLAUDE.md, designs,
probes, tools, references, documentation) is internal and ignored. The top-level README is
written for outside users: what each panel does, install steps, which built-in panels must
stay in the workspace, known limits, files the plugin writes. `plugins/autograph_4d/README.md`
is a short code guide for contributors.

The README presents **four** panels (Tool Settings is mentioned as switched off).

## Changes, with the reasons

### 1. The plugin folder is renamed `attributes_panel` → `autograph_4d`

Why: the old name was historical (the first panel); the published plugin is "Autograph 4D".
Consequences:

- `ap_log._PLUGIN` takes the folder name, so the log is now
  `%LOCALAPPDATA%\Maxon\Autograph-autograph_4d.log`. `ap_presets.py` and `ap_catalog.py`
  hard-code the new names: `Autograph-autograph_4d-presets.json`,
  `Autograph-autograph_4d-catalog.json`. **A user's existing
  `Autograph-attributes_panel-presets.json` is no longer read** (no migration).
- The helper QML URLs are renamed (`autograph_4d_icons.qml`, `<panel>_error.qml`).
- Installing both folders into `Documents\Maxon\Autograph\Python` would register the same
  panel IDs twice. Only `autograph_4d` may be installed. On 2026-12-04 neither was installed
  (**observed**).
- Local follow-up done 2026-12-04: `tools/test-*.ps1`, `probes/probe_expose.py`,
  `probes/probe_layermenu_visible.py` and the docs now say `autograph_4d`. The old folder
  `plugins/attributes_panel` stays on disk, ignored by git; do not edit it.

### 2. `init.py`: one base class for all panels, and a version guard

- Five near-identical `CustomPanel` classes became `_Panel` (createMainItem,
  saveInWorkspace, loadFromWorkspace) and `_ProjectPanel(_Panel)` (adds saveInProject,
  loadFromProject). Each panel sets `NAME`, `QML` and `new_backend()`. Why: the copies only
  differed in names, and the save/load path had to change in all of them at once (item 3).
  Every method still catches, logs and returns something harmless.
- `SUPPORTED = Autograph.VERSION_MAJOR >= 2027`. Why: Autograph 2026 shares the scripts
  folder, so it runs this `init.py` too, and lacks API the panels need
  (`Effect.getForms`, 3D value classes, custom composition parameters,
  `Application.getScriptDirPath`). On 2026 the plugin imports nothing, registers nothing and
  logs one line, instead of failing on its first line.
- The module docstring now states the three crash rules itself instead of pointing at
  `references/docs/python-panels.md` (which is not published).

### 3. New `ap_store.py`: panel state is packed into numbers

The most important change. The docstring of `ap_store.py` says that in Autograph 2027.0
**every** text value in the dict a panel returns from `saveInWorkspace` / `saveInProject`
comes back as random bytes of the same length, and that Autograph **ends on the spot** when
those bytes are not valid text, which happened when a workspace was chosen in the title bar
while the layout held a panel that had saved a text. Numbers (tested up to 2**53), booleans,
lists, dicts and dict keys survive. This widens the 2026-12-02 finding
(outliner.md "An empty string saved by a panel comes back as junk"), which blamed empty
strings only.

Fix: `init.py` never hands Autograph a backend's state directly.
`ap_store.pack(kind, state)` = JSON → zlib → bytes → list of 48-bit integers, stored as
`{"ag4d": 1, "kind": 1|2, "size": n, "data": [...]}`; `unpack` reverses it. Details:

- `kind` is WORKSPACE (1) or PROJECT (2) because Autograph also hands a panel's PROJECT data
  to `loadFromWorkspace` (right before `loadFromProject` when a project opens); `unpack`
  returns None for the other kind.
- Old, unpacked workspace data: `old_numbers(data, like)` rescues the numbers and booleans
  whose keys the backend still saves (divider positions, sections shown). Old project data
  was all names, already lost, so it is ignored and logged ("saved by an earlier version").
- Backends are unchanged: `save_state` / `save_project` may now hold texts freely, and
  `load_project(None)` is called for a project with no (usable) data; all three
  `load_project` methods already accept that (`data if isinstance(data, dict) else None`).

Consequence: projects saved with the old plugin lose the Outliner's own layer order, the
Sources panel's order and open folders, and the Render Queue's folders.

### 4. Attributes: drop a source onto an image input

New: a project item dragged from the Sources panel or Autograph's Project panel can be
dropped on the generator button of an Image value (Properties row), on the layer's Source
slot in the Selection Overview tree, and on a tree slot row; it becomes that input's
generator.

- QML: `SlotButton.qml` got `acceptSources` and `signal sourceDropped(data)`; its DropArea
  now accepts the key `ProjectPanelDragMimeTypeKey` besides the layer keys
  (`isLayers` / `isSources` replace `fits`). `ParamRow.qml` and `TreeRow.qml` set
  `acceptSources: true` and call `backend.dropSource(rid, 0, data)`. The source slot button
  has `objectName: "apSource_<row index>"` (for a test) and a tooltip line explaining the drop.
- Python (`ap_backend.py`): `dropSource` defers to `setGeneratorFromDrag` on the next event
  loop turn (`QTimer.singleShot(0, ...)`, like the other drop handlers); that checks the
  input is of type Image, reads the dragged items (`_dragged_items`), refuses a composition
  as the source of its own layer, then uses the existing `setGeneratorFromItem`. With
  several items the first wins and a message says so.
- Covered by the user's test of the release (2026-12-04); no scripted test in
  `probes/test_panel.py` yet.

### 5. One reader for Project-panel drags: `sp_backend.items_for_drag`

`items_for_drag(project, text, selection=None)`: the items named by the drag's data
(`names_for_drag`, the format the Sources panel writes), else `selection()` (the Project
panel's selection, since a drag from there drags its selection). Why: three panels read such
drags and each did it its own way. Now used by:

- the Outliner's `_dragged_items` (same behaviour as before, shorter);
- Attributes' new `_dragged_items` (item 4);
- the Render Queue's Project-panel drop: it tries `items_for_drag` first and keeps only
  compositions; the old byte-guessing `_comps_in_drag` is only the fallback.

### 6. Sources: a drag that leaves the panel no longer selects

`sp_backend.externalDrag` is now a no-op (`return`). It used to select the dragged item and
push that selection to the Project panel. Why (its docstring): that selection became the
Project panel's, the Attributes panel then switched to the dragged item, and the layer whose
source input the drag was aimed at (item 4) was gone from Attributes. The drop side reads the
drag's data instead. Like the Outliner, an item is selected when a click is released, not
when it is dragged.

### 7. Outliner: opacity shows the keyframed value

`_layer_state` reads the opacity through a new `_value_now(p, default)`: for a Param with
keyframes it asks `p.getValues(timeline.mapTimelineToParamTime(p, time))[0]`; otherwise the
constant. Why: a keyframed Param asked for its constant answers with a value that is not the
one on screen (the box showed the wrong opacity on animated layers).

### 8. Cleanup for publishing (no behaviour change)

- Docstrings on nearly every function and class of all modules (most of the line count of
  the diff).
- Comments that pointed to internal files (`references/docs/...`, `probes/...`) or quoted
  "the user" were reworded, e.g. `MAX_EFFECT_DEPTH` "a guard against endless nesting",
  keyframe red "in every panel".
- `ap_projsel.py`: an unused import (`QModelIndex`) removed; `ol_backend.py`: unused
  `_eff_icon` import removed.
- Icons: `icon_render_queue.svg` and all SVGs are byte-identical apart from line endings.

## First test run on 2027.0.1 (2026-12-04, **tested**)

The plugin was built on 2027.0.0; the test machine had 2027.0.1 by then. Results with `autograph_4d`:

| Test | Checks | Exit |
|---|---|---|
| Render Queue | all pass | crashed on quit |
| Outliner | all but `set_time` (114 pass) | crashed on quit |
| Sources | all pass | crashed on quit |
| Tool Settings | all pass | crashed on quit |
| Attributes | 58 of 115 fail, 83 errors | crashed on quit |

What was found, each by a run:

- **The old `attributes_panel` copy fails the same 58 Attributes checks** (baseline run with
  only it installed; output kept in `probes/out/panel_run_old_baseline`). So the failures are
  not caused by the release; the published code behaves like the old one here.
- **Crash on quit (exit code -1073740940 = 0xC0000374, heap corruption):** it needs our
  panels in use AND three other start-up plugins (not part of this project), whose panels
  the workspace in use keeps open. Autograph with only those three
  and no test: clean. `autograph_4d` installed but idle (`probes/probe_quit_only.py`): clean.
  Sources test with the three parked in `Python_parked`: clean. Attributes test with the
  factory layout (workspace files backed up to
  `%LOCALAPPDATA%\Maxon\Autograph\Workspaces_backup_2026-12-04`, then restored): clean.
  Which of the three it is, and whether it also happens in normal use, is not known.
- **Outliner `set_time`:** 2.5 s gave frame 60 / 0:00:02:12. New compositions are 24 fps
  here; the test expects 30 fps (frame 75). A test assumption, not a bug.
- **Attributes (58 failures):** everything from step `s_multi` on. The first failure is that
  the panel "is not the tab in front of its container" for capture 04. `s_multi` selects
  three layers, one of them the text layer "Title"; the earlier capture of the window shows
  Autograph's text options (font style, 120 px, "Fill Over Stroke") where the maximized
  Attributes panel was. A hidden panel does not poll, so every later check reads stale
  state. **Inferred:** 2027.0.1 brings a text options view to the front when a text layer is
  selected. Not caused by the layout (same result with the factory layout). Next step: a
  probe that selects only the text layer and logs which panel / item is in front.

### Follow-up the same day: both causes found (**tested**)

**Attributes failures: Autograph 2027.0.1 opens a Text panel.** Selecting a text layer
makes Autograph show its own "Text" panel (Character / Paragraph; QML
`TextFormatPanelContent` in a `Panel` of a `WorkspacePanelTabView`) as a tab in the
container that holds Attributes, in front of it, maximized or not; it stays in front after
the selection changes (`probes/probe_text_layer.py`, output `probes/out/text_layer`). In the
user's layout that container also holds Project 1. Fix in the TEST: `test_panel.py`
`to_front()` clicks the panel's tab title whenever its root is hidden (called from
`backend()` and `capture()`), as the Render Queue test already did. Result: **139 of 139
checks pass** (115 ran before, as later steps had depended on stale state). Left: capture 04
fails right after that click ("the item is not visible in its window"), the other 28
screenshots are fine. For users: Attributes in a container that also receives the Text
panel goes behind it whenever a text layer is selected; nothing a plugin can prevent (it
could bring itself back, which would fight Autograph).

**Crash on quit: `Project.getPanels()` with these three plugins' panels open.** Each of the
three alone is enough (three runs with only one present).
Without any code of ours (`probes/probe_quit_gc.py`, `AG_QUIT_MODE`):

| What the script does | Exit |
|---|---|
| never calls `getPanels()` | clean |
| calls `getPanels()` once, drops the list | crashed |
| calls it once, keeps the returned panels referenced until quit | crashed |

`gc.collect()` freed nothing, so it is not a garbage collection. All three plugins'
factories (`make_panel`) return the new `CustomPanel` without keeping a reference, the
pattern our `init.py` forbids (`_live_panels`); our own panels survive `getPanels()` (the
factory-layout run, where only ours are open, called it many times and quit cleanly).
**Inferred:** `getPanels()` (pybind11) builds a Python object for a panel whose Python side
is gone, which corrupts the heap and shows at quit. Not yet tested: whether their factories
keeping a reference fixes it.
Our plugin calls `getPanels()` in normal use: the Outliner lists viewers for its link
dropdown and looks up the linked viewer (`ol_backend.py` `_refresh_lists`, `_viewer`), and
Attributes falls back to it when no Timeline was focused yet (`ap_backend._timeline`). So
the Outliner next to one of those plugins is expected to crash Autograph on quit in normal
use (**inferred**, not seen in a real session). The API offers no other way to list viewers
(only `getLastFocusedViewerPanel`, `getLastFocusedTimelinePanel`, `getLastFocusedPanel`).
Options: fix the three plugins' factories (one line each, then a run to prove it), and/or
stop calling `getPanels()` in our plugin (viewers from the window's QML items through
`ap_native`, the Timeline fallback through `ap_native.find_timeline`).

**Fixed the same day in the three plugins (the user's choice; **tested**).**
Each `make_panel` now keeps its panel in a module-level `_live_panels`; the three files were
copied into the installed folders. After that: the `getPanels()` probe quits cleanly in both
"drop" and "keep" modes, and all five tests exit with code 0 (Attributes 139 / 139, Render
Queue 110 / 110, Outliner 113 / 114 with only `set_time`, Sources 63 / 63, Tool Settings
20 / 20; counted from `report.json`, the console counts written first were one too high).
`test_outliner.py` `set_time` then took its expected frame and timecode from the backend's
`fps` instead of assuming 30: Outliner 114 / 114, clean exit. Our plugin still calls `getPanels()`; any OTHER plugin with the same factory
mistake would bring the crash back. The user decided (2026-12-04) to keep the calls and to
assume other plugins are written correctly.

## What to do next

1. Run the five tests against `plugins/autograph_4d` (they install it now) before the next
   change. The plugin is known to work (the user's test); a failure would more likely mean
   a test script that no longer matches the code (`externalDrag` changed, saved state is
   packed) than a bug. No test calls a panel's `saveInWorkspace` / `saveInProject` directly
   (checked 2026-12-04), so packing should not affect them.
2. Add a test for the source drop (item 4): `setGeneratorFromDrag(rid, 0, data)` with data
   from `sp_backend.drag_bytes`, and the refusals (non-image input, own composition).
3. Add a test for `ap_store` round trips, including a workspace switch with a text in the
   state, if a script can choose a workspace.
4. Ask the user whether old presets (`Autograph-attributes_panel-presets.json`) should be
   migrated on first start.
