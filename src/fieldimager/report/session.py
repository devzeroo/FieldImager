"""Session report PDF built from ``session_metadata.json`` (SDD FR-011, 17.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fieldimager.report.pdf import Document

NOTICE = (
    "FieldImager is an experimental acquisition appliance. It is not a certified hardware "
    "write blocker and its output is not court-grade evidence on its own."
)
OUTCOMES = {
    "completed": "COMPLETED - image verified",
    "verify_mismatch": "VERIFICATION MISMATCH - the image does not match the read hash",
    "aborted": "ABORTED by the operator",
    "acquisition_error": "ACQUISITION ERROR",
    "protection_fault": "PROTECTION FAULT",
    "session_compromised": "SESSION COMPROMISED",
}


def human(n: Any) -> str:
    try:
        value = float(n)
    except (TypeError, ValueError):
        return "-"
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1000
    return str(n)  # pragma: no cover


def grouped(hexstr: str) -> str:
    return " ".join(hexstr[i : i + 4] for i in range(0, len(hexstr), 4))


def build(meta: dict[str, Any], log: dict[str, Any] | None) -> Document:
    build_mode = (meta.get("software") or {}).get("mode", "")
    dev = build_mode in ("DEV", "SIM")
    footer = "FieldImager session report"
    if dev:
        footer += f" - {build_mode} BUILD, do not use on real cases"
    doc = Document(f"FieldImager session {meta.get('session', '')}", footer)
    outcome = str(meta.get("outcome", ""))
    doc.lines.clear()
    doc.text("FieldImager - Session report", "bold", 17)
    doc.text(OUTCOMES.get(outcome, outcome.upper()), "bold", 12)
    if dev:
        doc.text(f"{build_mode} BUILD - do not use on real cases.", "bold", 10)

    opts = meta.get("options") or {}
    sw = meta.get("software") or {}
    host = meta.get("host") or {}
    doc.heading("Identification")
    for label, value in (
        ("Session", meta.get("session")),
        ("Case", opts.get("case")),
        ("Evidence", opts.get("evidence")),
        ("Operator", opts.get("operator")),
        ("Description", opts.get("description")),
        ("Notes", opts.get("notes")),
        ("Started", meta.get("started_at")),
        ("Finished", meta.get("finished_at")),
        ("Clock confirmed", meta.get("clock_confirmed_at") or "no"),
        ("Software", f"{sw.get('version', '')} ({sw.get('mode', '')}, {sw.get('backend', '')})"),
        ("Baseline", sw.get("integrity")),
        ("Manifest SHA-256", sw.get("manifest_sha256")),
        ("Seal SHA-256", sw.get("seal_sha256")),
        ("OS / kernel", f"{host.get('os', '')} / {host.get('kernel', '')}"),
        ("Device", host.get("model")),
    ):
        mono = label.endswith("SHA-256")
        doc.field(label, value if value not in (None, "") else "-", mono=mono)

    for role in ("source", "target"):
        dev_info = meta.get(role) or {}
        doc.heading(role.upper())
        if not dev_info:
            doc.text("Not present.")
            continue
        doc.field("Physical port", role.upper())
        doc.field("Port path", dev_info.get("id_path"), mono=True)
        doc.field("Model", dev_info.get("model"))
        doc.field("Serial", dev_info.get("serial") or "unknown")
        doc.field(
            "Capacity",
            f"{human(dev_info.get('size_bytes'))} ({dev_info.get('size_bytes')} bytes, "
            f"{dev_info.get('sectors')} sectors)",
        )
        doc.field(
            "Sectors",
            f"logical {dev_info.get('logical_sector')} B, "
            f"physical {dev_info.get('physical_sector')} B",
        )
        doc.field("Node", dev_info.get("node"))
        doc.field("Link", dev_info.get("link"))
        parts = dev_info.get("partitions") or []
        if parts:
            for part in parts:
                doc.field(
                    "Partition",
                    f"{part.get('name')}: {human(part.get('size_bytes'))} "
                    f"{part.get('fs') or 'no fs'} "
                    + (f"label {part['label']}" if part.get("label") else ""),
                )
        elif dev_info.get("fs"):
            doc.field("File system", f"{dev_info.get('fs')} label {dev_info.get('label')}")
    prot = meta.get("protection") or {}
    if prot:
        doc.field("RO throughout", "yes" if not prot.get("violations") else "NO")
        doc.field(
            "Protection checks", f"{prot.get('checks_ok', 0)}/{prot.get('checks_total', 0)} ok"
        )
        doc.field("Violations", prot.get("violations", 0))
    tgt = meta.get("target_state") or {}
    if tgt:
        doc.field("Target free before", human(tgt.get("free_bytes")))
        doc.field("Target folder", tgt.get("folder"))

    result = meta.get("result") or {}
    doc.heading("Acquisition")
    doc.field("Format", f"{opts.get('format', '')} compression {opts.get('compression', '')}")
    doc.field("File", result.get("file") or ", ".join(result.get("partial_files") or []) or "-")
    doc.field("Segments", result.get("segments", "-"))
    if result.get("command"):
        doc.field("E01 command", " ".join(result["command"]), mono=True)
    doc.field("Image size", human(result.get("image_bytes")))
    doc.field("Duration", f"{float(result.get('duration_s') or 0):.0f} s")
    doc.field("Average speed", f"{human(result.get('avg_rate_bps'))}/s")
    bad = result.get("bad_sectors", 0)
    doc.field("Unreadable sectors", bad)
    for lba, count in (result.get("bad_ranges") or [])[:200]:
        doc.field("  range", f"LBA {lba} + {count} (filled with zeros)")
    if bad:
        doc.text(
            "Unreadable sectors were filled with zeros. The hashes are of the delivered "
            "stream, zeros included."
        )
    doc.field("SHA-256 (read)", result.get("sha256"), mono=True)
    if result.get("md5"):
        doc.field("MD5 (read)", result.get("md5"), mono=True)
    if result.get("message"):
        doc.field("Message", result.get("message"))

    doc.heading("Verification")
    if result.get("verify_method"):
        doc.field("Method", result.get("verify_method"))
        doc.field("SHA-256 (verify)", result.get("verify_sha256"), mono=True)
        doc.field("Result", "VERIFIED" if result.get("verify_ok") else "MISMATCH")
    else:
        doc.text("Not performed.")

    health = meta.get("health") or {}
    doc.heading("Health")
    doc.field("Max temperature", f"{health.get('max_temp_c', '-')} °C")
    doc.field("Warnings", health.get("warnings", 0))

    doc.heading("Audit")
    if log:
        doc.field("Events", log.get("events"))
        doc.field("Final chain hash", grouped(str(log.get("final_hash", ""))), mono=True)
        doc.field("Log file SHA-256", log.get("file_sha256"), mono=True)
    doc.text(
        "Verify the log on any computer: fieldimager-verify-log audit_log.jsonl "
        "(or sha256sum -c audit_log.sha256)."
    )
    doc.heading("Notice")
    doc.text(NOTICE)
    return doc


def write_report(path: Path, meta: dict[str, Any], log: dict[str, Any] | None) -> None:
    data = build(meta, log).render()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
