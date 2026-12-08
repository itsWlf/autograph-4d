"""End-to-end check of the Presets panel, run inside Autograph with --exe_script.

Points the three stores (ap_presets, rq_presets, pp_library) at files in probes/out/presets so
that the user's presets stay untouched, builds a scene (a layer with a Constant generator and a
Blur, a text layer, a second composition), opens the Presets, Attributes, Outliner, Render
Queue and Sources panels, makes presets of every kind (one from the Outliner's menu entry,
effect presets without a stored kind so that the panel has to work it out) and checks:
the folder tree (categories, Favorited, All, the menu's sub-folders only where presets are,
the user's folders: new, nested, renamed, moved, deleted), the list on the right (folders,
filters, favourites, rename, duplicate, delete), navigation, presets used where they belong
(an output preset on the Render Queue's selection, a layer preset in the open composition and
in compositions selected in the Sources panel at top / bottom / a layer number, a modifier
preset onto the value selected in the Attributes panel, the darker drawing of presets that do
not fit, drops onto inputs and among the tags, refusals), a layer preset dropped on the
Outliner, the reordering of tags, and a few real mouse actions (synthetic events): a click on a
folder, on a star, a drag of a preset onto one of the user's folders.
Screenshots and report.json go to probes/out/presets.
"""
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QPointF, Qt, QTimer, Q_ARG, QByteArray, QUrl
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or ".", "presets")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)

report = {"steps": [], "errors": [], "checks": {}}
K = []
S = {}

ROOTS = {"Presets": "presetsRoot", "Attributes": "attributesPanelRoot", "Outliner": "outlinerRoot",
         "Render Queue": "renderQueueRoot", "Sources": "sourcesRoot"}


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def step(t):
    report["steps"].append(t)
    flush()


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": detail}
    if not ok:
        report["errors"].append("CHECK FAILED %s: %s" % (name, detail))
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


def clickable(it):
    while it is not None:
        if it.metaObject().indexOfMethod("click()") >= 0:
            return it
        it = it.parentItem()
    return None


def find(object_name=None, text=None, menu_bar=None):
    for it in all_items():
        if object_name is not None and it.objectName() == object_name:
            return it
        if text is not None:
            try:
                if it.property("text") != text or not it.isVisible():
                    continue
                c = clickable(it)
                is_bar = c is not None and c.metaObject().className().startswith("MenuBarButton")
                if menu_bar is None or menu_bar == is_bar:
                    return it
            except Exception:
                pass
    return None


_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function toggle(label, really) {
        out = "not found"
        function walk(m, inside) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.checkable) {
                    if (really)
                        e.toggle()
                    out = (really ? "toggled in: " : "found in: ") + inside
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


def menu_entry(label, toggle):
    btn = find(text="Panels", menu_bar=True)
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(_MENU_HELPER), QUrl("test_menu_helper.qml"))
    helper = comp.create()
    K.extend([comp, helper])
    helper.setProperty("button", clickable(btn))
    QMetaObject.invokeMethod(helper, "toggle", Q_ARG("QVariant", label), Q_ARG("QVariant", bool(toggle)))
    return str(helper.property("out"))


def panel(label):
    for p in Autograph.app.getActiveProject().getPanels():
        if p.displayName == label:
            K.append(p)
            return p
    return None


def root_item(label):
    return find(object_name=ROOTS[label])


def be(label):
    r = root_item(label)
    return r.property("backend") if r is not None else None


def mouse(win, kind, pos, button, buttons, mods=Qt.NoModifier):
    QCoreApplication.sendEvent(win, QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, mods))


def click(item, x=None, y=None, double=False):
    win = item.window()
    pt = item.mapToScene(QPointF(item.width() / 2 if x is None else x, item.height() / 2 if y is None else y))
    mouse(win, QEvent.MouseButtonPress, pt, Qt.LeftButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)
    if double:
        mouse(win, QEvent.MouseButtonDblClick, pt, Qt.LeftButton, Qt.LeftButton)
        mouse(win, QEvent.MouseButtonRelease, pt, Qt.LeftButton, Qt.NoButton)


def drag(src, dst, steps=8):
    win = src.window()
    a = src.mapToScene(QPointF(src.width() / 3, src.height() / 2))
    b = dst.mapToScene(QPointF(dst.width() / 2, dst.height() / 2))
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, steps + 1):
        p = QPointF(a.x() + (b.x() - a.x()) * k / steps, a.y() + (b.y() - a.y()) * k / steps)
        mouse(win, QEvent.MouseMove, p, Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, b, Qt.LeftButton, Qt.NoButton)


def wait_shown(label):
    """Let the event loop run until the panel is on screen (or give up)."""
    import time
    r = None
    for _ in range(60):
        QCoreApplication.processEvents()
        r = root_item(label)
        if r is not None and r.isVisible() and r.width() > 0:
            return True
        time.sleep(0.02)
    return False


def tab_title(label):
    """The text item of a panel's tab title (an item with that text inside a tab bar)."""
    for it in all_items():
        try:
            if it.property("text") != label or not it.isVisible():
                continue
            x = it
            for _ in range(8):
                x = x.parentItem()
                if x is None:
                    break
                if "Tab" in x.metaObject().className():
                    return it
        except Exception:
            pass
    return None


def front(label):
    """Bring a panel to the front (a hidden panel does not poll, and its items are not on
    screen). All the plugin's panels open as tabs of one narrow container whose tab bar cannot
    show every title, so the container is maximized first (its tab bar is then as wide as the
    window) and the panel's tab title is clicked."""
    r = root_item(label)
    if r is not None and r.isVisible() and r.width() > 0:
        report.setdefault("front", []).append((label, "already"))
        return
    p = panel(label)
    if p is not None and not p.maximized:
        p.maximized = True
        wait_shown("Presets")       # any panel: only the layout has to settle
    tab = tab_title(label)
    if tab is not None:
        click(tab)
    ok = wait_shown(label)
    report.setdefault("front", []).append((label, ok, tab is not None))


def capture(label, name):
    front(label)
    p = panel(label)
    cap = Autograph.app.getActiveProject().screenCapturePanel(p)
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name))
        step("captured " + name)
    else:
        report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))


def pp(show=False):
    """The Presets panel's backend, read again. It refreshes while hidden too; it is shown only
    for screenshots and real mouse events (show=True)."""
    if show:
        front("Presets")
    b = be("Presets")
    b.refreshNow()
    return b


def tree_keys():
    return [r["key"] for r in pp().debugTree()]


def items():
    return [(r["ref"], r["state"]["name"]) for r in pp().debugItems()]


def item_names():
    return [n for _r, n in items()]


def go(key):
    b = pp()
    uid = b.uidOfKey(key)
    if uid < 0:
        raise RuntimeError("no folder " + key)
    b.selectFolder(uid)
    b.refreshNow()


def ref_named(name):
    for r, n in items():
        if n == name:
            return r
    return ""


# ---------------------------------------------------------------- steps

def s_stores():
    """The three stores read and write files of the test's own."""
    import ap_presets
    import pp_library
    import rq_presets
    ap_presets.shared().use_file(os.path.join(OUT, "presets.json"))
    rq_presets.shared().use_file(os.path.join(OUT, "rq_presets.json"))
    pp_library.shared().use_file(os.path.join(OUT, "library.json"))
    S["ap"], S["rq"], S["lib"] = ap_presets.shared(), rq_presets.shared(), pp_library.shared()
    check("stores_isolated", S["ap"].all() == [] and S["lib"].all_folders() == [],
          "%d presets, %d folders" % (len(S["ap"].all()), len(S["lib"].all_folders())))


