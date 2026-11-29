import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// X4 · Acquisition stopped (ABORTED, ACQUISITION_ERROR). FR-010A, SDD 8.3.
Screen {
    id: screen
    readonly property var r: snap.result || {}
    readonly property var log: r.log || {}
    readonly property bool aborted: st === "ABORTED"
    readonly property var target: snap.target
    readonly property bool targetGone: !target || target.status === "ejected"
    readonly property bool canEject: target && target.status !== "ejected"

    Hero {
        tone: screen.aborted ? "warn" : "fault"
        icon: screen.aborted ? "stop" : "alert"
        title: screen.aborted ? "Acquisition aborted" : "Acquisition failed"
        subtitle: screen.r.message || ""
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            Cap { text: "What happened" }
            KeyValue {
                keyWidth: 150
                rows: [
                    { k: "Stopped at", v: (screen.r.percent || 0).toFixed(1) + " % · "
                        + Fmt.bytes(screen.r.bytes) + " read" },
                    { k: "Event", v: screen.r.code || "", mono: true },
                    { k: "Partial files", v: (screen.r.partial_files || []).length
                        ? screen.r.partial_files.join("<br>") : "none", mono: true },
                    { k: "Log hash", v: screen.log.grouped || "", mono: true }
                ]
            }
            Item { Layout.fillHeight: true }
        }
        Panel {
            Layout.preferredWidth: 500
            Layout.fillHeight: true
            spacing: 14
            Cap { text: "What to do now" }
            Steps {
                items: [
                    "Do not use the partial image as evidence. It is marked .INCOMPLETE.",
                    screen.targetGone ? "The target is no longer mounted."
                                      : "Eject the target before you remove it.",
                    "Start a new session to try again."
                ]
            }
            Item { Layout.fillHeight: true }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Btn {
            kind: screen.targetGone ? "primary" : "ghost"
            text: "New session"
            icon: "plus"
            active: screen.targetGone
            onClicked: screen.app.call("new_session", {})
        }
        Item { Layout.fillWidth: true }
        Btn {
            visible: screen.canEject
            text: "Eject target"
            icon: "eject"
            onClicked: screen.app.call("eject_target", {})
        }
    }
}
