"""Three validation-only float32 controls; unchanged production pipeline, no training."""
from pathlib import Path
import json
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5d import ROOT, WORK, CONVERTED, read, dump, sha, protected, fresh_output


def main():
    import cv2
    import torch
    from ghai.nn import infer
    from ghai.realworld.evaluate import production, transform_points, native_truth, truth_rasters
    from ghai.realworld.stage5c_profile import PhaseProfiler
    from ghai.datasets.example import read_jsonl, Geom, ImageInfo
    from ghai.benchmark.metrics import match_instances
    from ghai.pilots.runtime import resources
    from shapely.geometry import box
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    protected()
    output = fresh_output(WORK/'profile-v1')
    proposal = read(ROOT/'ai/experiments/stage5b/partition-proposal-v1.json')
    wanted = {min(r['sourceId'] for r in proposal['cubicasaMonitoring'] if r['sourceId'].startswith(style+'/'))
              for style in ('colorful', 'high_quality', 'high_quality_architectural')}
    examples = [e for e in read_jsonl(CONVERTED/'examples.jsonl') if e.sourceId in wanted]
    assert len(examples) == 3 and all(e.split == 'validation' for e in examples)
    pin = read(ROOT/'ai/runs/active-model.json')
    run = ROOT/'ai/runs'/pin['runId']
    assert sha(run/'model.pt') == pin['sha256']
    rows = []
    start = time.perf_counter()
    for ex in sorted(examples, key=lambda e: e.sourceId):
        if time.perf_counter()-start > 600 or resources()['rssBytes'] > 3*1024**3:
            raise RuntimeError('Validation probe resource bound reached')
        assert sha(ex.image.file) == ex.metadata['sourceImageSha256']
        folder = output/ex.exampleId
        folder.mkdir()
        original = infer.small_probs
        captured = {}
        def capture(*args, **kwargs):
            result = original(*args, **kwargs)
            captured['small'] = result.copy()
            return result
        infer.small_probs = capture
        try:
            with PhaseProfiler() as clock:
                result, pred, seen, matrix, prepared_shape, meta = production(ex.image.file, run, folder, 15/max(ex.image.width, ex.image.height))
        finally:
            infer.small_probs = original
        factor = min(1., 1024/max(ex.image.width, ex.image.height))
        w, h = round(ex.image.width*factor), round(ex.image.height*factor)
        scale = np.diag([w/ex.image.width, h/ex.image.height, 1.])
        reference = ex.model_copy(update={'image': ImageInfo(file=ex.image.file, width=w, height=h, rendered=False),
            'objects': [o.model_copy(update={'geometry': Geom(kind=o.geometry.kind, points=transform_points(o.geometry.points, scale),
                holes=[transform_points(r, scale) for r in o.geometry.holes])}) for o in ex.objects]})
        truth, _ = truth_rasters(reference)
        inverse = scale@np.linalg.inv(matrix)
        restored = cv2.warpPerspective(pred, inverse, (w,h), flags=cv2.INTER_NEAREST, borderValue=0)
        controls = {}
        H, W = captured['small'].shape[:2]
        with np.load(folder/'F1_scaled.replay.npz', allow_pickle=False) as replay:
            local_h, local_w = replay['gray'].shape
        probs = infer.probs_from_small(captured['small'], local_h, local_w)
        for label, n in [('door',2), ('window',3)]:
            if not ex.metadata['classEligible'][label]:
                controls[label] = None
                continue
            gt = truth[label]
            def scores(binary):
                tp = int((binary & gt).sum());fp = int((binary & ~gt).sum());fn = int((~binary & gt).sum())
                return {'tp':tp,'fp':fp,'fn':fn,'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None}
            # Binary score-channel controls: alternative diagnostic masks, NOT production recommendations.
            thresholds = {}
            for threshold in (.2,.35,.5):
                binary = (probs[...,n] >= threshold).astype(np.uint8)
                prepared = np.zeros(prepared_shape, np.uint8)
                # Use the unchanged mapping used by inference, including fit/offset.
                prob_labels = np.zeros((*probs.shape[:2],5), np.float32)
                prob_labels[...,0] = 1-binary
                prob_labels[...,n] = binary
                from ghai.nn.infer import predict_full_mask
                mapped = predict_full_mask(prob_labels, meta['f'], (meta['cx'], meta['cy']), prepared_shape)
                back = cv2.warpPerspective(mapped, inverse, (w,h), flags=cv2.INTER_NEAREST, borderValue=0)
                thresholds[str(threshold)] = scores(back==n)
            count, labels, stats, _ = cv2.connectedComponentsWithStats((restored==n).astype(np.uint8), 8)
            components = [(str(i), box(int(s[0]),int(s[1]),int(s[0]+s[2]),int(s[1]+s[3])))
                          for i,s in enumerate(stats) if i and s[4]>=4]
            controls[label] = {'argmaxPixel': scores(restored==n), 'binaryChannelThresholds': thresholds,
                'ungatedArgmaxComponentBoxes': match_instances(components, native_truth(reference,label)),
                'note': 'Components before wall/swing gates; 4-reference-pixel noise floor. Not a trained detector or calibrated probability.'}
        rows.append({'sourceId': ex.sourceId, 'partition': ex.split, 'modelSha256': pin['sha256'],
                     'profile': clock.result(), 'controls': controls, 'inputDtype': str(captured['small'].dtype),
                     'over180SecondReference': clock.total>180})
        print('PROFILE', ex.sourceId, round(clock.total,3), flush=True)
        dump(output/'results.json', {'rows':rows,'trainingPerformed':False,'productionChanged':False,
             'httpDeadlineEnforced':False,'detectorLatencyMeasured':False,'hostLoadControlled':False})
    protected()


if __name__ == '__main__':
    main()
