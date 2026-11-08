"""Research-only semantic instances, independent floor surfaces and evidence ledger.

No inference, production-schema mutation, reference annotations or physical area gate.
"""
from typing import Literal
import copy,time
from pydantic import Field,model_validator
from shapely.geometry import shape,mapping,Polygon
from shapely import union_all
from .stage7b_scene import Strict,EvidenceGeometry,Provenance,identity
from .stage7a_evaluation import source_rooms

class SpatialEntity(Strict):
    id:str
    kind:Literal['ArchitecturalRoom','ArchitecturalSpace','RoomCandidate']
    geometry:EvidenceGeometry
    source_candidate_ids:list[str]
    provenance:Provenance
    frame_id:str
    status:Literal['proposed','confirmed','rejected','review']='proposed'
    name:str='Unreviewed room'
    history:list[dict]=Field(default_factory=list)
    evidence:dict=Field(default_factory=dict)

class FloorSurface(Strict):
    id:str
    owner_id:str
    geometry:EvidenceGeometry
    frame_id:str
    role:Literal['render-surface-not-room']='render-surface-not-room'

class InstanceDocument(Strict):
    schema_version:Literal['ghx.room-instances/7c.1']='ghx.room-instances/7c.1'
    research_only:Literal[True]=True
    source_id:str
    image_sha256:str
    frame_id:str
    entities:list[SpatialEntity]
    surfaces:list[FloorSurface]
    candidates:list[SpatialEntity]
    structural_house:dict
    context:dict
    ledger:list[dict]
    diagnostics:dict
    @model_validator(mode='after')
    def consistent(self):
        ids=[e.id for e in self.entities];cids=[e.id for e in self.candidates];sids=[s.id for s in self.surfaces]
        if len(set(ids+cids+sids))!=len(ids+cids+sids):raise ValueError('Duplicate identity')
        owners={e.id:e for e in self.entities}
        for item in [*self.entities,*self.candidates,*self.surfaces]:
            if item.frame_id!=self.frame_id:raise ValueError('Mixed coordinate frame')
        for s in self.surfaces:
            if s.owner_id not in owners or owners[s.owner_id].status in ('rejected','review'):raise ValueError('Invalid surface owner')
            p=shape(s.geometry.model_dump());parent=shape(owners[s.owner_id].geometry.model_dump())
            if not p.is_valid or not parent.covers(p):raise ValueError('Surface outside owner or invalid')
        for e in self.entities:
            if e.status not in ('rejected','review'):
                faces=[shape(s.geometry.model_dump()) for s in self.surfaces if s.owner_id==e.id]
                g=shape(e.geometry.model_dump())
                if not g.is_valid or union_all(faces).symmetric_difference(g).area>max(1e-8,g.area*1e-10):raise ValueError('Floor/owner mismatch')
        return self

def surfaces_for(entity):
    if entity.status in ('rejected','review'):return []
    p=shape(entity.geometry.model_dump())
    if not p.is_valid or p.is_empty:raise ValueError('Invalid room geometry retained for review only')
    return [FloorSurface(id=identity('surface',entity.id,mapping(g)),owner_id=entity.id,geometry=mapping(g),frame_id=entity.frame_id)
            for g in ([p] if p.geom_type=='Polygon' else p.geoms)]

