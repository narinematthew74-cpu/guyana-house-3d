/** Generated, explicitly mocked recognition: pending scale-only import must reach 3D. No model call. */
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {mkdir,open,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import net from 'node:net';
import assert from 'node:assert/strict';
import {exportedProject} from './correction-smoke-steps.mjs';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'),require=createRequire(path.join(root,'frontend/package.json'));
const {chromium}=require('@playwright/test'),out=path.join(root,'.verification/stage3-alignment');await mkdir(out,{recursive:true});
const socket=net.createServer();await new Promise(r=>socket.listen(0,'127.0.0.1',r));const port=socket.address().port;await new Promise(r=>socket.close(r));
const origin=`http://127.0.0.1:${port}`,log=await open(path.join(out,'service.log'),'w');
const service=spawn(process.execPath,['server.js'],{cwd:path.join(root,'frontend/src-tauri/runtime/frontend'),env:{...process.env,HOSTNAME:'127.0.0.1',PORT:String(port),GHAI_DESKTOP:'0',GHAI_REQUIRE_AUTH:'off',NEXT_TELEMETRY_DISABLED:'1'},windowsHide:true,stdio:['ignore',log.fd,log.fd]});
let browser,page;const errors=[];let mockedRequests=0;
try{
 const deadline=Date.now()+120000;while(true){try{if((await fetch(origin)).ok)break;}catch{}if(Date.now()>deadline)throw new Error('Service did not start');await new Promise(r=>setTimeout(r,300));}
 browser=await chromium.launch({headless:true,channel:'chromium',args:['--use-angle=d3d11']});page=await browser.newPage({viewport:{width:1440,height:1000},acceptDownloads:true});page.setDefaultTimeout(120000);page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>{const u=new URL(route.request().url());return u.origin===origin||['data:','blob:','about:'].includes(u.protocol)?route.continue():route.abort('internetdisconnected');});
 await page.goto(origin);await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Generated scale-only import');await page.getByTestId('new-create').click();
 const image=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=500;c.height=400;const x=c.getContext('2d');x.fillStyle='white';x.fillRect(0,0,500,400);x.lineWidth=10;x.strokeRect(50,50,400,300);return c.toDataURL('image/png');});
 const bytes=Buffer.from(image.split(',')[1],'base64'),sha=createHash('sha256').update(bytes).digest('hex'),corners=[[50,50],[450,50],[450,350],[50,350]],world=corners.map(p=>p.map(n=>n*.02));
 const walls=corners.map((p,i)=>({id:`wall-${i}`,label:'wall',confidence:null,geometry:{type:'polyline',points:[p,corners[(i+1)%4]]},attributes:{exterior:true}}));
 const objects=[...walls,{id:'window',label:'window',confidence:null,geometry:{type:'box',points:[[195,45],[245,55]]},attributes:{wallObjectId:'wall-0'}},{id:'room',label:'room',confidence:null,geometry:{type:'polygon',points:corners},attributes:{}}];
 const house={schemaVersion:1,id:'generated-scale-house',name:'Generated scale fixture',units:'meters',defaults:{wallHeight:2.7,wallThickness:.2},walls:world.map((p,i)=>({id:`w${i}`,start:p,end:world[(i+1)%4],exterior:true})),openings:[{id:'win',type:'window',wallId:'w0',offset:3.4,width:1,height:1.2,sillHeight:.9}],rooms:[{id:'r',name:'Test room',polygon:world}],roof:{type:'gable',pitchDeg:25,overhang:.6,ridgeAxis:'auto'}};
 const bindings=Object.fromEntries(objects.map(o=>[o.id,{walls:o.label==='wall'?[`w${o.id.slice(-1)}`]:[],openings:o.label==='window'?['win']:[],rooms:o.label==='room'?['r']:[]}]));
 const sheet={documentId:'generated-scale',sourceDocument:'generated-scale.png',sourceHash:sha,sourcePage:1,sourceView:'L0',coordinateFrame:'prepared-sheet-pixels',width:500,height:400,modelVersion:'generated-test-fixture-no-model',pipelineVersion:'stage3-ui-test/1',image,originalImage:image,objects,reconstruction:{documentId:'generated-scale',floorId:'ground',metresPerPixel:.02,originM:[0,0],scaleStatus:'confirmed',scaleBasis:'generated test dimension',bindings}};
 await page.route('**/api/ai-plan',route=>{mockedRequests++;return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,house,reviewStore:{schemaVersion:1,sheets:[sheet],examples:[]}})});});
 await page.getByTestId('aiplan-open').click();await page.getByTestId('aiplan-file').setInputFiles({name:'generated-scale.png',mimeType:'image/png',buffer:bytes});await page.getByTestId('aiplan-width').fill('8m');await page.getByTestId('aiplan-read').click();
 const panel=page.getByTestId('aiplan-import').getByTestId('ai-detection-review');await panel.locator('summary').filter({hasText:'Drawing scale, alignment and legacy 3D links'}).click();await panel.getByLabel('Metres per pixel',{exact:true}).fill('.022');await panel.getByRole('button',{name:'Confirm scale and alignment (reprojects linked objects)',exact:true}).click();
 await page.getByTestId('aiplan-reviewed').check();await page.getByTestId('aiplan-apply').click();await page.getByTestId('aiplan-import').waitFor({state:'detached'});
 const saved=await exportedProject(page);assert.equal(saved.aiReview.examples.length,0);
 for(const wall of house.walls){const actual=saved.house.walls.find(w=>w.id===wall.id);for(const end of ['start','end'])for(let i=0;i<2;i++)assert.ok(Math.abs(actual[end][i]-wall[end][i]*1.1)<1e-6,'Final import must apply pending scale without object-edit events');}
 assert.ok(Math.abs(saved.house.openings[0].width-1.1)<1e-6);assert.equal(mockedRequests,1);assert.deepEqual(errors,[]);
 await page.reload();await page.getByTestId('nav-editor').click();assert.deepEqual((await exportedProject(page)).house,saved.house);
 const report={passed:true,source:'Generated test-only geometry; recognition response explicitly mocked',modelCalls:0,mockedRequests,scaleOnlyImportPassed:true,saveReloadPassed:true,errors};await writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}catch(error){if(page)await page.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});throw error;}
finally{if(browser)await browser.close();service.kill();await log.close();}
