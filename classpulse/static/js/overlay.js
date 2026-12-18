/**
 * Synchronized bounding-box renderer for HTML5 video & image stages.
 * Implements a strict Primary vs. Secondary detection hierarchy:
 * - At most ONE primary box (confirmed teacher first, else highest-scoring teacher candidate)
 *   rendered last with a thicker border, confidence colour band (90/70), and prominent label.
 * - All other detections rendered as muted slate secondary boxes so they never compete visually.
 */

export function isTeacherCandidateDet(det) {
  if (!det) return false;
  const kind = String(det.kind || "").toLowerCase();
  const role = String(det.role || det.label || "").toLowerCase();
  if (kind === "other_person" || role === "other_person" || role === "person") {
    return Boolean(det.role_confirmed);
  }
  return true;
}

export function getConfidenceRaw(det) {
  if (!det || det.interpolated) return null;
  if (det.confidence_percent !== undefined && det.confidence_percent !== null) {
    return Number(det.confidence_percent);
  }
  if (typeof det.confidence === "number") {
    return det.confidence * 100;
  }
  return null;
}

export function getConfidencePercent(det) {
  const raw = getConfidenceRaw(det);
  return raw === null ? 0 : Math.round(raw);
}

export function primaryConfidenceColor(pct) {
  if (pct >= 90) return "#1f9d55"; // Official Green (>= 90%)
  if (pct >= 70) return "#f2b01e"; // Official Yellow (70-89%)
  return "#d62839"; // Official Red (< 70%)
}

/**
 * Partition detections into { primary, secondary } enforcing at most one primary box,
 * with temporal continuity via stickyTrackId to avoid flickering between competing candidates.
 */
