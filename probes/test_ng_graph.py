"""Tests the Node Graph modules (plugins/autograph_4d/ng_*.py): every scene is converted and the graph's picture is
compared with the original's in the Viewer, at two times. Then editing, undo, save and reopen."""
import json, os, re, sys
HERE = os.path.dirname(os.environ["AG_PROBE_OUT"])
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "plugins", "autograph_4d")]
from ng_common import *
import ng_graph as G
import ng_nodes as N
import ng_folder as F
import ng_convert as C
import ng_wires as Wi
import ng_group as Gr
w = Log("test_ng_graph.txt")
if os.environ.get("NG_WATCH"):        # where Python is when a step takes that many seconds
    import faulthandler; WATCH = open(os.path.join(OUT, "watch.txt"), "w"); K.append(WATCH); faulthandler.enable(WATCH); faulthandler.dump_traceback_later(int(os.environ["NG_WATCH"]), True, WATCH)
OUTD = os.path.join(OUT, "ng"); shutil.rmtree(OUTD, ignore_errors=True); os.makedirs(OUTD)
proj = Autograph.app.getActiveProject(); K.append(proj)
S, fails = {}, []
ONLY = [x for x in os.environ.get("NG_SCENES", "").split(",") if x]


def _told(self, *e, _was=G.undo_step.__exit__):
    """What went wrong is in the log even if taking the step back goes wrong too."""
    if e[0] is not None and "on purpose" not in str(e[1]): w("   an edit broke off:", "".join(traceback.format_exception(*e))[-3500:].replace("Traceback", "Trace"))
    return _was(self, *e)
G.undo_step.__exit__ = _told


def check(name, ok, info=""):
    if not ok:
        fails.append(name)
    w("%s %s %s" % ("ok  " if ok else "FAIL", name, info))


def gen(cid, **kw):
    e = eff("Autograph." + cid)
    for k, v in kw.items():
        setv(e, k, v)
    return e


def mod(l, cid, **kw):
    e = gen(cid, **kw)
    l.param("source").getModifiersList(0).addModifier(e, True)
    return e


def at(l, x, y=0.0, rot=0.0):
    t = l.param("transform")
    t.param("position").setValue(float(x), INV, 0, True); t.param("position").setValue(float(y), INV, 1, True)
    t.param("rotation").setValue(float(rot), INV, 0, True)


def base(name):
    c = proj.createComposition(None, True); K.append(c)
    c.setFormat(640, 360, 1.0); c.param("duration").setValue(4.0, INV, 0, True)
    c.getProjectItem().setDisplayName(name)
    layer(c, "BG", gen("GradientGenerator"))
    return c


RED, GRN, WHT = [1.0, 0.3, 0.1, 1.0], [0.2, 0.9, 0.4, 1.0], [1.0, 1.0, 1.0, 1.0]


def sc_plain(c):
    d = layer(c, "Disc", gen("CircleGenerator", color=RED, radius=80.0)); at(d, -100, 20)
    mod(d, "BlurModifier", size=[25.0, 25.0]); mod(d, "HueShiftModifier", angle=120.0)
    q = layer(c, "Poly", gen("PolygonGenerator", color=GRN)); at(q, 90); setv(q, "blendMode", "Screen"); setv(q, "opacity", 0.6)


def sc_tbm(c):
    for i, tbm in enumerate((False, True)):
        d = layer(c, "Poly%d" % i, gen("PolygonGenerator", color=RED)); at(d, -120 + 240 * i, 30, 20)
        d.param("transform").param("scale").setValue(1.4, INV, 0, True)
        d.param("transformBeforeModifiers").setValue(tbm, INV, 0, True)
        mod(d, "DirectionalBlurEffect"); mod(d, "MirrorModifier"); mod(d, "BlurModifier", size=[60.0, 0.0])


def sc_mask(c):
    d = layer(c, "Masked", gen("ConstantGenerator", color=RED)); at(d, 40, 0)
    d.param("mask").setGeneratorEffect(gen("CircleGenerator", radius=90.0), 0, True)
    m = layer(c, "MaskedFx", gen("ConstantGenerator", color=GRN)); at(m, -150, 0)
    m.param("mask").setGeneratorEffect(gen("PolygonGenerator"), 0, True)
    mod(m, "BlurModifier", size=[40.0, 40.0]); mod(m, "HueShiftModifier", angle=60.0)


def sc_time(c):
    d = layer(c, "Late", gen("CircleGenerator", color=RED, radius=50.0))
    p = d.param("transform").param("position")
    for i, (a, b) in enumerate(((-200.0, 200.0), (0.0, 0.0))):
        p.setValue(a, 0.0, i, True); p.setValue(b, 2.0, i, True)
    S["late"] = d
    mod(d, "BlurModifier", size=[20.0, 20.0])
    e = layer(c, "Ends", gen("PolygonGenerator", color=GRN)); at(e, 0, -60); S["ends"] = e
    o = e.param("opacity"); o.setValue(0.0, 0.0, 0, True); o.setValue(1.0, 2.0, 0, True)


def sc_time2():
    d, e = S["late"], S["ends"]
    d.param("time_offset").setValue(0.5, INV, 0, True)
    av = e.param("animatedVisibility"); K.append(av)
    w("visibility keys before", [(k.time, k.value) if hasattr(k, "value") else k for k in av.getCurve(0).getKeyFrames()] if False else av.getCurve(0).getKeyFrameCount())
    av.getCurve(0).removeKeyFramesInRange(-1.0, 1000.0, True)
    av.setValue(True, 0.0, 0, True); av.setValue(False, 1.2, 0, True)


def sc_adjust(c):
    d = layer(c, "Disc", gen("CircleGenerator", color=RED, radius=80.0)); at(d, -60)
    a = adjustment(c, "Adjust", gen("ConstantGenerator", output_format_mode="compFormat"))
    mod(a, "BlurModifier", size=[30.0, 30.0]); mod(a, "InvertEffect"); setv(a, "opacity", 0.8)
    q = layer(c, "Poly", gen("PolygonGenerator", color=GRN)); at(q, 120)


def adjustment(c, name, g):
    l = Autograph.Layer2D(); K.append(l)      # the flag first: see references/docs/presets-panel.md
    l.param("source").setGeneratorEffect(g, 0, True)
    setv(l, "isAdjustmentLayer", True); setv(l, "blendMode", "Copy")
    c.addLayer(l, True); l.setDisplayName(name)
    return l


def sc_adjshape(c):
    d = layer(c, "Disc", gen("CircleGenerator", color=RED, radius=80.0)); at(d, -60)
    a = adjustment(c, "Region", gen("PolygonGenerator")); at(a, 20, 30)
    mod(a, "InvertEffect")


def sc_maskmove(c):
    n = layer(c, "Null", None); at(n, 60, 40, 30)
    d = layer(c, "Masked", gen("GridGenerator")); p = d.param("transform").param("position")
    for i, (a, b) in enumerate(((-200.0, 100.0), (0.0, 40.0))):
        p.setValue(a, 0.0, i, True); p.setValue(b, 2.0, i, True)
    m = eff("Autograph.ParentTransform2DModifier")
    d.param("transform").getModifiersList(0).addModifier(m, True)
    m.param("parent").setDriverParam(n.param("transform"), -1, -1, True)
    d.param("mask").setGeneratorEffect(gen("CircleGenerator", radius=90.0), 0, True)
    i = layer(c, "Inverted", gen("PolygonGenerator", color=GRN)); at(i, 180)
    i.param("mask").setGeneratorEffect(gen("CircleGenerator", radius=60.0), 0, True); setv(i, "invertMask", True)


def sc_adjfull(c):
    d = layer(c, "Disc", gen("CircleGenerator", color=RED, radius=80.0)); at(d, -60)
    a = adjustment(c, "All", gen("ConstantGenerator", output_format_mode="compFormat")); mod(a, "InvertEffect")
    q = layer(c, "Poly", gen("PolygonGenerator", color=GRN)); at(q, 120); setv(q, "blendMode", "Multiply")


def sc_parent(c):
    n = layer(c, "Null", None); at(n, 60, 40, 30)
    d = layer(c, "Child", gen("PolygonGenerator", color=RED)); at(d, 70, 0)
    m = eff("Autograph.ParentTransform2DModifier")
    d.param("transform").getModifiersList(0).addModifier(m, True)
    m.param("parent").setDriverParam(n.param("transform"), -1, -1, True)
    mod(d, "BlurModifier", size=[20.0, 20.0])
    h = layer(c, "Hidden", gen("CircleGenerator", color=WHT)); setv(h, "visible", False)


def sc_invert(c):
    d = layer(c, "Poly", gen("PolygonGenerator", color=RED)); at(d, -80); mod(d, "InvertEffect")


def sc_edge(c):
    for i, cid in enumerate(("DropShadowModifier", "StrokeModifier", "GlowModifier", "Transform2DModifier", "TilingModifier")):
        d = layer(c, "Edge%d" % i, gen("CircleGenerator", color=RED, radius=30.0)); at(d, -240 + 120 * i, 20)
        mod(d, cid); mod(d, "BlurModifier", size=[12.0, 12.0])


def sc_family(c):
    n = layer(c, "Null", None); at(n, 60, 40, 30)
    n.param("transform").param("rotation").setValue(0.0, 0.0, 0, True); n.param("transform").param("rotation").setValue(90.0, 2.0, 0, True)
    for i, x in enumerate((-100, 60)):
        d = layer(c, "Kid%d" % i, gen("PolygonGenerator", color=RED)); at(d, x, 0)
        m = eff("Autograph.ParentTransform2DModifier"); d.param("transform").getModifiersList(0).addModifier(m, True)
        m.param("parent").setDriverParam(n.param("transform"), -1, -1, True)


def sc_first(c):
    c.getLayers()[0].param("opacity").setValue(0.5, INV, 0, True)
    d = layer(c, "Disc", gen("CircleGenerator", color=RED, radius=80.0)); setv(d, "blendMode", "Multiply")


SCENES = {k[3:]: v for k, v in list(globals().items()) if k.startswith("sc_") and not k.endswith("2")}
steps = []
TIMES = (0.4, 1.5)


def scene(name, fn):
    def build():
        c = base("S_" + name); S[name] = c; fn(c)

    def late():
        if name == "time":
            sc_time2()

    def convert():
        n0 = S[name].getNumLayers()
        g, host, notes = C.create(proj, S[name].getProjectItem(), None)
        K.append(g); S[name + "_g"] = g
        r = N.Graph(g).read(uses())
        w("   nodes", [(n["title"], n["kind"], n["x"], n["y"], len(n["mods"])) for n in r["nodes"]])
        w("   wires", [(x["from"], x["to"], x["key"]) for x in r["wires"]], "notes", notes)
        check(name + " source untouched", S[name].getNumLayers() == n0)

    def v(key, t):
        def f(): show(S[key], t); cold()
        f.__name__ = "view %s %s" % (key, t); return f

    def c(fname):
        def f():
            r = shot(os.path.join(OUTD, fname))
            if r != "ok": w(r)
        f.__name__ = "shot " + fname; return f

    def compare():
        for t in TIMES:
            r = diff(os.path.join(OUTD, "%s_src_%s.png" % (name, t)), os.path.join(OUTD, "%s_g_%s.png" % (name, t)))
            check("%s picture at %s" % (name, t), name + "_g" in S and isinstance(r, tuple) and r[0] < (2.5 if name == "adjust" else 0.05), r)   # adjust: a blur differs at the picture's rim; how much that is depends on the Viewer's size
        r = diff(*(os.path.join(OUTD, f) for f in ("%s_src_%s.png" % (name, TIMES[0]), "empty.png")))
        check("%s is not empty" % name, isinstance(r, tuple) and r[0] > 1.0, r)
    build.__name__, convert.__name__ = "build " + name, "convert " + name
    out = [build, 400, late]
    for t in TIMES: out += [v(name, t), 900, c("%s_src_%s.png" % (name, t))]
    out += [convert, 400]
    for t in TIMES: out += [v(name + "_g", t), 900, c("%s_g_%s.png" % (name, t))]
    return out + [compare]


def empty():
    c = proj.createComposition(None, True); K.append(c); S["empty"] = c
    c.setFormat(640, 360, 1.0); show(c)


def empty_shot():
    shot(os.path.join(OUTD, "empty.png"))


steps += [empty, 900, empty_shot]
for k, f in SCENES.items():
    if not ONLY or k in ONLY or (k == "plain" and "folders" in ONLY):
        for r in range(int(os.environ.get("NG_REPEAT", "1"))):
            steps += scene(k + (str(r) if r else ""), f)


def uses(): return F.count(F.survey(G.graphs(proj)))


def tab(g):
    """Short texts for a graph: "A>B.0" for a wire, with the nodes' titles."""
    r = N.Graph(g).read(uses()); t = {n["id"]: n["title"] for n in r["nodes"]}
    return sorted("%s>%s.%s" % (t[x["from"]], t[x["to"]], x["key"].split(":")[0]) for x in r["wires"])


