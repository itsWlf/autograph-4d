// Small icon button using one of Autograph's own icons.
// iconPath is relative to AppLib's icon folder ("Params/Unified") or a full image:// url.
import QtQuick
import QtQuick.Controls
import com.leftangle.UICore 1.0 as UICore

UICore.ToolButton {
    id: btn

    property string iconPath: ""
    property string tip: ""
    property bool lit: false        // drawn in Autograph's yellow: "something is applied here"
    property color litColor: UICore.Theme.mainYellowColor
    property bool tint: true        // false keeps the icon's own colours
    property bool shown: true       // false keeps the space but hides and disables the button
    signal middleClicked()
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    implicitWidth: 22 * u
    implicitHeight: 22 * u
    leftPadding: 2
    rightPadding: 2
    topPadding: 2
    bottomPadding: 2
    opacity: shown ? (enabled ? 1 : 0.35) : 0
    enabled: shown

    icon.source: iconPath === "" ? "" : (iconPath.indexOf("://") >= 0
                                         ? iconPath
                                         : "image://plugin-res/com.leftangle.AppLib/Icons/" + iconPath)
    icon.width: 16 * u
    icon.height: 16 * u
    iconColor: !tint ? "transparent" : (lit ? litColor : UICore.Style.button_icon_color)

    UICore.ToolTip {
        visible: btn.hovered && btn.tip !== ""
        text: btn.tip
        delay: 700
    }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.MiddleButton
        onClicked: btn.middleClicked()
    }
}
