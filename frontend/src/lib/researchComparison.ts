import {validateHouseModel,type HouseModel} from './houseModel';
import {previewCorrections} from './aiCorrections';

export interface ComparisonReply {
  schemaVersion:1;sourceSha256:string;modelSha256:string;imageSize:[number,number];sourceMetresPerPixel:number;
  production:HouseModel;experimental:HouseModel;warnings:string[];
  coverage:{sourcePixels:number;coveredPixels:number;minimumObservations:number;sourceCrop:null};
  performance:{totalSeconds:number;resources:{peakRssBytes:number}};
}
export function comparisonReply(raw:unknown):ComparisonReply {
  const r=raw as ComparisonReply;
  if(!r||r.schemaVersion!==1||!r.production||!r.experimental||!Array.isArray(r.imageSize)||r.imageSize.length!==2||!r.imageSize.every(v=>Number.isFinite(v)&&v>0)||!Number.isFinite(r.sourceMetresPerPixel)||r.sourceMetresPerPixel<=0)throw Error('Invalid comparison response');
  for(const house of [r.production,r.experimental]){
    const errors=validateHouseModel(house);if(errors.length)throw Error('Preview geometry cannot safely be rendered: '+errors.join('; '));
  }
  if(!r.coverage||r.coverage.coveredPixels!==r.imageSize[0]*r.imageSize[1]||r.coverage.sourcePixels!==r.coverage.coveredPixels||r.coverage.minimumObservations<1||r.coverage.sourceCrop!==null)throw Error('Experimental image coverage is incomplete');
  if(!/^[a-f0-9]{64}$/.test(r.sourceSha256)||!/^[a-f0-9]{64}$/.test(r.modelSha256))throw Error('Comparison provenance is missing');
  return r;
}
export function comparisonIssues(house:HouseModel){return previewCorrections({schemaVersion:1,sheets:[],examples:[]},house).issues;}
export function comparisonFeedback(reply:ComparisonReply,consent:boolean,note:string,preference:string){
  if(!consent)throw Error('Explicit feedback consent is required');
  if(!['production','experimental','neither','unsure'].includes(preference))throw Error('Invalid preference');
  return {schema:'ghx.research-comparison-feedback/1',createdAt:new Date().toISOString(),sourceSha256:reply.sourceSha256,modelSha256:reply.modelSha256,
    sourceMetresPerPixel:reply.sourceMetresPerPixel,preference,note:note.slice(0,2000),consented:true,trainingApproved:false,
    researchOnly:true,containsSourceImage:false,containsProject:false};
}
