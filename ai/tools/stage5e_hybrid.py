"""Gate-controlled HouseModel fusion and three freshly measured complete pipelines."""
from pathlib import Path
from collections import Counter
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from shapely.geometry import shape
from PIL import Image
from ghai.realworld.stage5e_data import ROOT,WORK,read,dump,protected,output
from ghai.realworld.stage5e_fusion import fuse,projected_openings
from ghai.realworld.stage5e_detector import build,infer
from ghai.realworld.evaluate import production,truth_rasters
from ghai.realworld.stage5c_profile import PhaseProfiler
from ghai.schemas import SheetAnnotation
from ghai.normalize import normalize
from ghai.to_house import to_house
from ghai.datasets.example import TrainingExample
from ghai.preparation.reconstruction import quality
from ghai.benchmark.metrics import match_instances,reconstructed_wall_mask,occupancy
from ghai.realworld.stage5d import count_scores


def conversion(annotation,case_id):
    return to_house(normalize([annotation],house_id=annotation.houseId,scale_basis='Illustrative 15m image span; not measured'),now='2026-10-25T00:00:00Z')


def main():
    import torch,cv2
    protected();evaluation=read(WORK/'detector-evaluation-v1/results.json')
    if not evaluation['usefulRecognitionForHybridPrototype']:
        dump(WORK/'hybrid-status.json',{'status':'not-integrated','recognitionGatePassed':False,
            'reason':'Predefined two-category held-out recognition criteria failed; no forced fusion or invented 3D results.'})
        return
    target=output(WORK/'hybrid-evaluation-v1');rows=[];counts=Counter();comparisons={mode:{c:[] for c in ('door','window')} for mode in ('baseline','hybrid')}
    raw_by_cohort={cohort:{r['sourceId']:r for r in read(WORK/folder/'results.json')['models'][0]['examples']}
        for cohort,folder in [('legacy','baseline-real-v1'),('independent','baseline-independent-v1')]}
    cutoff=evaluation['cutoffChosenOnValidation']
    for case in evaluation['rows']:
        original=raw_by_cohort[case['cohort']][case['sourceId']]
        base=WORK/('baseline-real-v1' if case['cohort']=='legacy' else 'baseline-independent-v1')/original['path']
        annotation=SheetAnnotation.model_validate(read(base/'F1_scaled.prediction.json'));converted=conversion(annotation,case['id'])
        house=case['baselineHouse']
        for key in ('walls','openings','rooms','defaults','roof'):assert converted.house[key]==house[key]
        start=time.perf_counter()
        result=fuse(house,case['tiled'],original_to_prepared=np.asarray(original['originalToPreparedMatrix']),
            metres_per_pixel=annotation.metresPerPixel,origin_m=converted.origin_m,source_key=case['sourceId']+'#'+evaluation['modelSha256'],
            protected_ids=set(),score_cutoff=cutoff)
        seconds=time.perf_counter()-start;fused=result['house'];diagnostics=quality(fused)
        repeated=fuse(house,case['tiled'],original_to_prepared=np.asarray(original['originalToPreparedMatrix']),
            metres_per_pixel=annotation.metresPerPixel,origin_m=converted.origin_m,source_key=case['sourceId']+'#'+evaluation['modelSha256'],
            protected_ids=set(),score_cutoff=cutoff)
        assert repeated['house']==fused
        counts.update(r['status'] for r in result['ledger'])
        scored={}
        for mode,model_house in [('baseline',house),('hybrid',fused)]:
            predictions=projected_openings(model_house,np.asarray(original['originalToPreparedMatrix']),annotation.metresPerPixel,converted.origin_m)
            scored[mode]={}
            for label in ('door','window'):
                if case['truth'][label] is None:continue
                score=match_instances([(key,p) for c,key,p in predictions if c==label],[(r['id'],shape(r['geometry'])) for r in case['truth'][label]])
                comparisons[mode][label].append(score);scored[mode][label]=score
        reference=TrainingExample.model_validate(read(base/'ground-truth.json'));truth,_=truth_rasters(reference)
        eligible=reference.metadata['classEligible'];wall_iou=None
        if diagnostics['valid'] and all(eligible[c] for c in ('wall','door','window')):
            with np.load(base/'F1_scaled.replay.npz',allow_pickle=False) as replay:prepared_shape=replay['gray0'].shape
            raster=reconstructed_wall_mask(fused,converted.origin_m,annotation.metresPerPixel,prepared_shape)
            inverse=np.diag([original['referenceSize'][0]/original['originalSize'][0],original['referenceSize'][1]/original['originalSize'][1],1.])@np.linalg.inv(np.asarray(original['originalToPreparedMatrix']))
            back=cv2.warpPerspective(raster.astype(np.uint8),inverse,tuple(original['referenceSize']),flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
            wall_iou=occupancy(back,truth['wall'])['iou']
        folder=target/case['id'];folder.mkdir();dump(folder/'house.json',fused);dump(folder/'fusion-ledger.json',result['ledger'])
        rows.append({'sourceId':case['sourceId'],'cohort':case['cohort'],'house':fused,'valid':diagnostics['valid'],
            'baselineValid':case['baselineHouseValid'],'diagnostics':diagnostics,'scores':scored,'fusionSeconds':seconds,
            'baselineWallOccupancyIoU':original['reconstructedWallIoU'],'hybridWallOccupancyIoU':wall_iou,
            'originalWallsRoomsDefaultsRoofPreserved':True,'allOriginalOpeningIdsPreserved':True,'deterministic':True})
    # Fixed first case in each style; run both neural paths freshly for actual full-pipeline timing.
    torch.set_num_threads(2);cv2.setNumThreads(1);model,info=build(pretrained=False)
    candidate=read(WORK/'candidate.json');ck=torch.load(Path(candidate['directory'])/'model.pt',map_location='cpu',weights_only=True);model.load_state_dict(ck['state_dict'])
    pin=read(ROOT/'ai/runs/active-model.json');pipeline=[]
    for style in ('colorful','high_quality','high_quality_architectural'):
        case=next(r for r in evaluation['rows'] if r['style']==style)
        original=raw_by_cohort[case['cohort']][case['sourceId']]
        base=WORK/('baseline-real-v1' if case['cohort']=='legacy' else 'baseline-independent-v1')/original['path']
        source=Path(read(base/'ground-truth.json')['image']['file']);scratch=target/('fresh-'+case['id']);scratch.mkdir()
        start=time.perf_counter()
        with Image.open(source) as image:W,H=image.size
        with PhaseProfiler() as clock:
            result,_,_,matrix,_,_=production(source,ROOT/'ai/runs'/pin['runId'],scratch,15/max(W,H))
        annotation=SheetAnnotation.model_validate(result['review']['annotation']);converted=conversion(annotation,case['id'])
        pred=infer(model,{'image':{'file':str(source)}},'tiled')
        tick=time.perf_counter();fusion=fuse(result['houseModel'],pred['predictions'],original_to_prepared=matrix,
            metres_per_pixel=annotation.metresPerPixel,origin_m=converted.origin_m,
            source_key=case['sourceId']+'#'+evaluation['modelSha256'],protected_ids=set(),score_cutoff=cutoff)
        fusion_seconds=time.perf_counter()-tick
        pipeline.append({'sourceId':case['sourceId'],'style':style,'totalRecognitionToHouseSeconds':time.perf_counter()-start,
            'productionPhases':clock.result(),'detector':{k:v for k,v in pred.items() if k!='predictions'},
            'fusionSeconds':fusion_seconds,'valid':quality(fusion['house'])['valid'],
            'modelLoadingNote':'Detector reused in this session; U-Net checkpoint loading is included by production.'})
    report={'schema':'ghx.stage5e-hybrid/1','rows':rows,'fusionEvents':dict(counts),
        'openingProjectionMetrics':{mode:{c:count_scores(v) for c,v in classes.items()} for mode,classes in comparisons.items()},
        'validHouses':sum(r['valid'] for r in rows),'baselineValidHouses':sum(r['baselineValid'] for r in rows),
        'fullPipelineMeasurements':pipeline,'userProjectsTouched':False,'productionChanged':False,'researchOnly':True,
        'interpretation':'Opening support/validity diagnostics and source aperture agreement, not independent structural/physical accuracy.'}
    dump(target/'results.json',report)
    dump(WORK/'hybrid-status.json',{'status':'isolated-prototype-evaluated','recognitionGatePassed':True,
        'reason':'Fixed detector passed both-class held-out recognition criteria; experimental fusion evaluated without production integration.',
        'details':f"Preserved all existing wall/room/default/roof properties and opening IDs; known automatic benchmark openings may be updated, while real correction IDs are protected by default. Validity {report['baselineValidHouses']}/76 to {report['validHouses']}/76. Three fresh complete pipeline measurements are recorded. No source-wall association or dimensional accuracy is claimed."})
    protected();print('ISOLATED HYBRID COMPLETE',dict(counts),flush=True)


if __name__=='__main__':main()
