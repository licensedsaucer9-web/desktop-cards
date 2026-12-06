import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "common"
import "cards/tuitype"
import "cards/launch-watch"
import "cards/ai-usage"

// All desktop cards in ONE layer-shell surface at the bottom right, below the windows: a single ColumnLayout, so the
// cards stack by their own content height and can never overlap or leave gaps. Top to bottom:
// tuitype, launch-watch, ai-usage. SUPER+U peeks (raises the stack above the windows):
//   qs -p <this directory> ipc call cards peek|unpeek|toggle
ShellRoot {
    id: root

    IpcHandler {
        target: "cards"

        function peek(): void {
            Theme.peeking = true
        }

        function unpeek(): void {
            Theme.peeking = false
        }

        function toggle(): void {
            Theme.peeking = !Theme.peeking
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

            TuitypeCard {}
            LaunchWatchCard {}
            AiUsageCard {}
        }
    }
}
