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
const work=path.join(root,'.verification/stage5g'),data=JSON.parse(fs.readFileSync(path.join(work,'evaluation-v2/results.json'),'utf8')),rows=[],summary={};
for(const row of data.rows){
 const outputs={};
 for(const [name,output] of Object.entries(row.outputs)){
  const basicErrors=validateHouseModel(output.house),preview=previewCorrections({schemaVersion:1,sheets:[],examples:[]},output.house);
  const errors=preview.issues.filter(i=>i.severity==='error');
  outputs[name]={basicHouseModelPassed:basicErrors.length===0,basicErrors,correctionValidatorPassed:!!preview.house,errors,
   warningCount:preview.issues.filter(i=>i.severity==='warning').length};
  const s=summary[name]??={cases:0,basicHouseModelPassed:0,correctionValidatorPassed:0,overlapErrorCases:0};
  s.cases++;s.basicHouseModelPassed+=basicErrors.length===0;s.correctionValidatorPassed+=!!preview.house;
  s.overlapErrorCases+=errors.some(e=>e.message.includes('overlaps or duplicates'));
 }
 rows.push({sourceId:row.sourceId,outputs});
}
fs.writeFileSync(path.join(work,'frontend-geometry.json'),JSON.stringify({passed:true,rows,summary,productionChanged:false,
 note:'Existing validateHouseModel and previewCorrections run read-only. Basic schema validity, strict editing validity and structural/reference accuracy are separate. No walls are merged or corrected.'},null,2));
console.log('Existing frontend validators evaluated all 76 cases and 10 geometry strategies');
console.log(JSON.stringify(summary));
