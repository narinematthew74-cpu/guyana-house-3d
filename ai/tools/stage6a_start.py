"""Verify Stage5G and checkpoint existing source before experimental changes."""
from pathlib import Path
from datetime import datetime,timezone
import sys,subprocess,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
if __name__=='__main__':
    WORK.mkdir(exist_ok=False);seal=read(ROOT/'docs/benchmarks/stage5g-v1/verification.json');assert seal['completed']
    inputs=read(PREVIOUS/'initial-state.json')['protected'].copy();inputs.update(seal['sourceHashes'])
    for name,digest in seal['evidenceHashes'].items():assert sha(PREVIOUS/name)==digest,name
    for path in [ROOT/'docs/AI_STAGE5G_ROOT_CAUSE_REPORT.md',ROOT/'docs/benchmarks/stage5g-v1/results-summary.json',ROOT/'docs/benchmarks/stage5g-v1/verification.json']:
        inputs[path.relative_to(ROOT).as_posix()]=sha(path)
    assert sha(ROOT/'docs/AI_STAGE5G_ROOT_CAUSE_REPORT.md')==seal['reportSha256']
    for name,digest in inputs.items():assert sha(ROOT/name)==digest,name
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('pre-stage6a-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');count=0
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name in sorted(set(names)):
            p=ROOT/name
            if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/')) or p.suffix.lower() in ('.pt','.pth','.exe','.pyd','.zip','.msi'):continue
            z.write(p,name);count+=1
    dump(WORK/'initial-state.json',{'protected':inputs,'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':count,
        'createdUtc':datetime.now(timezone.utc).isoformat(),'previousSealSha256':sha(ROOT/'docs/benchmarks/stage5g-v1/verification.json'),
        'authorization':'Stage6A isolated full-coverage inference with unchanged weights, deterministic wall/precision experiments and evaluation. Zero training, production integration or deployment.'})
    print('Stage6A previous evidence, production checksums and source checkpoint verified',flush=True)
