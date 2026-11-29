import QtQuick
import "../theme"

// Touch button, at least 64 px tall. kind: primary, ghost, danger.
Rectangle {
    id: root
    property string text
    property string icon: ""
    property bool iconRight: false
    property string kind: "primary"
    property bool active: true
    signal clicked()

    readonly property bool ghost: kind === "ghost"
    implicitHeight: ghost ? 64 : 72
    implicitWidth: row.implicitWidth + 68
    radius: 14
    color: !active ? Theme.surface2
         : kind === "primary" ? (area.pressed ? Qt.darker(Theme.action, 1.15) : Theme.action)
         : area.pressed ? Theme.surface2 : "transparent"
    border.width: active && kind !== "primary" ? (kind === "danger" ? 2 : 1.5) : 0
    border.color: kind === "danger" ? Qt.rgba(1, 107/255, 107/255, 0.55) : Theme.panelLine
    readonly property color fg: !active ? Theme.dim
        : kind === "primary" ? "white" : kind === "danger" ? Theme.fault : Theme.text

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 12
        layoutDirection: root.iconRight ? Qt.RightToLeft : Qt.LeftToRight
        Icon {
            visible: root.icon !== ""
            name: root.icon
            size: 24
            color: root.fg
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: root.text
            color: root.fg
            font.family: Theme.sans
            font.pixelSize: 20
            font.weight: Font.DemiBold
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        enabled: root.active
        onClicked: root.clicked()
    }
}
