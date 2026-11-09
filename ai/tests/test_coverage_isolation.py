"""Independent original-plan attacks; no checkpoints, neural inference or training."""
from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[2]
GENERATOR=ROOT/'tools/tests/independent-coverage-plans.py'
_spec=importlib.util.spec_from_file_location('independent_coverage_plans',GENERATOR)
plans=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plans)
CLASSES=['background','wall','door','window','room']


def authored_evidence(index=0,mpp='authored'):
    spec=plans.plans()[index];gray,mask=plans.arrays(spec)
    from ghai.realworld.coverage_isolation_cache import json_sha256
    config={'classes':CLASSES,'inputSize':512}
    preprocessing={'kind':'independent-authored-full-mask','sourcePreserved':True,'adapt':False}
    protocol=json.loads((ROOT/'ai/experiments/coverage-isolation-v1/protocol.json').read_text())
    metadata={'schemaVersion':'ghai.coverage-arm/1','caseId':spec['id'],'arm':'oracle','coordinateFrame':'prepared-sheet-pixels','preparedSize':[gray.shape[1],gray.shape[0]],'sourceSize':[gray.shape[1],gray.shape[0]],'sourceToPrepared':np.eye(3).tolist(),'sourceSha256':hashlib.sha256(gray.tobytes()).hexdigest(),'sourceHashKind':'decoded-gray-array','processedBounds':[0,0,gray.shape[1],gray.shape[0]],'workResizeFactor':1.,'protocolSha256':json_sha256(protocol),'preprocessing':preprocessing,'preprocessingSha256':json_sha256(preprocessing),'model':{'kind':'oracle','name':'independent-authored-mask','classes':CLASSES,'inputSize':512,'config':config,'configSha256':json_sha256(config)},'parameters':{},'sampling':[], 'confounds':['Synthetic authored mask in full-source pixels; protocol network size is not a neural operation in this oracle.']}
    return {'arm':'oracle','workProbabilities':np.eye(5,dtype=np.float32)[mask], 'workGray':gray,'workToPrepared':np.eye(3,dtype=np.float64),'preparedSize':[gray.shape[1],gray.shape[0]],'coverage':np.ones(gray.shape,np.uint16),'metresPerPreparedPixel':spec['metresPerPixel'] if mpp=='authored' else mpp,'metadata':metadata}



@pytest.fixture
def bundle(tmp_path):
    plans.emit(tmp_path)
    return tmp_path,json.loads((tmp_path/'manifest.json').read_text())


def test_generator_is_original_source_and_existing_annotation_schema_only(bundle):
    from ghai.schemas import SheetAnnotation
    directory,manifest=bundle
    assert len(manifest['cases'])==3
    assert all(c['kind']=='synthetic-regression' for c in manifest['cases'])
    assert all(c['permissions']['training']=='denied' for c in manifest['cases'])
    for case in manifest['cases']:
        ann=SheetAnnotation.model_validate_json((directory/case['annotation']['path']).read_text())
        assert ann.houseId==case['caseId']
    courtyard=next(c for c in manifest['cases'] if c['caseId']=='river-courtyard-neck')
    assert courtyard['labelEligibility']['room']=='unknown'


def test_missing_tile_cannot_be_saved_as_full_source_evidence(tmp_path):
    from ghai.realworld.coverage_isolation_cache import EvidenceError,save_cache
    evidence=authored_evidence()
    evidence['coverage'][-80:,-96:]=0
    with pytest.raises(EvidenceError,match='[Uu]ncovered|coverage'):
        save_cache(tmp_path/'incomplete.npz',evidence)
    assert not (tmp_path/'incomplete.npz').exists()


@pytest.mark.parametrize('fault',['translated-work','anisotropic-work','singular-source'])
def test_contradictory_transforms_are_rejected_before_replay(fault):
    from ghai.realworld.coverage_isolation_cache import EvidenceError,validate_evidence
    evidence=authored_evidence();validate_evidence(evidence)
    if fault=='translated-work':evidence['workToPrepared'][0,2]=evidence['preparedSize'][0]*2
    elif fault=='anisotropic-work':evidence['workToPrepared'][0,0]=1.2
    else:evidence['metadata']['sourceToPrepared'][0]=[0,0,0]
    with pytest.raises(EvidenceError):validate_evidence(evidence)


