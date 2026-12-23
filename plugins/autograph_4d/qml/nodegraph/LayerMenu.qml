// Adds "Node Graph..." to the menu of the Timeline's new-layer button (called by ng_plugin.py's scan).
import QtQuick
import com.leftangle.UICore 1.0 as UICore

QtObject {
    id: root
    required property QtObject backend
    readonly property string entry: "com.wolfnimations.nodegraph.newLayer"
    property Component maker: Component {
        UICore.MenuActionEntry {
            entryID: root.entry
            text: "Node Graph..."
            icon.source: Qt.resolvedUrl("../../icon_node_graph.svg")
            onTriggered: root.backend.askForComposition()
        }
    }

    function extend(button) {
        var menu = button.model
        if (!menu || menu.entries.length === 0)
            return
        for (var i = 0; i < menu.entries.length; ++i)
            if (menu.entries[i].entryID === entry)
                return
        menu.insertEntry(1, maker.createObject(menu))     // below the empty layer
    }
}
