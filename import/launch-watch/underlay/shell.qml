import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    readonly property string stateHome: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state"))
    readonly property string themeDir: stateHome + "/omarchy/current/theme"

    // Sit directly above the ai-usage underlay, whatever its height: its real top edge is read from
    // Hyprland's layer list every 2 seconds (the card grows with every provider row). 262 is the fallback
    // (ai-usage 214px tall + 24px bottom margin + 24px gap) until the first reading or when ai-usage is not running.
    readonly property string below: "ai-usage-underlay"
    readonly property int gap: 24
    property int bottomClearance: 262

    function placeAbove(raw) {
        try {
            var data = JSON.parse(raw)
            var screenHeight = hudWindow.screen ? hudWindow.screen.height : 0
            var top = -1
            for (var monitor in data) {
                var levels = data[monitor].levels || {}
                for (var level in levels) {
                    var layers = levels[level]
                    for (var i = 0; i < layers.length; i++) {
                        if (layers[i].namespace === root.below) top = layers[i].y
                    }
                }
            }
            if (top >= 0 && screenHeight > 0) {
                var clearance = screenHeight - top + root.gap
                if (clearance !== root.bottomClearance) root.bottomClearance = clearance
            }
        } catch (e) {
            // keep the previous position
        }
    }

    Process {
        id: layersProc
        command: ["hyprctl", "layers", "-j"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: root.placeAbove(this.text)
        }
    }

    Timer {
        interval: 2000
        running: true
        repeat: true
        onTriggered: if (!layersProc.running) layersProc.running = true
    }

    // Column widths keep every date and time on the same pixel, which layout
    // sizing alone would not do for proportional fonts.
    readonly property int flagWidth: 20
    readonly property int dateWidth: 62
    readonly property int clockWidth: 34
    readonly property int outcomeWidth: 58

    property var launches: []
    property bool stale: false
    property string lastUpdated: ""
    property string lastError: ""
    property bool peeking: false

    property color themeBg: "#181d20"
    property color themeFg: "#d3c6aa"
    property color themeAccent: "#7fbbb3"
    property color themeCyan: "#83c092"
    property color themeGreen: "#a7c080"
    property color themeYellow: "#dbbc7f"
    property color themeRed: "#e67e80"
    property color themeMuted: "#475258"

    function parseThemeToml(raw) {
        if (!raw) return
        var map = {}
        var lines = raw.split(/\r?\n/)
        for (var i = 0; i < lines.length; i++) {
            var m = lines[i].match(/^\s*([a-zA-Z0-9_]+)\s*=\s*"([^"]+)"/)
            if (m) map[m[1]] = m[2]
        }
        if (map.darker_background || map.background) {
            root.themeBg = map.darker_background || map.background
        }
        if (map.foreground) root.themeFg = map.foreground
        if (map.accent || map.blue) root.themeAccent = map.accent || map.blue
        if (map.cyan || map.accent) root.themeCyan = map.cyan || map.accent
        if (map.green) root.themeGreen = map.green
        if (map.yellow) root.themeYellow = map.yellow
        if (map.red) root.themeRed = map.red
        if (map.muted || map.light_foreground) root.themeMuted = map.muted || map.light_foreground
    }

    FileView {
        id: themeNameFile
        path: root.stateHome + "/omarchy/current/theme.name"
        watchChanges: true
        printErrors: false
        onFileChanged: colorsFile.reload()
    }

    FileView {
        id: colorsFile
        path: root.themeDir + "/colors.toml"
        watchChanges: true
        printErrors: false
        onLoaded: root.parseThemeToml(text())
        onFileChanged: reload()
    }

    function outcomeColor(kind) {
        if (kind === "launched") return root.themeGreen
        if (kind === "delayed") return root.themeYellow
        if (kind === "cancelled") return root.themeRed
        return Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.55)
    }

    function launchLabel(modelData) {
        var parts = []
        if (modelData.short_rocket) parts.push(modelData.short_rocket)
        if (modelData.mission) parts.push(modelData.mission)
        return parts.join(" · ")
    }

    Process {
        id: launchProc
        command: ["/home/joakim/.local/bin/launch-watch", "--json", "--limit", "3"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var parsed = JSON.parse(this.text)
                    if (parsed && parsed.launches) {
                        root.launches = parsed.launches
                        root.stale = !!parsed.stale
                        root.lastUpdated = parsed.updated || ""
                        root.lastError = parsed.error || ""
                    }
                } catch (e) {
                    // Keep previous data on parse error
                }
            }
        }
    }

    // The network snapshot is cached for two hours. This short re-run only
    // re-derives the countdown and outcome labels from that cache, so the T-
    // values tick and a launch that flies is relabelled "launched" within
    // half a minute without spending a request.
    Timer {
        interval: 30000
        running: true
        repeat: true
        onTriggered: {
            if (!launchProc.running) {
                launchProc.running = true
            }
        }
    }

    IpcHandler {
        target: "launchwatch"

        function peek(): void {
            root.peeking = true
        }

        function unpeek(): void {
            root.peeking = false
        }

        function toggle(): void {
            root.peeking = !root.peeking
        }
    }

    PanelWindow {
        id: hudWindow
        anchors {
            bottom: true
            right: true
        }
        margins {
            bottom: root.bottomClearance
            right: 24
        }
        implicitWidth: 440
        implicitHeight: cardCol.implicitHeight + 18
        color: "transparent"

        WlrLayershell.namespace: "launch-watch-underlay"
        WlrLayershell.layer: root.peeking ? WlrLayer.Overlay : WlrLayer.Bottom
        WlrLayershell.exclusionMode: ExclusionMode.Ignore
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        mask: Region {}

        Rectangle {
            anchors.fill: parent
            radius: 12
            color: Qt.rgba(root.themeBg.r, root.themeBg.g, root.themeBg.b, root.peeking ? 0.92 : 0.50)
            border.width: 1
            border.color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, root.peeking ? 0.25 : 0.10)

            ColumnLayout {
                id: cardCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 9
                spacing: 3

                Text {
                    visible: root.lastError !== "" && root.launches.length === 0
                    text: root.lastError
                    color: root.themeRed
                    font.pixelSize: 10
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }

                Text {
                    visible: root.stale && root.launches.length > 0
                    text: "stale"
                    color: root.themeYellow
                    font.pixelSize: 9
                }

                Text {
                    visible: root.launches.length === 0 && root.lastError === ""
                    text: "No launches"
                    color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.50)
                    font.pixelSize: 11
                }

                Repeater {
                    model: root.launches
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 6

                        Text {
                            text: modelData.flag || ""
                            font.pixelSize: 12
                            Layout.preferredWidth: root.flagWidth
                            Layout.alignment: Qt.AlignVCenter
                        }

                        Text {
                            text: modelData.oslo_date || ""
                            color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.72)
                            font.pixelSize: 11
                            Layout.preferredWidth: root.dateWidth
                            elide: Text.ElideRight
                        }

                        Text {
                            text: modelData.exact ? (modelData.oslo_clock || "") : "—"
                            color: root.themeCyan
                            font.pixelSize: 11
                            font.bold: true
                            Layout.preferredWidth: root.clockWidth
                        }

                        Text {
                            text: root.launchLabel(modelData)
                            color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.92)
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        Text {
                            text: modelData.outcome === "scheduled"
                                  ? (modelData.countdown || "")
                                  : (modelData.outcome || "")
                            color: root.outcomeColor(modelData.outcome)
                            font.pixelSize: 10
                            Layout.preferredWidth: root.outcomeWidth
                            // One left edge for the whole column: the T- prefix
                            // and the outcome words all start at the same x.
                            horizontalAlignment: Text.AlignLeft
                        }
                    }
                }

                // Same treatment as the ai-usage card: dim, right-aligned,
                // and it reports the fetch time rather than the render time.
                RowLayout {
                    Layout.fillWidth: true
                    Item { Layout.fillWidth: true }
                    Text {
                        text: root.lastUpdated ? ("updated " + root.lastUpdated) : "loading…"
                        color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.45)
                        font.pixelSize: 10
                    }
                }
            }
        }
    }
}
