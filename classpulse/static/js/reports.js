import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { escapeHtml, formatDateTime, formatDuration, promptDialog, showToast, statusBadgeHtml } from "./ui.js";

let mode = window.location.pathname.includes("/reports/history") ? "history" : "exceptions";
let reports = [];
let historyRows = [];

function currentFilters() {
  const f = {};
  const d = document.getElementById("cp-rep-date").value;
  const r = document.getElementById("cp-rep-room").value;
  const fac = document.getElementById("cp-rep-fac").value.trim();
  if (d) f.date = d;
  if (r) f.classroom_id = r;
  if (fac) f.faculty = fac;
  return f;
}

async function loadData() {
  try {
    const f = currentFilters();
    const [clsRes, repRes, histRes] = await Promise.all([
      api.listClassrooms().catch(() => ({ classrooms: [] })),
      api.listExceptionReports(f),
      api.listLectureHistory(f),
    ]);
    const roomSel = document.getElementById("cp-rep-room");
    const prev = roomSel.value;
    roomSel.innerHTML =
      `<option value="">All classrooms</option>` +
      (clsRes.classrooms || []).map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.room_code)}</option>`).join("");
    roomSel.value = prev;

    const qs = new URLSearchParams(f).toString();
    const qSuffix = qs ? `?${qs}` : "";
    const pdfBtn = document.querySelector('a[href*="consolidated.pdf"]');
    const csvBtn = document.querySelector('a[href*="consolidated.csv"]');
    if (pdfBtn) pdfBtn.href = `/api/lecture-history/consolidated.pdf${qSuffix}`;
    if (csvBtn) csvBtn.href = `/api/lecture-history/consolidated.csv${qSuffix}`;

    reports = repRes.reports || [];
    historyRows = histRes.lectures || [];
    render();
  } catch (err) {
    showToast(err?.message || "Failed to load reports.", "error");
  }
}

function render() {
  document.getElementById("cp-rep-tab-exc").className = `btn btn-sm ${mode === "exceptions" ? "btn-primary" : "btn-ghost"}`;
  document.getElementById("cp-rep-tab-hist").className = `btn btn-sm ${mode === "history" ? "btn-primary" : "btn-ghost"}`;
  const wrap = document.getElementById("cp-rep-table-wrap");

  if (mode === "exceptions") {
    if (!reports.length) {
      wrap.innerHTML = `<div class="empty-state"><p>No exception reports match the current filters.</p></div>`;
      return;
    }
    wrap.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Type</th><th>Room</th><th>Subject</th><th>Faculty</th><th>Violation</th><th>Review</th><th>Actions</th></tr></thead>
        <tbody>
          ${reports
            .map(
              (r) => `
            <tr>
              <td style="font-weight:600;">${escapeHtml(r.report_type || r.violation_code)}</td>
              <td class="mono">${escapeHtml(r.room_code || "—")}</td>
              <td>${escapeHtml(r.subject || "—")}</td>
              <td>${escapeHtml(r.assigned_faculty || "—")}</td>
              <td>${statusBadgeHtml(r.violation_code || "warning")}</td>
              <td>${statusBadgeHtml(r.review_status || "pending_review")}</td>
              <td><button type="button" class="btn btn-xs btn-primary" data-rep="${escapeHtml(r.id)}">Inspect</button></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
    wrap.querySelectorAll("[data-rep]").forEach((b) => b.addEventListener("click", () => openReport(b.dataset.rep)));
  } else {
    if (!historyRows.length) {
      wrap.innerHTML = `<div class="empty-state"><p>No lecture history records match the current filters.</p></div>`;
      return;
    }
    wrap.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Date</th><th>Room</th><th>Subject</th><th>Faculty</th><th>Status</th><th>Presence</th><th>75% Criterion</th></tr></thead>
        <tbody>
          ${historyRows
            .map(
              (h) => `
            <tr>
              <td class="mono">${escapeHtml(h.occurrence_date || "—")}</td>
              <td class="mono">${escapeHtml(h.room_code || "—")}</td>
              <td>${escapeHtml(h.subject || "—")}</td>
              <td>${escapeHtml(h.assigned_faculty || "—")}</td>
              <td>${statusBadgeHtml(h.status || "unknown")}</td>
              <td class="mono">${escapeHtml(formatDuration(h.supported_presence_seconds || 0))}</td>
              <td>${statusBadgeHtml(h.criterion_status || "PENDING")}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    `;
  }
}

async function openReport(id) {
  try {
    const res = await api.getExceptionReport(id);
    const r = res.report || res;
    document.getElementById("cp-rd-title").textContent = r.report_type || "Exception Report";
    document.getElementById("cp-rd-sub").textContent = `${r.room_code || ""} · ${r.subject || ""}`;
    const evidence = Array.isArray(r.evidence_frames) ? r.evidence_frames : [];
    document.getElementById("cp-rd-body").innerHTML = `
      <div style="display:flex;justify-content:space-between;"><span>Assigned Faculty (metadata)</span><span>${escapeHtml(r.assigned_faculty || "—")}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Scheduled Start</span><span class="mono">${escapeHtml(formatDateTime(r.scheduled_start_at))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Observed Event</span><span class="mono">${escapeHtml(formatDateTime(r.event_timestamp || r.observed_arrival_at))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Review Status</span>${statusBadgeHtml(r.review_status || "pending_review")}</div>
      <p style="margin:0;font-size:0.85rem;color:var(--text-secondary);line-height:1.5;">${escapeHtml(r.summary || r.policy_note || "Provisional model observation requiring authorized human review.")}</p>
      ${
        evidence.length
          ? `<div style="display:grid;gap:8px;">
              <strong style="font-size:0.85rem;">Saved Evidence Frames</strong>
              ${evidence
                .map(
                  (ev) => `<div style="border:1px solid var(--border);border-radius:6px;padding:8px;">
                    <div class="mono" style="font-size:0.75rem;color:var(--muted);margin-bottom:6px;">${escapeHtml(ev.source_timestamp ? `${ev.source_timestamp}s` : "")}</div>
                    ${ev.url ? `<img src="${escapeHtml(ev.url)}" alt="Evidence frame" style="width:100%;border-radius:4px;" />` : ""}
                  </div>`
                )
                .join("")}
            </div>`
          : `<div style="font-size:0.82rem;color:var(--muted);">No saved evidence frames attached.</div>`
      }
    `;
    document.getElementById("cp-rd-foot").innerHTML = `
      <div style="display:flex;gap:6px;">
        <a href="/api/exception-reports/${encodeURIComponent(id)}/download.pdf" class="btn btn-xs btn-ghost">PDF</a>
        <a href="/api/exception-reports/${encodeURIComponent(id)}/download.csv" class="btn btn-xs btn-ghost">CSV</a>
        <a href="/api/exception-reports/${encodeURIComponent(id)}/download.json" class="btn btn-xs btn-ghost">JSON</a>
      </div>
      <button type="button" class="btn btn-sm btn-primary" id="cp-rd-review-btn">Mark Reviewed</button>
    `;
    document.getElementById("cp-rd-review-btn").addEventListener("click", async () => {
      await promptDialog({
        title: "Record Human Review",
        label: "Reviewer notes",
        placeholder: "Confirmed / Dismissed — optional notes",
        confirmLabel: "Save Review",
        onSubmit: async (note) => {
          await api.reviewExceptionReport(id, { review_status: "confirmed", review_note: note });
          showToast("Report review saved.", "success");
          document.getElementById("cp-rep-drawer").style.display = "none";
          await loadData();
        },
      });
    });
    document.getElementById("cp-rep-drawer").style.display = "flex";
  } catch (err) {
    showToast(err?.message || "Failed to load report details.", "error");
  }
}

async function boot() {
  const user = await initShell();
  if (!user) return;

  document.getElementById("cp-rep-tab-exc").addEventListener("click", () => {
    mode = "exceptions";
    render();
  });
  document.getElementById("cp-rep-tab-hist").addEventListener("click", () => {
    mode = "history";
    render();
  });
  document.getElementById("cp-rep-apply").addEventListener("click", loadData);
  document.getElementById("cp-rd-close").addEventListener("click", () => (document.getElementById("cp-rep-drawer").style.display = "none"));

  await loadData();
}

boot();
