// A button of the bar: an icon on grey, with a text beside it where one is given.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Rectangle {
    id: button
    property string icon
    property string text
    property string tip
    property bool on: false
    readonly property real u: UICore.Theme.guiScaleFactor
    signal clicked()
    function click() { clicked() }      // so that tests find and press it like Autograph's own

    implicitWidth: content.width + (text !== "" ? 20 : 8) * u
    implicitHeight: 22 * u
    radius: 2 * u
    color: on ? look.on : area.containsMouse ? look.buttonHover : look.button

    Look { id: look }
    Row {
        id: content
        anchors.centerIn: parent
        spacing: 6 * button.u
        IconImage {
            anchors.verticalCenter: parent.verticalCenter
            visible: button.icon !== ""
            width: (button.text !== "" ? 11 : 15) * button.u; height: width
            sourceSize: Qt.size(width, height)
            source: button.icon
            color: UICore.Theme.textColor
        }
        UICore.Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: button.text !== ""
            text: button.text
            font.bold: true
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        onClicked: button.clicked()
    }
    UICore.ToolTip {
        visible: area.containsMouse && button.tip !== ""
        text: button.tip
        delay: 700
    }
}
