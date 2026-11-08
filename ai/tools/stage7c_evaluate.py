"""Development selection and cached-only Stage7C evaluation, no neural fitting."""
from pathlib import Path
import sys,json,argparse,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump,sha
from ghai.realworld.stage7b_scene import ArchitecturalScene
from ghai.realworld.stage7c_instances import reconstruct_instances,InstanceDocument
from ghai.realworld.stage7c_metrics import room_metrics
from ghai.datasets.example import TrainingExample
from ghai.pilots.runtime import resources
W=ROOT/'.verification/stage7c';OLD=ROOT/'.verification/stage7b'

def pool(rows):
    keys=['matched','predicted','groundTruth'];t,p,g=[sum(r['instances'][k] for r in rows) for k in keys]
    return {'matched':t,'predicted':p,'truth':g,'falseRooms':p-t,'missingRooms':g-t,'precision':t/p if p else 0,'recall':t/g if g else 0,'f1':2*t/(p+g) if p+g else 0,
        'merged':sum(r['mergedPredictedRooms'] for r in rows),'split':sum(r['splitReferenceSpaces'] for r in rows)}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('cohort',choices=['development','regression','final']);a=parser.parse_args()
    if a.cohort=='development':assert not (W/'frozen.json').exists()
    else:
        frozen=read(W/'frozen.json')
        for n,h in frozen['codeHashes'].items():assert sha(ROOT/n)==h,n
        assert sha(W/'final.json')==frozen['reservationSha256']
    reservation=read(W/(a.cohort+'.json'));wanted={r['sourceId'] for r in reservation['rows']}
    examples={}
    for s in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        if json.loads(s)['sourceId'] in wanted:
            e=TrainingExample.model_validate_json(s);examples[e.sourceId]=e
    policies=([{'name':'identity','minimum_support':0.,'split_by_existing_walls':False},
        {'name':'support25','minimum_support':.25,'split_by_existing_walls':False},
        {'name':'support50','minimum_support':.50,'split_by_existing_walls':False},
        {'name':'existingWallSplit','minimum_support':0.,'split_by_existing_walls':True}] if a.cohort=='development' else [read(W/'development-selection.json')['selected']])
    collected={p['name']:[] for p in policies};baseline=[]
    target=W/(a.cohort+'-instances');target.mkdir(exist_ok=False)
    for i,obj in enumerate(reservation['rows']):
        if a.cohort=='final':
            eligibility=next(r for r in read(W/'reference-eligibility.json')['rows'] if r['sourceId']==obj['sourceId'])
            if not eligibility['eligible']:
                dump(target/(str(i).zfill(3)+'-unscorable.json'),eligibility)
                continue
        begin=time.perf_counter();base=(W/'final' if a.cohort=='final' else OLD/('final' if a.cohort=='regression' else 'development'))/str(i).zfill(3)
        scene=ArchitecturalScene.model_validate(read(base/('lineage-scene.json' if a.cohort=='development' else 'scene.json')))
        result=read(base/'results.json');old=read(base/'topology.json');ex=examples[obj['sourceId']]
        baseline.append(old['metrics']['B']);outdir=target/str(i).zfill(3);outdir.mkdir()
        comparison={k:old['metrics'][k] for k in ['A','B','T']};outputs={}
        for policy in policies:
            document=reconstruct_instances(scene,result['outputs']['B'],**{k:v for k,v in policy.items() if k!='name'})
            assert document.structural_house==result['outputs']['B']['house']
            score=room_metrics(document,ex);collected[policy['name']].append(score)
            dump(outdir/(policy['name']+'.json'),document.model_dump(mode='json'));outputs[policy['name']]=score
        state=resources()
        assert time.perf_counter()-begin<240 and state['rssBytes']<3*1024**3 and state['availablePhysicalBytes']>768*1024**2
        dump(outdir/'metrics.json',{'sourceId':obj['sourceId'],'comparisons':comparison,'candidates':outputs,'seconds':time.perf_counter()-begin,'resources':state})
        print(a.cohort,i,obj['sourceId'],{k:round(v['instances']['f1'],4) for k,v in outputs.items()},flush=True)
    totals={k:pool(v) for k,v in collected.items()};b=pool(baseline)
    dump(target/'summary.json',{'policies':totals,'B':b})
    if a.cohort=='development':
        eligible=[p for p in policies if totals[p['name']]['recall']>=b['recall']]
        # No final data used. If no candidate preserves recall, retain identity as a failed diagnostic, not promotion.
        selected=max(eligible,key=lambda p:(totals[p['name']]['f1'],-totals[p['name']]['falseRooms'])) if eligible else policies[0]
        dump(W/'development-selection.json',{'selected':selected,'results':totals,'baseline':b,'recallEligible':[p['name'] for p in eligible],
            'selectionReason':'Maximum development F1 among recall-preserving candidates, stable policy order breaks ties; identity fallback if none. Final test never used.'})
