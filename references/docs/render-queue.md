# Render Queue panel: what building it taught us

Read this before changing `rq_backend.py`, `RqNativeBridge.qml` or anything else that touches
rendering. Everything is **tested** in Autograph 2027.0.0 on 2026-11-25 unless labelled. Probes:
`probes/probe_render.py`, `probe_render2.py`, `probe_render3.py`; output in `probes/out/render*_dump.txt`.

## Running the panel's test

```
powershell -ExecutionPolicy Bypass -File tools\test-render-queue.ps1
```

Opens Panels > Render Queue, drives the backend, renders a few frames (MOV, MP4, PNG sequence)
into `%TEMP%\ag_rq_test` and writes screenshots plus `report.json` to `probes/out/rq`. Pass =
exit code 0, no errors, no QML warnings, every check True.

## The two sides

**Python API** (`project.getRenderManager()`): `RenderManager` > `CompRender` (composition,
`enabled`, `exportDirectory`) > `CompRenderInstance` (format, range, framerate) >
`CompRenderFile` (`fileFormat`, codecs, `setProperty(name, value)` for encoder parameters).

- `createRenderForComposition(comp)` returns `(render, instance, file)` but does **not** add
  them: call `insertRender(render)`.
- The wrappers it returns are not the ones `getRenderAtIndex` gives afterwards. Fetched
  wrappers are stable (`getRenderAtIndex(0) is getRenderAtIndex(0)`), so fetch again and keep those.
- **`CompRenderInstance()` made by hand deadlocks Autograph** on `insertFile` (the process hangs
  until killed). Only use instances that `createRenderForComposition` made.
- **`CompRenderFile()` made by hand** and inserted renders, but has no name and no folder
  (`/.mov`). Add outputs with the instance node's `addRenderFile()` instead (below).
- `fileFormat` accepts any string; a bad `videoCodec` raises. `overrideNameEnabled` reads
  inverted: it is True while the file *inherits* its name.
