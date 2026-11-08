"""Calibration isolation and architectural/correction safety contracts; no training."""
import copy,json
from pathlib import Path
import numpy as np
import pytest
from shapely.geometry import box,mapping
from ghai.realworld.stage5f_calibration import filter_class,apply,choose,fbeta
from ghai.realworld.stage5f_fusion import geometry_filter,fuse,minimal_projection
from test_stage5e import fusion_house,pred

PROTOCOL=json.loads((Path(__file__).parents[1]/'experiments/stage5f/protocol-v1.json').read_text())


def profile():return PROTOCOL['geometryProfiles'][0]
def context():return {'mpp':.1,'matrix':np.eye(3).tolist(),'origin':[0,0]}
def config(**kwargs):
    return {'threshold':.2,'nmsIoU':.5,'nearDuplicateContainment':None,'minimumShortPx':0,
        'maximumAspect':None,'maximumLongFraction':1,**kwargs}


def test_classes_have_independent_thresholds_and_keep_original_coordinates():
    raw=[pred('door',[10,9,20,11],.3),pred('window',[24,9,32,11],.3,label='window')];original=copy.deepcopy(raw)
    kept,ledger=apply(raw,[50,50],{'classes':{'door':config(threshold=.4),'window':config(threshold=.25)}})
    assert [p['id'] for p in kept]==['window'] and raw==original
    assert ledger[0]['reason']=='below-class-threshold'


@pytest.mark.parametrize('setting,rectangle,reason',[
    ({'minimumShortPx':3},[1,1,20,2],'short-side-resolution-review'),
    ({'maximumAspect':5},[1,1,20,2],'aspect-ratio-review'),
    ({'maximumLongFraction':.2},[1,1,30,3],'relative-size-review')])
def test_box_filters_flag_without_resizing(setting,rectangle,reason):
    p=pred('own',rectangle,.8);before=copy.deepcopy(p)
    kept,ledger=filter_class([p],[50,50],'door',config(**setting))
    assert kept==[] and ledger[0]['reason']==reason and p==before


def test_nms_iou_is_selectable_and_near_duplicate_merge_is_separate():
    raw=[pred('tileA',[0,0,10,2],.8),pred('tileB',[2,0,12,2],.7)]
    assert len(filter_class(raw,[50,50],'door',config(nmsIoU=.25))[0])==1
    assert len(filter_class(raw,[50,50],'door',config(nmsIoU=.7))[0])==2
    nested=[pred('A',[0,0,10,2],.8),pred('B',[1,0,9,2],.7)]
    kept,ledger=filter_class(nested,[50,50],'door',config(nmsIoU=.95,nearDuplicateContainment=.85))
    assert len(kept)==1 and ledger[-1]['reason']=='overlapping-tile-near-duplicate'


def test_calibration_rejects_train_and_test_splits():
    for split in ('train','test',None):
        with pytest.raises(ValueError,match='validation'):
            choose([{'split':split}],PROTOCOL)


def test_precision_selection_cannot_win_by_predicting_nothing():
    gt=[{'id':str(i),'geometry':mapping(box(i*20,0,i*20+10,2))} for i in range(4)]
    raw=[pred(str(i),[i*20,0,i*20+10,2],.3) for i in range(4)]+[pred('fp',[2,20,8,22],.15)]
    val=[{'sourceId':'permissioned-own','size':[100,100],'split':'validation','raw':raw,
        'truth':{'door':gt,'window':gt}}]
    # Add class-specific copies while retaining every reference target.
    val[0]['raw']+= [{**p,'id':'w'+p['id'],'label':'window'} for p in raw[:4]]
    small={**PROTOCOL,'scoreThresholds':[.1,.2,.8],'nmsIoU':[.5],'nearDuplicateContainment':[None],
        'shapeProfiles':[PROTOCOL['shapeProfiles'][0]]}
    chosen,scores=choose(val,small)
    assert chosen['classes']['door']['threshold']==.2
    assert scores['door']['selected']['metrics']['matched']==4
    assert scores['window']['selected']['metrics']['matched']==4
    assert fbeta({'precision':None,'recall':1.})==0


def test_geometry_accepts_supported_orientation_and_preserves_all_other_properties():
    house=fusion_house();before=copy.deepcopy(house);p=pred('safe',[24,9,32,11],.8)
    result=fuse(house,[p],context(),profile(),source_key='fixed')
    assert house==before and result['acceptedPredictions']==[p]
    for k in house:
        if k!='openings':assert result['house'][k]==house[k]
    opening=result['house']['openings'][-1]
    assert opening['wallId']=='w1' and opening['width']==.8 and opening['offset']==2.8
    assert result['house']==fuse(house,[p],context(),profile(),source_key='fixed')['house']
    assert result['house']==fuse(result['house'],[p],context(),profile(),source_key='fixed')['house']