def s_scene():
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    a = Autograph.Layer2D()
    comp.addLayer(a, True)
    a.setDisplayName("Plate")
    gen = Autograph.Effect("Autograph.ConstantGenerator")
    a.param("source").setGeneratorEffect(gen, 0, True)
    blur = Autograph.Effect("Autograph.BlurModifier")
    a.param("source").getModifiersList(0).addModifier(blur, True)
    a.param("transform").param("position").setValues([40.0, -15.0], Autograph.KeyFrame.InvalidTime, True)
    b = Autograph.Layer2D()
    comp.addLayer(b, True)
    b.setDisplayName("Title")
    b.param("source").setGeneratorEffect(Autograph.TextGenerator(), 0, True)
    comp2 = proj.createComposition(None, False)
    comp2.setDisplayName("Second")
    c2 = Autograph.Layer2D()
    comp2.addLayer(c2, True)
    c2.setDisplayName("Existing")
    K.extend([proj, comp, a, gen, blur, b, comp2, c2])
    S.update(proj=proj, comp=comp, comp2=comp2, a=a, b=b, blur=blur, gen=gen)
    tl = proj.getLastFocusedTimelinePanel()
    S["tl"] = tl
    act = tl.activeComposition
    report["active_comp"] = act.getDisplayName() if act is not None else None
    tl.setSelectedRows([tl.getRow(a)])
    step("scene built")


def open_comp():
    """The composition the Timeline shows (the "open" one), and the other one."""
    act = S["tl"].activeComposition
    if act is not None and act.getUniqueName() == S["comp2"].getUniqueName():
        return S["comp2"], S["comp"]
    return S["comp"], S["comp2"]


def s_open():
    for label in ("Attributes", "Outliner", "Render Queue", "Sources", "Presets"):
        if panel(label) is None:
            step("%s: %s" % (label, menu_entry(label, True)))
    step("panels opened")


def s_ready():
    for label in ROOTS:
        check("root_" + label.replace(" ", "_").lower(), root_item(label) is not None, label)
    b = be("Presets")
    check("panel_in_submenu", "Autograph 4D" in menu_entry("Presets", False), menu_entry("Presets", False))
    check("presets_backend", b is not None and type(b).__module__ == "pp_backend", str(type(b)))
    report["layout"] = {}
    for label in ROOTS:
        r = root_item(label)
        p = panel(label)
        report["layout"][label] = {"visible": bool(r and r.isVisible()), "size": [r.width(), r.height()] if r else None,
                                   "window": r.window().objectName() if r else None, "panelVisible": getattr(p, "visible", None)}
    window_capture("00_window.png")


def window_capture(name):
    cap = Autograph.app.getActiveProject().screenCaptureMainWindow()
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name))
    else:
        report["errors"].append("window capture %s failed: %s" % (name, cap.getErrorString()))


def s_make_presets():
    """Presets of every kind. The effect presets are stored without a kind, as older ones are."""
    import pp_backend
    ap = S["ap"]
    tl = S["tl"]
    snap_blur = pp_backend._apply_engine()._snap_effect(S["blur"])
    snap_gen = pp_backend._apply_engine()._snap_effect(S["gen"])
    S["blur_pid"] = ap.add("fx:Blur|Image|1", "Soft Blur", "", snap_blur)
    S["gen_pid"] = ap.add("fx:%s|%s|%d" % (S["gen"].getDisplayName(), S["gen"].dataType.name, int(S["gen"].dataTypeArity)),
                          "Grey Plate", "", snap_gen)
    # a second modifier preset with another value, to tell them apart
    snap2 = json.loads(json.dumps(snap_blur))
    S["blur2_pid"] = ap.add("fx:Blur|Image|1", "Box Blur", "", snap2)
    # a layer preset from the Outliner's menu entry
    front("Outliner")
    ol = be("Outliner")
    ol.refreshNow()
    rows = list(ol.debugRows())
    uid = next((r["uid"] for r in rows if r.get("name") == "Plate"), -1)
    entries = [dict(e) for e in ol.layerMenu(uid)]
    ids = [e["id"] for e in entries]
    check("outliner_menu_entry", "savePreset" in ids and ids.index("savePreset") == ids.index("rename") - 1, str(ids))
    name = ol.saveLayerPreset(uid, "Plate Layer")
    lp = next((p for p in ap.all() if p["name"] == "Plate Layer"), None)
    check("layer_preset_saved", name == "Plate Layer" and lp is not None and lp.get("kind") == "layer" and lp["key"] == "item:Layer2D",
          "%s %s" % (name, lp and {k: lp[k] for k in ("key", "kind", "icon")}))
    S["layer_pid"] = lp["id"] if lp else 0
    # an output preset
    S["rq"].store({"name": "Test MOV", "container": "mov", "video_encoder": "prores", "params": {}})
    step("presets made")
    report["presets"] = [(p["id"], p["key"], p["name"], p.get("kind")) for p in ap.all()]


def s_tree():
    b = pp()
    b.refreshNow()
    keys = tree_keys()
    report["tree"] = [(r["key"], r["depth"], r["state"].get("count")) for r in b.debugTree()]
    for cat in ("render", "layer", "gen", "mod"):
        check("cat_" + cat, all(k in keys for k in ("cat:" + cat, "fav:" + cat, "all:" + cat, "line:" + cat)), str(keys))
    # the effect kinds were worked out from the menus and stored
    kinds = {p["name"]: p.get("kind") for p in S["ap"].all()}
    check("kinds_found", kinds.get("Soft Blur") == "mod" and kinds.get("Grey Plate") == "gen", str(kinds))
    # open "All Modifier Presets": data type > category > effect, only where presets are
    b.toggleOpen(b.uidOfKey("all:mod"))
    b.refreshNow()
    b.openAll(True)
    b.refreshNow()
    keys = tree_keys()
    report["tree_open"] = [(r["key"], r["depth"], r["label"], r["icon"][-40:]) for r in b.debugTree()]
    blur_node = "node:mod:Image/Blur And Sharpen/Blur"
    check("menu_subfolders", blur_node in keys and "node:mod:Image/Blur And Sharpen" in keys and "node:mod:Image" in keys,
          str([k for k in keys if k.startswith("node:")]))
    check("only_used_subfolders", not any(k.startswith("node:mod:Image/Color") or k.startswith("node:mod:Numeric") for k in keys),
          str([k for k in keys if k.startswith("node:mod:")]))
    gen_nodes = [k for k in keys if k.startswith("node:gen:")]
    check("generator_subfolders", any(k.endswith("/Constant") for k in gen_nodes), str(gen_nodes))
    rows = {r["key"]: r for r in b.debugTree()}
    icons = (rows.get("node:mod:Image", {}).get("icon", ""), rows.get("node:mod:Image/Blur And Sharpen", {}).get("icon", ""),
             rows.get(blur_node, {}).get("icon", ""))
    check("menu_icons", "Mod_Main_Cat_Image" in icons[0] and "Blur_and_Sharpen" in icons[1] and icons[2].endswith("Modifiers/Blur"), str(icons))
    go(blur_node)
    check("node_items", sorted(item_names()) == ["Box Blur", "Soft Blur"], str(items()))
    go("all:layer")
    check("layer_items", item_names() == ["Plate Layer"], str(items()))
    go("all:render")
    names = item_names()
    check("render_items", "Test MOV" in names and "MP4 - H.264" in names, str(names))
    builtin = [r for r in b.debugItems() if r["state"]["name"] == "MP4 - H.264"]
    check("render_builtin_marked", builtin and builtin[0]["state"]["builtin"] is True, str(builtin))


def s_cap_tree():
    capture("Presets", "01_tree.png")


def s_favorites():
    b = pp(show=True)
    go("node:mod:Image/Blur And Sharpen/Blur")
    soft = ref_named("Soft Blur")
    b.toggleFav(b.uidOfRef(soft))
    b.refreshNow()
    go("fav:mod")
    check("favorite_shown", item_names() == ["Soft Blur"], str(items()))
    star = [r for r in b.debugItems() if r["ref"] == soft]
    check("favorite_star", star and star[0]["state"]["fav"] is True, str(star))
    # a real click on the star takes it out again
    it = find(object_name="ppStar_" + soft)
    if it is not None:
        click(it)
    b.refreshNow()
    check("star_click", item_names() == [], "after a click on the star: %s" % items())
    b.toggleFav(b.uidOfRef(soft))
    b.refreshNow()


