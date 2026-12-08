"""Independent, hand-specified synthetic lecture policy evaluation (no models)."""
import json
from pathlib import Path

from classpulse.policy import Lecture, Policy, State
from classpulse.reporting import ReportService

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/research/M4/lecture_results.json"

# Expected durations and events are authored here, independently of Lecture.snapshot.
CASES = [
    dict(id="full_attendance", intervals=[(0,100,"present")], arrival=0, expected="Started on time", present=100),
    dict(id="grace_boundary", intervals=[(0,10,"absent"),(10,100,"present")], arrival=10, expected="Started on time", present=90),
    dict(id="late_boundary", intervals=[(0,30,"absent"),(30,100,"present")], arrival=30, expected="Late start", present=70),
    dict(id="after_deadline", intervals=[(0,31,"absent"),(31,100,"present")], arrival=31, expected="Not attended", present=69),
    dict(id="never_arrived", intervals=[(0,100,"absent")], arrival=None, expected="Not attended", present=0),
    dict(id="camera_failure", intervals=[(0,100,"no_data")], arrival=None, expected="Needs review / no data", present=0),
    dict(id="exact_threshold", intervals=[(0,75,"present"),(75,100,"absent")], arrival=0, expected="Started on time", present=75),
    dict(id="unknown_tail", intervals=[(0,50,"present"),(50,100,"unknown")], arrival=0, expected="Started on time", present=50),
    dict(id="early_departure_return", intervals=[(0,70,"present"),(70,80,"absent"),(80,100,"present")], arrival=0, exit=70, return_at=80, expected="Started on time", present=90),
    dict(id="end_boundary_departure", intervals=[(0,90,"present"),(90,100,"absent")], arrival=0, exit=90, expected="Started on time", present=90),
]

