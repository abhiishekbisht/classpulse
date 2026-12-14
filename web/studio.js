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
    const conf = d.confidence != null ? Number(d.confidence) : (d.confidence_percent != null ? Number(d.confidence_percent) / 100 : 0);
    const stroke = d.kind === 'other_person'
      ? '#78a9e8'
      : (conf >= 0.90 ? '#69d7a1' : (conf >= 0.70 ? '#e5bc65' : '#e88b78'));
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
      body:JSON.stringify({camera_label:$('file-label').textContent, lecture_occurrence_id:$('studio-occurrence')?.value || null})});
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
      body: JSON.stringify({
        stream_url: url,
        mode: $('analysis-mode').value,
        lecture_occurrence_id: $('studio-occurrence')?.value || null,
      }),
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
    const occId = $('studio-occurrence')?.value || null;
    const offsetVal = occId ? Number($('recording-offset')?.value || 0) : null;
    const res = await fetch('/api/monitor', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        recording_id: appState.recordingId,
        device: 'mps',
        profile: 'hybrid_g',
        mode: $('analysis-mode').value,
        lecture_occurrence_id: occId,
        recording_offset_seconds: Number.isFinite(offsetVal) ? offsetVal : null,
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
  btn.addEventListener('click', () => {
    const map = { upload: '/studio/upload', feed: '/studio/live-feed', cam: '/studio/webcam' };
    if (typeof navigateTo === 'function') navigateTo(map[btn.dataset.source] || '/studio');
    else configureSource(btn.dataset.source);
  });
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

// --- Phase 3.5: Top Nav, Classrooms, Calibration & Timetable ---
const phase35State = {
  classrooms: [],
  schedules: [],
  occurrences: [],
  calClassroomId: null,
  activeZone: 'teaching_zone',
  polygons: { teaching_zone: [], entry_exit_doorway: [] },
};

function showBanner(elId, msg, tone = '') {
  const el = $(elId);
  if (!el) return;
  el.hidden = !msg;
  el.textContent = msg || '';
  el.className = `msg-banner ${tone}`.trim();
}

function switchView(viewName, skipPush = false) {
  document.querySelectorAll('.nav-tab[data-view]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.view === viewName);
  });
  document.querySelectorAll('.view-section').forEach(sec => {
    sec.hidden = sec.id !== `view-${viewName}`;
  });
  if (!skipPush) {
    const defaultPaths = { studio: '/studio', classrooms: '/classrooms', timetable: '/timetable', reports: '/reports' };
    if (defaultPaths[viewName] && window.location.pathname !== defaultPaths[viewName]) {
      history.pushState({}, '', defaultPaths[viewName]);
    }
  }
  if (viewName === 'classrooms') {
    refreshClassrooms();
    refreshCalibrationRecordings();
    drawCalibrationCanvas();
  } else if (viewName === 'timetable') {
    refreshClassrooms();
    refreshTimetable();
  } else if (viewName === 'reports') {
    refreshExceptionReports();
    refreshLectureHistory();
    refreshNotifications();
  } else if (viewName === 'studio') {
    refreshTimetable();
  }
}

document.querySelectorAll('.nav-tab[data-view]').forEach(btn => {
  btn.addEventListener('click', () => switchView(btn.dataset.view));
});

function updateOffsetVisibility() {
  const occSelected = Boolean($('studio-occurrence')?.value);
  $('recording-offset-wrap').hidden = !(appState.sourceKind === 'upload' && occSelected);
}
$('studio-occurrence')?.addEventListener('change', updateOffsetVisibility);

async function refreshCalibrationRecordings() {
  try {
    const res = await fetch('/api/recordings');
    if (!res.ok) return;
    const data = await res.json();
    const sel = $('cal-recording-select');
    const prev = sel.value;
    sel.replaceChildren(new Option('Grid canvas (no video frame)', ''));
    for (const r of (data.recordings || [])) {
      sel.add(new Option(r.original_filename || r.id.slice(0, 8), r.id));
    }
    if (prev && [...sel.options].some(o => o.value === prev)) sel.value = prev;
  } catch (_) {}
}

$('cal-recording-select')?.addEventListener('change', () => {
  const recId = $('cal-recording-select').value;
  const v = $('cal-video');
  if (!recId) {
    v.pause();
    v.removeAttribute('src');
    v.hidden = true;
    drawCalibrationCanvas();
    return;
  }
  v.src = `/api/recordings/${encodeURIComponent(recId)}/media`;
  v.hidden = false;
  v.onloadeddata = () => { try { v.currentTime = Math.min(1, v.duration || 0); } catch (_) {} drawCalibrationCanvas(); };
  v.onseeked = () => drawCalibrationCanvas();
});

