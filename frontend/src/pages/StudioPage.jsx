import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { AppIcon } from "../components/AppIcon";
import { Drawer } from "../components/Drawer";
import { ReportExportBar } from "../components/ReportExportBar";
import { StatusBadge, formatDateTime, formatDuration } from "../components/StatusBadge";
import {
  drawDetectionsOnCanvas,
  interpolateDetections,
  isTeacherCandidateDet,
  partitionDetections,
} from "../hooks/useOverlayCanvas";
import { useWebcamStream } from "../hooks/useWebcamStream";
import { useAuth } from "../hooks/useAuth";
import { useFeedback } from "../components/FeedbackProvider";
import { api } from "../services/api";
import "../styles/studio.css";

const SOURCES = [
  {
    id: "upload",
    route: "/studio/upload",
    label: "Upload video",
    desc: "MP4, MOV, AVI, MKV or frame folder",
    icon: "upload-cloud",
  },
  {
    id: "live-feed",
    route: "/studio/live-feed",
    label: "Live feed",
    desc: "Connect an RTSP classroom stream",
    icon: "radio",
  },
  {
    id: "webcam",
    route: "/studio/webcam",
    label: "Webcam",
    desc: "Local camera neural detection",
    icon: "camera",
  },
];

function sourceFromPath(pathname) {
  if (pathname.includes("/studio/live-feed")) return "live-feed";
  if (pathname.includes("/studio/webcam")) return "webcam";
  return "upload";
}