def s_folders():
    b = pp()
    fid = b.newFolderIn("mod")
    key = "folder:%d" % fid
    b.refreshNow()
    b.renameFolder(b.uidOfKey(key), "Modifiers I like")
    b.refreshNow()
    rows = {r["key"]: r for r in b.debugTree()}
    check("folder_made", key in rows and rows[key]["state"]["name"] == "Modifiers I like" and rows[key]["depth"] == 0,
          str(rows.get(key)))
    keys = tree_keys()
    check("folder_below_line", keys.index(key) > keys.index("line:mod") and keys.index(key) < keys.index("space:mod"), str(keys))
    soft, box = "a:%d" % S["blur_pid"], "a:%d" % S["blur2_pid"]
    n = b.dropOnFolder(b.uidOfKey(key), soft + "\n" + box)
    check("drop_on_folder", n == 2, str(n))
    refused = b.dropOnFolder(b.uidOfKey(key), "r:Test MOV")
    check("drop_other_category_refused", refused == 0, str(refused))
    go(key)
    check("folder_items", item_names() == ["Soft Blur", "Box Blur"], str(items()))
    # the presets are still in "All"
    go("all:mod")
    check("still_in_all", sorted(item_names()) == ["Box Blur", "Soft Blur"], str(items()))
    # order inside the folder
    go(key)
    b.moveInFolder(box, b.uidOfRef(soft), "before")
    b.refreshNow()
    check("reorder_in_folder", item_names() == ["Box Blur", "Soft Blur"], str(items()))
    # a folder inside it, moved out again, deleted
    b.folderAction(b.uidOfKey(key), "newInside")
    b.refreshNow()
    sub = [f for f in S["lib"].all_folders() if f["parent"] == fid]
    check("nested_folder", len(sub) == 1, str(S["lib"].all_folders()))
    if sub:
        skey = "folder:%d" % sub[0]["id"]
        rows = {r["key"]: r for r in b.debugTree()}
        check("nested_depth", rows.get(skey, {}).get("depth") == 1, str(rows.get(skey)))
        b.moveFolder(b.uidOfKey(skey), b.uidOfKey("space:mod"), "top")
        b.refreshNow()
        check("folder_moved_out", S["lib"].folder(sub[0]["id"])["parent"] == 0, str(S["lib"].folder(sub[0]["id"])))
        b.moveFolder(b.uidOfKey(skey), b.uidOfKey(key), "into")
        check("folder_moved_in", S["lib"].folder(sub[0]["id"])["parent"] == fid, str(S["lib"].folder(sub[0]["id"])))
        b.deleteFolder(b.uidOfKey(skey))
        b.refreshNow()
        check("folder_deleted", S["lib"].folder(sub[0]["id"]) is None and len(item_names()) == 2, str(S["lib"].all_folders()))
    S["folder_key"] = key
    S["folder_id"] = fid
    S["lib"].remove_items(fid, [soft])
    b.refreshNow()


def s_real_drag():
    """A real mouse drag (synthetic events) of a preset onto the user's folder on the left."""
    b = pp(show=True)
    go("node:mod:Image/Blur And Sharpen/Blur")
    soft = "a:%d" % S["blur_pid"]
    src = find(object_name="ppItemArea_" + soft)
    dst = find(object_name="ppFolderArea_" + S["folder_key"])
    if src is None or dst is None:
        check("real_drag_items_found", False, "%s %s" % (src, dst))
        return
    drag(src, dst)
    b.refreshNow()
    f = S["lib"].folder(S["folder_id"])
    check("real_drag_into_folder", soft in f["items"], str(f))
    # a real click on a folder row shows it
    click(find(object_name="ppFolderArea_" + S["folder_key"]))
    b.refreshNow()
    check("real_click_folder", b.property("folderKey") == S["folder_key"], b.property("folderKey"))


def s_cap_folder():
    capture("Presets", "02_folder.png")


def s_filters_nav():
    b = pp()
    go("all:mod")
    b.setFilter("box")
    b.refreshNow()
    check("filter_name", item_names() == ["Box Blur"], str(items()))
    b.setFilter("")
    go("all:render")
    b.setFilterType("Modifier")
    b.refreshNow()
    check("filter_type_other_category", item_names() == [], str(items()))
    b.setFilterType("")
    b.refreshNow()
    # back / forward / up / home
    go("node:mod:Image/Blur And Sharpen/Blur")
    b.goUp()
    b.refreshNow()
    check("nav_up", b.property("folderKey") == "node:mod:Image/Blur And Sharpen", b.property("folderKey"))
    b.goBack()
    b.refreshNow()
    check("nav_back", b.property("folderKey") == "node:mod:Image/Blur And Sharpen/Blur", b.property("folderKey"))
    b.goForward()
    b.refreshNow()
    check("nav_forward", b.property("folderKey") == "node:mod:Image/Blur And Sharpen", b.property("folderKey"))
    b.goHome()
    b.refreshNow()
    check("nav_home", b.property("folderKey") == "all:mod", b.property("folderKey"))
    check("nav_path", "Modifiers" in b.property("folderPath"), b.property("folderPath"))


def s_edit_items():
    b = pp()
    go("all:mod")
    box = "a:%d" % S["blur2_pid"]
    b.renameItem(b.uidOfRef(box), "Box Blur 2")
    b.refreshNow()
    check("rename_item", "Box Blur 2" in item_names(), str(items()))
    b.selectItem(b.uidOfRef(box), False, False)
    n = b.duplicateSelected()
    b.refreshNow()
    check("duplicate_item", n == 1 and len(item_names()) == 3, str(items()))
    dup = [r for r, nm in items() if r not in ("a:%d" % S["blur_pid"], box)]
    if dup:
        b.selectItem(b.uidOfRef(dup[0]), False, False)
        S["lib"].add_items(S["folder_id"], [dup[0]])
        S["lib"].set_fav([dup[0]], True)
        q = b.deleteQuestion()
        check("delete_question", q["count"] == 1 and "cannot be undone" in q["text"], str(q))
        b.deleteSelected()
        b.refreshNow()
        f = S["lib"].folder(S["folder_id"])
        check("delete_item", len(item_names()) == 2 and dup[0] not in f["items"] and not S["lib"].is_fav(dup[0]),
              "%s / folder %s" % (items(), f["items"]))
    # a built-in output preset cannot be renamed or deleted
    go("all:render")
    mp4 = "r:MP4 - H.264"
    b.renameItem(b.uidOfRef(mp4), "Other")
    b.selectItem(b.uidOfRef(mp4), False, False)
    b.deleteSelected()
    b.refreshNow()
    check("builtin_kept", "MP4 - H.264" in item_names(), str(item_names()))
    # renaming an output preset keeps its place in folders and favourites
    S["lib"].set_fav(["r:Test MOV"], True)
    b.renameItem(b.uidOfRef("r:Test MOV"), "Test ProRes")
    b.refreshNow()
    check("render_rename", "Test ProRes" in item_names() and S["lib"].is_fav("r:Test ProRes"), str(item_names()))


