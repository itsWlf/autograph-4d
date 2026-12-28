"""End-to-end check of the Outliner's audio tracks and of its two popups (composition, audio),
run inside Autograph with --exe_script.

Builds a composition with two layers and imports one of Autograph's own sounds, opens the
Outliner, and then: chooses a composition in the popup, adds an audio track from the audio popup
(which makes and links an audio mix), and works on the tracks as on layers: switches, volume,
bar, tree places, the sections of their own, the folder, removal. Writes screenshots and
report.json to probes/out/outliner_audio, closes the project without saving and quits.

With AG4D_TAKEOVER=1 the same runs on the Outliner that Autograph's own Timeline shows.
"""
import json
import os
import shutil
import traceback

import Autograph
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMetaObject, QObject, QPointF, Qt, QTimer, QUrl, Q_ARG, Q_RETURN_ARG
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickItem  # noqa: F401

PANEL_LABEL = "Outliner"
HOSTED = os.environ.get("AG4D_TAKEOVER", "") in ("1", "all")
TAB_LABEL = "Timeline" if HOSTED else PANEL_LABEL
ROOT_NAME = "outlinerRoot"
OUT = os.path.join(os.environ.get("AG_PROBE_OUT") or os.path.dirname(os.path.abspath(__file__)), "outliner_audio")
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
INV = Autograph.KeyFrame.InvalidTime
SOUND = os.path.normpath(os.path.join(QCoreApplication.applicationDirPath(), "..", "resources", "BuiltinAssets", "Music.wav"))

report = {"steps": [], "errors": [], "checks": {}}
K = []
S = {}


def flush():
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)


def step(t):
    report["steps"].append(t)
    flush()


def check(name, ok, detail=""):
    report["checks"][name] = {"ok": bool(ok), "detail": str(detail)}
    if not ok:
        report["errors"].append("CHECK FAILED %s: %s" % (name, detail))
    flush()


def all_items():
    out = []
    for win in QGuiApplication.topLevelWindows():
        root = win.property("contentItem")
        if root is None:
            continue
        stack = [root]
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


def panel():
    for p in Autograph.app.getActiveProject().getPanels():
        if p.displayName == TAB_LABEL:
            return p
    return None


def capture(name):
    cap = Autograph.app.getActiveProject().screenCapturePanel(panel())
    cap.waitUntilCaptured(10.0)
    if cap.getStatus() == Autograph.ScreenCaptureResult.Status.Success:
        cap.writeToFile(os.path.join(OUT, name))
        step("captured " + name)
    else:
        report["errors"].append("capture %s failed: %s" % (name, cap.getErrorString()))


def root_item():
    return find(object_name=ROOT_NAME)


def backend():
    root = root_item()
    return root.property("backend") if root is not None else None


def call(name, *args):
    return getattr(backend(), name)(*args)


def rows():
    return [dict(r) for r in call("debugRows")]


def tracks():
    """The rows of the audio tracks, top first."""
    return [r for r in rows() if r["kind"] == "layer" and r.get("audio")]


def layers():
    return [r for r in rows() if r["kind"] == "layer" and not r.get("audio")]


def track(name):
    return next((r for r in tracks() if r["name"] == name), None)


def tuid(name):
    return track(name)["uid"]


def audio():
    return dict(call("audioState"))


def pane():
    """The audio pane when it is shown, else None."""
    it = find(object_name="olAudioPane")
    return it if it is not None and it.isVisible() and it.height() > 0 else None


def refresh(n=2):
    for _ in range(n):
        call("refreshNow")


def mix():
    """The Autograph.AudioMix the composition plays, read from the project (not from the panel)."""
    name = S["comp"].param("audioCompLink").getValue()
    item = S["proj"].getItemByName(name) if name and name != "None" else None
    got = item.getMainEffectInstance() if item is not None else None
    K.extend([item, got])
    return got


def mix_tracks():
    """[(name, time offset)] of the mix's layers, top first, read from the project."""
    m = mix()
    got = list(m.getLayers()) if m is not None else []
    K.extend(got)
    return [(x.getDisplayName(), round(float(x.timeOffset.getValue()), 3)) for x in reversed(got)]


def mouse(win, kind, pos, button, buttons, mods=Qt.NoModifier):
    ev = QMouseEvent(kind, pos, QPointF(win.mapToGlobal(pos.toPoint())), button, buttons, mods)
    QCoreApplication.sendEvent(win, ev)


def click(item, button=Qt.LeftButton, fx=0.5):
    win = item.window()
    p = item.mapToScene(QPointF(item.width() * fx, item.height() / 2))
    mouse(win, QEvent.MouseMove, p, Qt.NoButton, Qt.NoButton)
    mouse(win, QEvent.MouseButtonPress, p, button, button)
    mouse(win, QEvent.MouseButtonRelease, p, button, Qt.NoButton)


def drag(src, src_pt, dst, dst_pt):
    win = src.window()
    p0, p1 = src.mapToScene(src_pt), dst.mapToScene(dst_pt)
    mouse(win, QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton)
    for t in (0.2, 0.5, 0.8, 1.0, 1.0):
        mouse(win, QEvent.MouseMove, p0 + (p1 - p0) * t, Qt.NoButton, Qt.LeftButton)
    mouse(win, QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)


