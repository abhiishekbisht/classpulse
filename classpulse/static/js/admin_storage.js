import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { confirmDialog, escapeHtml, formatDateTime, promptDialog, showToast } from "./ui.js";

function fmtBytes(b) {
  const n = Number(b || 0);
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(2)} GiB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(2)} MiB`;
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KiB`;
  return `${n} B`;
}

async function reqJson(url, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (opts.method && opts.method !== "GET") {
    const csrf = await api.ensureCsrf();
    headers["X-CSRF-Token"] = csrf;
  }
  const r = await fetch(url, { credentials: "same-origin", ...opts, headers });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(data.detail || `Request failed (${r.status})`);
    err.status = r.status;
    throw err;
  }
  return data;
}

async function withReauth(fn) {
  try {
    return await fn();
  } catch (err) {
    if (err.status === 403 && String(err.message || "").toLowerCase().includes("recent")) {
      const pw = await promptDialog({
        title: "Verify Administrator Password",
        message: "Enter your password to authorize this sensitive operation.",
        label: "Password",
        inputType: "password",
        confirmText: "Verify",
      });
      if (!pw) throw new Error("Cancelled.");
      try {
        await api.reauth(pw, null);
      } catch (reauthError) {
        if (!String(reauthError.message).includes("MFA code")) throw reauthError;
        const code = await promptDialog({
          title: "Verify Multi-factor Authentication",
          message: "Enter an authenticator or recovery code.",
          label: "Code",
          inputType: "password",
          confirmText: "Verify",
        });
        if (!code) throw new Error("Cancelled.");
        await api.reauth(pw, code);
      }
      return await fn();
    }
    throw err;
  }
}

