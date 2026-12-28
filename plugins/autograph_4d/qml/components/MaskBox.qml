// The mask box: the list at the top of a 2D layer's Mask tab. One line per mask with a checkbox
// (on / off), what it is, how it masks (Union, Subtract...), what of its picture counts (Alpha,
// Luma, inverted) and whether it moves with the layer. The plus opens the generator popup; layers dragged from the
// Outliner or the Timeline and sources dragged from the Sources or the Project panel are added
// where they are dropped. A line is dragged by its name to change the order, which counts: each
// mask works on the ones above it. A double click on the name opens the mask's settings.
// Lines are selected by a click on the name (Ctrl, Shift) or by a drag that starts beside a
// line's controls or below the lines; what is done to one selected line (switch, mode, channel,
// follow, drag) is done to all the selected ones, and Delete or Backspace removes them.
// The list is three lines high, or as high as the grip below it was dragged (the backend keeps
// that, for every layer); more masks than fit are scrolled.
// Data and edits: ap_backend, "the mask box".
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: box

    property var row: null
    property var st: null
    property QtObject backend: null
    property var panel: null

    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    readonly property int rowId: row ? row.id : -1
    readonly property var masks: st && st.masks ? st.masks : []
    readonly property real lineHeight: 26 * u
    readonly property color fieldColor: panel ? panel.fieldColor : "#1b1b1b"
    readonly property color controlColor: panel ? panel.controlColor : "#3a3a3a"
    readonly property bool narrow: width < 400 * u
    readonly property int atEnd: -2                         // ap_backend.Backend.MASK_END

    // The selected lines (their numbers). The panel keeps them, as it keeps the scroll position,
    // because the box is made anew after every change of the list.
    readonly property string owner: row && row.owner ? row.owner : ""
    property var selected: []
    property int anchorLine: -1
    readonly property string selectedText: selected.join(",")          // test hook
    function keepSel(list) {
        list.sort(function(a, b) { return a - b })
        selected = list
        if (panel) {
            panel.maskSel = list
            panel.maskSelOwner = owner
        }
        if (list.length)
            flick.forceActiveFocus()        // Delete and Backspace are the box's now
    }
    function removeSelected() {
        var which = ats(selected)
        keepSel([])
        if (which.length)
            backend.removeMasks(rowId, which)
    }
    function isSel(i) { return selected.indexOf(i) >= 0 }
    // The lines an action on line `i` is for: all the selected ones when it is one of several.
    function group(i) { return isSel(i) && selected.length > 1 ? selected.slice() : [i] }
    function ats(list) {
        var out = []
        for (var k = 0; k < list.length; ++k)
            if (list[k] < masks.length)
                out.push(masks[list[k]].at)
        return out
    }
    function span(a, b, base) {
        var out = base ? base.slice() : []
        for (var i = Math.min(a, b); i <= Math.max(a, b); ++i)
            if (i >= 0 && i < masks.length && out.indexOf(i) < 0)
                out.push(i)
        return out
    }
    function pick(i, ctrl, shift) {
        if (shift && anchorLine >= 0) {
            keepSel(span(anchorLine, i, ctrl ? selected : null))
            return
        }
        if (ctrl) {
            var list = selected.slice(), at = list.indexOf(i)
            if (at >= 0)
                list.splice(at, 1)
            else
                list.push(i)
            keepSel(list)
        } else {
            keepSel([i])
        }
        anchorLine = i
    }
    // Lines `moving` dropped at the place `goal`: where they end up (the backend's rule), or
    // null when nothing would change.
    function landing(moving, goal) {
        var pos = 0
        for (var i = 0; i < goal && i < masks.length; ++i)
            if (moving.indexOf(i) < 0)
                ++pos
        var out = [], same = true
        for (var k = 0; k < moving.length; ++k) {
            out.push(pos + k)
            same = same && moving[k] === pos + k
        }
        return same ? null : out
    }

    // Where a line that is dragged, or something dropped, would go: 0 above the first line. -1: none.
    property int goal: -1
    property int dragged: -1                                // the line being dragged

    // The height of the lines' window, a whole number of lines (ap_backend.MASK_HEIGHT_*).
    property real boxHeight: Math.max(1, Math.round(backend ? backend.maskHeight() / 26 : 3)) * lineHeight
    readonly property int minLines: 1
    readonly property int maxLines: 30
    readonly property real grip: 7 * u
    readonly property real scrollMax: Math.max(0, flick.contentHeight - flick.height)

    implicitHeight: head.height + list.height + grip + 3 * u

    // `y` among the lines (they scroll): the place between two lines that is nearest.
    function placeAt(y) { return Math.max(0, Math.min(masks.length, Math.round(y / lineHeight))) }
    function scrollTo(y) { glide.stop(); flick.contentY = Math.max(0, Math.min(scrollMax, y)) }
    // The wheel's way: the lines glide to where a jump would have put them.
    property real scrollGoal: 0
    NumberAnimation { id: glide; target: flick; property: "contentY"; duration: 160; easing.type: Easing.OutCubic }
    function glideBy(dy) {
        var from = glide.running ? scrollGoal : flick.contentY
        var to = Math.max(0, Math.min(scrollMax, from + dy))
        if (to === from)
            return false
        scrollGoal = to
        glide.stop()
        glide.from = flick.contentY
        glide.to = to
        glide.start()
        return true
    }
    // Bring a line into view.
    function showLine(i) {
        if (i * lineHeight < flick.contentY)
            scrollTo(i * lineHeight)
        else if ((i + 1) * lineHeight > flick.contentY + flick.height)
            scrollTo((i + 1) * lineHeight - flick.height)
    }
    // A drag is at `y` of the list's window: note the place it aims at, and scroll while it is
    // at the upper or lower edge.
    property real pointerY: 0
    property int edge: 0
    function aim(y) {
        pointerY = y
        edge = scrollMax <= 0 ? 0 : (y < 8 * u ? -1 : (y > list.height - 8 * u ? 1 : 0))
        goal = placeAt(y - 1 + flick.contentY)
    }
    function aimEnd() { edge = 0; goal = -1 }
    Timer {
        interval: 30
        repeat: true
        running: box.edge !== 0
        onTriggered: {
            box.scrollTo(flick.contentY + box.edge * 6 * box.u)
            box.goal = box.placeAt(box.pointerY - 1 + flick.contentY)
        }
    }
    // The rows are made anew after every change of the list, and this box with them: the panel
    // keeps how far the list was scrolled, and whether a mask was added at the end.
    function settle() {
        if (!panel)
            return
        var kept = []
        if (panel.maskSelOwner === owner)
            for (var k = 0; k < panel.maskSel.length; ++k)
                if (panel.maskSel[k] < masks.length)
                    kept.push(panel.maskSel[k])
        selected = kept
        if (kept.length)
            flick.forceActiveFocus()
        if (panel.maskGrowFrom >= 0 && masks.length > panel.maskGrowFrom) {
            panel.maskGrowFrom = -1
            scrollTo(scrollMax)
        } else {
            scrollTo(panel.maskScroll)
        }
    }
    readonly property int count: masks.length
    property bool ready: false          // the sizes are known only once the box is complete
    onCountChanged: if (ready) settle()
    Component.onCompleted: { ready = true; settle() }
    // The backend names a place by the mask that comes after it.
    function before(place) { return place >= 0 && place < masks.length ? masks[place].at : atEnd }

    // Test hook: what the lines show, as JSON.
    function linesJson() {
        var out = []
        for (var i = 0; i < lines.count; ++i) {
            var it = lines.itemAt(i)
            out.push({ name: it.m.name, y: it.y, height: it.height, nameWidth: it.nameWidth })
        }
        return JSON.stringify(out)
    }

    // A dropdown: its text, or only an icon when it has one (the names are in the list and in
    // the tooltip), and an arrow.
    component Choice: Rectangle {
        id: choice
        property string text: ""
        property string icon: ""
        property var choices: []
        property string tip: ""
        signal chosen(string id)
        implicitHeight: 20 * box.u
        radius: 3 * box.u
        color: choiceArea.containsMouse ? Qt.lighter(box.controlColor, 1.25) : box.controlColor
        UICore.Text {
            anchors.left: parent.left
            anchors.right: choiceArrow.left
            anchors.leftMargin: 6 * box.u
            anchors.verticalCenter: parent.verticalCenter
            visible: choice.icon === ""
            text: choice.text
            elide: Text.ElideRight
        }
        IconImage {
            visible: choice.icon !== ""
            x: 5 * box.u
            anchors.verticalCenter: parent.verticalCenter
            source: choice.icon
            sourceSize: Qt.size(16 * box.u, 16 * box.u)
            width: 16 * box.u
            height: 16 * box.u
            color: UICore.Theme.textColor
        }
        Chevron {
            id: choiceArrow
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 16 * box.u
            enabled: false
        }
        MouseArea {
            id: choiceArea
            anchors.fill: parent
            hoverEnabled: true
            onClicked: {
                var entries = []
                for (var i = 0; i < choice.choices.length; ++i)
                    entries.push({ label: choice.choices[i].label, arg: choice.choices[i].id, icon: choice.choices[i].icon })
                box.panel.openListMenu(choice, entries, function(id) { choice.chosen(id) })
            }
        }
        UICore.ToolTip { visible: choiceArea.containsMouse; delay: 700; text: choice.text + "\n" + choice.tip }
    }

    // ---------------------------------------------------------------- title
    RowLayout {
        id: head
        x: 10 * box.u
        width: parent.width - x - 6 * box.u
        height: 26 * box.u
        spacing: 2 * box.u
        Rectangle {
            id: allCheck
            objectName: "maskAll"
            readonly property bool on: !!(box.st && box.st.on)
            implicitWidth: 16 * box.u
            implicitHeight: 16 * box.u
            Layout.leftMargin: 6 * box.u
            Layout.rightMargin: 4 * box.u
            radius: 3 * box.u
            color: on ? UICore.Style.checkbox_checked_background_color : box.controlColor
            border.width: 1
            border.color: allArea.containsMouse ? UICore.Theme.textColor : UICore.Style.checkbox_border_color
            IconImage {
                anchors.centerIn: parent
                visible: allCheck.on
                source: "image://plugin-res/com.leftangle.UICore/Icons/Controls/Checked"
                sourceSize: Qt.size(12 * box.u, 12 * box.u)
                color: "transparent"
            }
            MouseArea {
                id: allArea
                anchors.fill: parent
                hoverEnabled: true
                onClicked: box.backend.toggleMaskOption(box.rowId, "on")
            }
            UICore.ToolTip { visible: allArea.containsMouse; delay: 700; text: "Mask this layer (Enable Mask): all masks on or off" }
        }
        UICore.Text {
            text: "Masks"
            font.bold: true
            color: box.st && box.st.mixed ? UICore.Theme.mainYellowColor : UICore.Theme.textColor
            Layout.fillWidth: true
            CutTip { note: box.st && box.st.mixed ? "The selected layers have different masks: a new mask goes onto all of them,\nany other change onto those that have the same mask in the same place" : "" }
        }
        IconBtn {
            objectName: "maskInvert"
            iconPath: "Modifiers/Invert"
            lit: !!(box.st && box.st.invert)
            tip: "Invert the result of all masks (Invert Mask)"
            onClicked: box.backend.toggleMaskOption(box.rowId, "invert")
        }
        IconBtn {
            id: addBtn
            objectName: "maskAdd"
            iconPath: "Params/Add_Element"
            tip: "Add a mask: a layer, a source of the project or a generator"
            onClicked: {
                box.panel.maskGrowFrom = box.masks.length
                box.panel.openMaskPopup(addBtn, box.rowId)
            }
        }
    }

    // ---------------------------------------------------------------- list
    Rectangle {
        id: list
        objectName: "maskList"
        x: 10 * box.u
        y: head.height
        width: parent.width - x - 8 * box.u
        height: box.boxHeight + 2
        color: box.fieldColor
        radius: 3 * box.u
        border.width: drop.containsDrag ? 2 : 1
        border.color: drop.containsDrag ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
        opacity: box.st && box.st.on === false ? 0.5 : 1

        UICore.Text {
            visible: box.masks.length === 0
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - 12 * box.u)
            elide: Text.ElideRight
            text: "Drag layers or sources here"
            color: UICore.Theme.disabledTextColor
        }

        // The wheel scrolls the lines while there are more than fit; else, and at either end,
        // it is left to the Properties' own list.
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.NoButton
            onWheel: function(wheel) {
                if (wheel.pixelDelta.y !== 0) {         // a touchpad: it gives the way in pixels
                    var to = Math.max(0, Math.min(box.scrollMax, flick.contentY - wheel.pixelDelta.y))
                    if (to === flick.contentY)
                        wheel.accepted = false
                    else
                        box.scrollTo(to)
                } else if (!box.glideBy(-wheel.angleDelta.y / 120 * box.lineHeight)) {
                    wheel.accepted = false
                }
            }
        }

        Flickable {
            id: flick
            objectName: "maskFlick"
            anchors.fill: parent
            anchors.margins: 1
            clip: true
            interactive: false          // the lines are dragged to change their order
            contentWidth: width
            contentHeight: box.masks.length * box.lineHeight
            boundsBehavior: Flickable.StopAtBounds
            // Delete or Backspace removes the selected masks. The keys are claimed first, or a
            // shortcut of Autograph's on the same key would win.
            function ownKey(event) {
                return (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) && box.selected.length > 0
            }
            Keys.onShortcutOverride: function(event) { if (ownKey(event)) event.accepted = true }
            Keys.onPressed: function(event) {
                if (ownKey(event)) {
                    event.accepted = true
                    box.removeSelected()
                }
            }
            onContentYChanged: if (box.panel) box.panel.maskScroll = contentY
            onContentHeightChanged: if (contentY > box.scrollMax) contentY = box.scrollMax
            onHeightChanged: if (contentY > box.scrollMax) contentY = box.scrollMax
            ScrollBar.vertical: ScrollBar {
                id: bar
                policy: box.scrollMax > 0 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            }

            // A drag that starts beside a line's controls, or below the lines, selects the lines
            // it passes; a click there selects one, or none.
            MouseArea {
                id: sweep
                objectName: "maskSweep"
                width: flick.width
                height: Math.max(flick.contentHeight, flick.height)
                preventStealing: true
                property int from: -1
                property var base: []
                property bool swept: false
                function lineAt(y) { return Math.floor(y / box.lineHeight) }
                onPressed: function(mouse) {
                    from = lineAt(mouse.y)
                    base = (mouse.modifiers & Qt.ControlModifier) ? box.selected.slice() : []
                    swept = false
                }
                onPositionChanged: function(mouse) {
                    if (!pressed)
                        return
                    var to = lineAt(mouse.y)
                    if (to !== from)
                        swept = true
                    if (swept)
                        box.keepSel(box.span(Math.min(from, box.masks.length - 1), Math.min(to, box.masks.length - 1), base))
                }
                onReleased: function(mouse) {
                    if (swept)
                        return
                    if (from >= 0 && from < box.masks.length)
                        box.pick(from, !!(mouse.modifiers & Qt.ControlModifier), !!(mouse.modifiers & Qt.ShiftModifier))
                    else
                        box.keepSel([])
                }
            }

            Repeater {
                id: lines
                // counted, and each line looks its data up: a change of state then keeps the lines
                model: box.masks.length
                Item {
                    id: line
                    required property int index
                    readonly property var m: index < box.masks.length ? box.masks[index] : ({})
                    readonly property bool isMask: m.kind === "mask"
                    readonly property alias nameWidth: nameText.width
                    objectName: "maskLine_" + index
                    y: index * box.lineHeight
                    width: flick.width - (box.scrollMax > 0 ? bar.width : 0)
                    height: box.lineHeight
                    readonly property bool picked: box.selected.indexOf(index) >= 0
                    opacity: box.dragged >= 0 && box.group(box.dragged).indexOf(index) >= 0 ? 0.5 : 1

                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: 1
                        radius: 2 * box.u
                        color: line.picked ? Qt.rgba(UICore.Theme.highlightColor.r, UICore.Theme.highlightColor.g, UICore.Theme.highlightColor.b, 0.45)
                               : (nameArea.containsMouse ? Qt.lighter(box.fieldColor, 1.35) : "transparent")
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 5 * box.u
                        anchors.rightMargin: 3 * box.u
                        spacing: 4 * box.u

                        Rectangle {
                            id: check
                            objectName: "maskOn_" + line.index
                            implicitWidth: 16 * box.u
                            implicitHeight: 16 * box.u
                            radius: 3 * box.u
                            color: line.m.on ? UICore.Style.checkbox_checked_background_color : box.controlColor
                            border.width: 1
                            border.color: checkArea.containsMouse ? UICore.Theme.textColor : UICore.Style.checkbox_border_color
                            IconImage {
                                anchors.centerIn: parent
                                visible: !!line.m.on
                                source: "image://plugin-res/com.leftangle.UICore/Icons/Controls/Checked"
                                sourceSize: Qt.size(12 * box.u, 12 * box.u)
                                color: "transparent"
                            }
                            MouseArea {
                                id: checkArea
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: box.backend.setMasks(box.rowId, box.ats(box.group(line.index)), "on", !line.m.on)
                            }
                            UICore.ToolTip { visible: checkArea.containsMouse; delay: 700; text: line.isMask ? "Switch this mask on or off" : "Switch this modifier on or off" }
                        }

                        // a layer: its colour dot; anything else: its icon
                        Rectangle {
                            visible: !!line.m.color
                            implicitWidth: 12 * box.u
                            implicitHeight: 12 * box.u
                            radius: width / 2
                            color: line.m.color ? line.m.color : "transparent"
                            Layout.leftMargin: 2 * box.u
                            Layout.rightMargin: 2 * box.u
                        }
                        IconImage {
                            visible: !line.m.color
                            source: line.m.icon ? line.m.icon : "image://plugin-res/com.leftangle.AppLib/Icons/" + (line.isMask ? "Params/Generators_Button" : "Params/Modifiers_Button")
                            sourceSize: Qt.size(16 * box.u, 16 * box.u)
                            color: line.m.icon ? "transparent" : UICore.Theme.textColor
                            Layout.preferredWidth: 16 * box.u
                            Layout.preferredHeight: 16 * box.u
                        }

                        Item {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumWidth: 30 * box.u
                            UICore.Text {
                                id: nameText
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width
                                elide: Text.ElideRight
                                text: line.m.name ? line.m.name : ""
                                color: line.m.dead ? "#e05555" : (line.m.on ? UICore.Theme.textColor : UICore.Theme.disabledTextColor)
                            }
                            MouseArea {
                                id: nameArea
                                objectName: "maskName_" + line.index
                                anchors.fill: parent
                                hoverEnabled: true
                                preventStealing: true
                                property real pressY: 0
                                property int mods: 0
                                onPressed: function(mouse) { pressY = mouse.y; mods = mouse.modifiers }
                                onPositionChanged: function(mouse) {
                                    if (!pressed || (box.dragged < 0 && Math.abs(mouse.y - pressY) < 5 * box.u))
                                        return
                                    box.dragged = line.index
                                    box.aim(mapToItem(list, mouse.x, mouse.y).y)
                                }
                                onReleased: {
                                    var from = box.dragged, to = box.goal
                                    box.dragged = -1
                                    box.aimEnd()
                                    if (from < 0) {             // a click: select
                                        box.pick(line.index, !!(mods & Qt.ControlModifier), !!(mods & Qt.ShiftModifier))
                                        return
                                    }
                                    var moving = box.group(from)
                                    var lands = to >= 0 ? box.landing(moving, to) : null
                                    if (lands === null)
                                        return
                                    var which = box.ats(moving), goal = box.before(to)
                                    box.keepSel(lands)          // the moved lines stay selected
                                    box.backend.moveMasks(box.rowId, which, goal)
                                }
                                onCanceled: { box.dragged = -1; box.aimEnd() }
                                onDoubleClicked: box.backend.focusSlot(box.rowId, line.m.at < 0 ? "gen" : "mod", 0, Math.max(0, line.m.at))
                                UICore.ToolTip {
                                    visible: nameArea.containsMouse && box.dragged < 0
                                    delay: 700
                                    text: (line.m.name ? line.m.name : "")
                                          + (line.m.dead ? "\nWithout its picture nothing of the masked layer is rendered: remove this mask" : "")
                                          + "\nClick: select (Ctrl, Shift: several). Drag: change the order. Double click: open its settings"
                                }
                            }
                        }

                        IconBtn {
                            objectName: "maskEye_" + line.index
                            visible: line.m.shown === true || line.m.shown === false
                            implicitWidth: 20 * box.u
                            tint: false
                            iconPath: line.m.shown === false ? "Layer/Visibility_OFF" : "Layer/Visibility"
                            tip: "Show or hide the layer itself. It masks either way"
                            onClicked: box.backend.toggleMaskLayer(box.rowId, line.m.at)
                        }
                        IconBtn {
                            objectName: "maskFollow_" + line.index
                            visible: line.isMask
                            implicitWidth: 20 * box.u
                            iconPath: "Params/Transform"
                            lit: !!line.m.follow
                            tip: line.m.follow ? "This mask moves with the layer. Click: it stays where it is in the composition"
                                               : "This mask stays where it is in the composition. Click: it moves with the layer"
                            onClicked: box.backend.setMasks(box.rowId, box.ats(box.group(line.index)), "follow", !line.m.follow)
                        }
                        Choice {
                            objectName: "maskMode_" + line.index
                            visible: line.isMask
                            Layout.preferredWidth: (line.m.modeIcon ? 40 : 76) * box.u
                            icon: line.m.modeIcon ? line.m.modeIcon : ""
                            text: line.m.modeLabel ? line.m.modeLabel : ""
                            choices: box.row && box.row.modes ? box.row.modes : []
                            tip: "How this mask works on the ones above it"
                            onChosen: function(id) { box.backend.setMasks(box.rowId, box.ats(box.group(line.index)), "mode", id) }
                        }
                        Choice {
                            objectName: "maskChannel_" + line.index
                            visible: line.isMask
                            Layout.preferredWidth: (box.narrow ? 58 : 108) * box.u
                            text: line.m.channelLabel ? line.m.channelLabel : ""
                            choices: box.row && box.row.channels ? box.row.channels : []
                            tip: "What of the picture masks: its transparency or its brightness"
                            onChosen: function(id) { box.backend.setMasks(box.rowId, box.ats(box.group(line.index)), "channel", id) }
                        }
                    }
                }
            }

            // where a dragged line, or what is dropped, goes
            Rectangle {
                visible: box.goal >= 0 && box.masks.length > 0
                x: 2 * box.u
                y: Math.max(0, Math.min(flick.contentHeight - height, box.goal * box.lineHeight - height / 2))
                width: flick.width - 2 * x
                height: Math.max(2, Math.round(2 * box.u))
                color: UICore.Theme.highlightColor
            }
        }
    }

    // The grip below the list: drag it down or up for more or fewer lines.
    Rectangle {
        anchors.horizontalCenter: list.horizontalCenter
        y: list.y + list.height + (box.grip - height) / 2
        width: 36 * box.u
        height: Math.max(2, Math.round(2 * box.u))
        radius: height / 2
        color: gripArea.containsMouse || gripArea.pressed ? UICore.Theme.textColor : box.controlColor
    }

    // Takes drops on the whole box, the title included.
    DropArea {
        id: drop
        objectName: "maskDrop"
        anchors.fill: parent
        readonly property string projectKey: "ProjectPanelDragMimeTypeKey"
        function isSources(drag) { return drag.keys.indexOf(projectKey) >= 0 }
        function isLayers(drag) {
            return drag.keys.indexOf("FrontendObjectTreeNodeListMimeTypeKey") >= 0 || drag.keys.indexOf("application/x-ag4d-layers") >= 0
        }
        function track(drag) { box.aim(drag.y - list.y) }
        onEntered: function(drag) {
            drag.accepted = isSources(drag) || isLayers(drag)
            if (drag.accepted)
                track(drag)
        }
        onPositionChanged: function(drag) { track(drag) }
        onExited: box.aimEnd()
        onDropped: function(drag) {
            var at = box.before(box.placeAt(drag.y - list.y - 1 + flick.contentY))
            box.aimEnd()
            box.panel.maskGrowFrom = at === box.atEnd ? box.masks.length : -1
            if (isSources(drag)) {
                drag.accepted = true
                box.backend.dropMaskSource(box.rowId, at, "" + drag.getDataAsString(projectKey))
            } else if (isLayers(drag)) {
                drag.accepted = true
                box.backend.dropMaskLayers(box.rowId, at)
            }
        }
    }

    MouseArea {
        id: gripArea
        objectName: "maskGrip"
        x: list.x
        y: list.y + list.height
        width: list.width
        height: box.grip
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.SizeVerCursor
        property real startY: 0
        property real startH: 0
        onPressed: function(mouse) {
            startY = mapToItem(null, mouse.x, mouse.y).y
            startH = box.boxHeight
        }
        onPositionChanged: function(mouse) {
            if (!pressed)
                return
            var lines = Math.round((startH + mapToItem(null, mouse.x, mouse.y).y - startY) / box.lineHeight)
            box.boxHeight = Math.max(box.minLines, Math.min(box.maxLines, lines)) * box.lineHeight
        }
        onReleased: box.backend.setMaskHeight(box.boxHeight / box.u)
        UICore.ToolTip { visible: gripArea.containsMouse && !gripArea.pressed; delay: 700; text: "Drag: more or fewer lines" }
    }
}
