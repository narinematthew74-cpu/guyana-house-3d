"""Content identity for generated desktop payloads, independent of model selection.

This detects stale code/resources; it is not a code-signing or tamper-security boundary.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def inventory(runtime):
    runtime=Path(runtime).resolve();paths=[]
    for folder in ('ai','backend','contract','frontend'):
        # Prune excluded dependency/cache trees before walking them. Enumerating
        # thousands of unused files on Windows can delay build verification and
        # compete with first-run DLL scanning; the identity's file set is unchanged.
        for parent,directories,files in os.walk(runtime/folder,followlinks=False):
            directories[:]=sorted(d for d in directories if d not in ('__pycache__','node_modules'))
            if Path(parent).relative_to(runtime).as_posix()=='frontend/.next/server':
                # Next creates this runtime-only favicon/route-response cache on
                # first launch. Keep compiled app/routes in the immutable set.
                directories[:]=[d for d in directories if d!='route-cache']
            paths.extend(p for name in files if name not in ('__pycache__','node_modules')
                         and (p:=Path(parent)/name).suffix!='.pyc' and p.is_file())
    for name in ('manifest.json','node/node.exe','python/python.exe'):
        p=runtime/name
        if p.is_file():paths.append(p)
    site=runtime/'python/Lib/site-packages'
    paths.extend(site.glob('cv2/*.pyd'));paths.extend(site.glob('torch/_C*.pyd'))
    return {p.relative_to(runtime).as_posix():sha(p) for p in sorted(set(paths))}


def assert_source_match(runtime,source_root):
    runtime,source_root=Path(runtime).resolve(),Path(source_root).resolve()
    excluded={'__pycache__','architecture','pilots','preparation','realworld'}
    checked=0
    for prefix in ('ai/ghai','ai/schemas','ai/taxonomy','backend/app','contract'):
        source=source_root/prefix;target=runtime/prefix
        expected={p.relative_to(source).as_posix():sha(p) for p in source.rglob('*')
                  if p.is_file() and not (set(p.relative_to(source).parts)&excluded) and p.suffix!='.pyc'}
        actual={p.relative_to(target).as_posix():sha(p) for p in target.rglob('*')
                if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
        if expected!=actual:raise ValueError(f'Packaged source differs from current source: {prefix}')
        checked+=len(expected)
    return {'currentSourceMatches':True,'sourceFilesCompared':checked}


def write(runtime):
    runtime=Path(runtime).resolve();manifest=json.loads((runtime/'manifest.json').read_text())
    build=(runtime/'frontend/.next/BUILD_ID').read_text().strip()
    required=('frontend/server.js','ai/ghai/nn/infer.py','ai/ghai/to_house.py')
    if not build or not all((runtime/p).is_file() for p in required):
        raise ValueError('Incomplete desktop runtime')
    if any((runtime/'ai/ghai'/p).exists() for p in ('architecture','pilots','preparation','realworld')):
        raise ValueError('Research experiment modules must not enter the production payload')
    data={'schema':'gh3d.desktop-identity/1','frontendBuild':build,'model':manifest['model'],
          'reviewContract':'ghai-review/1','files':inventory(runtime)}
    (runtime/'build-identity.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    return verify(runtime)


def verify(runtime):
    runtime=Path(runtime).resolve();identity=runtime/'build-identity.json'
    data=json.loads(identity.read_text(encoding='utf-8'))
    if data.get('schema')!='gh3d.desktop-identity/1' or not data.get('files'):
        raise ValueError('Missing runtime identity; rebuild desktop resources')
    for name,expected in data['files'].items():
        path=(runtime/name).resolve()
        if not path.is_relative_to(runtime) or not path.is_file() or sha(path)!=expected:
            raise ValueError(f'Stale or changed desktop payload: {name}')
    if inventory(runtime)!=data['files']:
        raise ValueError('Desktop payload file set differs from its build identity')
    manifest=json.loads((runtime/'manifest.json').read_text())
    pin=json.loads((runtime/'ai/runs/active-model.json').read_text())
    if (data['frontendBuild']!=(runtime/'frontend/.next/BUILD_ID').read_text().strip()
        or data['model']!=manifest['model'] or data['model']['runId']!=pin['runId']
        or data['model']['sha256']!=pin['sha256']
        or sha(runtime/'ai/runs'/pin['runId']/'model.pt')!=pin['sha256']):
        raise ValueError('Frontend/model identity mismatch')
    return {'passed':True,'frontendBuild':data['frontendBuild'],'model':data['model'],
            'filesVerified':len(data['files']),'identitySha256':sha(identity)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['write','verify']);p.add_argument('runtime',type=Path)
    a=p.parse_args();print(json.dumps(write(a.runtime) if a.command=='write' else verify(a.runtime),indent=2))
