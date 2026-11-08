"""Read-only recognition diagnostics and research-only object annotation export.

No training, detector imports, production hooks or deployment entry points live here.
The official split remains authoritative; derived eligibility can only exclude data.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon, box, mapping
from shapely.ops import unary_union

from ..benchmark.metrics import match_instances

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / '.verification/stage5d'
CONVERTED = ROOT / 'ai/datasets/public/research_only/cubicasa5k/converted-stage5b-v2'
LABELS = ('door', 'window')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def dump(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf-8')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def protected():
    initial = read(WORK / 'initial-state.json')
    for path, digest in initial['protected'].items():
        if sha(ROOT / path) != digest:
            raise ValueError('Protected production/source file changed: ' + path)
    if sha(ROOT / '.verification/stage5c/pilot-claim.json') != initial['stage5cClaimSha256']:
        raise ValueError('Prior training claim changed')
    return len(initial['protected'])


def fresh_output(output):
    path = Path(output).resolve()
    # Restricted output avoids overwriting originals, benchmark reservations or models.
    if (not path.is_relative_to(WORK.resolve()) or path == WORK.resolve()
            or path.suffix.lower() in ('.pt', '.pth', '.onnx', '.exe')):
        raise ValueError('Output must be a new directory under .verification/stage5d')
    path.mkdir(parents=True, exist_ok=False)
    return path


def grouped(ex, label):
    """Preserve native semantic instances, including multipart polygons and holes."""
    parts = defaultdict(list)
    for obj in ex.of(label):
        parts[obj.attributes['sourceGroupKey']].append(obj)
    result, rejected = [], []
    for key, objects in sorted(parts.items()):
        polygons = [Polygon(o.geometry.points, o.geometry.holes) for o in objects]
        valid = all(p.is_valid and not p.is_empty and p.area > 0 for p in polygons)
        if not valid:
            rejected.append({'sourceGroupKey': key, 'reason': 'invalid source polygon; no repair'})
            continue
        polygon = unary_union(polygons)
        x0, y0, x1, y1 = polygon.bounds
        if not (0 <= x0 < x1 <= ex.image.width and 0 <= y0 < y1 <= ex.image.height):
            rejected.append({'sourceGroupKey': key, 'reason': 'out of frame; no clipping'})
            continue
        corners = list(polygon.minimum_rotated_rectangle.exterior.coords)[:-1]
        aabb = box(x0, y0, x1, y1)
        result.append({'id': ex.sourceId + '#' + key, 'label': label, 'sourceGroupKey': key,
            'sourceParts': [o.model_dump(by_alias=True, exclude_none=True) for o in objects],
            'geometry': mapping(polygon), 'bboxXYWH': [x0, y0, x1-x0, y1-y0],
            'area': polygon.area, 'orientedEnvelope': corners,
            'envelopeDerivedFromSource': True, 'occlusion': 'unknown',
            'reviewFlags': (['narrow'] if min(x1-x0, y1-y0) < 4 else []) +
                (['loose-axis-box'] if polygon.area/aabb.area < .7 else []),
            'confidence': None})
    return result, rejected


def maximum_matches(predicted, truth, threshold=.5):
    """Maximum-cardinality matching; deliberately distinct from legacy greedy IoU."""
    edges = []
    for _, p in predicted:
        edges.append([j for j, (_, g) in enumerate(truth)
                      if (p.intersection(g).area / p.union(g).area if p.union(g).area else 0) >= threshold])
    assigned = {}
    def visit(i, seen):
        for j in edges[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in assigned or visit(assigned[j], seen):
                assigned[j] = i
                return True
        return False
    for i in range(len(predicted)):
        visit(i, set())
    return len(assigned)


def pairs(prediction, label):
    return [(o['id'], Polygon(o['geometry']['points'])) for o in prediction.get('objects', []) if o['label'] == label]


def count_scores(rows):
    p, g, t = [sum(r[k] for r in rows) for k in ('predicted', 'groundTruth', 'matched')]
    return {'predicted': p, 'groundTruth': g, 'matched': t,
            'precision': t/p if p else None, 'recall': t/g if g else None,
            'f1': 2*t/(p+g) if p+g else None}


def audit(output):
    """Re-score all 64 frozen outputs, without re-inference or checkpoint changes."""
    from ..datasets.example import TrainingExample
    from .evaluate import native_truth
    protected()
    output = fresh_output(output)
    base = ROOT / '.verification/stage5c/baseline-real-v1'
    model = read(base / 'results.json')['models'][0]
    stats = defaultdict(list)
    cases = []
    roundtrip = 0.
    for row in model['examples']:
        directory = base / row['path']
        ex = TrainingExample.model_validate(read(directory / 'ground-truth.json'))
        pred = read(directory / 'prediction.json')
        if sha(ex.image.file) != row['sourceImageSha256']:
            raise ValueError('Original image changed')
        matrix = np.asarray(row['originalToPreparedMatrix'])
        from .evaluate import transform_points
        corners = [[0, 0], row['originalSize'], [row['originalSize'][0], 0], [0, row['originalSize'][1]]]
        returned = transform_points(transform_points(corners, matrix), np.linalg.inv(matrix))
        roundtrip = max(roundtrip, float(np.max(np.abs(np.asarray(returned)-corners))))
        case = {'id': row['id'], 'sourceId': row['sourceId'], 'style': row['categories']['officialStyle'],
                'path': row['path'], 'labels': {}, 'houseValid': row['houseValid']}
        for label in LABELS:
            legacy = row['nativeInstances'][label]
            if legacy is None:
                case['labels'][label] = None
                continue
            predictions, truth = pairs(pred, label), native_truth(ex, label)
            check = match_instances(predictions, truth)
            if check != legacy:
                raise ValueError('Legacy scores no longer reproduce: ' + row['id'])
            assert match_instances(truth, truth)['matched'] == len(truth)
            maximum = maximum_matches(predictions, truth)
            stats[label + ':maximum-cardinality'].append({**check, 'matched': maximum})
            for threshold in (.1, .25, .5, .75):
                for mode in ('polygon', 'axis-box'):
                    p = predictions if mode == 'polygon' else [(k, box(*v.bounds)) for k, v in predictions]
                    g = truth if mode == 'polygon' else [(k, box(*v.bounds)) for k, v in truth]
                    stats[f'{label}:{mode}:{threshold}'].append(match_instances(p, g, threshold))
            # Counterfactual only: do not silently score plain passages as correct doors.
            if label == 'door':
                combined = match_instances(predictions + pairs(pred, 'opening'), truth)
                stats['door:including-plain-passages'].append(combined)
            # Confidence values are uncalibrated; these are filters, never probabilities.
            for cutoff in (0., .5, .75, .9):
                ids = {o['id'] for o in pred['objects'] if o.get('confidence', 0) >= cutoff}
                stats[f'{label}:confidence-filter:{cutoff}'].append(match_instances([(k, p) for k, p in predictions if k in ids], truth))
            case['labels'][label] = check
        cases.append(case)
    result = {'schema': 'ghx.stage5d-evaluation-audit/1', 'cases': cases,
        'baselineSha256': sha(base/'results.json'), 'metricsReproduced': True,
        'transformRoundtripMaxPx': roundtrip, 'sensitivity': {k: count_scores(v) for k, v in sorted(stats.items())},
        'protocol': 'Legacy polygon greedy IoU >= .5 retained; sensitivities diagnostic only, not AP or calibration.',
        'trainingPerformed': False, 'productionChanged': False, 'researchOnly': True}
    dump(output/'audit.json', result)
    protected()
    return result


def export_objects(output):
    """Versioned COCO polygon/box export plus lossless native source-part records."""
    from ..datasets.example import read_jsonl
    from .cubicasa import parse
    protected()
    output = fresh_output(output)
    validation = read(CONVERTED/'validation.json')
    if not validation['passed'] or sha(CONVERTED/'examples.jsonl') != validation['examplesSha256']:
        raise ValueError('Converted annotation version not verified')
    quarantine = {p[k] for p in validation['possibleDuplicates'] for k in ('a', 'b')}
    selected = set(read(CONVERTED/'evaluation-selection.json')['ids'])
    counts, flags = Counter(), Counter()
    splits = {s: {'images': [], 'annotations': [], 'categories': [{'id': 1, 'name': 'door'}, {'id': 2, 'name': 'window'}],
                 'info': {'license': 'CC BY-NC-SA 4.0', 'researchOnly': True, 'trainingAuthorized': False}}
              for s in ('train', 'validation', 'test')}
    rejected, excluded, source_ids = [], [], {s: set() for s in splits}
    base = Path(validation['base'])
    from PIL import Image
    reservations = [r for p in (ROOT/'ai/benchmarks/manifests').glob('*.json')
                    for r in read(p)['examples']]
    reserved_hashes = {r['imageSha256'] for r in reservations}
    reserved_ids = {r['id'] for r in reservations}
    reserved_groups = {(r['dataset'], r['sourceGroup']) for r in reservations}
    with (output/'objects.jsonl').open('x', encoding='utf-8') as stream:
        for index, ex in enumerate(read_jsonl(CONVERTED/'examples.jsonl'), 1):
            assert ex.datasetGroup == 'research_only' and ex.split in splits
            if ex.metadata['license'] != 'CC BY-NC-SA 4.0' or ex.metadata['commercialUse'] != 'not_allowed':
                raise ValueError('Research rights/provenance mismatch')
            if sha(ex.image.file) != ex.metadata['sourceImageSha256'] or sha(base/ex.sourceId/'model.svg') != ex.metadata['annotationSha256']:
                raise ValueError('Original source changed: ' + ex.sourceId)
            with Image.open(ex.image.file) as image:
                assert image.size == (ex.image.width, ex.image.height)
                assert image.getexif().get(274, 1) == 1
            parsed, metadata = parse((base/ex.sourceId/'model.svg').read_text(encoding='utf-8-sig'), ex.sourceId, ex.image.width, ex.image.height)
            if parsed != ex.objects or metadata['classIssues'] != ex.metadata['classIssues']:
                raise ValueError('Native/source annotation mismatch')
            objects, errors = [], []
            for label in LABELS:
                grouped_objects, faults = grouped(ex, label)
                objects.extend(grouped_objects)
                errors.extend({'label': label, **f} for f in faults)
            complete = all(ex.metadata['classEligible'][c] for c in LABELS) and not errors
            # COCO cannot describe holes using polygon lists; do not fill them silently.
            has_holes = any(p['geometry'].get('holes') for o in objects for p in o['sourceParts'])
            usable = complete and not has_holes
            reserved = (ex.sourceId in selected or ex.exampleId in reserved_ids
                        or ex.metadata['sourceImageSha256'] in reserved_hashes
                        or (ex.dataset, ex.sourceId) in reserved_groups)
            if ex.split == 'train':
                usable = usable and ex.sourceId not in quarantine and not reserved
            row = {'schema': 'ghx.stage5d-objects/1', 'id': ex.exampleId, 'sourceId': ex.sourceId,
                'officialSplit': ex.split, 'image': ex.image.model_dump(), 'sourceImageSha256': ex.metadata['sourceImageSha256'],
                'annotationSha256': ex.metadata['annotationSha256'], 'coordinateSystem': 'original F1_scaled pixels; identity',
                'license': 'CC BY-NC-SA 4.0', 'researchOnly': True, 'commercialUse': 'not_allowed',
                'eligibleClasses': {c: ex.metadata['classEligible'][c] for c in LABELS},
                'annotationIssues': {c: ex.metadata['classIssues'][c] for c in LABELS},
                'knownDuplicateFamily': ex.sourceId in quarantine, 'reserved64': ex.sourceId in selected,
                'eligibleForFutureApprovedExperiment': usable, 'trainingAuthorized': False,
                'objects': objects, 'rejectedObjects': errors, 'metadata': ex.metadata}
            stream.write(json.dumps(row, allow_nan=False, separators=(',', ':'))+'\n')
            counts[ex.split+':sources'] += 1
            for obj in objects:
                counts[ex.split+':native:'+obj['label']] += 1
                flags.update(obj['reviewFlags'])
            if not usable:
                excluded.append({'sourceId': ex.sourceId, 'split': ex.split, 'partialOrInvalid': not complete,
                                 'duplicateQuarantine': ex.split == 'train' and ex.sourceId in quarantine, 'holes': has_holes})
            else:
                source_ids[ex.split].add(ex.sourceId)
                coco = splits[ex.split]
                image_id = len(coco['images'])+1
                coco['images'].append({'id': image_id, 'file_name': ex.image.file, 'width': ex.image.width,
                                      'height': ex.image.height, 'sourceId': ex.sourceId, 'sourceImageSha256': ex.metadata['sourceImageSha256']})
                counts[ex.split+':eligibleSources'] += 1
                for obj in objects:
                    coco['annotations'].append({'id': len(coco['annotations'])+1, 'image_id': image_id,
                        'category_id': LABELS.index(obj['label'])+1, 'bbox': obj['bboxXYWH'], 'area': obj['area'], 'iscrowd': 0,
                        'segmentation': [[n for xy in p['geometry']['points'] for n in xy] for p in obj['sourceParts']],
                        'nativeId': obj['id']})
                    counts[ex.split+':eligible:'+obj['label']] += 1
            rejected.extend({'sourceId': ex.sourceId, **f} for f in errors)
            if index % 250 == 0:
                print('OBJECT EXPORT', index, flush=True)
    assert not source_ids['train'] & (source_ids['validation'] | source_ids['test'] | selected)
    assert not source_ids['train'] & quarantine
    for s, coco in splits.items():
        dump(output/(s+'.coco.json'), coco)
    summary = {'schema': 'ghx.stage5d-data-export/1', 'convertedSha256': validation['examplesSha256'],
        'counts': dict(counts), 'reviewFlags': dict(flags), 'objectRejections': rejected, 'excludedFromCoco': excluded,
        'knownDuplicateSourcesQuarantinedFromTraining': len(quarantine), 'reserved64ExcludedFromTrain': True,
        'originalPartitionsUnchanged': True, 'license': 'CC BY-NC-SA 4.0', 'commercialUse': 'not_allowed',
        'trainingPerformed': False, 'trainingAuthorized': False, 'researchOnly': True,
        'limitations': ['23 malformed-column sources remain rejected upstream; oversized supplement excluded.',
            'No verified occlusion/hinge or wall association labels. Source doors denote openings, not swing rectangles.',
            'Native records preserve partial labels; COCO includes only complete door AND window references.',
            'Known family quarantine does not certify all unknown near duplicates. No regional independent originals.'],
        'files': {p.name: sha(p) for p in output.iterdir() if p.is_file()}}
    dump(output/'summary.json', summary)
    protected()
    return summary
