// The small map of the whole graph, as in Cinema 4D's node editor: every node, and a frame around
// the part that the panel shows. Click or drag in it to go there.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: map
    required property Item graphView        // Main.qml's root
    required property Item canvas           // the part of the panel that shows the graph
    readonly property real u: UICore.Theme.guiScaleFactor

    // what the map covers, in graph units: all nodes and a margin
    readonly property rect area: {
        var l = 1e9, t = 1e9, r = -1e9, b = -1e9
        for (var i in graphView.nodeById) {
            var p = graphView.places[i], n = graphView.nodeById[i]
            if (!p)
                continue        // the graph is just being replaced
            var x = graphView.leftEdge(p, n)
            l = Math.min(l, x); r = Math.max(r, x + graphView.nodeWidth(n))
            t = Math.min(t, p[1]); b = Math.max(b, p[1] + graphView.nodeHeight(n))
        }
        return l > r ? Qt.rect(0, 0, 1, 1) : Qt.rect(l - 60, t - 60, r - l + 120, b - t + 120)
    }
    readonly property real ratio: Math.min((width - 2) / area.width, (height - 2) / area.height)
    readonly property real offsetX: (width - area.width * ratio) / 2 - area.x * ratio
    readonly property real offsetY: (height - area.height * ratio) / 2 - area.y * ratio

    width: 184 * u; height: 115 * u
    radius: 4 * u
    clip: true
    color: Qt.rgba(0.02, 0.02, 0.02, 0.9)
    border.width: 1
    border.color: look.line

    Look { id: look }
    Repeater {
        model: map.graphView.nodeRows
        Rectangle {
            required property string uid
            readonly property var n: map.graphView.nodeById[uid] || map.graphView.noNode
            readonly property var place: map.graphView.places[uid] || [0, 0]
            readonly property bool picked: !!map.graphView.selected[uid]
            readonly property bool moves: picked && map.graphView.shifting
            x: map.offsetX + (map.graphView.leftEdge(place, n) + (moves ? map.graphView.dragBy.x : 0)) * map.ratio
            y: map.offsetY + (place[1] + (moves ? map.graphView.dragBy.y : 0)) * map.ratio
            width: Math.max(3, map.graphView.nodeWidth(n) * map.ratio)
            height: Math.max(2, map.graphView.nodeHeight(n) * map.ratio)
            color: picked ? look.nodeEdge : map.graphView.colorOf(n) || look.mapNode
        }
    }
    Rectangle {     // what the panel shows
        x: map.offsetX + map.graphView.gx(0) * map.ratio
        y: map.offsetY + map.graphView.gy(0) * map.ratio
        width: map.canvas.width / (map.graphView.zoom * map.u) * map.ratio
        height: map.canvas.height / (map.graphView.zoom * map.u) * map.ratio
        color: Qt.rgba(1, 1, 1, 0.05)
        border.width: 1
        border.color: UICore.Theme.textColor
    }
    MouseArea {
        anchors.fill: parent
        preventStealing: true
        function go(m) { map.graphView.centreOn((m.x - map.offsetX) / map.ratio, (m.y - map.offsetY) / map.ratio) }
        onPressed: function(m) { go(m) }
        onPositionChanged: function(m) { if (pressed) go(m) }
        onWheel: function(w) { w.accepted = true }
    }
}