- There is no way to list formats or codecs and no getter for encoder parameters.
- **`startRenders()` refuses to run in the GUI** ("without an active command-line render
  license"). `cancelRenders()`, `isRendering()` and `getProgress()` work (progress is in percent, see "Rendering").
- `moveRender` and `removeRender` work, but see "the mirror" below.

**Native Render Manager panel** (QML, `probes/out/qml_src/.../ExportPanel/`): its item
(class name starts with `ExportPanelContent`) exists whenever the panel is in the workspace,
even as a hidden tab (it is in the default workspace). From it, resolved in QML:

- `exportPanel.startRender(false, false)` starts a render **without** the command-line licence.
  This is the only way the panel can render.
- `exportPanel.renderTreeModel`: rows render > instance > file, role `node`. A node read
  through a delegate (`model.node`) arrives in Python as a usable `QObject`: `property()` and
  `setProperty()` work on everything the native forms use (`container`, `video_encoder`,
  `presufix`, `inherit_basename`, `output_file_override`, `frame_range_mode_id`,
  `absoluteFilePath`, `progress` ...). Python objects and nodes are the same data.
- Node methods that return nothing can be invoked from Python: instance `addRenderFile()`,
  file `updateFormat(container)` (also picks the container's default codecs, which setting
  `container` does not; it resets the output's prefix / suffix, so the backend restores them).
- Choice lists are `MenuEntry` objects (`formatsMenuModel`, `videoCodecsMenuModel`,
  `audioCodecsMenuModel`, `outputColorspaceMenuModel`, instance `formatsMenuModel`): walk
  `.entries` (`entryID`, `text`) in QML JavaScript and hand JSON to Python.
- `AppLib.EncoderParamsModel { renderFileModel: node; paramsType: ...VideoParamsList }` can be
  created in our own QML. Python reads its roles: `paramName` (the command-line name
  `setProperty` takes), `paramLabel`, `paramValue`, `paramMin/Max`, `paramDescription`
  ("Possible values: [a, b]" for choices), `paramEnabled`. `paramType` is not convertible, so
  the type is inferred from the value.

## The mirror goes stale

`RqNativeBridge.qml` mirrors the tree with nested `Repeater` + `DelegateModel` so that Python
can pick up one node per row. After `removeRender` through the Python API the mirror was empty
although the model had the right rows; after `moveRender` it kept the old order. So:

- `rq_backend._attach_nodes` lets an entry **keep the node it already has** (compared by C++
  address, `shiboken6.getCppPointer`): a node belongs to the entry's data, not to a row, so it
  stays right wherever the row goes. Only entries without a node are matched by content
  (composition, outputs' format, name, override path), same position first. Outputs likewise
  (`_attach_files`).
- Content alone is not enough: two entries of the same composition with default outputs look
  identical, and after a move the plus button added its output to the twin (reported by the
  user, fixed 2026-11-25). The test proves the mapping with `Backend.debugCheckNodes`: flip
  `enabled` through the Python API and see which node's `enabled` follows.
- The mirror is rebuilt (`bridge.rebuild()`, a `Loader` toggled off and on) when its row count
  disagrees with the manager's or an entry finds no node.
- `CompRenderInstance.moveFile(old, new)` reorders outputs; `getFileIndex(file)` gives the
  current place. The backend only ever moves a file up to its final index, so the meaning of
  `new` for a downward move never matters. Same for `moveRender`.

## File names

- Path = render `directory` + base name + container extension. `directory_suffix` is appended
  to the directory as plain text (no slash added).
- Base name: the composition's name (or the render's `name` when `override_comp_name`), unless
  the instance or the file has `inherit_basename` False, then its own `name`. `presufix` with
  `is_prefix` adds a prefix or suffix.
- `output_file_override` is the whole path, used as is: no extension is added and a container
  change does not touch it. The panel uses it only when one output goes to another folder than
  its siblings, and then keeps the extension right itself.
- **Image sequences need `#` in the name** (one per digit). Without it Autograph opens a
  blocking question box when the render starts (it hung a probe until killed). The panel adds
  `_####` when an output becomes an image format and removes it otherwise.

## Rendering

- After `startRender`, `isRendering()` is True at once. **Progress is in percent: 0..100 while
  a render runs, -1 otherwise** (tested 2026-12-06 on 2027.0.1, `probes/probe_rq_progress.py`,
  samples in `probes/out/rq_progress.txt`). That holds for `CompRender.getProgress()`,
  `CompRenderInstance.getProgress()` and the nodes' `progress` (the entry's node also has
  `progressStr`, the file's node `eta`). An entry's value is the mean of its instances, so with
  two outputs the first file is done at 50. `rq_backend._fraction` turns all of them into 0..1
  for the bars. Until 2026-12-06 the panel took the values as 0..1 and clamped them, so its bar
  stood at 100 % from the first percent on (the user: "it reaches 100% before the video
  finishes rendering"); the short renders of the test never showed it. Short renders finish
  within a poll.
- A render of nothing enabled simply does not start; the backend gives up after a few polls.
- Quick render = remember every `enabled` flag, enable only the selection, start, put the
  flags back when `isRendering()` drops.

## Composition custom parameters

**Tested 2026-11-25.** The Render Manager shows them with
`AppLib_D.FrontendObjectTreeViewWithoutHeader { model: instNode.compositionCustomParamsModel;
project: null; showOnlyParamValueEditorHint: true }` (import
`com.leftangle.AppLib.Delegates 1.0`). The same works in our own QML with the instance node
from the bridge: Autograph's own editors appear and edit the values. Groups start collapsed;
`expandRecursively(-1, -1)` opens them. The node's `compHasCustomParams` read True for a
composition without custom parameters, so do not use it to decide whether to show the tab.

## Mouse drags in the test

`probes/test_render_queue.py` (`drag`, `mouse`) sends `QMouseEvent`s (press, a few moves with
the left button held, release) to the row's window with `QCoreApplication.sendEvent`. QML
`MouseArea`s react as to a real mouse, so a drag is checked end to end. Press on a free part of
the row. A plain click on an output's file name opens the native save dialog, which would
block the run.

## Not tested

The file and folder dialogs, renaming by double click, cancelling a long render, the panel
without the native Render Manager in the workspace, work-area ranges. (`saveInProject` /
`loadFromProject` through a real save and reopen: **tested** 2026-12-03 for the transport,
`tools\test-persistence.ps1`; before that day the folder names and preset names came back
as junk, see python-panels.md "Persisting panel state". The Render Queue's own
`_apply_saved_layout` on real reopened data was still not looked at.)

## The Project panel's drag data (2026-12-01)

**Tested** while building the Sources panel: the data under `ProjectPanelDragMimeTypeKey` is
base64 text of a count and one address per item, not names (sources-panel.md "Moving items").
`_comps_in_drag` here still looks for unique names in it, never finds any, and falls back to
the Project panel's selection, which is right as long as the dragged items are the selection.
To read the drag properly, map the addresses through `SpNativeBridge.scan()`.

## Rectangle selection and what drags a row (2026-12-05, **tested** with synthetic mouse events)

- `RqRow.qml`: every row component has `handleEnd` (the right edge of its dropdown / folder
  button / folder name). A left press right of it sets `area.band`: moves go to the panel's
  `marqueeMove` instead of starting a reorder. Without a move the press is the click it always was.
- The composition dropdown lost its own MouseArea, because with it an entry could only be dragged
  from the free stretch that now draws the rectangle. The row's area opens the list on a plain
  click inside `boxItem` (and then does not reduce a multi-selection to the one row, so the
  choice still goes to every selected entry).
- Backend `marqueeBegin(additive)` / `marqueeSelect(uids)` / `marqueeEnd`; any kind of row can be
  in the rectangle. `RenderQueue.qml` keeps the rectangle in the list's own coordinates.
- The test's entry drag presses on the dropdown now (`s_drag`); `s_cap_drag` / `s_marquee` draw
  the rectangle.

## File name tokens (2026-12-06)

The user: the dropdown beside File Name "should have all the tokens you can use in an output
name (like ###) and add them at the place the text cursor is located ... if there is no text
selected it adds it at the end."

- **[Checked]** Autograph itself knows one token in a file name: `#` (its warning text: "the
  file-path does not contain any hash ('#') character placeholder for frame numbers"). `$comp`
  is the panel's, kept alive through `inherit_basename` + `presufix` (see "naming" above).
- `rq_backend.NAME_TOKENS` is the list (`nameTokens()` for QML). The panel's further tokens
  (`$project`, `$width`, `$height`, `$fps`, `$date`, `$time`) are replaced in `_fill_tokens`
  when the name is set, because Autograph stores a plain name; the field shows the result.
  `$fps` writes 23.976 as `23-976` (no dot in a file name).
- `insertNameToken(text, token, start, end)` builds the new text (start < 0 = at the end), sets
  it and returns the field's text afterwards. QML (`nameInput.tokenPlace` / `addToken`): the
  button has `focusPolicy: Qt.NoFocus` and reads the place in `onPressed`, before anything can
  take the keyboard; a place remembered at the loss of focus counts for 1.5 s as a fallback.
- My reading of "if there is no text selected": the field is not being typed in (no cursor).
- Tested by slot and through the field's two functions with the cursor set by script; **not by
  a real click on the list with a real cursor in the field**.

## Export folders relative to the project file (2026-12-06)

The user: "For the output path make it so that relative paths are supported like in Cinema"
(Cinema 4D's render settings, Save > File: "./xy/beauty" is counted from the scene file's
folder, "../xy/beauty" from one level up, a name without a path lands in the scene's folder).

- **[Probe, in the test run]** Autograph does not resolve a relative folder. With the render
  node's `directory` set to "./renders_rel", "../up_rel" or "bare_rel", `exportDirectory` and
  the output's `absoluteFilePath` came back as exactly that text. So the panel resolves.
- `Project.getProjectFilePath()` is "" for a project that was never saved;
  `Project.save(path, False)` makes `path` the project's file (used by the test, in
  `probes/out/rq/proj`).
- `_Comp.rel` / `_Out.rel` hold the typed text, `rel_abs` the folder it stood for when applied
  (`_set_folder`, `_resolve`, `_apply_dir`). `_sync_relative` runs in every poll: when the
  project's folder is another one than last time, every relative folder is worked out and
  applied again; a folder that no longer equals `rel_abs` was changed elsewhere and loses its
  relative text. `_shown_dir` gives the Path field its text (`detail.path`, `pathFull`,
  `pathRelative`); an output that goes to its entry's folder shows the entry's text.
- Saved in the project as "relPaths": "c:<index>" for an entry, "o:<render/instance/file>" for
  an output (the keys the presets use).
- Anything that is not a full path counts as relative (no leading slash, no drive letter).
- Not handled: `directory_suffix`; tokens in the path; relative texts are not carried by
  Copy / Paste Export Path (the full folder is).

## A drag over the render markers (2026-12-07)

The user: "the outliner now has drag toggle, the render queue should also get drag toggle for
the render marks." Same pattern as the Outliner's switches (building-panels.md, last section):
the marker's `MouseArea` acts on the press and reports the drag in window coordinates
(`RqRow.qml` `Marker`), `RenderQueue.qml` maps that to list rows by y (`markPaintBegin / Move /
End`, `AutoScroll` as `markScroller`, a large `cacheBuffer` while it runs so the pressed row
stays alive), and the backend gets row indexes: `markPaintBegin(uid)` toggles as `toggleMark`
does and remembers the result, `markPaintRange(first, last)` sets every row in between to it
(`_set_marks`; a folder or an entry takes what is below it along), `markPaintEnd()`. `RqRow`
needs `required property int index` again for this. Tested by slots and by a synthetic press
and drag over three rows (`marker_drag_slots`, `marker_drag_mouse`). The Render Queue still has
no undo, so the drag is not one undo step either.

