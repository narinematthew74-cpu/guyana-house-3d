"""Official CubiCasa semantic polygons, preserving source categories and canonical splits.

The upstream loader reads native polygon points as F1_scaled pixels, without scaling
the SVG viewBox to the raster. Decorative dimension markers and door-panel polygons
are not separate architectural objects. This policy is deliberately source-specific.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageOps
from shapely.geometry import Polygon, box

from ..datasets.cubicasa_adapter import ID_CLASSES, SPACE_TYPES, read_splits, find_base
from ..datasets.example import Geom, ImageInfo, TrainingExample, TrainingObject
from ..datasets.svg_frame import numbers, matrix


CORE=('wall','door','window','room')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def local(tag):return tag.rsplit('}',1)[-1]


def parse(text,sid,width,height):
    if len(text)>10_000_000 or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise ValueError('Oversized or external-entity SVG rejected')
    root=ET.fromstring(text);objects=[];categories=Counter();unsupported=[]
    issues={c:[] for c in CORE};semantic_groups=Counter();converted_groups=Counter()
    frame=box(0,0,width,height)
    def walk(node,parent,path):
        transform=parent@matrix(node.get('transform')) if node.get('transform') else parent
        if local(node.tag)=='g':
            gid,cls=node.get('id',''),node.get('class','').strip()
            if cls:categories[cls]+=1
            first=cls.split()[0] if cls else ''
            semantic=(gid in ID_CLASSES or first in ('Space','FixedFurniture','Stairs','Stair','Column','Wall','Door','Window','Railing'))
            if semantic:
                label=cls or gid
                target='room' if first=='Space' else ID_CLASSES.get(gid,ID_CLASSES.get(first))
                semantic_groups[label]+=1
                children=[(n,ch) for n,ch in enumerate(node) if local(ch.tag)=='polygon']
                if not children:
                    unsupported.append({'path':path,'sourceLabel':label,'reason':'No direct source polygon; original SVG retained'})
                    if target in CORE:issues[target].append({'path':path,'error':'Missing direct semantic polygon'})
                for part,ch in children:
                    values=numbers(ch.get('points'))
                    if len(values)<6 or len(values)%2:raise ValueError('Malformed source polygon coordinates')
                    coordinates=np.array(values,dtype=float).reshape(-1,2)
                    # Native CubiCasa points are raster pixels; preserve exact SVG coordinates.
                    # Nonidentity semantic transforms are retained but cannot be silently scored.
                    effective=transform@matrix(ch.get('transform')) if ch.get('transform') else transform
                    moved=(effective@np.column_stack((coordinates,np.ones(len(coordinates)))).T).T[:,:2].tolist()
                    if moved[0]==moved[-1]:moved.pop()
                    poly=Polygon(moved);valid=poly.is_valid and poly.area>1e-6
                    outside=any(x<0 or y<0 or x>width or y>height for x,y in moved)
                    attrs={'sourceXmlId':gid,'sourceClass':cls,'sourceGroupKey':path,'sourcePart':part,
                           'nativePixelCoordinates':True,'validation':{'validPolygon':valid,'outsideImage':outside},
                           'roomEnclosure':'unknown','material':'unknown'}
                    if target=='room':
                        subtype=cls.split()[1] if len(cls.split())>1 else 'Undefined'
                        attrs.update(roomType=SPACE_TYPES.get(subtype,'unknown'),sourceRoomSubtype=cls.removeprefix('Space '),
                                     roomEnclosure='outdoor' if subtype in ('Outdoor','Balcony','Terrace') else 'interior-or-unknown')
                        names=[n for n in node.iter() if local(n.tag)=='g' and 'NameLabel' in n.get('class','').split()]
                        attrs['sourceRoomName']=' '.join(''.join(n.itertext()).strip() for n in names)[:500]
                    if target=='wall':attrs['wallRole']='exterior' if 'External' in cls.split() else 'unknown'
                    if target in CORE:
                        if not valid:issues[target].append({'path':path,'error':'Invalid/empty polygon; no automatic ring repair'})
                        if outside:issues[target].append({'path':path,'error':'Polygon outside F1_scaled frame; review required'})
                        if not np.allclose(effective,np.eye(3),atol=1e-10):
                            issues[target].append({'path':path,'error':'Nonidentity semantic transform needs source/raster review'})
                    objects.append(TrainingObject(id=f'g{len(objects)+1}',cls=target,sourceLabel=label,
                        geometry=Geom(kind='polygon',points=moved),attributes=attrs,sourceDataset='cubicasa5k',sourceId=sid))
                if children:converted_groups[label]+=1
        for n,ch in enumerate(node):walk(ch,transform,path+f'.{n}')
    # Do not apply root viewBox->PNG resizing: official loader semantics are direct pixels.
    walk(root,np.eye(3),'svg')
    for c in CORE:
        if not any(o.cls==c for o in objects):
            # Complete absence of a source category is not proof that an object was not drawn.
            issues[c].append({'error':'No source objects in class; completeness requires review'})
    return objects,{'sourceCategoryCounts':dict(categories),'semanticGroups':dict(semantic_groups),
                    'convertedGroups':dict(converted_groups),'unsupportedSemanticGroups':unsupported,
                    'classIssues':issues,'svgViewport':{k:root.get(k) for k in ('width','height','viewBox')},
                    'coordinatePolicy':'Official F1_scaled native pixels; SVG viewport is not an image-resizing instruction',
                    'physicalScale':'unknown','trainingAuthorized':False}


def phashes(image):
    import cv2
    gray=np.asarray(ImageOps.fit(image.convert('L'),(32,32)),dtype=np.float32)
    result=[]
    for rotation in range(4):
        values=cv2.dct(np.ascontiguousarray(np.rot90(gray,rotation)))[:8,:8].ravel()
        bits=values>np.median(values[1:]);bits[0]=False
        result.append(sum(int(b)<<i for i,b in enumerate(bits)))
    return result


def inspect_source(task):
    base,sid,partition,archive_hash=task
    inventory={};metadata={};line=None
    if not (base/sid).resolve().is_relative_to(base.resolve()):raise ValueError('Unsafe canonical source directory')
    folder=base/sid;row={'id':sid,'split':partition,'errors':[],'images':{},'annotationValid':False,
                       'classEligible':{c:False for c in CORE},'trainingAuthorized':False}
    image_paths=sorted(p for p in folder.glob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg','.tif','.tiff'))
    for image_path in image_paths:
        relative=image_path.relative_to(base).as_posix()
        try:
            digest=sha(image_path);inventory[relative]=digest
            with Image.open(image_path) as im:
                im.verify()
            with Image.open(image_path) as im:
                if im.width*im.height>60_000_000:raise ValueError('Oversized source image')
                if im.getexif().get(274,1)!=1:raise ValueError('Unresolved EXIF/annotation coordinate transform')
                im.load();record={'valid':True,'width':im.width,'height':im.height,'sha256':digest}
                if image_path.name=='F1_scaled.png':record['rotatedPhashes']=[f'{n:016x}' for n in phashes(im)]
                row['images'][image_path.name]=record
        except Exception as e:
            row['images'][image_path.name]={'valid':False,'error':f'{type(e).__name__}: {e}'}
            row['errors'].append(f'{image_path.name}: {e}')
    svg,scaled=folder/'model.svg',folder/'F1_scaled.png'
    if not svg.is_file() or not scaled.is_file():row['errors'].append('Missing model.svg/F1_scaled pair')
    elif not row['images'].get('F1_scaled.png',{}).get('valid'):row['errors'].append('Scaled image unavailable/corrupted')
    else:
        inventory[svg.relative_to(base).as_posix()]=sha(svg)
        try:
            info=row['images']['F1_scaled.png'];objects,metadata=parse(svg.read_text(encoding='utf-8-sig'),sid,info['width'],info['height'])
            pass  # Parent collects counters in canonical order
            row.update(annotationValid=True,annotationSha256=inventory[svg.relative_to(base).as_posix()],
                       objectCount=len(objects),classIssues=metadata['classIssues'],
                       classEligible={c:not metadata['classIssues'][c] for c in CORE},
                       unsupportedSemanticGroups=len(metadata['unsupportedSemanticGroups']))
            ex=TrainingExample(exampleId='cubicasa5k-'+sid.replace('/','-'),dataset='cubicasa5k',datasetGroup='research_only',
                sourceId=sid,split=row['split'],splitSource='official-canonical-unchanged',frame='image',units='px',
                unitsBasis='Official scaled-image pixel coordinates; physical scale unavailable',
                image=ImageInfo(file=str(scaled),width=info['width'],height=info['height'],rendered=False),objects=objects,
                metadata={**metadata,'sourceKind':'original-drawing','archiveSha256':archive_hash,
                          'license':'CC BY-NC-SA 4.0','commercialUse':'not_allowed','annotationSha256':row['annotationSha256'],
                          'sourceImageSha256':info['sha256'],'classEligible':row['classEligible'],
                          'officialCategory':sid.split('/')[0],'outdoorSpacePolicy':'Subtype retained; primary generic room includes all Space polygons'})
            line=ex.model_dump_json(by_alias=True,exclude_none=True)+'\n'
        except Exception as e:row['errors'].append(f'SVG conversion: {type(e).__name__}: {e}')
    return row,inventory,metadata,line


def validate(raw,output,acquisition,*,evaluation_count=64,workers=4):
    import cv2
    raw,output,acquisition=Path(raw).resolve(),Path(output).resolve(),Path(acquisition).resolve()
    if output.exists() or output.is_relative_to(raw) or raw.is_relative_to(output):
        raise ValueError('Separate new converted version required')
    receipt=json.loads(acquisition.read_text())
    if receipt['archiveLicense']!='CC BY-NC-SA 4.0' or receipt['group']!='research_only':
        raise ValueError('Verified official research-only archive receipt required')
    if Path(receipt['raw']).resolve()!=raw or sha(receipt['archive'])!=receipt['sha256']:
        raise ValueError('Official acquisition/source identity mismatch')
    base=find_base(raw)
    if not all((base/name).is_file() for name in ('train.txt','val.txt','test.txt')):
        raise ValueError('All official split lists required')
    splits=read_splits(base);split_hashes={name:sha(base/name) for name in ('train.txt','val.txt','test.txt')}
    # Freeze identities BEFORE reading test annotations/pixels. No fitted thresholds or reselection.
    test_ids=sorted((s for s,p in splits.items() if p=='test'),key=lambda s:hashlib.sha256(('stage5b-v1:'+s).encode()).hexdigest())
    if not 1<=evaluation_count<=len(test_ids):raise ValueError('Invalid evaluation budget')
    chosen=test_ids[:evaluation_count]
    output.mkdir(parents=True);cv2.setNumThreads(1)
    for name in split_hashes:(output/name).write_bytes((base/name).read_bytes())
    (output/'evaluation-selection.json').write_text(json.dumps({'policy':'SHA256(stage5b-v1:canonical-source-id), first fixed count',
        'officialPartition':'test','ids':chosen,'count':evaluation_count,'trainingForbidden':True,
        'selectionBeforeAnnotationRead':True,'officialSplitHashes':split_hashes},indent=2))
    folders={p.parent.relative_to(base).as_posix() for p in base.rglob('model.svg')}
    folders.update(p.parent.relative_to(base).as_posix() for p in base.rglob('F1_scaled.png'))
    folders.update(splits)
    rows=[];inventory={};categories=Counter();semantic=Counter();converted=Counter();started=time.perf_counter()
    if not 1<=workers<=4:raise ValueError('Validation worker bound is 1..4')
    tasks=[(base,sid,splits.get(sid,'unassigned'),receipt['sha256']) for sid in sorted(folders)]
    with ThreadPoolExecutor(max_workers=workers) as pool,(output/'examples.jsonl').open('x',encoding='utf-8') as examples:
        for index,(row,source_hashes,metadata,line) in enumerate(pool.map(inspect_source,tasks)):
            inventory.update(source_hashes)
            categories.update(metadata.get('sourceCategoryCounts',{}));semantic.update(metadata.get('semanticGroups',{}));converted.update(metadata.get('convertedGroups',{}))
            if line:examples.write(line)
            rows.append(row)
            if (index+1)%250==0:print('VALIDATE',index+1,'/',len(folders),flush=True)
    # Fast rotation-aware perceptual screening; retain canonical partitions unchanged.
    fingerprints=[];identities=[];exact={};duplicates=[]
    valid=[r for r in rows if r['images'].get('F1_scaled.png',{}).get('valid')]
    hashes=np.empty((len(valid),4),dtype=np.uint64)
    for i,row in enumerate(valid):
        info=row['images']['F1_scaled.png'];values=np.array([int(v,16) for v in info['rotatedPhashes']],dtype=np.uint64)
        hashes[i]=values;near=set()
        if i:
            distances=np.bitwise_count(hashes[:i,:,None]^values[None,None,:]).min(axis=(1,2))
            near.update(int(n) for n in np.flatnonzero(distances<=6))
        if info['sha256'] in exact:near.add(exact[info['sha256']])
        for j in sorted(near):
            other=valid[j];cross=row['split']!=other['split']
            duplicates.append({'a':other['id'],'b':row['id'],'exact':other['images']['F1_scaled.png']['sha256']==info['sha256'],
                               'nearImage':True,'crossPartition':cross,'requiresFamilyReview':True})
            if cross:row['crossPartitionDuplicateRisk']=other['crossPartitionDuplicateRisk']=True
        exact[info['sha256']]=i
    print('DUPLICATE SCREEN COMPLETE',len(duplicates),'pairs',flush=True)
    if split_hashes!={name:sha(base/name) for name in split_hashes}:raise ValueError('Official partitions changed')
    for name,value in inventory.items():
        if sha(base/name)!=value:raise ValueError('Original source changed during validation')
    selected=[r for r in rows if r['id'] in chosen]
    report={'schema':'ghx.stage5b-cubicasa-validation/1','passed':True,'sourceUnchanged':True,
            'archiveSha256':receipt['sha256'],'raw':str(raw),'base':str(base),'license':'CC BY-NC-SA 4.0',
            'datasetGroup':'research_only','commercialUse':'not_allowed','trainingAuthorized':False,
            'officialSplitCounts':dict(Counter(splits.values())),'officialSplitHashes':split_hashes,
            'sourceFolders':len(rows),'convertedExamples':sum(r['annotationValid'] for r in rows),
            'validatedScaledImages':len(valid),'validatedAllImages':sum(im.get('valid',False) for r in rows for im in r['images'].values()),
            'samplesWithErrors':sum(bool(r['errors']) for r in rows),'classEligibleCounts':{c:sum(r['classEligible'][c] for r in rows) for c in CORE},
            'sourceCategoryCounts':dict(categories),'semanticGroupCounts':dict(semantic),'convertedGroupCounts':dict(converted),
            'samples':rows,'possibleDuplicates':duplicates,'duplicateMethod':'Exact bytes and four-rotation image pHash Hamming <=6; review screen only',
            'selectedEvaluation':chosen,'selectedClassEligibleCounts':{c:sum(r['classEligible'][c] for r in selected) for c in CORE},
            'selectedCrossPartitionRisks':[r['id'] for r in selected if r.get('crossPartitionDuplicateRisk')],
            'seconds':time.perf_counter()-started,'examplesSha256':sha(output/'examples.jsonl'),
            'sourceInventorySha256':None,'limitations':['Official splits are not independently verified building-family boundaries.',
                'Some semantic groups have no direct polygons; original SVG and categories remain available.',
                'Invalid/out-of-frame classes are unavailable for metrics, never silently repaired.',
                'No physical scale, native wall graph or independently annotated exterior footprint is assumed.']}
    (output/'source-inventory.json').write_text(json.dumps(inventory,indent=2));report['sourceInventorySha256']=sha(output/'source-inventory.json')
    (output/'validation.json').write_text(json.dumps(report,indent=2,allow_nan=False));print('VALIDATION COMPLETE',round(report['seconds'],1),'seconds',flush=True)
    return report
