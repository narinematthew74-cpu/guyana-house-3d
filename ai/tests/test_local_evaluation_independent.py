"""Independent handoff/intake/offline-review attacks; never neural accuracy."""
from __future__ import annotations
import copy
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[2]
FIXTURES=Path(__file__).parent/'fixtures/local-evaluation'
SCENARIO=json.loads((FIXTURES/'independent-review-scenario.json').read_text())
PROTOCOL=ROOT/'ai/experiments/coverage-isolation-v1/protocol.json'


def fingerprint_tree(path):
    return {p.relative_to(path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in path.rglob('*') if p.is_file() and not p.is_symlink()}


@pytest.fixture
def local_repo(tmp_path):
    repo=tmp_path/'local-repo';runs=repo/'ai/runs';runs.mkdir(parents=True)
    protocol=repo/'ai/experiments/coverage-isolation-v1/protocol.json';protocol.parent.mkdir(parents=True);protocol.write_bytes(PROTOCOL.read_bytes())
    config=json.loads(PROTOCOL.read_text())
    for name,license_class in [('R20260101-existing-pin','commercial_compatible'),('R20261109-new-research','research_only')]:
        run=runs/name;run.mkdir();(run/'model.pt').write_bytes(('INERT identity-only fixture; never loaded '+name).encode())
        (run/'run.json').write_text(json.dumps({'runId':name,'status':'evaluated','config':{'inputSize':config['inputSize'],'classes':config['classes'],'arch':'unet-v1','base':16},'lineage':{'licenceClass':license_class}}))
    chosen=runs/'R20260101-existing-pin'
    (runs/'active-model.json').write_text(json.dumps({'runId':chosen.name,'sha256':hashlib.sha256((chosen/'model.pt').read_bytes()).hexdigest(),'selectedAt':'2026-11-09T00:00:00Z'}))
    project=repo/'projects/owner-project.json';project.parent.mkdir();project.write_text('{"ownerCorrection":"keep exact bytes and spacing"}\n')
    return repo,protocol,project


@pytest.mark.parametrize('fault,expected',[('missing','No existing'),('stale','missing'),('tampered','hash mismatch'),('path','safe child'),('protocol','inputSize differs')])
def test_preflight_refuses_invalid_pin_without_touching_model_or_project(local_repo,fault,expected):
    from ghai.realworld.coverage_local import inspect_local,verify_unchanged
    repo,protocol,project=local_repo;pin=repo/'ai/runs/active-model.json'
    value=json.loads(pin.read_text())
    if fault=='missing':pin.unlink()
    elif fault=='stale':value['runId']='R20990101-not-present';pin.write_text(json.dumps(value))
    elif fault=='tampered':(repo/'ai/runs'/value['runId']/'model.pt').write_bytes(b'TAMPERED INERT IDENTITY TEST')
    elif fault=='path':value['runId']='../../outside';pin.write_text(json.dumps(value))
    else:
        data=json.loads(protocol.read_text());data['inputSize']//=2;protocol.write_text(json.dumps(data))
    before=fingerprint_tree(repo)
    report=inspect_local(repo,protocol_path=protocol,protect_files=[project])
    assert report['status']=='blocked' and report['model'] is None
    assert any(expected.lower() in p.lower() for p in report['problems']),report['problems']
    assert fingerprint_tree(repo)==before
    assert verify_unchanged(report)['unchanged'] is True


def test_existing_pin_wins_over_newer_research_and_environment_override(local_repo,monkeypatch):
    from ghai.realworld.coverage_local import inspect_local,verify_unchanged
    repo,protocol,project=local_repo;before=fingerprint_tree(repo)
    monkeypatch.setenv('GHAI_MODEL_RUN','R20261109-new-research')
    report=inspect_local(repo,protocol_path=protocol,protect_files=[project])
    assert report['model']['runId']=='R20260101-existing-pin'
    assert report['model']['modelLoaded'] is False
    assert report['model']['checkpointContentsInspected'] is False
    assert all(not item['importExecuted'] for item in report['dependencies'].values())
    assert not any('new-research' in item['path'] for item in report['inputs'])
    assert verify_unchanged(report)['unchanged'] and fingerprint_tree(repo)==before


def test_pinned_symlink_escape_is_not_hashed(local_repo,tmp_path,monkeypatch):
    from ghai.realworld import coverage_local
    repo,protocol,_=local_repo;runs=repo/'ai/runs';outside=tmp_path/'outside-run';outside.mkdir()
    (outside/'model.pt').write_bytes(b'PRIVATE OUTSIDE MODEL MUST NOT BE OPENED');(outside/'run.json').write_text('{}')
    (runs/'R-escape').symlink_to(outside,target_is_directory=True)
    (runs/'active-model.json').write_text(json.dumps({'runId':'R-escape','sha256':'a'*64}))
    hashed=[];original=coverage_local._sha256
    def observe(path):hashed.append(Path(path).resolve());return original(path)
    monkeypatch.setattr(coverage_local,'_sha256',observe)
    report=coverage_local.inspect_local(repo,protocol_path=protocol)
    assert report['status']=='blocked' and report['model'] is None
    assert any('escaped' in p for p in report['problems'])
    assert not any(outside==p or outside in p.parents for p in hashed)


@pytest.fixture
def private_inputs(tmp_path):
    directory=tmp_path/'private-inputs';directory.mkdir()
    for name in ['selected.png','other.png']:
        image=Image.new('L',(128,96),255);draw=ImageDraw.Draw(image);draw.rectangle([12,10,116,86],outline=0,width=4);draw.line([64,10,64,86],fill=0,width=4);image.save(directory/name)
    return directory


def fill_intake_identity(config):
    for i,case in enumerate(config['cases']):
        case.update(familyId=f'independent-family-{i}',sourceGroup=f'independent-author-{i}',kind='synthetic-regression',sheetId=f'independent-sheet-{i}',floorId='ground',viewId='L0')
    return config


@pytest.mark.parametrize('permission',['unknown','denied'])
def test_unknown_or_denied_rights_never_open_source_bytes(private_inputs,monkeypatch,permission):
    from ghai.realworld import coverage_intake
    config=fill_intake_identity(coverage_intake.create_template(private_inputs,files=['selected.png']))
    config['cases'][0]['permissions']['evaluation']=permission
    import builtins
    selected=(private_inputs/'selected.png').resolve();opened=[];before=fingerprint_tree(private_inputs)
    original_path_open=Path.open;original_builtin_open=builtins.open;original_image_open=Image.open
    def record(value):
        if isinstance(value,(str,Path)) and Path(value).resolve()==selected:opened.append(str(value))
    def path_open(path,*args,**kwargs):record(path);return original_path_open(path,*args,**kwargs)
    def builtin_open(path,*args,**kwargs):record(path);return original_builtin_open(path,*args,**kwargs)
    def image_open(path,*args,**kwargs):record(path);return original_image_open(path,*args,**kwargs)
    with monkeypatch.context() as spy:
        spy.setattr(Path,'open',path_open);spy.setattr(builtins,'open',builtin_open);spy.setattr(Image,'open',image_open)
        result=coverage_intake.prepare_intake(config,private_inputs)
    assert result['readiness']['status']=='blocked' and result['manifest']['cases']==[]
    assert result['readiness']['selectedCaseCount']==result['readiness']['pendingCaseCount']==1
    assert opened==[] and fingerprint_tree(private_inputs)==before


def test_unknown_scale_and_classes_are_retained_instead_of_guessed(private_inputs):
    from ghai.realworld.coverage_intake import create_template,prepare_intake
    config=fill_intake_identity(create_template(private_inputs,files=['selected.png']));config['cases'][0]['permissions']['evaluation']='granted'
    before=fingerprint_tree(private_inputs);result=prepare_intake(config,private_inputs)
    assert result['manifest']['cases'][0]['scale']=={'metresPerPixel':None,'coordinateFrame':'prepared-sheet-pixels','basis':'unknown','evidence':None}
    assert set(result['manifest']['cases'][0]['labelEligibility'].values())=={'unknown'}
    assert fingerprint_tree(private_inputs)==before


@pytest.mark.parametrize('path',['../outside.png','/absolute/private.png','C:\\Private\\source.png'])
def test_explicit_intake_paths_cannot_escape_private_root(private_inputs,path):
    from ghai.realworld.coverage_intake import IntakeError,create_template
    with pytest.raises(IntakeError):create_template(private_inputs,files=[path])


def test_directory_discovery_is_nonrecursive_and_symlink_escape_is_refused(private_inputs,tmp_path):
    from ghai.realworld.coverage_intake import IntakeError,create_template
    nested=private_inputs/'nested';nested.mkdir();(nested/'hidden.png').write_bytes((private_inputs/'selected.png').read_bytes())
    config=create_template(private_inputs,directory='.')
    assert {c['source']['path'] for c in config['cases']}=={'selected.png','other.png'}
    outside=tmp_path/'outside.png';outside.write_bytes(b'PRIVATE OUTSIDE SOURCE')
    (private_inputs/'escape.png').symlink_to(outside)
    with pytest.raises(IntakeError):create_template(private_inputs,directory='.')


def test_expected_source_hash_is_not_silently_replaced(private_inputs):
    from ghai.realworld.coverage_intake import create_template,prepare_intake
    config=fill_intake_identity(create_template(private_inputs,files=['selected.png']));case=config['cases'][0];case['permissions']['evaluation']='granted';case['source']['sha256']='f'*64
    result=prepare_intake(config,private_inputs)
    assert result['readiness']['status']=='blocked' and result['manifest']['cases']==[]
    assert result['config']['cases'][0]['source']['sha256']=='f'*64
    assert any('sha' in p.lower() or 'hash' in p.lower() or 'identity' in p.lower() for p in result['readiness']['cases'][0]['problems'])


def independent_report():
    """Author a saved-evidence UI fixture; its geometry is not a neural result."""
    scenario=copy.deepcopy(SCENARIO);size=scenario['preparedSize'];source=scenario['sourceSize'];matrix=scenario['sourceToPrepared'];bad=scenario['maliciousText']
    house={'schemaVersion':1,'id':'independent-cedar-house','name':'Private house name','units':'meters','defaults':{'wallHeight':2.8,'wallThickness':.16},'walls':[{'id':f'w-{i}','start':a,'end':b,'exterior':True} for i,(a,b) in enumerate([([0,0],[12,0]),([12,0],[12,8]),([12,8],[0,8]),([0,8],[0,0])])],'openings':[],'rooms':[{'id':'r-west','name':'Private west name','polygon':[[.6,.6],[5.8,.6],[5.8,7.4],[.6,7.4]]},{'id':'r-east','name':'Private east name','polygon':[[6.2,.6],[11.4,.6],[11.4,7.4],[6.2,7.4]]}],'roof':{'type':'gable','pitchDeg':28,'overhang':.45,'ridgeAxis':'z'},'source':{'fileName':scenario['privateSentinels'][3],'privateSource':scenario['privateSentinels'][0]}}
    objects=[*scenario['rooms'],scenario['wall']]
    trace={'schemaVersion':'ghai.recognition-trace/1','coordinateFrame':'prepared-sheet-pixels','sourceCoordinateFrame':'exif-oriented-source-pixels','sourceSize':source,'preparedSize':size,'sourceToPrepared':matrix,'processedBounds':[0,0,*size],'processedSourcePolygon':[[0,0],[480,0],[480,320],[0,320]],'sourceAreaFraction':1,'counts':{'rawComponents':3,'afterMorphology':3,'afterClosure':3,'extracted':3,'normalized':3,'reconstructed':2},'candidates':[scenario['candidate']],'omittedCandidates':0,'notes':['Authored display fixture only',bad]}
    arms={}
    for name in ['A','B']:
        ann={'image':{'file':scenario['privateSentinels'][3],'width':size[0],'height':size[1]},'objects':copy.deepcopy(objects)}
        if name=='B':ann['objects'][0]['geometry']['points'][1][0]-=2
        arms[name]={'status':'ok','annotation':ann,'houseModel':copy.deepcopy(house),'reconstructionFrames':[],'recognitionTrace':copy.deepcopy(trace),'metresPerPreparedPixel':.05,'provenance':{'coordinateFrame':'prepared-sheet-pixels','preparedSize':size,'sourceSize':source,'sourceToPrepared':matrix,'sourceSha256':hashlib.sha256(b'independent-authored-source-identity').hexdigest(),'sourcePath':scenario['privateSentinels'][3],'model':{'path':scenario['privateSentinels'][4],'rawModelBytes':scenario['privateSentinels'][1]}},'warnings':[bad,scenario['privateSentinels'][3]],'conversionErrors':[],'failures':[],'rawCacheBytes':scenario['privateSentinels'][2]}
    facts={name:{'eligible':name in ('wall','room'),'declaredComplete':name in ('wall','room'),'status':'scored' if name in ('wall','room') else 'unknown-reference-class','count':2 if name=='room' else 1 if name=='wall' else None} for name in ('room','wall','door','window')}
    first={'caseId':'paired-cedar','familyId':'independent-cedar-family','kind':'synthetic-regression','status':'completed','problems':[bad],'arms':arms,'metrics':{'reference':facts}}
    blocked={'caseId':'blocked-unscaled','familyId':'independent-blocked-family','kind':'synthetic-regression','status':'blocked','problems':['Missing scale and permission: '+scenario['privateSentinels'][3]],'arms':{}}
    unknown_arm={'status':'conversion-failed','annotation':{'image':{'width':120,'height':80},'objects':[{'id':'unknown-room','label':'room','geometry':{'type':'polygon','points':[[10,10],[110,10],[110,70],[10,70]]}}]},'provenance':{'preparedSize':[120,80],'sourceSize':None,'sourceToPrepared':None},'metresPerPreparedPixel':None,'conversionErrors':['Unknown scale; no 3D conversion'],'warnings':[],'failures':[],'recognitionTrace':None,'houseModel':None}
    unknown={'caseId':'frame-unknown','familyId':'independent-frame-family','kind':'synthetic-regression','status':'completed-with-failures','problems':[],'arms':{'oracle':unknown_arm}}
    return {'schemaVersion':'ghai.coverage-isolation-report/1','researchOnly':True,'trainingAllowed':False,'productionChangesAllowed':False,'realWorldAccuracyClaim':False,'status':'partial','mode':'cache','scope':'Original authored display records; no neural inference','problems':[],'cases':[first,blocked,unknown],'metrics':None,'availability':{'genuineFamilies':0,'targetDiagnosticFamilies':24,'missingGenuineDiagnosticFamilies':24},'intake':{'sourceBytes':scenario['privateSentinels'][0]},'rawSourceImage':scenario['privateSentinels'][0],'model':{'rawBytes':scenario['privateSentinels'][1]}}


@pytest.fixture
def review_file(tmp_path):
    path=tmp_path/'authored-review-report.json';path.write_text(json.dumps(independent_report()))
    return path


class Scripts(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=False);self.scripts=[];self.attributes=[];self.active=None
    def handle_starttag(self,tag,attrs):
        self.attributes.append((tag,dict(attrs)))
        if tag=='script':self.active={'attrs':dict(attrs),'data':''};self.scripts.append(self.active)
    def handle_endtag(self,tag):
        if tag=='script':self.active=None
    def handle_data(self,data):
        if self.active is not None:self.active['data']+=data


def test_offline_html_escapes_script_closers_and_pins_its_no_network_script(review_file,tmp_path):
    import base64
    from ghai.realworld.coverage_review import generate_review
    output=tmp_path/'review.html';before=review_file.read_bytes();receipt=generate_review(review_file,output)
    html=output.read_text();parsed=Scripts();parsed.feed(html)
    assert receipt['caseCount']==3 and receipt['sourceRastersIncluded'] is False
    assert review_file.read_bytes()==before
    assert len(parsed.scripts)==2
    encoded=next(s['data'] for s in parsed.scripts if s['attrs'].get('type')=='application/json')
    assert '<script' not in encoded and '</script' not in encoded
    data=json.loads(encoded);assert data['cases'][0]['problems']==[SCENARIO['maliciousText']]
    assert not any(a.get('id')=='independent-injected-img' for _,a in parsed.attributes)
    executable=next(s['data'] for s in parsed.scripts if s['attrs'].get('type')!='application/json')
    digest=base64.b64encode(hashlib.sha256(executable.encode()).digest()).decode()
    csp=next(a['content'] for tag,a in parsed.attributes if tag=='meta' and a.get('http-equiv')=='Content-Security-Policy')
    assert "default-src 'none'" in csp and "connect-src 'none'" in csp and "img-src 'none'" in csp
    assert 'sha256-'+digest in csp
    assert not any(tag=='script' and a.get('src') for tag,a in parsed.attributes)


@pytest.mark.parametrize('fault',['duplicate-case','nonfinite','frame-conflict'])
def test_malformed_saved_reports_are_refused(review_file,tmp_path,fault):
    from ghai.realworld.coverage_review import ReviewError,generate_review
    data=independent_report()
    if fault=='duplicate-case':data['cases'][1]['caseId']=data['cases'][0]['caseId']
    elif fault=='nonfinite':data['cases'][0]['arms']['A']['annotation']['objects'][0]['geometry']['points'][0][0]=float('nan')
    else:data['cases'][0]['arms']['A']['provenance']['preparedSize']=[241,160]
    review_file.write_text(json.dumps(data));out=tmp_path/'refused.html'
    with pytest.raises(ReviewError):generate_review(review_file,out)
    assert not out.exists()


def test_portable_zip_is_allowlisted_private_geometry_without_raw_bytes_or_paths(review_file,tmp_path):
    from ghai.realworld.coverage_review_bundle import build_bundle,verify_bundle,unpack_bundle
    before=review_file.read_bytes();archive=tmp_path/'review.zip';receipt=build_bundle(review_file,archive)
    checked=verify_bundle(archive)
    assert receipt['sha256']==checked['sha256']
    assert checked['authenticityVerified'] is False and checked['integrityOnly'] is True
    with zipfile.ZipFile(archive) as z:
        assert set(z.namelist())=={'manifest.json','report.json','review.html'}
        bodies=[z.read(name) for name in z.namelist()]
        exported=json.loads(z.read('report.json'))
    for secret in SCENARIO['privateSentinels']:
        assert all(secret.encode() not in body and json.dumps(secret)[1:-1].encode() not in body for body in bodies)
    assert all(SCENARIO['maliciousText'].encode() not in body for body in bodies)
    assert exported['cases'][0]['arms']['A']['houseModel']['roof']['ridgeAxis']=='z'
    assert len(exported['cases'])==3 and exported['cases'][1]['status']=='blocked'
    destination=tmp_path/'unpacked';unpack_bundle(archive,destination)
    assert {p.name for p in destination.iterdir()}=={'manifest.json','report.json','review.html'}
    assert review_file.read_bytes()==before


def run_node_review(html_path,conflict=False,identity=False):
    command=['node',str(FIXTURES/'node-dom-review-harness.js'),str(html_path)]+(['identity-conflict'] if identity else ['conflict'] if conflict else [])
    process=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=15)
    assert process.returncode==0,process.stderr+process.stdout
    return json.loads(process.stdout)


