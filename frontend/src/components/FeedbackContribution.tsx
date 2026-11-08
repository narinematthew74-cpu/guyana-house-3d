"use client";
import {useEffect,useMemo,useRef,useState} from 'react';
import type {ReviewStore} from '@/lib/aiReview';
import {FeedbackClient,type FeedbackReceipt} from '@/lib/feedbackClient';
import styles from './AiDetectionReview.module.css';

export function FeedbackContribution({projectId,store,accountId,beforeSubmit}:{projectId:string;store:ReviewStore;accountId?:string;beforeSubmit:()=>Promise<unknown>}) {
  const client=useMemo(()=>new FeedbackClient(),[]);
  const [training,setTraining]=useState(false),[rights,setRights]=useState(false),[redacted,setRedacted]=useState(false);
  const [receipts,setReceipts]=useState<FeedbackReceipt[]>([]),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[error,setError]=useState('');
  const retry=useRef<{fingerprint:string;id:string}|null>(null);
  useEffect(()=>{
    if(!accountId)return;
    let active=true;
    client.list().then(rows=>{if(active)setReceipts(rows);}).catch(e=>{if(active)setError(e instanceof Error?e.message:'Feedback service unavailable.');});
    return ()=>{active=false;};
  },[client,accountId]);
  const submit=async()=>{
    setBusy(true);setError('');setMessage('');
    try {
      await beforeSubmit();
      const fingerprint=JSON.stringify(store);
      if(retry.current?.fingerprint!==fingerprint)retry.current={fingerprint,id:crypto.randomUUID()};
      const receipt=await client.submit(projectId,store,{training:true,rightsConfirmed:true,redacted:true,version:'ghx.training-consent/1'},retry.current.id);
      setReceipts(previous=>[receipt,...previous.filter(r=>r.id!==receipt.id)]);
      if(receipt.status==='withdrawn') {
        retry.current=null;setTraining(false);setRights(false);setRedacted(false);
        setMessage('This contribution was already withdrawn. Confirm permission again to make a new contribution.');
        return;
      }
      setMessage('Contribution received for review. Your project corrections are saved; the active AI has not changed.');
    }catch(e){setError(e instanceof Error?e.message:'Contribution failed. Your corrections remain saved.');}finally{setBusy(false);}
  };
  const withdraw=async(id:string)=>{
    setBusy(true);setError('');
    try {const receipt=await client.withdraw(id);setReceipts(previous=>previous.map(r=>r.id===id?receipt:r));if(retry.current?.id===id)retry.current=null;setTraining(false);setRights(false);setRedacted(false);setMessage('Contribution withdrawn from future training review. Your project remains saved.');}
    catch(e){setError(e instanceof Error?e.message:'Withdrawal failed.');}finally{setBusy(false);}
  };
  return <section className={styles.contribution} aria-label="Help improve the AI">
    <h4>Help improve the AI</h4>
    <p>Your corrections stay in this project. You can also contribute the prepared drawings and correction history for independent review and future training. Contributions are private; they are not published.</p>
    <p>Checked examples are collected into batches. A new model must pass evaluation before release, so improvements happen over time and a correction cannot guarantee a perfect next scan.</p>
    {!accountId?<p>Sign in through Settings to contribute. Local corrections and feedback export work without an account.</p>:<>
      <label><input type="checkbox" checked={training} onChange={e=>setTraining(e.target.checked)}/> I allow these drawings and corrections to be used to train this project’s AI.</label>
      <label><input type="checkbox" checked={rights} onChange={e=>setRights(e.target.checked)}/> I own these drawings or have permission to contribute them for AI training.</label>
      <label><input type="checkbox" checked={redacted} onChange={e=>setRedacted(e.target.checked)}/> I have removed names, addresses and other personal or sensitive information.</label>
      <button type="button" disabled={busy||!training||!rights||!redacted||!store.examples.length} onClick={submit}>{busy?'Working…':'Contribute corrections'}</button>
      <p>You can withdraw a contribution from future training. Withdrawal cannot undo learning in a model already released.</p>
      <ul>{receipts.filter(r=>r.project_id===projectId).map(r=><li key={r.id}>{r.example_count} correction events · {r.status}{r.status==='pending'&&<button type="button" disabled={busy} onClick={()=>withdraw(r.id)}>Withdraw contribution</button>}</li>)}</ul>
    </>}
    {message&&<p role="status">{message}</p>}{error&&<p role="alert">{error}</p>}
  </section>;
}
