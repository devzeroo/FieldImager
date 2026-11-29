import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// S1 · System check (PRECHECK, WAIT_SOURCE). FR-019, CHK-001 to CHK-015.
Screen {
    id: screen
    readonly property var checks: snap.checks || { groups: [], blocking_failed: 0, clock: {} }
    readonly property var clock: checks.clock || {}
    readonly property bool clockPending: st === "PRECHECK" && !clock.confirmed
    readonly property bool failed: (checks.blocking_failed || 0) > 0
    readonly property bool ready: st === "WAIT_SOURCE"
    property date now: new Date()
    Timer { interval: 1000; running: screen.clockPending; repeat: true; onTriggered: screen.now = new Date() }

    function stamp(d) {
        function two(x) { return (x < 10 ? "0" : "") + x }
        return d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()) + " "
            + two(d.getHours()) + ":" + two(d.getMinutes())
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20

        ColumnLayout {
            Layout.preferredWidth: 470
            Layout.maximumWidth: 470
            Layout.fillHeight: true
            spacing: 16

            Hero {
                tone: screen.failed ? "fault" : screen.ready ? "ok" : "action"
                icon: screen.failed ? "shieldx" : screen.ready ? "shield" : "clock"
                title: screen.failed ? "System not ready"
                     : screen.ready ? "System ready"
                     : screen.clockPending ? "Confirm date and time" : "Checking the system…"
                subtitle: screen.failed ? screen.checks.blocking_failed + " blocking check"
                                          + (screen.checks.blocking_failed > 1 ? "s" : "")
                                          + " failed. Acquisition is disabled."
                        : screen.ready ? "Software verified and protection armed."
                        : "Every log entry uses this clock."
            }

            // Clock confirmation (CHK-014): the operator compares with a reliable clock.
            Panel {
                visible: screen.clockPending && !screen.failed
                Layout.fillWidth: true
                spacing: 14
                Cap { text: "Device date and time"; icon: "clock" }
                Text {
                    text: screen.stamp(screen.now)
                    color: Theme.text
                    font.family: Theme.mono
                    font.pixelSize: 40
                    font.weight: Font.Medium
                }
                Text {
                    Layout.fillWidth: true
                    text: "Compare with a reliable clock, such as your phone. The RTC has no "
                          + "battery, so the time may be wrong after a power cut."
                    color: Theme.muted
                    font.family: Theme.sans
                    font.pixelSize: 16
                    wrapMode: Text.WordWrap
                }
                RowLayout {
                    spacing: 12
                    Btn {
                        text: "It is correct"
                        icon: "check"
                        onClicked: screen.app.call("confirm_clock", { confirmed: true })
                    }
                    Btn {
                        kind: "ghost"
                        text: "It is wrong"
                        onClicked: screen.app.call("confirm_clock", { reported_offset_s: 0 })
                    }
                }
            }

            Panel {
                visible: !screen.clockPending || screen.failed
                Layout.fillWidth: true
                padH: 18
                padV: 18
                PanelArt {
                    Layout.fillWidth: true
                    highlight: screen.ready ? "source" : ""
                }
            }
            Text {
                visible: screen.ready
                Layout.fillWidth: true
                text: "Plug the <b><font color='" + Theme.source + "'>source media</font></b> into the "
                      + "<b><font color='" + Theme.source + "'>SOURCE</font></b> port."
                textFormat: Text.StyledText
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 22
                wrapMode: Text.WordWrap
                lineHeight: 1.1
            }
            Text {
                visible: screen.failed
                Layout.fillWidth: true
                text: "Fix the items marked in red, then tap Retry. Details are in the internal log."
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 18
                wrapMode: Text.WordWrap
            }
            Item { Layout.fillHeight: true }
        }

        GridLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            columns: 2
            columnSpacing: 14
            rowSpacing: 14
            Repeater {
                model: screen.checks.groups
                Panel {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredWidth: 300
                    Layout.alignment: Qt.AlignTop
                    padV: 14
                    Cap { text: modelData.title; icon: modelData.icon; Layout.bottomMargin: 4 }
                    CheckList { checks: modelData.items; compact: true }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Hint {
            icon: "clock"
            text: screen.clock.confirmed
                  ? screen.stamp(new Date(screen.clock.confirmed_at)) + ", confirmed by operator"
                  : "Date and time not confirmed yet"
        }
        Item { Layout.fillWidth: true }
        Btn {
            // Visible way into admin mode (calibration, clock, Wi-Fi, update); PIN required.
            objectName: "adminButton"
            kind: "ghost"
            text: "Admin"
            icon: "gear"
            onClicked: screen.app.openPin()
        }
        Hint { visible: screen.ready; text: "Waiting for the source…" }
        Btn {
            visible: screen.failed
            kind: "ghost"
            text: "Retry"
            icon: "arrow"
            iconRight: true
            onClicked: screen.app.call("rerun_precheck", {})
        }
    }
}
