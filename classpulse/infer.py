"""Recorded-video baseline using approved local Ultralytics-compatible weights.
Does not infer confirmed departures from missing boxes. No identity recognition.
"""
import argparse
import math
from .calibration import CameraCalibration
import hashlib
import json
from threading import Event
from time import perf_counter
from pathlib import Path
from types import SimpleNamespace
from .detectors import Frame, LocalDetector, ModelSpec
from .session import Session
from .timebase import TimestampNormalizer, SourceTimestamp, TimestampKind
from .fusion import Fusion
from .registry import selected_teacher
from .recordings import RecordingCatalog, RecordingError
from .occurrences import get_occurrence, recording_window
from .inference_config import load_profiles
from .tracking import TrackingConfig
from .intelligence import RoleIntelligenceConfig

ROOT=Path(__file__).resolve().parents[1]
PROFILE_PATH=ROOT/'configs'/'inference_profiles.json'
TRACKING_PROFILE_PATH=ROOT/'configs'/'tracking_profiles.json'
ROLE_PROFILE_PATH=ROOT/'configs'/'role_intelligence_profiles.json'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--recording-id', required=True)
    p.add_argument('--occurrence-id', required=True)
    models = p.add_mutually_exclusive_group()
    models.add_argument('--weights', type=Path)
    models.add_argument('--model-config', type=Path)
    p.add_argument('--approved',action='store_true',help='Confirm permission for footage and model use')
    p.add_argument('--profile',default=None,help='Validated experimental inference profile (default: baseline)')
    p.add_argument('--confidence',type=float,help='Override role-confirmation threshold')
    p.add_argument('--candidate-confidence',type=float,help='Override raw detector candidate floor')
    p.add_argument('--nms-iou',type=float,help='Override experimental NMS IoU')
    p.add_argument('--device',default=None,help='Inference device (default: profile preferred device)')
    p.add_argument('--interval',type=float,help='Override profile sampling interval in seconds')
    p.add_argument('--budget-ms',type=float,help='Per-sample processing budget')
    p.add_argument('--resolution',type=int,help='Override profile input size, multiple of 32')
    p.add_argument('--person-cadence',type=int)
    p.add_argument('--person-config', type=Path)
    p.add_argument('--person-candidate-confidence',type=float)
    p.add_argument('--person-resolution',type=int)
    p.add_argument('--person-nms-iou',type=float)
    p.add_argument('--person-device',default=None)
    p.add_argument('--tracking-profile',choices=('baseline','lost_4s','lost_12s','iou_030','iou_045'),
                   default=None,help='Validated time-aware tracking profile (default: baseline)')
    p.add_argument('--role-profile',choices=('baseline','temporal_conservative','temporal_spatial'),default=None,
                   help='Teacher-role evidence profile (default: reproducible legacy baseline)')
    p.add_argument('--association-profile',choices=('P0','P1','P2','P3'))
    p.add_argument('--person-license-confirmed',action='store_true',
                   help='Confirm permission for using the AGPL-3.0 generic checkpoint in this project')
    p.add_argument('--association-iou',type=float)
    p.add_argument('--minimum-containment',type=float)
    p.add_argument('--max-center-distance',type=float)
    p.add_argument('--max-relative-area',type=float)
    p.add_argument('--association-ambiguity-margin',type=float)
    p.add_argument('--preliminary', action='store_true')
    p.add_argument('--room',default='Unspecified room')
    p.add_argument('--calibration', type=Path, help='Validated room geometry with a visible doorway')
    p.add_argument('--camera-id', help='Camera identifier used to check calibration ownership')
    p.add_argument('--behavioral-diagnostics',action='store_true',
                   help='Emit bounded image-space movement diagnostics without changing role decisions')
    p.add_argument('--diagnostic-candidates',action='store_true',
                   help='Stream all teacher candidates as JSONL without selecting one or generating lecture reports')
    args = p.parse_args()
    try:
        with RecordingCatalog(ROOT).analysis(args.recording_id) as source:
            occurrence = get_occurrence(ROOT, args.occurrence_id)
            args.duration, offset = recording_window(occurrence, args.recording_id)
            if source.duration + offset <= 0:
                p.error("The clip ends before the occurrence begins.")
            return _run(p, args, source, occurrence, offset)
    except (RecordingError, ValueError) as exc:
        p.error(str(exc))


