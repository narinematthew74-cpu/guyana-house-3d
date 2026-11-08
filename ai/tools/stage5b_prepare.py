"""Freeze research exclusions and prepare a review-only training manifest. Never train."""
from pathlib import Path
from types import SimpleNamespace
import argparse
import hashlib
import json
import sys

AI=Path(__file__).resolve().parents[1];ROOT=AI.parent;sys.path.insert(0,str(AI))


def main(converted,output):
    import cv2
    import numpy as np
    from ghai.realworld.cubicasa import sha
    from ghai.realworld.evaluate import transform_points,truth_rasters
    from ghai.datasets.example import read_jsonl,Geom,ImageInfo
    from ghai.benchmark.manifest import assert_training_disjoint
    if output.exists():raise FileExistsError('New review-preparation version required')
    validation=json.loads((converted/'validation.json').read_text())
    if not validation['passed'] or sha(converted/'examples.jsonl')!=validation['examplesSha256']:
        raise ValueError('Validated conversion changed')
    base=Path(validation['base']);rows=validation['samples'];by_id={r['id']:r for r in rows}
    excluded=[]
    for row in rows:
        if row['split'] not in ('validation','test'):continue
        image=base/row['id']/'F1_scaled.png';info=row['images'].get('F1_scaled.png',{})
        excluded.append({'id':'cubicasa5k-'+row['id'].replace('/','-'),'dataset':'cubicasa5k','sourceGroup':row['id'],
                         'split':row['split'],'kind':'real_original','image':image.relative_to(AI/'datasets').as_posix(),
                         'imageSha256':info.get('sha256'),'annotationSha256':row.get('annotationSha256'),
                         'fingerprint':None,'rotatedImagePhashes':info.get('rotatedPhashes',[])})
    ledger={'schema':'ghx.benchmark-manifest/1','version':'stage5b-cubicasa-v1',
            'purpose':'Training exclusions only, not the legacy ResPlan benchmark runner; all official CubiCasa validation/test sources remain forbidden for training.',
            'dataset':{'id':'cubicasa5k','group':'research_only','license':'CC BY-NC-SA 4.0'},
            'examples':excluded,'syntheticDiagnostics':[],'archiveSha256':validation['archiveSha256'],
            'convertedAnnotationsSha256':validation['examplesSha256'],'trainingAuthorized':False}
    path=AI/'benchmarks/manifests/stage5b-cubicasa-v1.json'
    if path.exists():
        if json.loads(path.read_text())!=ledger:raise ValueError('Frozen CubiCasa exclusion ledger differs')
    else:path.write_text(json.dumps(ledger,indent=2),encoding='utf-8')
    # Verify exclusion machinery blocks a held-out source without reading final-test pixels.
    held=excluded[0];example=SimpleNamespace(exampleId=held['id'],dataset='cubicasa5k',sourceId=held['sourceGroup'],metadata={})
    try:assert_training_disjoint([(None,None,example)])
    except ValueError:pass
    else:raise AssertionError('Frozen original source was not excluded from training')
    candidates=[r for r in rows if r['split']=='train' and r['annotationValid'] and not r['errors']
                and all(r['classEligible'].values()) and not r.get('crossPartitionDuplicateRisk')]
    selected=[]
    for category in sorted({r['id'].split('/')[0] for r in candidates}):
        group=sorted((r['id'] for r in candidates if r['id'].startswith(category+'/')),
                     key=lambda s:hashlib.sha256(('stage5b-pilot-v1:'+s).encode()).hexdigest())
        selected.extend(group[:16])
    chosen={e.sourceId:e for e in read_jsonl(converted/'examples.jsonl') if e.sourceId in set(selected)}
    for ex in chosen.values():
        assert ex.split=='train' and ex.datasetGroup=='research_only'
        assert_training_disjoint([(Path(ex.image.file),None,ex)])
    counts={256:np.zeros(5,dtype=np.int64),512:np.zeros(5,dtype=np.int64)};lost=[]
    for ex in chosen.values():
        for size in counts:
            f=size/max(ex.image.width,ex.image.height);x=(size-ex.image.width*f)/2;y=(size-ex.image.height*f)/2
            transform=np.array([[f,0,x],[0,f,y],[0,0,1.]])
            objects=[o.model_copy(update={'geometry':Geom(kind=o.geometry.kind,points=transform_points(o.geometry.points,transform))}) for o in ex.objects]
            scaled=ex.model_copy(update={'objects':objects,'image':ImageInfo(file=ex.image.file,width=size,height=size,rendered=False)})
            masks,_=truth_rasters(scaled);mask=np.zeros((size,size),np.uint8)
            for label,n in [('room',4),('wall',1),('window',3),('door',2)]:mask[masks[label]]=n
            bins=np.bincount(mask.ravel(),minlength=5);counts[size]+=bins
            for label,n in [('wall',1),('door',2),('window',3),('room',4)]:
                if bins[n]==0:lost.append({'sourceId':ex.sourceId,'size':size,'class':label})
    previous=json.loads((ROOT/'.verification/stage4b/data-audit/data.json').read_text())
    retention=sorted(previous['training'],key=lambda r:hashlib.sha256(('stage5b-retention:'+r['id']).encode()).hexdigest())[:48]
    for row in retention:
        root=AI/'datasets/public/commercial_compatible/resplan/prepared'
        if sha(root/row['image'])!=row['imageSha256'] or sha(root/row['mask'])!=row['maskSha256']:
            raise ValueError('Prior validated retention data changed')
    output.mkdir(parents=True)
    report={'schema':'ghx.stage5b-research-preparation/1','trainingAuthorized':False,'readyForTraining':False,
            'productionPromotionAllowed':False,'researchOnly':True,'commercialUse':'not_allowed',
            'sourceExclusionLedger':path.relative_to(ROOT).as_posix(),'ledgerSha256':sha(path),
            'reservedOriginalSources':len(excluded),'canonicalPartitionsUnchanged':True,
            'strictCandidateTrainingPool':len(candidates),'selectedCubicasaTrainIds':selected,
            'selectedCubicasaImages':len(chosen),'selectedResplanRetention':retention,
            'trainingOnlyCubicasaPixelCounts':{str(k):v.tolist() for k,v in counts.items()},
            'trainingOnlyCubicasaPixelShares':{str(k):(v/max(1,v.sum())).tolist() for k,v in counts.items()},
            'thinClassLossAtCandidateInput':lost,
            'blockingReviews':['Explicit user approval of an experiment has not been given.',
                'Resolve all cross-partition duplicate/family review flags before future training.',
                'Review common wall/opening/window/Space label semantics before mixing sources.',
                'Strict complete-class selection can bias against plans without annotated objects; audit this selection bias.',
                'CubiCasa-trained candidates remain research-only and ineligible for commercial production under project policy.'],
            'noMasksPersisted':True,'noOptimizerInvoked':True}
    (output/'preparation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('selectedResplanRetention','selectedCubicasaTrainIds')},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--converted',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();main(a.converted,a.output)
