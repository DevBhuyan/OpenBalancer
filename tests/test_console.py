"""Integration checks for the compiled console and cookie-authenticated forms."""

import html
import json
import re

import pytest
from fastapi.testclient import TestClient

from openbalancer.app import app
from openbalancer.auth.db import DatabaseManager
from openbalancer.providers import PROVIDER_REGISTRY
from openbalancer.routers.user_auth import get_db_manager
from openbalancer.web import routes


@pytest.fixture
def console(tmp_path):
    db = DatabaseManager(f"sqlite:///{tmp_path}/users.db")
    db.initialize()
    app.dependency_overrides[get_db_manager] = lambda: db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db_manager)
        db.engine.dispose()


def state(response):
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return json.loads(html.unescape(re.search('data-state="([^"]+)"', response.text)[1]))


def test_console_and_classic_fallback(console, monkeypatch, tmp_path):
    login = console.get("/dashboard")
    assert state(login)["mode"] == "signin"
    for asset in re.findall('(?:src|href)="(/static/console/[^"]+)"', login.text):
        assert console.get(asset).status_code == 200
    assert "signin-panel" in console.get("/login?legacy=1").text
    monkeypatch.setattr(routes, "CONSOLE", tmp_path / "missing.html")
    assert "signin-panel" in console.get("/login").text


def test_console_credentials_and_access(console):
    headers = {"Origin": "http://testserver", "X-OpenBalancer": "console"}
    assert console.post("/dashboard/access", headers=headers).status_code == 401
    account = {"email": "viewer@example.org", "password": "example-password"}
    data = state(console.post("/register", data=account))
    assert data["key"] is None
    assert [p["id"] for p in data["providers"]] == [p.name for p in PROVIDER_REGISTRY.all()]
    assert all(not f["masked"] for p in data["providers"] for f in p["fields"])
    assert console.post("/dashboard/access", headers=headers).status_code == 404

    key = "example-private-provider-key"
    dashboard = console.post("/dashboard/provider-keys", data={"groq_api_key": key})
    assert state(dashboard)["key"]["available"]
    assert key not in dashboard.text
    assert console.post("/dashboard/access").status_code == 403
    foreign = dict(headers, Origin="https://elsewhere.example")
    assert console.post("/dashboard/access", headers=foreign).status_code == 403
    access = console.post("/dashboard/access", headers=headers)
    assert access.headers["cache-control"] == "no-store"
    original = access.json()["key"]
    assert original and original not in dashboard.text
    console.post("/dashboard/regenerate-key")
    assert console.post("/dashboard/access", headers=headers).json()["key"] != original
    console.post("/logout")
    assert console.post("/dashboard/access", headers=headers).status_code == 401
    assert state(console.post("/login", data={**account, "password": "wrong"}))["error"]
    assert state(console.post("/login", data=account))["email"] == account["email"]


def test_html_state_is_escaped():
    payload = '"><script>alert(1)</script>'
    assert payload.encode() not in routes._console(message=payload).body


def test_https_session_cookie(console):
    response = console.post(
        "https://testserver/register",
        headers={"Origin": "https://testserver"},
        data={"email": "tls@example.org", "password": "example-password"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    cookie = response.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert console.get("https://testserver/dashboard").status_code == 200
