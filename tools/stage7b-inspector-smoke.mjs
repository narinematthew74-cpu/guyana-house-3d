import {createRequire} from 'node:module';
import {readdir,access,writeFile,mkdir} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const require=createRequire(path.join(root,'frontend/package.json'));const {chromium}=require('@playwright/test');
const work=path.join(root,'.verification/stage7b');const browser=await chromium.launch({headless:true});
const context=await browser.newContext({viewport:{width:1600,height:1100}});const errors=[],external=[],cases=[];
await context.route('**/*',route=>{const url=new URL(route.request().url());if(['file:','data:','blob:'].includes(url.protocol))return route.continue();external.push(url.href);return route.abort();});
try {
 for(const folder of (await readdir(path.join(work,'final'))).sort()){
  const file=path.join(work,'final',folder,'inspection.html');try{await access(file);}catch{continue;}
  const page=await context.newPage();page.on('pageerror',e=>errors.push({folder,message:e.message}));
  await page.goto(pathToFileURL(file).href);await page.waitForFunction(()=>window.stage7bInspection?.loaded===true);
  const info=await page.evaluate(()=>window.stage7bInspection);assert.equal(info.views,3);
  for(const mode of ['raw','candidates','loss','graph','A','B','T'])await page.locator('#mode').selectOption(mode);
  const canvas=page.locator('#view-T');const bounds=await canvas.boundingBox();await page.mouse.move(bounds.x+100,bounds.y+100);await page.mouse.down();await page.mouse.move(bounds.x+170,bounds.y+120);await page.mouse.up();
  const drawn=await canvas.evaluate(c=>{const a=c.getContext('2d').getImageData(0,0,c.width,c.height).data;return a.some((v,i)=>i%4===3&&v>0);});assert.ok(drawn);
  if(folder==='000'){await page.locator('#mode').selectOption('graph');await page.screenshot({path:path.join(work,'inspector.png'),fullPage:true});}
  cases.push({...info,folder});await page.close();
 }
 assert.ok(cases.length>0);assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 await writeFile(path.join(work,'inspector-test.json'),JSON.stringify({passed:true,cases,errors,external},null,2));console.log('Offline inspectors passed:',cases.length);
} finally {await browser.close();}
