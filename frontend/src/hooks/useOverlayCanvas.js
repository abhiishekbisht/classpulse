/**
 * Synchronized bounding-box renderer for HTML5 video & image stages.
 * Accounts for object-fit: contain letterboxing, DPR scaling, and webcam mirroring.
 * Implements exact 90/70 confidence colour bands while keeping role verification separate.
 */
export function detectionColor(det) {
  const role = String(det.role || det.label || "").toLowerCase();
  const isTeacherCandidate =
    role.includes("teacher") || role.includes("candidate") || det.is_teacher_candidate === true;
  if (!isTeacherCandidate) return "#60A5FA"; // Other person
  const pct =
    det.confidence_percent ??
    (typeof det.confidence === "number" ? det.confidence * 100 : 0);
  if (pct >= 90) return "#10B981"; // >=90%
  if (pct >= 70) return "#F59E0B"; // 70-89%
  return "#F43F5E"; // <70%
}

export function drawDetectionsOnCanvas(
  canvas,
  mediaEl,
  detections = [],
  { mirrored = false, sourceWidth = 0, sourceHeight = 0 } = {}
) {
  if (!canvas || !mediaEl) return;
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;

  const dpr = window.devicePixelRatio || 1;
  const cw = Math.round(rect.width * dpr);
  const ch = Math.round(rect.height * dpr);
  if (canvas.width !== cw || canvas.height !== ch) {
    canvas.width = cw;
    canvas.height = ch;
  }

  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, rect.width, rect.height);

  if (!detections || detections.length === 0) return;

  const natW =
    sourceWidth || mediaEl.videoWidth || mediaEl.naturalWidth || rect.width;
  const natH =
    sourceHeight || mediaEl.videoHeight || mediaEl.naturalHeight || rect.height;
  if (!natW || !natH) return;

  // Compute object-fit: contain viewport inside rect
  const scale = Math.min(rect.width / natW, rect.height / natH);
  const drawW = natW * scale;
  const drawH = natH * scale;
  const offsetX = (rect.width - drawW) / 2;
  const offsetY = (rect.height - drawH) / 2;

  ctx.lineWidth = 2;
  ctx.font = '500 11px "JetBrains Mono", monospace';
  ctx.textBaseline = "top";

  for (const det of detections) {
    const bbox = det.bbox || det.xyxy;
    if (!Array.isArray(bbox) || bbox.length < 4) continue;

    // Support normalized [0..1] or pixel coordinates
    const isNorm = bbox.every((v) => v <= 1.05);
    let x1 = isNorm ? bbox[0] * natW : bbox[0];
    let y1 = isNorm ? bbox[1] * natH : bbox[1];
    let x2 = isNorm ? bbox[2] * natW : bbox[2];
    let y2 = isNorm ? bbox[3] * natH : bbox[3];

    if (mirrored) {
      const mx1 = natW - x2;
      const mx2 = natW - x1;
      x1 = mx1;
      x2 = mx2;
    }

    const px = offsetX + x1 * scale;
    const py = offsetY + y1 * scale;
    const pw = Math.max(2, (x2 - x1) * scale);
    const ph = Math.max(2, (y2 - y1) * scale);

    const color = detectionColor(det);
    ctx.strokeStyle = color;
    ctx.strokeRect(px, py, pw, ph);

    const pct =
      det.confidence_percent !== undefined
        ? Math.round(det.confidence_percent)
        : typeof det.confidence === "number"
        ? Math.round(det.confidence * 100)
        : null;
    const trackPart = det.track_id !== undefined && det.track_id !== null ? `#${det.track_id} ` : "";
    const roleText = det.role || det.label || "person";
    const label = `${trackPart}${roleText}${pct !== null ? ` ${pct}%` : ""}`;

    const tw = ctx.measureText(label).width + 10;
    const th = 18;
    const ly = py - th >= 0 ? py - th : py;
    ctx.fillStyle = color;
    ctx.fillRect(px, ly, tw, th);
    ctx.fillStyle = "#0B0D10";
    ctx.fillText(label, px + 5, ly + 3);
  }
}
