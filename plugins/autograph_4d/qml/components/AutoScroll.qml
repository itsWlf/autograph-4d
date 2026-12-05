// Scrolls a list while something is dragged near its upper or lower edge (or past it).
// The panel sets `y` (the mouse in the list's coordinates) on every move and `active` while its
// drag runs; after each scroll step `scrolled` is emitted, so that the panel can work out anew
// what is under the mouse (the mouse itself did not move).
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Timer {
    id: t
    property Item list: null
    property real y: 0
    property bool active: false
    signal scrolled()
    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    readonly property real zone: 26 * u
    // pixels per step: slow just inside the edge, faster the further the mouse goes
    readonly property real speed: !list || !active ? 0
        : (y < zone ? -Math.min(36 * u, Math.max(1, (zone - y) * 0.4))
        : (y > list.height - zone ? Math.min(36 * u, Math.max(1, (y - list.height + zone) * 0.4)) : 0))

    interval: 16
    repeat: true
    running: speed !== 0
    onTriggered: {
        var lo = list.originY
        var hi = Math.max(lo, list.originY + list.contentHeight - list.height)
        var to = Math.max(lo, Math.min(hi, list.contentY + speed))
        if (Math.abs(to - list.contentY) < 0.01)
            return
        list.contentY = to
        scrolled()
    }
}
