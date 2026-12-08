"""Feed the Mangum handler a real-shaped API Gateway HTTP API (v2)
event, the same thing Lambda will pass it, and check FastAPI answers."""
import json

from app import graph
from app.db import reset_db
from app.lambda_handler import handler


def _event(method: str, path: str, body: dict | None = None) -> dict:
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"content-type": "application/json", "host": "abc.execute-api.us-east-1.amazonaws.com"},
        "requestContext": {
            "http": {"method": method, "path": path, "protocol": "HTTP/1.1", "sourceIp": "1.2.3.4", "userAgent": "pytest"},
            "stage": "$default",
        },
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
    }


def test_lambda_handler_routes_to_fastapi():
    reset_db()
    graph.invalidate_cache()
    created = handler(_event("POST", "/users", {"username": "lam", "email": "l@x.com"}), None)
    assert created["statusCode"] == 200

    listed = handler(_event("GET", "/users"), None)
    assert [u["username"] for u in json.loads(listed["body"])] == ["lam"]
