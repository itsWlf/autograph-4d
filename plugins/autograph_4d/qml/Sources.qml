// Sources panel: an alternative to Autograph's Project panel.
// The project's folders, footage and compositions as a tree that behaves like the Outliner's:
// the icon and the name select an item and start a drag (before / after a row, or into a
// folder), every other spot starts a rectangle selection, Ctrl + drag duplicates compositions.
// Created by init.py with createWithInitialProperties({backend}); all logic is
// sp_backend.Backend, which borrows what the Python API lacks from the native Project panel.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "sourcesRoot"

    required property QtObject backend      // sp_backend.Backend

    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"

    // the Outliner's colours
    readonly property color barColor: "#181818"
    readonly property color buttonColor: "#444444"
    readonly property color onColor: "#2c4158"          // a button that is on, as in the Outliner
    readonly property color listColor: "#151515"
    readonly property color stripeColor: "#1c1c1c"
    readonly property color selectColor: "#183952"
    readonly property color fieldColor: "#080808"
    readonly property color fieldBorderColor: "#2c2c2c"
    readonly property color lineColor: "#3a3a3a"
    readonly property color markColor: "#3b7fd9"

    readonly property real rowHeight: 26 * u
    // The columns as the rows and the title bar use them: [{id, title, x, width, ...}] in
    // pixels, in the backend's order. The backend's widths are shares: together the columns
    // always fill the panel's width, so none can end up out of reach in a narrow panel.
    readonly property real colScale: {
        var cols = backend.columns, sum = 0
        for (var i = 0; i < cols.length; ++i)
            sum += cols[i].width
        return sum > 0 ? width / sum : 1
    }
    readonly property var colLayout: {
        var cols = backend.columns, out = [], x = 0
        for (var i = 0; i < cols.length; ++i) {
            var w = i === cols.length - 1 ? Math.max(0, width - x) : Math.round(cols[i].width * colScale)
            out.push({ id: cols[i].id, title: cols[i].title, x: x, width: w, sortMark: cols[i].id === "Name",
                       fixedWidth: i === cols.length - 1,
                       tip: cols[i].id === "Name" ? "Click to sort everything by name once.\nThe order stays yours: drag items to rearrange." : "" })
            x += w
        }
        return out
    }
    readonly property var nameCol: {
        for (var i = 0; i < colLayout.length; ++i)
            if (colLayout[i].id === "Name")
                return colLayout[i]
        return { id: "Name", x: 0, width: width }
    }
    readonly property real nameX: nameCol.x
    readonly property real nameWidth: nameCol.width

    property string notice: ""
    // Room kept free at the right end of the bottom bar. Replace mode sets it (takeover/Host.qml):
    // the switch between this panel and Autograph's own sits in that corner.
    property real cornerInset: 0

    color: listColor
    clip: true

    Binding { target: root.backend; property: "active"; value: root.visible }

    function focusList() { list.forceActiveFocus() }

    // "up" / "down" / "left" / "right" for an arrow key without Ctrl or Alt, else "".
    function arrowKey(event) {
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier))
            return ""
        return event.key === Qt.Key_Up ? "up" : (event.key === Qt.Key_Down ? "down"
             : (event.key === Qt.Key_Left ? "left" : (event.key === Qt.Key_Right ? "right" : "")))
    }

    // Whether the list handles this key itself (asked before Autograph's shortcuts get it).
    function ownKey(event) {
        var ctrl = (event.modifiers & Qt.ControlModifier) !== 0
        return arrowKey(event) !== "" || event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace
            || event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2
            || (ctrl && (event.key === Qt.Key_A || event.key === Qt.Key_D))
    }

    // The delegate of a row, when it is on screen.
    function rowItem(uid) {
        for (var i = 0; i < list.count; ++i) {
            var it = list.itemAtIndex(i)
            if (it && it.row.uid === uid)
                return it
        }
        return null
    }

    // ---------------------------------------------------------------- dragging items in the tree
    property bool dragging: false
    property int dragUid: -1
    property string dragData: ""        // the Project panel's drag data, for a drag that leaves the panel
    property int dropRow: -1            // row that shows the mark
    property int dropTarget: -1         // item told to the backend
    property string dropWhere: ""
    // An item is selected when the click is over: while the mouse is down its row is a shade
    // darker, so that it can be dragged without the selection changing first.
    property int pressUid: -1

    // y: the mouse in the list's coordinates. A folder takes a drop in its middle four sixths
    // ("into"); every other row has a top and a bottom half.
    function dragMoved(y) {
        scroller.y = y
        var cy = y + list.contentY
        var i = list.indexAt(10, cy)
        var item = i >= 0 ? list.itemAtIndex(i) : null
        if (!item) {
            var last = list.count > 0 && y > 0 ? list.itemAtIndex(list.count - 1) : null
            dropRow = last ? last.row.id : -1
            dropTarget = -1
            dropWhere = "end"
            return
        }
        if (item.row.uid === dragUid) {
            dropWhere = ""
            dropRow = -1
            return
        }
        var rel = (cy - item.y) / Math.max(1, item.height)
        dropRow = item.row.id
        dropTarget = item.row.uid
        if (item.row.folder)
            dropWhere = rel < 1 / 6 ? "before" : (rel > 5 / 6 ? "after" : "into")
        else
            dropWhere = rel < 0.5 ? "before" : "after"
    }

    // The list scrolls while items are dragged at its upper or lower edge.
    AutoScroll {
        id: scroller
        list: list
        active: root.dragging
        onScrolled: root.dragMoved(scroller.y)
    }

    // The mouse was let go after a drag inside the panel: move the items (with Ctrl: duplicate
    // compositions) to where the mark is.
    function dragDropped(copy) {
        if (dragging && dropWhere !== "") {
            if (copy)
                backend.dropItemsCopy(dragUid, dropTarget, dropWhere)     // Ctrl: duplicate compositions
            else
                backend.dropItems(dragUid, dropTarget, dropWhere)
        }
        dragging = false
        dropWhere = ""
        dropRow = -1
        backend.endDrag()
    }

    // ---------------------------------------------------------------- rectangle selection
    property bool marquee: false
    property bool marqueeMoved: false
    property bool marqueeCtrl: false
    property real mx0: 0
    property real my0: 0
    property real mx1: 0
    property real my1: 0

    // A press outside an item's icon and name: it may become a selection rectangle.
    function marqueeBegin(item, x, y, ctrl) {
        var q = item.mapToItem(root, x, y)
        mx0 = q.x; my0 = q.y; mx1 = q.x; my1 = q.y
        marqueeCtrl = ctrl
        marqueeMoved = false
        focusList()
    }

    // The mouse moved with the button down. After a few pixels it is a rectangle, and the rows it
    // covers are sent to the backend on every move.
    function marqueeMove(item, x, y) {
        var q = item.mapToItem(root, x, y)
        mx1 = q.x; my1 = q.y
        if (!marqueeMoved && (Math.abs(mx1 - mx0) > 4 || Math.abs(my1 - my0) > 4)) {
            marqueeMoved = true
            marquee = true
            backend.marqueeBegin(marqueeCtrl)
        }
        if (!marquee)
            return
        var top = Math.min(my0, my1) - list.y + list.contentY
        var bottom = Math.max(my0, my1) - list.y + list.contentY
        var uids = []
        for (var i = 0; i < list.count; ++i) {
            var it = list.itemAtIndex(i)
            if (it && it.y + it.height >= top && it.y <= bottom)
                uids.push(it.row.uid)
        }
        backend.marqueeSelect(uids)
    }

    // The button was let go: finish the rectangle, or, if the mouse never moved, treat it as a
    // click on empty space.
    function marqueeEnd() {
        if (marquee)
            backend.marqueeEnd()
        else if (!marqueeCtrl)
            backend.clearSelection()     // a plain click on an empty spot
        marquee = false
        marqueeMoved = false
    }

    // ---------------------------------------------------------------- menus and popups
    Item { id: menuAnchor; width: 1; height: 1 }

    // The right-click menu, on an item (uid) or on the empty area (uid 0). The backend says what it
    // holds and runs the choice.
    function openItemMenu(item, x, y, uid) {
        var q = item.mapToItem(root, x, y)
        menuAnchor.x = q.x
        menuAnchor.y = q.y
        if (uid > 0)
            backend.menuOn(uid)
        openList(menuAnchor, backend.itemMenu(uid), "", function(id) {
            if (id === "rename") {
                var it = root.rowItem(uid)
                if (it)
                    it.startRename()
            } else {
                root.backend.itemAction(uid, id)
            }
        })
    }

    // Test hook: the Sources test calls it by name.
    function closeLists() { listPopup.close() }
    // above: the list opens over its item instead of below it (for the footer's button)
    function openList(item, entries, current, done, above) {
        listPopup.show(item, entries, current, done, above)
    }

    // A small text field below `item`; `done(text)` is called when Enter is pressed.
    function openInput(item, text, done) {
        inputPopup.parent = item
        inputPopup.done = done
        inputField.text = text
        inputPopup.open()
        inputField.forceActiveFocus()
        inputField.selectAll()
    }

    // Dropdown lists and the right-click menu (an entry may have a list beside it)
    MenuPopup { id: listPopup; namePrefix: "sp"; lineColor: root.lineColor }

    UICore.Popup {
        id: inputPopup
        objectName: "spInputPopup"
        property var done: null
        x: 0
        y: parent ? parent.height + 2 : 0
        padding: 6 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: UICore.TextLineInput {
            id: inputField
            implicitWidth: 190 * root.u
            onAccepted: {
                var fn = inputPopup.done
                var text = inputField.text
                inputPopup.close()
                if (fn && text.trim() !== "")
                    fn(text)
            }
            UICore.MouseDefocuser.enabled: false
        }
    }

    // Carries the dragged items out of the panel as a system drag with the Project panel's own
    // data, so that the Timeline, the viewer and the Outliner take it like a drag from there.
    Item {
        id: dragProxy
        Drag.dragType: Drag.Automatic
        Drag.supportedActions: Qt.MoveAction | Qt.CopyAction
        Drag.source: root.backend.nativePanel
        Drag.onDragFinished: {
            Drag.active = false
            root.backend.endDrag()
        }
    }

    // Tree arrow as in the Outliner: a filled triangle, pointing right when closed.
    component Tri: Item {
        id: tri
        property bool collapsed: false
        signal clicked()
        implicitWidth: 18 * root.u
        implicitHeight: 22 * root.u
        Canvas {
            anchors.centerIn: parent
            width: 10
            height: 10
            scale: root.u
            rotation: tri.collapsed ? 0 : 90
            property color fill: triArea.containsMouse ? "white" : "#d8d8d8"
            onFillChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.fillStyle = fill
                ctx.beginPath()
                ctx.moveTo(2, 1)
                ctx.lineTo(9, 5)
                ctx.lineTo(2, 9)
                ctx.closePath()
                ctx.fill()
            }
        }
        MouseArea { id: triArea; anchors.fill: parent; hoverEnabled: true; onClicked: tri.clicked() }
    }

    component BarButton: Rectangle {
        id: bb
        property alias iconPath: bbBtn.iconPath
        property alias tip: bbBtn.tip
        property bool flat: false
        property bool lit: false        // "on": the background turns blue
        signal clicked()
        implicitWidth: 26 * root.u
        implicitHeight: 22 * root.u
        radius: 2 * root.u
        color: lit ? root.onColor : (flat ? "transparent" : root.buttonColor)
        IconBtn { id: bbBtn; anchors.fill: parent; onClicked: bb.clicked() }
    }

    // ---------------------------------------------------------------- header
    Rectangle {
        id: header
        width: parent.width
        height: navRow.height + toolRow.height + previewBox.height + columns.height
        color: root.barColor
        z: 2

        // back / forward / up / home: for "Show Only This Folder"
        Row {
            id: navRow
            x: 4 * root.u
            height: 24 * root.u
            spacing: 2 * root.u
            BarButton { objectName: "spBack"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "PropertiesWindow/Back"; tip: "Back"; enabled: root.backend.canBack; onClicked: root.backend.goBack() }
            BarButton { objectName: "spForward"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "PropertiesWindow/Forward"; tip: "Forward"; enabled: root.backend.canForward; onClicked: root.backend.goForward() }
            BarButton { objectName: "spUp"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "PropertiesWindow/Up"; tip: "Up to the folder around this one"; enabled: root.backend.canUp; onClicked: root.backend.goUp() }
            BarButton { objectName: "spHome"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "ProjectWindow/Home"; tip: "The whole project"; enabled: root.backend.canUp; onClicked: root.backend.goHome() }
            UICore.Text {
                objectName: "spRootName"
                anchors.verticalCenter: parent.verticalCenter
                leftPadding: 6 * root.u
                visible: root.backend.rootName !== ""
                text: root.backend.rootName
                font.bold: true
            }
        }

        RowLayout {
            id: toolRow
            y: navRow.height
            x: 4 * root.u
            width: parent.width - 8 * root.u
            height: 28 * root.u
            spacing: 3 * root.u
            BarButton { objectName: "spNewComp"; iconPath: "Medias_Types/Composition"; tip: "New composition\nWith several sources / compositions selected: one composition\nthat holds them as layers, in the order of the rows"; onClicked: root.backend.newComposition() }
            BarButton { objectName: "spNewAudio"; iconPath: "ProjectWindow/AudioMix_FullWhite"; tip: "New audio mix"; onClicked: root.backend.newAudioMix() }
            BarButton {
                objectName: "spCompsFromSources"
                iconPath: "ProjectWindow/Composition_and_Audio_Mix"
                tip: "New compositions from the selected sources and compositions: one composition\nfor each, with its name, size, frame rate and duration"
                onClicked: root.backend.compsFromSelection()
            }
            BarButton { objectName: "spNewFolder"; iconPath: "General/NewFolder.svg"; tip: "New folder\nWith several items selected: they are put into the new folder"; onClicked: root.backend.newFolder() }
            Item { Layout.preferredWidth: 6 * root.u }
            Rectangle {
                id: importButton
                objectName: "spImport"
                implicitWidth: importRow.implicitWidth + 14 * root.u
                implicitHeight: 22 * root.u
                radius: 2 * root.u
                color: importArea.containsMouse ? "#2a2a2a" : root.fieldColor
                border.width: 1
                border.color: root.fieldBorderColor
                RowLayout {
                    id: importRow
                    anchors.centerIn: parent
                    spacing: 5 * root.u
                    IconImage { source: root.appIcons + "ProjectWindow/Import"; sourceSize: Qt.size(13 * root.u, 13 * root.u); color: UICore.Theme.textColor }
                    UICore.Text { text: "Import Files" }
                }
                MouseArea {
                    id: importArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        var kinds = root.backend.importMenu()
                        if (kinds.length === 0)
                            root.backend.importFiles()
                        else
                            root.openList(importButton, kinds, "", function(id) { root.backend.itemAction(0, id) })
                    }
                }
            }
            Item { Layout.fillWidth: true }
            BarButton {
                objectName: "spPreviewToggle"
                flat: true
                lit: root.backend.previewOn
                iconPath: "Medias_Types/Raster_Still_Image"
                tip: root.backend.previewOn ? "Hide the preview" : "Preview: a picture of the selected item with its details"
                onClicked: root.backend.setPreview(!root.backend.previewOn)
            }
            BarButton {
                id: viewButton
                objectName: "spViewMenu"
                flat: true
                iconPath: "ProjectWindow/Display_Tree"
                tip: "Tree options"
                onClicked: root.openList(viewButton, [ { id: "expand", label: "Expand All" }, { id: "collapse", label: "Collapse All" },
                                                       { id: "", label: "", sep: true }, { id: "sort", label: "Sort Everything By Name" } ], "",
                                         function(id) {
                                             if (id === "expand") root.backend.expandAll(true)
                                             else if (id === "collapse") root.backend.expandAll(false)
                                             else root.backend.sortByName(0)
                                         })
            }
        }

        // The selected item: its picture and its details. In a file of its own, made only while it
        // is shown, so that a failure stays there.
        Item {
            id: previewBox
            objectName: "spPreviewBox"
            y: navRow.height + toolRow.height
            width: parent.width
            height: root.backend.previewOn ? 112 * root.u : 0
            visible: root.backend.previewOn
            clip: true
            Loader {
                id: previewLoader
                objectName: "spPreview"
                x: 6 * root.u
                y: 4 * root.u
                width: parent.width - 12 * root.u
                height: 104 * root.u
                active: root.backend.previewOn
                source: "components/SpPreview.qml"
                onLoaded: {
                    item.bridge = Qt.binding(function() { return root.backend.bridge })
                    item.info = Qt.binding(function() { return root.backend.previewInfo })
                }
            }
        }

        // column titles: drag to reorder, the right edge to resize, right click for the list
        ColumnBar {
            id: columns
            objectName: "spColumns"
            namePrefix: "sp"
            y: navRow.height + toolRow.height + previewBox.height
            width: parent.width
            lineColor: root.lineColor
            resizable: true
            columns: root.colLayout
            onClicked: function(id) { if (id === "Name") root.backend.sortByName(0) }
            onMoved: function(id, to) { root.backend.moveColumn(id, to) }
            onResized: function(id, width) { root.backend.setColumnWidth(id, width / Math.max(0.01, root.colScale)) }
            onMenuRequested: function(item, x, y) {
                var q = item.mapToItem(root, x, y)
                menuAnchor.x = q.x
                menuAnchor.y = q.y
                listPopup.showSticky(menuAnchor, root.backend.columnMenu(), function(id) { return root.backend.toggleColumn(id) })
            }
        }
    }

    UICore.Text {
        id: banner
        objectName: "spBanner"
        visible: !root.backend.hasNative
        y: header.height
        x: 8 * root.u
        width: parent.width - 16 * root.u
        height: visible ? implicitHeight + 10 * root.u : 0
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.Wrap
        color: UICore.Theme.mainYellowColor
        text: "Open Panels > Project once. This panel uses it to move, duplicate and import items and to read their type and size; it can stay a hidden tab."
    }

    // ---------------------------------------------------------------- rows
    UICore.DesktopListView {
        id: list
        objectName: "spList"
        y: header.height + banner.height
        width: parent.width
        height: parent.height - y - footer.height
        bottomMargin: 0
        model: root.backend.rows
        reuseItems: false
        // while a drag scrolls the list, the row it started on must stay alive
        cacheBuffer: scroller.active ? 200000 : 320
        focus: true
        delegate: rowDelegate
        // Keys that Autograph also uses as shortcuts belong to the list while it has the keyboard.
        Keys.onShortcutOverride: function(event) { event.accepted = root.ownKey(event) }
        Keys.onPressed: function(event) {
            if (root.arrowKey(event) !== "") {
                // Up / Down: the row above / below. Right opens a folder, Left closes it.
                var at = root.backend.keyNav(root.arrowKey(event), (event.modifiers & Qt.ShiftModifier) !== 0)
                if (at >= 0)
                    Qt.callLater(function() { list.positionViewAtIndex(at, ListView.Contain) })
                event.accepted = true
            } else if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
                root.backend.removeSelected()
                event.accepted = true
            } else if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
                root.backend.selectAll()
                event.accepted = true
            } else if (event.key === Qt.Key_D && (event.modifiers & Qt.ControlModifier)) {
                root.backend.duplicateSelected()
                event.accepted = true
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2) {
                for (var i = 0; i < list.count; ++i) {
                    var it = list.itemAtIndex(i)
                    if (it && it.st.primary) {
                        it.startRename()
                        break
                    }
                }
                event.accepted = true
            }
        }
    }

    Connections {
        target: root.backend
        // The backend made an item and wants its name typed: scroll to its row and open the field
        // there.
        function onRenameRequested(uid) {
            Qt.callLater(function() {
                var it = root.rowItem(uid)
                if (it) {
                    list.positionViewAtIndex(it.index, ListView.Contain)
                    it.startRename()
                }
            })
        }
        function onMessage(text) { root.notice = text; noticeTimer.restart() }
    }
    Timer { id: noticeTimer; interval: 6000; onTriggered: root.notice = "" }

    // Below the rows: a click clears the selection, a drag draws a rectangle.
    MouseArea {
        id: emptyArea
        objectName: "spEmpty"
        x: 0
        y: list.y + Math.max(0, Math.min(list.height, list.contentHeight - list.contentY))
        width: parent.width
        height: Math.max(0, list.y + list.height - y)
        preventStealing: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        property bool menu: false
        onPressed: function(mouse) {
            menu = mouse.button === Qt.RightButton
            if (menu)
                root.openItemMenu(emptyArea, mouse.x, mouse.y, 0)
            else
                root.marqueeBegin(emptyArea, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
        }
        onPositionChanged: function(mouse) { if (pressed && !menu) root.marqueeMove(emptyArea, mouse.x, mouse.y) }
        onReleased: if (!menu) root.marqueeEnd()
        onCanceled: root.marqueeEnd()
        onDoubleClicked: function(mouse) { if (mouse.button === Qt.LeftButton) root.backend.importFiles() }
    }

    UICore.Text {
        visible: list.count === 0
        x: 12 * root.u
        y: list.y + 12 * root.u
        width: parent.width - 24 * root.u
        wrapMode: Text.Wrap
        color: UICore.Theme.disabledTextColor
        text: root.backend.filterText !== "" || root.backend.filterType !== "" ? "No item matches the filter."
              : (root.backend.itemCount === 0 ? "The project is empty. Import files, or drop them here." : "This folder is empty.")
    }

    // Files dragged in from the file manager: onto a folder, or into the folder shown.
    DropArea {
        id: fileDrop
        x: 0
        y: list.y
        width: parent.width
        height: list.height
        keys: ["text/uri-list"]
        property int targetUid: 0
        // The row under a file that is being dragged in from outside (0: the empty area).
        function target(y) {
            var i = list.indexAt(10, y + list.contentY)
            var item = i >= 0 ? list.itemAtIndex(i) : null
            return item ? item.row.uid : 0
        }
        onEntered: function(drag) { targetUid = target(drag.y); drag.accepted = drag.hasUrls && root.backend.importUrls(drag.urls, targetUid, false) }
        onPositionChanged: function(drag) { targetUid = target(drag.y); drag.accepted = drag.hasUrls && root.backend.importUrls(drag.urls, targetUid, false) }
        onDropped: function(drop) { drop.accepted = drop.hasUrls && root.backend.importUrls(drop.urls, target(drop.y), true) }
        Rectangle {
            anchors.fill: parent
            visible: fileDrop.containsDrag
            color: "transparent"
            border.width: 1
            border.color: UICore.Theme.mainYellowColor
        }
    }

    Component {
        id: rowDelegate
        Item {
            id: r
            required property var row
            required property var st
            required property int index
            objectName: "spRow"

            readonly property bool selected: !!st.selected
            readonly property real indent: 6 * root.u + row.depth * 18 * root.u
            readonly property bool dropHere: root.dragging && root.dropWhere !== "" && root.dropRow === row.id

            width: ListView.view ? ListView.view.width : 200
            height: root.rowHeight

            function startRename() { root.openInput(nameText, r.st.name, function(text) { root.backend.rename(r.row.uid, text) }) }

            Rectangle {
                anchors.fill: parent
                color: r.selected ? root.selectColor
                     : root.pressUid === r.row.uid ? Qt.darker(root.selectColor, 1.6)
                     : (r.index % 2 ? root.stripeColor : root.listColor)
            }

            // Anywhere that is not the icon or the name: rectangle selection.
            MouseArea {
                id: bandArea
                anchors.fill: parent
                preventStealing: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                property bool menu: false
                onPressed: function(mouse) {
                    menu = mouse.button === Qt.RightButton
                    if (menu)
                        root.openItemMenu(bandArea, mouse.x, mouse.y, r.row.uid)
                    else
                        root.marqueeBegin(bandArea, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
                }
                onPositionChanged: function(mouse) { if (pressed && !menu) root.marqueeMove(bandArea, mouse.x, mouse.y) }
                onReleased: if (!menu) root.marqueeEnd()
                onCanceled: root.marqueeEnd()
            }

            Item {
                x: root.nameX
                width: root.nameWidth
                height: parent.height
                clip: true

                // tree lines
                Repeater {
                    model: r.row.lines
                    Rectangle {
                        required property int index
                        required property var modelData
                        readonly property bool own: index === r.row.lines.length - 1
                        visible: own || !!modelData
                        x: 6 * root.u + index * 18 * root.u + 8 * root.u
                        width: 1
                        height: own && r.row.last ? parent.height / 2 : parent.height
                        color: root.lineColor
                    }
                }
                Rectangle {
                    visible: r.row.depth > 0
                    x: 6 * root.u + (r.row.depth - 1) * 18 * root.u + 8 * root.u
                    y: parent.height / 2
                    width: 10 * root.u
                    height: 1
                    color: root.lineColor
                }

                Tri {
                    objectName: "spTri_" + r.row.uid
                    visible: r.row.folder && !!r.st.hasKids
                    x: r.indent - 2 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    collapsed: !r.st.expanded
                    onClicked: root.backend.toggleExpanded(r.row.uid)
                }
                Image {
                    id: icon
                    x: r.indent + 18 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    width: 16 * root.u
                    height: 16 * root.u
                    sourceSize: Qt.size(16 * root.u, 16 * root.u)
                    fillMode: Image.PreserveAspectFit
                    source: r.st.icon ? r.st.icon
                          : root.appIcons + (r.row.folder ? "ProjectWindow/Folder" : (r.st.kind === "comp" ? "Medias_Types/Composition" : "Medias_Types/Video"))
                }
                UICore.Text {
                    id: nameText
                    x: icon.x + icon.width + 8 * root.u
                    width: Math.max(20, parent.width - x - 6 * root.u)
                    anchors.verticalCenter: parent.verticalCenter
                    text: r.st.name ? r.st.name : ""
                    elide: Text.ElideRight
                    font.bold: true
                }

                // The icon and the name, padded to the row's height: click selects, drag moves
                // the item in the tree (or out of the panel), double click opens.
                MouseArea {
                    id: nameArea
                    objectName: "spName_" + r.row.uid
                    x: icon.x - 6 * root.u
                    width: Math.min(nameText.x + Math.min(nameText.implicitWidth, nameText.width) + 10 * root.u, parent.width) - x
                    height: parent.height
                    preventStealing: true
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    property real pressY: 0
                    property bool moved: false
                    property bool menu: false
                    onPressed: function(mouse) {
                        root.focusList()
                        moved = false
                        pressY = mouse.y
                        menu = mouse.button === Qt.RightButton
                        if (menu)
                            root.openItemMenu(nameArea, mouse.x, mouse.y, r.row.uid)
                        else
                            root.pressUid = r.row.uid       // selected when the click is over
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed || menu)
                            return
                        if (!moved && Math.abs(mouse.y - pressY) > 6 * root.u) {
                            moved = true
                            root.dragUid = r.row.uid
                            root.dropWhere = ""
                            root.dragData = root.backend.beginDrag(r.row.uid)
                            root.dragging = true
                        }
                        if (moved) {
                            var q = nameArea.mapToItem(root, mouse.x, mouse.y)
                            if (q.x < 0 || q.y < 0 || q.x > root.width || q.y > root.height) {
                                // out of the panel: hand over to a system drag
                                root.dragging = false
                                root.dropWhere = ""
                                root.pressUid = -1
                                moved = false
                                if (root.dragData !== "") {
                                    root.backend.externalDrag(r.row.uid)
                                    dragProxy.Drag.mimeData = { "ProjectPanelDragMimeTypeKey": root.dragData }
                                    dragProxy.Drag.active = true
                                } else {
                                    root.backend.endDrag()
                                }
                            } else {
                                root.dragMoved(nameArea.mapToItem(list, mouse.x, mouse.y).y)
                            }
                        }
                    }
                    onReleased: function(mouse) {
                        root.pressUid = -1
                        if (menu)
                            return
                        var ctrl = (mouse.modifiers & Qt.ControlModifier) !== 0
                        if (moved)
                            root.dragDropped(ctrl)
                        else
                            root.backend.select(r.row.uid, ctrl, (mouse.modifiers & Qt.ShiftModifier) !== 0)
                        moved = false
                    }
                    onCanceled: { moved = false; root.pressUid = -1; root.dragging = false; root.backend.endDrag() }
                    onDoubleClicked: root.backend.openItem(r.row.uid)
                }
                UICore.ToolTip {
                    visible: nameArea.containsMouse && !nameArea.pressed && !!r.st.info && !root.dragging && !listPopup.opened
                    delay: 900
                    text: r.st.info ? r.st.info : ""
                }
            }

            // the other columns, as the title bar orders them
            Repeater {
                model: root.colLayout.length
                UICore.Text {
                    required property int index
                    readonly property var col: root.colLayout[index] ? root.colLayout[index] : ({ id: "Name", x: 0, width: 0 })
                    visible: col.id !== "Name"
                    x: col.x + 6 * root.u
                    width: Math.max(0, col.width - 10 * root.u)
                    anchors.verticalCenter: parent.verticalCenter
                    text: col.id !== "Name" && r.st.cells && r.st.cells[col.id] ? r.st.cells[col.id] : ""
                    elide: col.id === "File Path" ? Text.ElideLeft : Text.ElideRight
                    color: UICore.Theme.disabledTextColor
                }
            }

            // drop marks: a line between rows, a frame on the folder that takes the drop
            Rectangle {
                visible: r.dropHere && root.dropWhere !== "into"
                x: root.nameX + r.indent
                y: root.dropWhere === "before" ? 0 : parent.height - height
                width: parent.width - x
                height: Math.max(2, Math.round(2 * root.u))
                color: UICore.Theme.textColor
            }
            Rectangle {
                visible: r.dropHere && root.dropWhere === "into"
                anchors.fill: parent
                color: "transparent"
                border.width: Math.max(1, Math.round(root.u))
                border.color: UICore.Theme.textColor
            }
        }
    }

    Rectangle {
        objectName: "spMarquee"
        visible: root.marquee
        x: Math.min(root.mx0, root.mx1)
        y: Math.max(list.y, Math.min(root.my0, root.my1))
        width: Math.abs(root.mx1 - root.mx0)
        height: Math.max(0, Math.min(list.y + list.height, Math.max(root.my0, root.my1)) - y)
        color: Qt.rgba(0.23, 0.5, 0.85, 0.18)
        border.width: 1
        border.color: root.markColor
        z: 3
    }

    // ---------------------------------------------------------------- footer: filters
    Rectangle {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width
        height: (root.notice !== "" ? noticeText.implicitHeight + 8 * root.u : 0) + 28 * root.u
        color: root.barColor
        z: 2
        UICore.Text {
            id: noticeText
            objectName: "spNotice"
            visible: root.notice !== ""
            x: 8 * root.u
            y: 4 * root.u
            width: parent.width - 16 * root.u
            wrapMode: Text.Wrap
            color: UICore.Theme.mainYellowColor
            text: root.notice
        }
        RowLayout {
            x: 4 * root.u
            y: parent.height - 25 * root.u
            width: parent.width - 8 * root.u - root.cornerInset
            height: 22 * root.u
            spacing: 4 * root.u
            UICore.TextLineInput {
                id: filterInput
                objectName: "spFilter"
                Layout.fillWidth: true
                Layout.preferredHeight: 22 * root.u
                placeholderText: "Filter project items by name"
                onTextChanged: root.backend.setFilter(text)
            }
            Rectangle {
                id: typeButton
                objectName: "spFilterType"
                implicitWidth: typeRow.implicitWidth + 14 * root.u
                implicitHeight: 22 * root.u
                radius: 2 * root.u
                color: typeArea.containsMouse ? "#2a2a2a" : root.fieldColor
                border.width: 1
                border.color: root.backend.filterType !== "" ? root.markColor : root.fieldBorderColor
                RowLayout {
                    id: typeRow
                    anchors.centerIn: parent
                    spacing: 5 * root.u
                    UICore.Text { text: root.backend.filterType !== "" ? root.backend.filterType : "Filter Type" }
                }
                MouseArea {
                    id: typeArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        var entries = [{ id: "*", label: "All Types" }]
                        var types = root.backend.types
                        for (var i = 0; i < types.length; ++i)
                            entries.push({ id: types[i], label: types[i] })
                        root.openList(typeButton, entries, root.backend.filterType === "" ? "*" : root.backend.filterType,
                                      function(id) { root.backend.setFilterType(id === "*" ? "" : id) }, true)
                    }
                }
            }
            BarButton {
                objectName: "spClearFilter"
                iconPath: "Timeline/Remove_Filters"
                tip: "Clear the filters"
                enabled: filterInput.text !== "" || root.backend.filterType !== ""
                onClicked: { filterInput.text = ""; root.backend.setFilterType("") }
            }
        }
    }
}
