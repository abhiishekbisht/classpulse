import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { confirmDialog, escapeHtml, formatDuration, formatTime, showToast, statusBadgeHtml } from "./ui.js";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
let classrooms = [];
let occurrences = [];
let schedules = [];
let anchorDate = institutionalToday();
let selectedOcc = null;
let importToken = null;

function institutionalToday() {
  const formatter = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Kolkata", year: "numeric", month: "numeric", day: "numeric",
  });
  const parts = Object.fromEntries(formatter.formatToParts(new Date()).map(({ type, value }) => [type, Number(value)]));
  return new Date(parts.year, parts.month - 1, parts.day);
}

function isoDate(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function weekStart(d) {
  const c = new Date(d);
  const diff = (c.getDay() + 6) % 7;
  c.setDate(c.getDate() - diff);
  c.setHours(0, 0, 0, 0);
  return c;
}

function effectiveStatus(occ) {
  const raw = occ?.status || occ?.lecture_status || "upcoming";
  if (raw === "upcoming" || raw === "scheduled") {
    const now = Date.now();
    const start = occ?.scheduled_start_at ? Date.parse(occ.scheduled_start_at) : NaN;
    const end = occ?.scheduled_end_at ? Date.parse(occ.scheduled_end_at) : NaN;
    if (Number.isFinite(end) && now > end) return "past_unmonitored";
    if (Number.isFinite(start) && Number.isFinite(end) && now >= start && now <= end) return "active_window";
  }
  return raw;
}

async function loadData() {
  const roomId = document.getElementById("cp-tt-room-filter").value;
  try {
    const [clsRes, occRes, schRes] = await Promise.all([
      api.listClassrooms(),
      api.listOccurrences(roomId ? { classroom_id: roomId } : {}),
      api.listSchedules(roomId || ""),
    ]);
    classrooms = clsRes.classrooms || [];
    occurrences = occRes.occurrences || [];
    schedules = schRes.schedules || [];
    populateRoomSelects();
    renderWeek();
    renderSchedules();
  } catch (err) {
    showToast(err?.message || "Failed to load timetable.", "error");
  }
}

function populateRoomSelects() {
  const filter = document.getElementById("cp-tt-room-filter");
  const cur = filter.value;
  filter.innerHTML =
    `<option value="">All classrooms</option>` +
    classrooms.map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.room_code)} (${escapeHtml(c.department || "")})</option>`).join("");
  filter.value = cur;

  const modalSel = document.getElementById("tt-room");
  modalSel.innerHTML = classrooms.map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.room_code)}</option>`).join("");
}

function renderWeek() {
  const monday = weekStart(anchorDate);
  const days = Array.from({ length: 5 }, (_, i) => {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    return d;
  });
  document.getElementById("cp-tt-range-label").textContent = `${isoDate(days[0])} — ${isoDate(days[4])}`;
  const roomMap = new Map(classrooms.map((c) => [c.id, c.room_code]));
  const grid = document.getElementById("cp-tt-grid");

  grid.innerHTML = days
    .map((d) => {
      const ds = isoDate(d);
      const dayOccs = occurrences.filter((o) => {
        if (o.occurrence_date) return o.occurrence_date === ds;
        if (o.scheduled_start_at) return isoDate(new Date(o.scheduled_start_at)) === ds;
        return false;
      });
      return `
        <div class="panel" style="padding:12px;display:grid;gap:8px;align-content:start;">
          <div style="font-weight:600;font-size:0.88rem;border-bottom:1px solid var(--border-subtle);padding-bottom:6px;">
            ${d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}
          </div>
          ${
            dayOccs.length
              ? dayOccs
                  .map(
                    (o) => `
                  <button type="button" class="btn btn-ghost" data-occ="${escapeHtml(o.id)}" style="text-align:left;display:grid;gap:4px;padding:8px;border:1px solid var(--border-subtle);border-radius:6px;">
                    <strong style="font-size:0.85rem;">${escapeHtml(o.subject)}</strong>
                    <span class="mono" style="font-size:0.75rem;color:var(--muted);">${escapeHtml(o.room_code || roomMap.get(o.classroom_id) || "Room")} · ${escapeHtml(formatTime(o.scheduled_start_at, o.timezone))}</span>
                    <span>${statusBadgeHtml(effectiveStatus(o))}</span>
                  </button>`
                  )
                  .join("")
              : `<div style="font-size:0.8rem;color:var(--muted);">No lectures</div>`
          }
        </div>`;
    })
    .join("");
  grid.querySelectorAll("[data-occ]").forEach((btn) => btn.addEventListener("click", () => openOcc(btn.dataset.occ)));
}

