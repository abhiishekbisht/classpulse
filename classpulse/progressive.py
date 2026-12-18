"""A bounded latest-frame channel, independent from durable observations."""
import base64
import threading
import time
import cv2
from .presence import ObservationRow

def partition_detections(detections, sticky_track_id=None, *, observation=None):
    """Select at most one primary detection (confirmed teacher first, else highest candidate) with temporal continuity."""
    if observation is not None:
        display = observation["display"]
        box = display["box"]
        if box is None:
            return None, list(detections)
        score = display["teacher_confidence"]
        primary = dict(box_xyxy=box, confidence=score, track_id=observation["track_id"],
                       role_confirmed=display["teacher_present"] == "YES",
                       tracking_supported=observation["state"] == "inferred")
        return primary, [d for d in detections if (
            (primary["track_id"] is None or d.get("track_id") != primary["track_id"])
            and d.get("box_xyxy") != box
        )]
    if not detections:
        return None, []

    def _is_candidate(d):
        return d.get("kind") != "other_person"

    primary_idx = -1
    best_score = -1.0
    for idx, d in enumerate(detections):
        if d.get("role_confirmed"):
            score = float(d.get("confidence") or 0.0)
            if score > best_score:
                best_score = score
                primary_idx = idx

    if primary_idx == -1:
        # Prefer sticky_track_id if still present within 0.08 confidence of top candidate
        top_score = max((float(d.get("confidence") or 0.0) for d in detections if _is_candidate(d)), default=-1.0)
        if sticky_track_id is not None:
            for idx, d in enumerate(detections):
                if _is_candidate(d) and str(d.get("track_id")) == str(sticky_track_id):
                    if float(d.get("confidence") or 0.0) >= top_score - 0.08:
                        primary_idx = idx
                        break
        if primary_idx == -1:
            for idx, d in enumerate(detections):
                if _is_candidate(d):
                    score = float(d.get("confidence") or 0.0)
                    if score > best_score:
                        best_score = score
                        primary_idx = idx

    primary = detections[primary_idx] if primary_idx >= 0 else None
    secondary = [d for idx, d in enumerate(detections) if idx != primary_idx]
    return primary, secondary


def confidence_bgr(conf_pct: float):
    from .core.config import teacher_tier
    tier = teacher_tier(conf_pct)
    return tier["bgr"] if tier else (57, 40, 214)


class PreviewChannel:
    def __init__(self, session_id, mode='live'):
        self.session_id, self.mode = session_id, mode
        self.condition = threading.Condition()
        self.latest, self.sequence, self.closed = None, 0, False
        self.started = time.perf_counter()
        self.count, self.render_seconds = 0, 0.0
        self.evidence: list[ObservationRow] = []
        self.dropped_frames = 0
        self.pending = None
        self.stopping = False
        self.renderer = threading.Thread(target=self._render_loop, daemon=True)
        self.renderer.start()

    def publish(self, packet, observation, duration):
        from dataclasses import replace
        # The renderer owns this pixel copy; inference can immediately reuse its buffer.
        packet = replace(packet, image=packet.image.copy())
        with self.condition:
            if self.pending is not None:
                self.dropped_frames += 1
            self.pending = (packet, observation, duration)
            self.condition.notify_all()

    def publish_status(self, row):
        with self.condition:
            self.pending = None
            self.sequence += 1
            self.latest = dict(session_id=self.session_id, source_timestamp=row["source_video_seconds"],
                               detections=[], camera_health=row["camera_health"], observation=row["observation"])
            self.condition.notify_all()

    def _render_loop(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.pending is not None or self.stopping)
                if self.pending is None and self.stopping:
                    return
                item, self.pending = self.pending, None
            if item is None:
                continue
            try:
                self._render(*item)
            except Exception:
                import logging
                logging.getLogger(__name__).exception("Preview rendering failed")

    def _render(self, packet, observation, duration):
        start = time.perf_counter()
        canvas = packet.image.copy()
        h, w = canvas.shape[:2]
        # Direct boxes come from this exact decoded packet, never a neighbouring frame.
        primary, secondary = partition_detections(observation['detections'], observation=observation.get("observation"))
        from .core.config import SECONDARY_BGR
        for det in secondary:
            box = det.get('box_xyxy') or det.get('bbox')
            if not box:
                continue
            x1, y1, x2, y2 = [int(v) for v in box]
            color = SECONDARY_BGR
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 1)
            cv2.putText(canvas, "Secondary person", (x1, max(16, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)
        if primary:
            box = primary.get('box_xyxy') or primary.get('bbox')
            if box:
                x1, y1, x2, y2 = [int(v) for v in box]
                conf = primary.get("confidence")
                pct = conf * 100.0 if conf is not None else None
                color = confidence_bgr(pct) if pct is not None else (165, 105, 25)
                cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 3)
                label = "Teacher (tracking)" if primary.get("tracking_supported") else (
                    f"Teacher {pct:.1f}%" if pct is not None else "Teacher"
                )
                cv2.putText(canvas, label, (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.52, color, 2, cv2.LINE_AA)
        if w > 960:
            canvas = cv2.resize(canvas,(960,round(h*960/w)))
        ok, encoded = cv2.imencode('.jpg',canvas,[cv2.IMWRITE_JPEG_QUALITY,78])
        if not ok:
            return
        self.count += 1
        self.render_seconds += time.perf_counter()-start
        pts = observation.get('source_video_seconds')
        if pts is None:
            pts = packet.timestamp
        result = dict(session_id=self.session_id,frame_index=packet.identifier,
                      source_timestamp=pts,detections=observation['detections'],
                      observation=observation.get("observation"), camera_health=observation.get("camera_health"),
                      progress=min(1,max(0,packet.timestamp/duration)) if duration else 0,
                      frames_processed=observation.get("seq",self.count-1)+1,processing_fps=(observation.get("seq",self.count-1)+1)/max(.001,time.perf_counter()-self.started),
                      jpeg='data:image/jpeg;base64,'+base64.b64encode(encoded.tobytes()).decode(),
                      preview_render_drops=self.dropped_frames, produced_at=time.time(),preview_encoding_ms=self.render_seconds*1000/self.count)
        # Eight representative evidence frames maximum; never stored in PostgreSQL.
        if len(self.evidence)<8 and (not self.evidence or pts-self.evidence[-1]['source_timestamp'] >= max(1,duration/8)):
            self.evidence.append(result)
        with self.condition:
            if self.latest and self.latest.get("source_timestamp", -1) > pts:
                return
            self.sequence += 1
            self.latest = result
            self.condition.notify_all()

    def finish(self, lifecycle):
        self.flush()
        with self.condition:
            self.closed = True
            self.lifecycle = lifecycle
            self.condition.notify_all()

    def flush(self):
        with self.condition:
            self.stopping = True
            self.condition.notify_all()
        self.renderer.join(timeout=10)

    def next(self, after):
        with self.condition:
            self.condition.wait_for(lambda:self.sequence>after or self.closed,timeout=10)
            return self.sequence,self.latest,self.closed
