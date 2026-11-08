"""Typed, research-only architectural evidence. Not a production project schema."""
from __future__ import annotations
from typing import Literal,Any
from functools import lru_cache
import hashlib,json
import numpy as np
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from shapely.geometry import shape,mapping
from .stage5d import ROOT,read
from .stage7a_symbols import map_source

@lru_cache(maxsize=1)
def taxonomy_ids():return {c['id'] for c in read(ROOT/'ai/taxonomy/architectural-symbols.stage7a.v1.json')['categories']}

def identity(kind,source,geometry):
    return kind+'-'+hashlib.sha256(json.dumps([source,geometry],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()[:20]

class Strict(BaseModel):model_config=ConfigDict(extra='forbid')

class EvidenceGeometry(Strict):
    type:Literal['Polygon','MultiPolygon','LineString','Point']
    coordinates:list
    @field_validator('coordinates',mode='before')
    @classmethod
    def canonical_sequences(cls,value):
        def lists(v):return [lists(x) for x in v] if isinstance(v,(list,tuple)) else v
        return lists(value)
    @model_validator(mode='after')
    def finite(self):
        from shapely import get_coordinates
        p=shape(self.model_dump());coords=get_coordinates(p)
        if p.is_empty or not np.isfinite(coords).all():raise ValueError('Nonempty finite source geometry required')
        return self

class Provenance(Strict):
    kind:Literal['model','user_correction','dataset_annotation','derived_geometry']
    source_id:str
    model_sha256:str|None=None
    correction_id:str|None=None
    source_label:str|None=None
    license:str
    evidence_refs:list[str]=Field(min_length=1)

class SceneObject(Strict):
    id:str
    kind:Literal['wall','room','door','window','open_passage','stair','column','unknown']
    taxonomy_id:str
    subtype:str='unknown'
    geometry:EvidenceGeometry
    frame_id:str
    provenance:Provenance
    review_status:Literal['needs_review','approved','rejected']='needs_review'
    recognition_status:Literal['model_coarse','source_annotation','user_correction','unsupported']='unsupported'
    calibrated_confidence:None=None
    attributes:dict[str,Any]=Field(default_factory=dict)
    @field_validator('taxonomy_id')
    @classmethod
    def known_taxonomy(cls,v):
        if v not in taxonomy_ids():raise ValueError('Unknown canonical taxonomy ID')
        return v

class Relationship(Strict):
    id:str
    kind:Literal['wall_bounds_room','rooms_share_wall','door_creates_passage','window_belongs_to_wall','stair_occupies_region','room_connects_room','object_contained_in_room','opening_supported_by_wall']
    objects:list[str]=Field(min_length=2)
    frame_id:str
    provenance:Provenance
    review_status:Literal['needs_review','approved','rejected']='needs_review'
    calibrated_confidence:None=None
    evidence:dict[str,Any]=Field(default_factory=dict)

class ArchitecturalScene(Strict):
    schema_version:Literal['ghx.experimental-scene/7b.1']='ghx.experimental-scene/7b.1'
    research_only:Literal[True]=True
    training_authorized:Literal[False]=False
    taxonomy_version:Literal['7a.1']='7a.1'
    source_id:str
    image_sha256:str
    frame_id:str
    coordinate_system:Literal['original-image-pixel-centres']='original-image-pixel-centres'
    image_size:tuple[int,int]
    physical_scale_status:Literal['unknown','confirmed']='unknown'
    source_to_house:dict[str,Any]
    nodes:list[SceneObject]
    relationships:list[Relationship]=Field(default_factory=list)
    diagnostics:dict[str,Any]=Field(default_factory=dict)
    @model_validator(mode='after')
    def references(self):
        ids=[n.id for n in self.nodes];relations=[e.id for e in self.relationships]
        if len(set(ids))!=len(ids) or len(set(relations))!=len(relations):raise ValueError('Duplicate stable identity')
        if min(self.image_size)<=0:raise ValueError('Invalid image dimensions')
        for n in self.nodes+self.relationships:
            if n.frame_id!=self.frame_id:raise ValueError('Mixed coordinate frames')
        for e in self.relationships:
            if not set(e.objects)<=set(ids):raise ValueError('Dangling relationship')
        return self

def native_object(obj,*,source_id,frame_id,license):
    """Explicit annotation adapter; never used to generate predictions from test references."""
    label=obj['sourceLabel'];canonical=map_source(label)['target'];family=canonical.split('.')[0]
    kind={'opening':'door' if canonical=='opening.door_aperture' else 'window' if canonical=='opening.window_aperture' else 'open_passage',
        'wall':'wall','room':'room','open_area':'room','stair':'stair','column':'column'}.get(family,'unknown')
    g=obj['geometry'];poly={'type':'Polygon','coordinates':[g['points'],*g.get('holes',[])]}
    return SceneObject(id=identity('source',source_id,obj['id']),kind=kind,taxonomy_id=canonical,subtype=canonical.split('.')[-1],geometry=poly,
        frame_id=frame_id,recognition_status='source_annotation',provenance=Provenance(kind='dataset_annotation',source_id=source_id,
        source_label=label,license=license,evidence_refs=[source_id+'#'+obj['id']]),attributes={'nativeAttributes':obj.get('attributes',{}),
        'originalClass':obj.get('cls'),'productionRecognitionAvailable':family in ('wall','room','opening'),'annotationIsNotModelPrediction':True})