def test_actual_inline_javascript_changes_cases_frames_layers_and_candidate_focus(review_file,tmp_path):
    from ghai.realworld.coverage_review import generate_review
    html=tmp_path/'events.html';generate_review(review_file,html);result=run_node_review(html)
    assert result['caseCount']==3 and result['sourceTransformChecked'] is True
    assert result['networkRequests']==0 and result['scriptInjectionExecuted'] is False


def test_prepared_overlay_refuses_different_registrations_but_source_view_maps_both(review_file,tmp_path):
    from ghai.realworld.coverage_review import generate_review
    report=independent_report();arm=report['cases'][0]['arms']['B']
    arm['provenance']['sourceToPrepared']=[[1,0,0],[0,1,0],[0,0,1]]
    arm['recognitionTrace']['sourceToPrepared']=arm['provenance']['sourceToPrepared']
    arm['recognitionTrace']['processedSourcePolygon']=[[0,0],[240,0],[240,160],[0,160]];arm['recognitionTrace']['sourceAreaFraction']=.25
    review_file.write_text(json.dumps(report));html=tmp_path/'different-frame.html';generate_review(review_file,html)
    assert run_node_review(html,conflict=True)['conflictFallback'] is True


def test_integrity_proof_detects_same_length_project_tampering(local_repo):
    from ghai.realworld.coverage_local import inspect_local,verify_unchanged
    repo,protocol,project=local_repo;inspection=inspect_local(repo,protocol_path=protocol,mode='oracle',protect_files=[project])
    raw=project.read_bytes();project.write_bytes(raw.replace(b'keep',b'LOSE'))
    assert project.stat().st_size==len(raw)
    proof=verify_unchanged(inspection)
    assert proof['unchanged'] is False
    assert any(row['path']==str(project) and row['unchanged'] is False for row in proof['files'])


