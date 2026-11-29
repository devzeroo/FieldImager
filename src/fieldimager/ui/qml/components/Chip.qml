import QtQuick
import "../theme"

// Selectable chip (saved operators).
Rectangle {
    id: root
    property string text
    property string icon: ""
    property bool selected: false
    signal clicked()
    implicitHeight: 48
    radius: 24
    implicitWidth: row.implicitWidth + 32
    color: selected ? Theme.actionT : Theme.surface2
    border.width: selected ? 2 : 1.5
    border.color: selected ? Theme.action : Theme.line
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8
        Icon {
            visible: root.icon !== "" || root.selected
            name: root.selected ? "check" : root.icon
            size: 16
            color: Theme.text
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: root.text
            color: Theme.text
            font.family: Theme.sans
            font.pixelSize: 16
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    MouseArea { anchors.fill: parent; onClicked: root.clicked() }
}