def s_render():
    """Output presets onto the Render Queue's selection."""
    front("Render Queue")
    rq = be("Render Queue")
    rq.addEntry()
    rq.refreshNow()
    comps = [r for r in rq.debugRows() if r["kind"] == "comp"]
    if not comps:
        check("rq_entry", False, "no entry")
        return
    rq.select(comps[0]["id"], False, False)
    rq.refreshNow()
    outs_before = len([r for r in rq.debugRows() if r["kind"] == "out"])
    b = pp()
    go("all:render")
    menu = {e["id"]: e for e in (dict(x) for x in b.itemMenu(b.uidOfRef("r:Test ProRes")))}
    check("render_menu", "rqAdd" in menu and not menu["rqAdd"]["off"] and menu["rqReplace"]["off"], str(list(menu)))
    b.activate(b.uidOfRef("r:Test ProRes"))       # a double click
    front("Render Queue")
    rq.refreshNow()
    outs = [r for r in rq.debugRows() if r["kind"] == "out"]
    report["rq_rows"] = [dict(r) for r in rq.debugRows()]
    check("render_added_output", len(outs) == outs_before + 1 and any("Test ProRes" in str(o.get("preset", "")) for o in outs),
          str([(o.get("name"), o.get("preset")) for o in outs]))
    # replace: select the first output, apply a built-in
    rq.select(outs[0]["id"], False, False)
    rq.refreshNow()
    n, text = rq.preset_to_selection("PNG sequence", "replace")
    rq.refreshNow()
    o = [r for r in rq.debugRows() if r["id"] == outs[0]["id"]]
    check("render_replace", n == 1 and o and "PNG sequence" in str(o[0].get("preset", "")), "%s %s %s" % (n, text, o))


def s_layer():
    """Layer presets: double click (open composition), the selected compositions of the Sources
    panel at top / bottom / a number."""
    b = pp()
    go("all:layer")
    ref = "a:%d" % S["layer_pid"]
    comp, comp2 = open_comp()
    n0 = comp.getNumLayers()
    b.activate(b.uidOfRef(ref))
    top = comp.getLayerAtIndex(comp.getNumLayers() - 1) if comp.getNumLayers() else None
    K.append(top)
    ok = comp.getNumLayers() == n0 + 1 and top is not None and top.getDisplayName() == "Plate"
    detail = ""
    if top is not None:
        g = top.param("source").getGeneratorEffect(0)
        lst = top.param("source").getModifiersList(0)
        pos = list(top.param("transform").param("position").getValues(Autograph.KeyFrame.InvalidTime))
        detail = "%s %s %s" % (g.getDisplayName() if g else None, [m.getDisplayName() for m in lst.getModifiers()], pos)
        ok = ok and g is not None and g.getDisplayName() == S["gen"].getDisplayName() and \
            [m.getDisplayName() for m in lst.getModifiers()] == ["Blur"] and abs(pos[0] - 40.0) < 1e-6
    check("layer_preset_top", ok, "%d -> %d: %s" % (n0, comp.getNumLayers(), detail))
    # the Sources panel: both compositions selected
    front("Sources")
    sp = be("Sources")
    sp.refreshNow()
    rows = list(sp.debugRows())
    uids = [r["uid"] for r in rows if r.get("unique") in (comp.getProjectItem().getUniqueName(), comp2.getProjectItem().getUniqueName())] \
        if comp.getProjectItem() is not None else []
    if len(uids) < 2:
        uids = [r["uid"] for r in rows if r["state"].get("name") in ("Main", "Second")]
    for k, u in enumerate(uids):
        sp.select(u, k > 0, False)
    sp.refreshNow()
    sel = sp.selected_compositions()
    check("sources_selection", len(sel) == 2, str([c.getDisplayName() for c in sel]))
    b = pp()
    go("all:layer")
    menu = {e["id"]: e for e in (dict(x) for x in b.itemMenu(b.uidOfRef(ref)))}
    check("layer_menu", all(k in menu and not menu[k]["off"] for k in ("compsTop", "compsBottom", "compsAt")), str(list(menu)))
    c2n = comp2.getNumLayers()
    b.itemAction(b.uidOfRef(ref), "compsBottom")
    bottom = comp2.getLayerAtIndex(0)
    K.append(bottom)
    check("layer_preset_bottom", comp2.getNumLayers() == c2n + 1 and bottom.getDisplayName() == "Plate",
          "%d %s" % (comp2.getNumLayers(), bottom.getDisplayName()))
    # as layer #2 of each: the layer that had number 2 moves down one
    n_main = comp.getNumLayers()
    was2 = comp.getLayerAtIndex(n_main - 2)
    K.append(was2)
    b.addAsLayerNumber(b.uidOfRef(ref), 2)
    at2 = comp.getLayerAtIndex(comp.getNumLayers() - 2)
    K.append(at2)
    check("layer_preset_number", comp.getNumLayers() == n_main + 1 and at2.getDisplayName() == "Plate"
          and comp.getLayerIndex(was2) == comp.getNumLayers() - 3, "%d layers, #2 %s" % (comp.getNumLayers(), at2.getDisplayName()))
    # past the last layer: the bottom
    c2n = comp2.getNumLayers()
    b.addAsLayerNumber(b.uidOfRef(ref), 99)
    check("layer_preset_number_past_end", comp2.getNumLayers() == c2n + 1, str(comp2.getNumLayers()))


def s_outliner_drop():
    """A layer preset dropped on the Outliner (its slot; the drag itself cannot be scripted)."""
    front("Outliner")
    ol = be("Outliner")
    ol.refreshNow()
    rows = list(ol.debugRows())
    report["outliner_comp"] = ol.property("compName")
    title = next((r["uid"] for r in rows if r.get("name") == "Title"), -1)
    check("outliner_preset_check", ol.presetIsLayer("a:%d" % S["layer_pid"]) and not ol.presetIsLayer("a:%d" % S["blur_pid"]), "")
    n = S["comp"].getNumLayers()
    made = ol.dropLayerPreset("a:%d" % S["layer_pid"], title, "after")
    S["drop_n"] = n
    S["drop_made"] = made


def s_outliner_drop2():
    ol = be("Outliner")
    ol.refreshNow()
    ol.refreshNow()
    rows = [r.get("name") for r in ol.debugRows()]
    i = rows.index("Title") if "Title" in rows else -1
    check("outliner_preset_drop", S["drop_made"] == 1 and S["comp"].getNumLayers() == S["drop_n"] + 1 and i >= 0
          and i + 1 < len(rows) and rows[i + 1] == "Plate", "%s: %s" % (S["drop_made"], rows))


def ab():
    front("Attributes")
    b = be("Attributes")
    b.refreshNow()
    return b


def arow(b, label, kind=None):
    for r in b.debugRows():
        if r["label"] == label and (kind is None or r["kind"] == kind):
            return r
    return None


def s_effects():
    """Modifier presets onto the Attributes panel's selected value, fits and refusals, darker
    drawing, a drop at an index."""
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["b"])])         # Title: a text layer, no modifiers yet
    b = ab()
    b.clickTab("source", False)
    b.refreshNow()
    soft = "a:%d" % S["blur_pid"]
    cands = [r for r in b.debugRows() if r["kind"] in ("value", "group") and b.presetFits(r["id"], "mod", soft)]
    report["fit_rows"] = [(r["label"], r["kind"]) for r in cands]
    if not cands:
        check("source_row_fits", False, str([(r["label"], r["kind"]) for r in b.debugRows()][:30]))
        return
    src = cands[0]
    check("source_row_fits", True, src["label"])
    check("generator_fits_not_mod", not b.presetFits(src["id"], "gen", soft), "")
    # select it (as a click on its name does) and double click the preset
    b.setSelectedRows([src["id"]])
    p = pp()
    p.refreshNow()
    go("node:mod:Image/Blur And Sharpen/Blur")
    dims = {r["state"]["name"]: r["state"]["dim"] for r in p.debugItems()}
    check("fits_not_dim", dims.get("Soft Blur") is False, str(dims))
    lst = S["b"].param("source").getModifiersList(0)
    n0 = lst.getNumModifiers()
    p.activate(p.uidOfRef(soft))
    names = [m.getDisplayName() for m in lst.getModifiers()]
    check("apply_to_selected_value", lst.getNumModifiers() == n0 + 1 and names[-1] == "Blur", str(names))
    # a drop at index 0 (among the tags); the rows were rebuilt, so the row is looked up again
    b = ab()
    b.refreshNow()
    src = next((r for r in b.debugRows() if r["kind"] in ("value", "group") and r["label"] == src["label"]
                and b.presetFits(r["id"], "mod", soft)), None)
    if src is not None:
        b.dropPreset(src["id"], 0, "mod", "a:%d" % S["blur2_pid"], 0)
    S["first_mod"] = lst.getModifierAtIndex(0)
    K.append(S["first_mod"])


