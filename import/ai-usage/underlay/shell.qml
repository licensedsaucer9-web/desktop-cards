import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    readonly property string stateHome: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state"))
    readonly property string themeDir: stateHome + "/omarchy/current/theme"

    property var providers: []
    property string lastUpdated: ""
    property bool peeking: false

    // Theme palette (populated dynamically from Omarchy's current theme/colors.toml)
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

    function barColor(remPct) {
        if (remPct <= 15) return root.themeRed
        if (remPct <= 35) return root.themeYellow
        return root.themeGreen
    }

    function formatReset(isoOrEpoch) {
        if (!isoOrEpoch) return "—"
        var targetMs = NaN
        if (/^\d+$/.test(String(isoOrEpoch))) {
            targetMs = parseInt(isoOrEpoch, 10) * 1000
        } else {
            targetMs = Date.parse(isoOrEpoch)
        }
        if (isNaN(targetMs)) return "—"

        var secs = Math.floor((targetMs - Date.now()) / 1000)
        var d = new Date(targetMs)
        var hh = String(d.getHours()).padStart(2, "0")
        var mm = String(d.getMinutes()).padStart(2, "0")
        var clock = hh + ":" + mm
        if (d.toDateString() !== new Date().toDateString()) {
            var days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
            clock = days[d.getDay()] + " " + clock
        }
        if (secs <= 0) return "resetting (" + clock + ")"
        var dd = Math.floor(secs / 86400)
        var hr = Math.floor((secs % 86400) / 3600)
        var mn = Math.floor((secs % 3600) / 60)
        var rel = dd > 0 ? (dd + "d " + hr + "h") : (hr > 0 ? (hr + "h " + mn + "m") : (mn + "m"))
        return rel + " (" + clock + ")"
    }

    Process {
        id: usageProc
        command: ["/home/joakim/.local/bin/ai-usage", "--json"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var parsed = JSON.parse(this.text)
                    if (parsed && parsed.providers) {
                        root.providers = parsed.providers
                        var now = new Date()
                        root.lastUpdated = String(now.getHours()).padStart(2, "0") + ":" +
                                           String(now.getMinutes()).padStart(2, "0")
                    }
                } catch (e) {
                    // Keep previous data on parse error
                }
            }
        }
    }

    Timer {
        interval: 60000
        running: true
        repeat: true
        onTriggered: {
            if (!usageProc.running) {
                usageProc.running = true
            }
        }
    }

    IpcHandler {
        target: "underlay"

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
            bottom: 24
            right: 24
        }
        implicitWidth: 440
        implicitHeight: cardCol.implicitHeight + 24
        color: "transparent"

        WlrLayershell.namespace: "ai-usage-underlay"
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
                anchors.margins: 12
                spacing: 8

                Repeater {
                    model: root.providers
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 3

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text {
                                text: modelData.display_name || modelData.provider
                                color: root.themeAccent
                                font.pixelSize: 12
                                font.bold: true
                            }
                            Text {
                                visible: !!modelData.plan
                                text: modelData.plan ? ("(" + modelData.plan + ")") : ""
                                color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.50)
                                font.pixelSize: 11
                            }
                            Text {
                                visible: !!(modelData.extra && modelData.extra.prepaid_usd !== undefined)
                                text: (modelData.extra && modelData.extra.prepaid_usd !== undefined)
                                      ? ("· $" + Number(modelData.extra.prepaid_usd).toFixed(2) + " prepaid")
                                      : ""
                                color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.50)
                                font.pixelSize: 11
                            }
                            Text {
                                visible: !!(modelData.extra && modelData.extra.freebucks !== undefined)
                                text: (modelData.extra && modelData.extra.freebucks !== undefined)
                                      ? ("· " + modelData.extra.freebucks + " freebucks"
                                         + (modelData.extra.freebucks_wallet ? (" (+ " + modelData.extra.freebucks_wallet + ")") : ""))
                                      : ""
                                color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.50)
                                font.pixelSize: 11
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                visible: !!modelData.stale
                                text: "stale"
                                color: root.themeYellow
                                font.pixelSize: 10
                            }
                        }

                        Text {
                            visible: !!modelData.error && (!modelData.windows || modelData.windows.length === 0)
                            text: modelData.error || ""
                            color: root.themeRed
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        Repeater {
                            model: modelData.windows || []
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 8

                                Text {
                                    text: modelData.label || ""
                                    color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.86)
                                    font.pixelSize: 11
                                    Layout.preferredWidth: 96
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    Layout.preferredWidth: 108
                                    height: 6
                                    radius: 3
                                    color: Qt.rgba(root.themeFg.r, root.themeFg.g, root.themeFg.b, 0.14)

                                    Rectangle {
                                        width: Math.max(0, Math.min(parent.width, parent.width * ((modelData.remaining_pct || 0) / 100.0)))
                                        height: parent.height
                                        radius: 3
                                        color: root.barColor(modelData.remaining_pct || 0)
                                    }
                                }

                                Text {
                                    text: Math.round(modelData.remaining_pct || 0) + "%"
                                    color: root.barColor(modelData.remaining_pct || 0)
                                    font.pixelSize: 11
                                    font.bold: true
                                    Layout.preferredWidth: 34
                                    horizontalAlignment: Text.AlignRight
                                }

                                Text {
                                    text: "↻ " + root.formatReset(modelData.resets_at)
                                    color: root.themeCyan
                                    font.pixelSize: 10
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }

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