def pick():
    """The state of the choice popup (PickPopup.debugState)."""
    pop = root_item().findChild(QObject, "olPick")
    if pop is None:
        return {"open": False, "lists": [], "missing": True}
    return json.loads(QMetaObject.invokeMethod(pop, "debugState", Q_RETURN_ARG("QVariant")))


def pick_entry(list_index, name):
    """The item of the popup's entry with that name in that list, or None."""
    state = pick()
    try:
        at = state["lists"][list_index]["shown"].index(name)
    except (IndexError, ValueError):
        return None
    return find(object_name="olPickEntry_%d_%d" % (list_index, at))


def close_popups():
    root = root_item()
    for child in (root.findChildren(QObject) if root is not None else []):
        if child.metaObject().indexOfMethod("close()") >= 0 and child.metaObject().className().startswith("Popup"):
            QMetaObject.invokeMethod(child, "close")
    pop = root.findChild(QObject, "olPick") if root is not None else None
    if pop is not None:
        QMetaObject.invokeMethod(pop, "close")


# ---------------------------------------------------------------- steps

def s_scene():
    proj = Autograph.app.getActiveProject()
    comp = proj.createComposition(None, True)
    comp.setDisplayName("Main")
    comp.duration = 20.0
    made = {}
    for name in ("A", "B"):
        layer = Autograph.Layer2D()
        comp.addLayer(layer, True)
        layer.setDisplayName(name)
        made[name] = layer
    second = proj.createComposition(None, True)
    second.setDisplayName("Second")
    x = Autograph.Layer2D()
    second.addLayer(x, True)
    x.setDisplayName("X")
    check("sound_file", os.path.isfile(SOUND), SOUND)
    sound = proj.importFootage(SOUND, False, None, True)
    item = sound.getProjectItem()
    item.setDisplayName("Music")
    other = proj.createAudioMix(None, True)
    other.getProjectItem().setDisplayName("Other Mix")
    tl = proj.getLastFocusedTimelinePanel()
    tl.activeComposition = comp
    K.extend([proj, comp, second, x, tl, sound, item, other, other.getProjectItem()] + list(made.values()))
    S.update(proj=proj, comp=comp, second=second, tl=tl, L=made, item=item, other=other)
    step("scene built")


_MENU_HELPER = b"""
import QtQuick
QtObject {
    property Item button: null
    property string out: ""
    function toggle(label) {
        out = "not found"
        function walk(m) {
            for (var i = 0; m && m.entries && i < m.entries.length; ++i) {
                var e = m.entries[i]
                if ("" + e.text === label && e.checkable) { e.toggle(); out = "toggled"; return true }
                if (e.entries && e.entries.length && walk(e))
                    return true
            }
            return false
        }
        try { walk(button.model) } catch (e) { out = "ERR " + e }
    }
}
"""


def s_open():
    if HOSTED:
        step("replace mode: the Timeline panel shows the Outliner (%s)" % panel())
        return
    if panel() is not None:
        tab = find(text=TAB_LABEL, menu_bar=False)
        if tab is not None:
            click(tab)
        return
    btn = find(text="Panels", menu_bar=True)
    comp = QQmlComponent(Autograph.app.getQmlEngine())
    comp.setData(QByteArray(_MENU_HELPER), QUrl("test_menu_helper.qml"))
    helper = comp.create()
    K.extend([comp, helper])
    helper.setProperty("button", clickable(btn))
    QMetaObject.invokeMethod(helper, "toggle", Q_ARG("QVariant", PANEL_LABEL))
    step("Panels menu: %s" % helper.property("out"))


def s_maximize():
    p = panel()
    if p is None:
        raise RuntimeError("panel not found in project.getPanels()")
    p.maximized = True
    root = root_item()
    check("qml_root_loaded", root is not None, "root %s" % ("found" if root else "missing: error panel?"))
    if root is not None:
        root.setProperty("debugWidth", 1200)


def s_basic():
    b = backend()
    call("setComposition", S["comp"].getUniqueName())
    b._apply_composition()
    refresh(3)
    check("composition", b.property("compName") == "Main", b.property("compName"))
    check("no_audio_at_first", b.property("hasAudio") is False and pane() is None and not tracks(),
          "hasAudio %s, pane %s, rows %s" % (b.property("hasAudio"), pane(), [r["kind"] for r in rows()]))
    comps = [dict(e) for e in call("compositionList")]
    check("composition_list", sorted(e["name"] for e in comps) == ["Main", "Second"] and [e["name"] for e in comps if e["current"]] == ["Main"]
          and all(e["icon"] for e in comps), comps)
    mixes = [dict(e) for e in call("audioMixList")]
    check("mix_list", [e["name"] for e in mixes] == ["No Audio", "Other Mix", "New Audio Mix"] and mixes[0]["current"] is True, mixes)
    sounds = [dict(e) for e in call("audioSources")]
    check("sound_list", [e["name"] for e in sounds] == ["Music"] and bool(sounds[0]["icon"]), sounds)


# -- the composition popup, by real clicks

def s_comp_popup():
    box = find(object_name="olComposition")
    check("composition_box", box is not None and box.isVisible(), box)
    click(box)


