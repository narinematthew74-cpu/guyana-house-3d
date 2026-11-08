"""Exercise supported adapters with owned contract drawings; never call them real originals."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main(output):
    from PIL import Image,ImageDraw
    from ghai.architecture.intake import ingest
    if output.exists():
        raise FileExistsError('Use a new fixture directory')
    output.mkdir(parents=True)
    results=[]
    for kind in ('coco-pixel-export','cubicasa5k-svg'):
        raw=output/kind/'raw';raw.mkdir(parents=True)
        text='Project-generated Stage 5A contract drawing. Benchmark/test use permitted. Not a third-party architectural drawing.'
        (raw/'rights.txt').write_text(text,encoding='utf-8')
        im=Image.new('L',(160,120),'white');d=ImageDraw.Draw(im)
        d.rectangle((20,20,140,100),outline='black',width=4)
        spec={'dataset':'owned-coco-contract','revision':'stage5a-v1', 'sourceUrl':'local:owned-contract',
              'license':'Project-owned generated fixture','approvedBy':'Fixture author', 'approvedAt':'2026-10-25',
              'permissionEvidence':'rights.txt','permissionSha256':hashlib.sha256((raw/'rights.txt').read_bytes()).hexdigest(),
              'purpose':'benchmark','permittedUses':['benchmark'],'commercialUse':'allowed',
              'sourceKind':'synthetic-contract-fixture','familyReviewBy':'Fixture author',
              'globalBuildingFamilies':{'fixture-1':'owned-'+kind},'format':kind,'coordinates':'image-pixels',
              'annotationSemantics':'partial filled wall polygon; fixture does not annotate all walls',
              'labelMap':{'Wall':'wall'}, 'labelCoverage':{'wall':{'coverage':'partial','representation':'filled-polygon'}}}
        if kind=='coco-pixel-export':
            im.save(raw/'plan.png')
            coco={'images':[{'id':1,'file_name':'plan.png','width':160,'height':120}],
                  'categories':[{'id':1,'name':'Wall'}],
                  'annotations':[{'id':1,'image_id':1,'category_id':1,'segmentation':[[20,20,140,20,140,24,20,24]]}]}
            (raw/'annotations.json').write_text(json.dumps(coco))
            spec.update(annotations='annotations.json',splits={'1':'validation'},sourceGroups={'1':'fixture-1'})
        else:
            spec.update(dataset='cubicasa5k',globalBuildingFamilies={'owned/a':'owned-svg-fixture'})
            folder=raw/'owned/a';folder.mkdir(parents=True);im.save(folder/'F1_scaled.png')
            (folder/'model.svg').write_text('<svg viewBox="0 0 160 120"><g id="Wall"><polygon points="20,20 140,20 140,24 20,24"/></g></svg>')
            for name,content in (('train.txt',''),('val.txt','owned/a\n'),('test.txt','')):
                (raw/name).write_text(content)
        (output/kind/'receipt.json').write_text(json.dumps(spec,indent=2))
        result=ingest(raw,output/kind/'staged-v1',spec);results.append({'format':kind,**result})
    report={'passed':all(r['passed'] for r in results),'realOriginalDrawingsUsed':0,'downloadsPerformed':False,'results':results}
    (output/'results.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);main(p.parse_args().output)
