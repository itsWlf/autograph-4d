// The bar of column titles above a list (Sources: Name, Type, File Size...; Outliner: Keys,
// Tree, Source, Settings, Switches). A title is dragged sideways to reorder the columns, its right edge
// to resize one (when `resizable`), and a right click asks the panel for its list of columns.
// The bar only draws and reports: the panel owns the columns and lays its rows out by them.
//
// `columns` is a list of {id, title, x, width, icon, tip, sortMark, fixedWidth, resizeLeft}: x and width
// in pixels, as the rows use them. `icon` (an image url) is shown in place of a title that does
// not fit. `fixedWidth` gives that column no edge to drag; `resizeLeft` puts it on the left.
// For tests: a title is named <namePrefix>Header_<id>, the mark of a drag <namePrefix>HeaderMark.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: bar

    property var columns: []
    property bool resizable: false
    property string namePrefix: "col"
    property color lineColor: "#3a3a3a"
    property real minWidth: 36 * u
    signal clicked(string id)
    signal moved(string id, int to)             // the place the column should take among `columns`
    signal resized(string id, real width)       // pixels
    signal menuRequested(Item item, real x, real y)

    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    property string dragId: ""
    property int dropIndex: -1
    property real dropX: 0

    height: 20 * u
    color: "#101010"
    clip: true

    // Where a title dragged to x (in the bar) would go: its place among the others, and the x
    // of the mark.
    function dragTo(id, x) {
        var n = 0, markX = 0, end = 0
        var found = false
        for (var i = 0; i < columns.length; ++i) {
            var c = columns[i]
            if (c.id === id)
                continue
            if (!found && x < c.x + c.width / 2) {
                markX = c.x
                found = true
            }
            if (!found)
                n += 1
            end = Math.max(end, c.x + c.width)
        }
        dropIndex = n
        dropX = found ? markX : Math.min(end, bar.width - 2)
    }

    Rectangle { width: parent.width; height: 1; color: bar.lineColor }
    Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: bar.lineColor }

    // right click on the free part of the bar
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onPressed: function(mouse) { bar.menuRequested(bar, mouse.x, mouse.y) }
    }

    Repeater {
        // counted, and each title looks its column up: a new order keeps the titles (and the
        // mouse a drag holds) instead of making them anew
        model: bar.columns.length
        Item {
            id: cell
            required property int index
            readonly property var col: bar.columns[index] ? bar.columns[index] : ({ id: "", title: "", x: 0, width: 0 })
            readonly property bool fits: label.implicitWidth + 10 * bar.u <= width || !col.icon
            objectName: bar.namePrefix + "Header_" + col.id
            x: col.x
            width: col.width
            height: bar.height
            opacity: bar.dragId === col.id ? 0.45 : 1

            Rectangle { anchors.fill: parent; anchors.topMargin: 1; anchors.bottomMargin: 1; color: cellHover.hovered || bar.dragId === cell.col.id ? "#1c1c1c" : "transparent" }
            HoverHandler { id: cellHover }
            UICore.Text {
                id: label
                visible: cell.fits
                x: 6 * bar.u
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - (cell.col.sortMark ? 20 : 8) * bar.u
                elide: Text.ElideRight
                text: cell.col.title ? cell.col.title : ""
                color: UICore.Theme.disabledTextColor
            }
            IconImage {
                visible: !cell.fits
                anchors.centerIn: parent
                source: cell.col.icon ? cell.col.icon : ""
                sourceSize: Qt.size(13 * bar.u, 13 * bar.u)
                color: UICore.Theme.disabledTextColor
            }
            Canvas {
                visible: !!cell.col.sortMark
                anchors.right: parent.right
                anchors.rightMargin: 6 * bar.u
                anchors.verticalCenter: parent.verticalCenter
                width: 9
                height: 6
                scale: bar.u
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    ctx.fillStyle = "#b0b0b0"
                    ctx.beginPath()
                    ctx.moveTo(0, 0); ctx.lineTo(9, 0); ctx.lineTo(4.5, 6)
                    ctx.closePath()
                    ctx.fill()
                }
            }
            // the line at the column's left edge
            Rectangle { visible: cell.col.x > 0; width: 1; height: parent.height; color: bar.lineColor }

            MouseArea {
                id: cellArea
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true
                property real pressX: 0
                property bool moving: false
                property bool menu: false
                onPressed: function(mouse) {
                    menu = mouse.button === Qt.RightButton
                    moving = false
                    pressX = mapToItem(bar, mouse.x, 0).x
                    if (menu)
                        bar.menuRequested(cellArea, mouse.x, mouse.y)
                }
                onPositionChanged: function(mouse) {
                    if (!pressed || menu)
                        return
                    var x = mapToItem(bar, mouse.x, 0).x
                    if (!moving && Math.abs(x - pressX) > 6 * bar.u) {
                        moving = true
                        bar.dragId = cell.col.id
                    }
                    if (moving)
                        bar.dragTo(cell.col.id, x)
                }
                onReleased: {
                    if (menu)
                        return
                    var id = cell.col.id, to = bar.dropIndex, was = moving
                    moving = false
                    bar.dragId = ""
                    bar.dropIndex = -1
                    if (was && to >= 0)
                        bar.moved(id, to)
                    else if (!was)
                        bar.clicked(id)
                }
                onCanceled: { moving = false; bar.dragId = ""; bar.dropIndex = -1 }
            }
            UICore.ToolTip {
                visible: cellHover.hovered && !cellArea.pressed && bar.dragId === ""
                delay: 900
                text: (cell.col.tip ? cell.col.tip + "\n" : (cell.fits ? "" : cell.col.title + "\n"))
                      + "Drag sideways to reorder. Right click: show or hide columns."
            }
            // an edge: drag to resize. The right one, or the left one for a column that says
            // `resizeLeft` (its right edge stays where it is, so the left one follows the mouse).
            MouseArea {
                objectName: bar.namePrefix + "HeaderEdge_" + cell.col.id
                visible: bar.resizable && !cell.col.fixedWidth
                x: cell.col.resizeLeft ? -4 * bar.u : parent.width - 4 * bar.u
                width: 8 * bar.u
                height: parent.height
                cursorShape: Qt.SplitHCursor
                preventStealing: true
                onPositionChanged: function(mouse) {
                    if (!pressed)
                        return
                    var x = mapToItem(bar, mouse.x, 0).x
                    bar.resized(cell.col.id, Math.max(bar.minWidth, cell.col.resizeLeft ? cell.col.x + cell.col.width - x : x - cell.col.x))
                }
            }
        }
    }

    // where a dragged title would go
    Rectangle {
        objectName: bar.namePrefix + "HeaderMark"
        visible: bar.dragId !== "" && bar.dropIndex >= 0
        x: Math.max(0, bar.dropX - 1)
        width: Math.max(2, Math.round(2 * bar.u))
        height: parent.height
        color: UICore.Theme.textColor
    }
}
