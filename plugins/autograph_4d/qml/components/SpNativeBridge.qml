// Everything the Sources panel takes from Autograph's own Project panel.
//
// The Python API can list, create, rename and remove project items, but it cannot move an item
// to another folder, duplicate one, tell an item's type or size, or start a drag the Timeline
// accepts. The Project panel can. Its QML item (class ProjectPanelContent) is found by
// sp_backend.py and handed over as `content`; this object, created from Python with
// QQmlComponent, is the only place that touches it. Python calls a function with
// QMetaObject.invokeMethod and reads the answer from `out`.
//
// What the content item offers (from its meta object):
//   content.projectPanel                  LA_1_0::ProjectPanel: the invokables used below
//   content.projectItemTreeModel          every project item; itemFromIndex(index)
//   content.projectItemTreeProxyModel     the same, filtered and sorted, as the tree shows it
//   content.projectItemTreeSelectionModel the tree's selection (on the proxy)
// Columns 1.. of a row hold Type, File Size, Start TC, End TC, Duration, Resolution,
// Framerate... as text, read through the "name" role like the native delegate does.
//
// Two things are taken from the Project panel's menus:
//   - its "Import Files" button (objectName importButton) has a model of menu entries, one
//     per kind of import; an entry has entryID, text, icon and trigger();
//   - its right-click menu is built in C++ by projectPanel.handleRightPress(view, item,
//     rowItem) and shown as a UICore.Menu with objectName "contextMenu" whose model holds
//     the entries. Commands that exist only there ("Create Composition from EXR passes",
//     entryID createCompFromEXR) are run by opening that menu, triggering the entry and
//     closing it again, all in one call. The full menu needs a row item; any item does.
import QtQuick
import QtQuick.Window
import QtQml.Models
import com.leftangle.AppLib 1.0 as AppLib

