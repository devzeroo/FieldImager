import QtQuick
import QtQuick.Layouts
import "../theme"

// One port in the bottom rail: tag, two lines of text and a status pill.
Rectangle {
    id: root
    property bool target: false
    property string line1
    property string line2
    property bool empty: false
    property bool fault: false
    property string pillText: "empty"
    property string pillIcon: ""
    property string pillTone: "mute"
    Layout.fillWidth: true
    implicitHeight: 62
    radius: 12
    color: Theme.surface2
    border.width: fault ? 2 : 0
    border.color: Theme.fault

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 14
        spacing: 14
        layoutDirection: root.target ? Qt.RightToLeft : Qt.LeftToRight
        PTag { target: root.target }
        ColumnLayout {
            spacing: 1
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                horizontalAlignment: root.target ? Text.AlignRight : Text.AlignLeft
                text: root.line1
                color: root.empty ? Theme.muted : Theme.text
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: root.empty ? Font.Medium : Font.DemiBold
                elide: Text.ElideRight
            }
            Text {
                Layout.fillWidth: true
                horizontalAlignment: root.target ? Text.AlignRight : Text.AlignLeft
                text: root.line2
                color: Theme.muted
                font.family: Theme.mono
                font.pixelSize: 13
                elide: Text.ElideRight
            }
        }
        Pill { small: true; text: root.pillText; icon: root.pillIcon; tone: root.pillTone }
    }
}
