import QtQuick
import "../theme"

// Drawing of the physical panel; the port the operator must use now blinks.
Item {
    id: root
    property string highlight: ""   // "source", "target" or ""
    implicitWidth: 520
    implicitHeight: width > 0 ? 190 * width / 520 : 190
    readonly property real k: width / 520

    Item {
        width: 520
        height: 190
        scale: root.k
        transformOrigin: Item.TopLeft

        Rectangle {
            x: 6; y: 18; width: 508; height: 160; radius: 18
            color: "#141E26"; border.color: "#2A3A47"; border.width: 2
        }
        Repeater {
            model: [
                { side: "source", x: 34, label: "SOURCE", mode: "READ-ONLY", color: Theme.source,
                  tint: Qt.rgba(60/255, 200/255, 221/255, 0.18) },
                { side: "target", x: 366, label: "TARGET", mode: "READ/WRITE", color: Theme.target,
                  tint: Qt.rgba(168/255, 139/255, 1, 0.18) }
            ]
            Item {
                id: port
                required property var modelData
                readonly property bool lit: root.highlight === modelData.side
                Text {
                    x: modelData.side === "source" ? 40 : 480 - width
                    y: 40
                    text: modelData.label
                    color: modelData.color
                    font.family: Theme.sans; font.pixelSize: 17; font.weight: Font.Bold
                    font.letterSpacing: 2
                }
                Rectangle {
                    x: modelData.x; y: 76; width: 120; height: 44; radius: 8
                    color: parent.lit ? modelData.tint : "#0B1116"
                    border.color: modelData.color
                    border.width: parent.lit ? 3 : 1.5
                    SequentialAnimation on opacity {
                        running: port.lit
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.25; duration: 800; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1; duration: 800; easing.type: Easing.InOutSine }
                    }
                }
                Rectangle {
                    x: modelData.x + 24; y: 90; width: 72; height: 16; radius: 3
                    color: "#1D5DB8"
                }
                Text {
                    x: modelData.side === "source" ? 40 : 480 - width
                    y: 136
                    text: modelData.mode
                    color: Theme.muted
                    font.family: Theme.sans; font.pixelSize: 14; font.letterSpacing: 1
                }
                Column {
                    visible: parent.lit
                    x: modelData.x + 59; y: 132
                    spacing: 6
                    Repeater {
                        model: 5
                        Rectangle { width: 3; height: 5; color: modelData.color }
                    }
                }
            }
        }
        Rectangle { x: 255; y: 93; width: 10; height: 10; radius: 5; color: Theme.ok }
    }
}
