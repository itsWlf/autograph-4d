// The two popups behind the generator and modifier buttons.
//   mode "add"      left click: what the Inspector opens. A name filter and the list of
//                   generators (plus the project's sources for an image input) or modifiers;
//                   choosing one applies it and closes the popup.
//                   The "Layer Image" entry has a button that opens a third list, the layers
//                   of the composition: choosing one makes a Layer Image linked to it.
//   mode "applied"  middle click: the list of what is applied. Click a name to open it on its
//                   own in the Properties (breadcrumb), the remove button on its left to
//                   remove it.
//   mode "parent"   the New Parent field of the Parenting group: only the layer list, and
//                   choosing a layer makes it the layer the selection follows.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

UICore.Popup {
    id: pop

    property QtObject backend: null
    property int rowId: -1
    property string kind: "mod"          // "gen" | "mod"
    property string layerTitle: "Follow this layer"     // heading of the layer list in mode "parent"
    property string mode: "add"          // "add" | "applied" | "parent"
    property var info: ({})
    property var entries: []
    property var sources: []
    property var layers: []              // layers of the composition, for the Layer Image shortcut
    property bool showLayers: false
    property string layerFilter: ""
    property bool loading: false
    property int slotDim: 0
    property string filter: ""
    property string sourceFilter: ""
    // Autograph's built-in footage sits below the project's sources, under a heading that folds.
    property bool assetsOpen: true
    readonly property string assetsHeading: "Default Footage"
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale

    readonly property bool isGen: kind === "gen"
    readonly property bool allowed: !!(info && (isGen ? info.canGen : info.canMod))
    readonly property var applied: {
        if (!info)
            return []
        var src = isGen ? info.gens : info.mods
        return src ? src : []
    }

    // The entries whose name contains the text of the search field.
    function matches(list, text) {
        var f = text.trim().toLowerCase()
        if (f === "")
            return list
        return list.filter(function(e) { return e.name.toLowerCase().indexOf(f) >= 0 })
    }

    // The source list: the project's own sources, then the heading of the built-in footage
    // and, while it is open or a search runs, the footage itself.
    function sourceItems() {
        var own = [], assets = []
        for (var i = 0; i < sources.length; ++i)
            (sources[i].asset ? assets : own).push(sources[i])
        var searching = sourceFilter.trim() !== ""
        var out = matches(own, sourceFilter)
        var found = matches(assets, sourceFilter)
        if (found.length > 0) {
            out.push({ id: "", name: assetsHeading, heading: true, open: assetsOpen || searching })
            if (assetsOpen || searching)
                out = out.concat(found)
        }
        return out
    }

    // The label of dimension `dim` in info.dims (looked up by .dim; by position when not found).
    function dimLabelOf(dim) {
        var list = info && info.dims ? info.dims : []
        for (var i = 0; i < list.length; ++i)
            if (list[i].dim === dim)
                return list[i].label
        return list[dim] ? list[dim].label : ""
    }

    // Open the popup on a row's generator or modifier slot. mode "add" lists what can be added,
    // "applied" what is on the slot now.
    function openFor(item, rid, k, m) {
        parent = item
        rowId = rid
        kind = k
        mode = m
        slotDim = 0
        filter = ""
        sourceFilter = ""
        layerFilter = ""
        showLayers = false
        reload()
        open()
    }

    // Ask the backend what the slot holds and offers, and keep the chosen dimension valid.
    function reload() {
        if (!backend || rowId < 0)
            return
        if (mode === "parent") {
            info = ({})
            entries = []
            sources = []
            layers = backend.parentCandidates ? backend.parentCandidates(rowId) : []
            showLayers = true
            return
        }
        info = backend.slotInfo(rowId)
        if (info.dims && info.dims.length > 0) {
            var ok = false
            for (var i = 0; i < info.dims.length; ++i)
                if (info.dims[i].dim === slotDim)
                    ok = true
            if (!ok)
                slotDim = info.dims[0].dim
        }
        sources = isGen ? backend.projectSources(rowId) : []
        layers = isGen && info.layerImageId && backend.layerSources ? backend.layerSources(rowId) : []
        reloadCatalog()
    }

    // The list of effects that fit the slot (it fills in while the backend still looks names up).
    function reloadCatalog() {
        var c = backend.catalog(kind, info.slotType ? info.slotType : "")
        entries = c.entries ? c.entries : []
        loading = !!c.loading
    }

    // The chosen effect: set it as the generator, or add it as a modifier.
    function apply(classId) {
        if (isGen)
            backend.setGenerator(rowId, slotDim, classId)
        else
            backend.addModifier(rowId, slotDim, classId)
        close()
    }

    x: parent ? parent.width - width : 0
    y: parent ? parent.height + 2 : 0
    padding: 6 * pop.u
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    onOpened: {
        appliedCursor = -1
        if (mode === "add")
            mainBox.filterInput.forceActiveFocus()
        else if (mode === "parent")
            layerBox.filterInput.forceActiveFocus()
        else
            appliedKeys.forceActiveFocus()
    }

    // Left / Right in a list's search field (while it is empty) go to the list beside it. From
    // the generator list, Left on the "Layer Image" entry opens the layer list.
    function sideways(box, dir) {
        var order = [layerBox, sourceBox, mainBox].filter(function(b) { return b.visible })
        var to = order[order.indexOf(box) + dir]
        if (to) {
            to.filterInput.forceActiveFocus()
        } else if (dir < 0 && box === mainBox && mainBox.sideId !== "" && !showLayers
                   && mainBox.currentEntry && mainBox.currentEntry.id === mainBox.sideId) {
            showLayers = true           // the layer list takes the keyboard when it appears
        }
    }

    // The applied list (middle click): Up / Down mark an entry, Enter opens it in the
    // Properties, Delete removes it.
    property int appliedCursor: -1
    function appliedKey(event) {
        var n = applied.length
        if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
            if (n > 0)
                appliedCursor = appliedCursor < 0 ? (event.key === Qt.Key_Down ? 0 : n - 1)
                                                  : (appliedCursor + (event.key === Qt.Key_Down ? 1 : n - 1)) % n
        } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && appliedCursor >= 0 && appliedCursor < n) {
            var e = applied[appliedCursor]
            close()
            backend.focusSlot(rowId, kind, e.dim, e.index)
        } else if ((event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) && appliedCursor >= 0 && appliedCursor < n) {
            removeApplied(applied[appliedCursor])
            appliedCursor = Math.min(appliedCursor, n - 2)
        } else {
            return
        }
        event.accepted = true
    }
    function removeApplied(e) {
        if (isGen)
            backend.setGenerator(rowId, e.dim, "")
        else
            backend.removeModifier(rowId, e.dim, e.index)
        Qt.callLater(reload)
    }

    Connections {
        target: pop.backend
        enabled: pop.opened
        function onCatalogChanged(key) { pop.reloadCatalog() }
    }

    // One filter + list box, as in the Inspector's popup.
    component ListBox: Rectangle {
        id: box
        property alias placeholder: boxFilter.placeholderText
        property alias filterInput: boxFilter
        property var items: []
        property int visibleItems: 10
        property string sideId: ""           // the entry with this id gets the side button
        property bool sideOn: false
        readonly property bool hasKeys: boxFilter.activeFocus       // this list has the keyboard
        readonly property var currentEntry: boxList.currentIndex >= 0 && boxList.currentIndex < items.length ? items[boxList.currentIndex] : null
        signal chosen(var entry)
        signal filterEdited(string text)
        signal sideClicked()
        signal sideways(int dir)             // Left (-1) / Right (1) in the empty search field

        implicitWidth: 210 * pop.u
        implicitHeight: boxFilter.implicitHeight + boxList.height + 10
        color: UICore.Theme.lightBackgroundColor
        border.width: 1
        border.color: UICore.Theme.outlineColor
        radius: 3 * pop.u

        UICore.TextLineInput {
            id: boxFilter
            x: 3 * pop.u
            y: 3 * pop.u
            width: parent.width - 6
            background: Rectangle {
                color: UICore.Theme.textInputSecondaryBackgroundColor
                border.width: 1
                border.color: boxFilter.activeFocus ? UICore.Theme.highlightColor : UICore.Theme.outlineColor
            }
            onTextEdited: box.filterEdited(text)
            // the keys of the list are claimed before a shortcut of Autograph on the same key
            Keys.onShortcutOverride: function(event) {
                event.accepted = event.key === Qt.Key_Up || event.key === Qt.Key_Down || event.key === Qt.Key_Return || event.key === Qt.Key_Enter
                                 || ((event.key === Qt.Key_Left || event.key === Qt.Key_Right) && boxFilter.text === "")
            }
            Keys.onDownPressed: boxList.currentIndex = Math.min(boxList.count - 1, boxList.currentIndex + 1)
            Keys.onUpPressed: boxList.currentIndex = Math.max(0, boxList.currentIndex - 1)
            Keys.onLeftPressed: function(event) { if (boxFilter.text === "") box.sideways(-1); else event.accepted = false }
            Keys.onRightPressed: function(event) { if (boxFilter.text === "") box.sideways(1); else event.accepted = false }
            onAccepted: if (box.currentEntry) box.chosen(box.currentEntry)
            UICore.MouseDefocuser.enabled: false
        }

        ListView {
            id: boxList
            x: 3 * pop.u
            y: boxFilter.y + boxFilter.height + 3
            width: parent.width - 6
            height: 24 * pop.u * box.visibleItems
            clip: true
            model: box.items
            currentIndex: 0
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: boxList.contentHeight > boxList.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                width: boxList.width
                height: 24 * pop.u
                // the marked entry: brighter in the list that has the keyboard
                color: ListView.isCurrentItem ? (boxFilter.activeFocus ? UICore.Theme.hoverColor : UICore.Theme.lightBackgroundColor) : "transparent"
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 6 * pop.u
                    anchors.rightMargin: 12 * pop.u
                    spacing: 6 * pop.u
                    // a heading that folds what is listed below it
                    Chevron {
                        visible: !!entry.modelData.heading
                        collapsed: !entry.modelData.open
                        enabled: false
                    }
                    IconImage {
                        visible: !entry.modelData.color && !entry.modelData.heading
                        source: entry.modelData.icon ? entry.modelData.icon : "image://plugin-res/com.leftangle.AppLib/Icons/Empty_Icon"
                        sourceSize: Qt.size(16, 16)
                        color: "transparent"
                        Layout.preferredWidth: 16 * pop.u
                        Layout.preferredHeight: 16 * pop.u
                    }
                    // a layer: its colour dot, as in the Outliner
                    Rectangle {
                        visible: !!entry.modelData.color
                        color: entry.modelData.color ? entry.modelData.color : "transparent"
                        radius: width / 2
                        Layout.preferredWidth: 12 * pop.u
                        Layout.preferredHeight: 12 * pop.u
                    }
                    UICore.Text {
                        text: entry.modelData.name
                        color: entry.modelData.heading ? UICore.Theme.disabledTextColor : UICore.Theme.textColor
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.leftMargin: entry.modelData.asset ? 10 * pop.u : 0
                    }
                    Item {
                        visible: entry.hasSide
                        Layout.preferredWidth: 30 * pop.u
                    }
                }
                readonly property bool hasSide: box.sideId !== "" && modelData.id === box.sideId
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onEntered: boxList.currentIndex = entry.index
                    onClicked: box.chosen(entry.modelData)
                }
                // The side button of the "Layer Image" entry: a list glyph, drawn here so that
                // it scales with the UI.
                Rectangle {
                    objectName: "layerListButton"
                    visible: entry.hasSide
                    anchors.right: parent.right
                    anchors.rightMargin: 10 * pop.u
                    width: 32 * pop.u
                    height: parent.height
                    color: box.sideOn ? UICore.Theme.highlightColor : (sideArea.containsMouse ? Qt.lighter(UICore.Theme.lightBackgroundColor, 1.9)
                                                                                              : Qt.lighter(UICore.Theme.lightBackgroundColor, 1.5))
                    Column {
                        anchors.centerIn: parent
                        spacing: 3 * pop.u
                        Repeater {
                            model: 3
                            Row {
                                spacing: 2 * pop.u
                                Rectangle { width: 2 * pop.u; height: 2 * pop.u; color: UICore.Theme.textColor }
                                Rectangle { width: 11 * pop.u; height: 2 * pop.u; color: UICore.Theme.textColor }
                            }
                        }
                    }
                    MouseArea {
                        id: sideArea
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: box.sideClicked()
                    }
                    UICore.ToolTip {
                        visible: sideArea.containsMouse
                        text: "Choose a layer of this composition"
                        delay: 700
                    }
                }
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: 6 * pop.u

        // ---------------------------------------------------------------- applied list
        UICore.Text {
            visible: pop.mode === "applied"
            text: pop.isGen ? "Generators" : "Modifiers"
            font: UICore.Theme.panelTitleFont
            horizontalAlignment: Text.AlignHCenter
            Layout.fillWidth: true
            Layout.minimumWidth: 200 * pop.u
        }

        // keeps the keyboard while the applied list shows
        Item {
            id: appliedKeys
            objectName: "appliedKeys"
            visible: pop.mode === "applied"
            Layout.preferredHeight: 0
            Keys.onShortcutOverride: function(event) {
                event.accepted = event.key === Qt.Key_Up || event.key === Qt.Key_Down || event.key === Qt.Key_Return || event.key === Qt.Key_Enter
                                 || event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace
            }
            Keys.onPressed: function(event) { pop.appliedKey(event) }
        }

        Repeater {
            model: pop.mode === "applied" ? pop.applied : []
            Rectangle {
                id: appliedRow
                required property var modelData
                required property int index
                Layout.fillWidth: true
                Layout.preferredHeight: 26 * pop.u
                radius: 3 * pop.u
                color: appliedHover.hovered || pop.appliedCursor === index ? UICore.Theme.hoverColor : "transparent"
                HoverHandler { id: appliedHover }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        var e = appliedRow.modelData
                        pop.close()
                        pop.backend.focusSlot(pop.rowId, pop.kind, e.dim, e.index)
                    }
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 2 * pop.u
                    anchors.rightMargin: 6 * pop.u
                    spacing: 6 * pop.u
                    // Remove sits on the left, away from where a click on the name lands.
                    IconBtn {
                        iconPath: "Timeline/Remove_Filters"
                        tip: "Remove"
                        onClicked: pop.removeApplied(appliedRow.modelData)
                    }
                    IconImage {
                        source: appliedRow.modelData.icon ? appliedRow.modelData.icon
                                : "image://plugin-res/com.leftangle.AppLib/Icons/Params/" + (pop.isGen ? "Generators_Button" : "Modifiers_Button")
                        sourceSize: Qt.size(16, 16)
                        color: "transparent"
                        opacity: appliedRow.modelData.enabled === false ? 0.4 : 1
                        Layout.preferredWidth: 16 * pop.u
                        Layout.preferredHeight: 16 * pop.u
                    }
                    UICore.Text {
                        text: appliedRow.modelData.name
                              + (pop.info.dims && pop.info.dims.length > 1 ? "  (" + pop.dimLabelOf(appliedRow.modelData.dim) + ")" : "")
                        opacity: appliedRow.modelData.enabled === false ? 0.5 : 1
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }
            }
        }

        UICore.Text {
            visible: pop.mode === "applied" && pop.applied.length === 0
            text: pop.isGen ? (pop.info && pop.info.driven && pop.info.canGen ? "Driven; the generator of a unified\nparameter cannot be listed." : "No generator applied")
                            : "No modifiers applied"
            color: UICore.Theme.disabledTextColor
            horizontalAlignment: Text.AlignHCenter
            Layout.fillWidth: true
        }

        // ---------------------------------------------------------------- add list
        UICore.Text {
            visible: pop.mode === "add" && !pop.allowed
            text: "This parameter takes no " + (pop.isGen ? "generator." : "modifiers.")
            color: UICore.Theme.disabledTextColor
        }

        // Per-dimension slot choice when the Param is in Separated mode
        RowLayout {
            visible: pop.mode === "add" && pop.allowed && !!(pop.info.dims && pop.info.dims.length > 1)
            spacing: 2 * pop.u
            UICore.Text { text: "Apply to"; color: UICore.Theme.disabledTextColor }
            Repeater {
                model: pop.info.dims ? pop.info.dims : []
                Rectangle {
                    id: dimChip
                    required property var modelData
                    width: 24; height: 20; radius: 3
                    color: pop.slotDim === modelData.dim ? UICore.Theme.highlightColor : UICore.Theme.lightBackgroundColor
                    UICore.Text { anchors.centerIn: parent; text: dimChip.modelData.label }
                    MouseArea { anchors.fill: parent; onClicked: pop.slotDim = dimChip.modelData.dim }
                }
            }
        }

        UICore.Text {
            visible: pop.mode === "parent"
            text: pop.layerTitle
            font: UICore.Theme.panelTitleFont
        }

        RowLayout {
            visible: (pop.mode === "add" && pop.allowed) || pop.mode === "parent"
            spacing: 2 * pop.u

            ListBox {
                id: layerBox
                objectName: "layerBox"
                visible: (pop.isGen && pop.showLayers) || pop.mode === "parent"
                placeholder: "Type existing layer number"
                items: pop.matches(pop.layers, pop.layerFilter)
                onSideways: function(dir) { pop.sideways(layerBox, dir) }
                onFilterEdited: function(text) { pop.layerFilter = text }
                onChosen: function(entry) {
                    if (pop.mode === "parent")
                        pop.backend.setNewParent(pop.rowId, entry.id)
                    else
                        pop.backend.setLayerImageFrom(pop.rowId, pop.slotDim, entry.id)
                    pop.close()
                }
                onVisibleChanged: {
                    if (!visible)
                        filterInput.text = ""
                    else
                        filterInput.forceActiveFocus()
                }
            }
            ListBox {
                id: sourceBox
                objectName: "sourceBox"
                visible: pop.isGen && pop.sources.length > 0
                placeholder: "Type existing source name"
                items: pop.sourceItems()
                onSideways: function(dir) { pop.sideways(sourceBox, dir) }
                onFilterEdited: function(text) { pop.sourceFilter = text }
                onChosen: function(entry) {
                    if (entry.heading) {
                        pop.assetsOpen = !pop.assetsOpen
                        return
                    }
                    pop.backend.setGeneratorFromItem(pop.rowId, pop.slotDim, entry.id)
                    pop.close()
                }
                onVisibleChanged: if (!visible) filterInput.text = ""
            }
            ListBox {
                id: mainBox
                objectName: "mainBox"
                visible: pop.mode === "add"
                placeholder: pop.isGen ? "Type generator name" : "Type modifier name"
                visibleItems: pop.isGen ? 10 : 14
                items: {
                    var list = pop.matches(pop.entries, pop.filter)
                    if (pop.isGen && pop.applied.length > 0 && pop.filter.trim() === "")
                        list = [{ id: "", name: "None (disconnect)", icon: "image://plugin-res/com.leftangle.AppLib/Icons/Params/Link_OFF" }].concat(list)
                    return list
                }
                sideId: pop.isGen && pop.layers.length > 0 && pop.info.layerImageId ? pop.info.layerImageId : ""
                sideOn: pop.showLayers
                onSideClicked: pop.showLayers = !pop.showLayers
                onSideways: function(dir) { pop.sideways(mainBox, dir) }
                onFilterEdited: function(text) { pop.filter = text }
                onChosen: function(entry) { pop.apply(entry.id) }
            }
        }

        UICore.Text {
            visible: pop.mode === "add" && pop.allowed && pop.loading
            text: "Loading the effect list…"
            color: UICore.Theme.disabledTextColor
        }
    }

    onAboutToShow: mainBox.filterInput.text = ""
}
