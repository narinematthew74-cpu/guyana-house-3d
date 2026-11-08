"""Development-only ablation: preserve unsupported regions for review, not automatic floors."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump
from ghai.realworld.stage7b_scene import ArchitecturalScene
from ghai.realworld.stage7b_topology import project_scene
from ghai.realworld.stage7b_metrics import room_metrics
from ghai.realworld.stage6a_metrics import geometry
from ghai.datasets.example import TrainingExample
WORK=ROOT/'.verification/stage7b'
if __name__=='__main__':
    assert not (WORK/'frozen.json').exists()
    examples={}
    wanted={o['sourceId'] for o in read(WORK/'development.json')['rows']}
    for line in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        if json.loads(line)['sourceId'] in wanted:
            e=TrainingExample.model_validate_json(line);examples[e.sourceId]=e
    rows=[]
    for i in range(6):
        base=WORK/'development'/str(i).zfill(3);r=read(base/'results.json');original=read(base/'topology.json');scene=ArchitecturalScene.model_validate(read(base/'scene.json'))
        for n in scene.nodes:
            if n.kind=='room' and not n.attributes.get('baselineObjectIds'):n.attributes['selectedForDisposablePreview']=False;n.attributes['reviewReasons'].append('development-ablation-review-only-new-region')
        output={**project_scene(scene,r['outputs']['B']['house'],r['outputs']['B']['context'],disposable=True),'context':r['outputs']['B']['context']}
        metrics=room_metrics(output,examples[r['sourceId']]);output['reconstructionMetrics']=geometry(output,read(base/'record.json'))
        dump(base/'lineage-topology.json',{'output':output,'metrics':metrics});dump(base/'lineage-scene.json',scene.model_dump(mode='json'))
        rows.append({'sourceId':r['sourceId'],'B':original['metrics']['B']['instances'],'supportGated':original['metrics']['T']['instances'],'lineageOnly':metrics['instances']})
    scores={}
    for key in ['B','supportGated','lineageOnly']:
        t,p,g=[sum(r[key][k] for r in rows) for k in ['matched','predicted','groundTruth']];scores[key]={'matched':t,'predicted':p,'truth':g,'f1':2*t/(p+g)}
    chosen='lineageOnly' if scores['lineageOnly']['f1']>=scores['supportGated']['f1'] else 'supportGated'
    dump(WORK/'development-selection.json',{'rows':rows,'scores':scores,'chosen':chosen,'testUsedForSelection':False,
        'meaning':'Both preserve all regions in the scene graph; selection governs disposable automatic floor projection only. Neither closes gaps or invents partitions.'})
    print(json.dumps({'scores':scores,'chosen':chosen},indent=2))