function drawCalibrationCanvas() {
  const c = $('cal-canvas');
  if (!c) return;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  if ($('cal-video').hidden) {
    ctx.strokeStyle = 'rgba(255,255,255,0.06)';
    ctx.lineWidth = 1;
    for (let x = 0; x <= c.width; x += 64) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, c.height); ctx.stroke(); }
    for (let y = 0; y <= c.height; y += 36) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(c.width, y); ctx.stroke(); }
  }
  const styles = {
    teaching_zone: { stroke: '#69d7a1', fill: 'rgba(105, 215, 161, 0.18)', label: 'Teaching Zone' },
    entry_exit_doorway: { stroke: '#e5bc65', fill: 'rgba(229, 188, 101, 0.18)', label: 'Entrance Zone' },
  };
  for (const [zone, pts] of Object.entries(phase35State.polygons)) {
    if (!pts || !pts.length) continue;
    const st = styles[zone];
    ctx.strokeStyle = st.stroke;
    ctx.fillStyle = st.fill;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    pts.forEach(([nx, ny], idx) => {
      const px = nx * c.width, py = ny * c.height;
      if (idx === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    if (pts.length >= 3) { ctx.closePath(); ctx.fill(); }
    ctx.stroke();
    pts.forEach(([nx, ny]) => {
      ctx.fillStyle = st.stroke;
      ctx.beginPath(); ctx.arc(nx * c.width, ny * c.height, 4, 0, Math.PI * 2); ctx.fill();
    });
    ctx.fillStyle = st.stroke;
    ctx.font = '600 12px -apple-system, sans-serif';
    ctx.fillText(st.label, pts[0][0] * c.width + 6, Math.max(16, pts[0][1] * c.height - 6));
  }
}

document.querySelectorAll('.zone-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    phase35State.activeZone = btn.dataset.zone;
    document.querySelectorAll('.zone-btn').forEach(b => b.classList.toggle('active', b === btn));
  });
});

$('cal-canvas')?.addEventListener('click', ev => {
  if (!phase35State.calClassroomId) {
    showBanner('cal-msg', 'Select or create a classroom first, then click Calibrate.', 'err');
    return;
  }
  const rect = $('cal-canvas').getBoundingClientRect();
  const nx = Number(Math.min(1, Math.max(0, (ev.clientX - rect.left) / rect.width)).toFixed(4));
  const ny = Number(Math.min(1, Math.max(0, (ev.clientY - rect.top) / rect.height)).toFixed(4));
  phase35State.polygons[phase35State.activeZone].push([nx, ny]);
  drawCalibrationCanvas();
});

$('cal-undo-btn')?.addEventListener('click', () => {
  phase35State.polygons[phase35State.activeZone].pop();
  drawCalibrationCanvas();
});

$('cal-clear-btn')?.addEventListener('click', () => {
  phase35State.polygons[phase35State.activeZone] = [];
  drawCalibrationCanvas();
});

