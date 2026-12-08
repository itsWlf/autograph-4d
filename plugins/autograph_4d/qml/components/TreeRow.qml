// One row of the Selection Overview's layer tree (ap_backend "treeModel").
//   tlayer  a selected layer: name, quick-add generator, then the Outliner's switches (blend
//           icon, mode + opacity box, 2D / 3D, eye, solo, lock) and the number
//   tslot   Source / Mask / Transform (and a modifier's image inputs): generator input on the
//           left, the applied modifiers as tags, FX toggle and the add-modifier button on the right
//   effect  a modifier applied to the slot above, with its own FX toggle
//   tparam  another value of the layer that has a generator or modifiers ("Other")
//   tgroup  the "Other" heading
//   tshape  an entry of a Shapes generator below Source: a folder, a shape, a path, a fill, a
//           stroke, a cloner. On / off where a modifier has its FX button, and on a folder a
//           plus (Autograph's own add menu) where a value has its add-modifier button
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

    // The Row that holds this row's tags (set by Tags); picksIn and insertAt read its children.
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
                       : t.kind === "tshape" ? shapeComp
                       : slotComp
    }

    // Moving tags and dropping modifier presets among them: a mark shows where it goes.
    // markIndex is the place in the modifier list (the modifier now there moves one on); -1: the
    // end.
    property real markX: -1
    property int markIndex: -1
    property int markDim: 0
    readonly property bool isTreeRow: true

    // The row a dragged tag is over (the mouse in the window's coordinates): this row, another
    // value's row that takes the modifier (asked once per row: `known`), or null.
    function tagTargetAt(wx, wy, tagData, known) {
        var view = t.ListView.view
        if (!view)
            return t
        var v = view.mapFromItem(null, wx, wy)
        if (v.y < 0 || v.y > view.height)
            return null             // beside the tree: rows scrolled out of sight are no target
        var p = view.contentItem.mapFromItem(null, wx, wy)
        var other = view.itemAt(Math.max(1, Math.min(view.width - 2, p.x)), p.y)
        if (other === t)
            return t
        if (!other || !other.isTreeRow || !other.row || !other.row.canMod || !other.tagsRow)
            return null
        var id = other.row.id
        if (known[id] === undefined)
            known[id] = t.backend.tagFits(t.row.id, tagData.dim, tagData.index, id)
        return known[id] ? other : null
    }
    readonly property string presetKey: "application/x-ag4d-preset"

    // Where something let go at x (this row's coordinates) goes among the tags: before the
    // first tag (of dimension onlyDim, when it is >= 0) whose middle is right of x.
    function insertAt(x, onlyDim) {
        if (!tagsRow)
            return { index: -1, dim: Math.max(0, onlyDim), x: -1 }
        var kids = tagsRow.children
        var last = null
        for (var i = 0; i < kids.length; ++i) {
            var c = kids[i]
            if (!c.isTag || c.x + c.width > tagsRow.width + 1 || (onlyDim >= 0 && c.tagData.dim !== onlyDim))
                continue
            var cx = c.mapToItem(t, 0, 0).x
            if (x < cx + c.width / 2)
                return { index: c.tagData.index, dim: c.tagData.dim, x: cx - 2 * u }
            last = c
        }
        if (last)
            return { index: last.tagData.index + 1, dim: last.tagData.dim, x: last.mapToItem(t, 0, 0).x + last.width + 1 * u }
        return { index: -1, dim: Math.max(0, onlyDim), x: tagsRow.mapToItem(t, 0, 0).x }
    }

    Rectangle {
        objectName: "tagMark_" + (t.row ? t.row.id : -1)
        visible: t.markX >= 0
        x: t.markX
        y: 2 * t.u
        width: Math.max(2, Math.round(2 * t.u))
        height: parent.height - 4 * t.u
        color: UICore.Theme.textColor
        z: 5
    }

    // Tags: the icons of the applied modifiers. Click one to select it and open it in the
    // Properties; Ctrl + click adds one; Delete removes the selected. A drag moves the tag: along
    // its row the modifier moves in its list (the order they are applied in), onto another
    // value's row it moves there when that value takes it. With Ctrl held at the release the
    // modifier is duplicated instead. A selected tag takes the other selected tags with it.
    // The tree scrolls while the mouse is at its upper or lower edge. (A selection rectangle
    // starts beside the tags.)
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
                radius: 3 * t.u
                color: selected ? (tagHover.hovered ? Qt.lighter(UICore.Theme.highlightColor, 1.15) : UICore.Theme.highlightColor)
                                : (tagHover.hovered ? Qt.lighter(t.panel ? t.panel.controlColor : "#3a3a3a", 1.4)
                                                    : (t.panel ? t.panel.controlColor : "#3a3a3a"))
                border.width: selected ? 1 : 0
                border.color: Qt.rgba(1, 1, 1, 0.55)
                MouseArea {
                    objectName: "tagArea_" + t.row.id + "_" + tag.index
                    anchors.fill: parent
                    preventStealing: true
                    property real px: 0
                    property real py: 0
                    property string mode: ""      // "": not decided yet, "move": the tag moves
                    property Item over: null      // the row the mark is on
                    property var known: ({})      // row id -> whether that row takes this modifier
                    property real wx: 0           // the mouse in the window, for after a scroll step
                    property real wy: 0
                    function unmark() {
                        if (over)
                            over.markX = -1
                        over = null
                        t.markX = -1
                        t.panel.tagDragEnd()
                    }
                    // Put the mark where the mouse is: also called after the tree scrolled
                    // under a mouse that did not move.
                    function retarget() {
                        var target = t.tagTargetAt(wx, wy, tag.tagData, known)
                        if (over && over !== target)
                            over.markX = -1
                        over = target
                        if (target) {
                            // along its own row a tag stays among the tags of its dimension
                            var at = target.insertAt(target.mapFromItem(null, wx, wy).x, target === t ? tag.tagData.dim : -1)
                            target.markX = at.x
                            target.markIndex = at.index
                            target.markDim = at.dim
                        }
                    }
                    onPressed: function(mouse) {
                        px = mouse.x
                        py = mouse.y
                        mode = ""
                        known = ({})
                        t.panel.tagMarqueeBegin(tag, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed)
                            return
                        if (mode === "" && (Math.abs(mouse.x - px) > 6 * t.u || Math.abs(mouse.y - py) > 6 * t.u))
                            mode = "move"
                        if (mode !== "move")
                            return
                        var w = tag.mapToItem(null, mouse.x, mouse.y)
                        wx = w.x
                        wy = w.y
                        t.panel.tagDragMove(wx, wy, retarget)
                        retarget()
                    }
                    onReleased: function(mouse) {
                        var ctrl = (mouse.modifiers & Qt.ControlModifier) !== 0
                        if (mode === "move") {
                            var target = over
                            var from = tag.tagData.index, dim = tag.tagData.dim
                            var to = target ? target.markIndex : -1
                            var toDim = target ? target.markDim : 0
                            unmark()
                            mode = ""
                            t.panel.tagMarqueeEnd()
                            if (!target)
                                return
                            var many = tag.selected && t.backend.tagSelCount > 1
                            if (target === t && !ctrl && !many) {
                                var dst = to > from ? to - 1 : to
                                if (to >= 0 && dst !== from)
                                    t.backend.moveTag(t.row.id, dim, from, dst)
                            } else {
                                t.backend.dropTag(t.row.id, dim, from, target.row.id, toDim, to, ctrl)
                            }
                            return
                        }
                        mode = ""
                        if (!t.panel.tagMarqueeEnd())
                            t.backend.selectTag(t.row.id, tag.tagData.dim, tag.tagData.index, ctrl)
                    }
                    onCanceled: { unmark(); mode = ""; t.panel.tagMarqueeEnd() }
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
                    // kept short: the tip opens beside the tags, where a selection rectangle starts
                    text: (tag.tagData.name ? tag.tagData.name : "") + "
Click: show it (Ctrl: select several)
Drag: move it, Ctrl + drag: duplicate
Delete: remove the selected"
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
            tip: "Add a modifier\nMiddle click: list the applied modifiers\nDrop a modifier preset from the Presets panel here or among the tags"
            onClicked: t.panel.openEffectPopup(flask, t.row.id, "mod", "add")
            onMiddleClicked: t.panel.openEffectPopup(flask, t.row.id, "mod", "applied")
            acceptPresets: true
            presetFits: function(data) { return t.backend.presetFits(t.row.id, "mod", data) }
            onPresetDropped: function(data) { t.backend.dropPreset(t.row.id, 0, "mod", data, -1) }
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
                    acceptPresets: true
                    presetFits: function(data) { return t.backend.presetFits(t.row.sourceRow, "gen", data) }
                    onPresetDropped: function(data) { t.backend.dropPreset(t.row.sourceRow, 0, "gen", data, -1) }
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
            // Generator input, on the left.
            SlotButton {
                id: genBtn
                shown: !!t.row.canGen
                // the link icon and the border colours of the Inspector's button (see ParamRow)
                iconUrl: t.hasGen ? (t.st.glink ? t.appIcons + "Params/Link_From" : (t.st.genIcon ? t.st.genIcon : t.appIcons + "Empty_Icon"))
                                  : t.appIcons + "Params/Link_OFF"
                applied: t.hasGen
                lit: t.hasGen || !!t.st.shared || !!t.st.dependent
                ownColors: t.hasGen || !!t.st.shared
                appliedColor: t.st.shared ? UICore.Style.param_source_button_with_share_border_color
                            : t.st.dependent ? UICore.Style.param_source_button_with_dependent_border_color
                            : UICore.Style.param_source_button_with_generator_border_color
                tip: (t.hasGen ? "Generator: " + t.st.gen : "Connect a generator or source")
                     + (t.st.shared ? "\nShared with another value" : "") + (t.st.dependent ? "\nOther values are linked to this one" : "")
                     + "\nMiddle click: list what is applied"
                onClicked: t.panel.openEffectPopup(genBtn, t.row.id, "gen", "add")
                onMiddleClicked: t.panel.openEffectPopup(genBtn, t.row.id, "gen", "applied")
                acceptLayers: true
                onLayerDropped: t.backend.setLayerImage(t.row.id, 0)
                acceptSources: true
                onSourceDropped: function(data) { t.backend.dropSource(t.row.id, 0, data) }
                acceptPresets: true
                presetFits: function(data) { return t.backend.presetFits(t.row.id, "gen", data) }
                onPresetDropped: function(data) { t.backend.dropPreset(t.row.id, 0, "gen", data, -1) }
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
          // A modifier preset from the Presets panel dropped among the tags goes into the
          // modifier list where the mark is; one that does not fit this value is refused.
          DropArea {
              id: tagDrop
              objectName: "tagDrop_" + t.row.id
              x: t.splitX
              width: Math.max(0, slotButtons.x - x)
              height: parent.height
              enabled: !!t.row.canMod
              keys: [t.presetKey]
              function fits(drag) { return t.backend.presetFits(t.row.id, "mod", "" + drag.getDataAsString(t.presetKey)) }
              function mark(drag) {
                  var at = t.insertAt(drag.x + tagDrop.x, -1)
                  t.markX = at.x
                  t.markIndex = at.index
              }
              onEntered: function(drag) {
                  drag.accepted = fits(drag)
                  if (drag.accepted)
                      mark(drag)
              }
              onPositionChanged: function(drag) { if (tagDrop.containsDrag) mark(drag) }
              onExited: t.markX = -1
              onDropped: function(drop) {
                  var at = t.insertAt(drop.x + tagDrop.x, -1)
                  t.markX = -1
                  drop.accepted = fits(drop)
                  if (drop.accepted)
                      t.backend.dropPreset(t.row.id, at.dim, "mod", "" + drop.getDataAsString(t.presetKey), at.index)
              }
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

    // ------------------------------------------------------------------ shape entry
    Component {
        id: shapeComp
        Item {
          RowLayout {
            x: 0
            width: Math.max(0, shapeOn.x - 4 * t.u)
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
                source: t.row.icon ? t.row.icon : t.appIcons + "Medias_Types/PathGroup"
                sourceSize: Qt.size(16 * t.u, 16 * t.u)
                color: UICore.Theme.textColor
                opacity: t.st && t.st.enabled === false ? 0.4 : 1
            }
            UICore.Text {
                id: shapeName
                objectName: "shapeName_" + t.row.id
                text: t.row.label
                font.bold: t.row.shapeKind === "group"
                elide: Text.ElideRight
                opacity: t.st && t.st.enabled === false ? 0.5 : 1
                Layout.leftMargin: 3 * t.u
                Layout.fillWidth: true
                // the name shows the entry in the Properties
                MouseArea {
                    width: Math.min(parent.width, parent.implicitWidth) + 6 * t.u
                    height: parent.height
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton)
                            t.panel.openShapeRowMenu(shapeName, t.row)
                        else
                            t.panel.revealShape(t.row.id)
                    }
                }
                UICore.ToolTip {
                    visible: shapeNameHover.hovered
                    delay: 700
                    text: "Click: show it in the Properties\nRight click: menu"
                }
                HoverHandler { id: shapeNameHover }
            }
          }
          // on / off: where a modifier's row has its FX button
          IconBtn {
              id: shapeOn
              objectName: "shapeOn_" + t.row.id
              anchors.right: parent.right
              anchors.rightMargin: (24 + 3 + 6) * t.u
              anchors.verticalCenter: parent.verticalCenter
              shown: !!t.row.hasSwitch
              tint: false
              iconPath: t.st && t.st.enabled === false ? "Layer/Visibility_OFF" : "Layer/Visibility"
              tip: "Show or hide this " + (t.row.shapeKind === "group" ? "folder of shapes" : (t.row.shapeKind ? t.row.shapeKind : ""))
              onClicked: t.backend.setShapeEnabled(t.row.id, t.st.enabled === false)
          }
          // the plus of a folder: where a value has its add-modifier button
          IconBtn {
              id: shapeAdd
              objectName: "shapeAdd_" + t.row.id
              anchors.right: parent.right
              anchors.rightMargin: 6 * t.u
              anchors.verticalCenter: parent.verticalCenter
              implicitWidth: 24 * t.u
              shown: !!t.row.canAddShape
              iconPath: "Params/Add_Element"
              tip: "Add a shape, a fill, a stroke, a folder... to this folder"
              onClicked: t.panel.openShapeMenu(shapeAdd, t.row)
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
