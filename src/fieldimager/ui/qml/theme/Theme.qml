pragma Singleton
import QtQuick

// Design tokens from docs/ui/mockups.html (SDD 9.1). Colors have a fixed meaning.
QtObject {
    readonly property color bg: "#0B1116"
    readonly property color surface: "#111A21"
    readonly property color surface2: "#17222B"
    readonly property color line: "#22303C"
    readonly property color text: "#E6EDF2"
    readonly property color muted: "#93A2AF"
    readonly property color dim: "#5E6D7A"

    readonly property color ok: "#3FD49A"
    readonly property color warn: "#F2B544"
    readonly property color fault: "#FF6B6B"
    readonly property color source: "#3CC8DD"
    readonly property color target: "#A88BFF"
    readonly property color action: "#4D8DFF"

    readonly property color okT: Qt.rgba(63/255, 212/255, 154/255, 0.12)
    readonly property color warnT: Qt.rgba(242/255, 181/255, 68/255, 0.12)
    readonly property color faultT: Qt.rgba(1, 107/255, 107/255, 0.13)
    readonly property color sourceT: Qt.rgba(60/255, 200/255, 221/255, 0.12)
    readonly property color targetT: Qt.rgba(168/255, 139/255, 1, 0.13)
    readonly property color actionT: Qt.rgba(77/255, 141/255, 1, 0.14)

    // Faulted screen (X1)
    readonly property color faultBg: "#1A0B0D"
    readonly property color faultBar: "#200D10"
    readonly property color faultPanel: "#230F13"
    readonly property color faultLine: "#45202A"

    // Set by Main while a protection fault is shown (X1): surfaces turn red.
    property bool faultMode: false
    readonly property color panelBg: faultMode ? faultPanel : surface
    readonly property color panelLine: faultMode ? faultLine : line
    readonly property color barBg: faultMode ? faultBar : surface
    readonly property color screenBg: faultMode ? faultBg : bg

    readonly property string sans: "IBM Plex Sans"
    readonly property string mono: "IBM Plex Mono"

    readonly property int topH: 64
    readonly property int railH: 88
    readonly property int radius: 16
    readonly property int body: 17

    function tone(kind) {
        switch (kind) {
        case "ok": return ok
        case "warn": return warn
        case "fault": case "fail": return fault
        case "src": case "source": return source
        case "tgt": case "target": return target
        case "action": return action
        default: return muted
        }
    }
    function toneT(kind) {
        switch (kind) {
        case "ok": return okT
        case "warn": return warnT
        case "fault": case "fail": return faultT
        case "src": case "source": return sourceT
        case "tgt": case "target": return targetT
        case "action": return actionT
        default: return surface2
        }
    }
}
