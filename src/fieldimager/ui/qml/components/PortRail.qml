import QtQuick
import QtQuick.Layouts
import "../theme"
import "Fmt.js" as Fmt

// Bottom rail: what is on each port, and the protection heartbeat (SDD 9.2).
Rectangle {
    id: root
    property var snap: ({})
    property string state: ""
    property real nowS: Date.now() / 1000
    readonly property var source: snap.source || null
    readonly property var target: snap.target || null
    readonly property var protection: snap.protection || null
    readonly property bool blocked: state === "UNTRUSTED" || state === "NOT_CALIBRATED"
                                    || state === "TOPOLOGY_MISMATCH"

    height: Theme.railH
    color: Theme.barBg
    Rectangle { width: parent.width; height: 1; color: Theme.panelLine }
    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.nowS = Date.now() / 1000 }

    function srcCard() {
        var s = source
        if (state === "ADMIN") {
            var cal = snap.admin && snap.admin.calibration
            var cap = cal && cal.captures && cal.captures.SOURCE
            if (cap)
                return { empty: true, l1: "Calibrated this session", l2: cap.id_path, text: "OK",
                         icon: "check", tone: "ok" }
            return { empty: true, l1: "Calibration", l2: "left port on the panel", text: "admin",
                     icon: "", tone: "mute" }
        }
        if (blocked)
            return { empty: true, l1: "Blocked", l2: "RO applied to all storage", text: "RO",
                     icon: "lock", tone: "mute" }
        if (!s)
            return { empty: true, l1: "Waiting for source", l2: "left port on the panel",
                     text: "empty", icon: "", tone: "mute" }
        var l1 = shortModel(s.info.model) + " · " + Fmt.bytes(s.info.size_bytes)
        if (s.status === "fault") {
            var f = snap.fault
            return { fault: true, l1: l1, l2: f ? f.message : "protection fault",
                     text: "VIOLATION", icon: "alert", tone: "fault" }
        }
        if (s.status === "protected")
            return { l1: l1, l2: s.info.node + " · " + s.info.serial, text: "READ-ONLY",
                     icon: "lock", tone: "ok" }
        return { l1: l1, l2: s.info.node + " · checking", text: "checking", icon: "", tone: "mute" }
    }

    function tgtCard() {
        var t = target
        if (state === "ADMIN") {
            var cal = snap.admin && snap.admin.calibration
            var cap = cal && cal.captures && cal.captures.TARGET
            if (cap)
                return { empty: true, l1: "Calibrated this session", l2: cap.id_path, text: "OK",
                         icon: "check", tone: "ok" }
            return { empty: true, l1: "Calibration", l2: "right port on the panel", text: "admin",
                     icon: "", tone: "mute" }
        }
        if (blocked)
            return { empty: true, l1: "Blocked", l2: "writing unavailable", text: "RO",
                     icon: "lock", tone: "mute" }
        if (!t)
            return { empty: true, l1: "Waiting for target", l2: "right port on the panel",
                     text: "empty", icon: "", tone: "mute" }
        var l1 = shortModel(t.info.model) + " · " + Fmt.bytes(t.info.size_bytes)
        var part = (t.info.partitions || [])[0] || {}
        var desc = Fmt.fsName(part.fs) + " · " + (part.label || "no label")
        if (t.status === "rejected")
            return { fault: true, l1: l1, l2: desc, text: "REJECTED · RO", icon: "lock",
                     tone: "fault" }
        if (t.status === "ejected")
            return { l1: l1, l2: t.note || "ejected · safe to remove", text: "EJECTED",
                     icon: "eject", tone: "mute" }
        if (t.status === "writing")
            return { l1: l1, l2: "writing · " + Fmt.bytes(t.written_bytes) + " written",
                     text: "WRITE ENABLED", icon: "unlock", tone: "tgt" }
        if (t.status === "authorized")
            return { l1: l1, l2: t.note || ((part.label || Fmt.fsName(part.fs)) + " · "
                                              + Fmt.bytes(t.free_bytes) + " free"),
                     text: "WRITE ENABLED", icon: "unlock", tone: "tgt" }
        if (t.status === "unmounted")
            return { l1: l1, l2: "unmounted", text: "RO", icon: "lock", tone: "mute" }
        return { l1: l1, l2: desc + " · checking", text: "checking", icon: "", tone: "mute" }
    }

    function shortModel(m) {
        return String(m || "USB device").replace("Portable SSD ", "")
    }

    readonly property var beat: {
        var p = protection
        var f = snap.fault
        if (state === "UNTRUSTED") return { kind: "bad", text: "State UNTRUSTED" }
        if (state === "ADMIN") return { kind: "off", text: "Admin mode" }
        if (f && !f.acknowledged || (p && p.status === "bad"))
            return { kind: "bad", text: "Protection violated\nat " + (f ? f.time : "") }
        if (state === "COMPLETED" || state === "EJECTED")
            return { kind: "ok", text: "Session closed\naudit chain intact" }
        if (!p || p.status !== "ok" || !p.last_check)
            return { kind: "off", text: "Monitoring active\nno media" }
        var age = Math.max(0, Math.round(nowS - p.last_check))
        return { kind: "ok", text: "Protection checked " + age + " s ago\naudit chain intact" }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 18
        PortCard {
            readonly property var c: root.srcCard()
            Layout.preferredWidth: (root.width - 32 - 36 - 190) / 2
            line1: c.l1; line2: c.l2; empty: !!c.empty; fault: !!c.fault
            pillText: c.text; pillIcon: c.icon; pillTone: c.tone
        }
        Row {
            Layout.preferredWidth: 190
            spacing: 10
            Rectangle {
                id: dot
                width: 10; height: 10; radius: 5
                anchors.verticalCenter: parent.verticalCenter
                color: root.beat.kind === "ok" ? Theme.ok : root.beat.kind === "bad" ? Theme.fault
                                                                                     : Theme.dim
                Rectangle {
                    id: ring
                    anchors.centerIn: parent
                    width: 10; height: width; radius: width / 2
                    color: "transparent"
                    border.color: Theme.ok
                    border.width: 2
                    visible: root.beat.kind === "ok"
                    SequentialAnimation on width {
                        running: root.beat.kind === "ok"
                        loops: Animation.Infinite
                        NumberAnimation { from: 10; to: 30; duration: 1400 }
                        PauseAnimation { duration: 600 }
                    }
                    opacity: 1 - (width - 10) / 20
                }
            }
            Text {
                width: 170
                anchors.verticalCenter: parent.verticalCenter
                text: root.beat.text
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 13
                lineHeight: 1.15
                wrapMode: Text.WordWrap
            }
        }
        PortCard {
            readonly property var c: root.tgtCard()
            target: true
            Layout.preferredWidth: (root.width - 32 - 36 - 190) / 2
            line1: c.l1; line2: c.l2; empty: !!c.empty; fault: !!c.fault
            pillText: c.text; pillIcon: c.icon; pillTone: c.tone
        }
    }
}
