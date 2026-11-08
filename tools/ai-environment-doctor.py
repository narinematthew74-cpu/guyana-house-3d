"""Read-only AI environment diagnosis. Optional inference never trains or selects a model."""
from pathlib import Path
import argparse
import hashlib
import importlib.metadata as metadata
import json
import os
import platform
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'ai'))


def inspect(infer=False, threads=4, native_threads=False):
    providers = [d.metadata['Name'] for d in metadata.distributions() if d.metadata['Name'].lower().replace('_','-') in
                 ('opencv-python','opencv-python-headless','opencv-contrib-python','opencv-contrib-python-headless')]
    report = {'schema':'ghx.ai-environment/1', 'executable':sys.executable, 'prefix':sys.prefix,
              'python':platform.python_version(), 'platform':platform.platform(), 'opencvProviders':providers,
              'environment':{k:os.environ.get(k) for k in ('OMP_NUM_THREADS','MKL_NUM_THREADS','PYTHONPATH')},
              'errors':[]}
    if len(providers) != 1:
        report['errors'].append('Exactly one OpenCV wheel provider is required')
    checked=subprocess.run([sys.executable,'-m','pip','check'],capture_output=True,text=True)
    report['pipCheck']={'exitCode':checked.returncode,'output':checked.stdout+checked.stderr}
    if checked.returncode:
        report['errors'].append('pip dependency check failed')
    try:
        import cv2
        import numpy as np
        import torch
        report.update({'numpy':np.__version__,'opencv':cv2.__version__,'torch':torch.__version__,
                       'cudaBuild':torch.version.cuda,'cudaAvailable':torch.cuda.is_available(),
                       'originalCvThreads':cv2.getNumThreads(),'originalTorchThreads':torch.get_num_threads()})
        report['nativeFiles']={str(p):hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in Path(cv2.__file__).parent.glob('*.pyd')}
        # A deterministic bounded diagnostic profile, not a production behavior change.
        if not native_threads:
            cv2.setNumThreads(1);torch.set_num_threads(threads)
        report['diagnosticThreads']={'opencv':cv2.getNumThreads(),'torch':torch.get_num_threads()}
        a=np.zeros((128,128),np.uint8);a[20:100,20:100]=255
        cv2.connectedComponentsWithStats(a);cv2.findContours(a,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        cv2.resize(a,(256,256));cv2.GaussianBlur(a,(5,5),0)
        cv2.warpPerspective(a,np.eye(3),(128,128));cv2.HoughLinesP(a,1,np.pi/180,10)
        x=torch.ones((1,1,16,16));assert torch.nn.functional.conv2d(x,torch.ones((1,1,3,3))).shape==(1,1,14,14)
        report['smokePassed']=True
        if infer:
            from ghai.nn.infer import run
            pin=json.loads((ROOT/'ai/runs/active-model.json').read_text())
            out=ROOT/'.verification/stage4a/environment-inference'/str(os.getpid())
            start=time.monotonic()
            result=run(ROOT/'ai/datasets/public/commercial_compatible/resplan/prepared/images/resplan-10047.png',
                       ROOT/'ai/runs'/pin['runId'],out,width='12m')
            report['inference']={'seconds':time.monotonic()-start,'house':result.get('house'),
                                 'objects':result.get('objects'),'run':pin['runId']}
            if not result.get('houseModel'):
                report['errors'].append('Recognition did not produce a valid house')
    except Exception:
        report['errors'].append(traceback.format_exc())
    report['passed']=not report['errors']
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--infer',action='store_true');parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--native-threads',action='store_true',help='Retain production/native thread defaults')
    args=parser.parse_args();result=inspect(args.infer,native_threads=args.native_threads);args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2));sys.exit(0 if result['passed'] else 1)
