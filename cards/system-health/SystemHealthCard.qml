import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../common"

// Temperatures, GPU fan and power, VRAM, RAM and swap (data: `python3 -m system_health --json`). The producer decides
// each row's text and level; the thresholds are its own (see README.md).
CardFrame {
    id: card

    readonly property var rows: src.value && src.value.rows ? src.value.rows : []
    readonly property string configError: src.value && src.value.config_error ? src.value.config_error : ""

    title: "System health"
    updated: src.updated !== "" ? "updated " + src.updated : ""

    function levelColor(level, normal) {
        if (level === "critical") return Theme.red
        if (level === "warn") return Theme.yellow
        return normal
    }

    JsonSource {
        id: src
        interval: 10000
        command: ["bash", "-c", "cd '" + Quickshell.shellDir + "/cards/system-health' && exec python3 -m system_health --json"]
    }

    Text {
        visible: src.error !== ""
        text: card.rows.length === 0 ? src.error : "refresh failing: showing earlier figures"
        color: Theme.red
        font.pixelSize: Theme.fontMeta
    }

    Text {
        visible: card.configError !== ""
        text: card.configError
        color: Theme.yellow
        font.pixelSize: Theme.fontMeta
        elide: Text.ElideRight
        Layout.fillWidth: true
    }

    // The model is the number of rows, not the rows: new figures then update the texts in place instead of
    // rebuilding every row (and resizing the card) every ten seconds.
    Repeater {
        model: card.rows.length
        delegate: RowLayout {
            id: line
            required property int index
            readonly property var row: card.rows[index] || ({})
            readonly property bool alert: row.level === "warn" || row.level === "critical"
            Layout.fillWidth: true
            spacing: 8

            Text {
                text: line.row.label || ""
                color: Theme.fg(0.86)
                font.pixelSize: Theme.fontBody
                Layout.preferredWidth: 66
            }
            Rectangle {
                Layout.preferredWidth: 108
                Layout.preferredHeight: 6
                radius: 3
                color: Theme.fg(0.14)
                Rectangle {
                    width: parent.width * (line.row.percent || 0) / 100
                    height: parent.height
                    radius: 3
                    color: card.levelColor(line.row.level, Theme.green)
                }
            }
            Text {
                text: line.row.value || ""
                color: card.levelColor(line.row.level, Theme.fg(0.86))
                font.pixelSize: Theme.fontBody
                font.bold: line.alert
                Layout.preferredWidth: 104
            }
            Text {
                text: line.row.note || ""
                color: card.levelColor(line.row.level, Theme.fg(0.50))
                font.pixelSize: line.alert ? Theme.fontBody : Theme.fontMeta
                font.bold: line.alert
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignRight
                Layout.fillWidth: true
            }
        }
    }
}
