'use strict';

const $ = id => document.getElementById(id);
const put = (id, v) => { const el = $(id); if (el) el.textContent = v; };
const tm = s => (s == null || Number.isNaN(Number(s))) ? '—' : `${Math.floor(s / 60)}m ${Math.floor(s % 60).toString().padStart(2, '0')}s`;
const pc = x => (x == null || Number.isNaN(Number(x))) ? '—' : `${(Number(x) * 100).toFixed(1)}%`;

const VIEW_TITLES = {
  overview: 'Overview',
  recordings: 'Recordings',
  live: 'Live Monitor',
  exam: 'Exam Diagnostics',
  timetable: 'Timetable',
  reports: 'Reports',
  history: 'Session History',
  evaluation: 'Model Evaluation',
  calibration: 'Calibration',
  settings: 'Settings',
};

let mode = 'demo';
let busy = false;
let current = null;
let lastLoadedVideoSource = null;
let lastSyncedSessionId = null;
let legacySessionChecked = false;
let timetableEntries = [];
let uploadRequest = null;
let selectedUpload = null;
let refreshTimer = null;
let examTimer = null;
let currentExamRun = null;
let detectionHistorySessionId = null;
const detectionHistoryWindows = [];
const detectionInflight = new Set();

const formatPeriod = p => {
  if (!p) return null;
  const s = String(p).trim();
  return /^P/i.test(s) ? s : `P${s}`;
};

function td(row, value) {
  const cell = document.createElement('td');
  cell.textContent = value ?? '—';
  row.append(cell);
  return cell;
}

function makeBadge(text, tone = '') {
  const span = document.createElement('span');
  span.className = `badge ${tone}`.trim();
  span.textContent = text;
  return span;
}

function confidenceBandColor(conf) {
  if (conf == null) return '#475467';
  if (conf >= 0.90) return '#0a6c45';
  if (conf >= 0.70) return '#b96c00';
  return '#b42318';
}

/* ---------- Navigation & Hash Routing ---------- */

function activateView(viewId, { updateHash = true } = {}) {
  if (!VIEW_TITLES[viewId]) viewId = 'overview';
  document.querySelectorAll('.nav-btn').forEach(btn => {
    const active = btn.dataset.view === viewId;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-current', active ? 'page' : 'false');
  });
  document.querySelectorAll('.view').forEach(sec => {
    sec.classList.toggle('active', sec.id === viewId);
  });
  put('page-title', VIEW_TITLES[viewId]);
  put('crumb', `Operations / ${VIEW_TITLES[viewId]}`);
  if (updateHash && window.location.hash !== `#${viewId}`) {
    history.replaceState(null, '', `#${viewId}`);
  }
  const nav = $('nav-list');
  if (nav.classList.contains('open')) {
    nav.classList.remove('open');
    $('menu-toggle').setAttribute('aria-expanded', 'false');
  }

  if (viewId === 'recordings') refreshRecordings(false);
  else if ($('recording-player').hasAttribute('src')) clearPreview();

  if (viewId === 'live') loadMonitorOptions().catch(e => put('worker-status', e.message));
  if (viewId === 'exam') {
    loadExamOptions().catch(() => {});
    refreshExamStatus().catch(() => {});
  }
  if (viewId === 'timetable') loadTimetable();
  if (viewId === 'reports') loadReports();
  if (viewId === 'history') loadHistory();
  if (viewId === 'evaluation') loadEvaluation();
  if (viewId === 'calibration') loadCalibration();
  if (viewId === 'settings') loadHealth();
}

$('menu-toggle').onclick = () => {
  const nav = $('nav-list');
  const isOpen = nav.classList.toggle('open');
  $('menu-toggle').setAttribute('aria-expanded', String(isOpen));
};

document.querySelectorAll('.nav-btn').forEach(btn => {
  btn.onclick = () => activateView(btn.dataset.view);
});

/* ---------- F22 Stale-State Clearing & Overlay Rendering ---------- */

function clearLiveStage() {
  const canvas = $('live-overlay');
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const video = $('live-video');
  if (video.hasAttribute('src')) {
    video.pause();
    video.removeAttribute('src');
    video.load();
  }
  video.hidden = true;
  lastLoadedVideoSource = null;
}

function clearStaleSessionState(message) {
  current = null;
  detectionHistorySessionId = null;
  detectionHistoryWindows.length = 0;
  detectionInflight.clear();
  $('monitor-stop').disabled = true;
  put('banner', message);
  $('banner').className = 'banner error';
  $('provisional-banner').hidden = true;
  put('session-subtitle', 'No session available');
  for (const id of [
    'present', 'confidence', 'role-state-summary', 'ratio', 'criterion-line',
    'bounds', 'start', 'arrival', 'end-status-kpi', 'schedule-summary',
    'elapsed', 'model-info', 'limitations', 'live-summary', 'live-raw-panel',
    'live-role-panel', 'live-health-panel',
  ]) {
    put(id, '—');
  }
  put('live-metrics', 'Device, coverage, latency, and memory appear when a session runs.');
  put('bounding-box', 'No active detection overlay.');
  put('worker-events', '');
  $('timeline').replaceChildren();
  $('durations').replaceChildren();
  $('live-table').replaceChildren();
  $('reports-table').replaceChildren();
  clearLiveStage();
}

function findFrameNearTime(sessionData, tSec, maxDelta = 0.75) {
  if (!sessionData || tSec == null || !Number.isFinite(tSec)) return null;
  const candidates = [];
  if (detectionHistorySessionId === sessionData.session_id) {
    for (const win of detectionHistoryWindows) candidates.push(...(win.frames || []));
  }
  if (Array.isArray(sessionData.recent_frames)) candidates.push(...sessionData.recent_frames);
  if (sessionData.frame && sessionData.frame.source_video_seconds != null) candidates.push(sessionData.frame);
  let best = null;
  let bestDiff = Infinity;
  for (const item of candidates) {
    if (item?.source_video_seconds == null) continue;
    const diff = Math.abs(item.source_video_seconds - tSec);
    if (diff < bestDiff) {
      bestDiff = diff;
      best = item;
    }
  }
  return bestDiff <= maxDelta ? best : null;
}

function maybeFetchDetectionWindow(sessionData, tSec) {
  const sid = sessionData?.session_id;
  if (!sid || !Number.isFinite(tSec)) return;
  if ((sessionData.detection_history_count || 0) <= (sessionData.recent_frames?.length || 0)) return;
  if (detectionHistorySessionId !== sid) {
    detectionHistorySessionId = sid;
    detectionHistoryWindows.length = 0;
    detectionInflight.clear();
  }
  const bucket = Math.floor(Math.max(0, tSec) / 30);
  if (detectionHistoryWindows.some(w => w.bucket === bucket)) return;
  if (detectionInflight.has(bucket)) return;
  detectionInflight.add(bucket);
  const start = Math.max(0, bucket * 30 - 1.5);
  const end = (bucket + 1) * 30 + 1.5;
  fetch(`/api/monitor/${encodeURIComponent(sid)}/detections?start=${start}&end=${end}&limit=200`, { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null))
    .then(data => {
      if (!data || current?.session_id !== sid) return;
      detectionHistoryWindows.push({ bucket, frames: data.frames || [] });
      while (detectionHistoryWindows.length > 6) detectionHistoryWindows.shift();
      syncLiveOverlayToCurrentVideoTime();
    })
    .catch(() => {})
    .finally(() => detectionInflight.delete(bucket));
}

function paintLiveCanvas(ctx, canvas, detections, cameraHealth, teacherPresent, { drawGrid = false } = {}) {
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  if (drawGrid) {
    ctx.fillStyle = '#121c21';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = '#24353d';
    ctx.lineWidth = 1;
    for (let i = 1; i < 4; i++) {
      ctx.beginPath();
      ctx.moveTo((canvas.width * i) / 4, 0);
      ctx.lineTo((canvas.width * i) / 4, canvas.height);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, (canvas.height * i) / 4);
      ctx.lineTo(canvas.width, (canvas.height * i) / 4);
      ctx.stroke();
    }
  }

  if (cameraHealth === 'no_data' || teacherPresent === 'N/A') {
    ctx.fillStyle = 'rgba(19, 32, 38, 0.85)';
    ctx.fillRect(10, 10, 290, 28);
    ctx.fillStyle = '#e5edf0';
    ctx.font = '12px -apple-system, sans-serif';
    ctx.fillText('CAMERA NO DATA / NO CURRENT SAMPLE', 18, 28);
    return;
  }

  for (const det of detections) {
    const [x1, y1, x2, y2] = det.box_xyxy || [];
    if (x1 == null) continue;
    const color = confidenceBandColor(det.confidence);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.strokeRect(x1, y1, Math.max(2, x2 - x1), Math.max(2, y2 - y1));
    const tag = `${det.track_id || 'cand'} ${det.confidence_percent != null ? det.confidence_percent.toFixed(1) : '?'}%${det.role_confirmed ? ' [ROLE]' : ''}`;
    ctx.font = 'bold 12px -apple-system, sans-serif';
    const tw = ctx.measureText(tag).width + 10;
    const ty = Math.max(20, y1);
    ctx.fillStyle = color;
    ctx.fillRect(x1, ty - 18, tw, 18);
    ctx.fillStyle = '#ffffff';
    ctx.fillText(tag, x1 + 5, ty - 5);
  }
}

