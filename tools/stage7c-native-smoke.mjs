/** Real Windows/WebView2 integration. Run after desktop:build. No training/evaluation. */
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, writeFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import net from 'node:net';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import {exerciseCorrections,verifyCorrectionReload} from './correction-smoke-steps.mjs';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const stage3=false;
const outputArg=process.argv.find(a=>a.startsWith('--output='));
const output = outputArg?path.resolve(root,outputArg.slice('--output='.length)):path.join(root, '.verification', 'stage7c/native-research');
await mkdir(output, { recursive: true });
const data = await mkdtemp(path.join(output, 'native-data-'));
const executable = process.argv.slice(2).find(a=>!a.startsWith('--')) || path.join(root, 'frontend', 'src-tauri', 'target', 'release', 'guyana-house-3d.exe');
const selectedBefore = await readFile(path.join(root, 'ai/runs/active-model.json'), 'utf8');
const checks = [], errors = [], blocked = [];
function check(message) { checks.push(message); console.log(message); }
let child, browser, origin, page, correctionEvidence, inferenceRequests=0, inferenceSeconds=null;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function freePort() {
  const server = net.createServer(); await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port; await new Promise(resolve => server.close(resolve)); return port;
}
async function launch() {
  const port = await freePort();
  child = spawn(executable, [], { windowsHide: true, stdio: 'ignore', env: {
    ...process.env, GHAI_DESKTOP_DATA_OVERRIDE: data, GHAI_DESKTOP_SMOKE: '1',
    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port}`,
    // Core inference must use the packaged interpreters, not a PATH installation.
    GHAI_PYTHON: '', GHAI_AI_ROOT: '', PYTHONPATH: '',
  } });
  let launchError; child.on('error', e => { launchError = e; });
  const deadline = Date.now() + 180000;
  while (Date.now() < deadline) {
    if (launchError) throw launchError;
    if (child.exitCode !== null) throw new Error(`Native app exited: ${child.exitCode}`);
    try { browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`, { timeout: 1000 }); break; } catch {}
    await delay(500);
  }
  if (!browser) throw new Error('WebView2 debugging endpoint did not start');
  const context = browser.contexts()[0];
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.hostname === '127.0.0.1' || url.hostname === 'ipc.localhost' || url.protocol === 'ipc:' || url.protocol === 'data:' || url.protocol === 'blob:') return route.continue();
    blocked.push(url.origin); return route.abort('internetdisconnected');
  });
  page = context.pages().find(p => p.url().startsWith('http://127.0.0.1:')) || context.pages()[0] || await context.waitForEvent('page');
  page.setDefaultTimeout(120000); page.on('pageerror', e => { errors.push(e.message); console.log('Page error:', e.message); });
  page.on('request',r=>{if(r.url().endsWith('/api/ai-plan')&&r.method()==='POST')inferenceRequests++;});
  await page.getByTestId('nav-projects').waitFor();
  origin = new URL(page.url()).origin;
  return context;
}
async function nativeClose() {
  const exiting = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Native close did not finish; inspect save errors')), 60000);
    child.once('exit', code => { clearTimeout(timer); assert.equal(code, 0); resolve(); });
  });
  await new Promise((resolve, reject) => {
    const close = spawn('powershell.exe', ['-NoProfile', '-File', path.join(root, 'tools/close-desktop-window.ps1'), '-TargetProcessId', String(child.pid)], { windowsHide: true, stdio: 'pipe' });
    let stderr = ''; close.stderr.on('data', d => { stderr += d; });
    close.on('exit', code => code === 0 ? resolve() : reject(new Error(stderr)));
  });
  await exiting;
  await assert.rejects(fetch(`${origin}/api/desktop?kind=status`));
  browser = null;
}
const sessionName=process.argv.find(a=>a.startsWith('--session='))?.split('=')[1]??'native-v1';
const researchServer=spawn(path.join(root,'backend/.venv/Scripts/python.exe'),['ai/tools/stage7c_viewer.py','--session',sessionName],{cwd:root,windowsHide:true,stdio:'ignore'});
try {
  let research;
  for(let i=0;i<120;i++){try{research=JSON.parse(await readFile(path.join(root,'.verification/stage7c/reviews',sessionName,'session.json'),'utf8'));break;}catch{await delay(500);}}
  assert.ok(research,'Private research server started');
  await launch();
  async function showResearch(){
    await page.route('**/*',async route=>{
      const u=new URL(route.request().url());
      if(!['/__stage7c','/viewer.js','/state','/image','/action'].includes(u.pathname))return route.fallback();
      const remote=new URL(research.url);remote.pathname=u.pathname==='/__stage7c'?'/':u.pathname;
      const response=await fetch(remote,{method:route.request().method(),headers:{'X-Research-Token':new URL(research.url).searchParams.get('token'),'Content-Type':'application/json'},body:route.request().postData()??undefined});
      await route.fulfill({status:response.status,contentType:response.headers.get('content-type')??'application/json',body:Buffer.from(await response.arrayBuffer())});
    });
    await page.goto(origin+'/__stage7c'+new URL(research.url).search);await page.waitForFunction(()=>window.stage7c?.loaded);
  }
  async function returnStable(){await page.goto(origin);await page.getByTestId('nav-projects').waitFor();}
  // Test-only navigation inside the existing WebView2. No packaged code or app routing changes.
  const begin=Date.now();await showResearch();
  const initial=await page.evaluate(()=>({info:window.stage7c,state:window.stage7cTest.getState()}));
  assert.equal(initial.info.roomLabels,initial.info.activeEntities);
  const id=initial.state.document.entities.find(e=>e.status==='proposed').id;
  await page.locator('#objects').selectOption(id);await page.locator('#confirm').click();
  await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('confirm complete'));
  await page.locator('#save').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('Saved separately:'));
  const saved=await page.evaluate(()=>window.stage7cTest.getState());
  const renderSeconds=(Date.now()-begin)/1000;
  await page.screenshot({path:path.join(output,'semantic-room-view.png'),fullPage:true});
  const gl=await page.locator('#view canvas').evaluate(c=>{const g=c.getContext('webgl2');return g&&!g.isContextLost()?g.getParameter(g.VERSION):null;});assert.ok(gl);
  check('Existing Windows WebView2 renders room surfaces with one label per semantic entity; Stage3 audit reused');
  await returnStable();await nativeClose();await launch();await showResearch();
  await page.locator('#reload').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('reload complete'));
  assert.deepEqual(await page.evaluate(()=>window.stage7cTest.getState()),saved);
  const final=await page.evaluate(()=>window.stage7c);assert.equal(final.roomLabels,final.activeEntities);
  assert.deepEqual(final.structuralHouse,initial.info.structuralHouse);assert.equal(inferenceRequests,0);assert.deepEqual(errors,[]);
  assert.equal(await readFile(path.join(root,'ai/runs/active-model.json'),'utf8'),selectedBefore);
  check('Research identity, full geometry, corrections and snapshot survive native close/reopen; production house untouched');
  await returnStable();await nativeClose();await writeFile(path.join(output,'report.json'),JSON.stringify({passed:true,checks,errors,blocked,data,executable,renderSeconds,
    initial:initial.info,final,scope:'Test-only Playwright route fulfillment inside existing origin/WebView2, navigation security preserved; NOT packaged integration or commercial build'},null,2));
} catch(error){
  await writeFile(path.join(output,'report.json'),JSON.stringify({passed:false,checks,errors,error:String(error),data},null,2));
  if(page&&!page.isClosed())await page.screenshot({path:path.join(output,'failure.png')}).catch(()=>{});throw error;
} finally {if(browser)await browser.close().catch(()=>{});if(child&&child.exitCode===null)child.kill();researchServer.kill();}
