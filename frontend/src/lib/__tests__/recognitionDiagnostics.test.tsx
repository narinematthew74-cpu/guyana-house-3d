import {describe,expect,it} from 'vitest';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {readFileSync} from 'node:fs';
import {RecognitionDiagnostics} from '../../components/RecognitionDiagnostics';
import {mergeReviewStores,persistentReview,validateRecognitionTrace,validateReviewStore,type RecognitionTrace,type ReviewSheet,type ReviewStore} from '../aiReview';
import {LocalProjectRepository,MemoryStore} from '../projectRepository';
import {readProjectDocument} from '../projectDocument';

function trace():RecognitionTrace{return {
  schemaVersion:'ghai.recognition-trace/1',coordinateFrame:'prepared-sheet-pixels',sourceCoordinateFrame:'exif-oriented-source-pixels',
  sourceSize:[1000,1000],preparedSize:[500,500],sourceToPrepared:[[.5,0,0],[0,.5,0],[0,0,1]],
  processedBounds:[50,20,450,480],processedSourcePolygon:[[100,40],[900,40],[900,960],[100,960]],sourceAreaFraction:.736,
  counts:{rawComponents:3,afterMorphology:3,afterClosure:2,extracted:2,normalized:2,reconstructed:1},
  candidates:[{id:'candidate-small',sourceObjectId:'room-small',stage:'reconstruction',status:'excluded',reason:'below-reconstruction-area-limit',geometry:{type:'polygon',points:[[60,30],[70,30],[70,40],[60,40]]},geometryBasis:'extracted-polygon',houseRoomIds:[]}],
  omittedCandidates:2,notes:['Synthetic diagnostic fixture; region coverage does not measure recognition completeness.'],
};}
function sheet(withTrace=true):ReviewSheet{return {
  documentId:'diagnostic-L0',sourceDocument:'diagnostic.png',sourceHash:'a'.repeat(64),sourcePage:1,sourceView:'L0',
  coordinateFrame:'prepared-sheet-pixels',width:500,height:500,modelVersion:'model-1',pipelineVersion:'pipeline-1',
  objects:[{id:'room-small',label:'room',confidence:null,geometry:{type:'polygon',points:[[60,30],[70,30],[70,40],[60,40]]},attributes:{}}],
  ...(withTrace?{recognitionTrace:trace()}:{}),
};}
const store=(s=sheet()):ReviewStore=>({schemaVersion:1,sheets:[s],examples:[]});

