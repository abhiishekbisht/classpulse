import React, { useCallback, useEffect, useState } from "react";
import { Icon } from "@iconify/react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useFeedback } from "../components/FeedbackProvider";
import { formatDateTime } from "../components/StatusBadge";

export function AdminUsersPage() {
  const { user } = useAuth();
  const { toast, confirm, promptInput } = useFeedback();

  const [users, setUsers] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState("accounts");
  const [createOpen, setCreateOpen] = useState(false);

  const [newAdminId, setNewAdminId] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newRole, setNewRole] = useState("admin");
  const [newTempPassword, setNewTempPassword] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  const isSuperAdmin = user?.role === "super_admin";

  const loadData = useCallback(async () => {
    if (!isSuperAdmin) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [usersRes, logsRes] = await Promise.all([api.listAdminUsers(), api.listAuditLogs(100)]);
      setUsers(usersRes.users || []);
      setAuditLogs(logsRes.logs || []);
    } catch (err) {
      toast(err?.message || "Failed to load administrator directory.", "error");
    } finally {
      setLoading(false);
    }
  }, [isSuperAdmin, toast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function ensureRecentAuthOrRun(actionFn) {
    try {
      return await actionFn();
    } catch (err) {
      const msg = String(err?.message || "");
      if (msg.toLowerCase().includes("re-authentication") || msg.toLowerCase().includes("recent")) {
        const currentPw = await promptInput({
          title: "Verify your password",
          description: "Sensitive administrator changes require recent password confirmation.",
          label: "Current password",
          type: "password",
          confirmLabel: "Verify & Continue",
          onSubmit: async (pw) => {
            await api.reauth(pw, null);
          },
        });
        if (!currentPw) return null;
        return await actionFn();
      }
      throw err;
    }
  }

  async function handleCreateSubmit(e) {
    e.preventDefault();
    if (creating) return;
    setCreateError("");
    if (newTempPassword.length < 15) {
      setCreateError("Temporary password must be at least 15 characters.");
      return;
    }
    setCreating(true);
    try {
      await ensureRecentAuthOrRun(() =>
        api.createAdminUser({
          admin_id: newAdminId.trim(),
          display_name: newDisplayName.trim(),
          role: newRole,
          temporary_password: newTempPassword,
        })
      );
      toast(`Administrator ${newAdminId.trim()} created.`, "success");
      setNewAdminId("");
      setNewDisplayName("");
      setNewRole("admin");
      setNewTempPassword("");
      setCreateOpen(false);
      await loadData();
    } catch (err) {
      setCreateError(err?.message || "Could not create administrator.");
    } finally {
      setCreating(false);
    }
  }

  async function handleEditDisplayName(target) {
    await promptInput({
      title: `Edit display name (${target.admin_id})`,
      label: "Display name",
      initialValue: target.display_name,
      confirmLabel: "Save",
      onSubmit: async (val) => {
        await ensureRecentAuthOrRun(() => api.updateAdminUser(target.id, { display_name: val.trim() }));
        toast(`Updated display name for ${target.admin_id}.`, "success");
        await loadData();
      },
    });
  }

  async function handleToggleActive(target) {
    const nextActive = !target.is_active;
    await confirm({
      title: nextActive ? `Enable ${target.admin_id}?` : `Disable ${target.admin_id}?`,
      description: nextActive
        ? `Restore sign-in access for ${target.display_name} (${target.admin_id}).`
        : `Disable ${target.display_name} (${target.admin_id}) and immediately revoke all active sessions.`,
      danger: !nextActive,
      confirmLabel: nextActive ? "Enable Account" : "Disable Account",
      onConfirm: async () => {
        await ensureRecentAuthOrRun(() => api.updateAdminUser(target.id, { is_active: nextActive }));
        toast(
          nextActive ? `${target.admin_id} enabled.` : `${target.admin_id} disabled and sessions revoked.`,
          "success"
        );
        await loadData();
      },
    });
  }

  async function handleResetPassword(target) {
    await promptInput({
      title: `Reset password for ${target.admin_id}`,
      description:
        "Set a new temporary password (15–128 characters). Active sessions will be revoked and the administrator will be required to change it on next login.",
      label: "New temporary password",
      type: "password",
      confirmLabel: "Reset Password",
      onSubmit: async (pw) => {
        if (pw.length < 15) {
          throw new Error("Temporary password must be at least 15 characters.");
        }
        await ensureRecentAuthOrRun(() => api.resetAdminPassword(target.id, pw));
        toast(`Password reset for ${target.admin_id}.`, "success");
        await loadData();
      },
    });
  }

  async function handleRevokeSessions(target) {
    await confirm({
      title: `Revoke sessions for ${target.admin_id}?`,
      description: "All active sessions for this administrator will be terminated immediately.",
      danger: true,
      confirmLabel: "Revoke Sessions",
      onConfirm: async () => {
        const res = await ensureRecentAuthOrRun(() => api.revokeAdminSessions(target.id));
        toast(`Revoked ${res?.revoked_sessions ?? 0} session(s) for ${target.admin_id}.`, "success");
        await loadData();
      },
    });
  }

  if (!isSuperAdmin) {
    return (
      <div className="page-wrap">
        <div className="panel" style={{ padding: 24, maxWidth: 520 }}>
          <h1 style={{ margin: "0 0 8px", fontSize: "1.15rem" }}>Super Admin Access Required</h1>
          <p style={{ margin: 0, color: "var(--muted)", fontSize: "0.9rem" }}>
            Your account (<span className="mono">{user?.admin_id}</span>) has role{" "}
            <span className="mono">{user?.role}</span> and does not have permission to manage administrator accounts.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="page-wrap" style={{ display: "grid", gap: 16 }}>
      <div className="page-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h1 style={{ margin: 0, fontSize: "1.25rem" }}>Administrator Accounts</h1>
          <p style={{ margin: "4px 0 0", color: "var(--muted)", fontSize: "0.875rem" }}>
            Manage administrator accounts, roles, MFA status, and security audit history.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            type="button"
            className={`btn btn-sm ${activeTab === "accounts" ? "btn-primary" : "btn-ghost"}`}
            onClick={() => setActiveTab("accounts")}
          >
            Accounts ({users.length})
          </button>
          <button
            type="button"
            className={`btn btn-sm ${activeTab === "audit" ? "btn-primary" : "btn-ghost"}`}
            onClick={() => setActiveTab("audit")}
          >
            Security Audit ({auditLogs.length})
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => setCreateOpen(true)}>
            <Icon icon="lucide:user-plus" width={14} height={14} />
            <span>New Administrator</span>
          </button>
        </div>
      </div>

      {activeTab === "accounts" ? (
        <div className="panel" style={{ overflowX: "auto" }}>
          {loading ? (
            <div style={{ padding: 24, color: "var(--muted)" }}>Loading administrators…</div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Admin ID</th>
                  <th>Display Name</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>MFA</th>
                  <th>Last Login</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">{item.admin_id}</td>
                    <td>{item.display_name}</td>
                    <td>
                      <span className={`badge ${item.role === "super_admin" ? "badge-accent" : ""}`}>
                        {item.role}
                      </span>
                    </td>
                    <td>
                      <span className={`badge ${item.is_active ? "badge-success" : "badge-danger"}`}>
                        {item.is_active ? "Active" : "Disabled"}
                      </span>
                      {item.must_change_password && (
                        <span className="badge badge-warning" style={{ marginLeft: 6 }}>
                          Temp PW
                        </span>
                      )}
                    </td>
                    <td>
                      <span className={`badge ${item.mfa_enabled ? "badge-success" : ""}`}>
                        {item.mfa_enabled ? "Enabled" : "Not enrolled"}
                      </span>
                    </td>
                    <td className="mono" style={{ fontSize: "0.8rem" }}>
                      {item.last_login_at ? formatDateTime(item.last_login_at) : "Never"}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className="btn btn-xs btn-ghost"
                          onClick={() => handleEditDisplayName(item)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-xs btn-ghost"
                          onClick={() => handleResetPassword(item)}
                        >
                          Reset PW
                        </button>
                        <button
                          type="button"
                          className="btn btn-xs btn-ghost"
                          onClick={() => handleRevokeSessions(item)}
                        >
                          Revoke
                        </button>
                        <button
                          type="button"
                          className={`btn btn-xs ${item.is_active ? "btn-danger" : "btn-primary"}`}
                          onClick={() => handleToggleActive(item)}
                        >
                          {item.is_active ? "Disable" : "Enable"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : (
        <div className="panel" style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Event</th>
                <th>Actor</th>
                <th>Target</th>
                <th>Result</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {auditLogs.map((log) => (
                <tr key={log.id}>
                  <td className="mono" style={{ fontSize: "0.78rem" }}>
                    {formatDateTime(log.created_at)}
                  </td>
                  <td className="mono" style={{ fontSize: "0.8rem" }}>
                    {log.action}
                  </td>
                  <td className="mono">{log.actor_admin_id || "—"}</td>
                  <td className="mono">{log.resource_id || "—"}</td>
                  <td>
                    <span className={`badge ${log.outcome === "success" ? "badge-success" : "badge-danger"}`}>
                      {log.outcome}
                    </span>
                  </td>
                  <td className="mono" style={{ fontSize: "0.78rem" }}>
                    {log.ip_address || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {createOpen && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-admin-title"
          onClick={(e) => {
            if (e.target === e.currentTarget && !creating) setCreateOpen(false);
          }}
        >
          <form className="modal-panel" style={{ maxWidth: 460 }} onSubmit={handleCreateSubmit}>
            <div className="modal-head">
              <h2 id="create-admin-title" style={{ margin: 0, fontSize: "1rem" }}>
                Create Administrator
              </h2>
              <button
                type="button"
                className="btn-icon"
                onClick={() => setCreateOpen(false)}
                disabled={creating}
                aria-label="Close"
              >
                <Icon icon="lucide:x" width={16} height={16} />
              </button>
            </div>
            <div className="modal-body" style={{ display: "grid", gap: 12 }}>
              {createError && (
                <div className="notice-banner notice-banner--error" role="alert">
                  <Icon icon="lucide:alert-circle" width={15} height={15} />
                  <span>{createError}</span>
                </div>
              )}
              <div className="form-field">
                <label htmlFor="new-admin-id">Administrator ID</label>
                <input
                  id="new-admin-id"
                  type="text"
                  placeholder="e.g. operator_01"
                  value={newAdminId}
                  onChange={(e) => setNewAdminId(e.target.value)}
                  required
                />
              </div>
              <div className="form-field">
                <label htmlFor="new-display-name">Display Name</label>
                <input
                  id="new-display-name"
                  type="text"
                  placeholder="e.g. Academic Coordinator"
                  value={newDisplayName}
                  onChange={(e) => setNewDisplayName(e.target.value)}
                  required
                />
              </div>
              <div className="form-field">
                <label htmlFor="new-role">Role</label>
                <select id="new-role" value={newRole} onChange={(e) => setNewRole(e.target.value)}>
                  <option value="admin">admin (Operational access)</option>
                  <option value="super_admin">super_admin (Full security & user management)</option>
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="new-temp-pw">Temporary Password (min 15 characters)</label>
                <input
                  id="new-temp-pw"
                  type="password"
                  minLength={15}
                  maxLength={128}
                  value={newTempPassword}
                  onChange={(e) => setNewTempPassword(e.target.value)}
                  required
                />
              </div>
            </div>
            <div className="modal-foot">
              <button type="button" className="btn btn-ghost" onClick={() => setCreateOpen(false)} disabled={creating}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                {creating ? "Creating…" : "Create Account"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
