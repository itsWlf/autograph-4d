"""Audio for the Outliner: what Autograph's API says about audio mixes and their tracks, in one
place. No Qt and no state here; ol_backend.py keeps the rows.

How audio is built in Autograph (2027.1, found by probing):

- An **audio mix** is a project item of its own (``Project.createAudioMix``; its main effect is
  an ``Autograph.AudioMix``). It holds **audio layers** (``Autograph.AudioLayer``) the way a
  composition holds layers: ``getLayers()`` is bottom first, ``addLayer`` puts one on top,
  ``moveLayer(old, new)`` and ``removeLayer`` work by those indices.
- A **composition plays one mix**: its Param ``audioCompLink`` ("Audio Source" in its
  properties), a choice whose value is the **unique name of the mix's project item**, "None" (or
  empty, on a new composition) for no audio. The Timeline's second selector sets the same Param.
- An audio layer is made with ``AudioLayer(the mix's project item)`` (with the sound's item
  the constructor fails) and gets its sound as the generator of its ``audioSource`` Param: an
  audio reader of the sound's item (``AVProjectItem.createAudioEffectSharedInstance``; the
  item itself is refused there).
- Its Params: ``enable`` (the speaker switch), ``solo``, ``animatedEnabled`` (on / off
  keyframes: the ends of its bar, set by Autograph to the sound's length when the source is
  given, exactly as ``animatedVisibility`` on a layer), ``timeOffset`` (the bar starts at minus
  the offset), ``outputSpeed``, ``volumeGain`` in dB, ``uiColor``.
- ``TimelinePanel.mapParamToTimelineTime`` does not know audio layers (it answers with the
  time it was given), and ``setSelectedRows`` does not take their rows: the Outliner works out
  the bar's place itself and keeps the selection of audio tracks to itself.
"""
import os

import Autograph

ICONS = "image://plugin-res/com.leftangle.AppLib/Icons/"
ICON_MIX = ICONS + "ProjectWindow/Audio_Mix"
ICON_SOUND = ICONS + "Params/Sound"
ICON_FILM = ICONS + "Medias_Types/Video_and_Sound"
ICON_NONE = ICONS + "Params/Link_OFF"
ICON_NEW = ICONS + "Params/Add_Element"

LINK = "audioCompLink"          # the composition's Param that names its audio mix
NONE = "None"                   # its value for "no audio" (a new composition has "")
VIS = "animatedEnabled"         # an audio layer's on / off keyframes: the ends of its bar
OFFSET = "timeOffset"
SPEED = "outputSpeed"
VOLUME = "volumeGain"
SOURCE = "audioSource"
FLAGS = {"visible": "enable", "solo": "solo"}      # the Outliner's switches -> an audio layer's Params
VOLUME_RANGE = (-48.0, 12.0)    # dB: what the volume box spans from empty to full
INV = Autograph.KeyFrame.InvalidTime
SOUND_TYPES = (".wav", ".mp3", ".aac", ".m4a", ".flac", ".ogg", ".aif", ".aiff")


def _value(p, default=None):
    try:
        v = p.getValue()
        return default if v is None else v
    except Exception:
        return default


def mixes(project):
    """[(project item, AudioMix)] of the project, by name."""
    out = []
    for item in project.getAllProjectItems():
        eff = item.getMainEffectInstance()
        if isinstance(eff, Autograph.AudioMix) and item.getUniqueName():
            out.append((item, eff))
    out.sort(key=lambda e: e[0].getDisplayName().lower())
    return out


def linked_name(comp):
    """The unique name of the audio mix item a composition plays, or ''."""
    if comp is None:
        return ""
    name = str(_value(comp.param(LINK), "") or "")
    return "" if name == NONE else name


def link(comp, item):
    """Make the composition play the mix of this project item (None: no audio)."""
    p = comp.param(LINK)
    if p is None:
        raise RuntimeError("this composition has no audio source to set")
    p.setValue(item.getUniqueName() if item is not None else NONE, INV, 0, True)


def sounds(project):
    """The project's items that have sound, by name: [(item, also a picture)]."""
    out = []
    for item in project.getAllProjectItems():
        try:
            if isinstance(item, Autograph.AVProjectItem) and item.hasAudio() and item.getUniqueName():
                out.append((item, bool(item.hasVideo())))
        except Exception:
            continue
    out.sort(key=lambda e: e[0].getDisplayName().lower())
    return out


def set_source(layer, item):
    """Make a project item's sound the source of an audio layer. Autograph then sets the bar's
    ends (the on / off keyframes) to the sound's length."""
    reader = item.createAudioEffectSharedInstance()
    if reader is None:
        reader = item.getMainAudioEffectInstance()
    layer.param(SOURCE).setGeneratorEffect(reader, 0, True)
    return reader


def add_track(mix_item, mix, item=None, name=""):
    """A new audio layer on top of the mix, playing the item's sound when one is given; named
    after it. Returns the layer (keep it referenced)."""
    layer = Autograph.AudioLayer(mix_item)
    mix.addLayer(layer, True)
    if item is not None:
        set_source(layer, item)
    label = name or (os.path.splitext(item.getDisplayName())[0] if item is not None else "Audio Track")
    if label:
        layer.setDisplayName(label)
    return layer


# What a copy of a track takes over from the original, with keyframes.
COPIED = (VIS, OFFSET, SPEED, VOLUME, "enable", "solo", "uiColor")


def copy_values(src, dst, names=COPIED):
    """Give ``dst`` the values and keyframes that ``src`` has in these Params."""
    for name in names:
        p, q = src.param(name), dst.param(name)
        if p is None or q is None:
            continue
        for d in range(p.numDimensions):
            try:
                if p.hasKeyFrames(d):
                    q.getCurve(d).copy(p.getCurve(d))
                else:
                    q.setValue(p.getValues(INV)[d], INV, d, True)
            except Exception:
                pass


def copy_track(mix_item, mix, layer):
    """A second audio layer like ``layer``, on top of the mix: the same sound, name, place in
    time, speed, volume and switches. Autograph sets a new layer's bar to the sound's length a
    moment after it got its source, so the caller copies VIS once more a little later."""
    new = Autograph.AudioLayer(mix_item)
    mix.addLayer(new, True)
    item = source_item(layer)
    if item is not None:
        set_source(new, item)
    new.setDisplayName(layer.getDisplayName())
    copy_values(layer, new)
    return new


def source_item(layer):
    """The project item whose sound an audio layer plays, or None."""
    try:
        gen = layer.param(SOURCE).getGeneratorEffect(0)
        return gen.getProjectItem() if gen is not None else None
    except Exception:
        return None


def bar(layer):
    """(a, scale): the composition time of an audio layer's time 0, and composition seconds per
    second of the layer. The Timeline cannot be asked for an audio layer; the bar starts at
    minus the time offset, and a speed above 1 makes it shorter. (Checked against Autograph's
    own bars for the offset; the speed's part is by reasoning only.)"""
    offset = float(_value(layer.param(OFFSET), 0.0) or 0.0)
    speed = float(_value(layer.param(SPEED), 1.0) or 1.0)
    scale = 1.0 / speed if speed > 1e-6 else 1.0
    return -offset * scale, scale


def volume01(db):
    """A volume in dB as the share of the volume box that is filled."""
    lo, hi = VOLUME_RANGE
    return max(0.0, min(1.0, (float(db) - lo) / (hi - lo)))


def db_of(share):
    """The volume in dB for a share of the volume box (to a tenth)."""
    lo, hi = VOLUME_RANGE
    return round(lo + max(0.0, min(1.0, float(share))) * (hi - lo), 1)
