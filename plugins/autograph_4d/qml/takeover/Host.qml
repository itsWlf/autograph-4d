// The item ap_takeover.py puts into each of Autograph's own panels (Timeline, Inspector, Project
// panel, Render Manager): it lies over the native panel and shows the plugin's panel for it.
// The native panel stays complete and working below. The "4D" button in the panel's
// tab bar (takeover/TabToggle.qml) and the entries of the menu bar's "4D > Toggle Panels" flip
// between the two views; the small switch in the corner here shows only when the tab bar has none.
//
// Nothing here may throw into the native panel: every call to the hub is guarded, and when
// the hub hands out no backend the host shows nothing at all.
import QtQuick
import QtQuick.Controls
import com.leftangle.UICore 1.0 as UICore

Item {
    id: host
    objectName: "ag4dHost_" + kind
    anchors.fill: parent        // the native panel's root item, once the hub has put it there
    z: 100000

    property string kind: ""
    property Item nativeRoot: null          // the native panel's root item (its engine)
    property QtObject hub: null             // ap_takeover.Hub
    property QtObject backend: null
    property bool classic: false            // true: Autograph's own view shows
    property string failure: ""
    // Names for the tooltips, asked once: a binding that called the hub could run while
    // Autograph quits, when Python is already gone.
    property string panelLabel: ""          // "Outliner"
    property string nativeName: ""          // "Timeline"
    // Whether the tab bar above this panel has the "4D" button (the hub puts it there
    // and bumps tabToggleCheck whenever one was added). Then the corner switch is not needed.
    property int tabToggleCheck: 0
    property bool tabToggle: false
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property bool replaced: backend !== null && !classic
    readonly property Item panelItem: panel.item

    // Each replaced panel flips on its own; the hub only remembers the last choice as what
    // a new panel of the kind starts with.
    function flip() {
        if (!backend)
            return
        classic = !classic
        if (hub)
            hub.rememberClassic(kind, classic)
    }

    // Look up from the native panel to its tab view, then for the switch in that tab bar.
    function findTabToggle() {
        var found = false
        try {
            var view = nativeRoot ? nativeRoot.parent : null
            for (var up = 0; view && up < 12 && ("" + view).indexOf("WorkspacePanelTabView_") !== 0; ++up)
                view = view.parent
            // no tab view above (a floating panel): an ancestor further up must not be
            // searched, it would find the button of another group of panels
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

    Component.onCompleted: {
        try {
            backend = hub.attach(kind, host)
            classic = hub.classic(kind)
            panelLabel = hub.label(kind)
            nativeName = hub.nativeLabel(kind)
            if (backend)
                panel.setSource(hub.panelUrl(kind), { "backend": backend })
            findTabToggle()
        } catch (e) {
            failure = "" + e
            console.warn("Autograph 4D: the " + kind + " host failed: " + e)
        }
    }

    Connections {
        target: host.hub
        function onClassicSet(kind, classic) { if (kind === host.kind) host.classic = classic }
    }

    // Covers the native panel: nothing below is seen, hovered, clicked or scrolled.
    Rectangle {
        anchors.fill: parent
        visible: host.replaced
        color: UICore.Theme.windowBackgroundColor
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
            onWheel: function(wheel) { wheel.accepted = true }
        }
    }

    Loader {
        id: panel
        objectName: "ag4dHostPanel"
        anchors.fill: parent
        visible: host.replaced
        onStatusChanged: if (status === Loader.Error) host.failure = "the panel's QML did not load (see Autograph.log)"
        // A panel that has a bottom bar keeps its right end free for the corner switch, and a
        // panel that cares is told that it sits inside Autograph's own panel.
        onLoaded: {
            if (item && item.cornerInset !== undefined)
                item.cornerInset = Qt.binding(function() { return flipButton.visible ? flipButton.width + 6 * host.u : 0 })
            if (item && item.hosted !== undefined)
                item.hosted = true
        }
    }

    // The panel failed to load: say so, and leave the native panel reachable.
    Rectangle {
        visible: host.replaced && host.failure !== ""
        anchors.fill: parent
        color: "#3a1d1d"
        Text {
            anchors.fill: parent; anchors.margins: 12 * host.u
            color: "#ffb4b4"; wrapMode: Text.Wrap
            text: "Autograph 4D could not show its panel here: " + host.failure + "\n\nUse the 4D button for Autograph's own panel."
        }
    }

    // The switch between the two views, for when the tab bar has none.
    Rectangle {
        id: flipButton
        objectName: "ag4dFlip_" + host.kind
        visible: host.backend !== null && !host.tabToggle
        z: 10
        anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.rightMargin: 3 * host.u; anchors.bottomMargin: 3 * host.u
        width: 26 * host.u; height: 15 * host.u; radius: 3 * host.u
        color: host.classic ? UICore.Theme.windowBackgroundColor : UICore.Theme.highlightColor
        border.width: 1; border.color: "#000000"
        opacity: flipHover.hovered ? 1.0 : 0.45
        Text {
            anchors.centerIn: parent
            text: "4D"
            color: host.classic ? UICore.Theme.disabledTextColor : "#ffffff"
            font.family: UICore.Theme.guiMainFont.family
            font.pixelSize: 10 * host.u; font.bold: true
        }
        // A MouseArea, not a TapHandler: over Autograph's own view the items below would take
        // the press, and a tap handler then gives up.
        MouseArea {
            id: flipHover
            readonly property bool hovered: containsMouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: host.flip()
        }
        UICore.ToolTip {
            visible: flipHover.hovered; delay: 500
            text: host.classic
                  ? "Show the Autograph 4D " + host.panelLabel + " panel here"
                  : "Show Autograph's own " + host.nativeName + " here"
        }
    }
}
