"""Test of what was added after release 0.1.0, and of the ten faults the code review of
2026-12-07 found: the Presets panel (categories, favourites, folders, using a preset), layer
presets from the Outliner, the Outliner's switch drags and guide layers, the Render Queue's
file-name tokens and export folders relative to the project file, output presets sent to a
hidden Render Queue, the parenting module (New Parent, staged 2D / 3D switches), the safe
write of the preset files, and two rules of the public folder (sizes follow the UI scale, no
comment points outside the folder).

It drives the backends directly (what the QML calls), so it does not judge how anything feels
under a mouse. The preset stores are pointed at files of its own, so the user's presets are
not touched; it saves a project into its output folder (relative folders need a project file).

Run: tools\\test-new-features.ps1. Output: probes/out/new_features (report.json)."""
import json
import os
import re
import shutil
import sys
import time
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QMetaObject, QTimer, QUrl, Q_ARG
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or ".", "new_features")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
OUT_FWD = OUT.replace(os.sep, "/")
PROJECT_FILE = OUT_FWD + "/new_features.agp"
INV = Autograph.KeyFrame.InvalidTime
LABELS = ["Attributes", "Outliner", "Render Queue", "Presets"]

report = {"steps": [], "errors": [], "checks": {}}
K = []          # everything made through the API stays referenced
S = {"messages": []}


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def step(t):
    report["steps"].append(t)
    flush()


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": str(detail)[:900]}
    if not ok:
        report["errors"].append("CHECK FAILED %s: %s" % (name, str(detail)[:900]))
    flush()


def all_items():
    out = []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        stack = [root] if root is not None else []
        while stack:
            it = stack.pop()
            K.append(it)
            out.append(it)
            try:
                stack.extend(it.childItems())
            except Exception:
                pass
    return out


def find(object_name):
    for it in all_items():
        if it.objectName() == object_name:
            return it
    return None


def clickable(it):
    while it is not None:
        if it.metaObject().indexOfMethod("click()") >= 0:
            return it
        it = it.parentItem()
    return None


_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function toggle(label) {
        out = "not found"
        function walk(m, inside) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.checkable) {
                    e.toggle()
                    out = "toggled in: " + inside
                    return true
                }
                if (e.entries && e.entries.length && walk(e, "" + e.text))
                    return true
            }
            return false
        }
        try { walk(button.model, "") } catch (e) { out = "ERR " + e }
    }
}
"""


def menu_toggle(label):
    """Toggle a panel's entry in the Panels menu (the plugin's sit in a sub-menu)."""
    btn = None
    for it in all_items():
        try:
            if it.property("text") == "Panels" and it.isVisible():
                c = clickable(it)
                if c is not None and c.metaObject().className().startswith("MenuBarButton"):
                    btn = c
                    break
        except Exception:
            pass
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(_MENU_HELPER), QUrl("test_new_features_menu.qml"))
    helper = comp.create()
    K.extend([comp, helper])
    helper.setProperty("button", btn)
    QMetaObject.invokeMethod(helper, "toggle", Q_ARG("QVariant", label))
    return str(helper.property("out"))


def panels_now():
    return [p.displayName for p in Autograph.app.getActiveProject().getPanels()]


def mod(name):
    """One of the plugin's modules (they are imported by its init.py under these names)."""
    return sys.modules[name]


def backend(kind):
    return mod("ap_live").get(kind)


def poll(b, times=1):
    """A backend's poll, also while its panel is a hidden tab (a hidden panel does not poll on
    its own, and only one of the four panels can be in front)."""
    for _ in range(times):
        b._poll_impl()


def msgs_since(n):
    return S["messages"][n:]


def layer(name):
    """An Outliner layer entry (name, uid, layer) by display name."""
    ol = backend("outliner")
    return next((x for x in ol._layers if x.name == name), None)