@pytest.mark.parametrize('rectangle',[[24,8,26,16],[0,9,39,11],[24,9,26,11],[24,20,32,22],[-1,9,6,11]])
def test_nearby_wall_alone_is_insufficient_and_impossible_spans_remain_review(rectangle):
    house=fusion_house();kept,ledger=geometry_filter(house,[pred('bad',rectangle,.8)],context(),profile())
    assert not kept and ledger[0]['status']=='review' and len(house['walls'])==4


def test_cross_class_ambiguity_requires_review_and_no_arbitrary_class_choice():
    detections=[pred('d',[24,9,32,11],.8),pred('w',[24,9,32,11],.7,label='window')]
    kept,ledger=geometry_filter(fusion_house(),detections,context(),profile())
    assert not kept and all(r['reason']=='ambiguous-door-window-classification' for r in ledger)


def test_approved_correction_and_deletion_tombstones_are_preserved():
    house=fusion_house();p=pred('overlap',[10,9,20,11],.9,label='window')
    assert fuse(house,[p],context(),profile(),source_key='own')['house']==house
    p=pred('previously-deleted',[24,9,32,11],.9)
    result=fuse(house,[p],context(),profile(),source_key='own',rejected_source_ids=[p['id']])
    assert result['house']==house and result['acceptedPredictions']==[]
    result=fuse(house,[p],context(),profile(),source_key='own',rejected_regions=[[[24,9],[32,9],[32,11],[24,11]]])
    assert result['house']==house


def test_automatic_opening_cannot_be_silently_reclassified_or_disproportionately_resized():
    house=fusion_house();p=pred('class-change',[10,9,20,11],.9)
    result=fuse(house,[p],context(),profile(),source_key='own',protected_ids=set())
    assert result['house']==house and result['acceptedPredictions']==[]
    wider=pred('wider',[7,9,23,11],.9,label='window')
    assert fuse(house,[wider],context(),profile(),source_key='own',protected_ids=set())['house']==house


def test_ambiguous_supports_and_invalid_coordinate_frames_do_not_create_geometry():
    house=fusion_house();house['walls'].append({**house['walls'][0],'id':'duplicate-support'})
    kept,ledger=geometry_filter(house,[pred('p',[24,9,32,11],.8)],context(),profile())
    assert not kept and ledger[0]['reason']=='ambiguous-supporting-walls'
    for key,value in [('mpp',None),('matrix',np.zeros((3,3)).tolist())]:
        kept,ledger=geometry_filter(fusion_house(),[pred('p',[24,9,32,11],.8)],{**context(),key:value},profile())
        assert not kept and ledger[0]['reason']=='unresolved-or-invalid-baseline-frame'


def test_control_projection_never_creates_walls_or_removes_existing_openings():
    house=fusion_house();result=minimal_projection(house,[pred('p',[24,12,32,14],.8)],context(),source_key='own')
    assert result['house']['walls']==house['walls'] and result['house']['openings'][0]==house['openings'][0]
    assert len(result['house']['openings'])==2 # negative control lacks architectural distance evidence
    rejected=minimal_projection(house,[pred('bad',[-1,9,7,11],.8)],context(),source_key='own')
    assert rejected['house']==house


def test_nonfinite_predictions_and_unsupported_categories_are_never_fused():
    for p in [pred('bad',[24,9,32,11],float('nan')),pred('stairs',[24,9,32,11],.9,label='stairs')]:
        kept,ledger=geometry_filter(fusion_house(),[p],context(),profile())
        assert not kept and ledger[0]['status']=='review'
    kept,ledger=filter_class([pred('bad',[24,9,32,11],float('nan'))],[50,50],'door',config())
    assert not kept and ledger[0]['scoreUncalibrated'] is None
    json.dumps(ledger,allow_nan=False)


def test_saved_corrected_geometry_round_trip_preserves_ids_and_original_inputs():
    house=fusion_house();result=fuse(house,[pred('safe',[24,9,32,11],.8)],context(),profile(),source_key='own')
    document=json.loads(json.dumps({'originalHouse':house,'correctedHouse':result['house'],'ledger':result['ledger']}))
    assert document['originalHouse']==house
    assert document['correctedHouse']['openings'][0]['id']=='reviewed-window'
    assert fuse(document['correctedHouse'],[pred('safe',[24,9,32,11],.8)],context(),profile(),source_key='own')['house']==document['correctedHouse']
