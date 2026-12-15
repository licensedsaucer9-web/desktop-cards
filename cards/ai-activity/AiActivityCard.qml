import QtQuick
import QtQuick.Layouts
import "../../common"

// What each AI agent on this machine is doing (data: `ai-activity --json`, refreshed every 5 seconds).
CardFrame {
    id: card

    property int maxRows: 8
    readonly property var agents: src.value && src.value.agents ? src.value.agents : []

    title: "AI activity"
    hint: card.hintText()
    updated: src.updated !== "" ? "updated " + src.updated : ""

    function countIn(state) {
        var n = 0
        for (var i = 0; i < card.agents.length; i++) {
            if (card.agents[i].state === state) n++
        }
        return n
    }

    function hintText() {
        var parts = []
        var states = ["waiting", "working", "idle", "unknown"]
        for (var i = 0; i < states.length; i++) {
            var n = card.countIn(states[i])
            if (n > 0) parts.push(n + " " + states[i])
        }
        return parts.join(" · ")
    }

    function shown(value, level) {
        if (value === null || value === undefined || value === "") return "?"
        return value + (level === "inferred" ? "~" : "")
    }

    function place(agent) {
        if (agent.repo) return card.shown(agent.worktree ? agent.repo + ":" + agent.worktree : agent.repo, agent.evidence ? agent.evidence.repo : "unknown")
        if (agent.cwd) return agent.cwd
        return "?"
    }

    function formatDuration(seconds) {
        if (seconds === null || seconds === undefined || isNaN(seconds)) return "?"
        var s = Math.max(0, Math.floor(seconds))
        if (s < 60) return s + "s"
        var m = Math.floor(s / 60)
        if (m < 60) return m + "m"
        var h = Math.floor(m / 60)
        if (h < 24) return m % 60 ? (h + "h " + (m % 60) + "m") : (h + "h")
        return Math.floor(h / 24) + "d"
    }

    function timesText(agent) {
        var parts = []
        if (agent.elapsed !== null && agent.elapsed !== undefined) parts.push(card.formatDuration(agent.elapsed))
        if (agent.age !== null && agent.age !== undefined) parts.push("active " + card.formatDuration(agent.age) + " ago")
        return parts.length ? parts.join(" · ") : "?"
    }

    function doneText(agent) {
        if (agent.age === null || agent.age === undefined) return "done ? ago"
        return "done " + card.formatDuration(agent.age) + " ago"
    }

    function stateSymbol(state) {
        if (state === "working") return "●"
        if (state === "waiting") return "◆"
        if (state === "idle") return "○"
        if (state === "finished") return "✓"
        return "?"
    }

    function stateColor(state) {
        if (state === "working") return Theme.green
        if (state === "waiting") return Theme.yellow
        if (state === "finished") return Theme.fg(0.35)
        return Theme.fg(0.5)
    }

    JsonSource {
        id: src
        interval: 5000
        command: ["bash", "-c", "exec \"${AI_ACTIVITY_REPO:-$HOME/src/ai-activity-dashboard}/ai-activity\" --json"]
    }

    Text {
        visible: src.error !== ""
        text: card.agents.length === 0 ? src.error : "refresh failing: showing earlier figures"
        color: Theme.red
        font.pixelSize: Theme.fontMeta
        elide: Text.ElideRight
        Layout.fillWidth: true
    }

    Text {
        visible: src.value !== null && card.agents.length === 0
        text: "No agents running"
        color: Theme.fg(0.6)
        font.pixelSize: Theme.fontBody
    }

    Repeater {
        model: card.agents.slice(0, card.maxRows)
        delegate: ColumnLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: 1
            opacity: modelData.state === "finished" ? 0.65 : 1.0

            RowLayout {
                visible: modelData.state !== "finished"
                Layout.fillWidth: true
                Layout.leftMargin: modelData.nested ? Theme.pad : 0
                spacing: 6

                Text {
                    text: card.stateSymbol(modelData.state)
                    color: card.stateColor(modelData.state)
                    font.pixelSize: Theme.fontBody
                }
                Text {
                    text: modelData.platform || "?"
                    color: Theme.accent
                    font.pixelSize: Theme.fontBody
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    text: card.shown(modelData.model, modelData.evidence ? modelData.evidence.model : "unknown")
                    color: Theme.fg(0.75)
                    font.pixelSize: Theme.fontBody
                    elide: Text.ElideRight
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: card.place(modelData)
                    color: Theme.fg(0.6)
                    font.pixelSize: Theme.fontMeta
                    elide: Text.ElideRight
                    Layout.maximumWidth: 150
                }
            }

            RowLayout {
                visible: modelData.state !== "finished"
                Layout.fillWidth: true
                Layout.leftMargin: modelData.nested ? Theme.pad : 0
                spacing: 6

                Text {
                    text: card.shown(modelData.task, modelData.evidence ? modelData.evidence.task : "unknown")
                    color: Theme.fg(0.6)
                    font.pixelSize: Theme.fontBody
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Text {
                    text: card.timesText(modelData)
                    color: Theme.fg(0.5)
                    font.pixelSize: Theme.fontMeta
                }
            }

            RowLayout {
                visible: modelData.state === "finished"
                Layout.fillWidth: true
                Layout.leftMargin: modelData.nested ? Theme.pad : 0
                spacing: 6

                Text {
                    text: card.stateSymbol(modelData.state)
                    color: card.stateColor(modelData.state)
                    font.pixelSize: Theme.fontBody
                }
                Text {
                    text: modelData.platform || "?"
                    color: Theme.accent
                    font.pixelSize: Theme.fontBody
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    text: card.shown(modelData.model, modelData.evidence ? modelData.evidence.model : "unknown")
                    color: Theme.fg(0.75)
                    font.pixelSize: Theme.fontBody
                    elide: Text.ElideRight
                }
                Text {
                    text: card.shown(modelData.task, modelData.evidence ? modelData.evidence.task : "unknown")
                    color: Theme.fg(0.6)
                    font.pixelSize: Theme.fontBody
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Text {
                    text: card.place(modelData)
                    color: Theme.fg(0.6)
                    font.pixelSize: Theme.fontMeta
                    elide: Text.ElideRight
                    Layout.maximumWidth: 110
                }
                Text {
                    text: card.doneText(modelData)
                    color: Theme.fg(0.5)
                    font.pixelSize: Theme.fontMeta
                }
            }
        }
    }

    Text {
        visible: card.agents.length > card.maxRows
        text: "+" + (card.agents.length - card.maxRows) + " more"
        color: Theme.fg(0.5)
        font.pixelSize: Theme.fontMeta
    }
}
