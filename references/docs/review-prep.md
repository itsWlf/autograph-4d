# Review pass of 2026-12-06: what was cleaned, what was left

The user asked to "go through all the code and make it ready for reviewing". Five readers went
through every Python and QML file of `plugins/autograph_4d` (about 28,600 lines), reported, and
then applied the agreed part of their own findings. This file lists what changed and, more
useful for the next agent, **what was found and deliberately left**.

## Rules the pass kept to

- No behaviour change except the small defects listed below.
- Nothing renamed that QML, another module or a test in `probes/test_*.py` uses.
- No new files, no extracted components, no re-indentation.
- Verified afterwards (tested 2026-12-06, factory layout): Attributes 211 checks, Outliner 171,
  Render Queue 131, Sources 84, Presets 81, Tool Settings 20, all pass.

## What changed

- **Dead code removed**: unused imports, methods and properties (for example
  `ap_backend.setModifierEnabled`, `keyPaintOver`, `_preset_info`, `appVersion`;
  `ol_backend._set_parent`; `sp_backend.nameWidth`; `ap_live.all_of`; `ap_icons.loaded`;
  `pp_library.favorites`; `TreeRow.markDim`; RenderQueue's `localPath`), unused QML ids and
  unused `required property` lines.
- **Comments**: dates, probe names, "the user's rule" and design-file names are gone from the
  shipped code; stale or wrong comments were rewritten; about 70 docstrings and comments added.
- **Test hooks are labelled** ("Test hook", "used by the tests") instead of looking dead.
- **Magic numbers named** in `ol_backend`, `ap_parent`, `sp_backend`, `rq_backend`,
  `pp_backend`, `tp_backend` (values unchanged).
- **Silent `except: pass` turned into a log line** where a failure is a real fault (undo step
  could not be opened or closed, a preset parameter refused, a parent link not cut, the Sources
  scan returning bad JSON...). The ones that run on every poll log once.
- **Real line breaks inside QML string literals** (Outliner and Sources tooltips) are `\n` now.
- **Sizes that ignored the UI scale** in popups and toasts are multiplied by `u`. Nothing
  changes at 100 %.

## Defects fixed on the way

| Where | What |
|---|---|
| `ol_backend._strip_to_playhead` | "Trim End at Playhead" with a selected layer that has no strip raised, leaving the strip drag and its undo step open. Guarded, and the drag always ends |
| `ap_parent._later` | a staged 2D / 3D step that failed, or whose project was gone, left the waiting switch in `_WANT`, so later switches of that layer did nothing. Now forgotten in both cases (the repair of stale children is not covered: there the waiting switch belongs to the parent) |
| `ap_backend.keyPaintBegin` | a keyframe drag started while another undo step was open closed that step early |
| `ap_backend.release_handles` | did not drop `_shape_add`, `_tag_base`, `_sel_rows` |
| `rq_backend.makePathRelative` | an entry without a folder got the "is on another drive" message with an empty name |
| `RenderQueue.qml` Enter / F2 on a folder | no `break` in the loop that looks for the primary row |
| `pp_backend` | a saved folder key that does not parse raised on every poll; now reset |
| `pp_library` | a folder whose parent was dropped while loading stayed, invisible, in the file |
| `pp_backend` New Folder menu icon | the URL had ".svg", every other icon URL has none |
| `Presets.qml` `onCanceled` | called `endDrag()` without a drag |
| `TreeRow.qml` | a tooltip could read "undefined" |
| `EffectPopup.qml` | a dimension's label was read by position, not by its `dim` |
| `ToolPanel.qml` Section | its arrow lit up under the mouse but did nothing; now disabled |

## Found and left (decide before a next pass)

1. *Done the same evening at the user's word ("it should go where the line is")*:
   `ol_backend._place_external_drop` ignored a drop "at the end", so a source or a layer preset
   dropped below the last row stayed on top of the stack. Test `external_drop_at_end`.
2. *Done the same evening ("fix it as well")*: the Render Queue's list had no
   `Keys.onShortcutOverride`. It claims Delete, Backspace, Ctrl + A, and Enter / F2 while a
   folder is the primary row (`ownKey` in `RenderQueue.qml`). Test `list_claims_its_keys`.
3. **Indentation** is one level off in a few long QML blocks (`Outliner.qml` `treeCell` and
   `sourceSlot`, `Main.qml` `tabFlow` / `tabArea`, `ParamRow.qml` `valueComp`, parts of
   `TreeRow.qml`, `RqNativeBridge.qml`). A reviewer will see it; fixing it is a large diff.
4. **Duplicated pieces** that want one home: `Tri`, `BarButton`, `ChoiceBox`, the text-input
   popup and the toast (four panels each); the generator / modifier slot wiring of `ParamRow`
   and `TreeRow`; `paintTo` (Main and ParamRow); the dock / path walk of `NativeParam` and
   `ShapeMenu`; the preset mime string (three places); `_guard` and `_set_active` (six
   backends); the layer-colour hex and the "003 | Name" lists in `ap_backend`.
5. **Colours outside the palettes** (keyframe red, notice brown, hover greys) and unscaled
   margins / radii in rows.
6. **`RenderQueue.qml` uses `backend.debugRows()`** in two places to find the primary row;
   `detail.uid` would do.
7. `ap_backend._switch_dimension` and `_apply_snap` switch `enable3D` directly when no
   composition is known, outside `ap_parent`.
8. `ap_backend.as_parent` reaches into `ap_parent.places` / `UNLINKED` itself and does not
   clear `_STALE`.
9. `tp_backend` (panel switched off): `_mat` duplicates `ap_parent.mat`; an empty bounding box
   is tested with `and` where `or` may be meant.
10. `ap_presets.Presets.add` keeps a preset in memory when writing the file failed.
11. `ToolPanel.qml`: `backend` is not `required`; `component Label` hides the Controls' Label.
12. `ParamRow.qml`: `font.bold = true` in `Component.onCompleted` drops the binding of `font`.

## How the pass was run (to repeat it)

- A static scan first (unused imports, names referenced nowhere in Python or QML, functions
  without docstrings, lines with dates or note-file names). Autograph's Python has no linter;
  the scan was a 70-line `ast` script, not kept.
- Names that look unused are often test hooks: grep `probes/` **directly** (ripgrep skips it
  from the project root, the folder is git-ignored).
- **The crash reporter's log is read too early by the test scripts when Autograph crashes on
  quit**: the `Exit:` line is then missing, not "crashed". Read
  `%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log` ten seconds later.
- **The Attributes test crashes on quit at random (0xC0000005), all checks passing: 1 of 3 runs
  on the unchanged commit `462f0d9`, 1 of 3 after this pass** (tested 2026-12-06). It is not
  from this pass; the cause is unknown.

# Second pass (2026-12-23): replace mode, the Outliner's parameter tree, the Node Graph

A bug sweep over the work that came after the first pass and had not been reviewed: replace
mode (`ap_takeover.py`, `qml/takeover`), the Outliner's parameter tree, Multi-Edit modes and
keyframe box, the Node Graph inside the plugin (`ng_*.py`, `qml/nodegraph`), what the other
panels drop on a graph (`ng_drops.py`), and the tests and tools around them. Five readers, each
with files of its own (so that no two edited the same file), fixed what they were sure of from
reading and reported the rest; every change was then read as a diff against a copy of the tree
made before they started. Nothing was renamed that QML, another module or a test uses. The
Node Graph modules that came from the separate plug-in were changed as little as possible, so
that they can still be compared with it file by file.

## Defects fixed

**Node Graph, the stored graph (`ng_graph`, `ng_nodes`, `ng_folder`, `ng_convert`)**

- `undo_step.__enter__`: an error in its first write (the graph's text has a keyframe) left the
  undo macro open for the rest of the session, because Python does not call `__exit__` then.
  Every later step took itself for an inner one: no undo steps, nothing taken back on errors.
- `load()`: graph text that still parsed but had the wrong shape (`"v": "3"`, no `"nodes"`)
  raised for the whole project on every look, in every graph. It reads as "no graph" now.
- `Graph.heal()` and `ng_folder.heal()`: one node or folder that could not be put right ended
  the whole repair, which then ran again every three seconds; the folder repair added one more
  "Input" composition to the project at each try. Each part is tried on its own and logged.
- `create_empty()` took nothing back when it failed half-way.
- `_Converter.parents()` raised on a parent modifier driven by a nested Param; `_chains()` put
  a modifier node into the newest column instead of its host's.

**Node Graph, the panel and the drops (`ng_backend`, `ng_plugin`, `ng_drops`, `ng_native`)**

- A drop that waited in the queue (60 ms) when the project closed ran in the next project.
- The poll called `isVisible()` on a panel item that Autograph had deleted with the closed
  panel: an error out of the timer at every tick, never logged, and `busy` stuck on when the
  panel was closed in the middle of a drag (no polls, no "Node Graph..." entry, no icons).
- Layers dragged from a composition that was deleted before the drop, or that are no longer
  in it, raised or made the Timeline show a dead composition. They are refused with a note.
- `kinds` / `graph_of` / `is_graph` ran on Autograph 2027.0, where the Node Graph is left out,
  and logged the same failure once a second from the Sources poll. They answer "none" there,
  and what fails at every look is logged once.
- `ng_native.dragged_names` matched a new drag against the last drag's answer when the QML
  side failed.

**Outliner (`ol_backend.py`, `Outliner.qml`)**

- The undo macro of a bar drag stayed open when the composition was switched during the drag
  or the rows were rebuilt under the mouse (the row's item goes, so no release comes): every
  later edit landed in that one undo step, and the keyframe scan stopped for good. The same
  for a number field dragged while the rows were reset. `_drop_drag()` closes both.
- QML twin of it: `keyDragOn` / `stripDragging` / the rectangle stayed set when a row was
  destroyed under a pressed mouse, which swallowed C / Up / Down and the arrow keys from then
  on (`Component.onDestruction` of the lane's mouse area).
- Multiply mode with Up held: `multiplier ** k` overflowed and raised in every mouse move of
  the drag. `multi_ratio` always gives a finite number now.
- The four-layers-per-poll rotation also walked the open folders, so with a few folders open
  the 11 to 37 ms walk ran on nearly every poll instead of every third.
- The folds of the parameter tree were kept by layer name and path; layer names repeat between
  compositions, so folding Transform in one composition folded it in another. `_pfold` is
  keyed by composition too; the per-layer path tables are dropped with the composition.
- A keyframe on the transform a 2D layer does not use made its folder red with no rows in it.
- Three reads that failed on every poll wrote a traceback each time; they log once.
- A failed `setValue` outside a drag gave no message (the macro wrapper swallowed it first).

**Replace mode and start-up (`ap_takeover.py`, `init.py`, `ap_backend.py`, `qml/takeover`)**

- A settings file of the wrong shape (written by hand or by another version) raised while
  `init.py` was imported: **no panel of the plugin was registered at all**. The file's content
  is checked on reading, and `install()` never raises.
- `attach()` that failed after making a backend left it registered as the kind's main panel
  with no QML: its empty state was saved over the real one.
- At quit the backends drop their data before the last project-close callback: `flush()` then
  wrote empty lists over the stored project data. It writes before the shutdown now and not
  after.
- After a workspace switch a new native panel could be taken for a second panel of its kind,
  because the scan ran before the dead hosts were dropped.
- One failure in making the tab bar's "4D" button stopped all hosting for the session.
- "Stop Replacing... (from the next start)" stopped hosting panels opened later in the same
  session, because `wants()` read the setting live.
- Tooltip bindings called Python slots of the hub; they could run while Autograph quits. The
  host asks once and keeps the two names.
- `init.py` looked for the separate Node Graph plug-in after importing `ng_plugin`, which had
  already put our `ng_*` modules into the `sys.modules` both plug-ins share. The folder is
  looked for first. `ap_backend.node_graph()` no longer imports anything by itself: it follows
  what `init.py` decided.
- The note of an Outliner drag (`ap_backend.DRAGGED`) kept layers and a composition of a closed
  project; it is cleared when the project closes.

**Tools and tests**

- `run-all-factory.ps1`: after an interrupted run, a parked file was put back only when no file
  of that name was there, and the park folder was deleted either way: **the user's layout was
  lost whenever the killed run had already written one**. Parked files always go back now;
  what the test left under the same name is moved aside, never deleted; a park folder is only
  removed when empty; everything is inside `try / finally`; two runs at once are refused
  (lock with PID and start time, because a PID comes back after a restart of the computer);
  `-RestoreOnly` puts back what an interrupted run left and starts nothing.
- `run-in-autograph.ps1`: the copies of the workspace and settings folders of a killed run were
  overwritten by the next run. They sit in one folder with a "complete" marker now and go back
  first; what the folders hold at that moment is kept aside (the user may have worked since).
  The test instance is closed before the files come back, also after a time-out or Ctrl+C.
- `locked.ps1` broke a lock after 15 minutes even while its owner ran (a run of all tests
  takes longer), and lost the exit code.
- A result file older than the run counted as that run's result (`report.json` of an earlier
  run when Autograph loaded no script).
- `test_panel.py` and `test_ng_project.py` pointed only one backend at the test's preset file;
  steps run alone (`AG_ONLY`) or early could write the user's presets through the shared store.
- The Outliner's two auto-scroll checks sampled the list after a fixed pause and failed on a
  slow computer (about one run in three); they wait for the scroll now (`wait_for`), and so
  does the check that Escape closes the add list (the list closes a moment after the key). The time
  limits of the Attributes and Outliner tests went up (600 s and 420 s): both ran within a
  few seconds of the old ones after a cold start.

## Found and left (decide before a next pass)

Three of the findings were fixed the same day, at the user's word; they are listed first, with
what the look into each showed.

1. **Fixed: replace mode after File > New.** A probe showed what happens: `Project.close()`
   resets the same project object and calls back `onProjectAboutToClose` and
   `onProjectClosed`, never `onProjectCreated` or `onProjectLoaded`. The Outliner and the
   Render Queue drop their project data when the project closes; **the Sources backend kept
   its order of the items**, and since unique names repeat between projects it was applied to
   the new project's items and written under the new path at Save As. The panel of the
   plugin's own keeps its order the same way. `sp_backend.forget_project()`, called by
   `init.py` from `onProjectClosed`. (takeover.md "A project is closed, a new one begins",
   sources-panel.md, last section; `test_takeover.py` `s_new1` to `s_new7`,
   `test_sources.py` `order_dropped_with_the_project`.)
2. **Guarded: replace mode writing one project's data under another's path** between the end
   of a load and `onProjectLoaded`. Not seen to happen (the callback came in the moment
   `Project.open()` returned); the hub writes nothing between `onProjectAboutToLoad` and
   `onProjectLoaded` now, and takes the project as loaded after ten seconds without word.
3. Replace mode, still open: one exception in `_scan` switches hosting off for the session; a
   second panel promoted to main may write older data. (Disproved by the same probe: "the
   changes of the last two seconds are lost at a close". Inside `onProjectAboutToClose` the
   project still has its path and does not say that it is closing.)
4. **Fixed: the keyframe box took a press on a layer's bar.** It is handed on to the row now
   (outliner.md "The box lies over rows that are not its own"; `box_leaves_bars`, which fails
   with the fix taken out). Left as designed: a drag on an empty spot inside the box moves
   the keyframes and starts no rectangle; the box's sides lie over the outer half of its
   first and last keyframe.
5. Outliner: scaling the box can land a key on an unselected one (what `_move_key` does then
   is unknown); a locked layer's key as the dragged one makes the others move around the wrong
   lead; a slot called for a layer removed between two polls raises un-logged (as every older
   slot of that file does).
6. **Fixed: one node that cannot be read no longer costs the graph.** Damaged entries of the
   graph's text are left out or put right when it is read, and a node that raises while it is
   looked at is shown in its place, marked, without the wires into it (node-graph.md "Changes
   that are made outside the panel", last two points; `damaged` and `unreadable` in
   `test_ng_project.py`). Still not soft: edits of such a node, and what edits ask about the
   whole graph (`readers`, `border`). Found on the way: the graph's own icons had lost their
   ink colour in the move (`Look.tint` named the old plug-in's folder).
7. Node Graph: `ng_folder._plug_feed` calls `unshare` unguarded where `ng_wires.unshare`
   expects it to raise; `ng_folder.drop()` gives the same folder dropped twice one feed (healed
   later, outside undo); `ng_folder.release()` drops the note that `sync()` returns.
8. Node Graph drops: when every preset of a drop fails, an empty undo step "Add Preset to Node
   Graph" stays; when the Timeline already shows the graph, a drop of layers leaves the pasted
   layers selected in the Timeline.
9. Node Graph: `Backend.create` and `catalog("layer")` without an open project show the raw
   `AttributeError` text.
10. Attributes: `NumField.qml` has no `Component.onDestruction` that ends a drag's undo step
    when its row is rebuilt under the mouse (the Outliner backend covers its own case now).
11. Tools: an Autograph that the user opens during a long run is warned about, not prevented:
    it writes its layout over the restored files when it quits. `set-test-env.ps1` reads the
    OFX cache of 2027.0 (`Cache_2027_0.xml`), so its blacklist does nothing on 2027.1.
12. Tests: `hub_backend_*` in `test_takeover.py` is true whenever `host_*` is; `effect_popup_sideways`
    in `test_panel.py` depends on which window has the keyboard and fails when it is not
    Autograph's.

## How this pass was run

- A copy of `plugins/`, the tests and the tools first; every reader's edits were read as
  `diff` against it. Untracked files have no `git diff`.
- One reader per set of files, told which files the others own and to report, not edit,
  outside its set. The findings that crossed sets were applied at the end by one hand.
- No reader starts Autograph (one instance at a time); the tests ran afterwards, one after
  another, and a failed check was run again before it was believed.
