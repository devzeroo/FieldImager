import QtQuick
import QtQuick.Layouts
import "../theme"

// Screen headline: tinted badge with an icon, title and one line of context.
RowLayout {
    id: root
    property string tone: "ok"
    property string icon: "check"
    property string title
    property string subtitle
    property bool busy: false
    spacing: 20
    Layout.fillWidth: true

    Rectangle {
        Layout.preferredWidth: 76
        Layout.preferredHeight: 76
        radius: 22
        color: Theme.toneT(root.tone)
        Icon {
            anchors.centerIn: parent
            name: root.icon
            size: 40
            color: Theme.tone(root.tone)
            RotationAnimation on rotation {
                running: root.busy
                from: 0; to: 360; duration: 1600; loops: Animation.Infinite
            }
        }
    }
    ColumnLayout {
        spacing: 6
        Layout.fillWidth: true
        Text {
            Layout.fillWidth: true
            text: root.title
            color: Theme.text
            font.family: Theme.sans
            font.pixelSize: 34
            font.weight: Font.DemiBold
            wrapMode: Text.WordWrap
        }
        Text {
            Layout.fillWidth: true
            visible: root.subtitle !== ""
            text: root.subtitle
            textFormat: Text.StyledText
            color: Theme.muted
            font.family: Theme.sans
            font.pixelSize: 19
            wrapMode: Text.WordWrap
        }
    }
}
