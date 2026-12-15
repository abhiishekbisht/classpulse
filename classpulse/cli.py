"""Local interactive CLI for initial Super Admin creation and MFA/lockout recovery."""
from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from .auth import (
    clear_login_failures,
    hash_password,
    record_audit,
    revoke_user_sessions,
    validate_admin_id,
    validate_password_strength,
)
from .database import session_scope
from .models import AdminUser


def cmd_create_super_admin(_args) -> int:
    raw_id = input("Super Admin ID (lowercase, 3-64 chars): ").strip()
    try:
        admin_id = validate_admin_id(raw_id)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    display_name = input("Display name: ").strip() or admin_id
    pw1 = getpass.getpass("Password (min 15 chars): ")
    pw2 = getpass.getpass("Confirm password: ")
    if pw1 != pw2:
        print("Error: Passwords do not match.", file=sys.stderr)
        return 1
    try:
        validate_password_strength(pw1, admin_id)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with session_scope() as db:
        existing = db.scalar(select(AdminUser).where(AdminUser.admin_id == admin_id))
        if existing:
            print(f"Error: Administrator '{admin_id}' already exists.", file=sys.stderr)
            return 1
        user = AdminUser(
            admin_id=admin_id,
            display_name=display_name,
            role="super_admin",
            password_hash=hash_password(pw1),
            must_change_password=False,
            is_active=True,
            mfa_enabled=False,
        )
        db.add(user)
        db.flush()
        record_audit(
            "super_admin_cli_created",
            "success",
            actor_admin_id="cli",
            resource_type="admin_user",
            resource_id=admin_id,
            ip_address="local_cli",
        )
    print(f"Super Admin '{admin_id}' created. Sign in at /login to enroll mandatory TOTP MFA.")
    return 0


def cmd_reset_mfa(args) -> int:
    admin_id = args.admin_id.strip().lower()
    with session_scope() as db:
        user = db.scalar(select(AdminUser).where(AdminUser.admin_id == admin_id))
        if not user:
            print(f"Error: Administrator '{admin_id}' not found.", file=sys.stderr)
            return 1
        user.mfa_enabled = False
        user.mfa_secret_enc = None
        user.recovery_codes_json = None
        user.last_otp_timestep = None
        user.failed_mfa_attempts = 0
        user.mfa_locked_until = None
        revoke_user_sessions(db, user.id)
        record_audit(
            "mfa_cli_reset",
            "success",
            actor_admin_id="cli",
            resource_type="admin_user",
            resource_id=admin_id,
            ip_address="local_cli",
        )
    print(f"MFA reset and sessions revoked for '{admin_id}'.")
    return 0


def cmd_unlock(args) -> int:
    admin_id = args.admin_id.strip().lower()
    with session_scope() as db:
        user = db.scalar(select(AdminUser).where(AdminUser.admin_id == admin_id))
        if not user:
            print(f"Error: Administrator '{admin_id}' not found.", file=sys.stderr)
            return 1
        user.is_active = True
        user.failed_mfa_attempts = 0
        user.mfa_locked_until = None
        clear_login_failures(db, f"127.0.0.1:{admin_id}")
        clear_login_failures(db, f"localhost:{admin_id}")
        record_audit(
            "admin_cli_unlocked",
            "success",
            actor_admin_id="cli",
            resource_type="admin_user",
            resource_id=admin_id,
            ip_address="local_cli",
        )
    print(f"Administrator '{admin_id}' unlocked.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m classpulse.cli", description="ClassPulse Security CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create-super-admin", help="Create an initial or additional Super Admin interactively")
    p_mfa = sub.add_parser("reset-mfa", help="Reset TOTP MFA and revoke sessions locally")
    p_mfa.add_argument("admin_id")
    p_un = sub.add_parser("unlock", help="Unlock an administrator account locally")
    p_un.add_argument("admin_id")
    args = parser.parse_args()
    if args.command == "create-super-admin":
        return cmd_create_super_admin(args)
    if args.command == "reset-mfa":
        return cmd_reset_mfa(args)
    if args.command == "unlock":
        return cmd_unlock(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
