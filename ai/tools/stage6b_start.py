"""Verify prior stage and save a source checkpoint before research development."""
from pathlib import Path
from datetime import datetime,timezone
import sys,subprocess,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *

if __name__=='__main__':
    subprocess.run([sys.executable,str(ROOT/'tools/stage6a_verify.py')],check=True,cwd=ROOT)
    WORK.mkdir(exist_ok=False);seal=read(ROOT/'docs/benchmarks/stage6a-v1/verification.json')
    inputs=read(PREVIOUS/'initial-state.json')['protected'].copy();inputs.update(seal['sourceHashes'])
    for p in (ROOT/'docs/AI_STAGE6A_STRUCTURAL_RECONSTRUCTION_REPORT.md',ROOT/'docs/benchmarks/stage6a-v1/results-summary.json',ROOT/'docs/benchmarks/stage6a-v1/verification.json'):
        inputs[p.relative_to(ROOT).as_posix()]=sha(p)
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('pre-stage6b-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip');count=0
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name in sorted(set(names)):
            p=ROOT/name
            if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')) or p.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi'):continue
            z.write(p,name);count+=1
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    dump(WORK/'initial-state.json',{'protected':inputs,'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':count,
        'createdUtc':datetime.now(timezone.utc).isoformat(),'previousSealSha256':sha(ROOT/'docs/benchmarks/stage6a-v1/verification.json'),
        'scope':'Isolated continuity, probability merging, deterministic fallback diagnostics and evaluation; no fitting/training, production integration or deployment.'})
    protected();print('Stage6A evidence verified and Stage6B pre-change source checkpoint saved',flush=True)