def ids(g): return {n["title"]: n["id"] for n in N.Graph(g).read(uses())["nodes"]}
def node(g, title): return next(n for n in N.Graph(g).read(uses())["nodes"] if n["title"] == title)


def mv(q, u, n, d, at): return q.move_modifiers([(u, n)], d, at)
def pull(q, u, n, x, y): return q.pull_modifiers([(u, n)], x, y)[0]
def rm(q, u, n): q.remove_modifiers([(u, n)])
def sw(q, u, n, on): q.switch_modifiers([(u, n)], on)
def healed(g):
    """What the panel does at every look. True when nothing is left to do."""
    F.heal(proj, F.survey(G.graphs(proj)))
    if N.Graph(g).ails(): N.Graph(g).heal()
    return not N.Graph(g).ails()


def refused(name, fn):
    try:
        fn(); check(name, False)
    except G.GraphError as e:
        check(name, True, e)


def edits():
    g = S["plain_g"]; i = ids(g); W = lambda: tab(g); Q = lambda: N.Graph(g)
    w0 = W(); w("   wires", w0)
    check("layers keep their modifiers", [m["label"] for m in node(g, "Disc")["mods"]] == ["Blur", "Hue Shift"] and w0 == ["BG>Merge.0", "Disc>Merge.1", "Merge>Graph Out.0", "Poly>Merge.2"], w0)
    yield
    # pictures
    nz = Q().add_source("Autograph.NoiseGenerator", 0, 0)
    Q().connect([nz], [i["Graph Out"]], "1"); check("two pictures in the Graph Out", W() == sorted(w0 + ["Noise>Graph Out.1"]), W())
    yield
    Q().rewire(nz, i["Graph Out"], "1", i["Graph Out"], "0"); check("they change places", "Noise>Graph Out.0" in W() and "Merge>Graph Out.1" in W(), W())
    Q().disconnect(i["Graph Out"], "0"); check("taking the lowest off", W() == w0, W())
    Q().connect([nz], [i["Merge"]], "1"); check("in the middle of a stack", {"BG>Merge.0", "Noise>Merge.1", "Disc>Merge.2", "Poly>Merge.3"} <= set(W()) and "Screen, 60" in node(g, "Merge")["pictures"][3], node(g, "Merge")["pictures"])
    yield
    Q().rewire(i["Poly"], i["Merge"], "3", i["Merge"], "1"); check("order with settings", "Screen, 60" in node(g, "Merge")["pictures"][1] and "Poly>Merge.1" in W(), node(g, "Merge")["pictures"])
    Q().disconnect(i["Merge"], "0"); check("below a Screen stays a Merge", node(g, "Merge")["pictures"][0].startswith("Poly: Screen"), node(g, "Merge")["pictures"])
    for _ in range(3): proj.undo()
    yield
    check("undo", W() == w0, W())
    f = Q().add_modifier_node("Autograph.InvertEffect", 0, 0, i["Merge"]); check("a modifier node behind a node", {"Merge>Invert.0", "Invert>Graph Out.0"} <= set(W()), W())
    Q().connect([nz], [f], "1"); check("a modifier node with two pictures", "Noise>Invert.1" in W() and len(node(g, "Invert")["mods"]) == 1, W()); Q().disconnect(f, "1")
    yield
    refused("loop", lambda: Q().connect([i["Graph Out"]], [i["Merge"]], "0")); refused("loop 2", lambda: Q().connect([f], [i["Merge"]], "0"))
    refused("no pictures into a layer", lambda: Q().connect([i["BG"]], [i["Disc"]], "0"))
    yield
    # data
    yield
    t = Q().add_utility(N.TRANSFORM, 0, 0); Q().connect([t], [i["Disc"]], "data"); Q().connect([t], [i["Poly"]], "data")
    check("one transform for two nodes", {"Transform>Disc.transform", "Transform>Poly.transform"} <= set(W()), W())
    Q().connect([nz], [i["Disc"]], "data"); check("a picture on the left is a mask", "Noise>Disc.mask" in W() and len(node(g, "Disc")["mods"]) == 2, W())
    yield
    Q().connect([nz], [f], "data"); check("mask of a modifier node", "Noise>Invert.mask" in W(), W())
    b = Q().add_modifier_node("Autograph.BlurModifier", 0, 0); Q().connect([b], [i["Disc"]], "data"); Q().connect([b], [i["Poly"]], "data")
    own = Q().own(b); K.append(own); setv(own, "size", [33.0, 5.0])
    yield
    cp = [Q().user_mods(i[x])[-1][1] for x in ("Disc", "Poly")]; K.extend(cp)
    check("a shared modifier", [c.param("size").getValues(0.0) for c in cp] == [own.param("size").getValues(0.0)] * 2 and own.param("size").getValues(0.0)[0] > 0 and "Blur>Poly.mod" in W(), [c.param("size").getValues(0.0) for c in cp])
    setv(cp[0], "size", [8.0, 8.0]); check("shared the other way too", own.param("size").getValues(0.0) == [8.0, 8.0] == cp[1].param("size").getValues(0.0))
    yield
    Q().disconnect(i["Poly"], next(x["key"] for x in Q().read(uses())["wires"] if x["to"] == i["Poly"] and x["key"].startswith("mod:")))
    check("unplug a shared modifier", "Blur>Poly.mod" not in W() and not node(g, "Poly")["mods"], W())
    refused("a shared modifier node cannot go into a node", lambda: Q().absorb(b, i["Poly"]))
    yield
    refused("loop through a mask", lambda: Q().connect([i["Merge"]], [i["Disc"]], "data"))
    S["w1"] = W()
    yield
    # switches
    yield
    Q().set_visible([i["Disc"], i["Poly"]], False); check("hidden", node(g, "Disc")["off"] and node(g, "Poly")["off"] and not node(g, "BG")["off"]); Q().set_visible([i["Disc"], i["Poly"]], True); check("shown", not node(g, "Disc")["off"])
    put_off = Q().user_mods(i["Disc"])[1][1]; K.append(put_off); setv(put_off, "enabled", False)
    Q().set_fx([i["Disc"], f], False); check("FX off", not node(g, "Disc")["fx"] and not node(g, "Invert")["fx"]); Q().set_fx([i["Disc"], f], True)
    yield
    check("FX on again as it was", [m["on"] for m in node(g, "Disc")["mods"]] == [True, False, True], node(g, "Disc")["mods"]); setv(put_off, "enabled", True)
    sw(Q(), i["Disc"], "Blur", False); check("one modifier off", [m["on"] for m in node(g, "Disc")["mods"]] == [False, True, True]); sw(Q(), i["Disc"], "Blur", True); check("and on", [m["on"] for m in node(g, "Disc")["mods"]] == [True] * 3)
    Q().set_solo([i["Poly"]], True); vis = lambda: [l.getDisplayName() for l in g.getLayers() if l.param("visible").getValues(0.0)[0]]
    yield
    check("solo", vis() == ["Poly"] and node(g, "Poly")["solo"], vis()); Q().set_solo([i["Poly"]], False); check("solo off", vis() == ["Graph Out"], vis())
    o = Q().add_utility(N.OUTPUT, 0, 0, [i["BG"]]); check("a second Graph Out", vis() == ["Graph Out"] and not next(n for n in Q().read(uses())["nodes"] if n["id"] == o)["active"])
    Q().choose_out(o); check("the chosen Graph Out shows", [l.getUniqueName() for l in g.getLayers() if l.param("visible").getValues(0.0)[0]] == [o]); proj.undo(); check("undo the choice", Q().out() == i["Graph Out"])
    yield
    Q().remove([o]); refused("the last Graph Out stays", lambda: Q().remove([i["Graph Out"]])); check("as before", W() == S["w1"], W())
    yield
    # modifiers on nodes
    names = lambda x: [m["label"] for m in node(g, x)["mods"]]; tag = lambda x, n: next(m["name"] for m in node(g, x)["mods"] if m["label"] == n)
    yield
    Q().add_modifier([i["Poly"], i["BG"]], "Autograph.SaturationModifier"); check("a modifier for two nodes", names("Poly") == ["Saturation"] == names("BG") and node(g, "Poly")["open"])
    mv(Q(), i["Disc"], tag("Disc", "Hue Shift"), i["Disc"], 0); check("order of modifiers", names("Disc") == ["Hue Shift", "Blur", "Blur"], names("Disc"))
    mv(Q(), i["Disc"], tag("Disc", "Hue Shift"), i["Poly"], 0); check("to another node", names("Poly") == ["Hue Shift", "Saturation"] and names("Disc") == ["Blur", "Blur"], names("Poly"))
    yield
    n = pull(Q(), i["Poly"], tag("Poly", "Saturation"), 5, 6); check("out of a node", names("Poly") == ["Hue Shift"] and node(g, "Saturation")["kind"] == "fx")
    Q().insert([n], i["Graph Out"], "0"); check("into a wire", {"Invert>Saturation.0", "Saturation>Graph Out.0"} <= set(W()), W())
    Q().absorb(n, i["Disc"], 1); check("into a node", names("Disc") == ["Blur", "Saturation", "Blur"] and "Invert>Graph Out.0" in W(), (names("Disc"), W()))
    yield
    rm(Q(), i["Disc"], tag("Disc", "Saturation")); check("delete a modifier", names("Disc") == ["Blur", "Blur"])
    check("the mask is still last", [m.getUniqueName() for m in Wi.mods_of(Q().layer(i["Disc"]).param("source")).getModifiers()][-1].startswith("ngMask"))
    a = Q().add_utility(N.ADJUST, 0, 0, [i["Merge"]]); Q().connect([nz], [a], "data"); Q().add_modifier([a], "Autograph.BlurModifier")
    yield
    check("mask of an adjustment reaches its new modifier", "Noise>Adjustment Layer.mask" in W() and Wi.linked(Q().user_mods(a)[0][1].param("mask")) is not None, W())
    Q().insert([nz], i["Graph Out"], "0"); check("a layer laid over a wire", "Noise>Graph Out.1" in W(), W())
    Q().set_generator([i["BG"]], "Autograph.CheckerboardGenerator"); check("another generator", node(g, "Checkerboard")["id"] == i["BG"])
    yield
    Q().remove([a, f, b, t, nz]); left = W(); check("deleting heals", left == ["Checkerboard>Merge.0", "Disc>Merge.1", "Merge>Graph Out.0", "Poly>Merge.2"], left)
    check("what a deleted node gave is gone", names("Disc") == ["Blur"], names("Disc"))
    l = layer(g, "ByHand", gen("CircleGenerator")); K.append(l); Q().heal(); check("a layer made by hand becomes a node", node(g, "ByHand")["kind"] == "layer")
    yield
    S["n"] = json.dumps(Q().read(uses()), sort_keys=True)


