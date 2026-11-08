"""Fresh selected full-plan pipeline for a disposable browser preview only."""
from pathlib import Path
import argparse,runpy,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    target=fresh(args.output);frozen=read(WORK/'frozen.json')
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest
    records=read(PREVIOUS/'prepared-v3/validation.json')['rows'];allowed=[next(r['sourceId'] for r in records if r['style']==style) for style in ('colorful','high_quality','high_quality_architectural')]
    assert args.source in allowed;index=next(i for i,r in enumerate(records) if r['sourceId']==args.source)
    sys.argv=['stage6a_worker.py','--split','validation','--index',str(index),'--coverage',frozen['selectedCoverage']['id'],'--output',str(target/'processing')]
    runpy.run_path(str(ROOT/'ai/tools/stage6a_worker.py'),run_name='__main__')
    result=read(target/'processing/results.json');output=result['outputs']['C'];errors=output['errors']
    dump(target/'reply.json',{'ok':output['house'] is not None and not errors,'house':output['house'] if not errors else None,'problems':errors,
        'warnings':['Isolated Stage6A full-plan preview. Physical scale/roof/heights remain unverified; no persistent correction-store integration.'],
        'model':{'run':'Stage6A unchanged production weights / full-plan experiment','licenceClass':'research_only'}})
    dump(target/'performance.json',{'sourceId':args.source,'coverage':result['coverage'],'resources':result['resources'],
        'imageDecodeSeconds':result['imageDecodeSeconds'],'modelLoadingSeconds':result['modelLoadingSeconds'],
        'inference':result['coverageEvidence'],'B':{k:result['outputs']['B'][k] for k in ('extractionSeconds','seconds','errors')},
        'C':{k:output[k] for k in ('extractionSeconds','seconds','errors')},'workerSeconds':result['seconds'],
        'trainingRuns':0,'productionChanged':False,'sourceImageSha256':result['sourceImageSha256'],
        'previewHasNoPersistentCorrectionStore':True})
