import { api } from "./api.js";
import { initShell } from "./auth_shell.js";
import { drawDetectionsOnCanvas, getConfidenceRaw, isTeacherCandidateDet, partitionDetections, primaryConfidenceColor } from "./overlay.js";
import { escapeHtml, formatDuration, showToast, statusBadgeHtml } from "./ui.js";

let sourceMode = window.location.pathname.includes("/live-feed") ? "live_feed" : "upload";

let recordings = [];
let occurrences = [];
let selectedRec = null;
let sessionId = null;
const MAX_OBS_CACHE = 4000;
const WINDOW_BEHIND_S = 12;
const WINDOW_AHEAD_S = 24;
const WINDOW_PREFETCH_EDGE_S = 6;
const WINDOW_FETCH_THROTTLE_MS = 200;
const FOLLOW_HEADROOM_S = 0.35;
const FOLLOW_RESUME_MARGIN_S = 0.8;

let detectionsTimeline = []; // bounded, sorted, deduplicated observation cache
let currentObservation = null;
let fetchedWindows = []; // [{ id, start, end }]
let pendingWindow = null; // { id, start, end, gen }
let playbackReqGen = 0;
let lastPlaybackFetchMs = 0;
let completedPlaybackSession = null;
let sessionLifecycle = null; // RUNNING | FINALIZING | COMPLETED | INCOMPLETE | FAILED | ...
let analysisPosition = 0;
let totalIndexedCount = 0;
let followAnalysis = true;
let pausedForAnalysis = false;
let selectedFpsPreset = "adaptive";
const unavailableObservation = { state: "no_data", display: { teacher_present: "N/A" } };
const awaitingObservation = { state: "awaiting_analysis", display: { teacher_present: "Awaiting" } };
const loadingObservation = { state: "loading", display: { teacher_present: "Loading" } };
let currentDetections = [];
let playbackMode = "original";
let annotatedReady = false;
let liveConn = null; // WebSocket or EventSource
let stickyTrackId = null;
let rafId = null;
let annViewMode = "teacher_only";
let currentAdminId = null;
let lastWsSaveMs = 0;

function wsLocalKey() {
  return currentAdminId ? `cp_studio_ws_${currentAdminId}` : null;
}

function saveWorkspaceLocal() {
  const key = wsLocalKey();
  if (!key) return;
  try {
    localStorage.setItem(
      key,
      JSON.stringify({
        recording_id: selectedRec?.id || null,
        session_id: sessionId || null,
        source_mode: sourceMode,
        lecture_occurrence_id: document.getElementById("cp-occ-select")?.value || null,
        playback_time: Number(videoEl?.currentTime || 0),
        playback_rate: Number(videoEl?.playbackRate || 1),
      })
    );
  } catch {
    // ignore storage quota errors
  }
}

async function persistWorkspaceServer() {
  saveWorkspaceLocal();
  try {
    await api.saveStudioWorkspace({
      recording_id: selectedRec?.id || null,
      session_id: sessionId || null,
      source_mode: sourceMode,
      lecture_occurrence_id: document.getElementById("cp-occ-select")?.value || null,
      playback_time: Number(videoEl?.currentTime || 0),
      playback_rate: Number(videoEl?.playbackRate || 1),
    });
  } catch {
    // ignore background save errors
  }
}

const videoEl = document.getElementById("cp-video-el");
const imgEl = document.getElementById("cp-img-el");
const overlayCanvas = document.getElementById("cp-overlay-canvas");

function clearOverlay() {
  const ctx = overlayCanvas.getContext("2d");
  ctx?.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);
}

function closeLiveConn() {
  if (liveConn) {
    try {
      liveConn.close();
    } catch {
      // ignore
    }
    liveConn = null;
  }
}

function updateOverview(dets = [], snapshot = null, observation = snapshot?.frame?.observation) {
  const { primary } = partitionDetections(dets, stickyTrackId, observation);
  if (primary?.track_id !== undefined && primary?.track_id !== null) {
    stickyTrackId = primary.track_id;
  }
  const candCount = dets.filter(isTeacherCandidateDet).length;
  document.getElementById("cp-ov-people").textContent = String(dets.length);
  document.getElementById("cp-ov-cand").textContent = String(candCount);

  const frPresent = document.getElementById("cp-fr-present");
  const frConf = document.getElementById("cp-fr-conf");
  const frBar = document.getElementById("cp-fr-bar");
  if (frPresent && frConf && frBar) {
    const score = observation?.teacher_confidence;
    const rawConf = score == null ? (primary ? getConfidenceRaw(primary) : null) : score * 100;
    const state = observation?.state ?? (primary?.role_confirmed ? "present" : "unknown");
    const labels = {
      present: "Present · Direct",
      inferred: observation?.basis === "short_gap_continuity" ? "Present · Short gap" : "Present · Tracking supported",
      unknown: observation?.support_reason === "temporarily_unobserved" ? "Temporarily unobserved" : "Teacher uncertain",
      absent: "Absent",
      no_data: "No Data",
      awaiting_analysis: "Awaiting analysis",
      loading: "Loading observation",
    };
    const isYes = state === "present" || state === "inferred";
    frPresent.textContent = labels[state] || labels.unknown;
    frPresent.dataset.presenceState = state;
    frPresent.className = `pill ${isYes ? "pill-ok" : "pill-neutral"}`;
    const evidence = document.getElementById("cp-fr-role-evidence");
    if (evidence) {
      const value = observation?.accumulated_role_evidence;
      evidence.textContent = value == null ? "—" : value.toFixed(2);
    }
    if (rawConf !== null) {
      const col = primaryConfidenceColor(rawConf);
      frConf.textContent = `${rawConf.toFixed(1)}%`;
      frBar.style.width = `${Math.max(0, Math.min(100, rawConf))}%`;
      frBar.style.backgroundColor = col;
    } else {
      frConf.textContent = "N/A";
      frBar.style.width = "0%";
      frBar.style.backgroundColor = "#8a94a6";
    }
  }
  if (snapshot) {
    const progress = snapshot.progress ?? (snapshot.duration > 0 ? snapshot.elapsed / snapshot.duration : null);
    const pct = sourceMode !== "upload" && snapshot.lifecycle === "RUNNING"
      ? "Live"
      : Number.isFinite(progress) ? `${Math.round(Math.max(0, Math.min(1, progress)) * 100)}%` : "—";
    document.getElementById("cp-ov-prog").textContent = snapshot.lifecycle === "FAILED" ? "Failed" : ["CANCELLED", "INTERRUPTED"].includes(snapshot.lifecycle) ? "Interrupted" : snapshot.lifecycle === "INCOMPLETE" ? "Incomplete coverage" : pct;
    const dur = sourceMode === "upload" ? (snapshot.duration ?? selectedRec?.duration_seconds ?? selectedRec?.duration) : null;
    const elapsed = snapshot.elapsed ?? videoEl.currentTime ?? 0;
    document.getElementById("cp-ov-time").textContent = dur ? `${Math.round(elapsed)}s / ${Math.round(dur)}s` : (sourceMode !== "upload" ? `${Math.round(elapsed)}s live` : `${Math.round(elapsed)}s`);
    const inf = snapshot.performance?.inference_fps;
    document.getElementById("cp-ov-fps").textContent = inf ? `${Number(inf).toFixed(2)} / native` : "— / native";
    if (sourceMode !== "upload") {
      document.getElementById("cp-ov-health").innerHTML = statusBadgeHtml(snapshot.frame?.camera_health || "healthy");
    }
    document.getElementById("cp-role-badge").innerHTML = statusBadgeHtml(
      primary?.role_confirmed ? "confirmed" : candCount > 0 ? "temporarily_uncertain" : "uncertain",
      primary?.role_confirmed ? "Detected teacher" : candCount > 0 ? "Primary candidate" : "No candidate"
    );
  }
}

