const $ = id => document.getElementById(id);

const STATE_META = {
  no_source: { label: 'No source selected', tone: '' },
  video_selected: { label: 'Video selected', tone: '' },
  uploading: { label: 'Uploading…', tone: '' },
  authorization_required: { label: 'Authorization required', tone: 'warn' },
  validating: { label: 'Validating…', tone: '' },
  ready_for_analysis: { label: 'Ready for analysis', tone: 'ok' },
  processing: { label: 'Processing…', tone: 'ok' },
  analysis_completed: { label: 'Analysis completed', tone: 'ok' },
  connection_failed: { label: 'Connection failed', tone: 'err' },
  camera_permission_denied: { label: 'Camera permission denied', tone: 'err' },
  camera_disconnected: { label: 'Camera disconnected', tone: 'warn' },
  model_error: { label: 'Model error', tone: 'err' },
  no_data: { label: 'No data', tone: 'warn' },
  uncertain_teaching_role: { label: 'Uncertain teaching role', tone: 'warn' },
};

const appState = {
  sourceKind: 'upload',
  uiState: 'no_source',
  recordingId: null,
  recordingRow: null,
  occurrenceId: null,
  sessionId: null,
  sessionData: null,
  annotatedUrl: null,
  annotatedActive: false,
  pollTimer: null,
  mediaStream: null,
  localBlobUrl: null,
  modelHealthy: true,
  detCache: new Map(),
  camTimer: null,
  camInFlight: false,
  camAbort: null,
  camSeq: 0,
  camStartedAt: 0,
  camMirrored: false,
  camOffscreen: null,
  lastWebcamDets: [],
};

function setUIState(key, detail) {
  appState.uiState = key;
  const meta = STATE_META[key] || { label: key, tone: '' };
  $('state-label').textContent = meta.label;
  $('view-status').textContent = meta.label;
  const box = $('state-box');
  const dot = $('state-dot');
  box.className = `status-box ${meta.tone}`.trim();
  dot.className = `dot ${meta.tone}`.trim();
  if (detail) $('status-message').textContent = detail;
}

function stopWebcamInference(keepPreview = true) {
  if (appState.camTimer) {
    clearInterval(appState.camTimer);
    appState.camTimer = null;
  }
  if (appState.camAbort) {
    appState.camAbort.abort();
    appState.camAbort = null;
  }
  appState.camInFlight = false;
  appState.lastWebcamDets = [];
  const c = $('studio-overlay');
  c.getContext('2d').clearRect(0, 0, c.width, c.height);
  fetch('/api/webcam/stop', { method: 'POST' }).catch(() => {});
  if (!keepPreview && appState.mediaStream) {
    appState.mediaStream.getTracks().forEach(t => t.stop());
    appState.mediaStream = null;
  }
}

function clearMedia() {
  stopWebcamInference(false);
  if (appState.pollTimer) {
    clearInterval(appState.pollTimer);
    appState.pollTimer = null;
  }
  const v = $('studio-video');
  v.style.transform = '';
  v.pause();
  v.srcObject = null;
  v.removeAttribute('src');
  v.load();
  v.hidden = true;
  if (appState.localBlobUrl) {
    URL.revokeObjectURL(appState.localBlobUrl);
    appState.localBlobUrl = null;
  }
  const c = $('studio-overlay');
  c.getContext('2d').clearRect(0, 0, c.width, c.height);
  $('studio-empty').hidden = false;
  $('toggle-annotated-btn').hidden = true;
  $('download-annotated-link').hidden = true;
  $('export-annotated-btn').disabled = true;
  $('mirror-cam-btn').hidden = true;
  $('monitor-stop').hidden = true;
  $('monitor-stop').disabled = true;
  $('monitor-start').disabled = true;
  $('validate-btn').hidden = true;
  appState.annotatedUrl = null;
  appState.annotatedActive = false;
  appState.camMirrored = false;
  appState.sessionId = null;
  appState.sessionData = null;
  appState.detCache.clear();
  $('metric-role').textContent = '—';
  $('metric-people').textContent = '—';
  $('metric-progress').textContent = '—';
  $('metric-time').textContent = '—';
}

