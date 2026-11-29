import QtQuick
import QtQuick.VirtualKeyboard

// Embedded on-screen keyboard. Needs qml6-module-qtquick-virtualkeyboard on the device.
InputPanel {
    width: parent ? parent.width : 1280
    visible: active
}