function syncLiveOverlayToCurrentVideoTime() {
  const video = $('live-video');
  const canvas = $('live-overlay');
  const ctx = canvas.getContext('2d');
  if (!current || video.hidden || current.source_mode !== 'recorded_neural' || !current.source_id) return;
  const fw = video.videoWidth || current.frame?.frame_width || 640;
  const fh = video.videoHeight || current.frame?.frame_height || 480;
  $('live-stage').style.aspectRatio = `${fw} / ${fh}`;
  if (canvas.width !== fw || canvas.height !== fh) {
    canvas.width = fw;
    canvas.height = fh;
  }
  const vTime = Number.isFinite(video.currentTime) ? video.currentTime : 0;
  if (video.dataset.annotatedActive === '1') {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    put('live-stage-note', `Annotated H.264 MP4 · video ${vTime.toFixed(2)}s`);
    return;
  }
  const match = findFrameNearTime(current, vTime, 0.75);
  if (match) {
    const dets = (match.camera_health === 'no_data' || match.teacher_present === 'N/A' || match.teacher_present === 'NO')
      ? []
      : (Array.isArray(match.detections) ? match.detections : []);
    paintLiveCanvas(ctx, canvas, dets, match.camera_health || 'healthy', match.teacher_present ?? 'NO', { drawGrid: false });
    put('live-stage-note', `Recorded playback · video ${vTime.toFixed(2)}s (sample ${match.source_video_seconds.toFixed(2)}s)`);
    put('bounding-box', dets.length
      ? dets.map(d => `${d.track_id || 'cand'} ${d.confidence_percent}% [${d.box_xyxy.join(', ')}]`).join(' | ')
      : `Video ${vTime.toFixed(2)}s: No active detection box on sampled frame.`);
    const topDet = dets[0];
    if ($('live-role-factors') && topDet) {
      put('live-role-factors', `Seeked sample (${topDet.track_id || 'cand'}): conf=${topDet.confidence_percent}%, role_confirmed=${Boolean(topDet.role_confirmed)} (uncalibrated)`);
    }
  } else {
    maybeFetchDetectionWindow(current, vTime);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    put('live-stage-note', `Recorded playback · video ${vTime.toFixed(2)}s (no sample at this timestamp)`);
    put('bounding-box', 'No active detection box on current video timestamp.');
  }
}

$('live-video').onloadeddata = syncLiveOverlayToCurrentVideoTime;
$('live-video').onseeked = syncLiveOverlayToCurrentVideoTime;
$('live-video').ontimeupdate = syncLiveOverlayToCurrentVideoTime;

if ($('export-annotated-btn')) {
  $('export-annotated-btn').onclick = async () => {
    if (!current || !current.session_id) return;
    const btn = $('export-annotated-btn');
    btn.disabled = true;
    btn.textContent = 'Exporting MP4…';
    try {
      const res = await fetch(`/api/monitor/${encodeURIComponent(current.session_id)}/export-annotated-mp4`, { method: 'POST' });
      const r = await res.json();
      if (!res.ok) throw new Error(r.detail || `Export failed (${res.status})`);
      const video = $('live-video');
      video.dataset.annotatedUrl = r.url;
      video.dataset.annotatedSession = current.session_id;
      const dl = $('download-annotated-link');
      if (dl) {
        dl.href = r.url;
        dl.style.display = 'inline-flex';
      }
      if ($('toggle-annotated-btn')) $('toggle-annotated-btn').disabled = false;
      put('live-stage-note', `Exported VisionTrack H.264 MP4 (${r.frames_written} frames)`);
    } catch (e) {
      const err = $('monitor-error');
      if (err) { err.hidden = false; err.textContent = e.message; }
    } finally {
      btn.disabled = false;
      btn.textContent = 'Export annotated MP4';
    }
  };
}

if ($('toggle-annotated-btn')) {
  $('toggle-annotated-btn').onclick = () => {
    const video = $('live-video');
    const togBtn = $('toggle-annotated-btn');
    if (!video.dataset.annotatedUrl) return;
    const t = Number.isFinite(video.currentTime) ? video.currentTime : 0;
    const nextActive = video.dataset.annotatedActive !== '1';
    video.dataset.annotatedActive = nextActive ? '1' : '0';
    togBtn.textContent = nextActive ? 'Show original video' : 'Show annotated MP4';
    const targetSrc = nextActive ? video.dataset.annotatedUrl : `/api/recordings/${encodeURIComponent(current.source_id)}/media`;
    lastLoadedVideoSource = targetSrc;
    video.src = targetSrc;
    video.onloadedmetadata = () => { try { video.currentTime = t; } catch (_) {} };
    syncLiveOverlayToCurrentVideoTime();
  };
}

function drawLiveOverlay(sessionData) {
  const canvas = $('live-overlay');
  const video = $('live-video');
  const stage = $('live-stage');
  const ctx = canvas.getContext('2d');
  const frame = sessionData.frame || {};
  const detections = Array.isArray(frame.detections) ? frame.detections : [];
  const sourceMode = sessionData.source_mode || (sessionData.scripted ? 'synthetic_demo' : 'recorded_neural');
  const fw = (sourceMode === 'recorded_neural' && video.videoWidth) || frame.frame_width || 640;
  const fh = (sourceMode === 'recorded_neural' && video.videoHeight) || frame.frame_height || 480;

  stage.style.aspectRatio = `${fw} / ${fh}`;
  if (canvas.width !== fw || canvas.height !== fh) {
    canvas.width = fw;
    canvas.height = fh;
  }

  if (sourceMode === 'recorded_neural' && sessionData.source_id) {
    const expBtn = $('export-annotated-btn');
    const togBtn = $('toggle-annotated-btn');
    if (expBtn) expBtn.disabled = !sessionData.session_id || sessionData.lifecycle === 'RUNNING';
    if (togBtn && video.dataset.annotatedUrl && video.dataset.annotatedSession === sessionData.session_id) {
      togBtn.disabled = false;
    } else if (togBtn) {
      togBtn.disabled = true;
      video.dataset.annotatedActive = '0';
      togBtn.textContent = 'Show annotated MP4';
    }
    const mediaUrl = (video.dataset.annotatedActive === '1' && video.dataset.annotatedUrl)
      ? video.dataset.annotatedUrl
      : `/api/recordings/${encodeURIComponent(sessionData.source_id)}/media`;
    const sourceChanged = lastLoadedVideoSource !== mediaUrl || lastSyncedSessionId !== sessionData.session_id;
    if (lastLoadedVideoSource !== mediaUrl) {
      lastLoadedVideoSource = mediaUrl;
      video.src = mediaUrl;
      video.hidden = false;
    } else if (video.hidden) {
      video.hidden = false;
    }
    lastSyncedSessionId = sessionData.session_id;

    if (sessionData.lifecycle === 'RUNNING') {
      if (
        frame.source_video_seconds != null &&
        Number.isFinite(frame.source_video_seconds) &&
        video.readyState >= 1 &&
        Math.abs(video.currentTime - frame.source_video_seconds) > 0.35
      ) {
        try {
          video.currentTime = Math.max(0, frame.source_video_seconds);
        } catch (_) {}
      }
      if (video.readyState >= 1) {
        syncLiveOverlayToCurrentVideoTime();
      } else {
        paintLiveCanvas(ctx, canvas, detections, frame.camera_health, frame.teacher_present, { drawGrid: false });
        put('live-stage-note', `Recorded playback · video timestamp ${frame.source_video_seconds != null ? `${frame.source_video_seconds.toFixed(2)}s` : '—'}`);
      }
      return;
    }

    if (sourceChanged && video.readyState >= 1) {
      syncLiveOverlayToCurrentVideoTime();
    } else if (video.readyState >= 1) {
      syncLiveOverlayToCurrentVideoTime();
    } else {
      paintLiveCanvas(ctx, canvas, detections, frame.camera_health, frame.teacher_present, { drawGrid: false });
      put('live-stage-note', `Recorded playback · video ${video.currentTime ? `${video.currentTime.toFixed(2)}s` : 'ready'}`);
    }
    return;
  }

  if (video.hasAttribute('src')) {
    video.pause();
    video.removeAttribute('src');
    video.load();
  }
  video.hidden = true;
  lastLoadedVideoSource = null;
  lastSyncedSessionId = sessionData.session_id || null;
  put('live-stage-note', sessionData.scripted ? 'SIMULATED GEOMETRY — NO VIDEO DECODED' : 'No playable video attached');
  paintLiveCanvas(ctx, canvas, detections, frame.camera_health, frame.teacher_present, { drawGrid: true });
}

/* ---------- Core Overview + Live Render ---------- */

