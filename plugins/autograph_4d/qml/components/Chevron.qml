// Down / right arrow: expand / collapse on tree and group rows, and the arrow of dropdowns.
// Drawn here because Autograph's own angle icons are too faint at this size.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Item {
    id: chev
    property bool collapsed: false
    signal clicked()
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    implicitWidth: 18 * u
    implicitHeight: 22 * u

    Canvas {
        anchors.centerIn: parent
        width: 10
        height: 10
        scale: chev.u
        rotation: chev.collapsed ? -90 : 0
        property color stroke: area.containsMouse ? UICore.Theme.textColor : UICore.Theme.disabledTextColor
        onStrokeChanged: requestPaint()
        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.strokeStyle = stroke
            ctx.lineWidth = 1.6
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.beginPath()
            ctx.moveTo(1.5, 3)
            ctx.lineTo(5, 7)
            ctx.lineTo(8.5, 3)
            ctx.stroke()
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        onClicked: chev.clicked()
    }
}
