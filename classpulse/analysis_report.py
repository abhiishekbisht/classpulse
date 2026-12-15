"""Technical video reports built exclusively from persisted session observations."""
import base64
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from .repositories import StudioRepository


def observation_timeline(rows, duration, step):
    """Credit each sample for at most one sampling interval; preserve missing time."""
    timeline = []
    cursor = 0.0
    for index, row in enumerate(rows):
        start = min(duration, max(cursor, float(row.get('source_video_seconds') or 0)))
        if start > cursor:
            timeline.append(dict(start=cursor, end=start, state='no_data'))
        next_start = float(rows[index+1].get('source_video_seconds') or 0) if index+1 < len(rows) else duration
        end = min(duration, max(start, next_start), start + step)
        state = ('no_data' if row.get('camera_health') == 'no_data' else
                 'model_supported_role' if row.get('role_confirmed') else 'uncertain')
        if end > start:
            timeline.append(dict(start=start, end=end, state=state))
        cursor = end
    if cursor < duration:
        timeline.append(dict(start=cursor, end=duration, state='no_data'))
    return timeline


def generate_report(root, identifier, channel=None):
    repo = StudioRepository()
    snapshot = repo.analysis_snapshot(identifier)
    if not snapshot:
        raise ValueError('Analysis session not found')
    recording = repo.get_recording(snapshot['source_id']) if snapshot.get('source_id') else None
    total = repo.observation_count(identifier)
    duration = float(snapshot.get('duration',0))
    step = 1 / float(snapshot.get('performance',{}).get('configuration',{}).get('sampling_fps',5))
    folder=Path(root)/'private-data/outputs'/identifier
    folder.mkdir(parents=True,exist_ok=True)
    csv_path=folder/'observations.csv'
    rows_for_json = []
    timeline_inputs = []
    supported = 0
    uncertain = 0
    valid_observations = 0
    person_counts = []
    with csv_path.open('w',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=['seq','source_video_seconds','confidence','candidate_count','role_confirmed','observation_state','camera_health','detections'])
        writer.writeheader()
        for batch in repo.iter_observations(identifier, batch_size=5000):
            for r in batch:
                writer.writerow({k:json.dumps(r[k]) if k=='detections' else r.get(k) for k in writer.fieldnames})
                if len(rows_for_json) < 20000:
                    rows_for_json.append(r)
                timeline_inputs.append(dict(
                    source_video_seconds=r.get('source_video_seconds'),
                    role_confirmed=r.get('role_confirmed'),
                    camera_health=r.get('camera_health'),
                ))
                if r.get('role_confirmed'):
                    supported += 1
                elif r.get('camera_health') != 'no_data':
                    uncertain += 1
                if r.get('camera_health') != 'no_data':
                    valid_observations += 1
                person_counts.append(len(r.get('detections') or []))
    timeline = observation_timeline(timeline_inputs, duration, step)
    observed_seconds = sum(i['end']-i['start'] for i in timeline if i['state'] == 'model_supported_role')
    uncertain_seconds = sum(i['end']-i['start'] for i in timeline if i['state'] != 'model_supported_role')
    recording_meta = (
        dict(filename=recording.original_filename, duration=recording.duration_seconds,
             width=recording.width, height=recording.height, source_fps=recording.source_fps)
        if recording else
        dict(
            filename=(snapshot.get('sanitized_url') or 'Live RTSP stream (not recorded)')
            if snapshot.get('source_mode') == 'live_feed'
            else 'Live webcam (not recorded)',
            duration=duration,
            width=snapshot.get('frame_width'),
            height=snapshot.get('frame_height'),
            source_fps=None,
        )
    )
    lecture_punctuality = None
    if isinstance(snapshot.get('lecture_context'), dict) and snapshot['lecture_context'].get('occurrence_id'):
        try:
            from .punctuality import LecturePunctualityEngine
            lecture_punctuality = LecturePunctualityEngine().get_occurrence_status(snapshot['lecture_context']['occurrence_id'])
        except Exception:
            lecture_punctuality = None
    report = dict(session_id=identifier,generated_at=datetime.now(timezone.utc).isoformat(),
        recording=recording_meta,
        lecture_context=snapshot.get('lecture_context'),
        lecture_punctuality=lecture_punctuality,
        detection_summary=dict(analyzed_frames=total,valid_observations=valid_observations,
            person_counts=person_counts[:20000],supported_role_observations=supported,
            uncertain_observations=uncertain,observed_role_seconds=min(duration,observed_seconds),
            role_duration_bounds_seconds=[min(duration,observed_seconds),min(duration,observed_seconds+uncertain_seconds)]),
        timeline=timeline,
        model=dict(version=snapshot.get('model_version'),sha256=snapshot.get('model_sha256'),
            configuration=snapshot.get('performance',{}).get('configuration'),actual_device=snapshot.get('performance',{}).get('actual_device'),tracker=snapshot.get('tracker','anonymous temporal tracker')),
        performance=snapshot.get('performance',{}),accuracy='Not independently evaluated',
        limitations=['Model role support is not a human-reviewed teacher identity.','No timetable or attendance judgment is made.',
            'Unknown observations are not confirmed absence.','Accuracy: Not independently evaluated.'],observations=rows_for_json,
        observations_truncated=(total > len(rows_for_json)))
    evidence=[]
    if channel:
        for i,frame in enumerate(channel.evidence):
            name=f'evidence-{i:02}.jpg'
            (folder/name).write_bytes(base64.b64decode(frame['jpeg'].split(',',1)[1]))
            evidence.append(dict(path=name,source_timestamp=frame['source_timestamp'],detections=frame['detections']))
        report['performance']['preview_encoding_ms']=channel.render_seconds*1000/max(1,channel.count)
    report['evidence']=evidence
    json_path=folder/'report.json'
    json_path.write_text(json.dumps(report,indent=2))
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image,Table,TableStyle
    styles=getSampleStyleSheet(); story=[]
    def paragraph(text,style='BodyText'):
        story.append(Paragraph(escape(str(text)),styles[style]));story.append(Spacer(1,8))
    paragraph('ClassPulse Studio — Video Analysis Report','Title')
    paragraph('Session '+identifier)
    for title,key in [('Recording information','recording'),('Detection summary','detection_summary'),('Model information','model'),('Performance','performance')]:
        paragraph(title,'Heading2')
        for name,value in report[key].items():
            if name=='person_counts':
                value=f"min {min(value,default=0)}, max {max(value,default=0)}"
            paragraph(f'{name}: {value}')
    paragraph('Accuracy: Not independently evaluated','Heading2')
    for limitation in report['limitations']:paragraph(limitation)
    paragraph('Representative evidence','Heading2')
    for item in evidence:
        paragraph(f"Source timestamp {item['source_timestamp']:.2f}s | {item['detections']}")
        image=Image(str(folder/item['path'])); image._restrictSize(480,300);story.append(image)
    pdf_path=folder/'report.pdf';SimpleDocTemplate(str(pdf_path)).build(story)
    for kind,path in [('report_json',json_path),('observations_csv',csv_path),('report_pdf',pdf_path)]:
        repo.add_output(identifier,kind,path)
    return report
