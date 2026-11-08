"""Safely extract and attest the newly built portable artifact for native testing."""
from pathlib import Path
import argparse
import json
import os
import shutil
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai/tools'))
from stage5b_acquire import safe_member
from runtime_identity import verify,assert_source_match


def main(archive,output):
    output=output.resolve()
    if output.exists() or not output.is_relative_to(ROOT/'.verification/stage5b'):
        raise ValueError('Use a new Stage 5B portable-test directory')
    output.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        for i,info in enumerate(z.infolist()):
            path=safe_member(output,info)
            # Check containment using normal absolute paths before adding Win32's
            # extended-length prefix; never change system-wide long-path settings.
            destination=Path('\\\\?\\'+str(path)) if os.name=='nt' else path
            if info.is_dir():destination.mkdir(parents=True,exist_ok=True);continue
            destination.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as source,destination.open('xb') as target:shutil.copyfileobj(source,target,1024*1024)
            if (i+1)%4000==0:print('PORTABLE EXTRACTION',i+1,flush=True)
    runtime=output/'GuyanaHouse 3D/runtime'
    report={**verify(runtime),**assert_source_match(runtime,ROOT),'executable':str(runtime.parent/'guyana-house-3d.exe')}
    (output/'verification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();main(a.archive,a.output)
