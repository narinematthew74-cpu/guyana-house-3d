import {rolldown} from '../frontend/node_modules/rolldown/dist/index.mjs';
import path from 'node:path';import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const bundle=await rolldown({input:path.join(root,'ai/experiments/stage7c/viewer.ts'),resolve:{alias:{three:path.join(root,'frontend/node_modules/three/build/three.module.js')}}});
await bundle.write({file:path.join(root,'.verification/stage7c/viewer.js'),format:'iife',name:'Stage7CResearch'});await bundle.close();
console.log('Built isolated viewer; production frontend untouched');
