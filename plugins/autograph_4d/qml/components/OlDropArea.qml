// Drops from the Project panel (a composition, footage) onto the Outliner. The Timeline's own
// composition panel checks the drag and creates the layer in its active composition, which
// is the Outliner's. Only the line that shows where the layer will go is ours: the Timeline
// would place it by its own (hidden) rows. Outliner.qml draws the line (hover) and moves the
// new layer there afterwards (aboutToDrop / finished).
// Over a layer's source input the drop is ours instead: slotAt(x, y) (set by Outliner.qml) tells
// which layer's input is there, hoverSlot / droppedOnSlot report it, the Timeline is not asked.
// timelineItem is the Timeline's QML item (ol_backend finds it).
import QtQuick
import com.leftangle.AppLib 1.0 as AppLib

Item {
    id: root
    property Item timelineItem: null
    readonly property QtObject panel: timelineItem ? timelineItem.compositionPanel : null

    property var slotAt: null           // function(x, y) -> uid of the layer whose source input is there, or -1
    signal hoverSlot(int uid)
    signal droppedOnSlot(int uid, string data)
    // A layer preset dragged from the Presets panel: ours entirely (the Timeline does not know it).
    // presetCheck(data) says whether the drag holds one; Outliner.qml makes the layer where the
    // line is.
    property var presetCheck: null
    signal presetDropped(string data)
    signal hover(real y)
    signal aboutToDrop()
    signal finished(bool dropped)

    Item { id: noIndicator; visible: false }

    DropArea {
        id: area
        anchors.fill: parent
        readonly property string projectKey: "ProjectPanelDragMimeTypeKey"
        readonly property string presetKey: "application/x-ag4d-preset"     // must match Presets.qml presetMime

        function slotUnder(drag) { return root.slotAt ? root.slotAt(drag.x, drag.y) : -1 }

        function isPreset(drag) {
            return drag.keys.indexOf(presetKey) >= 0 && !!root.presetCheck && root.presetCheck("" + drag.getDataAsString(presetKey))
        }

        // A drag entered or moved: take it only if it comes from the Project panel. Over a layer's
        // source input it is ours; elsewhere the Timeline's own drop code decides.
        function check(drag, isEnter) {
            drag.accepted = false
            if (drag.keys.indexOf(presetKey) >= 0) {
                drag.accepted = isPreset(drag)
                if (drag.accepted)
                    root.hover(drag.y)
                return
            }
            if (drag.keys.indexOf(projectKey) < 0)
                return
            var uid = slotUnder(drag)
            root.hoverSlot(uid)
            if (uid >= 0) {
                drag.accepted = true
                return
            }
            if (!root.panel)
                return
            drag.accepted = root.panel.isDropAccepted(true, drag.source, AppLib.CompositionPanel.ProjectPanelDrag,
                                                      drag.getDataAsArrayBuffer(projectKey), drag.x, drag.y, isEnter, noIndicator, 0)
            if (drag.accepted)
                root.hover(drag.y)
        }
        onEntered: function(drag) { check(drag, true) }
        onPositionChanged: function(drag) { check(drag, false) }
        onDropped: function(drop) {
            drop.accepted = false
            if (drop.keys.indexOf(presetKey) >= 0) {
                drop.accepted = isPreset(drop)
                if (drop.accepted)
                    root.presetDropped("" + drop.getDataAsString(presetKey))
                root.finished(false)
                return
            }
            var uid = drop.keys.indexOf(projectKey) >= 0 ? slotUnder(drop) : -1
            if (uid >= 0) {
                drop.accepted = true
                if (root.panel)
                    root.panel.dragExited()
                root.droppedOnSlot(uid, drop.getDataAsString(projectKey))
                root.finished(false)
                return
            }
            if (!root.panel || drop.keys.indexOf(projectKey) < 0) {
                root.finished(false)
                return
            }
            root.aboutToDrop()
            drop.accepted = root.panel.onDrop(true, drop.source, AppLib.CompositionPanel.ProjectPanelDrag,
                                              drop.getDataAsArrayBuffer(projectKey), drop.x, drop.y, false)
            root.finished(drop.accepted)
        }
        onExited: {
            if (root.panel)
                root.panel.dragExited()
            root.finished(false)
        }
    }
}
