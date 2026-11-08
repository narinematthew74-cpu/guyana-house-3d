import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const require=createRequire(path.resolve('frontend/package.json'));
const {chromium}=require('@playwright/test');
const directory=path.resolve('.verification/stage5e/detector-evaluation-v1');
const data=JSON.parse(await readFile(path.join(directory,'viewer-data.json'),'utf8'));
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1400,height:1000}}),errors=[],remote=[];
page.on('pageerror',e=>errors.push(String(e)));await page.route(/^https?:/,r=>{remote.push(r.request().url());return r.abort();});
const loaded=()=>page.waitForFunction(()=>document.querySelectorAll('#panels img').length===6&&[...document.querySelectorAll('#panels img')].every(i=>i.complete&&i.naturalWidth));
try{
 await page.goto(pathToFileURL(path.join(directory,'index.html')).href);await loaded();
 assert.equal(await page.locator('#example option').count(),76);
 for(const cohort of ['legacy','independent']){
  await page.locator('#cohort').selectOption(cohort);await loaded();
  for(const style of ['colorful','high_quality','high_quality_architectural']){
   await page.locator('#style').selectOption(style);await loaded();
   const expected=data.models[0].examples.filter(r=>r.cohort===cohort&&r.style===style);
   assert.equal(await page.locator('#example option').count(),expected.length);
   assert.match(await page.locator('#details').innerText(),new RegExp(cohort));
  }
  await page.locator('#style').selectOption('');
 }
 await page.locator('#cohort').selectOption('');await loaded();
 for(const failure of ['fp','fn']){
  await page.locator('#failure').selectOption(failure);
  const expected=data.models[0].examples.filter(r=>failure==='fp'?r.hasFalsePositives:r.hasMisses);
  assert.equal(await page.locator('#example option').count(),expected.length);
  if(expected.length)await loaded();
 }
 await page.locator('#failure').selectOption('');await loaded();
 await page.locator('#worst').check();await loaded();
 const unmatched=r=>Object.values(r.nativeScores.tiled).reduce((n,s)=>n+s.falsePositiveIds.length+s.missedIds.length,0);
 const worst=data.models[0].examples.toSorted((a,b)=>unmatched(b)-unmatched(a))[0];
 assert.equal(await page.locator('#example option').first().innerText(),worst.id);
 await page.locator('#worst').uncheck();await loaded();
 assert.equal(await page.locator('canvas').count(),2);
 const canvas=page.locator('#three');await canvas.scrollIntoViewIfNeeded();
 const before=await canvas.evaluate(c=>c.toDataURL());const bounds=await canvas.boundingBox();
 await page.mouse.move(bounds.x+250,bounds.y+80);await page.mouse.down();await page.mouse.move(bounds.x+330,bounds.y+95);await page.mouse.up();
 assert.notEqual(before,await canvas.evaluate(c=>c.toDataURL()));
 await page.locator('#example').selectOption('75');await loaded();
 assert.deepEqual(errors,[]);assert.equal(remote.length,0);
 await page.evaluate(()=>window.scrollTo(0,0));
 await page.screenshot({path:path.join(directory,'viewer-test.png'),fullPage:true});
 await writeFile(path.join(directory,'viewer-test.json'),JSON.stringify({passed:true,cases:76,errors,remoteRequests:remote,
  checks:['six original/truth/baseline/full/tiled/difference panels','six cohort/style combinations','FP and FN filters',
   'object error sorting','separately labelled baseline and experimental 3D','baseline geometry orbit','last case','offline without remote requests']},null,2));
 console.log('Stage5E inspector passed');
}finally{await browser.close();}
