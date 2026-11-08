"""Transactionally refresh the build-tree payload after a successful Tauri build."""
from pathlib import Path
import argparse
import datetime
import json
import shutil
import uuid

from runtime_identity import verify,assert_source_match

ROOT=Path(__file__).resolve().parents[1]


def sync(profile):
    if profile not in ('debug','release'):
        raise ValueError('Unknown build profile')
    source=(ROOT/'frontend/src-tauri/runtime').resolve()
    destination=(ROOT/'frontend/src-tauri/target'/profile/'runtime').resolve()
    expected=(ROOT/'frontend/src-tauri/target').resolve()/profile/'runtime'
    if destination!=expected or not destination.is_relative_to(ROOT.resolve()):
        raise ValueError('Unexpected build-tree destination')
    identity=verify(source)
    source_check=assert_source_match(source,ROOT)
    if destination.is_dir():
        try:
            if verify(destination)==identity:
                return {'destination':str(destination),'previousPayloadPreserved':None,'alreadyCurrent':True,**identity,**source_check}
        except (OSError,ValueError,KeyError,json.JSONDecodeError):
            pass  # A stale payload is preserved below before its replacement.
    staged=destination.with_name('runtime.preparing-'+uuid.uuid4().hex[:10])
    shutil.copytree(source,staged,ignore=shutil.ignore_patterns('__pycache__'))
    copied=verify(staged)
    if copied!=identity:
        raise ValueError('Copied desktop payload identity differs')
    previous=None
    if destination.exists():
        previous=destination.with_name('runtime.previous-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
        if not previous.is_relative_to(destination.parent):raise ValueError('Unsafe checkpoint path')
        destination.rename(previous)
    try:
        staged.rename(destination)
        assert verify(destination)==identity
    except Exception:
        if previous is not None and not destination.exists():previous.rename(destination)
        raise
    return {'destination':str(destination),'previousPayloadPreserved':str(previous) if previous else None,**identity,**source_check}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--profile',choices=['debug','release'],required=True)
    print(json.dumps(sync(p.parse_args().profile),indent=2))
