"""SIMULATED private-peer acceptance. No JARVIS machine, model downloads or credentials.

Exercises actual HTTP streams, persistence and outage recovery on disposable
loopback servers. TLS/address-policy tests isolate only the network boundary.
"""
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import Mock, patch

from app import conversations, jarvis, jarvis_service, network_policy, providers, runtime, security
import app.server as server
import tests.test_conversations as fixtures

TOKEN = "synthetic-inference-token-" + "x" * 40
ADDRESS = "https://jarvis.fixture.ts.net"


class PeerPolicyTests(unittest.TestCase):
    def tearDown(self): jarvis.forget()

    def test_new_user_ssh_does_not_require_the_original_owners_key(self):
        process=Mock();process.poll.return_value=0
        with tempfile.TemporaryDirectory() as home, patch.object(jarvis.Path,'home',return_value=Path(home)), \
                patch.object(jarvis.subprocess,'Popen',return_value=process) as launch:
            pipe=jarvis.SSHPipe('ssh://user@100.64.0.9',5);pipe.close()
        args=launch.call_args.args[0]
        self.assertNotIn('-i',args)
        self.assertIn('-oStrictHostKeyChecking=yes',args)
        self.assertIn('-oIdentitiesOnly=yes',args)

    def test_ipv6_ssh_endpoint_preserves_url_brackets_across_validation(self):
        address='ssh://user@[fd7a:115c:a1e0::1234]'
        self.assertEqual(jarvis.endpoint(address),address)
        self.assertEqual(jarvis.endpoint(jarvis.endpoint(address)),address)

    def test_explicit_ssh_identity_is_bounded_to_private_owner_key_files(self):
        with tempfile.TemporaryDirectory() as home, patch.object(jarvis.Path,'home',return_value=Path(home)):
            key=Path(home)/'.ssh/custom key';key.parent.mkdir(mode=0o700);key.write_text('SYNTHETIC-NOT-A-KEY');key.chmod(0o600)
            self.assertEqual(jarvis.validated_ssh_identity(str(key)),str(key))
            key.chmod(0o644)
            with self.assertRaises(ValueError):jarvis.validated_ssh_identity(str(key))
            key.chmod(0o600)
            link=key.parent/'alias';link.symlink_to(key)
            for value in (str(link),str(Path(home)/'outside'),'-oProxyCommand=anything','/etc/passwd'):
                with self.subTest(value=value),self.assertRaises(ValueError):jarvis.validated_ssh_identity(value)

    def test_existing_legacy_identity_is_preserved_without_reading_its_contents(self):
        process=Mock();process.poll.return_value=0
        with tempfile.TemporaryDirectory() as home, patch.object(jarvis.Path,'home',return_value=Path(home)):
            key=Path(home)/'.ssh/personal_codex_jarvis_2026';key.parent.mkdir(mode=0o700);key.write_text('SYNTHETIC-NOT-A-KEY');key.chmod(0o600)
            with patch.object(jarvis.subprocess,'Popen',return_value=process) as launch:
                pipe=jarvis.SSHPipe('ssh://user@100.64.0.9',5);pipe.close()
            args=launch.call_args.args[0];self.assertEqual(args[args.index('-i')+1],str(key))

    def ssh_error(self, diagnostic, *, automatic=False):
        # A real local pipe, not an SSH attempt. Read the synthetic HTTP headers
        # before exiting so request-write timing cannot hide the stderr failure.
        code = ("import pathlib,sys\n"
                "for line in sys.stdin.buffer:\n"
                " if line == b'\\r\\n': break\n"
                "sys.stderr.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());sys.stderr.flush();sys.exit(255)\n")
        # Linux limits each argv entry independently. Keep the large synthetic
        # banner out of `python -c` so the test actually reaches the SSH reader.
        with tempfile.TemporaryDirectory(prefix='codex-ssh-fixture-') as scratch:
            diagnostic_path = os.path.join(scratch, 'diagnostic.bin')
            with open(diagnostic_path, 'wb') as stream: stream.write(diagnostic)
            child = subprocess.Popen([sys.executable, '-c', code, diagnostic_path], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            address = 'ssh://user@100.117.60.12'
            try:
                with patch.object(jarvis.subprocess, 'Popen', return_value=child) as launch:
                    if automatic:
                        control = jarvis.AutoConnection(lambda: {'endpoint': address, 'token': TOKEN, 'auto_fallback': True},
                                                        Mock(), threading.Event())
                        control.refresh_once()
                        result = jarvis.fallback_enabled({'endpoint': address})
                    else:
                        with self.assertRaises(ValueError) as caught:
                            jarvis.catalogue(address, TOKEN)
                        result = str(caught.exception)
                    self.assertEqual(launch.call_count, 1, 'SSH failures must not automatically retry')
                    return result
            finally:
                if child.poll() is None: child.kill(); child.wait()
                for stream in (child.stdin, child.stdout, child.stderr):
                    if stream: stream.close()

    def test_ssh_authentication_failure_is_not_an_offline_model(self):
        error = self.ssh_error(b'PRIVATE-IDENTITY-FIXTURE: Permission denied (publickey).\n')
        self.assertEqual(providers.classify_provider_error(error), 'unauthorised')
        self.assertNotIn('PRIVATE-IDENTITY-FIXTURE', error)

    def test_ssh_host_verification_failure_is_not_an_offline_model(self):
        error = self.ssh_error(b'PRIVATE-HOST-FIXTURE: Host key verification failed.\n')
        self.assertEqual(providers.classify_provider_error(error), 'unauthorised')
        self.assertNotIn('PRIVATE-HOST-FIXTURE', error)

    def test_ssh_authentication_revokes_automatic_fallback(self):
        self.assertFalse(self.ssh_error(b'Permission denied (publickey).\n', automatic=True))

    def test_ssh_model_port_refusal_preserves_approved_offline_fallback(self):
        message = b'channel 0: open failed: connect failed: Connection refused\n'
        self.assertEqual(providers.classify_provider_error(self.ssh_error(message)), 'unreachable')
        self.assertTrue(self.ssh_error(message, automatic=True))

    def test_large_ssh_diagnostic_is_drained_without_disclosure(self):
        error = self.ssh_error(b'Permission denied (publickey).\n' + b'PRIVATE-BANNER-FIXTURE' * 8192)
        self.assertEqual(providers.classify_provider_error(error), 'unauthorised')
        self.assertLess(len(error), 200)
        self.assertNotIn('PRIVATE-BANNER-FIXTURE', error)

    def test_unknown_ssh_failure_is_not_evidence_of_an_offline_model(self):
        error = self.ssh_error(b'PRIVATE-UNKNOWN-FIXTURE\n')
        self.assertEqual(providers.classify_provider_error(error), 'provider-error')
        self.assertNotIn('PRIVATE-UNKNOWN-FIXTURE', error)
        self.assertFalse(self.ssh_error(b'', automatic=True))

    def test_ssh_forwarding_policy_denial_does_not_allow_fallback(self):
        message = b'channel 0: open failed: administratively prohibited: open failed\n'
        self.assertEqual(providers.classify_provider_error(self.ssh_error(message)), 'unauthorised')
        self.assertFalse(self.ssh_error(message, automatic=True))

    def silent_ssh_stream(self, *, cancel=False, response_headers=False):
        # The child behaves like a silent SSH pipe, without connecting anywhere.
        code = 'import time;time.sleep(30)'
        if response_headers:
            code = ("import sys,time\nfor line in sys.stdin.buffer:\n"
                    " if line == b'\\r\\n': break\n"
                    "sys.stdout.buffer.write(b'HTTP/1.0 200 OK\\r\\nContent-Type: text/event-stream\\r\\n\\r\\n');"
                    "sys.stdout.flush();time.sleep(30)\n")
        child = subprocess.Popen([sys.executable, '-c', code],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stop = threading.Event()
        timer = threading.Timer(.2, stop.set) if cancel else None
        adapter = providers.OpenAIStreamTransport(timeout=5 if cancel else .25,
            connection_factory=lambda host, port, timeout: jarvis.SSHConnection('ssh://user@100.117.60.12', timeout))
        chunks = []
        started = time.monotonic()
        try:
            with patch.object(jarvis.subprocess, 'Popen', return_value=child):
                if timer: timer.start()
                with self.assertRaises(providers.ProviderTransportError) as caught:
                    adapter({'endpoint': 'http://127.0.0.1:8792/v1', 'kind': 'jarvis',
                             'model': 'fixture', 'prompt': 'fixture', 'stop_check': stop.is_set,
                             'on_text': chunks.append})
            if cancel:
                self.assertIn('cancelled', str(caught.exception).lower())
            else:
                self.assertEqual(providers.classify_provider_error(caught.exception), 'timeout')
            self.assertLess(time.monotonic() - started, 2)
            self.assertEqual(chunks, [])
            self.assertIsNotNone(child.poll(), 'silent SSH child must be reaped')
        finally:
            if timer: timer.cancel()
            if child.poll() is None: child.kill(); child.wait()
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream: stream.close()

    def test_silent_ssh_stream_timeout_is_bounded_and_reported(self):
        self.silent_ssh_stream()

    def test_silent_ssh_stream_cancellation_keeps_its_reason(self):
        self.silent_ssh_stream(cancel=True)

    def test_silent_ssh_response_body_timeout_is_reported(self):
        self.silent_ssh_stream(response_headers=True)

    def test_only_plain_private_https_origin_is_accepted(self):
        self.assertEqual(jarvis.endpoint(ADDRESS + '/'), ADDRESS)
        for value in ('http://jarvis.fixture.ts.net', 'https://example.com', ADDRESS+':443', ADDRESS+'/api',
                      ADDRESS+'?token=secret', 'https://user:secret@jarvis.fixture.ts.net', ADDRESS+'#x', None):
            with self.subTest(value=value), self.assertRaises(ValueError): jarvis.endpoint(value)

    def test_ssh_requires_existing_nonroot_user_and_tailnet_ip(self):
        self.assertEqual(jarvis.endpoint('ssh://samarthramesha@100.117.60.12'),'ssh://samarthramesha@100.117.60.12')
        for value in ('ssh://root@100.117.60.12','ssh://user@127.0.0.1','ssh://user@8.8.8.8',
                      'ssh://user:secret@100.117.60.12','ssh://user@100.117.60.12/run','ssh://user@100.117.60.12:22'):
            with self.subTest(value=value),self.assertRaises(ValueError):jarvis.endpoint(value)

    def test_ssh_uses_strict_host_verification_stdio_and_no_remote_command(self):
        process=Mock();process.poll.return_value=0
        with patch.object(jarvis.subprocess,'Popen',return_value=process) as launch:
            pipe=jarvis.SSHPipe('ssh://user@100.117.60.12',5);pipe.close()
        args=launch.call_args.args[0]
        self.assertIn('-oStrictHostKeyChecking=yes',args);self.assertIn('-oBatchMode=yes',args)
        self.assertIn('-oForwardAgent=no',args)
        self.assertEqual(args[-3:],['-W','127.0.0.1:8792','user@100.117.60.12'])
        self.assertNotIn('shell',launch.call_args.kwargs)

    def test_ssh_close_framed_response_remains_readable_until_body_finishes(self):
        # A real pipe reproduces HTTPConnection closing its socket before the
        # caller consumes a Connection: close body; no SSH/network is involved.
        child=subprocess.Popen([sys.executable,'-c',
            "import sys;sys.stdout.buffer.write(b'HTTP/1.0 200 OK\\r\\nContent-Length: 2\\r\\n\\r\\nok');sys.stdout.flush();sys.stdin.buffer.read()"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            with patch.object(jarvis.subprocess,'Popen',return_value=child):
                conn=jarvis.SSHConnection('ssh://user@100.117.60.12',3)
                conn.request('GET','/v1/models')
                response=conn.getresponse()
                self.assertTrue(response.will_close)
                self.assertEqual(response.read(100),b'ok')
                response.close();conn.close()
            self.assertIsNotNone(child.poll())
        finally:
            if child.poll() is None:child.kill();child.wait()

    def test_addresses_must_be_in_tailscale_ranges(self):
        for value in ('100.117.60.12','fd7a:115c:a1e0::1234'): self.assertTrue(jarvis.tailnet_address(value))
        for value in ('127.0.0.1','192.168.1.2','8.8.8.8','100.128.1.2','::1','fd00::1'):
            self.assertFalse(jarvis.tailnet_address(value))

    def test_public_dns_is_refused_before_any_connection(self):
        with patch.object(socket,'getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',443))]), \
                patch.object(socket,'create_connection') as connect:
            with self.assertRaises(providers.ProviderTransportError): jarvis.PrivateConnection('jarvis.fixture.ts.net').connect()
            connect.assert_not_called()

    def test_checked_ip_is_pinned_but_tls_uses_original_hostname(self):
        raw=Mock(); context=Mock(); context.wrap_socket.return_value=Mock()
        conn=jarvis.PrivateConnection('jarvis.fixture.ts.net',timeout=5)
        conn._context=context
        with patch.object(socket,'getaddrinfo',return_value=[(2,1,6,'',('100.117.60.12',443))]), \
                patch.object(socket,'create_connection',return_value=raw) as connect:
            conn.connect()
        connect.assert_called_once_with(('100.117.60.12',443),5)
        context.wrap_socket.assert_called_once_with(raw,server_hostname='jarvis.fixture.ts.net')

    def test_tls_failure_closes_socket_without_fallback(self):
        raw=Mock(); conn=jarvis.PrivateConnection('jarvis.fixture.ts.net'); conn._context=Mock()
        conn._context.wrap_socket.side_effect=OSError('synthetic certificate failure')
        with patch.object(socket,'getaddrinfo',return_value=[(2,1,6,'',('100.117.60.12',443))]), \
                patch.object(socket,'create_connection',return_value=raw):
            with self.assertRaises(OSError):conn.connect()
        raw.close.assert_called_once()

    def test_strict_offline_stays_offline_hybrid_is_explicit(self):
        provider={'kind':'jarvis','endpoint':ADDRESS,'model':'fixture:1b'}
        with patch.dict(os.environ,{'PERSONAL_CODEX_INFERENCE_POLICY':'offline'}):
            self.assertFalse(network_policy.provider_allowed(provider))
        with patch.dict(os.environ,{'PERSONAL_CODEX_INFERENCE_POLICY':'private-hybrid'}):
            self.assertTrue(network_policy.provider_allowed(provider))
            self.assertFalse(network_policy.provider_allowed({**provider,'endpoint':'https://example.com'}))
            self.assertFalse(network_policy.provider_allowed({**provider,'cloud_allowed':True}))

    def test_restart_or_disconnect_requires_new_credential(self):
        provider={'kind':'jarvis','endpoint':ADDRESS,'model':'fixture:1b'}
        jarvis.remember(ADDRESS,TOKEN,['fixture:1b'])
        self.assertTrue(callable(jarvis.transport_for(provider)))
        jarvis.forget()
        with self.assertRaisesRegex(ValueError,'Reconnect JARVIS'):jarvis.transport_for(provider)

    def test_offline_start_can_authorize_local_recovery_without_claiming_a_live_server(self):
        provider={'kind':'jarvis','endpoint':ADDRESS,'model':'fixture:1b'}
        jarvis.authorize_local_fallback(ADDRESS,True)
        self.assertTrue(jarvis.fallback_enabled(provider));self.assertFalse(jarvis.connected(provider))
        with self.assertRaisesRegex(ValueError,'connection failed'):jarvis.transport_for(provider)

    def test_refused_ssh_forward_is_unavailable_but_tls_failure_is_not(self):
        self.assertEqual(providers.classify_provider_error('Provider streaming failed: RemoteDisconnected'),'unreachable')
        self.assertNotEqual(providers.classify_provider_error('Provider streaming failed: SSLCertVerificationError'),'unreachable')

    def test_refresh_keeps_active_session_but_disconnect_revokes_it(self):
        provider={'kind':'jarvis','endpoint':ADDRESS,'model':'fixture:1b'}
        jarvis.remember(ADDRESS,TOKEN,['fixture:1b'])
        observed=[]
        def adapter(request):
            jarvis.remember(ADDRESS,TOKEN,['fixture:1b'])
            observed.append(request['stop_check']())
            jarvis.forget()
            observed.append(request['stop_check']())
            return {'text':'synthetic'}
        with patch.object(providers,'OllamaStreamTransport',return_value=adapter):
            jarvis.transport_for(provider)({'prompt':'synthetic'})
        self.assertEqual(observed,[False,True])


class PeerHttpTests(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        def adapter(request):
            self.calls.append(request)
            request['on_text']('Synthetic ');request['on_text']('server answer')
            return {'text':'Synthetic server answer','metrics':{'provider_reported':{'output_tokens':4,'generation_ns':1000000000}}}
        self.http=runtime.ControlServer(('127.0.0.1',0),jarvis_service.handler(
            security.OwnerAuth(TOKEN),['fixture:1b'],adapter=adapter,discover=lambda:['fixture:1b','unapproved:9b']),max_clients=4)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.connection_patch=patch.object(jarvis,'connection',lambda host,port,timeout:http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=timeout))
        self.connection_patch.start()
        self.env=patch.dict(os.environ,{'PERSONAL_CODEX_INFERENCE_POLICY':'private-hybrid'});self.env.start()

    def tearDown(self):
        jarvis.forget();self.env.stop();self.connection_patch.stop()
        self.http.shutdown();self.http.server_close();self.thread.join()

    def request(self,path,payload=None,token=TOKEN):
        headers={'Content-Type':'application/json','Authorization':'Bearer '+token}
        request=urllib.request.Request(f'http://127.0.0.1:{self.http.server_port}'+path,
            data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
        return urllib.request.urlopen(request,timeout=3)

    def test_catalogue_is_authenticated_and_only_lists_approved_installed_models(self):
        self.assertEqual(jarvis.catalogue(ADDRESS,TOKEN),['fixture:1b'])
        with self.assertRaises(ValueError):jarvis.catalogue(ADDRESS,'wrong-token-'+'x'*40)
        self.assertEqual(self.calls,[])

    def test_arbitrary_admin_paths_are_absent(self):
        for path in ('/api/pull','/api/delete','/api/tags?secret=x','/api/exec'):
            with self.subTest(path=path),self.assertRaises(urllib.error.HTTPError) as error:self.request(path,{})
            self.assertEqual(error.exception.code,404)
        self.assertEqual(self.calls,[])

    def test_unapproved_model_and_extra_options_are_rejected_before_inference(self):
        payload={'model':'fixture:1b','messages':[{'role':'user','content':'Synthetic question'}],'stream':True}
        for change in ({'model':'unapproved:9b'},{'stream':False},{'options':{'path':'/DATA'}},{'tools':['shell']}):
            with self.subTest(change=change),self.assertRaises(urllib.error.HTTPError) as error:self.request('/api/chat',{**payload,**change})
            self.assertEqual(error.exception.code,400)
        self.assertEqual(self.calls,[])

    def test_real_http_stream_and_provider_measurements(self):
        jarvis.remember(ADDRESS,TOKEN,['fixture:1b']);pieces=[]
        provider={'kind':'jarvis','endpoint':ADDRESS,'model':'fixture:1b'}
        result=jarvis.transport_for(provider)({**provider,'prompt':'Synthetic question','on_text':pieces.append})
        self.assertEqual(''.join(pieces),'Synthetic server answer')
        self.assertEqual(result['metrics']['provider_reported']['output_tokens'],4)
        self.assertIsNotNone(result['metrics']['first_text_ms'])
        self.assertTrue(self.calls[0]['bounded_options'])

    def test_authenticated_app_connect_saves_no_credential_and_disconnect_keeps_models(self):
        # Exercise the real backend registration path with an authenticated disposable Store.
        fixture=fixtures.ConversationStoreTests();fixture.setUp()
        old_auth=server.AUTH;server.AUTH=security.OwnerAuth('synthetic-owner-'+'y'*40)
        control=runtime.ControlServer(('127.0.0.1',0),server.App)
        thread=threading.Thread(target=control.serve_forever,daemon=True);thread.start()
        def post(path,data,authenticated=True):
            req=urllib.request.Request(f'http://127.0.0.1:{control.server_port}'+path,data=json.dumps(data).encode(),
                headers={'Content-Type':'application/json',**({'Authorization':'Bearer synthetic-owner-'+'y'*40} if authenticated else {})})
            with urllib.request.urlopen(req) as reply:return json.load(reply)
        try:
            payload={'endpoint':ADDRESS,'token':TOKEN,'confirm':True}
            with self.assertRaises(urllib.error.HTTPError) as error:post('/api/jarvis/connect',payload,False)
            self.assertEqual(error.exception.code,401)
            result=post('/api/jarvis/connect',payload)
            self.assertEqual(result['models'],['fixture:1b'])
            rows=server.STORE.rows('SELECT * FROM providers')
            self.assertNotIn(TOKEN,json.dumps(rows))
            self.assertNotIn(TOKEN,json.dumps(result))
            self.assertTrue(any(row['kind']=='jarvis' for row in rows))
            private=server.DATA/'jarvis-connection.json'
            private.write_text(json.dumps(payload));private.chmod(0o600)
            self.assertTrue(post('/api/jarvis/connect-saved',{'confirm':True})['connected'])
            post('/api/jarvis/connect-saved',{'confirm':True,'auto_fallback':False})
            self.assertFalse(jarvis.fallback_enabled({'endpoint':ADDRESS}))
            private.chmod(0o644)
            with self.assertRaises(urllib.error.HTTPError) as rejected:post('/api/jarvis/connect-saved',{'confirm':True})
            self.assertEqual(rejected.exception.code,409)
            post('/api/jarvis/disconnect',{})
            self.assertEqual(rows,server.STORE.rows('SELECT * FROM providers'))
        finally:
            control.shutdown();control.server_close();thread.join();server.AUTH=old_auth;fixture.tearDown()

    def test_conversation_survives_peer_outage_and_explicit_local_retry(self):
        fixture=fixtures.ConversationStoreTests();fixture.setUp()
        conversations.TRANSPORT=None
        try:
            store=fixture.store
            store.write('INSERT INTO providers (id,kind,endpoint,model,secret_ref,created_at) VALUES (?,?,?,?,?,?)',
                        ('peer','jarvis',ADDRESS,'fixture:1b','',server.now()))
            row=conversations.create_conversation(store,provider_id='peer',model='fixture:1b')
            peer=store.one('SELECT * FROM providers WHERE id=?',('peer',))
            jarvis.remember(ADDRESS,TOKEN,['fixture:1b'])
            first=conversations.start_turn(store,row,'Synthetic question',provider=peer)
            first_row=conversations.wait_for_message(store,first['assistant_message_id'])
            self.assertEqual((first_row['status'],first_row['inference_location']),('complete','jarvis'))
            jarvis.forget()
            failed=conversations.start_turn(store,row,'Second synthetic question',provider=peer)
            failed_row=conversations.wait_for_message(store,failed['assistant_message_id'])
            self.assertEqual(failed_row['status'],'error');self.assertEqual(len(self.calls),1)
            # No implicit replay on a different model or after a partial response.
            self.assertIn('Reconnect JARVIS',failed_row['error'])
            local={**store.one('SELECT * FROM providers WHERE id=?',(fixture.provider_id,)),
                   'model':network_policy.offline_models()[0]}
            conversations.TRANSPORT=fixtures.streaming_transport(('Synthetic local recovery',))
            retry=conversations.start_turn(store,row,'',provider=local,regenerate=True)
            recovered=conversations.wait_for_message(store,retry['assistant_message_id'])
            self.assertEqual((recovered['status'],recovered['inference_location']),('complete','mac-local'))
            self.assertTrue(conversations.drain())
            store.close();fixture.store=server.STORE=server.Store()
            saved=conversations.conversation_detail(fixture.store,row['id'])['messages']
            self.assertEqual([m['inference_location'] for m in saved if m['role']=='assistant'],['jarvis','jarvis','mac-local'])
            self.assertNotIn(TOKEN,json.dumps(saved))
        finally: fixture.tearDown()

    def test_automatic_fallback_is_attributed_and_never_combines_partial_answers(self):
        fixture=fixtures.ConversationStoreTests();fixture.setUp()
        try:
            store=fixture.store;local_model=network_policy.offline_models()[0]
            inventory=patch.dict(os.environ,{'PERSONAL_CODEX_INSTALLED_OFFLINE_MODELS':local_model+',gemma3:1b',
                'PERSONAL_CODEX_OFFLINE_MODELS':'gemma3:1b'})
            inventory.start()
            store.write('UPDATE providers SET model=? WHERE id=?',(local_model,fixture.provider_id))
            store.write('INSERT INTO providers (id,kind,endpoint,model,secret_ref,created_at) VALUES (?,?,?,?,?,?)',
                        ('aaa-small-model','ollama',network_policy.OLLAMA_ENDPOINT,'gemma3:1b','',0))
            store.write('INSERT INTO providers (id,kind,endpoint,model,secret_ref,created_at) VALUES (?,?,?,?,?,?)',
                        ('peer','jarvis',ADDRESS,'fixture:1b','',server.now()))
            peer=store.one('SELECT * FROM providers WHERE id=?',('peer',))
            for partial,enabled in ((False,True),(True,True),(False,False)):
                jarvis.remember(ADDRESS,TOKEN,['fixture:1b'],enabled);calls=[]
                def adapter(request):
                    calls.append(request['kind'])
                    if request['kind']=='jarvis':
                        if partial:request['on_text']('partial remote answer')
                        raise providers.ProviderTransportError('Provider connection failed: ConnectionRefusedError')
                    request['on_text']('Local fallback answer')
                    return {'text':'Local fallback answer'}
                conversations.TRANSPORT=adapter
                row=conversations.create_conversation(store,provider_id='peer')
                turn=conversations.start_turn(store,row,'Synthetic question',provider=peer)
                result=conversations.wait_for_message(store,turn['assistant_message_id'])
                if not partial and enabled:
                    self.assertEqual((result['status'],result['inference_location'],result['fallback_from']),('complete','mac-local','jarvis'))
                    self.assertEqual(result['model'],local_model);self.assertEqual(calls,['jarvis','ollama'])
                else:
                    self.assertEqual(result['status'],'error');self.assertEqual(calls,['jarvis'])
                self.assertTrue(conversations.drain())
        finally:
            if 'inventory' in locals():inventory.stop()
            fixture.tearDown()
