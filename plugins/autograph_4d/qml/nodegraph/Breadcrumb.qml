// Where the shown graph is: the graph itself, and the folders down to the one that is open. A click
// on a name goes back there.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Row {
    id: crumbs
    required property Item graphView        // Main.qml's root
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property var path: graphView.graph.path || []
    spacing: 6 * u

    Look { id: look }
    Repeater {
        model: crumbs.path
        Row {
            id: crumb
            required property var modelData
            required property int index
            readonly property bool here: index === crumbs.path.length - 1
            height: 22 * crumbs.u
            spacing: 6 * crumbs.u
            UICore.Text {
                visible: crumb.index > 0
                anchors.verticalCenter: parent.verticalCenter
                text: "›"
                font { bold: true; pixelSize: 18 * crumbs.u }
            }
            IconImage {
                anchors.verticalCenter: parent.verticalCenter
                width: 14 * crumbs.u; height: 14 * crumbs.u
                sourceSize: Qt.size(width, height)
                source: Qt.resolvedUrl(crumb.modelData.folder ? "../icons/ng_folder.svg" : "../icons/ng_graph.svg")
                color: crumb.here ? look.nodeEdge : look.dim
            }
            UICore.Text {
                objectName: "ngCrumb_" + crumb.index
                anchors.verticalCenter: parent.verticalCenter
                text: crumb.modelData.label
                color: crumb.here || area.containsMouse ? look.nodeEdge : look.dim
                font { bold: crumb.here; pixelSize: 13 * crumbs.u }
                MouseArea {
                    id: area
                    anchors { fill: parent; margins: -4 * crumbs.u }
                    enabled: !crumb.here
                    hoverEnabled: true
                    onClicked: crumbs.graphView.backend.goUp(crumb.index)
                }
            }
        }
    }
}
