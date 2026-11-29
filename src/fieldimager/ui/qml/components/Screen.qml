import QtQuick
import QtQuick.Layouts

// Base for every screen: the main area between the top bar and the port rail.
Item {
    id: root
    property var app: null
    readonly property var snap: app ? app.snap : ({})
    readonly property string st: snap.state ? snap.state.state : ""
    default property alias content: column.data
    property alias spacing: column.spacing
    // Emitted once the screen has its app (and so the snapshot); use it instead of
    // Component.onCompleted to read initial values.
    signal opened()
    onAppChanged: if (app) Qt.callLater(root.opened)
    ColumnLayout {
        id: column
        anchors.fill: parent
        anchors.leftMargin: 32
        anchors.rightMargin: 32
        anchors.topMargin: 26
        anchors.bottomMargin: 22
        spacing: 20
    }
}
