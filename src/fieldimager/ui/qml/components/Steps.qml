import QtQuick
import QtQuick.Layouts
import "../theme"

// Numbered instructions ("what to do now").
ColumnLayout {
    id: root
    property var items: []
    property int pixelSize: 18
    spacing: 10
    Layout.fillWidth: true
    Repeater {
        model: root.items
        RowLayout {
            required property string modelData
            required property int index
            Layout.fillWidth: true
            spacing: 12
            Rectangle {
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 34
                Layout.preferredHeight: 34
                radius: 17
                color: Theme.text
                Text {
                    anchors.centerIn: parent
                    text: index + 1
                    color: "#1A0B0D"
                    font.family: Theme.sans
                    font.pixelSize: 16
                    font.weight: Font.Bold
                }
            }
            Text {
                Layout.fillWidth: true
                Layout.topMargin: 5
                text: modelData
                textFormat: Text.StyledText
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: root.pixelSize
                wrapMode: Text.WordWrap
            }
        }
    }
}