def new_layer(comp, name):
    x = Autograph.Layer2D()
    comp.addLayer(x, True)
    x.setDisplayName(name)
    K.append(x)
    return x


# ---------------------------------------------------------------------------------------------

def s_setup():
    proj = Autograph.app.getActiveProject()
    K.append(proj)
    S["proj"] = proj
    # the preset stores read and write files of the test from here on
    mod("ap_presets").shared().use_file(os.path.join(OUT, "presets.json"))
    mod("rq_presets").shared().use_file(os.path.join(OUT, "render_presets.json"))
    mod("pp_library").shared().use_file(os.path.join(OUT, "library.json"))
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    comp.duration = 2.0
    K.append(comp)
    S["comp"] = comp
    # bottom to top; the Outliner lists the top one first
    for name in ("SwitchChild", "SwitchParent", "Child", "Parent", "N2", "N1", "G", "Plate"):
        S[name] = new_layer(comp, name)
    gen = Autograph.Effect("Autograph.ConstantGenerator")
    S["Plate"].param("source").setGeneratorEffect(gen, 0, True)
    K.append(gen)
    tl = proj.getLastFocusedTimelinePanel()
    K.append(tl)
    S["tl"] = tl
    tl.activeComposition = comp
    step("scene built; panels: %s" % panels_now())


def open_next():
    """Open the next of the panels that is not in the layout yet (one per step)."""
    have = panels_now()
    for label in LABELS:
        if label not in have:
            step("Panels menu, %s: %s" % (label, menu_toggle(label)))
            return


def s_ready():
    have = panels_now()
    found = {k: backend(k) is not None for k in ("attributes", "outliner", "render queue", "presets")}
    check("panels_open", all(label in have for label in LABELS) and all(found.values()), "%s %s" % (have, found))
    for kind in ("outliner", "render queue", "presets"):
        b = backend(kind)
        b.message.connect(S["messages"].append)
        K.append(b)
    S["tl"].activeComposition = S["comp"]
    poll(backend("outliner"), 3)
    names = [x.name for x in backend("outliner")._layers]
    check("outliner_shows_layers", all(n in names for n in ("Plate", "G", "N1", "N2", "Parent", "Child")), names)


def s_files():
    """The preset files survive a write that fails (finding: an emptied presets file)."""
    write = mod("ap_files").write_json
    path = os.path.join(OUT, "safe.json")
    write(path, {"a": 1})
    try:
        write(path, {"a": {1, 2}})      # a set cannot be written as JSON
        raised = False
    except TypeError:
        raised = True
    left = [f for f in os.listdir(OUT) if f.endswith(".tmp")]
    check("failed_write_keeps_file", raised and json.load(open(path, encoding="utf-8")) == {"a": 1} and not left,
          "raised %s, file %s, temporary files %s" % (raised, open(path, encoding="utf-8").read(), left))
    store = mod("ap_presets").shared()
    good = store.add("item:Layer2D", "Good", "", {"cls": "Layer2D", "name": "Good"}, "layer")
    bad = store.add("item:Layer2D", "Bad", "", {"cls": "Layer2D", "oops": {1, 2}}, "layer")
    on_disk = [p["name"] for p in json.load(open(os.path.join(OUT, "presets.json"), encoding="utf-8"))["presets"]]
    again = store.add("item:Layer2D", "Good 2", "", {"cls": "Layer2D", "name": "Good 2"}, "layer")
    names = [p["name"] for p in store.all()]
    check("bad_preset_does_not_poison_store", good and not bad and on_disk == ["Good"] and again and names == ["Good", "Good 2"],
          "good %s bad %s on disk %s again %s now %s" % (good, bad, on_disk, again, names))
    store.remove(good)
    store.remove(again)


def flags():
    """{layer name: (visible, guide)} of the three switch layers."""
    olm = mod("ol_backend")
    out = {}
    for n in ("G", "N1", "N2"):
        x = S[n]
        g = olm._guide_param(x)
        out[n] = (bool(olm._val(x.param(olm.FLAGS["visible"]), False)), bool(olm._val(g, False)) if g is not None else None)
    return out