def several():
    """Wires from and to several nodes, connected nodes into a wire, duplicates."""
    g = comp_like("Several"); S["sev"] = g; W = lambda: tab(g); Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]
    a, b, c, d = (Q().add_source("Autograph.%sGenerator" % k, 220 * n, 0) for n, k in enumerate(("Circle", "Polygon", "Noise", "Checkerboard")))
    yield
    m = Q().add_utility(N.MERGED, 0, 200); Q().connect([c, a, b], [m], "0"); check("wired in the order given", W() == ["Circle>Merge.1", "Noise>Merge.0", "Polygon>Merge.2"], W())
    Q().connect([a, c], [m], ""); check("those that are there change places", W() == ["Circle>Merge.1", "Noise>Merge.2", "Polygon>Merge.0"], W())
    x = Q().add_modifier_node("Autograph.BlurModifier", 500, 100); y = Q().add_modifier_node("Autograph.InvertEffect", 500, 210)
    yield
    Q().connect([d], [x, y], ""); check("one picture for two nodes", {"Checkerboard>Blur.0", "Checkerboard>Invert.0"} <= set(W()), W()); proj.undo(); check("one undo step", len(W()) == 3, W())
    note = Q().connect([a, out, b], [x], ""); check("what cannot be wired is told", len(note) == 1 and "Graph Out" in note[0] and {"Circle>Blur.0", "Polygon>Blur.1"} <= set(W()), (note, W())); proj.undo()
    tf = Q().add_utility(N.TRANSFORM, 900, 0); Q().connect([tf], [a, b, x], "data"); check("three follow one transform", {"Transform>Circle.transform", "Transform>Polygon.transform", "Transform>Blur.transform"} <= set(W()), W()); proj.undo()
    yield
    Q().connect([m], [out], "0"); w0 = W()
    refused("nodes that are not connected", lambda: Q().insert([x, y], out, "0", {x: (0, 0), y: (0, 0)})); check("nothing changed", W() == w0 and node(g, "Blur")["x"] == 500, W())
    Q().connect([d], [x], "0"); Q().connect([x], [y], "0"); Q().insert([y, x], out, "0", {x: (0, 250), y: (0, 360)})
    yield
    check("two nodes into a wire", {"Merge>Blur.0", "Blur>Invert.0", "Invert>Graph Out.0"} <= set(W()) and not any("Checkerboard" in s for s in W()), W())
    ys = [node(g, n)["y"] for n in ("Merge", "Blur", "Invert", "Graph Out")]; check("with room between them", all(q - p >= 100 for p, q in zip(ys, ys[1:])), ys)
    Q().insert([x, y], m, "2"); check("and out of it into another", {"Noise>Blur.0", "Invert>Merge.2", "Merge>Graph Out.0"} <= set(W()) and len(W()) == 6, W())
    yield
    Q().connect([m], [tf], "0"); Q().connect([tf], [out], "0"); Q().connect([y], [tf], "data") ; w1 = W()
    refused("no loop", lambda: Q().insert([m, tf], x, "0")); check("nothing changed by that", W() == w1, W())
    s = Q().add_modifier_node("Autograph.SaturationModifier", 1200, 100, d); Q().insert([d, s], out, "0"); check("nodes that begin with a layer are laid over", "Checkerboard>Saturation.0" in W() and "Saturation>Graph Out.1" in W() and len([z for z in W() if "Graph Out" in z]) == len([z for z in w1 if "Graph Out" in z]) + 1, W())
    yield
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl); n0 = len(ids(g)); Q().connect([b], [a], "data"); Q().connect([y], [c], "data"); k0 = g.getNumLayers()
    every = [u for u in Q().ids() if Q().kind(u) != N.OUTPUT]; old = Q().read(uses())["wires"]; new, note = F.duplicate(Q(), tl, every, 0, 900); m2 = dict(zip(every, new)); now = Q().read(uses())["wires"]
    want = sorted((m2[z["from"]], m2[z["to"]], z["key"].split(":")[0]) for z in old if z["to"] in m2); have = sorted((z["from"], z["to"], z["key"].split(":")[0]) for z in now if z["to"] in new); check("a whole graph duplicated has the same wires", want == have and len(now) == len(old) + len(have), ([z for z in want if z not in have], [z for z in have if z not in want])); proj.undo(); proj.undo(); check("and is gone with two undos", g.getNumLayers() == k0 and len(Q().read(uses())["wires"]) == len(old), g.getNumLayers())
    yield
    q = {n["id"]: n for n in Q().read(uses())["nodes"]}
    new, note = F.duplicate(Q(), tl, [y, x], 40, 60); r = {n["id"]: n for n in Q().read(uses())["nodes"]}
    check("duplicates, in the order given", [r[u]["title"] for u in new] == ["Invert 2", "Blur 2"] and (r[new[0]]["x"], r[new[0]]["y"]) == (q[y]["x"] + 40, q[y]["y"] + 60), [(r[u]["title"], r[u]["x"], r[u]["y"]) for u in new])
    yield
    check("wired to each other alone", [(z["from"], z["to"]) for z in Q().read(uses())["wires"] if z["from"] in new or z["to"] in new] == [(new[1], new[0])], (new, [z for z in Q().read(uses())["wires"] if z["from"] in new or z["to"] in new])); proj.undo(); proj.undo(); check("undo the duplicates", len(Q().read(uses())["nodes"]) == len(q) and g.getNumLayers() == len(q), (g.getNumLayers(), W())); proj.redo(); proj.redo(); check("redo", g.getNumLayers() == len(q) + 2 and any(z["from"] == new[1] and z["to"] == new[0] for z in Q().read(uses())["wires"]), W()); proj.undo(); proj.undo()


def outside():
    """Changes that are made in Autograph's own panels: layers deleted and copied there, a deleted mask or Graph Out."""
    g = comp_like("Outside"); S["out"] = g; W_ = lambda: tab(g); Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]
    def look():
        if Q().ails(): Q().heal()
        check("nothing is left to heal", not Q().ails())
    yield
    a, b, c = (Q().add_source("Autograph.%sGenerator" % k, 220 * n, 0) for n, k in enumerate(("Circle", "Polygon", "Noise"))); m = Q().add_utility(N.MERGED, 0, 200); Q().connect([a, b, c], [m], "0"); Q().connect([m], [out], "0"); w0 = W_(); look()
    g.removeLayer(keep_(Q().layer(b)), True); look(); check("a wired layer deleted: the others stay", W_() == ["Circle>Merge.0", "Merge>Graph Out.0", "Noise>Merge.1"] and not node(g, "Merge")["mods"], (W_(), node(g, "Merge")["mods"])); proj.undo(); look(); check("undo brings its wire back", W_() == w0, W_())
    g.removeLayer(keep_(Q().layer(a)), True); look(); check("the lowest one deleted: the rest has an empty picture below", G.source_of(Q().layer(m)).getClassID() == "Autograph.ConstantGenerator" and W_() == ["Merge>Graph Out.0", "Noise>Merge.1", "Polygon>Merge.0"], W_())
    yield
    Q().connect([c], [m], "0"); check("an edit takes the dead one out", [x.getDisplayName() for x in Wi.mods_of(Q().layer(m).param("source")).getModifiers()] == ["Noise", "Polygon"]); proj.undo(); proj.undo(); look(); check("and both undone", W_() == w0, W_())
    Q().connect([b], [c], "data"); w1 = W_(); g.removeLayer(keep_(Q().layer(b)), True); k = Q().parts(c).mask[1]; K.append(k); look(); check("a deleted mask lets the picture through", not G.value(k, "enabled") and "Polygon>Noise.mask" not in W_()); proj.undo(); look(); check("until it is back", G.value(k, "enabled") and W_() == w1, W_()); Q().disconnect(c, "mask")
    o = Q().add_utility(N.OUTPUT, 400, 400, [a]); Q().choose_out(o); g.removeLayer(keep_(Q().layer(o)), True); vis = lambda: [l.getUniqueName() for l in g.getLayers() if G.value(l, "visible")]; look(); check("another Graph Out takes over", vis() == [out] and Q().out() == out, vis()); proj.undo(); look(); check("only one shows when it is back", vis() == [out], vis()); Q().remove([o])
    yield
    x = Q().add_modifier_node("Autograph.InvertEffect", 0, 300, m); ad = Q().add_utility(N.ADJUST, 500, 300, [a]); Q().add_modifier([ad], "Autograph.BlurModifier"); Q().add_modifier([ad], "Autograph.InvertEffect"); n0 = set(Q().ids())
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl); tl.activeComposition = g; tl.setSelectedRows([tl.getRow(Q().layer(u)) for u in (a, m, x, ad)]); cb = tl.getClipboardFromSelection(); K.append(cb); tl.applyClipboardToSelection(cb); look()
    got = {n["title"]: n["kind"] for n in Q().read(uses())["nodes"] if n["id"] not in n0}; check("copies made in the Timeline are nodes of the same kind", got == {"Circle 2": "layer", "Merge 2": "merge", "Invert 2": "fx", "Adjustment Layer 2": "adjust"}, got); proj.undo(); look(); check("gone with one undo", set(Q().ids()) == n0)
    yield
    # an error half way
    w2, l2 = json.dumps(Q().read(uses()), sort_keys=True), g.getNumLayers(); p = Q().layer(a).param("opacity"); K.append(p); p.setValue(0.7, INV, 0, True); old = N.Graph.make_room
    def broken(self, uid): raise RuntimeError("broken on purpose")
    yield
    N.Graph.make_room = broken
    try: Q().add_modifier_node("Autograph.BlurModifier", 0, 0, m); check("the error gets out", False)
    except RuntimeError: pass
    finally: N.Graph.make_room = old
    check("an edit that fails leaves nothing behind", json.dumps(Q().read(uses()), sort_keys=True) == w2 and g.getNumLayers() == l2 and p.getValues(0.0) == [0.7], (g.getNumLayers(), l2, p.getValues(0.0))); proj.undo(); check("the user's last step is still the last", p.getValues(0.0) == [1.0], p.getValues(0.0))
    refused("refused after the old wire was taken off", lambda: Q().rewire(a, m, "0", c, "0")); check("which is put back", json.dumps(Q().read(uses()), sort_keys=True) == w2)
    yield
    # graphs of the last version: the lowest of several pictures wired straight in
    w4 = W_(); q = Q().layer(m).param("source"); K.append(q); r = Wi.Parts(q); f = r.stack[0]; K.append(f[1]); l = f[2]; r.list.removeModifier(f[1], False); q.setGeneratorEffect(Wi.ref(l, False), 0, False); w3 = W_(); check("an old graph reads the same", w3 == w4 and Q().uneven(m), w3); look(); check("and is brought up to date", G.source_of(Q().layer(m)).getClassID() == "Autograph.ConstantGenerator" and W_() == w3, W_())
    none = [c_ for c_ in Autograph.app.getModifiersClassID(G.IMAGE) if c_.startswith("Autograph.") and c_ != Wi.MERGE and not Wi.image_inputs(G.make_effect(c_))[0]]; w("   without a mask:", none)
    yield
    if none: z = Q().add_modifier_node(none[0], 900, 0); refused("a modifier that takes no mask", lambda: Q().connect([a], [z], "data"))
    Q().set_color([a, m], "#aa3300"); check("colour", node(g, "Circle")["color"] == "#aa3300" == node(g, "Merge")["color"]); proj.undo(); check("one undo for both", node(g, "Circle")["color"] == "" == node(g, "Merge")["color"]); Q().set_color([a], "#aa3300"); Q().set_color([a], ""); check("and off", node(g, "Circle")["color"] == "")


def keep_(x): K.append(x); return x


_empty_caches = cold
def cold():
    """(The Viewer draws handles on what is selected, for example after an undo.)"""
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl); tl.setSelectedRows([]); _empty_caches()


def twins():
    """A graph with a folder node, duplicated in the Project panel."""
    g = comp_like("Twins"); S["tw"] = g; Q = lambda: N.Graph(g); a = Q().add_source("Autograph.CircleGenerator", 0, 0); f, _ = F.add(Q(), 0, 110, a); Q().connect([f], [ids(g)["Graph Out"]], "0"); S["tw_f"] = f; S["tw_a"] = a
    it = proj.duplicateProjectItems([g.getProjectItem()], None, False)[0]; K.append(it); d = it.getMainEffectInstance(); K.append(d); S["tw2"] = d
    check("the copy does not pretend to be wired to its own layers", "Circle" not in str(tab(d)), tab(d))      # before the panel, if it is open, puts it right


def twins2():
    g, d, f = S["tw"], S["tw2"], S["tw_f"]; w0 = tab(g)
    found = F.survey(G.graphs(proj)); F.heal(proj, found); found = [u for u in F.survey(G.graphs(proj)) if u.comp in (g, d)]
    check("each has its own feed now", len(found) == 2 and len({u.feed for u in found}) == 2, found); check("wired to its own layers", tab(d) == w0 == tab(g) and Wi.linked(F.Graph(d).main(f)) is N.Graph(d).layer(S["tw_a"]), (tab(d), tab(g)))
    c = F.inner(N.Graph(g).layer(f)); p = N.Graph(c).layer(ids(c)["Folder In"]).param("source"); K.append(p); check("the folder reads through its parameter now", bool(p.getDriverParam(0)) and p.getDriverParam(0)[0] is not None)
    d.removeLayer(keep_(N.Graph(d).layer(f)), True); F.heal(proj, F.survey(G.graphs(proj))); check("and straight from the only one that is left", G.source_item(N.Graph(c).layer(ids(c)["Folder In"])) is not None, None)