function configureSource(kind) {
  clearMedia();
  appState.sourceKind = kind;
  appState.recordingId = null;
  appState.recordingRow = null;
  $('video-file').value = '';
  $('existing-recording').value = '';
  $('clear-btn').disabled = true;
  $('file-label').textContent = 'No source selected';

  document.querySelectorAll('.source').forEach(btn => {
    const active = btn.dataset.source === kind;
    btn.classList.toggle('selected', active);
    btn.setAttribute('aria-checked', String(active));
  });

  const cfg = {
    upload: ['ic-film', 'ic-upload', 'Drop your classroom video here', 'Choose an MP4, MOV, AVI or MKV recording to upload and inspect.', 'Choose video'],
    feed: ['ic-feed', 'ic-feed', 'Connect a live feed', 'Live RTSP stream analysis is not yet active in Phase 1. Enter an address to check format.', 'Check feed connection'],
    cam: ['ic-cam', 'ic-cam', 'Use your webcam', 'Preview your device camera locally and run Hybrid G detection (5 FPS · MPS).', 'Enable webcam'],
  }[kind];

  $('source-icon').setAttribute('href', `#${cfg[0]}`);
  $('choose-icon').setAttribute('href', `#${cfg[1]}`);
  $('prompt-title').textContent = cfg[2];
  $('prompt-desc').textContent = cfg[3];
  $('choose-label').textContent = cfg[4];
  $('feed-controls').hidden = kind !== 'feed';
  $('cam-controls').hidden = kind !== 'cam';
  $('upload-extras').hidden = kind !== 'upload';
  if (kind === 'cam') populateCameraDevices();
  setUIState('no_source', 'Local-first processing · No facial recognition or named identity inference.');
}

async function populateCameraDevices() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
  try {
    const devs = await navigator.mediaDevices.enumerateDevices();
    const cams = devs.filter(d => d.kind === 'videoinput');
    const sel = $('webcam-device');
    const prev = sel.value;
    sel.innerHTML = '';
    if (!cams.length) {
      sel.innerHTML = '<option value="">Default camera</option>';
      return;
    }
    cams.forEach((d, idx) => {
      const opt = document.createElement('option');
      opt.value = d.deviceId;
      opt.textContent = d.label || `Camera ${idx + 1}`;
      sel.append(opt);
    });
    if (prev && [...sel.options].some(o => o.value === prev)) sel.value = prev;
  } catch (_) {}
}

async function refreshHealth() {
  try {
    const res = await fetch('/api/health');
    const h = await res.json();
    const ok = h.status === 'ok' || h.status === 'ready';
    appState.modelHealthy = ok;
    $('engine-dot').className = `dot ${ok ? 'ok' : 'err'}`;
    $('engine-status').textContent = ok
      ? `Engine ready (${h.requested_device || 'mps'})`
      : `Model unavailable (${h.status})`;
    if (!ok) setUIState('model_error', h.detail || 'Selected teacher model unavailable.');
  } catch (_) {
    appState.modelHealthy = false;
    $('engine-dot').className = 'dot err';
    $('engine-status').textContent = 'Backend unreachable';
    setUIState('connection_failed', 'Could not reach the ClassPulse backend.');
  }
}

async function refreshRecordingsAndTimetable() {
  try {
    const [recRes, ttRes] = await Promise.all([fetch('/api/recordings'), fetch('/api/timetable')]);
    const recJson = await recRes.json();
    const ttJson = await ttRes.json();

    const sel = $('existing-recording');
    const prev = sel.value;
    sel.innerHTML = '<option value="">Or select existing recording…</option>';
    for (const r of (recJson.recordings || [])) {
      const opt = document.createElement('option');
      opt.value = r.id;
      const scope = r.can_analyze ? 'authorized' : (r.authorization_status || 'pending');
      opt.textContent = `${r.filename || r.id.slice(0, 8)} (${scope})`;
      sel.append(opt);
    }
    if (prev) sel.value = prev;

    const occSel = $('studio-occurrence');
    const prevOcc = occSel.value;
    occSel.innerHTML = '<option value="">Select scheduled lecture…</option>';
    const rows = Array.isArray(ttJson) ? ttJson : (ttJson.entries || []);
    for (const row of rows) {
      if (row.monitoring_mode === 'recorded_neural' || row.source) {
        const opt = document.createElement('option');
        opt.value = row.lecture_id;
        opt.textContent = `${row.date || ''} ${row.start || ''} · ${row.room || row.lecture_id}`.trim();
        occSel.append(opt);
      }
    }
    occSel.hidden = occSel.options.length <= 1;
    if (prevOcc) occSel.value = prevOcc;
    return recJson.recordings || [];
  } catch (_) {
    return [];
  }
}

