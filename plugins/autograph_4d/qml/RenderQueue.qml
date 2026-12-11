// Render Queue panel: an alternative to Autograph's Render Manager.
// Left: the queue (composition entries, their outputs, render folders) under a toolbar.
// Right: the settings of what is selected (composition, file name, path, output format, then
// the Format and Output tabs). Created by init.py with createWithInitialProperties({backend}).
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import Qt.labs.platform 1.1 as Platform
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "renderQueueRoot"

    required property QtObject backend      // rq_backend.Backend

    // Test hook: lay the content out at this width instead of the panel's (0 = off).
    property real debugWidth: 0

    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    readonly property real contentWidth: debugWidth > 0 ? Math.min(debugWidth, width) : width
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    // Fixed colours: Autograph has one (dark) theme, and its Theme colours do not offer these steps.
    readonly property color barColor: "#181818"         // the band with the buttons
    readonly property color buttonColor: "#444444"      // toolbar buttons, tabs, empty markers
    readonly property color listColor: "#0f0f0f"        // the queue
    readonly property color stripeColor: "#171717"      // every other entry
    readonly property color outputColor: "#090909"      // output rows
    readonly property color selectColor: "#183952"      // selected row
    readonly property color selectParentColor: "#121d25" // entry whose output is selected
    readonly property color paneColor: "#1c1c1c"        // the settings side
    readonly property color cardColor: "#272727"        // a group of settings
    readonly property color fieldColor: "#080808"       // boxes in the list and the header
    readonly property color fieldHoverColor: "#1d1d1d"
    readonly property color fieldBorderColor: "#262626"
    readonly property color cardFieldColor: "#1b1b1b"   // boxes on a card
    readonly property color cardFieldHoverColor: "#2e2e2e"
    readonly property color cardFieldBorderColor: "#333333"
    readonly property color tabColor: "#444444"
    readonly property color tabOnColor: UICore.Theme.highlightColor     // as the Attributes panel's tabs
    readonly property color tickColor: "#b0b0b0"        // a set marker / checkbox
    readonly property real fieldLabelWidth: Math.max(96 * u, Math.min(150 * u, detailPane.width * 0.34))
    readonly property var detail: backend.detail
    readonly property string detailKind: detail && detail.kind ? detail.kind : ""

    // Dragging rows in the list (RqRow drives these). Entries and folders move anywhere in the
    // list; outputs only among the outputs of their own composition.
    property bool dragging: false
    property string dragKind: ""        // "entry" or "out"
    property int dragUid: -1            // the row under the mouse when the drag began
    property int dragOwner: 0           // its composition, for an output
    property int dropUid: -1            // row that shows the mark
    property int dropTarget: -1         // row the backend is told
    property string dropWhere: ""       // before / after / into / end; "" = cannot drop here
    property real dropIndent: 0

    color: listColor
    clip: true

    Binding { target: root.backend; property: "active"; value: root.visible }

    RqNativeBridge {
        id: bridge
        target: root.backend.nativeItem
        Component.onCompleted: root.backend.setBridge(bridge)
    }

    function focusList() { list.forceActiveFocus() }

    // ---------------------------------------------------------------- rectangle selection
    // A press on the empty stretch of a row (right of its name / dropdown) or below the rows may
    // become a selection rectangle; the rows it covers are sent to the backend on every move.
    // Positions are in the list's own coordinates.
    property bool marquee: false
    property bool marqueeMoved: false
    property bool marqueeCtrl: false
    property real mx0: 0
    property real my0: 0
    property real mx1: 0
    property real my1: 0

    function marqueeBegin(item, x, y, ctrl) {
        var q = item.mapToItem(list, x, y)
        mx0 = q.x; my0 = q.y; mx1 = q.x; my1 = q.y
        marqueeCtrl = ctrl
        marqueeMoved = false
    }

    function marqueeMove(item, x, y) {
        var q = item.mapToItem(list, x, y)
        mx1 = q.x; my1 = q.y
        if (!marqueeMoved && (Math.abs(mx1 - mx0) > 4 || Math.abs(my1 - my0) > 4)) {
            marqueeMoved = true
            marquee = true
            backend.marqueeBegin(marqueeCtrl)
        }
        if (!marquee)
            return
        var top = Math.min(my0, my1) + list.contentY
        var bottom = Math.max(my0, my1) + list.contentY
        var uids = []
        for (var i = 0; i < list.count; ++i) {
            var it = list.itemAtIndex(i)
            if (it && it.y + it.height >= top && it.y <= bottom)
                uids.push(it.row.id)
        }
        backend.marqueeSelect(uids)
    }

    // Returns true when a rectangle was drawn (false: the press was a plain click).
    function marqueeEnd() {
        var was = marquee
        if (was)
            backend.marqueeEnd()
        marquee = false
        marqueeMoved = false
        return was
    }

    // A drag of a row starts. Entries and folders move in the list; an output only moves among its
    // entry's outputs.
    function dragStart(row) {
        dragKind = row.kind === "out" ? "out" : "entry"
        dragUid = row.id
        dragOwner = row.kind === "out" ? row.owner : 0
        dropUid = -1
        dropTarget = -1
        dropWhere = ""
        dragging = true
    }

    // Where a drop would land: the row that shows the mark, the row the backend is told, and before
    // / after / into.
    function setDrop(markUid, targetUid, where, indent) {
        dropUid = markUid
        dropTarget = targetUid
        dropWhere = where
        dropIndent = indent
    }

    // Where a dragged row would land (x, y: the mouse in the list's coordinates). Outputs: before /
    // after an output of the same composition only. Folders: top 30 % before, bottom quarter after
    // (closed folders only), else into. Entries: upper half before, else after the entry's last
    // visible output; below the last entry of a folder, the left edge means "out of the folder".
    function dragMoved(x, y) {
        var cy = y + list.contentY
        var i = list.indexAt(10, cy)
        var item = i >= 0 ? list.itemAtIndex(i) : null
        if (!item) {
            // below the rows: the end of the list
            var last = list.count > 0 && y > 0 ? list.itemAtIndex(list.count - 1) : null
            if (dragKind === "entry" && last)
                setDrop(last.row.id, -1, "end", 0)
            else
                setDrop(-1, -1, "", 0)
            return
        }
        var row = item.row
        var rel = (cy - item.y) / Math.max(1, item.height)
        var step = 16 * u
        if (dragKind === "out") {
            if (row.kind === "out" && row.owner === dragOwner)
                setDrop(row.id, row.id, rel < 0.5 ? "before" : "after", 0)
            else
                setDrop(-1, -1, "", 0)
            return
        }
        if (row.kind === "folder") {
            var closed = item.st.collapsed || !item.st.count
            if (rel < 0.3)
                setDrop(row.id, row.id, "before", 0)
            else if (closed && rel > 0.75)
                setDrop(row.id, row.id, "after", 0)
            else
                setDrop(row.id, row.id, "into", 0)
            return
        }
        if (row.kind === "comp" && rel < 0.5) {
            setDrop(row.id, row.id, "before", row.depth * step)
            return
        }
        // After an entry: the mark goes below its last visible output.
        var target = row.kind === "comp" ? row.id : row.owner
        var k = i
        while (k + 1 < list.count) {
            var next = list.itemAtIndex(k + 1)
            if (!next || next.row.kind !== "out")
                break
            k += 1
        }
        var markItem = list.itemAtIndex(k)
        var markUid = markItem ? markItem.row.id : row.id
        // Below the last entry of a folder, the left edge means "out of the folder".
        if (row.folder && row.lastInFolder && x < step)
            setDrop(markUid, row.folder, "after", 0)
        else
            setDrop(markUid, target, "after", row.folder ? step : 0)
    }

    // The mouse was let go: move the rows (with Ctrl: duplicate them) to where the mark is.
    function dragDropped(copy) {
        if (dragging && dropWhere !== "") {
            if (copy)
                backend.moveRowsCopy(dragUid, dropTarget, dropWhere)       // Ctrl: duplicate
            else
                backend.moveRows(dragUid, dropTarget, dropWhere)
        }
        dragging = false
        dropUid = -1
        dropWhere = ""
    }

    // ---------------------------------------------------------------- popups
    // The dropdown list below `item`; `done(id)` gets the chosen entry's id.
    function openList(item, entries, current, done) {
        listPopup.parent = item
        listPopup.entries = entries ? entries : []
        listPopup.current = current === undefined || current === null ? "" : String(current)
        listPopup.done = done
        listPopup.open()
    }

    // The panel's list popup: below `item`, or at the mouse when px and py are given. `done(entry)`
    // gets the choice.
    function openMenu(item, entries, done, px, py) {
        menuPopup.parent = item
        menuPopup.entries = entries
        menuPopup.done = done
        menuPopup.atMouse = px !== undefined
        menuPopup.px = px !== undefined ? px : 0
        menuPopup.py = py !== undefined ? py : 0
        menuKeys.reset()
        menuPopup.open()
    }

    // A small text field below `item`; `done(text)` is called when Enter is pressed.
    function openRename(item, text, done) {
        renamePopup.parent = item
        renamePopup.done = done
        renameInput.text = text
        renamePopup.open()
        renameInput.forceActiveFocus()
        renameInput.selectAll()
    }

    // The right-click menu of a row; what it offers depends on whether the row is a folder, an
    // entry or an output.
    function openRowMenu(item, row, px, py) {
        var entries = []
        if (row.kind === "comp")
            entries.push({ label: "Add Output", arg: "addOutput" })
        if (row.kind === "folder")
            entries.push({ label: "Rename…", arg: "rename" })
        if (row.kind !== "folder") {
            entries.push({ label: "Render Selected", arg: "quick" })
            entries.push({ label: "Move to Top Level", arg: "toRoot" })
        }
        entries.push({ label: "Remove", arg: "remove" })
        openMenu(item, entries, function(e) {
            if (e.arg === "addOutput") backend.addOutput(row.id)
            else if (e.arg === "rename") openRename(item, item.st.name, function(text) { backend.renameFolder(row.id, text) })
            else if (e.arg === "quick") backend.quickRender()
            else if (e.arg === "toRoot") backend.moveSelectionTo(-1)
            else backend.removeSelected()
        }, px, py)
    }

    // ---------------------------------------------------------------- a drag over the render markers
    // A press on a marker switches it; dragging on from there gives the marker of every row the
    // mouse passes the same state. The rows are told to the backend by index, so rows skipped
    // by a fast move, or scrolled past, are taken too.
    property int markIndex: -1
    property real markWx: 0
    property real markWy: 0
    function markPaintBegin(index, uid) {
        markScroller.y = list.height / 2    // mid-list: no scrolling until the mouse moves
        if (root.backend.markPaintBegin(uid))
            markIndex = index
    }
    function markPaintMove(wx, wy) {
        if (markIndex < 0)
            return
        markWx = wx
        markWy = wy
        var p = list.mapFromItem(null, wx, wy)
        markScroller.y = p.y
        var at = list.indexAt(list.contentX + 2, list.contentY + Math.max(0, Math.min(list.height - 1, p.y)))
        if (at < 0 || at === markIndex)
            return
        root.backend.markPaintRange(markIndex + (at > markIndex ? 1 : -1), at)
        markIndex = at
    }
    function markPaintEnd() {
        markIndex = -1
        root.backend.markPaintEnd()
    }
    AutoScroll {
        id: markScroller
        list: list
        active: root.markIndex >= 0
        onScrolled: root.markPaintMove(root.markWx, root.markWy)
    }

    // The save dialog for one output, opened at the output's current file.
    function pickOutputFile(uid, currentPath) {
        saveDialog.uid = uid
        if (currentPath) {
            var s = String(currentPath).replace(/\\/g, "/")
            saveDialog.folder = "file:///" + s.substring(0, s.lastIndexOf("/"))
            saveDialog.currentFile = "file:///" + s
        }
        saveDialog.open()
    }

    // The folder dialog for the Path field, opened at the current folder.
    function pickFolder(currentPath) {
        if (currentPath) {
            var s = String(currentPath).replace(/\\/g, "/")
            // a dot in the last name is taken for a file name: the dialog opens at its folder
            // (so a folder named like "v1.2" opens one level up)
            folderDialog.folder = "file:///" + (s.lastIndexOf(".") > s.lastIndexOf("/") ? s.substring(0, s.lastIndexOf("/")) : s)
        }
        folderDialog.open()
    }

    Platform.FileDialog {
        id: saveDialog
        property int uid: -1
        title: "Output file"
        fileMode: Platform.FileDialog.SaveFile
        onAccepted: root.backend.setOutputFile(uid, String(file))
    }

    Platform.FolderDialog {
        id: folderDialog
        title: "Export folder"
        onAccepted: root.backend.setPath(String(folder))
    }

    // Dropdown list (entries {id, label, sep, depth}); done(id). Older than
    // components/MenuPopup.qml, which the other panels use.
    UICore.Popup {
        id: listPopup
        property var entries: []
        property string current: ""
        property var done: null
        x: 0
        y: parent ? parent.height + 2 : 0
        width: parent ? Math.max(170 * root.u, parent.width) : 170 * root.u
        padding: 4 * root.u
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onAboutToShow: listKeys.reset(listPopup.current)
        function choose(id) {
            var fn = listPopup.done
            listPopup.close()
            if (fn)
                fn(id)
        }
        // Arrow keys and Enter, as in Autograph's own lists
        ListKeys {
            id: listKeys
            view: listView
            entries: listPopup.entries
            onChosen: function(entry) { listPopup.choose(entry.id) }
        }
        contentItem: ListView {
            id: listView
            clip: true
            focus: true
            Keys.onShortcutOverride: function(event) { event.accepted = listKeys.owns(event) }
            Keys.onPressed: function(event) { listKeys.handle(event) }
            implicitHeight: Math.min(340 * root.u, contentHeight)
            model: listPopup.entries
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: listView.contentHeight > listView.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Rectangle {
                id: listEntry
                required property var modelData
                required property int index
                readonly property bool isSep: !!modelData.sep
                width: listView.width
                height: 22 * root.u
                color: !isSep && (listHover.hovered || listKeys.cursor === index) ? UICore.Theme.hoverColor
                       : (!isSep && String(modelData.id) === listPopup.current ? UICore.Theme.lightBackgroundColor : "transparent")
                HoverHandler { id: listHover }
                UICore.Text {
                    anchors.verticalCenter: parent.verticalCenter
                    x: (listEntry.isSep ? 4 : 12) * root.u + (listEntry.modelData.depth ? listEntry.modelData.depth * 10 * root.u : 0)
                    width: parent.width - x - 10 * root.u
                    text: listEntry.modelData.label
                    elide: Text.ElideRight
                    font.bold: listEntry.isSep
                    color: listEntry.isSep ? UICore.Theme.disabledTextColor : UICore.Theme.textColor
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: !listEntry.isSep
                    onClicked: listPopup.choose(listEntry.modelData.id)
                }
            }
        }
    }

    // Right-click and small command menus (entries {label, arg}); done(entry). Older than
    // components/MenuPopup.qml, which the other panels use.
    UICore.Popup {
        id: menuPopup
        property var entries: []
        property var done: null
        property bool atMouse: false
        property real px: 0
        property real py: 0
        x: atMouse ? px : 0
        y: atMouse ? py : (parent ? parent.height + 2 : 0)
        padding: 4 * root.u
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        function choose(entry) {
            var fn = menuPopup.done
            menuPopup.close()
            if (fn)
                fn(entry)
        }
        ListKeys {
            id: menuKeys
            view: menuList
            entries: menuPopup.entries
            onChosen: function(entry) { menuPopup.choose(entry) }
        }
        contentItem: ListView {
            id: menuList
            clip: true
            focus: true
            Keys.onShortcutOverride: function(event) { event.accepted = menuKeys.owns(event) }
            Keys.onPressed: function(event) { menuKeys.handle(event) }
            implicitWidth: 190 * root.u
            implicitHeight: Math.min(340 * root.u, contentHeight)
            model: menuPopup.entries
            boundsBehavior: Flickable.StopAtBounds
            delegate: Rectangle {
                id: menuEntry
                required property var modelData
                required property int index
                width: menuList.width
                height: 22 * root.u
                color: menuHover.hovered || menuKeys.cursor === index ? UICore.Theme.hoverColor : "transparent"
                HoverHandler { id: menuHover }
                UICore.Text {
                    anchors.verticalCenter: parent.verticalCenter
                    x: 8 * root.u
                    width: parent.width - 2 * x
                    text: menuEntry.modelData.label
                    elide: Text.ElideRight
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: menuPopup.choose(menuEntry.modelData)
                }
            }
        }
    }

    UICore.Popup {
        id: renamePopup
        property var done: null
        x: 0
        y: parent ? parent.height + 2 : 0
        padding: 6 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: UICore.TextLineInput {
            id: renameInput
            implicitWidth: 190 * root.u
            onAccepted: {
                var fn = renamePopup.done
                var text = renameInput.text
                renamePopup.close()
                if (fn && text.trim() !== "")
                    fn(text)
            }
            UICore.MouseDefocuser.enabled: false
        }
    }

    // A dark input box with a dropdown arrow, used for the choices of the details header.
    component ChoiceBox: Rectangle {
        id: cb
        property string text: ""
        property string iconUrl: ""
        signal activated()
        implicitHeight: 24 * root.u
        radius: 4 * root.u
        color: cbHover.hovered ? root.fieldHoverColor : root.fieldColor
        border.width: 1
        border.color: root.fieldBorderColor
        HoverHandler { id: cbHover }
        IconImage {
            visible: cb.iconUrl !== ""
            x: 6 * root.u
            anchors.verticalCenter: parent.verticalCenter
            source: cb.iconUrl
            sourceSize: Qt.size(14 * root.u, 14 * root.u)
            color: UICore.Theme.textColor
        }
        UICore.Text {
            anchors.left: parent.left
            anchors.leftMargin: (cb.iconUrl !== "" ? 26 : 8) * root.u
            anchors.right: cbArrow.left
            anchors.verticalCenter: parent.verticalCenter
            text: cb.text
            elide: Text.ElideRight
        }
        Chevron { id: cbArrow; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; enabled: false }
        MouseArea { anchors.fill: parent; onClicked: cb.activated() }
    }

    // A toolbar button of the band: one of Autograph's icons on a grey square.
    component BarButton: Rectangle {
        id: bb
        property alias iconPath: bbBtn.iconPath
        property alias tip: bbBtn.tip
        signal clicked()
        implicitWidth: 28 * root.u
        implicitHeight: 24 * root.u
        radius: 2 * root.u
        color: root.buttonColor
        IconBtn {
            id: bbBtn
            anchors.fill: parent
            onClicked: bb.clicked()
        }
    }

    Item {
        id: content
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        width: root.contentWidth

        readonly property real listWidth: Math.max(220 * root.u, Math.min(width - 200 * root.u, width * root.backend.split))

        // ------------------------------------------------------------ the band with the buttons
        // Add, render, quick render, folder, mark; then the overall progress. The band runs over
        // the whole panel, its controls stay above the queue.
        Rectangle {
            id: bar
            width: parent.width
            height: 34 * root.u
            color: root.barColor
            RowLayout {
                x: 6 * root.u
                width: content.listWidth - 12 * root.u
                height: parent.height
                spacing: 4 * root.u
                BarButton {
                    objectName: "rqAdd"
                    iconPath: "Params/Add_Element"
                    tip: "Add the timeline's composition to the queue"
                    enabled: !root.backend.rendering
                    onClicked: root.backend.addEntry()
                }
                Item { Layout.preferredWidth: 4 * root.u }
                BarButton {
                    objectName: "rqRender"
                    iconPath: root.backend.rendering ? "Viewer/Stop" : Qt.resolvedUrl("icons/rq_render.svg")
                    tip: root.backend.rendering ? "Cancel the render" : "Render everything that is marked"
                    onClicked: root.backend.rendering ? root.backend.cancel() : root.backend.render()
                }
                BarButton {
                    objectName: "rqQuick"
                    iconPath: Qt.resolvedUrl("icons/rq_quick.svg")
                    tip: "Quick render: only what is selected"
                    enabled: !root.backend.rendering && root.backend.selectionCount > 0
                    onClicked: root.backend.quickRender()
                }
                Item { Layout.preferredWidth: 4 * root.u }
                BarButton {
                    objectName: "rqFolder"
                    iconPath: Qt.resolvedUrl("icons/rq_folder.svg")
                    tip: "New render folder (selected entries move into it)"
                    onClicked: root.backend.addFolder()
                }
                BarButton {
                    id: markBtn
                    objectName: "rqMark"
                    iconPath: Qt.resolvedUrl("icons/rq_mark.svg")
                    tip: "Mark or unmark everything"
                    onClicked: root.openMenu(markBtn, [ { label: "Mark All", arg: true }, { label: "Unmark All", arg: false } ],
                                             function(e) { root.backend.markAll(e.arg) })
                }
                Rectangle {
                    objectName: "rqProgress"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 24 * root.u
                    Layout.leftMargin: 8 * root.u
                    radius: 4 * root.u
                    color: "#1a1a1a"
                    border.width: Math.max(1, Math.round(root.u))
                    border.color: "#313131"
                    clip: true
                    Rectangle {
                        height: parent.height
                        width: parent.width * Math.max(0, Math.min(1, root.backend.progress))
                        radius: parent.radius
                        color: root.tabOnColor
                    }
                    UICore.Text {
                        anchors.centerIn: parent
                        text: Math.round(root.backend.progress * 100) + "%"
                        color: root.backend.rendering ? UICore.Theme.textColor : UICore.Theme.disabledTextColor
                    }
                }
            }
        }

        // ------------------------------------------------------------ the queue
        Rectangle {
            y: bar.height
            width: content.listWidth
            height: parent.height - y
            color: root.listColor

            Rectangle {
                id: banner
                visible: !root.backend.bridgeReady
                x: 4 * root.u
                y: visible ? 4 * root.u : 0
                width: parent.width - 8 * root.u
                height: visible ? bannerText.implicitHeight + 10 * root.u : 0
                radius: 3 * root.u
                color: "#4a3a1a"
                UICore.Text {
                    id: bannerText
                    anchors.fill: parent
                    anchors.margins: 5 * root.u
                    wrapMode: Text.Wrap
                    text: "Open Panels > Render Manager once. This panel reads Autograph's output settings and starts renders through it; it can stay a hidden tab."
                }
            }

            UICore.DesktopListView {
                id: list
                objectName: "rqList"
                x: 0
                y: banner.visible ? banner.y + banner.height + 4 * root.u : 0
                width: parent.width
                height: parent.height - y
                bottomMargin: 0
                model: root.backend.rows
                reuseItems: false
                focus: true
                // while a drag over the markers scrolls the list, the pressed row must stay alive
                cacheBuffer: markScroller.active ? 200000 : 320
                delegate: RqRow {
                    backend: root.backend
                    panel: root
                }
                // The keys the list handles itself. Claimed before Autograph's shortcuts see them
                // (Keys.onShortcutOverride), or a shortcut on the same key would win.
                function ownKey(event) {
                    return event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace
                        || (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier))
                        || ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2)
                            && root.detail && root.detail.kind === "folder")
                }
                Keys.onShortcutOverride: function(event) { event.accepted = ownKey(event) }
                Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
                        root.backend.removeSelected()
                        event.accepted = true
                    } else if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
                        root.backend.selectAll()
                        event.accepted = true
                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2) {
                        var d = root.detail
                        if (d && d.kind === "folder") {
                            var rows = root.backend.debugRows()     // the rows with their state; also a test hook
                            for (var i = 0; i < rows.length; ++i)
                                if (rows[i].primary && rows[i].kind === "folder") {
                                    var uid = rows[i].id
                                    root.openRename(list, rows[i].name, function(text) { root.backend.renameFolder(uid, text) })
                                    break
                                }
                            event.accepted = true
                        }
                    }
                }
            }

            // Compositions dragged in from the Project panel: an entry for each.
            DropArea {
                id: projectDrop
                objectName: "rqProjectDrop"
                anchors.fill: list
                function fits(drag) { return drag.keys.indexOf("ProjectPanelDragMimeTypeKey") >= 0 }
                onEntered: function(drag) { drag.accepted = fits(drag) }
                onDropped: function(drop) {
                    if (fits(drop)) {
                        drop.accepted = true
                        // the drag's data names what is dragged (the selection may be something else)
                        var bytes = new Uint8Array(drop.getDataAsArrayBuffer("ProjectPanelDragMimeTypeKey"))
                        var hex = ""
                        for (var i = 0; i < bytes.length && i < 200000; ++i)
                            hex += (bytes[i] < 16 ? "0" : "") + bytes[i].toString(16)
                        root.backend.addProjectDrop(hex)
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    visible: projectDrop.containsDrag
                    color: "transparent"
                    border.width: 2
                    border.color: root.tabOnColor
                }
            }

            // Click below the rows: clear the selection; a drag draws a selection rectangle.
            // (Not inside the list: the list takes the press itself, so an area behind its rows
            // never saw the click.)
            MouseArea {
                id: listEmpty
                objectName: "rqListEmpty"
                x: list.x
                y: list.y + Math.max(0, Math.min(list.height, list.contentHeight - list.contentY))
                width: list.width
                height: Math.max(0, list.y + list.height - y)
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true
                onPressed: function(mouse) {
                    root.focusList()
                    if (mouse.button === Qt.RightButton)
                        root.backend.clearSelection()
                    else
                        root.marqueeBegin(listEmpty, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
                }
                onPositionChanged: function(mouse) { if (pressed && (pressedButtons & Qt.LeftButton)) root.marqueeMove(listEmpty, mouse.x, mouse.y) }
                onReleased: function(mouse) {
                    if (mouse.button !== Qt.LeftButton)
                        return
                    if (!root.marqueeEnd() && !root.marqueeCtrl)
                        root.backend.clearSelection()
                }
                onCanceled: root.marqueeEnd()
            }

            Rectangle {
                objectName: "rqMarquee"
                visible: root.marquee
                x: list.x + Math.max(0, Math.min(root.mx0, root.mx1))
                y: list.y + Math.max(0, Math.min(root.my0, root.my1))
                width: Math.max(0, Math.min(list.width, Math.max(root.mx0, root.mx1)) - (x - list.x))
                height: Math.max(0, Math.min(list.height, Math.max(root.my0, root.my1)) - (y - list.y))
                color: Qt.rgba(0.23, 0.5, 0.85, 0.18)
                border.width: 1
                border.color: root.tabOnColor
                z: 3
            }

            UICore.Text {
                visible: !root.backend.hasEntries
                x: 12 * root.u
                y: list.y + 12 * root.u
                width: parent.width - 24 * root.u
                wrapMode: Text.Wrap
                color: UICore.Theme.disabledTextColor
                text: "The queue is empty. Use + to add the composition that is open in the timeline."
            }
        }

        // ------------------------------------------------------------ divider
        Rectangle {
            id: splitter
            x: content.listWidth
            y: bar.height
            width: Math.max(1, Math.round(3 * root.u))
            height: parent.height - y
            // the two sides just meet; the handle shows when the mouse is on it
            color: splitArea.containsMouse || splitArea.pressed ? root.tabOnColor : root.paneColor
            MouseArea {
                id: splitArea
                anchors.fill: parent
                anchors.leftMargin: -3 * root.u
                anchors.rightMargin: -3 * root.u
                hoverEnabled: true
                cursorShape: Qt.SplitHCursor
                preventStealing: true
                onPositionChanged: function(mouse) {
                    if (pressed && content.width > 0)
                        root.backend.split = mapToItem(content, mouse.x, mouse.y).x / content.width
                }
                onDoubleClicked: root.backend.split = 0.42
            }
        }

        // ------------------------------------------------------------ details
        Rectangle {
            id: detailPane
            objectName: "rqDetails"
            x: splitter.x + splitter.width
            y: bar.height
            width: parent.width - x
            height: parent.height - y
            color: root.paneColor
            clip: true

            UICore.Text {
                visible: root.detailKind === ""
                x: 12 * root.u
                y: 12 * root.u
                width: parent.width - 24 * root.u
                wrapMode: Text.Wrap
                color: UICore.Theme.disabledTextColor
                text: "Select a composition or an output to see its settings."
            }

            ColumnLayout {
                visible: root.detailKind !== ""
                anchors.fill: parent
                anchors.topMargin: 4 * root.u
                spacing: 4 * root.u

                // Header: what is rendered and where to.
                GridLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 6 * root.u
                    Layout.rightMargin: 6 * root.u
                    columns: 3
                    columnSpacing: 6 * root.u
                    rowSpacing: 4 * root.u

                    UICore.Text {
                        visible: root.detailKind === "folder"
                        text: "Folder Name"
                        font: UICore.Theme.panelTitleFont
                        Layout.preferredWidth: root.fieldLabelWidth - 20 * root.u
                    }
                    UICore.TextLineInput {
                        id: folderInput
                        objectName: "rqDetailFolderName"
                        visible: root.detailKind === "folder"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 24 * root.u
                        Binding {
                            target: folderInput
                            property: "text"
                            when: !folderInput.activeFocus
                            value: root.detail.folderName ? root.detail.folderName : ""
                            restoreMode: Binding.RestoreNone
                        }
                        onEditingFinished: if (root.detailKind === "folder" && text.trim() !== "" && text !== root.detail.folderName)
                                               root.backend.renameFolder(root.detail.uid, text)
                    }
                    Item { visible: root.detailKind === "folder"; Layout.preferredWidth: 20 * root.u }

                    UICore.Text {
                        visible: root.detailKind === "folder"
                        text: "Contents"
                        font: UICore.Theme.panelTitleFont
                    }
                    UICore.Text {
                        visible: root.detailKind === "folder"
                        text: (root.detail.folderCount ? root.detail.folderCount : 0) + (root.detail.folderCount === 1 ? " composition" : " compositions")
                        color: UICore.Theme.disabledTextColor
                        Layout.fillWidth: true
                        Layout.columnSpan: 2
                    }

                    UICore.Text {
                        visible: root.detailKind !== "folder"
                        text: "Composition"
                        font: UICore.Theme.panelTitleFont
                        Layout.preferredWidth: root.fieldLabelWidth - 20 * root.u
                    }
                    ChoiceBox {
                        id: compChoice
                        objectName: "rqDetailComposition"
                        visible: root.detailKind !== "folder"
                        Layout.fillWidth: true
                        iconUrl: root.appIcons + "Medias_Types/Composition"
                        text: root.detail.compName ? root.detail.compName : ""
                        onActivated: root.openList(compChoice, root.backend.compositions, root.detail.compId,
                                                   function(id) { root.backend.setComposition(-1, id) })
                    }
                    Item { visible: root.detailKind !== "folder"; Layout.preferredWidth: 20 * root.u }

                    UICore.Text {
                        visible: root.detailKind === "out"
                        text: "File Name"
                        font: UICore.Theme.panelTitleFont
                    }
                    UICore.TextLineInput {
                        id: nameInput
                        objectName: "rqDetailFileName"
                        visible: root.detailKind === "out"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 24 * root.u
                        Binding {
                            target: nameInput
                            property: "text"
                            when: !nameInput.activeFocus
                            value: root.detail.fileName ? root.detail.fileName : ""
                            restoreMode: Binding.RestoreNone
                        }
                        onEditingFinished: if (text !== root.detail.fileName) root.backend.setFileName(text)
                        // Where the text cursor was when the field was left: a click on the
                        // token list beside it may take the keyboard away first.
                        property int leftAt: -1
                        property int leftEnd: -1
                        property real leftWhen: 0
                        onActiveFocusChanged: {
                            if (!activeFocus) {
                                leftAt = selectedText.length > 0 ? selectionStart : cursorPosition
                                leftEnd = selectedText.length > 0 ? selectionEnd : cursorPosition
                                leftWhen = Date.now()
                            }
                        }
                        // The place a token goes to: [start, end] of the cursor or the selected
                        // text, or [-1, -1] (= the end) when the field is not being typed in.
                        function tokenPlace() {
                            if (activeFocus)
                                return selectedText.length > 0 ? [selectionStart, selectionEnd] : [cursorPosition, cursorPosition]
                            if (leftAt >= 0 && Date.now() - leftWhen < 1500)
                                return [leftAt, leftEnd]
                            return [-1, -1]
                        }
                        function addToken(token, place) {
                            // The text cursor goes behind what the token became, which is as far
                            // from the END of the text as the cursor was: $date and the like are
                            // replaced by their value at once, so the token's own length says
                            // nothing about where it ends.
                            var tail = place[0] >= 0 ? Math.max(0, text.length - Math.max(place[0], place[1])) : 0
                            var now = root.backend.insertNameToken(text, token, place[0], place[1])
                            text = now
                            if (place[0] >= 0) {
                                forceActiveFocus()
                                cursorPosition = Math.max(0, now.length - tail)
                            }
                        }
                        UICore.ToolTip {
                            visible: nameInput.hovered && !nameInput.activeFocus
                            delay: 800
                            text: "$comp stands for the composition's name. Image sequences get #### for the frame number.\nThe list beside the field has every token."
                        }
                    }
                    IconBtn {
                        id: nameMenuBtn
                        visible: root.detailKind === "out"
                        iconPath: "PropertiesWindow/Forward"
                        rotation: 90
                        focusPolicy: Qt.NoFocus        // the text cursor stays in the field
                        tip: "Tokens for the file name: the chosen one goes to where the text cursor is\n(in place of selected text), or to the end when the field is not being typed in"
                        property var place: [-1, -1]
                        onPressed: place = nameInput.tokenPlace()       // before the click moves the keyboard
                        onClicked: root.openMenu(nameMenuBtn, root.backend.nameTokens(),
                                                 function(e) { nameInput.addToken(e.arg, nameMenuBtn.place) })
                    }

                    UICore.Text {
                        visible: root.detailKind !== "folder"
                        text: "Path"
                        font: UICore.Theme.panelTitleFont
                    }
                    UICore.TextLineInput {
                        id: pathInput
                        objectName: "rqDetailPath"
                        visible: root.detailKind !== "folder"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 24 * root.u
                        rightPadding: 26 * root.u
                        Binding {
                            target: pathInput
                            property: "text"
                            when: !pathInput.activeFocus
                            value: root.detail.path ? root.detail.path : ""
                            restoreMode: Binding.RestoreNone
                        }
                        onEditingFinished: if (text !== root.detail.path) root.backend.setPath(text)
                        UICore.ToolTip {
                            visible: pathInput.hovered && !pathInput.activeFocus
                            delay: 800
                            text: (root.detail.pathRelative
                                   ? (root.detail.pathFull ? "Relative to the project file. Now: " + root.detail.pathFull
                                                           : "Relative to the project file: takes effect once the project is saved")
                                   : "The export folder")
                                  + "\n./renders = a folder beside the project file,  ../renders = one folder up"
                        }
                        IconBtn {
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            iconPath: "ProjectWindow/Folder"
                            tip: "Choose the folder"
                            onClicked: root.pickFolder(root.detail.pathFull ? root.detail.pathFull : (root.detail.pathRelative ? "" : root.detail.path))
                        }
                    }
                    IconBtn {
                        id: pathMenuBtn
                        visible: root.detailKind !== "folder"
                        iconPath: "PropertiesWindow/Forward"
                        rotation: 90
                        tip: "Copy or paste the export path, or make it relative to the project file"
                        onClicked: root.openMenu(pathMenuBtn, [ { label: "Copy Export Path", arg: "copy" }, { label: "Paste Export Path", arg: "paste" },
                                                                root.detail.pathRelative ? { label: "Make Absolute", arg: "abs" }
                                                                                         : { label: "Make Relative to Project File", arg: "rel" } ],
                            function(e) {
                                if (e.arg === "rel") { root.backend.makePathRelative(); return }
                                if (e.arg === "abs") { root.backend.makePathAbsolute(); return }
                                var rows = root.backend.debugRows()     // the rows with their state; also a test hook
                                for (var i = 0; i < rows.length; ++i)
                                    if (rows[i].primary) {
                                        if (e.arg === "copy") root.backend.copyPath(rows[i].id)
                                        else root.backend.pastePath(rows[i].id)
                                    }
                            })
                    }

                    UICore.Text {
                        visible: root.detailKind === "out"
                        text: "Output"
                        font: UICore.Theme.panelTitleFont
                    }
                    ChoiceBox {
                        id: outChoice
                        objectName: "rqDetailOutput"
                        visible: root.detailKind === "out"
                        Layout.fillWidth: true
                        text: {
                            var list = root.detail.containers ? root.detail.containers : []
                            for (var i = 0; i < list.length; ++i)
                                if (list[i].id === root.detail.container && !list[i].sep)
                                    return list[i].label
                            return root.detail.container ? root.detail.container : ""
                        }
                        onActivated: root.openList(outChoice, root.detail.containers, root.detail.container,
                                                   function(id) { root.backend.setField("file.container", id) })
                    }
                    Item { visible: root.detailKind === "out"; Layout.preferredWidth: 20 * root.u }
                }

                // Tabs, as in the Attributes panel.
                Row {
                    visible: root.detailKind !== "folder"
                    Layout.leftMargin: 5 * root.u
                    Layout.topMargin: 4 * root.u
                    spacing: 2 * root.u
                    Repeater {
                        model: root.detail.hasParams
                               ? [ { id: "format", label: "Format" }, { id: "output", label: "Output" }, { id: "params", label: "Parameters" } ]
                               : [ { id: "format", label: "Format" }, { id: "output", label: "Output" } ]
                        Rectangle {
                            id: tab
                            required property var modelData
                            objectName: "rqTab_" + modelData.id
                            readonly property bool on: root.detail.tab === modelData.id
                            width: tabText.implicitWidth + 26 * root.u
                            height: 24 * root.u
                            color: on ? (tabHover.hovered ? Qt.lighter(root.tabOnColor, 1.15) : root.tabOnColor)
                                      : (tabHover.hovered ? Qt.lighter(root.tabColor, 1.25) : root.tabColor)
                            HoverHandler { id: tabHover }
                            UICore.Text {
                                id: tabText
                                anchors.centerIn: parent
                                text: tab.modelData.label
                                font: UICore.Theme.panelTitleFont
                                color: tab.on ? "white" : UICore.Theme.textColor
                            }
                            MouseArea { anchors.fill: parent; onClicked: root.backend.tab = tab.modelData.id }
                        }
                    }
                }

                Rectangle {
                    visible: root.detailKind !== "folder"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.leftMargin: 5 * root.u
                    color: root.paneColor
                    // The composition's custom parameters: Autograph's own editor, as the Render
                    // Manager shows it. In a file of its own so that a failure stays in this tab.
                    Loader {
                        id: paramsLoader
                        objectName: "rqParams"
                        anchors.fill: parent
                        anchors.margins: 6 * root.u
                        // Built again whenever the entry or its composition changes: the node's
                        // parameter model does not announce a new composition, the tree stayed blank.
                        property string key: (root.detail.uid !== undefined ? root.detail.uid : "") + "/" + (root.detail.compId ? root.detail.compId : "")
                        property bool fresh: true
                        onKeyChanged: { fresh = false; Qt.callLater(function() { if (paramsLoader) paramsLoader.fresh = true }) }
                        active: root.detail.tab === "params" && fresh
                        visible: active
                        source: "components/RqCompParams.qml"
                        onLoaded: item.instNode = Qt.binding(function() { return bridge.instNode })
                    }
                    UICore.DesktopListView {
                        id: fieldList
                        objectName: "rqFields"
                        visible: root.detail.tab !== "params"
                        anchors.fill: parent
                        bottomMargin: 0
                        // closes the last card
                        footer: Rectangle {
                            width: fieldList.width - fieldList.rightMargin
                            height: fieldList.count > 0 ? 6 * root.u : 0
                            color: root.cardColor
                        }
                        model: root.backend.fields
                        reuseItems: false
                        delegate: RqField {
                            backend: root.backend
                            panel: root
                        }
                    }
                    UICore.Text {
                        visible: fieldList.count === 0 && root.detail.tab !== "params"
                        x: 12 * root.u
                        y: 12 * root.u
                        width: parent.width - 24 * root.u
                        wrapMode: Text.Wrap
                        color: UICore.Theme.disabledTextColor
                        text: !root.backend.bridgeReady ? "These settings need the Render Manager panel (see the note on the left)."
                              : (root.backend.tab === "output" ? "Select an output to see its format, codec and preset."
                                                               : "Select a composition entry or one of its outputs.")
                    }
                }
                Item { visible: root.detailKind === "folder"; Layout.fillHeight: true }

            }
        }
    }

    // Messages from the backend (a refused setting, "render finished").
    Rectangle {
        visible: toastText.text !== ""
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        width: root.contentWidth
        height: toastText.implicitHeight + 8 * root.u
        color: "#4a3a1a"
        UICore.Text {
            id: toastText
            objectName: "rqToast"
            anchors.fill: parent
            anchors.margins: 4 * root.u
            wrapMode: Text.Wrap
        }
        Timer { id: toastTimer; interval: 6000; onTriggered: toastText.text = "" }
    }

    Connections {
        target: root.backend
        // A message from the backend: show it at the bottom of the panel for a few seconds.
        function onMessage(text) {
            toastText.text = text
            toastTimer.restart()
        }
    }
}
