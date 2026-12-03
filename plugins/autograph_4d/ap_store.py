"""What a panel keeps in Autograph's workspace and project files, packed so that it survives.

Autograph asks a panel for a dict of plain values (saveInWorkspace, saveInProject), writes it
into the workspace or the project file, and hands it back later (loadFromWorkspace,
loadFromProject). In Autograph 2027.0 every text VALUE in such a dict is lost on the way: it
comes back as random bytes of the same length. Worse, when those bytes happen to be no valid
text, Autograph ends on the spot; that is what happened when a workspace was chosen in the
title bar while the layout held a panel that had saved a text. Numbers, true / false, lists,
dicts and the keys of dicts do come back as they were (numbers were tried up to 2**53).

So the panels never hand a text to Autograph. pack() writes a panel's state as JSON,
compresses it, and stores the bytes as a list of whole numbers; unpack() turns that back into
the state. Two more things are taken care of on the way back:

- Autograph hands a panel's PROJECT data to loadFromWorkspace as well (right before
  loadFromProject, when a project is opened). Packed data says which of the two it is, and
  unpack() returns None for the other kind.
- Data written before this module existed is a plain dict whose texts are lost already.
  old_numbers() rescues the numbers and switches of such a dict (divider positions, sections
  shown or hidden); project data of that time was all names, so it is not used.
"""
import json
import zlib

from ap_log import log

FORMAT = 1                  # stored as "ag4d"; raise it if the packing ever changes
WORKSPACE, PROJECT = 1, 2   # stored as "kind"
BYTES_PER_NUMBER = 6        # 48 bits a number: exact in JSON, whose numbers hold 53 bits


def pack(kind, state):
    """The dict to return to Autograph for ``state`` (a dict of plain values, texts allowed):
    {"ag4d": FORMAT, "kind": kind, "size": <bytes>, "data": [<numbers>]}."""
    raw = zlib.compress(json.dumps(state, separators=(",", ":")).encode("utf-8"))
    numbers = [int.from_bytes(raw[i:i + BYTES_PER_NUMBER], "big") for i in range(0, len(raw), BYTES_PER_NUMBER)]
    return {"ag4d": FORMAT, "kind": kind, "size": len(raw), "data": numbers}


def unpack(kind, data):
    """The state that pack(kind, ...) was given, from what Autograph hands back. None when
    ``data`` is something else: nothing at all, data of the other kind, data of an earlier
    version (see old_numbers), or packed data that cannot be read (logged)."""
    if not isinstance(data, dict) or "ag4d" not in data or data.get("kind") != kind:
        return None
    try:
        if data["ag4d"] != FORMAT:
            raise ValueError("unknown format %r" % (data["ag4d"],))
        size = int(data["size"])
        raw = bytearray()
        for number in data["data"]:
            # every number holds BYTES_PER_NUMBER bytes, the last one what is left
            raw += int(number).to_bytes(min(BYTES_PER_NUMBER, size - len(raw)), "big")
        state = json.loads(zlib.decompress(bytes(raw)).decode("utf-8"))
        if not isinstance(state, dict):
            raise ValueError("not a dict")
        return state
    except Exception as e:
        log("saved panel data could not be read (%s: %s); the panel starts without it" % (type(e).__name__, e))
        return None


def old_numbers(data, like):
    """For workspace data written before the packing: the numbers and switches of ``data``
    whose keys the panel still saves (``like`` is what its backend would save now). None when
    ``data`` is packed, or holds none of them (project data handed to the wrong function)."""
    if not isinstance(data, dict) or "ag4d" in data:
        return None
    kept = {k: v for k, v in data.items() if k in like and isinstance(v, (bool, int, float))}
    return kept or None
