import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../common"

// How many GitHub repositories are synced, being worked on, or stale (data: `python3 -m repos --json`, which
// asks GitHub every 15 minutes and looks at this machine on every run). Which ones, and why, is in ReposPanel.
CardFrame {
    id: card

    readonly property var info: src.value && src.value.total ? src.value : null
    readonly property string failure: src.value && src.value.error ? src.value.error : src.error

    // The table refreshes the figures when it opens.
    function reload(): void {
        src.refresh()
    }

    title: "Repos"
    hint: "SUPER+ALT+R for the table"
    source: card.info ? "GitHub · " + card.info.total + " repos" : ""
    // Never hidden: an invisible only card would leave its stack without any height.
    updated: card.info ? "updated " + card.info.updated : (card.failure !== "" ? "unavailable" : "")

    JsonSource {
        id: src
        command: ["bash", "-c", "cd '" + Quickshell.shellDir + "/cards/repos' && exec python3 -m repos --json"]
    }

    Text {
        visible: card.failure !== "" && card.info === null
        text: card.failure
        color: Theme.red
        font.pixelSize: Theme.fontMeta
        elide: Text.ElideRight
        Layout.fillWidth: true
    }

    RowLayout {
        visible: card.info !== null
        Layout.fillWidth: true
        spacing: 0

        Repeater {
            model: card.info ? [
                { label: "synced", count: card.info.counts.synced, tint: Theme.green },
                { label: "working", count: card.info.counts.working, tint: Theme.blue },
                { label: "stale", count: card.info.counts.stale, tint: Theme.orange }
            ] : []
            delegate: ColumnLayout {
                id: tally
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                spacing: 0

                Text {
                    text: tally.modelData.count
                    color: tally.modelData.tint
                    font.pixelSize: Theme.fontTitle * 2
                    font.bold: true
                    Layout.alignment: Qt.AlignHCenter
                }
                Text {
                    text: tally.modelData.label
                    color: Theme.fg(0.55)
                    font.pixelSize: Theme.fontMeta
                    Layout.alignment: Qt.AlignHCenter
                }
            }
        }
    }

    Text {
        visible: !!(card.info && card.info.stale)
        text: card.info && card.info.stale ? "GitHub figures " + card.info.age : ""
        color: Theme.yellow
        font.pixelSize: Theme.fontMeta
    }
}