function enableExports(sid, formats) {
  if (!sid) return;
  document.getElementById("cp-exp-report").disabled = !formats.includes("json");
  document.getElementById("cp-exp-mp4").disabled = sourceMode !== "upload";
  ["pdf", "csv", "json"].forEach((ext) => {
    const a = document.getElementById(`cp-dl-${ext}`);
    if (!formats.includes(ext)) {
      a.removeAttribute("href");
      a.style.pointerEvents = "none";
      a.style.opacity = "0.5";
      return;
    }
    a.href = `/api/monitor/${encodeURIComponent(sid)}/report.${ext}`;
    a.style.pointerEvents = "auto";
    a.style.opacity = "1";
  });
}

function resetObsCache() {
  detectionsTimeline = [];
  fetchedWindows = [];
  pendingWindow = null;
  playbackReqGen += 1;
  lastPlaybackFetchMs = 0;
  pausedForAnalysis = false;
}

function mergeObservations(rows, anchorTime = 0, { preferIncoming = true } = {}) {
  if (!Array.isArray(rows) || !rows.length) return;
  const byKey = new Map();
  for (const existing of detectionsTimeline) {
    const ts = Number(existing?.source_video_seconds);
    if (!Number.isFinite(ts) || ts < 0) continue;
    byKey.set(Math.round(ts * 1000), existing);
  }
  for (const row of rows) {
    const ts = Number(row?.source_video_seconds);
    if (!Number.isFinite(ts) || ts < 0) continue;
    const key = Math.round(ts * 1000);
    if (preferIncoming || !byKey.has(key)) {
      byKey.set(key, row);
    }
  }
  let merged = Array.from(byKey.values()).sort(
    (a, b) => Number(a.source_video_seconds) - Number(b.source_video_seconds)
  );
  if (merged.length > MAX_OBS_CACHE) {
    // Retain entries closest to the current playback anchor so long-video seeks never lose local context.
    merged.sort(
      (a, b) =>
        Math.abs(Number(a.source_video_seconds) - anchorTime) -
        Math.abs(Number(b.source_video_seconds) - anchorTime)
    );
    merged = merged
      .slice(0, MAX_OBS_CACHE)
      .sort((a, b) => Number(a.source_video_seconds) - Number(b.source_video_seconds));
    // Re-evaluate window coverage after eviction so future seeks re-fetch cleanly.
    fetchedWindows = [];
  }
  detectionsTimeline = merged;
}

function windowCovers(sid, t) {
  return fetchedWindows.some((w) => w.id === sid && w.start <= t && t <= w.end);
}

function windowPendingCovers(sid, t) {
  return Boolean(pendingWindow && pendingWindow.id === sid && pendingWindow.start <= t && t <= pendingWindow.end);
}

function recordFetchedWindow(sid, start, end) {
  const next = fetchedWindows.filter((w) => w.id === sid);
  next.push({ id: sid, start, end });
  next.sort((a, b) => a.start - b.start);
  const coalesced = [];
  for (const w of next) {
    const prev = coalesced[coalesced.length - 1];
    if (prev && w.start <= prev.end + 0.5) prev.end = Math.max(prev.end, w.end);
    else coalesced.push({ ...w });
  }
  fetchedWindows = coalesced.slice(-32);
}

function updateAnalysisPosition(ts) {
  const val = Number(ts);
  if (Number.isFinite(val) && val >= 0) {
    analysisPosition = Math.max(analysisPosition, val);
  }
}

function updateModeLabel(preset) {
  const el = document.getElementById("cp-ov-mode-label");
  if (!el) return;
  if (preset === "5") {
    el.textContent = "Fast Report (5 FPS sampling — differs from Standard 10 FPS)";
    el.style.display = "block";
  } else if (preset) {
    el.textContent = "Standard Analysis (Adaptive 10 FPS)";
    el.style.display = "block";
  } else {
    el.style.display = "none";
  }
}

function observationAt(t) {
  const len = detectionsTimeline.length;
  if (!len) {
    if (sessionLifecycle === "RUNNING" && t > analysisPosition + 0.5) return { observation: awaitingObservation, detections: [] };
    if (pendingWindow && pendingWindow.id === sessionId) return { observation: loadingObservation, detections: [] };
    return { observation: unavailableObservation, detections: [] };
  }
  let lo = 0;
  let hi = len;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (Number(detectionsTimeline[mid].source_video_seconds) <= t + 1e-6) lo = mid + 1;
    else hi = mid;
  }
  const prev = lo > 0 ? detectionsTimeline[lo - 1] : null;
  const next = lo < len ? detectionsTimeline[lo] : null;
  const pick = (() => {
    if (!prev) return next;
    if (!next) return prev;
    const dPrev = Math.abs(t - Number(prev.source_video_seconds));
    const dNext = Math.abs(Number(next.source_video_seconds) - t);
    return dNext < dPrev ? next : prev;
  })();
  if (!pick?.observation) {
    if (sessionLifecycle === "RUNNING" && t > analysisPosition + 0.5) return { observation: awaitingObservation, detections: [] };
    if (windowPendingCovers(sessionId, t)) return { observation: loadingObservation, detections: [] };
    return { observation: unavailableObservation, detections: [] };
  }
  const pickTs = Number(pick.source_video_seconds);
  const period = Number(pick.observation.sample_period_seconds) || (selectedFpsPreset === "5" ? 0.2 : 0.1);
  const tol = period + Math.min(0.15, 0.35 * period);
  if (Math.abs(t - pickTs) <= tol) {
    return pick;
  }
  if (sessionLifecycle === "RUNNING" && t > analysisPosition + 0.5) return { observation: awaitingObservation, detections: [] };
  if (windowPendingCovers(sessionId, t)) return { observation: loadingObservation, detections: [] };
  return { observation: unavailableObservation, detections: [] };
}

