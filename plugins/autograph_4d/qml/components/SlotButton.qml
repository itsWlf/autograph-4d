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
    // The Inspector's source button also has a border, in other colours, on a value that is
    // shared or that other values are linked to, and draws a shared value's icon undimmed.
    property bool lit: applied
    property bool ownColors: applied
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
    // A generator / modifier preset dragged here from the Presets panel. `presetFits(data)`
    // (set by the row) says whether it fits this input; a preset that does not is refused.
    property bool acceptPresets: false
    property var presetFits: null
    signal presetDropped(string data)
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    implicitWidth: 24 * u
    implicitHeight: 20 * u
    opacity: shown ? 1 : 0
    enabled: shown

    Rectangle {
        anchors.fill: parent
        radius: 3 * u
        color: area.pressed ? Qt.lighter(btn.baseColor, 1.5) : (area.containsMouse ? Qt.lighter(btn.baseColor, 1.25) : btn.baseColor)
        border.width: 1
        border.color: btn.lit ? btn.appliedColor : "transparent"
    }

    IconImage {
        anchors.centerIn: parent
        source: btn.iconUrl
        sourceSize: Qt.size(16 * btn.u, 16 * btn.u)
        width: 16 * btn.u
        height: 16 * btn.u
        // Applied effects keep their own colours; an empty slot is drawn dimmed, in the
        // Inspector's colour for it.
        color: btn.ownColors ? "transparent" : UICore.Theme.iconSecondaryBackgroundColor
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
        anchors.margins: -3 * btn.u
        enabled: (btn.acceptLayers || btn.acceptSources || btn.acceptPresets) && btn.shown
        readonly property string projectKey: "ProjectPanelDragMimeTypeKey"
        readonly property string presetKey: "application/x-ag4d-preset"
        function isLayers(drag) {
            return btn.acceptLayers && (drag.keys.indexOf("FrontendObjectTreeNodeListMimeTypeKey") >= 0 || drag.keys.indexOf("application/x-ag4d-layers") >= 0)
        }
        function isSources(drag) { return btn.acceptSources && drag.keys.indexOf(projectKey) >= 0 }
        function isPreset(drag) {
            if (!btn.acceptPresets || drag.keys.indexOf(presetKey) < 0)
                return false
            return !btn.presetFits || !!btn.presetFits("" + drag.getDataAsString(presetKey))
        }
        onEntered: function(drag) { drag.accepted = isPreset(drag) || isLayers(drag) || isSources(drag) }
        onDropped: function(drop) {
            if (drop.keys.indexOf(presetKey) >= 0) {
                drop.accepted = isPreset(drop)
                if (drop.accepted)
                    btn.presetDropped("" + drop.getDataAsString(presetKey))
            } else if (isSources(drop)) {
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
            radius: 3 * btn.u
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
