"""Explicit private inference peers. Credentials live only in this backend process.

TLS uses the requested Tailscale hostname while the TCP address is pinned to one
validated tailnet address. No redirects, proxies, public IPs or silent retries.
"""
from __future__ import annotations

import http.client
import io
import os
import ipaddress
import json
import re
import socket
import ssl
import stat
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlsplit

try:
    from . import network_policy, providers
except ImportError:
    import network_policy, providers

KIND = "jarvis"
_SESSIONS = {}
_FALLBACK_APPROVALS = {}
_LOCK = threading.RLock()
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.ts\.net")


def endpoint(value):
    if not isinstance(value, str) or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError("Use a private Tailscale HTTPS address")
    parsed = urlsplit(value)
    if parsed.scheme == 'ssh':
        if (not parsed.username or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',parsed.username)
                or parsed.username == 'root' or parsed.password or parsed.port
                or parsed.path not in ('','/') or parsed.query or parsed.fragment
                or not parsed.hostname or not tailnet_address(parsed.hostname)):
            raise ValueError('Use ssh://existing-user@Tailscale-IP, without a password or path')
        host='['+parsed.hostname+']' if ':' in parsed.hostname else parsed.hostname
        return 'ssh://' + parsed.username + '@' + host
    if (parsed.scheme != "https" or not _HOST.fullmatch(parsed.netloc)
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Use https://device.tailnet.ts.net without ports, credentials or paths")
    return "https://" + parsed.netloc


def tailnet_address(value):
    address = ipaddress.ip_address(value)
    return (address in ipaddress.ip_network("100.64.0.0/10") if address.version == 4
            else address in ipaddress.ip_network("fd7a:115c:a1e0::/48"))


class PrivateConnection(http.client.HTTPSConnection):
    def connect(self):
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not addresses or any(not tailnet_address(row[4][0]) for row in addresses):
            raise providers.ProviderTransportError("JARVIS must resolve only to private Tailscale addresses")
        # Pin the checked address. TLS still verifies the original hostname and system trust chain.
        self.sock = socket.create_connection((addresses[0][4][0], self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)
        except BaseException:
            self.sock.close()
            raise


def connection(host, port, timeout):
    endpoint("https://" + host)
    if port != 443: raise providers.ProviderTransportError("Private inference requires HTTPS port 443")
    return PrivateConnection(host, port, timeout=timeout, context=ssl.create_default_context())


def validated_ssh_identity(value):
    """Validate only file metadata; SSH alone reads the selected private key."""
    if not isinstance(value,str) or not value or len(value)>1024 or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError('Choose an existing private SSH key under your home .ssh directory')
    home=Path.home().absolute();root=home/'.ssh'
    path=Path(value).expanduser()
    if not path.is_absolute() or '..' in path.parts or root not in path.parents:
        raise ValueError('Choose an existing private SSH key under your home .ssh directory')
    try:
        current=home
        for part in path.relative_to(home).parts:
            current=current/part;info=current.lstat()
            if stat.S_ISLNK(info.st_mode):raise ValueError('SSH key aliases are not accepted')
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:
            raise ValueError('SSH key must be a private owner-only regular file')
    except OSError:
        raise ValueError('Selected SSH identity is unavailable') from None
    return str(path)


def ssh_identity_options(value=None):
    if value is not None:return ['-i',validated_ssh_identity(value)]
    # Compatibility with the accepted owner's installation. A new installation
    # without that file uses OpenSSH's standard identity names and existing agent.
    legacy=Path.home()/'.ssh/personal_codex_jarvis_2026'
    if os.path.lexists(legacy):return ['-i',validated_ssh_identity(str(legacy))]
    return []


class SSHPipe:
    """Authenticated SSH stdio forwarding; no Mac listener, proxy or remote shell."""
    def __init__(self, address, timeout, identity=None):
        parsed = urlsplit(endpoint(address))
        self.process = subprocess.Popen(['/usr/bin/ssh','-F','/dev/null','-T','-oBatchMode=yes',
            '-oStrictHostKeyChecking=yes','-oIdentitiesOnly=yes','-oForwardAgent=no','-oConnectTimeout=8',
            *ssh_identity_options(identity),'-W','127.0.0.1:8792',parsed.username+'@'+parsed.hostname],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.readers=0;self.owner_open=True;self.terminated=False;self.lock=threading.RLock()
        self.stderr_lock=threading.Lock();self.stderr_prefix=bytearray();self.stderr_done=threading.Event()
        self.stderr_thread=threading.Thread(target=self._drain_stderr,name='private-ssh-diagnostic',daemon=True)
        self.stderr_thread.start()
        self.timed_out=False
        self.timer = threading.Timer(timeout,self._timeout);self.timer.daemon=True;self.timer.start()
    def _timeout(self):
        self.timed_out=True;self.shutdown()
    def _drain_stderr(self):
        # SSH can mention private paths/host identities. Keep only a bounded
        # in-memory prefix, drain the rest to avoid pipe deadlock, never log it.
        try:
            if self.process.stderr is not None:
                while True:
                    chunk=self.process.stderr.read(1024)
                    if not isinstance(chunk,bytes) or not chunk:break
                    with self.stderr_lock:
                        self.stderr_prefix.extend(chunk[:max(0,8192-len(self.stderr_prefix))])
        except (OSError,ValueError):pass
        finally:self.stderr_done.set()
    def sanitized_failure(self):
        self.stderr_done.wait(.3)
        with self.stderr_lock:text=bytes(self.stderr_prefix).decode('utf-8',errors='ignore').lower()
        if any(word in text for word in ('host key verification failed','remote host identification has changed',
                'no matching host key type','no matching key exchange method','no matching cipher')):
            return 'JARVIS SSH host identity verification failed'
        if any(word in text for word in ('permission denied','authentication failed','signing failed',
                'error loading key','load key','no such identity','too many authentication failures')):
            return 'JARVIS SSH authentication failed; check the existing SSH identity'
        if 'administratively prohibited' in text:
            return 'JARVIS SSH forwarding not authorised'
        if self.timed_out or 'timed out' in text or 'timeout' in text:
            return 'JARVIS SSH connection timed out'
        if any(word in text for word in ('connection refused','no route to host','network is unreachable',
                'could not resolve hostname','connection reset by peer')):
            return 'JARVIS connection failed: SSH destination unreachable'
        # Unknown failures are not evidence that authentication succeeded. Fail
        # closed rather than silently treating every EOF/exit255 as an outage.
        return 'JARVIS SSH session failed before a valid model response'
    def sendall(self, data):
        self.process.stdin.write(data);self.process.stdin.flush()
    def makefile(self,*args,**kwargs):
        owner=self
        class Reader(io.BufferedReader):
            def close(reader):
                if reader.closed:return
                try:super().close()
                finally:
                    with owner.lock:
                        owner.readers-=1
                        if not owner.owner_open and owner.readers==0:owner.shutdown()
        with self.lock:
            self.readers+=1
            return Reader(io.FileIO(os.dup(self.process.stdout.fileno()),'rb'))
    def shutdown(self,*args):
        with self.lock:
            if self.terminated:return
            self.terminated=True
        if hasattr(self,'timer'):self.timer.cancel()
        if self.process.poll() is None:
            self.process.terminate()
            try:self.process.wait(timeout=.5)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        self.stderr_thread.join(timeout=.5)
        for stream in (self.process.stdin,self.process.stdout,self.process.stderr):
            if stream:
                try:stream.close()
                except OSError:pass
    def close(self):
        # Match socket.makefile lifetime: closing the connection must not close
        # a response body which HTTPResponse is still reading (HTTP/1.0/close).
        with self.lock:
            self.owner_open=False
            if self.readers==0:self.shutdown()


class SSHConnection(http.client.HTTPConnection):
    def __init__(self, address, timeout, identity=None):
        super().__init__('127.0.0.1',8792,timeout=timeout)
        self.address=endpoint(address)
        self.identity=identity
    def connect(self): self.sock=SSHPipe(self.address,self.timeout,self.identity)
    def request(self,*args,**kwargs):
        try:return super().request(*args,**kwargs)
        except (OSError,http.client.HTTPException):
            if isinstance(self.sock,SSHPipe):
                raise providers.ProviderTransportError(self.sock.sanitized_failure()) from None
            raise
    def getresponse(self):
        pipe=self.sock
        try:return super().getresponse()
        except (OSError,http.client.HTTPException):
            if isinstance(pipe,SSHPipe):
                raise providers.ProviderTransportError(pipe.sanitized_failure()) from None
            raise


def catalogue(address, token, stop_check=None, ssh_identity=None):
    address = endpoint(address)
    if (not isinstance(token, str) or not 32 <= len(token) <= 512
            or not token.isascii() or any(c.isspace() for c in token)):
        raise ValueError("A private inference credential is required")
    ssh = address.startswith('ssh://')
    if ssh_identity is not None:
        if not ssh:raise ValueError('An SSH identity requires an SSH connection')
        validated_ssh_identity(ssh_identity)
    conn = SSHConnection(address,10,ssh_identity) if ssh else connection(urlsplit(address).hostname, 443, 5)
    guard=providers._StreamGuard(conn,stop_check or (lambda:False),12)
    reply=None
    try:
        if stop_check and stop_check():raise providers.ProviderTransportError('Private discovery cancelled')
        conn.request("GET", "/v1/models" if ssh else "/api/tags", headers={"Authorization": "Bearer " + token, "Connection": "close"})
        guard.socket=conn.sock
        reply = conn.getresponse()
        if reply.status != 200:
            raise providers.ProviderTransportError("JARVIS discovery failed (HTTP %s); no redirect or fallback attempted" % reply.status)
        raw = reply.read(256_001)
        if len(raw) > 256_000: raise ValueError("JARVIS catalogue exceeds limit")
        data = json.loads(raw)
        if not isinstance(data, dict) or (not ssh and data.get("service") != "personal-codex-inference"):
            raise ValueError("The endpoint is not a Personal Codex inference service")
        rows = data.get("data") if ssh else data.get("models")
        if not isinstance(rows, list) or len(rows) > 64: raise ValueError("Invalid JARVIS model catalogue")
        names = [network_policy.model_tag(row["id" if ssh else "name"]) for row in rows if isinstance(row, dict)]
        if len(names) != len(rows) or len(names) != len(set(names)): raise ValueError("Invalid JARVIS model catalogue")
        return names
    except providers.ProviderTransportError:
        if guard.reason:raise providers.ProviderTransportError(guard.reason) from None
        raise
    except ssl.SSLError:
        raise providers.ProviderTransportError('JARVIS TLS identity verification failed') from None
    except (OSError,http.client.HTTPException) as error:
        raise providers.ProviderTransportError('JARVIS connection failed: '+type(error).__name__) from None
    except (KeyError,TypeError,json.JSONDecodeError):
        raise providers.ProviderTransportError('JARVIS returned an invalid model catalogue') from None
    finally:
        guard.close()
        if reply is not None:reply.close()
        conn.close()


def remember(address, token, models, auto_fallback=True, ssh_identity=None):
    address = endpoint(address)
    with _LOCK:
        value = (token, tuple(models), bool(auto_fallback), ssh_identity)
        if _SESSIONS.get(address) != value: _SESSIONS[address] = value
        _FALLBACK_APPROVALS[address]=bool(auto_fallback)


def forget():
    with _LOCK: _SESSIONS.clear();_FALLBACK_APPROVALS.clear()


def authorize_local_fallback(address,enabled):
    with _LOCK:_FALLBACK_APPROVALS[endpoint(address)]=bool(enabled)


def connected(provider):
    with _LOCK: session = _SESSIONS.get(provider.get('endpoint'))
    return bool(session and provider.get('model') in session[1])


def fallback_enabled(provider):
    with _LOCK:
        session = _SESSIONS.get(provider.get('endpoint'))
        return bool(_FALLBACK_APPROVALS.get(provider.get('endpoint'),session[2] if session else False))


def refresh_catalogue(provider):
    with _LOCK: session = _SESSIONS.get(provider.get('endpoint'))
    if not session: raise providers.ProviderTransportError('Reconnect JARVIS in Settings; credential is not saved on disk')
    models = catalogue(provider['endpoint'], session[0], ssh_identity=session[3])
    remember(provider['endpoint'], session[0], models, session[2],session[3])
    return models


def transport_for(provider):
    address = endpoint(provider.get("endpoint"))
    with _LOCK: session = _SESSIONS.get(address)
    if not session or provider.get("model") not in session[1]:
        raise providers.ProviderTransportError("JARVIS connection failed. Reconnect JARVIS in Settings, or select a Mac model; no request was sent")
    ssh = address.startswith('ssh://')
    if ssh:
        adapter = providers.OpenAIStreamTransport(timeout=120,secret_ref='PRIVATE_SESSION',
            secret_reader=lambda _:session[0],connection_factory=lambda host,port,timeout:SSHConnection(address,timeout,session[3]))
    else:
        adapter = providers.OllamaStreamTransport(timeout=120, connection_factory=connection,
            headers={"Authorization": "Bearer " + session[0]})
    def invoke(request):
        stopped = request.get('stop_check') or (lambda: False)
        def revoked():
            with _LOCK: current = _SESSIONS.get(address)
            return stopped() or current is not session
        if revoked(): raise providers.ProviderTransportError('JARVIS disconnected before inference')
        return adapter({**request, 'endpoint':'http://127.0.0.1:8792/v1' if ssh else address,'stop_check': revoked})
    return invoke


def location(provider):
    if provider.get("kind") == KIND: return "jarvis"
    if provider.get("kind") == "mac-worker": return "mac-worker"
    if provider.get("kind") == "ollama" and network_policy.workstation_mode(): return "mac-local"
    return "backend-loopback" if not provider.get("cloud_allowed") else "external"


class AutoConnection:
    """Owned, cancellable metadata reconnection; never retries an inference request."""
    def __init__(self, load, register, stop, interval=30):
        self.load,self.register,self.stop,self.interval=load,register,stop,interval
        self.lock=threading.RLock();self.paused=False;self.epoch=0;self.thread=None;self.override={}
        self.state={'status':'connecting','revision':0,'models':[]}

    def update(self,status,models=None):
        with self.lock:
            models=self.state['models'] if models is None else list(models)
            if status!=self.state['status'] or models!=self.state['models']:
                self.state={'status':status,'models':models,'revision':self.state['revision']+1}

    def snapshot(self):
        with self.lock:return {**self.state,'models':list(self.state['models'])}

    def pause(self):
        with self.lock:self.paused=True;self.epoch+=1;self.update('paused')
        forget()

    def manual(self,models,saved,auto_fallback=True):
        with self.lock:
            self.epoch+=1;self.paused=not saved;self.override={'auto_fallback':auto_fallback};self.update('available',models)

    def refresh_once(self):
        with self.lock:
            if self.paused or self.stop.is_set():return
            epoch=self.epoch
        def cancelled():
            with self.lock:return self.stop.is_set() or self.paused or epoch!=self.epoch
        data=None
        try:
            data=self.load()
            with self.lock:data.update(self.override)
            if data.pop('auto_connect',True) is not True:
                self.update('disabled');return
            with self.lock:
                if cancelled():return
                authorize_local_fallback(data['endpoint'],data.get('auto_fallback',True))
            identity={'ssh_identity':data['ssh_identity']} if 'ssh_identity' in data else {}
            models=catalogue(data['endpoint'],data['token'],stop_check=cancelled,**identity)
            if not models:raise ValueError('No approved models')
            with self.lock:
                if self.paused or epoch!=self.epoch or self.stop.is_set():return
                self.register(data,models);self.update('available',models)
        except FileNotFoundError:
            if not cancelled():self.update('unconfigured',[])
        except (ValueError,OSError) as error:
            with self.lock:
                if not self.paused and epoch==self.epoch and not self.stop.is_set():
                    if data and providers.classify_provider_error(error) not in {'unreachable','timeout'}:
                        authorize_local_fallback(data['endpoint'],False)
                    self.update('offline')

    def start(self):
        def run():
            while not self.stop.is_set():
                self.refresh_once()
                if self.stop.wait(self.interval):break
        self.thread=threading.Thread(target=run,name='private-model-discovery',daemon=True);self.thread.start()

    def close(self):
        self.stop.set();self.pause()
        if self.thread:self.thread.join(timeout=2)
        return not self.thread or not self.thread.is_alive()
