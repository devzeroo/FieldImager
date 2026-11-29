import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "../theme"
import "Fmt.js" as Fmt

// Simulation controls: plug and unplug virtual media, inject faults (SDD 18).
Rectangle {
    id: root
    property var sim: null
    property bool open: false
    signal command(string name, var args)
    width: 380
    color: "#1C1608"
    border.color: "#5A4410"
    border.width: 1
    x: open ? parent.width - width : parent.width
    Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

    MouseArea { anchors.fill: parent }   // keep taps inside the drawer

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: 18
        contentWidth: width
        contentHeight: col.implicitHeight
        clip: true
        ColumnLayout {
            id: col
            width: flick.width
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Icon { name: "sim"; size: 20; color: Theme.warn }
                Text {
                    Layout.fillWidth: true
                    text: "Simulation · " + (root.sim ? root.sim.scenario : "")
                    color: Theme.warn
                    font.family: Theme.sans; font.pixelSize: 17; font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    text: "✕"
                    color: Theme.muted
                    font.pixelSize: 22
                    MouseArea { anchors.fill: parent; anchors.margins: -12; onClicked: root.open = false }
                }
            }
            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.sim ? root.sim.description : ""
                color: Theme.muted
                font.family: Theme.sans; font.pixelSize: 13
                wrapMode: Text.WordWrap
            }
            Cap { text: "Media · tap a port to plug, again to unplug" }
            Repeater {
                model: root.sim ? root.sim.devices : []
                ColumnLayout {
                    id: device
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 6
                    Text {
                        Layout.fillWidth: true
                        text: modelData.name + " · " + Fmt.bytes(Number(modelData.size))
                        color: Theme.text
                        font.family: Theme.sans
                        font.pixelSize: 14
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Repeater {
                            model: ["SOURCE", "TARGET", "OTHER"]
                            Rectangle {
                                required property string modelData
                                readonly property string port: modelData
                                readonly property bool on: root.sim && root.sim.plugged
                                                           && root.sim.plugged[port] === device.modelData.id
                                readonly property color tone: port === "SOURCE" ? Theme.source
                                    : port === "TARGET" ? Theme.target : Theme.muted
                                Layout.fillWidth: true
                                implicitHeight: 40
                                radius: 8
                                color: on ? Qt.rgba(tone.r, tone.g, tone.b, 0.2) : Theme.surface2
                                border.width: on ? 2 : 1
                                border.color: on ? tone : Theme.line
                                Text {
                                    anchors.centerIn: parent
                                    text: parent.port
                                    color: parent.on ? parent.tone : Theme.muted
                                    font.family: Theme.sans
                                    font.pixelSize: 12
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: 0.8
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: parent.on
                                        ? root.command("sim_unplug", { port: parent.port })
                                        : root.command("sim_plug", { port: parent.port,
                                                                     device: device.modelData.id })
                                }
                            }
                        }
                    }
                }
            }
            Cap { text: "Inject a source violation"; color: Theme.fault }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: [
                        { kind: "rw", label: "RO flag cleared" },
                        { kind: "mount", label: "Mounted rw" },
                        { kind: "holder", label: "Holder (dm)" },
                        { kind: "identity", label: "Identity changed" }
                    ]
                    Rectangle {
                        required property var modelData
                        height: 40; radius: 8
                        width: vText.implicitWidth + 20
                        color: Theme.faultT
                        Text {
                            id: vText
                            anchors.centerIn: parent
                            text: modelData.label
                            color: Theme.fault
                            font.family: Theme.sans; font.pixelSize: 13
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: root.command("sim_violate", { kind: modelData.kind })
                        }
                    }
                }
            }
            Cap { text: "Temperature · " + (root.sim ? Math.round(root.sim.temp_c) : 0) + " °C" }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: [48, 72, 86]
                    Rectangle {
                        required property int modelData
                        height: 40; radius: 8; width: 72
                        color: Theme.surface2
                        Text {
                            anchors.centerIn: parent
                            text: modelData + " °C"
                            color: Theme.text
                            font.family: Theme.sans; font.pixelSize: 13
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: root.command("sim_temperature", { temp_c: modelData })
                        }
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: "Admin PIN in simulation: see the scenario file (default 1234). "
                      + "Long-press the logo for 3 s to open admin."
                color: Theme.dim
                font.family: Theme.sans; font.pixelSize: 12
                wrapMode: Text.WordWrap
            }
        }
    }
}
