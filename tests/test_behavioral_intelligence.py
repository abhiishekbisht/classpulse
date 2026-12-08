"""Synthetic movement summaries and cached A/B/C role-profile comparison."""
import json
import unittest
from pathlib import Path

from classpulse.behavior import extract_behavioral_features
from classpulse.intelligence import RoleIntelligenceConfig
from classpulse.tracking import TrackObservation
from ml.replay_research import replay

ROOT=Path(__file__).resolve().parents[1]


def observations(samples, *, size=100, box_size=20):
    return [TrackObservation(t,(cx-box_size/2,cy-box_size/2,
                                cx+box_size/2,cy+box_size/2),.9)
            for t,cx,cy in samples]


def synthetic_cache(name, samples, *, teacher_present, calibration=True, size=(200,120)):
    width,height=size
    frames=[]
    for index,(timestamp,candidates) in enumerate(samples):
        predictions=[]
        for cx,cy in candidates or []:
            w,h=20,40
            predictions.append({"box":[cx-w/2,cy-h/2,cx+w/2,cy+h/2],"confidence":.95})
        gt=([pred["box"] for pred in predictions] if teacher_present else [])
        row=dict(id=str(index),recording=name,timestamp=timestamp,width=width,height=height,
                 reviewed=True,teacher_boxes=gt,teacher_predictions=predictions,
                 person_predictions=[],verifier_predictions=[])
        if not gt: row["verified_absent"]=True
        frames.append(row)
    period=min((b[0]-a[0] for a,b in zip(samples,samples[1:]) if b[0]>a[0]),default=.5)
    duration=samples[-1][0]+period
    data=dict(version="M3.3C-synthetic",split="validation",frames=frames,
              duration=duration,period=period,lecture_truth={"entry":[],"exit":[]})
    if calibration:
        data["camera_id"]="synthetic-camera"
        data["calibration_id"]="synthetic-room-v1"
        data["calibration"]={"teaching_zone":[[.05,.05],[.48,.05],[.48,.5],[.05,.5]],
            "seating_zone":[[.05,.45],[.95,.45],[.95,.95],[.05,.95]],
            "entrance_exit_line":{"start":[.5,.1],"end":[.5,.9],"positive_direction":"entry"}}
    return data


def scenario_suite():
    regular=[(i*.5,[(50,30)]) for i in range(6)]
    return [
        ("teacher_board",synthetic_cache("board",regular,teacher_present=True),True),
        ("teacher_walks_students",synthetic_cache("walk",[(i*.5,[(50+8*i,30+3*i)]) for i in range(6)],teacher_present=True),True),
        ("teacher_seated",synthetic_cache("seated_teacher",[(i*.5,[(145,82)]) for i in range(6)],teacher_present=True),True),
        ("student_seated",synthetic_cache("seated_student",[(i*.5,[(145,82)]) for i in range(6)],teacher_present=False),False),
        ("student_presents",synthetic_cache("student_board",regular,teacher_present=False),False),
        ("student_moves_desks",synthetic_cache("student_walk",[(i*.5,[(145-7*i,75+2*i)]) for i in range(6)],teacher_present=False),False),
        ("student_enters",synthetic_cache("student_entry",[(i*.5,[(145-10*i,65)]) for i in range(6)],teacher_present=False),False),
        ("two_teacher_candidates",synthetic_cache("two_teachers",[(i*.5,[(50,30),(76,30)]) for i in range(6)],teacher_present=True),True),
        ("teacher_occlusion",synthetic_cache("occlusion",[(0,[(50,30)]),(.5,[(50,30)]),(1,[]),(1.5,[]),(2,[(50,30)]),(2.5,[(50,30)]),(3,[(50,30)])],teacher_present=True),True),
        ("track_fragment",synthetic_cache("fragment",[(0,[(50,30)]),(.5,[(52,30)]),(1,[]),(1.5,[]),(2,[(54,30)]),(2.5,[(56,30)]),(3,[(58,30)])],teacher_present=True),True),
        ("crossing_candidates",synthetic_cache("crossing",[(i*.5,[(48+5*i,30),(78-5*i,30)]) for i in range(6)],teacher_present=True),True),
        ("bbox_jitter",synthetic_cache("jitter",[(i*.5,[(50+(i%2),30)]) for i in range(6)],teacher_present=True),True),
        ("camera_interruption",synthetic_cache("interruption",[(0,[(50,30)]),(.5,[(50,30)]),(1,[(50,30)]),(4,[(50,30)]),(4.5,[(50,30)]),(5,[(50,30)])],teacher_present=True),True),
        ("equivalent_sampling",None,True),
        ("identical_teacher_student_behavior",synthetic_cache("identical_teacher",regular,teacher_present=True),True),
    ]


