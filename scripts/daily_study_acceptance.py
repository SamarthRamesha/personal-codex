#!/usr/bin/env python3
"""Explicit synthetic packaged-runtime acceptance; never opens an existing owner profile."""
import argparse
from http.client import HTTPConnection
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time
import zipfile


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--daily',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--alternate-model',default='llama3.2:3b',choices=['llama3.2:3b','gemma3:1b'])
    p.add_argument('--live',action='store_true',help='invoke the installed local qwen model on synthetic study data')
    p.add_argument('--private-hybrid',action='store_true',help='exercise the integrated Daily workstation policy')
    a=p.parse_args();out=a.output.resolve();out.mkdir(mode=0o700)
    runtime=a.daily.resolve(strict=True)/'Contents/Resources/runtime'
    sys.dont_write_bytecode=True;sys.path.insert(0,str(runtime))
    os.environ.update(PERSONAL_CODEX_DATA=str(out/'state'),PERSONAL_CODEX_INFERENCE_POLICY='private-hybrid' if a.private_hybrid else 'offline',
        PERSONAL_CODEX_PROJECT_ROOTS=str(out/'state/projects'),PERSONAL_CODEX_OFFLINE_MODEL='qwen3.5:9b',
        PERSONAL_CODEX_INSTALLED_OFFLINE_MODELS='qwen3.5:9b,'+a.alternate_model,PERSONAL_CODEX_OFFLINE_MODELS=a.alternate_model,
        PERSONAL_CODEX_NATIVE_GRANT=secrets.token_urlsafe(32),
        PERSONAL_CODEX_PDF_HELPER=str(a.daily.resolve()/'Contents/MacOS/personal-codex-daily'))
    from app import server,security,attachments,maintenance
    assert Path(server.__file__).is_relative_to(runtime),'Wrong backend source selected'
    token=secrets.token_urlsafe(32);server.AUTH=security.OwnerAuth(token);server.STORE=server.Store();server.seed_offline_providers()
    http=server.runtime.ControlServer(('127.0.0.1',0),server.App)
    thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    checks=[];answers=[];completed=False;started=time.monotonic()
    def check(name,condition):
        checks.append({'name':name,'status':'PASS' if condition else 'FAIL'})
        if not condition:raise AssertionError(name)
    def api(path,body=None,code=200,method=None,native=False,raw=False,authorized=True):
        c=HTTPConnection('127.0.0.1',http.server_port,timeout=210)
        headers={'Content-Type':'application/json'}
        if authorized:headers['Authorization']='Bearer '+token
        if native:headers['X-Personal-Codex-Native']=os.environ['PERSONAL_CODEX_NATIVE_GRANT']
        try:
            c.request(method or ('POST' if body is not None else 'GET'),path,None if body is None else json.dumps(body),headers)
            r=c.getresponse();data=r.read(1_000_001)
            assert len(data)<=1_000_000,'Response bound'
            value=data.decode() if raw else json.loads(data)
            assert r.status==code,(path,r.status,value)
            return value
        finally:c.close()
    def chat(title):return api('/api/conversations',{'title':title,'provider_id':'offline-ollama-qwen3.5:9b'},201)['id']
    def turn(cid,prompt,provider=None,regenerate=False):
        base=f'/api/conversations/{cid}'
        body={'content':prompt}
        if provider:body['provider_id']=provider
        result=api(base+('/regenerate' if regenerate else '/messages'),body,202)
        mid=result['assistant_message_id'];frames=api(base+f'/messages/{mid}/stream',raw=True)
        row=server.STORE.one('SELECT content,status,model FROM messages WHERE id=?',(mid,))
        check('streamed complete '+str(len(answers)+1),'event: token' in frames and row['status']=='complete')
        answers.append({'prompt':prompt,'answer':row['content'],'model':row['model']});return row['content']
    try:
        api('/api/providers',code=401,authorized=False);check('owner authentication',True)
        fixtures=out/'documents';fixtures.mkdir();cid=chat('Synthetic study session');foreign=chat('Other synthetic chat')
        (fixtures/'notes.txt').write_text('Synthetic worked example: 6 times 7 equals 42.')
        (fixtures/'notes.md').write_text('# Synthetic revision\nA table: | quantity | value |\n|---|---|\n| sample | 50 |')
        m='http://schemas.openxmlformats.org/officeDocument/2006/math'
        with zipfile.ZipFile(fixtures/'fractions.docx','w') as z:
            z.writestr('word/document.xml',f'<document xmlns:m="{m}"><p><t>Worked fraction: </t><m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath><t> equals 0.5</t></p></document>')
        with zipfile.ZipFile(fixtures/'sampling.pptx','w') as z:
            for n in range(1,17):
                text='ZEPHYR sampling rule: sample at twice the signal frequency. Worked example: a 25 Hz signal needs a 50 Hz sampling rate.' if n==15 else 'Synthetic course introduction.'
                z.writestr(f'ppt/slides/slide{n}.xml',f'<slide><t>{text}</t></slide>')
        # Reuse the independently maintained tiny PDF writer; its fixture contains no private data.
        import importlib.util
        spec=importlib.util.spec_from_file_location('pdf_fixture',Path(__file__).with_name('mac_pdf_acceptance.py'))
        pdf=importlib.util.module_from_spec(spec);spec.loader.exec_module(pdf)
        (fixtures/'sampling.pdf').write_bytes(pdf.pdf_bytes(b'BT /F1 18 Tf 72 700 Td (Synthetic PDF: 6 times 7 equals 42.) Tj ET'))
        imported={}
        for name,needle in [('notes.txt','42'),('notes.md','quantity'),('fractions.docx','(1)/(2)'),('sampling.pptx','[Slide 15]'),('sampling.pdf','[Page 1]')]:
            path=fixtures/name;info=path.stat()
            # Keep sampling alone in the study chat; all formats are separately scoped fixtures.
            target=cid if name=='sampling.pptx' else foreign
            item=api('/api/native/attachments',{'conversation_id':target,'path':str(path),'device':info.st_dev,'inode':info.st_ino},201,native=True)
            imported[name]=item;check(name+' sandboxed extraction',needle in item['excerpt'])
        scan=fixtures/'scan.pdf';scan.write_bytes(pdf.pdf_bytes(b'72 700 20 20 re S'));info=scan.stat()
        error=api('/api/native/attachments',{'conversation_id':cid,'path':str(scan),'device':info.st_dev,'inode':info.st_ino},400,native=True)
        check('textless PDF honest refusal','No text was found' in error['error'])
        block=attachments.prompt_block(server.STORE,cid,'Explain slide 15',conversation=True,budget=1800)
        check('later slide citation and retrieval','Slide 15' in block and '50 Hz' in block)
        check('separate chat attachment isolation','fractions.docx' not in block and 'notes.txt' not in block)
        if a.live:
            answer=turn(cid,'From sampling.pptx slide 15, state the ZEPHYR rule and the required sampling rate for 25 Hz. Cite the filename and slide. Keep it short.')
            check('grounded numeric answer and citation','50' in answer and 'sampling.pptx' in answer and '15' in answer)
            answer=turn(cid,'Using that same rule and the previous 25 Hz example, what rate is required if the signal frequency doubles? Give the resulting numeric sampling rate in Hz.')
            check('contextual follow-up','100' in answer)
            turn(cid,'Ask exactly one short quiz question about the rule on slide 15. Do not give the answer; wait for me.')
            answer=turn(cid,'My answer is 60 Hz for a 30 Hz signal. Is that correct? Explain briefly.')
            check('answer feedback','60' in answer and ('correct' in answer.lower() or 'yes' in answer.lower()))
            turn(cid,'Reply exactly: local model switch checked',provider='offline-ollama-'+a.alternate_model)
            check('installed model switch',answers[-1]['model']==a.alternate_model)
            turn(cid,'',provider='offline-ollama-qwen3.5:9b',regenerate=True)
            pending=api(f'/api/conversations/{cid}/messages',{'content':'For a cancellation test, list 200 numbered arithmetic exercises with detailed worked answers.'},202)
            mid=pending['assistant_message_id'];deadline=time.monotonic()+20
            while not server.STORE.one('SELECT seq FROM message_chunks WHERE message_id=? LIMIT 1',(mid,)):
                if time.monotonic()>deadline:raise AssertionError('No live token arrived for cancellation')
                if server.STORE.one('SELECT status FROM messages WHERE id=?',(mid,))['status'] not in {'queued','streaming'}:raise AssertionError('Cancellation fixture finished before stop')
                time.sleep(.05)
            stopped=api(f'/api/conversations/{cid}/messages/{mid}/stop',{})
            api(f'/api/conversations/{cid}/messages/{mid}/stream',raw=True)
            row=server.STORE.one('SELECT status,content FROM messages WHERE id=?',(mid,))
            check('live stop retains partial output',stopped['stopped'] and row['status']=='stopped' and bool(row['content']))
        api(f'/api/conversations/{cid}',{'title':'Synthetic renamed study','pinned':True},method='PATCH')
        api(f'/api/conversations/{cid}',{'archived':True},method='PATCH')
        api(f'/api/conversations/{cid}',{'archived':False},method='PATCH')
        detail=api(f'/api/conversations/{cid}')['conversation']
        check('rename pin archive restore',detail['title']=='Synthetic renamed study' and detail['pinned'])
        parents=server.DATA/'projects';parents.mkdir(exist_ok=True);info=parents.stat()
        project=api('/api/native/projects',{'parent':str(parents),'name':'Synthetic Study Tools','device':info.st_dev,'inode':info.st_ino},201,native=True)
        nested=Path(project['path'])/'nested';nested.mkdir();info=nested.stat()
        rejected=api('/api/native/projects',{'parent':str(nested),'name':'RefuseNested','device':info.st_dev,'inode':info.st_ino},400,native=True)
        check('nested Git repository rejection','inside a Git repository' in rejected['error'] and not (nested/'RefuseNested').exists())
        snapshot=api('/api/maintenance/backup',{},201);source=server.DATA/'backups'/snapshot['filename']
        check('verified database snapshot',snapshot['integrity']=='ok' and hashlib.sha256(source.read_bytes()).hexdigest()==snapshot['sha256'])
        restored=out/'restored.sqlite3';maintenance.restore_new(source,restored)
        with sqlite3.connect(restored) as db:
            check('isolated restore preserves conversations and attachments',db.execute('SELECT count(*) FROM conversations').fetchone()[0]==2 and db.execute('SELECT count(*) FROM conversation_attachments').fetchone()[0]==5)
        api(f'/api/conversations/{foreign}/attachments/{imported["notes.txt"]["id"]}',method='DELETE')
        check('attachment removal preserves original source',(fixtures/'notes.txt').is_file())
        server.STORE.close();server.STORE=server.Store()
        detail=api(f'/api/conversations/{cid}')['conversation']
        check('database reopen preserves chat and attachment',detail['title']=='Synthetic renamed study' and len(api(f'/api/conversations/{cid}/attachments'))==1)
        check('packaged runtime remains immutable',not list(runtime.rglob('__pycache__')))
        completed=True
    finally:
        for event in list(server.conversations.GENERATIONS.values()):
            if hasattr(event,'set'):event.set()
        http.shutdown();http.server_close();thread.join();server.STORE.close()
        receipt={'scope':'packaged backend/API and sandboxed synthetic documents; not desktop UI acceptance','live_model':a.live,'seconds':round(time.monotonic()-started,2),'checks':checks,'answers':answers,'completed':completed,'failure_type':type(sys.exc_info()[1]).__name__ if sys.exc_info()[1] else None,'all_passed':completed and all(c['status']=='PASS' for c in checks),'jarvis_accessed':False}
        (out/'evidence.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({'passed':sum(c['status']=='PASS' for c in checks),'failed':sum(c['status']=='FAIL' for c in checks),'output':str(out)},indent=2))

if __name__=='__main__':main()
