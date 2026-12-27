// The "4D" button that ap_takeover.py puts into the tab bar of a group of panels (the row at
// the right end, beside the sandwich button). On = the plugin's panel shows, off = Autograph's
// own. It belongs to the group, not to one panel: it looks at the panel that is the front tab,
// and shows only when that one has a host (takeover/Host.qml) with a backend.
import QtQuick
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: toggle
    objectName: "ag4dTabToggle"

    property Item tabView: null             // the WorkspacePanelTabView this tab bar belongs to
    property QtObject hub: null             // ap_takeover.Hub
    property Item host: null                // the host inside the front tab's panel, or null
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property bool active: host !== null && host.backend !== null
    readonly property bool classic: active && host.classic

    visible: active
    implicitWidth: button.width
    implicitHeight: 18 * u
    Layout.alignment: Qt.AlignVCenter
    Layout.preferredWidth: implicitWidth
    Layout.preferredHeight: implicitHeight
    Layout.rightMargin: 4 * u

    // The host of the panel in front: a child of that panel's content item.
    function findHost() {
        var found = null
        try {
            var tab = tabView ? tabView.currentTabContent : null
            var level = tab ? [tab] : []
            for (var depth = 0; depth < 3 && !found && level.length; ++depth) {
                var next = []
                for (var i = 0; i < level.length && !found; ++i) {
                    var kids = level[i].children
                    for (var k = 0; k < kids.length; ++k) {
                        if (("" + kids[k].objectName).indexOf("ag4dHost_") === 0) { found = kids[k]; break }
                        next.push(kids[k])
                    }
                }
                level = next
            }
        } catch (e) { found = null }
        if (found !== host)
            host = found
    }

    function flip() {
        if (active)
            host.flip()
    }

    Component.onCompleted: findHost()
    Connections {
        target: toggle.tabView
        ignoreUnknownSignals: true
        function onCurrentTabContentChanged() { toggle.findHost() }
        function onCurrentIndexChanged() { toggle.findHost() }
    }
    Connections {
        target: toggle.hub
        function onChanged() { toggle.findHost() }
    }
    // A tab can be dragged to another group, and a host is made a moment after its panel.
    Timer { interval: 700; repeat: true; running: true; onTriggered: toggle.findHost() }

    Rectangle {
        id: button
        objectName: "ag4dTabButton"
        readonly property bool on: toggle.active && !toggle.classic
        width: label.implicitWidth + 14 * toggle.u
        height: parent.height
        radius: 3 * toggle.u
        color: on ? UICore.Theme.highlightColor : (buttonArea.containsMouse ? "#505050" : "#3a3a3a")
        border.width: 1
        border.color: on ? UICore.Theme.highlightColor : "#5a5a5a"
        Text {
            id: label
            anchors.centerIn: parent
            text: "4D"
            color: button.on ? "#ffffff" : "#a0a0a0"
            font.family: UICore.Theme.guiMainFont.family
            font.pixelSize: 11 * toggle.u
            font.bold: true
        }
        MouseArea {
            id: buttonArea
            anchors.fill: parent
            hoverEnabled: true
            onClicked: toggle.flip()
        }
        UICore.ToolTip {
            visible: buttonArea.containsMouse
            delay: 600
            // the host's names, not the hub's slots: this binding also runs while Autograph quits
            text: !toggle.host ? ""
                  : toggle.host.tipOn !== undefined ? (button.on ? toggle.host.tipOn : toggle.host.tipOff)     // a host with words of its own
                  : button.on ? "On: the Autograph 4D " + toggle.host.panelLabel + " panel. Click for Autograph's own " + toggle.host.nativeName
                              : "Off: Autograph's own " + toggle.host.nativeName + ". Click for the Autograph 4D " + toggle.host.panelLabel + " panel"
        }
    }
}
