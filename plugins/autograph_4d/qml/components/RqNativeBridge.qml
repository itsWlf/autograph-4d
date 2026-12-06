// Bridge to Autograph's own Render Manager, for what the Python API does not offer:
//   - starting a render (RenderManager.startRenders needs a command-line licence; the Render
//     Manager panel's own startRender does not),
//   - the lists of formats, codecs, colour spaces and format presets,
//   - the encoder parameters of an output, and the node objects that hold every setting.
//
// `target` is the Render Manager panel's QML item (found by rq_backend). Everything below is a
// property read resolved here in QML, because PySide cannot convert Autograph's own object
// types. The nested Repeaters mirror the native render tree (render > instance > file); the
// backend walks these delegate items and reads their `node` to get one QObject per entry.
//
// Never call an invokable that returns an object from JavaScript here (model.data(...) for
// example): the QML engine would take ownership of it and Autograph crashes on quit.
import QtQuick
import QtQml.Models
import com.leftangle.AppLib 1.0 as AppLib

Item {
    id: bridge
    visible: false
    width: 0
    height: 0

    property Item target: null
    readonly property QtObject panel: target ? target.exportPanel : null
    readonly property QtObject tree: panel ? panel.renderTreeModel : null
    readonly property bool ready: panel !== null && tree !== null

    // The output and the render instance whose details the panel shows (set by the backend).
    property QtObject fileNode: null
    property QtObject instNode: null

    property QtObject vparams: AppLib.EncoderParamsModel { renderFileModel: bridge.fileNode; paramsType: AppLib.EncoderParamsModel.VideoParamsList }
    property QtObject aparams: AppLib.EncoderParamsModel { renderFileModel: bridge.fileNode; paramsType: AppLib.EncoderParamsModel.AudioParamsList }
    property QtObject mparams: AppLib.EncoderParamsModel { renderFileModel: bridge.fileNode; paramsType: AppLib.EncoderParamsModel.MuxerParamsList }

    // Start the render, as the Render Manager's own button does.
    function start() {
        if (!panel)
            return "no panel"
        panel.startRender(false, false)
        return "ok"
    }

    // A native menu model as a flat list of {id, label, sep, depth}.
    function menuList(m, depth, out) {
        if (!m || !m.entries)
            return out
        var e = m.entries
        for (var i = 0; i < e.length && out.length < 400; ++i) {
            var x = e[i]
            var sub = x.entries && x.entries.length > 0
            out.push({ id: String(x.entryID), label: String(x.text), sep: sub || String(x.entryID) === "", depth: depth })
            if (sub && depth < 3)
                menuList(x, depth + 1, out)
        }
        return out
    }

    // JSON with every choice list of the current output and instance.
    function menus() {
        var r = {}
        r.formats = menuList(fileNode ? fileNode.formatsMenuModel : null, 0, [])
        r.vcodecs = menuList(fileNode ? fileNode.videoCodecsMenuModel : null, 0, [])
        r.acodecs = menuList(fileNode ? fileNode.audioCodecsMenuModel : null, 0, [])
        r.colorspaces = menuList(fileNode ? fileNode.outputColorspaceMenuModel : null, 0, [])
        r.instFormats = menuList(instNode ? instNode.formatsMenuModel : null, 0, [])
        return JSON.stringify(r)
    }

    // The mirror goes stale when rows are removed or moved through the Python API (its nested
    // delegate models lose their rows), so the backend can throw it away and build it again.
    readonly property Item mirrorRoot: mirror.item
    // Make the mirror of the Render Manager's tree anew (after its entries changed).
    function rebuild() {
        mirror.active = false
        mirror.active = true
        return "ok"
    }

    Loader {
        id: mirror
        active: true
        sourceComponent: Component {
            Item {
            Repeater {
                model: DelegateModel {
                    id: m0
                    model: bridge.tree
                    delegate: Item {
                        id: d0
                        objectName: "rqNode"
                        required property var model
                        required property int index
                        property int row: index         // `row` and `node` are read by rq_backend._collect_nodes
                        property QtObject node: model.node
                        Repeater {
                            model: DelegateModel {
                                id: m1
                                model: bridge.tree
                                rootIndex: m0.modelIndex(d0.index)
                                delegate: Item {
                                    id: d1
                                    objectName: "rqNode"
                                    required property var model
                                    required property int index
                                    property int row: index
                                    property QtObject node: model.node
                                    Repeater {
                                        model: DelegateModel {
                                            model: bridge.tree
                                            rootIndex: m1.modelIndex(d1.index)
                                            delegate: Item {
                                                objectName: "rqNode"
                                                required property var model
                                                required property int index
                                                property int row: index
                                                property QtObject node: model.node
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            }
        }
    }
}