def s_comp_popup2():
    state = pick()
    check("composition_popup", state["open"] and len(state["lists"]) == 1 and sorted(state["lists"][0]["shown"]) == ["Main", "Second"]
          and state["lists"][0]["marked"] == "Main", state)
    capture("1_composition_popup.png")
    entry = pick_entry(0, "Second")
    check("composition_entry", entry is not None, "the entry of 'Second' in the popup")
    if entry is not None:
        click(entry)


def s_comp_popup3():
    b = backend()
    refresh()
    check("composition_chosen", b.property("compName") == "Second" and not pick()["open"] and [r["name"] for r in layers()] == ["X"],
          "%s, popup %s, layers %s" % (b.property("compName"), pick()["open"], [r["name"] for r in layers()]))
    call("setComposition", S["comp"].getUniqueName())
    b._apply_composition()
    refresh(3)
    check("composition_back", b.property("compName") == "Main", b.property("compName"))


# -- the audio popup: a track from a sound, which also makes and links a mix

def s_audio_popup():
    box = find(object_name="olAudio")
    check("audio_box", box is not None and box.isVisible(), box)
    click(box)


def s_audio_popup2():
    state = pick()
    ok = state["open"] and len(state["lists"]) == 2
    check("audio_popup", ok and state["lists"][0]["shown"] == ["No Audio", "Other Mix", "New Audio Mix"] and state["lists"][0]["marked"] == "No Audio"
          and state["lists"][1]["shown"] == ["Music"], state)
    capture("2_audio_popup.png")
    entry = pick_entry(1, "Music")
    check("audio_entry", entry is not None, "the entry of the sound in the popup")
    if entry is not None:
        click(entry)


def s_audio_popup3():
    b = backend()
    refresh(3)
    m = mix()
    check("track_added", b.property("hasAudio") is True and m is not None and mix_tracks() == [("Music", 0.0)] and len(tracks()) == 1,
          "hasAudio %s, mix %s, tracks in the project %s, rows %s" % (b.property("hasAudio"), m, mix_tracks() if m else None, [r["name"] for r in tracks()]))
    title = find(object_name="olAudioTitle")
    check("mix_made_and_named", b.property("audioName") == "Main Audio" and b.property("audioCount") == 1 and title is not None
          and str(title.property("text")).startswith("Main Audio") and "1 track" in str(title.property("text")),
          "%s, %s, title %r" % (b.property("audioName"), b.property("audioCount"), title.property("text") if title else None))
    # a pane of its own below the layers: its head, then its rows in a list of their own
    p, lst, alst = pane(), find(object_name="olList"), find(object_name="olAudioList")
    top = lambda it: it.mapToScene(QPointF(0, 0)).y()      # noqa: E731
    check("audio_pane_below_the_layers", p is not None and alst is not None and abs(top(p) - (top(lst) + lst.height())) < 1.0
          and alst.property("count") == 1 and lst.property("count") == 2 and alst.height() > 20,
          "pane %s, layers' list %s rows ending at %s, audio list %s rows, pane at %s" % (
              p, lst.property("count"), top(lst) + lst.height(), alst.property("count") if alst else None, top(p) if p else None))
    t = track("Music")
    S["length"] = t["segs"][0][1] - t["segs"][0][0] if t and t["segs"] else 0.0
    check("track_row", t is not None and t["number"] == "001" and len(t["segs"]) == 1 and abs(t["segs"][0][0]) < 1e-6 and 1.0 < S["length"] < 29.0
          and t["visible"] is True and t["solo"] is False and t["locked"] is None and t["threeD"] is None and bool(t["icon"])
          and t["sourceName"] == "Music" and abs(t["volume"]) < 1e-6 and t["selected"] is True, t)
    check("popup_now_marks_the_mix", [e["name"] for e in call("audioMixList") if dict(e).get("current")] == ["Main Audio"],
          [dict(e) for e in call("audioMixList")])


def s_second_track():
    """A second track at the current time; then both named apart."""
    call("setTime", 2.0)
    refresh()
    call("addAudioTrack", S["item"].getUniqueName())
    refresh(3)
    got = mix_tracks()
    check("second_track_at_the_time", len(got) == 2 and got[0] == ("Music", -2.0) and got[1] == ("Music", 0.0), got)


def s_second_track2():
    """Autograph gives a new track's bar the sound's length a moment after the source is set."""
    refresh()
    top = tracks()[0]
    check("second_track_bar", abs(top["segs"][0][0] - 2.0) < 1e-6 and abs(top["segs"][0][1] - 2.0 - S["length"]) < 1e-3 and top["selected"], top)
    call("rename", top["uid"], "Late")
    refresh()
    check("track_renamed", [r["name"] for r in tracks()] == ["Late", "Music"] and [r["number"] for r in tracks()] == ["001", "002"]
          and mix_tracks()[0][0] == "Late", [r["name"] for r in tracks()])
    call("setTime", 0.0)
    refresh()


