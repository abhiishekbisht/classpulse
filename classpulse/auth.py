"""Authentication, Argon2id password hashing, opaque sessions, TOTP MFA, CSRF, and audit logging."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet
from urllib.parse import urlparse
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response
from starlette.requests import HTTPConnection
from sqlalchemy import func, select

from .core.config import (
    CSRF_COOKIE_NAME,
    DEV_HTTP_COOKIES,
    LOOPBACK_HOSTS,
    RECENT_AUTH_MINUTES,
    ROOT,
    SESSION_ABSOLUTE_HOURS,
    SESSION_COOKIE_NAME,
    SESSION_IDLE_MINUTES,
)
from .database import session_scope
from .models import AdminSession, AdminUser, LoginAttempt, SecurityAuditLog

PH = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

ADMIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
COMMON_PASSWORDS = {
    "password1234567",
    "123456789012345",
    "qwertyuiop12345",
    "admin1234567890",
    "classpulse12345",
    "letmein12345678",
    "welcome12345678",
    "changeme1234567",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mfa_fernet() -> Fernet:
    env_key = os.environ.get("CLASSPULSE_MFA_KEY", "").strip()
    if env_key:
        return Fernet(env_key.encode("utf-8"))
    key_path = ROOT / "private-data" / "runtime" / ".mfa_key"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        raw = key_path.read_bytes().strip()
        return Fernet(raw)
    raw = Fernet.generate_key()
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)
    return Fernet(raw)


def hash_password(password: str) -> str:
    return PH.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return PH.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def validate_password_strength(password: str, admin_id: str = "") -> None:
    if not isinstance(password, str) or len(password) < 15 or len(password) > 128:
        raise ValueError("Password must be between 15 and 128 characters.")
    lower = password.lower()
    if lower in COMMON_PASSWORDS or len(set(password)) < 5:
        raise ValueError("Password is too weak or commonly compromised.")
    if admin_id and admin_id.lower() in lower:
        raise ValueError("Password must not contain the administrator ID.")


def validate_admin_id(admin_id: str) -> str:
    cleaned = (admin_id or "").strip().lower()
    if not ADMIN_ID_RE.fullmatch(cleaned):
        raise ValueError("Administrator ID must be 3–64 lowercase letters, digits, '.', '_' or '-'.")
    return cleaned


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _hash_recovery_code(user_id: str, code: str) -> str:
    norm = re.sub(r"[^a-zA-Z0-9]", "", code).upper()
    return hashlib.sha256(f"{user_id}:{norm}".encode("utf-8")).hexdigest()


def generate_recovery_codes(user_id: str, count: int = 8) -> tuple[list[str], list[str]]:
    plain = []
    hashed = []
    for _ in range(count):
        raw = secrets.token_hex(5).upper()
        formatted = f"{raw[:5]}-{raw[5:]}"
        plain.append(formatted)
        hashed.append(_hash_recovery_code(user_id, formatted))
    return plain, hashed


def client_ip(request: Request | None) -> str:
    if not request or not request.client:
        return "unknown"
    return str(request.client.host)


def record_audit(
    action: str,
    outcome: str,
    *,
    actor_admin_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    detail: dict | None = None,
    ip_address: str | None = None,
) -> None:
    try:
        with session_scope() as db:
            db.add(
                SecurityAuditLog(
                    actor_admin_id=actor_admin_id,
                    action=action,
                    outcome=outcome,
                    resource_type=resource_type,
                    resource_id=str(resource_id) if resource_id is not None else None,
                    detail_json=detail,
                    ip_address=ip_address,
                )
            )
    except Exception:
        pass


def set_session_cookies(response: Response, raw_token: str, csrf_token: str) -> None:
    secure = not DEV_HTTP_COOKIES
    max_age = SESSION_ABSOLUTE_HOURS * 3600
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=max_age,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=max_age,
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


def create_admin_session(
    db,
    user: AdminUser,
    *,
    mfa_verified: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[AdminSession, str]:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    now = utcnow()
    sess = AdminSession(
        admin_user_id=user.id,
        token_hash=_hash_token(raw_token),
        csrf_token=csrf_token,
        mfa_verified=mfa_verified,
        recent_auth_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=SESSION_ABSOLUTE_HOURS),
        ip_address=ip_address,
        user_agent=(user_agent or "")[:250] or None,
    )
    db.add(sess)
    db.flush()
    return sess, raw_token


def rotate_session_token(db, sess: AdminSession, *, mfa_verified: bool | None = None, recent_auth: bool = False) -> str:
    raw_token = secrets.token_urlsafe(32)
    sess.token_hash = _hash_token(raw_token)
    sess.csrf_token = secrets.token_urlsafe(24)
    if mfa_verified is not None:
        sess.mfa_verified = mfa_verified
    if recent_auth:
        sess.recent_auth_at = utcnow()
    sess.last_activity_at = utcnow()
    db.flush()
    return raw_token


def revoke_user_sessions(db, user_id: uuid.UUID, except_session_id: uuid.UUID | None = None) -> int:
    now = utcnow()
    rows = db.scalars(
        select(AdminSession).where(
            AdminSession.admin_user_id == user_id,
            AdminSession.revoked_at.is_(None),
        )
    ).all()
    count = 0
    for r in rows:
        if except_session_id and r.id == except_session_id:
            continue
        r.revoked_at = now
        count += 1
    return count


def check_login_rate_limit(db, key: str) -> None:
    row = db.scalar(select(LoginAttempt).where(LoginAttempt.key == key))
    if not row:
        return
    now = utcnow()
    if row.locked_until and row.locked_until > now:
        raise HTTPException(429, "Too many failed login attempts. Try again later.")
    if row.window_started_at < now - timedelta(minutes=15):
        row.failed_count = 0
        row.window_started_at = now
        row.locked_until = None


def record_login_failure(db, key: str) -> None:
    now = utcnow()
    row = db.scalar(select(LoginAttempt).where(LoginAttempt.key == key))
    if not row:
        row = LoginAttempt(key=key, failed_count=1, window_started_at=now)
        db.add(row)
    else:
        if row.window_started_at < now - timedelta(minutes=15):
            row.failed_count = 1
            row.window_started_at = now
            row.locked_until = None
        else:
            row.failed_count += 1
            if row.failed_count >= 5:
                row.locked_until = now + timedelta(minutes=15)


def clear_login_failures(db, key: str) -> None:
    row = db.scalar(select(LoginAttempt).where(LoginAttempt.key == key))
    if row:
        db.delete(row)


def verify_totp_or_recovery(db, user: AdminUser, code: str) -> tuple[bool, str]:
    now = utcnow()
    if user.mfa_locked_until and user.mfa_locked_until > now:
        raise HTTPException(429, "Too many MFA attempts. Try again later.")

    cleaned = (code or "").strip()
    if user.mfa_secret_enc and re.fullmatch(r"[0-9]{6}", cleaned):
        secret = _mfa_fernet().decrypt(user.mfa_secret_enc.encode("utf-8")).decode("utf-8")
        totp = pyotp.totp.TOTP(secret)
        # Check current, -1, and +1 timestep for replay protection
        matched_step = None
        base_step = int(time.time() // totp.interval)
        for delta in (0, -1, 1):
            step = base_step + delta
            if totp.verify(cleaned, for_time=step * totp.interval, valid_window=0):
                matched_step = step
                break
        if matched_step is not None:
            if user.last_otp_timestep is not None and matched_step <= user.last_otp_timestep:
                user.failed_mfa_attempts += 1
                if user.failed_mfa_attempts >= 5:
                    user.mfa_locked_until = now + timedelta(minutes=15)
                raise HTTPException(401, "OTP code has already been used.")
            user.last_otp_timestep = matched_step
            user.failed_mfa_attempts = 0
            user.mfa_locked_until = None
            return True, "totp"

    # Check recovery codes
    if user.recovery_codes_json:
        target_hash = _hash_recovery_code(str(user.id), cleaned)
        remaining = []
        used = False
        for h in user.recovery_codes_json:
            if not used and hmac.compare_digest(h, target_hash):
                used = True
            else:
                remaining.append(h)
        if used:
            user.recovery_codes_json = remaining
            user.failed_mfa_attempts = 0
            user.mfa_locked_until = None
            return True, "recovery_code"

    user.failed_mfa_attempts += 1
    if user.failed_mfa_attempts >= 5:
        user.mfa_locked_until = now + timedelta(minutes=15)
    return False, "invalid"


class AuthContext:
    def __init__(self, user: AdminUser, session: AdminSession):
        self.user = user
        self.session = session

    @property
    def needs_mfa_setup(self) -> bool:
        if is_evaluation_mode_enabled():
            return False
        return self.user.role == "super_admin" and not self.user.mfa_enabled

    @property
    def needs_mfa_verify(self) -> bool:
        if is_evaluation_mode_enabled():
            return False
        return (self.user.mfa_enabled or self.user.role == "super_admin") and not self.session.mfa_verified

    @property
    def needs_password_change(self) -> bool:
        if is_evaluation_mode_enabled():
            return False
        return bool(self.user.must_change_password)

    @property
    def fully_authenticated(self) -> bool:
        return not self.needs_mfa_setup and not self.needs_mfa_verify and not self.needs_password_change


def is_evaluation_mode_enabled() -> bool:
    env = os.environ.get("CLASSPULSE_ENV", "development").strip().lower()
    if env == "production":
        return False
    raw = os.environ.get("CLASSPULSE_EVALUATION_MODE")
    if raw is not None:
        return raw.strip() == "1"
    if env == "test":
        return False
    if os.environ.get("CLASSPULSE_DEMO_MODE", "0").strip() == "1":
        return False
    return True


def is_demo_mode_enabled() -> bool:
    if is_evaluation_mode_enabled():
        return False
    return (
        os.environ.get("CLASSPULSE_DEMO_MODE", "0").strip() == "1"
        and os.environ.get("CLASSPULSE_ENV", "development").lower() != "production"
    )


def _extract_host(raw_host: str | None) -> str:
    if not raw_host:
        return ""
    host = raw_host.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[: end + 1] if end != -1 else host
    return host.split(":", 1)[0]


def validate_demo_loopback_request(request: HTTPConnection) -> None:
    host = _extract_host(request.headers.get("host"))
    if host not in LOOPBACK_HOSTS:
        raise HTTPException(403, "Local demonstration mode is restricted to loopback hosts.")
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if (parsed.hostname or "").lower() not in {"127.0.0.1", "localhost", "::1", "testserver"}:
            raise HTTPException(403, "Cross-origin requests are blocked in demonstration mode.")
    client_host = getattr(getattr(request, "client", None), "host", None)
    if client_host and client_host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(403, "Demonstration mode accepts loopback connections only.")


def make_demo_auth_context() -> AuthContext:
    demo_user = AdminUser(
        id=0,
        admin_id="local_demo",
        display_name="Local Demonstration",
        role="demo",
        password_hash="demo-disabled",
        is_active=True,
        must_change_password=False,
        mfa_enabled=False,
    )
    demo_sess = AdminSession(
        id="local-demo-session",
        admin_user_id=0,
        token_hash="local-demo",
        csrf_token="local-demo-csrf",
        mfa_verified=True,
    )
    return AuthContext(user=demo_user, session=demo_sess)


def resolve_auth_context(
    request: HTTPConnection,
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> AuthContext:
    if is_demo_mode_enabled():
        validate_demo_loopback_request(request)
        return make_demo_auth_context()
    if is_evaluation_mode_enabled():
        validate_demo_loopback_request(request)
    if not session_cookie:
        raise HTTPException(401, "Authentication required.")
    token_hash = _hash_token(session_cookie)
    now = utcnow()
    with session_scope() as db:
        sess = db.scalar(select(AdminSession).where(AdminSession.token_hash == token_hash))
        if not sess or sess.revoked_at is not None or sess.expires_at <= now:
            raise HTTPException(401, "Session expired or revoked.")
        if sess.last_activity_at < now - timedelta(minutes=SESSION_IDLE_MINUTES):
            sess.revoked_at = now
            raise HTTPException(401, "Session timed out due to inactivity.")
        user = db.get(AdminUser, sess.admin_user_id)
        if not user or not user.is_active:
            sess.revoked_at = now
            raise HTTPException(401, "Administrator account is disabled.")
        sess.last_activity_at = now
        db.flush()
        db.expunge(sess)
        db.expunge(user)
        return AuthContext(user=user, session=sess)


def require_csrf(
    request: Request,
    auth: AuthContext = Depends(resolve_auth_context),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> AuthContext:
    if auth.user.role == "demo":
        return auth
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not csrf_header or not hmac.compare_digest(csrf_header, auth.session.csrf_token):
            raise HTTPException(403, "Invalid or missing CSRF token.")
    return auth


def require_admin(
    request: Request,
    auth: AuthContext = Depends(require_csrf),
) -> AuthContext:
    if auth.needs_mfa_setup:
        raise HTTPException(403, "Super Admin must enroll TOTP MFA before accessing application.")
    if auth.needs_mfa_verify:
        raise HTTPException(403, "MFA verification required.")
    if auth.needs_password_change:
        raise HTTPException(403, "Password change required before continuing.")
    return auth


def require_super_admin(auth: AuthContext = Depends(require_admin)) -> AuthContext:
    if auth.user.role != "super_admin":
        raise HTTPException(403, "Super Admin privileges required.")
    return auth


def require_recent_auth(auth: AuthContext) -> None:
    if auth.session.recent_auth_at < utcnow() - timedelta(minutes=RECENT_AUTH_MINUTES):
        raise HTTPException(403, "Recent password or MFA verification required for sensitive changes.")


def count_active_super_admins(db) -> int:
    return int(
        db.scalar(
            select(func.count(AdminUser.id)).where(
                AdminUser.role == "super_admin",
                AdminUser.is_active.is_(True),
            )
        )
        or 0
    )


def encrypt_mfa_secret(secret: str) -> str:
    return _mfa_fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_mfa_secret(secret_enc: str) -> str:
    return _mfa_fernet().decrypt(secret_enc.encode("utf-8")).decode("utf-8")


def serialize_user(user: AdminUser) -> dict:
    return {
        "id": str(user.id),
        "admin_id": user.admin_id,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": bool(user.is_active),
        "must_change_password": bool(user.must_change_password),
        "mfa_enabled": bool(user.mfa_enabled),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def seed_evaluation_accounts() -> None:
    """Idempotently seed preconfigured evaluation accounts ONLY in evaluation mode."""
    if not is_evaluation_mode_enabled():
        return
    eval_accounts = (
        ("admin", "admin123", "Administrator", "admin"),
        ("superadmin", "superadmin123", "Super Administrator", "super_admin"),
    )
    with session_scope() as db:
        for admin_id, raw_pw, display_name, role in eval_accounts:
            existing = db.scalar(select(AdminUser).where(AdminUser.admin_id == admin_id))
            if existing is None:
                db.add(
                    AdminUser(
                        admin_id=admin_id,
                        display_name=display_name,
                        role=role,
                        password_hash=hash_password(raw_pw),
                        is_active=True,
                        must_change_password=False,
                        mfa_enabled=False,
                    )
                )
        db.commit()