export function StudioPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { logout } = useAuth();
  const { toast } = useFeedback();
  const sourceMode = sourceFromPath(location.pathname);

  const stageRef = useRef(null);
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const fileInputRef = useRef(null);
  const sseRef = useRef(null);
  const stickyPrimaryTrackRef = useRef(null);

  // Shared recordings, lectures & sessions
  const [recordings, setRecordings] = useState([]);
  const [occurrences, setOccurrences] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [lectureOpen, setLectureOpen] = useState(false);

  // Upload & folder import state
  const [selectedRecordingId, setSelectedRecordingId] = useState("");
  const [selectedRecording, setSelectedRecording] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [validating, setValidating] = useState(false);
  const [folderPath, setFolderPath] = useState("");
  const [folderFps, setFolderFps] = useState("5");

  // Analysis & SSE state
  const [analysisMode, setAnalysisMode] = useState("live");
  const [fpsPreset, setFpsPreset] = useState("adaptive");
  const [lectureId, setLectureId] = useState("");
  const [offsetSeconds, setOffsetSeconds] = useState("0");
  const [sessionId, setSessionId] = useState(null);
  const [snapshot, setSnapshot] = useState(null);
  const [detectionsTimeline, setDetectionsTimeline] = useState([]);
  const [currentDetections, setCurrentDetections] = useState([]);
  const [playbackMode, setPlaybackMode] = useState("original"); // original | annotated
  const [playbackTime, setPlaybackTime] = useState(0);
  const [videoDuration, setVideoDuration] = useState(0);
  const [annotatedReady, setAnnotatedReady] = useState(false);
  const [exportingMp4, setExportingMp4] = useState(false);
  const [error, setError] = useState(null);
  const [infoBanner, setInfoBanner] = useState(null);

  // Live RTSP state
  const [rtspUrl, setRtspUrl] = useState("rtsp://127.0.0.1:8554/classroom");
  const [liveStatus, setLiveStatus] = useState(null);
  const [liveConnecting, setLiveConnecting] = useState(false);

  // Webcam hook
  const webcam = useWebcamStream();
  const [mirroredWebcam, setMirroredWebcam] = useState(true);

  const loadMetadata = useCallback(async () => {
    const [recs, occs, sess] = await Promise.all([
      api.listRecordings().catch(() => ({ recordings: [] })),
      api.listOccurrences().catch(() => ({ occurrences: [] })),
      api.listSessions().catch(() => ({ sessions: [] })),
    ]);
    setRecordings(Array.isArray(recs) ? recs : recs?.recordings || []);
    setOccurrences(Array.isArray(occs) ? occs : occs?.occurrences || []);
    setSessions(Array.isArray(sess) ? sess : sess?.sessions || []);
  }, []);

  useEffect(() => {
    loadMetadata();
  }, [loadMetadata]);

  // Cleanup SSE on unmount
  const closeSse = useCallback(() => {
    if (sseRef.current) {
      sseRef.current.close();
      sseRef.current = null;
    }
  }, []);

  useEffect(() => () => closeSse(), [closeSse]);

  // Clear stale overlays when source changes
  const handleSelectSource = async (src) => {
    if (src.id !== "webcam" && webcam.cameraReady) {
      await webcam.disconnectCamera();
    }
    setCurrentDetections([]);
    setError(null);
    setInfoBanner(null);
    navigate(src.route);
  };

  // Sync selected recording details
  useEffect(() => {
    if (!selectedRecordingId) {
      setSelectedRecording(null);
      return;
    }
    const local = recordings.find((r) => r.id === selectedRecordingId);
    if (local) setSelectedRecording(local);
    api
      .getRecording(selectedRecordingId)
      .then((d) => setSelectedRecording(d))
      .catch(() => {});
  }, [selectedRecordingId, recordings]);

  // Draw bounding boxes on canvas whenever detections or playback state changes
  const redrawOverlay = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (sourceMode === "webcam") {
      const dets = webcam.telemetry?.detections || [];
      const { primary } = partitionDetections(dets, stickyPrimaryTrackRef.current);
      if (primary?.track_id !== undefined && primary?.track_id !== null) {
        stickyPrimaryTrackRef.current = primary.track_id;
      }
      drawDetectionsOnCanvas(canvas, webcam.videoRef.current, dets, {
        mirrored: mirroredWebcam,
        sourceWidth: webcam.telemetry?.frame_width || 0,
        sourceHeight: webcam.telemetry?.frame_height || 0,
        stickyTrackId: stickyPrimaryTrackRef.current,
      });
      return;
    }
    if (sourceMode === "upload" && (!mediaSrc || playbackMode === "annotated")) {
      drawDetectionsOnCanvas(canvas, videoRef.current, []);
      return;
    }
    const { primary } = partitionDetections(currentDetections, stickyPrimaryTrackRef.current);
    if (primary?.track_id !== undefined && primary?.track_id !== null) {
      stickyPrimaryTrackRef.current = primary.track_id;
    }
    drawDetectionsOnCanvas(canvas, videoRef.current, currentDetections, {
      sourceWidth: snapshot?.frame_width || 0,
      sourceHeight: snapshot?.frame_height || 0,
      stickyTrackId: stickyPrimaryTrackRef.current,
    });
  }, [sourceMode, webcam.telemetry, mirroredWebcam, playbackMode, currentDetections, snapshot]);

  useEffect(() => {
    redrawOverlay();
  }, [redrawOverlay]);

  useEffect(() => {
    const onResize = () => redrawOverlay();
    window.addEventListener("resize", onResize);
    document.addEventListener("fullscreenchange", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      document.removeEventListener("fullscreenchange", onResize);
    };
  }, [redrawOverlay]);

  // Sync detections & Detection Overview to HTML5 video time during upload playback
  const handleVideoTimeUpdate = useCallback(() => {
    if (sourceMode !== "upload") return;
    const vid = videoRef.current;
    if (!vid) return;
    const t = Number(vid.currentTime || 0);
    setPlaybackTime(t);
    if (Number.isFinite(vid.duration) && vid.duration > 0) {
      setVideoDuration(vid.duration);
    }
    if (playbackMode === "annotated") {
      setCurrentDetections([]);
      return;
    }
    if (detectionsTimeline.length === 0) {
      setCurrentDetections([]);
      return;
    }
    const synced = interpolateDetections(detectionsTimeline, t);
    setCurrentDetections(synced);
  }, [sourceMode, playbackMode, detectionsTimeline]);

  // Re-sync whenever detectionsTimeline updates (e.g. progressive frames or completed load)
  useEffect(() => {
    if (sourceMode === "upload" && videoRef.current) {
      handleVideoTimeUpdate();
    }
  }, [sourceMode, detectionsTimeline, handleVideoTimeUpdate]);

  useEffect(() => {
    if (sourceMode !== "upload" || playbackMode === "annotated") return;
    const vid = videoRef.current;
    if (!vid || detectionsTimeline.length === 0) return;
    let rafId = 0;
    const tick = () => {
      if (!vid.paused && !vid.ended) {
        const synced = interpolateDetections(detectionsTimeline, vid.currentTime);
        drawDetectionsOnCanvas(canvasRef.current, vid, synced, {
          sourceWidth: snapshot?.frame_width || 0,
          sourceHeight: snapshot?.frame_height || 0,
        });
      }
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [sourceMode, playbackMode, detectionsTimeline, snapshot]);

  // Poll live-feed status when on live-feed tab
  useEffect(() => {
    if (sourceMode !== "live-feed") return;
    let cancelled = false;
    const poll = async () => {
      try {
        const st = await api.getLiveFeedStatus();
        if (!cancelled) setLiveStatus(st);
      } catch {
        // ignore transient poll
      }
    };
    poll();
    const id = window.setInterval(poll, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [sourceMode]);

  // Subscribe to SSE for an active analysis session
  const subscribeToSession = useCallback(
    (sid) => {
      closeSse();
      setSessionId(sid);
      setCurrentDetections([]);
      setDetectionsTimeline([]);
      setAnnotatedReady(false);
      setPlaybackMode("original");

      const es = new EventSource(api.streamUrl(sid));
      sseRef.current = es;

      const handleFrameEvent = (raw) => {
        try {
          const data = JSON.parse(raw);
          const dets = data.detections || data.frame?.detections || [];
          const ts = Number(data.source_timestamp ?? data.frame?.source_video_seconds ?? data.elapsed ?? 0);
          if (sourceMode !== "upload") {
            setCurrentDetections(dets);
          }
          setSnapshot((prev) => ({
            ...(prev || {}),
            session_id: sid,
            lifecycle: data.lifecycle || "RUNNING",
            elapsed: ts,
            duration: data.duration ?? prev?.duration ?? selectedRecording?.duration_seconds ?? null,
            progress: data.progress,
            frame: {
              ...(prev?.frame || {}),
              detections: dets,
              preview_jpeg_b64: data.jpeg ? data.jpeg.replace(/^data:image\/jpeg;base64,/, "") : prev?.frame?.preview_jpeg_b64,
              camera_health: data.camera_health || "healthy",
            },
            performance: {
              ...(prev?.performance || {}),
              frames_processed: data.frames_processed ?? prev?.performance?.frames_processed,
              inference_fps: data.processing_fps ?? prev?.performance?.inference_fps,
            },
          }));
          if (ts >= 0) {
            setDetectionsTimeline((prev) => {
              if (prev.length > 0 && Number(prev[prev.length - 1].source_video_seconds) === ts) {
                return prev;
              }
              const next = [...prev, { source_video_seconds: ts, detections: dets }];
              return next.length > 3600 ? next.slice(-3600) : next;
            });
          }
          if (data.annotated_mp4_ready) setAnnotatedReady(true);
        } catch {
          // ignore malformed SSE chunk
        }
      };

      const handleCompleteEvent = () => {
        es.close();
        sseRef.current = null;
        Promise.all([
          api.getMonitorStatus(sid).catch(() => null),
          api.getMonitorDetections(sid).catch(() => null),
        ]).then(([st, detRes]) => {
          if (st) {
            setSnapshot(st);
            if (st.annotated_mp4_ready) setAnnotatedReady(true);
          }
          if (detRes) {
            const list = Array.isArray(detRes)
              ? detRes
              : detRes?.frames || detRes?.observations || detRes?.detections || [];
            setDetectionsTimeline(list);
          }
          loadMetadata();
        });
      };

      es.addEventListener("frame", (e) => handleFrameEvent(e.data));
      es.addEventListener("snapshot", (e) => handleFrameEvent(e.data));
      es.onmessage = (e) => handleFrameEvent(e.data);
      es.addEventListener("complete", handleCompleteEvent);
      es.addEventListener("unauthorized", () => {
        es.close();
        sseRef.current = null;
        toast("Session expired. Please sign in again.", "warning");
        logout().then(() => navigate("/login", { replace: true }));
      });
      es.onerror = () => {
        api
          .getMonitorStatus(sid)
          .then((st) => {
            setSnapshot(st);
            if (["COMPLETED", "FAILED", "CANCELLED", "STOPPED"].includes(st?.lifecycle)) {
              handleCompleteEvent();
            }
          })
          .catch(() => {});
      };
    },
    [closeSse, loadMetadata, selectedRecording]
  );

  // Upload & validate recording
  const handleFileUpload = async (file) => {
    if (!file) return;
    setError(null);
    setInfoBanner(null);
    setUploading(true);
    try {
      const uploaded = await api.uploadRecording(file);
      const rid = uploaded.recording?.id || uploaded.recording_id || uploaded.id;
      await loadMetadata();
      setSelectedRecordingId(rid);
      setValidating(true);
      const validated = await api.validateRecording(rid);
      setSelectedRecording(validated);
      setInfoBanner(`Uploaded and validated ${file.name}.`);
    } catch (err) {
      setError(err.message || "Video upload failed.");
    } finally {
      setUploading(false);
      setValidating(false);
    }
  };

  const handleImportFolder = async (e) => {
    e.preventDefault();
    if (!folderPath.trim()) return;
    setError(null);
    setUploading(true);
    try {
      const res = await api.importFolder(folderPath.trim(), Number(folderFps) || 5);
      await loadMetadata();
      const rid = res.recording?.id || res.recording_id || res.id;
      if (rid) setSelectedRecordingId(rid);
      setInfoBanner(`Imported frame folder (${res.frame_count || "frames"} ready).`);
    } catch (err) {
      setError(err.message || "Frame folder import failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleStartUploadAnalysis = async () => {
    if (!selectedRecordingId) {
      setError("Select or upload a recording first.");
      return;
    }
    setError(null);
    if (videoRef.current && videoRef.current.paused) {
      videoRef.current.play().catch(() => {});
    }
    try {
      const res = await api.startMonitor({
        recording_id: selectedRecordingId,
        mode: analysisMode,
        fps_preset: fpsPreset,
        lecture_occurrence_id: lectureId || null,
        recording_offset_seconds: Number(offsetSeconds) || 0,
      });
      subscribeToSession(res.session_id);
    } catch (err) {
      setError(err.message || "Unable to start analysis.");
    }
  };

  const handleStopAnalysis = async () => {
    if (!sessionId) return;
    await api.stopMonitor(sessionId).catch(() => {});
    closeSse();
    api.getMonitorStatus(sessionId).then(setSnapshot).catch(() => {});
  };

  const handleExportMp4 = async () => {
    if (!sessionId) return;
    setExportingMp4(true);
    setError(null);
    try {
      await api.exportAnnotatedMp4(sessionId);
      setAnnotatedReady(true);
      setInfoBanner("Annotated MP4 exported and ready for playback or download.");
    } catch (err) {
      setError(err.message || "Annotated MP4 export failed.");
    } finally {
      setExportingMp4(false);
    }
  };

  // Live RTSP actions
  const handleConnectRtsp = async () => {
    setError(null);
    setLiveConnecting(true);
    try {
      const res = await api.connectLiveFeed(rtspUrl.trim());
      setLiveStatus(res);
      setInfoBanner("RTSP stream connected.");
    } catch (err) {
      setError(err.message || "RTSP connection failed.");
    } finally {
      setLiveConnecting(false);
    }
  };

  const handleStartRtsp = async () => {
    setError(null);
    try {
      const res = await api.startLiveFeed({
        stream_url: rtspUrl.trim(),
        mode: analysisMode,
        lecture_occurrence_id: lectureId || null,
      });
      const sid = res.session_id;
      if (sid) subscribeToSession(sid);
    } catch (err) {
      setError(err.message || "Unable to start live stream inference.");
    }
  };

  const handleStopRtsp = async () => {
    const sid = liveStatus?.session_id || sessionId;
    if (sid) await api.stopLiveFeed(sid).catch(() => {});
    closeSse();
    api.getLiveFeedStatus().then(setLiveStatus).catch(() => {});
  };

  const handleDisconnectRtsp = async () => {
    await api.disconnectLiveFeed().catch(() => {});
    setLiveStatus(null);
    setCurrentDetections([]);
  };

  const handleLoadPastSession = async (s) => {
    setHistoryOpen(false);
    setError(null);
    try {
      const [st, dets] = await Promise.all([
        api.getMonitorStatus(s.session_id || s.id),
        api.getMonitorDetections(s.session_id || s.id).catch(() => ({ observations: [] })),
      ]);
      setSnapshot(st);
      setSessionId(s.session_id || s.id);
      if (st?.source_id) setSelectedRecordingId(st.source_id);
      setDetectionsTimeline(
        Array.isArray(dets) ? dets : dets?.frames || dets?.observations || dets?.detections || []
      );
      setAnnotatedReady(Boolean(st?.annotated_mp4_ready));
      navigate("/studio/upload");
    } catch (err) {
      setError(err.message || "Failed to load session.");
    }
  };

  const activeDetections = useMemo(() => {
    if (sourceMode === "webcam") return webcam.telemetry?.detections || [];
    return currentDetections;
  }, [sourceMode, webcam.telemetry, currentDetections]);

  const roleStatus =
    sourceMode === "webcam"
      ? webcam.telemetry?.role_state || (webcam.detecting ? "observing" : "idle")
      : snapshot?.role_decision?.status || snapshot?.lifecycle || "No source selected";

  const isLiveConnected = ["connected", "reconnecting", "no_data"].includes(
    liveStatus?.connection_state
  );

  const isRunning =
    sourceMode === "webcam"
      ? webcam.detecting
      : sourceMode === "live-feed"
      ? Boolean(liveStatus?.active)
      : snapshot?.lifecycle === "RUNNING";

  const mediaSrc =
    sourceMode === "upload" && selectedRecordingId
      ? playbackMode === "annotated" && sessionId && annotatedReady
        ? api.annotatedMp4Url(sessionId)
        : api.recordingMediaUrl(selectedRecordingId)
      : null;

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1 className="page-title">Studio</h1>
          <p className="page-subtitle">
            Select a video source to run Hybrid G + ByteTrack detection and lecture monitoring.
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setLectureOpen((v) => !v)}
          >
            <AppIcon name="calendar-check" size={14} />
            <span>{lectureId ? "Lecture linked" : "Link lecture"}</span>
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              loadMetadata();
              setHistoryOpen(true);
            }}
          >
            <AppIcon name="history" size={14} />
            <span>Analyses ({sessions.length})</span>
          </button>
        </div>
      </div>

      {/* Source Selector */}
      <div className="studio-source-bar" role="tablist" aria-label="Video source">
        {SOURCES.map((src) => {
          const active = sourceMode === src.id;
          return (
            <button
              key={src.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`source-tab ${active ? "active" : ""}`}
              onClick={() => handleSelectSource(src)}
            >
              <span className="source-tab-icon">
                <AppIcon name={src.icon} size={17} />
              </span>
              <span style={{ minWidth: 0 }}>
                <strong style={{ display: "block", fontSize: 13 }}>{src.label}</strong>
                <span style={{ display: "block", fontSize: 12, color: "var(--text-secondary)" }}>
                  {src.desc}
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {error ? (
        <div className="alert-banner error" role="alert">
          <AppIcon name="alert-circle" size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      {webcam.error && sourceMode === "webcam" ? (
        <div className="alert-banner error" role="alert">
          <AppIcon name="camera-off" size={16} />
          <span>{webcam.error}</span>
        </div>
      ) : null}

      {infoBanner ? (
        <div className="alert-banner success">
          <AppIcon name="check-circle-2" size={16} />
          <span>{infoBanner}</span>
        </div>
      ) : null}

      {/* Expandable Lecture Association Inspector */}
      {lectureOpen ? (
        <section className="panel" aria-label="Lecture association">
          <div className="panel-body" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
            <div className="field">
              <label className="field-label" htmlFor="studio-lecture-select">
                Scheduled Lecture Occurrence
              </label>
              <select
                id="studio-lecture-select"
                className="select"
                value={lectureId}
                onChange={(e) => setLectureId(e.target.value)}
              >
                <option value="">Standalone analysis (no timetable)</option>
                {occurrences.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.room_code || o.classroom_id} · {o.subject} ({o.occurrence_date})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="studio-offset-input">
                Recording Offset (seconds)
              </label>
              <input
                id="studio-offset-input"
                type="number"
                className="input mono"
                value={offsetSeconds}
                onChange={(e) => setOffsetSeconds(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="studio-mode-select">
                Inference Pacing
              </label>
              <select
                id="studio-mode-select"
                className="select"
                value={analysisMode}
                onChange={(e) => setAnalysisMode(e.target.value)}
              >
                <option value="live">Live paced (5 FPS)</option>
                <option value="fast">Fast offline pass</option>
              </select>
            </div>
          </div>
        </section>
      ) : null}

      {/* Main Studio Workspace */}
      <div className="studio-workspace">
        {/* Video Stage */}
        <section className="video-stage-card" ref={stageRef}>
          <div className="video-stage-bar">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AppIcon name="monitor-play" size={15} />
              <strong style={{ fontSize: 13 }}>Video preview</strong>
              {selectedRecording && sourceMode === "upload" ? (
                <StatusBadge status={selectedRecording.validation_status || "ready"} />
              ) : null}
              {sourceMode === "live-feed" ? (
                <StatusBadge
                  status={isLiveConnected ? "connected" : "pending"}
                  label={liveStatus?.connection_state || "disconnected"}
                />
              ) : null}
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              {sourceMode === "upload" && annotatedReady ? (
                <>
                  <button
                    type="button"
                    className={`btn btn-sm ${playbackMode === "original" ? "btn-primary" : ""}`}
                    onClick={() => setPlaybackMode("original")}
                  >
                    Original
                  </button>
                  <button
                    type="button"
                    className={`btn btn-sm ${playbackMode === "annotated" ? "btn-primary" : ""}`}
                    onClick={() => setPlaybackMode("annotated")}
                  >
                    Annotated
                  </button>
                </>
              ) : null}

              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  const el = stageRef.current;
                  if (!el) return;
                  if (document.fullscreenElement) {
                    document.exitFullscreen().catch(() => {});
                  } else {
                    el.requestFullscreen?.().catch(() => {});
                  }
                }}
              >
                <AppIcon name="maximize-2" size={13} />
                <span>Full screen</span>
              </button>
            </div>
          </div>

          <div className="video-stage-viewport">
            {sourceMode === "upload" && !selectedRecordingId ? (
              <div
                className={`video-dropzone ${dragging ? "dragging" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  const f = e.dataTransfer?.files?.[0];
                  if (f) handleFileUpload(f);
                }}
              >
                <AppIcon name="film" size={28} />
                <div>
                  <strong style={{ display: "block", fontSize: 14 }}>
                    Drop classroom video here
                  </strong>
                  <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                    MP4, MOV, AVI, or MKV · automatically validated before inference
                  </span>
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="video/*"
                  hidden
                  onChange={(e) => handleFileUpload(e.target.files?.[0])}
                />
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, justifyContent: "center" }}>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <AppIcon name="upload" size={14} />
                    <span>{uploading ? "Uploading…" : validating ? "Validating…" : "Choose video"}</span>
                  </button>
                  <select
                    aria-label="Select existing recording"
                    className="select"
                    style={{ width: 220 }}
                    value={selectedRecordingId}
                    onChange={(e) => setSelectedRecordingId(e.target.value)}
                  >
                    <option value="">Or select existing recording…</option>
                    {recordings.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.original_filename || r.filename || r.id}
                      </option>
                    ))}
                  </select>
                </div>

                <form
                  onSubmit={handleImportFolder}
                  style={{
                    width: "100%",
                    display: "flex",
                    gap: 6,
                    marginTop: 6,
                    paddingTop: 10,
                    borderTop: "1px solid var(--border-subtle)",
                  }}
                >
                  <input
                    className="input"
                    placeholder="Local frame folder path…"
                    value={folderPath}
                    onChange={(e) => setFolderPath(e.target.value)}
                  />
                  <input
                    className="input mono"
                    style={{ width: 64 }}
                    type="number"
                    min="1"
                    max="30"
                    value={folderFps}
                    onChange={(e) => setFolderFps(e.target.value)}
                    aria-label="Frame folder FPS"
                  />
                  <button type="submit" className="btn" disabled={uploading}>
                    Import
                  </button>
                </form>
              </div>
            ) : null}

            {sourceMode === "upload" && mediaSrc ? (
              <video
                key={mediaSrc}
                ref={videoRef}
                className="video-stage-media"
                src={mediaSrc}
                controls
                muted
                playsInline
                preload="auto"
                onTimeUpdate={handleVideoTimeUpdate}
                onSeeking={handleVideoTimeUpdate}
                onSeeked={handleVideoTimeUpdate}
                onPlay={handleVideoTimeUpdate}
                onPause={handleVideoTimeUpdate}
                onEnded={handleVideoTimeUpdate}
                onLoadedMetadata={() => {
                  handleVideoTimeUpdate();
                  redrawOverlay();
                }}
              />
            ) : null}

            {sourceMode === "live-feed" ? (
              snapshot?.frame?.preview_jpeg_b64 ? (
                <img
                  ref={videoRef}
                  className="video-stage-media"
                  src={`data:image/jpeg;base64,${snapshot.frame.preview_jpeg_b64}`}
                  alt="Live RTSP frame preview"
                  onLoad={redrawOverlay}
                />
              ) : (
                <div className="empty-state">
                  <AppIcon name="radio" size={28} />
                  <p>
                    {isLiveConnected
                      ? "RTSP connected. Start detection to stream annotated frames."
                      : "Enter an RTSP stream URL below and click Connect."}
                  </p>
                </div>
              )
            ) : null}

            {sourceMode === "webcam" ? (
              <>
                <video
                  ref={webcam.videoRef}
                  className={`video-stage-media ${mirroredWebcam ? "mirrored" : ""}`}
                  muted
                  playsInline
                  style={{ display: webcam.cameraReady ? "block" : "none" }}
                />
                {!webcam.cameraReady ? (
                  <div className="empty-state">
                    <AppIcon name="camera" size={28} />
                    <p>Connect a local camera to preview and run Hybrid G detection.</p>
                  </div>
                ) : null}
              </>
            ) : null}

            <canvas ref={canvasRef} className="video-stage-canvas" />
          </div>

          {/* Contextual Source Action Bar */}
          <div className="studio-controls-bar">
            {sourceMode === "upload" ? (
              <>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <select
                    aria-label="Active recording"
                    className="select"
                    style={{ width: 220 }}
                    value={selectedRecordingId}
                    onChange={(e) => {
                      setSelectedRecordingId(e.target.value);
                      setCurrentDetections([]);
                      setDetectionsTimeline([]);
                      setSnapshot(null);
                      setSessionId(null);
                      setAnnotatedReady(false);
                      setPlaybackMode("original");
                      setPlaybackTime(0);
                      setVideoDuration(0);
                      stickyPrimaryTrackRef.current = null;
                    }}
                  >
                    <option value="">Select recording…</option>
                    {recordings.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.original_filename || r.filename || r.id}
                      </option>
                    ))}
                  </select>
                  {selectedRecordingId ? (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        setSelectedRecordingId("");
                        setSessionId(null);
                        setSnapshot(null);
                        setDetectionsTimeline([]);
                        setCurrentDetections([]);
                        setAnnotatedReady(false);
                        setPlaybackMode("original");
                      }}
                    >
                      New upload
                    </button>
                  ) : null}
                  <select
                    aria-label="Analysis FPS preset"
                    className="select"
                    style={{ width: 175, height: 32 }}
                    value={fpsPreset}
                    onChange={(e) => setFpsPreset(e.target.value)}
                  >
                    <option value="adaptive">Adaptive (10 FPS)</option>
                    <option value="5">Performance (5 FPS)</option>
                    <option value="10">Balanced (10 FPS)</option>
                    <option value="15">Detailed (15 FPS)</option>
                    <option value="30">Maximum (up to 30 FPS)</option>
                  </select>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  {isRunning ? (
                    <button type="button" className="btn btn-danger" onClick={handleStopAnalysis}>
                      <AppIcon name="square" size={14} />
                      <span>Stop analysis</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={!selectedRecordingId}
                      onClick={handleStartUploadAnalysis}
                    >
                      <AppIcon name="play" size={14} />
                      <span>Start analysis</span>
                    </button>
                  )}
                </div>
              </>
            ) : null}

            {sourceMode === "live-feed" ? (
              <>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flex: "1 1 280px" }}>
                  <input
                    id="liveFeedUrlInput"
                    className="input mono"
                    value={rtspUrl}
                    onChange={(e) => setRtspUrl(e.target.value)}
                    placeholder="rtsp://127.0.0.1:8554/classroom"
                    aria-label="RTSP stream URL"
                  />
                  <button
                    id="connectLiveFeedBtn"
                    type="button"
                    className="btn"
                    disabled={liveConnecting || isLiveConnected}
                    onClick={handleConnectRtsp}
                  >
                    {liveConnecting ? "Connecting…" : "Connect"}
                  </button>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  {isRunning ? (
                    <button type="button" className="btn btn-danger" onClick={handleStopRtsp}>
                      <AppIcon name="square" size={14} />
                      <span>Stop</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={!isLiveConnected}
                      onClick={handleStartRtsp}
                    >
                      <AppIcon name="play" size={14} />
                      <span>Start detection</span>
                    </button>
                  )}
                  <button
                    id="disconnectLiveFeedBtn"
                    type="button"
                    className="btn"
                    disabled={!isLiveConnected}
                    onClick={handleDisconnectRtsp}
                  >
                    Disconnect
                  </button>
                </div>
              </>
            ) : null}

            {sourceMode === "webcam" ? (
              <>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <select
                    className="select"
                    style={{ width: 210 }}
                    value={webcam.selectedDeviceId}
                    onChange={(e) => webcam.setSelectedDeviceId(e.target.value)}
                    aria-label="Camera device"
                  >
                    {webcam.devices.length === 0 ? (
                      <option value="">Default camera</option>
                    ) : (
                      webcam.devices.map((d, idx) => (
                        <option key={d.deviceId || idx} value={d.deviceId}>
                          {d.label || `Camera ${idx + 1}`}
                        </option>
                      ))
                    )}
                  </select>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setMirroredWebcam((m) => !m)}
                  >
                    {mirroredWebcam ? "Mirrored" : "Unmirrored"}
                  </button>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  {!webcam.cameraReady ? (
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => webcam.connectCamera()}
                    >
                      <AppIcon name="camera" size={14} />
                      <span>Connect camera</span>
                    </button>
                  ) : (
                    <>
                      {webcam.detecting ? (
                        <button
                          type="button"
                          className="btn btn-danger"
                          onClick={webcam.stopDetection}
                        >
                          <AppIcon name="square" size={14} />
                          <span>Stop AI</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-primary"
                          onClick={() => webcam.startDetection({ lecture_occurrence_id: lectureId || null })}
                        >
                          <AppIcon name="play" size={14} />
                          <span>Start AI</span>
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn"
                        onClick={webcam.disconnectCamera}
                      >
                        Disconnect
                      </button>
                    </>
                  )}
                </div>
              </>
            ) : null}
          </div>
        </section>

        {/* Compact Detection Inspector */}
        <aside className="inspector-col" aria-label="Detection overview">
          <div className="panel">
            <div className="panel-header">
              <span className="panel-title">
                <AppIcon name="activity" size={15} />
                <span>Detection overview</span>
              </span>
              <StatusBadge status={isRunning ? "running" : roleStatus} label={String(roleStatus)} />
            </div>
            <div className="panel-body">
              <div className="metric-row">
                <span style={{ color: "var(--text-secondary)" }}>People detected</span>
                <span className="mono">{activeDetections.length}</span>
              </div>
              <div className="metric-row">
                <span style={{ color: "var(--text-secondary)" }}>Teacher candidates</span>
                <span className="mono">
                  {sourceMode === "webcam"
                    ? webcam.telemetry?.candidate_count ?? 0
                    : activeDetections.filter((d) => isTeacherCandidateDet(d)).length}
                </span>
              </div>
              <div className="metric-row">
                <span style={{ color: "var(--text-secondary)" }}>Analysis progress</span>
                <span className="mono">
                  {snapshot?.lifecycle === "COMPLETED"
                    ? "100%"
                    : isRunning
                    ? `${Math.min(
                        100,
                        Math.round(
                          (snapshot?.progress ??
                            ((snapshot?.elapsed || 0) /
                              (snapshot?.duration || videoDuration || selectedRecording?.duration_seconds || 1))) *
                            100
                        )
                      )}%`
                    : snapshot?.performance?.frames_processed
                    ? `${snapshot.performance.frames_processed} frames`
                    : "—"}
                </span>
              </div>
              <div className="metric-row">
                <span style={{ color: "var(--text-secondary)" }}>Playback time</span>
                <span className="mono">
                  {sourceMode === "webcam"
                    ? formatDuration(webcam.telemetry?.status?.elapsed_seconds)
                    : sourceMode === "upload" && mediaSrc
                    ? `${formatDuration(playbackTime)} / ${formatDuration(
                        videoDuration || selectedRecording?.duration_seconds
                      )}`
                    : formatDuration(snapshot?.elapsed)}
                </span>
              </div>
              <div className="metric-row">
                <span style={{ color: "var(--text-secondary)" }}>Inference / Preview FPS</span>
                <span className="mono">
                  {sourceMode === "webcam"
                    ? `${webcam.telemetry?.status?.effective_fps?.toFixed?.(1) || "—"} / 5.0`
                    : `${snapshot?.performance?.inference_fps?.toFixed?.(1) || snapshot?.actual_processing_fps || "—"} / ${
                        snapshot?.source_fps || "native"
                      }`}
                </span>
              </div>
              <div className="metric-row">
                <span style={{ color: "var(--text-secondary)" }}>Camera health</span>
                <StatusBadge
                  status={snapshot?.frame?.camera_health || (webcam.cameraReady ? "healthy" : "unknown")}
                />
              </div>

              <div style={{ marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border-subtle)" }}>
                <div className="legend-grid">
                  <div className="legend-item">
                    <span className="legend-swatch" style={{ background: "#10B981" }} />
                    <span>Teacher ≥ 90%</span>
                  </div>
                  <div className="legend-item">
                    <span className="legend-swatch" style={{ background: "#F59E0B" }} />
                    <span>Teacher 70–89%</span>
                  </div>
                  <div className="legend-item">
                    <span className="legend-swatch" style={{ background: "#F43F5E" }} />
                    <span>Teacher &lt; 70%</span>
                  </div>
                  <div className="legend-item">
                    <span className="legend-swatch" style={{ background: "#64748B" }} />
                    <span>Secondary person</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <ReportExportBar
            sessionId={sessionId}
            annotatedReady={annotatedReady}
            exportingMp4={exportingMp4}
            onExportMp4={handleExportMp4}
          />
        </aside>
      </div>

      {/* Previous Analyses Drawer */}
      <Drawer
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        title="Previous Analyses"
        subtitle="Select a persisted session to inspect its detections and exports"
      >
        {sessions.length === 0 ? (
          <div className="empty-state">
            <AppIcon name="inbox" size={24} />
            <p>No analysis sessions recorded yet.</p>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {sessions.map((s) => (
              <button
                key={s.session_id || s.id}
                type="button"
                className="panel"
                style={{
                  padding: 12,
                  textAlign: "left",
                  cursor: "pointer",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                }}
                onClick={() => handleLoadPastSession(s)}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>
                    {s.source_mode || s.source_type || "Analysis"} ·{" "}
                    <span className="mono">{(s.session_id || s.id).slice(0, 8)}</span>
                  </div>
                  <div className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                    {formatDateTime(s.created_at || s.started_at)}
                  </div>
                </div>
                <StatusBadge status={s.lifecycle || "COMPLETED"} />
              </button>
            ))}
          </div>
        )}
      </Drawer>
    </>
  );
}