def s_wave():
    """The bars show the sound's waveform, which the plugin reads from the file itself (WAV)."""
    import ol_wave
    t = track("Music")
    got = dict(call("waveform", t["uid"]))
    peaks = list(got.get("peaks") or [])
    check("waveform_read", bool(t["wave"]) and abs(got.get("rate", 0) - 50.0) < 1e-6 and abs(len(peaks) / 50.0 - S["length"]) < 0.2
          and 0.05 < sum(peaks) / max(1, len(peaks)) and max(peaks or [2.0]) <= 1.0,
          "wave %r, rate %s, %d peaks for %.2f s, loudest %s" % (t["wave"], got.get("rate"), len(peaks), S["length"], max(peaks or [0])))
    canvas = find(object_name="olWave_%d" % t["uid"])
    check("waveform_drawn", canvas is not None and canvas.isVisible() and int(canvas.property("columns") or 0) > 100,
          "canvas %s, columns %s" % (canvas, canvas.property("columns") if canvas is not None else None))
    check("waveform_only_for_wav", ol_wave.peaks("some sound.mp3") is None and dict(call("waveform", layers()[0]["uid"])) == {}, "an mp3, and a layer")


# -- switches and volume

def s_switches():
    m = mix()
    layer = {x.getDisplayName(): x for x in m.getLayers()}
    K.extend(layer.values())
    u = tuid("Music")
    call("toggleFlag", u, "visible")
    refresh()
    check("track_off", layer["Music"].globalEnable.getValue() is False and track("Music")["visible"] is False, track("Music"))
    call("toggleFlag", u, "visible")
    call("toggleFlag", u, "solo")
    refresh()
    check("track_solo", layer["Music"].globalEnable.getValue() is True and layer["Music"].globalSolo.getValue() is True and track("Music")["solo"] is True,
          track("Music"))
    call("toggleFlag", u, "solo")
    call("toggleFlag", u, "locked")       # a track has no lock: nothing happens
    call("toggleFlag", u, "threeD")
    refresh()
    check("track_has_no_lock", track("Music")["locked"] is None and track("Music")["solo"] is False, track("Music"))
    # the speaker by a real click
    button = find(object_name="olVisible_%d" % tuid("Late"))
    check("speaker_button", button is not None and button.isVisible(), button)
    if button is not None:
        click(button)
    refresh()
    check("speaker_click_switches_off", layer["Late"].globalEnable.getValue() is False and track("Late")["visible"] is False, track("Late"))
    if button is not None:
        click(button)
    refresh()
    check("speaker_click_switches_on", layer["Late"].globalEnable.getValue() is True, track("Late"))
    lock = find(object_name="olLock_%d" % u)
    check("no_lock_button", lock is None or not lock.isVisible(), "the lock button of a track: %s" % lock)
    # volume
    call("setVolume", u, -6.0)
    refresh()
    check("volume_set", abs(layer["Music"].volumeGain.getValue() + 6.0) < 1e-6 and abs(track("Music")["volume"] + 6.0) < 1e-6
          and abs(track("Music")["volumeShare"] - 0.7) < 1e-6, track("Music"))
    call("setVolumeShare", u, 1.0)
    refresh()
    check("volume_box_full_is_plus_12", abs(layer["Music"].volumeGain.getValue() - 12.0) < 1e-6, layer["Music"].volumeGain.getValue())
    call("setVolume", u, 0.0)
    S["layer"] = layer


# -- the bar

def s_bar():
    layer = S["layer"]
    u = tuid("Music")
    call("select", u, False, False)
    call("stripBegin", u, "move")
    call("stripDrag", 1.5, 0.0)
    call("stripEnd")
    refresh()
    t = track("Music")
    check("bar_moved", abs(layer["Music"].timeOffset.getValue() + 1.5) < 1e-6 and abs(t["segs"][0][0] - 1.5) < 1e-3
          and abs(t["segs"][0][1] - 1.5 - S["length"]) < 1e-3, "offset %s, bar %s" % (layer["Music"].timeOffset.getValue(), t["segs"]))
    call("stripBegin", u, "out")
    call("stripDrag", -5.0, 0.0)
    call("stripEnd")
    refresh()
    t = track("Music")
    keys = sorted((float(k.time), bool(k.value)) for k in layer["Music"].param("animatedEnabled").getCurve(0).getKeyFrames())
    check("bar_trimmed", abs((t["segs"][0][1] - t["segs"][0][0]) - (S["length"] - 5.0)) < 0.06 and abs(t["segs"][0][0] - 1.5) < 1e-3
          and abs(keys[-1][0] - (S["length"] - 5.0)) < 0.06, "bar %s, on / off keys %s" % (t["segs"], keys))
    call("stripBegin", u, "move")
    call("stripDrag", -1.5, 0.0)
    call("stripEnd")
    refresh()
    check("bar_back", abs(track("Music")["segs"][0][0]) < 1e-3, track("Music")["segs"])


# -- the tree: places that only the Outliner keeps, and the mix's order following the rows

def s_tree():
    b = backend()
    late, music = tuid("Late"), tuid("Music")
    call("dropLayer", late, music, "into")
    refresh()
    got = [(r["name"], r["depth"]) for r in tracks()]
    check("track_below_a_track", got == [("Music", 0), ("Late", 1)] and track("Music")["hasKids"] is True, got)
    check("mix_order_follows_rows", [n for n, _o in mix_tracks()] == ["Music", "Late"], mix_tracks())
    saved = b.save_project().get("audioPlaces") or {}
    check("place_is_saved", any(list(p.values()) for p in saved.values()) and len(audio()["places"]) == 1, saved)
    S["tree_shot"] = True


