"""Progressive channel must never annotate a different packet or lose durable samples."""
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from classpulse.detectors import Frame, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.progressive import PreviewChannel
from classpulse.session import Session


def test_bounded_renderer_keeps_latest_packet_and_terminal():
    channel=PreviewChannel('test')
    for index in range(100):
        channel.publish(Frame(index,index/5,np.zeros((80,120,3),dtype=np.uint8)),
                        dict(seq=index,detections=[],source_video_seconds=index/5),20)
    channel.finish('COMPLETED')
    assert channel.pending is None
    assert channel.latest is not None
    assert channel.latest['frame_index']==99
    assert channel.latest['source_timestamp']==19.8
    assert channel.latest['frames_processed']==100
    assert channel.next(0)[2]
    assert not channel.renderer.is_alive()


def test_disconnected_preview_does_not_lose_observations():
    with TemporaryDirectory() as directory:
        channel=PreviewChannel('test')
        session=Session(Path(directory),1,.2,Fusion(SyntheticDetector({})),on_frame=channel.publish)
        result=session.run(Frame(i,i/5,np.zeros((80,120,3),dtype=np.uint8)) for i in range(5))
        channel.finish(result['lifecycle'])
        assert session._detection_store().count(session.id)==5
        assert result['lifecycle']=='COMPLETED'


def test_scheduled_evidence_keeps_boundary_frame_and_latest_preview():
    from classpulse.canonical_reports import DEFAULT_POLICY_SNAPSHOT

    channel = PreviewChannel("scheduled")
    channel.set_evidence_window(1200., 10., DEFAULT_POLICY_SNAPSHOT)
    for i, stamp in enumerate((289.8, 290., 290.2, 290.4, 291.)):
        frame = Frame(i, stamp, np.zeros((80, 120, 3), dtype=np.uint8))
        channel.publish(frame, dict(seq=i, detections=[], source_video_seconds=stamp,
                                    observation_state="unknown"), 1190.)
    channel.finish("COMPLETED")
    assert channel.evidence_landmarks[290.]["source_timestamp"] == 290.
    assert channel.latest is not None and channel.latest["source_timestamp"] == 291.
    assert channel.pending is None and channel.pending_evidence is None


def test_stop_closes_session_and_keeps_observations():
    with TemporaryDirectory() as directory:
        session=Session(Path(directory),10,.2,Fusion(SyntheticDetector({})))
        def packets():
            yield Frame(0,0,np.zeros((80,120,3),dtype=np.uint8))
            session.cancel.set()
            yield Frame(1,.2,np.zeros((80,120,3),dtype=np.uint8))
        result=session.run(packets())
        assert result['lifecycle']=='CANCELLED'
        assert session._detection_store().count(session.id)==1


def test_model_failure_is_visible():
    with TemporaryDirectory() as directory:
        class Broken:
            def predict(self, packet):
                raise RuntimeError('deliberate unavailable model')
        session=Session(Path(directory),1,.2,Broken())
        try:
            session.run([Frame(0,0,np.zeros((80,120,3),dtype=np.uint8))])
        except RuntimeError:
            pass
        assert session.snapshot['lifecycle']=='FAILED'
        assert 'deliberate unavailable model' in session.snapshot['error']
