"""Decisions shared by every backend: SOURCE checks, TARGET acceptance,
acquisition options and file names (SDD FR-002 to FR-009, 9.5, 13)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fieldimager.core.config import Config
from fieldimager.core.model import Check, CheckStatus, DeviceInfo, Partition, ProtectionState

OK, WARN, FAIL, WAIT = CheckStatus.OK, CheckStatus.WARN, CheckStatus.FAIL, CheckStatus.WAIT

FS_NAMES = {"exfat": "exFAT", "ext4": "ext4", "vfat": "FAT32", "ntfs": "NTFS", "btrfs": "Btrfs"}


def fs_name(fs: str) -> str:
    return FS_NAMES.get(fs, fs or "none")


# -- SOURCE ---------------------------------------------------------------------------


def source_checks(device: DeviceInfo, state: ProtectionState, identity_event: int) -> list[Check]:
    """The check list of screen S2 (FR-002, FR-004, SR-002)."""
    parts = len(state.parts_ro)
    return [
        Check("SRC_PORT", "Detected on SOURCE port", _s(state.on_source_port), "SOURCE"),
        Check("SRC_RO_DISK", "Kernel RO flag · disk", _s(state.ro), f"ro = {int(state.ro)}"),
        Check(
            "SRC_RO_PARTS",
            "Kernel RO flag · partitions",
            _s(all(state.parts_ro)),
            f"{sum(state.parts_ro)}/{parts}" if parts else "no partitions",
        ),
        Check("SRC_MOUNT", "Not mounted", _s(not state.mounted), "mountinfo ok"),
        Check(
            "SRC_HOLDERS", "No holders (dm, md, loop)", _s(state.holders == 0), str(state.holders)
        ),
        Check(
            "SRC_IDENTITY", "Identity recorded", _s(state.identity_ok), f"event #{identity_event}"
        ),
    ]


def _s(ok: bool) -> CheckStatus:
    return OK if ok else FAIL


# -- TARGET ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TargetDecision:
    ok: bool
    checks: tuple[Check, ...]
    fix: tuple[str, ...]
    events: tuple[tuple[str, dict[str, Any]], ...]
    partition: str = ""
    required_bytes: int = 0
    free_bytes: int = 0
    repairable: bool = False  # only the dirty flag stands in the way (FR-006E)


#: Shown when a device on a port reports a size of 0 (FR-001C, FR-005).
NO_MEDIUM = (
    "The device reports no capacity: an empty case, a card reader without a card, or a "
    "drive the case does not detect. Check the drive inside it and plug it in again."
)


DIRTY_FIX = "Check and repair it on another computer: it was not safely removed."


def required_bytes(source: DeviceInfo, config: Config) -> int:
    return source.size_bytes + config.target.min_free_margin_mib * (1 << 20)


def evaluate_target(
    target: DeviceInfo,
    source: DeviceInfo,
    free_bytes: int,
    config: Config,
) -> TargetDecision:
    """FR-005, FR-006, FR-006B, FR-006C, SR-004A, SR-006.

    The label is compared byte for byte; exactly one partition (or a whole
    file system without partitions) may carry it.
    """
    label = config.target.authorized_label
    allowed = config.target.allowed_filesystems
    need = required_bytes(source, config)
    checks: list[Check] = [Check("TGT_PORT", "Detected on TARGET port", OK, "TARGET")]
    fix: list[str] = []
    events: list[tuple[str, dict[str, Any]]] = []

    if target.size_bytes == 0:
        checks.append(Check("TGT_MEDIUM", "Drive readable", FAIL, "0 bytes · no drive"))
        return TargetDecision(
            ok=False,
            checks=tuple(checks),
            fix=(NO_MEDIUM, "It stays read-only. Remove it and plug in a working drive."),
            events=(("TARGET_REJECTED", {"reason": "no_medium"}),),
            required_bytes=need,
        )

    if target.serial and source.serial:
        distinct = target.serial != source.serial
    else:
        distinct = target.identity() != source.identity()
    checks.append(
        Check(
            "TGT_DISTINCT",
            "Different device from source",
            _s(distinct),
            "serial ≠" if distinct else "same device",
        )
    )
    if not distinct:
        fix.append("Use a different device: the source cannot also be the target.")
        events.append(("TARGET_REJECTED", {"reason": "same_as_source"}))

    volumes = list(target.partitions) or ([_whole(target)] if target.fs else [])
    labeled = [v for v in volumes if v.label == label]
    found = ", ".join(v.label for v in volumes if v.label) or "no label"
    events.append(("TARGET_LABEL_READ", {"labels": [v.label for v in volumes]}))
    if len(labeled) == 1:
        checks.append(Check("TGT_LABEL", "Authorization label", OK, label))
    elif not labeled:
        checks.append(Check("TGT_LABEL", "Authorization label", FAIL, f"found: {found}"))
        fix.append(f"On another computer, format it as exFAT or ext4 with the label {label}.")
        events.append(("TARGET_REJECTED", {"reason": "label", "found": found}))
    else:
        checks.append(
            Check("TGT_LABEL", "Authorization label", FAIL, f"{len(labeled)} partitions labeled")
        )
        fix.append(f"Leave exactly one partition labeled {label}.")
        events.append(("TARGET_REJECTED", {"reason": "label_ambiguous", "count": len(labeled)}))

    volume = labeled[0] if len(labeled) == 1 else (volumes[0] if volumes else None)
    fs = volume.fs if volume else ""
    if fs in allowed:
        checks.append(Check("TGT_FS", "File system", OK, fs_name(fs)))
    else:
        checks.append(Check("TGT_FS", "File system", FAIL, f"{fs_name(fs)} not supported"))
        if labeled:  # otherwise the label instruction already names exFAT and ext4
            fix.append("Reformat it as exFAT or ext4.")
        events.append(("TARGET_FS_UNSUPPORTED", {"fs": fs}))
    if volume is not None and volume.dirty:
        checks.append(Check("TGT_CLEAN", "File system clean", FAIL, "not cleanly unmounted"))
        fix.append(DIRTY_FIX)
        events.append(("TARGET_FS_DIRTY", {"partition": volume.name, "fs": fs}))

    usable = len(labeled) == 1 and fs in allowed and not (volume is not None and volume.dirty)
    if not usable:  # the volume is not mounted to measure it: 0 B would be misleading
        checks.append(Check("TGT_SPACE", "Free space", WAIT, "not checked"))
    elif free_bytes >= need:
        checks.append(Check("TGT_SPACE", "Free space", OK, f"{human(free_bytes)} free"))
    else:
        checks.append(
            Check("TGT_SPACE", "Free space", FAIL, f"{human(free_bytes)} < {human(need)}")
        )
        fix.insert(0, f"Use media with at least {human(need)} free.")
        events.append(("TARGET_INSUFFICIENT_SPACE", {"required": need, "available": free_bytes}))

    ok = all(c.status is OK for c in checks)
    repairable = (
        not ok
        and volume is not None
        and volume.dirty
        and len(labeled) == 1
        and all(c.status is OK for c in checks if c.id not in ("TGT_CLEAN", "TGT_SPACE"))
    )
    if repairable:
        fix[fix.index(DIRTY_FIX)] = (
            "It was not safely removed. Tap Repair file system to check it here, "
            "or repair it on another computer."
        )
    if not ok:
        fix.append("Remove this media and plug the prepared one into the TARGET port.")
    return TargetDecision(
        ok=ok,
        checks=tuple(checks),
        fix=tuple(dict.fromkeys(fix)),
        events=tuple(events),
        partition=volume.name if volume and ok else "",
        required_bytes=need,
        free_bytes=free_bytes,
        repairable=repairable,
    )


def _whole(device: DeviceInfo) -> Partition:
    name = device.node.rsplit("/", 1)[-1]
    return Partition(name, device.size_bytes, device.fs, device.label, device.dirty)


def human(n: int) -> str:
    """Decimal units, as printed on drives: 500.1 GB, 1.82 TB."""
    value = float(n)
    for unit in ("B", "kB", "MB", "GB", "TB", "PB"):
        if value < 1000 or unit == "PB":
            if unit == "B":
                return f"{int(value)} B"
            digits = 2 if value < 10 else 1
            return f"{value:.{digits}f} {unit}"
        value /= 1000
    return f"{n} B"  # pragma: no cover


# -- options --------------------------------------------------------------------------

FORMATS = ("RAW", "E01")
COMPRESSIONS = ("none", "fast", "best")
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")
LIMITS = {"case": 64, "evidence": 64, "operator": 64, "description": 256, "notes": 1024}


@dataclass
class Options:
    format: str = "E01"
    compression: str = "fast"
    md5: bool = True
    case: str = ""
    evidence: str = ""
    operator: str = ""
    description: str = ""
    notes: str = ""
    file_name: str = ""  # empty: generated
    errors: dict[str, str] = field(default_factory=dict)

    def values(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "compression": self.compression,
            "md5": self.md5,
            "case": self.case,
            "evidence": self.evidence,
            "operator": self.operator,
            "description": self.description,
            "notes": self.notes,
            "file_name": self.file_name,
        }


def sanitize(text: str) -> str:
    return _UNSAFE.sub("_", text.strip())


def generated_name(case: str, evidence: str, when: datetime) -> str:
    """``<case>_<evidence>_<YYYYMMDD-HHMMSS>`` with unsafe characters as ``_`` (SDD 9.5)."""
    parts = [sanitize(case) or "case", sanitize(evidence) or "evidence", f"{when:%Y%m%d-%H%M%S}"]
    return "_".join(parts)


def apply_options(current: Options, args: dict[str, Any]) -> Options:
    """Merge ``args`` into a copy of ``current`` and validate it. Unknown keys are errors."""
    values = current.values()
    errors: dict[str, str] = {}
    for key, value in args.items():
        if key not in values:
            errors[key] = "unknown field"
            continue
        values[key] = value

    if values["format"] not in FORMATS:
        errors["format"] = "Choose RAW or E01."
    if values["compression"] not in COMPRESSIONS:
        errors["compression"] = "Choose none, fast or best."
    if not isinstance(values["md5"], bool):
        errors["md5"] = "Must be on or off."
    for key, limit in LIMITS.items():
        text = values[key]
        if not isinstance(text, str):
            errors[key] = "Must be text."
            values[key] = ""
            continue
        text = text.strip()
        values[key] = text
        if len(text) > limit:
            errors[key] = f"At most {limit} characters."
        elif any(ord(c) < 32 for c in text if c not in "\n\t"):
            errors[key] = "Contains control characters."
    for key in ("case", "evidence", "operator"):
        if not values[key] and key not in errors:
            errors[key] = "Required."
    name = values["file_name"]
    if not isinstance(name, str):
        errors["file_name"] = "Must be text."
        values["file_name"] = ""
    elif name and (name != sanitize(name) or name.startswith(".") or len(name) > 100):
        errors["file_name"] = "Use only letters, digits, '.', '_' and '-' (at most 100)."

    return Options(**values, errors=errors)


def extension(image_format: str) -> str:
    return ".E01" if image_format == "E01" else ".dd"
