import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { confirmDialog, escapeHtml, showToast, statusBadgeHtml } from "./ui.js";

let classrooms = [];
let recordings = [];
let editingId = null;
let calRoom = null;
let activeZone = "teaching";
let teachingZone = [];
let entranceZone = [];
let importToken = null;

async function loadData() {
  try {
    const [clsRes, recRes] = await Promise.all([api.listClassrooms(), api.listRecordings().catch(() => ({ recordings: [] }))]);
    classrooms = clsRes.classrooms || [];
    recordings = (recRes.recordings || []).filter((r) => r.authorization_status === "approved");
    renderTable();
  } catch (err) {
    showToast(err?.message || "Failed to load classrooms.", "error");
  }
}

function renderTable() {
  const q = (document.getElementById("cp-room-search").value || "").trim().toLowerCase();
  const filtered = classrooms.filter(
    (c) =>
      !q ||
      String(c.room_code || "").toLowerCase().includes(q) ||
      String(c.department || "").toLowerCase().includes(q) ||
      String(c.camera_label || "").toLowerCase().includes(q)
  );
  document.getElementById("cp-room-count").textContent = `${filtered.length} room${filtered.length === 1 ? "" : "s"}`;
  const wrap = document.getElementById("cp-rooms-table-wrap");
  if (!filtered.length) {
    wrap.innerHTML = `<div class="empty-state"><p>No classrooms found. Add a classroom or import a CSV/XLSX sheet.</p></div>`;
    return;
  }
  wrap.innerHTML = `
    <table class="data-table">
      <thead>
        <tr><th>Room</th><th>Department</th><th>Camera</th><th>Calibration</th><th>Actions</th></tr>
      </thead>
      <tbody>
        ${filtered
          .map(
            (r) => `
          <tr>
            <td class="mono" style="font-weight:600;">${escapeHtml(r.room_code)}</td>
            <td>${escapeHtml(r.department || "—")}</td>
            <td>
              <div>${escapeHtml(r.camera_label || "—")}</div>
              <div class="mono" style="font-size:0.75rem;color:var(--muted);">${escapeHtml(r.masked_stream_url || r.camera_stream_url || "No RTSP URL")}</div>
            </td>
            <td>${statusBadgeHtml(r.calibration?.calibrated ? "calibrated" : "pending", r.calibration?.calibrated ? "Calibrated" : "Uncalibrated")}</td>
            <td>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <button type="button" class="btn btn-xs btn-primary" data-cal="${escapeHtml(r.id)}">Calibrate</button>
                <button type="button" class="btn btn-xs btn-ghost" data-edit="${escapeHtml(r.id)}">Edit</button>
                <button type="button" class="btn btn-xs btn-danger" data-del="${escapeHtml(r.id)}">Delete</button>
              </div>
            </td>
          </tr>`
          )
          .join("")}
      </tbody>
    </table>
  `;
  wrap.querySelectorAll("[data-cal]").forEach((b) => b.addEventListener("click", () => openCalibration(b.dataset.cal)));
  wrap.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => openRoomModal(b.dataset.edit)));
  wrap.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", () => deleteRoom(b.dataset.del)));
}

function openRoomModal(id = null) {
  editingId = id;
  const room = id ? classrooms.find((c) => c.id === id) : null;
  document.getElementById("cp-room-modal-title").textContent = room ? `Edit ${room.room_code}` : "Add Classroom";
  document.getElementById("rm-code").value = room?.room_code || "";
  document.getElementById("rm-dept").value = room?.department || "";
  document.getElementById("rm-cam").value = room?.camera_label || "";
  document.getElementById("rm-url").value = room?.camera_stream_url || "";
  document.getElementById("rm-cred").value = room?.credential_ref || "";
  document.getElementById("cp-rm-err").style.display = "none";
  document.getElementById("cp-room-modal").style.display = "flex";
}

