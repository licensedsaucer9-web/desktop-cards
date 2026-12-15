import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "common"
import "cards/tuitype"
import "cards/launch-watch"
import "cards/weather"
import "cards/ai-usage"
import "cards/theme"
import "cards/repos"
import "cards/ai-activity"

// The desktop cards, in two stacks at the bottom right, below the windows. A stack is one layer-shell surface with a
// single ColumnLayout, so its cards stack by their own content height and can never overlap or leave gaps. Top to
// bottom: theme, tuitype, launch-watch, weather, ai-usage; the second stack, to its left: repos.
// SUPER+U peeks (raises both stacks above the windows); a double-tap hides or shows them:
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

    PanelWindow {
        anchors {
            bottom: true
            right: true
        }
        margins {
            bottom: Theme.margin
            right: Theme.margin
        }
        implicitWidth: Theme.width
        implicitHeight: stack.implicitHeight
        color: "transparent"
        visible: !Theme.hidden

        WlrLayershell.namespace: "desktop-cards"
        WlrLayershell.layer: Theme.peeking ? WlrLayer.Overlay : WlrLayer.Bottom
        WlrLayershell.exclusionMode: ExclusionMode.Ignore
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        mask: Region {}

        ColumnLayout {
            id: stack
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            spacing: Theme.gap

            ThemeCard {}
            TuitypeCard {}
            LaunchWatchCard {}
            WeatherCard { id: weatherCard }
            AiUsageCard {}
        }
    }

    // The second stack: same width and spacing, left of the first and bottom-aligned with it.
    PanelWindow {
        anchors {
            bottom: true
            right: true
        }
        margins {
            bottom: Theme.margin
            right: Theme.margin + Theme.width + Theme.gap
        }
        implicitWidth: Theme.width
        implicitHeight: secondStack.implicitHeight
        color: "transparent"
        visible: !Theme.hidden

        WlrLayershell.namespace: "desktop-cards"
        WlrLayershell.layer: Theme.peeking ? WlrLayer.Overlay : WlrLayer.Bottom
        WlrLayershell.exclusionMode: ExclusionMode.Ignore
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        mask: Region {}

        ColumnLayout {
            id: secondStack
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            spacing: Theme.gap

            AiActivityCard {}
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
