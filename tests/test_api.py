from fastapi.testclient import TestClient

from app import graph
from app.db import reset_db
from app.main import app

client = TestClient(app)


def setup_function():
    reset_db()
    graph.invalidate_cache()


def test_full_access_flow():
    user = client.post("/users", json={"username": "dan", "email": "dan@x.com"}).json()
    group = client.post("/groups", json={"name": "Eng"}).json()
    resource = client.post("/resources", json={"name": "wiki", "sensitivity": "low"}).json()

    client.post(f"/users/{user['id']}/groups/{group['id']}")
    client.post("/policies", json={
        "subject_type": "GROUP", "subject_id": group["id"],
        "resource_id": resource["id"], "action": "*", "effect": "ALLOW",
    })

    result = client.post("/access-check", json={
        "user_id": user["id"], "resource_id": resource["id"], "action": "read",
    }).json()
    assert result["allowed"] is True

    audit_log = client.get("/audit-log").json()
    assert any(e["action"] == "access_check" for e in audit_log)

    verify = client.get("/audit-log/verify").json()
    assert verify["ok"] is True


def test_device_transition_endpoint():
    user = client.post("/users", json={"username": "eve", "email": "eve@x.com"}).json()
    device = client.post("/devices", json={"name": "laptop", "os": "Linux", "user_id": user["id"]}).json()

    resp = client.post(f"/devices/{device['id']}/transition", json={"event": "ENROLL"})
    assert resp.json()["state"] == "PENDING"

    bad = client.post(f"/devices/{device['id']}/transition", json={"event": "COMPLIANCE_PASS"})
    assert bad.status_code == 400
