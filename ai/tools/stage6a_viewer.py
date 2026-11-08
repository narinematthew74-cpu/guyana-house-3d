"""Offline full-plan A/B/C/D source, segmentation and actual geometry inspector."""
from pathlib import Path
import sys,re
import numpy as np,cv2
from PIL import Image,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
from ghai.realworld.stage5g_geometry import native,band,projected
from ghai.realworld.stage5d_viewer import rings
from ghai.benchmark.viewer import write_viewer
from ghai.nn.infer import probs_from_small,predict_full_mask

def overlay(image,labels):
    palette=np.array([[255,255,255],[220,50,50],[30,160,60],[40,90,220],[230,180,30]],np.uint8)
    colors=palette[labels];rgb=np.asarray(image);mask=labels>0;result=rgb.copy();result[mask]=(rgb[mask]*.6+colors[mask]*.4).astype(np.uint8)
    return Image.fromarray(result)

if __name__=='__main__':
    cv2.setNumThreads(1);directory=WORK/'evaluation-report-v1';report=read(directory/'results.json');inputs={r['sourceId']:r for r in read(PREVIOUS/'prepared-v3/evaluation.json')['rows']};rows=[]
    for index,case in enumerate(report['rows']):
        source=inputs[case['sourceId']];folder=directory/('case-'+str(index).zfill(3));folder.mkdir(exist_ok=False)
        with Image.open(source['image']['file']) as image:original=image.convert('RGB')
        factor=min(1.,1400/max(original.size));size=tuple(round(x*factor) for x in original.size)
        def save(image,name):image.resize(size).save(folder/(name+'.png'))
        save(original,'original');truth=original.copy();draw=ImageDraw.Draw(truth)
        from shapely.geometry import shape,Polygon
        for w in source['groundTruthWalls']['ledger']:rings(draw,shape(w['sourceGeometry']),'#777777',2)
        for label,color in [('door','#159a42'),('window','#205be0')]:
            for o in source['truth'][label] or []:rings(draw,shape(o['geometry']),color,3)
        save(truth,'truth')
        with np.load(Path(source['context']['base'])/'F1_scaled.replay.npz',allow_pickle=False) as z:
            import json
            meta=json.loads(str(z['meta']));probs=probs_from_small(z['p_small'],*z['gray'].shape)
            old=predict_full_mask(probs,meta['f'],(meta['cx'],meta['cy']),z['gray0'].shape);del probs
        old=cv2.warpPerspective(old,np.linalg.inv(source['context']['matrix']),tuple(source['size']),flags=cv2.INTER_NEAREST,borderValue=0)
        save(overlay(original,old),'A-segmentation')
        path=Path(case['path'])/'segmentation.png';new=np.asarray(Image.open(path)) if path.exists() else np.zeros(old.shape,np.uint8)
        save(overlay(original,new),'B-segmentation')
        drawing=original.copy();draw=ImageDraw.Draw(drawing);output=case['outputs']['C']
        if output['house']:
            for w in output['house']['walls']:rings(draw,Polygon(native(np.array(band(w).exterior.coords),output['context'])),'#d43131',2)
            for cls,_,p in projected(output['house'],output['context']):rings(draw,p,'#13983e' if cls=='door' else '#225ce0',3)
        save(drawing,'C-geometry')
        # Full-frame wall differences at native pixels; fixed display resampling only.
        from ghai.benchmark.metrics import reconstructed_wall_mask
        from ghai.realworld.stage5f_quality import reference
        ex,truth_masks=reference(source['context']['base']);truth_wall=cv2.resize(truth_masks['wall'].astype(np.uint8),tuple(source['size']),interpolation=cv2.INTER_NEAREST).astype(bool)
        if output['house']:
            predicted=reconstructed_wall_mask(output['house'],output['context']['origin'],output['context']['mpp'],(source['size'][1],source['size'][0]))
        else:predicted=np.zeros(truth_wall.shape,bool)
        error=np.asarray(original).copy();error[truth_wall&predicted]=[25,140,60];error[truth_wall&~predicted]=[0,165,205];error[~truth_wall&predicted]=[225,40,60]
        save(Image.fromarray(error),'C-differences')
        dump(folder/'inspection.json',case)
        rows.append({'id':source['sourceId'],'path':folder.name,'house':case['outputs']['A']['house'],
            'houses':{mode:o['house'] for mode,o in case['outputs'].items()},'confusion':[[0]],'cohort':case['cohort'],'style':case['style'],
            'categories':{'style':case['style'],'cohort':case['cohort']},'coverage':case['coverage'],
            'metrics':{mode:{'reconstruction':o['reconstructionMetrics'],'recognition':o.get('recognition'),'errors':o.get('errors')} for mode,o in case['outputs'].items()},
            'note':'Production segmentation display is a float16 probability replay; authoritative production metrics are archived float32 observations. Full-plan B/C share exact unchanged-weight predictions. D is an annotation oracle, not deployable recognition. Roof/height/scale remain assumptions.'})
        print('Visualized full-plan comparison',source['sourceId'],flush=True)
    data={'models':[{'runId':'Stage6A isolated full-plan reconstruction','selected':False,'sha256':read(ROOT/'ai/runs/active-model.json')['sha256'],'examples':rows,'syntheticDiagnostics':[]}],
        'protocolHash':sha(WORK/'frozen.json'),'selectedModelUnchanged':True,'researchOnly':True,'failures':[]}
    write_viewer(directory,data);page=directory/'index.html';html=page.read_text(encoding='utf-8')
    controls='<label>Cohort <select id="cohort"><option value="">All drawings</option><option>legacy</option><option>independent</option></select></label><label>Style <select id="style"><option value="">All styles</option>'+''.join('<option>'+s+'</option>' for s in sorted({r['style'] for r in rows}))+'</select></label><label>Experimental 3D <select id="strategy"><option>B</option><option selected>C</option><option>D</option></select></label>'
    html=html.replace('<label>Checkpoint',controls+'<label>Checkpoint').replace('rows=[...m.examples];',"rows=m.examples.filter(r=>(!$('cohort').value||r.cohort===$('cohort').value)&&(!$('style').value||r.style===$('style').value));")
    panels=[('Original full drawing','original.png'),('Source wall/opening annotations','truth.png'),('A: production segmentation display replay','A-segmentation.png'),('B/C: full-plan segmentation, unchanged weights','B-segmentation.png'),('C: corrected wall/opening geometry','C-geometry.png'),('C wall differences: matched green, missing cyan, extra red','C-differences.png')]
    html=html.replace("['Original rendered drawing','input.png'],['Source ground truth','truth.png'],['Prediction and extracted objects','prediction.png'],['Pixel recognition differences','difference.png']",','.join(repr(list(p)) for p in panels)).replace("['input.png','ground-truth.json','prediction.json','inspection.json']","['original.png','inspection.json']")
    html=html.replace('const {house:h,confusion,categories,path,...details}=r;','const {house:h,houses,confusion,categories,path,...details}=r;')
    html=html.replace('let rows=[],house=null,angle=','let rows=[],house=null,peerHouse=null,angle=').replace('house=h;draw();',"house=h;peerHouse=r.houses[$('strategy').value];draw();")
    html=html.replace('w.height||house.wallHeight||2.7','w.height||house.defaults?.wallHeight||2.7')
    begin=html.index('function draw(){');end=html.index('let drag=null;',begin)
    block=html[begin:end].replace("function draw(){const c=$('three')","function render(canvasId,shown){const c=$(canvasId)")
    block=re.sub(r'\bhouse\b','shown',block);html=html[:begin]+block+"function draw(){render('three',house);render('peer-three',peerHouse)}\n"+html[end:]
    html=html.replace('<div class="grid"><figure><figcaption>Errors, matches, confidence and geometry diagnostics</figcaption>',
        '<figure><figcaption>Selected experimental house; D uses ground truth</figcaption><canvas id="peer-three" width="1000" height="550"></canvas></figure><div class="grid"><figure><figcaption>Per-drawing recognition and reconstruction results</figcaption>')
    html=html.replace('Largest pixel error first','Largest C wall-occupancy regression first')
    html=html.replace("function accuracy(r){let n=0,t=0;r.confusion.forEach((row,i)=>row.forEach((v,j)=>{n+=v;if(i===j)t+=v}));return n?t/n:1}","function accuracy(r){return (r.metrics.C.reconstruction.wallOccupancyIoU??0)-(r.metrics.A.reconstruction.wallOccupancyIoU??0)}")
    html=html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.','CubiCasa5K / Kalervo et al.; CC BY-NC-SA 4.0 archive / CC BY-NC 4.0 repository. Noncommercial research only.').replace('Not original scans or Guyanese drawings.','No permissioned Guyanese/Caribbean evaluation cohort.').replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','held-out original drawings; parameters selected only on separate validation data')
    html=html.replace("$('model').onchange=populate;","$('strategy').onchange=show;$('style').onchange=populate;$('cohort').onchange=populate;$('model').onchange=populate;")
    page.write_text(html,encoding='utf-8');dump(directory/'viewer-data.json',data);print('Stage6A six-panel offline inspector written',flush=True)