function render(s) {
  current = s;
  const frame = s.frame || {};
  const rawPres = frame.raw_teacher_present ?? frame.teacher_present ?? 'N/A';
  const rawConf = frame.highest_box_confidence ?? frame.confidence;
  const isDemo = mode === 'demo' || s.scripted;
  const assigned = s.teacher && s.teacher !== 'Unassigned'
    ? `${/^Assigned\b/i.test(s.teacher) ? s.teacher : `Assigned: ${s.teacher}`} (timetable metadata only)`
    : 'No teacher assigned';

  put('session-subtitle', `${s.classroom_id || s.room || 'Room —'} · ${s.schedule || 'Relative schedule'} · ${assigned}`);
  const banner = $('banner');
  banner.className = 'banner';
  put('banner', isDemo
    ? 'SIMULATION — Deterministic scripted timeline; no camera or neural model executed.'
    : `LOCAL INFERENCE (${s.lifecycle || 'ACTIVE'}) — Real baseline observations; verify uncertain intervals before acting.`);

  const provBanner = $('provisional-banner');
  const hasProvisional = Boolean(
    s.negative_evidence?.confirmed ||
    s.start_status === 'Not attended' ||
    (s.reports || []).some(r => r.status === 'Not attended' || r.status === 'Ended early')
  );
  provBanner.hidden = !hasProvisional || isDemo;

  put('present', rawPres);
  put('confidence', rawConf == null
    ? 'Highest box confidence: N/A'
    : `Highest box confidence: ${pc(rawConf)} (${frame.confidence_color || ''})`);
  $('confidence').style.color = rawConf == null ? '' : confidenceBandColor(rawConf);
  put('role-state-summary', `Confirmed role: ${frame.role_confirmed ? 'YES' : 'NO'} · State: ${s.observation_state || 'no_data'} · Camera: ${frame.camera_health || 'no_data'}`);

  put('ratio', pc(s.presence_ratio));
  put('criterion-line', `75% Criterion: ${s.criterion || '—'}`);
  put('bounds', `Upper bound: ${pc(s.upper_ratio)}`);
  put('start', s.start_status || '—');
  put('arrival', `First seen: ${tm(s.first_teacher_observation ?? s.first_seen)} · Doorway: ${tm(s.doorway_entry)} · Role confirmed: ${tm(s.role_confirmed_at ?? s.confirmed_at)}`);
  put('end-status-kpi', s.end_status || '—');
  put('schedule-summary', `Elapsed ${tm(s.elapsed)} of ${tm(s.duration)}`);
  put('elapsed', `${tm(s.elapsed)} of ${tm(s.duration)}`);

  const timeline = $('timeline');
  timeline.replaceChildren();
  for (const seg of (s.intervals || [])) {
    const el = document.createElement('div');
    el.className = `segment ${seg.state}`;
    el.style.left = `${(100 * seg.start) / s.duration}%`;
    el.style.width = `${(100 * (seg.end - seg.start)) / s.duration}%`;
    el.title = `${seg.state}: ${tm(seg.start)} – ${tm(seg.end)}`;
    timeline.append(el);
  }

  const durations = $('durations');
  durations.replaceChildren();
  for (const [k, v] of Object.entries(s.totals || {})) {
    const box = document.createElement('div');
    box.className = 'duration-box';
    const lbl = document.createElement('span');
    lbl.textContent = k.replace('_', ' ');
    const val = document.createElement('strong');
    val.textContent = tm(v);
    box.append(lbl, val);
    durations.append(box);
  }

  put('model-info', `Model: ${s.model || '—'}${s.model_version ? ` (${s.model_version})` : ''} · Mode: ${s.source_mode || 'unknown'}`);
  const evMap = (s.role_decision && s.role_decision.evidence) || {};
  const primaryTid = (s.role_decision && s.role_decision.track_id) || Object.keys(evMap)[0];
  const fb = primaryTid && evMap[primaryTid] && evMap[primaryTid].factor_breakdown;
  if ($('live-role-factors')) {
    put('live-role-factors', fb
      ? `Factors (${fb.track_id}): det=${fb.detector_term}, tz=${fb.teaching_zone_term}, front=${fb.front_of_room_term}, posture=${fb.posture_term} (${fb.posture_label}), dwell=${fb.dwell_seconds}s, score=${fb.heuristic_score} (uncalibrated)`
      : 'Role factor breakdown: —');
  }
  put('limitations', (s.limitations || (s.scripted
    ? ['Scripted observations. No model executed.']
    : ['Detector confidence is not calibrated probability. Role intelligence uses continuity heuristics.'])).join(' · '));

  // Live Monitor panels
  const perf = s.performance || {};
  const coverage = perf.observation_coverage == null ? '—' : pc(perf.observation_coverage);
  const rssMib = perf.peak_process_memory_bytes ? `${(perf.peak_process_memory_bytes / 1048576).toFixed(1)} MiB` : '—';
  const wallFps = perf.wall_clock_fps != null ? perf.wall_clock_fps : perf.effective_processing_fps;
  const srcFps = perf.source_sampling_fps != null ? `${perf.source_sampling_fps.toFixed(1)} Hz` : '—';
  put('live-summary', `${s.mode || 'Session'} · ${s.lifecycle || ''} · ${tm(s.elapsed)} / ${tm(s.duration)}`);
  put('live-metrics', `Device: ${perf.actual_device || 'not yet reported'} · Frames: ${perf.frames_processed ?? 0} · Source rate: ${srcFps} · Wall FPS: ${wallFps != null ? wallFps.toFixed(2) : '—'} · p95: ${perf.p95_total_latency_ms != null ? perf.p95_total_latency_ms.toFixed(1) + ' ms' : '—'} · Peak RSS: ${rssMib} · Coverage: ${coverage}`);
  put('live-raw-panel', `Raw teacher presence: ${rawPres} · Highest box: ${rawConf == null ? 'N/A' : `${pc(rawConf)} (${frame.confidence_color})`} · Sub-threshold boxes: ${frame.sub_threshold_candidates ?? 0}`);
  put('live-role-panel', `Role decision: ${(s.role_decision || {}).status || '—'} · Confirmed track: ${frame.confirmed_role_track_id || 'none'} · Arrival basis: ${s.arrival_basis || '—'}`);
  put('live-health-panel', `Camera health: ${frame.camera_health || 'no_data'} · Negative evidence confirmed: ${s.negative_evidence?.confirmed ? 'YES (Provisional)' : 'NO'} (${(s.negative_evidence?.streak_seconds || 0).toFixed(1)}s streak)`);

  const dets = Array.isArray(frame.detections) ? frame.detections : [];
  if (dets.length) {
    put('bounding-box', dets.map(d => `${d.track_id || 'cand'} ${d.confidence_percent}% [${d.box_xyxy.join(', ')}]`).join(' | '));
  } else if (frame.bounding_box_xyxy) {
    put('bounding-box', `Highest teacher box (xyxy): [${frame.bounding_box_xyxy.join(', ')}]`);
  } else {
    put('bounding-box', 'No active detection box on current frame (no extrapolation across occlusion/no-data).');
  }

  drawLiveOverlay(s);

  const liveBody = $('live-table');
  liveBody.replaceChildren();
  const rowsToShow = Array.isArray(s.recent_frames) && s.recent_frames.length
    ? [...s.recent_frames].reverse()
    : [{
      elapsed: s.elapsed,
      source_video_seconds: frame.source_video_seconds,
      teacher_present: rawPres,
      confidence_percent: frame.confidence_percent,
      confidence_color: frame.confidence_color,
      candidate_count: dets.length,
      role_confirmed: frame.role_confirmed,
      observation_state: s.observation_state,
      camera_health: frame.camera_health,
    }];
  for (const r of rowsToShow) {
    const tr = document.createElement('tr');
    td(tr, tm(r.elapsed));
    td(tr, r.source_video_seconds != null ? `${r.source_video_seconds.toFixed(2)}s` : '—');
    td(tr, r.teacher_present || 'N/A');
    const confCell = td(tr, r.confidence_percent != null ? `${r.confidence_percent.toFixed(1)}% (${r.confidence_color})` : 'N/A');
    if (r.confidence_percent != null) confCell.style.color = confidenceBandColor(r.confidence_percent / 100);
    td(tr, String(r.candidate_count ?? 0));
    td(tr, r.role_confirmed ? 'Confirmed' : 'Unconfirmed');
    td(tr, `${r.observation_state || 'no_data'} · ${isDemo ? 'synthetic' : (r.camera_health || 'no_data')}`);
    liveBody.append(tr);
  }
}

async function load() {
  if (busy) return;
  busy = true;
  const selected = mode;
  try {
    if (selected === 'demo') {
      const resp = await fetch(`/api/demo?scenario=${encodeURIComponent($('scenario').value)}`, { cache: 'no-store' });
      if (!resp.ok) throw Error('Simulation snapshot unavailable.');
      const s = await resp.json();
      if (mode !== selected) return;
      render(s);
      if ($('reports').classList.contains('active') && !$('reports-table').matches(':focus-within')) {
        await loadReports();
      }
      return;
    }

    const resp = await fetch('/api/monitor', { cache: 'no-store' });
    if (!resp.ok) throw Error('Monitor service unavailable.');
    const s = await resp.json();
    if (mode !== selected) return;

    put('worker-status', s.error || s.lifecycle || 'Idle');
    $('monitor-stop').disabled = s.lifecycle !== 'RUNNING';
    if (s.lifecycle === 'FAILED') {
      throw Error(s.error || 'Session FAILED');
    }
    if (!s.frame) {
      let msg = 'No active local inference session. Select a source in Live Monitor or open Session History.';
      try {
        const histRes = await fetch('/api/history', { cache: 'no-store' });
        if (histRes.ok) {
          const hist = await histRes.json();
          const count = Array.isArray(hist) ? hist.length : (hist.sessions || []).length;
          if (count) {
            msg = `Worker idle · ${count} historical local session(s) available in Session History.`;
          }
        }
      } catch (_) {}
      clearStaleSessionState(msg);
      $('banner').className = 'banner';
      return;
    }

    render(s);
    if (s.session_id) {
      await showEvents(s.session_id);
    }
    if ($('reports').classList.contains('active') && !$('reports-table').matches(':focus-within')) {
      await loadReports();
    }
  } catch (err) {
    if (mode === selected) {
      clearStaleSessionState(err.message);
    }
  } finally {
    busy = false;
    if (mode !== selected) load();
  }
}

