"""Authentication, TOTP MFA, Super Admin user management, and security audit API routes."""
from __future__ import annotations

import hmac
import secrets
import uuid

import pyotp
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from ..auth import (
    AuthContext,
    check_login_rate_limit,
    clear_login_failures,
    clear_session_cookies,
    client_ip,
    count_active_super_admins,
    create_admin_session,
    encrypt_mfa_secret,
    generate_recovery_codes,
    hash_password,
    is_evaluation_mode_enabled,
    record_audit,
    record_login_failure,
    require_admin,
    require_csrf,
    require_recent_auth,
    require_super_admin,
    resolve_auth_context,
    revoke_user_sessions,
    rotate_session_token,
    serialize_user,
    set_session_cookies,
    utcnow,
    validate_admin_id,
    validate_demo_loopback_request,
    validate_password_strength,
    verify_password,
    verify_totp_or_recovery,
)
from ..core.config import CSRF_COOKIE_NAME, DEV_HTTP_COOKIES
from ..database import session_scope
from ..models import AdminSession, AdminUser, SecurityAuditLog

router = APIRouter()


class LoginRequest(BaseModel):
    admin_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=15, max_length=128)


class MfaVerifyRequest(BaseModel):
    code: str = Field(min_length=4, max_length=32)


class ReauthRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    mfa_code: str | None = Field(default=None, max_length=32)


class AdminCreateRequest(BaseModel):
    admin_id: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    role: str = Field(default="admin", pattern="^(admin|super_admin)$")
    temporary_password: str = Field(min_length=8, max_length=128)


class AdminUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, pattern="^(admin|super_admin)$")
    is_active: bool | None = None


class AdminResetPasswordRequest(BaseModel):
    temporary_password: str = Field(min_length=8, max_length=128)


@router.get("/api/auth/csrf")
def get_csrf_token(
    response: Response,
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE_NAME),
):
    token = csrf_cookie or secrets.token_urlsafe(24)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        httponly=False,
        samesite="lax",
        secure=not DEV_HTTP_COOKIES,
        path="/",
        max_age=8 * 3600,
    )
    return {"csrf_token": token, "evaluation_mode": is_evaluation_mode_enabled()}


@router.post("/api/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE_NAME),
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
):
    if is_evaluation_mode_enabled():
        validate_demo_loopback_request(request)
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(403, "Invalid or missing CSRF token.")

    ip = client_ip(request)
    admin_id = payload.admin_id.strip().lower()
    rate_key = f"{ip}:{admin_id}"

    with session_scope() as db:
        check_login_rate_limit(db, rate_key)
        user = db.scalar(select(AdminUser).where(AdminUser.admin_id == admin_id))
        if not user or not verify_password(user.password_hash, payload.password):
            record_login_failure(db, rate_key)
            db.commit()
            record_audit(
                "login_failed",
                "failure",
                actor_admin_id=admin_id or None,
                resource_type="admin_user",
                resource_id=admin_id or None,
                ip_address=ip,
            )
            raise HTTPException(401, "Invalid administrator ID or password.")

        if not user.is_active:
            record_audit(
                "login_failed_disabled",
                "denied",
                actor_admin_id=admin_id,
                resource_type="admin_user",
                resource_id=admin_id,
                ip_address=ip,
            )
            raise HTTPException(401, "Invalid administrator ID or password.")

        clear_login_failures(db, rate_key)
        user.last_login_at = utcnow()
        needs_mfa = False if is_evaluation_mode_enabled() else bool(user.mfa_enabled or user.role == "super_admin")
        sess, raw_token = create_admin_session(
            db,
            user,
            mfa_verified=not needs_mfa,
            ip_address=ip,
            user_agent=request.headers.get("user-agent"),
        )
        set_session_cookies(response, raw_token, sess.csrf_token)
        record_audit(
            "login_success",
            "success",
            actor_admin_id=user.admin_id,
            resource_type="admin_session",
            resource_id=str(sess.id),
            detail={"mfa_required": needs_mfa},
            ip_address=ip,
        )
        ctx = AuthContext(user=user, session=sess)
        return {
            "user": serialize_user(user),
            "csrf_token": sess.csrf_token,
            "needs_mfa_setup": ctx.needs_mfa_setup,
            "needs_mfa_verify": ctx.needs_mfa_verify,
            "needs_password_change": ctx.needs_password_change,
            "fully_authenticated": ctx.fully_authenticated,
        }


