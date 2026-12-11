// A list in a popup: the dropdown lists and right-click menus of the Outliner, the Sources and
// the Presets panel. One per panel; show() hangs it on an item.
//
// An entry is {id, label, sep, icon, sub, depth, off, checked}:
//   sep    a line (no label) or a heading (label) instead of something to choose
//   icon   an image url; `tintIcons` draws it in the text colour, else in its own colours
//   sub    a list of entries shown BESIDE the list while the mouse rests on the entry, or after
//          a click on it (as the sub-menus of Autograph's own menus). One level only.
//   depth  indent steps
//   off    shown greyed and cannot be chosen
//   checked  a check mark at the right edge (a switch that is on, the current one of a set)
// A list is as wide as its longest label needs (between minWidth and maxWidth).
// `done(id)` is called with the id of the chosen entry, after everything has closed.
// showSticky() opens a list of switches that stays open while its entries are clicked.
//
// Keys, as in Autograph's own menus: Up / Down move a mark over the entries, Enter chooses the
// marked one, Right (or Enter) on an entry with a list beside it goes into that list, Left comes
// back out, Escape closes. Whichever of the two lists has the keyboard, the keys go to key().
//
// The side list is a popup of its own. A press inside it is "outside" for the list it belongs
// to, which therefore closes on that press, before the click has arrived: the side list must
// not close with it. It closes when one of its entries is chosen, on a press elsewhere, or when
// the mouse stays on another entry of the list.
//
// For tests: the entries are named <namePrefix>Menu_<id> and <namePrefix>Sub_<id>. They do not
// exist yet in the turn the popup opens; click one a step later.
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Item {
    id: menu

    property string namePrefix: "menu"
    property real minWidth: 230 * u
    property bool matchParentWidth: false   // at least as wide as the item it hangs on (a dropdown)
    property bool tintIcons: true
    property color lineColor: "#3a3a3a"

    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    readonly property bool opened: mainPopup.visible || sidePopup.visible

    // above: the list opens over its item instead of below it
    function show(item, entries, current, done, above) {
        mainPopup.above = !!above
        mainPopup.parent = item
        mainPopup.entries = entries ? entries : []
        mainPopup.current = current === undefined || current === null ? "" : String(current)
        mainPopup.done = done
        mainPopup.sticky = false
        mainPopup.inSide = false
        mainKeys.reset(mainPopup.current)
        mainPopup.open()
    }

    // A list of switches that stays open: `done(id)` is called on every click and returns the
    // entries as they are now (with their new check marks). A press outside closes it.
    function showSticky(item, entries, done) {
        show(item, entries, "", done, false)
        mainPopup.sticky = true
    }

    // Close the list and its side list.
    function close() {
        sidePopup.close()
        mainPopup.close()
    }

    // True when an entry has an icon, in which case every entry leaves room for one.
    function hasIcons(entries) {
        for (var i = 0; entries && i < entries.length; ++i)
            if (entries[i].icon)
                return true
        return false
    }

    // The width a list needs to show its longest label whole (at most maxWidth)
    property real maxWidth: 380 * u
    UICore.Text { id: fontProbe; visible: false }
    FontMetrics { id: metrics; font: fontProbe.font }
    // The width a list needs for its longest label, with room for a side-list arrow or a check
    // mark.
    function fitWidth(entries, padding) {
        var w = 0
        var sub = false
        for (var i = 0; entries && i < entries.length; ++i) {
            var e = entries[i]
            w = Math.max(w, metrics.advanceWidth(e.label ? String(e.label) : "") + (e.depth ? e.depth * 12 : 0) * u)
            sub = sub || (!!e.sub && e.sub.length > 0) || !!e.checked
        }
        return Math.min(maxWidth, Math.ceil(w) + ((hasIcons(entries) ? 30 : 12) + (sub ? 22 : 12)) * u + 2 * padding)
    }

    component Entry: Rectangle {
        id: le
        required property var modelData
        required property int index
        property bool marked: false         // the current choice of a dropdown, or the open side list
        property bool cursor: false         // the entry the arrow keys are on
        property bool icons: false          // the list has icons: keep their column free
        readonly property bool isSep: !!modelData.sep
        readonly property bool isOff: !!modelData.off
        readonly property bool hasSub: !!modelData.sub && modelData.sub.length > 0
        readonly property bool hovered: leHover.hovered
        readonly property real indent: (modelData.depth ? modelData.depth * 12 : 0) * menu.u
        signal chosen()
        signal released()
        height: isSep ? (modelData.label ? 20 : 7) * menu.u : 22 * menu.u
        color: !isSep && !isOff && (leHover.hovered || cursor) ? UICore.Theme.hoverColor
               : (!isSep && marked ? UICore.Theme.lightBackgroundColor : "transparent")
        HoverHandler { id: leHover }
        Rectangle {
            visible: le.isSep && !le.modelData.label
            anchors.verticalCenter: parent.verticalCenter
            x: 6 * menu.u
            width: parent.width - 12 * menu.u
            height: 1
            color: menu.lineColor
        }
        IconImage {
            visible: !!le.modelData.icon
            x: 9 * menu.u + le.indent
            anchors.verticalCenter: parent.verticalCenter
            source: le.modelData.icon ? le.modelData.icon : ""
            sourceSize: Qt.size(14 * menu.u, 14 * menu.u)
            color: menu.tintIcons ? UICore.Theme.textColor : "transparent"
            opacity: le.isOff ? 0.35 : 1
        }
        UICore.Text {
            anchors.verticalCenter: parent.verticalCenter
            x: (le.isSep ? 6 : (le.icons ? 30 : 12)) * menu.u + le.indent
            width: parent.width - x - (le.hasSub || le.modelData.checked ? 20 : 10) * menu.u
            text: le.modelData.label ? le.modelData.label : ""
            elide: Text.ElideRight
            font.bold: le.isSep
            color: le.isSep || le.isOff ? UICore.Theme.disabledTextColor : UICore.Theme.textColor
        }
        // "this is on": a check mark at the right edge
        Canvas {
            visible: !!le.modelData.checked && !le.isSep
            anchors.right: parent.right
            anchors.rightMargin: 7 * menu.u
            anchors.verticalCenter: parent.verticalCenter
            width: 10
            height: 8
            scale: menu.u
            opacity: le.isOff ? 0.4 : 1
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.strokeStyle = "#e0e0e0"
                ctx.lineWidth = 1.6
                ctx.beginPath()
                ctx.moveTo(1, 4); ctx.lineTo(4, 7); ctx.lineTo(9, 1)
                ctx.stroke()
            }
        }
        // "there is a list beside this": a small triangle at the right edge
        Canvas {
            visible: le.hasSub
            anchors.right: parent.right
            anchors.rightMargin: 7 * menu.u
            anchors.verticalCenter: parent.verticalCenter
            width: 6
            height: 8
            scale: menu.u
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.fillStyle = "#c8c8c8"
                ctx.beginPath()
                ctx.moveTo(0, 0); ctx.lineTo(6, 4); ctx.lineTo(0, 8)
                ctx.closePath()
                ctx.fill()
            }
        }
        MouseArea {
            anchors.fill: parent
            enabled: !le.isSep && !le.isOff
            onClicked: le.chosen()
            onReleased: le.released()
            onCanceled: le.released()
        }
    }

    UICore.Popup {
        id: mainPopup
        objectName: menu.namePrefix + "ListPopup"
        property var entries: []
        property string current: ""
        property var done: null
        property bool above: false
        property bool sticky: false
        property bool inSide: false         // the arrow keys are in the side list
        readonly property bool icons: menu.hasIcons(entries)
        focus: true
        x: above && parent ? Math.min(0, parent.width - width) : 0
        y: !parent ? 0 : (above ? -height - 2 : parent.height + 2)
        width: Math.max(menu.minWidth, menu.matchParentWidth && parent ? parent.width : 0, menu.fitWidth(entries, padding))
        padding: 4 * menu.u
        modal: false
        font: fontProbe.font        // not the font of whatever it hangs on (a toolbar's is larger)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onAboutToShow: sidePopup.close()
        onClosed: { sideOpenTimer.stop(); sideCloseTimer.stop(); inSide = false }

        // An entry was chosen: close both lists, then tell whoever opened the popup.
        function choose(id) {
            var fn = mainPopup.done
            if (mainPopup.sticky) {
                var now = fn ? fn(id) : null
                if (now) {
                    var at = mainKeys.cursor
                    mainPopup.entries = now
                    mainKeys.cursor = at        // the same entry stays marked
                }
                return
            }
            sidePopup.close()
            mainPopup.close()
            if (fn)
                fn(id)
        }

        // The side list: right of the list and level with the entry; left of it when the
        // window has no room on the right, and moved up when it would leave the window below.
        function openSide(entry) {
            sideOpenTimer.stop()
            sideCloseTimer.stop()
            if (!mainPopup.visible || !sidePopup.parent)
                return
            var area = sidePopup.parent
            var q = entry.mapToItem(area, 0, 0)
            var gap = mainPopup.padding - 2 * menu.u
            sidePopup.owner = entry.index
            sidePopup.entries = entry.modelData.sub
            var right = q.x + entry.width + gap
            sidePopup.x = right + sidePopup.width <= area.width ? right : Math.max(0, q.x - gap - sidePopup.width)
            sidePopup.y = Math.max(0, Math.min(q.y - sidePopup.padding, area.height - sidePopup.wantedHeight))
            sidePopup.open()
        }

        // The mouse is over an entry. One with a side list opens it after a short wait; another
        // entry closes an open side list, also after a wait, so that the mouse can travel across
        // other entries on its way into the side list.
        function pointedAt(entry) {
            if (entry.hasSub) {
                sideCloseTimer.stop()
                if (!(sidePopup.visible && sidePopup.owner === entry.index)) {
                    sideOpenTimer.entry = entry
                    sideOpenTimer.restart()
                }
            } else if (!entry.isSep) {
                sideOpenTimer.stop()
                if (sidePopup.visible)
                    sideCloseTimer.restart()
            }
        }

        // A key press in the open list (see the top of the file).
        function key(event) {
            if (inSide && sidePopup.visible) {
                if (event.key === Qt.Key_Left || event.key === Qt.Key_Escape) {
                    inSide = false
                    sidePopup.close()
                    event.accepted = true
                } else {
                    sideKeys.handle(event)
                }
                return
            }
            inSide = false
            var e = mainKeys.current
            var opens = e && e.sub && e.sub.length > 0
            if (opens && (event.key === Qt.Key_Right || event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
                var item = mainView.itemAtIndex(mainKeys.cursor)
                if (item) {
                    openSide(item)
                    inSide = true
                    sideKeys.cursor = -1
                    sideKeys.step(1)
                }
                event.accepted = true
                return
            }
            if (mainKeys.handle(event) && sidePopup.visible && !(mainKeys.current && sidePopup.owner === mainKeys.cursor))
                sidePopup.close()       // the mark moved on: the list beside the old entry goes
        }

        contentItem: ListView {
            id: mainView
            clip: true
            focus: true
            Keys.onShortcutOverride: function(event) {
                event.accepted = mainKeys.owns(event) || event.key === Qt.Key_Left || event.key === Qt.Key_Right
            }
            Keys.onPressed: function(event) { mainPopup.key(event) }
            implicitHeight: Math.min(420 * menu.u, contentHeight)
            model: mainPopup.entries
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: mainView.contentHeight > mainView.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Entry {
                id: mainEntry
                objectName: menu.namePrefix + "Menu_" + modelData.id
                width: mainView.width
                icons: mainPopup.icons
                marked: (String(modelData.id) === mainPopup.current && mainPopup.current !== "")
                        || (hasSub && sidePopup.visible && sidePopup.owner === index)
                cursor: mainKeys.cursor === index && !mainPopup.inSide
                onHoveredChanged: {
                    if (!hovered)
                        return
                    mainPopup.pointedAt(mainEntry)
                    if (!isSep && !isOff) {     // the mouse and the keys move the same mark
                        mainKeys.cursor = index
                        mainPopup.inSide = false
                    }
                }
                onChosen: {
                    if (hasSub)
                        mainPopup.openSide(mainEntry)
                    else
                        mainPopup.choose(modelData.id)
                }
            }
        }
    }

    UICore.Popup {
        id: sidePopup
        objectName: menu.namePrefix + "SubPopup"
        property var entries: []
        property int owner: -1
        readonly property bool icons: menu.hasIcons(entries)
        readonly property real wantedHeight: Math.min(420 * menu.u, sideView.contentHeight) + 2 * padding
        parent: Overlay.overlay
        width: Math.max(150 * menu.u, menu.fitWidth(entries, padding))
        padding: 4 * menu.u
        modal: false
        font: fontProbe.font        // not the font of whatever it hangs on (a toolbar's is larger)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: ListView {
            id: sideView
            clip: true
            // the side list gets the keyboard when it opens: its keys go the same way
            focus: true
            Keys.onShortcutOverride: function(event) {
                event.accepted = sideKeys.owns(event) || event.key === Qt.Key_Left || event.key === Qt.Key_Right
            }
            Keys.onPressed: function(event) { mainPopup.key(event) }
            implicitHeight: Math.min(420 * menu.u, contentHeight)
            model: sidePopup.entries
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: sideView.contentHeight > sideView.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            delegate: Entry {
                objectName: menu.namePrefix + "Sub_" + modelData.id
                width: sideView.width
                icons: sidePopup.icons
                cursor: sideKeys.cursor === index && mainPopup.inSide
                onHoveredChanged: {
                    if (!hovered)
                        return
                    sideCloseTimer.stop()
                    if (!isSep && !isOff) {
                        sideKeys.cursor = index
                        mainPopup.inSide = true
                    }
                }
                onChosen: mainPopup.choose(modelData.id)
                // pressed here and let go elsewhere: the list is gone by now, go as well
                onReleased: if (!hovered && !mainPopup.visible) sidePopup.close()
            }
        }
    }
    ListKeys {
        id: mainKeys
        view: mainView
        entries: mainPopup.entries
        onChosen: function(entry) { mainPopup.choose(entry.id) }
    }
    ListKeys {
        id: sideKeys
        view: sideView
        entries: sidePopup.entries
        onChosen: function(entry) { mainPopup.choose(entry.id) }
    }
    Timer { id: sideOpenTimer; interval: 200; property var entry: null; onTriggered: if (entry) mainPopup.openSide(entry) }
    Timer { id: sideCloseTimer; interval: 350; onTriggered: sidePopup.close() }
}
