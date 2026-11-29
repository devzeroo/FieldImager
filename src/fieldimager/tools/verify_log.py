"""``fieldimager-verify-log``: check a session audit log (SDD 15.2, 15.3).

Runs on any machine with Python 3.11+, without FieldImager installed on it::

    PYTHONPATH=src python3 -m fieldimager.tools.verify_log audit_log.jsonl

Exit codes:

- 0: chain valid, session closed and end anchored (VERIFIED);
- 1: integrity error, the log was modified (INVALID);
- 2: usage error or unreadable file;
- 3: chain valid but the end is not anchored or the session was not closed,
     so removal of the last events cannot be ruled out (INCOMPLETE).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from fieldimager import __version__
from fieldimager.audit.chain import group_hex
from fieldimager.audit.log import anchor_path_for
from fieldimager.audit.verify import Report, verify_log

EXIT_VERIFIED = 0
EXIT_INVALID = 1
EXIT_USAGE = 2
EXIT_INCOMPLETE = 3

MAX_LISTED = 50


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fieldimager-verify-log",
        description="Verify the hash chain and anchor of a FieldImager audit log.",
    )
    parser.add_argument("log", type=Path, help="path to audit_log.jsonl")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--anchor",
        type=Path,
        help="anchor file (default: audit_log.sha256 next to the log, if present)",
    )
    group.add_argument("--no-anchor", action="store_true", help="do not read an anchor file")
    parser.add_argument(
        "--expect-final",
        metavar="HEX",
        help="final hash, or its first characters, as noted from the screen (spaces allowed)",
    )
    parser.add_argument("--json", action="store_true", help="print a JSON report")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    log: Path = args.log
    if not log.is_file():
        print(f"fieldimager-verify-log: {log}: no such file", file=sys.stderr)
        return EXIT_USAGE

    anchor: Path | None = args.anchor
    if anchor is None and not args.no_anchor:
        default = anchor_path_for(log)
        anchor = default if default.is_file() else None

    report = verify_log(log, anchor=anchor, expect_final=args.expect_final)
    code = exit_code(report)

    if args.json:
        payload = report.to_dict()
        payload["anchor"] = str(anchor) if anchor else None
        payload["result"] = _RESULT[code]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(render_text(report, anchor, code))
    return code


def exit_code(report: Report) -> int:
    if not report.valid:
        return EXIT_INVALID
    if not report.complete:
        return EXIT_INCOMPLETE
    return EXIT_VERIFIED


_RESULT = {EXIT_VERIFIED: "VERIFIED", EXIT_INVALID: "INVALID", EXIT_INCOMPLETE: "INCOMPLETE"}


def render_text(report: Report, anchor: Path | None, code: int) -> str:
    final = group_hex(report.final_hash) if report.final_hash else "-"
    if report.anchor_checked:
        anchor_text = f"matched ({anchor})"
    elif anchor is not None:
        anchor_text = f"NOT matched ({anchor})"
    else:
        anchor_text = "none"
    lines = [
        "FieldImager audit log verification",
        f"  File:         {report.path}",
        f"  File SHA-256: {report.file_sha256 or '-'}",
        f"  Session:      {report.session or '-'}",
        f"  Events:       {report.events}",
        f"  Final hash:   {final}",
        f"  Closed:       {'yes' if report.closed else 'no'}",
        f"  Anchor:       {anchor_text}",
    ]
    if report.prefix_checked:
        lines.append("  Noted hash:   matched")
    for title, problems in (("Errors", report.errors), ("Warnings", report.warnings)):
        if not problems:
            continue
        lines.append(f"{title} ({len(problems)}):")
        lines.extend(f"  - {p}" for p in problems[:MAX_LISTED])
        if len(problems) > MAX_LISTED:
            lines.append(f"  ... and {len(problems) - MAX_LISTED} more")
    lines.append(f"RESULT: {_RESULT[code]}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
