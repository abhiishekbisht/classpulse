"""Bounded, explicit measurements for recorded, synthetic, or neural inference."""
from __future__ import annotations

import math
import resource
import sys
from collections import deque
from time import perf_counter


def _percentile(values: list[float], percentile: float):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    low = math.floor(index)
    high = math.ceil(index)
    return ordered[low] if low == high else ordered[low] + (ordered[high] - ordered[low]) * (index - low)


class PerformanceRecorder:
    """Keep only a bounded latency window while accumulating run totals."""
    def __init__(self, *, mode: str, model_checksum: str | None, configuration: dict,
                 sampling_period: float, capacity: int = 600):
        if mode not in {"synthetic", "recorded_neural", "cached_replay"}:
            raise ValueError("measurement mode must be synthetic, recorded_neural, or cached_replay")
        if not math.isfinite(sampling_period) or sampling_period <= 0 or capacity < 1:
            raise ValueError("invalid performance sampling period or capacity")
        self.mode, self.model_checksum = mode, model_checksum
        self.configuration, self.sampling_period = dict(configuration), sampling_period
        self.samples = deque(maxlen=capacity)
        self.frames = self.candidates = self.retained_candidates = self.observed_frames = 0
        self.skipped_frames = 0
        self.model_initialization_ms = 0.0
        self.model_initialization_by_detector = {"teacher": 0.0, "person": 0.0}
        self.detector_latency_totals = {name: {key: 0.0 for key in
            ("preprocessing_ms", "inference_ms", "postprocessing_ms")}
            for name in ("teacher", "person")}
        self.association_overhead_ms = 0.0
        self.tracking_overhead_ms = 0.0
        self.tracking_samples = deque(maxlen=capacity)
        self.behavior_samples = deque(maxlen=capacity)
        self.role_samples = deque(maxlen=capacity)
        self.behavior_overhead_ms = self.role_overhead_ms = 0.0
        self.behavior_calls = self.role_calls = 0
        self.behavior_history_observations = 0
        self.active_track_count = self.lost_track_count = self.track_history_observations = 0
        self.person_candidates = self.associated_person_candidates = self.unmatched_person_candidates = 0
        self.latency_totals = {key: 0.0 for key in
            ("decode_ms", "preprocessing_ms", "inference_ms", "postprocessing_ms",
             "pipeline_overhead_ms", "total_ms")}
        self.started = self.last_timestamp = self.first_timestamp = None
        self.cold_first_frame_total_ms: float | None = None
        self.rss_start_bytes: int | None = None
        self.queue_wait_ms_total = 0.0
        self.backpressure_dropped_frames = 0
        self.publish_delays_ms = deque(maxlen=capacity)

    @staticmethod
    def _current_rss_bytes() -> int | None:
        try:
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform != "darwin" and rss < 10**9:
                rss *= 1024
            return int(rss)
        except (AttributeError, OSError):
            return None

    def begin(self):
        if self.started is None:
            self.started = perf_counter()
            self.rss_start_bytes = self._current_rss_bytes()

    def record_publish_delay(self, delay_ms: float) -> None:
        if math.isfinite(delay_ms) and delay_ms >= 0:
            self.publish_delays_ms.append(float(delay_ms))

    def record_pacing(self, *, queue_wait_ms: float = 0.0, dropped_frames: int = 0) -> None:
        if math.isfinite(queue_wait_ms) and queue_wait_ms >= 0:
            self.queue_wait_ms_total = float(queue_wait_ms)
        self.backpressure_dropped_frames = max(self.backpressure_dropped_frames, int(dropped_frames))

    def add_tracking(self, elapsed_ms: float, *, active_count: int, lost_count: int,
                     history_count: int) -> None:
        if (not math.isfinite(elapsed_ms) or elapsed_ms < 0 or min(active_count, lost_count, history_count) < 0):
            raise ValueError("invalid tracking performance sample")
        self.tracking_overhead_ms += elapsed_ms
        self.tracking_samples.append(elapsed_ms)
        self.active_track_count = max(self.active_track_count, active_count)
        self.lost_track_count = max(self.lost_track_count, lost_count)
        self.track_history_observations = max(self.track_history_observations, history_count)

    def add_behavior(self, elapsed_ms: float, *, history_count: int) -> None:
        if not math.isfinite(elapsed_ms) or elapsed_ms < 0 or history_count < 0:
            raise ValueError("invalid behavioral performance sample")
        self.behavior_overhead_ms += elapsed_ms
        self.behavior_calls += 1
        self.behavior_samples.append(elapsed_ms)
        self.behavior_history_observations = max(self.behavior_history_observations,history_count)

    def add_role(self, elapsed_ms: float) -> None:
        if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
            raise ValueError("invalid role-update performance sample")
        self.role_overhead_ms += elapsed_ms
        self.role_calls += 1
        self.role_samples.append(elapsed_ms)

    def add(self, *, timestamp: float, total_ms: float, decode_ms: float, preprocessing_ms=None,
            inference_ms=None, postprocessing_ms=None, candidate_count=0, retained_count=0,
            observed=False, skipped_frames=0, initialization_ms=0.0,
            detector_timings: dict | None = None, initialization_by_detector: dict | None = None,
            association_ms: float = 0.0, person_candidates: int = 0,
            associated_person_candidates: int = 0, unmatched_person_candidates: int = 0):
        if not math.isfinite(timestamp) or timestamp < 0 or not math.isfinite(total_ms) or total_ms < 0:
            raise ValueError("invalid performance sample")
        self.begin()
        if self.first_timestamp is None:
            self.first_timestamp = timestamp
        if self.cold_first_frame_total_ms is None:
            self.cold_first_frame_total_ms = float(total_ms)
        self.last_timestamp = timestamp
        self.model_initialization_ms = max(self.model_initialization_ms, initialization_ms or 0.0)
        for name, value in (initialization_by_detector or {}).items():
            if name in self.model_initialization_by_detector:
                self.model_initialization_by_detector[name] = max(
                    self.model_initialization_by_detector[name], value or 0.0)
        for name, values in (detector_timings or {}).items():
            if name in self.detector_latency_totals:
                for key in self.detector_latency_totals[name]:
                    self.detector_latency_totals[name][key] += values.get(key, 0.0) or 0.0
        self.association_overhead_ms += association_ms or 0.0
        self.person_candidates += person_candidates
        self.associated_person_candidates += associated_person_candidates
        self.unmatched_person_candidates += unmatched_person_candidates
        self.frames += 1
        self.candidates += candidate_count
        self.retained_candidates += retained_count
        self.observed_frames += int(observed)
        inferred_gaps = (max(0, round((timestamp - self.samples[-1]["timestamp"]) / self.sampling_period) - 1)
                         if self.samples else 0)
        self.skipped_frames += max(skipped_frames, inferred_gaps)
        self.samples.append(dict(timestamp=timestamp, total_ms=total_ms, decode_ms=decode_ms,
                                 preprocessing_ms=preprocessing_ms, inference_ms=inference_ms,
                                 postprocessing_ms=postprocessing_ms))
        self.latency_totals["decode_ms"] += decode_ms
        self.latency_totals["preprocessing_ms"] += preprocessing_ms or 0
        self.latency_totals["inference_ms"] += inference_ms or 0
        self.latency_totals["postprocessing_ms"] += postprocessing_ms or 0
        self.latency_totals["pipeline_overhead_ms"] += max(
            0.0, total_ms - (preprocessing_ms or 0) - (inference_ms or 0) - (postprocessing_ms or 0))
        self.latency_totals["total_ms"] += total_ms

    def snapshot(self, *, actual_device: str | None, actual_devices: dict | None = None):
        rows = list(self.samples)
        total = [r["total_ms"] for r in rows]
        warm_totals = total[1:] if (self.frames == len(rows) and len(rows) > 1) else total
        elapsed = max(0.0, perf_counter() - self.started) if self.started is not None else 0.0
        peak_memory = self._current_rss_bytes()
        rss_delta = (
            (peak_memory - self.rss_start_bytes)
            if (peak_memory is not None and self.rss_start_bytes is not None)
            else None
        )
        source_span = (
            max(0.0, float(self.last_timestamp) - float(self.first_timestamp))
            if (self.last_timestamp is not None and self.first_timestamp is not None)
            else 0.0
        )
        wall_fps = self.frames / elapsed if elapsed > 0 else 0.0
        requested_device = self.configuration.get("requested_device")
        actual_normalized = (actual_device or "").split(":")[0].lower()
        requested_normalized = str(requested_device or "").split(":")[0].lower()
        device_status = ("unreported" if not actual_device else
                         "match" if not requested_device or requested_normalized in {"auto", actual_normalized}
                         else "mismatch")
        devices = actual_devices or {"teacher":actual_device,"person":None}
        requested_devices = self.configuration.get("requested_devices", {"teacher":requested_device})
        device_status_by_detector = {}
        for name, actual in devices.items():
            requested = str(requested_devices.get(name) or "").split(":")[0].lower()
            actual_name = (actual or "").split(":")[0].lower()
            device_status_by_detector[name] = ("unreported" if not actual else
                "match" if not requested or requested in {"auto", actual_name} else "mismatch")
        return {"measurement_mode": self.mode, "model_checksum": self.model_checksum,
                "configuration": self.configuration, "actual_device": actual_device,
                "actual_devices": devices, "device_status_by_detector": device_status_by_detector,
                "device_status": device_status,
                "model_initialization_latency_ms": self.model_initialization_ms,
                "model_initialization_by_detector_ms": self.model_initialization_by_detector,
                "detector_latency_by_model_ms": self.detector_latency_totals,
                "association_overhead_latency_ms": self.association_overhead_ms,
                "tracking_update_latency_ms": self.tracking_overhead_ms,
                "tracking_update_p50_ms": _percentile(list(self.tracking_samples), .50),
                "tracking_update_p95_ms": _percentile(list(self.tracking_samples), .95),
                "behavioral_feature_extraction_latency_ms": self.behavior_overhead_ms,
                "behavioral_feature_extraction_mean_ms": (self.behavior_overhead_ms / self.behavior_calls
                    if self.behavior_calls else 0.0),
                "behavioral_feature_extraction_p50_ms": _percentile(list(self.behavior_samples),.50),
                "behavioral_feature_extraction_p95_ms": _percentile(list(self.behavior_samples),.95),
                "maximum_behavioral_history_observations": self.behavior_history_observations,
                "role_update_latency_ms": self.role_overhead_ms,
                "role_update_mean_ms": (self.role_overhead_ms / self.role_calls if self.role_calls else 0.0),
                "role_update_p50_ms": _percentile(list(self.role_samples),.50),
                "role_update_p95_ms": _percentile(list(self.role_samples),.95),
                "maximum_active_tracks": self.active_track_count,
                "maximum_lost_tracks": self.lost_track_count,
                "maximum_track_history_observations": self.track_history_observations,
                "generic_person_detections": self.person_candidates,
                "associated_person_detections": self.associated_person_candidates,
                "unmatched_person_detections": self.unmatched_person_candidates,
                "frames_processed": self.frames, "candidate_detections": self.candidates,
                "retained_candidate_detections": self.retained_candidates,
                "observation_coverage": self.observed_frames / self.frames if self.frames else 0.0,
                "skipped_frames": self.skipped_frames,
                "decode_latency_ms": self.latency_totals["decode_ms"],
                "preprocessing_latency_ms": self.latency_totals["preprocessing_ms"],
                "neural_inference_latency_ms": self.latency_totals["inference_ms"],
                "postprocessing_latency_ms": self.latency_totals["postprocessing_ms"],
                "pipeline_overhead_latency_ms": self.latency_totals["pipeline_overhead_ms"],
                "total_processing_latency_ms": self.latency_totals["total_ms"],
                "p50_total_latency_ms": _percentile(total, .50),
                "p95_total_latency_ms": _percentile(total, .95),
                "cold_first_frame_total_ms": self.cold_first_frame_total_ms,
                "warm_p50_total_ms": _percentile(warm_totals, .50),
                "warm_p95_total_ms": _percentile(warm_totals, .95),
                "source_sampling_fps": 1.0 / self.sampling_period if self.sampling_period > 0 else None,
                "wall_clock_seconds": elapsed,
                "wall_clock_fps": wall_fps,
                "effective_processing_fps": wall_fps,
                "realtime_factor": (source_span / elapsed) if (elapsed > 0 and source_span > 0) else None,
                "queue_wait_ms_total": self.queue_wait_ms_total,
                "backpressure_dropped_frames": self.backpressure_dropped_frames,
                "event_to_screen_p95_ms": _percentile(list(self.publish_delays_ms), .95),
                "rss_start_bytes": self.rss_start_bytes,
                "rss_delta_bytes": rss_delta,
                "peak_process_memory_bytes": peak_memory,
                "latency_window_frames": len(rows)}
