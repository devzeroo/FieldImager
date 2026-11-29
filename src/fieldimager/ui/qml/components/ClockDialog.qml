import QtQuick
import QtQuick.Layouts
import "../theme"
import "Fmt.js" as Fmt

// Date, time and time zone (FR-024). Opened by tapping the clock in the top bar. The
// daemon checks the admin PIN (asked next, outside admin mode) and logs CLOCK_SET.
Rectangle {
    id: root
    objectName: "clockDialog"
    property var clockInfo: null
    property var zones: []
    property string zone: ""
    property string error: ""
    property bool admin: false
    readonly property string startDate: Fmt.ymdDevice(new Date(), clockInfo)
    property string startTime: ""
    signal apply(var args)
    signal cancel()
    color: Qt.rgba(0, 0, 0, 0.72)
    visible: false

    function open(names) {
        zones = names || []
        zone = clockInfo ? clockInfo.timezone || "UTC" : "UTC"
        startTime = Fmt.hhmmDevice(new Date(), clockInfo)
        dateField.text = startDate
        timeField.text = startTime
        filter.text = ""
        error = ""
        visible = true
        Qt.callLater(function () {
            zoneList.positionViewAtIndex(Math.max(0, zones.indexOf(zone)), ListView.Center)
        })
    }
    // Only what changed is sent: a time zone change alone keeps network time (FR-024).
    function args() {
        var a = {}
        if (dateField.text !== startDate || timeField.text !== startTime) {
            a.date = dateField.text
            a.time = timeField.text
            a.timezone = zone
        }
        if (clockInfo && zone !== clockInfo.timezone) a.timezone = zone
        return a
    }

    MouseArea { anchors.fill: parent }   // modal

    Panel {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 40
        width: 820
        padH: 28
        padV: 22
        spacing: 14
        fill: Theme.surface
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Icon { name: "clock"; size: 22; color: Theme.action }
            Text {
                Layout.fillWidth: true
                text: "Date, time and time zone"
                color: Theme.text
                font.family: Theme.sans
                font.pixelSize: 22
                font.weight: Font.DemiBold
            }
            Text {
                text: root.clockInfo ? (root.clockInfo.timezone || "") + " · "
                                       + (root.clockInfo.label || "") : ""
                color: Theme.muted
                font.family: Theme.sans
                font.pixelSize: 15
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            Field {
                id: dateField
                label: "Date (YYYY-MM-DD)"
                mono: true
                maxLength: 10
                Layout.preferredWidth: 230
            }
            Field {
                id: timeField
                label: "Time (HH:MM, 24 h)"
                mono: true
                maxLength: 5
                Layout.preferredWidth: 180
            }
            Field {
                id: filter
                label: "Time zone · " + root.zone
                placeholder: "Search, e.g. Sao_Paulo"
                Layout.fillWidth: true
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 200
            radius: 12
            color: Theme.bg
            border.color: Theme.line
            clip: true
            ListView {
                id: zoneList
                anchors.fill: parent
                anchors.margins: 6
                model: {
                    var q = filter.text.toLowerCase().replace(/ /g, "_")
                    return q === "" ? root.zones
                                    : root.zones.filter(function (z) { return z.toLowerCase().indexOf(q) >= 0 })
                }
                delegate: Rectangle {
                    required property string modelData
                    width: zoneList.width
                    height: 44
                    radius: 8
                    color: modelData === root.zone ? Theme.surface2 : "transparent"
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 14
                        text: modelData
                        color: modelData === root.zone ? Theme.text : Theme.muted
                        font.family: Theme.sans
                        font.pixelSize: 17
                    }
                    MouseArea { anchors.fill: parent; onClicked: root.zone = parent.modelData }
                }
            }
        }
        Text {
            Layout.fillWidth: true
            text: "The change is recorded in the audit log. Setting the time by hand turns off "
                  + "network time, so the clock only changes here."
            color: Theme.dim
            font.family: Theme.sans
            font.pixelSize: 14
            wrapMode: Text.WordWrap
        }
        Text {
            visible: root.error !== ""
            Layout.fillWidth: true
            text: root.error
            color: Theme.fault
            font.family: Theme.sans
            font.pixelSize: 15
            wrapMode: Text.WordWrap
        }
        RowLayout {
            Layout.fillWidth: true
            Btn { kind: "ghost"; text: "Cancel"; icon: "x"; onClicked: root.cancel() }
            Item { Layout.fillWidth: true }
            Btn {
                objectName: "clockApply"
                text: root.admin ? "Save" : "Continue with PIN"
                icon: root.admin ? "check" : "key"
                onClicked: {
                    var a = root.args()
                    if (Object.keys(a).length === 0) { root.error = "Nothing changed."; return }
                    root.apply(a)
                }
            }
        }
    }
}
