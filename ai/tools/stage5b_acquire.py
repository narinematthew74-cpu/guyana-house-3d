"""Acquire the official immutable CubiCasa archive for approved noncommercial research only."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import shutil
import stat
import time
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'ai/datasets/public/research_only/cubicasa5k'
META='https://zenodo.org/api/records/2613548'
LICENSE='https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE'


def fetch(url):
    request=urllib.request.Request(url,headers={'User-Agent':'GuyanaHouse-3D-Stage5B-Research/1'})
    with urllib.request.urlopen(request,timeout=45) as response:
        return response.read()


def file_hash(path,algorithm='sha256'):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,algorithm).hexdigest()


def safe_member(root,info):
    name=PurePosixPath(info.filename)
    destination=(Path(root)/str(name)).resolve()
    if (name.is_absolute() or '..' in name.parts or '\\' in info.orig_filename or ':' in info.filename
        or not destination.is_relative_to(Path(root).resolve())
        or stat.S_ISLNK(info.external_attr>>16)):
        raise ValueError(f'Unsafe archive member: {info.filename}')
    return destination


def acquire():
    folder=BASE/'acquisition-stage5b-v1';folder.mkdir(parents=True,exist_ok=True)
    metadata_bytes=fetch(META);metadata=json.loads(metadata_bytes)
    if metadata['metadata']['license']['id']!='cc-by-nc-sa-4.0':
        raise ValueError('Archive license changed; review required before acquisition')
    entry=next(f for f in metadata['files'] if f['key']=='cubicasa5k.zip')
    if entry['checksum']!='md5:0ce0b203d1e3c125b51087b219bd23b9' or entry['size']!=5469495706:
        raise ValueError('Official archive revision differs; explicit provenance review required')
    for name,value in [('zenodo-record.json',metadata_bytes),('repository-LICENSE.txt',fetch(LICENSE))]:
        path=folder/name
        if path.exists() and path.read_bytes()!=value:
            # Metadata can gain counters without changing its immutable archive. Preserve snapshots.
            path=folder/(Path(name).stem+'-'+hashlib.sha256(value).hexdigest()[:12]+Path(name).suffix)
        if not path.exists():path.write_bytes(value)
    archive=folder/'cubicasa5k.zip';partial=folder/'cubicasa5k.zip.part'
    if not archive.exists():
        if shutil.disk_usage(folder).free < 20*1024**3:
            raise RuntimeError('At least 20 GiB free is required for acquisition and safe extraction')
        url=entry['links']['self']
        if not url.startswith('https://zenodo.org/'):
            raise ValueError('Unexpected official download origin')
        from stage5b_ranges import download
        download(url,partial,archive,entry['size'],entry['checksum'].split(':')[1])
    if archive.stat().st_size!=entry['size'] or file_hash(archive,'md5')!=entry['checksum'].split(':')[1]:
        raise ValueError('Existing archive does not match official checksum')
    print('ARCHIVE VERIFIED',flush=True)
    raw=BASE/'raw-stage5b-v1';staging=BASE/'raw-stage5b-v1.extracting'
    if not raw.exists():
        staging.mkdir(exist_ok=True)
        with zipfile.ZipFile(archive) as z:
            members=z.infolist()
            if len(members)>100000 or sum(i.file_size for i in members)>50*1024**3:
                raise ValueError('Archive expansion outside expected safety bound')
            names=set()
            for n,info in enumerate(members):
                destination=safe_member(staging,info)
                identity=str(destination).lower()
                if identity in names:raise ValueError('Duplicate/case-colliding archive path')
                names.add(identity)
                if info.is_dir():destination.mkdir(parents=True,exist_ok=True);continue
                destination.parent.mkdir(parents=True,exist_ok=True)
                if destination.exists():
                    import zlib
                    checksum=0
                    with destination.open('rb') as stream:
                        while chunk:=stream.read(1024*1024):checksum=zlib.crc32(chunk,checksum)
                    if destination.stat().st_size!=info.file_size or checksum!=info.CRC:
                        raise ValueError('Existing extracted source differs; do not overwrite originals')
                else:
                    # Read to EOF verifies member CRC. A failed member cannot be published as raw.
                    with z.open(info) as source,destination.open('xb') as target:
                        shutil.copyfileobj(source,target,1024*1024)
                if (n+1)%2000==0:print('EXTRACT',n+1,'/',len(members),flush=True)
        staging.rename(raw)
    receipt={'schema':'ghx.stage5b-acquisition/1','sourceUrl':META,'recordId':2613548,
             'archiveLicense':'CC BY-NC-SA 4.0','repositoryLicense':'CC BY-NC 4.0',
             'group':'research_only','commercialUse':'not_allowed','trainingAuthorized':False,
             'archive':str(archive),'archiveBytes':archive.stat().st_size,'md5':file_hash(archive,'md5'),
             'sha256':file_hash(archive),'raw':str(raw),'metadataSha256':hashlib.sha256(metadata_bytes).hexdigest(),
             'permissionBasis':'User-authorized Stage 5B noncommercial research acquisition and evaluation; no training approved.'}
    output=folder/'acquisition.json'
    if output.exists():
        old=json.loads(output.read_text());assert old['sha256']==receipt['sha256'] and old['raw']==receipt['raw']
    else:output.write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    print(json.dumps(receipt,indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--accept-noncommercial-research',action='store_true',required=True)
    p.parse_args();acquire()
