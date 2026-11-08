/** Actual installed service + an ephemeral, browser-intercepted research preview.
 * No shipped code is changed. Browser storage and worker files are test-only.
 */
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,open} from 'node:fs/promises';
import path from 'node:path';
import net from 'node:net';
import assert from 'node:assert/strict';
const root=process.cwd(),work=path.join(root,'.verification/stage5g');
const outputName=process.argv.find(a=>a.startsWith('--output-name='))?.slice('--output-name='.length)??'interaction-v1';
assert.match(outputName,/^interaction-v\d+$/);const out=path.join(work,outputName);
await mkdir(out);
const json=async p=>JSON.parse((await readFile(p,'utf8')).replace(/^\uFEFF/,''));
const installed=(await json(path.join(root,'.verification/stage5b/installed-location.json'))).directory;
const runtime=path.join(installed,'runtime'),require=createRequire(path.join(root,'frontend/package.json'));
const {chromium}=require('@playwright/test');
const pools=await json(path.join(root,'.verification/stage5e/pools.json'));
const sources=['colorful','high_quality','high_quality_architectural'].map(style=>pools.monitoring.find(r=>r.sourceId.startsWith(style+'/')));
const server=net.createServer();await new Promise(r=>server.listen(0,'127.0.0.1',r));const port=server.address().port;await new Promise(r=>server.close(r));
const origin=`http://127.0.0.1:${port}`,log=await open(path.join(out,'service.log'),'w');
const service=spawn(path.join(runtime,'node/node.exe'),['server.js'],{cwd:path.join(runtime,'frontend'),windowsHide:true,stdio:['ignore',log.fd,log.fd],
 env:{...process.env,HOSTNAME:'127.0.0.1',PORT:String(port),GHAI_DESKTOP:'0',GHAI_AI_ROOT:runtime,
  GHAI_PYTHON:path.join(runtime,'python/python.exe'),GHAI_AI_IMPORT:'on',GHAI_REQUIRE_AUTH:'off',
  NEXT_TELEMETRY_DISABLED:'1',OMP_NUM_THREADS:'2',MKL_NUM_THREADS:'2',PYTHONDONTWRITEBYTECODE:'1'}});
