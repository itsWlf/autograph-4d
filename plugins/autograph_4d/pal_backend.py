"""Palettes (plus edition): panels without a tab bar that hold buttons to create things, as the
palettes of Cinema 4D do.

One Backend per palette panel; any number of them can be open. What is in a palette is the
user's and kept in one file for every project (pal_store.py); a panel only remembers, in the
workspace, which palette it shows, whether its tab bar is shown, and whether it keeps itself as
narrow as its buttons. What a button does: pal_commands.py. The panel's place in the window
(no tab bar, docked at an edge) is worked on in qml/palette/Main.qml, which this backend asks
through the signals below.
"""
import traceback

import Autograph
from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

import pal_commands
import pal_store
from ap_log import log

POLL_MS = 500
SETTLE_MS = 800             # a restored panel has its workspace state long before this
SIZE_LABEL = {"small": "Small", "medium": "Medium", "large": "Large"}
EDGES = (("Left", "Left Edge of the Window"), ("Top", "Top Edge of the Window"), ("Right", "Right Edge of the Window"),
         ("Bottom", "Bottom Edge of the Window"))
# The lists of "Add Button" that get a menu of categories instead: (kind, that menu's heading)
EFFECT_MENUS = {"Generators": ("gen", "Add Generator"), "Modifiers": ("mod", "Add Modifier")}

_backends = []              # every palette's backend; a closed panel's stays (init.py keeps panels)


