"""Choose visual inspection cases by measured gains AND regressions, without tuning."""
from pathlib import Path
import sys
from PIL import Image,ImageOps,ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import WORK,read,dump

if __name__=='__main__':
    root=WORK/'evaluation-report-v1';rows=read(root/'results.json')['rows'];ranked=read(WORK/'analysis.json')['comparisons']['A-to-C']['pooled']['wallOccupancy']['rows']
    selected=[ranked[0],ranked[-1]];evidence=[]
    panels=[('Original','original.png'),('Source annotations','truth.png'),('A production','A-segmentation.png'),('B/C full-plan','B-segmentation.png'),('C reconstructed geometry','C-geometry.png'),('C differences','C-differences.png')]
    for tag,item in zip(('regression','gain'),selected):
        index=next(i for i,row in enumerate(rows) if row['sourceId']==item['sourceId']);sheet=Image.new('RGB',(1800,1320),'white');draw=ImageDraw.Draw(sheet)
        draw.text((12,12),f"{item['sourceId']} | wall-occupancy IoU A={item['left']:.4f} C={item['right']:.4f} delta={item['difference']:+.4f}",fill='black')
        for n,(title,name) in enumerate(panels):
            x,y=(n%3)*600,(n//3)*640+36;draw.text((x+10,y),title,fill='black')
            with Image.open(root/f'case-{index:03d}'/name) as image:image=ImageOps.contain(image.convert('RGB'),(586,600))
            sheet.paste(image,(x+(600-image.width)//2,y+24+(600-image.height)//2))
        path=WORK/f'visual-{tag}.png';sheet.save(path);evidence.append({'selection':tag,'sourceId':item['sourceId'],'caseIndex':index,'file':str(path),'metrics':item})
    dump(WORK/'visual-selection.json',{'selection':'Largest negative and positive eligible wall-occupancy change; no parameter changes','rows':evidence})
