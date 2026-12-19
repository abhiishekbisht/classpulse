"""Localhost-only human annotation tool for ClassPulse unseen-classroom evaluation.

Startup:
    .venv/bin/python -m ml.annotate_unseen
Open:
    http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
import uvicorn

DEFAULT_MANIFEST = Path(
    "private-data/external-testing/annotations/mass_doe_pending_review/"
    "9KWX452cEvk_annotation_template.json"
)

app = FastAPI(title="ClassPulse Unseen Frame Annotator", docs_url=None, redoc_url=None)
_MANIFEST_PATH = DEFAULT_MANIFEST


TEMPORAL_CATEGORIES = {
    "teacher_present",
    "teacher_absent",
    "temporarily_outside",
    "teacher_occluded",
    "role_uncertain",
    "missing_footage",
}

FRAME_REVIEW_CATEGORIES = (
    "uncertain", "seated", "occlusion", "students_only", "standing_students",
    "civil_dress_teacher", "competing_candidates", "teacher_absent",
)


class FrameAnnotationUpdate(BaseModel):
    annotator: str
    status: str  # "present" | "absent" | "uncertain" | "unreviewed"
    teacher_boxes: list[list[float]] | None = None
    scenario_tags: list[str] = []
    notes: str = ""


class TemporalIntervalItem(BaseModel):
    start_s: float
    end_s: float
    category: str
    notes: str = ""


class TemporalGroundTruthUpdate(BaseModel):
    annotator: str
    reviewed: bool = False
    already_present_at_start: bool | None = None
    still_present_at_end: bool | None = None
    observable_entry_at: float | None = None
    observable_exit_at: float | None = None
    intervals: list[TemporalIntervalItem] = []


class ManifestSelectRequest(BaseModel):
    manifest_path: str


def _pending_category_counts(frames: list[dict[str, Any]]) -> dict[str, int]:
    pending = [frame for frame in frames if frame.get("reviewed") is not True]
    counts = {category: 0 for category in ("untagged", *FRAME_REVIEW_CATEGORIES)}
    for frame in pending:
        categories = set(frame.get("scenario_tags") or [])
        if frame.get("uncertain") is True:
            categories.add("uncertain")
        if not categories:
            counts["untagged"] += 1
        for category in categories & set(FRAME_REVIEW_CATEGORIES):
            counts[category] += 1
    return counts


def _load_manifest() -> dict[str, Any]:
    if not _MANIFEST_PATH.is_file():
        raise HTTPException(404, f"Manifest not found: {_MANIFEST_PATH}")
    return json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))


def _save_manifest(data: dict[str, Any]) -> None:
    _MANIFEST_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def index():
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>ClassPulse — Unseen Frame Annotator</title>
  <style>
    body { margin:0; font-family: system-ui, sans-serif; background:#101113; color:#eef1f4; }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 16px; display: grid; gap: 14px; }
    .bar { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; background:#17191c; padding:12px 16px; border:1px solid #292c31; border-radius:8px; }
    .main { display:grid; grid-template-columns: 1fr 320px; gap: 14px; }
    @media (max-width: 900px) { .main { grid-template-columns: 1fr; } }
    .stage { position:relative; background:#07090b; border:1px solid #292c31; border-radius:8px; overflow:hidden; }
    canvas { display:block; width:100%; cursor:crosshair; }
    .panel { background:#17191c; border:1px solid #292c31; border-radius:8px; padding:14px; display:grid; gap:10px; align-content:start; }
    button { background:#23272e; color:#eef1f4; border:1px solid #353a44; border-radius:6px; padding:7px 12px; cursor:pointer; font-size:13px; }
    button.primary { background:#c0ef80; color:#101113; border-color:#c0ef80; font-weight:600; }
    button.danger { background:#5c1d27; border-color:#8a2c3b; }
    input, select { background:#101113; color:#eef1f4; border:1px solid #353a44; border-radius:6px; padding:6px 8px; }
    .mono { font-family: ui-monospace, monospace; font-size: 12px; }
  </style>
</head>
<body>
<div class="wrap">
  <div class="bar">
    <div>
      <strong>ClassPulse Localhost Annotator</strong>
      <span id="counter" class="mono" aria-live="polite" style="margin-left:12px;color:#c0ef80;">0 / 0 reviewed</span>
    </div>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
      <label class="mono">Recording: <select id="manifest-sel" style="max-width:300px;"></select></label>
      <label class="mono">Review queue: <select id="queue-filter">
        <option value="all">All pending</option>
        <option value="untagged">Unclassified — assess uncertainty</option>
        <option value="uncertain">Role uncertainty / needs review</option>
        <option value="seated">Seated</option>
        <option value="occlusion">Occlusion</option>
        <option value="students_only">Students only</option>
        <option value="standing_students">Standing students</option>
        <option value="civil_dress_teacher">Civil-dress teacher</option>
        <option value="competing_candidates">Competing candidates</option>
        <option value="teacher_absent">Teacher absent</option>
      </select></label>
      <span id="queue-summary" class="mono" aria-live="polite"></span>
      <label class="mono">Annotator: <input id="annotator" value="human_reviewer" style="width:140px;" /></label>
      <button id="prev-btn">&lt; Prev</button>
      <select id="frame-sel"></select>
      <button id="next-btn">Next &gt;</button>
      <button id="next-unrev-btn" class="primary">Next Unreviewed</button>
      <a href="/api/export" class="mono" style="color:#78a9e8;text-decoration:none;padding:6px 10px;border:1px solid #353a44;border-radius:6px;">Export JSON</a>
    </div>
  </div>

  <div class="main">
    <div class="stage">
      <canvas id="canvas"></canvas>
    </div>
    <div class="panel">
      <div class="mono" id="frame-meta"></div>
      <div style="display:grid;gap:6px;">
        <button id="mark-present" class="primary">Mark Teacher Present (save boxes)</button>
        <button id="mark-absent">Mark Verified Teacher Absent</button>
        <button id="mark-uncertain">Mark Uncertain</button>
        <button id="save-triage">Save Triage Tags (keep pending)</button>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button id="undo-box">Undo Box</button>
        <button id="clear-boxes" class="danger">Clear Boxes</button>
      </div>
      <div style="font-size:12px;color:#9299a3;">
        Tags:
        <label><input type="checkbox" class="tag" value="seated" /> seated</label>
        <label><input type="checkbox" class="tag" value="occlusion" /> occlusion</label>
        <label><input type="checkbox" class="tag" value="students_only" /> students_only</label>
        <label><input type="checkbox" class="tag" value="standing_students" /> standing_students</label>
        <label><input type="checkbox" class="tag" value="uncertain" /> role_uncertain</label>
        <label><input type="checkbox" class="tag" value="civil_dress_teacher" /> civil_dress_teacher</label>
        <label><input type="checkbox" class="tag" value="competing_candidates" /> competing_candidates</label>
        <label><input type="checkbox" class="tag" value="teacher_absent" /> teacher_absent</label>
      </div>
      <input id="notes" placeholder="Optional frame notes…" />
      <div id="boxes-list" class="mono" style="color:#9299a3;"></div>
      <div id="save-msg" class="mono" style="color:#69d7a1;"></div>
    </div>
  </div>

  <div id="temporal-section" style="background:#1c2026;border:1px solid #2b3038;border-radius:10px;padding:12px;display:grid;gap:10px;">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
      <strong>Video &amp; Temporal Interval Ground Truth</strong>
      <span id="video-status" class="mono" style="color:#9299a3;">No source video in this manifest</span>
    </div>
    <div style="display:grid;grid-template-columns:1fr 360px;gap:12px;align-items:start;">
      <div style="display:grid;gap:8px;">
        <video id="gt-video" controls preload="metadata" style="width:100%;max-height:420px;background:#000;border-radius:8px;display:none;"></video>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <span class="mono" id="video-time">t = 0.00s</span>
          <button type="button" onclick="stepVideo(-0.2)">-0.2s</button>
          <button type="button" onclick="stepVideo(0.2)">+0.2s</button>
          <button type="button" onclick="setRate(0.5)">0.5x</button>
          <button type="button" onclick="setRate(1)">1x</button>
          <button type="button" onclick="setRate(2)">2x</button>
          <button type="button" id="mark-entry-btn" title="Shortcut: E">Mark Entry (Now)</button>
          <button type="button" id="mark-exit-btn" title="Shortcut: X">Mark Exit (Now)</button>
        </div>
      </div>
      <div style="display:grid;gap:8px;">
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <label class="mono">Start(s): <input id="iv-start" type="number" step="0.01" min="0" style="width:82px;" /></label>
          <button type="button" onclick="document.getElementById('iv-start').value = currentVideoTime().toFixed(2)">Now</button>
          <label class="mono">End(s): <input id="iv-end" type="number" step="0.01" min="0" style="width:82px;" /></label>
          <button type="button" onclick="document.getElementById('iv-end').value = currentVideoTime().toFixed(2)">Now</button>
        </div>
        <input id="iv-notes" placeholder="Interval note (optional)…" />
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" class="primary" onclick="addInterval('teacher_present')">+ Present</button>
          <button type="button" onclick="addInterval('teacher_absent')">+ Absent</button>
          <button type="button" onclick="addInterval('temporarily_outside')">+ Outside</button>
          <button type="button" onclick="addInterval('teacher_occluded')">+ Occluded</button>
          <button type="button" onclick="addInterval('role_uncertain')">+ Uncertain</button>
          <button type="button" onclick="addInterval('missing_footage')">+ Missing Footage</button>
        </div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;font-size:12px;color:#c9d1d9;">
          <label><input type="checkbox" id="tg-start-present" /> Already present at start</label>
          <label><input type="checkbox" id="tg-end-present" /> Still present at end</label>
          <label style="color:#c0ef80;"><input type="checkbox" id="tg-reviewed" /> Human Verified (ready for eval)</label>
        </div>
        <div class="mono" style="font-size:11px;color:#9299a3;">Entry(s): <span id="tg-entry">N/A</span> | Exit(s): <span id="tg-exit">N/A</span></div>
        <div id="intervals-list" style="display:grid;gap:4px;max-height:160px;overflow:auto;"></div>
        <div style="display:flex;gap:8px;align-items:center;">
          <button type="button" id="save-temporal-btn" class="primary">Save Temporal GT</button>
          <span id="temporal-msg" class="mono" style="color:#69d7a1;"></span>
        </div>
      </div>
    </div>
  </div>
</div>
<script>
let manifest = null;
let idx = 0;
let boxes = [];
let img = new Image();
let dragStart = null;
let temporalGt = { annotator: "", reviewed: false, already_present_at_start: null, still_present_at_end: null, observable_entry_at: null, observable_exit_at: null, intervals: [] };
const canvas = document.getElementById("canvas");
const ctx = canvas.getContext("2d");
const gtVideo = document.getElementById("gt-video");

function currentVideoTime() {
  return gtVideo && !Number.isNaN(gtVideo.currentTime) ? gtVideo.currentTime : 0;
}
function stepVideo(delta) {
  if (!gtVideo || !gtVideo.src) return;
  gtVideo.currentTime = Math.max(0, (gtVideo.currentTime || 0) + delta);
}
function setRate(r) {
  if (gtVideo) gtVideo.playbackRate = r;
}
if (gtVideo) {
  gtVideo.addEventListener("timeupdate", () => {
    document.getElementById("video-time").textContent = `t = ${currentVideoTime().toFixed(2)}s`;
  });
}

async function loadManifestList() {
  const res = await fetch("/api/manifests");
  const data = await res.json();
  const msel = document.getElementById("manifest-sel");
  msel.replaceChildren();
  const grouped = new Map();
  for (const item of data.manifests || []) {
    if (!grouped.has(item.group)) grouped.set(item.group, []);
    grouped.get(item.group).push(item);
  }
  for (const [group, items] of grouped) {
    const optgroup = document.createElement("optgroup");
    optgroup.label = group;
    for (const item of items) {
      const option = document.createElement("option");
      option.value = item.path;
      const unclassified = item.pending_categories.untagged || 0;
      option.textContent = `${item.name} (${item.reviewed_frames}/${item.total_frames}; ${item.pending_frames} pending, ${unclassified} unclassified)`;
      option.selected = item.active;
      optgroup.appendChild(option);
    }
    msel.appendChild(optgroup);
  }
}

document.getElementById("manifest-sel").onchange = async (e) => {
  await fetch("/api/manifests/select", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ manifest_path: e.target.value }),
  });
  await load();
};

function frameMatchesQueue(frame, category) {
  if (frame.reviewed) return false;
  if (category === "all") return true;
  const tags = Array.isArray(frame.scenario_tags) ? frame.scenario_tags : [];
  if (category === "uncertain") return frame.uncertain === true || tags.includes("uncertain");
  if (category === "untagged") return !frame.uncertain && tags.length === 0;
  return tags.includes(category);
}

function frameOptionLabel(frame, index) {
  const tags = Array.isArray(frame.scenario_tags) ? frame.scenario_tags : [];
  const category = frame.uncertain ? "uncertain" : tags.join(", ") || "unclassified";
  return `${index + 1}: ${frame.id} ${frame.reviewed ? "✓ reviewed" : `pending · ${category}`}`;
}

function renderFrameOptions() {
  const sel = document.getElementById("frame-sel");
  sel.replaceChildren();
  (manifest.frames || []).forEach((frame, index) => {
    const option = document.createElement("option");
    option.value = String(index);
    option.textContent = frameOptionLabel(frame, index);
    sel.appendChild(option);
  });
  if ((manifest.frames || []).length && idx < manifest.frames.length) {
    sel.value = String(idx);
  }
}

function updateQueueSummary() {
  const frames = manifest.frames || [];
  const category = document.getElementById("queue-filter").value;
  const matching = frames.filter(frame => frameMatchesQueue(frame, category)).length;
  const counts = ["untagged", ...[
    "uncertain", "seated", "occlusion", "students_only", "standing_students",
    "civil_dress_teacher", "competing_candidates", "teacher_absent",
  ]]
    .map(name => {
      const count = frames.filter(frame => frameMatchesQueue(frame, name)).length;
      return count ? `${name}: ${count}` : null;
    })
    .filter(Boolean);
  document.getElementById("queue-summary").textContent =
    `${matching} pending · ${counts.join(" · ") || "no uncertainty tags"}`;
}

async function load() {
  await loadManifestList();
  const res = await fetch("/api/manifest");
  manifest = await res.json();
  const frames = manifest.frames || [];
  renderFrameOptions();
  updateCounter();
  if (frames.length > 0) {
    const firstUnrev = frames.findIndex(f => !f.reviewed);
    selectFrame(firstUnrev >= 0 ? firstUnrev : 0);
  } else {
    canvas.width = 640;
    canvas.height = 180;
    ctx.fillStyle = "#0e1013";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#9299a3";
    ctx.font = "14px sans-serif";
    ctx.fillText("No frame samples in this manifest — use Video & Temporal GT below.", 24, 96);
    document.getElementById("frame-meta").textContent = `${manifest.dataset || "manifest"} | 0 frames`;
    document.getElementById("boxes-list").textContent = "N/A";
    document.getElementById("save-msg").textContent = "";
  }
  await loadTemporal();
}

function updateCounter() {
  const frames = manifest.frames || [];
  const rev = frames.filter(f => f.reviewed).length;
  document.getElementById("counter").textContent = `${rev} / ${frames.length} reviewed · ${frames.length - rev} pending`;
  renderFrameOptions();
  updateQueueSummary();
}

function selectFrame(i) {
  const frames = manifest.frames || [];
  if (!frames.length) return;
  idx = Math.max(0, Math.min(frames.length - 1, i));
  document.getElementById("frame-sel").value = String(idx);
  const f = manifest.frames[idx];
  boxes = Array.isArray(f.teacher_boxes) ? f.teacher_boxes.map(b => [...b]) : [];
  document.getElementById("notes").value = f.notes || "";
  document.querySelectorAll(".tag").forEach(cb => { cb.checked = (f.scenario_tags || []).includes(cb.value); });
  document.getElementById("frame-meta").textContent = `${f.id} | t=${f.timestamp_s}s | ${f.width}x${f.height} | reviewed=${f.reviewed}`;
  document.getElementById("save-msg").textContent = "";
  img = new Image();
  img.onload = () => draw();
  img.src = `/api/frame/${idx}/image`;
  renderBoxes();
}

function draw(previewBox = null) {
  const f = manifest.frames[idx];
  canvas.width = f.width;
  canvas.height = f.height;
  ctx.drawImage(img, 0, 0, f.width, f.height);
  ctx.lineWidth = 2;
  boxes.forEach(([x1, y1, x2, y2], i) => {
    ctx.strokeStyle = "#10B981";
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    ctx.fillStyle = "#10B981";
    ctx.fillText(`Teacher #${i + 1}`, x1 + 4, Math.max(12, y1 - 4));
  });
  if (previewBox) {
    const [x1, y1, x2, y2] = previewBox;
    ctx.strokeStyle = "#c0ef80";
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
  }
}

function renderBoxes() {
  document.getElementById("boxes-list").textContent = boxes.length ? boxes.map(b => `[${b.map(v => Math.round(v)).join(", ")}]`).join(" | ") : "No boxes drawn";
}

function canvasCoords(e) {
  const r = canvas.getBoundingClientRect();
  return [
    Math.max(0, Math.min(canvas.width, (e.clientX - r.left) * (canvas.width / r.width))),
    Math.max(0, Math.min(canvas.height, (e.clientY - r.top) * (canvas.height / r.height))),
  ];
}

canvas.addEventListener("mousedown", (e) => { dragStart = canvasCoords(e); });
canvas.addEventListener("mousemove", (e) => {
  if (!dragStart) return;
  const [x, y] = canvasCoords(e);
  draw([Math.min(dragStart[0], x), Math.min(dragStart[1], y), Math.max(dragStart[0], x), Math.max(dragStart[1], y)]);
});
canvas.addEventListener("mouseup", (e) => {
  if (!dragStart) return;
  const [x, y] = canvasCoords(e);
  const b = [Math.round(Math.min(dragStart[0], x)), Math.round(Math.min(dragStart[1], y)), Math.round(Math.max(dragStart[0], x)), Math.round(Math.max(dragStart[1], y))];
  dragStart = null;
  if (b[2] - b[0] >= 6 && b[3] - b[1] >= 6) {
    boxes.push(b);
    renderBoxes();
  }
  draw();
});

async function saveFrame(status) {
  const annotator = document.getElementById("annotator").value.trim() || "human_reviewer";
  const tags = Array.from(document.querySelectorAll(".tag:checked")).map(c => c.value);
  const notes = document.getElementById("notes").value;
  const res = await fetch(`/api/frame/${idx}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ annotator, status, teacher_boxes: boxes, scenario_tags: tags, notes }),
  });
  const data = await res.json();
  if (!res.ok) {
    document.getElementById("save-msg").textContent = data.detail || "Save failed";
    return;
  }
  manifest.frames[idx] = data.frame;
  updateCounter();
  document.getElementById("save-msg").textContent = `Saved (${status})`;
}

document.getElementById("mark-present").onclick = () => saveFrame("present");
document.getElementById("mark-absent").onclick = () => { boxes = []; renderBoxes(); draw(); saveFrame("absent"); };
document.getElementById("mark-uncertain").onclick = () => saveFrame("uncertain");
document.getElementById("save-triage").onclick = () => saveFrame("unreviewed");
document.getElementById("undo-box").onclick = () => { boxes.pop(); renderBoxes(); draw(); };
document.getElementById("clear-boxes").onclick = () => { boxes = []; renderBoxes(); draw(); };
document.getElementById("prev-btn").onclick = () => selectFrame(idx - 1);
document.getElementById("next-btn").onclick = () => selectFrame(idx + 1);
document.getElementById("frame-sel").onchange = (e) => selectFrame(Number(e.target.value));
document.getElementById("queue-filter").onchange = updateQueueSummary;
document.getElementById("next-unrev-btn").onclick = () => {
  const frames = manifest.frames || [];
  const category = document.getElementById("queue-filter").value;
  const candidates = frames.map((frame, i) => ({frame, i}))
    .filter(({frame}) => frameMatchesQueue(frame, category));
  if (!candidates.length) {
    document.getElementById("save-msg").textContent = "No pending frames in this review queue.";
    return;
  }
  const next = candidates.find(({i}) => i > idx) || candidates[0];
  selectFrame(next.i);
};

async function loadTemporal() {
  const res = await fetch("/api/temporal-intervals");
  temporalGt = await res.json();
  if (!Array.isArray(temporalGt.intervals)) temporalGt.intervals = [];
  document.getElementById("tg-start-present").checked = Boolean(temporalGt.already_present_at_start);
  document.getElementById("tg-end-present").checked = Boolean(temporalGt.still_present_at_end);
  document.getElementById("tg-reviewed").checked = Boolean(temporalGt.reviewed);
  document.getElementById("tg-entry").textContent = temporalGt.observable_entry_at != null ? `${temporalGt.observable_entry_at}s` : "N/A";
  document.getElementById("tg-exit").textContent = temporalGt.observable_exit_at != null ? `${temporalGt.observable_exit_at}s` : "N/A";
  if (manifest && manifest.source_video) {
    gtVideo.style.display = "block";
    gtVideo.src = `/api/video?t=${Date.now()}`;
    document.getElementById("video-status").textContent = `${manifest.source_video} (${manifest.duration_s || "?"}s)`;
  } else {
    gtVideo.style.display = "none";
    gtVideo.removeAttribute("src");
    document.getElementById("video-status").textContent = "No source video in this manifest";
  }
  renderIntervals();
}

function renderIntervals() {
  const list = document.getElementById("intervals-list");
  if (!temporalGt.intervals.length) {
    list.innerHTML = `<div class="mono" style="color:#9299a3;">No temporal intervals recorded yet.</div>`;
    return;
  }
  list.innerHTML = temporalGt.intervals.map((iv, i) => `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;background:#262b33;padding:4px 8px;border-radius:6px;">
      <span class="mono" style="font-size:11px;">[${Number(iv.start_s).toFixed(2)}s - ${Number(iv.end_s).toFixed(2)}s] <strong>${iv.category}</strong> ${iv.notes ? "(" + iv.notes + ")" : ""}</span>
      <button type="button" class="danger" style="padding:2px 6px;font-size:11px;" onclick="removeInterval(${i})">Del</button>
    </div>
  `).join("");
}

function removeInterval(i) {
  temporalGt.intervals.splice(i, 1);
  renderIntervals();
  saveTemporal(true);
}

function addInterval(category) {
  const start = parseFloat(document.getElementById("iv-start").value);
  const end = parseFloat(document.getElementById("iv-end").value);
  const notes = document.getElementById("iv-notes").value.trim();
  if (Number.isNaN(start) || Number.isNaN(end) || end <= start || start < 0) {
    document.getElementById("temporal-msg").textContent = "Invalid start/end seconds";
    return;
  }
  temporalGt.intervals.push({ start_s: start, end_s: end, category, notes });
  temporalGt.intervals.sort((a, b) => a.start_s - b.start_s);
  document.getElementById("iv-start").value = end.toFixed(2);
  document.getElementById("iv-end").value = "";
  renderIntervals();
  saveTemporal(true);
}

document.getElementById("mark-entry-btn").onclick = () => {
  const now = Number(currentVideoTime().toFixed(2));
  temporalGt.observable_entry_at = now;
  document.getElementById("iv-start").value = now.toFixed(2);
  document.getElementById("tg-entry").textContent = `${now}s`;
  saveTemporal(true);
};

document.getElementById("mark-exit-btn").onclick = () => {
  const now = Number(currentVideoTime().toFixed(2));
  temporalGt.observable_exit_at = now;
  document.getElementById("iv-end").value = now.toFixed(2);
  document.getElementById("tg-exit").textContent = `${now}s`;
  saveTemporal(true);
};

async function saveTemporal(isAuto = false) {
  const payload = {
    annotator: document.getElementById("annotator").value.trim() || "human_reviewer",
    reviewed: document.getElementById("tg-reviewed").checked,
    already_present_at_start: document.getElementById("tg-start-present").checked,
    still_present_at_end: document.getElementById("tg-end-present").checked,
    observable_entry_at: temporalGt.observable_entry_at,
    observable_exit_at: temporalGt.observable_exit_at,
    intervals: temporalGt.intervals,
  };
  const res = await fetch("/api/temporal-intervals", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    document.getElementById("temporal-msg").textContent = data.detail || "Temporal save failed";
    return;
  }
  temporalGt = data.temporal_ground_truth;
  renderIntervals();
  document.getElementById("temporal-msg").textContent = isAuto ? "Autosaved temporal GT" : "Saved temporal GT";
}

document.getElementById("save-temporal-btn").onclick = () => saveTemporal(false);
document.addEventListener("keydown", (e) => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
  if (e.code === "Space" && gtVideo && gtVideo.src) {
    e.preventDefault();
    if (gtVideo.paused) gtVideo.play(); else gtVideo.pause();
  } else if (e.key === "ArrowLeft" && gtVideo && gtVideo.src) {
    stepVideo(-0.5);
  } else if (e.key === "ArrowRight" && gtVideo && gtVideo.src) {
    stepVideo(0.5);
  } else if (e.key === "e" || e.key === "E") {
    document.getElementById("mark-entry-btn").click();
  } else if (e.key === "x" || e.key === "X") {
    document.getElementById("mark-exit-btn").click();
  }
});

load();
</script>
</body>
</html>"""


