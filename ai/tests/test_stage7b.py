import copy
import numpy as np
import pytest
from shapely.geometry import Polygon,MultiPolygon,box,mapping,shape
from shapely.ops import unary_union
from ghai.realworld.stage7b_scene import ArchitecturalScene,SceneObject,Provenance,Relationship,native_object,identity
from ghai.realworld.stage7b_topology import pixel_polygon,derive_relationships,project_scene,build_scene

def node(key,kind,geom,**attributes):
    category={'room':'room.unknown','wall':'wall.unspecified','door':'opening.door_aperture','window':'opening.window_aperture','stair':'stair.unspecified'}[kind]
    return SceneObject(id=key,kind=kind,taxonomy_id=category,geometry=mapping(geom),frame_id='f',provenance=Provenance(kind='model',source_id='s',license='test-owned',evidence_refs=['fixture']),attributes=attributes)
def scene(nodes):return ArchitecturalScene(source_id='s',image_sha256='test',frame_id='f',image_size=(100,100),source_to_house={},nodes=nodes)
def house():return {'rooms':[{'id':'original','name':'Manual','polygon':[[0,0],[1,0],[1,1],[0,1]]}],'walls':[{'id':'wall'}],'openings':[{'id':'opening'}],'source':{'scale':.01}}
CTX={'mpp':.01,'origin':[0,0],'matrix':np.eye(3).tolist()}

def test_exact_pixel_union_preserves_holes_and_irregular_boundaries():
    a=np.ones((20,20),bool);a[5:12,5:12]=False;a[12:,15:]=False
    p=pixel_polygon(a);assert p.is_valid and p.area==a.sum() and len(p.interiors)==1
    assert not p.covers(box(6,6,7,7))

@pytest.mark.parametrize('mpp',[.001,.01,.1])
def test_holes_and_small_regions_survive_actual_house_projection(mpp):
    poly=Polygon([(0,0),(20,0),(20,20),(0,20)],[[(5,5),(10,5),(10,10),(5,10)]])
    s=scene([node('r','room',poly,selectedForDisposablePreview=True)]);h=house();before=copy.deepcopy(h)
    out=project_scene(s,h,{**CTX,'mpp':mpp},disposable=True)
    reconstructed=unary_union([Polygon(np.asarray(r['polygon'])/mpp) for r in out['house']['rooms']])
    assert reconstructed.symmetric_difference(poly).area<1e-8 and h==before
    assert len(out['roomGroups'])==1 and len(out['house']['rooms'])>1
    assert out['house']['walls']==h['walls'] and out['house']['openings']==h['openings']

def test_disconnected_parts_keep_one_semantic_identity():
    g=MultiPolygon([box(0,0,5,5),box(10,0,15,5)]);s=scene([node('r','room',g)])
    out=project_scene(s,house(),CTX,disposable=True)
    assert len(out['roomGroups'])==1 and len(out['roomGroups']['r'])==2
    assert out==project_scene(s,house(),CTX,disposable=True)

def test_manual_corrections_and_input_are_preserved():
    s=scene([node('r','room',box(1,1,20,20))]);h=house()
    with pytest.raises(ValueError):project_scene(s,h,CTX)
    out=project_scene(s,h,CTX,disposable=True,protected_room_ids=['original'])
    assert out['house']==h and out['ledger'][0]['reason']=='protected-user-correction-overlap'

def test_invalid_geometry_is_not_repaired_or_fabricated():
    n=node('bad','room',Polygon([(0,0),(10,10),(0,10),(10,0)]));s=scene([n])
    out=project_scene(s,house(),CTX,disposable=True)
    assert out['ledger'][0]['reason']=='invalid-source-geometry' and not out['house']['rooms']
    assert s.nodes[0].geometry==n.geometry

def test_graph_relationships_use_supported_opposite_rooms():
    nodes=[node('left','room',box(0,0,9,10)),node('right','room',box(11,0,20,10)),
        node('w','wall',box(9,0,11,10),centreline=[[10,0],[10,10]],thicknessPx=2),
        node('d','door',box(9,4,11,6),supportingWallId='w'),node('win','window',box(9,7,11,8),supportingWallId='w')]
    s=scene(nodes);before=s.model_dump();out=derive_relationships(s);kinds=[r.kind for r in out.relationships]
    assert s.model_dump()==before and kinds.count('room_connects_room')==1 and kinds.count('rooms_share_wall')==1
    assert 'window_belongs_to_wall' in kinds and 'door_creates_passage' in kinds
    out.relationships[0].review_status='approved'
    assert derive_relationships(out).relationships[0].review_status=='approved'

def test_open_plan_space_does_not_gain_an_invented_partition():
    s=scene([node('open','room',box(0,0,20,20))]);out=derive_relationships(s)
    assert len(out.nodes)==1 and out.relationships==[]

