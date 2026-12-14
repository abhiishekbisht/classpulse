const $ = id => document.getElementById(id);

const STATE_META = {
  no_source: { label: 'No source selected', tone: '' },
  video_selected: { label: 'Video selected', tone: '' },
  uploading: { label: 'Uploading…', tone: '' },
  authorization_required: { label: 'Restricted recording', tone: 'warn' },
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
  stream: null,
  previewShown: false,
  lastPreviewIndex: -1,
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
  camSessionId: null,
  camStopping: null,
  lastWebcamDets: [],
  feedConnected: false,
  feedUrl: '',
  feedSanitizedUrl: '',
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
  const stateDetail = $('state-detail');
  stateDetail.hidden = key !== 'authorization_required';
  stateDetail.textContent = key === 'authorization_required' ? (detail || '') : '';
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
  if (appState.camSessionId) {
    const id = appState.camSessionId;
    appState.camSessionId = null;
    appState.camStopping = fetch(`/api/webcam/${encodeURIComponent(id)}/stop`, {method:'POST'})
      .then(async r => { if (!r.ok) throw new Error((await r.json()).detail || 'Webcam stop failed'); return r.json(); });
  }
  const c = $('studio-overlay');
  c.getContext('2d').clearRect(0, 0, c.width, c.height);
  if (!keepPreview && appState.mediaStream) {
    appState.mediaStream.getTracks().forEach(t => t.stop());
    appState.mediaStream = null;
  }
}

function stopLiveFeedBackend() {
  if (!appState.feedConnected && !(appState.sourceKind === 'feed' && appState.sessionId)) return;
  appState.feedConnected = false;
  appState.feedUrl = '';
  appState.feedSanitizedUrl = '';
  fetch('/api/live-feed/disconnect', { method: 'POST' }).catch(() => {});
}

