"""Self-contained offline inspection UI. Canvas renderer uses actual HouseModel geometry."""
import json


def write_viewer(directory, results):
    # Inline JSON avoids file:// fetch/CORS failures; PNGs are ordinary relative files.
    import copy
    view = copy.deepcopy(results)
    for m in view["models"]:
        for diagnostic in m["syntheticDiagnostics"]:
            r = dict(diagnostic)
            r.update(id=r["id"] + (" prepared" if r["adapt"] else " raw"),
                     categories={"kind": "synthetic", "capture": r["category"], "group": r["sourceGroup"]},
                     house=r["houseModel"], confusion=[[0]],
                     synthetic=True)
            m["examples"].append(r)
    data = json.dumps(view, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    (directory / "index.html").write_text(HTML.replace("__DATA__", data), encoding="utf-8")


HTML = r'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'">
<title>GuyanaHouse 3D — recognition benchmark</title>
<style>
body{font:15px system-ui;background:#12202b;color:#edf3f6;margin:24px}select,button,input{font:inherit;padding:8px;margin:5px;background:#243848;color:white;border:1px solid #708393}header{position:sticky;top:0;background:#12202b;padding:8px;z-index:1}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(350px,1fr));gap:14px}figure{margin:0;padding:12px;background:#203340;border-radius:8px}img{width:100%;background:white}canvas{width:100%;height:420px;background:#f5f5ef;touch-action:none}pre{max-height:600px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}a{color:#85d9ff}.note{color:#c4d9e5}figcaption{margin-bottom:8px}h1{font-size:22px}.legend span{padding:4px;color:#fff}.correct{background:#28964b}.missing{background:#007f9f}.extra{background:#c32f3c}.wrong{background:#b522b5}
</style><header><h1>Floor-plan recognition inspection</h1>
<label>Checkpoint <select id="model"></select></label><label>Example <select id="example"></select></label>
<button id="prev">Previous</button><button id="next">Next</button><label><input type="checkbox" id="worst">Largest pixel error first</label>
<p id="scope" class="note"></p></header>
<p class="legend"><span class="correct">Correct foreground</span> <span class="missing">Missed / background prediction</span> <span class="extra">Extra foreground</span> <span class="wrong">Incorrect class</span></p>
<p class="note">Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.
Not original scans or Guyanese drawings. Object matches use source polygons at IoU ≥ 0.5; pixel colors show segmentation differences.
Softmax confidence is uncalibrated. Heights, roof and sill dimensions may be assumptions.</p>
<div class="grid" id="panels"></div>
<figure><figcaption>Generated 3D wall and opening inspection — drag to orbit, scroll to zoom</figcaption><canvas id="three" width="1000" height="550"></canvas>
<p class="note">Rendered from the generated HouseModel: gray wall volumes, green door outlines, blue window outlines. Roof is hidden for inspection. This view does not establish architectural accuracy.</p></figure>
<div class="grid"><figure><figcaption>Errors, matches, confidence and geometry diagnostics</figcaption><pre id="details"></pre></figure>
<figure><figcaption>Downloads and provenance</figcaption><div id="links"></div><pre id="provenance"></pre></figure></div>
<script id="data" type="application/json">__DATA__</script><script>
const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);
let rows=[],house=null,angle=-.7,tilt=.65,zoom=1;
data.models.forEach((m,i)=>{let o=new Option(m.runId+(m.selected?' (selected)':''),i);$('model').add(o)});
function populate(){const old=rows[+$('example').value]?.id,m=data.models[+$('model').value];rows=[...m.examples];if($('worst').checked)rows.sort((a,b)=>accuracy(a)-accuracy(b));$('example').replaceChildren();rows.forEach((r,i)=>$('example').add(new Option(r.id,i)));const k=rows.findIndex(r=>r.id===old);$('example').value=Math.max(0,k);show()}
function accuracy(r){let n=0,t=0;r.confusion.forEach((row,i)=>row.forEach((v,j)=>{n+=v;if(i===j)t+=v}));return n?t/n:1}
function show(){const r=rows[+$('example').value],m=data.models[+$('model').value];if(!r)return;
 $('scope').textContent=`${r.id} • ${JSON.stringify(r.categories)} • ${m.examples.filter(x=>!x.synthetic).length} rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics • model SHA256 ${m.sha256}`;
 $('panels').replaceChildren();(r.synthetic?[['Original synthetic drawing','input.png'],['Production inference overlay',r.overlay]]:[['Original rendered drawing','input.png'],['Source ground truth','truth.png'],['Prediction and extracted objects','prediction.png'],['Pixel recognition differences','difference.png']]).forEach(([label,file])=>{if(!file)return;const f=document.createElement('figure'),c=document.createElement('figcaption'),img=document.createElement('img');c.textContent=label;img.src=r.path+'/'+file;img.alt=label+' '+r.id;f.append(c,img);$('panels').append(f)});
 const {house:h,confusion,categories,path,...details}=r;$('details').textContent=JSON.stringify(details,null,2);$('provenance').textContent=JSON.stringify({protocolHash:data.protocolHash,selectedModelUnchanged:data.selectedModelUnchanged,failures:data.failures},null,2);
 $('links').replaceChildren();(r.synthetic?['input.png']:['input.png','ground-truth.json','prediction.json','inspection.json']).forEach(file=>{const a=document.createElement('a');a.href=r.path+'/'+file;a.textContent=file;a.style.display='block';$('links').append(a)});if(r.synthetic){const p=document.createElement('p');p.textContent='Ground truth: counts/dimensions only, listed in diagnostics. No aligned segmentation annotations; pixel differences and detection precision/recall are unavailable.';$('links').append(p)}house=h;draw();}
function draw(){const c=$('three'),ctx=c.getContext('2d');ctx.clearRect(0,0,c.width,c.height);if(!house){ctx.fillStyle='#223';ctx.fillText('No valid reconstruction; inspect the recorded error.',30,40);return}
const walls=house.walls,pts=walls.flatMap(w=>[w.start,w.end]),xs=pts.map(p=>p[0]),zs=pts.map(p=>p[1]),cx=(Math.min(...xs)+Math.max(...xs))/2,cz=(Math.min(...zs)+Math.max(...zs))/2;
const scale=Math.min(c.width/(Math.max(...xs)-Math.min(...xs)+6),c.height/(Math.max(...zs)-Math.min(...zs)+6))*zoom;
function proj(p){let x=p[0]-cx,z=p[2]-cz,rx=x*Math.cos(angle)-z*Math.sin(angle),rz=x*Math.sin(angle)+z*Math.cos(angle);return[c.width/2+rx*scale,c.height*.64+(rz*Math.sin(tilt)-p[1]*Math.cos(tilt))*scale]}
function poly(ps,color,stroke='#55636c'){ctx.beginPath();ps.map(proj).forEach((p,i)=>i?ctx.lineTo(...p):ctx.moveTo(...p));ctx.closePath();ctx.fillStyle=color;ctx.fill();ctx.strokeStyle=stroke;ctx.lineWidth=1;ctx.stroke()}
const faces=[];
for(const w of walls){let [ax,az]=w.start,[bx,bz]=w.end,L=Math.hypot(bx-ax,bz-az);if(!L)continue;let ux=(bx-ax)/L,uz=(bz-az)/L,nx=-uz*w.thickness/2,nz=ux*w.thickness/2,H=w.height||house.wallHeight||2.7;
 const openings=(house.openings||[]).filter(o=>o.wallId===w.id),cuts=[0,L,...openings.flatMap(o=>[Math.max(0,o.offset-o.width/2),Math.min(L,o.offset+o.width/2)])].sort((a,b)=>a-b);
 function solid(a,b,low,high){if(b-a<.0001||high-low<.0001)return;let x=ax+ux*a,z=az+uz*a,X=ax+ux*b,Z=az+uz*b,base=[[x+nx,low,z+nz],[X+nx,low,Z+nz],[X-nx,low,Z-nz],[x-nx,low,z-nz]],top=base.map(p=>[p[0],high,p[2]]);[[...top],[base[0],base[1],top[1],top[0]],[base[1],base[2],top[2],top[1]],[base[2],base[3],top[3],top[2]],[base[3],base[0],top[0],top[3]]].forEach((ps,i)=>faces.push({ps,color:i===0?'#becbd2':'#899eab',depth:ps.reduce((s,p)=>s+(p[0]-cx)*Math.sin(angle)+(p[2]-cz)*Math.cos(angle),0)/ps.length}))}
 for(let i=1;i<cuts.length;i++){let a=cuts[i-1],b=cuts[i],mid=(a+b)/2,o=openings.find(o=>mid>o.offset-o.width/2&&mid<o.offset+o.width/2);if(o){let sill=o.sillHeight||0;solid(a,b,0,sill);solid(a,b,Math.min(H,sill+o.height),H)}else solid(a,b,0,H)}
}
faces.sort((a,b)=>a.depth-b.depth).forEach(f=>poly(f.ps,f.color));
for(const o of house.openings||[]){let w=walls.find(w=>w.id===o.wallId);if(!w)continue;let L=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]),ux=(w.end[0]-w.start[0])/L,uz=(w.end[1]-w.start[1])/L,a=o.offset-o.width/2,b=o.offset+o.width/2,s=o.sillHeight||0;const ps=[[w.start[0]+ux*a,s,w.start[1]+uz*a],[w.start[0]+ux*b,s,w.start[1]+uz*b],[w.start[0]+ux*b,s+o.height,w.start[1]+uz*b],[w.start[0]+ux*a,s+o.height,w.start[1]+uz*a]];ctx.beginPath();ps.map(proj).forEach((p,i)=>i?ctx.lineTo(...p):ctx.moveTo(...p));ctx.closePath();ctx.strokeStyle=o.type==='door'?'#008638':'#0069df';ctx.lineWidth=2;ctx.stroke()}}
let drag=null;$('three').onpointerdown=e=>{drag=[e.clientX,e.clientY];e.target.setPointerCapture(e.pointerId)};$('three').onpointermove=e=>{if(drag){angle+=(e.clientX-drag[0])*.01;tilt=Math.max(.15,Math.min(1.3,tilt+(e.clientY-drag[1])*.005));drag=[e.clientX,e.clientY];draw()}};$('three').onpointerup=()=>drag=null;$('three').onpointercancel=()=>drag=null;$('three').onwheel=e=>{e.preventDefault();zoom=Math.max(.3,Math.min(4,zoom*Math.exp(-e.deltaY*.001)));draw()};
$('model').onchange=populate;$('worst').onchange=populate;$('example').onchange=show;$('prev').onclick=()=>{$('example').selectedIndex=Math.max(0,$('example').selectedIndex-1);show()};$('next').onclick=()=>{$('example').selectedIndex=Math.min(rows.length-1,$('example').selectedIndex+1);show()};populate();
</script></html>'''