function applyRecordingRow(row) {
  appState.recordingId = row.id;
  appState.recordingRow = row;
  $('file-label').textContent = `${row.filename || row.id} · ${row.authorization_status || 'pending'}`;
  $('clear-btn').disabled = false;

  if (!appState.modelHealthy) {
    setUIState('model_error', 'Model checkpoint unavailable.');
    return;
  }

  if (row.authorization_status === 'institutional_pending' || (!row.can_validate && !row.can_analyze)) {
    $('validate-btn').hidden = true;
    $('monitor-start').disabled = true;
    setUIState('authorization_required', row.access_message || 'Institutional permission review is pending.');
    return;
  }

  const v = $('studio-video');
  if (row.can_play) {
    v.onloadedmetadata = () => {
      if (v.videoWidth && v.videoHeight) {
        $('studio-stage').style.aspectRatio = `${v.videoWidth} / ${v.videoHeight}`;
      }
    };
    v.src = `/api/recordings/${encodeURIComponent(row.id)}/media`;
    v.hidden = false;
    $('studio-empty').hidden = true;
  }

  const isValidated = row.processing_status === 'validated' || Boolean(row.first_frame_decoded);
  if (!isValidated) {
    $('validate-btn').hidden = false;
    $('monitor-start').disabled = true;
    setUIState('video_selected', 'Validate the authorized recording before running analysis.');
  } else {
    $('validate-btn').hidden = true;
    $('monitor-start').disabled = !row.can_analyze;
    setUIState('ready_for_analysis', 'Recording validated and ready for Hybrid G analysis.');
  }
}

function uploadFile(file) {
  if (!file) return;
  if (!file.type.startsWith('video/') && !/\.(mp4|mov|avi|mkv|webm)$/i.test(file.name)) {
    setUIState('no_data', 'Choose a supported video file (MP4, MOV, AVI, MKV).');
    return;
  }
  clearMedia();
  $('clear-btn').disabled = false;
  $('file-label').textContent = file.name;
  $('upload-progress-track').hidden = false;
  $('upload-progress-fill').style.width = '5%';
  setUIState('uploading', `Uploading ${file.name}…`);

  const form = new FormData();
  form.append('file', file);
  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/recordings/upload');
  xhr.upload.onprogress = e => {
    if (e.lengthComputable) {
      const pct = Math.min(100, Math.round((e.loaded / e.total) * 100));
      $('upload-progress-fill').style.width = `${pct}%`;
    }
  };
  xhr.onload = async () => {
    $('upload-progress-track').hidden = true;
    $('upload-progress-fill').style.width = '0%';
    if (xhr.status < 200 || xhr.status >= 300) {
      let msg = `Upload failed (${xhr.status})`;
      try { msg = JSON.parse(xhr.responseText).detail || msg; } catch (_) {}
      setUIState('connection_failed', msg);
      return;
    }
    const payload = JSON.parse(xhr.responseText);
    const list = await refreshRecordingsAndTimetable();
    const match = list.find(r => r.id === payload.id) || payload;
    applyRecordingRow(match);
  };
  xhr.onerror = () => {
    $('upload-progress-track').hidden = true;
    setUIState('connection_failed', 'Network error while uploading video.');
  };
  xhr.send(form);
}