@app.get("/api/manifest")
def get_manifest():
    return _load_manifest()


@app.get("/api/video")
def get_manifest_video():
    data = _load_manifest()
    src = data.get("source_video")
    if not src:
        raise HTTPException(404, "No source_video configured in active manifest")
    root = Path("private-data").resolve()
    candidate = Path(src).resolve()
    if root not in candidate.parents or not candidate.is_file():
        raise HTTPException(404, "Source video not found inside private-data/")
    return FileResponse(candidate, media_type="video/mp4")


@app.get("/api/frame/{frame_idx}/image")
def get_frame_image(frame_idx: int):
    data = _load_manifest()
    frames = data.get("frames", [])
    if frame_idx < 0 or frame_idx >= len(frames):
        raise HTTPException(404, "Frame index out of range")
    img_path = Path(frames[frame_idx]["frame_file"])
    if not img_path.is_file():
        raise HTTPException(404, "Frame image not found")
    return FileResponse(img_path, media_type="image/jpeg")


@app.post("/api/frame/{frame_idx}")
def update_frame(frame_idx: int, payload: FrameAnnotationUpdate):
    data = _load_manifest()
    frames = data.get("frames", [])
    if frame_idx < 0 or frame_idx >= len(frames):
        raise HTTPException(404, "Frame index out of range")
    frame = frames[frame_idx]
    w = int(frame["width"])
    h = int(frame["height"])
    boxes = payload.teacher_boxes or []
    for b in boxes:
        if len(b) != 4 or not (0 <= b[0] < b[2] <= w and 0 <= b[1] < b[3] <= h):
            raise HTTPException(422, f"Invalid bounding box {b} for {w}x{h} frame")
    if payload.status == "unreviewed":
        if frame.get("reviewed") is True:
            raise HTTPException(409, "Triage tags cannot change a reviewed frame")
    elif payload.status == "present":
        if not boxes:
            raise HTTPException(422, "At least one teacher bounding box is required for 'present'")
        frame["teacher_boxes"] = boxes
        frame["verified_absent"] = False
        frame["uncertain"] = False
        frame["reviewed"] = True
    elif payload.status == "absent":
        frame["teacher_boxes"] = []
        frame["verified_absent"] = True
        frame["uncertain"] = False
        frame["reviewed"] = True
    elif payload.status == "uncertain":
        frame["teacher_boxes"] = boxes or None
        frame["verified_absent"] = None
        frame["uncertain"] = True
        frame["reviewed"] = True
    else:
        raise HTTPException(422, "status must be present, absent, uncertain, or unreviewed")
    frame["annotator"] = payload.annotator.strip() or "human_reviewer"
    frame["scenario_tags"] = payload.scenario_tags
    frame["notes"] = payload.notes
    _save_manifest(data)
    return {"frame": frame}