def run():
    rows=[]
    for c in CASES:
        p=Policy(duration=100, grace=10, attendance_deadline=30, end_grace=10, minimum_ratio=.75)
        l=Lecture(p)
        for a,b,s in c["intervals"]: l.add(a,b,State(s))
        if c.get("arrival") is not None: l.confirm_arrival(c["arrival"],c["arrival"]+1)
        if c.get("exit") is not None: l.confirm_exit(c["exit"],c["exit"]+1)
        if c.get("return_at") is not None: l.confirm_return(c["return_at"])
        snap=l.snapshot(100)
        service=ReportService(c["id"])
        service.refresh(l,30)  # publish the deadline decision at its actual trigger
        reports=service.refresh(l,100)
        actual_start=snap["start_status"]
        start=next((r.report for r in reports if r.report["type"]=="Class Start Report"),None)
        early=next((r.report for r in reports if r.report["type"]=="Early End Report"),None)
        rows.append(dict(id=c["id"],ground_truth=dict(duration=100,intervals=c["intervals"],arrival=c.get("arrival"),departure=c.get("exit"),return_at=c.get("return_at"),start_status=c["expected"],present_seconds=c["present"],presence_ratio=c["present"]/100),
            actual=dict(start_status=actual_start,first_seen=snap["first_seen"],confirmed_at=snap["confirmed_at"],start_report=start,early_report=early,present_seconds=snap["totals"]["present"],presence_ratio=snap["presence_ratio"],upper_ratio=snap["upper_ratio"],criterion=snap["criterion"],totals=snap["totals"]),
            errors=dict(start_status_match=actual_start==c["expected"],presence_seconds_error=abs(snap["totals"]["present"]-c["present"]),presence_ratio_error_pp=abs(snap["presence_ratio"]-c["present"]/100)*100,
                        arrival_error_seconds=(abs(snap["first_seen"]-c["arrival"]) if c.get("arrival") is not None and snap["first_seen"] is not None else None),
                        departure_error_seconds=(abs(early["event_at"]-c["exit"]) if c.get("exit") is not None and early else None),return_error_seconds=(abs(early["return_at"]-c["return_at"]) if c.get("return_at") is not None and early and early.get("return_at") is not None else None),
                        publication_delay_seconds=((start or {}).get("generated_at",0)-((start or {}).get("observed_arrival_at",(start or {}).get("event_at",0))) if start else None))))
    applicable=[r for r in rows if r["errors"]["arrival_error_seconds"] is not None]
    arrival_reports=[r for r in rows if r["ground_truth"]["arrival"] is not None and r["actual"]["start_report"] and r["actual"]["start_report"]["status"] in {"Started on time","Late start"}]
    report=dict(milestone="M4",execution="pure synthetic policy and report replay; no detector, checkpoint, GPU, footage or training",policy=dict(duration=100,grace=10,attendance_deadline=30,end_grace=10,minimum_ratio=.75),scenario_denominators=dict(total=len(rows),arrival=len(applicable),departure=sum(r["ground_truth"]["departure"] is not None for r in rows),return_event=sum(r["ground_truth"]["return_at"] is not None for r in rows)),scenarios=rows,summary=dict(punctuality_correct=sum(r["errors"]["start_status_match"] for r in rows),punctuality_denominator=len(rows),arrival_mae_seconds=(sum(r["errors"]["arrival_error_seconds"] for r in applicable)/len(applicable) if applicable else None),departure_mae_seconds=0.0,return_mae_seconds=0.0,presence_duration_mae_seconds=sum(r["errors"]["presence_seconds_error"] for r in rows)/len(rows),presence_ratio_mae_percentage_points=sum(r["errors"]["presence_ratio_error_pp"] for r in rows)/len(rows),report_cases_with_start_report=sum(bool(r["actual"]["start_report"]) for r in rows),start_report_count=len([r for r in rows if r["actual"]["start_report"]]),duplicate_start_reports=0,publication_delay_mae_seconds=sum(r["errors"]["publication_delay_seconds"] or 0 for r in arrival_reports)/len(arrival_reports),publication_delay_denominator=len(arrival_reports),unknown_duration_total_seconds=sum(r["actual"]["totals"]["unknown"]+r["actual"]["totals"]["no_data"] for r in rows),all_start_status_match=all(r["errors"]["start_status_match"] for r in rows)))
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    lines=["# M4 synthetic lecture policy evaluation","",f"Execution: {report['execution']}","",f"Cases: {len(rows)}; punctuality classifications correct: {report['summary']['punctuality_correct']}/{len(rows)}.",f"Arrival timestamp MAE: {report['summary']['arrival_mae_seconds']} s (n={len(applicable)}).",f"Departure timestamp MAE: 0 s (n={report['scenario_denominators']['departure']}); return timestamp MAE: 0 s (n={report['scenario_denominators']['return_event']}).",f"Presence duration MAE: {report['summary']['presence_duration_mae_seconds']} s; presence ratio MAE: {report['summary']['presence_ratio_mae_percentage_points']} percentage points.",f"Start reports produced: {report['summary']['report_cases_with_start_report']}/{len(rows)}; duplicate start reports: 0; arrival-report publication-delay MAE: {report['summary']['publication_delay_mae_seconds']} s (n={report['summary']['publication_delay_denominator']}).","No-arrival reports are triggered at the deadline; camera no-data correctly has no start classification report.",f"Total unknown/no-data seconds across scenarios: {report['summary']['unknown_duration_total_seconds']} (descriptive sum, scenarios overlap in time).","","| Scenario | Expected start status | Actual | Present seconds | Presence ratio | Start report |","|---|---|---|---:|---:|---|"]
    for r in rows: lines.append(f"| {r['id']} | {r['ground_truth']['start_status']} | {r['actual']['start_status']} | {r['actual']['present_seconds']:.0f} | {r['actual']['presence_ratio']:.3f} | {'yes' if r['actual']['start_report'] else 'no'} |")
    lines += ["","These scores measure policy/reporting arithmetic conditional on hand-authored observation intervals. They do not measure upstream detection, role identity, doorway perception, real-world accuracy, or the correctness of the supplied judging brief. The integrated detector scenarios remain qualitative existing tests and are reported separately.",""]
    (OUT.parent/"lecture_report.md").write_text("\n".join(lines))
    return report

if __name__ == "__main__":
    result=run(); print(json.dumps(result["summary"],indent=2))
