import { createHash } from 'node:crypto';
import data from './independent-fixtures/independent-plans.json';
import type { HouseModel } from '../houseModel';
import type { ReviewStore, ReviewSheet } from '../aiReview';

export const independentHouse = (revised = false): HouseModel => structuredClone(revised ? data.revised : data.original) as HouseModel;
export function independentReview(house = independentHouse()): ReviewStore {
  const mpp = .025;
  const bindings: NonNullable<ReviewSheet['reconstruction']>['bindings'] = {};
  const objects: ReviewSheet['objects'] = [];
  for (const w of house.walls) {
    const id = `trace-${w.id}`;
    objects.push({ id, label: 'wall', confidence: null, geometry: {type:'polyline',points:[w.start.map(n=>n/mpp),w.end.map(n=>n/mpp)] as [number,number][]}, attributes:{exterior:w.exterior} });
    bindings[id] = {walls:[w.id],openings:[],rooms:[]};
  }
  const wall = house.walls.find(w=>w.id === house.openings[0].wallId)!;
  const door = house.openings[0], id = 'trace-entry';
  objects.push({id,label:'door',confidence:null,geometry:{type:'box',points:[[(wall.start[0]+door.offset-door.width/2)/mpp,0],[(wall.start[0]+door.offset+door.width/2)/mpp,6]]},attributes:{wallObjectId:`trace-${wall.id}`}});
  bindings[id] = {walls:[],openings:[door.id],rooms:[]};
  for (const room of house.rooms) {
    const rid = `trace-${room.id}`;
    objects.push({id:rid,label:'room',confidence:null,geometry:{type:'polygon',points:room.polygon.map(p=>p.map(n=>n/mpp)) as [number,number][]},attributes:{name:room.name}});
    bindings[rid] = {walls:[],openings:[],rooms:[room.id]};
  }
  return {schemaVersion:1,examples:[],sheets:[{documentId:`${house.id}-ground`,sourceDocument:'independent synthetic authored plan',sourceHash:createHash('sha256').update(house.id).digest('hex'),sourcePage:1,sourceView:'ground',coordinateFrame:'prepared-sheet-pixels',width:640,height:420,modelVersion:'no-neural-model',pipelineVersion:'independent-oracle/1',objects,reconstruction:{documentId:`${house.id}-ground`,floorId:'ground',metresPerPixel:mpp,originM:[0,0],scaleStatus:'confirmed',scaleBasis:'authored synthetic dimensions',bindings}}]};
}