def s_effects2():
    b = ab()
    lst = S["b"].param("source").getModifiersList(0)
    first = lst.getModifierAtIndex(0) if lst.getNumModifiers() else None
    K.append(first)
    check("drop_at_index", lst.getNumModifiers() == 2 and first is not S["first_mod"],
          str([m.getDisplayName() for m in lst.getModifiers()]))
    # a numeric value: the image presets do not fit and are drawn darker
    b.clickTab("position", False)
    b.refreshNow()
    pos = arow(b, "Position", "value")
    if pos is not None:
        check("refused_other_type", not b.presetFits(pos["id"], "mod", "a:%d" % S["blur_pid"]), "")
        b.setSelectedRows([pos["id"]])
        p = pp()
        p.refreshNow()
        dims = {r["state"]["name"]: r["state"]["dim"] for r in p.debugItems()}
        check("dim_when_not_fitting", dims.get("Soft Blur") is True, str(dims))
        n, text = b.apply_preset_to_selection(S["blur_pid"])
        check("apply_refused", n == 0 and "does not fit" in text, text)
    b.setSelectedRows([])


def s_cap_dim():
    b = ab()
    b.clickTab("position", False)
    pos = arow(b, "Position", "value")
    if pos is not None:
        b.setSelectedRows([pos["id"]])
    capture("Presets", "03_dim.png")


def s_tags():
    """Reordering the tags of the Selection Overview (the modifier list's order)."""
    b = ab()
    b.setSelectedRows([])
    tree = list(b.debugTree())
    slot = next((r for r in tree if r["kind"] == "tslot" and r["label"] == "Source" and len(r["state"].get("tags", [])) >= 2), None)
    if slot is None:
        check("tags_found", False, str([(r["kind"], r["label"], len(r["state"].get("tags", []) if r["state"] else [])) for r in tree]))
        return
    lst = S["b"].param("source").getModifiersList(0)
    first = lst.getModifierAtIndex(0)
    K.append(first)
    ok = b.moveTag(slot["id"], 0, 0, 1)
    moved = lst.getModifierAtIndex(1)
    K.append(moved)
    check("tag_moved", ok and moved is first, "%s %s" % (ok, [m.getUniqueName() for m in lst.getModifiers()]))
    b.refreshNow()


def s_tags_drag():
    """A real drag of a tag along its row (synthetic events), a turn after the tree was rebuilt
    so that the new tags are laid out."""
    b = ab()
    lst = S["b"].param("source").getModifiersList(0)
    tree = list(b.debugTree())
    slot = next((r for r in tree if r["kind"] == "tslot" and r["label"] == "Source"), None)
    t0 = find(object_name="tagArea_%d_0" % slot["id"]) if slot else None
    t1 = find(object_name="tagArea_%d_1" % slot["id"]) if slot else None
    if t0 is None or t1 is None:
        check("tag_real_drag", False, "tags not on screen")
        return
    before = lst.getModifierAtIndex(0)
    K.append(before)
    win = t0.window()
    a = t0.mapToScene(QPointF(t0.width() / 2, t0.height() / 2))
    z = t1.mapToScene(QPointF(t1.width() - 1, t1.height() / 2))
    report["tag_drag_points"] = [a.x(), a.y(), z.x(), z.y()]
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 9):
        mouse(win, QEvent.MouseMove, QPointF(a.x() + (z.x() - a.x()) * k / 8, a.y()), Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, QPointF(z.x(), a.y()), Qt.LeftButton, Qt.NoButton)
    after = lst.getModifierAtIndex(1)
    K.append(after)
    check("tag_real_drag", after is before, [m.getUniqueName() for m in lst.getModifiers()])


def _tree_slot(label):
    """The layer's own slot row of that name: the least indented one (a modifier has inputs
    of the same names)."""
    hits = [r for r in ab().debugTree() if r["kind"] == "tslot" and r["label"] == label]
    return min(hits, key=lambda r: r["depth"]) if hits else None


def _keyed(mod):
    """[(Param name, number of keyframes)] of a modifier's own values."""
    out = []
    for p in mod.getParams():
        K.append(p)
        try:
            if p.hasKeyFrames(0):
                out.append((p.getUniqueName(), p.getCurve(0).getKeyFrameCount()))
        except Exception:
            pass
    return out


def s_tags_dup():
    """Ctrl + drag of a tag (a real drag, Ctrl held): the modifier is duplicated where the mark
    is, with its keyframes."""
    lst = S["b"].param("source").getModifiersList(0)
    slot = _tree_slot("Source")
    t0 = find(object_name="tagArea_%d_0" % slot["id"]) if slot else None
    t1 = find(object_name="tagArea_%d_1" % slot["id"]) if slot else None
    if t0 is None or t1 is None:
        check("tag_ctrl_drag", False, "tags not on screen")
        return
    first = lst.getModifierAtIndex(0)
    K.append(first)
    for p in first.getParams():        # two keyframes on its first number, to see them copied
        K.append(p)
        try:
            v = float(p.getValues(0.0)[0])
            p.setValue(v, 0.0, 0, False)
            p.setValue(v + 1.0, 0.5, 0, False)
            if p.hasKeyFrames(0):
                break
        except Exception:
            continue
    S["dup"] = {"n": lst.getNumModifiers(), "names": [m.getDisplayName() for m in lst.getModifiers()], "keyed": _keyed(first)}
    win = t0.window()
    a = t0.mapToScene(QPointF(t0.width() / 2, t0.height() / 2))
    z = t1.mapToScene(QPointF(t1.width() - 1, t1.height() / 2))
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 9):
        mouse(win, QEvent.MouseMove, QPointF(a.x() + (z.x() - a.x()) * k / 8, a.y()), Qt.NoButton, Qt.LeftButton, Qt.ControlModifier)
    mouse(win, QEvent.MouseButtonRelease, QPointF(z.x(), a.y()), Qt.LeftButton, Qt.NoButton, Qt.ControlModifier)


def s_tags_dup2():
    """The duplicate sits after the second tag; then a tag is dragged (a real drag) onto the
    Mask's row, which takes image modifiers too."""
    b = ab()
    d = S.get("dup")
    if d is None:
        return
    lst = S["b"].param("source").getModifiersList(0)
    mods = lst.getModifiers()
    K.extend(mods)
    names = [m.getDisplayName() for m in mods]
    want = d["names"][:2] + [d["names"][0]] + d["names"][2:]
    check("tag_ctrl_drag", len(mods) == d["n"] + 1 and names == want and bool(d["keyed"]) and _keyed(mods[2]) == d["keyed"] and _keyed(mods[0]) == d["keyed"],
          "names %s (wanted %s), keyframes of the copy %s, of the original %s" % (names, want, _keyed(mods[2]) if len(mods) > 2 else None, d["keyed"]))
    b.refreshNow()
    slot, mask = _tree_slot("Source"), _tree_slot("Mask")
    other = next((r for r in b.debugRows() if r["kind"] == "value" and not b.tagFits(slot["id"], 0, 0, r["id"])), None) if slot else None
    check("tag_fits", slot is not None and mask is not None and b.tagFits(slot["id"], 0, 0, mask["id"]) is True,
          "mask row %s; a row that refuses it: %s" % (mask is not None, other["label"] if other else "none on screen"))
    t0 = find(object_name="tagArea_%d_0" % slot["id"]) if slot else None
    area = find(object_name="tagDrop_%d" % mask["id"]) if mask else None
    if t0 is None or area is None:
        check("tag_to_other_row", False, "tag %s, mask row %s" % (t0, area))
        return
    d["moved"] = lst.getModifierAtIndex(0).getDisplayName()
    d["mask_tags"] = len(mask["state"].get("tags", []))
    win = t0.window()
    a = t0.mapToScene(QPointF(t0.width() / 2, t0.height() / 2))
    z = area.mapToScene(QPointF(area.width() / 2, area.height() / 2))
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 9):
        mouse(win, QEvent.MouseMove, QPointF(a.x() + (z.x() - a.x()) * k / 8, a.y() + (z.y() - a.y()) * k / 8), Qt.NoButton, Qt.LeftButton)
    mark = find(object_name="tagMark_%d" % mask["id"])
    d["mark"] = bool(mark is not None and mark.isVisible())
    mouse(win, QEvent.MouseButtonRelease, z, Qt.LeftButton, Qt.NoButton)


