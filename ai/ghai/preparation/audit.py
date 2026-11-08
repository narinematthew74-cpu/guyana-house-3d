"""Read-only cross-source split audit of versioned staging manifests."""
import json
from pathlib import Path
from .ingest import digest
from ..datasets.example import read_jsonl


def audit(paths):
    rows=[];errors=[];duplicates=[]
    for path in paths:
        path=Path(path);manifest=json.loads(path.read_text())
        examples=path.parent/'examples.jsonl'
        if digest(examples)!=manifest['annotationsSha256']:
            errors.append(f'Annotation digest changed: {path}')
        for ex in read_jsonl(examples):
            if digest(ex.image.file)!=ex.metadata.get('sourceImageSha256'):
                errors.append(f'Source image changed: {ex.exampleId}')
            rows.append(ex)
    for i,a in enumerate(rows):
        for b in rows[:i]:
            ah,bh=a.metadata,b.metadata
            exact=ah.get('sourceImageSha256')==bh.get('sourceImageSha256')
            near=any((int(x,16)^int(y,16)).bit_count()<=6 for x in ah.get('rotatedPhashes',[]) for y in bh.get('rotatedPhashes',[]))
            group=(a.dataset,a.sourceId)==(b.dataset,b.sourceId)
            if exact or near or group:
                duplicates.append({'a':a.exampleId,'b':b.exampleId,'exact':exact,'nearImage':near,'sameSourceGroup':group})
                if a.split!=b.split:errors.append(f'Cross-source partition collision: {a.exampleId}, {b.exampleId}')
    return {'schema':'ghx.stage4a-cross-source-audit/1','passed':not errors,'errors':errors,
            'examples':len(rows),'possibleDuplicates':duplicates,'trainingAuthorized':False,
            'limitations':['Perceptual hashes are screening signals, not proof that distinct-looking plans are independent.',
                           'Manual building-family grouping across datasets remains required.']}
