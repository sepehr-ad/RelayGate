#!/usr/bin/env python3
"""Self-contained control-plane and runtime smoke test."""

import base64
import asyncio
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx


ROOT = Path(__file__).resolve().parents[1]
TEMP = tempfile.TemporaryDirectory(prefix="relaygate-test-")
STATE = Path(TEMP.name)


def secret(name: str, value: str) -> str:
    path = STATE / name
    path.write_text(value, encoding="utf-8")
    return str(path)


os.environ.update(
    {
        # Percent escapes reproduce the ConfigParser failure caused by
        # URL-encoded PostgreSQL passwords containing '/' or '+'.
        "DATABASE_URL": f"sqlite:///{STATE / 'test%2Fwith%2Bescapes.db'}",
        "DATABASE_PASSWORD_FILE": secret("database_password", "unused"),
        "MASTER_KEY_FILE": secret("master_key", base64.urlsafe_b64encode(b"m" * 32).decode()),
        "SESSION_SECRET_FILE": secret("session_secret", "s" * 64),
        "INITIAL_ADMIN_PASSWORD_FILE": secret("initial_admin_password", "Admin-test-password-123"),
        "INITIAL_ADMIN_USERNAME": "admin",
        "SECURE_COOKIES": "false",
    }
)
os.chdir(ROOT)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import pyotp  # noqa: E402
from sqlalchemy import select  # noqa: E402

command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

from app.adapters.base import AdapterResult  # noqa: E402
from app.adapters.generic_http import GenericHttpAdapter  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditLog, Provider, RequestLog  # noqa: E402


async def check_provider_response():
    calls = []

    def provider(request):
        calls.append(request)
        assert request.headers["apiKey"] == "provider-secret-value"
        assert request.headers["content-type"].startswith("application/json")
        assert request.url.path == "/send"
        assert request.content == b'{"method":"sms","templateID":22218,"mobile":"+989121234567","params":["example","1405/04/10","30"]}'
        if len(calls) == 1:
            return httpx.Response(200, json={"status": "error", "error": "invalid template"})
        return httpx.Response(200, json={"status": "success", "referenceID": "ref-123"})

    real_async_client = httpx.AsyncClient

    def mock_client(**kwargs):
        return real_async_client(transport=httpx.MockTransport(provider), **kwargs)

    config = {"auth_type": "header", "auth_name": "apiKey", "auth_prefix": "", "static_headers": {}, "response_success_field": "status", "response_success_value": "success", "response_id_field": "referenceID"}
    route = SimpleNamespace(path="/send", method="POST", payload_format="json", fixed_values={"method": "sms", "templateID": 22218}, input_mapping={"mobile": "mobile", "params": "params"})
    data = {"mobile": "+989121234567", "params": ["example", "1405/04/10", "30"]}
    with patch.object(GenericHttpAdapter, "validate_destination", return_value="203.0.113.10"), patch("app.adapters.generic_http.httpx.AsyncClient", side_effect=mock_client):
        failure = await GenericHttpAdapter().execute(base_url="https://api.example.com", secret="provider-secret-value", provider_config=config, route=route, payload=data)
        accepted = await GenericHttpAdapter().execute(base_url="https://api.example.com", secret="provider-secret-value", provider_config=config, route=route, payload=data)
    assert failure.success is False and failure.provider_status == "200"
    assert all(call.url.host == "203.0.113.10" for call in calls)
    assert all(call.headers["Host"] == "api.example.com" for call in calls)
    assert all(call.extensions["sni_hostname"] == "api.example.com" for call in calls)
    assert failure.error_code == "PROVIDER_RESPONSE_MISMATCH" and failure.response_check == "mismatch"
    assert accepted.success is True and accepted.provider_message_id == "ref-123"
    assert accepted.request_shape == {"mobile": "string", "params": "array[3]"}
    assert accepted.outbound_shape == {"method": "string", "templateID": "number", "mobile": "string", "params": "array[3]"}
    assert "provider-secret-value" not in str(accepted)


