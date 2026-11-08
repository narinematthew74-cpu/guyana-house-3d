/** Browser workflow regression check against the same production service bundle. */
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { mkdir, writeFile, open } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import net from 'node:net';
import path from 'node:path';
import assert from 'node:assert/strict';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const out = path.join(root, '.verification', 'desktop'); await mkdir(out, { recursive: true });
const reserve = net.createServer(); await new Promise(resolve => reserve.listen(0, '127.0.0.1', resolve));
const port = reserve.address().port; await new Promise(resolve => reserve.close(resolve));
const origin = `http://127.0.0.1:${port}`;
const log = await open(path.join(out, 'web-service.log'), 'w');
const service = spawn(process.execPath, ['server.js'], { cwd: path.join(root, 'frontend/src-tauri/runtime/frontend'), env: { ...process.env, HOSTNAME: '127.0.0.1', PORT: String(port), GHAI_DESKTOP: '0', NEXT_TELEMETRY_DISABLED: '1' }, windowsHide: true, stdio: ['ignore', log.fd, log.fd] });
let browser, page;
try {
  const deadline = Date.now() + 120000;
  while (true) { try { if ((await fetch(origin)).ok) break; } catch {} if (Date.now() > deadline) throw new Error('Browser service did not start'); await new Promise(resolve => setTimeout(resolve, 250)); }
  assert.equal((await fetch(`${origin}/api/desktop?kind=status`)).status, 404);
  browser = await chromium.launch({ headless: true }); page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.setDefaultTimeout(120000);
  const errors = []; page.on('pageerror', e => { errors.push(e.message); console.log('Page error:', e.message); });
  await page.goto(origin); await page.getByTestId('nav-new').click();
  await page.getByTestId('new-name').fill('Browser regression project'); await page.getByTestId('new-create').click();
  await page.getByTestId('stage').locator('canvas').waitFor();
  await page.getByTestId('project-name').fill('Browser project after editing'); await page.getByTestId('save-status').click();
  await page.getByTestId('save-status').filter({ hasText: /^Saved$/ }).waitFor();
  await page.reload(); await page.getByTestId('nav-editor').click();
  await page.waitForFunction(() => document.querySelector('[data-testid="project-name"]')?.value === 'Browser project after editing');
  await page.getByTestId('projects-menu').click();
  const downloading = page.waitForEvent('download'); await page.getByTestId('project-export').click();
  await (await downloading).saveAs(path.join(out, 'actual-browser-export.project.json'));
  await page.screenshot({ path: path.join(out, 'browser-editor.png') });
  assert.deepEqual(errors, []);
  const report = { passed: true, checks: ['Production browser UI and WebGL canvas mount', 'Browser project creation, editing, autosave and reload', 'Browser project export', 'Desktop-only storage API is unavailable in web mode', 'No uncaught page errors'] };
  await writeFile(path.join(out, 'web-report.json'), JSON.stringify(report, null, 2)); console.log(JSON.stringify(report, null, 2));
} catch (error) {
  if (page) { await page.screenshot({ path: path.join(out, 'web-failure.png') }).catch(() => {}); await writeFile(path.join(out, 'web-failure.html'), await page.content()); }
  throw error;
} finally { if (browser) await browser.close(); service.kill(); await log.close(); }