def test_schema_rejects_dangling_edges_and_mixed_coordinates():
    n=node('r','room',box(0,0,10,10));s=scene([n]).model_dump()
    s['nodes'][0]['frame_id']='different'
    with pytest.raises(ValueError):ArchitecturalScene.model_validate(s)
    s=scene([n]).model_dump();s['relationships']=[dict(id='e',kind='wall_bounds_room',objects=['r','missing'],frame_id='f',provenance=n.provenance.model_dump())]
    with pytest.raises(ValueError):ArchitecturalScene.model_validate(s)

def test_native_stair_annotation_is_not_claimed_as_model_recognition():
    raw={'id':'native-stair','sourceLabel':'Stairs','cls':None,'geometry':{'kind':'polygon','points':[[0,0],[5,0],[5,10],[0,10]],'holes':[]},'attributes':{'sourceGroupKey':'native'}}
    n=native_object(raw,source_id='s',frame_id='f',license='CC BY-NC-SA 4.0')
    assert n.kind=='stair' and n.recognition_status=='source_annotation' and n.attributes['productionRecognitionAvailable'] is False
    assert n.provenance.source_label=='Stairs' and n.provenance.license=='CC BY-NC-SA 4.0'

def test_scene_serialization_retains_geometry_provenance_and_identity():
    s=scene([node('r','room',box(0,0,10,10))]);assert ArchitecturalScene.model_validate_json(s.model_dump_json())==s
    assert identity('r','s',s.nodes[0].geometry.model_dump())==identity('r','s',s.nodes[0].geometry.model_dump())

def test_builder_preserves_small_baseline_lineage_without_scale_filter():
    from conftest import human_sheet,obj
    from ghai.normalize import normalize
    from ghai.to_house import to_house
    a=human_sheet([obj('w','wall','polygon',[[5,5],[60,5],[60,10],[5,10]],wallType='exterior'),obj('r','room','polygon',[[20,20],[30,20],[30,30],[20,30]],roomType='unknown')],metresPerPixel=.01)
    converted=to_house(normalize([a]));m=np.zeros((80,80),np.uint8);m[20:31,20:31]=4;m[5:11,5:61]=1
    baseline={'house':converted.house,'context':{'matrix':np.eye(3).tolist(),'origin':list(converted.origin_m),'mpp':.01}}
    r=build_scene(np.eye(5,dtype=np.float32)[m],np.where(m==1,0,255).astype(np.uint8),a,baseline,{'sourceId':'test','size':[80,80],'image':{},'license':'test-owned'},'model')
    rooms=[n for n in r.nodes if n.kind=='room'];assert len(rooms)==1 and rooms[0].attributes['selectedForDisposablePreview']
    out=project_scene(r,baseline['house'],baseline['context'],disposable=True);assert len(out['roomGroups'])==1

def test_ambiguous_registration_is_refused():
    s=scene([node('r','room',box(0,0,10,10))])
    with pytest.raises(ValueError):project_scene(s,house(),{**CTX,'matrix':[[2,0,0],[0,1,0],[0,0,1]]},disposable=True)

def test_curved_boundary_triangulation_keeps_void():
    from shapely.geometry import Point
    g=Point(30,30).buffer(20,resolution=16).difference(Point(30,30).buffer(5,resolution=8))
    out=project_scene(scene([node('r','room',g)]),house(),CTX,disposable=True)
    actual=unary_union([Polygon(np.asarray(r['polygon'])/.01) for r in out['house']['rooms']])
    assert actual.symmetric_difference(g).area<1e-8 and not actual.covers(Point(30,30))

def test_metrics_detect_merge_split_and_keep_mesh_parts_grouped():
    from ghai.datasets.example import TrainingExample,TrainingObject,Geom,ImageInfo
    from ghai.realworld.stage7b_metrics import room_metrics
    def example(polygons):
        return TrainingExample(exampleId='test',dataset='owned',datasetGroup='synthetic',sourceId='test',image=ImageInfo(file='owned',width=100,height=100,rendered=True),
            objects=[TrainingObject(id=str(i),cls='room',sourceLabel='Space',sourceDataset='owned',sourceId='test',geometry=Geom(kind='polygon',points=list(p.exterior.coords))) for i,p in enumerate(polygons)])
    def output(polygons):return {'house':{'rooms':[{'id':str(i),'polygon':list(p.exterior.coords)} for i,p in enumerate(polygons)]},'context':{'matrix':np.eye(3).tolist(),'mpp':1.,'origin':[0,0]}}
    parts=[box(0,0,10,10),box(10,0,20,10)]
    assert room_metrics(output([box(0,0,20,10)]),example(parts))['mergedPredictedRooms']==1
    assert room_metrics(output(parts),example([box(0,0,20,10)]))['splitReferenceSpaces']==1
    o=output(parts);o['roomGroups']={'one':['0','1']}
    assert room_metrics(o,example([box(0,0,20,10)]))['instances']['f1']==1
