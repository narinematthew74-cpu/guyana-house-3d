/** Independent synthetic evidence directories against the unchanged CLI source bytes. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,copyFile,writeFile,readFile,symlink,rm} from 'node:fs/promises';
import {spawnSync} from 'node:child_process';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const source=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const cohorts=['development','regression','final'];
const authored={source_id:'independent-L-floor-with-void',context:{mpp:.25,origin:[1,2]},entities:[{id:'floor-owner',status:'proposed'}],surfaces:[{id:'surface-owned',owner_id:'floor-owner',geometry:{type:'Polygon',coordinates:[[[0,0],[48,0],[48,20],[24,20],[24,40],[0,40]],[[4,4],[12,4],[12,12],[4,12]]]}}]};
async function harness(t){
 const root=await mkdtemp(path.join(tmpdir(),'independent-mesh-'));t.after(()=>rm(root,{recursive:true,force:true}));
 await mkdir(path.join(root,'tools'));await copyFile(path.join(source,'tools/stage7c-mesh-audit.mjs'),path.join(root,'tools/stage7c-mesh-audit.mjs'));
 try{await copyFile(path.join(source,'tools/stage7c-mesh-audit-report.mjs'),path.join(root,'tools/stage7c-mesh-audit-report.mjs'));}catch(e){if(e.code!=='ENOENT')throw e;}
 await symlink(path.join(source,'frontend'),path.join(root,'frontend'),'dir');await symlink(path.join(source,'ai'),path.join(root,'ai'),'dir');
 return {root,work:path.join(root,'.verification/stage7c')};
}
async function run(root,work){const child=spawnSync(process.execPath,[path.join(root,'tools/stage7c-mesh-audit.mjs')],{encoding:'utf8',timeout:30000});assert.equal(child.signal,null);const report=JSON.parse(await readFile(path.join(work,'mesh-audit.json'),'utf8'));return {child,report};}
for(const mode of ['missing','empty','partial'])test(`independent ${mode} evidence never reports a successful audit`,async t=>{
 const {root,work}=await harness(t);
 if(mode!=='missing')for(const cohort of cohorts)await mkdir(path.join(work,`${cohort}-instances`),{recursive:true});
 if(mode==='partial'){const directory=path.join(work,'development-instances','authored-L');await mkdir(directory);await writeFile(path.join(directory,'identity.json'),JSON.stringify(authored));}
 const {child,report}=await run(root,work);
 assert.notEqual(child.status,0,`unexpected green: ${child.stdout}`);assert.equal(report.passed,false);
});
test('independent complete authored L floor with a void reaches real triangulation',async t=>{
 const {root,work}=await harness(t);
 for(const cohort of cohorts){const directory=path.join(work,`${cohort}-instances`,'authored-L');await mkdir(directory,{recursive:true});await writeFile(path.join(directory,'identity.json'),JSON.stringify(authored));}
 const {child,report}=await run(root,work);assert.equal(child.status,0,child.stderr);assert.equal(report.passed,true);assert.equal(report.results.length,3);
 // Source L area (1440 px²) minus void (64 px²), converted by .25² = 86 m².
 for(const result of report.results){assert.equal(result.expectedArea,86);assert.ok(Math.abs(result.meshArea-86)<1e-5);assert.ok(result.triangles>0);assert.equal(result.errors,0);}
});
