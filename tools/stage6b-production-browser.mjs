/** Same-source installed production control. No shipped file or user profile writes. */
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,open} from 'node:fs/promises';
import path from 'node:path';
import net from 'node:net';
import assert from 'node:assert/strict';
const root=process.cwd(),work=path.join(root,'.verification/stage6b'),out=path.join(work,'production-performance-v1');await mkdir(out);
const json=async p=>JSON.parse((await readFile(p,'utf8')).replace(/^\uFEFF/,''));
const runtime=path.join((await json(path.join(root,'.verification/stage5b/installed-location.json'))).directory,'runtime');
const require=createRequire(path.join(root,'frontend/package.json')),{chromium}=require('@playwright/test');
const pool=await json(path.join(root,'.verification/stage5e/pools.json'));
const sources=['colorful','high_quality','high_quality_architectural'].map(s=>pool.monitoring.find(r=>r.sourceId.startsWith(s+'/')));
const probe=net.createServer();await new Promise(r=>probe.listen(0,'127.0.0.1',r));const port=probe.address().port;await new Promise(r=>probe.close(r));
const origin=`http://127.0.0.1:${port}`,log=await open(path.join(out,'service.log'),'w');
const service=spawn(path.join(runtime,'node/node.exe'),['server.js'],{cwd:path.join(runtime,'frontend'),windowsHide:true,stdio:['ignore',log.fd,log.fd],
 env:{...process.env,HOSTNAME:'127.0.0.1',PORT:String(port),GHAI_DESKTOP:'0',GHAI_AI_ROOT:runtime,GHAI_PYTHON:path.join(runtime,'python/python.exe'),GHAI_AI_IMPORT:'on',GHAI_REQUIRE_AUTH:'off',NEXT_TELEMETRY_DISABLED:'1',OMP_NUM_THREADS:'2',MKL_NUM_THREADS:'2',PYTHONDONTWRITEBYTECODE:'1'}});
const memoryLog=await open(path.join(out,'memory.log'),'w'),done=path.join(out,'memory.done');
const monitor=spawn(path.join(root,'.verification/stage5e/env/Scripts/python.exe'),['tools/stage5f_memory_monitor.py','--parent',String(service.pid),'--output',path.join(out,'memory.json'),'--done',done],
 {cwd:root,windowsHide:true,stdio:['ignore',memoryLog.fd,memoryLog.fd]});
const monitorExit=new Promise((resolve,reject)=>{monitor.on('exit',resolve);monitor.on('error',reject);});
const rows=[],errors=[],external=[];let browser;
try{
 const deadline=Date.now()+120000;
 while(true){try{if((await fetch(origin)).ok)break;}catch{}if(Date.now()>deadline)throw Error('Installed production service did not start');await new Promise(r=>setTimeout(r,500));}
 browser=await chromium.launch({headless:true,args:['--use-angle=d3d11']});
 for(const record of sources){
  const context=await browser.newContext({viewport:{width:1400,height:1000}}),page=await context.newPage();page.setDefaultTimeout(300000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{const url=new URL(route.request().url());if(url.origin===origin||['data:','blob:','about:'].includes(url.protocol))return route.continue();external.push(url.origin);return route.abort('internetdisconnected');});
  await page.goto(origin);await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Stage6B disposable production control');await page.getByTestId('new-create').click();
  await page.getByTestId('aiplan-open').click();await page.getByTestId('aiplan-file').setInputFiles(record.image.file);await page.getByTestId('aiplan-width').fill('15m');
  const response=page.waitForResponse(r=>r.url().endsWith('/api/ai-plan')&&r.request().method()==='POST',{timeout:260000});
  const started=performance.now();await page.getByTestId('aiplan-read').click();const received=await response,reply=await received.json(),requestSeconds=(performance.now()-started)/1000;
  let previewSeconds=null,previewBlocked=null;
  if(reply.ok){
   await page.getByTestId('aiplan-reviewed').check();
   if(await page.getByTestId('aiplan-apply').isEnabled()){
    await page.getByTestId('aiplan-apply').click();await page.getByTestId('aiplan-import').waitFor({state:'detached'});
    await page.getByTestId('stage').locator('canvas').waitFor();await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));previewSeconds=(performance.now()-started)/1000;
   }else previewBlocked='Existing UI blocked applying proposal; not bypassed';
  }else previewBlocked='Production request failed; no preview or altered fallback';
  rows.push({sourceId:record.sourceId,status:received.status(),validReply:!!reply.ok,timedOut:received.status()===504,requestSeconds,automatedImportToPreviewSeconds:previewSeconds,previewBlocked,problems:reply.problems??[]});
  await writeFile(path.join(out,record.id+'-reply.json'),JSON.stringify(reply));await page.screenshot({path:path.join(out,record.id+'.png')});await context.close();
  await writeFile(path.join(out,'partial.json'),JSON.stringify({rows,completed:false},null,2));console.log('INSTALLED PRODUCTION CONTROL',record.sourceId,requestSeconds.toFixed(2),'seconds',reply.ok?'valid':'failed');
 }
 assert.deepEqual(errors,[]);await writeFile(done,'done');assert.equal(await monitorExit,0);const memory=await json(path.join(out,'memory.json'));
 await writeFile(path.join(out,'results.json'),JSON.stringify({completed:true,requests:3,rows,errors,externalRequestsBlocked:external,concurrency:1,repetitions:1,threads:2,installedRuntime:runtime,memory,
  productionChanged:false,trainingRuns:0,
  interpretation:'Unmodified installed production API/UI, same source IDs and 15m width text as experimental preview trials. Fresh disposable browser profiles; no native launch or human review time. Both processes inherit two-thread OMP/MKL limits. Production has its existing API timeout and complete overlay/correction payload; experimental control runs both B/C branches with a smaller intercepted reply and full-image benchmark scale. Timing differences are observational, not an isolated speedup or equivalent-payload claim. Memory samples cover Python children of this service only, excluding browser/Node/whole-system memory.'},null,2));
}finally{
 await writeFile(done,'done');await monitorExit;if(browser)await browser.close();service.kill();await memoryLog.close();await log.close();
}
