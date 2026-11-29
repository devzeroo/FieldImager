import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// S4 · Acquisition options (ACQUISITION_OPTIONS). FR-007, FR-008, FR-009, SDD 9.5.
Screen {
    id: screen
    spacing: 16
    readonly property var options: snap.options || { values: {}, errors: {}, operators: [] }
    readonly property var values: options.values || {}
    readonly property var operators: options.operators || []
    property bool tried: false
    property bool otherOperator: false
    property var pending: ({})

    // Fields are edited locally and sent in small batches; the daemon validates.
    function set(key, value) {
        var next = Object.assign({}, pending)
        next[key] = value
        pending = next
        sendTimer.restart()
    }
    function flush() {
        if (Object.keys(pending).length === 0) return
        app.call("set_options", pending)
        pending = {}
    }
    function err(key) {
        var e = options.errors || {}
        return (tried || key in touched) && e[key] ? e[key] : ""
    }
    property var touched: ({})
    function touch(key) { var t = Object.assign({}, touched); t[key] = true; touched = t }

    Timer { id: sendTimer; interval: 300; onTriggered: screen.flush() }

    onOpened: {
        var values = (screen.app.snap.options || {}).values || {}
        var operators = (screen.app.snap.options || {}).operators || []
        caseField.text = values.case || ""
        evidenceField.text = values.evidence || ""
        descriptionField.text = values.description || ""
        notesField.text = values.notes || ""
        var op = values.operator || ""
        if (op && operators.indexOf(op) < 0) { otherOperator = true; operatorField.text = op }
        if (!op && operators.length === 0) otherOperator = true
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 24

        ColumnLayout {
            Layout.preferredWidth: 560
            Layout.maximumWidth: 560
            Layout.alignment: Qt.AlignTop
            spacing: 12
            Cap { text: "Image format" }
            GridLayout {
                Layout.fillWidth: true
                columns: 2
                columnSpacing: 14
                FormatCard {
                    title: "RAW"
                    text: "Bit-for-bit copy (.dd), no compression. The fastest option."
                    selected: screen.values.format === "RAW"
                    onClicked: screen.app.call("set_options", { format: "RAW" })
                }
                FormatCard {
                    title: "E01"
                    text: "EnCase 6 with compression and case metadata. 2 GiB segments."
                    selected: screen.values.format === "E01"
                    onClicked: screen.app.call("set_options", { format: "E01" })
                }
            }
            Cap { text: "E01 compression"; Layout.topMargin: 6 }
            Segmented {
                active: screen.values.format === "E01"
                value: screen.values.compression || "fast"
                options: [{ value: "none", label: "None" }, { value: "fast", label: "Fast" },
                          { value: "best", label: "Best" }]
                onPicked: function (v) { screen.app.call("set_options", { compression: v }) }
            }
            Panel {
                Layout.fillWidth: true
                padV: 6
                padH: 18
                Toggle { first: true; text: "SHA-256"; hint: "always computed"; locked: true }
                Toggle {
                    text: "Additional MD5"
                    hint: "compatibility"
                    checked: screen.values.md5 === true
                    onToggled: function (on) { screen.app.call("set_options", { md5: on }) }
                }
                Toggle { text: "Verify image when done"; locked: true }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                Field {
                    id: caseField
                    label: "Case"
                    placeholder: "e.g. 2026-0412"
                    error: screen.err("case")
                    maxLength: 64
                    onEdited: function (t) { screen.touch("case"); screen.set("case", t) }
                }
                Field {
                    id: evidenceField
                    label: "Evidence"
                    placeholder: "e.g. EV-03"
                    error: screen.err("evidence")
                    maxLength: 64
                    onEdited: function (t) { screen.touch("evidence"); screen.set("evidence", t) }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: screen.err("operator") ? "Operator · " + screen.err("operator") : "Operator"
                    color: screen.err("operator") ? Theme.fault : Theme.muted
                    font.family: Theme.sans
                    font.pixelSize: 14
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    Repeater {
                        model: screen.operators
                        Chip {
                            required property string modelData
                            text: modelData
                            selected: !screen.otherOperator && screen.values.operator === modelData
                            onClicked: {
                                screen.otherOperator = false
                                screen.app.call("set_options", { operator: modelData })
                            }
                        }
                    }
                    Chip {
                        text: "Other"
                        icon: "plus"
                        selected: screen.otherOperator
                        onClicked: {
                            screen.otherOperator = true
                            screen.set("operator", operatorField.text)
                            operatorField.focusInput()
                        }
                    }
                }
                Field {
                    id: operatorField
                    visible: screen.otherOperator
                    label: "Operator name"
                    maxLength: 64
                    onEdited: function (t) { screen.touch("operator"); screen.set("operator", t) }
                }
            }
            Field {
                id: descriptionField
                label: "Description"
                placeholder: "What the media is and where it came from"
                error: screen.err("description")
                maxLength: 256
                onEdited: function (t) { screen.set("description", t) }
            }
            Field {
                id: notesField
                visible: !screen.otherOperator
                label: "Notes"
                placeholder: "Optional"
                error: screen.err("notes")
                maxLength: 1024
                onEdited: function (t) { screen.set("notes", t) }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: "File name (generated)"
                    color: Theme.muted
                    font.family: Theme.sans
                    font.pixelSize: 14
                }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: fname.implicitHeight + 20
                    radius: 10
                    color: Theme.bg
                    border.color: Theme.line
                    Text {
                        id: fname
                        anchors.fill: parent
                        anchors.margins: 10
                        anchors.leftMargin: 14
                        verticalAlignment: Text.AlignVCenter
                        text: screen.options.file || ""
                        color: Theme.text
                        font.family: Theme.mono
                        font.pixelSize: 15
                        wrapMode: Text.WrapAnywhere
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
            text: "Back"
            icon: "back"
            onClicked: screen.app.targetSeen = false
        }
        Item { Layout.fillWidth: true }
        Btn {
            text: "Review"
            icon: "arrow"
            iconRight: true
            onClicked: {
                screen.tried = true
                screen.flush()
                screen.app.call("review", {})
            }
        }
    }
}
