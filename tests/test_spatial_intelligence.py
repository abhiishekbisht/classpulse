"""Focused room-geometry, spatial context, calibration and doorway regressions."""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
from statistics import median
from time import perf_counter
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from classpulse.calibration import CameraCalibration, DirectionalLine, DoorwayObserver
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.spatial import SpatialContext, box_footpoint
from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.session import Session

ROOT=Path(__file__).resolve().parents[1]


def room_config():
    return {
        "schema_version":2,"calibration_id":"room-a-v3","camera_id":"cam-a",
        "coordinate_space":"normalized_0_to_1","valid_until":"2099-12-31",
        "classroom_boundary":[[0,0],[1,0],[1,1],[0,1]],
        "teaching_zone":[[.05,.05],[.45,.05],[.45,.42],[.05,.42]],
        "teacher_desk":[[.08,.20],[.24,.20],[.24,.35],[.08,.35]],
        "seating_zone":[[.05,.55],[.65,.55],[.65,.95],[.05,.95]],
        "student_seating_areas":[[[.05,.55],[.65,.55],[.65,.95],[.05,.95]]],
        "movement_corridors":[[[.72,.15],[.87,.15],[.87,.85],[.72,.85]]],
        "entry_exit_doorway":[[[.88,.30],[.99,.30],[.99,.80],[.88,.80]]][0],
        "entrance_exit_line":{"start":[.92,.30],"end":[.92,.80],"positive_direction":"entry"},
        "occlusion_areas":[[[.45,.45],[.62,.45],[.62,.7],[.45,.7]]],
        "overlaps":[["teaching_zone","teacher_desk"],["seating_zone","student_seating_areas[0]"],
                    ["occlusion_areas[0]","seating_zone"],["occlusion_areas[0]","student_seating_areas[0]"]]
    }


