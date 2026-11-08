"""Eight-orientation raw-image check across the actual frozen experimental roles."""
from pathlib import Path
import itertools,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageOps
from ghai.realworld.stage5e_data import WORK,read,dump,sha,protected
from ghai.realworld.cubicasa import phashes
if __name__=='__main__':
    protected();pool=read(WORK/'pools.json');hashes={};risks=[]
    for role in ('training','monitoring','independentEvaluation'):
        hashes[role]=[]
        for record in pool[role]:
            with Image.open(record['image']['file']) as image:values=[*phashes(image),*phashes(ImageOps.mirror(image))]
            hashes[role].append((record['sourceId'],values))
    for left,right in itertools.combinations(hashes,2):
        for a,ha in hashes[left]:
            for b,hb in hashes[right]:
                distance=min((x^y).bit_count() for x in ha for y in hb)
                if distance<=8:risks.append({'leftRole':left,'left':a,'rightRole':right,'right':b,'distance':distance})
    dump(WORK/'isolation.json',{'passed':not risks,'sources':{k:len(v) for k,v in hashes.items()},
        'poolSha256':sha(WORK/'pools.json'),'relativeOrientations':8,'hammingThreshold':8,
        'crossRoleRisks':risks,'trainingPerformed':False})
    if risks:raise ValueError('Cross-role near duplicate; training prohibited')
    print('Actual frozen roles passed eight-orientation isolation checks')