function selectMode(nextMode) {
  mode = nextMode;
  if (nextMode !== 'actual') legacySessionChecked = false;
  $('demo').classList.toggle('active', nextMode === 'demo');
  $('actual').classList.toggle('active', nextMode !== 'demo');
  $('scenario-group').hidden = nextMode !== 'demo';
  clearStaleSessionState('Loading…');
  load();
}

$('scenario').onchange = () => selectMode('demo');
$('demo').onclick = () => selectMode('demo');
$('actual').onclick = () => selectMode('actual');
$('monitor-select').onclick = () => selectMode('monitor');

async function showEvents(sessionId) {
  const res = await fetch(`/api/monitor/${encodeURIComponent(sessionId)}/events`, { cache: 'no-store' });
  if (res.ok) {
    const events = await res.json();
    if (mode !== 'demo' && current?.session_id === sessionId) {
      put('worker-events', JSON.stringify(events, null, 2));
    }
  }
}

/* ---------- Recordings ---------- */

const player = $('recording-player');
function clearPreview() {
  player.pause();
  player.removeAttribute('src');
  player.load();
  $('recording-preview').hidden = true;
}

function previewRecording(rec) {
  put('preview-title', rec.display_name);
  put('preview-metadata', `${rec.width} × ${rec.height} · ${rec.frame_rate.toFixed(2)} FPS · ${rec.duration.toFixed(2)} s · SHA-256 ${rec.checksum || '—'}`);
  put('preview-status', '');
  player.src = `/api/recordings/${encodeURIComponent(rec.id)}/media`;
  $('recording-preview').hidden = false;
}

player.onerror = async () => {
  const url = player.getAttribute('src');
  if (!url) return;
  let msg = 'This browser could not decode the video codec.';
  try {
    const r = await fetch(url, { headers: { Range: 'bytes=0-0' }, cache: 'no-store' });
    if (!r.ok) msg = (await r.json()).detail || 'Playback is unavailable.';
  } catch {
    msg = 'Cannot reach local playback service.';
  }
  if (player.getAttribute('src') === url) put('preview-status', msg);
};

async function validateRecording(rec, btn) {
  btn.disabled = true;
  put('recording-message', 'Validating video header, checksum, and first frame…');
  try {
    const res = await fetch(`/api/recordings/${encodeURIComponent(rec.id)}/validate`, { method: 'POST' });
    const data = await res.json();
    if (!res.ok) throw Error(data.detail || 'Validation failed.');
    put('recording-message', data.validation);
  } catch (err) {
    put('recording-message', err.message);
  } finally {
    btn.disabled = false;
    await refreshRecordings(false);
  }
}

async function openInMonitor(rec) {
  try {
    await loadMonitorOptions();
    $('source-choice').value = rec.id;
    if (!$('source-choice').value) throw Error('Recording is not eligible for lecture analysis.');
    activateView('live');
    const slot = Array.from($('slot-choice').options).find(o => o.dataset.source === rec.id);
    $('slot-choice').value = slot ? slot.value : '';
    put('worker-status', slot
      ? 'Verify occurrence and device, then click Start analysis.'
      : `Create a dated timetable entry for recording ${rec.id} before starting.`);
  } catch (err) {
    put('recording-message', err.message);
  }
}

async function openInExam(rec) {
  await loadExamOptions();
  $('exam-source').value = rec.id;
  activateView('exam');
  put('exam-status', 'Selected exam diagnostic source. Click Start exam diagnostic.');
}

async function refreshRecordings(scan) {
  try {
    const res = await fetch(scan ? '/api/recordings/rescan' : '/api/recordings', {
      method: scan ? 'POST' : 'GET',
      cache: 'no-store',
    });
    const data = await res.json();
    if (!res.ok) throw Error(data.detail || 'Library unavailable');
    const tbody = $('recording-rows');
    tbody.replaceChildren();
    const activeSrc = player.getAttribute('src');
    if (activeSrc && !data.recordings.some(r => r.can_play && activeSrc === `/api/recordings/${encodeURIComponent(r.id)}/media`)) {
      clearPreview();
    }
    for (const rec of data.recordings) {
      const tr = document.createElement('tr');
      td(tr, rec.display_name);
      td(tr, `${(rec.size / 1048576).toFixed(2)} MiB`);

      const authCell = document.createElement('td');
      const authTone = rec.source_category === 'application_generated_test'
        ? 'teal'
        : rec.source_category === 'institutional_authorized'
          ? 'green'
          : 'yellow';
      authCell.append(makeBadge(rec.authorization_status || rec.source_category, authTone));
      const scopeRow = document.createElement('div');
      scopeRow.className = 'small';
      scopeRow.style.marginTop = '4px';
      const perms = [
        rec.can_validate ? 'Validate' : null,
        rec.can_play ? 'Play' : null,
        rec.can_analyze ? 'Lecture' : null,
        rec.can_retain_evidence ? 'Evidence' : null,
        rec.can_diagnose_exam ? 'ExamDiag' : null,
      ].filter(Boolean);
      scopeRow.textContent = `${rec.authorization_detail || ''} ${perms.length ? `· Allowed: ${perms.join(', ')}` : ''}`;
      authCell.append(scopeRow);
      tr.append(authCell);

      td(tr, `${rec.processing_status}: ${rec.validation}`);

      const actionCell = document.createElement('td');
      const wrap = document.createElement('div');
      wrap.className = 'btn-row';
      if (rec.can_validate && rec.processing_status !== 'validated') {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn';
        b.textContent = 'Validate';
        b.onclick = () => validateRecording(rec, b);
        wrap.append(b);
      }
      if (rec.can_play) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn';
        b.textContent = 'Preview';
        b.onclick = () => previewRecording(rec);
        wrap.append(b);
      }
      if (rec.can_analyze) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-primary';
        b.textContent = 'Open in Monitor';
        b.onclick = () => openInMonitor(rec);
        wrap.append(b);
      }
      if (rec.can_diagnose_exam) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn';
        b.textContent = 'Exam Diagnostic';
        b.onclick = () => openInExam(rec);
        wrap.append(b);
      }
      if (!wrap.childElementCount) {
        wrap.append(makeBadge('Authorization pending', 'slate'));
      }
      actionCell.append(wrap);
      tr.append(actionCell);
      tbody.append(tr);
    }
    if (!data.recordings.length) {
      const tr = document.createElement('tr');
      const cell = document.createElement('td');
      cell.colSpan = 5;
      cell.textContent = 'No recordings found. Upload a video or click Refresh library.';
      tr.append(cell);
      tbody.append(tr);
    }
  } catch (err) {
    clearPreview();
    put('recording-message', err.message);
  }
}

$('refresh-recordings').onclick = () => refreshRecordings(true);
$('upload-video').onclick = () => {
  const file = selectedUpload || $('video-upload').files[0];
  if (!file) {
    put('recording-message', 'Choose a video file first.');
    return;
  }
  const form = new FormData();
  form.append('file', file, file.name);
  const xhr = uploadRequest = new XMLHttpRequest();
  xhr.open('POST', '/api/recordings/upload');
  $('cancel-upload').disabled = false;
  put('recording-message', 'Uploading… Content remains quarantined until authorized.');
  xhr.upload.onprogress = e => {
    if (e.lengthComputable) $('upload-progress').value = (100 * e.loaded) / e.total;
  };
  xhr.onload = () => {
    uploadRequest = null;
    $('cancel-upload').disabled = true;
    let data;
    try { data = JSON.parse(xhr.responseText); } catch { data = { detail: 'Upload failed.' }; }
    if (xhr.status >= 300) $('upload-progress').value = 0;
    put('recording-message', xhr.status < 300
      ? (data.duplicate ? 'Duplicate upload matched existing catalog record.' : 'Upload complete. Authorization pending.')
      : (data.detail || 'Upload failed.'));
    refreshRecordings(false);
  };
  xhr.onerror = () => { uploadRequest = null; $('cancel-upload').disabled = true; $('upload-progress').value = 0; put('recording-message', 'Upload failed.'); };
  xhr.onabort = () => { uploadRequest = null; $('cancel-upload').disabled = true; $('upload-progress').value = 0; put('recording-message', 'Upload cancelled.'); };
  xhr.send(form);
};
$('generate-blank').onclick = async () => {
  $('generate-blank').disabled = true;
  put('recording-message', 'Generating local blank test MP4 fixture…');
  try {
    const res = await fetch('/api/recordings/generate-blank', { method: 'POST' });
    const data = await res.json();
    if (!res.ok) throw Error(data.detail || 'Could not generate blank test clip.');
    put('recording-message', `Generated test clip ${data.recording?.display_name || 'blank.mp4'} (${data.recording?.id?.slice(0, 8) || ''}). Validate or preview below.`);
    await refreshRecordings(false);
  } catch (err) {
    put('recording-message', err.message);
  } finally {
    $('generate-blank').disabled = false;
  }
};
$('cancel-upload').onclick = () => uploadRequest?.abort();
$('video-upload').onchange = () => { selectedUpload = null; };

