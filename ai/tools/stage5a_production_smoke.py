"""Four frozen development drawings through unchanged production inference + review proposals.

Uses the production default adaptive preprocessing, preserving the prepared-sheet frame.
Not a segmentation accuracy benchmark: transformed truth is not inferred from raw labels.
"""
from pathlib import Path
import argparse
import json
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main(output):
    import cv2
    import torch
    import numpy as np
    from PIL import Image
    from ghai.nn.infer import run
    from ghai.benchmark.manifest import digest
    from ghai.schemas import SheetAnnotation
    from ghai.architecture.benchmark import anchors_for, simulate, dump, ROOT
    from ghai.architecture.reasoning import propose, diagnostics
    from ghai.pilots.runtime import resources
    if output.exists():
        raise FileExistsError('New smoke directory required')
    output.mkdir(parents=True);torch.set_num_threads(4);cv2.setNumThreads(1)
    pin=ROOT/'ai/runs/active-model.json';before=digest(pin)
    selected=json.loads(pin.read_text())['runId'];weights=ROOT/'ai/runs'/selected
    model_hash=digest(weights/'model.pt')
    cached=ROOT/'.verification/stage4b/evaluation-final'
    base=next(m for m in json.loads((cached/'results.json').read_text())['models'] if m['selected'])
    wanted=['resplan-10060','resplan-10064']
    real=[r for r in base['examples'] if r['id'] in wanted]
    if len(real)<2:
        real=[r for r in base['examples'] if r['kind']=='real_geometry_rendered'][:2]
    rows=[*real,*[r for r in base['examples'] if r['kind']=='synthetic']]
    assert len(rows)==4
    report={'schema':'ghx.stage5a-production-smoke/1','modelSha256':model_hash,'cases':[],
            'trainingPerformed':False,'productionPreprocessingChanged':False,'metricsAreDiagnostics':True,
            'segmentationAccuracy':None,'groundTruthFootprintIoU':None}
    start=time.perf_counter();cpu=time.process_time()
    for row in rows:
        image=cached/row['path']/'input.png';out=output/row['id']
        ann=SheetAnnotation.model_validate_json((image.parent/'prediction.json').read_text())
        frozen=digest(image);begin=time.perf_counter()
        result=run(image,weights,out,mpp=ann.metresPerPixel,house_id=row['id'],log=lambda *_:None)
        record={'id':row['id'],'kind':row['kind'],'seconds':time.perf_counter()-begin,
                'productionHouse':result['house'],'inputPreparation':result['inputPreparation'],
                'originalImageUnchanged':digest(image)==frozen,'proposals':0,'simulatedAccepted':0}
        if 'houseModel' in result:
            frame=result['review']['reconstruction'];house=result['houseModel']
            annotation=SheetAnnotation.model_validate(result['review']['annotation'])
            gray=np.array(Image.open(result['review']['image']).convert('L'))
            evidence={'gray':gray,'originM':frame['originM'],'metresPerPixel':frame['metresPerPixel']}
            t=time.perf_counter()
            bundle=propose(house,evidence,anchors_for(annotation,frame),scale_status=frame['scaleStatus'])
            changed,history,rejected=simulate(house,bundle)
            record.update(proposals=len(bundle['proposals']),simulatedAccepted=len(history['selectedProposalIds']),
                          reasoningSeconds=time.perf_counter()-t,baseline=diagnostics(house)['quality'],
                          preview=diagnostics(changed)['quality'],rejected=rejected)
            dump(out/'proposals.json',bundle);dump(out/'preview-house.json',changed);dump(out/'preview-history.json',history)
        report['cases'].append(record);print('PRODUCTION SMOKE',row['id'],flush=True)
    assert before==digest(pin) and model_hash==digest(weights/'model.pt')
    report.update(seconds=time.perf_counter()-start,processCpuSeconds=time.process_time()-cpu,
                  resourcesAtEnd=resources(),selectedModelUnchanged=True)
    dump(output/'results.json',report)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    main(p.parse_args().output)
