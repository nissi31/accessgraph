import pytest

from app.device_fsm import DeviceEvent, InvalidTransition, next_state
from app.models import DeviceState


def test_happy_path_enrollment():
    state = DeviceState.UNENROLLED
    state = next_state(state, DeviceEvent.ENROLL)
    assert state == DeviceState.PENDING
    state = next_state(state, DeviceEvent.APPROVE)
    assert state == DeviceState.ENROLLED
    state = next_state(state, DeviceEvent.COMPLIANCE_PASS)
    assert state == DeviceState.COMPLIANT


def test_invalid_transition_raises():
    with pytest.raises(InvalidTransition):
        next_state(DeviceState.UNENROLLED, DeviceEvent.COMPLIANCE_PASS)


def test_quarantine_and_reinstate():
    state = DeviceState.COMPLIANT
    state = next_state(state, DeviceEvent.QUARANTINE)
    assert state == DeviceState.QUARANTINED
    state = next_state(state, DeviceEvent.REINSTATE)
    assert state == DeviceState.ENROLLED
