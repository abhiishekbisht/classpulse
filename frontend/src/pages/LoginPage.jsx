import React, { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Icon } from "@iconify/react";
import { api } from "../services/api";
import { sanitizeReturnUrl, useAuth } from "../hooks/useAuth";
import { useFeedback } from "../components/FeedbackProvider";

export function LoginPage() {
  const {
    user,
    loading,
    needsMfaSetup,
    needsMfaVerify,
    needsPasswordChange,
    fullyAuthenticated,
    login,
    logout,
    refresh,
    applySessionPayload,
  } = useAuth();
  const { toast } = useFeedback();
  const navigate = useNavigate();
  const location = useLocation();

  const [adminId, setAdminId] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  // Password change state
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");

  // MFA state
  const [mfaEnrollment, setMfaEnrollment] = useState(null);
  const [mfaCode, setMfaCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState(null);

  const searchParams = new URLSearchParams(location.search);
  const returnUrl = sanitizeReturnUrl(searchParams.get("next"));

  useEffect(() => {
    if (!loading && fullyAuthenticated && !recoveryCodes) {
      navigate(returnUrl, { replace: true });
    }
  }, [loading, fullyAuthenticated, recoveryCodes, navigate, returnUrl]);

  useEffect(() => {
    let active = true;
    if (user && needsMfaSetup && !needsPasswordChange && !mfaEnrollment) {
      api
        .mfaEnroll()
        .then((data) => {
          if (active) setMfaEnrollment(data);
        })
        .catch((err) => {
          if (active) setError(err?.message || "Unable to initialize MFA enrollment.");
        });
    }
    return () => {
      active = false;
    };
  }, [user, needsMfaSetup, needsPasswordChange, mfaEnrollment]);

  async function handleLoginSubmit(e) {
    e.preventDefault();
    if (submitting) return;
    setError("");
    if (!adminId.trim() || !password) {
      setError("Administrator ID and password are required.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await login(adminId.trim(), password);
      setCurrentPassword(password);
      setPassword("");
      if (res.fully_authenticated) {
        toast("Signed in to ClassPulse.", "success");
        navigate(returnUrl, { replace: true });
      }
    } catch (err) {
      setError(err?.message || "Sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleChangePasswordSubmit(e) {
    e.preventDefault();
    if (submitting) return;
    setError("");
    if (newPassword.length < 15 || newPassword.length > 128) {
      setError("New password must be between 15 and 128 characters.");
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setError("New password and confirmation do not match.");
      return;
    }
    setSubmitting(true);
    try {
      await api.changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmNewPassword("");
      const me = await refresh();
      toast("Password updated.", "success");
      if (me?.fully_authenticated) {
        navigate(returnUrl, { replace: true });
      }
    } catch (err) {
      setError(err?.message || "Failed to update password.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleMfaVerifySubmit(e) {
    e.preventDefault();
    if (submitting) return;
    setError("");
    if (!mfaCode.trim()) {
      setError("Enter the 6-digit authenticator code or a recovery code.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.mfaVerify(mfaCode.trim());
      setMfaCode("");
      if (Array.isArray(res.recovery_codes) && res.recovery_codes.length > 0) {
        setRecoveryCodes(res.recovery_codes);
        applySessionPayload(res);
        toast("Two-factor authentication enabled.", "success");
      } else {
        applySessionPayload(res);
        if (res.fully_authenticated) {
          toast("Verification complete.", "success");
          navigate(returnUrl, { replace: true });
        }
      }
    } catch (err) {
      setError(err?.message || "Verification failed.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleContinueAfterRecovery() {
    setRecoveryCodes(null);
    navigate(returnUrl, { replace: true });
  }

  async function handleCancelSession() {
    await logout();
    setMfaEnrollment(null);
    setRecoveryCodes(null);
    setError("");
  }

  return (
    <div className="login-shell">
      <div className="login-card">
        <div className="login-brand">
          <span className="brand-mark">
            <Icon icon="lucide:scan-eye" width={18} height={18} />
          </span>
          <div>
            <div style={{ fontWeight: 600, fontSize: "1.05rem", color: "var(--text)" }}>
              ClassPulse Administrator
            </div>
            <div style={{ fontSize: "0.8rem", color: "var(--muted)" }}>
              Authorized classroom monitoring access
            </div>
          </div>
        </div>

        {recoveryCodes ? (
          <div style={{ display: "grid", gap: 14 }}>
            <div>
              <h1 style={{ margin: "0 0 6px", fontSize: "1.125rem" }}>Save Recovery Codes</h1>
              <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--muted)", lineHeight: 1.5 }}>
                Store these single-use recovery codes in a secure password manager. They will not be shown again.
              </p>
            </div>
            <div
              className="mono"
              style={{
                display: "grid",
                gridTemplateColumns: "1fr 1fr",
                gap: 8,
                padding: 12,
                background: "var(--bg)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                fontSize: "0.82rem",
              }}
            >
              {recoveryCodes.map((code) => (
                <div key={code}>{code}</div>
              ))}
            </div>
            <button type="button" className="btn btn-primary" onClick={handleContinueAfterRecovery}>
              I have saved these codes — Continue
            </button>
          </div>
        ) : user && needsPasswordChange ? (
          <form onSubmit={handleChangePasswordSubmit} style={{ display: "grid", gap: 14 }}>
            <div>
              <h1 style={{ margin: "0 0 6px", fontSize: "1.125rem" }}>Update Temporary Password</h1>
              <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--muted)" }}>
                Signed in as <strong className="mono">{user.admin_id}</strong>. Choose a new password (15–128 characters).
              </p>
            </div>
            {error && (
              <div className="notice-banner notice-banner--error" role="alert">
                <Icon icon="lucide:alert-circle" width={15} height={15} />
                <span>{error}</span>
              </div>
            )}
            {!currentPassword && (
              <div className="form-field">
                <label htmlFor="chg-cur-pw">Current password</label>
                <input
                  id="chg-cur-pw"
                  type="password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </div>
            )}
            <div className="form-field">
              <label htmlFor="chg-new-pw">New password (min 15 characters)</label>
              <input
                id="chg-new-pw"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoComplete="new-password"
                minLength={15}
                maxLength={128}
                required
              />
            </div>
            <div className="form-field">
              <label htmlFor="chg-conf-pw">Confirm new password</label>
              <input
                id="chg-conf-pw"
                type="password"
                value={confirmNewPassword}
                onChange={(e) => setConfirmNewPassword(e.target.value)}
                autoComplete="new-password"
                minLength={15}
                maxLength={128}
                required
              />
            </div>
            <div style={{ display: "flex", gap: 10, justifyContent: "space-between" }}>
              <button type="button" className="btn btn-ghost" onClick={handleCancelSession}>
                Sign out
              </button>
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? "Updating…" : "Save Password"}
              </button>
            </div>
          </form>
        ) : user && (needsMfaSetup || needsMfaVerify) ? (
          <form onSubmit={handleMfaVerifySubmit} style={{ display: "grid", gap: 14 }}>
            <div>
              <h1 style={{ margin: "0 0 6px", fontSize: "1.125rem" }}>
                {needsMfaSetup ? "Set Up Two-Factor Authentication" : "Two-Factor Verification"}
              </h1>
              <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--muted)", lineHeight: 1.45 }}>
                {needsMfaSetup
                  ? "Add this TOTP secret to your authenticator app, then enter the 6-digit code to finish setup."
                  : `Enter the 6-digit code from your authenticator app or a recovery code for ${user.admin_id}.`}
              </p>
            </div>
            {error && (
              <div className="notice-banner notice-banner--error" role="alert">
                <Icon icon="lucide:alert-circle" width={15} height={15} />
                <span>{error}</span>
              </div>
            )}
            {needsMfaSetup && mfaEnrollment && (
              <div
                style={{
                  padding: 12,
                  background: "var(--bg)",
                  border: "1px solid var(--border)",
                  borderRadius: 8,
                  display: "grid",
                  gap: 6,
                }}
              >
                <div style={{ fontSize: "0.75rem", color: "var(--muted)" }}>Authenticator Secret (Base32)</div>
                <div className="mono" style={{ fontSize: "0.88rem", wordBreak: "break-all", color: "var(--text)" }}>
                  {mfaEnrollment.secret}
                </div>
                <div style={{ fontSize: "0.72rem", color: "var(--muted)", wordBreak: "break-all" }}>
                  URI: <span className="mono">{mfaEnrollment.otpauth_uri}</span>
                </div>
              </div>
            )}
            <div className="form-field">
              <label htmlFor="mfa-code-input">Authenticator or recovery code</label>
              <input
                id="mfa-code-input"
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="123456"
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                required
              />
            </div>
            <div style={{ display: "flex", gap: 10, justifyContent: "space-between" }}>
              <button type="button" className="btn btn-ghost" onClick={handleCancelSession}>
                Sign out
              </button>
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? "Verifying…" : "Verify"}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleLoginSubmit} style={{ display: "grid", gap: 14 }}>
            <div>
              <h1 style={{ margin: "0 0 4px", fontSize: "1.15rem" }}>Sign in</h1>
              <p style={{ margin: 0, fontSize: "0.85rem", color: "var(--muted)" }}>
                Administrator credentials are required to access ClassPulse.
              </p>
            </div>
            {error && (
              <div className="notice-banner notice-banner--error" role="alert">
                <Icon icon="lucide:alert-circle" width={15} height={15} />
                <span>{error}</span>
              </div>
            )}
            <div className="form-field">
              <label htmlFor="login-admin-id">Administrator ID</label>
              <input
                id="login-admin-id"
                name="admin_id"
                type="text"
                autoComplete="username"
                placeholder="e.g. superadmin"
                value={adminId}
                onChange={(e) => setAdminId(e.target.value)}
                disabled={submitting}
                required
              />
            </div>
            <div className="form-field">
              <label htmlFor="login-password">Password</label>
              <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={submitting}
                  style={{ paddingRight: 40, width: "100%" }}
                  required
                />
                <button
                  type="button"
                  className="btn-icon"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((v) => !v)}
                  style={{ position: "absolute", right: 8 }}
                >
                  <Icon icon={showPassword ? "lucide:eye-off" : "lucide:eye"} width={16} height={16} />
                </button>
              </div>
            </div>
            <button type="submit" className="btn btn-primary" disabled={submitting} style={{ width: "100%" }}>
              {submitting ? "Signing in…" : "Sign in"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
