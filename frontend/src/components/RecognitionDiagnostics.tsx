"use client";

import {useState} from 'react';
import type {RecognitionCandidate,ReviewSheet} from '@/lib/aiReview';
import styles from './RecognitionDiagnostics.module.css';

const reasons:Record<string,string>={
  'removed-by-morphology':'Removed during room-mask cleanup',
  'removed-by-wall-or-opening-closure':'Removed while closing wall or opening gaps',
  'below-extraction-area-limit':'Below the pixel-area limit for polygon extraction',
  'no-external-contour':'No external contour could be extracted',
  'no-valid-simplified-contour':'No valid simplified contour could be retained',
  'not-normalized':'Excluded while creating the normalized plan',
  'normalization-unavailable':'The normalized-plan stage was unavailable for this drawing',
  'below-reconstruction-area-limit':'Below the physical-area limit for 3D reconstruction',
  'degenerate-after-rounding':'Too few usable boundary points after coordinate rounding',
  'retained-in-house':'Included in the generated house records',
  'reconstruction-unavailable':'3D reconstruction was unavailable for this candidate',
};
export function recognitionReason(reason:string):string{return reasons[reason]??reason;}
const countRows=[
  ['rawComponents','Raw connected regions'],['afterMorphology','After room-mask cleanup'],
  ['afterClosure','After gap closure'],['extracted','Extracted room polygons'],
  ['normalized','Normalized room candidates'],['reconstructed','Generated 3D room records'],
] as const;

