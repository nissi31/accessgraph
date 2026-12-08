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


def test_list_endpoints_return_created_entities():
    """GET /users, /groups and /resources expose what the frontend lists,
    including the hierarchy edges (group_ids on users, parent_ids on groups)."""
    parent = client.post("/groups", json={"name": "All", "description": "root"}).json()
    child = client.post("/groups", json={"name": "Eng"}).json()
    client.post(f"/groups/{child['id']}/parent/{parent['id']}")
    user = client.post("/users", json={"username": "fay", "email": "fay@x.com"}).json()
    client.post(f"/users/{user['id']}/groups/{child['id']}")
    client.post("/resources", json={"name": "prod-db", "sensitivity": "high"})

    users = client.get("/users").json()
    assert users == [{"id": user["id"], "username": "fay", "email": "fay@x.com", "group_ids": [child["id"]]}]

    groups = {g["name"]: g for g in client.get("/groups").json()}
    assert groups["All"]["description"] == "root"
    assert groups["Eng"]["parent_ids"] == [parent["id"]]

    resources = client.get("/resources").json()
    assert resources[0]["name"] == "prod-db"
    assert resources[0]["sensitivity"] == "high"


def test_list_endpoints_empty_db():
    assert client.get("/users").json() == []
    assert client.get("/groups").json() == []
    assert client.get("/resources").json() == []


def test_cors_allows_vite_dev_origin():
    """A preflight from the Vite dev server must be allowed, or the
    browser will refuse to send the frontend's POST /access-check."""
    resp = client.options(
        "/access-check",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_unknown_origin():
    resp = client.get("/users", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in resp.headers
