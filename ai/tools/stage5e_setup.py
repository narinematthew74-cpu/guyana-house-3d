"""Acquire reviewed small research assets; no system/production environment changes."""
from pathlib import Path
import ast
import hashlib
import json
import subprocess
import sys
import urllib.request
import venv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5e_data import ROOT,WORK,read,dump,sha,protected


def fetch(url,path,maximum,expected=None):
    if path.exists():raise FileExistsError(path)
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'GuyanaHouse3D-research'}),timeout=60) as response:
        data=response.read(maximum+1)
    if len(data)>maximum:raise ValueError('Reviewed download size exceeded')
    if expected and hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Download hash mismatch')
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    return {'url':url,'bytes':len(data),'sha256':sha(path)}


if __name__=='__main__':
    protected()
    if (WORK/'setup.json').exists():raise FileExistsError('Setup already completed')
    review=read(WORK/'upstream-review.json');commit=review['commit']
    vendor=WORK/'vendor';original=vendor/'original';adapted=vendor/'ghai_yolox';adapted.mkdir(parents=True,exist_ok=False)
    base=f'https://raw.githubusercontent.com/Megvii-BaseDetection/YOLOX/{commit}/'
    names=['LICENSE','exps/default/yolox_nano.py','yolox/models/network_blocks.py','yolox/models/darknet.py',
           'yolox/models/losses.py','yolox/models/yolo_pafpn.py','yolox/models/yolo_head.py','yolox/models/yolox.py',
           'yolox/utils/boxes.py','yolox/utils/compat.py']
    receipts={name:fetch(base+name,original/name,100000) for name in names}
    assert 'Apache License' in (original/'LICENSE').read_text()
    patches={}
    for name in names:
        if '/models/' not in name:continue
        text=(original/name).read_text(encoding='utf-8')
        if name.endswith('yolo_head.py'):
            text=text.replace('from loguru import logger','from logging import getLogger\nlogger = getLogger("ghai.stage5e.yolox")')
            text=text.replace('from yolox.utils import','from ._utils import')
        target=adapted/Path(name).name;target.write_text(text,encoding='utf-8')
        patches[name]={'originalSha256':receipts[name]['sha256'],'adaptedSha256':sha(target)}
    (adapted/'__init__.py').write_text('# Research-only subset of original YOLOX; see adjacent original/LICENSE.\n')
    functions=[]
    for filename,wanted in [('yolox/utils/boxes.py',{'bboxes_iou','cxcywh2xyxy'}),('yolox/utils/compat.py',{'meshgrid'})]:
        text=(original/filename).read_text();tree=ast.parse(text)
        functions.extend(ast.get_source_segment(text,n) for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in wanted)
    assert len(functions)==3
    helper='# Copyright (c) Megvii Inc. Apache-2.0; exact selected upstream helper functions.\nimport torch\nimport numpy as np\n_TORCH_VER=[int(x) for x in torch.__version__.split(".")[:2]]\n\n'+'\n\n'.join(functions)
    helper+='\n\ndef visualize_assign(*args, **kwargs):\n    raise NotImplementedError("Assignment visualization is outside the isolated subset")\n'
    (adapted/'_utils.py').write_text(helper,encoding='utf-8')
    dump(vendor/'adaptations.json',{'commit':commit,'patches':patches,'neuralAndAssignmentMathChanged':False,
        'changes':['Standard-library logging instead of loguru','Local helper import instead of torchvision-dependent utility aggregate',
                   'Three exact upstream helper functions extracted by AST','Optional assignment visualization explicitly unsupported'],
        'nms':'Separate tested classwise numpy NMS; no compiled torchvision dependency'})
    assets=[a for a in review['release']['assets'] if a['name']=='yolox_nano.pth'];assert len(assets)==1
    asset=assets[0];assert asset['size']==7694953 and asset['browser_download_url'].startswith('https://github.com/Megvii-BaseDetection/YOLOX/releases/')
    rights={'source':'Official Megvii YOLOX release 0.1.1rc0','codeLicense':'Apache-2.0',
        'weightsNotice':'Official publisher asset; no separate model-card licence discovered. Code licence is not a commercial data-rights clearance.',
        'use':'Internal noncommercial research only; no commercial rights asserted',
        'necessity':'A 7.7MB pretrained Nano feature extractor allows a bounded CPU head-adaptation experiment; untrained features would not be a useful frozen-backbone control.',
        'expectedBytes':asset['size']}
    dump(WORK/'asset-review.json',rights)
    weights=WORK/'assets/yolox_nano.pth';weight_receipt=fetch(asset['browser_download_url'],weights,8_000_000)
    assert weight_receipt['bytes']==asset['size']
    with urllib.request.urlopen('https://pypi.org/pypi/pycocotools/2.0.11/json',timeout=30) as response:meta=json.load(response)
    wheel=next(f for f in meta['urls'] if f['filename']=='pycocotools-2.0.11-cp312-abi3-win_amd64.whl')
    assert wheel['size']<100_000 and meta['info']['license']=='FreeBSD'
    dependency={'source':'https://github.com/ppwwyyxx/cocoapi','version':'2.0.11','license':'FreeBSD/BSD notice in wheel',
        'bytes':wheel['size'],'necessity':'Use the standard COCO evaluator, avoiding a hand-implemented AP metric',
        'dependencies':'numpy already available; --no-deps prevents further downloads'}
    dump(WORK/'coco-dependency-review.json',dependency)
    wheel_path=WORK/'assets'/wheel['filename'];wheel_receipt=fetch(wheel['url'],wheel_path,100_000,wheel['digests']['sha256'])
    environment=WORK/'env';venv.EnvBuilder(with_pip=True).create(environment)
    site=environment/'Lib/site-packages'
    # Explicit read-only dependency reuse; never pip-install into the backend venv.
    (site/'existing_cpu_libraries.pth').write_text(str(ROOT/'backend/.venv/Lib/site-packages')+'\n')
    python=environment/'Scripts/python.exe'
    subprocess.run([str(python),'-m','pip','install','--no-deps','--no-index',str(wheel_path)],check=True)
    dump(WORK/'setup.json',{'passed':True,'sourceCommit':commit,'sourceReceipts':receipts,'weights':weight_receipt,
        'wheel':wheel_receipt,'environment':str(environment),'sharedReadOnlyLibraries':str(ROOT/'backend/.venv/Lib/site-packages'),
        'newPackages':['pycocotools==2.0.11 (77,570-byte wheel)'],'noTorchOrTorchvisionInstall':True,
        'researchOnly':True,'commercialUse':'not_allowed','productionEnvironmentChanged':False})
    protected();print('Isolated CPU detector environment prepared; no training yet',flush=True)
