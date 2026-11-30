#!/usr/bin/env python3
"""Explicit real-JARVIS acceptance on synthetic data; never opens an owner database.

Requires the approved server and existing SSH identity. By default the outage is injected only in this test process. An explicitly
provided runtime-control script can instead restart only the approved model.
"""
import argparse
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import socket
import subprocess
import time
from unittest.mock import patch
from urllib.parse import urlsplit


def temporary_control(args,operation):
    if not args.temporary_runtime_control:raise ValueError('Explicit temporary-runtime control file required')
    from app import jarvis
    address=urlsplit(jarvis.endpoint(args.address))
    if address.scheme!='ssh':raise ValueError('Temporary model control requires the existing SSH identity')
    result=subprocess.run(['/usr/bin/ssh','-i',str(Path.home()/'.ssh/personal_codex_jarvis_2026'),
        '-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oForwardAgent=no',address.username+'@'+address.hostname,
        'python3','-',operation],input=args.temporary_runtime_control.read_bytes(),capture_output=True,timeout=25)
    if result.returncode:
        receipt=args.output/f'temporary-{operation}-failure.txt'
        receipt.write_bytes(result.stdout+result.stderr);receipt.chmod(0o600)
        raise AssertionError('Owned temporary runtime control failed; review its private receipt')
    print(result.stdout.decode(),flush=True)


