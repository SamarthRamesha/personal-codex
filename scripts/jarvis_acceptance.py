#!/usr/bin/env python3
"""Explicit real-JARVIS acceptance on synthetic data; never opens an owner database.

Requires the approved server and existing SSH identity. The outage is injected
only in this test process, without stopping JARVIS or changing networking.
"""
import argparse
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import sys
import threading
from unittest.mock import patch


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--address',required=True)
    parser.add_argument('--token-file',type=Path,required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--mac-model',default='qwen3.5:9b')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--daily',type=Path)
    args=parser.parse_args()
    args.output.mkdir(mode=0o700)
    root=args.daily/'Contents/Resources/runtime' if args.daily else Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root));sys.dont_write_bytecode=True
    os.environ.update(PERSONAL_CODEX_DATA=str(args.output/'state'),PERSONAL_CODEX_INFERENCE_POLICY='private-hybrid',
        PERSONAL_CODEX_OFFLINE_MODEL=args.mac_model,PERSONAL_CODEX_INSTALLED_OFFLINE_MODELS=args.mac_model)
    from app import server,security,jarvis,conversations
    from app.mac_worker import read_token
    credential=read_token(args.token_file)
    owner=secrets.token_urlsafe(48);server.AUTH=security.OwnerAuth(owner);server.STORE=server.Store();server.seed_offline_providers()
    http=server.runtime.ControlServer(('127.0.0.1',0),server.App)
    thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    evidence={'real_server':True,'outage':'SIMULATED only in this client process','checks':[],'turns':[]}
    def check(name,passed):
        evidence['checks'].append({'name':name,'passed':bool(passed)})
        if not passed:raise AssertionError(name)
    def api(path,body=None,stream=False):
        conn=HTTPConnection('127.0.0.1',http.server_port,timeout=210)
        try:
            conn.request('POST' if body is not None else 'GET',path,json.dumps(body) if body is not None else None,
                headers={'Content-Type':'application/json','Authorization':'Bearer '+owner})
            response=conn.getresponse();raw=response.read(1_000_001)
            if response.status not in (200,201,202):raise AssertionError(f'Acceptance request failed (HTTP {response.status})')
            assert len(raw)<=1_000_000
            return raw.decode() if stream else json.loads(raw)
        finally:conn.close()
    def turn(cid,prompt):
        started=api(f'/api/conversations/{cid}/messages',{'content':prompt})
        mid=started['assistant_message_id']
        frames=api(f'/api/conversations/{cid}/messages/{mid}/stream',stream=True)
        row=server.STORE.one('SELECT * FROM messages WHERE id=?',(mid,))
        check('streamed complete answer '+str(len(evidence['turns'])+1),'event: token' in frames and row['status']=='complete')
        evidence['turns'].append({key:row.get(key) for key in ('model','inference_location','fallback_from','latency_ms','inference_metrics','content')})
        return row
    try:
        connected=api('/api/jarvis/connect',{'endpoint':args.address,'token':credential,'confirm':True,'auto_fallback':True})
        check('real authenticated server discovery',args.model in connected['models'])
        peer=next(row for row in server.configured_providers() if row['kind']=='jarvis' and row['model']==args.model)
        cid=api('/api/conversations',{'title':'Synthetic Mac and JARVIS acceptance','provider_id':peer['id'],'model':args.model})['id']
        first=turn(cid,'What is 6 multiplied by 7? Reply in one short sentence.')
        check('JARVIS generated the first answer',first['inference_location']=='jarvis' and '42' in first['content'])
        with patch.object(jarvis.SSHConnection,'connect',side_effect=ConnectionRefusedError('Synthetic client-only outage')):
            recovered=turn(cid,'What is 8 multiplied by 8? Reply in one short sentence.')
        check('automatic real Mac fallback',recovered['inference_location']=='mac-local' and recovered['model']==args.mac_model and recovered['fallback_from']=='jarvis' and '64' in recovered['content'])
        restored=turn(cid,'What is 9 multiplied by 9? Reply in one short sentence.')
        check('real server reconnect after simulated outage',restored['inference_location']=='jarvis' and '81' in restored['content'])
        check('no generation left active',conversations.drain())
        http.shutdown();http.server_close();thread.join();server.STORE.close();server.STORE=server.Store()
        saved=conversations.conversation_detail(server.STORE,cid)['messages']
        check('reopened conversation preserves computer attribution',[m.get('inference_location') for m in saved if m['role']=='assistant']==['jarvis','mac-local','jarvis'])
        check('credentials absent from saved messages and providers',credential not in json.dumps(saved+server.configured_providers()))
        evidence['status']='PASS'
    finally:
        jarvis.forget();conversations.stop_all();conversations.drain()
        if thread.is_alive():http.shutdown();http.server_close();thread.join()
        server.STORE.close()
        (args.output/'evidence.json').write_text(json.dumps(evidence,indent=2))
    print(json.dumps(evidence,indent=2))


if __name__=='__main__':main()
