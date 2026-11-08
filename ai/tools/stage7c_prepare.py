"""Preserve prior work and reserve fresh research examples before development."""
from pathlib import Path
import sys,json,hashlib,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
W=ROOT/'.verification/stage7c';OLD=ROOT/'.verification/stage7b'
if __name__=='__main__':
    assert not W.exists()
    seal=read(OLD/'completion.json');initial=read(OLD/'initial.json')
    protected={**initial['protected'],**seal['sourceHashes']}
    for n,h in protected.items():assert sha(ROOT/n)==h,n
    for n,h in seal['evidenceHashes'].items():assert sha(OLD/n)==h,n
    assert read(OLD/'baseline-reproduction.json')['passed']
    W.mkdir()
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints/pre-stage7c-20261028.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for n in protected:
            if Path(n).suffix in ('.py','.json','.ts','.tsx','.md','.mjs','.toml','.rs','.js'):z.write(ROOT/n,n)
    dump(W/'initial.json',{'protected':protected,'stage7bSealSha256':sha(OLD/'completion.json'),'archive':str(archive),'archiveSha256':sha(archive)})
    # Retain established quarantine and official partitions; exclude all previously reserved families.
    families=read(OLD/'family-partitions.json');family={s:g for g in families['groups'] for s in g['members']}
    seen=set()
    def collect(v):
        if isinstance(v,dict):
            if isinstance(v.get('sourceId'),str):seen.add(v['sourceId'])
            for x in v.values():collect(x)
        elif isinstance(v,list):
            for x in v:collect(x)
    for stage in ['stage5b','stage5c','stage5d','stage5e','stage5f','stage5g','stage6a','stage6b','stage6c','stage7a','stage7b']:
        for p in (ROOT/'.verification'/stage).rglob('results.json'):collect(read(p))
    for p in [ROOT/'.verification/stage5e/pools.json',ROOT/'.verification/stage6b/unseen-reservation.json',ROOT/'.verification/stage7a/reservation.json',OLD/'historical.json',OLD/'development.json',OLD/'final.json']+[ROOT/'.verification/stage5g/prepared-v3'/f'{x}.json' for x in ['validation','evaluation']]:collect(read(p))
    excluded={family[s]['familyId'] for s in seen if s in family}
    objects=[json.loads(s) for s in (ROOT/'.verification/stage5d/objects-v1/objects.jsonl').read_text().splitlines()]
    rows=[];used=set()
    for style in ['colorful','high_quality','high_quality_architectural']:
        pool=[o for o in objects if o['officialSplit']=='test' and o['sourceId'].startswith(style+'/') and not o['reserved64'] and not family[o['sourceId']]['quarantined'] and family[o['sourceId']]['familyId'] not in excluded and o['image']['width']*o['image']['height']<=12000000]
        chosen=[]
        for o in sorted(pool,key=lambda o:hashlib.sha256(('stage7c-final:'+o['sourceId']).encode()).hexdigest()):
            fid=family[o['sourceId']]['familyId']
            if fid in used:continue
            used.add(fid);chosen.append({**o,'familyId':fid})
            if len(chosen)==6:break
        assert len(chosen)==6;rows+=chosen
    dump(W/'final.json',{'rows':rows,'trainingAllowed':False,'selection':'18 metadata-hash selected official test images; six per style; known-family quarantine; not viewed for development'})
    dump(W/'development.json',read(OLD/'development.json'))
    dump(W/'regression.json',read(OLD/'final.json'))
    dump(W/'family-partitions.json',families)
    dump(W/'gates.json',{'falsePositiveReductionVs7B':.10,'recallDeltaVsFullCoverageMinimum':0.,'mergedErrorsMustDecrease':True,
        'wallAndOpeningGeometryMustRemainIdentical':True,'fragmentRoomIdentityErrors':0,'invalidGeometry':0,
        'maximumProcessingSecondsPerDrawing':240,'maximumWorkerRssBytes':3*1024**3,'minimumAvailableBytes':768*1024**2,
        'nativeReviewPersistenceRequired':True,'testCases':18,'commercialEligible':False,'deploymentAutomatic':False,
        'uncertainty':'Known duplicate families only; no independent adjacency or measured full-house geometry truth. No generalization certification.'})
    print('Prior seal verified; 18 fresh final sources reserved; development reuses six official validation images.')
