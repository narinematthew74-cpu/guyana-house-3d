"""Source-coordinate diagnostic scoring; never used for candidate selection."""
from collections import defaultdict
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from ..benchmark.metrics import match_instances,boundary_metrics
from .evaluate import transform_points

def source_rooms(output):
    c=output['context'];inverse=np.linalg.inv(c['matrix'])
    return [(r['id'],transform_points((np.asarray(r['polygon'])+c['origin'])/c['mpp'],inverse)) for r in output['house']['rooms']]

def truth_rooms(ex):
    groups=defaultdict(list);invalid=[]
    for o in ex.objects:
        if o.cls!='room':continue
        p=Polygon(o.geometry.points,o.geometry.holes)
        if not p.is_valid or p.area<=0:invalid.append(o.id);continue
        groups[o.attributes.get('sourceGroupKey',o.id)].append(p)
    return [(key,unary_union(parts)) for key,parts in groups.items()],invalid

def room_instances(output,ex):
    import cv2
    truth,invalid=truth_rooms(ex);predicted=[];invalid_pred=[]
    for key,points in source_rooms(output):
        p=Polygon(points)
        if p.is_valid and p.area>0:predicted.append((key,p))
        else:invalid_pred.append(key)
    if invalid:return {'eligible':False,'invalidTruth':invalid,'reason':'Do not turn invalid reference annotations into negatives'}
    scores=match_instances(predicted,truth,threshold=.5)
    scale=min(1,1024/max(ex.image.width,ex.image.height));shape=(round(ex.image.height*scale),round(ex.image.width*scale))
    def raster(items):
        mask=np.zeros(shape,np.uint8)
        for _,p in items:
            for q in ([p] if p.geom_type=='Polygon' else list(p.geoms)):
                cv2.fillPoly(mask,[np.rint(np.asarray(q.exterior.coords)*scale).astype(np.int32)],1)
                for ring in q.interiors:cv2.fillPoly(mask,[np.rint(np.asarray(ring.coords)*scale).astype(np.int32)],0)
        return mask.astype(bool)
    return {'eligible':True,'scores':scores,'predictedCount':len(predicted),'invalidPredictions':invalid_pred,'truthCount':len(truth),
        'boundary':boundary_metrics(raster(predicted),raster(truth)),
        'semantics':'Native grouped Space annotations, including outdoor spaces; not proof of enclosed physical rooms. IoU match >=0.5; source polygons/holes preserved.'}

def visualize(target,record,ex,outputs):
    from PIL import Image,ImageDraw
    original=Image.open(record['image']['file']).convert('RGB');original.thumbnail((700,700))
    sx,sy=original.width/ex.image.width,original.height/ex.image.height
    panels=[]
    def panel(title,polys,color):
        im=Image.new('RGB',(720,750),'white');im.paste(original,(10,35));d=ImageDraw.Draw(im);d.text((10,10),title,fill='black')
        for points in polys:
            pts=[(10+x*sx,35+y*sy) for x,y in points]
            if pts:d.line(pts+[pts[0]],fill=color,width=2)
        panels.append(im)
    truth,_=truth_rooms(ex);rings=[]
    for _,p in truth:
        for q in ([p] if p.geom_type=='Polygon' else list(p.geoms)):
            rings.append(list(q.exterior.coords));rings.extend(list(r.coords) for r in q.interiors)
    panel('Original drawing',[],'black');panel('Native Space references (green)',rings,'green')
    for key,out in outputs.items():panel(key+': '+{'A':'unchanged production','B':'Stage6A coverage','C':'research room discovery'}[key],[p for _,p in source_rooms(out)],{'A':'red','B':'blue','C':'purple'}[key])
    sheet=Image.new('RGB',(720*3,750*2),'#eeeeee')
    for i,p in enumerate(panels):sheet.paste(p,((i%3)*720,(i//3)*750))
    sheet.save(target/'room-comparison.jpg',quality=90)
