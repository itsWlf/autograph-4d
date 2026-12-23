// The buttons around the node that the mouse is on. They keep their size at every zoom, so they
// lie over the graph and not in it. A click works on all selected nodes when the node is one of
// them.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore

Item {
    id: tools
    required property Item graphView        // Main.qml's root
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property string uid: graphView.hovered
    readonly property var n: graphView.nodeById[uid] || null
    readonly property string kind: n ? n.kind : ""
    readonly property bool holdsMods: !!n && kind !== "fx" && kind !== "output"

    readonly property rect box: graphView.onScreen(uid)
    readonly property real portRoom: 8 * graphView.zoom * u     // the ports stick out that far

    visible: !!n && !graphView.dragging && !graphView.inHand && !graphView.tagDrag

    function act(what, on) { graphView.backend.switchNodes(what, JSON.stringify(graphView.affected(uid)), on) }

    Look { id: look }
    component Box: Rectangle {
        id: button
        property string icon
        property string text
        property string tip
        property bool lit: false
        property bool dim: false
        property bool soft: false       // grey instead of white
        property color litColor: UICore.Theme.mainYellowColor
        signal clicked()
        width: 25 * tools.u; height: 25 * tools.u
        radius: 1 * tools.u
        color: area.containsMouse ? look.boxHover : look.box
        border.width: 1
        border.color: lit ? litColor : look.boxBorder
        IconImage {
            anchors.centerIn: parent
            visible: button.icon !== ""
            width: 16 * tools.u; height: 16 * tools.u
            sourceSize: Qt.size(width, height)
            source: button.icon
            color: button.lit ? button.litColor : button.soft ? look.boxIcon : look.nodeEdge
            opacity: button.dim ? 0.4 : 1
        }
        Rectangle {
            anchors { fill: parent; margins: 3 * tools.u }
            visible: button.text !== "" && !button.dim
            radius: 3 * tools.u
            color: look.boxOn
        }
        UICore.Text {
            anchors.centerIn: parent
            visible: button.text !== ""
            text: button.text
            color: look.text
            opacity: button.dim ? 0.4 : 1
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            onClicked: button.clicked()
        }
        UICore.ToolTip {
            visible: area.containsMouse
            text: button.tip
            delay: 600
        }
    }

    Row {
        id: above
        x: tools.box.x
        y: tools.box.y - height - tools.portRoom - 2 * tools.u
        spacing: 2 * tools.u
        visible: tools.kind !== "output"
        Box {
            objectName: "ngEye"
            icon: look.icons + (tools.n && tools.n.off ? "Layer/Visibility_OFF" : "Layer/Visibility")
            dim: !!tools.n && tools.n.off
            readonly property bool passes: ["fx", "adjust", "transform"].indexOf(tools.kind) >= 0
            tip: tools.n && tools.n.off ? "Show" : "Hide" + (passes ? ": the picture passes through unchanged" : "")
            onClicked: tools.act("visible", tools.n.off)
        }
        Box {
            objectName: "ngSolo"
            icon: look.icons + (tools.n && tools.n.solo ? "Layer/Solo_ON" : "Layer/Solo")
            lit: !!tools.n && tools.n.solo
            soft: true
            dim: !lit
            tip: "Solo: the graph puts out only the soloed nodes"
            onClicked: tools.act("solo", !tools.n.solo)
        }
        Box {
            id: linkBox
            objectName: "ngLink"
            visible: tools.kind === "folder"
            icon: Qt.resolvedUrl("../icons/ng_link.svg")
            lit: !!tools.n && tools.n.links > 1
            litColor: look.accent
            soft: true
            tip: !lit ? "Link to another node folder"
                 : tools.n.links + " nodes are linked as \"" + tools.n.title + "\"\nLink to another folder, or release the link"
            onClicked: tools.graphView.askBelow(linkBox, "folders", tools.uid)
        }
    }
    Row {
        id: below
        x: tools.box.x
        y: tools.box.y + tools.box.height + tools.portRoom + 2 * tools.u
        spacing: 2 * tools.u
        visible: tools.holdsMods
        Box {
            id: plug
            objectName: "ngPlug"
            visible: tools.kind === "layer"
            icon: look.icons + "Params/Link_OFF"
            soft: true
            tip: "Choose another generator or source"
            onClicked: tools.graphView.askBelow(plug, "source", tools.uid)
        }
        Box {
            objectName: "ngFlask"
            icon: look.icons + "Params/Modifiers_Button"
            lit: !!tools.n && tools.n.open
            litColor: look.nodeEdge
            soft: true
            tip: tools.n && tools.n.open ? "Show only the number of modifiers" : "Show the modifiers on the node"
            onClicked: tools.act("open", !tools.n.open)
        }
        Box {
            objectName: "ngFx"
            text: "FX"
            dim: !!tools.n && tools.n.mods.length > 0 && !tools.n.fx
            tip: "Switch all modifiers of the node off or on"
            onClicked: tools.act("fx", !tools.n.fx)
        }
    }
    // The node keeps its buttons while the mouse is on them, or on the way to them.
    HoverHandler { parent: above; margin: 8 * tools.u; onHoveredChanged: tools.graphView.hoverTools(hovered) }
    HoverHandler { parent: below; margin: 8 * tools.u; onHoveredChanged: tools.graphView.hoverTools(hovered) }
}
