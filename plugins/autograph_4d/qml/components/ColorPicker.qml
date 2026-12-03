// Colour picker popup: a saturation / value square, a hue bar, an alpha bar, a hex field and
// the old and new colour side by side. It knows nothing about Params: it reports through
//   edited(r, g, b, a)   while dragging or typing (values 0..1)
//   began() / ended()    around a run of edits, so the caller can group them in one undo step
// Values above 1 (HDR) cannot be made here; the row's own number fields still take them.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

UICore.Popup {
    id: pop

    readonly property real u: UICore.Theme.guiScaleFactor
    property bool hasAlpha: true
    property real h: 0          // 0..1
    property real s: 0
    property real v: 1
    property real a: 1
    property color before: "black"
    property bool editing: false
    readonly property color now: Qt.hsva(h, s, v, hasAlpha ? a : 1)
    readonly property color opaque: Qt.hsva(h, s, v, 1)

    signal began()
    signal edited(real r, real g, real b, real a)
    signal ended()

    // Open the picker below `item` on a colour (components 0 to 1). The colour it opened with is
    // kept for the "before" swatch.
    function openAt(item, r, g, b, alpha, withAlpha) {
        parent = item
        hasAlpha = withAlpha
        setRgb(r, g, b)
        a = Math.min(1, Math.max(0, alpha))
        before = Qt.rgba(clamp(r), clamp(g), clamp(b), withAlpha ? a : 1)
        editing = false
        open()
    }

    function clamp(x) { return Math.min(1, Math.max(0, x)) }

    // Keeps the hue when the colour has none of its own (grey, black).
    function setRgb(r, g, b) {
        var c = Qt.rgba(clamp(r), clamp(g), clamp(b), 1)
        var mx = Math.max(c.r, c.g, c.b), mn = Math.min(c.r, c.g, c.b)
        v = mx
        s = mx > 0 ? (mx - mn) / mx : 0
        if (mx - mn > 1e-6) {
            var d = mx - mn, hh
            if (mx === c.r) hh = ((c.g - c.b) / d) % 6
            else if (mx === c.g) hh = (c.b - c.r) / d + 2
            else hh = (c.r - c.g) / d + 4
            h = ((hh / 6) % 1 + 1) % 1
        }
    }

    // Report the colour as it is now. The first change of a drag also says that an edit began, so
    // that the whole drag is one undo step.
    function push() {
        if (!editing) {
            editing = true
            began()
        }
        var c = Qt.hsva(h, s, v, 1)
        edited(c.r, c.g, c.b, a)
    }

    // One colour component as two hex digits.
    function hex2(x) {
        var t = Math.round(clamp(x) * 255).toString(16)
        return t.length < 2 ? "0" + t : t
    }

    readonly property string hexText: "#" + hex2(opaque.r) + hex2(opaque.g) + hex2(opaque.b)

    // Take a typed hex colour (#rgb or #rrggbb). False when the text is not one.
    function applyHex(text) {
        var t = text.trim().replace("#", "")
        if (t.length === 3)
            t = t[0] + t[0] + t[1] + t[1] + t[2] + t[2]
        if (!/^[0-9a-fA-F]{6}$/.test(t))
            return false
        setRgb(parseInt(t.substr(0, 2), 16) / 255, parseInt(t.substr(2, 2), 16) / 255, parseInt(t.substr(4, 2), 16) / 255)
        push()
        return true
    }

    x: parent ? Math.min(0, parent.width - width) : 0
    y: parent ? parent.height + 2 : 0
    padding: 8 * u
    modal: false
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onClosed: {
        if (editing) {
            editing = false
            ended()
        }
    }

    // A horizontal bar with a handle: value 0..1.
    component Bar: Item {
        id: bar
        property real value: 0
        property alias fill: fillItem.data
        signal moved(real value)
        implicitHeight: 14 * pop.u
        Item {
            id: fillItem
            anchors.fill: parent
            clip: true
        }
        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.width: 1
            border.color: UICore.Theme.outlineColor
        }
        Rectangle {
            x: Math.round(bar.value * (bar.width - width))
            y: -2
            width: 5 * pop.u
            height: parent.height + 4
            color: "transparent"
            border.width: 2
            border.color: "white"
            Rectangle { anchors.fill: parent; anchors.margins: -1; color: "transparent"; border.width: 1; border.color: "black" }
        }
        MouseArea {
            anchors.fill: parent
            anchors.margins: -3
            preventStealing: true
            function at(mx) { bar.moved(pop.clamp((mx - 3) / Math.max(1, bar.width))) }
            onPressed: function(mouse) { at(mouse.x) }
            onPositionChanged: function(mouse) { if (pressed) at(mouse.x) }
        }
    }

    contentItem: ColumnLayout {
        spacing: 8 * pop.u

        // saturation (x) and value (y) of the current hue
        Item {
            id: square
            objectName: "colorSquare"
            Layout.preferredWidth: 200 * pop.u
            Layout.preferredHeight: 140 * pop.u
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
            Rectangle { anchors.fill: parent; color: "transparent"; border.width: 1; border.color: UICore.Theme.outlineColor }
            Rectangle {
                x: Math.round(pop.s * square.width - width / 2)
                y: Math.round((1 - pop.v) * square.height - height / 2)
                width: 11 * pop.u
                height: width
                radius: width / 2
                color: "transparent"
                border.width: 2
                border.color: pop.v > 0.5 && pop.s < 0.5 ? "black" : "white"
            }
            MouseArea {
                anchors.fill: parent
                preventStealing: true
                // Set saturation and value from a point in the square.
                function at(mx, my) {
                    pop.s = pop.clamp(mx / Math.max(1, square.width))
                    pop.v = 1 - pop.clamp(my / Math.max(1, square.height))
                    pop.push()
                }
                onPressed: function(mouse) { at(mouse.x, mouse.y) }
                onPositionChanged: function(mouse) { if (pressed) at(mouse.x, mouse.y) }
            }
        }

        Bar {
            objectName: "colorHue"
            Layout.fillWidth: true
            value: pop.h
            onMoved: function(value) { pop.h = Math.min(0.9999, value); pop.push() }
            fill: Rectangle {
                anchors.fill: parent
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
            }
        }

        Bar {
            objectName: "colorAlpha"
            visible: pop.hasAlpha
            Layout.fillWidth: true
            value: pop.a
            onMoved: function(value) { pop.a = value; pop.push() }
            fill: [
                // checker, so that transparency shows
                Grid {
                    columns: Math.ceil(parent.width / (7 * pop.u)) + 1
                    Repeater {
                        model: parent.columns * 2
                        Rectangle {
                            required property int index
                            width: 7 * pop.u
                            height: 7 * pop.u
                            color: (index + Math.floor(index / parent.columns)) % 2 === 0 ? "#888888" : "#555555"
                        }
                    }
                },
                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: Qt.rgba(pop.opaque.r, pop.opaque.g, pop.opaque.b, 0) }
                        GradientStop { position: 1; color: pop.opaque }
                    }
                }
            ]
        }

        RowLayout {
            spacing: 6 * pop.u
            // before | now
            Rectangle {
                Layout.preferredWidth: 26 * pop.u
                Layout.preferredHeight: 20 * pop.u
                color: pop.before
                border.width: 1
                border.color: UICore.Theme.outlineColor
                UICore.ToolTip { visible: beforeArea.containsMouse; text: "The colour before. Click to go back to it."; delay: 700 }
                MouseArea {
                    id: beforeArea
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        pop.setRgb(pop.before.r, pop.before.g, pop.before.b)
                        pop.a = pop.before.a
                        pop.push()
                    }
                }
            }
            Rectangle {
                objectName: "colorNow"
                Layout.preferredWidth: 26 * pop.u
                Layout.preferredHeight: 20 * pop.u
                color: pop.now
                border.width: 1
                border.color: UICore.Theme.outlineColor
            }
            UICore.TextLineInput {
                id: hexInput
                objectName: "colorHex"
                Layout.fillWidth: true
                text: pop.hexText
                horizontalAlignment: Text.AlignHCenter
                onAccepted: {
                    if (!pop.applyHex(text))
                        text = pop.hexText
                }
                onActiveFocusChanged: if (!activeFocus) text = Qt.binding(function() { return pop.hexText })
                UICore.MouseDefocuser.enabled: false
            }
            UICore.Text {
                visible: pop.hasAlpha
                text: Math.round(pop.a * 100) + " %"
                color: UICore.Theme.disabledTextColor
                Layout.preferredWidth: 38 * pop.u
                horizontalAlignment: Text.AlignRight
            }
        }
    }
}
