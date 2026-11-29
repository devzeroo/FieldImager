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

    // Admin home
    ColumnLayout {
        visible: screen.cal === null
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        Hero {
            tone: "action"
            icon: "gear"
            title: "Administrator mode"
            subtitle: "Every action here is recorded in the audit log."
        }
        Panel {
            Layout.fillWidth: true
            spacing: 10
            RowLayout {
                Layout.fillWidth: true
                spacing: 20
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        text: "Port calibration"
                        color: Theme.text
                        font.family: Theme.sans
                        font.pixelSize: 22
                        font.weight: Font.DemiBold
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Records which physical USB port is SOURCE and which is TARGET. "
                              + "Needed after installation or when the hardware changes."
                        color: Theme.muted
                        font.family: Theme.sans
                        font.pixelSize: 16
                        wrapMode: Text.WordWrap
                    }
                }
                Btn {
                    text: "Start calibration"
                    icon: "usb"
                    onClicked: screen.app.call("calibrate_begin", {})
                }
            }
        }
        Item { Layout.fillHeight: true }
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
