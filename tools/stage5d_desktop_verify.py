"""Read-only equality check of all existing desktop payloads; never rebuild/deploy."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5d import ROOT,WORK,read,dump,sha,protected
from runtime_identity import verify,assert_source_match


if __name__=='__main__':
    protected()
    installed=Path(read(ROOT/'.verification/stage5b/installed-location.json')['directory'])
    paths={'canonical':ROOT/'frontend/src-tauri/runtime',
           'buildTree':ROOT/'frontend/src-tauri/target/release/runtime',
           'portable':ROOT/'.verification/stage5b/p3/GuyanaHouse 3D/runtime',
           'installed':installed/'runtime'}
    identities={name:{**verify(path),**assert_source_match(path,ROOT)} for name,path in paths.items()}
    prior=read(ROOT/'.verification/stage5c/desktop-identities.json')
    assert identities==prior['runtimeIdentities']
    executables={'buildTree':ROOT/'frontend/src-tauri/target/release/guyana-house-3d.exe',
                 'portable':paths['portable'].parent/'guyana-house-3d.exe',
                 'installed':installed/'guyana-house-3d.exe'}
    hashes={k:sha(p) for k,p in executables.items()}
    assert hashes==prior['executableSha256']
    dump(WORK/'desktop-verification.json',{'passed':True,'runtimeIdentities':identities,'executableSha256':hashes,
        'researchCodePackaged':False,'productionChanged':False,'nativeUiRerun':False,
        'note':'Exact existing tested payload/source identities reverified; no package or serving changes in Stage5D.'})
    print('Four desktop payloads and three executables unchanged; current production sources match')
