import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../common"

// Where you are in the current tuitype book (data: `tuitype status --json`). The typing window itself is the
// embedded tuitype terminal in the special workspace "tuitype": SUPER+SHIFT+U (see the tuitype repo, docs/embedded.md).
CardFrame {
    id: card

    readonly property var info: src.value
    readonly property string repo: Quickshell.env("TUITYPE_REPO") || (Quickshell.env("HOME") + "/src/tuitype")

    title: "tuitype"
    hint: "SUPER+SHIFT+U to type"
    updated: syncText()

    function clock(epoch) {
        var d = new Date(epoch * 1000)
        return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0")
    }

    function syncText() {
        if (!info) return ""
        if (!info.signed_in) return "not signed in (tuitype login)"
        if (!info.last_sync) return "never synced"
        var when = new Date(info.last_sync * 1000)
        var today = new Date().toDateString() === when.toDateString()
        var days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
        return "synced " + (today ? "" : days[when.getDay()] + " ") + clock(info.last_sync) + (info.sync_due ? " · due" : "")
    }

    JsonSource {
        id: src
        command: ["bash", "-c", "cd '" + card.repo + "' && PYTHONPATH=src exec python3 -m tuitype status --json"]
    }

    Text {
        visible: src.error !== "" && src.value === null
        text: "tuitype status unavailable"
        color: Theme.red
        font.pixelSize: Theme.fontMeta
    }

    Text {
        visible: src.value !== null
        Layout.fillWidth: true
        elide: Text.ElideRight
        text: info && info.book ? info.book.title : "no book yet"
        color: Theme.fg(0.86)
        font.pixelSize: Theme.fontBody
    }

    RowLayout {
        Layout.fillWidth: true
        visible: !!(info && info.percent !== null && info.percent !== undefined)
        spacing: 8
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 6
            radius: 3
            color: Theme.fg(0.14)
            Rectangle {
                width: parent.width * Math.max(0, Math.min(100, info ? (info.percent || 0) : 0)) / 100
                height: parent.height
                radius: 3
                color: Theme.green
            }
        }
        Text {
            text: (info ? info.percent : 0) + "%"
            color: Theme.green
            font.pixelSize: Theme.fontBody
            font.bold: true
        }
    }

    Text {
        visible: !!(info && info.last_session)
        Layout.fillWidth: true
        elide: Text.ElideRight
        text: info && info.last_session
              ? ("last " + Math.round(info.last_session.wpm || 0) + " wpm · " + Math.round(info.last_session.accuracy)
                 + "% · today " + (info.today ? info.today.minutes : 0) + " min")
              : ""
        color: Theme.fg(0.70)
        font.pixelSize: Theme.fontBody
    }
}
