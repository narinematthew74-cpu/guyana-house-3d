/** Run the existing frontend validators on every diagnostic HouseModel.
 * A process-local TS loader reads source files without building or changing them.
 */
import {createRequire} from 'node:module';
import Module from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const root=process.cwd(),require=createRequire(path.join(root,'frontend/package.json'));
const ts=require('typescript'),resolve=Module._resolveFilename;
Module._resolveFilename=function(request,parent,...rest){
 let r=request.startsWith('@/')?path.join(root,'frontend/src',request.slice(2)):request;
 if(r.startsWith('.')||path.isAbsolute(r)){
  const p=path.resolve(parent?.filename?path.dirname(parent.filename):root,r);
  if(fs.existsSync(p+'.ts'))r=p+'.ts';
 }
 return resolve.call(this,r,parent,...rest);
};
Module._extensions['.ts']=function(module,filename){
 if(!filename.startsWith(path.join(root,'frontend/src/lib')+path.sep))throw Error('Only existing pure library source is allowed');
 const output=ts.transpileModule(fs.readFileSync(filename,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2023}}).outputText;
 module._compile(output,filename);
};
const {validateHouseModel}=require(path.join(root,'frontend/src/lib/houseModel.ts'));
const {previewCorrections}=require(path.join(root,'frontend/src/lib/aiCorrections.ts'));
const work=path.join(root,'.verification/stage6a'),data=JSON.parse(fs.readFileSync(path.join(work,'evaluation-report-v1/results.json'),'utf8'));
function precisionCopy(house,allowed){
 const h=structuredClone(house),ledger=[],walls=new Map(h.walls.map(w=>[w.id,w]));
 for(const o of h.openings){
  if(!allowed.has(o.id))continue;
  const w=walls.get(o.wallId);if(!w)continue;const length=Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1]);
  const lo=o.offset-o.width/2,hi=o.offset+o.width/2,excess=Math.max(-lo,hi-length,0);
  if(excess>0&&excess<=1e-9){
   const before=structuredClone(o),inset=Math.min(1e-9/4,length/100),low=Math.max(inset,lo),high=Math.min(length-inset,hi);
   if(high<=low)continue;o.offset=(low+high)/2;o.width=high-low;
   ledger.push({objectId:o.id,maximumOriginalExcessM:excess,before,after:structuredClone(o),precisionToleranceM:1e-9});
  }
 }
 for(const wall of h.walls){
  const openings=h.openings.filter(o=>o.wallId===wall.id).sort((a,b)=>a.offset-b.offset);
  for(let i=1;i<openings.length;i++){
   const a=openings[i-1],b=openings[i],end=a.offset+a.width/2,start=b.offset-b.width/2,overlap=end-start;
   if(!(overlap>0&&overlap<=1e-9&&allowed.has(a.id)&&allowed.has(b.id)))continue;
   const before=[structuredClone(a),structuredClone(b)],edge=(end+start)/2,lo=a.offset-a.width/2,hi=b.offset+b.width/2,left=edge-1e-9/4,right=edge+1e-9/4;
   if(left<=lo||right>=hi)continue;a.offset=(lo+left)/2;a.width=left-lo;b.offset=(right+hi)/2;b.width=hi-right;
   ledger.push({reason:'adjacent-opening-floating-point-only',maximumOriginalOverlapM:overlap,before,after:[structuredClone(a),structuredClone(b)],precisionToleranceM:1e-9});
  }
 }
 return {house:h,ledger};
}
const rows=[],summary={};
for(const row of data.rows){
 const outputs={};
 for(const [mode,output] of Object.entries(row.outputs)){
  const s=summary[mode]??={cases:0,basicPassed:0,strictPassed:0,strictPassedAfterBoundedNumericRepair:0,numericRepairs:0,overlapCases:0};s.cases++;
  if(!output.house){outputs[mode]={basicHouseModelPassed:false,correctionValidatorPassed:false,errors:output.errors};continue;}
  const assess=h=>{const basicErrors=validateHouseModel(h),preview=previewCorrections({schemaVersion:1,sheets:[],examples:[]},h);return {basicHouseModelPassed:!basicErrors.length,basicErrors,correctionValidatorPassed:!!preview.house,errors:preview.issues.filter(i=>i.severity==='error')};};
  const original=assess(output.house),repaired=precisionCopy(output.house,new Set(output.house.openings.map(o=>o.id)));
  outputs[mode]={...original,experimentalNumericRepair:{...assess(repaired.house),ledger:repaired.ledger}};
  s.basicPassed+=original.basicHouseModelPassed;s.strictPassed+=original.correctionValidatorPassed;
  s.strictPassedAfterBoundedNumericRepair+=outputs[mode].experimentalNumericRepair.correctionValidatorPassed;s.numericRepairs+=repaired.ledger.length;
  s.overlapCases+=original.errors.some(e=>e.message.includes('overlaps or duplicates'));
 }
 rows.push({sourceId:row.sourceId,outputs});
}
// Contract checks: numerical repair is opt-in, bounded and never accepts a real span error.
const toy={walls:[{id:'w',start:[.607,7.052],end:[1.293,7.052]}],openings:[{id:'o',wallId:'w',offset:.343,width:.686}]};
if(precisionCopy(toy,new Set()).ledger.length)throw Error('Protected correction changed');
if(precisionCopy(toy,new Set(['o'])).ledger.length!==1)throw Error('Floating-point boundary not repaired');
const invalid=structuredClone(toy);invalid.openings[0].offset=.35;
if(precisionCopy(invalid,new Set(['o'])).ledger.length)throw Error('Substantive invalid span silently accepted');
const adjacent={walls:[{id:'w',start:[0,0],end:[1,0]}],openings:[{id:'a',wallId:'w',offset:.2,width:.2},{id:'b',wallId:'w',offset:.35,width:.1}]};
if(precisionCopy(adjacent,new Set()).ledger.length)throw Error('Protected adjacent openings changed');
if(precisionCopy(adjacent,new Set(['a','b'])).ledger.length!==1)throw Error('Floating-point adjacency not repaired');
adjacent.openings[1].offset=.34;if(precisionCopy(adjacent,new Set(['a','b'])).ledger.length)throw Error('Real overlap silently accepted');
fs.writeFileSync(path.join(work,'frontend-geometry.json'),JSON.stringify({passed:true,rows,summary,numericContractChecksPassed:6,
 productionChanged:false,note:'Original existing validators unchanged. Optional JS numeric repair matches the Python 1e-9 m automatic-object contract on isolated copies; overlap, invalid polygons and real span errors remain blocked. No source project or frontend library is written.'},null,2));
console.log('Read-only frontend validation and six isolated numeric contract checks completed',JSON.stringify(summary));
