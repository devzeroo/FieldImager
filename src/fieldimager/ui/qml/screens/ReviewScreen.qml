import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// S5 · Review and start (READY_TO_ACQUIRE). FR-016, SR-002, SDD 8.2.
Screen {
    id: screen
    readonly property var options: snap.options || { values: {} }
    readonly property var v: options.values || {}
    readonly property var source: snap.source
    readonly property var target: snap.target

    function formatText() {
        if (v.format === "RAW") return "RAW (.dd) · no compression"
        return "E01 · " + (v.compression === "none" ? "no" : v.compression) + " compression"
    }

    Hero {
        tone: "ok"
        icon: "check"
        title: "Ready to acquire"
        subtitle: "Check the summary. Reading starts when you hold the button."
    }

    GridLayout {
        Layout.fillWidth: true
        columns: 3
        columnSpacing: 0
        Panel {
            Layout.fillWidth: true
            Layout.preferredWidth: 500
            spacing: 6
            PTag {}
            Text {
                text: screen.source ? screen.source.info.model : ""
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 22
                font.weight: Font.DemiBold
                Layout.topMargin: 4
            }
            Text {
                text: screen.source ? Fmt.bytes(screen.source.info.size_bytes) + " · read-only" : ""
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 17
            }
        }
        Item {
            Layout.preferredWidth: 64
            Layout.preferredHeight: 64
            Icon { anchors.centerIn: parent; name: "arrow"; size: 34; color: Theme.muted }
        }
        Panel {
            Layout.fillWidth: true
            Layout.preferredWidth: 500
            spacing: 6
            PTag { target: true }
            Text {
                text: screen.target ? screen.target.info.model : ""
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 22
                font.weight: Font.DemiBold
                Layout.topMargin: 4
            }
            Text {
                readonly property var part: screen.target ? (screen.target.info.partitions || [])[0] || {} : {}
                text: screen.target ? Fmt.fsName(part.fs) + " · " + Fmt.bytes(screen.target.free_bytes)
                                      + " free" : ""
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 17
            }
        }
    }

    Panel {
        Layout.fillWidth: true
        KeyValue {
            pairs: 2
            rows: [
                { k: "Format", v: screen.formatText() },
                { k: "Case", v: screen.v.case + " · " + screen.v.evidence },
                { k: "Hashes", v: screen.v.md5 ? "SHA-256 + MD5" : "SHA-256" },
                { k: "Operator", v: screen.v.operator },
                { k: "Estimated time", v: "about " + Fmt.duration(screen.options.estimate_s) },
                { k: "File", v: screen.options.file, mono: true }
            ]
        }
    }

    Item { Layout.fillHeight: true }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Btn {
            kind: "ghost"
            text: "Back to edit"
            icon: "back"
            onClicked: screen.app.call("back", {})
        }
        Item { Layout.fillWidth: true }
        HoldButton {
            text: "Hold to start"
            icon: "play"
            onHeld: screen.app.call("start_acquisition", {})
        }
    }
}
