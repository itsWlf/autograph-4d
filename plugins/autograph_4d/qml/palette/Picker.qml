// "Search..." in a palette's menu: everything a button can be, in one list with a search field.
// A click adds a button and the list stays open for the next one; Up / Down and Enter do the
// same. Entries the palette already holds have a dot.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

UICore.Popup {
    id: picker
    objectName: "palPicker"

    required property QtObject backend
    required property Item hook                 // the item it hangs on, moved by whoever gets placed()
    readonly property real u: UICore.Theme.guiScaleFactor
    property int at: -1                         // the place the next button goes to (-1: the end)
    property var found: []
    signal placed(real w, real h)

    parent: hook
    width: 300 * u
    height: 420 * u
    padding: 6 * u
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    function start(place) {
        at = place
        placed(width, height)
        field.text = ""
        search()
        open()
        field.forceActiveFocus()
    }
    function search() {
        found = backend.find(field.text)
        list.currentIndex = found.length > 0 ? 0 : -1
        list.positionViewAtBeginning()
    }
    function add(index) {
        if (index < 0 || index >= found.length)
            return
        if (backend.addCommand(found[index].cmd, at) && at >= 0)
            ++at
    }
    function has(cmd) {
        for (var i = 0; i < backend.buttons.length; ++i)
            if (backend.buttons[i].cmd === cmd)
                return true
        return false
    }

    contentItem: Item {
        UICore.TextLineInput {
            id: field
            objectName: "palSearch"
            width: parent.width
            height: 24 * picker.u
            placeholderText: "Search layers, effects, presets"
            onTextChanged: if (picker.visible) picker.search()
            onAccepted: { picker.add(list.currentIndex); field.forceActiveFocus() }
            Keys.onDownPressed: list.incrementCurrentIndex()
            Keys.onUpPressed: list.decrementCurrentIndex()
            UICore.MouseDefocuser.enabled: false
        }
        ListView {
            id: list
            anchors.fill: parent
            anchors.topMargin: field.height + 6 * picker.u
            clip: true
            model: picker.found
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationWraps: false
            ScrollBar.vertical: ScrollBar { policy: list.contentHeight > list.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                objectName: "palFound_" + index
                width: list.width
                height: 24 * picker.u
                color: rowArea.containsMouse || list.currentIndex === index ? UICore.Theme.hoverColor : "transparent"
                IconImage {
                    x: 6 * picker.u
                    anchors.verticalCenter: parent.verticalCenter
                    source: row.modelData.icon
                    sourceSize: Qt.size(16 * picker.u, 16 * picker.u)
                    color: "transparent"
                }
                UICore.Text {
                    id: rowName
                    x: 28 * picker.u
                    width: Math.min(implicitWidth, parent.width - x - 20 * picker.u)
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.modelData.label
                    elide: Text.ElideRight
                }
                UICore.Text {
                    x: rowName.x + rowName.width + 8 * picker.u
                    width: Math.max(0, parent.width - x - 20 * picker.u)
                    anchors.verticalCenter: parent.verticalCenter
                    horizontalAlignment: Text.AlignRight
                    text: row.modelData.group
                    elide: Text.ElideLeft
                    color: UICore.Theme.disabledTextColor
                }
                Rectangle {
                    visible: picker.has(row.modelData.cmd)
                    anchors.right: parent.right
                    anchors.rightMargin: 9 * picker.u
                    anchors.verticalCenter: parent.verticalCenter
                    width: 5 * picker.u
                    height: width
                    radius: width / 2
                    color: "#3b7fd9"
                }
                MouseArea {
                    id: rowArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: { list.currentIndex = row.index; picker.add(row.index); field.forceActiveFocus() }
                }
            }
        }
    }
}
