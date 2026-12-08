"""Build offline lineage records and inspect split contamination without rewriting images."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re


def reconstruct(name):
    # Only explicit frame suffixes qualify; a Roboflow hash alone is not a recording ID.
    stem = name.split('.rf.')[0]
    m=re.fullmatch(r'(.+?)[_.-]frame[_-]?(\d+)(?:[._-](?:jpg|png))?',stem,re.I)
    return (m[1],int(m[2])) if m else (None,None)


def dhash(path):
    from PIL import Image
    with Image.open(path) as im:
        pixels=list(im.convert('L').resize((9,8)).getdata())
    return f'{sum(int(pixels[y*9+x]>pixels[y*9+x+1]) << (8*y+x) for y in range(8) for x in range(8)):016x}'


def build(root, processed, catalog, perceptual=False):
    from ml.prepare_teacher import locate
    rows=[]
    for split in ['train','val','test']:
        source=locate(root,split)
        if not source: continue
        for path in sorted(source[0].rglob('*')):
            if not path.is_file() or path.suffix.lower() not in {'.jpg','.jpeg','.png','.webp','.bmp'}: continue
            with path.open('rb') as stream:
                sha=hashlib.file_digest(stream,'sha256').hexdigest()
            key=path.relative_to(root).as_posix()
            meta=catalog.get(key,{})
            inferred,idx=reconstruct(path.stem)
            rec=meta.get('recording') or inferred
            target=Path('images')/split/(sha+path.suffix.lower())
            rows.append(dict(original=key,sha256=sha,split=split,
                processed=target.as_posix() if (processed/target).is_file() else None,
                recording=rec, classroom=meta.get('classroom'),frame_index=meta.get('frame_index',idx),
                status='verified' if meta.get('recording') and meta.get('evidence') else 'inferred' if rec else 'unknown',
                evidence=meta.get('evidence'),dhash=dhash(path) if perceptual else None))
    return rows


def audit(rows):
    findings=[]
    for field in ('sha256','recording','classroom'):
        groups=defaultdict(list)
        for r in rows:
            if r.get(field): groups[r[field]].append(r)
        for key, group in groups.items():
            splits=sorted({r['split'] for r in group})
            if len(splits)>1:
                findings.append(dict(kind=field,key=key,splits=splits))
                if field=='recording':
                    ordered=sorted((r for r in group if r.get('frame_index') is not None),key=lambda r:r['frame_index'])
                    for a,b in zip(ordered,ordered[1:]):
                        if a['split']!=b['split'] and b['frame_index']-a['frame_index']<=5:
                            findings.append(dict(kind='near_adjacent',pair=[a['original'],b['original']]))
    # Four 16-bit bands: <=3 differing bits guarantees at least one identical band.
    bands=defaultdict(list)
    for row in rows:
        if not row.get('dhash'): continue
        val=int(row['dhash'],16)
        keys=[(i,(val>>(16*i))&65535) for i in range(4)]
        candidates={item for key in keys for item in bands[key] if item[1]!=row['split']}
        for name,_,other in candidates:
            if (val^other).bit_count()<=3:
                findings.append(dict(kind='visual_review',pair=[name,row['original']]))
        for key in keys:
            bands[key].append((row['original'],row['split'],val))
    return dict(group_evidence=dict(Counter(r['status'] for r in rows)),findings=findings)


def assign(rows,seed):
    # Assign connected room/recording components together, never guess missing provenance.
    parent={}
    def root(x):
        while x!=parent.setdefault(x,x):
            parent[x]=parent[parent[x]]
            x=parent[x]
        return x
    for r in rows:
        if r['status']!='verified' or not r.get('classroom'):
            raise ValueError('Verified recording and classroom required to allocate new splits')
        keys=['video:'+r['recording'],'room:'+r['classroom'],'sha:'+r['sha256']]
        for key in keys:
            a,b=sorted([root(keys[0]),root(key)])
            parent[b]=a
    result=[]
    for r in rows:
        group=root('room:'+r['classroom'])
        n=int(hashlib.sha256((seed+'|'+group).encode()).hexdigest(),16)%100
        result.append(dict(r,split='train' if n<70 else 'validation' if n<85 else 'test'))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--original',type=Path,required=True)
    p.add_argument('--processed',type=Path,required=True)
    p.add_argument('--catalog',type=Path)
    p.add_argument('--perceptual',action='store_true')
    p.add_argument('--allocate-seed')
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    rows=build(a.original,a.processed,json.loads(a.catalog.read_text()) if a.catalog else {},a.perceptual)
    if not rows: p.error('No source images found')
    proposed=assign(rows,a.allocate_seed) if a.allocate_seed else None
    with a.out.open('x') as out:
        json.dump(dict(version=hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),
                       rows=rows,audit=audit(rows),seed=a.allocate_seed,proposed=proposed),out,indent=2)


if __name__=='__main__':
    main()
