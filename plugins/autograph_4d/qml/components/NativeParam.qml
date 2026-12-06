// One Param shown with Autograph's own editors (gradient editor, curves, path points, text
// animators...): the Inspector's parameter tree for the sub-tree below that Param.
//
// The model comes from the Inspector itself, so the Inspector must be in the workspace (a
// hidden tab is enough) and must show the same object as this panel:
//   docks  the Inspector's EffectDockContent items  (.effect, .frontendObjectTreeNode); the
//          one whose effect has the unique name `owner` is used
//   host   the Inspector's PropertiesPanelContent   (.project)
//   path   steps from the dock's effect to the Param: a Param's unique name, or
//          "@<unique name>|<display name>" for a generator / modifier on the way
// project.propertiesPanelFrontendObjectTreeUIPool.getOrCreateFormGroupParamQAIM(param, node)
// is what the Inspector calls for a group it opens (PropertiesPanel/FormGroupParamDockContent.qml).
// It lists the CHILDREN of the node, so a Param without child nodes gives no rows (ok = false).
import QtQuick
import QtQuick.Controls
import com.leftangle.AppLib.Delegates 1.0 as AppLib_D

Item {
    id: root

    property var docks: []
    property Item dock: null        // the one in use
    property Item host: null
    property var path: []
    property string owner: ""       // unique name the dock's effect must have
    property int serial: 0          // bumped by the backend when the Inspector was looked up again
    property QtObject treeModel: null
    property string problem: ""
    property bool expandAll: false  // open every group once the rows are there
    readonly property bool ok: treeModel !== null && tree.rows > 0

    implicitHeight: ok ? tree.contentHeight : 0
    visible: ok

    // Find the Inspector's node for this Param and ask Autograph for the model of its sub-tree:
    // pick the dock that shows the right object, then follow `path` down from the dock's node.
    // `problem` says why when it fails.
    function resolve() {
        var found = null
        problem = ""
        try {
            dock = null
            for (var k = 0; docks && k < docks.length; ++k) {
                var cand = docks[k]
                if (cand && cand.effect && cand.frontendObjectTreeNode && ("" + cand.effect.uniqueName) === owner) {
                    dock = cand
                    if (cand.visible)
                        break
                }
            }
            if (!dock || !host || !path || !path.length) {
                problem = "inspector"
            } else {
                var eff = dock.effect, n = dock.frontendObjectTreeNode, proj = host.project
                if (!eff || !n || !proj || ("" + eff.uniqueName) !== owner) {
                    problem = "inspector"
                } else {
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
                    else
                        found = proj.propertiesPanelFrontendObjectTreeUIPool.getOrCreateFormGroupParamQAIM(n.param, n)
                }
            }
        } catch (e) {
            problem = "" + e
        }
        treeModel = found
        if (found && expandAll)
            openTimer.restart()
    }

    // Unfold every group of the embedded tree.
    function openAll() {
        if (tree.model && tree.expandRecursively)
            tree.expandRecursively(-1, -1)
    }

    // Timers of this item instead of Qt.callLater: a delayed call that outlives the item
    // (the row is rebuilt in between) ends in a warning.
    Timer { id: resolveTimer; interval: 0; onTriggered: root.resolve() }
    Timer { id: openTimer; interval: 0; onTriggered: root.openAll() }
    onSerialChanged: resolveTimer.restart()
    onDocksChanged: resolveTimer.restart()
    onOwnerChanged: resolveTimer.restart()
    Component.onCompleted: resolve()

    AppLib_D.FrontendObjectTreeViewWithoutHeader {
        id: tree
        objectName: "nativeParamTree"
        // What the Inspector's own tree carries (PropertiesPanel/PropertiesDockTreeView.qml):
        // rowBackgroundOpacity and propertiesPanel are read by Autograph's delegates;
        // itemOnPressEnabled only mirrors the Inspector's tree.
        property double rowBackgroundOpacity: 1
        property QtObject propertiesPanel: root.dock && root.dock.propertiesPanel !== undefined ? root.dock.propertiesPanel : null
        property bool itemOnPressEnabled: true
        anchors.fill: parent
        model: root.treeModel
        project: root.host && root.host.project !== undefined ? root.host.project : null
        ScrollBar.vertical: null
        bottomMargin: 0
        clipToAncestorFlickables: true
        showHorizSeparationLine: false
    }
}
