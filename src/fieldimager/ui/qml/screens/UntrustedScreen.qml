import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// X2 · Untrusted software (UNTRUSTED). FR-013, FR-014, SR-007, SR-008.
Screen {
    id: screen
    readonly property var integrity: snap.integrity || { checks: [], details: {} }
    readonly property var details: integrity.details || {}

    Hero {
        tone: "fault"
        icon: "shieldx"
        title: "Untrusted software · acquisition disabled"
        subtitle: screen.integrity.reason || "The software does not match the signed release."
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Cap { text: "Integrity check"; icon: "shield"; Layout.bottomMargin: 6 }
            CheckList { checks: screen.integrity.checks }
            Rectangle {
                visible: !!screen.details.path
                Layout.fillWidth: true
                Layout.topMargin: 12
                implicitHeight: diag.implicitHeight + 28
                radius: 12
                color: Theme.bg
                ColumnLayout {
                    id: diag
                    anchors.fill: parent
                    anchors.margins: 14
                    anchors.leftMargin: 16
                    spacing: 6
                    Text {
                        Layout.fillWidth: true
                        text: screen.details.path || ""
                        color: Theme.text
                        font.family: Theme.mono
                        font.pixelSize: 14
                        wrapMode: Text.WrapAnywhere
                    }
                    Text {
                        text: "expected " + Fmt.groups(screen.details.expected).slice(0, 4).join(" ") + " …"
                        color: Theme.muted
                        font.family: Theme.mono
                        font.pixelSize: 14
                    }
                    Text {
                        text: "found    " + Fmt.groups(screen.details.found).slice(0, 4).join(" ") + " …"
                        color: Theme.fault
                        font.family: Theme.mono
                        font.pixelSize: 14
                    }
                }
            }
            Item { Layout.fillHeight: true }
        }
        Panel {
            Layout.preferredWidth: 470
            Layout.fillHeight: true
            spacing: 14
            Cap { text: "How to fix" }
            Text {
                Layout.fillWidth: true
                text: "Call the administrator. Reinstalling the signed release restores the files:"
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 18
                wrapMode: Text.WordWrap
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 44
                radius: 10
                color: Theme.bg
                border.color: Theme.line
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    x: 14
                    text: "sudo fieldimager-update v" + (screen.integrity.version || "1.0.0")
                    color: Theme.text
                    font.family: Theme.mono
                    font.pixelSize: 16
                }
            }
            Text {
                Layout.fillWidth: true
                text: "INTEGRITY_FAILURE event recorded in the internal log."
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 15
                wrapMode: Text.WordWrap
            }
            Item { Layout.fillHeight: true }
        }
    }
}
