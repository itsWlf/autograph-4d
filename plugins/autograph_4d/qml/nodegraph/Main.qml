// The Node Graph panel: a bar, and the graph, which runs from top to bottom. Node places are in
// graph units (one unit is one pixel at 100 % zoom); `pan` and `zoom` take them to the screen.
import QtQuick
import QtQuick.Controls as Q
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore
import "curve.js" as Curve

Rectangle {
    id: root
    objectName: "nodeGraphRoot"
    required property QtObject backend
    readonly property real u: UICore.Theme.guiScaleFactor
    color: look.board

    readonly property int step: 110         // down to the next node
    readonly property int nodeW: 190        // places are the left edge of a node of this width
    readonly property int portGap: 28       // between the pictures on an upper edge
    readonly property int tagSize: 26       // of a modifier on a node
    readonly property int tagStep: 28       // from one to the next

    // The shown graph, as Backend.refresh() gives it; see takeGraph()
    property var graph: ({ id: "", path: [], wires: [] })
    property var nodeById: ({})
    property var places: ({})               // {id: [x, y]}; see leftEdge()
    property var nodeTexts: ({})            // {id: the node as text}, to tell which have changed
    readonly property alias nodeRows: nodeRows
    ListModel { id: nodeRows }              // {uid}: one for each node
    ListModel { id: wireRows }              // as many as there are wires
    // what items show that are about to go
    readonly property var noNode: ({ id: "", kind: "layer", title: "", icon: "", color: "", links: 0,
                                     pictures: [], extras: [], mods: [], top: false, open: false,
                                     off: false, solo: false, fx: true, active: false })
    readonly property var noWire: ({ from: "", to: "", key: "0", port: 0, data: false })
    property string framedGraph: ""
    property var selected: ({})             // {id: true}, in the order in which they were selected
    property var picked: []                 // the selected modifiers on nodes: [{uid, name}]
    property real zoom: 1
    property point pan: Qt.point(0, 0)

    // While nodes are dragged only dragBy changes, and only the selected nodes and their wires
    // look at it, so a mouse move costs the same in a graph of any size.
    property bool dragging: false
    property point dragBy: Qt.point(0, 0)
    property bool copying: false            // the dragged nodes stay; copies go where the mouse is
    readonly property bool shifting: dragging && !copying
    property bool pulling: false            // the dragged nodes leave their wires; see sourceOf()
    property int targetWire: -1             // the wire that the dragged nodes would go into
    property var inHand: null               // the wire being dragged; see newWire()
    property var heldWire: null             // the same from the press on, before the mouse moved
    property point heldAt
    property point handAt                   // the loose end of the wire in hand
    property var wireTarget: null           // where it would go: {uid, side, key, x}
    property var via: []                    // the nodes it runs through before, picked with Shift: the same
    readonly property var viaIds: via.map(function(t) { return t.uid })
    property string arrowsOn: ""            // the selected node that has the arrows
    property var tagDrag: null              // the modifiers being dragged: {tags: as picked, icons}
    property point tagPoint                 // where the mouse is with them
    property bool tagCopying: false         // they stay, and copies go there
    property var modTarget: null            // where dragged modifiers would go: {uid, at}
    property var tagShift: ({})             // {id: how far the row of modifiers on a node is scrolled}
    property string hovered: ""             // the node that has the buttons around it
    property point addAt: Qt.point(0, 0)    // where the next added node goes
    property var paint: null                // while the colour picker is open: {ids: {id: true}, color}

    Look { id: look }

    // From the screen to graph units and back
    function gx(x) { return (x - pan.x) / (zoom * u) }
    function gy(y) { return (y - pan.y) / (zoom * u) }
    function sx(x) { return x * zoom * u + pan.x }
    function sy(y) { return y * zoom * u + pan.y }
    function panBy(dx, dy) { pan = Qt.point(pan.x + dx, pan.y + dy) }
    // Where a node is in `view`
    function onScreen(uid) {
        var p = places[uid], n = nodeById[uid], k = zoom * u
        return p && n ? Qt.rect(sx(leftEdge(p, n)), sy(p[1]), nodeWidth(n) * k, nodeHeight(n) * k) : Qt.rect(0, 0, 0, 0)
    }
    function selectedIds() { return Object.keys(selected).filter(function(i) { return nodeById[i] !== undefined }) }
    function hasNode(uid) { return !!nodeById[uid] && !!places[uid] }
    // what a button on a node works on: all selected nodes when it is one of them
    function affected(uid) { return selected[uid] ? selectedIds() : [uid] }
    // The arrows are on the selected node that the mouse was on last, else on the one selected last
    onSelectedChanged: placeArrows()
    onHoveredChanged: placeArrows()
    function placeArrows() {
        if (heldWire)
            return
        var ids = selectedIds()
        if (ids.indexOf(hovered) >= 0) arrowsOn = hovered
        else if (ids.indexOf(arrowsOn) < 0) arrowsOn = ids.length ? ids[ids.length - 1] : ""
    }

    // Take over what the backend found. The items of nodes and wires that stay are kept, and a node
    // that did not change keeps its object, so that a change costs little in a large graph and the
    // mouse does not lose the node that it is on.
    function takeGraph() {
        if (dragging || tagDrag || backend.graph === "")
            return                          // it is told again: after the drag, and at the next look
        var g = JSON.parse(backend.graph || "{}"), byId = {}, at = {}, texts = {}
        var nodes = g.nodes || [], wires = g.wires || [], old = nodeById
        nodes.forEach(function(n) {
            at[n.id] = [n.x, n.y]
            delete n.x
            delete n.y
            texts[n.id] = JSON.stringify(n)
            byId[n.id] = texts[n.id] === nodeTexts[n.id] ? nodeById[n.id] : n
        })
        for (var i = nodeRows.count - 1; i >= 0; --i)
            if (!byId[nodeRows.get(i).uid])
                nodeRows.remove(i)
        nodeTexts = texts
        nodeById = byId
        places = at
        graph = { id: g.id || "", path: g.path || [], wires: wires }
        while (wireRows.count > wires.length)
            wireRows.remove(wireRows.count - 1)
        while (wireRows.count < wires.length)
            wireRows.append({ slot: 0 })
        var there = {}
        for (var k = 0; k < nodeRows.count; ++k)
            there[nodeRows.get(k).uid] = true
        nodes.forEach(function(n) {
            if (!there[n.id])
                nodeRows.append({ uid: n.id })
        })
        nodes.forEach(function(n) {         // a modifier that is new on a node comes into sight
            var names = old[n.id] && old[n.id] !== byId[n.id] ? old[n.id].mods.map(function(m) { return m.name }) : null
            if (names && n.mods.length > names.length)
                showTag(n, n.mods.findIndex(function(m) { return names.indexOf(m.name) < 0 }))
        })
        if (!byId[hovered])
            hovered = ""
        var still = picked.filter(function(t) { return byId[t.uid] && rowPlace(byId[t.uid], t.name) >= 0 })
        if (still.length < picked.length)
            picked = still
        placeArrows()
        if (graph.id && graph.id !== framedGraph) {
            select([])
            framedGraph = graph.id
            Qt.callLater(frameAll)
        }
    }

    // ---------------------------------------------------------------- the shape of a node

    function showsMods(n) { return n.kind !== "fx" && (n.open || n.mods.length > 0) }
    function topWidth(n) { return Math.max(44, n.pictures.length * portGap + 16) }
    function nodeWidth(n) {
        var w = { transform: 124, fx: 150, output: 152, input: 150 }[n.kind] || nodeW
        if (showsMods(n))
            w = nodeW
        return n.top || n.extras.length ? Math.max(w, topWidth(n) + 16 + 2 * n.extras.length * 34) : w
    }
    function nodeHeight(n) {
        if (!showsMods(n))
            return n.kind === "output" ? 56 : 46
        return n.open ? 80 : 48
    }
    // The modifiers on a node stand in one row, from its left edge to the button that adds one. A
    // row that is too long for that scrolls.
    function tagRoom(n) { return nodeWidth(n) - 52 }
    function tagsHidden(n) { return Math.max(0, n.mods.length * tagStep - 2 - tagRoom(n)) }
    function tagOffset(n) { return Math.min(tagShift[n.id] || 0, tagsHidden(n)) }
    function scrollTags(n, by) {
        var all = Object.assign({}, tagShift)
        all[n.id] = Math.max(0, Math.min(tagOffset(n) + by, tagsHidden(n)))
        tagShift = all
    }
    function showTag(n, i) {
        var x = i * tagStep - tagOffset(n)
        if (x < 0) scrollTags(n, x)
        else if (x + tagSize > tagRoom(n)) scrollTags(n, x + tagSize - tagRoom(n))
    }
    // A place is the left edge of a node of the usual width. Others grow or shrink to both sides,
    // so that the wires of a chain run straight whatever its nodes are.
    function leftEdge(place, n) { return place[0] + (nodeW - nodeWidth(n)) / 2 }
    function extraX(n, k) { return (nodeWidth(n) + topWidth(n)) / 2 + 19 + k * 34 }
    // Where a wire leaves a node, and where it arrives
    function outAt(id, data) {
        var p = places[id], n = nodeById[id]
        return data ? [leftEdge(p, n) + nodeWidth(n) + 7, p[1] + nodeHeight(n) / 2] : [p[0] + nodeW / 2, p[1] + nodeHeight(n) + 7]
    }
    function inAt(id, w) {
        var p = places[id], n = nodeById[id]
        if (w.data)
            return [leftEdge(p, n) - 7, p[1] + nodeHeight(n) / 2]
        if (w.key.indexOf("x:") === 0)
            return [leftEdge(p, n) + extraX(n, w.port), p[1] - 7]
        return [p[0] + nodeW / 2 + (w.port - (n.pictures.length - 1) / 2) * portGap, p[1] - 7]
    }

    function colorOf(n) { return paint && paint.ids[n.id] ? paint.color : n.color }

    // ---------------------------------------------------------------- the view

    function frameAll() {
        var ids = selectedIds()
        if (ids.length < 2)
            ids = Object.keys(nodeById)
        if (ids.length === 0 || view.width < 20)
            return
        var l = 1e9, t = 1e9, r = -1e9, b = -1e9
        ids.forEach(function(i) {
            var p = places[i], n = nodeById[i], x = leftEdge(p, n)
            l = Math.min(l, x); t = Math.min(t, p[1])
            r = Math.max(r, x + nodeWidth(n)); b = Math.max(b, p[1] + nodeHeight(n))
        })
        zoom = Math.max(0.15, Math.min(1, (view.width - 60 * u) / ((r - l) * u), (view.height - 90 * u) / ((b - t) * u)))
        centreOn((l + r) / 2, (t + b) / 2)
    }
    function centreOn(x, y) { pan = Qt.point(view.width / 2 - x * zoom * u, view.height / 2 - y * zoom * u) }
    function reveal(id) {       // move the view only when nothing of the node is in it
        var p = places[id]
        if (p && (p[0] + nodeW < gx(0) || p[1] + 46 < gy(0) || p[0] > gx(view.width) || p[1] > gy(view.height)))
            centreOn(p[0] + nodeW / 2, p[1] + 23)
    }

    // ---------------------------------------------------------------- selecting and moving

    function select(ids) {
        var s = {}
        ids.forEach(function(i) { s[i] = true })
        selected = s
        picked = []
    }
    function toggleSelected(ids) {      // adds those that are not selected and takes out the others
        var now = selectedIds()
        function without(a, b) { return a.filter(function(i) { return b.indexOf(i) < 0 }) }
        select(without(now, ids).concat(without(ids, now)))
    }

    function rowPlace(n, name) { return n.mods.findIndex(function(m) { return m.name === name }) }
    function isAmong(tags, uid, name) { return tags.some(function(t) { return t.uid === uid && t.name === name }) }
    // The nodes that they are on are selected with them
    function pickMods(tags) {
        select(tags.map(function(t) { return t.uid }))
        picked = tags
    }
    function clickMod(uid, name, add) {     // `add`: it joins the selected ones, or leaves them
        var rest = picked.filter(function(t) { return t.uid !== uid || t.name !== name })
        if (add && rest.length < picked.length) rest.length ? pickMods(rest) : select([uid])
        else pickMods((add ? picked : []).concat([{ uid: uid, name: name }]))
        tellTimeline()
    }
    // What a click or a drag on a modifier works on: all selected ones when it is one of them, node
    // by node and in the order in which they work there
    function affectedMods(uid, name) {
        if (!isAmong(picked, uid, name))
            return [{ uid: uid, name: name }]
        var hosts = selectedIds()
        function place(t) { return hosts.indexOf(t.uid) * 1000 + rowPlace(nodeById[t.uid], t.name) }
        return picked.slice().sort(function(a, b) { return place(a) - place(b) })
    }
    function tagText(tags) { return JSON.stringify(tags.map(function(t) { return [t.uid, t.name] })) }

    // Bring the settings of the selected nodes, or modifiers, into the Inspector. Slow in a
    // large graph when the Timeline has to open it first (seconds), so never during a drag and not
    // after one.
    function tellTimeline() { teller.restart() }
    Timer {
        id: teller
        interval: 50        // the click itself is drawn first
        onTriggered: {
            if (root.backend.busy) restart()
            else if (root.picked.length) root.backend.selectModifiers(root.tagText(root.picked))
            else root.backend.selectNodes(JSON.stringify(Object.keys(root.selected)))   // also new ones, not shown yet
        }
    }
    function endDrag() {
        var at = Object.assign({}, places), moved = {}, ids = selectedIds(), text = JSON.stringify(ids)
        var w = targetWire >= 0 ? graph.wires[targetWire] : null, into = modTarget, copies = copying
        var dx = dragBy.x, dy = dragBy.y
        var leave = pulling && graph.wires.some(function(x) { return !selected[x.from] !== !selected[x.to] })
        ids.forEach(function(i) { moved[i] = [Math.round(at[i][0] + dx), Math.round(at[i][1] + dy)] })
        dragging = copying = pulling = false
        targetWire = -1
        modTarget = null
        if (!copies)
            places = Object.assign(at, moved)
        dragBy = Qt.point(0, 0)
        if (copies) {
            backend.duplicateNodes(text, Math.round(dx), Math.round(dy))
            takeGraph()
        }
        else if (into) backend.absorbNode(ids[0], into.uid, into.at)
        else if (w) backend.insertNodes(text, w.to, w.key, JSON.stringify(moved))
        else if (leave) backend.takeOutNodes(text, JSON.stringify(moved))
        else backend.moveNodes(JSON.stringify(moved))
    }
    function removeSelected() {
        if (picked.length) {
            var tags = tagText(picked)
            select([])              // else the next press of the key would take the nodes
            backend.removeModifiers(tags)
        } else if (selectedIds().length) backend.removeNodes(JSON.stringify(selectedIds()))
    }

    // The place among a node's modifiers that a point of the graph is on: {uid, at}, or null
    function modsAt(x, y, but) {
        for (var id in nodeById) {
            var n = nodeById[id], p = places[id], l = leftEdge(p, n)
            if (id === but || n.kind === "fx" || n.kind === "output"
                    || x < l || x > l + nodeWidth(n) || y < p[1] || y > p[1] + nodeHeight(n))
                continue
            if (showsMods(n) && y < p[1] + 24)
                continue                // its name
            if (!n.open)
                return { uid: id, at: n.mods.length }
            var along = Math.min(x - l - 9, tagRoom(n)) + tagOffset(n)
            return { uid: id, at: Math.max(0, Math.min(n.mods.length, Math.round(along / tagStep))) }
        }
        return null
    }
    function aimTag(x, y, but) {        // where a modifier at that point would go, for modTarget
        var to = modsAt(x, y, but)
        if (JSON.stringify(to) !== JSON.stringify(modTarget))
            modTarget = to              // every node looks at it
    }
    function dropTag() {
        var d = tagDrag, to = modTarget, x = tagPoint.x, y = tagPoint.y
        tagDrag = null
        modTarget = null
        if (to) backend.moveModifiers(tagText(d.tags), to.uid, to.at, tagCopying)
        else if (!nodeAt(x, y)) backend.pullModifiers(tagText(d.tags), x - nodeW / 2, y - 23, tagCopying)
        takeGraph()                     // (on a node, but not where its modifiers are: nothing happens)
    }
    // The node that a point of the graph is on, or ""; and the modifier on it, or null
    function nodeAt(x, y) {
        var found = ""
        for (var id in nodeById) {
            var n = nodeById[id], p = places[id], l = leftEdge(p, n)
            if (x > l && x < l + nodeWidth(n) && y > p[1] && y < p[1] + nodeHeight(n) && (!found || selected[id]))
                found = id              // a selected one lies above the others
        }
        return found
    }
    function tagAt(uid, x, y) {
        var n = nodeById[uid], p = places[uid], along = x - leftEdge(p, n) - 9
        if (!showsMods(n) || !n.open || along < 0 || along > tagRoom(n) || y < p[1] + 42 || y > p[1] + 42 + tagSize)
            return null
        along += tagOffset(n)
        var i = Math.floor(along / tagStep)
        return i < n.mods.length && along - i * tagStep < tagSize ? { uid: uid, name: n.mods[i].name } : null
    }

    // Where a wire comes from. While Alt is down the dragged nodes leave their wires: what came into
    // them goes on to what they fed, as Graph.take_out() does it, and "" says that the wire goes.
    function sourceOf(w) {
        if (!pulling || !selected[w.from] === !selected[w.to])
            return w.from
        var picture = isPicture(w)
        if (targetWire >= 0 && !(picture && (selected[w.from] || w.from === feedOfSelected())))
            return w.from               // into another wire they take their masks and other pictures along
        if (!picture || selected[w.to])
            return ""
        var src = wayIn(w.from)
        return graph.wires.some(function(o) { return o.to === w.to && o.from === src && isPicture(o) }) ? "" : src
    }
    function feedOfSelected() {         // what comes into them and goes on, as in Graph.insert()
        var ids = selectedIds()
        var last = ids.find(function(i) { return !graph.wires.some(function(w) { return w.from === i && selected[w.to] }) })
        return last ? wayIn(last) : ""
    }
    function isPicture(w) { return !w.data && w.key.indexOf("x:") !== 0 }
    function wayIn(uid) {               // see GraphReader.way_in()
        var seen = {}, todo = [uid]
        while (todo.length) {
            var u = todo.pop()
            if (!selected[u])
                return u
            if (seen[u])
                continue
            seen[u] = true
            var into = graph.wires.filter(function(w) { return w.to === u && isPicture(w) })
            for (var i = into.length - 1; i >= 0; --i)          // the lowest picture is looked at first
                todo.push(into[i].from)
        }
        return ""
    }

    // The picture's wire that runs through a box (graph units) nearest to its middle, or -1. With
    // `dragged`, those count that are there without the dragged nodes.
    function wireUnder(x, y, w, h, dragged) {
        var best = -1, near = 1e9
        graph.wires.forEach(function(wire, i) {
            var src = dragged && selected[wire.to] ? "" : sourceOf(wire)
            if (!isPicture(wire) || !src)
                return
            Curve.points(false, outAt(src, false), inAt(wire.to, wire)).forEach(function(p) {
                var d = Math.hypot(p[0] - x - w / 2, p[1] - y - h / 2)
                if (d < near && p[0] > x && p[0] < x + w && p[1] > y && p[1] < y + h) {
                    near = d
                    best = i
                }
            })
        })
        return best
    }
    // The wire of any kind that a point of the graph is on, or null
    function wireAt(x, y) {
        var best = null, near = 7 / zoom
        graph.wires.forEach(function(wire) {
            var d = Curve.distance(wire.data, outAt(wire.from, wire.data), inAt(wire.to, wire), x, y)
            if (d < near) {
                near = d
                best = wire
            }
        })
        return best
    }

    // ---------------------------------------------------------------- the buttons around a node

    property bool onTools: false
    function hoverNode(uid, on) {
        if (on) {
            hovered = uid
            unhover.stop()
        } else if (hovered === uid) {
            unhover.restart()
        }
    }
    function hoverTools(on) {
        onTools = on
        if (on) unhover.stop()
        else unhover.restart()
    }
    Timer { id: unhover; interval: 350; onTriggered: if (!root.onTools) root.hovered = "" }

    // ---------------------------------------------------------------- wiring

    function hasPort(n, side) {
        if (!n)
            return false
        return side === "top" ? n.top : side === "left" ? n.kind !== "output" && n.kind !== "input" : n.kind !== "output"
    }
    // A wire pulled out of a side of a node: {uid, ids, data, back, from}. `ids`: the nodes it
    // starts from, in the order of their selection: all selected ones when the node is one of them.
    // `back`: it goes from their inputs to what feeds them. `data`: from the left or right. `from`:
    // {dst, key} when it is not new but the end of a wire taken off there.
    function newWire(uid, side) {
        var one = nodeById[uid], ids = affected(uid).filter(function(i) {
            // A node takes one mask and follows one transform, but shares any number of modifiers.
            var several = side !== "right" || (one.kind === "fx" && nodeById[i].kind === "fx")
            return i === uid || (hasPort(nodeById[i], side) && several)
        })
        return { uid: uid, ids: ids, from: null,
                 data: side === "left" || side === "right", back: side === "top" || side === "left" }
    }
    function holdWire(w, x, y) {
        heldWire = w
        heldAt = Qt.point(x, y)
    }
    // `shift`: the node that the mouse is on becomes one that the wire runs through, and the wire
    // goes on from its other side. One that cannot pass anything on is where the wire ends.
    function moveWire(x, y, shift) {
        if (!heldWire || (!inHand && Math.hypot(x - heldAt.x, y - heldAt.y) * zoom * u < 4))
            return                          // a click alone connects nothing
        handAt = Qt.point(x, y)
        if (!inHand)
            inHand = heldWire
        var to = targetOf(inHand, x, y)
        if (shift && to && !inHand.from && isOn(to.uid, x, y, 8) && hasPort(nodeById[to.uid], startSide(inHand))) {
            via = via.concat([to])
            to = null
        }
        if (JSON.stringify(to) !== JSON.stringify(wireTarget))
            wireTarget = to
    }
    function letGo() {
        inHand = wireTarget = heldWire = null
        via = []
        placeArrows()
    }
    // The side of a node that the wire in hand leaves
    function startSide(w) { return w.back ? (w.data ? "left" : "top") : w.data ? "right" : "bottom" }
    // The node that it comes from where it is loose: the last one that it runs through
    function headOf(w) { return via.length ? via[via.length - 1].uid : w.uid }
    function isOn(id, x, y, margin) {
        var n = nodeById[id], p = places[id], l = leftEdge(p, n)
        return x > l - margin && x < l + nodeWidth(n) + margin && y > p[1] - margin && y < p[1] + nodeHeight(n) + margin
    }
    // The stretches of the wire in hand, [{from, to, hot}]: one from each node that it starts
    // from, then one from each node that it runs through
    function handWire(i) {
        var w = inHand
        if (!w)
            return noStretch
        var first = i < w.ids.length, k = i - w.ids.length
        var uid = first ? w.ids[i] : via[k].uid, goal = first ? via[0] : via[k + 1]
        if (!hasNode(uid) || (goal && !hasNode(goal.uid)))
            return noStretch
        var fixed = portPoint({ uid: uid, side: startSide(w), x: places[uid][0] + nodeW / 2 })
        var loose = goal || wireTarget ? portPoint(goal || wireTarget) : [handAt.x, handAt.y]
        return { from: w.back ? loose : fixed, to: w.back ? fixed : loose, hot: !!(goal || wireTarget) }
    }
    readonly property var noStretch: ({ from: [0, 0], to: [0, 0], hot: false })
    // Where a wire would go: the node nearest to the point, which need not be on it, and the side
    // of it. `x` is the place on an upper edge, between the pictures that are there.
    function targetOf(w, x, y) {
        var best = null, near = Math.min(90, 36 / zoom)
        for (var id in nodeById) {
            var n = nodeById[id], p = places[id]
            if (w.ids.indexOf(id) >= 0 || viaIds.indexOf(id) >= 0 || !(w.back ? hasPort(n, "bottom") : hasPort(n, "top") || hasPort(n, "left")))
                continue
            var l = leftEdge(p, n)
            var out = l - x, above = p[1] - y       // how far to the left of it, and above it
            var d = Math.hypot(Math.max(out, 0, -out - nodeWidth(n)), Math.max(above, 0, -above - nodeHeight(n)))
            if (d >= near)
                continue
            near = d
            if (w.back) {
                best = { uid: id, side: w.data ? "right" : "bottom", key: w.data ? "data" : "", x: 0 }
                continue
            }
            var extra = n.extras.findIndex(function(e, i) { return above > -12 && Math.abs(x - l - extraX(n, i)) < 15 })
            if (extra >= 0) {
                best = { uid: id, side: "top", key: n.extras[extra].key, x: l + extraX(n, extra) }
                continue
            }
            // data goes to the left side unless the mouse is above the node, a picture to the upper
            // edge unless it is beside it
            var beside = w.data ? above < -2 || above < out : out > -12 && out + 12 > above
            if (!hasPort(n, "top") || (hasPort(n, "left") && beside)) {
                best = { uid: id, side: "left", key: "data", x: 0 }
                continue
            }
            var mid = p[0] + nodeW / 2, place = 0, all = n.pictures.length
            for (var k = 0; k < all; ++k)
                if (above < -12 || x > mid + (k - (all - 1) / 2) * portGap)     // on the node itself: on top of the others
                    ++place
            best = { uid: id, side: "top", key: "" + place, x: all ? mid + (place - all / 2) * portGap : mid }
        }
        return best
    }
    // What an input is for, in words. `key` as for Graph.plug(); `kind` is that of the node that is
    // wired to it, "" when there is none yet.
    function inputName(n, key, kind) {
        if (key.indexOf("x:") === 0)
            return n.extras.find(function(e) { return e.key === key }).label
        if (key !== "data")
            return "Picture"
        return ({ "": "Mask, Transform to follow" + (n.kind === "fx" ? "" : ", or modifier to share"),
                  transform: "Transform to follow", fx: "Modifier to share" })[kind] || "Mask"
    }
    function portTip(n, side) {
        if (side === "left")
            return inputName(n, "data", "")
        if (side === "right")
            return ({ transform: "Transform, for others to follow", fx: "Modifier, for others to share" })[n.kind] || "Picture, as a mask"
        if (side === "bottom")
            return "Picture of this node"
        if (n.pictures.length < 2)
            return n.pictures.length ? "Picture: " + n.pictures[0] : "Picture"
        return "Pictures, the uppermost first\n" + n.pictures.map(function(t, i) { return (i + 1) + ". " + t }).reverse().join("\n")
    }
    // What the wire in hand would be where it is now
    readonly property string goalName: {
        var w = inHand, to = wireTarget
        if (!w || !to || !hasNode(to.uid) || !hasNode(w.uid))
            return ""
        var head = headOf(w), several = via.length ? 1 : w.ids.length
        if (!hasNode(head))
            return ""
        if (w.back)
            return inputName(nodeById[head], w.data ? "data" : "", nodeById[to.uid].kind)
        var name = inputName(nodeById[to.uid], to.key, nodeById[head].kind), all = nodeById[to.uid].pictures.length
        if (name !== "Picture" || several > 1)
            return several > 1 && name === "Picture" ? several + " pictures" : name
        var same = w.from !== null && w.from.dst === to.uid && /^[0-9]+$/.test(w.from.key)
        var place = same && +to.key > +w.from.key ? +to.key : +to.key + 1
        return all + (same ? 0 : 1) > 1 ? "Picture " + place + " of " + (all + (same ? 0 : 1)) : name
    }
    // The point of a port that a wire ends at; `to` as targetOf() gives it
    function portPoint(to) {
        var p = places[to.uid], n = nodeById[to.uid]
        if (!hasNode(to.uid))
            return [0, 0]
        if (to.side === "top")
            return [to.x, p[1] - 7]
        return to.side === "left" ? [leftEdge(p, n) - 7, p[1] + nodeHeight(n) / 2] : outAt(to.uid, to.side === "right")
    }
    function dropWire() {
        var w = inHand, to = wireTarget, through = via
        letGo()
        if (!w || (to && w.from && to.uid === w.from.dst && to.key === w.from.key))
            return
        function connect(srcs, dsts) { backend.connectNodes(JSON.stringify(srcs), JSON.stringify(dsts), to.key) }
        if (through.length) {
            // from node to node in the order in which they were picked, and on to where it was dropped
            var head = w.ids, legs = []
            through.concat(to ? [to] : []).forEach(function(t, i) {
                var one = t.key.indexOf("x:") === 0 && !i ? [w.uid] : head
                legs.push(w.back ? [[t.uid], head, t.key] : [one, [t.uid], t.key])
                head = [t.uid]
            })
            backend.connectThrough(JSON.stringify(legs))
            return
        }
        if (w.from && to) backend.rewire(w.ids[0], w.from.dst, w.from.key, to.uid, to.key)
        else if (w.from) backend.disconnectNode(w.from.dst, w.from.key)
        else if (to && w.back) connect([to.uid], w.ids)
        else if (to) connect(to.key.indexOf("x:") === 0 ? [w.uid] : w.ids, [to.uid])
    }

    // ---------------------------------------------------------------- adding and choosing

    // Open a list of what can be added at (x, y) of the panel. `which`: "layer", "modifier",
    // "utility" or "all". A node goes where the mouse is (a right click), below what is selected,
    // or into the middle of the view; a layer at the end of the topmost row, where layers are.
    // `above`: entries of the right-click menu that come first, and what they do.
    function openAdd(which, x, y, atMouse, above, act) {
        if (!graph.id) {
            backend.askForComposition()
            return
        }
        var ids = selectedIds(), all = Object.keys(places), p
        if (atMouse) {
            var m = root.mapToItem(view, x, y)
            p = [gx(m.x) - nodeW / 2, gy(m.y) - 23]
        } else if (which === "layer" && all.length) {
            p = clear([Math.min.apply(null, all.map(function(i) { return places[i][0] })),
                       Math.min.apply(null, all.map(function(i) { return places[i][1] }))])
        } else if (ids.length === 0) {
            p = clear([gx(view.width / 2) - nodeW / 2, gy(view.height / 2)])
        } else {
            var mid = 0, low = -1e9
            ids.forEach(function(i) {
                mid += places[i][0] / ids.length
                low = Math.max(low, places[i][1])
            })
            p = [mid, low + step]
        }
        addAt = Qt.point(p[0], p[1])
        var ask = { layer: "Add a generator or source", modifier: "Add a modifier", utility: "Add", all: "Add a node" }
        var entries = (above || []).concat(JSON.parse(backend.catalog(which) || "[]"))
        openList(x, y, ask[which], JSON.stringify(entries), function(id) {
            if (id.indexOf("edit:") === 0) act(id.slice(5))
            else root.backend.addNode(id, root.addAt.x, root.addAt.y, JSON.stringify(root.selectedIds()))
        })
    }
    // The right-click menu, at a point of `view`. On a node or a modifier that is not selected it
    // selects that first; beside them the selection stays.
    function openMenu(x, y) {
        var uid = nodeAt(gx(x), gy(y)), tag = uid ? tagAt(uid, gx(x), gy(y)) : null, p = view.mapToItem(root, x, y)
        if (tag && !isAmong(picked, tag.uid, tag.name)) pickMods([tag])
        else if (uid && !tag && !selected[uid]) select([uid])
        else if (uid && !tag) picked = []
        openAdd("all", p.x, p.y, true, editEntries(), function(what) { root.edit(what, root.addAt.x, root.addAt.y, !!uid) })
    }
    function editEntries() {
        var ids = selectedIds(), out = [], icons = look.icons + "Timeline/"
        function count(n, what) { return n + " " + what + (n === 1 ? "" : "s") }
        function add(id, label, icon, keys) {
            out.push({ id: "edit:" + id, label: label, section: "Edit", icon: "" + icon, info: keys, last: true })
        }
        var what = picked.length ? count(picked.length, "Modifier") : ids.length ? count(ids.length, "Node") : ""
        if (what) add("cut", "Cut " + what, icons + "Cut", "Ctrl+X")
        if (what) add("copy", "Copy " + what, icons + "Act_Copy_Selection", "Ctrl+C")
        if (backend.clip) add("paste", "Paste " + backend.clip, icons + "Act_Paste", "Ctrl+V")
        if (!picked.length && ids.some(function(i) { return nodeById[i].kind !== "output" && nodeById[i].kind !== "input" }))
            add("group", "Group into Node Folder", Qt.resolvedUrl("../icons/ng_folder.svg"), "")
        return out
    }
    // `x`, `y`: where pasted nodes go; `onNodes`: copied modifiers go on the selected nodes
    function edit(what, x, y, onNodes) {
        var ids = JSON.stringify(selectedIds())
        if (what === "paste") backend.paste(x, y, onNodes ? ids : "[]")
        else if (what === "group") backend.groupNodes(ids)
        else if (picked.length) {
            var tags = tagText(picked)
            if (what === "cut") select([])
            backend.copyModifiers(tags, what === "cut")
        }
        else if (ids !== "[]") backend.copyNodes(ids, what === "cut")
    }
    function clear(p) {     // the place, moved to the right until no node is there
        var again = true
        while (again) {
            again = false
            for (var i in places) {
                var w = nodeWidth(nodeById[i]), left = leftEdge(places[i], nodeById[i])
                if (Math.abs(places[i][1] - p[1]) < 60 && p[0] < left + w + 10 && p[0] + nodeW + 10 > left) {
                    p = [left + w + 30, p[1]]
                    again = true
                }
            }
        }
        return p
    }
    // The lists that buttons on a node open. `what`: "modifier", "source" or "folders".
    function askBelow(item, what, uid) {
        var q = item.mapToItem(root, 0, item.height + 3 * u), ids = JSON.stringify(affected(uid))
        if (what === "modifier")
            openList(q.x, q.y, "Add a modifier", backend.catalog("modifier"),
                     function(id) { root.backend.addModifier(ids, id) })
        else if (what === "source")
            openList(q.x, q.y, "Choose a generator or source", backend.catalog("layer"),
                     function(id) { root.backend.setSource(ids, id) })
        else
            openList(q.x, q.y, "Search node folders", backend.folderChoices(uid),
                     function(id) { root.backend.linkFolders(ids, id) })
    }
    function openList(x, y, placeholder, entries, then) {
        listPopup.then = then
        listPopup.placeholder = placeholder
        listPopup.ask(JSON.parse(entries || "[]"))
        putAt(listPopup, x, y)              // after that: its height depends on the entries
    }

    // Put a popup at a point of the panel, or as near to it as it is all inside.
    function putAt(popup, x, y) {
        popup.x = Math.max(4, Math.min(x, root.width - popup.width - 4))
        popup.y = Math.max(4, Math.min(y, root.height - popup.height - 4))
    }
    function pickColor(uid) {
        colorPicker.ids = affected(uid)
        colorPicker.ask(nodeById[uid].color || look.node)
        var r = onScreen(uid)
        putAt(colorPicker, r.x, view.y + r.y + r.height + 12 * zoom * u)        // the node stays in sight
    }
    function rename(uid) {
        var n = nodeById[uid]
        if (!n)
            return
        renamer.uid = uid
        putAt(renamer, onScreen(uid).x, view.y + onScreen(uid).y)
        renamer.open()
        nameField.text = n.title
        nameField.forceActiveFocus()
        nameField.selectAll()
    }

    Connections {
        target: root.backend
        function onGraphChanged() { root.takeGraph() }
        function onMessage(text, isError) {
            note.text = text
            note.color = isError ? UICore.Theme.mainYellowColor : UICore.Theme.disabledTextColor
            noteTimer.restart()
        }
        function onNodesAdded(ids) {
            root.select(JSON.parse(ids))
            root.reveal(JSON.parse(ids)[0])
            root.tellTimeline()
            view.forceActiveFocus()
        }
        function onNodesDropped(ids) {      // copies of layers dragged in: the Timeline stays where it is
            root.select(JSON.parse(ids))
            root.reveal(JSON.parse(ids)[0])
            view.forceActiveFocus()
        }
        function onTagsAdded(tags) {        // the Inspector is not told: they were dragged or pasted
            root.pickMods(JSON.parse(tags).map(function(t) { return { uid: t[0], name: t[1] } }))
            view.forceActiveFocus()
        }
    }
    Component.onCompleted: takeGraph()
    Binding {
        target: root.backend
        property: "busy"
        value: root.dragging || root.inHand !== null || root.tagDrag !== null || board.pressed
    }

    GraphBar {
        id: bar
        width: parent.width
        z: 2
        graphView: root
    }

    // ---------------------------------------------------------------- the graph

    Item {
        id: view
        objectName: "ngView"
        anchors { left: parent.left; right: parent.right; top: bar.bottom; bottom: parent.bottom }
        clip: true
        focus: true

        function handles(event) {
            if (event.modifiers === Qt.ControlModifier)
                return [Qt.Key_C, Qt.Key_X, Qt.Key_V].indexOf(event.key) >= 0
            if ([Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_Tab].indexOf(event.key) >= 0)
                return true
            return event.modifiers === Qt.NoModifier && [Qt.Key_F, Qt.Key_D, Qt.Key_F2].indexOf(event.key) >= 0
        }
        // Autograph has shortcuts on some of these keys; this claims them while the graph has the
        // keyboard.
        Keys.onShortcutOverride: function(event) { event.accepted = handles(event) }
        Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Shift && root.inHand)
                root.moveWire(root.handAt.x, root.handAt.y, true)       // Shift on a node, without a move
            if (!handles(event))
                return
            event.accepted = true
            if (event.isAutoRepeat)
                return          // Delete on a modifier would go on with the node
            var ids = root.selectedIds()
            if (event.key === Qt.Key_F) {
                root.frameAll()
            } else if (event.key === Qt.Key_D) {
                if (ids.length)
                    root.backend.switchNodes("visible", JSON.stringify(ids), root.nodeById[ids[0]].off)
            } else if (event.key === Qt.Key_F2) {
                if (ids.length === 1)
                    root.rename(ids[0])
            } else if (event.key === Qt.Key_C || event.key === Qt.Key_X) {
                root.edit(event.key === Qt.Key_X ? "cut" : "copy")
            } else if (event.key === Qt.Key_V) {
                // under the mouse, or in the middle when it is somewhere else
                var inside = board.mouseX > 0 && board.mouseY > 0 && board.mouseX < view.width && board.mouseY < view.height
                var at = inside ? [board.mouseX, board.mouseY] : [view.width / 2, view.height / 2]
                root.edit("paste", root.gx(at[0]) - root.nodeW / 2, root.gy(at[1]) - 23, true)
            } else if (event.key === Qt.Key_Tab) {
                var p = view.mapToItem(root, board.mouseX, board.mouseY)
                root.openAdd("all", p.x, p.y, false)
            } else {
                root.removeSelected()
            }
        }

        // The empty board: a left drag selects (with Shift or Ctrl it adds and takes out), a middle,
        // right or Alt + left drag moves the view, the wheel zooms, a double click on a wire takes it
        // off. A right click, also one on a node, opens the menu.
        MouseArea {
            id: board
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
            property point last
            property point start
            property bool marquee: false
            onPressed: function(m) {
                view.forceActiveFocus()
                last = start = Qt.point(m.x, m.y)
                marquee = m.button === Qt.LeftButton && !(m.modifiers & Qt.AltModifier)
            }
            onPositionChanged: function(m) {
                if (!pressed || marquee)
                    return
                root.panBy(m.x - last.x, m.y - last.y)
                last = Qt.point(m.x, m.y)
            }
            onReleased: function(m) {
                var still = Math.hypot(m.x - start.x, m.y - start.y) < 4
                if (m.button === Qt.RightButton && still) {
                    root.openMenu(m.x, m.y)
                } else if (marquee && still) {
                    if (!(m.modifiers & (Qt.ShiftModifier | Qt.ControlModifier))) root.select([])
                } else if (marquee) {
                    var l = root.gx(Math.min(start.x, m.x)), r = root.gx(Math.max(start.x, m.x))
                    var t = root.gy(Math.min(start.y, m.y)), b = root.gy(Math.max(start.y, m.y))
                    var ids = Object.keys(root.places).filter(function(i) {
                        var q = root.places[i], n = root.nodeById[i], x = root.leftEdge(q, n)
                        return x < r && x + root.nodeWidth(n) > l && q[1] < b && q[1] + root.nodeHeight(n) > t
                    })
                    // from left to right, since wires are made in the order of the selection
                    ids.sort(function(i, k) {
                        var a = root.places[i], b = root.places[k]
                        return a[0] - b[0] || a[1] - b[1]
                    })
                    if (m.modifiers & (Qt.ShiftModifier | Qt.ControlModifier)) root.toggleSelected(ids)
                    else root.select(ids)
                    root.tellTimeline()
                }
                marquee = false
            }
            onDoubleClicked: function(m) {
                var w = m.button === Qt.LeftButton ? root.wireAt(root.gx(m.x), root.gy(m.y)) : null
                if (w)
                    root.backend.disconnectNode(w.to, w.key)
            }
            onWheel: function(w) {
                var z = Math.max(0.15, Math.min(2.5, root.zoom * Math.pow(1.0015, w.angleDelta.y)))
                var f = z / root.zoom
                root.zoom = z
                root.pan = Qt.point(w.x - (w.x - root.pan.x) * f, w.y - (w.y - root.pan.y) * f)
            }
        }

        Item {
            id: world
            x: root.pan.x; y: root.pan.y
            scale: root.zoom * root.u
            transformOrigin: Item.TopLeft
            Repeater {
                model: wireRows
                delegate: Wire {
                    required property int index
                    readonly property var w: root.graph.wires[index] || root.noWire
                    readonly property string src: root.sourceOf(w)
                    readonly property bool there: root.hasNode(src) && root.hasNode(w.to)
                    readonly property var held: root.inHand ? root.inHand.from : null
                    // an end moves along when its node is dragged
                    function end(uid, p) {
                        return root.shifting && root.selected[uid] ? [p[0] + root.dragBy.x, p[1] + root.dragBy.y] : p
                    }
                    visible: there && !(held && held.dst === w.to && held.key === w.key)
                    side: w.data
                    target: root.targetWire === index
                    z: target ? 2 : 0       // not hidden by the node that is dragged over it
                    zoom: root.zoom
                    from: there ? end(src, root.outAt(src, w.data)) : [0, 0]
                    to: there ? end(w.to, root.inAt(w.to, w)) : [0, 0]
                }
            }
            Repeater {
                model: nodeRows
                delegate: GraphNode { graphView: root; canvas: view }
            }
            Repeater {  // the wire in hand: see handWire()
                model: root.inHand ? root.inHand.ids.length + root.via.length : 0
                Wire {
                    required property int index
                    readonly property var stretch: root.handWire(index)
                    objectName: "ngHandWire"
                    z: 2
                    side: !!root.inHand && root.inHand.data
                    hot: stretch.hot
                    zoom: root.zoom
                    from: stretch.from
                    to: stretch.to
                }
            }
            Repeater {  // the copies that a drag with Ctrl makes
                model: root.copying && root.dragging ? root.selectedIds() : []
                Rectangle {
                    required property var modelData
                    readonly property var n: root.nodeById[modelData]
                    objectName: "ngGhost"
                    z: 3
                    x: root.leftEdge(root.places[modelData], n) + root.dragBy.x; y: root.places[modelData][1] + root.dragBy.y
                    width: root.nodeWidth(n); height: root.nodeHeight(n)
                    color: n.color || look.nodeSelected
                    opacity: 0.75
                    border.width: 1
                    border.color: look.nodeEdge
                    Text {
                        anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                        text: "+  " + parent.n.title
                        color: look.text
                        font { family: UICore.Theme.guiMainFont.family; pixelSize: 13 }
                    }
                }
            }
            Row {           // the modifiers in hand, or the copies that a drag with Ctrl makes
                objectName: "ngTagsInHand"
                visible: !!root.tagDrag
                z: 3
                spacing: root.tagStep - root.tagSize
                x: root.tagPoint.x - root.tagSize / 2; y: root.tagPoint.y - root.tagSize / 2
                Repeater {
                    model: root.tagDrag ? root.tagDrag.icons : []
                    Rectangle {
                        required property var modelData
                        width: root.tagSize; height: width
                        radius: 2
                        color: look.picked
                        border.width: 1
                        border.color: UICore.Theme.mainYellowColor
                        IconImage {
                            anchors.centerIn: parent
                            width: 17; height: 17
                            sourceSize: Qt.size(51, 51)
                            source: parent.modelData
                            color: look.tint(parent.modelData, look.text)
                        }
                    }
                }
                Text {
                    visible: root.tagCopying
                    height: root.tagSize
                    verticalAlignment: Text.AlignVCenter
                    text: "+"
                    color: UICore.Theme.mainYellowColor
                    font { family: UICore.Theme.guiMainFont.family; pixelSize: 18 }
                }
            }
        }

        NodeArrows {
            objectName: "ngArrows"
            graphView: root
            canvas: view
        }
        NodeTools {
            objectName: "ngTools"
            graphView: root
        }

        Breadcrumb {
            x: 10 * root.u; y: 8 * root.u
            graphView: root
        }

        // Items of the Project panel (or Autograph 4D's Sources panel) and files from outside: on
        // a wire they are laid over the picture in it, anywhere else they are loose nodes. Layers
        // out of the Outliner come in as copies, the same way. Presets out of the Presets panel:
        // a modifier goes among the modifiers of the node it is dropped on (else it is a node, on
        // a wire inside it), a generator is a new node or the source of the layer node below it.
        DropArea {
            id: drop
            objectName: "ngDrop"
            anchors.fill: parent
            readonly property string itemKey: "ProjectPanelDragMimeTypeKey"
            readonly property string layerKey: "application/x-ag4d-layers"      // must match Outliner.qml
            readonly property string presetKey: "application/x-ag4d-preset"     // must match Presets.qml presetMime
            property string presetKind: ""      // what the presets in the drag are: "mod", "gen", "layer"
            function kindOf(d) {
                if (!root.graph.id) return ""
                if (d.keys.indexOf(presetKey) >= 0) return presetKind ? "presets" : ""
                if (d.keys.indexOf(layerKey) >= 0) return "layers"
                return d.hasUrls || d.keys.indexOf(itemKey) >= 0 ? "items" : ""
            }
            function takes(d) { return kindOf(d) !== "" }
            function wireAt(d) { return root.wireUnder(root.gx(d.x) - 15, root.gy(d.y) - 15, 30, 30, false) }
            // the node that takes the presets itself, so that they do not go into a wire below it
            function nodeFor(d) {
                if (kindOf(d) !== "presets" || presetKind === "layer") return ""
                var id = root.nodeAt(root.gx(d.x), root.gy(d.y))
                return id && (presetKind === "mod" || root.nodeById[id].kind === "layer") ? id : ""
            }
            onEntered: function(d) {
                presetKind = d.keys.indexOf(presetKey) >= 0 ? root.backend.presetDropKind("" + d.getDataAsString(presetKey)) : ""
                d.accepted = takes(d)
            }
            onPositionChanged: function(d) {
                var ok = takes(d), mods = ok && kindOf(d) === "presets" && presetKind === "mod"
                if (mods) root.aimTag(root.gx(d.x), root.gy(d.y), "")
                else root.modTarget = null
                root.targetWire = ok && !root.modTarget && !nodeFor(d) ? wireAt(d) : -1
            }
            onExited: { root.targetWire = -1; root.modTarget = null }
            onDropped: function(d) {
                var kind = kindOf(d), to = root.modTarget, on = nodeFor(d)
                root.targetWire = -1
                root.modTarget = null
                if (!kind)
                    return
                var gx = root.gx(d.x), gy = root.gy(d.y)
                if (kind !== "items") {
                    var hit = to || on ? null : root.graph.wires[wireAt(d)]
                    var wire = hit ? JSON.stringify([hit.to, hit.key]) : ""
                    d.accept(Qt.CopyAction)
                    if (kind === "layers")
                        root.backend.dropLayers(gx - root.nodeW / 2, gy - 23, wire)
                    else
                        root.backend.dropPresets("" + d.getDataAsString(presetKey), gx - root.nodeW / 2, gy - 23,
                                                 to ? to.uid : on, to ? to.at : -1, wire)
                    return
                }
                var text = "", urls = [], w = root.graph.wires[wireAt(d)]
                if (d.keys.indexOf(itemKey) >= 0) {
                    var bytes = new Uint8Array(d.getDataAsArrayBuffer(itemKey))
                    for (var i = 0; i < bytes.length; ++i)
                        text += String.fromCharCode(bytes[i])
                } else {
                    for (var k = 0; k < d.urls.length; ++k)
                        urls.push("" + d.urls[k])
                }
                d.accept(Qt.CopyAction)     // never a move: that would take the items out of their folder
                root.backend.dropItems(text, JSON.stringify(urls), root.gx(d.x) - root.nodeW / 2, root.gy(d.y) - 23,
                                       w ? JSON.stringify([w.to, w.key]) : "")
            }
        }
        Rectangle {
            anchors.fill: parent
            visible: drop.containsDrag
            color: "transparent"
            border { width: 2 * root.u; color: UICore.Theme.highlightColor }
        }

        Rectangle {     // the selection rectangle
            visible: board.pressed && board.marquee
            x: Math.min(board.start.x, board.mouseX); y: Math.min(board.start.y, board.mouseY)
            width: Math.abs(board.mouseX - board.start.x); height: Math.abs(board.mouseY - board.start.y)
            color: Qt.rgba(1, 1, 1, 0.04)
            border.color: UICore.Theme.highlightColor
        }

        NodeMap {
            objectName: "ngMap"
            anchors { right: parent.right; bottom: parent.bottom; margins: 10 * root.u }
            visible: root.backend.mapOn && !!root.graph.id
            graphView: root
            canvas: view
        }

        UICore.Text {
            id: note
            objectName: "ngNote"
            anchors { left: parent.left; bottom: parent.bottom; margins: 8 * root.u }
            width: Math.min(implicitWidth, view.width - (root.backend.mapOn ? 215 : 16) * root.u)
            wrapMode: Text.Wrap
            Timer {
                id: noteTimer
                interval: 8000
                onTriggered: note.text = ""
            }
        }

        Column {
            anchors.centerIn: parent
            visible: !root.graph.id
            spacing: 10 * root.u
            UICore.Text {
                width: Math.min(300 * root.u, view.width - 24 * root.u)
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: "Start with an empty node graph, or with the layers of a composition."
                color: UICore.Theme.disabledTextColor
            }
            BarButton {
                anchors.horizontalCenter: parent.horizontalCenter
                icon: Qt.resolvedUrl("../icons/ng_plus.svg")
                text: "New Node Graph..."
                onClicked: root.backend.askForComposition()
            }
        }
    }

    ListPopup {
        id: listPopup
        property var then: null
        listName: "ngAddList"
        height: Math.min((entries.length < 10 ? 38 + 24 * entries.length + 24 * headings : 400) * root.u, root.height - 8)
        onChosen: function(id) { if (then) then(id) }
    }
    ColorPicker {
        id: colorPicker
        property var ids: []
        onEdited: function(color) {
            var marked = {}
            ids.forEach(function(i) { marked[i] = true })
            root.paint = { ids: marked, color: color }
        }
        onClosed: {
            if (root.paint)
                root.backend.setColor(JSON.stringify(ids), root.paint.color)
            root.paint = null
        }
    }
    Q.Popup {
        id: renamer
        property string uid
        width: 200 * root.u; height: 28 * root.u
        padding: 3 * root.u
        background: Rectangle {
            color: look.field
            border.width: 1
            border.color: UICore.Theme.highlightColor
            radius: 2 * root.u
        }
        contentItem: TextInput {
            id: nameField
            objectName: "ngName"
            leftPadding: 5 * root.u
            verticalAlignment: TextInput.AlignVCenter
            color: UICore.Theme.textColor
            font: UICore.Theme.guiMainFont
            selectByMouse: true
            clip: true
            Keys.onShortcutOverride: function(event) { event.accepted = true }
            Keys.onEscapePressed: renamer.close()
            onAccepted: {
                renamer.close()
                root.backend.renameNode(renamer.uid, text)
            }
        }
    }
}
