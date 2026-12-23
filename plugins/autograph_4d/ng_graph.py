"""What a graph is made of in Autograph, and how it is stored.

A graph IS a composition, so Autograph renders, saves and undoes it like any other. Every node is
one Layer2D of that composition (ng_nodes.py says what the kinds mean); all are hidden except the
Graph Out that is chosen, or the nodes that are soloed. A wire is a Layer Image generator
(ng_wires.py). What Autograph has no place for (which layer is what kind of node, where it sits in
the panel, its colour) is a JSON text in a Param on a "Node Graph" tab of the composition. A node
folder is a composition of its own with its own such entry (ng_folder.py).

Objects of Autograph are not kept between calls, because they go stale after structural changes:
layers are looked up again by their unique name, which is the node's id.
"""
import json
import math
import os

import Autograph

INV = Autograph.KeyFrame.InvalidTime
IMAGE = Autograph.Application.EffectType.Image
LAYER_IMAGE = "Autograph.GetLayerImageGenerator"
VERSION = 3             # of the data; load() brings older data up to date

LANE, STEP = 220, 110   # the spacing of the automatic layout: between layers, and down the graph

STILLS = (".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".tga", ".dpx", ".bmp", ".hdr", ".webp", ".psd", ".svg")

# Autograph crashes when an object it still uses is collected, so everything made is kept until
# the project closes.
_keep = []


def keep(obj):
    _keep.append(obj)
    return obj


def release():
    """The project is closing: none of its objects may be used any more."""
    del _keep[:]
    _plain.clear()


class GraphError(Exception):
    """Something the user asked for is not possible; the text is shown to them."""


class undo_step:
    """Everything inside is one undo step, or nothing at all: when an error leaves the block, what
    was done is taken back. Autograph cannot nest undo macros, so an inner one does nothing.

    ``comp``: the graph that is worked on. Its data is first set to what it is already, because a
    macro without a command is no undo step, and taking it back would take back the user's last
    action. A block without a graph sets ``reverts`` itself once it has changed something."""
    _open = False

    def __init__(self, project, text, comp=None):
        self.project, self.text, self.comp = project, text, comp
        self.mine = self.reverts = False

    def __enter__(self):
        if not undo_step._open:
            p = data_param(self.comp) if self.comp is not None else None
            self.project.beginUndoMacro(self.text)
            undo_step._open = self.mine = True
            if p is not None:
                try:
                    p.setValue(p.getValues(0.0)[0], INV, 0, True)
                except Exception:
                    # __exit__ is not called for an error in here: the macro would stay open, and
                    # every later step would take itself for an inner one.
                    undo_step._open = self.mine = False
                    self.project.endUndoMacro()
                    raise
                self.reverts = True
        return self

    def __exit__(self, error, *_):
        if self.mine:
            undo_step._open = False
            self.project.endUndoMacro()
            if error is not None and self.reverts:
                self.project.undo()


# ------------------------------------------------------------------ small readers

def value(owner, name, default=None, t=0.0):
    p = owner.param(name)
    if p is None or not hasattr(p, "getValues"):
        return default
    v = p.getValues(t)
    return v[0] if len(v) == 1 else list(v)


def put(owner, name, v, undo=True):
    owner.param(name).setValue(v, INV, 0, undo)


def is_animated(p):
    """Keyframes, a generator, a link or a modifier: more than one plain value."""
    if p.getGeneratorEffect(0) is not None or p.getModifiersList(0).getNumModifiers() > 0:
        return True
    return p.getCurve(0).getKeyFrameCount() > 0


def is_comp(effect):
    return isinstance(effect, Autograph.Composition)


def compositions(project):
    """[(item, composition)] of the project."""
    pairs = ((i, i.getMainEffectInstance()) for i in project.getAllProjectItems())
    return [(i, e) for i, e in pairs if is_comp(e)]


def source_of(layer):
    """The generator of a 2D layer, or None (3D layers, cameras and empty layers have none)."""
    p = layer.param("source")
    if p is None or p.dataType != IMAGE:
        return None
    return p.getGeneratorEffect(0)


def source_item(layer):
    """The project item a layer shows (a composition, footage), or None."""
    g = source_of(layer)
    return g.getProjectItem() if g is not None else None


def uses(comp, wanted, seen=None):
    """Whether ``comp`` shows the composition item named ``wanted``, directly or deeper."""
    seen = set() if seen is None else seen
    for l in comp.getLayers():
        item = source_item(l)
        if item is None or item.getUniqueName() in seen:
            continue
        if item.getUniqueName() == wanted:
            return True
        seen.add(item.getUniqueName())
        e = item.getMainEffectInstance()
        if is_comp(e) and uses(e, wanted, seen):
            return True
    return False


# ------------------------------------------------------------------ the graph's own data

# {composition: number of its tabs} of those whose tabs hold nothing of this plug-in. What it adds
# comes on a tab of its own, so they are not searched again at every look.
_plain = {}
_MARK = '{"v":'         # what the data begins with


def first_params(effect, kind):
    """The Params of class ``kind`` that stand first on a tab, from the last tab to the first. The
    tabs' names are not looked at: they can be changed, and reading them takes Autograph long."""
    lists = (form.getParamList() for form in reversed(effect.getForms()))
    return [params[0] for params in lists if params and type(params[0]).__name__ == kind]


def data_param(comp):
    """The Param that holds the graph's data, told by what is in it; None when there is none."""
    tabs = len(comp.getForms())
    if _plain.get(comp) == tabs:
        return None
    texts = first_params(comp, "StringParamBase")
    if not texts:
        _plain[comp] = tabs
    return next((p for p in texts if p.getValues(0.0)[0].startswith(_MARK)), None)


def is_graph(comp):
    return data_param(comp) is not None


def _sound(e):
    """Whether a node's entry can be used. Everything that reads a graph takes an entry's kind
    and place for granted, so what the text does not give (it can be typed into in the
    Inspector) is settled here: a place that is no number becomes 0; an entry without a kind
    is none (its layer is then a layer made in the Timeline, which Graph.heal() takes in again)."""
    if not isinstance(e, dict) or not isinstance(e.get("k"), str):
        return False
    for axis in ("x", "y"):
        v = e.get(axis)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            e[axis] = 0
    return True


def load(comp):
    """The graph's data, or None when ``comp`` is no graph, or one that a newer version made, or
    its text is damaged (the user can type into it in the Inspector). Node entries that are
    damaged are left out or put right (_sound), so that one of them does not cost the graph."""
    p = data_param(comp)
    try:
        d = json.loads(p.getValues(0.0)[0]) if p is not None else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or not isinstance(d.get("v"), int) or not isinstance(d.get("nodes"), dict):
        return None
    if d["v"] > VERSION:
        return None
    for uid in [u for u, e in d["nodes"].items() if not _sound(e)]:
        del d["nodes"][uid]
    if d["v"] == 1:             # from left to right
        for e in d["nodes"].values():
            e["x"], e["y"] = round(-e["y"] * 190 / 110), round(e["x"] * 80 / 190)
    if d["v"] < 3:              # smaller nodes
        for e in d["nodes"].values():
            e["x"], e["y"] = round(e["x"] * LANE / 190), round(e["y"] * STEP / 80)
        d["v"], d["v2"] = VERSION, 1        # ng_nodes.Graph does the rest
    return d


def store(comp, data, undo=True):
    p = data_param(comp)
    if p is None:
        form = keep(comp.createAndAppendForm(-1, undo))
        form.setDisplayName("Node Graph")
        p = keep(form.createAndAddParam("TextFieldParam", "Graph data", undo))
    p.setValue(json.dumps(data, separators=(",", ":")), INV, 0, undo)


def graphs(project):
    """[(item, composition, data)] of every node graph, the insides of folders included."""
    loaded = ((i, c, load(c)) for i, c in compositions(project))
    return [x for x in loaded if x[2] is not None]


def graph_names(project):
    """(unique names of the node graphs, the display names that only node graphs have)."""
    names, shown, others = set(), set(), set()
    for item, comp in compositions(project):
        if is_graph(comp):
            names.add(item.getUniqueName())
            shown.add(item.getDisplayName())
        else:
            others.add(item.getDisplayName())
    return names, shown - others


# ------------------------------------------------------------------ effects

def make_effect(class_id):
    # The Text generator is a class of its own; its id gives an empty effect (Maxon's API guide).
    if class_id == "Autograph.TextGenerator":
        return keep(Autograph.TextGenerator())
    return keep(Autograph.Effect(class_id))


_labels = {}        # class id -> the name Autograph shows for it


def class_label(class_id):
    """What Autograph calls an effect; an effect in the project may have been renamed."""
    if class_id not in _labels:
        _labels[class_id] = make_effect(class_id).getDisplayName()
    return _labels[class_id]


# ------------------------------------------------------------------ project items

def copy_format(a, b):
    """Give the composition ``b`` the format, frame rate and length of ``a``."""
    b.setFormat(*a.getFormat())
    b.framerate = a.framerate
    b.param("duration").setValue(a.duration, INV, 0, False)


def file_kind(path):
    return "still" if os.path.splitext(path)[1].lower() in STILLS and "#" not in path else "video"


class _Rename(Autograph.UndoCommand):
    """Autograph's own setDisplayName() is no undo step."""

    def __init__(self, what, name):
        super().__init__()
        self.what, self.old, self.new = what, what.getDisplayName(), name

    def doUndo(self):
        self.what.setDisplayName(self.old)

    def doRedo(self):
        self.what.setDisplayName(self.new)


def rename(project, what, name):
    """Give a layer or a project item another name, as an undo step or a part of one."""
    if what.getDisplayName() != name:
        project.pushUndoCommand(keep(_Rename(what, name)))


def free_name(name, taken):
    """``name``, with a number behind it when it is among ``taken``."""
    n, new = 1, name
    while new in taken:
        n += 1
        new = "%s %d" % (name, n)
    return new


def has_picture(item):
    """Whether a project item can be a source: a composition, or footage with a picture."""
    return is_comp(item.getMainEffectInstance()) or (isinstance(item, Autograph.AVProjectItem) and item.hasVideo())


def import_file(project, path):
    """The project item that reads a file, imported when there is none yet; None when the file is no
    picture."""
    norm = os.path.normcase(os.path.normpath(path))
    for i in project.getAllProjectItems():
        if i.getFilePath() and os.path.normcase(os.path.normpath(i.getFilePath())) == norm:
            return i
    e = project.importFootage(path, False, None, True) if os.path.isfile(path) else None
    item = e.getProjectItem() if e is not None else None
    if item is None:
        return None
    if not has_picture(item):
        project.removeItem(item, True)
        return None
    keep(item).setDisplayName(os.path.basename(path))      # it is called "Footage" otherwise
    return item
