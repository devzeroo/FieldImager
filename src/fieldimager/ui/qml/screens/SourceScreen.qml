import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"
import "../components/Fmt.js" as Fmt

// S2 · Source validated (VALIDATE_SOURCE, WAIT_TARGET). FR-001, FR-002, FR-004, SR-002.
Screen {
    id: screen
    readonly property var source: snap.source
    readonly property var info: source ? source.info : null
    readonly property bool checking: st === "VALIDATE_SOURCE" || !source || source.status !== "protected"

    function partitions() {
        if (!info || !info.partitions || info.partitions.length === 0)
            return "none (whole disk)"
        return info.partitions.map(function (p) {
            return p.name + " · " + Fmt.fsName(p.fs) + (p.label ? " · \"" + p.label + "\"" : "")
                + " · " + Fmt.bytes(p.size_bytes)
        }).join("<br>") + " <font color='" + Theme.muted + "'>(read without mounting)</font>"
    }

    Hero {
        tone: "src"
        icon: "lock"
        busy: false
        title: screen.checking ? "Checking the source…" : "Source protected"
        subtitle: screen.checking ? "Applying read-only and checking every partition."
            : "Read-only on the disk and on every partition. Now plug the <b><font color='"
              + Theme.target + "'>target</font></b> into the <b><font color='" + Theme.target
              + "'>TARGET</font></b> port."
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        Panel {
            Layout.preferredWidth: 600
            Layout.fillHeight: true
            spacing: 12
            Cap { text: "Device on the SOURCE port"; icon: "disk" }
            Text {
                text: screen.info ? screen.info.model : ""
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 24
                font.weight: Font.DemiBold
            }
            KeyValue {
                rows: screen.info ? [
                    { k: "Capacity", v: Fmt.bytes(screen.info.size_bytes) + " <font color='"
                        + Theme.muted + "'>· " + Fmt.thousands(screen.info.sectors) + " sectors × "
                        + screen.info.logical_sector + " B</font>" },
                    { k: "Serial number", v: screen.info.serial || "not reported", mono: true },
                    { k: "Connection", v: screen.info.transport + " · " + screen.info.link
                        + (screen.info.link.indexOf("USB 2") === 0
                           ? " <font color='" + Theme.muted + "'>· slower reads</font>" : "") },
                    { k: "Physical port", v: screen.info.id_path, mono: true },
                    { k: "Node (transient)", v: screen.info.node, mono: true },
                    { k: "Partitions", v: screen.partitions() }
                ] : []
            }
            Item { Layout.fillHeight: true }
        }
        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Cap { text: "Checks"; icon: "shield"; Layout.bottomMargin: 6 }
            CheckList { checks: screen.source ? screen.source.checks : [] }
            Item { Layout.fillHeight: true }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Hint { text: "To use another source, remove this one." }
        Item { Layout.fillWidth: true }
        Hint { visible: !screen.checking; text: "Waiting for the target…" }
    }
}
