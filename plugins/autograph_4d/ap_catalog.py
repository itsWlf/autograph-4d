"""Catalog of generator / modifier classes per data type, with their UI names.

The API hands out class IDs only; the UI name needs a constructed instance, and constructing
all ~200 image modifiers takes several seconds. So names are resolved a few per event-loop
turn and cached on disk per Autograph version.
"""
import json
import os

import Autograph
from PySide6.QtCore import QFile, QObject, QTimer, Signal

import ap_icons
from ap_log import DATA_DIR, log

_CACHE_FILE = os.path.join(DATA_DIR, "Autograph-autograph_4d-catalog.json")
_ICON_ROOT = ":/com/leftangle/AppLib/Icons/"
_ICON_URL = "image://plugin-res/com.leftangle.AppLib/Icons/"
_CHUNK = 6


def make_effect(class_id):
    """Construct an Effect from a class ID; returns None when the factory refuses."""
    try:
        return Autograph.Effect(class_id)
    except Exception:
        return None


def effect_icon(kind, name, dtype=""):
    """Icon url of a generator ("gen") or modifier ("mod") by UI name: Autograph's own choice
    when its plug-in list could be read (ap_icons), else a guess from the icon file names."""
    url = ap_icons.lookup(kind, name, dtype)
    if url:
        return url
    folder = "Generators" if kind == "gen" else "Modifiers"
    for cand in (name.replace(" ", "_"), name, name.replace(" ", "_").replace("-", "_")):
        if QFile.exists("%s%s/%s.svg" % (_ICON_ROOT, folder, cand)):
            return "%s%s/%s" % (_ICON_URL, folder, cand)
    return ""


class Catalog(QObject):
    """Generator / modifier class IDs per data type and their UI names, resolved a few per
    event-loop turn; ``changed(key)`` says that a list gained names."""
    changed = Signal(str)  # key "<kind>:<EffectType name>"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._names = {}     # class id -> display name ('' = cannot be constructed)
        self._lists = {}     # key -> [class ids]
        self._pending = []   # [(key, class id)]
        self._dirty = False
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._work)
        self._load()

    def _load(self):
        """Read the names found in an earlier session. The cache is only good for the Autograph
        version that wrote it."""
        try:
            with open(_CACHE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == Autograph.VERSION_STRING:
                self._names = dict(data.get("names", {}))
        except (OSError, ValueError):
            pass

    def _save(self):
        """Write the names to the cache file; a failure only costs time in the next session."""
        try:
            with open(_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump({"version": Autograph.VERSION_STRING, "names": self._names}, f)
        except OSError:
            pass

    def _ids(self, kind, et_name):
        """The class IDs Autograph offers for one kind ("gen" or "mod") and one data type, as
        (cache key, list). Asked once per key; IDs whose display name is not known yet are
        queued for _work, which finds a few of them per turn of the event loop."""
        key = "%s:%s" % (kind, et_name)
        if key not in self._lists:
            try:
                et = getattr(Autograph.Application.EffectType, et_name)
                getter = Autograph.app.getGeneratorsClassID if kind == "gen" else Autograph.app.getModifiersClassID
                self._lists[key] = list(getter(et))
            except Exception as e:
                log("catalog %s failed: %s" % (key, e))
                self._lists[key] = []
            missing = [(key, cid) for cid in self._lists[key] if cid not in self._names]
            if missing:
                self._pending.extend(missing)
                self._timer.start()
        return key, self._lists[key]

    def entries(self, kind, et_name):
        """Returns (entries, loading). Entries whose name is not resolved yet are left out."""
        key, ids = self._ids(kind, et_name)
        out = []
        loading = False
        for cid in ids:
            name = self._names.get(cid)
            if name is None:
                loading = True
            elif name:
                out.append({"id": cid, "name": name, "icon": effect_icon(kind, name, et_name)})
        out.sort(key=lambda e: e["name"].lower())
        return out, loading

    def ids_named(self, name):
        """Class IDs whose UI name is ``name``, among the ones resolved so far."""
        return [cid for cid, n in self._names.items() if n and n == name]

    def make_like(self, kind, name, et_name, arity, hints=()):
        """A new effect with this UI name, data type and arity, or None. ``hints`` are class
        IDs to try first: since Autograph 2027.1 an instance tells its own (Effect.getClassID),
        which is then the first of them. Before that the class is found by name: among the
        names resolved so far, else by constructing the classes of that data type until one
        fits (slow once; what it learns stays in the name cache)."""
        def fits(cid, renamed=False):
            """The effect of class cid when it is the wanted one (same name, data type and
            arity), else None. ``renamed``: the class is known to be the right one, so an
            instance the user gave a name of its own counts too, and the new one gets that
            name."""
            eff = make_effect(cid)
            try:
                if eff is None or eff.dataType.name != et_name or int(eff.dataTypeArity) != int(arity):
                    return None
                if eff.getDisplayName() == name:
                    return eff
                if renamed and name:
                    eff.setDisplayName(name)
                    return eff
            except Exception:
                pass
            return None

        tried = set()
        hints = list(hints)
        for cid in hints + self.ids_named(name):
            if cid not in tried:
                tried.add(cid)
                # the first hint is the instance's own class ID where Autograph tells it (2027.1)
                eff = fits(cid, renamed=bool(hints) and cid == hints[0])
                if eff is not None:
                    return eff
        _key, ids = self._ids(kind, et_name)
        for cid in ids:
            if cid in tried:
                continue
            known = self._names.get(cid)
            if known is None:
                eff = make_effect(cid)
                try:
                    known = eff.getDisplayName() if eff is not None else ""
                except Exception:
                    known = ""
                self._names[cid] = known
                self._dirty = True
            if known == name:
                eff = fits(cid)
                if eff is not None:
                    return eff
        return None

    def stop(self):
        """Stop looking names up (Autograph is quitting)."""
        self._timer.stop()
        self._pending = []

    def _work(self):
        """One slice of the queue: construct a few effects to read their display names, then say
        which lists changed. Done in slices on a zero timer because constructing some two
        hundred effects in one go freezes the interface for a moment."""
        touched = set()
        for _ in range(_CHUNK):
            if not self._pending:
                break
            key, cid = self._pending.pop(0)
            if cid not in self._names:
                eff = make_effect(cid)
                try:
                    self._names[cid] = eff.getDisplayName() if eff is not None else ""
                except Exception:
                    self._names[cid] = ""
                self._dirty = True
            touched.add(key)
        if not self._pending:
            self._timer.stop()
            if self._dirty:
                self._dirty = False
                self._save()
        for key in touched:
            self.changed.emit(key)
