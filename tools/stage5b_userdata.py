"""Read-only hashes of existing desktop projects/backups; never prints their contents."""
from pathlib import Path
import argparse
import hashlib
import json
import os


def snapshot():
    data=Path(os.environ['LOCALAPPDATA'])/'com.guyanahouse.desktop';paths=[]
    for folder in ('projects','images','backups'):
        paths.extend(p for p in (data/folder).rglob('*') if p.is_file())
    if (data/'settings.json').exists():paths.append(data/'settings.json')
    result={}
    for p in sorted(paths):
        with p.open('rb') as stream:result[p.relative_to(data).as_posix()]=hashlib.file_digest(stream,'sha256').hexdigest()
    return {'root':str(data),'files':result}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--compare',type=Path)
    a=p.parse_args()
    if a.output.exists():raise FileExistsError('Use a new integrity receipt')
    result=snapshot()
    if a.compare:
        original=json.loads(a.compare.read_text());result['unchanged']=original['files']==result['files']
        if not result['unchanged']:raise ValueError('Existing desktop project/backup inventory changed')
    a.output.write_text(json.dumps(result,indent=2));print(json.dumps({'filesChecked':len(result['files']),'unchanged':result.get('unchanged'),'contentsPrinted':False}))
