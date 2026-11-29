import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// S7 · Acquisition complete (COMPLETED, EJECTED). FR-009, FR-009A, FR-011, FR-012, SDD 15.3.
Screen {
    id: screen
    spacing: 16
    readonly property var r: snap.result || {}
    readonly property var log: r.log || {}
    readonly property bool verified: r.outcome === "verified"
    readonly property bool ejected: st === "EJECTED" || (snap.target && snap.target.status === "ejected")
    readonly property bool canEject: st === "COMPLETED" && snap.target && snap.target.status !== "ejected"

    Hero {
        tone: screen.verified ? "ok" : "fault"
        icon: screen.verified ? "check" : "x"
        title: screen.verified ? "Image written and verified" : "Verification failed"
        subtitle: screen.verified
                  ? "The hash of the image on the target matches the hash computed while reading the source."
                  : "The image on the target does not match the source hash. Do not use it as evidence."
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 14
            Panel {
                Layout.fillWidth: true
                spacing: 6
                Cap { text: "SHA-256"; icon: "chain" }
                HashView { Layout.fillWidth: true; hash: screen.r.sha256 || "" }
                Cap { visible: !!screen.r.md5; text: "MD5"; Layout.topMargin: 10 }
                HashView { visible: !!screen.r.md5; Layout.fillWidth: true; hash: screen.r.md5 || "" }
            }
            Panel {
                Layout.fillWidth: true
                spacing: 6
                Cap {
                    text: "Final audit log hash · " + Fmt.thousands(screen.log.events) + " events"
                    icon: "file"
                    color: Theme.source
                }
                HashView { Layout.fillWidth: true; hash: screen.log.final_hash || ""; accent: Theme.source }
            }
        }

        Panel {
            Layout.preferredWidth: 430
            Layout.alignment: Qt.AlignTop
            spacing: 10
            Cap { text: "Summary" }
            KeyValue {
                keyWidth: 130
                rows: [
                    { k: "File", v: screen.r.file || "", mono: true },
                    { k: "Image", v: Fmt.bytes(screen.r.image_bytes)
                        + (screen.r.segments > 1 ? " in " + screen.r.segments + " segments" : "") },
                    { k: "Duration", v: Fmt.duration(screen.r.duration_s) + " · read at "
                        + Fmt.rate(screen.r.avg_rate_bps) + " MB/s" },
                    { k: "Unreadable", v: Fmt.thousands(screen.r.bad_sectors) + " sectors" },
                    { k: "Verification", v: "<font color='" + (screen.verified ? Theme.ok : Theme.fault)
                        + "'>" + (screen.r.verify_method || "") + (screen.verified ? " match" : " MISMATCH")
                        + "</font>" },
                    { k: "Source", v: "RO all session · " + (screen.r.violations || 0) + " violations" },
                    { k: "Folder", v: screen.r.folder || "", mono: true }
                ]
            }
            Text {
                visible: screen.r.simulated === true
                Layout.fillWidth: true
                Layout.topMargin: 6
                text: "Simulated acquisition: hashes are not of real media."
                color: Theme.warn
                font.family: Theme.sans
                font.pixelSize: 14
                wrapMode: Text.WordWrap
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Btn {
            kind: screen.ejected ? "primary" : "ghost"
            text: "New session"
            icon: "plus"
            active: st === "EJECTED"
            onClicked: screen.app.call("new_session", {})
        }
        Item { Layout.fillWidth: true }
        Hint {
            visible: screen.ejected
            icon: "check"
            color: Theme.ok
            text: "Target ejected. It is safe to remove."
        }
        Btn {
            visible: !screen.ejected
            text: "Eject target"
            icon: "eject"
            active: screen.canEject
            onClicked: screen.app.call("eject_target", {})
        }
    }
}
