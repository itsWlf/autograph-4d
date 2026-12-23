// One node: pictures come in on its upper edge and leave at its lower one; data comes in on the
// left and leaves on the right. Its size is in graph units; Main.qml's `world` item scales it.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: node
    required property string uid
    required property Item graphView        // Main.qml's root
    required property Item canvas           // the item that mouse positions are measured in
    readonly property var n: graphView.nodeById[uid] || graphView.noNode
    readonly property var place: graphView.places[uid] || [0, 0]
    readonly property bool isSelected: !!graphView.selected[uid]
    readonly property bool moves: isSelected && graphView.shifting
    readonly property bool wireGoal: (!!graphView.wireTarget && graphView.wireTarget.uid === uid)
                                     || graphView.viaIds.indexOf(uid) >= 0
    readonly property bool chosen: n.kind === "output" && n.active      // its picture is the graph's
    readonly property bool showsMods: graphView.showsMods(n)
    readonly property string ownColor: graphView.colorOf(n)
    readonly property bool opens: n.kind === "folder" || n.item === "graph"     // there is a graph in it
    // on a light colour, names and icons are dark
    readonly property color ink: 0.3 * color.r + 0.59 * color.g + 0.11 * color.b > 0.55 ? look.textOnLight : look.text
    readonly property var target: graphView.modTarget && graphView.modTarget.uid === uid ? graphView.modTarget : null

    objectName: "ngNode_" + n.title
    z: isSelected ? 1 : 0
    x: graphView.leftEdge(place, n) + (moves ? graphView.dragBy.x : 0); y: place[1] + (moves ? graphView.dragBy.y : 0)
    width: graphView.nodeWidth(n); height: graphView.nodeHeight(n)
    // (a selected node is lighter, but not while its colour is being picked)
    color: wireGoal ? look.nodeTarget : ownColor !== "" ? (isSelected && !graphView.paint ? Qt.lighter(ownColor, 1.25) : ownColor)
           : isSelected ? look.nodeSelected : look.node
    // (a node that could not be read has a red edge; the panel said why when it found out)
    border.width: wireGoal || target || chosen || n.broken || (moves && graphView.targetWire >= 0) ? 2 : 1
    border.color: target || (moves && graphView.targetWire >= 0) ? UICore.Theme.mainYellowColor
                  : wireGoal ? look.accent : n.broken ? look.broken : isSelected || chosen ? look.nodeEdge : look.nodeBorder

    Look { id: look }
    HoverHandler { onHoveredChanged: node.graphView.hoverNode(node.uid, hovered) }

    // Where the mouse is, in graph units
    function at(area, m) {
        var q = area.mapToItem(node.canvas, m.x, m.y)
        return [graphView.gx(q.x), graphView.gy(q.y)]
    }

    // ---------------------------------------------------------------- moving and selecting

    // Press selects, a drag moves the selected nodes. With Ctrl it makes copies of them, with Alt
    // they leave their wires and go into the one that they are dropped on. A modifier node dragged onto the modifiers of
    // another node becomes one of them. Shift or Ctrl + click adds a node to the selection or takes
    // it out; a double click renames. A click on the icon asks for a colour, or makes a Graph Out the
    // output.
    MouseArea {
        id: body
        anchors.fill: parent
        preventStealing: true
        property point start
        property bool moved: false
        property int keys: 0
        property bool wasSelected: false
        function onIcon(m) { return iconArea.contains(mapToItem(iconArea, m.x, m.y)) }
        onPressed: function(m) {
            var g = node.graphView
            node.canvas.forceActiveFocus()
            start = mapToItem(node.canvas, m.x, m.y)
            moved = false
            wasSelected = node.isSelected
            keys = m.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)
            if (!keys && !node.isSelected) g.select([node.uid])
            else g.picked = []
        }
        onPositionChanged: function(m) {
            var g = node.graphView, q = mapToItem(node.canvas, m.x, m.y)
            if (!moved) {
                if (Math.hypot(q.x - start.x, q.y - start.y) < 4)
                    return
                moved = true
                if (!node.isSelected) g.select(keys & Qt.ShiftModifier ? g.selectedIds().concat([node.uid]) : [node.uid])
                g.copying = (keys & Qt.ControlModifier) !== 0
            }
            // Ctrl counts from when it is first down: it is easily let go just before the button
            if (m.modifiers & Qt.ControlModifier) g.copying = true
            g.dragBy = Qt.point((q.x - start.x) / (g.zoom * g.u), (q.y - start.y) / (g.zoom * g.u))
            g.dragging = true
            var alone = g.selectedIds().length === 1
            var holdsOut = g.selectedIds().some(function(i) { return g.nodeById[i].kind === "output" })
            g.pulling = !g.copying && (m.modifiers & Qt.AltModifier) !== 0
            g.targetWire = g.pulling && !holdsOut ? g.wireUnder(node.x, node.y, node.width, node.height, true) : -1
            if (alone && node.n.kind === "fx" && !g.pulling && !g.copying) g.aimTag(g.gx(q.x), g.gy(q.y), node.uid)
            else g.modTarget = null
        }
        onReleased: function(m) {
            var g = node.graphView
            if (moved) {
                g.endDrag()
                return
            }
            if (keys) {
                g.toggleSelected([node.uid])
            } else if (onIcon(m)) {
                if (node.n.kind === "output" && !node.n.active) g.backend.chooseOut(node.uid)
                else g.pickColor(node.uid)
                if (wasSelected)
                    return          // the Inspector shows it already
            } else if (g.selectedIds().length > 1) {
                g.select([node.uid])
            }
            g.tellTimeline()
        }
        onCanceled: {
            node.graphView.targetWire = -1
            node.graphView.modTarget = null
            node.graphView.copying = node.graphView.pulling = false
            if (moved) node.graphView.endDrag()
        }
        onDoubleClicked: function(m) { if (!onIcon(m)) node.graphView.rename(node.uid) }
    }

    // ---------------------------------------------------------------- what it shows

    Item {
        id: face
        width: parent.width
        height: node.showsMods ? 30 : node.height
        opacity: node.n.off ? 0.35 : 1
        IconImage {
            id: icon
            x: node.n.kind === "output" ? 18 : 10
            anchors.verticalCenter: parent.verticalCenter
            width: node.n.kind === "output" ? 26 : 18; height: width
            // sharp when zoomed in; not bound to the zoom, which would load it again at every step
            sourceSize: Qt.size(54, 54)
            source: node.n.icon
            color: node.n.kind === "output" ? "transparent" : look.tint(node.n.icon, node.ink)      // that one has two greys
            Rectangle {     // its clicks go to `body`, so that a drag can begin on it too
                id: iconArea
                objectName: "ngIcon_" + node.n.title
                anchors { fill: parent; margins: -4 }
                radius: 3
                color: iconHover.hovered && !node.graphView.dragging ? look.iconHover : "transparent"
                HoverHandler { id: iconHover }
                UICore.ToolTip {
                    visible: iconHover.hovered && !node.graphView.dragging && !node.graphView.paint
                    text: node.n.kind === "output" && !node.n.active ? "Make this Graph Out the output" : "Color of the node"
                    delay: 600
                }
            }
        }
        Text {
            anchors {
                left: icon.right; leftMargin: 7
                right: parent.right; rightMargin: node.opens ? 44 : 8
                verticalCenter: parent.verticalCenter
            }
            elide: Text.ElideRight
            text: node.n.title
            color: node.ink
            font { family: UICore.Theme.guiMainFont.family; pixelSize: node.n.kind === "output" ? 15 : 13 }
        }
    }

    Item {
        id: modifiers
        visible: node.showsMods
        y: 27
        width: parent.width; height: parent.height - y
        opacity: node.n.off ? 0.35 : 1
        Rectangle {     // closed: only how many there are
            objectName: "ngCount_" + node.n.title
            visible: !node.n.open
            x: 8; y: 1
            width: counted.width + 12; height: 17
            color: look.count
            Row {
                id: counted
                anchors.centerIn: parent
                spacing: 6
                opacity: node.n.fx ? 1 : 0.4
                IconImage {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 11; height: 11
                    sourceSize: Qt.size(33, 33)
                    source: look.icons + "Params/Modifiers_Button"
                    color: node.ownColor !== "" ? node.ink : look.boxIcon
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: node.n.mods.length
                    color: node.ownColor !== "" ? node.ink : look.boxIcon
                    font { family: UICore.Theme.guiMainFont.family; pixelSize: 11 }
                }
            }
        }
        Text {
            x: 9
            visible: node.n.open
            text: "Modifiers"
            color: node.ownColor !== "" ? node.ink : look.dim
            font { family: UICore.Theme.guiMainFont.family; pixelSize: 10 }
        }
        Item {          // the modifiers in a row; the wheel scrolls it when they do not all fit
            id: strip
            readonly property real hidden: node.graphView.tagsHidden(node.n)
            readonly property real offset: node.graphView.tagOffset(node.n)
            objectName: "ngTags_" + node.n.title
            visible: node.n.open
            x: 6; y: 15
            width: node.graphView.tagRoom(node.n) + 6; height: node.graphView.tagSize
            clip: true
            Item {
                id: row
                x: 3 - strip.offset
                Behavior on x { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                Repeater {
                    // compared as text: the items stay when something else about the node changed
                    readonly property string shown: node.n.open ? JSON.stringify(node.n.mods) : "[]"
                    model: JSON.parse(shown)
                    ModifierTag {
                        x: index * node.graphView.tagStep
                        host: node
                    }
                }
                Rectangle {     // where a dragged modifier would go
                    visible: !!node.target
                    x: node.target ? node.target.at * node.graphView.tagStep - 2 : 0
                    width: 2; height: node.graphView.tagSize
                    color: UICore.Theme.mainYellowColor
                }
            }
            MouseArea {         // the wheel alone; clicks go to the tags below it
                anchors.fill: parent
                acceptedButtons: Qt.NoButton
                enabled: strip.hidden > 0
                onWheel: function(w) {
                    var turn = w.angleDelta.y || w.angleDelta.x
                    node.graphView.scrollTags(node.n, -turn / 120 * node.graphView.tagStep)
                }
            }
        }
        Rectangle {     // which part of the row is in sight
            visible: strip.visible && strip.hidden > 0
            readonly property real room: node.graphView.tagRoom(node.n)
            x: 9 + (room - width) * (strip.hidden > 0 ? strip.offset / strip.hidden : 0); y: strip.y + strip.height + 4
            width: room * room / (room + strip.hidden); height: 2
            radius: 1
            color: node.ownColor !== "" ? node.ink : look.boxIcon
        }
        Rectangle {     // add a modifier
            id: flask
            objectName: "ngAddTo_" + node.n.title
            visible: node.n.open
            anchors { right: parent.right; rightMargin: 8; bottom: parent.bottom; bottomMargin: 9 }
            width: node.graphView.tagSize; height: width
            radius: 1
            color: flaskArea.containsMouse ? look.flaskHover : look.flask
            border.width: 2
            border.color: look.flaskBorder
            IconImage {
                anchors.centerIn: parent
                width: 17; height: 17
                sourceSize: Qt.size(51, 51)
                source: look.icons + "Params/Modifiers_Button"
                color: look.boxIcon
            }
            MouseArea {
                id: flaskArea
                anchors.fill: parent
                hoverEnabled: true
                onClicked: node.graphView.askBelow(flask, "modifier", node.uid)
            }
            UICore.ToolTip { visible: flaskArea.containsMouse; text: "Add a modifier"; delay: 600 }
        }
    }

    Rectangle {     // opens a folder, or another node graph that is used here
        objectName: "ngEnter_" + node.n.title
        visible: node.opens
        anchors { right: parent.right; rightMargin: 8 }
        y: node.n.open ? 7 : (node.height - height) / 2
        width: node.n.open ? 26 : 32; height: node.n.open ? 26 : 30
        color: enterArea.containsMouse ? look.boxHover : look.box
        border.width: 1
        border.color: look.boxBorder
        IconImage {
            anchors.centerIn: parent
            width: 20; height: 20
            sourceSize: Qt.size(60, 60)
            source: Qt.resolvedUrl(node.n.kind !== "folder" ? "../icons/ng_graph.svg"
                                   : node.n.links > 1 ? "../icons/ng_folder_linked.svg" : "../icons/ng_folder_full.svg")
            color: enterArea.containsMouse ? look.nodeEdge : look.text
        }
        MouseArea {
            id: enterArea
            anchors.fill: parent
            hoverEnabled: true
            onClicked: node.graphView.backend.enter(node.uid)
        }
        UICore.ToolTip {
            visible: enterArea.containsMouse
            text: node.n.kind !== "folder" ? "Open this node graph"
                  : "Open the folder" + (node.n.links > 1 ? "\nLinked: " + node.n.links + " nodes show it" : "")
            delay: 600
        }
    }

    // ---------------------------------------------------------------- the ports

    component Port: Rectangle {
        id: port
        property string side            // a drag from it pulls a new wire out of this side...
        property string tip: side !== "" ? node.graphView.portTip(node.n, side) : ""
        property var takes: null        // ...or the one that ends here: which of the node's wires do
        color: area.containsMouse ? look.portHover : look.port
        border.width: 1
        border.color: look.portBorder
        MouseArea {
            id: area
            anchors { fill: parent; margins: -5 }
            hoverEnabled: true
            preventStealing: true
            onPressed: function(m) {
                node.canvas.forceActiveFocus()
                var q = node.at(area, m)
                var g = node.graphView
                g.holdWire((port.takes && g.affected(node.uid).length < 2 ? node.pull(port.takes, q[0]) : null)
                           || (port.side ? g.newWire(node.uid, port.side) : null), q[0], q[1])
            }
            onPositionChanged: function(m) {
                var q = node.at(area, m)
                if (pressed) node.graphView.moveWire(q[0], q[1], !!(m.modifiers & Qt.ShiftModifier))
            }
            onReleased: node.graphView.dropWire()
            onCanceled: node.graphView.letGo()
        }
        UICore.ToolTip {
            visible: area.containsMouse && !area.pressed && port.tip !== ""
            text: port.tip
            delay: 300
        }
    }
    // The end of a wire of this node, to be taken off: of those that `fits` accepts, the one
    // nearest to x; null when there is none
    function pull(fits, x) {
        var all = graphView.graph.wires, best = null, near = 1e9
        for (var i = 0; i < all.length; ++i) {
            if (all[i].to !== uid || !fits(all[i]))
                continue
            var d = Math.abs(graphView.inAt(uid, all[i])[0] - x)
            if (d <= near) {
                near = d
                best = all[i]
            }
        }
        return best ? { uid: best.from, ids: [best.from], data: best.data, back: false, from: { dst: uid, key: best.key } } : null
    }

    Port {      // the pictures
        objectName: "ngTop_" + node.n.title
        visible: node.n.top
        width: node.graphView.topWidth(node.n); height: 8
        x: (node.width - width) / 2; y: -7
        side: "top"
        takes: function(w) { return !w.data && w.key.indexOf("x:") !== 0 }
    }
    Repeater {  // pictures that a modifier takes besides, such as a map
        readonly property string shown: JSON.stringify(node.n.extras)
        model: JSON.parse(shown)
        Port {
            required property var modelData
            required property int index
            objectName: "ngExtra_" + node.n.title + "_" + modelData.label
            width: 22; height: 8
            x: node.graphView.extraX(node.n, index) - width / 2; y: -7
            tip: modelData.label
            takes: function(w) { return w.key === modelData.key }
        }
    }
    Port {
        objectName: "ngBottom_" + node.n.title
        visible: node.n.kind !== "output"
        side: "bottom"
        width: 44; height: 8
        x: (node.width - width) / 2; y: node.height - 1
    }
    Port {
        objectName: "ngLeft_" + node.n.title
        visible: node.n.kind !== "output" && node.n.kind !== "input"
        side: "left"
        takes: function(w) { return w.data }
        width: 8; height: Math.min(32, node.height - 14)
        x: -7; y: (node.height - height) / 2
    }
    Port {
        objectName: "ngRight_" + node.n.title
        visible: node.n.kind !== "output"
        side: "right"
        width: 8; height: Math.min(32, node.height - 14)
        x: node.width - 1; y: (node.height - height) / 2
    }
}
