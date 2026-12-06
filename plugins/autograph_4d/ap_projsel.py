"""Reads what is selected in Autograph's Project panel.

The Python API has no call for this. The Project panel's tree view (QML) owns a
QItemSelectionModel whose model has a ``name`` role holding each item's display name, so the
selection is read from there and mapped back to ProjectItems by walking display names from the
project's root item. This leans on undocumented internals: every step is guarded, and when
anything is missing the reader simply reports "nothing selected".
"""
import time

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

from ap_log import log

try:
    from shiboken6 import isValid as _is_valid
except Exception:  # pragma: no cover
    def _is_valid(obj):
        return obj is not None

_RETRY_SECONDS = 3.0
MAX_DEPTH = 32              # folder levels read per path


class ProjectSelection:
    """Reads the Project panel's selection as display-name paths; finds the panel's selection
    models on first use, and again after they are gone."""

    def __init__(self):
        self._models = []       # [(QItemSelectionModel, name role)]
        self._keep = []         # the selection models, kept referenced
        self._next_search = 0.0
        self._warned = False

    def release(self):
        """Forget the Project panel's objects (the project is closing)."""
        self._models = []
        self._keep = []
        self._next_search = 0.0

    def _search(self):
        """Find the Project panel in the window and collect its selection models. The wrappers
        of every item walked through are kept until the walk is over: one that is collected
        while its children are being listed crashes Autograph."""
        self._models = []
        keep = []
        try:
            for win in QGuiApplication.topLevelWindows():
                root = win.property("contentItem")
                if root is None:
                    continue
                stack = [root]
                while stack:
                    it = stack.pop()
                    keep.append(it)
                    if it.metaObject().className().startswith("ProjectPanelContent"):
                        self._collect(it, keep)
                        continue
                    stack.extend(it.childItems())
        except Exception as e:
            if not self._warned:
                self._warned = True
                log("project selection: search failed: %s" % e)
        # Only the selection models need to stay referenced.
        self._keep = [sm for sm, _ in self._models]

    def _collect(self, panel_item, keep):
        """Below the Project panel's item: every view with a selectionModel (the tree and the
        grid have one each), together with the model role that holds an item's name."""
        stack = [panel_item]
        while stack:
            it = stack.pop()
            keep.append(it)
            try:
                stack.extend(it.childItems())
                mo = it.metaObject()
                if mo.indexOfProperty("selectionModel") < 0:
                    continue
                sm = it.property("selectionModel")
            except Exception:
                continue
            if not isinstance(sm, QItemSelectionModel) or any(sm is known for known, _ in self._models):
                continue
            model = sm.model()
            if model is None:
                continue
            role = None
            for key, name in model.roleNames().items():
                if bytes(name) == b"name":
                    role = int(key)
            if role is not None:
                self._models.append((sm, role))

    def paths(self):
        """Display-name paths (tuples, root first) of the selected project items."""
        now = time.monotonic()
        self._models = [(sm, role) for sm, role in self._models if _is_valid(sm)]
        if not self._models:
            if now < self._next_search:
                return []
            self._next_search = now + _RETRY_SECONDS
            self._search()
        out = []
        for sm, role in self._models:
            try:
                model = sm.model()
                if model is None:
                    continue
                for idx in sm.selectedIndexes():
                    if idx.column() != 0:
                        continue
                    path = []
                    cur = idx
                    guard = 0
                    while cur.isValid() and guard < MAX_DEPTH:
                        path.append(str(model.data(cur, role) or ""))
                        cur = cur.parent()
                        guard += 1
                    path = tuple(reversed(path))
                    if path and path not in out:
                        out.append(path)
            except RuntimeError:
                self._models = []
                return []
            except Exception as e:
                if not self._warned:
                    self._warned = True
                    log("project selection: read failed: %s" % e)
        return out


def resolve_item(project, path):
    """ProjectItem for a display-name path, or None."""
    try:
        cur = project.getRootItem()
        for name in path:
            nxt = None
            for child in cur.getChildren():
                if child.getDisplayName() == name:
                    nxt = child
                    break
            if nxt is None:
                return None
            cur = nxt
        return cur
    except Exception:
        return None
