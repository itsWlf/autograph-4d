# Tests and release builds

How to run the end-to-end tests of Autograph 4D and how to build a release. The scripts are in this folder; run them from the repository root.

## Running the tests

The tests need Windows and Autograph 2027 installed in `C:\Program Files\Maxon Autograph 2027`.
Each one installs the plugin from `plugins/autograph_4d` into
`Documents\Maxon\Autograph\Python`, starts a fresh Autograph with a test script, drives the
panel (its backend slots, and synthetic mouse and key events), writes screenshots and a
`report.json` to `probes/out/<name>/`, closes the project without saving and quits.

- **Close Autograph first.** The scripts refuse to start while one is running.
- **Keep the screen unlocked.** With a locked screen the screenshots and every mouse check fail.
- One test, about a minute:

  ```
  powershell -ExecutionPolicy Bypass -File tools\test-panel.ps1
  ```

  `test-panel` is the Attributes panel; the others are `test-outliner`, `test-render-queue`,
  `test-sources`, `test-presets` and `test-toolpanel`. Two more cover what crosses panels:
  `test-persistence` (what the panels keep in the workspace and project files, through a
  real workspace switch and a real save and reopen) and `test-new-features` (the features
  added after 0.1.0, with one regression check per fault fixed after the code review).
  `test-outliner-audio` covers the Outliner's audio tracks and its composition and audio popups,
  `test-masks` the mask box of the Attributes panel (it compares captures of the viewer).
  `test-takeover` runs replace mode, `test-viewer` the viewer layout and `test-palette` the palettes. The panel tests run on the replaced panels when the
  environment has `AG4D_TAKEOVER=1` (`$env:AG4D_TAKEOVER = "1"` before the command); without
  it a test runs with replace mode off, whatever you have switched on for yourself.
  The Node Graph has three: `test-ng-panel` (the panel, by mouse and key events),
  `test-ng-project` (icons, drops, and what the Outliner and the Sources panel do with a
  graph) and `test-ng-graph -Scenes "plain,tbm,mask"` (pictures of converted compositions,
  edits, folders, undo; too long for one run, so it is run in parts). They write a line per
  check to `probes/out/test_ng_*.txt`, then the verdict (`ALL OK` or `FAILED: ...`) and `DONE`;
  the script prints the verdict.
- All six, one after another, with Autograph's factory window layout (your own workspace files
  are set aside and put back, and their hashes compared):

  ```
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1
  powershell -ExecutionPolicy Bypass -File tools\run-all-factory.ps1 -Tests outliner,sources -Repeat 3
  ```

  It prints one line per run: the exit line, the number of checks, the failed checks and errors.
  `-Tests` also takes `takeover`, `viewer`, `palette`, `release`, `ng-panel`, `ng-project` and `ng-graph`. Its exit code is 0
  when every run passed, 1 when a check failed or a run left no new result, 3 when it stopped
  on an error or could not put all your files back (it says which, and where they are). If a
  run is killed before it ends, the next run puts your files back before anything else, and
  `tools\run-all-factory.ps1 -RestoreOnly` does only that.

A run passes when the report says `finished: True`, the list of failed checks and `ERRORS:` are
empty, and the `Exit:` line says `"finished" with exit code: 0`. Read that line: a crash while
quitting leaves every check green. When Autograph crashes the line can be missing; it is then in
`%LOCALAPPDATA%\Maxon\Autograph_crash_reporter.log` a few seconds later.

What the tests do not show: how a control feels under a real mouse, and real drags between
panels. They call the panels' slots and send synthetic events. The tests point the preset
stores at files under `probes/out`, so your own presets are not touched, and every run copies
`%LOCALAPPDATA%\Maxon\Autograph\Workspaces` and `Documents\Maxon\Autograph\Settings` before
Autograph starts and puts them back after it quit.

## Building a release

A release is the plugin in its two editions, built from the same source. Autograph is not needed for the build, only its Python (or any Python 3.9 or newer on the PATH):

```
powershell -ExecutionPolicy Bypass -File tools\build-release.ps1 -Version 0.5.0
```

That writes to `dist\`:

| File | What |
|---|---|
| `autograph_4d_0.5.0.zip` | The standard edition: everything but replace mode (`ap_takeover.py`, `qml/takeover`) |
| `autograph_4d_plus_0.5.0.zip` | The plus edition: everything |
| `standard\autograph_4d`, `plus\autograph_4d` | The two editions unpacked, to install and to test |
| `SHA256SUMS.txt` | The zips' checksums |

Each zip holds one folder, `autograph_4d`, whose `ap_build.py` names the edition, the version and the commit it was built from. Without `-Version` the version is taken from a tag at the current commit (`v0.5.0`). The build stops when a Python file does not parse, or when something in the standard edition needs a file that only the plus edition holds, and it reads each zip back before it reports.

To try both editions in Autograph (it installs each in turn, checks what makes the edition, and installs the source again):

```
powershell -ExecutionPolicy Bypass -File tools\test-release.ps1                  # a trial build in dist\test
powershell -ExecutionPolicy Bypass -File tools\test-release.ps1 -Version 0.5.0   # builds the release into dist\ and tries it
powershell -ExecutionPolicy Bypass -File tools\test-release.ps1 -NoBuild         # tries what dist\ holds
```

A panel's own test runs on a built edition when `AG4D_PLUGIN_SOURCE` names its folder (`$env:AG4D_PLUGIN_SOURCE = "dist\standard\autograph_4d"` before the command). Install the source again afterwards: `tools\install-plugin.ps1 -Name autograph_4d` without that variable.