def s_outliner_switches():
    """Guide layers and the drag over the eye switches (finding: the drag copied the pressed
    layer's guide state onto every layer it reached)."""
    ol = backend("outliner")
    ol.clearSelection()
    poll(ol)
    start = flags()
    made = ol.flagPaintBegin(layer("G").uid, "visible", False, True)     # Alt: a guide layer
    ol.flagPaintEnd()
    poll(ol)
    after_alt = flags()
    check("alt_makes_guide_layer", made and after_alt["G"] == (True, True) and after_alt["N1"] == start["N1"],
          "before %s after %s" % (start, after_alt))
    rows = ol._rows.rows
    index = {r.static.get("uid"): i for i, r in enumerate(rows) if r.kind == "layer"}
    first, last = index[layer("G").uid], index[layer("N2").uid]
    ol.flagPaintBegin(layer("G").uid, "visible", False, False)           # a plain press on the guide layer's eye...
    ol.flagPaintRange(first, last)                                       # ...dragged over N1 and N2
    ol.flagPaintEnd()
    poll(ol)
    hidden = flags()
    check("eye_drag_hides_and_keeps_guides", hidden == {"G": (False, True), "N1": (False, False), "N2": (False, False)},
          "rows %d..%d: %s" % (first, last, hidden))
    ol.flagPaintBegin(layer("N1").uid, "visible", False, False)          # and from a normal layer over the guide layer
    ol.flagPaintRange(first, last)
    ol.flagPaintEnd()
    poll(ol)
    shown = flags()
    check("eye_drag_shows_and_keeps_guides", shown == {"G": (True, True), "N1": (True, False), "N2": (True, False)}, shown)


def s_layer_preset():
    """The Outliner's "Save as Layer Preset"."""
    ol = backend("outliner")
    n = len(S["messages"])
    name = ol.saveLayerPreset(layer("Plate").uid, "Test Plate")
    store = mod("ap_presets").shared()
    mine = [p for p in store.all() if p["name"] == "Test Plate"]
    check("layer_preset_saved", name == "Test Plate" and len(mine) == 1 and mine[0].get("kind") == "layer"
          and mine[0]["key"] == "item:Layer2D" and isinstance(mine[0]["data"], dict),
          "name %r, presets %s, messages %s" % (name, [(p["name"], p.get("kind"), p["key"]) for p in store.all()], msgs_since(n)))
    S["preset_ref"] = "a:%d" % mine[0]["id"] if mine else ""


def item_names(pp):
    return [dict(r["state"])["name"] for r in pp.debugItems()]


def show_folder(pp, key):
    pp.selectFolder(pp.uidOfKey(key))
    poll(pp)
    return item_names(pp)


