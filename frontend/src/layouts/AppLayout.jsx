import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Icon } from "@iconify/react";
import { AppIcon } from "../components/AppIcon";
import { Dialog, Drawer } from "../components/Drawer";
import { StatusBadge, formatDateTime } from "../components/StatusBadge";
import { useSystemStatus } from "../hooks/useSystemStatus";
import { useAuth } from "../hooks/useAuth";
import { useFeedback } from "../components/FeedbackProvider";
import { api } from "../services/api";

const NAV_ITEMS = [
  { to: "/studio", label: "Studio", icon: "video" },
  { to: "/classrooms", label: "Classrooms", icon: "building-2" },
  { to: "/timetable", label: "Timetable", icon: "calendar-clock" },
  { to: "/reports", label: "Reports", icon: "file-bar-chart-2" },
];

export function AppLayout() {
  const { health, notifications, error, refresh } = useSystemStatus();
  const { user, logout, refresh: refreshAuth } = useAuth();
  const { toast } = useFeedback();
  const navigate = useNavigate();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [changePwOpen, setChangePwOpen] = useState(false);
  const [mfaOpen, setMfaOpen] = useState(false);
  const [pwForm, setPwForm] = useState({ current: "", next: "", confirm: "" });
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState("");
  const [mfaSetupData, setMfaSetupData] = useState(null);
  const [mfaCode, setMfaCode] = useState("");
  const [mfaRecovery, setMfaRecovery] = useState(null);
  const [mfaBusy, setMfaBusy] = useState(false);
  const [mfaError, setMfaError] = useState("");
  const profileWrapRef = useRef(null);
  const location = useLocation();

  useEffect(() => {
    setProfileMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!profileMenuOpen) return undefined;
    const onDocClick = (e) => {
      if (profileWrapRef.current && !profileWrapRef.current.contains(e.target)) {
        setProfileMenuOpen(false);
      }
    };
    const onEsc = (e) => {
      if (e.key === "Escape") setProfileMenuOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onEsc);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onEsc);
    };
  }, [profileMenuOpen]);

  async function handleSignOut() {
    setProfileMenuOpen(false);
    await logout();
    toast("Signed out.", "info");
    navigate("/login", { replace: true });
  }

  async function handleChangePwSubmit(e) {
    e.preventDefault();
    if (pwBusy) return;
    setPwError("");
    if (pwForm.next.length < 15 || pwForm.next.length > 128) {
      setPwError("New password must be between 15 and 128 characters.");
      return;
    }
    if (pwForm.next !== pwForm.confirm) {
      setPwError("New password and confirmation do not match.");
      return;
    }
    setPwBusy(true);
    try {
      await api.changePassword(pwForm.current, pwForm.next);
      setPwForm({ current: "", next: "", confirm: "" });
      setChangePwOpen(false);
      toast("Password updated successfully.", "success");
    } catch (err) {
      setPwError(err?.message || "Failed to update password.");
    } finally {
      setPwBusy(false);
    }
  }

  async function openMfaDialog() {
    setProfileMenuOpen(false);
    setMfaError("");
    setMfaCode("");
    setMfaRecovery(null);
    setMfaOpen(true);
    if (!user?.mfa_enabled) {
      try {
        const res = await api.mfaEnroll();
        setMfaSetupData(res);
      } catch (err) {
        setMfaError(err?.message || "Unable to load MFA enrollment.");
      }
    } else {
      setMfaSetupData(null);
    }
  }

  async function handleMfaVerify(e) {
    e.preventDefault();
    if (mfaBusy) return;
    setMfaError("");
    setMfaBusy(true);
    try {
      const res = await api.mfaVerify(mfaCode.trim());
      setMfaCode("");
      if (Array.isArray(res.recovery_codes)) {
        setMfaRecovery(res.recovery_codes);
      } else {
        setMfaOpen(false);
      }
      await refreshAuth();
      toast("Two-factor authentication verified.", "success");
    } catch (err) {
      setMfaError(err?.message || "Verification failed.");
    } finally {
      setMfaBusy(false);
    }
  }

  const engineLabel = health
    ? `${health.status === "ready" ? "Engine ready" : health.status} (${health.requested_device || "mps"})`
    : error
    ? "Backend offline"
    : "Connecting…";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <button
            type="button"
            className="btn btn-ghost btn-icon mobile-menu-btn"
            onClick={() => setMobileNavOpen(true)}
            aria-label="Open navigation menu"
          >
            <AppIcon name="menu" size={18} />
          </button>

          <NavLink to="/studio" className="brand-link">
            <span className="brand-mark">
              <AppIcon name="scan-eye" size={16} />
            </span>
            <span>ClassPulse</span>
            <span className="brand-version">{health?.version || "1.0.0"}</span>
          </NavLink>

          <nav className="nav-links" aria-label="Primary navigation">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `nav-link ${
                    isActive ||
                    (item.to === "/reports" && location.pathname.startsWith("/lectures/"))
                      ? "active"
                      : ""
                  }`
                }
              >
                <AppIcon name={item.icon} size={15} />
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="topbar-right">
          <span
            className={`badge hide-sm ${
              health?.status === "ready" ? "badge-success" : error ? "badge-danger" : ""
            }`}
            title={health?.database ? `DB: ${health.database} (${health.database_status})` : ""}
          >
            <AppIcon name="cpu" size={12} />
            <span className="mono">{engineLabel}</span>
          </span>

          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              refresh();
              setAlertsOpen(true);
            }}
            aria-label={`Notifications (${notifications.length})`}
          >
            <AppIcon name="bell" size={14} />
            <span className="hide-sm">Alerts</span>
            <span className="mono">{notifications.length}</span>
          </button>

          <button
            type="button"
            className="btn btn-ghost btn-sm btn-icon"
            onClick={() => setAboutOpen(true)}
            aria-label="About ClassPulse"
            title="System information"
          >
            <AppIcon name="info" size={15} />
          </button>

          {user && (
            <div className="profile-menu-wrap" ref={profileWrapRef}>
              <button
                type="button"
                className="btn btn-sm"
                aria-haspopup="menu"
                aria-expanded={profileMenuOpen}
                onClick={() => setProfileMenuOpen((v) => !v)}
              >
                <Icon icon="lucide:shield-check" width={14} height={14} />
                <span className="mono">{user.admin_id}</span>
                <Icon icon="lucide:chevron-down" width={13} height={13} />
              </button>

              {profileMenuOpen && (
                <div className="profile-dropdown" role="menu">
                  <div style={{ padding: "8px 10px", borderBottom: "1px solid var(--border)" }}>
                    <div style={{ fontWeight: 600, fontSize: "0.85rem" }}>{user.display_name}</div>
                    <div className="mono" style={{ fontSize: "0.75rem", color: "var(--muted)" }}>
                      {user.admin_id} · {user.role}
                    </div>
                  </div>
                  {user.role === "super_admin" && (
                    <button
                      type="button"
                      className="profile-menu-item"
                      role="menuitem"
                      onClick={() => {
                        setProfileMenuOpen(false);
                        navigate("/admin/users");
                      }}
                    >
                      <Icon icon="lucide:users" width={14} height={14} />
                      <span>Manage Administrators</span>
                    </button>
                  )}
                  <button
                    type="button"
                    className="profile-menu-item"
                    role="menuitem"
                    onClick={() => {
                      setProfileMenuOpen(false);
                      setPwError("");
                      setChangePwOpen(true);
                    }}
                  >
                    <Icon icon="lucide:key-round" width={14} height={14} />
                    <span>Change Password</span>
                  </button>
                  <button
                    type="button"
                    className="profile-menu-item"
                    role="menuitem"
                    onClick={openMfaDialog}
                  >
                    <Icon icon="lucide:smartphone" width={14} height={14} />
                    <span>Security &amp; MFA ({user.mfa_enabled ? "On" : "Off"})</span>
                  </button>
                  <button
                    type="button"
                    className="profile-menu-item profile-menu-item--danger"
                    role="menuitem"
                    onClick={handleSignOut}
                  >
                    <Icon icon="lucide:log-out" width={14} height={14} />
                    <span>Sign out</span>
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </header>

      <main className="main-container">
        <Outlet />
      </main>

      {/* Mobile Navigation Drawer */}
      <Drawer
        open={mobileNavOpen}
        onClose={() => setMobileNavOpen(false)}
        title="Navigation"
        subtitle={`ClassPulse ${health?.version || "1.0.0"}`}
        width="min(300px, 85vw)"
        side="left"
      >
        <nav style={{ display: "flex", flexDirection: "column", gap: 6 }} aria-label="Mobile navigation">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileNavOpen(false)}
              className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
            >
              <AppIcon name={item.icon} size={16} />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <div style={{ marginTop: "auto", paddingTop: 16, borderTop: "1px solid var(--border-subtle)" }}>
          <div style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 6 }}>
            System Status
          </div>
          <StatusBadge
            status={health?.status === "ready" ? "ready" : error ? "error" : "pending"}
            label={engineLabel}
          />
        </div>
      </Drawer>

      {/* Notifications Drawer */}
      <Drawer
        open={alertsOpen}
        onClose={() => setAlertsOpen(false)}
        title="Notifications"
        subtitle="Provisional exceptions, camera interruptions, and system events"
      >
        {notifications.length === 0 ? (
          <div className="empty-state">
            <AppIcon name="bell-off" size={24} />
            <p>No active alerts.</p>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {notifications.map((n, idx) => (
              <div
                key={n.id || idx}
                style={{
                  padding: 12,
                  borderRadius: "var(--radius-sm)",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-inset)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                  <strong style={{ fontSize: 13 }}>{n.title || n.event_type || "Alert"}</strong>
                  <StatusBadge status={n.severity || n.status || "warning"} />
                </div>
                <p style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                  {n.message || n.summary || "Review required in Reports."}
                </p>
                <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  {formatDateTime(n.created_at || n.timestamp)}
                </span>
              </div>
            ))}
          </div>
        )}
      </Drawer>

      {/* About / System Dialog */}
      <Dialog
        open={aboutOpen}
        onClose={() => setAboutOpen(false)}
        title="ClassPulse 1.0.0"
        subtitle="Classroom Computer-Vision Monitoring & Punctuality Intelligence"
        maxWidth="480px"
      >
        <div style={{ display: "grid", gap: 10, fontSize: 13 }}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span style={{ color: "var(--text-secondary)" }}>Vision Pipeline</span>
            <span className="mono">{health?.profile || "hybrid_g"} · E02 + YOLO11n + ByteTrack</span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span style={{ color: "var(--text-secondary)" }}>Selected Model</span>
            <span className="mono">{health?.selected_model || "teacher_yolo11n_E02_recovered_v1"}</span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span style={{ color: "var(--text-secondary)" }}>Database</span>
            <span className="mono">
              {health?.database || "PostgreSQL"} ({health?.database_status || "unknown"})
            </span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span style={{ color: "var(--text-secondary)" }}>Compute Device</span>
            <span className="mono">{health?.requested_device || "mps"}</span>
          </div>
          <p style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 6, lineHeight: 1.5 }}>
            Model detections and punctuality flags are provisional observations requiring authorized
            human review. Timetable faculty names are metadata only and do not represent
            biometric or facial identity verification.
          </p>
        </div>
      </Dialog>

      {/* Change Password Dialog */}
      <Dialog
        open={changePwOpen}
        onClose={() => !pwBusy && setChangePwOpen(false)}
        title="Change Password"
        subtitle="Use a strong password between 15 and 128 characters."
        maxWidth="440px"
      >
        <form onSubmit={handleChangePwSubmit} style={{ display: "grid", gap: 12 }}>
          {pwError && (
            <div className="notice-banner notice-banner--error" role="alert">
              <span>{pwError}</span>
            </div>
          )}
          <div className="form-field">
            <label htmlFor="prof-cur-pw">Current password</label>
            <input
              id="prof-cur-pw"
              type="password"
              value={pwForm.current}
              onChange={(e) => setPwForm((p) => ({ ...p, current: e.target.value }))}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="prof-new-pw">New password</label>
            <input
              id="prof-new-pw"
              type="password"
              minLength={15}
              maxLength={128}
              value={pwForm.next}
              onChange={(e) => setPwForm((p) => ({ ...p, next: e.target.value }))}
              required
            />
          </div>
          <div className="form-field">
            <label htmlFor="prof-conf-pw">Confirm new password</label>
            <input
              id="prof-conf-pw"
              type="password"
              minLength={15}
              maxLength={128}
              value={pwForm.confirm}
              onChange={(e) => setPwForm((p) => ({ ...p, confirm: e.target.value }))}
              required
            />
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 4 }}>
            <button type="button" className="btn btn-ghost" onClick={() => setChangePwOpen(false)} disabled={pwBusy}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={pwBusy}>
              {pwBusy ? "Saving…" : "Update Password"}
            </button>
          </div>
        </form>
      </Dialog>

      {/* MFA Settings Dialog */}
      <Dialog
        open={mfaOpen}
        onClose={() => !mfaBusy && setMfaOpen(false)}
        title="Two-Factor Authentication (TOTP)"
        subtitle={user?.mfa_enabled ? "MFA is currently active on your account." : "Enroll an authenticator app."}
        maxWidth="460px"
      >
        {mfaRecovery ? (
          <div style={{ display: "grid", gap: 12 }}>
            <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)" }}>
              Save these single-use recovery codes securely. They will not be shown again.
            </p>
            <div className="mono" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, fontSize: 13 }}>
              {mfaRecovery.map((c) => (
                <div key={c}>{c}</div>
              ))}
            </div>
            <button type="button" className="btn btn-primary" onClick={() => setMfaOpen(false)}>
              Done
            </button>
          </div>
        ) : user?.mfa_enabled ? (
          <div style={{ display: "grid", gap: 10, fontSize: 13 }}>
            <p style={{ margin: 0 }}>
              TOTP MFA is enabled for <span className="mono">{user.admin_id}</span>.
              {user.role === "super_admin"
                ? " Two-factor authentication is mandatory for Super Admin accounts."
                : ""}
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-primary" onClick={() => setMfaOpen(false)}>
                Close
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleMfaVerify} style={{ display: "grid", gap: 12 }}>
            {mfaError && (
              <div className="notice-banner notice-banner--error" role="alert">
                <span>{mfaError}</span>
              </div>
            )}
            {mfaSetupData && (
              <div style={{ padding: 10, borderRadius: 8, border: "1px solid var(--border)", fontSize: 12 }}>
                <div style={{ color: "var(--muted)", marginBottom: 4 }}>Base32 Secret</div>
                <div className="mono" style={{ wordBreak: "break-all" }}>{mfaSetupData.secret}</div>
              </div>
            )}
            <div className="form-field">
              <label htmlFor="prof-mfa-code">6-digit authenticator code</label>
              <input
                id="prof-mfa-code"
                type="text"
                inputMode="numeric"
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                placeholder="123456"
                required
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn btn-ghost" onClick={() => setMfaOpen(false)} disabled={mfaBusy}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={mfaBusy}>
                {mfaBusy ? "Verifying…" : "Enable MFA"}
              </button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  );
}
