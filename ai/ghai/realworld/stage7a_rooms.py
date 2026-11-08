"""Isolated room evidence discovery. No model, project, training or production hooks."""
import copy
import hashlib
import json
import cv2
import numpy as np
from shapely.geometry import Polygon
from ..nn.extract import wall_thickness_px

POLICY = {'version':'stage7a-room-v1','boundaryKernel':3,'minimumCandidatePixels':16,
          'maximumSourcePixels':12000000,'automaticApplication':False}

def components(mask):
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=4)
    return labels, stats[1:], n-1

def discover(probabilities):
    """Split only on local predicted structural support; retain holes and review reasons.

    Closing may bridge a one-pixel evidence gap, not a physical wall proposal.
    No source-ink or expected-room-count rule is used. Unknown boundaries stay unknown.
    """
    p=np.asarray(probabilities)
    if p.ndim!=3 or p.shape[2]!=5 or not p.shape[0] or not p.shape[1] or p.shape[0]*p.shape[1]>POLICY['maximumSourcePixels']:
        raise ValueError('Expected bounded H x W x 5 probability field')
    if not np.isfinite(p).all() or np.any(p<0) or np.any(p>1) or not np.allclose(p.sum(-1),1,atol=1e-4):
        raise ValueError('Invalid probabilities')
    cls=p.argmax(-1);room=cls==4;wall=cls==1
    t=max(2.,wall_thickness_px(wall) or 3.)
    opened=cv2.morphologyEx(room.astype(np.uint8),cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    _,stats,old_count=components(opened)
    # Constant source-pixel kernel is deliberately small; scale variants are tested, not tuned on test labels.
    structural=np.isin(cls,[1,2,3]).astype(np.uint8)
    barrier=cv2.morphologyEx(structural,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    barrier=cv2.dilate(barrier,np.ones((3,3),np.uint8))
    separated=opened & (barrier==0)
    labels,newstats,count=components(separated);candidates=[];rejected=[]
    for i,(x,y,w,h,area) in enumerate(newstats,1):
        if area<POLICY['minimumCandidatePixels']:
            rejected.append({'component':i,'reason':'below-review-area-floor','pixels':int(area)});continue
        tile=np.pad((labels[y:y+h,x:x+w]==i).astype(np.uint8),1)
        contours,hierarchy=cv2.findContours(tile,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE,offset=(int(x)-1,int(y)-1))
        if hierarchy is None:continue
        for j,c in enumerate(contours):
            if hierarchy[0,j,3]!=-1:continue
            outer=c.reshape(-1,2).tolist();holes=[];child=hierarchy[0,j,2]
            while child!=-1:
                holes.append(contours[child].reshape(-1,2).tolist());child=hierarchy[0,child,0]
            if len(outer)<3:rejected.append({'component':i,'reason':'degenerate-contour'});continue
            poly=Polygon(outer,holes);reason=[]
            if not poly.is_valid or poly.area<=0:reason.append('invalid-polygon-no-repair')
            if holes:reason.append('room-holes-not-supported-by-HouseModel')
            if area<max(50.,8*t*t):reason.append('below-legacy-extraction-area-threshold')
            if x==0 or y==0 or x+w==p.shape[1] or y+h==p.shape[0]:reason.append('touches-source-edge')
            identity=hashlib.sha256(json.dumps([outer,holes],separators=(',',':')).encode()).hexdigest()[:16]
            candidates.append({'id':'room-evidence-'+identity,'category':'room','subtype':'unknown',
                'geometry':{'type':'polygon','points':outer,'holes':holes},'pixels':int(area),
                'confidence':None,'score':float(p[...,4][labels==i].mean()),'scoreMeaning':'uncalibrated-mean-room-softmax',
                'reviewStatus':'needs_review','reviewReasons':reason,'representable':poly.is_valid and poly.area>0 and not holes})
    return {'policy':POLICY,'candidates':candidates,'rejected':rejected,'diagnostics':{
        'rawRoomPixels':int(room.sum()),'rawRoomComponents':components(room)[2],
        'morphologyPixelsRemoved':int(room.sum()-opened.sum()),'openedComponents':old_count,
        'legacyMinimumPixels':max(50.,8*t*t),'legacyAreaEligibleComponents':int(sum(s[4]>=max(50.,8*t*t) for s in stats)),
        'separatedComponents':count,'barrierRemovedRoomPixels':int(opened.sum()-separated.sum()),
        'addedBarrierPixels':int(((barrier>0)&(structural==0)).sum()),'wallThicknessPixels':t},
        'sourcePixels':int(cls.size),'trainingAllowed':False,'automaticApplication':False}

def project_rooms(house,context,evidence,*,automatic=False):
    """Private display copy. Never infer walls or edit a correction-bearing project."""
    if not automatic:raise ValueError('Explicit disposable automatic benchmark copy required')
    if house.get('upperFloors'):raise ValueError('Single registered floor only')
    mpp=context['mpp'];origin=np.asarray(context['origin'],float)
    if not np.isfinite(mpp) or mpp<=0 or origin.shape!=(2,) or not np.isfinite(origin).all():raise ValueError('Invalid registration')
    result=copy.deepcopy(house);result['rooms']=[];withheld=[]
    for c in evidence['candidates']:
        if not c['representable']:withheld.append(c['id']);continue
        points=(np.asarray(c['geometry']['points'])*mpp-origin).tolist()
        result['rooms'].append({'id':c['id'],'name':'Unreviewed room','polygon':points})
    return {'house':result,'withheldIds':withheld,'originalRooms':copy.deepcopy(house['rooms']),
            'note':'Research candidate; positive-area small rooms retained. Scale, walls, openings and all other properties unchanged.'}

def trace_annotation(annotation,house=None):
    from ..normalize import normalize
    plan=normalize([annotation],house_id=annotation.houseId)
    rooms=[o for o in annotation.objects if o.label=='room']
    return {'extractedRooms':len(rooms),'normalizedRooms':len(plan.rooms),
        'reconstructedRooms':None if house is None else len(house['rooms']),
        'sourceAreasPixels':{o.id:Polygon(o.geometry.points).area for o in rooms},
        'belowReconstructionHalfSquareMetre':[o.id for o in rooms if annotation.metresPerPixel and Polygon(o.geometry.points).area*annotation.metresPerPixel**2<.5],
        'scaleMetresPerPixel':annotation.metresPerPixel,'physicalScaleVerified':False,
        'extractionWarnings':annotation.warnings}
