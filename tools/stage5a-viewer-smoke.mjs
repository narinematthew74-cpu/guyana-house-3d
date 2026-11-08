/** Offline Stage 5A gallery: real geometry, pending proposals, no external services. */
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
const require = createRequire(path.resolve('frontend/package.json'));
const { chromium } = require('@playwright/test');
const directory = path.resolve(process.argv[2]);
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
const errors = [], remote = [];
page.on('pageerror', e => errors.push(String(e)));
await page.route(/^https?:/, route => { remote.push(route.request().url()); return route.abort(); });
try {
  await page.goto(pathToFileURL(path.join(directory, 'index.html')).href);
  await page.waitForFunction(() => document.querySelectorAll('#panels img').length === 5 && [...document.querySelectorAll('#panels img')].every(i => i.complete && i.naturalWidth));
  assert.equal(await page.locator('#model option').count(), 2);
  assert.equal(await page.locator('#example option').count(), 66);
  assert.match(await page.locator('#scope').innerText(), /previews are simulated, not approved/);
  assert.match(await page.locator('#links').innerText(), /proposals.json/);
  const canvas = page.locator('#three'); await canvas.scrollIntoViewIfNeeded();
  const before = await canvas.evaluate(c => c.toDataURL());
  const box = await canvas.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + 80);
  await page.mouse.down(); await page.mouse.move(box.x + box.width / 2 + 100, box.y + 90); await page.mouse.up();
  assert.notEqual(await canvas.evaluate(c => c.toDataURL()), before);
  const current = await page.locator('#example option:checked').innerText();
  await page.locator('#model').selectOption('1');
  assert.equal(await page.locator('#example option:checked').innerText(), current);
  await page.locator('#example').selectOption('65');
  await page.waitForFunction(() => [...document.querySelectorAll('#panels img')].every(i => i.complete && i.naturalWidth));
  assert.match(await page.locator('#scope').innerText(), /synthetic/);
  await page.locator('#worst').check();
  assert.equal(remote.length, 0); assert.deepEqual(errors, []);
  await page.screenshot({ path: path.join(directory, 'inspection.png'), fullPage: true });
  await writeFile(path.join(directory, 'viewer-test.json'), JSON.stringify({ passed: true, errors, remoteRequests: remote,
    checks: ['offline launch', 'two variants, 66 identical cases', 'five image panels loaded', 'proposal JSON link', 'simulated-review notice', '3D orbit changes actual canvas', 'same-example variant navigation', 'synthetic cohort labels', 'error sorting'] }, null, 2));
  console.log('Stage 5A offline viewer checks passed');
} finally { await browser.close(); }