const dropEl = $('drop-video');
dropEl.ondragover = e => { e.preventDefault(); dropEl.classList.add('dragover'); };
dropEl.ondragleave = () => dropEl.classList.remove('dragover');
dropEl.ondrop = e => {
  e.preventDefault();
  dropEl.classList.remove('dragover');
  selectedUpload = e.dataTransfer.files[0] || null;
  put('recording-message', selectedUpload ? `Selected ${selectedUpload.name}` : 'No file selected.');
};

/* ---------- Monitor Controls ---------- */

async function loadSlots() {
  const res = await fetch('/api/timetable', { cache: 'no-store' });
  if (!res.ok) throw Error('Timetable unavailable');
  const data = await res.json();
  const menu = $('slot-choice');
  menu.replaceChildren(new Option('Unassigned', ''));
  for (const row of data.entries) {
    const label = [row.date, formatPeriod(row.period), row.room, row.start, row.teacher, data.statuses?.[row.lecture_id]].filter(Boolean).join(' · ');
    const opt = new Option(label, row.lecture_id);
    opt.dataset.source = row.source || '';
    menu.add(opt);
  }
}

async function loadMonitorOptions() {
  await loadSlots();
  const res = await fetch('/api/monitor/options', { cache: 'no-store' });
  if (!res.ok) throw Error('Sources unavailable');
  const data = await res.json();
  const menu = $('source-choice');
  const prev = menu.value;
  menu.replaceChildren(...data.scripts.map(v => new Option(v, v)));
  for (const r of data.eligible_recordings) {
    menu.add(new Option(`${r.display_name} (${r.id.slice(0, 8)})`, r.id));
  }
  if (prev && Array.from(menu.options).some(o => o.value === prev)) menu.value = prev;
  $('model-choice').replaceChildren(new Option(data.selected_model || 'Selection unavailable', data.selected_model || ''));
}

$('source-choice').onchange = () => { $('monitor-error').hidden = true; put('monitor-error', ''); };
$('slot-choice').onchange = () => { $('monitor-error').hidden = true; put('monitor-error', ''); };

