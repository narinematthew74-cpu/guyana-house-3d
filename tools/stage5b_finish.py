"""Seal completed Stage 5B evidence and create a source checkpoint; never train."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib
import json
import shutil
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'.verification/stage5b'
DOCS=ROOT/'docs/benchmarks/stage5b-v1'


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def main():
    if (DOCS/'verification.json').exists():raise FileExistsError('Do not overwrite final verification')
    initial=read(WORK/'initial-state.json');integrity=read(WORK/'evidence-final-v2/integrity.json')
    identities=read(WORK/'packaged-identities-final.json');userdata=read(WORK/'userdata-after-install.json')
    assert integrity['passed'] and identities['passed'] and userdata['unchanged']
    assert all(sha(ROOT/p)==v for p,v in initial['protected'].items())
    native={k:read(WORK/k/'report.json') for k in ('native-debug','native-release','native-portable-retest','native-portable-fresh','native-installed')}
    assert all(r['passed'] and len(r['checks'])==11 for r in native.values())
    assert read(WORK/'real-evaluation-final/viewer-test.json')['passed']
    assert '117 passed' in (WORK/'contracts-final-v3.log').read_text(encoding='utf-16')
    DOCS.mkdir(parents=True,exist_ok=True)
    for name in ('dataset-summary.json','comparison.json','integrity.json'):
        shutil.copy2(WORK/'evidence-final-v2'/name,DOCS/name)
    shutil.copy2(WORK/'packaged-identities-final.json',DOCS/'desktop-identities.json')
    dump(DOCS/'native-tests.json',native)
    stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
    directory=ROOT.parent/'guyana-house-3d-removed-files/checkpoints';directory.mkdir(parents=True,exist_ok=True)
    checkpoint=directory/f'post-stage5b-{stamp}.zip'
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode('utf-8').split('\0')
    files=[]
    for name in sorted(set(names)):
        if not name:continue
        path=(ROOT/name).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():continue
        # Originals/artifacts never enter source checkpoints, even if local Git
        # ignores are changed. Exclude this manifest to avoid a self-hash cycle.
        if name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if name=='docs/benchmarks/stage5b-v1/verification.json':continue
        if path.suffix.lower() in ('.pt','.exe','.zip','.pyd','.msi'):continue
        files.append((path,name))
    with zipfile.ZipFile(checkpoint,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path,name in files:z.write(path,name)
    with zipfile.ZipFile(checkpoint) as z:assert z.testzip() is None
    source={'file':str(checkpoint),'sha256':sha(checkpoint),'files':len(files),
            'note':'Full current source tree including prior user edits; excludes data/binaries and final self-referencing verification manifest.'}
    # Keep the licensed research gallery in its existing separate directory.
    # It is not a commercial asset or part of the source checkpoint.
    evidence={'directory':str(WORK/'real-evaluation-final'),
              'resultsSha256':sha(WORK/'real-evaluation-final/results.json'),
              'noncommercialResearchOnly':True}
    previous_seal=DOCS/'verification-first-seal.json'
    if previous_seal.exists():
        # Earlier collection completed while the caller was checking progress.
        # Retain its already sealed archive without recompressing licensed data.
        evidence['archive']=read(previous_seal)['internalResearchEvidence']
    report={'schema':'ghx.stage5b-verification/1','completedUtc':datetime.now(timezone.utc).isoformat(),
        'passed':True,'neuralTrainingPerformed':False,'productionModelChanged':False,'productionPreprocessingChanged':False,
        'experimentalRecognitionComponentsDeployed':False,'integrity':integrity,'desktopIdentities':identities,
        'nativeTests':{k:{'passed':r['passed'],'checks':len(r['checks']),'inferenceSeconds':r.get('inferenceSeconds')} for k,r in native.items()},
        'tests':{'frontend':{'passed':613,'files':40},'frontendTypecheck':'passed','frontendLint':'passed',
            'backend':{'passed':22},'safePython':{'passed':456,'skipped':1},
            'finalFocusedPython':{'passed':117,'stage5bContracts':35,'overlapsSafeSelection':True},'offlineResearchViewer':'passed'},
        'logs':{p.name:sha(p) for p in sorted(WORK.glob('*.log')) if not p.name.startswith('finalize')},
        'userData':{'unchanged':True,'defaultDataFilesInitiallyPresent':len(userdata['files']),'testDataIsolated':True},
        'preStageCheckpoint':{'file':initial['checkpoint'],'sha256':initial['checkpointSha256']},
        'postStageSourceCheckpoint':source,
        'internalResearchEvidence':evidence,
        'portable':{'file':str(WORK/'GuyanaHouse-3D-stage5b-Windows-x64-portable.zip'),'sha256':sha(WORK/'GuyanaHouse-3D-stage5b-Windows-x64-portable.zip')},
        'installed':read(WORK/'installed-location.json'),
        'retainedFailures':['Initial debug Cargo cwd fixed','First NSIS attempt hit Windows executable lock; successful bundle/install retained',
            'Long-path ordinary extraction replaced with containment-checked extended-path extraction',
            'Initial portable inference exceeded existing 180s bound under load; direct probe, complete retest, fresh-path and installed workflows passed; exact latency cause remains unproven',
            'Next generated favicon cache initially rejected by identity; narrow cache exception and stale-code regression test added',
            'Global pytest temp cleanup access denied; isolated workspace-temp final run passed',
            'Evidence collector per-case key corrected; full source-integrity collection reran successfully'],
        'limitations':['23 malformed source conversions rejected','Partial/unavailable class annotations retained',
            'Cross-partition/source building-family independence needs review','No measured scale, native wall graph or independent footprint truth',
            'No permissioned Guyanese/Caribbean originals or regional accuracy claim','Research-only source rights prohibit commercial promotion under project policy',
            '180-second inference limit can still be reached under load','Unsigned installer and Tauri bundle-type warning; no updater plugin'],
        'trainingProposal':'ai/experiments/stage5b/research-pilot-proposal.json',
        'trainingReady':False,'explicitNewTrainingApprovalRequired':True}
    dump(DOCS/'verification.json',report)
    dump(WORK/'completion.json',{'passed':True,'report':'docs/AI_STAGE5B_DATASET_REPORT.md','verification':'docs/benchmarks/stage5b-v1/verification.json',
                                'sourceCheckpoint':source,'researchEvidence':report['internalResearchEvidence']})
    print('Stage 5B evidence sealed, checkpoints saved, no training or production-model changes',flush=True)


if __name__=='__main__':main()
