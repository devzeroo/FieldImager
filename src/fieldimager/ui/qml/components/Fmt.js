.pragma library

// Decimal units, as printed on drives (SDD 9.1 tabular numerals).
function bytes(n) {
    if (n === undefined || n === null) return "–"
    var units = ["B", "kB", "MB", "GB", "TB", "PB"]
    var v = Number(n), i = 0
    while (v >= 1000 && i < units.length - 1) { v /= 1000; i++ }
    if (i === 0) return Math.round(v) + " B"
    return v.toFixed(v < 10 ? 2 : 1) + " " + units[i]
}

function rate(bps) {
    return (Number(bps || 0) / 1e6).toFixed(1)
}

function clock(seconds) {
    var s = Math.max(0, Math.round(seconds || 0))
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60
    function two(x) { return (x < 10 ? "0" : "") + x }
    return h > 0 ? h + ":" + two(m) + ":" + two(r) : two(m) + ":" + two(r)
}

function duration(seconds) {
    var s = Math.max(0, Math.round(seconds || 0))
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
    if (h > 0) return h + " h " + (m < 10 ? "0" : "") + m + " min"
    if (m > 0) return m + " min"
    return s + " s"
}

function remaining(seconds) {
    var s = Math.max(0, Math.round(seconds || 0))
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60)
    if (h > 0) return "~" + h + " h " + (m < 10 ? "0" : "") + m
    if (m > 0) return "~" + m + " min"
    return "<1 min"
}

function groups(hex) {
    var out = []
    var text = String(hex || "")
    for (var i = 0; i < text.length; i += 4) out.push(text.substr(i, 4))
    return out
}

function thousands(n) {
    return Number(n || 0).toLocaleString(Qt.locale("en_US"), "f", 0)
}

function fsName(fs) {
    var names = { exfat: "exFAT", ext4: "ext4", vfat: "FAT32", ntfs: "NTFS", btrfs: "Btrfs" }
    return names[fs] || fs || "no file system"
}

// Wall time on the device: UTC now plus the daemon's offset and simulated skew (seconds),
// so the UI never depends on its own process time zone (FR-024).
function deviceTime(date, clock) {
    var shift = clock ? (clock.offset_s || 0) + (clock.skew_s || 0) : -date.getTimezoneOffset() * 60
    return new Date(date.getTime() + shift * 1000)
}
function hhmmDevice(date, clock) {
    function two(x) { return (x < 10 ? "0" : "") + x }
    var d = deviceTime(date, clock)
    return two(d.getUTCHours()) + ":" + two(d.getUTCMinutes())
}
function ymdDevice(date, clock) {
    function two(x) { return (x < 10 ? "0" : "") + x }
    var d = deviceTime(date, clock)
    return d.getUTCFullYear() + "-" + two(d.getUTCMonth() + 1) + "-" + two(d.getUTCDate())
}
function hhmm(date) {
    function two(x) { return (x < 10 ? "0" : "") + x }
    return two(date.getHours()) + ":" + two(date.getMinutes())
}
