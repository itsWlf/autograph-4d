// One setting of the Render Queue's Format / Output tab (rq_backend "fields").
// The row's static part says what it is (group heading, choice, number, switch, text, preset);
// the state part carries the value and whether it can be edited right now.
// A group and the rows below it read as one card: every row paints the card colour, and a
// group heading leaves a gap above itself (the pane shows through) to end the card before it.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: f

    required property var row
    required property var st
    required property int index

    property QtObject backend: null
    property var panel: null

    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property string type: row && row.type ? row.type : ""
    // above a group heading: the last bit of the card before it, then the gap
    readonly property real cardEnd: type === "group" && index > 0 ? 6 * u : 0
    readonly property real gap: type === "group" && index > 0 ? 8 * u : 0
    readonly property bool on: !!(st && st.enabled)
    readonly property real labelWidth: panel ? panel.fieldLabelWidth : 130 * u

    width: ListView.view ? ListView.view.width - ListView.view.rightMargin : 200
    height: (type === "group" ? 34 : 28) * u + cardEnd + gap

    Rectangle { width: parent.width; height: f.cardEnd; color: f.panel ? f.panel.cardColor : "transparent" }
    Rectangle {
        y: f.cardEnd + f.gap
        width: parent.width
        height: parent.height - y
        color: f.panel ? f.panel.cardColor : "transparent"
    }

    // The label of the option with this id (the id itself when it is not in the list).
    function optionLabel(id) {
        var list = row.options ? row.options : []
        for (var i = 0; i < list.length; ++i)
            if (list[i].id === id && !list[i].sep)
                return list[i].label
        return id === undefined ? "" : String(id)
    }

    Loader {
        anchors.fill: parent
        anchors.topMargin: f.cardEnd + f.gap
        sourceComponent: f.type === "group" ? groupComp : rowComp
    }

    Component {
        id: groupComp
        Item {
            MouseArea { anchors.fill: parent; onClicked: f.backend.toggleGroup(f.row.key) }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 6 * f.u
                spacing: 4 * f.u
                Chevron { collapsed: !!f.st.value; onClicked: f.backend.toggleGroup(f.row.key) }
                UICore.Text {
                    text: f.row.label
                    font: UICore.Theme.panelTitleFont
                    // font.bold cannot be bound next to the whole `font`
                    Component.onCompleted: font.bold = true
                    Layout.fillWidth: true
                }
            }
        }
    }

    Component {
        id: rowComp
        RowLayout {
            spacing: 6 * f.u
            opacity: f.on ? 1 : 0.45
            UICore.Text {
                text: f.row.label
                elide: Text.ElideRight
                Layout.leftMargin: 14 * f.u
                Layout.preferredWidth: f.labelWidth
                HoverHandler { id: labelHover }
                UICore.ToolTip { visible: labelHover.hovered && !!f.row.tip; delay: 700; text: f.row.tip ? f.row.tip : "" }
            }
            Loader {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 240 * f.u
                Layout.minimumWidth: 70 * f.u
                Layout.maximumWidth: 280 * f.u
                enabled: f.on
                sourceComponent: f.type === "enum" || f.type === "preset" ? enumEditor
                               : f.type === "bool" ? boolEditor
                               : f.type === "text" ? textEditor
                               : numEditor
            }
            // Save the current settings as a preset.
            IconBtn {
                id: saveBtn
                visible: f.type === "preset"
                iconPath: "Params/Add_Element"
                tip: "Save these settings as a preset\nRight click: remove one of your presets"
                onClicked: f.panel.openRename(saveBtn, f.st.value === "(custom)" ? "My preset" : f.st.value,
                                              function(text) { f.backend.savePreset(text) })
                MouseArea {
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: {
                        var names = f.backend.presetNames
                        var list = []
                        for (var i = 0; i < names.length; ++i)
                            list.push({ label: "Remove “" + names[i] + "”", arg: names[i] })
                        f.panel.openMenu(saveBtn, list, function(e) { f.backend.removePreset(e.arg) })
                    }
                }
            }
            Item { Layout.fillWidth: true; Layout.preferredWidth: 0; Layout.minimumWidth: 6 * f.u }
        }
    }

    Component {
        id: enumEditor
        Item {
            Rectangle {
                id: box
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 22 * f.u
                radius: 4 * f.u
                color: boxHover.hovered ? f.panel.cardFieldHoverColor : f.panel.cardFieldColor
                border.width: 1
                border.color: f.panel.cardFieldBorderColor
                HoverHandler { id: boxHover }
                UICore.Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 8 * f.u
                    anchors.right: arrow.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: f.optionLabel(f.st.value)
                    elide: Text.ElideRight
                }
                Chevron { id: arrow; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; enabled: false }
                MouseArea {
                    anchors.fill: parent
                    onClicked: f.panel.openList(box, f.row.options ? f.row.options : [], f.st.value,
                                                function(id) { f.backend.setField(f.row.key, id) })
                }
            }
        }
    }

    Component {
        id: boolEditor
        Item {
            Rectangle {
                id: check
                anchors.verticalCenter: parent.verticalCenter
                width: 18 * f.u
                height: 18 * f.u
                radius: 3 * f.u
                readonly property bool checked: !!f.st.value
                color: checked ? f.panel.tickColor : f.panel.cardFieldColor
                border.width: 1
                border.color: checkArea.containsMouse ? UICore.Theme.textColor : (checked ? f.panel.tickColor : f.panel.cardFieldBorderColor)
                IconImage {
                    anchors.centerIn: parent
                    visible: check.checked
                    source: "image://plugin-res/com.leftangle.UICore/Icons/Controls/Checked"
                    sourceSize: Qt.size(13 * f.u, 13 * f.u)
                    color: f.panel.paneColor
                }
                MouseArea {
                    id: checkArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: f.backend.setField(f.row.key, !check.checked)
                }
            }
        }
    }

    Component {
        id: textEditor
        Item {
            UICore.TextLineInput {
                id: input
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 22 * f.u
                Binding {
                    target: input
                    property: "text"
                    when: !input.activeFocus
                    value: f.st.value !== undefined ? String(f.st.value) : ""
                    restoreMode: Binding.RestoreNone
                }
                onEditingFinished: if (text !== String(f.st.value)) f.backend.setField(f.row.key, text)
            }
        }
    }

    Component {
        id: numEditor
        Item {
            UICore.SpinBox {
                id: spin
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 22 * f.u
                property bool ready: false
                isInt: f.type === "int"
                decimals: f.row.decimals !== undefined ? f.row.decimals : (f.type === "int" ? 0 : 2)
                suffix: f.row.suffix ? " " + f.row.suffix : ""
                minimum: f.row.min !== undefined ? f.row.min : -1e12
                maximum: f.row.max !== undefined ? f.row.max : 1e12
                wheelEnabled: false
                background: Rectangle {
                    implicitWidth: 40 * f.u
                    radius: 4 * f.u
                    color: spin.hovered || spin.editing ? f.panel.cardFieldHoverColor : f.panel.cardFieldColor
                    border.width: 1
                    border.color: f.panel.cardFieldBorderColor
                }
                // Started once the range is in place, or the value is clamped to the default range.
                Binding {
                    target: spin
                    property: "value"
                    when: spin.ready && !spin.editing && !spin.dragging
                    restoreMode: Binding.RestoreNone
                    value: f.st.value !== undefined ? f.st.value : 0
                }
                onValueChangedByUser: f.backend.setField(f.row.key, value)
                Component.onCompleted: ready = true
            }
        }
    }
}
