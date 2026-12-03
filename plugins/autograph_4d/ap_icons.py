"""Icons of generators and modifiers, as the Inspector shows them.

The Python API has no icon for an Effect, and the icon files are not named after the effects
(the Cloner's is "Instancer", Math's is "Num_Math", OFX plug-ins bring a PNG of their own). The
list Autograph itself uses lives on the QML side: ``project.effectPluginModifierFlatModel`` is a
filter over a model with one row per effect plug-in, with the roles ``displayText`` and
``iconUrl``. It is reached through any QML item of the main window that has a ``project``
property, resolved by a two-line QML helper (PySide cannot convert the project object itself).

Only those two roles are read. The ``plugin`` role must not be touched: fetching the plug-in
objects from JavaScript hands their ownership to the QML engine and Autograph crashes on quit
(seen in a test script: exit code 0xC0000374, heap corruption).
"""
import os
import time

import Autograph
from PySide6.QtCore import QAbstractItemModel, QByteArray, QModelIndex, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

from ap_log import log

_HELPER = b"""
import QtQuick
QtObject {
    property Item target: null
    property QtObject model: target && target.project ? target.project.effectPluginModifierFlatModel : null
}
"""

_RETRY_SECONDS = 4.0
_MAX_TRIES = 12

_icons = {}         # UI name -> [icon url], in the order Autograph lists the plug-ins
_loaded = False
_tries = 0
_next_try = 0.0


def loaded():
    """True once the icons have been read (load() has succeeded)."""
    return _loaded


def load():
    """Read the plug-in list once. Returns True on the call that succeeds, so the caller can
    rebuild what it already drew without icons. Cheap when there is nothing to do."""
    global _loaded, _tries, _next_try
    if _loaded or _tries >= _MAX_TRIES or time.monotonic() < _next_try:
        return False
    _tries += 1
    _next_try = time.monotonic() + _RETRY_SECONDS
    helper = None
    try:
        comp = QQmlComponent(Autograph.app.getQmlEngine())
        comp.setData(QByteArray(_HELPER), QUrl("autograph_4d_icons.qml"))
        if comp.isError():
            log("icons: helper failed: %s" % comp.errorString())
            _tries = _MAX_TRIES
            return False
        helper = comp.create()
        proxy = None
        for win in QGuiApplication.topLevelWindows():
            root = win.property("contentItem")
            if root is None:
                continue
            stack = [root]
            while stack and proxy is None:
                it = stack.pop()
                stack.extend(it.childItems())
                if it.metaObject().indexOfProperty("project") < 0:
                    continue
                helper.setProperty("target", it)
                found = helper.property("model")
                if isinstance(found, QAbstractItemModel):
                    proxy = found
            if proxy is not None:
                break
        if proxy is None:
            return False
        model = proxy.sourceModel() if hasattr(proxy, "sourceModel") else proxy
        roles = {bytes(v).decode(): int(k) for k, v in model.roleNames().items()}
        name_role, icon_role = roles.get("displayText"), roles.get("iconUrl")
        if name_role is None or icon_role is None:
            log("icons: the plug-in list has no name / icon role: %s" % sorted(roles))
            _tries = _MAX_TRIES
            return False
        found = {}
        root_index = QModelIndex()
        for r in range(model.rowCount(root_index)):
            idx = model.index(r, 0, root_index)
            name = model.data(idx, name_role)
            url = model.data(idx, icon_role)
            url = url.toString() if hasattr(url, "toString") else str(url or "")
            if not name or not url:
                continue
            if url.startswith("file:"):
                if not os.path.exists(QUrl(url).toLocalFile()):
                    continue
            urls = found.setdefault(str(name), [])
            if url not in urls:
                urls.append(url)
        if not found:
            return False
        _icons.clear()
        _icons.update(found)
        _loaded = True
        log("icons: %d effect icons read from Autograph's plug-in list" % len(_icons))
        return True
    except Exception as e:
        log("icons: reading the plug-in list failed: %s" % e)
        return False
    finally:
        if helper is not None:
            try:
                helper.setProperty("target", None)
                helper.deleteLater()
            except Exception:
                pass


def lookup(kind, name, dtype=""):
    """Icon url for an effect by UI name. ``kind`` is "gen" or "mod"; ``dtype`` (an EffectType
    name such as "Image" or "Transform3D") settles the few names that several effects share."""
    urls = _icons.get(name)
    if not urls:
        return ""
    if len(urls) == 1:
        return urls[0]
    folder = "/Generators/" if kind == "gen" else "/Modifiers/"
    cands = [u for u in urls if folder in u] or urls
    if len(cands) > 1 and dtype:
        want_3d = dtype.endswith("3D")
        by_dim = [u for u in cands if ("3D" in u.rsplit("/", 1)[-1]) == want_3d]
        cands = by_dim or cands
        if len(cands) > 1:
            numeric = dtype != "Image"
            by_type = [u for u in cands if ("Num_" in u) == numeric]
            cands = by_type or cands
    return cands[0]
