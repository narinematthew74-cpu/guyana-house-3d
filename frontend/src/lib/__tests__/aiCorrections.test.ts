import {describe,it,expect} from 'vitest';
import {appliedCorrections,approveCorrections,beginCorrectionRecovery,correctObject,correctionHistory,effectiveObjects,exportCorrections,initializeCorrections,moveGeometry,objectKey,prepareCorrectionImport,previewCorrections,resizeGeometry,sheetKey,snapWallEnds} from '../aiCorrections';
import {persistentReview,validateReviewStore,type ReviewStore,type ReviewSheet,type ReviewGeometry} from '../aiReview';
import type {HouseModel,Wall} from '../houseModel';
import {createProjectDocument,readProjectDocument,serializeProjectDocument} from '../projectDocument';
import {createNewProject} from '../projectFactory';
import {sampleProject} from '../../data/sampleProject';

const house=():HouseModel=>({schemaVersion:1,id:'correction-house',name:'Test house',units:'meters',defaults:{wallHeight:3,wallThickness:.2},
  walls:[{id:'w1',start:[1,1],end:[11,1],exterior:true,height:3.2},{id:'w2',start:[11,1],end:[11,11],exterior:true},{id:'w3',start:[11,11],end:[1,11],exterior:true},{id:'w4',start:[1,11],end:[1,1],exterior:true}],
  openings:[{id:'d1',type:'door',wallId:'w1',offset:4,width:1,height:2.2,swing:-1},{id:'win1',type:'window',wallId:'w3',offset:4,width:1,height:1.1,sillHeight:1}],
  rooms:[{id:'r1',name:'Custom room',polygon:[[1,1],[11,1],[11,11],[1,11]]}],roof:{type:'gable',pitchDeg:31,overhang:.7,ridgeAxis:'x'},columns:[{id:'manual-column',position:[5,5],size:.3,height:3}]});
const sheet=():ReviewSheet=>({documentId:'plan-L0',sourceDocument:'permissioned-generated.png',sourceHash:'a'.repeat(64),sourcePage:1,sourceView:'L0',coordinateFrame:'prepared-sheet-pixels',width:200,height:200,modelVersion:'unchanged-model',pipelineVersion:'review/1',image:'data:image/png;base64,aGVsbG8=',originalImage:'data:image/jpeg;base64,b3JpZ2luYWw=',
  objects:[...house().walls.map((w,i)=>({id:`wall-${i+1}`,label:'wall',confidence:.9,geometry:{type:'polyline' as const,points:w.start.map((_,i)=>i===0?w.start.map(n=>n*10):w.end.map(n=>n*10)) as [number,number][]},attributes:{}})),
    {id:'door-1',label:'door',confidence:.7,geometry:{type:'box',points:[[45,9],[55,11]]},attributes:{}},
    {id:'window-1',label:'window',confidence:.8,geometry:{type:'box',points:[[65,109],[75,111]]},attributes:{}},
    {id:'room-1',label:'room',confidence:.9,geometry:{type:'polygon',points:[[10,10],[110,10],[110,110],[10,110]]},attributes:{}}],
  reconstruction:{documentId:'plan-L0',floorId:'ground',metresPerPixel:.1,originM:[0,0],scaleStatus:'confirmed',scaleBasis:'test dimension',bindings:{'wall-1':{walls:['w1'],openings:[],rooms:[]},'wall-2':{walls:['w2'],openings:[],rooms:[]},'wall-3':{walls:['w3'],openings:[],rooms:[]},'wall-4':{walls:['w4'],openings:[],rooms:[]},'door-1':{walls:[],openings:['d1'],rooms:[]},'window-1':{walls:[],openings:['win1'],rooms:[]},'room-1':{walls:[],openings:[],rooms:['r1']}}}});
const base=():ReviewStore=>({schemaVersion:1,sheets:[sheet()],examples:[]});
let counter=0;
const input=(extra:object={})=>({reviewer:'Reviewer',requestId:`event-${++counter}`,timestamp:'2026-10-21T20:00:00Z',...extra});
const edit=(s:ReviewStore,id:string,g?:ReviewGeometry,action:'correct'|'delete'|'add'='correct',extra:object={})=>correctObject(s,house(),s.sheets[0],id,action,input({...extra,...g?{geometry:g}:{}}));

