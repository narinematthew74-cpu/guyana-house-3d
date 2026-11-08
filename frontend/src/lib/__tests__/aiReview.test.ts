import {describe,expect,it} from 'vitest';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {activeLearningQueue,exportExamples,latestExample,mergeReviewStores,persistentReview,reviewObject,reviewQueue,validateReviewStore,type ReviewSheet,type ReviewStore,type ReviewClass} from '../aiReview';
import {EMPTY_SYMBOL_LIBRARY,lookupSymbol,saveSymbol,validateSymbolLibrary,type SymbolRecord} from '../symbolLibrary';
import {LocalProjectRepository,MemoryStore} from '../projectRepository';
import {readProjectDocument} from '../projectDocument';
import realDetections from './fixtures/ai/real-detections.json';

const sheet:ReviewSheet={documentId:'plan-L0',sourceDocument:'drawing.png',sourceHash:'a'.repeat(64),sourcePage:1,sourceView:'L0',coordinateFrame:'prepared-sheet-pixels',width:500,height:500,modelVersion:'model-1',pipelineVersion:'pipeline-1',objects:[
  {id:'window-1',label:'window',confidence:.71,geometry:{type:'box',points:[[10,10],[80,20]]},attributes:{}},
  {id:'wall-1',label:'wall',confidence:.9,geometry:{type:'polygon',points:[[0,0],[100,0],[100,5],[0,5]]},attributes:{}},
  {id:'room-1',label:'room',confidence:.8,geometry:{type:'polygon',points:[[20,20],[100,20],[100,100],[20,100]]},attributes:{roomType:'unknown'}},
  {id:'door-1',label:'door',confidence:.8,geometry:{type:'box',points:[[110,10],[140,40]]},attributes:{}},
]};
const base=():ReviewStore=>({schemaVersion:1,sheets:[structuredClone(sheet)],examples:[]});
const input=(requestId='r1')=>({reviewer:'reviewer-1',requestId,timestamp:'2026-10-07T12:00:00Z'});
describe('human review foundation',()=>{
  it('preserves original evidence when repeat inference changes its predictions',()=>{
    const previous=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});
    const incoming=base();incoming.sheets[0].objects[0].label='door';incoming.sheets[0].objects[0].confidence=.1;incoming.sheets[0].objects[0].geometry.points[1]=[90,30];
    const merged=mergeReviewStores(incoming,previous);
    expect(merged.sheets[0].objects[0]).toEqual(sheet.objects[0]);
    expect(merged.examples).toEqual(previous.examples);expect(validateReviewStore(merged)).toEqual([]);
  });
  it('orders replaced sources first and preserves their isolated review histories',()=>{
    const previous=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});
    const incoming=base();incoming.sheets[0].sourceHash='b'.repeat(64);
    const merged=mergeReviewStores(incoming,previous);
    expect(merged.sheets).toHaveLength(2);expect(merged.sheets[0].sourceHash).toBe('b'.repeat(64));
    expect(latestExample(merged,merged.sheets[0],'window-1')).toBeUndefined();expect(validateReviewStore(merged)).toEqual([]);
  });
  it('reviews actual unmodified importer detections and preserves native confidence',()=>{
    const s=structuredClone(realDetections) as unknown as ReviewStore;
    expect(validateReviewStore(s)).toEqual([]);
    const native=s.sheets[0].objects.find(o=>o.label==='window')!;
    const next=reviewObject(s,s.sheets[0],native.id,'correct',{...input(),label:'wall'});
    expect(next.examples[0].aiConfidence).toBe(native.confidence);
    expect(next.examples[0].sourceGeometry).toEqual(native.geometry);
    expect(next.examples[0].sourceHash).toBe(s.sheets[0].sourceHash);
    expect(validateReviewStore(next)).toEqual([]);
  });
  it('uses canonical detections instead of caller-modified originals',()=>{
    const caller=structuredClone(sheet);caller.objects[0].label='door';caller.objects[0].confidence=.1;
    const s=reviewObject(base(),caller,'window-1','correct',{...input(),label:'wall'});
    expect(s.examples[0]).toMatchObject({aiPrediction:'window',aiConfidence:.71});
  });
  it('rejects a self-crossing polygon even when its signed area is nonzero',()=>{
    expect(()=>reviewObject(base(),sheet,'window-1','correct',{...input(),geometry:{type:'polygon',points:[[0,0],[30,30],[30,0],[10,20]]}})).toThrow();
  });
  it.each(['sourceDocument','sourcePage','sourceView','coordinateFrame','sourceImageRef','aiAttributes'] as const)('rejects tampered %s on reload',key=>{
    const s=reviewObject(base(),sheet,'window-1','accept',input());
    Object.assign(s.examples[0],{[key]:key==='aiAttributes'?{tampered:true}:key==='sourcePage'?2:'tampered'});
    expect(validateReviewStore(s).length).toBeGreaterThan(0);
  });
  it('deduplicates manual addition retries',()=>{
    const add={...input(),label:'door' as const,geometry:{type:'box' as const,points:[[200,200],[240,240]] as [number,number][]}};
    const s=reviewObject(base(),sheet,'human-1','add',add);
    expect(reviewObject(s,sheet,'human-1','add',add)).toBe(s);
  });
  it('keeps symbol version links frozen when the library changes',()=>{
    const s=reviewObject(base(),sheet,'window-1','accept',{...input(),symbol:{symbolId:'window',version:1}});
    expect(s.examples[0]).toMatchObject({symbolId:'window',symbolVersion:1});
    const next=reviewObject(s,sheet,'window-1','correct',{...input('r2'),symbol:{symbolId:'window',version:2}});
    expect(s.examples[0].symbolVersion).toBe(1);expect(next.examples[1].symbolVersion).toBe(2);
  });
  it('selects and inspects actual detection identity, confidence and geometry',()=>{const s=base();expect(s.sheets[0].objects.find(o=>o.id==='window-1')).toMatchObject({label:'window',confidence:.71});});
  it('accepts a positive example without altering the prediction',()=>{const s=base(),before=JSON.stringify(s.sheets);const next=reviewObject(s,sheet,'window-1','accept',input());expect(next.examples[0]).toMatchObject({polarity:'positive',humanLabel:'window',aiPrediction:'window',validationStatus:'pending'});expect(JSON.stringify(next.sheets)).toBe(before);});
  it.each([['window-1','wall'],['wall-1','window']] as const)('corrects %s to %s and preserves hard negatives',(id,label)=>{const s=reviewObject(base(),sheet,id,'correct',{...input(),label});expect(s.examples[0]).toMatchObject({humanLabel:label,aiPrediction:sheet.objects.find(o=>o.id===id)!.label,polarity:'negative'});});
  it.each([['room-1','Bedroom'],['door-1','Sliding']] as const)('corrects subtype of %s',(id,subtype)=>{const s=reviewObject(base(),sheet,id,'correct',{...input(),attributes:{subtype}});expect(s.examples[0].humanAttributes.subtype).toBe(subtype);expect(s.examples[0].correctionType).toBe('attribute_correction');});
  it('deletes a false positive while retaining its source',()=>{const s=reviewObject(base(),sheet,'window-1','delete',input());expect(s.examples[0]).toMatchObject({humanLabel:null,aiPrediction:'window',polarity:'negative',correctionType:'false_positive'});expect(s.sheets[0].objects).toHaveLength(4);});
  it('saves uncertainty as ambiguous, never validated',()=>{expect(reviewObject(base(),sheet,'window-1','uncertain',input()).examples[0]).toMatchObject({polarity:'ambiguous',validationStatus:'pending',humanLabel:null});});
  it.each(['door','window','stair','balcony'] as ReviewClass[])('adds missing %s as human-created',(label)=>{const s=reviewObject(base(),sheet,'human-1','add',{...input(),label,geometry:{type:'box',points:[[200,200],[240,240]]}});expect(s.examples[0]).toMatchObject({humanCreated:true,aiPrediction:null,aiConfidence:null,humanLabel:label,correctionType:'manual_addition'});expect(validateReviewStore(s)).toEqual([]);});
  it('keeps repeated corrections in order and resolves latest state',()=>{let s=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});s=reviewObject(s,sheet,'window-1','correct',{...input('r2'),label:'door'});expect(s.examples).toHaveLength(2);expect(latestExample(s,sheet,'window-1')?.humanLabel).toBe('door');expect(s.examples.every(e=>e.aiPrediction==='window')).toBe(true);expect(activeLearningQueue(s)).toHaveLength(1);});
  it('deduplicates retries and rejects request ID collisions',()=>{const s=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});expect(reviewObject(s,sheet,'window-1','correct',{...input(),label:'wall'})).toBe(s);expect(()=>reviewObject(s,sheet,'wall-1','accept',input())).toThrow();});
  it.each([null,{type:'box',points:[[1,1],[1,1]]},{type:'box',points:[[-1,0],[4,4]]},{type:'polygon',points:[[0,0],[1,1],[2,2]]},{type:'box',points:[[1,1],[Infinity,3]]}])('rejects invalid geometry %j',geometry=>{expect(()=>reviewObject(base(),sheet,'window-1','correct',{...input(),geometry:geometry as never})).toThrow();});
  it('isolates replaced sources, models, pipelines and floors',()=>{const s=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});for(const patch of [{sourceHash:'b'.repeat(64)},{modelVersion:'model-2'},{pipelineVersion:'pipeline-2'},{documentId:'plan-L1',sourceView:'L1'}])expect(latestExample(s,{...sheet,...patch},'window-1')).toBeUndefined();});
  it('keeps mandatory provenance and immutable original geometry',()=>{const s=reviewObject(base(),sheet,'window-1','correct',{...input(),geometry:{type:'box',points:[[10,10],[85,25]]}});expect(s.examples[0]).toMatchObject({sourceHash:sheet.sourceHash,sourceDocument:'drawing.png',documentId:'plan-L0',sourcePage:1,sourceView:'L0',objectId:'window-1',modelVersion:'model-1',pipelineVersion:'pipeline-1',correctionType:'geometry_correction'});s.examples[0].humanGeometry.points[0][0]=99;expect(sheet.objects[0].geometry.points[0][0]).toBe(10);});
  it('queues low-confidence detections then removes reviewed items',()=>{expect(reviewQueue(base(),sheet)[0].objectId).toBe('window-1');const s=reviewObject(base(),sheet,'window-1','accept',input());expect(reviewQueue(s,sheet).some(q=>q.objectId==='window-1')).toBe(false);});
  it('exports pending examples separately from validated dataset candidates',()=>{const s=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});expect(JSON.parse(exportExamples(s)).examples).toHaveLength(1);expect(JSON.parse(exportExamples(s,true)).examples).toHaveLength(0);});
  it('rejects tampered original predictions on reload',()=>{const s=reviewObject(base(),sheet,'window-1','accept',input());s.examples[0].aiPrediction='door';expect(validateReviewStore(s)).toEqual(['Original prediction was changed']);});
  it('persists corrections through the real project repository and canonical plan fixture',async()=>{
    const fixture=fileURLToPath(new URL('../../../../ai/tests/fixtures/expected/two-storey.project.json',import.meta.url));
    const project=readProjectDocument(JSON.parse(readFileSync(fixture,'utf8'))).project;
    const houseBefore=JSON.stringify(project.house);const storage=new MemoryStore();
    const s=reviewObject(base(),sheet,'window-1','correct',{...input(),label:'wall'});
    await new LocalProjectRepository(storage).save({...project,aiReview:persistentReview(s)});
    const loaded=await new LocalProjectRepository(storage).load(project.id);
    expect(loaded.project.aiReview).toEqual(s);expect(JSON.stringify(loaded.project.house)).toBe(houseBefore);
    expect(loaded.project.house.upperFloors).toHaveLength(1);
  });
});
const symbol:SymbolRecord={symbolId:'door-single',name:'Single hinged',category:'Doors',pack:'Generic Architectural',subtype:'Single hinged',aliases:['hinged door'],visualExamples:[],geometryPatterns:[],contextHints:[],negativeExamples:[],provenance:{reviewer:'reviewer',source:'verified drawing',verified:true},version:1};
describe('versioned symbol library',()=>{
  it('starts with extensible packs and no invented regional examples',()=>{expect(EMPTY_SYMBOL_LIBRARY.packs).toContain('Guyana Residential');expect(EMPTY_SYMBOL_LIBRARY.symbols).toEqual([]);});
  it('creates unknown symbols and looks up names and aliases',()=>{const l=saveSymbol(EMPTY_SYMBOL_LIBRARY,symbol);expect(lookupSymbol(l,'hinged door')?.symbolId).toBe(symbol.symbolId);});
  it('preserves old versions and increments new versions',()=>{let l=saveSymbol(EMPTY_SYMBOL_LIBRARY,symbol);l=saveSymbol(l,{...symbol,version:2,name:'Revised door'});expect(lookupSymbol(l,symbol.symbolId)?.version).toBe(2);expect(lookupSymbol(l,symbol.symbolId,1)?.name).toBe('Single hinged');expect(validateSymbolLibrary(l)).toEqual([]);expect(()=>saveSymbol(l,symbol)).toThrow();});
  it('requires verified provenance for Guyana pack',()=>{expect(()=>saveSymbol(EMPTY_SYMBOL_LIBRARY,{...symbol,pack:'Guyana Residential',provenance:{...symbol.provenance,verified:false}})).toThrow();});
  it('supports varied visual examples and rejects crops without provenance',()=>{const a={sourceHash:'sha',sourceDocument:'a.png',sourcePage:1,sourceView:'L0',crop:'crop-a.png',verified:true};const l=saveSymbol(EMPTY_SYMBOL_LIBRARY,{...symbol,visualExamples:[a,{...a,sourceDocument:'b.png',crop:'crop-b.png'}]});expect(l.symbols[0].visualExamples).toHaveLength(2);expect(()=>saveSymbol(EMPTY_SYMBOL_LIBRARY,{...symbol,visualExamples:[{...a,sourceHash:''}]})).toThrow();});
});