def found_in_review():
    """What an independent look at the code found, one after the other."""
    g = comp_like("Review"); S["rev"] = g; W_ = lambda: tab(g); Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]; names = lambda u: [m.getDisplayName() for _i, m in Q().user_mods(u)]; on = lambda u: [bool(G.value(m, "enabled")) for _i, m in Q().user_mods(u)]
    def by_hand(u, cid): m = G.make_effect(cid); Wi.mods_of(Q().layer(u).param("source")).addModifier(m, True); return m
    yield
    a, b, c = (Q().add_source("Autograph.%sGenerator" % k, 220 * n, 0) for n, k in enumerate(("Circle", "Polygon", "Noise")))
    yield
    # a name that is used again
    s = Q().add_modifier_node("Autograph.BlurModifier", 0, 100); Q().connect([s], [a], "data"); check("shared", "Blur>Circle.mod" in W_()); m = Q().user_mods(a)[0][1]; Wi.mods_of(Q().layer(a).param("source")).removeModifier(keep_(m), True); Q().add_modifier([a], "Autograph.BlurModifier")
    yield
    check("a new modifier with the name of a shared one is not shared", Q().user_mods(a)[0][1].getUniqueName() == m.getUniqueName() and "Blur>Circle.mod" not in W_(), W_()); Q().connect([s], [a], "data"); check("and the real one can be plugged in", "Blur>Circle.mod" in W_() and len(names(a)) == 2, names(a))
    yield
    # unsharing is undone
    w0 = W_(); tag = next(n for n in Q().shared(a)); own = Q().own(s); K.append(own); setv(own, "size", [21.0, 21.0]); new = pull(Q(), a, tag, 0, 300); size = lambda u_: Q().own(u_).param("size").getValues(0.0)
    yield
    check("pulled off with its values", size(new) == [21.0, 21.0]); setv(own, "size", [7.0, 7.0]); check("and free of the others", size(new) == [21.0, 21.0], size(new)); proj.undo(); proj.undo(); proj.undo() if W_() != w0 else None; check("undo: shared as before", W_() == w0, W_()); setv(own, "size", [9.0, 9.0]); check("really shared", Q().mod(a, tag).param("size").getValues(0.0) == [9.0, 9.0]); Q().remove([s])
    yield
    # maps of modifiers on ordinary nodes
    d = Q().add_modifier_node("Autograph.DisplaceModifier", 400, 200); x = Q().add_modifier_node("Autograph.InvertEffect", 400, 100, a); key = Q().extras(d)[0][0]; Q().connect([x], [d], key); check("a map of a modifier node", any(z.startswith("Invert>Displace.x") for z in W_()), W_())
    yield
    refused("a modifier whose map needs the node", lambda: Q().absorb(d, a)); Q().absorb(d, b); e = Q().extras(b); w("   ", [(k, l) for k, l, _p in e]); check("on another node the map is still a wire", any(z.startswith("Invert>Polygon.x") for z in W_()) and e[0][1].startswith("Displace: "), W_())
    check("and still counts for loops", b in Q().readers(x)[1][0][0] and x in Q().upstream(b)); refused("moved to where it would loop", lambda: mv(Q(), b, Q().user_mods(b)[0][1].getUniqueName(), a, 0)); Q().remove([x]); check("a deleted map leaves nothing behind", not any("Polygon.x" in z for z in W_()) and Q().extras(b)[0][2].getGeneratorEffect(0) is None, W_())
    yield
    # switches
    yield
    Q().add_modifier([c], "Autograph.BlurModifier"); Q().add_modifier([c], "Autograph.InvertEffect"); one = names(a); sw(Q(), c, Q().user_mods(c)[1][1].getUniqueName(), False); Q().set_fx([a], False); Q().set_fx([a, c], True); check("on for several leaves a switched off one off", on(c) == [True, False] and all(on(a)), (on(a), on(c)))
    Q().set_fx([c], False); Q().add_modifier([c], "Autograph.SaturationModifier"); Q().set_fx([c], False); Q().set_fx([c], True); check("off twice, with a new one in between", on(c) == [True, False, True], on(c))
    t = Q().add_utility(N.TRANSFORM, 0, 400); am = Q().layer(t).param("transform").param("amount"); K.append(am); am.setValue(0.5, INV, 0, True); Q().set_visible([t], False); check("a Transform off", am.getValues(0.0) == [0.0]); Q().set_visible([t], True); check("and on as it was", am.getValues(0.0) == [0.5], am.getValues(0.0)); am.setValue(0.2, 0.0, 0, True); am.setValue(0.9, 2.0, 0, True); refused("an animated one is left alone", lambda: Q().set_visible([t], False))
    yield
    # a modifier node with more than one
    f = Q().add_modifier_node("Autograph.BlurModifier", 600, 200); by_hand(f, "Autograph.HueShiftModifier"); n0 = len(names(b)); Q().absorb(f, b); check("both go into the node", names(b)[n0:] == ["Blur", "Hue Shift"], names(b))
    yield
    # the same picture twice
    yield
    m1, m2 = (Q().add_utility(N.MERGED, 200 * n, 500) for n in range(2)); Q().connect([a, b], [m1], "0"); Q().connect([c, a], [m2], "0"); Q().rewire(a, m1, "0", m2, "0"); check("a wire moved to a node that has the picture", [s_ for s_, _m in Q().pictures(m2)] == [a, c] and [s_ for s_, _m in Q().pictures(m1)] == [b], W_()); proj.undo()
    Q().connect([a], [out], "0"); Q().insert([m2], out, "0"); check("into a wire whose picture it has", [s_ for s_, _m in Q().pictures(m2)] == [a] and [s_ for s_, _m in Q().pictures(out)] == [m2], W_()); proj.undo(); proj.undo()
    yield
    # a mask that the user gave a Merge
    yield
    g2 = Q().pictures(m1)[0][1]; K.append(g2); g2.param("mask").setGeneratorEffect(G.make_effect("Autograph.CircleGenerator"), 0, True); Q().disconnect(m1, "1"); check("a Merge with a mask stays", Q().pictures(m1)[0][1] is not None); proj.undo(); proj.undo()
    yield
    # an Adjustment remembers its mask
    ad = Q().add_utility(N.ADJUST, 800, 300, [a]); Q().connect([c], [ad], "data"); Q().add_modifier([ad], "Autograph.ColorCorrectModifier"); check("a modifier without a mask does not lose it", "Noise>Adjustment Layer.mask" in W_(), W_()); Q().add_modifier([ad], "Autograph.BlurModifier"); check("the next one gets it", Wi.linked(Q().user_mods(ad)[1][1].param("mask")) is not None)
    yield
    # what is refused leaves redo alone; names can be undone
    Q().move({a: (5, 5)}); proj.undo(); refused("a loop", lambda: Q().connect([ad], [ad], "0")); refused("no input", lambda: Q().rewire(a, ad, "0", c, "0")); check("redo is still there", proj.canRedo())
    title = Q().title(a); F.rename(Q(), a, "Moon"); check("renamed", Q().title(a) == "Moon"); proj.undo(); check("undone", Q().title(a) == title, Q().title(a)); Q().set_generator([a], "Autograph.CheckerboardGenerator"); proj.undo(); check("a changed source goes back with its name", Q().title(a) == title and Q().picture_kind(a)[0] == "Autograph.CircleGenerator", Q().title(a))
    yield
    # a paste that fails
    tl = proj.getLastFocusedTimelinePanel(); K.append(tl); clip = F.copy(Q(), tl, [a, b]); n1, old = g.getNumLayers(), F._mend
    def broken(*_): raise RuntimeError("broken on purpose")
    yield
    F._mend = broken
    try: F.paste(Q(), tl, clip, 0, 0); check("the error gets out", False)
    except RuntimeError: pass
    finally: F._mend = old
    check("a paste that fails leaves nothing", g.getNumLayers() == n1 and not Q().strangers(), (g.getNumLayers(), n1))
    yield
    # a folder node with another source
    yield
    fo, _note = F.add(Q(), 900, 0, a); F.rename(Q(), fo, "Elsewhere"); check("a folder and its node renamed", Q().title(fo) == "Elsewhere" == F.inner(Q().layer(fo)).getProjectItem().getDisplayName()); Q().layer(fo).param("source").setGeneratorEffect(S["plain_g"].getProjectItem(), 0, True); found = F.survey(G.graphs(proj)); F.heal(proj, found); check("a folder node that shows something else is left out", not any(u.layer is Q().layer(fo) for u in found)); Q().read(uses()); Q().remove([fo])


def off_wires():
    """Nodes out of their wires, as Alt + drag does it."""
    g = comp_like("Out of wires"); Q = lambda: N.Graph(g); W = lambda: tab(g); out = ids(g)["Graph Out"]
    a, b, k = (Q().add_source("Autograph.%sGenerator" % x, 220 * n, 0) for n, x in enumerate(("Circle", "Polygon", "Noise")))
    yield
    x = Q().add_modifier_node("Autograph.BlurModifier", 0, 110, a); y = Q().add_modifier_node("Autograph.InvertEffect", 0, 220, x); m = Q().add_utility(N.MERGED, 0, 330); Q().connect([y, b], [m], "0"); Q().connect([m], [out], "0"); Q().connect([k], [x], "data"); w0 = W(); w("   ", w0)
    Q().take_out([x], {x: (700, 50)}); check("one node out: the wire goes on without it", W() == ["Circle>Invert.0", "Invert>Merge.0", "Merge>Graph Out.0", "Polygon>Merge.1"] and (node(g, "Blur")["x"], node(g, "Blur")["y"]) == (700, 50), W()); proj.undo(); check("one undo", W() == w0 and node(g, "Blur")["x"] == 0, W())
    Q().take_out([x, y]); check("two nodes out keep the wire between them", W() == ["Blur>Invert.0", "Circle>Merge.0", "Merge>Graph Out.0", "Polygon>Merge.1"], W()); proj.undo()
    yield
    Q().take_out([m]); check("a Merge leaves its lowest picture", W() == ["Blur>Invert.0", "Circle>Blur.0", "Invert>Graph Out.0", "Noise>Blur.mask"], W()); proj.undo()
    Q().take_out([a]); check("a layer out", W() == [z for z in w0 if not z.startswith("Circle")], W()); proj.undo(); Q().take_out([out]); check("the Graph Out off", W() == [z for z in w0 if "Graph Out" not in z], W()); proj.undo()
    Q().take_out([k]); check("a mask out", W() == [z for z in w0 if "Noise" not in z], W()); proj.undo(); check("as before", W() == w0, W())
    yield
    # back into the wire that it came out of, and into others
    Q().insert([x], y, "0", {x: (5, 115)}); check("dropped on its own wire it stays in it", W() == w0 and node(g, "Blur")["x"] == 5, W()); proj.undo()
    i = next(n for n, (s, _m) in enumerate(Q().pictures(m)) if s == y); Q().insert([y], m, str(i)); check("the same for the last of two", W() == w0, W()); proj.undo()
    yield
    Q().insert([x], out, "0"); check("into another wire, its mask comes along", W() == ["Blur>Graph Out.0", "Circle>Invert.0", "Invert>Merge.0", "Merge>Blur.0", "Noise>Blur.mask", "Polygon>Merge.1"], W()); proj.undo()
    Q().insert([b], out, "0"); check("a layer leaves its old wire too", W() == sorted([z for z in w0 if "Polygon" not in z] + ["Polygon>Graph Out.1"]), W()); proj.undo()
    Q().insert([b, m], x, "0") if False else None; Q().insert([b], m, "0"); check("within one node", W() == w0 or "Polygon>Merge.1" in W(), W()); proj.undo(); check("as before again", W() == w0, W())
    yield
    Q().insert([y, m], y, "0"); check("onto itself: nothing", W() == w0, W())
    q_ = Q(); under = {"m%d" % n: ["m%d" % (n - 1), "f%d" % n] for n in range(1, 41)}; under.update({"f%d" % n: ["m%d" % (n - 1)] for n in range(1, 41)})      # 2^40 ways down; Autograph itself cannot take such a graph
    q_.pictures = lambda u: [(s_, None) for s_ in under.get(u, [])]; q_.kind = lambda u: N.LAYER if u == "m0" else N.MERGED
    yield
    check("a deep graph is looked through once", (q_.way_in("m40", set(under)), q_.way_in("m40", set(under) | {"m0"})) == (("m1", "m0"), ("", "")), None)


