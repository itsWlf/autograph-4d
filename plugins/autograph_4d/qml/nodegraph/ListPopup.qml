// A ChoiceList that drops down from a button or opens at the mouse.
import QtQuick
import QtQuick.Controls as Q
import com.leftangle.UICore 1.0 as UICore

Q.Popup {
    id: popup
    property alias entries: list.entries
    property alias placeholder: list.placeholder
    property alias listName: list.objectName
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property int headings: new Set(entries.map(function(e) { return e.section || "" }).filter(Boolean)).size
    signal chosen(string id)

    function ask(what) {
        entries = what
        open()
        list.start()
    }

    width: 250 * u
    padding: 4 * u
    background: Rectangle {
        color: UICore.Theme.lightBackgroundColor
        border.width: 1
        border.color: UICore.Theme.outlineColor
        radius: 3 * popup.u
    }
    contentItem: ChoiceList {
        id: list
        onChosen: function(id) {
            popup.close()
            popup.chosen(id)
        }
        onCancelled: popup.close()
    }
}
