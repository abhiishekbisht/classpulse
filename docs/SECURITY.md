# ClassPulse 1.0.0 — Administrator Security Architecture

## 1. Access Model
- **Administrator-only access:** There is no public signup, self-registration, social login, or public bootstrap API.
- **Roles:**
  - `super_admin`: Full operational access plus `/admin/users` account management, session revocation, password resets, and `/api/admin/audit-logs`. Mandatory TOTP two-factor authentication.
  - `admin`: Operational access to Studio, Classrooms, Timetable, and Reports without administrator-management privileges.
- **Initial Super Admin provisioning:**
  ```bash
  .venv/bin/python -m classpulse.cli create-super-admin
  ```
  Prompts interactively with hidden password input (`getpass`). Fails if a `super_admin` already exists unless explicitly confirmed.

## 2. Password & Session Security
- **Password hashing:** Argon2id via `argon2-cffi` (`PasswordHasher()`). Enforces 15–128 characters.
- **Opaque session cookies:** Server-side `AdminSession` records store SHA-256 token hashes only (`token_hash`). Cookies (`classpulse_session`) are `HttpOnly`, `SameSite=Lax`, and `Secure` by default (set `CLASSPULSE_DEV_HTTP_COOKIES=1` only for local `http://127.0.0.1` testing).
- **Session lifetime & rotation:** 30-minute idle timeout, 8-hour absolute expiry, session rotation on MFA verification, password change, and re-authentication.
- **CSRF protection:** Double-submit `classpulse_csrf` cookie + `X-CSRF-Token` header verified via constant-time `hmac.compare_digest` on all state-changing authentication and management requests.

## 3. Two-Factor Authentication (TOTP)
- Mandatory for `super_admin` before accessing operational or admin endpoints.
- Secrets encrypted at rest with Fernet (`CLASSPULSE_MFA_KEY` or `private-data/runtime/.mfa_key`).
- Replay protection (`last_otp_timestep`), MFA attempt rate limiting, and 8 hashed single-use recovery codes.
- CLI recovery helpers:
  ```bash
  .venv/bin/python -m classpulse.cli reset-mfa <admin_id>
  .venv/bin/python -m classpulse.cli unlock <admin_id>
  ```

## 4. Route Protection, Headers & Audit Logging
- All operational routers (`classrooms`, `timetable`, `reports`) and `server.py` operational/media/SSE routes enforce `Depends(require_admin)`.
- SSE monitoring streams revalidate session state every 2 seconds and emit `event: unauthorized` on expiry or revocation.
- Responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, Content-Security-Policy, and `Cache-Control: no-store` on `/api/*`.
- Set `CLASSPULSE_ENV=production` to disable `/docs`, `/redoc`, and `/openapi.json`.
- Authentication events, MFA actions, deletions, report reviews, and admin account changes are recorded in `security_audit_logs`.
