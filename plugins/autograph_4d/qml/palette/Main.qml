// A palette: a panel without a tab bar that holds buttons to create things, as Cinema 4D's.
// Made by init.py with createWithInitialProperties({backend}); the logic is pal_backend.Backend.
//
// The buttons flow from left to right and wrap, so a narrow panel is a column, a low one a row
// and a square one a grid. A click runs a button, a drag moves it, a right click (or a click on
// the grip in front of the buttons) opens the menu.
//
// The tab bar belongs to Autograph's tab view, which this panel sits in. It is hidden only while
// the palette is the only tab there: with a second one behind or in front of it, the bar is the
// only way to the other. A Binding does it, so that Autograph's own binding is back as soon as
// ours does not hold any more, also when the palette is closed.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Window
import com.leftangle.UICore 1.0 as UICore
import "../components"

Rectangle {
    id: root
    objectName: "paletteRoot"

    required property QtObject backend      // pal_backend.Backend

    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property var cells: ({ small: 26, medium: 30, large: 40 })
    readonly property real cell: (cells[backend.size] || 30) * u
    readonly property real iconSize: Math.round(cell * 0.64)
    readonly property real pad: 4 * u
    readonly property real gap: 1 * u
    readonly property color lineColor: "#565656"
    readonly property real lineAlong: 15 * u       // the room a divider takes between two groups of buttons
    readonly property real lineThick: Math.max(2, Math.round(2 * u))

    color: "#181818"
    clip: true

    Binding { target: root.backend; property: "active"; value: root.visible }

    // ---------------------------------------------------------------- the panel's place

    property Item view: null                // Autograph's tab view around this panel
    readonly property bool alone: !!view && !!view.tabs && view.tabs.length === 1
    readonly property bool bare: alone && backend.ready && !backend.tabBar
    readonly property var layout: view ? view.UICore.SplitLayout.layout : null
    readonly property bool sideways: !!layout && layout.orientation === Qt.Horizontal   // its width is what can change
    property int fits: 0                    // how often the size was set in a row (see fit)

    Binding {
        target: root.view
        when: root.bare
        property: "tabBarVisible"
        value: false
        restoreMode: Binding.RestoreBindingOrValue
    }

    // Autograph's outline of the panel with the keyboard goes around the tab as well: without a
    // tab bar it would run across the first buttons.
    property Item outline: null
    onViewChanged: {
        var found = null
        for (var i = 0; view && i < view.children.length; ++i)
            if (("" + view.children[i]).indexOf("TabViewCurrentTabBorder") === 0)
                found = view.children[i]
        outline = found
    }
    Binding {
        target: root.outline
        when: root.bare && !!root.outline
        property: "visible"
        value: false
        restoreMode: Binding.RestoreBindingOrValue
    }

    // Nothing says that the panel was moved to another tab view: look (a dozen parents).
    function look() {
        var p = root.parent
        while (p && ("" + p).indexOf("WorkspacePanelTabView_") !== 0)
            p = p.parent
        if (root.view !== p)
            root.view = p ? p : null
    }
    Timer { interval: 300; running: true; repeat: true; triggeredOnStart: true; onTriggered: { root.look(); if (!root.alone) root.sendOn() } }
    Component.onDestruction: { root.outline = null; root.view = null }

    function panel() {      // Autograph's object for this panel
        for (var p = root.parent; p; p = p.parent)
            if (p.panel !== undefined && p.panel && p.panel.label !== undefined)
                return p.panel
        return null
    }

    // How thick the panel has to be for all its buttons, given its length: one line of buttons, or
    // two or three when they do not fit.
    function wanted() {
        var length = (sideways ? root.height : root.width) - 2 * pad
        var lines = 1
        while (lines < 3 && lengthOf(lines) > length)
            ++lines
        // not thinner than a tab bar: Autograph would show the panel as a minimized one
        var least = (view.headerImplicitHeight ? view.headerImplicitHeight : 30) + 4 * u
        return Math.ceil(Math.max(least, lines * cell + (lines - 1) * gap + 2 * pad))
    }
    // The length of the palette with that many buttons beside each other. In a column every group
    // begins on a line of its own.
    function lengthOf(lines) {
        var grip = 9 * u, line = lineAlong, total = grip, group = 0
        for (var i = 0; i < backend.buttons.length; ++i) {
            if (!backend.buttons[i].line) {
                ++group
                continue
            }
            total += gap + line + (sideways ? Math.ceil(group / lines) * (cell + gap) : 0)
            if (sideways)
                group = 0
        }
        return total + Math.ceil(group / lines) * (cell + gap)
    }

    // Autograph opens a new panel in the first container of the window, its Text panel even by
    // itself when a text layer is made. When that is a palette's strip, the panel would be 40
    // pixels wide: it is sent on to the first container without a palette. (Palettes may share a
    // container, and one that is not kept narrow takes any panel.)
    Connections {
        target: root.view
        function onTabsChanged() { guestSoon.restart() }
    }
    Timer { id: guestSoon; interval: 1; onTriggered: root.sendOn() }
    function sendOn() {
        look()
        if (!view || alone || !backend.fitted || backend.tabBar || !backend.native)
            return
        for (var i = 0; i < view.tabs.length; ++i) {
            var tab = view.tabs[i]
            if (backend.native.hasPalette(tab) || !tab.panel)
                continue
            var place = backend.native.otherView(root.Window.contentItem)
            if (place)
                view.workspace.movePanel(tab.panel, place.containerUINode, place.tabs.length)
            guestSoon.restart()     // one at a time: the list of tabs has changed
            return
        }
    }

    // Two palettes side by side could go on taking room from each other: a few times in a row at
    // most.
    function fit() {
        look()
        if (!bare || !layout || !backend.fitted || handled)
            return
        var px = wanted(), now = sideways ? view.width : view.height
        if (Math.abs(now - px) < 1)
            rounds = 0
        if (Math.abs(now - px) < 1 || fits > 5)
            return
        ++fits
        fitsReset.restart()
        var index = view.UICore.SplitLayout.index, before = layout.contents[index - 1]
        // The last one of a layout does not take a size: the one before it is made larger.
        if (index > 0 && index === layout.contents.length - 1 && before)
            layout.resizeContent(index - 1, (sideways ? before.width : before.height) + now - px)
        else
            layout.resizeContent(index, px)
        fitSoon.restart()
    }
    Timer { id: fitSoon; interval: 120; onTriggered: root.fit() }
    property int rounds: 0
    Timer {
        id: fitsReset
        interval: 1500
        onTriggered: {
            root.fits = 0
            if (++root.rounds < 4)      // it may have given up while the others still moved
                fitSoon.restart()
        }
    }
    onBareChanged: fitSoon.restart()
    onLayoutChanged: fitSoon.restart()
    onCellChanged: fitSoon.restart()
    // The panel's size changed because the window or the panels around it did.
    onWidthChanged: fitSoon.restart()
    onHeightChanged: fitSoon.restart()
    // The user drags a splitter: nothing is set meanwhile, and a palette that has another
    // thickness afterwards keeps it.
    property bool handled: false
    readonly property int dragState: layout ? layout.dragState : 0
    onDragStateChanged: {
        if (dragState !== 0) {
            handled = true
            letGo.stop()
        } else if (handled) {
            letGo.restart()     // the last size arrives with the next frame
        }
    }
    Timer {
        id: letGo
        interval: 200
        onTriggered: {
            root.handled = false
            if (root.bare && root.layout && root.backend.fitted
                    && Math.abs((root.sideways ? root.view.width : root.view.height) - root.wanted()) >= 3)
                root.backend.fitted = false
        }
    }

    // Dock the panel at an edge of the window, as a strip of its own.
    function dock(edge) {
        look()
        var p = panel()
        if (!view || !p)
            return
        var node = null
        if (layout)     // else it floats in a window of its own
            for (var n = view.containerUINode; n && !node; n = n.parent)
                if (("" + n).indexOf("LA_1_0::Window(") === 0)
                    node = n
        if (!node && backend.native)
            node = backend.native.mainWindowNode()
        if (!node)
            return
        backend.fitted = true
        var old = view, oldNode = view.containerUINode, workspace = view.workspace
        var ownWindow = layout ? null : oldNode.parent
        workspace.splitWindowWithPanel(node, p, UICore.PanelDockGlobal["Window" + edge + "Edge"])
        // Autograph leaves the container the panel was in where it is, empty.
        if (old && old.tabs && old.tabs.length === 0 && old.UICore.SplitLayout.layout)
            workspace.closeContainer(oldNode)
        else if (ownWindow && old && old.tabs && old.tabs.length === 0)
            workspace.closeChildWindow(ownWindow)
        fits = 0
        fitSoon.restart()
        relabel()
    }
    // The tab's name follows the palette's, where no other panel has it.
    function relabel() {
        var p = panel()
        if (p && backend.ready && backend.name !== "" && p.label !== backend.name && p.panelNameIsAvailable(backend.name))
            p.label = backend.name
    }

    property string shownName: ""
    Connections {
        target: root.backend
        function onDockWanted(edge) { root.dock(edge) }
        function onNewPanelWanted() {
            // Autograph opens a panel as one more tab of some container. A palette is no tab.
            root.look()
            root.relabel()
            // The right edge, not the left: Autograph puts panels that it opens by itself into the
            // first container (see sendOn).
            if (root.view && !root.alone)
                root.dock("Right")
        }
        function onFitWanted() { root.fits = 0; fitSoon.restart() }
        function onButtonsChanged() { fitSoon.restart() }
        function onChanged() {
            if (root.shownName !== "" && root.shownName !== root.backend.name)
                root.relabel()
            root.shownName = root.backend.name
        }
        function onCloseWanted() {
            root.look()
            var p = root.panel()
            if (!root.view || !p)
                return
            if (root.bare && root.layout)       // with its strip, which would stay as an empty one
                root.view.workspace.closeContainer(root.view.containerUINode)
            else
                root.view.workspace.closePanel(p)
        }
        function onDeleteWanted() { confirmPopup.start() }
        function onRenameWanted() { renamePopup.start() }
        function onPickerWanted(at) { picker.start(at) }
        function onListWanted(entries, index) { listSoon.entries = entries; listSoon.index = index; listSoon.restart() }
        function onMessage(text) { root.say(text) }
    }

    // ---------------------------------------------------------------- the menu

    // Popups hang on this item, put where a popup of the given size stays inside the window.
    Item { id: hook; width: 1; height: 1 }
    function hang(x, y, w, h) {
        var area = root.Window.contentItem
        if (!area)
            return
        var q = root.mapToItem(area, x, y)
        var at = root.mapFromItem(area, Math.max(0, Math.min(q.x, area.width - w - 4 * u)),
                                  Math.max(0, Math.min(q.y, area.height - h - 8 * u)))
        hook.x = at.x
        hook.y = at.y
    }
    // Beside the palette, on the side that has room: right or left of a column, below or above a row.
    function hangBeside(w, h) {
        var area = root.Window.contentItem
        if (!area)
            return
        var q = root.mapToItem(area, 0, 0)
        if (root.height > root.width)
            hang(q.x + root.width + w + 8 * u <= area.width ? root.width + 4 * u : -w - 4 * u, 0, w, h)
        else
            hang(0, q.y + root.height + h + 8 * u <= area.height ? root.height + 4 * u : -h - 4 * u, w, h)
    }
    function openMenu(index, x, y) {
        var entries = backend.menu(index)
        var h = 10 * u
        for (var i = 0; i < entries.length; ++i)
            h += (entries[i].sep ? (entries[i].label ? 20 : 7) : 22) * u
        hang(x, y, Math.max(popup.minWidth, popup.fitWidth(entries, 4 * u)), Math.min(h, 430 * u))
        popup.show(hook, entries, "", function(id) { root.backend.action(id, index) })
    }
    // A menu that follows an entry of the first one (the categories of the generators and of
    // the modifiers), at the same place, a turn later: the first one has just closed.
    Timer {
        id: listSoon
        property var entries: []
        property int index: -1
        interval: 1
        onTriggered: {
            var at = index
            popup.show(hook, entries, "", function(id) { root.backend.action(id, at) })
        }
    }
    MenuPopup {
        id: popup
        namePrefix: "pal"
        minWidth: 190 * root.u
        tintIcons: false
    }

    property string notice: ""
    function say(text) {
        notice = text
        hangBeside(noticePopup.width, 60 * u)
        noticePopup.open()
        noticeTimer.restart()
    }
    Timer { id: noticeTimer; interval: 5000; onTriggered: noticePopup.close() }
    UICore.Popup {
        id: noticePopup
        objectName: "palNotice"
        parent: hook
        width: 260 * root.u
        padding: 8 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: UICore.Text { text: root.notice; wrapMode: Text.Wrap; color: UICore.Theme.mainYellowColor }
    }

    UICore.Popup {
        id: confirmPopup
        objectName: "palConfirm"
        parent: hook
        width: 260 * root.u
        padding: 10 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        function start() {
            root.hangBeside(width, 110 * root.u)
            open()
        }
        contentItem: Column {
            spacing: 10 * root.u
            UICore.Text {
                width: parent.width
                wrapMode: Text.Wrap
                text: "Delete the palette \"" + root.backend.name + "\" with its buttons? This cannot be undone."
            }
            UICore.Button {
                objectName: "palConfirmYes"
                text: "Delete"
                onClicked: { confirmPopup.close(); root.backend.deletePalette() }
            }
        }
    }

    UICore.Popup {
        id: renamePopup
        parent: hook
        padding: 6 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        function start() {
            root.hangBeside(210 * root.u, 40 * root.u)
            nameField.text = root.backend.name
            open()
            nameField.forceActiveFocus()
            nameField.selectAll()
        }
        contentItem: UICore.TextLineInput {
            id: nameField
            objectName: "palNameField"
            implicitWidth: 190 * root.u
            onAccepted: {
                var text = nameField.text
                renamePopup.close()
                root.backend.rename(text)
            }
            UICore.MouseDefocuser.enabled: false
        }
    }

    Picker { id: picker; backend: root.backend; hook: hook; onPlaced: function(w, h) { root.hangBeside(w, h) } }

    // ---------------------------------------------------------------- the buttons

    // A press on an empty spot: only the right button does something.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: function(mouse) { root.openMenu(-1, mouse.x, mouse.y) }
    }

    property int dragIndex: -1      // the button being dragged
    property int dropIndex: -1      // the place it would go to
    property real markX: 0
    property real markY: 0
    property bool markUpright: true

    // Where a button dropped at x, y (in the flow) goes: in front of the first button the point
    // is before, in reading order. The mark is drawn there.
    function place(x, y) {
        var last = null, best = null, count = buttonRepeater.count
        for (var i = 0; i < count; ++i) {
            var c = buttonRepeater.itemAt(i)
            if (!c)
                continue
            last = c
            var before = flow.single || c.width >= flow.width ? y < c.y + c.height / 2 : (y < c.y || (y < c.y + c.height && x < c.x + c.width / 2))
            if (before) { best = c; break }
        }
        var at = best ? best : last
        dropIndex = best ? best.index : count
        markUpright = !flow.single
        markX = !at ? 0 : flow.single ? 0 : best ? at.x - 1 * u : at.x + at.width
        markY = !at ? 0 : flow.single ? (best ? at.y - 1 * u : at.y + at.height) : at.y
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: root.pad
        contentWidth: width
        contentHeight: flow.height
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height && root.dragIndex < 0
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded; width: 4 * root.u }

        Flow {
            id: flow
            width: flick.width
            spacing: root.gap
            // a column of buttons, or a few side by side: the lines between groups lie flat
            readonly property bool column: root.height > root.width
            readonly property bool single: width < 2 * root.cell + root.gap

            // The grip: something to hold on to in a palette without a free spot.
            Item {
                readonly property real along: 9 * root.u
                width: flow.column ? flow.width : along
                height: flow.column ? along : root.cell
                objectName: "palGrip"
                Grid {
                    anchors.centerIn: parent
                    columns: flow.column ? 6 : 2
                    spacing: 2 * root.u
                    Repeater {
                        model: 12
                        Rectangle { width: 2 * root.u; height: width; color: gripArea.containsMouse ? "#c0c0c0" : "#5a5a5a" }
                    }
                }
                MouseArea {
                    id: gripArea
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: {
                        var p = mapToItem(root, 0, height)
                        root.openMenu(-1, p.x, p.y)
                    }
                }
                UICore.ToolTip {
                    visible: gripArea.containsMouse && !popup.opened
                    delay: 700
                    text: "Palette: " + root.backend.name + "\nClick for its menu (a right click anywhere does the same)"
                }
            }

            Repeater {
                id: buttonRepeater
                model: root.backend.buttons
                delegate: Item {
                    id: b
                    required property var modelData
                    required property int index
                    readonly property bool isLine: modelData.line
                    readonly property real along: root.lineAlong     // of a divider
                    objectName: "palButton_" + index
                    width: isLine ? (flow.column ? flow.width : along) : (flow.single ? flow.width : root.cell)
                    height: isLine && flow.column ? along : root.cell
                    opacity: root.dragIndex === index ? 0.35 : 1

                    Rectangle {
                        visible: b.isLine
                        anchors.centerIn: parent
                        width: flow.column ? parent.width - 4 * root.u : root.lineThick
                        height: flow.column ? root.lineThick : parent.height - 4 * root.u
                        radius: root.lineThick / 2
                        color: lineArea.containsMouse ? "#909090" : root.lineColor
                    }
                    Rectangle {
                        visible: !b.isLine
                        anchors.centerIn: parent
                        width: root.cell
                        height: root.cell
                        radius: 3 * root.u
                        // a tool that is on is lit, as its button in the Viewer is
                        color: lineArea.pressed && root.dragIndex < 0 && !b.modelData.off ? "#183952"
                               : b.modelData.on ? "#2c4158"
                               : lineArea.containsMouse && !b.modelData.off ? UICore.Theme.hoverColor : "transparent"
                        IconImage {
                            anchors.centerIn: parent
                            source: b.modelData.icon
                            sourceSize: Qt.size(root.iconSize, root.iconSize)
                            color: "transparent"        // the icon's own colours
                            opacity: b.modelData.off ? 0.35 : 1
                        }
                        // presets share their icons: the first letters of the name tell them apart
                        Rectangle {
                            visible: b.modelData.badge !== ""
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            width: badge.implicitWidth + 3 * root.u
                            height: badge.implicitHeight
                            radius: 2 * root.u
                            color: "#c0101010"
                            UICore.Text { id: badge; anchors.centerIn: parent; text: b.modelData.badge; font.pixelSize: 9 * root.u }
                        }
                    }
                    MouseArea {
                        id: lineArea
                        anchors.fill: parent
                        hoverEnabled: true
                        preventStealing: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        property real px: 0
                        property real py: 0
                        property bool moved: false
                        onPressed: function(mouse) { px = mouse.x; py = mouse.y; moved = false }
                        onPositionChanged: function(mouse) {
                            if (!(pressedButtons & Qt.LeftButton))
                                return
                            if (!moved && Math.abs(mouse.x - px) + Math.abs(mouse.y - py) < 8 * root.u)
                                return
                            moved = true
                            root.dragIndex = b.index
                            var p = mapToItem(flow, mouse.x, mouse.y)
                            root.place(p.x, p.y)
                        }
                        onReleased: function(mouse) {
                            if (!moved)
                                return
                            var p = mapToItem(root, mouse.x, mouse.y)
                            var to = root.dropIndex, from = b.index
                            root.dragIndex = -1
                            root.dropIndex = -1
                            // let go outside the palette: nothing is moved
                            if (p.x >= 0 && p.y >= 0 && p.x <= root.width && p.y <= root.height)
                                root.backend.moveButton(from, to)
                        }
                        onCanceled: { root.dragIndex = -1; root.dropIndex = -1 }
                        onClicked: function(mouse) {
                            if (moved)
                                return
                            if (mouse.button === Qt.RightButton) {
                                var p = mapToItem(root, mouse.x, mouse.y)
                                root.openMenu(b.index, p.x, p.y)
                            } else if (!b.isLine) {
                                root.backend.press(b.index)     // greyed: the message says what is missing
                            }
                        }
                    }
                    UICore.ToolTip {
                        visible: lineArea.containsMouse && !b.isLine && !lineArea.pressed && !popup.opened
                        delay: 500
                        text: b.modelData.tip
                    }
                }
            }
        }

        // where a dragged button or preset goes
        Rectangle {
            visible: root.dropIndex >= 0
            x: root.markX
            y: root.markY
            width: root.markUpright ? 2 * root.u : flow.width
            height: root.markUpright ? root.cell : 2 * root.u
            color: "#3b7fd9"
        }
    }

    UICore.Text {
        visible: root.backend.ready && root.backend.buttons.length === 0
        anchors.fill: parent
        anchors.margins: root.pad
        anchors.topMargin: root.pad + (flow.column ? 14 * root.u : 0)
        anchors.leftMargin: root.pad + (flow.column ? 0 : 16 * root.u)
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        elide: Text.ElideRight
        color: UICore.Theme.disabledTextColor
        text: root.width > 120 * root.u ? "Right click to add buttons" : "+"
    }

    // Presets out of the Presets panel become buttons.
    DropArea {
        anchors.fill: parent
        keys: ["application/x-ag4d-preset"]
        function at(drag) { var p = mapToItem(flow, drag.x, drag.y); root.place(p.x, p.y) }
        onEntered: function(drag) { at(drag) }
        onPositionChanged: function(drag) { at(drag) }
        onExited: root.dropIndex = -1
        onDropped: function(drop) {
            var to = root.dropIndex
            root.dropIndex = -1
            root.backend.addPresets("" + drop.getDataAsString("application/x-ag4d-preset"), to)
            drop.accept(Qt.CopyAction)
        }
    }
}
