from __future__ import annotations

from datetime import datetime, timezone
from fastapi.testclient import TestClient

from classpulse.auth import AuthContext, require_admin, require_super_admin
from classpulse.models import AdminSession, AdminUser


def make_test_auth_context(role: str = "super_admin") -> AuthContext:
    user = AdminUser(
        id=99999,
        admin_id="pytest_admin",
        display_name="Pytest Admin",
        role=role,
        password_hash="not-used-in-override",
        is_active=True,
        must_change_password=False,
        mfa_enabled=True,
    )
    session = AdminSession(
        id="pytest-session",
        admin_user_id=99999,
        token_hash="pytest-hash",
        csrf_token="pytest-csrf",
        mfa_verified=True,
    )
    return AuthContext(user=user, session=session)


def make_authenticated_client(app) -> TestClient:
    ctx = make_test_auth_context()
    app.dependency_overrides[require_admin] = lambda: ctx
    app.dependency_overrides[require_super_admin] = lambda: ctx
    return TestClient(app)


def clear_auth_overrides(app) -> None:
    app.dependency_overrides.pop(require_admin, None)
    app.dependency_overrides.pop(require_super_admin, None)
