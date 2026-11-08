/* Local research viewer. No network, project writes, fitting or result selection. */
const data=JSON.parse(document.getElementById('case-data').textContent);
const canvas=document.getElementById('plan'),ctx=canvas.getContext('2d'),mode=document.getElementById('mode');
const original=new Image(),segmentation=new Image();original.src='source-preview.jpg';segmentation.src='segmentation-preview.png';
let selected=null,yaw=.6,pitch=.75,drag=null;
const scale=Math.min(canvas.width/data.size[0],canvas.height/data.size[1]);
const rings=g=>g.type==='Polygon'?g.coordinates:g.coordinates.flat();
function path(g){const p=new Path2D();for(const ring of rings(g)){ring.forEach(([x,y],i)=>i?p.lineTo(x*scale,y*scale):p.moveTo(x*scale,y*scale));p.closePath();}return p;}
function centre(g){const r=rings(g)[0];return r.reduce((a,p)=>[a[0]+p[0]/r.length,a[1]+p[1]/r.length],[0,0]);}
const nodes=new Map(data.scene.nodes.map(n=>[n.id,n]));
function overlay(g,color,fill=false){const p=path(g);ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke(p);if(fill){ctx.fillStyle=color+'30';ctx.fill(p,'evenodd');}}
function draw(){
 ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(mode.value==='raw'?segmentation:original,0,0,data.size[0]*scale,data.size[1]*scale);
 if(mode.value==='original'||mode.value==='raw')return;
 if(['A','B','T'].includes(mode.value)){for(const g of data.regions[mode.value])overlay(g.geometry,'#7c3aed',true);return;}
 if(mode.value==='loss'){
  const misses=new Set(data.metrics.T.instances.missedIds),merges=new Set(data.metrics.T.mergedPredictionIds);
  for(const t of data.truth)if(misses.has(t.id))overlay(t.geometry,'#dc2626');
  for(const p of data.regions.T)overlay(p.geometry,merges.has(p.id)?'#d97706':'#2563eb');
 }else{
  for(const n of data.scene.nodes.filter(n=>n.kind==='room'))overlay(n.geometry,n.attributes.selectedForDisposablePreview?'#7c3aed':'#d97706',n.id===selected);
  if(mode.value==='graph')for(const e of data.scene.relationships){
   const points=e.objects.map(i=>nodes.get(i)).filter(Boolean).map(n=>centre(n.geometry));if(points.length<2)continue;
   ctx.beginPath();points.forEach(([x,y],i)=>i?ctx.lineTo(x*scale,y*scale):ctx.moveTo(x*scale,y*scale));ctx.strokeStyle=e.kind==='room_connects_room'?'#05966999':'#0891b255';ctx.lineWidth=1;ctx.stroke();
  }
 }
}
canvas.addEventListener('click',e=>{
 const box=canvas.getBoundingClientRect(),x=(e.clientX-box.left)*canvas.width/box.width,y=(e.clientY-box.top)*canvas.height/box.height;
 const hit=data.scene.nodes.filter(n=>n.kind==='room').find(n=>ctx.isPointInPath(path(n.geometry),x,y,'evenodd'));
 selected=hit?.id;document.getElementById('details').textContent=hit?JSON.stringify(hit,null,2):'No room candidate at this point. Missing evidence does not prove absence.';draw();
});
mode.addEventListener('change',draw);original.onload=draw;segmentation.onload=draw;
document.getElementById('metrics').textContent=JSON.stringify({metrics:data.metrics,diagnostics:data.scene.diagnostics,projectionLedger:data.ledger},null,2);
const review=document.getElementById('review');
for(const n of data.scene.nodes.filter(n=>n.kind==='room'&&!n.attributes.selectedForDisposablePreview)){
 const button=document.createElement('button');button.textContent=n.id+' — '+n.attributes.reviewReasons.join('; ');
 button.onclick=()=>{selected=n.id;mode.value='candidates';document.getElementById('details').textContent=JSON.stringify(n,null,2);draw();};review.append(button);
}
// Orthographic 3D rendering of actual disposable HouseModel polygons and wall apertures.
// Mesh parts are kept separate from semantic room counts. All views share camera angles.
function facesFor(h){
 const faces=h.rooms.map(r=>({points:r.polygon.map(([x,z])=>[x,0,z]),color:'#c9b7e8'}));
 function prism(a,b,t,lo,hi){if(hi<=lo)return;const dx=b[0]-a[0],dz=b[1]-a[1],len=Math.hypot(dx,dz);if(!len)return;
  const n=[-dz/len*t/2,dx/len*t/2],base=[[a[0]+n[0],a[1]+n[1]],[b[0]+n[0],b[1]+n[1]],[b[0]-n[0],b[1]-n[1]],[a[0]-n[0],a[1]-n[1]]];
  faces.push({points:base.map(([x,z])=>[x,hi,z]),color:'#aab6c0'});
  for(let i=0;i<4;i++){const j=(i+1)%4;faces.push({points:[[base[i][0],lo,base[i][1]],[base[j][0],lo,base[j][1]],[base[j][0],hi,base[j][1]],[base[i][0],hi,base[i][1]]],color:i%2?'#cbd5e1':'#94a3b8'});}
 }
 for(const w of h.walls){const len=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]),height=w.height??h.defaults.wallHeight;
  if(!len)continue;const at=x=>[w.start[0]+(w.end[0]-w.start[0])*x/len,w.start[1]+(w.end[1]-w.start[1])*x/len];
  const openings=h.openings.filter(o=>o.wallId===w.id),cuts=[0,len,...openings.flatMap(o=>[Math.max(0,o.offset-o.width/2),Math.min(len,o.offset+o.width/2)])].sort((a,b)=>a-b);
  for(let i=1;i<cuts.length;i++){const l=cuts[i-1],r=cuts[i],mid=(l+r)/2,o=openings.find(o=>Math.abs(mid-o.offset)<o.width/2);
   if(o){const sill=o.type==='door'?0:(o.sillHeight??.9);prism(at(l),at(r),w.thickness,0,sill);prism(at(l),at(r),w.thickness,sill+o.height,height);}
   else prism(at(l),at(r),w.thickness,0,height);
  }
 }
 return faces;
}
const views=['A','B','T'].map(k=>({key:k,canvas:document.getElementById('view-'+k),faces:facesFor(data.houses[k])}));
function draw3d(){for(const view of views){const c=view.canvas,g=c.getContext('2d'),pts=view.faces.flatMap(f=>f.points);g.clearRect(0,0,c.width,c.height);if(!pts.length)continue;
 let xmin=Infinity,xmax=-Infinity,zmin=Infinity,zmax=-Infinity;for(const p of pts){xmin=Math.min(xmin,p[0]);xmax=Math.max(xmax,p[0]);zmin=Math.min(zmin,p[2]);zmax=Math.max(zmax,p[2]);}
 const cx=(xmin+xmax)/2,cz=(zmin+zmax)/2,s=Math.min(c.width,c.height)/(Math.max(xmax-xmin,zmax-zmin,1)*1.65);
 function project([x,y,z]){x-=cx;z-=cz;const X=x*Math.cos(yaw)-z*Math.sin(yaw),Z=x*Math.sin(yaw)+z*Math.cos(yaw);return [c.width/2+X*s,c.height*.60+(Z*Math.sin(pitch)-y*Math.cos(pitch))*s,Z*Math.cos(pitch)+y*Math.sin(pitch)];}
 const sorted=view.faces.map(f=>({...f,p:f.points.map(project)})).sort((a,b)=>a.p.reduce((s,p)=>s+p[2],0)/a.p.length-b.p.reduce((s,p)=>s+p[2],0)/b.p.length);
 for(const f of sorted){g.beginPath();f.p.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();g.fillStyle=f.color;g.fill();g.strokeStyle='#47556930';g.lineWidth=.35;g.stroke();}
}}
for(const view of views){view.canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY];view.canvas.setPointerCapture(e.pointerId);};view.canvas.onpointerup=()=>drag=null;view.canvas.onpointermove=e=>{if(!drag)return;yaw+=(e.clientX-drag[0])*.01;pitch=Math.max(.15,Math.min(1.4,pitch+(e.clientY-drag[1])*.01));drag=[e.clientX,e.clientY];draw3d();};}
draw3d();window.stage7bInspection={loaded:true,caseId:data.sourceId,views:views.length,sceneNodes:data.scene.nodes.length};
