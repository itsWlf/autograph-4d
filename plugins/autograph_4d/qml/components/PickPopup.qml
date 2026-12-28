// A popup to choose something from a list by name, in the look of the generator popup
// (EffectPopup): a search field above a list of entries with their icons. It can hold several
// lists side by side, each with a title. The Outliner uses it for its composition, for the audio
// mix (with the project's sounds beside it) and for the source of an audio track.
//
//   open it with openAt(item, lists, done)
//   lists: [{ title, placeholder, rows, items: [{ id, name, icon, current, action, off }] }]
//          current: the entry that is chosen now (marked); action: something that is made, not
//          chosen ("New Audio Mix"): it stays in the list whatever is typed; off: greyed
//   done:  function(listIndex, entry), called once for the entry that was chosen
//
// Keys: Up / Down move the mark, Enter chooses, Left / Right (while the search field is empty)
// go to the list beside it, Escape closes.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

UICore.Popup {
    id: pop

    property var lists: []
    property var done: null
    property string namePrefix: "pick"      // objectNames: <prefix>Box_<list>, <prefix>Entry_<list>_<row>
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    function openAt(item, entries, fn) {
        parent = item
        lists = entries
        done = fn
        open()
    }

    function choose(listIndex, entry) {
        if (!entry || entry.off)
            return
        var fn = done
        close()
        if (fn)
            fn(listIndex, entry)
    }

    // the boxes, for the keys that go from one to the next (and for the tests)
    function box(i) { return boxes.itemAt(i) }

    function debugState() {     // Test hook: the Outliner's audio test calls it by name
        var out = []
        for (var i = 0; i < boxes.count; ++i) {
            var b = boxes.itemAt(i)
            out.push({ title: b.title, shown: b.shown.map(function(e) { return e.name }), marked: b.currentEntry ? b.currentEntry.name : "" })
        }
        return JSON.stringify({ open: pop.opened, lists: out })
    }

    x: 0
    y: parent ? parent.height + 2 : 0
    padding: 6 * pop.u
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    onOpened: {
        for (var i = 0; i < boxes.count; ++i)
            boxes.itemAt(i).reset()
        if (boxes.count > 0)
            boxes.itemAt(0).filterInput.forceActiveFocus()
    }

    contentItem: RowLayout {
        spacing: 4 * pop.u

        Repeater {
            id: boxes
            model: pop.lists.length

            ColumnLayout {
                id: box
                required property int index
                readonly property var spec: pop.lists[index] ? pop.lists[index] : ({})
                readonly property string title: spec.title ? spec.title : ""
                readonly property var items: spec.items ? spec.items : []
                property string filter: ""
                // what the search leaves: the entries whose name holds the text, and every action
                readonly property var shown: {
                    var f = filter.trim().toLowerCase()
                    if (f === "")
                        return items
                    return items.filter(function(e) { return !!e.action || ("" + e.name).toLowerCase().indexOf(f) >= 0 })
                }
                readonly property var currentEntry: boxList.currentIndex >= 0 && boxList.currentIndex < shown.length ? shown[boxList.currentIndex] : null
                readonly property alias filterInput: boxFilter

                function reset() {
                    boxFilter.text = ""
                    filter = ""
                    // the mark starts on what is chosen now
                    var at = 0
                    for (var i = 0; i < items.length; ++i)
                        if (items[i].current)
                            at = i
                    boxList.currentIndex = at
                    boxList.positionViewAtIndex(at, ListView.Contain)
                }
                function sideways(dir) {
                    var to = boxes.itemAt(index + dir)
                    if (to)
                        to.filterInput.forceActiveFocus()
                }

                objectName: pop.namePrefix + "Box_" + index
                spacing: 3 * pop.u

                UICore.Text {
                    visible: box.title !== ""
                    text: box.title
                    color: UICore.Theme.disabledTextColor
                    font.pixelSize: 11 * pop.u
                    Layout.leftMargin: 3 * pop.u
                }

                Rectangle {
                    implicitWidth: 220 * pop.u
                    implicitHeight: boxFilter.implicitHeight + boxList.height + 10
                    color: UICore.Theme.lightBackgroundColor
                    border.width: 1
                    border.color: UICore.Theme.outlineColor
                    radius: 3 * pop.u

                    UICore.TextLineInput {
                        id: boxFilter
                        objectName: pop.namePrefix + "Filter_" + box.index
                        x: 3 * pop.u
                        y: 3 * pop.u
                        width: parent.width - 6
                        placeholderText: box.spec.placeholder ? box.spec.placeholder : "Type a name"
                        background: Rectangle {
                            color: UICore.Theme.textInputSecondaryBackgroundColor
                            border.width: 1
                            border.color: boxFilter.activeFocus ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
                        }
                        onTextEdited: { box.filter = text; boxList.currentIndex = 0 }
                        // the keys of the list are claimed before a shortcut of Autograph on the same key
                        Keys.onShortcutOverride: function(event) {
                            event.accepted = event.key === Qt.Key_Up || event.key === Qt.Key_Down || event.key === Qt.Key_Return || event.key === Qt.Key_Enter
                                             || ((event.key === Qt.Key_Left || event.key === Qt.Key_Right) && boxFilter.text === "")
                        }
                        Keys.onDownPressed: boxList.currentIndex = Math.min(boxList.count - 1, boxList.currentIndex + 1)
                        Keys.onUpPressed: boxList.currentIndex = Math.max(0, boxList.currentIndex - 1)
                        Keys.onLeftPressed: function(event) { if (boxFilter.text === "") box.sideways(-1); else event.accepted = false }
                        Keys.onRightPressed: function(event) { if (boxFilter.text === "") box.sideways(1); else event.accepted = false }
                        onAccepted: pop.choose(box.index, box.currentEntry)
                        UICore.MouseDefocuser.enabled: false
                    }

                    ListView {
                        id: boxList
                        x: 3 * pop.u
                        y: boxFilter.y + boxFilter.height + 3
                        width: parent.width - 6
                        height: 24 * pop.u * (box.spec.rows ? box.spec.rows : 9)
                        clip: true
                        model: box.shown
                        currentIndex: 0
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar { policy: boxList.contentHeight > boxList.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                        delegate: Rectangle {
                            id: entry
                            required property var modelData
                            required property int index
                            objectName: pop.namePrefix + "Entry_" + box.index + "_" + index
                            width: boxList.width
                            height: 24 * pop.u
                            // the marked entry: brighter in the list that has the keyboard
                            color: ListView.isCurrentItem ? (boxFilter.activeFocus ? UICore.Theme.hoverColor : UICore.Theme.lightBackgroundColor) : "transparent"
                            opacity: entry.modelData.off ? 0.45 : 1
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 6 * pop.u
                                anchors.rightMargin: 12 * pop.u
                                spacing: 6 * pop.u
                                IconImage {
                                    source: entry.modelData.icon ? entry.modelData.icon : "image://plugin-res/com.leftangle.AppLib/Icons/Empty_Icon"
                                    sourceSize: Qt.size(16, 16)
                                    color: "transparent"
                                    Layout.preferredWidth: 16 * pop.u
                                    Layout.preferredHeight: 16 * pop.u
                                }
                                UICore.Text {
                                    text: entry.modelData.name
                                    elide: Text.ElideRight
                                    font.italic: !!entry.modelData.action
                                    font.bold: !!entry.modelData.current
                                    Layout.fillWidth: true
                                }
                                // what is chosen now
                                Rectangle {
                                    visible: !!entry.modelData.current
                                    color: UICore.Theme.highlightColor
                                    radius: width / 2
                                    Layout.preferredWidth: 6 * pop.u
                                    Layout.preferredHeight: 6 * pop.u
                                }
                            }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                onEntered: boxList.currentIndex = entry.index
                                onClicked: pop.choose(box.index, entry.modelData)
                            }
                        }
                    }
                    UICore.Text {
                        visible: box.shown.length === 0
                        anchors.centerIn: boxList
                        width: boxList.width - 16 * pop.u
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        color: UICore.Theme.disabledTextColor
                        text: box.items.length === 0 ? (box.spec.empty ? box.spec.empty : "Nothing to choose") : "No name holds that text"
                    }
                }
            }
        }
    }
}
