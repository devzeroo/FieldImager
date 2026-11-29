import QtQuick
import "../theme"

// Press and hold for 1.5 s to confirm (SDD 9.1). Releasing early does nothing.
Rectangle {
    id: root
    property string text
    property string icon: "play"
    property string kind: "primary"   // primary or danger
    property bool active: true
    property int holdMs: 1500
    property real progress: 0
    signal held()
    objectName: "hold"

    implicitHeight: 72
    implicitWidth: row.implicitWidth + 68
    radius: 14
    clip: true
    color: !active ? Theme.surface2 : kind === "primary" ? Theme.action : "transparent"
    border.width: active && kind === "danger" ? 2 : 0
    border.color: Qt.rgba(1, 107/255, 107/255, 0.55)
    readonly property color fg: !active ? Theme.dim : kind === "primary" ? "white" : Theme.fault

    Rectangle {
        width: parent.width * root.progress
        height: parent.height
        color: root.kind === "danger" ? Qt.rgba(1, 107/255, 107/255, 0.25) : Qt.rgba(1, 1, 1, 0.22)
    }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 12
        Icon {
            name: root.icon
            size: 24
            color: root.fg
            anchors.verticalCenter: parent.verticalCenter
        }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            Text {
                text: root.text
                color: root.fg
                font.family: Theme.sans
                font.pixelSize: 20
                font.weight: Font.DemiBold
            }
            Text {
                text: (root.holdMs / 1000).toFixed(1) + " s"
                color: root.fg
                opacity: 0.8
                font.family: Theme.sans
                font.pixelSize: 14
                font.weight: Font.Medium
            }
        }
    }
    NumberAnimation {
        id: fill
        target: root
        property: "progress"
        from: 0
        to: 1
        duration: root.holdMs
        onFinished: if (area.pressed) root.held()
    }
    MouseArea {
        id: area
        anchors.fill: parent
        enabled: root.active
        onPressed: fill.restart()
        onReleased: { fill.stop(); root.progress = 0 }
        onCanceled: { fill.stop(); root.progress = 0 }
    }
}
