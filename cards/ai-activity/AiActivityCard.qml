import QtQuick
import QtQuick.Layouts
import "../../common"

// What each AI agent on this machine is doing (data: `ai-activity --json`, refreshed every 5 seconds).
// One single-line row per agent, in the order the collector chose; finished rows are dimmed.
CardFrame {
    id: card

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
        var n = card.countIn("working") + card.countIn("waiting")
        return n > 0 ? n + " active" : ""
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
        if (agent.age !== null && agent.age !== undefined) parts.push(agent.age < 60 ? "now" : card.formatDuration(agent.age) + " ago")
        return parts.length ? parts.join(" · ") : "?"
    }

    function stateText(state) {
        if (state === "working") return "● Active"
        if (state === "waiting") return "◆ Waiting"
        if (state === "finished") return "✓ Finished"
        if (state === "idle") return "○ Idle"
        return "? Unknown"
    }

    function stateColor(state) {
        if (state === "working") return Theme.green
        if (state === "waiting") return Theme.yellow
        if (state === "finished") return Theme.foreground  // the whole row is dimmed already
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
        text: "No active agents"
        color: Theme.fg(0.6)
        font.pixelSize: Theme.fontBody
    }

    Repeater {
        model: card.agents
        delegate: RowLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: 6
            opacity: modelData.state === "finished" ? 0.65 : 1.0

            Text {
                text: modelData.name || "?"
                color: Theme.accent
                font.pixelSize: Theme.fontBody
                font.bold: true
                elide: Text.ElideRight
                Layout.preferredWidth: 54
                Layout.maximumWidth: 54
            }
            Text {
                text: card.shown(modelData.task, modelData.evidence ? modelData.evidence.task : "unknown")
                color: Theme.fg(0.6)
                font.pixelSize: Theme.fontBody
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 130
            }
            Text {
                text: card.stateText(modelData.state)
                color: card.stateColor(modelData.state)
                font.pixelSize: Theme.fontBody
                elide: Text.ElideRight
                Layout.preferredWidth: 68
                Layout.maximumWidth: 68
            }
            Text {
                text: card.place(modelData)
                color: Theme.fg(0.6)
                font.pixelSize: Theme.fontMeta
                elide: Text.ElideRight
                Layout.preferredWidth: 56
                Layout.maximumWidth: 56
            }
            Text {
                text: card.timesText(modelData)
                color: Theme.fg(0.5)
                font.pixelSize: Theme.fontMeta
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
                Layout.preferredWidth: 78
                Layout.maximumWidth: 78
            }
        }
    }
}
