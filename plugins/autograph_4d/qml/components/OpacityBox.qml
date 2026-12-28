// The blend mode's name with the opacity behind it, as in the Timeline: the box is filled up
// to the opacity, a drag sideways changes it, a click asks for a typed value. One component
// for the Outliner's rows and the layer strips of the Attributes panel, so that both look the
// same. It only draws and reports; the panel that uses it sets the value.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: box

    property real value: -1         // 0..1; below 0: the layer has no opacity (the box keeps its room, empty)
    property string label: ""       // the blend mode's name
    property bool editable: true    // false: something drives the opacity
    // The Outliner's audio tracks use the box for their volume: the text at the right when it
    // is not the value itself ("-6.0 dB"), and what the tooltip says then.
    property string valueText: ""
    property string tip: ""
    readonly property bool has: value >= 0
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    signal dragBegin()
    signal moved(real value)        // while dragging: the new opacity, not clamped
    signal dragEnd()
    signal typeRequested()          // a click without a drag

    implicitWidth: 100 * u
    implicitHeight: 18 * u
    radius: 3 * u
    color: "#1b2530"
    clip: true
    opacity: has ? 1 : 0

    HoverHandler { id: boxHover }
    Rectangle {
        width: parent.width * Math.max(0, Math.min(1, box.has ? box.value : 0))
        height: parent.height
        radius: parent.radius
        color: boxHover.hovered && box.editable ? "#3d5a78" : "#2c4158"
    }
    UICore.Text {
        anchors.left: parent.left
        anchors.leftMargin: 5 * box.u
        anchors.right: valueText.left
        anchors.rightMargin: 4 * box.u
        anchors.verticalCenter: parent.verticalCenter
        text: box.label
        elide: Text.ElideRight
        font.pixelSize: 10 * box.u
    }
    UICore.Text {
        id: valueText
        anchors.right: parent.right
        anchors.rightMargin: 5 * box.u
        anchors.verticalCenter: parent.verticalCenter
        text: !box.has ? "" : (box.valueText !== "" ? box.valueText : box.value.toFixed(2))
        font.pixelSize: 10 * box.u
    }
    MouseArea {
        anchors.fill: parent
        enabled: box.has && box.editable
        preventStealing: true
        cursorShape: Qt.SizeHorCursor
        property real px: 0
        property real v0: 0
        property bool dragging: false
        onPressed: function(mouse) { px = mouse.x; v0 = box.value; dragging = false }
        onPositionChanged: function(mouse) {
            if (!pressed)
                return
            if (!dragging && Math.abs(mouse.x - px) > 3 * box.u) {
                dragging = true
                box.dragBegin()
            }
            if (dragging)
                box.moved(v0 + (mouse.x - px) / (200 * box.u))
        }
        onReleased: {
            if (dragging) {
                dragging = false
                box.dragEnd()
            } else {
                box.typeRequested()
            }
        }
        onCanceled: {
            if (dragging) {
                dragging = false
                box.dragEnd()
            }
        }
    }
    UICore.ToolTip {
        visible: boxHover.hovered && box.has
        delay: 800
        text: box.tip !== "" ? box.tip
            : box.editable ? "Blend mode and opacity. Drag to change the opacity, click to type it (0 to 1)"
                           : "Blend mode and opacity (the opacity is driven by a generator)"
    }
}
