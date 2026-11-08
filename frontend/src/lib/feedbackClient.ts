import {persistentReview, validateReviewStore, type ReviewStore} from './aiReview';
import {reviewAssetId, reviewImage} from './reviewAssets';
import type {FeedbackConsent,FeedbackReceipt} from './feedbackContract';
export type {FeedbackConsent,FeedbackReceipt} from './feedbackContract';
type Transport = typeof fetch;
export class FeedbackClient {
  constructor(private transport:Transport=(input,init)=>globalThis.fetch(input,init), private imageReader=reviewImage) {}
  private async request(method:string,body?:unknown) {
    const response=await this.transport('/api/cloud/feedback',{method,credentials:'same-origin',headers:body?{'Content-Type':'application/json'}:undefined,body:body?JSON.stringify(body):undefined});
    const result=await response.json();
    if(!response.ok)throw new Error(result.error??'Feedback could not be saved. Your corrections remain in this project.');
    return result;
  }
  async list():Promise<FeedbackReceipt[]> {return (await this.request('GET')).submissions;}
  async submit(projectId:string,store:ReviewStore,consent:FeedbackConsent,submissionId=crypto.randomUUID()):Promise<FeedbackReceipt> {
    if(consent.training!==true||consent.rightsConfirmed!==true||consent.redacted!==true||consent.version!=='ghx.training-consent/1')throw new Error('Confirm training permission, drawing rights and removal of personal information.');
    if(!store.examples.length)throw new Error('Review or add at least one object before contributing.');
    if(validateReviewStore(store).length)throw new Error('Feedback evidence is invalid. Keep the original drawing and export your corrections.');
    const assets:Record<string,string>={};
    for(const sheet of store.sheets) {
      const image=await this.imageReader(sheet);
      if(!image)throw new Error('The original prepared drawing is missing. Restore it before contributing.');
      assets[reviewAssetId(sheet)]=image;
    }
    // Contribution remains opt-in and uses only active evidence. Local editor
    // cursors, baseline house and review approval are not training approval.
    const evidence=persistentReview(store);
    evidence.examples=evidence.examples.filter(e=>!store.correction?.inactive.includes(e.exampleId));
    delete evidence.correction;
    const payload={submissionId,projectId,review:evidence,assets,consent};
    if(new TextEncoder().encode(JSON.stringify(payload)).length>16*1024*1024)throw new Error('This contribution exceeds 16 MB. Keep the source drawing and export your feedback.');
    return (await this.request('POST',payload)).submission;
  }
  async withdraw(submissionId:string):Promise<FeedbackReceipt> {return (await this.request('DELETE',{submissionId})).submission;}
}