def s_presets_panel():
    """The Presets panel: categories, the list, favourites, a folder of the user's, the
    filter, duplicate and delete."""
    pp = backend("presets")
    poll(pp, 2)
    ref = S["preset_ref"]
    keys = [r.get("key") for r in pp.debugTree()]
    check("presets_categories", all(k in keys for k in ("cat:render", "cat:layer", "all:render", "all:layer", "fav:layer")), keys)
    in_all = show_folder(pp, "all:layer")
    renders = show_folder(pp, "all:render")
    check("presets_listed", "Test Plate" in in_all and len(renders) >= 1 and pp.presetCount == len(in_all) + len(renders),
          "layers %s, output presets %d, count %d" % (in_all, len(renders), pp.presetCount))
    show_folder(pp, "all:layer")
    pp.toggleFav(pp.uidOfRef(ref))
    fav = show_folder(pp, "fav:layer")
    check("presets_favourite", mod("pp_library").shared().is_fav(ref) and fav == ["Test Plate"], fav)
    fid = pp.newFolderIn("layer")
    took = pp.dropOnFolder(pp.uidOfKey("folder:%d" % fid), ref)
    wrong = pp.dropOnFolder(pp.uidOfKey("folder:%d" % fid), "r:" + mod("rq_presets").shared().names()[0])
    in_folder = show_folder(pp, "folder:%d" % fid)
    check("presets_user_folder", fid and took == 1 and wrong == 0 and in_folder == ["Test Plate"],
          "folder %s took %s, another category %s, holds %s" % (fid, took, wrong, in_folder))
    show_folder(pp, "all:layer")
    pp.setFilter("no such preset")
    poll(pp)
    none = item_names(pp)
    pp.setFilter("plate")
    poll(pp)
    some = item_names(pp)
    pp.setFilter("")
    poll(pp)
    check("presets_filter", none == [] and some == ["Test Plate"], "%s / %s" % (none, some))
    pp.selectItem(pp.uidOfRef(ref), False, False)
    copies = pp.duplicateSelected()
    poll(pp)
    after_copy = show_folder(pp, "all:layer")
    gone = pp.deleteSelected()        # the copy is what is selected now
    poll(pp)
    after_delete = show_folder(pp, "all:layer")
    check("presets_duplicate_and_delete", copies == 1 and len(after_copy) == 2 and gone == 1 and after_delete == ["Test Plate"],
          "copied %s -> %s, deleted %s -> %s" % (copies, after_copy, gone, after_delete))


def s_presets_busy():
    """The Presets panel does not read anything while a staged 2D / 3D switch runs (finding)."""
    pp = backend("presets")
    par = mod("ap_parent")
    poll(pp)
    ver = pp._ver
    par.PENDING["__test__"] = time.monotonic() + 30.0
    try:
        pp._filter = "typed while busy"
        poll(pp)
        paused = pp._ver == ver and par.busy()
    finally:
        par.PENDING.pop("__test__", None)
    poll(pp)
    resumed = pp._ver != ver and not par.busy()
    pp._filter = ""
    poll(pp)
    check("presets_pause_during_staged_switch", paused and resumed, "paused %s, resumed %s" % (paused, resumed))


def s_use_layer_preset():
    """A double click on a layer preset: a new layer on top of the open composition."""
    pp = backend("presets")
    comp = S["comp"]
    S["tl"].activeComposition = comp
    show_folder(pp, "all:layer")
    before = comp.getNumLayers()
    n = len(S["messages"])
    uid = pp.uidOfRef(S["preset_ref"])
    pp.selectItem(uid, False, False)
    pp.activate(uid)
    layers = comp.getLayers()
    K.extend(layers)
    top = layers[-1]
    gen = None
    try:
        gen = top.param("source").getGeneratorEffect(0)
        K.append(gen)
    except Exception:
        pass
    said = msgs_since(n)
    check("layer_preset_makes_layer", comp.getNumLayers() == before + 1 and top.getDisplayName() == "Plate" and gen is not None
          and any("added to" in m for m in said),
          "layers %d -> %d, top %r, generator %s, messages %s" % (before, comp.getNumLayers(), top.getDisplayName(), gen is not None, said))


def s_save_project():
    """Relative export folders count from the project file: the project needs one."""
    S["proj"].save(PROJECT_FILE, False)
    path = (S["proj"].getProjectFilePath() or "").replace("\\", "/")
    check("project_saved", os.path.exists(PROJECT_FILE) and path.lower() == PROJECT_FILE.lower(), path)


def s_rq_entry():
    rq = backend("render queue")
    S["tl"].activeComposition = S["comp"]
    poll(rq)
    rq.clearSelection()
    rq.addEntry()
    poll(rq)
    entry = rq._comps[-1] if rq._comps else None
    check("render_entry_added", entry is not None and len(entry.outs) >= 1 and entry.outs[0].node is not None,
          "entries %d, outputs %s, node %s" % (len(rq._comps), len(entry.outs) if entry else None, entry.outs[0].node is not None if entry and entry.outs else None))
    S["entry"] = entry


