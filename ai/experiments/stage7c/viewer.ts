import * as THREE from 'three';
import {planPolygonGeometry} from '../../../frontend/src/components/meshUtils';
import {buildWallPieces,buildOpeningFills,labelPoint} from '../../../frontend/src/lib/geometry';
import {correctObject} from '../../../frontend/src/lib/aiCorrections';
// Stage3 retains the review audit. Its polygon-only schema cannot encode holes;
// authoritative geometry lives in the typed research document, never its envelope.
const token=new URLSearchParams(location.search).get('token')!;
const $=(id:string)=>document.getElementById(id)!;
let state:any,payload:any,selected:string[]=[],splitPoints:number[][]|null=null,angle=.65,drag:number|null=null;
let renderer:THREE.WebGLRenderer,scene:THREE.Scene,camera:THREE.OrthographicCamera;
const labels:{element:HTMLElement,position:THREE.Vector3}[]=[];
const parts=(g:any)=>g.type==='Polygon'?[g.coordinates]:g.coordinates;
const live=(e:any)=>!['review','rejected'].includes(e.status);
const entities=()=>state.document.entities;
const regions=()=>[...entities(),...state.document.candidates];
async function request(action:string,extra:any={}){
 const response=await fetch('/action',{method:'POST',headers:{'Content-Type':'application/json','X-Research-Token':token},body:JSON.stringify({action,...extra})});
 const result=await response.json();if(!response.ok)throw Error(result.error);state=result.state;draw();return result;
}
function select(ids:string[]){selected=ids;for(const o of ($('objects') as HTMLSelectElement).options)o.selected=ids.includes(o.value);$('details').textContent=JSON.stringify(regions().filter((e:any)=>ids.includes(e.id)),null,2);}
function reviewAudit(action:string){
 let store=state.stage3ReviewStore;
 if(!store){const [width,height]=payload.imageSize;store={schemaVersion:1,examples:[],sheets:[{documentId:state.document.source_id,sourceDocument:state.document.source_id,sourceHash:state.document.image_sha256,sourcePage:0,sourceView:'research source pixels',coordinateFrame:'prepared-sheet-pixels',width,height,modelVersion:'unchanged-production',pipelineVersion:'stage7c-research',objects:[],rights:{source:'CubiCasa5K',license:'CC BY-NC-SA 4.0',permission:'research only'}}]};}
 let sheet=store.sheets[0];
 for(const id of selected){const entity=regions().find((e:any)=>e.id===id);const points=parts(entity.geometry).flat(2) as number[][];const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const box={type:'box',points:[[Math.max(0,Math.min(...xs)),Math.max(0,Math.min(...ys))],[Math.min(sheet.width,Math.max(...xs)),Math.min(sheet.height,Math.max(...ys))]]};
  if(!sheet.objects.some((o:any)=>o.id===id)){sheet={...sheet,objects:[...sheet.objects,{id,label:'room',confidence:null,geometry:box,attributes:{geometryRole:'envelope-only; authoritative holes and parts in research document',sourceGeometry:entity.geometry}}]};store={...store,sheets:[sheet]};}
  store=correctObject(store,undefined,sheet,id,action==='reject'?'delete':action==='confirm'?'accept':'correct',{label:'room',attributes:{researchAction:action,authoritativeGeometry:entity.geometry,trainingApproved:false},reviewer:'Research reviewer',requestId:crypto.randomUUID()});
 }
 return store;
}
async function act(action:string,extra:any={}){
 try{if(!['undo','redo','save','reload'].includes(action)&&!selected.length)throw Error('Select a region first.');
  const stage3Store=['undo','redo','save','reload'].includes(action)?undefined:reviewAudit(action);
  const result=await request(action,{ids:selected,stage3Store,...extra});$('status').textContent=result.saved?'Saved separately: '+result.saved:action+' complete — production project unchanged';
 }catch(e){$('status').textContent=String(e);throw e;}
}
function drawPlan(){
 const [w,h]=payload.imageSize;const svg=$('plan');svg.setAttribute('viewBox',`0 0 ${w} ${h}`);svg.replaceChildren();const ns='http://www.w3.org/2000/svg';
 const im=document.createElementNS(ns,'image');im.setAttribute('href','/image?token='+encodeURIComponent(token));im.setAttribute('width',w);im.setAttribute('height',h);svg.append(im);
 for(const e of [...state.document.candidates,...entities()]){
  const p=document.createElementNS(ns,'path');p.setAttribute('d',parts(e.geometry).map((poly:any)=>poly.map((ring:any)=>'M'+ring.map((p:any)=>p.join(',')).join('L')+'Z').join(' ')).join(' '));
  const color=e.status==='rejected'?'#737b85':e.kind==='RoomCandidate'?'#dc8a20':e.status==='confirmed'?'#098653':'#7e38bd';
  p.setAttribute('fill',color);p.setAttribute('fill-opacity',e.kind==='RoomCandidate'?'0.04':'0.22');p.setAttribute('fill-rule','evenodd');p.setAttribute('stroke',color);p.setAttribute('stroke-width','2');
  if(e.kind==='RoomCandidate')p.setAttribute('stroke-dasharray','5,5');p.addEventListener('click',ev=>{if(splitPoints!==null)return;select(ev.ctrlKey?[...new Set([...selected,e.id])]:[e.id]);});svg.append(p);
 }
}
function sourcePoint(p:number[],context:any){const v=new THREE.Vector3((p[0]+context.origin[0])/context.mpp,(p[1]+context.origin[1])/context.mpp,1);const m=new THREE.Matrix3().set(...context.matrix.flat() as [number,number,number,number,number,number,number,number,number]).invert();v.applyMatrix3(m);return [v.x/v.z,v.y/v.z];}
function world(p:number[]){const c=state.document.context;return [p[0]*c.mpp-c.origin[0],p[1]*c.mpp-c.origin[1]];}
function addFloor(geometry:any,owner:string,color:number){
 for(const poly of parts(geometry)){const rings=poly.map((r:any)=>r.map(world));const mesh=new THREE.Mesh(planPolygonGeometry(rings[0],rings.slice(1)),new THREE.MeshBasicMaterial({color,side:THREE.DoubleSide}));mesh.position.y=.005;mesh.userData.ownerId=owner;scene.add(mesh);}
}
function label(id:string,name:string,geometry:any){const ring=parts(geometry)[0][0].map(world);const p=labelPoint(ring);const el=document.createElement('span');el.className='label';el.dataset.roomId=id;el.textContent=name;el.title=id;$('view').append(el);labels.push({element:el,position:new THREE.Vector3(p[0],.1,p[1])});}
function draw3D(){
 const began=performance.now();if(!renderer){renderer=new THREE.WebGLRenderer({antialias:true});renderer.setSize($('view').clientWidth,560);$('view').append(renderer.domElement);renderer.setClearColor(0x1d2c3b);}
 if(scene)scene.traverse((o:any)=>{o.geometry?.dispose();if(o.material)o.material.dispose();});
 for(const l of labels)l.element.remove();labels.length=0;scene=new THREE.Scene();
 const variant=($('variant') as HTMLSelectElement).value;const model=variant==='D'?state.document.structural_house:payload.comparisons[variant].house;
 const context=variant==='D'?state.document.context:payload.comparisons[variant].context;
 const points=[[0,0],[1,0],[0,1]].map(p=>world(sourcePoint(p,context)));const [a,b,c]=points;
 const transform=new THREE.Matrix4().set(b[0]-a[0],0,c[0]-a[0],a[0],0,1,0,0,b[1]-a[1],0,c[1]-a[1],a[1],0,0,0,1);
 for(const piece of [...buildWallPieces(model),...buildOpeningFills(model)]){
  const m=new THREE.Mesh(new THREE.BoxGeometry(...piece.size as [number,number,number]),new THREE.MeshBasicMaterial({color:piece.kind==='glass'?0x69bedb:piece.kind==='door-leaf'?0xb98a57:0xc2c9d0}));
  m.position.set(...piece.center as [number,number,number]);m.rotation.y=piece.rotationY;m.updateMatrix();m.applyMatrix4(transform);scene.add(m);
 }
 if(variant==='D'){
  for(const surface of state.document.surfaces)addFloor(surface.geometry,surface.owner_id,0x8266ae);
  for(const e of entities().filter(live))label(e.id,e.kind==='ArchitecturalSpace'?'Reviewed space':e.status==='confirmed'?'Reviewed room':'Proposed room',e.geometry);
 }else for(const room of model.rooms){const geometry={type:'Polygon',coordinates:[room.polygon.map((p:number[])=>sourcePoint(p,context))]};addFloor(geometry,room.id,0x557fa0);label(room.id,room.name,geometry);}
 const [w,h]=payload.imageSize;const centre=world([w/2,h/2]);const span=Math.max(w,h)*state.document.context.mpp;const aspect=$('view').clientWidth/560;
 camera=new THREE.OrthographicCamera(-span*.75*aspect,span*.75*aspect,span*.75,-span*.75,.01,2000);camera.userData.centre=centre;camera.userData.span=span;render();
 const triangles=scene.children.reduce((n:number,o:any)=>n+(o.geometry?(o.geometry.index?.count??o.geometry.attributes.position.count)/3:0),0);
 (window as any).stage7c={loaded:true,variant,roomLabels:labels.length,activeEntities:entities().filter(live).length,surfaces:state.document.surfaces.length,triangles,renderMilliseconds:performance.now()-began,stage3Examples:state.stage3ReviewStore?.examples.length??0,structuralHouse:state.document.structural_house};
}
function render(){const [x,z]=camera.userData.centre,s=camera.userData.span;camera.position.set(x+Math.sin(angle)*s,s*.9,z+Math.cos(angle)*s);camera.lookAt(x,0,z);renderer.render(scene,camera);for(const l of labels){const p=l.position.clone().project(camera);l.element.style.left=((p.x+1)/2*$('view').clientWidth)+'px';l.element.style.top=((-p.y+1)/2*560)+'px';}}
function draw(){
 const list=$('objects') as HTMLSelectElement;list.replaceChildren();for(const e of regions()){const o=document.createElement('option');o.value=e.id;o.textContent=`${e.kind} · ${e.status} · ${e.id}`;list.append(o);}select(selected.filter(id=>regions().some((e:any)=>e.id===id)));
 $('counts').textContent=`${entities().filter(live).length} active semantic spaces · ${state.document.surfaces.length} floor surfaces · ${state.document.candidates.length} retained candidates. Render triangles never create room identities.`;drawPlan();draw3D();
}
async function init(){payload=await(await fetch('/state',{headers:{'X-Research-Token':token}})).json();state=payload.state;
 for(const id of ['confirm','reject','merge','open_space','undo','redo','save','reload'])$(id).onclick=()=>void act(id).catch(()=>{});
 $('split').onclick=()=>{if(selected.length!==1){$('status').textContent='Select one region.';return;}splitPoints=[];$('status').textContent='Click two points spanning the selected region. No wall will be created.';};
 $('plan').onclick=ev=>{if(splitPoints===null)return;const svg=$('plan') as unknown as SVGSVGElement;const pt=svg.createSVGPoint();pt.x=ev.clientX;pt.y=ev.clientY;const p=pt.matrixTransform(svg.getScreenCTM()!.inverse());splitPoints.push([p.x,p.y]);if(splitPoints.length===2){const line=splitPoints;splitPoints=null;void act('split',{line}).catch(()=>{});}};
 $('objects').onchange=()=>select(Array.from(($('objects') as HTMLSelectElement).selectedOptions).map(o=>o.value));$('variant').onchange=draw3D;
 $('view').onpointerdown=e=>{drag=e.clientX;$('view').setPointerCapture(e.pointerId);};$('view').onpointermove=e=>{if(drag!==null){angle+=(e.clientX-drag)*.01;drag=e.clientX;render();}};$('view').onpointerup=()=>{drag=null;};
 draw();(window as any).stage7cTest={select,act,getState:()=>structuredClone(state)};
}
void init().catch(e=>{$('status').textContent=String(e);});
