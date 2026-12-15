import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AppIcon } from "../components/AppIcon";
import { Dialog, Drawer } from "../components/Drawer";
import { StatusBadge } from "../components/StatusBadge";
import { useFeedback } from "../components/FeedbackProvider";
import { api } from "../services/api";

export function ClassroomsPage() {
  const { id: routeClassroomId } = useParams();
  const navigate = useNavigate();
  const { confirm, toast } = useFeedback();

  const [classrooms, setClassrooms] = useState([]);
  const [recordings, setRecordings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState("room_code");
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  // Add/Edit Drawer
  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [formState, setFormState] = useState({
    room_code: "",
    department: "",
    camera_label: "",
    stream_url: "",
    credential_ref: "",
  });

  // Calibration workspace
  const [calRoom, setCalRoom] = useState(null);
  const [activeZone, setActiveZone] = useState("teaching"); // teaching | entrance
  const [teachingZone, setTeachingZone] = useState([]);
  const [entranceZone, setEntranceZone] = useState([]);
  const [calFrameRecId, setCalFrameRecId] = useState("");
  const calCanvasRef = useRef(null);
  const calVideoRef = useRef(null);
  const calSectionRef = useRef(null);

  // Bulk Import Drawer
  const [importOpen, setImportOpen] = useState(false);
  const [importFile, setImportFile] = useState(null);
  const [allowUpdate, setAllowUpdate] = useState(false);
  const [importPreview, setImportPreview] = useState(null);
  const [importResult, setImportResult] = useState(null);
  const [importing, setImporting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [clsRes, recRes] = await Promise.all([
        api.listClassrooms(),
        api.listRecordings().catch(() => ({ recordings: [] })),
      ]);
      const list = Array.isArray(clsRes) ? clsRes : clsRes?.classrooms || [];
      setClassrooms(list);
      setRecordings(Array.isArray(recRes) ? recRes : recRes?.recordings || []);
      setError(null);
    } catch (err) {
      setError(err.message || "Failed to load classrooms.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Open calibration if URL has /classrooms/:id
  useEffect(() => {
    if (!routeClassroomId || classrooms.length === 0) return;
    const found = classrooms.find(
      (c) => c.id === routeClassroomId || c.room_code === routeClassroomId
    );
    if (found) {
      openCalibration(found);
    }
  }, [routeClassroomId, classrooms]);

  const openCreate = () => {
    setEditingId(null);
    setFormState({
      room_code: "",
      department: "",
      camera_label: "",
      stream_url: "",
      credential_ref: "",
    });
    setFormOpen(true);
  };

  const openEdit = (room) => {
    setEditingId(room.id);
    setFormState({
      room_code: room.room_code || "",
      department: room.department || "",
      camera_label: room.camera_label || "",
      stream_url: room.stream_url || "",
      credential_ref: room.credential_ref || "",
    });
    setFormOpen(true);
  };

  const handleSaveClassroom = async (e) => {
    e.preventDefault();
    setError(null);
    try {
      if (editingId) {
        await api.updateClassroom(editingId, formState);
        setNotice(`Updated classroom ${formState.room_code}.`);
      } else {
        await api.createClassroom(formState);
        setNotice(`Created classroom ${formState.room_code}.`);
      }
      setFormOpen(false);
      await loadData();
    } catch (err) {
      setError(err.message || "Unable to save classroom.");
    }
  };

  const handleDeleteClassroom = async (room) => {
    await confirm({
      title: `Delete classroom ${room.room_code}?`,
      description: `Are you sure you want to remove ${room.room_code} (${room.department || "No department"})?`,
      impact:
        "Associated scheduled timetable occurrences may become orphaned or blocked if historical reports reference this room. Historical reports and saved evidence will not be silently cascade-deleted.",
      confirmLabel: "Delete Classroom",
      danger: true,
      onConfirm: async () => {
        setError(null);
        await api.deleteClassroom(room.id);
        if (calRoom?.id === room.id) setCalRoom(null);
        toast(`Deleted classroom ${room.room_code}.`, "success");
        await loadData();
      },
    });
  };

  const openCalibration = (room) => {
    const tz = room.calibration?.teaching_zone ?? room.teaching_zone;
    const ez = room.calibration?.entrance_zone ?? room.entrance_zone;
    setCalRoom(room);
    setTeachingZone(Array.isArray(tz) ? tz : []);
    setEntranceZone(Array.isArray(ez) ? ez : []);
    setActiveZone("teaching");
    window.requestAnimationFrame(() => {
      const el = calSectionRef.current;
      if (!el) return;
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
      el.focus({ preventScroll: true });
    });
  };

  const drawCalibrationCanvas = useCallback(() => {
    const canvas = calCanvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);

    // Subtle reference grid when no video frame is selected
    if (!calFrameRecId) {
      ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
      ctx.lineWidth = 1;
      for (let i = 1; i < 8; i++) {
        const x = (rect.width / 8) * i;
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, rect.height);
        ctx.stroke();
      }
      for (let j = 1; j < 5; j++) {
        const y = (rect.height / 5) * j;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(rect.width, y);
        ctx.stroke();
      }
    }

    const drawPoly = (pts, stroke, fill) => {
      if (!pts || pts.length === 0) return;
      ctx.save();
      ctx.beginPath();
      pts.forEach(([nx, ny], idx) => {
        const px = nx * rect.width;
        const py = ny * rect.height;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      if (pts.length >= 3) ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 2;
      ctx.stroke();
      pts.forEach(([nx, ny]) => {
        ctx.beginPath();
        ctx.arc(nx * rect.width, ny * rect.height, 4, 0, Math.PI * 2);
        ctx.fillStyle = stroke;
        ctx.fill();
      });
      ctx.restore();
    };

    drawPoly(teachingZone, "#3B82F6", "rgba(59, 130, 246, 0.18)");
    drawPoly(entranceZone, "#F59E0B", "rgba(245, 158, 11, 0.18)");
  }, [calFrameRecId, teachingZone, entranceZone]);

  useEffect(() => {
    if (calRoom) drawCalibrationCanvas();
  }, [calRoom, drawCalibrationCanvas]);

  const handleCanvasClick = (e) => {
    const canvas = calCanvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const nx = Number(Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)).toFixed(4));
    const ny = Number(Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height)).toFixed(4));
    if (activeZone === "teaching") setTeachingZone((p) => [...p, [nx, ny]]);
    else setEntranceZone((p) => [...p, [nx, ny]]);
  };

  const handleSaveCalibration = async () => {
    if (!calRoom) return;
    if (teachingZone.length > 0 && teachingZone.length < 3) {
      setError("Teaching zone requires at least 3 vertices (or clear it).");
      return;
    }
    if (entranceZone.length > 0 && entranceZone.length < 3) {
      setError("Entrance zone requires at least 3 vertices (or clear it).");
      return;
    }
    setError(null);
    try {
      await api.saveCalibration(calRoom.id, {
        teaching_zone: teachingZone,
        entrance_zone: entranceZone,
      });
      setNotice(`Saved calibration zones for ${calRoom.room_code}.`);
      await loadData();
    } catch (err) {
      setError(err.message || "Failed to save calibration.");
    }
  };

  // Bulk Import handlers
  const handlePreviewImport = async () => {
    if (!importFile) return;
    setImporting(true);
    setError(null);
    try {
      const res = await api.previewClassroomImport(importFile, allowUpdate);
      setImportPreview(res);
      setImportResult(null);
    } catch (err) {
      setError(err.message || "Preview failed.");
    } finally {
      setImporting(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!importPreview?.rows) return;
    setImporting(true);
    setError(null);
    try {
      const validRows = importPreview.rows.filter((r) => !r.errors || r.errors.length === 0);
      const res = await api.confirmClassroomImport(validRows, allowUpdate);
      setImportResult(res);
      setImportPreview(null);
      await loadData();
    } catch (err) {
      setError(err.message || "Import confirmation failed.");
    } finally {
      setImporting(false);
    }
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return classrooms
      .filter(
        (c) =>
          !q ||
          String(c.room_code || "").toLowerCase().includes(q) ||
          String(c.department || "").toLowerCase().includes(q) ||
          String(c.camera_label || "").toLowerCase().includes(q)
      )
      .sort((a, b) => String(a[sortBy] || "").localeCompare(String(b[sortBy] || "")));
  }, [classrooms, search, sortBy]);

  return (
    <>
      <div className="page-header">
        <div className="page-title-group">
          <h1 className="page-title">Classrooms</h1>
          <p className="page-subtitle">
            Manage rooms, camera bindings, bulk spreadsheet imports, and normalized zone calibration.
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
          <button type="button" className="btn btn-primary" onClick={openCreate}>
            <AppIcon name="plus" size={15} />
            <span>Add classroom</span>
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

      {/* Search & Sort Toolbar */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
        <input
          className="input"
          style={{ maxWidth: 320 }}
          placeholder="Search room code, department, camera…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Search classrooms"
        />
        <select
          className="select"
          style={{ width: 180 }}
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          aria-label="Sort classrooms"
        >
          <option value="room_code">Sort by Room ID</option>
          <option value="department">Sort by Department</option>
          <option value="camera_label">Sort by Camera</option>
        </select>
        <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)", marginLeft: "auto" }}>
          {filtered.length} classroom{filtered.length === 1 ? "" : "s"}
        </span>
      </div>

      {/* Classroom Table */}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Room ID</th>
              <th>Department</th>
              <th>Camera</th>
              <th>Calibration</th>
              <th style={{ textAlign: "right" }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={5} style={{ textAlign: "center", padding: 24, color: "var(--text-secondary)" }}>
                  Loading classrooms…
                </td>
              </tr>
            ) : filtered.length === 0 ? (
              <tr>
                <td colSpan={5} style={{ textAlign: "center", padding: 28, color: "var(--text-secondary)" }}>
                  No classrooms match your filter. Add a classroom or import a spreadsheet.
                </td>
              </tr>
            ) : (
              filtered.map((room) => {
                const tz = room.calibration?.teaching_zone ?? room.teaching_zone;
                const ez = room.calibration?.entrance_zone ?? room.entrance_zone;
                const hasTeaching = Array.isArray(tz) && tz.length >= 3;
                const hasEntrance = Array.isArray(ez) && ez.length >= 3;
                const calibrated = hasTeaching && hasEntrance;
                return (
                  <tr key={room.id}>
                    <td>
                      <strong className="mono">{room.room_code}</strong>
                    </td>
                    <td>{room.department || "—"}</td>
                    <td>
                      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                        <span>{room.camera_label || "Unassigned"}</span>
                        {room.stream_url ? (
                          <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
                            {room.stream_url}
                          </span>
                        ) : null}
                      </div>
                    </td>
                    <td>
                      <StatusBadge
                        status={calibrated ? "calibrated" : hasTeaching || hasEntrance ? "pending" : "unknown"}
                        label={
                          calibrated
                            ? "Calibrated"
                            : hasTeaching || hasEntrance
                            ? "Partial zones"
                            : "Uncalibrated"
                        }
                      />
                    </td>
                    <td>
                      <div style={{ display: "flex", justifyContent: "flex-end", gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => {
                            openCalibration(room);
                            navigate(`/classrooms/${encodeURIComponent(room.id)}`);
                          }}
                        >
                          <AppIcon name="crosshair" size={13} />
                          <span>Calibrate</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => openEdit(room)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={() => handleDeleteClassroom(room)}
                          aria-label={`Delete ${room.room_code}`}
                        >
                          <AppIcon name="trash-2" size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Contextual Zone Calibration Workspace */}
      {calRoom ? (
        <section
          ref={calSectionRef}
          tabIndex={-1}
          className="panel"
          style={{ scrollMarginTop: "72px", outline: "none" }}
          aria-label="Zone calibration workspace"
        >
          <div className="panel-header">
            <div className="panel-title">
              <AppIcon name="crosshair" size={15} />
              <span>
                Zone calibration · <span className="mono">{calRoom.room_code}</span>
              </span>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
              <select
                className="select"
                style={{ width: 220, height: 30 }}
                value={calFrameRecId}
                onChange={(e) => setCalFrameRecId(e.target.value)}
                aria-label="Calibration reference frame"
              >
                <option value="">Reference grid (no video)</option>
                {recordings.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.original_filename || r.filename || r.id}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setCalRoom(null);
                  navigate("/classrooms");
                }}
              >
                Close
              </button>
            </div>
          </div>

          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
              <button
                type="button"
                className={`btn btn-sm ${activeZone === "teaching" ? "btn-primary" : ""}`}
                onClick={() => setActiveZone("teaching")}
              >
                Teaching Zone ({teachingZone.length} pts)
              </button>
              <button
                type="button"
                className={`btn btn-sm ${activeZone === "entrance" ? "btn-primary" : ""}`}
                onClick={() => setActiveZone("entrance")}
              >
                Entrance Zone ({entranceZone.length} pts)
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  if (activeZone === "teaching") setTeachingZone((p) => p.slice(0, -1));
                  else setEntranceZone((p) => p.slice(0, -1));
                }}
              >
                Undo point
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  if (activeZone === "teaching") setTeachingZone([]);
                  else setEntranceZone([]);
                }}
              >
                Clear zone
              </button>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                style={{ marginLeft: "auto" }}
                onClick={handleSaveCalibration}
              >
                <AppIcon name="save" size={13} />
                <span>Save calibration</span>
              </button>
            </div>

            <div
              style={{
                position: "relative",
                width: "100%",
                aspectRatio: "16 / 9",
                maxHeight: 480,
                background: "var(--bg-inset)",
                border: "1px solid var(--border-subtle)",
                borderRadius: "var(--radius-sm)",
                overflow: "hidden",
              }}
            >
              {calFrameRecId ? (
                <video
                  ref={calVideoRef}
                  src={api.recordingMediaUrl(calFrameRecId)}
                  muted
                  playsInline
                  controls
                  style={{ width: "100%", height: "100%", objectFit: "contain" }}
                />
              ) : null}
              <canvas
                ref={calCanvasRef}
                onClick={handleCanvasClick}
                style={{
                  position: "absolute",
                  inset: 0,
                  width: "100%",
                  height: "100%",
                  cursor: "crosshair",
                }}
              />
            </div>
            <p style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              Click on the canvas to place normalized [0..1] polygon vertices (minimum 3 points per
              zone). Teaching Zone is blue; Entrance Zone is amber.
            </p>
          </div>
        </section>
      ) : null}

      {/* Add / Edit Classroom Drawer */}
      <Drawer
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editingId ? "Edit classroom" : "Add classroom"}
        subtitle="Configure room metadata and optional RTSP camera binding"
        footer={
          <>
            <button type="button" className="btn" onClick={() => setFormOpen(false)}>
              Cancel
            </button>
            <button type="submit" form="classroom-form" className="btn btn-primary">
              {editingId ? "Save changes" : "Create classroom"}
            </button>
          </>
        }
      >
        <form
          id="classroom-form"
          onSubmit={handleSaveClassroom}
          style={{ display: "flex", flexDirection: "column", gap: 14 }}
        >
          <div className="field">
            <label className="field-label" htmlFor="cls-room-code">
              Room ID *
            </label>
            <input
              id="cls-room-code"
              className="input mono"
              required
              placeholder="e.g. CS-101"
              value={formState.room_code}
              onChange={(e) => setFormState({ ...formState, room_code: e.target.value })}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="cls-dept">
              Department
            </label>
            <input
              id="cls-dept"
              className="input"
              placeholder="e.g. Computer Science"
              value={formState.department}
              onChange={(e) => setFormState({ ...formState, department: e.target.value })}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="cls-cam">
              Camera label
            </label>
            <input
              id="cls-cam"
              className="input"
              placeholder="e.g. Front Ceiling Cam"
              value={formState.camera_label}
              onChange={(e) => setFormState({ ...formState, camera_label: e.target.value })}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="cls-rtsp">
              Stream URL (optional)
            </label>
            <input
              id="cls-rtsp"
              className="input mono"
              placeholder="rtsp://127.0.0.1:8554/classroom"
              value={formState.stream_url}
              onChange={(e) => setFormState({ ...formState, stream_url: e.target.value })}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="cls-cred">
              Local credential reference (optional)
            </label>
            <input
              id="cls-cred"
              className="input mono"
              placeholder="e.g. cam_cs101"
              value={formState.credential_ref}
              onChange={(e) => setFormState({ ...formState, credential_ref: e.target.value })}
            />
          </div>
        </form>
      </Drawer>

      {/* Bulk Import Dialog */}
      <Dialog
        open={importOpen}
        onClose={() => setImportOpen(false)}
        title="Bulk import classrooms (XLSX / CSV)"
        subtitle="Preview, validate, and transactionally import room configurations"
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
          <a className="btn btn-sm" href={api.classroomTemplateUrl("csv")} download>
            <AppIcon name="download" size={13} />
            <span>CSV template</span>
          </a>
          <a className="btn btn-sm" href={api.classroomTemplateUrl("xlsx")} download>
            <AppIcon name="download" size={13} />
            <span>XLSX template</span>
          </a>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="cls-import-file">
            Spreadsheet file (.xlsx or .csv)
          </label>
          <input
            id="cls-import-file"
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

        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={allowUpdate}
            onChange={(e) => setAllowUpdate(e.target.checked)}
          />
          <span>Allow updating existing classrooms</span>
        </label>

        {importPreview ? (
          <div className="table-wrap" style={{ maxHeight: 260 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Room ID</th>
                  <th>Department</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {(importPreview.rows || []).map((r, i) => (
                  <tr key={i}>
                    <td className="mono">{r.row_number || i + 1}</td>
                    <td className="mono">{r.room_code || "—"}</td>
                    <td>{r.department || "—"}</td>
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
              Created: {importResult.created ?? 0} · Updated: {importResult.updated ?? 0} ·
              Unchanged: {importResult.unchanged ?? 0} · Failed: {importResult.failed ?? 0}
            </span>
          </div>
        ) : null}
      </Dialog>
    </>
  );
}
