import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { confirmDialog, escapeHtml, formatDateTime, promptDialog, showToast } from "./ui.js";

let users = [];
let auditLogs = [];
let activeTab = "accounts";
let currentUser = null;
let evaluationMode = false;

async function ensureRecentAuth(fn) {
  try {
    return await fn();
  } catch (err) {
    const msg = String(err?.message || "").toLowerCase();
    if (msg.includes("re-authentication") || msg.includes("recent")) {
      const ok = await promptDialog({
        title: "Verify your password",
        description: "Sensitive administrator changes require recent password confirmation.",
        label: "Current password",
        type: "password",
        confirmLabel: "Verify & Continue",
        onSubmit: async (pw) => {
          await api.reauth(pw, null);
        },
      });
      if (!ok) return null;
      return await fn();
    }
    throw err;
  }
}

async function loadData() {
  const content = document.getElementById("cp-admin-content");
  if (currentUser?.role !== "super_admin") {
    content.innerHTML = `
      <h2 style="margin:0 0 8px;font-size:1.1rem;">Super Admin Access Required</h2>
      <p style="margin:0;color:var(--muted);">Your account (<span class="mono">${escapeHtml(currentUser?.admin_id)}</span>) has role <span class="mono">${escapeHtml(currentUser?.role)}</span> and cannot manage administrators.</p>
    `;
    return;
  }
  try {
    const [uRes, lRes] = await Promise.all([api.listAdminUsers(), api.listAuditLogs(100)]);
    users = uRes.users || [];
    auditLogs = lRes.logs || [];
    document.getElementById("cp-accounts-count").textContent = String(users.length);
    document.getElementById("cp-audit-count").textContent = String(auditLogs.length);
    render();
  } catch (err) {
    showToast(err?.message || "Failed to load administrator directory.", "error");
  }
}

function render() {
  const content = document.getElementById("cp-admin-content");
  document.getElementById("cp-tab-accounts").className = `btn btn-sm ${activeTab === "accounts" ? "btn-primary" : "btn-ghost"}`;
  document.getElementById("cp-tab-audit").className = `btn btn-sm ${activeTab === "audit" ? "btn-primary" : "btn-ghost"}`;

  if (activeTab === "accounts") {
    content.innerHTML = `
      <table class="data-table">
        <thead>
          <tr><th>Admin ID</th><th>Display Name</th><th>Role</th><th>Status</th>${evaluationMode ? "" : "<th>MFA</th>"}<th>Last Login</th><th>Actions</th></tr>
        </thead>
        <tbody>
          ${users
            .map(
              (u) => `
            <tr>
              <td class="mono">${escapeHtml(u.admin_id)}</td>
              <td>${escapeHtml(u.display_name)}</td>
              <td><span class="badge ${u.role === "super_admin" ? "badge-accent" : ""}">${escapeHtml(u.role)}</span></td>
              <td>
                <span class="badge ${u.is_active ? "badge-success" : "badge-danger"}">${u.is_active ? "Active" : "Disabled"}</span>
                ${!evaluationMode && u.must_change_password ? `<span class="badge badge-warning" style="margin-left:6px;">Temp PW</span>` : ""}
              </td>
              ${evaluationMode ? "" : `<td><span class="badge ${u.mfa_enabled ? "badge-success" : ""}">${u.mfa_enabled ? "Enabled" : "Not enrolled"}</span></td>`}
              <td class="mono" style="font-size:0.8rem;">${u.last_login_at ? escapeHtml(formatDateTime(u.last_login_at)) : "Never"}</td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button type="button" class="btn btn-xs btn-ghost" data-act="edit" data-id="${escapeHtml(u.id)}">Edit</button>
                  <button type="button" class="btn btn-xs btn-ghost" data-act="reset" data-id="${escapeHtml(u.id)}">Reset PW</button>
                  <button type="button" class="btn btn-xs btn-ghost" data-act="revoke" data-id="${escapeHtml(u.id)}">Revoke</button>
                  <button type="button" class="btn btn-xs ${u.is_active ? "btn-danger" : "btn-primary"}" data-act="toggle" data-id="${escapeHtml(u.id)}">${u.is_active ? "Disable" : "Enable"}</button>
                </div>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
    content.querySelectorAll("[data-act]").forEach((btn) => {
      btn.addEventListener("click", () => handleRowAction(btn.dataset.act, btn.dataset.id));
    });
  } else {
    content.innerHTML = `
      <table class="data-table">
        <thead>
          <tr><th>Time</th><th>Event</th><th>Actor</th><th>Target</th><th>Result</th><th>IP</th></tr>
        </thead>
        <tbody>
          ${auditLogs
            .map(
              (log) => `
            <tr>
              <td class="mono" style="font-size:0.78rem;">${escapeHtml(formatDateTime(log.created_at))}</td>
              <td class="mono" style="font-size:0.8rem;">${escapeHtml(log.action)}</td>
              <td class="mono">${escapeHtml(log.actor_admin_id || "—")}</td>
              <td class="mono">${escapeHtml(log.resource_id || "—")}</td>
              <td><span class="badge ${log.outcome === "success" ? "badge-success" : "badge-danger"}">${escapeHtml(log.outcome)}</span></td>
              <td class="mono" style="font-size:0.78rem;">${escapeHtml(log.ip_address || "—")}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
  }
}

