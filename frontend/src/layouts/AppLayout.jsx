import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { AppIcon } from "../components/AppIcon";
import { Dialog, Drawer } from "../components/Drawer";
import { StatusBadge, formatDateTime } from "../components/StatusBadge";
import { useSystemStatus } from "../hooks/useSystemStatus";

const NAV_ITEMS = [
  { to: "/studio", label: "Studio", icon: "video" },
  { to: "/classrooms", label: "Classrooms", icon: "building-2" },
  { to: "/timetable", label: "Timetable", icon: "calendar-clock" },
  { to: "/reports", label: "Reports", icon: "file-bar-chart-2" },
];

export function AppLayout() {
  const { health, notifications, error, refresh } = useSystemStatus();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);
  const location = useLocation();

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
    </div>
  );
}
