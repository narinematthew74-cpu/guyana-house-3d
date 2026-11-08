"""Safety contracts. No optimizer runs in this test module."""
import numpy as np
import pytest
from ghai.pilots.data import full_frame,require_coverage,safe_augment,sampling_weights
from ghai.pilots.runtime import check_budget,critical_changes,resources
from ghai.pilots.train import assert_prerequisites


def test_failed_baseline_cannot_enter_training():
    with pytest.raises(ValueError,match='Baseline not reproduced'):
        assert_prerequisites({'passed':True},{'passed':False})


def test_nonreal_or_unverified_data_cannot_enter_training():
    with pytest.raises(ValueError,match='Verified local'):
        assert_prerequisites({'passed':True,'syntheticTraining':True},{'passed':True,'comparedCases':352})


def test_edge_rooms_preserved_and_destructive_crop_rejected():
    g=np.full((20,40),255,np.uint8);m=np.zeros_like(g)
    m[:4,:4]=1;m[:4,-4:]=2;m[-4:,:4]=3;m[-4:,-4:]=4;g[m>0]=0
    x,y=full_frame(g,m,64)
    assert x.shape==y.shape==(64,64) and set(np.unique(y))==set(range(5))
    require_coverage(m,(0,0,40,20))
    with pytest.raises(ValueError,match='discards'):require_coverage(m,(4,4,36,16))
    assert np.any(y[16:23,:7]==1) and np.any(y[41:48,-7:]==4)


def test_complete_class_loss_at_low_resolution_is_rejected():
    g=np.zeros((64,64),np.uint8);m=np.zeros_like(g);m[1,1]=4
    with pytest.raises(ValueError,match='Resolution'):full_frame(g,m,16)


def test_safe_augmentation_is_reproducible_and_retains_all_mask_pixels():
    g=np.arange(256,dtype=np.uint8).reshape(16,16);m=g%5
    a,b=safe_augment(g,m,np.random.default_rng(42));c,d=safe_augment(g,m,np.random.default_rng(42))
    assert np.array_equal(a,c) and np.array_equal(b,d)
    assert np.array_equal(np.bincount(b.ravel()),np.bincount(m.ravel()))
    assert g[0,0]==0


def test_sampler_is_positive_bounded_and_emphasizes_rare_foreground():
    w=sampling_weights([[990,5,1,1,3],[500,150,100,100,150]])
    assert np.isfinite(w).all() and np.all((w>=.5)&(w<=2)) and w[1]>w[0]


@pytest.mark.parametrize('change',[{'rssBytes':3*1024**3},{'availablePhysicalBytes':100},{'run':180},{'total':720}])
def test_resource_limits_fail_closed(change):
    s={'rssBytes':500*1024**2,'availablePhysicalBytes':2*1024**3}
    s.update({k:v for k,v in change.items() if k not in ('run','total')})
    with pytest.raises(RuntimeError):check_budget(s,change.get('run',10),change.get('total',10))


def test_real_resource_monitor_reports_memory():
    s=resources();assert s['rssBytes']>0 and s['peakRssBytes']>=s['rssBytes'] and s['totalPhysicalBytes']>s['availablePhysicalBytes']


def test_average_improvement_cannot_hide_wall_window_regressions():
    base={'wall':{'iou':.8},'window':{'iou':.75}}
    assert critical_changes(base,{'wall':{'iou':.79},'window':{'iou':.76}})==['wall']
    assert critical_changes(base,{'wall':{'iou':.81},'window':{'iou':None}})==['window']


def test_baseline_replay_gate_compares_every_case_and_ignores_only_additive_diagnostics(tmp_path,monkeypatch):
    import copy,json
    from ghai.pilots import baseline
    monkeypatch.setattr(baseline,'ROOT',tmp_path)
    (tmp_path/'.verification/stage4a/preprocessing-v1').mkdir(parents=True)
    (tmp_path/'.verification/stage4b').mkdir(parents=True)
    (tmp_path/'.verification/stage4b/initial-state.json').write_text('{"protected":{},"selected":{"runId":"fixture"}}')
    old={'models':{'fixture':'sha'},'selectedModel':'fixture','sources':[],'errors':[],
         'aggregates':[{'model':'fixture'}],
         'rows':[{'key':str(i),'confusion':[[i]],'reconstruction':{'valid':True},'actions':[],'captureTransform':{}} for i in range(352)]}
    expected=tmp_path/'.verification/stage4a/preprocessing-v1/results.json';expected.write_text(json.dumps(old))
    actual=tmp_path/'actual.json';new=copy.deepcopy(old)
    for r in new['rows']:r['seconds']=123;r['reconstruction']['extraDiagnostic']=True
    actual.write_text(json.dumps(new));assert baseline.verify(actual,tmp_path/'receipt.json')['passed']
    new['rows'][-1]['confusion']=[[999]];actual.write_text(json.dumps(new))
    assert not baseline.verify(actual,tmp_path/'receipt.json')['passed']


def test_invalid_ground_truth_does_not_become_a_fabricated_instance_score():
    from types import SimpleNamespace as NS
    from ghai.pilots.evaluate import instance_metrics
    obj=NS(id='bad-room',geometry=NS(kind='polygon',points=[[0,0],[4,4],[0,4],[4,0]],holes=[]))
    ex=NS(of=lambda label:[obj] if label=='room' else [],image=NS(width=8,height=8))
    result,unavailable=instance_metrics(NS(objects=[]),ex)
    assert result['room'] is None and unavailable['room']['objectIds']==['bad-room']
    assert result['window']['recall'] is None


def test_invalid_reconstructions_remain_in_metric_denominators():
    from ghai.pilots.evaluate import summarize
    row={'confusion':np.eye(5,dtype=int).tolist(),'nativeInstances':{c:None for c in ('door','window','room')},
         'houseValid':False,'reconstruction':{'valid':False},'reconstructedWalls':{'iou':0.},'roomBoundary':{'meanDistancePx':None}}
    r=summarize([row])
    assert r['reconstruction']['houseValidRate']==0 and r['reconstruction']['reconstructedWallOccupancyIoU']==0
    assert r['nativeInstances']['room']['f1'] is None and r['nativeInstances']['room']['casesUnavailable']==1


def test_watchdog_recovery_validates_complete_epoch_and_never_resumes(tmp_path,monkeypatch):
    import json
    from ghai.pilots import recover as recovery
    from ghai.pilots.data import sha
    from ghai.nn.model import build,save_checkpoint
    monkeypatch.setattr(recovery,'ROOT',tmp_path)
    folder=tmp_path/'ai/experiments/stage4b/session/run';folder.mkdir(parents=True)
    config={'arch':'unet-v1','base':1,'classes':['background','wall','door','window','room'],'inputSize':32}
    source=folder/'epoch-1.pt';save_checkpoint(source,build(config),config)
    digest=sha(source)
    record={'id':'run','bestEpoch':1,'steps':16,'checkpoints':[{'file':'epoch-1.pt','sha256':digest}]}
    session=folder.parent;(session/'session.json').write_text(json.dumps({'experiments':[record]}))
    (session/'fatal-stop.json').write_text('{"run":"run","reason":"Training time budget reached","elapsedSeconds":180.25}')
    r=recovery.recover(session)
    assert r['status']=='stopped' and r['recoveredForEvaluation'] and sha(folder/'model.pt')==digest
    assert sha(source)==digest and json.loads((session/'session.json').read_text())['noFurtherTraining']
    (folder/'model.pt').write_bytes(b'bad evaluation copy')
    with pytest.raises(ValueError,match='overwrite'):recovery.recover(session)
    assert sha(source)==digest