class BehavioralIntelligenceTests(unittest.TestCase):
    def test_elapsed_time_motion_stationarity_and_rate_normalization(self):
        rates=[]
        for fps in (2,5,10):
            samples=[(i/fps,20+40*i/(fps),50) for i in range(fps+1)]
            features=extract_behavioral_features(observations(samples),width=100,height=100,timestamp=1)
            self.assertTrue(features.available)
            rates.append((features.normalized_trajectory_length,features.mean_image_velocity_diagonals_per_second,
                          features.movement_duration_seconds))
        for row in rates[1:]:
            for expected,actual in zip(rates[0],row): self.assertAlmostEqual(expected,actual,places=6)
        stationary=extract_behavioral_features(observations([(0,50,50),(.5,50,50),(2,50,50)]),
            width=100,height=100,timestamp=2)
        self.assertAlmostEqual(stationary.stationary_duration_seconds,2)
        self.assertEqual(stationary.normalized_trajectory_length,0)

    def test_jitter_deadband_gap_exclusion_and_no_path_bridge(self):
        jitter=extract_behavioral_features(observations([(0,50,50),(.5,51,50),(1,49,50),(1.5,50,50)]),
            width=100,height=100,timestamp=1.5)
        self.assertEqual(jitter.normalized_trajectory_length,0)
        gap=extract_behavioral_features(observations([(0,20,50),(.5,30,50),(4,90,50)]),
            width=100,height=100,timestamp=4,max_gap_seconds=2)
        self.assertEqual(gap.valid_intervals,1)
        self.assertEqual(gap.excluded_gap_count,1)
        self.assertIsNone(gap.normalized_net_displacement)
        self.assertLess(gap.normalized_trajectory_length,.1)

    def test_direction_changes_reversals_grid_coverage_and_resolution(self):
        forward_back=observations([(0,20,50),(.5,40,50),(1,60,50),(1.5,40,50),(2,20,50)])
        features=extract_behavioral_features(forward_back,width=100,height=100,timestamp=2)
        self.assertEqual(features.direction_changes,1)
        self.assertEqual(features.reversals,1)
        self.assertGreaterEqual(features.spatial_coverage_cells,3)
        doubled=observations([(0,40,100),(.5,80,100),(1,120,100)],size=200)
        larger=extract_behavioral_features(doubled,width=200,height=200,timestamp=1)
        base=extract_behavioral_features(observations([(0,20,50),(.5,40,50),(1,60,50)]),
            width=100,height=100,timestamp=1)
        self.assertAlmostEqual(base.normalized_trajectory_length,larger.normalized_trajectory_length)

    def test_stale_unreliable_truncated_and_occluded_tracks_are_conservative(self):
        rows=observations([(0,50,50),(.5,60,50)])
        stale=extract_behavioral_features(rows,width=100,height=100,timestamp=4,max_gap_seconds=2)
        self.assertFalse(stale.available); self.assertEqual(stale.reason,"behavior_evidence_stale")
        unstable=extract_behavioral_features(rows,width=100,height=100,timestamp=.5,continuity_reliable=False)
        self.assertFalse(unstable.available); self.assertEqual(unstable.reason,"unreliable_track_continuity")
        truncated=extract_behavioral_features(observations([(0,5,50),(.5,5,55)]),
            width=100,height=100,timestamp=.5)
        occluded=extract_behavioral_features(rows,width=100,height=100,timestamp=.5,occlusion_fraction=.8)
        self.assertLess(truncated.reliability,1)
        self.assertLess(occluded.reliability,1)
        fragment=extract_behavioral_features(observations([(.5,60,50)]),width=100,height=100,timestamp=.5)
        self.assertFalse(fragment.available)

    def test_profiles_do_not_fuse_behavioral_diagnostics_into_role_scores(self):
        profile_data=json.loads((ROOT/"configs/role_intelligence_profiles.json").read_text())["profiles"]
        profiles=[RoleIntelligenceConfig(**profile_data[key]) for key in
                  ("baseline","temporal_conservative","temporal_spatial")]
        samples=[(0,50,30),(.5,58,34),(1,66,38)]
        behavior=extract_behavioral_features(observations(samples),width=200,height=120,timestamp=1)
        self.assertGreater(behavior.normalized_trajectory_length,0)
        from classpulse.intelligence import CandidateEvidence,TeacherIntelligence
        outcomes=[]
        for profile in profiles:
            engine=TeacherIntelligence(config=profile)
            decision=None
            for t,_,_ in samples:
                decision=engine.update(t,[CandidateEvidence("track",t,.9,role_hint=1)])
            outcomes.append((decision.track_id,decision.candidate_scores["track"]))
        self.assertEqual(outcomes[0],outcomes[1])
        self.assertEqual(outcomes[1],outcomes[2])

    def test_cached_replay_compares_fifteen_required_scenarios_with_diagnostics_only(self):
        profiles=[RoleIntelligenceConfig(mode="baseline"),RoleIntelligenceConfig(mode="temporal"),
                  RoleIntelligenceConfig(mode="temporal_spatial")]
        variants=dict(tracking=True,context=True,person=False,verifier=False)
        results={}
        scenarios=scenario_suite()
        self.assertEqual(len(scenarios),15)
        for name,data,expected_teacher in scenarios:
            if name=="equivalent_sampling":
                data_by_rate={}
                for fps in (2,5,10):
                    points=[(round(i/fps,6),[(50+round(10*i/fps),30)]) for i in range(fps*2+1)]
                    data_by_rate[fps]=synthetic_cache(f"rate-{fps}",points,teacher_present=True)
            else: data_by_rate={"fixture":data}
            profile_rows={}
            for rate,cache in data_by_rate.items():
                for profile in profiles:
                    output=replay(cache,variants,threshold=.6,nms=1.0,role_profile=profile,
                                  behavioral_diagnostics=True)
                    control=replay(cache,variants,threshold=.6,nms=1.0,role_profile=profile,
                                   behavioral_diagnostics=False)
                    self.assertTrue(output["behavioral_evidence"]["enabled"])
                    self.assertIsNotNone(output["performance"]["role_update_p50_ms"])
                    self.assertEqual(output["role_confirmed_at"],control["role_confirmed_at"])
                    self.assertEqual(output["role_decision"],control["role_decision"])
                    self.assertEqual(output["event_types"],control["event_types"])
                    self.assertEqual(output["event_count"],control["event_count"])
                    self.assertEqual(output["unknown_seconds"],control["unknown_seconds"])
                    normalize_reports=lambda rows:[{k:v for k,v in row.items() if k!="evidence_event"}
                                                   for row in rows]
                    self.assertEqual(normalize_reports(output["reports"]),
                                     normalize_reports(control["reports"]))
                    profile_rows[(rate,profile.mode)]=output
            results[name]=profile_rows
        self.assertEqual([results["equivalent_sampling"][(fps,"temporal")]["role_confirmed_at"]
                          for fps in (2,5,10)],[1,1,1])
        # Same predictions yield the same role decision for teacher and student labels.
        teacher=results["identical_teacher_student_behavior"][("fixture","temporal_spatial")]
        student_data=synthetic_cache("identical_student",[(i*.5,[(50,30)]) for i in range(6)],teacher_present=False)
        student=replay(student_data,variants,threshold=.6,nms=1.0,
                       role_profile=profiles[2],behavioral_diagnostics=True)
        self.assertEqual(teacher["role_confirmed_at"],student["role_confirmed_at"])
        self.assertEqual(teacher["role_decision"]["track_id"],student["role_decision"]["track_id"])


if __name__=="__main__": unittest.main()
