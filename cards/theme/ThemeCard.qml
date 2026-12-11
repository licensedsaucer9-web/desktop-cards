import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import "../../common"

// Current Omarchy theme name, creator and time to the next rotation (data: `python3 -m theme_card --json`).
// Watches theme.name so cycling the theme (SUPER+ALT+T or the 2-hour timer) updates the card immediately.
// The countdown is hour-scale, so the once-a-minute refresh is plenty; it never ticks per second.
CardFrame {
    id: card

    readonly property var info: src.value

    title: "Theme"
    hint: "SUPER+ALT+T to cycle"
    updated: src.updated !== "" ? "updated " + src.updated : ""

    JsonSource {
        id: src
        command: ["bash", "-c", "cd '" + Quickshell.shellDir + "/cards/theme' && exec python3 -m theme_card --json"]
    }

    FileView {
        id: themeNameWatcher
        path: Theme.stateHome + "/omarchy/current/theme.name"
        watchChanges: true
        printErrors: false
        onFileChanged: refreshSoon.restart()
    }

    // A rotation rewrites theme.name a moment before it restarts the 2-hour timer, so look again a few seconds
    // later rather than showing the countdown of the timer that just fired.
    Timer {
        id: refreshSoon
        interval: 4000
        onTriggered: src.refresh()
    }

    Text {
        visible: src.error !== "" && card.info === null
        text: src.error
        color: Theme.red
        font.pixelSize: Theme.fontMeta
    }

    RowLayout {
        Layout.fillWidth: true
        visible: card.info !== null
        spacing: 6

        Text {
            text: card.info && card.info.name ? card.info.name : "Unknown"
            color: Theme.fg(0.92)
            font.pixelSize: Theme.fontBody
            font.bold: true
            elide: Text.ElideRight
            Layout.fillWidth: true
        }

        Text {
            visible: !!(card.info && card.info.creator)
            text: card.info && card.info.creator ? ("by " + card.info.creator) : ""
            color: Theme.fg(0.60)
            font.pixelSize: Theme.fontBody
            elide: Text.ElideRight
        }
    }

    Text {
        visible: !!(card.info && card.info.next_cycle)
        text: card.info && card.info.next_cycle ? ("↻ next in " + card.info.next_cycle) : ""
        color: Theme.cyan
        font.pixelSize: Theme.fontMeta
    }
}
