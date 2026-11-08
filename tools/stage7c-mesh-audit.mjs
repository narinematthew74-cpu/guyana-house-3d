import {rolldown} from '../frontend/node_modules/rolldown/dist/index.mjs';
import path from 'node:path';import {fileURLToPath,pathToFileURL} from 'node:url';import {readFile,readdir,writeFile} from 'node:fs/promises';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'),work=path.join(root,'.verification/stage7c');
const bundle=await rolldown({input:path.join(root,'ai/experiments/stage7c/mesh-audit.ts'),resolve:{alias:{three:path.join(root,'frontend/node_modules/three/build/three.module.js')}}});
await bundle.write({file:path.join(work,'mesh-audit.mjs'),format:'es'});await bundle.close();const {audit}=await import(pathToFileURL(path.join(work,'mesh-audit.mjs')));
const results=[];
for(const cohort of ['development','regression','final']){
 let folders;try{folders=await readdir(path.join(work,cohort+'-instances'),{withFileTypes:true});}catch{continue;}
 for(const folder of folders.filter(f=>f.isDirectory())){const file=path.join(work,cohort+'-instances',folder.name,'identity.json');const document=JSON.parse(await readFile(file,'utf8'));results.push({cohort,index:folder.name,sourceId:document.source_id,...audit(document)});}
}
await writeFile(path.join(work,'mesh-audit.json'),JSON.stringify({passed:results.every(r=>r.passed),results,scope:'Existing production Three.js floor helper; hole-aware area and centroid checks. No measured architectural correctness implied.'},null,2));
console.log('Mesh audits:',results.length,'failed:',results.filter(r=>!r.passed).length);if(results.some(r=>!r.passed))process.exitCode=1;
