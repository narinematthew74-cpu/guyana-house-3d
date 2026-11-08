"""Isolated Stage5G diagnostic inputs and integrity; no model training entry point."""
from pathlib import Path
from .stage5d import ROOT,CONVERTED,read,dump,sha
WORK=ROOT/'.verification/stage5g'
PREVIOUS=ROOT/'.verification/stage5f'


def protected():
    for name,digest in read(WORK/'initial-state.json')['protected'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Protected input changed: '+name)


def fresh(path):
    path=Path(path).resolve()
    if path==WORK.resolve() or not path.is_relative_to(WORK.resolve()):raise ValueError('Research outputs only')
    path.mkdir(parents=True,exist_ok=False);return path