@app.get("/api/manifests")
def list_manifests():
    ann_root = Path("private-data/external-testing/annotations").resolve()
    files = sorted(ann_root.rglob("*_annotation_template.json")) if ann_root.is_dir() else []
    out = []
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            frames = d.get("frames", [])
            reviewed = sum(1 for f in frames if f.get("reviewed"))
            pending = [f for f in frames if f.get("reviewed") is not True]
            parent = p.parent.name
            group = {
                "mass_doe_pending_review": "Mass DOE",
                "unseen_pending_review": "MIT OCW",
                "college_cctv": "College CCTV",
            }.get(parent, "Other")
            out.append({
                "path": str(p.relative_to(Path.cwd())),
                "name": p.name,
                "group": group,
                "total_frames": len(frames),
                "reviewed_frames": reviewed,
                "pending_frames": len(pending),
                "pending_categories": _pending_category_counts(frames),
                "active": p.resolve() == _MANIFEST_PATH.resolve(),
            })
        except Exception:
            continue
    return {"manifests": out, "active": str(_MANIFEST_PATH)}


@app.post("/api/manifests/select")
def select_manifest(payload: ManifestSelectRequest):
    global _MANIFEST_PATH
    ann_root = Path("private-data/external-testing/annotations").resolve()
    candidate = Path(payload.manifest_path).resolve()
    if ann_root not in candidate.parents or not candidate.is_file():
        raise HTTPException(400, "Manifest must reside inside private-data/external-testing/annotations/")
    _MANIFEST_PATH = candidate
    return {"active": str(_MANIFEST_PATH)}


