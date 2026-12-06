import QtQuick
import Quickshell.Io

// Runs a command that prints JSON, now and every `interval` ms. `value` is the last good result, `updated` the
// local HH:MM it arrived, `error` is set while the latest run failed (value then keeps its previous value).
Item {
    id: source

    property var command: []
    property int interval: 60000
    property var value: null  // not "data": that would shadow Item.data
    property string updated: ""
    property string error: ""

    visible: false  // not a layout item: it must not take a row (or spacing) in the card's body

    function refresh() {
        if (!proc.running) proc.running = true
    }

    function handle(text) {
        try {
            var parsed = JSON.parse(text)
            if (parsed === null || typeof parsed !== "object") throw new Error("not an object")
            source.value = parsed
            source.error = ""
            var now = new Date()
            source.updated = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0")
        } catch (e) {
            source.error = "no data"
        }
    }

    Process {
        id: proc
        command: source.command
        running: true
        stdout: StdioCollector {
            onStreamFinished: source.handle(this.text)
        }
    }

    Timer {
        interval: source.interval
        running: true
        repeat: true
        onTriggered: source.refresh()
    }
}
