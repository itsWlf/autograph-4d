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
