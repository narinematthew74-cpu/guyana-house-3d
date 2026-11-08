"""Post-selection trace and reference-based error attribution; never selects predictions."""
from pathlib import Path
import sys,json,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump
from ghai.realworld.stage7a_evaluation import truth_rooms
from ghai.datasets.example import TrainingExample
from ghai.realworld.stage7b_scene import ArchitecturalScene
from ghai.realworld.stage7c_instances import InstanceDocument
from ghai.realworld.stage7c_relationships import remap_relationships
from shapely.geometry import shape
W=ROOT/'.verification/stage7c';OLD=ROOT/'.verification/stage7b'
if __name__=='__main__':
    examples={}
    wanted={r['sourceId'] for cohort in ['regression','final'] for r in read(W/(cohort+'.json'))['rows']}
    for line in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        if json.loads(line)['sourceId'] in wanted:
            e=TrainingExample.model_validate_json(line);examples[e.sourceId]=e
    allrows=[]
    for cohort in ['regression','final']:
        for i,obj in enumerate(read(W/(cohort+'.json'))['rows']):
            target=W/(cohort+'-instances')/f'{i:03}'
            if not (target/'identity.json').exists():continue
            doc=read(target/'identity.json');base=(W/'final' if cohort=='final' else OLD/'final')/f'{i:03}';baseline=read(base/'results.json')
            dump(target/'relationships.json',remap_relationships(ArchitecturalScene.model_validate(read(base/'scene.json')),InstanceDocument.model_validate(doc)))
            truth,invalid=truth_rooms(examples[obj['sourceId']]);truth=truth if not invalid else []
            metrics=read(target/'metrics.json') if (target/'metrics.json').exists() else None
            rows=[]
            for c in doc['candidates']:
                p=shape(c['geometry']);overlaps=sorted([(p.intersection(g).area/max(p.union(g).area,1e-12),key) for key,g in truth],reverse=True)
                owners=[e for e in doc['entities'] if c['id'] in e['source_candidate_ids']]
                rows.append({'candidateId':c['id'],'origin':next(l for l in doc['ledger'] if l['candidateId']==c['id']),
                    'evidence':c['evidence'],'geometryValid':p.is_valid,'bestReferenceIoU':overlaps[0][0] if overlaps else None,
                    'bestReferenceId':overlaps[0][1] if overlaps else None,'referenceOverlapAtLeastHalf':bool(overlaps and overlaps[0][0]>=.5) if truth else None,
                    'semanticOwnerIds':[e['id'] for e in owners],'surfaceIds':[s['id'] for s in doc['surfaces'] if s['owner_id'] in [e['id'] for e in owners]],
                    'automaticRoomCreated':bool(owners),'calibratedConfidence':None,
                    'causeLimit':'False region semantics (furniture, annotation, wall artifact) cannot be assigned from room overlap alone.'})
            false=set(metrics['candidates']['identity']['instances']['falsePositiveIds']) if metrics else set()
            audit={'sourceId':obj['sourceId'],'cohort':cohort,'candidates':rows,'baselineTrace':{k:v['roomTrace'] for k,v in baseline['outputs'].items()},
                'preprocessingTrace':baseline['outputs']['A']['preprocessingTrace'],
                'segmentationToSceneTrace':read(base/'scene.json')['diagnostics'],
                'splitDiagnostics':doc['diagnostics']['splitDiagnostics'],'falseRoomIds':sorted(false),'expectedSpaceCount':len(truth) if truth else None,
                'candidateCount':len(rows),'semanticRoomCount':doc['diagnostics']['semanticRoomCount'],'surfaceCount':len(doc['surfaces']),
                'unrepresentedCandidates':sum(not r['semanticOwnerIds'] for r in rows),'referenceEligible':not bool(invalid)}
            dump(target/'trace.json',audit);allrows.append({k:v for k,v in audit.items() if k not in ['candidates','baselineTrace','splitDiagnostics','falseRoomIds']})
    dump(W/'trace-summary.json',{'cases':allrows,'noTestBasedSelection':True})