def altered_zip(source,destination,attack):
    import copy as copying
    from ghai.realworld.coverage_review_bundle import MAX_REPORT_BYTES
    with zipfile.ZipFile(source) as z:
        entries=[(copying.copy(info),z.read(info)) for info in z.infolist()];comment=z.comment
    if attack=='path':
        info=zipfile.ZipInfo('../escaped-owner-file');info.create_system=3;info.external_attr=0o100600<<16;info.compress_type=zipfile.ZIP_DEFLATED;entries.append((info,b'UNAUTHORIZED RAW SOURCE'))
    elif attack=='duplicate':entries.append(entries[0])
    else:
        for info,body in list(entries):
            if info.filename!='report.json':continue
            index=next(i for i,(item,_) in enumerate(entries) if item.filename=='report.json')
            if attack=='hash':entries[index]=(info,body+b' ')
            elif attack=='size':entries[index]=(info,b' '*(MAX_REPORT_BYTES+1))
            elif attack=='symlink':info.external_attr=0o120777<<16
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        with zipfile.ZipFile(destination,'w') as z:
            for info,body in entries:z.writestr(info,body)
            z.comment=comment
    if attack=='trailing':
        with destination.open('ab') as file:file.write(b'UNDECLARED TRAILING SOURCE DATA')


