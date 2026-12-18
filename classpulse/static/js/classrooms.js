import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { confirmDialog, escapeHtml, showToast, statusBadgeHtml } from "./ui.js";

let classrooms = [];
let recordings = [];
let editingId = null;
let calRoom = null;
let activeZone = "teaching_zone";
const ZONE_DEFS = [
  { key: "teaching_zone", label: "Teaching area", color: "#15803D" },
  { key: "teacher_desk", label: "Teacher desk", color: "#B45309" },
  { key: "board_area", label: "Board area", color: "#0F766E" },
  { key: "seating_zone", label: "Student seating", color: "#475569" },
  { key: "entry_exit_doorway", label: "Entrance & exit", color: "#2563EB" },
  { key: "ignore_regions", label: "Ignore region", color: "#BE123C" },
];
let zonesState = {};
let zoneVisible = {};
let undoStack = [];
let redoStack = [];
let calZoom = 1.0;
let calPanX = 0;
let calPanY = 0;
let calPreview = false;
let draggingVertex = null;
let panning = false;
let panStart = null;
let importToken = null;

function emptyZonesState() {
  return {
    teaching_zone: [],
    teacher_desk: [],
    board_area: [],
    seating_zone: [],
    entry_exit_doorway: [],
    ignore_regions: [],
  };
}

function pushUndo() {
  undoStack.push(JSON.stringify(zonesState));
  if (undoStack.length > 60) undoStack.shift();
  redoStack = [];
}

