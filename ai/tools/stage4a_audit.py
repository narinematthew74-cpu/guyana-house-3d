"""Read-only historical run/data and environment snapshot. Does not import training."""
import argparse
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import sys

ROOT=Path(__file__).resolve().parents[2]


def run(output):
    import numpy as np
    from PIL import Image
    sys.path.insert(0,str(ROOT/'ai'))
    from ghai.datasets.example import read_jsonl,SEG_CLASSES
    output.mkdir(parents=True,exist_ok=True)
    base=ROOT/'ai/datasets/public/commercial_compatible/resplan/prepared'
    counts=np.zeros(5,np.int64);images=0
    for ex in read_jsonl(base/'examples.jsonl'):
        if ex.split!='train':continue
        mask=base/'masks'/f'{ex.exampleId}.png'
        a=np.asarray(Image.open(mask));counts+=np.bincount(a.ravel(),minlength=5)[:5];images+=1
    runs=[]
    for name in ('R20261003-124349-commercial_compatible-quick','R20261009-103214-commercial_compatible-quick'):
        path=ROOT/'ai/runs'/name;rec=json.loads((path/'run.json').read_text())
        runs.append({k:rec.get(k) for k in ('runId','config','counts','datasets','history','bestEpoch','trainingSeconds','hardware','initializedFrom')})
        runs[-1]['modelSha256']=hashlib.sha256((path/'model.pt').read_bytes()).hexdigest()
    report={'schema':'ghx.stage4a-history-audit/1','trainingPerformed':False,'runs':runs,
            'classPixels':{c:int(n) for c,n in zip(SEG_CLASSES,counts)},'classFractions':{c:float(n/counts.sum()) for c,n in zip(SEG_CLASSES,counts)},
            'trainingImagesCounted':images,'note':'Training masks only; no final test images opened. Pixel imbalance is evidence, not proof of regression causality.'}
    (output/'history.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    packages=sorted({(d.metadata['Name'],d.version) for d in metadata.distributions()},key=lambda x:x[0].lower())
    (output/'environment.json').write_text(json.dumps({'python':platform.python_version(),'packages':dict(packages)},indent=2))
    lock=ROOT/'ai/environments/windows-py312-observed.lock.txt';lock.parent.mkdir(parents=True,exist_ok=True)
    lock.write_text('# Observed Windows Python 3.12.10 development environment, 2026-10-23.\n# Exact versions; archive wheels for offline recreation. Not a wheel hash lock.\n'+'\n'.join(f'{n}=={v}' for n,v in packages if n.lower() not in ('pip','setuptools'))+'\n')
    print(json.dumps({'trainingImagesCounted':images,'classFractions':report['classFractions'],'output':str(output)},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.output)
