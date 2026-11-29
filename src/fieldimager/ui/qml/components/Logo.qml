import QtQuick

// FieldImager mark: a filled SOURCE dot and a hollow TARGET ring.
Rectangle {
    property real size: 28
    width: size
    height: size
    radius: size * 0.25
    color: "#17222B"
    border.color: "#2A3A47"
    border.width: 1.5
    Rectangle {
        width: parent.size * 0.236; height: width; radius: width / 2
        x: parent.size * 0.34 - width / 2; y: parent.size / 2 - height / 2
        color: "#3CC8DD"
    }
    Rectangle {
        width: parent.size * 0.236; height: width; radius: width / 2
        x: parent.size * 0.66 - width / 2; y: parent.size / 2 - height / 2
        color: "transparent"; border.color: "#A88BFF"; border.width: 2
    }
    Rectangle {
        width: parent.size * 0.086; height: 1.6
        x: parent.size * 0.457; y: parent.size / 2 - 0.8
        color: "#93A2AF"
    }
}
