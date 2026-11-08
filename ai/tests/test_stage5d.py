"""Contracts for the isolated Stage 5D tools; no training or dataset dependency."""
import copy
from pathlib import Path
import numpy as np
import pytest
from shapely.geometry import box, Polygon
from shapely.ops import unary_union

from ghai.datasets.example import TrainingExample, ImageInfo, TrainingObject, Geom
from ghai.realworld.stage5d import grouped, maximum_matches, fresh_output, count_scores
from ghai.benchmark.metrics import match_instances
from ghai.realworld.stage5d_contracts import tiles, assign_complete_object, observation_to_original, supporting_walls


def example(parts, eligible=True):
    return TrainingExample(exampleId='own', dataset='fixture', datasetGroup='synthetic', sourceId='own', frame='image', units='px',
        image=ImageInfo(file='untouched.png',width=100,height=80,rendered=True),
        metadata={'classEligible': {'door': eligible}},
        objects=[TrainingObject(id=str(i),cls='door',sourceLabel='Door',sourceDataset='fixture',sourceId='own',
            attributes={'sourceGroupKey':'native-door'},geometry=Geom(kind='polygon',points=pts)) for i,pts in enumerate(parts)])


def test_semantic_group_is_one_object_and_exact_parts_preserved():
    ex=example([[[5,10],[20,10],[20,12],[5,12]],[[21,10],[30,10],[30,12],[21,12]]])
    saved=ex.model_dump();objects,rejected=grouped(ex,'door')
    assert not rejected and len(objects)==1
    assert objects[0]['bboxXYWH']==[5,10,25,2]
    assert len(objects[0]['sourceParts'])==2 and objects[0]['confidence'] is None
    assert objects[0]['geometry']['type']=='MultiPolygon' and ex.model_dump()==saved


@pytest.mark.parametrize('points', [ [[-1,2],[3,2],[3,4],[-1,4]], [[2,2],[5,5],[2,5],[5,2]], [[2,2],[3,3],[4,4]] ])
def test_invalid_or_partial_object_not_clipped_or_repaired(points):
    assert grouped(example([points]),'door')[0]==[]
    assert grouped(example([points]),'door')[1]


def test_rotated_narrow_source_has_derived_oriented_envelope():
    ex=example([[[10,10],[30,30],[31,29],[11,9]]])
    result,_=grouped(ex,'door')
    assert len(result[0]['orientedEnvelope'])==4
    assert 'loose-axis-box' in result[0]['reviewFlags']
    assert result[0]['occlusion']=='unknown'


def test_maximum_matching_detects_known_greedy_conflict():
    # Broad P0 can match both truths; P1 only G0. Best-IoU greedy can miss G1.
    p=[('p0',box(0,0,16,10)),('p1',box(-3,0,8,10))]
    g=[('g0',box(0,0,10,10)),('g1',box(10,0,20,10))]
    assert maximum_matches(p,g,.25)==2
    assert match_instances(p,g,.25)['matched']==1


def test_duplicate_predictions_do_not_duplicate_true_positives():
    p=[('p1',box(0,0,5,5)),('p2',box(0,0,5,5))];g=[('g',box(0,0,5,5))]
    assert maximum_matches(p,g)==1
    assert match_instances(p,g)['falsePositiveIds']==['p2']
    assert count_scores([match_instances([],g)])['precision'] is None


@pytest.mark.parametrize('size', [(2049,1500),(80,90),(1024,1024),(4001,3073)])
def test_tiles_preserve_whole_footprint_and_both_edges(size):
    windows=tiles(*size)
    assert unary_union([box(*t['bounds']) for t in windows]).equals(box(0,0,*size))
    assert assign_complete_object(box(size[0]-10,size[1]-10,*size),windows) is not None
    assert windows==tiles(*size)


def test_seams_and_oversize_not_silently_truncated():
    windows=tiles(2000,1800)
    assert assign_complete_object(box(900,700,1100,900),windows)
    assert assign_complete_object(box(1,1,1800,1700),windows) is None
    with pytest.raises(ValueError):tiles(2000,1800,1024,1024)


def test_tile_coordinates_scores_ids_and_original_inputs_preserved():
    source={'id':'stable-native-1','label':'door','polygon':[[5,5],[40,5],[40,9],[5,9]],'sourceIds':['tile1:raw1'],'score':.7}
    saved=copy.deepcopy(source)
    result=observation_to_original(source,[[1,0,800],[0,1,500],[0,0,1]],[2000,1800])
    assert result['polygon'][0]==[805,505] and result['id']==source['id']
    assert not result['scoreCalibrated'] and source==saved
    result['sourceIds'].append('new');assert source==saved
    with pytest.raises(ValueError):observation_to_original(source,np.zeros((3,3)),[2000,1800])
    with pytest.raises(ValueError):observation_to_original(source,np.eye(3),[20,20])


def test_wall_support_is_proposal_only_with_ambiguity_and_no_invented_walls():
    observation={'id':'d1','polygon':[[10,10],[20,10],[20,12],[10,12]]}
    walls=[{'id':'w1','polygon':[[0,8],[50,8],[50,14],[0,14]]}]
    original=copy.deepcopy(walls)
    assert supporting_walls(observation,walls)['status']=='needs-orientation-review'
    assert supporting_walls(observation,[])['status']=='unsupported'
    assert supporting_walls(observation,walls+[dict(walls[0],id='w2')])['status']=='ambiguous'
    assert supporting_walls(observation,walls)['confidence'] is None and walls==original


def test_research_outputs_cannot_escape_into_data_or_models(tmp_path):
    with pytest.raises(ValueError):fresh_output(tmp_path/'model.pt')
    with pytest.raises(ValueError):fresh_output(Path('ai/runs/new'))
