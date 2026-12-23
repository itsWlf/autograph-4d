// The arrows on the four sides of a selected node, which are easier to grab than its ports, and
// the one that shows where the wire in hand would go. They lie over the graph, like the buttons of
// NodeTools, and only get smaller when the view is far out.
import QtQuick
import QtQuick.Shapes
import com.leftangle.UICore 1.0 as UICore

Item {
    id: arrows
    required property Item graphView        // Main.qml's root
    required property Item canvas           // the item that mouse positions are measured in
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property real size: Math.max(0.55, Math.min(1, graphView.zoom)) * u
    readonly property real wide: 46 * size
    readonly property real deep: 23 * size
    readonly property real portRoom: 7 * graphView.zoom * u
    readonly property string uid: graphView.arrowsOn
    readonly property var n: graphView.nodeById[uid] || null
    readonly property rect box: graphView.onScreen(uid)

    // Above and below, an arrow stands clear of the buttons that appear there. Where another node
    // is in that place it goes close to its own node, beside the buttons.
    readonly property real outside: portRoom + 33 * u
    readonly property real near: portRoom + 3 * u
    readonly property bool upFits: fits(true)
    readonly property bool downFits: fits(false)
    function fits(up) {
        if (!graphView.hasNode(uid))
            return true
        var k = graphView.zoom * u, place = graphView.places[uid], mid = place[0] + graphView.nodeW / 2
        var t = up ? place[1] - (outside + deep) / k : place[1] + graphView.nodeHeight(n) + outside / k
        for (var i in graphView.nodeById) {
            var p = graphView.places[i], m = graphView.nodeById[i]
            if (i === uid || !p)
                continue
            var l = graphView.leftEdge(p, m)
            if (l < mid + wide / 2 / k && l + graphView.nodeWidth(m) > mid - wide / 2 / k
                    && p[1] - 7 < t + deep / k && p[1] + graphView.nodeHeight(m) + 7 > t)
                return false
        }
        return true
    }
    function middle(up) {
        var mid = box.x + box.width / 2
        if (up ? upFits : downFits)
            return mid
        var buttons = up ? (n.kind === "output" ? 0 : n.kind === "folder" ? 3 : 2)
                         : (n.kind === "output" || n.kind === "fx" ? 0 : n.kind === "layer" ? 3 : 2)
        return buttons ? Math.max(mid, box.x + (buttons * 27 + 3) * u + wide / 2) : mid
    }

    Look { id: look }

    component Arrow: Item {
        id: arrow
        property string side            // "top", "bottom", "left" or "right": where it points
        property bool usable: true      // the node has something there
        property bool lit: false
        readonly property bool lies: side === "top" || side === "bottom"
        width: lies ? arrows.wide : arrows.deep
        height: lies ? arrows.deep : arrows.wide
        // its base from (ax, ay) to (bx, by), and its tip
        readonly property real ax: side === "left" ? width : 0
        readonly property real ay: side === "top" ? height : 0
        readonly property real bx: side === "right" ? 0 : width
        readonly property real by: side === "bottom" ? 0 : height
        readonly property real tipX: lies ? width / 2 : side === "left" ? 0 : width
        readonly property real tipY: !lies ? height / 2 : side === "top" ? 0 : height
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                fillColor: arrow.lit ? look.accent : !arrow.usable ? look.arrowOff
                           : grab.containsMouse ? look.arrowHover : look.arrow
                strokeColor: arrow.lit || grab.containsMouse ? look.nodeEdge : look.arrowBorder
                strokeWidth: 1.2 * arrows.u
                joinStyle: ShapePath.MiterJoin
                startX: arrow.ax; startY: arrow.ay
                PathLine { x: arrow.bx; y: arrow.by }
                PathLine { x: arrow.tipX; y: arrow.tipY }
                PathLine { x: arrow.ax; y: arrow.ay }
            }
        }
        MouseArea {
            id: grab
            anchors.fill: parent
            enabled: arrow.usable && !arrow.lit
            hoverEnabled: enabled
            preventStealing: true
            function at(m) {
                var q = mapToItem(arrows.canvas, m.x, m.y)
                return [arrows.graphView.gx(q.x), arrows.graphView.gy(q.y)]
            }
            onPressed: function(m) {
                var q = at(m)
                arrows.canvas.forceActiveFocus()
                arrows.graphView.holdWire(arrows.graphView.newWire(arrows.uid, arrow.side), q[0], q[1])
            }
            onPositionChanged: function(m) {
                var q = at(m)
                if (pressed) arrows.graphView.moveWire(q[0], q[1], !!(m.modifiers & Qt.ShiftModifier))
            }
            onReleased: arrows.graphView.dropWire()
            onCanceled: arrows.graphView.letGo()
        }
        UICore.ToolTip {
            visible: grab.containsMouse && !grab.pressed
            text: arrows.n ? arrows.graphView.portTip(arrows.n, arrow.side) : ""
            delay: 500
        }
    }

    Item {
        visible: !!arrows.n
        // Not `visible`: an item that is hidden loses the mouse, also in the middle of a drag.
        opacity: arrows.graphView.dragging || arrows.graphView.inHand || arrows.graphView.tagDrag ? 0 : 1
        Arrow {
            objectName: "ngArrow_top"
            side: "top"
            usable: arrows.graphView.hasPort(arrows.n, side)
            x: arrows.n ? arrows.middle(true) - width / 2 : 0
            y: arrows.box.y - height - (arrows.upFits ? arrows.outside : arrows.near)
        }
        Arrow {
            objectName: "ngArrow_bottom"
            side: "bottom"
            usable: arrows.graphView.hasPort(arrows.n, side)
            x: arrows.n ? arrows.middle(false) - width / 2 : 0
            y: arrows.box.y + arrows.box.height + (arrows.downFits ? arrows.outside : arrows.near)
        }
        Arrow {
            objectName: "ngArrow_left"
            side: "left"
            usable: arrows.graphView.hasPort(arrows.n, side)
            x: arrows.box.x - width - arrows.near
            y: arrows.box.y + (arrows.box.height - height) / 2
        }
        Arrow {
            objectName: "ngArrow_right"
            side: "right"
            usable: arrows.graphView.hasPort(arrows.n, side)
            x: arrows.box.x + arrows.box.width + arrows.near
            y: arrows.box.y + (arrows.box.height - height) / 2
        }
    }
    Arrow {     // where the wire in hand would go
        id: goal
        objectName: "ngArrow_goal"
        readonly property var to: arrows.graphView.wireTarget
        readonly property var p: to ? arrows.graphView.portPoint(to) : [0, 0]
        readonly property real px: arrows.graphView.sx(p[0])
        readonly property real py: arrows.graphView.sy(p[1])
        visible: !!to
        lit: true
        side: to ? to.side : "top"
        x: side === "left" ? px - width - 2 * arrows.u : side === "right" ? px + 2 * arrows.u : px - width / 2
        y: side === "top" ? py - height - 2 * arrows.u : side === "bottom" ? py + 2 * arrows.u : py - height / 2
    }
    Rectangle { // and what it would be there
        objectName: "ngGoalName"
        visible: goal.visible && arrows.graphView.goalName !== ""
        readonly property real gap: 5 * arrows.u
        readonly property real wantX: goal.lies ? goal.x + (goal.width - width) / 2
                                      : goal.side === "left" ? goal.x - width - gap : goal.x + goal.width + gap
        readonly property real wantY: !goal.lies ? goal.y + (goal.height - height) / 2
                                      : goal.side === "top" ? goal.y - height - gap : goal.y + goal.height + gap
        x: Math.max(4, Math.min(wantX, arrows.canvas.width - width - 4))
        y: Math.max(4, Math.min(wantY, arrows.canvas.height - height - 4))
        width: goalText.width + 14 * arrows.u; height: goalText.height + 8 * arrows.u
        radius: 3 * arrows.u
        color: look.field
        border.width: 1
        border.color: look.accent
        UICore.Text {
            id: goalText
            anchors.centerIn: parent
            text: arrows.graphView.goalName
            color: look.text
        }
    }
}
