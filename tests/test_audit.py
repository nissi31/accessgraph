from app import audit
from app.models import AuditLog


def test_chain_is_valid_after_appends(session):
    audit.append(session, actor="test", action="a1", detail={"x": 1})
    audit.append(session, actor="test", action="a2", detail={"x": 2})
    result = audit.verify_chain(session)
    assert result.ok is True


def test_tampering_is_detected(session):
    audit.append(session, actor="test", action="a1", detail={"x": 1})
    entry = session.query(AuditLog).first()
    entry.detail = '{"x": 999}'
    session.commit()
    result = audit.verify_chain(session)
    assert result.ok is False
    assert result.broken_at == entry.id
