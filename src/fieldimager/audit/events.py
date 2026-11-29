"""Audit event catalog (SDD 15.4).

This module is the single source of truth for event names. The table in
SDD 15.4 is generated from ``render_markdown_table`` and a unit test fails if
the two drift apart. Emitting a name that is not listed here raises
``UnknownEventError``.
"""

from __future__ import annotations

from enum import IntEnum


class Severity(IntEnum):
    DEBUG = 10
    INFO = 20
    WARNING = 30
    ERROR = 40
    CRITICAL = 50


#: Event names by group, in the order of SDD 15.4.
CATALOG: dict[str, tuple[str, ...]] = {
    "System": (
        "APP_START",
        "DAEMON_START",
        "UI_CONNECTED",
        "UI_DISCONNECTED",
        "SHUTDOWN_REQUESTED",
    ),
    "Session": (
        "SESSION_OPENED",
        "SESSION_CLOSED",
        "SESSION_INTERRUPTED",
        "STATE_CHANGED",
    ),
    "Integrity": (
        "INTEGRITY_RESULT",
        "INTEGRITY_REVALIDATED",
        "INTEGRITY_FAILURE",
        "SEAL_VERIFIED",
        "SEAL_FAILURE",
        "DEV_MODE_ACTIVE",
    ),
    "Pre-check": (
        "PRECHECK_ITEM",
        "PRECHECK_RESULT",
        "CLOCK_CONFIRMED",
        "USB_TOPOLOGY_MISMATCH",
        "DESKTOP_MODE_ACTIVE",
    ),
    "Devices": (
        "DEVICE_ADDED",
        "DEVICE_REMOVED",
        "DEVNODE_CHANGED",
        "UNAUTHORIZED_PORT_DEVICE",
        "SOURCE_REMOVED",
        "PORT_LINK_USB2",
    ),
    "Protection": (
        "RO_APPLIED",
        "SOURCE_STATE_CHECK",
        "SOURCE_STATE_SUMMARY",
        "MOUNT_EVENT",
        "SOURCE_RW_DETECTED",
        "SOURCE_MOUNT_DETECTED",
        "SOURCE_IDENTITY_CHANGED",
        "SOURCE_HOLDER_DETECTED",
        "PROTECTION_FAULT",
        "FAULT_ACKNOWLEDGED",
    ),
    "TARGET": (
        "TARGET_DETECTED",
        "TARGET_LABEL_READ",
        "TARGET_REJECTED",
        "TARGET_FS_UNSUPPORTED",
        "TARGET_FS_DIRTY",
        "TARGET_REPAIR_STARTED",
        "TARGET_REPAIRED",
        "TARGET_REPAIR_FAILED",
        "TARGET_INSUFFICIENT_SPACE",
        "TARGET_RW_GRANTED",
        "TARGET_MOUNTED",
        "TARGET_EJECTED",
        "TARGET_REMOVED_UNSAFE",
    ),
    "Acquisition": (
        "ACQ_OPTIONS_SET",
        "ACQ_STARTED",
        "ACQ_CHECKPOINT",
        "READ_ERROR_RANGE",
        "WRITE_ERROR",
        "E01_TOOL_STARTED",
        "E01_TOOL_OUTPUT",
        "E01_TOOL_EXITED",
        "ACQ_FINISHED",
        "ACQ_ABORTED",
        "ACQ_ERROR",
    ),
    "Verification": (
        "VERIFY_STARTED",
        "VERIFY_RESULT",
    ),
    "Health": (
        "HEALTH_SAMPLE",
        "HEALTH_WARNING",
    ),
    "Admin": (
        "ADMIN_LOGIN",
        "ADMIN_LOGIN_FAILED",
        "ADMIN_LOGOUT",
        "PORTS_CALIBRATED",
        "CONFIG_CHANGED",
        "CLOCK_SET",
        "WIFI_RADIO",
        "WIFI_CONNECTED",
        "UPDATE_CHECKED",
        "UPDATE_STARTED",
    ),
    "Report": (
        "REPORT_GENERATED",
        "EXPORT_COPIED",
    ),
    "Simulation": ("SIM_ACTION",),
}

#: Every known event name mapped to its group.
EVENT_GROUP: dict[str, str] = {name: group for group, names in CATALOG.items() for name in names}

#: Events written with an immediate ``fsync`` whatever their severity
#: (SDD 15.2: state changes; plus the session boundaries, so that a power
#: loss never hides the start or the end of a session).
DURABLE_EVENTS = frozenset(
    {"STATE_CHANGED", "SESSION_OPENED", "SESSION_CLOSED", "SESSION_INTERRUPTED"}
)

#: First and last events of every session log.
FIRST_EVENT = "SESSION_OPENED"
LAST_EVENT = "SESSION_CLOSED"


def is_known(name: str) -> bool:
    return name in EVENT_GROUP


def render_markdown_table() -> str:
    """Render the catalog as the Markdown table of SDD 15.4."""
    lines = ["| Group | Events |", "|---|---|"]
    for group, names in CATALOG.items():
        lines.append(f"| {group} | {', '.join(f'`{n}`' for n in names)} |")
    return "\n".join(lines) + "\n"