describe('deterministic floor-plan corrections',()=>{
  it('reconstructs a failed initial import only from explicit source geometry and accepted defaults',()=>{
    const s=base();for(const o of s.sheets[0].objects)if(o.label==='wall')o.attributes.exterior=true;
    const recovery=beginCorrectionRecovery(s,'2026-10-21T20:00:00Z');
    expect(recovery.house.walls).toEqual([]);expect(validateReviewStore(persistentReview(recovery.store))).toEqual([]);
    const p=previewCorrections(recovery.store,recovery.house);expect(p.issues.filter(i=>i.severity==='error')).toEqual([]);
    expect(p.house!.walls).toHaveLength(4);expect(p.house!.openings).toHaveLength(2);expect(p.house!.rooms).toHaveLength(1);
    expect(p.store.sheets[0].objects).toEqual(s.sheets[0].objects);
    expect(previewCorrections(appliedCorrections(p),p.house!).house).toEqual(p.house);
    const moved=correctObject(appliedCorrections(p),p.house!,s.sheets[0],'wall-2','correct',input({geometry:moveGeometry(s.sheets[0].objects[1].geometry,-5,0)}));
    const m=previewCorrections(moved,p.house!);expect(m.house).not.toBeNull();
    const undo=previewCorrections(correctionHistory(appliedCorrections(m),'undo'),m.house!);expect(undo.house).toEqual(p.house);
  });
  it('retains failed recovery without inventing outside walls or scale',()=>{
    const s=base(),recovery=beginCorrectionRecovery(s);expect(previewCorrections(recovery.store,recovery.house).house).toBeNull();
    expect(recovery.store.sheets[0].objects).toEqual(s.sheets[0].objects);
    delete s.sheets[0].reconstruction;expect(()=>beginCorrectionRecovery(s)).toThrow('confirmed scale');
  });
  it('recovers a newly imported drawing while retaining previous source correction history',()=>{
    const previous=edit(base(),'window-1',undefined,'correct',{label:'door'}),incoming=base();incoming.sheets[0].sourceHash='b'.repeat(64);
    for(const object of incoming.sheets[0].objects)if(object.label==='wall')object.attributes.exterior=true;
    const prepared=prepareCorrectionImport(incoming,null,previous,house()),recovery=beginCorrectionRecovery(prepared.store),p=previewCorrections(recovery.store,recovery.house);
    expect(p.house).not.toBeNull();expect(p.house!.openings.some(o=>o.type==='window')).toBe(true);
    expect(p.store.examples).toEqual(previous.examples);expect(p.store.sheets).toHaveLength(2);
  });
  it('moves a wall and its known opening as one undo group, preserving the original evidence',()=>{
    const s=base(),g=moveGeometry(s.sheets[0].objects[0].geometry,0,10),next=edit(s,'wall-1',g);
    expect(next.examples).toHaveLength(2);expect(next.correction?.undo[0]).toHaveLength(2);
    expect(next.sheets[0].objects).toEqual(s.sheets[0].objects);
    const p=previewCorrections(next,house());expect(p.issues.filter(i=>i.severity==='error')).toEqual([]);
    expect(p.house!.walls.find(w=>w.id==='w1')).toMatchObject({start:[1,2],end:[11,2],height:3.2});
    expect(p.house!.openings.find(o=>o.id==='d1')).toMatchObject({wallId:'w1',offset:4,height:2.2,swing:-1});
    expect(effectiveObjects(next,next.sheets[0]).find(o=>o.id==='door-1')!.geometry.points[0][1]).toBe(19);
    expect(p.house!.roof).toEqual(house().roof);expect(p.house!.columns).toEqual(house().columns);
  });
  it('undo/redo restores exact original geometry and stable ids after a 3D update',()=>{
    const s=edit(base(),'wall-1',moveGeometry(sheet().objects[0].geometry,0,10)),p=previewCorrections(s,house());
    const applied=appliedCorrections(p),undo=correctionHistory(applied,'undo');
    const restored=previewCorrections(undo,p.house!);expect(restored.house!.walls.find(w=>w.id==='w1')).toEqual(house().walls[0]);
    expect(restored.house!.openings.find(o=>o.id==='d1')).toEqual(house().openings[0]);
    const redo=previewCorrections(correctionHistory(appliedCorrections(restored),'redo'),restored.house!);
    expect(redo.house!.walls).toEqual(p.house!.walls);expect(undo.examples).toHaveLength(2);
  });
  it('deletes a false detection without removing unrelated manual geometry',()=>{
    const p=previewCorrections(edit(base(),'window-1',undefined,'delete'),house());
    expect(p.house!.openings.map(o=>o.id)).toEqual(['d1']);expect(p.house!.walls).toEqual(house().walls);expect(p.house!.columns).toEqual(house().columns);
  });
  it('does not silently delete doors when their wall is deleted, and recovers with undo',()=>{
    const s=edit(base(),'wall-1',undefined,'delete'),p=previewCorrections(s,house());
    expect(p.house).toBeNull();expect(p.issues.some(i=>i.message.includes('unknown wall'))).toBe(true);
    expect(previewCorrections(correctionHistory(s,'undo'),house()).house).not.toBeNull();
    expect(house().openings).toHaveLength(2);
  });
  it('adds a room with deterministic ids and retains it through repeated previews',()=>{
    const s=edit(base(),'human-room',{type:'polygon',points:[[20,20],[40,20],[40,40],[20,40]]},'add',{label:'room'});
    const a=previewCorrections(s,house()),b=previewCorrections(s,house());expect(a.house).toEqual(b.house);expect(a.house!.rooms).toHaveLength(2);
    const applied=appliedCorrections(a);expect(previewCorrections(applied,a.house!).house).toEqual(a.house);
  });
  it('reclassifies a window as a door and can restore the original stable id',()=>{
    const s=edit(base(),'window-1',undefined,'correct',{label:'door'}),p=previewCorrections(s,house());
    expect(p.house!.openings.find(o=>o.id==='win1')).toMatchObject({type:'door',sillHeight:0,height:2.1});
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.openings.find(o=>o.id==='win1')).toEqual(house().openings[1]);
  });
  it('reclassifies between wall and room without losing original bindings during undo',()=>{
    const s=edit(base(),'room-1',{type:'polygon',points:[[20,20],[70,20],[70,22],[20,22]]},'correct',{label:'wall'}),p=previewCorrections(s,house());expect(p.house).not.toBeNull();
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.rooms).toEqual(house().rooms);
  });
  it('blocks unsupported classes rather than silently discarding corrected geometry',()=>{
    const s=edit(base(),'room-1',undefined,'correct',{label:'column'}),p=previewCorrections(s,house());expect(p.house).toBeNull();expect(s.examples[0].humanLabel).toBe('column');
  });
  it('requires a valid, unambiguous supporting wall',()=>{
    const s=edit(base(),'door-1',{type:'box',points:[[40,40],[50,42]]}),p=previewCorrections(s,house());expect(p.house).toBeNull();expect(p.issues.some(i=>i.message.includes('supporting wall'))).toBe(true);
  });
  it('validates opening width and overlapping openings',()=>{
    const wide=edit(base(),'door-1',{type:'box',points:[[0,9],[120,11]]});expect(previewCorrections(wide,house()).house).toBeNull();
    const duplicate=edit(base(),'new-door',sheet().objects.find(o=>o.id==='door-1')!.geometry,'add',{label:'door',attributes:{wallObjectId:'wall-1'}});
    expect(previewCorrections(duplicate,house()).issues.some(i=>i.message.includes('overlap'))).toBe(true);
  });
  it('projects opening width and offset along a diagonal supporting wall',()=>{
    const h=house();h.walls[0]={...h.walls[0],start:[1,1],end:[11,11]};h.openings=[];
    const s=base();s.sheets[0].objects[0].geometry={type:'polyline',points:[[10,10],[110,110]]};
    const next=correctObject(s,h,s.sheets[0],'new-opening','add',input({label:'window',geometry:{type:'polygon',points:[[48,46],[54,52],[52,54],[46,48]]},attributes:{wallObjectId:'wall-1'}}));
    const p=previewCorrections(next,h);expect(p.house).not.toBeNull();expect(p.house!.openings.at(-1)!.width).toBeCloseTo(Math.sqrt(72)/10,5);
  });
  it('detects disconnected endpoints and explicit snap closes a nearby gap',()=>{
    const s=edit(base(),'wall-1',{type:'polyline',points:[[15,10],[110,10]]});expect(previewCorrections(s,house()).issues.some(i=>i.message.includes('disconnected'))).toBe(true);
    expect(snapWallEnds(s,s.sheets[0],'wall-1').points[0]).toEqual([10,10]);
  });
  it('rejects self-intersecting rooms without changing saved evidence',()=>{
    const s=base();expect(()=>edit(s,'room-1',{type:'polygon',points:[[10,10],[100,100],[100,10],[10,100]]})).toThrow();expect(s.examples).toEqual([]);
  });
  it('detects duplicate walls',()=>{
    const s=edit(base(),'new-wall',sheet().objects[0].geometry,'add',{label:'wall'}),p=previewCorrections(s,house());expect(p.house).toBeNull();expect(p.issues.some(i=>i.message.includes('duplicates'))).toBe(true);
  });
  it('requires scale and an explicit link for legacy detections',()=>{
    const s=base();delete s.sheets[0].reconstruction;const next=edit(s,'room-1',moveGeometry(sheet().objects.at(-1)!.geometry,1,1));
    expect(previewCorrections(next,house()).issues.some(i=>i.message.includes('scale and alignment'))).toBe(true);
  });
  it('persists geometry, all history, undo cursor and references through project save/reload',()=>{
    const s=edit(base(),'window-1',undefined,'correct',{label:'door'}),p=previewCorrections(s,house()),store=correctionHistory(appliedCorrections(p),'undo');
    const project=createNewProject(sampleProject);project.house=p.house!;project.aiReview=persistentReview(store);
    const loaded=readProjectDocument(JSON.parse(serializeProjectDocument(createProjectDocument(project)))).project;
    expect(loaded.aiReview).toEqual(persistentReview(store));expect(loaded.aiReview!.sheets[0].originalImage).toBeUndefined();
    expect(validateReviewStore(loaded.aiReview!)).toEqual([]);
  });
  it('keeps reviewed exports explicitly out of training and invalidates approval on edits',()=>{
    let s=edit(base(),'window-1',undefined,'correct',{label:'door'});s=approveCorrections(s,'Reviewer');
    expect(JSON.parse(exportCorrections(s))).toMatchObject({trainingUse:false,reviewStatus:'reviewed'});
    s=edit(s,'window-1',undefined,'correct',{label:'window'});expect(JSON.parse(exportCorrections(s)).reviewStatus).toBe('pending');
  });
  it('does not reuse stale redo after a new edit',()=>{
    const s=correctionHistory(edit(base(),'window-1',undefined,'correct',{label:'door'}),'undo'),next=edit(s,'room-1',undefined,'correct',{attributes:{name:'Reviewed room'}});
    expect(next.correction!.redo).toEqual([]);expect(next.examples).toHaveLength(2);expect(effectiveObjects(next,next.sheets[0]).find(o=>o.id==='window-1')!.label).toBe('window');
  });
  it('supports resizing structured geometry and keeps original image references',()=>{
    const s=base(),g=resizeGeometry(s.sheets[0].objects.at(-1)!.geometry,20,20,70,60),next=edit(s,'room-1',g);
    expect(g.points[2]).toEqual([90,80]);expect(next.sheets[0].image).toBe(s.sheets[0].image);expect(next.sheets[0].originalImage).toBe(s.sheets[0].originalImage);
  });
  it('preserves another floor and manual walls that have no detection binding',()=>{
    const h=house(),manual:Wall={id:'manual-wall',start:[4,4],end:[4,7],exterior:false};h.walls.push(manual);h.upperFloors=[{id:'first',name:'First',elevation:3.2,walls:[{id:'upper-w',start:[1,1],end:[11,1],exterior:true}],rooms:[],openings:[]}];
    const s=correctObject(base(),h,sheet(),'window-1','delete',input());const p=previewCorrections(s,h);
    expect(p.house!.upperFloors).toEqual(h.upperFloors);expect(p.house!.walls.find(w=>w.id==='manual-wall')).toEqual(manual);
  });
  it('accepting unchanged evidence preserves independently edited 3D geometry',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.rooms[0].polygon=[[2,2],[10,2],[10,10],[2,10]];h.rooms[0].name='Manually configured';
    const accepted=correctObject(s,h,s.sheets[0],'room-1','accept',input());
    expect(previewCorrections(accepted,h).house!.rooms).toEqual(h.rooms);
  });
  it('uses the frozen origin when a corrected outside wall moves',()=>{
    const s=edit(base(),'wall-4',moveGeometry(sheet().objects[3].geometry,2,0)),p=previewCorrections(s,house());
    expect(p.house!.walls.find(w=>w.id==='w4')!.start[0]).toBe(1.2);expect(p.house!.walls.find(w=>w.id==='w2')).toEqual(house().walls[1]);
  });
  it('does not straighten an unsupported wall polygon silently',()=>{
    const s=edit(base(),'human-bent-wall',{type:'polygon',points:[[20,20],[60,20],[60,40],[40,40],[40,60],[20,60]]},'add',{label:'wall'});
    const p=previewCorrections(s,house());expect(p.house).toBeNull();expect(p.issues.some(i=>i.message.includes('has not been straightened'))).toBe(true);
  });
  it('rejects partially overlapping collinear wall segments',()=>{
    const s=edit(base(),'overlap',{type:'polyline',points:[[50,10],[150,10]]},'add',{label:'wall'});
    expect(previewCorrections(s,house()).issues.some(i=>i.message.includes('overlaps'))).toBe(true);
  });
  it('reprojects linked geometry after an explicitly confirmed scale change',()=>{
    const s=initializeCorrections(base(),house());s.sheets[0].reconstruction!.metresPerPixel=.2;
    const p=previewCorrections(s,house());expect(p.house).not.toBeNull();expect(p.house!.walls.find(w=>w.id==='w1')!.start).toEqual([2,2]);expect(p.house!.openings.find(o=>o.id==='d1')!.offset).toBe(8);
  });
  it('does not reproject an inspector-edited opening when an unrelated detection is linked',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.openings[0].width=2;h.openings[0].offset=5;
    const link={walls:[],openings:[],rooms:[]};
    s.correction!.bindings[objectKey(s.sheets[0],'room-1')]=link;s.sheets[0].reconstruction!.bindings['room-1']=link;
    const p=previewCorrections(s,h);expect(p.house).not.toBeNull();expect(p.house!.openings).toEqual(h.openings);expect(p.changed).toBe(0);
    const saved=JSON.parse(JSON.stringify(persistentReview(appliedCorrections(p))));
    expect(previewCorrections(saved,p.house!).house!.openings).toEqual(h.openings);
  });
  it('does not reproject geometry after scale confirmation metadata changes alone',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.openings[0].width=2;
    s.sheets[0].reconstruction!.scaleBasis='user-confirmed manual alignment';
    const p=previewCorrections(s,h);expect(p.house).not.toBeNull();expect(p.house!.openings).toEqual(h.openings);expect(p.changed).toBe(0);
  });
  it('recognizes unchanged legacy frame hashes before a binding edit without losing inspector geometry',()=>{
    const s=initializeCorrections(base(),house()),frame=s.sheets[0].reconstruction!;
    // Existing projects stored an FNV hash of the complete frame, including bindings.
    let legacy=2166136261;for(const c of JSON.stringify(frame))legacy=Math.imul(legacy^c.charCodeAt(0),16777619);
    s.correction!.frameVersions![sheetKey(s.sheets[0])]=(legacy>>>0).toString(16);
    const loaded=JSON.parse(JSON.stringify(persistentReview(s))),h=house();h.openings[0].width=2;
    const next=initializeCorrections(loaded,h),link={walls:[],openings:[],rooms:[]};
    next.correction!.bindings[objectKey(next.sheets[0],'room-1')]=link;next.sheets[0].reconstruction!.bindings['room-1']=link;
    expect(previewCorrections(next,h).house!.openings).toEqual(h.openings);
  });
  it('still reprojects linked geometry after a genuine origin change and records the new alignment',()=>{
    const s=initializeCorrections(base(),house());s.sheets[0].reconstruction!.originM=[.5,.5];
    const p=previewCorrections(s,house());expect(p.house).not.toBeNull();expect(p.house!.walls[0].start).toEqual([.5,.5]);
    const saved=appliedCorrections(p),h=structuredClone(p.house!);h.openings[0].width=2;
    const link={walls:[],openings:[],rooms:[]};saved.correction!.bindings[objectKey(saved.sheets[0],'room-1')]=link;saved.sheets[0].reconstruction!.bindings['room-1']=link;
    expect(previewCorrections(saved,h).house!.openings).toEqual(h.openings);
  });
  it('recognizes a floor reassignment as alignment change and blocks duplicate cross-floor identities',()=>{
    const h=house();h.upperFloors=[{id:'first',name:'First',elevation:3.2,walls:[],rooms:[],openings:[]}];
    const s=initializeCorrections(base(),h);s.sheets[0].reconstruction!.floorId='first';
    const p=previewCorrections(s,h);expect(p.changed).toBeGreaterThan(0);expect(p.house).toBeNull();expect(p.issues.some(i=>i.severity==='error'&&i.message.includes('Duplicate id'))).toBe(true);
    expect(h.walls).toEqual(house().walls);expect(h.upperFloors[0].walls).toEqual([]);
  });
  it('blocks cross-house application instead of removing coincidentally named objects',()=>{
    const s=edit(base(),'window-1',undefined,'delete'),h=house();h.id='different-house';expect(previewCorrections(s,h).house).toBeNull();
  });
  it('rejects corrupt correction history on reload',()=>{
    const s=initializeCorrections(base(),house());s.correction!.undo=[['nonexistent-event']];expect(validateReviewStore(s)).toContain('Invalid correction history');
  });
  it('undoes and redoes a manual addition after save without losing its geometry',()=>{
    const s=edit(base(),'manual-room',{type:'box',points:[[20,20],[40,40]]},'add',{label:'room'}),p=previewCorrections(s,house());
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.rooms).toHaveLength(1);
    const redo=previewCorrections(correctionHistory(appliedCorrections(undo),'redo'),undo.house!);expect(redo.house!.rooms.find(r=>r.id.includes('corrected'))).toEqual(p.house!.rooms.find(r=>r.id.includes('corrected')));
  });
  it('saves a recognition draft separately from the currently applied house',()=>{
    const s=edit(base(),'window-1',undefined,'correct',{label:'door'}),p=previewCorrections(s,house());
    const project=createNewProject(sampleProject),original=structuredClone(project.house);
    project.aiDraft={house:p.house,review:persistentReview(appliedCorrections(p)),files:['permissioned-generated.png']};
    const loaded=readProjectDocument(JSON.parse(serializeProjectDocument(createProjectDocument(project)))).project;
    expect(loaded.house).toEqual(original);expect(loaded.aiDraft!.house!.openings.find(o=>o.id==='win1')!.type).toBe('door');
    expect(previewCorrections(loaded.aiDraft!.review,loaded.aiDraft!.house!).house).toEqual(p.house);
  });
  it('review approval does not mark unapplied corrections as synchronized',()=>{
    const s=edit(base(),'window-1',undefined,'correct',{label:'door'}),approved=approveCorrections(s,'Reviewer');
    expect(approved.correction!.applied).toEqual({});expect(previewCorrections(approved,house()).house!.openings.find(o=>o.id==='win1')!.type).toBe('door');
  });
  it('retains edits and undo/redo even when the initial inference produced no house',()=>{
    const s=base();delete s.sheets[0].reconstruction;
    const next=correctObject(s,undefined,s.sheets[0],'window-1','correct',input({label:'door'}));
    expect(next.correction!.baseline).toBeNull();expect(validateReviewStore(persistentReview(next))).toEqual([]);
    expect(effectiveObjects(correctionHistory(next,'undo'),s.sheets[0]).find(o=>o.id==='window-1')!.label).toBe('window');
  });
  it('exports unresolved uncertainty explicitly rather than converting it into a confirmed label',()=>{
    const s=correctObject(base(),house(),sheet(),'window-1','uncertain',input());
    expect(effectiveObjects(s,s.sheets[0]).find(o=>o.id==='window-1')!.attributes.reviewUncertain).toBe(true);
    expect(JSON.parse(exportCorrections(s)).trainingUse).toBe(false);
  });
  it('undo restores the original array order as well as opening geometry',()=>{
    const s=edit(base(),'door-1',undefined,'correct',{label:'window'}),p=previewCorrections(s,house());
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.openings).toEqual(house().openings);
  });
  it('repeating inference for the same drawing preserves saved corrections, scale and previewed house',()=>{
    const s=edit(base(),'window-1',undefined,'correct',{label:'door'}),p=previewCorrections(s,house()),applied=appliedCorrections(p);
    const next=prepareCorrectionImport(base(),house(),applied,p.house);
    expect(next.keptCorrections).toBe(true);expect(next.house).toEqual(p.house);expect(next.store.examples).toEqual(s.examples);
  });
  it('a new source keeps earlier history but does not apply it to a different drawing',()=>{
    const s=edit(base(),'window-1',undefined,'correct',{label:'door'}),incoming=base();incoming.sheets[0].sourceHash='b'.repeat(64);
    const next=prepareCorrectionImport(incoming,house(),s,house());
    expect(next.keptCorrections).toBe(false);expect(next.store.examples).toEqual(s.examples);expect(previewCorrections(next.store,house()).house!.openings).toEqual(house().openings);
  });
  it('split wall segments inherit existing custom height',()=>{
    const s=edit(base(),'wall-2',{type:'polyline',points:[[110,10],[110,60],[110,110]]});const h=house();h.walls[1].height=3.6;
    const p=previewCorrections(s,h);expect(p.house).not.toBeNull();expect(p.house!.walls.filter(w=>w.id==='w2'||w.id.startsWith('corrected')).every(w=>w.height===3.6)).toBe(true);
  });
  it('undoing a wall move preserves height and polyline thickness configured after import',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.walls[1].height=3.6;h.walls[1].thickness=.3;
    const next=correctObject(s,h,s.sheets[0],'wall-2','correct',input({geometry:moveGeometry(sheet().objects[1].geometry,-2,0)})),p=previewCorrections(next,h);
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);
    expect(undo.house!.walls[1]).toEqual(h.walls[1]);
  });
  it('undoing an opening move preserves independently configured compatible height and sill',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.openings[1].height=1.75;h.openings[1].sillHeight=.6;
    const next=correctObject(s,h,s.sheets[0],'window-1','correct',input({geometry:moveGeometry(sheet().objects[5].geometry,-5,0)})),p=previewCorrections(next,h);
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.openings[1]).toEqual(h.openings[1]);
  });
  it('undoing a room boundary change preserves an independently configured room name',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.rooms[0].name='Manual name after import';
    const next=correctObject(s,h,s.sheets[0],'room-1','correct',input({geometry:moveGeometry(sheet().objects[6].geometry,1,1)})),p=previewCorrections(next,h);
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.rooms).toEqual(h.rooms);
  });
  it('restores independent 3D properties after deletion and project reload',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.walls[1].height=3.6;h.walls[1].thickness=.3;
    const next=correctObject(s,h,s.sheets[0],'wall-2','delete',input()),p=previewCorrections(next,h);
    const saved=JSON.parse(JSON.stringify(persistentReview(appliedCorrections(p))));expect(validateReviewStore(saved)).toEqual([]);
    const undo=previewCorrections(correctionHistory(saved,'undo'),p.house!);expect(undo.house!.walls[1]).toEqual(h.walls[1]);
  });
  it('restores original type-specific properties on undoing reclassification',()=>{
    const s=initializeCorrections(base(),house()),h=house();h.openings[1].height=1.75;h.openings[1].sillHeight=.6;
    const next=correctObject(s,h,s.sheets[0],'window-1','correct',input({label:'door'})),p=previewCorrections(next,h);
    const undo=previewCorrections(correctionHistory(appliedCorrections(p),'undo'),p.house!);expect(undo.house!.openings[1]).toEqual(h.openings[1]);
  });
});
