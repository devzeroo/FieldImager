import hashlib
import json

import pytest

from fieldimager.audit import chain

pytestmark = pytest.mark.req("FR-023", "ADR-004")


def test_genesis_is_sha256_of_prefix_and_session(session_id):
    expected = hashlib.sha256(f"FieldImager/audit/v1/{session_id}".encode()).hexdigest()
    assert chain.genesis(session_id) == expected


def test_canonical_sorts_keys_without_spaces_and_keeps_unicode():
    text = chain.canonical({"b": 1, "a": {"z": "Operação", "y": [1, 2]}})
    assert text == '{"a":{"y":[1,2],"z":"Operação"},"b":1}'


def test_canonical_rejects_nan():
    with pytest.raises(ValueError):
        chain.canonical({"x": float("nan")})


def test_event_hash_ignores_hash_field_and_chains_prev():
    event = {"seq": 1, "event": "SESSION_OPENED", "prev": "00" * 32}
    expected = hashlib.sha256(
        ("00" * 32 + json.dumps(event, sort_keys=True, separators=(",", ":"))).encode()
    ).hexdigest()
    assert chain.event_hash("00" * 32, event) == expected
    assert chain.event_hash("00" * 32, {**event, "hash": "whatever"}) == expected
    assert chain.event_hash("11" * 32, event) != expected


def test_group_hex():
    assert chain.group_hex("c1d79f2c0a") == "c1d7 9f2c 0a"
