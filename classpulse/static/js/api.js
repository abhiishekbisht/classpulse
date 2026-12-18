/**
 * Shared Fetch API service layer for ClassPulse 1.0.0.
 * Preserves all FastAPI endpoints and payload contracts.
 */

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

let memoryCsrfToken = "";

function readCsrfCookie() {
  if (typeof document === "undefined") return memoryCsrfToken;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("classpulse_csrf="));
  return match ? decodeURIComponent(match.split("=")[1] || "") : memoryCsrfToken;
}

export function setCsrfToken(token) {
  if (token) memoryCsrfToken = token;
}

async function request(url, options = {}) {
  const { body, headers = {}, ...rest } = options;
  const method = String(rest.method || "GET").toUpperCase();
  const isFormData = typeof FormData !== "undefined" && body instanceof FormData;
  const isBlob = typeof Blob !== "undefined" && body instanceof Blob;

  const finalHeaders = { ...headers };
  if (body && !isFormData && !isBlob && !finalHeaders["Content-Type"]) {
    finalHeaders["Content-Type"] = "application/json";
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && !finalHeaders["X-CSRF-Token"]) {
    const csrf = readCsrfCookie();
    if (csrf) finalHeaders["X-CSRF-Token"] = csrf;
  }

  const response = await fetch(url, {
    credentials: "same-origin",
    ...rest,
    headers: finalHeaders,
    body:
      body && !isFormData && !isBlob && typeof body !== "string"
        ? JSON.stringify(body)
        : body,
  });

  const contentType = response.headers.get("content-type") || "";
  let payload = null;
  if (contentType.includes("application/json")) {
    payload = await response.json().catch(() => null);
  } else {
    payload = await response.text().catch(() => "");
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    if (payload && typeof payload === "object") {
      const raw = payload.detail ?? payload.message;
      if (Array.isArray(raw)) {
        detail = raw
          .map((item) => {
            if (typeof item === "string") return item;
            if (item && typeof item === "object") {
              const loc = Array.isArray(item.loc)
                ? item.loc.filter((p) => p !== "body").join(".")
                : "";
              return loc ? `${loc}: ${item.msg || "Invalid value"}` : item.msg || JSON.stringify(item);
            }
            return String(item);
          })
          .join(" · ");
      } else if (raw && typeof raw === "object") {
        detail = raw.message || raw.msg || JSON.stringify(raw);
      } else if (raw) {
        detail = String(raw);
      }
    } else if (typeof payload === "string" && payload.trim()) {
      detail = payload;
    }
    throw new ApiError(detail, response.status, payload);
  }

  return payload;
}