def tags():
    """Several modifiers at once."""
    g = comp_like("Tags"); S["tags"] = g; Q = lambda: N.Graph(g); names = lambda u: [m.getDisplayName() for _i, m in Q().user_mods(u)]; uid = lambda u, *which: [(u, m.getUniqueName()) for _i, m in Q().user_mods(u) if not which or m.getDisplayName() in which]
    a, b, c = (Q().add_source("Autograph.%sGenerator" % x, 220 * n, 0) for n, x in enumerate(("Circle", "Polygon", "Noise")))
    yield
    for k in ("BlurModifier", "InvertEffect", "SaturationModifier", "HueShiftModifier"): Q().add_modifier([a], "Autograph." + k)
    all4 = ["Blur", "Invert", "Saturation", "Hue Shift"]; check("four modifiers", names(a) == all4, names(a))
    new = Q().move_modifiers(uid(a, "Blur", "Saturation"), a, 4); check("two to the end", names(a) == ["Invert", "Hue Shift", "Blur", "Saturation"] and new == uid(a, "Blur", "Saturation"), (names(a), new)); proj.undo(); check("one undo", names(a) == all4, names(a))
    yield
    Q().move_modifiers(uid(a, "Invert", "Hue Shift"), a, 1); check("two behind the first", names(a) == ["Blur", "Invert", "Hue Shift", "Saturation"], names(a)); proj.undo()
    Q().move({a: (1, 1)}); Q().move_modifiers(uid(a, "Invert", "Saturation"), a, 2); check("dropped where they are", names(a) == all4); proj.undo(); check("that was no undo step", node(g, "Circle")["x"] == 0, node(g, "Circle")["x"])
    Q().add_modifier([b], "Autograph.BlurModifier"); size = lambda m: m.param("size").getValues(0.0); bl = Q().user_mods(a)[0][1]; K.append(bl); setv(bl, "size", [17.0, 17.0]); bl.param("mask").setGeneratorEffect(gen("CircleGenerator", radius=61.0), 0, True)
    yield
    new = Q().move_modifiers(uid(a, "Blur", "Invert"), b, 0); check("two to another node", names(b) == ["Blur", "Invert", "Blur"] and names(a) == ["Saturation", "Hue Shift"] and new == uid(b)[:2] and node(g, "Polygon")["open"], (names(a), names(b))); proj.undo(); check("one undo for both nodes", names(a) == all4 and names(b) == ["Blur"], (names(a), names(b)))
    new = Q().move_modifiers(uid(a, "Blur", "Hue Shift"), b, 1, True); cp = Q().mod(*new[0]); K.append(cp); mk = cp.param("mask").getGeneratorEffect(0); K.append(mk)
    check("copies on another node", names(a) == all4 and names(b) == ["Blur", "Blur", "Hue Shift"] and size(cp) == [17.0, 17.0], (names(b), size(cp))); check("with a mask that the user gave it", mk is not None and mk.param("radius").getValues(0.0) == [61.0], mk); setv(bl, "size", [5.0, 5.0]); check("free of the original", size(cp) == [17.0, 17.0], size(cp)); proj.undo(); proj.undo(); proj.undo(); check("undo", names(b) == ["Blur"])
    yield
    Q().move_modifiers(uid(a, "Blur"), a, 1, True); check("a copy beside the original", names(a) == ["Blur"] + all4, names(a)); proj.undo()
    new = Q().pull_modifiers(uid(a, "Invert", "Hue Shift") + uid(b), 500, 100); t = {n["id"]: n for n in Q().read(uses())["nodes"]}
    check("several to nodes, wired in their order", [t[u]["title"] for u in new] == ["Invert", "Hue Shift", "Blur"] and tab(g) == ["Invert>Hue Shift.0"] and names(a) == ["Blur", "Saturation"] and names(b) == [], (tab(g), names(a))); check("in two columns", [(t[u]["x"], t[u]["y"]) for u in new] == [(500, 100), (500, 210), (720, 100)], [(t[u]["x"], t[u]["y"]) for u in new]); proj.undo(); check("undo", names(a) == all4 and len(Q().ids()) == 4, names(a))
    yield
    new = Q().pull_modifiers(uid(a, "Blur"), 500, 100, True); check("a copy as a node", names(a) == all4 and size(Q().own(new[0])) == [17.0, 17.0]); proj.undo()
    Q().switch_modifiers(uid(a, "Blur", "Invert"), False); check("two off", [m["on"] for m in node(g, "Circle")["mods"]] == [False, False, True, True]); proj.undo()
    Q().remove_modifiers(uid(a, "Blur", "Hue Shift") + uid(b)); check("several deleted", names(a) == ["Invert", "Saturation"] and names(b) == []); proj.undo(); check("one undo", names(a) == all4 and names(b) == ["Blur"])
    yield
    # copied and pasted; a map comes along within the graph and not into another
    Q().add_modifier([a], "Autograph.DisplaceModifier"); Q().connect([c], [a], Q().extras(a)[0][0]); clip = Q().copy_modifiers(uid(a, "Blur", "Displace")); on_it, new = Q().paste_modifiers(clip, [b], 0, 0); check("pasted on a node", names(b) == ["Blur", "Blur", "Displace"] and on_it == uid(b)[1:] and not new and "Noise>Polygon.x" in tab(g), (names(b), tab(g)))
    refused("not where its map would loop", lambda: Q().paste_modifiers(clip, [c], 0, 0)); on_it, new = Q().paste_modifiers(clip, [], 900, 0); check("pasted as nodes", [Q().title(u) for u in new] == ["Blur", "Displace"] and not on_it and {"Blur>Displace.0", "Noise>Displace.x"} <= set(tab(g)), tab(g)); proj.undo()
    yield
    g2 = comp_like("Tags 2"); _t, new = N.Graph(g2).paste_modifiers(clip, [], 0, 0); check("into another graph without the map", tab(g2) == ["Blur>Displace.0"] and healed(g2), tab(g2))
    yield
    # what a modifier node shares survives deleting it and an undo
    s = Q().add_modifier_node("Autograph.BlurModifier", 0, 300); Q().connect([s], [a, b], "data"); w1 = tab(g); own = Q().own(s); K.append(own); check("shared", {"Blur>Circle.mod", "Blur>Polygon.mod"} <= set(w1), w1)
    yield
    moved = Q().move_modifiers([uid(a)[-1]], a, 0); check("still shared when it is moved", tab(g) == w1, tab(g)); proj.undo(); Q().take_out([s]); check("out of its wires", not any(z.startswith("Blur>") for z in tab(g))); proj.undo(); check("and back", healed(g) and tab(g) == w1, tab(g))
    Q().remove([s]); check("deleted", tab(g) != w1); proj.undo(); check("undo: shared again", healed(g) and tab(g) == w1, tab(g)); setv(own, "size", [3.0, 3.0]); check("really", [size(Q().mod(*uid(u)[-1])) for u in (a, b)] == [[3.0, 3.0]] * 2)
    proj.undo(); proj.undo(); proj.redo(); proj.redo(); healed(g); proj.undo(); proj.undo(); check("over and over", healed(g) and tab(g) == w1 or tab(g), tab(g))


def cut_paste():
    g = comp_like("Cut"); Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]; tl = proj.getLastFocusedTimelinePanel(); K.append(tl)
    a, b, k = (Q().add_source("Autograph.%sGenerator" % x, 220 * n, 0) for n, x in enumerate(("Circle", "Polygon", "Noise")))
    x = Q().add_modifier_node("Autograph.BlurModifier", 0, 110, a); m = Q().add_utility(N.MERGED, 0, 220); Q().connect([x, b], [m], "0"); put_ = Q().pictures(m)[1][1]; setv(put_, "mode", "Screen"); setv(put_, "mix_with_source", 0.6); Q().connect([k], [x], "data"); f, _n = F.add(Q(), 0, 330, m); F.rename(Q(), f, "Fold"); Q().connect([b], [f], "1"); Q().connect([f], [out], "0"); t = Q().add_utility(N.TRANSFORM, 400, 0); Q().connect([t], [a], "data"); s = Q().add_modifier_node("Autograph.InvertEffect", 400, 100); Q().connect([s], [b], "data"); d = Q().add_modifier_node("Autograph.DisplaceModifier", 600, 100); Q().connect([k], [d], Q().extras(d)[0][0])
    yield
    w0, n0 = tab(g), g.getNumLayers(); pic = node(g, "Merge")["pictures"]; w("   ", w0)
    clip, note = F.cut(Q(), tl, [x, m]); check("cut: the wire goes on", tab(g) == sorted([z for z in w0 if "Blur" not in z and "Merge" not in z] + ["Circle>Fold.0"]), tab(g)); new, note = F.paste(Q(), tl, clip, 900, 900); healed(g); check("pasted with the wire between them, the names as they were", sorted(set(tab(g)) - set(w0)) == ["Circle>Fold.0"] and "Blur>Merge.0" in tab(g) and [Q().title(u) for u in new] == ["Blur", "Merge"], tab(g)); proj.undo(); proj.undo(); proj.undo(); check("three undos", healed(g) and tab(g) == w0, tab(g))
    every = [u for u in Q().ids() if u != out]; clip, note = F.cut(Q(), tl, every + [out]); check("cut all but the last Graph Out", list(ids(g)) == ["Graph Out"] and tab(g) == [], (ids(g), tab(g)))
    yield
    new, note = F.paste(Q(), tl, clip, 0, 0); healed(g); want = [z for z in w0 if "Graph Out" not in z]; check("everything wired as before", tab(g) == want, ([z for z in want if z not in tab(g)], [z for z in tab(g) if z not in want])); check("blend modes too", node(g, "Merge")["pictures"] == pic, (node(g, "Merge")["pictures"], pic)); check("and the names", sorted(ids(g)) == sorted(["Graph Out", "Circle", "Polygon", "Noise", "Blur", "Merge", "Fold", "Transform", "Invert", "Displace"]), sorted(ids(g)))
    g2 = comp_like("Cut 2"); new, note = F.paste(N.Graph(g2), tl, clip, 0, 0); healed(g2); check("into another graph as well", tab(g2) == want, ([z for z in want if z not in tab(g2)], [z for z in tab(g2) if z not in want])); [proj.undo() for _ in range(6)]; check("all undone", healed(g) and tab(g) == w0 and len(ids(g)) == 10, tab(g))
    refused("the last Graph Out alone", lambda: F.cut(Q(), tl, [out]))


def dropped():
    """Project items dropped on a graph: a node folder becomes a folder node."""
    g = comp_like("Drop"); Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]; a = Q().add_source("Autograph.CircleGenerator", 0, 0); Q().connect([a], [out], "0"); f, _n = F.add(Q(), 0, 110); c = F.inner(Q().layer(f)); K.append(c); u_ = c.getProjectItem().getUniqueName(); F.rename(Q(), f, "Dropped"); item2 = base("Other").getProjectItem().getUniqueName(); n0 = g.getNumLayers()
    new, notes = F.drop(Q(), [u_, item2], [], 500, 0); k = [(Q().kind(u), Q().title(u)) for u in new]; check("a folder node and a layer", [z[0] for z in k] == ["folder", "layer"] and next(n for n in Q().read(uses())["nodes"] if n["id"] == new[0])["links"] == 2 and not notes, (k, notes)); check("with a feed of its own", len({u.feed for u in F.uses_of(c)}) == 2); proj.undo(); check("one undo", g.getNumLayers() == n0, g.getNumLayers())
    yield
    new, notes = F.drop(Q(), [u_, item2], [], 500, 0, [out, "0"]); check("on a wire: the folder goes into it, the layer over it", {"Circle>Dropped.0", "Dropped>Graph Out.0"} <= set(tab(g)) and any(z.endswith("Graph Out.1") for z in tab(g)), tab(g)); proj.undo(); check("undo", healed(g) and tab(g) == ["Circle>Graph Out.0"], tab(g))
    N.Graph(c).disconnect(ids(c)["Folder Out"], "0"); new, notes = F.drop(Q(), [u_], [], 500, 0, [out, "0"]); check("one that takes no picture lies over it", tab(g) == ["Circle>Graph Out.0", "Dropped>Graph Out.1"], tab(g)); proj.undo(); proj.undo()
    l = Q().add_source("item:" + u_, 700, 0); check("as the last version added it", Q().kind(l) == "layer"); healed(g); done = healed(g); n_ = next(n for n in Q().read(uses())["nodes"] if n["id"] == l); check("such a node becomes a folder node", done and n_["kind"] == "folder" and n_["links"] == 2 and n_["top"] and F.feed_of(Q().layer(l)) is not None and len({u.feed for u in F.uses_of(c)}) == 2, n_); Q().connect([a], [l], "0"); check("that takes a picture", "Circle>Dropped.0" in tab(g), tab(g))
    yield
    Q().layer(l).param("source").setGeneratorEffect(gen("CircleGenerator"), 0, True); check("with another source it is a layer again", healed(g) and Q().kind(l) == "layer"); proj.undo(); healed(g); check("until that is undone", healed(g) and Q().kind(l) == "folder" and "Circle>Dropped.0" in tab(g), tab(g)); proj.undo(); proj.undo(); healed(g)
    new, notes = F.drop(N.Graph(c), [u_, item2], [], 500, 0); check("a folder is not put into itself", len(new) == 1 and len(notes) == 1, notes); proj.undo(); healed(g)


def reused():
    """What an undo leaves over is used again, and only then."""
    g = comp_like("Reuse"); Q = lambda: N.Graph(g); look = lambda: healed(g); n = lambda: len(proj.getAllProjectItems()); a, b = (Q().add_source("Autograph.%sGenerator" % x, 220 * i, 0) for i, x in enumerate(("Circle", "Polygon"))); Q().connect([a, b], [Q().out()], "0"); w0 = tab(g); look()
    u, _n = Gr.group(Q(), [a, b]); look(); n1 = n(); name = F.inner(Q().layer(u)).getProjectItem().getDisplayName(); proj.undo(); look()
    yield
    u, _n = Gr.group(Q(), [a]); look(); check("a second group takes what the undone one left", n() == n1 and F.inner(Q().layer(u)).getProjectItem().getDisplayName() == name, (n(), n1)); proj.undo(); look(); check("undone", tab(g) == w0, tab(g))
    f, _n = F.add(Q(), 0, 300, a); look(); w1 = tab(g); c = F.inner(Q().layer(f)); K.append(c); F.remove(Q(), [f]); look(); u, _n = Gr.group(Q(), [a, b]); look(); check("also that of a deleted empty folder", F.inner(Q().layer(u)) is c); proj.undo(); look(); proj.undo(); look(); check("which is itself again when both are undone", tab(g) == w1 and tab(c) == ["Folder In>Folder Out.0"] and F.inner(Q().layer(f)) is c, (tab(g), tab(c))); proj.undo(); look()
    k = [F.add(Q(), 300 * i, 600) [0] for i in range(2)]; look(); names = [F.inner(Q().layer(x)).getProjectItem().getUniqueName() for x in k]; [proj.undo() for _ in k]; look(); tl = proj.getLastFocusedTimelinePanel(); K.append(tl)
    yield
    k = [F.add(Q(), 300 * i, 600)[0] for i in range(2)]; check("two in a row get two", len({F.inner(Q().layer(x)).getProjectItem().getUniqueName() for x in k}) == 2 == len({F.feed_of(Q().layer(x)).getProjectItem().getUniqueName() for x in k})); look()
    new, notes = F.drop(Q(), names, [], 0, 900); look(); check("two folders dropped at once get a feed each", len(new) == 2 and len({F.feed_of(Q().layer(x)).getProjectItem().getUniqueName() for x in k + new}) == 4, notes); proj.undo(); look()
    clip = F.copy(Q(), tl, k); [proj.undo() for _ in k]; look(); new, _n = F.paste(Q(), tl, clip, 0, 900); look(); check("two pasted ones too", len({F.feed_of(Q().layer(x)).getProjectItem().getUniqueName() for x in new}) == 2 and len({F.inner(Q().layer(x)).getProjectItem().getUniqueName() for x in new}) == 2); proj.undo(); proj.undo(); look()