def test_cache_pins_external_bytes_and_per_array_content(tmp_path):
    from ghai.realworld.coverage_isolation_cache import EvidenceError,load_cache,save_cache
    path=tmp_path/'case.npz';receipt=save_cache(path,authored_evidence())
    baseline=load_cache(path,receipt['sha256'])
    with np.load(path,allow_pickle=False) as archive:arrays={name:archive[name].copy() for name in archive.files}
    arrays['workGray'][0,0]=0
    damaged=tmp_path/'changed-array.npz';np.savez_compressed(damaged,**arrays)
    with pytest.raises(EvidenceError):load_cache(damaged,receipt['sha256'])
    with pytest.raises(EvidenceError,match='hash|shape|dtype'):load_cache(damaged)
    assert np.array_equal(load_cache(path,receipt['sha256'])['workGray'],baseline['workGray'])


def test_existing_even_empty_cache_is_never_deleted_or_overwritten(tmp_path):
    from ghai.realworld.coverage_isolation_cache import save_cache
    path=tmp_path/'preexisting-empty.npz';path.write_bytes(b'')
    with pytest.raises(FileExistsError):save_cache(path,authored_evidence())
    assert path.exists(), 'An immutable-cache refusal must not delete a preexisting empty file'
    assert path.read_bytes()==b''


def test_actual_tiler_fails_if_an_entire_final_tile_is_deliberately_dropped(monkeypatch):
    from ghai.realworld import stage6a_coverage
    from ghai.realworld.coverage_isolation import run_arms
    original=stage6a_coverage.windows
    monkeypatch.setattr(stage6a_coverage,'windows',lambda *a,**kw:original(*a,**kw)[:-1])
    gray,_=plans.arrays(plans.plans()[0]);size=48
    def supplied_callback(_):
        p=np.zeros((size,size,5),np.float32);p[...,0]=1;return p
    with pytest.raises((ValueError,AssertionError),match='[Uu]ncovered|coverage|tile'):
        run_arms(gray,supplied_callback,size,case_id='independent-tile-omission',adapt=False,tile_side=128,tile_overlap=24)


def test_identical_cached_inputs_replay_identical_canonical_geometry(tmp_path):
    from ghai.realworld.coverage_isolation_cache import save_cache,load_cache
    from ghai.realworld.coverage_isolation_replay import replay_arm,canonical_geometry
    evidence=authored_evidence();before=copy.deepcopy(evidence)
    live=replay_arm(evidence,now='2026-11-09T00:00:00Z')
    receipt=save_cache(tmp_path/'frozen.npz',evidence)
    repeated=replay_arm(load_cache(tmp_path/'frozen.npz',receipt['sha256']),now='2026-11-10T00:00:00Z')
    assert canonical_geometry(live)==canonical_geometry(repeated)
    assert live['status']=='ok' and live['houseModel'] is not None
    assert np.array_equal(evidence['workProbabilities'],before['workProbabilities'])
    assert live['conversionErrors']==repeated['conversionErrors']


@pytest.mark.parametrize('index,mpp',[(0,None),(2,None),(2,.025)])
def test_unknown_scale_and_no_wall_conversion_stay_explicit(index,mpp):
    from ghai.realworld.coverage_isolation_replay import replay_arm
    result=replay_arm(authored_evidence(index,mpp),now='2026-11-09T00:00:00Z')
    assert result['status']=='conversion-failed'
    assert result['annotation'] and result['normalizedPlan']
    assert result['houseModel'] is None
    assert result['conversionErrors'] and result['failures']
    assert any(f['stage']=='conversion' for f in result['failures'])


def test_manifest_rejects_same_bytes_after_family_and_split_relabelling(bundle):
    from ghai.realworld.coverage_isolation_data import ManifestError,validate_manifest
    directory,manifest=bundle
    validate_manifest(manifest,directory)
    reserved=copy.deepcopy(manifest['cases'][0]);reserved.update(caseId='new-name',familyId='invented-new-family',sourceGroup='invented-provider',split='final',priorExposure='unseen')
    attacked={**manifest,'cases':[manifest['cases'][0],reserved]}
    with pytest.raises(ManifestError):validate_manifest(attacked,directory)


