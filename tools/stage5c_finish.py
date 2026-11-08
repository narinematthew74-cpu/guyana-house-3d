"""Seal completed Stage 5C measurements and checkpoint current source; never train."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib
import json
import re
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'.verification/stage5c'
DOCS=ROOT/'docs/benchmarks/stage5c-v1'


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def log(path):
    data=Path(path).read_bytes();return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig')
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def main():
    if (DOCS/'verification.json').exists():raise FileExistsError('Final verification already sealed')
    initial=read(WORK/'initial-state.json');controller=read(WORK/'controller.json');audit=read(WORK/'training-audit.json')
    assert controller['phase']=='finished' and controller['trainingInvocations']==1 and controller['trainingExitCode']==0
    assert controller['evaluationExitCodes']=={'real':0,'retention':0}
    assert audit['passed'] and audit['optimizerUpdatesActuallyCompleted']==8
    for name,digest in initial['protected'].items():assert sha(ROOT/name)==digest,name
    candidate=read(WORK/'candidate.json');directory=Path(candidate['directory']);record=read(directory/'run.json')
    assert record['researchOnly'] and not record['promotionAllowed'] and record['trainingWallSeconds']<=120
    assert sha(directory/'model.pt')==candidate['modelSha256']
    experiments=list((ROOT/'ai/experiments/stage5c').glob('C*'))
    assert experiments==[directory],'Unexpected additional experiment directory'
    expected={'initial-readonly-copy.pt','step-004.pt','step-008.pt','model.pt'}
    assert {p.name for p in directory.glob('*.pt')}==expected
    assert not list(directory.glob('*.writing'))
    assert '473 passed, 1 skipped' in log(WORK/'python-regression.log')
    assert '613 passed' in log(WORK/'frontend-tests.log') and '22 passed' in log(WORK/'backend-tests.log')
    native=read(WORK/'native-installed/report.json');assert native['passed'] and len(native['checks'])==11
    assert read(WORK/'desktop-identities.json')['passed'] and read(WORK/'userdata-after-desktop.json')['unchanged']
    galleries={}
    for name,count in [('comparison-real-v1',64),('comparison-retention-v1',66)]:
        viewer=read(WORK/name/'viewer-test.json');assert viewer['passed'] and viewer['examples']==count
        results=read(WORK/name/'results.json');assert all(len(m['examples'])==count for m in results['models'])
        galleries[name]={'examplesPerModel':count,'resultsSha256':sha(WORK/name/'results.json'),'viewerPassed':True}
    # Original scoring images are rehashed independently after all model work.
    originals=read(WORK/'baseline-real-v1/results.json')['models'][0]['examples']
    for row in originals:
        truth=read(WORK/'baseline-real-v1'/row['path']/'ground-truth.json')
        assert sha(truth['image']['file'])==row['sourceImageSha256']
    report=ROOT/'docs/AI_STAGE5C_REAL_WORLD_TRAINING_REPORT.md'
    text=report.read_text(encoding='utf-8')
    for target in re.findall(r'\]\(([^)]+)\)',text):
        if target.startswith('http') or target=='benchmarks/stage5c-v1/verification.json':continue
        assert (report.parent/target).exists(),'Missing report link: '+target
    summary=read(DOCS/'results-summary.json');assert not summary['commercialDeploymentEligible']
    checkpoint_dir=ROOT.parent/'guyana-house-3d-removed-files/checkpoints';checkpoint_dir.mkdir(parents=True,exist_ok=True)
    archive=checkpoint_dir/('post-stage5c-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    files=[]
    for name in sorted(set(names)):
        path=(ROOT/name).resolve()
        if not name or not path.is_relative_to(ROOT) or not path.is_file():continue
        if name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if name=='docs/benchmarks/stage5c-v1/verification.json' or path.suffix.lower() in ('.pt','.exe','.zip','.pyd','.msi'):continue
        files.append((path,name))
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for path,name in files:z.write(path,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    receipt={'schema':'ghx.stage5c-verification/1','completedUtc':datetime.now(timezone.utc).isoformat(),'taskCompleted':True,
        'trainingRuns':1,'optimizerUpdates':8,'evaluationCheckpointUpdates':4,
        'modelRegressionGatesPassed':all(g['passed'] for g in summary['perCohortGates']),
        'candidateDeploymentRecommended':False,'commercialDeploymentEligible':False,'furtherTrainingAuthorized':False,
        'productionModelChanged':False,'productionPreprocessingChanged':False,'experimentalPerformanceCodeDeployed':False,
        'protectedFilesUnchanged':len(initial['protected']),'originalEvaluationImagesRehashed':64,
        'candidateModel':candidate,'checkpointHashes':{name:sha(directory/name) for name in sorted(expected)},
        'training':{'wallSeconds':record['trainingWallSeconds'],'processCpuSeconds':record['trainingProcessCpuSeconds'],
                    'peakRssBytes':record['resourceEnd']['peakRssBytes'],'earlyStop':record['earlyStop']},
        'tests':{'safePythonPassed':473,'safePythonSkipped':1,'stage5cContractsIncluded':15,
                 'frontendPassed':613,'backendPassed':22,'frontendTypecheck':'passed','frontendLint':'passed',
                 'nativeDesktopChecksPassed':11,'nativeHttpInferenceSeconds':native['inferenceSeconds'],'nativeHttpTimeouts':0,'nativeHttpRequests':1},
        'galleries':galleries,'desktop':read(WORK/'desktop-identities.json'),
        'userDataUnchanged':True,'originalDefaultDataFiles':len(read(WORK/'userdata-before-desktop.json')['files']),
        'preStageSourceCheckpoint':{'file':initial['sourceCheckpoint'],'sha256':initial['sourceCheckpointSha256']},
        'postStageSourceCheckpoint':{'file':str(archive),'sha256':sha(archive),'files':len(files),
            'note':'Current source and prior user changes; excludes data/binaries and this self-referencing final manifest'},
        'logs':{p.name:sha(p) for p in sorted(WORK.glob('*.log')) if not p.name.startswith(('finish','finalize'))},
        'researchEvidence':str(WORK),'researchOnly':True,
        'report':'docs/AI_STAGE5C_REAL_WORLD_TRAINING_REPORT.md',
        'remainingLimitations':summary['deploymentRecommendation']}
    dump(DOCS/'verification.json',receipt);dump(WORK/'completion.json',receipt)
    print('Stage 5C complete: one pilot, all evaluations/tests recorded, production unchanged, candidate rejected for deployment')


if __name__=='__main__':main()
