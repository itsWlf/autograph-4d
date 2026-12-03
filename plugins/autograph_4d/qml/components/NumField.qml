// One dimension of a numeric Param, drawn with Autograph's own spin box.
// Shows the resolved value (after generators/modifiers); while hovered, edited or dragged it
// shows the stored value, which is what an edit changes. The Inspector does the same.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

UICore.SpinBox {
    id: spin

    property var row: ({})
    property var st: ({})
    property int dim: 0
    property QtObject backend: null

    readonly property real k: row.scale ? row.scale : 1
    readonly property bool hasGenerator: !!(st && st.gen)
    readonly property bool busy: editing || dragging
    property real lastSent: NaN
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    // The value binding starts only once range, decimals and scale are in place; a value
    // assigned earlier is clamped to the control's default range.
    property bool ready: false

    // The value to show, in the field's units: the stored one while editing, else what the layer
    // shows right now.
    function sourceValue(useStored) {
        if (!st)
            return 0
        var src = useStored ? st.stored : st.vals
        var v = src ? src[dim] : 0
        return (v === undefined || v === null ? 0 : v) * k
    }

    decimals: row.decimals !== undefined ? row.decimals : 2
    isInt: !!row.isInt
    suffix: row.suffix ? row.suffix : ""
    minimum: row.min !== undefined ? row.min : -1e12
    maximum: row.max !== undefined ? row.max : 1e12
    showRange: !!row.showRange
    wheelEnabled: false
    enabled: !hasGenerator
    implicitWidth: 40 * u

    // Dark field as in the design; Autograph's own tints mark a generator, a keyframe at the
    // current time and an animated value.
    property color fieldColor: "#1b1b1b"
    background: Rectangle {
        implicitWidth: 40
        radius: 2
        color: {
            if (spin.hasGenerator)
                return UICore.Style.numeric_param_spinbox_with_generator_background_color
            if (spin.st && spin.st.key === 2)
                return UICore.Style.numeric_param_spinbox_on_keyframe_background_color
            if (spin.st && spin.st.key === 1)
                return UICore.Style.numeric_param_spinbox_animated_background_color
            return spin.hovered || spin.editing ? Qt.lighter(spin.fieldColor, 1.35) : spin.fieldColor
        }
        Rectangle {
            visible: spin.showRange && spin.maximum > spin.minimum && !spin.editing
            height: parent.height
            radius: 2
            width: parent.width * Math.max(0, Math.min(1, (spin.value - spin.minimum) / (spin.maximum - spin.minimum)))
            color: Qt.rgba(1, 1, 1, 0.10)
        }
    }

    textColor: {
        if (hasGenerator)
            return UICore.Style.numeric_param_spinbox_with_generator_text_color
        if (st && st.driven && !hovered && !busy)
            return UICore.Style.numeric_param_spinbox_with_modifier_text_color
        if (st && st.mixed)
            return UICore.Theme.mainYellowColor
        return enabled ? UICore.Theme.textColor : UICore.Theme.disabledTextColor
    }

    // A Binding element survives the control assigning its own value during an edit.
    Binding {
        target: spin
        property: "value"
        when: spin.ready && !spin.busy
        restoreMode: Binding.RestoreNone
        value: spin.sourceValue(spin.hovered)
    }

    // Send the field's value to the backend, once per change.
    function commit() {
        if (!backend || row.id === undefined)
            return
        var v = value / k
        if (v === lastSent)
            return
        lastSent = v
        backend.setValue(row.id, dim, v)
    }

    onValueChanged: if (busy) commit()
    onFastEditBegin: if (backend) backend.beginEdit(row.id)
    onFastEditEnd: {
        if (backend)
            backend.endEdit()
        lastSent = NaN
    }
    onEditingFinished: {
        // Typed entry: commit unless nothing changed.
        if (Math.abs(value - sourceValue(true)) > 1e-9)
            commit()
        lastSent = NaN
    }

    // Step buttons as in Cinema 4D: one unit up or down per click. Shown on wide enough
    // fields that are not a slider and have nothing connected.
    function stepBy(n) {
        if (!backend || row.id === undefined)
            return
        var v = sourceValue(true) + n
        v = Math.max(minimum, Math.min(maximum, v))
        backend.setValue(row.id, dim, v / k)
    }

    Column {
        id: steppers
        visible: !spin.showRange && !spin.hasGenerator && spin.width >= 56 * spin.u && !spin.editing
        anchors.right: parent.right
        anchors.rightMargin: 1
        anchors.verticalCenter: parent.verticalCenter
        z: 5
        Repeater {
            model: [1, -1]
            Rectangle {
                id: stepBtn
                required property var modelData
                width: 11 * spin.u
                height: Math.floor((spin.height - 2) / 2)
                color: stepArea.pressed ? Qt.rgba(1, 1, 1, 0.28) : (stepArea.containsMouse ? Qt.rgba(1, 1, 1, 0.16) : Qt.rgba(1, 1, 1, 0.06))
                Canvas {
                    anchors.centerIn: parent
                    width: 7
                    height: 5
                    scale: spin.u
                    rotation: stepBtn.modelData > 0 ? 0 : 180
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.reset()
                        ctx.fillStyle = "#c8c8c8"
                        ctx.beginPath()
                        ctx.moveTo(0.5, 4.5)
                        ctx.lineTo(3.5, 0.5)
                        ctx.lineTo(6.5, 4.5)
                        ctx.closePath()
                        ctx.fill()
                    }
                }
                MouseArea {
                    id: stepArea
                    anchors.fill: parent
                    hoverEnabled: true
                    preventStealing: true
                    onClicked: spin.stepBy(stepBtn.modelData)
                }
            }
        }
    }

    Component.onCompleted: {
        if (row.step > 0)
            increments = row.step
        ready = true
    }
}
