import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {mkdir, readFile, readdir, writeFile} from 'node:fs/promises';
import {COHORTS, buildMeshAuditReport} from './stage7c-mesh-audit-report.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

export async function loadCohortInputs(work) {
  const cohorts = {}, inputErrors = [];
  for (const cohort of COHORTS) {
    const directory = path.join(work, `${cohort}-instances`);
    let folders;
    try {
      folders = await readdir(directory, {withFileTypes: true});
    } catch (error) {
      inputErrors.push({cohort, file: directory, error: `Cannot read cohort: ${error.message}`});
      continue;
    }
    cohorts[cohort] = [];
    for (const folder of folders.filter(item => item.isDirectory()).sort((a, b) => a.name.localeCompare(b.name))) {
      const file = path.join(directory, folder.name, 'identity.json');
      try {
        const document = JSON.parse(await readFile(file, 'utf8'));
        cohorts[cohort].push({index: folder.name, document});
      } catch (error) {
        inputErrors.push({cohort, index: folder.name, file, error: `Cannot read identity document: ${error.message}`});
      }
    }
  }
  return {cohorts, inputErrors};
}

export async function runMeshAudit(work = path.join(root, '.verification/stage7c')) {
  await mkdir(work, {recursive: true});
  const {cohorts, inputErrors} = await loadCohortInputs(work);
  let audit;
  if (Object.values(cohorts).some(documents => documents.length > 0)) {
    try {
      const {rolldown} = await import('../frontend/node_modules/rolldown/dist/index.mjs');
      const bundle = await rolldown({
        input: path.join(root, 'ai/experiments/stage7c/mesh-audit.ts'),
        resolve: {alias: {three: path.join(root, 'frontend/node_modules/three/build/three.module.js')}},
      });
      try {
        await bundle.write({file: path.join(work, 'mesh-audit.mjs'), format: 'es'});
      } finally {
        await bundle.close();
      }
      ({audit} = await import(pathToFileURL(path.join(work, 'mesh-audit.mjs'))));
    } catch (error) {
      inputErrors.push({error: `Cannot load mesh auditor: ${error.message}`});
    }
  }
  const report = buildMeshAuditReport(cohorts, audit, inputErrors);
  await writeFile(path.join(work, 'mesh-audit.json'), JSON.stringify(report, null, 2));
  return report;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const report = await runMeshAudit();
    console.log('Mesh audits:', report.results.length, 'failed:', report.results.filter(result => !result.passed).length, 'input errors:', report.inputErrors.length);
    for (const error of report.inputErrors) console.error(error.file ?? error.cohort ?? 'Mesh audit', error.error);
    if (!report.passed) process.exitCode = 1;
  } catch (error) {
    console.error('Mesh audit could not complete:', error.message);
    process.exitCode = 1;
  }
}
