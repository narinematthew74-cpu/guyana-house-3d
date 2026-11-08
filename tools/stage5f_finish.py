"""Seal completed Stage5F evidence without learning, model selection or deployment."""
from pathlib import Path
from datetime import datetime,timezone
import json,re,sys,subprocess,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha,protected


def log(name):
    data=(WORK/name).read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig')


if __name__=='__main__':
    final=ROOT/'docs/benchmarks/stage5f-v1/verification.json'
    if final.exists():raise FileExistsError('Final Stage5F evidence is already sealed')
    protected();initial=read(WORK/'initial-state.json');frozen=read(WORK/'frozen-calibration.json');seal=read(WORK/'calibration-seal.json')
    assert sha(initial['archive'])==initial['archiveSha256']
    assert sha(WORK/'frozen-calibration.json')==seal['sha256']
    assert sha(ROOT/'ai/experiments/stage5f/protocol-v1.json')==frozen['protocolSha256']
    for name,digest in frozen['calibrationCodeHashes'].items():assert sha(ROOT/name)==digest,name
    previous_seal=read(ROOT/'docs/benchmarks/stage5e-v1/verification.json')
    assert sha(ROOT/'docs/benchmarks/stage5e-v1/verification.json')==initial['previousSealSha256']
    for name,digest in previous_seal['evidenceJsonHashes'].items():assert sha(PREVIOUS/name)==digest,name
    candidate=read(PREVIOUS/'candidate.json');directory=Path(candidate['directory'])
    for name,digest in previous_seal['checkpointHashes'].items():assert sha(directory/name)==digest
    assert not list((ROOT/'ai/experiments/stage5f').rglob('*.pt'))
    assert read(WORK/'reproduction.json')['passed'] and read(WORK/'reproduction.json')['scoredRetainedDetectorCases']==76
    assert read(WORK/'data-verification.json')['passed'] and read(WORK/'desktop-verification.json')['passed']
    assert '134 passed' in log('python-regression.log') and '613 passed' in log('frontend-tests-serial.log')
    assert '20 passed' in log('ordinary-backend-contracts.log')
    assert '7 passed' in log('frontend-storage-retry.log') and '22 passed' in log('backend-tests.log')
    assert read(WORK/'desktop-native/report.json')['passed'] and read(WORK/'evaluation-v1/viewer-test.json')['passed']
    assert read(WORK/'visual-review.json')['completed'] and read(WORK/'analysis.json')['roomsUnchangedExactly']
    evaluation=read(WORK/'evaluation-v1/results.json');assert len(evaluation['rows'])==76 and not evaluation['parametersChangedAfterTest']
    perf=read(WORK/'performance-v2/results.json');assert perf['completed'] and perf['requests']==12 and perf['trainingRuns']==0
    assert read(WORK/'performance-v2/installed-memory.json')['completed']
    for row in evaluation['rows']:
        assert all(row['quality'][m]['quality']['valid'] for m in 'ABCD')
        for m in 'BCD':
            assert all(row['houses'][m][k]==row['houses']['A'][k] for k in row['houses']['A'] if k!='openings')
    report=ROOT/'docs/AI_STAGE5F_CALIBRATION_REPORT.md'
    for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf-8')):
        if target.startswith('http') or target=='benchmarks/stage5f-v1/verification.json':continue
        assert (report.parent/target).exists(),target
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');files=[]
    for name in sorted(set(names)):
        path=(ROOT/name).resolve()
        if not name or not path.is_file() or not path.is_relative_to(ROOT):continue
        if name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if path.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi') or path==final:continue
        files.append((path,name))
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('post-stage5f-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for path,name in files:z.write(path,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    research_files=[p for base in (ROOT/'ai/ghai/realworld',ROOT/'ai/tools',ROOT/'ai/tests',ROOT/'tools') for p in base.glob('*stage5f*') if p.is_file()]
    research_files+=list((ROOT/'ai/experiments/stage5f').glob('*'))
    science={p.relative_to(ROOT).as_posix():sha(p) for p in research_files if p.is_file()}
    evidence={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*.json')
        if not any(part.startswith(('pytest','native-data')) for part in p.relative_to(WORK).parts)}
    other_evidence={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*') if p.is_file()
        and p.suffix.lower() in ('.log','.gz','.npz','.png','.html')
        and p.name!='finish.log'
        and not any(part.startswith(('pytest','native-data')) for part in p.relative_to(WORK).parts)}
    protected()
    result={'schema':'ghx.stage5f-verification/1','completed':True,'completedUtc':datetime.now(timezone.utc).isoformat(),
        'trainingRuns':0,'productionChanged':False,'productionModelChanged':False,'productionPreprocessingChanged':False,
        'modelPromoted':False,'detectorDeployed':False,'deploymentRecommended':False,'commercialDeploymentAllowed':False,
        'candidateSha256':candidate['modelSha256'],'productionSha256':read(ROOT/'ai/runs/active-model.json')['sha256'],
        'protectedInputFilesUnchanged':len(initial['protected']),'stage5ESealAndEvidenceUnchanged':True,
        'calibrationConfigurationSha256':seal['sha256'],'frozenCodeHashes':frozen['calibrationCodeHashes'],
        'tests':{'pythonRegressionPassed':134,'stage5fContractsIncluded':20,'frontendPassed':613,'backendPassed':22,
            'ordinaryBackendStage5fContractsPassed':20,
            'initialFrontendStorageTimeout':True,'storageRetryOriginalTimeoutPassed':7,'frontendSerialRerunPassed':613,
            'nativeInstalledUiPassed':True,'isolatedNativeData':read(WORK/'desktop-native/report.json')['data'],
            'offlineInspectorPassed':True,'desktopPayloadsUnchanged':4,'executableHashesUnchanged':3},
        'controlledRequests':12,'controlledTimeouts':sum(r['timedOut'] for r in perf['rows']),
        'reportSha256':sha(report),'summarySha256':sha(ROOT/'docs/benchmarks/stage5f-v1/results-summary.json'),
        'sourceHashes':science,'evidenceJsonHashes':evidence,'evidenceOtherFileHashes':other_evidence,
        'preStageCheckpoint':{k:initial[k] for k in ('archive','archiveSha256','sourceFiles')},
        'postStageCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(files),
            'note':'Private source checkpoint including preexisting work; excludes raw datasets, models/binaries, temporary projects and this self-referencing final manifest'},
        'recommendation':'Do not deploy: proposal recall collapses, final-house false positives persist and rights remain research-only. Stop for user review.'}
    dump(final,result);dump(WORK/'completion.json',result)
    print('Stage5F sealed: zero training, frozen calibration, 76-case ablation and Windows checks; production unchanged')
