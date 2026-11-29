import QtQuick
import QtQuick.Layouts
import "../theme"

// Row with a label and a switch. A locked switch is always on (SHA-256, verification).
Item {
    id: root
    property string text
    property string hint: ""
    property bool checked: false
    property bool locked: false
    property bool first: false
    signal toggled(bool checked)
    Layout.fillWidth: true
    implicitHeight: 56

    Rectangle { visible: !root.first; width: parent.width; height: 1; color: Theme.line }
    Text {
        anchors.verticalCenter: parent.verticalCenter
        text: root.text + (root.hint ? "  <font color='" + Theme.muted + "' size='2'>· "
                                       + root.hint + "</font>" : "")
        textFormat: Text.StyledText
        color: Theme.text
        font.family: Theme.sans
        font.pixelSize: 17
    }
    Rectangle {
        id: sw
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: 58
        height: 34
        radius: 17
        readonly property bool on: root.locked || root.checked
        color: on ? Theme.ok : Theme.dim
        opacity: root.locked ? 0.55 : 1
        Rectangle {
            width: 26; height: 26; radius: 13
            y: 4
            x: sw.on ? 28 : 4
            color: "white"
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
    MouseArea {
        anchors.fill: parent
        enabled: !root.locked
        onClicked: root.toggled(!root.checked)
    }
}
