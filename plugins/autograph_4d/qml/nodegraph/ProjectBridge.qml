// The plug-in's hold on Autograph's own Project panel (driven by ng_native.py):
//   - compositions that are node graphs get an icon of their own there. The panel's model refuses
//     another icon, so the binding of each row's icon is replaced. The view uses its rows again
//     for other items; the new binding looks at whatever item the row shows, so once is enough;
//   - addresses() tells which item each address in a drag's data stands for.
// All items are read as properties of a delegate's `model`. Asking the model with a function
// (itemFromIndex, data) would make the JavaScript engine the owner of the item, which later
// crashes Autograph.
import QtQuick
import QtQml.Models

QtObject {
    id: bridge
    property url graphIcon
    property var graphs: ({})           // {unique name: true}
    property var graphNames: ({})       // {display name: true}, only names no other composition has
    property var views: []              // the views whose rows are looked after

    function iconOf(row) {              // a row of the list
        var m = row.model
        if (!m)
            return ""
        var item = m.projectItem
        return item && graphs[item.uniqueName] ? graphIcon : m.thumbnailSource
    }
    function typeIconOf(cell) {         // a cell of the grid, which knows its item's name only
        return graphNames[cell.name] && ("" + cell.typeIcon).indexOf("/Composition") >= 0 ? graphIcon : cell.typeIcon
    }

    function treatRow(row) {
        if (row.column !== 0 || !row.contentItem || row.contentItem.children.length === 0)
            return
        var label = row.contentItem.children[0]
        if (label.objectName === "ngIcon" || !label.icon)
            return
        label.objectName = "ngIcon"
        label.icon.source = Qt.binding(function() { return bridge.iconOf(row) })
    }
    function treatCell(cell) {
        function look(it) {
            for (var i = 0; i < it.children.length; ++i) {
                var c = it.children[i]
                if (c.objectName === "ngIcon")
                    return true
                if (c.source !== undefined && c.sourceSize !== undefined && "" + c.source === "" + cell.typeIcon) {
                    c.objectName = "ngIcon"
                    c.source = Qt.binding(function() { return bridge.typeIconOf(cell) })
                    return true
                }
                if (look(c))
                    return true
            }
            return false
        }
        look(cell)
    }
    function treat(view) {
        var rows = view && view.contentItem ? view.contentItem.children : []
        for (var i = 0; i < rows.length; ++i) {
            if (rows[i].typeIcon !== undefined) treatCell(rows[i])
            else if (rows[i].model !== undefined) treatRow(rows[i])
        }
    }
    // Look after a list or grid of the Project panel from now on.
    function attach(view) {
        views = views.filter(function(v) { return !!v })
        if (views.indexOf(view) < 0) {
            views.push(view)
            view.contentItem.childrenChanged.connect(function() { Qt.callLater(bridge.treat, view) })
        }
        treat(view)
    }

    // -------------------------------------------------------------- which item is at which address

    property string out: ""
    property var pairs: []
    property Component folder: Component {
        Instantiator {
            id: inst
            property var tree
            property var parentIndex
            model: DelegateModel {
                model: inst.tree
                rootIndex: inst.parentIndex
                delegate: QtObject {
                    required property var model
                    Component.onCompleted: {
                        var item = model.projectItem
                        if (item)
                            bridge.pairs.push(["" + item, "" + item.uniqueName])
                    }
                }
            }
        }
    }
    // out = JSON [[address text, unique name]] of every item in the panel's model
    function addresses(tree) {
        pairs = []
        function walk(parent) {
            var n = tree.rowCount(parent)
            if (n === 0)
                return
            folder.createObject(bridge, { tree: tree, parentIndex: parent }).destroy()
            for (var r = 0; r < n; ++r)
                walk(tree.index(r, 0, parent))
        }
        walk(tree.index(-1, -1))
        out = JSON.stringify(pairs)
        pairs = []
    }
}