export const api = {
  // Health
  health: () => request("/api/health"),

  // Auth & MFA
  ensureCsrf: async () => {
    const res = await request("/api/auth/csrf");
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res?.csrf_token || "";
  },
  me: async () => {
    const res = await request("/api/auth/me");
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  login: async (admin_id, password) => {
    await api.ensureCsrf();
    const res = await request("/api/auth/login", {
      method: "POST",
      body: { admin_id, password },
    });
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  logout: () => request("/api/auth/logout", { method: "POST" }),
  reauth: async (password, mfa_code = null) => {
    const res = await request("/api/auth/reauth", {
      method: "POST",
      body: { password, mfa_code },
    });
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  changePassword: async (current_password, new_password) => {
    const res = await request("/api/auth/change-password", {
      method: "POST",
      body: { current_password, new_password },
    });
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  mfaEnroll: () => request("/api/auth/mfa/enroll", { method: "POST" }),
  mfaVerify: async (code) => {
    const res = await request("/api/auth/mfa/verify", {
      method: "POST",
      body: { code },
    });
    if (res?.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },

  // Super Admin Users & Audit Logs
  listAdminUsers: () => request("/api/admin/users"),
  createAdminUser: (payload) =>
    request("/api/admin/users", { method: "POST", body: payload }),
  updateAdminUser: (id, payload) =>
    request(`/api/admin/users/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: payload,
    }),
  resetAdminPassword: (id, temporary_password) =>
    request(`/api/admin/users/${encodeURIComponent(id)}/reset-password`, {
      method: "POST",
      body: { temporary_password },
    }),
  revokeAdminSessions: (id) =>
    request(`/api/admin/users/${encodeURIComponent(id)}/revoke-sessions`, {
      method: "POST",
    }),
  listAuditLogs: (limit = 100) =>
    request(`/api/admin/audit-logs?limit=${encodeURIComponent(limit)}`),

  // Studio Workspace Persistence
  getStudioWorkspace: () => request("/api/studio/workspace"),
  saveStudioWorkspace: (payload) =>
    request("/api/studio/workspace", { method: "PUT", body: payload }),

  // Recordings
  listRecordings: () => request("/api/recordings"),
  getRecording: (id) => request(`/api/recordings/${encodeURIComponent(id)}`),
  uploadRecording: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/recordings/upload", { method: "POST", body: fd });
  },
  importFolder: (folder_path, fps = 5) =>
    request("/api/recordings/import-folder", {
      method: "POST",
      body: { folder_path, fps: Number(fps) || 5 },
    }),
  validateRecording: (id) =>
    request(`/api/recordings/${encodeURIComponent(id)}/validate`, { method: "POST" }),
  recordingMediaUrl: (id) => `/api/recordings/${encodeURIComponent(id)}/media`,

  // Monitor / Uploaded Video Inference
  getActiveMonitor: () => request("/api/monitor"),
  startMonitor: ({
    recording_id,
    mode = "live",
    fps_preset = "adaptive",
    device = "mps",
    lecture_occurrence_id = null,
    recording_offset_seconds = 0,
  }) =>
    request("/api/monitor", {
      method: "POST",
      body: {
        recording_id,
        mode,
        fps_preset,
        device,
        lecture_occurrence_id: lecture_occurrence_id || null,
        recording_offset_seconds: Number(recording_offset_seconds) || 0,
      },
    }),
  stopMonitor: (id) =>
    request(id ? `/api/monitor/${encodeURIComponent(id)}/stop` : "/api/monitor/stop", {
      method: "POST",
    }),
  getMonitorStatus: (id) => request(`/api/monitor/${encodeURIComponent(id)}`),
  getMonitorDetections: (id, query = {}) => request(`/api/monitor/${encodeURIComponent(id)}/detections?${new URLSearchParams(query)}`),
  exportAnnotatedMp4: (id) =>
    request(`/api/monitor/${encodeURIComponent(id)}/export-annotated-mp4`, {
      method: "POST",
    }),
  annotatedMp4Url: (id) => `/api/monitor/${encodeURIComponent(id)}/annotated-mp4`,
  getAnalysisReport: (id) => request(`/api/monitor/${encodeURIComponent(id)}/report`),
  analysisReportUrl: (id, ext = "pdf") =>
    `/api/monitor/${encodeURIComponent(id)}/report.${ext}`,
  evidenceUrl: (id, filename) =>
    `/api/monitor/${encodeURIComponent(id)}/evidence/${encodeURIComponent(filename)}`,
  streamUrl: (id) => `/api/monitor/${encodeURIComponent(id)}/stream`,
  listSessions: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/api/sessions${qs ? `?${qs}` : ""}`);
  },

  // Live Feed (RTSP)
  getLiveFeedStatus: () => request("/api/live-feed/status"),
  connectLiveFeed: (stream_url) =>
    request("/api/live-feed/connect", { method: "POST", body: { stream_url } }),
  startLiveFeed: ({ stream_url = null, mode = "live", lecture_occurrence_id = null }) =>
    request("/api/live-feed/start", {
      method: "POST",
      body: {
        stream_url: stream_url || null,
        mode,
        lecture_occurrence_id: lecture_occurrence_id || null,
      },
    }),
  stopLiveFeed: (id) =>
    request(`/api/live-feed/${encodeURIComponent(id)}/stop`, { method: "POST" }),
  disconnectLiveFeed: () =>
    request("/api/live-feed/disconnect", { method: "POST" }),

  // Webcam
  startWebcam: ({ camera_label = null, lecture_occurrence_id = null } = {}) =>
    request("/api/webcam/start", {
      method: "POST",
      body: {
        camera_label: camera_label || null,
        lecture_occurrence_id: lecture_occurrence_id || null,
      },
    }),
  sendWebcamFrame: (id, seq, clientTs, jpegBlob) =>
    request(
      `/api/webcam/${encodeURIComponent(id)}/frame?seq=${encodeURIComponent(
        seq
      )}&client_ts=${encodeURIComponent(clientTs.toFixed(3))}`,
      {
        method: "POST",
        headers: { "Content-Type": "image/jpeg" },
        body: jpegBlob,
      }
    ),
  stopWebcam: (id) =>
    request(`/api/webcam/${encodeURIComponent(id)}/stop`, { method: "POST" }),

  // Classrooms & Calibration
  listClassrooms: () => request("/api/classrooms"),
  createClassroom: (payload) =>
    request("/api/classrooms", { method: "POST", body: payload }),
  updateClassroom: (id, payload) =>
    request(`/api/classrooms/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: payload,
    }),
  deleteClassroom: (id) =>
    request(`/api/classrooms/${encodeURIComponent(id)}`, { method: "DELETE" }),
  saveCalibration: (id, { teaching_zone, entrance_zone }) =>
    request(`/api/classrooms/${encodeURIComponent(id)}/calibration`, {
      method: "PUT",
      body: { teaching_zone, entrance_zone },
    }),
  classroomTemplateUrl: (ext = "xlsx") => `/api/classrooms/import/template.${ext}`,
  previewClassroomImport: (file, allowUpdate = false) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("allow_update", String(Boolean(allowUpdate)));
    return request("/api/classrooms/import/preview", { method: "POST", body: fd });
  },
  confirmClassroomImport: (rows, allowUpdate = false) =>
    request("/api/classrooms/import/confirm", {
      method: "POST",
      body: { rows, allow_update: Boolean(allowUpdate) },
    }),

  // Timetable & Occurrences
  getMonitoringPolicy: () => request("/api/timetable/policy"),
  saveMonitoringPolicy: (body) => request("/api/timetable/policy", { method: "PUT", body }),
  listSchedules: (classroomId = "") =>
    request(
      `/api/timetable/schedules${
        classroomId ? `?classroom_id=${encodeURIComponent(classroomId)}` : ""
      }`
    ),
  createSchedule: (payload) =>
    request("/api/timetable/schedules", { method: "POST", body: payload }),
  deleteSchedule: (id) =>
    request(`/api/timetable/schedules/${encodeURIComponent(id)}`, { method: "DELETE" }),
  listOccurrences: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
    });
    const qs = q.toString();
    return request(`/api/timetable/occurrences${qs ? `?${qs}` : ""}`);
  },
  createOccurrence: (payload) =>
    request("/api/timetable/occurrences", { method: "POST", body: payload }),
  deleteOccurrence: (id) =>
    request(`/api/timetable/occurrences/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  getOccurrenceStatus: (id) =>
    request(`/api/timetable/occurrences/${encodeURIComponent(id)}/status`),
  finalizeOccurrence: (id) =>
    request(`/api/timetable/occurrences/${encodeURIComponent(id)}/finalize`, {
      method: "POST",
    }),
  timetableTemplateUrl: (ext = "xlsx") => `/api/timetable/import/template.${ext}`,
  previewTimetableImport: (file, defaultRoomCode = "") => {
    const fd = new FormData();
    fd.append("file", file);
    if (defaultRoomCode) fd.append("default_room_code", defaultRoomCode);
    return request("/api/timetable/import/preview", { method: "POST", body: fd });
  },
  confirmTimetableImport: (file, defaultRoomCode = "") => {
    const fd = new FormData();
    fd.append("file", file);
    if (defaultRoomCode) fd.append("default_room_code", defaultRoomCode);
    return request("/api/timetable/import/confirm", { method: "POST", body: fd });
  },

  // Exception Reports, History & Notifications
  listExceptionReports: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
    });
    const qs = q.toString();
    return request(`/api/exception-reports${qs ? `?${qs}` : ""}`);
  },
  getExceptionReport: (id) =>
    request(`/api/exception-reports/${encodeURIComponent(id)}`),
  reviewExceptionReport: (id, { decision, notes = "" }) =>
    request(`/api/exception-reports/${encodeURIComponent(id)}/review`, {
      method: "POST",
      body: { review_status: decision, review_note: notes || "" },
    }),
  exceptionReportDownloadUrl: (id, ext = "pdf") =>
    `/api/exception-reports/${encodeURIComponent(id)}/download.${ext}`,
  listLectureHistory: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
    });
    const qs = q.toString();
    return request(`/api/lecture-history${qs ? `?${qs}` : ""}`);
  },
  consolidatedHistoryUrl: (params = {}, ext = "pdf") => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
    });
    const qs = q.toString();
    return `/api/lecture-history/consolidated.${ext}${qs ? `?${qs}` : ""}`;
  },
  listNotifications: () => request("/api/notifications"),
};
