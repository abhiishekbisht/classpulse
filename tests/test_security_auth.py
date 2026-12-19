from __future__ import annotations

import os
import unittest
import uuid

import pyotp
from fastapi.testclient import TestClient

os.environ.setdefault("CLASSPULSE_ENV", "test")
os.environ.setdefault("CLASSPULSE_DEV_HTTP_COOKIES", "1")
os.environ.setdefault("CLASSPULSE_DB_NAME", "classpulse_test")

from classpulse.auth import hash_password  # noqa: E402
from classpulse.database import session_scope  # noqa: E402
from classpulse.models import AdminSession, AdminUser, LoginAttempt, SecurityAuditLog  # noqa: E402
import classpulse.server as server  # noqa: E402


class SecurityAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(server.app)

    def setUp(self) -> None:
        self.client.cookies.clear()
        with session_scope() as db:
            db.query(SecurityAuditLog).delete()
            db.query(LoginAttempt).delete()
            db.query(AdminSession).delete()
            db.query(AdminUser).delete()

    def _get_csrf(self) -> str:
        res = self.client.get("/api/auth/csrf")
        self.assertEqual(res.status_code, 200)
        token = res.json()["csrf_token"]
        self.assertTrue(token)
        return token

    def _create_user(
        self,
        admin_id: str,
        password: str,
        role: str = "admin",
        must_change_password: bool = False,
        is_active: bool = True,
    ) -> uuid.UUID:
        with session_scope() as db:
            user = AdminUser(
                admin_id=admin_id,
                display_name=f"Test {admin_id}",
                role=role,
                password_hash=hash_password(password),
                is_active=is_active,
                must_change_password=must_change_password,
            )
            db.add(user)
            db.flush()
            return user.id

    def test_unauthenticated_routes_require_auth(self) -> None:
        for path in [
            "/api/recordings",
            "/api/classrooms",
            "/api/timetable/occurrences",
            "/api/exception-reports",
            "/api/lecture-history",
            "/api/notifications",
            "/api/admin/users",
            "/api/monitor/missing-session/stream",
            "/api/monitor/00000000-0000-0000-0000-000000000001/evidence/evidence-00.jpg",
            "/api/exception-reports/00000000-0000-0000-0000-000000000001/download.pdf",
        ]:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 401, f"Expected 401 for {path}, got {res.status_code}")

        from starlette.websockets import WebSocketDisconnect
        with self.assertRaises(WebSocketDisconnect) as ws_err:
            with self.client.websocket_connect("/ws/monitor/00000000-0000-0000-0000-000000000001"):
                pass
        self.assertEqual(ws_err.exception.code, 4401)

        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)

    def test_csrf_required_on_login(self) -> None:
        self._create_user("csrf_admin", "StrongPassphrase!12345", role="admin")
        res = self.client.post(
            "/api/auth/login",
            json={"admin_id": "csrf_admin", "password": "StrongPassphrase!12345"},
        )
        self.assertEqual(res.status_code, 403)

    def test_super_admin_mfa_enrollment_replay_and_admin_rbac(self) -> None:
        sa_pw = "SuperAdminSecretPass!9876"
        self._create_user("root_sa", sa_pw, role="super_admin")

        csrf = self._get_csrf()
        login_res = self.client.post(
            "/api/auth/login",
            headers={"X-CSRF-Token": csrf},
            json={"admin_id": "root_sa", "password": sa_pw},
        )
        self.assertEqual(login_res.status_code, 200)
        body = login_res.json()
        self.assertTrue(body["needs_mfa_setup"])
        self.assertFalse(body["fully_authenticated"])
        csrf = body["csrf_token"]

        # Incomplete MFA session must be blocked from operational/admin endpoints
        self.assertEqual(self.client.get("/api/classrooms").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/users").status_code, 403)

        # Enroll MFA
        enroll_res = self.client.post("/api/auth/mfa/enroll", headers={"X-CSRF-Token": csrf})
        self.assertEqual(enroll_res.status_code, 200)
        secret = enroll_res.json()["secret"]
        totp = pyotp.totp.TOTP(secret)
        code = totp.now()

        verify_res = self.client.post(
            "/api/auth/mfa/verify",
            headers={"X-CSRF-Token": csrf},
            json={"code": code},
        )
        self.assertEqual(verify_res.status_code, 200)
        vbody = verify_res.json()
        self.assertTrue(vbody["fully_authenticated"])
        self.assertEqual(len(vbody["recovery_codes"]), 8)
        csrf = vbody["csrf_token"]

        # Replay of the exact same TOTP code must be rejected
        replay_res = self.client.post(
            "/api/auth/mfa/verify",
            headers={"X-CSRF-Token": csrf},
            json={"code": code},
        )
        self.assertEqual(replay_res.status_code, 401)

        # Super Admin can list users and create an admin
        users_res = self.client.get("/api/admin/users")
        self.assertEqual(users_res.status_code, 200)
        self.assertEqual(len(users_res.json()["users"]), 1)

        op_pw = "OperatorTempPassphrase!2026"
        create_res = self.client.post(
            "/api/admin/users",
            headers={"X-CSRF-Token": csrf},
            json={
                "admin_id": "op_user",
                "display_name": "Operator User",
                "role": "admin",
                "temporary_password": op_pw,
            },
        )
        self.assertEqual(create_res.status_code, 201)
        op_id = create_res.json()["user"]["id"]

        # Cannot disable the last active super_admin
        sa_id = users_res.json()["users"][0]["id"]
        disable_sa = self.client.put(
            f"/api/admin/users/{sa_id}",
            headers={"X-CSRF-Token": csrf},
            json={"is_active": False},
        )
        self.assertEqual(disable_sa.status_code, 409)

        # Logout revokes session
        logout_res = self.client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
        self.assertEqual(logout_res.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        # Operator login requires password change on first login
        csrf = self._get_csrf()
        op_login = self.client.post(
            "/api/auth/login",
            headers={"X-CSRF-Token": csrf},
            json={"admin_id": "op_user", "password": op_pw},
        )
        self.assertEqual(op_login.status_code, 200)
        self.assertTrue(op_login.json()["needs_password_change"])
        csrf = op_login.json()["csrf_token"]

        new_op_pw = f"OperatorPermanent!{uuid.uuid4().hex[:8]}"
        chg = self.client.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf},
            json={"current_password": op_pw, "new_password": new_op_pw},
        )
        self.assertEqual(chg.status_code, 200)
        csrf = chg.json()["csrf_token"]

        # Operator can access operational routes, but gets 403 on admin management
        self.assertEqual(self.client.get("/api/classrooms").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/users").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/audit-logs").status_code, 403)

        # Upload validation rejects invalid extension and path traversal
        bad_ext = self.client.post(
            "/api/recordings/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        self.assertEqual(bad_ext.status_code, 422)
        bad_path = self.client.post(
            "/api/recordings/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("../escape.mp4", b"hello", "video/mp4")},
        )
        self.assertEqual(bad_path.status_code, 422)

    def test_login_rate_limiting(self) -> None:
        self._create_user("rate_admin", "ValidStrongPassword!1234", role="admin")
        csrf = self._get_csrf()
        for _ in range(5):
            res = self.client.post(
                "/api/auth/login",
                headers={"X-CSRF-Token": csrf},
                json={"admin_id": "rate_admin", "password": "WrongPassword!00000000"},
            )
            self.assertEqual(res.status_code, 401)

        blocked = self.client.post(
            "/api/auth/login",
            headers={"X-CSRF-Token": csrf},
            json={"admin_id": "rate_admin", "password": "ValidStrongPassword!1234"},
        )
        self.assertEqual(blocked.status_code, 429)

    def test_demo_mode_loopback_restrictions_and_admin_lockdown(self) -> None:
        from unittest.mock import patch
        import sys

        with patch.dict(os.environ, {"CLASSPULSE_DEMO_MODE": "1", "CLASSPULSE_ENV": "development"}):
            # /login redirects straight to /studio
            r_login = self.client.get("/login", follow_redirects=False)
            self.assertEqual(r_login.status_code, 307)
            self.assertEqual(r_login.headers["location"], "/studio")

            # Operational access works with restricted demo principal
            me = self.client.get("/api/auth/me")
            self.assertEqual(me.status_code, 200)
            self.assertTrue(me.json()["demo_mode"])
            self.assertEqual(me.json()["user"]["role"], "demo")
            self.assertEqual(self.client.get("/api/classrooms").status_code, 200)

            # Admin account management remains strictly 403 in demo mode
            self.assertEqual(self.client.get("/api/admin/users").status_code, 403)
            self.assertEqual(self.client.get("/api/admin/audit-logs").status_code, 403)

            # Non-loopback Origin is blocked
            bad_origin = self.client.get("/api/classrooms", headers={"Origin": "https://evil.example.com"})
            self.assertEqual(bad_origin.status_code, 403)

            # Non-loopback bind host refuses startup
            with patch.object(sys, "argv", ["uvicorn", "--host", "0.0.0.0"]):
                with self.assertRaises(RuntimeError):
                    server._verify_demo_loopback_bind()

        # Production mode ignores CLASSPULSE_DEMO_MODE
        with patch.dict(os.environ, {"CLASSPULSE_DEMO_MODE": "1", "CLASSPULSE_ENV": "production"}):
            self.assertEqual(self.client.get("/api/classrooms").status_code, 401)


if __name__ == "__main__":
    unittest.main()


def test_reverse_proxy_origin_is_exact(monkeypatch):
    from classpulse.core.config import validate_public_origin
    from classpulse.server import _allowed_browser_origin

    assert validate_public_origin('https://pilot.example.test') == 'https://pilot.example.test'
    monkeypatch.setattr(server, 'PUBLIC_ORIGIN', 'https://pilot.example.test')
    monkeypatch.setattr(server, 'PRODUCTION_MODE', True)
    assert _allowed_browser_origin('https://pilot.example.test', 'pilot.example.test')
    assert not _allowed_browser_origin('https://other.example.test', 'pilot.example.test')
    assert not _allowed_browser_origin('https://pilot.example.test', 'localhost')
    assert not _allowed_browser_origin('http://localhost', 'localhost')


def test_maintenance_pauses_admission_before_new_session(monkeypatch, tmp_path):
    from classpulse.capacity import admission_status, CapacityUnavailable
    from classpulse.live_feed import LiveFeedManager
    from classpulse.webcam import WebcamInferenceManager

    monkeypatch.setenv('CLASSPULSE_MAX_MONITORING_SESSIONS', '0')
    assert admission_status()['max_sessions'] == 0
    feed = LiveFeedManager(tmp_path, WebcamInferenceManager(tmp_path))
    with unittest.TestCase().assertRaises(CapacityUnavailable):
        feed.start('maintenance-test')
    assert not feed.active
