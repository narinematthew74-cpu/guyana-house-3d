"""Seal completed isolated diagnosis; no training, deployment or production writes."""
from pathlib import Path
from datetime import datetime,timezone
import sys,json,re,subprocess,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5g import ROOT,WORK,PREVIOUS,read,dump,sha,protected

def log(name):
    b=(WORK/name).read_bytes()
    return b.decode('utf-16' if b.startswith(b'\xff\xfe') else 'utf-8-sig')

if __name__=='__main__':
    final=ROOT/'docs/benchmarks/stage5g-v1/verification.json'
    if final.exists():raise FileExistsError('Stage5G evidence already sealed')
    protected();initial=read(WORK/'initial-state.json');assert sha(initial['archive'])==initial['archiveSha256']
    previous=read(ROOT/'docs/benchmarks/stage5f-v1/verification.json')
    for name,digest in previous['evidenceJsonHashes'].items():assert sha(PREVIOUS/name)==digest,name
    for name,digest in previous['evidenceOtherFileHashes'].items():assert sha(PREVIOUS/name)==digest,name
    selected=read(WORK/'selection-v1/frozen.json')
    assert selected['minimumEvidencePassed'] and not selected['testDataOpenedBySelection']
    for name,digest in selected['codeHashes'].items():assert sha(ROOT/name)==digest,name
    assert selected['validationSha256']==sha(WORK/'prepared-v3/validation.json')
    assert selected['protocolSha256']==sha(ROOT/'ai/experiments/stage5g/protocol-v1.json')
    pools=read(ROOT/'.verification/stage5e/pools.json');roles=[{r['sourceId'] for r in pools[k]} for k in ('training','monitoring','independentEvaluation')]
    assert all(not a&b for i,a in enumerate(roles) for b in roles[i+1:])
    assert not set(pools['legacyEvaluationIds'])&(roles[0]|roles[1]|roles[2])
    prepared=read(WORK/'prepared-v3/audit.json');diagnosis=read(WORK/'diagnosis-v2/summary.json');result=read(WORK/'evaluation-v2/results.json')
    assert prepared['baselineReproduced'] and diagnosis['stage5fWallAndRoomRasterIoUReproduced']
    assert len(diagnosis['exactReplayedStage5FHouseGeometry'])==76 and len(result['rows'])==76
    assert diagnosis['baselineStageCounts']['B']=={'TP':433,'FP':1856,'proposals':2289}
    assert diagnosis['baselineStageCounts']['D']=={'TP':56,'FP':100,'proposals':156}
    assert result['frozenConfigurationSha256']==sha(WORK/'selection-v1/frozen.json')
    assert '152 passed' in log('python-regression-v2.log') and '3 passed' in log('visibility-regression.log')
    assert '613 passed' in log('frontend-tests.log') and '22 passed' in log('backend-tests.log')
    assert 'error' not in log('frontend-typecheck.log').lower() and 'error' not in log('frontend-lint.log').lower()
    assert read(WORK/'desktop-native/report.json')['passed'] and read(WORK/'desktop-verification.json')['passed']
    assert read(WORK/'evaluation-v2/viewer-test.json')['passed'] and read(WORK/'frontend-geometry.json')['passed']
    performance=read(WORK/'performance-v1/results.json');assert performance['completed'] and performance['requests']==3
    assert sum(r['timedOut'] for r in performance['rows'])==0
    assert len(list((WORK/'performance-v1').glob('r0-*/performance.json')))==3
    assert read(WORK/'interaction-analysis.json')['wholeBuildingEffortImprovementEstablished'] is False
    assert not list((ROOT/'ai/experiments/stage5g').rglob('*.pt'))
    assert not [p for p in WORK.rglob('*.pt') if not any(part.startswith('pytest-') for part in p.relative_to(WORK).parts)]
    for r in result['rows']:
        base=r['outputs']['production']['house']
        assert r['outputs']['review']['house']==base
        for mode in ('hard','soft','ranking'):
            h=r['outputs'][mode]['house'];assert all(h[k]==base[k] for k in base if k!='openings')
            assert all(o in h['openings'] for o in base['openings'])
    report=ROOT/'docs/AI_STAGE5G_ROOT_CAUSE_REPORT.md'
    for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf-8')):
        if target.startswith('http') or target=='benchmarks/stage5g-v1/verification.json':continue
        assert (report.parent/target).exists(),target
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');files=[]
    for name in sorted(set(names)):
        p=ROOT/name
        if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if p.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi') or p==final:continue
        files.append((p,name))
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('post-stage5g-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p,name in files:z.write(p,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    source_paths=[p for base in (ROOT/'ai/ghai/realworld',ROOT/'ai/tools',ROOT/'ai/tests',ROOT/'tools') for p in base.glob('*stage5g*') if p.is_file()]
    source_paths+=list((ROOT/'ai/experiments/stage5g').glob('*.json'))
    source_hashes={p.relative_to(ROOT).as_posix():sha(p) for p in source_paths}
    artifacts={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*') if p.is_file()
        and p.suffix.lower() in ('.json','.jsonl','.html','.png','.npz','.log')
        and p.name not in ('finish.log','completion.json')
        and not any(x.startswith(('native-data-','pytest-')) for x in p.relative_to(WORK).parts)}
    protected()
    seal={'schema':'ghx.stage5g-verification/1','completed':True,'completedUtc':datetime.now(timezone.utc).isoformat(),
        'trainingRuns':0,'productionChanged':False,'productionPreprocessingChanged':False,'modelPromoted':False,
        'deploymentRecommended':False,'commercialDeploymentAllowed':False,
        'productionSha256':read(ROOT/'ai/runs/active-model.json')['sha256'],
        'detectorSha256':read(ROOT/'.verification/stage5e/candidate.json')['modelSha256'],
        'protectedInputFilesUnchanged':len(initial['protected']),'stage5fSealedEvidenceUnchanged':True,
        'reportSha256':sha(report),'summarySha256':sha(ROOT/'docs/benchmarks/stage5g-v1/results-summary.json'),
        'sourceHashes':source_hashes,'evidenceHashes':artifacts,
        'frozenConfigurationSha256':sha(WORK/'selection-v1/frozen.json'),
        'tests':{'pythonStageRegression':152,'additionalVisibilityRegression':3,'frontend':613,'backend':22,
            'typecheck':True,'lint':True,'nativeInstalledUi':True,'offlineInspector':True,'frontendGeometryCases':76,'frontendGeometryStrategies':10,
            'desktopPayloadsUnchanged':4,'executableHashesUnchanged':3,'actualRestrictedUiTaskReplications':2,'actualHumanParticipants':0},
        'freshResearchRequests':3,'controlledNeuralRequestTimeouts':0,'newDatasetsDownloaded':0,
        'preStageCheckpoint':{k:initial[k] for k in ('archive','archiveSha256','sourceFiles')},
        'postStageCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(files)},
        'recommendation':'E: field-of-view/wall recognition, shared geometry contract, then opening precision and complete-task human review; await new approval.'}
    dump(final,seal);dump(WORK/'completion.json',seal);print('Stage5G sealed: diagnosis complete, zero training/deployment, production intact',flush=True)
