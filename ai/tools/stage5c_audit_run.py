"""Read-only audit of actual optimizer steps, tensors, input identities and production."""
from pathlib import Path
from collections import Counter
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,sha,dump


def main():
    import torch
    initial=assert_protected();candidate=json.loads((WORK/'candidate.json').read_text());directory=Path(candidate['directory'])
    record=json.loads((directory/'run.json').read_text());data=json.loads((WORK/'readiness.json').read_text())
    assert sha(WORK/'readiness.json')==record['dataSha256']
    assert sha(ROOT/'ai/ghai/realworld/stage5c_train.py')==record['trainingSourceSha256']
    assert sha(ROOT/'ai/ghai/realworld/stage5c_data.py')==record['inputPreparationSourceSha256']
    assert sha(ROOT/'ai/ghai/pilots/data.py')==record['augmentationSourceSha256']
    assert record['steps']<=12 and record['trainingWallSeconds']<=120
    assert json.loads((WORK/'controller.json').read_text())['trainingInvocations']==1
    parent=torch.load(directory/'initial-readonly-copy.pt',weights_only=True,map_location='cpu')
    assert sha(directory/'initial-readonly-copy.pt')==initial['selected']['sha256']
    point_checks=[]
    for point in record['checkpoints']:
        path=directory/point['file'];assert sha(path)==point['sha256']
        weights=torch.load(path,weights_only=True,map_location='cpu')
        frozen=[key for key in parent['state_dict'] if key.startswith(('enc.0.','enc.1.'))]
        bn=[key for key in parent['state_dict'] if any(s in key for s in ('running_mean','running_var','num_batches_tracked'))]
        assert all(torch.equal(parent['state_dict'][key],weights['state_dict'][key]) for key in set(frozen+bn))
        changed=[key for key in parent['state_dict'] if not torch.equal(parent['state_dict'][key],weights['state_dict'][key])]
        assert changed and weights['lineage']['licenceClass']=='research_only'
        point_checks.append({'step':point['step'],'sha256':point['sha256'],'frozenEarlyEncoderTensorsUnchanged':len(frozen),
            'batchNormStateTensorsUnchanged':len(bn),'changedStateTensors':len(changed),'researchOnlyLineage':True})
    assert sha(directory/'model.pt')==candidate['modelSha256']
    log=[json.loads(line) for line in (directory/'steps.jsonl').read_text().splitlines()]
    assert len(log)==record['steps'] and [r['step'] for r in log]==list(range(1,record['steps']+1))
    train={(r['dataset'],r['sourceId']) for r in data['training']}
    heldout={(r['dataset'],r['sourceId']) for r in data['monitoring']}|{('cubicasa',r['sourceId']) for r in data['evaluation']}
    seen=set();selected_seen=set();selected_step=next(p['step'] for p in record['checkpoints'] if p['file']==record['evaluationCheckpoint'])
    for step in log:
        assert Counter(r['dataset'] for r in step['samples'])=={'cubicasa':2,'resplan':2}
        samples={(r['dataset'],r['sourceId']) for r in step['samples']}
        assert samples<=train and not samples&heldout
        seen.update(samples)
        if step['step']<=selected_step:selected_seen.update(samples)
    for row in data['training']+data['monitoring']:assert sha(row['file'])==row['sha256']
    dump(WORK/'training-audit.json',{'passed':True,'trainingInvocations':1,'optimizerUpdatesActuallyCompleted':len(log),
        'uniqueExamplesActuallySeen':len(seen),'seenBySource':dict(Counter(s for s,_ in seen)),
        'evaluationCheckpointUpdates':selected_step,'uniqueExamplesSeenByEvaluationCheckpoint':len(selected_seen),
        'evaluationCheckpointSeenBySource':dict(Counter(s for s,_ in selected_seen)),
        'availableTrainingPool':len(train),'trainedOnEvaluationOrMonitoringExamples':False,
        'checkpoints':point_checks,'protectedFilesUnchanged':len(initial['protected']),
        'frozenInputArchivesUnchanged':len(data['training'])+len(data['monitoring']),
        'productionModelSha256':initial['selected']['sha256'],'candidateModelSha256':candidate['modelSha256'],
        'sourceCodeHashesVerified':True,'noAdditionalRunsAuthorized':True})
    print('Actual steps, source-balanced batches, frozen tensors and production integrity verified')


if __name__=='__main__':main()
