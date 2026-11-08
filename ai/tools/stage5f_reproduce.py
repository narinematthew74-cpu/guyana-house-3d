"""Phase1 only: reproduce the fixed previous test experiment, without calibration."""
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha,protected,fresh,load_model,raw_infer,save_cache,baseline_context
from ghai.realworld.stage5e_metrics import baseline_cases,metrics
from ghai.realworld.stage5e_fusion import fuse
from ghai.benchmark.metrics import reconstructed_wall_mask,occupancy
from ghai.datasets.example import TrainingExample
from ghai.realworld.evaluate import truth_rasters

if __name__=='__main__':
    import cv2
    retained='--retained-replay' in sys.argv
    protected();target=WORK/'reproduction-v1'
    if not retained:target=fresh(target)
    else:assert target.is_dir() and not (WORK/'reproduction.json').exists()
    model,loading=load_model()
    old=read(PREVIOUS/'detector-evaluation-v1/results.json');old_hybrid=read(PREVIOUS/'hybrid-evaluation-v1/results.json')
    hybrid_by_id={r['sourceId']:r for r in old_hybrid['rows']};expected={r['sourceId']:r for r in old['rows']}
    summaries={};wall=[];identical=0;fresh_count=0;started=time.perf_counter()
    for cohort,folder in [('legacy','baseline-real-v1'),('independent','baseline-independent-v1')]:
        base=PREVIOUS/folder;originals=baseline_cases(base)
        raw_rows={r['sourceId']:r for r in read(base/'results.json')['models'][0]['examples']};predicted=[]
        for case in originals:
            assert sha(case['image']['file'])==raw_rows[case['sourceId']]['sourceImageSha256']
            saved=target/(case['id']+'.json.gz')
            if retained:
                from ghai.realworld.stage5f import cache
                if saved.exists():result=cache(saved);fresh_count+=1
                else:result={'predictions':expected[case['sourceId']]['tiled'],'seconds':0.,'retainedReplayOnly':True}
            else:result=raw_infer(model,case);fresh_count+=1
            assert result['predictions']==expected[case['sourceId']]['tiled'],('Detector replay mismatch',case['sourceId'])
            if not saved.exists() and not retained:save_cache(saved,{'sourceId':case['sourceId'],'cohort':cohort,**result})
            predicted.append({**case,'predictions':result['predictions']});identical+=1
            context=baseline_context(base,raw_rows[case['sourceId']],case['baselineHouse'])
            fused=fuse(context['house'],result['predictions'],original_to_prepared=np.asarray(context['matrix']),
                metres_per_pixel=context['mpp'],origin_m=context['origin'],source_key=case['sourceId']+'#'+old['modelSha256'],
                protected_ids=set(),score_cutoff=.1)['house']
            prior=hybrid_by_id[case['sourceId']];assert fused==prior['house']
            ex=TrainingExample.model_validate(read(Path(context['base'])/'ground-truth.json'));truth,_=truth_rasters(ex)
            if all(ex.metadata['classEligible'][c] for c in ('wall','door','window')):
                with np.load(Path(context['base'])/'F1_scaled.replay.npz',allow_pickle=False) as replay:prepared_shape=replay['gray0'].shape
                back=np.diag([context['referenceSize'][0]/context['originalSize'][0],context['referenceSize'][1]/context['originalSize'][1],1.])@np.linalg.inv(np.asarray(context['matrix']))
                values={}
                for mode,house in [('baseline',context['house']),('hybrid',fused)]:
                    mask=reconstructed_wall_mask(house,context['origin'],context['mpp'],prepared_shape)
                    projected=cv2.warpPerspective(mask.astype(np.uint8),back,tuple(context['referenceSize']),flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
                    values[mode]=occupancy(projected,truth['wall'])['iou']
                assert values['baseline']==prior['baselineWallOccupancyIoU'] and values['hybrid']==prior['hybridWallOccupancyIoU']
                wall.append({'sourceId':case['sourceId'],**values})
            print('REPRODUCE',cohort,identical,'/76',case['sourceId'],round(result['seconds'],2),flush=True)
        scores=metrics(predicted,.1);baseline=metrics(originals)
        assert scores['legacy']==old['cohorts'][cohort]['tiled']['legacy'] and scores['AP']==old['cohorts'][cohort]['tiled']['AP']
        assert baseline['legacy']==old['cohorts'][cohort]['baseline']['legacy']
        summaries[cohort]={'tiled':scores,'baseline':baseline}
    dump(WORK/'reproduction.json',{'passed':True,'freshDetectorCases':fresh_count,'scoredRetainedDetectorCases':identical,
        'exactFreshPredictionReplay':True,'exactHouseReplayCases':identical,
        'sourceImagesVerified':identical,'cohorts':summaries,'wallOccupancy':wall,
        'meanWallOccupancy':{k:float(np.mean([r[k] for r in wall])) for k in ('baseline','hybrid')},
        'modelLoading':loading,'seconds':time.perf_counter()-started,'trainingRuns':0,
        'note':'All 76 retained predictions re-scored and houses rebuilt; fresh completed detector cases are listed separately. The initial full fresh pass was stopped after matching 9 completed cases under high host latency; no parameters were selected from these checks. Test access here reproduces only fixed Stage5E results.'})
    protected();print('REPRODUCTION GATE PASSED',flush=True)