def s_tree2():
    b = backend()
    late, music = tuid("Late"), tuid("Music")
    capture("4_tree.png")         # in a step of its own: the rows' arrows are drawn a frame after they are made
    # folding the parent hides the track below it
    call("toggleExpanded", music)
    refresh()
    check("fold_hides_the_child", [r["name"] for r in tracks()] == ["Music"], [r["name"] for r in tracks()])
    call("toggleExpanded", music)
    refresh()
    # the place survives the project data being loaded again
    places = dict(b._audio_places)
    b._audio_places = {}
    b._refresh_layers()
    b._refresh_rows()
    flat = [(r["name"], r["depth"]) for r in tracks()]
    b._audio_places = places
    b._refresh_layers()
    b._refresh_rows()
    check("place_is_the_outliners_own", flat == [("Music", 0), ("Late", 0)] and [(r["name"], r["depth"]) for r in tracks()] == [("Music", 0), ("Late", 1)],
          "without the saved places: %s" % flat)
    # and comes back from what the project file keeps (as when the project is opened)
    data = b.save_project()
    b._audio_places = {}
    b.load_project(data)
    refresh(3)
    check("place_loaded_with_the_project", [(r["name"], r["depth"]) for r in tracks()] == [("Music", 0), ("Late", 1)],
          "%s from %s" % ([(r["name"], r["depth"]) for r in tracks()], data.get("audioPlaces")))
    late, music = tuid("Late"), tuid("Music")       # the rows were made anew
    # out again, above Music
    call("dropLayer", late, music, "before")
    refresh()
    check("track_out_again", [(r["name"], r["depth"]) for r in tracks()] == [("Late", 0), ("Music", 0)]
          and [n for n, _o in mix_tracks()] == ["Late", "Music"] and not audio()["places"], "%s %s" % (tracks(), mix_tracks()))
    # tracks stay among the tracks, layers among the layers
    said = []
    b.message.connect(said.append)
    a_uid = next(r["uid"] for r in layers() if r["name"] == "A")
    call("dropLayer", late, a_uid, "into")
    call("dropLayer", a_uid, music, "into")
    refresh()
    check("kinds_do_not_mix", [(r["name"], r["depth"]) for r in tracks()] == [("Late", 0), ("Music", 0)]
          and [(r["name"], r["depth"]) for r in layers()] == [("B", 0), ("A", 0)] and len(said) == 2, "%s %s %s" % (tracks(), layers(), said))
    b.message.disconnect(said.append)


def s_tree_mouse():
    """A real drag: Music's name onto the lower edge of Late's row puts it... above nothing: it
    is dragged to the top edge of Late, which makes it the first track."""
    src = find(object_name="olName_%d" % tuid("Music"))
    dst = find(object_name="olName_%d" % tuid("Late"))
    check("track_names_found", src is not None and dst is not None, "%s %s" % (src, dst))
    if src is None or dst is None:
        return
    drag(src, QPointF(src.width() / 2, src.height() / 2), dst, QPointF(dst.width() / 2, 2))
    refresh()
    check("track_dragged_by_mouse", [r["name"] for r in tracks()] == ["Music", "Late"] and [n for n, _o in mix_tracks()] == ["Music", "Late"],
          "%s %s" % ([r["name"] for r in tracks()], mix_tracks()))


def s_duplicate():
    """Ctrl + drag: a copy of a track, dropped where the line is (the slot the mouse's release
    with Ctrl calls)."""
    music, late = tuid("Music"), tuid("Late")
    S["before_copy"] = track("Music")["segs"]
    call("dropLayerCopy", music, late, "after")
    refresh()
    rows = tracks()
    copy = rows[-1]
    check("track_duplicated", [r["name"] for r in rows] == ["Music", "Late", "Music"] and [n for n, _o in mix_tracks()] == ["Music", "Late", "Music"]
          and backend()._sel == [copy["uid"]] and copy["uid"] != music, "%s %s sel %s" % ([r["name"] for r in rows], mix_tracks(), backend()._sel))
    check("copy_has_the_sound_and_volume", copy["sourceName"] == rows[0]["sourceName"] != "" and copy["volume"] == rows[0]["volume"],
          "%s / %s" % (copy["sourceName"], copy["volume"]))


def s_duplicate2():
    """A few seconds on (Autograph has given the new layer its sound's length meanwhile): the
    copy's bar is the original's, trimmed end included."""
    refresh()
    rows = tracks()
    check("copy_keeps_the_bar", len(rows) == 3 and rows[2]["segs"] == rows[0]["segs"] == S["before_copy"], "%s / %s" % (rows[0]["segs"], rows[-1]["segs"]))
    capture("4b_duplicate.png")
    call("select", rows[-1]["uid"], False, False)
    call("removeSelected")
    refresh()
    check("copy_removed_again", [r["name"] for r in tracks()] == ["Music", "Late"], [r["name"] for r in tracks()])


