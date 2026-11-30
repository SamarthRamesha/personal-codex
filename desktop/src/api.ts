import { Channel, invoke, isTauri } from '@tauri-apps/api/core';
export type Reply = {status:number;body:string};
export type Conversation = {id:string;title:string;project_id:string|null;provider_id:string|null;model:string;pinned:boolean;updated_at:number;last_message?:{preview:string}|null};
export type Message = {id:string;role:string;content:string;status:string;model?:string;error?:string|null;latency_ms?:number;last_seq?:number;inference_location?:string;inference_metrics?:string;fallback_from?:string};
export type Provider = {id:string;kind:string;endpoint:string;model:string;cloud_allowed:boolean;enabled:boolean;health?:{status:string;issues?:string[];inference_location?:string}};
export type ModelDescriptor = {name:string;digest:string|null;size_bytes:number|null;format:string|null;family:string|null;parameter_size:string|null;quantization:string|null;context_length:number|null;tool_calls:boolean|null;vision:boolean|null;hardware_fit:string;metadata_source:string};
export type InferenceMetrics = {client_duration_ms:number;first_text_ms:number|null;provider_reported:{input_tokens?:number;output_tokens?:number;generation_ns?:number;tokens_per_second?:number}};
export type Attachment = {id:string;name:string;mechanism:string;excerpt:string};
export type Project = {id:string;name:string;path:string};
export type Task = {id:string;project_id:string;prompt:string;status:string;updated_at:number};
export type Approval = {id:string;project_id:string;task_id?:string;kind:string;detail:string;status:string};
export type Diff = {proposal_id?:string;digest:string;digest_valid:boolean;stale:boolean;files?:{path:string;diff:string[];stale:boolean}[];patches?:{path:string;diff:string[];stale:boolean}[]};
export type SSE = {id:number;event:string;data:Record<string,unknown>};

/** Framing survives arbitrary chunk boundaries, CRLF, comments and multibyte text. */
export class SSEParser {
  private buffer=''; private frame:string[]=[]; private frameSize=0;
  constructor(private deliver:(event:SSE)=>void){}
  push(text:string){
    this.buffer+=text;
    if(this.buffer.length+this.frameSize>64_000) throw new Error('Event exceeds limit');
    let end:number;
    while((end=this.buffer.indexOf('\n'))>=0){
      const line=this.buffer.slice(0,end).replace(/\r$/,''); this.buffer=this.buffer.slice(end+1);
      if(line==='') {this.dispatch();this.frame=[];this.frameSize=0;} else if(!line.startsWith(':')){this.frameSize+=line.length;if(this.frameSize>64_000)throw new Error('Event exceeds limit');this.frame.push(line);}
    }
  }
  private dispatch(){
    const data=this.frame.filter(x=>x.startsWith('data:')).map(x=>x.slice(5).trimStart()).join('\n');
    if(!data) return;
    const event=this.frame.find(x=>x.startsWith('event:'))?.slice(6).trim()||'message';
    const id=Number(this.frame.find(x=>x.startsWith('id:'))?.slice(3).trim()||0);
    this.deliver({event,id:Number.isFinite(id)?id:0,data:JSON.parse(data)});
  }
}
function unpack<T>(reply:Reply):T {
  let result:Record<string,unknown>;
  try{result=JSON.parse(reply.body);}catch{throw new Error('Backend returned an invalid response');}
  if(reply.status<200||reply.status>=300) throw new Error(String(result.error||`HTTP ${reply.status}`));
  return result as T;
}
export const native=isTauri();
export const OFFLINE_BACKEND='http://127.0.0.1:8787';
export async function offlineSession(){return native ? await invoke<string | null>('offline_session') : null;}
export async function chooseProjectFolder(name: string, existing = false, managed = false) {
  return invoke<string | null>('choose_project_folder', {name, existing, managed});
}
export async function createSelectedProject(destination: string) {
  return unpack<Project>(await invoke<Reply>('create_selected_project', {destination}));
}
export async function attachProjectFile(projectId: string | null, fromDrop: boolean, conversationId: string | null) {
  const reply = await invoke<Reply | null>('attach_project_file', {projectId, fromDrop, conversationId});
  return reply ? unpack<Attachment>(reply) : null;
}
type ConnectionReport = {authenticated:boolean;server_name:string;inference_policy?:string;execution_mode?:string;capabilities?:{repository_execution:boolean;mac_worker:boolean}};
export async function connect(baseUrl:string,token:string){
  if(!native) return unpack<ConnectionReport>(await browserRequest('GET','/api/connection'));
  return unpack<ConnectionReport>(await invoke<Reply>('connect_backend',{baseUrl,token}));
}
export async function disconnect(){if(native) await invoke('disconnect_backend');}
async function browserRequest(method:string,path:string,body?:unknown):Promise<Reply>{
  // Development only: Vite proxies loopback API; no credential or configurable remote URL in browser.
  const result=await fetch(path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});
  return {status:result.status,body:await result.text()};
}
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
  return unpack<T>(native?await invoke<Reply>('backend_request',{method,path,body:body??null}):await browserRequest(method,path,body));
}
let streamCounter=0;
export async function stream(path:string,onEvent:(event:SSE)=>void,signal:AbortSignal){
  if(signal.aborted)return;
  const parser=new SSEParser(event=>{if(!signal.aborted)onEvent(event);});
  if(native){
    const streamId=`stream-${++streamCounter}`;
    let parseError:unknown;
    const cancel=()=>{void invoke('cancel_stream',{streamId}).catch(()=>{});};
    const onChunk=new Channel<{text:string}>();
    onChunk.onmessage=chunk=>{
      if(signal.aborted||parseError)return;
      try{parser.push(chunk.text);}catch(error){parseError=error;cancel();}
    };
    signal.addEventListener('abort',cancel,{once:true});
    try{await invoke('backend_stream',{path,onChunk,streamId});if(parseError)throw parseError;}
    finally{signal.removeEventListener('abort',cancel);}
  }else{
    const response=await fetch(path,{signal});
    if(!response.ok||!response.body)throw new Error('Event stream unavailable');
    const reader=response.body.getReader();const decoder=new TextDecoder();
    try{
      while(!signal.aborted){const {done,value}=await reader.read();if(done)break;parser.push(decoder.decode(value,{stream:true}));}
    }finally{await reader.cancel().catch(()=>{});}
  }
}

export function chooseFullAttachments() {
  return invoke<string[]>('choose_full_attachments');
}

export async function importFullAttachments(projectId: string, names: string[]) {
  const replies = await invoke<Reply[]>('import_full_attachments', {projectId});
  return replies.map((reply,index)=>{
    try {
      return {attachment:unpack<Attachment>(reply)};
    } catch (reason) {
      return {error:`${names[index]||'Selected file'} — ${String(reason instanceof Error?reason.message:reason)}`};
    }
  });
}

export function openFullDestination(taskId: string) {
  return invoke<void>('open_full_destination', {taskId});
}

export async function openDevelopmentPreview(taskId:string,previewId:string,url:string){
  if(native){await invoke('open_development_preview',{taskId,previewId});return;}
  const current=await api<{id:string;status:string;proposal:{url:string}}>(`/api/tasks/${taskId}/preview`);
  if(current.id!==previewId||current.status!=='running'||current.proposal.url!==url)throw new Error('Preview is no longer running.');
  const address=new URL(url);
  if(address.protocol!=='http:'||address.hostname!=='127.0.0.1'||!address.port||address.pathname!=='/'||address.search||address.hash||address.username||address.password)throw new Error('Invalid local preview address.');
  window.open(address.href,'_blank','noopener,noreferrer');
}