@pytest.mark.parametrize('attack',['path','duplicate','hash','size','symlink','trailing'])
def test_zip_attacks_are_refused_before_unpacking(review_file,tmp_path,attack):
    from ghai.realworld.coverage_review_bundle import BundleError,build_bundle,verify_bundle,unpack_bundle
    good=tmp_path/'good.zip';build_bundle(review_file,good);bad=tmp_path/'bad.zip';altered_zip(good,bad,attack)
    with pytest.raises(BundleError):verify_bundle(bad)
    destination=tmp_path/'must-not-exist'
    with pytest.raises(BundleError):unpack_bundle(bad,destination)
    assert not destination.exists() and not (tmp_path/'escaped-owner-file').exists()


def test_export_never_overwrites_existing_empty_zip_or_unpack_directory(review_file,tmp_path):
    from ghai.realworld.coverage_review_bundle import build_bundle,unpack_bundle
    existing=tmp_path/'existing.zip';existing.write_bytes(b'')
    with pytest.raises(FileExistsError):build_bundle(review_file,existing)
    assert existing.exists() and existing.read_bytes()==b''
    good=tmp_path/'new.zip';build_bundle(review_file,good);destination=tmp_path/'owner-directory';destination.mkdir();sentinel=destination/'owner.txt';sentinel.write_bytes(b'OWNER BYTES')
    with pytest.raises(FileExistsError):unpack_bundle(good,destination)
    assert sentinel.read_bytes()==b'OWNER BYTES' and {p.name for p in destination.iterdir()}=={'owner.txt'}


