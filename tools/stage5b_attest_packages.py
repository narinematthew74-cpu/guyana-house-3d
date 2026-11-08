"""Verify the built, portable and actual installed production payloads."""
from pathlib import Path
import json

from runtime_identity import verify,assert_source_match,sha

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'.verification/stage5b'


def main():
    installed=json.loads((WORK/'installed-location.json').read_text(encoding='utf-8-sig'))
    paths={'canonical':ROOT/'frontend/src-tauri/runtime',
           'release':ROOT/'frontend/src-tauri/target/release/runtime',
           'portable':WORK/'p3/GuyanaHouse 3D/runtime',
           'installed':Path(installed['directory'])/'runtime'}
    rows={}
    for key,path in paths.items():
        rows[key]={**verify(path),**assert_source_match(path,ROOT)}
        print('ATTESTED',key,rows[key]['filesVerified'],flush=True)
    assert len({r['identitySha256'] for r in rows.values()})==1
    executables={k:sha(p.parent/'guyana-house-3d.exe') for k,p in paths.items() if k!='canonical'}
    assert len(set(executables.values()))==1
    result={'passed':True,'runtimeIdentities':rows,'executableSha256':executables,'modelUnchanged':True,
            'runtimeCacheNote':'Next route-response cache and Python bytecode are mutable generated caches; compiled routes and production sources remain checked.'}
    (WORK/'packaged-identities-final.json').write_text(json.dumps(result,indent=2))
    print('All four payloads and three executable hashes match',flush=True)


if __name__=='__main__':main()
