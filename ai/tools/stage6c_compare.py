"""Explicit development-only preview worker. No dataset, feedback or project writes."""
from pathlib import Path
import argparse,os,sys,time,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
ROOT=Path(__file__).resolve().parents[2]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def run(image,out,width):
    if os.environ.get('GHAI_RESEARCH_COMPARISON')!='1':raise ValueError('Research comparison is disabled')
    manifest=read(ROOT/'ai/experiments/stage6c/assets.json')
    for name,digest in manifest['requiredFiles'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Research asset changed; compatibility review required: '+name)
    pin=read(ROOT/'ai/runs/active-model.json')
    if pin['sha256']!=manifest['productionSha256']:raise ValueError('Selected model changed; comparison is disabled pending review')
    modelpath=ROOT/'ai/runs'/pin['runId']/'model.pt'
    if sha(modelpath)!=pin['sha256']:raise ValueError('Checkpoint checksum mismatch')
    from PIL import Image
    import numpy as np,torch,cv2
    from ghai.pilots.runtime import resources
    from ghai.realworld.evaluate import production
    from ghai.realworld.stage6a_coverage import infer_coverage
    from ghai.realworld.stage6a_reconstruction import annotation,reconstruct
    from ghai.realworld.stage6c import align_house,similarity_scale
    from ghai.nn.model import load_checkpoint
    from ghai.nn.infer import small_probs
    from ghai.schemas import SheetAnnotation
    from ghai.normalize import normalize
    from ghai.to_house import to_house,validate_house
    if not .1<=width<=1000:raise ValueError('Whole-drawing width must be between 0.1 and 1000 metres')
    with Image.open(image) as im:
        W,H=im.size
        if W*H>12000000:raise ValueError('Research comparison supports at most 12 million pixels; the drawing was not cropped')
        if im.getexif().get(274,1)!=1:raise ValueError('Use a copy with its EXIF orientation applied before comparison; the original was not changed')
        gray=np.asarray(im.convert('L'))
    source_hash=sha(image);mpp=width/W;start=time.perf_counter();torch.set_num_threads(2);cv2.setNumThreads(1)
    def guard():
        r=resources()
        if time.perf_counter()-start>230 or r['rssBytes']>3*1024**3 or r['availablePhysicalBytes']<768*1024**2:raise RuntimeError('Research comparison exceeded its time/memory bound; no partial result is accepted')
    guard();out.mkdir(parents=True,exist_ok=False);prod=out/'production';prod.mkdir();tick=time.perf_counter()
    original,_,_,matrix,_,_=production(image,modelpath.parent,prod,mpp);production_seconds=time.perf_counter()-tick
    similarity_scale(matrix)
    if not original.get('houseModel'):raise ValueError('Production did not reconstruct a house; stable import remains available')
    ann=SheetAnnotation.model_validate(original['review']['annotation']);converted=to_house(normalize([ann],house_id=ann.houseId),now='2026-10-26T00:00:00Z')
    a=align_house(converted.house,matrix,np.asarray(converted.origin_m),ann.metresPerPixel,mpp)
    tick=time.perf_counter();model,checkpoint=load_checkpoint(modelpath);loading=time.perf_counter()-tick
    coverage=infer_coverage(gray,lambda crop:small_probs(model,crop,checkpoint['config']['inputSize']),{'side':1024,'overlap':256},checkpoint['config']['inputSize'],{'maximumSourcePixels':12000000,'maximumTiles':196},guard)
    probs=coverage.pop('probabilities');coverage.pop('coverage');guard()
    record={'id':'research-preview','sourceId':'user-drawing','size':[W,H],'declaredScale':{'status':'confirmed','metresPerPixel':mpp,'basis':'User-confirmed full original-image width, including margins'},'context':{'originalSize':[W,H],'referenceSize':[W,H]}}
    tick=time.perf_counter();ann,extraction=annotation(probs,gray,record,True);experimental=reconstruct(ann,record,True);c=align_house(experimental['house'],np.eye(3),np.asarray(experimental['context']['origin']),mpp,mpp);reconstruction=time.perf_counter()-tick
    guard()
    if sha(image)!=source_hash or sha(modelpath)!=pin['sha256']:raise RuntimeError('Protected source changed during comparison')
    return {'schemaVersion':1,'sourceSha256':source_hash,'modelSha256':pin['sha256'],'imageSize':[W,H],'sourceMetresPerPixel':mpp,
        'production':a,'experimental':c,'validation':{'production':validate_house(a),'experimental':validate_house(c)},
        'coverage':coverage,'uncertainOpeningProposals':experimental['proposals'],'performance':{'productionSeconds':production_seconds,'modelLoadingSeconds':loading,'extractionSeconds':extraction,'reconstructionSeconds':reconstruction,'totalSeconds':time.perf_counter()-start,'resources':resources()},
        'warnings':['Experimental results may omit or invent structures. Geometry validity does not establish architectural correctness.','Production recognition is shown in the shared original-image coordinate frame. This display alignment does not modify production inference.','Heights and roof properties are assumptions. Single-floor, uniformly scaled flat drawings only.','Both results are fresh recognition previews; existing manual corrections are not included or overwritten.'],'trainingAllowed':False,'projectMutationAllowed':False}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--image',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--width',type=float,required=True);args=p.parse_args()
    try:
        result=run(args.image,args.out,args.width);(args.out/'comparison.json').write_text(json.dumps(result,allow_nan=False),encoding='utf8')
    except Exception as exc:
        print(str(exc),file=sys.stderr);sys.exit(1)
