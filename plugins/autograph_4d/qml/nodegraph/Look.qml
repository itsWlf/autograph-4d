// The panel's own colours. Text and highlight colours outside the graph come from UICore.Theme.
import QtQuick

QtObject {
    readonly property color bar: "#232323"
    readonly property color board: "#0f0f0f"
    readonly property color node: "#313131"
    readonly property color nodeBorder: "#747474"
    readonly property color nodeSelected: "#464d57"
    readonly property color nodeTarget: "#36485f"       // the wire in hand would go there
    readonly property color nodeEdge: "#ffffff"         // of a selected node and of the chosen Graph Out
    readonly property color text: "#e6e6e6"             // names and icons on nodes
    readonly property color textOnLight: "#1c1c1c"
    readonly property color arrow: "#b8323232"
    readonly property color arrowHover: "#565e6a"
    readonly property color arrowOff: "#141414"
    readonly property color arrowBorder: "#5d5d5d"
    readonly property color button: "#444444"
    readonly property color buttonHover: "#505050"
    readonly property color on: "#414877"               // a button that is on
    readonly property color field: "#0a0a0a"
    readonly property color fieldHover: "#1d1d1d"
    readonly property color fieldBorder: "#2c2c2c"
    readonly property color selected: "#183952"         // a row of a list
    readonly property color line: "#3a3a3a"
    readonly property color mapNode: "#6a6a6a"
    readonly property color wire: "#e6e6e6"
    readonly property color accent: "#4d94f5"           // a wire that would connect; what is linked
    readonly property color port: "#48ffffff"           // lets the edge of the node through
    readonly property color portBorder: "#747474"
    readonly property color portHover: "#80ffffff"
    readonly property color iconHover: "#28ffffff"
    readonly property color count: "#40000000"          // behind the number of modifiers
    readonly property color box: "#1a1a1a"              // a modifier on a node, a button beside one
    readonly property color boxHover: "#2e2e2e"
    readonly property color boxOn: "#373737"            // behind the "FX" of a button that is on
    readonly property color boxBorder: "#5d5d5d"
    readonly property color boxIcon: "#b0b0b0"
    readonly property color picked: "#2a5d8c"           // a selected modifier on a node
    readonly property color flask: "#595959"            // the modifiers of the node are shown
    readonly property color flaskHover: "#6a6a6a"
    readonly property color flaskBorder: "#a8a8a8"
    readonly property color dim: "#9a9a9a"
    readonly property color broken: "#e05555"           // the edge of a node that could not be read
    readonly property string icons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    // Autograph's icons and the plug-in's own are drawn in one colour, `ink`; others keep theirs.
    function tint(url, ink) {
        url = "" + url
        return url.indexOf("image://") === 0 || url.indexOf("/icons/ng_") > 0 || url.indexOf("/icon_node_graph.svg") > 0
               ? ink : "transparent"
    }
}