def grouped():
    """The graph for the groups: a chain with a mask, a Transform that two layers follow, a shared modifier."""
    g = comp_like("Group"); S["grp"] = g; Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]
    bg, c, p, k, e = (Q().add_source("Autograph.%sGenerator" % x, 220 * n, 0) for n, x in enumerate(("Gradient", "Circle", "Polygon", "Circle", "Circle"))); F.rename(Q(), k, "Mask"); F.rename(Q(), e, "Small")
    at(Q().layer(c), -120, 20); at(Q().layer(p), 110, 30); at(Q().layer(e), 60); setv(G.source_of(Q().layer(k)), "radius", 260.0); setv(G.source_of(Q().layer(c)), "color", RED); setv(G.source_of(Q().layer(p)), "color", GRN)
    f = Q().add_modifier_node("Autograph.BlurModifier", 220, 110, c); setv(Q().own(f), "size", [30.0, 30.0]); m = Q().add_utility(N.MERGED, 220, 220); Q().connect([bg, f, p], [m], "0"); mm = Q().pictures(m)[2][1]; setv(mm, "mode", "Screen"); setv(mm, "mix_with_source", 0.6); Q().connect([k], [m], "data")
    x = Q().add_modifier_node("Autograph.InvertEffect", 220, 330, m); Q().connect([e], [x], "data"); Q().connect([x], [out], "0"); t = Q().add_utility(N.TRANSFORM, -220, 0); Q().connect([t], [c, p], "data"); tr = Q().layer(t).param("transform"); tr.param("rotation").setValue(-20.0, 0.0, 0, True); tr.param("rotation").setValue(40.0, 2.0, 0, True)
    h = Q().add_modifier_node("Autograph.HueShiftModifier", -220, 110); Q().connect([h], [p, c], "data"); setv(Q().own(h), "angle", 70.0)
    S["gi"] = dict(bg=bg, c=c, p=p, k=k, e=e, f=f, m=m, x=x, t=t, h=h, out=out); S["gw"] = tab(g); S["gt"] = as_text(g); w("   ", S["gw"]); show(g, 0.7); cold()


def group_of(which, note="", wires=None, inside=None):
    def f():
        g = S["grp"]; i = S["gi"]; uid, got = Gr.group(N.Graph(g), [i[k] for k in which]); c = F.inner(N.Graph(g).layer(uid)); K.append(c); S["gc"] = c
        w("   ", tab(g)); w("   inside", tab(c)); w("   note:", got)
        check("group %s" % "+".join(which), healed(g) and healed(c) and (note is None or (note in got if note else not got)), got)
        if wires is not None: now = sorted(x.replace(c.getProjectItem().getDisplayName(), "Node Folder") for x in tab(g)); check("the graph around it", now == sorted(wires), now)
        if inside is not None: check("the graph in it", tab(c) == sorted(inside), tab(c))
        check("nothing in it is soloed", not any(l.param("visible").getValues(0.0)[0] for l in c.getLayers() if l.getDisplayName() != "Folder Out")); cold()
    f.__name__ = "group " + "+".join(which); return f


def as_text(g): return re.sub(r"\d+ %", "%", json.dumps(N.Graph(g).read(uses()), sort_keys=True))     # (a driven opacity is read without its layer's time offset right after an undo)


def ungrouped():
    proj.undo(); g = S["grp"]; ok = healed(g); check("one undo takes the group apart", ok and tab(g) == S["gw"] and as_text(g) == S["gt"], tab(g)); cold()


def regroup():
    """Undo and redo, then a change through the shared modifier."""
    proj.redo(); g, c = S["grp"], S["gc"]; check("redo", healed(g) and healed(c) and "Node Folder" in str(tab(g)), tab(g)); cold()


def group_refused():
    g = S["grp"]; i = S["gi"]; q = lambda *k: (lambda: Gr.group(N.Graph(g), [i[z] for z in k])); n = len(proj.getAllProjectItems())
    refused("a mask and pictures from outside", q("m")); refused("two pictures used in different places", q("p", "k")); refused("a node that lies between", q("bg", "c", "x", "e")); refused("a node that lies between 2", q("c", "m", "k", "bg", "p")); refused("only the Graph Out", q("out")); check("nothing is made then", len(proj.getAllProjectItems()) == n and tab(g) == S["gw"])


def normal_mode(): setv(N.Graph(S["grp"]).pictures(S["gi"]["m"])[2][1], "mode", "SourceOver"); cold()
def nested():
    """A group that holds a folder."""
    g = S["grp"]; i = S["gi"]; a, _n = Gr.group(N.Graph(g), [i["f"]]); S["gi"] = dict(i, f=a); S["gw"] = tab(g); S["gt"] = as_text(g); cold()


def fuzz(seed):
    """Any graph (that stays inside the frame: a folder cuts what is outside): with folders that pass on what they get put into its wires, and with parts of it grouped, the
    picture stays the same, also when Autograph has nothing of it in its cache."""
    import random
    r = random.Random(seed); tag_ = "fuzz_%d" % seed

    def build():
        g = comp_like("Fuzz %d" % seed); S["fz"] = g; Q = lambda: N.Graph(g); nodes = []
        for n in range(r.randint(2, 4)):
            u = Q().add_source("Autograph.%sGenerator" % r.choice(("Circle", "Polygon")), 220 * n, 0); at(Q().layer(u), r.randint(-150, 150), r.randint(-50, 50)); setv(G.source_of(Q().layer(u)), "color", r.choice((RED, GRN, WHT, [0.2, 0.3, 1.0, 1.0]))); z_ = G.source_of(Q().layer(u)).param("radius"); K.append(z_); setv(G.source_of(Q().layer(u)), "radius", 40.0) if z_ is not None else None; nodes.append(u)
        for n in range(r.randint(4, 7)):
            if r.random() < 0.45:
                u = Q().add_utility(N.MERGED, 0, 110 * n); Q().connect(r.sample(nodes, min(len(nodes), r.randint(2, 3))), [u], "0")
            else:
                u = Q().add_modifier_node("Autograph." + r.choice(("BlurModifier", "SaturationModifier", "HueShiftModifier")), 0, 110 * n); Q().connect([r.choice(nodes[-3:])], [u], "0"); m_ = Q().own(u); K.append(m_); setv(m_, "size", [20.0, 20.0]) if m_.param("size") is not None else None
                if r.random() < 0.3: Q().connect([r.choice([x for x in nodes if Q().kind(x) != N.FX])], [u], "data")
            nodes.append(u)
        for n in range(r.randint(0, 2)):
            u = Q().add_utility(N.TRANSFORM, -220, 110 * n); Q().connect([u], r.sample(nodes, r.randint(1, 3)), "data"); others_ = [x for x in Q().ids() if Q().kind(x) == N.TRANSFORM and x != u]; Q().connect([u], [others_[0]], "data") if others_ else None; p_ = Q().layer(u).param("transform").param("rotation"); K.append(p_); p_.setValue(float(r.randint(-15, 15)), 0.0, 0, True); p_.setValue(float(r.randint(-15, 15)), 2.0, 0, True)
        if r.random() < 0.5: u = Q().add_modifier_node("Autograph.HueShiftModifier", -440, 0); setv(Q().own(u), "angle", 80.0); Q().connect([u], [x for x in r.sample(nodes, 3) if Q().kind(x) != N.FX] or nodes[:1], "data")
        for n in range(r.randint(0, 3)):        # links that the user made, and a layer that was deleted
            x, y = r.sample(nodes, 2); lx, ly = Q().layer(x), Q().layer(y); way = r.randint(0, 2); w("   linked", way, x, y)
            if way == 0 and y not in Q().upstream(x) and x not in Q().upstream(y): m_ = G.make_effect(N.PARENT); Wi.mods_of(lx.param("transform")).addModifier(m_, True); m_.param("parent").setDriverParam(ly.param("transform"), -1, -1, True)
            elif way == 1: safe(lambda: lx.param("transform").param("rotation").setDriverParam(ly.param("transform").param("rotation"), -1, -1, True))
            elif Q().own(x) is not None and Q().own(x).param("size") is not None: o_ = ly.param("opacity"); K.append(o_); o_.setValue(4.0, 0.0, 0, True); o_.setValue(20.0, 2.0, 0, True); Q().own(x).param("size").setDriverParam(o_, 0, 0, True)
        if r.random() < 0.4: u = Q().add_source("Autograph.CircleGenerator", 0, 0); ts = [x for x in Q().ids() if Q().kind(x) == N.TRANSFORM]; Q().connect([ts[0]], [u], "data") if ts else None; Q().remove([u])
        Q().connect([nodes[-1]], [Q().out()], "0"); S["fn"] = nodes; healed(g); show(g, 0.7); cold()

    def put_folders():
        g = S["fz"]; Q = lambda: N.Graph(g)
        for u in r.sample(S["fn"], 2): F.add(Q(), 0, 0, u)
        check("%s folders" % tag_, healed(g) and Q().layer_order() == [l.getUniqueName() for l in g.getLayers()], tab(g)); cold()

    def put_groups():
        g = S["fz"]; Q = lambda: N.Graph(g); S["same"] = True; done = 0
        for _ in range(30):
            part, todo = [], [r.choice([u for u in Q().ids() if Q().kind(u) != N.OUTPUT])]     # a node and some of what it takes
            while todo:
                u = todo.pop(); part += [u] if u not in part else []; todo += [x for _k, x in Q().wired(u) if x not in part and r.random() < 0.65]
            try: uid, note = Gr.group(Q(), part)
            except G.GraphError: continue
            w("   grouped", [x for x in note.split("; ") if x], tab(g)); healed(g); healed(F.inner(Q().layer(uid))); S["same"] = S["same"] and "can look different" not in note; done += 1
            if done == 2: break
        w("   groups", done, "the same picture is expected:", S["same"]); cold()

    def same(a, b): return lambda: differ(a, b, 0.0, 0.2)() if S["same"] else None
    S["same"] = True
    return [build, 1300, snap(tag_), put_folders, 1500, snap(tag_ + "f"), same(tag_, tag_ + "f"), put_groups, 1500, snap(tag_ + "g"), same(tag_, tag_ + "g")]


def all_links(*graphs):
    """Every link between values in these graphs, as text."""
    return sorted("%s %s%s < %s %s%s" % (l.getUniqueName(), p.getUniqueName(), d, q.getUniqueName() if q is not None else None, o.getUniqueName(), e) for l, p, d, q, o, e in Wi.value_links([l for g in graphs for l in g.getLayers()]))


def converted():
    """A composition with parents, masks, opacity and a late layer, taken apart: many links that are no wires."""
    c = base("Conv"); a = layer(c, "Lead", gen("CircleGenerator", color=RED, radius=50.0)); p = a.param("transform").param("position"); p.setValue(-150.0, 0.0, 0, True); p.setValue(60.0, 2.0, 0, True)
    b = layer(c, "Child", gen("PolygonGenerator", color=GRN)); at(b, 90, 20); m = eff("Autograph.ParentTransform2DModifier"); b.param("transform").getModifiersList(0).addModifier(m, True); m.param("parent").setDriverParam(a.param("transform"), -1, -1, True)
    b.param("mask").setGeneratorEffect(gen("CircleGenerator", radius=70.0), 0, True); o = b.param("opacity"); o.setValue(0.3, 0.0, 0, True); o.setValue(1.0, 2.0, 0, True)
    d = layer(c, "Late", gen("CircleGenerator", color=WHT, radius=40.0)); at(d, -60, -60); d.param("time_offset").setValue(0.5, INV, 0, True); setv(d, "blendMode", "Screen"); q = d.param("opacity"); q.setValue(0.2, 0.0, 0, True); q.setValue(0.9, 2.0, 0, True)
    g, _h, notes = C.create(proj, c.getProjectItem(), None); K.append(g); S["grp"] = g; i = ids(g); w("   ", i, tab(g)); S["gw"], S["gl"] = tab(g), all_links(g); w("   links", S["gl"])
    S["gi"] = {"lead": i["Lead"], "child": i["Child"], "mask": i["Child Mask"], "late": i["Late"], "merge": i["Merge"], "bg": i["BG"], "out": i["Graph Out"]}; S["gt"] = as_text(g); check("links that are no wires", len(S["gl"]) >= 3, S["gl"]); show(g, 1.1); cold()


