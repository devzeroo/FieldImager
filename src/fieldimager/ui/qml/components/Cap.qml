import QtQuick
import "../theme"

// Small uppercase caption above a panel's content.
Row {
    id: root
    property string text
    property string icon: ""
    property color color: Theme.muted
    spacing: 8
    Icon {
        visible: root.icon !== ""
        name: root.icon
        size: 16
        color: root.color
        anchors.verticalCenter: parent.verticalCenter
    }
    Text {
        text: root.text.toUpperCase()
        color: root.color
        font.family: Theme.sans
        font.pixelSize: 13
        font.weight: Font.DemiBold
        font.letterSpacing: 1.2
        anchors.verticalCenter: parent.verticalCenter
    }
}
