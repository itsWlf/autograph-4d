// The Timeline's own right-click menus: read what they hold, run one of their commands.
// The Outliner uses it for its layer menu; the Attributes backend creates one of its own for
// the commands of a parameter's row (Paste (Shared), Unshare, Expose as Composition
// Parameter: run()).
//
// The menus are built in C++. The Timeline's QML sends a right click to
// compositionPanel.onClick(video, button, modifiers, x, y), with the position inside the
// layer tree view; the menu then exists at once as a UICore.Menu named "contextMenu", whose
// model holds the entries (entryID, text, icon, enabled, checkable, checked, kind, entries of a
// sub-menu; trigger() or, for a checkable one, toggle()). A click on a selected row gives the
// menu of that kind of row (layer, parameter) for the whole selection, a click below the rows
// the short one (Paste, Add Layer).
//
// The position has to hit a real row, and a Timeline that is a hidden tab or squeezed to
// nothing has none. So this item is a holder: for the length of one call the Timeline's tree
// view is put into it (the Timeline's own QML places the tree the same way: UICore.Frame sets
// the parent and anchors.fill), which gives the tree a size and rows, and is put back before
// the call returns. The holder is invisible (opacity 0, clipped) and below everything.
//
// Nothing here keeps an object that a native function returned: such an object becomes the QML
// engine's to delete (see OWNERSHIP in SpNativeBridge.qml). itemAtCell gives a delegate, which
// has a parent.
import QtQuick
import QtQuick.Window

