// The bar on top of the panel: which graph is shown, buttons that add nodes, and the view.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: bar
    required property Item graphView        // Main.qml's root
    readonly property QtObject backend: graphView.backend
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property bool wide: width > 520 * u        // else the buttons have no text
    readonly property bool shows: !!graphView.graph.id
    height: 32 * u
    color: look.bar

    Look { id: look }

    Row {
        id: tools
        anchors { left: parent.left; leftMargin: 6 * bar.u; verticalCenter: parent.verticalCenter }
        spacing: 6 * bar.u

        component AddButton: BarButton {
            property string label
            property string adds        // what Main.qml's openAdd() is asked for
            visible: bar.shows
            text: bar.wide ? label : ""
            onClicked: bar.graphView.openAdd(adds, tools.x + x, bar.height, false)
        }

        BarButton {
            objectName: "ngNew"
            icon: Qt.resolvedUrl("../icons/ng_plus.svg")
            tip: "New node graph: an empty one, or from a composition"
            onClicked: bar.backend.askForComposition()
        }
        Rectangle {     // which graph is shown
            id: field
            objectName: "ngGraphs"
            readonly property var all: JSON.parse(bar.backend.graphs || "[]")
            readonly property url icon: Qt.resolvedUrl("../icons/ng_graph.svg")
            function click() { choices.ask(all.map(function(g) { return { id: g.id, label: g.label, icon: "" + icon } })) }
            visible: all.length > 0
            width: Math.min(170 * bar.u, bar.width * 0.3); height: 22 * bar.u
            radius: 3 * bar.u
            color: area.containsMouse ? look.fieldHover : look.field
            border.width: 1
            border.color: look.fieldBorder
            IconImage {
                id: sign
                anchors { left: parent.left; leftMargin: 7 * bar.u; verticalCenter: parent.verticalCenter }
                width: 14 * bar.u; height: 14 * bar.u
                sourceSize: Qt.size(width, height)
                source: field.icon
                color: UICore.Theme.textColor
            }
            UICore.Text {
                anchors {
                    left: sign.right; leftMargin: 6 * bar.u
                    right: arrow.left; rightMargin: 4 * bar.u; verticalCenter: parent.verticalCenter
                }
                elide: Text.ElideRight
                text: bar.shows ? bar.graphView.graph.path[0].label : "Choose a graph"
            }
            IconImage {
                id: arrow
                anchors { right: parent.right; rightMargin: 6 * bar.u; verticalCenter: parent.verticalCenter }
                width: 10 * bar.u; height: 10 * bar.u
                sourceSize: Qt.size(width, height)
                source: "qrc:/com/leftangle/UICore/Icons/Controls/DownAngle.svg"
                color: UICore.Theme.textColor
            }
            MouseArea {
                id: area
                anchors.fill: parent
                hoverEnabled: true
                onClicked: field.click()
            }
            ListPopup {
                id: choices
                y: parent.height + 3 * bar.u
                height: 240 * bar.u
                placeholder: "Search node graphs"
                onChosen: function(id) { bar.backend.show(id) }
            }
        }
        Item { width: (bar.wide ? 30 : 2) * bar.u; height: 1 }
        AddButton {
            objectName: "ngAddLayer"
            adds: "layer"
            label: "Generator"
            icon: look.icons + "Params/Generators_Button"
            tip: "Add a layer: a generator, footage or a composition"
        }
        AddButton {
            objectName: "ngAddModifier"
            adds: "modifier"
            label: "Modifier"
            icon: look.icons + "Params/Modifiers_Button"
            tip: "Add a modifier node behind the selected node"
        }
        AddButton {
            objectName: "ngAddUtility"
            adds: "utility"
            label: "Utility"
            icon: look.icons + "Layer/Adjustment_Layer"
            tip: "Add a Merge, Adjustment Layer, Transform, Node Folder or Graph Out.\n"
                 + "With several nodes selected, a Merge takes all of them."
        }
    }
    Row {
        anchors { right: parent.right; rightMargin: 6 * bar.u; verticalCenter: parent.verticalCenter }
        spacing: 6 * bar.u
        visible: bar.shows
        BarButton {
            objectName: "ngFrame"
            icon: look.icons + "Viewer/Auto_Fit"
            tip: "Show the whole graph, or the selected nodes (F)"
            onClicked: bar.graphView.frameAll()
        }
        BarButton {
            objectName: "ngMapButton"
            icon: Qt.resolvedUrl("../icons/ng_map.svg")
            tip: "Node map"
            on: bar.backend.mapOn
            onClicked: bar.backend.mapOn = !bar.backend.mapOn
        }
    }
}
