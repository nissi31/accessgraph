"""Device compliance state machine.

Modeled as an explicit transition table rather than a pile of
if/elif branches, so the valid state graph is visible at a glance and
new states or events can be added without touching evaluation logic
elsewhere. This mirrors how MDM-style enrollment lifecycles are
usually implemented in practice: ENROLL -> APPROVE -> periodic
compliance checks -> QUARANTINE/WIPE when something goes wrong.
"""
from __future__ import annotations

import enum

from app.models import DeviceState


class DeviceEvent(str, enum.Enum):
    ENROLL = "ENROLL"
    APPROVE = "APPROVE"
    COMPLIANCE_PASS = "COMPLIANCE_PASS"
    COMPLIANCE_FAIL = "COMPLIANCE_FAIL"
    QUARANTINE = "QUARANTINE"
    REINSTATE = "REINSTATE"
    WIPE = "WIPE"


class InvalidTransition(Exception):
    pass


# (current_state, event) -> next_state
_TRANSITIONS: dict[tuple[DeviceState, DeviceEvent], DeviceState] = {
    (DeviceState.UNENROLLED, DeviceEvent.ENROLL): DeviceState.PENDING,
    (DeviceState.PENDING, DeviceEvent.APPROVE): DeviceState.ENROLLED,
    (DeviceState.ENROLLED, DeviceEvent.COMPLIANCE_PASS): DeviceState.COMPLIANT,
    (DeviceState.ENROLLED, DeviceEvent.COMPLIANCE_FAIL): DeviceState.NON_COMPLIANT,
    (DeviceState.COMPLIANT, DeviceEvent.COMPLIANCE_FAIL): DeviceState.NON_COMPLIANT,
    (DeviceState.NON_COMPLIANT, DeviceEvent.COMPLIANCE_PASS): DeviceState.COMPLIANT,
    (DeviceState.NON_COMPLIANT, DeviceEvent.QUARANTINE): DeviceState.QUARANTINED,
    (DeviceState.COMPLIANT, DeviceEvent.QUARANTINE): DeviceState.QUARANTINED,
    (DeviceState.QUARANTINED, DeviceEvent.REINSTATE): DeviceState.ENROLLED,
    (DeviceState.QUARANTINED, DeviceEvent.WIPE): DeviceState.UNENROLLED,
    (DeviceState.NON_COMPLIANT, DeviceEvent.WIPE): DeviceState.UNENROLLED,
}


def next_state(current: DeviceState, event: DeviceEvent) -> DeviceState:
    key = (current, event)
    if key not in _TRANSITIONS:
        raise InvalidTransition(
            f"cannot apply {event.value} while device is {current.value}"
        )
    return _TRANSITIONS[key]
