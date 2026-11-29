import QtQuick
import "../theme"

// Muted line next to the action buttons.
Row {
    id: root
    property string text
    property string icon: ""
    property color color: Theme.muted
    spacing: 10
    Icon {
        visible: root.icon !== ""
        name: root.icon
        size: 18
        color: root.color
        anchors.verticalCenter: parent.verticalCenter
    }
    Text {
        text: root.text
        color: root.color
        font.family: Theme.sans
        font.pixelSize: 16
        anchors.verticalCenter: parent.verticalCenter
    }
}
