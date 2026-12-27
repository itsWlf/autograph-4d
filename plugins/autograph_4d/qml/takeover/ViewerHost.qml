// The viewer layout (plus edition): the item ap_takeover.py puts into each of Autograph's own
// Viewer panels. Unlike takeover/Host.qml it covers nothing: the Viewer stays Autograph's, and
// only its controls are rearranged.
//
// - A top bar and a bottom bar of the plugin's own go into the Viewer's column (the top one is
//   put first from Python, vw_backend.py: QML cannot say where among a parent's children an
//   item goes).
// - Autograph's own controls are moved into them: each is given a slot here as its visual
//   parent. A moved control works as before (its code, and what Autograph connected to it, do
//   not depend on where it is drawn), so nothing is imitated and nothing can fall behind.
// - The three native bars (display options, tool settings, playback) are folded to no height.
//   The button at the left end of the top bar shows and hides the tools: the row with the
//   settings of the active tool and the column of tool buttons at the left of the picture
//   (the tools can also be buttons of a palette, so the Viewer does not have to show them).
// - What has no place in the bars sits in a card that the button at the right end of the
//   bottom bar opens.
// - Switched off (the "4D" button in the tab bar, takeover/TabToggle.qml), every control goes
//   back to the row it came from, in its old place, and the native bars unfold.
//
// A slot never looks at its control's `visible`: an item inside a hidden parent reports false,
// so a slot that hid itself with its control would never show again. Where Autograph hides a
// control (3D view, no composition), the slot repeats that condition.
//
// Nothing here may throw into the native panel: when a part of it is not found the Viewer is
// left exactly as it is.
import QtQuick
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: host
    objectName: "ag4dHost_" + kind
    anchors.fill: parent        // the native panel's root item, once the hub has put it there
    z: 100000

    // ---- what the hub and the tab bar's button expect of a host (see takeover/Host.qml)
    property string kind: "viewer"
    property Item nativeRoot: null          // the native ViewerPanelContent
    property QtObject hub: null             // ap_takeover.Hub
    property QtObject backend: null         // vw_backend.Backend
    property bool classic: false            // true: Autograph's own arrangement shows
    property string failure: ""
    property string panelLabel: ""
    property string nativeName: ""
    property int tabToggleCheck: 0
    property bool tabToggle: false
    readonly property real u: UICore.Theme.guiScaleFactor
    // the tooltips of the tab bar's button for this host
    readonly property string tipOn: "On: the Autograph 4D viewer layout. Click for Autograph's own arrangement of the Viewer"
    readonly property string tipOff: "Off: Autograph's own Viewer. Click for the Autograph 4D viewer layout"

    // ---- the native panel
    property var parts: ({})                // name -> native item (findParts)
    property bool ready: false              // the parts were found and the bars are in the column
    property bool arranged: false           // the native controls are in the bars right now
    property var taken: []                  // [control, the parent it came from, its slot]
    property var orders: []                 // [native row, its children before a control was taken]
    property var clips: ({})                // part name -> its `clip` before it was folded
    property var widths: ({})               // part name -> its least width before it was folded sideways
    property var shades: ({})               // part name -> its background colour before it was darkened
    property int tries: 0
    readonly property var viewerPanel: nativeRoot ? nativeRoot.viewerPanel : null
    readonly property bool is3D: nativeRoot ? !!nativeRoot.is3DView : false
    readonly property var comp: nativeRoot ? nativeRoot.sourceIsComp : null
    readonly property bool isComp: !!comp
    readonly property bool colorManaged: !comp || !!comp.colorManagementEnabled
    readonly property bool uiShown: viewerPanel ? !!viewerPanel.showViewerUI : true
    readonly property bool replaced: backend !== null && ready && !classic
    readonly property bool toolsOpen: backend !== null && backend.toolsOpen
    property bool optionsOpen: false

    // The Viewer's bars are Autograph's toolbar grey (#292929), lighter than the plugin's own
    // panels. With the layout on, every bar of the Viewer takes the dark of those panels.
    readonly property color barColor: "#181818"         // the bands of the Outliner and the Sources panel
    readonly property color boxColor: "#333333"         // behind a playback button
    readonly property color lineColor: "#6a6a6a"        // the upright lines between groups
    readonly property color dropColor: "#c8c8c8"        // the two fold buttons

    function flip() {
        if (!backend)
            return
        classic = !classic
        if (hub)
            hub.rememberClassic(kind, classic)
    }

    function typeIs(o, name) { return o ? ("" + o).indexOf(name) === 0 : false }

    // Looks the native panel's bars and controls up. False while something essential is not
    // there yet (the panel is still being built).
    function findParts() {
        var root = nativeRoot
        if (!root || !root.contentItem || !root.viewerPanel)
            return false
        var p = { column: root.contentItem }
        var kids = p.column.children
        for (var i = 0; i < kids.length; ++i) {
            if (typeIs(kids[i], "VisualizationHorizontalLayout")) p.top = kids[i]
            else if (typeIs(kids[i], "ViewerActiveToolHorizontalLayout")) p.tools = kids[i]
            else if (typeIs(kids[i], "ViewerPlaybackHorizontalLayout")) p.bottom = kids[i]
        }
        if (!p.top || !p.tools || !p.bottom)
            return false
        for (i = 0; i < kids.length; ++i) {             // the tools at the left of the picture
            var inRow = typeIs(kids[i], "QQuickRowLayout") ? kids[i].children : []
            for (var r = 0; r < inRow.length; ++r)
                if (inRow[r].objectName === "_ViewerVerticalToolBar")
                    p.toolBar = inRow[r]
        }
        var names = {}
        var stack = [p.top, p.bottom]
        var seen = 0
        while (stack.length && seen < 4000) {
            var c = stack.pop().children
            for (var k = 0; k < c.length; ++k) {
                ++seen
                if (c[k].objectName)
                    names[c[k].objectName] = c[k]
                stack.push(c[k])
            }
        }
        var N = "__ViewerPanelContent_"
        function named(n) { return names[n] ? names[n] : null }
        function parentOf(n) { return names[n] ? names[n].parent : null }
        var topRow = parentOf(N + "channelsComboBox")
        var bottomRow = parentOf(N + "timelineComboBox")
        if (!topRow || !bottomRow)
            return false
        // the display options bar
        p.channels = named(N + "channelsComboBox")
        p.colorspace = named(N + "displayColorspaceComboBox")
        p.upstream = named("_upstreamCompPopupButton")
        p.downstream = named("_downstreamCompPopupButton")
        p.freeze = named("_FreezeViewportButton")
        p.frame3D = named(N + "frame3DScene")
        p.lookAt = named(N + "lookAt3DScene")
        p.view = named(N + "comp3DSelector")
        p.delegate = named(N + "renderDelegateSelector")
        p.aov = named(N + "aovOverrideSelector")
        kids = topRow.children
        for (i = 0; i < kids.length; ++i) {
            if (typeIs(kids[i], "PostProcessingContainer")) p.post = kids[i]
            else if (typeIs(kids[i], "ViewerSwipeWidgetOptionsContainer")) p.wipe = kids[i]
            else if (typeIs(kids[i], "CameraSettings")) p.camera = kids[i]
            else if (typeIs(kids[i], "ToolPopupButton") && !kids[i].objectName) p.overlays = kids[i]
        }
        p.zoom = parentOf(N + "zoomSpinBox")            // the magnifier with the zoom field
        p.fit = named(N + "toggleFitToFormatLocked")
        p.reset = named(N + "resetZoomButton")
        // the playback bar
        p.timeline = named(N + "timelineComboBox")
        p.formats = parentOf(N + "formatsComboBox")     // with the frame that marks another format
        p.miniTimeline = named(N + "toggleMiniTimelineButton")
        p.timecode = named(N + "timecodeInput")
        p.first = named(N + "fastBackwardButton")
        p.stepBack = named(N + "oneStepBackwardButton")
        p.playBack = named(N + "playBackwardButton")
        p.play = named(N + "playForwardButton")
        p.step = named(N + "oneStepForwardButton")
        p.last = named(N + "fastForwardButton")
        p.fps = named(N + "fpsText")
        var timeRow = p.timecode ? p.timecode.parent : null
        kids = bottomRow.children
        for (i = 0; i < kids.length; ++i) {
            if (typeIs(kids[i], "ToolPopupButton") && !kids[i].objectName && !p.renderOptions)
                p.renderOptions = kids[i]
            else if (typeIs(kids[i], "QQuickRowLayout") && kids[i] !== timeRow && kids[i].children.length)
                p.picker = kids[i].children[0]
        }
        var needed = ["wipe", "zoom", "timeline", "timecode", "playBack", "play"]
        for (i = 0; i < needed.length; ++i)
            if (!p[needed[i]])
                return false
        parts = p
        return true
    }

    // The bars go into the Viewer's column: the top one first, the bottom one last.
    function settle() {
        if (ready || failure !== "" || !backend)
            return
        try {
            if (!findParts()) {
                if (++tries > 150)
                    failure = "the Viewer's controls were not found"
                return
            }
            topBar.parent = parts.column
            bottomBar.parent = parts.column
            backend.stackFirst(topBar)
            if (parts.column.children[0] !== topBar) {
                topBar.parent = host
                bottomBar.parent = host
                failure = "the top bar could not be put first"
                return
            }
            ready = true
        } catch (e) {
            failure = "" + e
        }
        if (failure !== "")
            console.warn("Autograph 4D: the viewer layout is off: " + failure)
    }

    function put(slot, name) {
        var item = parts[name]
        if (!item || !slot)
            return
        var from = item.parent
        var known = false
        for (var i = 0; i < orders.length && !known; ++i)
            known = orders[i][0] === from
        if (!known) {
            var kids = []
            for (var k = 0; k < from.children.length; ++k)
                kids.push(from.children[k])
            orders.push([from, kids])
        }
        taken.push([item, from, slot])
        slot.content = item
    }

    function fold(name, on) {
        var item = parts[name]
        if (!item)
            return
        if (clips[name] === undefined)
            clips[name] = item.clip
        item.Layout.maximumHeight = on ? 0 : Number.POSITIVE_INFINITY
        item.clip = on ? true : clips[name]
    }

    // The same for a part that stands upright in a row (the column of tool buttons): no width.
    function foldWide(name, on) {
        var item = parts[name]
        if (!item)
            return
        if (clips[name] === undefined) {
            clips[name] = item.clip
            widths[name] = item.Layout.minimumWidth
        }
        item.Layout.minimumWidth = on ? 0 : widths[name]
        item.Layout.maximumWidth = on ? 0 : Number.POSITIVE_INFINITY
        item.clip = on ? true : clips[name]
    }

    // A native bar's background in the layout's dark, or in its own colour again.
    function shade(name, on) {
        var item = parts[name]
        var back = item ? item.background : null
        if (!back || back.color === undefined)
            return
        if (shades[name] === undefined)
            shades[name] = "" + back.color
        back.color = on ? barColor : shades[name]
    }

    // Autograph's controls into the bars, the native bars folded.
    function arrange() {
        if (arranged || !ready)
            return
        taken = []
        orders = []
        try {
            put(viewSlot, "view"); put(delegateSlot, "delegate"); put(aovSlot, "aov")
            put(wipeSlot, "wipe")
            put(frameSlot, "frame3D"); put(lookAtSlot, "lookAt")
            put(zoomSlot, "zoom"); put(resetSlot, "reset"); put(fitSlot, "fit")
            put(cameraSlot, "camera")
            put(timelineSlot, "timeline")
            put(miniSlot, "miniTimeline"); put(timecodeSlot, "timecode")
            put(firstBox.slot, "first"); put(stepBackBox.slot, "stepBack"); put(playBackBox.slot, "playBack")
            put(playBox.slot, "play"); put(stepBox.slot, "step"); put(lastBox.slot, "last")
            put(fpsSlot, "fps")
            put(formatsSlot, "formats"); put(renderSlot, "renderOptions")
            put(channelsRow.slot, "channels"); put(postRow.slot, "post"); put(colorspaceRow.slot, "colorspace")
            put(upstreamSlot, "upstream"); put(downstreamSlot, "downstream")
            put(freezeRow.slot, "freeze"); put(overlaysRow.slot, "overlays"); put(pickerRow.slot, "picker")
            fold("top", true)
            fold("bottom", true)
            fold("tools", !toolsOpen)
            foldWide("toolBar", !toolsOpen)
            shade("tools", true)
            shade("toolBar", true)
            arranged = true
        } catch (e) {
            console.warn("Autograph 4D: the viewer layout could not be arranged: " + e)
            arranged = true         // so that release() puts back what was moved
            release()
            failure = "" + e
        }
    }

    // Everything back where it was.
    function release() {
        if (!arranged)
            return
        optionsOpen = false
        var i
        for (i = 0; i < taken.length; ++i) {
            try {
                taken[i][2].content = null
                taken[i][0].parent = taken[i][1]
            } catch (e) { console.warn("Autograph 4D: a viewer control did not go back: " + e) }
        }
        for (i = 0; i < orders.length; ++i) {
            try {
                if (backend && !backend.restoreOrder(orders[i][0], orders[i][1]))
                    console.warn("Autograph 4D: a row of the Viewer did not get its order back")
            } catch (e) { console.warn("Autograph 4D: restoring a row's order failed: " + e) }
        }
        try {
            fold("top", false)
            fold("bottom", false)
            fold("tools", false)
            foldWide("toolBar", false)
            shade("tools", false)
            shade("toolBar", false)
        } catch (e) { console.warn("Autograph 4D: unfolding the Viewer's bars failed: " + e) }
        taken = []
        orders = []
        arranged = false
    }

    function apply() {
        if (replaced && failure === "")
            arrange()
        else
            release()
    }
    onReplacedChanged: apply()
    onFailureChanged: apply()
    onToolsOpenChanged: if (arranged) { try { fold("tools", !toolsOpen); foldWide("toolBar", !toolsOpen) } catch (e) { } }

    // Look up from the native panel to its tab view, then for the switch in that tab bar.
    function findTabToggle() {
        var found = false
        try {
            var view = nativeRoot ? nativeRoot.parent : null
            for (var up = 0; view && up < 12 && ("" + view).indexOf("WorkspacePanelTabView_") !== 0; ++up)
                view = view.parent
            var stack = view && ("" + view).indexOf("WorkspacePanelTabView_") === 0 ? [view] : []
            while (stack.length && !found) {
                var kids = stack.pop().children
                for (var i = 0; i < kids.length; ++i) {
                    if (kids[i].objectName === "ag4dTabToggle") { found = true; break }
                    if (("" + kids[i]).indexOf("Panel_") !== 0)
                        stack.push(kids[i])
                }
            }
        } catch (e) { found = false }
        tabToggle = found
    }
    onTabToggleCheckChanged: findTabToggle()
    Timer { interval: 1500; repeat: true; running: host.backend !== null; onTriggered: host.findTabToggle() }
    Timer { interval: 200; repeat: true; running: host.backend !== null && !host.ready && host.failure === ""; onTriggered: host.settle() }

    Component.onCompleted: {
        try {
            backend = hub.attach(kind, host)
            classic = hub.classic(kind)
            panelLabel = hub.label(kind)
            nativeName = hub.nativeLabel(kind)
            findTabToggle()
            settle()
        } catch (e) {
            failure = "" + e
            console.warn("Autograph 4D: the " + kind + " host failed: " + e)
        }
    }

    Connections {
        target: host.hub
        function onClassicSet(kind, classic) { if (kind === host.kind) host.classic = classic }
    }

    // ---- pieces

    // The place of one native control: a layout, so that the control is sized as it was in
    // its own row.
    component Slot: RowLayout {
        property Item content: null
        property bool show: true
        spacing: 0
        visible: show
        Layout.alignment: Qt.AlignVCenter
        onContentChanged: if (content) content.parent = this
    }

    // A playback button on its grey box.
    component Boxed: Rectangle {
        property alias slot: inner
        implicitWidth: Math.max(26 * host.u, inner.implicitWidth + 4 * host.u)
        implicitHeight: Math.max(22 * host.u, inner.implicitHeight)
        radius: 2 * host.u
        color: host.boxColor
        Layout.alignment: Qt.AlignVCenter
        Slot { id: inner; anchors.centerIn: parent }
    }

    component Line: Rectangle {
        implicitWidth: Math.max(1, Math.round(1.5 * host.u))
        implicitHeight: 16 * host.u
        color: host.lineColor
        Layout.alignment: Qt.AlignVCenter
        Layout.leftMargin: 4 * host.u
        Layout.rightMargin: 4 * host.u
    }

    // The two fold buttons: a light square with an arrow, pointing where the thing opens.
    component DropButton: Rectangle {
        id: drop
        property bool up: false
        property bool on: false
        property string tip: ""
        signal clicked()
        implicitWidth: 16 * host.u
        implicitHeight: 16 * host.u
        radius: 2 * host.u
        color: on ? UICore.Theme.highlightColor : (dropArea.containsMouse ? "#f0f0f0" : host.dropColor)
        Layout.alignment: Qt.AlignVCenter
        Canvas {
            anchors.centerIn: parent
            width: 10
            height: 10
            scale: host.u
            rotation: drop.up ? 180 : 0
            property color ink: drop.on ? "#ffffff" : "#1c1c1c"
            onInkChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.fillStyle = ink
                ctx.beginPath()
                ctx.moveTo(1.5, 3)
                ctx.lineTo(8.5, 3)
                ctx.lineTo(5, 7.5)
                ctx.closePath()
                ctx.fill()
            }
        }
        MouseArea {
            id: dropArea
            anchors.fill: parent
            hoverEnabled: true
            onClicked: drop.clicked()
        }
        UICore.ToolTip { visible: dropArea.containsMouse && drop.tip !== ""; delay: 600; text: drop.tip }
    }

    // Three groups in a bar: left, middle (centred in the bar where there is room), right.
    // `shift` moves the middle sideways: a bar has a fold button beside this item, at one end
    // only, and the middle group is centred in the bar, not in what the button leaves.
    component Zones: Item {
        id: zones
        property real shift: 0
        property alias lead: leftRow.data
        property alias middle: middleRow.data
        property alias tail: rightRow.data
        readonly property real gap: 12 * host.u
        implicitWidth: leftRow.implicitWidth + middleRow.implicitWidth + rightRow.implicitWidth + 2 * gap
        implicitHeight: Math.max(leftRow.implicitHeight, middleRow.implicitHeight, rightRow.implicitHeight)
        RowLayout {
            id: leftRow
            spacing: 6 * host.u
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
        }
        RowLayout {
            id: middleRow
            spacing: 6 * host.u
            anchors.verticalCenter: parent.verticalCenter
            x: Math.round(Math.max(leftRow.width + zones.gap,
                                   Math.min((zones.width - width) / 2 + zones.shift, zones.width - rightRow.width - zones.gap - width)))
        }
        RowLayout {
            id: rightRow
            spacing: 6 * host.u
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    // A line of the options card: what it is, and the control.
    component OptionRow: RowLayout {
        property string label: ""
        property alias slot: optionSlot
        property bool show: true
        default property alias more: extra.data
        visible: show
        spacing: 12 * host.u
        Layout.fillWidth: true
        UICore.Text {
            text: parent.label
            Layout.fillWidth: true
        }
        Slot { id: optionSlot }
        RowLayout { id: extra; spacing: 4 * host.u }
    }

    // ---- the top bar: tool settings, view, what is shown, zoom
    // In both bars the fold button stays outside the part that scrolls when the Viewer is
    // narrow; the controls at the other end reach the edge of the bar.
    UICore.ToolBar {
        id: topBar
        objectName: "ag4dViewerTop"
        visible: host.replaced && host.uiShown
        background: Rectangle { color: host.barColor }
        Layout.fillWidth: true

        RowLayout {
            anchors.fill: parent
            spacing: 4 * host.u

            DropButton {
                id: toolsButton
                objectName: "ag4dViewerTools"
                on: host.toolsOpen
                tip: host.toolsOpen ? "Hide the tools and the settings of the active tool" : "Show the tools and the settings of the active tool"
                onClicked: if (host.backend) host.backend.toolsOpen = !host.backend.toolsOpen
            }
            UICore.ToolBar.InnerScrollableItem {
                contentOrientation: UICore.ScrollableItem.Horizontal
                contentHorizontalResizeMode: UICore.ScrollableItem.AtLeastFillAvailableSize
                contentVerticalResizeMode: UICore.ScrollableItem.AtLeastFillAvailableSize
                Layout.fillWidth: true
                Layout.fillHeight: true

                content: Zones {
                    shift: -(toolsButton.width + 4 * host.u) / 2
                    lead: [
                        Slot { id: viewSlot; show: host.isComp },
                        Slot { id: delegateSlot; show: host.is3D },
                        Slot { id: aovSlot; show: host.is3D && host.isComp }
                    ]
                    middle: [
                        Slot { id: wipeSlot }
                    ]
                    tail: [
                        Slot { id: frameSlot; show: host.is3D },
                        Slot { id: lookAtSlot; show: host.is3D },
                        RowLayout {
                            visible: !host.is3D
                            spacing: 0
                            Layout.alignment: Qt.AlignVCenter
                            Slot { id: zoomSlot }
                            Slot { id: resetSlot }
                        },
                        Slot { id: fitSlot; show: !host.is3D },
                        Slot { id: cameraSlot; show: host.is3D }
                    ]
                }
            }
        }
    }

    // ---- the bottom bar: timeline, time and playback, format, options
    UICore.ToolBar {
        id: bottomBar
        objectName: "ag4dViewerBottom"
        visible: host.replaced && host.uiShown
        background: Rectangle { color: host.barColor }
        Layout.fillWidth: true

        RowLayout {
            anchors.fill: parent
            spacing: 4 * host.u

            UICore.ToolBar.InnerScrollableItem {
                contentOrientation: UICore.ScrollableItem.Horizontal
                contentHorizontalResizeMode: UICore.ScrollableItem.AtLeastFillAvailableSize
                contentVerticalResizeMode: UICore.ScrollableItem.AtLeastFillAvailableSize
                Layout.fillWidth: true
                Layout.fillHeight: true

                content: Zones {
                    shift: (optionsButton.width + 4 * host.u) / 2
                    lead: [
                        Slot { id: timelineSlot }
                    ]
                    middle: [
                        Slot { id: miniSlot },
                        Slot { id: timecodeSlot },
                        Line { },
                        RowLayout {
                            spacing: 2 * host.u
                            Layout.alignment: Qt.AlignVCenter
                            Boxed { id: firstBox }
                            Boxed { id: stepBackBox }
                            Boxed { id: playBackBox }
                            Boxed { id: playBox }
                            Boxed { id: stepBox }
                            Boxed { id: lastBox }
                        },
                        Line { },
                        Slot { id: fpsSlot }
                    ]
                    tail: [
                        Slot { id: formatsSlot; show: !host.is3D },
                        Slot { id: renderSlot }
                    ]
                }
            }
            DropButton {
                id: optionsButton
                objectName: "ag4dViewerOptionsButton"
                up: true
                on: host.optionsOpen
                tip: host.optionsOpen ? "Close the viewer options" : "Viewer options: channels, exposure, overlays, side panels"
                onClicked: host.optionsOpen = !host.optionsOpen
            }
        }
    }

    // ---- the viewer options
    // A press beside the open card closes it and goes on to what lies below.
    MouseArea {
        anchors.fill: parent
        visible: card.visible
        acceptedButtons: Qt.AllButtons
        onPressed: function(mouse) {
            var p = mapToItem(optionsButton, mouse.x, mouse.y)
            if (!optionsButton.contains(p))
                host.optionsOpen = false
            mouse.accepted = false
        }
    }

    Rectangle {
        id: card
        objectName: "ag4dViewerOptions"
        visible: host.optionsOpen && host.replaced && host.uiShown
        readonly property real pad: 10 * host.u
        readonly property real room: Math.max(60 * host.u, bottomBar.y - topBar.height - 12 * host.u)
        width: Math.min(host.width - 12 * host.u, list.implicitWidth + 2 * pad)
        height: Math.min(room, list.implicitHeight + 2 * pad)
        x: host.width - width - 6 * host.u
        y: Math.max(topBar.height + 6 * host.u, bottomBar.y - height - 6 * host.u)
        radius: 4 * host.u
        color: host.barColor
        border.width: 1
        border.color: "#4a4a4a"

        // the card takes every press and turn of the wheel on it
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
            onWheel: function(wheel) { wheel.accepted = true }
        }

        Flickable {
            anchors.fill: parent
            anchors.margins: card.pad
            clip: true
            contentWidth: list.implicitWidth
            contentHeight: list.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height

            ColumnLayout {
                id: list
                width: Math.max(implicitWidth, card.width - 2 * card.pad)
                spacing: 6 * host.u

                UICore.Text {
                    text: "Viewer Options"
                    font.bold: true
                    Layout.bottomMargin: 2 * host.u
                }
                OptionRow { id: channelsRow; label: "Channels" }
                OptionRow { id: postRow; label: "Exposure and gamma" }
                OptionRow { id: colorspaceRow; label: "Display colour space"; show: host.colorManaged }
                OptionRow {
                    label: "Parent and used compositions"
                    show: host.isComp
                    Slot { id: upstreamSlot }
                    Slot { id: downstreamSlot }
                }
                OptionRow { id: freezeRow; label: "Freeze the picture" }
                OptionRow { id: overlaysRow; label: "Overlays" }
                OptionRow { id: pickerRow; label: "Colour picker" }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.topMargin: 2 * host.u
                    Layout.bottomMargin: 2 * host.u
                    implicitHeight: 1
                    color: "#4a4a4a"
                }
                OptionRow {
                    label: "Composition tree"
                    UICore.CheckBox {
                        id: treeBox
                        objectName: "ag4dViewerTree"
                        checked: host.viewerPanel ? !!host.viewerPanel.showOverviewTree : false
                        onToggled: if (host.viewerPanel) host.viewerPanel.showOverviewTree = checked
                    }
                }
                OptionRow {
                    label: "Layer stack"
                    UICore.CheckBox {
                        id: stackBox
                        checked: host.viewerPanel ? !!host.viewerPanel.showMiniLayerStack : false
                        onToggled: if (host.viewerPanel) host.viewerPanel.showMiniLayerStack = checked
                    }
                }
                OptionRow {
                    label: "Audio meter"
                    UICore.CheckBox {
                        id: audioBox
                        checked: host.viewerPanel ? !!host.viewerPanel.showAudioMeter : false
                        onToggled: {
                            if (!host.viewerPanel)
                                return
                            host.viewerPanel.showAudioMeter = checked
                            // as the Viewer's own checkbox does it: the meter slides in and out
                            try {
                                host.nativeRoot.audioMeterAnimTargetVisibility = checked
                                host.nativeRoot.audioMeterAnim.start()
                            } catch (e) { }
                        }
                    }
                }
            }
        }
    }

    // A click replaces a checkbox's binding with its new value: follow the Viewer from then on.
    Connections {
        target: host.viewerPanel
        ignoreUnknownSignals: true
        function onShowOverviewTreeChanged() { treeBox.checked = !!host.viewerPanel.showOverviewTree }
        function onShowMiniLayerStackChanged() { stackBox.checked = !!host.viewerPanel.showMiniLayerStack }
        function onShowAudioMeterChanged() { audioBox.checked = !!host.viewerPanel.showAudioMeter }
    }
}
