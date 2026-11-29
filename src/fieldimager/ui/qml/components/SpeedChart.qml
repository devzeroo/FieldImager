import QtQuick
import QtQuick.Layouts
import "../theme"

// Read speed over the last samples (one per second), in MB/s.
Canvas {
    id: root
    property var samples: []
    property real maxMBps: 100
    property real sampleEvery: 10   // seconds between samples (daemon HISTORY_EVERY_S)
    Layout.fillWidth: true
    implicitHeight: 120
    onSamplesChanged: requestPaint()
    onWidthChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var W = width - 46, H = height, top = 8, bot = 20
        var values = (samples || []).map(function (b) { return b / 1e6 })
        var peak = Math.max(maxMBps, Math.max.apply(null, values.concat([0])) * 1.1)
        function y(v) { return top + (H - top - bot) * (1 - v / peak) }
        ctx.font = "12px '" + Theme.mono + "'"
        ctx.lineWidth = 1
        var marks = [peak, peak / 2, 0]
        for (var i = 0; i < marks.length; i++) {
            ctx.strokeStyle = i === 2 ? "#2C3B48" : Theme.line
            ctx.beginPath(); ctx.moveTo(0, y(marks[i]) + 0.5); ctx.lineTo(W, y(marks[i]) + 0.5)
            ctx.stroke()
            ctx.fillStyle = Theme.dim
            ctx.fillText(Math.round(marks[i]), W + 8, y(marks[i]) + 4)
        }
        var span = Math.max(1, values.length - 1) * sampleEvery
        ctx.fillText("−" + (span >= 60 ? Math.round(span / 60) + " min" : span + " s"), 0, H - 4)
        ctx.textAlign = "right"
        ctx.fillText("now", W, H - 4)
        if (values.length < 2)
            return
        var dx = W / (values.length - 1)
        ctx.beginPath()
        ctx.moveTo(0, y(0))
        for (var j = 0; j < values.length; j++) ctx.lineTo(j * dx, y(values[j]))
        ctx.lineTo(W, y(0))
        ctx.closePath()
        ctx.fillStyle = Qt.rgba(77/255, 141/255, 1, 0.16)
        ctx.fill()
        ctx.beginPath()
        for (var k = 0; k < values.length; k++) {
            if (k === 0) ctx.moveTo(0, y(values[0])); else ctx.lineTo(k * dx, y(values[k]))
        }
        ctx.strokeStyle = Theme.action
        ctx.lineWidth = 2.5
        ctx.lineJoin = "round"
        ctx.stroke()
        ctx.beginPath()
        ctx.arc(W, y(values[values.length - 1]), 5, 0, 2 * Math.PI)
        ctx.fillStyle = Theme.action
        ctx.fill()
        ctx.lineWidth = 2
        ctx.strokeStyle = Theme.bg
        ctx.stroke()
    }
}
