"""Permission-gated, immutable-source annotation staging. Never produces training masks.

Reuse TrainingExample, source labels and Stage 2 duplicate/exclusion machinery. FloorPlanCAD
COCO exports need explicit label/coordinate/coverage declarations; native SVG is not inferred.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from ..datasets.example import CLASSES, Geom, ImageInfo, TrainingExample, TrainingObject, write_jsonl
from ..datasets.checks import validate


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def contained(root, name):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError(f"Source path escapes dataset: {name}")
    return path


def receipt(raw, spec):
    """A reviewed local record, not a substitute for legal rights or a download authorization."""
    required = ('dataset', 'revision', 'sourceUrl', 'license', 'approvedBy', 'approvedAt',
                'permissionEvidence', 'permissionSha256', 'purpose', 'labelMap')
    if any(not spec.get(k) for k in required) or spec['purpose'] not in ('research', 'benchmark'):
        raise ValueError('A complete reviewed research/benchmark permission receipt is required')
    evidence = contained(raw, spec['permissionEvidence'])
    if digest(evidence) != spec['permissionSha256']:
        raise ValueError('Permission evidence digest mismatch')
    if any(v is not None and v not in CLASSES for v in spec['labelMap'].values()):
        raise ValueError('Unknown target taxonomy label')
    return evidence


def coco(raw, spec):
    """Explicit pixel COCO polygons/boxes. No RLE, inferred rooms or filled-wall semantics."""
    from PIL import Image
    if spec.get('coordinates') != 'image-pixels' or not spec.get('annotationSemantics'):
        raise ValueError('Declare pixel coordinates and annotation semantics')
    data = json.loads(contained(raw, spec['annotations']).read_text(encoding='utf-8'))
    categories = {c['id']: c['name'] for c in data['categories']}
    if len(categories)!=len(data['categories']):
        raise ValueError('Duplicate category ID')
    image_ids={i['id'] for i in data['images']}
    annotation_ids=set()
    grouped = {}
    for ann in data['annotations']:
        if ann['id'] in annotation_ids or ann['image_id'] not in image_ids or ann['category_id'] not in categories:
            raise ValueError('Duplicate or orphan annotation identity')
        annotation_ids.add(ann['id'])
        grouped.setdefault(ann['image_id'], []).append(ann)
    seen = set()
    for image in data['images']:
        sid = str(image['id'])
        if sid in seen:
            raise ValueError('Duplicate source image ID')
        seen.add(sid)
        split = spec['splits'].get(sid)
        group = spec['sourceGroups'].get(sid)
        if split not in ('train', 'validation', 'test') or not group:
            raise ValueError(f'Missing canonical split or building group: {sid}')
        filename = contained(raw, image['file_name'])
        with Image.open(filename) as im:
            if im.size != (image['width'], image['height']):
                raise ValueError(f'Image/annotation dimension mismatch: {sid}')
        objects = []
        for ann in grouped.get(image['id'], []):
            label = categories[ann['category_id']]
            if label not in spec['labelMap']:
                raise ValueError(f'Explicitly map or retain as null this source label: {label}')
            seg = ann.get('segmentation')
            if isinstance(seg, dict):
                raise ValueError('RLE requires an explicitly reviewed decoder; not supported')
            parts = seg if seg else [None]
            for part, polygon in enumerate(parts):
                if polygon is None:
                    x, y, w, h = ann['bbox']
                    if w <= 0 or h <= 0:
                        raise ValueError('Non-positive box')
                    geometry = Geom(kind='box', points=[[x, y], [x+w, y+h]])
                else:
                    if len(polygon) < 6 or len(polygon) % 2:
                        raise ValueError('Invalid polygon coordinate count')
                    geometry = Geom(kind='polygon', points=list(zip(polygon[::2], polygon[1::2])))
                objects.append(TrainingObject(id=f"{ann['id']}-part{part}", cls=spec['labelMap'][label],
                    sourceLabel=label, geometry=geometry, sourceDataset=spec['dataset'], sourceId=group,
                    attributes={'sourceAnnotationId': ann['id'], 'segmentationProvided': bool(seg),
                                'semantics': spec['annotationSemantics'], 'material': 'unknown'}))
        yield TrainingExample(exampleId=f"{spec['dataset']}-{sid}", dataset=spec['dataset'],
            datasetGroup='research_only', sourceId=group, split=split, splitSource='canonical-receipt',
            frame='image', units='px', unitsBasis='Explicit export image pixels; physical scale unknown',
            image=ImageInfo(file=str(filename), width=image['width'], height=image['height'], rendered=False),
            objects=objects, metadata={'annotationSemantics': spec['annotationSemantics'],
                                     'coverage': spec.get('coverage', 'partial-unknown'), 'trainingAuthorized': False})


def check_geometry(ex):
    from shapely.geometry import Polygon
    errors, warnings = validate(ex, for_segmentation=False)
    for obj in ex.objects:
        rings = [obj.geometry.points, *obj.geometry.holes]
        for ring in rings:
            if any(len(p) != 2 or not all(math.isfinite(n) for n in p) for p in ring):
                errors.append(f'{obj.id}: invalid coordinates')
            if any(x < 0 or y < 0 or x > ex.image.width or y > ex.image.height for x, y in ring):
                errors.append(f'{obj.id}: outside image frame')
        if obj.geometry.kind == 'polygon' and not Polygon(*[obj.geometry.points, obj.geometry.holes]).is_valid:
            errors.append(f'{obj.id}: invalid ring topology')
    return errors, warnings


def stage(raw: Path, output: Path, spec: dict):
    from PIL import Image, ImageOps
    import numpy as np
    from ..datasets.checks import FingerprintIndex
    from ..benchmark.manifest import MANIFESTS
    raw, output = raw.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(raw) or raw.is_relative_to(output):
        raise ValueError('Use a new versioned output directory separate from original data')
    receipt(raw, spec)
    # Freeze all source bytes, including annotation and split files, before parsing.
    paths=[p for p in sorted(raw.rglob('*')) if p.is_file()]
    if any(not p.resolve().is_relative_to(raw) for p in paths):
        raise ValueError('Source symlink escapes dataset')
    before = {p.relative_to(raw).as_posix(): digest(p) for p in paths}
    if spec['format'] == 'cubicasa5k-svg':
        from ..datasets.cubicasa_adapter import adapt, find_base, read_splits, DATASET
        if spec['dataset']!=DATASET:
            raise ValueError('CubiCasa source identity mismatch')
        base = find_base(raw)
        if not all((base/n).is_file() for n in ('train.txt', 'val.txt', 'test.txt')):
            raise ValueError('All three official split files are required')
        for sid in read_splits(base):
            for name in ('model.svg','F1_scaled.png'):
                if not contained(raw,(base/sid/name).relative_to(raw)).is_file():
                    raise ValueError(f'Missing canonical source pair: {sid}/{name}')
            # Do not label a partial SVG parse as complete annotation ingestion.
            import xml.etree.ElementTree as ET
            text=(base/sid/'model.svg').read_text(encoding='utf-8')
            if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
                raise ValueError('SVG external entities are not allowed')
            tree=ET.fromstring(text)
            if not tree.get('viewBox'):
                # Without a viewBox, do not assume SVG drawing units match a scaled PNG.
                from ..datasets.svg_frame import numbers
                from PIL import Image
                try:
                    viewport=tuple(numbers(tree.get(k,'').removesuffix('px'))[0] for k in ('width','height'))
                except (IndexError,ValueError):
                    raise ValueError(f'SVG needs a viewBox or explicit matching pixel viewport: {sid}')
                with Image.open(base/sid/'F1_scaled.png') as image:
                    if viewport!=image.size:
                        raise ValueError(f'Unresolved SVG/image coordinate mapping: {sid}')
            unsupported={'path','rect','circle','ellipse','polyline','line','use','image'}
            if any(n.tag.rsplit('}',1)[-1] in unsupported or (n is not tree and n.tag.rsplit('}',1)[-1]=='svg') for n in tree.iter()):
                raise ValueError(f'Unsupported SVG geometry requires reviewed conversion: {sid}')
        examples = list(adapt(raw))
        for ex in examples:
            for obj in ex.objects:
                if obj.sourceLabel not in spec['labelMap']:
                    raise ValueError(f'Explicitly map or retain as null this source label: {obj.sourceLabel}')
                obj.cls=spec['labelMap'][obj.sourceLabel]
    elif spec['format'] == 'coco-pixel-export':
        examples = list(coco(raw, spec))
    else:
        raise ValueError('Unsupported source format; native CAD curves are not guessed')
    if not examples:
        raise ValueError('No supported annotated examples')
    if 'huggingface.co/datasets/guruprasad-hegde/floorplancad' in spec['sourceUrl'].lower() and any(e.split=='train' for e in examples):
        raise ValueError('Known test-origin mirror cannot be staged as training data')
    groups, hashes, fingerprints, rows = {}, {}, [], []
    reserved = []
    for path in MANIFESTS.glob('*.json'):
        record = json.loads(path.read_text())
        reserved.extend(record.get('examples', [])); reserved.extend(record.get('syntheticDiagnostics', []))
    reserved_hashes = {r['imageSha256'] for r in reserved}
    reserved_groups = {(r['dataset'], r['sourceGroup']) for r in reserved}
    held = FingerprintIndex([(r['id'], r['fingerprint']) for r in reserved if r.get('fingerprint')])
    for ex in examples:
        errors, warnings = check_geometry(ex)
        if errors:
            raise ValueError(f'{ex.exampleId}: {errors}')
        if ex.sourceId in groups and groups[ex.sourceId] != ex.split:
            raise ValueError('Building group crosses canonical partitions')
        groups[ex.sourceId] = ex.split
        image_hash = digest(ex.image.file)
        if image_hash in hashes and hashes[image_hash] != ex.split:
            raise ValueError('Exact image duplicate crosses partitions')
        hashes[image_hash] = ex.split
        with Image.open(ex.image.file) as image:
            g = np.asarray(ImageOps.fit(image.convert('L'), (32, 32)))
        import cv2
        variants=[]
        for rotation in range(4):
            coeff=cv2.dct(np.ascontiguousarray(np.rot90(g,rotation)).astype(np.float32))[:8,:8].ravel()
            bits=coeff>np.median(coeff[1:]);bits[0]=False
            variants.append(sum(int(b)<<i for i,b in enumerate(bits)))
        phash=variants[0]
        for old_id, split, old_hashes in fingerprints:
            if split != ex.split and any((a^b).bit_count()<=6 for a in variants for b in old_hashes):
                raise ValueError(f'Near-duplicate drawings cross partitions: {old_id}, {ex.exampleId}')
        fingerprints.append((ex.exampleId,ex.split,variants))
        # Layout fingerprint supplements raw image pHash when source polygons are complete.
        layout = None
        if ex.rooms and ex.walls and spec.get('coverage') == 'complete-filled-polygons':
            from ..datasets.render import rasterize_mask
            from ..datasets.checks import fingerprint
            layout = fingerprint(rasterize_mask(ex))
        if ex.split == 'train' and (image_hash in reserved_hashes or (ex.dataset, ex.sourceId) in reserved_groups
                                   or (layout and held.near(layout))):
            raise ValueError('Evaluation leakage: reserved benchmark source')
        rows.append(ex.model_copy(update={'metadata': {**ex.metadata, 'rightsReceipt': spec,
            'sourceImageSha256': image_hash, 'imagePhash': f'{phash:016x}', 'rotatedPhashes':[f'{h:016x}' for h in variants], 'fingerprint': layout,
            'trainingAuthorized': False}, 'warnings': [*ex.warnings, *warnings]}))
    after = {p.relative_to(raw).as_posix(): digest(p) for p in sorted(raw.rglob('*')) if p.is_file()}
    if before != after:
        raise ValueError('Original source changed during ingestion')
    output.mkdir(parents=True)
    write_jsonl(output/'examples.jsonl', rows)
    report = {'schema': 'ghx.stage4a-ingestion/1', 'dataset': spec['dataset'], 'receipt': spec,
        'sourceInventory': before, 'examples': len(rows), 'splits': {s: sum(e.split == s for e in rows) for s in ('train','validation','test')},
        'annotationsSha256': digest(output/'examples.jsonl'), 'sourceUnchanged': True,
        'trainingAuthorized': False, 'masksProduced': False, 'semanticsRequireReview': True}
    (output/'manifest.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report