def s_tags_dup3():
    b = ab()
    d = S.get("dup")
    if d is None or "moved" not in d:
        return
    lst = S["b"].param("source").getModifiersList(0)
    b.refreshNow()
    mask = _tree_slot("Mask")
    tags = mask["state"].get("tags", []) if mask else []
    check("tag_to_other_row", d["mark"] and lst.getNumModifiers() == d["n"] and len(tags) == d["mask_tags"] + 1 and tags[-1].get("name") == d["moved"],
          "mark shown %s, source modifiers %d (wanted %d), mask tags %s" % (d["mark"], lst.getNumModifiers(), d["n"], [t.get("name") for t in tags]))
    # the scene as the next steps expect it: the mask without the modifier
    if mask is not None and len(tags) > d["mask_tags"]:
        b.removeModifier(mask["id"], 0, len(tags) - 1)
    b.refreshNow()


def _spin(seconds):
    import time
    end = time.time() + seconds
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def _select_two(label):
    """Select the first two tags of the layer's slot row (its id changes with the selection)."""
    b = ab()
    for i, ctrl in ((0, False), (1, True)):
        b.selectTag(_tree_slot(label)["id"], 0, i, ctrl)
        b.refreshNow()


def s_tags_many():
    """Two selected tags dragged together with Ctrl (a real drag) onto the Mask's row; on the
    way the mouse rests at the tree's lower edge, where the tree scrolls when it has more rows
    than fit."""
    b = ab()
    b.refreshNow()
    slot, mask = _tree_slot("Source"), _tree_slot("Mask")
    lst = S["b"].param("source").getModifiersList(0)
    if slot is None or mask is None or lst.getNumModifiers() < 2:
        check("tags_many_found", False, "%s %s" % (slot is not None, mask is not None))
        return
    _select_two("Source")
    _spin(0.3)
    slot, mask = _tree_slot("Source"), _tree_slot("Mask")     # the selection rebuilt the rows
    t0 = find(object_name="tagArea_%d_0" % slot["id"])
    tree = find(object_name="treeList")
    if t0 is None or tree is None:
        check("tags_many_found", False, "tag %s, tree %s" % (t0, tree))
        b.clearTagSelection()
        return
    S["many"] = {"n": lst.getNumModifiers(), "sel": b.property("tagSelCount")}
    win = t0.window()
    a = t0.mapToScene(QPointF(t0.width() / 2, t0.height() / 2))
    edge = tree.mapToScene(QPointF(tree.width() / 2, tree.height() - 3))
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 9):
        mouse(win, QEvent.MouseMove, QPointF(a.x(), a.y() + (edge.y() - a.y()) * k / 8), Qt.NoButton, Qt.LeftButton, Qt.ControlModifier)
    y0 = tree.property("contentY")
    _spin(0.5)
    room = tree.property("contentHeight") - tree.property("height")
    S["many"]["scroll"] = (room, tree.property("contentY") - y0)
    area = find(object_name="tagDrop_%d" % mask["id"])
    z = area.mapToScene(QPointF(area.width() / 2, area.height() / 2)) if area is not None else edge
    S["many"]["target_seen"] = area is not None
    mouse(win, QEvent.MouseMove, z, Qt.NoButton, Qt.LeftButton, Qt.ControlModifier)
    mouse(win, QEvent.MouseButtonRelease, z, Qt.LeftButton, Qt.NoButton, Qt.ControlModifier)


def s_tags_many2():
    """Both arrived as copies; then both are moved back with one call and one of them leads."""
    b = ab()
    d = S.get("many")
    if d is None:
        return
    b.refreshNow()
    slot, mask = _tree_slot("Source"), _tree_slot("Mask")
    lst = S["b"].param("source").getModifiersList(0)
    tags = mask["state"].get("tags", []) if mask else []
    if len(tags) != 2:
        b.clearTagSelection()
    check("tags_many_copied", d["sel"] == 2 and d["target_seen"] and len(tags) == 2 and lst.getNumModifiers() == d["n"],
          "selected %s, mask tags %s, source modifiers %d (wanted %d)" % (d["sel"], [t.get("name") for t in tags], lst.getNumModifiers(), d["n"]))
    if len(tags) != 2:
        return
    _select_two("Mask")
    slot, mask = _tree_slot("Source"), _tree_slot("Mask")
    d["first"] = lst.getModifierAtIndex(0)
    K.append(d["first"])
    b.dropTag(mask["id"], 0, 0, slot["id"], 0, 0, False)      # both, before the first of Source


def s_tags_many3():
    """Moved: Source has four, the Mask none. Then two selected tags move inside their list."""
    b = ab()
    d = S.get("many")
    if d is None or "first" not in d:
        return
    b.refreshNow()
    slot, mask = _tree_slot("Source"), _tree_slot("Mask")
    lst = S["b"].param("source").getModifiersList(0)
    tags = mask["state"].get("tags", []) if mask else []
    check("tags_many_moved", lst.getNumModifiers() == d["n"] + 2 and not tags and lst.getModifierAtIndex(2) is d["first"],
          "source modifiers %d (wanted %d), mask tags %d" % (lst.getNumModifiers(), d["n"] + 2, len(tags)))
    if lst.getNumModifiers() != d["n"] + 2:
        return
    d["pair"] = [lst.getModifierAtIndex(0), lst.getModifierAtIndex(1)]
    K.extend(d["pair"])
    _select_two("Source")
    slot = _tree_slot("Source")
    b.dropTag(slot["id"], 0, 0, slot["id"], 0, -1, False)     # to the end of their own list


def s_tags_many4():
    b = ab()
    d = S.get("many")
    if d is None or "pair" not in d:
        return
    b.refreshNow()
    slot = _tree_slot("Source")
    lst = S["b"].param("source").getModifiersList(0)
    n = lst.getNumModifiers()
    check("tags_many_reordered", n == d["n"] + 2 and lst.getModifierAtIndex(n - 2) is d["pair"][0] and lst.getModifierAtIndex(n - 1) is d["pair"][1]
          and lst.getModifierAtIndex(0) is d["first"], "%d modifiers" % n)
    # the scene as the next steps expect it: the two copies gone again
    for _ in range(max(0, n - d["n"])):
        b.removeModifier(slot["id"], 0, lst.getNumModifiers() - 1)
    b.clearTagSelection()
    b.refreshNow()


