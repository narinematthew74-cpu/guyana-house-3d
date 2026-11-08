"""Detector data/metrics/resource contracts; no optimizer or neural updates."""
import copy
import importlib.util
import numpy as np
import pytest
from shapely.geometry import box,mapping

from ghai.realworld.stage5e_data import valid_training_tiles,conflicting_instances
from ghai.realworld.stage5e_detector import prepare,targets,decode,nms
from ghai.realworld.stage5e_metrics import legacy,coco_ap,record_truth,choose_cutoff
from ghai.realworld import stage5e_train


def obj(x,y,w,h,label='door',key='truth'):
    return {'id':key,'label':label,'bboxXYWH':[x,y,w,h],'geometry':mapping(box(x,y,x+w,y+h))}


def case(predictions,truth=None):
    return {'sourceId':'own','style':'fixture','size':[100,100],
        'truth':{'door':[{'id':'g','geometry':mapping(box(10,10,30,20))}] if truth is None else truth,'window':None},
        'predictions':predictions}


def pred(key='p',bbox=None,score=.8,label='door'):
    return {'id':key,'label':label,'score':score,'bboxXYXY':bbox or [10,10,30,20]}


def test_training_tiles_skip_entire_partial_target_tiles_and_keep_all_classes():
    record={'sourceId':'own','image':{'width':1800,'height':1024},
            'objects':[obj(750,50,200,20),obj(1050,100,500,20,'window','w')]}
    saved=copy.deepcopy(record);windows=valid_training_tiles(record)
    assert record==saved
    # The left tile has a complete door; the right intersects that door partially and is withheld.
    assert len(windows)==1 and windows[0]['bounds'][0]==0
    assert [o['id'] for o in windows[0]['objects']]==['truth']


def test_native_tile_preserves_pixels_bgr_and_source_coordinate_roundtrip():
    rgb=np.arange(80*100*3,dtype=np.uint8).reshape(80,100,3)
    tensor,transform=prepare(rgb,[10,20,90,70],128)
    assert np.array_equal(tensor[:,:50,:80].transpose(1,2,0),rgb[20:70,10:90,::-1])
    assert transform['nativeResolutionPreserved'] and np.all(tensor[:,50:,:]==114)
    label=targets([obj(20,30,10,5)],transform)
    assert label.tolist()==[[0,15,12.5,10,5]]


def test_rounded_full_image_transform_does_not_approximate_as_one_scale():
    _,transform=prepare(np.zeros((1537,2049,3),np.uint8),[0,0,2049,1537],1024)
    assert transform['scaleX']!=transform['scaleY'] and not transform['nativeResolutionPreserved']
    point=np.asarray(transform['tileToOriginal'])@np.asarray([transform['resizedSize'][0],transform['resizedSize'][1],1])
    assert np.allclose(point,[2049,1537,1])


def test_decode_maps_back_and_excludes_padding_predictions():
    _,transform=prepare(np.zeros((80,100,3),np.uint8),[0,0,100,80],128)
    raw=np.asarray([[20,30,10,6,.9,.8,.1],[120,100,10,6,.9,.8,.1]],np.float32)
    found=decode(raw,transform,[100,80],'tile')
    assert len(found)==1 and found[0]['bboxXYXY']==[15,27,25,33]
    assert found[0]['score']==pytest.approx(.72) and not found[0]['scoreCalibrated']


def test_nms_merges_overlapping_tiles_but_retains_neighbours_and_classes():
    items=[pred('a'),pred('b'),pred('c',[40,10,60,20]),pred('w',label='window')]
    assert [p['id'] for p in nms(items)]==['a','c','w']
    assert len(items)==4


def test_native_matching_penalizes_false_predictions_and_duplicate_instances():
    scores=legacy([case([pred(),pred('extra',[60,60,70,70])])])['perClass']
    assert scores['door']['matched']==1 and scores['door']['falsePositives']==1
    assert scores['door']['recall']==1 and scores['window']['cases']==0
    assert scores['window']['f1'] is None


