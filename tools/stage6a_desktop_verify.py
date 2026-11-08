"""Verify the four existing desktop payloads without changing or packaging them."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage6a import ROOT,WORK,PREVIOUS,read,dump,sha,protected
from runtime_identity import verify,assert_source_match

if __name__=='__main__':
    protected();installed=Path(read(ROOT/'.verification/stage5b/installed-location.json')['directory'])
    paths={'canonical':ROOT/'frontend/src-tauri/runtime','buildTree':ROOT/'frontend/src-tauri/target/release/runtime',
        'portable':ROOT/'.verification/stage5b/p3/GuyanaHouse 3D/runtime','installed':installed/'runtime'}
    identities={k:{**verify(p),**assert_source_match(p,ROOT)} for k,p in paths.items()}
    old=read(PREVIOUS/'desktop-verification.json');assert identities==old['runtimeIdentities']
    binaries={'buildTree':ROOT/'frontend/src-tauri/target/release/guyana-house-3d.exe','portable':paths['portable'].parent/'guyana-house-3d.exe','installed':installed/'guyana-house-3d.exe'}
    hashes={k:sha(p) for k,p in binaries.items()};assert hashes==old['executableSha256']
    dump(WORK/'desktop-verification.json',{'passed':True,'runtimeIdentities':identities,'executableSha256':hashes,
        'experimentalCodeOrWeightsPackaged':False,'productionChanged':False,
        'note':'Native UI results and performance are separate artifacts. Existing user projects/backups are not opened by research tools.'})
    print('Four desktop payloads and three executables exactly preserved')
