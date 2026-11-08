"""Isolated Stage6B workspace; sealed prior evidence and serving files are read-only."""
from pathlib import Path
from .stage5d import ROOT,read,dump,sha
WORK=ROOT/'.verification/stage6b'
PREVIOUS=ROOT/'.verification/stage6a'
PREPARED=ROOT/'.verification/stage5g/prepared-v3'

def fresh(path):
    path=Path(path).resolve()
    if path==WORK.resolve() or not path.is_relative_to(WORK.resolve()):raise ValueError('Stage6B outputs only')
    path.mkdir(parents=True,exist_ok=False);return path

def protected():
    for name,digest in read(WORK/'initial-state.json')['protected'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Protected input changed: '+name)
