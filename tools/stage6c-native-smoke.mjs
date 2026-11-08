/** Real Windows/WebView2 integration against a private debug build. No training. */
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile, writeFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import net from 'node:net';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import {exerciseComparison} from './stage6c-comparison-steps.mjs';
import {exerciseCorrections,verifyCorrectionReload} from './correction-smoke-steps.mjs';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const stage3=true;
const research=!process.argv.includes('--stable');
process.env.NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON=research?'1':'0';process.env.GHAI_RESEARCH_COMPARISON=research?'1':'0';
const outputArg=process.argv.find(a=>a.startsWith('--output='));
const output = outputArg?path.resolve(root,outputArg.slice('--output='.length)):path.join(root, '.verification', 'stage6c/native-research-v1');
await mkdir(output, { recursive: true });
const data = await mkdtemp(path.join(output, 'native-data-'));
const executable = process.argv.slice(2).find(a=>!a.startsWith('--')) || path.join(root, 'frontend', 'src-tauri', 'target', 'debug', 'guyana-house-3d.exe');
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
  const context = await launch(); check('Native Tauri/WebView2 launch using development Node and Python');
  assert.equal((await fetch(`${origin}/api/desktop?kind=projects`)).status, 401);
  const cookies = await context.cookies();
  const cookie = cookies.filter(c => c.name === 'gh3d-desktop').map(c => `${c.name}=${c.value}`).join('; ');
  assert.ok(cookie);
  assert.equal((await fetch(`${origin}/api/desktop?kind=projects`, { headers: { Cookie: cookie, Origin: 'https://untrusted.invalid' } })).status, 403);
  check('Unauthenticated and cross-origin local-service requests refused');
  await page.getByTestId('nav-new').click();
  await page.getByTestId('new-name').fill('Desktop sample'); await page.getByTestId('new-create').click();
  await page.getByTestId('stage').locator('canvas').waitFor();
  await page.getByTestId('projects-menu').click();
  const downloadEvent = page.waitForEvent('download'); await page.getByTestId('project-export').click();
  const download = await downloadEvent; const exported = path.join(output, 'browser-compatible.project.json');
  await download.saveAs(exported);
  const document = JSON.parse(await readFile(path.join(output, 'actual-browser-export.project.json'), 'utf8').catch(() => readFile(exported, 'utf8')));
  const id = `p-browser-migration-${Date.now()}`;
  document.project.id = id; document.project.name = 'Migrated browser project';
  // Older browser exports can be bare ProjectModels; use the existing migration path.
  await page.getByTestId('project-import-input').setInputFiles({ name: 'browser-export.project.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(document.project)) });
  await page.getByTestId('project-name').waitFor();
  await page.waitForFunction(() => document.querySelector('[data-testid="project-name"]')?.value === 'Migrated browser project');
  check('Export, browser-project migration and disk project creation');
  await page.getByTestId('aiplan-open').click();
  if(!research){assert.equal(await page.getByTestId('research-compare').count(),0);assert.equal(await page.evaluate(async()=> (await fetch('/api/research-comparison',{method:'POST'})).status),404);check('Default development runtime hides comparison and refuses its endpoint');}
  await page.getByTestId('aiplan-file').setInputFiles(path.join(root, 'ai/datasets/real-eval/images/RP-003.png'));
  await page.getByTestId('aiplan-width').fill('36ft');
  const inferenceResponse = page.waitForResponse(r => r.url().endsWith('/api/ai-plan'), { timeout: 240000 });
  const inferenceStart = Date.now();
  await page.getByTestId('aiplan-read').click();
  const response = await inferenceResponse;
  inferenceSeconds = (Date.now()-inferenceStart)/1000;
  assert.equal(response.status(), 200, `Inference response after ${inferenceSeconds}s: ${await response.text()}`);
  const result = await response.json(); assert.equal(result.ok, true, JSON.stringify(result.problems));
  assert.equal(result.model.run, JSON.parse(selectedBefore).runId);
  await writeFile(path.join(output, 'inference-summary.json'), JSON.stringify({ ok: result.ok, objects: result.objects, model: result.model, scale: result.scale, warnings: result.warnings }, null, 2));
  await page.getByTestId('aiplan-reviewed').check(); await page.getByTestId('aiplan-apply').click();
  await page.getByTestId('aiplan-import').waitFor({ state: 'detached' });
  check('Offline image import, real local CPU inference, review and 3D application');
  const material = page.getByTestId('material-walls');
  const nextMaterial = await material.locator('option').nth(1).getAttribute('value');
  await material.selectOption(nextMaterial);
  await page.getByTestId('save-status').filter({ hasText: /^Saved$/ }).waitFor();
  const gl = await page.getByTestId('stage').locator('canvas').evaluate(canvas => {
    const gl = canvas.getContext('webgl2'); return gl && !gl.isContextLost() ? gl.getParameter(gl.VERSION) : null;
  }); assert.ok(gl, 'A live WebGL context is required');
  await page.screenshot({ path: path.join(output, 'native-editor.png') });
  check(`3D WebGL rendering and material editing (${gl})`);
  if(stage3){correctionEvidence=await exerciseCorrections(page,result,path.join(root,'ai/datasets/real-eval/images/RP-003.png'),output);check('Direct correction, stable 3D updates, undo/redo, invalid-geometry recovery, pointer drawing and original-image export');assert.equal(inferenceRequests,1,'Corrections must not rerun inference');}
  if(research)await exerciseComparison(page,root,output);
  // Delay autosave so the native WM_CLOSE test cannot accidentally pass just because
  // PowerShell startup took longer than the normal 800ms debounce.
  await page.evaluate(() => {
    const original = window.setTimeout.bind(window);
    window.setTimeout = (handler, delay, ...args) => original(handler, delay === 800 ? 60000 : delay, ...args);
  });
  await page.getByTestId('project-name').fill('Saved during native close');
  await page.getByTestId('project-name').press('Enter');
  const beforeClose = await page.evaluate(async id => (await (await fetch(`/api/desktop?kind=project&id=${encodeURIComponent(id)}`)).json()).project.name, id);
  assert.equal(beforeClose, 'Migrated browser project', 'The close test must begin with a genuinely pending edit');
  await nativeClose();
  check('Native WM_CLOSE waits for pending edits and stops the private service');
  await launch(); await page.getByTestId('nav-editor').click();
  await page.waitForFunction(() => document.querySelector('[data-testid="project-name"]')?.value === 'Saved during native close');
  if(stage3){await verifyCorrectionReload(page,correctionEvidence);check('Correction geometry, history and exact original drawing bytes survive native close/reopen');assert.equal(inferenceRequests,1);}
  assert.equal(await page.getByTestId('material-walls').inputValue(), nextMaterial);
  const reviewSummary=page.locator('summary').filter({hasText:'AI feedback and training examples'});
  if(await reviewSummary.locator('..').getAttribute('open')===null)await reviewSummary.click();
  const image = page.getByTestId('ai-detection-review').locator('svg image'); await image.waitFor();
  assert.equal(await image.evaluate(async element => {
    const image = new Image(); image.src = element.getAttribute('href'); await image.decode(); return image.naturalWidth > 0;
  }), true);
  check('App restart restores project, materials, last-project setting and prepared drawing bytes');
  await page.getByTestId('nav-settings').click();
  await page.getByLabel('Recover a previous save').selectOption(id);
  const version = page.getByLabel('Saved version'); await version.locator('option').nth(1).waitFor({ state: 'attached' });
  await version.selectOption(await version.locator('option').nth(1).getAttribute('value'));
  await page.getByRole('button', { name: 'Restore selected version' }).click();
  await page.getByRole('status').filter({ hasText: 'Restored' }).waitFor();
  check('Previous project version restored through Settings');
  await nativeClose();
  const files = await readdir(path.join(data, 'projects')); assert.ok(files.every(f => /^[a-f\d]{64}\.json$/.test(f)));
  assert.equal(await readFile(path.join(root, 'ai/runs/active-model.json'), 'utf8'), selectedBefore);
  assert.deepEqual(errors, []);
  check('Selected model unchanged; no uncaught page errors; external browser requests blocked');
  await writeFile(path.join(output, 'report.json'), JSON.stringify({ passed: true, checks, blocked, data, executable, inferenceSeconds }, null, 2));
  console.log(JSON.stringify({ passed: true, checks, data }, null, 2));
} catch (error) {
  await writeFile(path.join(output, 'report.json'), JSON.stringify({ passed: false, checks, errors, error: String(error), data, executable, inferenceSeconds }, null, 2));
  if (page && !page.isClosed()) await page.screenshot({ path: path.join(output, 'failure.png') }).catch(() => {});
  throw error;
} finally {
  if (browser) await browser.close().catch(() => {});
  if (child && child.exitCode === null) child.kill();
}