def s_rq_tokens():
    """File-name tokens put in at the text cursor (finding: after a token that is replaced by
    its value at once, the cursor stood inside that value)."""
    rq = backend("render queue")
    out = S["entry"].outs[0]
    rq.select(out.uid, False, False)
    poll(rq)
    rq.setFileName("shot_")
    poll(rq)
    tokens = [t["arg"] for t in rq.nameTokens()]
    field = find("rqDetailFileName")
    if field is None:
        check("name_token_cursor", False, "the File Name field was not found")
        return
    K.append(field)
    start = field.property("text")
    QMetaObject.invokeMethod(field, "addToken", Q_ARG("QVariant", "$date"), Q_ARG("QVariant", [5, 5]))
    first, cursor = field.property("text"), int(field.property("cursorPosition"))
    QMetaObject.invokeMethod(field, "addToken", Q_ARG("QVariant", "$time"), Q_ARG("QVariant", [cursor, cursor]))
    second, cursor2 = field.property("text"), int(field.property("cursorPosition"))
    check("name_token_cursor", start == "shot_" and re.fullmatch(r"shot_\d{4}-\d{2}-\d{2}", first or "") is not None and cursor == len(first)
          and re.fullmatch(r"shot_\d{4}-\d{2}-\d{2}\d{4}", second or "") is not None and cursor2 == len(second) and "$date" in tokens,
          "start %r, after $date %r (cursor %d), after $time %r (cursor %d)" % (start, first, cursor, second, cursor2))
    QMetaObject.invokeMethod(field, "addToken", Q_ARG("QVariant", "$width"), Q_ARG("QVariant", [0, 0]))     # at the very start
    third, cursor3 = field.property("text"), int(field.property("cursorPosition"))
    check("name_token_at_start", (third or "").endswith(second or "?") and cursor3 == len(third) - len(second) and cursor3 > 0,
          "%r (cursor %d)" % (third, cursor3))


def s_rq_relative():
    """Export folders relative to the project file (findings: Make Absolute did nothing for an
    output that shows its entry's folder; an output forgot its folder while it had no node)."""
    rq = backend("render queue")
    entry = S["entry"]
    out = entry.outs[0]
    norm = mod("rq_backend")._norm
    rq.select(entry.uid, False, False)
    poll(rq)
    rq.setPath("./renders")
    poll(rq)
    d = dict(rq._detail)
    check("relative_folder_on_entry", entry.rel == "./renders" and d.get("path") == "./renders" and d.get("pathRelative")
          and norm(d.get("pathFull") or "") == norm(OUT_FWD + "/renders"), "rel %r, detail %s" % (entry.rel, {k: d.get(k) for k in ("path", "pathFull", "pathRelative")}))
    rq.select(out.uid, False, False)
    poll(rq)
    shown = dict(rq._detail)
    rq.makePathAbsolute()
    poll(rq)
    absolute = dict(rq._detail)
    check("make_absolute_on_inheriting_output", shown.get("path") == "./renders" and shown.get("pathRelative") and not out.rel
          and not absolute.get("pathRelative") and entry.rel == "" and norm(absolute.get("path") or "") == norm(OUT_FWD + "/renders"),
          "shown %r (relative %s), then %r (relative %s), entry.rel %r" % (shown.get("path"), shown.get("pathRelative"),
                                                                              absolute.get("path"), absolute.get("pathRelative"), entry.rel))
    rq.setPath("./sub")
    poll(rq)
    own = (out.rel, norm(out.rel_abs or ""))
    node = out.node
    out.node = None                 # as while the Render Manager's list is read again
    try:
        rq._sync_relative()
        kept_without_node = out.rel
    finally:
        out.node = node
    poll(rq)
    check("relative_folder_survives_missing_node", own == ("./sub", norm(OUT_FWD + "/sub")) and kept_without_node == "./sub" and out.rel == "./sub"
          and rq._detail.get("path") == "./sub", "set %s, without node %r, after %r, field %r" % (own, kept_without_node, out.rel, rq._detail.get("path")))
    # and it is still forgotten when the folder really is changed somewhere else
    rq._set_dir(out, OUT_FWD + "/elsewhere")
    poll(rq)
    check("relative_folder_dropped_when_changed_elsewhere", out.rel == "" and norm(rq._detail.get("path") or "") == norm(OUT_FWD + "/elsewhere"),
          "rel %r, field %r" % (out.rel, rq._detail.get("path")))


