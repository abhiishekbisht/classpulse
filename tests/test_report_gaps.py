import pytest
from classpulse.analysis_report import observation_timeline


def test_capture_gap_does_not_extend_role_support():
    rows = [dict(source_video_seconds=1, role_confirmed=True, camera_health='healthy'),
            dict(source_video_seconds=10, role_confirmed=False, camera_health='healthy')]
    timeline = observation_timeline(rows, 12, .2)
    supported = sum(i['end']-i['start'] for i in timeline if i['state']=='model_supported_role')
    assert supported == pytest.approx(.2)
    assert sum(i['end']-i['start'] for i in timeline) == pytest.approx(12)
    assert timeline[0] == dict(start=0, end=1, state='no_data')


def test_empty_recording_is_no_data():
    assert observation_timeline([], 10, .2) == [dict(start=0, end=10, state='no_data')]


def test_no_data_cannot_support_role_even_with_stale_flag():
    rows = [dict(source_video_seconds=0, role_confirmed=True, camera_health='no_data')]
    assert all(i['state']=='no_data' for i in observation_timeline(rows, 1, .2))


def test_generate_report_paginates_above_20000_observations(tmp_path, monkeypatch):
    from classpulse import analysis_report

    class FakeRepo:
        def analysis_snapshot(self, identifier):
            return dict(
                source_id=None,
                source_mode='live_feed',
                sanitized_url='rtsp://127.0.0.1:8554/classroom',
                duration=4200.0,
                performance=dict(configuration=dict(sampling_fps=5)),
            )

        def get_recording(self, source_id):
            return None

        def observation_count(self, identifier):
            return 20500

        def iter_observations(self, identifier, batch_size=5000):
            for start_idx in range(0, 20500, 5000):
                end_idx = min(20500, start_idx + 5000)
                yield [
                    dict(
                        seq=i,
                        source_video_seconds=i * 0.2,
                        confidence=0.92,
                        candidate_count=1,
                        role_confirmed=True,
                        observation_state='model_supported_role',
                        camera_health='healthy',
                        detections=[],
                    )
                    for i in range(start_idx, end_idx)
                ]

        def add_output(self, identifier, kind, path):
            pass

    monkeypatch.setattr(analysis_report, 'StudioRepository', FakeRepo)
    report = analysis_report.generate_report(tmp_path, 'sess-large')
    assert report['detection_summary']['analyzed_frames'] == 20500
    assert report['detection_summary']['supported_role_observations'] == 20500
    assert report['observations_truncated'] is True
    assert len(report['observations']) == 20000
    csv_lines = (tmp_path / 'private-data/outputs/sess-large/observations.csv').read_text().splitlines()
    assert len(csv_lines) == 20501