async function deleteRoom(id) {
  const room = classrooms.find((c) => c.id === id);
  if (!room) return;
  await confirmDialog({
    title: `Delete classroom ${room.room_code}?`,
    description: `Are you sure you want to remove ${room.room_code} (${room.department || "No department"})?`,
    impact:
      "Associated scheduled timetable occurrences may become orphaned or blocked if historical reports reference this room. Historical reports and saved evidence will not be silently cascade-deleted.",
    confirmLabel: "Delete Classroom",
    danger: true,
    onConfirm: async () => {
      await api.deleteClassroom(room.id);
      if (calRoom?.id === room.id) {
        calRoom = null;
        document.getElementById("cp-cal-section").style.display = "none";
      }
      showToast(`Deleted classroom ${room.room_code}.`, "success");
      await loadData();
    },
  });
}

function openCalibration(id) {
  const room = classrooms.find((c) => c.id === id);
  if (!room) return;
  calRoom = room;
  const tz = room.calibration?.teaching_zone ?? room.teaching_zone;
  const ez = room.calibration?.entrance_zone ?? room.entrance_zone;
  teachingZone = Array.isArray(tz) ? tz.map((p) => [...p]) : [];
  entranceZone = Array.isArray(ez) ? ez.map((p) => [...p]) : [];
  activeZone = "teaching";
  document.getElementById("cp-cal-title").textContent = `Zone Calibration — ${room.room_code}`;
  const sel = document.getElementById("cp-cal-rec-select");
  sel.innerHTML = recordings.length
    ? recordings.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.original_filename || r.id)}</option>`).join("")
    : `<option value="">No approved recordings available</option>`;
  loadCalVideo(sel.value);
  const sec = document.getElementById("cp-cal-section");
  sec.style.display = "block";
  sec.scrollIntoView({ behavior: "smooth", block: "start" });
  drawZones();
}

function loadCalVideo(recId) {
  const video = document.getElementById("cp-cal-video");
  if (!recId) {
    video.removeAttribute("src");
    return;
  }
  video.src = api.recordingMediaUrl(recId);
  video.load();
}

function drawZones() {
  const canvas = document.getElementById("cp-cal-canvas");
  const rect = canvas.getBoundingClientRect();
  canvas.width = Math.max(320, Math.round(rect.width || 640));
  canvas.height = Math.max(180, Math.round(rect.height || 360));
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const renderPoly = (pts, color, label) => {
    if (!pts.length) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = color + "33";
    ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach(([nx, ny], idx) => {
      const x = nx * canvas.width;
      const y = ny * canvas.height;
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    if (pts.length >= 3) {
      ctx.closePath();
      ctx.fill();
    }
    ctx.stroke();
    pts.forEach(([nx, ny]) => {
      ctx.beginPath();
      ctx.arc(nx * canvas.width, ny * canvas.height, 4, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    });
    const [lx, ly] = pts[0];
    ctx.fillStyle = color;
    ctx.font = "12px sans-serif";
    ctx.fillText(label, lx * canvas.width + 6, Math.max(14, ly * canvas.height - 6));
    ctx.restore();
  };

  renderPoly(teachingZone, "#69d7a1", "Teaching Zone");
  renderPoly(entranceZone, "#e5bc65", "Entrance Zone");
}

async function boot() {
  const user = await initShell();
  if (!user) return;

  document.getElementById("cp-room-search").addEventListener("input", renderTable);
  document.getElementById("cp-room-add-btn").addEventListener("click", () => openRoomModal(null));
  document.getElementById("cp-rm-close").addEventListener("click", () => (document.getElementById("cp-room-modal").style.display = "none"));
  document.getElementById("cp-rm-cancel").addEventListener("click", () => (document.getElementById("cp-room-modal").style.display = "none"));

  document.getElementById("cp-room-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("cp-rm-err");
    errEl.style.display = "none";
    const payload = {
      room_code: document.getElementById("rm-code").value.trim(),
      department: document.getElementById("rm-dept").value.trim(),
      camera_label: document.getElementById("rm-cam").value.trim(),
      stream_url: document.getElementById("rm-url").value.trim() || null,
      credential_ref: document.getElementById("rm-cred").value.trim() || null,
    };
    try {
      if (editingId) {
        await api.updateClassroom(editingId, payload);
        showToast(`Updated classroom ${payload.room_code}.`, "success");
      } else {
        await api.createClassroom(payload);
        showToast(`Created classroom ${payload.room_code}.`, "success");
      }
      document.getElementById("cp-room-modal").style.display = "none";
      await loadData();
    } catch (err) {
      errEl.textContent = err?.message || "Unable to save classroom.";
      errEl.style.display = "flex";
    }
  });

  // Calibration canvas handlers
  const calCanvas = document.getElementById("cp-cal-canvas");
  calCanvas.addEventListener("click", (e) => {
    const r = calCanvas.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    const ny = Math.max(0, Math.min(1, (e.clientY - r.top) / r.height));
    if (activeZone === "teaching") teachingZone.push([Number(nx.toFixed(4)), Number(ny.toFixed(4))]);
    else entranceZone.push([Number(nx.toFixed(4)), Number(ny.toFixed(4))]);
    drawZones();
  });
  document.getElementById("cp-cal-zone-teaching").addEventListener("click", () => {
    activeZone = "teaching";
    document.getElementById("cp-cal-zone-teaching").className = "btn btn-sm btn-primary";
    document.getElementById("cp-cal-zone-entrance").className = "btn btn-sm btn-ghost";
  });
  document.getElementById("cp-cal-zone-entrance").addEventListener("click", () => {
    activeZone = "entrance";
    document.getElementById("cp-cal-zone-teaching").className = "btn btn-sm btn-ghost";
    document.getElementById("cp-cal-zone-entrance").className = "btn btn-sm btn-primary";
  });
  document.getElementById("cp-cal-undo").addEventListener("click", () => {
    if (activeZone === "teaching") teachingZone.pop();
    else entranceZone.pop();
    drawZones();
  });
  document.getElementById("cp-cal-clear").addEventListener("click", () => {
    if (activeZone === "teaching") teachingZone = [];
    else entranceZone = [];
    drawZones();
  });
  document.getElementById("cp-cal-rec-select").addEventListener("change", (e) => loadCalVideo(e.target.value));
  document.getElementById("cp-cal-video").addEventListener("loadedmetadata", drawZones);
  window.addEventListener("resize", () => calRoom && drawZones());
  document.getElementById("cp-cal-close").addEventListener("click", () => {
    calRoom = null;
    document.getElementById("cp-cal-section").style.display = "none";
  });
  document.getElementById("cp-cal-save").addEventListener("click", async () => {
    if (!calRoom) return;
    try {
      await api.saveCalibration(calRoom.id, { teaching_zone: teachingZone, entrance_zone: entranceZone });
      showToast(`Saved calibration for ${calRoom.room_code}.`, "success");
      await loadData();
    } catch (err) {
      showToast(err?.message || "Failed to save calibration.", "error");
    }
  });

  // Bulk import handlers
  const impModal = document.getElementById("cp-room-imp-modal");
  const commitBtn = document.getElementById("cp-ri-commit");
  const prevBox = document.getElementById("cp-ri-preview");
  document.getElementById("cp-room-import-btn").addEventListener("click", () => {
    importToken = null;
    commitBtn.disabled = true;
    prevBox.textContent = "Select a CSV or XLSX file to preview.";
    impModal.style.display = "flex";
  });
  document.getElementById("cp-ri-close").addEventListener("click", () => (impModal.style.display = "none"));
  document.getElementById("cp-ri-cancel").addEventListener("click", () => (impModal.style.display = "none"));
  document.getElementById("cp-ri-file").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await api.previewClassroomImport(file);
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
      await api.commitClassroomImport(importToken);
      impModal.style.display = "none";
      showToast("Classrooms imported.", "success");
      await loadData();
    } catch (err) {
      showToast(err?.message || "Import failed.", "error");
    }
  });

  await loadData();
}

boot();
