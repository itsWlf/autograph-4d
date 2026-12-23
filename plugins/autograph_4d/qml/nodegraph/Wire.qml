// One wire, in graph units: a picture runs from the bottom of a node down to the top of another,
// data from the right side of one to the left side of another. Drawn by the graphics card, so
// moving the view costs nothing.
import QtQuick
import QtQuick.Shapes
import com.leftangle.UICore 1.0 as UICore
import "curve.js" as Curve

Shape {
    id: wire
    property var from: [0, 0]       // [x, y] of its ends
    property var to: [0, 0]
    property real zoom: 1
    property bool side: false       // data, from side to side
    property bool hot: false        // the one in hand would go into a node
    property bool target: false     // a node would go in here
    readonly property var bend: Curve.controls(side, from, to)
    preferredRendererType: Shape.CurveRenderer

    Look { id: look }
    ShapePath {
        strokeColor: wire.target ? UICore.Theme.mainYellowColor : wire.hot ? look.accent : look.wire
        strokeWidth: (wire.target ? 4 : 2) / wire.zoom
        fillColor: "transparent"
        startX: wire.from[0]; startY: wire.from[1]
        PathCubic {
            x: wire.to[0]; y: wire.to[1]
            control1X: wire.bend[0]; control1Y: wire.bend[1]
            control2X: wire.bend[2]; control2Y: wire.bend[3]
        }
    }
}
