import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
const directory=path.resolve('.verification/stage5g/evaluation-v2'),require=createRequire(path.resolve('frontend/package.json'));
const {chromium}=require('@playwright/test'),data=JSON.parse(await readFile(path.join(directory,'viewer-data.json'),'utf8'));
const browser=await chromium.launch({channel:'msedge',headless:true});const page=await browser.newPage({viewport:{width:1400,height:1000}}),errors=[],remote=[];
page.on('pageerror',e=>errors.push(String(e)));await page.route(/^https?:/,r=>{remote.push(r.request().url());return r.abort();});
const loaded=()=>page.waitForFunction(()=>document.querySelectorAll('#panels img').length===9&&[...document.querySelectorAll('#panels img')].every(i=>i.complete&&i.naturalWidth));
try{
 await page.goto(pathToFileURL(path.join(directory,'index.html')).href);await loaded();assert.equal(await page.locator('#example option').count(),76);
 for(const cohort of ['legacy','independent'])for(const style of ['colorful','high_quality','high_quality_architectural']){
  await page.locator('#cohort').selectOption(cohort);await page.locator('#style').selectOption(style);await loaded();
  assert.equal(await page.locator('#example option').count(),data.models[0].examples.filter(r=>r.cohort===cohort&&r.style===style).length);
 }
 await page.locator('#cohort').selectOption('');await page.locator('#style').selectOption('');await loaded();
 for(const mode of ['oracle-A','oracle-B','oracle-C','oracle-D','oracle-parent','hard','soft','ranking','review']){await page.locator('#strategy').selectOption(mode);await loaded();}
 await page.locator('#worst').check();await loaded();assert.equal(await page.locator('canvas').count(),2);
 const canvas=page.locator('#three');await canvas.scrollIntoViewIfNeeded();const before=await canvas.evaluate(c=>c.toDataURL()),b=await canvas.boundingBox();
 await page.mouse.move(b.x+300,b.y+100);await page.mouse.down();await page.mouse.move(b.x+400,b.y+110);await page.mouse.up();assert.notEqual(before,await canvas.evaluate(c=>c.toDataURL()));
 await page.locator('#worst').uncheck();await page.locator('#example').selectOption('75');await loaded();await page.evaluate(()=>window.scrollTo(0,0));
 assert.deepEqual(errors,[]);assert.equal(remote.length,0);await page.screenshot({path:path.join(directory,'viewer-test.png'),fullPage:true});
 await writeFile(path.join(directory,'viewer-test.json'),JSON.stringify({passed:true,cases:76,panels:9,errors,remoteRequests:remote,cohortStyleFilters:true,errorSorting:true,separateHouseViews:true,orbit:true},null,2));
 console.log('Stage5G offline inspector passed');
}finally{await browser.close();}