export function partitionDetections(detections = [], stickyTrackId = null, observation = null) {
  if (observation) {
    const display = observation.display;
    if (!display?.box) return { primary: null, secondary: detections || [] };
    return {
      primary: { box_xyxy: display.box, confidence: display.teacher_confidence, track_id: observation.track_id,
        role_confirmed: display.teacher_present === "YES", tracking_supported: observation.state === "inferred" },
      secondary: (detections || []).filter((d) =>
        (observation.track_id == null || d.track_id !== observation.track_id) &&
        JSON.stringify(d.box_xyxy) !== JSON.stringify(display.box)),
    };
  }
  if (!detections || detections.length === 0) {
    return { primary: null, secondary: [] };
  }
  let primaryIdx = -1;
  let bestScore = -1;

  // 1. Prefer confirmed teacher first
  detections.forEach((d, idx) => {
    if (d?.role_confirmed) {
      const score = Number(d.confidence ?? 0);
      if (score > bestScore) {
        bestScore = score;
        primaryIdx = idx;
      }
    }
  });

  // 2. Otherwise pick highest-scoring teacher candidate, keeping stickyTrackId within 0.08 margin
  if (primaryIdx === -1) {
    const topScore = detections.reduce(
      (mx, d) => (isTeacherCandidateDet(d) ? Math.max(mx, Number(d.confidence ?? 0)) : mx),
      -1
    );
    if (stickyTrackId !== null && stickyTrackId !== undefined) {
      const stickyIdx = detections.findIndex(
        (d) =>
          isTeacherCandidateDet(d) &&
          d.track_id !== undefined &&
          d.track_id !== null &&
          String(d.track_id) === String(stickyTrackId) &&
          Number(d.confidence ?? 0) >= topScore - 0.08
      );
      if (stickyIdx >= 0) primaryIdx = stickyIdx;
    }
    if (primaryIdx === -1) {
      detections.forEach((d, idx) => {
        if (isTeacherCandidateDet(d)) {
          const score = Number(d.confidence ?? 0);
          if (score > bestScore) {
            bestScore = score;
            primaryIdx = idx;
          }
        }
      });
    }
  }

  const primary = primaryIdx >= 0 ? detections[primaryIdx] : null;
  const secondary = detections.filter((_, idx) => idx !== primaryIdx);
  return { primary, secondary };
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
      const match =
        d.track_id !== undefined && d.track_id !== null
          ? nextByTrack.get(String(d.track_id))
          : null;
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

function toCanvasRect(det, natW, natH, scale, offsetX, offsetY, mirrored) {
  const bbox = det.box_xyxy || det.bbox || det.xyxy;
  if (!Array.isArray(bbox) || bbox.length < 4) return null;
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
  return {
    px: offsetX + x1 * scale,
    py: offsetY + y1 * scale,
    pw: Math.max(2, (x2 - x1) * scale),
    ph: Math.max(2, (y2 - y1) * scale),
  };
}

export function drawDetectionsOnCanvas(
  canvas,
  mediaEl,
  detections = [],
  { mirrored = false, sourceWidth = 0, sourceHeight = 0, stickyTrackId = null, observation = null, viewMode = "teacher_only" } = {}
) {
  if (!canvas) return;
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

  if (!mediaEl || (!detections?.length && !observation?.display?.box)) return;

  const natW = sourceWidth || mediaEl.videoWidth || mediaEl.naturalWidth || rect.width;
  const natH = sourceHeight || mediaEl.videoHeight || mediaEl.naturalHeight || rect.height;
  if (!natW || !natH) return;

  const scale = Math.min(rect.width / natW, rect.height / natH);
  const drawW = natW * scale;
  const drawH = natH * scale;
  const offsetX = (rect.width - drawW) / 2;
  const offsetY = (rect.height - drawH) / 2;

  const { primary, secondary } = partitionDetections(detections, stickyTrackId, observation);

  // 1. Draw secondary detections only when not in teacher_only mode (1px muted grey #8a94a6, no confidence text)
  if (viewMode !== "teacher_only") {
    for (const det of secondary) {
      const box = toCanvasRect(det, natW, natH, scale, offsetX, offsetY, mirrored);
      if (!box) continue;

      ctx.save();
      ctx.strokeStyle = "#8a94a6";
      ctx.lineWidth = 1;
      if (det.interpolated) ctx.setLineDash([4, 3]);
      ctx.strokeRect(box.px, box.py, box.pw, box.ph);
      ctx.restore();

      const label = "Secondary person";
      ctx.font = '500 10px Urbanist, sans-serif';
      ctx.textBaseline = "top";
      const tw = ctx.measureText(label).width + 8;
      const th = 15;
      const ly = box.py - th >= 0 ? box.py - th : box.py;
      ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
      ctx.fillRect(box.px, ly, tw, th);
      ctx.fillStyle = "#E2E8F0";
      ctx.fillText(label, box.px + 4, ly + 2);
    }
  }

  // 2. Draw ONE primary box last (dominant thickness, official 90/70/red band, dashed if uncertain/provisional)
  if (primary) {
    const box = toCanvasRect(primary, natW, natH, scale, offsetX, offsetY, mirrored);
    if (box) {
      const rawPct = getConfidenceRaw(primary);
      const pct = rawPct === null ? 0 : rawPct;
      const color = rawPct === null ? "#0369a1" : primaryConfidenceColor(pct);
      const isConfirmed = Boolean(primary.role_confirmed || primary.reviewed_role);

      ctx.save();
      ctx.fillStyle =
        pct >= 90
          ? "rgba(31, 157, 85, 0.10)"
          : pct >= 70
          ? "rgba(242, 176, 30, 0.10)"
          : "rgba(214, 40, 57, 0.10)";
      ctx.fillRect(box.px, box.py, box.pw, box.ph);

      ctx.strokeStyle = color;
      ctx.lineWidth = isConfirmed ? 3.5 : 3.0;
      if (!isConfirmed || primary.interpolated) ctx.setLineDash([7, 4]);
      ctx.strokeRect(box.px, box.py, box.pw, box.ph);
      ctx.restore();

      const label = primary.tracking_supported ? "Teacher (tracking)" : rawPct !== null ? `Teacher ${rawPct.toFixed(1)}%` : "Teacher";

      ctx.font = '600 12px Urbanist, sans-serif';
      ctx.textBaseline = "top";
      const tw = ctx.measureText(label).width + 14;
      const th = 22;
      const ly = box.py - th >= 0 ? box.py - th : box.py;
      ctx.fillStyle = color;
      ctx.fillRect(box.px, ly, tw, th);
      ctx.fillStyle = pct >= 70 && pct < 90 ? "#0e1b16" : "#FFFFFF";
      ctx.fillText(label, box.px + 7, ly + 4);
    }
  }
}
