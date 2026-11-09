"use client";
import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import dynamic from 'next/dynamic';
import {REVIEW_CLASSES,SUBTYPES,activeLearningQueue,exportExamples,latestExample,persistentReview,reviewQueue,type ReviewClass,type ReviewGeometry,type ReviewStore,type Detection} from '@/lib/aiReview';
import {appliedCorrections,approveCorrections,beginCorrectionRecovery,bounds,correctObject,correctionHistory,effectiveObjects,exportCorrections,initializeCorrections,moveGeometry,objectKey,previewCorrections,resizeGeometry,snapWallEnds,type CorrectionPreview} from '@/lib/aiCorrections';
import {lookupSymbol,type SymbolLibrary} from '@/lib/symbolLibrary';
import {reviewAssetId,reviewImage} from '@/lib/reviewAssets';
import type {HouseModel,Vec2} from '@/lib/houseModel';
import type {MaterialSelection} from '@/lib/materials';
import {RecognitionDiagnostics} from './RecognitionDiagnostics';
import styles from './AiDetectionReview.module.css';

const Preview=dynamic(()=>import('./AiCorrectionPreview').then(m=>m.AiCorrectionPreview),{ssr:false,loading:()=> <p>Opening 3D preview…</p>});
const colors:Record<string,string>={wall:'#cd4242',door:'#168841',window:'#2267d9',room:'#aa8400'};
function download(text:string,name:string,type='application/json'){const url=URL.createObjectURL(new Blob([text],{type})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
type Drag={kind:'move'|'vertex'|'box';start:Vec2;geometry:ReviewGeometry;index?:number;id?:string};
const previewInputs=(store:ReviewStore,house?:HouseModel,contextKey?:string)=>JSON.stringify({contextKey,house,store:persistentReview(store)});
type BoundPreview={value:CorrectionPreview;inputs:string};

export function AiDetectionReview({store,onChange,library,house,onApplyCorrection,materials,contextKey}:{store:ReviewStore;onChange:(s:ReviewStore)=>void;library?:SymbolLibrary;house?:HouseModel;onApplyCorrection?:(h:HouseModel,s:ReviewStore)=>string|null;materials?:MaterialSelection;contextKey?:string}){
  const [floor,setFloor]=useState(0),[selected,setSelected]=useState<string|null>(null),[label,setLabel]=useState<ReviewClass>('wall');
  const [geometry,setGeometry]=useState(''),[attributes,setAttributes]=useState('{}'),[subtype,setSubtype]=useState(''),[symbolKey,setSymbolKey]=useState('');
  const [reviewer,setReviewer]=useState('Local reviewer'),[adding,setAdding]=useState(false),[tool,setTool]=useState<'select'|'box'|'polygon'|'polyline'>('select');
  const [vertices,setVertices]=useState<Vec2[]>([]),[confidence,setConfidence]=useState(false),[coverage,setCoverage]=useState(false),[zoom,setZoom]=useState(1);
  const [error,setError]=useState(''),[boundPreview,setBoundPreview]=useState<BoundPreview|null>(null),[asset,setAsset]=useState<{key:string;image:string|null;error:string}|null>(null);
  const [scale,setScale]=useState(''),[originX,setOriginX]=useState('0'),[originY,setOriginY]=useState('0'),[targetFloor,setTargetFloor]=useState('ground'),[bindingId,setBindingId]=useState('');
  const [source,setSource]=useState(store.sheets[0]?.rights?.source??''),[license,setLicense]=useState(store.sheets[0]?.rights?.license??''),[permission,setPermission]=useState(store.sheets[0]?.rights?.permission??'');
  const [recoveryDefaults,setRecoveryDefaults]=useState(false);
  const svg=useRef<SVGSVGElement>(null),drag=useRef<Drag|null>(null);
  const inputs=previewInputs(store,house,contextKey),latestInputs=useRef(inputs);
  useLayoutEffect(()=>{latestInputs.current=inputs;},[inputs]);
  const preview=boundPreview?.inputs===inputs?boundPreview.value:null;
  const setPreview=(value:CorrectionPreview|null,sourceStore=store)=>setBoundPreview(value?{value,inputs:previewInputs(sourceStore,house,contextKey)}:null);
  const sheet=store.sheets[floor];
  useEffect(()=>{if(!sheet)return;let active=true;
    Promise.all([reviewImage(sheet),sheet.originalImage?reviewImage(sheet,true):Promise.resolve(null)]).then(([image])=>{if(active)setAsset({key:reviewAssetId(sheet),image,error:''});}).catch(()=>{if(active)setAsset({key:reviewAssetId(sheet),image:sheet.image??null,error:'Drawing storage is unavailable. Keep the original file and export your correction history.'});});
    return ()=>{active=false;};
  },[sheet]);
  if(!sheet)return <p>No object detections were returned by this pipeline.</p>;
  const objects=effectiveObjects(store,sheet),original=sheet.objects.find(o=>o.id===selected),human=selected?latestExample(store,sheet,selected):undefined;
  const current=objects.find(o=>o.id===selected),queue=reviewQueue(store,sheet),image=sheet.image??(asset?.key===reviewAssetId(sheet)?asset.image:null);
  const allIds=[...new Set([...objects.map(o=>o.id),...sheet.objects.map(o=>o.id)])];
  const select=(id:string,s=store)=>{const o=effectiveObjects(s,sheet).find(o=>o.id===id)??sheet.objects.find(o=>o.id===id),e=latestExample(s,sheet,id);if(!o)return;
    setSelected(id);setAdding(false);setTool('select');setVertices([]);setLabel((e?.humanLabel??o.label) as ReviewClass);setSubtype(String(e?.humanAttributes.subtype??o.attributes.subtype??''));setAttributes(JSON.stringify(e?.humanAttributes??o.attributes,null,2));setGeometry(JSON.stringify(e?.humanGeometry??o.geometry));setSymbolKey(e?.symbolId?`${e.symbolId}@${e.symbolVersion}`:'');setError('');setBindingId('');};
  const emit=(next:ReviewStore)=>{onChange(next);setPreview(null);setError('');};
  const save=(action:'accept'|'correct'|'delete'|'uncertain'|'add',g?:ReviewGeometry)=>{try{
    const attrs=JSON.parse(attributes);if(!attrs||Array.isArray(attrs)||typeof attrs!=='object')throw new Error('Details must be an object.');
    const symbol=library?.symbols.find(s=>`${s.symbolId}@${s.version}`===symbolKey),id=action==='add'?`human-${crypto.randomUUID()}`:selected!;
    const input={label,attributes:{...attrs,subtype},geometry:g??JSON.parse(geometry),reviewer,requestId:crypto.randomUUID(),symbol:symbol?{symbolId:symbol.symbolId,version:symbol.version}:null};
    // Standalone feedback remains available, but linked editing uses the same evidence writer.
    const next=correctObject(store,house??store.correction?.baseline??undefined,sheet,id,action,input);
    emit(next);select(id,next);return true;
  }catch(e){setError(e instanceof Error?e.message:'Invalid correction');return false;}};
  const point=(e:React.PointerEvent):Vec2=>{const p=svg.current!.createSVGPoint();p.x=e.clientX;p.y=e.clientY;const q=p.matrixTransform(svg.current!.getScreenCTM()!.inverse());return [Math.max(0,Math.min(sheet.width,Math.round(q.x*10)/10)),Math.max(0,Math.min(sheet.height,Math.round(q.y*10)/10))];};
  const dragShape=(p:Vec2):ReviewGeometry=>{const a=drag.current!;if(a.kind==='move')return moveGeometry(a.geometry,p[0]-a.start[0],p[1]-a.start[1]);if(a.kind==='vertex'){const g=structuredClone(a.geometry);g.points[a.index!]=p;return g;}return {type:'box',points:[[Math.min(a.start[0],p[0]),Math.min(a.start[1],p[1])],[Math.max(a.start[0],p[0]),Math.max(a.start[1],p[1])]]};};
  let draft:ReviewGeometry|null=null;try{const g=JSON.parse(geometry);if(['box','polygon','polyline','points'].includes(g?.type)&&Array.isArray(g.points)&&g.points.length>0&&(g.type!=='box'||g.points.length===2)&&g.points.every((p:unknown)=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))draft=g;}catch{/* Unfinished or invalid advanced input stays local and cannot crash the canvas. */}
  const displayed=objects.map(o=>o.id===selected&&draft?{...o,geometry:draft}:o).sort((a,b)=>{const A=bounds(a.geometry),B=bounds(b.geometry);return (B[2]-B[0])*(B[3]-B[1])-(A[2]-A[0])*(A[3]-A[1]);});
  const startMove=(e:React.PointerEvent,o:Detection)=>{if(adding||tool!=='select')return;e.stopPropagation();select(o.id);drag.current={kind:'move',start:point(e),geometry:o.geometry,id:o.id};svg.current!.setPointerCapture(e.pointerId);};
  const viewWidth=sheet.width/zoom,viewHeight=sheet.height/zoom,centre=current?bounds(current.geometry):[0,0,sheet.width,sheet.height],vx=Math.max(0,Math.min(sheet.width-viewWidth,(centre[0]+centre[2]-viewWidth)/2)),vy=Math.max(0,Math.min(sheet.height-viewHeight,(centre[1]+centre[3]-viewHeight)/2));
  const history=(action:'undo'|'redo')=>{const next=correctionHistory(store,action);emit(next);if(selected)select(selected,next);};
  const updateAttrs=(patch:Record<string,unknown>)=>{try{setAttributes(JSON.stringify({...JSON.parse(attributes),...patch}));}catch{setError('Fix the advanced details first.');}};
  const check=()=>{try{const current=house??(store.correction?.recovery?store.correction.baseline:undefined);if(!current)throw new Error('Confirm scale and use Build from corrected geometry first.');const next=previewCorrections(store,current);setPreview(next);setError('');}catch(e){setError(String(e));}};
  const recover=()=>{try{if(!recoveryDefaults)throw new Error('Confirm the display defaults first.');const next=beginCorrectionRecovery(store);emit(next.store);setPreview(previewCorrections(next.store,next.house),next.store);}catch(e){setError(String(e));}};
  const apply=()=>{if(!boundPreview?.value.house||!onApplyCorrection)return;if(boundPreview.inputs!==inputs||boundPreview.inputs!==latestInputs.current){setPreview(null);setError('The house or corrections changed. Preview the current geometry before applying.');return;}const next=appliedCorrections(boundPreview.value,reviewer),message=onApplyCorrection(boundPreview.value.house,next);if(message)setError(message);else{setPreview(null);setError('');}};
  const exportReviewed=async()=>{try{
    const body=JSON.parse(exportCorrections(store));body.assets={};
    for(const s of store.sheets){const [prepared,raw]=await Promise.all([reviewImage(s),reviewImage(s,true)]);body.assets[reviewAssetId(s)]={prepared,original:raw,originalUnavailable:!raw};}
    download(JSON.stringify(body,null,2),'reviewed-corrections-v1.json');
  }catch(e){setError(`Export failed: ${String(e)}`);}};
  const saveAlignment=()=>{try{const m=Number(scale),x=Number(originX),y=Number(originY);if(!(m>0)||![m,x,y].every(Number.isFinite)||!scale.trim())throw new Error('Enter metres per pixel and a finite drawing origin.');
    const next=initializeCorrections(store,house),sheets=next.sheets.map((s,i)=>i!==floor?s:{...s,reconstruction:{documentId:s.documentId,floorId:targetFloor,metresPerPixel:m,originM:[x,y] as Vec2,scaleStatus:'confirmed',scaleBasis:'user-confirmed manual alignment',bindings:s.reconstruction?.bindings??{}}});
    const state=structuredClone(next.correction!);delete state.approval;state.audit.push({action:'alignment',at:new Date().toISOString(),reviewer,examples:[]});emit({...next,sheets,correction:state});
  }catch(e){setError(String(e));}};
  const bind=()=>{if(!house||!selected||!bindingId)return;const next=initializeCorrections(store,house),s=next.sheets[floor];if(!s.reconstruction){setError('Set scale and alignment first.');return;}
    const link={walls:[] as string[],openings:[] as string[],rooms:[] as string[]};if(bindingId!=='new'){const [kind,id]=bindingId.split('|');link[kind as keyof typeof link].push(id);}
    const state=structuredClone(next.correction!);state.bindings[objectKey(s,selected)]=link;delete state.approval;
    emit({...next,correction:state,sheets:next.sheets.map((x,i)=>i===floor?{...x,reconstruction:{...s.reconstruction!,bindings:{...s.reconstruction!.bindings,[selected]:link}}}:x)});
  };
  const target=house&&(targetFloor==='ground'?house:house.upperFloors?.find(f=>f.id===targetFloor));
  return <section className={styles.review} aria-label="AI detection review" data-testid="ai-detection-review">
    <h3>Correct the floor plan</h3><p>Select and drag an object to move it. Drag its handles to resize or adjust the outline. Your original drawing and model predictions remain preserved.</p>
    <div className={styles.toolbar}>
      <label>Drawing <select value={floor} onChange={e=>{const index=Number(e.target.value),rights=store.sheets[index].rights;setFloor(index);setSource(rights?.source??'');setLicense(rights?.license??'');setPermission(rights?.permission??'');setSelected(null);setAdding(false);setPreview(null);setZoom(1);}}>{store.sheets.map((s,i)=><option key={`${s.sourceHash}-${i}`} value={i}>{s.sourceView}: {s.sourceDocument}</option>)}</select></label>
      <button type="button" disabled={!store.correction?.undo.length} onClick={()=>history('undo')}>Undo correction</button><button type="button" disabled={!store.correction?.redo.length} onClick={()=>history('redo')}>Redo correction</button>
      <button type="button" onClick={()=>setZoom(z=>Math.min(5,z*1.4))}>Zoom in</button><button type="button" onClick={()=>setZoom(z=>Math.max(1,z/1.4))}>Zoom out</button><button type="button" onClick={()=>setZoom(1)}>Fit drawing</button>
      <label><input type="checkbox" checked={confidence} onChange={e=>setConfidence(e.target.checked)}/> Highlight uncertain detections</label><label><input type="checkbox" checked={coverage} onChange={e=>setCoverage(e.target.checked)}/> Shade outside detection bounds (heuristic)</label>
    </div>
    <p className={styles.legend}>Walls: red · doors: green · windows: blue · rooms: gold · selected: pink. Uncertainty highlights are review aids, not calibrated probabilities.</p>
    <p>AI needs your help — {queue.length} items <button type="button" disabled={!queue.length} onClick={()=>select(queue[0].objectId)}>Review next item</button></p>
    {asset?.key===reviewAssetId(sheet)&&asset.error&&<p role="status">{asset.error}</p>}{!image&&<p>Prepared drawing unavailable on this device; the saved geometry remains editable.</p>}
    <RecognitionDiagnostics key={`${sheet.documentId}:${sheet.sourceHash}`} sheet={sheet} image={image}/>
    {coverage&&<p>The purple shading is a heuristic outside object bounding boxes. It does not show which image regions the software processed or prove that their contents were missed.</p>}
    <svg ref={svg} viewBox={`${vx} ${vy} ${viewWidth} ${viewHeight}`} aria-label="Source drawing review canvas" className={styles.canvas} style={{aspectRatio:`${sheet.width}/${sheet.height}`}}
      onPointerDown={e=>{if(adding&&tool==='box'){const p=point(e);drag.current={kind:'box',start:p,geometry:{type:'box',points:[p,p]}};svg.current!.setPointerCapture(e.pointerId);}}}
      onPointerMove={e=>{if(drag.current)setGeometry(JSON.stringify(dragShape(point(e))));}}
      onPointerCancel={()=>{drag.current=null;if(current)setGeometry(JSON.stringify(current.geometry));}}
      onPointerUp={e=>{if(drag.current){const a=drag.current,g=dragShape(point(e));drag.current=null;setGeometry(JSON.stringify(g));if(a.kind!=='box'&&dMoved(a.geometry,g))save('correct',g);}else if(adding&&(tool==='polygon'||tool==='polyline')){const next=[...vertices,point(e)];setVertices(next);setGeometry(JSON.stringify({type:tool,points:next}));}}}>
      {image&&<image href={image} x={0} y={0} width={sheet.width} height={sheet.height}/>}
      {coverage&&<><defs><mask id={`correction-coverage-${floor}`}><rect width={sheet.width} height={sheet.height} fill="white"/>{objects.map(o=>{const b=bounds(o.geometry);return <rect key={o.id} x={b[0]-3} y={b[1]-3} width={b[2]-b[0]+6} height={b[3]-b[1]+6} fill="black"/>;})}</mask></defs><rect width={sheet.width} height={sheet.height} fill="#9944aa" opacity={.2} mask={`url(#correction-coverage-${floor})`} pointerEvents="none"/></>}
      {displayed.map(o=><RecognitionShape key={o.id} object={o} width={sheet.width} color={o.id===selected?'#e500aa':confidence&&queue.some(q=>q.objectId===o.id)?'#ec7500':colors[o.label]??'#666'} onSelect={()=>select(o.id)} onMove={startMove}/>)}
      {adding&&draft&&<RecognitionShape object={{id:'draft',label,confidence:null,attributes:{},geometry:draft}} width={sheet.width} color="#e500aa" onSelect={()=>{}} onMove={()=>{}}/>}
      {selected&&draft&&draft.points.map((p,i)=><circle key={i} cx={p[0]} cy={p[1]} r={Math.max(3,sheet.width/160)/Math.sqrt(zoom)} fill="white" stroke="#e500aa" strokeWidth={sheet.width/650} aria-label={`Move vertex ${i+1}`} role="button" onPointerDown={e=>{e.stopPropagation();drag.current={kind:'vertex',start:point(e),geometry:draft!,index:i,id:selected};svg.current!.setPointerCapture(e.pointerId);}}/>)}
    </svg>
    <label>Object <select aria-label="Select detection" value={selected??''} onChange={e=>select(e.target.value)}><option value="" disabled>Select an object</option>{allIds.map(id=><option key={id} value={id}>{objects.find(o=>o.id===id)?.label??sheet.objects.find(o=>o.id===id)?.label} — {id}{latestExample(store,sheet,id)?.correctionType==='false_positive'?' (deleted)':latestExample(store,sheet,id)?' (reviewed)':''}</option>)}</select></label>
    <button type="button" onClick={()=>{setAdding(true);setSelected(null);setTool('box');setGeometry('');setVertices([]);setAttributes('{}');setSubtype('');setError('');}}>Add object</button>
    {(selected||adding)&&<div className={styles.inspector}>
      <h4>{adding?'Add missing structure':`${current?.label??original?.label??'Object'} — ${selected}`}</h4>
      {!adding&&<p>Detector score: {original?.confidence!=null?original.confidence.toFixed(3):'unavailable'} (uncalibrated; geometry rules may contribute). Review: {human?.correctionType??'unreviewed'}.</p>}
      <label>Class <select aria-label="Class" value={label} onChange={e=>{setLabel(e.target.value as ReviewClass);setSubtype('');}}>{REVIEW_CLASSES.map(c=><option key={c}>{c}</option>)}</select></label>
      {!['wall','door','window','room'].includes(label)&&<p>This class is retained in correction history. Automatic 3D reconstruction for it is not supported.</p>}
      <label>Subtype {SUBTYPES[label]?<select aria-label="Subtype" value={subtype} onChange={e=>setSubtype(e.target.value)}><option value="">Unknown</option>{SUBTYPES[label]!.map(s=><option key={s}>{s}</option>)}</select>:<input aria-label="Subtype" value={subtype} onChange={e=>setSubtype(e.target.value)}/>}</label>
      {adding&&<label>Draw <select value={tool} onChange={e=>{setTool(e.target.value as typeof tool);setVertices([]);setGeometry('');}}><option value="box">Rectangle — drag</option><option value="polygon">Room / polygon — click corners</option><option value="polyline">Wall line — click endpoints</option></select></label>}
      {draft&&<fieldset><legend>Position and size in drawing pixels</legend>{(['X','Y','Width','Height'] as const).map((name,i)=>{const b=bounds(draft!),value=i<2?b[i]:b[i]-b[i-2];return <label key={name}>{name}<input aria-label={`Object ${name}`} type="number" step="0.1" value={Number.isFinite(value)?value:0} onChange={e=>{try{const values=[b[0],b[1],b[2]-b[0],b[3]-b[1]];values[i]=Number(e.target.value);const g=i<2?moveGeometry(draft!,values[0]-b[0],values[1]-b[1]):resizeGeometry(draft!,...values as [number,number,number,number]);setGeometry(JSON.stringify(g));}catch(err){setError(String(err));}}}/></label>;})}</fieldset>}
      {draft&&draft.type!=='box'&&<details><summary>Boundary vertices</summary>{draft.points.map((p,i)=><div key={i}>{p.map((n,k)=><label key={k}>{i+1} {k?'Y':'X'}<input type="number" value={n} onChange={e=>{const g=structuredClone(draft!);g.points[i][k]=Number(e.target.value);setGeometry(JSON.stringify(g));}}/></label>)}<button type="button" disabled={draft!.points.length<=(draft!.type==='polygon'?3:2)} onClick={()=>setGeometry(JSON.stringify({...draft,points:draft!.points.filter((_,j)=>i!==j)}))}>Remove vertex {i+1}</button><button type="button" onClick={()=>{const g=structuredClone(draft!),b=g.points[(i+1)%g.points.length];g.points.splice(i+1,0,[(p[0]+b[0])/2,(p[1]+b[1])/2]);setGeometry(JSON.stringify(g));}}>Insert vertex after {i+1}</button></div>)}</details>}
      {label==='wall'&&<><label>Thickness (metres, optional)<input type="number" step=".01" min=".01" onChange={e=>updateAttrs({thicknessM:e.target.value?Number(e.target.value):undefined})}/></label><label><input type="checkbox" checked={(()=>{try{return !!JSON.parse(attributes).exterior;}catch{return false;}})()} onChange={e=>updateAttrs({exterior:e.target.checked})}/> Exterior wall</label>{selected&&<button type="button" onClick={()=>{try{save('correct',snapWallEnds(store,sheet,selected));}catch(e){setError(String(e));}}}>Connect nearby wall ends (12 pixels)</button>}</>}
      {['door','window'].includes(label)&&<label>Supporting wall <select aria-label="Supporting wall" value={(()=>{try{return JSON.parse(attributes).wallObjectId??'';}catch{return '';}})()} onChange={e=>updateAttrs({wallObjectId:e.target.value})}><option value="">Use existing link / unique nearest wall</option>{objects.filter(o=>o.label==='wall').map(o=><option key={o.id} value={o.id}>{o.id}</option>)}</select></label>}
      <label>Reviewer <input value={reviewer} onChange={e=>setReviewer(e.target.value)}/></label>
      <details><summary>Advanced annotation details</summary><p>Source: {sheet.sourceDocument} · page {sheet.sourcePage} · model {sheet.modelVersion}</p>
        {library&&<label>Symbol version <select value={symbolKey} onChange={e=>setSymbolKey(e.target.value)}><option value="">Unlinked</option>{library.symbols.filter(s=>lookupSymbol(library,s.symbolId)?.version===s.version||`${s.symbolId}@${s.version}`===symbolKey).map(s=><option key={`${s.symbolId}@${s.version}`} value={`${s.symbolId}@${s.version}`}>{s.name} v{s.version}</option>)}</select></label>}
        <label>Attributes (JSON)<textarea value={attributes} onChange={e=>setAttributes(e.target.value)}/></label><label>Geometry (source pixels)<textarea aria-label="Object geometry" value={geometry} onChange={e=>setGeometry(e.target.value)} rows={4}/></label>{original&&<details><summary>Original source coordinates</summary><pre>{JSON.stringify(original.geometry,null,2)}</pre></details>}
      </details>
      {adding?<button type="button" onClick={()=>save('add')}>Save missed object</button>:<div><button type="button" onClick={()=>save('accept')}>Accept</button><button type="button" onClick={()=>save('correct')}>Save correction</button><button type="button" onClick={()=>save('delete')}>Mark false positive</button><button type="button" onClick={()=>save('uncertain')}>Mark uncertain</button></div>}
    </div>}
    {!house&&<fieldset><legend>Recover an incomplete reconstruction</legend><p>Correct the detections, mark outside walls as Exterior, and confirm the drawing scale below. Recovery supports one ground-floor drawing and does not rerun AI recognition.</p><label><input type="checkbox" checked={recoveryDefaults} onChange={e=>setRecoveryDefaults(e.target.checked)}/> Use display defaults: 2.7 m wall height, 0.2 m fallback thickness, and an unverified gable roof (25 degrees, 0.6 m overhang). Adjust these in the 3D editor afterward.</label><button type="button" disabled={!recoveryDefaults||!sheet.reconstruction} onClick={recover}>Build from corrected geometry</button></fieldset>}
    <div className={styles.toolbar}><button type="button" disabled={!house&&!store.correction?.recovery} onClick={check}>Preview corrected 3D</button><button type="button" disabled={!preview?.house||!onApplyCorrection} onClick={apply}>Apply 3D update</button></div>
    {boundPreview&&!preview&&<p role="status">The house or corrections changed. Preview the current geometry before applying.</p>}
    {preview&&<div data-testid="correction-validation"><p>{preview.changed} changed objects. {preview.house?'Ready to preview; check warnings below.':'3D update blocked. Your corrections are saved and the previous house is unchanged.'}</p>
      {preview.issues.length>0&&<details open={preview.issues.some(i=>i.severity==='error')}><summary>{preview.issues.filter(i=>i.severity==='error').length} errors, {preview.issues.filter(i=>i.severity==='warning').length} checks</summary><ul>{preview.issues.map((i,n)=><li key={n}>{i.severity}: {i.objectId} — {i.message}</li>)}</ul></details>}
      {preview.house&&<><Preview house={preview.house} materials={materials}/><p>Roof hidden for inspection. Existing heights and finishes are preserved; new openings use stated app defaults until edited in 3D.</p><button type="button" onClick={()=>{try{emit(approveCorrections(store,reviewer));}catch(e){setError(String(e));}}}>Mark geometry reviewed</button></>}
    </div>}
    <details><summary>Drawing scale, alignment and legacy 3D links</summary><p>{sheet.reconstruction?`${sheet.reconstruction.metresPerPixel} m/pixel · ${sheet.reconstruction.scaleBasis} · floor ${sheet.reconstruction.floorId}`:'No trusted drawing-to-house alignment. Set it explicitly; no geometry will be guessed.'}</p>
      <label>Metres per pixel<input aria-label="Metres per pixel" type="number" step=".00001" value={scale} onChange={e=>setScale(e.target.value)}/></label><label>Origin X (metres)<input type="number" value={originX} onChange={e=>setOriginX(e.target.value)}/></label><label>Origin Y (metres)<input type="number" value={originY} onChange={e=>setOriginY(e.target.value)}/></label><label>Floor<select value={targetFloor} onChange={e=>setTargetFloor(e.target.value)}><option value="ground">Ground</option>{house?.upperFloors?.map(f=><option key={f.id} value={f.id}>{f.name}</option>)}</select></label><button type="button" onClick={saveAlignment}>Confirm scale and alignment (reprojects linked objects)</button>
      {selected&&<><label>Existing 3D object<select value={bindingId} onChange={e=>setBindingId(e.target.value)}><option value="">Choose a link</option><option value="new">Not generated — create from correction</option>{target&&(['walls','openings','rooms'] as const).flatMap(kind=>target[kind].map(o=><option key={`${kind}-${o.id}`} value={`${kind}|${o.id}`}>{kind}: {o.id}</option>))}</select></label><button type="button" onClick={bind}>Link selected detection</button></>}
    </details>
    <details><summary>Drawing source and permission</summary><p>Record provenance for future dataset preparation. This does not approve training.</p><label>Source<input value={source} onChange={e=>setSource(e.target.value)}/></label><label>License<input value={license} onChange={e=>setLicense(e.target.value)}/></label><label>Permission evidence<input value={permission} onChange={e=>setPermission(e.target.value)}/></label><button type="button" onClick={()=>{const next=initializeCorrections(store,house),c=structuredClone(next.correction!);delete c.approval;emit({...next,correction:c,sheets:next.sheets.map((s,i)=>i===floor?{...s,rights:{source,license,permission}}:s)});}}>Save source information</button><p>{sheet.rights?JSON.stringify(sheet.rights):'Source rights not yet recorded. Training use is not authorized.'}</p></details>
    <button type="button" onClick={exportReviewed}>Export reviewed corrections</button><button type="button" onClick={()=>download(exportExamples(store),'human-feedback-v1.json')}>Export correction examples ({store.examples.length})</button>
    <button type="button" onClick={async()=>{const raw=await reviewImage(sheet,true);if(!raw){setError('Original upload is unavailable for this older project. The prepared drawing is still preserved.');return;}const a=document.createElement('a');a.href=raw;a.download=sheet.sourceDocument;a.click();}}>Download original drawing</button>
    <details><summary>Correction history and dataset candidates ({activeLearningQueue(store).length})</summary><p>Corrections stay in this project. They are never automatically approved for training.</p><p>{store.correction?.approval?'Geometry marked reviewed; edits require another review.':'Review pending.'}</p><ol>{activeLearningQueue(store).map(({example:e})=><li key={e.exampleId}>{e.objectId}: {e.aiPrediction??'missing'} → {e.humanLabel??e.correctionType} · {e.timestamp}</li>)}</ol></details>
    {error&&<p role="alert">{error}</p>}
  </section>;
}
function dMoved(a:ReviewGeometry,b:ReviewGeometry){return JSON.stringify(a)!==JSON.stringify(b);}

function RecognitionShape({object:o,width,color,onSelect,onMove}:{object:Detection;width:number;color:string;onSelect:()=>void;onMove:(e:React.PointerEvent,o:Detection)=>void}){
  const g=o.geometry,props={stroke:color,strokeWidth:Math.max(width/550,1.5),fill:o.label==='room'?color+'18':'transparent',tabIndex:0,role:'button','aria-label':`Select ${o.id}`,onKeyDown:(e:React.KeyboardEvent)=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onSelect();}},onPointerDown:(e:React.PointerEvent)=>onMove(e,o),style:{cursor:'move'}};
  if(g.type==='box')return <rect {...props} x={g.points[0][0]} y={g.points[0][1]} width={Math.max(0,g.points[1][0]-g.points[0][0])} height={Math.max(0,g.points[1][1]-g.points[0][1])}/>;
  if(g.type==='points')return <g>{g.points.map((p,i)=><circle key={i} {...props} cx={p[0]} cy={p[1]} r={width/150}/>)}</g>;
  return g.type==='polygon'?<polygon {...props} points={g.points.map(p=>p.join(',')).join(' ')}/>:<polyline {...props} fill="none" strokeWidth={Math.max(width/250,3)} points={g.points.map(p=>p.join(',')).join(' ')}/>;
}