asyncio.run(check_provider_response())

# The DNS answer is checked once and the connection uses that exact address.
with patch("app.adapters.generic_http.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
    try:
        GenericHttpAdapter.validate_destination("https://api.example.com", {"allow_private": False})
    except ValueError as exc:
        assert "Private or reserved" in str(exc)
    else:
        raise AssertionError("A loopback provider destination was accepted")


async def fake_execute(self, **kwargs):
    if "params" not in kwargs["payload"]:
        return AdapterResult(False, 502, provider_status="200", response_check="mismatch", error_code="PROVIDER_RESPONSE_MISMATCH", request_shape={"mobile": "string"}, outbound_shape={"method": "string", "templateID": "number", "mobile": "string"}, missing_fields=["params"])
    return AdapterResult(True, 200, provider_status="200", provider_message_id="42", response_check="matched", request_shape={"mobile": "string", "params": "array[3]"}, missing_fields=[])


GenericHttpAdapter.execute = fake_execute
GenericHttpAdapter.validate_configuration(
    "https://api.example.com",
    {"auth_type": "header", "auth_name": "apiKey", "auth_prefix": "", "static_headers": {"accept-language": "fa"}},
)
assert GenericHttpAdapter.build_url("https://api.example.com", "/v1/{{credential}}/send", "a/b", "path") == "https://api.example.com/v1/a%2Fb/send"
assert GenericHttpAdapter.query_items({"tag": ["one", "two"], "page": 1}) == [("tag", "one"), ("tag", "two"), ("page", "1")]

with TestClient(app) as client:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "Admin-test-password-123"})
    assert response.status_code == 200, response.text

    response = client.post(
        "/api/admin/providers",
        json={
            "name": "Messaging provider",
            "kind": "generic_http",
            "base_url": "https://api.example.com",
            "secret": "provider-secret-value",
            "config": {"auth_type": "header", "auth_name": "apiKey", "auth_prefix": "", "static_headers": {"accept-language": "fa"}, "allow_private": False, "response_success_field": "status", "response_success_value": "success", "response_id_field": "referenceID"},
            "enabled": True,
        },
    )
    assert response.status_code == 201, response.text
    provider_id = response.json()["id"]

    with SessionLocal() as db:
        stored = db.scalar(select(Provider).where(Provider.id == provider_id))
        assert stored and stored.secret_encrypted != "provider-secret-value"
        assert "provider-secret-value" not in stored.secret_encrypted
        original_ciphertext = stored.secret_encrypted
    response = client.put(f"/api/admin/providers/{provider_id}", json={"name": "Messaging provider", "config": {"auth_type": "header", "auth_name": "apiKey", "auth_prefix": "", "static_headers": {}, "response_success_field": "status", "response_success_value": "success", "response_id_field": "referenceID"}})
    assert response.status_code == 200, response.text
    assert response.json()["config"]["response_success_field"] == "status"
    with SessionLocal() as db:
        assert db.get(Provider, provider_id).secret_encrypted == original_ciphertext

    response = client.post(
        "/api/admin/clients",
        json={"name": "n8n", "description": "Automation", "allowed_ips": [], "enabled": True},
    )
    assert response.status_code == 201, response.text
    client_id = response.json()["id"]
    client_key = response.json()["api_key"]
    assert client_key.startswith("rg_")
    response = client.put(f"/api/admin/clients/{client_id}", json={"description": "Edited automation"})
    assert response.status_code == 200 and response.json()["description"] == "Edited automation"

    response = client.post(
        "/api/admin/routes",
        json={
            "name": "Template message",
            "slug": "template-message",
            "client_id": client_id,
            "provider_id": provider_id,
            "operation": "generic",
            "method": "POST",
            "path": "/send",
            "input_mapping": {"mobile": "mobile", "params": "params"},
            "fixed_values": {"method": "sms", "templateID": 22218},
            "payload_format": "json",
            "recipient_field": "mobile",
            "response_mode": "json",
            "max_body_bytes": 16384,
            "enabled": True,
        },
    )
    assert response.status_code == 201, response.text
    route_id = response.json()["id"]
    response = client.put(f"/api/admin/routes/{route_id}", json={"recipient_field": "mobile", "fixed_values": {"method": "sms", "templateID": 22218}})
    assert response.status_code == 200 and response.json()["recipient_field"] == "mobile"

    response = client.post(
        "/v1/routes/template-message",
        headers={"X-Gateway-Key": client_key},
        json={"mobile": "+989121234567", "params": ["example", "1405/04/10", "30"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["success"] is True

    response = client.post(
        "/v1/routes/template-message",
        headers={"X-Gateway-Key": client_key},
        json={"mobile": "+989121234567"},
    )
    assert response.status_code == 502 and response.json()["success"] is False
    assert response.json()["provider_status"] == "200"
    assert response.json()["error_code"] == "PROVIDER_RESPONSE_MISMATCH"

    response = client.post(
        "/v1/routes/template-message",
        headers={"X-Gateway-Key": "invalid"},
        json={"mobile": "+989121234567"},
    )
    assert response.status_code == 401, response.text

    response = client.get("/api/admin/dashboard")
    assert response.status_code == 200, response.text
    assert response.json()["total_requests"] == 3

    # Historical request logs remain visible when the default 24-hour
    # dashboard window is empty; changing the period restores their metrics.
    with SessionLocal() as db:
        for log in db.scalars(select(RequestLog)).all():
            log.created_at = datetime.now(timezone.utc) - timedelta(days=4)
        db.commit()
    day = client.get("/api/admin/dashboard").json()
    assert day["window_hours"] == 24 and day["total_requests"] == 0
    assert day["success_rate"] is None and day["average_latency_ms"] is None
    assert len(day["recent_requests"]) == 3
    week = client.get("/api/admin/dashboard?window_hours=168").json()
    assert week["total_requests"] == 3 and week["successful_requests"] == 1
    assert week["failed_requests"] == 2 and week["success_rate"] == 33.3
    assert client.get("/api/admin/dashboard?window_hours=0").json()["total_requests"] == 3
    assert client.get("/api/admin/dashboard?window_hours=48").status_code == 422

    with SessionLocal() as db:
        logs = db.scalars(select(RequestLog).order_by(RequestLog.id)).all()
        assert [item.status for item in logs] == ["success", "failed", "rejected"]
        assert logs[0].receptor_masked == "+989***4567"
        assert logs[1].response_check == "mismatch" and logs[1].provider_status == "200"
        assert logs[1].missing_fields == ["params"]
        assert db.scalar(select(AuditLog).where(AuditLog.action == "login.succeeded")) is not None

    # Referenced clients/providers cannot be removed. Deleting a route keeps
    # historical request logs, then releases its client and provider.
    assert client.delete(f"/api/admin/providers/{provider_id}").status_code == 409
    assert client.delete(f"/api/admin/clients/{client_id}").status_code == 409
    assert client.delete(f"/api/admin/routes/{route_id}").status_code == 204
    assert client.delete(f"/api/admin/providers/{provider_id}").status_code == 204
    assert client.delete(f"/api/admin/clients/{client_id}").status_code == 204
    with SessionLocal() as db:
        assert len(db.scalars(select(RequestLog)).all()) == 3
        assert db.scalar(select(AuditLog).where(AuditLog.action == "route.deleted")) is not None

    response = client.post("/api/auth/totp/setup")
    assert response.status_code == 200, response.text
    totp = pyotp.TOTP(response.json()["secret"])
    response = client.post("/api/auth/totp/enable", json={"code": totp.now()})
    assert response.status_code == 204, response.text
    assert client.post("/api/auth/logout").status_code == 204
    response = client.post("/api/auth/login", json={"username": "admin", "password": "Admin-test-password-123"})
    assert response.status_code == 428, response.text
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "Admin-test-password-123", "otp": totp.now()},
    )
    assert response.status_code == 200, response.text

print("RelayGate smoke test: PASS")
