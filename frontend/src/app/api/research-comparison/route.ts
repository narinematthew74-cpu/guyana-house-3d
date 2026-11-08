/** Development desktop only. No project/storage API, dataset download or model selection. */
import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {NextRequest} from 'next/server';
import {desktopGate,desktopEnabled} from '@/lib/desktopSecurity';
import {sniffImage,AI_PLAN_LIMITS} from '@/lib/aiPlan';
let running=false;
function researchEnabled(){return process.env.NODE_ENV==='development'&&process.env.NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON==='1'&&process.env.GHAI_RESEARCH_COMPARISON==='1'&&desktopEnabled();}
function refuse(status:number,message:string){return Response.json({error:message},{status,headers:{'Cache-Control':'no-store'}});}
export async function POST(request:Request){
  if(!researchEnabled())return refuse(404,'Research comparison is disabled');
  const blocked=desktopGate(new NextRequest(request.url,{headers:request.headers}));if(blocked)return blocked;
  if(request.headers.get('origin')!==process.env.GHAI_DESKTOP_ORIGIN)return refuse(403,'Same-origin desktop request required');
  if(running)return refuse(429,'Another comparison is running. Wait for it to finish.');
  running=true;let directory:string|undefined;
  try{
    const reader=request.body?.getReader();if(!reader)return refuse(400,'Choose one drawing');
    const chunks:Uint8Array[]=[];let size=0;
    while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>AI_PLAN_LIMITS.maxBytes+65536){await reader.cancel();return refuse(413,'Drawing upload is too large');}chunks.push(value);}
    const form=await new Response(new Uint8Array(Buffer.concat(chunks)),{headers:{'Content-Type':request.headers.get('content-type')??''}}).formData();
    const files=form.getAll('file'),width=Number(form.get('drawingWidth'));
    if(files.length!==1||!(files[0] instanceof File)||files[0].size>AI_PLAN_LIMITS.maxBytes||!Number.isFinite(width)||width<.1||width>1000)return refuse(400,'Choose one drawing and its full image width between 0.1 and 1000 metres');
    const bytes=new Uint8Array(await files[0].arrayBuffer()),kind=sniffImage(bytes);if(!kind)return refuse(415,'PNG, JPEG or WebP drawing required');
    // GHAI_AI_ROOT/PYTHON come from the authenticated native development shell, never the upload.
    const root=process.env.GHAI_AI_ROOT,python=process.env.GHAI_PYTHON;
    if(!root||!path.isAbsolute(root)||!python||!path.isAbsolute(python))return refuse(503,'Start the explicit research desktop launcher');
    directory=await mkdtemp(path.join(os.tmpdir(),'gh3d-comparison-'));const input=path.join(directory,'drawing.'+kind),out=path.join(directory,'output');await writeFile(input,bytes);
    const outcome=await new Promise<{code:number|null;error:string;stopped:boolean}>((resolve)=>{
      const child=spawn(python,[path.join(root,'ai/tools/stage6c_compare.py'),'--image',input,'--out',out,'--width',String(width)],{cwd:root,windowsHide:true,env:{...process.env,PYTHONIOENCODING:'utf-8',PYTHONDONTWRITEBYTECODE:'1'}});
      let error='',stopped=false;const stop=()=>{stopped=true;if(child.pid&&process.platform==='win32')spawn('taskkill.exe',['/PID',String(child.pid),'/T','/F'],{windowsHide:true,stdio:'ignore'});else child.kill();};
      const timer=setTimeout(stop,240000);request.signal.addEventListener('abort',stop,{once:true});if(request.signal.aborted)stop();
      const finish=(code:number|null)=>{clearTimeout(timer);request.signal.removeEventListener('abort',stop);resolve({code,error,stopped});};
      child.stderr.on('data',(b:Buffer)=>{error=(error+b.toString()).slice(-2000);});child.stdout.on('data',()=>{});
      child.on('error',()=>{error='Research Python runtime is unavailable';finish(-1);});child.on('close',finish);
    });
    if(outcome.stopped)return refuse(504,'Comparison stopped or exceeded its four-minute limit. Your project is unchanged.');
    if(outcome.code!==0)return refuse(422,outcome.error.trim().split(/\r?\n/).at(-1)||'Comparison could not be completed');
    return Response.json(JSON.parse(await readFile(path.join(out,'comparison.json'),'utf8')),{headers:{'Cache-Control':'no-store'}});
  }catch{return refuse(400,'The comparison could not be read. Your project is unchanged.');}
  finally{if(directory)await rm(directory,{recursive:true,force:true}).catch(()=>{});running=false;}
}