def startup_acceptance(args,root):
    """Two actual backend starts; automatic discovery only, never a connect button."""
    from app.mac_worker import read_token
    data=args.output/'state';data.mkdir(mode=0o700)
    credential=read_token(args.token_file);owner=secrets.token_urlsafe(48)
    token_file=data/'owner.token';token_file.write_text(owner);token_file.chmod(0o600)
    config=data/'jarvis-connection.json'
    config.write_text(json.dumps({'endpoint':args.address,'token':credential,'confirm':True,'auto_fallback':True}));config.chmod(0o600)
    with socket.socket() as reservation:reservation.bind(('127.0.0.1',0));port=reservation.getsockname()[1]
    checks=[];cycles=[]
    def check(name,passed):
        checks.append({'name':name,'passed':bool(passed)})
        if not passed:raise AssertionError(name)
    def api(path,body=None,raw=False):
        conn=HTTPConnection('127.0.0.1',port,timeout=120)
        try:
            conn.request('POST' if body is not None else 'GET',path,None if body is None else json.dumps(body),
                         {'Authorization':'Bearer '+owner,'Content-Type':'application/json'})
            response=conn.getresponse();value=response.read(1_000_001)
            assert response.status in (200,201,202) and len(value)<=1_000_000
            return value.decode() if raw else json.loads(value)
        finally:conn.close()
    evidence={'real_server':True,'automatic_connection':True,'checks':checks,'cycles':cycles}
    chat=None
    model_stopped=False
    try:
        for cycle in range(2):
            if cycle==1 and args.temporary_runtime_control:
                temporary_control(args,'stop');model_stopped=True
            process=None;started=time.monotonic()
            with (args.output/f'backend-{cycle}.log').open('xb') as log:
                try:
                    process=subprocess.Popen([sys.executable,'-B','-u',str(root/'app/server.py')],cwd=root,
                        env={**os.environ,'PERSONAL_CODEX_PORT':str(port),'PERSONAL_CODEX_HOST':'127.0.0.1',
                             'PERSONAL_CODEX_TOKEN_FILE':str(token_file),'PERSONAL_CODEX_EXECUTION_MODE':'disabled'},
                        stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                    deadline=time.monotonic()+20
                    while True:
                        if process.poll() is not None:raise AssertionError('Backend exited before startup')
                        try:health=api('/api/health');break
                        except OSError:
                            if time.monotonic()>=deadline:raise
                            time.sleep(.1)
                    ready=time.monotonic()-started
                    check(f'local backend starts independently {cycle}',health.get('ok') is True)
                    if model_stopped:
                        while api('/api/jarvis/status')['status']!='offline':
                            if time.monotonic()>=deadline:raise AssertionError('Unavailable model was not reported offline')
                            time.sleep(.2)
                        sent=api(f'/api/conversations/{chat}/messages',{'content':'What is 8 multiplied by 7? Answer briefly.'})
                        stream=api(f"/api/conversations/{chat}/messages/{sent['assistant_message_id']}/stream",raw=True)
                        recovered=api(f'/api/conversations/{chat}')['conversation']['messages'][-1]
                        check('actual server outage at app startup uses real Mac fallback','event: token' in stream and recovered['inference_location']=='mac-local' and recovered['fallback_from']=='jarvis' and recovered['model']==args.mac_model and '56' in recovered['content'])
                        temporary_control(args,'start');model_stopped=False;deadline=time.monotonic()+45
                    while True:
                        state=api('/api/jarvis/status')
                        if state['status']=='available':break
                        if time.monotonic()>=deadline:raise AssertionError('Automatic private connection did not become ready')
                        time.sleep(.2)
                    check(f'automatic authenticated server discovery {cycle}',args.model in state['models'])
                    cycles.append({'local_ready_seconds':round(ready,3),'private_ready_seconds':round(time.monotonic()-started,3)})
                    if cycle==0:
                        peer=next(p for p in api('/api/providers') if p['kind']=='jarvis' and p['model']==args.model)
                        chat=api('/api/conversations',{'title':'Automatic startup acceptance','provider_id':peer['id'],'model':args.model})['id']
                        turn=api(f'/api/conversations/{chat}/messages',{'content':'What is 7 multiplied by 9? Answer briefly.'})
                        stream=api(f"/api/conversations/{chat}/messages/{turn['assistant_message_id']}/stream",raw=True)
                        detail=api(f'/api/conversations/{chat}')['conversation']['messages'][-1]
                        check('real server answer after automatic startup','event: token' in stream and detail['inference_location']=='jarvis' and '63' in detail['content'])
                    else:
                        history=api(f'/api/conversations/{chat}')['conversation']['messages']
                        check('saved server answer survives backend restart',any(m.get('inference_location')=='jarvis' and '63' in m['content'] for m in history))
                        if args.temporary_runtime_control:
                            sent=api(f'/api/conversations/{chat}/messages',{'content':'What is 9 multiplied by 8? Answer briefly.'})
                            api(f"/api/conversations/{chat}/messages/{sent['assistant_message_id']}/stream",raw=True)
                            restored=api(f'/api/conversations/{chat}')['conversation']['messages'][-1]
                            check('real server answers after automatic service-restart recovery',restored['inference_location']=='jarvis' and '72' in restored['content'])
                    api('/api/jarvis/disconnect',{})
                    check(f'explicit disconnect pauses automatic reconnection {cycle}',api('/api/jarvis/status')['status']=='paused')
                finally:
                    if process and process.poll() is None:
                        process.terminate()
                        try:process.wait(timeout=15)
                        except subprocess.TimeoutExpired:os.killpg(process.pid,9);process.wait();raise
                    check(f'clean owned backend shutdown {cycle}',process is not None and process.returncode==0)
                    with socket.socket() as probe:check(f'owned listener closed {cycle}',probe.connect_ex(('127.0.0.1',port))!=0)
        evidence['status']='PASS'
    finally:
        if model_stopped:temporary_control(args,'start')
        (args.output/'evidence.json').write_text(json.dumps(evidence,indent=2))
    print(json.dumps(evidence,indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--address',required=True)
    parser.add_argument('--token-file',type=Path,required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--mac-model',default='qwen3.5:9b')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--daily',type=Path)
    parser.add_argument('--startup',action='store_true',help='exercise automatic private connection and normal backend restarts')
    parser.add_argument('--temporary-runtime-control',type=Path,help='explicitly authorize this reviewed control script to stop/start only the temporary owned model during startup acceptance')
    args=parser.parse_args()
    args.output=args.output.resolve()
    args.token_file=args.token_file.resolve()
    if args.daily:args.daily=args.daily.resolve()
    if args.temporary_runtime_control:args.temporary_runtime_control=args.temporary_runtime_control.resolve()
    args.output.mkdir(mode=0o700)
    root=args.daily/'Contents/Resources/runtime' if args.daily else Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root));sys.dont_write_bytecode=True
    os.environ.update(PERSONAL_CODEX_DATA=str(args.output/'state'),PERSONAL_CODEX_INFERENCE_POLICY='private-hybrid',
        PERSONAL_CODEX_OFFLINE_MODEL=args.mac_model,PERSONAL_CODEX_INSTALLED_OFFLINE_MODELS=args.mac_model)
    if args.startup:return startup_acceptance(args,root)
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