async function handleRowAction(act, id) {
  const target = users.find((u) => String(u.id) === String(id));
  if (!target) return;
  if (act === "edit") {
    await promptDialog({
      title: `Edit display name (${target.admin_id})`,
      label: "Display name",
      initialValue: target.display_name,
      confirmLabel: "Save",
      onSubmit: async (val) => {
        await ensureRecentAuth(() => api.updateAdminUser(target.id, { display_name: val.trim() }));
        showToast(`Updated display name for ${target.admin_id}.`, "success");
        await loadData();
      },
    });
  } else if (act === "reset") {
    const minLen = evaluationMode ? 8 : 15;
    await promptDialog({
      title: `Reset password for ${target.admin_id}`,
      description: `Set a new password (${minLen}–128 characters). Active sessions will be revoked.`,
      label: "New password",
      type: "password",
      confirmLabel: "Reset Password",
      onSubmit: async (pw) => {
        if (pw.length < minLen) throw new Error(`Password must be at least ${minLen} characters.`);
        await ensureRecentAuth(() => api.resetAdminPassword(target.id, pw));
        showToast(`Password reset for ${target.admin_id}.`, "success");
        await loadData();
      },
    });
  } else if (act === "revoke") {
    await confirmDialog({
      title: `Revoke sessions for ${target.admin_id}?`,
      description: "All active sessions for this administrator will be terminated immediately.",
      danger: true,
      confirmLabel: "Revoke Sessions",
      onConfirm: async () => {
        const res = await ensureRecentAuth(() => api.revokeAdminSessions(target.id));
        showToast(`Revoked ${res?.revoked_sessions ?? 0} session(s) for ${target.admin_id}.`, "success");
        await loadData();
      },
    });
  } else if (act === "toggle") {
    const nextActive = !target.is_active;
    await confirmDialog({
      title: nextActive ? `Enable ${target.admin_id}?` : `Disable ${target.admin_id}?`,
      description: nextActive
        ? `Restore sign-in access for ${target.display_name}.`
        : `Disable ${target.display_name} and immediately revoke all active sessions.`,
      danger: !nextActive,
      confirmLabel: nextActive ? "Enable Account" : "Disable Account",
      onConfirm: async () => {
        await ensureRecentAuth(() => api.updateAdminUser(target.id, { is_active: nextActive }));
        showToast(`${target.admin_id} ${nextActive ? "enabled" : "disabled"}.`, "success");
        await loadData();
      },
    });
  }
}

async function boot() {
  currentUser = await initShell();
  if (!currentUser) return;
  try {
    const me = await api.me();
    evaluationMode = Boolean(me?.evaluation_mode);
  } catch {
    evaluationMode = false;
  }
  const pwLbl = document.getElementById("cp-ca-pw-label");
  if (pwLbl) {
    pwLbl.textContent = evaluationMode ? "Password (min 8 characters)" : "Temporary Password (min 15 characters)";
  }

  document.getElementById("cp-tab-accounts").addEventListener("click", () => {
    activeTab = "accounts";
    render();
  });
  document.getElementById("cp-tab-audit").addEventListener("click", () => {
    activeTab = "audit";
    render();
  });

  const modal = document.getElementById("cp-create-admin-modal");
  const form = document.getElementById("cp-create-admin-form");
  const errEl = document.getElementById("cp-ca-err");
  document.getElementById("cp-new-admin-btn").addEventListener("click", () => {
    errEl.style.display = "none";
    modal.style.display = "flex";
  });
  document.getElementById("cp-ca-close").addEventListener("click", () => (modal.style.display = "none"));
  document.getElementById("cp-ca-cancel").addEventListener("click", () => (modal.style.display = "none"));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errEl.style.display = "none";
    const admin_id = document.getElementById("new-admin-id").value.trim();
    const display_name = document.getElementById("new-display-name").value.trim();
    const role = document.getElementById("new-role").value;
    const temporary_password = document.getElementById("new-temp-pw").value;
    const minLen = evaluationMode ? 8 : 15;
    if (temporary_password.length < minLen) {
      errEl.textContent = `Password must be at least ${minLen} characters.`;
      errEl.style.display = "flex";
      return;
    }
    try {
      await ensureRecentAuth(() => api.createAdminUser({ admin_id, display_name, role, temporary_password }));
      form.reset();
      modal.style.display = "none";
      showToast(`Administrator ${admin_id} created.`, "success");
      await loadData();
    } catch (err) {
      errEl.textContent = err?.message || "Could not create administrator.";
      errEl.style.display = "flex";
    }
  });

  await loadData();
}

boot();
