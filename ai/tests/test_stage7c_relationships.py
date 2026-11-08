from test_stage7c import fixture
from ghai.realworld.stage7b_scene import Relationship
from ghai.realworld.stage7c_instances import reconstruct_instances
from ghai.realworld.stage7c_relationships import remap_relationships

def test_internal_fragment_relation_not_fake_room_adjacency():
    s,b=fixture();s.relationships=[Relationship(id='edge',kind='room_connects_room',objects=['candidate-0','candidate-1'],frame_id='source',provenance=s.nodes[0].provenance)]
    result=remap_relationships(s,reconstruct_instances(s,b))
    assert not result['edges']
    assert result['retainedUnresolved'][0]['reason']=='relationship-collapses-within-one-semantic-space'

def test_unassigned_candidate_relationship_stays_reviewable():
    s,b=fixture();d=reconstruct_instances(s,b,minimum_support=.9)
    s.relationships=[Relationship(id='edge',kind='room_connects_room',objects=['candidate-0','candidate-1'],frame_id='source',provenance=s.nodes[0].provenance)]
    r=remap_relationships(s,d);assert not r['edges'] and len(r['retainedUnresolved'])==1
