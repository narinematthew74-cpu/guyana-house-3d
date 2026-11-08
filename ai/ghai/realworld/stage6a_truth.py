"""Full-native-frame annotation oracle; independent of inherited crop canvases."""
import copy
import numpy as np
from shapely.geometry import shape,Polygon
from .stage5d import ROOT,read
from .stage5g_geometry import source_walls
from .stage6a_reconstruction import source_scale,ground_truth


def full_source_record(record,reference_example):
    r=copy.deepcopy(record);mpp,basis,confirmed=source_scale(r)
    context={**r['context'],'matrix':np.eye(3).tolist(),'mpp':mpp,'origin':[0.,0.],
        'preparedShape':[r['size'][1],r['size'][0]],'scaleBasis':basis,'physicalScaleConfirmed':confirmed}
    objects=[];source_attributes={o['id']:o['attributes'] for o in reference_example['objects'] if o['cls']=='wall'}
    for g in r['groundTruthWalls']['ledger']:
        p=shape(g['sourceGeometry'])
        objects.append({'id':g['sourceId'],'cls':'wall','geometry':{'points':list(p.exterior.coords),
            'holes':[list(h.coords) for h in p.interiors]},'attributes':{**source_attributes.get(g['sourceId'],{}),'sourceGroupKey':g['sourceGroupKey']}})
    wall_geometry=source_walls({'objects':objects},context,read(ROOT/'ai/experiments/stage5g/protocol-v1.json'))
    house=copy.deepcopy(r['baselineHouse']);house.update(walls=wall_geometry['walls'],openings=[],rooms=[]);review=[]
    sx=r['size'][0]/reference_example['image']['width'];sy=r['size'][1]/reference_example['image']['height']
    for obj in reference_example['objects']:
        if obj['cls']!='room':continue
        g=obj['geometry'];p=Polygon(g['points'],g.get('holes',[]))
        if not p.is_valid or g.get('holes'):
            review.append({'sourceId':obj['id'],'reason':'invalid-or-holed-room-cannot-be-represented-without-invention'});continue
        points=np.asarray(g['points'])*[sx*mpp,sy*mpp]
        if np.array_equal(points[0],points[-1]):points=points[:-1]
        house['rooms'].append({'id':'source-room-'+obj['id'],'name':obj['attributes'].get('sourceRoomName') or 'Annotated room',
            'polygon':points.tolist()})
    r.update(context=context,groundTruthWalls=wall_geometry,verifiedWallHouse=house)
    return r,review


def reconstruct_truth(record):
    reference=read(record['context']['base']+'/ground-truth.json');r,review=full_source_record(record,reference)
    result=ground_truth(r);result['ledger']+=review;result['sourceWallCoverage']=r['groundTruthWalls']
    result['oraclePrivileges']='Exact annotated wall bands, original source frame, annotated representable room polygons and source-parent openings; assumed heights/roof/scale remain unverified.'
    return result