function requestPlaybackWindow(t, { force = false } = {}) {
  if (!sessionId) return;
  const activeRunning = sessionLifecycle === "RUNNING" || sessionLifecycle === "FINALIZING";
  const alreadyCovered = windowCovers(sessionId, t);
  const needsPrefetch = !windowCovers(sessionId, t + WINDOW_PREFETCH_EDGE_S);
  const runningAhead = activeRunning && t > analysisPosition - 2.0;
  if (!force && alreadyCovered && !needsPrefetch && !runningAhead) return;
  if (!force && windowPendingCovers(sessionId, t)) return;
  const now = performance.now();
  if (!force && now - lastPlaybackFetchMs < WINDOW_FETCH_THROTTLE_MS) return;

  const id = sessionId;
  const start = Math.max(0, Math.floor((t - WINDOW_BEHIND_S) * 10) / 10);
  const end = Math.ceil((t + WINDOW_AHEAD_S) * 10) / 10;
  const gen = ++playbackReqGen;
  lastPlaybackFetchMs = now;
  pendingWindow = { id, start, end, gen };

  api.getMonitorDetections(id, { start, end, limit: 300 }).then((response) => {
    // Discard stale responses from earlier seeks or previous sessions.
    if (id !== sessionId || gen < playbackReqGen) return;
    const rows = Array.isArray(response?.frames) ? response.frames : [];
    if (Number.isFinite(Number(response?.total_indexed))) {
      totalIndexedCount = Math.max(totalIndexedCount, Number(response.total_indexed));
    }
    if (rows.length) {
      mergeObservations(rows, videoEl.currentTime || t, { preferIncoming: true });
      const lastTs = Number(rows[rows.length - 1]?.source_video_seconds);
      if (Number.isFinite(lastTs)) updateAnalysisPosition(lastTs);
    }
    // Only cache coverage when session is finished or fetched range is within analyzed bounds.
    if (!activeRunning || end <= analysisPosition + 0.5) {
      recordFetchedWindow(id, start, end);
    }
  }).catch(() => {
    // Allow retry on subsequent frame/seek without poisoning window cache.
  }).finally(() => {
    if (pendingWindow?.gen === gen) pendingWindow = null;
  });
}

function renderSyncLoop() {
  if (sourceMode === "upload" && videoEl.style.display !== "none" && playbackMode === "original") {
    const t = videoEl.currentTime || 0;
    const dur = Number(selectedRec?.duration_seconds ?? selectedRec?.duration ?? (Number.isFinite(videoEl.duration) ? videoEl.duration : 0));
    const activeRunning = sessionLifecycle === "RUNNING" || sessionLifecycle === "FINALIZING";

    if (followAnalysis && activeRunning && analysisPosition >= 0) {
      if (!videoEl.paused && t > Math.max(0, analysisPosition - FOLLOW_HEADROOM_S)) {
        videoEl.pause();
        pausedForAnalysis = true;
      } else if (pausedForAnalysis && analysisPosition >= t + FOLLOW_RESUME_MARGIN_S) {
        pausedForAnalysis = false;
        videoEl.play().catch(() => {});
      }
    }

    if (sessionId) requestPlaybackWindow(t);
    const sample = sessionId ? observationAt(t) : { observation: unavailableObservation, detections: [] };
    const observation = sample?.observation ?? unavailableObservation;
    const dets = sample?.detections ?? [];
    const statusLabels = {
      awaiting_analysis: "Awaiting analysis",
      loading: "Loading observation",
      no_data: "No Data",
      unknown: "Teacher uncertain",
      present: "Observation available",
      inferred: "Observation available (tracked)",
      absent: "Teacher absent",
    };
    const healthEl = document.getElementById("cp-ov-health");
    if (healthEl) {
      healthEl.textContent = sessionId ? (statusLabels[observation.state] || "Observation available") : "Ready";
    }
    currentDetections = dets;
    drawDetectionsOnCanvas(overlayCanvas, videoEl, dets, { stickyTrackId, observation, viewMode: annViewMode });
    updateOverview(dets, null, observation);
    if (dur > 0) {
      document.getElementById("cp-ov-time").textContent = `${Math.round(t)}s / ${Math.round(dur)}s`;
    }
    const analysisTimeEl = document.getElementById("cp-ov-analysis-time");
    if (analysisTimeEl) {
      if (sessionId) {
        analysisTimeEl.textContent = dur > 0 ? `${Math.round(analysisPosition)}s / ${Math.round(dur)}s` : `${Math.round(analysisPosition)}s`;
      } else {
        analysisTimeEl.textContent = "—";
      }
    }
  } else if (sourceMode !== "upload" && imgEl.style.display !== "none") {
    // Live feed JPEG frames already include server-rendered annotations; keep canvas clear to avoid duplicate labels.
    clearOverlay();
  }
  rafId = window.requestAnimationFrame(renderSyncLoop);
}

function connectStream(sid) {
  closeLiveConn();
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${proto}//${window.location.host}/ws/monitor/${encodeURIComponent(sid)}`;
  let usedFallback = false;

  const onMessageData = (data) => {
    if (data.event === "unauthorized") {
      closeLiveConn();
      showToast("Session expired. Please sign in again.", "warning");
      window.location.replace("/login");
      return;
    }
    if (data.event === "complete") {
      closeLiveConn();
      onSessionComplete(sid);
      return;
    }
    const dets = data.detections || data.frame?.detections || [];
    const ts = Number(data.source_timestamp ?? data.frame?.source_video_seconds ?? data.elapsed ?? 0);
    if (sourceMode !== "upload") {
      currentDetections = dets;
      currentObservation = data.observation || null;
      if (data.camera_health === "no_data") {
        imgEl.style.display = "none";
        document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("no_data", "disconnected");
      } else {
        document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("running", "live");
        const connBtn = document.getElementById("cp-lf-connect");
        const startBtn = document.getElementById("cp-lf-start");
        const stopBtn = document.getElementById("cp-lf-stop");
        const discBtn = document.getElementById("cp-lf-disconnect");
        if (connBtn) connBtn.disabled = true;
        if (startBtn) startBtn.disabled = true;
        if (stopBtn) stopBtn.disabled = false;
        if (discBtn) discBtn.disabled = false;
      }
      if (data.jpeg) {
        imgEl.src = data.jpeg.startsWith("data:") ? data.jpeg : `data:image/jpeg;base64,${data.jpeg}`;
        imgEl.style.display = "block";
        document.getElementById("cp-upload-drop").style.display = "none";
        document.getElementById("cp-stage-box")?.classList.remove("stage-empty");
      }
    }
    if (data.lifecycle) sessionLifecycle = data.lifecycle;
    if (ts >= 0) {
      updateAnalysisPosition(ts);
      mergeObservations(
        [{ source_video_seconds: ts, detections: dets, observation: data.observation }],
        sourceMode === "upload" ? (videoEl.currentTime || ts) : ts,
        { preferIncoming: false }
      );
    }
    updateOverview(dets, {
      lifecycle: data.lifecycle || "RUNNING",
      elapsed: ts,
      duration: data.duration ?? selectedRec?.duration_seconds ?? selectedRec?.duration,
      progress: data.progress,
      frame: { camera_health: data.camera_health || "healthy", observation: data.observation },
      performance: { inference_fps: data.processing_fps },
    });
  };

  try {
    const ws = new WebSocket(wsUrl);
    liveConn = ws;
    ws.onmessage = (e) => {
      try {
        onMessageData(JSON.parse(e.data));
      } catch {
        // ignore
      }
    };
    ws.onerror = () => {
      if (!usedFallback) {
        usedFallback = true;
        connectSseFallback(sid, onMessageData);
      }
    };
  } catch {
    connectSseFallback(sid, onMessageData);
  }
}

