import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import "../../common"

// Every repository with its status and why, latest event first. A focused layer-shell window like the weather
// options (SUPER + ALT + R, or `ipc call cards repos`); Escape or the same binding closes it. It only shows what
// the repos card already has: shell.qml hands it the card's data.
PanelWindow {
    id: panel

    property bool open: false
    property var info: null
    property string failure: ""
    signal dismissed()

    // Never assign `open`: shell.qml binds it to root.reposOpen.
    function close() {
        panel.dismissed()
    }

    function tint(state) {
        if (state === "working") return Theme.blue
        if (state === "stale") return Theme.orange
        return Theme.green
    }

    function scroll(by) {
        var max = Math.max(0, list.contentHeight - list.height)
        list.contentY = Math.max(0, Math.min(max, list.contentY + by))
    }

    // Column widths shared by the headings and the rows; notes take the rest and wrap.
    readonly property int nameWidth: 170
    readonly property int visibilityWidth: 54
    readonly property int eventWidth: 100
    readonly property int statusWidth: 64

    visible: open
    anchors {
        top: true
        left: true
        right: true
    }
    margins.top: 96
    implicitHeight: box.implicitHeight
    color: "transparent"

    WlrLayershell.namespace: "desktop-cards-repos"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.exclusionMode: ExclusionMode.Ignore
    WlrLayershell.keyboardFocus: panel.open ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    mask: Region { item: box }

    onOpenChanged: {
        if (open) {
            list.contentY = 0
            keyScope.forceActiveFocus()
        }
    }

    FocusScope {
        id: keyScope
        anchors.fill: parent
        focus: panel.open
        Keys.onEscapePressed: panel.close()
        Keys.onPressed: function (event) {
            if (event.key === Qt.Key_W && (event.modifiers & Qt.ControlModifier)) panel.close()
            else if (event.key === Qt.Key_Down) panel.scroll(40)
            else if (event.key === Qt.Key_Up) panel.scroll(-40)
            else if (event.key === Qt.Key_PageDown) panel.scroll(list.height)
            else if (event.key === Qt.Key_PageUp) panel.scroll(-list.height)
        }
    }

    Rectangle {
        id: box
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(880, (panel.screen ? panel.screen.width : 880) - 2 * Theme.margin)
        implicitHeight: content.implicitHeight + 2 * Theme.pad
        radius: Theme.radius
        // A table over other windows must stay readable: as opaque as a peeked card.
        color: Qt.rgba(Theme.background.r, Theme.background.g, Theme.background.b, 0.95)
        border.width: 1
        border.color: Theme.fg(0.25)

        ColumnLayout {
            id: content
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.pad
            spacing: Theme.rowSpacing + 2

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "Repos"
                    color: Theme.accent
                    font.pixelSize: Theme.fontTitle
                    font.bold: true
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: "SUPER + ALT + R"
                    color: Theme.fg(0.45)
                    font.pixelSize: Theme.fontMeta
                }
            }

            Text {
                Layout.fillWidth: true
                visible: panel.failure !== "" || panel.info === null
                text: panel.failure !== "" ? panel.failure : "loading…"
                color: panel.failure !== "" ? Theme.red : Theme.fg(0.45)
                font.pixelSize: Theme.fontMeta
                elide: Text.ElideRight
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Repeater {
                    model: [["repository", panel.nameWidth], ["visibility", panel.visibilityWidth],
                            ["last event", panel.eventWidth], ["status", panel.statusWidth], ["notes", -1]]
                    delegate: Text {
                        required property var modelData
                        text: modelData[0]
                        color: Theme.fg(0.45)
                        font.pixelSize: Theme.fontMeta
                        Layout.preferredWidth: modelData[1]
                        Layout.fillWidth: modelData[1] < 0
                    }
                }
            }

            ListView {
                id: list
                Layout.fillWidth: true
                // As tall as its rows, up to what the screen has room for; then it scrolls.
                Layout.preferredHeight: Math.min(contentHeight,
                                                 (panel.screen ? panel.screen.height : 800) - 96 - 150)
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                spacing: 3
                model: panel.info ? panel.info.rows : []

                delegate: RowLayout {
                    id: line
                    required property var modelData
                    width: list.width
                    spacing: 10

                    Text {
                        text: line.modelData.name
                        color: Theme.fg(0.90)
                        font.pixelSize: Theme.fontBody
                        elide: Text.ElideRight
                        Layout.preferredWidth: panel.nameWidth
                        Layout.alignment: Qt.AlignTop
                    }
                    Text {
                        text: line.modelData.visibility
                        color: Theme.fg(0.55)
                        font.pixelSize: Theme.fontBody
                        Layout.preferredWidth: panel.visibilityWidth
                        Layout.alignment: Qt.AlignTop
                    }
                    Text {
                        text: line.modelData.last_event
                        color: Theme.fg(0.55)
                        font.pixelSize: Theme.fontBody
                        Layout.preferredWidth: panel.eventWidth
                        Layout.alignment: Qt.AlignTop
                    }
                    Text {
                        text: "● " + line.modelData.status
                        color: panel.tint(line.modelData.status)
                        font.pixelSize: Theme.fontBody
                        Layout.preferredWidth: panel.statusWidth
                        Layout.alignment: Qt.AlignTop
                    }
                    Text {
                        text: line.modelData.notes
                        color: Theme.fg(0.75)
                        font.pixelSize: Theme.fontBody
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: !panel.info ? ""
                          : "updated " + panel.info.updated + (panel.info.stale ? " · " + panel.info.age : "")
                    color: panel.info && panel.info.stale ? Theme.yellow : Theme.fg(0.40)
                    font.pixelSize: Theme.fontMeta
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: "↑ ↓ scroll · Esc closes"
                    color: Theme.fg(0.40)
                    font.pixelSize: Theme.fontMeta
                }
            }
        }
    }
}
