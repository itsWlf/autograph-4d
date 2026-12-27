// What the palettes take from Autograph's own window: the Timelines' new-layer menus and the menu
// bar's Generators and Modifiers menus, read and triggered by entryID (no API has them), and the
// Viewers' tool buttons, told apart by their icons and clicked (no API has the tools either).
// Made once from Python (pal_commands.py) and shared by every palette. Every function leaves its
// answer in `out`, a text: a function that returned one of Autograph's objects would hand it to
// the JavaScript engine to delete.
import QtQuick
import QtQuick.Controls     // ToolTip: where a tool button has its name

QtObject {
    id: root
    property string out: ""
    property var addButtons: []     // the Timelines' "new layer" buttons
    property var menuButtons: []    // the menu bar's buttons
    property var toolButtons: []    // the Viewers' tool buttons

    // Look through a window. Done here and not in Python, where it takes ten times as long.
    function scan(window, first) {
        var add = first ? [] : addButtons, bar = first ? [] : menuButtons, tools = first ? [] : toolButtons
        var stack = [window]
        while (stack.length) {
            var kids = stack.pop().children
            for (var i = 0; i < kids.length; ++i) {
                var k = kids[i]
                if (k.objectName === "newLayerButton")
                    add.push(k)
                else if (("" + k).indexOf("MenuBarButton") === 0)
                    bar.push(k)
                else if (("" + k).indexOf("ViewerToolButton") === 0)
                    tools.push(k)
                else
                    stack.push(k)
            }
        }
        addButtons = add
        menuButtons = bar
        toolButtons = tools
        out = add.length + "/" + bar.length + "/" + tools.length
    }

    function alive(b) { try { return !!b && !!b.model && !!b.parent } catch (e) { return false } }

    // The panel an item sits in: the tab contents have it as `panel`.
    function labelOf(item) {
        for (var p = item; p; p = p.parent)
            if (p.panel !== undefined && p.panel && p.panel.label !== undefined)
                return "" + p.panel.label
        return ""
    }

    // The new-layer button of the Timeline with this name, else of any Timeline; else null.
    function addButton(label) {
        var any = null
        for (var i = 0; i < addButtons.length; ++i) {
            if (!alive(addButtons[i]))
                continue
            if (labelOf(addButtons[i]) === label)
                return addButtons[i]
            any = any || addButtons[i]
        }
        return any
    }

    function menuButton(text) {
        for (var i = 0; i < menuButtons.length; ++i)
            if (alive(menuButtons[i]) && ("" + menuButtons[i].text).toLowerCase() === text)
                return menuButtons[i]
        return null
    }

    function state(label) {
        var b = addButton(label)
        var tool = false
        for (var i = 0; i < toolButtons.length && !tool; ++i)
            tool = there(toolButtons[i])
        out = (b ? "timeline" : "") + (menuButton("generators") ? " menus" : "") + (tool ? " tools" : "")
    }

    // ---- the Viewer's tools. A tool button has no name: its icon's file name is one
    // ("Select_Layer", "Pen_Tool"), and stays the same in every Viewer.
    function there(b) { try { return !!b && !!b.parent && b.icon !== undefined } catch (e) { return false } }
    function toolName(b) {
        var s = "" + b.icon.source
        s = s.substring(s.lastIndexOf("/") + 1)
        var cut = s.search(/[.+?]/)
        return cut > 0 ? s.substring(0, cut) : s
    }
    // [{n: name, t: the button's tooltip, i: icon}], each tool once
    function tools() {
        var res = [], seen = {}
        for (var i = 0; i < toolButtons.length; ++i) {
            var b = toolButtons[i]
            if (!there(b))
                continue
            var n = toolName(b)
            if (!n || seen[n])
                continue
            seen[n] = true
            var tip = ""
            try { tip = "" + b.ToolTip.text } catch (e) { tip = "" }
            res.push({ n: n, t: tip, i: "" + b.icon.source })
        }
        out = JSON.stringify(res)
    }
    // The names of the tools that are on, joined by commas (those of the first Viewer that
    // shows its tools; every Viewer has its own).
    function toolState() {
        var on = [], seen = {}
        for (var i = 0; i < toolButtons.length; ++i) {
            var b = toolButtons[i]
            if (!there(b))
                continue
            var n = toolName(b)
            if (seen[n])
                continue
            seen[n] = true
            if (b.checked)
                on.push(n)
        }
        out = on.join(",")
    }
    // Click the tool button with this name in every Viewer (each keeps its own tool).
    function runTool(name) {
        var done = 0, off = 0
        for (var i = 0; i < toolButtons.length; ++i) {
            var b = toolButtons[i]
            if (!there(b) || toolName(b) !== name)
                continue
            // hidden by Autograph itself (the 3D tool in a 2D view), not by a hidden panel
            if (!b.enabled || (!b.visible && b.parent.visible)) { ++off; continue }
            if (!b.checked)
                b.click()
            ++done
        }
        out = done ? "ok" : off ? "off" : "missing"
    }

    // [{e: entryID, t: text, i: icon, k: the entries of a sub-menu}]
    function walk(menu, depth) {
        var res = [], list = menu ? menu.entries : null
        for (var i = 0; list && i < list.length; ++i) {
            var x = list[i]
            res.push({ e: "" + x.entryID, t: "" + x.text, i: x.icon && x.icon.source ? "" + x.icon.source : "",
                       k: depth < 5 && x.entries !== undefined && x.entries && x.entries.length ? walk(x, depth + 1) : [] })
        }
        return res
    }
    function layers(label) {
        var b = addButton(label)
        out = b ? JSON.stringify(walk(b.model, 0)) : "[]"
    }
    function effects(text) {
        var b = menuButton(text)
        out = b ? JSON.stringify(walk(b.model, 0)) : "[]"
    }

    // Trigger one entry of the new-layer menu. `path`: entryIDs joined by "/" through a sub-menu;
    // "#n" behind one is the n-th entry with that ID, counted from 0 (both adjustment layers
    // share an ID).
    function runLayer(label, path) {
        var b = addButton(label)
        if (!b) { out = "no menu"; return }
        if (!b.enabled) { out = "off"; return }
        var x = b.model, parts = path.split("/")
        for (var p = 0; p < parts.length && x; ++p) {
            var id = parts[p].split("#")[0], n = parseInt(parts[p].split("#")[1] || "0"), list = x.entries
            x = null
            for (var i = 0; list && i < list.length; ++i)
                if ("" + list[i].entryID === id && n-- === 0) { x = list[i]; break }
        }
        fire(x)
    }
    // Trigger one entry of the Generators / Modifiers menu, wherever it sits there.
    function runEffect(text, id) {
        var b = menuButton(text)
        if (!b) { out = "no menu"; return }
        var stack = [b.model]
        while (stack.length) {
            var list = stack.pop().entries
            for (var i = 0; list && i < list.length; ++i) {
                if (list[i].entries !== undefined && list[i].entries && list[i].entries.length)
                    stack.push(list[i])
                else if ("" + list[i].entryID === id) { fire(list[i]); return }
            }
        }
        out = "missing"
    }
    function fire(x) {
        if (!x || typeof x.trigger !== "function") { out = "missing"; return }
        if (x.enabled === false) { out = "off"; return }
        out = "ok"
        x.trigger()
    }

    function hasPalette(item) {
        if (item.objectName === "paletteRoot")
            return true
        for (var i = 0; i < item.children.length; ++i)
            if (item.children[i].objectName === "paletteRoot" || (item.children[i].children.length < 4 && hasPalette(item.children[i])))
                return true
        return false
    }
    // The first tab view of a window that has tabs and no palette among them.
    function otherView(item) {
        if (("" + item).indexOf("WorkspacePanelTabView_") === 0) {
            for (var t = 0; t < item.tabs.length; ++t)
                if (hasPalette(item.tabs[t]))
                    return null
            return item.tabs.length ? item : null
        }
        for (var i = 0; i < item.children.length; ++i) {
            var found = otherView(item.children[i])
            if (found)
                return found
        }
        return null
    }

    // The window a panel is docked to, for a palette that floats in a window of its own: the one
    // with the (first) Timeline.
    function mainWindowNode() {
        var b = addButton("")
        for (var p = b; p; p = p.parent)
            if (("" + p).indexOf("WorkspacePanelTabView_") === 0) {
                for (var n = p.containerUINode; n; n = n.parent)
                    if (("" + n).indexOf("LA_1_0::Window(") === 0)
                        return n
            }
        return null
    }
}