def s_rq_preset_hidden():
    """An output preset double-clicked in the Presets panel while the Render Queue does not
    poll (finding: a bare output was added and the preset was not applied)."""
    rq = backend("render queue")
    pp = backend("presets")
    entry = S["entry"]
    name = mod("rq_presets").shared().names()[0]
    rq.select(entry.uid, False, False)
    poll(rq)
    before = len(entry.outs)
    was = rq._active
    rq._active = False              # a hidden tab
    n = len(S["messages"])
    try:
        show_folder(pp, "all:render")
        uid = pp.uidOfRef("r:" + name)
        pp.selectItem(uid, False, False)
        pp.activate(uid)
    finally:
        rq._active = was
    poll(rq)
    new = entry.outs[before:]
    said = msgs_since(n)
    check("output_preset_reaches_hidden_render_queue", len(entry.outs) == before + 1 and len(new) == 1 and new[0].preset == name
          and any("new output" in m for m in said),
          "preset %r, outputs %d -> %d, preset on the new one %r, messages %s" % (name, before, len(entry.outs), new[0].preset if new else None, said))
    out = new[0] if new else entry.outs[0]
    rq.select(out.uid, False, False)
    poll(rq)
    other = mod("rq_presets").shared().names()[-1]
    done, text = rq.presets_to_selection([other], "replace")
    check("output_preset_replaces_settings", done == 1 and out.preset == other, "%s %r -> %r" % (done, text, out.preset))


def s_parenting():
    """New Parent and Reset Parent of the parenting module, and its rows in the Attributes panel."""
    par = mod("ap_parent")
    comp, child, parent = S["comp"], S["Child"], S["Parent"]
    ok = par.set_new_parent(comp, child, parent)
    real = par.parent_layer(child)
    K.append(real)
    linked = real is not None and real.getUniqueName() == parent.getUniqueName()
    loop = par.set_new_parent(comp, parent, child)       # the parent below its own child: refused
    check("new_parent", ok and linked and par.is_reset(comp, child) and not loop,
          "set %s, follows %s, Reset Parent %s, loop allowed %s" % (ok, real.getDisplayName() if real is not None else None, par.is_reset(comp, child), loop))
    tl = S["tl"]
    tl.activeComposition = comp
    tl.setSelectedRows([tl.getRow(child)])
    ap = backend("attributes")
    poll(ap, 3)
    labels = [r.get("label") for r in ap.debugRows()]
    check("attributes_parenting_rows", all(x in labels for x in ("Inherit Dimension", "Reset Parent", "New Parent")), labels)
    off = par.set_new_parent(comp, child, None)
    check("new_parent_none", off and par.parent_layer(child) is None, "set %s, follows %s" % (off, par.parent_layer(child)))


