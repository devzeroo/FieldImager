import QtQuick
import QtQuick.Layouts
import "../theme"
import "Fmt.js" as Fmt

// Brand, the six flow steps and system status (SDD 9.2).
Rectangle {
    id: root
    property int step: 1
    property bool off: false
    property string adminTitle: ""
    property bool untrusted: false
    property bool devBuild: false     // integrity DEV: unsigned build (SDD 16.5)
    property var health: null
    property var clockInfo: null      // snap.clock: time zone, UTC offset and label (FR-024)
    property date now: new Date()
    signal logoHeld()
    signal clockClicked()

    readonly property var steps: ["System", "Source", "Target", "Options", "Acquisition", "Done"]
    height: Theme.topH
    color: Theme.barBg
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.panelLine }

    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.now = new Date() }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 24
        anchors.rightMargin: 20
        spacing: 20

        Row {
            spacing: 10
            Logo {
                size: 28
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    // Hidden admin entry: a 3 s press on the logo (SDD 9.4).
                    anchors.fill: parent
                    anchors.margins: -12
                    pressAndHoldInterval: 3000
                    onPressAndHold: root.logoHeld()
                }
            }
            Text {
                text: "FieldImager"
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 19
                font.weight: Font.DemiBold
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        Row {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignHCenter
            spacing: 4
            Repeater {
                model: root.adminTitle !== "" ? [root.adminTitle] : root.steps
                Rectangle {
                    required property string modelData
                    required property int index
                    readonly property int n: index + 1
                    readonly property bool admin: root.adminTitle !== ""
                    readonly property bool done: !admin && !root.off && n < root.step
                    readonly property bool cur: admin || (!root.off && n === root.step)
                    height: 38
                    radius: 19
                    width: stepRow.implicitWidth + 22
                    color: cur ? Theme.surface2 : "transparent"
                    opacity: root.off ? 0.35 : 1
                    Row {
                        id: stepRow
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 8
                        Rectangle {
                            width: 24; height: 24; radius: 12
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property color c: parent.parent.cur ? Theme.action
                                : parent.parent.done ? Theme.ok : "transparent"
                            color: c
                            border.width: 1.5
                            border.color: parent.parent.cur ? Theme.action
                                : parent.parent.done ? Theme.ok : Theme.dim
                            Icon {
                                visible: parent.parent.parent.done || parent.parent.parent.admin
                                anchors.centerIn: parent
                                name: parent.parent.parent.admin ? "gear" : "check"
                                size: 14
                                stroke: 2.6
                                color: parent.parent.parent.admin ? "white" : "#05140D"
                            }
                            Text {
                                visible: !parent.parent.parent.done && !parent.parent.parent.admin
                                anchors.centerIn: parent
                                text: parent.parent.parent.n
                                color: parent.parent.parent.cur ? "white" : Theme.dim
                                font.family: Theme.sans
                                font.pixelSize: 12
                                font.weight: Font.DemiBold
                            }
                        }
                        Text {
                            text: modelData
                            anchors.verticalCenter: parent.verticalCenter
                            color: parent.parent.cur ? Theme.text
                                : parent.parent.done ? Theme.muted : Theme.dim
                            font.family: Theme.sans
                            font.pixelSize: 15
                        }
                    }
                }
            }
        }

        Row {
            spacing: 16
            readonly property real temp: root.health ? root.health.temp_c : 0
            SysItem {
                visible: root.health !== null
                icon: "temp"
                text: Math.round(parent.temp) + " °C"
                tone: root.health && root.health.alarm ? "fault"
                    : root.health && root.health.warning ? "warn" : ""
            }
            SysItem {
                visible: root.health !== null
                icon: "bolt"
                text: root.health ? (root.health.undervoltage ? "Low power" : root.health.supply) : ""
                tone: root.health && (root.health.undervoltage || root.health.throttled) ? "warn" : "ok"
            }
            SysItem {
                icon: root.untrusted ? "shieldx" : "shield"
                text: root.untrusted ? "Untrusted" : root.devBuild ? "Dev build" : "Trusted"
                tone: root.untrusted ? "fault" : root.devBuild ? "warn" : "ok"
            }
            Item {
                objectName: "topClock"
                width: clockRow.implicitWidth
                height: clockRow.implicitHeight
                anchors.verticalCenter: parent.verticalCenter
                Row {
                    id: clockRow
                    spacing: 6
                    Text {
                        text: Fmt.hhmmDevice(root.now, root.clockInfo)
                        color: Theme.text
                        font.family: Theme.mono
                        font.pixelSize: 18
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        objectName: "topClockZone"
                        visible: text !== ""
                        text: root.clockInfo ? root.clockInfo.label || "" : ""
                        color: Theme.muted
                        font.family: Theme.sans
                        font.pixelSize: 13
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                MouseArea {
                    // Tap the clock to change the date, time or time zone (admin PIN).
                    anchors.fill: parent
                    anchors.margins: -14
                    onClicked: root.clockClicked()
                }
            }
        }
    }

    component SysItem: Row {
        property string icon
        property string text
        property string tone: ""
        spacing: 6
        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
        readonly property color fg: tone === "" ? Theme.muted : Theme.tone(tone)
        Icon { name: parent.icon; size: 18; color: parent.fg; anchors.verticalCenter: parent.verticalCenter }
        Text {
            text: parent.text
            color: parent.fg
            font.family: Theme.sans
            font.pixelSize: 15
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