def s_tags_scroll():
    """With every layer selected the tree is longer than its area: a tag dragged to the lower
    edge and held there scrolls it. Let go below the tree, where nothing takes it."""
    tl, comp = S["tl"], S["comp"]
    b = ab()
    layers = [comp.getLayerAtIndex(i) for i in range(comp.getNumLayers())]
    K.extend(layers)
    tl.setSelectedRows([tl.getRow(x) for x in layers])
    for _ in range(3):
        b.refreshNow()
    for r in b.debugTree():                 # open what is closed, for more rows
        if r["kind"] == "tslot" and r["label"] == "Source":
            b.toggleTreeCollapsed(r["id"])
    b.refreshNow()
    _spin(0.4)
    tree = find(object_name="treeList")
    t0 = None
    for r in b.debugTree():
        if r["kind"] == "tslot" and (r["state"] or {}).get("tags"):
            t0 = find(object_name="tagArea_%d_0" % r["id"])
            if t0 is not None:
                break
    lst = S["b"].param("source").getModifiersList(0)
    n = lst.getNumModifiers()
    if t0 is None or tree is None:
        check("tags_drag_scrolls", False, "tag %s, tree %s" % (t0, tree))
    else:
        win = t0.window()
        a = t0.mapToScene(QPointF(t0.width() / 2, t0.height() / 2))
        edge = tree.mapToScene(QPointF(tree.width() / 2, tree.height() - 3))
        mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
        for k in range(1, 9):
            mouse(win, QEvent.MouseMove, QPointF(a.x(), a.y() + (edge.y() - a.y()) * k / 8), Qt.NoButton, Qt.LeftButton)
        y0 = tree.property("contentY")
        room = tree.property("contentHeight") - tree.property("height")
        _spin(0.6)
        moved = tree.property("contentY") - y0
        below = QPointF(edge.x(), edge.y() + 60)
        mouse(win, QEvent.MouseMove, below, Qt.NoButton, Qt.LeftButton)
        mouse(win, QEvent.MouseButtonRelease, below, Qt.LeftButton, Qt.NoButton)
        _spin(0.3)
        check("tags_drag_scrolls", room > 5 and moved > 0 and lst.getNumModifiers() == n,
              "rows beyond the tree's height: %s px, scrolled by %s px, modifiers %d (were %d)" % (room, moved, lst.getNumModifiers(), n))
    for r in b.debugTree():
        if r["kind"] == "tslot" and r["label"] == "Source" and not r["collapsed"]:
            b.toggleTreeCollapsed(r["id"])
    tl.setSelectedRows([tl.getRow(S["b"])])
    for _ in range(3):
        b.refreshNow()


def s_cap_tags():
    capture("Attributes", "04_attributes_tags.png")


def s_multi():
    """Round of 2026-12-05: several selected presets used at once."""
    import copy
    ap = S["ap"]
    soft, box = "a:%d" % S["blur_pid"], "a:%d" % S["blur2_pid"]
    # --- two modifier presets as a stack on the selected value
    tl = S["tl"]
    tl.setSelectedRows([tl.getRow(S["b"])])
    b = ab()
    b.clickTab("source", False)
    b.refreshNow()
    cands = [r for r in b.debugRows() if r["kind"] in ("value", "group") and b.presetFits(r["id"], "mod", soft)]
    if not cands:
        check("multi_rows_found", False, "no row takes the blur preset")
        return
    b.setSelectedRows([cands[0]["id"]])
    p = pp()
    go("node:mod:Image/Blur And Sharpen/Blur")
    p.selectItem(p.uidOfRef(soft), False, False)
    p.selectItem(p.uidOfRef(box), True, False)
    p.refreshNow()
    menu = {e["id"]: e for e in (dict(x) for x in p.itemMenu(p.uidOfRef(box)))}
    lst = S["b"].param("source").getModifiersList(0)
    n0 = lst.getNumModifiers()
    # a double click: its first click selects the one preset, activate() takes the selection back
    p.selectItem(p.uidOfRef(box), False, False)
    p.activate(p.uidOfRef(box))
    check("modifier_presets_as_stack", lst.getNumModifiers() == n0 + 2 and "Stack (2)" in menu.get("apply", {}).get("label", "")
          and not menu["apply"]["off"], "%d -> %d, menu %s" % (n0, lst.getNumModifiers(), menu.get("apply")))
    # dropped on the input: both, from the index of the drop
    b = ab()
    b.refreshNow()
    src = next((r for r in b.debugRows() if r["kind"] in ("value", "group") and r["label"] == cands[0]["label"]
                and b.presetFits(r["id"], "mod", soft)), None)
    n1 = lst.getNumModifiers()
    if src is not None:
        b._drop_preset(src["id"], 0, "mod", soft + chr(10) + box, 0)
    check("dropped_presets_stack", lst.getNumModifiers() == n1 + 2, "%d -> %d" % (n1, lst.getNumModifiers()))
    # --- one preset onto two selected values
    b = ab()
    b.refreshNow()
    rows2 = [r for r in b.debugRows() if r["kind"] in ("value", "group") and b.presetFits(r["id"], "mod", soft)]
    report["multi_fit_rows"] = [(r["label"], r["kind"]) for r in rows2]
    if len(rows2) >= 2:
        b.setSelectedRows([rows2[0]["id"], rows2[1]["id"]])
        n, text = b.apply_presets_to_selection([S["blur_pid"]])
        check("preset_onto_every_selected_value", n == 2, "%s %s" % (n, text))
    else:
        report["preset_onto_every_selected_value"] = "skipped: one fitting row only"
    b.setSelectedRows([])
    # --- two layer presets: two layers in the open composition
    lp = ap.get(S["layer_pid"])
    S["layer2_pid"] = ap.add(lp["key"], "Plate Layer B", lp.get("icon", ""), copy.deepcopy(lp["data"]), "layer")
    p = pp()
    go("all:layer")
    comp, comp2 = open_comp()
    n0 = comp.getNumLayers()
    refs = [r for r, _n in items()][:2]
    p.selectItem(p.uidOfRef(refs[0]), False, False)
    p.selectItem(p.uidOfRef(refs[1]), True, False)
    p.activate(p.uidOfRef(refs[1]))
    check("layer_presets_as_layers", len(refs) == 2 and comp.getNumLayers() == n0 + 2, "%s: %d -> %d" % (refs, n0, comp.getNumLayers()))
    # --- two output presets: two outputs on the selected entry
    front("Render Queue")
    rq = be("Render Queue")
    rq.refreshNow()
    comps = [r for r in rq.debugRows() if r["kind"] == "comp"]
    rq.select(comps[0]["id"], False, False)
    rq.refreshNow()
    msgs = []
    p.message.connect(msgs.append)
    outs0 = len([r for r in rq.debugRows() if r["kind"] == "out"])
    go("all:render")
    refs = [r for r, _n in items()][:2]
    p.selectItem(p.uidOfRef(refs[0]), False, False)
    p.selectItem(p.uidOfRef(refs[1]), True, False)
    p.refreshNow()
    menu = {e["id"]: e for e in (dict(x) for x in p.itemMenu(p.uidOfRef(refs[1])))}
    p.itemAction(p.uidOfRef(refs[1]), "rqAdd")
    front("Render Queue")
    rq.refreshNow()
    outs = [r for r in rq.debugRows() if r["kind"] == "out"]
    check("output_presets_as_outputs", len(outs) == outs0 + 2 and not menu["rqAdd"]["off"] and menu["rqReplace"]["off"],
          "%d -> %d %s refs %s targets %s messages %s" % (outs0, len(outs), [(o.get("name"), o.get("preset")) for o in outs], refs, rq.preset_targets(), msgs))
    p.clearSelection()
    pp(True)
    go("all:render")


def band_point(ref, frac=0.5):
    it = find(object_name="ppBand_" + ref)
    return it, (it.mapToScene(QPointF(it.width() - 10, it.height() * frac)) if it is not None else None)


