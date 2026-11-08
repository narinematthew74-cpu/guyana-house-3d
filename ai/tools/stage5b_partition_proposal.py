"""Freeze research pilot identities from validation metadata, never test performance."""
from pathlib import Path
import argparse
import hashlib
import json

ROOT=Path(__file__).resolve().parents[2]


def main(output):
    if output.exists():raise FileExistsError('Do not overwrite a frozen proposal')
    converted=ROOT/'ai/datasets/public/research_only/cubicasa5k/converted-stage5b-v2'
    validation=json.loads((converted/'validation.json').read_text())
    prepared=json.loads((ROOT/'.verification/stage5b/research-preparation-v1/preparation.json').read_text())
    old=json.loads((ROOT/'.verification/stage4b/data-audit/data.json').read_text())
    rows={r['id']:r for r in validation['samples']}
    candidates=[r for r in rows.values() if r['split']=='validation' and r['annotationValid'] and not r['errors']
                and all(r['classEligible'].values()) and not r.get('crossPartitionDuplicateRisk')]
    monitor=sorted(candidates,key=lambda r:hashlib.sha256(('stage5b-monitor:'+r['id']).encode()).hexdigest())[:32]
    train=prepared['selectedCubicasaTrainIds'];test=validation['selectedEvaluation']
    assert len(train)==48 and len(monitor)==32 and len(test)==64
    assert not(set(train)&{r['id'] for r in monitor}) and not(set(test)&set(train))
    assert {rows[s]['split'] for s in train}=={'train'}
    assert {rows[s]['split'] for s in test}=={'test'}
    def identity(row):
        return {'sourceId':row['id'],'partition':row['split'],
                'imageSha256':row['images']['F1_scaled.png']['sha256'],'annotationSha256':row['annotationSha256']}
    value={'schema':'ghx.stage5b-partition-proposal/1','trainingAuthorized':False,'readyForTraining':False,
           'researchOnly':True,'license':'CC BY-NC-SA 4.0','commercialUse':'not_allowed',
           'monitorSelection':'First 32 eligible official validation IDs by SHA256(stage5b-monitor:sourceId); metadata only, no model metrics',
           'cubicasaTraining':[identity(rows[s]) for s in train],
           'cubicasaMonitoring':[identity(r) for r in monitor],
           'cubicasaEvaluation':[identity(rows[s]) for s in test],
           'resplanTraining':prepared['selectedResplanRetention'],'resplanMonitoring':old['monitor'],
           'exclusionLedgerSha256':prepared['ledgerSha256'],
           'blockingReviews':prepared['blockingReviews'],
           'note':'Identity-disjoint official partitions are not proof of building-family independence. Review before approval.'}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(value,indent=2),encoding='utf-8')
    print('Frozen proposal only: 48+48 train, 32+32 monitoring, same 64 original test IDs. No training.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    main(p.parse_args().output)