async function validateCurrent() {
  if (!appState.recordingId) return;
  setUIState('validating', 'Inspecting video headers and first-frame decode…');
  $('validate-btn').disabled = true;
  try {
    const res = await fetch(`/api/recordings/${encodeURIComponent(appState.recordingId)}/validate`, { method: 'POST' });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Validation failed (${res.status})`);
    await refreshRecordingsAndTimetable();
    applyRecordingRow(data);
  } catch (err) {
    setUIState('no_data', err.message);
  } finally {
    $('validate-btn').disabled = false;
  }
}

function drawDetections(dets, fw, fh, mirrored = false) {
  const c = $('studio-overlay');
  if (c.width !== fw || c.height !== fh) {
    c.width = fw;
    c.height = fh;
  }
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  for (const d of (dets || [])) {
    let [x1, y1, x2, y2] = d.box_xyxy || [];
    if (x1 == null) continue;
    if (mirrored) {
      const nx1 = fw - x2;
      const nx2 = fw - x1;
      x1 = nx1;
      x2 = nx2;
    }
    const stroke = d.role_confirmed
      ? '#69d7a1'
      : (d.kind === 'other_person' ? '#78a9e8' : '#e5bc65');
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 2.5;
    ctx.strokeRect(x1, y1, Math.max(2, x2 - x1), Math.max(2, y2 - y1));
    const pct = d.confidence_percent != null ? `${Number(d.confidence_percent).toFixed(1)}%` : '';
    const tag = d.role_confirmed ? 'Role' : (d.kind === 'other_person' ? 'Person' : 'Candidate');
    const label = `${d.track_id ? `${d.track_id} · ` : ''}${tag} ${pct}`.trim();
    ctx.font = '600 12px -apple-system, BlinkMacSystemFont, sans-serif';
    const tw = ctx.measureText(label).width + 10;
    const ty = Math.max(20, y1);
    ctx.fillStyle = stroke;
    ctx.fillRect(x1, ty - 18, tw, 18);
    ctx.fillStyle = '#101113';
    ctx.fillText(label, x1 + 5, ty - 5);
  }
}

async function syncOverlayToVideoTime() {
  const v = $('studio-video');
  if (!appState.sessionId || v.hidden || appState.annotatedActive) return;
  const t = Number.isFinite(v.currentTime) ? v.currentTime : 0;
  $('metric-time').textContent = `${t.toFixed(2)}s`;
  const fw = v.videoWidth || appState.sessionData?.frame?.frame_width || 640;
  const fh = v.videoHeight || appState.sessionData?.frame?.frame_height || 360;
  $('studio-stage').style.aspectRatio = `${fw} / ${fh}`;

  try {
    const res = await fetch(`/api/monitor/${encodeURIComponent(appState.sessionId)}/detections?t=${t.toFixed(3)}&tolerance=0.75`);
    if (!res.ok) return;
    const payload = await res.json();
    const f = payload.frame;
    const rw = v.videoWidth || f?.frame_width || fw;
    const rh = v.videoHeight || f?.frame_height || fh;
    $('studio-stage').style.aspectRatio = `${rw} / ${rh}`;
    if (!f || f.camera_health === 'no_data') {
      drawDetections([], rw, rh);
      $('metric-role').textContent = 'No data';
      return;
    }
    const dets = Array.isArray(f.detections) ? f.detections : [];
    drawDetections(dets, rw, rh);
    $('metric-people').textContent = String(dets.length);
    const confirmed = dets.find(d => d.role_confirmed);
    $('metric-role').textContent = confirmed
      ? `${confirmed.track_id || 'Role'} (Confirmed)`
      : (dets.length ? 'Candidate' : 'None');
  } catch (_) {}
}

function updateMetricsFromSession(s) {
  appState.sessionData = s;
  const perf = s.performance || {};
  const frame = s.frame || {};
  const roleStatus = (s.role_decision && s.role_decision.status) || '';
  const cov = perf.observation_coverage != null ? `${Math.round(perf.observation_coverage * 100)}%` : '—';
  $('metric-progress').textContent = s.lifecycle === 'COMPLETED'
    ? `${perf.frames_processed ?? 0} frames (${cov})`
    : `${perf.frames_processed ?? 0} frames`;
  $('metric-people').textContent = String((frame.detections || []).length);

  if (frame.camera_health === 'no_data') {
    $('metric-role').textContent = 'No data';
  } else if (roleStatus === 'teacher_selected') {
    $('metric-role').textContent = s.role_decision.track_id || 'Confirmed';
  } else if (/uncertain|competing|accumulating/i.test(roleStatus)) {
    $('metric-role').textContent = 'Uncertain';
  } else {
    $('metric-role').textContent = frame.raw_teacher_present || '—';
  }

  if (s.lifecycle === 'RUNNING') {
    setUIState('processing', `Analyzing with Hybrid G (${perf.actual_device || 'mps'})…`);
  } else if (s.lifecycle === 'COMPLETED') {
    $('monitor-stop').hidden = true;
    $('monitor-stop').disabled = true;
    $('monitor-start').disabled = false;
    $('export-annotated-btn').disabled = false;
    if (/uncertain|competing/i.test(roleStatus)) {
      setUIState('uncertain_teaching_role', 'Completed with uncertain teaching-role intervals.');
    } else if (frame.camera_health === 'no_data' && (perf.frames_processed || 0) === 0) {
      setUIState('no_data', 'No usable video frames decoded.');
    } else {
      setUIState('analysis_completed', `Completed ${perf.frames_processed || 0} frames on ${perf.actual_device || 'mps'}.`);
    }
  } else if (s.lifecycle === 'FAILED') {
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    setUIState('model_error', s.error || 'Analysis failed.');
  }
}

async function captureAndSendWebcamFrame() {
  if (!appState.camTimer || appState.camInFlight || appState.sourceKind !== 'cam') return;
  const v = $('studio-video');
  if (!v.videoWidth || !v.videoHeight || v.paused || v.ended) return;

  const scale = Math.min(1.0, 640 / Math.max(v.videoWidth, v.videoHeight));
  const tw = Math.max(64, Math.round(v.videoWidth * scale));
  const th = Math.max(64, Math.round(v.videoHeight * scale));
  if (!appState.camOffscreen) appState.camOffscreen = document.createElement('canvas');
  const off = appState.camOffscreen;
  if (off.width !== tw || off.height !== th) {
    off.width = tw;
    off.height = th;
  }
  off.getContext('2d').drawImage(v, 0, 0, tw, th);

  appState.camInFlight = true;
  const ctrl = new AbortController();
  appState.camAbort = ctrl;
  try {
    const blob = await new Promise(resolve => off.toBlob(resolve, 'image/jpeg', 0.82));
    if (!blob || !appState.camTimer) return;
    const seq = ++appState.camSeq;
    const clientTs = (performance.now() - appState.camStartedAt) / 1000.0;
    const fd = new FormData();
    fd.append('file', blob, 'frame.jpg');
    fd.append('client_ts', clientTs.toFixed(3));
    fd.append('seq', String(seq));
    const res = await fetch('/api/webcam/frame', { method: 'POST', body: fd, signal: ctrl.signal });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Webcam inference error (${res.status})`);
    }
    const data = await res.json();
    if (!appState.camTimer || data.dropped) return;

    const st = data.status || {};
    appState.lastWebcamDets = data.detections || [];
    $('studio-stage').style.aspectRatio = `${data.frame_width} / ${data.frame_height}`;
    drawDetections(appState.lastWebcamDets, data.frame_width, data.frame_height, appState.camMirrored);
    $('metric-people').textContent = String(data.person_count ?? 0);
    $('metric-role').textContent = data.candidate_count > 0
      ? `Candidate (${data.candidate_count})`
      : (data.person_count > 0 ? 'Person only' : 'None');
    $('metric-progress').textContent = `${st.frames_analyzed ?? 0} frames (${st.effective_fps ?? 0} FPS)`;
    $('metric-time').textContent = `${clientTs.toFixed(1)}s`;
    if (data.candidate_count > 0) {
      setUIState('uncertain_teaching_role', `Hybrid G (${st.actual_device_teacher || 'mps'} · ${st.last_latency_ms} ms): candidate detected; unverified webcam.`);
    } else {
      setUIState('processing', `Hybrid G (${st.actual_device_teacher || 'mps'} · ${st.last_latency_ms} ms)`);
    }
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    stopWebcamInference(true);
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = !appState.mediaStream;
    setUIState('model_error', err.message || 'Webcam inference failed.');
  } finally {
    appState.camInFlight = false;
  }
}

