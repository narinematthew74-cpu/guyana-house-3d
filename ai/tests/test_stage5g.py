"""Ground-truth adapter, coordinate contracts and conservative diagnostic safety."""
import copy,json,math
from pathlib import Path
import numpy as np
import pytest
from shapely.geometry import box,mapping,Polygon
from ghai.realworld.stage5g_geometry import source_walls,world,native,band,iou,parent_walls,place,supports,hard_failures
from ghai.realworld.stage5g_selection import choose,opening_scores
from test_stage5e import fusion_house,pred
from test_stage5f import profile,context

POLICY=json.loads((Path(__file__).parents[1]/'experiments/stage5g/protocol-v1.json').read_text())

def wall(points,holes=None):
    return {'cls':'wall','id':'g1','geometry':{'points':points,'holes':holes or []},
        'attributes':{'sourceGroupKey':'svg.wall','wallRole':'exterior'}}

@pytest.mark.parametrize('angle',[0,.4,1.57])
def test_verified_band_roundtrips_rotated_native_source(angle):
    points=np.array([[0,0],[50,0],[50,2],[0,2]])
    rotation=np.array([[math.cos(angle),-math.sin(angle)],[math.sin(angle),math.cos(angle)]])
    points=points@rotation+30;c={**context(),'matrix':[[1.2,0,8],[0,1.2,-4],[0,0,1]],'origin':[2,5]}
    original=copy.deepcopy(points)
    result=source_walls({'objects':[wall(points.tolist())]},c,POLICY)
    assert len(result['walls'])==1 and result['ledger'][0]['bandIoU']>1-1e-12
    assert result['maximumCoordinateRoundtripErrorPx']<1e-10 and np.array_equal(points,original)

@pytest.mark.parametrize('points,holes,reason',[
    ([[0,0],[50,0],[50,2],[0,2]],[[[1,.5],[2,.5],[2,1],[1,1]]],'holes-or-invalid-polygon'),
    ([[0,0],[50,0],[50,2],[20,3],[0,2]],None,'non-quadrilateral-no-skeleton-invented'),
    ([[0,0],[2,0],[2,2],[0,2]],None,'ambiguous-wall-axis'),
    ([[0,0],[50,0],[50,8],[0,2]],None,'nonparallel-long-faces')])
def test_unrepresentable_source_is_reported_without_repair(points,holes,reason):
    result=source_walls({'objects':[wall(points,holes)]},context(),POLICY)
    assert not result['walls'] and result['ledger'][0]['reason']==reason

def test_source_parent_requires_unique_most_specific_group_and_preserves_multipart():
    ledger=[{'sourceGroupKey':'svg.wall','sourceId':'g1'},{'sourceGroupKey':'svg.wall','sourceId':'g2'}]
    assert len(parent_walls('source#svg.wall.door',ledger))==2
    assert parent_walls('svg.walls.door',ledger)==[]

def test_oracle_opening_has_no_fabricated_model_confidence_and_roundtrips():
    house=fusion_house();house['openings']=[]
    p={'id':'svg.wall.door','label':'door','score':None,'geometry':mapping(box(24,9,32,11))}
    output=place(house,[p],context(),profile(),mode='parent',wall_ledger=[{'sourceGroupKey':'svg.wall','verified':True,'wallId':'w1'}])
    assert output['ledger'][0]['scoreUncalibrated'] is None
    assert output['ledger'][0]['heuristicScore'] is None
    scores=opening_scores(output['house'],context(),{'door':[{'id':'gt','geometry':p['geometry']}],'window':None})
    assert scores['door']['matched']==1 and 'window' not in scores

def test_reviews_protect_original_objects_and_tombstones():
    house=fusion_house();original=copy.deepcopy(house);p=pred('new',[10,9,20,11],.9)
    for mode in ('hard','soft','review'):
        output=place(house,[p],context(),profile(),mode=mode,weights=[1,0,0,0])
        assert output['house']==original
    house['openings']=[]
    output=place(house,[p],context(),profile(),rejected_source_ids={'new'})
    assert output['house']==house and output['ledger'][0]['reason']=='deleted-correction-protected'

def test_soft_projection_never_clips_or_invents_walls_and_is_reproducible():
    house=fusion_house();house['openings']=[];raw=[pred('bad',[-5,9,50,11],.99),pred('good',[24,9,32,11],.8)]
    a=place(house,raw,context(),profile(),mode='soft',weights=[1,0,0,0],threshold=.1,source_key='own')
    b=place(house,raw,context(),profile(),mode='soft',weights=[1,0,0,0],threshold=.1,source_key='own')
    assert a==b and len(a['house']['openings'])==1 and a['house']['walls']==house['walls']
    assert any(r.get('reason')=='out-of-span-no-clipping' for r in a['ledger'])

@pytest.mark.parametrize('split',['train','test','legacy','independent'])
def test_selection_rejects_non_validation_before_accessing_any_geometry(split):
    with pytest.raises(ValueError,match='validation'):
        choose([{'split':split,'sourceSplit':split}],POLICY,profile())

def test_diagnostic_constraint_failures_are_independent_not_first_only():
    house=fusion_house();p=pred('bad',[-1,20,50,22],.8)
    s=next(s for s in supports(p,house['walls'],context()) if s['wallId']=='w1')
    failed=hard_failures(s,'door',profile(),.1)
    assert 'distance' in failed and 'wall-fraction' in failed and 'endpoint-or-span' in failed

def test_invalid_baseline_is_not_silently_repaired():
    house=fusion_house();house['openings'][0]['offset']=100
    output=place(house,[pred('new',[24,9,32,11],.8)],context(),profile())
    assert output['house']==house and output['ledger'][0]['reason']=='invalid-input-house'
