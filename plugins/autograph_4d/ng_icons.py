"""The icons and names that Autograph shows for effects.

The Python API has no icons. Autograph's own list of effect plug-ins does; it is reached through
any QML item that has a ``project`` (the way of ap_icons.py beside this file). Only the roles for the name and the icon are read: reading the ``plugin`` role from
JavaScript makes Autograph crash on quit.

Autograph's own effects are found in that list by name. A third-party effect is found by its
class id, which is the name of its icon's file; that also gives the name Autograph shows for it
without making one, which can load the whole plug-in.
"""
import os

import Autograph
from PySide6.QtCore import QAbstractItemModel, QByteArray, QModelIndex, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

import ng_graph as G
import ng_read as R
from ng_log import log

ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
_HERE = os.path.dirname(os.path.abspath(__file__))
GRAPH_ICON = QUrl.fromLocalFile(os.path.join(_HERE, "icon_node_graph.svg")).toString()
OUT_ICON, OUT_OFF_ICON = (QUrl.fromLocalFile(os.path.join(_HERE, "qml", "icons", "ng_" + n)).toString() for n in ("out.svg", "out_off.svg"))
FOLDER_ICON = QUrl.fromLocalFile(os.path.join(_HERE, "qml", "icons", "ng_folder.svg")).toString()
LINK_ICON = QUrl.fromLocalFile(os.path.join(_HERE, "qml", "icons", "ng_link.svg")).toString()
MERGE_ICON = ICONS + "Merge/new/Normal"
ADJUST_ICON, TRANSFORM_ICON = ICONS + "Layer/Adjustment_Layer", ICONS + "Modifiers/Transform"
MODIFIER_ICON, GENERATOR_ICON = ICONS + "Params/Modifiers_Button", ICONS + "Params/Generators_Button"
COMP_ICON = ICONS + "Medias_Types/Composition"
ITEM_ICONS = {"comp": COMP_ICON, "graph": GRAPH_ICON,
              "still": ICONS + "Medias_Types/Raster_Still_Image", "video": ICONS + "Medias_Types/Video"}

_HELPER = b"""
import QtQuick
QtObject {
    property Item target: null
    property QtObject model: target && target.project ? target.project.effectPluginModifierFlatModel : null
}
"""
_MAX_TRIES = 5

_own = {}           # name -> [icon urls] of Autograph's own effects (several effects share a name)
_others = {}        # class id -> (name, icon url) of third-party effects
_state = {"loaded": False, "tries": 0}


def _read(model):
    roles = {bytes(v).decode(): int(k) for k, v in model.roleNames().items()}
    name_role, icon_role = roles["displayText"], roles["iconUrl"]
    for r in range(model.rowCount(QModelIndex())):
        index = model.index(r, 0, QModelIndex())
        name, url = str(model.data(index, name_role) or ""), model.data(index, icon_role)
        url = url.toString() if hasattr(url, "toString") else str(url or "")
        if url.startswith("file:"):
            path = QUrl(url).toLocalFile()
            if os.path.isfile(path):
                _others[os.path.splitext(os.path.basename(path))[0]] = (name, url)
        elif name and url:
            _own.setdefault(name, []).append(url)


def load():
    """Read the list once; until that worked, every effect has the general icon."""
    if _state["loaded"] or _state["tries"] >= _MAX_TRIES:
        return
    _state["tries"] += 1
    helper, seen = None, []     # the wrappers of the items walked through: see ng_native.find_items
    try:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_HELPER), QUrl("node_graph_icons.qml"))
        helper = comp.create()
        stack = [w.property("contentItem") for w in QGuiApplication.topLevelWindows()]
        while stack and not _own:
            it = stack.pop()
            if it is None:
                continue
            seen.append(it)
            stack.extend(it.childItems())
            if it.metaObject().indexOfProperty("project") >= 0:
                helper.setProperty("target", it)
                found = helper.property("model")
                if isinstance(found, QAbstractItemModel):       # only valid while `target` is set
                    _read(found.sourceModel() if hasattr(found, "sourceModel") else found)
        _state["loaded"] = bool(_own)
    except Exception as e:
        log("icons: Autograph's list of effects could not be read: %s: %s" % (type(e).__name__, e))
    finally:
        if helper is not None:
            helper.setProperty("target", None)
            helper.deleteLater()


def label(class_id):
    if class_id.startswith("Autograph."):
        return G.class_label(class_id)
    if class_id in _others:
        return _others[class_id][0]
    return class_id.split("Universe_")[-1].split(".")[-1].replace("_OFX", "").replace("_", " ")


def of_effect(class_id, generator=False):
    """The icon of an image effect."""
    if class_id in _others:
        return _others[class_id][1]
    if not class_id.startswith("Autograph."):
        return GENERATOR_ICON if generator else MODIFIER_ICON
    urls = _own.get(G.class_label(class_id), [])
    # several effects may share a name: not the ones for numbers, and the right kind
    plain = [u for u in urls if "/Num_" not in u and not u.endswith("_3D")] or urls
    kind = [u for u in plain if ("/Generators/" in u) == generator] or plain
    return kind[0] if kind else (GENERATOR_ICON if generator else MODIFIER_ICON)


def add_to(nodes):
    """Give the nodes that GraphReader.read() describes, and their modifiers, their icons."""
    load()
    for n in nodes:
        n["icon"] = _of_node(n)
        for m in n["mods"]:
            m["icon"] = of_effect(m["cls"])


def _of_node(node):
    kind = node["kind"]
    if kind == R.LAYER:
        return ITEM_ICONS.get(node["item"]) or (of_effect(node["cls"], True) if node["cls"] else GENERATOR_ICON)
    if kind == R.FX:
        return of_effect(node["cls"]) if node["cls"] else MODIFIER_ICON
    if kind == R.OUTPUT:
        return OUT_ICON if node["active"] else OUT_OFF_ICON
    return {R.MERGED: MERGE_ICON, R.ADJUST: ADJUST_ICON, R.TRANSFORM: TRANSFORM_ICON, R.FOLDER: FOLDER_ICON,
            R.INPUT: ICONS + "ProjectWindow/Import"}.get(kind, GRAPH_ICON)


def of_item(item):
    """The icon of a project item that has a picture."""
    e = item.getMainEffectInstance()
    if G.is_comp(e):
        return GRAPH_ICON if G.is_graph(e) else COMP_ICON
    return ITEM_ICONS[G.file_kind(item.getFilePath())]