def s_staged_failure():
    """A staged step that fails tells whoever waits for it (finding: a layer's 2D / 3D switch
    stayed dead after a failed repair of a child). The parent gets a child whose link is said
    to be on the wrong transform, and the step that repairs it is made to fail."""
    par = mod("ap_parent")
    comp, parent, child = S["comp"], S["SwitchParent"], S["SwitchChild"]
    key = par._key(comp)
    k = (key, par._name(parent))
    S["want_key"] = k
    S["real_switch_one"] = par._switch_one

    def failing(*_a, **_k):
        raise RuntimeError("test_new_features: this step fails on purpose")
    par._STALE[(key, par._name(child))] = par._name(parent)
    par._switch_one = failing
    par.switch_dimension(comp, parent, True)
    check("staged_switch_waits_for_repair", k in par._WANT and par.busy(), "waiting %s, busy %s" % (k in par._WANT, par.busy()))


def s_staged_failure_check():
    par = mod("ap_parent")
    par._switch_one = S["real_switch_one"]
    k = S["want_key"]
    comp, parent = S["comp"], S["SwitchParent"]
    released = k not in par._WANT
    check("failed_repair_releases_the_switch", released and not par.busy(),
          "wish dropped %s, busy %s (the plugin's log holds the deliberate failure)" % (released, par.busy()))
    # and the switch works again afterwards (it may be staged: looked at in the next step)
    par._STALE.clear()
    par.switch_dimension(comp, parent, True)


def s_staged_after():
    par = mod("ap_parent")
    check("switch_works_after_failed_repair", par.is3d(S["SwitchParent"]) and S["want_key"] not in par._WANT,
          "3D %s, still waiting %s" % (par.is3d(S["SwitchParent"]), S["want_key"] in par._WANT))


def s_static():
    """Two rules of the public folder: plain pixel sizes are multiplied by the UI scale, and
    nothing in it points at a file outside it."""
    root = os.path.dirname(os.path.abspath(mod("ap_live").__file__))       # the plugin's own folder
    props = ("padding|leftPadding|rightPadding|topPadding|bottomPadding|margins|leftMargin|rightMargin|topMargin|bottomMargin|"
             "spacing|rowSpacing|columnSpacing|preferredWidth|preferredHeight|implicitWidth|implicitHeight|radius|pixelSize")
    plain = re.compile(r"^\s*(?:\w+\.)?(?:%s): -?(?:[2-9]|\d\d+)(?:\.\d+)?\s*(?://.*)?$" % props)
    outside = re.compile(r"probes/|designs/|references/|documentation/")
    sizes, paths = [], []
    for folder, _dirs, files in os.walk(root):
        for name in files:
            if not name.endswith((".qml", ".py", ".md")):
                continue
            full = os.path.join(folder, name)
            for i, line in enumerate(open(full, encoding="utf-8").read().split(chr(10))):
                if name.endswith(".qml") and plain.match(line):
                    sizes.append("%s:%d %s" % (name, i + 1, line.strip()))
                if outside.search(line):
                    paths.append("%s:%d %s" % (name, i + 1, line.strip()[:80]))
    check("sizes_follow_ui_scale", not sizes, sizes[:12])
    check("no_paths_outside_the_plugin", not paths, paths[:12])


def s_finish():
    report["messages"] = S["messages"]
    report["finished"] = True
    flush()
    try:
        Autograph.app.getActiveProject().close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(5000, s_setup), (500, open_next), (900, open_next), (900, open_next), (900, open_next), (1500, s_ready),
         (200, s_files), (300, s_outliner_switches), (300, s_layer_preset), (400, s_presets_panel), (300, s_presets_busy),
         (300, s_use_layer_preset), (500, s_save_project), (800, s_rq_entry), (600, s_rq_tokens), (400, s_rq_relative),
         (400, s_rq_preset_hidden), (400, s_parenting), (400, s_staged_failure), (2500, s_staged_failure_check),
         (7000, s_staged_after), (300, s_static), (300, s_finish)]


def run(i=0):
    if i >= len(STEPS):
        return
    delay, fn = STEPS[i]

    def go():
        try:
            fn()
        except Exception:
            report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
            flush()
            if fn is s_finish:
                QCoreApplication.quit()
        run(i + 1)
    QTimer.singleShot(delay, go)


run()