function connectSseFallback(sid, onMessageData) {
  closeLiveConn();
  const es = new EventSource(api.streamUrl(sid));
  liveConn = es;
  es.addEventListener("frame", (e) => {
    try {
      onMessageData(JSON.parse(e.data));
    } catch {
      // ignore
    }
  });
  es.addEventListener("complete", () => {
    es.close();
    onSessionComplete(sid);
  });
  es.addEventListener("unauthorized", () => {
    es.close();
    showToast("Session expired. Please sign in again.", "warning");
    window.location.replace("/login");
  });
}

function renderInteractiveTimeline(trackEl, hoverEl, timeline = [], duration = 0) {
  if (!trackEl || !Array.isArray(timeline) || !timeline.length || duration <= 0) return false;
  const colorMap = {
    model_supported_role: "#15803D",
    present: "#15803D",
    inferred: "#0369A1", unknown: "#B45309", uncertain: "#B45309",
    absent: "#BE123C",
    no_data: "#CBD5E1",
  };
  const labelMap = {
    model_supported_role: "Teacher present",
    present: "Teacher present",
    inferred: "Tracking supported", unknown: "Uncertain", uncertain: "Uncertain",
    absent: "Teacher absent",
    no_data: "No Data",
  };
  trackEl.innerHTML = timeline
    .map((seg) => {
      const s = Number(seg.start || 0);
      const e = Number(seg.end || s);
      const w = Math.max(0, ((e - s) / duration) * 100);
      const st = seg.state || "no_data";
      const lbl = labelMap[st] || st;
      return `<button type="button" data-seek="${s.toFixed(2)}" title="${lbl}: ${s.toFixed(1)}s–${e.toFixed(1)}s (${(e - s).toFixed(1)}s)" style="width:${w.toFixed(3)}%;height:100%;border:0;padding:0;margin:0;background:${colorMap[st] || "#94A3B8"};cursor:pointer;flex-shrink:0;" aria-label="${lbl} ${s.toFixed(1)}s to ${e.toFixed(1)}s"></button>`;
    })
    .join("");
  trackEl.querySelectorAll("[data-seek]").forEach((btn) => {
    btn.addEventListener("mouseenter", () => {
      if (hoverEl) hoverEl.textContent = btn.title;
    });
    btn.addEventListener("click", () => {
      const t = Number(btn.dataset.seek);
      if (sourceMode === "upload" && Number.isFinite(t)) {
        videoEl.currentTime = t;
        document.getElementById("cp-rep-modal").style.display = "none";
      }
    });
  });
  return true;
}

async function onSessionComplete(sid) {
  document.getElementById("cp-start-btn").style.display = "inline-flex";
  document.getElementById("cp-stop-btn").style.display = "none";
  try {
    const st = await api.getMonitorStatus(sid).catch(() => null);
    if (st) {
      sessionLifecycle = st.lifecycle || (st.analysis_complete ? "COMPLETED" : sessionLifecycle);
      if (Number.isFinite(Number(st.elapsed))) updateAnalysisPosition(Number(st.elapsed));
      if (st.target_sampling_fps === 5 || st.fps_preset === "5") {
        selectedFpsPreset = "5";
        updateModeLabel("5");
      }
      if (st.annotated_mp4_ready) {
        annotatedReady = true;
        document.getElementById("cp-playback-mode-wrap").style.display = "flex";
      }
      updateOverview(currentDetections, st);
    }
    // Invalidate pre-completion window cache so the current playback region reloads with final ledger projection.
    fetchedWindows = [];
    pendingWindow = null;
    if (sourceMode === "upload") {
      requestPlaybackWindow(videoEl.currentTime || 0, { force: true });
    }
    if (["COMPLETED", "INCOMPLETE"].includes(st?.lifecycle) || st?.recovered_from_disk) {
      completedPlaybackSession = sid;
      pausedForAnalysis = false;
      const repRes = await api.getAnalysisReport(sid).catch(() => null);
      if (repRes?.timeline?.length && !repRes.artifact_integrity?.reanalysis_required) {
        const dur = Number(repRes.duration_seconds ?? (repRes.recording?.duration || selectedRec?.duration_seconds || selectedRec?.duration || 0));
        if (renderInteractiveTimeline(document.getElementById("cp-tl-track"), document.getElementById("cp-tl-hover"), repRes.timeline, dur)) {
          document.getElementById("cp-studio-timeline").style.display = "grid";
        }
      }
      const tail = repRes?.timeline?.at(-1);
      if (tail?.state === "no_data" && tail.end - tail.start > 2) {
        document.getElementById("cp-ov-prog").textContent = "Incomplete coverage";
      }
      enableExports(sid, repRes?.artifact_integrity?.formats || []);
    }
    if (st?.lifecycle === "COMPLETED") {
      showToast("Analysis completed.", "success");
    } else if (st?.error || st?.report_error) {
      showToast(st.error || st.report_error, "warning");
    }
  } catch {
    // ignore
  }
}

