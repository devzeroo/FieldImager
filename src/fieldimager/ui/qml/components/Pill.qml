import QtQuick
import "../theme"

// Rounded status label. tone: ok, warn, fault, tgt, src, action, mute.
Rectangle {
    id: root
    property string text
    property string icon: ""
    property string tone: "mute"
    property bool small: false
    implicitHeight: small ? 28 : 30
    radius: height / 2
    implicitWidth: row.implicitWidth + (small ? 20 : 24)
    color: tone === "mute" ? Theme.surface2 : Theme.toneT(tone)
    readonly property color fg: tone === "mute" ? Theme.muted : Theme.tone(tone)
    Row {
        id: row
        anchors.centerIn: parent
        spacing: root.small ? 5 : 7
        Icon {
            visible: root.icon !== ""
            name: root.icon
            size: root.small ? 13 : 15
            color: root.fg
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: root.text
            color: root.fg
            font.family: Theme.sans
            font.pixelSize: root.small ? 12 : 14
            font.weight: Font.DemiBold
            font.letterSpacing: 0.4
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
