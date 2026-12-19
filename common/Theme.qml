pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

// The one place that knows the Omarchy theme and the shared measurements of every card.
Singleton {
    id: root

    readonly property string stateHome: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state"))
    readonly property string themeDir: stateHome + "/omarchy/current/theme"

    // Peek: the stack moves above the windows and the cards turn opaque. Set by shell.qml.
    property bool peeking: false

    // Hidden: the stack is not shown at all (SUPER+U double-tap). Data keeps refreshing, so unhiding is instant.
    property bool hidden: false
    readonly property int doubleTapMs: 350  // two peeks closer than this count as a double-tap

    // Shared measurements (cards must not invent their own, or the stack no longer looks like one).
    readonly property int width: 440
    readonly property int margin: 24      // distance of the cards from the edge of the free area
    readonly property int gap: 20         // between cards
    readonly property int pad: 12         // inside a card
    readonly property int radius: 12
    readonly property int rowSpacing: 4
    readonly property int fontTitle: 12
    readonly property int fontBody: 11
    readonly property int fontMeta: 10

    // Palette (defaults until the theme's colors.toml has been read)
    property color background: "#181d20"
    property color foreground: "#d3c6aa"
    property color accent: "#7fbbb3"
    property color blue: accent    // "in progress" states, until the theme names a blue of its own
    property color cyan: "#83c092"
    property color green: "#a7c080"
    property color yellow: "#dbbc7f"
    property color orange: "#e69875"
    property color red: "#e67e80"

    function fg(alpha) {
        return Qt.rgba(foreground.r, foreground.g, foreground.b, alpha)
    }

    readonly property color cardColor: Qt.rgba(background.r, background.g, background.b, peeking ? 0.92 : 0.50)
    readonly property color borderColor: fg(peeking ? 0.25 : 0.10)

    function parseThemeToml(raw) {
        if (!raw) return
        var map = {}
        var lines = raw.split(/\r?\n/)
        for (var i = 0; i < lines.length; i++) {
            var m = lines[i].match(/^\s*([a-zA-Z0-9_]+)\s*=\s*"([^"]+)"/)
            if (m) map[m[1]] = m[2]
        }
        if (map.darker_background || map.background) root.background = map.darker_background || map.background
        if (map.foreground) root.foreground = map.foreground
        if (map.accent || map.blue) root.accent = map.accent || map.blue
        if (map.bright_blue || map.blue) root.blue = map.bright_blue || map.blue
        if (map.cyan || map.accent) root.cyan = map.cyan || map.accent
        if (map.green) root.green = map.green
        if (map.yellow) root.yellow = map.yellow
        if (map.orange) root.orange = map.orange
        if (map.red) root.red = map.red
    }

    FileView {
        id: themeNameFile
        path: root.stateHome + "/omarchy/current/theme.name"
        watchChanges: true
        printErrors: false
        onFileChanged: colorsFile.reload()
    }

    FileView {
        id: colorsFile
        path: root.themeDir + "/colors.toml"
        watchChanges: true
        printErrors: false
        onLoaded: root.parseThemeToml(text())
        onFileChanged: reload()
    }
}
