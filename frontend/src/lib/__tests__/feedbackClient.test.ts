import {describe,expect,it,vi} from 'vitest';
import fixture from './fixtures/ai/real-detections.json';
import {reviewObject,type ReviewStore} from '../aiReview';
import {FeedbackClient,type FeedbackConsent} from '../feedbackClient';
import {reviewAssetId} from '../reviewAssets';
const consent:FeedbackConsent={training:true,rightsConfirmed:true,redacted:true,version:'ghx.training-consent/1'};
const receipt={id:'s1',project_id:'p1',status:'pending',created_at:'2026-10-09T12:00:00Z',example_count:1,sheet_count:1};
function corrected(){const base=structuredClone(fixture) as unknown as ReviewStore;const sheet=base.sheets[0],o=sheet.objects[0];return reviewObject(base,sheet,o.id,'correct',{label:'door',reviewer:'Local reviewer',requestId:'correction-1'});}
describe('feedback contribution client',()=>{
  it('requires all consent choices before reading drawings or sending',async()=>{
    const transport=vi.fn(),reader=vi.fn();
    await expect(new FeedbackClient(transport,reader).submit('p1',corrected(),{...consent,redacted:false} as unknown as FeedbackConsent)).rejects.toThrow('Confirm');
    expect(reader).not.toHaveBeenCalled();expect(transport).not.toHaveBeenCalled();
  });
  it('sends original evidence and prepared pixels separately without changing the project',async()=>{
    const store=corrected(),before=JSON.stringify(store);
    const transport=vi.fn().mockResolvedValue(new Response(JSON.stringify({submission:receipt}),{status:200}));
    const reader=vi.fn().mockResolvedValue('data:image/png;base64,aGVsbG8=');
    expect(await new FeedbackClient(transport,reader).submit('p1',store,consent,'retry-stable-id')).toEqual(receipt);
    const payload=JSON.parse(transport.mock.calls[0][1].body);
    expect(payload.submissionId).toBe('retry-stable-id');expect(payload.review.sheets[0].image).toBeUndefined();
    expect(payload.assets[reviewAssetId(store.sheets[0])]).toContain('data:image/png');
    expect(payload.review.examples[0].validationStatus).toBe('pending');expect(JSON.stringify(store)).toBe(before);
  });
  it('does not upload partial evidence if a source image is missing',async()=>{
    const transport=vi.fn();await expect(new FeedbackClient(transport,vi.fn().mockResolvedValue(null)).submit('p1',corrected(),consent)).rejects.toThrow('missing');expect(transport).not.toHaveBeenCalled();
  });
  it('preserves readable server failures and local corrections',async()=>{
    const store=corrected(),before=JSON.stringify(store);
    const transport=vi.fn().mockResolvedValue(new Response(JSON.stringify({error:'Sign in to contribute.'}),{status:401}));
    await expect(new FeedbackClient(transport,vi.fn().mockResolvedValue('data:image/png;base64,aGVsbG8=')).submit('p1',store,consent)).rejects.toThrow('Sign in');expect(JSON.stringify(store)).toBe(before);
  });
  it('withdraws with a submission ID without deleting the project',async()=>{
    const transport=vi.fn().mockResolvedValue(new Response(JSON.stringify({submission:{...receipt,status:'withdrawn'}}),{status:200}));
    expect((await new FeedbackClient(transport).withdraw('s1')).status).toBe('withdrawn');expect(JSON.parse(transport.mock.calls[0][1].body)).toEqual({submissionId:'s1'});expect(transport.mock.calls[0][1].method).toBe('DELETE');
  });
});
