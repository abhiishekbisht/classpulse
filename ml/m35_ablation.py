"""M3.5 synthetic ablation generator using existing scenario fixtures and replay."""
from copy import deepcopy
import hashlib, json, resource, statistics, time
from pathlib import Path
from classpulse.intelligence import RoleIntelligenceConfig
from ml.replay_research import replay
from ml.accuracy import analyze
from tests.test_behavioral_intelligence import scenario_suite, synthetic_cache

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts/research/M3.5'
CONFIG=ROOT/'configs/research/m35_ablation.json'
E02='2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515'
PERSON='0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1'

def sha(obj): return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def file_sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as stream:
  for chunk in iter(lambda:stream.read(1024*1024),b''): h.update(chunk)
 return h.hexdigest()
def verify_models():
 selected=json.loads((ROOT/'configs/selected-model.json').read_text())
 if selected.get('version')!='teacher_yolo11n_E02_recovered_v1' or selected.get('sha256')!=E02:
  raise RuntimeError('Selected E02 registry identity/checksum changed during M3.5')
 checks={'teacher':file_sha(ROOT/'artifacts/models/trained/teacher_yolo11n_E02.pt'),
         'person':file_sha(ROOT/'artifacts/models/yolo11n.pt')}
 if checks['teacher']!=E02 or checks['person']!=PERSON:
  raise RuntimeError('Checkpoint checksum does not match the M3.5 pinned model record')
 return checks
def expand():
 out=[]
 for n,d,pos in scenario_suite():
  if d is None:
   for fps in (2,5,10):
    pts=[(round(i/fps,6),[(50+round(10*i/fps),30)]) for i in range(fps*2+1)]
    out.append((f'equivalent_sampling_{fps}fps',synthetic_cache(f'rate-{fps}',pts,teacher_present=True),pos))
  else: out.append((n,d,pos))
 # Extend, rather than replace, the established collection for calibration and timebase edges.
 out.append(('missing_calibration',synthetic_cache('missing-calibration',[(i*.5,[(50,30)]) for i in range(6)],teacher_present=True,calibration=False),True))
 stale=synthetic_cache('stale-calibration',[(i*.5,[(50,30)]) for i in range(6)],teacher_present=True)
 stale['calibration']['valid_until']='2000-01-01'
 out.append(('stale_calibration',stale,True))
 irregular=synthetic_cache('irregular-sampling',[(t,[(50,30)]) for t in (0,.25,.8,1.4,2.1,3.0)],teacher_present=True)
 out.append(('irregular_sampling',irregular,True))
 leave_return=synthetic_cache('teacher-leave-return',[(t,[(50,30)] if t<=1 else ([(50,30)] if t>=4.5 else [])) for t in (0,.5,1,1.5,2,4.5,5,5.5,6)],teacher_present=True)
 out.append(('teacher_departure_return',leave_return,True))
 return out
def make_person(d):
 d=deepcopy(d)
 for f in d['frames']: f['person_predictions']=[dict(p) for p in f['teacher_predictions']]
 d['version']+='-synthetic-person-aligned'
 return d
def classify(pos,r):
 if not r.get('role_applicable',True): return 'not_applicable_detector_only'
 dec=r.get('role_decision') or {}; confirmed=bool(dec.get('track_id')); status=dec.get('status')
 if pos:
  return 'correct_confirmation' if confirmed else ('missed_confirmation' if status=='teacher_candidate' else 'unresolved_abstention')
 return 'false_confirmation' if confirmed else 'correct_nonconfirmation'
def run(d,spec,behavior=False):
 return replay(d,dict(tracking=spec['tracking'],context=spec['context'],person=spec['person'],verifier=False),
  threshold=.449 if spec['reference']=='A_detector_only' else .10,nms=.7,
  role_profile=RoleIntelligenceConfig(mode=spec['role_profile']),behavioral_diagnostics=behavior)
