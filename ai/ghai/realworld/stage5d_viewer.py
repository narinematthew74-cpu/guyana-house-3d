"""Offline object-level error inspection, reusing the existing HouseModel viewer."""
from collections import Counter
import copy
import os
from pathlib import Path
import shutil

import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import Polygon, box

from .stage5d import ROOT, WORK, LABELS, read, dump, protected, fresh_output, pairs
from .evaluate import native_truth, transform_points
from ..datasets.example import TrainingExample
from ..benchmark.viewer import write_viewer

COLORS = {'true-positive': '#168140', 'false-positive': '#ed2939', 'false-negative': '#00a8d2'}


def rings(draw, polygon, color, width=2):
    for p in polygon.geoms if hasattr(polygon, 'geoms') else [polygon]:
        if p.geom_type != 'Polygon':
            continue
        draw.line(list(p.exterior.coords), fill=color, width=width)
        for ring in p.interiors:
            draw.line(list(ring.coords), fill=color, width=width)


def build(output):
    protected()
    output = fresh_output(output)
    base = ROOT/'.verification/stage5c/baseline-real-v1'
    report = read(base/'results.json')
    model = copy.deepcopy(report['models'][0])
    sample_cards, object_counts, cropping, small = [], Counter(), Counter(), Counter()
    for row in model['examples']:
        source = base/row['path']
        target = output/row['path']
        target.mkdir(parents=True)
        for name in ('input.png', 'truth.png', 'prediction.png', 'difference.png', 'ground-truth.json', 'prediction.json', 'inspection.json'):
            try:
                os.link(source/name, target/name)
            except OSError:
                shutil.copy2(source/name, target/name)
        ex = TrainingExample.model_validate(read(source/'ground-truth.json'))
        pred = read(source/'prediction.json')
        with Image.open(ex.image.file) as im:
            original = im.convert('RGB').resize((ex.image.width, ex.image.height), Image.Resampling.LANCZOS)
        original.save(target/'original.png')
        overlay = original.copy()
        draw = ImageDraw.Draw(overlay)
        with np.load(source/'F1_scaled.replay.npz', allow_pickle=False) as replay:
            meta = __import__('json').loads(str(replay['meta']))
            # Crop geometry is in prepared-image pixels, before max_side resizing.
            H, W = replay['model_input'].shape
        scale = np.diag([ex.image.width/row['originalSize'][0], ex.image.height/row['originalSize'][1], 1.])
        reference_to_prepared = np.asarray(row['originalToPreparedMatrix'])@np.linalg.inv(scale)
        x, y = meta['cx'], meta['cy']
        visible = Polygon(transform_points([[x,y],[x+W,y],[x+W,y+H],[x,y+H]], np.linalg.inv(reference_to_prepared)))
        errors, types = [], set()
        confidences = {o['id']: o.get('confidence') for o in pred['objects']}
        for label in LABELS:
            scores = row['nativeInstances'][label]
            if scores is None:
                errors.append({'label': label, 'type': 'unavailable', 'reason': row['unavailableReasons'][label]})
                continue
            predictions, truth = dict(pairs(pred, label)), dict(native_truth(ex, label))
            matches = {m['truth']: m for m in scores['matches']}
            for key, poly in truth.items():
                crop_fraction = poly.intersection(visible).area/poly.area
                cropping[label+':objects'] += 1
                if crop_fraction < .999:
                    cropping[label+':partly-unseen'] += 1
                if crop_fraction < .001:
                    cropping[label+':fully-unseen'] += 1
                prepared = Polygon(transform_points(list(poly.exterior.coords) if poly.geom_type == 'Polygon' else list(poly.convex_hull.exterior.coords), reference_to_prepared))
                a,b,c,d = prepared.bounds
                thinner = min(c-a,d-b)*256/max(H,W)
                small[label+':objects'] += 1
                if thinner < 2:
                    small[label+':below2px'] += 1
                if thinner < 1:
                    small[label+':below1px'] += 1
            entries = [('false-positive', k, p, None) for k,p in predictions.items() if k in scores['falsePositiveIds']]
            entries += [('false-negative', k, p, None) for k,p in truth.items() if k in scores['missedIds']]
            entries += [('true-positive', k, truth[k], matches[k]['prediction']) for k in matches]
            for kind, key, poly, peer in entries:
                types.add(kind)
                object_counts[label+':'+kind] += 1
                rings(draw, poly, COLORS[kind], 2)
                if peer:
                    rings(draw, predictions[peer], '#ad6b00', 1)
                confidence = confidences.get(peer or key) if kind != 'false-negative' else None
                detail = {'label': label, 'type': kind, 'id': key, 'predictionId': peer,
                          'confidenceUncalibrated': confidence, 'boundsReferencePx': list(poly.bounds)}
                errors.append(detail)
                # Deterministic representative sample per style/class/error, no false confidence for truth.
                group = (row['categories']['officialStyle'], label, kind)
                if not any(c['group'] == group for c in sample_cards):
                    image = original.copy()
                    rings(ImageDraw.Draw(image), poly, COLORS[kind], 4)
                    if peer:
                        rings(ImageDraw.Draw(image), predictions[peer], '#ad6b00', 2)
                    a,b,c,d = poly.bounds
                    pad = max(35., c-a, d-b)*.6
                    bounds = (max(0,int(a-pad)), max(0,int(b-pad)), min(image.width,int(c+pad)), min(image.height,int(d+pad)))
                    crop = image.crop(bounds)
                    card = Image.new('RGB', (420,320), 'white')
                    crop.thumbnail((410,260))
                    card.paste(crop, (5,55))
                    text = ImageDraw.Draw(card)
                    text.text((5,3), row['sourceId']+' '+label+' '+kind, fill='black')
                    text.text((5,20), key, fill='black')
                    text.text((5,36), 'Confidence: '+str(confidence)+' (uncalibrated)', fill='black')
                    sample_cards.append({'group': group, 'image': card, 'case': row['id'], **detail})
        overlay.save(target/'objects.png')
        row['objectErrors'] = errors
        row['failureTypes'] = sorted(types)
        row['objectDiagnosticNote'] = 'Green source TP / amber matched prediction; cyan missing source; red unmatched prediction. No score for unavailable classes.'
        dump(target/'object-errors.json', {'errors': errors, 'sourceId': row['sourceId']})
    for label in LABELS:
        cards = [c for c in sample_cards if c['label'] == label]
        sheet = Image.new('RGB', (1260, 320*((len(cards)+2)//3)), 'white')
        for i, card in enumerate(cards):
            sheet.paste(card['image'], ((i%3)*420,(i//3)*320))
        sheet.save(output/(label+'-representatives.jpg'), quality=95)
    result = {**report, 'models': [model], 'researchOnly': True}
    dump(output/'results.json', result)
    write_viewer(output, result)
    page = output/'index.html'
    html = page.read_text(encoding='utf-8')
    html = html.replace('<label>Checkpoint', '<label>Style <select id="style"><option value="">All styles</option>'+''.join('<option>'+s+'</option>' for s in sorted(model['categories']))+'</select></label><label>Failure <select id="failure"><option value="">All types</option><option>true-positive</option><option>false-positive</option><option>false-negative</option></select></label><label>Object <select id="label"><option value="">Doors and windows</option><option>door</option><option>window</option></select></label><label>Checkpoint')
    html = html.replace('rows=[...m.examples];', "rows=m.examples.filter(r=>(!$('style').value||r.categories.officialStyle===$('style').value)&&r.objectErrors.some(e=>(!$('failure').value||e.type===$('failure').value)&&(!$('label').value||e.label===$('label').value)));")
    html = html.replace('if(!r)return;', "if(!r){$('panels').replaceChildren();$('details').textContent='No matching examples';house=null;draw();return;}")
    html = html.replace("['Original rendered drawing','input.png']", "['Original drawing (display resize; original bytes preserved)','original.png']")
    html = html.replace("['Pixel recognition differences','difference.png']", "['Pixel recognition differences','difference.png'],['Object errors: green TP, amber predicted TP, cyan FN, red FP','objects.png']")
    html = html.replace("$('model').onchange=populate;", "$('style').onchange=populate;$('failure').onchange=populate;$('label').onchange=populate;$('model').onchange=populate;")
    html = html.replace('w.height||house.wallHeight||2.7', 'w.height||house.defaults?.wallHeight||2.7')
    html = html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.', 'CubiCasa5K / Kalervo et al. / CC BY-NC-SA 4.0. Noncommercial research only. Partial classes withheld. Source openings are wall apertures, not complete door-swing symbols.')
    html = html.replace('Not original scans or Guyanese drawings.', 'No permissioned Guyanese/Caribbean original-drawing cohort. Physical scale is illustrative.')
    html = html.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics', 'frozen original test drawings; filter ${$(\'style\').value||\'all styles\'}')
    html = html.replace('Softmax confidence is uncalibrated.', 'Softmax and rule scores are uncalibrated; absent truth scores stay null. The object error list and final geometry are below.')
    page.write_text(html, encoding='utf-8')
    summary = {'cases': len(model['examples']), 'counts': dict(object_counts), 'cropping': dict(cropping),
               'input256ProjectedThinnerBoxDimension': dict(small),
               'representatives': [{k:v for k,v in c.items() if k != 'image'} for c in sample_cards],
               'researchOnly': True, 'trainingPerformed': False, 'productionChanged': False}
    dump(output/'summary.json', summary)
    protected()
    return summary
