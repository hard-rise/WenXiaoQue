import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from core.services.content_labels import CATALOG
from django.contrib.auth.models import AnonymousUser
from dotenv import dotenv_values
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.schemas.generators import EndpointEnumerator
from rest_framework.test import APIRequestFactory, force_authenticate

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("template", [".env.example", ".env.cloud.example"])
def test_install_templates_keep_paid_calls_off_and_use_weekly_budget(template):
    values = dotenv_values(ROOT / template, interpolate=False)
    for key, expected in {
        "AI_ENABLED": "false",
        "SCHEDULER_ENABLED": "false",
        "AI_WEEK_BUDGET_CNY": "20",
        "AI_MONTH_BUDGET_CNY": "0",
        "AI_DAILY_REQUESTS": "0",
        "AI_DAILY_ARTICLES": "0",
    }.items():
        assert values.get(key) == expected, f"Restore {key}={expected} in {template}"


def test_horizon_imports_go_through_adapter():
    backend = ROOT / "backend"
    adapter = backend / "core/services/horizon.py"
    violations = []
    for path in backend.rglob("*.py"):
        if path == adapter:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                modules = [f"{node.module}.{alias.name}" for alias in node.names]
            else:
                continue
            for name in modules:
                if name.split(".")[0] == "src" or name.startswith("third_party.horizon."):
                    violations.append(f"{path.relative_to(ROOT)}:{node.lineno} {name}")
    assert not violations, f"Import via core.services.horizon instead: {violations}"


def test_pinned_horizon_files_match_manifest():
    vendor = ROOT / "third_party/horizon"
    files = json.loads((vendor / "UPSTREAM.json").read_text(encoding="utf-8-sig"))["sha256"]
    assert "LICENSE" in files and "src/scrapers/rss.py" in files
    for name, expected in files.items():
        data = (vendor / name).read_bytes()
        # UPSTREAM uses Windows line endings. Git checks out Python and Markdown as LF.
        lf = data.replace(b"\r\n", b"\n")
        variants = {data, lf, lf.replace(b"\n", b"\r\n")}
        assert any(hashlib.sha256(v).hexdigest() == expected for v in variants), (
            f"Horizon snapshot changed: {name}"
        )


def test_published_label_ids_keep_their_group():
    groups = {
        "field": "math medicine education company science industry computing",
        "focus": "proof reasoning evaluation open_source release robotics chip diagnosis "
        "drug teaching governance",
    }
    actual = {row["id"]: row["group"] for row in CATALOG}
    assert len(actual) == len(CATALOG)
    for group, ids in groups.items():
        for key in ids.split():
            assert actual.get(key) == group, f"Keep published tag {key} in {group}; add a new ID."


class StaffEndpoints(EndpointEnumerator):
    def should_include_endpoint(self, path, callback):
        return path.startswith("/api/v1/admin/") or path in {"/api/docs/", "/api/v1/schema/"}


def test_admin_api_rejects_anonymous_and_reader_before_dispatch():
    factory = APIRequestFactory()
    reader = SimpleNamespace(is_staff=False, is_authenticated=True, is_active=True, pk=1)
    routes = StaffEndpoints().get_api_endpoints()
    admin_paths = set()
    for path, method, callback in routes:
        admin_paths.add(path)
        for user in (AnonymousUser(), reader):
            view = callback.cls(**callback.initkwargs)
            if getattr(callback, "actions", None):
                view.action_map = callback.actions
            raw = factory.generic(method, path)
            force_authenticate(raw, user=user)
            view.args, view.kwargs = (), {}
            view.request = view.initialize_request(raw)
            try:
                view.check_permissions(view.request)
            except (NotAuthenticated, PermissionDenied):
                continue
            pytest.fail(f"{method} {path} allowed {type(user).__name__}; require staff access")
    assert "/api/v1/admin/metrics/" in admin_paths
    assert "/api/v1/admin/issues/" in admin_paths
    assert {"/api/docs/", "/api/v1/schema/"} <= admin_paths
