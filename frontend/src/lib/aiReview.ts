/** Human feedback only. This module never imports inference, weights or Three.js. */
import {reviewAssetId} from './reviewAssets';
import {ringIssues} from './polygon';
import type {CorrectionState, DrawingFrame} from './aiCorrectionTypes';
import {validateHouseModel} from './houseModel';
export const REVIEW_CLASSES = ['wall','room','door','window','opening','stair','landing','railing','column','beam','floor','roof','balcony','verandah','porch','terrace','patio','garage','fence','gate','drain','bridge','driveway','furniture','dimension','text','annotation','other'] as const;
export type ReviewClass = typeof REVIEW_CLASSES[number];
export interface ReviewGeometry { type: 'polygon' | 'polyline' | 'box' | 'points'; points: [number, number][] }
export interface Detection { id: string; label: string; confidence: number | null; geometry: ReviewGeometry; attributes: Record<string, unknown> }
export interface RecognitionCandidate {
  id:string; sourceObjectId:string|null;
  stage:'morphology'|'closure'|'extraction'|'normalization'|'reconstruction';
  status:'retained'|'excluded'|'unresolved'; reason:string;
  geometry:{type:'polygon';points:[number,number][]};
  geometryBasis:'extracted-polygon'|'component-envelope'; houseRoomIds:string[];
}
/** Optional import evidence. Counts describe pipeline records, never true architectural rooms. */
export interface RecognitionTrace {
  schemaVersion:'ghai.recognition-trace/1'; coordinateFrame:'prepared-sheet-pixels';
  sourceCoordinateFrame:'exif-oriented-source-pixels'; sourceSize:[number,number]|null;
  preparedSize:[number,number]; sourceToPrepared:number[][]|null;
  processedBounds:[number,number,number,number]; processedSourcePolygon:[number,number][]|null;
  sourceAreaFraction:number|null;
  counts:{rawComponents:number|null;afterMorphology:number|null;afterClosure:number|null;extracted:number;normalized:number|null;reconstructed:number|null};
  candidates:RecognitionCandidate[]; omittedCandidates:number; notes:string[];
}
export interface ReviewSheet { documentId: string; sourceDocument: string; sourceHash: string; sourcePage: number; sourceView: string; coordinateFrame: 'prepared-sheet-pixels'; width: number; height: number; modelVersion: string; pipelineVersion: string; objects: Detection[]; image?: string | null; originalImage?:string|null; reconstruction?:DrawingFrame|null; recognitionTrace?:RecognitionTrace; rights?:{source:string;license:string;permission:string} }
export type ReviewAction = 'accept' | 'correct' | 'delete' | 'uncertain' | 'add';
export interface TrainingExample {
  exampleId: string; objectId: string; sourceDocument: string; sourceHash: string; sourcePage: number; sourceView: string; documentId: string;
  coordinateFrame: 'prepared-sheet-pixels'; sourceGeometry: ReviewGeometry; humanGeometry: ReviewGeometry;
  sourceImageRef: string;
  aiPrediction: string | null; aiConfidence: number | null; aiAttributes: Record<string, unknown>;
  humanLabel: ReviewClass | null; humanAttributes: Record<string, unknown>; humanCreated: boolean;
  correctionType: 'acceptance' | 'correction' | 'manual_addition' | 'false_positive' | 'attribute_correction' | 'geometry_correction' | 'uncertain';
  polarity: 'positive' | 'negative' | 'ambiguous'; reviewer: string; timestamp: string;
  validationStatus: 'pending' | 'validated' | 'rejected'; symbolId: string | null; symbolVersion: number | null; modelVersion: string; pipelineVersion: string;
}
export interface ReviewStore { schemaVersion: 1; sheets: ReviewSheet[]; examples: TrainingExample[]; correction?:CorrectionState }
function sameSheet(a:ReviewSheet,b:ReviewSheet):boolean {
  return a.documentId===b.documentId&&a.sourceHash===b.sourceHash&&a.modelVersion===b.modelVersion&&a.pipelineVersion===b.pipelineVersion;
}
/** A repeat inference must not replace the original evidence behind saved feedback. */
export function mergeReviewStores(incoming:ReviewStore,previous?:ReviewStore):ReviewStore {
  if(!previous)return incoming;
  const sheets=incoming.sheets.map(next=>{
    const original=previous.sheets.find(old=>sameSheet(old,next));
    if(!original)return next;
    const samePixels=original.width===next.width&&original.height===next.height;
    const samePredictions=samePixels&&JSON.stringify(original.objects)===JSON.stringify(next.objects);
    const compatibleRegistration=original.reconstruction==null||JSON.stringify(original.reconstruction)===JSON.stringify(next.reconstruction);
    return {...original,image:original.image??(samePixels?next.image:undefined),originalImage:original.originalImage??next.originalImage,
      recognitionTrace:original.recognitionTrace??(samePredictions&&compatibleRegistration?next.recognitionTrace:undefined),
      reconstruction:original.reconstruction??(samePredictions?next.reconstruction:undefined)};
  });
  return {...incoming,correction:previous.correction,examples:previous.examples,sheets:[...sheets,...previous.sheets.filter(old=>!incoming.sheets.some(next=>sameSheet(old,next)))]};
}
/** Image bytes stay in the transient preview; projects retain provenance and geometry. */
export function persistentReview(store: ReviewStore): ReviewStore {
  return {...store,sheets:store.sheets.map(s=>{const copy={...s};delete copy.image;delete copy.originalImage;return copy;})};
}
export const SUBTYPES: Partial<Record<ReviewClass, string[]>> = {
  door: ['Single hinged','Double hinged','Sliding','Pocket','Garage','Exterior','Unknown'],
  room: ['Bedroom','Master bedroom','Bathroom','Ensuite','Kitchen','Living room','Dining room','Foyer','Hallway','Laundry','Storage','Garage','Other'],
};
export function validGeometry(g: ReviewGeometry, sheet: Pick<ReviewSheet,'width'|'height'>): boolean {
  if (!g || !['polygon','polyline','box','points'].includes(g.type) || !Array.isArray(g.points)) return false;
  if (g.points.length < (g.type === 'polygon' ? 3 : g.type === 'points' ? 1 : 2) || (g.type === 'box' && g.points.length !== 2)) return false;
  if (!g.points.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite) && p[0] >= 0 && p[1] >= 0 && p[0] <= sheet.width && p[1] <= sheet.height)) return false;
  if (g.type === 'box') return g.points[1][0] > g.points[0][0] && g.points[1][1] > g.points[0][1];
  if (g.type === 'polygon') return !ringIssues(g.points,'Review polygon').length;
  return g.type === 'points' || g.points.some(p => p[0] !== g.points[0][0] || p[1] !== g.points[0][1]);
}
/** Reject malformed or oversized sidecars without interpreting their counts as accuracy. */
export function validateRecognitionTrace(value:unknown,sheet?:Pick<ReviewSheet,'width'|'height'>):string[] {
  try {
    const record=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==='object'&&!Array.isArray(v);
    const keys=(v:Record<string,unknown>,allowed:string[])=>Object.keys(v).every(k=>allowed.includes(k));
    const text=(v:unknown,max=256):v is string=>typeof v==='string'&&v.length>0&&v.length<=max;
    const count=(v:unknown)=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0&&v<=1_000_000_000;
    const size=(v:unknown):v is [number,number]=>Array.isArray(v)&&v.length===2&&v.every(n=>Number.isSafeInteger(n)&&n>0&&n<=10_000_000);
    const point=(v:unknown,w:number,h:number):v is [number,number]=>Array.isArray(v)&&v.length===2&&v.every(Number.isFinite)&&v[0]>=0&&v[1]>=0&&v[0]<=w&&v[1]<=h;
    if(new TextEncoder().encode(JSON.stringify(value)).length>128*1024)return ['Recognition diagnostics exceed the size limit'];
    if(!record(value)||!keys(value,['schemaVersion','coordinateFrame','sourceCoordinateFrame','sourceSize','preparedSize','sourceToPrepared','processedBounds','processedSourcePolygon','sourceAreaFraction','counts','candidates','omittedCandidates','notes'])||value.schemaVersion!=='ghai.recognition-trace/1'||value.coordinateFrame!=='prepared-sheet-pixels'||value.sourceCoordinateFrame!=='exif-oriented-source-pixels'||!size(value.preparedSize)||(value.sourceSize!==null&&!size(value.sourceSize)))return ['Invalid recognition diagnostic frames'];
    const [w,h]=value.preparedSize;
    if(sheet&&(w!==sheet.width||h!==sheet.height))return ['Recognition diagnostics do not match the prepared drawing'];
    const b=value.processedBounds;
    if(!Array.isArray(b)||b.length!==4||!b.every(Number.isFinite)||b[0]<0||b[1]<0||b[2]>w||b[3]>h||b[2]<=b[0]||b[3]<=b[1])return ['Invalid processed drawing bounds'];
    const matrix=value.sourceToPrepared;
    if(matrix!==null){
      if(value.sourceSize===null||!Array.isArray(matrix)||matrix.length!==3||!matrix.every(r=>Array.isArray(r)&&r.length===3&&r.every(Number.isFinite)))return ['Invalid source drawing transform'];
      const [a,c,d]=matrix as number[][];
      const determinant=a[0]*(c[1]*d[2]-c[2]*d[1])-a[1]*(c[0]*d[2]-c[2]*d[0])+a[2]*(c[0]*d[1]-c[1]*d[0]);
      if(!Number.isFinite(determinant)||determinant===0)return ['Invalid source drawing transform'];
    }
    const sourcePolygon=value.processedSourcePolygon,fraction=value.sourceAreaFraction,sourceSize=value.sourceSize;
    if(sourcePolygon!==null&&(!size(sourceSize)||!Array.isArray(sourcePolygon)||sourcePolygon.length<3||sourcePolygon.length>8||!sourcePolygon.every(p=>point(p,sourceSize[0],sourceSize[1]))||ringIssues(sourcePolygon as [number,number][],'Source coverage').length))return ['Invalid source drawing coverage'];
    if(fraction!==null&&(value.sourceSize===null||typeof fraction!=='number'||!Number.isFinite(fraction)||fraction<0||fraction>1))return ['Invalid source drawing coverage'];
    const counts=value.counts;
    if(!record(counts)||!keys(counts,['rawComponents','afterMorphology','afterClosure','extracted','normalized','reconstructed'])||!['rawComponents','afterMorphology','afterClosure','normalized','reconstructed'].every(k=>counts[k]===null||count(counts[k]))||!count(counts.extracted))return ['Invalid recognition diagnostic counts'];
    if(!Array.isArray(value.candidates)||value.candidates.length>128||!count(value.omittedCandidates)||!Array.isArray(value.notes)||value.notes.length>32||!value.notes.every(n=>text(n,500)))return ['Invalid recognition diagnostic ledger'];
    const ids=new Set<string>();
    for(const item of value.candidates){
      if(!record(item)||!keys(item,['id','sourceObjectId','stage','status','reason','geometry','geometryBasis','houseRoomIds'])||!text(item.id)||ids.has(item.id)||(item.sourceObjectId!==null&&!text(item.sourceObjectId))||!['morphology','closure','extraction','normalization','reconstruction'].includes(String(item.stage))||!['retained','excluded','unresolved'].includes(String(item.status))||!text(item.reason,500)||!['extracted-polygon','component-envelope'].includes(String(item.geometryBasis))||!Array.isArray(item.houseRoomIds)||item.houseRoomIds.length>128||!item.houseRoomIds.every(id=>text(id))||new Set(item.houseRoomIds).size!==item.houseRoomIds.length)return ['Invalid recognition diagnostic candidate'];
      ids.add(item.id);
      const g=item.geometry;
      if(!record(g)||!keys(g,['type','points'])||g.type!=='polygon'||!Array.isArray(g.points)||g.points.length>96||!validGeometry(g as unknown as ReviewGeometry,{width:w,height:h}))return ['Invalid recognition diagnostic geometry'];
    }
    return [];
  }catch{return ['Invalid recognition diagnostics'];}
}
export function reviewObject(store: ReviewStore, sheet: ReviewSheet, objectId: string, action: ReviewAction, input: { label?: ReviewClass; attributes?: Record<string, unknown>; geometry?: ReviewGeometry; symbol?: {symbolId:string;version:number}|null; reviewer: string; requestId: string; timestamp?: string }): ReviewStore {
  if (!input.reviewer.trim() || !input.requestId.trim()) throw new Error('Reviewer and request ID are required.');
  const canonical=store.sheets.find(s => s.documentId === sheet.documentId && s.sourceHash === sheet.sourceHash && s.modelVersion === sheet.modelVersion && s.pipelineVersion === sheet.pipelineVersion);
  if (!canonical) throw new Error('Source is not in this review.');
  sheet=canonical;
  const original = sheet.objects.find(o => o.id === objectId);
  const previous = latestExample(store,sheet,objectId);
  if (action !== 'add' && !original && !previous?.humanCreated) throw new Error('Unknown detection.');
  if (action === 'add' && (original || previous) && !store.examples.some(e=>e.exampleId===input.requestId)) throw new Error('Object ID already exists.');
  if (input.geometry !== undefined && !validGeometry(input.geometry,sheet)) throw new Error('Geometry must be non-degenerate and inside the drawing.');
  const geometry = input.geometry ?? previous?.humanGeometry ?? original?.geometry;
  if (!geometry || !validGeometry(geometry,sheet)) throw new Error('Geometry must be non-degenerate and inside the drawing.');
  const label = action === 'delete' || action === 'uncertain' ? null : input.label ?? (previous?.humanLabel || original?.label) as ReviewClass;
  if (label !== null && !REVIEW_CLASSES.includes(label)) throw new Error('Choose a review class.');
  const attributes = input.attributes ?? previous?.humanAttributes ?? original?.attributes ?? {};
  const changedGeometry = original && JSON.stringify(geometry) !== JSON.stringify(original.geometry);
  const type = action === 'add' ? 'manual_addition' : action === 'delete' ? 'false_positive' : action === 'uncertain' ? 'uncertain' : action === 'accept' ? 'acceptance' : label !== original?.label ? 'correction' : changedGeometry ? 'geometry_correction' : 'attribute_correction';
  const example: TrainingExample = {
    exampleId: input.requestId, objectId, sourceDocument: sheet.sourceDocument, sourceHash: sheet.sourceHash, sourcePage: sheet.sourcePage, sourceView: sheet.sourceView, documentId: sheet.documentId, coordinateFrame: sheet.coordinateFrame,
    sourceGeometry: original?.geometry ?? previous?.sourceGeometry ?? geometry, humanGeometry: geometry,
    sourceImageRef: reviewAssetId(sheet),
    aiPrediction: original?.label ?? previous?.aiPrediction ?? null, aiConfidence: original?.confidence ?? previous?.aiConfidence ?? null, aiAttributes: original?.attributes ?? previous?.aiAttributes ?? {},
    humanLabel: label, humanAttributes: attributes, humanCreated: !original, correctionType: type,
    polarity: action === 'uncertain' ? 'ambiguous' : action === 'delete' || (original && label !== original.label) ? 'negative' : 'positive',
    reviewer: input.reviewer.trim(), timestamp: input.timestamp ?? new Date().toISOString(), validationStatus: 'pending', symbolId: input.symbol===null?null:input.symbol?.symbolId??previous?.symbolId??null, symbolVersion: input.symbol===null?null:input.symbol?.version??previous?.symbolVersion??null, modelVersion: sheet.modelVersion, pipelineVersion: sheet.pipelineVersion,
  };
  const duplicate = store.examples.find(e => e.exampleId === input.requestId);
  if (duplicate) {
    if (duplicate.objectId !== objectId || duplicate.documentId !== sheet.documentId || duplicate.sourceHash !== sheet.sourceHash || duplicate.modelVersion !== sheet.modelVersion || duplicate.pipelineVersion !== sheet.pipelineVersion || duplicate.correctionType !== type || duplicate.humanLabel !== label || duplicate.symbolId!==example.symbolId || duplicate.symbolVersion!==example.symbolVersion || JSON.stringify(duplicate.humanGeometry) !== JSON.stringify(geometry) || JSON.stringify(duplicate.humanAttributes) !== JSON.stringify(attributes)) throw new Error('Request ID was already used.');
    return store;
  }
  return {...store, examples: [...store.examples, structuredClone(example)]};
}
export function latestExample(store: ReviewStore, sheet: ReviewSheet, id: string) {
  return store.examples.findLast(e => !store.correction?.inactive.includes(e.exampleId) && e.objectId === id && e.documentId === sheet.documentId && e.sourceHash === sheet.sourceHash && e.modelVersion === sheet.modelVersion && e.pipelineVersion === sheet.pipelineVersion);
}
export function reviewQueue(store: ReviewStore, sheet: ReviewSheet) {
  return sheet.objects.map(o => {
    const history = store.examples.filter(e => e.aiPrediction === o.label && e.polarity === 'negative');
    const reasons: string[] = [];
    let priority = 0;
    if (o.confidence === null || o.confidence < .75) { reasons.push('Low or unknown confidence'); priority += 100 * (1-(o.confidence ?? 0)); }
    if(latestExample(store,sheet,o.id)?.correctionType==='uncertain'){reasons.push('Marked uncertain by reviewer');priority+=200;}
    if (history.length) { reasons.push('Repeated correction / hard negative'); priority += 20*history.length; }
    if (!validGeometry(o.geometry,sheet)) { reasons.push('Unusual geometry'); priority += 50; }
    if (o.attributes.needsReview || o.attributes.conflict) { reasons.push('Context conflict'); priority += 40; }
    if (o.attributes.novelSymbol || o.attributes.unusualGeometry || o.attributes.crossDocumentContradiction) { reasons.push('Novel symbol / unusual geometry / cross-document contradiction'); priority += 30; }
    const bounds=(g:ReviewGeometry)=>{const xs=g.points.map(p=>p[0]),ys=g.points.map(p=>p[1]);return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];};
    const a=bounds(o.geometry), area=(a[2]-a[0])*(a[3]-a[1]);
    if(area>0 && sheet.objects.some(other=>{if(other.id===o.id||other.label===o.label||other.label==='room'||o.label==='room')return false;const b=bounds(other.geometry);const overlap=Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));return overlap/Math.min(area,(b[2]-b[0])*(b[3]-b[1]))>.8;})){reasons.push('Conflicting detections');priority+=40;}
    return {objectId:o.id, reasons, priority};
  }).filter(q => q.reasons.length && (!latestExample(store,sheet,q.objectId)||latestExample(store,sheet,q.objectId)?.correctionType==='uncertain')).sort((a,b) => b.priority-a.priority);
}
/** A dataset candidate queue; ranking never validates or trains an example. */
export function activeLearningQueue(store:ReviewStore) {
  return store.examples.filter(e=>e.validationStatus==='pending'&&!store.correction?.inactive.includes(e.exampleId)).map(e=>{
    const sheet=store.sheets.find(s=>s.documentId===e.documentId&&s.sourceHash===e.sourceHash&&s.modelVersion===e.modelVersion&&s.pipelineVersion===e.pipelineVersion);
    const latest=sheet?latestExample(store,sheet,e.objectId):undefined;
    const repeats=store.examples.filter(x=>x.polarity==='negative'&&x.aiPrediction===e.aiPrediction).length;
    return {example:e,superseded:latest?.exampleId!==e.exampleId,priority:(e.polarity==='negative'?100:0)+(1-(e.aiConfidence??0))*50+repeats*10+(e.humanAttributes.novelSymbol?30:0)+(e.humanAttributes.unusualGeometry||e.correctionType==='geometry_correction'?30:0)+(e.humanAttributes.crossDocumentContradiction?40:0)};
  }).filter(e=>!e.superseded).sort((a,b)=>b.priority-a.priority);
}
export function exportExamples(store: ReviewStore, validatedOnly = false): string {
  return JSON.stringify({schema:'ghx.human-feedback/1', purpose:'dataset-candidate', examples:store.examples.filter(e => !store.correction?.inactive.includes(e.exampleId)&&(!validatedOnly || e.validationStatus === 'validated'))},null,2);
}
export function validateReviewStore(store: ReviewStore): string[] {
  try {
    if (store.schemaVersion !== 1 || !Array.isArray(store.sheets) || !Array.isArray(store.examples)) return ['Invalid AI review store'];
    const bindingValid=(b:unknown)=>{if(!b||typeof b!=='object')return false;const x=b as Record<string,unknown>;return ['walls','openings','rooms'].every(k=>Array.isArray(x[k])&&(x[k] as unknown[]).every(id=>typeof id==='string'&&id.length>0));};
    if(store.correction){
      const c=store.correction,known=new Set(store.examples.map(e=>e.exampleId));
      const baselineErrors=c.baseline?validateHouseModel(c.baseline):[];
      const emptySeed=c.recovery&&c.baseline&&c.baseline.walls.length===0&&c.baseline.openings.length===0&&c.baseline.rooms.length===0&&baselineErrors.every(e=>e==='Model has no exterior walls');
      if(c.version!==1||c.baseline===undefined||(baselineErrors.length&&!emptySeed)||!c.bindings||!Object.values(c.bindings).every(bindingValid)||!c.applied||!Object.values(c.applied).every(id=>id==='original'||known.has(id))||!Array.isArray(c.inactive)||!c.inactive.every(id=>known.has(id))||![c.undo,c.redo].every(stack=>Array.isArray(stack)&&stack.every(g=>Array.isArray(g)&&g.every(id=>known.has(id))))||!Array.isArray(c.audit)||!c.audit.every(a=>['edit','undo','redo','apply','review','alignment'].includes(a.action)&&Number.isFinite(Date.parse(a.at))&&typeof a.reviewer==='string'&&Array.isArray(a.examples)))return ['Invalid correction history'];
      if(c.rights&&![c.rights.source,c.rights.license,c.rights.permission].every(v=>typeof v==='string'))return ['Invalid correction source rights'];
      if(c.snapshots&&!Object.values(c.snapshots).every(s=>s&&['walls','openings','rooms'].every(kind=>Array.isArray(s[kind as keyof typeof s])&&s[kind as keyof typeof s].every(o=>o&&typeof o.id==='string'))))return ['Invalid correction property snapshots'];
      if(c.approval&&(c.approval.status!=='reviewed'||!c.approval.reviewer||!Number.isFinite(Date.parse(c.approval.at))||typeof c.approval.revision!=='string'))return ['Invalid correction approval'];
    }
    const ids = new Set<string>();
    for (const s of store.sheets) {
      if(s.rights&&![s.rights.source,s.rights.license,s.rights.permission].every(v=>typeof v==='string'))return ['Invalid drawing source rights'];
      if(s.reconstruction){const f=s.reconstruction;if(f.documentId!==s.documentId||!f.floorId||!(Number.isFinite(f.metresPerPixel)&&f.metresPerPixel>0)||!Array.isArray(f.originM)||f.originM.length!==2||!f.originM.every(Number.isFinite)||typeof f.scaleBasis!=='string'||typeof f.scaleStatus!=='string'||!f.bindings||!Object.values(f.bindings).every(bindingValid))return ['Invalid drawing alignment'];}
      if (typeof s.sourceHash!=='string' || !/^[a-f0-9]{64}$/i.test(s.sourceHash) || typeof s.modelVersion!=='string' || !s.modelVersion || typeof s.pipelineVersion!=='string' || !s.pipelineVersion || typeof s.documentId!=='string' || !s.documentId || typeof s.sourceDocument!=='string' || !s.sourceDocument || !Number.isInteger(s.sourcePage) || s.sourcePage < 1 || !s.sourceView || s.coordinateFrame !== 'prepared-sheet-pixels' || !Number.isFinite(s.width) || !Number.isFinite(s.height) || s.width <= 0 || s.height <= 0) return ['Invalid review provenance'];
      if(s.recognitionTrace!==undefined){const errors=validateRecognitionTrace(s.recognitionTrace,s);if(errors.length)return errors;}
      const key = `${s.documentId}:${s.sourceHash}:${s.modelVersion}:${s.pipelineVersion}`;
      if (ids.has(key) || new Set(s.objects.map(o=>o.id)).size !== s.objects.length) return ['Duplicate review source or object ID'];
      ids.add(key);
      if (s.objects.some(o => typeof o.id!=='string' || !o.id || typeof o.label!=='string' || !o.label || !o.attributes || typeof o.attributes!=='object' || Array.isArray(o.attributes) || !validGeometry(o.geometry,s) || (o.confidence !== null && (!Number.isFinite(o.confidence) || o.confidence < 0 || o.confidence > 1)))) return ['Invalid detection'];
    }
    if (new Set(store.examples.map(e=>e.exampleId)).size !== store.examples.length) return ['Duplicate feedback ID'];
    for (const e of store.examples) {
      const s = store.sheets.find(s=>s.documentId===e.documentId && s.sourceHash===e.sourceHash && s.modelVersion===e.modelVersion && s.pipelineVersion===e.pipelineVersion);
      if (!s || !e.reviewer || !e.objectId || !e.exampleId || !Number.isFinite(Date.parse(e.timestamp)) || !validGeometry(e.sourceGeometry,s) || !validGeometry(e.humanGeometry,s) || (e.humanLabel !== null && !REVIEW_CLASSES.includes(e.humanLabel)) || !['pending','validated','rejected'].includes(e.validationStatus)) return ['Invalid training example'];
      if(e.sourceDocument!==s.sourceDocument || e.sourcePage!==s.sourcePage || e.sourceView!==s.sourceView || e.coordinateFrame!==s.coordinateFrame || e.sourceImageRef!==reviewAssetId(s)) return ['Training provenance was changed'];
      if(!['acceptance','correction','manual_addition','false_positive','attribute_correction','geometry_correction','uncertain'].includes(e.correctionType) || !['positive','negative','ambiguous'].includes(e.polarity) || typeof e.humanCreated!=='boolean' || !e.humanAttributes || Array.isArray(e.humanAttributes) || typeof e.humanAttributes!=='object' || (e.symbolId===null?e.symbolVersion!==null:!e.symbolId || !Number.isInteger(e.symbolVersion) || e.symbolVersion!<1)) return ['Invalid training example'];
      const o=s.objects.find(o=>o.id===e.objectId);
      const expectedPolarity=e.correctionType==='uncertain'?'ambiguous':e.correctionType==='false_positive'||(o&&e.humanLabel!==o.label)?'negative':'positive';
      if(e.polarity!==expectedPolarity || (['uncertain','false_positive'].includes(e.correctionType)?e.humanLabel!==null:e.humanLabel===null) || (e.correctionType==='manual_addition'&&!e.humanCreated)) return ['Invalid feedback semantics'];
      if (e.humanCreated ? e.aiPrediction !== null || e.aiConfidence!==null || !!o : !o || e.aiPrediction !== o.label || e.aiConfidence !== o.confidence || JSON.stringify(e.aiAttributes)!==JSON.stringify(o.attributes) || JSON.stringify(e.sourceGeometry)!==JSON.stringify(o.geometry)) return ['Original prediction was changed'];
    }
    return [];
  } catch { return ['Invalid AI review store']; }
}
