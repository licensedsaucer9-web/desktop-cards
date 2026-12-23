import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "../../common"

// The weather card's options: which service to read from, and which place to show (curated, found
// by search, or Automatic = this connection's IP location). A focused layer-shell window at the top
// of the screen (SUPER + ALT + W, or `ipc call cards options`), so it takes the keyboard while it is
// open; Escape closes it. A choice is written straight to the producer's config file and the card
// refetches, so there is no separate Save step. A failed save is shown and the choices stay put.
PanelWindow {
    id: panel

    property bool open: false
    signal applied()
    signal closed()

    readonly property var options: src.value
    readonly property bool ready: !!(options && options.services && options.places)
    readonly property string base: "cd '" + Quickshell.shellDir + "/cards/weather' && exec python3 -m weather "

    property var results: []
    property bool searching: false
    property string searched: ""
    property string searchError: ""
    property string saveError: ""

    // Never assign `open`: shell.qml binds it to root.optionsOpen, and assigning would break that
    // binding for good, leaving the panel deaf to the IPC after it was closed once.
    function close() {
        panel.closed()
    }

    function choose(flag, key) {
        if (setter.running || key === "") return
        // Every interpolated word goes through quote(): a hand-edited config key must never become
        // a second shell command.
        setter.pending = flag + " " + panel.quote(String(key))
        setter.running = true
    }

    // Any place in the world: the geocoder answers, the producer stores the hit so the card
    // keeps working for it even when the geocoder is unreachable later.
    function search(text) {
        var q = text.trim()
        if (q.length < 2 || finder.running) return
        panel.searching = true
        panel.searched = q
        finder.query = q
        finder.running = true
    }

    function quote(text) {
        return "'" + text.replace(/'/g, "'\\''") + "'"
    }

    visible: open
    anchors {
        top: true
        left: true
        right: true
    }
    margins.top: 96
    implicitHeight: box.implicitHeight
    color: "transparent"

    WlrLayershell.namespace: "desktop-cards-options"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.exclusionMode: ExclusionMode.Ignore
    WlrLayershell.keyboardFocus: panel.open ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    mask: Region { item: box }

    onOpenChanged: {
        if (open) {
            src.refresh()
            keyScope.forceActiveFocus()
        }
    }

    JsonSource {
        id: src
        interval: 600000
        command: ["bash", "-c", panel.base + "--options"]
    }

    // Writes the choice, then re-reads the options so the chips follow the new selection. The
    // producer prints the options JSON for exactly this reason: one process, no second read.
    Process {
        id: setter
        property string pending: ""
        command: ["bash", "-c", panel.base + pending]
        running: false
        stderr: StdioCollector { id: setterError }
        stdout: StdioCollector {
            onStreamFinished: {
                var parsed = null
                try {
                    parsed = JSON.parse(this.text)
                } catch (e) {
                    parsed = null
                }
                if (!parsed || parsed.error || !parsed.services) {
                    // The producer refused or could not write: say so and keep what is on screen,
                    // instead of blanking the panel as if the choice had been saved.
                    panel.saveError = parsed && parsed.error ? parsed.error
                                                             : (setterError.text.trim() || "could not save the choice")
                    return
                }
                panel.saveError = ""
                src.value = parsed
                panel.results = []
                panel.searched = ""
                panel.applied()
            }
        }
    }

    Process {
        id: finder
        property string query: ""
        command: ["bash", "-c", panel.base + "--search-place " + panel.quote(finder.query)]
        running: false
        stderr: StdioCollector { id: finderError }
        stdout: StdioCollector {
            onStreamFinished: {
                panel.searching = false
                try {
                    var found = JSON.parse(this.text)
                    panel.results = found.results || []
                    panel.searchError = found.error || ""
                } catch (e) {
                    panel.results = []
                    panel.searchError = finderError.text.trim() || "the search failed"
                }
            }
        }
    }

    FocusScope {
        id: keyScope
        anchors.fill: parent
        focus: panel.open
        Keys.onEscapePressed: panel.close()
        Keys.onPressed: function (event) {
            if (event.key === Qt.Key_W && (event.modifiers & Qt.ControlModifier)) panel.close()
        }
    }

    Rectangle {
        id: box
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(560, panel.screen.width - 2 * Theme.margin)
        implicitHeight: content.implicitHeight + 2 * Theme.pad
        radius: Theme.radius
        color: Theme.cardColor
        border.width: 1
        border.color: Theme.borderColor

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
                    text: "Weather options"
                    color: Theme.accent
                    font.pixelSize: Theme.fontTitle
                    font.bold: true
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: "SUPER + ALT + W"
                    color: Theme.fg(0.45)
                    font.pixelSize: Theme.fontMeta
                }
            }

            Text {
                Layout.fillWidth: true
                visible: panel.saveError !== "" || (!panel.ready && src.error !== "")
                         || (panel.ready && panel.options.error)
                text: panel.saveError !== "" ? panel.saveError
                      : (!panel.ready && src.error !== "" ? src.error
                         : (panel.ready && panel.options.error || ""))
                color: Theme.red
                font.pixelSize: Theme.fontMeta
                elide: Text.ElideRight
            }

            Text {
                text: "Service"
                color: Theme.fg(0.55)
                font.pixelSize: Theme.fontMeta
            }

            Flow {
                Layout.fillWidth: true
                spacing: 6

                Repeater {
                    model: panel.ready ? panel.options.services : []
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool chosen: panel.ready && panel.options.service.key === modelData.key

                        implicitWidth: chipText.implicitWidth + 2 * 8
                        implicitHeight: chipText.implicitHeight + 2 * 4
                        radius: 6
                        color: chosen ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.18)
                                      : Theme.fg(0.04)
                        border.width: 1
                        border.color: chosen ? Theme.accent : Theme.borderColor

                        Text {
                            id: chipText
                            anchors.centerIn: parent
                            text: modelData.label
                            color: chosen ? Theme.accent : Theme.fg(0.80)
                            font.pixelSize: Theme.fontBody
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panel.choose("--set-service", modelData.key)
                        }
                    }
                }
            }

            Text {
                text: "Place"
                color: Theme.fg(0.55)
                font.pixelSize: Theme.fontMeta
                Layout.topMargin: 2
            }

            Flow {
                Layout.fillWidth: true
                spacing: 6

                // Automatic is offered next to the curated places, never as the default: choosing
                // it asks the IP geolocation service once every few hours.
                Rectangle {
                    id: autoChip
                    readonly property bool chosen: panel.ready && panel.options.auto.selected
                    implicitWidth: autoText.implicitWidth + 2 * 8
                    implicitHeight: autoText.implicitHeight + 2 * 4
                    radius: 6
                    color: chosen ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.18)
                                  : Theme.fg(0.04)
                    border.width: 1
                    border.color: chosen ? Theme.accent : Theme.borderColor

                    Text {
                        id: autoText
                        anchors.centerIn: parent
                        text: panel.ready && panel.options.auto.name
                              ? "Automatic (" + panel.options.auto.name + ")" : "Automatic"
                        color: autoChip.chosen ? Theme.accent : Theme.fg(0.80)
                        font.pixelSize: Theme.fontBody
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panel.choose("--set-place", "auto")
                    }
                }

                Repeater {
                    model: panel.ready ? panel.options.places : []
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool chosen: panel.ready && panel.options.place.key === modelData.key

                        implicitWidth: placeText.implicitWidth + 2 * 8
                        implicitHeight: placeText.implicitHeight + 2 * 4
                        radius: 6
                        color: chosen ? Qt.rgba(Theme.accent.r, Theme.accent.g, Theme.accent.b, 0.18)
                                      : Theme.fg(0.04)
                        border.width: 1
                        border.color: chosen ? Theme.accent : Theme.borderColor

                        Text {
                            id: placeText
                            anchors.centerIn: parent
                            text: modelData.region ? modelData.name + ", " + modelData.region : modelData.name
                            color: chosen ? Theme.accent : Theme.fg(0.80)
                            font.pixelSize: Theme.fontBody
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panel.choose("--set-place", modelData.key)
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 26
                    radius: 6
                    color: Theme.fg(0.04)
                    border.width: 1
                    border.color: query.activeFocus ? Theme.accent : Theme.borderColor

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.leftMargin: 8
                        visible: query.text === ""
                        text: "Search any place — Ulan Bator, …"
                        color: Theme.fg(0.35)
                        font.pixelSize: Theme.fontBody
                    }
                    TextInput {
                        id: query
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        verticalAlignment: TextInput.AlignVCenter
                        color: Theme.fg(0.90)
                        font.pixelSize: Theme.fontBody
                        selectByMouse: true
                        clip: true
                        onAccepted: panel.search(text)
                        Keys.onEscapePressed: panel.close()
                    }
                }

                Text {
                    text: panel.searching ? "searching…" : "↵"
                    color: Theme.fg(0.40)
                    font.pixelSize: Theme.fontMeta
                }
            }

            Text {
                Layout.fillWidth: true
                visible: panel.results.length === 0 && panel.searched !== "" && !panel.searching
                text: panel.searchError !== "" ? "search failed: " + panel.searchError
                                                  : "no place called “" + panel.searched + "”"
                color: Theme.red
                font.pixelSize: Theme.fontMeta
            }

            Flow {
                Layout.fillWidth: true
                spacing: 6

                Repeater {
                    model: panel.results
                    delegate: Rectangle {
                        required property var modelData

                        implicitWidth: foundText.implicitWidth + 2 * 8
                        implicitHeight: foundText.implicitHeight + 2 * 4
                        radius: 6
                        color: Theme.fg(0.04)
                        border.width: 1
                        border.color: Theme.borderColor

                        Text {
                            id: foundText
                            anchors.centerIn: parent
                            text: modelData.region ? modelData.name + ", " + modelData.region
                                                   : modelData.name
                            color: Theme.fg(0.80)
                            font.pixelSize: Theme.fontBody
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: panel.choose("--set-place-id", String(modelData.id))
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4
                Text {
                    text: setter.running ? "saving…" : "Choosing applies at once"
                    color: Theme.fg(0.40)
                    font.pixelSize: Theme.fontMeta
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: "Esc closes"
                    color: Theme.fg(0.40)
                    font.pixelSize: Theme.fontMeta
                }
            }
        }
    }
}
