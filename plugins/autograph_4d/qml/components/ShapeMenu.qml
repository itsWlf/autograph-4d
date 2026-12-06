// Autograph's own "add" menu of a Shapes generator's list of shapes (the plus in the Inspector
// and the Timeline: Add Path Group, Add Fill, Add Stroke, Add Shape Group, Add Shape Cloner),
// read here so that the panel can show it in its own list and run the chosen entry.
//
// Autograph fills that menu with  param.populateUIMenuModel(menuEntry)  on the list's Param
// (FrontendObjectItemViews/Param/ShapeGroupParamEditorDelegateChoice.qml). The Param is taken
// from the Inspector's node tree, found as NativeParam.qml finds a node: from the Inspector's
// dock that shows the layer `owner` (of the composition `comp`: layers of two compositions can
// share a unique name), down the `path` (a Param's unique name, or
// "@<unique name>|<display name>" for a generator / modifier on the way).
//
// Only the generator's top list ("content") can be reached like this: the Inspector has no
// nodes for the entries of the list (they are in none of its models; they
// belong to the Timeline's tree). So the panel always reads the top list's menu and, for a
// folder further down, moves what was added into that folder (ap_backend.endShapeAdd).
// When the Inspector is not there or shows another layer, read() returns nothing and the panel
// offers what a script can make.
//
// Never read every property or every model role of Autograph's objects here to find
// something: among them is `plugin`, and reading that from JavaScript crashes Autograph on quit.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Item {
    id: root
    visible: false

    property var docks: []
    property Item host: null
    property QtObject menu: null        // the menu read last; its entries are triggered from it
    property string problem: ""

    Component {
        id: entryComp
        UICore.MenuEntry {}
    }

    // The Inspector's node of the Param at `path` below the layer `owner`, or null.
    function node(owner, path, comp) {
        var dock = null
        for (var k = 0; docks && k < docks.length; ++k) {
            var cand = docks[k]
            if (cand && cand.effect && cand.frontendObjectTreeNode && ("" + cand.effect.uniqueName) === owner
                    && (!comp || !cand.effect.composition || ("" + cand.effect.composition.uniqueName) === comp)) {
                dock = cand
                if (cand.visible)
                    break
            }
        }
        if (!dock || !path || !path.length) {
            problem = "inspector"
            return null
        }
        var n = dock.frontendObjectTreeNode
        for (var i = 0; i < path.length && n; ++i) {
            var s = "" + path[i]
            if (s.charAt(0) === "@") {
                var names = s.substring(1).split("|")
                var c = n.getChildNodeByPathElement(names[0])
                if (!c && names.length > 1 && names[1] !== names[0])
                    c = n.getChildNodeByPathElement(names[1])
                n = c
            } else {
                n = n.getChildParamNode(s)
            }
        }
        if (!n)
            problem = "path"
        return n
    }

    // The entries of the add menu: [{label, arg, sep, enabled, native}], sub-menus flattened
    // into "Menu ▸ Entry". `arg` is the entry's path of indices, for trigger().
    function read(owner, path, comp) {
        var out = []
        problem = ""
        try {
            var n = node(owner, path, comp)
            if (!n)
                return out
            if (!n.param || typeof n.param.populateUIMenuModel !== "function") {
                problem = "no menu"
                return out
            }
            if (menu)
                menu.destroy()
            menu = entryComp.createObject(root)
            n.param.populateUIMenuModel(menu)
            walk(menu, "", "", out)
        } catch (e) {
            problem = "" + e
            out = []
        }
        return out
    }

    // Flatten menu m into out: sub-menus become "Menu ▸ Entry", entries without text become
    // separators, arg is the path of indices ("2/0"). Stops at 200 entries.
    function walk(m, prefix, labelPrefix, out) {
        var list = m && m.entries ? m.entries : []
        for (var i = 0; i < list.length && out.length < 200; ++i) {
            var e = list[i]
            var id = prefix === "" ? "" + i : prefix + "/" + i
            var text = e.text !== undefined ? "" + e.text : ""
            if (e.entries !== undefined && e.entries && e.entries.length > 0)
                walk(e, id, labelPrefix + text + " ▸ ", out)
            else if (text === "")
                out.push({ label: "", arg: "", sep: true })
            else
                out.push({ label: labelPrefix + text, arg: id, sep: false, enabled: e.enabled !== false, native: true })
        }
    }

    // Run the entry with this path of indices. True when it was run.
    function trigger(arg) {
        try {
            var parts = ("" + arg).split("/")
            var x = menu
            for (var k = 0; k < parts.length && x; ++k)
                x = x.entries[parseInt(parts[k])]
            if (x && typeof x.trigger === "function") {
                x.trigger()
                return true
            }
        } catch (e) {
            problem = "" + e
        }
        return false
    }
}
