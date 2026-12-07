// One row of the Render Queue list (rq_backend "rows"):
//   comp    a composition entry: expand arrow, composition dropdown, add-output button, marker
//   out     an output of the entry above: file name (click: pick a file), folder menu,
//           preset name with its dropdown, marker
//   folder  a render folder: expand arrow, name (double click: rename), marker
// The marker decides what "Render" renders. On an entry or folder it switches everything
// below it; a hollow tick means only part of it is marked. Clicked on one of several selected
// rows it sets all of them.
// Dragging a row moves it (with the rest of the selection): entries and folders anywhere,
// outputs among the outputs of their composition. The panel (RenderQueue.qml) works out
// where the drop goes; this row only draws the mark.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: r
    objectName: "rqRow"

    required property var row
    required property var st
    required property int index

    property QtObject backend: null
    property var panel: null

    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property string kind: row && row.kind ? row.kind : ""
    readonly property int depth: row && row.depth ? row.depth : 0
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    readonly property bool selected: !!(st && st.selected)
    readonly property color linkColor: "#5aa9f2"
    readonly property real progress: st && st.progress !== undefined ? st.progress : -1

    width: ListView.view ? ListView.view.width - ListView.view.rightMargin : 200
    height: (kind === "out" ? 28 : 30) * u

    readonly property bool dropHere: !!(panel && panel.dragging && panel.dropWhere !== "" && panel.dropUid === row.id)

    Rectangle {
        anchors.fill: parent
        color: r.selected ? r.panel.selectColor
             : r.kind === "out" ? r.panel.outputColor
             : r.st.childSelected ? r.panel.selectParentColor
             : (r.row.alt ? r.panel.stripeColor : r.panel.listColor)
        // progress of a running render
        Rectangle {
            visible: r.progress >= 0
            anchors.bottom: parent.bottom
            height: Math.max(2, 2 * r.u)
            width: parent.width * Math.max(0, Math.min(1, r.progress))
            color: UICore.Theme.mainYellowColor
        }
    }

    // Click selects (Ctrl / Shift extend); dragging an entry or folder moves the selection.
    // A drag that starts on the empty stretch of the row (right of the name / dropdown) draws a
    // selection rectangle instead.
    MouseArea {
        id: area
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        preventStealing: true
        property real pressY: 0
        property bool moved: false
        property bool band: false
        property bool pendingSingle: false
        property bool pendingToggle: false
        // Left press: may start a rectangle (empty stretch), a drag, or a selection change; a click
        // on an already-selected row is resolved on release (Ctrl toggles, plain narrows to this
        // row) so that a drag keeps the selection.
        onPressed: function(mouse) {
            moved = false
            pressY = mouse.y
            band = mouse.button === Qt.LeftButton && !!content.item && content.item.handleEnd !== undefined
                   && mouse.x > content.item.handleEnd + 4 * r.u
            if (band)
                r.panel.marqueeBegin(area, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
            r.panel.focusList()
            if (mouse.button === Qt.RightButton) {
                if (!r.selected)
                    r.backend.select(r.row.id, false, false)
                r.panel.openRowMenu(r, r.row, mouse.x, mouse.y)
                return
            }
            var ctrl = (mouse.modifiers & Qt.ControlModifier) !== 0
            var shift = (mouse.modifiers & Qt.ShiftModifier) !== 0
            area.pendingToggle = false
            if (r.selected && ctrl)
                area.pendingToggle = true       // Ctrl + drag copies; a Ctrl + click still deselects
            else if (!r.selected || shift)
                r.backend.select(r.row.id, ctrl, shift)
            else
                area.pendingSingle = true
        }
        onPositionChanged: function(mouse) {
            if (!(pressedButtons & Qt.LeftButton))
                return
            if (band) {
                r.panel.marqueeMove(area, mouse.x, mouse.y)
                return
            }
            if (!moved && Math.abs(mouse.y - pressY) > 6 * r.u) {
                moved = true
                r.panel.dragStart(r.row)
            }
            if (moved) {
                var p = area.mapToItem(r.ListView.view, mouse.x, mouse.y)
                r.panel.dragMoved(p.x, p.y)
            }
        }
        onReleased: function(mouse) {
            var plain = !(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))
            var drawn = band && r.panel.marqueeEnd()
            band = false
            if (drawn) {
                // a rectangle was drawn: the selection is what it covered
            } else if (moved) {
                r.panel.dragDropped((mouse.modifiers & Qt.ControlModifier) !== 0)
            } else if (mouse.button === Qt.LeftButton) {
                // The composition dropdown: a plain click opens its list. A selection this row
                // is part of is kept: the choice then goes to all of it.
                var box = r.kind === "comp" && plain && content.item ? content.item.boxItem : null
                var onBox = false
                if (box) {
                    var qb = area.mapToItem(box, mouse.x, mouse.y)
                    onBox = qb.x >= 0 && qb.x <= box.width && qb.y >= 0 && qb.y <= box.height
                }
                if (pendingToggle)
                    r.backend.select(r.row.id, true, false)
                else if (pendingSingle && !onBox)
                    r.backend.select(r.row.id, false, false)   // click on one of several selected rows
                if (onBox)
                    r.panel.openList(box, r.backend.compositions, r.st.compId,
                                     function(id) { r.backend.setComposition(r.row.id, id) })
                // Quick output: a plain click on the file name opens the file dialog.
                var name = r.kind === "out" && plain && content.item ? content.item.nameItem : null
                if (name) {
                    var q = area.mapToItem(name, mouse.x, mouse.y)
                    if (q.x >= 0 && q.x <= name.width && q.y >= 0 && q.y <= name.height)
                        r.panel.pickOutputFile(r.row.id, r.st.path)
                }
            }
            pendingSingle = false
            pendingToggle = false
            moved = false
        }
        onCanceled: { moved = false; band = false; pendingSingle = false; pendingToggle = false; r.panel.dragging = false; r.panel.marqueeEnd() }
        onDoubleClicked: if (r.kind === "folder") r.panel.openRename(r, r.st.name, function(text) { r.backend.renameFolder(r.row.id, text) })
    }

    Loader {
        id: content
        anchors.fill: parent
        sourceComponent: r.kind === "comp" ? compComp : (r.kind === "out" ? outComp : folderComp)
    }

    // Where a dragged row would land: a line above or below this row, or a frame for "into".
    Rectangle {
        visible: r.dropHere && r.panel.dropWhere !== "into"
        x: r.panel ? r.panel.dropIndent : 0
        y: r.panel && r.panel.dropWhere === "before" ? 0 : parent.height - height
        width: parent.width - x
        height: Math.max(2, Math.round(2 * r.u))
        color: UICore.Theme.textColor
    }
    Rectangle {
        visible: r.dropHere && r.panel.dropWhere === "into"
        anchors.fill: parent
        color: "transparent"
        border.width: Math.max(1, Math.round(r.u))
        border.color: UICore.Theme.textColor
    }

    // Render marker of entries and folders: filled tick, hollow tick (part), empty box.
    component Marker: Item {
        id: mk
        property int mark: 0
        property bool round: true
        // The marker acts on the press; a drag from it gives the markers of the rows it passes
        // the same state (RenderQueue.qml markPaint...).
        implicitWidth: 22 * r.u
        implicitHeight: 22 * r.u
        Rectangle {
            anchors.centerIn: parent
            width: 16 * r.u
            height: 16 * r.u
            radius: mk.round && mk.mark > 0 ? width / 2 : 3 * r.u
            color: mk.mark === 2 ? r.panel.tickColor : (mk.mark === 1 ? "transparent" : r.panel.buttonColor)
            border.width: mk.mark === 2 ? 0 : Math.max(1, Math.round(r.u))
            border.color: mkArea.containsMouse ? UICore.Theme.textColor : (mk.mark === 1 ? r.panel.tickColor : "#373737")
            IconImage {
                anchors.centerIn: parent
                visible: mk.mark > 0
                source: "image://plugin-res/com.leftangle.UICore/Icons/Controls/Checked"
                sourceSize: Qt.size(12 * r.u, 12 * r.u)
                color: mk.mark === 2 ? r.panel.listColor : r.panel.tickColor
            }
        }
        MouseArea {
            id: mkArea
            anchors.fill: parent
            hoverEnabled: true
            preventStealing: true
            onPressed: r.panel.markPaintBegin(r.index, r.row.id)
            onPositionChanged: function(mouse) {
                if (!pressed)
                    return
                var p = mapToItem(null, mouse.x, mouse.y)
                r.panel.markPaintMove(p.x, p.y)
            }
            onReleased: r.panel.markPaintEnd()
            onCanceled: r.panel.markPaintEnd()
        }
        UICore.ToolTip {
            visible: mkArea.containsMouse
            delay: 800
            text: (mk.mark === 2 ? "Marked to render" : (mk.mark === 1 ? "Partly marked to render" : "Not rendered"))
                  + "\nDrag up or down: the same for the rows there"
        }
    }

    // ------------------------------------------------------------------ composition entry
    Component {
        id: compComp
        RowLayout {
            readonly property real handleEnd: compBox.x + compBox.width
            property alias boxItem: compBox
            spacing: 4 * r.u
            Item { Layout.preferredWidth: 2 * r.u + r.depth * 16 * r.u }
            Chevron {
                collapsed: !r.st.expanded
                opacity: r.st.count > 0 ? 1 : 0.3
                onClicked: r.backend.toggleExpanded(r.row.id)
            }
            // Composition dropdown, as in the Render Manager.
            Rectangle {
                id: compBox
                Layout.preferredWidth: Math.min(210 * r.u, Math.max(110 * r.u, compText.implicitWidth + 62 * r.u))
                Layout.maximumWidth: 240 * r.u
                Layout.fillWidth: true
                Layout.preferredHeight: 22 * r.u
                radius: 4 * r.u
                color: compHover.hovered ? r.panel.fieldHoverColor : r.panel.fieldColor
                border.width: 1
                border.color: r.panel.fieldBorderColor
                HoverHandler { id: compHover }
                IconImage {
                    id: compIcon
                    x: 6 * r.u
                    anchors.verticalCenter: parent.verticalCenter
                    source: r.appIcons + "Medias_Types/Composition"
                    sourceSize: Qt.size(14 * r.u, 14 * r.u)
                    color: UICore.Theme.textColor
                }
                UICore.Text {
                    id: compText
                    anchors.left: compIcon.right
                    anchors.leftMargin: 6 * r.u
                    anchors.right: compArrow.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: r.st.name ? r.st.name : ""
                    elide: Text.ElideRight
                }
                Chevron {
                    id: compArrow
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    enabled: false
                }
                // no mouse area of its own: the row's area opens the list on a click (see
                // there), so that a drag can start on the dropdown too
            }
            Item { Layout.fillWidth: true; Layout.minimumWidth: 4 * r.u }
            Rectangle {
                Layout.preferredWidth: 24 * r.u
                Layout.preferredHeight: 22 * r.u
                radius: 2 * r.u
                color: "#242424"
                IconBtn {
                    objectName: "addOutput_" + r.row.id
                    anchors.fill: parent
                    iconPath: "Params/Add_Element"
                    tip: "Add an output below this composition"
                    onClicked: r.backend.addOutput(r.row.id)
                }
            }
            Marker {
                mark: r.st.mark !== undefined ? r.st.mark : 0
                Layout.rightMargin: 6 * r.u
            }
        }
    }

    // ------------------------------------------------------------------ output
    Component {
        id: outComp
        RowLayout {
            property alias nameItem: nameText
            readonly property real handleEnd: pathBtn.x + pathBtn.width
            spacing: 4 * r.u
            Item { Layout.preferredWidth: 4 * r.u + r.depth * 8 * r.u }
            // Quick output: the file name. A click picks folder and name in a file dialog (the
            // row's mouse area handles it, so that a drag can start on the name too).
            UICore.Text {
                id: nameText
                text: r.st.name ? r.st.name : ""
                color: nameHover.hovered ? Qt.lighter(r.linkColor, 1.25) : r.linkColor
                elide: Text.ElideMiddle
                Layout.fillWidth: true
                Layout.minimumWidth: 60 * r.u
                Layout.maximumWidth: implicitWidth + 2
                HoverHandler { id: nameHover; cursorShape: Qt.PointingHandCursor }
                UICore.ToolTip {
                    visible: nameHover.hovered && !r.panel.dragging
                    delay: 700
                    text: (r.st.path ? r.st.path : "") + "\nClick: choose folder and file name. Drag: reorder"
                }
            }
            // Export path menu.
            Rectangle {
                id: pathBtn
                Layout.preferredWidth: 40 * r.u
                Layout.preferredHeight: 20 * r.u
                radius: 4 * r.u
                color: pathHover.hovered ? r.panel.fieldHoverColor : r.panel.fieldColor
                border.width: 1
                border.color: r.panel.fieldBorderColor
                HoverHandler { id: pathHover }
                IconImage {
                    x: 5 * r.u
                    anchors.verticalCenter: parent.verticalCenter
                    source: r.appIcons + "ProjectWindow/Folder"
                    sourceSize: Qt.size(14 * r.u, 14 * r.u)
                    color: UICore.Theme.textColor
                }
                Chevron { anchors.right: parent.right; anchors.rightMargin: -2 * r.u; anchors.verticalCenter: parent.verticalCenter; enabled: false }
                MouseArea {
                    anchors.fill: parent
                    onClicked: r.panel.openMenu(pathBtn, [
                        { label: "Copy Export Path", arg: "copy" }, { label: "Paste Export Path", arg: "paste" },
                        { label: "Choose Folder…", arg: "browse" } ],
                        function(e) {
                            if (e.arg === "copy") r.backend.copyPath(r.row.id)
                            else if (e.arg === "paste") r.backend.pastePath(r.row.id)
                            else { r.backend.select(r.row.id, false, false); r.panel.pickFolder(r.st.path) }
                        })
                }
                UICore.ToolTip { visible: pathHover.hovered; delay: 800; text: "Export path: copy, paste (onto all selected outputs) or choose" }
            }
            Item { Layout.fillWidth: true; Layout.minimumWidth: 2 * r.u }
            // Output preset.
            UICore.Text {
                text: r.st.preset ? r.st.preset : ""
                color: r.linkColor
                elide: Text.ElideLeft
                horizontalAlignment: Text.AlignRight
                Layout.maximumWidth: 150 * r.u
                Layout.minimumWidth: 30 * r.u
            }
            Rectangle {
                id: presetBtn
                Layout.preferredWidth: 22 * r.u
                Layout.preferredHeight: 20 * r.u
                radius: 4 * r.u
                color: presetHover.hovered ? r.panel.fieldHoverColor : r.panel.fieldColor
                border.width: 1
                border.color: r.panel.fieldBorderColor
                HoverHandler { id: presetHover }
                Chevron { anchors.centerIn: parent; enabled: false }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        var names = r.backend.presetNames
                        var list = []
                        for (var i = 0; i < names.length; ++i)
                            list.push({ id: names[i], label: names[i] })
                        r.panel.openList(presetBtn, list, "", function(id) { r.backend.applyPreset(r.row.id, id) })
                    }
                }
                UICore.ToolTip { visible: presetHover.hovered; delay: 800; text: "Apply an output preset to this and every selected output" }
            }
            Marker {
                round: false
                mark: r.st.mark !== undefined ? r.st.mark : 0
                Layout.rightMargin: 6 * r.u
            }
        }
    }

    // ------------------------------------------------------------------ folder
    Component {
        id: folderComp
        RowLayout {
            readonly property real handleEnd: folderName.x + Math.min(folderName.width, folderName.implicitWidth)
            spacing: 4 * r.u
            Item { Layout.preferredWidth: 2 * r.u }
            Chevron {
                collapsed: !!r.st.collapsed
                onClicked: r.backend.toggleExpanded(r.row.id)
            }
            IconImage {
                source: r.appIcons + "ProjectWindow/Folder"
                sourceSize: Qt.size(16 * r.u, 16 * r.u)
                color: UICore.Theme.textColor
                Layout.leftMargin: 4 * r.u
            }
            UICore.Text {
                id: folderName
                text: r.st.name ? r.st.name : ""
                elide: Text.ElideRight
                Layout.leftMargin: 4 * r.u
                Layout.fillWidth: true
            }
            Marker {
                mark: r.st.mark !== undefined ? r.st.mark : 0
                Layout.rightMargin: 6 * r.u
            }
        }
    }
}
