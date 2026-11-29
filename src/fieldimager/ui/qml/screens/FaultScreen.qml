import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// X1 · Protection fault (PROTECTION_FAULT, SESSION_COMPROMISED). SDD 8.3 R-5, SR-002.
Screen {
    id: screen
    readonly property var f: snap.fault || { actions: [] }
    readonly property bool compromised: st === "SESSION_COMPROMISED"
    readonly property bool sourcePresent: !!snap.source

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: alarmRow.implicitHeight + 44
        radius: 18
        color: Theme.fault
        RowLayout {
            id: alarmRow
            anchors.fill: parent
            anchors.margins: 22
            anchors.leftMargin: 26
            spacing: 22
            Icon { name: "shieldx"; size: 54; stroke: 2.4; color: "#2A0508" }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    text: "Source protection fault"
                    color: "#2A0508"
                    font.family: Theme.sans
                    font.pixelSize: 36
                    font.weight: Font.Bold
                }
                Text {
                    Layout.fillWidth: true
                    text: screen.f.time + " · " + screen.f.message
                          + (screen.compromised ? ". Session compromised." : ". Acquisition blocked.")
                    color: "#2A0508"
                    font.family: Theme.sans
                    font.pixelSize: 19
                    font.weight: Font.Medium
                    wrapMode: Text.WordWrap
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Cap { text: "The system already"; Layout.bottomMargin: 6 }
            CheckList {
                checks: (screen.f.actions || []).map(function (a) {
                    return { status: "ok", label: a.label, value: a.value }
                })
            }
            Item { Layout.fillHeight: true }
        }
        Panel {
            Layout.preferredWidth: 520
            Layout.fillHeight: true
            spacing: 14
            Cap { text: "What to do now" }
            Steps {
                items: [
                    screen.compromised ? "Do not use the partial image as evidence."
                                       : "Do not trust this source connection.",
                    "Remove the source and write the event time on the case form.",
                    "Hold \"Acknowledge\" to record it and return to the system check."
                ]
            }
            Text {
                Layout.fillWidth: true
                text: screen.f.detail || ""
                color: Theme.muted
                font.family: Theme.mono
                font.pixelSize: 14
                wrapMode: Text.WrapAnywhere
            }
            Item { Layout.fillHeight: true }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Item { Layout.fillWidth: true }
        Hint {
            visible: screen.f.acknowledged === true
            icon: screen.sourcePresent ? "usb" : "check"
            color: Theme.text
            text: screen.sourcePresent ? "Acknowledged. Remove the source to continue."
                                       : "Acknowledged."
        }
        HoldButton {
            visible: screen.f.acknowledged !== true
            kind: "danger"
            icon: "check"
            text: "Hold to acknowledge"
            onHeld: screen.app.call("acknowledge_fault", {})
        }
    }
}
