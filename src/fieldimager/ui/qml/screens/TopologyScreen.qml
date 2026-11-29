import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// X3 · Ports not calibrated or topology mismatch (NOT_CALIBRATED, TOPOLOGY_MISMATCH).
// FR-001A, FR-001B, CHK-008.
Screen {
    id: screen
    readonly property bool notCalibrated: st === "NOT_CALIBRATED"
    readonly property var ports: {
        var groups = (snap.checks && snap.checks.groups) || []
        for (var i = 0; i < groups.length; i++)
            if (groups[i].id === "ports") return groups[i].items
        return []
    }

    Hero {
        tone: screen.notCalibrated ? "warn" : "fault"
        icon: "usb"
        title: screen.notCalibrated ? "The ports are not calibrated" : "The USB ports changed"
        subtitle: screen.notCalibrated
                  ? "FieldImager does not know yet which physical port is SOURCE and which is TARGET."
                  : "The calibrated SOURCE and TARGET ports were not found. Acquisition is disabled."
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 20
        Panel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Cap { text: "Ports"; icon: "usb"; Layout.bottomMargin: 6 }
            CheckList {
                checks: screen.notCalibrated
                        ? [{ status: "fail", label: "Calibration", value: "missing" }]
                        : screen.ports
            }
            Item { Layout.fillHeight: true }
        }
        Panel {
            Layout.preferredWidth: 520
            Layout.fillHeight: true
            spacing: 14
            Cap { text: "How to fix" }
            Steps {
                items: screen.notCalibrated ? [
                    "An administrator signs in with the PIN.",
                    "Plug a USB stick into the SOURCE port, then into the TARGET port, when asked.",
                    "Save. The calibration creates a new device seal."
                ] : [
                    "Check that nothing was moved: hub, cable or the device itself.",
                    "Restart the device with no media plugged in.",
                    "If the ports really changed, an administrator calibrates them again."
                ]
            }
            Item { Layout.fillHeight: true }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 72
        Item { Layout.fillWidth: true }
        Btn {
            text: "Sign in as administrator"
            icon: "key"
            onClicked: screen.app.openPin()
        }
    }
}