function selectRecording(rec) {
  selectedRec = rec;
  sessionId = null;
  completedPlaybackSession = null;
  sessionLifecycle = null;
  analysisPosition = 0;
  totalIndexedCount = 0;
  resetObsCache();
  currentDetections = [];
  annotatedReady = false;
  clearOverlay();
  document.getElementById("cp-playback-mode-wrap").style.display = "none";
  if (!rec) {
    videoEl.style.display = "none";
    document.getElementById("cp-upload-drop").style.display = "grid";
    document.getElementById("cp-stage-box")?.classList.add("stage-empty");
    document.getElementById("cp-start-btn").disabled = true;
    document.getElementById("cp-stage-badge").innerHTML = "";
    persistWorkspaceServer();
    return;
  }
  document.getElementById("cp-upload-drop").style.display = "none";
  document.getElementById("cp-stage-box")?.classList.remove("stage-empty");
  imgEl.style.display = "none";
  videoEl.style.display = "block";
  videoEl.src = api.recordingMediaUrl(rec.id);
  videoEl.load();
  document.getElementById("cp-start-btn").disabled = false;
  document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("ready", "ready");
  document.getElementById("cp-existing-rec").value = rec.id;
  document.getElementById("cp-upload-rec-bar").value = rec.id;
  persistWorkspaceServer();
}

function switchSource(mode) {
  sourceMode = mode;
  closeLiveConn();
  clearOverlay();
  document.querySelectorAll(".source-tab").forEach((t) => {
    const active = t.dataset.source === mode;
    t.classList.toggle("active", active);
    t.setAttribute("aria-selected", String(active));
  });
  document.getElementById("cp-controls-upload").style.display = mode === "upload" ? "grid" : "none";
  document.getElementById("cp-controls-live").style.display = mode === "live_feed" ? "flex" : "none";
  const followWrap = document.getElementById("cp-follow-wrap");
  if (followWrap) followWrap.style.display = mode === "upload" ? "inline-flex" : "none";
  if (mode === "upload") {
    imgEl.style.display = "none";
    if (!selectedRec) {
      videoEl.style.display = "none";
      document.getElementById("cp-upload-drop").style.display = "grid";
      document.getElementById("cp-stage-box")?.classList.add("stage-empty");
    } else {
      videoEl.style.display = "block";
      document.getElementById("cp-upload-drop").style.display = "none";
      document.getElementById("cp-stage-box")?.classList.remove("stage-empty");
    }
  } else {
    videoEl.style.display = "none";
    document.getElementById("cp-upload-drop").style.display = "none";
    document.getElementById("cp-stage-box")?.classList.remove("stage-empty");
    // Hide stale upload-session artifacts when entering Live feed.
    const tl = document.getElementById("cp-studio-timeline");
    if (tl) tl.style.display = "none";
    const pm = document.getElementById("cp-playback-mode-wrap");
    if (pm) pm.style.display = "none";
    const ml = document.getElementById("cp-ov-mode-label");
    if (ml) ml.style.display = "none";
    const progEl = document.getElementById("cp-ov-prog");
    if (progEl) progEl.textContent = "Live";
    const aPosEl = document.getElementById("cp-ov-analysis-time");
    if (aPosEl) aPosEl.textContent = "—";
    const expRep = document.getElementById("cp-exp-report");
    if (expRep) expRep.disabled = true;
    const expMp4 = document.getElementById("cp-exp-mp4");
    if (expMp4) expMp4.disabled = true;
    ["pdf", "csv", "json"].forEach((ext) => {
      const a = document.getElementById(`cp-dl-${ext}`);
      if (a) {
        a.removeAttribute("href");
        a.style.pointerEvents = "none";
        a.style.opacity = "0.45";
      }
    });
  }
}

