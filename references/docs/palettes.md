# Palettes: panels without a tab bar that hold buttons

The user's request: "seeing if it's possible for custom palettes like cinema can be added. The palettes are panels without a tab bar that hold buttons to create things." It is possible. Plus edition only (`ap_build.PLUS`). Read before changing `pal_*.py` or `qml/palette`, or for anything that opens several panels of one Python class, hides a tab bar, docks a panel or sets its size from a script, or triggers Autograph's menus.

Everything marked **tested** ran in Autograph 2027.1.0 on 2026-12-27.

## Pieces

| File | Role |
|---|---|
| `pal_store.py` | The palettes and their buttons, one JSON file for every project (`%LOCALAPPDATA%\Maxon\Autograph-autograph_4d-palettes.json`, written at the first change); the sets a new palette can start with (`SETS`) |
| `pal_commands.py` | What a button can do (`catalogue`) and doing it (`run`); commands are texts such as `layer:newMeshMenu/cube` |
| `pal_backend.py` | One backend per palette panel: the menu, editing, which palette is shown |
| `qml/palette/Main.qml` | The buttons, and the panel's place in the window |
| `qml/palette/PalNative.qml` | Finds, reads and triggers Autograph's menus; shared by all palettes |
| `qml/palette/Picker.qml` | "Search..." |

Test: `tools\test-palette.ps1` (`run-all-factory.ps1 -Tests palette`).

## Several panels of one class (tested)

`registerPanelClass(..., isSingleton=False)` works for a Python panel. Its entry in the Panels menu becomes a sub-menu with "New ... Panel" (entryID `new-<plugin id>.1.0`), as for the Timeline and Viewer. Each choice calls the factory again. Autograph names the panels "Palette 1", "Palette 2", keeps the workspace state of each, and hands it back to the right one. The timer that moves the plugin's entries into the "Autograph 4D" sub-menu moves such an entry with its sub-menu. The class can also be registered late, from a script.

## The tab bar (tested)

The panel sits in a `WorkspacePanelTabView`, whose `tabBarVisible` hides the bar. A `Binding` with `restoreMode: Binding.RestoreBindingOrValue` sets it, so that Autograph's own binding is back when ours lets go.

- The bar is hidden only while the palette is **the only tab** of its container (`tabs.length === 1`): otherwise nothing leads to the other tab.
- Nothing announces that a panel was moved to another tab view, so the palette looks up its chain of parents three times a second.

## Docking and sizing a panel from QML (tested)

