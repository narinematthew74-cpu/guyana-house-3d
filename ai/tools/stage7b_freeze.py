"""Freeze development-selected preservation rules before fresh test inference."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
from ghai.realworld.stage7b_topology import POLICY
WORK=ROOT/'.verification/stage7b'
if __name__=='__main__':
    assert not (WORK/'frozen.json').exists() and not (WORK/'final').exists()
    assert read(WORK/'baseline-reproduction.json')['passed']
    assert read(WORK/'development-selection.json')['chosen']=='lineageOnly' and POLICY['projectNewSupportedRegions'] is False
    for n,h in read(WORK/'initial.json')['protected'].items():assert sha(ROOT/n)==h,n
    files=[*ROOT.glob('ai/ghai/realworld/stage7b*.py'),*ROOT.glob('ai/tests/test_stage7b*.py'),ROOT/'ai/experiments/stage7b/scene.schema.json']
    files += [ROOT/'ai/tools'/('stage7b_'+name+'.py') for name in ['prepare','case','run','topology_case','topology_run','select','freeze']]
    dump(WORK/'frozen.json',{'codeHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in files if p.is_file()},'reservationSha256':sha(WORK/'final.json'),
        'familyPartitionsSha256':sha(WORK/'family-partitions.json'),'developmentSelectionSha256':sha(WORK/'development-selection.json'),
        'policy':POLICY,'testExamples':24,'noTraining':True,'productionModel':read(ROOT/'ai/runs/active-model.json'),
        'acceptance':'No automatic promotion. Compare paired room F1/missing/merge rates, room/wall IoU, geometry validity, per-drawing regressions, memory and CPU time. A representation improvement alone does not qualify.',
        'limitations':'Known-family isolation only; independent adjacency truth and physical dimensions unavailable. Unknown family links remain possible.'})
    print('Frozen for 24 unseen cases; no test-set parameter tuning permitted')