def s_marquee():
    """A real rectangle (synthetic events) over the first three presets, from the empty stretch
    of the rows; then a plain click there selects the one preset."""
    p = pp()
    refs = [r for r, _n in items()]
    if len(refs) < 3:
        check("marquee", False, "fewer than three presets: %s" % refs)
        return
    it, a = band_point(refs[0], 0.3)
    it3, c = band_point(refs[2], 0.7)
    if it is None or it3 is None:
        check("marquee", False, "rows not found")
        return
    win = it.window()
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    seen = False
    for k in range(1, 9):
        q = QPointF(a.x() - 6.0 * k, a.y() + (c.y() - a.y()) * k / 8)
        mouse(win, QEvent.MouseMove, q, Qt.NoButton, Qt.LeftButton)
        m = find(object_name="ppMarquee")
        seen = seen or (m is not None and m.isVisible())
    mouse(win, QEvent.MouseButtonRelease, QPointF(a.x() - 48.0, c.y()), Qt.LeftButton, Qt.NoButton)
    p.refreshNow()
    sel = [r["ref"] for r in p.debugItems() if r["state"]["selected"]]
    check("marquee_selects_presets", sel == refs[:3] and seen, "selected %s of %s, rectangle seen %s" % (sel, refs[:4], seen))
    S["marquee_refs"] = refs


def s_marquee2():
    capture("Presets", "05_marquee.png")
    p = pp()
    refs = S.get("marquee_refs") or []
    if len(refs) < 3:
        return
    it, a = band_point(refs[1])
    win = it.window()
    mouse(win, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, a, Qt.LeftButton, Qt.NoButton)
    p.refreshNow()
    sel = [r["ref"] for r in p.debugItems() if r["state"]["selected"]]
    check("click_beside_name_selects", sel == [refs[1]], str(sel))
    p.clearSelection()


def s_transfer():
    """Export and import: a file holds presets with their folders; an import adds, never replaces.
    Also: one click on a folder's arrow opens and closes it."""
    import json as _json
    b = pp(True)
    ap, lib = S["ap"], S["lib"]
    # the arrow of "All Modifier Presets", by a real click
    tri = find(object_name="ppTri_all:mod")
    was = {r["key"]: r["state"].get("expanded") for r in b.debugTree()}.get("all:mod")
    if tri is not None:
        click(tri)
        b.refreshNow()
        now = {r["key"]: r["state"].get("expanded") for r in b.debugTree()}.get("all:mod")
        click(find(object_name="ppTri_all:mod"))
        b.refreshNow()
        back = {r["key"]: r["state"].get("expanded") for r in b.debugTree()}.get("all:mod")
        check("arrow_single_click", now == (not was) and back == was, "%s -> %s -> %s" % (was, now, back))
    else:
        check("arrow_single_click", False, "no arrow item")
    # a modifier preset in a folder inside a folder
    mods = [p for p in ap.all() if p.get("kind") == "mod"]
    first = mods[0]
    outer = lib.add_folder("mod", "Transfer")
    inner = lib.add_folder("mod", "Inner", outer)
    lib.add_items(inner, ["a:%d" % first["id"]])
    b.refreshNow()
    path = os.path.join(OUT, "export_mod")          # the extension is added
    n = b.exportFolder(b.uidOfKey("cat:mod"), path)
    path += ".ag4dpresets"
    doc = _json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    entry = next((e for e in doc.get("presets", []) if e.get("name") == first["name"] and e.get("key") == first["key"]), {})
    check("export_file", n == len(mods) and doc.get("format") == "autograph-4d-presets" and len(doc.get("presets", [])) == n
          and all(e.get("type") == "mod" and e.get("data") for e in doc["presets"]) and ["Transfer", "Inner"] in (entry.get("folders") or []),
          "%s written, %s mods, folders %s" % (n, len(mods), entry.get("folders")))
    # importing what is there changes nothing
    count = len(ap.all())
    got = b.importPresets(path, -1)
    check("import_same_adds_nothing", got == n and len(ap.all()) == count, "%s of %s, presets %d -> %d" % (got, n, count, len(ap.all())))
    # the preset and its folders gone, then imported: both are back
    ap.remove(first["id"])
    lib.remove_folder(outer)
    b.refreshNow()
    got = b.importPresets(path, -1)
    again = next((p for p in ap.all() if p["key"] == first["key"] and p["name"] == first["name"]), None)
    f_out = next((f for f in lib.folders("mod", 0) if f["name"] == "Transfer"), None)
    f_in = next((f for f in lib.folders("mod", f_out["id"]) if f["name"] == "Inner"), None) if f_out else None
    check("import_restores", again is not None and again["data"] == first["data"] and len(ap.all()) == count
          and f_in is not None and f_in["items"] == ["a:%d" % again["id"]],
          "preset %s, folder %s" % (again is not None, f_in))
    sel = [r["state"]["name"] for r in b.debugItems() if r["state"]["selected"]]
    check("import_shows_selected", first["name"] in sel and b.property("folderPath") != "", "%s in %s" % (sel, b.property("folderPath")))
    # the same name with other settings: the import comes in beside it
    if again is not None:
        changed = dict(again["data"], name="changed for the test")
        ap.add(again["key"], again["name"], again.get("icon", ""), changed, "mod")
        got = b.importPresets(path, -1)
        names = sorted(p["name"] for p in ap.all() if p["key"] == first["key"])
        check("import_never_replaces", len(ap.all()) == count + 1 and first["name"] + " 2" in names
              and next(p for p in ap.all() if p["id"] == again["id"])["data"] == changed, str(names))
    # output presets, the ones that come with the panel included; then a file that is none
    rpath = os.path.join(OUT, "export_render.ag4dpresets")
    users = len(S["rq"]._user)
    rn = b.exportFolder(b.uidOfKey("all:render"), rpath)
    rgot = b.importPresets(rpath, -1)
    check("render_round_trip", rn >= 5 and rgot == rn and len(S["rq"]._user) == users, "%s exported, %s imported, user presets %d -> %d" % (rn, rgot, users, len(S["rq"]._user)))
    bad = os.path.join(OUT, "not_presets.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write('{"something": 1}')
    check("import_refuses_other_files", b.importPresets(bad, -1) == 0 and b.importPresets(os.path.join(OUT, "missing.ag4dpresets"), -1) == 0, "")
    # the selection goes into one file, layer and effect presets mixed
    go("all:layer")
    b.selectAll()
    spath = os.path.join(OUT, "export_selection.ag4dpresets")
    sn = b.exportSelection(spath)
    sdoc = _json.load(open(spath, encoding="utf-8")) if os.path.exists(spath) else {}
    check("export_selection", sn >= 1 and [e["type"] for e in sdoc.get("presets", [])] == ["layer"] * sn and b.exportName().endswith(".ag4dpresets"),
          "%s: %s" % (sn, [e.get("type") for e in sdoc.get("presets", [])]))
    b.clearSelection()


def s_finish():
    report["log_presets"] = [(p["id"], p["key"], p["name"], p.get("kind")) for p in S["ap"].all()]
    report["finished"] = True
    flush()
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(800, QCoreApplication.quit)


STEPS = [(4000, s_stores), (300, s_scene), (500, s_open), (3500, s_ready), (300, s_make_presets), (900, s_tree),
         (600, s_cap_tree), (400, s_favorites), (400, s_folders), (400, s_real_drag), (500, s_cap_folder),
         (300, s_filters_nav), (300, s_edit_items), (400, s_render), (900, s_layer), (600, s_outliner_drop),
         (900, s_outliner_drop2), (400, s_effects), (900, s_effects2), (500, s_cap_dim), (500, s_tags), (600, s_tags_drag), (600, s_tags_dup), (900, s_tags_dup2), (900, s_tags_dup3), (700, s_tags_many), (900, s_tags_many2), (900, s_tags_many3), (900, s_tags_many4), (700, s_tags_scroll),
         (700, s_cap_tags), (600, s_multi), (900, s_marquee), (500, s_marquee2), (600, s_transfer), (500, s_finish)]
_i = [0]


def go_step():
    delay, fn = STEPS[_i[0]]
    try:
        fn()
    except Exception:
        report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
        flush()
    _i[0] += 1
    if _i[0] < len(STEPS):
        QTimer.singleShot(STEPS[_i[0]][0], go_step)


QTimer.singleShot(STEPS[0][0], go_step)
