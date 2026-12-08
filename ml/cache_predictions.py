"""Post-training only: collect predictions on exactly the reviewed external manifest."""
import argparse
import json
from pathlib import Path
from classpulse.detectors import ModelSpec, LocalDetector, Frame
from ml.accuracy import digest,validate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path)
    p.add_argument('images',type=Path)
    p.add_argument('model',type=Path)
    p.add_argument('--pixels',type=int,default=640)
    p.add_argument('--device',default='cpu')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--approved',action='store_true',required=True)
    a=p.parse_args()
    data=json.loads(a.manifest.read_text())
    manifest_digest=digest(data)
    for f in data['frames']: f['teacher_predictions']=[]
    validate(data)
    spec=ModelSpec.from_config(json.loads(a.model.read_text()),Path.cwd())
    if spec.label!='teacher' or not spec.sha256:
        p.error('Use a registered teacher detector with frozen checksum')
    if a.out.exists(): p.error('Choose a new cache path')
    detector=LocalDetector(spec,.001,a.device)
    detector.request_resolution(a.pixels)
    import cv2
    for i,f in enumerate(data['frames']):
        path=(a.images/f['image']).resolve()
        if not path.is_relative_to(a.images.resolve()): p.error('Image outside root')
        image=cv2.imread(str(path))
        if image is None or tuple(image.shape[:2])!=(f['height'],f['width']):
            raise ValueError(f"Invalid or mismatched image for {f['id']}")
        f['teacher_predictions']=[dict(box=r.box,confidence=r.confidence)
                                 for r in detector.predict(Frame(i,f['timestamp'],image))]
    data.update(manifest_digest=manifest_digest,model=spec.identifier,model_version=spec.version,
                checksum=spec.sha256,pixels=a.pixels,device=a.device,
                collection_floor=.001,backend_nms='Ultralytics predict defaults; replay can only suppress further')
    with a.out.open('x') as out: json.dump(data,out,allow_nan=False)


if __name__=='__main__': main()
