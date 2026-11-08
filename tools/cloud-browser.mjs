// Controlled integration test of the real auth SDK, Next routes, cookies and editor.
// The local service below is a test double, not live Supabase or proof of database RLS.
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const records = new Map();
const feedback = new Map();
const users = new Map();
const checks = [];
const origin = 'http://127.0.0.1:3101';
const serviceUrl = 'http://127.0.0.1:3400';
const encode = (data) => Buffer.from(JSON.stringify(data)).toString('base64url');
function user(email) {
  if (!users.has(email)) users.set(email, { id: `user-${users.size + 1}`, aud: 'authenticated', role: 'authenticated', email, email_confirmed_at: new Date().toISOString(), app_metadata: {}, user_metadata: {}, identities: [], created_at: new Date().toISOString() });
  return users.get(email);
}
function session(account) {
  const access_token = `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode({ sub: account.id, email: account.email, aud: 'authenticated', role: 'authenticated', exp: Math.floor(Date.now() / 1000) + 3600 })}.test-signature`;
  return { access_token, refresh_token: account.id, token_type: 'bearer', expires_in: 3600, user: account };
}
const service = createServer(async (request, response) => {
  response.setHeader('Access-Control-Allow-Origin', origin);
  response.setHeader('Access-Control-Allow-Headers', '*');
  response.setHeader('Access-Control-Allow-Methods', 'GET,POST,PATCH,DELETE,OPTIONS');
  response.setHeader('Content-Type', 'application/json');
  const reply = (status, data) => { response.statusCode = status; response.end(JSON.stringify(data)); };
  if (request.method === 'OPTIONS') return reply(200, {});
  const url = new URL(request.url, serviceUrl);
  let text = ''; for await (const chunk of request) text += chunk;
  const body = text ? JSON.parse(text) : null;
  let account = null;
  try {
    const claims = JSON.parse(Buffer.from((request.headers.authorization ?? '').split('.')[1], 'base64url').toString());
    account = [...users.values()].find((item) => item.id === claims.sub);
  } catch { /* no signed-in test account */ }
  if (url.pathname === '/auth/v1/token') {
    const next = body.email ? user(body.email) : [...users.values()].find((item) => item.id === body.refresh_token);
    return reply(next ? 200 : 401, next ? session(next) : { message: 'Invalid test session' });
  }
  if (url.pathname === '/auth/v1/user') return reply(account ? 200 : 401, account ?? { message: 'Not signed in' });
  if (url.pathname === '/auth/v1/logout') return reply(200, {});
  if (url.pathname === '/rest/v1/ai_feedback_submissions') {
    if (!account) return reply(401, {message:'Not signed in'});
    const id=url.searchParams.get('id')?.replace(/^eq\./,'');
    if(url.searchParams.get('owner_id')&&url.searchParams.get('owner_id')!==`eq.${account.id}`)return reply(403,{});
    const key=`${account.id}:${id??body?.id}`;
    let rows=[...feedback.values()].filter(row=>row.owner_id===account.id&&(!id||row.id===id));
    if(request.method==='POST') {
      if(feedback.has(key))return reply(409,{code:'23505',message:'Duplicate'});
      feedback.set(key,body);rows=[body];
    } else if(request.method==='PATCH') {
      const current=feedback.get(key);
      rows=current?[{...current,...body,assets:{}}]:[];
      if(rows.length)feedback.set(key,rows[0]);
    }
    const fields=url.searchParams.get('select')?.split(',');
    if(fields)rows=rows.map(row=>Object.fromEntries(fields.map(field=>[field,row[field]])));
    const single=request.headers.accept?.includes('vnd.pgrst.object');
    return reply(request.method==='POST'?201:200,single?rows[0]??null:rows);
  }
  if (url.pathname === '/rest/v1/projects') {
    if (!account) return reply(401, { message: 'Not signed in' });
    const id = url.searchParams.get('id')?.replace(/^eq\./, '');
    const revision = Number(url.searchParams.get('revision')?.replace(/^eq\./, ''));
    if (url.searchParams.get('owner_id') && url.searchParams.get('owner_id') !== `eq.${account.id}`) return reply(403, {});
    const key = `${account.id}:${id ?? body?.id}`;
    const current = records.get(key);
    if (request.method === 'GET') {
      const rows = [...records.values()].filter((item) => item.owner_id === account.id && (!id || item.id === id));
      // PostgREST maybeSingle requests use object Accept for GET and array responses for writes.
      return reply(200, request.headers.accept?.includes('vnd.pgrst.object') ? rows[0] ?? null : rows);
    }
    if (request.method === 'POST') {
      if (current) return reply(409, { code: '23505', message: 'Duplicate' });
      const row = { ...body, created_at: new Date().toISOString() }; records.set(key, row); return reply(201, [row]);
    }
    if (request.method === 'PATCH') {
      if (!current || current.revision !== revision) return reply(200, []);
      const row = { ...current, ...body }; records.set(key, row); return reply(200, [row]);
    }
    if (request.method === 'DELETE') {
      if (!current || current.revision !== revision) return reply(200, []);
      records.delete(key); return reply(200, [{ id }]);
    }
  }
  return reply(404, { message: 'Test endpoint not implemented' });
});
await new Promise((resolve) => service.listen(3400, '127.0.0.1', resolve));
const next = spawn(process.execPath, [require.resolve('next/dist/bin/next'), 'dev', '--port', '3101'], {
  cwd: path.join(root, 'frontend'), windowsHide: true,
  env: { ...process.env, NEXT_PUBLIC_SUPABASE_URL: serviceUrl, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: 'test-publishable-key', APP_ORIGIN: origin, GHAI_REQUIRE_AUTH: 'on', NEXT_TELEMETRY_DISABLED: '1' },
  stdio: ['ignore', 'pipe', 'pipe'],
});
let output = '';
next.stdout.on('data', (chunk) => { output = (output + chunk).slice(-4000); });
next.stderr.on('data', (chunk) => { output = (output + chunk).slice(-4000); });
let browser;
let activePage;
const browserErrors = [];
try {
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => { clearInterval(poll); reject(new Error('Test app did not start: ' + output)); }, 60000);
    const poll = setInterval(() => { if (output.includes('Ready in')) { clearTimeout(timer); clearInterval(poll); resolve(); } }, 200);
    next.once('exit', (code) => { clearTimeout(timer); clearInterval(poll); reject(new Error(`Test app exited ${code}: ${output}`)); });
  });
  browser = await chromium.launch({ headless: true });
  const first = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
  const page = await first.newPage();
  activePage = page;
  const errors = browserErrors; page.on('pageerror', (error) => errors.push(error.message));
  page.setDefaultTimeout(30000);
  await page.goto(origin);
  await page.getByTestId('nav-settings').click();
  await page.getByLabel('Email', { exact: true }).fill('owner-a@example.test');
  await page.getByLabel('Password', { exact: true }).fill('Browser-test-password-123');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.getByRole('heading', { name: 'owner-a@example.test', exact: true }).waitFor();
  checks.push('Real Supabase SDK sign-in persists cookies and switches repositories');
  await page.getByTestId('nav-new').click();
  await page.getByTestId('new-name').fill('Cloud browser integration house');
  await page.getByTestId('new-add-aiplan').click();
  await page.getByTestId('aiplan-file').setInputFiles(path.join(root, 'ai/datasets/real-eval/images/RP-001.png'));
  await page.getByTestId('aiplan-width').fill('40ft');
  const inference = page.waitForResponse((response) => response.url().endsWith('/api/ai-plan'), { timeout: 240000 });
  await page.getByTestId('aiplan-read').click();
  const prediction = await (await inference).json();
  if (!prediction.ok || !prediction.reviewStore?.sheets?.length) throw new Error('Authenticated real inference failed');
  await page.getByTestId('ai-detection-review').locator('svg image').waitFor();
  await page.getByTestId('aiplan-reviewed').check();
  await page.getByTestId('aiplan-apply').click();
  await page.getByTestId('new-create').click();
  await page.getByTestId('project-name').waitFor();
  const projectRow = [...records.values()].find((item) => item.name === 'Cloud browser integration house');
  if (!projectRow || projectRow.owner_id !== 'user-1') throw new Error('No private cloud project was saved');
  if (!Object.values(projectRow.assets ?? {}).some((image) => image.startsWith('data:image/png;base64,'))) throw new Error('Cloud save omitted the prepared source drawing');
  checks.push('Editor creates a cloud project through authenticated Next route');
  checks.push('Account-required real inference and prepared source-image cloud transfer');
  await page.getByTestId('project-name').fill('Cloud renamed house');
  await page.getByTestId('project-name').press('Enter');
  await page.waitForFunction(() => document.querySelector('[data-testid="save-status"]')?.textContent === 'Saved');
  await page.reload();
  await page.getByTestId('project-name').waitFor();
  if (await page.getByTestId('project-name').inputValue() !== 'Cloud renamed house') throw new Error('Cloud rename did not survive reload');
  checks.push('Cloud edit, revision update and reload preserve the canonical project');
  await page.getByText('AI feedback and training examples',{exact:true}).click();
  const review=page.getByTestId('ai-detection-review');
  const detected=prediction.reviewStore.sheets[0].objects[0];
  await review.getByLabel('Select detection',{exact:true}).selectOption(detected.id);
  await review.getByLabel('Class',{exact:true}).selectOption('door');
  await review.getByRole('button',{name:'Save correction',exact:true}).click();
  const contribute=page.getByRole('region',{name:'Help improve the AI'});
  if(!await contribute.getByRole('button',{name:'Contribute corrections',exact:true}).isDisabled())throw new Error('Contribution allowed without consent');
  await contribute.getByRole('checkbox').nth(0).check();
  await contribute.getByRole('checkbox').nth(1).check();
  await contribute.getByRole('checkbox').nth(2).check();
  await contribute.getByRole('button',{name:'Contribute corrections',exact:true}).click();
  await contribute.getByText(/Contribution received for review/).waitFor();
  const contributed=[...feedback.values()][0];
  if(!contributed||contributed.owner_id!=='user-1'||contributed.review.examples[0].reviewer!=='user-1'||contributed.review.examples[0].validationStatus!=='pending')throw new Error('Contribution lost authenticated pending provenance');
  await contribute.getByRole('button',{name:'Withdraw contribution',exact:true}).click();
  await contribute.getByText(/Contribution withdrawn from future/).waitFor();
  if(feedback.get(`user-1:${contributed.id}`).status!=='withdrawn')throw new Error('Withdrawal not persisted');
  if(!await contribute.getByRole('button',{name:'Contribute corrections',exact:true}).isDisabled())throw new Error('Withdrawal did not reset consent');
  for(let i=0;i<3;i++)await contribute.getByRole('checkbox').nth(i).check();
  await contribute.getByRole('button',{name:'Contribute corrections',exact:true}).click();
  await contribute.getByText(/Contribution received for review/).waitFor();
  const renewed=[...feedback.values()].find(row=>row.id!==contributed.id);
  if(!renewed||renewed.status!=='pending')throw new Error('Re-contribution reused a withdrawn receipt');
  await contribute.getByRole('button',{name:'Withdraw contribution',exact:true}).click();
  await contribute.getByText(/Contribution withdrawn from future/).waitFor();
  checks.push('Consent-gated correction contribution, withdrawal and fresh permitted re-contribution');
  // These contexts share one software GPU; release the first 3D scene before
  // simulating another device's renderer.
  await first.close();
  const fresh = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
  const freshPage = await fresh.newPage();
  activePage = freshPage;
  await freshPage.goto(origin); await freshPage.getByTestId('nav-settings').click();
  await freshPage.getByLabel('Email', { exact: true }).fill('owner-a@example.test');
  await freshPage.getByLabel('Password', { exact: true }).fill('Browser-test-password-123');
  await freshPage.getByRole('button', { name: 'Sign in', exact: true }).click();
  await freshPage.getByRole('heading', { name: 'owner-a@example.test', exact: true }).waitFor();
  await freshPage.getByTestId('nav-editor').click();
  await freshPage.getByText('AI feedback and training examples', { exact: true }).click();
  await freshPage.getByTestId('ai-detection-review').locator('svg image').waitFor();
  const decoded = await freshPage.getByTestId('ai-detection-review').locator('svg image').evaluate(async (element) => {
    const image = new Image(); image.src = element.getAttribute('href'); await image.decode(); return image.naturalWidth;
  });
  if (!decoded) throw new Error('Cloud source drawing did not decode in a fresh browser');
  checks.push('Fresh browser restores the private project and decodes its source drawing');
  await freshPage.getByTestId('nav-settings').click();
  activePage = freshPage;
  const second = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
  const other = await second.newPage();
  await other.goto(origin); await other.getByTestId('nav-settings').click();
  await other.getByLabel('Email', { exact: true }).fill('owner-b@example.test');
  await other.getByLabel('Password', { exact: true }).fill('Browser-test-password-123');
  await other.getByRole('button', { name: 'Sign in', exact: true }).click();
  await other.getByRole('heading', { name: 'owner-b@example.test', exact: true }).waitFor();
  await other.getByTestId('nav-projects').click();
  if (await other.getByText('Cloud renamed house', { exact: true }).count()) throw new Error('Other account sees first account project');
  const isolation = await other.evaluate(async (id) => (await fetch(`/api/cloud/projects?id=${id}`)).status, projectRow.id);
  if (isolation !== 404) throw new Error('Cross-account project read was not rejected');
  checks.push('Second account cannot list or fetch the first account project in controlled integration');
  const ownFeedback=await other.evaluate(async()=>(await(await fetch('/api/cloud/feedback')).json()).submissions);
  if(ownFeedback.length)throw new Error('Other account sees contributed feedback');
  checks.push('Second account cannot list the first account training contributions');
  await freshPage.getByRole('button', { name: 'Sign out', exact: true }).click();
  await freshPage.getByRole('heading', { name: 'Sign in', exact: true }).waitFor();
  if (await freshPage.evaluate(async () => (await fetch('/api/cloud/projects')).status) !== 401) throw new Error('Cloud access survived sign-out');
  checks.push('Sign-out removes access to cloud routes');
  if (errors.length) throw new Error(errors.join('\n'));
  mkdirSync(path.join(root, '.verification'), { recursive: true });
  const report = { status: 'PASS', service: 'controlled local test double; live Supabase/RLS not verified', checks };
  writeFileSync(path.join(root, '.verification/cloud-browser.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
} catch (error) {
  console.error(String(error));
  console.error(output);
  if (activePage) {
    mkdirSync(path.join(root, '.verification'), { recursive: true });
    await activePage.screenshot({ path: path.join(root, '.verification/cloud-browser-failure.png'), timeout: 3000 }).catch(() => undefined);
    console.error((await activePage.locator('body').innerText({ timeout: 3000 }).catch(() => '')).slice(0, 1500));
    console.error(browserErrors);
  }
  throw error;
} finally {
  await browser?.close(); next.kill(); service.close();
}
