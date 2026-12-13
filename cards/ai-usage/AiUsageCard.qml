import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../common"

// Remaining plan quota per AI provider (data: `python3 -m ai_usage --json`, refreshed every minute).
CardFrame {
    id: card

    readonly property var providers: src.value && src.value.providers ? src.value.providers : []

    title: "AI usage"
    updated: src.updated !== "" ? "updated " + src.updated : ""

    function barColor(remPct) {
        if (remPct <= 15) return Theme.red
        if (remPct <= 35) return Theme.yellow
        return Theme.green
    }

    function formatReset(isoOrEpoch) {
        if (!isoOrEpoch) return "—"
        var targetMs = /^\d+$/.test(String(isoOrEpoch)) ? parseInt(isoOrEpoch, 10) * 1000 : Date.parse(isoOrEpoch)
        if (isNaN(targetMs)) return "—"
        var secs = Math.floor((targetMs - Date.now()) / 1000)
        var d = new Date(targetMs)
        var clock = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0")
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

    JsonSource {
        id: src
        command: ["bash", "-c", "cd '" + Quickshell.shellDir + "/cards/ai-usage' && exec python3 -m ai_usage --json"]
    }

    Text {
        visible: src.error !== ""
        text: card.providers.length === 0 ? src.error : "refresh failing: showing earlier figures"
        color: Theme.red
        font.pixelSize: Theme.fontMeta
    }

    Repeater {
        model: card.providers
        delegate: ColumnLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: 3

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: modelData.display_name || modelData.provider
                    color: Theme.accent
                    font.pixelSize: Theme.fontTitle
                    font.bold: true
                }
                Text {
                    visible: !!modelData.plan
                    text: modelData.plan ? ("(" + modelData.plan + ")") : ""
                    color: Theme.fg(0.50)
                    font.pixelSize: Theme.fontBody
                }
                Text {
                    visible: !!(modelData.extra && modelData.extra.prepaid_usd !== undefined)
                    text: (modelData.extra && modelData.extra.prepaid_usd !== undefined)
                          ? ("· $" + Number(modelData.extra.prepaid_usd).toFixed(2) + " prepaid") : ""
                    color: Theme.fg(0.50)
                    font.pixelSize: Theme.fontBody
                }
                Text {
                    visible: !!(modelData.extra && modelData.extra.freebucks !== undefined)
                    text: (modelData.extra && modelData.extra.freebucks !== undefined)
                          ? ("· " + modelData.extra.freebucks + " freebucks"
                             + (modelData.extra.freebucks_wallet ? (" (+ " + modelData.extra.freebucks_wallet + ")") : ""))
                          : ""
                    color: Theme.fg(0.50)
                    font.pixelSize: Theme.fontBody
                }
                Item { Layout.fillWidth: true }
                Text {
                    visible: !!(modelData.stale || modelData.as_of)
                    text: [modelData.stale ? "stale" : "", modelData.as_of || ""].filter(Boolean).join(" · ")
                    color: Theme.yellow
                    font.pixelSize: Theme.fontMeta
                }
            }

            Text {
                visible: !!modelData.error && (!modelData.windows || modelData.windows.length === 0)
                text: modelData.error || ""
                color: Theme.red
                font.pixelSize: Theme.fontBody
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
                        color: Theme.fg(0.86)
                        font.pixelSize: Theme.fontBody
                        Layout.preferredWidth: 96
                        elide: Text.ElideRight
                    }
                    Rectangle {
                        Layout.preferredWidth: 108
                        Layout.preferredHeight: 6
                        radius: 3
                        color: Theme.fg(0.14)
                        Rectangle {
                            width: modelData.expired ? 0 : Math.max(0, Math.min(parent.width, parent.width * ((modelData.remaining_pct || 0) / 100.0)))
                            height: parent.height
                            radius: 3
                            color: card.barColor(modelData.remaining_pct || 0)
                        }
                    }
                    Text {
                        text: modelData.expired ? "—" : Math.round(modelData.remaining_pct || 0) + "%"
                        color: modelData.expired ? Theme.fg(0.50) : card.barColor(modelData.remaining_pct || 0)
                        font.pixelSize: Theme.fontBody
                        font.bold: true
                        Layout.preferredWidth: 34
                        horizontalAlignment: Text.AlignRight
                    }
                    Text {
                        text: modelData.expired ? "reset since last reading" : "↻ " + card.formatReset(modelData.resets_at)
                        color: modelData.expired ? Theme.fg(0.50) : Theme.cyan
                        font.pixelSize: Theme.fontMeta
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }
}
