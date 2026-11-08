"""No optimizer steps: test leakage/output/budget guards and unchanged inference hooks."""
import json
from pathlib import Path
import numpy as np
import pytest
from PIL import Image

from ghai.realworld import stage5c_train as pilot
from ghai.realworld.stage5c_data import cubi_pair,sha


@pytest.mark.parametrize('name',['../model.pt','../../runs/active-model.json','a/model.pt'])
def test_training_output_cannot_escape_research_directory(tmp_path,monkeypatch,name):
    monkeypatch.setattr(pilot,'EXPERIMENTS',tmp_path/'experiments')
    directory=tmp_path/'experiments'/'one';directory.mkdir(parents=True)
    with pytest.raises(ValueError):pilot.safe_output(directory,name)


def test_production_directory_is_never_a_training_destination(tmp_path,monkeypatch):
    monkeypatch.setattr(pilot,'EXPERIMENTS',tmp_path/'experiments')
    with pytest.raises(ValueError):pilot.safe_output(tmp_path/'runs'/'selected','model.pt')


@pytest.mark.parametrize('elapsed,rss,free',[(120,100,2**31),(0,3*2**30,2**31),(0,100,2**29)])
def test_time_and_memory_bounds_fail_closed(elapsed,rss,free):
    with pytest.raises(RuntimeError):pilot.guard({'rssBytes':rss,'availablePhysicalBytes':free},elapsed)


def test_whole_frame_letterbox_uses_actual_rounded_dimensions(tmp_path):
    from ghai.datasets.example import TrainingExample,TrainingObject,Geom,ImageInfo
    image=tmp_path/'original.png';Image.new('L',(101,39),255).save(image);before=sha(image)
    ex=TrainingExample(exampleId='own',dataset='own',datasetGroup='research_only',sourceId='own',frame='image',units='px',
        image=ImageInfo(file=str(image),width=101,height=39,rendered=False),
        objects=[TrainingObject(id='left',cls='wall',sourceLabel='Wall',sourceDataset='own',sourceId='own',attributes={'validation':{'validPolygon':True}},
                     geometry=Geom(kind='polygon',points=[[0,0],[2,0],[2,39],[0,39]])),
                 TrainingObject(id='right',cls='wall',sourceLabel='Wall',sourceDataset='own',sourceId='own',attributes={'validation':{'validPolygon':True}},
                     geometry=Geom(kind='polygon',points=[[99,0],[101,0],[101,39],[99,39]]))])
    g,m,transform=cubi_pair(ex)
    assert g.shape==m.shape==(256,256)
    assert transform[1,1]==round(39*256/101)/39
    assert (m[:,0:5]==1).any() and (m[:,-5:]==1).any()
    assert sha(image)==before


def test_augmentations_keep_all_mask_content_and_image_alignment():
    from ghai.pilots.data import safe_augment
    mask=np.zeros((256,256),np.uint8);mask[0:2,:]=1;mask[-2:,:]=2;mask[:,0:2]=3;mask[:,-2:]=4
    image=(mask*40).astype(np.uint8)
    counts=np.bincount(mask.ravel(),minlength=5)
    for seed in range(8):
        _,changed=safe_augment(image,mask,np.random.default_rng(seed))
        assert np.array_equal(np.bincount(changed.ravel(),minlength=5),counts)


def test_monitor_gates_preserve_each_domain_wall_window_and_room():
    base={source:{label:{'iou':.8,'precision':.8} for label in ('wall','window','room')} for source in ('cubicasa','resplan')}
    candidate=json.loads(json.dumps(base));candidate['resplan']['room']['iou']=.7
    assert pilot.regressions(base,candidate,.02)==['resplan:room:iou']


def test_profiling_restores_functions_after_pipeline_exception():
    from ghai.nn import infer
    from ghai.realworld.stage5c_profile import PhaseProfiler
    original=infer.prepare_input
    with pytest.raises(RuntimeError,match='deliberate'):
        with PhaseProfiler():
            assert infer.prepare_input is not original
            raise RuntimeError('deliberate')
    assert infer.prepare_input is original


def test_no_second_pilot_even_if_the_first_was_stopped(tmp_path,monkeypatch):
    monkeypatch.setattr(pilot,'WORK',tmp_path)
    monkeypatch.setattr(pilot,'assert_protected',lambda:{'selected':{'sha256':'a'}})
    (tmp_path/'readiness.json').write_text(json.dumps({'passed':True,'knownPilotLeakageAfterExclusions':0,'rejectedExamples':23}))
    (tmp_path/'baseline-gate.json').write_text(json.dumps({'passed':True,'comparedOriginalDrawings':64,'modelSha256':'a'}))
    (tmp_path/'baseline-retention-v1').mkdir();(tmp_path/'baseline-retention-v1/results.json').write_text('{}')
    (tmp_path/'pilot-claim.json').write_text('{"status":"stopped"}')
    with pytest.raises(RuntimeError,match='already been claimed'):pilot.run()


def test_recovery_selects_complete_safe_checkpoint_without_training(tmp_path,monkeypatch):
    root=tmp_path/'experiments';directory=root/'one';directory.mkdir(parents=True)
    monkeypatch.setattr(pilot,'EXPERIMENTS',root);monkeypatch.setattr(pilot,'WORK',tmp_path)
    monkeypatch.setattr(pilot,'assert_protected',lambda:None)
    points=[]
    for step,safe,score in [(4,True,.7),(8,False,.9)]:
        path=directory/f'step-{step:03d}.pt';path.write_bytes(str(step).encode())
        points.append({'file':path.name,'sha256':sha(path),'criticalSelectionRegressions':[] if safe else ['wall'], 'meanMonitorIoU':score})
    (directory/'run.json').write_text(json.dumps({'checkpoints':points,'status':'stopped'}))
    assert pilot.finalize(directory)==directory
    assert (directory/'model.pt').read_bytes()==b'4'
    record=json.loads((directory/'run.json').read_text());assert record['researchOnly'] and not record['promotionAllowed']


@pytest.mark.parametrize('axis',['h','v'])
def test_experimental_arc_vectorization_preserves_search_scores(axis):
    from ghai.nn.extract import door_swing
    from ghai.realworld.stage5c_speed import vectorized_door_swing
    rng=np.random.default_rng(123)
    for density in (0.,.12,.5,1.):
        ink=rng.random((100,120))<density
        for box in ([10,20,50,27],[0,0,16,50],[-8,70,40,99],[3,3,5,5]):
            before=door_swing(ink,box,axis);after=vectorized_door_swing(ink,box,axis)
            assert after==before
