from app.models import Device, DeviceState, Effect, Group, Policy, Resource, SubjectType, User
from app.policy import evaluate


def _setup_basic(session):
    parent = Group(name="Parent")
    child = Group(name="Child", parents=[parent])
    user = User(username="u", email="u@x.com", groups=[child])
    resource = Resource(name="r", sensitivity="low")
    session.add_all([parent, child, user, resource])
    session.commit()
    return parent, child, user, resource


def test_default_deny_when_no_policy(session):
    _, _, user, resource = _setup_basic(session)
    decision = evaluate(session, user.id, resource.id, "read")
    assert decision.allowed is False
    assert decision.reason == "no_matching_policy_default_deny"


def test_group_allow_is_inherited(session):
    parent, _, user, resource = _setup_basic(session)
    session.add(Policy(subject_type=SubjectType.GROUP, subject_id=parent.id,
                        resource_id=resource.id, action="read", effect=Effect.ALLOW))
    session.commit()
    decision = evaluate(session, user.id, resource.id, "read")
    assert decision.allowed is True


def test_explicit_deny_beats_inherited_allow(session):
    parent, _, user, resource = _setup_basic(session)
    session.add_all([
        Policy(subject_type=SubjectType.GROUP, subject_id=parent.id,
               resource_id=resource.id, action="read", effect=Effect.ALLOW),
        Policy(subject_type=SubjectType.USER, subject_id=user.id,
               resource_id=resource.id, action="read", effect=Effect.DENY),
    ])
    session.commit()
    decision = evaluate(session, user.id, resource.id, "read")
    assert decision.allowed is False
    assert decision.reason == "explicit_deny"


def test_high_sensitivity_requires_compliant_device(session):
    parent, _, user, _ = _setup_basic(session)
    high_res = Resource(name="secret", sensitivity="high")
    device = Device(name="laptop", os="macOS", user_id=user.id, state=DeviceState.ENROLLED)
    session.add_all([high_res, device])
    session.commit()
    session.add(Policy(subject_type=SubjectType.GROUP, subject_id=parent.id,
                        resource_id=high_res.id, action="*", effect=Effect.ALLOW))
    session.commit()

    denied = evaluate(session, user.id, high_res.id, "read", device_id=device.id)
    assert denied.allowed is False
    assert "device_not_compliant" in denied.reason

    device.state = DeviceState.COMPLIANT
    session.commit()
    allowed = evaluate(session, user.id, high_res.id, "read", device_id=device.id)
    assert allowed.allowed is True


def test_high_sensitivity_denied_without_device_id(session):
    parent, _, user, _ = _setup_basic(session)
    high_res = Resource(name="secret2", sensitivity="high")
    session.add(high_res)
    session.commit()
    session.add(Policy(subject_type=SubjectType.GROUP, subject_id=parent.id,
                        resource_id=high_res.id, action="*", effect=Effect.ALLOW))
    session.commit()

    decision = evaluate(session, user.id, high_res.id, "read")
    assert decision.allowed is False
    assert decision.reason == "device_required_for_high_sensitivity_resource"
