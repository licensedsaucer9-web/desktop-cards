import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "common"
import "common/layout"
import "cards/tuitype"
import "cards/launch-watch"
import "cards/weather"
import "cards/ai-usage"
import "cards/theme"
import "cards/repos"
import "cards/ai-activity"
import "cards/system-health"

// The desktop cards, in columns at the bottom right, below the windows. They share one layer-shell surface, and
// CardColumns places them by their own content height, so they never overlap. Top to bottom, the right column holds
// theme, tuitype, launch-watch, weather, system-health, ai-usage and the one to its left ai-activity, repos; cards
// that do not fit the screen's height move on to the next column.
// SUPER+U peeks (raises the cards above the windows); a double-tap hides or shows them:
//   qs -p <this directory> ipc call cards peek|unpeek|toggle|hide|show
// SUPER+ALT+W opens the weather options panel; the same surface answers to:
//   qs -p <this directory> ipc call cards options|closeOptions
// SUPER+ALT+R opens the table of all repositories:
//   qs -p <this directory> ipc call cards repos|closeRepos
ShellRoot {
    id: root

    property double lastPeekAt: 0

    // The weather card's options panel: SUPER + ALT + W toggles it, Escape (or the same binding) closes it.
    property bool optionsOpen: false
    // The repo table, the same way with SUPER + ALT + R. Both take the keyboard, so only one is open at a time.
    property bool reposOpen: false

    IpcHandler {
        target: "cards"

        // SUPER+U calls peek on press and unpeek on release. A second press within Theme.doubleTapMs of the
        // previous one is a double-tap: it hides the stack, or shows it again if it was hidden. Showing it again
        // peeks too, so the stack flashes up on the second press and stays up for as long as that press is held.
        // While hidden a single press does nothing (it would only flash the stack on the way to the double-tap).
        function peek(): void {
            var now = Date.now()
            var doubleTap = now - root.lastPeekAt < Theme.doubleTapMs
            root.lastPeekAt = doubleTap ? 0 : now
            if (doubleTap) {
                Theme.hidden = !Theme.hidden
                Theme.peeking = !Theme.hidden
            } else if (!Theme.hidden) {
                Theme.peeking = true
            }
        }

        function unpeek(): void {
            Theme.peeking = false
        }

        function toggle(): void {
            if (!Theme.hidden) Theme.peeking = !Theme.peeking
        }

        function hide(): void {
            Theme.hidden = true
            Theme.peeking = false
        }

        function show(): void {
            Theme.hidden = false
        }

        function options(): void {
            root.reposOpen = false
            root.optionsOpen = !root.optionsOpen
        }

        function closeOptions(): void {
            root.optionsOpen = false
        }

        function repos(): void {
            root.optionsOpen = false
            root.reposOpen = !root.reposOpen
            if (root.reposOpen) reposCard.reload()
        }

        function closeRepos(): void {
            root.reposOpen = false
        }
    }

    // One surface as tall as the screen's free area (bars excluded), anchored bottom right. CardColumns stacks the
    // cards in it and moves what does not fit to the next column, so the width follows the number of columns.
    PanelWindow {
        anchors {
            top: true
            bottom: true
            right: true
        }
        margins {
            top: Theme.margin
            bottom: Theme.margin
            right: Theme.margin
        }
        implicitWidth: board.usedWidth
        color: "transparent"
        visible: !Theme.hidden

        WlrLayershell.namespace: "desktop-cards"
        WlrLayershell.layer: Theme.peeking ? WlrLayer.Overlay : WlrLayer.Bottom
        // Keeps clear of the bar's reserved space without reserving any itself.
        WlrLayershell.exclusionMode: ExclusionMode.Normal
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        exclusiveZone: 0
        mask: Region {}

        CardColumns {
            id: board
            anchors.fill: parent
            columnWidth: Theme.width
            gap: Theme.gap
            groups: [[themeCard, tuitypeCard, launchCard, weatherCard, healthCard, usageCard], [activityCard, reposCard]]

            ThemeCard { id: themeCard }
            TuitypeCard { id: tuitypeCard }
            LaunchWatchCard { id: launchCard }
            WeatherCard { id: weatherCard }
            SystemHealthCard { id: healthCard }
            AiUsageCard { id: usageCard }
            AiActivityCard { id: activityCard }
            ReposCard { id: reposCard }
        }
    }

    // Above the stack, its own surface: opening it must not resize the cards or take their focus.
    OptionsPanel {
        open: root.optionsOpen
        onClosed: root.optionsOpen = false
        onApplied: weatherCard.reload()
    }

    ReposPanel {
        open: root.reposOpen
        info: reposCard.info
        failure: reposCard.failure
        onDismissed: root.reposOpen = false
    }
}
