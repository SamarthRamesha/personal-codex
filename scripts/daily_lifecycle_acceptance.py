#!/usr/bin/env python3
"""Two isolated Daily starts and abrupt-parent exits, without touching an owner profile."""
import argparse
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--daily',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=a.output.resolve();out.mkdir(mode=0o700);app=a.daily.resolve(strict=True)
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1',0));port=reservation.getsockname()[1]
    profile=out/'profile';checks=[];timings=[];completed=False
    def request(path,token=None,body=None):
        c=HTTPConnection('127.0.0.1',port,timeout=3)
        headers={'Content-Type':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        try:
            c.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
            r=c.getresponse();return r.status,json.loads(r.read(100000))
        finally:c.close()
    def check(name,value):
        checks.append({'name':name,'status':'PASS' if value else 'FAIL'})
        if not value:raise AssertionError(name)
    try:
        for cycle in range(2):
            log=(out/f'launch-{cycle}.log').open('xb');process=None
            try:
                began=time.monotonic()
                process=subprocess.Popen([str(app/'Contents/MacOS/personal-codex-daily')],stdout=log,stderr=subprocess.STDOUT,
                    start_new_session=True,env={**os.environ,'PERSONAL_CODEX_DAILY_DATA_DIR':str(profile),'PERSONAL_CODEX_DAILY_PORT':str(port)})
                deadline=time.monotonic()+45
                while True:
                    if process.poll() is not None:raise AssertionError('Daily exited before readiness')
                    try:
                        status,_=request('/api/health')
                        if status==200:break
                    except (OSError,ValueError):pass
                    if time.monotonic()>deadline:raise AssertionError('Daily did not become healthy')
                    time.sleep(.1)
                timings.append(round(time.monotonic()-began,3));check(f'cycle {cycle+1} bundled auto-start',True)
                token=(profile/'owner.token').read_text().strip()
                check(f'cycle {cycle+1} owner authentication',request('/api/providers')[0]==401 and request('/api/providers',token)[0]==200)
                if cycle==0:
                    check('save synthetic conversation',request('/api/conversations',token,{'title':'Lifecycle synthetic conversation'})[0]==201)
                else:
                    rows=request('/api/conversations',token)[1]['conversations']
                    check('full application restart preserves conversation',any(row['title']=='Lifecycle synthetic conversation' for row in rows))
                subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True,capture_output=True)
                check(f'cycle {cycle+1} signature after startup',True)
                process.terminate();process.wait(timeout=10)
                deadline=time.monotonic()+10
                while True:
                    try:request('/api/health')
                    except OSError:break
                    if time.monotonic()>deadline:raise AssertionError('Owned backend outlived Daily parent')
                    time.sleep(.1)
                check(f'cycle {cycle+1} parent-death cleanup',True)
            finally:
                # Only the session created by this exact disposable test is eligible for cleanup.
                if process:
                    try:os.killpg(process.pid,signal.SIGTERM)
                    except ProcessLookupError:pass
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
                log.close()
        subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True,capture_output=True)
        check('no cache writes into signed runtime',not list((app/'Contents/Resources/runtime').rglob('__pycache__')))
        c=HTTPConnection('127.0.0.1',11434,timeout=3)
        try:c.request('GET','/api/version');r=c.getresponse();check('existing Ollama remains live',r.status==200);r.read(10000)
        finally:c.close()
        completed=True
    finally:
        (out/'evidence.json').write_text(json.dumps({'scope':'real Daily process and HTTP lifecycle; not mouse double-click or complete visual acceptance','completed':completed,'all_passed':completed and all(c['status']=='PASS' for c in checks),'checks':checks,'backend_ready_seconds':timings,'owner_profile_used':False,'jarvis_accessed':False},indent=2)+'\n')
        print(json.dumps({'completed':completed,'checks':len(checks),'backend_ready_seconds':timings}))

if __name__=='__main__':main()
