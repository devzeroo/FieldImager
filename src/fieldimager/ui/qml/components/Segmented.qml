import QtQuick
import QtQuick.Layouts
import "../theme"

// Segmented choice. options: [{value, label}].
Rectangle {
    id: root
    property var options: []
    property string value
    property bool active: true
    signal picked(string value)
    Layout.fillWidth: true
    implicitHeight: 56
    radius: 12
    color: Theme.surface2
    opacity: active ? 1 : 0.45
    RowLayout {
        anchors.fill: parent
        anchors.margins: 4
        spacing: 4
        Repeater {
            model: root.options
            Rectangle {
                required property var modelData
                readonly property bool on: modelData.value === root.value
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 9
                color: on ? Theme.bg : "transparent"
                border.width: on ? 1 : 0
                border.color: Theme.line
                Text {
                    anchors.centerIn: parent
                    text: modelData.label
                    color: parent.on ? Theme.text : Theme.muted
                    font.family: Theme.sans
                    font.pixelSize: 16
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: root.active
                    onClicked: root.picked(modelData.value)
                }
            }
        }
    }
}
