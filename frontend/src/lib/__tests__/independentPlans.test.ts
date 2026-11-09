/** Original reviewer-authored drawings; deterministic tests, never neural accuracy. */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import data from './independent-fixtures/independent-plans.json';
import { validateHouseModel } from '../houseModel';
import { importSvgFloorPlan } from '../floorplan/importSvg';
import { buildOpeningFills, buildWallPieces, exteriorBounds } from '../geometry';
import { planPolygonGeometry } from '../../components/meshUtils';
import { defaultSite, type ProjectModel } from '../projectModel';
import { LocalProjectRepository, MemoryStore } from '../projectRepository';
import { correctObject, initializeCorrections, objectKey, previewCorrections } from '../aiCorrections';

import { validateReviewStore } from '../aiReview';
import { independentHouse, independentReview } from './independentPlanFactory';

describe('independent upper-floor aperture contracts', () => {
  it.each(data.intervalCases)('$id agrees with independently authored interval truth', c => {
    const house = independentHouse(), floor=house.upperFloors![0];
    floor.openings=[{...c.first,id:'independent-a',wallId:'u-south'},{...c.second,id:'independent-b',wallId:'u-south'}] as typeof floor.openings;
    const issues=validateHouseModel(house);
    expect(issues.length === 0, issues.join('; ')).toBe(c.valid);
    if(c.valid) {
      const view={...house,walls:floor.walls,openings:floor.openings,rooms:floor.rooms,upperFloors:undefined};
      expect(buildWallPieces(view).every(p=>p.size.every(n=>n>0))).toBe(true);
      expect(buildOpeningFills(view).length).toBeGreaterThan(0);
    }
  });
  it('accepts both independently authored old and revised houses',()=>{
    expect(validateHouseModel(independentHouse())).toEqual([]);
    expect(validateHouseModel(independentHouse(true))).toEqual([]);
    expect(validateReviewStore(independentReview(independentHouse()))).toEqual([]);
    expect(validateReviewStore(independentReview(independentHouse(true)))).toEqual([]);
  });
});

it('imports the original three-room SVG, builds geometry and saves/reopens exact model', async()=>{
  const svg=readFileSync(new URL('./independent-fixtures/independent-import-plan.svg',import.meta.url),'utf8');
  const imported=importSvgFloorPlan(svg,{fileName:'independent-import-plan.svg',now:()=> '2026-11-09T00:00:00Z'});
  expect(imported.status,imported.errors.join('; ')).toBe('ready');
  const house=imported.house!;
  expect(house.rooms.map(r=>r.name).sort()).toEqual([...data.deterministicSvgTruth.rooms].sort());
  const b=exteriorBounds(house);
  expect([b.minX,b.minZ,b.maxX,b.maxZ]).toEqual(data.deterministicSvgTruth.exteriorBounds);
  expect(house.source?.metresPerUnit).toBe(1);
  expect(buildWallPieces(house).length).toBeGreaterThanOrEqual(6);
  for(const room of house.rooms){const geometry=planPolygonGeometry(room.polygon);expect(geometry.getAttribute('position').count).toBeGreaterThan(0);geometry.dispose();}
  const project:ProjectModel={schemaVersion:1,id:'independent-svg-project',name:'Imported synthetic plan',house,site:defaultSite(house)};
  const repo=new LocalProjectRepository(new MemoryStore());await repo.save(project);
  const reopened=await repo.load(project.id);
  expect(reopened.project.house).toEqual(house);
  expect(buildWallPieces(reopened.project.house)).toEqual(buildWallPieces(house));
});

it('C3: unrelated room binding retains an inspector-edited opening width',()=>{
  const before=independentHouse(), review=initializeCorrections(independentReview(before),before);
  const manual=structuredClone(before);manual.openings[0].width=1.65;manual.openings[0].height=2.35;
  const sheet=review.sheets[0], roomId='trace-g-living', empty={walls:[],openings:[],rooms:[]};
  review.correction!.bindings[objectKey(sheet,roomId)]=empty;
  sheet.reconstruction!.bindings[roomId]=empty;
  review.correction!.applied[objectKey(sheet,roomId)]='alignment-link-edit';
  const requestedPolygon:[number,number][]=[[5.5,.3],[13.5,.3],[13.5,5.5],[10.5,5.5],[10.5,8.5],[5.5,8.5]];
  const corrected=correctObject(review,manual,sheet,roomId,'correct',{reviewer:'Independent reviewer',requestId:'independent-room-edit',timestamp:'2026-11-09T00:00:00Z',geometry:{type:'polygon',points:requestedPolygon.map(p=>p.map(n=>n/.025)) as [number,number][]},attributes:{name:'Requested independent room'}});
  const p=previewCorrections(corrected,manual);
  expect(p.changed).toBeGreaterThan(0);
  expect(p.house?.rooms.find(r=>r.name==='Requested independent room')?.polygon).toEqual(requestedPolygon);
  expect(p.house?.rooms.length).toBe(manual.rooms.length+1);
  expect(p.issues.filter(i=>i.severity==='error')).toEqual([]);
  expect(p.house?.openings).toEqual(manual.openings);
  expect(p.house?.upperFloors).toEqual(manual.upperFloors);
});

it('accepts actual Python oracle trace and retains its exclusions through save/reopen',async()=>{
  const payload=JSON.parse(readFileSync(new URL('./independent-fixtures/independent-recognition-trace.json',import.meta.url),'utf8'));
  expect(validateReviewStore(payload.review)).toEqual([]);
  const trace=payload.review.sheets[0].recognitionTrace;
  expect(trace.counts).toMatchObject({extracted:4,normalized:4,reconstructed:3});
  expect(trace.candidates.find((c:{sourceObjectId:string})=>c.sourceObjectId==='cleaner-cubby')).toMatchObject({status:'excluded',reason:'below-reconstruction-area-limit',houseRoomIds:[]});
  const project:ProjectModel={schemaVersion:1,id:'independent-oracle-project',name:'Oracle trace roundtrip',house:payload.house,site:defaultSite(payload.house),aiReview:payload.review};
  const repo=new LocalProjectRepository(new MemoryStore());await repo.save(project);
  const saved=(await repo.load(project.id)).project;
  expect(saved.aiReview?.sheets[0].recognitionTrace).toEqual(trace);
  expect(saved.house).toEqual(payload.house);
});
