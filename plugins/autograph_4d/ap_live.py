"""Which panels of the plugin are open: a registry so that one panel can reach another.

The Presets panel acts on what is selected elsewhere (the Render Queue's entries, the Sources
panel's compositions, the Attributes panel's values), and the Outliner saves layer presets.
init.py registers every backend it makes for a panel (`register(kind, backend)`); `get(kind)`
gives the one to talk to: the one shown on screen when there are several. Engines that a
panel makes for itself (an Attributes backend that never polls) are not registered.
"""

_panels = {}     # kind -> [backend, ...]


def register(kind, backend):
    """A panel of this kind was made ("attributes", "outliner", "render queue", "sources",
    "presets", "tool panel")."""
    _panels.setdefault(kind, []).append(backend)


def all_of(kind):
    """Every backend of a kind, the one made first first."""
    return list(_panels.get(kind, []))


def get(kind):
    """The backend of a kind to talk to: one that is shown (its ``_active``), else the one made
    last, else None."""
    found = _panels.get(kind) or []
    for b in reversed(found):
        if getattr(b, "_active", False):
            return b
    return found[-1] if found else None
