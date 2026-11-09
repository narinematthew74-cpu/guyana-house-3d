/** Local deterministic correction projection. No inference, fetch, model or training imports. */
import {latestExample, mergeReviewStores, reviewObject, validGeometry, type Detection, type ReviewGeometry, type ReviewSheet, type ReviewStore} from './aiReview';
import {validateHouseModel, wallLength, type HouseModel, type Vec2, type Wall, type Opening, type Room} from './houseModel';
import {pointSegmentDistance, pointInRing, ringIssues} from './polygon';
import type {ObjectBinding, DrawingFrame} from './aiCorrectionTypes';

const empty = ():ObjectBinding=>({walls:[],openings:[],rooms:[]});
export const sheetKey=(s:ReviewSheet)=>[s.sourceHash,s.documentId,s.modelVersion,s.pipelineVersion].join('|');
export const objectKey=(s:ReviewSheet,id:string)=>`${sheetKey(s)}|${id}`;
function hash(text:string) {let h=2166136261;for(const c of text)h=Math.imul(h^c.charCodeAt(0),16777619);return (h>>>0).toString(16);}
// Ownership links and scale-review wording do not change pixel-to-house coordinates.
const projectionVersion=(frame:DrawingFrame|undefined|null)=>`projection:1:${hash(JSON.stringify(frame?[frame.documentId,frame.floorId,frame.metresPerPixel,frame.originM]:null))}`;
const stableId=(s:ReviewSheet,id:string,kind:string,index=0)=>`corrected-${hash(objectKey(s,id))}-${kind}-${index}`;
const clone=<T,>(v:T):T=>structuredClone(v);
const r=(n:number)=>Math.round(n*1e6)/1e6;
const d=(a:Vec2,b:Vec2)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
export const bounds=(g:ReviewGeometry)=>{const xs=g.points.map(p=>p[0]),ys=g.points.map(p=>p[1]);return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)] as const;};
export function wallLine(g:ReviewGeometry):Vec2[] {
  if(g.type==='polyline')return clone(g.points);
  const p=vertices(g);if(p.length!==4)throw new Error('A wall needs a centreline or a rectangular band. Its polygon has not been straightened.');
  const lengths=p.map((a,i)=>d(a,p[(i+1)%4]));
  if(lengths.some(n=>n<=0)||p.some((a,i)=>{const b=p[(i+1)%4],c=p[(i+2)%4];return Math.abs((b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1]))>lengths[i]*lengths[(i+1)%4]*.001;}))throw new Error('Use a polyline for a bent wall. The corrected polygon is retained.');
  if(Math.max(...lengths)/Math.min(...lengths)<1.2)throw new Error('This shape has no clear wall direction. Draw a wall centreline.');
  const middle=(a:Vec2,b:Vec2):Vec2=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
  return lengths[0]>=lengths[1]?[middle(p[0],p[3]),middle(p[1],p[2])]:[middle(p[0],p[1]),middle(p[3],p[2])];
}
export function effectiveObjects(store:ReviewStore,sheet:ReviewSheet):Detection[] {
  const ids=[...new Set([...sheet.objects.map(o=>o.id),...store.examples.filter(e=>e.documentId===sheet.documentId&&e.sourceHash===sheet.sourceHash&&e.modelVersion===sheet.modelVersion&&e.pipelineVersion===sheet.pipelineVersion&&e.humanCreated).map(e=>e.objectId)])];
  return ids.flatMap(id=>{
    const o=sheet.objects.find(o=>o.id===id),e=latestExample(store,sheet,id);
    if(e?.correctionType==='false_positive'||(!o&&!e))return [];
    const label=e?.humanLabel??o?.label??store.examples.findLast(x=>!store.correction?.inactive.includes(x.exampleId)&&x.objectId===id&&x.documentId===sheet.documentId&&x.sourceHash===sheet.sourceHash&&x.modelVersion===sheet.modelVersion&&x.pipelineVersion===sheet.pipelineVersion&&x.humanLabel)?.humanLabel;
    return label?[{id,label,confidence:o?.confidence??null,geometry:e?.humanGeometry??o!.geometry,attributes:{...(e?.humanAttributes??o!.attributes),...(e?.correctionType==='uncertain'?{reviewUncertain:true}:{})}}]:[];
  });
}
export function initializeCorrections(store:ReviewStore,house?:HouseModel):ReviewStore {
  if(store.correction){
    if(!store.correction.baseline&&house){const fresh=initializeCorrections({...store,correction:undefined},house);store={...store,correction:{...fresh.correction!,...store.correction,baseline:clone(house),bindings:{...fresh.correction!.bindings,...store.correction.bindings}}};}
    // Normalize an unchanged legacy full-frame hash before the UI edits its bindings
    // or alignment. Unknown legacy mismatches still trigger conservative reprojection.
    const versions={...store.correction!.frameVersions};let updated=false;
    for(const sheet of store.sheets)if(sheet.reconstruction&&versions[sheetKey(sheet)]===hash(JSON.stringify(sheet.reconstruction))){versions[sheetKey(sheet)]=projectionVersion(sheet.reconstruction);updated=true;}
    return updated?{...store,correction:{...store.correction!,frameVersions:versions}}:store;
  }
  const bindings:Record<string,ObjectBinding>={};
  for(const s of store.sheets)if(s.reconstruction)for(const o of s.objects)bindings[objectKey(s,o.id)]=clone(s.reconstruction.bindings[o.id]??empty());
  return {...store,correction:{version:1,baseline:house?clone(house):null,bindings,activeSheets:store.sheets.map(sheetKey),initialFrames:Object.fromEntries(store.sheets.filter(s=>s.reconstruction).map(s=>[sheetKey(s),clone(s.reconstruction!)])),frameVersions:Object.fromEntries(store.sheets.filter(s=>s.reconstruction).map(s=>[sheetKey(s),projectionVersion(s.reconstruction)])),applied:{},undo:store.examples.map(e=>[e.exampleId]),redo:[],inactive:[],audit:[]}};
}
export function prepareCorrectionImport(incoming:ReviewStore,proposed:HouseModel|null,previous?:ReviewStore,previousHouse?:HouseModel|null){
  const merged=mergeReviewStores(incoming,previous),same=incoming.sheets.length>0&&incoming.sheets.every(s=>previous?.sheets.some(old=>sheetKey(old)===sheetKey(s)));
  if(same&&previous?.correction?.baseline&&previousHouse&&previousHouse.id===previous.correction.baseline.id&&previousHouse.source?.contentHash===previous.correction.baseline.source?.contentHash){return {store:merged,house:previousHouse,keptCorrections:true};}
  const store=initializeCorrections({...merged,correction:undefined},proposed??undefined);
  store.correction!.activeSheets=incoming.sheets.map(sheetKey);
  store.correction!.inactive=previous?.correction?.inactive??[];
  store.correction!.undo=previous?.correction?.undo??store.correction!.undo;
  store.correction!.redo=previous?.correction?.redo??[];
  store.correction!.audit=previous?.correction?.audit??[];
  return {store,house:proposed,keptCorrections:false};
}
/** Explicit recovery from a failed initial reconstruction. No walls or rooms are invented. */
export function beginCorrectionRecovery(store:ReviewStore,at=new Date().toISOString()){
  const active=store.sheets.filter(s=>!store.correction?.activeSheets||store.correction.activeSheets.includes(sheetKey(s)));
  if(active.length!==1||!active[0].reconstruction)throw new Error('Recovery needs one drawing with a confirmed scale/alignment. Register additional floors separately.');
  const s=active[0],frame=s.reconstruction!;
  if(frame.floorId!=='ground')throw new Error('Start recovery on the ground floor.');
  const seed:HouseModel={schemaVersion:1,id:`corrected-${s.sourceHash.slice(0,24)}`,name:`Corrected ${s.sourceDocument}`,units:'meters',defaults:{wallHeight:2.7,wallThickness:.2},walls:[],openings:[],rooms:[],roof:{type:'gable',pitchDeg:25,overhang:.6,ridgeAxis:'auto'},
    source:{kind:'normalized-plan',fileName:s.sourceDocument,contentHash:s.sourceHash,importedAt:at,metresPerUnit:frame.metresPerPixel,scaleBasis:'manual',assumptions:['User accepted display defaults: 2.7 m walls and 0.2 m fallback thickness; not inferred from the drawing.','Display-only gable roof, 25 degrees and 0.6 m overhang; roof geometry is unverified.','Outside walls must be marked explicitly; none are invented.']}};
  const next=initializeCorrections(store);
  const bindings={...next.correction!.bindings};
  for(const object of s.objects)bindings[objectKey(s,object.id)]=empty();
  return {house:seed,store:{...next,correction:{...next.correction!,baseline:seed,bindings,recovery:true,forceAll:true}}};
}
function supportObject(store:ReviewStore,s:ReviewSheet,o:Detection):string|undefined {
  if(typeof o.attributes.wallObjectId==='string'&&o.attributes.wallObjectId)return o.attributes.wallObjectId;
  if(store.correction?.supports?.[objectKey(s,o.id)])return store.correction.supports[objectKey(s,o.id)];
  const b=store.correction?.bindings[objectKey(s,o.id)];
  const frame=s.reconstruction;
  if(!b||!frame||!store.correction?.baseline)return;
  const floor=floorOf(store.correction.baseline,frame.floorId);
  const wallId=floor?.openings.find(x=>b.openings.includes(x.id))?.wallId;
  return wallId?Object.entries(frame.bindings).find(([,link])=>link.walls.includes(wallId))?.[0]:undefined;
}
export function correctObject(store:ReviewStore,house:HouseModel|undefined,sheet:ReviewSheet,id:string,action:Parameters<typeof reviewObject>[3],input:Parameters<typeof reviewObject>[4]):ReviewStore {
  let next=initializeCorrections(store,house);
  const before=effectiveObjects(next,sheet),wall=before.find(o=>o.id===id);
  const count=next.examples.length;
  next=reviewObject(next,sheet,id,action,input);
  // Explicit wall edits carry their known attached opening geometry as one undo group.
  if(wall?.label==='wall'&&action==='correct'&&(!input.label||input.label==='wall')&&input.geometry&&JSON.stringify(wall.geometry)!==JSON.stringify(input.geometry)){
    const safeLine=(g:ReviewGeometry):Vec2[]=>{try{return wallLine(g);}catch{return [];}};
    const old=safeLine(wall.geometry),fresh=safeLine(input.geometry),a=old[0]??[0,0],b=old.at(-1)??a,A=fresh[0]??[0,0],B=fresh.at(-1)??A;
    const L=d(a,b),N=d(A,B);
    if(L>0&&N>0)for(const o of before.filter(o=>['door','window'].includes(o.label)&&supportObject(next,sheet,o)===id)){
      const points=o.geometry.points.map(([x,y]):Vec2=>{const along=((x-a[0])*(b[0]-a[0])+(y-a[1])*(b[1]-a[1]))/(L*L),normal=((y-a[1])*(b[0]-a[0])-(x-a[0])*(b[1]-a[1]))/L;return [r(A[0]+along*(B[0]-A[0])-normal*(B[1]-A[1])/N),r(A[1]+along*(B[1]-A[1])+normal*(B[0]-A[0])/N)];});
      const geometry:ReviewGeometry={type:o.geometry.type==='box'?'polygon':o.geometry.type,points:o.geometry.type==='box'?[]:points};
      // A rotated box is represented by all four corners, never a misleading AABB.
      if(o.geometry.type==='box'){
        const [x,y,X,Y]=bounds(o.geometry);
        const full:ReviewGeometry={type:'polygon',points:[[x,y],[X,y],[X,Y],[x,Y]]};
        const transform=(p:Vec2):Vec2=>{const t=((p[0]-a[0])*(b[0]-a[0])+(p[1]-a[1])*(b[1]-a[1]))/(L*L),n=((p[1]-a[1])*(b[0]-a[0])-(p[0]-a[0])*(b[1]-a[1]))/L;return [r(A[0]+t*(B[0]-A[0])-n*(B[1]-A[1])/N),r(A[1]+t*(B[1]-A[1])+n*(B[0]-A[0])/N)];};
        geometry.points=full.points.map(transform);
      }
      if(!validGeometry(geometry,sheet))throw new Error(`Moving this wall would move ${o.id} outside the drawing. Nothing was changed.`);
      next=reviewObject(next,sheet,o.id,'correct',{...input,label:o.label as 'door'|'window',geometry,attributes:{...o.attributes,wallObjectId:id},requestId:`${input.requestId}-attached-${o.id}`});
    }
  }
  const group=next.examples.slice(count).map(e=>e.exampleId);
  if(!group.length)return next;
  const state=clone(next.correction!);delete state.approval;
  state.undo.push(group);state.redo=[];
  state.audit.push({action:'edit',at:input.timestamp??new Date().toISOString(),reviewer:input.reviewer,examples:group});
  return {...next,correction:state};
}
export function correctionHistory(store:ReviewStore,action:'undo'|'redo',at=new Date().toISOString()):ReviewStore {
  if(!store.correction)return store;
  const c=clone(store.correction),group=(action==='undo'?c.undo:c.redo).pop();if(!group)return store;
  if(action==='undo'){c.inactive.push(...group);c.redo.push(group);}else{c.inactive=c.inactive.filter(id=>!group.includes(id));c.undo.push(group);}
  delete c.approval;c.audit.push({action,at,reviewer:'Local reviewer',examples:group});
  return {...store,correction:c};
}
export function moveGeometry(g:ReviewGeometry,dx:number,dy:number):ReviewGeometry {return {...g,points:g.points.map(([x,y])=>[r(x+dx),r(y+dy)])};}
export function resizeGeometry(g:ReviewGeometry,x:number,y:number,width:number,height:number):ReviewGeometry {
  const [a,b,A,B]=bounds(g);if(!(width>0&&height>0)||A===a||B===b)throw new Error('Resize requires a nonzero width and height. Move line endpoints instead.');
  return {...g,points:g.points.map(([px,py])=>[r(x+(px-a)*width/(A-a)),r(y+(py-b)*height/(B-b))])};
}
export function snapWallEnds(store:ReviewStore,sheet:ReviewSheet,id:string,tolerance=12):ReviewGeometry {
  const all=effectiveObjects(store,sheet),o=all.find(o=>o.id===id);if(!o||o.label!=='wall')throw new Error('Select a wall.');
  const points=wallLine(o.geometry),other=all.filter(o=>o.label==='wall'&&o.id!==id).flatMap(o=>{const p=wallLine(o.geometry);return p.slice(1).map((b,i)=>[p[i],b] as [Vec2,Vec2]);});
  for(const index of [0,points.length-1]){
    const p=points[index];let best:Vec2|undefined,dist=tolerance;
    for(const [a,b] of other){const L=d(a,b)**2,t=L?Math.max(0,Math.min(1,((p[0]-a[0])*(b[0]-a[0])+(p[1]-a[1])*(b[1]-a[1]))/L)):0,q:Vec2=[a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1])];if(d(p,q)<=dist){dist=d(p,q);best=q;}}
    if(best)points[index]=best.map(r) as Vec2;
  }
  return {type:'polyline',points};
}
const floorOf=(h:HouseModel,id:string)=>id==='ground'?h:h.upperFloors?.find(f=>f.id===id);
const vertices=(g:ReviewGeometry):Vec2[]=>g.type==='box'?[[g.points[0][0],g.points[0][1]],[g.points[1][0],g.points[0][1]],[g.points[1][0],g.points[1][1]],[g.points[0][0],g.points[1][1]]]:clone(g.points);
const world=(p:Vec2,f:DrawingFrame):Vec2=>[r(p[0]*f.metresPerPixel-f.originM[0]),r(p[1]*f.metresPerPixel-f.originM[1])];
export interface GeometryIssue {severity:'error'|'warning'; objectId:string; message:string}
export interface CorrectionPreview {house:HouseModel|null; store:ReviewStore; issues:GeometryIssue[]; changed:number}

