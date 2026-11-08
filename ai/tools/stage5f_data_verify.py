"""Read-only current hashes for canonical datasets, partitions and selected sources."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha
from ghai.realworld.stage5e_data import CONVERTED,EXPORT

if __name__=='__main__':
    validation=read(CONVERTED/'validation.json');export=read(EXPORT/'summary.json');base=Path(validation['base'])
    assert sha(CONVERTED/'examples.jsonl')==validation['examplesSha256']==export['convertedSha256']
    export_hashes={name:sha(EXPORT/name) for name in export['files']};assert export_hashes==export['files']
    splits={}
    for name,digest in validation['officialSplitHashes'].items():
        assert sha(base/name)==sha(CONVERTED/name)==digest;splits[name]=digest
    pools=read(PREVIOUS/'pools.json');assert sha(PREVIOUS/'pools.json')==read(WORK/'initial-state.json')['poolSha256']
    sources={r['sourceId']:r for role in ('training','monitoring','independentEvaluation') for r in pools[role]}
    for folder in ('baseline-real-v1','baseline-independent-v1'):
        for row in read(PREVIOUS/folder/'results.json')['models'][0]['examples']:
            gt=read(PREVIOUS/folder/row['path']/'ground-truth.json')
            sources.setdefault(row['sourceId'],{'sourceId':row['sourceId'],'image':gt['image'],
                'sourceImageSha256':row['sourceImageSha256'],'annotationSha256':gt['metadata']['annotationSha256']})
    for sid,r in sources.items():
        assert sha(r['image']['file'])==r['sourceImageSha256'],sid
        assert sha(Path(r['image']['file']).parent/'model.svg')==r['annotationSha256'],sid
    acquisition=read(base.parent.parent/'acquisition-stage5b-v1/acquisition.json')
    assert acquisition['archiveLicense']=='CC BY-NC-SA 4.0' and acquisition['commercialUse']=='not_allowed'
    assert read(PREVIOUS/'isolation.json')['passed']
    dump(WORK/'data-verification.json',{'passed':True,'sourceImagesAndSvgsRehashed':len(sources),
        'convertedSha256':validation['examplesSha256'],'exportFileHashes':export_hashes,'officialSplitHashes':splits,
        'poolSha256':sha(PREVIOUS/'pools.json'),'inheritedRotatedMirroredFamilyScreenPassed':True,
        'license':'CC BY-NC-SA 4.0 archive / CC BY-NC 4.0 repository; noncommercial research only',
        'commercialUse':'not_allowed','newDatasetsDownloaded':False,'annotationsChanged':False,'trainingRuns':0,
        'note':'Current hashes confirm the canonical representations and partitions retained from Stage5E. Pool hashes and official-validation membership were checked before selection; reference/source equivalence is reconfirmed here.'})
    print('Canonical datasets, official splits and',len(sources),'source image/SVG pairs unchanged')