function clearMedia() {
  if (appState.stream) appState.stream.close();
  appState.stream = null;
  appState.previewShown = false;
  appState.lastPreviewIndex = -1;
  $('progressive-preview').hidden = true;
  $('view-report-btn').disabled = true;
  stopWebcamInference(false);
  stopLiveFeedBackend();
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
  $('analysis-mode').disabled = false;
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

async function configureSource(kind) {
  stopWebcamInference(false);
  if (appState.camStopping) { try { await appState.camStopping; } catch (_) {} appState.camStopping = null; }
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
    feed: ['ic-feed', 'ic-feed', 'Connect live feed', 'Enter an RTSP stream address to connect local Hybrid G detection.', 'Connect stream'],
    cam: ['ic-cam', 'ic-cam', 'Webcam preview', 'Preview your camera, then start local Hybrid G detection.', 'Preview webcam'],
  }[kind];
  $('clear-btn').textContent = kind === 'feed' ? 'Disconnect' : 'Clear';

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

async function refreshRecordings() {
  try {
    const response = await fetch('/api/recordings');
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load recordings');
    const select = $('existing-recording');
    const previous = select.value;
    select.innerHTML = '<option value="">Or select existing recording…</option>';
    for (const row of (data.recordings || [])) {
      const option = document.createElement('option');
      option.value = row.id;
      const scope = row.can_analyze ? 'validated' : (row.authorization_status || 'restricted');
      option.textContent = `${row.filename || row.id.slice(0, 8)} (${scope})`;
      select.append(option);
    }
    if (previous) select.value = previous;
    return data.recordings || [];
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

  if (['institutional_pending', 'pending'].includes(row.authorization_status) || (!row.can_validate && !row.can_analyze)) {
    $('validate-btn').hidden = true;
    $('monitor-start').disabled = true;
    setUIState('authorization_required', row.authorization_detail || 'This recording is restricted. Choose permitted local test footage.');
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
    setUIState('video_selected', 'Automatic video validation is required before analysis.');
  } else {
    $('validate-btn').hidden = true;
    $('monitor-start').disabled = !row.can_analyze;
    setUIState('ready_for_analysis', 'Recording validated and ready for Hybrid G analysis.');
  }
}

function uploadFile(file) {
  if (!file) return;
  if (!file.type.startsWith('video/') && !/\.(mp4|mov|avi|mkv)$/i.test(file.name)) {
    setUIState('no_data', 'Choose a supported video file (MP4, MOV, AVI, MKV).');
    return;
  }
  if (!window.confirm('Confirm that you have permission to use this video as local test footage. Previously restricted institutional footage remains unavailable.')) {
    setUIState('no_source', 'Upload cancelled.');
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
  form.append('permitted_local_test', 'true');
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
      if (xhr.status === 403) msg += ' Choose a different permitted test video. This file needs separate permission review before it can be analyzed.';
      setUIState(xhr.status === 403 ? 'authorization_required' : 'connection_failed', msg);
      return;
    }
    const payload = JSON.parse(xhr.responseText);
    const list = await refreshRecordings();
    const match = list.find(r => r.id === (payload.recording || {}).id) || payload.recording;
    applyRecordingRow(match);
    await validateCurrent();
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
    await refreshRecordings();
    applyRecordingRow(data);
  } catch (err) {
    setUIState('no_data', err.message);
  } finally {
    $('validate-btn').disabled = false;
  }
}

function drawDetections(dets, fw, fh, mirrored = false, preserveFrame = false) {
  const c = $('studio-overlay');
  if (c.width !== fw || c.height !== fh) {
    c.width = fw;
    c.height = fh;
  }
  const ctx = c.getContext('2d');
  if (!preserveFrame) ctx.clearRect(0, 0, c.width, c.height);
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
  if (appState.sourceKind === 'cam') return;
  // The original player never receives nearest-time boxes. Progressive JPEGs and
  // the completed MP4 contain annotations rendered against their own frame.
  drawDetections([], 640, 360);
  if (!$('studio-video').hidden && Number.isFinite($('studio-video').currentTime)) {
    $('metric-time').textContent = `${$('studio-video').currentTime.toFixed(2)}s`;
  }
}

function updateMetricsFromSession(s) {
  appState.sessionData = s;
  const perf = s.performance || {};
  const frame = s.frame || {};
  const roleStatus = (s.role_decision && s.role_decision.status) || '';
  const duration = Number(s.duration_seconds ?? s.duration ?? 0);
  const elapsed = Number(s.elapsed_seconds ?? s.elapsed ?? 0);
  const progress = duration > 0 ? Math.min(100, Math.round((elapsed / duration) * 100)) : null;
  $('metric-progress').textContent = `${perf.frames_processed ?? 0} frames${progress == null ? '' : ` (${progress}%)`}`;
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
    $('analysis-mode').disabled = false;
    $('monitor-stop').hidden = true;
    $('monitor-stop').disabled = true;
    $('monitor-start').disabled = false;
    $('export-annotated-btn').disabled = false;
    $('view-report-btn').disabled = false;
    refreshSessions();
    if (/uncertain|competing/i.test(roleStatus)) {
      setUIState('uncertain_teaching_role', 'Completed with uncertain teaching-role intervals.');
    } else if (frame.camera_health === 'no_data' && (perf.frames_processed || 0) === 0) {
      setUIState('no_data', 'No usable video frames decoded.');
    } else {
      setUIState('analysis_completed', `Completed ${perf.frames_processed || 0} frames on ${perf.actual_device || 'mps'}.`);
    }
  } else if (s.lifecycle === 'CANCELLED') {
    $('analysis-mode').disabled = false;
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    setUIState('no_data', 'Analysis stopped. Partial results are retained.');
  } else if (s.lifecycle === 'FAILED') {
    $('analysis-mode').disabled = false;
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    setUIState('model_error', s.error || 'Analysis failed.');
  }
}