$('cal-save-btn')?.addEventListener('click', async () => {
  if (!phase35State.calClassroomId) return;
  const payload = { schema_version: 2, camera_id: phase35State.calClassroomId, calibration_id: `cal-${phase35State.calClassroomId.slice(0, 8)}`, overlaps: [] };
  if (phase35State.polygons.teaching_zone.length) payload.teaching_zone = phase35State.polygons.teaching_zone;
  if (phase35State.polygons.entry_exit_doorway.length) payload.entry_exit_doorway = phase35State.polygons.entry_exit_doorway;
  try {
    const res = await fetch(`/api/classrooms/${encodeURIComponent(phase35State.calClassroomId)}/calibration`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Calibration validation failed');
    showBanner('cal-msg', `Saved normalized zone calibration for ${data.room_code}.`, 'ok');
    refreshClassrooms();
  } catch (err) {
    showBanner('cal-msg', err.message, 'err');
  }
});

function selectClassroomForCalibration(cls) {
  phase35State.calClassroomId = cls.id;
  $('cal-target-label').textContent = `Calibrating ${cls.room_code} (${cls.department})`;
  $('cal-save-btn').disabled = false;
  phase35State.polygons = {
    teaching_zone: (cls.calibration?.teaching_zone || []).map(p => [p[0], p[1]]),
    entry_exit_doorway: (cls.calibration?.entry_exit_doorway || []).map(p => [p[0], p[1]]),
  };
  showBanner('cal-msg', '');
  drawCalibrationCanvas();
}

async function refreshClassrooms() {
  try {
    const res = await fetch('/api/classrooms');
    if (!res.ok) return;
    const data = await res.json();
    phase35State.classrooms = data.classrooms || [];
    const list = $('classroom-list');
    const ttSel = $('tt-classroom');
    const prevTt = ttSel.value;
    list.replaceChildren();
    ttSel.replaceChildren(new Option('Select classroom…', ''));
    for (const cls of phase35State.classrooms) {
      ttSel.add(new Option(`${cls.room_code} · ${cls.department}`, cls.id));
      const card = document.createElement('div');
      card.className = 'item-card';
      const info = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = `${cls.room_code} · ${cls.department}`;
      const sub = document.createElement('small');
      const zones = [cls.calibration?.teaching_zone ? 'Teaching zone' : null, cls.calibration?.entry_exit_doorway ? 'Entrance zone' : null].filter(Boolean).join(', ') || 'No zones calibrated';
      sub.textContent = `${cls.camera_label || 'Camera'} ${cls.camera_stream_url ? `(${cls.camera_stream_url})` : ''} · ${zones}`;
      info.append(title, sub);
      const btns = document.createElement('div');
      btns.className = 'actions';
      const calBtn = document.createElement('button');
      calBtn.type = 'button'; calBtn.textContent = 'Calibrate';
      calBtn.addEventListener('click', () => selectClassroomForCalibration(cls));
      const delBtn = document.createElement('button');
      delBtn.type = 'button'; delBtn.textContent = 'Delete';
      delBtn.addEventListener('click', async () => {
        await fetch(`/api/classrooms/${encodeURIComponent(cls.id)}`, { method: 'DELETE' });
        refreshClassrooms();
        refreshTimetable();
      });
      btns.append(calBtn, delBtn);
      card.append(info, btns);
      list.append(card);
    }
    if (prevTt && [...ttSel.options].some(o => o.value === prevTt)) ttSel.value = prevTt;
  } catch (_) {}
}

$('classroom-form')?.addEventListener('submit', async ev => {
  ev.preventDefault();
  const editId = $('cls-edit-id').value;
  const payload = {
    room_code: $('cls-room-code').value.trim(),
    department: $('cls-department').value.trim(),
    camera_label: $('cls-camera-label').value.trim() || null,
    camera_stream_url: $('cls-camera-url').value.trim() || null,
    camera_credential_ref: $('cls-cred-ref')?.value.trim() || null,
  };
  try {
    const res = await fetch(editId ? `/api/classrooms/${encodeURIComponent(editId)}` : '/api/classrooms', {
      method: editId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Could not save classroom');
    $('classroom-form').reset();
    $('cls-edit-id').value = '';
    showBanner('cls-msg', `Saved classroom ${data.room_code}.`, 'ok');
    await refreshClassrooms();
    selectClassroomForCalibration(data);
  } catch (err) {
    showBanner('cls-msg', err.message, 'err');
  }
});

$('cls-reset-btn')?.addEventListener('click', () => { $('classroom-form').reset(); $('cls-edit-id').value = ''; showBanner('cls-msg', ''); });

$('tt-kind')?.addEventListener('change', () => {
  const isRec = $('tt-kind').value === 'recurring';
  $('tt-date-wrap').hidden = isRec;
  $('tt-dow-wrap').hidden = !isRec;
});

async function refreshTimetable() {
  try {
    const [sRes, oRes] = await Promise.all([fetch('/api/timetable/schedules'), fetch('/api/timetable/occurrences')]);
    if (sRes.ok) {
      const sData = await sRes.json();
      phase35State.schedules = sData.schedules || [];
      const sList = $('schedule-list');
      sList.replaceChildren();
      const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
      for (const s of phase35State.schedules) {
        const card = document.createElement('div');
        card.className = 'item-card';
        const info = document.createElement('div');
        const t = document.createElement('strong');
        t.textContent = `${s.subject} · ${s.room_code || 'Room'}`;
        const sub = document.createElement('small');
        const when = s.schedule_kind === 'recurring' ? `Every ${days[s.day_of_week]}` : s.schedule_date;
        sub.textContent = `${s.assigned_faculty} (metadata) · ${when} ${s.start_time}–${s.end_time} (${s.timezone})`;
        info.append(t, sub);
        const btns = document.createElement('div');
        btns.className = 'actions';
        if (s.schedule_kind === 'recurring') {
          const genBtn = document.createElement('button');
          genBtn.type = 'button'; genBtn.textContent = 'Create occurrence';
          genBtn.addEventListener('click', async () => {
            const targetDate = prompt('Enter occurrence date (YYYY-MM-DD):', new Date().toISOString().slice(0, 10));
            if (!targetDate) return;
            const r = await fetch('/api/timetable/occurrences', {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ schedule_id: s.id, occurrence_date: targetDate }),
            });
            const d = await r.json();
            if (!r.ok) showBanner('tt-msg', d.detail || 'Could not create occurrence', 'err');
            else { showBanner('tt-msg', `Created occurrence for ${d.occurrence_date}.`, 'ok'); refreshTimetable(); }
          });
          btns.append(genBtn);
        }
        const del = document.createElement('button');
        del.type = 'button'; del.textContent = 'Delete';
        del.addEventListener('click', async () => {
          await fetch(`/api/timetable/schedules/${encodeURIComponent(s.id)}`, { method: 'DELETE' });
          refreshTimetable();
        });
        btns.append(del);
        card.append(info, btns);
        sList.append(card);
      }
    }
    if (oRes.ok) {
      const oData = await oRes.json();
      phase35State.occurrences = oData.occurrences || [];
      const oList = $('occurrence-list');
      const studioSel = $('studio-occurrence');
      const prevOcc = studioSel?.value || '';
      oList.replaceChildren();
      studioSel?.replaceChildren(new Option('Standalone video (no timetable)', ''));
      for (const o of phase35State.occurrences) {
        studioSel?.add(new Option(`${o.subject} · ${o.room_code || ''} · ${o.occurrence_date} (${o.assigned_faculty})`, o.id));
        const card = document.createElement('div');
        card.className = 'item-card';
        const info = document.createElement('div');
        const t = document.createElement('strong');
        t.textContent = `${o.subject} · ${o.room_code || ''} · ${o.occurrence_date}`;
        const sub = document.createElement('small');
        sub.textContent = `${o.assigned_faculty} (metadata) · ${o.scheduled_start_at} → ${o.scheduled_end_at}`;
        info.append(t, sub);
        const btns = document.createElement('div');
        btns.className = 'actions';
        const useBtn = document.createElement('button');
        useBtn.type = 'button'; useBtn.className = 'primary'; useBtn.textContent = 'Use in Studio';
        useBtn.addEventListener('click', () => {
          studioSel.value = o.id;
          updateOffsetVisibility();
          switchView('studio');
        });
        const del = document.createElement('button');
        del.type = 'button'; del.textContent = 'Delete';
        del.addEventListener('click', async () => {
          await fetch(`/api/timetable/occurrences/${encodeURIComponent(o.id)}`, { method: 'DELETE' });
          refreshTimetable();
        });
        btns.append(useBtn, del);
        card.append(info, btns);
        oList.append(card);
      }
      if (studioSel && prevOcc && [...studioSel.options].some(opt => opt.value === prevOcc)) {
        studioSel.value = prevOcc;
      }
      updateOffsetVisibility();
    }
  } catch (_) {}
}

$('schedule-form')?.addEventListener('submit', async ev => {
  ev.preventDefault();
  const kind = $('tt-kind').value;
  const payload = {
    classroom_id: $('tt-classroom').value,
    subject: $('tt-subject').value.trim(),
    assigned_faculty: $('tt-faculty').value.trim(),
    schedule_kind: kind,
    schedule_date: kind === 'dated' ? $('tt-date').value : null,
    day_of_week: kind === 'recurring' ? Number($('tt-dow').value) : null,
    start_time: $('tt-start').value,
    end_time: $('tt-end').value,
    timezone: $('tt-tz').value.trim(),
  };
  try {
    const res = await fetch('/api/timetable/schedules', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Could not create schedule');
    showBanner('tt-msg', `Created ${data.subject} schedule.`, 'ok');
    refreshTimetable();
  } catch (err) {
    showBanner('tt-msg', err.message, 'err');
  }
});

if ($('tt-date') && !$('tt-date').value) $('tt-date').value = new Date().toISOString().slice(0, 10);
refreshTimetable();

// --- Phase 3.6: Lecture Status Panel ---
async function refreshLectureStatus() {
  const occId = $('studio-occurrence')?.value;
  const panel = $('lecture-status-panel');
  if (!panel) return;
  if (!occId) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  try {
    const res = await fetch(`/api/timetable/occurrences/${encodeURIComponent(occId)}/status`);
    if (!res.ok) return;
    const st = await res.json();
    const badge = $('lec-status-badge');
    badge.textContent = (st.lecture_status || 'scheduled').replaceAll('_', ' ');
    badge.className = `lec-badge ${st.lecture_status || 'scheduled'}`;
    const fmt = iso => iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—';
    $('lec-scheduled').textContent = `${fmt(st.scheduled_start_at)} – ${fmt(st.scheduled_end_at)}`;
    $('lec-arrival').textContent = st.first_observed_at
      ? `${fmt(st.first_observed_at)}${st.role_confirmed_at ? ` (conf ${fmt(st.role_confirmed_at)})` : ' (unconfirmed)'}`
      : 'Awaiting';
    $('lec-delay').textContent = st.delay_seconds != null ? `${Math.round(st.delay_seconds)}s (${(st.delay_seconds / 60).toFixed(1)}m)` : '—';
    $('lec-presence').textContent = st.present_seconds != null ? `${Math.round(st.present_seconds)}s (abs ${Math.round(st.absent_seconds || 0)}s)` : '—';
    const lo = st.presence_ratio != null ? `${(st.presence_ratio * 100).toFixed(1)}%` : '—';
    const hi = st.presence_ratio_upper != null ? `${(st.presence_ratio_upper * 100).toFixed(1)}%` : '—';
    $('lec-ratio').textContent = st.criterion_75_status ? `${lo}–${hi} (${st.criterion_75_status})` : '—';
    const tl = $('lec-timeline');
    tl.replaceChildren();
    for (const ev of (st.events || [])) {
      const row = document.createElement('div');
      row.className = 'lec-event';
      const name = document.createElement('span');
      name.textContent = ev.event_type.replaceAll('_', ' ');
      const at = document.createElement('span');
      at.textContent = fmt(ev.event_at);
      row.append(name, at);
      tl.append(row);
    }
  } catch (_) {}
}

$('studio-occurrence')?.addEventListener('change', refreshLectureStatus);
setInterval(() => {
  if ($('studio-occurrence')?.value && !$('view-studio')?.hidden) {
    refreshLectureStatus();
  }
}, 2500);

// --- Phase 3.8: Exception Reports Tab ---
let selectedExceptionReportId = null;

async function refreshExceptionReports() {
  const list = $('exception-report-list');
  if (!list) return;
  const vCode = $('rep-filter-type')?.value || '';
  const rStat = $('rep-filter-review')?.value || '';
  const qs = new URLSearchParams();
  if (vCode) qs.set('violation_code', vCode);
  if (rStat) qs.set('review_status', rStat);
  try {
    const res = await fetch(`/api/exception-reports${qs.toString() ? `?${qs}` : ''}`);
    if (!res.ok) return;
    const data = await res.json();
    list.replaceChildren();
    const reports = data.reports || [];
    if (!reports.length) {
      const empty = document.createElement('p');
      empty.className = 'hint';
      empty.textContent = 'No matching exception reports.';
      list.append(empty);
      return;
    }
    for (const rep of reports) {
      const card = document.createElement('div');
      card.className = 'item-card';
      const info = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = `${rep.report_type} · ${rep.violation_code.replaceAll('_', ' ')}`;
      const sub = document.createElement('small');
      sub.textContent = `${rep.room_code} · ${rep.subject} (${rep.assigned_faculty}) · ${rep.review_status}`;
      info.append(title, sub);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = 'Inspect';
      btn.addEventListener('click', () => selectExceptionReport(rep));
      card.append(info, btn);
      list.append(card);
    }
  } catch (_) {}
}

function selectExceptionReport(rep) {
  selectedExceptionReportId = rep.id;
  const detail = $('exception-report-detail');
  detail.replaceChildren(renderReportValue({
    report_type: rep.report_type,
    violation_code: rep.violation_code,
    classroom: rep.room_code,
    subject: rep.subject,
    assigned_faculty: `${rep.assigned_faculty} (timetable metadata only)`,
    scheduled_start: rep.scheduled_start_at,
    scheduled_end: rep.scheduled_end_at,
    observed_at: rep.observed_at,
    confirmed_at: rep.confirmed_at,
    return_at: rep.return_at,
    presence_ratio: rep.presence_ratio != null ? `${(rep.presence_ratio * 100).toFixed(1)}%–${((rep.presence_ratio_upper ?? rep.presence_ratio) * 100).toFixed(1)}%` : null,
    review_status: rep.review_status,
    review_note: rep.review_note,
    evidence: rep.evidence,
  }));
  $('rep-review-note').value = rep.review_note || '';
  $('rep-dl-pdf').href = `/api/exception-reports/${encodeURIComponent(rep.id)}/download.pdf`;
  $('rep-dl-csv').href = `/api/exception-reports/${encodeURIComponent(rep.id)}/download.csv`;
  $('rep-dl-json').href = `/api/exception-reports/${encodeURIComponent(rep.id)}/download.json`;
  $('exception-report-actions').hidden = false;
}

async function submitExceptionReview(reviewStatus) {
  if (!selectedExceptionReportId) return;
  const res = await fetch(`/api/exception-reports/${encodeURIComponent(selectedExceptionReportId)}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ review_status: reviewStatus, review_note: $('rep-review-note').value.trim() }),
  });
  if (res.ok) {
    const updated = await res.json();
    selectExceptionReport(updated);
    refreshExceptionReports();
  }
}

$('rep-filter-type')?.addEventListener('change', refreshExceptionReports);
$('rep-filter-review')?.addEventListener('change', refreshExceptionReports);
$('rep-confirm-btn')?.addEventListener('click', () => submitExceptionReview('confirmed'));
$('rep-dismiss-btn')?.addEventListener('click', () => submitExceptionReview('dismissed'));

// --- Phase 3.9: Lecture History, Consolidated Downloads & Notifications ---
function switchReportsSubTab(tab, skipPush = true) {
  const isHist = tab === 'history';
  $('rep-tab-exceptions')?.classList.toggle('active', !isHist);
  $('rep-tab-history')?.classList.toggle('active', isHist);
  if ($('rep-pane-exceptions')) $('rep-pane-exceptions').hidden = isHist;
  if ($('rep-pane-history')) $('rep-pane-history').hidden = !isHist;
  if (!skipPush) history.pushState({}, '', isHist ? '/reports/history' : '/reports');
  if (isHist) refreshLectureHistory();
}

$('rep-tab-exceptions')?.addEventListener('click', () => switchReportsSubTab('exceptions', false));
$('rep-tab-history')?.addEventListener('click', () => switchReportsSubTab('history', false));

async function refreshNotifications() {
  try {
    const res = await fetch('/api/notifications');
    if (!res.ok) return;
    const data = await res.json();
    const notes = data.notifications || [];
    if ($('notif-count')) $('notif-count').textContent = String(notes.length);
    const panel = $('notif-panel');
    if (!panel) return;
    if (!notes.length) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    panel.textContent = `Recent alerts (${notes.length}): ` + notes.slice(0, 3).map(n => `${n.title} — ${n.detail}`).join(' | ');
  } catch (_) {}
}

$('notif-btn')?.addEventListener('click', () => {
  switchView('reports');
  refreshNotifications();
});

async function refreshLectureHistory() {
  const list = $('lecture-history-list');
  if (!list) return;
  const clsSel = $('hist-filter-classroom');
  if (clsSel && clsSel.options.length <= 1) {
    try {
      const cr = await fetch('/api/classrooms');
      if (cr.ok) {
        const cd = await cr.json();
        for (const c of (cd.classrooms || [])) clsSel.add(new Option(`${c.room_code} · ${c.department}`, c.id));
      }
    } catch (_) {}
  }

  const qs = new URLSearchParams();
  const dt = $('hist-filter-date')?.value || '';
  const st = $('hist-filter-status')?.value || '';
  const cid = clsSel?.value || '';
  const fac = $('hist-filter-faculty')?.value.trim() || '';
  if (dt) qs.set('date', dt);
  if (st) qs.set('status', st);
  if (cid) qs.set('classroom_id', cid);
  if (fac) qs.set('faculty', fac);

  const qStr = qs.toString() ? `?${qs}` : '';
  if ($('hist-dl-pdf')) $('hist-dl-pdf').href = `/api/lecture-history/consolidated.pdf${qStr}`;
  if ($('hist-dl-csv')) $('hist-dl-csv').href = `/api/lecture-history/consolidated.csv${qStr}`;

  try {
    const res = await fetch(`/api/lecture-history${qStr}`);
    if (!res.ok) return;
    const data = await res.json();
    const rows = data.lectures || [];
    list.replaceChildren();
    if (!rows.length) {
      const empty = document.createElement('p');
      empty.className = 'hint';
      empty.textContent = 'No matching lecture occurrences.';
      list.append(empty);
      return;
    }
    for (const r of rows) {
      const card = document.createElement('div');
      card.className = 'item-card';
      const info = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = `${r.subject} · ${r.room_code} · ${r.occurrence_date}`;
      const sub = document.createElement('small');
      sub.textContent = `${r.history_status.toUpperCase()} · ${r.assessment_badge} · ${r.assigned_faculty} · Exceptions: ${(r.exception_reports || []).length}`;
      info.append(title, sub);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = 'Summary';
      btn.addEventListener('click', () => {
        $('lecture-history-detail').replaceChildren(renderReportValue({
          outcome: `${r.history_status} (${r.assessment_badge})`,
          classroom: r.room_code,
          subject: r.subject,
          assigned_faculty: `${r.assigned_faculty} (timetable metadata only)`,
          scheduled_start: r.scheduled_start_at,
          scheduled_end: r.scheduled_end_at,
          first_observed_at: r.first_observed_at,
          role_confirmed_at: r.role_confirmed_at,
          presence_duration_seconds: r.present_seconds,
          presence_bounds: r.presence_ratio != null ? `${(r.presence_ratio * 100).toFixed(1)}%–${((r.presence_ratio_upper ?? r.presence_ratio) * 100).toFixed(1)}% (${r.criterion_75_status})` : 'Pending',
          departure_return_events: r.departure_return_events,
          linked_exception_reports: (r.exception_reports || []).map(e => ({
            violation: e.violation_code,
            review_status: e.review_status,
            observed_at: e.observed_at,
            return_at: e.return_at,
          })),
        }));
      });
      card.append(info, btn);
      list.append(card);
    }
  } catch (_) {}
}

$('hist-filter-date')?.addEventListener('change', refreshLectureHistory);
$('hist-filter-status')?.addEventListener('change', refreshLectureHistory);
$('hist-filter-classroom')?.addEventListener('change', refreshLectureHistory);
$('hist-filter-faculty')?.addEventListener('input', refreshLectureHistory);
refreshNotifications();

// --- Phase 4.1: Frame Folder Import ---
$('import-folder-btn')?.addEventListener('click', async () => {
  const folderPath = $('frame-folder-path')?.value.trim();
  const fps = Number($('frame-folder-fps')?.value || 5);
  if (!folderPath) {
    setUIState('no_data', 'Enter a local extracted frame folder path.');
    return;
  }
  setUIState('validating', 'Importing and validating ordered frames…');
  try {
    const res = await fetch('/api/recordings/import-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder_path: folderPath, fps, local_test_permitted: true }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Frame folder import failed');
    await refreshRecordings();
    $('existing-recording').value = data.id;
    $('existing-recording').dispatchEvent(new Event('change'));
    setUIState('ready_for_analysis', `Imported ${data.frame_count} frames @ ${data.fps} FPS.`);
  } catch (err) {
    setUIState('model_error', err.message);
  }
});

// --- Phase 4.4: URL-Based Routing & Bulk Import UI ---
function navigateTo(path, replace = false) {
  if (window.location.pathname + window.location.search !== path) {
    if (replace) history.replaceState({}, '', path);
    else history.pushState({}, '', path);
  }
  applyRouteFromLocation();
}

async function applyRouteFromLocation() {
  const path = window.location.pathname.replace(/\/+$/, '') || '/studio';
  const qs = new URLSearchParams(window.location.search);

  if (path === '/' || path === '/studio') {
    switchView('studio', true);
    return;
  }
  if (path === '/studio/upload') {
    switchView('studio', true);
    if (appState.sourceKind !== 'upload') await configureSource('upload');
    return;
  }
  if (path === '/studio/live-feed') {
    switchView('studio', true);
    if (appState.sourceKind !== 'feed') await configureSource('feed');
    return;
  }
  if (path === '/studio/webcam') {
    switchView('studio', true);
    if (appState.sourceKind !== 'cam') await configureSource('cam');
    return;
  }
  if (path === '/classrooms' || path.startsWith('/classrooms/')) {
    switchView('classrooms', true);
    const id = path.split('/')[2];
    if (id) {
      await refreshClassrooms();
      const found = phase35State.classrooms.find(c => c.id === id || c.room_code === id);
      if (found) selectClassroomForCalibration(found);
    }
    return;
  }
  if (path === '/timetable' || path.startsWith('/timetable/')) {
    switchView('timetable', true);
    const cid = path.split('/')[2];
    if (cid && $('tt-classroom')) {
      await refreshClassrooms();
      $('tt-classroom').value = cid;
    }
    return;
  }
  if (path === '/reports') {
    switchView('reports', true);
    switchReportsSubTab('exceptions');
    if (qs.get('violation_code') && $('rep-filter-type')) $('rep-filter-type').value = qs.get('violation_code');
    if (qs.get('review_status') && $('rep-filter-review')) $('rep-filter-review').value = qs.get('review_status');
    refreshExceptionReports();
    return;
  }
  if (path === '/reports/history') {
    switchView('reports', true);
    switchReportsSubTab('history');
    if (qs.get('date') && $('hist-filter-date')) $('hist-filter-date').value = qs.get('date');
    if (qs.get('status') && $('hist-filter-status')) $('hist-filter-status').value = qs.get('status');
    if (qs.get('faculty') && $('hist-filter-faculty')) $('hist-filter-faculty').value = qs.get('faculty');
    refreshLectureHistory();
    return;
  }
  if (path.startsWith('/reports/')) {
    const repId = path.split('/')[2];
    switchView('reports', true);
    switchReportsSubTab('exceptions');
    try {
      const res = await fetch(`/api/exception-reports/${encodeURIComponent(repId)}`);
      if (res.ok) selectExceptionReport(await res.json());
    } catch (_) {}
    return;
  }
  if (path.startsWith('/lectures/')) {
    const occId = path.split('/')[2];
    switchView('studio', true);
    await refreshTimetable();
    if ($('studio-occurrence') && occId) {
      $('studio-occurrence').value = occId;
      updateOffsetVisibility();
      refreshLectureStatus();
    }
    return;
  }
  switchView('not-found', true);
}

window.addEventListener('popstate', () => applyRouteFromLocation());
$('not-found-home-btn')?.addEventListener('click', () => navigateTo('/studio'));

function renderImportPreview(containerId, prev) {
  const el = $(containerId);
  if (!el) return;
  el.replaceChildren();
  const sum = document.createElement('small');
  sum.textContent = `Preview: ${JSON.stringify(prev.counts)} · Valid: ${prev.valid}`;
  el.append(sum);
  for (const r of (prev.rows || [])) {
    const card = document.createElement('div');
    card.className = 'item-card';
    const info = document.createElement('div');
    const t = document.createElement('strong');
    t.textContent = `Row ${r.row_number}: ${r.room_code || ''} ${r.subject ? `· ${r.subject}` : ''} [${r.action}]`;
    const sub = document.createElement('small');
    sub.textContent = r.errors?.length ? `Errors: ${r.errors.join('; ')}` : (r.calibration_status ? `Cal: ${r.calibration_status} · Cred: ${r.credentials_status}` : `${r.schedule_kind} ${r.start_time}–${r.end_time}`);
    info.append(t, sub);
    card.append(info);
    el.append(card);
  }
}

$('cls-import-preview-btn')?.addEventListener('click', async () => {
  const file = $('cls-import-file')?.files?.[0];
  if (!file) { showBanner('cls-msg', 'Choose a .csv or .xlsx classroom file first.', 'err'); return; }
  const fd = new FormData();
  fd.append('file', file);
  const res = await fetch('/api/classrooms/import/preview', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok) { showBanner('cls-msg', data.detail || 'Preview failed', 'err'); return; }
  renderImportPreview('cls-import-preview', data);
  $('cls-import-confirm-btn').disabled = !data.valid;
});

$('cls-import-confirm-btn')?.addEventListener('click', async () => {
  const file = $('cls-import-file')?.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  fd.append('allow_updates', String(Boolean($('cls-import-allow-updates')?.checked)));
  const res = await fetch('/api/classrooms/import/confirm', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok) { showBanner('cls-msg', data.detail || 'Import failed', 'err'); return; }
  showBanner('cls-msg', `Imported classrooms: ${data.created} created, ${data.updated} updated, ${data.unchanged} unchanged.`, 'ok');
  $('cls-import-confirm-btn').disabled = true;
  refreshClassrooms();
});

$('tt-import-preview-btn')?.addEventListener('click', async () => {
  const file = $('tt-import-file')?.files?.[0];
  if (!file) { showBanner('tt-msg', 'Choose a .csv or .xlsx timetable file first.', 'err'); return; }
  const fd = new FormData();
  fd.append('file', file);
  fd.append('default_room_code', $('tt-import-room')?.value.trim() || '');
  const res = await fetch('/api/timetable/import/preview', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok) { showBanner('tt-msg', data.detail || 'Preview failed', 'err'); return; }
  renderImportPreview('tt-import-preview', data);
  $('tt-import-confirm-btn').disabled = !data.valid;
});

$('tt-import-confirm-btn')?.addEventListener('click', async () => {
  const file = $('tt-import-file')?.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  fd.append('default_room_code', $('tt-import-room')?.value.trim() || '');
  const res = await fetch('/api/timetable/import/confirm', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok) { showBanner('tt-msg', data.detail || 'Import failed', 'err'); return; }
  showBanner('tt-msg', `Imported timetable: ${data.created_schedules} schedules, ${data.created_occurrences} occurrences, ${data.unchanged} unchanged.`, 'ok');
  $('tt-import-confirm-btn').disabled = true;
  refreshTimetable();
});

applyRouteFromLocation();