def test_manifest_rejects_same_family_even_when_all_asset_hashes_differ(bundle):
    from ghai.realworld.coverage_isolation_data import ManifestError,validate_manifest
    directory,manifest=bundle
    a,b=copy.deepcopy(manifest['cases'][:2]);b.update(familyId=a['familyId'],split='final',priorExposure='unseen')
    with pytest.raises(ManifestError):validate_manifest({**manifest,'cases':[a,b]},directory)


def test_manifest_verifies_hashes_instead_of_trusting_relabelled_strings(bundle):
    from ghai.realworld.coverage_isolation_data import ManifestError,validate_manifest
    directory,manifest=bundle;manifest['cases'][0]['source']['sha256']='1'*64
    with pytest.raises(ManifestError):validate_manifest(manifest,directory)


def test_training_exclusion_still_blocks_identical_image_under_new_ids(bundle,tmp_path):
    from ghai.realworld.coverage_isolation_data import write_reservations
    from ghai.benchmark.manifest import assert_training_disjoint
    directory,manifest=bundle;reservations=tmp_path/'reserved';reservations.mkdir()
    write_reservations(reservations/'coverage.json',manifest)
    unrelated=SimpleNamespace(exampleId='renamed-training-item',dataset='invented-dataset',sourceId='renamed-family',metadata={})
    image=directory/manifest['cases'][0]['source']['path']
    with pytest.raises(ValueError,match='leakage|reserved'):
        assert_training_disjoint([(image,None,unrelated)],manifests=reservations)


def metric_inputs():
    from ghai.schemas import SheetAnnotation
    spec=plans.plans()[0]
    reference=SheetAnnotation.model_validate(plans.annotation(spec)).model_dump(by_alias=True)
    case={'caseId':spec['id'],'familyId':'independent-'+spec['id'],'sheetId':reference['documentId'],'kind':'synthetic-regression','labelEligibility':{name:'complete' for name in ('room','wall','door','window')}}
    arm={'status':'conversion-failed','annotation':copy.deepcopy(reference),'houseModel':None,'reconstructionFrames':[],'conversionErrors':['independent explicit test conversion failure'],'warnings':[],'provenance':{'sourceToPrepared':np.eye(3).tolist()}}
    provenance=copy.deepcopy(authored_evidence()['metadata']);provenance['arm']='A'
    case['source']={'sha256':provenance['sourceSha256']}
    arm.update(caseId=case['caseId'],arm='A',provenance=provenance)
    return case,reference,arm,[spec['width'],spec['height']]


def test_duplicate_semantic_room_counts_as_false_positive_not_a_second_match():
    from ghai.realworld.coverage_isolation_metrics import evaluate_case
    case,reference,arm,size=metric_inputs()
    room=copy.deepcopy(next(o for o in arm['annotation']['objects'] if o['label']=='room'));room['id']='independent-duplicate-room'
    arm['annotation']['objects'].append(room)
    report=evaluate_case(case,reference,{'A':arm},source_to_prepared=np.eye(3),prepared_size=size)
    scores=report['arms']['A']['extraction']['classes']['room']['instances']
    assert scores['groundTruth']==scores['matched']==3
    assert scores['predicted']==4 and len(scores['falsePositiveIds'])==1
    assert scores['precision']==pytest.approx(.75)


def test_missing_reference_class_stays_unavailable_while_complete_empty_class_is_explicit():
    from ghai.realworld.coverage_isolation_metrics import evaluate_case
    case,reference,arm,size=metric_inputs();case['labelEligibility']['door']='unknown'
    reference['objects']=[o for o in reference['objects'] if o['label']!='door']
    report=evaluate_case(case,reference,{'A':arm},source_to_prepared=np.eye(3),prepared_size=size)
    classes=report['arms']['A']['extraction']['classes']
    assert classes['door']['eligible'] is False and classes['door']['instances'] is None
    assert classes['window']['eligible'] is True
    assert classes['window']['instances']['groundTruth']==classes['window']['instances']['predicted']==0
    assert classes['window']['instances']['recall'] is None
    assert classes['window']['instances']['f1'] is None


