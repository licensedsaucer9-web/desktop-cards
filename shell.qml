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

// All desktop cards in ONE layer-shell surface at the bottom right, below the windows: a single ColumnLayout, so the
// cards stack by their own content height and can never overlap or leave gaps. Top to bottom:
// theme, tuitype, launch-watch, weather, ai-usage. SUPER+U peeks (raises the stack above the windows); a double-tap hides or shows it:
//   qs -p <this directory> ipc call cards peek|unpeek|toggle|hide|show
// SUPER+ALT+W opens the weather options panel; the same surface answers to:
//   qs -p <this directory> ipc call cards options|closeOptions
ShellRoot {
    id: root

    property double lastPeekAt: 0

    // The weather card's options panel: SUPER + ALT + W toggles it, Escape (or the same binding) closes it.
    property bool optionsOpen: false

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
            root.optionsOpen = !root.optionsOpen
        }

        function closeOptions(): void {
            root.optionsOpen = false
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

    // Above the stack, its own surface: opening it must not resize the cards or take their focus.
    OptionsPanel {
        open: root.optionsOpen
        onClosed: root.optionsOpen = false
        onApplied: weatherCard.reload()
    }
}
