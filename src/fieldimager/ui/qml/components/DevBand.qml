import QtQuick
import "../theme"

// Striped band under the top bar in simulation or development mode (SDD 18).
Rectangle {
    id: root
    property string text: "SIMULATION · NOT FOR EVIDENCE"
    signal clicked()
    height: 26
    color: "#2C2006"
    clip: true
    Row {
        x: -26
        Repeater {
            model: Math.ceil(root.width / 24) + 4
            Rectangle {
                width: 12; height: 60; y: -17
                color: "#3A2A07"
                rotation: 45
                x: 0
                Rectangle { x: 12; width: 12; height: 60; color: "#2C2006" }
            }
        }
    }
    Text {
        anchors.centerIn: parent
        text: root.text
        color: Theme.warn
        font.family: Theme.sans
        font.pixelSize: 13
        font.weight: Font.DemiBold
        font.letterSpacing: 0.8
        style: Text.Outline
        styleColor: "#2C2006"
    }
    MouseArea { anchors.fill: parent; onClicked: root.clicked() }
}
