# Autograph's own QML controls (com.leftangle.UICore)

Use this to make a panel look native. Autograph's UI is built with a QML module, `com.leftangle.UICore`, compiled into `bin\UICore.dll` and served from Qt resources (`qrc:/com/leftangle/UICore/`). It is registered in the same QML engine that Python panels use, so panel QML can import it. Maxon's start-up script example does exactly that (**documented**, 2027.0). Apart from `UICore.Text` and `UICore.SpinBox` in that example, none of it is documented, so treat it as internal API that may change between versions.

Live examples of everything marked **tested** are on the **Autograph UICore** tab of `plugins/widget_gallery` (`qml/pages/UICorePage.qml`). Tested means it rendered in Autograph 2027.0.0 on 2026-11-25, as seen in a screenshot.

```qml
import com.leftangle.UICore 1.0 as UICore      // the qmldir says 254.0; "1.0" works (tested)
```

Also present: `com.leftangle.UICore.Templates` (C++ bases such as `T.Button`, `T.SpinBox`, `T.Theme`), `com.leftangle.UICore.impl` (`Style`, backgrounds), and `com.leftangle.UICore.QtPort` (**observed** in the binary). Autograph's application QML (`com.leftangle.AppLib`, the panels themselves) is also in qrc, but it expects Autograph's C++ context objects and is not usable from a plugin (**inferred**).

## Controls that rendered (tested), with the properties that matter

| Type | Notes |
|---|---|
| `Text`, `Heading1`, `Heading2` | Styled `Label`s |
| `Button`, `RoundButton` | `text`, `icon.source`, `onClicked`. `RoundButton` showed no text; give it an icon |
| `ToolButton`, `CheckToolButton` | Icon buttons: `icon.source`, `iconColor`, `checkable` |
| `LinkButton` | C++ `la_QtQuick::LinkButton`, **no `clicked` signal**: `onClicked:` fails to compile and takes the whole file down |
| `RealCheckBox` | The real check box |
| `CheckBox` | **Draws a switch**: it is a `Switch` (Maxon's own source comment says so) |
| `SwitchWithoutLabel`, `RadioButton` | |
| `SpinBox` | C++ `BaseNumberInput`. Uses **`minimum`/`maximum`**, not `from`/`to`; also `value`, `decimals`, `prefix`, `suffix`, `increments`, `isInt`, `dragEnabled`. Shows decimals by default (`25.0`) |
| `ComboBox` | **`model` must be a `UICore.MenuEntry`**, not a JS array (an array gives `Unable to assign QJSValue to la_QtQuick::MenuEntry*`). Select with `currentEntryID`; read `currentText`. See below |
| `TextLineInput`, `FilterInput`, `RoundTextLineInput` | `TextField`s: `text`, `placeholderText`, `onAccepted` |
| `ExpandableGroupBox` | `text`, `content: Item {...}`, `expandable`, `iconUrl` |
| `Frame`, `Separator` | |
| `ProgressBar` | `progress` (0..1), `progressStr`, `eta`, `showCancelButton`, signal `cancelRequested()` |
| `TabBar` + `TabButton` | Used for the gallery's own tabs |
| `ToolTip` | `UICore.ToolTip { visible: parent.hovered; text: "..." }` |

ComboBox model (**tested**):

```qml
UICore.ComboBox { model: blendModes; currentEntryID: "multiply"
                  onCurrentEntryIDChanged: console.log(currentEntryID) }
UICore.MenuEntry {
    id: blendModes
    UICore.MenuOptionEntry { entryID: "normal";   text: "Normal" }
    UICore.MenuSeparatorEntry {}
    UICore.MenuOptionEntry { entryID: "multiply"; text: "Multiply" }
}
```

`MenuEntry` also has the invokables `clear()`, `getEntryCount()`, `findEntry(id)` and `createAndAppendSeparator()`. `createAndAppendOption`/`createAndAppendAction` exist in C++ but are **not** callable from QML (`ReferenceError`, **tested**).

## Does not fit like the Qt control of the same name

- `UICore.ScrollView` is the C++ `la_QtQuick::ScrollView`, not `QtQuick.Controls.ScrollView`: it has no `contentWidth`, and assigning one fails the whole file (**tested**). The example uses the Qt `ScrollView` for page scrolling.

## Theme and style singletons

`UICore.Theme` (C++ `T.Theme`) and `UICore.Style` (C++ `impl.Style`) hold Autograph's colours, fonts and metrics. The names most used in Maxon's own QML (**observed** in the sources) are:

- `Theme`: `guiMainFont`, `textColor`, `disabledTextColor`, `textSecondaryColor`, `windowBackgroundColor`, `standardBackgroundColor`, `lightBackgroundColor`, `highlightColor`, `hoverColor`, `buttonHeight`, `smallIconSize`, `mediumIconSize`, `largeIconSize`, `guiScaleFactor`, `scaleValue(v, factor)`, `mainYellowColor`, `secondaryBlueColor`, and `lessPureRed/Green/BlueColor`.
- `Style`: snake_case names such as `text_color`, `text_disabled_color`, `button_icon_color`, `textinput_border_color`, `linkbutton_text_color` and `switch_checked_background_color`.

The gallery uses `windowBackgroundColor`, `standardBackgroundColor`, `lightBackgroundColor` and `disabledTextColor` (**tested**).

## Icons and fonts in qrc (observed)

- Icons: `qrc:/com/leftangle/UICore/Icons/General/{Save,SaveAs,Import,Export,Information,Question,Warning,Warning_Yellow,Error,Preferences,MenuSandwich,NewProject,OpenProject,Package,Check_All,Uncheck_All}.svg`, `.../Icons/Controls/{Checked,DownArrow,DownAngle,UpAngle,LeftAngle,RightAngle,Dropdown_Arrow,Breadcrumb}.svg`, `.../Icons/{Undo,Redo}.svg`. `Save`, `Preferences`, `Information` and `Question` were used and rendered (**tested**).
- Fonts: Roboto and Fira Sans families in `qrc:/com/leftangle/UICore/Fonts/`.

## How to read the real API

Since nothing is documented, read the sources at runtime. Inside Autograph, from an `--exe_script` (see [testing-in-autograph.md](testing-in-autograph.md)) and after the project exists:

```python
from PySide6.QtCore import QDirIterator, QFile, QIODevice
it = QDirIterator(":/com/leftangle/UICore", QDirIterator.Subdirectories)
while it.hasNext():
    path = it.next()                    # e.g. :/com/leftangle/UICore/qml/SpinBox.qml, .../qmldir
    if path.endswith((".qml", "qmldir")):
        f = QFile(path); f.open(QIODevice.ReadOnly); src = bytes(f.readAll()).decode(); f.close()
```

The `.qml` sources are readable (**tested**; 276 files). Controls whose base is a C++ template (`T.SpinBox`, `T.ComboBox`, `T.ScrollView`, `T.LinkButton`) declare their real properties in C++. Read those from a live instance's `metaObject()`, as `tools/smoke_test.py` does in `s_dump_uicore()`; it writes them to `report.json` under `uicore_controls`.