def _run(p, args, source, occurrence, offset):
    baseline, profiles = load_profiles(PROFILE_PATH)
    profile_id = args.profile or baseline
    if profile_id not in profiles:
        p.error(f"Unknown profile {profile_id!r}; choose from {', '.join(sorted(profiles))}")
    profile = profiles[profile_id]
    profile_data = json.loads(PROFILE_PATH.read_text())
    tracking_data = json.loads(TRACKING_PROFILE_PATH.read_text())
    tracking_id = args.tracking_profile or tracking_data.get('defaults',{}).get('baseline')
    tracking_config = TrackingConfig()
    try:
        tracking_config = TrackingConfig(**tracking_data['profiles'][tracking_id])
    except (KeyError, TypeError, ValueError) as exc:
        p.error(f'Invalid tracking profile {tracking_id!r}: {exc}')
    role_data = json.loads(ROLE_PROFILE_PATH.read_text())
    role_id = args.role_profile or role_data.get('defaults',{}).get('baseline')
    role_config = RoleIntelligenceConfig()
    try:
        role_config = RoleIntelligenceConfig(**role_data['profiles'][role_id])
    except (KeyError, TypeError, ValueError) as exc:
        p.error(f'Invalid teacher-role profile {role_id!r}: {exc}')
    requested_device = args.device or profile_data.get('defaults', {}).get('preferred_device', 'cpu')
    candidate_confidence = profile.candidate_confidence if args.candidate_confidence is None else args.candidate_confidence
    role_confidence = profile.role_confirmation_confidence if args.confidence is None else args.confidence
    nms_iou = profile.nms_iou if args.nms_iou is None else args.nms_iou
    resolution = profile.image_size if args.resolution is None else args.resolution
    interval = 1/profile.sampling_fps if args.interval is None else args.interval
    association_values = dict(association_iou=.4,minimum_containment=.85,max_center_distance=.08,
                              max_relative_area=25.0,ambiguity_margin=.05)
    association_id = None
    experiment_config = None
    if args.association_profile:
        experiment_config = json.loads((ROOT/'configs'/'person_association_profiles.json').read_text())
        association = experiment_config['profiles'][args.association_profile]
        association_id = args.association_profile
        candidate_confidence = (args.candidate_confidence if args.candidate_confidence is not None
                                else association['teacher_candidate_confidence'])
        role_confidence = args.confidence if args.confidence is not None else association['teacher_role_confidence']
        nms_iou = args.nms_iou if args.nms_iou is not None else association['teacher_nms_iou']
        resolution = args.resolution if args.resolution is not None else association['image_size']
        interval = args.interval if args.interval is not None else 1/association['sampling_fps']
        if association['person_enabled']:
            args.person_config = args.person_config or Path('configs/person_detector.json')
            args.person_cadence = args.person_cadence or association['person_cadence']
        elif args.person_config:
            p.error(f"Association profile {association_id} is teacher-only; remove --person-config")
        for key in association_values:
            association_values[key] = association.get(key, association_values[key])
    for arg_name, key in (("association_iou","association_iou"),
                          ("minimum_containment","minimum_containment"),
                          ("max_center_distance","max_center_distance"),
                          ("max_relative_area","max_relative_area"),
                          ("association_ambiguity_margin","ambiguity_margin")):
        override = getattr(args,arg_name)
        if override is not None:
            association_values[key] = override
    person_spec = None
    person_threshold = person_nms_iou = None
    person_resolution = None
    person_device = None
    if args.person_config:
        person_data = json.loads(args.person_config.read_text())
        person_spec = ModelSpec.from_config(person_data, ROOT)
        if person_spec.label != 'person':
            p.error('The secondary detector must have explicit person semantics')
        if person_spec.task != 'detect' or person_spec.class_id is None:
            p.error('The generic person model config must pin its detection task and class ID')
        if person_data.get('provenance',{}).get('checkpoint_license') == 'AGPL-3.0' and not args.person_license_confirmed:
            p.error('This generic checkpoint declares AGPL-3.0. Confirm project license/use clearance with --person-license-confirmed before neural inference.')
        person_threshold = (args.person_candidate_confidence if args.person_candidate_confidence is not None
                            else person_data.get('candidate_confidence',candidate_confidence))
        person_nms_iou = args.person_nms_iou if args.person_nms_iou is not None else person_data.get('nms_iou',nms_iou)
        person_resolution = args.person_resolution if args.person_resolution is not None else person_data.get('image_size',resolution)
        person_device = args.person_device or requested_device
        person_threshold = float(person_threshold)
        person_nms_iou = float(person_nms_iou)
        person_resolution = int(person_resolution)
        if not 0 < person_threshold <= 1 or not 0 <= person_nms_iou <= 1:
            p.error('Person candidate confidence must be in (0, 1]; person NMS IoU must be in [0, 1]')
        if not 32 <= person_resolution <= 2048 or person_resolution % 32:
            p.error('Person resolution must be a multiple of 32 between 32 and 2048')
    if not 0 < candidate_confidence <= 1 or not 0 < role_confidence <= 1 or not 0 <= nms_iou <= 1:
        p.error('Candidate and role thresholds must be in (0, 1]; NMS IoU must be in [0, 1]')
    if not isinstance(requested_device, str) or not requested_device.strip():
        p.error('Device must be a non-empty backend device name')
    if not 32 <= resolution <= 2048 or resolution % 32:
        p.error('Resolution must be a multiple of 32 between 32 and 2048')
    person_cadence = args.person_cadence or 5
    if person_cadence < 1:
        p.error('Person cadence must be a positive integer')
    if args.budget_ms is not None and (not math.isfinite(args.budget_ms) or args.budget_ms <= 0):
        p.error('Processing budget must be finite and positive')
    geometry = None
    calibration_status = "calibration_unavailable"
    calibration_digest = None
    calibration_id = None
    if args.calibration:
        try:
            calibration_data=json.loads(args.calibration.read_text())
            geometry=CameraCalibration.from_dict(calibration_data)
            calibration_id=geometry.calibration_id
            usable,calibration_status=geometry.usable(camera_id=args.camera_id)
            calibration_digest=hashlib.sha256(json.dumps(geometry.to_dict(),sort_keys=True,separators=(',',':')).encode()).hexdigest()
            if not usable:
                print(f"Spatial calibration disabled: {calibration_status}; continuing without spatial assumptions.")
                geometry=None
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            calibration_status="calibration_invalid"
            geometry=None
            print(f"Spatial calibration disabled: invalid calibration ({exc}); continuing without spatial assumptions.")
    if (args.weights or args.person_config) and not args.approved:
        p.error('Confirm permission for the experimental model with --approved.')
    if args.model_config:
        spec = ModelSpec.from_config(json.loads(args.model_config.read_text()), ROOT)
    elif args.weights:
        spec = ModelSpec(args.weights.stem, "local", "ultralytics", args.weights, "teacher")
    else:
        spec = selected_teacher(ROOT)
    if spec.label != "teacher":
        p.error("The primary detector must have explicit teacher semantics")
    if not all(math.isfinite(x) and x > 0 for x in (interval, args.duration)):
        p.error("Duration and interval must be finite and positive")
    with spec.checkpoint.open("rb") as weights:
        digest = hashlib.file_digest(weights, "sha256").hexdigest()
    detector = LocalDetector(spec, candidate_confidence, requested_device,
                             candidate_threshold=candidate_confidence, resolution=resolution,
                             nms_iou=nms_iou)
    person_measurement = ({"identifier":person_spec.identifier,"version":person_spec.version,
                           "sha256":person_spec.sha256,"class_id":person_spec.class_id,
                           "candidate_confidence":person_threshold,"nms_iou":person_nms_iou,
                           "image_size":person_resolution,"requested_device":person_device,
                           "cadence":person_cadence} if person_spec else None)
    profile_record = dict(id=profile.identifier,image_size=resolution,candidate_confidence=candidate_confidence,
                          role_confirmation_confidence=role_confidence,nms_iou=nms_iou,
                          sampling_fps=1/interval,tracking_association_iou=tracking_config.association_iou,
                          tracking_profile=tracking_id,tracking_configuration=tracking_data['profiles'][tracking_id],
                          role_profile=role_id,role_configuration=role_data['profiles'][role_id],
                          camera_id=args.camera_id, calibration_id=calibration_id,
                          calibration_sha256=calibration_digest, calibration_status=calibration_status,
                          behavioral_diagnostics=args.behavioral_diagnostics,
                          association_profile=association_id,association=association_values,
                          primary_sha256=digest,generic_person=person_measurement)
    profile_fingerprint = hashlib.sha256(json.dumps(profile_record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    print(f"Inference model: {spec.identifier}@{spec.version}; device: {requested_device} (requested)")
    person = None
    if (person_spec is not None and person_threshold is not None
            and person_nms_iou is not None and person_resolution is not None
            and isinstance(person_device, str)):
        person = LocalDetector(
            person_spec, person_threshold, person_device,
            candidate_threshold=person_threshold, resolution=person_resolution,
            nms_iou=person_nms_iou,
        )
    fusion = Fusion(detector, person, cadence=person_cadence, resolution=resolution,
                   nms=None if args.diagnostic_candidates else nms_iou,
                   role_confirmation_confidence=role_confidence,
                   association=association_values['association_iou'],
                   minimum_containment=association_values['minimum_containment'],
                   max_center_distance=association_values['max_center_distance'],
                   max_relative_area=association_values['max_relative_area'],
                   ambiguity_margin=association_values['ambiguity_margin'],
                   preserve_teacher_candidates=person is not None,
                   budget_seconds=args.budget_ms/1000 if args.budget_ms else None,
                   measurement_mode='recorded_neural', configuration=dict(profile=profile_record,
                       requested_device=requested_device,
                       requested_devices={"teacher":requested_device,"person":person_device},
                       person_model=person_measurement,
                       fingerprint=profile_fingerprint, model=spec.identifier, version=spec.version),
                   sampling_period=interval)
    import cv2
    fusion.performance.model_checksum = digest
    source.check_access()
    cap=cv2.VideoCapture(source.decoder_path, cv2.CAP_FFMPEG)
    if not cap.isOpened(): p.error('Cannot open video')
    fps=cap.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(fps) or fps<=0:
        cap.release()
        p.error('Video has no valid frame rate')
    stride=max(1,round(fps*interval))
    period=stride/fps
    if args.diagnostic_candidates:
        iterator = recorded_frames(cap,cv2,fps,stride,SimpleNamespace(cancel=Event(),source_end=None,
                                       policy=SimpleNamespace(duration=args.duration)), offset, source.check_access)
        try:
            for item in diagnostic_candidates(iterator,fusion):
                print(json.dumps(item,allow_nan=False))
        finally:
            cap.release()
        actual_device = getattr(detector, 'actual_device', None)
        print(f"Candidate diagnostic complete; actual inference device: {actual_device if isinstance(actual_device, str) else 'not reported by backend'}")
        print(json.dumps(fusion.metrics_snapshot(),allow_nan=False))
        return
    session = Session(ROOT/'private-data'/'runtime', args.duration, period, fusion,
                      geometry=geometry, room=occurrence["room"], model=spec.identifier, version=spec.version,
                      checksum=digest, threshold=role_confidence, preliminary=args.preliminary,
                      role_confirmation_threshold=role_confidence,
                      tracking_association_iou=tracking_config.association_iou,
                      tracking_config=tracking_config,
                      role_intelligence_config=role_config,
                      role_profile_id=role_id, camera_id=args.camera_id or occurrence.get("camera_id"),
                      calibration_status=calibration_status, calibration_id=calibration_id,
                      behavioral_diagnostics=args.behavioral_diagnostics,
                      evidence_allowed=source.evidence_allowed,
                      evidence_retention_days=source.evidence_retention_days,
                      evidence_valid_until=source.evidence_valid_until)
    try:
        session.metadata.update(
            occurrence=dict(occurrence),
            source_id=args.recording_id,
            lecture_id=occurrence["lecture_id"],
            classroom_id=occurrence.get("classroom_id", occurrence["room"]),
            subject=occurrence.get("subject", "Unspecified subject"),
            teacher=occurrence["teacher"],
            date=occurrence.get("date"),
            timezone=occurrence.get("timezone"),
            period=occurrence.get("period"),
            scheduled_start=occurrence.get("start"),
            scheduled_end=occurrence.get("end"),
            schedule=f'{occurrence["start"]}–{occurrence["end"]}',
        )
        session.run(recorded_frames(cap,cv2,fps,stride,session,offset,source.check_access),frame_period=1/fps)
    finally:
        cap.release()
    actual_device = getattr(detector, 'actual_device', None)
    print(f"Session {session.id} {session.phase.value.lower()}; actual inference device: {actual_device if isinstance(actual_device, str) else 'not reported by backend'}")
    print(json.dumps(fusion.metrics_snapshot(),allow_nan=False))


def recorded_frames(cap,cv2,fps,stride,session,offset: float = 0,check_access=None):
    normalizer = TimestampNormalizer()
    previous = -1.
    origin = None
    index = 0
    decode_seconds = 0.0
    last_emitted = None
    while not session.cancel.is_set():
        read_started = perf_counter()
        if check_access:
            check_access()
        ok,image = cap.read()
        decode_seconds += perf_counter()-read_started
        if not ok:
            if index == 0:
                raise ValueError("Recording has no decodable frames")
            break
        pts = cap.get(cv2.CAP_PROP_POS_MSEC)/1000
        if origin is None:
            origin = pts if math.isfinite(pts) else 0.
        relative = pts-origin
        if not math.isfinite(relative) or relative <= previous:
            relative = max(index/fps,previous+1/fps)
        previous = relative
        stamp = normalizer.normalize(SourceTimestamp(relative,TimestampKind.RELATIVE_SECONDS))
        elapsed = stamp.source_seconds + offset
        session.source_end = min(session.policy.duration, elapsed + 1/fps)
        if elapsed >= session.policy.duration:
            break
        if elapsed >= 0 and (last_emitted is None or index - last_emitted >= stride):
            if check_access:
                check_access()
            skipped = 0 if last_emitted is None else max(0,index-last_emitted-1)
            yield Frame(index,elapsed,image,decode_seconds,skipped,source_pts_seconds=relative)
            decode_seconds = 0.0
            last_emitted = index
        index += 1


def diagnostic_candidates(frames, fusion):
    """Report every retained teacher candidate without lecture-role selection."""
    for frame in frames:
        candidates = fusion.predict(frame)
        def details(row):
            return {"box_xyxy":list(row.box),"raw_confidence":row.confidence,
                    "source_model":row.model,"class_id":row.class_id,
                    "source_timestamp":row.timestamp,"frame_id":row.frame_id,
                    "coordinate_reference":row.coordinate_reference,"track_id":row.track_id}
        yield {"frame_id":frame.identifier,"timestamp":frame.timestamp,
               "candidate_count":len(candidates),"role_selection":"not_applied",
               "teacher_candidates":[{"teacher":details(row.teacher),
                   "generic_person":details(row.person) if row.person else None,
                   "role_eligible":row.role_eligible,"ambiguous":row.ambiguous,
                   "association_state":row.association_state,
                   "competing_teacher_count":row.competing_teacher_count}
                   for row in candidates],
               "person_without_teacher_evidence":[details(row) for row in fusion.unmatched_people],
               "association_evidence":[{"state":row.state,"association_state":row.association_state,
                   "frame_id":row.frame_id,"timestamp":row.timestamp,
                   "teacher":details(row.teacher) if row.teacher else None,
                   "person":details(row.person) if row.person else None,
                   "score":row.score,"competing_teacher_count":row.competing_teacher_count}
                   for row in fusion.evidence]}


if __name__=='__main__':
    main()
