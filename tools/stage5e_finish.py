"""Seal one completed Stage 5E pilot and its evaluation; no training/deployment."""
from pathlib import Path
from datetime import datetime,timezone
import json,re,subprocess,sys,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5e_data import ROOT,WORK,read,dump,sha,protected


def log(name):
    data=(WORK/name).read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig')


if __name__=='__main__':
    final=ROOT/'docs/benchmarks/stage5e-v1/verification.json'
    if final.exists():raise FileExistsError('Final evidence already sealed')
    protected();initial=read(WORK/'initial-state.json');candidate=read(WORK/'candidate.json')
    assert sha(initial['archive'])==initial['archiveSha256']
    audit=read(WORK/'training-audit.json');assert audit['passed'] and audit['trainingRuns']==1
    assert audit['optimizerUpdates']==candidate['optimizerUpdates']<=120 and candidate['wallSeconds']<=900
    assert read(WORK/'pilot-claim.json')['maximumRuns']==1 and candidate['researchOnly'] and not candidate['productionPromotionAllowed']
    experiments=[p for p in (ROOT/'ai/experiments/stage5e').glob('E*') if p.is_dir()]
    directory=Path(candidate['directory']);assert experiments==[directory]
    expected={r['file'] for r in candidate['checkpoints']}|{'model.pt'}
    assert {p.name for p in directory.glob('*.pt')}==expected
    assert sha(directory/'model.pt')==candidate['modelSha256']
    assert '114 passed' in log('python-regression-final.log')
    assert '18 passed, 1 skipped' in log('default-environment-tests-final.log')
    assert '613 passed' in log('frontend-tests.log') and '22 passed' in log('backend-tests.log')
    assert read(WORK/'baseline-gate.json')['passed'] and read(WORK/'baseline-metrics.json')['passed']
    readiness=read(WORK/'readiness.json');assert readiness['passed'] and readiness['revision']==3
    assert sha(WORK/'pools.json')==readiness['poolSha256']==read(WORK/'isolation.json')['poolSha256']
    assert read(WORK/'isolation.json')['passed']
    evaluation=read(WORK/'detector-evaluation-v1/results.json');assert len(evaluation['rows'])==76
    assert evaluation['modelSha256']==candidate['modelSha256'] and not evaluation['modelPromoted']
    assert read(WORK/'detector-evaluation-v1/viewer-test.json')['passed'] and read(WORK/'desktop-verification.json')['passed']
    assert read(WORK/'visual-review.json')['completed']
    replay=read(WORK/'fusion-replay.json');assert replay['passed'] and replay['cases']==76
    hybrid_results=read(WORK/'hybrid-evaluation-v1/results.json')
    assert hybrid_results['validHouses']==76 and hybrid_results['baselineValidHouses']==76
    hybrid=read(WORK/'hybrid-status.json')
    assert hybrid['recognitionGatePassed']==evaluation['usefulRecognitionForHybridPrototype']
    # Rehash every original test image after inference/inspection, using its sealed baseline identity.
    original_count=0
    for cohort in ('baseline-real-v1','baseline-independent-v1'):
        base=WORK/cohort
        for row in read(base/'results.json')['models'][0]['examples']:
            truth=read(base/row['path']/'ground-truth.json')
            assert sha(truth['image']['file'])==row['sourceImageSha256'];original_count+=1
    assert original_count==76
    report=ROOT/'docs/AI_STAGE5E_DETECTOR_REPORT.md'
    for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf-8')):
        if target.startswith('http') or target=='benchmarks/stage5e-v1/verification.json':continue
        assert (report.parent/target).exists(),target
    checkpoint_dir=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'
    archive=checkpoint_dir/('post-stage5e-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');files=[]
    for name in sorted(set(names)):
        path=(ROOT/name).resolve()
        if not name or not path.is_file() or not path.is_relative_to(ROOT):continue
        if name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if path==final or path.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi'):continue
        files.append((path,name))
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for path,name in files:z.write(path,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    setup=read(WORK/'setup.json')
    assert sha(WORK/'assets/yolox_nano.pth')==setup['weights']['sha256']
    evidence={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*.json')
        if not any(x.startswith(('pytest','env','vendor')) for x in p.relative_to(WORK).parts)}
    protected()
    verification={'schema':'ghx.stage5e-verification/1','completedUtc':datetime.now(timezone.utc).isoformat(),'completed':True,
        'trainingRuns':1,'optimizerUpdates':candidate['optimizerUpdates'],'selectedUpdates':candidate['selectedUpdates'],
        'productionChanged':False,'productionModelChanged':False,'productionPreprocessingChanged':False,
        'detectorDeployed':False,'commercialDeploymentAllowed':False,'additionalTrainingAuthorized':False,
        'modelSha256':candidate['modelSha256'],'candidateDirectory':str(directory),'trainingAudit':audit,
        'protectedFilesUnchanged':len(initial['protected']),'originalTestImagesRehashed':original_count,
        'tests':{'pythonRegressionPassed':114,'stage5eContractsIncluded':19,'frontendPassed':613,'backendPassed':22,
            'ordinaryBackendStage5ePassed':18,'ordinaryBackendExpectedApSkip':1,
            'offlineInspectorPassed':True,'desktopPayloadsUnchanged':4,'nativeUiRerun':False},
        'fusionReplayPassed':True,'hybridValidHouses':76,'deploymentRecommended':False,
        'preStageSourceCheckpoint':{k:initial[k] for k in ('archive','archiveSha256','sourceFiles')},
        'postStageSourceCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(files),
            'note':'Current source including preexisting changes; excludes licensed datasets, weights/binaries and this self-referencing final manifest'},
        'checkpointHashes':{name:sha(directory/name) for name in sorted(expected)},
        'evidenceJsonHashes':evidence,'reportSha256':sha(report),
        'summarySha256':sha(ROOT/'docs/benchmarks/stage5e-v1/results-summary.json'),
        'researchOnly':True,'hybrid':hybrid,'deploymentRecommendation':'Do not deploy: door precision declines, wall occupancy regresses and research-only rights apply; stop for user review'}
    dump(final,verification);dump(WORK/'completion.json',verification)
    print('Stage5E sealed: one bounded pilot, full evaluation/tests, production unchanged; no further training')