$('monitor-start').onclick = async () => {
  const src = $('source-choice').value;
  const occ = $('slot-choice').value || null;
  const prof = $('monitor-profile') ? $('monitor-profile').value : 'hybrid_e';
  const body = /^[0-9a-f]{32}$/.test(src)
    ? { recording_id: src, model: $('model-choice').value, device: $('device-choice').value, profile: prof, occurrence_id: occ }
    : { source: src, model: $('model-choice').value, device: $('device-choice').value, profile: prof, occurrence_id: occ };
  try {
    const res = await fetch('/api/monitor', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const d = await res.json();
    if (!res.ok) throw Error(d.detail || 'Could not start monitoring');
    $('monitor-error').hidden = true;
    put('monitor-error', '');
    put('worker-status', `Started ${d.session_id.slice(0, 8)}…`);
    selectMode('monitor');
  } catch (err) {
    mode = 'monitor';
    put('worker-status', 'Validation error');
    put('monitor-error', err.message);
    $('monitor-error').hidden = false;
  }
};

$('monitor-stop').onclick = async () => {
  if (!current) return;
  const res = await fetch(`/api/monitor/${encodeURIComponent(current.session_id)}/stop`, { method: 'POST' });
  put('worker-status', res.ok ? 'Stop requested…' : 'Could not stop session.');
  load();
};

/* ---------- Exam Diagnostics ---------- */

async function loadExamOptions() {
  const res = await fetch('/api/exam-diagnostics/options', { cache: 'no-store' });
  if (!res.ok) return;
  const data = await res.json();
  const sel = $('exam-source');
  const prev = sel.value;
  sel.replaceChildren(new Option(data.fixture, data.fixture));
  for (const r of data.eligible_recordings || []) {
    sel.add(new Option(`${r.display_name} (${r.id.slice(0, 8)})`, r.id));
  }
  if (prev && Array.from(sel.options).some(o => o.value === prev)) sel.value = prev;
}

function drawExamVisuals(d) {
  const frame = d.frame || {};
  const summary = d.summary || {};
  const perf = d.performance || {};
  const cands = frame.candidates || [];

  put('exam-curr-count', String(frame.candidate_count ?? 0));
  put('exam-curr-conf', frame.confidence_percent != null ? `Highest: ${frame.confidence_percent.toFixed(1)}% (${frame.confidence_color})` : 'Highest: N/A');
  put('exam-max-count', String(summary.max_candidates ?? 0));
  put('exam-mean-count', `Mean: ${summary.mean_candidates ?? 0} · Sampled: ${summary.sampled_frames ?? 0}`);
  put('exam-track-count', String(summary.unique_anonymous_tracks ?? 0));
  const b = summary.confidence_bands || {};
  put('exam-band-counts', `G:${b.green ?? 0} · Y:${b.yellow ?? 0} · R:${b.red ?? 0}`);
  put('exam-device-kpi', d.actual_device || d.requested_device || '—');
  const rssMib = perf.peak_process_memory_bytes ? `${(perf.peak_process_memory_bytes / 1048576).toFixed(1)} MiB` : '—';
  put('exam-perf-kpi', `p95: ${perf.p95_total_latency_ms != null ? perf.p95_total_latency_ms.toFixed(1) + ' ms' : '—'} · RSS: ${rssMib}`);

  // Stage overlay
  const canvas = $('exam-canvas');
  const ctx = canvas.getContext('2d');
  const fw = frame.frame_width || 640;
  const fh = frame.frame_height || 480;
  if (canvas.parentElement) canvas.parentElement.style.aspectRatio = `${fw} / ${fh}`;
  if (canvas.width !== fw || canvas.height !== fh) {
    canvas.width = fw;
    canvas.height = fh;
  }
  ctx.fillStyle = '#121c21';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  for (const c of cands) {
    const [x1, y1, x2, y2] = c.box_xyxy || [];
    if (x1 == null) continue;
    const color = confidenceBandColor(c.confidence);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.strokeRect(x1, y1, Math.max(2, x2 - x1), Math.max(2, y2 - y1));
    const tag = `${c.track_id} ${c.confidence_percent.toFixed(1)}%`;
    ctx.font = 'bold 12px -apple-system, sans-serif';
    const tw = ctx.measureText(tag).width + 10;
    const ty = Math.max(20, y1);
    ctx.fillStyle = color;
    ctx.fillRect(x1, ty - 18, tw, 18);
    ctx.fillStyle = '#ffffff';
    ctx.fillText(tag, x1 + 5, ty - 5);
  }
  put('exam-boxes-summary', cands.length
    ? cands.map(c => `${c.track_id} (${c.confidence_percent}%) [${c.box_xyxy.join(', ')}]`).join(' | ')
    : `t=${frame.source_seconds ?? 0}s · No anonymous teacher candidates on sampled frame`);

  // Candidate count chart
  const chart = $('exam-chart');
  const cctx = chart.getContext('2d');
  cctx.clearRect(0, 0, chart.width, chart.height);
  const tl = d.timeline || [];
  if (tl.length) {
    const maxC = Math.max(2, ...tl.map(p => p.candidate_count || 0));
    const barW = Math.max(2, (chart.width - 24) / tl.length);
    tl.forEach((p, idx) => {
      const h = ((p.candidate_count || 0) / maxC) * (chart.height - 32);
      cctx.fillStyle = p.candidate_count >= 2 ? '#0b7a70' : '#5a98a8';
      cctx.fillRect(12 + idx * barW, chart.height - 16 - h, Math.max(1, barW - 1), h);
    });
  }

  const tbody = $('exam-timeline-rows');
  tbody.replaceChildren();
  for (const row of [...tl].reverse().slice(0, 40)) {
    const tr = document.createElement('tr');
    td(tr, String(row.t));
    td(tr, String(row.candidate_count));
    td(tr, row.highest_confidence != null ? pc(row.highest_confidence) : 'N/A');
    td(tr, (row.track_ids || []).join(', ') || '—');
    tbody.append(tr);
  }
}

async function refreshExamStatus() {
  const res = await fetch('/api/exam-diagnostics', { cache: 'no-store' });
  if (!res.ok) return;
  const d = await res.json();
  currentExamRun = d;
  put('exam-status', d.error ? `${d.lifecycle}: ${d.error}` : d.lifecycle);
  $('exam-stop').disabled = d.lifecycle !== 'RUNNING';
  const hasId = Boolean(d.diagnostic_id);
  $('exam-export-json').hidden = !hasId;
  $('exam-export-csv').hidden = !hasId;
  if (hasId) {
    $('exam-export-json').href = `/api/exam-diagnostics/${encodeURIComponent(d.diagnostic_id)}/export?format=json`;
    $('exam-export-csv').href = `/api/exam-diagnostics/${encodeURIComponent(d.diagnostic_id)}/export?format=csv`;
  }
  if (d.frame) drawExamVisuals(d);
  if (d.lifecycle === 'RUNNING' || d.lifecycle === 'READY') {
    clearTimeout(examTimer);
    examTimer = setTimeout(() => refreshExamStatus().catch(() => {}), 800);
  }
}

$('exam-start').onclick = async () => {
  const src = $('exam-source').value;
  const maxS = $('exam-max-s').value ? Number($('exam-max-s').value) : null;
  const payload = /^[0-9a-f]{32}$/.test(src)
    ? { recording_id: src, device: $('exam-device').value, sample_fps: Number($('exam-fps').value), max_seconds: maxS }
    : { source: src, device: $('exam-device').value, sample_fps: Number($('exam-fps').value), max_seconds: maxS };
  try {
    const res = await fetch('/api/exam-diagnostics', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const d = await res.json();
    if (!res.ok) throw Error(d.detail || 'Could not start exam diagnostic');
    put('exam-status', `Started ${d.diagnostic_id.slice(0, 8)}…`);
    await refreshExamStatus();
  } catch (err) {
    put('exam-status', err.message);
  }
};

$('exam-stop').onclick = async () => {
  if (!currentExamRun?.diagnostic_id) return;
  await fetch(`/api/exam-diagnostics/${encodeURIComponent(currentExamRun.diagnostic_id)}/stop`, { method: 'POST' });
  await refreshExamStatus();
};

/* ---------- Timetable ---------- */

async function loadTimetable() {
  try {
    const [ttRes, optRes] = await Promise.all([
      fetch('/api/timetable', { cache: 'no-store' }),
      fetch('/api/monitor/options', { cache: 'no-store' }),
    ]);
    const tt = await ttRes.json();
    const opts = optRes.ok ? await optRes.json() : { scripts: [], eligible_recordings: [] };
    timetableEntries = tt.entries || [];
    $('timetable-edit').value = JSON.stringify(timetableEntries, null, 2);

    const srcMenu = $('tt-source');
    srcMenu.replaceChildren();
    for (const r of (opts.eligible_recordings || [])) srcMenu.add(new Option(`${r.display_name} (${r.id.slice(0, 8)})`, r.id));
    for (const s of (opts.scripts || [])) srcMenu.add(new Option(`Script: ${s}`, s));

    const tbody = $('timetable-rows');
    tbody.replaceChildren();
    for (let i = 0; i < timetableEntries.length; i++) {
      const row = timetableEntries[i];
      const tr = document.createElement('tr');
      td(tr, row.lecture_id);
      td(tr, `${row.date || 'Undated'} · ${formatPeriod(row.period) || '—'}`);
      td(tr, `${row.room} · ${row.subject || '—'}`);
      td(tr, row.teacher);
      td(tr, `${row.start}–${row.end} (${row.capture_offset_seconds ?? 0}s offset)`);
      td(tr, `${row.monitoring_mode || 'recorded_neural'} · ${tt.statuses?.[row.lecture_id] || 'Configured'}`);
      const act = document.createElement('td');
      const wrap = document.createElement('div');
      wrap.className = 'btn-row';
      const cloneBtn = document.createElement('button');
      cloneBtn.type = 'button';
      cloneBtn.className = 'btn';
      cloneBtn.textContent = 'Clone ID';
      cloneBtn.onclick = () => {
        $('tt-id').value = `${row.lecture_id}-rev`;
        $('tt-date').value = row.date || '';
        $('tt-tz').value = row.timezone || 'Asia/Kolkata';
        $('tt-period').value = row.period || '';
        $('tt-room').value = row.room || '';
        $('tt-teacher').value = row.teacher || '';
        $('tt-subject').value = row.subject || 'Unspecified subject';
        $('tt-mode').value = row.monitoring_mode || 'recorded_neural';
        $('tt-start').value = row.start || '09:00';
        $('tt-end').value = row.end || '09:30';
        $('tt-offset').value = row.capture_offset_seconds ?? 0;
        if (row.source) $('tt-source').value = row.source;
      };
      const rmBtn = document.createElement('button');
      rmBtn.type = 'button';
      rmBtn.className = 'btn btn-danger';
      rmBtn.textContent = 'Remove';
      rmBtn.onclick = async () => {
        const next = timetableEntries.filter((_, idx) => idx !== i);
        await saveTimetableRows(next);
      };
      wrap.append(cloneBtn, rmBtn);
      act.append(wrap);
      tr.append(act);
      tbody.append(tr);
    }
    if (!timetableEntries.length) {
      const tr = document.createElement('tr');
      const cell = document.createElement('td');
      cell.colSpan = 7;
      cell.textContent = 'No timetable entries configured yet.';
      tr.append(cell);
      tbody.append(tr);
    }
  } catch (err) {
    put('tt-status', err.message);
  }
}

async function saveTimetableRows(rows) {
  const res = await fetch('/api/timetable', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(rows),
  });
  const data = await res.json();
  if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Invalid timetable fields.');
  put('tt-status', 'Saved timetable.');
  await loadSlots();
  await loadTimetable();
}

$('tt-form').onsubmit = async e => {
  e.preventDefault();
  try {
    const entry = {
      lecture_id: $('tt-id').value.trim() || undefined,
      date: $('tt-date').value || undefined,
      timezone: $('tt-tz').value.trim() || undefined,
      period: $('tt-period').value.trim() || undefined,
      room: $('tt-room').value.trim(),
      classroom_id: $('tt-room').value.trim(),
      teacher: $('tt-teacher').value.trim(),
      subject: $('tt-subject').value.trim() || 'Unspecified subject',
      monitoring_mode: $('tt-mode').value,
      start: $('tt-start').value,
      end: $('tt-end').value,
      source: $('tt-source').value || undefined,
      capture_offset_seconds: $('tt-offset').value !== '' ? Number($('tt-offset').value) : undefined,
    };
    await saveTimetableRows([...timetableEntries, entry]);
  } catch (err) {
    put('tt-status', err.message);
  }
};

$('tt-save').onclick = async () => {
  try {
    const parsed = JSON.parse($('timetable-edit').value);
    await saveTimetableRows(parsed);
  } catch (err) {
    put('tt-status', err.message);
  }
};

/* ---------- Reports & Evidence Preview ---------- */

function renderEvidenceCell(cell, items) {
  if (!items || !items.length) {
    cell.textContent = '—';
    return;
  }
  for (const ev of items) {
    const box = document.createElement('div');
    box.style.marginBottom = '8px';
    const meta = document.createElement('div');
    meta.className = 'small mono';
    meta.textContent = `${ev.frame_role || 'evidence'} @ ${tm(ev.source_timestamp ?? ev.event_at)}${ev.content_sha256 ? ` · ${ev.content_sha256.slice(0, 10)}` : ''}`;
    box.append(meta);
    if (ev.stored_image && ev.evidence_id) {
      const img = document.createElement('img');
      img.className = 'evidence-thumb';
      img.width = 128;
      img.height = 84;
      img.loading = 'lazy';
      img.src = `/api/evidence/${encodeURIComponent(ev.evidence_id)}/image`;
      img.alt = `${ev.frame_role || 'evidence'} frame at ${tm(ev.source_timestamp ?? ev.event_at)}`;
      img.onerror = () => {
        img.remove();
        const errSpan = document.createElement('span');
        errSpan.className = 'small';
        errSpan.textContent = 'Image locked or retention expired';
        box.append(errSpan);
      };
      box.append(img);
    }
    cell.append(box);
  }
}

async function loadReports() {
  const source = mode;
  const scenario = $('scenario').value;
  const sessionId = current?.session_id;
  if (source === 'monitor' && !sessionId) return;
  const url = source === 'monitor'
    ? `/api/monitor/${encodeURIComponent(sessionId)}/reports`
    : `/api/reports?source=${encodeURIComponent(source)}&scenario=${encodeURIComponent(scenario)}`;
  try {
    const res = await fetch(url, { cache: 'no-store' });
    const data = await res.json();
    if (mode !== source || $('scenario').value !== scenario || current?.session_id !== sessionId) return;
    if (!res.ok) throw Error(data.detail || 'Reports unavailable');
    const typeFilter = $('report-type-filter').value;
    const revFilter = $('report-review-filter').value;
    const tbody = $('reports-table');
    tbody.replaceChildren();
    const filtered = (data.reports || []).filter(item => {
      const rType = item.report?.type;
      const rev = item.review_status || 'pending';
      return (typeFilter === 'ALL' || rType === typeFilter) && (revFilter === 'ALL' || rev === revFilter);
    });

    for (let rIdx = 0; rIdx < filtered.length; rIdx++) {
      const item = filtered[rIdx];
      const r = item.report;
      const off = item.official_fields || {};
      const tr = document.createElement('tr');
      const occ = [off.lecture_id || item.lecture_id || off.occurrence_id || r.occurrence_id, off.date, formatPeriod(off.period), off.room, off.teacher].filter(Boolean).join(' · ') || '—';
      const sched = (off.scheduled_start && off.scheduled_end) ? `${off.scheduled_start}–${off.scheduled_end}` : '—';
      const obs = off.actual_start != null
        ? `${off.actual_start} / conf ${tm(r.confirmed_at)}`
        : off.actual_end != null
          ? `${off.actual_end} / conf ${tm(r.confirmed_at)}`
          : `${tm(r.event_at)} / conf ${tm(r.confirmed_at)}`;
      const metric = r.minutes_late != null
        ? `${r.minutes_late.toFixed(1)} min late`
        : r.minutes_early != null
          ? `${r.minutes_early.toFixed(1)} min early`
          : off.present_minutes != null
            ? `${off.present_minutes}m / ${off.scheduled_duration_minutes}m (${off.presence_percent}%) · 75%: ${off.meets_75_criterion}`
            : (r.reason || '—');
      const retStr = off.return_time ?? (r.return_at != null ? tm(r.return_at) : null);

      const statusCell = td(tr, `${r.type} — ${r.status}`);
      if (off.requires_human_review) {
        statusCell.append(document.createElement('br'), makeBadge('Provisional · Review required', 'yellow'));
      }
      td(tr, occ);
      td(tr, `${sched}\nObs: ${obs}`).style.whiteSpace = 'pre-line';
      td(tr, (item.published_at_utc || '—').replace('T', ' ').replace(/\.\d+\+00:00$/, ' UTC'));
      td(tr, retStr && retStr !== '—' ? `${metric}\nReturn: ${retStr}` : metric).style.whiteSpace = 'pre-line';

      const evCell = document.createElement('td');
      renderEvidenceCell(evCell, item.evidence);
      tr.append(evCell);

      td(tr, item.review_status || 'pending');

      const actCell = document.createElement('td');
      const actWrap = document.createElement('div');
      actWrap.className = 'reports-actions';
      const select = document.createElement('select');
      select.id = `rev-status-${rIdx}`;
      select.name = `review_status_${item.report_id}`;
      select.setAttribute('aria-label', `Review decision for ${r.type}`);
      for (const [val, label] of [['confirmed', 'Confirm'], ['dismissed', 'Dismiss'], ['needs_more_evidence', 'Needs evidence']]) {
        const opt = new Option(label, val);
        if (val === item.review_status) opt.selected = true;
        select.add(opt);
      }
      const noteInput = document.createElement('input');
      noteInput.type = 'text';
      noteInput.id = `rev-note-${rIdx}`;
      noteInput.name = `review_note_${item.report_id}`;
      noteInput.placeholder = 'Reviewer note…';
      noteInput.value = item.reviewer_note || '';
      noteInput.setAttribute('aria-label', `Reviewer note for ${r.type}`);
      const saveBtn = document.createElement('button');
      saveBtn.type = 'button';
      saveBtn.className = 'btn btn-primary';
      saveBtn.textContent = 'Save review';
      saveBtn.onclick = async () => {
        const resp = await fetch(`/api/reports/${encodeURIComponent(item.report_id)}/review`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ status: select.value, note: noteInput.value }),
        });
        if (resp.ok) loadReports();
        else put('banner', 'Unable to save review.');
      };
      const links = document.createElement('div');
      links.className = 'btn-row';
      for (const fmt of ['json', 'csv', 'html']) {
        const a = document.createElement('a');
        a.className = 'btn';
        a.href = `/api/reports/${encodeURIComponent(item.report_id)}/export?format=${fmt}`;
        a.target = '_blank';
        a.rel = 'noopener';
        a.textContent = fmt === 'html' ? 'Print HTML' : fmt.toUpperCase();
        links.append(a);
      }
      actWrap.append(select, noteInput, saveBtn, links);
      actCell.append(actWrap);
      tr.append(actCell);
      tbody.append(tr);
    }

    if (!filtered.length) {
      const tr = document.createElement('tr');
      const cell = document.createElement('td');
      cell.colSpan = 8;
      cell.textContent = 'No reports match the current session or filters.';
      tr.append(cell);
      tbody.append(tr);
    }
  } catch (err) {
    put('banner', `Unable to load reports: ${err.message}`);
  }
}

