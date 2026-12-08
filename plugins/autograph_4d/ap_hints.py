"""Presentation hints the Python API does not expose: tab layout, units, ranges, labels.

Autograph's API gives a Param's class, name, dimensions and value, but not its unit, range,
step or whether the native Inspector hides it. Everything here is keyed by unique name and is
safe to extend: an unknown Param simply gets a plain number field.
"""
import re

# Tabs for a 2D layer: (tab id, label, unique names of the top-level form items it holds).
# None collects whatever no other tab claimed.
LAYER2D_TABS = [
    ("source", "Source", ["source"]),
    ("position", "Position", ["transform", "transform3D", "transformBeforeModifiers"]),
    ("mask", "Mask", ["mask", "maskOptions"]),
    ("blend", "Blend", ["enabled", "compOpts"]),
    ("time", "Time", ["retiming", "motionBlur"]),
    ("misc", "Misc", None),
]

# Tabs for generators and modifiers. Autograph gives each of them a single "General" tab; these
# tables split that tab so that a long list (the Cloner has more than fifty rows) stays readable.
# The same tabs are used when the effect is opened on its own (breadcrumb) and when it is shown
# in place below the value it is applied to (nested tabs, as in Cinema 4D).
#
# EFFECT_TABS: one entry per effect, recognised by a Param only that effect has (its unique
# name; this survives the user renaming the effect). Each tab is (tab id, label, unique names
# of the top-level Params it holds). Whatever no tab claims goes to the first tab, "General".
# To give another effect tabs, add an entry. A Param's unique name is what
# Param.getUniqueName() returns (print them from a script run inside Autograph).
EFFECT_TABS = [
    ("instanceMode", [                      # Cloner
        ("transform", "Transform", [
            "transformDim0", "accumTransform", "accumCentered", "appliesToFirstInstance",
            "transformDim1", "accumTransform1", "accumCentered1", "appliesToFirstInstance1",
            "transformDim2", "accumTransform2", "accumCentered2", "appliesToFirstInstance2",
            "transformDim3", "accumTransform3", "accumCentered3", "appliesToFirstInstance3"]),
        ("index", "Index", [
            "layerIndexMode", "layerIndex", "layerIndexStartOffset", "layerIndexStep",
            "layerIndexWrapMode", "layerIndexRandomSeed", "instanceIndexMode", "instanceShuffleSeed"]),
        ("time", "Time", [
            "timeOffset", "accumTimeOffset", "applyTimeOffsetToFirst", "instanceStartTime",
            "instanceDuration", "timeOffsetMode"]),
        ("blend", "Blend", [
            "opacity", "accumOpacity", "applyOpacityToFirst", "invertInstanceOpacity", "blendMode"]),
        ("mblur", "Motion Blur", [
            "motionBlurSettings", "mbQualityMode", "mbSamples", "mbQuality", "shutterAngle",
            "shutterPhaseType", "customPhase"]),
    ]),
]

# A media file (footage, an image sequence): its reader has one long tab (two, "Video" and
# "Audio", when the file has sound). Marker Param -> the tabs split off; what is left over is
# named and placed by EFFECT_REST.
EFFECT_TABS.append(("inputFile", [
    ("source", "Source", ["inputFile", "beforeFirst", "afterLast", "missingFrameMode", "proxyFile", "proxyMode",
                          "enableCaching", "fpsOverride"]),
    ("aspect", "Aspect", ["autoCropAlpha", "centered", "reformatMode", "outputFormat", "output_width", "output_height",
                          "pixelAspect", "constraint", "mirror_h", "mirror_v", "turn_90_ccw"]),
]))
# What the rest of a split effect is called and where it goes: marker -> (label, position).
# Without an entry it is "General", first.
EFFECT_REST = {"inputFile": ("Video", 1)}

# Tabs for layers that are not 2D layers (camera, light, mesh, material, 3D asset, audio):
# Autograph gives them one "General" tab. Every such layer gets its base settings on a tab
# named after what it is, then "Transform" (always a tab of its own), then the tabs listed
# here, then "Time".
# (marker Param of the layer's main tab, label of the base tab, [(tab id, label, names)])
LAYER_KINDS = [
    ("camera", "Camera", []),
    ("meshParam", "Mesh", [("material", "Material", ["material"])]),
    ("light_type", "Light", [("shadow", "Shadow", ["enable_shadow", "shadowOptions"]),
                             ("environment", "Environment", ["texture_map"])]),
    ("materialParam", "Material", []),
    ("scene", "Scene", []),
    ("audioSource", "Audio", []),
]
LAYER_TIME = ["retiming", "time_offset", "enableTimeRemap", "timeRemap", "outputSpeed", "enableVisibilityRetime",
              "reverseTime", "motionBlur"]

# COMMON_TABS: applied to every other effect with at least COMMON_TABS_MIN top-level Params.
# A tab appears only when the effect has some of its Params.
COMMON_TABS = [
    ("format", "Format", ["output_format_mode", "format_preset", "formatRect", "par",
                          "crop_to_comp", "cropToComp"]),
    ("mblur", "Motion Blur", ["motionBlurAlgo", "motionBlurSettings", "mbQualityMode", "mbQuality",
                              "mbSamples", "divisions", "shutterAngle", "shutterPhaseType",
                              "customPhase"]),
]
COMMON_TABS_MIN = 10


