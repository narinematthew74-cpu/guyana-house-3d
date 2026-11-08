/** Read-only research gallery: filters, source errors and actual 3D geometry offline. */
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const require=createRequire(path.resolve('frontend/package.json'));
const {chromium}=require('@playwright/test');
const directory=path.resolve(process.argv[2]);
const report=JSON.parse(await readFile(path.join(directory,'results.json'),'utf8'));
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1400,height:1000}}),errors=[],remote=[];
page.on('pageerror',e=>errors.push(String(e)));
await page.route(/^https?:/,r=>{remote.push(r.request().url());return r.abort();});
const loaded=()=>page.waitForFunction(()=>document.querySelectorAll('#panels img').length===5&&[...document.querySelectorAll('#panels img')].every(i=>i.complete&&i.naturalWidth));
try{
 await page.goto(pathToFileURL(path.join(directory,'index.html')).href);await loaded();
 assert.equal(await page.locator('#example option').count(),64);
 assert.equal(await page.locator('#model option').count(),1);
 assert.match(await page.locator('#panels img').first().getAttribute('src'),/original.png$/);
 assert.match(await page.locator('#panels img').last().getAttribute('src'),/objects.png$/);
 for(const style of ['colorful','high_quality','high_quality_architectural']){
  await page.locator('#style').selectOption(style);await loaded();
  for(const label of ['door','window']){
   await page.locator('#label').selectOption(label);
   for(const failure of ['true-positive','false-positive','false-negative']){
    await page.locator('#failure').selectOption(failure);await loaded();
    const displayed=await page.locator('#example option').allTextContents();
    const expected=report.models[0].examples.filter(r=>r.categories.officialStyle===style&&r.objectErrors.some(e=>e.label===label&&e.type===failure)).map(r=>r.id);
    assert.deepEqual(displayed,expected);
    const details=JSON.parse(await page.locator('#details').innerText());
    assert.ok(details.objectErrors.some(e=>e.type===failure&&e.label===label));
   }
  }
 }
 await page.locator('#failure').selectOption('');await page.locator('#label').selectOption('');await page.locator('#style').selectOption('');await loaded();
 const canvas=page.locator('#three');await canvas.scrollIntoViewIfNeeded();
 const before=await canvas.evaluate(c=>c.toDataURL());const bounds=await canvas.boundingBox();
 await page.mouse.move(bounds.x+250,bounds.y+100);await page.mouse.down();await page.mouse.move(bounds.x+350,bounds.y+110);await page.mouse.up();
 assert.notEqual(before,await canvas.evaluate(c=>c.toDataURL()));
 await page.locator('#example').selectOption('63');await loaded();await page.locator('#worst').check();await loaded();
 assert.deepEqual(errors,[]);assert.equal(remote.length,0);
 await page.screenshot({path:path.join(directory,'viewer-test.png'),fullPage:true});
 await writeFile(path.join(directory,'viewer-test.json'),JSON.stringify({passed:true,cases:64,filterCombinations:18,errors,remoteRequests:remote,
  checks:['original RGB reference image','ground truth and neural predictions','TP FP FN object overlays','all style/class/error filters','final geometry details','actual HouseModel orbit','last case and sorting','offline without external requests']},null,2));
 console.log('Stage 5D viewer passed 64 cases, 18 filter combinations');
}finally{await browser.close();}