async function loadData() {
  try {
    const [clsRes, recRes] = await Promise.all([api.listClassrooms(), api.listRecordings().catch(() => ({ recordings: [] }))]);
    classrooms = clsRes.classrooms || [];
    recordings = (recRes.recordings || []).filter((r) => r.can_analyze !== false);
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
              <div class="mono" style="font-size:0.75rem;color:var(--muted);">${escapeHtml(r.camera_stream_url || "Recorded footage only (no RTSP URL)")}</div>
            </td>
            <td>${(() => {
              const st = r.calibration_status || (r.calibrated || r.calibration?.calibrated ? "calibrated" : "uncalibrated");
              const lbl = st === "calibrated" ? "Calibrated" : st === "partially_calibrated" ? "Partially Calibrated" : "Uncalibrated";
              return statusBadgeHtml(st === "calibrated" ? "calibrated" : st === "partially_calibrated" ? "temporarily_uncertain" : "pending", lbl);
            })()}</td>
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
  const cal = room.calibration || {};
  zonesState = emptyZonesState();
  zonesState.teaching_zone = Array.isArray(cal.teaching_zone ?? room.teaching_zone) ? (cal.teaching_zone ?? room.teaching_zone).map((p) => [...p]) : [];
  zonesState.teacher_desk = Array.isArray(cal.teacher_desk) ? cal.teacher_desk.map((p) => [...p]) : [];
  zonesState.board_area = Array.isArray(cal.board_area) ? cal.board_area.map((p) => [...p]) : [];
  zonesState.seating_zone = Array.isArray(cal.seating_zone) ? cal.seating_zone.map((p) => [...p]) : [];
  const ez = cal.entry_exit_doorway ?? cal.entrance_zone ?? room.entrance_zone;
  zonesState.entry_exit_doorway = Array.isArray(ez) ? ez.map((p) => [...p]) : [];
  zonesState.ignore_regions = Array.isArray(cal.ignore_regions?.[0]) ? cal.ignore_regions[0].map((p) => [...p]) : [];
  ZONE_DEFS.forEach((z) => { if (zoneVisible[z.key] === undefined) zoneVisible[z.key] = true; });
  undoStack = [];
  redoStack = [];
  calZoom = 1.0;
  calPanX = 0;
  calPanY = 0;
  calPreview = false;
  activeZone = "teaching_zone";
  document.getElementById("cp-cal-title").textContent = `Zone Calibration — ${room.room_code}`;
  const sel = document.getElementById("cp-cal-rec-select");
  sel.innerHTML = recordings.length
    ? recordings.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.original_filename || r.id)}</option>`).join("")
    : `<option value="">No approved recordings available</option>`;
  loadCalVideo(sel.value);
  renderZoneList();
  applyCalTransform();
  document.getElementById("cp-cal-section").style.display = "block";
  drawZones();
}

function renderZoneList() {
  const box = document.getElementById("cp-cal-zone-list");
  if (!box) return;
  box.innerHTML = ZONE_DEFS.map((z) => {
    const pts = zonesState[z.key] || [];
    const active = activeZone === z.key;
    const vis = zoneVisible[z.key] !== false;
    return `
      <div style="display:flex;align-items:center;gap:8px;padding:7px 9px;border-radius:var(--radius-sm);background:${active ? "var(--bg-surface)" : "transparent"};border:1px solid ${active ? z.color : "transparent"};">
        <input type="checkbox" data-zvis="${z.key}" ${vis ? "checked" : ""} aria-label="Show ${z.label}" />
        <button type="button" data-zsel="${z.key}" style="flex:1;display:flex;align-items:center;justify-content:space-between;background:none;border:0;cursor:pointer;text-align:left;padding:0;font-size:0.84rem;font-weight:${active ? "600" : "500"};color:var(--text);">
          <span><span style="display:inline-block;width:9px;height:9px;border-radius:99px;background:${z.color};margin-right:7px;"></span>${z.label}</span>
          <span class="mono" style="font-size:0.75rem;color:var(--muted);">${pts.length} pts</span>
        </button>
      </div>`;
  }).join("");
  box.querySelectorAll("[data-zsel]").forEach((btn) =>
    btn.addEventListener("click", () => {
      activeZone = btn.dataset.zsel;
      renderZoneList();
      drawZones();
    })
  );
  box.querySelectorAll("[data-zvis]").forEach((cb) =>
    cb.addEventListener("change", () => {
      zoneVisible[cb.dataset.zvis] = cb.checked;
      drawZones();
    })
  );
}

function calVideoRect(canvas) {
  const rect = canvas.getBoundingClientRect();
  const video = document.getElementById("cp-cal-video");
  const natW = video?.videoWidth || rect.width || 640;
  const natH = video?.videoHeight || rect.height || 360;
  const scale = Math.min(rect.width / natW, rect.height / natH);
  const drawW = natW * scale;
  const drawH = natH * scale;
  const offsetX = (rect.width - drawW) / 2;
  const offsetY = (rect.height - drawH) / 2;
  return { rect, drawW, drawH, offsetX, offsetY };
}

function applyCalTransform() {
  const video = document.getElementById("cp-cal-video");
  const lbl = document.getElementById("cp-cal-zoom-label");
  if (video) {
    video.style.transform = `translate(${calPanX}px, ${calPanY}px) scale(${calZoom})`;
  }
  if (lbl) lbl.textContent = `${Math.round(calZoom * 100)}%`;
}

function clientToNorm(e, canvas) {
  const { rect, drawW, drawH, offsetX, offsetY } = calVideoRect(canvas);
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const localX = (e.clientX - rect.left - calPanX - cx) / calZoom + cx;
  const localY = (e.clientY - rect.top - calPanY - cy) / calZoom + cy;
  const nx = Math.max(0, Math.min(1, (localX - offsetX) / Math.max(1, drawW)));
  const ny = Math.max(0, Math.min(1, (localY - offsetY) / Math.max(1, drawH)));
  return [Number(nx.toFixed(4)), Number(ny.toFixed(4))];
}

function normToCanvas(nx, ny, canvas) {
  const { rect, drawW, drawH, offsetX, offsetY } = calVideoRect(canvas);
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const vx = offsetX + nx * drawW;
  const vy = offsetY + ny * drawH;
  return [(vx - cx) * calZoom + cx + calPanX, (vy - cy) * calZoom + cy + calPanY];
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
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(rect.width * dpr);
  canvas.height = Math.round(rect.height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);

  if (calPreview) {
    ctx.fillStyle = "rgba(15, 23, 42, 0.35)";
    ctx.fillRect(0, 0, rect.width, rect.height);
  }

  ZONE_DEFS.forEach((z) => {
    if (zoneVisible[z.key] === false) return;
    const pts = zonesState[z.key] || [];
    if (!pts.length) return;
    const isAct = z.key === activeZone;
    ctx.save();
    ctx.strokeStyle = z.color;
    ctx.fillStyle = z.color + (calPreview ? "48" : isAct ? "36" : "22");
    ctx.lineWidth = isAct ? 2.5 : 1.75;
    ctx.beginPath();
    pts.forEach(([nx, ny], idx) => {
      const [x, y] = normToCanvas(nx, ny, canvas);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    if (pts.length >= 3) {
      ctx.closePath();
      ctx.fill();
    }
    ctx.stroke();
    pts.forEach(([nx, ny]) => {
      const [x, y] = normToCanvas(nx, ny, canvas);
      ctx.beginPath();
      ctx.arc(x, y, isAct ? 5.5 : 4, 0, Math.PI * 2);
      ctx.fillStyle = "#FFFFFF";
      ctx.fill();
      ctx.strokeStyle = z.color;
      ctx.lineWidth = 2;
      ctx.stroke();
    });
    const [lx, ly] = normToCanvas(pts[0][0], pts[0][1], canvas);
    ctx.font = "600 12px Urbanist, sans-serif";
    const tw = ctx.measureText(z.label).width + 10;
    ctx.fillStyle = z.color;
    ctx.fillRect(lx, Math.max(4, ly - 22), tw, 18);
    ctx.fillStyle = "#FFFFFF";
    ctx.fillText(z.label, lx + 5, Math.max(17, ly - 9));
    ctx.restore();
  });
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

  // Calibration canvas & workspace handlers
  const calCanvas = document.getElementById("cp-cal-canvas");
  const calVideo = document.getElementById("cp-cal-video");
  const calSeek = document.getElementById("cp-cal-seek");
  const calTime = document.getElementById("cp-cal-time");

  const hitVertex = (e) => {
    const r = calCanvas.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    const pts = zonesState[activeZone] || [];
    for (let i = 0; i < pts.length; i++) {
      const [vx, vy] = normToCanvas(pts[i][0], pts[i][1], calCanvas);
      if (Math.hypot(mx - vx, my - vy) <= 10) return i;
    }
    return -1;
  };

  calCanvas.addEventListener("mousedown", (e) => {
    if (e.shiftKey || e.button === 1) {
      panning = true;
      panStart = { x: e.clientX - calPanX, y: e.clientY - calPanY };
      return;
    }
    const idx = hitVertex(e);
    if (idx >= 0) {
      pushUndo();
      draggingVertex = idx;
      return;
    }
    pushUndo();
    const pt = clientToNorm(e, calCanvas);
    zonesState[activeZone].push(pt);
    renderZoneList();
    drawZones();
  });

  window.addEventListener("mousemove", (e) => {
    if (panning && panStart) {
      calPanX = e.clientX - panStart.x;
      calPanY = e.clientY - panStart.y;
      applyCalTransform();
      drawZones();
      return;
    }
    if (draggingVertex !== null && calRoom) {
      zonesState[activeZone][draggingVertex] = clientToNorm(e, calCanvas);
      drawZones();
    }
  });

  window.addEventListener("mouseup", () => {
    draggingVertex = null;
    panning = false;
    panStart = null;
  });

  calCanvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    calZoom = Math.max(1.0, Math.min(4.0, calZoom + (e.deltaY < 0 ? 0.15 : -0.15)));
    if (calZoom === 1.0) { calPanX = 0; calPanY = 0; }
    applyCalTransform();
    drawZones();
  }, { passive: false });

  const doUndo = () => {
    if (!undoStack.length) return;
    redoStack.push(JSON.stringify(zonesState));
    zonesState = JSON.parse(undoStack.pop());
    renderZoneList();
    drawZones();
  };
  const doRedo = () => {
    if (!redoStack.length) return;
    undoStack.push(JSON.stringify(zonesState));
    zonesState = JSON.parse(redoStack.pop());
    renderZoneList();
    drawZones();
  };

  document.getElementById("cp-cal-undo").addEventListener("click", doUndo);
  document.getElementById("cp-cal-redo").addEventListener("click", doRedo);
  document.getElementById("cp-cal-clear").addEventListener("click", () => {
    pushUndo();
    zonesState[activeZone] = [];
    renderZoneList();
    drawZones();
  });
  document.getElementById("cp-cal-reset-all").addEventListener("click", () => {
    pushUndo();
    zonesState = emptyZonesState();
    renderZoneList();
    drawZones();
  });
  document.getElementById("cp-cal-preview-btn").addEventListener("click", (e) => {
    calPreview = !calPreview;
    e.currentTarget.setAttribute("aria-pressed", String(calPreview));
    e.currentTarget.className = calPreview ? "btn btn-sm btn-primary" : "btn btn-sm btn-ghost";
    drawZones();
  });
  document.getElementById("cp-cal-fullscreen").addEventListener("click", () => {
    const sec = document.getElementById("cp-cal-section");
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else sec.requestFullscreen?.().catch(() => {});
  });
  document.getElementById("cp-cal-zoom-in").addEventListener("click", () => {
    calZoom = Math.min(4.0, calZoom + 0.25);
    applyCalTransform();
    drawZones();
  });
  document.getElementById("cp-cal-zoom-out").addEventListener("click", () => {
    calZoom = Math.max(1.0, calZoom - 0.25);
    if (calZoom === 1.0) { calPanX = 0; calPanY = 0; }
    applyCalTransform();
    drawZones();
  });
  document.getElementById("cp-cal-zoom-reset").addEventListener("click", () => {
    calZoom = 1.0; calPanX = 0; calPanY = 0;
    applyCalTransform();
    drawZones();
  });
  document.getElementById("cp-cal-play-btn").addEventListener("click", () => {
    if (calVideo.paused) calVideo.play().catch(() => {});
    else calVideo.pause();
  });
  calVideo.addEventListener("loadedmetadata", () => {
    calSeek.max = String(calVideo.duration || 100);
    calTime.textContent = `0.0s / ${(calVideo.duration || 0).toFixed(1)}s`;
    drawZones();
  });
  calVideo.addEventListener("timeupdate", () => {
    calSeek.value = String(calVideo.currentTime || 0);
    calTime.textContent = `${(calVideo.currentTime || 0).toFixed(1)}s / ${(calVideo.duration || 0).toFixed(1)}s`;
  });
  calSeek.addEventListener("input", () => {
    if (Number.isFinite(calVideo.duration)) calVideo.currentTime = Number(calSeek.value);
  });
  document.getElementById("cp-cal-rec-select").addEventListener("change", (e) => loadCalVideo(e.target.value));
  window.addEventListener("resize", () => calRoom && drawZones());
  document.addEventListener("keydown", (e) => {
    if (!calRoom) return;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) doRedo(); else doUndo();
    } else if (e.key === "Escape") {
      calRoom = null;
      document.getElementById("cp-cal-section").style.display = "none";
    }
  });
  document.getElementById("cp-cal-close").addEventListener("click", () => {
    calRoom = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    document.getElementById("cp-cal-section").style.display = "none";
  });
  document.getElementById("cp-cal-save").addEventListener("click", async () => {
    if (!calRoom) return;
    const saveBtn = document.getElementById("cp-cal-save");
    if (saveBtn.disabled) return;
    const payload = {
      schema_version: 2,
      camera_id: calRoom.camera_label || calRoom.room_code,
      calibration_id: `cal-${calRoom.room_code}`,
      teaching_zone: zonesState.teaching_zone.length >= 3 ? zonesState.teaching_zone : null,
      teacher_desk: zonesState.teacher_desk.length >= 3 ? zonesState.teacher_desk : null,
      board_area: zonesState.board_area.length >= 3 ? zonesState.board_area : null,
      seating_zone: zonesState.seating_zone.length >= 3 ? zonesState.seating_zone : null,
      entry_exit_doorway: zonesState.entry_exit_doorway.length >= 3 ? zonesState.entry_exit_doorway : null,
      ignore_regions: zonesState.ignore_regions.length >= 3 ? [zonesState.ignore_regions] : [],
      overlaps: [
        ["board_area", "teaching_zone"],
        ["teacher_desk", "teaching_zone"],
        ["entry_exit_doorway", "seating_zone"],
        ["entry_exit_doorway", "teaching_zone"],
      ],
    };
    saveBtn.disabled = true;
    const origText = saveBtn.textContent;
    saveBtn.textContent = "Saving…";
    try {
      const saved = await api.saveCalibration(calRoom.id, payload);
      const roomCode = saved?.room_code || calRoom.room_code;
      calRoom = null;
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      document.getElementById("cp-cal-section").style.display = "none";
      showToast(`Saved calibration for ${roomCode}.`, "success");
      await loadData();
    } catch (err) {
      showToast(err?.message || "Failed to save calibration.", "error");
    } finally {
      saveBtn.disabled = false;
      saveBtn.textContent = origText;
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
