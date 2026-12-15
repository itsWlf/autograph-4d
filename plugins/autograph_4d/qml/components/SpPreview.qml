// Sources: the selected item as a picture with its details beside it.
//
// The picture is the Project panel's own thumbnail: the same item type draws it
// (AppHelper_T.ImageUIItem, which renders compositions and footage and scrubs through them while
// the mouse moves over it), fed with the source the Project panel's grid view uses
// (SpNativeBridge.thumb). Several selected items show an icon instead, an item without a
// picture (a folder, a sound) its own icon.
import QtQuick
import QtQuick.Controls.impl
import com.leftangle.UICore 1.0 as UICore
import com.leftangle.AppHelper.Templates 1.0 as AppHelper_T

Item {
    id: view

    property QtObject bridge: null          // SpNativeBridge: the thumbnail's source
    property var info: ({})                 // sp_backend.previewInfo
    readonly property real u: UICore.Theme.guiScaleFactor
    readonly property int count: info.count ? info.count : 0
    readonly property bool hasPicture: count === 1 && bridge !== null && bridge.thumbReady
    readonly property real aspect: info.aspect > 0 ? info.aspect : frame.width / Math.max(1, frame.height)
    property int renders: 0                 // how often the picture was drawn (test hook)
    property bool drawn: false              // the picture is there and fitted

    function debugState() {     // Test hook: the Sources test calls it by name
        return JSON.stringify({ count: count, picture: hasPicture, drawn: drawn, w: picture.width, h: picture.height,
                                renders: renders, source: "" + picture.source, multi: multiIcon.visible, icon: itemIcon.visible,
                                title: title.text, lines: info.lines ? info.lines : [] })
    }

    // The picture's frame
    Rectangle {
        id: frame
        objectName: "spPreviewFrame"
        width: Math.round(Math.min((view.height) * 16 / 9, view.width * 0.5))
        height: view.height
        color: "#0c0c0c"
        border.width: 1
        border.color: "#2c2c2c"
        clip: true

        // At a broken screen scale the picture ends a fraction short of its item and a line of the
        // checkerboard shows: the outermost pixel is cut off.
        Item {
            anchors.centerIn: parent
            width: picture.width - 2
            height: picture.height - 2
            clip: true
            AppHelper_T.ImageUIItem {
                id: picture
                objectName: "spPreviewPicture"
                // as large as the frame allows in the item's own proportions
                readonly property real boxW: frame.width - 2
                readonly property real boxH: frame.height - 2
                // ImageUIItem fits its picture only when its size changes, and before the first render
                // it does not know the picture's size: one pixel of height goes and comes back
                property int nudge: 0
                property bool fitDue: false
                anchors.centerIn: parent
                width: Math.max(2, Math.round(Math.min(boxW, boxH * view.aspect)))
                height: Math.max(2, Math.round(Math.min(boxH, boxW / view.aspect)) - nudge)
                visible: view.hasPicture
                project: view.bridge ? view.bridge.proj : null
                backgroundColor: "black"
                checkerboardEnabled: view.info.aspect > 0   // else it would fill the bars beside the picture
                timeScrubbingEnabled: true
                inputColorSpace: view.hasPicture ? view.bridge.thumbColorspace : ""
                ocioDisplayName: view.hasPicture ? view.bridge.thumbDisplay : "default"
                ocioViewName: view.hasPicture ? view.bridge.thumbView : "sRGB"
                colorCorrectionEnabled: view.hasPicture && view.bridge.thumbCorrected
                source: view.hasPicture ? view.bridge.thumbSource : undefined
                onImageRendered: {
                    if (fitDue) {
                        fitDue = false
                        nudge = 1
                        settle.restart()
                    }
                    view.drawn = true
                    ++view.renders
                }
            }
        }
        Connections {
            target: view.bridge
            function onThumbSerialChanged() { view.drawn = false; picture.fitDue = true }
        }
        // The composition changed: draw it again when it has been quiet for a moment, not along
        // with a drag. Autograph only says so for a composition that is open in a view; one
        // changed by a script alone is drawn anew when it is selected again.
        Connections {
            target: view.hasPicture ? view.bridge.thumbEffect : null
            ignoreUnknownSignals: true
            function onMustRefreshViews() { again.restart() }
        }
        Connections {
            target: view.hasPicture ? view.bridge.proj : null
            ignoreUnknownSignals: true
            function onAllCachesCleared() { again.restart() }
        }
        Timer { id: settle; interval: 30; onTriggered: picture.nudge = 0 }
        Timer { id: again; interval: 700; onTriggered: if (view.hasPicture) picture.refreshImage() }

        IconImage {     // several items
            id: multiIcon
            objectName: "spPreviewMulti"
            anchors.centerIn: parent
            visible: view.count > 1
            source: Qt.resolvedUrl("../icons/sp_multi.svg")
            sourceSize: Qt.size(48 * view.u, 48 * view.u)
            color: UICore.Theme.textColor
        }
        IconImage {     // a folder, a sound, or a picture still on its way
            id: itemIcon
            objectName: "spPreviewIcon"
            anchors.centerIn: parent
            visible: view.count === 1 && !(view.hasPicture && view.drawn)
            source: view.info.icon ? view.info.icon : ""
            sourceSize: Qt.size(32 * view.u, 32 * view.u)
            color: "transparent"
            opacity: view.hasPicture ? 0.4 : 1
        }
    }

    // The details
    Column {
        x: frame.width + 10 * view.u
        y: 2 * view.u
        width: Math.max(0, view.width - x)
        height: view.height - y
        spacing: 4 * view.u
        clip: true

        UICore.Text {
            id: title
            objectName: "spPreviewTitle"
            width: parent.width
            text: view.info.title ? view.info.title : "Nothing selected"
            font.bold: view.count > 0
            color: view.count > 0 ? UICore.Theme.textColor : UICore.Theme.disabledTextColor
            elide: Text.ElideMiddle
            CutTip {}
        }
        // As many columns as fit; what is below the edge is reached with the wheel.
        Flickable {
            id: lines
            objectName: "spPreviewLines"
            width: parent.width
            height: parent.height - title.height - parent.spacing
            contentHeight: flow.height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            property string shownFor: ""
            readonly property int columns: Math.max(1, Math.floor(width / (170 * view.u)))
            Flow {
                id: flow
                width: lines.width
                spacing: 0
                Repeater {
                    model: view.info.lines ? view.info.lines : []
                    Item {
                        id: line
                        required property var modelData
                        readonly property bool path: modelData.k === "Path"
                        width: path ? flow.width : Math.floor(flow.width / lines.columns)
                        height: value.implicitHeight + 1
                        UICore.Text {
                            id: label
                            width: Math.min((view.count > 1 ? 100 : 66) * view.u, line.width * 0.6)
                            text: line.modelData.k
                            color: UICore.Theme.disabledTextColor
                            elide: Text.ElideRight
                            CutTip {}
                        }
                        UICore.Text {
                            id: value
                            x: label.width + 4 * view.u
                            width: Math.max(0, line.width - x - 4 * view.u)
                            text: line.modelData.v
                            elide: line.path ? Text.ElideLeft : Text.ElideRight     // a path says most at its end
                            CutTip {}
                        }
                    }
                }
            }
        }
    }
    Connections {
        target: view
        function onInfoChanged() { if (title.text !== lines.shownFor) { lines.shownFor = title.text; lines.contentY = 0 } }
    }
    Rectangle {     // where the details are scrolled to
        visible: lines.interactive
        x: view.width - width
        y: lines.parent.y + lines.y + lines.height * lines.contentY / Math.max(1, lines.contentHeight)
        width: 2 * view.u
        height: lines.height * lines.height / Math.max(1, lines.contentHeight)
        radius: width / 2
        color: "#5a5a5a"
    }
}
