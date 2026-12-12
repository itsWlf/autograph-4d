"""Keyboard shortcuts of the panels' own commands, kept in one table so that they can be
re-bound.

Each command has an id ("<panel>.<command>"), a label and a default key ("Alt+G", the way Qt
writes key sequences). A JSON file beside the plugin's other files can give a command another
key, or "" to switch its shortcut off:

    %LOCALAPPDATA%\\Maxon\\Autograph-autograph_4d-shortcuts.json
    {"outliner.groupUnderNull": "Ctrl+G"}

The file is read when it changes; the plugin never writes it. A panel asks `action_for` which
of its commands a key press means, and `key_of` for the text to show beside a menu entry. To
add a command: one line in COMMANDS, and the panel that owns it runs it.
"""
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

from ap_log import DATA_DIR, log

FILE = os.path.join(DATA_DIR, "Autograph-autograph_4d-shortcuts.json")

# id -> (label, default key)
COMMANDS = {
    "outliner.groupUnderNull": ("Group Under Null", "Alt+G"),
}

_MODS = (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier).value
_state = {"mtime": None, "keys": None, "combos": None}


def _combo(text):
    """(key, modifiers) of a key sequence's first chord as plain numbers, or None."""
    if not text:
        return None
    seq = QKeySequence(text, QKeySequence.PortableText)
    if seq.count() < 1:
        return None
    c = seq[0]
    key = c.key().value
    return (key, c.keyboardModifiers().value & _MODS) if key else None


def _load():
    """The bindings in use: the defaults, with what the user's file says on top. Read again
    when the file's time changes."""
    try:
        mtime = os.path.getmtime(FILE)
    except OSError:
        mtime = 0
    if _state["keys"] is not None and mtime == _state["mtime"]:
        return
    keys = {cid: default for cid, (_label, default) in COMMANDS.items()}
    if mtime:
        try:
            with open(FILE, encoding="utf-8") as f:
                data = json.load(f)
            for cid, text in (data.items() if isinstance(data, dict) else ()):
                if cid in keys and isinstance(text, str):
                    if text and _combo(text) is None:
                        log("shortcuts: %r is not a key the plugin understands (%s)" % (text, cid))
                    else:
                        keys[cid] = text
        except (OSError, ValueError) as e:
            log("shortcuts: %s could not be read: %s" % (FILE, e))
    _state.update(mtime=mtime, keys=keys, combos={cid: _combo(text) for cid, text in keys.items()})


def action_for(panel, key, modifiers):
    """The id of the command of ``panel`` ("outliner") that this key press means, or ""."""
    _load()
    pressed = (int(key), int(modifiers) & _MODS)
    for cid, combo in _state["combos"].items():
        if combo == pressed and cid.startswith(panel + "."):
            return cid
    return ""


def key_of(cid):
    """The key a command is bound to, as text ("Alt+G"), or "" when it has none."""
    _load()
    return _state["keys"].get(cid, "")


def label_of(cid):
    return COMMANDS.get(cid, ("", ""))[0]