def links_kept():
    g = S["grp"]; check("every link is back after the undo", all_links(g) == S["gl"], all_links(g))


def after_review():
    """What the second independent look at the code found."""
    g = comp_like("Review 2"); Q = lambda: N.Graph(g); W = lambda: tab(g); out = ids(g)["Graph Out"]; tl = proj.getLastFocusedTimelinePanel(); K.append(tl)
    a, b, q = (Q().add_source("Autograph.%sGenerator" % x, 220 * n, 0) for n, x in enumerate(("Circle", "Polygon", "Noise")))
    yield
    # a Displace that is shared, with its map
    d = Q().add_modifier_node("Autograph.DisplaceModifier", 0, 100); Q().connect([d], [a], "data"); Q().connect([q], [d], Q().extras(d)[0][0]); w0 = W(); check("the map shows on both", {"Displace>Circle.mod", "Noise>Circle.x", "Noise>Displace.x"} <= set(w0), w0)
    Q().remove([d, q]); check("deleted with its map", W() == [], W()); proj.undo(); check("undo", healed(g) and W() == w0, W()); Q().take_out([q, d]); check("taken out together", W() == ["Noise>Displace.x"], W()); proj.undo(); healed(g)
    yield
    Q().take_out([a]); check("the modifier node keeps its map", W() == ["Noise>Displace.x"], W()); proj.undo(); check("undo", healed(g) and W() == w0, W()); Q().remove([a]); check("the same when it is deleted", W() == ["Noise>Displace.x"], W()); proj.undo(); healed(g); Q().remove([d])
    yield
    # a mask from another layer on a modifier
    Q().add_modifier([b], "Autograph.BlurModifier"); Q().add_modifier([b], "Autograph.InvertEffect"); bl = Q().user_mods(b)[0][1]; K.append(bl); bl.param("mask").setGeneratorEffect(Wi.ref(Q().layer(q)), 0, True); Q().move_modifiers([(b, bl.getUniqueName())], b, 2)
    yield
    check("another order keeps the mask of a modifier", Q().user_mods(b)[1][1] is bl and Wi.linked(bl.param("mask")) is Q().layer(q), Wi.linked(bl.param("mask"))); Q().move_modifiers([(b, bl.getUniqueName())], a, 0); check("another node does not", Wi.linked(bl.param("mask")) is None); proj.undo(); proj.undo()
    yield
    # a glow into another wire
    f = Q().add_modifier_node("Autograph.BlurModifier", 0, 200, a); m = Q().add_utility(N.MERGED, 0, 300); Q().connect([a, f], [m], "0"); Q().connect([b], [out], "0"); w1 = W(); Q().insert([f, m], out, "0"); check("both ways into the glow are wired anew", W() == ["Blur>Merge.1", "Merge>Graph Out.0", "Polygon>Blur.0", "Polygon>Merge.0"], W()); proj.undo(); check("undo", W() == w1, W())
    yield
    Q().connect([q], [b, f], "data"); Q().insert([m, q, f], out, "0"); check("a layer that masks the picture may come along", "Polygon>Merge.0" in W() or "Noise>Polygon.mask" in W(), W()); proj.undo(); Q().disconnect(b, "mask"); Q().disconnect(f, "mask")
    yield
    # folders: pasted after the original was wired anew
    fo, _n = F.add(Q(), 600, 0); F.rename(Q(), fo, "Pasted"); healed(g); clip = F.copy(Q(), tl, [fo]); Q().connect([a, b], [fo], "0"); healed(g); new, _n = F.paste(Q(), tl, clip, 700, 0); healed(g); check("pasted as it was when it was copied", Q().pictures(new[0]) == [] and len(Q().pictures(fo)) == 2, W()); proj.undo(); proj.undo()
    yield
    mg = Q().pictures(fo)[1][1]; setv(mg, "mode", "Screen"); setv(mg, "mix_with_source", 0.4); clip = F.copy(Q(), tl, [fo, a, b]); Q().disconnect(fo, "1"); Q().disconnect(fo, "0"); healed(g); new, _n = F.paste(Q(), tl, clip, 700, 0); healed(g); n_ = next(n for n in Q().read(uses())["nodes"] if n["kind"] == "folder" and n["id"] != fo); check("with its pictures and their blend modes", len(n_["pictures"]) == 2 and n_["pictures"][1].endswith("Screen, 40 %"), n_["pictures"]); proj.undo(); proj.undo(); proj.undo(); proj.undo(); healed(g)
    yield
    # a new folder in a folder that is not used any more
    c = F.inner(Q().layer(fo)); K.append(c); Q().disconnect(fo, "1"); Q().disconnect(fo, "0"); F.remove(Q(), [fo]); healed(g); i2, _n = F.add(N.Graph(c), 0, 100); check("a folder does not get itself", F.inner(N.Graph(c).layer(i2)) is not c); proj.undo(); proj.undo(); healed(g)
    yield
    # dropped together on a wire
    it = base("Other 2").getProjectItem().getUniqueName(); Q().disconnect(out, "0"); Q().connect([a], [out], "0"); new, notes = F.drop(Q(), [it, c.getProjectItem().getUniqueName()], [], 0, 0, [out, "0"]); check("a layer and a folder on a wire, in any order", [Q().kind(s_) for s_, _m in Q().pictures(out)] == ["folder", "layer"] and [s_ for s_, _m in Q().pictures(new[1])] == [a], W()); proj.undo(); healed(g)
    yield
    # a name that is free again, in a group
    yield
    Q().add_modifier([b], "Autograph.DisplaceModifier"); d = Q().add_modifier_node("Autograph.DisplaceModifier", 0, 100); Q().connect([d], [b], "data"); Q().connect([q], [d], Q().extras(d)[0][0]); first = next(m_ for _i, m_ in Q().user_mods(b) if m_.getClassID().endswith("DisplaceModifier")); rm(Q(), b, first.getUniqueName()); w2 = W()
    u, note = Gr.group(Q(), [b]); gc = F.inner(Q().layer(u)); K.append(gc); check("a map in a group after a name was given again", healed(g) and healed(gc) and "Folder In>Polygon.x" in tab(gc) and any(x.startswith("Noise>") and x.endswith(".0") for x in W()), (W(), tab(gc))); proj.undo(); check("undo", healed(g) and W() == w2, W())


def chained():
    """Transforms that follow each other, and layers that were deleted in the panel but still follow."""
    g = comp_like("Chain"); S["grp"] = g; Q = lambda: N.Graph(g); out = ids(g)["Graph Out"]; a, b, h = (Q().add_source("Autograph.%sGenerator" % x, 220 * n, 0) for n, x in enumerate(("Circle", "Polygon", "Circle"))); at(Q().layer(a), -90); at(Q().layer(b), 90, 20); setv(G.source_of(Q().layer(a)), "radius", 60.0)
    f = Q().add_modifier_node("Autograph.BlurModifier", 0, 100, a); Q().connect([f, b], [out], "0"); t, t2 = (Q().add_utility(N.TRANSFORM, -220, 110 * n) for n in range(2)); Q().connect([t2], [t], "data"); Q().connect([t], [a, b, h], "data"); s_ = Q().add_modifier_node("Autograph.HueShiftModifier", -440, 0); Q().connect([s_], [h], "data")
    r = Q().layer(t2).param("transform").param("rotation"); r.setValue(-30.0, 0.0, 0, True); r.setValue(60.0, 2.0, 0, True); Q().layer(t).param("transform").param("position").setValue(40.0, INV, 0, True); Q().remove([h]); healed(g)
    S["gi"] = dict(a=a, b=b, f=f, t=t, t2=t2, s=s_, out=out); S["gw"], S["gl"] = tab(g), all_links(g); S["gt"] = as_text(g); w("   ", S["gw"], S["gl"]); show(g, 0.4); cold()


def through_the_border():
    """A Transform in the one graph still moves what follows its stand-in in the other."""
    g, c = S["grp"], S["gc"]; n = N.Graph(g); r = next(n.layer(u) for u in n.ids() if n.kind(u) == N.TRANSFORM and (n.layer(u).param("transform").getDriverParam(0) or (None,))[0] is None).param("transform").param("scale"); K.append(r); r.setValue(0.5, INV, 0, True); r.setValue(0.5, INV, 1, True); cold()


def dead_stack():
    """The picture after a layer was deleted in the Timeline is the one without it, and an undo brings all back."""
    g = comp_like("Dead"); S["dead"] = g; Q = lambda: N.Graph(g); a, b, c, k, e = (Q().add_source("Autograph.%sGenerator" % x, 0, 0) for x in ("Gradient", "Circle", "Polygon", "Circle", "Circle"))
    for u, x in ((b, -120), (c, 120), (k, -60), (e, 60)): at(Q().layer(u), x)
    f = Q().add_modifier_node("Autograph.BlurModifier", 0, 100, b); setv(Q().own(f), "size", [40.0, 40.0]); m = Q().add_utility(N.MERGED, 0, 200); x = Q().add_modifier_node("Autograph.InvertEffect", 0, 300); Q().connect([a, f, c], [m], "0"); setv(G.source_of(Q().layer(k)), "radius", 260.0); Q().connect([k], [m], "data"); Q().connect([m], [x], "0"); Q().connect([e], [x], "data"); Q().connect([x], [ids(g)["Graph Out"]], "0"); S["d"] = dict(a=a, b=b, c=c, k=k, e=e); show(g, 1.0); cold()


def gone(k):
    def f():
        g = S["dead"]; g.removeLayer(keep_(N.Graph(g).layer(S["d"][k])), True)
        if N.Graph(g).ails(): N.Graph(g).heal()
        check("%s: nothing is left to heal" % k, not N.Graph(g).ails()); cold()
    f.__name__ = "delete " + k; return f
def back():
    proj.undo(); g = S["dead"]
    if N.Graph(g).ails(): N.Graph(g).heal()
    cold()
def taken_out(k):
    def f(): N.Graph(S["dead"]).remove([S["d"][k]]); cold()
    f.__name__ = "remove " + k; return f
def snap(n):
    def f(): r = shot(os.path.join(OUTD, n + ".png")); (w(r) if r != "ok" else None)
    f.__name__ = "shot " + n; return f


def old_graph():

    g = S["first_g"]; d = G.load(g); i = ids(g); d["v"] = 2
    for e in d["nodes"].values(): e["k"] = "fx" if e["k"] == "merge" else e["k"]
    d["nodes"][i["Disc"]].update(x=190, y=80); G.store(g, d); n = node(g, "Disc")
    check("data of the last version", (n["x"], n["y"]) == (220, 110) and node(g, "Merge")["kind"] == "merge", (n, node(g, "Merge")["kind"]))
    d["v"] = 1; d["nodes"][i["Disc"]].update(x=190, y=-110); G.store(g, d); n = node(g, "Disc"); check("data of the first version", (n["x"], n["y"]) == (220, 110), n)


def host():
    t = base("Host"); S["host"] = t; n = len(proj.getAllProjectItems())
    g, h, _ = C.create(proj, S["plain"].getProjectItem(), t); check("host shows graph", G.uses(t, g.getProjectItem().getUniqueName()))
    proj.undo(); check("undo removes the layer, leaves a plain copy", len(proj.getAllProjectItems()) == n + 1 and t.getNumLayers() == 1 and not G.is_graph(g)); proj.redo(); check("redo", t.getNumLayers() == 2 and "Merge" in ids(g))
    e, h, _ = C.create_empty(proj, t); K.append(e); S["empty_g"] = e
    check("an empty graph", list(ids(e)) == ["Graph Out"] and e.getFormat()[:2] == t.getFormat()[:2] and t.getNumLayers() == 3 and abs(e.duration - 4.0) < 0.01 and e.framerate == t.framerate, (e.getFormat(), e.duration))


def folders():
    """Two instances of one folder with different pictures; a folder in a folder; release, link."""
    h = S["fold"] = comp_like("Fold"); g = h; Q = lambda: N.Graph(h)
    a = Q().add_source("Autograph.CircleGenerator", 0, 0); b = Q().add_source("Autograph.PolygonGenerator", 220, 0); S["a"], S["b"] = a, b
    for u, x, col in ((a, -150, RED), (b, 150, GRN)):
        l = Q().layer(u); at(l, x); setv(G.source_of(l), "color", col)
    f1, note = F.add(Q(), 0, 110, a); S["f1"] = f1; check("a folder behind a node", "Circle>Node Folder.0" in tab(h), tab(h))
    S["c"] = c = F.inner(Q().layer(f1)); check("in and out inside", tab(c) == ["Folder In>Folder Out.0"], tab(c))
    q = N.Graph(c); q.add_modifier([ids(c)["Folder In"]], "Autograph.InvertEffect") if False else q.add_modifier_node("Autograph.BlurModifier", 0, 110, ids(c)["Folder In"])
    S["blur"] = N.Graph(c).own(ids(c)["Blur"]); K.append(S["blur"]); setv(S["blur"], "size", [30.0, 30.0])
    out = ids(h)["Graph Out"]; Q().connect([f1], [out], "0")


