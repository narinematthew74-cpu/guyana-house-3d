"""Independent room preservation: no Stage7A barrier splitter or model modifications."""
import copy,time
import cv2
import numpy as np
from shapely import union_all,constrained_delaunay_triangles
from shapely.geometry import Polygon,LineString,box,mapping,shape
from shapely.strtree import STRtree
from .stage7b_scene import ArchitecturalScene,SceneObject,Provenance,Relationship,identity
from .stage5e_fusion import projected_openings
from ..nn.extract import wall_thickness_px

POLICY={'version':'7b.1','newRegionWallSupport':.60,'newRegionInkSupport':.50,'inkThreshold':160,
    'projectNewSupportedRegions':False,
    'minimumArea':None,'maximumSourcePixels':12000000,'maximumRoomVertices':200000,
    'splitPolicy':'No artificial split. Preserve connected source evidence, holes and multipart geometry.',
    'projectionPolicy':'Baseline extraction lineage only. Development rejected automatic new-region projection; wall/image/topology evidence remains available for review.'}

def pixel_polygon(mask,x=0,y=0):
    """Exact union of pixel cells, not external contours that fill holes."""
    runs=[]
    for row in range(mask.shape[0]):
        edges=np.diff(np.pad(mask[row].astype(np.int8),(1,1)))
        for start,end in zip(np.where(edges==1)[0],np.where(edges==-1)[0]):
            runs.append(box(x+start-.5,y+row-.5,x+end-.5,y+row+.5))
    return union_all(runs).simplify(0,preserve_topology=True) if runs else Polygon()

