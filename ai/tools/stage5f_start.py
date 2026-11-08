"""Checkpoint and verify immutable Stage5E inputs before calibration."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess,sys,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha

if __name__=='__main__':
    WORK.mkdir(parents=True,exist_ok=False)
    seal=read(ROOT/'docs/benchmarks/stage5e-v1/verification.json');assert seal['completed'] and seal['trainingRuns']==1
    assert sha(ROOT/'docs/AI_STAGE5E_DETECTOR_REPORT.md')==seal['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage5e-v1/results-summary.json')==seal['summarySha256']
    for name,digest in seal['evidenceJsonHashes'].items():assert sha(PREVIOUS/name)==digest,name
    ready=read(PREVIOUS/'readiness.json');pools=read(PREVIOUS/'pools.json')
    assert ready['passed'] and ready['revision']==3 and sha(PREVIOUS/'pools.json')==ready['poolSha256']
    assert read(PREVIOUS/'isolation.json')['passed'] and read(PREVIOUS/'isolation.json')['poolSha256']==ready['poolSha256']
    roles=[{r['sourceId'] for r in pools[k]} for k in ('training','monitoring','independentEvaluation')]
    assert all(not a&b for i,a in enumerate(roles) for b in roles[i+1:])
    assert not set(pools['legacyEvaluationIds'])&(roles[0]|roles[1]|roles[2])
    inputs=read(PREVIOUS/'initial-state.json')['protected'].copy()
    paths=list((ROOT/'ai').rglob('*stage5e*.py'))+list((ROOT/'tools').glob('*stage5e*'))
    paths+=list((ROOT/'ai/experiments/stage5e').glob('*.json'))
    paths+=[ROOT/'docs/AI_STAGE5E_DETECTOR_REPORT.md',ROOT/'docs/benchmarks/stage5e-v1/verification.json',
        ROOT/'docs/benchmarks/stage5e-v1/results-summary.json',PREVIOUS/'pools.json',PREVIOUS/'isolation.json',
        PREVIOUS/'candidate.json',PREVIOUS/'pilot-claim.json',ROOT/'ai/benchmarks/manifests/final-test-reservations-v1.json']
    directory=Path(read(PREVIOUS/'candidate.json')['directory'])
    for name,digest in seal['checkpointHashes'].items():assert sha(directory/name)==digest;paths.append(directory/name)
    for path in paths:inputs[path.relative_to(ROOT).as_posix()]=sha(path)
    for name,digest in inputs.items():assert sha(ROOT/name)==digest,name
    checkpoint=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('pre-stage5f-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');count=0
    with zipfile.ZipFile(checkpoint,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name in sorted(set(names)):
            path=ROOT/name
            if not name or not path.is_file() or name.startswith(('ai/datasets/public/','.verification/')):continue
            if path.suffix.lower() in ('.pt','.pth','.exe','.zip','.msi','.pyd'):continue
            z.write(path,name);count+=1
    dump(WORK/'initial-state.json',{'createdUtc':datetime.now(timezone.utc).isoformat(),'protected':inputs,
        'previousSealSha256':sha(ROOT/'docs/benchmarks/stage5e-v1/verification.json'),
        'poolSha256':ready['poolSha256'],'archive':str(checkpoint),'archiveSha256':sha(checkpoint),'sourceFiles':count,
        'authorization':'Stage5F calibration/fusion/evaluation only; zero training, no production changes, no deployment'})
    print('Stage5F checkpoint and immutable-input verification passed',flush=True)
