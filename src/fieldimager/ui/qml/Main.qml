import QtQuick
import QtQuick.Window
import "theme"
import "components"

// FieldImager touch UI (SDD 9). The daemon owns every state; this file only maps the
// daemon's snapshot to a screen and sends the operator's commands back (SDD 8.3 R-3).
Window {
    id: win
    width: 1280
    height: 800
    visible: true
    title: "FieldImager"
    color: Theme.screenBg

    // Preview and tests can replace the client with a stand-in that has the same API.
    property var client: daemon

    Item {
        id: app
        objectName: "app"
        width: 1280
        height: 800
        // 1280×800 logical pixels, scaled to the window (1.5 on the 1920×1200 panel).
        scale: Math.min(win.width / 1280, win.height / 800)
        transformOrigin: Item.TopLeft
        x: (win.width - width * scale) / 2
        y: (win.height - height * scale) / 2

        readonly property var snap: win.client ? win.client.snap : ({})
        readonly property bool connected: win.client ? win.client.connected : false
        readonly property string st: snap.state ? snap.state.state : ""
        readonly property bool sim: !!(snap.meta && snap.meta.sim)
        readonly property bool devBuild: !!(snap.integrity && snap.integrity.status === "DEV")

        // S3 is shown once per target before the options (UI-only view, no daemon state).
        property bool targetSeen: false
        readonly property string targetKey: snap.target && snap.state
            ? snap.state.session + "/" + snap.target.info.serial + "/" + snap.target.info.node : ""
        onTargetKeyChanged: targetSeen = false

        property var pending: ({})
        property alias pinOpen: pinPad.visible
        property alias drawerOpen: simDrawer.open
        property int lastStep: 1

        function call(cmd, args, done) {
            var id = win.client ? win.client.send(cmd, args || {}) : 0
            if (!id) {
                toast("Not connected to the FieldImager service.", "fault")
                return
            }
            if (done) pending[id] = done
        }
        function toast(text, tone) { toastBox.show(text, tone) }
        function openPin(purpose) {
            pinPad.purpose = purpose || "admin"
            pinPad.reset()
            pinPad.visible = true
        }
        // The clock can change while no session is in progress (FR-024).
        readonly property var clockStates: ["PRECHECK", "WAIT_SOURCE", "NOT_CALIBRATED",
                                            "TOPOLOGY_MISMATCH", "ADMIN", "EJECTED"]
        property var clockPending: ({})
        function openClock() {
            if (clockStates.indexOf(st) < 0) {
                toast("The clock can be changed when no acquisition is in progress.", "info")
                return
            }
            call("clock_zones", {}, function (ok, data) { if (ok) clockDialog.open(data.zones) })
        }
        function clockDone(ok, data, error) {
            if (ok) {
                clockDialog.visible = false
                pinPad.visible = false
                toast("Clock updated. The change is in the audit log.", "info")
            } else if (pinPad.visible) {
                pinPad.pin = ""
                var info = error.data || {}
                if (info.locked_s) pinPad.lockLeft = info.locked_s
                pinPad.error = error.code === "LOCKED_OUT" ? "" : error.code === "DENIED"
                               ? "Wrong PIN." : error.message
            } else {
                clockDialog.error = error.message || "The clock was not changed."
            }
        }

        Connections {
            target: win.client
            function onResult(id, ok, data, error) {
                var done = app.pending[id]
                delete app.pending[id]
                if (!ok && error && error.code !== "LOCKED_OUT" && !(done && done.quiet))
                    app.toast(error.message || "Command failed", "fault")
                if (done) done(ok, data, error)
            }
        }

        readonly property var alert: snap.alert || null
        onAlertChanged: if (alert) toast(alert.text, alert.level === "info" ? "info" : alert.level)

        function screenFor(state) {
            switch (state) {
            case "BOOT": return "BootScreen"
            case "PRECHECK": case "WAIT_SOURCE": return "PrecheckScreen"
            case "VALIDATE_SOURCE": case "WAIT_TARGET": return "SourceScreen"
            case "VALIDATE_TARGET": case "TARGET_REJECTED": return "TargetScreen"
            case "ACQUISITION_OPTIONS": return targetSeen ? "OptionsScreen" : "TargetScreen"
            case "READY_TO_ACQUIRE": return "ReviewScreen"
            case "ACQUIRING": case "VERIFYING": case "FINALIZING": return "AcquisitionScreen"
            case "COMPLETED": case "EJECTED": return "CompleteScreen"
            case "ABORTED": case "ACQUISITION_ERROR": return "StoppedScreen"
            case "PROTECTION_FAULT": case "SESSION_COMPROMISED": return "FaultScreen"
            case "UNTRUSTED": return "UntrustedScreen"
            case "NOT_CALIBRATED": case "TOPOLOGY_MISMATCH": return "TopologyScreen"
            case "ADMIN": return "AdminScreen"
            default: return "BootScreen"
            }
        }
        function stepFor(state) {
            switch (state) {
            case "VALIDATE_SOURCE": case "WAIT_TARGET": return 2
            case "VALIDATE_TARGET": case "TARGET_REJECTED": return 3
            case "ACQUISITION_OPTIONS": return targetSeen ? 4 : 3
            case "READY_TO_ACQUIRE": return 4
            case "ACQUIRING": case "VERIFYING": case "FINALIZING": return 5
            case "COMPLETED": case "EJECTED": case "ABORTED": case "ACQUISITION_ERROR": return 6
            case "SESSION_COMPROMISED": return 5
            case "PROTECTION_FAULT": return lastStep
            default: return 1
            }
        }
        readonly property int step: stepFor(st)
        onStepChanged: if (st !== "PROTECTION_FAULT" && st !== "SESSION_COMPROMISED") lastStep = step
        readonly property bool faulted: st === "PROTECTION_FAULT" || st === "SESSION_COMPROMISED"
        onFaultedChanged: Theme.faultMode = faulted
        Component.onCompleted: Theme.faultMode = faulted

        Rectangle { anchors.fill: parent; color: Theme.screenBg }

        TopBar {
            id: topBar
            width: parent.width
            step: app.step
            off: ["UNTRUSTED", "NOT_CALIBRATED", "TOPOLOGY_MISMATCH", "BOOT"].indexOf(app.st) >= 0
            adminTitle: app.st === "ADMIN" ? "Admin" + (app.snap.admin && app.snap.admin.calibration
                                                        ? " · Port calibration" : "") : ""
            untrusted: app.st === "UNTRUSTED"
            devBuild: app.devBuild && app.st !== "UNTRUSTED"
            health: app.snap.health || null
            clockInfo: app.snap.clock || null
            onClockClicked: app.openClock()
            onLogoHeld: if (app.st === "PRECHECK" || app.st === "WAIT_SOURCE" || app.st === "NOT_CALIBRATED"
                            || app.st === "TOPOLOGY_MISMATCH") app.openPin()
        }

        Loader {
            id: screenLoader
            objectName: "screen"
            x: 0
            y: Theme.topH + (devBand.visible ? devBand.height : 0)
            width: parent.width
            height: parent.height - y - Theme.railH
            source: app.connected ? "screens/" + app.screenFor(app.st) + ".qml" : ""
            onLoaded: item.app = app
        }

        DevBand {
            id: devBand
            // Simulation only: a development build is marked by the amber "Dev build" badge
            // in the top bar and by "DEV" in the report and log (SDD 16.5).
            visible: app.sim
            y: Theme.topH
            width: parent.width
            text: "SIMULATION · NOT FOR EVIDENCE · tap for controls"
            onClicked: if (app.sim) simDrawer.open = !simDrawer.open
        }

        PortRail {
            id: rail
            y: parent.height - height
            width: parent.width
            snap: app.snap
            state: app.st
        }

        Toast {
            id: toastBox
            y: parent.height - Theme.railH - height - 22
        }

        // Not connected: the daemon owns the state, so nothing can be shown without it.
        Rectangle {
            anchors.fill: parent
            visible: !app.connected
            color: Theme.bg
            Column {
                anchors.centerIn: parent
                spacing: 18
                Logo { size: 72; anchors.horizontalCenter: parent.horizontalCenter }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Connecting to the FieldImager service…"
                    color: Theme.text
                    font.family: Theme.sans
                    font.pixelSize: 26
                    font.weight: Font.DemiBold
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "All storage stays read-only while the service is not running."
                    color: Theme.muted
                    font.family: Theme.sans
                    font.pixelSize: 17
                }
            }
        }

        SimDrawer {
            id: simDrawer
            visible: app.sim
            y: Theme.topH + devBand.height
            height: parent.height - y - Theme.railH
            sim: app.snap.sim || null
            onCommand: function (name, args) { app.call(name, args) }
        }

        // On-screen keyboard (Qt Virtual Keyboard), loaded only when app.py enables it.
        Loader {
            id: keyboard
            active: win.client && typeof fieldimagerKeyboard !== "undefined" && fieldimagerKeyboard
            source: "components/Keyboard.qml"
            width: parent.width
            y: parent.height - (item ? item.height : 0)
            z: 10
        }

        ClockDialog {
            id: clockDialog
            anchors.fill: parent
            clockInfo: app.snap.clock || null
            admin: app.st === "ADMIN"
            onCancel: visible = false
            onApply: function (args) {
                if (app.st === "ADMIN") {
                    var done = function (ok, data, error) { app.clockDone(ok, data, error) }
                    done.quiet = true
                    app.call("set_clock", args, done)
                } else {
                    app.clockPending = args
                    app.openPin("clock")
                }
            }
        }

        PinPad {
            id: pinPad
            objectName: "pinPad"
            property string purpose: "admin"
            anchors.fill: parent
            visible: false
            lockedS: app.snap.admin ? app.snap.admin.locked_s || 0 : 0
            onCancel: visible = false
            onSubmit: function (pin) {
                if (purpose === "clock") {
                    var args = Object.assign({ pin: pin }, app.clockPending)
                    var after = function (ok, data, error) { app.clockDone(ok, data, error) }
                    after.quiet = true
                    app.call("set_clock", args, after)
                    return
                }
                var done = function (ok, data, error) {
                    if (ok) { pinPad.visible = false; return }
                    pinPad.pin = ""
                    var info = error.data || {}
                    if (info.locked_s) pinPad.lockLeft = info.locked_s
                    pinPad.error = error.code === "LOCKED_OUT" ? "" : "Wrong PIN."
                }
                done.quiet = true
                app.call("admin_login", { pin: pin }, done)
            }
        }
    }
}
