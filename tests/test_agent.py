"""Tests for the Chromebook agent."""

from __future__ import annotations

import pytest
from chromebook_agent.config import AgentConfig
from chromebook_agent.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    monkeypatch.setenv("CHROMEBOOK_AGENT_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("CHROMEBOOK_AGENT_TOKEN", "testtoken")
    cfg = AgentConfig.load()
    app = create_app(cfg)
    with TestClient(app) as client:
        yield client, cfg


def test_healthz_is_unauthenticated(app_client):
    client, _ = app_client
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["agent_version"]


def test_status_requires_token(app_client):
    client, _ = app_client
    assert client.get("/api/status").status_code == 401
    r = client.get("/api/status", headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 403
    r = client.get("/api/status", headers={"Authorization": "Bearer testtoken"})
    assert r.status_code == 200
    data = r.json()
    assert "device_name" in data
    assert "ram_used_pct" in data


def test_policy_round_trip(app_client):
    client, _ = app_client
    headers = {"Authorization": "Bearer testtoken"}
    r = client.get("/api/policy", headers=headers)
    assert r.status_code == 200
    initial = r.json()
    assert initial["url_blocklist"] == []

    payload = {
        "url_blocklist": ["example.com", "||bad.test^"],
        "url_allowlist": [],
        "extension_blocklist": ["abcdefghijklmnopabcdefghijklmnop"],
        "extension_allowlist": [],
        "app_blocklist": [],
        "extension_allowlist_enforced": False,
        "url_allowlist_enforced": False,
        "log_all_visits": True,
        "notify_user_on_block": True,
    }
    r = client.put("/api/policy", headers=headers, json=payload)
    assert r.status_code == 200
    saved = r.json()
    assert saved["url_blocklist"] == payload["url_blocklist"]
    assert saved["extension_blocklist"] == payload["extension_blocklist"]
    assert saved["version"] >= 1


def test_policy_public_token(app_client):
    client, cfg = app_client
    r = client.get("/api/policy/public?token=wrong")
    assert r.status_code == 403
    r = client.get(f"/api/policy/public?token={cfg.pairing_token}")
    assert r.status_code == 200
    assert "url_blocklist" in r.json()


def test_activity_post_and_get(app_client):
    client, cfg = app_client
    events = {
        "events": [
            {"ts": 1700000000.0, "kind": "visit", "title": "example", "detail": "https://example.com"},
            {"ts": 1700000001.0, "kind": "policy_block", "title": "blocked", "detail": "x"},
        ]
    }
    r = client.post(f"/api/activity?token={cfg.pairing_token}", json=events)
    assert r.status_code == 200
    assert r.json()["stored"] == 2

    # bad token should fail
    r_bad = client.post("/api/activity?token=nope", json=events)
    assert r_bad.status_code == 403

    r = client.get(
        "/api/activity?limit=10", headers={"Authorization": "Bearer testtoken"}
    )
    assert r.status_code == 200
    data = r.json()["events"]
    assert len(data) == 2
    assert data[0]["kind"] in {"visit", "policy_block"}


def test_lockdown_status_not_on_host(app_client):
    client, _ = app_client
    headers = {"Authorization": "Bearer testtoken"}
    r = client.get("/api/lockdown/status", headers=headers)
    assert r.status_code == 200
    data = r.json()
    # We're not on a ChromeOS host in tests; endpoint should admit that cleanly.
    assert data["on_chromeos_host"] is False
    assert data["available"] is False
    assert isinstance(data["available_steps"], list)
    assert "vpd-lock" in data["available_steps"]
    assert "custom-keys" in data["available_steps"]
    assert any("ChromeOS host" in n for n in data["notes"])


def test_info_is_public(app_client):
    client, _ = app_client
    r = client.get("/api/info")
    assert r.status_code == 200
    body = r.json()
    assert "name" in body
    assert "role" in body
    assert "trust_window_open" in body
    assert "agent_version" in body


def test_pair_succeeds_when_trust_window_open(app_client):
    client, cfg = app_client
    # Fresh fixture → trust window auto-opens on first run
    r = client.post(
        "/api/pair",
        json={"master_id": "a" * 32, "master_name": "test-master"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["session_token"] == cfg.pairing_token
    assert body["device_name"] == cfg.device_name
    # second pair attempt closes the window → should fail
    r2 = client.post(
        "/api/pair",
        json={"master_id": "b" * 32, "master_name": "second"},
    )
    assert r2.status_code == 403


def test_pair_rejects_short_master_id(app_client):
    client, _ = app_client
    r = client.post("/api/pair", json={"master_id": "tiny", "master_name": "x"})
    assert r.status_code == 400


def test_reopen_trust_requires_auth(app_client):
    client, _ = app_client
    # consume the initial trust window
    client.post("/api/pair", json={"master_id": "c" * 32, "master_name": "m"})
    # Re-opening requires auth
    r = client.post("/api/trust/reopen")
    assert r.status_code == 401
    r = client.post(
        "/api/trust/reopen",
        headers={"Authorization": "Bearer testtoken"},
    )
    assert r.status_code == 200
    assert r.json()["trust_window_open"] is True


def test_activity_clear(app_client):
    client, cfg = app_client
    client.post(
        f"/api/activity?token={cfg.pairing_token}",
        json={"events": [{"ts": 1.0, "kind": "visit", "title": "t"}]},
    )
    r = client.delete("/api/activity", headers={"Authorization": "Bearer testtoken"})
    assert r.status_code == 200
    assert r.json()["cleared"] >= 1