def build_scene(probabilities,gray,annotation,baseline,record,model_sha,guard=None):
    begin=time.perf_counter();p=np.asarray(probabilities);gray=np.asarray(gray)
    if p.ndim!=3 or p.shape[-1]!=5 or p.shape[:2]!=gray.shape or gray.dtype!=np.uint8 or not p.shape[0] or not p.shape[1] or gray.size>POLICY['maximumSourcePixels']:raise ValueError('Bounded, registered original image and five-class probabilities required')
    if not np.isfinite(p).all() or (p<0).any() or (p>1).any() or not np.allclose(p.sum(-1),1,atol=1e-4):raise ValueError('Invalid neural probability field')
    if not np.allclose(baseline['context']['matrix'],np.eye(3)):raise ValueError('Full-source frame required; never approximate a transform')
    source=record['sourceId'];frame='source:'+record['image'].get('sha256',record.get('sourceImageSha256',source))
    provenance=Provenance(kind='model',source_id=source,model_sha256=model_sha,license=record.get('license','Unknown; no reuse permission inferred'),
        evidence_refs=['source-image:'+source,'unchanged-unet:'+model_sha])
    cls=p.argmax(-1);raw=(cls==4).astype(np.uint8)
    room=cv2.morphologyEx(raw,cv2.MORPH_OPEN,np.ones((3,3),np.uint8)) # identical baseline opening; its removed pixels are retained in raw segmentation evidence
    n,labels,stats,_=cv2.connectedComponentsWithStats(room,connectivity=4)
    structural=np.isin(cls,[1,2,3]);t=max(2.,wall_thickness_px(cls==1) or 3.)
    dist=cv2.distanceTransform((~structural).astype(np.uint8),cv2.DIST_L2,3)
    ink=cv2.dilate((gray<POLICY['inkThreshold']).astype(np.uint8),np.ones((3,3),np.uint8))
    legacy=[(o.id,Polygon(o.geometry.points)) for o in annotation.objects if o.label=='room']
    legacy=[(i,g) for i,g in legacy if g.is_valid];tree=STRtree([g for _,g in legacy]);nodes=[];rejected=[];total_vertices=0
    for label in range(1,n):
        if guard:guard()
        x,y,w,h,area=map(int,stats[label]);local=labels[y:y+h,x:x+w]==label;geom=pixel_polygon(local,x,y)
        if geom.is_empty:rejected.append({'component':label,'reason':'empty-pixel-union','pixels':area});continue
        from shapely import get_num_coordinates
        total_vertices+=int(get_num_coordinates(geom))
        if total_vertices>POLICY['maximumRoomVertices']:raise ValueError('Room geometry resource limit reached; no partial geometry returned')
        boundary=local & ~cv2.erode(np.pad(local.astype(np.uint8),1),np.ones((3,3),np.uint8))[1:-1,1:-1].astype(bool)
        wall_support=float((dist[y:y+h,x:x+w][boundary]<=t/2+1).mean())
        ink_support=float(ink[y:y+h,x:x+w][boundary].mean())
        parents=[legacy[int(j)][0] for j in tree.query(geom) if geom.is_valid and geom.intersection(legacy[int(j)][1]).area/max(geom.area,1e-12)>=.5]
        selected=bool(parents) or (POLICY['projectNewSupportedRegions'] and wall_support>=POLICY['newRegionWallSupport'] and ink_support>=POLICY['newRegionInkSupport'])
        reasons=[]
        if not geom.is_valid:reasons.append('invalid-pixel-union-retained');selected=False
        if not parents:reasons.append('not-in-baseline-extraction')
        if not selected:reasons.append('new-region-retained-for-review; automatic-projection-not-validated')
        parts=[geom] if geom.geom_type=='Polygon' else list(geom.geoms)
        holes=sum(len(q.interiors) for q in parts)
        if holes:reasons.append('holes-preserved; semantic-hole-type-unknown')
        nodes.append(SceneObject(id=identity('room',source,mapping(geom)),kind='room',taxonomy_id='room.unknown',geometry=mapping(geom),frame_id=frame,
            provenance=provenance,recognition_status='model_coarse',attributes={'selectedForDisposablePreview':selected,'baselineObjectIds':parents,
            'pixelArea':area,'physicalAreaFilteringApplied':False,'wallBoundarySupport':wall_support,'imageInkSupport':ink_support,
            'evidenceScoresAreCalibrated':False,'reviewReasons':reasons,'holeCount':holes,'partCount':len(parts),'geometryValid':geom.is_valid,
            'sourceComponent':label,'openOrEnclosed':'unknown'}))
    h=baseline['house'];ctx=baseline['context'];mpp=ctx['mpp'];origin=np.asarray(ctx['origin']);wall_ids={}
    for wall in h['walls']:
        a,b=(np.asarray(wall['start'])+origin)/mpp,(np.asarray(wall['end'])+origin)/mpp
        normal=np.array([-(b-a)[1],(b-a)[0]])/np.linalg.norm(b-a)*wall['thickness']/mpp/2
        geom=Polygon([a+normal,b+normal,b-normal,a-normal]);key='wall:'+wall['id'];wall_ids[wall['id']]=key
        nodes.append(SceneObject(id=key,kind='wall',taxonomy_id='wall.unspecified',geometry=mapping(geom),frame_id=frame,provenance=provenance,
            recognition_status='model_coarse',attributes={'houseId':wall['id'],'centreline':[a.tolist(),b.tolist()],'thicknessPx':wall['thickness']/mpp}))
    openings={o['id']:o for o in h['openings']}
    for kind,key,geom in projected_openings(h,np.eye(3),mpp,origin):
        nodes.append(SceneObject(id='opening:'+key,kind=kind,taxonomy_id='opening.'+kind+'_aperture',geometry=mapping(geom),frame_id=frame,provenance=provenance,
            recognition_status='model_coarse',attributes={'houseId':key,'supportingWallId':wall_ids[openings[key]['wallId']],'associationIsPredicted':True}))
    scene=ArchitecturalScene(source_id=source,image_sha256=record.get('sourceImageSha256','unknown'),frame_id=frame,image_size=tuple(record['size']),
        source_to_house={'metresPerPixel':mpp,'origin':ctx['origin'],'matrix':ctx['matrix']},nodes=nodes,
        diagnostics={'rawRoomComponents':int(cv2.connectedComponents(raw,connectivity=4)[0]-1),'openedComponents':n-1,
            'morphologyRemovedPixels':int(raw.sum()-room.sum()),'rawEvidenceRetained':'B-segmentation.png and neural-tiles.npz',
            'baselineExtractedRooms':len(legacy),'baselineReconstructedRooms':len(h['rooms']),'selectedRoomRegions':sum(n.attributes.get('selectedForDisposablePreview',False) for n in nodes),
            'rejected':rejected,'sourceVertices':total_vertices,'wallThicknessPx':t,'policy':POLICY,'seconds':time.perf_counter()-begin})
    return derive_relationships(scene)