export function previewCorrections(store:ReviewStore,current:HouseModel):CorrectionPreview {
  store=initializeCorrections(store,current);
  const state=clone(store.correction!),house=clone(current),issues:GeometryIssue[]=[];
  const baseline=state.baseline!;
  let changed=0;
  const error=(id:string,message:string)=>issues.push({severity:'error',objectId:id,message});
  if(baseline.id!==current.id||baseline.source?.contentHash!==current.source?.contentHash){error('house','This saved recognition draft belongs to a different imported house. Apply that draft before updating its geometry.');return {house:null,store,issues,changed:0};}
  const todo:{s:ReviewSheet;id:string;key:string;o?:Detection;link:ObjectBinding;event:string;frameChanged:boolean;frameAdjusted:boolean;sameGeometry:boolean;oldLabel?:string;oldSupport?:unknown}[]=[];
  for(const s of store.sheets){
    if(state.activeSheets&&!state.activeSheets.includes(sheetKey(s)))continue;
    const frameChanged=!!s.reconstruction&&state.frameVersions?.[sheetKey(s)]!==projectionVersion(s.reconstruction);
    const objects=effectiveObjects(store,s),ids=[...new Set([...s.objects.map(o=>o.id),...store.examples.filter(e=>e.documentId===s.documentId&&e.sourceHash===s.sourceHash).map(e=>e.objectId)])];
    for(const id of ids){
      const e=latestExample(store,s,id),key=objectKey(s,id),event=e?.exampleId??'original';
      const full=!!state.forceAll&&objects.some(o=>o.id===id&&['wall','door','window','room'].includes(o.label));
      if((state.applied[key]??'original')===event&&!full&&!(frameChanged&&state.bindings[key]&&Object.values(state.bindings[key]).some(ids=>ids.length)))continue;
      changed++;
      const previousId=state.applied[key],previous=previousId?store.examples.find(x=>x.exampleId===previousId):undefined;
      const original=s.objects.find(o=>o.id===id),oldObject=previous?.correctionType==='false_positive'?undefined:previous?{label:previous.humanLabel??original?.label,geometry:previous.humanGeometry,attributes:previous.humanAttributes}:original;
      const fresh=objects.find(o=>o.id===id);
      const signature=(o:typeof oldObject)=>o?JSON.stringify([o.label,o.geometry,...['thicknessM','exterior','wallObjectId','name'].map(k=>o.attributes[k])]):'deleted';
      if(!full&&!frameChanged&&signature(oldObject)===signature(fresh)){state.applied[key]=event;continue;}
      if(!s.reconstruction){error(id,'Set the drawing scale and alignment before updating 3D.');continue;}
      if(!floorOf(house,s.reconstruction.floorId)){error(id,'The drawing is not linked to an existing floor.');continue;}
      if(!state.bindings[key]&&s.objects.some(o=>o.id===id)){error(id,'Link this original detection to its 3D object, or explicitly mark it as not generated.');continue;}
      const initialFrame=state.initialFrames?.[sheetKey(s)];
      const bindingAdjusted=JSON.stringify(s.reconstruction.bindings[id]??empty())!==JSON.stringify(initialFrame?.bindings[id]??empty());
      todo.push({s,id,key,o:fresh,link:state.bindings[key]??empty(),event,frameChanged,frameAdjusted:!!state.recovery||projectionVersion(s.reconstruction)!==projectionVersion(initialFrame)||bindingAdjusted,sameGeometry:!frameChanged&&JSON.stringify(oldObject?.geometry)===JSON.stringify(fresh?.geometry),oldLabel:oldObject?.label??undefined,oldSupport:oldObject?.attributes.wallObjectId});
    }
  }
  // Only touched entities are replaced; untouched manual geometry and all other floors survive.
  for(const t of todo){const f=floorOf(house,t.s.reconstruction!.floorId)!;
    state.snapshots??={};state.snapshots[t.key]??=clone({walls:f.walls.filter(w=>t.link.walls.includes(w.id)),openings:f.openings.filter(o=>t.link.openings.includes(o.id)),rooms:f.rooms.filter(r=>t.link.rooms.includes(r.id))});
    f.walls=f.walls.filter(w=>!t.link.walls.includes(w.id));f.openings=f.openings.filter(o=>!t.link.openings.includes(o.id));f.rooms=f.rooms.filter(r=>!t.link.rooms.includes(r.id));}
  const links=new Map<string,ObjectBinding>();
  const prior=<T extends {id:string}>(items:T[],ids:string[],i:number):T|undefined=>items.find(x=>x.id===ids[i]);
  for(const t of todo){
    const frame=t.s.reconstruction!,f=floorOf(house,frame.floorId)!,old=floorOf(current,frame.floorId)!,original=floorOf(baseline,frame.floorId)!;
    const link=empty();links.set(t.key,link);
    // Undo to original is exact, rather than another lossy geometry extraction.
    if(t.event==='original'&&!t.frameAdjusted){
      for(const kind of ['walls','openings','rooms'] as const)for(const id of (frame.bindings[t.id]??empty())[kind]){
        const base=original[kind].find(x=>x.id===id);if(base){
          const restored=clone(base),live=old[kind].find(x=>x.id===id),saved=state.snapshots?.[t.key]?.[kind].find(x=>x.id===id)??base,before=store.examples.find(e=>e.exampleId===state.applied[t.key]),source=t.s.objects.find(o=>o.id===t.id);
          const copyProperty=(key:string,from:Wall|Opening|Room)=>{const out=restored as unknown as Record<string,unknown>,value=(from as unknown as Record<string,unknown>)[key];if(value===undefined)delete out[key];else out[key]=value;};
          if(kind==='walls'){
            copyProperty('height',live??saved);
            const untouched=before?.humanGeometry.type==='polyline'&&source?.geometry.type==='polyline'&&before.humanAttributes.thicknessM===source.attributes.thicknessM;
            const changed=live&&Math.abs(((live as Wall).thickness??house.defaults.wallThickness)-((saved as Wall).thickness??house.defaults.wallThickness))>1e-9;
            copyProperty('thickness',untouched&&changed?live!:saved);
            copyProperty('exterior',live&&before?.humanAttributes.exterior===source?.attributes.exterior?live:saved);
          }
          if(kind==='openings')for(const key of ['height','sillHeight','swing']){
            const compatible=live&&(live as Opening).type===(base as Opening).type,defaultValue=key==='sillHeight'&&(base as Opening).type==='window'?.9:0;
            const value=(entity:Wall|Opening|Room)=>(entity as unknown as Record<string,unknown>)[key]??defaultValue;
            copyProperty(key,compatible&&value(live!)!==value(saved)?live!:saved);
          }
          if(kind==='rooms')copyProperty('name',live&&before?.humanAttributes.name===source?.attributes.name?live:saved);
          (f[kind] as (Wall|Opening|Room)[]).push(restored);link[kind].push(id);
        }
      }
      continue;
    }
    const o=t.o;if(!o)continue;
    if(!validGeometry(o.geometry,t.s)){error(o.id,'The corrected shape is invalid or outside the drawing.');continue;}
    if(!['wall','door','window','room'].includes(o.label)){error(o.id,`${o.label} corrections are retained, but this editor cannot reconstruct that class yet.`);continue;}
    if(o.label==='wall'){
      let line:Vec2[];try{line=wallLine(o.geometry);}catch(e){error(o.id,e instanceof Error?e.message:String(e));continue;}
      const points=line.map(p=>world(p,frame));
      const band=o.geometry.type==='polyline'?undefined:Math.min(...vertices(o.geometry).map((p,i,all)=>d(p,all[(i+1)%all.length])))*frame.metresPerPixel;
      for(let i=1;i<points.length;i++){
        const canonical=frame.bindings[t.id]??empty();
        const oldWall=prior(old.walls,t.link.walls,i-1)??prior(old.walls,canonical.walls,i-1)??prior(old.walls,t.link.walls,0),base=prior(original.walls,canonical.walls,i-1)??prior(original.walls,canonical.walls,0);
        const thickness=Number(o.attributes.thicknessM??band??oldWall?.thickness??base?.thickness??house.defaults.wallThickness);
        const keep=t.sameGeometry&&t.oldLabel==='wall'&&oldWall;
        const w:Wall={...oldWall,id:t.link.walls[i-1]??canonical.walls[i-1]??stableId(t.s,o.id,'wall',i-1),start:keep?oldWall.start:points[i-1],end:keep?oldWall.end:points[i],thickness,exterior:typeof o.attributes.exterior==='boolean'?o.attributes.exterior:oldWall?.exterior??base?.exterior??false};
        if(wallLength(w)<.05||!(thickness>0&&thickness<=1))error(o.id,'Wall length or thickness is implausible.');
        f.walls.push(w);link.walls.push(w.id);
      }
    }else if(o.label==='room'){
      const canonical=frame.bindings[t.id]??empty(),oldRoom=prior(old.rooms,t.link.rooms,0)??prior(old.rooms,canonical.rooms,0),base=prior(original.rooms,canonical.rooms,0);
      const nameChanged=o.attributes.name!==t.s.objects.find(x=>x.id===o.id)?.attributes.name;
      const room:Room={...oldRoom,id:t.link.rooms[0]??canonical.rooms[0]??stableId(t.s,o.id,'room'),name:String((nameChanged?o.attributes.name:undefined)??oldRoom?.name??base?.name??o.attributes.name??'Room'),polygon:t.sameGeometry&&t.oldLabel==='room'&&oldRoom?oldRoom.polygon:vertices(o.geometry).map(p=>world(p,frame))};
      for(const message of ringIssues(room.polygon,'Room'))error(o.id,message);
      f.rooms.push(room);link.rooms.push(room.id);
    }
  }
  // Openings are projected only after all wall changes are known.
  for(const t of todo){
    const o=t.o,frame=t.s.reconstruction!;if(!o||!['door','window'].includes(o.label)||(t.event==='original'&&!t.frameAdjusted))continue;
    const f=floorOf(house,frame.floorId)!,old=floorOf(current,frame.floorId)!,points=vertices(o.geometry).map(p=>world(p,frame));
    const originalOpening=prior(old.openings,t.link.openings,0);
    const supportingWallChanged=originalOpening&&todo.some(x=>x.link.walls.includes(originalOpening.wallId));
    if(originalOpening&&t.sameGeometry&&['door','window'].includes(t.oldLabel??'')&&t.oldSupport===o.attributes.wallObjectId&&!supportingWallChanged){
      const sameType=originalOpening.type===o.label;
      const opening:Opening={...originalOpening,type:o.label as 'door'|'window',height:sameType?originalOpening.height:o.label==='door'?2.1:1.2,sillHeight:o.label==='door'?0:sameType?originalOpening.sillHeight??.9:.9};
      f.openings.push(opening);links.get(t.key)!.openings.push(opening.id);continue;
    }
    const centre:Vec2=[points.reduce((sum,p)=>sum+p[0],0)/points.length,points.reduce((sum,p)=>sum+p[1],0)/points.length];
    const support=supportObject(store,t.s,o),supportLink=support?(links.get(objectKey(t.s,support))??state.bindings[objectKey(t.s,support)]):undefined;
    const allowed=supportLink?f.walls.filter(w=>supportLink.walls.includes(w.id)):f.walls;
    const candidates=allowed.map(w=>({w,d:pointSegmentDistance(centre,w.start,w.end)})).sort((a,b)=>a.d-b.d||a.w.id.localeCompare(b.w.id));
    if(!candidates.length||candidates[0].d>(candidates[0].w.thickness??house.defaults.wallThickness)/2+.15){error(o.id,'Place this opening on a supporting wall.');continue;}
    if(!support&&candidates[1]&&Math.abs(candidates[1].d-candidates[0].d)<.01){error(o.id,'Two walls are equally close. Choose the supporting wall.');continue;}
    const w=candidates[0].w,L=wallLength(w),u:Vec2=[(w.end[0]-w.start[0])/L,(w.end[1]-w.start[1])/L],along=points.map(p=>(p[0]-w.start[0])*u[0]+(p[1]-w.start[1])*u[1]);
    const canonical=frame.bindings[t.id]??empty();
    const low=Math.min(...along),high=Math.max(...along),oldOpening=prior(old.openings,t.link.openings,0)??prior(old.openings,canonical.openings,0)??prior(floorOf(baseline,frame.floorId)!.openings,canonical.openings,0);
    const op:Opening={...oldOpening,id:t.link.openings[0]??canonical.openings[0]??stableId(t.s,o.id,'opening'),wallId:w.id,type:o.label as 'door'|'window',offset:r((low+high)/2),width:r(high-low),height:oldOpening?.type===o.label?oldOpening.height:o.label==='door'?2.1:1.2,sillHeight:o.label==='door'?0:oldOpening?.type==='window'?oldOpening.sillHeight??.9:.9};
    if(low<-.000001||high>L+.000001||op.width<.1)error(o.id,'Opening width must fit within its supporting wall.');
    f.openings.push(op);links.get(t.key)!.openings.push(op.id);
    const owner=effectiveObjects(store,t.s).find(x=>x.label==='wall'&&(links.get(objectKey(t.s,x.id))??state.bindings[objectKey(t.s,x.id)])?.walls.includes(w.id));
    if(owner){state.supports??={};state.supports[t.key]=owner.id;}
  }
  for(const t of todo){state.bindings[t.key]=links.get(t.key)??empty();state.applied[t.key]=t.event;}
  // A deleted object's links must survive so undo can restore its original stable ids.
  for(const t of todo)if(!t.o)state.bindings[t.key]=t.link;
  state.frameVersions=Object.fromEntries(store.sheets.filter(s=>s.reconstruction).map(s=>[sheetKey(s),projectionVersion(s.reconstruction)]));
  for(const floor of [house,...house.upperFloors??[]]){
    const baseFloor=floor===house?baseline:floorOf(baseline,floor.id);
    for(const kind of ['walls','openings','rooms'] as const){
      const rank=new Map((baseFloor?.[kind]??[]).map((o,i)=>[o.id,i]));
      (floor[kind] as {id:string}[]).sort((a,b)=>(rank.get(a.id)??Number.MAX_SAFE_INTEGER)-(rank.get(b.id)??Number.MAX_SAFE_INTEGER)||a.id.localeCompare(b.id));
    }
    for(let i=0;i<floor.walls.length;i++)for(let j=i+1;j<floor.walls.length;j++){
      const a=floor.walls[i],b=floor.walls[j];
      const L=wallLength(a),v:Vec2=[(a.end[0]-a.start[0])/L,(a.end[1]-a.start[1])/L];
      const cross=(p:Vec2)=>(p[0]-a.start[0])*v[1]-(p[1]-a.start[1])*v[0],along=(p:Vec2)=>(p[0]-a.start[0])*v[0]+(p[1]-a.start[1])*v[1];
      if(Math.max(Math.abs(cross(b.start)),Math.abs(cross(b.end)))<.005&&Math.min(L,Math.max(along(b.start),along(b.end)))-Math.max(0,Math.min(along(b.start),along(b.end)))>.01)error(a.id,`Wall overlaps or duplicates ${b.id}.`);
    }
    for(const w of floor.walls)for(const p of [w.start,w.end])if(!floor.walls.some(other=>other.id!==w.id&&pointSegmentDistance(p,other.start,other.end)<.025))issues.push({severity:'warning',objectId:w.id,message:'Wall endpoint is disconnected. Check whether this is an intended opening.'});
    for(const room of floor.rooms){for(const message of ringIssues(room.polygon,'Room'))error(room.id,message);
      if(room.polygon.some(p=>!floor.walls.some(w=>pointSegmentDistance(p,w.start,w.end)<.35)))issues.push({severity:'warning',objectId:room.id,message:'Room boundary is not close to a wall. Check the outline.'});}
    for(let i=0;i<floor.rooms.length;i++)for(let j=i+1;j<floor.rooms.length;j++){
      const a=floor.rooms[i],b=floor.rooms[j];if(a.polygon.some(p=>pointInRing(p,b.polygon)&&b.polygon.every((q,k)=>pointSegmentDistance(p,q,b.polygon[(k+1)%b.polygon.length])>.01)))issues.push({severity:'warning',objectId:a.id,message:`Room overlaps ${b.id}. Check the shared boundaries.`});
    }
  }
  for(const message of validateHouseModel(house))error('house',message);
  for(const s of store.sheets)if(s.reconstruction&&s.reconstruction.scaleStatus!=='confirmed')issues.push({severity:'warning',objectId:s.documentId,message:`Scale: ${s.reconstruction.scaleBasis}. Confirm dimensions against the drawing.`});
  const failed=issues.some(i=>i.severity==='error');
  if(!failed)state.forceAll=false;
  return {house:failed?null:house,store:failed?store:{...store,correction:state},issues,changed};
}
export function appliedCorrections(preview:CorrectionPreview,reviewer='Local reviewer',at=new Date().toISOString()):ReviewStore {
  if(!preview.house)throw new Error('Fix the highlighted geometry before applying.');
  const state=clone(preview.store.correction!);state.audit.push({action:'apply',at,reviewer,examples:Object.values(state.applied)});
  return {...preview.store,correction:state};
}
export function correctionRevision(store:ReviewStore):string {return hash(JSON.stringify({active:store.examples.filter(e=>!store.correction?.inactive.includes(e.exampleId)).map(e=>e.exampleId),frames:store.sheets.map(s=>s.reconstruction),rights:store.sheets.map(s=>s.rights)}));}
export function approveCorrections(store:ReviewStore,reviewer:string,at=new Date().toISOString()):ReviewStore {
  if(!reviewer.trim()||!store.correction)throw new Error('Enter a reviewer name.');
  const state=clone(store.correction);state.approval={status:'reviewed',reviewer:reviewer.trim(),at,revision:correctionRevision(store)};
  state.audit.push({action:'review',at,reviewer,examples:[]});return {...store,correction:state};
}
export function exportCorrections(store:ReviewStore):string {
  return JSON.stringify({schema:'ghx.reviewed-corrections/1',purpose:'dataset-preparation-candidate',trainingUse:false,
    reviewStatus:store.correction?.approval?.revision===correctionRevision(store)?'reviewed':'pending',
    sources:store.sheets.map(s=>({documentId:s.documentId,sourceDocument:s.sourceDocument,sourceHash:s.sourceHash,modelVersion:s.modelVersion,pipelineVersion:s.pipelineVersion,rights:s.rights??{source:'unknown',license:'unverified',permission:'not recorded'},imageRef:[s.sourceHash,s.modelVersion,s.pipelineVersion,`${s.width}x${s.height}`].join(':'),frame:s.reconstruction,originalPredictions:s.objects,correctedGeometry:effectiveObjects(store,s)})),
    history:store.examples,correction:store.correction},null,2);
}
