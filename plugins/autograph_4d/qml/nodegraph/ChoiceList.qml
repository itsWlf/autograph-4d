// A searchable list with icons: type to filter, arrows and Enter or a click to choose.
import QtQuick
import QtQuick.Controls as Q
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Item {
    id: root
    // [{id, label, section, icon, info, last}]. Those with `last` are there for the mouse: Enter does not
    // start with them, and they come after the others once something was typed.
    property var entries: []
    property string placeholder: "Search"
    property string emptyText: "Nothing found"
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property var shown: {
        var t = search.text.toLowerCase()
        if (t === "")
            return entries
        var found = entries.filter(function(e) { return e.label.toLowerCase().indexOf(t) >= 0 })
        return found.filter(function(e) { return !e.last }).concat(found.filter(function(e) { return !!e.last }))
    }
    function first() { return Math.max(0, shown.findIndex(function(e) { return !e.last })) }
    signal chosen(string id)
    signal cancelled()

    function start() {
        search.text = ""
        list.currentIndex = first()
        list.positionViewAtBeginning()
        search.forceActiveFocus()
    }
    function pick() {
        if (list.currentIndex >= 0 && list.currentIndex < shown.length)
            chosen(shown[list.currentIndex].id)
    }

    Look { id: look }
    Rectangle {
        id: field
        width: parent.width; height: 24 * root.u
        color: look.field
        radius: 2 * root.u
        border.width: 1
        border.color: search.activeFocus ? UICore.Theme.highlightColor : look.fieldBorder
        TextInput {
            id: search
            objectName: "ngSearch"
            anchors { fill: parent; leftMargin: 8 * root.u; rightMargin: 8 * root.u }
            verticalAlignment: TextInput.AlignVCenter
            color: UICore.Theme.textColor
            font: UICore.Theme.guiMainFont
            clip: true
            onTextChanged: list.currentIndex = root.first()
            Keys.onShortcutOverride: function(event) { event.accepted = true }
            Keys.onPressed: function(event) {
                if (event.key === Qt.Key_Down) list.incrementCurrentIndex()
                else if (event.key === Qt.Key_Up) list.decrementCurrentIndex()
                else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) root.pick()
                else if (event.key === Qt.Key_Escape) root.cancelled()
                else return
                event.accepted = true
            }
        }
        UICore.Text {
            anchors { left: search.left; verticalCenter: parent.verticalCenter }
            visible: search.text === ""
            text: root.placeholder
            color: UICore.Theme.disabledTextColor
        }
    }
    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: field.bottom; bottom: parent.bottom; topMargin: 4 * root.u }
        clip: true
        model: root.shown
        boundsBehavior: Flickable.StopAtBounds
        Q.ScrollBar.vertical: Q.ScrollBar {
            policy: list.contentHeight > list.height ? Q.ScrollBar.AlwaysOn : Q.ScrollBar.AlwaysOff
        }
        // (ListView's own sections do not work with a plain array as the model.)
        delegate: Item {
            id: row
            required property var modelData
            required property int index
            readonly property string before: index > 0 ? root.shown[index - 1].section || "" : ""
            readonly property bool first: !!modelData.section && modelData.section !== before
            width: ListView.view.width; height: (first ? 48 : 24) * root.u
            UICore.Text {
                visible: row.first
                height: 24 * root.u
                leftPadding: 6 * root.u
                verticalAlignment: Text.AlignVCenter
                text: row.modelData.section || ""
                color: UICore.Theme.disabledTextColor
            }
            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 24 * root.u
                color: row.ListView.isCurrentItem ? look.selected : "transparent"
                IconImage {
                    id: icon
                    x: 6 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !!row.modelData.icon
                    width: 16 * root.u; height: 16 * root.u
                    sourceSize: Qt.size(width, height)
                    source: row.modelData.icon || ""
                    color: "transparent"
                }
                UICore.Text {
                    anchors {
                        left: parent.left; leftMargin: (icon.visible ? 28 : 8) * root.u
                        right: info.left; rightMargin: 8 * root.u; verticalCenter: parent.verticalCenter
                    }
                    text: row.modelData.label
                    elide: Text.ElideRight
                }
                UICore.Text {
                    id: info
                    anchors { right: parent.right; rightMargin: 12 * root.u; verticalCenter: parent.verticalCenter }
                    text: row.modelData.info || ""
                    color: UICore.Theme.disabledTextColor
                }
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onPositionChanged: list.currentIndex = row.index
                    onClicked: root.chosen(row.modelData.id)
                }
            }
        }
        UICore.Text {
            anchors.centerIn: parent
            visible: root.shown.length === 0
            text: root.emptyText
            color: UICore.Theme.disabledTextColor
        }
    }
}
