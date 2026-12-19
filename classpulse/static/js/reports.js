import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { escapeHtml, formatDateTime, formatDuration, promptDialog, showToast, statusBadgeHtml } from "./ui.js";

let mode = window.location.pathname.includes("/reports/history") ? "history" : "class_start";
let classStartReports = [];
let earlyEndReports = [];
let reports = [];
let historyRows = [];
let videoSessions = [];
let videoSessionsTotal = 0;
let videoSearch = "";
let reportSearchTimer;

function currentFilters() {
  const f = {};
  const d = document.getElementById("cp-rep-date").value;
  const r = document.getElementById("cp-rep-room").value;
  const p = (document.getElementById("cp-rep-period")?.value || "").trim();
  const fac = document.getElementById("cp-rep-fac").value.trim();
  const st = document.getElementById("cp-rep-status")?.value || "";
  if (d) f.date = d;
  if (r) f.classroom_id = r;
  if (p) f.period = p;
  if (fac) f.faculty = fac;
  if (st) f.status = st;
  return f;
}

function matchesCardFilters(item, f) {
  if (f.period && !String(item.subject || item.period || "").toLowerCase().includes(f.period.toLowerCase())) return false;
  if (f.status) {
    const st = String(item.status || "").toLowerCase();
    const rev = String(item.review_status || "").toLowerCase();
    if (!st.includes(f.status.toLowerCase()) && rev !== f.status.toLowerCase()) return false;
  }
  return true;
}

async function openCanonicalCard(kind, id) {
  const wrap = document.getElementById("cp-rep-detail-wrap");
  const cardEl = document.getElementById("cp-rep-detail-card");
  if (!wrap || !cardEl) return;
  wrap.style.display = "block";
  cardEl.textContent = "Loading report card…";
  try {
    const res = await fetch(`/api/reports/${kind}/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    if (window.ClassPulseReports) {
      if (kind === "class-start") window.ClassPulseReports.classStart(cardEl, payload);
      else window.ClassPulseReports.earlyEnd(cardEl, payload);
    }
    wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) {
    cardEl.textContent = `Unable to load report (${err?.message || "request failed"}).`;
  }
}

const reportLabels = {
  valid: ["completed", "Ready"],
  historical: ["pending", "Historical · unverified"],
  invalid: ["failed", "Invalid · re-analysis required"],
  incomplete: ["pending", "Incomplete"],
};

function reportDownloads(sessionId, formats) {
  return formats.map((format) => `<a href="/api/monitor/${encodeURIComponent(sessionId)}/report.${format}" class="btn btn-xs">${format.toUpperCase()}</a>`).join("");
}

function searchVideoReports(event) {
  videoSearch = event.target.value;
  const search = videoSearch;
  clearTimeout(reportSearchTimer);
  reportSearchTimer = setTimeout(async () => {
    try {
      const result = await api.listSessions({ limit: 200, offset: 0, search });
      if (search !== videoSearch) return;
      videoSessions = result.sessions || [];
      videoSessionsTotal = Number(result.total ?? videoSessions.length);
      const focused = document.activeElement === event.target;
      render();
      if (focused) document.getElementById("cp-vid-search")?.focus();
    } catch (err) {
      showToast(err?.message || "Failed to search reports.", "error");
    }
  }, 250);
}

async function loadData() {
  try {
    const f = currentFilters();
    const [clsRes, repRes, histRes, sessRes] = await Promise.all([
      api.listClassrooms().catch(() => ({ classrooms: [] })),
      api.listExceptionReports(f),
      api.listLectureHistory(f),
      api.listSessions({ limit: 200, offset: 0, ...(videoSearch ? { search: videoSearch } : {}) }).catch(() => ({ sessions: [], total: 0 })),
    ]);
    const roomSel = document.getElementById("cp-rep-room");
    const prev = roomSel.value;
    roomSel.innerHTML =
      `<option value="">All classrooms</option>` +
      (clsRes.classrooms || []).map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.room_code)}</option>`).join("");
    roomSel.value = prev;

    const selectedRoomCode = prev
      ? (clsRes.classrooms || []).find((c) => c.id === prev)?.room_code || ""
      : "";
    const cardParams = new URLSearchParams();
    if (f.date) cardParams.set("date", f.date);
    if (selectedRoomCode) cardParams.set("classroom", selectedRoomCode);
    if (f.faculty) cardParams.set("faculty", f.faculty);
    const cardQs = cardParams.toString() ? `?${cardParams.toString()}` : "";

    const [csrRes, eerRes] = await Promise.all([
      fetch(`/api/reports/class-start${cardQs}`).then((r) => (r.ok ? r.json() : { reports: [] })).catch(() => ({ reports: [] })),
      fetch(`/api/reports/early-end${cardQs}`).then((r) => (r.ok ? r.json() : { reports: [] })).catch(() => ({ reports: [] })),
    ]);
    classStartReports = csrRes.reports || [];
    earlyEndReports = eerRes.reports || [];

    const qs = new URLSearchParams(f).toString();
    const qSuffix = qs ? `?${qs}` : "";
    const pdfBtn = document.querySelector('a[href*="consolidated.pdf"]');
    const csvBtn = document.querySelector('a[href*="consolidated.csv"]');
    if (pdfBtn) pdfBtn.href = `/api/lecture-history/consolidated.pdf${qSuffix}`;
    if (csvBtn) csvBtn.href = `/api/lecture-history/consolidated.csv${qSuffix}`;

    reports = repRes.reports || [];
    historyRows = histRes.lectures || [];
    videoSessions = sessRes.sessions || [];
    videoSessionsTotal = Number(sessRes.total ?? videoSessions.length);
    render();
  } catch (err) {
    showToast(err?.message || "Failed to load reports.", "error");
  }
}

