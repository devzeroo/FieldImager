import QtQuick
import "../theme"
import "Fmt.js" as Fmt

// Hash in groups of four; the first sixteen characters are colored for copying by hand.
Flow {
    id: root
    property string hash
    property color accent: Theme.ok
    property int pixelSize: 19
    spacing: 12
    Repeater {
        model: Fmt.groups(root.hash)
        Text {
            required property string modelData
            required property int index
            text: modelData
            color: index < 4 ? root.accent : Theme.text
            font.family: Theme.mono
            font.pixelSize: root.pixelSize
            font.letterSpacing: 0.4
        }
    }
}