class Backend(QObject):
    """What qml/palette/Main.qml talks to."""
    changed = Signal()
    buttonsChanged = Signal()
    message = Signal(str)
    dockWanted = Signal(str)            # "Left", "Top", "Right", "Bottom"
    newPanelWanted = Signal()           # just opened from the menu: give it a place of its own
    fitWanted = Signal()                # as narrow as the buttons
    closeWanted = Signal()
    renameWanted = Signal()
    deleteWanted = Signal()             # ask first, then deletePalette()
    pickerWanted = Signal(int)          # the search list; the place new buttons go to
    listWanted = Signal("QVariantList", int)    # a further menu (the categories of the effects), for the same button

    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = pal_store.shared()
        self._pid = 0                   # the palette shown; 0 until it is known (_settle)
        self._bar = False               # the user wants the tab bar
        self._fitted = False            # the panel keeps itself as narrow as its buttons
        self._restored = False
        self._item = None               # the panel's QML item
        self._active = True
        self._version = None
        self._buttons = []
        self._has_timeline = True
        self._has_tools = True          # a Viewer with its tool buttons is in the layout
        self._tools_on = set()          # the Viewer's tools that are on (their buttons here are lit)
        self._lists = []                # the catalogue the open menu was made from
        _backends.append(self)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(SETTLE_MS)
        self._settle_timer.timeout.connect(self._settle)

    # ------------------------------------------------------------------ properties for QML

    def _set_active(self, v):
        if bool(v) != self._active:
            self._active = bool(v)
            self.changed.emit()
            if self._active:
                self._poll()
    active = Property(bool, lambda self: self._active, _set_active, notify=changed)

    def _palette(self):
        return self._store.get(self._pid) or {"id": 0, "name": "", "size": "medium", "buttons": []}

    buttons = Property("QVariantList", lambda self: self._buttons, notify=buttonsChanged)
    name = Property(str, lambda self: self._palette()["name"], notify=changed)
    size = Property(str, lambda self: self._palette()["size"], notify=changed)
    ready = Property(bool, lambda self: self._pid > 0, notify=changed)
    tabBar = Property(bool, lambda self: self._bar, notify=changed)
    hasTimeline = Property(bool, lambda self: self._has_timeline, notify=changed)
    native = Property(QObject, lambda self: pal_commands.native(), constant=True)

    def _set_fitted(self, v):
        if bool(v) != self._fitted:
            self._fitted = bool(v)
            self.changed.emit()
    fitted = Property(bool, lambda self: self._fitted, _set_fitted, notify=changed)

    # ------------------------------------------------------------------ the methods init.py calls

    def set_panel_item(self, item):
        """The panel's QML item was made (init.py)."""
        self._item = item
        self._settle_timer.start()

    def _shown(self):
        """Whether this panel is open: its item is in a window (a closed panel's is not)."""
        try:
            return self._item is not None and self._item.window() is not None
        except RuntimeError:            # deleted
            return False

    def _settle(self):
        """The panel is there and its workspace state has come if there is any: without one it
        was opened from the menu. It then shows a palette that no other open panel shows, a new
        one if need be, and QML gives it a place."""
        def run():
            if self._store.get(self._pid) is None:
                taken = {b._pid for b in _backends if b is not self and b._shown()}
                self._pid = next((p["id"] for p in self._store.all() if p["id"] not in taken), 0) or self._store.add()
            self._refresh()
            if not self._restored:
                self._restored = True
                self.newPanelWanted.emit()
        self._guard("settle", run)

    def release_handles(self):
        self._lists = []
        pal_commands.release()

    def shutdown(self):
        self._timer.stop()
        self._settle_timer.stop()
        self._item = None
        pal_commands.closing()

    def save_state(self):
        return {"palette": self._pid, "tabBar": self._bar, "fitted": self._fitted}

    def load_state(self, data):
        """Take back the workspace state. A palette that is gone by now: _settle finds another."""
        data = data if isinstance(data, dict) else {}
        self._restored = True
        self._bar = data.get("tabBar") is True
        self._fitted = data.get("fitted") is True
        pid = data.get("palette")
        if isinstance(pid, int) and self._store.get(pid) is not None:
            self._pid = pid
        self._refresh()
        if not self._pid:
            self._settle_timer.start()

    # ------------------------------------------------------------------ keeping up

    def _guard(self, what, fn, *args):
        try:
            return fn(*args)
        except Exception:
            log("palettes: %s failed:\n%s" % (what, traceback.format_exc()))
            return None

    def _poll(self):
        if self._active:
            self._guard("poll", self._poll_impl)

    def _poll_impl(self):
        project = Autograph.app.getActiveProject()
        if project is None or project.loadingSerialization or project.isClosingProject():
            return
        has, _menus = pal_commands.look()
        if has != self._has_timeline:
            self._has_timeline = has
            self._version = None
        if any(pal_commands.is_tool(b["cmd"]) for b in self._palette()["buttons"]):
            tools = pal_commands.look_tools()
            on = pal_commands.tools_on() if tools else set()
            if tools != self._has_tools or on != self._tools_on:
                self._has_tools, self._tools_on = tools, on
                self._version = None
        if self._store.version != self._version:
            if self._pid and self._store.get(self._pid) is None:    # deleted in another panel
                self._pid = 0
                self._settle_timer.start()
            self._refresh()

    def _refresh(self):
        """Show the palette as it is now."""
        self._version = self._store.version
        out = []
        for i, b in enumerate(self._palette()["buttons"]):
            if b["cmd"] == pal_store.LINE:
                out.append({"index": i, "line": True, "cmd": pal_store.LINE, "label": "", "icon": "", "tip": "", "off": False,
                            "on": False, "badge": ""})
                continue
            tool = pal_commands.is_tool(b["cmd"])
            off = (pal_commands.needs_timeline(b["cmd"]) and not self._has_timeline) or (tool and not self._has_tools)
            why = pal_commands.NO_VIEWER if tool else pal_commands.NO_TIMELINE
            preset = b["cmd"].startswith("preset:")
            out.append({"index": i, "line": False, "cmd": b["cmd"], "label": b["label"], "icon": b["icon"],
                        "tip": b["label"] + (" (preset)" if preset else "") + ("\n" + why if off else ""),
                        "off": off, "on": tool and b["cmd"][5:] in self._tools_on,
                        "badge": b["label"].strip()[:2] if preset else ""})
        if out != self._buttons:
            self._buttons = out
            self.buttonsChanged.emit()
        self.changed.emit()

    def _edited(self):
        """The store was changed from here: every open palette shows it at once."""
        for b in _backends:
            if b._pid:
                b._guard("refresh", b._poll_impl if b is not self else b._refresh)

    # ------------------------------------------------------------------ the buttons

    @Slot(int)
    def press(self, index):
        """A click on a button."""
        found = self._palette()["buttons"]
        if 0 <= index < len(found) and found[index]["cmd"] != pal_store.LINE:
            cmd = found[index]["cmd"]
            # On the next turn: some commands open a dialog and return when it is closed.
            QTimer.singleShot(0, lambda: self._run(cmd))

    def _run(self, cmd):
        try:
            text = pal_commands.run(cmd)
        except Exception:
            log("palettes: %s failed:\n%s" % (cmd, traceback.format_exc()))
            text = "That did not work; the plugin's log has the details."
        if text:
            self.message.emit(text)
        if pal_commands.is_tool(cmd):       # the button is lit at once, not at the next look
            self._guard("poll", self._poll_impl)

    @Slot(int, int)
    def moveButton(self, index, to):
        if self._store.move(self._pid, index, to):
            self._edited()

    @Slot(str, int, result=bool)
    def addCommand(self, cmd, at):
        """Add the button for a command of the catalogue in front of place `at` (-1: at the end)."""
        found = next((x for _t, items in (self._lists or pal_commands.catalogue()) for x in items if x["cmd"] == cmd and cmd), None)
        if found is None or not self._store.insert(self._pid, found, at):
            return False
        self._edited()
        return True

    @Slot(str, int, result=int)
    def addPresets(self, refs, at):
        """Presets dropped on the palette out of the Presets panel (one ref per line). Returns
        how many became buttons: output presets do not."""
        n = 0
        for ref in str(refs or "").split():
            item = self._guard("preset", pal_commands.preset_item, ref) if ref.startswith("a:") else None
            if item is not None and self._store.insert(self._pid, item, at + n if at >= 0 else -1):
                n += 1
        if n:
            self._edited()
        else:
            self.message.emit("Only layer, generator and modifier presets can be buttons.")
        return n

    @Slot(str)
    def rename(self, name):
        if self._store.rename(self._pid, name):
            self._edited()

    # ------------------------------------------------------------------ the menu

    @Slot(int, result="QVariantList")
    def menu(self, index):
        """The right-click menu; `index`: the button under the mouse, -1 for none (then new
        buttons go to the end, else behind that button)."""
        self._lists = self._guard("catalogue", pal_commands.catalogue) or []
        buttons = self._palette()["buttons"]
        out = []

        def add(i, label, icon="", sub=None, checked=False, off=False):
            out.append({"id": i, "label": label, "icon": icon, "sep": False, "sub": sub or [], "checked": checked, "off": off})

        def line(label=""):
            out.append({"id": "", "label": label, "sep": True})
        if 0 <= index < len(buttons):
            b = buttons[index]
            add("remove", "Remove Line" if b["cmd"] == pal_store.LINE else "Remove \"%s\"" % b["label"])
            line()
        line("Add Button")
        for title, items in self._lists:
            if title in EFFECT_MENUS:       # too many for one list: a menu of their categories follows
                add("cats:" + EFFECT_MENUS[title][0], title + "…")
            else:
                add("list:" + title, title, sub=[{"id": "add:" + x["cmd"], "label": x["label"], "icon": x["icon"], "sep": not x["cmd"]} for x in items])
        add("search", "Search…")
        add("line", "Divider")
        line()
        every = self._store.all()
        add("palettes", "Palette: " + self._palette()["name"],
            sub=[{"id": "show:%d" % p["id"], "label": p["name"], "checked": p["id"] == self._pid} for p in every]
            + [{"id": "", "label": "New Palette", "sep": True}]
            + [{"id": "new:" + k, "label": v[0]} for k, v in pal_store.SETS.items()] + [{"id": "duplicate", "label": "Copy of This Palette"}]
            + [{"id": "", "label": "This Palette", "sep": True}, {"id": "rename", "label": "Rename…"},
               {"id": "delete", "label": "Delete…", "off": len(every) < 2}])
        add("size", "Icon Size", sub=[{"id": "size:" + s, "label": SIZE_LABEL[s], "checked": s == self._palette()["size"]} for s in pal_store.SIZES])
        add("dock", "Move To", sub=[{"id": "dock:" + e, "label": text} for e, text in EDGES])
        add("fit", "Keep as Narrow as the Buttons", checked=self._fitted)
        add("tabBar", "Show Tab Bar", checked=self._bar)
        line()
        add("close", "Close Palette")
        return out

    @Slot(str, int)
    def action(self, arg, index):
        """Run an entry of the menu that was opened for `index`."""
        self._guard("menu " + arg, self._action, arg, index)

    def _action(self, arg, index):
        what, _, rest = arg.partition(":")
        at = index + 1 if index >= 0 else -1
        if what == "add":
            self.addCommand(rest, at)
        elif what == "cats":
            self.listWanted.emit(self._category_menu(rest), index)
        elif what == "search":
            self.pickerWanted.emit(at)
        elif what == "line":
            if self._store.insert(self._pid, {"cmd": pal_store.LINE}, at):
                self._edited()
        elif what == "remove":
            if self._store.take_out(self._pid, index):
                self._edited()
        elif what == "size":
            self._store.set_size(self._pid, rest)
            self._edited()
        elif what in ("show", "new", "duplicate"):
            self._pid = (int(rest) if what == "show" else self._store.add(rest) if what == "new"
                         else self._store.duplicate(self._pid)) or self._pid
            self._edited()
        elif what == "delete":
            self.deleteWanted.emit()
        elif what == "rename":
            self.renameWanted.emit()
        elif what == "dock":
            self.dockWanted.emit(rest)
        elif what == "fit":
            self._set_fitted(not self._fitted)
            if self._fitted:
                self.fitWanted.emit()
        elif what == "tabBar":
            self._bar = not self._bar
            self.changed.emit()
        elif what == "close":
            self.closeWanted.emit()

    def _category_menu(self, kind):
        """The menu that follows "Generators…" / "Modifiers…": Autograph's categories, each with
        its effects in the list beside it."""
        heading = next(v[1] for v in EFFECT_MENUS.values() if v[0] == kind)
        out = [{"id": "", "label": heading, "sep": True}]
        for n, (title, items) in enumerate(pal_commands.effect_groups(kind)):
            out.append({"id": "category:%d" % n, "label": title, "icon": "", "sep": False, "checked": False, "off": False,
                        "sub": [{"id": "add:" + x["cmd"], "label": x["label"], "icon": x["icon"], "sep": False} for x in items]})
        return out

    @Slot()
    def deletePalette(self):
        """Delete the palette shown, for good; the panel shows another one."""
        gone = self._pid
        self._pid = next((p["id"] for p in self._store.all() if p["id"] != gone), gone)
        self._store.remove(gone)
        self._edited()

    @Slot(str, result="QVariantList")
    def find(self, text):
        """The search list: everything whose name or list holds every word of the text."""
        words = str(text or "").lower().split()
        out = []
        for title, items in self._lists or pal_commands.catalogue():
            head = title
            for x in items:
                if not x["cmd"]:
                    head = title if x["label"] == title else "%s › %s" % (title, x["label"])
                elif all(w in (x["label"] + " " + head).lower() for w in words):
                    out.append({"cmd": x["cmd"], "label": x["label"], "icon": x["icon"], "group": head})
        return out

    # ------------------------------------------------------------------ for the test

    @Slot(result="QVariantMap")
    def debugState(self):
        return {"palette": self._pid, "name": self._palette()["name"], "tabBar": self._bar, "fitted": self._fitted,
                "shown": self._shown(), "timeline": self._has_timeline, "commands": [b["cmd"] for b in self._buttons],
                "lit": [b["cmd"] for b in self._buttons if b["on"]]}
