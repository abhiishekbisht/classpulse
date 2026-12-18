import { api } from "./api.js";
import { escapeHtml, formatDateTime, showToast, statusBadgeHtml } from "./ui.js";

let currentUser = null;
let isDemoMode = false;
let currentHealth = null;
let currentNotifications = [];

export async function initShell() {
  try {
    await api.ensureCsrf();
    const me = await api.me();
    isDemoMode = Boolean(me?.demo_mode || me?.user?.role === "demo");
    if (!me?.fully_authenticated || !me?.user) {
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.replace(`/login?next=${next}`);
      return null;
    }
    currentUser = me.user;
  } catch {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.replace(`/login?next=${next}`);
    return null;
  }

  bindTopbarEvents();
  if (!isDemoMode) {
    renderProfile();
  }
  await refreshSystemStatus();
  window.setInterval(refreshSystemStatus, 15000);
  return currentUser;
}

export function getCurrentUser() {
  return currentUser;
}

function renderProfile() {
  const wrap = document.getElementById("cp-profile-wrap");
  if (!wrap || !currentUser || isDemoMode) return;
  wrap.style.display = "block";
  document.getElementById("cp-profile-id").textContent = currentUser.admin_id;
  document.getElementById("cp-profile-name").textContent = currentUser.display_name;
  document.getElementById("cp-profile-role").textContent = `${currentUser.admin_id} · ${currentUser.role}`;
  document.getElementById("cp-mfa-state").textContent = currentUser.mfa_enabled ? "On" : "Off";
  const manageLink = document.getElementById("cp-manage-admins-link");
  if (manageLink) {
    manageLink.style.display = currentUser.role === "super_admin" ? "flex" : "none";
  }
  const storageLink = document.getElementById("cp-manage-storage-link");
  if (storageLink) {
    storageLink.style.display = currentUser.role === "super_admin" ? "flex" : "none";
  }
}

export async function refreshSystemStatus() {
  try {
    const [health, notif] = await Promise.all([
      api.health().catch(() => null),
      api.listNotifications().catch(() => ({ notifications: [] })),
    ]);
    currentHealth = health;
    currentNotifications = notif?.notifications || [];
    const badge = document.getElementById("cp-engine-badge");
    const label = document.getElementById("cp-engine-label");
    if (badge && label) {
      if (health) {
        badge.className = `badge hide-sm ${health.status === "ready" ? "badge-success" : ""}`;
        label.textContent = `${health.status === "ready" ? "Engine ready" : health.status} · ${(health.requested_device || "mps").toUpperCase()}`;
      } else {
        badge.className = "badge hide-sm badge-danger";
        label.textContent = "Backend offline";
      }
    }
    const countEl = document.getElementById("cp-alerts-count");
    if (countEl) countEl.textContent = String(currentNotifications.length);
  } catch {
    // ignore background poll error
  }
}

