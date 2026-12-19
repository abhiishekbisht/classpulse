import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from classpulse.detectors import Frame, LocalDetector, ModelError, ModelSpec, Prediction
from classpulse.fusion import Fusion
from classpulse.session import Session


class Rows:
    def __init__(self, rows=None, error=None):
        self.rows = rows or {}
        self.error = error
        self.calls = 0
        self.actual_device = "cpu"
        self.initialization_ms = 0.0
        self.last_timing = {"preprocessing_ms": 1.0, "inference_ms": 2.0, "postprocessing_ms": 1.0}

    def predict(self, frame):
        self.calls += 1
        if self.error:
            raise self.error
        return self.rows.get(frame.identifier, [])


def pred(frame_id, timestamp, box, *, model, label, confidence, class_id=0,
         coordinate="source_pixels_xyxy", track_id=None):
    return Prediction(frame_id,timestamp,box,model,"fixture",label,confidence,"synthetic",
                      track_id=track_id,class_id=class_id,coordinate_reference=coordinate)


def frame(identifier=0, timestamp=0):
    return Frame(identifier,timestamp,SimpleNamespace(shape=(200,200,3)))


def dual(teacher_rows, person_rows, **kwargs):
    return Fusion(Rows(teacher_rows),Rows(person_rows),nms=None,preserve_teacher_candidates=True,
                  cadence=1,association=.4,**kwargs)