@pytest.mark.parametrize('mode',['oracle','model-missing-pin'])
def test_actual_local_run_keeps_inputs_pin_and_project_bytes_and_exports_blocked_cases(local_repo,tmp_path,mode):
    import importlib.util
    import os
    from ghai.realworld.coverage_review_bundle import verify_bundle
    repo,protocol,project=local_repo;inputs=tmp_path/'authored-inputs'
    spec=importlib.util.spec_from_file_location('original_local_handoff_controls',ROOT/'tools/tests/independent-coverage-plans.py');generator=importlib.util.module_from_spec(spec);spec.loader.exec_module(generator);generator.emit(inputs)
    if mode=='model-missing-pin':(repo/'ai/runs/active-model.json').unlink()
    before_repo,before_inputs=fingerprint_tree(repo),fingerprint_tree(inputs);out=tmp_path/'local-output'
    command=[sys.executable,'-m','ghai.realworld.coverage_local','run','--repo-root',str(repo),'--protocol',str(protocol),'--manifest',str(inputs/'manifest.json'),'--private-root',str(inputs),'--out',str(out),'--mode','model' if mode=='model-missing-pin' else 'oracle','--protect-file',str(project)]
    env=os.environ.copy();env['PYTHONPATH']=str(ROOT/'ai')
    process=subprocess.run(command,cwd=ROOT,env=env,capture_output=True,text=True,timeout=90)
    assert process.returncode==2,process.stderr+process.stdout
    receipt=json.loads((out/'local-run.json').read_text());report=json.loads((out/'execution/report.json').read_text())
    assert receipt['inputIntegrity']['unchanged'] is True and len(report['cases'])==3
    assert receipt['status']==('blocked' if mode=='model-missing-pin' else 'partial')
    assert receipt['engineInvoked'] is (mode=='oracle')
    assert verify_bundle(out/'review-pack.zip')['caseCount']==3
    assert fingerprint_tree(repo)==before_repo and fingerprint_tree(inputs)==before_inputs