@pytest.mark.skipif(importlib.util.find_spec('pycocotools') is None,reason='Standard COCO evaluator is installed only in the isolated Stage5E environment')
def test_coco_standard_ap_perfect_duplicate_missed_and_unknown_class():
    perfect=coco_ap([case([pred()])])['perClass']
    assert perfect['door']['AP50_95']==pytest.approx(1.) and perfect['window'] is None
    missed=coco_ap([case([])])['perClass'];assert missed['door']['AP50_95']==0.
    # An unmatched high-scoring prediction before the true positive reduces standard precision.
    bad=coco_ap([case([pred('fp',[60,60,70,70],.99),pred()])])['perClass']
    assert 0<bad['door']['AP50']<1


def test_missing_reference_stays_unavailable_and_score_threshold_is_validation_only():
    record={'eligibleClasses':{'door':False,'window':True},'objects':[obj(1,2,5,3)]}
    assert record_truth(record)=={'door':None,'window':[]}
    best,choices=choose_cutoff([case([pred(score=.1),pred('fp',[70,70,80,80],.001)])])
    assert best['macroF1']>0 and len(choices)==8


@pytest.mark.parametrize('rot',range(4))
def test_augmentation_preserves_all_pixels_objects_and_box_area(rot):
    class Rng:
        def __init__(self):self.n=0
        def randrange(self,n):self.n+=1;return rot if self.n==1 else 1
    image=np.arange(3*32*32,dtype=np.float32).reshape(3,32,32)
    labels=np.asarray([[0,8,9,4,2],[1,25,23,5,3]],np.float32)
    result,lab,_=stage5e_train.augment(image,labels,Rng())
    assert np.array_equal(np.sort(result.ravel()),np.sort(image.ravel()))
    assert np.array_equal(lab[:,3]*lab[:,4],labels[:,3]*labels[:,4]) and len(lab)==2
    assert np.all((lab[:,1:3]>0)&(lab[:,1:3]<32))


def test_resource_budgets_and_one_claim_prevent_second_run(tmp_path,monkeypatch):
    monkeypatch.setattr(stage5e_train,'WORK',tmp_path)
    stage5e_train.claim(stage5e_train.POLICY)
    with pytest.raises(FileExistsError):stage5e_train.claim(stage5e_train.POLICY)
    healthy={'rssBytes':100,'availablePhysicalBytes':2*1024**3}
    stage5e_train.guard_resources(healthy,0)
    with pytest.raises(RuntimeError):stage5e_train.guard_resources(healthy,901)
    with pytest.raises(RuntimeError):stage5e_train.guard_resources({**healthy,'rssBytes':3*1024**3},0)
    with pytest.raises(RuntimeError):stage5e_train.guard_resources({**healthy,'availablePhysicalBytes':100},0)


def test_duplicate_and_conflicting_class_instances_are_quarantined_without_merging():
    record={'sourceId':'own','officialSplit':'train','eligibleForFutureApprovedExperiment':True,
        'objects':[obj(1,2,10,4,key='d1'),obj(1,2,10,4,key='d2'),obj(1,2,10,4,label='window',key='w')]}
    original=copy.deepcopy(record);found=conflicting_instances({'own':record})
    assert len(found)==3 and sum(r['classA']!=r['classB'] for r in found)==2
    assert record==original


def fusion_house():
    return {'schemaVersion':1,'id':'own','name':'Reviewed house','units':'meters',
        'defaults':{'wallHeight':2.7,'wallThickness':.2},
        'walls':[{'id':'w1','start':[0,1],'end':[4,1],'exterior':True,'thickness':.2,'height':2.9},
                 {'id':'w2','start':[4,1],'end':[4,4],'exterior':True,'thickness':.2},
                 {'id':'w3','start':[4,4],'end':[0,4],'exterior':True,'thickness':.2},
                 {'id':'w4','start':[0,4],'end':[0,1],'exterior':True,'thickness':.2}],
        'openings':[{'id':'reviewed-window','wallId':'w1','type':'window','offset':1.5,'width':1.,'height':1.3,'sillHeight':.8}],
        'rooms':[{'id':'room','name':'User name','polygon':[[0,1],[4,1],[4,4],[0,4]]}],
        'roof':{'type':'gable','pitchDeg':31,'overhang':.4,'ridgeAxis':'x'}}