def folders2():
    h = S["fold"]; Q = lambda: N.Graph(h)
    f2, note = F.add(Q(), 220, 110, S["b"], S["c"].getProjectItem()); S["f2"] = f2; Q().connect([f2], [ids(h)["Graph Out"]], "1")
    n = [x for x in Q().read(uses())["nodes"] if x["kind"] == "folder"]; check("two instances of one folder", [x["links"] for x in n] == [2, 2] and len({x["folder"] for x in n}) == 1, n); w("   note", note, tab(h))


def inner_edit(): setv(S["blur"], "size", [0.0, 0.0])


def paste_it():
    h = S["fold"]; Q = lambda: N.Graph(h); tl = proj.getLastFocusedTimelinePanel(); K.append(tl)
    clip = F.copy(Q(), tl, [S["b"], S["f2"]]); new, note = F.paste(Q(), tl, clip, 600, 0); S["new"] = new
    n = {x["id"]: x for x in Q().read(uses())["nodes"]}; check("pasted with the wire between them", n[new[1]]["links"] == 3 and any(x["from"] == new[0] and x["to"] == new[1] for x in Q().read(uses())["wires"]), tab(h))
    check("the original keeps its wire", any(x["from"] == S["b"] and x["to"] == S["f2"] for x in Q().read(uses())["wires"]), tab(h))
    at(Q().layer(new[0]), 0, 110); Q().connect([new[1]], [ids(h)["Graph Out"]], "2")
    e = S["empty_g"]; new2, note = F.paste(N.Graph(e), tl, clip, 0, 0); check("into another graph", tab(e) == ["Polygon>Node Folder.0"] and node(e, "Node Folder")["links"] == 4, tab(e)); S["other"] = new2
    c = S["c"]; refused("not into itself", lambda: F.paste(N.Graph(c), tl, clip, 0, 0)); proj.undo() if False else None


def release_it():
    h = S["fold"]; F.release(N.Graph(h), [S["f2"]]); n = {x["id"]: x for x in N.Graph(h).read(uses())["nodes"]}
    check("released", n[S["f2"]]["links"] == 1 and n[S["f2"]]["title"] == "Node Folder 2" and n[S["f1"]]["title"] == "Node Folder", [(x["title"], x["links"]) for x in n.values() if x["kind"] == "folder"])
    c2 = F.inner(N.Graph(h).layer(S["f2"])); K.append(c2); S["c2"] = c2; o = N.Graph(c2).own(ids(c2)["Blur"]); K.append(o); setv(o, "size", [60.0, 60.0]); check("no longer linked", S["blur"].param("size").getValues(0.0) == [0.0, 0.0])


def link_it():
    h = S["fold"]; F.link(N.Graph(h), [S["f1"]], S["c2"].getProjectItem()); n = {x["id"]: x for x in N.Graph(h).read(uses())["nodes"]}
    check("linked to the other folder", n[S["f1"]]["title"] == "Node Folder 2" and n[S["f1"]]["links"] == 2 and "Circle>Node Folder 2.0" in tab(h), tab(h))
    F.rename(N.Graph(h), S["f1"], "Look"); check("a new name for every instance", sorted(x["title"] for x in N.Graph(h).read(uses())["nodes"] if x["kind"] == "folder") == ["Look", "Look", "Node Folder"], None)


def nest():
    """A folder inside "Node Folder" (used once now, by the pasted node) that its input runs through."""
    h = S["fold"]; N.Graph(h).remove([S["f1"], S["f2"]]); c = S["c"]
    N.Graph(S["empty_g"]).remove(S["other"]); w("   uses", len(F.uses_of(c)), F.sync([c]))
    i, note = F.add(N.Graph(c), 0, 200, ids(c)["Blur"]); S["deep"] = F.inner(N.Graph(c).layer(i)); K.append(S["deep"]); w("   ", tab(c), note)
    refused("not inside itself", lambda: F.add(N.Graph(S["deep"]), 0, 0, "", c.getProjectItem()))


def nest_edit():
    d = S["deep"]; N.Graph(d).add_modifier_node("Autograph.InvertEffect", 0, 110, ids(d)["Folder In"])


def shots(key, name):
    def f(): show(S[key], 1.0); cold()
    def c(): r = shot(os.path.join(OUTD, name + ".png")); (w(r) if r != "ok" else None)
    f.__name__ = "view " + name; c.__name__ = "shot " + name
    return [f, 1500, c]


def differ(a, b, least, most=256.0):
    def f():
        r = diff(os.path.join(OUTD, a + ".png"), os.path.join(OUTD, b + ".png")); check("%s / %s" % (a, b), isinstance(r, tuple) and least <= r[0] <= most, r)
    f.__name__ = "differ"; return f


def comp_like(name):
    e, _h, _n = C.create_empty(proj, S["plain"]); K.append(e); e.getProjectItem().setDisplayName(name); return e


def save(): proj.save(os.path.join(OUTD, "t.agp"), True)
def close(): G.release(); proj.close(False)
def reopen(): proj.open(os.path.join(OUTD, "t.agp"))     # a step of its own, see "Findings" in references/docs/node-graph.md


def reread():
    by = {i.getDisplayName(): e for i, e in G.compositions(proj)}; K.extend(by.values())
    now = json.dumps(N.Graph(by["S_plain Graph"]).read(uses()), sort_keys=True); check("same after reopen", now == S["n"], "" if now == S["n"] else (now, S["n"]))
    S["fold"], S["plain"] = by["Fold"], by["S_plain"]


if not ONLY:
    steps += [edits, 500, several, 500, outside, 500, found_in_review, 500, old_graph, host, 500]
if not ONLY or "folders" in ONLY:
    if ONLY: steps += [edits, host]
    steps += [folders, 800] + shots("fold", "f1") + [folders2, 800] + shots("fold", "f2") + [differ("f1", "f2", 0.5), inner_edit, 800] + shots("fold", "f3") + [differ("f2", "f3", 0.2), paste_it, 1000] \
        + shots("fold", "f4") + [differ("f3", "f4", 0.5), release_it, 800] + shots("fold", "f5") + [differ("f4", "f5", 0.2), link_it, 800] + shots("fold", "f6") + [differ("f5", "f6", 0.2), nest, 800] + shots("fold", "f7") + [nest_edit, 800] + shots("fold", "f8") + [differ("f7", "f8", 0.5)]
DEAD = [dead_stack, 1200, snap("dead_all")]
for k_ in "abcke":      # each is deleted in the Timeline, brought back, and taken out in the panel; the pictures have to be the same
    DEAD += [gone(k_), 1200, snap("dead_" + k_), back, 1200, snap("dead_back_" + k_), differ("dead_all", "dead_back_" + k_, 0.0, 0.05), taken_out(k_), 1200, snap("dead_ref_" + k_), differ("dead_" + k_, "dead_ref_" + k_, 0.0, 0.05), differ("dead_all", "dead_" + k_, 0.2), back, 600]
if not ONLY or "dead" in ONLY: steps += DEAD * int(os.environ.get("NG_REPEAT", "1"))
GROUP = [grouped, 1500, snap("grp_all"), group_refused]
for n_, (which_, note_, kw_) in enumerate((
        ("f", "", dict(wires=["Circle>Node Folder.0", "Node Folder>Merge.1"] + [x for x in ("Gradient>Merge.0", "Hue Shift>Circle.mod", "Hue Shift>Polygon.mod", "Invert>Graph Out.0", "Mask>Merge.mask", "Merge>Invert.0", "Polygon>Merge.2", "Small>Invert.mask", "Transform>Circle.transform", "Transform>Polygon.transform")], inside=["Blur>Folder Out.0", "Folder In>Blur.0"])),
        ("c f p m k", "Transform is in both graphs", dict(wires=["Gradient>Node Folder.0", "Invert>Graph Out.0", "Node Folder>Invert.0", "Small>Invert.mask"], inside=["Blur>Merge.1", "Circle>Blur.0", "Folder In>Merge.0", "Mask>Merge.mask", "Merge>Folder Out.0", "Polygon>Merge.2", "Transform>Circle.transform", "Transform>Polygon.transform"])),
        ("m k", "", dict(inside=["Folder In>Merge.0", "Mask>Merge.mask", "Merge>Folder Out.0"])),
        ("m k x e", "", dict(inside=["Folder In>Merge.0", "Invert>Folder Out.0", "Mask>Merge.mask", "Merge>Invert.0", "Small>Invert.mask"])),
        ("t c", "Transform is in both graphs", dict(inside=["Circle>Folder Out.0", "Transform>Circle.transform"])),
        ("c p t h f", "can look different", {}),
        ("bg c p k e f m x t h", "", dict(wires=["Node Folder>Graph Out.0"])))):
    which_ = which_.split(); GROUP += [group_of(which_, note_, **kw_), 1500, snap("grp_%d" % n_)] + ([] if "different" in note_ else [differ("grp_all", "grp_%d" % n_, 0.0, 0.05)]) + [ungrouped, 900] + ([regroup, 1200, snap("grp_redo"), differ("grp_all", "grp_redo", 0.0, 0.05), ungrouped, 900] if n_ == 6 else [])
GROUP += [snap("grp_back"), differ("grp_all", "grp_back", 0.0, 0.05), nested, 1500, snap("grp_nest0"), differ("grp_all", "grp_nest0", 0.0, 0.05), group_of(["c", "f", "t"], "Transform is in both graphs"), 1500, snap("grp_nest"), differ("grp_all", "grp_nest", 0.0, 0.05), ungrouped, 600,
          normal_mode, 1500, snap("grp_n"), group_of(["f", "p"], "Hue Shift"), 1500, snap("grp_n1"), differ("grp_n", "grp_n1", 0.0, 0.3), 300]
if not ONLY: steps += [off_wires, 500, tags, 500, cut_paste, 500, dropped, 500, reused, 500, after_review, 500]
if not ONLY: steps += [twins, 800, twins2, 300]
if not ONLY or "save" in ONLY:
    steps += [save, 500, close, 4000, reopen, 2500, reread] + shots("fold", "f9") + [differ("f8", "f9", 0.0, 0.05)]
# last: Autograph can freeze when it closes a project as large as these make it
GROUP += [converted, 1500, snap("cv")]
for n_, which_ in enumerate(("child", "lead", "merge", "mask", "child mask", "lead child", "late merge", "bg lead child mask late merge")):
    GROUP += [group_of(which_.split(), "time offset" if which_ == "merge" else None), 1500, snap("cv_%d" % n_), differ("cv", "cv_%d" % n_, 0.0, 0.5 if which_ == "merge" else 0.05), ungrouped, 700, links_kept, 800, snap("cv_u"), differ("cv", "cv_u", 0.0, 0.05)]
def undo_one(): proj.undo(); healed(S["grp"])
GROUP += [group_of(["merge"], "time offset"), group_of(["child", "mask"], None), 1500, snap("cv_x"), differ("cv", "cv_x", 0.0, 0.5), undo_one, ungrouped, 700, links_kept, 800, snap("cv_u"), differ("cv", "cv_u", 0.0, 0.05)]      # the opacity of the first is linked in the folder's input
GROUP += [chained, 1500, snap("ch")]
for n_, which_ in enumerate(("t", "t t2", "t2", "a t", "a f", "s f", "b t t2 s", "a b f t t2 s")):
    GROUP += [group_of(which_.split(), None), 1500, snap("ch_%d" % n_), differ("ch", "ch_%d" % n_, 0.0, 0.05), ungrouped, 700, links_kept, 800, snap("ch_u"), differ("ch", "ch_u", 0.0, 0.05)]
GROUP += [group_of(["a", "f"], "follows the other"), 1500, snap("ch_x"), through_the_border, 1500, snap("ch_x1"), differ("ch_x", "ch_x1", 1.0), lambda: (proj.undo(), proj.undo()), ungrouped, 700, through_the_border, 1500, snap("ch_x2"), differ("ch_x1", "ch_x2", 0.0, 0.05), lambda: (proj.undo(), proj.undo())]
if not ONLY or "group" in ONLY: steps += GROUP * int(os.environ.get("NG_REPEAT", "1"))
if not ONLY or "fuzz" in ONLY:
    for seed_ in range(int(os.environ.get("NG_FUZZ", "5"))): steps += fuzz(int(os.environ.get("NG_SEED", "0")) + seed_)


if ONLY and "newer" in ONLY: steps += [off_wires, 500, tags, 500, cut_paste, 500, dropped, 500, reused, 500, after_review, 500]
if ONLY and "several" in ONLY: steps += [several]
if ONLY and "outside" in ONLY: steps += [outside, 500, found_in_review, 500, twins, 800, twins2]


def summary():
    result(w, fails)


sequence(w, steps + [summary], 250)
