import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../common"

// Current weather and a five-day strip (data: `python3 -m weather --json`, yr.no by default).
// The producer does every number and every time, so this file only lays text out and never
// parses a date or formats a reading.
CardFrame {
    id: card

    readonly property var info: src.value && src.value.current ? src.value : null
    readonly property var current: info ? info.current : null
    readonly property var today: info ? info.today : null
    readonly property var days: info ? info.days : []
    readonly property string failure: src.value && src.value.error ? src.value.error : src.error
    readonly property bool stale: !!(info && info.stale)

    // The options panel calls this after a new service or place is saved.
    function reload(): void {
        src.refresh()
    }

    // Five equal columns across the frame's inner width, so the strip fits the stack instead of
    // inventing a width of its own. The readout is the theme's title size scaled up, not a new size.
    readonly property real dayWidth: (width - 2 * Theme.pad) / 5

    // The place is the heading, and the shortcut sits where every other card puts its key hint.
    // Automatic names the place it resolved, so a wrong IP location (an ISP block, a VPN exit) is
    // visible rather than silent, and a fallback says that the detection failed.
    // Without a reading the producer still names the Automatic place, so the header does too.
    readonly property var header: info ? info : src.value
    readonly property string placeTitle: {
        if (!header || !header.place) return ""
        if (!header.auto || !header.auto.active) return info ? header.place : ""
        return header.place + (header.auto.fallback ? " · auto (fallback)" : " · auto")
    }
    title: placeTitle
    hint: "SUPER+ALT+W to change"
    source: info && info.source ? info.source : ""
    updated: info && info.updated ? "updated " + info.updated : ""
    visible: info !== null || failure !== ""

    JsonSource {
        id: src
        interval: 30000
        command: ["bash", "-c", "cd '" + Quickshell.shellDir + "/cards/weather' && exec python3 -m weather --json"]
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
        spacing: 8

        Text {
            text: card.current ? card.current.temperature_c + "°" : "—"
            color: Theme.fg(0.95)
            font.pixelSize: Theme.fontTitle * 2
            font.bold: true
            Layout.alignment: Qt.AlignVCenter
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            Text {
                text: card.current ? card.current.condition : ""
                color: Theme.fg(0.85)
                font.pixelSize: Theme.fontBody
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Text {
                text: card.current ? "feels " + card.current.feels_like_c + "°" : ""
                color: Theme.fg(0.55)
                font.pixelSize: Theme.fontMeta
            }
        }
        Text {
            visible: card.stale
            text: "stale"
            color: Theme.yellow
            font.pixelSize: Theme.fontMeta
            Layout.alignment: Qt.AlignVCenter
        }
    }

    RowLayout {
        visible: card.info !== null
        Layout.fillWidth: true
        spacing: 10

        Text {
            text: card.current ? "wind " + card.current.wind_kmh + " km/h" : ""
            color: Theme.fg(0.55)
            font.pixelSize: Theme.fontMeta
        }
        Text {
            text: card.current ? "humidity " + card.current.humidity + "%" : ""
            color: Theme.fg(0.55)
            font.pixelSize: Theme.fontMeta
        }
        Item { Layout.fillWidth: true }
        // Today's high and low already sit in the first strip column, so this line carries only the
        // daylight window: that is what keeps the row inside the frame's width on one line.
        Text {
            text: card.today && card.today.sunrise ? card.today.sunrise + "–" + card.today.sunset : ""
            color: Theme.cyan
            font.pixelSize: Theme.fontMeta
        }
    }

    RowLayout {
        visible: card.info !== null && card.days.length > 0
        Layout.fillWidth: true
        spacing: 0

        Repeater {
            model: card.days
            delegate: ColumnLayout {
                required property var modelData
                Layout.preferredWidth: card.dayWidth
                spacing: 1

                Text {
                    text: modelData.label || ""
                    color: Theme.fg(0.55)
                    font.pixelSize: Theme.fontMeta
                    Layout.alignment: Qt.AlignHCenter
                }
                Text {
                    text: modelData.high_c + "°"
                    color: Theme.fg(0.90)
                    font.pixelSize: Theme.fontBody
                    font.bold: true
                    Layout.alignment: Qt.AlignHCenter
                }
                Text {
                    text: modelData.low_c + "°"
                    color: Theme.fg(0.45)
                    font.pixelSize: Theme.fontMeta
                    Layout.alignment: Qt.AlignHCenter
                }
                Text {
                    text: modelData.short || ""
                    color: Theme.fg(0.60)
                    font.pixelSize: Theme.fontMeta
                    elide: Text.ElideRight
                    Layout.maximumWidth: card.dayWidth
                    Layout.alignment: Qt.AlignHCenter
                }
            }
        }
    }
}
