// Autograph's curve editor, shown in the Outliner in place of the strips.
//
// A curve editor of our own cannot be made: a second AppLib_D.CurveEditorModule on the Timeline's
// composition panel ends Autograph at once. So the Timeline's own module is borrowed: its item
// (compositionPanel.curveEditorModule) is given this pane as its visual parent and handed back
// to the Timeline's stack when the pane is switched off or destroyed. Two things it needs:
//
//  - The Timeline panel has to be in curve mode (activeModuleType) for as long as the module is
//    here: without that it counts the keyframes but draws no curve. Switching the mode makes
//    Autograph size the module to the Timeline's own area, so the size is set again after it
//    (and whenever it changes).
//  - It draws the curves of the parameter rows selected in the Timeline; a selected layer row
//    alone shows nothing. The backend selects those rows (ol_backend._curve_rows).
//
// When the Timeline is switched back to its strips by someone else (its own toolbar, a
// shortcut), the pane gives the module back and says so with lost().
import QtQuick
import com.leftangle.UICore 1.0 as UICore
import com.leftangle.AppLib 1.0 as AppLib

Item {
    id: pane

    property Item timelineItem: null        // the Timeline's CompositionPanelContent item
    property bool on: false                 // the Outliner is in curve mode
    readonly property QtObject panel: timelineItem && timelineItem.compositionPanel !== undefined ? timelineItem.compositionPanel : null
    property Item module: null              // the borrowed curve editor, while it is here
    property Item home: null                // where it came from
    // The editor's tools are Autograph's too: the items of the module's own toolbar
    // (CurveEditorContextTools.qml), which lives in the Timeline panel's header. Its two jump
    // buttons have no QML handler (Autograph listens to their clicked signal), the graph kind is
    // the dropdown's currentEntryID, and "constrain" is a setting of the composition panel.
    readonly property Item tools: module && module.contextualToolbar !== undefined ? module.contextualToolbar : null
    property Item graphBox: null            // the toolbar's Value Graph / Retime Graph dropdown
    readonly property string graph: graphBox && graphBox.currentEntryID !== undefined ? "" + graphBox.currentEntryID : "valueGraph"
    readonly property bool constrain: panel && panel.settings ? !!panel.settings.curveEditorXYConstrain : false
    property bool switching: false          // our own change of the Timeline's mode is under way
    property string error: ""
    readonly property bool shown: module !== null

    signal lost()                           // the Timeline left curve mode on its own
    signal gained()                         // the Timeline went into curve mode on its own

    readonly property int curveType: {
        var t = AppLib.CompositionPanel.CurveEditorModuleType
        return t === undefined ? 1 : t
    }
    readonly property int stripType: {
        var t = AppLib.CompositionPanel.TimelineModuleType
        return t === undefined ? 0 : t
    }

    // The item of Autograph's curve toolbar with this objectName, or null.
    function toolItem(name) {
        var kids = tools ? tools.children : null
        for (var i = 0; kids && i < kids.length; ++i)
            if (kids[i].objectName === name)
                return kids[i]
        return null
    }

    // Press one of that toolbar's buttons ("goToPrev", "goToNext").
    function tool(name) {
        try {
            var b = toolItem(name)
            if (b) b.clicked()
            else error = "Autograph's curve toolbar has no " + name
        } catch (e) { error = "" + e }
    }

    function setGraph(id) {
        try { if (graphBox) graphBox.currentEntryID = id } catch (e) { error = "" + e }
    }

    function setConstrain(on) {
        try { if (panel && panel.settings) panel.settings.curveEditorXYConstrain = on } catch (e) { error = "" + e }
    }

    // Keep the module filling the pane.
    function place() {
        if (!module || module.parent !== holder)
            return
        if (module.x !== 0) module.x = 0
        if (module.y !== 0) module.y = 0
        if (module.width !== holder.width) module.width = holder.width
        if (module.height !== holder.height) module.height = holder.height
        if (!module.visible) module.visible = true
    }

    function take() {
        if (module || !panel)
            return
        error = ""
        try {
            var m = panel.curveEditorModule
            if (!m) { error = "The Timeline has no curve editor."; return }
            home = m.parent
            m.parent = holder
            module = m
            graphBox = toolItem("graphMode")
            switching = true
            panel.activeModuleType = curveType
            switching = false
            place()
            settle.restart()
        } catch (e) {
            switching = false
            error = "" + e
        }
    }

    function giveBack() {
        if (!module)
            return
        var m = module
        module = null
        graphBox = null
        try {
            if (home)
                m.parent = home
            if (panel && panel.activeModuleType === curveType) {
                // always back to the strips: that is what the Outliner shows again
                switching = true
                panel.activeModuleType = stripType
                switching = false
            }
        } catch (e) {
            switching = false
            error = "" + e
        }
        home = null
    }

    // Show all selected curves (Autograph's "frame keyframes").
    function fit() {
        try { if (module) module.fitViewToSelection() } catch (e) { error = "" + e }
    }

    function sync() {
        if (on && panel)
            take()
        else
            giveBack()
    }

    function debugState() {     // Test hook: the Outliner's test calls it by name
        return JSON.stringify({ shown: shown, error: error, width: module ? module.width : 0, height: module ? module.height : 0,
                                inPane: module ? module.parent === holder : false, visible: module ? module.visible : false,
                                type: panel ? panel.activeModuleType : -1, curveType: curveType,
                                graph: graph, constrain: constrain, hasTools: tools !== null, hasGraphBox: graphBox !== null,
                                prev: toolItem("goToPrev") !== null, next: toolItem("goToNext") !== null })
    }

    onOnChanged: sync()
    onPanelChanged: sync()
    Component.onCompleted: sync()
    Component.onDestruction: giveBack()

    // Autograph sizes the module a moment after the mode changed.
    Timer { id: settle; interval: 250; repeat: false; onTriggered: { pane.place(); pane.fit() } }
    Connections {
        target: pane.module
        ignoreUnknownSignals: true
        function onWidthChanged() { Qt.callLater(pane.place) }
        function onHeightChanged() { Qt.callLater(pane.place) }
        function onVisibleChanged() { Qt.callLater(pane.place) }
    }
    Connections {
        target: pane.panel
        ignoreUnknownSignals: true
        function onActiveModuleTypeChanged() {
            if (pane.module && !pane.switching && pane.panel.activeModuleType !== pane.curveType) {
                pane.giveBack()
                pane.lost()
            } else if (!pane.module && !pane.switching && !pane.on && pane.panel.activeModuleType === pane.curveType) {
                pane.gained()
            }
        }
    }

    Rectangle { anchors.fill: parent; color: UICore.Theme.standardBackgroundColor }
    // Nothing of the rows below gets the mouse.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true
        onWheel: function(wheel) { wheel.accepted = true }
    }
    UICore.Text {
        visible: !pane.shown
        anchors.fill: parent
        anchors.margins: 12 * UICore.Theme.guiScaleFactor
        wrapMode: Text.Wrap
        color: UICore.Theme.disabledTextColor
        text: pane.error !== "" ? "The curve editor could not be shown: " + pane.error
                                : "The curve editor is the Timeline panel's own. Open Panels > Timeline once; it can stay a hidden tab."
    }
    Item {
        id: holder
        anchors.fill: parent
        clip: true
        onWidthChanged: pane.place()
        onHeightChanged: pane.place()
    }
}
