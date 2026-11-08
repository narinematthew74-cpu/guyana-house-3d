"""Recover an immutable completed epoch for evaluation after a watchdog stop. Never resume training."""
from pathlib import Path
import json
from .data import ROOT,sha
from .train import dump


def recover(directory):
    directory=Path(directory).resolve()
    if not directory.is_relative_to((ROOT/'ai/experiments/stage4b').resolve()):raise ValueError('Not an isolated pilot session')
    fatal=json.loads((directory/'fatal-stop.json').read_text());session=json.loads((directory/'session.json').read_text())
    record=next(r for r in session['experiments'] if r['id']==fatal['run'])
    folder=(directory/record['id']).resolve()
    if not folder.is_relative_to(directory):raise ValueError('Invalid experiment path')
    if record.get('bestEpoch'):
        source=folder/f"epoch-{record['bestEpoch']}.pt"
        expected=next(c['sha256'] for c in record['checkpoints'] if c['file']==source.name)
        if sha(source)!=expected:raise ValueError('Completed checkpoint checksum mismatch')
        from ..nn.model import load_checkpoint
        model,_=load_checkpoint(source);del model
        target=folder/'model.pt'
        if target.exists():
            if sha(target)!=expected:raise ValueError('Refuse to overwrite a different recovered model')
        else:
            with target.open('xb') as f:f.write(source.read_bytes())
        record.update(modelSha256=expected,recoveredForEvaluation=True)
    record.update(status='stopped',error=fatal['reason'],wallSeconds=fatal['elapsedSeconds'],
                  processCpuSeconds=None,unrecordedStepsPossible=True,stepsLastRecorded=record['steps'])
    session.update(stopped=fatal['reason'],trainingSeconds=sum(r.get('wallSeconds',0) for r in session['experiments']),
                   noFurtherTraining=True,productionUnchanged=True)
    dump(folder/'run.json',record);dump(directory/'session.json',session)
    return record
