import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { AppIcon } from "../components/AppIcon";
import { Drawer } from "../components/Drawer";
import { StatusBadge, formatDateTime, formatDuration, formatTime } from "../components/StatusBadge";
import { api } from "../services/api";

export function ReportsPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { id: routeItemId } = useParams();

  const isHistoryRoute =
    location.pathname.startsWith("/reports/history") ||
    location.pathname.startsWith("/lectures/");
  const [tab, setTab] = useState(isHistoryRoute ? "history" : "exceptions");

  useEffect(() => {
    setTab(isHistoryRoute ? "history" : "exceptions");
  }, [isHistoryRoute]);

  const [classrooms, setClassrooms] = useState([]);
  const [reports, setReports] = useState([]);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  // Filters
  const [dateFilter, setDateFilter] = useState("");
  const [classroomFilter, setClassroomFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // Detail Drawers
  const [selectedReport, setSelectedReport] = useState(null);
  const [reviewNotes, setReviewNotes] = useState("");
  const [reviewing, setReviewing] = useState(false);

  const [selectedLecture, setSelectedLecture] = useState(null);
  const [lectureStatus, setLectureStatus] = useState(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const params = {
        date: dateFilter || undefined,
        classroom_id: classroomFilter || undefined,
        status: statusFilter || undefined,
      };
      const [clsRes, repRes, histRes] = await Promise.all([
        api.listClassrooms().catch(() => ({ classrooms: [] })),
        api.listExceptionReports(params).catch(() => ({ reports: [] })),
        api.listLectureHistory(params).catch(() => ({ lectures: [] })),
      ]);
      setClassrooms(Array.isArray(clsRes) ? clsRes : clsRes?.classrooms || []);
      setReports(Array.isArray(repRes) ? repRes : repRes?.reports || repRes?.items || []);
      setHistory(Array.isArray(histRes) ? histRes : histRes?.lectures || histRes?.items || []);
      setError(null);
    } catch (err) {
      setError(err.message || "Failed to load reports.");
    } finally {
      setLoading(false);
    }
  }, [dateFilter, classroomFilter, statusFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Open detail drawer from URL param (/reports/:id or /lectures/:id)
  useEffect(() => {
    if (!routeItemId) return;
    if (location.pathname.startsWith("/lectures/")) {
      api
        .getOccurrenceStatus(routeItemId)
        .then((st) => {
          setSelectedLecture(st);
          setLectureStatus(st);
        })
        .catch(() => {});
    } else if (location.pathname.startsWith("/reports/") && routeItemId !== "history") {
      api
        .getExceptionReport(routeItemId)
        .then((r) => {
          setSelectedReport(r);
          setReviewNotes(r.review_notes || "");
        })
        .catch(() => {});
    }
  }, [routeItemId, location.pathname]);

  const openReport = async (r) => {
    setSelectedReport(r);
    setReviewNotes(r.review_notes || "");
    navigate(`/reports/${encodeURIComponent(r.id)}`);
    try {
      const full = await api.getExceptionReport(r.id);
      setSelectedReport(full);
      setReviewNotes(full.review_notes || "");
    } catch {
      // keep row data
    }
  };

  const openLecture = async (lec) => {
    const id = lec.occurrence_id || lec.id;
    setSelectedLecture(lec);
    setLectureStatus(null);
    navigate(`/lectures/${encodeURIComponent(id)}`);
    try {
      const st = await api.getOccurrenceStatus(id);
      setLectureStatus(st);
    } catch {
      // ignore
    }
  };

  const handleReview = async (decision) => {
    if (!selectedReport) return;
    setReviewing(true);
    setError(null);
    try {
      const updated = await api.reviewExceptionReport(selectedReport.id, {
        decision,
        notes: reviewNotes,
      });
      setSelectedReport(updated);
      setNotice(`Report marked as ${decision}.`);
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to submit review.");
    } finally {
      setReviewing(false);
    }
  };

  const filterParams = {
    date: dateFilter || undefined,
    classroom_id: classroomFilter || undefined,
    status: statusFilter || undefined,
  };

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1 className="page-title">Reports & History</h1>
          <p className="page-subtitle">
            Review provisional attendance exceptions, inspect evidence, and export consolidated logs.
          </p>
        </div>
        <div className="page-actions">
          <a
            className="btn btn-sm"
            href={api.consolidatedHistoryUrl(filterParams, "csv")}
            download
          >
            <AppIcon name="download" size={14} />
            <span>Daily CSV</span>
          </a>
          <a
            className="btn btn-sm btn-primary"
            href={api.consolidatedHistoryUrl(filterParams, "pdf")}
            target="_blank"
            rel="noreferrer"
          >
            <AppIcon name="file-text" size={14} />
            <span>Consolidated PDF</span>
          </a>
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

      {/* Section Tabs + Filters */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
        <div style={{ display: "flex", gap: 6 }}>
          <button
            type="button"
            className={`btn btn-sm ${tab === "exceptions" ? "btn-primary" : ""}`}
            onClick={() => {
              setTab("exceptions");
              navigate("/reports");
            }}
          >
            Exception Reports ({reports.length})
          </button>
          <button
            type="button"
            className={`btn btn-sm ${tab === "history" ? "btn-primary" : ""}`}
            onClick={() => {
              setTab("history");
              navigate("/reports/history");
            }}
          >
            Lecture History ({history.length})
          </button>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginLeft: "auto" }}>
          <input
            type="date"
            className="input mono"
            style={{ width: 155, height: 32 }}
            value={dateFilter}
            onChange={(e) => setDateFilter(e.target.value)}
            aria-label="Filter by date"
          />
          <select
            className="select"
            style={{ width: 170, height: 32 }}
            value={classroomFilter}
            onChange={(e) => setClassroomFilter(e.target.value)}
            aria-label="Filter by classroom"
          >
            <option value="">All classrooms</option>
            {classrooms.map((c) => (
              <option key={c.id} value={c.id}>
                {c.room_code}
              </option>
            ))}
          </select>
          <select
            className="select"
            style={{ width: 160, height: 32 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by status"
          >
            <option value="">All statuses</option>
            <option value="pending_review">Pending review</option>
            <option value="confirmed">Confirmed</option>
            <option value="dismissed">Dismissed</option>
            <option value="on_time">On time</option>
            <option value="late_start">Late start</option>
            <option value="unattended">Unattended</option>
            <option value="uncertain">Uncertain</option>
          </select>
        </div>
      </div>

      {/* Exception Reports Table */}
      {tab === "exceptions" ? (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Classroom</th>
                <th>Subject</th>
                <th>Exception Type</th>
                <th>Presence</th>
                <th>Review Status</th>
                <th style={{ textAlign: "right" }}>Exports</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={7} style={{ textAlign: "center", padding: 24 }}>
                    Loading exception reports…
                  </td>
                </tr>
              ) : reports.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ textAlign: "center", padding: 28, color: "var(--text-secondary)" }}>
                    No exception reports match the current filters.
                  </td>
                </tr>
              ) : (
                reports.map((r) => (
                  <tr key={r.id} style={{ cursor: "pointer" }} onClick={() => openReport(r)}>
                    <td className="mono">{r.occurrence_date || formatDateTime(r.created_at)}</td>
                    <td className="mono">{r.room_code || r.classroom_id || "—"}</td>
                    <td>{r.subject || "—"}</td>
                    <td>
                      <StatusBadge status={r.exception_type || r.violation_type || "provisional"} />
                    </td>
                    <td className="mono">
                      {r.presence_ratio !== undefined && r.presence_ratio !== null
                        ? `${Math.round(Number(r.presence_ratio) * 100)}%`
                        : "—"}
                    </td>
                    <td>
                      <StatusBadge
                        status={r.review_status || "pending_review"}
                        label={
                          r.review_status === "confirmed"
                            ? "Human reviewed: Confirmed"
                            : r.review_status === "dismissed"
                            ? "Human reviewed: Dismissed"
                            : "Provisional · Unreviewed"
                        }
                      />
                    </td>
                    <td style={{ textAlign: "right" }} onClick={(e) => e.stopPropagation()}>
                      <div style={{ display: "inline-flex", gap: 6 }}>
                        <a
                          className="btn btn-sm"
                          href={api.exceptionReportDownloadUrl(r.id, "pdf")}
                          target="_blank"
                          rel="noreferrer"
                        >
                          PDF
                        </a>
                        <a className="btn btn-sm" href={api.exceptionReportDownloadUrl(r.id, "csv")}>
                          CSV
                        </a>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : (
        /* Lecture History Table */
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Classroom</th>
                <th>Subject</th>
                <th>Scheduled</th>
                <th>Arrival</th>
                <th>Presence Bounds</th>
                <th>75% Rule</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: 24 }}>
                    Loading lecture history…
                  </td>
                </tr>
              ) : history.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: 28, color: "var(--text-secondary)" }}>
                    No lecture history entries found.
                  </td>
                </tr>
              ) : (
                history.map((lec) => {
                  const minPct =
                    lec.presence_ratio !== undefined && lec.presence_ratio !== null
                      ? Math.round(Number(lec.presence_ratio) * 100)
                      : null;
                  const maxPct =
                    lec.presence_ratio_upper !== undefined && lec.presence_ratio_upper !== null
                      ? Math.round(Number(lec.presence_ratio_upper) * 100)
                      : minPct;
                  return (
                    <tr
                      key={lec.occurrence_id || lec.id}
                      style={{ cursor: "pointer" }}
                      onClick={() => openLecture(lec)}
                    >
                      <td className="mono">{lec.occurrence_date}</td>
                      <td className="mono">{lec.room_code || lec.classroom_id}</td>
                      <td>
                        <strong>{lec.subject}</strong>
                      </td>
                      <td className="mono">
                        {formatTime(lec.scheduled_start_at)} – {formatTime(lec.scheduled_end_at)}
                      </td>
                      <td className="mono">{formatTime(lec.observed_arrival_at)}</td>
                      <td className="mono">
                        {minPct !== null ? `${minPct}%–${maxPct}%` : "—"}
                      </td>
                      <td>
                        <StatusBadge status={lec.criterion_75_status || "PENDING"} />
                      </td>
                      <td>
                        <StatusBadge status={lec.status || "upcoming"} />
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Exception Report Detail Drawer */}
      <Drawer
        open={Boolean(selectedReport)}
        onClose={() => {
          setSelectedReport(null);
          navigate("/reports");
        }}
        title={`Exception Report · ${selectedReport?.room_code || ""}`}
        subtitle={selectedReport?.subject || "Provisional model observation"}
        width="min(540px, 100vw)"
        footer={
          selectedReport ? (
            <>
              <a
                className="btn"
                href={api.exceptionReportDownloadUrl(selectedReport.id, "json")}
                download
              >
                JSON
              </a>
              <a
                className="btn"
                href={api.exceptionReportDownloadUrl(selectedReport.id, "csv")}
                download
              >
                CSV
              </a>
              <a
                className="btn btn-primary"
                href={api.exceptionReportDownloadUrl(selectedReport.id, "pdf")}
                target="_blank"
                rel="noreferrer"
              >
                PDF
              </a>
            </>
          ) : null
        }
      >
        {selectedReport ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 14, fontSize: 13 }}>
            <div className="alert-banner warning">
              <AppIcon name="shield-alert" size={16} />
              <span>
                Provisional CV observation. Unknown or camera no-data intervals are never treated
                as confirmed teacher absence.
              </span>
            </div>

            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Violation / Event</span>
              <StatusBadge status={selectedReport.exception_type || selectedReport.violation_type} />
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Assigned faculty (metadata)</span>
              <span>{selectedReport.assigned_faculty || "—"}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Scheduled window</span>
              <span className="mono">
                {formatTime(selectedReport.scheduled_start_at)} –{" "}
                {formatTime(selectedReport.scheduled_end_at)}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Observed arrival</span>
              <span className="mono">{formatTime(selectedReport.observed_arrival_at)}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Supported presence</span>
              <span className="mono">{formatDuration(selectedReport.present_seconds)}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Review status</span>
              <StatusBadge status={selectedReport.review_status || "pending_review"} />
            </div>

            {selectedReport.evidence_filename && selectedReport.session_id ? (
              <div>
                <div style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 6 }}>
                  Saved evidence frame
                </div>
                <img
                  src={api.evidenceUrl(selectedReport.session_id, selectedReport.evidence_filename)}
                  alt="Report evidence frame"
                  style={{
                    width: "100%",
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border-subtle)",
                  }}
                />
              </div>
            ) : null}

            <div className="field" style={{ marginTop: 6 }}>
              <label className="field-label" htmlFor="rep-review-notes">
                Human reviewer notes
              </label>
              <textarea
                id="rep-review-notes"
                className="textarea"
                placeholder="Document human verification or camera obstruction context…"
                value={reviewNotes}
                onChange={(e) => setReviewNotes(e.target.value)}
              />
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={reviewing}
                onClick={() => handleReview("confirmed")}
              >
                Confirm finding
              </button>
              <button
                type="button"
                className="btn"
                disabled={reviewing}
                onClick={() => handleReview("dismissed")}
              >
                Dismiss
              </button>
            </div>
          </div>
        ) : null}
      </Drawer>

      {/* Lecture History Detail Drawer */}
      <Drawer
        open={Boolean(selectedLecture)}
        onClose={() => {
          setSelectedLecture(null);
          navigate("/reports/history");
        }}
        title={selectedLecture?.subject || "Lecture summary"}
        subtitle={`${selectedLecture?.room_code || ""} · ${selectedLecture?.occurrence_date || ""}`}
      >
        {selectedLecture ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 13 }}>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Status</span>
              <StatusBadge status={lectureStatus?.status || selectedLecture.status} />
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Observed arrival</span>
              <span className="mono">
                {formatTime(lectureStatus?.observed_arrival_at || selectedLecture.observed_arrival_at)}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Supported presence</span>
              <span className="mono">
                {formatDuration(lectureStatus?.present_seconds ?? selectedLecture.present_seconds)}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Uncertain / No-data</span>
              <span className="mono">
                {formatDuration(
                  (lectureStatus?.uncertain_seconds ?? 0) + (lectureStatus?.no_data_seconds ?? 0)
                )}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>75% Criterion</span>
              <StatusBadge
                status={lectureStatus?.criterion_75_status || selectedLecture.criterion_75_status || "PENDING"}
              />
            </div>

            {Array.isArray(lectureStatus?.events) && lectureStatus.events.length > 0 ? (
              <div style={{ marginTop: 8 }}>
                <strong style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                  Event timeline
                </strong>
                <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 6 }}>
                  {lectureStatus.events.map((ev, i) => (
                    <div
                      key={ev.id || i}
                      style={{
                        padding: 8,
                        borderRadius: "var(--radius-sm)",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-inset)",
                        display: "flex",
                        justifyContent: "space-between",
                        gap: 8,
                      }}
                    >
                      <span>{ev.event_type}</span>
                      <span className="mono" style={{ color: "var(--text-secondary)" }}>
                        {formatTime(ev.event_at || ev.created_at)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        ) : null}
      </Drawer>
    </>
  );
}
