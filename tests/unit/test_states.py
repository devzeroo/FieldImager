import re
from pathlib import Path

from fieldimager.core.states import Port, State

SDD = Path(__file__).resolve().parents[2] / "docs" / "SDD.md"


def test_states_match_sdd_section_8_1():
    text = SDD.read_text(encoding="utf-8")
    section = text.split("### 8.1 States", 1)[1].split("### 8.2", 1)[0]
    documented = re.findall(r"^\| `([A-Z_]+)` \|", section, re.MULTILINE)
    assert documented == [s.value for s in State]


def test_ports():
    assert [p.value for p in Port] == ["SOURCE", "TARGET"]
