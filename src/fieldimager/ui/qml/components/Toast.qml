import QtQuick
import "../theme"

// Short message above the port rail. tone: info, warn, fault.
Rectangle {
    id: root
    property string tone: "info"
    function show(message, kind) {
        label.text = message
        tone = kind || "info"
        opacity = 1
        timer.restart()
    }
    anchors.horizontalCenter: parent.horizontalCenter
    width: Math.min(label.implicitWidth + 40, 900)
    height: label.implicitHeight + 24
    radius: 12
    opacity: 0
    visible: opacity > 0
    color: tone === "fault" ? Theme.fault : tone === "warn" ? Theme.warn : Theme.text
    Behavior on opacity { NumberAnimation { duration: 200 } }
    Text {
        id: label
        anchors.centerIn: parent
        width: Math.min(implicitWidth, 860)
        color: tone === "info" ? Theme.bg : "#2A0508"
        font.family: Theme.sans
        font.pixelSize: 16
        font.weight: Font.DemiBold
        wrapMode: Text.WordWrap
        horizontalAlignment: Text.AlignHCenter
    }
    Timer { id: timer; interval: 3500; onTriggered: root.opacity = 0 }
}
