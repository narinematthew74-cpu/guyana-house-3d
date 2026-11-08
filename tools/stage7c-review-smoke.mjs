import {createRequire} from 'node:module';import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir} from 'node:fs/promises';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');const require=createRequire(path.join(root,'frontend/package.json'));const {chromium}=require('@playwright/test');
const name=process.argv.find(a=>a.startsWith('--session='))?.split('=')[1]??'browser-v1';const work=path.join(root,'.verification/stage7c');
const child=spawn(path.join(root,'backend/.venv/Scripts/python.exe'),['ai/tools/stage7c_viewer.py','--session',name],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe']});
let logs='';child.stdout.on('data',d=>logs+=d);child.stderr.on('data',d=>logs+=d);
let browser;const errors=[],external=[],actions=[];let page;
try{
 let session;for(let i=0;i<120;i++){try{session=JSON.parse(await readFile(path.join(work,'reviews',name,'session.json'),'utf8'));break;}catch{await new Promise(r=>setTimeout(r,500));}}
 assert.ok(session,logs);assert.equal((await fetch(new URL('/state',session.url))).status,403);
 browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1600,height:1100}});
 await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.hostname==='127.0.0.1'||['data:','blob:'].includes(u.protocol))return route.continue();external.push(u.href);return route.abort();});
 page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));const begin=Date.now();await page.goto(session.url);await page.waitForFunction(()=>window.stage7c?.loaded,{timeout:60000});
 const initial=await page.evaluate(()=>({info:window.stage7c,state:window.stage7cTest.getState()}));assert.equal(initial.info.roomLabels,initial.info.activeEntities);
 async function click(action){await page.locator('#'+action).click();await page.waitForFunction(a=>document.querySelector('#status').textContent.startsWith(a==='save'?'Saved separately:':a+' complete'),action);actions.push(action);}
 const id=await page.evaluate(()=>window.stage7cTest.getState().document.entities.find(e=>e.status==='proposed').id);
 await page.locator('#objects').selectOption(id);await click('confirm');await click('undo');await click('redo');await click('open_space');await click('undo');await click('reject');await click('undo');
 await page.locator('#objects').selectOption(id);await page.locator('#split').click();actions.push('split-mode');
 const points=await page.evaluate(id=>{const e=window.stage7cTest.getState().document.entities.find(e=>e.id===id);const all=(e.geometry.type==='Polygon'?[e.geometry.coordinates]:e.geometry.coordinates).flat(2);const xs=all.map(p=>p[0]),ys=all.map(p=>p[1]);const x=(Math.min(...xs)+Math.max(...xs))/2;const svg=document.querySelector('#plan');return [[x,Math.min(...ys)-2],[x,Math.max(...ys)+2]].map(([x,y])=>{const p=svg.createSVGPoint();p.x=x;p.y=y;const q=p.matrixTransform(svg.getScreenCTM());return [q.x,q.y];});},id);
 for(const [x,y] of points){await page.mouse.click(x,y);actions.push('split-point');}
 await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('split complete'));
 const children=await page.evaluate(id=>window.stage7cTest.getState().document.entities.filter(e=>e.status==='confirmed'&&e.evidence.parentIds?.includes(id)).map(e=>e.id),id);assert.ok(children.length>=2);
 await page.locator('#objects').selectOption(children);await click('merge');await click('save');
 const saved=await page.evaluate(()=>window.stage7cTest.getState());const active=saved.document.entities.find(e=>e.status==='confirmed');await page.locator('#objects').selectOption(active.id);await click('reject');await click('reload');
 assert.deepEqual(await page.evaluate(()=>window.stage7cTest.getState()),saved);
 await page.reload();await page.waitForFunction(()=>window.stage7c?.loaded);assert.deepEqual(await page.evaluate(()=>window.stage7cTest.getState()),saved);
 for(const variant of ['A','B','D']){await page.locator('#variant').selectOption(variant);assert.equal(await page.evaluate(()=>window.stage7c.variant),variant);}
 const final=await page.evaluate(()=>window.stage7c);assert.equal(final.roomLabels,final.activeEntities);assert.ok(final.stage3Examples>0);assert.deepEqual(final.structuralHouse,initial.info.structuralHouse);
 await page.screenshot({path:path.join(work,name+'.png'),fullPage:true});assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await writeFile(path.join(work,name+'.json'),JSON.stringify({passed:true,initial:initial.info,final,actions,actionCount:actions.length,automatedTaskSeconds:(Date.now()-begin)/1000,errors,external,
  interpretation:'Reproducible review task feasibility, not measured human time savings or recognition accuracy. Stage3 audit reused; authoritative holes remain in research document.'},null,2));
 console.log('Research review, actual WebGL, Stage3 audit, split/merge, save/reopen and identity checks passed');
}catch(e){if(page)await page.screenshot({path:path.join(work,name+'-failure.png'),fullPage:true}).catch(()=>{});await writeFile(path.join(work,name+'-failure.json'),JSON.stringify({error:String(e),errors,logs,actions},null,2));throw e;}
finally{if(browser)await browser.close();child.kill();}
