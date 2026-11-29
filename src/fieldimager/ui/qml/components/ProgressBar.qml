import QtQuick
import QtQuick.Layouts
import "../theme"

// Acquisition progress bar with a moving sheen while running.
Rectangle {
    id: root
    property real value: 0      // 0..1
    property bool running: true
    property color fill: Theme.action
    Layout.fillWidth: true
    implicitHeight: 18
    radius: height / 2
    color: Theme.surface2
    clip: true
    Rectangle {
        id: bar
        width: Math.max(root.height, root.width * Math.min(1, root.value))
        visible: root.value > 0
        height: parent.height
        radius: parent.radius
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Qt.darker(root.fill, 1.12) }
            GradientStop { position: 1; color: root.fill }
        }
        clip: true
        Rectangle {
            id: sheen
            visible: root.running
            width: bar.width
            height: parent.height
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "transparent" }
                GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.25) }
                GradientStop { position: 1; color: "transparent" }
            }
            NumberAnimation on x {
                running: root.running
                from: -bar.width; to: bar.width
                duration: 2400; loops: Animation.Infinite
            }
        }
    }
}
