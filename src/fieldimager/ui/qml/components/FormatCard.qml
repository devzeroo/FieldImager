import QtQuick
import QtQuick.Layouts
import "../theme"

// Large radio card for the image format.
Rectangle {
    id: root
    property string title
    property string text
    property bool selected: false
    signal clicked()
    Layout.fillWidth: true
    implicitHeight: 118
    radius: 14
    color: selected ? Theme.actionT : Theme.surface2
    border.width: selected ? 2 : 1.5
    border.color: selected ? Theme.action : Theme.line
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: root.title
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 22
                font.weight: Font.DemiBold
            }
            Rectangle {
                width: 26; height: 26; radius: 13
                color: root.selected ? "white" : "transparent"
                border.width: root.selected ? 7 : 2
                border.color: root.selected ? Theme.action : Theme.dim
            }
        }
        Text {
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: root.text
            color: Theme.muted
            font.family: Theme.sans
            font.pixelSize: 15
            wrapMode: Text.WordWrap
            verticalAlignment: Text.AlignTop
        }
    }
    MouseArea { anchors.fill: parent; onClicked: root.clicked() }
}
