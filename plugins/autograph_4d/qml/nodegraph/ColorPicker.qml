// The colour of nodes: a square for saturation and value, a bar for the hue, a field for a hex
// colour, and a button for the usual colour. (Taken from the ColorPicker of Autograph 4D; the one of
// Autograph itself cannot be made by a plug-in.) edited() comes while the user drags; the panel sets
// the colour when the picker closes, which makes one undo step of it.
import QtQuick
import QtQuick.Controls as Q
import com.leftangle.UICore 1.0 as UICore

Q.Popup {
    id: pop
    readonly property real u: UICore.Theme.guiScaleFactor
    property real h: 0              // 0 to 1, as the next two
    property real s: 0
    property real v: 1
    readonly property color now: Qt.hsva(h, s, v, 1)
    readonly property string hex: ("" + now).toUpperCase()
    signal edited(string color)     // "#RRGGBB", or "" for the usual one

    function ask(color) {
        take(color)
        open()
    }
    function take(color) {
        var c = Qt.color(color)
        if (c.hsvHue >= 0)          // grey and black have no hue: the bar stays where it is
            h = c.hsvHue
        s = c.hsvSaturation
        v = c.hsvValue
    }
    function clamp(x) { return Math.min(1, Math.max(0, x)) }

    width: 216 * u
    padding: 8 * u
    background: Rectangle {
        color: UICore.Theme.lightBackgroundColor
        border.width: 1
        border.color: UICore.Theme.outlineColor
        radius: 3 * pop.u
    }
    Look { id: look }

    contentItem: Column {
        spacing: 8 * pop.u

        Item {      // saturation to the right, value up
            id: square
            objectName: "ngColorSquare"
            width: parent.width; height: 130 * pop.u
            Rectangle { anchors.fill: parent; color: Qt.hsva(pop.h, 1, 1, 1) }
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: "#ffffffff" }
                    GradientStop { position: 1; color: "#00ffffff" }
                }
            }
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0; color: "#00000000" }
                    GradientStop { position: 1; color: "#ff000000" }
                }
            }
            Rectangle {
                x: pop.s * square.width - width / 2; y: (1 - pop.v) * square.height - height / 2
                width: 11 * pop.u; height: width; radius: width / 2
                color: "transparent"
                border.width: 2
                border.color: pop.v > 0.5 && pop.s < 0.5 ? "black" : "white"
            }
            MouseArea {
                anchors.fill: parent
                preventStealing: true
                function at(m) {
                    pop.s = pop.clamp(m.x / width)
                    pop.v = 1 - pop.clamp(m.y / height)
                    pop.edited(pop.hex)
                }
                onPressed: function(m) { at(m) }
                onPositionChanged: function(m) { if (pressed) at(m) }
            }
        }
        Rectangle {
            objectName: "ngColorHue"
            width: parent.width; height: 14 * pop.u
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.000; color: "#ff0000" }
                GradientStop { position: 0.167; color: "#ffff00" }
                GradientStop { position: 0.333; color: "#00ff00" }
                GradientStop { position: 0.500; color: "#00ffff" }
                GradientStop { position: 0.667; color: "#0000ff" }
                GradientStop { position: 0.833; color: "#ff00ff" }
                GradientStop { position: 1.000; color: "#ff0000" }
            }
            Rectangle {
                x: pop.h * (parent.width - width); y: -2 * pop.u
                width: 5 * pop.u; height: parent.height + 4 * pop.u
                color: "transparent"
                border.width: 2
                border.color: "white"
            }
            MouseArea {
                anchors { fill: parent; margins: -3 * pop.u }
                preventStealing: true
                function at(m) {
                    pop.h = Math.min(0.9999, pop.clamp((m.x - 3 * pop.u) / parent.width))
                    pop.edited(pop.hex)
                }
                onPressed: function(m) { at(m) }
                onPositionChanged: function(m) { if (pressed) at(m) }
            }
        }
        Row {
            spacing: 6 * pop.u
            Rectangle {
                width: 26 * pop.u; height: 22 * pop.u
                color: pop.now
                border.width: 1
                border.color: UICore.Theme.outlineColor
            }
            Rectangle {
                width: 84 * pop.u; height: 22 * pop.u
                color: look.field
                radius: 2 * pop.u
                border.width: 1
                border.color: field.activeFocus ? UICore.Theme.highlightColor : look.fieldBorder
                TextInput {
                    id: field
                    objectName: "ngColorHex"
                    anchors.fill: parent
                    horizontalAlignment: TextInput.AlignHCenter
                    verticalAlignment: TextInput.AlignVCenter
                    text: pop.hex
                    color: UICore.Theme.textColor
                    font: UICore.Theme.guiMainFont
                    selectByMouse: true
                    Keys.onShortcutOverride: function(event) { event.accepted = true }
                    onAccepted: {
                        var t = text.trim().replace("#", "")
                        if (/^([0-9a-fA-F]{3}){1,2}$/.test(t)) {
                            pop.take("#" + t)
                            pop.edited(pop.hex)
                        }
                        text = Qt.binding(function() { return pop.hex })
                    }
                }
            }
            BarButton {
                objectName: "ngColorUsual"
                text: "Default"
                tip: "The usual colour of nodes"
                onClicked: {
                    pop.edited("")
                    pop.close()
                }
            }
        }
    }
}
