import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../common"

// Upcoming rocket launches in Oslo time (data: `python3 -m launch_watch --json --limit 3`). The snapshot is cached
// for two hours by launch-watch itself; the 30 s re-run only re-derives countdowns and outcomes from that cache.
CardFrame {
    id: card

    readonly property var launches: src.value && src.value.launches ? src.value.launches : []
    readonly property string failure: src.value && src.value.error ? src.value.error : src.error

    // Fixed column widths keep every date and time on the same pixel (a proportional font would wander).
    readonly property int flagWidth: 20
    readonly property int dateWidth: 62
    readonly property int clockWidth: 34
    readonly property int outcomeWidth: 58

    title: "Launches"
    hint: "Oslo time"
    source: "thespacedevs.com"
    updated: src.value && src.value.updated ? "updated " + src.value.updated : ""

    function outcomeColor(kind) {
        if (kind === "launched") return Theme.green
        if (kind === "today") return Theme.blue   // still in flight, not a finished launch
        if (kind === "delayed") return Theme.yellow
        if (kind === "cancelled") return Theme.red
        return Theme.fg(0.55)
    }

    function launchLabel(item) {
        var parts = []
        if (item.short_rocket) parts.push(item.short_rocket)
        if (item.mission) parts.push(item.mission)
        return parts.join(" · ")
    }

    // A launch whose T-0 has just passed keeps counting up while it is still
    // today's schedule; a date-only record (no clock) only has "today" to show.
    // That state is blue (in progress) rather than green (flown).
    function outcomeText(item) {
        if (item.outcome === "scheduled") return item.countdown || ""
        if (item.outcome === "today") return item.exact ? (item.elapsed || "") : "today"
        return item.outcome || ""
    }

    JsonSource {
        id: src
        interval: 30000
        command: ["bash", "-c", "cd '" + Quickshell.shellDir + "/cards/launch-watch' && exec python3 -m launch_watch --json --limit 3"]
    }

    Text {
        visible: card.failure !== "" && card.launches.length === 0
        text: card.failure
        color: Theme.red
        font.pixelSize: Theme.fontMeta
        elide: Text.ElideRight
        Layout.fillWidth: true
    }

    Text {
        visible: !!(src.value && src.value.stale) && card.launches.length > 0
        text: "stale"
        color: Theme.yellow
        font.pixelSize: Theme.fontMeta
    }

    Text {
        visible: card.launches.length === 0 && card.failure === "" && src.value !== null
        text: "No launches"
        color: Theme.fg(0.50)
        font.pixelSize: Theme.fontBody
    }

    Repeater {
        model: card.launches
        delegate: RowLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: 6

            Text {
                text: modelData.flag || ""
                font.pixelSize: Theme.fontTitle
                Layout.preferredWidth: card.flagWidth
                Layout.alignment: Qt.AlignVCenter
            }
            Text {
                text: modelData.oslo_date || ""
                color: Theme.fg(0.72)
                font.pixelSize: Theme.fontBody
                Layout.preferredWidth: card.dateWidth
                elide: Text.ElideRight
            }
            Text {
                text: modelData.exact ? (modelData.oslo_clock || "") : "—"
                color: Theme.cyan
                font.pixelSize: Theme.fontBody
                font.bold: true
                Layout.preferredWidth: card.clockWidth
            }
            Text {
                text: card.launchLabel(modelData)
                color: Theme.fg(0.92)
                font.pixelSize: Theme.fontBody
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Text {
                text: card.outcomeText(modelData)
                color: card.outcomeColor(modelData.outcome)
                font.pixelSize: Theme.fontMeta
                Layout.preferredWidth: card.outcomeWidth
                horizontalAlignment: Text.AlignLeft  // one left edge for the T- prefix and the outcome words
            }
        }
    }
}