def test_failed_conversion_and_missing_arms_remain_in_pair_denominators():
    from ghai.realworld.coverage_isolation_metrics import evaluate_case,aggregate_cases
    case,reference,arm,size=metric_inputs()
    report=evaluate_case(case,reference,{'A':arm},source_to_prepared=np.eye(3),prepared_size=size)
    summary=aggregate_cases([report])
    assert summary['allCases']['caseCount']==1
    assert summary['allCases']['arms']['A']['failedReplayCaseIds']==[case['caseId']]
    assert summary['allCases']['arms']['B']['missingArmCaseIds']==[case['caseId']]
    reconstruction=summary['allCases']['arms']['A']['stages']['reconstruction']['room']
    assert reconstruction['eligibleCaseCount']==1 and reconstruction['scoredCaseCount']==0
    assert reconstruction['meanMetrics'] is None
    pair=summary['allCases']['pairs']['A-to-B']['reconstruction']['room']
    assert pair['comparedCaseCount']==0 and pair['delta'] is None
    assert pair['incompleteCaseIds']==[case['caseId']]
    assert summary['families'][case['familyId']]['caseCount']==1


def test_arm_a_matches_actual_production_finish_at_noninteger_work_scale(tmp_path):
    import cv2
    from ghai.nn.infer import prepare_input,finish
    from ghai.realworld.coverage_isolation import run_arms
    from ghai.realworld.coverage_isolation_replay import replay_arm
    gray,_=plans.arrays(plans.plans()[0]);network=64
    labels=np.zeros((network,network),np.uint8)
    labels[8:56,8:56]=4
    labels[4:8,4:60]=labels[56:60,4:60]=1
    labels[4:60,4:8]=labels[4:60,56:60]=1
    labels[8:56,30:34]=1
    p_small=np.eye(5,dtype=np.float32)[labels]
    def callback(_gray):return p_small.copy()
    evidence=run_arms(gray,callback,network,case_id='independent-production-parity',metres_per_prepared_pixel=.025,adapt=False,max_side=173,tile_side=128,tile_overlap=24)['A']
    crop,(cx,cy),diag=prepare_input(gray,network,adapt=False)
    factor=173/max(crop.shape)
    assert factor<1 and factor!=round(factor) and (cx or cy)
    work=cv2.resize(crop,(round(crop.shape[1]*factor),round(crop.shape[0]*factor)),interpolation=cv2.INTER_AREA)
    assert np.array_equal(evidence['workGray'],work)
    assert evidence['metadata']['workResizeFactor']==factor
    model=evidence['metadata']['model'];case_id=evidence['metadata']['caseId']
    meta={'cx':cx,'cy':cy,'f':factor,'diag':diag,'rect':None,'runId':model.get('runId'),'lineage':model.get('lineage',{}),'imageName':evidence['metadata'].get('imageName',case_id+'.png'),'imageSha256':evidence['metadata']['sourceSha256'],'sourceSize':[gray.shape[1],gray.shape[0]],'sourceToPrepared':np.eye(3).tolist()}
    production=finish(p_small,gray,crop,work,meta,tmp_path/'actual-production','actual',mpp=.025,house_id=case_id)
    replay=replay_arm(evidence)
    assert replay['status']=='ok',replay['failures']
    assert production['house']['ok'] is True
    left,right=copy.deepcopy(production['houseModel']),copy.deepcopy(replay['houseModel'])
    left['source'].pop('importedAt');right['source'].pop('importedAt')
    assert left==right
    assert replay['warnings']==production['warnings']+production.get('houseWarnings',[])
    assert replay['conversionErrors']==production['house']['errors']==[]


