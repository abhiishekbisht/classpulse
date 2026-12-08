"""Download ClassPulse public assets into the new starter only; never execute weights."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://huggingface.co/datasets/wintonYF/SCB-Dataset/resolve/main/SCB5_Teacher_Behavior_Stand_BlackBoard_Sreen_20250406/'
NAME = 'SCB5_Teacher_Behavior_Stand_BlackBoard_Sreen_20250406'
GITHUB = 'https://github.com/ultralytics/assets/releases/download/v8.3.0/'
ASSETS = {
    'scb5_data': ('private-data/downloads/scb5.zip', BASE+NAME+'-2.zip', '86f7e8dea15aa325b76cd5183cfb5b4a5306da845960460c0ce6b177d6879162', 1_000_000_000),
    'scb5_model': ('artifacts/models/scb5_yolov7.pt', BASE+'exp/weights/best.pt', 'e7cce4413c58be2302914f49864482e72b7f9f11ab54ab22584e79d4fc98a875', 50_000_000),
    'scb5_yaml': ('private-data/downloads/scb5-original.yaml', BASE+NAME+'.yaml', None, 100),
    'yolo11n': ('artifacts/models/yolo11n.pt', GITHUB+'yolo11n.pt', None, 1_000_000),
    'yolo11s': ('artifacts/models/yolo11s.pt', GITHUB+'yolo11s.pt', None, 1_000_000),
    'pose': ('artifacts/models/yolo11n-pose.pt', GITHUB+'yolo11n-pose.pt', None, 1_000_000),
}

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024), b''): h.update(block)
    return h.hexdigest()

def validate(p, expected, minimum):
    if p.stat().st_size < minimum: raise ValueError('File smaller than expected; possible error page or partial download')
    with p.open('rb') as f: prefix=f.read(256).lstrip().lower()
    if prefix.startswith((b'<html',b'<!doctype',b'{"error',b'version https://git-lfs')): raise ValueError('Server returned an error page or pointer, not asset bytes')
    sha=digest(p)
    if expected and expected != sha: raise ValueError('Publisher SHA256 mismatch')
    return sha

def fetch(key):
    rel,url,expected,minimum=ASSETS[key]; dest=ROOT/rel; dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists():
        part=dest.with_name(dest.name+'.part')
        subprocess.run(['curl','--fail','--location','--retry','3','--connect-timeout','20','--continue-at','-','--output',str(part),url],check=True)
        validate(part,expected,minimum); part.rename(dest)
    sha=validate(dest,expected,minimum)
    return {'status':'downloaded','path':rel,'url':url,'bytes':dest.stat().st_size,'sha256':sha,'publisher_hash_verified':bool(expected)}

def extract():
    z=ROOT/ASSETS['scb5_data'][0]; validate(z,ASSETS['scb5_data'][2],ASSETS['scb5_data'][3]); target=ROOT/'private-data/sources/scb5'; target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists(): raise ValueError(f'{target} already exists; inspect it, do not overwrite')
    temp=target.with_name('scb5.extracting')
    if temp.exists(): raise ValueError(f'Incomplete extraction exists: {temp}; inspect before removing')
    with zipfile.ZipFile(z) as archive:
        members=archive.infolist(); total=sum(m.file_size for m in members)
        if total>20*1024**3 or shutil.disk_usage(target.parent).free < total+1024**3: raise ValueError('Archive exceeds extraction size/free-space limit')
        for m in members:
            name=Path(m.filename)
            if name.is_absolute() or '..' in name.parts or '\\' in m.filename or (m.external_attr>>16)&0o170000==0o120000: raise ValueError(f'Unsafe archive member: {m.filename}')
        temp.mkdir(); archive.extractall(temp); temp.rename(target)
    print(f'Extracted {len(members)} archive entries to {target}')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('action',choices=['models','data','all','pose','extract','status']); a=p.parse_args()
    if not (ROOT/'classpulse'/'policy.py').is_file() or not (ROOT/'web'/'index.html').is_file(): p.error('Place script inside ml/ of the new classpulse_starter folder')
    if a.action=='extract': extract(); return
    manifest=ROOT/'artifacts'/'asset_manifest.json'; manifest.parent.mkdir(parents=True,exist_ok=True)
    report={}
    if manifest.exists(): report=json.loads(manifest.read_text()).get('assets',{})
    keys={'models':['scb5_model','yolo11n','yolo11s'],'data':['scb5_yaml','scb5_data'],'all':['scb5_model','yolo11n','yolo11s','scb5_yaml','scb5_data'],'pose':['pose'],'status':list(ASSETS)}[a.action]
    failures=0
    for key in keys:
        try:
            if a.action=='status':
                rel,url,expected,minimum=ASSETS[key]; dest=ROOT/rel
                if not dest.exists(): raise FileNotFoundError(rel)
                report[key]={'status':'downloaded','path':rel,'url':url,'bytes':dest.stat().st_size,'sha256':validate(dest,expected,minimum),'publisher_hash_verified':bool(expected)}
            else: report[key]=fetch(key)
        except Exception as exc:
            report[key]={'status':'failed_or_missing','error':str(exc)}; failures+=1
        print(key, json.dumps(report[key]), flush=True)
        manifest.write_text(json.dumps({'updated_utc':datetime.now(timezone.utc).isoformat(),'assets':report},indent=2)+'\n')
    raise SystemExit(1 if failures else 0)
if __name__=='__main__': main()