def s_drop_sounds():
    """A sound dropped from the Project or Sources panel onto the tracks: a new track where the
    line was. The drag's data is what those panels make; here the backend is told what it holds."""
    b = backend()
    real = b._dragged_items
    b._dragged_items = lambda text: [S["item"]] if text == "one sound" else []
    try:
        check("drag_with_a_sound", call("dragHasSound", "one sound") is True and call("dragHasSound", "nothing") is False, "asked for both")
        made = call("dropSounds", "one sound", tuid("Late"), "before")
        refresh(3)
        names = [r["name"] for r in tracks()]
        check("sound_dropped_on_the_tracks", made == 1 and names == ["Music", "Music", "Late"] and [n for n, _o in mix_tracks()] == names
              and tracks()[1]["selected"] is True, "made %s, tracks %s, mix %s" % (made, names, mix_tracks()))
        check("drop_without_a_sound", call("dropSounds", "nothing", tuid("Late"), "before") == 0 and len(tracks()) == 3, len(tracks()))
    finally:
        b._dragged_items = real
    call("select", tracks()[1]["uid"], False, False)
    call("removeSelected")
    refresh(3)
    check("dropped_track_removed", [r["name"] for r in tracks()] == ["Music", "Late"], [r["name"] for r in tracks()])


# -- sections of their own

def s_sections():
    b = backend()
    ids = lambda name: [dict(e)["id"] for e in b.property(name)]      # noqa: E731
    check("audio_sections_default", ids("audioSections") == ["keys", "tree", "source", "settings", "switches"]
          and [dict(e)["title"] for e in b.property("audioSections")][1] == "Audio Tracks", b.property("audioSections"))
    before = ids("sections")
    call("moveAudioSection", "switches", 0)
    check("audio_sections_reorder_alone", ids("audioSections") == ["switches", "keys", "tree", "source", "settings"] and ids("sections") == before,
          "%s | layers: %s" % (ids("audioSections"), ids("sections")))
    call("toggleAudioSection", "source")
    check("audio_section_hidden", "source" not in ids("audioSections") and "source" in ids("sections"), ids("audioSections"))
    menu = [dict(e) for e in call("audioSectionMenu")]
    check("audio_section_menu", [e["checked"] for e in menu if e["id"] == "source"] == [False] and [e["off"] for e in menu if e["id"] == "tree"] == [True], menu)
    state = b.save_state()
    check("audio_sections_in_workspace", state.get("audioSections") == [["switches", True], ["keys", True], ["tree", True], ["source", False], ["settings", True]]
          and state.get("audioOpen") is True, state)
    bar = find(object_name="olAudioSections")
    check("audio_section_bar", bar is not None and bar.isVisible() and abs(bar.width() - root_item().property("treeWidth")) < 1.0, bar)
    capture("5_sections.png")


def s_sections2():
    """The speaker moved with its section: it sits left of the track's name now."""
    u = tuid("Music")
    speaker, name = find(object_name="olVisible_%d" % u), find(object_name="olName_%d" % u)
    eye = find(object_name="olVisible_%d" % next(r["uid"] for r in layers() if r["name"] == "A"))
    lname = find(object_name="olName_%d" % next(r["uid"] for r in layers() if r["name"] == "A"))
    sx = lambda it: it.mapToScene(QPointF(0, 0)).x()      # noqa: E731
    check("switches_first_on_tracks_only", speaker is not None and name is not None and sx(speaker) < sx(name) and sx(eye) > sx(lname),
          "track: speaker %s name %s; layer: eye %s name %s" % (sx(speaker), sx(name), sx(eye), sx(lname)))
    b = backend()
    b.load_state({"audioSections": [["keys", True], ["tree", True], ["source", True], ["settings", True], ["switches", True]]})
    refresh()
    check("audio_sections_loaded", [dict(e)["id"] for e in b.property("audioSections")] == ["keys", "tree", "source", "settings", "switches"],
          b.property("audioSections"))


# -- the head row: fold, and the footer's button

def s_fold():
    b = backend()
    arrow = find(object_name="olAudioFold")
    check("fold_arrow", arrow is not None and arrow.isVisible(), arrow)
    if arrow is not None:
        click(arrow)
    refresh()
    head = find(object_name="olAudioHead")
    check("audio_folded", b.property("audioOpen") is False and not tracks() and pane() is not None and abs(pane().height() - head.height()) < 1.0,
          "open %s, rows %s, pane %s high, head %s" % (b.property("audioOpen"), [r["kind"] for r in rows()], pane().height() if pane() else None, head.height()))
    button = find(object_name="olAudioToggle")
    check("footer_button", button is not None and button.isVisible(), button)
    if button is not None:
        click(button)
    refresh()
    check("audio_shown_again", b.property("audioOpen") is True and len(tracks()) == 2, "open %s, tracks %s" % (b.property("audioOpen"), len(tracks())))


