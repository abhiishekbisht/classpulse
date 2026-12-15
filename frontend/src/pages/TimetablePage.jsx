import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AppIcon } from "../components/AppIcon";
import { Dialog, Drawer } from "../components/Drawer";
import { StatusBadge, formatDuration, formatTime } from "../components/StatusBadge";
import { useFeedback } from "../components/FeedbackProvider";
import { api } from "../services/api";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function isoDate(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function effectiveOccurrenceStatus(occ, fallback = "upcoming") {
  const raw = occ?.status || fallback;
  if (raw === "upcoming" || raw === "scheduled") {
    const now = Date.now();
    const start = occ?.scheduled_start_at ? Date.parse(occ.scheduled_start_at) : NaN;
    const end = occ?.scheduled_end_at ? Date.parse(occ.scheduled_end_at) : NaN;
    if (Number.isFinite(end) && now > end) return "past_unmonitored";
    if (Number.isFinite(start) && Number.isFinite(end) && now >= start && now <= end) {
      return "active_window";
    }
  }
  return raw;
}

function startOfWeek(d) {
  const copy = new Date(d);
  const day = copy.getDay();
  const diff = copy.getDate() - day + (day === 0 ? -6 : 1);
  copy.setDate(diff);
  copy.setHours(0, 0, 0, 0);
  return copy;
}

export function TimetablePage() {
  const { classroomId: routeClassroomId } = useParams();
  const navigate = useNavigate();
  const { confirm, toast } = useFeedback();

  const [classrooms, setClassrooms] = useState([]);
  const [selectedClassroom, setSelectedClassroom] = useState(routeClassroomId || "");
  const [schedules, setSchedules] = useState([]);
  const [occurrences, setOccurrences] = useState([]);
  const [viewMode, setViewMode] = useState(() =>
    typeof window !== "undefined" && window.innerWidth < 768 ? "agenda" : "week"
  );
  const [anchorDate, setAnchorDate] = useState(() => new Date());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  // Selected lecture detail drawer
  const [selectedOcc, setSelectedOcc] = useState(null);
  const [occStatus, setOccStatus] = useState(null);

  // Add lecture dialog
  const [addOpen, setAddOpen] = useState(false);
  const [lectureKind, setLectureKind] = useState("occurrence"); // occurrence | recurring
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState(null);
  const [form, setForm] = useState({
    classroom_id: "",
    subject: "",
    assigned_faculty: "",
    occurrence_date: isoDate(new Date()),
    day_of_week: 0,
    start_time: "09:00",
    end_time: "10:00",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata",
  });

  // Import dialog
  const [importOpen, setImportOpen] = useState(false);
  const [importFile, setImportFile] = useState(null);
  const [importPreview, setImportPreview] = useState(null);
  const [importResult, setImportResult] = useState(null);
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    setSelectedClassroom(routeClassroomId || "");
  }, [routeClassroomId]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [clsRes, schRes, occRes] = await Promise.all([
        api.listClassrooms().catch(() => ({ classrooms: [] })),
        api.listSchedules(selectedClassroom).catch(() => ({ schedules: [] })),
        api.listOccurrences(selectedClassroom ? { classroom_id: selectedClassroom } : {}),
      ]);
      const clsList = Array.isArray(clsRes) ? clsRes : clsRes?.classrooms || [];
      setClassrooms(clsList);
      setSchedules(Array.isArray(schRes) ? schRes : schRes?.schedules || []);
      setOccurrences(Array.isArray(occRes) ? occRes : occRes?.occurrences || []);
      if (!form.classroom_id && clsList[0]?.id) {
        setForm((f) => ({ ...f, classroom_id: selectedClassroom || clsList[0].id }));
      }
      setError(null);
    } catch (err) {
      setError(err.message || "Failed to load timetable.");
    } finally {
      setLoading(false);
    }
  }, [selectedClassroom]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const weekDays = useMemo(() => {
    const start = startOfWeek(anchorDate);
    return Array.from({ length: 7 }, (_, i) => {
      const d = new Date(start);
      d.setDate(start.getDate() + i);
      return { date: isoDate(d), label: DAYS[i], short: `${DAYS[i].slice(0, 3)} ${d.getDate()}` };
    });
  }, [anchorDate]);

  const openOccDetails = async (occ) => {
    setSelectedOcc(occ);
    setOccStatus(null);
    try {
      const st = await api.getOccurrenceStatus(occ.id);
      setOccStatus(st);
    } catch {
      // ignore if status endpoint unavailable
    }
  };

  const handleFinalize = async () => {
    if (!selectedOcc) return;
    try {
      const res = await api.finalizeOccurrence(selectedOcc.id);
      setOccStatus(res);
      setNotice("Lecture finalized.");
      await loadData();
    } catch (err) {
      setError(err.message || "Finalize failed.");
    }
  };

  const handleDeleteOcc = async (id) => {
    await confirm({
      title: "Delete lecture occurrence?",
      description: "This removes the scheduled lecture occurrence from the active timetable.",
      impact:
        "If this occurrence already has generated exception reports or saved evidence, deletion may be blocked or preserved separately without cascade-deleting historical reports.",
      confirmLabel: "Delete Occurrence",
      danger: true,
      onConfirm: async () => {
        await api.deleteOccurrence(id);
        setSelectedOcc(null);
        toast("Lecture occurrence deleted.", "success");
        await loadData();
      },
    });
  };

  const handleDeleteSchedule = async (id) => {
    await confirm({
      title: "Delete recurring schedule?",
      description: "This removes the recurring weekly schedule rule from the timetable.",
      impact:
        "Future automatic occurrence generation for this rule will stop. Completed historical reports and evidence remain preserved.",
      confirmLabel: "Delete Schedule",
      danger: true,
      onConfirm: async () => {
        await api.deleteSchedule(id);
        toast("Recurring schedule deleted.", "success");
        await loadData();
      },
    });
  };

  const handleCreateLecture = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setFormError(null);
    setError(null);
    if (form.end_time <= form.start_time) {
      setFormError("End time must be after start time.");
      return;
    }
    if (lectureKind === "occurrence") {
      const endMs = Date.parse(`${form.occurrence_date}T${form.end_time}`);
      if (Number.isFinite(endMs) && endMs <= Date.now()) {
        setFormError("Cannot schedule a dated lecture in the past (end time has already passed).");
        return;
      }
    }
    setSubmitting(true);
    try {
      if (lectureKind === "occurrence") {
        await api.createSchedule({
          classroom_id: form.classroom_id,
          subject: form.subject.trim(),
          assigned_faculty: form.assigned_faculty.trim(),
          schedule_kind: "dated",
          schedule_date: form.occurrence_date,
          start_time: form.start_time,
          end_time: form.end_time,
          timezone: form.timezone,
        });
        setNotice(`Scheduled ${form.subject} on ${form.occurrence_date}.`);
      } else {
        await api.createSchedule({
          classroom_id: form.classroom_id,
          subject: form.subject.trim(),
          assigned_faculty: form.assigned_faculty.trim(),
          schedule_kind: "recurring",
          day_of_week: Number(form.day_of_week),
          start_time: form.start_time,
          end_time: form.end_time,
          timezone: form.timezone,
        });
        setNotice(`Created recurring schedule for ${form.subject}.`);
      }
      setAddOpen(false);
      await loadData();
    } catch (err) {
      setFormError(err.message || "Unable to create lecture (check for overlap).");
    } finally {
      setSubmitting(false);
    }
  };

  const handlePreviewImport = async () => {
    if (!importFile) return;
    setImporting(true);
    setError(null);
    try {
      const res = await api.previewTimetableImport(importFile, selectedClassroom);
      setImportPreview(res);
      setImportResult(null);
    } catch (err) {
      setError(err.message || "Timetable import preview failed.");
    } finally {
      setImporting(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!importPreview?.rows) return;
    setImporting(true);
    setError(null);
    try {
      const res = await api.confirmTimetableImport(importFile, selectedClassroom);
      setImportResult(res);
      setImportPreview(null);
      await loadData();
    } catch (err) {
      setError(err.message || "Timetable import confirmation failed.");
    } finally {
      setImporting(false);
    }
  };

  const shiftDate = (deltaDays) => {
    const d = new Date(anchorDate);
    d.setDate(d.getDate() + deltaDays);
    setAnchorDate(d);
  };

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1 className="page-title">Timetable</h1>
          <p className="page-subtitle">
            Schedule dated lectures and recurring timetables with overlap checks and automatic monitoring.
          </p>
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn"
            onClick={() => {
              setImportPreview(null);
              setImportResult(null);
              setImportOpen(true);
            }}
          >
            <AppIcon name="file-spreadsheet" size={15} />
            <span>Import XLSX/CSV</span>
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setAddOpen(true)}>
            <AppIcon name="plus" size={15} />
            <span>Schedule lecture</span>
          </button>
        </div>
      </div>

      {error ? (
        <div className="alert-banner error" role="alert">
          <AppIcon name="alert-circle" size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      {notice ? (
        <div className="alert-banner success">
          <AppIcon name="check-circle-2" size={16} />
          <span>{notice}</span>
        </div>
      ) : null}

      {/* Filter & Navigation Toolbar */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
        <select
          className="select"
          style={{ width: 220 }}
          value={selectedClassroom}
          onChange={(e) => {
            const val = e.target.value;
            setSelectedClassroom(val);
            navigate(val ? `/timetable/${encodeURIComponent(val)}` : "/timetable");
          }}
          aria-label="Filter by classroom"
        >
          <option value="">All classrooms</option>
          {classrooms.map((c) => (
            <option key={c.id} value={c.id}>
              {c.room_code} · {c.department || "Room"}
            </option>
          ))}
        </select>

        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => shiftDate(viewMode === "week" ? -7 : -1)}
            aria-label="Previous"
          >
            <AppIcon name="chevron-left" size={14} />
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setAnchorDate(new Date())}>
            Today
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => shiftDate(viewMode === "week" ? 7 : 1)}
            aria-label="Next"
          >
            <AppIcon name="chevron-right" size={14} />
          </button>
        </div>

        <div style={{ display: "flex", gap: 6, marginLeft: "auto" }}>
          <button
            type="button"
            className={`btn btn-sm ${viewMode === "week" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("week")}
          >
            Week
          </button>
          <button
            type="button"
            className={`btn btn-sm ${viewMode === "agenda" ? "btn-primary" : ""}`}
            onClick={() => setViewMode("agenda")}
          >
            Agenda
          </button>
        </div>
      </div>

      {/* Weekly Grid View */}
      {viewMode === "week" ? (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(7, minmax(150px, 1fr))",
            gap: 8,
            overflowX: "auto",
            paddingBottom: 4,
          }}
        >
          {weekDays.map((day) => {
            const dayOccs = occurrences.filter((o) => o.occurrence_date === day.date);
            return (
              <div
                key={day.date}
                className="panel"
                style={{ minHeight: 220, display: "flex", flexDirection: "column" }}
              >
                <div
                  style={{
                    padding: "8px 10px",
                    borderBottom: "1px solid var(--border-subtle)",
                    background: day.date === isoDate(new Date()) ? "var(--accent-subtle)" : "var(--bg-elevated)",
                    fontSize: 12,
                    fontWeight: 600,
                  }}
                >
                  {day.short}
                </div>
                <div style={{ padding: 8, display: "flex", flexDirection: "column", gap: 6, flex: 1 }}>
                  {dayOccs.length === 0 ? (
                    <span style={{ fontSize: 11, color: "var(--text-muted)" }}>No lectures</span>
                  ) : (
                    dayOccs.map((occ) => (
                      <button
                        key={occ.id}
                        type="button"
                        onClick={() => openOccDetails(occ)}
                        style={{
                          textAlign: "left",
                          padding: 8,
                          borderRadius: "var(--radius-sm)",
                          border: "1px solid var(--border-subtle)",
                          background: "var(--bg-inset)",
                          cursor: "pointer",
                          display: "flex",
                          flexDirection: "column",
                          gap: 3,
                        }}
                      >
                        <strong style={{ fontSize: 12 }}>{occ.subject}</strong>
                        <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                          {occ.room_code || "Room"} · {formatTime(occ.scheduled_start_at)}
                        </span>
                        <StatusBadge status={effectiveOccurrenceStatus(occ)} />
                      </button>
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        /* Agenda / Mobile List View */
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Time</th>
                <th>Subject</th>
                <th>Classroom</th>
                <th>Faculty (Metadata)</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", padding: 24 }}>
                    Loading schedule…
                  </td>
                </tr>
              ) : occurrences.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", padding: 24, color: "var(--text-secondary)" }}>
                    No scheduled lectures found.
                  </td>
                </tr>
              ) : (
                occurrences.map((occ) => (
                  <tr
                    key={occ.id}
                    style={{ cursor: "pointer" }}
                    onClick={() => openOccDetails(occ)}
                  >
                    <td className="mono">{occ.occurrence_date}</td>
                    <td className="mono">
                      {formatTime(occ.scheduled_start_at)} – {formatTime(occ.scheduled_end_at)}
                    </td>
                    <td>
                      <strong>{occ.subject}</strong>
                    </td>
                    <td className="mono">{occ.room_code || occ.classroom_id}</td>
                    <td>{occ.assigned_faculty || "—"}</td>
                    <td>
                      <StatusBadge status={effectiveOccurrenceStatus(occ)} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Recurring Schedules Summary (recurring rules only) */}
      {schedules.filter((s) => s.schedule_kind === "recurring").length > 0 ? (
        <section className="panel">
          <div className="panel-header">
            <span className="panel-title">
              <AppIcon name="repeat" size={15} />
              <span>
                Recurring weekly rules (
                {schedules.filter((s) => s.schedule_kind === "recurring").length})
              </span>
            </span>
          </div>
          <div className="table-wrap" style={{ border: "none", borderRadius: 0 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Day</th>
                  <th>Window</th>
                  <th>Subject</th>
                  <th>Faculty</th>
                  <th style={{ textAlign: "right" }}>Action</th>
                </tr>
              </thead>
              <tbody>
                {schedules
                  .filter((s) => s.schedule_kind === "recurring")
                  .map((s) => (
                    <tr key={s.id}>
                      <td>{DAYS[s.day_of_week] ?? (s.day_of_week || s.day || "—")}</td>
                      <td className="mono">
                        {s.start_time} – {s.end_time}
                      </td>
                      <td>{s.subject}</td>
                      <td>{s.assigned_faculty}</td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={() => handleDeleteSchedule(s.id)}
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {/* Lecture Detail Drawer */}
      <Drawer
        open={Boolean(selectedOcc)}
        onClose={() => setSelectedOcc(null)}
        title={selectedOcc?.subject || "Lecture details"}
        subtitle={`${selectedOcc?.room_code || ""} · ${selectedOcc?.occurrence_date || ""}`}
        footer={
          selectedOcc ? (
            <>
              <button
                type="button"
                className="btn btn-danger"
                onClick={() => handleDeleteOcc(selectedOcc.id)}
              >
                Delete
              </button>
              <button type="button" className="btn btn-primary" onClick={handleFinalize}>
                Finalize lecture
              </button>
            </>
          ) : null
        }
      >
        {selectedOcc ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 13 }}>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Status</span>
              <StatusBadge status={effectiveOccurrenceStatus(occStatus || selectedOcc)} />
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Assigned faculty (metadata)</span>
              <span>{selectedOcc.assigned_faculty || "—"}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Scheduled start</span>
              <span className="mono">{formatTime(selectedOcc.scheduled_start_at)}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Scheduled end</span>
              <span className="mono">{formatTime(selectedOcc.scheduled_end_at)}</span>
            </div>
            {occStatus ? (
              <>
                <div className="metric-row">
                  <span style={{ color: "var(--text-secondary)" }}>Observed arrival</span>
                  <span className="mono">{formatTime(occStatus.observed_arrival_at)}</span>
                </div>
                <div className="metric-row">
                  <span style={{ color: "var(--text-secondary)" }}>Supported presence</span>
                  <span className="mono">{formatDuration(occStatus.present_seconds)}</span>
                </div>
                <div className="metric-row">
                  <span style={{ color: "var(--text-secondary)" }}>75% Criterion</span>
                  <StatusBadge status={occStatus.criterion_75_status || "PENDING"} />
                </div>
              </>
            ) : null}
          </div>
        ) : null}
      </Drawer>

      {/* Schedule Lecture Dialog */}
      <Dialog
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Schedule lecture"
        subtitle="Create a dated occurrence or recurring weekly slot"
        footer={
          <>
            <button type="button" className="btn" onClick={() => setAddOpen(false)}>
              Cancel
            </button>
            <button
              type="submit"
              form="lecture-form"
              className="btn btn-primary"
              disabled={submitting}
            >
              {submitting ? "Saving…" : "Save lecture"}
            </button>
          </>
        }
      >
        <form
          id="lecture-form"
          onSubmit={handleCreateLecture}
          style={{ display: "flex", flexDirection: "column", gap: 12 }}
        >
          {formError ? (
            <div className="alert-banner error" role="alert">
              <AppIcon name="alert-circle" size={16} />
              <span>{formError}</span>
            </div>
          ) : null}
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className={`btn btn-sm ${lectureKind === "occurrence" ? "btn-primary" : ""}`}
              onClick={() => setLectureKind("occurrence")}
            >
              Dated lecture
            </button>
            <button
              type="button"
              className={`btn btn-sm ${lectureKind === "recurring" ? "btn-primary" : ""}`}
              onClick={() => setLectureKind("recurring")}
            >
              Recurring weekly
            </button>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="lec-room">
              Classroom *
            </label>
            <select
              id="lec-room"
              className="select"
              required
              value={form.classroom_id}
              onChange={(e) => setForm({ ...form, classroom_id: e.target.value })}
            >
              <option value="">Select classroom…</option>
              {classrooms.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.room_code} · {c.department || ""}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="lec-subj">
              Subject *
            </label>
            <input
              id="lec-subj"
              className="input"
              required
              placeholder="e.g. Computer Vision"
              value={form.subject}
              onChange={(e) => setForm({ ...form, subject: e.target.value })}
            />
          </div>

          <div className="field">
            <label className="field-label" htmlFor="lec-fac">
              Assigned faculty (metadata) *
            </label>
            <input
              id="lec-fac"
              className="input"
              required
              placeholder="e.g. Prof. A. Sharma"
              value={form.assigned_faculty}
              onChange={(e) => setForm({ ...form, assigned_faculty: e.target.value })}
            />
          </div>

          {lectureKind === "occurrence" ? (
            <div className="field">
              <label className="field-label" htmlFor="lec-date">
                Date *
              </label>
              <input
                id="lec-date"
                type="date"
                className="input mono"
                required
                value={form.occurrence_date}
                onChange={(e) => setForm({ ...form, occurrence_date: e.target.value })}
              />
            </div>
          ) : (
            <div className="field">
              <label className="field-label" htmlFor="lec-dow">
                Day of week *
              </label>
              <select
                id="lec-dow"
                className="select"
                value={form.day_of_week}
                onChange={(e) => setForm({ ...form, day_of_week: Number(e.target.value) })}
              >
                {DAYS.map((d, i) => (
                  <option key={d} value={i}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div className="field">
              <label className="field-label" htmlFor="lec-start">
                Start time *
              </label>
              <input
                id="lec-start"
                type="time"
                className="input mono"
                required
                value={form.start_time}
                onChange={(e) => setForm({ ...form, start_time: e.target.value })}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="lec-end">
                End time *
              </label>
              <input
                id="lec-end"
                type="time"
                className="input mono"
                required
                value={form.end_time}
                onChange={(e) => setForm({ ...form, end_time: e.target.value })}
              />
            </div>
          </div>
        </form>
      </Dialog>

      {/* Bulk Timetable Import Dialog */}
      <Dialog
        open={importOpen}
        onClose={() => setImportOpen(false)}
        title="Bulk import timetable (XLSX / CSV)"
        subtitle="Supports row-based schedules and weekly grid layouts"
        maxWidth="680px"
        footer={
          <>
            <button type="button" className="btn" onClick={() => setImportOpen(false)}>
              Close
            </button>
            {importPreview ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={importing}
                onClick={handleConfirmImport}
              >
                {importing ? "Importing…" : "Confirm import"}
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary"
                disabled={!importFile || importing}
                onClick={handlePreviewImport}
              >
                {importing ? "Validating…" : "Preview import"}
              </button>
            )}
          </>
        }
      >
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <a className="btn btn-sm" href={api.timetableTemplateUrl("csv")} download>
            <AppIcon name="download" size={13} />
            <span>CSV template</span>
          </a>
          <a className="btn btn-sm" href={api.timetableTemplateUrl("xlsx")} download>
            <AppIcon name="download" size={13} />
            <span>XLSX template</span>
          </a>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="tt-import-file">
            Spreadsheet file (.xlsx or .csv)
          </label>
          <input
            id="tt-import-file"
            type="file"
            accept=".xlsx,.csv"
            className="input"
            style={{ paddingTop: 6 }}
            onChange={(e) => {
              setImportFile(e.target.files?.[0] || null);
              setImportPreview(null);
            }}
          />
        </div>

        {importPreview ? (
          <div className="table-wrap" style={{ maxHeight: 260 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Room</th>
                  <th>Subject</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {(importPreview.rows || []).map((r, i) => (
                  <tr key={i}>
                    <td className="mono">{r.row_number || i + 1}</td>
                    <td className="mono">{r.room_code || "—"}</td>
                    <td>{r.subject || "—"}</td>
                    <td>
                      {r.errors && r.errors.length > 0 ? (
                        <StatusBadge status="error" label={r.errors.join("; ")} />
                      ) : (
                        <StatusBadge status="ready" label={r.action || "valid"} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}

        {importResult ? (
          <div className="alert-banner success">
            <AppIcon name="check-circle-2" size={16} />
            <span className="mono">
              Created: {importResult.created ?? 0} · Skipped: {importResult.skipped ?? 0} ·
              Failed: {importResult.failed ?? 0}
            </span>
          </div>
        ) : null}
      </Dialog>
    </>
  );
}
