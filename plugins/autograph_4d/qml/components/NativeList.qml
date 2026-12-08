// What can be added to a list Param (the inputs of a Switch, the uniform parameters of a
// Shadertoy, warp pins...), and adding it, through Autograph's own Param object.
//
// The scripting API shows such a list as a plain Param: it can list the entries but not make
// one. The Inspector's object for the same Param can: an image list has addImageParam(), a
// list of user parameters has paramTypes and addParam(id), a pin list has addSinglePin()...
// This item finds that object the way NativeParam.qml does (docks, owner, path, serial: see
// there) and offers what it finds:
//   adders   [{id, label}]: one entry per thing that can be added; empty when the Inspector
//            does not show the object, or when the Param is no such list
//   add(id)  adds one; true when the call was made
// The Inspector must be in the workspace (a hidden tab is enough) and show the same object.
import QtQuick

Item {
    id: root
    visible: false

    property var docks: []
    property var path: []
    property string owner: ""
    property int serial: 0
    property var adders: []
    property string problem: ""

    // The Inspector's node of the Param: the dock that shows `owner`, then down `path`.
    function node() {
        var dock = null
        for (var k = 0; docks && k < docks.length; ++k) {
            var cand = docks[k]
            if (cand && cand.effect && cand.frontendObjectTreeNode && ("" + cand.effect.uniqueName) === owner) {
                dock = cand
                if (cand.visible)
                    break
            }
        }
        if (!dock || !path || !path.length)
            return null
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
        return n
    }

    // "addSinglePin" -> "Single Pin"; "addImageParam" -> "Input"
    function labelOf(fn) {
        if (fn === "addImageParam")
            return "Input"
        var s = fn.substring(3).replace(/Param$/, "")
        return s.replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    }

    function resolve() {
        var found = []
        problem = ""
        try {
            var n = node()
            var p = n ? n.param : null
            if (!p) {
                problem = "inspector"
            } else if (p.paramTypes !== undefined && typeof p.addParam === "function") {
                // a list of user parameters: its types, as the Inspector's own button lists them
                for (var i = 0; i < p.paramTypes.length; ++i) {
                    var t = p.paramTypes[i]
                    var id = ("" + t.entryID).length ? "" + t.entryID : "" + t.pluginID
                    var label = ("" + t.labelOverride).length ? "" + t.labelOverride : id
                    found.push({ id: "type:" + id, label: label })
                }
            } else {
                // any other list: its add...() functions that take no argument
                for (var k in p) {
                    if (/^add[A-Z]/.test(k) && k !== "addParam" && typeof p[k] === "function")
                        found.push({ id: "fn:" + k, label: labelOf(k) })
                }
            }
        } catch (e) {
            problem = "" + e
            found = []
        }
        adders = found
    }

    function add(id) {
        try {
            var n = node()
            var p = n ? n.param : null
            if (!p)
                return false
            if (id.indexOf("type:") === 0)
                p.addParam(id.substring(5))
            else if (id.indexOf("fn:") === 0)
                p[id.substring(3)]()
            else
                return false
            return true
        } catch (e) {
            problem = "" + e
            return false
        }
    }

    // A timer of this item instead of Qt.callLater: a delayed call that outlives the item
    // (the row is rebuilt in between) ends in a warning.
    Timer { id: resolveTimer; interval: 0; onTriggered: root.resolve() }
    onSerialChanged: resolveTimer.restart()
    onDocksChanged: resolveTimer.restart()
    onOwnerChanged: resolveTimer.restart()
    onPathChanged: resolveTimer.restart()
    Component.onCompleted: resolve()
}
