import QtQuick
import QtQuick.Layouts
import "../theme"

// Admin PIN entry (SDD 9.4). The daemon checks the PIN and applies the lockout.
Rectangle {
    id: root
    property string pin: ""
    property string error: ""
    property int lockedS: 0          // from the daemon when the lockout starts
    property int lockLeft: 0         // counted down locally
    onLockedSChanged: lockLeft = lockedS
    Timer {
        interval: 1000
        repeat: true
        running: root.lockLeft > 0 && root.visible
        onTriggered: root.lockLeft = Math.max(0, root.lockLeft - 1)
    }
    signal submit(string pin)
    signal cancel()
    color: Qt.rgba(0, 0, 0, 0.72)
    function reset() { pin = ""; error = "" }

    MouseArea { anchors.fill: parent }   // modal

    Panel {
        anchors.centerIn: parent
        width: 420
        padH: 28
        padV: 24
        spacing: 16
        fill: Theme.surface
        RowLayout {
            Layout.fillWidth: true
            Icon { name: "key"; size: 22; color: Theme.action }
            Text {
                Layout.fillWidth: true
                text: "Administrator PIN"
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 22
                font.weight: Font.DemiBold
            }
        }
        // One dot per digit typed. Empty placeholders would suggest a PIN length
        // (the PIN has 4 to 12 digits) and reveal nothing useful.
        Item {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 12 * 18 + 11 * 10
            Layout.preferredHeight: 22
            Row {
                objectName: "pinDots"
                anchors.centerIn: parent
                spacing: 10
                Repeater {
                    model: root.pin.length
                    Rectangle { width: 18; height: 18; radius: 9; color: Theme.text }
                }
            }
            Text {
                anchors.centerIn: parent
                visible: root.pin.length === 0
                text: "Enter the PIN (4 to 12 digits)"
                color: Theme.dim
                font.family: Theme.sans
                font.pixelSize: 15
            }
        }
        Text {
            Layout.fillWidth: true
            Layout.preferredHeight: 22
            horizontalAlignment: Text.AlignHCenter
            text: root.lockLeft > 0 ? "Too many attempts. Try again in " + root.lockLeft + " s."
                                   : root.error
            color: Theme.fault
            font.family: Theme.sans
            font.pixelSize: 15
        }
        GridLayout {
            Layout.alignment: Qt.AlignHCenter
            columns: 3
            rowSpacing: 10
            columnSpacing: 10
            Repeater {
                model: ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"]
                Rectangle {
                    required property string modelData
                    readonly property bool action: modelData === "OK"
                    Layout.preferredWidth: 104
                    Layout.preferredHeight: 68
                    radius: 14
                    color: action ? (root.pin.length >= 4 ? Theme.action : Theme.surface2)
                         : key.pressed ? Theme.line : Theme.surface2
                    Text {
                        anchors.centerIn: parent
                        text: modelData
                        color: parent.action && root.pin.length < 4 ? Theme.dim : Theme.text
                        font.family: Theme.sans
                        font.pixelSize: 26
                        font.weight: Font.DemiBold
                    }
                    MouseArea {
                        id: key
                        anchors.fill: parent
                        enabled: root.lockLeft === 0
                        onClicked: {
                            root.error = ""
                            if (modelData === "⌫")
                                root.pin = root.pin.slice(0, -1)
                            else if (modelData === "OK") {
                                if (root.pin.length >= 4) root.submit(root.pin)
                            } else if (root.pin.length < 12)
                                root.pin += modelData
                        }
                    }
                }
            }
        }
        Btn {
            Layout.alignment: Qt.AlignHCenter
            kind: "ghost"
            text: "Cancel"
            onClicked: root.cancel()
        }
    }
}
