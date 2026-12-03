// The "Parameters" tab of the Render Queue: the custom parameters of the entry's composition.
// This is Autograph's own parameter tree, used the way the Render Manager uses it
// (ExportPanel/CompInstancerPropertiesForm.qml); instNode is the render instance's native
// node, handed over by RenderQueue.qml. Values are edited by Autograph's own editors.
import QtQuick
import com.leftangle.AppLib.Delegates 1.0 as AppLib_D

Item {
    id: root
    property QtObject instNode: null

    // Groups start open: there is nothing else on this tab.
    function openAll() {
        if (tree.model && tree.expandRecursively)
            tree.expandRecursively(-1, -1)
    }
    onInstNodeChanged: Qt.callLater(openAll)
    Component.onCompleted: Qt.callLater(openAll)

    AppLib_D.FrontendObjectTreeViewWithoutHeader {
        id: tree
        objectName: "rqParamsTree"
        anchors.fill: parent
        model: root.instNode ? root.instNode.compositionCustomParamsModel : null
        project: null
        showOnlyParamValueEditorHint: true
    }
}
