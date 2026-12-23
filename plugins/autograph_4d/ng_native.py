"""Autograph's own Project panel, reached through its QML items: the icon of node graphs there,
and the project items of a drag that comes out of it (or out of the Sources panel of Autograph
4D, which sends the same data). None of this is documented by Maxon, so every caller copes with
"not found". The QML half is qml/ProjectBridge.qml."""
import base64
import binascii
import json
import re
import struct

from PySide6.QtCore import QMetaObject, Q_ARG
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

DRAG_KEY = "ProjectPanelDragMimeTypeKey"


def find_items(wanted):
    """{name: [items]} of the window items for which ``wanted(item)`` gives a name. Every wrapper
    is kept until the walk is over: one that is collected meanwhile crashes Autograph."""
    found, seen = {}, []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        stack = [root] if root is not None else []
        while stack:
            it = stack.pop()
            seen.append(it)
            name = wanted(it)
            if name:
                found.setdefault(name, []).append(it)
            stack.extend(it.childItems())
    return found


def part_of_interest(it):
    """For find_items(): the items of Autograph's interface that this plug-in works with."""
    name = it.objectName()
    if name in ("newLayerButton", "projectPanelTreeView"):
        return name
    kind = it.metaObject().className()
    if kind.startswith("ProjectPanelContent"):
        return "projectPanel"
    if kind.startswith("DesktopGridView"):
        return "projectPanelGridView"
    return ""


def show_icons(bridge, views, graphs, names):
    """Give the graphs among the Project panel's items their icon. ``graphs``: their unique
    names; ``names``: the display names that only graphs have."""
    wanted = {"graphs": dict.fromkeys(sorted(graphs), True), "graphNames": dict.fromkeys(sorted(names), True)}
    for key, v in wanted.items():
        if bridge.property("_" + key) != json.dumps(v):     # a dynamic property: what was set last
            bridge.setProperty("_" + key, json.dumps(v))
            bridge.setProperty(key, v)
    for view in views:
        QMetaObject.invokeMethod(bridge, "attach", Q_ARG("QVariant", view))


def drag_addresses(text):
    """The addresses in a Project panel drag: base64 of a big-endian int32 count and one 64-bit
    address per item."""
    try:
        raw = base64.b64decode(text, validate=True)
        n = struct.unpack(">i", raw[:4])[0]
        return list(struct.unpack(">%dQ" % n, raw[4:4 + 8 * n])) if 0 < n < 10000 else []
    except (struct.error, binascii.Error, ValueError):
        return []


def dragged_names(bridge, text):
    """The unique names of the project items in a drag's data, in its order. The data is compared
    with the items of the Project panel; an address is never followed."""
    wanted = drag_addresses(text)
    panels = find_items(part_of_interest).get("projectPanel", []) if wanted else []
    for panel in panels:
        bridge.setProperty("out", "")       # what a call that failed would leave behind
        QMetaObject.invokeMethod(bridge, "addresses", Q_ARG("QVariant", panel.property("projectItemTreeModel")))
        at = {}
        for printed, name in json.loads(bridge.property("out") or "[]"):
            m = re.search(r"\(0x([0-9a-fA-F]+)", printed)
            if m:
                at[int(m.group(1), 16)] = name
        if all(a in at for a in wanted):
            return [at[a] for a in wanted]
    return []
