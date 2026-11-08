/** Shared browser/native correction acceptance steps, using the public UI only. */
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';

export async function exportedProject(page){
  await page.getByTestId('save-status').filter({hasText:/^Saved$/}).waitFor();
  if(await page.getByTestId('projects-menu').getAttribute('aria-expanded')!=='true')await page.getByTestId('projects-menu').click();
  const pending=page.waitForEvent('download');await page.getByTestId('project-export').click();
  const doc=JSON.parse(await readFile(await (await pending).path(),'utf8'));
  await page.getByTestId('projects-menu').click();return doc.project;
}
async function reviewPanel(page){const summary=page.locator('summary').filter({hasText:'Floor-plan corrections, AI feedback'});if(!(await summary.locator('..').getAttribute('open')!==null))await summary.click();return page.getByTestId('ai-detection-review');}
async function previewApply(panel){
  await panel.getByRole('button',{name:'Preview corrected 3D',exact:true}).click();
  await panel.getByTestId('correction-validation').waitFor();
  const errors=await panel.getByTestId('correction-validation').locator('li').allTextContents();
  assert.ok(await panel.getByRole('button',{name:'Apply 3D update',exact:true}).isEnabled(),errors.join('\n'));
  await panel.getByTestId('correction-3d-preview').locator('canvas').waitFor();
  await panel.getByRole('button',{name:'Apply 3D update',exact:true}).click();
}
export async function exerciseCorrections(page,result,sourceFile,output){
  console.log('Correction checks: export original project and reclassify a linked opening');
  const initial=await exportedProject(page),sheet=initial.aiReview.sheets[0],frame=sheet.reconstruction;
  assert.ok(frame&&frame.metresPerPixel>0,'Exact drawing frame must be returned by inference');
  const usable=o=>{const opening=initial.house.openings.find(p=>frame.bindings[o.id]?.openings.includes(p.id)),w=initial.house.walls.find(w=>w.id===opening?.wallId);return ['door','window'].includes(o.label)&&w&&opening.offset-opening.width/2>.05&&opening.offset+opening.width/2<Math.hypot(w.end[0]-w.start[0],w.end[1]-w.start[1])-.05;};
  const window=sheet.objects.find(o=>o.label==='window'&&usable(o))??sheet.objects.find(usable);
  assert.ok(window,'Fixture needs a generated opening');
  const originalType=window.label,targetType=originalType==='window'?'door':'window';
  const openingId=frame.bindings[window.id].openings[0],wallId=initial.house.openings.find(o=>o.id===openingId).wallId;
  const wallObjectId=Object.entries(frame.bindings).find(([,b])=>b.walls.includes(wallId))[0];
  const panel=await reviewPanel(page);
  await panel.getByLabel('Select detection',{exact:true}).selectOption(window.id);
  await panel.getByLabel('Class',{exact:true}).selectOption(targetType);await panel.getByRole('button',{name:'Save correction',exact:true}).click();
  const draft=await exportedProject(page);assert.equal(draft.house.openings.find(o=>o.id===openingId).type,originalType);
  assert.equal(draft.aiReview.examples.at(-1).humanLabel,targetType);
  await previewApply(panel);const changed=await exportedProject(page);
  console.log('Correction checks: 3D reclassification applied; checking undo and redo');
  assert.equal(changed.house.openings.find(o=>o.id===openingId).type,targetType);assert.deepEqual(changed.house.walls,initial.house.walls);assert.deepEqual(changed.finishes,initial.finishes);
  await panel.getByRole('button',{name:'Undo correction',exact:true}).click();await previewApply(panel);
  console.log('Correction checks: invalid wall deletion recovered; drawing a missing wall');
  assert.deepEqual((await exportedProject(page)).house.openings,initial.house.openings);
  await panel.getByRole('button',{name:'Redo correction',exact:true}).click();await previewApply(panel);
  assert.equal((await exportedProject(page)).house.openings.find(o=>o.id===openingId).type,targetType);
  // Deleting a supporting wall must preserve the invalid draft and leave the last house intact.
  await panel.getByLabel('Select detection',{exact:true}).selectOption(wallObjectId);await panel.getByRole('button',{name:'Mark false positive',exact:true}).click();
  await panel.getByRole('button',{name:'Preview corrected 3D',exact:true}).click();await panel.getByTestId('correction-validation').waitFor();
  assert.equal(await panel.getByRole('button',{name:'Apply 3D update',exact:true}).isEnabled(),false);
  const invalid=await exportedProject(page);assert.equal(invalid.aiReview.examples.at(-1).correctionType,'false_positive');assert.ok(invalid.house.walls.some(w=>w.id===wallId));
  await panel.getByRole('button',{name:'Undo correction',exact:true}).click();await previewApply(panel);
  // Add a real geometric wall through pointer drawing, not an implementation API.
  const area=o=>{const x=o.geometry.points.map(p=>p[0]),y=o.geometry.points.map(p=>p[1]);return (Math.max(...x)-Math.min(...x))*(Math.max(...y)-Math.min(...y));};
  const room=sheet.objects.filter(o=>o.label==='room').sort((a,b)=>area(b)-area(a))[0],xs=room.geometry.points.map(p=>p[0]),ys=room.geometry.points.map(p=>p[1]);
  const a=[Math.min(...xs)+(Math.max(...xs)-Math.min(...xs))*.25,(Math.min(...ys)+Math.max(...ys))/2],b=[Math.max(...xs)-(Math.max(...xs)-Math.min(...xs))*.25,a[1]];
  await panel.getByRole('button',{name:'Add object',exact:true}).click();await panel.getByLabel('Class',{exact:true}).selectOption('wall');
  await panel.getByRole('combobox').filter({has:page.locator('option[value="polyline"]')}).selectOption('polyline');
  const canvas=panel.getByLabel('Source drawing review canvas',{exact:true});await canvas.scrollIntoViewIfNeeded();
  for(const p of [a,b]){const q=await canvas.evaluate((svg,p)=>{const q=new DOMPoint(...p).matrixTransform(svg.getScreenCTM());return {x:q.x,y:q.y};},p);await page.mouse.click(q.x,q.y);}
  await panel.getByRole('button',{name:'Save missed object',exact:true}).click();await previewApply(panel);
  const added=await exportedProject(page),newWall=added.house.walls.find(w=>w.id.startsWith('corrected-'));
  assert.ok(newWall);assert.equal(added.house.walls.length,initial.house.walls.length+1);
  assert.deepEqual(added.aiReview.sheets[0].objects,sheet.objects,'Original detections must remain immutable');
  await panel.getByRole('button',{name:'Preview corrected 3D',exact:true}).click();
  await panel.getByRole('button',{name:'Mark geometry reviewed',exact:true}).click();
  const downloading=page.waitForEvent('download');await panel.getByRole('button',{name:'Export reviewed corrections',exact:true}).click();
  const file=await downloading;await file.saveAs(path.join(output,'reviewed-corrections.json'));
  const evidence=JSON.parse(await readFile(await file.path(),'utf8'));
  assert.equal(evidence.trainingUse,false);assert.equal(evidence.reviewStatus,'reviewed');
  assert.deepEqual(evidence.sources[0].originalPredictions,sheet.objects);
  const raw=Object.values(evidence.assets)[0].original;assert.ok(raw,'Original upload must survive');
  const original=await readFile(sourceFile),hash=createHash('sha256').update(original).digest('hex');
  assert.equal(createHash('sha256').update(Buffer.from(raw.split(',')[1],'base64')).digest('hex'),hash);
  await page.screenshot({path:path.join(output,'correction-editor.png'),fullPage:true});
  const summary={openingId,targetType,newWallId:newWall.id,originalSha256:hash,events:added.aiReview.examples.length,originalObjects:sheet.objects.length};
  await writeFile(path.join(output,'correction-checks.json'),JSON.stringify({passed:true,...summary,checks:['Structured reclassification reaches 3D with stable ids','Undo and redo after reconstruction','Invalid supporting-wall deletion blocks 3D but saves correction','Recovery by undo','Pointer-drawn wall appears in 3D','Unrelated walls and manual finishes preserved','Reviewed export stays outside training','Original upload bytes and original detections preserved']},null,2));
  console.log('Correction checks: geometry and original-image export passed');
  return summary;
}
export async function verifyCorrectionReload(page,expected){
  const project=await exportedProject(page);assert.ok(project.house.walls.some(w=>w.id===expected.newWallId));assert.equal(project.house.openings.find(o=>o.id===expected.openingId).type,expected.targetType??'door');
  assert.ok(project.aiReview.examples.length>=expected.events);assert.equal(project.aiReview.sheets[0].objects.length,expected.originalObjects);
  const panel=await reviewPanel(page),download=page.waitForEvent('download');await panel.getByRole('button',{name:'Download original drawing',exact:true}).click();
  assert.equal(createHash('sha256').update(await readFile(await (await download).path())).digest('hex'),expected.originalSha256);
}