async function startWebcamAnalysis() {
  $('monitor-start').disabled = true;
  if (appState.camStopping) { try { await appState.camStopping; } catch (_) {} appState.camStopping = null; }
  if (!appState.mediaStream || !$('studio-video').videoWidth) return;
  try {
    const response = await fetch('/api/webcam/start', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({camera_label:$('file-label').textContent})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Webcam detection could not start');
    appState.camSessionId = data.session_id;
    appState.sessionId = data.session_id;
    appState.camStartedAt = performance.now();
    appState.camSeq = 0;
    $('monitor-stop').hidden = false;
    $('monitor-stop').disabled = false;
    $('view-report-btn').disabled = true;
    setUIState('processing', 'Live Hybrid G webcam detection · 640px · 5 FPS');
    appState.camTimer = setInterval(captureWebcamFrame, 200);
    captureWebcamFrame();
  } catch (error) { $('monitor-start').disabled = false; setUIState('model_error', error.message); }
}

async function captureWebcamFrame() {
  if (!appState.camSessionId || appState.camInFlight) return;
  const video = $('studio-video');
  if (!appState.mediaStream?.active || !video.videoWidth) { await stopAnalysis(); setUIState('camera_disconnected', 'Camera disconnected.'); return; }
  appState.camInFlight = true;
  const id = appState.camSessionId, seq = appState.camSeq++;
  const ts = Math.max(0, (performance.now()-appState.camStartedAt)/1000);
  const c = appState.camOffscreen || (appState.camOffscreen = document.createElement('canvas'));
  const scale = Math.min(1, 640/Math.max(video.videoWidth,video.videoHeight));
  c.width = Math.round(video.videoWidth*scale); c.height = Math.round(video.videoHeight*scale);
  c.getContext('2d').drawImage(video,0,0,c.width,c.height);
  try {
    const blob = await new Promise(resolve => c.toBlob(resolve,'image/jpeg',.8));
    if (!blob) throw new Error('Camera frame could not be encoded');
    appState.camAbort = new AbortController();
    const response = await fetch(`/api/webcam/${encodeURIComponent(id)}/frame?seq=${seq}&client_ts=${ts}`, {
      method:'POST', headers:{'Content-Type':'image/jpeg'}, body:blob, signal:appState.camAbort.signal});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Webcam inference failed');
    if (id !== appState.camSessionId || result.dropped) return;
    const bitmap = await createImageBitmap(blob);
    const overlay = $('studio-overlay');
    overlay.width = c.width; overlay.height = c.height;
    const ctx = overlay.getContext('2d');
    ctx.save();
    if (appState.camMirrored) { ctx.translate(c.width,0); ctx.scale(-1,1); }
    ctx.drawImage(bitmap,0,0,c.width,c.height);
    ctx.restore(); bitmap.close();
    drawDetections(result.detections,c.width,c.height,appState.camMirrored,true);
    appState.lastWebcamDets = result.detections;
    $('metric-role').textContent = result.candidate_count ? `${result.candidate_count} candidate · unreviewed` : 'Unresolved';
    $('metric-people').textContent = String(result.person_count);
    $('metric-progress').textContent = `${result.status.frames_analyzed} frames · ${result.status.effective_fps} FPS`;
    $('metric-time').textContent = `${ts.toFixed(2)}s`;
  } catch (error) {
    if (error.name !== 'AbortError' && id === appState.camSessionId) { await stopAnalysis(); setUIState('model_error', error.message); }
  } finally { appState.camInFlight = false; appState.camAbort = null; }
}

async function startLiveFeedAnalysis() {
  const url = appState.feedUrl || $('stream-url').value.trim();
  if (!url) { setUIState('connection_failed', 'Enter an RTSP stream address first.'); return; }
  $('monitor-start').disabled = true;
  $('analysis-mode').disabled = true;
  $('monitor-stop').hidden = false;
  $('monitor-stop').disabled = false;
  setUIState('processing', 'Starting Hybrid G live stream detection · 640px · 5 FPS…');
  try {
    const res = await fetch('/api/live-feed/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stream_url: url, mode: $('analysis-mode').value }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Live feed start failed (${res.status})`);
    appState.feedConnected = true;
    appState.feedSanitizedUrl = data.sanitized_url || appState.feedSanitizedUrl;
    appState.sessionId = data.session_id;
    appState.previewShown = false;
    $('file-label').textContent = appState.feedSanitizedUrl || 'Live RTSP stream';
    $('view-report-btn').disabled = true;
    $('clear-btn').disabled = false;
    openProgressiveStream(data.session_id);
    appState.pollTimer = setInterval(async () => {
      try {
        const [stRes, monRes] = await Promise.all([
          fetch('/api/live-feed/status'),
          fetch(`/api/monitor/${encodeURIComponent(appState.sessionId)}`),
        ]);
        if (stRes.ok) {
          const st = await stRes.json();
          if (st.connection_state === 'reconnecting' || st.connection_state === 'no_data') {
            setUIState('no_data', `Stream interrupted (${st.reconnect_attempts} reconnects); no data.`);
          } else if (st.active && st.connection_state === 'connected') {
            setUIState('processing', `Live Hybrid G stream (${appState.feedSanitizedUrl}) · connected`);
          }
        }
        if (monRes.ok) {
          const snap = await monRes.json();
          appState.sessionData = snap;
          if (snap.lifecycle !== 'RUNNING') {
            clearInterval(appState.pollTimer);
            appState.pollTimer = null;
          }
        }
      } catch (_) {}
    }, 700);
  } catch (err) {
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = false;
    $('analysis-mode').disabled = false;
    setUIState('connection_failed', err.message);
  }
}

async function startAnalysis() {
  if (appState.sourceKind === 'cam') {
    return startWebcamAnalysis();
  }
  if (appState.sourceKind === 'feed') {
    return startLiveFeedAnalysis();
  }
  if (!appState.recordingId) return;
  $('monitor-start').disabled = true;
  $('analysis-mode').disabled = true;
  $('monitor-stop').hidden = false;
  $('monitor-stop').disabled = false;
  setUIState('processing', 'Starting Hybrid G (640px · 5 FPS · MPS)…');

  try {
    const res = await fetch('/api/monitor', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        recording_id: appState.recordingId,
        device: 'mps',
        profile: 'hybrid_g',
        mode: $('analysis-mode').value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Start failed (${res.status})`);
    appState.sessionId = data.session_id;
    appState.previewShown = false;
    appState.annotatedUrl = null;
    appState.annotatedActive = false;
    $('download-annotated-link').hidden = true;
    $('view-report-btn').disabled = true;
    openProgressiveStream(data.session_id);
    appState.pollTimer = setInterval(async () => {
      try {
        const sRes = await fetch(`/api/monitor/${encodeURIComponent(appState.sessionId)}`);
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
    try { if (appState.camStopping) await appState.camStopping; } catch (error) { setUIState('model_error', error.message); return; }
    appState.camStopping = null;
    $('monitor-stop').hidden = true;
    $('monitor-start').disabled = !appState.mediaStream;
    $('view-report-btn').disabled = !appState.sessionId;
    refreshSessions();
    setUIState('ready_for_analysis', 'Webcam detection stopped. Camera preview remains active.');
    return;
  }
  if (appState.sourceKind === 'feed' && appState.sessionId) {
    try {
      await fetch(`/api/live-feed/${encodeURIComponent(appState.sessionId)}/stop`, { method: 'POST' });
    } catch (_) {}
    if (appState.stream) { appState.stream.close(); appState.stream = null; }
    if (appState.pollTimer) { clearInterval(appState.pollTimer); appState.pollTimer = null; }
    $('analysis-mode').disabled = false;
    $('monitor-stop').hidden = true;
    $('monitor-stop').disabled = true;
    $('monitor-start').disabled = !appState.feedConnected;
    $('view-report-btn').disabled = !appState.sessionId;
    refreshSessions();
    setUIState('analysis_completed', 'Live feed analysis stopped. Report ready.');
    return;
  }
  try {
    await fetch(`/api/monitor/${encodeURIComponent(appState.sessionId)}/stop`, { method: 'POST' });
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
    $('progressive-preview').hidden = true;
    $('studio-video').hidden = false;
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
  if (appState.previewShown && !appState.annotatedUrl) {
    const image = $('progressive-preview');
    image.hidden = !image.hidden;
    $('studio-video').hidden = !image.hidden;
    $('toggle-annotated-btn').textContent = image.hidden ? 'Show live annotated preview' : 'Show original video';
    return;
  }
  if (!appState.annotatedUrl || !appState.recordingId) return;
  $('progressive-preview').hidden = true;
  $('studio-video').hidden = false;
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
    const rawUrl = $('stream-url').value.trim();
    if (!rawUrl) {
      setUIState('connection_failed', 'Enter an RTSP stream address.');
      return;
    }
    setUIState('validating', 'Connecting to live stream…');
    $('choose-btn').disabled = true;
    try {
      const res = await fetch('/api/live-feed/connect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ stream_url: rawUrl }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `Connection failed (${res.status})`);
      appState.feedConnected = true;
      appState.feedUrl = rawUrl;
      appState.feedSanitizedUrl = data.sanitized_url;
      $('file-label').textContent = data.sanitized_url;
      $('prompt-title').textContent = 'Stream connected';
      $('prompt-desc').textContent = `${data.sanitized_url} (${data.width || '?'}×${data.height || '?'})`;
      $('clear-btn').disabled = false;
      $('monitor-start').disabled = false;
      setUIState('ready_for_analysis', `Connected to ${data.sanitized_url}. Ready for Hybrid G analysis.`);
    } catch (err) {
      appState.feedConnected = false;
      setUIState('connection_failed', err.message);
    } finally {
      $('choose-btn').disabled = false;
    }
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
      track.onended = async () => {
        stopWebcamInference(false);
        try { if (appState.camStopping) await appState.camStopping; } catch (_) {}
        appState.camStopping = null;
        $('monitor-stop').hidden = true;
        $('monitor-start').disabled = true;
        $('view-report-btn').disabled = !appState.sessionId;
        refreshSessions();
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
    setUIState('ready_for_analysis', 'Camera ready. Start local Hybrid G detection.');
  } catch (err) {
    const denied = err && (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError');
    setUIState(denied ? 'camera_permission_denied' : 'camera_disconnected', `Camera error: ${err.message || err.name}`);
  }
});

$('mirror-cam-btn').addEventListener('click', () => {
  appState.camMirrored = !appState.camMirrored;
  $('studio-video').style.transform = appState.camMirrored ? 'scaleX(-1)' : '';
  const c = $('studio-overlay');
  c.getContext('2d').clearRect(0,0,c.width,c.height);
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
}

window.addEventListener('resize', resyncCanvasLayout);
document.addEventListener('fullscreenchange', resyncCanvasLayout);

$('video-file').addEventListener('change', () => uploadFile($('video-file').files[0]));
$('existing-recording').addEventListener('change', async () => {
  const id = $('existing-recording').value;
  if (!id) return;
  const list = await refreshRecordings();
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
refreshRecordings();


function openProgressiveStream(sessionId) {
  if (appState.stream) appState.stream.close();
  appState.lastPreviewIndex = -1;
  const stream = new EventSource(`/api/monitor/${encodeURIComponent(sessionId)}/stream`);
  appState.stream = stream;
  let received = 0, started = performance.now();
  stream.addEventListener('frame', event => {
    if (appState.sessionId !== sessionId) return;
    const frame = JSON.parse(event.data);
    if (frame.frame_index <= appState.lastPreviewIndex) return;
    appState.lastPreviewIndex = frame.frame_index;
    const image = $('progressive-preview');
    image.src = frame.jpeg.startsWith('data:') ? frame.jpeg : `data:image/jpeg;base64,${frame.jpeg}`;
    image.onload = () => {
      if (image.naturalWidth) $('studio-stage').style.aspectRatio = `${image.naturalWidth} / ${image.naturalHeight}`;
    };
    if (!appState.previewShown) {
      image.hidden = false;
      $('studio-video').pause();
      $('studio-video').hidden = true;
      $('studio-empty').hidden = true;
      appState.previewShown = true;
    }
    $('toggle-annotated-btn').hidden = false;
    $('toggle-annotated-btn').textContent = image.hidden ? 'Show live annotated preview' : 'Show original video';
    drawDetections([], 640, 360);
    const dets = frame.detections || [];
    $('metric-people').textContent = String(dets.length);
    $('metric-role').textContent = dets.some(d=>d.role_confirmed) ? 'Model-supported candidate' : dets.length ? 'Candidate / uncertain' : 'Unresolved';
    $('metric-time').textContent = `${Number(frame.source_timestamp || 0).toFixed(2)}s · frame ${frame.frame_index}`;
    $('metric-progress').textContent = `${frame.frames_processed} frames (${Math.round((frame.progress || 0)*100)}%)`;
    received += 1;
    const previewFPS = received / Math.max(.001, (performance.now()-started)/1000);
    $('rate-hint').textContent = `Neural sampling: 5 FPS · Processing: ${Number(frame.processing_fps || 0).toFixed(1)} FPS · Preview delivered: ${previewFPS.toFixed(1)} FPS`;
  });
  stream.addEventListener('complete', async () => {
    stream.close();
    const response = await fetch(`/api/monitor/${encodeURIComponent(sessionId)}`);
    if (response.ok) {
      const snapshot = await response.json();
      updateMetricsFromSession(snapshot);
      if (snapshot.lifecycle === 'COMPLETED' && $('analysis-mode').value === 'fast') {
        appState.annotatedUrl = `/api/monitor/${encodeURIComponent(sessionId)}/annotated-mp4`;
        $('download-annotated-link').href = appState.annotatedUrl;
        $('download-annotated-link').hidden = false;
        $('toggle-annotated-btn').hidden = false;
        $('toggle-annotated-btn').textContent = 'Play completed annotated video';
      }
    }
    refreshSessions();
  });
  stream.onerror = () => {
    if (appState.sessionId === sessionId && appState.uiState === 'processing') $('status-message').textContent = 'Preview connection interrupted; reconnecting. Analysis continues locally.';
  };
}

async function refreshSessions() {
  try {
    const response = await fetch('/api/sessions');
    if (!response.ok) return;
    const data = await response.json();
    const select = $('previous-session'), previous = select.value;
    select.replaceChildren(new Option('Select analysis…', ''));
    for (const session of data.sessions || []) {
      const id = session.id || session.session_id;
      select.add(new Option(`${id.slice(0,8)} · ${session.lifecycle_status || session.lifecycle}`, id));
    }
    select.value = previous;
  } catch (_) {}
}

function reportLabel(value) { return value.replaceAll('_',' ').replace(/\b\w/g, c=>c.toUpperCase()); }
function renderReportValue(value) {
  if (Array.isArray(value)) {
    const list = document.createElement('div'); list.className = 'report-list';
    if (!value.length) list.textContent = 'No observations in this category.';
    for (const item of value) { const entry = document.createElement('div'); entry.className = 'report-entry'; entry.append(renderReportValue(item)); list.append(entry); }
    return list;
  }
  if (value && typeof value === 'object') {
    const grid = document.createElement('dl'); grid.className = 'report-facts';
    for (const [key,field] of Object.entries(value)) {
      const term = document.createElement('dt'); term.textContent = reportLabel(key);
      const description = document.createElement('dd');
      if (field && typeof field === 'object') description.append(renderReportValue(field));
      else description.textContent = field == null ? 'Not available' : String(field);
      grid.append(term,description);
    }
    return grid;
  }
  const text = document.createElement('p'); text.textContent = value == null ? 'Not available' : String(value); return text;
}

async function showReport() {
  if (!appState.sessionId) return;
  $('report-content').textContent = 'Loading actual session results…';
  document.querySelector('.report-downloads').hidden = true;
  $('report-dialog').showModal();
  try {
    const response = await fetch(`/api/monitor/${encodeURIComponent(appState.sessionId)}/report`);
    const report = await response.json();
    if (!response.ok) throw new Error(report.detail || 'Report unavailable');
    const content = $('report-content'); content.replaceChildren();
    for (const [key,value] of Object.entries(report)) {
      if (key === 'observations') continue; // Full observations are available through CSV/JSON.
      const section = document.createElement('section');
      if (key === 'timeline') {
        const heading = document.createElement('h3'); heading.textContent = 'Observation timeline'; section.append(heading);
        const timeline = document.createElement('div'); timeline.className = 'report-timeline';
        for (const interval of value) {
          const band = document.createElement('span'); band.className = 'timeline-band '+interval.state;
          band.style.flex = String(Math.max(.001, interval.end-interval.start));
          band.title = `${Number(interval.start).toFixed(2)}–${Number(interval.end).toFixed(2)}s: ${reportLabel(interval.state)}`;
          timeline.append(band);
        }
        const caption = document.createElement('p'); caption.textContent = 'Yellow: model-supported role · Grey: uncertain · Red: no data. Source timing is separate from processing time.';
        section.append(timeline,caption); content.append(section); continue;
      }
      if (key === 'evidence') {
        const heading = document.createElement('h3'); heading.textContent = 'Timestamped evidence'; section.append(heading);
        const grid = document.createElement('div'); grid.className = 'evidence-grid';
        for (const evidence of value) {
          const figure = document.createElement('figure');
          const img = document.createElement('img'); img.loading = 'lazy'; img.alt = `Annotated evidence at ${Number(evidence.source_timestamp).toFixed(2)} seconds`;
          img.src = `/api/monitor/${encodeURIComponent(appState.sessionId)}/evidence/${encodeURIComponent(evidence.path)}`;
          const caption = document.createElement('figcaption'); caption.textContent = `${Number(evidence.source_timestamp).toFixed(2)}s · ${evidence.detections.length} detections`;
          figure.append(img,caption,renderReportValue(evidence.detections)); grid.append(figure);
        }
        if (!value.length) grid.textContent = 'No permitted evidence frames available.';
        section.append(grid); content.append(section); continue;
      }
      const title = document.createElement('h3'); title.textContent = reportLabel(key);
      let displayValue = value;
      if (key === 'detection_summary' && value.person_counts) {
        const counts = value.person_counts;
        displayValue = {...value, person_counts: {minimum: Math.min(...counts), maximum: Math.max(...counts), mean: counts.length ? (counts.reduce((a,b)=>a+b,0)/counts.length).toFixed(2) : 0}};
      }
      const body = renderReportValue(displayValue);
      section.append(title,body); content.append(section);
    }
    document.querySelector('.report-downloads').hidden = false;
    for (const format of ['pdf','csv','json']) $('report-'+format).href = `/api/monitor/${encodeURIComponent(appState.sessionId)}/report.${format}`;
  } catch (error) { $('report-content').textContent = error.message; }
}
$('view-report-btn').addEventListener('click', showReport);
$('close-report-btn').addEventListener('click', ()=>$('report-dialog').close());
$('fullscreen-btn').addEventListener('click', async ()=> {
  try { await $('studio-stage').requestFullscreen(); } catch (error) { $('status-message').textContent = `Full screen unavailable: ${error.message}`; }
});
$('previous-session').addEventListener('change', async ()=> {
  const id = $('previous-session').value; if (!id) return;
  const response = await fetch(`/api/monitor/${encodeURIComponent(id)}`);
  if (!response.ok) return;
  const snapshot = await response.json();
  clearMedia(); appState.sessionId = id;
  const recordingId = snapshot.source_id || snapshot.recording_id;
  if (recordingId) {
    const recordings = await refreshRecordings();
    const row = recordings.find(r=>r.id.replaceAll('-','')===recordingId.replaceAll('-',''));
    if (row) applyRecordingRow(row);
  }
  updateMetricsFromSession(snapshot);
  if (snapshot.source_mode === 'webcam_neural') {
    $('toggle-annotated-btn').hidden = true;
    $('download-annotated-link').hidden = true;
    $('export-annotated-btn').disabled = true;
    $('monitor-start').disabled = true;
    $('metric-role').textContent = 'Unreviewed candidates';
    $('metric-time').textContent = `${Number(snapshot.duration || 0).toFixed(2)}s`;
    if (!snapshot.frame?.detections && snapshot.lifecycle === 'COMPLETED') {
      const reportResponse = await fetch(`/api/monitor/${encodeURIComponent(id)}/report`);
      if (reportResponse.ok && appState.sessionId === id) {
        const report = await reportResponse.json();
        const last = report.observations?.at(-1);
        $('metric-people').textContent = last ? String(last.detections.length) : '—';
      }
    }
    if (snapshot.lifecycle === 'COMPLETED') setUIState('analysis_completed', 'Webcam report restored. Camera video was not recorded.');
    return;
  }
  appState.annotatedUrl = `/api/monitor/${encodeURIComponent(id)}/annotated-mp4`;
  $('toggle-annotated-btn').hidden = false;
  $('download-annotated-link').href = appState.annotatedUrl;
  $('download-annotated-link').hidden = false;
  if (snapshot.lifecycle === 'RUNNING') openProgressiveStream(id);
});
refreshSessions();
