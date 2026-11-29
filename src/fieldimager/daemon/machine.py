"""Session state machine (SDD 8.2).

The transition table is data. ``next_state`` is a pure function, so the
whole table can be tested without a daemon, devices or a clock. The Session
Controller decides *when* a trigger happens; this module only decides
*whether* it is allowed and where it leads.

Additions to the SDD 8.2 table, documented there in draft.6:

- ``SOURCE_REMOVED`` is also valid in ``READY_TO_ACQUIRE``;
- ``TARGET_REMOVED`` and ``EJECT`` from ``ACQUISITION_OPTIONS`` and
  ``READY_TO_ACQUIRE`` lead back to ``WAIT_TARGET``;
- ``TARGET_REMOVED`` in ``COMPLETED`` leads to ``EJECTED`` (recorded as an
  unsafe removal), so the operator is never stuck;
- ``SOURCE_REMOVED`` during ``ACQUIRING``/``VERIFYING`` is an acquisition error.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from fieldimager.core.errors import FieldImagerError
from fieldimager.core.states import State


class Trigger(StrEnum):
    INTEGRITY_OK = "INTEGRITY_OK"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    NOT_CALIBRATED = "NOT_CALIBRATED"
    PRECHECK_PASSED = "PRECHECK_PASSED"
    TOPOLOGY_FAILED = "TOPOLOGY_FAILED"
    SOURCE_INSERTED = "SOURCE_INSERTED"
    SOURCE_VALID = "SOURCE_VALID"
    SOURCE_INVALID = "SOURCE_INVALID"
    SOURCE_REMOVED = "SOURCE_REMOVED"
    TARGET_INSERTED = "TARGET_INSERTED"
    TARGET_APPROVED = "TARGET_APPROVED"
    TARGET_REJECTED = "TARGET_REJECTED"
    TARGET_REMOVED = "TARGET_REMOVED"
    REPAIR = "REPAIR"
    REVIEW = "REVIEW"
    BACK = "BACK"
    START = "START"
    READ_DONE = "READ_DONE"
    ABORT = "ABORT"
    ACQ_FAILED = "ACQ_FAILED"
    VERIFY_DONE = "VERIFY_DONE"
    FINALIZED = "FINALIZED"
    EJECT = "EJECT"
    NEW_SESSION = "NEW_SESSION"
    PROTECTION_VIOLATION = "PROTECTION_VIOLATION"
    FAULT_CLEARED = "FAULT_CLEARED"
    ADMIN_LOGIN = "ADMIN_LOGIN"
    ADMIN_EXIT = "ADMIN_EXIT"


S = State
T = Trigger

#: States in which a SOURCE is present but acquisition has not started.
SOURCE_PRESENT_BEFORE_ACQUISITION = frozenset(
    {
        S.VALIDATE_SOURCE,
        S.WAIT_TARGET,
        S.VALIDATE_TARGET,
        S.TARGET_REJECTED,
        S.ACQUISITION_OPTIONS,
        S.READY_TO_ACQUIRE,
    }
)
#: States in which a protection violation compromises the session.
ACQUISITION_STARTED = frozenset({S.ACQUIRING, S.VERIFYING, S.FINALIZING, S.COMPLETED})
#: States in which the session is over and a new one can start.
SESSION_OVER = frozenset({S.EJECTED, S.ABORTED, S.ACQUISITION_ERROR})
#: States the UI treats as faults (screen X1).
FAULT_STATES = frozenset({S.PROTECTION_FAULT, S.SESSION_COMPROMISED})


@dataclass(frozen=True)
class Transition:
    sources: frozenset[State]
    trigger: Trigger
    target: State


def _t(sources, trigger: Trigger, target: State) -> Transition:
    if isinstance(sources, State):
        sources = {sources}
    return Transition(frozenset(sources), trigger, target)


TRANSITIONS: tuple[Transition, ...] = (
    _t(S.BOOT, T.INTEGRITY_OK, S.PRECHECK),
    _t(S.BOOT, T.INTEGRITY_FAILED, S.UNTRUSTED),
    _t(S.BOOT, T.NOT_CALIBRATED, S.NOT_CALIBRATED),
    _t(S.PRECHECK, T.PRECHECK_PASSED, S.WAIT_SOURCE),
    _t(S.PRECHECK, T.TOPOLOGY_FAILED, S.TOPOLOGY_MISMATCH),
    _t(S.WAIT_SOURCE, T.SOURCE_INSERTED, S.VALIDATE_SOURCE),
    _t(S.VALIDATE_SOURCE, T.SOURCE_VALID, S.WAIT_TARGET),
    _t(S.VALIDATE_SOURCE, T.SOURCE_INVALID, S.PROTECTION_FAULT),
    _t(S.WAIT_TARGET, T.TARGET_INSERTED, S.VALIDATE_TARGET),
    _t(
        {
            S.VALIDATE_SOURCE,
            S.WAIT_TARGET,
            S.VALIDATE_TARGET,
            S.TARGET_REJECTED,
            S.ACQUISITION_OPTIONS,
            S.READY_TO_ACQUIRE,
        },
        T.SOURCE_REMOVED,
        S.WAIT_SOURCE,
    ),
    _t(S.VALIDATE_TARGET, T.TARGET_APPROVED, S.ACQUISITION_OPTIONS),
    _t(S.VALIDATE_TARGET, T.TARGET_REJECTED, S.TARGET_REJECTED),
    _t(S.TARGET_REJECTED, T.REPAIR, S.VALIDATE_TARGET),
    _t(
        {S.VALIDATE_TARGET, S.TARGET_REJECTED, S.ACQUISITION_OPTIONS, S.READY_TO_ACQUIRE},
        T.TARGET_REMOVED,
        S.WAIT_TARGET,
    ),
    _t({S.ACQUISITION_OPTIONS, S.READY_TO_ACQUIRE}, T.EJECT, S.WAIT_TARGET),
    _t(S.ACQUISITION_OPTIONS, T.REVIEW, S.READY_TO_ACQUIRE),
    _t(S.READY_TO_ACQUIRE, T.BACK, S.ACQUISITION_OPTIONS),
    _t(S.READY_TO_ACQUIRE, T.START, S.ACQUIRING),
    _t(S.ACQUIRING, T.READ_DONE, S.VERIFYING),
    _t({S.ACQUIRING, S.VERIFYING}, T.ABORT, S.ABORTED),
    _t({S.ACQUIRING, S.VERIFYING}, T.ACQ_FAILED, S.ACQUISITION_ERROR),
    _t({S.ACQUIRING, S.VERIFYING}, T.TARGET_REMOVED, S.ACQUISITION_ERROR),
    _t({S.ACQUIRING, S.VERIFYING}, T.SOURCE_REMOVED, S.ACQUISITION_ERROR),
    _t(S.VERIFYING, T.VERIFY_DONE, S.FINALIZING),
    _t(S.FINALIZING, T.FINALIZED, S.COMPLETED),
    _t(S.COMPLETED, T.EJECT, S.EJECTED),
    _t(S.COMPLETED, T.TARGET_REMOVED, S.EJECTED),
    _t(SESSION_OVER, T.NEW_SESSION, S.PRECHECK),
    _t(SOURCE_PRESENT_BEFORE_ACQUISITION, T.PROTECTION_VIOLATION, S.PROTECTION_FAULT),
    _t(ACQUISITION_STARTED, T.PROTECTION_VIOLATION, S.SESSION_COMPROMISED),
    _t(FAULT_STATES, T.FAULT_CLEARED, S.PRECHECK),
    _t({S.PRECHECK, S.WAIT_SOURCE, S.NOT_CALIBRATED, S.TOPOLOGY_MISMATCH}, T.ADMIN_LOGIN, S.ADMIN),
    _t(S.ADMIN, T.ADMIN_EXIT, S.PRECHECK),
)


def _index() -> dict[tuple[State, Trigger], State]:
    table: dict[tuple[State, Trigger], State] = {}
    for transition in TRANSITIONS:
        for source in transition.sources:
            key = (source, transition.trigger)
            if key in table and table[key] != transition.target:  # pragma: no cover
                raise AssertionError(f"ambiguous transition {key}")
            table[key] = transition.target
    return table


_TABLE = _index()


class InvalidTransition(FieldImagerError):
    def __init__(self, state: State, trigger: Trigger) -> None:
        super().__init__(f"{trigger} is not allowed in {state}")
        self.state = state
        self.trigger = trigger


def next_state(state: State, trigger: Trigger) -> State | None:
    """Where ``trigger`` leads from ``state``, or ``None`` if it is not allowed."""
    return _TABLE.get((state, trigger))


def allowed_triggers(state: State) -> frozenset[Trigger]:
    return frozenset(trigger for (source, trigger) in _TABLE if source == state)


class Machine:
    """Holds the current state. Not thread-safe; the daemon is single-threaded."""

    def __init__(self, state: State = State.BOOT) -> None:
        self._state = state

    @property
    def state(self) -> State:
        return self._state

    def can(self, trigger: Trigger) -> bool:
        return next_state(self._state, trigger) is not None

    def fire(self, trigger: Trigger) -> tuple[State, State]:
        """Apply ``trigger``. Returns ``(previous, new)`` or raises ``InvalidTransition``."""
        target = next_state(self._state, trigger)
        if target is None:
            raise InvalidTransition(self._state, trigger)
        previous, self._state = self._state, target
        return previous, target