def main():
 cfg=json.loads(CONFIG.read_text()); specs=cfg['comparisons']; cases=expand(); rows=[]; model_hashes=verify_models()
 profs={n:json.loads((ROOT/p).read_text()) for n,p in {
 'inference':'configs/inference_profiles.json','tracking':'configs/tracking_profiles.json',
 'role':'configs/role_intelligence_profiles.json','association':'configs/person_association_profiles.json'}.items()}
 for name,base,pos in cases:
  for cid,spec in specs.items():
   if cid=='G_cached_verifier_diagnostic':
    rows.append(dict(scenario=name,configuration=cid,status='not_computable',expected_teacher=pos,
     reason='No independent verifier predictions in fixtures; adapter not production integrated.')); continue
   d=make_person(base) if spec['person'] else deepcopy(base); result=run(d,spec,spec['behavior']); p=result['performance']
   result['role_applicable']=spec['tracking']
   detector=analyze(d,threshold=.449,nms=.7) if cid=='A_detector_only' else None
   rows.append(dict(scenario=name,configuration=cid,reference=spec['reference'],expected_teacher=pos,
    scenario_role_outcome=classify(pos,result),role_status=(result.get('role_decision') or {}).get('status') if spec['tracking'] else 'not_applicable_detector_only',
    detector_metrics=(dict(**detector['detection'],frame_confusion=detector['frame_detector'],frame_denominator=len(d['frames'])) if detector else None),
    role_confirmed_at_seconds=result.get('role_confirmed_at') if spec['tracking'] else None,
    first_teacher_observation_seconds=result.get('first_teacher_observation') if spec['tracking'] else None,
    role_confirmation_delay_seconds=(result.get('role_confirmed_at')-result.get('first_teacher_observation') if spec['tracking'] and result.get('role_confirmed_at') is not None and result.get('first_teacher_observation') is not None else None),unknown_observation_seconds=result['unknown_seconds'] if spec['tracking'] else None,
    known_frame_counts=result['frames'],frame_denominator=len(d['frames']),event_metrics=None,
    event_unavailable_reason='No independently reviewed event timestamps.',presence_duration_error_seconds=None,
    presence_ratio_error_percentage_points=None,presence_unavailable_reason='No independent time-weighted truth.',
    unknown_duration_error_seconds=None,unknown_duration_error_unavailable_reason='No ground-truth unknown intervals.',
    synthetic_person_predictions=sum(len(f['person_predictions']) for f in d['frames']),
    associated_person_detections=p.get('associated_person_detections'),unmatched_person_detections=p.get('unmatched_person_detections'),
    execution_mode=p['measurement_mode'],device=p.get('actual_device'),latency_p50_ms=p.get('p50_total_latency_ms'),
    latency_p95_ms=p.get('p95_total_latency_ms'),peak_process_memory_bytes=p.get('peak_process_memory_bytes')))
 summaries={}
 for cid in specs:
  rs=[r for r in rows if r['configuration']==cid and 'scenario_role_outcome' in r and r.get('scenario_role_outcome')!='not_applicable_detector_only']; pos=[r for r in rs if r['expected_teacher']]; neg=[r for r in rs if not r['expected_teacher']]
  count=lambda rr,k:sum(r['scenario_role_outcome']==k for r in rr)
  applicable=cid not in ('A_detector_only','G_cached_verifier_diagnostic')
  summaries[cid]=dict(cases=len([r for r in rows if r['configuration']==cid]),evaluated_role_cases=len(rs),scenario_case_denominator=len([r for r in rows if r['configuration']==cid]),
   positive_denominator=len(pos) if applicable else None,negative_denominator=len(neg) if applicable else None,
   correct_role_confirmations=count(pos,'correct_confirmation') if applicable else None,
   false_role_confirmations=count(neg,'false_confirmation') if applicable else None,
   missed_role_confirmations=count(pos,'missed_confirmation') if applicable else None,
   unresolved_positive=count(pos,'unresolved_abstention') if applicable else None,
   correct_nonconfirmations=count(neg,'correct_nonconfirmation') if applicable else None,
   role_metrics_applicable=applicable,overall_accuracy=None)
 detector_rows=[r for r in rows if r['configuration']=='A_detector_only' and r.get('detector_metrics')]
 totals={key:sum(r['detector_metrics'][key] for r in detector_rows) for key in ('tp','fp','fn')}
 totals['ground_truth_box_denominator']=totals['tp']+totals['fn']
 totals['precision_denominator']=totals['tp']+totals['fp']
 totals['precision']=totals['tp']/totals['precision_denominator'] if totals['precision_denominator'] else None
 totals['recall']=totals['tp']/totals['ground_truth_box_denominator'] if totals['ground_truth_box_denominator'] else None
 totals['scenario_case_denominator']=len(detector_rows)
 frame_totals={k:sum(r['detector_metrics']['frame_confusion'].get(k,0) for r in detector_rows) for k in ('tp','fp','fn','tn')}
 # Warm-up and measured cached component runs. Wall time includes replay/session setup.
 benchdata=synthetic_cache('bench',[(i*.5,[(50,30)]) for i in range(6)],teacher_present=True); bench={}
 for cid in ('B_tracked_production','E_person_association','F_behavior_off','F_behavior_on'):
  spec=specs[cid]; d=make_person(benchdata) if spec['person'] else benchdata; beh=spec['behavior']
  for _ in range(5): run(d,spec,beh)
  times=[]; latest=None
  for _ in range(30):
   t=time.perf_counter(); latest=run(d,spec,beh); times.append((time.perf_counter()-t)*1000)
  times.sort(); p=latest['performance']; bench[cid]=dict(mode='cached_replay_synthetic_cpu',warmups=5,measured=30,
   wall_replay_ms=dict(mean=statistics.mean(times),p50=times[14],p95=times[28]),
   instrumentation_ms={k:p.get(k) for k in ('tracking_update_p50_ms','tracking_update_p95_ms','association_overhead_latency_ms',
    'behavioral_feature_extraction_p50_ms','behavioral_feature_extraction_p95_ms','role_update_p50_ms','role_update_p95_ms',
    'total_processing_latency_ms','p50_total_latency_ms','p95_total_latency_ms')},peak_process_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,device='CPU cached replay (no neural device)')
 report=dict(milestone='M3.5',execution_mode='cached synthetic CPU replay; no neural inference',
  input_provenance=dict(existing_fixture_collection='tests.test_behavioral_intelligence.scenario_suite',scenario_cases=len(cases),
   model_id='teacher_yolo11n_E02_recovered_v1',model_sha256=model_hashes['teacher'],generic_person_model_id='ultralytics-yolo11n-coco-person',
   generic_person_sha256=model_hashes['person'],checksum_recheck='passed; files were hashed but not loaded',person_fixture='copied teacher candidate boxes; association stress fixture only'),
  config_fingerprints={k:sha(v) for k,v in {'m35':cfg,**profs}.items()},references=cfg['references'],comparisons=specs,
  per_scenario=rows,scenario_counts=summaries,detector_only_A_metrics=dict(box_counts=totals,frame_confusion_counts=frame_totals),event_metrics_unavailable='No independent event-time/identity truth.',
  presence_metrics_unavailable='No time-weighted independent lecture truth.',benchmark=bench,
  known_failures=['teacher/student identical observation','student presenter/seated/moving scenarios cannot establish role',
   'multi-candidate identity transfer lacks ground truth'],
  limitations=['No footage or SCB5','no loaded checkpoint/model inference','no CCTV throughput claim',
   'conditional verifier not production integrated; no verifier predictions','8 GB Apple M2 headroom not established by cache benchmark'])
 OUT.mkdir(parents=True,exist_ok=True); (OUT/'ablation_results.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
 # Human-readable report, including every observed case and explicit unavailable metrics.
 lines=['# M3.5 synthetic component ablation','','All comparisons use cached replay on synthetic CPU fixtures. Counts are scenario cases, not frames; 15 established cases expand to 17 with equivalent sampling at 2/5/10 FPS, plus four bounded missing/stale-calibration, irregular-sampling and teacher-leave/return fixtures (21 total). No overall accuracy is computed.','',
 '| Configuration | Cases | Positive / negative | Correct | False | Missed | Unresolved positive | Correct negative |','|---|---:|---:|---:|---:|---:|---:|---:|']
 for k,v in summaries.items():
  if not v['role_metrics_applicable']:
   explanation='detector metrics only' if k=='A_detector_only' else 'verifier evidence absent'
   lines.append(f"| {k} | {v['scenario_case_denominator']} | N/A | N/A ({explanation}) | N/A | N/A | N/A | N/A |")
  else:
   lines.append(f"| {k} | {v['cases']} | {v['positive_denominator']} / {v['negative_denominator']} | {v['correct_role_confirmations']} | {v['false_role_confirmations']} | {v['missed_role_confirmations']} | {v['unresolved_positive']} | {v['correct_nonconfirmations']} |")
 lines+=['','## Per-scenario outcomes','','| Scenario | Configuration | Truth | Outcome | Role state | Confirmed at | Delay (s) | Unknown seconds |','|---|---|---:|---|---|---:|---:|---:|']
 for r in rows: lines.append(f"| {r['scenario']} | {r['configuration']} | {r['expected_teacher']} | {r.get('scenario_role_outcome','not computable')} | {r.get('role_status','—')} | {r.get('role_confirmed_at_seconds','—')} | {r.get('role_confirmation_delay_seconds','—')} | {r.get('unknown_observation_seconds','—')} |")
 d=report['detector_only_A_metrics']; b=d['box_counts']; f=d['frame_confusion_counts']
 lines+=['','## Detector-only reference A','','Synthetic cached box counts across 17 scenario cases: TP {tp}, FP {fp}, FN {fn}; matched ground-truth box denominator {gt}; prediction denominator TP+FP {pd}; precision {prec:.4f}, recall {rec:.4f}. Per-frame presence confusion: TP {ftp}, FP {ffp}, FN {ffn}, TN {ftn} (frame denominator {fd}). Fixture-derived values only, not independent detector accuracy. A has no role resolver, so role metrics are N/A.'.format(tp=b['tp'],fp=b['fp'],fn=b['fn'],gt=b['ground_truth_box_denominator'],pd=b['precision_denominator'],prec=b['precision'],rec=b['recall'],ftp=f['tp'],ffp=f['fp'],ffn=f['fn'],ftn=f['tn'],fd=sum(f.values())),'',
 '## Cached component benchmark','','All results are CPU synthetic cached replay, 5 warm-ups and 30 measured whole-session replays. Wall time includes setup/replay and is not per-frame neural latency.','',
 '| Path | Mean / p50 / p95 replay ms | Tracking p50/p95 ms | Association total ms | Behavior p50/p95 ms | Instrumented session total ms | Process peak RSS bytes |','|---|---:|---:|---:|---:|---:|---:|']
 for name,v in bench.items():
  i=v['instrumentation_ms']; w=v['wall_replay_ms']
  lines.append(f"| {name} | {w['mean']:.3f} / {w['p50']:.3f} / {w['p95']:.3f} | {i['tracking_update_p50_ms']:.6f} / {i['tracking_update_p95_ms']:.6f} | {i['association_overhead_latency_ms']:.6f} | {i['behavioral_feature_extraction_p50_ms'] if i['behavioral_feature_extraction_p50_ms'] is not None else '—'} / {i['behavioral_feature_extraction_p95_ms'] if i['behavioral_feature_extraction_p95_ms'] is not None else '—'} | {i['total_processing_latency_ms']:.6f} | {v['peak_process_memory_bytes']} |")
 lines+=['','Event false/missed counts, return/transfer attribution, event-time error, unknown-duration error versus truth, and presence-duration/ratio error are unavailable: fixtures lack independent reviewed truth. Per-scenario system-reported unknown seconds remain available.','',
 '## Recommendations','','Retain E02 and the tracked baseline provisionally. Temporal profiles remain experimental. Person association remains optional; its person boxes are copied from candidate boxes, so benefit is not established. Behavioral diagnostics are diagnostic-only and remain off in normal operation. Conditional verification is deferred and not integrated. Tracking, timestamps, unknown states, privacy and reporting safeguards remain required.','',
 'The cache benchmark is not neural inference or CCTV throughput. Process RSS is not a device suitability test. No real classroom/SCB5 footage or model was used. The 8 GB M2 suitability is still unverified; the earlier two-model blank-image MPS smoke reported ~541 MiB process RSS but does not establish application headroom.','',
 'See `ablation_results.json` for configuration fingerprints and per-scenario metrics.']
 (OUT/'ablation_report.md').write_text('\n'.join(lines)+'\n')
 import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
 keys=[k for k in summaries if summaries[k]['role_metrics_applicable']]; fields=[('correct_role_confirmations','Correct +'),('missed_role_confirmations','Missed'),('unresolved_positive','Unresolved +'),('false_role_confirmations','False +'),('correct_nonconfirmations','Correct −')]
 fig,ax=plt.subplots(figsize=(12,6)); width=.15; xs=list(range(len(keys)))
 for i,(field,label) in enumerate(fields): ax.bar([x+(i-2)*width for x in xs],[summaries[k][field] for k in keys],width,label=label)
 ax.set_xticks(xs,[k.replace('_','\n') for k in keys],fontsize=8); ax.set_ylabel('Scenario cases (not frames)'); ax.set_title('M3.5 role outcomes — synthetic fixtures'); ax.legend(ncol=5,fontsize=8); ax.grid(axis='y',alpha=.25); fig.tight_layout(); fig.savefig(OUT/'role_outcomes.png',dpi=160); plt.close(fig)
 print(json.dumps(dict(output=str(OUT.relative_to(ROOT)),scenario_cases=len(cases),counts=summaries,benchmark=bench),indent=2))
if __name__=='__main__': main()