def derive_relationships(scene):
    """Geometric hypotheses, never certified adjacency or invented partitions."""
    result=scene.model_copy(deep=True);by_id={n.id:n for n in scene.nodes};rooms=[n for n in scene.nodes if n.kind=='room' and n.attributes.get('selectedForDisposablePreview',True) and shape(n.geometry.model_dump()).is_valid]
    walls=[n for n in scene.nodes if n.kind=='wall'];polys={n.id:shape(n.geometry.model_dump()) for n in scene.nodes};edges={e.id:e for e in result.relationships};bounds={w.id:[] for w in walls}
    def edge(kind,ids,evidence):
        key=identity('edge',scene.source_id,[kind,ids])
        if key in edges:return
        prov=Provenance(kind='derived_geometry',source_id=scene.source_id,license=by_id[ids[0]].provenance.license,evidence_refs=ids)
        edges[key]=Relationship(id=key,kind=kind,objects=ids,frame_id=scene.frame_id,provenance=prov,evidence=evidence)
    for wall in walls:
        w=polys[wall.id];thick=wall.attributes.get('thicknessPx',2.)
        for room in rooms:
            boundary=polys[room.id].boundary;contact=boundary.intersection(w.buffer(max(1.,thick/2))).length
            if contact>=max(thick,boundary.length*.05):
                bounds[wall.id].append(room.id);edge('wall_bounds_room',[wall.id,room.id],{'contactLengthPx':contact,'heuristicHypothesis':True})
        ids=bounds[wall.id]
        if len(ids)==2:edge('rooms_share_wall',[*sorted(ids),wall.id],{'heuristicHypothesis':True})
    for obj in scene.nodes:
        support=obj.attributes.get('supportingWallId')
        if obj.kind in ('door','window','open_passage') and support in by_id:
            edge('window_belongs_to_wall' if obj.kind=='window' else 'opening_supported_by_wall',[obj.id,support],{'inheritedPredictedWallAssociation':True})
            if obj.kind!='window':
                w=by_id[support];width=w.attributes.get('thicknessPx',2.);near=[i for i in bounds[support] if polys[i].distance(polys[obj.id])<=max(2.,width)]
                if len(near)==2 and 'centreline' in w.attributes:
                    a,b=np.asarray(w.attributes['centreline']);d=b-a
                    signs=[float(d[0]*(polys[i].representative_point().y-a[1])-d[1]*(polys[i].representative_point().x-a[0])) for i in near]
                    if signs[0]*signs[1]<0:
                        edge('room_connects_room',[*sorted(near),obj.id],{'oppositeSidesOfSupportedWall':True,'heuristicHypothesis':True})
                        if obj.kind=='door':edge('door_creates_passage',[obj.id,*sorted(near)],{'heuristicHypothesis':True})
        if obj.kind in ('stair','column','unknown'):
            for room in rooms:
                if polys[room.id].covers(polys[obj.id]):edge('stair_occupies_region' if obj.kind=='stair' else 'object_contained_in_room',[obj.id,room.id],{'geometricContainmentOnly':True})
    result.relationships=list(edges.values());return ArchitecturalScene.model_validate(result.model_dump())

def project_scene(scene,house,context,*,disposable=False,protected_room_ids=()):
    """Render-copy adapter. Hole triangulation retains parent identities outside HouseModel."""
    if not disposable:raise ValueError('Explicit disposable research copy required')
    if house.get('upperFloors'):raise ValueError('Unregistered multi-level projection refused')
    if not np.allclose(context['matrix'],np.eye(3)):raise ValueError('Identity source registration required')
    mpp=context['mpp'];origin=np.asarray(context['origin'],float)
    if not np.isfinite(mpp) or mpp<=0 or origin.shape!=(2,) or not np.isfinite(origin).all():raise ValueError('Invalid source scale/origin')
    original=copy.deepcopy(house);out=copy.deepcopy(house);protected=set(protected_room_ids)
    if not protected<=set(r['id'] for r in house['rooms']):raise ValueError('Unknown protected correction identity')
    out['rooms']=[copy.deepcopy(r) for r in house['rooms'] if r['id'] in protected];groups={};ledger=[]
    keep=[Polygon((np.asarray(r['polygon'])+origin)/mpp) for r in out['rooms']]
    for n in scene.nodes:
        if n.kind!='room':continue
        geom=shape(n.geometry.model_dump());reason=None
        if n.review_status=='rejected' or not n.attributes.get('selectedForDisposablePreview',True):reason='retained-for-review'
        elif not geom.is_valid:reason='invalid-source-geometry'
        elif any(geom.intersection(p).area>0 for p in keep):reason='protected-user-correction-overlap'
        if reason:ledger.append({'id':n.id,'status':'withheld','reason':reason});continue
        parts=[geom] if geom.geom_type=='Polygon' else list(geom.geoms);faces=[]
        for p in parts:
            faces.extend(list(constrained_delaunay_triangles(p).geoms) if p.interiors else [p])
        union=union_all(faces)
        if not all(f.is_valid and geom.covers(f) for f in faces) or union.symmetric_difference(geom).area>max(1e-8,geom.area*1e-10):
            ledger.append({'id':n.id,'status':'withheld','reason':'triangulation-area-or-hole-mismatch'});continue
        groups[n.id]=[]
        for face in sorted(faces,key=lambda p:p.wkb_hex):
            key=identity('floor-part',n.id,mapping(face));points=np.asarray(face.exterior.coords[:-1])*mpp-origin
            out['rooms'].append({'id':key,'name':'Unreviewed space','polygon':points.tolist()});groups[n.id].append(key)
        ledger.append({'id':n.id,'status':'projected','parts':len(faces),'holeAreaPreserved':True})
    assert house==original
    for key in house:
        if key!='rooms':assert out[key]==house[key]
    return {'house':out,'roomGroups':groups,'ledger':ledger,'originalRooms':original['rooms'],
        'note':'Mesh parts are not separate semantic rooms. Parent IDs live in roomGroups. Existing project schema is unchanged.'}