def reconstruct_instances(scene,baseline,*,minimum_support=0.,split_by_existing_walls=False):
    """Baseline lineage consolidates components; all other candidates stay reviewable.

    A room is a proposed instance, never human-confirmed automatically. Splits subtract
    only existing wall bands and never insert a wall or assume open-plan intent.
    """
    tick=time.perf_counter();nodes=[n for n in scene.nodes if n.kind=='room'];frame=scene.frame_id
    base=[(k,Polygon(points)) for k,points in source_rooms(baseline)]
    assignments={k:[] for k,_ in base};candidates=[];ledger=[];entities=[]
    for n in nodes:
        g=shape(n.geometry.model_dump());matches=sorted([(g.intersection(p).area/max(g.area,1e-12),k) for k,p in base if g.is_valid and p.is_valid and g.intersects(p)],reverse=True)
        parent=matches[0][1] if matches and matches[0][0]>=.5 else None
        ambiguous=len(matches)>1 and matches[1][0]>=.5
        if parent and not ambiguous:assignments[parent].append(n)
        why='baseline-room-lineage' if parent and not ambiguous else 'ambiguous-parent' if ambiguous else 'no-surviving-baseline-room'
        c=SpatialEntity(id=n.id,kind='RoomCandidate',geometry=n.geometry,source_candidate_ids=[n.id],provenance=n.provenance,frame_id=frame,status='review',
            evidence={**n.attributes,'parentRoomId':parent,'assignmentReason':why,'confidenceMeaning':'Wall/ink evidence are uncalibrated; not room probabilities.'})
        candidates.append(c)
        ledger.append({'candidateId':n.id,'origin':'B raw room segmentation -> baseline 3x3 opening -> connected component -> exact pixel polygon',
            'component':n.attributes.get('sourceComponent'),'baselineAnnotationIds':n.attributes.get('baselineObjectIds',[]),
            'baselineHouseRoomId':parent,'reason':why,'holes':n.attributes.get('holeCount'),
            'sourceGeometryRetained':True,'renderingCreatesRooms':False})
    walls=union_all([shape(n.geometry.model_dump()) for n in scene.nodes if n.kind=='wall'])
    split_diagnostics=[]
    for key,original in base:
        members=assignments[key]
        # No raster component becomes an independent semantic room automatically.
        g=union_all([shape(n.geometry.model_dump()) for n in members]) if members else original
        support=min([n.attributes.get('wallBoundarySupport',0) for n in members],default=0.)
        status='proposed' if g.is_valid and support>=minimum_support else 'review'
        prov=members[0].provenance if members else next(n.provenance for n in scene.nodes)
        eid=identity('room-instance',scene.source_id,key)
        evidence={'baselineHouseRoomId':key,'candidateCount':len(members),'wallBoundarySupport':support,'supportThreshold':minimum_support,
            'fallbackToOriginalBaseline':not bool(members),'semanticEnclosure':'unknown','physicalScaleGateApplied':False}
        cut=g.difference(walls) if g.is_valid else g
        parts=list(cut.geoms) if cut.geom_type=='MultiPolygon' else [cut]
        parts=[p for p in parts if p.geom_type=='Polygon' and not p.is_empty]
        split_diagnostics.append({'roomId':eid,'existingWallSeparatedParts':len(parts),'removedWallOverlapArea':g.area-cut.area,
            'newPhysicalWalls':0,'openPlanIntent':'unknown','automaticSplit':split_by_existing_walls and len(parts)>1})
        geometries=parts if split_by_existing_walls and len(parts)>1 else [g]
        for i,geom in enumerate(geometries):
            ent=SpatialEntity(id=eid if len(geometries)==1 else identity('wall-evidence-split',eid,i),kind='ArchitecturalRoom',geometry=mapping(geom),
                source_candidate_ids=[n.id for n in members],provenance=prov,frame_id=frame,status=status,
                evidence={**evidence,'existingWallSplit':len(geometries)>1})
            entities.append(ent)
    surfaces=[s for e in entities for s in surfaces_for(e)]
    return InstanceDocument(source_id=scene.source_id,image_sha256=scene.image_sha256,frame_id=frame,entities=entities,surfaces=surfaces,candidates=candidates,
        structural_house=copy.deepcopy(baseline['house']),context=copy.deepcopy(baseline['context']),ledger=ledger,
        diagnostics={'seconds':time.perf_counter()-tick,'semanticRoomCount':sum(e.kind=='ArchitecturalRoom' and e.status=='proposed' for e in entities),
            'surfaceCount':len(surfaces),'candidateCount':len(candidates),'splitDiagnostics':split_diagnostics,'calibratedRoomConfidence':None,
            'wallAndOpeningGeometryUnchanged':True,'productionHouseNotWritten':True,'unknownHoles':'Preserved as prediction evidence; not certified physical voids.'})

def evaluation_regions(document):
    return [(e.id,shape(e.geometry.model_dump())) for e in document.entities if e.kind in ('ArchitecturalRoom','ArchitecturalSpace') and e.status not in ('rejected','review')]
