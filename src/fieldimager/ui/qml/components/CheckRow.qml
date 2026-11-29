import QtQuick
import QtQuick.Layouts
import "../theme"

// One check result: status dot, label, value on the right (SDD 9.1).
Item {
    id: root
    property string status: "wait"   // ok, warn, fail, wait
    property string label
    property string value
    property bool first: false
    property bool compact: false
    Layout.fillWidth: true
    implicitHeight: compact ? 38 : 44
    implicitWidth: 320

    readonly property string kind: status === "fail" ? "fault" : status

    Rectangle {
        visible: !root.first
        width: parent.width
        height: 1
        color: Theme.panelLine
    }
    Rectangle {
        id: dot
        width: 26
        height: 26
        radius: 13
        anchors.verticalCenter: parent.verticalCenter
        color: root.kind === "wait" ? "transparent" : Theme.toneT(root.kind)
        border.width: root.kind === "wait" ? 2 : 0
        border.color: Theme.dim
        Icon {
            anchors.centerIn: parent
            visible: root.kind !== "wait"
            size: 15
            stroke: 3
            color: Theme.tone(root.kind)
            name: root.kind === "ok" ? "check" : root.kind === "warn" ? "alert" : "x"
        }
    }
    Text {
        id: lb
        anchors.left: dot.right
        anchors.leftMargin: 12
        anchors.right: val.left
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        text: root.label
        color: Theme.text
        font.family: Theme.sans
        font.pixelSize: 17
        elide: Text.ElideRight
    }
    Text {
        id: val
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(implicitWidth, root.width * 0.5)
        horizontalAlignment: Text.AlignRight
        text: root.value
        color: root.kind === "fault" ? Theme.fault : root.kind === "warn" ? Theme.warn : Theme.muted
        font.family: Theme.mono
        font.pixelSize: 14
        elide: Text.ElideLeft
    }
}
