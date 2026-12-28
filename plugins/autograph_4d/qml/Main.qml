// Attributes panel: a Selection Overview block above a Properties block, separated by a
// draggable divider. Each block can be switched off with the two buttons at the top right.
// Created by init.py with createWithInitialProperties({backend}).
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "attributesPanelRoot"

    required property QtObject backend      // ap_backend.Backend

    // Test hook: lay the content out at this width instead of the panel's (0 = off).
    property real debugWidth: 0
    // Room kept free at the right end of the bottom bar. Replace mode sets it (takeover/Host.qml):
    // the switch between this panel and Autograph's own sits in that corner.
    property real cornerInset: 0

    // Every size below is multiplied by the UI scale set in Autograph's preferences.
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property real contentWidth: debugWidth > 0 ? Math.min(debugWidth, width) : width
    // Width of the names in the Properties. On its own it follows the panel's width; the line
    // between names and values can be dragged (backend.labelSplit, 0 = not dragged), and then
    // leaves the values at least 90 px.
    readonly property real labelWidth: backend.labelSplit > 0
        ? Math.max(60 * u, Math.min(backend.labelSplit * u, contentWidth - (90 + 27 + 60) * u))
        : Math.max(96 * u, Math.min(170 * u, contentWidth * 0.27))
    // where the values start in a row: the keyframe button's column, then the name
    readonly property real valueX: 27 * u + labelWidth
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    readonly property bool hasTarget: backend.targetCount > 0
    // Layer tree: x of the divider between the name column and the tag column.
    readonly property real treeButtonsWidth: (6 + 24 + 3 + 22 + 6) * u
    readonly property real treeSplitX: clampSplit(backend.treeSplit * u)
    // The divider stays at least 70 px from the left and leaves the tag column 30 px.
    function clampSplit(x) {
        return Math.max(70 * u, Math.min(treeArea.width - treeButtonsWidth - 30 * u, x))
    }

    // Colours of the design, derived from Autograph's theme so they follow it.
    readonly property color bodyColor: UICore.Theme.lightBackgroundColor
    readonly property color overviewColor: UICore.Theme.windowBackgroundColor
    readonly property color controlColor: Qt.lighter(bodyColor, 1.45)
    readonly property color fieldColor: Qt.darker(bodyColor, 1.55)
    // Shared with the Outliner and the Sources panel: the band at the bottom with the filter,
    // its buttons and boxes, and a selected row.
    readonly property color barColor: "#181818"
    readonly property color barButtonColor: "#444444"
    readonly property color barFieldColor: "#080808"
    readonly property color barFieldBorderColor: "#2c2c2c"
    readonly property color barMarkColor: "#3b7fd9"
    readonly property color selectColor: "#183952"

    color: UICore.Theme.windowBackgroundColor
    clip: true

    // Polling stops while the panel is hidden behind another tab.
    Binding {
        target: root.backend
        property: "active"
        value: root.visible
    }

    // ---------------------------------------------------------------- popups shared by all rows
    function openEffectPopup(item, rowId, kind, mode) { effectPopup.openFor(item, rowId, kind, mode) }
    // The plus of the mask box: the generator popup with its layer list open. What is chosen is
    // added to the list of masks (the backend's slots know the box by its row).
    function openMaskPopup(item, rowId) {
        effectPopup.openFor(item, rowId, "gen", "add")
        effectPopup.showLayers = effectPopup.layers.length > 0
    }
    // The mask box is made anew with the rows after every change of its list. What it keeps
    // across that: how far its list is scrolled, and the number of masks there were when one
    // was added at the end (-1: none was), so that the new box shows the new mask.
    property real maskScroll: 0
    property int maskGrowFrom: -1
    // ... and which of its lines are selected, for the layer `maskSelOwner`
    property var maskSel: []
    property string maskSelOwner: ""
    // New Parent: the generator popup's layer list on its own
    // The layer list of a New Parent field, and of a link to a layer (`title`: the list's heading
    // for such a link).
    function openParentPopup(item, rowId) { openLinkPopup(item, rowId, "") }
    function openLinkPopup(item, rowId, title) {
        effectPopup.layerTitle = title ? title : "Follow this layer"
        effectPopup.openFor(item, rowId, "gen", "parent")
    }

    // A menu of things to add to a list Param; done(id) gets the chosen entry's arg.
    function openListMenu(item, entries, done) {
        menuPopup.action = function(entry) { done(entry.arg) }
        openMenu(item, entries)
    }

    // Colour picker of a colour row: every change goes to the row's dimensions, and the whole
    // drag is one undo step (beginEdit / endEdit, as for a number field that is dragged).
    function openColorPicker(item, row, vals) {
        colorPicker.rowId = row.id
        colorPicker.dims = row.nd ? row.nd : 3
        colorPicker.openAt(item, vals.length > 0 ? vals[0] : 0, vals.length > 1 ? vals[1] : 0, vals.length > 2 ? vals[2] : 0,
                           vals.length > 3 ? vals[3] : 1, colorPicker.dims > 3)
    }

    ColorPicker {
        id: colorPicker
        objectName: "colorPicker"
        property int rowId: -1
        property int dims: 3
        onBegan: root.backend.beginEdit(rowId)
        onEnded: root.backend.endEdit()
        onEdited: function(r, g, b, a) {
            var v = [r, g, b, a]
            for (var i = 0; i < Math.min(dims, 4); ++i)
                root.backend.setValue(rowId, i, v[i])
        }
    }

    // The presets popup, below the star button.
    function openPresetPopup() {
        presetPopup.rowId = -1
        presetPopup.parent = presetButton
        presetPopup.open()
    }
    // The presets of one generator / modifier shown in place: the star on its row.
    function openRowPresetPopup(item, rowId) {
        presetPopup.rowId = rowId
        presetPopup.parent = item
        presetPopup.open()
    }

    // The small list that switches a value between unified, separated and single dimensions.
    function openDimPopup(item, rowId, mode) {
        dimPopup.parent = item
        dimPopup.rowId = rowId
        dimPopup.mode = mode
        dimPopup.open()
    }

    // The list of a dropdown value, opened below `item`; choosing an entry sets the value of row
    // `row`.
    function openChoicePopup(item, row, current) {
        choicePopup.parent = item
        choicePopup.rowId = row.id
        choicePopup.choices = row.choices ? row.choices : []
        choicePopup.current = current
        choiceKeys.reset(current)
        choicePopup.open()
    }

    EffectPopup {
        id: effectPopup
        backend: root.backend
    }

    // Presets of what the Properties show (a layer, or the generator / modifier opened in the
    // breadcrumb). Plus saves the current settings; the text in the field is the new preset's
    // name and filters the list. Click a preset to apply it.
    UICore.Popup {
        id: presetPopup
        objectName: "presetPopup"
        property var items: []
        property string filter: ""
        // -1: the presets of what the Properties show; else the id of an effect row: the
        // presets of that generator / modifier
        property int rowId: -1
        readonly property var shown: {
            var f = filter.trim().toLowerCase()
            if (f === "")
                return items
            return items.filter(function(e) { return e.name.toLowerCase().indexOf(f) >= 0 })
        }
        function reload() { items = rowId >= 0 ? root.backend.presetsFor(rowId) : root.backend.presets() }
        // What Enter acts on: -1 the plus (save a preset, the default), else that preset of the
        // list. Up / Down move it; typing in the field puts it back on the plus.
        property int cursor: -1
        function step(d) {
            var n = shown.length
            var to = cursor + d
            cursor = to < -1 ? n - 1 : (to >= n ? -1 : to)
            if (cursor >= 0)
                presetList.positionViewAtIndex(cursor, ListView.Contain)
        }
        function use(preset) {
            var rid = rowId
            close()
            if (rid >= 0)
                root.backend.applyPresetTo(rid, preset.id)
            else
                root.backend.applyPreset(preset.id)
        }
        function enterKey() {
            if (cursor >= 0 && cursor < shown.length)
                use(shown[cursor])
            else
                save()
        }
        // Save what the Properties show (or the row's effect) as a preset. The text in the
        // field is its name (empty: a name is made up).
        function save() {
            var used = rowId >= 0 ? root.backend.savePresetFor(rowId, presetName.text) : root.backend.savePreset(presetName.text)
            if (used !== "") {
                presetName.text = ""
                filter = ""
            }
            reload()
        }
        // Header star (a Rectangle, implicitWidth 0): right edges aligned, over the button. A row's
        // star (IconBtn): to the left of the button.
        x: parent ? parent.width - width - (parent.implicitWidth ? parent.width + 4 : 0) : 0
        y: 0
        padding: 0
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onAboutToShow: {
            presetName.text = ""
            filter = ""
            cursor = -1
            reload()
        }
        onOpened: presetName.forceActiveFocus()
        contentItem: Column {
            width: 204 * root.u
            Row {
                width: parent.width
                IconBtn {
                    id: presetAdd
                    objectName: "presetAdd"
                    iconPath: "Panels/Presets/Add_Presets"
                    tip: "Save the current settings as a preset.\nThe text in the field is its name."
                    implicitHeight: presetName.height
                    onClicked: presetPopup.save()
                    // marked while Enter would save a preset
                    Rectangle {
                        objectName: "presetAddMark"
                        anchors.fill: parent
                        anchors.margins: 1
                        visible: presetPopup.cursor < 0
                        color: "transparent"
                        radius: 3 * root.u
                        border.width: 1
                        border.color: UICore.Theme.highlightColor
                    }
                }
                UICore.TextLineInput {
                    id: presetName
                    objectName: "presetName"
                    width: parent.width - presetAdd.width
                    placeholderText: "Search presets…"
                    horizontalAlignment: Text.AlignHCenter
                    background: Rectangle {
                        color: UICore.Theme.textInputSecondaryBackgroundColor
                        border.width: 1
                        border.color: presetName.activeFocus ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
                    }
                    onTextEdited: {
                        presetPopup.filter = text
                        presetPopup.cursor = -1
                    }
                    onAccepted: presetPopup.enterKey()
                    Keys.onShortcutOverride: function(event) { event.accepted = event.key === Qt.Key_Up || event.key === Qt.Key_Down
                                                                                         || event.key === Qt.Key_Return || event.key === Qt.Key_Enter }
                    Keys.onDownPressed: presetPopup.step(1)
                    Keys.onUpPressed: presetPopup.step(-1)
                    UICore.MouseDefocuser.enabled: false
                }
            }
            ListView {
                id: presetList
                width: parent.width
                height: Math.min(count, 10) * 24 * root.u
                clip: true
                model: presetPopup.shown
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: presetList.contentHeight > presetList.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                delegate: Rectangle {
                    id: presetRow
                    required property var modelData
                    required property int index
                    width: presetList.width
                    height: 24 * root.u
                    color: presetHover.hovered || presetPopup.cursor === index ? UICore.Theme.hoverColor : root.fieldColor
                    HoverHandler { id: presetHover }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: presetPopup.use(presetRow.modelData)
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 2 * root.u
                        anchors.rightMargin: 6 * root.u
                        spacing: 6 * root.u
                        // Remove sits on the left, as in the generator / modifier popups.
                        IconBtn {
                            objectName: "presetRemove"
                            iconPath: "Timeline/Remove_Filters"
                            tip: "Remove this preset"
                            onClicked: {
                                root.backend.removePreset(presetRow.modelData.id)
                                presetPopup.reload()
                            }
                        }
                        IconImage {
                            source: presetRow.modelData.icon ? presetRow.modelData.icon : root.appIcons + "Panels/Presets/Apply_Preset"
                            sourceSize: Qt.size(14 * root.u, 14 * root.u)
                            color: "transparent"
                            Layout.preferredWidth: 14 * root.u
                            Layout.preferredHeight: 14 * root.u
                        }
                        UICore.Text {
                            text: presetRow.modelData.name
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }
            }
            UICore.Text {
                visible: presetList.count === 0
                width: parent.width
                topPadding: 5 * root.u
                bottomPadding: 5 * root.u
                horizontalAlignment: Text.AlignHCenter
                text: presetPopup.items.length === 0 ? "No presets yet" : "Enter saves it under this name"
                color: UICore.Theme.disabledTextColor
            }
        }
    }

    UICore.Popup {
        id: dimPopup
        property int rowId: -1
        property int mode: 0
        x: parent ? parent.width - width : 0
        y: parent ? parent.height + 2 : 0
        padding: 4 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: Column {
            Repeater {
                model: [
                    { mode: 0, label: "Unified", icon: "Params/Unified", hint: "One generator / modifier slot for all dimensions" },
                    { mode: 1, label: "Separated", icon: "Params/Separated", hint: "Each dimension animated and driven on its own" },
                    { mode: 2, label: "Single", icon: "Params/Single", hint: "One value used by every dimension" }
                ]
                Rectangle {
                    id: dimEntry
                    required property var modelData
                    width: 150 * root.u
                    height: 24 * root.u
                    color: dimHover.hovered ? UICore.Theme.hoverColor
                                            : (dimPopup.mode === modelData.mode ? UICore.Theme.lightBackgroundColor : "transparent")
                    HoverHandler { id: dimHover }
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 6 * root.u
                        spacing: 8 * root.u
                        Image { source: root.appIcons + dimEntry.modelData.icon; sourceSize: Qt.size(16 * root.u, 16 * root.u) }
                        UICore.Text { text: dimEntry.modelData.label }
                    }
                    UICore.ToolTip { visible: dimHover.hovered; text: dimEntry.modelData.hint; delay: 700 }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            root.backend.setDimensionMode(dimPopup.rowId, dimEntry.modelData.mode)
                            dimPopup.close()
                        }
                    }
                }
            }
        }
    }

    UICore.Popup {
        id: choicePopup
        property int rowId: -1
        property var choices: []
        property string current: ""
        x: 0
        y: parent ? parent.height + 2 : 0
        width: parent ? Math.max(150 * root.u, parent.width) : 150 * root.u
        padding: 4 * root.u
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        function choose(entry) {
            root.backend.setValue(choicePopup.rowId, 0, entry.id)
            choicePopup.close()
        }
        ListKeys {
            id: choiceKeys
            view: choiceList
            entries: choicePopup.choices
            onChosen: function(entry) { choicePopup.choose(entry) }
        }
        contentItem: ListView {
            id: choiceList
            clip: true
            focus: true
            Keys.onShortcutOverride: function(event) { event.accepted = choiceKeys.owns(event) }
            Keys.onPressed: function(event) { choiceKeys.handle(event) }
            implicitHeight: Math.min(320 * root.u, contentHeight)
            model: choicePopup.choices
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: choiceList.contentHeight > choiceList.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Rectangle {
                id: choiceEntry
                required property var modelData
                required property int index
                width: choiceList.width
                height: 22 * root.u
                color: !modelData.sep && (choiceHover.hovered || choiceKeys.cursor === index) ? UICore.Theme.hoverColor
                       : (modelData.id === choicePopup.current && !modelData.sep ? UICore.Theme.lightBackgroundColor : "transparent")
                HoverHandler { id: choiceHover }
                UICore.Text {
                    anchors.verticalCenter: parent.verticalCenter
                    x: (choiceEntry.modelData.sep ? 4 : 12) * root.u
                    width: parent.width - x - 10 * root.u
                    text: choiceEntry.modelData.label
                    elide: Text.ElideRight
                    font.bold: !!choiceEntry.modelData.sep
                    color: choiceEntry.modelData.sep ? UICore.Theme.disabledTextColor : UICore.Theme.textColor
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: !choiceEntry.modelData.sep
                    onClicked: choicePopup.choose(choiceEntry.modelData)
                }
            }
        }
    }

    UICore.Popup {
        id: filterTypePopup
        x: parent ? Math.min(0, parent.width - width) : 0
        y: parent ? -height - 2 : 0
        padding: 4 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: Column {
            Repeater {
                model: [ { id: "all", label: "All properties" },
                         { id: "animated", label: "Animated (has keyframes)" },
                         { id: "driven", label: "Driven (generator or modifier)" } ]
                Rectangle {
                    id: ftEntry
                    required property var modelData
                    width: 210 * root.u
                    height: 24 * root.u
                    color: ftHover.hovered ? UICore.Theme.hoverColor
                                           : (root.backend.filterType === modelData.id ? UICore.Theme.lightBackgroundColor : "transparent")
                    HoverHandler { id: ftHover }
                    UICore.Text { anchors.verticalCenter: parent.verticalCenter; x: 8 * root.u; text: ftEntry.modelData.label }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            root.backend.filterType = ftEntry.modelData.id
                            filterTypePopup.close()
                        }
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- tags: rectangle selection
    // Started by a press on a tag or on an empty spot of the layer tree (TreeRow, treeEmpty).
    // The rectangle is kept in treeArea's coordinates.
    property bool tagMarquee: false
    property bool tagMarqueeCtrl: false
    property real tmx0: 0
    property real tmy0: 0
    property real tmx1: 0
    property real tmy1: 0

    // A press on a keyframe button switches it; dragging on from there gives the keyframe button
    // of every value the mouse passes the same state (rows skipped by a fast move too).
    property int keyPaintIndex: -1
    property real keyPaintWx: 0
    property real keyPaintWy: 0
    // Index in rowList of the delegate that shows row rid (created delegates only), -1 if none.
    function keyRowIndex(rid) {
        for (var i = 0; i < rowList.count; i++) {
            var it = rowList.itemAtIndex(i)
            if (it && it.row && it.row.id === rid)
                return i
        }
        return -1
    }
    function keyPaintBegin(rid) {
        keyScroller.y = rowList.height / 2      // mid-list: no scrolling until the mouse moves
        keyPaintIndex = keyRowIndex(rid)
        root.backend.keyPaintBegin(rid)
    }
    function keyPaintMove(wx, wy) {
        if (keyPaintIndex < 0)
            return
        keyPaintWx = wx
        keyPaintWy = wy
        var p = rowList.mapFromItem(null, wx, wy)
        keyScroller.y = p.y
        var at = rowList.indexAt(rowList.contentX + 2, rowList.contentY + Math.max(0, Math.min(rowList.height - 1, p.y)))
        if (at < 0 || at === keyPaintIndex)
            return
        // by index: rows skipped by a fast move, or scrolled past, are taken too
        root.backend.keyPaintRange(keyPaintIndex + (at > keyPaintIndex ? 1 : -1), at)
        keyPaintIndex = at
    }
    function keyPaintEnd() {
        keyPaintIndex = -1
        root.backend.keyPaintEnd()
    }
    // The Properties scroll while keyframe buttons are dragged over at the upper or lower edge.
    AutoScroll {
        id: keyScroller
        list: rowList
        active: root.keyPaintIndex >= 0
        onScrolled: root.keyPaintMove(root.keyPaintWx, root.keyPaintWy)
    }

    // A tag being dragged (TreeRow): the tree scrolls while the mouse is at its upper or lower
    // edge, and after each step the tag works out anew which row is under the mouse (`again`).
    property bool tagDragOn: false
    property var tagDragAgain: null
    function tagDragMove(wx, wy, again) {
        tagDragAgain = again
        tagScroller.y = treeList.mapFromItem(null, wx, wy).y
        tagDragOn = true
    }
    function tagDragEnd() {
        tagDragOn = false
        tagDragAgain = null
    }
    AutoScroll {
        id: tagScroller
        list: treeList
        active: root.tagDragOn
        onScrolled: if (root.tagDragAgain) root.tagDragAgain()
    }

    // A press in the layer tree that may become a selection rectangle over tags. The corner is kept
    // in the tree area's coordinates, since the rows scroll.
    function tagMarqueeBegin(item, x, y, ctrl) {
        var q = item.mapToItem(treeArea, x, y)
        tmx0 = q.x; tmy0 = q.y; tmx1 = q.x; tmy1 = q.y
        tagMarqueeCtrl = ctrl
        tagMarquee = false
        treeList.forceActiveFocus()
    }

    // The mouse moved with the button down. After a few pixels it is a rectangle: every row is
    // asked which of its tags the rectangle covers, and the backend selects those.
    function tagMarqueeMove(item, x, y) {
        var q = item.mapToItem(treeArea, x, y)
        tmx1 = q.x; tmy1 = q.y
        if (!tagMarquee && (Math.abs(tmx1 - tmx0) > 4 * u || Math.abs(tmy1 - tmy0) > 4 * u))
            tagMarquee = true
        if (!tagMarquee)
            return
        var x0 = Math.min(tmx0, tmx1), x1 = Math.max(tmx0, tmx1)
        var y0 = Math.min(tmy0, tmy1), y1 = Math.max(tmy0, tmy1)
        var picks = []
        for (var i = 0; i < treeList.count; ++i) {
            var it = treeList.itemAtIndex(i)
            if (it && it.picksIn)
                picks = picks.concat(it.picksIn(treeArea, x0, y0, x1, y1))
        }
        backend.marqueeTags(picks, tagMarqueeCtrl)
    }

    // true when a rectangle was drawn (the press was not a click)
    function tagMarqueeEnd() {
        var was = tagMarquee
        tagMarquee = false
        if (was)
            backend.marqueeTagsEnd()
        return was
    }

    // The shared list popup: value, tab and shape menus, and the parameter type list.
    // entries: [{label, arg, sep?, enabled?}]; menuPopup.action(entry) runs the choice.
    function openMenu(item, entries, px, py) {
        menuPopup.parent = item
        menuPopup.entries = entries
        menuPopup.atMouse = px !== undefined
        menuPopup.px = px !== undefined ? px : 0
        menuPopup.py = py !== undefined ? py : 0
        menuKeys.reset()
        menuPopup.open()
    }

    // Values are selected by clicking their name (Ctrl adds). Delete removes the selected
    // custom parameters.
    property var selRows: []
    // the backend knows them too: the Presets panel applies a generator / modifier preset to
    // the selected values and draws the presets that do not fit them darker
    onSelRowsChanged: if (root.backend) root.backend.setSelectedRows(selRows)

    // Select a value or group by a click on its name (Ctrl adds; a click on the only selected row
    // deselects it).
    function selectRow(id, additive) {
        var list = additive ? selRows.slice() : []
        var at = list.indexOf(id)
        if (at >= 0)
            list.splice(at, 1)
        else
            list.push(id)
        if (!additive && selRows.length === 1 && selRows[0] === id)
            list = []
        selRows = list
        rowList.forceActiveFocus()
    }

    // Arrow keys in the Properties, as in the Inspector: Up / Down select the value above / below
    // the one selected last (Shift keeps the others selected), Right unfolds a value or group
    // (then goes to its first row), Left folds it (then goes to the row it hangs below).
    function rowArrow(key) {
        return key === Qt.Key_Up || key === Qt.Key_Down || ((key === Qt.Key_Left || key === Qt.Key_Right) && selRows.length > 0)
    }
    function rowKey(key, shift) {
        var from = selRows.length > 0 ? selRows[selRows.length - 1] : -1
        var what = key === Qt.Key_Up ? "up" : (key === Qt.Key_Down ? "down" : (key === Qt.Key_Left ? "left" : "right"))
        var to = backend.rowStep(from, what)
        if (to < 0 || to === from)
            return
        var list = shift && (what === "up" || what === "down") ? selRows.slice() : []
        var at = list.indexOf(to)
        if (at >= 0)
            list.splice(at, 1)
        list.push(to)
        selRows = list
        var index = backend.rowIndex(to)
        if (index >= 0)
            rowList.positionViewAtIndex(index, ListView.Contain)
    }

    // Right-click menu of a value: what the Inspector's own menu offers, as far as the API goes.
    function openValueMenu(item, row, px, py) {
        var entries = root.backend.valueMenu(row.id)
        if (!entries || entries.length === 0)
            return
        menuPopup.action = function(entry) {
            if (entry.arg === "rename")
                openRename(item, row.label, function(text) { root.backend.renameParam(row.id, text) })
            else
                root.backend.menuAction(row.id, entry.arg)
        }
        openMenu(item, entries, px, py)
    }

    // ---- shapes (a Shapes generator's folders, shapes, fills, strokes)
    // The plus of a folder of shapes: Autograph's own add menu when the Inspector shows the
    // layer (ShapeMenu.qml), else what a script can make. `row` is the row's static data.
    ShapeMenu {
        id: shapeMenu
        objectName: "shapeMenu"
        docks: root.backend ? root.backend.nativeDocks : []
        host: root.backend ? root.backend.nativeHost : null
    }
    function shapeMenuEntries(row) {
        var owner = row.shapeOwner ? row.shapeOwner : root.backend.targetUnique
        // always the menu of the generator's top list (the only one that can be reached); what
        // it adds is moved into the folder of `row` afterwards
        var path = row.shapePath ? row.shapePath : []
        var at = path.indexOf("content")
        var list = at >= 0 ? shapeMenu.read(owner, path.slice(0, at + 1), root.backend.layersCompUnique()) : []
        if (list.length === 0)
            list = root.backend.shapeAddChoices(row.id)
        return list
    }
    // Run an add-menu entry. A native one runs between beginShapeAdd / endShapeAdd so the backend
    // can move the new entry into row's folder; any other is made by the backend.
    function shapeMenuRun(row, entry) {
        if (entry.native) {
            root.backend.beginShapeAdd(row.id)
            shapeMenu.trigger(entry.arg)
            root.backend.endShapeAdd(row.id)
        } else {
            root.backend.addShape(row.id, entry.arg)
        }
    }
    function openShapeMenu(item, row) {
        var list = shapeMenuEntries(row)
        if (list.length === 0)
            return
        menuPopup.action = function(entry) { root.shapeMenuRun(row, entry) }
        openMenu(item, list)
    }
    // Test hooks: the add menu of a folder as JSON, and running one of its entries by label.
    function shapeMenuJson(rowId) {
        return JSON.stringify({ entries: shapeMenuEntries(root.backend.shapeInfo(rowId)), problem: shapeMenu.problem })
    }
    function shapeMenuPick(rowId, label) {
        var row = root.backend.shapeInfo(rowId)
        var list = shapeMenuEntries(row)
        for (var i = 0; i < list.length; ++i) {
            if (!list[i].sep && list[i].label === label) {
                shapeMenuRun(row, list[i])
                return true
            }
        }
        return false
    }
    // Right click on a shape's name in the layer tree.
    function openShapeRowMenu(item, row) {
        var list = [ { label: "Show in the Properties", arg: "show" } ]
        if (row.canRemoveShape)
            list.push({ label: "Remove", arg: "remove" })
        menuPopup.action = function(entry) {
            if (entry.arg === "remove")
                root.backend.removeShape(row.id)
            else
                root.revealShape(row.id)
        }
        openMenu(item, list)
    }
    // Show a shape entry in the Properties and scroll to it.
    function revealShape(rowId) {
        var i = root.backend.revealShape(rowId)
        if (i >= 0)
            rowList.positionViewAtIndex(i, ListView.Contain)
    }

    // The list of parameter types that can be added to a custom tab.
    function openAddParamPopup(item, tabId) {
        var list = []
        var types = root.backend.paramTypes
        for (var i = 0; i < types.length; ++i)
            list.push({ label: types[i].label, arg: types[i].id })
        menuPopup.action = function(entry) { root.backend.addParam(tabId, entry.arg) }
        openMenu(item, list)
    }

    // The right-click menu of a custom tab: rename, remove.
    function openTabMenu(item, tab) {
        menuPopup.action = function(entry) {
            if (entry.arg === "rename")
                openRename(item, tab.label, function(text) { root.backend.renameTab(tab.id, text) })
            else
                root.backend.removeTab(tab.id)
        }
        openMenu(item, [ { label: "Rename tab\u2026", arg: "rename" }, { label: "Remove tab", arg: "remove" } ])
    }

    // A small text field below `item`; `done(text)` is called when Enter is pressed.
    function openRename(item, text, done) {
        renamePopup.parent = item
        renamePopup.done = done
        renameInput.text = text
        renamePopup.open()
        renameInput.forceActiveFocus()
        renameInput.selectAll()
    }

    UICore.Popup {
        id: menuPopup
        objectName: "valueMenuPopup"
        property var entries: []
        property var action: null
        property bool atMouse: false
        property real px: 0
        property real py: 0
        x: atMouse ? px : 0
        y: atMouse ? py : (parent ? parent.height + 2 : 0)
        padding: 4 * root.u
        modal: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        // An entry was chosen, by a click or with Enter.
        function choose(entry) {
            var fn = menuPopup.action
            menuPopup.close()
            if (fn)
                fn(entry)
        }
        ListKeys {
            id: menuKeys
            view: menuList
            entries: menuPopup.entries
            onChosen: function(entry) { menuPopup.choose(entry) }
        }
        contentItem: ListView {
            id: menuList
            clip: true
            focus: true
            Keys.onShortcutOverride: function(event) { event.accepted = menuKeys.owns(event) }
            Keys.onPressed: function(event) { menuKeys.handle(event) }
            implicitWidth: 170 * root.u
            implicitHeight: Math.min(420 * root.u, contentHeight)
            model: menuPopup.entries
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: menuList.contentHeight > menuList.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Rectangle {
                id: menuEntry
                required property var modelData
                required property int index
                readonly property bool isSep: !!modelData.sep
                readonly property bool usable: !isSep && modelData.enabled !== false
                width: menuList.width
                height: (isSep ? 7 : 22) * root.u
                color: usable && (menuHover.hovered || menuKeys.cursor === index) ? UICore.Theme.hoverColor : "transparent"
                HoverHandler { id: menuHover; onHoveredChanged: if (hovered && menuEntry.usable) menuKeys.cursor = menuEntry.index }
                Rectangle {
                    visible: menuEntry.isSep
                    anchors.verticalCenter: parent.verticalCenter
                    x: 4 * root.u
                    width: parent.width - 2 * x
                    height: 1
                    color: UICore.Theme.outlineColor
                }
                UICore.Text {
                    visible: !menuEntry.isSep
                    anchors.verticalCenter: parent.verticalCenter
                    x: 8 * root.u
                    width: parent.width - 2 * x
                    text: menuEntry.modelData.label
                    elide: Text.ElideRight
                    color: menuEntry.usable ? UICore.Theme.textColor : UICore.Theme.disabledTextColor
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: menuEntry.usable
                    onClicked: menuPopup.choose(menuEntry.modelData)
                }
            }
        }
    }

    UICore.Popup {
        id: renamePopup
        property var done: null
        x: 0
        y: parent ? parent.height + 2 : 0
        padding: 6 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: UICore.TextLineInput {
            id: renameInput
            implicitWidth: 180 * root.u
            onAccepted: {
                var fn = renamePopup.done
                var text = renameInput.text
                renamePopup.close()
                if (fn && text.trim() !== "")
                    fn(text)
            }
            UICore.MouseDefocuser.enabled: false
        }
    }

    // ---------------------------------------------------------------- reusable pieces

    // The two switches that show or hide the blocks. They live in the first visible header.
    component SectionToggles: RowLayout {
        spacing: 2 * root.u
        UICore.CheckToolButton {
            objectName: "toggleOverview"
            implicitWidth: 24 * root.u; implicitHeight: 22 * root.u
            icon.source: root.appIcons + "Viewer/Panel_Overview"
            icon.width: 16 * root.u; icon.height: 16 * root.u
            checked: root.backend.showOverview
            onClicked: root.backend.showOverview = !root.backend.showOverview
            UICore.ToolTip { visible: parent.hovered; text: "Show or hide the Selection Overview"; delay: 700 }
        }
        UICore.CheckToolButton {
            objectName: "toggleProperties"
            implicitWidth: 24 * root.u; implicitHeight: 22 * root.u
            icon.source: root.appIcons + "Viewer/Settings_Toolbar"
            icon.width: 16 * root.u; icon.height: 16 * root.u
            checked: root.backend.showProperties
            onClicked: root.backend.showProperties = !root.backend.showProperties
            UICore.ToolTip { visible: parent.hovered; text: "Show or hide the Properties"; delay: 700 }
        }
    }

    // Header of a block: icon, title, optional arrows that step through the selection, optional
    // section switches.
    component BlockHeader: Rectangle {
        id: bh
        property string title: ""
        property string iconUrl: ""
        property bool showToggles: false
        property bool showArrows: false
        Layout.fillWidth: true
        Layout.preferredHeight: 28 * root.u
        gradient: Gradient {
            GradientStop { position: 0.0; color: UICore.Style.properties_header_gradient_top }
            GradientStop { position: 1.0; color: UICore.Style.properties_header_gradient_bottom }
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8 * root.u
            anchors.rightMargin: 4 * root.u
            spacing: 8 * root.u
            IconImage { source: bh.iconUrl; sourceSize: Qt.size(16 * root.u, 16 * root.u); color: UICore.Theme.textColor
                        Layout.preferredWidth: 16 * root.u; Layout.preferredHeight: 16 * root.u }
            UICore.Text { text: bh.title; font: UICore.Theme.panelTitleFont }
            Item { Layout.fillWidth: true }
            // Step through the selected items: which one the Properties show.
            IconBtn {
                visible: bh.showArrows
                enabled: root.backend.targetCount > 1
                iconPath: "PropertiesWindow/Back"
                tip: "Show the previous selected item's properties"
                onClicked: root.backend.stepPrimary(-1)
            }
            IconBtn {
                visible: bh.showArrows
                enabled: root.backend.targetCount > 1
                iconPath: "PropertiesWindow/Forward"
                tip: "Show the next selected item's properties"
                onClicked: root.backend.stepPrimary(1)
            }
            SectionToggles { visible: bh.showToggles }
        }
    }

    Item {
        id: content
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        width: root.contentWidth

        readonly property bool both: root.backend.showOverview && root.backend.showProperties
        readonly property real overviewHeight: !root.backend.showOverview ? 0
            : (!both ? height : Math.max(56 * root.u, Math.min(height - 120 * root.u, height * root.backend.overviewRatio)))

        // ------------------------------------------------------------ Selection Overview
        Rectangle {
            objectName: "overviewBlock"
            visible: root.backend.showOverview
            width: parent.width
            height: content.overviewHeight
            color: root.overviewColor
            clip: true

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                BlockHeader {
                    title: "Selection Overview"
                    iconUrl: root.appIcons + "Viewer/Panel_Overview"
                    showToggles: true
                    showArrows: true
                }

                // Chips: one per selected item, in timeline order. Click switches the item on or
                // off in the tree below. At most two rows; more scroll.
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(chips.implicitHeight + 8 * root.u, 58 * root.u)
                    visible: root.hasTarget
                    clip: true
                    Flickable {
                        anchors.fill: parent
                        anchors.margins: 4 * root.u
                        contentHeight: chips.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar { }
                        Flow {
                            id: chips
                            width: parent.width
                            spacing: 3 * root.u
                            Repeater {
                                model: root.backend.overview
                                Rectangle {
                                    id: chip
                                    required property var modelData
                                    objectName: "chip_" + modelData.index
                                    width: chipRow.implicitWidth + 12 * root.u
                                    height: 22 * root.u
                                    radius: 3 * root.u
                                    color: modelData.shown ? UICore.Theme.highlightColor : root.controlColor
                                    border.width: modelData.primary ? 1 : 0
                                    border.color: UICore.Theme.textColor
                                    Row {
                                        id: chipRow
                                        anchors.centerIn: parent
                                        spacing: 5 * root.u
                                        Rectangle {
                                            width: 8 * root.u; height: 8 * root.u; radius: 4 * root.u
                                            anchors.verticalCenter: parent.verticalCenter
                                            color: chip.modelData.color
                                        }
                                        UICore.Text {
                                            text: chip.modelData.number !== "" ? chip.modelData.number : chip.modelData.name
                                            opacity: chip.modelData.shown ? 1 : 0.6
                                        }
                                    }
                                    UICore.ToolTip {
                                        visible: chipHover.hovered
                                        text: chip.modelData.name + "\nClick: show or hide in the overview"
                                        delay: 500
                                    }
                                    HoverHandler { id: chipHover }
                                    MouseArea { anchors.fill: parent; onClicked: root.backend.toggleTreeShown(chip.modelData.index) }
                                }
                            }
                        }
                    }
                }

                // The layer tree: names | tags | FX and add-modifier buttons. The first divider
                // can be dragged.
                Item {
                    id: treeArea
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: root.hasTarget
                    clip: true

                    UICore.DesktopListView {
                        id: treeList
                        objectName: "treeList"
                        anchors.fill: parent
                        bottomMargin: 0
                        model: root.backend.treeModel
                        reuseItems: false
                        cacheBuffer: root.tagDragOn ? 200000 : 300      // the dragged tag's row stays alive while the drag scrolls
                        delegate: TreeRow {
                            backend: root.backend
                            panel: root
                        }
                        // Delete removes the selected tags (modifiers). The key is claimed
                        // before Autograph's own shortcut, which would remove the layer.
                        Keys.onShortcutOverride: function(event) {
                            event.accepted = (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace)
                                             && root.backend.tagSelCount > 0
                        }
                        Keys.onPressed: function(event) {
                            if ((event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) && root.backend.tagSelCount > 0) {
                                root.backend.removeSelectedTags()
                                event.accepted = true
                            }
                        }
                    }
                    // Below the rows: a click clears the tag selection, a drag draws a rectangle.
                    MouseArea {
                        id: treeEmpty
                        objectName: "treeEmpty"
                        y: Math.max(0, Math.min(treeArea.height, treeList.contentHeight - treeList.contentY))
                        width: parent.width
                        height: Math.max(0, treeArea.height - y)
                        preventStealing: true
                        onPressed: function(mouse) {
                            root.tagMarqueeBegin(treeEmpty, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
                        }
                        onPositionChanged: function(mouse) { if (pressed) root.tagMarqueeMove(treeEmpty, mouse.x, mouse.y) }
                        onReleased: function(mouse) {
                            if (!root.tagMarqueeEnd() && !(mouse.modifiers & Qt.ControlModifier))
                                root.backend.clearTagSelection()
                        }
                        onCanceled: root.tagMarqueeEnd()
                    }
                    Rectangle {
                        objectName: "tagMarquee"
                        visible: root.tagMarquee
                        x: Math.min(root.tmx0, root.tmx1)
                        y: Math.max(0, Math.min(root.tmy0, root.tmy1))
                        width: Math.abs(root.tmx1 - root.tmx0)
                        height: Math.max(0, Math.min(treeArea.height, Math.max(root.tmy0, root.tmy1)) - y)
                        color: Qt.rgba(0.23, 0.5, 0.85, 0.18)
                        border.width: 1
                        border.color: root.barMarkColor
                        z: 3
                    }
                    Rectangle {
                        id: treeDivider
                        objectName: "treeDivider"
                        x: Math.round(root.treeSplitX)
                        width: Math.max(1, Math.round(root.u))
                        height: Math.min(parent.height, treeList.contentHeight)
                        // Only the handle: the line itself is drawn by the rows below the layer
                        // strips (TreeRow), so that it does not cross them.
                        color: treeDividerArea.containsMouse || treeDividerArea.pressed ? UICore.Theme.highlightColor : "transparent"
                        MouseArea {
                            id: treeDividerArea
                            anchors.fill: parent
                            anchors.leftMargin: -3 * root.u
                            anchors.rightMargin: -3 * root.u
                            hoverEnabled: true
                            cursorShape: Qt.SplitHCursor
                            preventStealing: true
                            onPositionChanged: function(mouse) {
                                if (!pressed)
                                    return
                                var p = mapToItem(treeArea, mouse.x, mouse.y)
                                root.backend.treeSplit = root.clampSplit(p.x) / root.u
                            }
                            onDoubleClicked: root.backend.treeSplit = 170
                        }
                    }
                    Rectangle {
                        x: Math.round(treeArea.width - treeList.rightMargin - root.treeButtonsWidth)
                        width: Math.max(1, Math.round(root.u))
                        height: treeDivider.height
                        color: Qt.rgba(1, 1, 1, 0.08)
                    }
                }

                UICore.Text {
                    visible: !root.hasTarget
                    text: "Select layers in the timeline, or an item in the Project panel."
                    color: UICore.Theme.disabledTextColor
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.margins: 10 * root.u
                }
                Item { visible: !root.hasTarget; Layout.fillHeight: true }
            }
        }

        // ------------------------------------------------------------ divider
        Rectangle {
            id: divider
            objectName: "divider"
            visible: content.both
            y: content.overviewHeight
            width: parent.width
            height: content.both ? Math.round(5 * root.u) : 0
            color: dividerArea.containsMouse || dividerArea.pressed ? UICore.Theme.highlightColor
                                                                   : UICore.Style.properties_splitter_handle_color
            MouseArea {
                id: dividerArea
                anchors.fill: parent
                anchors.topMargin: -2 * root.u
                anchors.bottomMargin: -2 * root.u
                hoverEnabled: true
                cursorShape: Qt.SplitVCursor
                preventStealing: true
                onPositionChanged: function(mouse) {
                    if (!pressed || content.height <= 0)
                        return
                    var p = mapToItem(content, mouse.x, mouse.y)
                    root.backend.overviewRatio = p.y / content.height
                }
                onDoubleClicked: root.backend.overviewRatio = 0.3
            }
        }

        // ------------------------------------------------------------ Properties
        Rectangle {
            objectName: "propertiesBlock"
            visible: root.backend.showProperties
            y: content.overviewHeight + divider.height
            width: parent.width
            height: parent.height - y
            color: root.bodyColor
            clip: true

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                BlockHeader {
                    title: "Properties"
                    iconUrl: root.appIcons + "Viewer/Settings_Toolbar"
                    showToggles: !root.backend.showOverview
                }

                // What is shown: icon, name, kind, and how many items are selected
                RowLayout {
                    visible: root.hasTarget
                    Layout.fillWidth: true
                    Layout.leftMargin: 10 * root.u
                    Layout.rightMargin: 10 * root.u
                    Layout.topMargin: 8 * root.u
                    spacing: 8 * root.u
                    IconImage {
                        source: root.backend.targetIcon !== "" ? root.backend.targetIcon : root.appIcons + "Empty_Icon"
                        sourceSize: Qt.size(18 * root.u, 18 * root.u)
                        color: "transparent"
                        Layout.preferredWidth: 18 * root.u
                        Layout.preferredHeight: 18 * root.u
                    }
                    // Breadcrumb: "Layer > Blur". Every part but the last goes back to that level.
                    Repeater {
                        model: root.backend.crumbs
                        RowLayout {
                            id: crumb
                            required property var modelData
                            required property int index
                            readonly property bool last: index === root.backend.crumbs.length - 1
                            spacing: 8 * root.u
                            Layout.fillWidth: false
                            Layout.maximumWidth: last ? -1 : 130 * root.u
                            UICore.Text {
                                visible: crumb.index > 0
                                text: "\u203A"
                                font: UICore.Theme.panelTitleFont
                                color: UICore.Theme.disabledTextColor
                            }
                            UICore.Text {
                                objectName: crumb.last ? "targetName" : "crumb_" + crumb.index
                                text: crumb.modelData.label
                                font: UICore.Theme.panelTitleFont
                                elide: Text.ElideRight
                                color: crumb.last ? UICore.Theme.textColor
                                                  : (crumbArea.containsMouse ? UICore.Theme.textColor : UICore.Theme.disabledTextColor)
                                Layout.fillWidth: true
                                Layout.maximumWidth: implicitWidth
                                MouseArea {
                                    id: crumbArea
                                    anchors.fill: parent
                                    enabled: !crumb.last
                                    hoverEnabled: true
                                    cursorShape: crumb.last ? Qt.ArrowCursor : Qt.PointingHandCursor
                                    onClicked: root.backend.focusLevel(crumb.index)
                                }
                            }
                        }
                    }
                    UICore.Text {
                        objectName: "targetKind"
                        text: root.backend.targetKind
                        color: UICore.Theme.disabledTextColor
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    IconBtn {
                        objectName: "focusUp"
                        visible: root.backend.focused
                        iconPath: "PropertiesWindow/Up"
                        tip: "Go up one level"
                        onClicked: root.backend.focusUp()
                    }
                    UICore.Text {
                        objectName: "targetCount"
                        // several layers, or several selected modifiers of the same kind
                        readonly property int n: root.backend.focused ? root.backend.focusCount : root.backend.targetCount
                        visible: n > 1
                        text: "(" + n + " selected)"
                        color: UICore.Theme.disabledTextColor
                    }
                    // Presets of this layer / generator / modifier
                    Rectangle {
                        id: presetButton
                        objectName: "presetButton"
                        visible: root.backend.canPreset
                        Layout.preferredWidth: 24 * root.u
                        Layout.preferredHeight: 24 * root.u
                        color: presetPopup.opened ? Qt.darker(UICore.Theme.highlightColor, 1.5)
                                                  : (presetArea.containsMouse ? Qt.lighter(root.controlColor, 1.25) : root.controlColor)
                        IconImage {
                            anchors.centerIn: parent
                            source: Qt.resolvedUrl("icons/ap_star.svg")
                            sourceSize: Qt.size(16 * root.u, 16 * root.u)
                            color: UICore.Theme.textColor
                        }
                        MouseArea {
                            id: presetArea
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: root.openPresetPopup()
                        }
                        UICore.ToolTip {
                            visible: presetArea.containsMouse && !presetPopup.opened
                            text: "Presets"
                            delay: 700
                        }
                    }
                }

                // Tabs. A press shows one; Ctrl or Shift adds or removes one (as in Cinema 4D);
                // dragging on from there takes the tabs up to the mouse along. The mouse is
                // handled by one area over the bar (tabArea), so a drag does not depend on
                // the tab it started on.
                Item {
                    visible: root.hasTarget
                    Layout.fillWidth: true
                    Layout.leftMargin: 10 * root.u
                    Layout.rightMargin: 10 * root.u
                    Layout.topMargin: 8 * root.u
                    Layout.bottomMargin: 4 * root.u
                    implicitHeight: tabFlow.height
                Flow {
                    id: tabFlow
                    width: parent.width
                    spacing: 2 * root.u
                    Repeater {
                        // counted, and each tab looks its data up: a change of the choice then
                        // keeps the tabs instead of making them anew under the mouse
                        model: root.backend.tabs.length
                        Rectangle {
                            id: tab
                            required property int index
                            readonly property var modelData: root.backend.tabs[index] ? root.backend.tabs[index] : ({ id: "", label: "", active: false })
                            objectName: "tab_" + modelData.id
                            width: tabText.implicitWidth + 20 * root.u
                            height: 20 * root.u
                            color: modelData.active ? (tabHover.hovered ? Qt.lighter(UICore.Theme.highlightColor, 1.15) : UICore.Theme.highlightColor)
                                                    : (tabHover.hovered ? Qt.lighter(root.controlColor, 1.25) : root.controlColor)
                            HoverHandler { id: tabHover }
                            UICore.Text {
                                id: tabText
                                anchors.centerIn: parent
                                text: tab.modelData.label
                                color: tab.modelData.active ? "white" : UICore.Theme.textColor
                            }
                        }
                    }
                    // Compositions take custom tabs, as in the Inspector.
                    Rectangle {
                        objectName: "addTabButton"
                        visible: root.backend.canCustomize
                        width: 22 * root.u
                        height: 20 * root.u
                        color: addTabHover.hovered ? Qt.lighter(root.controlColor, 1.25) : root.controlColor
                        HoverHandler { id: addTabHover }
                        IconImage {
                            anchors.centerIn: parent
                            source: root.appIcons + "Params/Add_Element"
                            sourceSize: Qt.size(14 * root.u, 14 * root.u)
                            color: UICore.Theme.textColor
                        }
                        UICore.ToolTip { visible: addTabHover.hovered; text: "Add a tab\nRight-click a custom tab to rename or remove it"; delay: 700 }
                        MouseArea { anchors.fill: parent; onClicked: root.backend.addTab() }
                    }
                }
                MouseArea {
                    id: tabArea
                    objectName: "tabArea"
                    anchors.fill: tabFlow
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    preventStealing: true
                    property var base: []
                    property string start: ""
                    property bool plain: true
                    property bool add: true
                    property bool painting: false
                    function tabAt(x, y) {
                        var it = tabFlow.childAt(x, y)
                        return it && it.modelData && it.modelData.id !== undefined ? it : null
                    }
                    function activeIds() {
                        var a = [], t = root.backend.tabs
                        for (var i = 0; i < t.length; i++)
                            if (t[i].active)
                                a.push(t[i].id)
                        return a
                    }
                    // Show the tabs from the pressed one to id. A plain drag shows just that
                    // range; with Ctrl / Shift the range is added to (or taken from) the tabs
                    // shown at the press.
                    function paintTo(id) {
                        var t = root.backend.tabs, ids = []
                        for (var i = 0; i < t.length; i++)
                            ids.push(t[i].id)
                        var a = ids.indexOf(start), b = ids.indexOf(id)
                        if (a < 0 || b < 0)
                            return
                        var range = ids.slice(Math.min(a, b), Math.max(a, b) + 1), out = []
                        for (var k = 0; k < ids.length; k++) {
                            var inRange = range.indexOf(ids[k]) >= 0, was = base.indexOf(ids[k]) >= 0
                            if (plain ? inRange : (inRange ? add : was))
                                out.push(ids[k])
                        }
                        root.backend.setTabs(out.length ? out : [start])
                    }
                    onPressed: function(mouse) {
                        var it = tabAt(mouse.x, mouse.y)
                        if (!it) {
                            mouse.accepted = false      // the add button, or the free space
                            return
                        }
                        painting = false
                        if (mouse.button === Qt.RightButton) {
                            if (it.modelData.custom && root.backend.canCustomize)
                                root.openTabMenu(it, it.modelData)
                            return
                        }
                        var mod = (mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) !== 0
                        base = activeIds()
                        start = it.modelData.id
                        plain = !mod
                        add = base.indexOf(start) < 0
                        painting = true
                        root.backend.clickTab(start, mod)
                    }
                    onPositionChanged: function(mouse) {
                        if (!painting || !pressed)
                            return
                        var it = tabAt(mouse.x, mouse.y)
                        if (it)
                            paintTo(it.modelData.id)
                    }
                    onReleased: painting = false
                    onCanceled: painting = false
                    onDoubleClicked: function(mouse) {
                        var it = tabAt(mouse.x, mouse.y)
                        if (it && mouse.button === Qt.LeftButton && it.modelData.custom && root.backend.canCustomize)
                            root.openRename(it, it.modelData.label, function(text) { root.backend.renameTab(it.modelData.id, text) })
                    }
                }
                }

                UICore.DesktopListView {
                    id: rowList
                    objectName: "rowList"
                    visible: root.hasTarget
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    bottomMargin: 0
                    model: root.backend.model
                    reuseItems: false
                    cacheBuffer: keyScroller.active ? 200000 : 400    // the pressed row stays alive while a drag scrolls
                    delegate: ParamRow {
                        backend: root.backend
                        panel: root
                    }
                    // The line between names and values: drag it to give the names more or less
                    // room, double click for the automatic width. Drawn only under the mouse.
                    Rectangle {
                        id: labelDivider
                        objectName: "labelDivider"
                        z: 5
                        x: Math.round(root.valueX) - width / 2
                        y: rowList.contentY         // a child of the list scrolls with it: stay at its top
                        width: Math.max(1, Math.round(root.u))
                        height: Math.min(rowList.height, rowList.contentHeight)
                        color: (labelDividerArea.containsMouse && !labelDividerArea.overBox) || labelDividerArea.pressed ? UICore.Theme.highlightColor : "transparent"
                        MouseArea {
                            id: labelDividerArea
                            anchors.fill: parent
                            anchors.leftMargin: -3 * root.u
                            anchors.rightMargin: -3 * root.u
                            hoverEnabled: true
                            cursorShape: overBox ? Qt.ArrowCursor : Qt.SplitHCursor
                            preventStealing: true
                            // The handle runs down the whole list, over the mask box too, whose
                            // lines have no names | values border: there it lets the mouse through.
                            property bool overBox: false
                            function boxAt(mouse) {
                                var p = mapToItem(rowList, mouse.x, mouse.y)
                                var it = rowList.itemAt(p.x, p.y + rowList.contentY)
                                return !!it && it.kind === "masks"
                            }
                            onPressed: function(mouse) {
                                if (boxAt(mouse))
                                    mouse.accepted = false
                            }
                            onPositionChanged: function(mouse) {
                                if (!pressed) {
                                    overBox = boxAt(mouse)
                                    return
                                }
                                var p = mapToItem(rowList, mouse.x, mouse.y)
                                root.backend.labelSplit = Math.max(60, (p.x - 27 * root.u) / root.u)
                            }
                            onDoubleClicked: root.backend.labelSplit = 0
                            UICore.ToolTip {
                                visible: labelDividerArea.containsMouse && !labelDividerArea.pressed
                                text: "Drag: more or less room for the names\nDouble click: automatic"
                                delay: 900
                            }
                        }
                    }
                    Keys.onShortcutOverride: function(event) {
                        event.accepted = ((event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) && root.selRows.length > 0)
                                         || root.rowArrow(event.key)
                    }
                    Keys.onPressed: function(event) {
                        if (root.rowArrow(event.key)) {
                            root.rowKey(event.key, (event.modifiers & Qt.ShiftModifier) !== 0)
                            event.accepted = true
                            return
                        }
                        if ((event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) && root.selRows.length > 0) {
                            var ids = root.selRows
                            root.selRows = []
                            root.backend.removeParams(ids)
                            event.accepted = true
                        }
                    }
                    Connections {
                        target: root.backend.model
                        function onModelReset() { root.selRows = [] }     // row ids are new after a rebuild
                    }
                }

                UICore.Text {
                    visible: !root.hasTarget
                    text: "Select a layer in the timeline or an item in the Project panel to see its properties."
                    color: UICore.Theme.disabledTextColor
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    Layout.margins: 10 * root.u
                }
                Item { visible: !root.hasTarget; Layout.fillHeight: true }

                // Messages from the backend (a refused modifier, a failed edit)
                Rectangle {
                    visible: toastText.text !== ""
                    Layout.fillWidth: true
                    Layout.preferredHeight: toastText.implicitHeight + 8
                    color: "#4a3a1a"
                    UICore.Text {
                        id: toastText
                        objectName: "toastText"
                        anchors.fill: parent
                        anchors.margins: 4 * root.u
                        wrapMode: Text.Wrap
                    }
                    Timer { id: toastTimer; interval: 5000; onTriggered: toastText.text = "" }
                }

                // Filter bar: the same band, field and buttons as the Outliner's and the
                // Sources panel's footer.
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 28 * root.u
                    color: root.barColor
                    RowLayout {
                        x: 4 * root.u
                        y: 3 * root.u
                        width: parent.width - 8 * root.u - root.cornerInset
                        height: 22 * root.u
                        spacing: 4 * root.u
                        UICore.TextLineInput {
                            id: filterInput
                            objectName: "filterInput"
                            placeholderText: "Filter properties by name"
                            Layout.fillWidth: true
                            Layout.preferredHeight: 22 * root.u
                            onTextChanged: root.backend.filterText = text
                        }
                        Rectangle {
                            id: filterTypeBtn
                            objectName: "filterTypeButton"
                            implicitWidth: filterTypeText.implicitWidth + 14 * root.u
                            implicitHeight: 22 * root.u
                            radius: 2 * root.u
                            color: filterTypeArea.containsMouse ? "#2a2a2a" : root.barFieldColor
                            border.width: 1
                            border.color: root.backend.filterType !== "all" ? root.barMarkColor : root.barFieldBorderColor
                            UICore.Text {
                                id: filterTypeText
                                anchors.centerIn: parent
                                text: root.backend.filterType === "animated" ? "Animated"
                                      : (root.backend.filterType === "driven" ? "Driven" : "Filter Type")
                            }
                            MouseArea {
                                id: filterTypeArea
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: { filterTypePopup.parent = filterTypeBtn; filterTypePopup.open() }
                            }
                        }
                        Rectangle {
                            implicitWidth: 26 * root.u
                            implicitHeight: 22 * root.u
                            radius: 2 * root.u
                            color: root.barButtonColor
                            IconBtn {
                                anchors.fill: parent
                                iconPath: "Timeline/Remove_Filters"
                                tip: "Clear the filters"
                                enabled: filterInput.text !== "" || root.backend.filterType !== "all"
                                onClicked: { filterInput.text = ""; root.backend.filterType = "all" }
                            }
                        }
                    }
                }
            }
        }

        // Both blocks hidden: keep the switches reachable.
        ColumnLayout {
            visible: !root.backend.showProperties && !root.backend.showOverview
            anchors.fill: parent
            spacing: 0
            BlockHeader {
                title: "Attributes"
                iconUrl: root.appIcons + "Viewer/Settings_Toolbar"
                showToggles: true
            }
            UICore.Text {
                text: "Both sections are hidden. Use the two buttons above."
                color: UICore.Theme.disabledTextColor
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                Layout.margins: 10 * root.u
            }
            Item { Layout.fillHeight: true }
        }
    }

    Connections {
        target: root.backend
        // A message from the backend: show it at the bottom of the panel for a few seconds.
        function onMessage(text) {
            toastText.text = text
            toastTimer.restart()
        }
    }
}