@router.post("/api/auth/logout")
def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
):
    with session_scope() as db:
        sess = db.get(AdminSession, auth.session.id)
        if sess and sess.revoked_at is None:
            sess.revoked_at = utcnow()
    clear_session_cookies(response)
    record_audit(
        "logout",
        "success",
        actor_admin_id=auth.user.admin_id,
        resource_type="admin_session",
        resource_id=str(auth.session.id),
        ip_address=client_ip(request),
    )
    return {"logged_out": True}


@router.get("/api/auth/me")
def get_me(auth: AuthContext = Depends(resolve_auth_context)):
    return {
        "demo_mode": auth.user.role == "demo",
        "evaluation_mode": is_evaluation_mode_enabled(),
        "user": serialize_user(auth.user),
        "csrf_token": auth.session.csrf_token,
        "needs_mfa_setup": auth.needs_mfa_setup,
        "needs_mfa_verify": auth.needs_mfa_verify,
        "needs_password_change": auth.needs_password_change,
        "fully_authenticated": auth.fully_authenticated,
    }


@router.post("/api/auth/reauth")
def reauthenticate(
    payload: ReauthRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
):
    with session_scope() as db:
        user = db.get(AdminUser, auth.user.id)
        sess = db.get(AdminSession, auth.session.id)
        if not user or not sess or not verify_password(user.password_hash, payload.password):
            record_audit(
                "reauth_failed",
                "failure",
                actor_admin_id=auth.user.admin_id,
                ip_address=client_ip(request),
            )
            raise HTTPException(401, "Invalid current password.")
        if user.mfa_enabled and not is_evaluation_mode_enabled():
            ok, _ = verify_totp_or_recovery(db, user, payload.mfa_code or "")
            if not ok:
                db.commit()
                raise HTTPException(401, "Valid MFA code required.")
        new_token = rotate_session_token(db, sess, recent_auth=True)
        set_session_cookies(response, new_token, sess.csrf_token)
        return {"reauthenticated": True, "csrf_token": sess.csrf_token}


@router.post("/api/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
):
    with session_scope() as db:
        user = db.get(AdminUser, auth.user.id)
        sess = db.get(AdminSession, auth.session.id)
        if not user or not sess or not verify_password(user.password_hash, payload.current_password):
            raise HTTPException(401, "Current password is incorrect.")
        try:
            validate_password_strength(payload.new_password, user.admin_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if payload.current_password == payload.new_password:
            raise HTTPException(422, "New password must differ from current password.")
        user.password_hash = hash_password(payload.new_password)
        user.must_change_password = False
        user.updated_at = utcnow()
        revoke_user_sessions(db, user.id, except_session_id=sess.id)
        new_token = rotate_session_token(db, sess, recent_auth=True)
        set_session_cookies(response, new_token, sess.csrf_token)
        record_audit(
            "password_changed",
            "success",
            actor_admin_id=user.admin_id,
            resource_type="admin_user",
            resource_id=user.admin_id,
            ip_address=client_ip(request),
        )
        return {"password_changed": True, "csrf_token": sess.csrf_token}


@router.post("/api/auth/mfa/enroll")
def mfa_enroll(
    request: Request,
    auth: AuthContext = Depends(require_csrf),
):
    with session_scope() as db:
        user = db.get(AdminUser, auth.user.id)
        if not user:
            raise HTTPException(404, "Administrator not found.")
        if user.mfa_enabled:
            raise HTTPException(409, "MFA is already enabled. Verify or reset via Super Admin.")
        secret = pyotp.random_base32()
        user.mfa_secret_enc = encrypt_mfa_secret(secret)
        user.updated_at = utcnow()
        uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user.admin_id, issuer_name="ClassPulse")
        record_audit(
            "mfa_enrollment_started",
            "success",
            actor_admin_id=user.admin_id,
            resource_type="admin_user",
            resource_id=user.admin_id,
            ip_address=client_ip(request),
        )
        return {"secret": secret, "otpauth_uri": uri}


