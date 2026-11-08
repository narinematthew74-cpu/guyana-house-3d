"""Two small oracle-scaffold browser tasks, not a human-performance study."""
from pathlib import Path
import sys,copy,base64
import numpy as np
from shapely.geometry import shape,Polygon,mapping
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import *

if __name__=='__main__':
    out=fresh(WORK/'effort-fixtures-v3');rows=read(WORK/'prepared-v3/validation.json')['rows'];fixtures=[]
    policy=read(ROOT/'ai/experiments/stage5g/protocol-v1.json');profile=read(PREVIOUS/'frozen-calibration.json')['configuration']['geometryProfile']
    for sid in ('colorful/14935','high_quality_architectural/3195'):
        r=next(r for r in rows if r['sourceId']==sid);mpp=15/r['size'][0]
        context={'matrix':np.eye(3).tolist(),'mpp':mpp,'origin':[0,0]}
        objects=[{'id':g['sourceId'],'cls':'wall','geometry':{'points':list(shape(g['sourceGeometry']).exterior.coords),'holes':[]},
            'attributes':{'sourceGroupKey':g['sourceGroupKey'],'wallRole':'exterior' if g.get('wall',{}).get('exterior') else 'interior'}} for g in r['groundTruthWalls']['ledger']]
        verified=source_walls({'objects':objects},context,policy);house=copy.deepcopy(r['baselineHouse']);house.update(walls=verified['walls'],rooms=[],openings=[])
        assert not validate_house(house)
        targets=[]
        for label in ('door','window'):
            for proposal in sorted((p for p in r['raw'] if p['label']==label and p['score']>=.1),key=lambda p:-p['score']):
                pshape=proposal_geometry(proposal)
                matches=sorted([(iou(pshape,shape(o['geometry'])),o) for o in r['truth'][label]],key=lambda v:-v[0])
                if not matches or matches[0][0]<.5:continue
                gt=matches[0][1];parent=parent_walls(gt['id'],verified['ledger'])
                if len(parent)!=1 or not parent[0]['verified']:continue
                cp={**proposal,'geometry':mapping(pshape)};cp['id']=gt['id']
                trial=place(house,[cp],context,profile,mode='parent',wall_ledger=verified['ledger'],source_key=sid)
                if not trial['house']['openings']:continue
                aperture=projected(trial['house'],context)[0][2]
                if iou(aperture,shape(gt['geometry']))<.5:continue
                targets.append({'id':proposal['id'],'label':label,'scoreUncalibrated':proposal['score'],
                    'geometry':{'type':'polygon','points':[list(v) for v in pshape.exterior.coords][:-1]},
                    'supportObjectId':parent[0]['wallId'],'groundTruth':gt,'detectorSourceIoU':matches[0][0]})
                break
        assert len(targets)>=1,(sid,len(targets))
        image='data:image/png;base64,'+base64.b64encode(Path(r['image']['file']).read_bytes()).decode()
        walls=[{'id':w['id'],'label':'wall','confidence':None,'geometry':{'type':'polyline','points':native([w['start'],w['end']],context).tolist()},
            'attributes':{'thicknessM':w['thickness'],'exterior':w['exterior']}} for w in house['walls']]
        bindings={w['id']:{'walls':[w['id']],'openings':[],'rooms':[]} for w in house['walls']}
        for mode in ('manual','review'):
            candidates=[] if mode=='manual' else [{'id':t['id'],'label':t['label'],'confidence':t['scoreUncalibrated'],'geometry':t['geometry'],'attributes':{}} for t in targets]
            sheet={'documentId':'diagnostic-'+sid.replace('/','-'),'sourceDocument':'F1_scaled.png','sourceHash':sha(r['image']['file']),
                'sourcePage':1,'sourceView':'floor-plan','coordinateFrame':'prepared-sheet-pixels','width':r['size'][0],'height':r['size'][1],
                'modelVersion':'Stage5G oracle wall scaffold + existing YOLOX proposals','pipelineVersion':'Stage5G-task/1','objects':walls+candidates,
                'image':image,'originalImage':image,'rights':{'source':'CubiCasa5K '+sid,'license':'Noncommercial research only','permission':'Official archived research data; no commercial authorization'},
                'reconstruction':{'documentId':'diagnostic-'+sid.replace('/','-'),'floorId':'ground','metresPerPixel':mpp,'originM':[0,0],
                    'scaleStatus':'confirmed','scaleBasis':'Illustrative 15 m full-image span; NOT measured building scale','bindings':{**bindings,**{t['id']:{'walls':[],'openings':[],'rooms':[]} for t in candidates}}}}
            reply={'ok':True,'house':house,'reviewStore':{'schemaVersion':1,'sheets':[sheet],'examples':[]},'problems':[],
                'warnings':['Diagnostic task: verified wall scaffold and oracle-preselected true proposals, no false-positive screening.'],
                'model':{'run':'Isolated Stage5G interaction task','licenceClass':'research_only'}}
            name=sid.replace('/','-')+'-'+mode+'.json';dump(out/name,reply)
            fixtures.append({'sourceId':sid,'image':r['image']['file'],'mode':mode,'replyFile':str(out/name),'targets':targets,'context':context})
    dump(out/'tasks.json',{'fixtures':fixtures,'actualHumanStudy':False,'oracleGroundTruthUsedForScaffoldAndTargetSelection':True,
        'scope':'Add up to one already-detected true door/window per category per drawing, only where a reference-agreeing placement exists. Missing categories are explicitly absent from this restricted task. No missed-object search, false-positive screening, wall repair or full-house task. Native source pixels are retained without cropping.'})