describe('recognition diagnostics contract',()=>{
  it('accepts the Python-generated shared transport fixture without changing its evidence',()=>{
    const generated=JSON.parse(readFileSync(new URL('../../../../ai/tests/fixtures/recognition-trace.v1.json',import.meta.url),'utf8')) as RecognitionTrace;
    const before=JSON.stringify(generated),s=sheet();s.height=400;s.recognitionTrace=generated;
    expect(validateRecognitionTrace(generated,s)).toEqual([]);
    expect(validateReviewStore(store(s))).toEqual([]);
    expect(generated.counts).toMatchObject({extracted:3,normalized:3,reconstructed:1});
    expect(generated.candidates.filter(c=>c.status==='excluded').map(c=>c.sourceObjectId)).toEqual(['small1','small2']);
    expect(JSON.stringify(generated)).toBe(before);
  });
  it('keeps old review stores valid and accepts bounded optional evidence',()=>{
    expect(validateReviewStore(store(sheet(false)))).toEqual([]);
    expect(validateReviewStore(store())).toEqual([]);
  });
  it('allows explicitly unavailable original registration and earlier stage counts',()=>{
    const d=trace();Object.assign(d,{sourceSize:null,sourceToPrepared:null,processedSourcePolygon:null,sourceAreaFraction:null});
    Object.assign(d.counts,{rawComponents:null,afterMorphology:null,afterClosure:null,normalized:null,reconstructed:null});
    expect(validateRecognitionTrace(d,sheet())).toEqual([]);
  });
  it.each([
    ['frame',(d:RecognitionTrace)=>{Object.assign(d,{coordinateFrame:'source-pixels'});}],
    ['schema',(d:RecognitionTrace)=>{Object.assign(d,{schemaVersion:'future'});}],
    ['unknown field',(d:RecognitionTrace)=>{Object.assign(d,{accuracy:1});}],
    ['prepared size',(d:RecognitionTrace)=>{d.preparedSize=[600,500];}],
    ['outside crop',(d:RecognitionTrace)=>{d.processedBounds=[0,0,501,500];}],
    ['empty crop',(d:RecognitionTrace)=>{d.processedBounds=[50,20,50,480];}],
    ['nonfinite transform',(d:RecognitionTrace)=>{d.sourceToPrepared![0][0]=Infinity;}],
    ['singular transform',(d:RecognitionTrace)=>{d.sourceToPrepared=[[0,0,0],[0,0,0],[0,0,1]];}],
    ['outside source coverage',(d:RecognitionTrace)=>{d.processedSourcePolygon![0]=[-1,40];}],
    ['coverage fraction',(d:RecognitionTrace)=>{d.sourceAreaFraction=1.1;}],
    ['negative count',(d:RecognitionTrace)=>{d.counts.extracted=-1;}],
    ['fractional count',(d:RecognitionTrace)=>{d.counts.normalized=1.5;}],
    ['missing count',(d:RecognitionTrace)=>{delete (d.counts as Partial<typeof d.counts>).afterClosure;}],
    ['duplicate candidate',(d:RecognitionTrace)=>{d.candidates.push(structuredClone(d.candidates[0]));}],
    ['candidate count cap',(d:RecognitionTrace)=>{d.candidates=Array.from({length:129},(_,i)=>({...d.candidates[0],id:`c-${i}`}));}],
    ['outside candidate',(d:RecognitionTrace)=>{d.candidates[0].geometry.points[0]=[501,30];}],
    ['invalid candidate polygon',(d:RecognitionTrace)=>{d.candidates[0].geometry.points=[[0,0],[20,20],[20,0],[0,20]];}],
    ['candidate vertex cap',(d:RecognitionTrace)=>{d.candidates[0].geometry.points=Array.from({length:97},(_,i)=>[100+Math.cos(i/97*2*Math.PI)*20,100+Math.sin(i/97*2*Math.PI)*20]);}],
    ['reason length cap',(d:RecognitionTrace)=>{d.candidates[0].reason='x'.repeat(501);}],
    ['unknown outcome',(d:RecognitionTrace)=>{Object.assign(d.candidates[0],{status:'approved'});}],
    ['note cap',(d:RecognitionTrace)=>{d.notes=Array(33).fill('note');}],
    ['negative omitted count',(d:RecognitionTrace)=>{d.omittedCandidates=-1;}],
  ])('rejects malformed %s',(_name,mutate)=>{
    const s=sheet();mutate(s.recognitionTrace!);
    expect(validateReviewStore(store(s)).length).toBeGreaterThan(0);
  });
  it('enforces its serialized byte bound before accepting extra data',()=>{
    const d=trace();d.notes=['x'.repeat(128*1024)];
    expect(validateRecognitionTrace(d)).toEqual(['Recognition diagnostics exceed the size limit']);
  });
  it('retains diagnostics while stripping transient image bytes and saving/reopening a project',async()=>{
    const project=readProjectDocument(JSON.parse(readFileSync(new URL('../../../../ai/tests/fixtures/expected/two-storey.project.json',import.meta.url),'utf8'))).project;
    const houseBefore=JSON.stringify(project.house),s=sheet();s.image='data:image/png;base64,preview';s.originalImage='data:image/png;base64,original';
    const review=persistentReview(store(s));
    expect(review.sheets[0].image).toBeUndefined();expect(review.sheets[0].originalImage).toBeUndefined();
    expect(review.sheets[0].recognitionTrace).toEqual(trace());
    const repo=new LocalProjectRepository(new MemoryStore());await repo.save({...project,aiReview:review,aiDraft:{house:null,review,files:['diagnostic.png']}});
    const loaded=(await repo.load(project.id)).project;
    expect(loaded.aiReview?.sheets[0].recognitionTrace).toEqual(trace());
    expect(loaded.aiDraft?.review.sheets[0].recognitionTrace).toEqual(trace());
    expect(JSON.stringify(loaded.house)).toBe(houseBefore);
  });
  it('keeps the trace paired to saved predictions during repeat imports',()=>{
    const previous=store(),incoming=store();incoming.sheets[0].objects[0].confidence=.9;incoming.sheets[0].recognitionTrace!.counts.reconstructed=2;
    expect(mergeReviewStores(incoming,previous).sheets[0].recognitionTrace).toEqual(previous.sheets[0].recognitionTrace);
    const legacy=store(sheet(false));
    expect(mergeReviewStores(store(),legacy).sheets[0].recognitionTrace).toEqual(trace());
    expect(mergeReviewStores(incoming,legacy).sheets[0].recognitionTrace).toBeUndefined();
    legacy.sheets[0].reconstruction={documentId:'diagnostic-L0',floorId:'ground',metresPerPixel:.01,originM:[0,0],scaleStatus:'confirmed',scaleBasis:'user-confirmed',bindings:{}};
    expect(mergeReviewStores(store(),legacy).sheets[0].recognitionTrace).toBeUndefined();
    const matching=store();matching.sheets[0].reconstruction=structuredClone(legacy.sheets[0].reconstruction);
    expect(mergeReviewStores(matching,legacy).sheets[0].recognitionTrace).toEqual(trace());
  });
});

describe('recognition diagnostics display',()=>{
  const render=(s:ReviewSheet)=>renderToStaticMarkup(createElement(RecognitionDiagnostics,{sheet:s}));
  it('states unavailable diagnostic data for old saved imports',()=>{
    expect(render(sheet(false))).toContain('Processing diagnostics are unavailable');
  });
  it('shows known counts, frame bounds, exclusions and their reasons without asserting true room totals',()=>{
    const html=render(sheet());
    expect(html).toContain('not the true number of architectural rooms');
    expect(html).toContain('Processed rectangle: (50, 20) to (450, 480)');
    expect(html).toContain('73.6% of source-sheet area');
    expect(html).toContain('Below the physical-area limit for 3D reconstruction');
    expect(html).toContain('Another 2 candidate records were omitted');
    expect(html).toContain('data-testid="diagnostic-candidate-outline"');
    expect(html).toContain('aria-pressed="true"');
  });
  it('labels component envelopes as location aids and preserves safe unknown reason text',()=>{
    const s=sheet();s.recognitionTrace!.candidates[0].geometryBasis='component-envelope';
    s.recognitionTrace!.candidates[0].reason='<script>unknown reason</script>';
    const html=render(s);
    expect(html).toContain('Component envelope: a location aid, not a room boundary.');
    expect(html).toContain('&lt;script&gt;unknown reason&lt;/script&gt;');
    expect(html).not.toContain('<script>');
  });
  it('reports unavailable values without drawing a fabricated source region',()=>{
    const s=sheet();Object.assign(s.recognitionTrace!,{sourceSize:null,sourceToPrepared:null,processedSourcePolygon:null,sourceAreaFraction:null});
    s.recognitionTrace!.counts.rawComponents=null;
    const html=render(s);expect(html).toContain('Unavailable');
    expect(html).toContain('Original-upload coverage is unavailable');
    expect(html).not.toContain('source-sheet area');
  });
});
