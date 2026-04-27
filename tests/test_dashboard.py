"""Tests for the home-PC dashboard."""

from __future__ import annotations

from pathlib import Path

import pytest
from dashboard.devices import Registry
from dashboard.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def dashboard_client(tmp_path):
    registry = Registry.load(tmp_path / "devices.json")
    app = create_app(registry=registry, admin_password=None)  # no login for tests
    with TestClient(app) as client:
        yield client, registry


def test_index_loads_empty(dashboard_client):
    client, _ = dashboard_client
    r = client.get("/")
    assert r.status_code == 200
    assert b"No Chromebooks paired" in r.content


def test_add_and_list_device(dashboard_client):
    client, registry = dashboard_client
    r = client.post(
        "/devices",
        data={
            "label": "Test Pixelbook",
            "agent_url": "http://127.0.0.1:8766",
            "token": "abc",
            "notes": "hello",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert len(registry.all()) == 1

    r = client.get("/api/devices")
    data = r.json()
    assert len(data) == 1
    assert data[0]["label"] == "Test Pixelbook"
    assert data[0]["agent_url"] == "http://127.0.0.1:8766"


def test_password_gate():
    app = create_app(registry=Registry.load(Path("/tmp/notused_devices.json")), admin_password="s3cret")
    with TestClient(app) as client:
        r = client.get("/", follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"] == "/login"
        r = client.post("/login", data={"password_input": "wrong"}, follow_redirects=False)
        assert r.status_code == 401
        r = client.post("/login", data={"password_input": "s3cret"}, follow_redirects=False)
        assert r.status_code == 302
        assert r.cookies.get("session")


def test_device_detail_without_agent(dashboard_client):
    client, registry = dashboard_client
    device = registry.add(
        label="Unreachable",
        agent_url="http://127.0.0.1:1",  # nothing listens here
        token="x",
    )
    r = client.get(f"/devices/{device.id}")
    assert r.status_code == 200
    # should render with an error banner
    assert b"Cannot reach agent" in r.content
