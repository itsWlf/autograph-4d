"""Finding Autograph's own QML items in the main window.

Several things have no Python API but exist as QML items of the built-in panels: the
Inspector's parameter trees, the viewer's tool buttons and each tool's option controls. They
are found by walking the item tree of the top-level windows and looking at class names (QML
type names carry a suffix such as ``_QMLTYPE_262``, so names are matched by their start).

Items found here belong to Autograph: they are destroyed when a panel is closed or rebuilt.
Keep them only briefly, look them up again when in doubt, and wrap every access (a wrapper of
a deleted item raises RuntimeError).
"""
from PySide6.QtCore import QObject
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

from ap_log import log

_LOGGED = set()     # what _log_once has logged already


def _log_once(what, e):
    """Log a failure once per `what`: the walks here run often, and a failure makes every
    finder come back empty without a trace."""
    if what not in _LOGGED:
        _LOGGED.add(what)
        log("native items: %s failed: %s" % (what, e))


def window_items():
    """Every QQuickItem below the top-level windows (a few thousand; do not call per poll)."""
    out = []
    try:
        for win in QGuiApplication.topLevelWindows():
            root = win.property("contentItem")
            if root is None:
                continue
            stack = [root]
            while stack:
                it = stack.pop()
                out.append(it)
                try:
                    stack.extend(it.childItems())
                except Exception:
                    pass
    except Exception as e:
        _log_once("walking the windows", e)
    return out


def items_below(root):
    """Every QQuickItem below one item (the item itself included): the walk for a panel that
    works through one native panel only."""
    out = []
    try:
        stack = [root] if root is not None else []
        while stack:
            it = stack.pop()
            out.append(it)
            try:
                stack.extend(it.childItems())
            except Exception:
                pass
    except Exception as e:
        _log_once("walking a panel", e)
    return out


def class_name(item):
    """The class name of a QML item ("" for a wrapper whose item is gone)."""
    try:
        return item.metaObject().className()
    except Exception:
        return ""


def alive(item):
    """True when the wrapper still has its item. Autograph destroys its items when a panel is
    rebuilt; touching the wrapper then raises."""
    try:
        return item is not None and item.metaObject() is not None and item.objectName() is not None
    except Exception:
        return False


def find_inspector(items=None):
    """(host, docks) of the Inspector: its PropertiesPanelContent item (has ``project``) and
    every EffectDockContent (each has ``effect`` and ``frontendObjectTreeNode``: an object the
    Inspector shows or has pinned). The Inspector may be a hidden tab, so visibility is not
    asked; which dock shows the wanted object is decided in QML, by the effect's unique name
    (Python cannot read the ``effect`` property)."""
    host, docks = None, []
    for it in items if items is not None else window_items():
        cn = class_name(it)
        if host is None and cn.startswith("PropertiesPanelContent"):
            host = it
        elif cn.startswith("EffectDockContent"):
            docks.append(it)
    return host, docks


def find_timeline(items=None):
    """The Timeline's CompositionPanelContent item, or None. Its ``compositionPanel`` takes
    the clicks of the Timeline's layer tree (components/OlNativeMenu.qml). A hidden tab or a
    squeezed panel still has it."""
    for it in items if items is not None else window_items():
        if class_name(it).startswith("CompositionPanelContent"):
            return it
    return None


def find_viewer_tools(items=None):
    """(tool buttons, options bar) of the first viewer: its ViewerToolButton items in order, and
    the ViewerActiveToolHorizontalLayout whose ``activeToolOptionsLayout`` holds the option
    controls of the tool that is active."""
    buttons, bar = [], None
    for it in items if items is not None else window_items():
        cn = class_name(it)
        if cn.startswith("ViewerToolButton"):
            buttons.append(it)
        elif bar is None and cn.startswith("ViewerActiveToolHorizontalLayout"):
            bar = it
    return buttons, bar


def named_children(root):
    """{objectName: QObject} of everything below ``root``, popups' contents included (those
    are QObject children, not visual children). The first object of a name wins."""
    out = {}
    if root is None:
        return out
    try:
        for o in [root] + root.findChildren(QObject):
            n = o.objectName()
            if n and n not in out:
                out[n] = o
    except Exception as e:
        _log_once("listing named children", e)
    return out
