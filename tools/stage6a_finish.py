"""Seal isolated Stage6A only after evaluation, tests, desktop and preservation gates."""
from pathlib import Path
from datetime import datetime,timezone
import sys,re,subprocess,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage6a import ROOT,WORK,PREVIOUS,read,dump,sha,protected
from stage6a_verify import frozen_inputs,previous_evidence

def log(name):
    b=(WORK/name).read_bytes()
    return b.decode('utf-16' if b.startswith(b'\xff\xfe') else 'utf-8-sig')

if __name__=='__main__':
    final=ROOT/'docs/benchmarks/stage6a-v1/verification.json'
    if final.exists():raise FileExistsError('Stage6A evidence already sealed')
    frozen_inputs();previous_evidence();initial=read(WORK/'initial-state.json')
    assert sha(initial['archive'])==initial['archiveSha256']
    assert sha(ROOT/'docs/benchmarks/stage5g-v1/verification.json')==initial['previousSealSha256']
    frozen=read(WORK/'frozen.json');selection_time=datetime.fromisoformat(frozen['finalizedBeforeHeldOutUtc']).timestamp()
    assert read(WORK/'validation-v1/progress.json')['completed'] and read(WORK/'evaluation-v1/progress.json')['completed']
    assert len(read(WORK/'validation-v1/progress.json')['rows'])==24
    assert len(read(WORK/'evaluation-v1/progress.json')['rows'])==76
    results=read(WORK/'evaluation-report-v1/results.json');assert len(results['rows'])==76
    old={r['sourceId']:r for r in read(PREVIOUS/'evaluation-v2/results.json')['rows']}
    for row in results['rows']:
        path=Path(row['path']);assert path.joinpath('results.json').stat().st_mtime>selection_time
        assert row['outputs']['A']['house']==old[row['sourceId']]['outputs']['production']['house']
        assert row['outputs']['A']['reconstructionMetrics']==old[row['sourceId']]['outputs']['production']['quality']
        assert row['outputs']['B']['recognition']==row['outputs']['C']['recognition']
        c=row['coverage'];assert c['sourcePixels']==c['coveredPixels'] and c['minimumObservations']>=1 and c['sourceCrop'] is None
        actual=read(path/'results.json');assert actual['modelSha256']==read(ROOT/'ai/runs/active-model.json')['sha256']
        assert actual['resources']['peakRssBytes']<read(ROOT/'ai/experiments/stage6a/protocol-v1.json')['maximumWorkerRssBytes']
        assert row['outputs']['C']['reconstructionMetrics']['quality']['valid']
    assert read(WORK/'analysis.json')['repeatability']['exactFloat32TileProbabilities']
    assert read(WORK/'analysis.json')['repeatability']['exactSegmentationPng']
    assert read(WORK/'analysis.json')['repeatability']['exactCWallsRoomsOpenings']
    assert '187 passed' in log('python-regression-v4.log')
    assert '101 passed' in log('python-compatibility.log')
    assert '613 passed' in log('frontend-tests.log') and '22 passed' in log('backend-tests.log')
    assert 'error' not in log('frontend-typecheck.log').lower() and 'error' not in log('frontend-lint.log').lower()
    assert read(WORK/'desktop-native/report.json')['passed'] and read(WORK/'desktop-verification.json')['passed']
    assert read(WORK/'desktop-verification.json')['experimentalCodeOrWeightsPackaged'] is False
    assert read(WORK/'evaluation-report-v1/viewer-test.json')['passed']
    front=read(WORK/'frontend-geometry.json');assert front['passed'] and front['numericContractChecksPassed']==6
    assert front['summary']['C']['strictPassed']==76
    perf=read(WORK/'performance-v1/results.json');prod=read(WORK/'production-performance-v1/results.json')
    assert perf['completed'] and prod['completed'] and len(perf['rows'])==len(prod['rows'])==3
    assert {r['sourceId'] for r in perf['rows']}=={r['sourceId'] for r in prod['rows']}
    assert all(not r['timedOut'] for r in perf['rows'])
    assert not list((ROOT/'ai/experiments/stage6a').rglob('*.pt'))
    assert not [p for p in WORK.rglob('*.pt') if not any(part.startswith('pytest-') for part in p.relative_to(WORK).parts)]
    for folder in (ROOT/'ai/ghai/realworld',ROOT/'ai/tools',ROOT/'ai/tests',ROOT/'tools'):
        for p in folder.glob('*stage6a*.py'):compile(p.read_text(encoding='utf-8'),str(p),'exec')
    report=ROOT/'docs/AI_STAGE6A_STRUCTURAL_RECONSTRUCTION_REPORT.md'
    for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf-8')):
        if target.startswith('http') or target=='benchmarks/stage6a-v1/verification.json':continue
        assert (report.parent/target).exists(),target
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');files=[]
    for name in sorted(set(names)):
        p=ROOT/name
        if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if p.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi') or p==final:continue
        files.append((p,name))
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('post-stage6a-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    archive.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p,name in files:z.write(p,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    source_paths=[p for base in (ROOT/'ai/ghai/realworld',ROOT/'ai/tools',ROOT/'ai/tests',ROOT/'tools') for p in base.glob('*stage6a*') if p.is_file()]
    source_paths+=list((ROOT/'ai/experiments/stage6a').glob('*.json'))
    source_paths.append(ROOT/'tools/stage5f_memory_monitor.py')
    source_hashes={p.relative_to(ROOT).as_posix():sha(p) for p in source_paths}
    artifacts={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*') if p.is_file()
        and p.suffix.lower() in ('.json','.jsonl','.html','.png','.npz','.log') and p.name not in ('finish.log','completion.json')
        and not any(x.startswith(('native-data-','pytest-')) for x in p.relative_to(WORK).parts)}
    external={p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'.verification').glob('stage6a*.log')}
    protected()
    seal={'schema':'ghx.stage6a-verification/1','completed':True,'completedUtc':datetime.now(timezone.utc).isoformat(),
        'trainingRuns':0,'neuralNetworkTrainingRuns':0,'legacyClassicalTestFixtureFits':1,
        'trainingRunDefinition':'Zero research/neural experiments. One synthetic classical-classifier unit fixture ran in the optional compatibility tests; disclosed in report section9. No runtime/candidate use.',
        'productionChanged':False,'productionPreprocessingChanged':False,'modelPromoted':False,'deploymentRecommended':False,
        'commercialResearchDataPackaged':False,'productionSha256':read(ROOT/'ai/runs/active-model.json')['sha256'],
        'protectedInputFilesUnchanged':len(initial['protected']),'stage5gSealedEvidenceUnchanged':True,
        'reportSha256':sha(report),'summarySha256':sha(ROOT/'docs/benchmarks/stage6a-v1/results-summary.json'),
        'sourceHashes':source_hashes,'evidenceHashes':artifacts,'externalEvidenceHashes':external,'frozenConfigurationSha256':sha(WORK/'frozen.json'),
        'tests':{'pythonStageRegression':187,'pythonLegacyCompatibility':101,'pythonTotal':288,'stage6aPythonCases':32,'frontend':613,'backend':22,'typecheck':True,'lint':True,
            'nativeInstalledUi':True,'offlineInspector':True,'frontendGeometryOutputs':304,'jsNumericContracts':6,'strictCValid':76,
            'desktopPayloadsUnchanged':4,'executableHashesUnchanged':3},
        'validationCoverageRequests':24,'heldOutCoverageRequests':76,'heldOutTimeouts':0,'freshValidationRepeatabilityRequests':1,
        'freshExperimentalBrowserRequests':3,'freshInstalledProductionBrowserRequests':3,
        'experimentalBrowserTimeouts':sum(r['timedOut'] for r in perf['rows']),'productionBrowserTimeouts':sum(r['timedOut'] for r in prod['rows']),
        'newDatasetsDownloaded':0,'detectorInferenceCalls':0,
        'preStageCheckpoint':{k:initial[k] for k in ('archive','archiveSha256','sourceFiles')},
        'postStageCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(files)},
        'recommendation':'Keep production unchanged. Validate full coverage, wall junction/thickness evidence and shared geometry contract before opening-association/UI integration. Stop for review.'}
    dump(final,seal);dump(WORK/'completion.json',seal)
    print('Stage6A sealed: evaluation complete, zero neural training/deployment, legacy classical test fixture disclosed, production and prior evidence intact',flush=True)