$('report-type-filter').onchange = loadReports;
$('report-review-filter').onchange = loadReports;
$('reports-refresh').onclick = loadReports;

/* ---------- Session History ---------- */

async function openHistoricalSession(sessionId) {
  const detail = $('history-detail');
  try {
    const res = await fetch(`/api/history/${encodeURIComponent(sessionId)}`, { cache: 'no-store' });
    if (!res.ok) throw Error('Historical session unavailable.');
    const d = await res.json();
    const s = d.session || {};
    detail.hidden = false;
    put('history-detail-title', `Session ${sessionId} · ${s.lifecycle || 'LEGACY'}`);
    put('history-detail-summary', `Room: ${s.room || '—'} · Teacher: ${s.teacher || '—'} · Start: ${s.start_status || '—'} · End: ${s.end_status || '—'} · Ratio: ${s.presence_ratio != null ? pc(s.presence_ratio) : '—'} · Criterion: ${s.criterion || '—'}${s.error ? ` · Error: ${s.error}` : ''}`);
    const repBox = $('history-detail-reports');
    repBox.replaceChildren();
    if ((d.reports || []).length) {
      for (const item of d.reports) {
        const p = document.createElement('p');
        p.className = 'small';
        p.textContent = `${item.report.type} (${item.report.status}) · Rev ${item.revision} · Review: ${item.review_status} · `;
        for (const fmt of ['json', 'csv', 'html']) {
          const a = document.createElement('a');
          a.href = `/api/reports/${encodeURIComponent(item.report_id)}/export?format=${fmt}`;
          a.target = '_blank';
          a.rel = 'noopener';
          a.textContent = `${fmt.toUpperCase()} `;
          p.append(a);
        }
        repBox.append(p);
      }
    } else {
      repBox.textContent = 'No exception or summary reports were recorded for this session.';
    }
    const evBox = $('history-detail-evidence');
    evBox.replaceChildren();
    for (const ev of (d.evidence || [])) {
      const card = document.createElement('div');
      card.className = 'card';
      card.style.padding = '8px';
      const meta = document.createElement('div');
      meta.className = 'small mono';
      meta.textContent = `${ev.frame_role} · ${tm(ev.source_timestamp)} · ${ev.authorization_detail}`;
      card.append(meta);
      if (ev.authorized && ev.image_url) {
        const img = document.createElement('img');
        img.className = 'evidence-thumb';
        img.width = 128;
        img.height = 84;
        img.src = ev.image_url;
        img.alt = `${ev.frame_role} evidence frame`;
        card.append(img);
      }
      evBox.append(card);
    }
    put('history-detail-events', JSON.stringify(d.events || [], null, 2));
  } catch (err) {
    detail.hidden = false;
    put('history-detail-summary', err.message);
  }
}

async function loadHistory() {
  const tbody = $('session-history');
  tbody.replaceChildren();
  const filter = $('history-lifecycle-filter').value;
  try {
    const res = await fetch('/api/history', { cache: 'no-store' });
    if (!res.ok) throw Error('Session history unavailable.');
    const sessions = (await res.json()).filter(r => filter === 'ALL' || r.lifecycle === filter);
    for (const row of sessions) {
      const sid = row.session_id || row.session;
      const tr = document.createElement('tr');
      td(tr, sid);
      const lcCell = document.createElement('td');
      const tone = row.lifecycle === 'COMPLETED' ? 'green' : row.lifecycle === 'FAILED' ? 'red' : 'yellow';
      lcCell.append(makeBadge(row.lifecycle || 'LEGACY', tone));
      tr.append(lcCell);
      td(tr, `${row.lecture_id || '—'} · ${row.room || '—'} · ${row.teacher || '—'}`);
      td(tr, `${row.start_status || '—'} / ${row.end_status || '—'}`);
      td(tr, row.presence_ratio != null ? `${pc(row.presence_ratio)} (${row.criterion || '—'})` : '—');
      td(tr, `${row.reports ?? row.report_count ?? 0} reports · ${row.event_count ?? 0} events · ${row.evidence_count ?? 0} evidence`);
      const act = document.createElement('td');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn';
      btn.textContent = 'Inspect session';
      btn.onclick = () => openHistoricalSession(sid);
      act.append(btn);
      tr.append(act);
      tbody.append(tr);
    }
    if (!sessions.length) {
      const tr = document.createElement('tr');
      const cell = document.createElement('td');
      cell.colSpan = 7;
      cell.textContent = 'No sessions match the selected lifecycle filter.';
      tr.append(cell);
      tbody.append(tr);
    }
  } catch (err) {
    const tr = document.createElement('tr');
    const cell = document.createElement('td');
    cell.colSpan = 7;
    cell.textContent = err.message;
    tr.append(cell);
    tbody.append(tr);
  }
}

$('history-lifecycle-filter').onchange = loadHistory;
$('history-refresh').onclick = loadHistory;

/* ---------- Model Evaluation ---------- */

async function loadEvaluation() {
  try {
    const res = await fetch('/api/evaluation', { cache: 'no-store' });
    const d = await res.json();
    const sel = d.selected_model || {};
    put('evaluation-model', sel.version ? `${sel.version} · SHA-256 ${sel.sha256 || '—'}` : 'No selected model');
    put('evaluation-message', d.message || 'Evaluation unavailable');
    const grid = $('evaluation-metrics-grid');
    grid.replaceChildren();
    const std = d.metrics?.standard || {};
    const op = d.metrics?.operating_point || {};
    const pairs = [
      ['SCB5 Precision', std.precision != null ? pc(std.precision) : '—'],
      ['SCB5 Recall', std.recall != null ? pc(std.recall) : '—'],
      ['SCB5 mAP@50', std.map50 != null ? pc(std.map50) : '—'],
      ['SCB5 mAP@50–95', std.map50_95 != null ? pc(std.map50_95) : '—'],
      ['Operating F1 (0.449)', op.f1 != null ? pc(op.f1) : '—'],
      ['TP / FP / FN', op.tp != null ? `${op.tp} / ${op.fp} / ${op.fn}` : '—'],
    ];
    for (const [k, v] of pairs) {
      const box = document.createElement('div');
      box.className = 'duration-box';
      const s = document.createElement('span');
      s.textContent = k;
      const st = document.createElement('strong');
      st.textContent = v;
      box.append(s, st);
      grid.append(box);
    }
    const field = d.independent_field_evaluation || {};
    put('evaluation-field-badge', field.available ? 'Available' : 'Pending (F03)');
    put('evaluation-field-message', field.message || 'Independent college evaluation pending.');
    const sem = d.metric_semantics || {};
    put('evaluation-semantics', sem.selective_accuracy_definition
      ? `Metric contract: selective accuracy (${sem.selective_accuracy_definition}), coverage (${sem.decision_coverage_definition}), and overall (${sem.correct_over_all_frames_definition}).${sem.profile_digest ? ` Baseline profile digest: ${sem.profile_digest.slice(0, 12)}.` : ''}`
      : '');
    const bench = d.release_benchmark;
    put('evaluation-benchmark', bench
      ? `30-min release benchmark (${bench.workload || '1,800s'}): MPS ${bench.mps?.wall_clock_fps != null ? bench.mps.wall_clock_fps.toFixed(2) : '—'} wall FPS (${bench.mps?.wall_clock_seconds?.toFixed(1) || '—'}s wall for ${bench.mps?.source_sampling_fps || 2} FPS source, peak RSS ${bench.mps?.peak_rss_mib?.toFixed(1) || '—'} MiB).`
      : '');
  } catch (err) {
    put('evaluation-message', err.message);
  }
}

