// The window that asks which composition a new node graph layer is made from.
import QtQuick
import com.leftangle.UICore 1.0 as UICore

Window {
    id: root
    required property QtObject backend
    readonly property real u: UICore.Theme.guiScaleFactor
    objectName: "ngPicker"
    title: "New Node Graph Layer"
    flags: Qt.Dialog | Qt.WindowStaysOnTopHint
    width: 360 * u; height: 420 * u
    color: look.bar
    Look { id: look }

    // A click anywhere else takes the focus away, and the window goes.
    onActiveChanged: if (!active) close()

    function ask() {
        list.entries = JSON.parse(backend.compositions() || "[]")
        show()
        raise()
        requestActivate()
        list.start()
    }

    UICore.Text {
        id: heading
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 * root.u }
        wrapMode: Text.Wrap
        text: "Start with an empty graph, or choose a composition to open as one. "
              + "The graph works on a copy, so the composition stays as it is."
    }
    ChoiceList {
        id: list
        objectName: "ngPickerList"
        anchors { left: parent.left; right: parent.right; top: heading.bottom; bottom: parent.bottom; margins: 12 * root.u }
        placeholder: "Search compositions"
        emptyText: "No composition in this project"
        onChosen: function(id) { root.close(); root.backend.create(id) }
        onCancelled: root.close()
    }
}
