import QtQuick
import QtQuick.Layouts
import "../theme"

// Small stat tile: label above a large value with an optional unit.
Rectangle {
    id: root
    property string label
    property string value
    property string unit: ""
    property color valueColor: Theme.text
    Layout.fillWidth: true
    implicitHeight: 74
    radius: 12
    color: Theme.surface2
    Column {
        anchors.fill: parent
        anchors.margins: 12
        anchors.leftMargin: 14
        spacing: 2
        Text {
            text: root.label
            color: Theme.muted
            font.family: Theme.sans
            font.pixelSize: 13
        }
        Text {
            text: root.value + (root.unit ? " <font size='3' color='" + Theme.muted + "'>"
                                + root.unit + "</font>" : "")
            textFormat: Text.StyledText
            color: root.valueColor
            font.family: Theme.sans
            font.pixelSize: 26
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
        }
    }
}
