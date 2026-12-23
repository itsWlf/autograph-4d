"""Shared helpers of the node graph probes: log, scene, rendering one frame to a PNG."""
import os
import shutil
import tempfile
import time
import traceback

import Autograph

INV = Autograph.KeyFrame.InvalidTime
OUT = os.environ.get("AG_PROBE_OUT") or tempfile.gettempdir()
K = []  # everything made stays referenced


class Log:
    def __init__(self, name):
        self.path = os.path.join(OUT, name)
        open(self.path, "w").close()

    def __call__(self, *a):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(" ".join(str(x) for x in a) + "\n")


def safe(fn):
    try:
        return fn()
    except Exception as e:
        return "<err %s: %s>" % (type(e).__name__, str(e)[:300])


def eff(cid):
    e = Autograph.Effect(cid)
    K.append(e)
    return e


def setv(owner, name, value, dim=0):
    """Set a value Param; ``value`` may be a list (one per dimension)."""
    p = owner.param(name)
    K.append(p)
    if isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            p.setValue(v, INV, i, True)
    else:
        p.setValue(value, INV, dim, True)


def layer(comp, name, gen):
    l = Autograph.Layer2D()
    K.append(l)
    comp.addLayer(l, True)
    l.setDisplayName(name)
    if gen is not None:
        l.param("source").setGeneratorEffect(gen, 0, True)
    return l


def choices(p):
    m = p.getMenu()
    K.append(m)
    return [getattr(e, "entryID", "-") for e in m.getEntries()]


def dump_params(w, owner, depth=0, limit=3):
    for p in owner.getParams():
        K.append(p)
        kind = type(p).__name__
        val = safe(lambda: p.getValues(0.0)) if hasattr(p, "getValues") else ""
        extra = safe(lambda: choices(p)) if kind == "ChoiceParam" else ""
        w("  " * depth + "- %s [%s] %s = %s %s" % (p.getUniqueName(), p.getDisplayName(), kind, val, extra))
        if depth < limit:
            dump_params(w, p, depth + 1, limit)


def render(comp, path, t=0.0):
    """One frame to ``path`` through the render manager, as Autograph's own MCP server does."""
    proj = Autograph.app.getActiveProject()
    rm = proj.getRenderManager()
    if os.path.exists(path):
        os.remove(path)
    r, inst, f = rm.createRenderForComposition(comp)
    K.extend([rm, r, inst, f])
    fps = comp.framerate or 25.0
    fr = int(round(t * fps))
    inst.frameRangeOverrideEnabled = True
    a, b = Autograph.Timecode(fr / fps, fps), Autograph.Timecode((fr + 1) / fps, fps)
    K.extend([a, b])
    inst.frameRangeOverride = [a, b]
    f.filePathOverride = path
    f.fileFormat = "png"
    f.audioEnabled = False
    f.overwriteFile = True
    rm.insertRender(r)
    try:
        rm.startRenders(True)
    finally:
        rm.removeRender(r)
    d = os.path.dirname(path)
    return sorted(x for x in os.listdir(d) if x.startswith(os.path.splitext(os.path.basename(path))[0]))


def grid(path, n=5):
    """Colours of an n x n grid of points of a picture, to compare without eyes."""
    from PySide6.QtGui import QImage
    im = QImage(path)
    if im.isNull():
        return "no image"
    out = []
    for j in range(n):
        for i in range(n):
            c = im.pixelColor(int((i + .5) * im.width() / n), int((j + .5) * im.height() / n))
            out.append("%02x%02x%02x%02x" % (c.red(), c.green(), c.blue(), c.alpha()))
    return "%dx%d " % (im.width(), im.height()) + " ".join(out)


