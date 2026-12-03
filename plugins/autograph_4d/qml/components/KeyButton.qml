// Keyframe button shown in front of a property name, as in Cinema 4D.
//   state 0  no animation        hollow grey diamond
//   state 1  animated, no key at the current time   hollow yellow diamond
//   state 2  key at the current time                filled yellow diamond
// Left click toggles a key at the playhead. Right click goes to the previous key, middle click
// to the next one.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Item {
    id: key
    property int keyState: 0
    property bool shown: true
    signal toggled()
    signal jump(int direction)
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    implicitWidth: 20 * u
    implicitHeight: 22 * u
    opacity: shown ? 1 : 0
    enabled: shown
    readonly property color keyColor: "#e5484d"     // keyframes are red, in every panel

    Rectangle {
        anchors.centerIn: parent
        width: 9 * key.u
        height: 9 * key.u
        rotation: 45
        antialiasing: true
        color: key.keyState === 2 ? key.keyColor : (area.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent")
        border.width: 1.4
        border.color: key.keyState > 0 ? key.keyColor
                                       : (area.containsMouse ? UICore.Theme.textColor : UICore.Theme.disabledTextColor)
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
        onClicked: function(mouse) {
            if (mouse.button === Qt.LeftButton)
                key.toggled()
            else
                key.jump(mouse.button === Qt.RightButton ? -1 : 1)
        }
    }

    UICore.ToolTip {
        visible: area.containsMouse
        delay: 900
        text: (key.keyState === 2 ? "Remove the keyframe at the current time" : "Add a keyframe at the current time")
              + (key.keyState > 0 ? "\nRight click: previous keyframe   Middle click: next keyframe" : "")
    }
}