def invoke_cli(directory,manifest_name,out_name,mode,extra_args=()):
    env=os.environ.copy();env['PYTHONPATH']=str(ROOT/'ai')
    out=directory/out_name
    command=[sys.executable,'-m','ghai.realworld.coverage_isolation','--manifest',str(directory/manifest_name),'--protocol',str(ROOT/'ai/experiments/coverage-isolation-v1/protocol.json'),'--private-root',str(directory),'--out',str(out),'--mode',mode]
    command.extend(extra_args)
    process=subprocess.run(command,cwd=ROOT,env=env,capture_output=True,text=True,timeout=90)
    report=json.loads((out/'report.json').read_text())
    return process,report


def test_actual_oracle_cli_retains_all_original_cases_and_conversion_failure(bundle):
    directory,_=bundle
    process,report=invoke_cli(directory,'manifest.json','oracle-output','oracle')
    assert process.returncode==2,process.stderr+process.stdout
    assert report['status']=='partial'
    assert report['realWorldAccuracyClaim'] is False
    assert len(report['cases'])==report['metrics']['allCases']['caseCount']==3
    assert report['availability']['genuineFamilies']==0
    assert report['availability']['missingGenuineDiagnosticFamilies']==24
    failed=next(c for c in report['cases'] if c['caseId']=='open-space-no-usable-wall')
    assert failed['status']=='completed-with-failures'
    assert failed['arms']['oracle']['houseModel'] is None
    assert failed['arms']['oracle']['conversionErrors']
    courtyard=next(c for c in report['cases'] if c['caseId']=='river-courtyard-neck')
    assert courtyard['metrics']['reference']['room']['eligible'] is False
    assert report['metrics']['allCases']['pairs']['A-to-B']['reconstruction']['room']['delta'] is None


@pytest.mark.parametrize('mode,manifest_name',[('oracle','empty-manifest.json'),('model','manifest.json')])
def test_empty_intake_and_missing_weights_cli_are_blocked_without_model_state_changes(bundle,mode,manifest_name):
    directory,_=bundle
    selection=ROOT/'ai/runs/active-model.json';before=selection.read_bytes() if selection.exists() else None
    process,report=invoke_cli(directory,manifest_name,'blocked-'+mode,mode)
    assert process.returncode==2
    assert report['status']=='blocked' and report['realWorldAccuracyClaim'] is False
    assert report['problems']
    assert (selection.read_bytes() if selection.exists() else None)==before
    if mode=='model':
        assert len(report['cases'])==3
        assert all(c['status']=='blocked' for c in report['cases'])
        assert report['metrics']['allCases']['caseCount']==3
        assert 'checkpoint' in json.dumps(report['problems']).lower()


def test_cli_bad_oracle_keeps_failed_case_in_metric_planned_denominator(bundle):
    from PIL import Image
    directory,manifest=bundle
    case=manifest['cases'][0];path=directory/case['oracle']['path']
    Image.new('L',(2,2),0).save(path)
    case['oracle']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (directory/'bad-oracle-manifest.json').write_text(json.dumps(manifest))
    process,report=invoke_cli(directory,'bad-oracle-manifest.json','failed-case-output','oracle')
    assert process.returncode==2
    assert len(report['cases'])==3
    failed=next(c for c in report['cases'] if c['caseId']==case['caseId'])
    assert failed['status']=='failed' and failed['problems']
    assert report['metrics']['allCases']['caseCount']==3, 'Pre-replay exceptions must not remove a planned family from metric denominators'


def test_mismatched_checkpoint_blocks_every_planned_case_without_loading_weights(bundle):
    directory,_=bundle;inert=directory/'inert-checkpoint-identity';inert.mkdir()
    (inert/'model.pt').write_bytes(b'not model weights: independent hash-rejection fixture')
    (inert/'run.json').write_text(json.dumps({'status':'evaluated','config':{'inputSize':512,'classes':CLASSES}}))
    process,report=invoke_cli(directory,'manifest.json','bad-checkpoint-output','model',('--checkpoint',str(inert),'--checkpoint-sha256','0'*64))
    assert process.returncode==2 and report['status']=='blocked'
    assert len(report['cases'])==report['metrics']['allCases']['caseCount']==3
    assert all(c['status']=='blocked' for c in report['cases'])
    assert 'hash' in json.dumps(report['problems']).lower() or 'identity' in json.dumps(report['problems']).lower()
