import { useState } from "react";
import { AppIcon } from "./AppIcon";
import { Dialog } from "./Drawer";
import { api } from "../services/api";

export function ReportExportBar({
  sessionId,
  annotatedReady = false,
  exportingMp4 = false,
  onExportMp4,
}) {
  const [reportOpen, setReportOpen] = useState(false);
  const [reportData, setReportData] = useState(null);
  const [loadingReport, setLoadingReport] = useState(false);
  const [reportError, setReportError] = useState(null);

  const handleViewReport = async () => {
    if (!sessionId) return;
    setReportOpen(true);
    setLoadingReport(true);
    setReportError(null);
    try {
      const data = await api.getAnalysisReport(sessionId);
      setReportData(data);
    } catch (err) {
      setReportError(err.message || "Analysis report is not ready yet.");
    } finally {
      setLoadingReport(false);
    }
  };

  return (
    <>
      <div className="panel">
        <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <button
            type="button"
            className="btn"
            disabled={!sessionId}
            onClick={handleViewReport}
          >
            <AppIcon name="file-search" size={14} />
            <span>View analysis report</span>
          </button>

          <button
            type="button"
            className="btn btn-primary"
            disabled={!sessionId || exportingMp4}
            onClick={onExportMp4}
          >
            <AppIcon name="film" size={14} />
            <span>{exportingMp4 ? "Rendering MP4…" : "Export annotated MP4"}</span>
          </button>

          {sessionId && annotatedReady ? (
            <a className="btn" href={api.annotatedMp4Url(sessionId)} download>
              <AppIcon name="download" size={14} />
              <span>Download annotated MP4</span>
            </a>
          ) : null}

          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 6 }}>
            <a
              className={`btn btn-sm ${!sessionId ? "disabled" : ""}`}
              href={sessionId ? api.analysisReportUrl(sessionId, "pdf") : undefined}
              aria-disabled={!sessionId}
              style={!sessionId ? { opacity: 0.45, pointerEvents: "none" } : undefined}
              target="_blank"
              rel="noreferrer"
            >
              <AppIcon name="file-text" size={13} />
              <span>PDF</span>
            </a>
            <a
              className={`btn btn-sm ${!sessionId ? "disabled" : ""}`}
              href={sessionId ? api.analysisReportUrl(sessionId, "csv") : undefined}
              aria-disabled={!sessionId}
              style={!sessionId ? { opacity: 0.45, pointerEvents: "none" } : undefined}
              download
            >
              <AppIcon name="table" size={13} />
              <span>CSV</span>
            </a>
            <a
              className={`btn btn-sm ${!sessionId ? "disabled" : ""}`}
              href={sessionId ? api.analysisReportUrl(sessionId, "json") : undefined}
              aria-disabled={!sessionId}
              style={!sessionId ? { opacity: 0.45, pointerEvents: "none" } : undefined}
              download
            >
              <AppIcon name="braces" size={13} />
              <span>JSON</span>
            </a>
          </div>
        </div>
      </div>

      <Dialog
        open={reportOpen}
        onClose={() => setReportOpen(false)}
        title="Analysis Report"
        subtitle={sessionId ? `Session ${sessionId.slice(0, 12)}` : ""}
        maxWidth="620px"
        footer={
          sessionId ? (
            <>
              <a className="btn btn-sm" href={api.analysisReportUrl(sessionId, "json")} download>
                JSON
              </a>
              <a className="btn btn-sm" href={api.analysisReportUrl(sessionId, "csv")} download>
                CSV
              </a>
              <a
                className="btn btn-sm btn-primary"
                href={api.analysisReportUrl(sessionId, "pdf")}
                target="_blank"
                rel="noreferrer"
              >
                Open PDF
              </a>
            </>
          ) : null
        }
      >
        {loadingReport ? (
          <p style={{ color: "var(--text-secondary)" }}>Loading analysis report…</p>
        ) : reportError ? (
          <div className="alert-banner error" role="alert">
            <AppIcon name="alert-circle" size={16} />
            <span>{reportError}</span>
          </div>
        ) : reportData ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10, fontSize: 13 }}>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Recording</span>
              <span className="mono">{reportData.recording?.filename || "—"}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Duration</span>
              <span className="mono">
                {reportData.recording?.duration !== undefined
                  ? `${Number(reportData.recording.duration).toFixed(2)}s`
                  : "—"}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Analyzed frames</span>
              <span className="mono">{reportData.detection_summary?.analyzed_frames ?? "—"}</span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Supported role observations</span>
              <span className="mono">
                {reportData.detection_summary?.supported_role_observations ?? "—"}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Uncertain observations</span>
              <span className="mono">
                {reportData.detection_summary?.uncertain_observations ?? "—"}
              </span>
            </div>
            <div className="metric-row">
              <span style={{ color: "var(--text-secondary)" }}>Independent accuracy</span>
              <span className="mono">{reportData.accuracy || "Not independently evaluated"}</span>
            </div>
          </div>
        ) : null}
      </Dialog>
    </>
  );
}
