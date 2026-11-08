/** Actual installed service + an ephemeral, browser-intercepted research preview.
 * No shipped code is changed. Browser storage and worker files are test-only.
 */
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,open} from 'node:fs/promises';
import path from 'node:path';
import net from 'node:net';
import assert from 'node:assert/strict';
const root=process.cwd(),work=path.join(root,'.verification/stage6a');
const outputName=process.argv.find(a=>a.startsWith('--output-name='))?.slice('--output-name='.length)??'performance-v1';
assert.match(outputName,/^performance-v\d+$/);const out=path.join(work,outputName);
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
const rows=[],errors=[],external=[];let browser;
async function worker(record,directory){
 const log=await open(path.join(out,directory+'.log'),'w');
 const child=spawn(path.join(root,'.verification/stage5e/env/Scripts/python.exe'),['ai/tools/stage6a_runtime_worker.py','--source',record.sourceId,'--output',path.join(out,directory)],
  {cwd:root,windowsHide:true,stdio:['ignore',log.fd,log.fd],env:{...process.env,OMP_NUM_THREADS:'2',MKL_NUM_THREADS:'2',PYTHONDONTWRITEBYTECODE:'1'}});
 const started=performance.now();let timedOut=false;
 const timer=setTimeout(()=>{timedOut=true;spawn('taskkill.exe',['/PID',String(child.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});},240000);
 const code=await new Promise((resolve,reject)=>{child.on('exit',resolve);child.on('error',reject);});clearTimeout(timer);await log.close();
 if(timedOut)return {reply:{ok:false,problems:['Controlled 240-second research worker deadline exceeded']},timedOut:true,requestSeconds:(performance.now()-started)/1000};
 assert.equal(code,0,`Research preview worker failed; inspect ${directory}.log`);
 return {reply:await json(path.join(out,directory,'reply.json')),timedOut:false,requestSeconds:(performance.now()-started)/1000,
  profile:await json(path.join(out,directory,'performance.json'))};
}
try{
 const deadline=Date.now()+120000;
 while(true){try{if((await fetch(origin)).ok)break;}catch{}if(Date.now()>deadline)throw Error('Installed service failed to start');await new Promise(r=>setTimeout(r,500));}
 browser=await chromium.launch({headless:true,args:['--use-angle=d3d11']});
 for(let repetition=0;repetition<1;repetition++)for(const record of sources)for(const mode of ['research-hybrid']){
  const context=await browser.newContext({viewport:{width:1400,height:1000}}),page=await context.newPage();page.setDefaultTimeout(300000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{const url=new URL(route.request().url());if(url.origin===origin||['data:','blob:','about:'].includes(url.protocol))return route.continue();external.push(url.origin);return route.abort('internetdisconnected');});
  let workerResult;
  if(mode==='research-hybrid')await page.route('**/api/ai-plan',async route=>{
   workerResult=await worker(record,`r${repetition}-${record.id}`);
   await route.fulfill({status:workerResult.timedOut?504:200,contentType:'application/json',body:JSON.stringify(workerResult.reply)});
  });
  await page.goto(origin);await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Stage6A disposable preview');await page.getByTestId('new-create').click();
  await page.getByTestId('aiplan-open').click();await page.getByTestId('aiplan-file').setInputFiles(record.image.file);await page.getByTestId('aiplan-width').fill('15m');
  const response=page.waitForResponse(r=>r.url().endsWith('/api/ai-plan')&&r.request().method()==='POST',{timeout:260000});
  const started=performance.now();await page.getByTestId('aiplan-read').click();const received=await response;const reply=await received.json();const requestSeconds=(performance.now()-started)/1000;
  let previewSeconds=null;
  if(reply.ok){
   await page.getByTestId('aiplan-reviewed').check();await page.getByTestId('aiplan-apply').click();await page.getByTestId('aiplan-import').waitFor({state:'detached'});
   await page.getByTestId('stage').locator('canvas').waitFor();await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
   previewSeconds=(performance.now()-started)/1000;
  }else await page.getByTestId('aiplan-problems').waitFor();
  rows.push({mode,sourceId:record.sourceId,repetition,status:received.status(),validReply:!!reply.ok,
   timedOut:received.status()===504||!!workerResult?.timedOut,requestSeconds,automatedImportToPreviewSeconds:previewSeconds,
   problems:reply.problems??[],worker:workerResult??null});
  await page.screenshot({path:path.join(out,`${mode}-${record.id}-${repetition}.png`)});await context.close();
  await writeFile(path.join(out,'partial.json'),JSON.stringify({rows,complete:false},null,2));
  console.log('CONTROLLED PREVIEW',mode,repetition,record.sourceId,requestSeconds.toFixed(2),'seconds',reply.ok?'valid':'failed');
 }
 assert.deepEqual(errors,[]);
 await writeFile(path.join(out,'results.json'),JSON.stringify({completed:true,rows,errors,externalRequestsBlocked:external,
  requests:rows.length,concurrency:1,repetitions:1,deadlineSeconds:240,threads:2,
  installedRuntime:runtime,productionModified:false,trainingRuns:0,
  note:'Installed HTTP service and Python files are unmodified. This disposable service uses the frozen two-thread control; the separate native acceptance test retains the ordinary four-thread environment. Research replies are intercepted only inside disposable browser contexts and omit persistent correction stores and production review overlays; timings are not payload-equivalent. Automated review/apply timing excludes human review, service startup, file-selection time and native WebView launch. The unchanged U-Net processes all source pixels using the validation-selected coverage configuration; existing and experimental reconstruction share these predictions. Browser displays C only; there is no YOLOX inference. Comparison with installed runtime uses separately measured native acceptance and archived Stage5F controlled profiles, not new paired installed requests. No persistent correction-store integration is claimed. Browser storage never reads user profiles.'},null,2));
}finally{if(browser)await browser.close();service.kill();await log.close();}
