"""Read-only baseline audit, checkpoint and family-aware research reservations."""
from pathlib import Path
import sys,json,hashlib,zipfile,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump,sha
WORK=ROOT/'.verification/stage7b'
if __name__=='__main__':
    WORK.mkdir(exist_ok=False)
    old=read(ROOT/'.verification/stage7a/initial.json');seal=read(ROOT/'.verification/stage7a/completion-v2.json')
    protected={**old['protected'],**seal['sourceHashes']}
    for n,h in protected.items():assert sha(ROOT/n)==h,n
    for n,h in seal['evidenceHashes'].items():assert sha(ROOT/'.verification/stage7a'/n)==h,n
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints/pre-stage7b-20261027.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for n in protected:
            if Path(n).suffix in ('.py','.json','.ts','.tsx','.md','.mjs','.toml','.rs'):z.write(ROOT/n,n)
    dump(WORK/'initial.json',{'protected':protected,'archive':str(archive),'archiveSha256':sha(archive),'stage7aSealSha256':sha(ROOT/'.verification/stage7a/completion-v2.json')})
    validation=read(CONVERTED/'validation.json');assert validation['passed'] and sha(CONVERTED/'examples.jsonl')==validation['examplesSha256']
    examples={}
    for line in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        e=json.loads(line);examples[e['sourceId']]={'eligible':all(e['metadata']['classEligible'].values()),'rooms':len({o['attributes'].get('sourceGroupKey',o['id']) for o in e['objects'] if o['cls']=='room'})}
    objects=[json.loads(s) for s in (ROOT/'.verification/stage5d/objects-v1/objects.jsonl').read_text(encoding='utf8').splitlines()]
    parent={o['sourceId']:o['sourceId'] for o in objects}
    def find(x):
        while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
        return x
    def union(a,b):
        if a in parent and b in parent:parent[find(a)]=find(b)
    duplicates=read(ROOT/'.verification/stage5c/duplicate-exclusions.json')
    for pair in duplicates['allPriorCandidates']:union(pair['a'],pair['b'])
    hashes={}
    for o in objects:
        h=o['sourceImageSha256']
        if h in hashes:union(hashes[h],o['sourceId'])
        hashes[h]=o['sourceId']
    families=collections.defaultdict(list)
    for o in objects:families[find(o['sourceId'])].append(o)
    groups=[];blocked=set(duplicates['quarantinedSourceIds'])
    for members in families.values():
        splits={o['officialSplit'] for o in members};ids=sorted(o['sourceId'] for o in members)
        quarantine=len(splits)!=1 or any(o['knownDuplicateFamily'] or o['sourceId'] in blocked for o in members)
        family_id='family-'+hashlib.sha256('|'.join(ids).encode()).hexdigest()[:20]
        if quarantine:blocked.update(ids)
        groups.append({'familyId':family_id,'members':ids,'partition':next(iter(splits)) if len(splits)==1 else 'quarantine','quarantined':quarantine})
        for o in members:o['familyId']=family_id;o['nativeSpaceCount']=examples[o['sourceId']]['rooms']
    seen=set()
    def collect(v):
        if isinstance(v,dict):
            if isinstance(v.get('sourceId'),str):seen.add(v['sourceId'])
            for x in v.values():collect(x)
        elif isinstance(v,list):
            for x in v:collect(x)
    for stage in ['stage5b','stage5c','stage5d','stage5e','stage5f','stage5g','stage6a','stage6b','stage6c','stage7a']:
        for p in (ROOT/'.verification'/stage).rglob('results.json'):collect(read(p))
    for p in [ROOT/'.verification/stage5e/pools.json',ROOT/'.verification/stage6b/unseen-reservation.json',ROOT/'.verification/stage7a/reservation.json']+[ROOT/'.verification/stage5g/prepared-v3'/f'{x}.json' for x in ['validation','evaluation']]:collect(read(p))
    seen_families={o['familyId'] for o in objects if o['sourceId'] in seen}
    available=[o for o in objects if o['sourceId'] not in blocked and o['familyId'] not in seen_families and not o['reserved64'] and examples[o['sourceId']]['eligible'] and o['image']['width']*o['image']['height']<=12000000]
    cohorts={}
    for cohort,split,n in [('development','validation',2),('final','test',8)]:
        rows=[];used=set()
        for style in ['colorful','high_quality','high_quality_architectural']:
            ordered=sorted((o for o in available if o['officialSplit']==split and o['sourceId'].startswith(style+'/')),key=lambda o:hashlib.sha256(('stage7b-'+cohort+':'+o['sourceId']).encode()).hexdigest())
            chosen=[]
            for o in ordered:
                if o['familyId'] in used:continue
                chosen.append(o);used.add(o['familyId'])
                if len(chosen)==n:break
            assert len(chosen)==n,(cohort,style,len(chosen));rows+=chosen
        cohorts[cohort]={'rows':rows,'trainingAllowed':False,'selection':'Metadata SHA256 order, equal native-style quota, one source per known family; no result selection'}
    cohorts['historical']=read(ROOT/'.verification/stage7a/reservation.json')
    for name,cohort in cohorts.items():dump(WORK/(name+'.json'),cohort)
    dump(WORK/'family-partitions.json',{'groups':groups,'knownFamilyIsolation':True,'unknownFamilyIndependenceCertified':False,
        'method':'Connected components of prior exact/near-image pairs plus exact source-image hashes. Quarantine all previously implicated families and cross-partition families. Official splits preserved.',
        'trainingPerformed':False,'trainingAuthorized':False,'limitation':'Unidentified architectural relatives and near duplicates remain possible; no external-domain generalization certification.',
        'sourceConversionSha256':validation['examplesSha256'],'license':'CC BY-NC-SA 4.0; noncommercial research only'})
    # Recompute the published pooled metric from sealed individual native matches.
    comparison={};summary=read(ROOT/'.verification/stage7a/summary.json')
    for key in 'AB':
        scores=[read(p)['outputs'][key]['roomInstances']['scores'] for p in sorted((ROOT/'.verification/stage7a/unseen-v1').glob('*/results.json'))]
        t,p,g=[sum(s[k] for s in scores) for k in ['matched','predicted','groundTruth']]
        f=2*t/(p+g);assert abs(f-summary['variants'][key]['f1'])<1e-12
        comparison[key]={'f1':f,'matched':t,'predicted':p,'truth':g,'sealedCases':len(scores)}
    dump(WORK/'baseline-audit.json',{'publishedMetricsRecomputed':comparison,'protectedInputsUnchanged':True,'freshInferencePending':True})
    print('Baseline metrics reproduced; reserved 6 development and 24 fresh final sources; known-family quarantine',len(blocked))
