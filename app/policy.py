"""Policy evaluation: decide whether a subject can perform an action on
a resource, and produce a human-readable trace of *why*.

Precedence rules (deliberately simple and explainable, matching how
most real IAM systems behave):

  1. Default is DENY. If nothing matches, access is refused.
  2. An explicit DENY always wins over an ALLOW, no matter how the
     ALLOW was granted -- direct grant or inherited from a distant
     parent group. Security systems favor "safe by default" over
     "most specific wins" because the latter would let a broad ALLOW
     accidentally override a narrow, deliberate DENY.
  3. Among multiple ALLOWs (no DENY present), the most specific one is
     reported first in the trace: a policy attached directly to the
     user (depth 0) beats one inherited from a group, and a closer
     group beats a more distant ancestor group.
  4. Resources marked "high" sensitivity additionally require the
     requesting device to be in the COMPLIANT state. This models the
     idea that access to sensitive systems depends on device posture,
     not just identity -- who you are isn't enough if the device
     you're using is unmanaged or already flagged non-compliant.

Every call is written to the audit log (see app/audit.py), including
denials, so "who tried to access what, and why were they refused" is
always answerable after the fact.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app import audit
from app.graph import get_effective_groups
from app.models import Device, DeviceState, Effect, Policy, Resource, SubjectType


@dataclass
class PolicyMatch:
    policy_id: int
    subject_type: str
    subject_id: int
    depth: int
    effect: str


@dataclass
class Decision:
    allowed: bool
    reason: str
    matches: list[PolicyMatch] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "matches": [m.__dict__ for m in self.matches],
        }


def _device_gate(resource: Resource, device: Device | None, device_id: int | None) -> Decision | None:
    """Return a denial Decision if a high-sensitivity resource is being
    accessed without a known, compliant device; otherwise None."""
    if resource.sensitivity != "high":
        return None
    if device_id is None:
        return Decision(False, "device_required_for_high_sensitivity_resource")
    if device is None:
        return Decision(False, "unknown_device")
    if device.state != DeviceState.COMPLIANT:
        return Decision(False, f"device_not_compliant (state={device.state.value})")
    return None


def evaluate(
    session: Session,
    user_id: int,
    resource_id: int,
    action: str,
    device_id: int | None = None,
) -> Decision:
    resource = session.get(Resource, resource_id)

    if resource is None:
        decision = Decision(False, "unknown_resource")
    else:
        device = session.get(Device, device_id) if device_id is not None else None
        gate = _device_gate(resource, device, device_id)
        if gate is not None:
            decision = gate
        else:
            decision = _evaluate_policies(session, user_id, resource_id, action)

    audit.append(
        session,
        actor=f"user:{user_id}",
        action="access_check",
        detail={**decision.as_dict(), "resource_id": resource_id, "action": action, "device_id": device_id},
    )
    return decision


def _evaluate_policies(session: Session, user_id: int, resource_id: int, action: str) -> Decision:
    effective_groups = get_effective_groups(session, user_id)
    group_depth = {eg.group_id: eg.depth for eg in effective_groups}

    # depth 0 always means "attached directly to this subject"
    subjects: list[tuple[SubjectType, int, int]] = [(SubjectType.USER, user_id, 0)]
    subjects += [(SubjectType.GROUP, gid, depth) for gid, depth in group_depth.items()]

    matches: list[PolicyMatch] = []
    policies = session.query(Policy).filter(Policy.resource_id == resource_id).all()
    for policy in policies:
        if policy.action not in (action, "*"):
            continue
        for subject_type, subject_id, depth in subjects:
            if policy.subject_type == subject_type and policy.subject_id == subject_id:
                matches.append(
                    PolicyMatch(
                        policy_id=policy.id,
                        subject_type=subject_type.value,
                        subject_id=subject_id,
                        depth=depth,
                        effect=policy.effect.value,
                    )
                )

    matches.sort(key=lambda m: m.depth)
    denies = [m for m in matches if m.effect == Effect.DENY.value]
    allows = [m for m in matches if m.effect == Effect.ALLOW.value]

    if denies:
        return Decision(False, "explicit_deny", matches)
    if allows:
        return Decision(True, "allow", matches)
    return Decision(False, "no_matching_policy_default_deny", matches)
