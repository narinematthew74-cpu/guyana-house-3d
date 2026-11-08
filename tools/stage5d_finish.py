"""Seal Stage 5D source/evidence, explicitly without training or deployment."""
from pathlib import Path
import json
import re
import subprocess
import sys
import zipfile
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5d import ROOT,WORK,read,dump,sha,protected


if __name__=='__main__':
    output=ROOT/'docs/benchmarks/stage5d-v1/verification.json'
    if output.exists():raise FileExistsError('Verification already sealed')
    count=protected()
    initial=read(WORK/'initial-state.json')
    assert sha(initial['archive'])==initial['archiveSha256']
    summary=read(ROOT/'docs/benchmarks/stage5d-v1/results-summary.json')
    assert not summary['trainingPerformed'] and not summary['productionChanged']
    pin=read(ROOT/'ai/runs/active-model.json')
    baseline=read(ROOT/'.verification/stage5c/baseline-real-v1/results.json')['models'][0]
    assert baseline['runId']==pin['runId'] and baseline['sha256']==pin['sha256'] and baseline['selected']
    old=read(ROOT/'docs/benchmarks/stage5c-v1/verification.json')
    candidate=Path(old['candidateModel']['directory'])
    assert {p.name for p in candidate.glob('*.pt')}==set(old['checkpointHashes'])
    assert all(sha(candidate/name)==digest for name,digest in old['checkpointHashes'].items())
    assert not list((ROOT/'ai/experiments/stage5d').rglob('*.pt'))
    # Existing runtime/recovery unit tests deliberately write 1-37 byte dummy .pt
    # fixtures. They are not neural checkpoints; retain them as test evidence.
    fixtures={}
    for path in WORK.rglob('*.pt'):
        if not path.is_file():continue
        relative=path.relative_to(WORK)
        assert relative.parts[0]=='pytest-regression-v1' and 0<path.stat().st_size<=37,relative
        fixtures[relative.as_posix()]={'bytes':path.stat().st_size,'sha256':sha(path)}
    assert not list((ROOT/'ai/experiments/stage5d').rglob('*.onnx'))
    proposal=read(ROOT/'ai/experiments/stage5d/detector-proposal-v1.json')
    assert not proposal['executionEnabled'] and not proposal['trainingAuthorized'] and not proposal['productionPromotionAllowed']
    export=WORK/'objects-v1';source=read(export/'summary.json')
    assert all(sha(export/name)==digest for name,digest in source['files'].items())
    report=ROOT/'docs/AI_STAGE5D_RECOGNITION_REDESIGN_REPORT.md'
    for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf-8')):
        if target.startswith('http') or target=='benchmarks/stage5d-v1/verification.json':continue
        assert (report.parent/target).exists(),target
    directory=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'
    archive=directory/('post-stage5d-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    paths=[]
    for name in sorted(set(names)):
        path=(ROOT/name).resolve()
        if not name or not path.is_file() or not path.is_relative_to(ROOT):continue
        if name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if path==output or path.suffix.lower() in ('.pt','.exe','.zip','.pyd','.msi'):continue
        paths.append((path,name))
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for path,name in paths:z.write(path,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    evidence={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*.json')
              if not any(part.startswith('pytest') for part in p.relative_to(WORK).parts)}
    verification={'schema':'ghx.stage5d-verification/1','completedUtc':datetime.now(timezone.utc).isoformat(),
        'completed':True,'trainingPerformed':False,'modelDeployed':False,'productionChanged':False,
        'newDependenciesInstalled':False,'pretrainedWeightsDownloaded':False,'researchOnly':True,
        'protectedFilesUnchanged':count,'stage5cResearchCheckpointsUnchanged':True,
        'dummyUnitTestCheckpointFixtures':fixtures,
        'tests':summary['tests'],'desktop':summary['desktop'],
        'preStageSourceCheckpoint':{k:v for k,v in initial.items() if k in ('archive','archiveSha256','sourceFiles')},
        'postStageSourceCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(paths),
            'note':'Current sources including preexisting changes; excludes data/binaries and this final self-referencing manifest'},
        'evidenceJsonHashes':evidence,'reportSha256':sha(report),
        'summarySha256':sha(ROOT/'docs/benchmarks/stage5d-v1/results-summary.json'),
        'limitations':['No specialized detector was trained or benchmarked; latency/accuracy are unmeasured.',
            'Research-only CubiCasa rights do not authorize commercial deployment.',
            'Host load uncontrolled; profile calls did not enforce HTTP deadlines.',
            'No independent regional drawings; unknown family duplicates may remain.',
            'Detector-specific partial-target losses, fusion and runtime adapters remain future work.']}
    dump(output,verification);dump(WORK/'completion.json',verification)
    print('Stage 5D complete, evidence sealed, no training/deployment, production unchanged')