def s_divider():
    """The pane's head is the divider: dragged up, the pane grows and the layers' list shrinks
    by as much. The height is kept in the workspace."""
    b = backend()
    head, p, lst = find(object_name="olAudioDivider"), pane(), find(object_name="olList")
    check("divider_found", head is not None and p is not None, "%s %s" % (head, p))
    if head is None or p is None:
        return
    h0, l0, a0 = p.height(), lst.height(), b.property("audioHeight")
    x = head.width() * 0.75
    drag(head, QPointF(x, head.height() / 2), head, QPointF(x, head.height() / 2 - 60))
    QCoreApplication.processEvents()
    h1, l1 = pane().height(), lst.height()
    check("divider_drag_resizes", abs((h1 - h0) - 60) < 2.0 and abs((l0 - l1) - 60) < 2.0 and b.property("audioHeight") > a0,
          "pane %s -> %s, layers' list %s -> %s, audioHeight %s -> %s" % (h0, h1, l0, l1, a0, b.property("audioHeight")))
    check("divider_height_in_workspace", abs(b.save_state().get("audioHeight", 0) - b.property("audioHeight")) < 0.2, b.save_state().get("audioHeight"))
    capture("5b_divider.png")
    # a double click folds the pane, a second one opens it again
    b.load_state(dict(b.save_state(), audioHeight=40.0))
    check("divider_height_has_a_least", b.property("audioHeight") >= 60.0, b.property("audioHeight"))
    b.setAudioHeight(a0)


# -- the folder: a track's parameters, with keyframes

def s_folder():
    u = tuid("Music")
    call("toggleKeys", u)
    refresh(3)
    prows = [r for r in rows() if r["kind"] in ("param", "pgroup") and r["uid"] == u]
    labels = [r["label"] for r in prows]
    check("track_folder_opens", "Volume Gain (db)" in labels and "Retiming" in labels and all(r.get("audio") for r in prows), labels)
    vol = next((r for r in prows if r["label"] == "Volume Gain (db)"), None)
    S["vol"] = vol
    if vol is None:
        return
    # a keyframe at 3 s on a track whose bar starts at 0, and one at 5 s
    call("setTime", 3.0)
    refresh()
    call("toggleParamKey", vol["id"])
    call("setValue", vol["id"], 0, -12.0)
    call("setTime", 5.0)
    refresh()
    call("setValue", vol["id"], 0, 0.0)
    refresh(3)
    row = next(r for r in rows() if r["id"] == vol["id"])
    check("volume_keyframes", [round(t, 3) for t in row.get("times") or []] == [3.0, 5.0] and track("Music")["keyed"] is True, row.get("times"))
    call("setTime", 4.0)
    refresh()
    check("volume_at_the_time", abs(track("Music")["volume"] + 6.0) < 0.6, track("Music")["volume"])
    capture("6_folder.png")


def s_folder2():
    """The keyframes sit at the bar's own time: moved by 2 s, they are 2 s later."""
    u = tuid("Music")
    call("stripBegin", u, "move")
    call("stripDrag", 2.0, 0.0)
    call("stripEnd")
    refresh(3)
    row = next(r for r in rows() if r["id"] == S["vol"]["id"])
    check("keyframes_move_with_the_bar", [round(t, 3) for t in row.get("times") or []] == [5.0, 7.0], row.get("times"))
    call("setTime", 6.0)
    refresh()
    check("volume_follows_the_bar", abs(track("Music")["volume"] + 6.0) < 0.6, track("Music")["volume"])
    call("stripBegin", u, "move")
    call("stripDrag", -2.0, 0.0)
    call("stripEnd")
    call("toggleKeys", u)
    call("setTime", 0.0)
    refresh()


# -- selection: the Outliner's own for tracks

def s_selection():
    b = backend()
    a_uid = next(r["uid"] for r in layers() if r["name"] == "A")
    call("select", a_uid, False, False)
    call("select", tuid("Late"), False, False)
    refresh(4)          # polls take the Timeline's selection over: the track's must survive them
    check("track_selection_is_kept", [r["name"] for r in tracks() if r["selected"]] == ["Late"] and not [r for r in layers() if r["selected"]],
          "tracks %s, layers %s" % ([r["name"] for r in tracks() if r["selected"]], [r["name"] for r in layers() if r["selected"]]))
    call("select", tuid("Music"), False, True)        # Shift: the range
    check("track_range", sorted(r["name"] for r in tracks() if r["selected"]) == ["Late", "Music"], [r["name"] for r in tracks() if r["selected"]])
    call("selectAll")
    check("select_all_takes_the_tracks", len([r for r in tracks() if r["selected"]]) == 2 and not [r for r in layers() if r["selected"]], rows())
    call("select", a_uid, False, False)
    refresh()
    check("layer_selection_drops_tracks", not [r for r in tracks() if r["selected"]] and [r["name"] for r in layers() if r["selected"]] == ["A"], rows())
    menu = [dict(e).get("label") for e in call("layerMenu", tuid("Music"))]
    check("track_menu", "Rename\u2026" in menu and "Remove" in menu and "Save as Layer Preset\u2026" not in menu and "Switch Off" in menu, menu)
    check("track_menu_is_the_outliners", [dict(e).get("label") for e in call("layerMenuNative", tuid("Music"), '[{"eid": "x"}]')] == menu, "native menu not used")
    check("selection_count", b.property("selectionCount") == 1, b.property("selectionCount"))


# -- the source of a track, by its popup

def s_source():
    slot = find(object_name="olSource_%d" % tuid("Late"))
    check("track_source_slot", slot is not None and slot.isVisible(), slot)
    if slot is not None:
        click(slot)


