import copy
import pytest
from shapely.geometry import box,mapping,Polygon,MultiPolygon
from ghai.realworld.stage7b_scene import ArchitecturalScene,SceneObject,Provenance
from ghai.realworld.stage7c_instances import reconstruct_instances,InstanceDocument,SpatialEntity,surfaces_for

def fixture(geometries=None):
    gs=geometries or [box(0,0,4,10),box(6,0,10,10)]
    prov=Provenance(kind='model',source_id='test',model_sha256='test',license='synthetic-test',evidence_refs=['test'])
    nodes=[SceneObject(id=f'candidate-{i}',kind='room',taxonomy_id='room.unknown',geometry=mapping(g),frame_id='source',provenance=prov,attributes={'wallBoundarySupport':.7}) for i,g in enumerate(gs)]
    s=ArchitecturalScene(source_id='test',image_sha256='test',frame_id='source',image_size=(100,100),source_to_house={},nodes=nodes)
    b={'house':{'rooms':[{'id':'r1','polygon':[[0,0],[10,0],[10,10],[0,10]],'name':'original'}],'walls':[],'openings':[]},'context':{'matrix':[[1,0,0],[0,1,0],[0,0,1]],'origin':[0,0],'mpp':1}}
    return s,b

def test_components_share_semantic_identity():
    s,b=fixture();original=copy.deepcopy(b);d=reconstruct_instances(s,b)
    assert len(d.entities)==1 and len(d.surfaces)==2 and len(d.candidates)==2
    assert {s.owner_id for s in d.surfaces}=={d.entities[0].id}
    assert b==original and d.structural_house==b['house']

def test_holes_not_rooms_or_filled():
    p=Polygon([(0,0),(10,0),(10,10),(0,10)],holes=[[(3,3),(7,3),(7,7),(3,7)]])
    s,b=fixture([p]);d=reconstruct_instances(s,b)
    assert len(d.entities)==len(d.surfaces)==1
    assert len(d.surfaces[0].geometry.coordinates)==2

def test_small_region_retained_for_review():
    s,b=fixture([box(20,20,20.1,20.1)]);d=reconstruct_instances(s,b)
    assert len(d.candidates)==1 and d.candidates[0].status=='review'
    assert d.entities[0].evidence['fallbackToOriginalBaseline']

def test_no_invented_partition_or_wall():
    s,b=fixture([box(0,0,10,10)]);d=reconstruct_instances(s,b,split_by_existing_walls=True)
    assert len(d.entities)==1 and d.structural_house['walls']==[]

def test_existing_wall_only_split():
    s,b=fixture([box(0,0,10,10)])
    s.nodes.append(SceneObject(id='w',kind='wall',taxonomy_id='wall.unspecified',geometry=mapping(box(4,0,6,10)),frame_id='source',provenance=s.nodes[0].provenance))
    d=reconstruct_instances(s,b,split_by_existing_walls=True)
    assert len(d.entities)==2 and d.structural_house==b['house']

def test_low_support_does_not_delete_evidence():
    s,b=fixture();d=reconstruct_instances(s,b,minimum_support=.8)
    assert d.entities[0].status=='review' and len(d.candidates)==2 and not d.surfaces

def test_serialization_and_deterministic_identity():
    s,b=fixture();a=reconstruct_instances(s,b);c=reconstruct_instances(s,b)
    assert [e.id for e in a.entities]==[e.id for e in c.entities]
    assert a==InstanceDocument.model_validate_json(a.model_dump_json())

@pytest.mark.parametrize('change',['owner','frame','duplicate','missing_surface'])
def test_invalid_identity_rejected(change):
    s,b=fixture();d=reconstruct_instances(s,b).model_dump()
    if change=='owner':d['surfaces'][0]['owner_id']='missing'
    if change=='frame':d['surfaces'][0]['frame_id']='wrong'
    if change=='duplicate':d['entities'].append(d['entities'][0])
    if change=='missing_surface':d['surfaces']=[]
    with pytest.raises(ValueError):InstanceDocument.model_validate(d)

@pytest.mark.parametrize('mpp',[.001,.01,.1])
def test_scale_does_not_determine_room_count(mpp):
    s,b=fixture();b['context']['mpp']=mpp
    b['house']['rooms'][0]['polygon']=[[x*mpp,y*mpp] for x,y in b['house']['rooms'][0]['polygon']]
    d=reconstruct_instances(s,b);assert len(d.entities)==1 and len(d.surfaces)==2
