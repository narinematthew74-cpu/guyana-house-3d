"""Freeze room recognition and evaluation gates before fresh test inference."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
from ghai.realworld.stage7c_instances import InstanceDocument
W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    assert not (W/'frozen.json').exists() and not (W/'final').exists()
    assert read(W/'development-selection.json')['selected']
    schema=ROOT/'ai/experiments/stage7c/room-instances.schema.json';schema.parent.mkdir(exist_ok=True)
    dump(schema,InstanceDocument.model_json_schema())
    files=[ROOT/'ai/ghai/realworld'/f'stage7c_{n}.py' for n in ['instances','metrics']]
    files += [ROOT/'ai/tools'/f'stage7c_{n}.py' for n in ['prepare','baseline','topology','evaluate','freeze','run']]
    files += [ROOT/'ai/tests/test_stage7c.py',schema]
    for n,h in read(W/'initial.json')['protected'].items():assert sha(ROOT/n)==h,n
    dump(W/'frozen.json',{'codeHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in files},'reservationSha256':sha(W/'final.json'),
        'gatesSha256':sha(W/'gates.json'),'selectionSha256':sha(W/'development-selection.json'),
        'noTraining':True,'note':'Development candidates failed baseline recall gate. Final evaluation is diagnostic, not permission to promote.'})
    print('Frozen before 18 fresh final drawings; failed development gates remain explicit.')
