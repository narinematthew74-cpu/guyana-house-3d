"""Read-only attestation of existing production payloads after research training."""
from pathlib import Path
import json
from runtime_identity import verify,assert_source_match,sha

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'.verification/stage5c'


def main():
    selected=json.loads((ROOT/'ai/runs/active-model.json').read_text())
    initial=json.loads((WORK/'initial-state.json').read_text());assert selected==initial['selected']
    installed=json.loads((ROOT/'.verification/stage5b/installed-location.json').read_text(encoding='utf-8-sig'))
    paths={'canonical':ROOT/'frontend/src-tauri/runtime','buildTree':ROOT/'frontend/src-tauri/target/release/runtime',
           'portable':ROOT/'.verification/stage5b/p3/GuyanaHouse 3D/runtime','installed':Path(installed['directory'])/'runtime'}
    rows={}
    for name,path in paths.items():
        rows[name]={**verify(path),**assert_source_match(path,ROOT)}
        assert rows[name]['model']['sha256']==selected['sha256']
        assert not (path/'ai/ghai/realworld').exists()
        assert all(p.parent.name==selected['runId'] for p in (path/'ai/runs').rglob('*.pt'))
    assert len({r['identitySha256'] for r in rows.values()})==1
    executables={name:sha(path.parent/'guyana-house-3d.exe') for name,path in paths.items() if name!='canonical'}
    assert len(set(executables.values()))==1
    result={'passed':True,'selectedModelUnchanged':True,'runtimeIdentities':rows,'executableSha256':executables,
            'experimentalWeightsOrCodePackaged':False,'sourceFilesComparedPerPayload':84}
    (WORK/'desktop-identities.json').write_text(json.dumps(result,indent=2))
    print('Existing build, portable and installed payloads retain the original production model; research code/weights absent')


if __name__=='__main__':main()
