"""Verify Stage5F evidence and save a source checkpoint before diagnostic work."""
from pathlib import Path
from datetime import datetime,timezone
import subprocess,sys,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import ROOT,WORK,PREVIOUS,read,dump,sha
if __name__=='__main__':
    WORK.mkdir(parents=True,exist_ok=False);print('Verifying immutable Stage5F inputs',flush=True)
    seal=read(ROOT/'docs/benchmarks/stage5f-v1/verification.json');assert seal['completed'] and seal['trainingRuns']==0
    inputs=read(PREVIOUS/'initial-state.json')['protected'].copy();inputs.update(seal['sourceHashes'])
    for name,digest in seal['evidenceJsonHashes'].items():assert sha(PREVIOUS/name)==digest,name
    for name,digest in seal['evidenceOtherFileHashes'].items():assert sha(PREVIOUS/name)==digest,name
    for name,digest in inputs.items():assert sha(ROOT/name)==digest,name
    assert sha(ROOT/'docs/AI_STAGE5F_CALIBRATION_REPORT.md')==seal['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage5f-v1/results-summary.json')==seal['summarySha256']
    for path in [ROOT/'docs/AI_STAGE5F_CALIBRATION_REPORT.md',ROOT/'docs/benchmarks/stage5f-v1/results-summary.json',ROOT/'docs/benchmarks/stage5f-v1/verification.json']:
        inputs[path.relative_to(ROOT).as_posix()]=sha(path)
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('pre-stage5g-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');count=0
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name in sorted(set(names)):
            p=ROOT/name
            if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/')) or p.suffix.lower() in ('.pt','.pth','.exe','.pyd','.zip','.msi'):continue
            z.write(p,name);count+=1
    dump(WORK/'initial-state.json',{'protected':inputs,'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':count,
        'createdUtc':datetime.now(timezone.utc).isoformat(),'previousSealSha256':sha(ROOT/'docs/benchmarks/stage5f-v1/verification.json'),
        'authorization':'Stage5G diagnostic oracle inputs, validated rules and research-only interaction/performance experiments; zero training/deployment'})
    print('Stage5G immutable evidence and source checkpoint verified',flush=True)
