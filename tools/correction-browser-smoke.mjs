/** Real-derived licensed ResPlan rendering through browser import, correction and persistence. */
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {mkdir,open,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import net from 'node:net';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {exerciseCorrections,exportedProject,verifyCorrectionReload} from './correction-smoke-steps.mjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'),require=createRequire(path.join(root,'frontend/package.json'));
const devRuntime=process.argv.includes('--dev-runtime');
const {chromium}=require('@playwright/test'),out=path.join(root,devRuntime?'.verification/stage4a/browser-dev':'.verification/stage3-browser');await mkdir(out,{recursive:true});
const server=net.createServer();await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const port=server.address().port;await new Promise(resolve=>server.close(resolve));
const origin=`http://127.0.0.1:${port}`,log=await open(path.join(out,'service.log'),'w');
const runtime=devRuntime?root:path.join(root,'desktop-runtime/stage3/runtime');
const python=devRuntime?path.join(root,'backend/.venv/Scripts/python.exe'):path.join(runtime,'python/python.exe');
const service=spawn(process.execPath,['server.js'],{cwd:path.join(root,'frontend/src-tauri/runtime/frontend'),env:{...process.env,HOSTNAME:'127.0.0.1',PORT:String(port),GHAI_DESKTOP:'0',GHAI_AI_ROOT:runtime,GHAI_PYTHON:python,GHAI_AI_IMPORT:'on',GHAI_REQUIRE_AUTH:'off',NEXT_TELEMETRY_DISABLED:'1',OMP_NUM_THREADS:'4',MKL_NUM_THREADS:'4'},windowsHide:true,stdio:['ignore',log.fd,log.fd]});
let browser,page;const errors=[],blocked=[];let inferenceRequests=0;
try{
 const deadline=Date.now()+120000;while(true){try{if((await fetch(origin)).ok)break;}catch{}if(Date.now()>deadline)throw new Error('Browser service failed to start');await new Promise(resolve=>setTimeout(resolve,500));}
 browser=await chromium.launch({headless:true,channel:'chromium',args:['--use-angle=d3d11']});page=await browser.newPage({viewport:{width:1440,height:1000},acceptDownloads:true});page.setDefaultTimeout(120000);
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.url().endsWith('/api/ai-plan')&&r.method()==='POST')inferenceRequests++;});
 await page.route('**/*',route=>{const url=new URL(route.request().url());if(url.origin===origin||['data:','blob:','about:'].includes(url.protocol))return route.continue();blocked.push(url.origin);return route.abort('internetdisconnected');});
 await page.goto(origin);await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Stage 3 real-derived drawing');await page.getByTestId('new-create').click();
 console.log('Browser project ready; importing licensed real-derived rendering');
 await page.getByTestId('aiplan-open').click();
 const source=path.join(root,'ai/datasets/public/commercial_compatible/resplan/prepared/images/resplan-10047.png');
 await page.getByTestId('aiplan-file').setInputFiles(source);await page.getByTestId('aiplan-width').fill('12m');
 const response=page.waitForResponse(r=>r.url().endsWith('/api/ai-plan'),{timeout:240000});await page.getByTestId('aiplan-read').click();
 const reply=await response,result=await reply.json();assert.equal(reply.status(),200);assert.equal(result.ok,true,JSON.stringify(result.problems));
 console.log('Browser inference completed');
 await writeFile(path.join(out,'recognition-reply.json'),JSON.stringify(result));
 // A reviewed recognition draft must survive reload without replacing the applied house.
 const review=page.getByTestId('aiplan-import').getByTestId('ai-detection-review');
 const room=result.reviewStore.sheets[0].objects.find(o=>o.label==='room');assert.ok(room);
 console.log('Browser pending draft: accepting a room');
 await review.getByLabel('Select detection',{exact:true}).selectOption(room.id);await review.getByRole('button',{name:'Accept',exact:true}).click();
 console.log('Browser pending draft: closing import and exporting saved state');
 await page.getByTestId('aiplan-close').click();const draft=await exportedProject(page);
 assert.ok(draft.aiDraft?.review.examples.length);assert.notEqual(draft.house.id,draft.aiDraft.house.id);
 console.log('Browser pending draft: reload and reopen');
 await page.reload();await page.getByTestId('nav-editor').click();await page.getByTestId('aiplan-open').click();
 await page.getByTestId('aiplan-import').getByTestId('ai-detection-review').waitFor();
 assert.equal(await page.getByTestId('aiplan-file').inputValue(),'');
 assert.equal(inferenceRequests,1);console.log('Browser recognition draft restored without another inference');
 await page.getByTestId('aiplan-reviewed').check();await page.getByTestId('aiplan-apply').click();await page.getByTestId('aiplan-import').waitFor({state:'detached'});
 const checks=await exerciseCorrections(page,result,source,out);await page.reload();await page.getByTestId('nav-editor').click();await verifyCorrectionReload(page,checks);
 assert.equal(inferenceRequests,1);assert.deepEqual(errors,[]);assert.equal((await fetch(origin+'/api/desktop?kind=status')).status,404);
 // Separate generated failure fixture: no model call; exercise the recovery UI and final import gate.
 const image=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=500;c.height=400;const x=c.getContext('2d');x.fillStyle='white';x.fillRect(0,0,500,400);x.lineWidth=10;x.strokeRect(50,50,400,300);return c.toDataURL('image/png');});
 const bytes=Buffer.from(image.split(',')[1],'base64'),fixtureFile=path.join(out,'recovery-fixture.png');await writeFile(fixtureFile,bytes);
 const corners=[[50,50],[450,50],[450,350],[50,350]],objects=corners.map((p,i)=>({id:`wall-${i}`,label:'wall',confidence:null,geometry:{type:'polyline',points:[p,corners[(i+1)%4]]},attributes:{}}));
 objects.push({id:'window',label:'window',confidence:null,geometry:{type:'box',points:[[195,45],[245,55]]},attributes:{wallObjectId:'wall-0'}},{id:'room',label:'room',confidence:null,geometry:{type:'polygon',points:corners},attributes:{}});
 const fixture={ok:false,house:null,problems:['Generated test fixture: initial geometry has no classified exterior walls.'],reviewStore:{schemaVersion:1,sheets:[{documentId:'recovery-fixture',sourceDocument:'recovery-fixture.png',sourceHash:createHash('sha256').update(bytes).digest('hex'),sourcePage:1,sourceView:'L0',coordinateFrame:'prepared-sheet-pixels',width:500,height:400,modelVersion:'generated-test-fixture-no-model',pipelineVersion:'stage3-ui-test/1',image,originalImage:image,objects,reconstruction:{documentId:'recovery-fixture',floorId:'ground',metresPerPixel:.02,originM:[0,0],scaleStatus:'confirmed',scaleBasis:'generated test fixture 8 m width',bindings:{}}}],examples:[]}};
 fixture.reviewStore.sheets[0].rights={source:'Stage 3 generated floor-plan fixture',license:'Internal test only',permission:'Generated locally for automated verification'};
 await page.route('**/api/ai-plan',route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(fixture)}));
 await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Stage 3 failed-import recovery');await page.getByTestId('new-create').click();await page.getByTestId('aiplan-open').click();await page.getByTestId('aiplan-file').setInputFiles(fixtureFile);await page.getByTestId('aiplan-width').fill('8m');await page.getByTestId('aiplan-read').click();
 const recovery=page.getByTestId('aiplan-import').getByTestId('ai-detection-review');
 await recovery.locator('summary').filter({hasText:'Drawing source and permission'}).click();assert.equal(await recovery.getByRole('textbox',{name:'Source',exact:true}).inputValue(),fixture.reviewStore.sheets[0].rights.source);assert.equal(await recovery.getByRole('textbox',{name:'License',exact:true}).inputValue(),'Internal test only');
 await recovery.getByRole('textbox',{name:'Permission evidence',exact:true}).fill('Generated locally; reviewed for this test');await recovery.getByRole('button',{name:'Save source information',exact:true}).click();
 await recovery.getByRole('checkbox',{name:/Use display defaults/}).check();await recovery.getByRole('button',{name:'Build from corrected geometry',exact:true}).click();
 assert.equal(await recovery.getByRole('button',{name:'Apply 3D update',exact:true}).isEnabled(),false,'Recovery must not invent exterior walls');
 for(let i=0;i<4;i++){await recovery.getByLabel('Select detection',{exact:true}).selectOption(`wall-${i}`);await recovery.getByRole('checkbox',{name:'Exterior wall',exact:true}).check();await recovery.getByRole('button',{name:'Save correction',exact:true}).click();}
 await recovery.getByRole('button',{name:'Build from corrected geometry',exact:true}).click();await recovery.getByRole('button',{name:'Apply 3D update',exact:true}).click();await page.getByTestId('aiplan-reviewed').check();await page.getByTestId('aiplan-apply').click();
 const recovered=await exportedProject(page);assert.equal(recovered.house.walls.length,4);assert.equal(recovered.house.openings.length,1);assert.equal(recovered.house.rooms.length,1);assert.deepEqual(recovered.aiReview.sheets[0].objects,objects);assert.equal(recovered.aiReview.sheets[0].rights.license,'Internal test only');
 await page.reload();await page.getByTestId('nav-editor').click();assert.deepEqual((await exportedProject(page)).house,recovered.house);assert.equal(inferenceRequests,2);assert.deepEqual(errors,[]);
 console.log('Browser failed-import recovery and source provenance passed');
 const report={passed:true,source:'ResPlan resplan-10047: CC BY 4.0 derived geometry rendered locally; not an original scan or Guyanese plan',inferenceRequests:1,mockedRecoveryRequests:1,recoveryPassed:true,pendingDraftReloadPassed:true,checks,errors,blocked};await writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}catch(error){if(page){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});await writeFile(path.join(out,'failure.html'),await page.content());}throw error;}
finally{if(browser)await browser.close();service.kill();await log.close();}
