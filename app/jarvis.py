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
        return 'ssh://' + parsed.username + '@' + parsed.hostname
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


class SSHPipe:
    """Authenticated SSH stdio forwarding; no Mac listener, proxy or remote shell."""
    def __init__(self, address, timeout):
        parsed = urlsplit(endpoint(address))
        identity = Path.home()/'.ssh/personal_codex_jarvis_2026'
        self.process = subprocess.Popen(['/usr/bin/ssh','-F','/dev/null','-T','-oBatchMode=yes',
            '-oStrictHostKeyChecking=yes','-oIdentitiesOnly=yes','-oForwardAgent=no','-oConnectTimeout=8',
            '-i',str(identity),'-W','127.0.0.1:8792',parsed.username+'@'+parsed.hostname],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        self.readers=0;self.owner_open=True;self.terminated=False;self.lock=threading.RLock()
        self.timer = threading.Timer(timeout,self.shutdown);self.timer.daemon=True;self.timer.start()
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
        for stream in (self.process.stdin,self.process.stdout):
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
    def __init__(self, address, timeout):
        super().__init__('127.0.0.1',8792,timeout=timeout)
        self.address=endpoint(address)
    def connect(self): self.sock=SSHPipe(self.address,self.timeout)


def catalogue(address, token):
    address = endpoint(address)
    if (not isinstance(token, str) or not 32 <= len(token) <= 512
            or not token.isascii() or any(c.isspace() for c in token)):
        raise ValueError("A private inference credential is required")
    ssh = address.startswith('ssh://')
    conn = SSHConnection(address,10) if ssh else connection(urlsplit(address).hostname, 443, 5)
    try:
        conn.request("GET", "/v1/models" if ssh else "/api/tags", headers={"Authorization": "Bearer " + token, "Connection": "close"})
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
    except (OSError, http.client.HTTPException, KeyError, TypeError, json.JSONDecodeError):
        raise providers.ProviderTransportError("JARVIS unavailable or returned an invalid catalogue; check TLS and authentication") from None
    finally:
        conn.close()


def remember(address, token, models, auto_fallback=True):
    address = endpoint(address)
    with _LOCK:
        value = (token, tuple(models), bool(auto_fallback))
        if _SESSIONS.get(address) != value: _SESSIONS[address] = value


def forget():
    with _LOCK: _SESSIONS.clear()


def connected(provider):
    with _LOCK: session = _SESSIONS.get(provider.get('endpoint'))
    return bool(session and provider.get('model') in session[1])


def fallback_enabled(provider):
    with _LOCK: session = _SESSIONS.get(provider.get('endpoint'))
    return bool(session and session[2])


def refresh_catalogue(provider):
    with _LOCK: session = _SESSIONS.get(provider.get('endpoint'))
    if not session: raise providers.ProviderTransportError('Reconnect JARVIS in Settings; credential is not saved on disk')
    models = catalogue(provider['endpoint'], session[0])
    remember(provider['endpoint'], session[0], models, session[2])
    return models


def transport_for(provider):
    address = endpoint(provider.get("endpoint"))
    with _LOCK: session = _SESSIONS.get(address)
    if not session or provider.get("model") not in session[1]:
        raise providers.ProviderTransportError("Reconnect JARVIS in Settings, or select a Mac model; no request was sent")
    ssh = address.startswith('ssh://')
    if ssh:
        adapter = providers.OpenAIStreamTransport(timeout=120,secret_ref='PRIVATE_SESSION',
            secret_reader=lambda _:session[0],connection_factory=lambda host,port,timeout:SSHConnection(address,timeout))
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
