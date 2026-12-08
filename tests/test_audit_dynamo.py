"""DynamoDB audit backend, exercised against moto's in-memory fake of
DynamoDB -- no AWS account or network needed. Same guarantees as the
SQLite tests: a valid chain verifies, tampering is detected."""
import boto3
import pytest
from moto import mock_aws

from app import audit


@pytest.fixture()
def dynamo_backend(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AUDIT_BACKEND", "dynamodb")
    monkeypatch.setenv("AUDIT_TABLE", "audit-test")
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="audit-test",
            KeySchema=[{"AttributeName": "chain_id", "KeyType": "HASH"},
                       {"AttributeName": "seq", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "chain_id", "AttributeType": "S"},
                                  {"AttributeName": "seq", "AttributeType": "N"}],
            BillingMode="PAY_PER_REQUEST",
        )
        audit._dynamo_store = None  # force a fresh client inside the mock
        yield boto3.resource("dynamodb").Table("audit-test")
        audit._dynamo_store = None


def test_dynamo_chain_is_valid_and_ordered(dynamo_backend):
    for i in range(3):
        audit.append(None, actor="test", action=f"a{i}", detail={"i": i})

    entries = audit.list_entries(None)
    assert [e.id for e in entries] == [1, 2, 3]
    assert entries[0].prev_hash == audit.GENESIS_HASH
    assert entries[1].prev_hash == entries[0].hash  # linked
    assert audit.verify_chain(None).ok is True


def test_dynamo_tampering_is_detected(dynamo_backend):
    audit.append(None, actor="test", action="a1", detail={"x": 1})
    audit.append(None, actor="test", action="a2", detail={"x": 2})

    dynamo_backend.update_item(
        Key={"chain_id": "default", "seq": 1},
        UpdateExpression="SET detail = :d",
        ExpressionAttributeValues={":d": '{"x": 999}'},
    )
    result = audit.verify_chain(None)
    assert result.ok is False
    assert result.broken_at == 1


def test_dynamo_conditional_put_retries_on_race(dynamo_backend, monkeypatch):
    """Simulate another writer grabbing seq=2 between our read and our
    write: the conditional put must fail, re-read, and land on seq=3,
    keeping the chain linear."""
    audit.append(None, actor="test", action="first", detail={})
    store = audit.get_store()
    real_last = store._last_item
    calls = {"n": 0}

    def racing_last_item():
        item = real_last()
        calls["n"] += 1
        if calls["n"] == 1:  # first attempt: a competitor appends right after our read
            monkeypatch.setattr(store, "_last_item", real_last)
            audit.append(None, actor="other", action="competitor", detail={})
            monkeypatch.setattr(store, "_last_item", racing_last_item)
        return item

    monkeypatch.setattr(store, "_last_item", racing_last_item)
    audit.append(None, actor="test", action="mine", detail={})

    entries = audit.list_entries(None)
    assert [(e.id, e.action) for e in entries] == [(1, "first"), (2, "competitor"), (3, "mine")]
    assert audit.verify_chain(None).ok is True


def test_api_uses_dynamo_backend(dynamo_backend):
    """End to end: with AUDIT_BACKEND=dynamodb, API writes land in
    DynamoDB (users etc. still live in SQLite)."""
    from fastapi.testclient import TestClient
    from app import graph
    from app.db import reset_db
    from app.main import app

    reset_db()
    graph.invalidate_cache()
    client = TestClient(app)
    client.post("/users", json={"username": "zed", "email": "z@x.com"})

    items = dynamo_backend.scan()["Items"]
    assert [i["action"] for i in items] == ["create_user"]
    assert client.get("/audit-log/verify").json() == {"ok": True, "broken_at": None}
