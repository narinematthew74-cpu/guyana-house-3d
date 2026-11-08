"""Reuse existing extraction and HouseModel with explicitly isolated wall repairs."""
import copy,time
import numpy as np
from shapely.geometry import box,mapping,Polygon
from .stage5d import read,ROOT
from .stage5g_geometry import place,proposals_from_truth,parent_walls,supports
from .stage6a_geometry import normalize_walls,precision_repair,topology
from ..nn.extract import extract
from ..normalize import normalize
from .. import to_house as engine


def source_scale(record):
    declared=record.get('declaredScale')
    if declared is not None:
        value=declared.get('metresPerPixel')
        if declared.get('status')!='confirmed' or not isinstance(value,(int,float)) or not np.isfinite(value) or value<=0:
            raise ValueError('Explicit source scale must be positive, finite and confirmed')
        return value,declared.get('basis','Confirmed source scale'),True
    return 15/max(record['size']),'Illustrative 15 m full-image span for benchmark only; physical scale unavailable',False


def annotation(probs,gray,record,experimental=False):
    tick=time.perf_counter()
    ann=extract(probs,house_id='stage6a-'+record['id'],document_id='stage6a-L0',image_file='F1_scaled.png',
        metres_per_pixel=source_scale(record)[0],gray=None if experimental else gray,
        model_meta={'model':'unchanged-production-unet','runId':read(ROOT/'ai/runs/active-model.json')['runId']})
    return ann,time.perf_counter()-tick


def reconstruct(ann,record,experimental=False):
    started=time.perf_counter();plan=normalize([ann],house_id=ann.houseId)
    originals=(engine._snap_axes,engine._join_walls,engine.MIN_WALL_M,engine._r)
    if experimental:
        # Process-local only. Existing production/native service is a separate process.
        plan=plan.model_copy(update={'doors':[],'windows':[]})
        engine._snap_axes=lambda _:None;engine._join_walls=lambda _:None;engine.MIN_WALL_M=0.;engine._r=float
    try:converted=engine.to_house(plan,now='2026-10-26T00:00:00Z')
    finally:engine._snap_axes,engine._join_walls,engine.MIN_WALL_M,engine._r=originals
    context={**record['context'],'matrix':np.eye(3).tolist(),'origin':list(converted.origin_m),
        'mpp':ann.metresPerPixel,'preparedShape':[record['size'][1],record['size'][0]],'house':converted.house}
    _,basis,confirmed=source_scale(record);context.update(scaleBasis=basis,physicalScaleConfirmed=confirmed)
    if not confirmed:converted.house['source']['assumptions'].append(basis)
    proposals=[]
    for o in ann.objects:
        if o.label not in ('door','window'):continue
        p=box(*o.geometry.points[0],*o.geometry.points[1]) if o.geometry.type=='box' else Polygon(o.geometry.points)
        proposals.append({'id':o.id,'label':o.label,'score':o.confidence,'geometry':mapping(p),'bboxXYXY':list(p.bounds)})
    ledgers=[];house=converted.house
    if experimental:
        fixed=normalize_walls(house,automatic_ids=[w['id'] for w in house['walls']]);house=fixed['house'];ledgers+=fixed['ledger']
        profile=read(ROOT/'.verification/stage5f/frozen-calibration.json')['configuration']['geometryProfile']
        openings=place(house,proposals,context,profile,mode='hard',source_key=record['sourceId']);house=openings['house'];ledgers+=openings['ledger']
    return {'house':house,'context':context,'proposals':proposals,'ledger':ledgers,'warnings':converted.warnings,
        'errors':engine.validate_house(house),'seconds':time.perf_counter()-started,'topology':topology(house)}


def ground_truth(record):
    """Normalize only representable annotated wall union, then parent-place truth."""
    h=copy.deepcopy(record['verifiedWallHouse']);h['openings']=[]
    fixed=normalize_walls(h,automatic_ids=[w['id'] for w in h['walls']]);h=fixed['house'];context=record['context'];ledger=list(fixed['ledger'])
    profile=read(ROOT/'.verification/stage5f/frozen-calibration.json')['configuration']['geometryProfile']
    # Resolve original parent provenance to one in-span canonical support per aperture.
    for p in sorted(proposals_from_truth(record['truth']),key=lambda p:p['id']):
        parents=parent_walls(p['id'],record['groundTruthWalls']['ledger'])
        if len(parents)!=1 or not parents[0]['verified']:
            ledger.append({'predictionId':p['id'],'status':'review','reason':'unrepresentable-annotation-parent'});continue
        ids=fixed['wallIdMap'][parents[0]['wallId']]
        possible=[s for s in supports(p,h['walls'],context) if s['wallId'] in ids and s['lo']>=-1e-9 and s['hi']<=s['length']+1e-9]
        if len(possible)!=1:
            ledger.append({'predictionId':p['id'],'status':'review','reason':'annotation-spans-canonical-parts'});continue
        parent={**parents[0],'wallId':possible[0]['wallId']}
        output=place(h,[p],context,profile,mode='parent',wall_ledger=[parent],source_key=record['sourceId']);h=output['house'];ledger+=output['ledger']
    fixed=precision_repair(h,automatic_opening_ids={o['id'] for o in h['openings']});h=fixed['house'];ledger+=fixed['ledger']
    return {'house':h,'context':context,'ledger':ledger,'errors':engine.validate_house(h),'topology':topology(h)}