async function startWebcamAnalysis() {
  if (!appState.mediaStream) return;
  $('monitor-start').disabled = true;
  $('monitor-stop').hidden = false;
  $('monitor-stop').disabled = false;
  setUIState('processing', 'Starting Hybrid G webcam worker (640px · 5 FPS · MPS)…');
  try {
    const camSel = $('webcam-device');
    const camLabel = camSel.options[camSel.selectedIndex]?.textContent || 'Default camera';
    const res = await fetch('/api/webcam/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device: 'mps', camera_label: camLabel }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Webcam start failed (${res.status})`);
    appState.camSeq = 0;
    appState.camStartedAt = performance.now();
    appState.camTimer = setInterval(captureAndSendWebcamFrame, 200);
    captureAndSendWebcamFrame();
  } catch (err) {
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    setUIState('model_error', err.message);
  }
}

async function startAnalysis() {
  if (appState.sourceKind === 'cam') {
    return startWebcamAnalysis();
  }
  if (!appState.recordingId) return;
  let occId = $('studio-occurrence').value;
  if (!occId) {
    setUIState('authorization_required', 'Select a scheduled lecture occurrence (or create one in Advanced console).');
    return;
  }
  $('monitor-start').disabled = true;
  $('monitor-stop').hidden = false;
  $('monitor-stop').disabled = false;
  setUIState('processing', 'Starting Hybrid G (640px · 5 FPS · MPS)…');

  try {
    const res = await fetch('/api/monitor', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        recording_id: appState.recordingId,
        occurrence_id: occId,
        device: 'mps',
        profile: 'hybrid_g',
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Start failed (${res.status})`);
    appState.sessionId = data.session_id;
    appState.pollTimer = setInterval(async () => {
      try {
        const sRes = await fetch('/api/monitor');
        const s = await sRes.json();
        updateMetricsFromSession(s);
        if (s.lifecycle !== 'RUNNING') {
          clearInterval(appState.pollTimer);
          appState.pollTimer = null;
          syncOverlayToVideoTime();
        }
      } catch (_) {}
    }, 600);
  } catch (err) {
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    setUIState('model_error', err.message);
  }
}

async function stopAnalysis() {
  if (appState.sourceKind === 'cam') {
    stopWebcamInference(true);
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = !appState.mediaStream;
    setUIState('ready_for_analysis', 'Webcam detection stopped. Camera preview remains active.');
    return;
  }
  try {
    await fetch('/api/monitor/stop', { method: 'POST' });
    if (appState.pollTimer) {
      clearInterval(appState.pollTimer);
      appState.pollTimer = null;
    }
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    setUIState('ready_for_analysis', 'Analysis stopped.');
  } catch (_) {}
}

async function exportAnnotatedMp4() {
  if (!appState.sessionId) return;
  $('export-annotated-btn').disabled = true;
  setUIState('processing', 'Rendering H.264 annotated MP4…');
  try {
    const res = await fetch(`/api/monitor/${encodeURIComponent(appState.sessionId)}/export-annotated-mp4`, { method: 'POST' });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Export failed (${res.status})`);
    appState.annotatedUrl = data.url;
    const dl = $('download-annotated-link');
    dl.href = data.url;
    dl.hidden = false;
    $('toggle-annotated-btn').hidden = false;
    setUIState('analysis_completed', `Annotated MP4 ready (${data.frames_written} frames).`);
  } catch (err) {
    setUIState('model_error', err.message);
  } finally {
    $('export-annotated-btn').disabled = false;
  }
}

function toggleAnnotatedPlayback() {
  if (!appState.annotatedUrl || !appState.recordingId) return;
  const v = $('studio-video');
  const t = Number.isFinite(v.currentTime) ? v.currentTime : 0;
  appState.annotatedActive = !appState.annotatedActive;
  $('toggle-annotated-btn').textContent = appState.annotatedActive ? 'Show original video' : 'Show annotated video';
  if (appState.annotatedActive) {
    const c = $('studio-overlay');
    c.getContext('2d').clearRect(0, 0, c.width, c.height);
    v.src = appState.annotatedUrl;
  } else {
    v.src = `/api/recordings/${encodeURIComponent(appState.recordingId)}/media`;
  }
  v.onloadedmetadata = () => { try { v.currentTime = t; } catch (_) {} };
}

document.querySelectorAll('.source').forEach(btn => {
  btn.addEventListener('click', () => configureSource(btn.dataset.source));
});

$('choose-btn').addEventListener('click', async () => {
  if (appState.sourceKind === 'upload') {
    $('video-file').click();
    return;
  }
  if (appState.sourceKind === 'feed') {
    const url = $('stream-url').value.trim();
    if (!url || !/^(rtsp|rtsps|https?):\/\//i.test(url)) {
      setUIState('connection_failed', 'Enter a valid RTSP or HTTP(S) camera URL.');
      return;
    }
    setUIState('connection_failed', 'Live IP feed inference is not enabled in Phase 1; use Upload video for neural analysis.');
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setUIState('camera_disconnected', 'Webcam access requires localhost/HTTPS and a supported browser.');
    return;
  }
  try {
    stopWebcamInference(false);
    const devId = $('webcam-device').value;
    const constraints = { video: devId ? { deviceId: { exact: devId } } : true, audio: false };
    const stream = await navigator.mediaDevices.getUserMedia(constraints);
    if (appState.sourceKind !== 'cam') {
      stream.getTracks().forEach(t => t.stop());
      return;
    }
    appState.mediaStream = stream;
    populateCameraDevices();
    stream.getVideoTracks().forEach(track => {
      track.onended = () => {
        stopWebcamInference(false);
        $('monitor-stop').hidden = true;
        $('monitor-start').disabled = true;
        setUIState('camera_disconnected', 'Webcam stream disconnected.');
      };
    });
    const v = $('studio-video');
    v.onloadedmetadata = () => {
      if (v.videoWidth && v.videoHeight) {
        $('studio-stage').style.aspectRatio = `${v.videoWidth} / ${v.videoHeight}`;
        $('monitor-start').disabled = false;
      }
    };
    v.srcObject = stream;
    v.controls = false;
    v.hidden = false;
    $('studio-empty').hidden = true;
    $('clear-btn').disabled = false;
    $('mirror-cam-btn').hidden = false;
    $('file-label').textContent = $('webcam-device').options[$('webcam-device').selectedIndex]?.textContent || 'Device camera';
    await v.play();
    $('monitor-start').disabled = false;
    setUIState('ready_for_analysis', 'Webcam preview active. Click Start analysis to run Hybrid G (5 FPS · MPS).');
  } catch (err) {
    const denied = err && (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError');
    setUIState(denied ? 'camera_permission_denied' : 'camera_disconnected', `Camera error: ${err.message || err.name}`);
  }
});

$('mirror-cam-btn').addEventListener('click', () => {
  appState.camMirrored = !appState.camMirrored;
  $('studio-video').style.transform = appState.camMirrored ? 'scaleX(-1)' : '';
  const c = $('studio-overlay');
  if (appState.lastWebcamDets.length) {
    drawDetections(appState.lastWebcamDets, c.width, c.height, appState.camMirrored);
  }
});

$('webcam-device').addEventListener('change', () => {
  if (appState.sourceKind === 'cam' && appState.mediaStream) {
    $('choose-btn').click();
  }
});

function resyncCanvasLayout() {
  const v = $('studio-video');
  if (!v.hidden && v.videoWidth && v.videoHeight) {
    $('studio-stage').style.aspectRatio = `${v.videoWidth} / ${v.videoHeight}`;
  }
  if (appState.sourceKind === 'cam' && appState.lastWebcamDets.length) {
    const c = $('studio-overlay');
    drawDetections(appState.lastWebcamDets, c.width, c.height, appState.camMirrored);
  }
}

window.addEventListener('resize', resyncCanvasLayout);
document.addEventListener('fullscreenchange', resyncCanvasLayout);

$('video-file').addEventListener('change', () => uploadFile($('video-file').files[0]));
$('existing-recording').addEventListener('change', async () => {
  const id = $('existing-recording').value;
  if (!id) return;
  const list = await refreshRecordingsAndTimetable();
  const row = list.find(r => r.id === id);
  if (row) applyRecordingRow(row);
});

const dropZone = $('drop-zone');
dropZone.addEventListener('dragover', e => {
  if (appState.sourceKind === 'upload') {
    e.preventDefault();
    dropZone.classList.add('drag');
  }
});
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag'));
dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('drag');
  if (appState.sourceKind === 'upload') uploadFile(e.dataTransfer.files[0]);
});

$('validate-btn').addEventListener('click', validateCurrent);
$('clear-btn').addEventListener('click', () => configureSource(appState.sourceKind));
$('monitor-start').addEventListener('click', startAnalysis);
$('monitor-stop').addEventListener('click', stopAnalysis);
$('export-annotated-btn').addEventListener('click', exportAnnotatedMp4);
$('toggle-annotated-btn').addEventListener('click', toggleAnnotatedPlayback);
$('studio-video').addEventListener('timeupdate', syncOverlayToVideoTime);
$('studio-video').addEventListener('seeked', syncOverlayToVideoTime);

$('about-btn').addEventListener('click', () => $('about-dialog').showModal());
$('close-about-btn').addEventListener('click', () => $('about-dialog').close());
window.addEventListener('pagehide', clearMedia);

configureSource('upload');
refreshHealth();
refreshRecordingsAndTimetable();
