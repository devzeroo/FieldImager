import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// BOOT: shown while the daemon verifies the software (SDD 8.2).
Screen {
    Item { Layout.fillHeight: true }
    Logo { size: 96; Layout.alignment: Qt.AlignHCenter }
    Text {
        Layout.alignment: Qt.AlignHCenter
        text: "Checking software integrity…"
        color: Theme.text
        font.family: Theme.sans
        font.pixelSize: 28
        font.weight: Font.DemiBold
    }
    Text {
        Layout.alignment: Qt.AlignHCenter
        text: "All storage stays read-only until the check passes."
        color: Theme.muted
        font.family: Theme.sans
        font.pixelSize: 18
    }
    Item { Layout.fillHeight: true }
}