class PersonAssociationTests(unittest.TestCase):
    def test_experiment_profiles_pin_both_models_and_keep_dual_mode_opt_in(self):
        root = Path(__file__).resolve().parents[1]
        profiles = json.loads((root / "configs/person_association_profiles.json").read_text())
        self.assertEqual(profiles["primary_sha256"],
                         "2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515")
        self.assertEqual(profiles["generic_person_sha256"],
                         "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1")
        self.assertFalse(profiles["profiles"]["P0"]["person_enabled"])
        self.assertFalse(profiles["profiles"]["P1"]["person_enabled"])
        self.assertEqual(profiles["profiles"]["P2"]["person_cadence"], 1)
        self.assertEqual(profiles["profiles"]["P3"]["person_cadence"], 5)

    def test_exact_teacher_person_pair_associates_without_confidence_fusion(self):
        teacher = pred(0,0,(20,20,70,100),model="E02",label="teacher",confidence=.51)
        person = pred(0,0,(20,20,70,100),model="coco",label="person",confidence=.98,track_id="P7")
        fusion = dual({0:[teacher]},{0:[person]})
        rows = fusion.predict(frame())
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0].association_state,"teacher_person_associated")
        self.assertEqual(rows[0].teacher.confidence,.51)
        assert rows[0].person is not None
        self.assertEqual(rows[0].person.confidence,.98)
        self.assertEqual(rows[0].person.model,"coco")
        self.assertEqual(rows[0].person.class_id,0)
        self.assertEqual(rows[0].person.track_id,"P7")
        self.assertEqual(rows[0].teacher.timestamp,rows[0].person.timestamp)
        self.assertEqual(rows[0].teacher.coordinate_reference,rows[0].person.coordinate_reference)
        self.assertEqual(fusion.evidence[0].association_state,"teacher_person_associated")

    def test_two_teachers_and_two_people_stay_independent(self):
        teachers=[pred(0,0,(5,10,35,70),model="E02",label="teacher",confidence=.8),
                  pred(0,0,(100,10,135,70),model="E02",label="teacher",confidence=.7)]
        people=[pred(0,0,(5,10,35,70),model="coco",label="person",confidence=.99,track_id="P1"),
                pred(0,0,(100,10,135,70),model="coco",label="person",confidence=.85,track_id="P2")]
        fusion=dual({0:teachers},{0:people})
        result=fusion.predict(frame())
        self.assertEqual(len(result),2)
        self.assertEqual({r.person.track_id for r in result if r.person is not None},{"P1","P2"})
        self.assertTrue(all(r.competing_teacher_count==2 for r in result))
        self.assertTrue(all(r.association_state=="teacher_person_associated" for r in result))
        self.assertTrue(all(e.state=="multiple_competing_teacher_candidates" for e in fusion.evidence))
        self.assertTrue(all(e.association_state=="teacher_person_associated" for e in fusion.evidence))

    def test_equal_overlapping_person_matches_are_ambiguous_not_confidence_ranked(self):
        teacher=pred(0,0,(50,30,100,130),model="E02",label="teacher",confidence=.8)
        persons=[pred(0,0,(50,30,100,130),model="coco",label="person",confidence=.99,track_id="high"),
                 pred(0,0,(50,30,100,130),model="coco",label="person",confidence=.1,track_id="low")]
        fusion=dual({0:[teacher]},{0:persons})
        result=fusion.predict(frame())
        self.assertIsNone(result[0].person)
        self.assertTrue(result[0].ambiguous)
        self.assertEqual(result[0].association_state,"ambiguous_association")
        self.assertEqual({p.track_id for p in fusion.unmatched_people},{"high","low"})

    def test_one_person_cannot_attach_to_two_overlapping_teacher_candidates(self):
        teachers=[pred(0,0,(40,30,100,130),model="E02",label="teacher",confidence=.8),
                  pred(0,0,(40,30,100,130),model="E02",label="teacher",confidence=.7)]
        person=pred(0,0,(40,30,100,130),model="coco",label="person",confidence=.99)
        fusion=dual({0:teachers},{0:[person]})
        result=fusion.predict(frame())
        self.assertEqual(len(result),2)
        self.assertTrue(all(row.person is None and row.ambiguous for row in result))
        self.assertEqual(len(fusion.unmatched_people),1)
        self.assertEqual([row.state for row in fusion.evidence[:2]],
                         ["multiple_competing_teacher_candidates"]*2)

    def test_containment_and_center_geometry_can_match_different_box_scales(self):
        teacher=pred(0,0,(85,50,115,110),model="E02",label="teacher",confidence=.55)
        person=pred(0,0,(70,35,130,135),model="coco",label="person",confidence=.9)
        result=dual({0:[teacher]},{0:[person]}).predict(frame())
        self.assertEqual(result[0].association_state,"teacher_person_associated")
        self.assertEqual(result[0].teacher.confidence,.55)

    def test_weak_geometric_match_stays_unmatched_and_person_stays_anonymous(self):
        teacher=pred(0,0,(5,5,30,40),model="E02",label="teacher",confidence=.8)
        person=pred(0,0,(150,150,180,190),model="coco",label="person",confidence=.99)
        fusion=dual({0:[teacher]},{0:[person]})
        result=fusion.predict(frame())
        self.assertIsNone(result[0].person)
        self.assertEqual(result[0].association_state,"teacher_without_person")
        self.assertEqual(fusion.unmatched_people,[person])
        self.assertEqual(fusion.evidence[-1].state,"person_without_teacher_evidence")

    def test_person_only_observation_cannot_confirm_teacher_role(self):
        person=pred(0,0,(20,20,70,100),model="coco",label="person",confidence=.99)
        diagnostic=dual({}, {0:[person]})
        diagnostic.predict(frame(0,0))
        self.assertEqual(diagnostic.evidence[0].state,"person_without_teacher_evidence")
        fusion=dual({}, {0:[person]})
        with TemporaryDirectory() as tmp:
            result=Session(Path(tmp),2,1,fusion).run([frame(0,0),frame(1,1)])
        self.assertIsNone(result["role_confirmed_at"])
        self.assertEqual(result["totals"]["present"],0)

    def test_coordinate_reference_mismatch_is_not_associated(self):
        teacher=pred(0,0,(20,20,70,100),model="E02",label="teacher",confidence=.8)
        person=pred(0,0,(20,20,70,100),model="coco",label="person",confidence=.99,
                    coordinate="resized_pixels_xyxy")
        fusion=dual({0:[teacher]},{0:[person]})
        result=fusion.predict(frame())
        self.assertIsNone(result[0].person)
        self.assertEqual(result[0].association_state,"coordinate_mismatch")
        self.assertTrue(any(e.state=="coordinate_mismatch" for e in fusion.evidence))

    def test_stale_timestamp_or_frame_observation_is_never_reused(self):
        teacher=pred(0,1,(20,20,70,100),model="E02",label="teacher",confidence=.8)
        stale=pred(0,0,(20,20,70,100),model="coco",label="person",confidence=.99)
        fusion=dual({0:[teacher]},{0:[stale]})
        result=fusion.predict(frame(0,1))
        self.assertIsNone(result[0].person)
        self.assertEqual(result[0].association_state,"stale_person_observation")
        self.assertEqual(fusion.evidence[0].state,"stale_person_observation")
        self.assertEqual(fusion.unmatched_people,[])

    def test_secondary_failure_is_recorded_and_teacher_candidate_survives(self):
        teacher=pred(0,0,(20,20,70,100),model="E02",label="teacher",confidence=.8)
        fusion=Fusion(Rows({0:[teacher]}),Rows(error=ModelError("synthetic person failure")),nms=None,
                      preserve_teacher_candidates=True,cadence=1)
        result=fusion.predict(frame())
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].association_state,"secondary_detector_failed")
        assert fusion.secondary_error is not None
        self.assertIn("synthetic person failure",fusion.secondary_error)
        self.assertIsNone(fusion.person)

    def test_empty_observations_are_explicit_and_person_frequency_has_no_stale_match(self):
        empty=dual({0:[]},{0:[]})
        empty.predict(frame())
        self.assertEqual(empty.evidence[0].state,"no_detections_observed")

        teacher=pred(1,1,(20,20,70,100),model="E02",label="teacher",confidence=.8)
        person=pred(1,1,(20,20,70,100),model="coco",label="person",confidence=.99)
        fusion=Fusion(Rows({1:[teacher]}),Rows({0:[person]}),nms=None,
                      preserve_teacher_candidates=True,cadence=2)
        fusion.predict(frame(0,0))
        result=fusion.predict(frame(1,1))
        self.assertIsNone(result[0].person)
        self.assertEqual(result[0].association_state,"person_observation_missing")
        self.assertEqual(fusion.unmatched_people,[])

    def test_deterministic_one_to_one_matching(self):
        teachers=[pred(0,0,(10,10,60,100),model="E02",label="teacher",confidence=.8),
                  pred(0,0,(90,10,140,100),model="E02",label="teacher",confidence=.7)]
        persons=[pred(0,0,(10,10,60,100),model="coco",label="person",confidence=.5,track_id="A"),
                 pred(0,0,(90,10,140,100),model="coco",label="person",confidence=.5,track_id="B")]
        assignments=[]
        for _ in range(3):
            result=dual({0:teachers},{0:persons}).predict(frame())
            assignments.append(tuple(row.person.track_id for row in result if row.person is not None))
        self.assertEqual(assignments,[("A","B")]*3)

    def test_generic_model_class_id_and_task_are_checked_against_metadata(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"person.pt"
            path.touch()
            model=Mock(names={0:"person",1:"bicycle"},task="detect")
            spec=ModelSpec("person-model","fixture","ultralytics",path,"person",task="detect",class_id=0)
            detector=LocalDetector(spec,.2,"cpu",loader=lambda _:model)
            # Task and class map are validated before inference; a second fake call is unnecessary.
            detector._load()
            self.assertEqual(detector.class_id,0)
            bad=LocalDetector(ModelSpec("person-model","fixture","ultralytics",path,"person",
                                       task="segment",class_id=0),.2,"cpu",loader=lambda _:model)
            with self.assertRaises(ModelError):
                bad._load()
            wrong_id=LocalDetector(ModelSpec("person-model","fixture","ultralytics",path,"person",
                                            task="detect",class_id=1),.2,"cpu",loader=lambda _:model)
            with self.assertRaises(ModelError):
                wrong_id._load()


if __name__=="__main__":
    unittest.main()
