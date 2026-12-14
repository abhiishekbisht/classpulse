"""A bounded latest-frame channel, independent from durable observations."""
import base64
import threading
import time
import cv2

class PreviewChannel:
    def __init__(self, session_id, mode='live'):
        self.session_id, self.mode = session_id, mode
        self.condition = threading.Condition()
        self.latest, self.sequence, self.closed = None, 0, False
        self.started = time.perf_counter()
        self.count, self.render_seconds = 0, 0.0
        self.evidence = []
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

    def _render_loop(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.pending is not None or self.stopping)
                if self.pending is None and self.stopping:
                    return
                item, self.pending = self.pending, None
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
        for det in observation['detections']:
            box = det.get('box_xyxy') or det.get('bbox')
            if not box:
                continue
            x1,y1,x2,y2 = [int(v) for v in box]
            conf = float(det.get('confidence') or 0.0)
            if det.get("kind") == "other_person":
                color = (232, 169, 120)
                role_tag = "person"
            else:
                color = (161, 215, 105) if conf >= 0.90 else ((101, 188, 229) if conf >= 0.70 else (120, 139, 232))
                role_tag = "role" if det.get("role_confirmed") else "candidate"
            cv2.rectangle(canvas,(x1,y1),(x2,y2),color,2)
            label = f"{det.get('track_id') or 'det'} {conf*100:.1f}% {role_tag}"
            cv2.putText(canvas,label,(x1,max(18,y1-8)),cv2.FONT_HERSHEY_SIMPLEX,.5,color,1,cv2.LINE_AA)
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
                      progress=min(1,max(0,packet.timestamp/duration)) if duration else 0,
                      frames_processed=observation.get("seq",self.count-1)+1,processing_fps=(observation.get("seq",self.count-1)+1)/max(.001,time.perf_counter()-self.started),
                      jpeg='data:image/jpeg;base64,'+base64.b64encode(encoded).decode(),
                      preview_render_drops=self.dropped_frames, produced_at=time.time(),preview_encoding_ms=self.render_seconds*1000/self.count)
        # Eight representative evidence frames maximum; never stored in PostgreSQL.
        if len(self.evidence)<8 and (not self.evidence or pts-self.evidence[-1]['source_timestamp'] >= max(1,duration/8)):
            self.evidence.append(result)
        with self.condition:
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
