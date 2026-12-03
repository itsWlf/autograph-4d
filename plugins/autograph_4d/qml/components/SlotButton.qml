// Generator / modifier button, styled like the Inspector's: a small boxed button whose icon is
// dimmed while nothing is applied and whose border lights up when something is.
// Left click opens the same kind of "add" list the Inspector opens; middle click opens the list
// of what is applied.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Item {
    id: btn

    property string iconUrl: ""
    property bool applied: false
    property color appliedColor: UICore.Theme.mainYellowColor
    property string tip: ""
    property bool shown: true
    property color baseColor: Qt.lighter(UICore.Theme.lightBackgroundColor, 1.45)
    signal clicked()
    signal middleClicked()
    // A layer dragged here from the Timeline or the Outliner (generator buttons only).
    property bool acceptLayers: false
    signal layerDropped()
    // A source (footage, a composition) dragged here from the Sources or the Project panel:
    // `data` is the drag's data, which names the items (sp_backend.items_for_drag).
    property bool acceptSources: false
    signal sourceDropped(string data)
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    implicitWidth: 24 * u
    implicitHeight: 20 * u
    opacity: shown ? 1 : 0
    enabled: shown

    Rectangle {
        anchors.fill: parent
        radius: 3
        color: area.pressed ? Qt.lighter(btn.baseColor, 1.5) : (area.containsMouse ? Qt.lighter(btn.baseColor, 1.25) : btn.baseColor)
        border.width: 1
        border.color: btn.applied ? btn.appliedColor : "transparent"
    }

    IconImage {
        anchors.centerIn: parent
        source: btn.iconUrl
        sourceSize: Qt.size(16 * btn.u, 16 * btn.u)
        width: 16 * btn.u
        height: 16 * btn.u
        // Applied effects keep their own colours; an empty slot is drawn dimmed.
        color: btn.applied ? "transparent" : UICore.Theme.textColor
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        onClicked: function(mouse) {
            if (mouse.button === Qt.MiddleButton)
                btn.middleClicked()
            else
                btn.clicked()
        }
    }

    DropArea {
        id: layerDrop
        anchors.fill: parent
        anchors.margins: -3
        enabled: (btn.acceptLayers || btn.acceptSources) && btn.shown
        readonly property string projectKey: "ProjectPanelDragMimeTypeKey"
        function isLayers(drag) {
            return btn.acceptLayers && (drag.keys.indexOf("FrontendObjectTreeNodeListMimeTypeKey") >= 0 || drag.keys.indexOf("application/x-ag4d-layers") >= 0)
        }
        function isSources(drag) { return btn.acceptSources && drag.keys.indexOf(projectKey) >= 0 }
        onEntered: function(drag) { drag.accepted = isLayers(drag) || isSources(drag) }
        onDropped: function(drop) {
            if (isSources(drop)) {
                var data = "" + drop.getDataAsString(projectKey)
                drop.accepted = true
                btn.sourceDropped(data)
            } else if (isLayers(drop)) {
                drop.accepted = true
                btn.layerDropped()
            }
        }
        Rectangle {
            anchors.fill: parent
            visible: layerDrop.containsDrag
            color: "transparent"
            radius: 3
            border.width: 2
            border.color: UICore.Theme.highlightColor
        }
    }

    UICore.ToolTip {
        visible: area.containsMouse && btn.tip !== ""
        text: btn.tip
        delay: 900
    }
}
