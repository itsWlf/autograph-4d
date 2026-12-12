// Put inside a Text that elides: while the mouse rests on a text that is cut off, a tooltip
// shows the whole of it. `note` is added below it, and shown also when nothing is cut off.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Item {
    id: tip
    property string note: ""
    readonly property Item label: parent
    anchors.fill: parent

    HoverHandler { id: hover }
    UICore.ToolTip {
        visible: hover.hovered && !!tip.label && (tip.label.truncated || tip.note !== "")
        text: (tip.label && tip.label.truncated ? tip.label.text : "")
              + (tip.note !== "" ? (tip.label && tip.label.truncated ? "\n" : "") + tip.note : "")
        delay: 500
    }
}