function renderSchedules() {
  const wrap = document.getElementById("cp-tt-schedules");
  const rec = schedules.filter((s) => s.schedule_kind === "recurring");
  if (!rec.length) {
    wrap.innerHTML = `<div style="color:var(--muted);font-size:0.85rem;">No recurring schedules configured.</div>`;
    return;
  }
  const roomMap = new Map(classrooms.map((c) => [c.id, c.room_code]));
  wrap.innerHTML = `
    <table class="data-table">
      <thead><tr><th>Classroom</th><th>Subject</th><th>Faculty</th><th>Day</th><th>Window</th><th>Actions</th></tr></thead>
      <tbody>
        ${rec
          .map(
            (s) => `
          <tr>
            <td class="mono">${escapeHtml(s.room_code || roomMap.get(s.classroom_id) || "—")}</td>
            <td>${escapeHtml(s.subject)}</td>
            <td>${escapeHtml(s.assigned_faculty || "—")}</td>
            <td>${escapeHtml(DAYS[s.day_of_week ?? 0] || "—")}</td>
            <td class="mono">${escapeHtml(s.start_time)} – ${escapeHtml(s.end_time)}
              ${s.effective_from ? `<div>From ${escapeHtml(s.effective_from)}</div>` : ""}</td>
            <td><button type="button" class="btn btn-xs btn-danger" data-del-sch="${escapeHtml(s.id)}">Delete</button></td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>
  `;
  wrap.querySelectorAll("[data-del-sch]").forEach((b) =>
    b.addEventListener("click", async () => {
      const id = b.dataset.delSch;
      await confirmDialog({
        title: "Delete recurring schedule?",
        description: "This removes the recurring weekly schedule rule from the timetable.",
        impact: "An earlier revision can become effective again. Existing occurrences and reports stay in the timetable.",
        confirmLabel: "Delete Schedule",
        danger: true,
        onConfirm: async () => {
          await api.deleteSchedule(id);
          showToast("Recurring schedule deleted.", "success");
          await loadData();
        },
      });
    })
  );
}

async function openOcc(id) {
  const occ = occurrences.find((o) => o.id === id);
  if (!occ) return;
  selectedOcc = occ;
  let status = null;
  try {
    status = await api.getOccurrenceStatus(id);
  } catch {
    status = occ;
  }
  document.getElementById("cp-occ-title").textContent = occ.subject;
  document.getElementById("cp-occ-sub").textContent = `${occ.room_code || ""} · ${occ.occurrence_date || ""} · ${occ.timezone || ""}`;
  document.getElementById("cp-occ-body").innerHTML = `
    <div style="display:flex;justify-content:space-between;"><span>Status</span>${statusBadgeHtml(effectiveStatus(status || occ))}</div>
    <div style="display:flex;justify-content:space-between;"><span>Assigned faculty (metadata)</span><span>${escapeHtml(occ.assigned_faculty || "—")}</span></div>
    <div style="display:flex;justify-content:space-between;"><span>Scheduled start</span><span class="mono">${escapeHtml(formatTime(occ.scheduled_start_at, occ.timezone))}</span></div>
    <div style="display:flex;justify-content:space-between;"><span>Scheduled end</span><span class="mono">${escapeHtml(formatTime(occ.scheduled_end_at, occ.timezone))}</span></div>
    <div style="display:flex;justify-content:space-between;"><span>First supported observation</span><span class="mono">${escapeHtml(formatTime(status?.first_observed_at, occ.timezone))}</span></div>
    <div style="display:flex;justify-content:space-between;"><span>Supported presence</span><span class="mono">${escapeHtml(formatDuration(status?.present_seconds ?? 0))}</span></div>
    <div style="display:flex;justify-content:space-between;"><span>Presence criterion</span>${statusBadgeHtml(status?.criterion_75_status || "PENDING")}</div>
  `;
  document.getElementById("cp-occ-modal").style.display = "flex";
}

function bindMonitoringPolicy(user) {
  if (user.role !== "super_admin") return;
  const button = document.getElementById("cp-tt-policy-btn");
  const modal = document.getElementById("cp-tt-policy-modal");
  const form = document.getElementById("cp-tt-policy-form");
  const reauth = document.getElementById("cp-tt-policy-reauth");
  const password = document.getElementById("policy-password");
  const mfa = document.getElementById("policy-mfa");
  button.style.display = "inline-flex";
  button.addEventListener("click", async () => {
    try {
      const current = await api.getMonitoringPolicy();
      for (const [field, value] of Object.entries(current.policy)) {
        form.elements.namedItem(field).value = field === "presence_criterion" ? value * 100 : value;
      }
      document.getElementById("cp-tt-policy-revision").textContent = current.revision
        ? `Revision ${current.revision} · ${current.changed_by}` : "Default institutional policy";
      reauth.style.display = "none";
      modal.style.display = "flex";
    } catch (err) {
      showToast(err?.message || "Could not load policy.", "error");
    }
  });
  document.getElementById("cp-tt-policy-close").addEventListener("click", () => {
    password.value = "";
    mfa.value = "";
    modal.style.display = "none";
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      if (reauth.style.display !== "none") await api.reauth(password.value, mfa.value.trim() || null);
      const body = Object.fromEntries(Array.from(new FormData(form), ([key, value]) => [key, Number(value)]));
      body.presence_criterion /= 100;
      await api.saveMonitoringPolicy(body);
      modal.style.display = "none";
      showToast("Monitoring policy saved for new sessions.", "success");
    } catch (err) {
      if (err.status === 403 && /recent/i.test(err.message)) {
        reauth.style.display = "flex";
        password.focus();
      }
      showToast(err?.message || "Could not save policy.", "error");
    } finally {
      password.value = "";
      mfa.value = "";
      submit.disabled = false;
    }
  });
}

async function boot() {
  const user = await initShell();
  if (!user) return;
  bindMonitoringPolicy(user);

  document.getElementById("cp-tt-room-filter").addEventListener("change", loadData);
  document.getElementById("cp-tt-prev").addEventListener("click", () => {
    anchorDate.setDate(anchorDate.getDate() - 7);
    renderWeek();
  });
  document.getElementById("cp-tt-today").addEventListener("click", () => {
    anchorDate = institutionalToday();
    renderWeek();
  });
  document.getElementById("cp-tt-next").addEventListener("click", () => {
    anchorDate.setDate(anchorDate.getDate() + 7);
    renderWeek();
  });

  document.getElementById("cp-occ-close").addEventListener("click", () => (document.getElementById("cp-occ-modal").style.display = "none"));
  document.getElementById("cp-occ-finalize").addEventListener("click", async () => {
    if (!selectedOcc) return;
    try {
      await api.finalizeOccurrence(selectedOcc.id);
      showToast("Lecture finalized.", "success");
      document.getElementById("cp-occ-modal").style.display = "none";
      await loadData();
    } catch (err) {
      showToast(err?.message || "Finalize failed.", "error");
    }
  });
  document.getElementById("cp-occ-delete").addEventListener("click", async () => {
    if (!selectedOcc) return;
    const id = selectedOcc.id;
    await confirmDialog({
      title: "Delete lecture occurrence?",
      description: "This removes the scheduled lecture occurrence from the active timetable.",
      impact: "If this occurrence already has generated exception reports or saved evidence, deletion may be blocked without cascade-deleting historical reports.",
      confirmLabel: "Delete Occurrence",
      danger: true,
      onConfirm: async () => {
        await api.deleteOccurrence(id);
        document.getElementById("cp-occ-modal").style.display = "none";
        showToast("Lecture occurrence deleted.", "success");
        await loadData();
      },
    });
  });

  const cModal = document.getElementById("cp-tt-create-modal");
  const cForm = document.getElementById("cp-tt-create-form");
  const cErr = document.getElementById("cp-ttc-err");
  document.getElementById("tt-date").value = isoDate(institutionalToday());
  document.getElementById("tt-kind").addEventListener("change", (e) => {
    const rec = e.target.value === "recurring";
    document.getElementById("tt-date-wrap").style.display = rec ? "none" : "grid";
    document.getElementById("tt-effective-wrap").style.display = rec ? "grid" : "none";
    document.getElementById("tt-day-wrap").style.display = rec ? "grid" : "none";
  });
  document.getElementById("cp-tt-add-btn").addEventListener("click", () => {
    cErr.style.display = "none";
    cModal.style.display = "flex";
  });
  document.getElementById("cp-ttc-close").addEventListener("click", () => (cModal.style.display = "none"));
  document.getElementById("cp-ttc-cancel").addEventListener("click", () => (cModal.style.display = "none"));
  cForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    cErr.style.display = "none";
    const submitBtn = document.getElementById("cp-ttc-submit");
    if (submitBtn.disabled) return;
    const classroom_id = document.getElementById("tt-room").value;
    const subject = document.getElementById("tt-subj").value.trim();
    const assigned_faculty = document.getElementById("tt-fac").value.trim();
    const kind = document.getElementById("tt-kind").value;
    const start = document.getElementById("tt-start").value;
    const end = document.getElementById("tt-end").value;
    const schedDate = document.getElementById("tt-date").value;

    const showErr = (msg) => {
      cErr.textContent = msg;
      cErr.style.display = "flex";
    };
    if (!classroom_id) return showErr("Please select a classroom.");
    if (!subject || !assigned_faculty) return showErr("Please enter subject and assigned faculty.");
    if (kind !== "recurring" && !schedDate) return showErr("Please select a lecture date.");
    if (!start || !end || end <= start) return showErr("Lecture end time must be after the start time.");

    const base = {
      classroom_id,
      subject,
      assigned_faculty,
      start_time: start,
      end_time: end,
      timezone: document.getElementById("tt-timezone").value.trim(),
    };
    submitBtn.disabled = true;
    const origLabel = submitBtn.textContent;
    submitBtn.textContent = "Saving…";
    try {
      if (kind === "recurring") {
        await api.createSchedule({
          ...base,
          schedule_kind: "recurring",
          day_of_week: Number(document.getElementById("tt-day").value),
          effective_from: document.getElementById("tt-effective").value || null,
        });
      } else {
        await api.createSchedule({
          ...base,
          schedule_kind: "dated",
          schedule_date: schedDate,
        });
      }
      cModal.style.display = "none";
      showToast("Lecture scheduled.", "success");
      await loadData();
    } catch (err) {
      showErr(err?.message || "Failed to schedule lecture.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = origLabel;
    }
  });

  // Bulk import
  const impModal = document.getElementById("cp-tt-imp-modal");
  const commitBtn = document.getElementById("cp-ti-commit");
  const prevBox = document.getElementById("cp-ti-preview");
  document.getElementById("cp-tt-import-btn").addEventListener("click", () => {
    importToken = null;
    commitBtn.disabled = true;
    prevBox.textContent = "Select a CSV or XLSX timetable file.";
    impModal.style.display = "flex";
  });
  document.getElementById("cp-ti-close").addEventListener("click", () => (impModal.style.display = "none"));
  document.getElementById("cp-ti-cancel").addEventListener("click", () => (impModal.style.display = "none"));
  document.getElementById("cp-ti-file").addEventListener("change", async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    try {
      const res = await api.previewTimetableImport(f);
      importToken = res.import_token;
      commitBtn.disabled = !res.valid;
      prevBox.innerHTML = `Valid: <strong>${res.valid ? "Yes" : "No"}</strong> · Rows: ${(res.rows || []).length} · Errors: ${(res.errors || []).length}`;
    } catch (err) {
      prevBox.textContent = err?.message || "Preview failed.";
      commitBtn.disabled = true;
    }
  });
  commitBtn.addEventListener("click", async () => {
    if (!importToken) return;
    try {
      await api.commitTimetableImport(importToken);
      impModal.style.display = "none";
      showToast("Timetable imported.", "success");
      await loadData();
    } catch (err) {
      showToast(err?.message || "Import failed.", "error");
    }
  });

  await loadData();
}

boot();
