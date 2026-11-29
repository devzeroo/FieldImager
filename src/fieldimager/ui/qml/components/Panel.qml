import QtQuick
import QtQuick.Layouts
import "../theme"

// Surface card. Children go into a ColumnLayout with the panel's padding.
Rectangle {
    id: root
    default property alias content: column.data
    property real padH: 22
    property real padV: 18
    property alias spacing: column.spacing
    property color fill: Theme.panelBg
    property color outline: Theme.panelLine
    color: fill
    border.color: outline
    border.width: 1
    radius: Theme.radius
    implicitWidth: column.implicitWidth + 2 * padH
    implicitHeight: column.implicitHeight + 2 * padV
    ColumnLayout {
        id: column
        spacing: 0
        anchors.fill: parent
        anchors.leftMargin: root.padH
        anchors.rightMargin: root.padH
        anchors.topMargin: root.padV
        anchors.bottomMargin: root.padV
    }
}
