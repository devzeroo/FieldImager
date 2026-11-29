import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// A1 · Admin and port calibration (ADMIN). FR-001A, FR-001B, SR-016.
Screen {
    id: screen
    readonly property var admin: snap.admin || {}
    readonly property var cal: admin.calibration || null
    readonly property string step: cal ? cal.step : ""
    readonly property var captures: cal ? cal.captures || {} : {}
    readonly property bool capturing: step === "SOURCE" || step === "TARGET"
    readonly property bool isTarget: step === "TARGET"

    // Admin home: calibration, software update and Wi-Fi (FR-001A, FR-025, FR-026)
    readonly property var wifi: admin.wifi || null
    readonly property var update: admin.update || null
    property string chosenSsid: ""
    property string chosenSecurity: ""
    property string confirmTarget: ""
    property string homeError: ""
    // Shows a failed command under the title instead of a toast.
    readonly property var fail: (function () {
        var f = function (ok, data, error) { if (!ok) screen.homeError = error.message || "Failed" }
        f.quiet = true
        return f
    })()

    ColumnLayout {
        visible: screen.cal === null
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 16
        Hero {
            tone: "action"
            icon: "gear"
            title: "Administrator mode"
            subtitle: "Every action here is recorded in the audit log. Wi-Fi turns off when you exit."
        }
        Text {
            visible: screen.homeError !== ""
            Layout.fillWidth: true
            text: screen.homeError
            color: Theme.fault
            font.family: Theme.sans
            font.pixelSize: 16
            wrapMode: Text.WordWrap
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 20

            ColumnLayout {
                Layout.preferredWidth: 560
                Layout.maximumWidth: 560
                Layout.fillHeight: true
                spacing: 16
                Panel {
                    Layout.fillWidth: true
                    spacing: 10
                    Title { text: "Port calibration" }
                    Body {
                        text: "Records which physical USB port is SOURCE and which is TARGET. "
                              + "Needed after installation or when the hardware changes."
                    }
                    Btn {
                        text: "Start calibration"
                        icon: "usb"
                        onClicked: { screen.homeError = ""; screen.app.call("calibrate_begin", {}) }
                    }
                }
                Panel {
                    objectName: "updatePanel"
                    Layout.fillWidth: true
                    spacing: 10
                    Title { text: "Software update" }
                    Body {
                        text: screen.update
                              ? "Installed " + screen.update.current
                                + (screen.update.dev ? " · " + screen.update.branch + " @ "
                                                       + screen.update.local : "")
                              : "Connect to Wi-Fi, then check. The device restarts after an update; "
                                + "PIN and calibration are kept."
                    }
                    Body {
                        visible: !!screen.update && screen.update.error !== ""
                        text: screen.update ? screen.update.error : ""
                        color: Theme.fault
                    }
                    Body {
                        visible: !!screen.update && !screen.update.error && !screen.update.running
                                 && screen.update.available.length === 0
                        text: "Up to date."
                        color: Theme.ok
                    }
                    Repeater {
                        model: screen.update && !screen.update.running ? screen.update.available : []
                        Btn {
                            required property string modelData
                            kind: screen.confirmTarget === modelData ? "danger" : "ghost"
                            icon: "download"
                            text: screen.confirmTarget === modelData
                                  ? "Tap again to install and restart"
                                  : modelData === "dev"
                                    ? "Update to the latest " + screen.update.branch + " ("
                                      + screen.update.remote + ")"
                                    : "Install " + modelData
                            onClicked: {
                                if (screen.confirmTarget !== modelData) {
                                    screen.confirmTarget = modelData
                                    return
                                }
                                screen.confirmTarget = ""
                                screen.app.call("update_start", { target: modelData }, screen.fail)
                            }
                        }
                    }
                    Body {
                        visible: !!screen.update && !!screen.update.running
                        text: "Updating to " + (screen.update ? screen.update.target || "" : "")
                              + "… The device restarts when it finishes. Do not unplug it."
                        color: Theme.warn
                    }
                    Text {
                        visible: !!screen.update && (screen.update.lines || []).length > 0
                        Layout.fillWidth: true
                        text: screen.update ? (screen.update.lines || []).join("\n") : ""
                        color: Theme.muted
                        font.family: Theme.mono
                        font.pixelSize: 13
                        elide: Text.ElideRight
                    }
                    Btn {
                        visible: !(screen.update && screen.update.running)
                        kind: "ghost"
                        text: "Check for updates"
                        icon: "download"
                        onClicked: {
                            screen.homeError = ""
                            screen.confirmTarget = ""
                            screen.app.call("update_check", {}, screen.fail)
                        }
                    }
                }
                Item { Layout.fillHeight: true }
            }

            Panel {
                objectName: "wifiPanel"
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 10
                RowLayout {
                    Layout.fillWidth: true
                    Title { text: "Wi-Fi"; Layout.fillWidth: true }
                    Pill {
                        text: !screen.wifi || !screen.wifi.radio ? "off"
                              : screen.wifi.ssid ? "connected" : "on"
                        tone: screen.wifi && screen.wifi.ssid ? "ok" : "mute"
                    }
                }
                Body {
                    text: !screen.wifi || !screen.wifi.radio
                          ? "Off. Only for updates in admin mode; it turns off again when you exit."
                          : screen.wifi.ssid ? screen.wifi.ssid + " · " + (screen.wifi.ip || "no address yet")
                          : "On, not connected. Pick a network."
                }
                // Every network is listed at full height; the whole screen scrolls instead
                // of this list, so no row is ever hidden.
                ListView {
                    id: nets
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 60
                    Layout.preferredHeight: contentHeight
                    interactive: false
                    clip: true
                    spacing: 4
                    model: screen.wifi ? screen.wifi.networks || [] : []
                    delegate: Rectangle {
                        required property var modelData
                        width: nets.width
                        height: 52
                        radius: 10
                        color: modelData.ssid === screen.chosenSsid ? Theme.surface2 : "transparent"
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            Icon { name: "wifi"; size: 18; color: Theme.muted }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.ssid + (modelData.in_use ? " · connected" : "")
                                color: Theme.text
                                font.family: Theme.sans
                                font.pixelSize: 17
                                elide: Text.ElideRight
                            }
                            Icon { visible: modelData.security !== ""; name: "lock"; size: 16; color: Theme.dim }
                            Text {
                                text: modelData.signal + "%"
                                color: Theme.dim
                                font.family: Theme.mono
                                font.pixelSize: 14
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                screen.chosenSsid = parent.modelData.ssid
                                screen.chosenSecurity = parent.modelData.security
                                password.text = ""
                            }
                        }
                    }
                }
                Field {
                    id: password
                    visible: screen.chosenSsid !== "" && screen.chosenSecurity !== ""
                    label: "Password for " + screen.chosenSsid
                    maxLength: 63
                }
                RowLayout {
                    Layout.fillWidth: true
                    Btn {
                        kind: "ghost"
                        text: screen.wifi && screen.wifi.radio ? "Scan" : "Turn on and scan"
                        icon: "wifi"
                        onClicked: {
                            screen.homeError = ""
                            screen.app.call("wifi_scan", {}, screen.fail)
                        }
                    }
                    Btn {
                        visible: !!screen.wifi && screen.wifi.radio
                        kind: "ghost"
                        text: "Turn off"
                        icon: "power"
                        onClicked: screen.app.call("wifi_off", {}, screen.fail)
                    }
                    Item { Layout.fillWidth: true }
                    Btn {
                        visible: screen.chosenSsid !== ""
                        text: "Connect"
                        icon: "arrow"
                        iconRight: true
                        onClicked: {
                            screen.homeError = ""
                            screen.app.call("wifi_connect", {
                                ssid: screen.chosenSsid,
                                password: password.text,
                                security: screen.chosenSecurity
                            }, function (ok, data, error) {
                                if (ok) { screen.chosenSsid = ""; password.text = "" }
                                else screen.homeError = error.message || "Not connected"
                            })
                        }
                    }
                }
            }
        }
    }

    component Title: Text {
        color: Theme.text
        font.family: Theme.sans
        font.pixelSize: 22
        font.weight: Font.DemiBold
    }
    component Body: Text {
        Layout.fillWidth: true
        color: Theme.muted
        font.family: Theme.sans
        font.pixelSize: 16
        wrapMode: Text.WordWrap
    }

    // Wizard
    RowLayout {
        visible: screen.cal !== null
        spacing: 10
        Pill {
            text: "1 · SOURCE"
            icon: screen.captures.SOURCE ? "check" : ""
            tone: screen.captures.SOURCE ? "ok" : screen.step === "SOURCE" ? "action" : "mute"
        }
        Pill {
            text: "2 · TARGET"
            icon: screen.captures.TARGET ? "check" : ""
            tone: screen.captures.TARGET ? "ok" : screen.step === "TARGET" ? "action" : "mute"
        }
        Pill {
            text: "3 · Save"
            icon: screen.step === "DONE" ? "check" : ""
            tone: screen.step === "DONE" ? "ok" : screen.step === "SAVE" ? "action" : "mute"
        }
    }

    RowLayout {
        visible: screen.cal !== null
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        ColumnLayout {
            Layout.preferredWidth: 560
            Layout.maximumWidth: 560
            Layout.fillHeight: true
            spacing: 16
            Hero {
                tone: screen.step === "DONE" ? "ok" : screen.isTarget ? "tgt" : screen.capturing ? "src"
                                                                                          : "action"
                icon: screen.step === "DONE" ? "check" : screen.capturing ? "usb" : "file"
                title: screen.step === "DONE" ? "Ports calibrated"
                     : screen.step === "SAVE" ? "Save the calibration"
                     : "Plug a USB stick into the " + screen.step + " port"
                subtitle: screen.step === "DONE" ? "PORTS_CALIBRATED recorded and a new device seal created."
                        : screen.step === "SAVE" ? "Both ports were captured. Remove the USB sticks."
                        : screen.isTarget
                          ? "Use the other blue USB 3 port, the one you marked for TARGET. Any stick works; it stays read-only."
                          : "Use the blue USB 3 port that will receive evidence. Any stick works; it stays read-only."
            }
            Panel {
                visible: screen.capturing
                Layout.fillWidth: true
                padH: 18
                PanelArt {
                    Layout.fillWidth: true
                    highlight: screen.isTarget ? "target" : "source"
                }
            }
            Text {
                visible: (screen.admin.error || "") !== ""
                Layout.fillWidth: true
                text: screen.admin.error || ""
                color: Theme.fault
                font.family: Theme.sans
                font.pixelSize: 17
                wrapMode: Text.WordWrap
            }
            Item { Layout.fillHeight: true }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 16
            Repeater {
                model: ["SOURCE", "TARGET"]
                Panel {
                    required property string modelData
                    readonly property var cap: screen.captures[modelData]
                    readonly property bool waiting: screen.step === modelData
                    Layout.fillWidth: true
                    spacing: 8
                    outline: waiting ? (modelData === "TARGET" ? Theme.target : Theme.source)
                                     : Theme.panelLine
                    border.width: waiting ? 2 : 1
                    Cap {
                        text: modelData + (cap ? " captured" : "")
                        icon: cap ? "check" : "clock"
                        color: modelData === "TARGET" ? Theme.target : Theme.source
                    }
                    KeyValue {
                        visible: !!cap
                        keyWidth: 120
                        rows: cap ? [
                            { k: "ID_PATH", v: cap.id_path, mono: true },
                            { k: "Controller", v: cap.controller, mono: true },
                            { k: "Link", v: cap.link }
                        ] : []
                    }
                    Text {
                        visible: !!cap && !!cap.warning
                        Layout.fillWidth: true
                        text: cap && cap.warning ? cap.warning : ""
                        color: Theme.warn
                        font.family: Theme.sans
                        font.pixelSize: 15
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        visible: !cap
                        Layout.fillWidth: true
                        text: waiting ? (modelData === "TARGET"
                                ? "Plug a second stick into the other blue USB 3 port, then tap Capture TARGET. It is not detected on its own."
                                : "Plug one stick into the SOURCE port, then tap Capture SOURCE. It is not detected on its own.")
                              : "Not captured yet."
                        color: Theme.muted
                        font.family: Theme.sans
                        font.pixelSize: 17
                        wrapMode: Text.WordWrap
                    }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Btn {
            kind: "ghost"
            text: screen.cal !== null && screen.step !== "DONE" ? "Cancel calibration" : "Exit admin"
            icon: screen.cal !== null && screen.step !== "DONE" ? "x" : "back"
            onClicked: screen.cal !== null && screen.step !== "DONE"
                       ? screen.app.call("calibrate_cancel", {})
                       : screen.app.call("admin_exit", {})
        }
        Item { Layout.fillWidth: true }
        Btn {
            visible: screen.cal === null
            kind: "ghost"
            text: "Shut down"
            icon: "power"
            onClicked: screen.app.call("shutdown", {}, function (ok, data) {
                if (ok && data.simulated) screen.app.toast("Simulation: the device would shut down now.")
            })
        }
        Btn {
            visible: screen.capturing
            text: "Capture " + screen.step
            icon: "arrow"
            iconRight: true
            onClicked: screen.app.call("calibrate_capture", {})
        }
        Btn {
            visible: screen.step === "SAVE"
            text: "Save calibration"
            icon: "check"
            onClicked: screen.app.call("calibrate_save", {})
        }
    }
}
