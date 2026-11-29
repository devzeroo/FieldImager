import re
from pathlib import Path

import pytest

from fieldimager.audit import events

SDD = Path(__file__).resolve().parents[2] / "docs" / "SDD.md"


@pytest.mark.req("FR-023")
def test_event_names_are_unique_and_upper_snake_case():
    names = [n for group in events.CATALOG.values() for n in group]
    assert len(names) == len(set(names))
    assert all(re.fullmatch(r"[A-Z][A-Z0-9_]*", n) for n in names)
    assert events.FIRST_EVENT in names
    assert events.LAST_EVENT in names
    assert set(names) >= events.DURABLE_EVENTS


@pytest.mark.req("FR-023")
def test_sdd_catalog_table_matches_events_module():
    """SDD 15.4 is generated from fieldimager.audit.events; they must not drift."""
    text = SDD.read_text(encoding="utf-8")
    section = text.split("### 15.4 Event catalog (v1.0)", 1)[1]
    table = "\n".join(
        line for line in section.split("\n\n", 2)[1].splitlines() if line.startswith("|")
    )
    assert table + "\n" == events.render_markdown_table(), (
        "SDD 15.4 is out of date; paste events.render_markdown_table() into it"
    )