def fusion_args():
    return {'original_to_prepared':np.eye(3),'metres_per_pixel':.1,'origin_m':[0,0],'source_key':'fixed-source'}


def test_hybrid_2d_to_3d_preserves_user_properties_and_is_deterministic():
    from ghai.realworld.stage5e_fusion import fuse,projected_openings
    from ghai.to_house import validate_house
    house=fusion_house();saved=copy.deepcopy(house);prediction=pred('new',[24,9,32,11],.8)
    result=fuse(house,[prediction],**fusion_args())
    assert house==saved and not validate_house(result['house'])
    assert result['ledger'][0]['status']=='added'
    for key in saved:
        if key!='openings':assert result['house'][key]==saved[key]
    assert result['house']['openings'][0]==saved['openings'][0]
    opening=result['house']['openings'][-1]
    assert opening['wallId']=='w1' and opening['offset']==2.8 and opening['width']==.8
    projected=projected_openings(result['house'],np.eye(3),.1,[0,0])[-1][2]
    assert np.allclose(projected.bounds,[24,9,32,11])
    assert fuse(house,[prediction],**fusion_args())['house']==result['house']
    assert fuse(result['house'],[prediction],**fusion_args())['house']==result['house']


def test_protected_corrections_default_to_unchanged_and_automatic_ids_survive_reclassification():
    from ghai.realworld.stage5e_fusion import fuse
    house=fusion_house();prediction=pred('reclassify',[10,9,20,11],.8)
    locked=fuse(house,[prediction],**fusion_args())
    assert locked['house']==house and locked['ledger'][0]['status']=='review'
    automatic=fuse(house,[prediction],protected_ids=set(),**fusion_args())
    assert automatic['house']['openings'][0]['id']=='reviewed-window'
    assert automatic['house']['openings'][0]['type']=='door'
    assert automatic['house']['openings'][0]['sillHeight']==0
    assert house['openings'][0]['type']=='window'


def test_invalid_support_scale_and_original_geometry_are_queued_without_invention():
    from ghai.realworld.stage5e_fusion import fuse
    house=fusion_house()
    for p in [pred('floating',[10,24,20,26]),pred('square',[24,9,26,11]),pred('unsupported',[24,9,32,11],label='stair')]:
        result=fuse(house,[p],**fusion_args());assert result['house']==house and result['ledger'][0]['status']=='review'
    args=fusion_args();args['metres_per_pixel']=None
    assert fuse(house,[pred()],**args)['house']==house
    invalid=copy.deepcopy(house);invalid['openings'][0]['height']=10
    result=fuse(invalid,[pred()],**fusion_args())
    assert result['house']==invalid and result['ledger'][0]['status']=='baseline-invalid'
    args=fusion_args();args['original_to_prepared']=np.zeros((3,3))
    assert fuse(house,[pred()],**args)['ledger'][0]['status']=='frame-unavailable'


def test_ambiguous_wall_connections_are_not_silently_selected():
    from ghai.realworld.stage5e_fusion import fuse
    house=fusion_house();house['walls'].append(dict(house['walls'][0],id='second-coincident-wall'))
    result=fuse(house,[pred('ambiguous',[24,9,32,11])],**fusion_args())
    assert result['house']==house and result['ledger'][0]['reason']=='Multiple ambiguous supporting walls'


def test_deleted_and_rejected_corrections_do_not_reappear_from_new_model_ids():
    from ghai.realworld.stage5e_fusion import fuse
    house=fusion_house();prediction=pred('new-model-id',[24,9,32,11])
    blocked=fuse(house,[prediction],rejected_source_ids=['new-model-id'],**fusion_args())
    assert blocked['house']==house and 'not reintroduced' in blocked['ledger'][0]['reason']
    by_region=fuse(house,[prediction],rejected_regions=[[[24,9],[32,9],[32,11],[24,11]]],**fusion_args())
    assert by_region['house']==house and 'not reintroduced' in by_region['ledger'][0]['reason']
