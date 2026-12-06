import QtQuick
import QtQuick.Layouts

// The frame every card is built in: background, border, header (title left, hint right), body, and the
// footer with the update line at the bottom right. A card puts its content inside and sets title/hint/updated.
// The height comes from the content (implicitHeight), so the stack in shell.qml can never overlap or leave gaps;
// a card with nothing to show sets visible: false and the others close up.
Rectangle {
    id: frame

    property string title: ""
    property string hint: ""
    property string updated: ""     // e.g. "updated 14:40"; empty shows "loading…"
    default property alias content: body.data

    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 2 * Theme.pad
    radius: Theme.radius
    color: Theme.cardColor
    border.width: 1
    border.color: Theme.borderColor

    ColumnLayout {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.pad
        spacing: Theme.rowSpacing

        RowLayout {
            Layout.fillWidth: true
            visible: frame.title !== ""
            Text {
                text: frame.title
                color: Theme.accent
                font.pixelSize: Theme.fontTitle
                font.bold: true
            }
            Item { Layout.fillWidth: true }
            Text {
                text: frame.hint
                color: Theme.fg(0.45)
                font.pixelSize: Theme.fontMeta
            }
        }

        ColumnLayout {
            id: body
            Layout.fillWidth: true
            spacing: Theme.rowSpacing
        }

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            Text {
                text: frame.updated !== "" ? frame.updated : "loading…"
                color: Theme.fg(0.45)
                font.pixelSize: Theme.fontMeta
            }
        }
    }
}
