"""Isolated full-plan research workspace; production modules are read-only inputs."""
from pathlib import Path
from .stage5d import ROOT,read,dump,sha
WORK=ROOT/'.verification/stage6a'
PREVIOUS=ROOT/'.verification/stage5g'

def protected():
    for name,digest in read(WORK/'initial-state.json')['protected'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Protected input changed: '+name)

def fresh(path):
    path=Path(path).resolve()
    if path==WORK.resolve() or not path.is_relative_to(WORK.resolve()):raise ValueError('Stage6A research outputs only')
    path.mkdir(parents=True,exist_ok=False);return path