def effect_tabs(names):
    """Tab split for an effect whose main tab holds the Params ``names`` (unique names, in
    order). Returns [(tab id, label, set of names)] with the "General" rest first, or None when
    the effect keeps its single tab."""
    present = set(names)
    spec = None
    rest_label, rest_at = "General", 0
    for marker, tabs in EFFECT_TABS:
        if marker in present:
            spec = tabs
            rest_label, rest_at = EFFECT_REST.get(marker, (rest_label, rest_at))
            break
    if spec is None:
        if len(names) < COMMON_TABS_MIN:
            return None
        spec = COMMON_TABS
    out, claimed = [], set()
    for tab_id, label, members in spec:
        mine = set(members) & present - claimed
        if mine:
            out.append((tab_id, label, mine))
            claimed |= mine
    rest = present - claimed
    if not out or not rest - {"enabled"}:
        return None
    out.insert(min(rest_at, len(out)), ("general", rest_label, rest))
    return out


def layer_tabs(names, transforms):
    """Tab split for a layer that is not a 2D layer, whose main tab holds the Params ``names``;
    ``transforms`` are the names of its transforms among them. Returns [(tab id, label, set of
    names)]: the base tab (named after the kind of layer), "Transform", the kind's own tabs,
    "Time"; or None when nothing would be split off."""
    present = set(names)
    label, extra = "General", []
    for marker, kind_label, tabs in LAYER_KINDS:
        if marker in present:
            label, extra = kind_label, tabs
            break
    spec = [("transform", "Transform", list(transforms))] + list(extra) + [("time", "Time", LAYER_TIME)]
    out, claimed = [], set()
    for tab_id, tab_label, members in spec:
        mine = set(members) & present - claimed
        if mine:
            out.append((tab_id, tab_label, mine))
            claimed |= mine
    rest = present - claimed
    if not out or not rest:
        return None
    return [("general", label, rest)] + out


# Never shown: internal storage the native Inspector does not show either.
HIDDEN = {"quaternion", "uiColor", "reverseTimeLayerRange"}

_PCT = {"scale": 100.0, "suffix": "%", "decimals": 1}
_DEG = {"suffix": "°", "decimals": 1}
_PX = {"suffix": "px", "decimals": 1}
_INT = {"isInt": True, "decimals": 0, "step": 1.0}
_UNIT01 = {"decimals": 2, "min": 0.0, "max": 1.0, "showRange": True, "step": 0.01}

# By unique name of the Param.
NUMERIC = {
    "opacity": dict(_PCT, min=0.0, max=100.0, showRange=True),
    "scale": _PCT,
    "rotation": _DEG,
    "shutterAngle": _DEG,
    "customPhase": _DEG,
    "retimeShutterAngle": _DEG,
    "autoSmoothAngle": _DEG,
    "amount": _UNIT01,
    "mix_with_source": _UNIT01,
    "mbQuality": _UNIT01,
    "mask_threshold": _UNIT01,
    "iteration": _INT,
    "mbSamples": _INT,
    "retimeShutterSamples": _INT,
    "divisions": _INT,
    "bevelSegments": _INT,
    "horizontalInVerticalNb": _INT,
    "time_offset": {"suffix": "s", "decimals": 3},
    "timeRemap": {"suffix": "s", "decimals": 3},
}

# Pixel units only make sense on the 2D transform (3D positions are in half-comp-widths).
PX_IN_TRANSFORM2D = {"position", "anchorPoint"}

RECT_NAMES = {"formatRect", "textBox"}


def numeric_hint(name, parent_class, nd):
    """How a numeric Param is shown and edited: scale (stored value to shown value), suffix,
    decimals, step, range. The API tells none of this, so it comes from the tables above, by the
    Param's unique name and its parent's class."""
    h = {"scale": 1.0, "suffix": "", "decimals": 2, "isInt": False, "step": 0.0,
         "min": -1e12, "max": 1e12, "showRange": False}
    if name in NUMERIC:
        h.update(NUMERIC[name])
    elif parent_class == "Transform2DParam" and name in PX_IN_TRANSFORM2D:
        h.update(_PX)
    return h


# Checkboxes that are shown as one row of buttons ("Channels: Red Green Blue Alpha") when
# they follow each other: display names, lower case. At least CHANNEL_RUN_MIN of them in a row.
CHANNEL_LABELS = ("red", "green", "blue", "alpha")
# Text values that hold program code: they get a tall editor with a fixed-width font (a text
# value with line breaks in it gets one too).
CODE_PARAMS = {"shader_source"}
CHANNEL_RUN_MIN = 3


def is_color(name, label, nd):
    """True for a four-dimensional Param that is a colour, told by its name or label (the API
    has no colour type)."""
    return nd == 4 and ("color" in name.lower() or "colour" in label.lower() or "color" in label.lower())


def dim_labels(name, label, nd, parent_class):
    """The letters in front of a Param's fields: X Y Z W, R G B A for a colour, L B R T for a
    rectangle."""
    if nd == 1:
        return ["R"] if name == "rotation" else [""]
    if is_color(name, label, nd):
        return ["R", "G", "B", "A"]
    if name in RECT_NAMES:
        return ["L", "B", "R", "T"]
    return ["X", "Y", "Z", "W"][:nd]


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def humanize(entry_id):
    """Menu entries come without labels through the API; make 'SourceOver' read 'Source Over'."""
    if not entry_id or " " in entry_id or "(" in entry_id:
        return entry_id
    text = _CAMEL.sub(" ", entry_id.replace("_", " ")).strip()
    return text[:1].upper() + text[1:]


_SEP = re.compile(r"^sep[A-Z0-9]")


def looks_like_separator(entry_id):
    """True when a dropdown entry's ID has the form Autograph gives its separators and headings."""
    return bool(_SEP.match(entry_id or ""))