const {exportedProject}=await import('./correction-smoke-steps.mjs');
const tasks=await json(path.join(work,'effort-fixtures-v3/tasks.json')),results=[],errors=[];let browser;
try{
 const deadline=Date.now()+120000;
 while(true){try{if((await fetch(origin)).ok)break;}catch{}if(Date.now()>deadline)throw Error('Installed service did not start');await new Promise(r=>setTimeout(r,500));}
 browser=await chromium.launch({headless:true,args:['--use-angle=d3d11']});
 for(const task of tasks.fixtures){
  const selectedSource=process.argv.find(a=>a.startsWith('--source='))?.slice('--source='.length);
  if(selectedSource&&task.sourceId!==selectedSource)continue;
  await browser.close();browser=await chromium.launch({headless:true,args:['--use-angle=d3d11']});
  const context=await browser.newContext({viewport:{width:1400,height:1200}}),page=await context.newPage();page.setDefaultTimeout(90000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{const u=new URL(route.request().url());return u.origin===origin||['data:','blob:','about:'].includes(u.protocol)?route.continue():route.abort();});
  const reply=await json(task.replyFile);
  await page.route('**/api/ai-plan',route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(reply)}));
  console.log('Starting task',task.sourceId,task.mode);
  await page.goto(origin);await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Stage5G disposable task');await page.getByTestId('new-create').click();
  await page.getByTestId('aiplan-open').click();await page.getByTestId('aiplan-file').setInputFiles(task.image);await page.getByTestId('aiplan-width').fill('15m');
  await page.getByTestId('aiplan-read').click();await page.getByTestId('aiplan-reviewed').check();await page.getByTestId('aiplan-apply').click();
  await page.waitForTimeout(500);
  const alerts=await page.getByTestId('aiplan-import').getByRole('alert').allTextContents();
  if(alerts.length){
   await page.screenshot({path:path.join(out,task.sourceId.replace('/','-')+'-'+task.mode+'-import-failure.png'),fullPage:true});
   results.push({sourceId:task.sourceId,mode:task.mode,taskCompleted:false,importErrors:alerts});
   await writeFile(path.join(out,'partial.json'),JSON.stringify({rows:results,complete:false},null,2));
   console.log('Oracle-scaffold task import rejected',task.sourceId,alerts);await context.close();continue;
  }
  await page.getByTestId('aiplan-import').waitFor({state:'detached'});
  const summary=page.locator('summary').filter({hasText:'Floor-plan corrections, AI feedback'});if(await summary.locator('..').getAttribute('open')===null)await summary.click();
  const panel=page.getByTestId('ai-detection-review'),actions=[];
  const act=async(name,fn)=>{await fn();actions.push(name);};
  for(const target of task.targets){
   if(task.mode==='manual'){
    await act('Add object',()=>panel.getByRole('button',{name:'Add object',exact:true}).click());
    await act('Set class',()=>panel.getByLabel('Class',{exact:true}).selectOption(target.label));
    await act('Choose polygon tool',()=>panel.getByRole('combobox').filter({has:page.locator('option[value="polyline"]')}).selectOption('polygon'));
    const svg=panel.getByLabel('Source drawing review canvas',{exact:true});
    await svg.scrollIntoViewIfNeeded();
    for(const p of target.geometry.points){
     let q=await svg.evaluate((svg,p)=>{const q=new DOMPoint(...p).matrixTransform(svg.getScreenCTM());return {x:q.x,y:q.y};},p);
     if(q.y<180||q.y>1000){await svg.evaluate((svg,p)=>{let parent=svg.parentElement;while(parent&&parent.scrollHeight<=parent.clientHeight)parent=parent.parentElement;if(parent){const q=new DOMPoint(...p).matrixTransform(svg.getScreenCTM());parent.scrollTop+=q.y-600;}},p);q=await svg.evaluate((svg,p)=>{const q=new DOMPoint(...p).matrixTransform(svg.getScreenCTM());return {x:q.x,y:q.y};},p);}
     await act('Place polygon corner',()=>page.mouse.click(q.x,q.y));
    }
   }else await act('Select proposed object',()=>panel.getByLabel('Select detection',{exact:true}).selectOption(target.id));
   await act('Choose verified supporting wall',()=>panel.getByLabel('Supporting wall',{exact:true}).selectOption(target.supportObjectId));
   console.log('Task geometry before save',task.mode,await panel.getByLabel('Object geometry',{exact:true}).inputValue());
   await act(task.mode==='manual'?'Save missed object':'Accept proposed object',()=>panel.getByRole('button',{name:task.mode==='manual'?'Save missed object':'Accept',exact:true}).click());
   console.log('Task alerts',await panel.getByRole('alert').allTextContents());
  }
  await act('Preview corrected 3D',()=>panel.getByRole('button',{name:'Preview corrected 3D',exact:true}).click());
  await panel.getByTestId('correction-validation').waitFor();
  console.log('Task preview',await panel.getByTestId('correction-validation').textContent());
  assert.ok(await panel.getByRole('button',{name:'Apply 3D update',exact:true}).isEnabled(),await panel.getByTestId('correction-validation').textContent());
  await act('Apply 3D update',()=>panel.getByRole('button',{name:'Apply 3D update',exact:true}).click());
  await page.waitForTimeout(1000);
  const project=await exportedProject(page);
  await writeFile(path.join(out,'latest-project.json'),JSON.stringify(project,null,2));await page.screenshot({path:path.join(out,'latest-task.png'),fullPage:true});
  assert.equal(project.house.openings.length,task.targets.length);
  assert.deepEqual(project.house.walls,reply.house.walls);assert.deepEqual(project.aiReview.sheets[0].objects,reply.reviewStore.sheets[0].objects);
  const id=task.sourceId.replace('/','-')+'-'+task.mode;
  await writeFile(path.join(out,id+'-project.json'),JSON.stringify(project,null,2));await page.screenshot({path:path.join(out,id+'.png'),fullPage:true});
  results.push({sourceId:task.sourceId,mode:task.mode,targets:task.targets.map(t=>({id:t.id,label:t.label})),actions,actionCount:actions.length,goalOpenings:project.house.openings.length,wallsUnchanged:true,originalDetectionsUnchanged:true,projectFile:id+'-project.json'});
  await writeFile(path.join(out,'partial.json'),JSON.stringify({rows:results,complete:false},null,2));
  console.log('Actual browser task',id,actions.length,'actions',project.house.openings.length,'openings');await context.close();
 }
 assert.deepEqual(errors,[]);
 await writeFile(path.join(out,'results.json'),JSON.stringify({passed:true,rows:results,errors,trainingRuns:0,productionChanged:false,actualAutomatedUiActions:true,actualHumanStudy:false,humanSeconds:null,
  limitations:'Oracle verified-wall scaffold, explicit correct wall choice and reference-preselected true proposals; no search, false-positive screening, wall repair, undo/error overhead or whole-building task. Scrolling/setup/import/export excluded from editing action counts. Each select/button/corner placement counts one action. No user-effort or human-time improvement claim.'},null,2));
}finally{if(browser)await browser.close();service.kill();await log.close();}
