import QtQuick
import QtQuick.Layouts
import "../theme"

// Base for every screen: the main area between the top bar and the port rail.
// When the content is taller than that area (a long Wi-Fi list, update output, a
// smaller display), the screen scrolls with a finger drag; otherwise it stays fixed
// and items with Layout.fillHeight share the free space as before.
Item {
    id: root
    property var app: null
    readonly property var snap: app ? app.snap : ({})
    readonly property string st: snap.state ? snap.state.state : ""
    default property alias content: column.data
    property alias spacing: column.spacing
    readonly property bool scrollable: flick.interactive
    // Emitted once the screen has its app (and so the snapshot); use it instead of
    // Component.onCompleted to read initial values.
    signal opened()
    onAppChanged: if (app) Qt.callLater(root.opened)

    readonly property int padTop: 26
    readonly property int padBottom: 22
    // Content that overflows by less than this eats into the bottom padding instead
    // of making the screen scroll for a few pixels.
    readonly property int slack: 14
    readonly property bool fits: column.implicitHeight + padTop + padBottom <= height + slack

    Flickable {
        id: flick
        objectName: "screenFlick"
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: root.fits ? height : column.implicitHeight + root.padTop + root.padBottom
        interactive: !root.fits
        flickableDirection: Flickable.VerticalFlick
        boundsBehavior: Flickable.StopAtBounds
        onInteractiveChanged: if (!interactive) contentY = 0

        ColumnLayout {
            id: column
            x: 32
            y: root.padTop
            width: flick.width - 64
            height: Math.max(column.implicitHeight, flick.contentHeight - root.padTop - root.padBottom)
            spacing: 20
        }
    }

    // Scroll position, only when the screen scrolls.
    Rectangle {
        visible: flick.interactive
        anchors.right: parent.right
        anchors.rightMargin: 8
        y: flick.visibleArea.yPosition * root.height + 6
        width: 5
        height: Math.max(40, flick.visibleArea.heightRatio * root.height - 12)
        radius: 3
        color: Theme.muted
        opacity: flick.moving ? 0.9 : 0.45
    }
}
