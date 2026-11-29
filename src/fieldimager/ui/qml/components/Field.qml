import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../theme"

// Labeled text field. Tapping it opens the on-screen keyboard on the device.
ColumnLayout {
    id: root
    property string label
    property alias text: input.text
    property string placeholder: ""
    property string error: ""
    property int maxLength: 64
    property bool mono: false
    signal edited(string text)
    function focusInput() { input.forceActiveFocus() }
    spacing: 6
    Layout.fillWidth: true

    Text {
        text: root.error !== "" ? root.label + " · " + root.error : root.label
        color: root.error !== "" ? Theme.fault : Theme.muted
        font.family: Theme.sans
        font.pixelSize: 14
        Layout.fillWidth: true
        elide: Text.ElideRight
    }
    TextField {
        id: input
        Layout.fillWidth: true
        Layout.preferredHeight: 56
        maximumLength: root.maxLength
        placeholderText: root.placeholder
        placeholderTextColor: Theme.dim
        color: Theme.text
        font.family: root.mono ? Theme.mono : Theme.sans
        font.pixelSize: 18
        leftPadding: 16
        rightPadding: 16
        selectByMouse: true
        inputMethodHints: Qt.ImhNoPredictiveText
        background: Rectangle {
            radius: 12
            color: Theme.bg
            border.width: input.activeFocus || root.error !== "" ? 2 : 1.5
            border.color: root.error !== "" ? Theme.fault : input.activeFocus ? Theme.action : Theme.line
        }
        onTextEdited: root.edited(text)
    }
}
