// One modifier on a node. Click: its settings in the Inspector; with Ctrl or Shift it joins the
// selected ones, or leaves them. Middle click: off, or on again. Drag: another place, another node, or
// the empty board, where it becomes a node; with Ctrl a copy of it. Both work on all selected ones.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: tag
    required property var modelData         // {name, label, icon, on, shared}
    required property int index
    required property Item host             // the GraphNode that it is on
    readonly property Item graphView: host.graphView
    function isIn(tags) { return graphView.isAmong(tags, host.uid, modelData.name) }

    objectName: "ngTag_" + host.n.title + "_" + modelData.label
    width: graphView.tagSize; height: width
    radius: 2
    color: isIn(graphView.picked) ? look.picked : area.containsMouse ? look.boxHover : look.box
    opacity: !modelData.on ? 0.4 : graphView.tagDrag && !graphView.tagCopying && isIn(graphView.tagDrag.tags) ? 0.3 : 1

    Look { id: look }
    IconImage {
        anchors.centerIn: parent
        width: 17; height: 17
        sourceSize: Qt.size(51, 51)
        source: tag.modelData.icon
        color: look.tint(tag.modelData.icon, look.text)
    }
    Rectangle {     // shared with a modifier node
        visible: tag.modelData.shared
        anchors { right: parent.right; top: parent.top; margins: 2 }
        width: 5; height: 5; radius: 2.5
        color: look.accent
    }
    MouseArea {
        id: area
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        hoverEnabled: true
        preventStealing: true
        property point last         // in the pixels of the panel, where the tag moves with the view
        property bool moved: false
        property int keys: 0
        onPressed: function(m) {
            tag.host.canvas.forceActiveFocus()
            last = mapToItem(tag.host.canvas, m.x, m.y)
            moved = false
            keys = m.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)
        }
        onPositionChanged: function(m) {
            var g = tag.graphView, p = mapToItem(tag.host.canvas, m.x, m.y)
            if (!pressed || (!moved && Math.hypot(p.x - last.x, p.y - last.y) < 4))
                return
            if (pressedButtons & Qt.MiddleButton) {         // moves the view, as anywhere else
                moved = true
                g.panBy(p.x - last.x, p.y - last.y)
                last = p
                return
            }
            g.tagPoint = Qt.point(g.gx(p.x), g.gy(p.y))
            if (!moved) {
                moved = true
                g.tagCopying = (keys & Qt.ControlModifier) !== 0
                var tags = g.affectedMods(tag.host.uid, tag.modelData.name)
                g.tagDrag = { tags: tags, icons: tags.map(function(t) {
                    var n = g.nodeById[t.uid]
                    return n.mods[g.rowPlace(n, t.name)].icon
                }) }
            }
            // Ctrl counts from when it is first down, as for nodes
            if (m.modifiers & Qt.ControlModifier) g.tagCopying = true
            g.aimTag(g.tagPoint.x, g.tagPoint.y, "")
        }
        onReleased: function(m) {
            var g = tag.graphView, uid = tag.host.uid, name = tag.modelData.name
            if (g.tagDrag) g.dropTag()
            else if (moved) return
            else if (m.button === Qt.LeftButton) g.clickMod(uid, name, keys !== 0)
            else g.backend.switchModifiers(g.tagText(g.affectedMods(uid, name)), !tag.modelData.on)
        }
        onCanceled: {
            tag.graphView.tagDrag = null
            tag.graphView.modTarget = null
        }
    }
    UICore.ToolTip {
        visible: area.containsMouse && !tag.graphView.tagDrag
        text: tag.modelData.label + (tag.modelData.on ? "" : " (off)")
              + (tag.modelData.shared ? "\nShared with a modifier node" : "")
              + "\nMiddle click: " + (tag.modelData.on ? "off" : "on")
        delay: 500
    }
}