async function loadAll() {
  try {
    const [st, bk] = await Promise.all([
      reqJson("/api/admin/storage"),
      reqJson("/api/admin/backups"),
    ]);
    const warnEl = document.getElementById("cp-st-warnings");
    warnEl.innerHTML = (st.warnings || [])
      .map((w) => `<div class="notice-banner notice-banner--error" style="margin-bottom:8px;">${escapeHtml(w)}</div>`)
      .join("");

    const c = st.counts || {};
    const s = st.storage || {};
    const h = st.host_resources || {};
    const kpis = [
      ["PostgreSQL Size", fmtBytes(st.database_size_bytes)],
      ["Reclaimable Operational", fmtBytes(s.reclaimable_operational_bytes)],
      ["Uploaded Recordings", `${fmtBytes(s.recordings_bytes)} (${s.recordings_files ?? 0} files)`],
      ["Outputs & Reports", `${fmtBytes(s.outputs_bytes)} (${s.outputs_files ?? 0} files)`],
      ["External Datasets", `${fmtBytes(s.external_testing_bytes)} (${s.external_testing_files ?? 0} files)`],
      ["Sources / Processed", `${fmtBytes(s.sources_bytes)} / ${fmtBytes(s.processed_bytes)}`],
      ["Observations / Sessions", `${c.observations ?? 0} / ${c.sessions ?? 0} (${c.running_sessions ?? 0} running)`],
      ["Host Disk Free", `${fmtBytes(h.disk_free_bytes ?? st.disk_free_bytes)} / ${fmtBytes(h.disk_total_bytes ?? st.disk_total_bytes)}`],
      ["Host RAM Available", `${fmtBytes(h.ram_available_bytes)} / ${fmtBytes(h.ram_total_bytes)}`],
      ["Host Swap Used", fmtBytes(h.swap_used_bytes)],
    ];
    document.getElementById("cp-st-kpis").innerHTML = kpis
      .map(
        ([label, val]) => `
        <div class="panel" style="padding:12px 14px;">
          <div style="font-size:0.75rem;color:var(--muted);">${escapeHtml(label)}</div>
          <div class="mono" style="font-size:1.05rem;font-weight:700;margin-top:4px;">${escapeHtml(val)}</div>
        </div>`
      )
      .join("");

    document.getElementById("cp-st-tables").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Table</th><th>Live Rows</th><th>Dead Rows</th><th>Total Size</th></tr></thead>
        <tbody>
          ${(st.tables || [])
            .map(
              (t) => `<tr><td class="mono">${escapeHtml(t.table)}</td><td class="mono">${t.live_rows}</td><td class="mono">${t.dead_rows}</td><td class="mono">${escapeHtml(fmtBytes(t.total_bytes))}</td></tr>`
            )
            .join("")}
        </tbody>
      </table>`;

    const backups = bk.backups || [];
    document.getElementById("cp-st-backups").innerHTML = backups.length
      ? `<table class="data-table">
          <thead><tr><th>Filename</th><th>Created</th><th>Size</th><th>SHA-256</th><th>Verified</th></tr></thead>
          <tbody>
            ${backups
              .map(
                (b) => `<tr>
                  <td class="mono">${escapeHtml(b.filename)}</td>
                  <td class="mono">${escapeHtml(formatDateTime(b.created_at))}</td>
                  <td class="mono">${escapeHtml(fmtBytes(b.size_bytes))}</td>
                  <td class="mono" style="font-size:0.75rem;">${escapeHtml(String(b.sha256 || "").slice(0, 16))}…</td>
                  <td>${b.verified_readable ? '<span class="badge badge-success">Readable</span>' : '<span class="badge">Unchecked</span>'}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>`
      : `<div class="empty-state"><p>No database backups created yet.</p></div>`;
  } catch (err) {
    showToast(err.message || "Failed to load storage metrics.", "error");
  }
}

function selectedScopes() {
  return Array.from(document.querySelectorAll(".cp-reset-scope:checked")).map((el) => el.value);
}

async function boot() {
  const user = await initShell();
  if (!user) return;
  if (user.role !== "super_admin") {
    document.querySelector(".page-stack").innerHTML = `<div class="notice-banner notice-banner--error">Super Administrator access is required for Data &amp; Storage Management.</div>`;
    return;
  }
  await loadAll();

  document.getElementById("cp-st-refresh").addEventListener("click", loadAll);
  document.getElementById("cp-st-cleanup").addEventListener("click", async () => {
    try {
      const dry = await reqJson("/api/admin/storage/cleanup-temp?dry_run=true", { method: "POST" });
      const ok = await confirmDialog({
        title: "Clean Temporary Files",
        message: `Remove ${dry.files_affected} temporary file(s) (${fmtBytes(dry.reclaimable_bytes)})?`,
        confirmText: "Clean Now",
      });
      if (!ok) return;
      const res = await withReauth(() => reqJson("/api/admin/storage/cleanup-temp?dry_run=false", { method: "POST" }));
      showToast(`Removed ${res.removed} temporary file(s).`, "success");
      await loadAll();
    } catch (err) {
      if (err.message !== "Cancelled.") showToast(err.message || "Cleanup failed.", "error");
    }
  });

  document.getElementById("cp-st-backup").addEventListener("click", async () => {
    try {
      const res = await withReauth(() => reqJson("/api/admin/backups", { method: "POST" }));
      showToast(`Backup created: ${res.backup.filename}`, "success");
      await loadAll();
    } catch (err) {
      if (err.message !== "Cancelled.") showToast(err.message || "Backup failed.", "error");
    }
  });

  document.getElementById("cp-st-preview-reset").addEventListener("click", async () => {
    try {
      const scopes = selectedScopes();
      const prev = await reqJson("/api/admin/storage/selective-reset/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scopes }),
      });
      document.getElementById("cp-st-preview-box").innerHTML = `
        <div class="panel" style="padding:10px 12px;background:#fff;">
          <strong>Dry-Run Preview:</strong> Scopes=${escapeHtml(prev.scopes.join(", ") || "none")} ·
          Running=${prev.running_sessions} · Reclaimable=${escapeHtml(fmtBytes(prev.estimated_reclaimable_bytes))} ·
          Rows=${escapeHtml(JSON.stringify(prev.estimated_rows))}
        </div>`;
    } catch (err) {
      showToast(err.message || "Preview failed.", "error");
    }
  });

  document.getElementById("cp-st-exec-reset").addEventListener("click", async () => {
    try {
      const scopes = selectedScopes();
      if (!scopes.length) {
        showToast("Select at least one scope.", "error");
        return;
      }
      const ok = await confirmDialog({
        title: "Execute Selective Reset",
        message: `Permanently delete selected operational data (${scopes.join(", ")})? Admin accounts, classrooms, and timetables will be preserved.`,
        confirmText: "Execute Reset",
        danger: true,
      });
      if (!ok) return;
      const res = await withReauth(() =>
        reqJson("/api/admin/storage/selective-reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ scopes }),
        })
      );
      showToast(`Selective reset completed: ${res.deleted_files || 0} files (${fmtBytes(res.reclaimed_bytes)}) reclaimed.`, "success");
      await loadAll();
    } catch (err) {
      if (err.message !== "Cancelled.") showToast(err.message || "Selective reset failed.", "error");
    }
  });

  document.getElementById("cp-st-clear-all")?.addEventListener("click", async () => {
    try {
      const phrase = await promptDialog({
        title: "Clear All Analysis Data",
        message: "Deletes uploaded recordings, outputs, reports, evidence, sessions, and observations while preserving admin accounts, classrooms, timetables, models, and external datasets. Type CLEAR ALL ANALYSIS DATA to confirm.",
        label: "Confirmation Phrase",
        placeholder: "CLEAR ALL ANALYSIS DATA",
        confirmText: "Clear Now",
      });
      if (!phrase) return;
      const res = await withReauth(() =>
        reqJson("/api/admin/storage/clear-analysis-data", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ confirmation: phrase }),
        })
      );
      showToast(`Cleared ${res.deleted_files || 0} files (${fmtBytes(res.reclaimed_bytes)}).`, "success");
      await loadAll();
    } catch (err) {
      if (err.message !== "Cancelled.") showToast(err.message || "Clear all analysis data failed.", "error");
    }
  });

  document.getElementById("cp-st-factory-reset").addEventListener("click", async () => {
    try {
      const phrase = await promptDialog({
        title: "Factory Data Reset",
        message: "This will create a verified pg_dump backup and delete all operational monitoring data while preserving admins, classrooms, and timetables. Type RESET CLASSPULSE DATA to confirm.",
        label: "Confirmation Phrase",
        placeholder: "RESET CLASSPULSE DATA",
        confirmText: "Factory Reset",
      });
      if (!phrase) return;
      const res = await withReauth(() =>
        reqJson("/api/admin/storage/factory-reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ confirmation: phrase }),
        })
      );
      showToast(`Factory reset completed (backup: ${res.backup.filename}).`, "success");
      await loadAll();
    } catch (err) {
      if (err.message !== "Cancelled.") showToast(err.message || "Factory reset failed.", "error");
    }
  });
}

boot();
