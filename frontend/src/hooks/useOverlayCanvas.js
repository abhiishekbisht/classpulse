/**
 * Synchronized bounding-box renderer for HTML5 video & image stages.
 * Accounts for object-fit: contain letterboxing, DPR scaling, and webcam mirroring.
 * Implements exact 90/70 confidence colour bands and bounded tracking interpolation.
 */
export function detectionColor(det) {
  const role = String(det.role || det.label || det.kind || "").toLowerCase();
  const isTeacherCandidate =
    role.includes("teacher") ||
    role.includes("candidate") ||
    det.is_teacher_candidate === true ||
    det.role_confirmed === true;
  if (!isTeacherCandidate || role === "other_person") return "#60A5FA"; // Other person
  const pct =
    det.confidence_percent ??
    (typeof det.confidence === "number" ? det.confidence * 100 : 0);
  if (pct >= 90) return "#10B981"; // >=90%
  if (pct >= 70) return "#F59E0B"; // 70-89%
  return "#F43F5E"; // <70%
}

/**
 * Compute synchronized detections for a playback timestamp using bounded linear interpolation
 * between consecutive observations sharing a track_id. Distinguishes inferred tracking
 * (interpolated: true) from actual neural observations (interpolated: false).
 */
export function interpolateDetections(timeline, currentTime, maxGapSeconds = 0.45) {
  if (!timeline || timeline.length === 0 || !Number.isFinite(currentTime)) return [];

  let prev = null;
  let next = null;
  for (let i = 0; i < timeline.length; i++) {
    const obs = timeline[i];
    const ts = Number(obs.source_video_seconds ?? obs.elapsed ?? -1);
    if (ts < 0) continue;
    if (ts <= currentTime) {
      prev = { obs, ts };
    } else {
      next = { obs, ts };
      break;
    }
  }

  if (prev && Math.abs(currentTime - prev.ts) <= 0.04) {
    return (prev.obs.detections || []).map((d) => ({ ...d, interpolated: false }));
  }

  if (prev && next && next.ts - prev.ts <= maxGapSeconds && next.ts > prev.ts) {
    const alpha = (currentTime - prev.ts) / (next.ts - prev.ts);
    const nextByTrack = new Map();
    for (const d of next.obs.detections || []) {
      if (d.track_id !== undefined && d.track_id !== null) {
        nextByTrack.set(String(d.track_id), d);
      }
    }
    const out = [];
    for (const d of prev.obs.detections || []) {
      const b1 = d.box_xyxy || d.bbox || d.xyxy;
      if (!Array.isArray(b1) || b1.length < 4) continue;
      const match = d.track_id !== undefined && d.track_id !== null ? nextByTrack.get(String(d.track_id)) : null;
      const b2 = match ? match.box_xyxy || match.bbox || match.xyxy : null;
      if (Array.isArray(b2) && b2.length >= 4) {
        const interpBox = [
          b1[0] + (b2[0] - b1[0]) * alpha,
          b1[1] + (b2[1] - b1[1]) * alpha,
          b1[2] + (b2[2] - b1[2]) * alpha,
          b1[3] + (b2[3] - b1[3]) * alpha,
        ];
        out.push({ ...d, box_xyxy: interpBox, interpolated: true });
      } else if (currentTime - prev.ts <= 0.18) {
        out.push({ ...d, interpolated: false });
      }
    }
    return out;
  }

  if (prev && currentTime - prev.ts <= maxGapSeconds * 0.6) {
    return (prev.obs.detections || []).map((d) => ({ ...d, interpolated: false }));
  }
  if (next && next.ts - currentTime <= 0.12) {
    return (next.obs.detections || []).map((d) => ({ ...d, interpolated: false }));
  }
  return [];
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

  const scale = Math.min(rect.width / natW, rect.height / natH);
  const drawW = natW * scale;
  const drawH = natH * scale;
  const offsetX = (rect.width - drawW) / 2;
  const offsetY = (rect.height - drawH) / 2;

  ctx.lineWidth = 2;
  ctx.font = '500 11px "JetBrains Mono", monospace';
  ctx.textBaseline = "top";

  for (const det of detections) {
    const bbox = det.box_xyxy || det.bbox || det.xyxy;
    if (!Array.isArray(bbox) || bbox.length < 4) continue;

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
    ctx.save();
    if (det.interpolated) {
      ctx.setLineDash([5, 4]);
    }
    ctx.strokeStyle = color;
    ctx.strokeRect(px, py, pw, ph);
    ctx.restore();

    const pct =
      det.confidence_percent !== undefined
        ? Math.round(det.confidence_percent)
        : typeof det.confidence === "number"
        ? Math.round(det.confidence * 100)
        : null;
    const trackPart = det.track_id !== undefined && det.track_id !== null ? `#${det.track_id} ` : "";
    const roleText = det.kind === "other_person" ? "person" : det.role || det.label || "candidate";
    const trackTag = det.interpolated ? " · tracked" : "";
    const label = `${trackPart}${roleText}${pct !== null ? ` ${pct}%` : ""}${trackTag}`;

    const tw = ctx.measureText(label).width + 10;
    const th = 18;
    const ly = py - th >= 0 ? py - th : py;
    ctx.fillStyle = color;
    ctx.fillRect(px, ly, tw, th);
    ctx.fillStyle = "#0B0D10";
    ctx.fillText(label, px + 5, ly + 3);
  }
}
