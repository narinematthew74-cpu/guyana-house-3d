"""Separately decode the two known 90MP official images under an explicit memory check.

The main four-worker audit intentionally caps each worker at 60MP. This serial check
completes image validation without globally disabling Pillow's size warning or editing
the immutable converted version. This source remains outside bounded model evaluation.
"""
from pathlib import Path
import argparse
import gc
import json
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main(converted,output):
    from PIL import Image
    from ghai.realworld.cubicasa import sha,parse
    from ghai.datasets.cubicasa_adapter import read_splits
    from ghai.datasets.example import TrainingExample,ImageInfo
    from ghai.pilots.runtime import resources
    if output.exists():raise FileExistsError('Use a new large-image audit version')
    data=json.loads((converted/'validation.json').read_text())
    if data['archiveSha256']!='a4a3398534d6abb7db7b8c6ca8877a6edf18897dcbd20f4582b3fdd3c46632a5':
        raise ValueError('This supplemental audit is specific to the verified official archive')
    base=Path(data['base']);sid='high_quality_architectural/13044';folder=base/sid
    inventory=json.loads((converted/'source-inventory.json').read_text());records=[]
    output.mkdir(parents=True);start=time.perf_counter()
    for name in ('F1_scaled.png','F2_scaled.png'):
        path=folder/name;expected=inventory[sid+'/'+name]
        if sha(path)!=expected:raise ValueError('Large original image differs from frozen source')
        with Image.open(path) as im:
            expected_memory=im.width*im.height*len(im.getbands())*3
            if im.size!=(14304,6316) or resources()['availablePhysicalBytes']<expected_memory+1024**3:
                raise RuntimeError('Known large-image memory prerequisites not met')
            im.verify()
        with Image.open(path) as im:
            im.load();records.append({'file':name,'valid':True,'dimensions':list(im.size),'fullPixelDecode':True,'sha256':expected})
        gc.collect()
        if sha(path)!=expected:raise ValueError('Original image changed')
    objects,metadata=parse((folder/'model.svg').read_text(),sid,14304,6316)
    ex=TrainingExample(exampleId='cubicasa5k-'+sid.replace('/','-'),dataset='cubicasa5k',datasetGroup='research_only',
        sourceId=sid,split=read_splits(base)[sid],splitSource='official-canonical-unchanged',frame='image',units='px',
        unitsBasis='Official native pixels; no physical scale',image=ImageInfo(file=str(folder/'F1_scaled.png'),width=14304,height=6316,rendered=False),
        objects=objects,metadata={**metadata,'license':'CC BY-NC-SA 4.0','trainingAuthorized':False,
                                'sourceKind':'original-drawing','specialResourceReviewRequired':True})
    (output/'example.json').write_text(ex.model_dump_json(by_alias=True,indent=2))
    report={'passed':True,'sourceId':sid,'images':records,'annotationConverted':True,'classIssues':metadata['classIssues'],
            'sourceUnchanged':True,'researchOnly':True,'trainingAuthorized':False,'modelInferenceRun':False,
            'notPartOfBoundedEvaluation':True,'seconds':time.perf_counter()-start,'resourcesAtEnd':resources(),
            'note':'Supplement to immutable main audit; two size-guard exclusions are valid large images, not corrupt files.'}
    (output/'results.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--converted',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();main(a.converted,a.output)