@router.post("/api/auth/mfa/verify")
def mfa_verify(
    payload: MfaVerifyRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
):
    ip = client_ip(request)
    with session_scope() as db:
        user = db.get(AdminUser, auth.user.id)
        sess = db.get(AdminSession, auth.session.id)
        if not user or not sess:
            raise HTTPException(404, "Session not found.")
        if not user.mfa_secret_enc:
            raise HTTPException(422, "Enroll MFA before verifying.")

        ok, method = verify_totp_or_recovery(db, user, payload.code)
        if not ok:
            db.commit()
            record_audit(
                "mfa_failed",
                "failure",
                actor_admin_id=user.admin_id,
                resource_type="admin_user",
                resource_id=user.admin_id,
                ip_address=ip,
            )
            raise HTTPException(401, "Invalid MFA or recovery code.")

        recovery_codes = None
        if not user.mfa_enabled:
            user.mfa_enabled = True
            plain_codes, hashed_codes = generate_recovery_codes(str(user.id))
            user.recovery_codes_json = hashed_codes
            recovery_codes = plain_codes
            record_audit(
                "mfa_enrolled",
                "success",
                actor_admin_id=user.admin_id,
                resource_type="admin_user",
                resource_id=user.admin_id,
                ip_address=ip,
            )
        else:
            record_audit(
                "mfa_verified",
                "success",
                actor_admin_id=user.admin_id,
                resource_type="admin_user",
                resource_id=user.admin_id,
                detail={"method": method},
                ip_address=ip,
            )

        new_token = rotate_session_token(db, sess, mfa_verified=True, recent_auth=True)
        set_session_cookies(response, new_token, sess.csrf_token)
        ctx = AuthContext(user=user, session=sess)
        return {
            "mfa_verified": True,
            "csrf_token": sess.csrf_token,
            "recovery_codes": recovery_codes,
            "user": serialize_user(user),
            "needs_password_change": ctx.needs_password_change,
            "fully_authenticated": ctx.fully_authenticated,
        }


# --- Super Admin Account & Audit Management ---


@router.get("/api/admin/users")
def list_admin_users(auth: AuthContext = Depends(require_super_admin)):
    with session_scope() as db:
        rows = db.scalars(select(AdminUser).order_by(AdminUser.created_at.asc())).all()
        return {"users": [serialize_user(r) for r in rows]}


