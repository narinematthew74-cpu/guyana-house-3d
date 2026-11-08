"""Read-only verification of Stage 6C's protected production and research assets."""
from pathlib import Path
import sys,json,hashlib,re
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from runtime_identity import verify
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def verify_assets():
    initial=read(ROOT/'.verification/stage6c/initial-state.json')
    for name,digest in initial['protected'].items():assert sha(ROOT/name)==digest,name
    assert sha(initial['archive'])==initial['archiveSha256']
    assert sha(ROOT/'docs/benchmarks/stage6b-v1/verification.json')==initial['previousSealSha256']
    manifest=read(ROOT/'ai/experiments/stage6c/assets.json')
    for name,digest in manifest['requiredFiles'].items():assert sha(ROOT/name)==digest,name
    prior=read(ROOT/'docs/benchmarks/stage6b-v1/verification.json')
    for name,digest in prior['evidenceHashes'].items():assert sha(ROOT/'.verification/stage6b'/name)==digest,name
    installed=Path(read(ROOT/'.verification/stage5b/installed-location.json')['directory'])
    paths={'canonical':ROOT/'frontend/src-tauri/runtime','buildTree':ROOT/'frontend/src-tauri/target/release/runtime',
           'portable':ROOT/'.verification/stage5b/p3/GuyanaHouse 3D/runtime','installed':installed/'runtime'}
    identities={k:verify(p) for k,p in paths.items()}
    for k,result in identities.items():
        old=initial['desktopIdentity']['runtimeIdentities'][k]
        for field,value in result.items():assert value==old[field],(k,field)
    binaries={'buildTree':ROOT/'frontend/src-tauri/target/release/guyana-house-3d.exe',
              'portable':paths['portable'].parent/'guyana-house-3d.exe','installed':installed/'guyana-house-3d.exe'}
    hashes={k:sha(p) for k,p in binaries.items()}
    assert hashes==initial['desktopIdentity']['executableSha256']
    # Packaging source guards, without building any distributable.
    preparation=(ROOT/'tools/prepare-desktop.mjs').read_text(encoding='utf8')
    assert re.search(r"\bNEXT_PUBLIC_GHAI_RESEARCH_COMPARISON\s*:\s*'0'",preparation)
    assert re.search(r"\bGHAI_RESEARCH_COMPARISON\s*:\s*'0'",preparation)
    assert '"realworld"' in (ROOT/'tools/package_desktop_runtime.py').read_text(encoding='utf8')
    return {'passed':True,'protectedFiles':len(initial['protected']),'previousEvidenceFiles':len(prior['evidenceHashes']),
            'runtimeIdentities':identities,'executableSha256':hashes,'releaseFlagsDisabled':True,
            'productionChanged':False,'researchAssetsPackaged':False}
if __name__=='__main__':print(json.dumps(verify_assets(),indent=2))