Item {
    id: bridge

    property Item timelineItem: null        // the Timeline's CompositionPanelContent item
    readonly property QtObject panel: timelineItem && timelineItem.compositionPanel !== undefined ? timelineItem.compositionPanel : null
    readonly property Item tree: panel && panel.activeLayerStackTreeView ? panel.activeLayerStackTreeView : null
    readonly property bool ready: panel !== null && tree !== null
    property string error: ""               // why the last call gave nothing

    readonly property real restHeight: 3000 // about 150 rows without scrolling
    width: 600
    height: restHeight
    opacity: 0
    clip: true
    z: -1000

    property Item held: null                // the tree view while it is here
    property Item heldParent: null
    property real heldY: 0
    property Item menu: null                // Autograph's menu while it is open
    readonly property bool busy: held !== null || menu !== null

    // The first visible item with this objectName below `top`.
    function findByName(top, name) {
        if (!top)
            return null
        if (top.objectName === name && top.visible)
            return top
        var kids = top.children
        for (var i = 0; kids && i < kids.length; ++i) {
            var hit = findByName(kids[i], name)
            if (hit)
                return hit
        }
        return null
    }

    // Put the Timeline's layer tree into this item, which gives it a size and so rows to click on.
    function borrow() {
        if (held)
            return
        held = tree
        heldParent = held.parent
        heldY = held.contentY
        held.parent = bridge
        held.anchors.fill = bridge
        held.forceLayout()
    }

    // Put the tree back where the Timeline had it, scrolled as it was.
    function giveBack() {
        if (!held)
            return
        try {
            held.parent = heldParent
            held.anchors.fill = heldParent
            held.contentY = heldY
        } catch (e) {
        }
        held = null
        heldParent = null
        height = restHeight
    }

    // A point on the topmost selected row, in the tree's coordinates; null when there is none.
    function rowPoint() {
        var rows = panel.activeLayerStackSelectionModel.selectedRows(0)
        var best = -1
        for (var i = 0; rows && i < rows.length; ++i) {
            var r = held.rowAtIndex(rows[i])
            if (r >= 0 && (best < 0 || r < best))
                best = r
        }
        if (best < 0)
            return null
        var item = held.itemAtCell(Qt.point(0, best))
        if (!item) {
            // further down than the holder is high
            try {
                held.positionViewAtRow(best, TableView.AlignTop)
                held.forceLayout()
                item = held.itemAtCell(Qt.point(0, best))
            } catch (e) {
            }
        }
        return item ? item.mapToItem(held, Math.min(30, item.width / 2), item.height / 2) : null
    }

    // Open Autograph's menu: for the selected layers, or the one of the empty space.
    function open(onLayer) {
        error = ""
        menu = null
        if (!ready) {
            error = "Autograph's Timeline panel is not in the workspace."
            return false
        }
        try {
            borrow()
            var p = null
            if (onLayer) {
                p = rowPoint()
                if (!p) {
                    error = "The Timeline shows no selected row."
                    return false
                }
            } else {
                if (held.contentHeight > height - 40) {     // the rows fill the holder: make room below them
                    height = held.contentHeight + 80
                    held.forceLayout()
                }
                p = Qt.point(30, height - 8)
            }
            panel.onClick(true, Qt.RightButton, Qt.NoModifier, p.x, p.y)
            var win = bridge.Window.window
            menu = win ? findByName(win.contentItem, "contextMenu") : null
            if (!menu)
                error = "Autograph showed no menu."
        } catch (e) {
            error = "" + e
        }
        return menu !== null
    }

    // Close Autograph's menu and give the tree back.
    function close() {
        try {
            if (menu && menu.popup)
                menu.popup.close()
        } catch (e) {
        }
        menu = null
        giveBack()
    }

    // A menu model as a plain list (sub-menus as `kids`); `path` is an entry's place, by index,
    // through the sub-menus.
    function list(model, path) {
        var out = []
        var e = model ? model.entries : null
        for (var i = 0; e && i < e.length && i < 400; ++i) {
            var x = e[i]
            var kids = x.entries !== undefined && x.entries && x.entries.length > 0 ? list(x, path + i + "/") : []
            out.push({ eid: "" + x.entryID, path: path + i, label: "" + x.text,
                       icon: x.icon && x.icon.source ? "" + x.icon.source : "",
                       enabled: x.enabled !== false, checkable: x.checkable === true, checked: x.checked === true,
                       heading: kids.length === 0 && ("" + x.entryID) === "", kids: kids })
        }
        return out
    }

    // The entries of the menu as JSON: [{eid, path, label, icon, enabled, checkable, checked,
    // heading, kids}], "[]" when there is no menu (see `error`).
    function read(onLayer) {
        var out = []
        try {
            if (open(onLayer))
                out = list(menu.model, "")
        } catch (e) {
            error = "" + e
        }
        close()
        return JSON.stringify(out)
    }

    // The first entry with this entryID, sub-menus included.
    function entryById(model, eid) {
        var e = model ? model.entries : null
        for (var i = 0; e && i < e.length && i < 400; ++i) {
            if (("" + e[i].entryID) === eid)
                return e[i]
            if (e[i].entries !== undefined && e[i].entries && e[i].entries.length > 0) {
                var hit = entryById(e[i], eid)
                if (hit)
                    return hit
            }
        }
        return null
    }

    // Run the entry with this entryID, wherever it sits in the menu of the selected rows.
    // Returns "" when it ran, else the reason (also left in `error`).
    function run(onLayer, eid) {
        var why = ""
        try {
            if (open(onLayer)) {
                var x = entryById(menu.model, String(eid))
                if (!x)
                    why = "Autograph's menu has no such command here."
                else if (x.enabled === false)
                    why = "Autograph does not offer this here."
                else if (x.checkable === true)
                    x.toggle()
                else
                    x.trigger()
            } else {
                why = error !== "" ? error : "Autograph showed no menu."
            }
        } catch (e) {
            why = "" + e
        }
        close()
        error = why
        return why
    }

    // Put the Timeline panel into its curve editor (CompositionPanel.CurveEditorModuleType = 1),
    // for the Attributes panel's curve button when no Outliner shows the editor.
    function showCurves() {
        try { if (panel) panel.activeModuleType = 1 } catch (e) { error = "" + e }
    }

    // Run one entry: `path` as read() gave it, `eid` its entryID (checked, the menu may have
    // changed since it was read). True when it was run.
    function trigger(onLayer, path, eid) {
        var ok = false
        try {
            if (open(onLayer)) {
                var parts = String(path).split("/")
                var x = menu.model
                for (var k = 0; k < parts.length && x; ++k)
                    x = x.entries ? x.entries[parseInt(parts[k])] : null
                if (x && ("" + x.entryID) === String(eid) && x.enabled !== false) {
                    if (x.checkable === true)
                        x.toggle()
                    else
                        x.trigger()
                    ok = true
                } else {
                    // say which check failed (missing, another entry at that place, or greyed):
                    // the menu can change between read() and trigger()
                    error = "Autograph's menu does not offer this any more ("
                            + (!x ? "nothing at " + path : ("" + x.entryID) !== String(eid) ? "found " + x.entryID + " at " + path : "greyed") + ")."
                }
            }
        } catch (e) {
            error = "" + e
        }
        close()
        return ok
    }
}
