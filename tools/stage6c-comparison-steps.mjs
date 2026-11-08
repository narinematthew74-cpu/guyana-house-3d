/** Native research acceptance: use real inference and compare complete project exports. */
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {exportedProject} from './correction-smoke-steps.mjs';
export async function exerciseComparison(page,root,output){
  const before=await exportedProject(page);let calls=0;const listener=r=>{if(r.url().endsWith('/api/research-comparison')&&r.method()==='POST')calls++;};page.on('request',listener);
  await page.getByTestId('aiplan-open').click();const original=path.join(root,'ai/datasets/real-eval/images/RP-003.png');await page.getByTestId('aiplan-file').setInputFiles(original);
  await page.getByTestId('research-compare').click();await page.getByTestId('comparison-width').fill('15');await page.getByTestId('comparison-scale').check();
  const pending=page.waitForResponse(r=>r.url().endsWith('/api/research-comparison'),{timeout:300000});const start=Date.now();await page.getByTestId('comparison-run').click();const response=await pending,reply=await response.json();assert.equal(response.status(),200,JSON.stringify(reply));
  assert.equal(reply.sourceSha256,createHash('sha256').update(await readFile(original)).digest('hex'));assert.equal(reply.coverage.coveredPixels,2500*2260);assert.equal(reply.coverage.sourceCrop,null);
  await page.getByTestId('comparison-production').locator('canvas').waitFor();await page.getByTestId('comparison-experimental').locator('canvas').waitFor();
  await page.waitForFunction(()=>{const cs=[...document.querySelectorAll('[data-testid="research-comparison"] canvas')];return cs.length===2&&cs.every(c=>c.dataset.comparisonCamera)&&cs[0].dataset.comparisonCamera===cs[1].dataset.comparisonCamera;});
  const previewSeconds=(Date.now()-start)/1000;const canvas=page.getByTestId('comparison-production').locator('canvas');await canvas.scrollIntoViewIfNeeded();const old=await canvas.getAttribute('data-comparison-camera'),box=await canvas.boundingBox();
  await page.mouse.move(box.x+box.width/2,box.y+120);await page.mouse.down();await page.mouse.move(box.x+box.width/2+70,box.y+140,{steps:8});await page.mouse.up();
  await page.waitForFunction(previous=>{const cs=[...document.querySelectorAll('[data-testid="research-comparison"] canvas')];return cs.length===2&&cs[0].dataset.comparisonCamera!==previous&&cs[0].dataset.comparisonCamera===cs[1].dataset.comparisonCamera;},old);
  for(const mode of ['production','experimental','both'])await page.getByTestId('comparison-mode').selectOption(mode);
  assert.equal(calls,1,'Switching previews must reuse cached inference');assert.equal(await page.getByTestId('comparison-feedback').isEnabled(),false);
  await page.getByTestId('comparison-consent').check();const download=page.waitForEvent('download');await page.getByTestId('comparison-feedback').click();const file=await download;await file.saveAs(path.join(output,'consented-research-feedback.json'));const feedback=JSON.parse(await readFile(path.join(output,'consented-research-feedback.json'),'utf8'));
  assert.equal(feedback.trainingApproved,false);assert.equal(feedback.containsProject,false);assert.equal(feedback.containsSourceImage,false);
  await page.screenshot({path:path.join(output,'research-comparison.png'),fullPage:true});await page.getByTestId('comparison-close').click();assert.equal(await page.getByTestId('aiplan-file').evaluate(i=>i.files[0].name),'RP-003.png');await page.getByTestId('aiplan-close').click();
  const after=await exportedProject(page);assert.deepEqual(after,before,'Comparison must preserve complete project, drawing references, scale and correction history');
  await writeFile(path.join(output,'comparison-evidence.json'),JSON.stringify({passed:true,calls,previewSeconds,sourceSha256:reply.sourceSha256,coverage:reply.coverage,performance:reply.performance,projectByteEquivalent:JSON.stringify(before)===JSON.stringify(after),matchingCamera:true,feedbackConsent:true},null,2));
  page.off('request',listener);console.log('Research comparison: exact project preservation, same source/scale, paired camera, cached switching, consented separate feedback passed');
}