class SpatialIntelligenceTests(unittest.TestCase):
    def test_spatial_profile_session_emits_explainable_diagnostics_and_uncalibrated_fallback(self):
        config=RoleIntelligenceConfig(mode="temporal_spatial")
        geometry=CameraCalibration.from_dict(room_config())
        predictions={i:[Prediction(i,t,(10,10,30,42),"fixture","1","teacher",.9,"synthetic")]
                     for i,t in enumerate((0,.5,1))}
        for cal,expected_status in ((geometry,"spatial_evidence_available"),(None,"calibration_unavailable")):
            with TemporaryDirectory() as tmp:
                fusion=Fusion(SyntheticDetector(predictions),nms=None,sampling_period=.5)
                session=Session(Path(tmp),2,.5,fusion,geometry=cal,camera_id="cam-a",
                    role_intelligence_config=config,role_profile_id="temporal_spatial")
                frames=(Frame(i,t,SimpleNamespace(shape=(100,100,3))) for i,t in enumerate((0,.5,1)))
                result=session.run(frames)
                self.assertEqual(result["spatial_evidence"]["status"],expected_status)
                self.assertIn("doorway_by_track",result["spatial_evidence"])
                if cal:
                    self.assertTrue(result["spatial_evidence"]["latest"])
                    self.assertGreaterEqual(result["spatial_evidence"]["processing_overhead_ms"],0)
                else:
                    rows=list(result["spatial_evidence"]["latest"].values())
                    self.assertTrue(rows)
                    self.assertEqual(rows[-1]["reason"],"calibration_unavailable")

    def test_session_records_source_crossing_time_after_track_dwell_confirmation(self):
        calibration=CameraCalibration.from_dict(room_config())
        centers=(95,91,89,89)
        times=(0,.5,1,2)
        predictions={i:[Prediction(i,t,(x-10,45,x+10,50),"fixture","1","teacher",.95,"synthetic")]
                     for i,(t,x) in enumerate(zip(times,centers))}
        with TemporaryDirectory() as tmp:
            fusion=Fusion(SyntheticDetector(predictions),nms=None,sampling_period=.5)
            session=Session(Path(tmp),3,.5,fusion,geometry=calibration,camera_id="cam-a")
            frames=(Frame(i,t,SimpleNamespace(shape=(100,100,3))) for i,t in enumerate(times))
            result=session.run(frames)
            self.assertEqual(result["doorway_entry"],1)
            entry=next(e for e in session.ledger.events(session.id) if e["event_type"]=="entry")
            self.assertEqual((entry["source_timestamp"],entry["confirmation_timestamp"]),(1,2))

    def test_fifteen_synthetic_sequences_compare_baseline_temporal_and_spatial_profiles(self):
        profile_data=json.loads((ROOT/"configs/role_intelligence_profiles.json").read_text())["profiles"]
        configs=[RoleIntelligenceConfig(**profile_data[key]) for key in
                 ("baseline","temporal_conservative","temporal_spatial")]
        scenarios=("teacher_board","teacher_desk","teacher_walks_seating","student_presents_board",
            "student_enters_doorway","teacher_approaches_no_crossing","teacher_crosses_and_leaves",
            "teacher_occluded_near_doorway","two_competing_candidates","teacher_seated_student_area",
            "mirrored_layout","resized_frame","missing_calibration","wrong_or_stale_calibration",
            "identical_teacher_student_spatial_behavior")
        self.assertEqual(len(scenarios),15)
        final={name:[] for name in scenarios}
        stable_confirmation_times=[]
        base_cal=CameraCalibration.from_dict(room_config())
        stale_data=room_config(); stale_data["valid_until"]="2000-01-01"
        stale_cal=CameraCalibration.from_dict(stale_data)
        mirror=lambda poly:[[1-x,y] for x,y in poly] if poly else None
        mirrored_data=room_config()
        for key in ("classroom_boundary","teaching_zone","teacher_desk","seating_zone","entry_exit_doorway"):
            mirrored_data[key]=mirror(mirrored_data[key])
        for key in ("student_seating_areas","movement_corridors","occlusion_areas"):
            mirrored_data[key]=[mirror(poly) for poly in mirrored_data[key]]
        mirrored_data["entrance_exit_line"]["start"]= [1-mirrored_data["entrance_exit_line"]["start"][0],.30]
        mirrored_data["entrance_exit_line"]["end"]= [1-mirrored_data["entrance_exit_line"]["end"][0],.80]
        mirror_cal=CameraCalibration.from_dict(mirrored_data)
        points={"teacher_board":(.2,.35),"teacher_desk":(.15,.35),"teacher_walks_seating":(.78,.5),
            "student_presents_board":(.2,.35),"student_enters_doorway":(.95,.5),
            "teacher_approaches_no_crossing":(.90,.5),"teacher_crosses_and_leaves":(.95,.5),
            "teacher_occluded_near_doorway":(.95,.5),"two_competing_candidates":(.2,.35),
            "teacher_seated_student_area":(.3,.7),"mirrored_layout":(.8,.35),
            "resized_frame":(.2,.35),"missing_calibration":(.2,.35),
            "wrong_or_stale_calibration":(.2,.35),"identical_teacher_student_spatial_behavior":(.2,.35)}
        for config in configs:
            for name in scenarios:
                engine=TeacherIntelligence(config=config)
                times=(0,.5,1,3.6) if name=="teacher_occluded_near_doorway" else (0,.5,1)
                stable_at=None
                calibration=(None if name=="missing_calibration" else stale_cal if name=="wrong_or_stale_calibration" else
                             mirror_cal if name=="mirrored_layout" else base_cal)
                context=SpatialContext(calibration,camera_id=("cam-b" if name=="wrong_or_stale_calibration" else "cam-a"))
                decision = None
                for t in times:
                    if name=="teacher_occluded_near_doorway" and t==3.6:
                        engine.update(2.6,[])
                    point=points[name]
                    if name=="teacher_crosses_and_leaves":
                        point=(.95,.5) if t==0 else (.91,.5) if t==.5 else (.89,.5)
                    frame_size=200 if name=="resized_frame" else 100
                    x,y=point
                    sample=context.observe("A",t,((x-.04)*frame_size,(y-.1)*frame_size,
                                                   (x+.04)*frame_size,y*frame_size),frame_size,frame_size)
                    available=sample.available
                    zones=set(sample.zone_membership) if available else set()
                    rows=[]
                    candidates=(('A',.9),('B',.9)) if name=="two_competing_candidates" else (('A',.9),)
                    for key,confidence in candidates:
                        spatial_hint=.5 if zones & {"teaching_zone","teacher_desk"} else .25 if any(z.startswith("movement_corridor_") for z in zones) else 0
                        if sample.student_area and "teaching_zone" in zones: spatial_hint=0
                        rows.append(CandidateEvidence(key,t,confidence,role_hint=1,
                            teaching_zone="teaching_zone" in zones,
                            spatial_hint=spatial_hint))
                    decision=engine.update(t,rows)
                    if name=="teacher_board" and decision.track_id and stable_at is None:
                        stable_at=t
                if name=="teacher_board": stable_confirmation_times.append(stable_at)
                assert decision is not None
                final[name].append(decision.track_id)
        self.assertEqual(stable_confirmation_times,[1,1,1])
        self.assertEqual(final["teacher_board"],["A"]*3)
        self.assertEqual(final["teacher_desk"],["A"]*3)
        self.assertEqual(final["teacher_walks_seating"],["A"]*3)
        self.assertEqual(final["student_presents_board"],["A"]*3)
        self.assertEqual(final["student_enters_doorway"],["A"]*3)
        self.assertEqual(final["two_competing_candidates"],[None]*3)
        self.assertEqual(final["teacher_occluded_near_doorway"],["A",None,None])
        self.assertEqual(final["identical_teacher_student_spatial_behavior"],["A"]*3)
        self.assertEqual(final["mirrored_layout"],["A"]*3)
        self.assertEqual(final["resized_frame"],["A"]*3)
        # Neither spatial context nor temporal persistence separates visually identical roles.
        false_student_confirmations=sum(final[name][i] is not None for name in
            ("student_presents_board","student_enters_doorway","identical_teacher_student_spatial_behavior")
            for i in range(3))
        self.assertEqual(false_student_confirmations,9)

    def test_normalized_footpoint_is_resolution_invariant_and_flags_truncation(self):
        a=box_footpoint((20,10,60,80),100,100)
        b=box_footpoint((40,20,120,160),200,200)
        self.assertEqual(a,b)
        point,reliability=box_footpoint((0,10,60,100),100,100)
        self.assertEqual(point,(.3,1.0))
        self.assertEqual(reliability,.7)

    def test_v2_regions_require_camera_identity_and_declared_overlap(self):
        cfg=room_config()
        cal=CameraCalibration.from_dict(cfg)
        self.assertEqual(cal.calibration_id,"room-a-v3")
        self.assertEqual(CameraCalibration.from_dict(cal.to_dict()),cal)
        missing=deepcopy(cfg); missing["overlaps"]=[]
        with self.assertRaisesRegex(ValueError,"declare intentional zone overlaps"):
            CameraCalibration.from_dict(missing)
        bad=deepcopy(cfg); bad.pop("camera_id")
        with self.assertRaisesRegex(ValueError,"requires camera_id"):
            CameraCalibration.from_dict(bad)

    def test_invalid_degenerate_self_intersecting_and_out_of_range_polygons_rejected(self):
        cfg=room_config()
        for polygon in ([[0,0],[.5,.5],[1,1]],
                        [[.1,.1],[.9,.9],[.1,.9],[.9,.1]],
                        [[0,0],[1.1,0],[1,.2]]):
            bad=deepcopy(cfg); bad["teaching_zone"]=polygon
            with self.subTest(polygon=polygon),self.assertRaises(ValueError):
                CameraCalibration.from_dict(bad)

    def test_stale_and_wrong_camera_calibration_disable_spatial_context(self):
        cal=CameraCalibration.from_dict(room_config())
        self.assertEqual(cal.usable(camera_id="cam-b")[1],"calibration_camera_mismatch")
        self.assertEqual(cal.usable(today=date(2100,1,1))[1],"calibration_stale")
        wrong=SpatialContext(cal,camera_id="cam-b")
        self.assertFalse(wrong.observe("t",0,(10,10,30,40),100,100).available)
        invalid=SpatialContext(None)
        self.assertEqual(invalid.reason,"calibration_unavailable")

    def test_legacy_calibration_round_trip_and_boundary_inclusion(self):
        cfg=json.loads((ROOT/"configs/calibration.example.json").read_text())
        cal=CameraCalibration.from_dict(cfg)
        self.assertEqual(CameraCalibration.from_dict(cal.to_dict()),cal)
        self.assertTrue(cal.in_teaching_zone((.30,.08)))

    def test_calibration_api_does_not_serve_example_geometry_as_active(self):
        import uuid
        from classpulse.classroom_timetable import ClassroomRepository
        repo = ClassroomRepository()
        room = repo.create_classroom(room_code=f"CAL-{uuid.uuid4().hex[:6]}", department="Test")
        try:
            self.assertIsNone(room["calibration"])
        finally:
            repo.delete_classroom(room["id"])

    def test_spatial_elapsed_zone_occupancy_transitions_distance_and_occlusion(self):
        cal=CameraCalibration.from_dict(room_config())
        ctx=SpatialContext(cal,camera_id="cam-a")
        first=ctx.observe("T1",0,(10,20,30,42),100,100)
        second=ctx.observe("T1",2,(10,20,30,42),100,100)
        self.assertIn("teaching_zone",second.zone_membership)
        assert second.time_in_zones is not None
        self.assertEqual(second.time_in_zones["teaching_zone"],2.0)
        self.assertEqual(second.distance_to_teaching_area_image,0.0)
        moved=ctx.observe("T1",4,(55,35,65,65),100,100)
        self.assertTrue(moved.transitions)
        assert moved.time_in_zones is not None
        self.assertGreater(moved.time_in_zones["teaching_zone"],0)
        self.assertGreater(moved.occlusion_fraction,0)
        self.assertIsNotNone(ctx.freshness("T1",4.5))
        self.assertEqual(len(ctx._samples["T1"]),3)

    def test_spatial_profile_is_explicit_bounded_and_does_not_override_unreliable_tracks(self):
        data=json.loads((ROOT/"configs/role_intelligence_profiles.json").read_text())
        spatial=RoleIntelligenceConfig(**data["profiles"]["temporal_spatial"])
        self.assertEqual(data["defaults"]["baseline"],"baseline")
        self.assertEqual(spatial.mode,"temporal_spatial")
        weak=TeacherIntelligence(config=spatial)
        result=None
        for t in (0,.5,1):
            result=weak.update(t,[CandidateEvidence("weak",t,.1,role_hint=0,spatial_hint=1)])
        assert result is not None
        self.assertIsNone(result.track_id)
        self.assertLess(result.candidate_scores["weak"],spatial.minimum_confidence)
        unreliable=TeacherIntelligence(config=spatial)
        result=unreliable.update(0,[CandidateEvidence("uncertain",0,.99,continuity_reliable=False,spatial_hint=1)])
        self.assertIsNone(result.track_id)
        self.assertEqual(result.reason,"unreliable_track_continuity")

    def test_student_area_is_neutral_and_spatial_evidence_does_not_disambiguate_same_behavior(self):
        data=json.loads((ROOT/"configs/role_intelligence_profiles.json").read_text())
        profiles=[RoleIntelligenceConfig(**data["profiles"][key]) for key in
                  ("baseline","temporal_conservative","temporal_spatial")]
        outcomes=[]
        for profile in profiles:
            selected=[]
            engine=TeacherIntelligence(config=profile)
            for t in (0,.5,1):
                decision=engine.update(t,[CandidateEvidence("same-track",t,.9,role_hint=1,
                    spatial_hint=.5,teaching_zone=False)])
                selected.append(decision.track_id)
            outcomes.append(selected[-1])
        self.assertEqual(outcomes,["same-track"]*3)

    def test_doorway_requires_finite_directional_crossing_dwell_and_reliable_continuity(self):
        line=DirectionalLine((.5,.2),(.5,.8),"entry")
        observer=DoorwayObserver(line,dwell=1,max_gap=2)
        self.assertIsNone(observer.update(0,(.65,.5)))
        self.assertIsNone(observer.update(1,(.5,.5)))
        self.assertEqual(observer.state,"near_doorway_line")
        self.assertIsNone(observer.update(2,(.35,.5)))
        self.assertEqual(observer.state,"crossing_pending_dwell")
        self.assertEqual(observer.update(3,(.30,.5)),("entry",2))
        self.assertEqual(observer.state,"confirmed_entry_crossing")
        past=DoorwayObserver(line,dwell=.5)
        past.update(0,(.65,.1))
        self.assertIsNone(past.update(1,(.35,.1)))
        self.assertEqual(past.state,"near_doorway")
        exit_observer=DoorwayObserver(line,dwell=.5)
        exit_observer.update(0,(.35,.5))
        self.assertIsNone(exit_observer.update(1,(.65,.5)))
        self.assertEqual(exit_observer.update(1.5,(.70,.5)),("exit",1))
        region=((.48,.4),(.52,.4),(.52,.6),(.48,.6))
        door=DoorwayObserver(line,dwell=.1,doorway_region=region)
        door.update(0,(.65,.7))
        self.assertIsNone(door.update(1,(.35,.7)))
        self.assertEqual(door.state,"near_doorway")
        uncertain=DoorwayObserver(line,dwell=.1)
        uncertain.update(0,(.65,.5))
        self.assertIsNone(uncertain.update(1,(.35,.5),continuity_reliable=False))
        self.assertEqual(uncertain.state,"uncertain_crossing")

    def test_disappearance_or_gap_near_doorway_never_confirms_a_crossing(self):
        observer=DoorwayObserver(DirectionalLine((.5,.2),(.5,.8)),dwell=.5,max_gap=2)
        observer.update(0,(.65,.5))
        self.assertIsNone(observer.update(1,(.35,.5)))
        self.assertIsNone(observer.update(5,(.35,.5)))
        self.assertEqual(observer.state,"gap_reset")

    def test_room_overlap_is_reported_as_membership_not_rejected(self):
        cal=CameraCalibration.from_dict(room_config())
        ctx=SpatialContext(cal,camera_id="cam-a")
        row=ctx.observe("presenter",0,(10,20,20,35),100,100)
        self.assertIn("teaching_zone",row.zone_membership)
        self.assertIn("teacher_desk",row.zone_membership)

    def test_spatial_processing_cost_measured_without_detector_or_gpu(self):
        ctx=SpatialContext(CameraCalibration.from_dict(room_config()),camera_id="cam-a")
        timings=[]
        for i in range(600):
            started=perf_counter()
            ctx.observe("T1",i*.05,(70,20,85,75),100,100)
            timings.append((perf_counter()-started)*1000)
        self.assertEqual(len(timings),600)
        self.measured_overhead_ms={"mean":sum(timings)/len(timings),"p50":median(timings),
                                   "p95":sorted(timings)[int(.95*(len(timings)-1))]}


if __name__=="__main__": unittest.main()
