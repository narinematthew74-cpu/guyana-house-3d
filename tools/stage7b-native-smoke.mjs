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
const output = outputArg?path.resolve(root,outputArg.slice('--output='.length)):path.join(root, '.verification', 'stage7b/native-experimental');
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
try {
  await launch();
  const fixture=JSON.parse(await readFile(path.join(root,'.verification/stage7b/development/003/lineage-topology.json'),'utf8'));
  const wrapper=JSON.parse(await readFile(path.join(root,'.verification/stage7a/native-stable/browser-compatible.project.json'),'utf8'));
  wrapper.project.id='stage7b-private-render';wrapper.project.name='Stage7B research render';wrapper.project.house=fixture.output.house;
  // The old demo lot is unrelated to this drawing. Fit only the disposable test lot;
  // do not move, rescale or simplify any experimental building geometry.
  const points=[...fixture.output.house.walls.flatMap(w=>[w.start,w.end]),...fixture.output.house.rooms.flatMap(r=>r.polygon)];
  const xs=points.map(p=>p[0]),zs=points.map(p=>p[1]);const x0=Math.min(...xs)-20,x1=Math.max(...xs)+20,z0=Math.min(...zs)-20,z1=Math.max(...zs)+20;
  wrapper.project.site.lot.polygon=[[x0,z0],[x1,z0],[x1,z1],[x0,z1]];
  await page.getByTestId('nav-new').click();await page.getByTestId('new-name').fill('Temporary research profile');await page.getByTestId('new-create').click();
  await page.getByTestId('stage').locator('canvas').waitFor();await page.getByTestId('projects-menu').click();
  const begin=Date.now();
  await page.getByTestId('project-import-input').setInputFiles({name:'stage7b-research.project.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(wrapper))});
  await page.waitForFunction(()=>document.querySelector('[data-testid="project-name"]')?.value==='Stage7B research render');
  await page.getByTestId('save-status').filter({hasText:/^Saved$/}).waitFor();
  const stored=await page.evaluate(async()=> (await (await fetch('/api/desktop?kind=project&id=stage7b-private-render')).json()).project);
  assert.deepEqual(stored.house,fixture.output.house,'Native import must preserve actual experimental floor geometry');
  const gl=await page.getByTestId('stage').locator('canvas').evaluate(c=>{const g=c.getContext('webgl2');return g&&!g.isContextLost()?g.getParameter(g.VERSION):null;});assert.ok(gl);
  const renderSeconds=(Date.now()-begin)/1000;check('Experimental mesh parts import into unchanged packaged WebGL viewer without geometry changes');
  if(await page.getByTestId('toggle-roof').getAttribute('aria-pressed')==='true')await page.getByTestId('toggle-roof').click();
  await page.screenshot({path:path.join(output,'experimental-house.png')});
  const material=page.getByTestId('material-walls');const next=await material.locator('option').nth(1).getAttribute('value');await material.selectOption(next);
  await page.getByTestId('save-status').filter({hasText:/^Saved$/}).waitFor();
  await nativeClose();await launch();await page.getByTestId('nav-editor').click();
  await page.waitForFunction(()=>document.querySelector('[data-testid="project-name"]')?.value==='Stage7B research render');
  assert.equal(await page.getByTestId('material-walls').inputValue(),next);
  const reopened=await page.evaluate(async()=> (await (await fetch('/api/desktop?kind=project&id=stage7b-private-render')).json()).project);
  assert.deepEqual(reopened.house,fixture.output.house);assert.equal(inferenceRequests,0);assert.deepEqual(errors,[]);
  assert.equal(await readFile(path.join(root,'ai/runs/active-model.json'),'utf8'),selectedBefore);
  check('Disposable experimental house, floor geometry and material edits survive native close/reopen without inference');
  await nativeClose();
  await writeFile(path.join(output,'report.json'),JSON.stringify({passed:true,checks,errors,blocked,data,executable,renderSeconds,semanticRooms:Object.keys(fixture.output.roomGroups).length,meshParts:fixture.output.house.rooms.length,scope:'One smallest development render; not worst-case performance or deployment'},null,2));
} catch(error){
  await writeFile(path.join(output,'report.json'),JSON.stringify({passed:false,checks,errors,error:String(error),data},null,2));
  if(page&&!page.isClosed())await page.screenshot({path:path.join(output,'failure.png')}).catch(()=>{});throw error;
} finally {if(browser)await browser.close().catch(()=>{});if(child&&child.exitCode===null)child.kill();}
