"""Four-connection bounded resume for the authorized official archive, with final MD5."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import hashlib
import json
import shutil
import threading
import time
import urllib.request


def download(url,partial,archive,size,expected_md5):
    partial,archive=Path(partial),Path(archive)
    if not url.startswith('https://zenodo.org/'):
        raise ValueError('Only the official archive origin is supported')
    folder=archive.with_suffix('.ranges');folder.mkdir(exist_ok=True)
    plan_path=folder/'plan.json';prefix=partial.stat().st_size if partial.exists() else 0
    if prefix>size:raise ValueError('Existing byte prefix exceeds archive size')
    step=256*1024**2
    plan={'url':url,'size':size,'md5':expected_md5,'prefixBytes':prefix,
          'ranges':[[start,min(start+step,size)-1] for start in range(prefix,size,step)]}
    if plan_path.exists():
        if json.loads(plan_path.read_text())!=plan:raise ValueError('Resume plan differs; preserve existing downloads for review')
    else:plan_path.write_text(json.dumps(plan,indent=2))
    start_time=time.monotonic();last=[start_time];lock=threading.Lock();stop=threading.Event()
    def progress():
        with lock:
            if time.monotonic()-last[0]>=15:
                done=prefix+sum(p.stat().st_size for p in folder.glob('*.part'))
                print('RANGE DOWNLOAD',round(done/1024**2,1),'MiB /',round(size/1024**2,1),flush=True);last[0]=time.monotonic()
    def piece(index,bounds):
        lo,hi=bounds;path=folder/f'{index:03d}.part';length=hi-lo+1
        for attempt in range(5):
            if stop.is_set():raise RuntimeError('A sibling archive range failed; partial files preserved')
            existing=path.stat().st_size if path.exists() else 0
            if existing==length:return path
            if existing>length:raise ValueError('Range part exceeds planned size')
            first=lo+existing
            request=urllib.request.Request(url,headers={'Range':f'bytes={first}-{hi}','User-Agent':'GuyanaHouse-3D-Stage5B-Research/1'})
            try:
                with urllib.request.urlopen(request,timeout=60) as response:
                    expected=f'bytes {first}-{hi}/{size}'
                    if response.status!=206 or response.headers.get('Content-Range')!=expected:
                        raise ValueError('Official server did not honor the exact bounded range')
                    with path.open('ab' if existing else 'xb') as stream:
                        while chunk:=response.read(2*1024**2):
                            if stop.is_set():raise RuntimeError('Range sibling failed')
                            if existing+len(chunk)>length:raise ValueError('Response exceeds requested archive range')
                            stream.write(chunk);existing+=len(chunk);progress()
                            if time.monotonic()-start_time>7200:raise TimeoutError('Two-hour acquisition bound exceeded')
                if existing!=length:raise IOError('Incomplete archive range')
                return path
            except (OSError,TimeoutError):
                if attempt==4:raise
                time.sleep(min(2**attempt,8))
        raise RuntimeError('Archive range unavailable')
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(piece,i,bounds) for i,bounds in enumerate(plan['ranges'])]
            for future in as_completed(futures):
                try:future.result()
                except Exception:stop.set();raise
    finally:stop.set()
    assembled=archive.with_suffix('.assembling')
    if assembled.exists():raise FileExistsError('Preserve previous assembly for review before retrying')
    with assembled.open('xb') as target:
        if prefix:
            with partial.open('rb') as stream:shutil.copyfileobj(stream,target,4*1024**2)
        for i in range(len(plan['ranges'])):
            with (folder/f'{i:03d}.part').open('rb') as stream:shutil.copyfileobj(stream,target,4*1024**2)
    with assembled.open('rb') as stream:actual=hashlib.file_digest(stream,'md5').hexdigest()
    if assembled.stat().st_size!=size or actual!=expected_md5:raise ValueError('Assembled official archive failed checksum')
    assembled.rename(archive)