async function loadMetadata() {
  try {
    const [recRes, occRes] = await Promise.all([
      api.listRecordings().catch(() => ({ recordings: [] })),
      api.listOccurrences().catch(() => ({ occurrences: [] })),
    ]);
    recordings = (recRes.recordings || []).filter((r) => r.can_analyze !== false);
    occurrences = occRes.occurrences || [];

    const opts = recordings.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.display_name || r.filename || r.original_filename || r.id)}</option>`).join("");
    document.getElementById("cp-existing-rec").innerHTML = `<option value="">Or select existing recording…</option>${opts}`;
    document.getElementById("cp-upload-rec-bar").innerHTML = `<option value="">Select recording…</option>${opts}`;
    const occHtml =
      `<option value="">Standalone (no lecture)</option>` +
      occurrences.map((o) => `<option value="${escapeHtml(o.id)}">${escapeHtml(o.subject)} (${escapeHtml(o.room_code || "")})</option>`).join("");
    document.getElementById("cp-occ-select").innerHTML = occHtml;
    const lfOcc = document.getElementById("cp-lf-occ-select");
    if (lfOcc) lfOcc.innerHTML = occHtml;
  } catch {
    // ignore
  }
}

async function restoreWorkspace() {
  let ws = null;
  try {
    ws = await api.getStudioWorkspace();
  } catch {
    ws = null;
  }
  const key = wsLocalKey();
  let localWs = null;
  if (key) {
    try {
      localWs = JSON.parse(localStorage.getItem(key) || "null");
    } catch {
      localWs = null;
    }
  }
  if (ws?.recording_missing) {
    showToast("Previous recording is no longer available.", "warning");
  }
  const linked = new URLSearchParams(window.location.search);
  const linkedRecording = linked.get("recording_id");
  const recId = linkedRecording || ws?.recording_id || localWs?.recording_id || null;
  const sessId = linkedRecording ? linked.get("session_id") : ws?.session_id || localWs?.session_id || null;
  const occId = linkedRecording ? "" : ws?.lecture_occurrence_id || localWs?.lecture_occurrence_id || "";
  const savedTime = linkedRecording ? 0 : Number(localWs?.playback_time ?? ws?.playback_time ?? 0);
  const savedRate = linkedRecording ? 1 : Number(localWs?.playback_rate ?? ws?.playback_rate ?? 1);

  if (occId) {
    const occSel = document.getElementById("cp-occ-select");
    if (occSel) occSel.value = occId;
  }
  if (recId) {
    const rec = recordings.find((r) => r.id === recId) || null;
    if (rec) {
      selectedRec = rec;
      document.getElementById("cp-upload-drop").style.display = "none";
      document.getElementById("cp-stage-box")?.classList.remove("stage-empty");
      imgEl.style.display = "none";
      videoEl.style.display = "block";
      videoEl.src = api.recordingMediaUrl(rec.id);
      videoEl.addEventListener(
        "loadedmetadata",
        () => {
          if (savedTime > 0 && Number.isFinite(videoEl.duration) && savedTime < videoEl.duration) {
            videoEl.currentTime = savedTime;
          }
          if (savedRate > 0) videoEl.playbackRate = savedRate;
        },
        { once: true }
      );
      videoEl.load();
      document.getElementById("cp-start-btn").disabled = false;
      document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("ready", "ready");
      document.getElementById("cp-existing-rec").value = rec.id;
      document.getElementById("cp-upload-rec-bar").value = rec.id;
    }
  }
  if (sessId) {
    try {
      const st = await api.getMonitorStatus(sessId);
      sessionId = sessId;
      sessionLifecycle = st?.lifecycle || (st?.analysis_complete ? "COMPLETED" : null);
      if (Number.isFinite(Number(st?.elapsed))) updateAnalysisPosition(Number(st.elapsed));
      if (st?.target_sampling_fps === 5 || st?.fps_preset === "5") {
        selectedFpsPreset = "5";
        updateModeLabel("5");
      } else {
        updateModeLabel("adaptive");
      }
      resetObsCache();
      if (st?.lifecycle === "RUNNING" || st?.lifecycle === "FINALIZING") {
        document.getElementById("cp-start-btn").style.display = "none";
        document.getElementById("cp-stop-btn").style.display = "inline-flex";
        updateOverview([], st);
        requestPlaybackWindow(savedTime || 0, { force: true });
        connectStream(sessId);
      } else if (["COMPLETED", "INCOMPLETE"].includes(st?.lifecycle) || st?.recovered_from_disk) {
        await onSessionComplete(sessId);
      } else {
        updateOverview([], st);
        if (st?.error) showToast(st.error, "warning");
      }
    } catch {
      // session no longer exists
    }
  }
}

async function boot() {
  const user = await initShell();
  if (!user) return;
  currentAdminId = user.admin_id || null;
  switchSource(sourceMode);
  rafId = window.requestAnimationFrame(renderSyncLoop);

  videoEl.addEventListener("timeupdate", () => {
    const now = Date.now();
    if (now - lastWsSaveMs >= 1000) {
      lastWsSaveMs = now;
      saveWorkspaceLocal();
    }
  });
  videoEl.addEventListener("seeking", () => {
    pausedForAnalysis = false;
    clearOverlay();
    if (sessionId) requestPlaybackWindow(videoEl.currentTime || 0, { force: true });
  });
  videoEl.addEventListener("seeked", () => {
    if (sessionId) requestPlaybackWindow(videoEl.currentTime || 0, { force: true });
  });
  videoEl.addEventListener("ratechange", saveWorkspaceLocal);
  const followCb = document.getElementById("cp-follow-analysis");
  if (followCb) {
    followAnalysis = followCb.checked;
    followCb.addEventListener("change", () => {
      followAnalysis = followCb.checked;
      pausedForAnalysis = false;
    });
  }
  const presetSel = document.getElementById("cp-perf-preset");
  const presetNote = document.getElementById("cp-preset-note");
  if (presetSel) {
    const syncPresetNote = () => {
      selectedFpsPreset = presetSel.value;
      if (presetNote) presetNote.style.display = presetSel.value === "5" ? "block" : "none";
    };
    syncPresetNote();
    presetSel.addEventListener("change", syncPresetNote);
  }
  window.addEventListener("beforeunload", () => {
    saveWorkspaceLocal();
  });
  document.getElementById("cp-occ-select")?.addEventListener("change", persistWorkspaceServer);

  document.querySelectorAll(".source-tab").forEach((t) => {
    t.addEventListener("click", () => switchSource(t.dataset.source));
  });

  document.getElementById("cp-existing-rec").addEventListener("change", (e) => {
    selectRecording(recordings.find((r) => r.id === e.target.value) || null);
  });
  document.getElementById("cp-upload-rec-bar").addEventListener("change", (e) => {
    selectRecording(recordings.find((r) => r.id === e.target.value) || null);
  });
  document.getElementById("cp-new-upload-btn").addEventListener("click", () => {
    selectRecording(null);
  });

  const handleVideoUpload = async (file) => {
    if (!file) return;
    showToast(`Uploading ${file.name}…`, "info");
    try {
      const res = await api.uploadRecording(file);
      let rec = res.recording;
      if (rec?.id && rec.processing_status !== "validated") {
        rec = await api.validateRecording(rec.id);
      }
      await loadMetadata();
      if (rec && rec.can_analyze === false) {
        showToast(`Recording "${rec.display_name || rec.filename || file.name}" is ${rec.authorization_status || "not permitted"} and cannot be analyzed.`, "error");
        return;
      }
      selectRecording(rec);
      showToast(`Uploaded and validated ${rec.display_name || rec.filename || file.name}.`, "success");
    } catch (err) {
      showToast(err?.message || "Upload failed.", "error");
    }
  };

  document.getElementById("cp-file-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    try {
      await handleVideoUpload(file);
    } finally {
      e.target.value = "";
    }
  });

  const dropZone = document.getElementById("cp-upload-drop");
  const stageBox = document.getElementById("cp-stage-box");
  for (const target of [dropZone, stageBox].filter(Boolean)) {
    target.addEventListener("dragover", (e) => {
      if (sourceMode !== "upload") return;
      e.preventDefault();
      e.stopPropagation();
      dropZone?.classList.add("drag-active");
    });
    target.addEventListener("dragleave", (e) => {
      if (sourceMode !== "upload") return;
      e.preventDefault();
      dropZone?.classList.remove("drag-active");
    });
    target.addEventListener("drop", async (e) => {
      if (sourceMode !== "upload") return;
      e.preventDefault();
      e.stopPropagation();
      dropZone?.classList.remove("drag-active");
      const file = e.dataTransfer?.files?.[0];
      if (file) await handleVideoUpload(file);
    });
  }

  document.getElementById("cp-folder-import-btn").addEventListener("click", async () => {
    const folder_path = document.getElementById("cp-folder-path").value.trim();
    const fps = Number(document.getElementById("cp-folder-fps").value || 5);
    if (!folder_path) return;
    try {
      const res = await api.importFolder(folder_path, fps);
      await loadMetadata();
      if (res.recording) selectRecording(res.recording);
      showToast("Frame folder imported.", "success");
    } catch (err) {
      showToast(err?.message || "Frame folder import failed.", "error");
    }
  });

  document.getElementById("cp-start-btn").addEventListener("click", async () => {
    const startBtn = document.getElementById("cp-start-btn");
    if (!selectedRec || startBtn.disabled) return;
    startBtn.disabled = true;
    startBtn.textContent = "Starting…";
    try {
      const preset = document.getElementById("cp-perf-preset").value;
      selectedFpsPreset = preset;
      const res = await api.startMonitor({
        recording_id: selectedRec.id,
        fps_preset: preset,
        lecture_occurrence_id: document.getElementById("cp-occ-select").value || null,
      });
      sessionId = res.session_id || res.id;
      completedPlaybackSession = null;
      sessionLifecycle = "RUNNING";
      analysisPosition = 0;
      totalIndexedCount = 0;
      resetObsCache();
      currentDetections = [];
      updateModeLabel(preset);
      persistWorkspaceServer();
      startBtn.style.display = "none";
      startBtn.textContent = "Start analysis";
      startBtn.disabled = false;
      document.getElementById("cp-stop-btn").style.display = "inline-flex";
      connectStream(sessionId);
      requestPlaybackWindow(videoEl.currentTime || 0, { force: true });
      if (videoEl.paused) videoEl.play().catch(() => {});
    } catch (err) {
      startBtn.textContent = "Start analysis";
      startBtn.disabled = false;
      showToast(err?.message || "Failed to start analysis.", "error");
    }
  });

  document.getElementById("cp-stop-btn").addEventListener("click", async () => {
    if (!sessionId) return;
    try {
      await api.stopMonitor(sessionId);
      closeLiveConn();
      document.getElementById("cp-start-btn").style.display = "inline-flex";
      document.getElementById("cp-stop-btn").style.display = "none";
    } catch (err) {
      showToast(err?.message || "Failed to stop analysis.", "error");
    }
  });

  document.getElementById("cp-mode-orig").addEventListener("click", () => {
    if (!selectedRec) return;
    playbackMode = "original";
    videoEl.src = api.recordingMediaUrl(selectedRec.id);
    videoEl.load();
  });
  document.getElementById("cp-mode-ann").addEventListener("click", () => {
    if (!sessionId || !annotatedReady) return;
    playbackMode = "annotated";
    clearOverlay();
    videoEl.src = api.annotatedMp4Url(sessionId);
    videoEl.load();
  });

  document.getElementById("cp-fullscreen-btn").addEventListener("click", () => {
    const box = document.getElementById("cp-stage-box");
    if (!document.fullscreenElement) box.requestFullscreen?.().catch(() => {});
    else document.exitFullscreen?.().catch(() => {});
  });

  // Live Feed controls
  const getRtspUrl = () => {
    const inp = document.getElementById("cp-rtsp-url");
    return (inp?.value || inp?.placeholder || "").trim();
  };

  document.getElementById("cp-lf-connect").addEventListener("click", async () => {
    const url = getRtspUrl();
    if (!url) return showToast("Enter an RTSP stream URL.", "warning");
    const btn = document.getElementById("cp-lf-connect");
    btn.disabled = true;
    try {
      await api.connectLiveFeed(url);
      detectionsTimeline = [];
      currentDetections = [];
      clearOverlay();
      document.getElementById("cp-lf-start").disabled = false;
      document.getElementById("cp-lf-disconnect").disabled = false;
      document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("ready", "connected");
      showToast("RTSP feed connected.", "success");
    } catch (err) {
      document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("no_data", "disconnected");
      showToast(err?.message || "Failed to connect live feed.", "error");
    } finally {
      btn.disabled = false;
    }
  });
  document.getElementById("cp-lf-start").addEventListener("click", async () => {
    const url = getRtspUrl();
    const occId = document.getElementById("cp-lf-occ-select")?.value || document.getElementById("cp-occ-select")?.value || null;
    try {
      const res = await api.startLiveFeed({ stream_url: url || null, lecture_occurrence_id: occId });
      sessionId = res.session_id || res.id;
      document.getElementById("cp-lf-connect").disabled = true;
      document.getElementById("cp-lf-stop").disabled = false;
      document.getElementById("cp-lf-disconnect").disabled = false;
      document.getElementById("cp-lf-start").disabled = true;
      document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml("running", "live");
      connectStream(sessionId);
      showToast("Live detection started (Hybrid G3).", "success");
    } catch (err) {
      showToast(err?.message || "Failed to start live detection.", "error");
    }
  });
  document.getElementById("cp-lf-stop").addEventListener("click", async () => {
    try {
      const stopped = await api.stopLiveFeed(sessionId);
      closeLiveConn();
      if (stopped.report_ready) await onSessionComplete(sessionId);
      document.getElementById("cp-lf-stop").disabled = true;
      document.getElementById("cp-lf-start").disabled = false;
      document.getElementById("cp-stage-badge").innerHTML = statusBadgeHtml(stopped.lifecycle, stopped.report_ready ? "Stopped" : stopped.lifecycle);
      if (stopped.report_error) showToast(stopped.report_error, "error");
    } catch (err) {
      showToast(err?.message || "Failed to stop live feed.", "error");
    }
  });
  document.getElementById("cp-lf-disconnect").addEventListener("click", async () => {
    try {
      await api.disconnectLiveFeed();
      closeLiveConn();
      clearOverlay();
      imgEl.style.display = "none";
      document.getElementById("cp-lf-start").disabled = true;
      document.getElementById("cp-lf-stop").disabled = true;
      document.getElementById("cp-lf-disconnect").disabled = true;
      document.getElementById("cp-stage-badge").innerHTML = "";
      showToast("Live feed disconnected.", "info");
    } catch (err) {
      showToast(err?.message || "Disconnect failed.", "error");
    }
  });

  document.getElementById("cp-ann-view")?.addEventListener("change", (e) => {
    annViewMode = e.target.value || "teacher_only";
  });

  // Export report & MP4
  document.getElementById("cp-exp-mp4").addEventListener("click", async () => {
    if (!sessionId) return;
    try {
      const res = await api.exportAnnotatedMp4(sessionId);
      annotatedReady = true;
      document.getElementById("cp-playback-mode-wrap").style.display = "flex";
      showToast("Annotated MP4 generated.", "success");
      if (res.url) window.open(res.url, "_blank");
    } catch (err) {
      showToast(err?.message || "Export failed.", "error");
    }
  });
  document.getElementById("cp-exp-report").addEventListener("click", async () => {
    if (!sessionId) return;
    try {
      const rep = await api.getAnalysisReport(sessionId);
      const ds = rep.detection_summary || {};
      const rec = rep.recording || {};
      const integrity = rep.artifact_integrity || {};
      const showTotals = integrity.status === "valid" || integrity.status === "historical";
      const lp = rep.lecture_punctuality || null;
      const dur = Number(rep.duration_seconds ?? rec.duration ?? 0);
      const obsSec = Number(ds.observed_role_seconds || 0);
      const pct = dur > 0 ? Math.round((obsSec / dur) * 100) : 0;
      const covPct = Math.round((ds.coverage_ratio ?? (ds.analyzed_frames ? (ds.valid_observations || 0) / ds.analyzed_frames : 0)) * 100);
      const noDataSec = (rep.timeline || []).filter((s) => s.state === "no_data").reduce((a, s) => a + Math.max(0, Number(s.end) - Number(s.start)), 0);
      const evList = Array.isArray(rep.evidence) ? rep.evidence : [];
      const bodyEl = document.getElementById("cp-rm-rep-body");
      bodyEl.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div>
            <div style="font-weight:600;font-size:1rem;">${escapeHtml(rec.filename || rep.session_id || "Session")}</div>
            <div style="font-size:0.82rem;color:var(--muted);">${escapeHtml(rep.model?.actual_device || "cpu")} · ${escapeHtml(rep.model?.version || "Hybrid G / V2")} · Generated ${escapeHtml((rep.generated_at || "").slice(0, 19).replace("T", " "))} UTC</div>
          </div>
          ${integrity.status !== "valid" ? statusBadgeHtml("pending", integrity.reanalysis_required ? "Re-analysis required" : "Historical · unverified") : lp ? statusBadgeHtml(lp.criterion_75_status || "PENDING", `75% Criterion: ${lp.criterion_75_status || "PENDING"}`) : statusBadgeHtml("ready", "Standalone Video Summary")}
        </div>
        ${showTotals ? `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;">
          <div class="metric-tile"><span class="metric-tile__label">Supported share of source</span><span class="metric-tile__value">${pct}%</span></div>
          <div class="metric-tile"><span class="metric-tile__label">Supported presence</span><span class="metric-tile__value">${formatDuration(obsSec)}</span></div>
          ${rep.presence_totals ? [
            ["Direct presence", ds.confirmed_present_seconds], ["Tracking supported", ds.inferred_seconds],
            ["Confirmed absence", ds.absent_seconds], ["Uncertain", ds.unknown_seconds],
          ].map(([label, seconds]) => `<div class="metric-tile"><span class="metric-tile__label">${label}</span><span class="metric-tile__value">${formatDuration(seconds || 0)}</span></div>`).join("") : ""}
          <div class="metric-tile"><span class="metric-tile__label">Source duration</span><span class="metric-tile__value">${formatDuration(dur)}</span></div>
          <div class="metric-tile"><span class="metric-tile__label">Monitoring coverage</span><span class="metric-tile__value">${covPct}%</span></div>
          <div class="metric-tile"><span class="metric-tile__label">No Data duration</span><span class="metric-tile__value">${formatDuration(noDataSec)}</span></div>
        </div>
        ${rep.presence_totals ? '<p class="muted">Tracking support uses compatible observations of an established lecturer and may include brief gaps confirmed by reappearance. Uncertain time remains unresolved.</p>' : ""}
        ${lp ? `
          <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;padding:10px 12px;background:var(--bg-inset);border-radius:var(--radius-md);font-size:0.84rem;">
            <div><strong>Start status:</strong> ${escapeHtml(lp.start_status || "—")}</div>
            <div><strong>End status:</strong> ${escapeHtml(lp.end_status || "—")}</div>
            <div><strong>Minutes late:</strong> ${lp.minutes_late ?? "—"}</div>
            <div><strong>Minutes early:</strong> ${lp.minutes_early ?? "—"}</div>
          </div>` : `<div style="font-size:0.82rem;color:var(--muted);padding:8px 12px;background:var(--bg-inset);border-radius:var(--radius-md);">Standalone recording without scheduled lecture boundaries: video-relative metrics only (no late/early punctuality label).</div>`}
        <div style="display:grid;gap:6px;">
          <div style="display:flex;justify-content:space-between;font-size:0.82rem;color:var(--muted);">
            <strong>Interactive Presence Timeline (click to seek)</strong>
            <span id="cp-rep-tl-hover" class="mono"></span>
          </div>
          <div id="cp-rep-tl-track" class="timeline-track"></div>
        </div>
        ` : ""}
        ${evList.length ? `
          <div style="display:grid;gap:8px;">
            <strong style="font-size:0.88rem;">Visual Evidence Gallery</strong>
            <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px;">
              ${evList.slice(0, 8).map((ev) => {
                const srcUrl = `/api/monitor/${encodeURIComponent(sessionId)}/evidence/${encodeURIComponent(ev.path)}`;
                return `<div style="border:1px solid var(--border);border-radius:var(--radius-sm);padding:8px;display:grid;gap:6px;">
                  <img src="${srcUrl}" alt="Evidence at ${Number(ev.source_timestamp || 0).toFixed(1)}s" data-lb-src="${srcUrl}" data-lb-cap="Timestamp ${Number(ev.source_timestamp || 0).toFixed(2)}s" style="width:100%;height:110px;object-fit:cover;border-radius:4px;cursor:zoom-in;" />
                  <div style="display:flex;justify-content:space-between;align-items:center;font-size:0.75rem;">
                    <span class="mono">${Number(ev.source_timestamp || 0).toFixed(1)}s</span>
                    ${sourceMode === "upload" ? `<button type="button" class="btn btn-xs btn-ghost" data-ev-seek="${Number(ev.source_timestamp || 0)}">Seek</button>` : ""}
                  </div>
                </div>`;
              }).join("")}
            </div>
          </div>` : ""}
        <div style="display:flex;gap:8px;flex-wrap:wrap;padding-top:6px;border-top:1px solid var(--border);">
          ${(integrity.formats || []).map((format) => `<a class="btn btn-sm" href="/api/monitor/${encodeURIComponent(sessionId)}/report.${format}" target="_blank">${format.toUpperCase()}</a>`).join("")}
        </div>`;
      renderInteractiveTimeline(document.getElementById("cp-rep-tl-track"), document.getElementById("cp-rep-tl-hover"), rep.timeline || [], dur);
      bodyEl.querySelectorAll("[data-ev-seek]").forEach((b) =>
        b.addEventListener("click", () => {
          videoEl.currentTime = Number(b.dataset.evSeek);
          document.getElementById("cp-rep-modal").style.display = "none";
        })
      );
      bodyEl.querySelectorAll("[data-lb-src]").forEach((img) =>
        img.addEventListener("click", () => {
          document.getElementById("cp-ev-lb-img").src = img.dataset.lbSrc;
          document.getElementById("cp-ev-lb-caption").textContent = img.dataset.lbCap || "";
          document.getElementById("cp-ev-lightbox").style.display = "flex";
        })
      );
      document.getElementById("cp-rep-modal").style.display = "flex";
    } catch (err) {
      showToast(err?.message || "Report not available yet.", "error");
    }
  });
  document.getElementById("cp-ev-lb-close")?.addEventListener("click", () => (document.getElementById("cp-ev-lightbox").style.display = "none"));
  document.getElementById("cp-rm-rep-close").addEventListener("click", () => (document.getElementById("cp-rep-modal").style.display = "none"));

  await loadMetadata();
  if (sourceMode === "upload") {
    await restoreWorkspace();
  }
}

boot();
