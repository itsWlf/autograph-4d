// One row of the Selection Overview's layer tree (ap_backend "treeModel").
//   tlayer  a selected layer: name, quick-add generator, then the Outliner's switches (blend
//           icon, mode + opacity box, 2D / 3D, eye, solo, lock) and the number
//   tslot   Source / Mask / Transform (and a modifier's image inputs): generator input on the
//           left, the applied modifiers as tags, FX toggle and the add-modifier button on the right
//   effect  a modifier applied to the slot above, with its own FX toggle
//   tparam  another value of the layer that has a generator or modifiers ("Other")
//   tgroup  the "Other" heading
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore

Item {
    id: t

    required property var row
    required property var st
    required property bool rowHidden

    property QtObject backend: null
    property var panel: null

    readonly property real u: UICore.Theme.guiScaleFactor   // Preferences > UI scale
    readonly property string kind: row && row.kind ? row.kind : ""
    readonly property int depth: row && row.depth ? row.depth : 0
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"
    readonly property bool hasGen: !!(st && st.gen)
    readonly property bool hasMods: !!(st && (st.nmods > 0 || (st.nmods < 0 && st.driven && !hasGen)))
    readonly property bool wide: width > 430 * u
    // x of the vertical divider between the name column and the tag column (Main.qml drags it)
    readonly property real splitX: panel ? panel.treeSplitX : 170 * u

    width: ListView.view ? ListView.view.width - ListView.view.rightMargin : 200
    height: rowHidden ? 0 : (kind === "tlayer" ? 28 : 24) * u
    visible: !rowHidden

    Rectangle {
        anchors.fill: parent
        visible: t.kind === "tlayer"
        color: t.st && t.st.primary ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(1, 1, 1, 0.04)
        Rectangle { width: parent.width; height: 1; color: Qt.rgba(0, 0, 0, 0.5) }
    }

    // The names | tags divider, drawn by every row that is not a layer strip (Main.qml only
    // has the handle that drags it).
    Rectangle {
        visible: t.kind !== "tlayer" && !t.rowHidden
        x: Math.round(t.splitX)
        width: Math.max(1, Math.round(t.u))
        height: parent.height
        color: Qt.rgba(1, 1, 1, 0.16)
    }

    // A selected modifier's own row
    Rectangle {
        anchors.fill: parent
        visible: t.kind === "effect" && !!(t.st && t.st.selected)
        color: t.panel ? t.panel.selectColor : "#183952"
    }

    // Behind everything on a row that is not a layer strip: a click on a modifier's row selects
    // it (Ctrl adds), a click elsewhere clears the tag selection, a drag draws a rectangle that
    // selects tags.
    MouseArea {
        anchors.fill: parent
        enabled: t.kind !== "tlayer" && !t.rowHidden && !!t.panel
        preventStealing: true
        onPressed: function(mouse) {
            t.panel.tagMarqueeBegin(t, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
        }
        onPositionChanged: function(mouse) { if (pressed) t.panel.tagMarqueeMove(t, mouse.x, mouse.y) }
        onReleased: function(mouse) {
            var ctrl = (mouse.modifiers & Qt.ControlModifier) !== 0
            if (t.panel.tagMarqueeEnd())
                return
            if (t.kind === "effect")
                t.backend.selectEffectRow(t.row.id, ctrl)
            else if (!ctrl)
                t.backend.clearTagSelection()
        }
        onCanceled: t.panel.tagMarqueeEnd()
    }

    // The tags of this row (and a modifier's own row) that a rectangle covers; the rectangle
    // is given in ``item``'s coordinates. A flat list: row id, dimension, index, row id, ...
    property Item tagsRow: null

    // What of this row a selection rectangle covers (given in `item`'s coordinates): its tags, or
    // for a modifier's own row the modifier. A flat list of row id, dimension, index, repeated.
    function picksIn(item, x0, y0, x1, y1) {
        var out = []
        if (rowHidden || !row)
            return out
        if (kind === "effect") {
            // its name side only: a rectangle over the tag column is about tags
            var a = t.mapToItem(item, 0, 0)
            if (row.effKind === "mod" && a.y < y1 && a.y + height > y0 && a.x < x1 && a.x + splitX > x0)
                out.push(row.owner, row.dim, row.index)
            return out
        }
        if (!tagsRow || !st || !st.tags)
            return out
        var kids = tagsRow.children
        for (var i = 0; i < kids.length; ++i) {
            var c = kids[i]
            if (!c.isTag || c.x + c.width > tagsRow.width + 1)
                continue
            var q = c.mapToItem(item, 0, 0)
            if (q.x < x1 && q.x + c.width > x0 && q.y < y1 && q.y + c.height > y0)
                out.push(row.id, c.tagData.dim, c.tagData.index)
        }
        return out
    }

    Loader {
        anchors.fill: parent
        active: !t.rowHidden
        sourceComponent: t.kind === "tlayer" ? layerComp
                       : t.kind === "effect" ? effectComp
                       : t.kind === "tgroup" ? groupComp
                       : slotComp
    }

    // Tags: the icons of the applied modifiers. Click one to select it and open it in the
    // Properties; Ctrl + click adds one; a drag draws a rectangle. Delete removes the selected.
    // The Repeater counts the tags and each one looks its data up, so that a change of state
    // (a tag becoming selected) does not make them anew under the mouse.
    component Tags: Row {
        id: tagsRoot
        spacing: 2 * t.u
        clip: true
        Component.onCompleted: t.tagsRow = tagsRoot
        Repeater {
            model: t.st && t.st.tags ? t.st.tags.length : 0
            Rectangle {
                id: tag
                required property int index
                readonly property bool isTag: true
                readonly property var tagData: t.st && t.st.tags && index < t.st.tags.length ? t.st.tags[index] : ({})
                readonly property bool selected: !!tagData.selected
                objectName: "tag_" + t.row.id + "_" + index
                width: 20 * t.u
                height: 18 * t.u
                radius: 3
                color: selected ? (tagHover.hovered ? Qt.lighter(UICore.Theme.highlightColor, 1.15) : UICore.Theme.highlightColor)
                                : (tagHover.hovered ? Qt.lighter(t.panel ? t.panel.controlColor : "#3a3a3a", 1.4)
                                                    : (t.panel ? t.panel.controlColor : "#3a3a3a"))
                border.width: selected ? 1 : 0
                border.color: Qt.rgba(1, 1, 1, 0.55)
                MouseArea {
                    anchors.fill: parent
                    preventStealing: true
                    onPressed: function(mouse) {
                        t.panel.tagMarqueeBegin(tag, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
                    }
                    onPositionChanged: function(mouse) { if (pressed) t.panel.tagMarqueeMove(tag, mouse.x, mouse.y) }
                    onReleased: function(mouse) {
                        if (!t.panel.tagMarqueeEnd())
                            t.backend.selectTag(t.row.id, tag.tagData.dim, tag.tagData.index,
                                                (mouse.modifiers & Qt.ControlModifier) !== 0)
                    }
                    onCanceled: t.panel.tagMarqueeEnd()
                }
                IconImage {
                    anchors.centerIn: parent
                    source: tag.tagData.icon ? tag.tagData.icon : t.appIcons + "Params/Modifiers_Button"
                    sourceSize: Qt.size(14 * t.u, 14 * t.u)
                    color: "transparent"
                    opacity: tag.tagData.enabled === false ? 0.4 : 1
                }
                HoverHandler { id: tagHover }
                UICore.ToolTip {
                    visible: tagHover.hovered && !t.panel.tagMarquee
                    text: (tag.tagData.name ? tag.tagData.name : "") + "\nClick: select it and show its properties\nCtrl + click or drag a rectangle: select several\nDelete: remove the selected"
                    delay: 400
                }
            }
        }
    }

    // FX toggle (all modifiers of the row) and the add-modifier button.
    component RightButtons: RowLayout {
        spacing: 3 * t.u
        IconBtn {
            shown: t.hasMods && !!(t.st && t.st.tags && t.st.tags.length > 0)
            tint: false
            iconPath: t.st && t.st.fx === false ? "Modifiers/fx_Group_Off" : "Modifiers/fx_Group_On"
            tip: "Enable or disable all modifiers on this value"
            onClicked: t.backend.setAllModifiersEnabled(t.row.id, t.st.fx === false)
        }
        SlotButton {
            id: flask
            shown: !!t.row.canMod
            iconUrl: t.appIcons + "Params/Modifiers_Button"
            applied: t.hasMods
            appliedColor: UICore.Style.param_modifier_button_with_modifiers_border_color
            tip: "Add a modifier\nMiddle click: list the applied modifiers"
            onClicked: t.panel.openEffectPopup(flask, t.row.id, "mod", "add")
            onMiddleClicked: t.panel.openEffectPopup(flask, t.row.id, "mod", "applied")
        }
    }

    // ------------------------------------------------------------------ layer
    Component {
        id: layerComp
        Item {
            MouseArea {
                anchors.fill: parent
                onClicked: t.backend.setPrimary(t.row.index)
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 2 * t.u
                anchors.rightMargin: 6 * t.u
                spacing: 2 * t.u       // as between the Outliner's switches
                Chevron {
                    opacity: t.row.leaf ? 0 : 1
                    enabled: !t.row.leaf
                    collapsed: !!t.row.collapsed
                    onClicked: t.backend.toggleTreeCollapsed(t.row.id)
                }
                Rectangle {
                    width: 12 * t.u; height: 12 * t.u; radius: 6 * t.u
                    color: t.st && t.st.color ? t.st.color : "#808080"
                }
                UICore.Text {
                    text: t.st && t.st.name ? t.st.name : t.row.label
                    font.bold: true
                    elide: Text.ElideRight
                    Layout.leftMargin: 3 * t.u
                    Layout.minimumWidth: 40 * t.u
                    // a layer strip keeps its own layout: the divider belongs to the rows below it
                    Layout.preferredWidth: Math.max(40 * t.u, 150 * t.u - x)
                }
                // Quick access to the layer's source: its generator, or "connect one".
                SlotButton {
                    id: quickGen
                    visible: !!t.row.isLayer2D
                    iconUrl: t.hasGen ? (t.st.genIcon ? t.st.genIcon : t.appIcons + "Empty_Icon") : t.appIcons + "Params/Add_Element"
                    applied: t.hasGen
                    appliedColor: UICore.Style.param_source_button_with_generator_border_color
                    tip: (t.hasGen ? "Source: " + t.st.gen : "Add a generator as this layer's source")
                         + "\nDrop a source from the Sources or the Project panel here to make it the layer's source"
                    onClicked: t.panel.openEffectPopup(quickGen, t.row.sourceRow, "gen", "add")
                    onMiddleClicked: t.panel.openEffectPopup(quickGen, t.row.sourceRow, "gen", "applied")
                    objectName: "apSource_" + t.row.index
                    acceptLayers: true
                    onLayerDropped: t.backend.setLayerImage(t.row.sourceRow, 0)
                    acceptSources: true
                    onSourceDropped: function(data) { t.backend.dropSource(t.row.sourceRow, 0, data) }
                }
                Item { Layout.fillWidth: true }
                // The layer's switches, the same as on the Outliner's rows: the blend icon opens
                // the list of modes, the box beside it shows the mode's name and the opacity and
                // edits the opacity (OpacityBox.qml), then 2D / 3D, a line, eye, solo, lock.
                IconBtn {
                    id: blendBtn
                    objectName: "apBlend_" + t.row.index
                    visible: !!t.row.blendRow && t.wide
                    iconPath: Qt.resolvedUrl("../icons/ol_blend.svg")
                    tip: "Blend mode"
                    readonly property string current: t.st && t.st.blend && t.st.blend.vals ? String(t.st.blend.vals[0]) : ""
                    readonly property string currentLabel: {
                        var list = t.row.blendRow && t.row.blendRow.choices ? t.row.blendRow.choices : []
                        for (var i = 0; i < list.length; ++i)
                            if (list[i].id === current && !list[i].sep)
                                return list[i].label
                        return current
                    }
                    onClicked: t.panel.openChoicePopup(blendBtn, t.row.blendRow, blendBtn.current)
                }
                OpacityBox {
                    id: opacityBox
                    objectName: "apOpacity_" + t.row.index
                    visible: !!t.row.blendRow && t.wide
                    readonly property var ost: t.st && t.st.opacity ? t.st.opacity : null
                    readonly property int rid: t.row.opacityRow && t.row.opacityRow.id !== undefined ? t.row.opacityRow.id : -1
                    // the stored value while it is dragged (that is what the drag changes), else what the layer shows
                    property bool dragged: false
                    value: {
                        if (!ost || rid < 0)
                            return -1
                        var src = dragged && ost.stored ? ost.stored : ost.vals
                        var v = src && src.length ? Number(src[0]) : NaN
                        return isNaN(v) ? -1 : Math.max(0, v)
                    }
                    label: blendBtn.currentLabel
                    editable: !(ost && ost.gen)
                    function send(v) { t.backend.setValue(rid, 0, Math.max(0, Math.min(1, v))) }
                    onDragBegin: { dragged = true; t.backend.beginEdit(rid) }
                    onMoved: function(value) { send(value) }
                    onDragEnd: { t.backend.endEdit(); dragged = false }
                    onTypeRequested: t.panel.openRename(opacityBox, value.toFixed(2), function(text) {
                        var v = parseFloat(text.replace(",", "."))
                        if (!isNaN(v))
                            opacityBox.send(v > 1 ? v / 100 : v)
                    })
                }
                IconBtn {
                    visible: !!t.row.isLayer2D
                    iconPath: t.st && t.st.enable3D ? "Layer/Layer_3D" : "Layer/Layer_2D"
                    lit: !!(t.st && t.st.enable3D)
                    tip: "2D / 3D layer"
                    onClicked: t.backend.setLayer3D(t.row.index, !(t.st && t.st.enable3D))
                }
                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    color: "#0a0a0a"
                }
                IconBtn {
                    visible: t.st && t.st.visible !== undefined
                    iconPath: t.st && t.st.visible === false ? "Layer/Visibility_OFF" : "Layer/Visibility"
                    tint: false
                    tip: "Visible"
                    onClicked: t.backend.toggleLayerFlag(t.row.index, "visible")
                }
                IconBtn {
                    visible: t.st && t.st.solo !== undefined
                    iconPath: t.st && t.st.solo ? "Layer/Solo_ON" : "Layer/Solo"
                    tint: false
                    tip: "Solo"
                    onClicked: t.backend.toggleLayerFlag(t.row.index, "solo")
                }
                IconBtn {
                    visible: t.st && t.st.locked !== undefined
                    iconPath: t.st && t.st.locked ? "Layer/Lock" : "Layer/Unlock"
                    tint: false
                    opacity: t.st && t.st.locked ? 1 : 0.55
                    tip: "Lock"
                    onClicked: t.backend.toggleLayerFlag(t.row.index, "locked")
                }
                UICore.Text {
                    visible: !!(t.st && t.st.number)
                    text: t.st && t.st.number ? t.st.number : ""
                    color: UICore.Theme.disabledTextColor
                    horizontalAlignment: Text.AlignRight
                    Layout.preferredWidth: 26 * t.u
                }
            }
        }
    }

    // ------------------------------------------------------------------ slot / driven value
    Component {
        id: slotComp
        Item {
          RowLayout {
            x: 0
            width: Math.max(0, t.splitX - 4 * t.u)
            height: parent.height
            clip: true
            spacing: 3 * t.u
            Item { Layout.preferredWidth: 4 * t.u + (t.depth - 1) * 16 * t.u }
            Chevron {
                opacity: t.row.leaf ? 0 : 1
                enabled: !t.row.leaf
                collapsed: !!t.row.collapsed
                onClicked: t.backend.toggleTreeCollapsed(t.row.id)
            }
            // Generator input, on the left as in the design.
            SlotButton {
                id: genBtn
                shown: !!t.row.canGen
                iconUrl: t.hasGen ? (t.st.genIcon ? t.st.genIcon : t.appIcons + "Empty_Icon") : t.appIcons + "Params/Link_OFF"
                applied: t.hasGen
                appliedColor: UICore.Style.param_source_button_with_generator_border_color
                tip: (t.hasGen ? "Generator: " + t.st.gen : "Connect a generator or source") + "\nMiddle click: list what is applied"
                onClicked: t.panel.openEffectPopup(genBtn, t.row.id, "gen", "add")
                onMiddleClicked: t.panel.openEffectPopup(genBtn, t.row.id, "gen", "applied")
                acceptLayers: true
                onLayerDropped: t.backend.setLayerImage(t.row.id, 0)
                acceptSources: true
                onSourceDropped: function(data) { t.backend.dropSource(t.row.id, 0, data) }
            }
            IconImage {
                visible: t.kind === "tparam"
                source: t.row.icon ? t.row.icon : ""
                sourceSize: Qt.size(14 * t.u, 14 * t.u)
                color: UICore.Theme.textColor
            }
            UICore.Text {
                text: t.row.label
                font.bold: t.kind === "tslot"
                elide: Text.ElideRight
                Layout.leftMargin: 2 * t.u
                Layout.minimumWidth: Math.min(implicitWidth, 20 * t.u)
                Layout.preferredWidth: implicitWidth
            }
            // The generator's name takes only what the label leaves over.
            UICore.Text {
                text: t.hasGen ? t.st.gen : ""
                color: UICore.Theme.disabledTextColor
                elide: Text.ElideRight
                Layout.leftMargin: 4 * t.u
                Layout.minimumWidth: 0
                Layout.preferredWidth: 0
                Layout.fillWidth: true
            }
          }
          Tags {
              x: t.splitX + 5 * t.u
              width: Math.max(0, slotButtons.x - x - 4 * t.u)
              anchors.verticalCenter: parent.verticalCenter
          }
          RightButtons {
              id: slotButtons
              anchors.right: parent.right
              anchors.rightMargin: 6 * t.u
              anchors.verticalCenter: parent.verticalCenter
          }
        }
    }

    // ------------------------------------------------------------------ modifier
    Component {
        id: effectComp
        Item {
          RowLayout {
            x: 0
            width: Math.max(0, t.splitX - 4 * t.u)
            height: parent.height
            clip: true
            spacing: 3 * t.u
            Item { Layout.preferredWidth: 4 * t.u + (t.depth - 1) * 16 * t.u }
            Chevron {
                opacity: t.row.leaf ? 0 : 1
                enabled: !t.row.leaf
                collapsed: !!t.row.collapsed
                onClicked: t.backend.toggleTreeCollapsed(t.row.id)
            }
            IconImage {
                source: t.row.icon ? t.row.icon : t.appIcons + "Params/Modifiers_Button"
                sourceSize: Qt.size(16 * t.u, 16 * t.u)
                color: "transparent"
                opacity: t.st && t.st.enabled === false ? 0.4 : 1
            }
            UICore.Text {
                text: t.row.label
                elide: Text.ElideRight
                opacity: t.st && t.st.enabled === false ? 0.5 : 1
                Layout.leftMargin: 3 * t.u
                Layout.fillWidth: true
            }
          }
          IconBtn {
              anchors.right: parent.right
              anchors.rightMargin: (24 + 3 + 6) * t.u
              anchors.verticalCenter: parent.verticalCenter
              tint: false
              iconPath: t.st && t.st.enabled === false ? "Modifiers/fx_Off" : "Modifiers/fx_On"
              tip: "Enable or disable this modifier"
              onClicked: t.backend.setEffectEnabled(t.row.id, t.st.enabled === false)
          }
        }
    }

    // ------------------------------------------------------------------ "Other"
    Component {
        id: groupComp
        RowLayout {
            spacing: 3 * t.u
            Item { Layout.preferredWidth: 4 * t.u + (t.depth - 1) * 16 * t.u }
            Chevron {
                collapsed: !!t.row.collapsed
                onClicked: t.backend.toggleTreeCollapsed(t.row.id)
            }
            UICore.Text {
                text: t.row.label
                font.bold: true
                Layout.fillWidth: true
            }
        }
    }
}
