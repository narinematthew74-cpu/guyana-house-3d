"""Create a hash lock from a reviewed local Windows wheelhouse and optionally verify a fresh venv."""
import argparse
from email.parser import BytesParser
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def archive(wheelhouse,lock,fresh=None):
    expected={d.metadata['Name'].lower().replace('_','-'):d.version for d in metadata.distributions()}
    found={};inventory={};hashes={}
    for wheel in sorted(wheelhouse.glob('*.whl')):
        with zipfile.ZipFile(wheel) as z:
            names=[n for n in z.namelist() if n.endswith('.dist-info/METADATA') and n.count('/')==1]
            if len(names)!=1:raise ValueError(f'Invalid wheel metadata: {wheel}')
            m=BytesParser().parsebytes(z.read(names[0]))
        name=m['Name'].lower().replace('_','-');version=m['Version']
        if name in found or expected.get(name)!=version:raise ValueError(f'Unexpected or duplicate wheel: {wheel}')
        sha=hashlib.sha256(wheel.read_bytes()).hexdigest();found[name]=version;inventory[wheel.name]=sha;hashes[name]=sha
    if found!=expected:raise ValueError(f'Incomplete wheelhouse; missing: {set(expected)-set(found)}')
    lock.parent.mkdir(parents=True,exist_ok=True)
    lines=['# Windows CPython 3.12.10 CPU environment, verified local wheel hashes.','# Install with --no-index --find-links <wheelhouse> --require-hashes.']
    for name in sorted(found):
        lines.append(f'{name}=={found[name]} --hash=sha256:{hashes[name]}')
    lock.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    (wheelhouse/'sha256.json').write_text(json.dumps(inventory,indent=2),encoding='utf-8')
    print(f'Archived {len(found)} exact wheel hashes',flush=True)
    if fresh:
        if fresh.exists():raise ValueError('Fresh verification venv must not already exist')
        subprocess.run([sys.executable,'-m','venv',str(fresh)],check=True)
        python=fresh/'Scripts/python.exe'
        subprocess.run([str(python),'-m','pip','install','--disable-pip-version-check','--no-index','--find-links',str(wheelhouse),'--require-hashes','-r',str(lock)],check=True)
        subprocess.run([str(python),'-m','pip','check'],check=True)
        subprocess.run([str(python),str(ROOT/'tools/ai-environment-doctor.py'),'--infer','--output',str(ROOT/'.verification/stage4a/environment-clean.json')],check=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--wheelhouse',type=Path,required=True);p.add_argument('--lock',type=Path,required=True);p.add_argument('--fresh',type=Path)
    a=p.parse_args();archive(a.wheelhouse.resolve(),a.lock.resolve(),a.fresh.resolve() if a.fresh else None)
