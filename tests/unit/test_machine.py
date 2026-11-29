"""The whole SDD 8.2 table (SDD 21.1: state machine unit tests cover every row)."""

import itertools

import pytest

from fieldimager.core.states import State as S
from fieldimager.daemon.machine import (
    InvalidTransition,
    Machine,
    allowed_triggers,
    next_state,
)
from fieldimager.daemon.machine import (
    Trigger as T,
)

pytestmark = pytest.mark.req("ADR-007")

# (from, trigger, to): one line per row of SDD 8.2 plus the draft.6 additions.
EXPECTED = [
    (S.BOOT, T.INTEGRITY_OK, S.PRECHECK),
    (S.BOOT, T.INTEGRITY_FAILED, S.UNTRUSTED),
    (S.BOOT, T.NOT_CALIBRATED, S.NOT_CALIBRATED),
    (S.PRECHECK, T.PRECHECK_PASSED, S.WAIT_SOURCE),
    (S.PRECHECK, T.TOPOLOGY_FAILED, S.TOPOLOGY_MISMATCH),
    (S.WAIT_SOURCE, T.SOURCE_INSERTED, S.VALIDATE_SOURCE),
    (S.VALIDATE_SOURCE, T.SOURCE_VALID, S.WAIT_TARGET),
    (S.VALIDATE_SOURCE, T.SOURCE_INVALID, S.PROTECTION_FAULT),
    (S.WAIT_TARGET, T.TARGET_INSERTED, S.VALIDATE_TARGET),
    *[
        (s, T.SOURCE_REMOVED, S.WAIT_SOURCE)
        for s in (
            S.VALIDATE_SOURCE,
            S.WAIT_TARGET,
            S.VALIDATE_TARGET,
            S.TARGET_REJECTED,
            S.ACQUISITION_OPTIONS,
            S.READY_TO_ACQUIRE,
        )
    ],
    (S.VALIDATE_TARGET, T.TARGET_APPROVED, S.ACQUISITION_OPTIONS),
    (S.VALIDATE_TARGET, T.TARGET_REJECTED, S.TARGET_REJECTED),
    (S.TARGET_REJECTED, T.REPAIR, S.VALIDATE_TARGET),
    *[
        (s, T.TARGET_REMOVED, S.WAIT_TARGET)
        for s in (S.VALIDATE_TARGET, S.TARGET_REJECTED, S.ACQUISITION_OPTIONS, S.READY_TO_ACQUIRE)
    ],
    (S.ACQUISITION_OPTIONS, T.EJECT, S.WAIT_TARGET),
    (S.READY_TO_ACQUIRE, T.EJECT, S.WAIT_TARGET),
    (S.ACQUISITION_OPTIONS, T.REVIEW, S.READY_TO_ACQUIRE),
    (S.READY_TO_ACQUIRE, T.BACK, S.ACQUISITION_OPTIONS),
    (S.READY_TO_ACQUIRE, T.START, S.ACQUIRING),
    (S.ACQUIRING, T.READ_DONE, S.VERIFYING),
    (S.ACQUIRING, T.ABORT, S.ABORTED),
    (S.VERIFYING, T.ABORT, S.ABORTED),
    *[
        (s, t, S.ACQUISITION_ERROR)
        for s in (S.ACQUIRING, S.VERIFYING)
        for t in (T.ACQ_FAILED, T.TARGET_REMOVED, T.SOURCE_REMOVED)
    ],
    (S.VERIFYING, T.VERIFY_DONE, S.FINALIZING),
    (S.FINALIZING, T.FINALIZED, S.COMPLETED),
    (S.COMPLETED, T.EJECT, S.EJECTED),
    (S.COMPLETED, T.TARGET_REMOVED, S.EJECTED),
    *[(s, T.NEW_SESSION, S.PRECHECK) for s in (S.EJECTED, S.ABORTED, S.ACQUISITION_ERROR)],
    *[
        (s, T.PROTECTION_VIOLATION, S.PROTECTION_FAULT)
        for s in (
            S.VALIDATE_SOURCE,
            S.WAIT_TARGET,
            S.VALIDATE_TARGET,
            S.TARGET_REJECTED,
            S.ACQUISITION_OPTIONS,
            S.READY_TO_ACQUIRE,
        )
    ],
    *[
        (s, T.PROTECTION_VIOLATION, S.SESSION_COMPROMISED)
        for s in (S.ACQUIRING, S.VERIFYING, S.FINALIZING, S.COMPLETED)
    ],
    (S.PROTECTION_FAULT, T.FAULT_CLEARED, S.PRECHECK),
    (S.SESSION_COMPROMISED, T.FAULT_CLEARED, S.PRECHECK),
    *[
        (s, T.ADMIN_LOGIN, S.ADMIN)
        for s in (S.PRECHECK, S.WAIT_SOURCE, S.NOT_CALIBRATED, S.TOPOLOGY_MISMATCH)
    ],
    (S.ADMIN, T.ADMIN_EXIT, S.PRECHECK),
]


@pytest.mark.parametrize(("source", "trigger", "target"), EXPECTED)
def test_every_listed_transition(source, trigger, target):
    assert next_state(source, trigger) == target


def test_nothing_else_is_allowed():
    allowed = {(s, t) for s, t, _ in EXPECTED}
    for state, trigger in itertools.product(S, T):
        if (state, trigger) not in allowed:
            assert next_state(state, trigger) is None, (state, trigger)


def test_untrusted_is_terminal():
    assert allowed_triggers(S.UNTRUSTED) == frozenset()


def test_no_violation_trigger_before_a_source_exists():
    for state in (S.BOOT, S.PRECHECK, S.WAIT_SOURCE, S.ADMIN):
        assert T.PROTECTION_VIOLATION not in allowed_triggers(state)


def test_acquisition_cannot_start_without_review():
    for state in S:
        if state is not S.READY_TO_ACQUIRE:
            assert next_state(state, T.START) is None


def test_every_state_is_reachable_from_boot():
    reached, frontier = {S.BOOT}, [S.BOOT]
    while frontier:
        state = frontier.pop()
        for trigger in allowed_triggers(state):
            target = next_state(state, trigger)
            if target not in reached:
                reached.add(target)
                frontier.append(target)
    assert reached == set(S)


def test_machine_fire_and_can():
    machine = Machine()
    assert machine.state is S.BOOT
    assert machine.can(T.INTEGRITY_OK)
    assert machine.fire(T.INTEGRITY_OK) == (S.BOOT, S.PRECHECK)
    with pytest.raises(InvalidTransition, match="START is not allowed in PRECHECK"):
        machine.fire(T.START)
    assert machine.state is S.PRECHECK
