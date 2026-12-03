import { useState } from 'react';
import { api } from './api';

export function JarvisConnection({refresh,status}:{refresh:()=>Promise<unknown>;status?:string}) {
  const [address,setAddress]=useState('ssh://your-user@100.64.0.1');
  const [token,setToken]=useState(''),[consent,setConsent]=useState(false);
  const [fallback,setFallback]=useState(true);
  const [identity,setIdentity]=useState('');
  const [busy,setBusy]=useState(false),[note,setNote]=useState('');
  async function connect(){
    setBusy(true);setNote('Checking the private connection and installed models…');
    try{
      const result=await api<{models:string[]}>('/api/jarvis/connect','POST',{endpoint:address,token,confirm:consent,auto_fallback:fallback,...(address.startsWith('ssh://')&&identity.trim()?{ssh_identity:identity.trim()}:{})});
      setNote(`Connected. ${result.models.length} JARVIS model(s) available in the provider selector. Mac models remain available.`);
      await refresh();
    }catch(error){setNote(error instanceof Error?error.message:'JARVIS connection failed.');}
    finally{setToken('');setBusy(false);}
  }
  return <section><h3>JARVIS · private home server</h3>
    {status&&<p role="status">{status}</p>}
    <p className="muted small">Connect an approved inference service through verified SSH or private HTTPS. Select its model only when you want this computer to answer. Your chats stay in this Mac profile. No model is downloaded.</p>
    <label>Private server address<input value={address} onChange={e=>setAddress(e.target.value)} autoComplete="off"/></label>
    {address.startsWith('ssh://')&&<details><summary>Choose an existing SSH identity (optional)</summary><label>Private key file<input value={identity} onChange={e=>setIdentity(e.target.value)} placeholder="~/.ssh/id_ed25519" autoComplete="off"/></label><p className="muted small">Leave blank for existing standard SSH identities. A selected key must be an owner-only file inside your .ssh folder. No key is created, unlocked or uploaded; host verification stays enabled.</p></details>}
    <label>Inference credential<input type="password" value={token} onChange={e=>setToken(e.target.value)} autoComplete="off"/></label>
    <small>Entered credentials stay in memory until disconnect or quit. A saved installation connection uses its separate private owner file.</small>
    <label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>Allow selected conversations and attached study excerpts to be sent to this private computer.</label>
    <label><input type="checkbox" checked={fallback} onChange={e=>setFallback(e.target.checked)}/>Use a Mac model if JARVIS is unreachable before any answer starts. Partial answers are never combined.</label>
    <div className="button-row"><button disabled={busy||!consent||!token} onClick={connect}>Connect JARVIS</button>
      <button disabled={busy||!consent} onClick={async()=>{setBusy(true);try{const result=await api<{models:string[]}>('/api/jarvis/connect-saved','POST',{confirm:true,auto_fallback:fallback});setNote(`Connected to saved JARVIS: ${result.models.join(', ')}. Mac fallback remains available.`);await refresh();}catch(error){setNote(String(error));}finally{setBusy(false);}}}>Connect saved JARVIS</button>
      <button disabled={busy} onClick={async()=>{setBusy(true);try{await api('/api/jarvis/disconnect','POST',{});setToken('');setNote('Disconnected. Select a Mac provider to continue locally.');}catch(error){setNote(String(error));}finally{setBusy(false);}}}>Disconnect JARVIS</button></div>
    <p role="status" className="muted small">{note}</p>
  </section>;
}