@app.get("/api/temporal-intervals")
def get_temporal_intervals():
    data = _load_manifest()
    return data.get("temporal_ground_truth") or {
        "annotator": "",
        "reviewed": False,
        "already_present_at_start": None,
        "still_present_at_end": None,
        "observable_entry_at": None,
        "observable_exit_at": None,
        "intervals": [],
    }


@app.put("/api/temporal-intervals")
def update_temporal_intervals(payload: TemporalGroundTruthUpdate):
    data = _load_manifest()
    duration_s = data.get("duration_s")
    ordered = sorted(payload.intervals, key=lambda x: (x.start_s, x.end_s))
    prev_end = 0.0
    for item in ordered:
        if item.category not in TEMPORAL_CATEGORIES:
            raise HTTPException(422, f"Unsupported temporal category: {item.category}")
        if item.end_s <= item.start_s or item.start_s < 0:
            raise HTTPException(422, f"Invalid interval [{item.start_s}, {item.end_s})")
        if duration_s is not None and item.end_s > float(duration_s) + 1e-3:
            raise HTTPException(422, f"Interval end {item.end_s} exceeds source duration {duration_s}")
        if item.start_s < prev_end - 1e-6:
            raise HTTPException(422, f"Overlapping temporal interval at {item.start_s} < {prev_end}")
        prev_end = item.end_s
    data["temporal_ground_truth"] = {
        "annotator": payload.annotator.strip() or "human_reviewer",
        "reviewed": bool(payload.reviewed),
        "already_present_at_start": payload.already_present_at_start,
        "still_present_at_end": payload.still_present_at_end,
        "observable_entry_at": payload.observable_entry_at,
        "observable_exit_at": payload.observable_exit_at,
        "intervals": [item.model_dump() for item in ordered],
    }
    _save_manifest(data)
    return {"temporal_ground_truth": data["temporal_ground_truth"]}


@app.get("/api/export")
def export_manifest():
    return FileResponse(_MANIFEST_PATH, filename=_MANIFEST_PATH.name, media_type="application/json")


def main() -> None:
    global _MANIFEST_PATH
    parser = argparse.ArgumentParser(description="Localhost-only human annotation server for ClassPulse.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    _MANIFEST_PATH = args.manifest
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
