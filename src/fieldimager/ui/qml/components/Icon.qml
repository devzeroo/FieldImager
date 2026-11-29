import QtQuick
import QtQuick.Shapes

// Line icons from docs/ui/mockups.html, drawn on a 24×24 grid (stroke 2, round caps).
Item {
    id: root
    property string name: "check"
    property color color: "white"
    property real size: 20
    property real stroke: 2
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size

    readonly property var paths: ({
        "check": "M5 12.5l4.5 4.5L19 7.5",
        "x": "M6 6l12 12M18 6L6 18",
        "alert": "M12 3.5l9.5 16.5h-19z M12 10v4.5M12 17.6v.1",
        "lock": "M7.5 10.5h9a2.5 2.5 0 0 1 2.5 2.5v5a2.5 2.5 0 0 1 -2.5 2.5h-9a2.5 2.5 0 0 1 -2.5 -2.5v-5a2.5 2.5 0 0 1 2.5 -2.5z M8 10.5V8a4 4 0 0 1 8 0v2.5",
        "unlock": "M7.5 10.5h9a2.5 2.5 0 0 1 2.5 2.5v5a2.5 2.5 0 0 1 -2.5 2.5h-9a2.5 2.5 0 0 1 -2.5 -2.5v-5a2.5 2.5 0 0 1 2.5 -2.5z M8 10.5V8a4 4 0 0 1 7.6 -1.7",
        "shield": "M12 3l8 3v5.5c0 4.6 -3.3 8.3 -8 9.5c-4.7 -1.2 -8 -4.9 -8 -9.5V6z M8.5 12l2.5 2.5 4.5 -5",
        "shieldx": "M12 3l8 3v5.5c0 4.6 -3.3 8.3 -8 9.5c-4.7 -1.2 -8 -4.9 -8 -9.5V6z M9.5 9.5l5 5M14.5 9.5l-5 5",
        "bolt": "M13 3L5 13.5h6L10 21l8 -10.5h-6z",
        "temp": "M14 14.8V5a2 2 0 1 0 -4 0v9.8a4 4 0 1 0 4 0z",
        "disk": "M6 6h12a2.5 2.5 0 0 1 2.5 2.5v7a2.5 2.5 0 0 1 -2.5 2.5h-12a2.5 2.5 0 0 1 -2.5 -2.5v-7a2.5 2.5 0 0 1 2.5 -2.5z M7 14.5h4M16.5 14.5h.1",
        "usb": "M12 21V5M12 5l-2.5 3M12 5l2.5 3M12 16l-4.5 -3V10.5M12 14l4.5 -3V9 M8.5 9.5a1 1 0 1 1 -2 0a1 1 0 1 1 2 0 M15.5 7h2v2h-2z",
        "arrow": "M5 12h14M13 6l6 6 -6 6",
        "back": "M19 12H5M11 6l-6 6 6 6",
        "clock": "M20.5 12a8.5 8.5 0 1 1 -17 0a8.5 8.5 0 1 1 17 0z M12 7.5V12l3 2",
        "file": "M6 3h8l4 4v14H6z M14 3v4h4",
        "eject": "M12 5l7 8H5z M5 18h14",
        "play": "M8 5l11 7 -11 7z",
        "stop": "M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1 -2 2h-8a2 2 0 0 1 -2 -2v-8a2 2 0 0 1 2 -2z",
        "chain": "M10 14a4 4 0 0 0 5.7 0l3 -3a4 4 0 0 0 -5.7 -5.7l-1 1 M14 10a4 4 0 0 0 -5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1 -1",
        "key": "M12 14a4 4 0 1 1 -8 0a4 4 0 1 1 8 0z M11 11l8 -8M16 6l2.5 2.5M14 8l2 2",
        "plus": "M12 5v14M5 12h14",
        "cpu": "M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1 -2 2h-8a2 2 0 0 1 -2 -2v-8a2 2 0 0 1 2 -2z M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3",
        "gear": "M15 12a3 3 0 1 1 -6 0a3 3 0 1 1 6 0z M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7 -1.7M16.8 7.2l1.7 -1.7",
        "power": "M12 3v8 M7 6.3a7.5 7.5 0 1 0 10 0",
        "wifi": "M2.5 9a14 14 0 0 1 19 0 M5.5 12.5a9.5 9.5 0 0 1 13 0 M8.5 16a5 5 0 0 1 7 0 M12 19.5v.1",
        "download": "M12 4v11M7.5 10.5L12 15l4.5 -4.5 M5 20h14",
        "sim": "M5 4h14v16H5z M9 8h6M9 12h6M9 16h3"
    })

    Shape {
        width: 24
        height: 24
        scale: root.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.stroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.paths[root.name] || "" }
        }
    }
}
