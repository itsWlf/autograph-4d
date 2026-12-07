// Presets panel. On the left the folders of four categories
// (Render settings, Layer Presets, Generators, Modifiers): Favorited, All ... Presets (for
// generators and modifiers with sub-folders that follow Autograph's menus), a line, then the
// user's own folders. On the right the presets of the chosen folder, each with a star.
// Created by init.py with createWithInitialProperties({backend}); the logic is
// pp_backend.Backend. Mouse rules as in the Sources panel and the Outliner: a click selects
// when it is over, a drag moves (presets onto a folder on the left, a folder onto another one,
// a preset out of the panel onto an input or the Outliner), a right click opens a menu.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import Qt.labs.platform 1.1 as Platform
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "presetsRoot"

    required property QtObject backend      // pp_backend.Backend

    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    readonly property string presetMime: "application/x-ag4d-preset"

    // the colours every panel of the plugin uses (same values in Outliner.qml and Sources.qml)
    readonly property color barColor: "#181818"
    readonly property color buttonColor: "#444444"
    readonly property color listColor: "#151515"
    readonly property color treeColor: "#1b1b1b"
    readonly property color selectColor: "#183952"
    readonly property color fieldColor: "#080808"
    readonly property color fieldBorderColor: "#2c2c2c"
    readonly property color lineColor: "#3a3a3a"
    readonly property color markColor: "#3b7fd9"

    readonly property real rowHeight: 22 * u
    readonly property real treeWidth: Math.max(110 * u, Math.min(width - 110 * u, Math.round(width * backend.split)))

    property string notice: ""

    color: listColor
    clip: true

    Binding { target: root.backend; property: "active"; value: root.visible }

    function focusItems() { items.forceActiveFocus() }

    function itemDelegate(uid) {
        for (var i = 0; i < items.count; ++i) {
            var it = items.itemAtIndex(i)
            if (it && it.row.id === uid)
                return it
        }
        return null
    }
    function folderDelegate(uid) {
        for (var i = 0; i < tree.count; ++i) {
            var it = tree.itemAtIndex(i)
            if (it && it.row.id === uid)
                return it
        }
        return null
    }

    // ---------------------------------------------------------------- dragging
    // A preset dragged from the right: onto a folder on the left (dropFolder), between presets of
    // the user's folder shown on the right (dropItem / dropWhere), or out of the panel (a system
    // drag that the Attributes panel's inputs and the Outliner take).
    property string dragRefs: ""
    property bool itemDragging: false
    property int dropFolder: -1
    property int dropItem: -1
    property string dropWhere: ""
    // A folder of the user's dragged on the left.
    property bool folderDragging: false
    property int dragFolder: -1
    property int folderTarget: -1
    property string folderWhere: ""
    property int pressItem: -1

    // The mouse is at (x, y) of the root while a preset is dragged.
    function itemDragMoved(x, y) {
        dropFolder = -1
        dropItem = -1
        dropWhere = ""
        if (x < treeWidth) {
            var p = tree.mapFromItem(root, x, y)
            var i = tree.indexAt(10, p.y + tree.contentY)
            var it = i >= 0 ? tree.itemAtIndex(i) : null
            if (it && it.row.takesDrop && backend.canDropOnFolder(it.row.id, dragRefs))
                dropFolder = it.row.id
        } else if (backend.folderIsCustom) {
            var q = items.mapFromItem(root, x, y)
            var k = items.indexAt(10, q.y + items.contentY)
            var row = k >= 0 ? items.itemAtIndex(k) : null
            if (row) {
                dropItem = row.row.id
                dropWhere = (q.y + items.contentY - row.y) < row.height / 2 ? "before" : "after"
            }
        }
    }

    function itemDragEnd() {
        if (dropFolder >= 0)
            backend.dropOnFolder(dropFolder, dragRefs)
        else if (dropItem >= 0 && dropWhere !== "")
            backend.moveInFolder(dragRefs, dropItem, dropWhere)
        itemDragging = false
        dropFolder = -1
        dropItem = -1
        dropWhere = ""
        backend.endDrag()
    }

    // y: the mouse in the tree's coordinates while a folder is dragged.
    function folderDragMoved(y) {
        var cy = y + tree.contentY
        var i = tree.indexAt(10, cy)
        var it = i >= 0 ? tree.itemAtIndex(i) : null
        folderTarget = -1
        folderWhere = ""
        if (!it || it.row.id === dragFolder)
            return
        var src = folderDelegate(dragFolder)
        if (!src || it.row.cat !== src.row.cat)
            return
        if (it.row.kind === "folder") {
            var rel = (cy - it.y) / Math.max(1, it.height)
            folderTarget = it.row.id
            folderWhere = rel < 1 / 4 ? "before" : (rel > 3 / 4 ? "after" : "into")
        } else if (it.row.kind === "line" || it.row.kind === "space") {
            folderTarget = it.row.id
            folderWhere = "top"
        }
    }

    function folderDragEnd() {
        if (folderTarget >= 0 && folderWhere !== "")
            backend.moveFolder(dragFolder, folderTarget, folderWhere)
        folderDragging = false
        folderTarget = -1
        folderWhere = ""
    }

    // ---------------------------------------------------------------- menus and popups
    Item { id: menuAnchor; width: 1; height: 1 }

    function placeAnchor(item, x, y) {
        var q = item.mapToItem(root, x, y)
        menuAnchor.x = q.x
        menuAnchor.y = q.y
    }

    // The right-click menu of a preset (uid) at the mouse; the backend lists the entries and runs
    // most of them.
    function openItemMenu(item, x, y, uid) {
        placeAnchor(item, x, y)
        var entries = backend.itemMenu(uid)
        listPopup.show(menuAnchor, entries, "", function(id) {
            if (id === "rename") {
                var d = root.itemDelegate(uid)
                if (d)
                    d.startRename()
            } else if (id === "delete") {
                root.askDelete()
            } else if (id === "export") {
                root.askExport(-1)
            } else if (id === "compsAt") {
                root.openInput(menuAnchor, "1", "Layer number (1 = top)", function(text) {
                    var n = parseInt(text)
                    if (!isNaN(n))
                        root.backend.addAsLayerNumber(uid, n)
                })
            } else {
                root.backend.itemAction(uid, id)
            }
        })
    }

    // The right-click menu of a folder (uid) at the mouse; the backend lists the entries and runs
    // most of them.
    function openFolderMenu(item, x, y, uid) {
        placeAnchor(item, x, y)
        var entries = backend.folderMenu(uid)
        if (entries.length === 0)
            return
        listPopup.show(menuAnchor, entries, "", function(id) {
            if (id === "rename") {
                var d = root.folderDelegate(uid)
                if (d)
                    d.startRename()
            } else if (id === "delete") {
                confirmPopup.ask("Delete this folder and the folders in it? The presets in them are not deleted.", "Delete Folder",
                                 function() { root.backend.deleteFolder(uid) })
            } else if (id === "export") {
                root.askExport(uid)
            } else if (id === "import") {
                root.askImport(uid)
            } else {
                root.backend.folderAction(uid, id)
            }
        })
    }

    // Export: a save dialog, then the selection (folderUid -1; with nothing selected, what the
    // list shows) or everything a row on the left holds goes into one file.
    function askExport(folderUid) {
        exportDialog.folderUid = folderUid
        // the first time, in the Documents folder; afterwards where the last export went
        var dir = String(exportDialog.folder)
        if (dir === "")
            dir = String(Platform.StandardPaths.writableLocation(Platform.StandardPaths.DocumentsLocation))
        exportDialog.folder = dir
        exportDialog.currentFile = dir + "/" + backend.exportName()
        exportDialog.open()
    }

    // Import: an open dialog; the presets of the chosen file are added, and also put into the
    // user's folder the menu was opened on (folderUid; -1: none).
    function askImport(folderUid) {
        importDialog.folderUid = folderUid
        importDialog.open()
    }

    Platform.FileDialog {
        id: exportDialog
        property int folderUid: -1
        title: "Export presets"
        fileMode: Platform.FileDialog.SaveFile
        defaultSuffix: "ag4dpresets"
        nameFilters: ["Autograph 4D presets (*.ag4dpresets)", "All files (*)"]
        onAccepted: {
            if (folderUid >= 0)
                root.backend.exportFolder(folderUid, String(file))
            else
                root.backend.exportSelection(String(file))
        }
    }

    Platform.FileDialog {
        id: importDialog
        property int folderUid: -1
        title: "Import presets"
        fileMode: Platform.FileDialog.OpenFiles
        nameFilters: ["Autograph 4D presets (*.ag4dpresets *.json)", "All files (*)"]
        onAccepted: {
            for (var i = 0; i < files.length; ++i)
                root.backend.importPresets(String(files[i]), folderUid)
        }
    }

    // Delete (key or menu): inside a user folder it only takes the selection out of the folder;
    // built-in output presets cannot be deleted (notice); anything else is deleted after a question.
    function askDelete() {
        var q = backend.deleteQuestion()
        if (q.remove) {
            backend.removeFromFolder()
            return
        }
        if (q.count === 0) {
            if (q.builtin > 0)
                root.showNotice("The presets that come with the Render Queue cannot be deleted.")
            return
        }
        confirmPopup.ask(q.text, q.count > 1 ? "Delete Presets" : "Delete Preset", function() { root.backend.deleteSelected() })
    }

    // A small text field below `item`; `done(text)` is called when Enter is pressed.
    function openInput(item, text, hint, done) {
        inputPopup.parent = item
        inputPopup.done = done
        inputField.placeholderText = hint || ""
        inputField.text = text
        inputPopup.open()
        inputField.forceActiveFocus()
        inputField.selectAll()
    }

    function showNotice(text) { root.notice = text; noticeTimer.restart() }

    MenuPopup { id: listPopup; namePrefix: "pp"; lineColor: root.lineColor }

    UICore.Popup {
        id: inputPopup
        objectName: "ppInputPopup"
        property var done: null
        x: 0
        y: parent ? parent.height + 2 : 0
        padding: 6 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: UICore.TextLineInput {
            id: inputField
            objectName: "ppInputField"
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

    // "Delete ...?": a question with two buttons.
    UICore.Popup {
        id: confirmPopup
        objectName: "ppConfirm"
        property var action: null
        property string text: ""
        property string button: "Delete"
        function ask(text, button, action) {
            confirmPopup.text = text
            confirmPopup.button = button
            confirmPopup.action = action
            open()
        }
        parent: root
        x: Math.round((root.width - width) / 2)
        y: Math.round((root.height - height) / 3)
        width: Math.min(root.width - 20 * root.u, 300 * root.u)
        padding: 10 * root.u
        modal: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: ColumnLayout {
            spacing: 10 * root.u
            UICore.Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: confirmPopup.text
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 6 * root.u
                UICore.Button { text: "Cancel"; onClicked: confirmPopup.close() }
                UICore.Button {
                    objectName: "ppConfirmYes"
                    text: confirmPopup.button
                    onClicked: {
                        var fn = confirmPopup.action
                        confirmPopup.close()
                        if (fn)
                            fn()
                    }
                }
            }
        }
    }

    // Carries presets out of the panel as a system drag; the Attributes panel's inputs and tags
    // and the Outliner read the refs from the data.
    Item {
        id: dragProxy
        Drag.dragType: Drag.Automatic
        Drag.supportedActions: Qt.CopyAction
        Drag.onDragFinished: {
            Drag.active = false
            root.backend.endDrag()
        }
    }

    // Tree arrow as in the Outliner and the Sources panel.
    component Tri: Item {
        id: tri
        property bool collapsed: false
        signal clicked()
        implicitWidth: 16 * root.u
        implicitHeight: 20 * root.u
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
        signal clicked()
        implicitWidth: 26 * root.u
        implicitHeight: 22 * root.u
        radius: 2 * root.u
        color: flat ? "transparent" : root.buttonColor
        IconBtn { id: bbBtn; anchors.fill: parent; onClicked: bb.clicked() }
    }

    // ---------------------------------------------------------------- header: navigation, filters
    Rectangle {
        id: header
        width: parent.width
        height: navRow.height + filterRow.height + 6 * root.u
        color: root.barColor
        z: 2

        Row {
            id: navRow
            x: 4 * root.u
            width: parent.width - 8 * root.u
            height: 24 * root.u
            spacing: 2 * root.u
            BarButton { objectName: "ppBack"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "PropertiesWindow/Back"; tip: "Back"; enabled: root.backend.canBack; onClicked: root.backend.goBack() }
            BarButton { objectName: "ppForward"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "PropertiesWindow/Forward"; tip: "Forward"; enabled: root.backend.canForward; onClicked: root.backend.goForward() }
            BarButton { objectName: "ppUp"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "PropertiesWindow/Up"; tip: "Up to the folder around this one"; enabled: root.backend.canUp; onClicked: root.backend.goUp() }
            BarButton { objectName: "ppHome"; flat: true; anchors.verticalCenter: parent.verticalCenter; iconPath: "ProjectWindow/Home"; tip: "All presets of this category"; onClicked: root.backend.goHome() }
            UICore.Text {
                objectName: "ppPath"
                anchors.verticalCenter: parent.verticalCenter
                leftPadding: 6 * root.u
                width: navRow.width - x
                elide: Text.ElideLeft
                text: root.backend.folderPath
                color: UICore.Theme.disabledTextColor
            }
        }

        RowLayout {
            id: filterRow
            x: 4 * root.u
            y: navRow.height + 2 * root.u
            width: parent.width - 8 * root.u
            height: 24 * root.u
            spacing: 4 * root.u
            UICore.TextLineInput {
                id: filterInput
                objectName: "ppFilter"
                Layout.fillWidth: true
                Layout.preferredHeight: 22 * root.u
                placeholderText: "Filter presets by name"
                onTextChanged: root.backend.setFilter(text)
            }
            Rectangle {
                id: typeButton
                objectName: "ppFilterType"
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
                    IconImage { source: root.appIcons + "Timeline/Filter_Keyframe"; sourceSize: Qt.size(12 * root.u, 12 * root.u); color: UICore.Theme.textColor }
                    UICore.Text { text: root.backend.filterType !== "" ? root.backend.filterType : "Filter Type" }
                }
                MouseArea {
                    id: typeArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        var entries = [{ id: "*", label: "All Types" }, { id: "", label: "", sep: true }]
                        var types = root.backend.types
                        for (var i = 0; i < types.length; ++i) {
                            entries.push({ id: types[i], label: types[i] })
                            // after the four categories come the data types, under a heading
                            if (i === 3 && types.length > 4)
                                entries.push({ id: "", label: "Data type", sep: true })
                        }
                        listPopup.show(typeButton, entries, root.backend.filterType === "" ? "*" : root.backend.filterType,
                                       function(id) { root.backend.setFilterType(id === "*" ? "" : id) })
                    }
                }
            }
            BarButton {
                objectName: "ppClearFilter"
                iconPath: "Timeline/Remove_Filters"
                tip: "Clear the filters"
                enabled: filterInput.text !== "" || root.backend.filterType !== ""
                onClicked: { filterInput.text = ""; root.backend.setFilterType("") }
            }
            BarButton {
                objectName: "ppImport"
                iconPath: "General/Import"
                tip: "Import presets from a file"
                onClicked: root.askImport(-1)
            }
            BarButton {
                objectName: "ppExport"
                iconPath: "General/Export"
                tip: "Export the selected presets to a file\n(with none selected: the presets shown)"
                onClicked: root.askExport(-1)
            }
        }
    }

    // ---------------------------------------------------------------- left: the folders
    Rectangle {
        id: treePane
        y: header.height
        width: root.treeWidth
        height: parent.height - y - footer.height
        color: root.treeColor

        UICore.DesktopListView {
            id: tree
            objectName: "ppTree"
            anchors.fill: parent
            model: root.backend.treeRows
            reuseItems: false
            bottomMargin: 30 * root.u
            delegate: folderRow
        }

        // Below the rows: the right-click menu offers a new folder.
        MouseArea {
            id: treeEmpty
            objectName: "ppTreeEmpty"
            x: 0
            y: Math.max(0, Math.min(tree.height, tree.contentHeight - tree.contentY))
            width: parent.width
            height: Math.max(0, tree.height - y)
            acceptedButtons: Qt.RightButton
            onPressed: function(mouse) {
                var last = tree.count > 0 ? tree.itemAtIndex(tree.count - 1) : null
                root.openFolderMenu(treeEmpty, mouse.x, mouse.y, last ? last.row.id : 0)
            }
        }
    }

    // the line between the two lists: drag to resize
    Rectangle {
        id: splitter
        x: root.treeWidth
        y: header.height
        width: 1
        height: treePane.height
        color: root.lineColor
        z: 2
        MouseArea {
            anchors.fill: parent
            anchors.margins: -4 * root.u
            cursorShape: Qt.SplitHCursor
            preventStealing: true
            onPositionChanged: function(mouse) {
                if (pressed)
                    root.backend.split = mapToItem(root, mouse.x, 0).x / Math.max(1, root.width)
            }
        }
    }

    Component {
        id: folderRow
        Item {
            id: f
            required property var row
            required property var st
            required property int index
            objectName: "ppFolder_" + row.key

            readonly property bool isCat: row.kind === "cat"
            readonly property bool isLine: row.kind === "line"
            readonly property bool isSpace: row.kind === "space"
            readonly property bool folderish: !isCat && !isLine && !isSpace
            readonly property real indent: 4 * root.u + row.depth * 14 * root.u
            readonly property bool dropHere: (root.itemDragging && root.dropFolder === row.id)
                                             || (root.folderDragging && root.folderTarget === row.id)

            width: ListView.view ? ListView.view.width : 200
            height: isCat ? 22 * root.u : (isLine ? 9 * root.u : (isSpace ? 16 * root.u : root.rowHeight))

            function startRename() {
                if (row.custom)
                    root.openInput(label, f.st.name, "Folder name", function(text) { root.backend.renameFolder(f.row.id, text) })
            }

            // the category bar
            Rectangle {
                visible: f.isCat
                anchors.fill: parent
                anchors.topMargin: f.index > 0 ? 3 * root.u : 0
                color: "#202020"
                border.width: 1
                border.color: root.fieldBorderColor
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 2 * root.u
                    spacing: 2 * root.u
                    Chevron {
                        collapsed: !f.st.expanded
                        onClicked: root.backend.toggleOpen(f.row.id)
                    }
                    UICore.Text {
                        text: f.row.label
                        font.pixelSize: Math.round(11 * root.u)
                        color: UICore.Theme.disabledTextColor
                        Layout.fillWidth: true
                    }
                }
                MouseArea {
                    id: catArea
                    objectName: "ppCatArea_" + f.row.key
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton)
                            root.openFolderMenu(catArea, mouse.x, mouse.y, f.row.id)
                        else
                            root.backend.toggleOpen(f.row.id)
                    }
                }
            }

            // the line between the two fixed folders and the user's own
            Rectangle {
                visible: f.isLine
                x: 6 * root.u
                y: Math.round(parent.height / 2)
                width: parent.width - 12 * root.u
                height: 1
                color: f.dropHere ? UICore.Theme.textColor : root.lineColor
            }
            MouseArea {
                id: gapArea
                visible: f.isLine || f.isSpace
                anchors.fill: parent
                acceptedButtons: Qt.RightButton
                onPressed: function(mouse) { root.openFolderMenu(gapArea, mouse.x, mouse.y, f.row.id) }
            }

            // a folder
            Rectangle {
                visible: f.folderish
                anchors.fill: parent
                color: f.st.selected ? root.selectColor : "transparent"
                border.width: f.dropHere && root.folderWhere !== "before" && root.folderWhere !== "after" ? Math.max(1, Math.round(root.u)) : 0
                border.color: UICore.Theme.textColor
            }
            // The arrow lies above the row's mouse area (z): below it, the area took the click and
            // only a double click on the row opened the folder.
            Tri {
                objectName: "ppTri_" + f.row.key
                visible: f.folderish && !!f.st.hasKids
                z: 2
                x: f.indent
                anchors.verticalCenter: parent.verticalCenter
                collapsed: !f.st.expanded
                onClicked: root.backend.toggleOpen(f.row.id)
            }
            Image {
                id: icon
                visible: f.folderish
                x: f.indent + 17 * root.u
                anchors.verticalCenter: parent.verticalCenter
                width: 14 * root.u
                height: 14 * root.u
                sourceSize: Qt.size(14 * root.u, 14 * root.u)
                fillMode: Image.PreserveAspectFit
                source: f.row.kind === "fav" ? Qt.resolvedUrl("icons/pp_star_full.svg") : (f.row.icon ? f.row.icon : root.appIcons + "ProjectWindow/Folder")
            }
            UICore.Text {
                id: label
                visible: f.folderish
                x: icon.x + icon.width + 6 * root.u
                width: Math.max(10, parent.width - x - 4 * root.u)
                anchors.verticalCenter: parent.verticalCenter
                text: f.st.name ? f.st.name : f.row.label
                elide: Text.ElideRight
                font.bold: true
            }
            UICore.ToolTip {
                visible: folderArea.containsMouse && f.folderish && !root.itemDragging && !listPopup.opened
                delay: 900
                text: (f.st.count === 1 ? "1 preset" : f.st.count + " presets")
                      + (f.row.kind === "fav" ? "\nDrag presets here to mark them as favourites" : "")
                      + (f.row.custom ? "\nDrag presets here to add them; drag the folder to move it\nDouble click: rename" : "")
            }
            MouseArea {
                id: folderArea
                objectName: "ppFolderArea_" + f.row.key
                visible: f.folderish
                anchors.fill: parent
                hoverEnabled: true
                preventStealing: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                property real pressY: 0
                property bool moved: false
                onPressed: function(mouse) {
                    moved = false
                    pressY = mouse.y
                    if (mouse.button === Qt.RightButton)
                        root.openFolderMenu(folderArea, mouse.x, mouse.y, f.row.id)
                }
                onPositionChanged: function(mouse) {
                    if (!pressed || !f.row.custom || (pressedButtons & Qt.RightButton))
                        return
                    if (!moved && Math.abs(mouse.y - pressY) > 6 * root.u) {
                        moved = true
                        root.dragFolder = f.row.id
                        root.folderDragging = true
                    }
                    if (moved)
                        root.folderDragMoved(folderArea.mapToItem(tree, mouse.x, mouse.y).y)
                }
                onReleased: function(mouse) {
                    if (mouse.button === Qt.RightButton)
                        return
                    if (moved)
                        root.folderDragEnd()
                    else
                        root.backend.selectFolder(f.row.id)
                    moved = false
                }
                onCanceled: { moved = false; root.folderDragging = false }
                onDoubleClicked: function(mouse) {
                    if (f.row.custom)
                        f.startRename()
                    else if (f.st.hasKids)
                        root.backend.toggleOpen(f.row.id)
                }
            }
            // drop marks of a folder dragged before / after another
            Rectangle {
                visible: root.folderDragging && root.folderTarget === f.row.id && (root.folderWhere === "before" || root.folderWhere === "after")
                x: f.indent
                y: root.folderWhere === "before" ? 0 : parent.height - height
                width: parent.width - x
                height: Math.max(2, Math.round(2 * root.u))
                color: UICore.Theme.textColor
            }
        }
    }

    // ---------------------------------------------------------------- right: the presets
    UICore.DesktopListView {
        id: items
        objectName: "ppItems"
        x: root.treeWidth + 1
        y: header.height
        width: parent.width - x
        height: parent.height - y - footer.height
        model: root.backend.itemRows
        reuseItems: false
        focus: true
        delegate: presetRow
        bottomMargin: 20 * root.u

        function ownKey(event) {
            var ctrl = (event.modifiers & Qt.ControlModifier) !== 0
            return event.key === Qt.Key_Up || event.key === Qt.Key_Down || event.key === Qt.Key_Delete
                || event.key === Qt.Key_Backspace || event.key === Qt.Key_Return || event.key === Qt.Key_Enter
                || event.key === Qt.Key_F2 || (ctrl && (event.key === Qt.Key_A || event.key === Qt.Key_D))
        }
        Keys.onShortcutOverride: function(event) { event.accepted = ownKey(event) }
        Keys.onPressed: function(event) {
            var ctrl = (event.modifiers & Qt.ControlModifier) !== 0
            if (event.key === Qt.Key_Up || event.key === Qt.Key_Down) {
                var at = root.backend.keyNav(event.key === Qt.Key_Up ? "up" : "down", (event.modifiers & Qt.ShiftModifier) !== 0)
                if (at >= 0)
                    Qt.callLater(function() { items.positionViewAtIndex(at, ListView.Contain) })
                event.accepted = true
            } else if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
                root.askDelete()
                event.accepted = true
            } else if (ctrl && event.key === Qt.Key_A) {
                root.backend.selectAll()
                event.accepted = true
            } else if (ctrl && event.key === Qt.Key_D) {
                root.backend.duplicateSelected()
                event.accepted = true
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2) {
                for (var i = 0; i < items.count; ++i) {
                    var it = items.itemAtIndex(i)
                    if (it && it.st.primary) {
                        if (event.key === Qt.Key_F2)
                            it.startRename()
                        else
                            root.backend.activate(it.row.id)
                        break
                    }
                }
                event.accepted = true
            }
        }
    }

    // ---------------------------------------------------------------- rectangle selection
    // A press beside a preset's icon and name, or below the presets, may become a selection
    // rectangle (the Sources panel's mechanics). Without a move it is a click: on a row it
    // selects that preset, below the rows it clears the selection.
    property bool marquee: false
    property bool marqueeMoved: false
    property bool marqueeCtrl: false
    property bool marqueeShift: false
    property int marqueeRow: -1
    property real mx0: 0
    property real my0: 0
    property real mx1: 0
    property real my1: 0

    function marqueeBegin(item, x, y, modifiers, rowId) {
        var q = item.mapToItem(root, x, y)
        mx0 = q.x; my0 = q.y; mx1 = q.x; my1 = q.y
        marqueeCtrl = (modifiers & Qt.ControlModifier) !== 0
        marqueeShift = (modifiers & Qt.ShiftModifier) !== 0
        marqueeRow = rowId
        marqueeMoved = false
        focusItems()
    }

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
        var top = Math.min(my0, my1) - items.y + items.contentY
        var bottom = Math.max(my0, my1) - items.y + items.contentY
        var uids = []
        for (var i = 0; i < items.count; ++i) {
            var it = items.itemAtIndex(i)
            if (it && it.y + it.height >= top && it.y <= bottom)
                uids.push(it.row.id)
        }
        backend.marqueeSelect(uids)
    }

    function marqueeEnd() {
        if (marquee)
            backend.marqueeEnd()
        else if (marqueeRow >= 0)
            backend.selectItem(marqueeRow, marqueeCtrl, marqueeShift)
        else if (!marqueeCtrl)
            backend.clearSelection()
        marquee = false
        marqueeMoved = false
        marqueeRow = -1
    }

    // below the presets: a click clears the selection, a drag draws the rectangle
    MouseArea {
        id: itemsEmpty
        objectName: "ppItemsEmpty"
        x: items.x
        y: items.y + Math.max(0, Math.min(items.height, items.contentHeight - items.contentY))
        width: items.width
        height: Math.max(0, items.y + items.height - y)
        preventStealing: true
        onPressed: function(mouse) { root.marqueeBegin(itemsEmpty, mouse.x, mouse.y, mouse.modifiers, -1) }
        onPositionChanged: function(mouse) { if (pressed) root.marqueeMove(itemsEmpty, mouse.x, mouse.y) }
        onReleased: root.marqueeEnd()
        onCanceled: root.marqueeEnd()
    }

    Rectangle {
        objectName: "ppMarquee"
        visible: root.marquee
        x: Math.max(items.x, Math.min(root.mx0, root.mx1))
        y: Math.max(items.y, Math.min(root.my0, root.my1))
        width: Math.max(0, Math.max(root.mx0, root.mx1) - x)
        height: Math.max(0, Math.min(items.y + items.height, Math.max(root.my0, root.my1)) - y)
        color: Qt.rgba(0.23, 0.5, 0.85, 0.18)
        border.width: 1
        border.color: root.markColor
        z: 3
    }

    UICore.Text {
        objectName: "ppEmptyText"
        visible: items.count === 0
        x: items.x + 10 * root.u
        y: items.y + 10 * root.u
        width: items.width - 20 * root.u
        wrapMode: Text.Wrap
        color: UICore.Theme.disabledTextColor
        text: root.backend.filterText !== "" || root.backend.filterType !== "" ? "No preset here matches the filter."
              : root.backend.folderKey.indexOf("fav:") === 0 ? "No favourites yet. Click a preset's star, or drag presets onto Favorited."
              : root.backend.folderIsCustom ? "This folder is empty. Drag presets here from the other folders."
              : root.backend.folderKey.indexOf(":render") > 0 ? "Save output presets in the Render Queue: Output tab, Preset, Save."
              : root.backend.folderKey.indexOf(":layer") > 0 ? "Save a layer preset in the Outliner: right-click a layer, Save as Layer Preset."
              : "Save generator and modifier presets in the Attributes panel: open the effect, then the star next to its name."
    }

    Component {
        id: presetRow
        Item {
            id: r
            required property var row
            required property var st
            objectName: "ppItem_" + row.ref

            readonly property bool dropMark: root.itemDragging && root.dropItem === row.id && root.dropWhere !== ""

            width: ListView.view ? ListView.view.width : 200
            height: root.rowHeight

            function startRename() {
                root.openInput(nameText, r.st.name, "Preset name", function(text) { root.backend.renameItem(r.row.id, text) })
            }

            Rectangle {
                anchors.fill: parent
                color: r.st.selected ? root.selectColor
                     : root.pressItem === r.row.id ? Qt.darker(root.selectColor, 1.6) : "transparent"
            }
            Image {
                id: icon
                x: 6 * root.u
                anchors.verticalCenter: parent.verticalCenter
                width: 16 * root.u
                height: 16 * root.u
                sourceSize: Qt.size(16 * root.u, 16 * root.u)
                fillMode: Image.PreserveAspectFit
                source: r.st.icon ? r.st.icon : root.appIcons + "Panels/Presets/Apply_Preset"
                opacity: r.st.dim ? 0.35 : 1
            }
            UICore.Text {
                id: nameText
                x: icon.x + icon.width + 8 * root.u
                width: Math.max(10, star.x - x - 4 * root.u)
                anchors.verticalCenter: parent.verticalCenter
                text: r.st.name ? r.st.name : ""
                elide: Text.ElideRight
                font.bold: true
                font.italic: !!r.st.builtin
                opacity: r.st.dim ? 0.4 : 1
            }
            // beside the icon and the name: a rectangle selection may start here (a plain
            // click still selects the preset); right click: the menu
            MouseArea {
                id: bandArea
                objectName: "ppBand_" + r.row.ref
                anchors.fill: parent
                anchors.rightMargin: star.width + 6 * root.u
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true
                property bool menu: false
                onPressed: function(mouse) {
                    menu = mouse.button === Qt.RightButton
                    if (menu) {
                        root.focusItems()
                        root.openItemMenu(bandArea, mouse.x, mouse.y, r.row.id)
                    } else {
                        root.marqueeBegin(bandArea, mouse.x, mouse.y, mouse.modifiers, r.row.id)
                    }
                }
                onPositionChanged: function(mouse) { if (pressed && !menu) root.marqueeMove(bandArea, mouse.x, mouse.y) }
                onReleased: if (!menu) root.marqueeEnd()
                onCanceled: root.marqueeEnd()
                onDoubleClicked: function(mouse) {
                    if (mouse.button === Qt.LeftButton)
                        root.backend.activate(r.row.id)
                }
            }
            // the icon and the name select and drag
            MouseArea {
                id: itemArea
                objectName: "ppItemArea_" + r.row.ref
                x: 0
                y: 0
                height: parent.height
                width: Math.min(star.x - 6 * root.u, nameText.x + Math.min(nameText.width, nameText.implicitWidth) + 6 * root.u)
                hoverEnabled: true
                preventStealing: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                property real px: 0
                property real py: 0
                property bool moved: false
                onPressed: function(mouse) {
                    root.focusItems()
                    moved = false
                    px = mouse.x
                    py = mouse.y
                    if (mouse.button === Qt.RightButton)
                        root.openItemMenu(itemArea, mouse.x, mouse.y, r.row.id)
                    else
                        root.pressItem = r.row.id
                }
                onPositionChanged: function(mouse) {
                    if (!pressed || (pressedButtons & Qt.RightButton))
                        return
                    if (!moved && Math.abs(mouse.y - py) + Math.abs(mouse.x - px) > 6 * root.u) {
                        moved = true
                        root.dragRefs = root.backend.beginDrag(r.row.id)
                        root.itemDragging = true
                    }
                    if (!moved)
                        return
                    var q = itemArea.mapToItem(root, mouse.x, mouse.y)
                    if (q.x < 0 || q.y < 0 || q.x > root.width || q.y > root.height) {
                        // out of the panel: a system drag the other panels can take
                        root.itemDragging = false
                        root.dropFolder = -1
                        root.dropItem = -1
                        root.pressItem = -1
                        moved = false
                        var data = {}
                        data[root.presetMime] = root.dragRefs
                        data["text/plain"] = root.dragRefs
                        dragProxy.Drag.mimeData = data
                        dragProxy.Drag.active = true
                    } else {
                        root.itemDragMoved(q.x, q.y)
                    }
                }
                onReleased: function(mouse) {
                    root.pressItem = -1
                    if (mouse.button === Qt.RightButton)
                        return
                    if (moved)
                        root.itemDragEnd()
                    else
                        root.backend.selectItem(r.row.id, (mouse.modifiers & Qt.ControlModifier) !== 0, (mouse.modifiers & Qt.ShiftModifier) !== 0)
                    moved = false
                }
                onCanceled: { if (moved) root.backend.endDrag(); moved = false; root.pressItem = -1; root.itemDragging = false }
                onDoubleClicked: function(mouse) {
                    if (mouse.button === Qt.LeftButton)
                        root.backend.activate(r.row.id)
                }
            }
            UICore.ToolTip {
                visible: itemArea.containsMouse && !itemArea.pressed && !root.itemDragging && !listPopup.opened && !!r.st.tip
                delay: 900
                text: r.st.tip + (r.st.dim ? "\nDoes not fit the value selected in the Attributes panel" : "")
            }
            IconBtn {
                id: star
                objectName: "ppStar_" + r.row.ref
                anchors.right: parent.right
                anchors.rightMargin: 4 * root.u
                anchors.verticalCenter: parent.verticalCenter
                iconPath: Qt.resolvedUrl(r.st.fav ? "icons/pp_star_full.svg" : "icons/ap_star.svg")
                opacity: r.st.fav ? 1 : 0.55
                tip: r.st.fav ? "Favourite: click to take it out of Favorited" : "Click to add it to Favorited"
                onClicked: root.backend.toggleFav(r.row.id)
            }
            Rectangle {
                visible: r.dropMark
                x: 4 * root.u
                y: root.dropWhere === "before" ? 0 : parent.height - height
                width: parent.width - x
                height: Math.max(2, Math.round(2 * root.u))
                color: UICore.Theme.textColor
            }
        }
    }

    Connections {
        target: root.backend
        function onRenameRequested(uid, folder) {
            Qt.callLater(function() {
                var d = folder ? root.folderDelegate(uid) : root.itemDelegate(uid)
                if (d) {
                    if (folder)
                        tree.positionViewAtIndex(d.index, ListView.Contain)
                    d.startRename()
                }
            })
        }
        function onMessage(text) { root.showNotice(text) }
    }
    Timer { id: noticeTimer; interval: 6000; onTriggered: root.notice = "" }

    // ---------------------------------------------------------------- footer: what a double click does, notices
    Rectangle {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width
        height: footText.implicitHeight + 8 * root.u
        color: root.barColor
        z: 2
        UICore.Text {
            id: footText
            objectName: "ppNotice"
            x: 8 * root.u
            y: 4 * root.u
            width: parent.width - 16 * root.u
            wrapMode: Text.Wrap
            color: root.notice !== "" ? UICore.Theme.mainYellowColor : UICore.Theme.disabledTextColor
            text: root.notice !== "" ? root.notice : root.backend.targetHint
        }
    }
}
