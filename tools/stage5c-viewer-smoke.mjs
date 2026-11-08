/** Offline paired checkpoints: five image panels and two actual geometry canvases. */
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
await page.route(/^https?:/,route=>{remote.push(route.request().url());return route.abort();});
const loaded=()=>page.waitForFunction(()=>document.querySelectorAll('#panels img').length===5&&[...document.querySelectorAll('#panels img')].every(i=>i.complete&&i.naturalWidth));
try{
  await page.goto(pathToFileURL(path.join(directory,'index.html')).href);await loaded();
  assert.equal(await page.locator('#model option').count(),2);
  assert.equal(await page.locator('#example option').count(),report.models[0].examples.length);
  assert.equal(await page.locator('canvas').count(),2);
  const shared=report.models[0].examples.findIndex((r,i)=>r.houseValid&&report.models[1].examples[i].houseValid);
  assert.ok(shared>=0,'A shared valid reconstruction is required for the paired 3D test');
  await page.locator('#example').selectOption(String(shared));await loaded();
  const current=await page.locator('#example option:checked').innerText();
  const selectedPath=await page.locator('#panels img').nth(2).getAttribute('src');
  const comparisonPath=await page.locator('#panels img').nth(3).getAttribute('src');
  assert.match(selectedPath,new RegExp(report.models[0].runId));
  assert.match(comparisonPath,new RegExp(report.models[1].runId));
  const canvas=page.locator('#three');await canvas.scrollIntoViewIfNeeded();
  const before=await page.locator('canvas').evaluateAll(cs=>cs.map(c=>c.toDataURL()));
  const box=await canvas.boundingBox();await page.mouse.move(box.x+box.width/2,box.y+70);
  await page.mouse.down();await page.mouse.move(box.x+box.width/2+110,box.y+85);await page.mouse.up();
  const after=await page.locator('canvas').evaluateAll(cs=>cs.map(c=>c.toDataURL()));
  assert.notEqual(before[0],after[0]);assert.notEqual(before[1],after[1]);
  await page.locator('#model').selectOption('1');await loaded();
  assert.equal(await page.locator('#example option:checked').innerText(),current);
  assert.match(await page.locator('#panels img').nth(2).getAttribute('src'),new RegExp(report.models[1].runId));
  assert.match(await page.locator('#panels img').nth(3).getAttribute('src'),new RegExp(report.models[0].runId));
  await page.locator('#example').selectOption(String(report.models[0].examples.length-1));await loaded();
  await page.locator('#worst').check();await loaded();
  assert.equal(remote.length,0);assert.deepEqual(errors,[]);
  await page.screenshot({path:path.join(directory,'inspection.png'),fullPage:true});
  await writeFile(path.join(directory,'viewer-test.json'),JSON.stringify({passed:true,errors,remoteRequests:remote,
    examples:report.models[0].examples.length,checks:['two checkpoints','five paired image panels','two real HouseModel canvases',
      'synchronized orbit changes both canvases','correct baseline/candidate image association','same-example checkpoint switch','last example and error sorting','offline with no remote requests']},null,2));
  console.log('Stage 5C paired viewer passed',report.cohort);
}finally{await browser.close();}