QtObject {
    id: bridge

    property Item content: null
    readonly property QtObject pp: content && content.projectPanel !== undefined ? content.projectPanel : null
    readonly property QtObject proj: pp && pp.project !== undefined ? pp.project : null
    readonly property QtObject treeModel: content && content.projectItemTreeModel !== undefined ? content.projectItemTreeModel : null
    readonly property QtObject treeProxy: content && content.projectItemTreeProxyModel !== undefined ? content.projectItemTreeProxyModel : null
    readonly property QtObject treeSel: content && content.projectItemTreeSelectionModel !== undefined ? content.projectItemTreeSelectionModel : null
    readonly property bool ready: pp !== null && proj !== null && treeModel !== null

    // role numbers of the tree model, set by Python from roleNames()
    property int nameRole: 266
    property int pluginRole: 258
    property int iconRole: 259

    // The Project panel's thumbnail of one item, for components/SpPreview.qml (see thumb()).
    property var treeRoles: ({})    // role name -> number, of the tree's and the grid view's model,
    property var gridRoles: ({})    // set by Python
    property bool thumbReady: false
    property var thumbSource        // a path, or Autograph's own "draw this composition" value
    property string thumbColorspace: ""
    property string thumbDisplay: "default"
    property string thumbView: "sRGB"
    property bool thumbCorrected: false
    property QtObject thumbEffect: null     // says when its picture is out of date (mustRefreshViews)
    property int thumbSerial: 0             // counts up with every new thumbnail

    property var found: ({})        // unique name -> the QML-side ProjectItem
    property var ids: ({})          // "<internalId>:<row>" of an item's index in the tree model -> unique name
    property QtObject picked: null  // see pick()
    property string out: ""

    // OWNERSHIP. treeModel.itemFromIndex() is a function call, and an object that a function
    // hands to JavaScript becomes the JavaScript engine's to delete once nothing here refers to
    // it any more (the items have no QObject parent). Autograph still uses them: an item that
    // was removed stays alive for undo. A garbage collection then deleted it under Autograph,
    // which crashed on quit, at random (QQmlEngine.objectOwnership reports JavaScriptOwnership
    // for every item). So:
    //   - scan() is the only place that calls itemFromIndex, and it keeps every item in `found`;
    //   - right after a scan Python sets each new item to CppOwnership (sp_backend._pin, which
    //     reads the object through pick());
    //   - selected() looks rows up in `ids` instead of asking for the item.
    function pick(u) { picked = u !== "" && found[u] ? found[u] : null }

    function item(u) { return u === "" ? (proj ? proj.rootItem : null) : (found[u] ? found[u] : null) }

    // Every project item: [{u, name, parent, ptr, plugin, icon, cols: [type, size, ...]}] in
    // the model's own order. `ptr` is the object's address as QML prints it; the drag data of
    // the Project panel is made of those addresses (see sp_backend.drag_bytes).
    function scan() {
        var list = []
        var map = ({})
        var keys = ({})
        // Go through the Project panel's model below `parent` and note each item: its type, icon,
        // columns and address.
        function walk(parent, pu) {
            var n = treeModel.rowCount(parent)
            var nc = treeModel.columnCount(parent)
            for (var r = 0; r < n; ++r) {
                var idx = treeModel.index(r, 0, parent)
                var it = treeModel.itemFromIndex(idx)
                if (!it)
                    continue
                var u = "" + it.uniqueName
                map[u] = it
                keys[idx.internalId + ":" + r] = u
                var cols = []
                for (var c = 1; c < nc; ++c) {
                    var v = treeModel.data(treeModel.index(r, c, parent), nameRole)
                    cols.push(v === undefined || v === null ? "" : "" + v)
                }
                list.push({ u: u, name: "" + it.displayName, parent: pu, ptr: "" + it,
                            plugin: "" + treeModel.data(idx, pluginRole), icon: "" + treeModel.data(idx, iconRole), cols: cols })
                walk(idx, u)
            }
        }
        try {
            if (ready)
                walk(treeModel.index(-1, -1), "")
            found = map
            ids = keys
            out = JSON.stringify(list)
        } catch (e) {
            out = JSON.stringify([{ err: "" + e }])
        }
    }

    function noThumb() {
        thumbReady = false
        thumbEffect = null
        thumbSource = undefined
        out = ""
    }

    // Look up the thumbnail of item u (in folder parentU). The tree's model says whether there is
    // one to draw and in which colour space; its source only comes from the grid view's model,
    // which lists nothing but the folder the Project panel is in. So for footage elsewhere the
    // file's path is used (that is what the grid model gives for footage), and for a composition
    // elsewhere the Project panel goes into that folder and back within this call.
    function thumb(u, parentU, path) {
        noThumb()
        try {
            var it = item(u)
            var grid = content ? content.projectItemGridModel : null
            if (!it || u === "" || !grid)
                return
            var idx = treeModel.indexFromItem(it, 0)
            function role(name, other) {
                var v = treeRoles[name] === undefined ? undefined : treeModel.data(idx, treeRoles[name])
                return v === undefined || v === null ? other : v
            }
            if (!idx.valid || role("thumbnailProvider", 0) !== AppLib.ProjectItemGridModel.GraphRender)
                return
            function fromGrid() {
                var g = grid.indexFromItem(it, 0)
                return g.valid ? grid.data(g, gridRoles.thumbnailSource) : undefined
            }
            var src = fromGrid()
            if (src === undefined && path !== "")
                src = path
            if (src === undefined) {
                var folder = item(parentU)
                if (!folder)
                    return
                pp.goTo(folder)
                try { src = fromGrid() } finally { if (pp.canGoBack) pp.goBack(); else pp.resetCurrentItem() }
            }
            if (src === undefined || src === null)
                return
            thumbColorspace = "" + role("thumbnailInputColorspace", "")
            thumbView = "" + role("thumbnailViewName", "sRGB")
            thumbDisplay = "" + role("thumbnailDisplayName", "default")
            thumbCorrected = !!role("thumbnailCCEnabled", false)
            thumbEffect = it.internalEffect !== undefined ? it.internalEffect : null
            thumbSource = src
            ++thumbSerial
            thumbReady = true
            out = "ok"
        } catch (e) {
            noThumb()
            out = "ERR " + e
        }
    }

    // Move items into a folder ("" = the project's root), the way a drop in the Project panel
    // does. b64: the drag data. Answers "true" when Autograph took the drop.
    function moveTo(b64, targetU) {
        out = "false"
        try {
            var target = item(targetU)
            if (!target)
                return
            var ok = pp.projectItemAcceptsDragDrop(target, pp, b64, false)
            if (ok)
                ok = pp.projectItemAcceptsDragDrop(target, pp, b64, true)
            pp.onDragEnded()
            out = "" + ok
        } catch (e) {
            out = "ERR " + e
        }
    }

    // Make these items the Project panel's selection (so that the Inspector, the Attributes
    // panel and the panel's own commands act on them). clickU: an item to "click" as well.
    function selectItems(listJson, clickU) {
        out = ""
        try {
            var names = JSON.parse(listJson)
            treeSel.clearSelection()
            var n = 0
            for (var i = 0; i < names.length; ++i) {
                var it = found[names[i]]
                if (!it)
                    continue
                var idx = treeModel.indexFromItem(it, 0)
                var pidx = treeProxy ? treeProxy.mapFromSource(idx) : idx
                if (pidx.valid) {
                    treeSel.select(pidx, ItemSelectionModel.Select | ItemSelectionModel.Rows)
                    ++n
                }
            }
            if (clickU !== "" && found[clickU])
                pp.handleClickOnProjectItem(found[clickU])
            out = "" + n
        } catch (e) {
            out = "ERR " + e
        }
    }

    // Unique names of what is selected in the Project panel's tree. An item the last scan did
    // not see is left out until the next one (see OWNERSHIP above for why it is not asked for).
    function selected() {
        var list = []
        try {
            var rows = treeSel.selectedRows(0)
            for (var i = 0; i < rows.length; ++i) {
                var idx = treeProxy ? treeProxy.mapToSource(rows[i]) : rows[i]
                var u = ids[idx.internalId + ":" + idx.row]
                if (u !== undefined)
                    list.push(u)
            }
        } catch (e) {
        }
        out = JSON.stringify(list)
    }

    function duplicate() { try { pp.duplicateSelectedProjectItems(); out = "ok" } catch (e) { out = "ERR " + e } }
    function removeSelected() { try { pp.removeSelectedProjectItems(); out = "ok" } catch (e) { out = "ERR " + e } }
    function importMedia() { try { pp.importMediaAction(); out = "ok" } catch (e) { out = "ERR " + e } }
    function doubleClick(u) { try { if (found[u]) pp.handleDoubleClickOnProjectItem(found[u]); out = "ok" } catch (e) { out = "ERR " + e } }

    // The first item with this objectName below `top`.
    function findByName(top, name) {
        if (!top)
            return null
        if (top.objectName === name)
            return top
        var kids = top.children
        for (var i = 0; kids && i < kids.length; ++i) {
            var hit = findByName(kids[i], name)
            if (hit)
                return hit
        }
        return null
    }

    // The entry with this entryID in a menu model, sub-menus included.
    function findEntry(model, id) {
        for (var i = 0; model && model.entries && i < model.entries.length; ++i) {
            var e = model.entries[i]
            if ("" + e.entryID === id)
                return e
            var hit = e.entries && e.entries.length ? findEntry(e, id) : null
            if (hit)
                return hit
        }
        return null
    }

    // The kinds of import the Project panel offers: [{id, label, icon}].
    function importEntries() {
        var list = []
        try {
            var btn = findByName(content, "importButton")
            var m = btn ? btn.model : null
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if (("" + e.entryID) !== "" && ("" + e.text) !== "")
                    list.push({ id: "" + e.entryID, label: "" + e.text, icon: e.icon ? "" + e.icon.source : "" })
            }
        } catch (e2) {
        }
        out = JSON.stringify(list)
    }

    // Open the import dialog of one kind (an id from importEntries). The dialog is Autograph's.
    function importAs(id) {
        out = "no entry"
        try {
            var btn = findByName(content, "importButton")
            var e = btn ? findEntry(btn.model, id) : null
            if (e) {
                out = "ok"
                e.trigger()
            }
        } catch (e2) {
            out = "ERR " + e2
        }
    }

    // Run a command of the Project panel's right-click menu on one item (see the top of this
    // file). Answers "ok", "no menu" or "no entry".
    function contextAction(u, id) {
        out = "no menu"
        var menu = null
        try {
            var it = found[u]
            if (!it)
                return
            pp.handleRightPress(content, it, content)
            var win = content.Window.window
            menu = win ? findByName(win.contentItem, "contextMenu") : null
            if (!menu)
                return
            var e = findEntry(menu.model, id)
            out = e && e.enabled !== false ? "ok" : "no entry"
            if (out === "ok")
                e.trigger()
        } catch (e2) {
            out = "ERR " + e2
        }
        try {
            if (menu && menu.popup)
                menu.popup.close()
        } catch (e3) {
        }
    }

    // Files dropped from the system's file manager. drop = false only asks.
    function importUrls(urls, targetU, drop) {
        out = "false"
        try {
            var target = item(targetU)
            if (target)
                out = "" + pp.importFilesFromUrls(urls, target, drop)
        } catch (e) {
            out = "ERR " + e
        }
    }
}
