import QtQuick
import QtQuick.Layouts
import "../theme"

// Definition list. rows: [{k, v, mono, muted}] laid out in `pairs` key/value pairs per line.
GridLayout {
    id: root
    property var rows: []
    property int pairs: 1
    property real keyWidth: 150
    property int pixelSize: 16
    columns: pairs * 2
    columnSpacing: 16
    rowSpacing: 8
    Layout.fillWidth: true
    Repeater {
        model: root.rows.length * 2
        Text {
            required property int index
            readonly property var row: root.rows[Math.floor(index / 2)]
            readonly property bool isKey: index % 2 === 0
            Layout.preferredWidth: isKey ? root.keyWidth : -1
            Layout.fillWidth: !isKey
            Layout.alignment: Qt.AlignTop
            text: isKey ? row.k : row.v
            textFormat: isKey ? Text.PlainText : Text.StyledText
            color: isKey ? Theme.muted : Theme.text
            font.family: !isKey && row.mono ? Theme.mono : Theme.sans
            font.pixelSize: !isKey && row.mono ? root.pixelSize - 1 : root.pixelSize
            wrapMode: isKey ? Text.NoWrap : Text.Wrap
        }
    }
}
