import QtQuick
import "../theme"

// Solid SOURCE or TARGET tag, the same color as the physical port label.
Rectangle {
    id: root
    property bool target: false
    implicitHeight: 26
    radius: 7
    implicitWidth: label.implicitWidth + 20
    color: target ? Theme.target : Theme.source
    Text {
        id: label
        anchors.centerIn: parent
        text: root.target ? "TARGET" : "SOURCE"
        color: root.target ? "#160B33" : "#04191D"
        font.family: Theme.sans
        font.pixelSize: 13
        font.weight: Font.Bold
        font.letterSpacing: 1.3
    }
}
