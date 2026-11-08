from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_selection import choose

if __name__=='__main__':
    protected();out=fresh(WORK/'selection-v1')
    rows=read(WORK/'prepared-v3/validation.json')['rows']
    policy=read(ROOT/'ai/experiments/stage5g/protocol-v1.json')
    profile=read(PREVIOUS/'frozen-calibration.json')['configuration']['geometryProfile']
    result=choose(rows,policy,profile)
    result['protocolSha256']=sha(ROOT/'ai/experiments/stage5g/protocol-v1.json')
    result['validationSha256']=sha(WORK/'prepared-v3/validation.json')
    result['codeHashes']={p.relative_to(ROOT).as_posix():sha(p) for p in [ROOT/'ai/ghai/realworld/stage5g_geometry.py',ROOT/'ai/ghai/realworld/stage5g_selection.py']}
    dump(out/'frozen.json',result);print(result['selected'],flush=True)