def diff(a, b, crop=True):
    """(mean, max) difference per channel in 0..255 between two pictures; ``crop`` leaves out
    the Viewer's own bars."""
    from PySide6.QtGui import QImage
    x = QImage(a).convertToFormat(QImage.Format_RGBA8888)
    y = QImage(b).convertToFormat(QImage.Format_RGBA8888)
    if crop and not x.isNull() and not y.isNull():
        x, y = (i.copy(62, 100, i.width() - 62, i.height() - 160) for i in (x, y))
    if x.isNull() or y.isNull() or x.size() != y.size():
        return "not comparable %s %s" % (x.size(), y.size())
    p, q = bytes(x.constBits()), bytes(y.constBits())
    step = 7  # every 7th byte walks through all channels
    d = [abs(p[i] - q[i]) for i in range(0, len(p), step)]
    return round(sum(d) / len(d), 3), max(d)


def cold():
    """Make Autograph render everything anew: what it has cached can hide that a picture is wrong.
    Never with the user's own cache."""
    own = os.environ.get("AG_TEST_CACHE")
    now = Autograph.app.getCacheSettings()
    if own and all(os.path.normcase(now[k]).startswith(os.path.normcase(own)) for k in ("mainCacheDir", "mediaCacheDir")):
        Autograph.app.clearCaches()
    else:
        raise RuntimeError("not the test's own cache: %s" % now)


def result(w, fails):
    """The last line of a test; a step that broke off counts as a failure."""
    with open(w.path, encoding="utf-8") as f:
        broken = f.read().count("Traceback (most recent")
    w("FAILED: %s%s" % (fails, ", %d steps broke off" % broken if broken else "") if fails or broken else "ALL OK")


def later(ms, fn):
    """Call ``fn`` after that many milliseconds. Not with QTimer.singleShot(ms, fn): below two seconds
    that is a precise timer, which Windows runs in a thread of its own, and with many events waiting
    that thread kept the main one from ever getting at its queue (Autograph froze for good)."""
    from PySide6.QtCore import Qt, QTimer
    t = QTimer()
    K.append(t)
    t.setSingleShot(True)
    t.setTimerType(Qt.CoarseTimer)
    t.timeout.connect(fn)
    t.start(max(20, int(ms)))       # (below 20 ms every timer is of that kind)


def finish(w):
    """Close without a save prompt, then quit."""
    from PySide6.QtCore import QCoreApplication
    safe(lambda: Autograph.app.getActiveProject().close(False))
    w("DONE")
    later(500, QCoreApplication.quit)


BEFORE = []     # functions that sequence() calls before every step


def sequence(w, steps, gap=700):
    """Run functions one after another on the event loop; a number is a pause in ms. A function with
    ``yield`` in it lets the event loop run there: a long row of edits without that fills Qt's queue of
    events."""
    steps = list(steps)

    def go():
        if not steps:
            return finish(w)
        s = steps.pop(0)
        if isinstance(s, (int, float)):
            return later(s, go)
        w("--- " + getattr(s, "__name__", "step"))
        try:
            for hook in BEFORE:
                hook()
            part = s()
            if hasattr(part, "__next__"):       # it has begun: go on with it, until it ends
                def go_on():
                    if next(part, "end") != "end":
                        steps.insert(0, go_on)
                go_on.__name__ = getattr(s, "__name__", "step") + ", on"
                steps.insert(0, go_on)
        except Exception:
            w(traceback.format_exc())
            if getattr(s, "__name__", "").startswith(("build", "split", "dup", "to_front")):
                steps[:] = []      # nothing after it would mean anything
        later(gap, go)
    later(4000, go)


def show(comp, t=0.0):
    """Put a composition in the Viewer and the Timeline."""
    proj = Autograph.app.getActiveProject()
    v, tl = proj.getLastFocusedViewerPanel(), proj.getLastFocusedTimelinePanel()
    K.extend([v, tl])
    tl.activeComposition = comp
    tl.setSelectedRows([])
    tl.currentTime = tl.secondsToTimecode(t)
    v.mainSource = comp
    return v


def shot(path):
    proj = Autograph.app.getActiveProject()
    v = proj.getLastFocusedViewerPanel()
    c = proj.screenCapturePanel(v)
    K.extend([v, c])
    c.waitUntilCaptured(10.0)
    if c.getStatus() != Autograph.ScreenCaptureResult.Status.Success:
        return "capture failed: " + c.getErrorString()
    c.writeToFile(path)
    return "ok"