function render() {
  document.getElementById("cp-rep-tab-start").className = `btn btn-sm ${mode === "class_start" ? "btn-primary" : "btn-ghost"}`;
  document.getElementById("cp-rep-tab-end").className = `btn btn-sm ${mode === "early_end" ? "btn-primary" : "btn-ghost"}`;
  document.getElementById("cp-rep-tab-exc").className = `btn btn-sm ${mode === "exceptions" ? "btn-primary" : "btn-ghost"}`;
  document.getElementById("cp-rep-tab-hist").className = `btn btn-sm ${mode === "history" ? "btn-primary" : "btn-ghost"}`;
  document.getElementById("cp-rep-tab-video").className = `btn btn-sm ${mode === "video" ? "btn-primary" : "btn-ghost"}`;
  const wrap = document.getElementById("cp-rep-table-wrap");

  if (mode === "class_start") {
    const f = currentFilters();
    const visibleStart = classStartReports.filter((x) => matchesCardFilters(x, f));
    if (!visibleStart.length) {
      wrap.innerHTML = `<div class="empty-state"><p>No late starts or non-attended classes yet.</p></div>`;
      return;
    }
    wrap.innerHTML = `<div class="rpt-grid">${visibleStart
      .map((r) => {
        const isAbsent = r.status === "Not attended" || r.status === "NOT_ATTENDED_WITHIN_WINDOW";
        const pillCls = isAbsent ? "rpt-pill--absent" : "rpt-pill--late";
        return `
          <article class="rpt-card">
            <div class="rpt-card__head">
              <div>
                <h3 class="rpt-card__title">${escapeHtml(r.room_code)} · ${escapeHtml(r.subject)}</h3>
                <div class="rpt-card__id mono">${escapeHtml(r.report_id)}</div>
              </div>
              <span class="rpt-pill ${pillCls}">${escapeHtml(r.status)}</span>
            </div>
            <div class="rpt-card__meta">
              <div><span class="rpt-card__label">Faculty (Timetable)</span><span class="rpt-card__val">${escapeHtml(r.faculty_name || "—")}</span></div>
              <div><span class="rpt-card__label">Scheduled Start</span><span class="rpt-card__val num">${escapeHtml(formatDateTime(r.scheduled_start, r.timezone))}</span></div>
              <div><span class="rpt-card__label">Actual Start</span><span class="rpt-card__val num">${r.actual_start === "Not attended" ? "Not attended" : escapeHtml(formatDateTime(r.actual_start, r.timezone))}</span></div>
              <div><span class="rpt-card__label">Delay</span><span class="rpt-card__val num">${r.late_minutes !== null && r.late_minutes !== undefined ? `${r.late_minutes} min` : "—"}</span></div>
            </div>
            ${r.evidence_frame_url ? `<img class="rpt-card__thumb" src="${escapeHtml(r.evidence_frame_url)}" alt="Evidence frame" />` : ""}
            <div class="rpt-card__foot">
              <div style="display:flex;gap:6px;">
                <button type="button" class="btn btn-xs btn-primary" data-card-kind="class-start" data-card-id="${escapeHtml(r.id)}">View Card</button>
                <button type="button" class="btn btn-xs" data-rep-id="${escapeHtml(r.id)}">Review</button>
              </div>
              <div style="display:flex;gap:6px;">
                <a href="/api/reports/class-start/${encodeURIComponent(r.id)}/export?format=pdf" class="btn btn-xs">PDF</a>
                <a href="/api/reports/class-start/${encodeURIComponent(r.id)}/export?format=csv" class="btn btn-xs">CSV</a>
                <a href="/api/reports/class-start/${encodeURIComponent(r.id)}/export?format=json" class="btn btn-xs">JSON</a>
              </div>
            </div>
          </article>
        `;
      })
      .join("")}</div>`;
    wrap.querySelectorAll("[data-card-id]").forEach((btn) => btn.addEventListener("click", () => openCanonicalCard(btn.dataset.cardKind, btn.dataset.cardId)));
    wrap.querySelectorAll("[data-rep-id]").forEach((btn) => btn.addEventListener("click", () => openReport(btn.dataset.repId)));
    return;
  }

  if (mode === "early_end") {
    const f = currentFilters();
    const visibleEnd = earlyEndReports.filter((x) => matchesCardFilters(x, f));
    if (!visibleEnd.length) {
      wrap.innerHTML = `<div class="empty-state"><p>No early departures recorded yet.</p></div>`;
      return;
    }
    wrap.innerHTML = `<div class="rpt-grid">${visibleEnd
      .map((r) => {
        const pillCls = r.returned_at ? "rpt-pill--returned" : "rpt-pill--early";
        return `
          <article class="rpt-card">
            <div class="rpt-card__head">
              <div>
                <h3 class="rpt-card__title">${escapeHtml(r.room_code)} · ${escapeHtml(r.subject)}</h3>
                <div class="rpt-card__id mono">${escapeHtml(r.report_id)}</div>
              </div>
              <span class="rpt-pill ${pillCls}">${escapeHtml(r.status)}</span>
            </div>
            <div class="rpt-card__meta">
              <div><span class="rpt-card__label">Faculty (Timetable)</span><span class="rpt-card__val">${escapeHtml(r.faculty_name || "—")}</span></div>
              <div><span class="rpt-card__label">Scheduled End</span><span class="rpt-card__val num">${escapeHtml(formatDateTime(r.scheduled_end, r.timezone))}</span></div>
              <div><span class="rpt-card__label">Departure Time</span><span class="rpt-card__val num">${escapeHtml(formatDateTime(r.departure_at, r.timezone))}</span></div>
              <div><span class="rpt-card__label">Left Early</span><span class="rpt-card__val num">${r.left_early_minutes !== null && r.left_early_minutes !== undefined ? `${r.left_early_minutes} min` : "—"}</span></div>
              <div><span class="rpt-card__label">Returned At</span><span class="rpt-card__val num">${r.returned_at ? escapeHtml(formatDateTime(r.returned_at, r.timezone)) : "Did not return"}</span></div>
            </div>
            ${r.evidence_frame_url ? `<img class="rpt-card__thumb" src="${escapeHtml(r.evidence_frame_url)}" alt="Evidence frame" />` : ""}
            <div class="rpt-card__foot">
              <div style="display:flex;gap:6px;">
                <button type="button" class="btn btn-xs btn-primary" data-card-kind="early-end" data-card-id="${escapeHtml(r.id)}">View Card</button>
                <button type="button" class="btn btn-xs" data-rep-id="${escapeHtml(r.id)}">Review</button>
              </div>
              <div style="display:flex;gap:6px;">
                <a href="/api/reports/early-end/${encodeURIComponent(r.id)}/export?format=pdf" class="btn btn-xs">PDF</a>
                <a href="/api/reports/early-end/${encodeURIComponent(r.id)}/export?format=csv" class="btn btn-xs">CSV</a>
                <a href="/api/reports/early-end/${encodeURIComponent(r.id)}/export?format=json" class="btn btn-xs">JSON</a>
              </div>
            </div>
          </article>
        `;
      })
      .join("")}</div>`;
    wrap.querySelectorAll("[data-card-id]").forEach((btn) => btn.addEventListener("click", () => openCanonicalCard(btn.dataset.cardKind, btn.dataset.cardId)));
    wrap.querySelectorAll("[data-rep-id]").forEach((btn) => btn.addEventListener("click", () => openReport(btn.dataset.repId)));
    return;
  }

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
  } else if (mode === "history") {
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
  } else {
    const f = currentFilters();
    const filtered = videoSessions.filter((s) => {
      if (f.date && !String(s.created_at || "").startsWith(f.date)) return false;
      return true;
    });
    const toolbar = `
      <div style="display:flex;gap:10px;align-items:center;justify-content:space-between;margin-bottom:10px;flex-wrap:wrap;">
        <div style="display:flex;gap:8px;align-items:center;">
          <input id="cp-vid-search" type="search" value="${escapeHtml(videoSearch)}" placeholder="Search recording filename..." style="min-width:240px;" />
          <span class="mono" style="font-size:0.78rem;color:var(--muted);">Showing ${filtered.length} of ${videoSessionsTotal}</span>
        </div>
      </div>`;
    if (!filtered.length) {
      wrap.innerHTML = toolbar + `<div class="empty-state"><p>No video-analysis summaries match the current filter.</p></div>`;
      document.getElementById("cp-vid-search")?.addEventListener("input", searchVideoReports);
      return;
    }
    wrap.innerHTML = toolbar + `
      <table class="data-table">
        <thead><tr><th>Recording / Source</th><th>Mode</th><th>Duration</th><th>Presence</th><th>Status</th><th>Created</th><th>Actions</th></tr></thead>
        <tbody>
          ${filtered
            .map(
              (s) => `
            <tr>
              <td style="font-weight:600;">${escapeHtml(s.recording_filename || s.id)}<div class="mono" style="font-size:0.72rem;color:var(--muted);">${escapeHtml(s.model_profile || "")} · ${escapeHtml(String(s.id).slice(0, 8))}</div></td>
              <td><span class="badge">${escapeHtml(s.standalone ? "Standalone" : "Scheduled")}</span></td>
              <td class="mono">${s.duration_seconds ? escapeHtml(formatDuration(s.duration_seconds)) : "—"}</td>
              <td class="mono">${s.present_seconds != null ? `${escapeHtml(formatDuration(s.present_seconds))}${s.presence_ratio != null ? ` (${Math.round(Number(s.presence_ratio) * 100)}%)` : ""}` : "—"}</td>
              <td>${statusBadgeHtml(...(reportLabels[s.report_integrity] || [s.lifecycle_status || "running", s.lifecycle_status || "Running"]))}</td>
              <td class="mono" style="font-size:0.78rem;">${escapeHtml(formatDateTime(s.created_at))}</td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  ${s.artifact_formats?.includes("json") ? `<button type="button" class="btn btn-xs btn-primary" data-vid-rep="${escapeHtml(s.id)}">Inspect</button>` : ""}
                  ${s.recording_id ? `<a href="/studio?recording_id=${encodeURIComponent(s.recording_id)}&amp;session_id=${encodeURIComponent(s.id)}" class="btn btn-xs btn-ghost">Studio</a>` : ""}
                  ${reportDownloads(s.id, s.artifact_formats || [])}
                  ${s.annotated_mp4_ready ? `<a href="/api/monitor/${encodeURIComponent(s.id)}/annotated-mp4" class="btn btn-xs">MP4</a>` : ""}
                </div>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
      ${videoSessions.length < videoSessionsTotal ? `<div style="margin-top:12px;text-align:center;"><button type="button" class="btn btn-sm btn-ghost" id="cp-vid-load-more">Load older reports (${videoSessionsTotal - videoSessions.length} more)</button></div>` : ""}
    `;
    document.getElementById("cp-vid-search")?.addEventListener("input", searchVideoReports);
    document.getElementById("cp-vid-load-more")?.addEventListener("click", async () => {
      const search = videoSearch;
      const more = await api.listSessions({ limit: 200, offset: videoSessions.length, search }).catch(() => ({ sessions: [] }));
      if (more.sessions?.length && search === videoSearch) {
        videoSessions = videoSessions.concat(more.sessions);
        render();
      }
    });
    wrap.querySelectorAll("[data-vid-rep]").forEach((b) => b.addEventListener("click", () => openVideoReport(b.dataset.vidRep)));
  }
}

async function openVideoReport(sid) {
  try {
    const rep = await api.getAnalysisReport(sid);
    const ds = rep.detection_summary || {};
    const rec = rep.recording || {};
    const integrity = rep.artifact_integrity || {};
    const showTotals = integrity.status === "valid" || integrity.status === "historical";
    const dur = Number(rep.duration_seconds ?? rec.duration ?? 0);
    const obsSec = Number(ds.observed_role_seconds || 0);
    const pct = dur > 0 ? Math.round((obsSec / dur) * 100) : 0;
    const ev = Array.isArray(rep.evidence) ? rep.evidence : [];
    document.getElementById("cp-rd-title").textContent = integrity.recording_filename || rec.filename || "Video Analysis Summary";
    document.getElementById("cp-rd-sub").textContent = `Session ${sid} · ${rep.model?.version || "Hybrid G2"}`;
    document.getElementById("cp-rd-body").innerHTML = `
      ${reportLabels[integrity.status] ? statusBadgeHtml(...reportLabels[integrity.status]) : ""}
      ${integrity.reanalysis_required ? "<p>Re-analysis is required to verify the presence totals.</p>" : ""}
      ${integrity.monitoring_status === "no_data" ? "<p>No usable footage was observed.</p>" : ""}
      ${showTotals ? `<div style="display:flex;justify-content:space-between;"><span>Recording Duration</span><span class="mono">${escapeHtml(formatDuration(dur))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Supported Presence</span><span class="mono">${escapeHtml(formatDuration(obsSec))} (${pct}%)</span></div>
      ${rep.presence_totals ? `<div style="display:flex;justify-content:space-between;"><span>Direct Presence</span><span class="mono">${escapeHtml(formatDuration(ds.confirmed_present_seconds || 0))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Tracking Supported</span><span class="mono">${escapeHtml(formatDuration(ds.inferred_seconds || 0))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Confirmed Absence</span><span class="mono">${escapeHtml(formatDuration(ds.absent_seconds || 0))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Uncertain</span><span class="mono">${escapeHtml(formatDuration(ds.unknown_seconds || 0))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>No Data</span><span class="mono">${escapeHtml(formatDuration(ds.no_data_seconds || 0))}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Monitoring Coverage</span><span class="mono">${(Number(ds.coverage_ratio || 0) * 100).toFixed(1)}%</span></div>` : ""}` : ""}
      <div style="display:flex;justify-content:space-between;"><span>Analyzed Frames</span><span class="mono">${ds.analyzed_frames ?? 0}</span></div>
      <div style="display:flex;justify-content:space-between;"><span>Valid Observations</span><span class="mono">${ds.valid_observations ?? 0}</span></div>
      ${ev.length ? `<div style="display:grid;gap:8px;"><strong style="font-size:0.85rem;">Evidence Frames</strong>${ev.slice(0, 4).map((e) => `<img src="/api/monitor/${encodeURIComponent(sid)}/evidence/${encodeURIComponent(e.path)}" style="width:100%;border-radius:4px;" />`).join("")}</div>` : ""}
    `;
    document.getElementById("cp-rd-foot").innerHTML = `
      <div style="display:flex;gap:6px;">
        ${reportDownloads(sid, integrity.formats || [])}
      </div>
    `;
    document.getElementById("cp-rep-drawer").style.display = "flex";
  } catch (err) {
    showToast(err?.message || "Failed to load video report.", "error");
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

  document.getElementById("cp-rep-tab-start").addEventListener("click", () => {
    mode = "class_start";
    render();
  });
  document.getElementById("cp-rep-tab-end").addEventListener("click", () => {
    mode = "early_end";
    render();
  });
  document.getElementById("cp-rep-tab-exc").addEventListener("click", () => {
    mode = "exceptions";
    render();
  });
  document.getElementById("cp-rep-tab-hist").addEventListener("click", () => {
    mode = "history";
    render();
  });
  document.getElementById("cp-rep-tab-video").addEventListener("click", () => {
    mode = "video";
    render();
  });
  document.getElementById("cp-rep-apply").addEventListener("click", loadData);
  document.getElementById("cp-rep-detail-close")?.addEventListener("click", () => {
    document.getElementById("cp-rep-detail-wrap").style.display = "none";
  });
  document.getElementById("cp-rd-close").addEventListener("click", () => (document.getElementById("cp-rep-drawer").style.display = "none"));

  await loadData();
  window.setInterval(loadData, 10000);
}

boot();
