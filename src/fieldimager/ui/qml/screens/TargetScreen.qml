import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// S3 · Target authorized or rejected (VALIDATE_TARGET, TARGET_REJECTED, first view of
// ACQUISITION_OPTIONS). FR-005, FR-006, FR-006A to C, SR-004A, SR-004B, SR-006.
Screen {
    id: screen
    readonly property var target: snap.target
    readonly property var source: snap.source
    readonly property bool rejected: st === "TARGET_REJECTED" || (target && target.status === "rejected")
    readonly property bool checking: st === "VALIDATE_TARGET" || !target || target.status === "validating"
    readonly property string label: snap.meta ? snap.meta.label : "TargetMedia"
    readonly property bool repairing: !!target && target.status === "repairing"
    property bool confirmRepair: false
    onTargetChanged: if (!target || !target.repairable) confirmRepair = false

    function sourceChecks() {
        var p = source ? source.protection : null
        if (!p) return []
        var parts = (p.parts_ro || []).every(function (x) { return x })
        function c(ok, label) { return { status: ok ? "ok" : "fail", label: label, value: "" } }
        return [
            c(p.on_source_port, "Still on SOURCE port"),
            c(p.ro && parts, "ro = 1 · disk and partitions"),
            c(!p.mounted, "Not mounted"),
            c(p.identity_ok, "Identity unchanged")
        ]
    }

    function targetChecks() {
        if (!target) return []
        var list = (target.checks || []).filter(function (c) {
            return screen.rejected || c.id !== "TGT_SPACE"
        })
        if (!screen.rejected && !screen.checking)
            list = list.concat([{ status: "ok", label: "Mounted for writing", value: target.mount_options }])
        return list
    }

    Hero {
        tone: screen.rejected ? "fault" : "tgt"
        icon: screen.rejected ? "x" : "unlock"
        title: screen.rejected ? "This target cannot receive the image"
             : screen.repairing ? "Repairing the file system…"
             : screen.checking ? "Checking the target…" : "Target authorized"
        subtitle: screen.rejected ? "The media stays <b><font color='" + Theme.text
                                    + "'>read-only</font></b>. Nothing was written to it."
                : screen.repairing ? "Only the <font color='" + Theme.text + "' face='" + Theme.mono
                                     + "'>" + screen.label + "</font> partition is opened, for the "
                                     + "checker. It can take a few minutes: do not unplug it."
                : screen.checking ? "Reading the label and the file system without writing."
                : "Writing enabled only on the <font color='" + Theme.text + "' face='"
                  + Theme.mono + "'>" + screen.label + "</font> partition. The source stays read-only."
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20

        Panel {
            visible: !screen.rejected
            Layout.preferredWidth: 440
            Layout.fillHeight: true
            Cap { text: "Source still protected"; icon: "lock"; color: Theme.source; Layout.bottomMargin: 6 }
            CheckList { checks: screen.sourceChecks() }
            Item { Layout.fillHeight: true }
        }

        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Cap {
                text: "Target · " + (screen.target ? screen.target.info.model + " " +
                                     Fmt.bytes(screen.target.info.size_bytes) : "")
                icon: "disk"
                color: Theme.target
                Layout.bottomMargin: 6
            }
            CheckList { checks: screen.targetChecks() }
            ColumnLayout {
                visible: !screen.rejected && !screen.checking
                Layout.fillWidth: true
                Layout.topMargin: 12
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: "Free space"
                        color: Theme.text
                        font.family: Theme.sans
                        font.pixelSize: 16
                    }
                    Text {
                        text: screen.target ? "required " + Fmt.bytes(screen.target.required_bytes)
                                              + " · free " + Fmt.bytes(screen.target.free_bytes) : ""
                        color: Theme.muted
                        font.family: Theme.mono
                        font.pixelSize: 14
                    }
                }
                ProgressBar {
                    implicitHeight: 14
                    running: false
                    fill: Theme.target
                    color: Theme.line
                    value: screen.target && screen.target.free_bytes
                           ? screen.target.required_bytes / screen.target.free_bytes : 0
                }
            }
            Item { Layout.fillHeight: true }
        }

        Panel {
            visible: screen.rejected
            Layout.preferredWidth: 480
            Layout.fillHeight: true
            fill: Theme.surface2
            spacing: 12
            Cap { text: "How to fix" }
            Steps {
                pixelSize: 17
                items: screen.target ? screen.target.fix : []
            }
            Btn {
                objectName: "repairButton"
                visible: !!screen.target && !!screen.target.repairable
                kind: screen.confirmRepair ? "danger" : "ghost"
                icon: "shield"
                text: screen.confirmRepair ? "Tap again to repair" : "Repair file system"
                onClicked: {
                    if (!screen.confirmRepair) {
                        screen.confirmRepair = true
                        return
                    }
                    screen.confirmRepair = false
                    screen.app.call("repair_target", {})
                }
            }
            Text {
                Layout.fillWidth: true
                text: "FieldImager never formats or labels media. Repair only fixes the file "
                      + "system of a TargetMedia volume that was not safely removed."
                wrapMode: Text.WordWrap
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 15
            }
            Item { Layout.fillHeight: true }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Hint {
            text: screen.rejected ? (screen.target && screen.target.repairable
                                     ? "Repair it here, or remove it and plug a prepared one."
                                     : "Remove this media and plug a prepared one.")
                                  : "To use another target, remove this one."
        }
        Item { Layout.fillWidth: true }
        Btn {
            text: "Continue to options"
            icon: "arrow"
            iconRight: true
            active: st === "ACQUISITION_OPTIONS" && !screen.rejected
            onClicked: screen.app.targetSeen = true
        }
    }
}
