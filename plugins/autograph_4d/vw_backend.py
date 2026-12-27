"""The viewer layout of the plus edition: Autograph's own Viewer with its controls rearranged.

Nothing of the Viewer is rebuilt. ``qml/takeover/ViewerHost.qml`` gives the native panel two
bars of the plugin's own, moves Autograph's own controls into them (a control that is given
another visual parent keeps working: its code and the connections Autograph made to it do not
care where it is drawn), and folds the three native bars to no height. What does not fit the
bars goes into a card that opens from the bottom bar. Switched off (the "4D" button in the
tab bar), every control goes back to its place.

This backend is the Python side of one such panel, made by the hub (ap_takeover.py) like the
backends of the panels that replace a native one. It has two jobs:

- the order of items. QML can give an item another parent, which appends it to that parent's
  children, but it cannot say where among them: ``stackBefore`` is not callable from QML. So
  the bar that goes first into the Viewer's column is put there from here, and when the
  controls return to their rows the rows' old order is restored from here.
- what the layout remembers (kept by the hub with the other panels' workspace state): whether
  the tools show (the column of tool buttons and the row with the active tool's settings).

Plus edition only: init.py imports this module behind ``ap_build.PLUS``.
"""
import traceback

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtQuick import QQuickItem  # noqa: F401  registers PySide's QQuickItem converters

from ap_log import log


class Backend(QObject):
    """One native Viewer panel's layout: its remembered state and the two item-order calls."""

    toolsOpenChanged = Signal()

    def __init__(self):
        super().__init__()
        self._tools_open = True         # the tool buttons and the active tool's settings row show
        self._native = None             # the native panel's content item (kept referenced)

    # ---- for the hub

    def bind_native(self, item, _label_of):
        """The native Viewer this layout belongs to (called before the host loads anything)."""
        self._native = item

    def save_state(self):
        return {"toolsOpen": self._tools_open}

    def load_state(self, state):
        if isinstance(state, dict) and isinstance(state.get("toolsOpen"), bool):
            self._set_tools_open(state["toolsOpen"])

    def release_handles(self):
        """A project closes: this backend holds nothing of a project."""

    def shutdown(self):
        self._native = None

    # ---- for ViewerHost.qml

    def _get_tools_open(self):
        return self._tools_open

    def _set_tools_open(self, on):
        on = bool(on)
        if on != self._tools_open:
            self._tools_open = on
            self.toolsOpenChanged.emit()

    toolsOpen = Property(bool, _get_tools_open, _set_tools_open, notify=toolsOpenChanged)

    @Slot(QObject, result=bool)
    def stackFirst(self, item):
        """Make `item` the first of its parent's children (the first row of a column layout)."""
        try:
            parent = item.parentItem() if item is not None else None
            kids = parent.childItems() if parent is not None else []
            if kids and kids[0] is not item and kids[0] != item:
                item.stackBefore(kids[0])
            return bool(kids)
        except Exception:
            log("viewer layout: stackFirst failed:\n" + traceback.format_exc())
            return False

    @Slot(QObject, "QVariantList", result=bool)
    def restoreOrder(self, parent, order):
        """Put the children of `parent` back into `order` (the items it held before some were
        taken out and came back at the end). Items that are no longer children are left out.
        True when the children are in that order afterwards."""
        try:
            if parent is None:
                return False
            now = parent.childItems()
            want = [it for it in order if it is not None and any(it is n or it == n for n in now)]
            for i in range(len(want) - 2, -1, -1):
                want[i].stackBefore(want[i + 1])
            now = [n for n in parent.childItems() if any(n is it or n == it for it in want)]
            return len(now) == len(want) and all(a is b or a == b for a, b in zip(now, want))
        except Exception:
            log("viewer layout: restoreOrder failed:\n" + traceback.format_exc())
            return False
