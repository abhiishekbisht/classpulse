"""Reproducible Studio pipeline smoke benchmark; run with CLASSPULSE_ENV=test."""
from __future__ import annotations
import argparse, csv, gc, json, platform, resource, subprocess, threading, time
from pathlib import Path
import cv2
from classpulse.detectors import Frame, LocalDetector, ModelSpec
from classpulse.monitor import Monitor
from classpulse.tracking import UltralyticsByteTrackAdapter
from classpulse.registry import selected_teacher
from classpulse.fusion import Fusion
from classpulse.session import Session, StudioSessionPersistence
from classpulse.detection_store import DetectionStore
from classpulse.progressive import PreviewChannel
from classpulse.annotator import FrameAnnotationState, annotate_video_from_states
ROOT=Path(__file__).resolve().parents[1]
def percentile(xs,p):
 s=sorted(xs)
 return s[min(len(s)-1,round((len(s)-1)*p))] if s else None

def run(size,fps,seconds,out):
 source=ROOT/'private-data/external-testing/normalized/development/mit_a1.mp4'
 spec=selected_teacher(ROOT)
 profile,_,tracking,_,role,device=Monitor.recorded_baseline(ROOT,'hybrid_g')
 person_spec=ModelSpec.from_config(json.loads((ROOT/'configs/person_detector.json').read_text()),ROOT)
 person=LocalDetector(person_spec,.25,device,candidate_threshold=.25,resolution=size,nms_iou=.7)
 fusion=Fusion(LocalDetector(spec,.35,device,candidate_threshold=profile.candidate_confidence,resolution=size,nms_iou=profile.nms_iou),person=person,cadence=1,preserve_teacher_candidates=True,nms=profile.nms_iou,role_confirmation_confidence=.35,sampling_period=1/fps,measurement_mode='recorded_neural',configuration={'image_size':size,'sampling_fps':fps,'profile':'hybrid_g'})
 session=Session(out,seconds,1/fps,fusion,role_intelligence_config=role,tracking_config=tracking,role_profile_id='hybrid_g',persistence=StudioSessionPersistence(),detection_store=DetectionStore())
 session.backend_tracker=UltralyticsByteTrackAdapter(track_high_thresh=.35,track_low_thresh=.10,new_track_thresh=.25)
 session.metadata.update(source_id=None,benchmark=True)
 channel=PreviewChannel(session.id,'fast')
 session.on_frame=channel.publish
 received=[]; latencies=[]; deliveries=[]; states=[]
 def consume():
  seq=0
  while True:
   seq,item,done=channel.next(seq)
   if item and (not received or received[-1]!=seq):
    t=time.perf_counter(); encoded=json.dumps(item); json.loads(encoded)
    received.append(seq)
    produced_at = item.get("produced_at")
    if isinstance(produced_at, (int, float)):
     latencies.append((time.time()-produced_at)*1000)
    deliveries.append((time.perf_counter()-t)*1000)
   if done: break
 subscriber=threading.Thread(target=consume); subscriber.start()
 cap=cv2.VideoCapture(str(source)); source_fps=cap.get(cv2.CAP_PROP_FPS); stride=max(1,round(source_fps/fps))
 frame_latencies=[]
 def frames():
  index=0; last=time.perf_counter()
  while True:
   begin=time.perf_counter(); ok,image=cap.read(); decode=time.perf_counter()-begin
   if not ok or index/source_fps>=seconds: break
   if index%stride==0:
    yield Frame(index,index/source_fps,image,decode_seconds=decode,source_pts_seconds=index/source_fps)
    frame_latencies.append((time.perf_counter()-last)*1000); last=time.perf_counter()
   index+=1
 start=time.perf_counter()
 try: snapshot=session.run(frames())
 finally: cap.release(); channel.finish(session.phase.value); subscriber.join()
 elapsed=time.perf_counter()-start
 perf=snapshot['performance']; rows=DetectionStore().query_window(session.id,limit=20000)
 # Export exactly the benchmark segment to avoid including unanalysed source tail.
 sample=out/f'input_{size}_{fps}.mp4'
 subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-t',str(seconds),'-c:v','libx264','-an',str(sample)],check=True)
 for r in rows:
  states.append(FrameAnnotationState(timestamp=r['source_video_seconds'],raw_present=r['teacher_present'],highest_confidence=r['confidence'],confidence_color=r['confidence_color'],camera_health=r['camera_health'],role_confirmed=r['role_confirmed'],confirmed_track_id=None,start_status='Standalone analysis',presence_ratio=0,criterion='OBSERVATION',detections=r['detections'],duration=seconds,sampled=True))
 enc_start=time.perf_counter(); encoded=annotate_video_from_states(sample,out/f'annotated_{size}_{fps}.mp4',states,title='Studio 3.2 benchmark'); enc_time=time.perf_counter()-enc_start
 pressure=subprocess.run(['memory_pressure'],capture_output=True,text=True).stdout[-2000:]
 descriptive={'unresolved_observations':sum(r.get('observation_state') in ('unknown','no_data') for r in rows),'role_supported_observations':sum(bool(r.get('role_confirmed')) for r in rows),'candidate_boxes':sum(len(r.get('detections') or []) for r in rows),'unique_predicted_track_ids':len({x.get('track_id') for r in rows for x in r.get('detections',[]) if x.get('track_id')}),'independent_accuracy':'Not independently evaluated'}
 result={'descriptive_observations':descriptive,'session_id':session.id,'source':str(source),'source_seconds':seconds,'image_size':size,'requested_sampling_fps':fps,'actual_sampling_fps':source_fps/stride,'actual_device':perf.get('actual_device'),'frames':len(rows),'pipeline_seconds':elapsed,'end_to_end_fps':len(rows)/elapsed,'realtime_factor_source_per_wall':seconds/elapsed,'mean_processing_ms':sum(frame_latencies)/len(frame_latencies),'p95_processing_ms':percentile(frame_latencies,.95),'neural_inference_total_ms':perf.get('neural_inference_latency_ms'),'mean_neural_inference_ms':perf.get('neural_inference_latency_ms',0)/max(1,len(rows)),'preview_render_total_seconds':channel.render_seconds,'preview_received':len(received),'dropped_preview_frames':channel.dropped_frames+channel.count-len(received),'preview_render_queue_drops':channel.dropped_frames,'preview_delivery_mean_ms':sum(latencies)/max(1,len(latencies)),'preview_delivery_p95_ms':percentile(latencies,.95),'delivery_scope':'JPEG encode + local subscriber JSON transport; excludes HTTP/browser paint','peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'memory_pressure':pressure,'encoding_seconds':enc_time,'encoding_fps':encoded['frames_written']/enc_time,'encoding':encoded,'performance':perf,'tracker':'Ultralytics ByteTrack + TrackManager','detectors':['E02 teacher','YOLO11n person']}
 (out/f'{size}_{fps}.json').write_text(json.dumps(result,indent=2)); fusion.close(); gc.collect(); return result

def main():
 p=argparse.ArgumentParser(); p.add_argument('--seconds',type=float,default=10); p.add_argument('--size',type=int); p.add_argument('--fps',type=int); a=p.parse_args()
 out=ROOT/'private-data/studio32/benchmarks'; out.mkdir(parents=True,exist_ok=True)
 cases=[(a.size,a.fps)] if a.size else [(416,5),(640,5),(640,10),(960,5)]
 results=[]
 for size,fps in cases:
  result=run(size,fps,a.seconds,out); results.append(result); print(json.dumps({k:result[k] for k in ('image_size','requested_sampling_fps','frames','pipeline_seconds','end_to_end_fps','actual_device')}),flush=True)
 (out/'efficiency.json').write_text(json.dumps({'host':platform.platform(),'results':results},indent=2))
if __name__=='__main__': main()