@router.post("/api/admin/users", status_code=201)
def create_admin_user(
    payload: AdminCreateRequest,
    request: Request,
    auth: AuthContext = Depends(require_super_admin),
):
    require_recent_auth(auth)
    try:
        admin_id = validate_admin_id(payload.admin_id)
        if not is_evaluation_mode_enabled():
            validate_password_strength(payload.temporary_password, admin_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    with session_scope() as db:
        if db.scalar(select(AdminUser).where(AdminUser.admin_id == admin_id)):
            raise HTTPException(409, "Administrator ID already exists.")
        user = AdminUser(
            admin_id=admin_id,
            display_name=payload.display_name.strip(),
            role=payload.role,
            password_hash=hash_password(payload.temporary_password),
            must_change_password=not is_evaluation_mode_enabled(),
            is_active=True,
            mfa_enabled=False,
        )
        db.add(user)
        db.flush()
        record_audit(
            "account_created",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="admin_user",
            resource_id=admin_id,
            detail={"role": payload.role},
            ip_address=client_ip(request),
        )
        return {"user": serialize_user(user)}


@router.put("/api/admin/users/{user_id}")
def update_admin_user(
    user_id: str,
    payload: AdminUpdateRequest,
    request: Request,
    auth: AuthContext = Depends(require_super_admin),
):
    require_recent_auth(auth)
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise HTTPException(422, "Invalid user identifier.") from exc

    with session_scope() as db:
        user = db.get(AdminUser, uid)
        if not user:
            raise HTTPException(404, "Administrator not found.")

        removing_super = (
            user.role == "super_admin"
            and user.is_active
            and ((payload.role is not None and payload.role != "super_admin") or payload.is_active is False)
        )
        if removing_super and count_active_super_admins(db) <= 1:
            raise HTTPException(409, "Cannot disable or demote the last active Super Admin.")

        changes = {}
        if payload.display_name is not None:
            user.display_name = payload.display_name.strip()
            changes["display_name"] = user.display_name
        if payload.role is not None and payload.role != user.role:
            user.role = payload.role
            changes["role"] = payload.role
            revoke_user_sessions(db, user.id)
        if payload.is_active is not None and payload.is_active != user.is_active:
            user.is_active = payload.is_active
            changes["is_active"] = payload.is_active
            if not payload.is_active:
                revoke_user_sessions(db, user.id)
        user.updated_at = utcnow()
        record_audit(
            "account_updated",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="admin_user",
            resource_id=user.admin_id,
            detail=changes,
            ip_address=client_ip(request),
        )
        return {"user": serialize_user(user)}


@router.post("/api/admin/users/{user_id}/reset-password")
def reset_admin_password(
    user_id: str,
    payload: AdminResetPasswordRequest,
    request: Request,
    auth: AuthContext = Depends(require_super_admin),
):
    require_recent_auth(auth)
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise HTTPException(422, "Invalid user identifier.") from exc

    with session_scope() as db:
        user = db.get(AdminUser, uid)
        if not user:
            raise HTTPException(404, "Administrator not found.")
        try:
            if not is_evaluation_mode_enabled():
                validate_password_strength(payload.temporary_password, user.admin_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        user.password_hash = hash_password(payload.temporary_password)
        user.must_change_password = not is_evaluation_mode_enabled()
        user.updated_at = utcnow()
        revoked = revoke_user_sessions(db, user.id)
        record_audit(
            "password_reset",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="admin_user",
            resource_id=user.admin_id,
            detail={"revoked_sessions": revoked},
            ip_address=client_ip(request),
        )
        return {"reset": True, "revoked_sessions": revoked}


@router.post("/api/admin/users/{user_id}/revoke-sessions")
def revoke_admin_sessions(
    user_id: str,
    request: Request,
    auth: AuthContext = Depends(require_super_admin),
):
    require_recent_auth(auth)
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise HTTPException(422, "Invalid user identifier.") from exc

    with session_scope() as db:
        user = db.get(AdminUser, uid)
        if not user:
            raise HTTPException(404, "Administrator not found.")
        revoked = revoke_user_sessions(db, user.id)
        record_audit(
            "session_revoked",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="admin_user",
            resource_id=user.admin_id,
            detail={"revoked_sessions": revoked},
            ip_address=client_ip(request),
        )
        return {"revoked_sessions": revoked}


@router.get("/api/admin/audit-logs")
def list_audit_logs(limit: int = 100, auth: AuthContext = Depends(require_super_admin)):
    safe_limit = max(1, min(limit, 500))
    with session_scope() as db:
        rows = db.scalars(
            select(SecurityAuditLog).order_by(desc(SecurityAuditLog.created_at)).limit(safe_limit)
        ).all()
        return {
            "logs": [
                {
                    "id": str(r.id),
                    "actor_admin_id": r.actor_admin_id,
                    "action": r.action,
                    "outcome": r.outcome,
                    "resource_type": r.resource_type,
                    "resource_id": r.resource_id,
                    "detail": r.detail_json,
                    "ip_address": r.ip_address,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]
        }
