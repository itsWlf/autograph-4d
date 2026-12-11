// Arrow keys and Enter for a list in a popup, as in Autograph's own menus: Up / Down move a
// marked entry over the ones that can be chosen (lines, headings and greyed entries are
// skipped; the ends wrap around), Home / End go to the first / last, Enter chooses.
//
// The list keeps the keyboard itself (its popup has `focus: true`, the ListView too) and hands
// every key press to handle(); its delegates draw the entry at `cursor` like a hovered one.
import QtQuick

QtObject {
    id: keys

    property var view: null             // the ListView, to keep the marked entry in sight
    property var entries: []            // the list's entries (a JS array)
    // whether an entry can be chosen
    property var usable: function(e) { return !e.sep && !e.off && e.enabled !== false }
    property int cursor: -1             // index of the marked entry; -1: none yet
    signal chosen(var entry, int index)

    // Nothing marked, or the entry with this id.
    function reset(currentId) {
        cursor = -1
        if (currentId === undefined || currentId === null || String(currentId) === "")
            return
        for (var i = 0; entries && i < entries.length; ++i) {
            if (String(entries[i].id) === String(currentId) && usable(entries[i])) {
                cursor = i
                break
            }
        }
    }

    function step(d) {
        var n = entries ? entries.length : 0
        var i = cursor
        for (var c = 0; c < n; ++c) {
            i = i < 0 || i >= n ? (d > 0 ? 0 : n - 1) : (i + d + n) % n
            if (usable(entries[i])) {
                cursor = i
                if (view)
                    view.positionViewAtIndex(i, ListView.Contain)
                return true
            }
        }
        return false
    }

    readonly property var current: cursor >= 0 && entries && cursor < entries.length ? entries[cursor] : null

    // The keys this takes (for Keys.onShortcutOverride, so that a shortcut on the same key
    // does not win).
    function owns(event) {
        return event.key === Qt.Key_Up || event.key === Qt.Key_Down || event.key === Qt.Key_Home || event.key === Qt.Key_End
               || event.key === Qt.Key_Return || event.key === Qt.Key_Enter
    }

    // Handle a key press; true when it was taken.
    function handle(event) {
        if (event.key === Qt.Key_Down) {
            step(1)
        } else if (event.key === Qt.Key_Up) {
            step(-1)
        } else if (event.key === Qt.Key_Home) {
            cursor = -1
            step(1)
        } else if (event.key === Qt.Key_End) {
            cursor = -1
            step(-1)
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (!current)
                return false
            chosen(current, cursor)
        } else {
            return false
        }
        event.accepted = true
        return true
    }
}
