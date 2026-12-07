// Tool Settings panel: the settings of the viewer's tools in a compact panel with tabs.
//
// Selected / Color / Text / Anchor show the option controls of a viewer tool. Those controls are
// Autograph's own QML items (backend.controls: objectName -> item, only of the tool that is
// active); this file reads their properties and calls click() on them. Align is our own: it
// calls backend.align(op). See tp_backend.py.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "toolPanelRoot"

    property QtObject backend: null
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    readonly property color cardColor: UICore.Theme.lightBackgroundColor
    readonly property color fieldColor: Qt.darker(cardColor, 1.55)
    readonly property color tabColor: Qt.lighter(cardColor, 1.45)

    readonly property var ctl: backend ? backend.controls : ({})
    readonly property string tool: backend ? backend.activeTool : ""
    property string notice: ""

    // Which viewer tool a tab's settings belong to ("" = none: the tab is our own), and the
    // end of that tool button's icon url, by which the button is recognised.
    readonly property var tabTool: ({ selected: "select", color: "pen", text: "text", anchor: "select", align: "" })
    readonly property var toolIcon: ({ select: "Select_Move", pen: "Pen_Tool", text: "Text_Tool", layout: "Layout_Tool", motion: "Motion_Lines" })
    readonly property var toolName: ({ select: "Transform", pen: "Pen", text: "Text", layout: "Layout", motion: "Motion Path" })

    color: UICore.Theme.windowBackgroundColor
    clip: true

    Binding { target: root.backend; property: "active"; value: root.visible }

    function c(name) { return ctl && ctl[name] ? ctl[name] : null }

    // The viewer's button of a tool, found by its icon.
    function toolButton(kind) {
        var list = backend ? backend.toolButtons : []
        var want = toolIcon[kind]
        for (var i = 0; want && i < list.length; ++i)
            if (list[i] && ("" + list[i].icon.source).indexOf(want) >= 0)
                return list[i]
        return null
    }

    // Make a viewer tool the active one. True when its controls are there afterwards.
    function activate(kind) {
        if (!kind || tool === kind)
            return true
        var b = toolButton(kind)
        if (!b) {
            notice = "The viewer's " + toolName[kind] + " tool was not found. Is a Viewer panel open?"
            return false
        }
        b.click()
        backend.refreshNow()
        return backend.activeTool === kind
    }

    // Click one of the active tool's own option controls (after making sure that tool is the active
    // one).
    function press(kind, name) {
        if (!activate(kind))
            return
        var o = c(name)
        if (o && o.enabled)
            o.click()
    }

    // Choose a tab; when the panel follows the tools, the viewer's tool for that tab is activated
    // too.
    function setTab(id) {
        backend.tab = id
        if (backend.follow && !backend.locked && tabTool[id])
            activate(tabTool[id])
    }

    // The tab follows the tool chosen in the viewer.
    onToolChanged: {
        if (!backend || !backend.follow || backend.locked)
            return
        var want = tool === "pen" ? "color" : tool === "text" ? "text" : tool === "layout" ? "align" : tool === "select" ? "selected" : ""
        if (want !== "" && tabTool[backend.tab] !== tool && backend.tab !== want)
            backend.tab = want
    }

    Connections {
        target: root.backend
        function onMessage(text) { root.notice = text; noticeTimer.restart() }
    }
    Timer { id: noticeTimer; interval: 5000; onTriggered: root.notice = "" }

    // ------------------------------------------------------------------ small parts

    // A tab title; a click chooses the tab (setTab).
    component Tab: Rectangle {
        id: tabItem
        property string tabId: ""
        property alias text: tabText.text
        readonly property bool current: root.backend && root.backend.tab === tabId
        objectName: "tab_" + tabId
        implicitWidth: tabText.implicitWidth + 16 * root.u
        implicitHeight: 22 * root.u
        color: current ? UICore.Theme.highlightColor : (tabArea.containsMouse ? Qt.lighter(root.tabColor, 1.25) : root.tabColor)
        UICore.Text {
            id: tabText
            anchors.centerIn: parent
            font.bold: true
            color: tabItem.current ? "white" : UICore.Theme.textColor
        }
        MouseArea { id: tabArea; anchors.fill: parent; hoverEnabled: true; onClicked: root.setTab(tabItem.tabId) }
    }

    // The bold label column of a settings row.
    component Label: UICore.Text {
        Layout.preferredWidth: 134 * root.u
        elide: Text.ElideRight
        font.bold: true
    }

    // A button of ours with one of Autograph's icons in its own colours.
    component OpButton: IconBtn {
        property string op: ""
        tint: false
        implicitWidth: 24 * root.u
        implicitHeight: 22 * root.u
        onClicked: root.backend.align(op)
    }

    // A push button that presses a native control of a viewer tool.
    component NativePush: IconBtn {
        property string kind: "select"
        property string name: ""
        readonly property QtObject target: root.c(name)
        enabled: root.tool !== kind || (target !== null && target.enabled)
        onClicked: root.press(kind, name)
    }

    // A switch that mirrors a checkable native control.
    component NativeToggle: Rectangle {
        id: tog
        property string kind: "select"
        property string name: ""
        property string label: ""
        property string iconPath: ""
        property string tip: ""
        readonly property QtObject target: root.c(name)
        readonly property bool on: target !== null && !!target.checked
        implicitHeight: 22 * root.u
        implicitWidth: togRow.implicitWidth + 12 * root.u
        radius: 2 * root.u
        color: on ? Qt.darker(UICore.Theme.highlightColor, 1.35) : (togArea.containsMouse ? Qt.lighter(root.tabColor, 1.2) : root.tabColor)
        opacity: root.tool === kind ? 1 : 0.55
        RowLayout {
            id: togRow
            anchors.centerIn: parent
            spacing: 5 * root.u
            IconImage {
                visible: tog.iconPath !== ""
                source: tog.iconPath !== "" ? root.appIcons + tog.iconPath : ""
                sourceSize: Qt.size(14 * root.u, 14 * root.u)
                color: UICore.Theme.textColor
            }
            UICore.Text { text: tog.label; visible: tog.label !== "" }
        }
        MouseArea { id: togArea; anchors.fill: parent; hoverEnabled: true; onClicked: root.press(tog.kind, tog.name) }
        UICore.ToolTip { visible: togArea.containsMouse && tog.tip !== ""; text: tog.tip; delay: 700 }
    }

    // What a native dropdown is set to. Read only: the tools' dropdowns cannot be set from a plugin.
    component NativeReadout: RowLayout {
        id: ro
        property string name: ""
        property string label: ""
        readonly property QtObject target: root.c(name)
        spacing: 6 * root.u
        Label { text: ro.label }
        Rectangle {
            Layout.preferredWidth: 150 * root.u
            Layout.preferredHeight: 20 * root.u
            color: root.fieldColor
            border.width: 1
            border.color: UICore.Theme.outlineColor
            UICore.Text {
                anchors.fill: parent
                anchors.leftMargin: 6 * root.u
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                color: UICore.Theme.disabledTextColor
                text: ro.target ? "" + ro.target.currentText : "—"
            }
        }
    }

    // A dropdown of ours (the Align tab's frame and edge).
    component Choice: Rectangle {
        id: ch
        property var options: []            // [{id, text, icon}]
        property string current: ""
        signal chosen(string id)
        readonly property var currentOption: {
            for (var i = 0; i < options.length; ++i)
                if (options[i].id === current)
                    return options[i]
            return options.length ? options[0] : ({ id: "", text: "", icon: "" })
        }
        implicitWidth: 132 * root.u
        implicitHeight: 22 * root.u
        color: root.fieldColor
        border.width: 1
        border.color: chArea.containsMouse || chPopup.opened ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
        radius: 2 * root.u
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 6 * root.u
            anchors.rightMargin: 6 * root.u
            spacing: 5 * root.u
            IconImage { source: ch.currentOption.icon ? root.appIcons + ch.currentOption.icon : ""; sourceSize: Qt.size(14 * root.u, 14 * root.u); color: "transparent" }
            UICore.Text { text: ch.currentOption.text; elide: Text.ElideRight; Layout.fillWidth: true }
            Chevron { }
        }
        MouseArea { id: chArea; anchors.fill: parent; hoverEnabled: true; onClicked: chPopup.open() }
        UICore.Popup {
            id: chPopup
            y: ch.height + 1
            width: ch.width
            padding: 2 * root.u
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
            contentItem: Column {
                Repeater {
                    model: ch.options
                    Rectangle {
                        id: opt
                        required property var modelData
                        width: ch.width - 4
                        height: 22 * root.u
                        color: optArea.containsMouse ? UICore.Theme.hoverColor : "transparent"
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6 * root.u
                            spacing: 5 * root.u
                            IconImage { source: opt.modelData.icon ? root.appIcons + opt.modelData.icon : ""; sourceSize: Qt.size(14 * root.u, 14 * root.u); color: "transparent" }
                            UICore.Text { text: opt.modelData.text; Layout.fillWidth: true }
                        }
                        MouseArea { id: optArea; anchors.fill: parent; hoverEnabled: true; onClicked: { chPopup.close(); ch.chosen(opt.modelData.id) } }
                    }
                }
            }
        }
    }

    // The line that says which tool a tab needs, with a button to switch to it.
    component NeedsTool: RowLayout {
        id: nt
        property string kind: "select"
        visible: root.tool !== kind
        spacing: 8 * root.u
        UICore.Text {
            text: "These are the settings of the viewer's " + root.toolName[nt.kind] + " tool."
            color: UICore.Theme.disabledTextColor
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        Rectangle {
            objectName: "activate_" + nt.kind
            implicitWidth: actText.implicitWidth + 14 * root.u
            implicitHeight: 20 * root.u
            radius: 2 * root.u
            color: actArea.containsMouse ? UICore.Theme.highlightColor : root.tabColor
            UICore.Text { id: actText; anchors.centerIn: parent; text: "Use " + root.toolName[nt.kind] + " tool" }
            MouseArea { id: actArea; anchors.fill: parent; hoverEnabled: true; onClicked: root.activate(nt.kind) }
        }
    }

    // A titled block; its children go into the body. The arrow is drawn only (it does not fold).
    component Section: ColumnLayout {
        property alias title: secTitle.text
        default property alias content: secBody.data
        spacing: 6 * root.u
        RowLayout {
            spacing: 6 * root.u
            Chevron { enabled: false }
            UICore.Text { id: secTitle; font: UICore.Theme.panelTitleFont }
        }
        ColumnLayout { id: secBody; spacing: 6 * root.u; Layout.leftMargin: 4 * root.u }
    }

    // Test hook: the anchor menu's entries as the panel sees them.
    function debugAnchor() {
        var out = []
        for (var i = 0; i < anchorSection.entries.length; ++i) {
            var e = anchorSection.entries[i]
            out.push(e.id + ":" + e.entry.checked + ":" + e.entry.checkable + ":" + e.entry.kind)
        }
        return out.join(" ")
    }

    // "LA_1_0::ColorDouble(0.87, 0.7, 0.49, 1)" -> colour
    function parseColor(o) {
        var m = /\(([^)]*)\)/.exec("" + (o ? o.color : ""))
        if (!m)
            return "transparent"
        var p = m[1].split(",")
        if (p.length < 3)
            return "transparent"
        function k(x) { return Math.min(1, Math.max(0, parseFloat(x))) }
        return Qt.rgba(k(p[0]), k(p[1]), k(p[2]), 1)
    }

    // ------------------------------------------------------------------ layout

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 6 * root.u
        spacing: 6 * root.u

        RowLayout {
            spacing: 2 * root.u
            Tab { tabId: "selected"; text: "Selected" }
            Tab { tabId: "color"; text: "Color" }
            Tab { tabId: "text"; text: "Text" }
            Tab { tabId: "anchor"; text: "Anchor" }
            Tab { tabId: "align"; text: "Align" }
            Item { Layout.fillWidth: true }
            IconBtn {
                objectName: "followButton"
                iconPath: Qt.resolvedUrl("icons/tp_follow.svg")
                lit: root.backend.follow
                litColor: UICore.Theme.highlightColor
                tip: root.backend.follow ? "Linked to the viewer: the tab follows the tool chosen there, and choosing a tab switches the tool.\nClick to unlink."
                                         : "Not linked to the viewer's tool. Click to link."
                onClicked: root.backend.follow = !root.backend.follow
            }
            IconBtn {
                objectName: "lockButton"
                iconPath: root.backend.locked ? "Layer/Lock" : "Layer/Unlock"
                lit: root.backend.locked
                litColor: UICore.Theme.mainYellowColor
                tip: root.backend.locked ? "This tab is locked: it stays whatever tool is chosen in the viewer. Click to unlock."
                                         : "Lock this tab"
                onClicked: root.backend.locked = !root.backend.locked
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: root.cardColor
            clip: true

            Flickable {
                id: flick
                anchors.fill: parent
                anchors.margins: 8 * root.u
                contentWidth: width
                contentHeight: body.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: flick.contentHeight > flick.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }

                ColumnLayout {
                    id: body
                    width: flick.width - 10 * root.u
                    spacing: 10 * root.u

                    UICore.Text {
                        visible: !root.backend.hasViewer
                        text: "No Viewer panel was found in this workspace. The viewer's tools live there."
                        color: UICore.Theme.mainYellowColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }

                    // ---------------------------------------------------------- Selected
                    Section {
                        visible: root.backend.tab === "selected"
                        title: "Selected"
                        // the viewer's tools
                        RowLayout {
                            spacing: 2 * root.u
                            Label { text: "Viewer Tool" }
                            Repeater {
                                model: root.backend.toolButtons
                                Rectangle {
                                    id: tb
                                    required property var modelData
                                    visible: !!modelData && modelData.visible
                                    implicitWidth: 26 * root.u
                                    implicitHeight: 22 * root.u
                                    radius: 2 * root.u
                                    color: modelData && modelData.checked ? Qt.darker(UICore.Theme.highlightColor, 1.35)
                                                                           : (tbArea.containsMouse ? Qt.lighter(root.tabColor, 1.2) : "transparent")
                                    IconImage {
                                        anchors.centerIn: parent
                                        source: tb.modelData ? tb.modelData.icon.source : ""
                                        sourceSize: Qt.size(16 * root.u, 16 * root.u)
                                        color: "transparent"
                                    }
                                    MouseArea {
                                        id: tbArea
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        onClicked: { tb.modelData.click(); root.backend.refreshNow() }
                                    }
                                }
                            }
                        }
                        NeedsTool { kind: "select"; Layout.fillWidth: true }
                        RowLayout {
                            spacing: 4 * root.u
                            Label { text: "Snapping" }
                            NativeToggle { name: "Transform2DToolUI_snapToPixels"; label: "Pixels"; tip: "Snap positions to whole pixels" }
                            NativeToggle {
                                id: angleSnap
                                name: "Transform2DToolUI_angleSnap"
                                label: "Angle " + (target ? Math.round(target.value) + "°" : "")
                                tip: "Snap rotations to steps of this angle (the angle itself is set in the viewer's toolbar)"
                                // a ToggableSpinBox: its switch is the inner button
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: if (root.activate("select") && angleSnap.target) angleSnap.target.button.click()
                                }
                            }
                        }
                        RowLayout {
                            spacing: 2 * root.u
                            Label { text: "Keyframes" }
                            NativePush { name: "goToPrevButton"; iconPath: "Params/Keyframe_Previous"; tip: "Go to the previous keyframe of the transform" }
                            NativePush { name: "setOrRemoveKeyButton"; iconPath: "Params/Keyframe_Non_Existing"; tip: "Set or remove a keyframe on the transform at the current time" }
                            NativePush { name: "goToNextButton"; iconPath: "Params/Keyframe_Next"; tip: "Go to the next keyframe of the transform" }
                            Item { Layout.preferredWidth: 8 * root.u }
                            NativePush { name: "removeAnimationButton"; iconPath: "Params/Keyframe_Trash"; tip: "Remove the transform's animation" }
                            NativePush { name: "resetToDefault"; iconPath: "Timeline/ResetTime_Offset"; tip: "Reset the transform" }
                        }
                        GridLayout {
                            columns: width > 520 * root.u ? 2 : 1
                            columnSpacing: 20 * root.u
                            rowSpacing: 4 * root.u
                            Layout.fillWidth: true
                            NativeReadout { name: "Transform2DToolUI_rotateSkew"; label: "Widget Mode" }
                            NativeReadout { name: "Transform2DToolUI_space"; label: "Transform Space" }
                            NativeReadout { name: "Transform2DToolUI_uniScaling"; label: "Scaling" }
                            NativeReadout { name: "Transform2DToolUI_scalingAnchor"; label: "Scale From" }
                            NativeReadout { name: "Transform2DToolUI_selection"; label: "Selection Method" }
                        }
                        UICore.Text {
                            text: "The five dropdowns can only be changed in the viewer's toolbar: Autograph does not let a panel set them."
                            color: UICore.Theme.disabledTextColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }

                    // ---------------------------------------------------------- Color
                    Section {
                        visible: root.backend.tab === "color"
                        title: "Color"
                        NeedsTool { kind: "pen"; Layout.fillWidth: true }
                        RowLayout {
                            spacing: 6 * root.u
                            Label { text: "Fill Color" }
                            Rectangle {
                                objectName: "fillSwatch"
                                implicitWidth: 46 * root.u
                                implicitHeight: 20 * root.u
                                border.width: 1
                                border.color: fillArea.containsMouse ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
                                color: root.parseColor(root.c("ShapeToolUI_fillColor"))
                                MouseArea {
                                    id: fillArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onClicked: if (root.activate("pen") && root.c("ShapeToolUI_fillColor")) root.c("ShapeToolUI_fillColor").openDialog()
                                }
                                UICore.ToolTip { visible: fillArea.containsMouse; text: "Fill colour of new shapes. Opens Autograph's colour dialog."; delay: 700 }
                            }
                            Item { Layout.preferredWidth: 14 * root.u }
                            Label { text: "Stroke Color"; Layout.preferredWidth: 84 * root.u }
                            Rectangle {
                                objectName: "strokeSwatch"
                                implicitWidth: 46 * root.u
                                implicitHeight: 20 * root.u
                                border.width: 1
                                border.color: strokeArea.containsMouse ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
                                color: root.parseColor(root.c("ShapeToolUI_strokeColor"))
                                MouseArea {
                                    id: strokeArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onClicked: if (root.activate("pen") && root.c("ShapeToolUI_strokeColor")) root.c("ShapeToolUI_strokeColor").openDialog()
                                }
                                UICore.ToolTip { visible: strokeArea.containsMouse; text: "Stroke colour of new shapes. Opens Autograph's colour dialog."; delay: 700 }
                            }
                        }
                        RowLayout {
                            spacing: 6 * root.u
                            Label { text: "Stroke Width" }
                            UICore.Text {
                                text: root.c("ShapeToolUI_strokeWidth") ? Number(root.c("ShapeToolUI_strokeWidth").value).toFixed(1) + " px" : "—"
                                color: UICore.Theme.disabledTextColor
                            }
                        }
                        RowLayout {
                            spacing: 4 * root.u
                            Label { text: "Editing" }
                            // "rippple" (sic) is Autograph's own objectName
                            NativeToggle { kind: "pen"; name: "ShapeToolUI_rippple"; label: "Ripple Edit" }
                            NativeToggle { kind: "pen"; name: "ShapeToolUI_showXform"; label: "Transform Box"; tip: "Show the transform box of the selected points" }
                            NativeToggle { kind: "pen"; name: "ShapeToolUI_reverse"; label: "Reverse Points" }
                        }
                        GridLayout {
                            columns: width > 520 * root.u ? 2 : 1
                            columnSpacing: 20 * root.u
                            rowSpacing: 4 * root.u
                            Layout.fillWidth: true
                            NativeReadout { name: "ShapeToolUI_newShapeOption"; label: "New Shape" }
                            NativeReadout { name: "ShapeToolUI_addShapeOption"; label: "Add To" }
                            NativeReadout { name: "ShapeToolUI_booleanOp"; label: "Combine" }
                            NativeReadout { name: "ShapeToolUI_featherEnabled"; label: "Feather" }
                        }
                    }

                    // ---------------------------------------------------------- Text
                    Section {
                        visible: root.backend.tab === "text"
                        title: "Text"
                        NeedsTool { kind: "text"; Layout.fillWidth: true }
                        NativeReadout { name: "TextToolUI_newTextOption"; label: "New Text" }
                        UICore.Text {
                            visible: root.backend.textLayer === ""
                            text: "Select a text layer to see its settings here."
                            color: UICore.Theme.disabledTextColor
                        }
                        // the selected text layer's generator, with Autograph's own editors
                        Loader {
                            id: textNative
                            objectName: "textNative"
                            Layout.fillWidth: true
                            active: root.backend.tab === "text" && root.backend.textLayer !== "" && !!root.backend.nativeHost
                            source: active ? "components/NativeParam.qml" : ""
                            Layout.preferredHeight: item && item.ok ? item.implicitHeight : 0
                            onLoaded: {
                                item.path = ["source"]
                                item.expandAll = true
                                item.owner = Qt.binding(function() { return root.backend.textLayer })
                                item.host = Qt.binding(function() { return root.backend.nativeHost })
                                item.docks = Qt.binding(function() { return root.backend.nativeDocks })
                                item.serial = Qt.binding(function() { return root.backend.toolSerial })
                            }
                        }
                        UICore.Text {
                            visible: root.backend.textLayer !== "" && !(textNative.item && textNative.item.ok)
                            text: root.backend.nativeHost ? "The layer's settings appear when the Inspector shows this layer."
                                                          : "Add the Inspector to the workspace (a hidden tab is enough) to see the layer's settings here."
                            color: UICore.Theme.disabledTextColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }

                    // ---------------------------------------------------------- Anchor
                    Section {
                        id: anchorSection
                        visible: root.backend.tab === "anchor"
                        title: "Anchor"
                        readonly property QtObject menuButton: root.c("Transform2DToolUI_anchorPositioning")
                        // the entries of the Transform tool's anchor menu: three modes, then nine places
                        readonly property var entries: {
                            var out = []
                            var m = menuButton ? menuButton.model : null
                            if (m && m.entries)
                                for (var i = 0; i < m.entries.length; ++i) {
                                    var e = m.entries[i]
                                    if ("" + e.entryID !== "")
                                        out.push({ id: "" + e.entryID, text: "" + e.text, icon: "" + e.icon.source, entry: e })
                                }
                            return out
                        }
                        // The mode in use. The menu's own check marks are not kept exclusive when an
                        // entry is toggled from here, so the last choice is remembered instead.
                        property string chosenMode: ""
                        readonly property string mode: {
                            if (chosenMode !== "")
                                return chosenMode
                            for (var i = 0; i < entries.length; ++i)
                                if (entries[i].entry.checkable && entries[i].entry.checked)
                                    return entries[i].id
                            return ""
                        }
                        // The entry of the anchor menu with this id.
                        function entry(id) {
                            for (var i = 0; i < entries.length; ++i)
                                if (entries[i].id === id)
                                    return entries[i]
                            return null
                        }
                        // Run an entry of the Select tool's anchor menu.
                        function trigger(id) {
                            if (!root.activate("select"))
                                return
                            var e = entry(id)
                            if (!e)
                                return
                            // The three modes are checkable entries: toggle(), not trigger().
                            if (e.entry.checkable) {
                                if (!e.entry.checked)
                                    e.entry.toggle()
                                chosenMode = id
                            } else {
                                e.entry.trigger()
                            }
                        }
                        NeedsTool { kind: "select"; Layout.fillWidth: true }
                        RowLayout {
                            spacing: 4 * root.u
                            Label { text: "Relative To" }
                            Repeater {
                                model: [{ id: "anchorIndividualBbox", text: "Each Layer" }, { id: "anchorSelectionBbox", text: "Selection" }, { id: "anchorComp", text: "Composition" }]
                                Rectangle {
                                    id: am
                                    required property var modelData
                                    readonly property var e: anchorSection.entry(modelData.id)
                                    objectName: "anchorMode_" + modelData.id
                                    implicitWidth: amRow.implicitWidth + 12 * root.u
                                    implicitHeight: 22 * root.u
                                    radius: 2 * root.u
                                    color: anchorSection.mode === modelData.id ? Qt.darker(UICore.Theme.highlightColor, 1.35) : (amArea.containsMouse ? Qt.lighter(root.tabColor, 1.2) : root.tabColor)
                                    RowLayout {
                                        id: amRow
                                        anchors.centerIn: parent
                                        spacing: 5 * root.u
                                        IconImage { source: am.e ? am.e.icon : ""; sourceSize: Qt.size(14 * root.u, 14 * root.u); color: "transparent" }
                                        UICore.Text { text: am.modelData.text }
                                    }
                                    MouseArea { id: amArea; anchors.fill: parent; hoverEnabled: true; onClicked: anchorSection.trigger(am.modelData.id) }
                                    UICore.ToolTip { visible: amArea.containsMouse; text: "Where the nine places below are measured: " + (am.e ? am.e.text : am.modelData.text); delay: 700 }
                                }
                            }
                        }
                        RowLayout {
                            spacing: 6 * root.u
                            Label { text: "Set Anchor Point"; Layout.alignment: Qt.AlignTop }
                            Grid {
                                columns: 3
                                spacing: 2 * root.u
                                Repeater {
                                    model: ["TopLeft", "Top", "TopRight", "Left", "Center", "Right", "BottomLeft", "Bottom", "BottomRight"]
                                    Rectangle {
                                        id: ap
                                        required property string modelData
                                        objectName: "anchor_" + modelData
                                        width: 26 * root.u
                                        height: 24 * root.u
                                        radius: 2 * root.u
                                        color: apArea.containsMouse ? UICore.Theme.highlightColor : root.tabColor
                                        IconImage {
                                            anchors.centerIn: parent
                                            source: root.appIcons + "Transform_Widget/AnchorPoint_" + ap.modelData
                                            sourceSize: Qt.size(16 * root.u, 16 * root.u)
                                            color: "transparent"
                                        }
                                        MouseArea { id: apArea; anchors.fill: parent; hoverEnabled: true; onClicked: anchorSection.trigger(ap.modelData) }
                                        UICore.ToolTip { visible: apArea.containsMouse; text: "Move the anchor point here; the layer stays where it is"; delay: 700 }
                                    }
                                }
                            }
                            Item { Layout.preferredWidth: 14 * root.u }
                            ColumnLayout {
                                Layout.alignment: Qt.AlignTop
                                spacing: 4 * root.u
                                NativeToggle {
                                    name: "Transform2DToolUI_rippleAnchor"
                                    label: "Ripple Anchor"
                                    tip: "When the anchor point moves, also correct the position at every keyframe, so the layer does not move at any of them"
                                }
                                NativeReadout { name: "Transform2DToolUI_anchorPoint"; label: "Several Layers"; }
                            }
                        }
                    }

                    // ---------------------------------------------------------- Align
                    Section {
                        visible: root.backend.tab === "align"
                        title: "Align"
                        GridLayout {
                            columns: width > 520 * root.u ? 2 : 1
                            columnSpacing: 24 * root.u
                            rowSpacing: 6 * root.u
                            Layout.fillWidth: true
                            RowLayout {
                                spacing: 6 * root.u
                                Label { text: "Layout Frame" }
                                Choice {
                                    objectName: "frameChoice"
                                    current: root.backend.frame
                                    options: [{ id: "composition", text: "Composition", icon: "Viewer/Tools/Distribute_Mode_Composition" },
                                              { id: "selection", text: "Selection", icon: "Viewer/Tools/Distribute_Mode_Selection" },
                                              { id: "activeLayer", text: "Active Layer", icon: "Viewer/Tools/Distribute_Mode_Active" }]
                                    onChosen: function(id) { root.backend.frame = id }
                                }
                            }
                            RowLayout {
                                spacing: 6 * root.u
                                Label { text: "Align" }
                                Choice {
                                    objectName: "edgeChoice"
                                    current: root.backend.edge
                                    options: [{ id: "interior", text: "Interior", icon: "Viewer/Tools/Position_Int" },
                                              { id: "exterior", text: "Exterior", icon: "Viewer/Tools/Position_Ext" },
                                              { id: "centered", text: "Centered", icon: "Viewer/Tools/Position_Center" }]
                                    onChosen: function(id) { root.backend.edge = id }
                                }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Align Horizontal" }
                                OpButton { op: "alignLeft"; iconPath: "Viewer/Tools/Align_Left"; tip: "Align to the left of the frame" }
                                OpButton { op: "alignHCenter"; iconPath: "Viewer/Tools/Align_Center_H"; tip: "Align to the horizontal centre of the frame" }
                                OpButton { op: "alignRight"; iconPath: "Viewer/Tools/Align_Right"; tip: "Align to the right of the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Distribute Horizontal" }
                                OpButton { op: "distHSpacing"; iconPath: "Viewer/Tools/Distribute_H__Spacing"; tip: "Equal gaps between the layers, across the frame" }
                                OpButton { op: "distHCenter"; iconPath: "Viewer/Tools/Distribute_H__Center"; tip: "Centres at equal steps across the frame" }
                                OpButton { op: "distHLeft"; iconPath: "Viewer/Tools/Distribute_H__Left"; tip: "Left sides at equal steps across the frame" }
                                OpButton { op: "distHRight"; iconPath: "Viewer/Tools/Distribute_H__Right"; tip: "Right sides at equal steps across the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Align Vertical" }
                                OpButton { op: "alignTop"; iconPath: "Viewer/Tools/Align_Top"; tip: "Align to the top of the frame" }
                                OpButton { op: "alignVCenter"; iconPath: "Viewer/Tools/Align_Center_V"; tip: "Align to the vertical centre of the frame" }
                                OpButton { op: "alignBottom"; iconPath: "Viewer/Tools/Align_Bottom"; tip: "Align to the bottom of the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Distribute Vertical" }
                                OpButton { op: "distVSpacing"; iconPath: "Viewer/Tools/Distribute_V__Spacing"; tip: "Equal gaps between the layers, down the frame" }
                                OpButton { op: "distVCenter"; iconPath: "Viewer/Tools/Distribute_V__Center"; tip: "Centres at equal steps down the frame" }
                                // Autograph names its vertical distribute icons Left / Right
                                OpButton { op: "distVBottom"; iconPath: "Viewer/Tools/Distribute_V__Right"; tip: "Bottom sides at equal steps down the frame" }
                                OpButton { op: "distVTop"; iconPath: "Viewer/Tools/Distribute_V__Left"; tip: "Top sides at equal steps down the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Stack Horizontal" }
                                OpButton { op: "stackLeft"; iconPath: "Viewer/Tools/Stack_Left"; tip: "Side by side from the left of the frame" }
                                OpButton { op: "stackHCenter"; iconPath: "Viewer/Tools/Stack_Center_V"; tip: "Side by side, centred in the frame" }
                                OpButton { op: "stackRight"; iconPath: "Viewer/Tools/Stack_Right"; tip: "Side by side up to the right of the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Mirror Horizontal" }
                                OpButton { op: "mirrorH"; iconPath: "Viewer/Tools/Mirror_Horizontal"; tip: "Mirror the layers' places left to right in the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Stack Vertical" }
                                OpButton { op: "stackBottom"; iconPath: "Viewer/Tools/Stack_Bottom"; tip: "On top of each other from the bottom of the frame" }
                                OpButton { op: "stackVCenter"; iconPath: "Viewer/Tools/Stack_Center_H"; tip: "On top of each other, centred in the frame" }
                                OpButton { op: "stackTop"; iconPath: "Viewer/Tools/Stack_Top"; tip: "On top of each other down from the top of the frame" }
                            }
                            RowLayout {
                                spacing: 2 * root.u
                                Label { text: "Mirror Vertical" }
                                OpButton { op: "mirrorV"; iconPath: "Viewer/Tools/Mirror_Vertical"; tip: "Mirror the layers' places top to bottom in the frame" }
                            }
                        }
                        UICore.Text {
                            objectName: "alignHint"
                            text: root.backend.layerCount === 0 ? "Select one or more 2D layers." : root.backend.layerCount + (root.backend.layerCount === 1 ? " layer selected" : " layers selected")
                            color: UICore.Theme.disabledTextColor
                        }
                    }

                    UICore.Text {
                        objectName: "notice"
                        visible: root.notice !== ""
                        text: root.notice
                        color: UICore.Theme.mainYellowColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
            }
        }
    }
}
