"""Read-only API checks through the real Vue proxy; never print credentials."""

import json
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1]
credentials = dict(
    line.split(": ", 1)
    for line in (root / "runtime/admin-login.txt").read_text().splitlines()
    if ": " in line
)
with httpx.Client(base_url="http://127.0.0.1:5173/api/v1", trust_env=False, timeout=10) as client:
    assert client.get("/health/").json()["status"] == "ok"
    assert client.get("/admin/metrics/").status_code == 403
    token = client.get("/auth/csrf/").json()["csrfToken"]
    response = client.post(
        "/auth/login/",
        headers={"X-CSRFToken": token},
        json={"email": credentials["Email"], "password": credentials["Password"]},
    )
    response.raise_for_status()
    assert response.json()["is_staff"]
    result = {"proxy": True, "session_login": True, "guest_admin_denied": True}
    metrics = client.get("/admin/metrics/")
    metrics.raise_for_status()
    result["mail_mode"] = metrics.json()["mail_mode"]
    result["scheduler_enabled"] = metrics.json()["scheduler_enabled"]
    for route in (
        "topics",
        "issues",
        "admin/articles",
        "admin/analyses",
        "admin/runs",
        "admin/issues",
        "me/subscriptions",
        "me/favorites",
    ):
        response = client.get(f"/{route}/")
        response.raise_for_status()
        result[route] = response.json()["count"]
    token = client.get("/auth/csrf/").json()["csrfToken"]
    client.post("/auth/logout/", headers={"X-CSRFToken": token}).raise_for_status()
    assert client.get("/auth/me/").status_code == 403
    result["logout"] = True
    (root / "runtime/http-smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