`tabView.workspace` has these functions (signatures read from the names in Autograph's library, then called):

| Call | Does |
|---|---|
| `splitWindowWithPanel(window, panel, UICore.PanelDockGlobal.WindowLeftEdge)` | Docks a panel at an edge of the window as a container of its own (also `WindowTopEdge`, `WindowRightEdge`, `WindowBottomEdge`). `window` is the last of `tabView.containerUINode`'s parents (`LA_1_0::Window`) |
| `movePanel(panel, containerUINode, index)` | Puts a panel into another container as a tab |
| `undockPanel(panel)`, `closePanel(panel)`, `closeContainer(containerUINode)` | As the entries of the tab bar's menu |
| `closeChildWindow(window)` | Closes a floating window; one whose last panel was docked somewhere else stays open, empty, until then |
| `splitContainerWithPanel(container, panel, action)` | Not called; the values of `action` are not known |

`tabView.UICore.SplitLayout.layout.resizeContent(index, pixels)` sets the size along the split, in pixels. `orientation` is 1 for containers side by side and 2 for one above the other; `dragState` is 0 unless a splitter is being dragged (2 then).

Traps:

- **A new container gets half of the window**, so it has to be sized after docking.
- **`resizeContent` does nothing for the last container of a layout** (a panel at the right or bottom edge): the one before it is made larger instead (`layout.contents[index - 1]`).
- **At the height of a tab bar (30 px) or less a container counts as minimized**: Autograph draws a bar with the panel's icon over it. 34 px and more are fine.
- **A container whose last panel was moved away stays, empty.** Close it (`closeContainer`), and close a palette with its container.
- **Autograph opens new panels in the first container of the window.** Its Text panel opens by itself when a text layer is made, so with a palette at the left edge it landed in the 38 px strip, in front of the palette. `Main.qml` `sendOn` moves such a panel to the first container without a palette. It can take a second, and a click on the palette in that moment is lost; at the right or bottom edge it does not happen.
- The palette sizes itself again when the window or its neighbours change, but not while a splitter is dragged; a size set by hand switches that off ("Keep as Narrow as the Buttons" in the menu switches it on again).

## A palette's first moment

Autograph opens a panel as one more tab of some container and does not say whether it was opened by the user or restored with a layout. A restored panel gets its workspace state right away, so a palette without one after 0.8 s was opened by the user: it takes a palette that no open panel shows (a new one if there is none) and, when it shares its container, docks itself at the right edge (not the left, see the last trap but one).

## The commands

- **Layers**: the Timeline's own new-layer menu ([outliner.md](outliner.md) "The Timeline's new layer menu"), so a Timeline has to be in the layout (hidden is enough). With several Timelines, the menu of the one used last is taken (matched by the panel's label). The button is disabled without an active composition, but its entries can still be triggered then; the palette checks first and says so.
- **Tools**: the Viewer's tools have no API; they are the Viewer's `ViewerToolButton` items, without object names, told apart by the file name of their icon (`Select_Layer`, `Select_Shape`, `Select_Move`, `Transform_3D`, `Text_Tool`, `Pen_Tool`, `Motion_Lines`, `Layout_Tool`; see [tool-panel.md](tool-panel.md)). A button is the command `tool:<that name>`: `click()` on the Viewer's button for it, in every Viewer (each keeps its own tool), also when the Viewer's own tool buttons are folded away by the viewer layout. `checked` of the Viewer's button says which tool is on; the palette asks twice a second and lights its button. [tested: a click on the palette's Pen button switched the Viewer to the pen and lit the button, a click on the Move button switched back]
- **Generators and Modifiers**: the entries of the menu bar's two menus. Their entryIDs are unique within each menu (83 and 170 entries). [tested] In "Add Button" they are not one long list: an entry opens a second menu with Autograph's categories ("Image › Blur And Sharpen"...), each with its effects in the list beside it (`pal_commands.effect_groups`, `Backend._category_menu`). The plugin's menu component has one level of side lists, so the second menu is opened a moment after the first has closed (`listWanted`). A **modifier** goes on the selected layer; with nothing selected Autograph makes a new layer with the effect as its source. An **image generator** makes a new layer, also when a layer is selected.
- **Presets**: through a Presets backend that never polls (`pal_commands._presets`). Layer presets become a layer in the open composition. Generator / modifier presets need a value selected in the Attributes panel, as in the Presets panel; `ap_backend.apply_presets_to_selection` asks `ap_live` for the Presets panel, for which the engine stands in when it is not open.
- **Project**: new composition (opened in the Timeline), folder, audio mix through the API; import through the Sources panel's bridge.

To add a kind of command: a prefix in `pal_commands.run` and a list in `catalogue`.

A **divider** between two groups of buttons is a button whose command is `-` (`pal_store.LINE`): it takes half a button's room (`Main.qml` `lineAlong`), lies across a column and stands upright in a row, and in a column every group begins on a line of its own.

## Limits

- What a panel remembers (which palette, tab bar, narrow or not) is saved when Autograph saves the layout, which it does not do at every change ([python-panels.md](python-panels.md) "Persisting panel state"). The buttons are saved at once.
- In a small floating window the menus are cut off at the window's edge: Autograph's popups live inside their window.
- The effect menus are found by the texts "Generators" and "Modifiers", as in the Presets panel: not in another interface language (**inferred**).