def test_real_local_browser_interactions_if_an_existing_binary_is_available(review_file,tmp_path):
    # No install is attempted. The independent Node DOM/event test above always runs.
    probe="const fs=require('node:fs');const {createRequire}=require('node:module');const r=createRequire(process.argv[1]);const {chromium}=r('@playwright/test');process.stdout.write(JSON.stringify({path:chromium.executablePath(),exists:fs.existsSync(chromium.executablePath())}));"
    process=subprocess.run(['node','-e',probe,str(ROOT/'frontend/package.json')],capture_output=True,text=True,timeout=10)
    assert process.returncode==0,process.stderr
    binary=json.loads(process.stdout)
    if not binary['exists']:pytest.skip('No installed local Playwright browser; Node DOM/event execution is covered separately, native Windows is unvalidated')
    from ghai.realworld.coverage_review import generate_review
    html=tmp_path/'browser.html';generate_review(review_file,html)
    script="""const {createRequire}=require('node:module');const {pathToFileURL}=require('node:url');const r=createRequire(process.argv[1]);const {chromium}=r('@playwright/test');(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.argv[3]});const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(String(e)));await page.goto(pathToFileURL(process.argv[2]).href);await page.selectOption('#review-mode','overlay');await page.selectOption('#coordinate-frame','source');if(!await page.locator('#review-panels').textContent().then(t=>t.includes('EXIF-oriented source')))throw Error('Sourceframe missing');await page.selectOption('#case-select','1');if(!await page.locator('#case-summary').textContent().then(t=>t.includes('blocked')))throw Error('Blockedcase missing');if(errors.length)throw Error(errors.join(';'));await browser.close();})().catch(e=>{console.error(e);process.exitCode=1;});"""
    result=subprocess.run(['node','-e',script,str(ROOT/'frontend/package.json'),str(html),binary['path']],capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stderr+result.stdout


def test_overlay_refuses_different_source_identities_even_when_frames_match(review_file,tmp_path):
    from ghai.realworld.coverage_review import generate_review
    report=independent_report();report['cases'][0]['arms']['B']['provenance']['sourceSha256']='b'*64
    review_file.write_text(json.dumps(report));html=tmp_path/'different-identity.html';generate_review(review_file,html)
    assert run_node_review(html,identity=True)['identityConflict'] is True