/* ---------- Interactive Camera Calibration ---------- */

let calData = {
  schema_version: 2,
  coordinate_space: 'normalized_0_to_1',
  calibration_id: 'cam-cal-1',
  camera_id: 'cam-1',
  teaching_zone: null,
  seating_zone: null,
  entry_exit_doorway: null,
  teacher_desk: null,
  entrance_exit_line: null,
  overlaps: [],
};
let calBgImage = null;

function syncCalJsonFromState() {
  calData.calibration_id = $('cal-id').value.trim() || calData.calibration_id;
  calData.camera_id = $('cal-camera').value.trim() || calData.camera_id;
  calData.room = $('cal-room').value.trim() || undefined;
  calData.valid_until = $('cal-valid').value || undefined;
  if (calData.entrance_exit_line) {
    calData.entrance_exit_line.positive_direction = $('cal-direction').value;
  }
  $('calibration-json').value = JSON.stringify(calData, null, 2);
}

function drawCalibrationCanvas() {
  const canvas = $('cal-canvas');
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (calBgImage) {
    ctx.drawImage(calBgImage, 0, 0, w, h);
  } else {
    ctx.fillStyle = '#131d22';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#263841';
    ctx.lineWidth = 1;
    for (let i = 1; i < 10; i++) {
      ctx.beginPath();
      ctx.moveTo((w * i) / 10, 0);
      ctx.lineTo((w * i) / 10, h);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, (h * i) / 10);
      ctx.lineTo(w, (h * i) / 10);
      ctx.stroke();
    }
  }

  const colors = {
    teaching_zone: '#14b8a6',
    seating_zone: '#60a5fa',
    entry_exit_doorway: '#f59e0b',
    teacher_desk: '#a78bfa',
  };
  for (const [key, color] of Object.entries(colors)) {
    const pts = calData[key];
    if (!Array.isArray(pts) || !pts.length) continue;
    ctx.strokeStyle = color;
    ctx.fillStyle = `${color}33`;
    ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach(([nx, ny], idx) => {
      if (idx === 0) ctx.moveTo(nx * w, ny * h);
      else ctx.lineTo(nx * w, ny * h);
    });
    if (pts.length >= 3) ctx.closePath();
    ctx.fill();
    ctx.stroke();
    for (const [nx, ny] of pts) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(nx * w, ny * h, 4, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  const line = calData.entrance_exit_line;
  if (line?.start && line?.end) {
    ctx.strokeStyle = '#ef4444';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(line.start[0] * w, line.start[1] * h);
    ctx.lineTo(line.end[0] * w, line.end[1] * h);
    ctx.stroke();
  }
}

$('cal-canvas').onclick = e => {
  const rect = $('cal-canvas').getBoundingClientRect();
  const nx = Math.max(0, Math.min(1, Number(((e.clientX - rect.left) / rect.width).toFixed(4))));
  const ny = Math.max(0, Math.min(1, Number(((e.clientY - rect.top) / rect.height).toFixed(4))));
  const layer = $('cal-layer').value;
  if (layer === 'entrance_exit_line') {
    const line = calData.entrance_exit_line;
    if (!line || (line.start && line.end && (line.end[0] !== line.start[0] || line.end[1] !== line.start[1]))) {
      calData.entrance_exit_line = { start: [nx, ny], end: [nx, ny], positive_direction: $('cal-direction').value };
    } else {
      calData.entrance_exit_line.end = [nx, ny];
    }
  } else {
    if (!Array.isArray(calData[layer])) calData[layer] = [];
    calData[layer].push([nx, ny]);
  }
  syncCalJsonFromState();
  drawCalibrationCanvas();
};

$('cal-undo').onclick = () => {
  const layer = $('cal-layer').value;
  if (layer === 'entrance_exit_line') {
    calData.entrance_exit_line = null;
  } else if (Array.isArray(calData[layer]) && calData[layer].length) {
    calData[layer].pop();
    if (!calData[layer].length) calData[layer] = null;
  }
  syncCalJsonFromState();
  drawCalibrationCanvas();
};

$('cal-clear-layer').onclick = () => {
  calData[$('cal-layer').value] = null;
  syncCalJsonFromState();
  drawCalibrationCanvas();
};

for (const id of ['cal-id', 'cal-camera', 'cal-room', 'cal-valid', 'cal-direction']) {
  $(id).onchange = () => { syncCalJsonFromState(); drawCalibrationCanvas(); };
}

$('cal-bg-rec').onchange = () => {
  const rid = $('cal-bg-rec').value;
  if (!rid) {
    calBgImage = null;
    drawCalibrationCanvas();
    return;
  }
  const vid = document.createElement('video');
  vid.muted = true;
  vid.playsInline = true;
  vid.src = `/api/recordings/${encodeURIComponent(rid)}/media`;
  vid.onloadeddata = () => {
    vid.currentTime = 0;
  };
  vid.onseeked = () => {
    calBgImage = vid;
    drawCalibrationCanvas();
  };
};

async function loadCalibration() {
  try {
    const [calRes, recRes] = await Promise.all([
      fetch('/api/calibration', { cache: 'no-store' }),
      fetch('/api/recordings', { cache: 'no-store' }),
    ]);
    const data = await calRes.json();
    const recs = recRes.ok ? (await recRes.json()).recordings || [] : [];
    const bgMenu = $('cal-bg-rec');
    bgMenu.replaceChildren(new Option('Normalized grid only', ''));
    for (const r of recs.filter(x => x.can_play)) bgMenu.add(new Option(r.display_name, r.id));

    if (data.configured !== false) {
      calData = data;
      $('cal-id').value = data.calibration_id || '';
      $('cal-camera').value = data.camera_id || '';
      $('cal-room').value = data.room || '';
      $('cal-valid').value = data.valid_until || '';
      if (data.entrance_exit_line?.positive_direction) {
        $('cal-direction').value = data.entrance_exit_line.positive_direction;
      }
      put('calibration-message', 'Loaded saved camera calibration.');
    } else {
      put('calibration-message', data.message || 'No calibration configured; click on canvas to define zones.');
    }
    $('calibration-json').value = JSON.stringify(calData, null, 2);
    drawCalibrationCanvas();
  } catch (err) {
    put('calibration-message', err.message);
  }
}

$('save-calibration').onclick = async () => {
  try {
    const parsed = JSON.parse($('calibration-json').value);
    const res = await fetch('/api/calibration', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(parsed),
    });
    const out = await res.json();
    if (!res.ok) throw Error(out.detail || 'Calibration rejected.');
    calData = out;
    $('calibration-json').value = JSON.stringify(out, null, 2);
    drawCalibrationCanvas();
    put('calibration-message', 'Calibration validated and saved locally.');
  } catch (err) {
    put('calibration-message', `Unable to save: ${err.message}`);
  }
};

/* ---------- Health & Refresh Settings ---------- */

async function loadHealth() {
  try {
    const res = await fetch('/api/health', { cache: 'no-store' });
    const h = await res.json();
    const pill = $('health-pill');
    pill.textContent = h.status === 'ready' ? `E02 Ready (${h.requested_device})` : 'Degraded';
    pill.className = `badge ${h.status === 'ready' ? 'green' : 'red'}`;
    put('settings-health', JSON.stringify(h, null, 2));
  } catch (err) {
    put('health-pill', 'Health error');
    put('settings-health', err.message);
  }
}

function scheduleRefresh() {
  clearInterval(refreshTimer);
  const ms = Number($('refresh-rate').value);
  if (ms > 0) refreshTimer = setInterval(load, ms);
}

const storedRate = localStorage.getItem('classpulse-refresh') || '1500';
$('refresh-rate').value = storedRate;
if ($('refresh-rate').value === '') $('refresh-rate').value = '1500';
$('refresh-rate').onchange = () => {
  localStorage.setItem('classpulse-refresh', $('refresh-rate').value);
  scheduleRefresh();
};
$('settings-refresh-now').onclick = () => { loadHealth(); load(); };

/* ---------- Bootstrap ---------- */

const initialView = (window.location.hash || '#overview').replace('#', '');
activateView(VIEW_TITLES[initialView] ? initialView : 'overview', { updateHash: false });
window.addEventListener('hashchange', () => {
  const v = (window.location.hash || '#overview').replace('#', '');
  activateView(VIEW_TITLES[v] ? v : 'overview', { updateHash: false });
});

loadHealth();
loadMonitorOptions().catch(() => {});
load();
scheduleRefresh();