function bindTopbarEvents() {
  const mobileDrawer = document.getElementById("cp-mobile-drawer");
  document.getElementById("cp-mobile-menu-btn")?.addEventListener("click", () => {
    mobileDrawer.style.display = "flex";
  });
  document.getElementById("cp-mobile-close")?.addEventListener("click", () => {
    mobileDrawer.style.display = "none";
  });
  mobileDrawer?.addEventListener("click", (e) => {
    if (e.target === mobileDrawer) mobileDrawer.style.display = "none";
  });

  const alertsDrawer = document.getElementById("cp-alerts-drawer");
  document.getElementById("cp-alerts-btn")?.addEventListener("click", async () => {
    await refreshSystemStatus();
    const body = document.getElementById("cp-alerts-body");
    if (!currentNotifications.length) {
      body.innerHTML = `<div class="empty-state"><p>No active alerts.</p></div>`;
    } else {
      body.innerHTML = currentNotifications
        .map(
          (n) => `
          <div style="padding:12px;border-radius:var(--radius-md);border:1px solid var(--border-subtle);background:var(--bg-inset);margin-bottom:10px;display:grid;gap:6px;">
            <div style="display:flex;justify-content:space-between;gap:8px;">
              <strong style="font-size:0.88rem;">${escapeHtml(n.title || n.event_type || "Alert")}</strong>
              ${statusBadgeHtml(n.severity || n.lifecycle || n.status || "warning")}
            </div>
            <p style="font-size:0.82rem;color:var(--text-secondary);margin:0;">${escapeHtml(n.detail || n.message || n.summary || "Review required in Reports.")}</p>
            <span class="num" style="font-size:0.75rem;color:var(--muted);">${escapeHtml(formatDateTime(n.at || n.created_at || n.timestamp))}</span>
          </div>`
        )
        .join("");
    }
    alertsDrawer.style.display = "flex";
  });
  document.getElementById("cp-alerts-close")?.addEventListener("click", () => {
    alertsDrawer.style.display = "none";
  });
  alertsDrawer?.addEventListener("click", (e) => {
    if (e.target === alertsDrawer) alertsDrawer.style.display = "none";
  });

  const aboutModal = document.getElementById("cp-about-modal");
  document.getElementById("cp-about-btn")?.addEventListener("click", async () => {
    const h = currentHealth || {};
    let sys = null;
    try {
      const r = await fetch("/api/system-info", { credentials: "same-origin" });
      if (r.ok) sys = await r.json();
    } catch {}
    const inf = sys?.inference || {};
    const e02 = sys?.e02_model || {};
    const ops = sys?.operations;
    document.getElementById("cp-about-body").innerHTML = `
      <div style="display:flex;justify-content:space-between;"><span style="color:var(--muted);">Build / Git Commit</span><span class="mono">${escapeHtml(sys?.git_commit || "—")} (${escapeHtml(sys?.env || "development")})</span></div>
      <div style="display:flex;justify-content:space-between;"><span style="color:var(--muted);">Vision Pipeline</span><span class="mono">${escapeHtml(sys?.model_profile || h.profile || "hybrid_g3")} (${escapeHtml(sys?.role_mode || h.role_mode || "adaptive_v3")}) · E02 + YOLO11n + ByteTrack</span></div>
      <div style="display:flex;justify-content:space-between;"><span style="color:var(--muted);">Selected Model</span><span class="mono">${escapeHtml(e02.version || h.selected_model || "teacher_yolo11n_E02_recovered_v1")}</span></div>
      <div style="display:flex;justify-content:space-between;"><span style="color:var(--muted);">Model SHA-256</span><span class="mono" style="font-size:0.72rem;">${escapeHtml(String(e02.sha256 || h.checkpoint_sha256 || "").slice(0, 16))}…</span></div>
      <div style="display:flex;justify-content:space-between;"><span style="color:var(--muted);">Inference Config</span><span class="mono">${escapeHtml(String(inf.imgsz || 640))}px · ${escapeHtml(String(inf.sampling_fps || 5))} FPS · NMS ${escapeHtml(String(inf.nms_iou ?? 0.5))} · ${escapeHtml(String(inf.device || h.requested_device || "mps"))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span style="color:var(--muted);">Database</span><span class="mono">${escapeHtml(sys?.database || h.database || "PostgreSQL")} (${escapeHtml(h.database_status || "unknown")})</span></div>
      ${ops ? `<div>Camera connection ${escapeHtml(ops.camera_connection_state)} · ${ops.configured_cameras} configured</div>
      <div>${ops.scheduled_occurrence_id ? "Scheduled monitoring active" : "No active scheduled monitoring"} · ${ops.upcoming_24h} lectures in the next 24 hours</div>
      <div>${(ops.free_bytes / 2 ** 30).toFixed(1)} GiB free · ${(ops.upload_min_free_bytes / 2 ** 30).toFixed(1)} GiB upload reserve</div>` : ""}
      <p style="font-size:0.82rem;color:var(--muted);margin-top:6px;line-height:1.5;">
        Model detections and punctuality flags are provisional observations requiring authorized human review. Timetable faculty names are metadata only and do not represent biometric or facial identity verification.
      </p>
    `;
    aboutModal.style.display = "flex";
  });
  document.getElementById("cp-about-close")?.addEventListener("click", () => {
    aboutModal.style.display = "none";
  });

  if (isDemoMode) return;

  const profileBtn = document.getElementById("cp-profile-btn");
  const profileDrop = document.getElementById("cp-profile-dropdown");
  const profileWrap = document.getElementById("cp-profile-wrap");
  profileBtn?.addEventListener("click", () => {
    const open = profileDrop.style.display !== "none";
    profileDrop.style.display = open ? "none" : "block";
    profileBtn.setAttribute("aria-expanded", String(!open));
  });
  document.addEventListener("mousedown", (e) => {
    if (profileWrap && !profileWrap.contains(e.target)) {
      profileDrop.style.display = "none";
      profileBtn?.setAttribute("aria-expanded", "false");
    }
  });

  document.getElementById("cp-signout-btn")?.addEventListener("click", async () => {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    window.location.replace("/login");
  });

  const pwModal = document.getElementById("cp-pw-modal");
  const pwForm = document.getElementById("cp-pw-form");
  const pwErr = document.getElementById("cp-pw-err");
  document.getElementById("cp-open-pw-btn")?.addEventListener("click", () => {
    profileDrop.style.display = "none";
    pwErr.style.display = "none";
    pwModal.style.display = "flex";
  });
  document.getElementById("cp-pw-close")?.addEventListener("click", () => (pwModal.style.display = "none"));
  document.getElementById("cp-pw-cancel")?.addEventListener("click", () => (pwModal.style.display = "none"));
  pwForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    pwErr.style.display = "none";
    const cur = document.getElementById("cp-cur-pw").value;
    const nxt = document.getElementById("cp-new-pw").value;
    const conf = document.getElementById("cp-conf-pw").value;
    if (nxt.length < 15 || nxt.length > 128) {
      pwErr.textContent = "New password must be between 15 and 128 characters.";
      pwErr.style.display = "flex";
      return;
    }
    if (nxt !== conf) {
      pwErr.textContent = "New password and confirmation do not match.";
      pwErr.style.display = "flex";
      return;
    }
    try {
      await api.changePassword(cur, nxt);
      pwForm.reset();
      pwModal.style.display = "none";
      showToast("Password updated successfully.", "success");
    } catch (err) {
      pwErr.textContent = err?.message || "Failed to update password.";
      pwErr.style.display = "flex";
    }
  });

  const mfaModal = document.getElementById("cp-mfa-modal");
  document.getElementById("cp-open-mfa-btn")?.addEventListener("click", async () => {
    profileDrop.style.display = "none";
    const body = document.getElementById("cp-mfa-body");
    mfaModal.style.display = "flex";
    if (currentUser?.mfa_enabled) {
      body.innerHTML = `
        <p style="margin:0;font-size:0.88rem;">TOTP MFA is enabled for <span class="mono">${escapeHtml(currentUser.admin_id)}</span>.</p>
        <div style="display:flex;justify-content:flex-end;">
          <button type="button" class="btn btn-primary" id="cp-mfa-done">Close</button>
        </div>
      `;
      document.getElementById("cp-mfa-done").addEventListener("click", () => (mfaModal.style.display = "none"));
      return;
    }
    try {
      const enroll = await api.mfaEnroll();
      body.innerHTML = `
        <div style="padding:10px;border-radius:var(--radius-md);border:1px solid var(--border);font-size:0.8rem;">
          <div style="color:var(--muted);margin-bottom:4px;">Base32 Secret</div>
          <div class="mono" style="word-break:break-all;">${escapeHtml(enroll.secret)}</div>
        </div>
        <form id="cp-mfa-enroll-form" style="display:grid;gap:12px;">
          <div class="notice-banner notice-banner--error" id="cp-mfa-err" style="display:none;" role="alert"></div>
          <div class="form-field"><label for="cp-mfa-code-in">6-digit authenticator code</label><input id="cp-mfa-code-in" type="text" inputmode="numeric" placeholder="123456" required /></div>
          <div style="display:flex;justify-content:flex-end;gap:8px;">
            <button type="button" class="btn btn-ghost" id="cp-mfa-cancel">Cancel</button>
            <button type="submit" class="btn btn-primary">Enable MFA</button>
          </div>
        </form>
      `;
      document.getElementById("cp-mfa-cancel").addEventListener("click", () => (mfaModal.style.display = "none"));
      document.getElementById("cp-mfa-enroll-form").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const errEl = document.getElementById("cp-mfa-err");
        errEl.style.display = "none";
        try {
          const res = await api.mfaVerify(document.getElementById("cp-mfa-code-in").value.trim());
          currentUser.mfa_enabled = true;
          renderProfile();
          showToast("Two-factor authentication verified.", "success");
          if (Array.isArray(res.recovery_codes)) {
            body.innerHTML = `
              <p style="margin:0;font-size:0.86rem;color:var(--muted);">Save these single-use recovery codes securely. They will not be shown again.</p>
              <div class="mono" style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
                ${res.recovery_codes.map((c) => `<div>${escapeHtml(c)}</div>`).join("")}
              </div>
              <button type="button" class="btn btn-primary" id="cp-mfa-done">Done</button>
            `;
            document.getElementById("cp-mfa-done").addEventListener("click", () => (mfaModal.style.display = "none"));
          } else {
            mfaModal.style.display = "none";
          }
        } catch (err) {
          errEl.textContent = err?.message || "Verification failed.";
          errEl.style.display = "flex";
        }
      });
    } catch (err) {
      body.innerHTML = `<div class="notice-banner notice-banner--error">${escapeHtml(err?.message || "Unable to load MFA enrollment.")}</div>`;
    }
  });
  document.getElementById("cp-mfa-close")?.addEventListener("click", () => (mfaModal.style.display = "none"));
}
