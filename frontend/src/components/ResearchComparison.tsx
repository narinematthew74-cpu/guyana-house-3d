"use client";
import {useEffect,useRef,useState} from 'react';
import {Canvas,useThree} from '@react-three/fiber';
import {OrbitControls} from '@react-three/drei';
import type {OrbitControls as OrbitControlsImpl} from 'three-stdlib';
import {HouseScene} from './HouseScene';
import {DEFAULT_SELECTION} from '@/lib/materials';
import type {HouseModel} from '@/lib/houseModel';
import {comparisonReply,comparisonFeedback,comparisonIssues,type ComparisonReply} from '@/lib/researchComparison';

type Pose={position:[number,number,number];target:[number,number,number]};
function Camera({pose,onPose}:{pose:Pose;onPose:(p:Pose)=>void}){
  const controls=useRef<OrbitControlsImpl>(null);const {camera,invalidate,gl}=useThree();
  useEffect(()=>{camera.position.set(...pose.position);controls.current?.target.set(...pose.target);controls.current?.update();gl.domElement.dataset.comparisonCamera=JSON.stringify({position:camera.position.toArray(),target:controls.current?.target.toArray()});invalidate();},[pose,camera,invalidate,gl]);
  return <OrbitControls ref={controls} makeDefault enableDamping={false} onEnd={()=>{if(controls.current)onPose({position:camera.position.toArray() as Pose['position'],target:controls.current.target.toArray() as Pose['target']});}}/>;
}
function Overlay({house,data,url,layers}:{house:HouseModel;data:ComparisonReply;url:string;layers:Record<string,boolean>}){
  const scale=data.sourceMetresPerPixel,[w,h]=data.imageSize;
  return <svg viewBox={`0 0 ${w} ${h}`} style={{width:'100%',maxHeight:330,background:'white'}} role="img" aria-label="Original drawing with recognition geometry">
    <image href={url} width={w} height={h}/>
    {layers.rooms&&house.rooms.map(r=><polygon key={r.id} points={r.polygon.map(p=>`${p[0]/scale},${p[1]/scale}`).join(' ')} fill="#e0b02030" stroke="#ba8a00" strokeWidth={2}/>)}
    {layers.walls&&house.walls.map(wall=><line key={wall.id} x1={wall.start[0]/scale} y1={wall.start[1]/scale} x2={wall.end[0]/scale} y2={wall.end[1]/scale} stroke="#d22" strokeWidth={(wall.thickness??house.defaults.wallThickness)/scale} opacity={.55}/>)}
    {house.openings.filter(o=>layers[o.type==='door'?'doors':'windows']).map(o=>{
      const wall=house.walls.find(w=>w.id===o.wallId);if(!wall)return null;const dx=wall.end[0]-wall.start[0],dy=wall.end[1]-wall.start[1],length=Math.hypot(dx,dy);
      return <line key={o.id} x1={(wall.start[0]+dx/length*(o.offset-o.width/2))/scale} y1={(wall.start[1]+dy/length*(o.offset-o.width/2))/scale} x2={(wall.start[0]+dx/length*(o.offset+o.width/2))/scale} y2={(wall.start[1]+dy/length*(o.offset+o.width/2))/scale} stroke={o.type==='door'?'#168c32':'#245de4'} strokeWidth={Math.max(4,(wall.thickness??house.defaults.wallThickness)/scale)}/>;
    })}
  </svg>;
}
export default function ResearchComparison({file,onClose}:{file:File;onClose:()=>void}){
  const [width,setWidth]=useState(''),[confirmed,setConfirmed]=useState(false),[data,setData]=useState<ComparisonReply|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [url,setUrl]=useState(''),[mode,setMode]=useState('both'),[pose,setPose]=useState<Pose>({position:[20,20,20],target:[0,0,0]});
  const [layers,setLayers]=useState({walls:true,rooms:true,doors:true,windows:true}),[consent,setConsent]=useState(false),[note,setNote]=useState(''),[preference,setPreference]=useState('unsure');
  const abort=useRef<AbortController|null>(null);
  useEffect(()=>{const reader=new FileReader();reader.onload=()=>setUrl(String(reader.result));reader.readAsDataURL(file);return()=>{reader.onload=null;reader.abort();abort.current?.abort();};},[file]);
  const resetCamera=(r:ComparisonReply)=>{const w=r.imageSize[0]*r.sourceMetresPerPixel,h=r.imageSize[1]*r.sourceMetresPerPixel,span=Math.max(w,h,1);setPose({position:[w/2+span,span,h/2+span],target:[w/2,0,h/2]});};
  async function compare(){
    if(busy||data||!confirmed)return;setBusy(true);setError('');const controller=new AbortController();abort.current=controller;
    try{
      const body=new FormData();body.append('file',file);body.append('drawingWidth',width);
      const response=await fetch('/api/research-comparison',{method:'POST',body,signal:controller.signal});const raw=await response.json();if(!response.ok)throw Error(raw.error||'Comparison failed');
      const result=comparisonReply(raw),hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer()))].map(b=>b.toString(16).padStart(2,'0')).join('');
      if(hash!==result.sourceSha256)throw Error('Source drawing does not match this preview');
      if(!controller.signal.aborted){setData(result);resetCamera(result);}
    }catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:'Comparison failed');}
    finally{if(!controller.signal.aborted)setBusy(false);}
  }
  function exportFeedback(){if(!data)return;const feedback=comparisonFeedback(data,consent,note,preference),blob=new Blob([JSON.stringify(feedback,null,2)],{type:'application/json'}),href=URL.createObjectURL(blob),a=document.createElement('a');a.href=href;a.download='research-comparison-feedback-'+Date.now()+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(href),1000);}
  return <div role="dialog" aria-modal="true" aria-labelledby="comparison-title" data-testid="research-comparison" style={{position:'fixed',inset:0,zIndex:1000,background:'#14232d',color:'#f4f6f7',overflow:'auto',padding:24}}>
    <header style={{display:'flex',justifyContent:'space-between'}}><h2 id="comparison-title">Experimental reconstruction comparison — development only</h2><button onClick={onClose} data-testid="comparison-close">Close comparison / return to stable import</button></header>
    <p role="status">Preview only. Experimental results may be incorrect. Neither result can replace your project here. Saved drawings, scale, edits and undo history remain untouched. Existing corrections are not part of these fresh recognition previews.</p>
    <p>Drawing: {file.name}. One flat floor plan at a time. No training or automatic model selection.</p>
    {!data&&<fieldset disabled={busy}><legend>Shared comparison scale</legend><label>Full original image width in metres, including margins <input type="number" min="0.1" max="1000" value={width} onChange={e=>{setWidth(e.target.value);setConfirmed(false);}} data-testid="comparison-width"/></label>
      <label style={{display:'block'}}><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)} data-testid="comparison-scale"/> I confirm this is the entire image width, not just the building width. This comparison scale will not change my project.</label>
      <button onClick={()=>void compare()} disabled={!confirmed||!Number.isFinite(Number(width))||Number(width)<.1||Number(width)>1000} data-testid="comparison-run">Compare reconstructions</button></fieldset>}
    {busy&&<p>Creating two isolated previews… This may take up to four minutes. Closing cancels the request.</p>}{error&&<p role="alert" data-testid="comparison-error">{error}</p>}
    {data&&<>
      <div><label>Preview <select value={mode} onChange={e=>setMode(e.target.value)} data-testid="comparison-mode"><option value="both">Side by side</option><option value="production">Production only</option><option value="experimental">Experimental only</option></select></label><button onClick={()=>resetCamera(data)}>Reset shared camera</button>
        {Object.entries(layers).map(([key,value])=><label key={key} style={{marginLeft:12}}><input type="checkbox" checked={value} onChange={e=>setLayers({...layers,[key]:e.target.checked})}/>{key}</label>)}
      </div><p>Shared source scale: {data.sourceMetresPerPixel.toPrecision(5)} m/pixel. Full-image coverage: {data.coverage.coveredPixels}/{data.coverage.sourcePixels} pixels. Camera changes synchronize when you release the pointer. Layer toggles affect the drawing overlays.</p>
      <div style={{display:'grid',gridTemplateColumns:mode==='both'?'repeat(2,minmax(0,1fr))':'1fr',gap:16}}>
        {(['production','experimental'] as const).filter(k=>mode==='both'||k===mode).map(key=>{const house=data[key],issues=comparisonIssues(house);return <section key={key} data-testid={'comparison-'+key}><h3>{key==='production'?'Current production recognition':'Stage 6A full-coverage experiment'}</h3>
          <p>{house.walls.length} walls · {house.rooms.length} rooms · {house.openings.filter(o=>o.type==='door').length} doors · {house.openings.filter(o=>o.type==='window').length} windows</p>
          <Overlay house={house} data={data} url={url} layers={layers}/>
          <div style={{height:340}}><Canvas camera={{position:pose.position,near:.01,far:10000}} frameloop="demand"><ambientLight intensity={1.5}/><directionalLight position={[10,30,20]} intensity={2}/><HouseScene model={house} materials={DEFAULT_SELECTION} showRoof={false} showLabels={false}/><Camera pose={pose} onPose={setPose}/></Canvas></div>
          <details><summary>Geometry checks: {issues.filter(i=>i.severity==='error').length} errors, {issues.filter(i=>i.severity!=='error').length} review notes</summary><p>Fewer warnings do not imply higher architectural accuracy.</p><ul>{issues.map((issue,i)=><li key={i}>{issue.message}</li>)}</ul></details>
        </section>;})}
      </div><details><summary>Processing details and limitations</summary><ul>{data.warnings.map((w,i)=><li key={i}>{w}</li>)}</ul><p>Worker time {data.performance.totalSeconds.toFixed(1)} seconds; peak process memory {(data.performance.resources.peakRssBytes/1048576).toFixed(0)} MiB. Roof hidden; heights remain assumptions.</p></details>
      <fieldset><legend>Optional research feedback</legend><p>Export a separate feedback file to a folder you choose. It contains your note, preference, scale and source/model hashes, but no drawing or project. It is not approved training data and is never uploaded.</p>
        <select aria-label="Comparison preference" value={preference} onChange={e=>setPreference(e.target.value)}>{['unsure','production','experimental','neither'].map(v=><option key={v}>{v}</option>)}</select>
        <textarea aria-label="Comparison feedback" maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/>
        <label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} data-testid="comparison-consent"/> I consent to exporting this separate research feedback file.</label><button disabled={!consent} onClick={exportFeedback} data-testid="comparison-feedback">Export feedback</button>
      </fieldset>
    </>}
  </div>;
}