/** Read-only pipeline evidence; never edits a detection, room, or correction binding. */
export function RecognitionDiagnostics({sheet,image}:{sheet:ReviewSheet;image?:string|null}){
  const [filter,setFilter]=useState<'all'|RecognitionCandidate['status']>('excluded');
  const [selectedId,setSelectedId]=useState<string|null>(null);
  const [frame,setFrame]=useState<'prepared'|'source'>('prepared');
  const [showRegion,setShowRegion]=useState(true);
  const trace=sheet.recognitionTrace;
  if(!trace)return <section className={styles.panel} aria-label="Source to 3D diagnostics" data-testid="recognition-diagnostics">
    <h4>Source-to-3D diagnostics</h4><p>Processing diagnostics are unavailable for this saved import. Its saved detections and corrections remain available.</p>
  </section>;
  const visible=trace.candidates.filter(c=>filter==='all'||c.status===filter);
  const selected=visible.find(c=>c.id===selectedId)??visible[0];
  const sourceAvailable=!!(trace.sourceSize&&trace.processedSourcePolygon);
  const sourceFrame=frame==='source'&&sourceAvailable;
  const [width,height]=sourceFrame?trace.sourceSize!:trace.preparedSize;
  const [x0,y0,x1,y1]=trace.processedBounds;
  const raster=image??sheet.image;
  const omitted=trace.omittedCandidates;
  return <section className={styles.panel} aria-label="Source to 3D diagnostics" data-testid="recognition-diagnostics">
    <h4>Source-to-3D diagnostics</h4>
    <p>These are records from the original import. Counts describe processing stages, not the true number of architectural rooms or recognition accuracy. Later corrections do not rewrite this evidence.</p>
    <div className={styles.counts}>
      {countRows.map(([key,label])=><div key={key}><span>{label}</span><strong>{trace.counts[key]===null?'Unavailable':trace.counts[key]}</strong></div>)}
    </div>
    <p>Prepared drawing: {trace.preparedSize[0]} × {trace.preparedSize[1]} pixels. Processed rectangle: ({x0}, {y0}) to ({x1}, {y1}) in prepared-sheet pixels.</p>
    {trace.sourceSize&&<p>EXIF-oriented source upload: {trace.sourceSize[0]} × {trace.sourceSize[1]} pixels.
      {trace.sourceAreaFraction!==null&&<> Recorded spatial coverage: {(trace.sourceAreaFraction*100).toFixed(1)}% of source-sheet area. This measures the image region processed; it does not measure whether its contents were recognized.</>}</p>}
    {!sourceAvailable&&<p role="status">Original-upload coverage is unavailable. A source region has not been inferred from the detections.</p>}
    {trace.sourceToPrepared===null&&<p>Source-to-prepared registration data is unavailable for this import.</p>}
    <div className={styles.controls}>
      <label>Coverage frame <select aria-label="Diagnostics coverage frame" value={sourceFrame?'source':'prepared'} onChange={e=>setFrame(e.target.value as 'prepared'|'source')}>
        <option value="prepared">Prepared drawing</option><option value="source" disabled={!sourceAvailable}>Source upload diagram{!sourceAvailable?' — unavailable':''}</option>
      </select></label>
      <label><input type="checkbox" checked={showRegion} onChange={e=>setShowRegion(e.target.checked)}/> Show processed region</label>
    </div>
    <svg className={styles.canvas} viewBox={`0 0 ${width} ${height}`} aria-label={sourceFrame?'Source upload spatial coverage diagram':'Prepared drawing processing region'} role="img">
      <title>{sourceFrame?'EXIF-oriented source pixels: processed spatial region':'Prepared-sheet pixels: processed rectangle and selected recorded candidate'}</title>
      <rect width={width} height={height} fill="#edf1f4"/>
      {!sourceFrame&&raster&&<image href={raster} width={width} height={height}/>}
      {showRegion&&(sourceFrame?<polygon points={trace.processedSourcePolygon!.map(p=>p.join(',')).join(' ')} fill="#1479c533" stroke="#1479c5" strokeWidth={Math.max(width/350,1)}/>:<rect x={x0} y={y0} width={x1-x0} height={y1-y0} fill="#1479c522" stroke="#1479c5" strokeWidth={Math.max(width/350,1)}/>)}
      {!sourceFrame&&selected&&<polygon data-testid="diagnostic-candidate-outline" points={selected.geometry.points.map(p=>p.join(',')).join(' ')} fill="#c5451822" stroke="#c54518" strokeWidth={Math.max(width/280,1)} strokeDasharray={selected.geometryBasis==='component-envelope'?`${Math.max(width/100,3)} ${Math.max(width/150,2)}`:undefined}/>}
    </svg>
    <p className={styles.caption}>{sourceFrame?'Source coverage diagram uses the recorded registration; the original raster is not displayed here. Candidate locations are shown in the prepared drawing frame.':raster?'Blue: processed image region. Orange: selected candidate record.':'Prepared raster is unavailable on this device. The diagram shows saved coordinates only; blue is the processed region and orange is the selected candidate.'}</p>
    <label>Candidate outcomes <select aria-label="Diagnostic candidate status" value={filter} onChange={e=>{setFilter(e.target.value as typeof filter);setSelectedId(null);}}>
      <option value="excluded">Excluded</option><option value="unresolved">Unresolved</option><option value="retained">Retained</option><option value="all">All recorded outcomes</option>
    </select></label>
    <p>{visible.length} {filter==='all'?'recorded':filter} candidate records shown.{omitted>0&&<> Another {omitted} candidate records were omitted from this bounded diagnostic ledger.</>}</p>
    {visible.length>0?<div className={styles.ledger}><table>
      <caption>Recorded room-candidate outcomes; select a row to inspect its location</caption>
      <thead><tr><th scope="col">Candidate</th><th scope="col">Stage / outcome</th><th scope="col">Reason</th></tr></thead>
      <tbody>{visible.map(c=><tr key={c.id} className={selected?.id===c.id?styles.selected:undefined}>
        <th scope="row"><button type="button" aria-pressed={selected?.id===c.id} onClick={()=>{setSelectedId(c.id);setFrame('prepared');}}>{c.id}</button></th>
        <td>{c.stage} / {c.status}</td><td>{recognitionReason(c.reason)}</td>
      </tr>)}</tbody>
    </table></div>:<p>No {filter==='all'?'candidate outcomes':`${filter} candidates`} were recorded in this ledger. Unrecorded or undetected rooms may still be missing.</p>}
    {selected&&<div className={styles.selection}>
      <p><b>Selected:</b> {selected.id}. {selected.geometryBasis==='component-envelope'?'Component envelope: a location aid, not a room boundary.':'Recorded extracted polygon in prepared-sheet pixels.'}</p>
      {selected.sourceObjectId&&<p>Source detection ID: {selected.sourceObjectId}.</p>}
      {selected.houseRoomIds.length>0&&<p>Generated house record IDs: {selected.houseRoomIds.join(', ')}.</p>}
      <p>This inspection does not add or approve a room. Use the drawing editor to create or correct its boundary.</p>
    </div>}
    {trace.notes.length>0&&<details><summary>Processing notes ({trace.notes.length})</summary><ul>{trace.notes.map((note,i)=><li key={i}>{note}</li>)}</ul></details>}
  </section>;
}
