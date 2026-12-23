# Custom widgets in a panel

Can a Python panel have its own widgets? **Yes.** Two kinds were built and run in Autograph 2027.0.0 on 2026-11-25. Both live in `plugins/widget_gallery` (tab **Custom widgets**). Read [python-panels.md](python-panels.md) first for the panel itself.

| Kind | Example | Status |
|---|---|---|
| Reusable QML component in its own `.qml` file, custom drawn, with its own properties and signals | `qml/components/RotaryKnob.qml` | **tested**: renders; `moved(real)` reached the page handler |
| Layout-only QML component with a `default property alias` | `qml/components/Section.qml` | **tested**: every page uses it |
| QML item implemented in Python (`QQuickPaintedItem` subclass, painted with `QPainter`), registered with `qmlRegisterType` | `wg_items.py` → `Sparkline` | **tested**: renders, takes `values` from a Python property, and repaints when Python changes them |
| `QObject` handed to QML as a property (properties, slots, signals) | `wg_backend.py` → `backend` | **tested**: see python-panels.md |

Real mouse and keyboard input: the user tried the whole gallery by hand on 2026-11-25 and reported that everything worked, with one complaint: the knobs were "a bit weird to control". The knob's drag handling was reworked the same day (see "Draggable widgets" below). The reworked knob loads and answers `setFromUser()` in the smoke test, but its feel under a real mouse has **not** been re-checked by a person. The smoke test cannot judge that: it drives items programmatically.

## 1. QML components (no Python needed)

Put the component in its own file and import the folder by relative path:

```qml
// pages/CustomWidgetsPage.qml
import "../components"            // every Xxx.qml in that folder becomes type Xxx
RotaryKnob {
    label: "Hue"; from: 0; to: 360; value: 200
    onMoved: function(v) { console.log("hue", v) }
}
```

The component declares its API with `property`, `signal` and functions. Drawing can use `QtQuick.Shapes` (RotaryKnob uses `Shape`/`PathAngleArc` with `preferredRendererType: Shape.CurveRenderer`, **tested**), `Canvas`, or plain `Rectangle`s. For a matching look, take colours and fonts from Autograph's theme singleton, e.g. `UICore.Theme.lightBackgroundColor`, `UICore.Theme.disabledTextColor` and `UICore.Theme.guiMainFont`; see [qml-uicore-controls.md](qml-uicore-controls.md).

Gotchas:
- Directory imports are resolved from the importing file's URL. They work from files loaded with `QUrl.fromLocalFile(...)` (**tested**). QML loaded from a string with `setData()` has no folder to resolve against (**inferred**).
- The panel's "Reload QML" did not pick up edits to these imported component files. Restart Autograph to see them (**tested**).

### Draggable widgets

The first version of `RotaryKnob.qml` passed every scripted check and still felt wrong by hand. The user did not say which part felt wrong, so the three causes below are **inferred** from reading the code; all three were fixed. Build them into any widget the user drags:

- **Set `preventStealing: true` on the `MouseArea`.** A panel page usually sits in a `ScrollView`. Without it, the Flickable takes over a vertical drag after a few pixels and scrolls the page instead of turning the knob.
- **Accumulate movement since the last event.** The first version computed the value from the total distance since the press, times a Shift "fine" factor, so pressing or releasing Shift mid-drag made the value jump. Keep an unrounded running value and add each event's delta to it; round to `stepSize` only when publishing.
- **Accept the obvious gestures.** The first version responded to vertical movement only, which is not discoverable on a round control. The knob now takes up or right as increase, and shows a resize cursor.

One more trap for any widget with a writable `value`: assigning `value` inside the component removes a `value: something` binding set by the page, so the widget stops following Python after the first drag. Qt's own `Slider` behaves the same way. Bind from outside with a `Binding { target: knob; property: "value"; value: backend.value }` element, which survives the assignment (**tested** to load; the first knob on the page uses it).

Have a person try any new draggable widget before calling it done.

### `parent` inside a non-Item object (tested)

The knob's pointer line drifted off the knob as it turned. Its `transform: Rotation { origin.y: parent.height / 2 - 4 }` meant "half the knob body", but `Rotation` is not an `Item` and has no `parent` of its own, so QML resolved the bare `parent` against the component's root object: the knob's container on the page. The pivot was therefore somewhere outside the knob. The same applies inside `ShapePath`, `Binding`, `Connections`, `Timer` and any other non-visual object.

Give the Item an `id` and name it: `origin.y: pointer.height`. Fixed on 2026-11-25 and checked in a screenshot at three values: the line now starts at the knob's centre and points at the end of the coloured arc.

A scripted test did not catch this, because the value and signals were right. Look at the screenshot of any custom-drawn widget at more than one value.

## 2. Python-implemented QML items

```python
# wg_items.py
from PySide6.QtCore import Property, Signal
from PySide6.QtQuick import QQuickPaintedItem
class Sparkline(QQuickPaintedItem):
    valuesChanged = Signal()
    pointClicked = Signal(int, float)
    ...
    values = Property("QVariantList", _get, _set, notify=valuesChanged)
    def paint(self, painter): ...            # QPainter on the item's texture

# init.py, inside createMainItem() before creating any QML that imports it
from PySide6.QtQml import qmlRegisterType
qmlRegisterType(wg_items.Sparkline, "WidgetGallery.Python", 1, 0, "Sparkline")
```

```qml
import WidgetGallery.Python 1.0
Sparkline { values: backend.samples; lineColor: "#4fb3ff"; onPointClicked: (i, v) => ... }
```

- Registering in `createMainItem()` worked (**tested**). The example does it there, guarded to run once, so nothing touches QML during start-up. Registering at import time is **untested**.
- The type registry is global to the process and shared with Autograph and every other plugin, so pick a unique import URI (**inferred**).
- The QML engine creates these items and C++ owns them. Autograph quit cleanly with a `Sparkline` alive in the panel (**tested**, exit code 0), provided the panel instance itself was kept referenced (python-panels.md, gotcha 1).
- `QQuickPaintedItem` renders through a texture via QPainter, which suits small widgets. For heavy drawing, a `QQuickItem` with `updatePaintNode()` returning scene-graph nodes is the faster route; that is **untested** here.

## 3. What did not work or needs care

- `QtQuick.Controls.ItemDelegate` as a `ListView` delegate drew nothing in this host, although the delegates existed, were visible and had their text set. Setting `palette.text` did not help, and `Label` delegates draw fine (**observed**; cause unknown).
- Autograph's own `UICore` controls are not interchangeable with Qt Quick Controls of the same name (`UICore.ScrollView`, `UICore.ComboBox`, `UICore.LinkButton`); see qml-uicore-controls.md.
- The documented API has no hook for adding a widget to Autograph's own panels (Inspector, Timeline). A script can do it all the same, by giving the native panel's content item a child of its own (**tested** 2026-12-20 on 2027.1.0; how, and what to watch out for, is in [takeover.md](takeover.md)).
