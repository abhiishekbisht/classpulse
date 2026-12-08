import unittest
import json
from pathlib import Path

from classpulse.calibration import CameraCalibration
from classpulse.intelligence import CandidateEvidence, TeacherIntelligence
from classpulse.policy import Lecture, State
from classpulse.reporting import EvidenceRecord, ReportService, ReviewStatus
from classpulse.timebase import (LectureClock, SourceTimestamp, TimestampKind,
                                 TimestampNormalizer, detect_missing_frames)
from classpulse.tracking import Detection, TrackManager


class MilestonesTests(unittest.TestCase):
    def test_source_clock_and_gaps(self):
        normalizer = TimestampNormalizer()
        assert normalizer.normalize(SourceTimestamp(100, TimestampKind.UNIX_SECONDS)).source_seconds == 0
        assert normalizer.normalize(SourceTimestamp(102, TimestampKind.UNIX_SECONDS)).source_seconds == 2
        assert LectureClock(2, 60).to_lecture_seconds(5) == 63
        frames = detect_missing_frames([0, 1, 3], expected_interval=1)
        assert [(f.available, f.timestamp) for f in frames] == [(True, 0), (True, 1), (False, 2), (True, 3)]


    def test_bounded_anonymous_track_recovery(self):
        tracks = TrackManager(recovery_seconds=4)
        original = tracks.update([Detection(0, (0, 0, 10, 10), .8, "backend-1")])[0]
        recovered = tracks.update([Detection(3, (0, 0, 10, 10), .9, "backend-2")])[0]
        expired = tracks.update([Detection(8, (0, 0, 10, 10), .9, "backend-2")])[0]
        assert recovered.track_id == original.track_id
        assert recovered.observations[-1].recovered
        assert expired.track_id != original.track_id


    def test_candidate_resolution_and_unknown(self):
        selector = TeacherIntelligence(ambiguity_margin=.2)
        result = selector.update(0, [CandidateEvidence("A", 0, .95), CandidateEvidence("B", 0, .95)])
        assert result.status == "unknown_competing_candidates"
        assert selector.update(1, [CandidateEvidence("A", 1, .1)]).track_id is None


    def test_normalized_camera_configuration(self):
        config = json.loads(Path("configs/calibration.example.json").read_text())
        calibration = CameraCalibration.from_dict(config)
        assert calibration.in_teaching_zone((.5, .2))
        assert calibration.in_seating_zone((.5, .7))
        assert CameraCalibration.from_dict(calibration.to_dict()) == calibration


    def test_policy_defaults_and_idempotent_report_review(self):
        lecture = Lecture()
        assert (lecture.policy.grace, lecture.policy.attendance_deadline, lecture.policy.minimum_ratio) == (300, 900, .75)
        lecture.add(0, 600, State.NO_DATA)
        service = ReportService("lecture-1", preliminary_minutes=10)
        assert len(service.refresh(lecture, 600)) == 1
        record = service.refresh(lecture, 700)[0]
        assert record.report_id.endswith(":600")
        evidence = EvidenceRecord("ev-1", 600, "synthetic", "fixture://event")
        service.attach_evidence(record.report_id, evidence)
        reviewed = service.review(record.report_id, ReviewStatus.NEEDS_MORE_EVIDENCE, "Check source health")
        assert reviewed.review_status is ReviewStatus.NEEDS_MORE_EVIDENCE
        assert len(reviewed.evidence) == 1
