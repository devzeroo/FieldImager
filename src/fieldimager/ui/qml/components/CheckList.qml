import QtQuick
import QtQuick.Layouts

// A column of CheckRows from a list of check dictionaries (core.model.Check).
ColumnLayout {
    id: root
    property var checks: []
    property bool compact: false
    spacing: 0
    Layout.fillWidth: true
    Repeater {
        model: root.checks || []
        CheckRow {
            required property var modelData
            required property int index
            first: index === 0
            compact: root.compact
            status: modelData.status
            label: modelData.label
            value: modelData.value || ""
        }
    }
}
