import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, mkdir, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {COHORTS, buildMeshAuditReport} from '../stage7c-mesh-audit-report.mjs';
import {loadCohortInputs} from '../stage7c-mesh-audit.mjs';

const complete = () => Object.fromEntries(COHORTS.map(cohort => [cohort, [{index: '0', document: {source_id: cohort}}]]));
const passingAudit = () => ({passed: true, triangles: 2});

test('zero inputs and empty cohorts cannot pass', () => {
  for (const cohorts of [{}, Object.fromEntries(COHORTS.map(cohort => [cohort, []]))]) {
    const report = buildMeshAuditReport(cohorts, passingAudit);
    assert.equal(report.passed, false);
    assert.equal(report.results.length, 0);
    assert.equal(report.inputErrors.length, 3);
  }
});

test('all declared cohorts must have evidence', () => {
  const cohorts = complete();
  delete cohorts.final;
  const report = buildMeshAuditReport(cohorts, passingAudit);
  assert.equal(report.passed, false);
  assert.equal(report.inputErrors[0].cohort, 'final');
});

test('nonempty cohorts with passing audits can pass without fixed benchmark counts', () => {
  const report = buildMeshAuditReport(complete(), passingAudit);
  assert.equal(report.passed, true);
  assert.deepEqual(report.cohortCounts, {development: 1, regression: 1, final: 1});
  assert.equal(report.results.length, 3);
});

test('a failed geometric audit fails the report', () => {
  const report = buildMeshAuditReport(complete(), document => ({passed: document.source_id !== 'final'}));
  assert.equal(report.passed, false);
  assert.equal(report.results.filter(result => !result.passed).length, 1);
});

test('documents containing no render meshes cannot produce a passing audit', () => {
  const report = buildMeshAuditReport(complete(), () => ({passed: true, triangles: 0}));
  assert.equal(report.passed, false);
  assert.ok(report.inputErrors.some(error => error.error === 'No render triangles were audited'));
});

test('an invalid document or auditor failure is recorded as a failure', () => {
  for (const audit of [undefined, () => undefined, () => {throw new Error('Dangling surface owner');}]) {
    const report = buildMeshAuditReport(complete(), audit);
    assert.equal(report.passed, false);
    assert.equal(report.results.length, 3);
    assert.ok(report.results.every(result => !result.passed && result.error));
  }
});

async function withCohorts(t) {
  const work = await mkdtemp(path.join(tmpdir(), 'stage7c-mesh-audit-'));
  t.after(() => rm(work, {recursive: true, force: true}));
  for (const cohort of COHORTS) {
    const directory = path.join(work, `${cohort}-instances`, '0');
    await mkdir(directory, {recursive: true});
    await writeFile(path.join(directory, 'identity.json'), JSON.stringify({source_id: cohort}));
  }
  return work;
}

test('missing cohort directories produce clear failed reports', async t => {
  const work = await withCohorts(t);
  await rm(path.join(work, 'final-instances'), {recursive: true});
  const {cohorts, inputErrors} = await loadCohortInputs(work);
  const report = buildMeshAuditReport(cohorts, passingAudit, inputErrors);
  assert.equal(report.passed, false);
  assert.ok(report.inputErrors.some(error => error.cohort === 'final' && error.error.includes('Cannot read cohort')));
});

test('malformed JSON fails even if other cohorts have valid documents', async t => {
  const work = await withCohorts(t);
  await writeFile(path.join(work, 'final-instances/0/identity.json'), '{broken');
  const {cohorts, inputErrors} = await loadCohortInputs(work);
  const report = buildMeshAuditReport(cohorts, passingAudit, inputErrors);
  assert.equal(report.passed, false);
  assert.ok(report.inputErrors.some(error => error.file?.endsWith('identity.json') && error.error.includes('Cannot read identity document')));
});

test('unreadable identity paths fail with their filename', async t => {
  const work = await withCohorts(t);
  const identity = path.join(work, 'final-instances/0/identity.json');
  await rm(identity);
  await mkdir(identity);
  const {cohorts, inputErrors} = await loadCohortInputs(work);
  const report = buildMeshAuditReport(cohorts, passingAudit, inputErrors);
  assert.equal(report.passed, false);
  assert.ok(report.inputErrors.some(error => error.file === identity && error.error.includes('Cannot read identity document')));
});
