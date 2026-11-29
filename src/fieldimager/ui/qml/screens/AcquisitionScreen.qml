import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// S6 · Acquisition in progress (ACQUIRING, VERIFYING, FINALIZING). FR-004, FR-010, FR-020.
Screen {
    id: screen
    spacing: 16
    readonly property var p: snap.progress || { phase: "reading", bytes: 0, total: 1, history: [] }
    readonly property var source: snap.source
    readonly property var target: snap.target
    readonly property var protection: snap.protection || {}
    readonly property real fraction: p.total ? p.bytes / p.total : 0
    // Ports linked at USB 2 speed, shown quietly next to the speed (evidence often is USB 2).
    readonly property string usb2: {
        function slow(d) { return !!d && !!d.info && (d.info.link || "").indexOf("USB 2") === 0 }
        var ports = []
        if (slow(source)) ports.push("SOURCE")
        if (slow(target)) ports.push("TARGET")
        return ports.length === 2 ? "both" : ports.join("")
    }
    readonly property var phases: [
        { id: "reading", label: "Reading" },
        { id: "verifying", label: "Verification" },
        { id: "finalizing", label: "Finalizing" }
    ]
    readonly property int phaseIndex: st === "FINALIZING" ? 2 : st === "VERIFYING" ? 1 : 0

    function time(epoch) {
        if (!epoch) return "–"
        var d = new Date(epoch * 1000)
        function two(x) { return (x < 10 ? "0" : "") + x }
        return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds())
    }
    function protectionChecks() {
        var pr = source ? source.protection : null
        if (!pr) return []
        var parts = pr.parts_ro || []
        var ro = parts.filter(function (x) { return x }).length
        function c(ok, label, value) { return { status: ok ? "ok" : "fail", label: label, value: value } }
        return [
            c(pr.ro, "ro = 1 · disk", ""),
            c(ro === parts.length, "ro = 1 · partitions", ro + "/" + parts.length),
            c(!pr.mounted, "Mounted", pr.mounted ? "yes" : "no"),
            c(source.status !== "fault", "Write violation", source.status === "fault" ? "detected" : "none"),
            c(true, "Last check", time(protection.last_check)),
            c(true, "Audit chain", Fmt.thousands(protection.events) + " events")
        ]
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 14

            Row {
                spacing: 10
                Repeater {
                    model: screen.phases
                    Row {
                        required property var modelData
                        required property int index
                        spacing: 8
                        readonly property color c: index < screen.phaseIndex ? Theme.ok
                            : index === screen.phaseIndex ? Theme.action : Theme.dim
                        Rectangle {
                            visible: index > 0
                            width: 28; height: 1.5
                            color: Theme.line
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Rectangle {
                            width: 10; height: 10; radius: 5
                            color: parent.c
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: modelData.label
                            color: parent.c
                            font.family: Theme.sans
                            font.pixelSize: 15
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Row {
                    Layout.alignment: Qt.AlignBottom
                    Text {
                        id: percent
                        text: (screen.fraction * 100).toFixed(1)
                        color: Theme.text
                        font.family: Theme.sans
                        font.pixelSize: 96
                        font.weight: Font.DemiBold
                        font.letterSpacing: -2.5
                        font.features: { "tnum": 1 }
                    }
                    Text {
                        anchors.baseline: percent.baseline
                        text: "%"
                        color: Theme.muted
                        font.family: Theme.sans
                        font.pixelSize: 40
                        font.weight: Font.Medium
                    }
                }
                Item { Layout.fillWidth: true }
                Text {
                    Layout.alignment: Qt.AlignBottom
                    Layout.bottomMargin: 10
                    horizontalAlignment: Text.AlignRight
                    text: (screen.phaseIndex === 1 ? "verified " : "") + Fmt.bytes(screen.p.bytes)
                          + " of " + Fmt.bytes(screen.p.total) + "<br><font color='" + Theme.text + "'>"
                          + (screen.p.format || "") + " · "
                          + (screen.source ? screen.source.info.model.replace("Portable SSD ", "") : "")
                          + " → " + (screen.target ? screen.target.info.model : "") + "</font>"
                    textFormat: Text.StyledText
                    color: Theme.muted
                    font.family: Theme.sans
                    font.pixelSize: 18
                }
            }

            ProgressBar {
                value: screen.fraction
                running: st !== "FINALIZING"
                fill: screen.phaseIndex === 1 ? Theme.ok : Theme.action
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Stat {
                    label: "Speed" + (screen.usb2 ? " · " + screen.usb2 + " on USB 2" : "")
                    value: Fmt.rate(screen.p.rate_bps)
                    unit: "MB/s"
                }
                Stat { label: "Elapsed"; value: Fmt.clock(screen.p.elapsed_s) }
                Stat { label: "Remaining"; value: Fmt.remaining(screen.p.eta_s) }
                Stat {
                    label: "Unreadable sectors"
                    value: Fmt.thousands(screen.p.bad_sectors)
                    valueColor: screen.p.bad_sectors > 0 ? Theme.warn : Theme.ok
                }
            }

            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                padV: 12
                padH: 16
                SpeedChart {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    samples: screen.p.history || []
                }
            }
        }

        ColumnLayout {
            Layout.preferredWidth: 420
            Layout.maximumWidth: 420
            Layout.fillHeight: true
            spacing: 14
            Panel {
                Layout.fillWidth: true
                padV: 14
                Cap { text: "Source protection"; icon: "lock"; color: Theme.source; Layout.bottomMargin: 4 }
                CheckList { checks: screen.protectionChecks(); compact: true }
            }
            Panel {
                Layout.fillWidth: true
                Layout.fillHeight: true
                padV: 14
                padH: 16
                clip: true
                Cap { text: "Recent events"; Layout.bottomMargin: 6 }
                Repeater {
                    model: (screen.snap.audit_tail || []).slice(0, 5)
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            text: modelData.time
                            color: Theme.dim
                            font.family: Theme.mono
                            font.pixelSize: 13
                            Layout.preferredWidth: 64
                        }
                        Text {
                            text: modelData.sev === "WARNING" ? "WARN" : modelData.sev
                            color: modelData.sev === "INFO" ? Theme.source
                                 : modelData.sev === "WARNING" ? Theme.warn : Theme.fault
                            font.family: Theme.mono
                            font.pixelSize: 13
                            Layout.preferredWidth: 40
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData.event + " " + modelData.text
                            color: Theme.text
                            font.family: Theme.mono
                            font.pixelSize: 13
                            elide: Text.ElideRight
                        }
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Hint {
            icon: "chain"
            text: screen.phaseIndex === 0 ? "SHA-256 computed while reading"
                : screen.phaseIndex === 1 ? "Comparing the image on the target with the source hash"
                : "Writing the report and closing the log"
        }
        Item { Layout.fillWidth: true }
        HoldButton {
            kind: "danger"
            icon: "stop"
            text: "Hold to abort"
            active: st !== "FINALIZING"
            onHeld: screen.app.call("abort", {})
        }
    }
}
