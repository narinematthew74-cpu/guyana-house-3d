import {describe,it,expect,vi,afterEach} from 'vitest';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {readProjectDocument} from '../projectDocument';
import {comparisonReply,comparisonFeedback,comparisonIssues,type ComparisonReply} from '../researchComparison';
import {POST} from '../../app/api/research-comparison/route';
const house=readProjectDocument(JSON.parse(readFileSync(fileURLToPath(new URL('../../../../ai/tests/fixtures/expected/demo-0001.project.json',import.meta.url)),'utf8'))).project.house;
const fixture=():ComparisonReply=>({schemaVersion:1,sourceSha256:'a'.repeat(64),modelSha256:'b'.repeat(64),imageSize:[100,80],sourceMetresPerPixel:.1,production:structuredClone(house),experimental:structuredClone(house),warnings:[],coverage:{sourcePixels:8000,coveredPixels:8000,minimumObservations:1,sourceCrop:null},performance:{totalSeconds:1,resources:{peakRssBytes:1000}}});
afterEach(()=>vi.unstubAllEnvs());
describe('research comparison isolation',()=>{
 it('validates coverage without mutating either preview',()=>{const r=fixture(),before=structuredClone(r);expect(comparisonReply(r)).toEqual(before);comparisonIssues(r.production);expect(r).toEqual(before);});
 it.each(['coverage','scale','hash','geometry'])('rejects invalid %s',key=>{const r=fixture();if(key==='coverage')r.coverage.coveredPixels--;if(key==='scale')r.sourceMetresPerPixel=NaN;if(key==='hash')r.sourceSha256='wrong';if(key==='geometry')r.production.schemaVersion=2 as 1;expect(()=>comparisonReply(r)).toThrow();});
 it('requires consent and exports no house, drawing or training authorization',()=>{const r=fixture();expect(()=>comparisonFeedback(r,false,'note','unsure')).toThrow('consent');const f=comparisonFeedback(r,true,'note','production');expect(f.trainingApproved).toBe(false);expect(f).not.toHaveProperty('production');expect(f).not.toHaveProperty('image');expect(f).not.toHaveProperty('project');});
 it('rejects invalid preference and bounds notes',()=>{expect(()=>comparisonFeedback(fixture(),true,'','best')).toThrow();expect(comparisonFeedback(fixture(),true,'x'.repeat(3000),'neither').note.length).toBe(2000);});
});
function enable(){vi.stubEnv('NODE_ENV','development');vi.stubEnv('NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON','1');vi.stubEnv('GHAI_RESEARCH_COMPARISON','1');vi.stubEnv('GHAI_DESKTOP','1');vi.stubEnv('GHAI_DESKTOP_ORIGIN','http://127.0.0.1:3000');vi.stubEnv('GHAI_DESKTOP_TOKEN','private-test-token');}
function request(origin='http://127.0.0.1:3000',authorized=true){return new Request('http://127.0.0.1:3000/api/research-comparison',{method:'POST',headers:{host:'127.0.0.1:3000',origin,...(authorized?{cookie:'gh3d-desktop=private-test-token'}:{})}});}
describe('research route gates',()=>{
 it.each(['NODE_ENV','NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON','GHAI_RESEARCH_COMPARISON','GHAI_DESKTOP'])('cannot enable without %s',async key=>{enable();vi.stubEnv(key,key==='NODE_ENV'?'production':'0');expect((await POST(request())).status).toBe(404);});
 it('refuses unauthenticated desktop callers',async()=>{enable();expect((await POST(request(undefined,false))).status).toBe(401);});
 it('refuses cross-origin callers',async()=>{enable();expect((await POST(request('https://untrusted.invalid'))).status).toBe(403);});
 it('rejects an empty authenticated request without touching projects',async()=>{enable();expect((await POST(request())).status).toBe(400);});
});