def s_source2():
    state = pick()
    check("source_popup", state["open"] and len(state["lists"]) == 1 and state["lists"][0]["shown"] == ["Music"], state)
    entry = pick_entry(0, "Music")
    if entry is not None:
        click(entry)


def s_source3():
    refresh()
    check("source_set", not pick()["open"] and track("Late")["sourceName"] == "Music" and len(track("Late")["segs"]) == 1, track("Late"))


# -- removing a track, and the link to the mix

def s_remove():
    b = backend()
    call("select", tuid("Late"), False, False)
    call("removeSelected")
    refresh(3)
    check("track_removed", [r["name"] for r in tracks()] == ["Music"] and [n for n, _o in mix_tracks()] == ["Music"]
          and [r["name"] for r in layers()] == ["B", "A"], "%s %s" % ([r["name"] for r in tracks()], mix_tracks()))
    main = b.property("audioId")
    call("setAudioMix", "")
    refresh(3)
    check("audio_unlinked", b.property("hasAudio") is False and pane() is None
          and S["comp"].param("audioCompLink").getValue() in ("None", ""), "hasAudio %s, link %r" % (b.property("hasAudio"), S["comp"].param("audioCompLink").getValue()))
    call("setAudioMix", S["other"].getProjectItem().getUniqueName())
    refresh(3)
    check("other_mix_linked", b.property("audioName") == "Other Mix" and pane() is not None and b.property("audioCount") == 0 and not tracks(),
          "%s, %s tracks" % (b.property("audioName"), b.property("audioCount")))
    call("setAudioMix", "+")
    refresh(3)
    check("new_mix", b.property("hasAudio") is True and b.property("audioId") not in (main, S["other"].getProjectItem().getUniqueName())
          and len([e for e in call("audioMixList")]) == 5, "%s, list %s" % (b.property("audioName"), [dict(e)["name"] for e in call("audioMixList")]))
    call("setAudioMix", main)
    refresh(3)
    check("first_mix_back", b.property("audioId") == main and [r["name"] for r in tracks()] == ["Music"], [r["name"] for r in tracks()])
    # the other composition has no audio: its rows have no audio part
    call("setComposition", S["second"].getUniqueName())
    b._apply_composition()
    refresh(3)
    check("audio_is_per_composition", b.property("hasAudio") is False and not tracks(), rows())
    call("setComposition", S["comp"].getUniqueName())
    b._apply_composition()
    refresh(3)
    check("audio_back_with_the_composition", b.property("hasAudio") is True and [r["name"] for r in tracks()] == ["Music"], rows())
    capture("7_end.png")


def s_finish():
    close_popups()
    try:
        with open(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Maxon", "Autograph.log"), encoding="utf-8", errors="replace") as f:
            report["qml_warnings"] = [ln.strip()[:300] for ln in f if "autograph_4d/qml" in ln][:40]
    except OSError as e:
        report["qml_warnings"] = ["log not read: %s" % e]
    try:
        with open(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Maxon", "Autograph-autograph_4d.log"), encoding="utf-8", errors="replace") as f:
            report["outliner_log"] = [ln.rstrip()[:300] for ln in f if "outliner:" in ln][:40]
    except OSError as e:
        report["outliner_log"] = ["log not read: %s" % e]
    check("no_qml_warnings", not report["qml_warnings"], report["qml_warnings"][:5])
    check("nothing_failed_quietly", not report["outliner_log"], report["outliner_log"][:5])
    report["finished"] = True
    flush()
    try:
        S["proj"].close(False)
    except Exception:
        report["errors"].append("close: " + traceback.format_exc())
        flush()
    QTimer.singleShot(1000, QCoreApplication.quit)


STEPS = [(5000, s_scene), (600, s_open), (2500, s_maximize), (900, s_basic),
         (500, s_comp_popup), (900, s_comp_popup2), (1200, s_comp_popup3),
         (500, s_audio_popup), (900, s_audio_popup2), (1500, s_audio_popup3), (500, s_second_track), (1200, s_second_track2),
         (900, lambda: capture("3_tracks.png")), (300, s_wave), (500, s_switches), (500, s_bar), (500, s_tree), (900, s_tree2), (700, s_tree_mouse),
         (500, s_duplicate), (4000, s_duplicate2),
         (500, s_drop_sounds), (500, s_sections), (800, s_sections2),
         (600, s_fold), (600, s_divider), (600, s_folder), (700, s_folder2), (500, s_selection),
         (500, s_source), (900, s_source2), (1000, s_source3), (500, s_remove), (600, s_finish)]

# AG_UNTIL: the name of the last step to run before the end (to look at one part of the test)
_until = os.environ.get("AG_UNTIL", "")
if _until in [f.__name__ for _d, f in STEPS]:
    STEPS = STEPS[:[f.__name__ for _d, f in STEPS].index(_until) + 1] + [STEPS[-1]]


def run(i=0):
    if i >= len(STEPS):
        return
    delay, fn = STEPS[i]

    def go():
        try:
            fn()
            step(fn.__name__)
        except Exception:
            report["errors"].append("%s: %s" % (fn.__name__, traceback.format_exc()))
            flush()
        run(i + 1)
    QTimer.singleShot(delay, go)


run()
