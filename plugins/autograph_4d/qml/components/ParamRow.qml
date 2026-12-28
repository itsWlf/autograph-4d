// One row of the Properties list. The row's kind picks the layout:
//   section  tab heading           group   collapsible group (may carry generator/modifier slots)
//   value    an editable Param     effect  a generator or modifier applied to the row above
//   info     a Param without an editor of ours: a note, or Autograph's own editors embedded
//            (NativeParam)
//   tabs     a tab bar inside the list: the tabs of a generator / modifier shown in place
//   masks    the list of a layer's masks (MaskBox)
// Column order: keyframe button, name, value fields, then the unified/separated button, the
// generator button and the modifier button.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: d

    // Model roles (ap_backend.RowModel)
    required property var row
    required property var st
    required property bool rowHidden

    property QtObject backend: null
    property var panel: null             // Main.qml root: label width, colours and the shared popups

    readonly property string kind: row && row.kind ? row.kind : ""
    readonly property int depth: row && row.depth ? row.depth : 0
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    readonly property int indent: depth * 14 * u
    readonly property real labelWidth: panel ? panel.labelWidth : 110
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    readonly property bool hasGen: !!(st && st.gen)
    readonly property bool hasMods: !!(st && (st.nmods > 0 || (st.nmods < 0 && st.driven && !hasGen)))
    // As the Inspector's source button: a link to another value has the link icon; the border
    // is one colour for a shared value, another for a value that others are linked to, a
    // third for a generator or link.
    readonly property bool isShared: !!(st && st.shared)
    readonly property bool isDependent: !!(st && st.dependent)
    readonly property string genIconUrl: hasGen ? (st.glink ? appIcons + "Params/Link_From" : (st.genIcon ? st.genIcon : appIcons + "Empty_Icon"))
                                                : appIcons + "Params/Link_OFF"
    readonly property color genBorder: isShared ? UICore.Style.param_source_button_with_share_border_color
                                     : isDependent ? UICore.Style.param_source_button_with_dependent_border_color
                                     : UICore.Style.param_source_button_with_generator_border_color
    readonly property string genNote: (isShared ? "\nShared with another value" : "") + (isDependent ? "\nOther values are linked to this one" : "")

    width: ListView.view ? ListView.view.width - ListView.view.rightMargin : 200
    // A row that embeds Autograph's own editors (NativeParam) grows by their height.
    property real extraHeight: 0
    height: rowHidden ? 0 : (kind === "section" ? 32 : (kind === "tabs" ? 24 : 26)) * u + extraHeight
    visible: !rowHidden

    // Nested content sits on a slightly darker band.
    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: 4 * u
        anchors.rightMargin: 2 * u
        visible: d.kind === "effect" || (d.depth > 1 && d.kind !== "section")
        color: Qt.rgba(0, 0, 0, d.kind === "effect" ? 0.28 : 0.16)
    }

    // A selected row (click its name, Ctrl adds). Delete removes the selected custom parameters;
    // presets apply to the selected values.
    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: 4 * u
        anchors.rightMargin: 2 * u
        visible: !!(d.panel && (d.kind === "value" || d.kind === "group" || d.kind === "info") && d.panel.selRows.indexOf(d.row.id) >= 0)
        color: Qt.rgba(UICore.Theme.highlightColor.r, UICore.Theme.highlightColor.g, UICore.Theme.highlightColor.b, 0.55)
    }
    // Right click on a custom parameter that is not a plain value (an image, a group).
    MouseArea {
        id: customMenuArea
        anchors.fill: parent
        enabled: !!d.row.customTab && (d.kind === "group" || d.kind === "info")
        acceptedButtons: Qt.RightButton
        onClicked: function(mouse) { d.panel.openValueMenu(customMenuArea, d.row, mouse.x, mouse.y) }
    }

    Loader {
        anchors.fill: parent
        active: !d.rowHidden
        sourceComponent: d.kind === "value" ? valueComp
                       : d.kind === "group" ? groupComp
                       : d.kind === "effect" ? effectComp
                       : d.kind === "section" ? sectionComp
                       : d.kind === "tabs" ? tabsComp
                       : d.kind === "masks" ? masksComp
                       : infoComp
    }

    // ------------------------------------------------------------------ masks
    Component {
        id: masksComp
        MaskBox {
            id: maskBox
            row: d.row
            st: d.st
            backend: d.backend
            panel: d.panel
            Binding {
                target: d
                property: "extraHeight"
                value: maskBox.implicitHeight - 26 * d.u
            }
            Component.onDestruction: d.extraHeight = 0
        }
    }

    // The two slot buttons, shared by value and group rows.
    component SlotButtons: RowLayout {
        id: sb
        property bool showGen: true
        property bool showMod: true
        spacing: 3 * d.u
        SlotButton {
            id: genBtn
            shown: sb.showGen
            iconUrl: d.genIconUrl
            objectName: "genBtn_" + d.row.id
            applied: d.hasGen
            lit: d.hasGen || d.isShared || d.isDependent
            ownColors: d.hasGen || d.isShared
            appliedColor: d.genBorder
            tip: (d.hasGen ? "Generator: " + d.st.gen : "Connect a generator or source") + d.genNote + "\nMiddle click: list what is applied"
            onClicked: d.panel.openEffectPopup(genBtn, d.row.id, "gen", "add")
            onMiddleClicked: d.panel.openEffectPopup(genBtn, d.row.id, "gen", "applied")
            acceptLayers: true
            onLayerDropped: d.backend.setLayerImage(d.row.id, 0)
            acceptSources: true
            onSourceDropped: function(data) { d.backend.dropSource(d.row.id, 0, data) }
            acceptPresets: true
            presetFits: function(data) { return d.backend.presetFits(d.row.id, "gen", data) }
            onPresetDropped: function(data) { d.backend.dropPreset(d.row.id, 0, "gen", data, -1) }
        }
        SlotButton {
            id: modBtn
            shown: sb.showMod
            iconUrl: d.appIcons + "Params/Modifiers_Button"
            applied: d.hasMods
            appliedColor: UICore.Style.param_modifier_button_with_modifiers_border_color
            tip: "Add a modifier\nMiddle click: list the applied modifiers\nDrop a modifier preset from the Presets panel here to add it"
            onClicked: d.panel.openEffectPopup(modBtn, d.row.id, "mod", "add")
            onMiddleClicked: d.panel.openEffectPopup(modBtn, d.row.id, "mod", "applied")
            acceptPresets: true
            presetFits: function(data) { return d.backend.presetFits(d.row.id, "mod", data) }
            onPresetDropped: function(data) { d.backend.dropPreset(d.row.id, 0, "mod", data, -1) }
        }
    }

    // ------------------------------------------------------------------ section
    Component {
        id: sectionComp
        Item {
            UICore.Text {
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 6 * d.u
                x: 8 * d.u
                text: d.row.label
                font: UICore.Theme.panelTitleFont
                Component.onCompleted: font.bold = true     // bold on top of the theme's title font (font is bound as a whole)
            }
            // Custom tabs (compositions) take new parameters, as in the Inspector.
            Rectangle {
                id: addParamBtn
                visible: !!d.row.customTab
                anchors.right: parent.right
                anchors.rightMargin: 8 * d.u
                anchors.verticalCenter: parent.verticalCenter
                width: addRow.implicitWidth + 14 * d.u
                height: 22 * d.u
                radius: 3 * d.u
                color: addHover.hovered ? Qt.lighter(d.panel.controlColor, 1.25) : d.panel.controlColor
                HoverHandler { id: addHover }
                Row {
                    id: addRow
                    anchors.centerIn: parent
                    spacing: 5 * d.u
                    IconImage {
                        source: d.appIcons + "Params/Add_Element"
                        sourceSize: Qt.size(14 * d.u, 14 * d.u)
                        color: UICore.Theme.textColor
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    UICore.Text { text: "Add parameter" }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: d.panel.openAddParamPopup(addParamBtn, d.row.customTab)
                }
            }
        }
    }

    // ------------------------------------------------------------------ nested tabs
    Component {
        id: tabsComp
        RowLayout {
            id: ntabRow
            spacing: 2 * d.u
            // A press shows a tab (Ctrl / Shift: adds or removes it); dragging on from there
            // takes the tabs up to the mouse along.
            property var paintBase: []
            property string paintStart: ""
            property bool paintAdd: true
            property bool paintPlain: true
            function tabIds() { var a = []; for (var i = 0; i < d.row.tabs.length; i++) a.push(d.row.tabs[i].id); return a }
            // Show the tabs from the pressed one to id. A plain drag shows just that range; with
            // Ctrl / Shift the range is added to (or taken from) the tabs shown at the press.
            function paintTo(id) {
                var ids = tabIds(), a = ids.indexOf(paintStart), b = ids.indexOf(id)
                if (a < 0 || b < 0)
                    return
                var range = ids.slice(Math.min(a, b), Math.max(a, b) + 1), out = []
                for (var i = 0; i < ids.length; i++) {
                    var inRange = range.indexOf(ids[i]) >= 0, was = paintBase.indexOf(ids[i]) >= 0
                    if (paintPlain ? inRange : (inRange ? paintAdd : was))
                        out.push(ids[i])
                }
                if (out.length === 0)
                    out = [paintStart]
                d.backend.setNestedTabs(d.row.id, out)
            }
            Item { Layout.preferredWidth: 6 * d.u + d.indent }
            Repeater {
                model: d.row.tabs ? d.row.tabs : []
                Rectangle {
                    id: ntab
                    required property var modelData
                    readonly property string tabId: modelData.id
                    readonly property bool on: !!(d.st && d.st.active && d.st.active.indexOf(modelData.id) >= 0)
                    Layout.preferredWidth: ntabText.implicitWidth + 16 * d.u
                    Layout.minimumWidth: 22 * d.u
                    Layout.preferredHeight: 18 * d.u
                    color: on ? (ntabHover.hovered ? Qt.lighter(UICore.Theme.highlightColor, 1.15) : UICore.Theme.highlightColor)
                              : (ntabHover.hovered ? Qt.lighter(d.panel.controlColor, 1.25) : d.panel.controlColor)
                    HoverHandler { id: ntabHover }
                    UICore.Text {
                        id: ntabText
                        anchors.centerIn: parent
                        width: Math.min(implicitWidth, parent.width - 6 * d.u)
                        elide: Text.ElideRight
                        text: ntab.modelData.label
                        color: ntab.on ? "white" : UICore.Theme.textColor
                    }
                    MouseArea {
                        anchors.fill: parent
                        preventStealing: true
                        onPressed: function(mouse) {
                            var mod = (mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) !== 0
                            ntabRow.paintBase = d.st && d.st.active ? d.st.active.slice() : []
                            ntabRow.paintStart = ntab.tabId
                            ntabRow.paintPlain = !mod
                            ntabRow.paintAdd = ntabRow.paintBase.indexOf(ntab.tabId) < 0
                            d.backend.clickNestedTab(d.row.id, ntab.tabId, mod)
                        }
                        onPositionChanged: function(mouse) {
                            if (!pressed)
                                return
                            var p = mapToItem(ntabRow, mouse.x, mouse.y)
                            var it = ntabRow.childAt(p.x, ntabRow.height / 2)
                            if (it && it.tabId !== undefined)
                                ntabRow.paintTo(it.tabId)
                        }
                    }
                }
            }
            Item { Layout.fillWidth: true }
        }
    }

    // ------------------------------------------------------------------ group
    Component {
        id: groupComp
        Item {
            MouseArea {
                anchors.fill: parent
                onClicked: d.backend.toggleCollapsed(d.row.id)      // beside the name: fold / unfold
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 4 + d.indent
                anchors.rightMargin: 6 * d.u
                spacing: 2 * d.u
                Chevron {
                    collapsed: !!d.row.collapsed
                    onClicked: d.backend.toggleCollapsed(d.row.id)
                }
                IconImage {
                    visible: !!d.row.shapeKind
                    source: d.row.shapeKind && d.row.icon ? d.row.icon : ""
                    sourceSize: Qt.size(16 * d.u, 16 * d.u)
                    color: UICore.Theme.textColor
                    opacity: d.st && d.st.enabled === false ? 0.4 : 1
                    Layout.rightMargin: 3 * d.u
                }
                UICore.Text {
                    text: d.row.label
                    font.bold: true
                    elide: Text.ElideRight
                    Layout.maximumWidth: Math.max(60 * d.u, d.width * 0.6)
                    CutTip {}
                    opacity: d.row.shapeKind && d.st && d.st.enabled === false ? 0.5 : 1
                    // the name itself selects the row
                    MouseArea {
                        width: Math.min(parent.width, parent.implicitWidth) + 6
                        height: parent.height
                        onClicked: function(mouse) { d.panel.selectRow(d.row.id, (mouse.modifiers & Qt.ControlModifier) !== 0) }
                    }
                }
                UICore.Text {
                    visible: d.hasGen
                    text: d.hasGen ? d.st.gen : ""
                    color: UICore.Theme.disabledTextColor
                    elide: Text.ElideRight
                    CutTip {}
                    Layout.leftMargin: 8 * d.u
                    Layout.fillWidth: true
                }
                Item { Layout.fillWidth: true }
                // An entry of a Shapes generator: on / off, and on a folder the plus that
                // adds to it (Autograph's own menu), then remove.
                IconBtn {
                    objectName: "propShapeOn_" + d.row.id
                    visible: !!d.row.shapeKind && !!d.row.hasSwitch
                    tint: false
                    iconPath: d.st && d.st.enabled === false ? "Layer/Visibility_OFF" : "Layer/Visibility"
                    tip: "Show or hide this " + (d.row.shapeKind === "group" ? "folder of shapes" : (d.row.shapeKind ? d.row.shapeKind : ""))
                    onClicked: d.backend.setShapeEnabled(d.row.id, d.st.enabled === false)
                }
                IconBtn {
                    id: propShapeAdd
                    objectName: "propShapeAdd_" + d.row.id
                    visible: !!d.row.canAddShape
                    iconPath: "Params/Add_Element"
                    tip: "Add a shape, a fill, a stroke, a folder... to this folder"
                    onClicked: d.panel.openShapeMenu(propShapeAdd, d.row)
                }
                IconBtn {
                    visible: !!d.row.canRemoveShape
                    iconPath: "Params/Remove"
                    tip: "Remove"
                    onClicked: d.backend.removeShape(d.row.id)
                }
                ListAdd {
                    listPath: d.row.listPath ? d.row.listPath : []
                    api: d.row.listApi ? d.row.listApi : []
                }
                SlotButtons {
                    visible: !!d.row.canGen || !!d.row.canMod
                    showGen: !!d.row.canGen
                    showMod: !!d.row.canMod
                }
            }
        }
    }

    // The plus of a list Param (a Switch's inputs, a Shadertoy's uniform parameters, warp
    // pins...): what can be added comes from Autograph's own object for the Param
    // (NativeList.qml), so the button only shows while the Inspector shows the same object.
    component ListAdd: Item {
        id: la
        property var listPath: []
        // What the scripting API can add to this list (Autograph 2027.1): then the Inspector
        // is not needed. Otherwise what NativeList finds on the Inspector's object.
        property var api: []
        readonly property var adders: api.length > 0 ? api : nl.adders
        readonly property int count: adders.length
        visible: count > 0
        implicitWidth: 22 * d.u
        implicitHeight: 22 * d.u
        NativeList {
            id: nl
            path: la.listPath
            owner: d.backend ? d.backend.targetUnique : ""
            docks: d.backend ? d.backend.nativeDocks : []
            serial: d.backend ? d.backend.nativeSerial : 0
        }
        // Add one entry (ids as NativeList gives them); the backend then builds the rows again.
        function run(id) {
            if (("" + id).indexOf("api:") === 0) {
                if (!d.backend.listAdd(d.row.id, id))
                    d.backend.message("This could not be added.")
            } else if (nl.add(id)) {
                d.backend.listChanged()
            } else if (d.backend) {
                d.backend.message("This could not be added" + (nl.problem ? ": " + nl.problem : "."))
            }
        }
        // Test hook: what the plus offers, as JSON.
        function addersJson() { return JSON.stringify({ adders: la.adders, problem: la.api.length > 0 ? "" : nl.problem }) }
        IconBtn {
            id: addBtn
            objectName: "listAdd_" + (d.row ? d.row.id : "")
            anchors.fill: parent
            iconPath: "Params/Add_Element"
            tip: la.count === 1 ? "Add: " + la.adders[0].label : "Add to this list"
            onClicked: {
                if (la.count === 1) {
                    la.run(la.adders[0].id)
                    return
                }
                var entries = []
                for (var i = 0; i < la.adders.length; ++i)
                    entries.push({ label: la.adders[i].label, arg: la.adders[i].id, enabled: true, sep: false })
                d.panel.openListMenu(addBtn, entries, function(id) { la.run(id) })
            }
        }
    }

    // ------------------------------------------------------------------ effect (generator / modifier)
    Component {
        id: effectComp
        Item {
            MouseArea {
                anchors.fill: parent
                onClicked: d.backend.toggleCollapsed(d.row.id)
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 4 + d.indent
                anchors.rightMargin: 6 * d.u
                spacing: 2 * d.u
                Chevron {
                    collapsed: !!d.row.collapsed
                    onClicked: d.backend.toggleCollapsed(d.row.id)
                }
                IconImage {
                    source: d.row.icon ? d.row.icon
                                       : d.appIcons + "Params/" + (d.row.effKind === "gen" ? "Generators_Button" : "Modifiers_Button")
                    sourceSize: Qt.size(16 * d.u, 16 * d.u)
                    color: "transparent"
                    Layout.preferredWidth: 16 * d.u
                    Layout.preferredHeight: 16 * d.u
                }
                UICore.Text {
                    text: d.row.label
                    font.bold: true
                    elide: Text.ElideRight
                    CutTip {}
                    opacity: d.st && d.st.enabled === false ? 0.5 : 1
                    Layout.leftMargin: 4 * d.u
                    Layout.fillWidth: true
                }
                // Presets of this generator / modifier, left of its FX button
                IconBtn {
                    id: rowPresetBtn
                    objectName: "rowPreset_" + d.row.id
                    iconPath: Qt.resolvedUrl("../icons/ap_star.svg")
                    tip: "Presets of this " + (d.row.effKind === "gen" ? "generator" : "modifier") + ": apply one, or save its settings as one"
                    onClicked: d.panel.openRowPresetPopup(rowPresetBtn, d.row.id)
                }
                IconBtn {
                    objectName: "rowFx_" + d.row.id
                    tint: false
                    iconPath: d.st && d.st.enabled === false ? "Modifiers/fx_Off" : "Modifiers/fx_On"
                    tip: "Enable or disable this " + (d.row.effKind === "gen" ? "generator" : "modifier")
                    onClicked: d.backend.setEffectEnabled(d.row.id, d.st.enabled === false)
                }
                IconBtn {
                    iconPath: "Params/Remove"
                    tip: "Remove"
                    onClicked: d.backend.removeEffect(d.row.id)
                }
            }
        }
    }

    // ------------------------------------------------------------------ info
    Component {
        id: infoComp
        Item {
            RowLayout {
                width: parent.width
                height: 26 * d.u
                spacing: 2 * d.u
                Item { Layout.preferredWidth: 26 * d.u + d.indent }
                UICore.Text {
                    text: d.row.label ? d.row.label : ""
                    elide: Text.ElideRight
                    CutTip {}
                    Layout.preferredWidth: Math.max(40 * d.u, d.labelWidth - d.indent)
                }
                // A curve value: open its curve in Autograph's curve editor (in the Outliner,
                // when that is open; else in the Timeline). Right of the names | values line,
                // in the colour of the generator and modifier buttons.
                Rectangle {
                    id: curveBtn
                    objectName: "curveBtn_" + d.row.id
                    signal clicked()
                    visible: !!d.row.curve
                    implicitWidth: curveRow.implicitWidth + 16 * d.u
                    implicitHeight: 22 * d.u
                    radius: 3 * d.u
                    readonly property color baseColor: Qt.lighter(UICore.Theme.lightBackgroundColor, 1.45)
                    color: curveArea.pressed ? Qt.lighter(baseColor, 1.5) : (curveArea.containsMouse ? Qt.lighter(baseColor, 1.25) : baseColor)
                    onClicked: d.backend.openCurveEditor(d.row.id)
                    Row {
                        id: curveRow
                        anchors.centerIn: parent
                        spacing: 6 * d.u
                        IconImage {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 16 * d.u
                            height: 16 * d.u
                            sourceSize: Qt.size(width, height)
                            source: "image://plugin-res/com.leftangle.AppLib/Icons/Timeline/Graph_Editor"
                            color: UICore.Theme.textColor
                        }
                        UICore.Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: "Curve editor"
                        }
                    }
                    MouseArea { id: curveArea; anchors.fill: parent; hoverEnabled: true; onClicked: curveBtn.clicked() }
                    UICore.ToolTip { visible: curveArea.containsMouse; delay: 800; text: "Edit this curve in the curve editor" }
                }
                UICore.Text {
                    visible: !(nativeLoader.item && nativeLoader.item.ok) && !d.row.curve
                    text: infoAdd.count > 0 ? "Empty: the plus adds to it" : (d.row.text ? d.row.text : "")
                    color: UICore.Theme.disabledTextColor
                    elide: Text.ElideRight
                    CutTip {}
                    Layout.fillWidth: true
                }
                Item { visible: (nativeLoader.item && nativeLoader.item.ok) || !!d.row.curve; Layout.fillWidth: true }
                // A value this panel cannot edit: to Autograph's Inspector, with it selected.
                Rectangle {
                    id: inspectorBtn
                    objectName: "inspectorBtn_" + d.row.id
                    visible: !!d.row.toInspector
                    implicitWidth: inspectorRow.implicitWidth + 12 * d.u
                    implicitHeight: 20 * d.u
                    radius: 3 * d.u
                    readonly property color baseColor: Qt.lighter(UICore.Theme.lightBackgroundColor, 1.45)
                    color: inspectorArea.pressed ? Qt.lighter(baseColor, 1.5) : (inspectorArea.containsMouse ? Qt.lighter(baseColor, 1.25) : baseColor)
                    Layout.rightMargin: 6 * d.u
                    Row {
                        id: inspectorRow
                        anchors.centerIn: parent
                        spacing: 5 * d.u
                        IconImage {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 14 * d.u
                            height: 14 * d.u
                            sourceSize: Qt.size(width, height)
                            source: "qrc:/com/leftangle/AppLib/Icons/Panels/Panel_Properties.svg"
                            color: UICore.Theme.textColor
                        }
                        UICore.Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: "Inspector"
                        }
                    }
                    MouseArea { id: inspectorArea; anchors.fill: parent; hoverEnabled: true; onClicked: d.backend.editInInspector(d.row.id) }
                    UICore.ToolTip {
                        visible: inspectorArea.containsMouse
                        delay: 600
                        text: "Edit this value in Autograph's own Inspector: it is selected there, and this panel\nswitches to the Inspector's own view when it sits in it (the 4D button brings it back)"
                    }
                }
                ListAdd {
                    id: infoAdd
                    listPath: d.row.listPath ? d.row.listPath : []
                    api: d.row.listApi ? d.row.listApi : []
                    Layout.rightMargin: 6 * d.u
                }
            }
            // The Param drawn by Autograph's own editors, when the Inspector can supply them.
            Loader {
                id: nativeLoader
                objectName: "nativeLoader"
                x: 12 * d.u + d.indent
                y: 26 * d.u
                width: parent.width - x - 4
                active: !!(d.row.nativePath && d.row.nativePath.length > 0 && d.backend.nativeHost)
                source: active ? "NativeParam.qml" : ""
                onLoaded: {
                    item.path = d.row.nativePath
                    item.owner = Qt.binding(function() { return d.backend.targetUnique })
                    item.host = Qt.binding(function() { return d.backend.nativeHost })
                    item.docks = Qt.binding(function() { return d.backend.nativeDocks })
                    item.serial = Qt.binding(function() { return d.backend.nativeSerial })
                    item.height = Qt.binding(function() { return item.implicitHeight })
                }
            }
            Binding {
                target: d
                property: "extraHeight"
                value: nativeLoader.item && nativeLoader.item.ok ? nativeLoader.item.implicitHeight : 0
            }
            Component.onDestruction: d.extraHeight = 0
        }
    }

    // ------------------------------------------------------------------ value
    Component {
        id: valueComp
        Item {
          // Right click anywhere on the row that is not a control: the value menu.
          MouseArea {
              id: menuArea
              anchors.fill: parent
              acceptedButtons: Qt.RightButton
              onClicked: function(mouse) { d.panel.openValueMenu(menuArea, d.row, mouse.x, mouse.y) }
          }
          // The code editor of a text value (a Shadertoy's source code) sits below the row.
          Loader {
              id: codeLoader
              objectName: "codeLoader"
              active: d.row.editor === "code"
              x: 26 * d.u + d.indent
              y: 26 * d.u
              width: parent.width - x - 6 * d.u
              height: item ? item.boxHeight : 0
              sourceComponent: codeEditor
          }
          Binding {
              target: d
              property: "extraHeight"
              value: codeLoader.item ? codeLoader.item.boxHeight + 4 * d.u : 0
          }
          Component.onDestruction: d.extraHeight = 0
          RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 26 * d.u
            spacing: 3 * d.u

            KeyButton {
                objectName: "keyBtn_" + d.row.id
                Layout.leftMargin: 4 * d.u
                shown: !!d.row.canKey && !d.hasGen
                keyState: d.st && d.st.key ? d.st.key : 0
                onPaintBegin: d.panel.keyPaintBegin(d.row.id)
                onPaintMove: function(wx, wy) { d.panel.keyPaintMove(wx, wy) }
                onPaintEnd: d.panel.keyPaintEnd()
                onJump: function(direction) { d.backend.gotoKey(d.row.id, direction) }
            }

            // Name, with an arrow on its left that folds away what hangs below the value: its
            // generator and modifiers, or the dimensions of a separated value.
            RowLayout {
                spacing: 0
                Layout.leftMargin: d.indent
                Layout.preferredWidth: Math.max(40 * d.u, d.labelWidth - d.indent)
                Layout.maximumWidth: Math.max(40 * d.u, d.labelWidth - d.indent)
                Chevron {
                    Layout.preferredWidth: 14 * d.u
                    opacity: d.row.hasKids ? 1 : 0
                    enabled: !!d.row.hasKids
                    collapsed: !!d.row.collapsed
                    onClicked: d.backend.toggleCollapsed(d.row.id)
                }
                UICore.Text {
                    text: d.row.label
                    elide: Text.ElideRight
                    color: d.st && d.st.mixed ? UICore.Theme.mainYellowColor : UICore.Theme.textColor
                    Layout.fillWidth: true
                    CutTip { note: d.st && d.st.mixed ? "The selected items have different values" : "" }
                    // the name selects the value
                    MouseArea {
                        width: Math.min(parent.width, parent.implicitWidth) + 6
                        height: parent.height
                        onClicked: function(mouse) { d.panel.selectRow(d.row.id, (mouse.modifiers & Qt.ControlModifier) !== 0) }
                    }
                }
            }

            Loader {
                Layout.fillWidth: true
                Layout.fillHeight: true
                sourceComponent: d.row.separated ? separatedSummary
                               : d.row.editor === "num" ? numEditor
                               : d.row.editor === "bool" ? boolEditor
                               : d.row.editor === "seg" ? segEditor
                               : d.row.editor === "channels" ? channelsEditor
                               : d.row.editor === "choice" ? choiceEditor
                               : d.row.editor === "layerRef" ? layerRefEditor
                               : d.row.editor === "code" ? codeSummary
                               : stringEditor
            }

            // Channels: show or hide the single checkboxes (the same as the arrow by the name)
            IconBtn {
                objectName: "channelsFold"
                visible: d.row.editor === "channels"
                iconPath: d.row.collapsed ? "Params/Unified" : "Params/Separated"
                tip: d.row.collapsed ? "Show the channels as single rows, with their keyframe, generator and modifier buttons"
                                     : "Hide the single rows"
                onClicked: d.backend.toggleCollapsed(d.row.id)
            }
            IconBtn {
                id: dimBtn
                visible: d.row.editor !== "channels"
                shown: !!d.row.canDim
                iconPath: !d.st || d.st.mode === 0 ? "Params/Unified" : (d.st.mode === 1 ? "Params/Separated" : "Params/Single")
                tip: "Unified / separated / single value"
                onClicked: d.panel.openDimPopup(dimBtn, d.row.id, d.st ? d.st.mode : 0)
            }
            SlotButtons {
                Layout.rightMargin: 6 * d.u
                showGen: !!d.row.canGen
                showMod: !!d.row.canMod
            }
          }
        }
    }

    // ------------------------------------------------------------------ editors
    // A separated value is edited in the rows below it; its own row only sums it up.
    Component {
        id: separatedSummary
        Item {
            UICore.Text {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                elide: Text.ElideRight
                CutTip {}
                color: UICore.Theme.disabledTextColor
                text: {
                    var vals = d.st && d.st.vals ? d.st.vals : []
                    var k = d.row.scale ? d.row.scale : 1
                    var dec = d.row.decimals !== undefined ? d.row.decimals : 2
                    var out = []
                    for (var i = 0; i < vals.length; ++i)
                        out.push((vals[i] * k).toFixed(dec))
                    return out.join("   ") + (d.row.suffix ? " " + d.row.suffix : "")
                }
            }
        }
    }
    Component {
        id: numEditor
        RowLayout {
            spacing: 4 * d.u
            // Colour swatch: click opens the colour picker.
            Rectangle {
                id: swatch
                objectName: "colorSwatch"
                visible: !!d.row.isColor
                Layout.preferredWidth: 26 * d.u
                Layout.preferredHeight: 18 * d.u
                radius: 2 * d.u
                border.width: 1
                border.color: swatchArea.containsMouse ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
                color: d.st && d.st.vals && d.st.vals.length >= 3
                       ? Qt.rgba(Math.min(1, Math.max(0, d.st.vals[0])), Math.min(1, Math.max(0, d.st.vals[1])),
                                 Math.min(1, Math.max(0, d.st.vals[2])), 1)
                       : "transparent"
                MouseArea {
                    id: swatchArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: d.panel.openColorPicker(swatch, d.row, d.st && d.st.vals ? d.st.vals : [])
                }
            }
            Repeater {
                model: (d.row.nd > 1 && d.st && d.st.mode !== 2) ? d.row.nd : 1
                RowLayout {
                    id: fieldCell
                    required property int index
                    spacing: 3 * d.u
                    Layout.fillWidth: true
                    UICore.Text {
                        readonly property string dimLabel: d.row.dimLabels && d.row.dimLabels[fieldCell.index]
                                                           ? d.row.dimLabels[fieldCell.index] : ""
                        visible: dimLabel !== "" && (d.row.nd > 1 ? !!d.st && d.st.mode !== 2 : true)
                        text: dimLabel + "."
                        font.bold: true
                    }
                    NumField {
                        row: d.row
                        st: d.st
                        dim: fieldCell.index
                        backend: d.backend
                        fieldColor: d.panel ? d.panel.fieldColor : "#1b1b1b"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 22 * d.u
                    }
                }
            }
        }
    }

    Component {
        id: boolEditor
        Item {
            Rectangle {
                id: box
                anchors.verticalCenter: parent.verticalCenter
                width: 20 * d.u
                height: 20 * d.u
                radius: 4 * d.u
                readonly property bool on: !!(d.st && d.st.vals && d.st.vals[0])
                enabled: !d.hasGen
                opacity: enabled ? 1 : 0.5
                color: on ? UICore.Style.checkbox_checked_background_color : (d.panel ? d.panel.controlColor : "#3a3a3a")
                border.width: 1
                border.color: boxArea.containsMouse ? UICore.Theme.textColor : UICore.Style.checkbox_border_color
                IconImage {
                    anchors.centerIn: parent
                    visible: box.on
                    source: "image://plugin-res/com.leftangle.UICore/Icons/Controls/Checked"
                    sourceSize: Qt.size(14 * d.u, 14 * d.u)
                    color: "transparent"
                }
                MouseArea {
                    id: boxArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: d.backend.setValue(d.row.id, 0, !(d.st && d.st.stored && d.st.stored[0]))
                }
            }
        }
    }

    Component {
        id: segEditor
        Row {
            spacing: 0
            Repeater {
                model: d.row.options ? d.row.options : []
                Rectangle {
                    id: seg
                    required property var modelData
                    readonly property bool on: !!(d.st && d.st.vals) && d.st.vals[0] === modelData.value
                    width: 78 * d.u
                    height: 22 * d.u
                    anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                    color: on ? UICore.Theme.highlightColor : (d.panel ? d.panel.controlColor : "#3a3a3a")
                    UICore.Text {
                        anchors.centerIn: parent
                        text: seg.modelData.label
                        font.bold: seg.on
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: if (!seg.on) d.backend.setValue(d.row.id, 0, seg.modelData.value)
                    }
                }
            }
        }
    }

    // Red / Green / Blue / Alpha as buttons side by side. A button
    // is the channel's checkbox; one that is keyed or driven by a generator / modifier has a
    // coloured edge, and its own row is below (unfold the row).
    Component {
        id: channelsEditor
        RowLayout {
            spacing: 3 * d.u
            Repeater {
                model: d.row.chans ? d.row.chans.length : 0
                Rectangle {
                    id: chan
                    required property int index
                    readonly property var info: d.st && d.st.chans && index < d.st.chans.length ? d.st.chans[index] : ({})
                    readonly property bool on: !!info.on
                    objectName: "channel_" + d.row.id + "_" + index
                    Layout.fillWidth: true
                    Layout.maximumWidth: 86 * d.u
                    Layout.minimumWidth: 20 * d.u
                    Layout.preferredWidth: chanText.implicitWidth + 22 * d.u
                    Layout.preferredHeight: 20 * d.u
                    Layout.alignment: Qt.AlignVCenter
                    color: on ? (chanArea.containsMouse ? Qt.lighter(UICore.Theme.highlightColor, 1.15) : UICore.Theme.highlightColor)
                              : (chanArea.containsMouse ? Qt.lighter(d.panel ? d.panel.controlColor : "#3a3a3a", 1.25)
                                                        : (d.panel ? d.panel.controlColor : "#3a3a3a"))
                    border.width: info.driven || info.key ? 1 : 0
                    border.color: info.driven ? UICore.Style.param_modifier_button_with_modifiers_border_color : "#d04040"
                    UICore.Text {
                        id: chanText
                        anchors.centerIn: parent
                        width: Math.min(implicitWidth, parent.width - 4 * d.u)
                        elide: Text.ElideRight
                        text: d.row.chans[chan.index].label
                        color: chan.info.mixed ? UICore.Theme.mainYellowColor : (chan.on ? "white" : UICore.Theme.textColor)
                    }
                    MouseArea {
                        id: chanArea
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: d.backend.setChannel(d.row.id, chan.index, !chan.info.stored)
                    }
                    UICore.ToolTip {
                        visible: chanArea.containsMouse && (!!chan.info.driven || !!chan.info.key || !!chan.info.mixed)
                        delay: 500
                        text: chan.info.mixed ? "The selected items have different values"
                              : (chan.info.driven ? "Driven by a generator or modifier: unfold the row to see it" : "Has keyframes: unfold the row to see them")
                    }
                }
            }
            Item { Layout.fillWidth: true }
        }
    }

    Component {
        id: choiceEditor
        Item {
            Rectangle {
                id: choiceBox
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 22 * d.u
                radius: 3 * d.u
                color: choiceHover.hovered ? Qt.lighter(d.panel ? d.panel.fieldColor : "#1b1b1b", 1.4) : (d.panel ? d.panel.fieldColor : "#1b1b1b")
                readonly property string current: d.st && d.st.vals ? String(d.st.vals[0]) : ""
                readonly property string currentLabel: {
                    var list = d.row.choices ? d.row.choices : []
                    for (var i = 0; i < list.length; ++i)
                        if (list[i].id === current && !list[i].sep)
                            return list[i].label
                    return current
                }
                HoverHandler { id: choiceHover }
                UICore.Text {
                    anchors.left: parent.left
                    anchors.right: arrow.left
                    anchors.leftMargin: 8 * d.u
                    anchors.verticalCenter: parent.verticalCenter
                    text: choiceBox.currentLabel
                    elide: Text.ElideRight
                    CutTip {}
                    color: d.st && d.st.mixed ? UICore.Theme.mainYellowColor : UICore.Theme.textColor
                }
                Chevron {
                    id: arrow
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    enabled: false
                }
                MouseArea {
                    id: choiceArea
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton)
                            d.panel.openValueMenu(choiceArea, d.row, mouse.x, mouse.y)
                        else
                            d.panel.openChoicePopup(choiceBox, d.row, choiceBox.current)
                    }
                }
            }
        }
    }

    // New Parent (Parenting group): the layer the selected layers follow instead of the one
    // they are listed under in the Outliner. Click or the list button: the composition's layers;
    // a layer dragged from the Timeline or the Outliner onto the field sets it as well.
    Component {
        id: layerRefEditor
        Item {
            Rectangle {
                id: refBox
                objectName: d.row.linkCtl ? "linkField_" + d.row.id : "newParentField"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 22 * d.u
                radius: 3 * d.u
                readonly property bool on: !!(d.st && d.st.on)
                color: refHover.hovered ? Qt.lighter(d.panel ? d.panel.fieldColor : "#1b1b1b", 1.4) : (d.panel ? d.panel.fieldColor : "#1b1b1b")
                HoverHandler { id: refHover }
                UICore.Text {
                    anchors.left: parent.left
                    anchors.right: pickBtn.left
                    anchors.leftMargin: 8 * d.u
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight
                    CutTip {}
                    text: !d.st ? ""
                          : d.st.mixed ? "(differs between the selected layers)"
                          : refBox.on ? (d.st.text ? d.st.text : "None")
                          : (d.st.tree ? "Follows " + d.st.tree : "No parent")
                    color: d.st && d.st.mixed ? UICore.Theme.mainYellowColor
                           : (refBox.on && d.st.text ? UICore.Theme.textColor : UICore.Theme.disabledTextColor)
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: d.panel.openLinkPopup(refBox, d.row.id, d.row.linkCtl ? "Link this layer" : "")
                }
                IconBtn {
                    id: pickBtn
                    anchors.right: parent.right
                    anchors.rightMargin: 2 * d.u
                    anchors.verticalCenter: parent.verticalCenter
                    iconPath: d.row.linkCtl ? "Params/Link_OFF" : "Timeline/Parenting"
                    tip: d.row.linkCtl ? "Choose the layer (or drag a layer from the Timeline or the Outliner here)"
                                       : "Choose the layer to follow (or drag a layer from the Timeline or the Outliner here)"
                    onClicked: d.panel.openLinkPopup(refBox, d.row.id, d.row.linkCtl ? "Link this layer" : "")
                }
                DropArea {
                    id: refDrop
                    anchors.fill: parent
                    function isLayers(drag) {
                        return drag.keys.indexOf("FrontendObjectTreeNodeListMimeTypeKey") >= 0 || drag.keys.indexOf("application/x-ag4d-layers") >= 0
                    }
                    onEntered: function(drag) { drag.accepted = isLayers(drag) }
                    onDropped: function(drop) {
                        if (!isLayers(drop))
                            return
                        drop.accepted = true
                        d.backend.dropNewParent(d.row.id)
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    visible: refDrop.containsDrag
                    color: "transparent"
                    radius: 3 * d.u
                    border.width: 2
                    border.color: UICore.Theme.highlightColor
                }
            }
        }
    }

    // A text value that holds code: the row itself only says how long it is.
    Component {
        id: codeSummary
        Item {
            UICore.Text {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                elide: Text.ElideRight
                CutTip {}
                color: UICore.Theme.disabledTextColor
                readonly property int lines: d.st && d.st.vals ? String(d.st.vals[0]).split("\n").length : 0
                text: d.hasGen ? "Driven by " + d.st.gen
                               : lines + (lines === 1 ? " line" : " lines") + "  ·  Ctrl + Enter applies"
            }
        }
    }

    // The editor of such a value: several lines in a fixed-width font, scrolled, with a grip
    // along its lower edge that changes its height (the backend keeps the height per Param
    // name, in the workspace). The text is applied when the editor loses the focus and on
    // Ctrl + Enter; Tab types four spaces.
    Component {
        id: codeEditor
        Item {
            id: codeBox
            objectName: "codeBox"
            property real boxHeight: d.backend.codeHeight(d.row.codeKey ? d.row.codeKey : "") * d.u
            readonly property real grip: 7 * d.u
            readonly property string current: d.st && d.st.stored ? String(d.st.stored[0]) : ""
            function commit() {
                if (area.text !== current)
                    d.backend.setValue(d.row.id, 0, area.text)
            }
            Rectangle {
                id: codeFrame
                anchors.fill: parent
                anchors.bottomMargin: codeBox.grip
                color: d.panel ? d.panel.fieldColor : "#1b1b1b"
                border.width: 1
                border.color: area.activeFocus ? UICore.Theme.highlightColor : (d.panel ? d.panel.controlColor : "#3a3a3a")
                radius: 2 * d.u
                Flickable {
                    id: codeFlick
                    anchors.fill: parent
                    anchors.margins: 4 * d.u
                    clip: true
                    contentWidth: area.contentWidth + 8 * d.u
                    contentHeight: area.contentHeight + 8 * d.u
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { }
                    ScrollBar.horizontal: ScrollBar { }
                    TextEdit {
                        id: area
                        objectName: "codeArea"
                        width: Math.max(codeFlick.width, contentWidth)
                        height: Math.max(codeFlick.height, contentHeight)
                        color: UICore.Theme.textColor
                        selectionColor: UICore.Theme.highlightColor
                        selectedTextColor: "white"
                        font.family: Qt.platform.os === "osx" ? "Menlo" : "Consolas"
                        font.pixelSize: Math.round(12 * d.u)
                        tabStopDistance: 4 * font.pixelSize * 0.6
                        wrapMode: TextEdit.NoWrap
                        textFormat: TextEdit.PlainText
                        selectByMouse: true
                        readOnly: d.hasGen
                        Binding {
                            target: area
                            property: "text"
                            when: !area.activeFocus
                            value: d.st && d.st.vals ? String(d.st.vals[0]) : ""
                            restoreMode: Binding.RestoreNone
                        }
                        onActiveFocusChanged: if (!activeFocus) codeBox.commit()
                        Keys.onPressed: function(event) {
                            if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) {
                                codeBox.commit()
                                event.accepted = true
                            } else if (event.key === Qt.Key_Tab) {
                                area.insert(area.cursorPosition, "    ")
                                event.accepted = true
                            }
                        }
                        // keep the cursor in view while typing
                        onCursorRectangleChanged: {
                            var r = cursorRectangle
                            if (r.y < codeFlick.contentY)
                                codeFlick.contentY = r.y
                            else if (r.y + r.height > codeFlick.contentY + codeFlick.height)
                                codeFlick.contentY = r.y + r.height - codeFlick.height
                            if (r.x < codeFlick.contentX)
                                codeFlick.contentX = r.x
                            else if (r.x + r.width > codeFlick.contentX + codeFlick.width)
                                codeFlick.contentX = r.x + r.width - codeFlick.width
                        }
                    }
                }
            }
            // the grip: drag it up or down to change the editor's height
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 2 * d.u
                width: 36 * d.u
                height: Math.max(2, Math.round(2 * d.u))
                radius: height / 2
                color: gripArea.containsMouse || gripArea.pressed ? UICore.Theme.textColor : (d.panel ? d.panel.controlColor : "#3a3a3a")
            }
            MouseArea {
                id: gripArea
                objectName: "codeGrip"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: codeBox.grip
                hoverEnabled: true
                preventStealing: true
                cursorShape: Qt.SizeVerCursor
                property real startY: 0
                property real startH: 0
                onPressed: function(mouse) {
                    startY = mapToItem(null, mouse.x, mouse.y).y
                    startH = codeBox.boxHeight
                }
                onPositionChanged: function(mouse) {
                    if (!pressed)
                        return
                    var y = mapToItem(null, mouse.x, mouse.y).y
                    codeBox.boxHeight = Math.max(80 * d.u, Math.min(2000 * d.u, startH + (y - startY)))
                }
                onReleased: d.backend.setCodeHeight(d.row.codeKey ? d.row.codeKey : "", codeBox.boxHeight / d.u)
            }
        }
    }

    Component {
        id: stringEditor
        Item {
            UICore.TextLineInput {
                id: input
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 22 * d.u
                enabled: !d.hasGen
                readonly property string current: d.st && d.st.stored ? String(d.st.stored[0]) : ""
                Binding {
                    target: input
                    property: "text"
                    when: !input.activeFocus
                    value: d.st && d.st.vals ? String(d.st.vals[0]) : ""
                    restoreMode: Binding.RestoreNone
                }
                onEditingFinished: if (text !== current) d.backend.setValue(d.row.id, 0, text)
            }
        }
    }
}
