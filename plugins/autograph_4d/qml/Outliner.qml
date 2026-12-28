// Outliner panel: an alternative to Autograph's Timeline.
// Left: the composition's layers as a tree (children sit below the layer they are parented
// to) with the timeline's switches. Right: a strip per layer on the time axis; an opened
// folder adds the layer's parameter tree (with the keyframes-only filter: a row per keyframed
// parameter), keyframes on the strip side. Created by init.py with
// createWithInitialProperties({backend}); all logic is ol_backend.Backend.
//
// Time to pixels is done here (tx / xt) from backend.viewStart / viewEnd. Dragging is
// handled by one MouseArea per row that stays alive while the row's state changes; the
// strips and keyframes themselves are plain rectangles rebuilt on every change.
//
// Mouse rules of a row: the colour dot and the name (with some padding) select the layer and
// start a drag in the tree; a strip or a keyframe is picked up directly; every other spot
// starts a rectangle selection (layers, or keyframes when the rectangle covers some).
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl
import QtQuick.Layouts
import com.leftangle.UICore 1.0 as UICore
import "components"

Rectangle {
    id: root
    objectName: "outlinerRoot"

    required property QtObject backend      // ol_backend.Backend

    property real debugWidth: 0             // test hook: lay out at this width (0 = off)
    // Room kept free at the right end of the footer. Replace mode sets it (takeover/Host.qml):
    // the switch between this panel and Autograph's own sits in that corner.
    property real cornerInset: 0
    // True when this panel is shown inside Autograph's own Timeline panel (replace mode sets
    // it). The Timeline's tab bar then has the graph button and the Multi-Edit menu right
    // above, so the header's own copies are left out and the Timeline's are followed.
    property bool hosted: false

    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property real contentWidth: debugWidth > 0 ? Math.min(debugWidth, width) : width
    readonly property string appIcons: "image://plugin-res/com.leftangle.AppLib/Icons/"

    readonly property color barColor: "#181818"
    readonly property color buttonColor: "#444444"
    readonly property color onColor: "#2c4158"          // a button that is on (OpacityBox's fill)
    readonly property color listColor: "#151515"
    readonly property color stripeColor: "#1c1c1c"
    readonly property color keyRowColor: "#090909"         // the rows of an open folder are darker than the layers, so the folder reads as one block; every other one...
    readonly property color keyStripeColor: "#101010"      // ...is a little lighter, and still darker than a layer row
    readonly property color selectColor: "#183952"
    readonly property color fieldColor: "#080808"
    readonly property color fieldHoverColor: "#1d1d1d"
    readonly property color fieldBorderColor: "#2c2c2c"
    readonly property color lineColor: "#3a3a3a"
    readonly property color playheadColor: "#3b7fd9"

    readonly property real rowHeight: 28 * u
    readonly property real paramRowHeight: 24 * u
    readonly property real treeWidth: Math.max(370 * u, Math.min(contentWidth - 120 * u, contentWidth * backend.split))
    // The sections of a row's tree side (keys, tree, source, settings, switches), in the order set
    // in the section bar (backend.sections):
    // [{id, title, x, width, icon}] in pixels. The one without a width of its own (the tree)
    // takes what the others leave. secX / secOn: a section's x, and whether it is shown.
    readonly property var secLayout: layoutOf(backend.sections)
    // The same for the rows of the audio tracks, which have sections of their own (the bar in
    // the head row of the audio part).
    readonly property var asecLayout: layoutOf(backend.audioSections)
    function layoutOf(list) {
        var fixed = 0, out = [], x = 0, treeAt = list.length
        for (var i = 0; i < list.length; ++i) {
            fixed += list[i].width * u
            if (list[i].width <= 0)
                treeAt = i
        }
        for (var k = 0; k < list.length; ++k) {
            var w = list[k].width > 0 ? Math.round(list[k].width * u) : Math.max(60 * u, treeWidth - fixed)
            out.push({ id: list[k].id, title: list[k].title, x: x, width: w, icon: list[k].icon, fixedWidth: !list[k].resizable,
                       // the edge that faces the tree is the one that can follow the mouse:
                       // the tree gives or takes the room
                       resizeLeft: k > treeAt })
            x += w
        }
        return out
    }
    // The laid-out section with this id, or null when it is hidden.
    function sec(id) { return secOf(secLayout, id) }
    function secOf(layout, id) {
        for (var i = 0; i < layout.length; ++i)
            if (layout[i].id === id)
                return layout[i]
        return null
    }
    readonly property var secKeys: sec("keys")
    readonly property var secTree: sec("tree")
    readonly property var secSource: sec("source")
    readonly property var secSettings: sec("settings")
    readonly property var secSwitches: sec("switches")
    readonly property real barHeight: 20 * u            // the titles of the sections, above the rows
    readonly property real stripX: treeWidth + splitter.width
    readonly property real stripWidth: Math.max(10, contentWidth - stripX)
    readonly property real span: Math.max(0.001, backend.viewEnd - backend.viewStart)
    readonly property real pxPerSec: stripWidth / span

    function pad2(n) { return (n >= 0 && n < 10 ? "0" : "") + n }
    function tx(t) { return (t - backend.viewStart) * pxPerSec }
    function xt(x) { return backend.viewStart + x / pxPerSec }

    // Dragging layers in the tree.
    property bool dragging: false
    property int dragUid: -1
    property bool dragAudio: false      // the dragged row is an audio track: it stays among the tracks
    property Item dragList: null        // the list the drag began in (the layers' or the audio tracks')
    property int dropRow: -1            // row id that shows the mark
    property int dropTarget: -1         // layer uid told to the backend
    property string dropWhere: ""

    color: listColor
    clip: true

    Binding { target: root.backend; property: "active"; value: root.visible }

    // The list of the layers has the keyboard for both panes (the audio tracks' rows too).
    readonly property Item layerList: list
    function focusList() { list.forceActiveFocus() }

    // Bring a row into view: `at` counts the layers' rows first, then the audio tracks'
    // (ol_backend._all_rows).
    function rowIntoView(at) {
        if (at < list.count)
            list.positionViewAtIndex(at, ListView.Contain)
        else if (audioPane.visible)
            audioList.positionViewAtIndex(at - list.count, ListView.Contain)
    }
    // The row of the layer (or audio track) selected last, or null.
    function primaryRow() {
        var panes = [list, audioList]
        for (var n = 0; n < panes.length; ++n)
            for (var i = 0; i < panes[n].count; ++i) {
                var it = panes[n].itemAtIndex(i)
                if (it && it.isLayer && it.st.primary)
                    return it
            }
        return null
    }

    // "up" / "down" / "left" / "right" for an arrow key without Ctrl or Alt, else "".
    function arrowKey(event) {
        if (event.modifiers & (Qt.ControlModifier | Qt.AltModifier))
            return ""
        var k = event.key === Qt.Key_Up ? "up" : (event.key === Qt.Key_Down ? "down"
              : (event.key === Qt.Key_Left ? "left" : (event.key === Qt.Key_Right ? "right" : "")))
        return (k === "left" || k === "right") && !backend.hasSelection() ? "" : k
    }

    // Whether the list handles this key itself (asked before Autograph's shortcuts get it).
    function ownKey(event) {
        var ctrl = (event.modifiers & Qt.ControlModifier) !== 0
        return backend.shortcutAction(event.key, event.modifiers) !== ""
            || arrowKey(event) !== "" || event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace
            || event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2
            || (ctrl && event.key === Qt.Key_A) || multiKeyNow(event)
    }

    // C, Up or Down while a bar or keyframes are dragged: the multi-edit mode (multiKey).
    function multiKeyNow(event) {
        return (keyDragOn || stripDragging)
            && (event.key === Qt.Key_C || event.key === Qt.Key_Up || event.key === Qt.Key_Down)
    }

    // A tree drag moved to height y of the list: find the row under it and where a drop would go.
    // The middle of a layer's row means "make it a child of this layer", the upper and lower edge
    // "place it above / below"; below the last row is the end of the list.
    function dragMoved(y) {
        var list = dragList ? dragList : layerList      // the pane the drag began in
        scroller.y = y
        var cy = y + list.contentY
        var i = list.indexAt(10, cy)
        var item = i >= 0 ? list.itemAtIndex(i) : null
        if (!item) {
            var last = list.count > 0 && y > 0 ? list.itemAtIndex(list.count - 1) : null
            dropRow = last ? last.row.id : -1
            dropTarget = -1
            dropWhere = last ? "end" : ""
            return
        }
        if (item.row.kind !== "layer" || item.row.uid === dragUid || !!item.row.audio !== dragAudio) {
            dropWhere = ""
            dropRow = -1
            return
        }
        var rel = (cy - item.y) / Math.max(1, item.height)
        dropRow = item.row.id
        dropTarget = item.row.uid
        // the middle four sixths of a row mean "make it a child"
        dropWhere = rel < 1 / 6 ? "before" : (rel > 5 / 6 ? "after" : "into")
    }

    // Rectangle selection, in the coordinates of `content`. Started by whatever MouseArea got
    // the press on an empty spot; that area keeps reporting the mouse until the release.
    property bool marquee: false
    property bool marqueeMoved: false
    property bool marqueeCtrl: false
    property real mx0: 0
    property real my0: 0
    property real mx1: 0
    property real my1: 0

    // A press outside a layer's name: it may become a selection rectangle (over layers or over
    // keyframes).
    function marqueeBegin(item, x, y, ctrl) {
        var q = item.mapToItem(content, x, y)
        mx0 = q.x; my0 = q.y; mx1 = q.x; my1 = q.y
        marqueeCtrl = ctrl
        marqueeMoved = false
        focusList()
    }

    // The mouse moved with the button down. After a few pixels it is a rectangle: the layer rows it
    // covers, and the keyframes inside it, are sent to the backend on every move.
    function marqueeMove(item, x, y) {
        var q = item.mapToItem(content, x, y)
        mx1 = q.x; my1 = q.y
        if (!marqueeMoved && (Math.abs(mx1 - mx0) > 4 || Math.abs(my1 - my0) > 4)) {
            marqueeMoved = true
            marquee = true
            backend.marqueeBegin(marqueeCtrl)
        }
        if (!marquee)
            return
        var t0 = xt(Math.min(mx0, mx1) - stripX)
        var t1 = xt(Math.max(mx0, mx1) - stripX)
        var pad = 5 * u / pxPerSec
        var uids = [], keys = []
        var panes = audioPane.visible ? [layerList, audioList] : [layerList]
        for (var n = 0; n < panes.length; ++n) {
            var pane = panes[n]
            var paneY = pane.mapToItem(content, 0, 0).y
            // the part of the rectangle that lies over this pane, in the pane's rows
            var top = Math.max(Math.min(my0, my1), paneY) - paneY + pane.contentY
            var bottom = Math.min(Math.max(my0, my1), paneY + pane.height) - paneY + pane.contentY
            if (bottom < top)
                continue
            for (var i = 0; i < pane.count; ++i) {
                var it = pane.itemAtIndex(i)
                if (!it || it.y + it.height < top || it.y > bottom)
                    continue
                if (it.row.kind === "layer") {
                    uids.push(it.row.uid)
                } else {
                    var times = it.st.times ? it.st.times : []
                    var hit = []
                    for (var k = 0; k < times.length; ++k)
                        if (times[k] >= t0 - pad && times[k] <= t1 + pad)
                            hit.push(times[k])
                    if (hit.length)
                        keys.push([it.row.id, hit])
                }
            }
        }
        backend.marqueeSelect(uids, JSON.stringify(keys))
    }

    // The button was let go: finish the rectangle, or, if the mouse never moved, treat it as a
    // click on empty space.
    function marqueeEnd() {
        if (marquee)
            backend.marqueeEnd()
        else if (!marqueeCtrl)
            backend.clearSelection()     // a plain click on an empty spot
        marquee = false
        marqueeMoved = false
    }

    // The Timeline's own "new layer" button; its model is the source of the add-layer list. An
    // entry of that menu has entryID, text, icon and trigger(); it is addressed by its place in
    // the menu ("7/2" = third entry of the eighth), and found by its entryID.
    readonly property Item addButton: backend.nativeAddButton

    // The add-layer list, in the panel's own order. A string is the entryID of one entry of
    // Autograph's menu ([id, n]: the n-th with that id, both adjustment layers share one);
    // {label, items} is a list beside the entry, made of generators (entryID = their plug-in ID
    // without the prefix below); {menu} is one of Autograph's own sub-menus, kept as it is.
    // Whatever Autograph offers and this plan does not name ends up under "More".
    readonly property string addGenPrefix: "com.leftangle.AppLib."
    // "Node Graph...": the entry that the plugin's Node Graph adds to the Timeline's menu
    // (qml/nodegraph/LayerMenu.qml)
    readonly property string nodeGraphEntry: "com.wolfnimations.nodegraph.newLayer"
    readonly property var addPlan: [
        "newEmptyLayer", ["newAdjustmentLayer", 0], ["newAdjustmentLayer", 1], nodeGraphEntry, "-",
        addGenPrefix + "ShapeLayerRenderEffect",
        { label: "Shape", items: ["ConstantGenerator", "GradientGenerator", "MeshGradientGenerator", "CircleGenerator", "PolygonGenerator", "GridGenerator", "CheckerboardGenerator", "NoiseGenerator"] },
        addGenPrefix + "Designer",
        { label: "Generator", items: ["Instancer", "ShadertoyGenerator", "SpectrumToImageGenerator"] },
        addGenPrefix + "GetLayerImageGenerator",
        { label: "Utility", items: ["SwitchGenerator", "ReadImageEffect", "TransformToVectorsModifier", "TransitionGenerator"] }, "-",
        "newCameraLayer", "newSceneLayer", "newMaterialLayer", { menu: "newLightMenu" }, { menu: "newMeshMenu" } ]

    // Every entry of Autograph's menu: [{eid, id, label, icon, kids, used}]
    function addNative(model, path, out) {
        var e = model ? model.entries : null
        for (var i = 0; e && i < e.length && out.length < 300; ++i) {
            var x = e[i]
            var item = { eid: String(x.entryID), id: path + i, label: String(x.text),
                         icon: x.icon && x.icon.source ? String(x.icon.source) : "", kids: [], used: false }
            if (x.entries !== undefined && x.entries && x.entries.length > 0)
                addNative(x, path + i + "/", item.kids)
            out.push(item)
        }
        return out
    }

    // The add-layer list built from addPlan (see there).
    function addMenuEntries() {
        var all = addButton && addButton.model ? addNative(addButton.model, "", []) : []
        // The entry of the Timeline's menu with this entryID (the nth, where several share one),
        // marked as used.
        function take(eid, nth) {
            var n = nth === undefined ? 0 : nth
            for (var i = 0; i < all.length; ++i) {
                if (all[i].eid === eid && n-- === 0) {
                    all[i].used = true
                    return all[i]
                }
            }
            return null
        }
        function leaf(x) { return { id: x.id, label: x.label, icon: x.icon, sep: false, sub: [] } }
        var out = []
        function line() {
            if (out.length > 0 && !out[out.length - 1].sep)
                out.push({ id: "", label: "", icon: "", sep: true, sub: [] })
        }
        for (var k = 0; k < addPlan.length; ++k) {
            var p = addPlan[k]
            if (p === "-") {
                line()
            } else if (typeof p === "string" || Array.isArray(p)) {
                var x = Array.isArray(p) ? take(p[0], p[1]) : take(p)
                if (x)
                    out.push(leaf(x))
            } else if (p.menu) {
                var m = take(p.menu)
                if (m && m.kids.length > 0)
                    out.push({ id: "sub:" + m.eid, label: m.label, icon: m.icon, sep: false, sub: m.kids.map(leaf) })
            } else {
                var sub = []
                for (var j = 0; j < p.items.length; ++j) {
                    var y = take(addGenPrefix + p.items[j])
                    if (y)
                        sub.push(leaf(y))
                }
                if (sub.length > 0)
                    out.push({ id: "sub:" + p.label, label: p.label, icon: sub[0].icon, sep: false, sub: sub })
            }
        }
        // what this plan does not name: a later Autograph, a generator of another plug-in
        var rest = []
        for (var r = 0; r < all.length; ++r) {
            var a = all[r]
            if (a.used || a.eid === "")         // "" = Autograph's headings ("3D", "Image Generators")
                continue
            if (a.kids.length === 0)
                rest.push(leaf(a))
            for (var c = 0; c < a.kids.length; ++c)
                rest.push({ id: a.kids[c].id, label: a.label + ": " + a.kids[c].label, icon: a.kids[c].icon, sep: false, sub: [] })
        }
        if (rest.length > 0) {
            line()
            out.push({ id: "sub:More", label: "More", icon: "", sep: false, sub: rest })
        }
        return out
    }

    // Open the add-layer list below `item`.
    function openAddMenu(item) {
        var entries = addMenuEntries()
        if (entries.length === 0) {
            backend.addLayer()      // no Timeline to borrow the menu from: an empty layer
            return
        }
        openList(item, entries, "", function(id) { root.triggerAdd(id) })
    }

    // Run the chosen entry of the Timeline's menu; `id` is its path of indices through the
    // sub-menus.
    function triggerAdd(id) {
        var parts = String(id).split("/")
        var x = addButton ? addButton.model : null
        for (var k = 0; k < parts.length && x; ++k)
            x = x.entries[parseInt(parts[k])]
        if (x && x.trigger)
            x.trigger()
        backend.refreshNow()
    }

    function addMenuJson() {    // Test hook: the Outliner's test calls it by name
        return JSON.stringify(addMenuEntries())
    }

    // A layer is only selected when the click is over (as in the Timeline): while the mouse is
    // down its row is a shade darker, so that it can be dragged somewhere, also out of the
    // panel onto an input of the Attributes panel, without the selection changing first.
    property int pressUid: -1

    // A gesture on keyframes: one dragged ("drag": the selected ones follow by the multi-edit
    // ratios), or the box around the selection moved ("move") or one of its sides dragged
    // ("left" / "right": the times are scaled). The backend says where each keyframe will land
    // (keyPlan); they are drawn there, with a dim ghost where they still are, until the
    // release carries it out (applyKeyPlan: one undo step).
    property bool keyDragOn: false
    property string keyGesture: ""
    property int keyGestureRid: -1
    property real keyGestureT: 0
    property real keyGestureValue: 0
    property var keyPlanMap: ({})
    property bool stripDragging: false      // a bar is being moved or trimmed

    // Which part of a layer's bar is at x (pixels of the strip side): "" for none, "in" / "out"
    // for its two ends (a drag there trims), else "move". segs: the row's [[start, end]] in
    // seconds, as its state gives them.
    function stripPart(segs, x) {
        var grip = 7 * root.u
        for (var i = 0; i < segs.length; ++i) {
            var a = root.tx(segs[i][0]), b = root.tx(segs[i][1])
            if (x < a - 2 || x > b + 2)
                continue
            if (i === 0 && x <= a + grip && b - a > 2 * grip) return "in"
            if (i === segs.length - 1 && x >= b - grip && b - a > 2 * grip) return "out"
            return "move"
        }
        return ""
    }
    function keyGestureBegin(kind, rid, t, value) {
        pushMulti()
        keyGesture = kind
        keyGestureRid = rid
        keyGestureT = t
        keyGestureValue = value
        keyPlanMap = ({})
        keyDragOn = true
    }
    function keyGestureMove(value) {
        keyGestureValue = value
        updateKeyPlan()
    }
    function updateKeyPlan() {
        if (keyGesture === "")
            return
        var m = {}
        try {
            var list = JSON.parse(backend.keyPlan(keyGesture, keyGestureRid, keyGestureT, keyGestureValue))
            for (var i = 0; i < list.length; ++i)
                m[list[i][0] + ":" + Math.round(list[i][1] * 1e5)] = list[i][2]
        } catch (e) {
            m = {}
        }
        keyPlanMap = m
    }
    function keyGestureEnd(apply) {
        var g = keyGesture, rid = keyGestureRid, t = keyGestureT, v = keyGestureValue
        keyDragOn = false
        keyGesture = ""
        keyPlanMap = ({})
        if (apply && g !== "")
            backend.applyKeyPlan(g, rid, t, v)
    }
    // Where the keyframe of row rid at time t is drawn now: where the gesture puts it.
    function plannedTime(rid, t) {
        if (!keyDragOn)
            return t
        var v = keyPlanMap[rid + ":" + Math.round(t * 1e5)]
        return v === undefined ? t : v
    }

    // ---------------------------------------------------------------- multi-edit (distribution)
    // The Timeline's "Uniform" dropdown: how several selected bars or keyframes move when one is
    // dragged. Its state lives in the Timeline's compositionPanel.multiEditController; the
    // Outliner reads it from there (and hands it to the backend whenever it changes), so the
    // mode shown in the Timeline's tab bar is the one used here. Without a Timeline the backend
    // keeps its own copy.
    readonly property var multiModeNames: ["Uniform", "Linear", "Delta", "Additive", "Multiply", "Periodic", "Random"]
    readonly property QtObject multiCtl: {
        var t = backend.nativeTimelineItem
        try {
            var p = t ? t.compositionPanel : null
            return p && p.multiEditController ? p.multiEditController : null
        } catch (e) {
            return null
        }
    }
    readonly property int multiMode: {
        try {
            if (multiCtl)
                return multiCtl.mode
        } catch (e) {
            // the Timeline went away: the backend's copy below
        }
        return backend.multiEdit.mode !== undefined ? backend.multiEdit.mode : 0
    }
    function multiState() {
        var c = multiCtl
        if (!c)
            return null
        try {
            return { mode: c.mode, proportional: c.proportional, multiplier: c.multiplier, frequency: c.frequency,
                     seed: c.seed, signedRange: c.signedRange, amplitude: c.amplitude }
        } catch (e) {
            return null
        }
    }
    function pushMulti() {
        var s = multiState()
        if (s)
            backend.setMultiEdit(JSON.stringify(s))
    }
    function setMulti(name, value) {
        var c = multiCtl
        if (c) {
            try { c[name] = value } catch (e) { backend.setMultiEditValue(name, value) }
            pushMulti()
        } else {
            backend.setMultiEditValue(name, value)
        }
    }
    function multiValue(name) {
        var s = multiState()
        return s ? s[name] : backend.multiEdit[name]
    }
    onMultiCtlChanged: pushMulti()
    Connections {
        target: root.multiCtl
        ignoreUnknownSignals: true
        function onModeChanged() { root.pushMulti() }
        function onProportionalChanged() { root.pushMulti() }
        function onMultiplierChanged() { root.pushMulti() }
        function onFrequencyChanged() { root.pushMulti() }
        function onSeedChanged() { root.pushMulti() }
        function onSignedRangeChanged() { root.pushMulti() }
        function onAmplitudeChanged() { root.pushMulti() }
    }

    // While a bar or keyframes are dragged, as in the Timeline: C goes to the next mode, Up /
    // Down change the mode's main setting (Linear: proportional; Multiply: the multiplier;
    // Periodic: the frequency; Random: the seed). The drag is shown again with the new ratios.
    function multiKey(key) {
        var m = multiMode
        if (key === Qt.Key_C) {
            setMulti("mode", (m + 1) % 7)
        } else {
            var up = key === Qt.Key_Up
            if (m === 1)
                setMulti("proportional", !multiValue("proportional"))
            else if (m === 4)
                setMulti("multiplier", Math.max(0.05, Number(multiValue("multiplier")) + (up ? 0.1 : -0.1)))
            else if (m === 5)
                setMulti("frequency", Math.max(0, Number(multiValue("frequency")) + (up ? 0.05 : -0.05)))
            else if (m === 6)
                setMulti("seed", Math.max(0, Number(multiValue("seed")) + (up ? 1 : -1)))
        }
        if (stripDragging)
            backend.stripRedo()
        else
            updateKeyPlan()
    }

    // The Outliner's own mode dropdown (when it is not inside the Timeline, whose tab bar has
    // Autograph's): the modes, then the setting of the chosen one.
    function openMultiMenu(item) {
        var entries = backend.multiModes()
        var m = multiMode
        var opts = []
        if (m === 1) opts.push({ id: "opt:proportional", label: "Proportional", checked: !!multiValue("proportional") })
        if (m === 4) opts.push({ id: "num:multiplier", label: "Multiplier: " + Number(multiValue("multiplier")).toFixed(2) + "…" })
        if (m === 5) opts.push({ id: "num:frequency", label: "Frequency: " + Number(multiValue("frequency")).toFixed(2) + "…" })
        if (m === 6) {
            opts.push({ id: "num:seed", label: "Seed: " + multiValue("seed") + "…" })
            opts.push({ id: "num:amplitude", label: "Amplitude: " + Number(multiValue("amplitude")).toFixed(2) + "…" })
        }
        if (m === 5 || m === 6) opts.push({ id: "opt:signedRange", label: "Signed range", checked: !!multiValue("signedRange") })
        if (opts.length) {
            entries.push({ id: "", label: "", icon: "", sep: true, sub: [] })
            for (var i = 0; i < opts.length; ++i)
                entries.push({ id: opts[i].id, label: opts[i].label, icon: "", sep: false, sub: [], checked: opts[i].checked })
        }
        openList(item, entries, String(m), function(id) {
            id = String(id)
            if (id.indexOf("opt:") === 0) {
                root.setMulti(id.slice(4), !root.multiValue(id.slice(4)))
            } else if (id.indexOf("num:") === 0) {
                var name = id.slice(4)
                root.openInput(item, String(root.multiValue(name)), function(text) {
                    var v = parseFloat(String(text).replace(",", "."))
                    if (!isNaN(v))
                        root.setMulti(name, name === "seed" ? Math.round(v) : v)
                })
            } else if (id !== "") {
                root.setMulti("mode", parseInt(id))
            }
        })
    }

    // Right-click menus. The popup hangs below its parent item, so a small anchor is put
    // where the mouse is.
    Item { id: menuAnchor; width: 1; height: 1 }

    // Put the invisible anchor item where the mouse is, so that a menu opens there.
    function placeMenu(item, x, y) {
        var q = item.mapToItem(root, x, y)
        menuAnchor.x = q.x
        menuAnchor.y = q.y
    }

    // The layer menu is the Timeline's own (components/OlNativeMenu.qml reads it), laid out by
    // the backend in the Outliner's order. An entry whose id starts with "n:" is one of
    // Autograph's: "n:<its place in Autograph's menu>|<its entryID>".
    OlNativeMenu {
        id: nativeMenu
        timelineItem: root.backend.nativeTimelineItem
    }

    // Run an entry of the Timeline's own right-click menu. `id` is "n:<path>|<entryID>", as the
    // backend wrote it into the menu.
    function nativeAct(onLayer, id) {
        var text = String(id)
        var cut = text.lastIndexOf("|")
        if (!nativeMenu.trigger(onLayer, text.substring(2, cut), text.substring(cut + 1)))
            backend.message(nativeMenu.error !== "" ? nativeMenu.error : "Autograph did not run this command.")
        backend.refreshNow()
    }

    // The right-click menu of a layer: the Timeline's own menu, read now and arranged by the
    // backend.
    function layerMenuEntries(uid) {
        backend.menuOn(uid)         // a row that is not selected is selected first: the menu is for the selection
        return backend.layerMenuNative(uid, nativeMenu.ready ? nativeMenu.read(true) : "[]")
    }

    // Open that menu at the mouse and run the choice: one of the Outliner's own commands, or one of
    // the Timeline's.
    function openLayerMenu(item, x, y, rowItem) {
        placeMenu(item, x, y)
        var uid = rowItem.row.uid
        // an audio track has the Outliner's own short menu: the Timeline's is for layers
        var entries = rowItem.isAudio ? (backend.menuOn(uid), backend.layerMenu(uid)) : layerMenuEntries(uid)
        openList(menuAnchor, entries, "", function(id) {
            if (id === "rename")
                rowItem.startRename()
            else if (id === "savePreset")
                // the name it is saved under (the Presets panel shows it under Layer Presets)
                root.openInput(menuAnchor, root.backend.layerName(uid), function(text) { root.backend.saveLayerPreset(uid, text) })
            else if (String(id).indexOf("n:") === 0)
                root.nativeAct(true, id)
            else
                root.backend.layerAction(uid, id)
        })
    }

    // The right-click menu of the empty area: Add Layer, the Timeline's Paste, and the selection
    // commands.
    function emptyMenuEntries() {
        var out = [ { id: "add", label: "Add Layer\u2026", icon: root.appIcons + "Params/Add_Element" } ]
        var native = nativeMenu.ready ? JSON.parse(nativeMenu.read(false)) : []
        for (var i = 0; i < native.length; ++i) {
            if (native[i].eid === "paste")
                out.push({ id: "n:" + native[i].path + "|paste", label: native[i].label, icon: native[i].icon, off: !native[i].enabled })
        }
        out.push({ id: "", label: "", sep: true })
        out.push({ id: "all", label: "Select All", icon: root.appIcons + "Timeline/Select_All" })
        out.push({ id: "none", label: "Deselect All" })
        out.push({ id: "fit", label: "Show Whole Composition" })
        return out
    }

    // Open that menu at the mouse and run the choice.
    function openEmptyMenu(item, x, y) {
        placeMenu(item, x, y)
        openList(menuAnchor, emptyMenuEntries(), "",
                 function(id) {
                     if (id === "add") root.openAddMenu(menuAnchor)
                     else if (String(id).indexOf("n:") === 0) root.nativeAct(false, id)
                     else if (id === "all") root.backend.selectAll()
                     else if (id === "none") root.backend.clearSelection()
                     else root.backend.fitView()
                 })
    }

    // Test hooks: the Outliner's test calls these by name.
    function layerMenuJson(uid) { return JSON.stringify(layerMenuEntries(uid)) }
    function emptyMenuJson() { return JSON.stringify(emptyMenuEntries()) }
    function nativeMenuState() { return (nativeMenu.ready ? "ready" : "no timeline") + (nativeMenu.busy ? " busy" : " idle") + " " + nativeMenu.error }

    // Something dragged in from the Project panel (components/OlDropArea.qml): the line shows
    // between rows; y is relative to the list.
    property bool extDrag: false

    // Something dragged in from the Project panel moved over the list: show where the new layer
    // would go.
    // A sound dragged over the audio pane, at height y of its list (above it: over the pane's
    // head): the line where the new track would go. Over the head: above the first track.
    function audioLineAt(y) {
        extDrag = true
        var cy = Math.max(0, y) + audioList.contentY
        var i = audioList.indexAt(10, cy)
        var item = i >= 0 ? audioList.itemAtIndex(i) : null
        var first = audioList.count > 0 ? audioList.itemAtIndex(0) : null
        if (y < 0 && first && first.isLayer) {
            dropRow = first.row.id; dropTarget = first.row.uid; dropWhere = "before"
        } else if (!item) {
            var last = audioList.count > 0 ? audioList.itemAtIndex(audioList.count - 1) : null
            dropRow = last ? last.row.id : -1; dropTarget = -1; dropWhere = "end"
        } else {
            dropRow = item.row.id
            dropTarget = item.row.uid
            // on a row of a track's folder: below that track
            dropWhere = !item.isLayer ? "after" : ((cy - item.y) < item.height / 2 ? "before" : "after")
        }
    }
    function audioLineClear() {
        extDrag = false
        dropWhere = ""
        dropRow = -1
    }
    // The source input of the audio track at (x, y) of the audio pane, or -1.
    function audioSlotAt(x, y) {
        var ly = y - audioList.y
        var i = ly >= 0 ? audioList.indexAt(10, ly + audioList.contentY) : -1
        var item = i >= 0 ? audioList.itemAtIndex(i) : null
        if (!item || !item.isLayer || !item.sourceSlotItem || !item.sourceSlotItem.visible)
            return -1
        var slot = item.sourceSlotItem
        var p = slot.mapFromItem(audioPane, x, y)
        var pad = 5 * root.u
        if (p.x < -pad || p.x > slot.width + pad || p.y < 0 || p.y > slot.height)
            return -1
        dropSlotAll = !!item.st.selected && backend.selectionCount > 1
        return item.row.uid
    }
    function audioDropped(data) {
        var target = dropTarget, where = dropWhere
        extDrag = false
        dropWhere = ""
        dropRow = -1
        backend.dropSounds(data, target, where === "" ? "end" : where)
    }

    function extMoved(y) {
        extDrag = true
        var cy = y + list.contentY
        var i = list.indexAt(10, cy)
        var item = i >= 0 ? list.itemAtIndex(i) : null
        if (!item) {
            var last = list.count > 0 ? list.itemAtIndex(list.count - 1) : null
            dropRow = last ? last.row.id : -1
            dropTarget = -1
            dropWhere = "end"
            return
        }
        dropRow = item.row.id
        dropTarget = item.row.uid
        dropWhere = (cy - item.y) < item.height / 2 ? "before" : "after"
    }

    // That drag ended; when it was dropped here, tell the backend where the new layer belongs.
    function extEnd(dropped) {
        if (dropped)
            backend.externalDropEnd(dropTarget, dropWhere)
        extDrag = false
        dropWhere = ""
        dropRow = -1
        dropSlotUid = -1
    }

    // A source dragged from the Project / Sources panel over a layer's source input: it will
    // replace that layer's source, and every selected layer's when the layer is selected.
    property int dropSlotUid: -1
    property bool dropSlotAll: false

    // The layer whose source input is at (x, y) of the drop area (the list's place), or -1.
    function sourceSlotAt(x, y) {
        var i = list.indexAt(10, y + list.contentY)
        var item = i >= 0 ? list.itemAtIndex(i) : null
        if (!item || !item.isLayer || !item.st.hasSource || !item.sourceSlotItem || !item.sourceSlotItem.visible || !dropLoader.item)
            return -1
        var slot = item.sourceSlotItem
        var p = slot.mapFromItem(dropLoader.item, x, y)
        var pad = 5 * root.u
        if (p.x < -pad || p.x > slot.width + pad || p.y < 0 || p.y > slot.height)
            return -1
        dropSlotAll = !!item.st.selected && backend.selectionCount > 1
        return item.row.uid
    }

    // The drag is over a layer's source input (uid) or left it (-1): the input is framed instead of
    // the list showing a line.
    function slotHovered(uid) {
        dropSlotUid = uid
        if (uid >= 0) {             // no "new layer" line while over an input
            extDrag = false
            dropWhere = ""
            dropRow = -1
        }
    }

    // Test hook: is the source input of this layer found at its own centre?
    function sourceSlotProbe(uid) {
        var item = null
        for (var i = 0; i < list.count && !item; ++i) {
            var it = list.itemAtIndex(i)
            if (it && it.isLayer && it.row.uid === uid)
                item = it
        }
        if (!item || !item.sourceSlotItem || !dropLoader.item)
            return -2
        var c = item.sourceSlotItem.mapToItem(dropLoader.item, item.sourceSlotItem.width / 2, item.sourceSlotItem.height / 2)
        return sourceSlotAt(c.x, c.y)
    }

    // The mouse was let go after a tree drag: move the layers (with Ctrl: duplicate them) to where
    // the mark is.
    function dragDropped(copy) {
        if (dragging && dropWhere !== "") {
            if (copy)
                backend.dropLayerCopy(dragUid, dropTarget, dropWhere)      // Ctrl: duplicate
            else
                backend.dropLayer(dragUid, dropTarget, dropWhere)
        }
        dragging = false
        dropWhere = ""
        dropRow = -1
    }

    // Zoom the time axis around a point of the strip area (factor < 1 zooms in).
    function zoomAt(x, factor) {
        var t = xt(x)
        var s = Math.max(0.05, Math.min(36000, span * factor))
        var start = t - (x / stripWidth) * s
        backend.setView(start, start + s)
    }

    // Scroll the time view by dx pixels.
    function pan(dx) {
        var dt = dx / pxPerSec
        backend.setView(backend.viewStart - dt, backend.viewEnd - dt)
    }

    // ---------------------------------------------------------------- popups
    // A dropdown list below `item`; `done(id)` gets the chosen entry's id.
    function openList(item, entries, current, done) {
        listPopup.show(item, entries, current, done, false)
    }

    // A small text field below `item`; `done(text)` is called when Enter is pressed.
    function openInput(item, text, done) {
        inputPopup.parent = item
        inputPopup.done = done
        inputField.text = text
        inputPopup.open()
        inputField.forceActiveFocus()
        inputField.selectAll()
    }

    // Dropdown lists, right-click menus and the add-layer list (entries may have a list beside
    // them). The icons are Autograph's own and keep their colours.
    MenuPopup { id: listPopup; namePrefix: "ol"; minWidth: 210 * root.u; matchParentWidth: true; tintIcons: false }

    // Carries the selected layers out of the panel as a system drag. The data says nothing:
    // whoever takes the drop reads the Timeline's selection, which is the Outliner's.
    Item {
        id: dragProxy
        Drag.dragType: Drag.Automatic
        Drag.supportedActions: Qt.CopyAction
        Drag.mimeData: { "application/x-ag4d-layers": "selection" }
        Drag.onDragFinished: Drag.active = false
    }

    // Generator list of a layer's source: the Attributes panel's popup.
    EffectPopup {
        id: effectPopup
        backend: root.backend
    }

    // The same kind of popup for a choice by name: the composition, the audio mix (with the
    // project's sounds beside it) and the sound of an audio track.
    PickPopup { id: pickPopup; objectName: "olPick"; namePrefix: "olPick" }

    function openCompositions(item) {
        pickPopup.openAt(item, [{ title: "", placeholder: "Type a composition's name", rows: 10,
                                  items: backend.compositionList(), empty: "The project has no composition yet." }],
                         function(list, entry) { root.backend.setComposition(entry.id) })
    }
    // Left: which audio mix the composition plays. Right: the project's sounds; one of them
    // becomes a new track of that mix (a composition without a mix gets one first).
    function openAudio(item) {
        pickPopup.openAt(item, [{ title: "Audio mix of this composition", placeholder: "Type an audio mix's name", rows: 8,
                                  items: backend.audioMixList() },
                                { title: "Add a track", placeholder: "Type a sound's name", rows: 8,
                                  items: backend.audioSources(), empty: "The project has no sound yet. Import one in the Sources panel." }],
                         function(list, entry) {
                             if (list === 0)
                                 root.backend.setAudioMix(entry.id)
                             else
                                 root.backend.addAudioTrack(entry.id)
                         })
    }
    // The source slot of an audio track: the project's sounds.
    function openAudioSource(item, uid) {
        pickPopup.openAt(item, [{ title: "Sound of this track", placeholder: "Type a sound's name", rows: 8,
                                  items: backend.audioSources(), empty: "The project has no sound yet. Import one in the Sources panel." }],
                         function(list, entry) { root.backend.setAudioSource(uid, entry.id) })
    }

    // Tree arrow: a filled triangle, pointing right when closed.
    component Tri: Item {
        id: tri
        property bool collapsed: false
        signal clicked()
        implicitWidth: 18 * root.u
        implicitHeight: 22 * root.u
        Canvas {
            anchors.centerIn: parent
            width: 10
            height: 10
            scale: root.u
            rotation: tri.collapsed ? 0 : 90
            property color fill: triArea.containsMouse ? "white" : "#d8d8d8"
            onFillChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                ctx.fillStyle = fill
                ctx.beginPath()
                ctx.moveTo(2, 1)
                ctx.lineTo(9, 5)
                ctx.lineTo(2, 9)
                ctx.closePath()
                ctx.fill()
            }
        }
        MouseArea { id: triArea; anchors.fill: parent; hoverEnabled: true; onClicked: tri.clicked() }
    }

    UICore.Popup {
        id: inputPopup
        property var done: null
        x: 0
        y: parent ? parent.height + 2 : 0
        padding: 6 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        contentItem: UICore.TextLineInput {
            id: inputField
            implicitWidth: 170 * root.u
            onAccepted: {
                var fn = inputPopup.done
                var text = inputField.text
                inputPopup.close()
                if (fn && text.trim() !== "")
                    fn(text)
            }
            UICore.MouseDefocuser.enabled: false
        }
    }

    component BarButton: Rectangle {
        id: bb
        property alias iconPath: bbBtn.iconPath
        property alias tip: bbBtn.tip
        // "on": the background turns blue (the opacity box's shade); the icon keeps its colour
        property bool lit: false
        signal clicked()
        implicitWidth: 26 * root.u
        implicitHeight: 22 * root.u
        radius: 2 * root.u
        color: lit ? root.onColor : root.buttonColor
        IconBtn { id: bbBtn; anchors.fill: parent; onClicked: bb.clicked() }
    }

    component ChoiceBox: Rectangle {
        id: cb
        property string text: ""
        property string iconUrl: ""
        signal activated()
        implicitHeight: 22 * root.u
        radius: 4 * root.u
        color: cbHover.hovered ? root.fieldHoverColor : root.fieldColor
        border.width: 1
        border.color: root.fieldBorderColor
        HoverHandler { id: cbHover }
        IconImage {
            visible: cb.iconUrl !== ""
            x: 6 * root.u
            anchors.verticalCenter: parent.verticalCenter
            source: cb.iconUrl
            sourceSize: Qt.size(14 * root.u, 14 * root.u)
            color: UICore.Theme.textColor
        }
        UICore.Text {
            anchors.left: parent.left
            anchors.leftMargin: (cb.iconUrl !== "" ? 26 : 8) * root.u
            anchors.right: cbArrow.left
            anchors.verticalCenter: parent.verticalCenter
            text: cb.text
            elide: Text.ElideRight
        }
        Chevron { id: cbArrow; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; enabled: false }
        MouseArea { anchors.fill: parent; onClicked: cb.activated() }
    }

    Item {
        id: content
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        width: root.contentWidth

        // ------------------------------------------------------------ header: tools | ruler
        Rectangle {
            id: header
            width: parent.width
            height: 52 * root.u + root.barHeight
            color: root.barColor

            // The titles of the rows' sections: drag to reorder, right click to show or hide.
            ColumnBar {
                objectName: "olSections"
                namePrefix: "ol"
                y: parent.height - height
                width: root.treeWidth
                height: root.barHeight
                lineColor: root.lineColor
                columns: root.secLayout
                resizable: true         // only the sections that say so (Settings)
                minWidth: 86 * root.u
                onResized: function(id, width) {
                    // no wider than the tree can pay for: it keeps its least width
                    var s = root.sec(id), t = root.secTree
                    var most = s && t ? s.width + Math.max(0, t.width - 60 * root.u) : width
                    root.backend.setSectionWidth(id, Math.min(width, most) / root.u)
                }
                onMoved: function(id, to) { root.backend.moveSection(id, to) }
                onMenuRequested: function(item, x, y) {
                    var q = item.mapToItem(header, x, y)
                    sectionAnchor.x = q.x
                    sectionAnchor.y = q.y
                    listPopup.showSticky(sectionAnchor, root.backend.sectionMenu(), function(id) { return root.backend.toggleSection(id) })
                }
            }
            Item { id: sectionAnchor; width: 1; height: 1 }

            RowLayout {
                x: 4 * root.u
                y: 3 * root.u
                width: root.treeWidth - 8 * root.u
                height: 24 * root.u
                spacing: 4 * root.u
                BarButton {
                    id: addBtn
                    objectName: "olAdd"
                    iconPath: "Timeline/Add_Layers"
                    tip: "Add a layer: choose its kind"
                    enabled: root.backend.hasComposition
                    onClicked: root.openAddMenu(addBtn)
                }
                BarButton {
                    objectName: "olBack"
                    iconPath: "Viewer/Go_To_Upper_Composition"
                    tip: "Back to the composition you came from"
                    enabled: root.backend.canGoBack
                    opacity: enabled ? 1 : 0.5
                    onClicked: root.backend.goBack()
                }
                ChoiceBox {
                    id: compChoice
                    objectName: "olComposition"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 80 * root.u
                    Layout.maximumWidth: 200 * root.u
                    iconUrl: root.appIcons + "Medias_Types/Composition"
                    text: root.backend.hasComposition ? root.backend.compName : "No composition"
                    onActivated: root.openCompositions(compChoice)
                }
                // The audio mix the composition plays, and the way to add an audio track
                ChoiceBox {
                    id: audioChoice
                    objectName: "olAudio"
                    Layout.preferredWidth: (root.backend.hasAudio ? 104 : 46) * root.u
                    Layout.minimumWidth: 46 * root.u
                    iconUrl: root.appIcons + "ProjectWindow/Audio_Mix"
                    text: root.backend.hasAudio ? root.backend.audioName : ""
                    opacity: root.backend.hasComposition ? 1 : 0.5
                    onActivated: if (root.backend.hasComposition) root.openAudio(audioChoice)
                    UICore.ToolTip {
                        visible: audioHover.hovered
                        delay: 800
                        text: "Audio: the audio mix this composition plays, and the sounds of the project to add as tracks"
                    }
                    HoverHandler { id: audioHover }
                }
                ChoiceBox {
                    id: linkChoice
                    objectName: "olLink"
                    Layout.preferredWidth: 110 * root.u
                    Layout.minimumWidth: 60 * root.u
                    iconUrl: root.appIcons + "Panels/Panel_Renderer"
                    text: root.backend.link !== "" ? root.backend.link : "Not linked"
                    onActivated: root.openList(linkChoice, root.backend.viewers, root.backend.link,
                                               function(id) { root.backend.setLink(id) })
                    UICore.ToolTip {
                        visible: linkHover.hovered
                        delay: 800
                        text: "Follow a viewer: the Outliner shows the composition that viewer shows"
                    }
                    HoverHandler { id: linkHover }
                }
                BarButton {
                    objectName: "olCurves"
                    visible: !root.hosted       // inside the Timeline, its own graph button does this
                    iconPath: "Timeline/Graph_Editor"
                    lit: root.backend.curveMode
                    tip: root.backend.curveMode ? "Back to the strips" : "Curve editor: the curves of the selected layers' keyframed values, in place of the strips"
                    enabled: root.backend.hasTimeline
                    opacity: enabled ? 1 : 0.5
                    onClicked: root.backend.setCurveMode(!root.backend.curveMode)
                }
                Item { Layout.fillWidth: true }
            }

            // current time
            Row {
                x: 8 * root.u
                y: 29 * root.u
                height: 20 * root.u
                spacing: 14 * root.u
                UICore.Text {
                    id: timecodeText
                    objectName: "olTimecode"
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.backend.timecode
                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.openInput(timecodeText, (root.backend.time).toFixed(3),
                                                  function(text) { var v = parseFloat(text); if (!isNaN(v)) root.backend.setTime(v) })
                    }
                    UICore.ToolTip { visible: tcHover.hovered; delay: 800; text: "Current time. Click to type a time in seconds" }
                    HoverHandler { id: tcHover }
                }
                Rectangle { width: 1; height: 12 * root.u; anchors.verticalCenter: parent.verticalCenter; color: root.lineColor }
                UICore.Text {
                    id: frameText
                    objectName: "olFrame"
                    anchors.verticalCenter: parent.verticalCenter
                    text: ("00000" + Math.max(0, root.backend.frame)).slice(-5)
                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.openInput(frameText, String(root.backend.frame),
                                                  function(text) { var v = parseInt(text); if (!isNaN(v)) root.backend.setTime(v / root.backend.fps) })
                    }
                }
            }

            // The curve editor's tools, above it and in line with the buttons on the left. They
            // are Autograph's own (the Timeline's curve toolbar), worked through OlCurvePane.
            Row {
                objectName: "olCurveTools"
                visible: root.backend.curveMode
                x: root.stripX + 4 * root.u
                y: 3 * root.u
                height: 24 * root.u
                spacing: 4 * root.u
                // Value graph | Retime graph: one switch, the chosen side in the "on" colour
                Rectangle {
                    objectName: "olCurveGraph"
                    width: graphSwitch.width + 2 * Math.round(root.u)
                    height: 22 * root.u
                    radius: 3 * root.u
                    color: root.fieldColor
                    border.width: 1
                    border.color: root.fieldBorderColor
                    Row {
                        id: graphSwitch
                        anchors.centerIn: parent
                        spacing: 0
                        BarButton {
                            objectName: "olCurveValue"
                            implicitWidth: 30 * root.u
                            implicitHeight: 20 * root.u
                            color: lit ? root.onColor : "transparent"
                            iconPath: "Timeline/Value_Graph"
                            lit: curvePane.graph === "valueGraph"
                            tip: "Value graph: the values over time"
                            onClicked: curvePane.setGraph("valueGraph")
                        }
                        BarButton {
                            objectName: "olCurveRetime"
                            implicitWidth: 30 * root.u
                            implicitHeight: 20 * root.u
                            color: lit ? root.onColor : "transparent"
                            iconPath: "Timeline/Retime_Graph"
                            lit: curvePane.graph === "retimeGraph"
                            tip: "Retime graph: the speed along the values"
                            onClicked: curvePane.setGraph("retimeGraph")
                        }
                    }
                }
                Item { width: 8 * root.u; height: 1 }
                BarButton {
                    objectName: "olCurvePrev"
                    iconPath: "Timeline/Jump_to_Previous_Keyframes_Duo"
                    tip: "Go to the previous keyframe"
                    onClicked: curvePane.tool("goToPrev")
                }
                BarButton {
                    objectName: "olCurveNext"
                    iconPath: "Timeline/Jump_to_Next_Keyframes_Duo"
                    tip: "Go to the next keyframe"
                    onClicked: curvePane.tool("goToNext")
                }
                BarButton {
                    objectName: "olCurveConstrain"
                    iconPath: "Timeline/Constrain_XY"
                    lit: curvePane.constrain
                    tip: "Constrain a dragged keyframe to one direction (time or value)"
                    onClicked: curvePane.setConstrain(!curvePane.constrain)
                }
                Item { width: 6 * root.u; height: 1 }
                BarButton {
                    objectName: "olCurveFit"
                    iconPath: "Viewer/Frame_Selected_Objects"
                    tip: "Frame the curves (F with the mouse over them)"
                    onClicked: curvePane.fit()
                }
            }

            // ruler: click or drag to set the time
            Item {
                id: ruler
                objectName: "olRuler"
                x: root.stripX
                y: root.barHeight
                width: root.stripWidth
                height: parent.height - root.barHeight
                clip: true
                readonly property var steps: [0.04, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600]
                readonly property real step: {
                    for (var i = 0; i < steps.length; ++i)
                        if (steps[i] * root.pxPerSec >= 70 * root.u)
                            return steps[i]
                    return 3600
                }
                readonly property int first: Math.floor(root.backend.viewStart / step)
                readonly property int count: Math.min(200, Math.ceil(root.span / step) + 2)
                Repeater {
                    model: ruler.count
                    Item {
                        required property int index
                        readonly property real t: (ruler.first + index) * ruler.step
                        x: root.tx(t)
                        Rectangle { y: 18 * root.u; width: 1; height: 8 * root.u; color: root.lineColor }
                        UICore.Text {
                            x: 4 * root.u
                            y: 6 * root.u
                            color: UICore.Theme.disabledTextColor
                            text: ruler.step >= 1 ? root.pad2(Math.round(parent.t)) + "s" : parent.t.toFixed(2) + "s"
                        }
                    }
                }
                // the composition's range
                Rectangle {
                    objectName: "olCompRange"
                    x: root.tx(root.backend.compStart)
                    y: 30 * root.u
                    width: Math.max(2, root.backend.compDuration * root.pxPerSec)
                    height: 16 * root.u
                    radius: 2 * root.u
                    color: "#3a4048"
                    Rectangle { width: 6 * root.u; height: parent.height; color: "#9aa3ad"; radius: 2 * root.u }
                    Rectangle { anchors.right: parent.right; width: 6 * root.u; height: parent.height; color: "#9aa3ad"; radius: 2 * root.u }
                    UICore.ToolTip { visible: rangeHover.hovered; delay: 800; text: "The composition's duration" }
                    HoverHandler { id: rangeHover }
                }
                MouseArea {
                    anchors.fill: parent
                    preventStealing: true
                    onPressed: function(mouse) { root.backend.setTime(root.xt(mouse.x)) }
                    onPositionChanged: function(mouse) { if (pressed) root.backend.setTime(root.xt(mouse.x)) }
                    onWheel: function(wheel) {
                        if (wheel.modifiers & Qt.ShiftModifier) root.pan(wheel.angleDelta.y)
                        else root.zoomAt(wheel.x, wheel.angleDelta.y > 0 ? 0.8 : 1.25)
                    }
                    onDoubleClicked: root.backend.fitView()
                }
            }

            // How several selected bars or keyframes move together (the Timeline's "Uniform"
            // dropdown; inside the Timeline its own one in the tab bar is used). Above the
            // strips at the right, in line with the curve editor's tools, with the mode's name
            // beside its icon.
            Rectangle {
                id: multiBtn
                objectName: "olMulti"
                visible: !root.hosted
                readonly property string label: root.multiMode === 2 ? "Relative" : root.multiModeNames[Math.max(0, Math.min(6, root.multiMode))]
                x: root.stripX + root.stripWidth - width - 6 * root.u
                y: 3 * root.u
                width: multiRow.implicitWidth + 14 * root.u
                height: 22 * root.u
                radius: 2 * root.u
                color: multiHover.hovered ? Qt.lighter(root.buttonColor, 1.25) : root.buttonColor
                Row {
                    id: multiRow
                    anchors.centerIn: parent
                    spacing: 5 * root.u
                    IconImage {
                        anchors.verticalCenter: parent.verticalCenter
                        // (Autograph names a "Uniform" icon its resources do not have: MultiEdit stands in)
                        source: root.appIcons + "Params/MultiEditParams/" + (root.multiMode <= 0 ? "MultiEdit" : root.multiModeNames[Math.min(6, root.multiMode)])
                        sourceSize: Qt.size(15 * root.u, 15 * root.u)
                        color: UICore.Theme.textColor
                    }
                    UICore.Text {
                        objectName: "olMultiLabel"
                        anchors.verticalCenter: parent.verticalCenter
                        text: multiBtn.label
                    }
                    Chevron { anchors.verticalCenter: parent.verticalCenter; enabled: false }
                }
                HoverHandler { id: multiHover }
                // the list hangs below the button and ends at its right edge, inside the panel
                Item {
                    id: multiAnchor
                    width: Math.max(listPopup.minWidth, multiBtn.width)
                    x: multiBtn.width - width
                    height: parent.height
                }
                MouseArea { anchors.fill: parent; onClicked: root.openMultiMenu(multiAnchor) }
                UICore.ToolTip {
                    visible: multiHover.hovered
                    delay: 800
                    text: "Several selected: " + multiBtn.label
                          + "\nHow the other selected bars and keyframes follow the dragged one (the Timeline's mode)"
                          + "\nWhile dragging: C = next mode, Up / Down = its setting"
                }
            }
        }

        Rectangle {
            id: banner
            visible: !root.backend.hasTimeline
            y: header.height
            width: parent.width
            height: visible ? bannerText.implicitHeight + 10 * root.u : 0
            color: "#4a3a1a"
            UICore.Text {
                id: bannerText
                anchors.fill: parent
                anchors.margins: 5 * root.u
                wrapMode: Text.Wrap
                text: "Open Panels > Timeline once. The Outliner uses it for the current time and the selection; it can stay a hidden tab."
            }
        }

        // ------------------------------------------------------------ rows
        UICore.DesktopListView {
            id: list
            objectName: "olList"
            y: header.height + banner.height
            width: parent.width
            height: parent.height - y - footer.height - audioPane.height
            bottomMargin: 0
            model: root.backend.rows
            reuseItems: false
            // while a drag scrolls the list, the row it started on must stay alive
            cacheBuffer: scroller.active ? 200000 : 320
            focus: true
            delegate: rowDelegate
            // Keys that Autograph also uses as shortcuts belong to the list while it has the
            // keyboard. Left / Right only with a layer selected: without one they stay
            // Autograph's.
            Keys.onShortcutOverride: function(event) { event.accepted = root.ownKey(event) }
            Keys.onPressed: function(event) {
                if (root.multiKeyNow(event)) {      // during a drag: the multi-edit mode
                    root.multiKey(event.key)
                    event.accepted = true
                    return
                }
                // the panel's own shortcuts first (ap_shortcuts.py: Alt + G groups under a null)
                var command = root.backend.shortcutAction(event.key, event.modifiers)
                if (command !== "") {
                    root.backend.runShortcut(command)
                    event.accepted = true
                    return
                }
                if (root.arrowKey(event) !== "") {
                    // Up / Down: the layer above / below. Right opens a layer's children (or
                    // its key rows), Left closes them.
                    var at = root.backend.keyNav(root.arrowKey(event), (event.modifiers & Qt.ShiftModifier) !== 0)
                    if (at >= 0)
                        Qt.callLater(function() { root.rowIntoView(at) })
                    event.accepted = true
                } else if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
                    root.backend.removeSelected()
                    event.accepted = true
                } else if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
                    root.backend.selectAll()
                    event.accepted = true
                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2) {
                    var primary = root.primaryRow()
                    if (primary)
                        primary.startRename()
                    event.accepted = true
                }
            }
        }

        // Compositions and footage dragged in from the Project panel: handed to the Timeline,
        // which makes the layer. In a file of its own so that a failure stays there.
        Loader {
            id: dropLoader
            objectName: "olDrop"
            x: 0
            y: list.y
            width: parent.width
            height: list.height
            active: root.backend.nativeTimelineItem !== null
            source: "components/OlDropArea.qml"
            onLoaded: {
                item.timelineItem = Qt.binding(function() { return root.backend.nativeTimelineItem })
                item.slotAt = function(x, y) { return root.sourceSlotAt(x, y) }
                item.hoverSlot.connect(function(uid) { root.slotHovered(uid) })
                item.droppedOnSlot.connect(function(uid, data) { root.backend.dropSourceOn(uid, data) })
                item.hover.connect(function(y) { root.extMoved(y) })
                item.aboutToDrop.connect(function() { root.backend.externalDropBegin() })
                item.finished.connect(function(dropped) { root.extEnd(dropped) })
                // layer presets from the Presets panel: a layer where the line is
                item.presetCheck = function(data) { return root.backend.presetIsLayer(data) }
                item.presetDropped.connect(function(data) { root.backend.dropLayerPreset(data, root.dropTarget, root.dropWhere) })
            }
        }

        // Below the rows: click clears the selection; wheel zooms on the strip side.
        MouseArea {
            x: 0
            y: list.y + Math.max(0, Math.min(list.height, list.contentHeight - list.contentY))
            width: parent.width
            height: Math.max(0, list.y + list.height - y)
            id: emptyArea
            preventStealing: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property bool menu: false
            onPressed: function(mouse) {
                menu = mouse.button === Qt.RightButton
                if (menu)
                    root.openEmptyMenu(emptyArea, mouse.x, mouse.y)
                else
                    root.marqueeBegin(emptyArea, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
            }
            onPositionChanged: function(mouse) { if (pressed && !menu) root.marqueeMove(emptyArea, mouse.x, mouse.y) }
            onReleased: if (!menu) root.marqueeEnd()
            onCanceled: root.marqueeEnd()
            onWheel: function(wheel) {
                if (wheel.x < root.stripX) return
                if (wheel.modifiers & Qt.ShiftModifier) root.pan(wheel.angleDelta.y)
                else root.zoomAt(wheel.x - root.stripX, wheel.angleDelta.y > 0 ? 0.8 : 1.25)
            }
        }

        UICore.Text {
            visible: list.count === 0
            x: 12 * root.u
            y: list.y + 12 * root.u
            width: root.treeWidth - 24 * root.u
            wrapMode: Text.Wrap
            color: UICore.Theme.disabledTextColor
            text: !root.backend.hasComposition ? "The project has no composition yet."
                  : (root.backend.filterText !== "" || root.backend.keyOnly ? "No layer matches the filter."
                                                                             : "This composition has no layers. Use + to add one.")
        }

        // ------------------------------------------------------------ the audio pane
        // The tracks of the audio mix the composition plays, below the layers: rows of the same
        // kind in a list of their own. Its head is the divider: drag it up or down for the
        // pane's height. It holds the titles of the tracks' sections (ordered and hidden apart
        // from the layers') and the mix's name.
        Item {
            id: audioPane
            objectName: "olAudioPane"
            visible: root.backend.hasAudio
            y: list.y + list.height
            width: parent.width
            // the layers keep at least three rows
            readonly property real most: Math.max(root.rowHeight, content.height - header.height - banner.height - footer.height
                                                                  - audioHead.height - 3 * root.rowHeight)
            readonly property real body: !root.backend.audioOpen ? 0
                                         : Math.max(root.rowHeight, Math.min(most, root.backend.audioHeight * root.u))
            height: visible ? audioHead.height + body : 0
            clip: true

            Rectangle {
                id: audioHead
                objectName: "olAudioHead"
                width: parent.width
                height: root.rowHeight
                color: root.barColor
                Rectangle {     // the edge that is dragged
                    width: parent.width
                    height: Math.max(2, Math.round(2 * root.u))
                    color: headDrag.containsMouse || headDrag.pressed ? root.playheadColor : "#000000"
                }
                MouseArea {
                    id: headDrag
                    objectName: "olAudioDivider"
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.SplitVCursor
                    preventStealing: true
                    property real y0: 0
                    property real h0: 0
                    onPressed: function(mouse) {
                        root.focusList()
                        y0 = mapToItem(content, mouse.x, mouse.y).y
                        h0 = audioPane.body
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed)
                            return
                        var dy = mapToItem(content, mouse.x, mouse.y).y - y0
                        if (!root.backend.audioOpen) {      // folded: dragging up opens it
                            if (dy < -6 * root.u)
                                root.backend.setAudioOpen(true)
                            return
                        }
                        root.backend.setAudioHeight(Math.max(root.rowHeight, Math.min(audioPane.most, h0 - dy)) / root.u)
                    }
                    onDoubleClicked: root.backend.setAudioOpen(!root.backend.audioOpen)
                    UICore.ToolTip {
                        visible: headDrag.containsMouse && !headDrag.pressed
                        delay: 1200
                        text: "Audio tracks. Drag up or down for the height; double click folds them away"
                    }
                }
                // The titles of the tracks' sections: drag to reorder, right click to show or hide.
                ColumnBar {
                    objectName: "olAudioSections"
                    namePrefix: "ola"
                    y: parent.height - height - 1
                    width: root.treeWidth
                    height: root.barHeight
                    lineColor: root.lineColor
                    columns: root.asecLayout
                    resizable: true
                    minWidth: 86 * root.u
                    onResized: function(id, width) {
                        var s = root.secOf(root.asecLayout, id), t = root.secOf(root.asecLayout, "tree")
                        var most = s && t ? s.width + Math.max(0, t.width - 60 * root.u) : width
                        root.backend.setAudioSectionWidth(id, Math.min(width, most) / root.u)
                    }
                    onMoved: function(id, to) { root.backend.moveAudioSection(id, to) }
                    onMenuRequested: function(item, x, y) {
                        var q = item.mapToItem(audioHead, x, y)
                        headAnchor.x = q.x
                        headAnchor.y = q.y
                        listPopup.showSticky(headAnchor, root.backend.audioSectionMenu(), function(id) { return root.backend.toggleAudioSection(id) })
                    }
                }
                Item { id: headAnchor; width: 1; height: 1 }
                // strip side: fold arrow, the mix's icon and name, how many tracks
                Tri {
                    objectName: "olAudioFold"
                    x: root.stripX + 2 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    collapsed: !root.backend.audioOpen
                    onClicked: root.backend.setAudioOpen(!root.backend.audioOpen)
                }
                IconImage {
                    x: root.stripX + 24 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    source: root.appIcons + "ProjectWindow/Audio_Mix"
                    sourceSize: Qt.size(14 * root.u, 14 * root.u)
                    color: UICore.Theme.disabledTextColor
                }
                UICore.Text {
                    objectName: "olAudioTitle"
                    x: root.stripX + 44 * root.u
                    width: Math.max(10, parent.width - x - 8 * root.u)
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight
                    text: (root.backend.audioName ? root.backend.audioName : "Audio") + "   "
                          + (root.backend.audioCount === 1 ? "1 track" : root.backend.audioCount + " tracks")
                          + (root.backend.audioCount === 0 ? ": add a sound with the audio button above, or drop one here" : "")
                    color: UICore.Theme.disabledTextColor
                }
            }

            UICore.DesktopListView {
                id: audioList
                objectName: "olAudioList"
                y: audioHead.height
                width: parent.width
                height: audioPane.body
                visible: height > 0
                bottomMargin: 0
                model: root.backend.audioRows
                reuseItems: false
                cacheBuffer: scroller.active ? 200000 : 320
                delegate: rowDelegate
            }
            // Below the tracks: a click clears the selection, a drag draws a rectangle.
            MouseArea {
                id: audioEmpty
                x: 0
                y: audioList.y + Math.max(0, Math.min(audioList.height, audioList.contentHeight - audioList.contentY))
                width: parent.width
                height: Math.max(0, audioList.y + audioList.height - y)
                preventStealing: true
                onPressed: function(mouse) { root.marqueeBegin(audioEmpty, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0) }
                onPositionChanged: function(mouse) { if (pressed) root.marqueeMove(audioEmpty, mouse.x, mouse.y) }
                onReleased: root.marqueeEnd()
                onCanceled: root.marqueeEnd()
                onWheel: function(wheel) {
                    if (wheel.x < root.stripX) return
                    if (wheel.modifiers & Qt.ShiftModifier) root.pan(wheel.angleDelta.y)
                    else root.zoomAt(wheel.x - root.stripX, wheel.angleDelta.y > 0 ? 0.8 : 1.25)
                }
            }
            // strip side: before and after the composition
            Item {
                x: root.stripX
                y: audioList.y
                width: root.stripWidth
                height: audioList.height
                clip: true
                Rectangle {
                    x: root.tx(root.backend.compStart + root.backend.compDuration)
                    width: Math.max(0, parent.width - x)
                    height: parent.height
                    color: Qt.rgba(0, 0, 0, 0.28)
                }
                Rectangle {
                    width: Math.max(0, root.tx(root.backend.compStart))
                    height: parent.height
                    color: Qt.rgba(0, 0, 0, 0.28)
                }
            }
            // Sounds dragged in from the Project or Sources panel: on a track's source input the
            // sound replaces that track's, elsewhere it becomes a new track where the line is.
            DropArea {
                id: audioDrop
                objectName: "olAudioDrop"
                anchors.fill: parent
                readonly property string projectKey: "ProjectPanelDragMimeTypeKey"
                function check(drag) {
                    drag.accepted = false
                    if (drag.keys.indexOf(projectKey) < 0)
                        return
                    if (!root.backend.dragHasSound("" + drag.getDataAsString(projectKey))) {
                        root.audioLineClear()
                        root.slotHovered(-1)
                        return
                    }
                    drag.accepted = true
                    var uid = root.audioSlotAt(drag.x, drag.y)
                    root.slotHovered(uid)
                    if (uid < 0)
                        root.audioLineAt(drag.y - audioList.y)
                }
                onEntered: function(drag) { check(drag) }
                onPositionChanged: function(drag) { check(drag) }
                onDropped: function(drop) {
                    check(drop)
                    if (drop.accepted) {
                        var data = "" + drop.getDataAsString(projectKey)
                        var uid = root.audioSlotAt(drop.x, drop.y)
                        if (uid >= 0)
                            root.backend.dropSourceOn(uid, data)
                        else
                            root.audioDropped(data)
                    }
                    root.audioLineClear()
                    root.slotHovered(-1)
                }
                onExited: {
                    root.audioLineClear()
                    root.slotHovered(-1)
                }
            }
        }

        // strip side: end of the composition, playhead
        Item {
            x: root.stripX
            y: list.y
            width: root.stripWidth
            height: list.height
            clip: true
            Rectangle {     // after the composition's end
                x: root.tx(root.backend.compStart + root.backend.compDuration)
                width: Math.max(0, parent.width - x)
                height: parent.height
                color: Qt.rgba(0, 0, 0, 0.28)
            }
            Rectangle {     // before its start
                width: Math.max(0, root.tx(root.backend.compStart))
                height: parent.height
                color: Qt.rgba(0, 0, 0, 0.28)
            }
        }
        // ------------------------------------------------------------ the keyframe selection box
        // As in the Timeline: around the selected keyframes (two or more times), from the
        // earliest to the latest, over their rows. A side dragged scales their times about the
        // other side; a drag inside that starts neither on a keyframe nor on a layer's bar
        // moves them all by the same amount. backend.keyBox gives the box; its rows are counted
        // (tall / low rows above its top and bottom), since the heights are this file's.
        Item {
            id: boxClip
            x: root.stripX
            y: list.y
            width: root.stripWidth
            height: list.height
            clip: true
            readonly property var b: root.backend.keyBox
            readonly property real fr: 1 / Math.max(1, root.backend.fps)
            function snapT(t) { return Math.round(t / fr) * fr }
            // the box's times now, a gesture of its own included
            readonly property real t0: {
                if (!b.on) return 0
                if (root.keyGesture === "move") return b.t0 + snapT(root.keyGestureValue)
                if (root.keyGesture === "left") return Math.min(snapT(root.keyGestureValue), b.t1 - fr)
                return b.t0
            }
            readonly property real t1: {
                if (!b.on) return 0
                if (root.keyGesture === "move") return b.t1 + snapT(root.keyGestureValue)
                if (root.keyGesture === "right") return Math.max(snapT(root.keyGestureValue), b.t0 + fr)
                return b.t1
            }
            Rectangle {
                id: keyBoxRect
                objectName: "olKeyBox"
                readonly property real pad: 7 * root.u
                visible: !!boxClip.b.on && !root.backend.curveMode && root.keyGesture !== "drag"
                x: root.tx(boxClip.t0) - pad
                width: root.tx(boxClip.t1) - root.tx(boxClip.t0) + 2 * pad
                y: (boxClip.b.tall0 || 0) * root.rowHeight + (boxClip.b.low0 || 0) * root.paramRowHeight - list.contentY + 2 * root.u
                height: ((boxClip.b.tall1 || 0) - (boxClip.b.tall0 || 0)) * root.rowHeight
                        + ((boxClip.b.low1 || 0) - (boxClip.b.low0 || 0)) * root.paramRowHeight - 4 * root.u
                color: Qt.rgba(0.23, 0.5, 0.85, 0.08)
                border.width: Math.max(1, Math.round(root.u))
                border.color: root.playheadColor

                // inside: moves them all, unless the press is on a keyframe (that one is then
                // dragged as usual, by the row below) or on a layer's bar: the box reaches over
                // every row from the first selected keyframe's to the last one's, layers' own
                // rows among them, and a bar there is still moved and trimmed
                MouseArea {
                    id: boxMove
                    objectName: "olKeyBoxMove"
                    anchors.fill: parent
                    anchors.leftMargin: keyBoxRect.pad
                    anchors.rightMargin: keyBoxRect.pad
                    preventStealing: true
                    property real px: 0
                    cursorShape: pressed ? Qt.ClosedHandCursor : Qt.ArrowCursor
                    onPressed: function(mouse) {
                        var q = mapToItem(list, mouse.x, mouse.y)
                        var it = list.itemAt(10, q.y + list.contentY)
                        var tx = mapToItem(boxClip, mouse.x, mouse.y).x
                        var times = it && it.st && it.st.times ? it.st.times : []
                        for (var i = 0; i < times.length; ++i) {
                            if (Math.abs(root.tx(times[i]) - tx) <= 7 * root.u) {
                                mouse.accepted = false          // a keyframe: the row takes it
                                return
                            }
                        }
                        if (it && it.isLayer && root.stripPart(it.st && it.st.segs ? it.st.segs : [], tx) !== "") {
                            mouse.accepted = false              // a layer's bar: the row takes it
                            return
                        }
                        root.focusList()
                        px = tx
                        root.keyGestureBegin("move", -1, 0, 0)
                    }
                    onPositionChanged: function(mouse) {
                        if (pressed && root.keyGesture === "move")
                            root.keyGestureMove(root.xt(mapToItem(boxClip, mouse.x, mouse.y).x) - root.xt(px))
                    }
                    onReleased: root.keyGestureEnd(Math.abs(root.keyGestureValue) > 1e-6)
                    onCanceled: root.keyGestureEnd(false)
                    onWheel: function(wheel) { wheel.accepted = false }
                }
                // the two sides: scale the times about the other one
                Repeater {
                    model: ["left", "right"]
                    Rectangle {
                        id: handle
                        required property string modelData
                        objectName: modelData === "left" ? "olKeyBoxLeft" : "olKeyBoxRight"
                        x: modelData === "left" ? 0 : parent.width - width
                        width: keyBoxRect.pad
                        height: parent.height
                        color: handleArea.containsMouse || handleArea.pressed ? root.playheadColor : Qt.rgba(0.23, 0.5, 0.85, 0.45)
                        MouseArea {
                            id: handleArea
                            anchors.fill: parent
                            anchors.leftMargin: -2 * root.u
                            anchors.rightMargin: -2 * root.u
                            hoverEnabled: true
                            preventStealing: true
                            cursorShape: Qt.SizeHorCursor
                            property real px: 0
                            property real from: 0
                            onPressed: function(mouse) {
                                root.focusList()
                                px = mapToItem(boxClip, mouse.x, mouse.y).x
                                from = handle.modelData === "left" ? boxClip.b.t0 : boxClip.b.t1
                                root.keyGestureBegin(handle.modelData, -1, 0, from)
                            }
                            onPositionChanged: function(mouse) {
                                if (pressed && root.keyGesture === handle.modelData)
                                    root.keyGestureMove(from + root.xt(mapToItem(boxClip, mouse.x, mouse.y).x) - root.xt(px))
                            }
                            onReleased: root.keyGestureEnd(Math.abs(root.keyGestureValue - from) > 1e-6)
                            onCanceled: root.keyGestureEnd(false)
                        }
                    }
                }
            }
        }

        Rectangle {
            id: playhead
            objectName: "olPlayhead"
            readonly property real px: root.tx(root.backend.time)
            visible: px >= 0 && px <= root.stripWidth && !root.backend.curveMode
            x: root.stripX + px
            y: root.barHeight
            width: Math.max(1, Math.round(root.u))
            height: audioPane.y + audioPane.height - y
            color: root.playheadColor
            Rectangle {
                x: -3 * root.u
                y: 2 * root.u
                width: 7 * root.u
                height: 12 * root.u
                radius: 2 * root.u
                color: root.playheadColor
            }
        }

        // ------------------------------------------------------------ divider tree | strips
        Rectangle {
            id: splitter
            x: root.treeWidth
            width: Math.max(2, Math.round(3 * root.u))
            height: parent.height
            color: splitArea.containsMouse || splitArea.pressed ? root.playheadColor : "#0a0a0a"
            MouseArea {
                id: splitArea
                anchors.fill: parent
                anchors.leftMargin: -3 * root.u
                anchors.rightMargin: -3 * root.u
                hoverEnabled: true
                cursorShape: Qt.SplitHCursor
                preventStealing: true
                onPositionChanged: function(mouse) {
                    if (pressed && content.width > 0)
                        root.backend.split = mapToItem(content, mouse.x, mouse.y).x / content.width
                }
                onDoubleClicked: root.backend.split = 0.36
            }
        }

        // ------------------------------------------------------------ curve editor
        // Autograph's own, borrowed from the Timeline panel while the mode is on; it covers the
        // strip side from the ruler to the zoom bar and has both of its own.
        OlCurvePane {
            id: curvePane
            objectName: "olCurvePane"
            z: 5
            x: root.stripX
            y: 30 * root.u          // below the band of its tools
            width: root.stripWidth
            height: list.y + list.height - y        // the audio pane keeps its place below
            visible: root.backend.curveMode
            timelineItem: root.backend.nativeTimelineItem
            on: root.backend.curveMode
            onLost: root.backend.setCurveMode(false)
            // The graph button in the Timeline's tab bar was pressed: show the editor here.
            onGained: if (root.hosted) root.backend.adoptCurveMode()
        }

        // ------------------------------------------------------------ footer: filters | zoom bar
        Rectangle {
            id: footer
            anchors.bottom: parent.bottom
            width: parent.width
            height: 28 * root.u
            color: root.barColor
            RowLayout {
                x: 4 * root.u
                width: root.treeWidth - 8 * root.u
                height: parent.height
                spacing: 4 * root.u
                UICore.TextLineInput {
                    id: filterInput
                    objectName: "olFilter"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 22 * root.u
                    placeholderText: "Filter Layers by name"
                    onTextChanged: root.backend.setFilter(text)
                }
                BarButton {
                    objectName: "olAudioToggle"
                    visible: root.backend.hasAudio
                    iconPath: "ProjectWindow/Audio_Mix"
                    lit: root.backend.audioOpen
                    tip: root.backend.audioOpen ? "Fold the audio tracks away" : "Show the audio tracks"
                    onClicked: root.backend.setAudioOpen(!root.backend.audioOpen)
                }
                BarButton {
                    objectName: "olKeyOnly"
                    iconPath: "Timeline/Filter_Keyframe"
                    lit: root.backend.keyOnly
                    tip: "Only layers that have keyframes"
                    onClicked: root.backend.setKeyOnly(!root.backend.keyOnly)
                }
                BarButton {
                    objectName: "olClearFilter"
                    iconPath: "Timeline/Remove_Filters"
                    tip: "Clear the filters"
                    enabled: root.backend.keyOnly || filterInput.text !== ""
                    onClicked: { filterInput.text = ""; root.backend.setKeyOnly(false) }
                }
            }
            // Zoom bar: the thumb is the visible part of the time axis. Drag it to scroll,
            // drag its ends to zoom, double click to see the whole composition.
            Item {
                id: zoomBar
                objectName: "olZoomBar"
                x: root.stripX + 4 * root.u
                y: 6 * root.u
                width: Math.max(20, root.stripWidth - 8 * root.u - root.cornerInset)
                height: 16 * root.u
                readonly property real lo: Math.min(root.backend.compStart - root.backend.compDuration * 0.1, root.backend.viewStart)
                readonly property real hi: Math.max(root.backend.compStart + root.backend.compDuration * 1.3, root.backend.viewEnd)
                readonly property real k: width / Math.max(0.001, hi - lo)
                property real lo0: 0
                property real k0: 1
                property real v0: 0
                property real v1: 0
                Rectangle { anchors.fill: parent; radius: 3 * root.u; color: "#2a2a2a" }
                Rectangle {
                    id: thumb
                    x: (root.backend.viewStart - zoomBar.lo) * zoomBar.k
                    width: Math.max(18 * root.u, root.span * zoomBar.k)
                    height: parent.height
                    radius: 3 * root.u
                    color: thumbArea.pressed ? "#6a6a6a" : "#505050"
                    Rectangle { width: 7 * root.u; height: parent.height; radius: 2 * root.u; color: "#d0d0d0" }
                    Rectangle { anchors.right: parent.right; width: 7 * root.u; height: parent.height; radius: 2 * root.u; color: "#d0d0d0" }
                }
                MouseArea {
                    id: thumbArea
                    anchors.fill: parent
                    preventStealing: true
                    property string mode: ""
                    property real px: 0
                    // Which part of the thumb was hit: its ends zoom, its middle pans; outside it
                    // the view jumps there and then pans.
                    onPressed: function(mouse) {
                        zoomBar.lo0 = zoomBar.lo; zoomBar.k0 = zoomBar.k
                        zoomBar.v0 = root.backend.viewStart; zoomBar.v1 = root.backend.viewEnd
                        px = mouse.x
                        var rx = mouse.x - thumb.x
                        mode = rx < 0 || rx > thumb.width ? "jump" : (rx < 9 * root.u ? "in" : (rx > thumb.width - 9 * root.u ? "out" : "pan"))
                        if (mode === "jump") {
                            var c = zoomBar.lo0 + mouse.x / zoomBar.k0
                            var half = (zoomBar.v1 - zoomBar.v0) / 2
                            root.backend.setView(c - half, c + half)
                            zoomBar.v0 = c - half; zoomBar.v1 = c + half
                            mode = "pan"
                        }
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed) return
                        var dt = (mouse.x - px) / zoomBar.k0
                        if (mode === "pan") root.backend.setView(zoomBar.v0 + dt, zoomBar.v1 + dt)
                        else if (mode === "in") root.backend.setView(Math.min(zoomBar.v0 + dt, zoomBar.v1 - 0.05), zoomBar.v1)
                        else if (mode === "out") root.backend.setView(zoomBar.v0, Math.max(zoomBar.v1 + dt, zoomBar.v0 + 0.05))
                    }
                    onDoubleClicked: root.backend.fitView()
                }
            }
        }
    }

    // ---------------------------------------------------------------- a drag over one kind of switch
    // A press on Visible, Solo or Lock switches it; dragging on from there gives the same
    // switch of every layer the mouse passes the same value. The rows are told to the backend
    // by index, so rows skipped by a fast move, or scrolled past, are taken too.
    property int paintIndex: -1
    property Item paintList: null       // the list the press was in (the layers' or the audio tracks')
    property real paintWx: 0
    property real paintWy: 0
    function flagPaintBegin(view, index, uid, flag, modifiers) {
        paintList = view ? view : layerList
        scroller.y = paintList.height / 2
        if (root.backend.flagPaintBegin(uid, flag, (modifiers & Qt.ControlModifier) !== 0, (modifiers & Qt.AltModifier) !== 0))
            paintIndex = index
    }
    function flagPaintMove(wx, wy) {
        if (paintIndex < 0)
            return
        var list = paintList ? paintList : layerList
        paintWx = wx
        paintWy = wy
        var p = list.mapFromItem(null, wx, wy)
        scroller.y = p.y
        var at = list.indexAt(list.contentX + 2, list.contentY + Math.max(0, Math.min(list.height - 1, p.y)))
        if (at < 0 || at === paintIndex)
            return
        root.backend.flagPaintRangeIn(list === audioList, paintIndex + (at > paintIndex ? 1 : -1), at)
        paintIndex = at
    }
    function flagPaintEnd() {
        paintIndex = -1
        root.backend.flagPaintEnd()
    }

    // The list scrolls while a layer or a switch is dragged at its upper or lower edge.
    AutoScroll {
        id: scroller
        list: root.dragging ? (root.dragList ? root.dragList : root.layerList)
                            : (root.paintList ? root.paintList : root.layerList)
        active: root.dragging || root.paintIndex >= 0
        onScrolled: {
            if (root.dragging)
                root.dragMoved(scroller.y)
            else
                root.flagPaintMove(root.paintWx, root.paintWy)
        }
    }

    // ---------------------------------------------------------------- one row
    Component {
        id: rowDelegate
        Item {
            id: r
            objectName: "olRow"
            required property var row
            required property var st
            required property int index

            readonly property bool isLayer: row.kind === "layer"
            // a row of a layer's parameter tree (its folder open, keyframes-only view off)
            readonly property bool isParam: row.kind === "param" || row.kind === "pgroup"
            // a row of the audio pane: a track (isLayer too) or a row of its folder
            readonly property bool isAudio: !!row.audio
            // the sections of this row: the layers' or the audio tracks' (each has its own order)
            readonly property var lay: isAudio ? root.asecLayout : root.secLayout
            readonly property var sKeys: root.secOf(lay, "keys")
            readonly property var sTree: root.secOf(lay, "tree")
            readonly property var sSource: root.secOf(lay, "source")
            readonly property var sSettings: root.secOf(lay, "settings")
            readonly property var sSwitches: root.secOf(lay, "switches")
            readonly property bool selected: !!st.selected
            readonly property Item sourceSlotItem: sourceSlot
            // inside the tree section
            readonly property real indent: 2 * root.u + row.depth * 18 * root.u
            readonly property bool dropHere: (root.dragging || root.extDrag) && root.dropWhere !== "" && root.dropRow === row.id

            width: ListView.view ? ListView.view.width : 200
            // the rows of a parameter tree are a little lower, as in the Timeline
            height: isParam ? root.paramRowHeight : root.rowHeight

            function startRename() { root.openInput(nameText, r.st.name, function(text) { root.backend.rename(r.row.uid, text) }) }

            Rectangle {
                anchors.fill: parent
                color: r.isParam && r.st.cursor ? Qt.darker(root.selectColor, 1.3)     // the arrow keys' mark
                     : !r.isLayer ? (r.index % 2 ? root.keyStripeColor : root.keyRowColor)
                     : r.selected ? root.selectColor
                     : root.pressUid === r.row.uid ? Qt.darker(root.selectColor, 1.6)
                     : (r.index % 2 ? root.stripeColor : root.listColor)
            }

            // ------------------------------------------------ tree side
            Item {
                width: root.treeWidth
                height: parent.height
                clip: true

                // Anywhere that is not a control: rectangle selection.
                MouseArea {
                    id: bandArea
                    anchors.fill: parent
                    preventStealing: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    property bool menu: false
                    onPressed: function(mouse) {
                        menu = mouse.button === Qt.RightButton
                        if (menu) {
                            if (r.isLayer)
                                root.openLayerMenu(bandArea, mouse.x, mouse.y, r)
                        } else {
                            root.marqueeBegin(bandArea, mouse.x, mouse.y, (mouse.modifiers & Qt.ControlModifier) !== 0)
                        }
                    }
                    onPositionChanged: function(mouse) { if (pressed && !menu) root.marqueeMove(bandArea, mouse.x, mouse.y) }
                    onReleased: if (!menu) root.marqueeEnd()
                    onCanceled: root.marqueeEnd()
                }

                // lines between the sections
                Repeater {
                    model: r.lay.length
                    Rectangle {
                        required property int index
                        visible: index > 0 && r.isLayer
                        x: r.lay[index] ? r.lay[index].x : 0
                        width: 1
                        height: parent.height
                        color: "#0a0a0a"
                    }
                }

                // section: keys (the key folder)
                Item {
                    visible: r.isLayer && !!r.sKeys
                    x: r.sKeys ? r.sKeys.x : 0
                    width: 24 * root.u
                    height: parent.height
                    IconBtn {
                        objectName: "olKeys_" + r.row.uid
                        anchors.centerIn: parent
                        iconPath: "ProjectWindow/Folder"
                        lit: !!r.st.keyed
                        litColor: "#e5484d"     // keyframes are red
                        // in the keyframes-only view a layer without keyframes has nothing to show
                        readonly property bool usable: !!r.st.keyed || !!r.st.keysOpen || !root.backend.keyOnly
                        opacity: r.st.keyed || r.st.keysOpen ? 1 : (usable ? 0.6 : 0.4)
                        tip: root.backend.keyOnly ? (r.st.keyed ? "Key folder: show or hide the keyframed parameters" : "This layer has no keyframes")
                                                  : "Folder: show or hide all of the layer's parameters" + (r.st.keyed ? " (red: it has keyframes)" : "")
                        onClicked: if (usable) root.backend.toggleKeys(r.row.uid)
                    }
                    Rectangle {     // a small key on the folder
                        visible: !!r.st.keyed
                        x: 13 * root.u
                        y: parent.height / 2 - 1 * root.u
                        width: 5 * root.u
                        height: 5 * root.u
                        rotation: 45
                        color: root.barColor
                    }
                }
                // section: tree (lines, arrow, colour dot, name, number)
                Item {
                id: treeCell
                x: r.sTree ? r.sTree.x : 0
                width: r.sTree ? r.sTree.width : parent.width
                height: parent.height
                clip: true

                // tree lines
                Repeater {
                    model: r.isLayer ? r.row.lines : []
                    Rectangle {
                        required property int index
                        required property var modelData
                        readonly property bool own: index === r.row.lines.length - 1
                        visible: own || !!modelData
                        x: 2 * root.u + index * 18 * root.u + 8 * root.u
                        width: 1
                        height: own && r.row.last ? parent.height / 2 : parent.height
                        color: root.lineColor
                    }
                }
                Rectangle {
                    visible: r.isLayer && r.row.depth > 0
                    x: 2 * root.u + (r.row.depth - 1) * 18 * root.u + 8 * root.u
                    y: parent.height / 2
                    width: 10 * root.u
                    height: 1
                    color: root.lineColor
                }

                Tri {
                    visible: r.isLayer && !!r.st.hasKids
                    x: r.indent - 2 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    collapsed: !r.st.expanded
                    onClicked: root.backend.toggleExpanded(r.row.uid)
                }
                Rectangle {
                    id: dot
                    visible: r.isLayer
                    x: r.indent + 18 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    width: 12 * root.u
                    height: 12 * root.u
                    radius: width / 2
                    color: r.st.color ? r.st.color : "#808080"
                }
                UICore.Text {
                    id: nameText
                    visible: !r.isParam
                    x: r.isLayer ? dot.x + dot.width + 8 * root.u : r.indent + 36 * root.u
                    width: Math.max(20, (r.isLayer ? numberText.x : parent.width) - x - 6 * root.u)
                    anchors.verticalCenter: parent.verticalCenter
                    text: r.isLayer ? (r.st.name ? r.st.name : "") : r.row.label
                    elide: Text.ElideRight
                    color: r.isLayer || r.st.picked ? UICore.Theme.textColor : UICore.Theme.disabledTextColor
                    opacity: r.isLayer && r.st.visible === false ? 0.5 : 1
                }
                // Curve mode: a click on a keyframed value's name draws only its curve (Ctrl
                // adds or takes away; a second click shows all again).
                MouseArea {
                    objectName: "olCurvePick_" + r.row.id
                    visible: r.row.kind === "key" && root.backend.curveMode
                    x: nameText.x - 6 * root.u
                    width: Math.min(nameText.implicitWidth, nameText.width) + 12 * root.u
                    height: parent.height
                    onClicked: function(mouse) { root.backend.curvePick(r.row.id, (mouse.modifiers & Qt.ControlModifier) !== 0) }
                }

                // The dot and the name, padded to the row's height and a little to the sides:
                // click selects, drag moves the layer in the tree, double click renames.
                MouseArea {
                    id: nameArea
                    objectName: "olName_" + r.row.uid
                    visible: r.isLayer
                    x: dot.x - 6 * root.u
                    width: Math.min(nameText.x + Math.min(nameText.implicitWidth, nameText.width) + 10 * root.u, numberText.x - 2 * root.u) - x
                    height: parent.height
                    preventStealing: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    property real pressY: 0
                    property bool moved: false
                    property bool menu: false
                    // The press became a drag out of the panel (onto an input of the Attributes
                    // panel, the Node Graph...). Its release is no click: the dragged layer is
                    // not selected, so that the layer being worked on stays the one shown.
                    property bool handedOver: false
                    onPressed: function(mouse) {
                        root.focusList()
                        moved = false
                        handedOver = false
                        pressY = mouse.y
                        menu = mouse.button === Qt.RightButton
                        if (menu)
                            root.openLayerMenu(nameArea, mouse.x, mouse.y, r)
                        else
                            root.pressUid = r.row.uid       // selected when the click is over
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed || menu || handedOver)
                            return
                        if (!moved && Math.abs(mouse.y - pressY) > 6 * root.u) {
                            moved = true
                            root.dragUid = r.row.uid
                            root.dragAudio = r.isAudio
                            root.dragList = r.ListView.view
                            root.dropWhere = ""
                            root.dragging = true
                        }
                        if (moved) {
                            var q = nameArea.mapToItem(root, mouse.x, mouse.y)
                            if (!r.isAudio && (q.x < 0 || q.y < 0 || q.x > root.width || q.y > root.height)) {
                                // out of the panel: hand over to a system drag (Attributes takes it)
                                root.dragging = false
                                root.dropWhere = ""
                                root.pressUid = -1
                                moved = false
                                handedOver = true
                                root.backend.beginExternalDrag(r.row.uid)
                                dragProxy.Drag.active = true
                            } else {
                                root.dragMoved(nameArea.mapToItem(r.ListView.view, mouse.x, mouse.y).y)
                            }
                        }
                    }
                    onReleased: function(mouse) {
                        root.pressUid = -1
                        if (menu)
                            return
                        if (handedOver) {       // the end of a drag that left the panel
                            handedOver = false
                            return
                        }
                        var ctrl = (mouse.modifiers & Qt.ControlModifier) !== 0
                        if (moved)
                            root.dragDropped(ctrl)
                        else
                            root.backend.select(r.row.uid, ctrl, (mouse.modifiers & Qt.ShiftModifier) !== 0)
                        moved = false
                    }
                    onCanceled: { moved = false; handedOver = false; root.pressUid = -1; root.dragging = false }
                    onDoubleClicked: {
                        if (r.st.compId)
                            root.backend.openLayer(r.row.uid)       // go into the composition
                        else
                            r.startRename()
                    }
                }

                // ------------------------------------------------ number and switches
                UICore.Text {
                    id: numberText
                    visible: r.isLayer
                    x: parent.width - width - 6 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    text: r.st.number ? r.st.number : ""
                    // yellow: the layer follows another parent than the one it hangs below
                    // (Reset Parent / New Parent in the Attributes panel); red: it should
                    // follow the layer it hangs below but could not be linked to it
                    color: r.st.unlinked ? "#e05555"
                           : r.st.differs ? UICore.Theme.mainYellowColor : UICore.Theme.disabledTextColor
                    UICore.ToolTip {
                        visible: numHover.hovered
                        delay: 800
                        text: (r.isAudio ? "Place in the audio mix (001 is on top)" : "Place in the render order (001 renders on top)")
                              + (r.st.differs ? (r.st.follows ? "\nParented to " + r.st.follows + ", not to the layer it is listed under"
                                                              : "\nReset Parent: follows no layer, it is only listed here")
                                              : "")
                              + (r.st.unlinked ? "\nNot linked: it is listed below this layer but does not follow it. Drag it there again, or switch its 2D / 3D here, to link it."
                                               : "")
                    }
                    HoverHandler { id: numHover }
                }
                }   // treeCell

                // section: source
                    // The layer's source. Click: choose a generator or a project item.
                    // Middle click: what is applied (remove it there).
                    Item {
                        id: sourceSlot
                        objectName: "olSource_" + r.row.uid
                        visible: r.isLayer && !!r.sSource
                        x: (r.sSource ? r.sSource.x : 0) + 3 * root.u
                        width: 22 * root.u
                        height: parent.height
                        Rectangle {
                            anchors.centerIn: parent
                            width: 20 * root.u
                            height: 20 * root.u
                            radius: 3 * root.u
                            color: sourceHover.hovered ? "#3a3a3a" : "transparent"
                            visible: !!r.st.hasSource
                            border.width: r.st.icon ? 0 : 1
                            border.color: "#444444"
                        }
                        HoverHandler { id: sourceHover }
                        Rectangle {     // a dragged source would land here (on every selected layer's input)
                            anchors.centerIn: parent
                            width: 22 * root.u
                            height: 20 * root.u
                            radius: 3 * root.u
                            color: "transparent"
                            border.width: 2
                            border.color: UICore.Theme.highlightColor
                            visible: root.dropSlotUid >= 0 && !!r.st.hasSource
                                     && (r.row.uid === root.dropSlotUid || (root.dropSlotAll && r.selected))
                        }
                        IconImage {
                            anchors.centerIn: parent
                            source: r.st.icon ? r.st.icon : root.appIcons + "Params/Add_Element"
                            sourceSize: Qt.size(15 * root.u, 15 * root.u)
                            color: r.st.icon ? "transparent" : UICore.Theme.disabledTextColor
                            opacity: r.st.icon ? 1 : (r.st.hasSource ? 0.5 : 0)
                        }
                        MouseArea {
                            anchors.fill: parent
                            enabled: !!r.st.hasSource
                            acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                            onClicked: function(mouse) {
                                if (r.isAudio)
                                    root.openAudioSource(sourceSlot, r.row.uid)
                                else
                                    effectPopup.openFor(sourceSlot, r.row.uid, "gen", mouse.button === Qt.MiddleButton ? "applied" : "add")
                            }
                        }
                        UICore.ToolTip {
                            visible: sourceHover.hovered && !!r.st.hasSource
                            delay: 800
                            text: r.isAudio ? "Sound" + (r.st.sourceName ? ": " + r.st.sourceName : "") + "\nClick to choose a sound of the project\nDrop a sound from the Project or Sources panel here to replace it (on every selected track)"
                                            : "Source: click to choose a generator or a project item\nMiddle click: what is applied\nDrop a source from the Project or Sources panel here to replace it (on every selected layer)"
                        }
                    }
                // section: settings (blend mode, opacity, 2D / 3D); the opacity box takes the
                // width the user gives the section
                Row {
                    visible: r.isLayer && !!r.sSettings
                    x: (r.sSettings ? r.sSettings.x : 0) + 4 * root.u
                    height: parent.height
                    spacing: 2 * root.u
                    // Blend mode: the icon opens the list. The box beside it shows the mode's name
                    // and the opacity, and edits the opacity (as in the Timeline).
                    IconBtn {
                        id: blendBtn
                        objectName: "olBlend_" + r.row.uid
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !r.isAudio         // an audio track's box takes the whole section
                        shown: !!r.st.blend
                        iconPath: Qt.resolvedUrl("icons/ol_blend.svg")
                        tip: "Blend mode"
                        onClicked: root.openList(blendBtn, root.backend.blendModes(r.row.uid), "",
                                                 function(id) { root.backend.setBlend(r.row.uid, id) })
                    }
                    OpacityBox {
                        id: opacityBox
                        objectName: "olOpacity_" + r.row.uid
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.max(28 * root.u, (r.sSettings ? r.sSettings.width : 158 * root.u) - (r.isAudio ? 10 : 58) * root.u)
                        // an audio track: its volume, the box filled from -48 dB (empty) to +12 dB
                        value: r.isAudio ? (r.st.volumeShare !== undefined ? r.st.volumeShare : 0) : (r.st.opacity >= 0 ? r.st.opacity : -1)
                        label: r.isAudio ? "Volume" : (r.st.blend ? r.st.blend : "")
                        valueText: r.isAudio && r.st.volume !== undefined ? (r.st.volume > 0 ? "+" : "") + r.st.volume.toFixed(1) + " dB" : ""
                        tip: r.isAudio ? "Volume. Drag to change it, click to type it in dB" : ""
                        onMoved: function(value) {
                            if (r.isAudio)
                                root.backend.setVolumeShare(r.row.uid, value)
                            else
                                root.backend.setOpacity(r.row.uid, value)
                        }
                        onTypeRequested: {
                            if (r.isAudio)
                                root.openInput(opacityBox, (r.st.volume).toFixed(1),
                                               function(text) { var v = parseFloat(text.replace(",", ".")); if (!isNaN(v)) root.backend.setVolume(r.row.uid, v) })
                            else
                                root.openInput(opacityBox, (r.st.opacity).toFixed(2),
                                               function(text) { var v = parseFloat(text.replace(",", ".")); if (!isNaN(v)) root.backend.setOpacity(r.row.uid, v > 1 ? v / 100 : v) })
                        }
                    }
                    IconBtn {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !r.isAudio
                        shown: r.st.threeD !== null && r.st.threeD !== undefined
                        iconPath: r.st.threeD ? "Layer/Layer_3D" : "Layer/Layer_2D"
                        lit: !!r.st.threeD
                        tip: "2D / 3D layer"
                        onClicked: root.backend.toggleFlag(r.row.uid, "threeD")
                    }
                }
                // section: switches (visible, solo, lock)
                Row {
                    visible: r.isLayer && !!r.sSwitches
                    x: (r.sSwitches ? r.sSwitches.x : 0) + 5 * root.u
                    height: parent.height
                    spacing: 2 * root.u
                    IconBtn {
                        objectName: "olVisible_" + r.row.uid
                        anchors.verticalCenter: parent.verticalCenter
                        // a guide layer: a yellow eye without its pupil (our own icon, not
                        // Autograph's guide icon, which is a small eye in a blue frame)
                        // an audio track: the speaker (on / off) in place of the eye
                        iconPath: r.isAudio ? (r.st.visible === false ? "Layer/Audio_Off" : "Layer/Audio")
                                : r.st.visible === false ? "Layer/Visibility_OFF"
                                                         : (r.st.guide ? Qt.resolvedUrl("icons/ol_guide.svg") : "Layer/Visibility")
                        tint: !!r.st.guide
                        lit: !!r.st.guide
                        tip: (r.isAudio ? "On / off: an audio track that is off is not heard"
                              : r.st.guide ? "Guide layer\nClick: hide or show   Alt + click: a normal layer again"
                                           : "Visible\nAlt + click: guide layer")
                             + "\nCtrl + click: the layer's children too\nDrag up or down: the same for the layers there"
                        paint: true
                        onPaintBegin: function(modifiers) { root.flagPaintBegin(r.ListView.view, r.index, r.row.uid, "visible", modifiers) }
                        onPaintMove: function(wx, wy) { root.flagPaintMove(wx, wy) }
                        onPaintEnd: root.flagPaintEnd()
                    }
                    IconBtn {
                        objectName: "olSolo_" + r.row.uid
                        anchors.verticalCenter: parent.verticalCenter
                        iconPath: r.st.solo ? "Layer/Solo_ON" : "Layer/Solo"
                        tint: false
                        tip: "Solo\nCtrl + click: the layer's children too\nDrag up or down: the same for the layers there"
                        paint: true
                        onPaintBegin: function(modifiers) { root.flagPaintBegin(r.ListView.view, r.index, r.row.uid, "solo", modifiers) }
                        onPaintMove: function(wx, wy) { root.flagPaintMove(wx, wy) }
                        onPaintEnd: root.flagPaintEnd()
                    }
                    IconBtn {
                        objectName: "olLock_" + r.row.uid
                        anchors.verticalCenter: parent.verticalCenter
                        visible: r.st.locked !== null && r.st.locked !== undefined   // an audio track has no lock
                        iconPath: r.st.locked ? "Layer/Lock" : "Layer/Unlock"
                        tint: false
                        opacity: r.st.locked ? 1 : 0.55
                        tip: "Lock\nCtrl + click: the layer's children too\nDrag up or down: the same for the layers there"
                        paint: true
                        onPaintBegin: function(modifiers) { root.flagPaintBegin(r.ListView.view, r.index, r.row.uid, "locked", modifiers) }
                        onPaintMove: function(wx, wy) { root.flagPaintMove(wx, wy) }
                        onPaintEnd: root.flagPaintEnd()
                    }
                }

                // ------------------------------------------------ a row of the parameter tree
                // It spans the whole tree side (the sections belong to layer rows): keyframe
                // button, indent, fold arrow, icon and name, and on the right the value with its
                // editor. Groups and generators / modifiers have no value. Made only for those
                // rows (a Loader), so that layer rows do not carry its items.
                Loader {
                    active: r.isParam
                    width: root.treeWidth
                    height: parent.height
                    sourceComponent: paramCellComp
                }
                Component {
                    id: paramCellComp
                Item {
                    id: paramCell
                    width: root.treeWidth
                    height: r.height
                    readonly property bool isValue: r.row.pkind === "value"
                    readonly property real px: 26 * root.u + r.row.depth * 18 * root.u + (r.row.pdepth ? r.row.pdepth : 0) * 14 * root.u + 14 * root.u
                    readonly property real valueW: Math.max(90 * root.u, Math.min(260 * root.u, root.treeWidth * 0.46))
                    readonly property real valueX: root.treeWidth - valueW - 6 * root.u
                    readonly property bool hasGen: !!(r.st && r.st.gen)

                    KeyButton {
                        objectName: "olParamKey_" + r.row.id
                        x: 3 * root.u
                        anchors.verticalCenter: parent.verticalCenter
                        shown: !!r.row.canKey
                        dragHint: false
                        keyState: r.st.key ? r.st.key : 0
                        onPaintBegin: root.backend.toggleParamKey(r.row.id)
                        onJump: function(direction) { root.backend.jumpParamKey(r.row.id, direction) }
                    }
                    Tri {
                        objectName: "olParamFold_" + r.row.id
                        visible: !!r.row.hasKids
                        x: paramCell.px - 17 * root.u
                        anchors.verticalCenter: parent.verticalCenter
                        collapsed: !r.row.open
                        onClicked: root.backend.toggleParam(r.row.id)
                    }
                    IconImage {
                        id: paramIcon
                        visible: !!r.row.icon
                        x: paramCell.px
                        anchors.verticalCenter: parent.verticalCenter
                        source: r.row.icon ? r.row.icon : ""
                        sourceSize: Qt.size(14 * root.u, 14 * root.u)
                        color: "transparent"
                    }
                    UICore.Text {
                        id: paramName
                        x: paramCell.px + (r.row.icon ? 18 * root.u : 0)
                        width: Math.max(20, (paramCell.isValue || r.row.pkind === "info" ? paramCell.valueX : root.treeWidth) - x - 6 * root.u)
                        anchors.verticalCenter: parent.verticalCenter
                        text: r.row.label ? r.row.label : ""
                        elide: Text.ElideRight
                        color: r.row.pkind === "info" ? UICore.Theme.disabledTextColor
                             : (r.st.picked ? UICore.Theme.highlightColor : UICore.Theme.textColor)
                        font.bold: r.row.pkind === "effect"
                        CutTip {}
                    }
                    // Click on the name: a group folds or unfolds; a value takes the arrow keys'
                    // mark (in curve mode: only its curve is drawn, Ctrl adds or takes away).
                    MouseArea {
                        objectName: "olParamName_" + r.row.id
                        x: paramName.x - 4 * root.u
                        width: Math.min(paramName.implicitWidth, paramName.width) + 8 * root.u
                        height: parent.height
                        onClicked: function(mouse) {
                            root.focusList()
                            if (root.backend.curveMode && r.row.kind === "param" && r.row.lane)
                                root.backend.curvePick(r.row.id, (mouse.modifiers & Qt.ControlModifier) !== 0)
                            else if (r.row.hasKids && !paramCell.isValue)
                                root.backend.toggleParam(r.row.id)
                            else
                                root.backend.selectParam(r.row.id)
                        }
                    }
                    Loader {
                        x: paramCell.valueX
                        width: paramCell.valueW
                        height: parent.height
                        active: r.isParam && (paramCell.isValue || r.row.pkind === "info")
                        sourceComponent: !paramCell.isValue ? readOnlyEditor
                                       : r.row.editor === "num" ? numEditor
                                       : r.row.editor === "bool" ? boolEditor
                                       : r.row.editor === "choice" || r.row.editor === "string" ? fieldEditor
                                       : readOnlyEditor
                    }
                    Component {
                        id: numEditor
                        Row {
                            id: numRow
                            spacing: 3 * root.u
                            readonly property int nd: Math.max(1, Math.min(4, r.row.nd ? r.row.nd : 1))
                            readonly property real swatch: r.row.isColor ? 17 * root.u : 0
                            Rectangle {     // a colour: its swatch in front of the fields
                                visible: !!r.row.isColor
                                anchors.verticalCenter: parent.verticalCenter
                                width: 14 * root.u
                                height: 14 * root.u
                                radius: 2 * root.u
                                border.width: 1
                                border.color: root.fieldBorderColor
                                color: {
                                    var v = r.st.vals ? r.st.vals : [0, 0, 0, 1]
                                    return Qt.rgba(Math.min(1, v[0] || 0), Math.min(1, v[1] || 0), Math.min(1, v[2] || 0), 1)
                                }
                            }
                            Repeater {
                                model: numRow.nd
                                NumField {
                                    required property int index
                                    objectName: "olParamNum_" + r.row.id + "_" + index
                                    anchors.verticalCenter: numRow.verticalCenter
                                    width: Math.max(24 * root.u, (paramCell.valueW - numRow.swatch - (numRow.nd - 1) * 3 * root.u) / numRow.nd)
                                    height: 20 * root.u
                                    row: r.row
                                    st: r.st
                                    dim: index
                                    backend: root.backend
                                }
                            }
                        }
                    }
                    Component {
                        id: boolEditor
                        Item {
                            Rectangle {
                                objectName: "olParamBool_" + r.row.id
                                anchors.verticalCenter: parent.verticalCenter
                                width: 18 * root.u
                                height: 18 * root.u
                                radius: 3 * root.u
                                readonly property bool on: !!(r.st && r.st.vals && r.st.vals[0])
                                enabled: !paramCell.hasGen
                                opacity: enabled ? 1 : 0.5
                                color: on ? UICore.Style.checkbox_checked_background_color : root.fieldColor
                                border.width: 1
                                border.color: boolArea.containsMouse ? UICore.Theme.textColor : UICore.Style.checkbox_border_color
                                IconImage {
                                    anchors.centerIn: parent
                                    visible: parent.on
                                    source: "image://plugin-res/com.leftangle.UICore/Icons/Controls/Checked"
                                    sourceSize: Qt.size(13 * root.u, 13 * root.u)
                                    color: "transparent"
                                }
                                MouseArea {
                                    id: boolArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onClicked: root.backend.setValue(r.row.id, 0, !(r.st && r.st.stored && r.st.stored[0]))
                                }
                            }
                        }
                    }
                    // A dropdown (click: its list) or a text (click: a field to type in).
                    Component {
                        id: fieldEditor
                        Item {
                            Rectangle {
                                id: field
                                objectName: "olParamField_" + r.row.id
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width
                                height: 20 * root.u
                                radius: 2 * root.u
                                enabled: !paramCell.hasGen
                                opacity: enabled ? 1 : 0.5
                                color: fieldArea.containsMouse ? root.fieldHoverColor : root.fieldColor
                                border.width: 1
                                border.color: root.fieldBorderColor
                                UICore.Text {
                                    x: 5 * root.u
                                    width: parent.width - x - (r.row.editor === "choice" ? 16 * root.u : 5 * root.u)
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: r.st.text !== undefined ? r.st.text : ""
                                    elide: Text.ElideRight
                                    CutTip {}
                                }
                                UICore.Text {
                                    visible: r.row.editor === "choice"
                                    anchors.right: parent.right
                                    anchors.rightMargin: 5 * root.u
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "▾"
                                    color: UICore.Theme.disabledTextColor
                                }
                                MouseArea {
                                    id: fieldArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    onClicked: {
                                        var rid = r.row.id
                                        var be = root.backend
                                        if (r.row.editor === "choice")
                                            root.openList(field, be.paramChoices(rid), r.st.stored ? String(r.st.stored[0]) : "",
                                                          function(id) { if (id !== "") be.setValue(rid, 0, id) })
                                        else
                                            root.openInput(field, r.st.stored ? String(r.st.stored[0]) : "",
                                                           function(text) { be.setValue(rid, 0, text) })
                                    }
                                }
                            }
                        }
                    }
                    // What has no editor here (a curve, a gradient, a link, a code block, a file):
                    // shown, edited in the Attributes panel or the Inspector.
                    Component {
                        id: readOnlyEditor
                        Item {
                            UICore.Text {
                                objectName: "olParamText_" + r.row.id
                                x: 5 * root.u
                                width: parent.width - x
                                anchors.verticalCenter: parent.verticalCenter
                                text: r.st.text !== undefined && r.st.text !== "" ? r.st.text : "…"
                                elide: Text.ElideRight
                                color: UICore.Theme.disabledTextColor
                                CutTip { note: "Edit this in the Attributes panel or the Inspector" }
                            }
                        }
                    }
                }
                }   // paramCellComp
            }

            // drop mark of a tree drag
            Rectangle {
                visible: r.dropHere && root.dropWhere !== "into"
                x: (r.sTree ? r.sTree.x : 0) + r.indent
                y: root.dropWhere === "before" ? 0 : parent.height - height
                width: (root.extDrag ? parent.width : root.treeWidth) - x
                height: Math.max(2, Math.round(2 * root.u))
                color: UICore.Theme.textColor
            }
            Rectangle {
                visible: r.dropHere && root.dropWhere === "into"
                width: root.treeWidth
                height: parent.height
                color: "transparent"
                border.width: Math.max(1, Math.round(root.u))
                border.color: UICore.Theme.textColor
            }

            // ------------------------------------------------ strip side
            Item {
                x: root.stripX
                width: root.stripWidth
                height: parent.height
                clip: true

                // layer strips
                Repeater {
                    model: r.isLayer && r.st.segs ? r.st.segs : []
                    Rectangle {
                        required property var modelData
                        x: root.tx(modelData[0])
                        y: 3 * root.u
                        width: Math.max(3, (modelData[1] - modelData[0]) * root.pxPerSec)
                        height: parent.height - 6 * root.u
                        radius: 2 * root.u
                        color: Qt.tint("#2e2e2e", Qt.rgba(dot.color.r, dot.color.g, dot.color.b, 0.28))
                        border.width: 1
                        border.color: r.selected ? "#c8c8c8" : "#6a6a6a"
                        opacity: r.st.visible === false ? 0.45 : 1
                        // an end turns yellow while a Shift-drag is snapped to that time
                        Rectangle {
                            width: Math.min(6 * root.u, parent.width / 3); height: parent.height; radius: parent.radius
                            color: Math.abs(modelData[0] - root.backend.snapTime) < 1e-4 ? "#ffd21f" : "#8a8a8a"
                        }
                        Rectangle {
                            anchors.right: parent.right
                            width: Math.min(6 * root.u, parent.width / 3); height: parent.height; radius: parent.radius
                            color: Math.abs(modelData[1] - root.backend.snapTime) < 1e-4 ? "#ffd21f" : "#8a8a8a"
                        }
                    }
                }
                // The waveform of an audio track, inside its bar: the loudest of every moment as
                // a column about the middle. Only for sounds the plugin can read itself (WAV,
                // ol_wave.py); the backend's state says when there is one (st.wave).
                Loader {
                    active: r.isLayer && r.isAudio && !!r.st.wave
                    anchors.fill: parent
                    sourceComponent: Canvas {
                        id: waveCanvas
                        objectName: "olWave_" + r.row.uid
                        property var data: null
                        readonly property string token: r.st.wave ? r.st.wave : ""
                        readonly property var segs: r.st.segs ? r.st.segs : []
                        readonly property real a: r.st.a !== undefined ? r.st.a : 0
                        readonly property real k: r.st.scale ? r.st.scale : 1
                        readonly property real v0: root.backend.viewStart
                        readonly property real v1: root.backend.viewEnd
                        readonly property color ink: Qt.lighter(dot.color, 1.55)
                        property int columns: 0         // drawn at the last paint (for the tests)
                        function load() { data = token !== "" ? root.backend.waveform(r.row.uid) : null; requestPaint() }
                        onTokenChanged: load()
                        Component.onCompleted: load()
                        onSegsChanged: requestPaint()
                        onAChanged: requestPaint()
                        onKChanged: requestPaint()
                        onV0Changed: requestPaint()
                        onV1Changed: requestPaint()
                        onWidthChanged: requestPaint()
                        onHeightChanged: requestPaint()
                        opacity: r.st.visible === false ? 0.35 : 0.85
                        onPaint: {
                            var ctx = getContext("2d")
                            ctx.reset()
                            var n = 0
                            var peaks = data && data.peaks ? data.peaks : null
                            if (peaks && peaks.length > 0 && data.rate > 0) {
                                var mid = height / 2, amp = Math.max(1, height / 2 - 5 * root.u), edge = 6 * root.u
                                ctx.fillStyle = ink
                                for (var s = 0; s < segs.length; ++s) {
                                    var x0 = Math.max(0, Math.ceil(root.tx(segs[s][0]) + edge))
                                    var x1 = Math.min(width, Math.floor(root.tx(segs[s][1]) - edge))
                                    for (var x = x0; x < x1; ++x) {
                                        // the peaks of the sound that fall into this pixel
                                        var i0 = Math.floor((root.xt(x) - a) / k * data.rate)
                                        var i1 = Math.max(i0, Math.floor((root.xt(x + 1) - a) / k * data.rate) - 1)
                                        if (i1 < 0 || i0 >= peaks.length)
                                            continue
                                        var p = 0
                                        for (var i = Math.max(0, i0); i <= i1 && i < peaks.length; ++i)
                                            if (peaks[i] > p)
                                                p = peaks[i]
                                        var h = Math.max(0.5, p * amp)
                                        ctx.fillRect(x, mid - h, 1, 2 * h)
                                        ++n
                                    }
                                }
                            }
                            columns = n
                        }
                    }
                }
                // keyframes of a key row
                Repeater {
                    model: !r.isLayer && r.st.times ? r.st.times : []
                    Item {
                        id: keyItem
                        required property var modelData
                        readonly property bool picked: {
                            var sel = r.st.sel ? r.st.sel : []
                            for (var i = 0; i < sel.length; ++i)
                                if (Math.abs(sel[i] - modelData) < 1e-5)
                                    return true
                            return false
                        }
                        // where a gesture puts it (the multi-edit ratios, the box's scale)
                        readonly property real planned: root.plannedTime(r.row.id, modelData)
                        readonly property bool moving: root.keyDragOn && Math.abs(planned - modelData) > 1e-9
                        height: parent.height
                        Rectangle {     // ghost: where the keyframe still is while it is dragged
                            visible: keyItem.moving
                            x: root.tx(keyItem.modelData) - width / 2
                            anchors.verticalCenter: parent.verticalCenter
                            width: 9 * root.u
                            height: width
                            rotation: 45
                            color: "#e5484d"
                            opacity: 0.3
                        }
                        Rectangle {
                            x: root.tx(keyItem.planned) - width / 2
                            anchors.verticalCenter: parent.verticalCenter
                            width: (keyItem.picked ? 11 : 9) * root.u
                            height: width
                            rotation: 45
                            color: keyItem.picked ? "white" : "#e5484d"
                            border.width: keyItem.picked ? Math.max(1, Math.round(1.5 * root.u)) : 1
                            border.color: keyItem.picked ? root.playheadColor : "#2a0808"
                        }
                    }
                }

                // One area for the whole lane, so that a drag survives the strips being redrawn.
                MouseArea {
                    id: laneArea
                    anchors.fill: parent
                    preventStealing: true
                    hoverEnabled: r.isLayer
                    property string mode: ""
                    property real px: 0
                    property bool keyDrag: false
                    property real keyOld: 0
                    property real keyNew: 0
                    property bool band: false       // this press is a rectangle selection

                    function hit(x) {       // which part of a strip is at x: "", "in", "out" or "move"
                        return root.stripPart(r.isLayer && r.st.segs ? r.st.segs : [], x)
                    }
                    cursorShape: {
                        if (!r.isLayer) return Qt.ArrowCursor
                        var h = pressed ? mode : hit(mouseX)
                        return h === "in" || h === "out" ? Qt.SizeHorCursor : Qt.ArrowCursor
                    }
                    onPressed: function(mouse) {
                        root.focusList()
                        px = mouse.x
                        mode = ""
                        band = false
                        var ctrlKey = (mouse.modifiers & Qt.ControlModifier) !== 0
                        if (!r.isLayer) {
                            var times = r.st.times ? r.st.times : []
                            var best = -1
                            for (var i = 0; i < times.length; ++i)
                                if (Math.abs(root.tx(times[i]) - mouse.x) <= 7 * root.u
                                        && (best < 0 || Math.abs(root.tx(times[i]) - mouse.x) < Math.abs(root.tx(times[best]) - mouse.x)))
                                    best = i
                            if (best >= 0) {
                                keyOld = times[best]
                                keyNew = keyOld
                                keyDrag = true
                                root.backend.selectKey(r.row.id, keyOld, ctrlKey)
                                root.keyGestureBegin("drag", r.row.id, keyOld, 0)
                            } else {
                                band = true
                                root.marqueeBegin(laneArea, mouse.x, mouse.y, ctrlKey)
                            }
                            return
                        }
                        mode = hit(mouse.x)
                        if (mode === "") {
                            band = true
                            root.marqueeBegin(laneArea, mouse.x, mouse.y, ctrlKey)
                            return
                        }
                        if (!r.selected || ctrlKey)
                            root.backend.select(r.row.uid, ctrlKey, false)
                        root.pushMulti()            // the Timeline's mode as it is now
                        root.stripDragging = true
                        root.backend.stripBegin(r.row.uid, mode)
                    }
                    onPositionChanged: function(mouse) {
                        if (!pressed)
                            return
                        if (band) {
                            root.marqueeMove(laneArea, mouse.x, mouse.y)
                        } else if (keyDrag) {
                            keyNew = keyOld + Math.round((root.xt(mouse.x) - root.xt(px)) * root.backend.fps) / root.backend.fps
                            root.keyGestureMove(keyNew - keyOld)
                        } else if (mode !== "" && Math.abs(mouse.x - px) > 2) {
                            var snap = (mouse.modifiers & Qt.ShiftModifier) ? 8 * root.u / root.pxPerSec : 0
                            root.backend.stripDrag((mouse.x - px) / root.pxPerSec, snap)
                        }
                    }
                    onReleased: {
                        if (band) {
                            root.marqueeEnd()
                            band = false
                        } else if (keyDrag) {
                            root.keyGestureEnd(Math.abs(keyNew - keyOld) > 1e-6)
                            keyDrag = false
                        } else if (mode !== "") {
                            root.stripDragging = false
                            root.backend.stripEnd()
                        }
                        mode = ""
                    }
                    onCanceled: {
                        if (band) root.marqueeEnd()
                        if (mode !== "") root.backend.stripEnd()
                        if (keyDrag) root.keyGestureEnd(false)
                        mode = ""; keyDrag = false; band = false; root.stripDragging = false
                    }
                    // The rows were rebuilt under a pressed mouse: no release will come, so the
                    // panel's own drag state is put back here (the backend closes its side
                    // itself when it rebuilds the rows).
                    Component.onDestruction: {
                        if (keyDrag) root.keyGestureEnd(false)
                        if (mode !== "") root.stripDragging = false
                        if (band) { root.marquee = false; root.marqueeMoved = false }
                    }
                    onWheel: function(wheel) {
                        if (wheel.modifiers & Qt.ControlModifier) root.zoomAt(wheel.x, wheel.angleDelta.y > 0 ? 0.8 : 1.25)
                        else if (wheel.modifiers & Qt.ShiftModifier) root.pan(wheel.angleDelta.y)
                        else wheel.accepted = false
                    }
                }
            }
        }
    }

    Rectangle {
        objectName: "olMarquee"
        visible: root.marquee
        x: Math.min(root.mx0, root.mx1)
        y: Math.max(list.y, Math.min(root.my0, root.my1))
        width: Math.abs(root.mx1 - root.mx0)
        height: Math.max(0, Math.min(audioPane.y + audioPane.height, Math.max(root.my0, root.my1)) - y)
        color: Qt.rgba(0.23, 0.5, 0.85, 0.18)
        border.width: 1
        border.color: root.playheadColor
    }

    // Messages from the backend.
    Rectangle {
        visible: toastText.text !== ""
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 28 * root.u
        width: root.contentWidth
        height: toastText.implicitHeight + 8 * root.u
        color: "#4a3a1a"
        UICore.Text {
            id: toastText
            objectName: "olToast"
            anchors.fill: parent
            anchors.margins: 4 * root.u
            wrapMode: Text.Wrap
        }
        Timer { id: toastTimer; interval: 6000; onTriggered: toastText.text = "" }
    }

    Connections {
        target: root.backend
        // A message from the backend: show it at the bottom of the panel for a few seconds.
        function onMessage(text) {
            toastText.text = text
            toastTimer.restart()
        }
    }
}
