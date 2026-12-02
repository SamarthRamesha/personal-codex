"""Approval-gated provider HTTP adapters.

Standard library only. Every adapter is a callable taking one request object of
``kind``, ``endpoint``, ``model``, ``prompt``, and ``cloud_allowed``. The secret
reference and its value never appear in that request: an OpenAI-compatible
adapter resolves its credential lazily, per call, from the named environment
variable, and never logs or persists it.

Hardening rules shared by both adapters:
- only absolute http(s) endpoints without embedded credentials
- a non-loopback endpoint is refused unless the provider is cloud-consented
- redirects are never followed (``http.client`` does not follow them); a 3xx is an error
- proxy environment variables are ignored (no ``urllib`` opener is used)
- bounded response bytes, bounded error text, per-call connection timeout
- no shared connection state, so concurrent invocations cannot cross responses
"""
from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from urllib.parse import urlsplit

try:
    import network_policy, model_observations
except ImportError:
    from app import network_policy, model_observations

DEFAULT_TIMEOUT_SECONDS = 60.0
OFFLINE_TIMEOUT_SECONDS = 180.0
MAX_PROVIDER_RESPONSE_BYTES = 1_000_000
MAX_ERROR_TEXT = 240
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
SUPPORTED_KINDS = {"ollama", "openai-compatible"}


class ProviderTransportError(ValueError):
    """Failure that is safe to show to the operator; never contains credentials."""


def _endpoint(endpoint: str):
    if not isinstance(endpoint, str) or not endpoint:
        raise ProviderTransportError("Provider endpoint is required")
    parts = urlsplit(endpoint)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ProviderTransportError("Provider endpoint must be an absolute http(s) URL without embedded credentials")
    try:
        port = parts.port
    except ValueError:
        raise ProviderTransportError("Provider endpoint has an invalid port")
    return parts, parts.hostname.lower(), port


SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)(authorization|api[_-]?key|token|secret|password)\s*[:=]\s*[^\s,\"}]+"),
    re.compile(r"[A-Za-z0-9_-]{32,}"),
)


def redact_provider_text(text: str) -> str:
    """Provider error bodies can echo credentials; scrub obvious secret shapes before display/storage."""
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text


def _safe_error(status: int, body: bytes) -> str:
    text = body[:MAX_ERROR_TEXT].decode("utf-8", errors="replace")
    text = " ".join(text.split())
    text = redact_provider_text(text)
    return f"Provider returned HTTP {status}: {text}" if text else f"Provider returned HTTP {status}"


def post_json(endpoint: str, path: str, payload: dict, *, headers=None, timeout: float = DEFAULT_TIMEOUT_SECONDS,
              max_bytes: int = MAX_PROVIDER_RESPONSE_BYTES, cloud_allowed: bool = False) -> dict:
    """POST a JSON body to an approved endpoint and return bounded parsed JSON."""
    parts, host, port = _endpoint(endpoint)
    if host not in LOOPBACK_HOSTS and not cloud_allowed:
        raise ProviderTransportError("Non-cloud provider transport refuses a non-loopback endpoint")
    if timeout <= 0:
        raise ProviderTransportError("Provider timeout must be positive")
    body = json.dumps(payload).encode("utf-8")
    request_headers = {"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"}
    request_headers.update(headers or {})
    connection_class = HTTPSConnection if parts.scheme == "https" else HTTPConnection
    connection = connection_class(host, port, timeout=timeout)
    try:
        connection.request("POST", path, body=body, headers=request_headers)
        response = connection.getresponse()
        status = response.status
        data = response.read(max_bytes + 1)
    except (OSError, TimeoutError) as error:
        raise ProviderTransportError(f"Provider connection failed: {type(error).__name__}")
    finally:
        connection.close()
    if len(data) > max_bytes:
        raise ProviderTransportError("Provider response exceeded the size limit")
    if 300 <= status < 400:
        raise ProviderTransportError("Provider redirects are not permitted")
    if status != 200:
        raise ProviderTransportError(_safe_error(status, data))
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderTransportError("Provider returned malformed JSON")
    if not isinstance(parsed, dict):
        raise ProviderTransportError("Provider returned an unexpected response structure")
    return parsed


def _assistant_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = [part.get("text", "") for part in value if isinstance(part, dict)]
        return "".join(part for part in parts if isinstance(part, str))
    return ""


def _ollama_payload(request: dict, *, stream: bool) -> dict:
    model = request.get("model")
    endpoint = request.get("endpoint")
    prompt = request.get("prompt")
    if urlsplit(endpoint).path.rstrip("/").endswith("/api/generate"):
        payload = {"model": model, "prompt": prompt, "stream": stream}
    else:
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": stream}
    if network_policy.workstation_mode() and request.get("kind") != "jarvis":
        network_policy.require_provider(request)
        metadata = post_json(endpoint, "/api/show", {"model": model}, timeout=5)
        if metadata.get("remote_model") or metadata.get("remote_host"):
            raise ProviderTransportError("The selected Ollama tag points to a remote model")
        payload.update(think=False, keep_alive="3m", options={"num_ctx": 8192, "num_predict": 2048 if request.get("json_output") else 768, "temperature": 0.2})
        if request.get("json_output"):
            payload["format"] = "json"
    if request.get("bounded_options"):
        metadata = post_json(endpoint, "/api/show", {"model": model}, timeout=5)
        if metadata.get("remote_model") or metadata.get("remote_host"):
            raise ProviderTransportError("The selected Ollama tag points to a remote model")
        payload.update(think=False, keep_alive="1m", options={"num_ctx": 8192, "num_predict": 1024, "temperature": 0.2})
    return payload


class OllamaTransport:
    """Ollama ``/api/chat`` adapter (falls back to the ``/api/generate`` reply shape)."""

    def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS, max_bytes: int = MAX_PROVIDER_RESPONSE_BYTES):
        self.timeout, self.max_bytes = timeout, max_bytes

    def path(self, endpoint: str) -> str:
        path = urlsplit(endpoint).path.rstrip("/")
        if path.endswith("/api/chat") or path.endswith("/api/generate"):
            return path
        return f"{path}/api/chat"

    def __call__(self, request: dict) -> dict:
        started = time.monotonic()
        endpoint = request.get("endpoint")
        _endpoint(endpoint)
        payload = _ollama_payload(request, stream=False)
        timeout = OFFLINE_TIMEOUT_SECONDS if network_policy.workstation_mode() and request.get('kind') != 'jarvis' else self.timeout
        reply = post_json(endpoint, self.path(endpoint), payload, timeout=timeout,
                          max_bytes=self.max_bytes, cloud_allowed=bool(request.get("cloud_allowed")))
        if reply.get("error"):
            raise ProviderTransportError("Ollama reported an error for this model or request")
        if network_policy.workstation_mode() and (reply.get("remote_model") or reply.get("remote_host")):
            raise ProviderTransportError("Ollama returned an upstream model response")
        if request.get("json_output") and reply.get("done_reason") == "length":
            raise ProviderTransportError("Structured response reached its token limit; emit one small file change per proposal")
        message = reply.get("message")
        text = _assistant_text(message.get("content") if isinstance(message, dict) else reply.get("response"))
        if not text.strip():
            raise ProviderTransportError("Ollama response did not contain assistant text")
        return {"text": text, "model": request.get("model"),
                "metrics": model_observations.completed(started, reported=model_observations.reported_usage(reply))}


def openai_transport(secret_ref: str = "", *, secret_reader=None, timeout: float = DEFAULT_TIMEOUT_SECONDS,
                     max_bytes: int = MAX_PROVIDER_RESPONSE_BYTES):
    """Build an OpenAI-compatible chat-completions adapter bound to one env-var name.

    The credential is read at call time through ``secret_reader`` and is placed only
    in the outgoing Authorization header; it is never returned, logged, or stored.
    """
    reader = secret_reader or (lambda name: os.environ.get(name))

    def transport(request: dict) -> dict:
        started = time.monotonic()
        endpoint = request.get("endpoint")
        parts, _, _ = _endpoint(endpoint)
        cloud_allowed = bool(request.get("cloud_allowed"))
        headers = {}
        if secret_ref:
            credential = reader(secret_ref)
            if not credential:
                raise ProviderTransportError("Provider credential is unavailable: set the referenced environment variable")
            headers["Authorization"] = f"Bearer {credential}"
        elif cloud_allowed:
            raise ProviderTransportError("A cloud provider requires an environment-variable secret reference")
        path = parts.path.rstrip("/")
        if not path.endswith("/chat/completions"):
            path = f"{path}/chat/completions"
        payload = {"model": request.get("model"), "messages": [{"role": "user", "content": request.get("prompt")}], "stream": False}
        reply = post_json(endpoint, path, payload, headers=headers, timeout=timeout,
                          max_bytes=max_bytes, cloud_allowed=cloud_allowed)
        choices = reply.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderTransportError("Provider response did not contain a completion choice")
        message = choices[0].get("message")
        text = _assistant_text(message.get("content") if isinstance(message, dict) else None)
        if not text.strip():
            raise ProviderTransportError("Provider response did not contain assistant text")
        return {"text": text, "model": request.get("model"),
                "metrics": model_observations.completed(started, reported=model_observations.reported_usage(reply.get("usage"), kind="openai"))}

    return transport


def transport_for(provider: dict, secret_ref: str = ""):
    """Select the built-in adapter for a validated provider record."""
    kind = provider.get("kind")
    if kind == "ollama":
        return OllamaTransport()
    if kind == "openai-compatible":
        return openai_transport(secret_ref)
    raise ProviderTransportError("No provider transport is available for this provider kind")


# --- bounded streaming and provider discovery -----------------------------------------------------

MAX_STREAM_CHUNKS = 5_000


def get_json(endpoint: str, path: str, *, headers=None, timeout: float = DEFAULT_TIMEOUT_SECONDS,
             max_bytes: int = MAX_PROVIDER_RESPONSE_BYTES, cloud_allowed: bool = False) -> dict:
    """GET an approved endpoint with the same guards as `post_json` (no redirects, bounded bytes)."""
    parts, host, port = _endpoint(endpoint)
    if host not in LOOPBACK_HOSTS and not cloud_allowed:
        raise ProviderTransportError("Non-cloud provider transport refuses a non-loopback endpoint")
    if timeout <= 0:
        raise ProviderTransportError("Provider timeout must be positive")
    request_headers = {"Accept": "application/json", "Connection": "close"}
    request_headers.update(headers or {})
    connection_class = HTTPSConnection if parts.scheme == "https" else HTTPConnection
    connection = connection_class(host, port, timeout=timeout)
    try:
        connection.request("GET", path, headers=request_headers)
        response = connection.getresponse()
        status = response.status
        data = response.read(max_bytes + 1)
    except (OSError, TimeoutError) as error:
        raise ProviderTransportError(f"Provider connection failed: {type(error).__name__}")
    finally:
        connection.close()
    if len(data) > max_bytes:
        raise ProviderTransportError("Provider response exceeded the size limit")
    if 300 <= status < 400:
        raise ProviderTransportError("Provider redirects are not permitted")
    if status != 200:
        raise ProviderTransportError(_safe_error(status, data))
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderTransportError("Provider returned malformed JSON")
    if not isinstance(parsed, dict):
        raise ProviderTransportError("Provider returned an unexpected response structure")
    return parsed


def discover_model_catalog(endpoint: str, *, timeout: float = 5.0, cloud_allowed: bool = False) -> list[dict]:
    """Explicit bounded metadata read; no inference, downloads or capability guesses."""
    parts, _, _ = _endpoint(endpoint)
    base = parts.path.rstrip("/")
    if base.endswith("/api/chat") or base.endswith("/api/generate"):
        base = base.rsplit("/api/", 1)[0]
    reply = get_json(endpoint, f"{base}/api/tags", timeout=timeout, cloud_allowed=cloud_allowed)
    if not isinstance(reply.get("models"), list):
        raise ProviderTransportError("Provider returned an unexpected response for model catalogue")
    return model_observations.model_catalog(reply.get("models"))


def discover_models(endpoint: str, *, timeout: float = 5.0, cloud_allowed: bool = False) -> list[str]:
    """Compatibility view used by discovery, chats and the existing worker allowlist."""
    return [row["name"] for row in discover_model_catalog(endpoint, timeout=timeout, cloud_allowed=cloud_allowed)]


class _StreamGuard:
    """Wake a blocked HTTP read on cancellation or total timeout, without accepting partial text."""
    def __init__(self, connection, stop_check, timeout):
        self.connection=connection;self.stop_check=stop_check;self.socket=None
        self.deadline=time.monotonic()+timeout;self.finished=threading.Event();self.reason=""
        self.thread=threading.Thread(target=self._watch,name="provider-stop",daemon=True)
        self.thread.start()

    def _watch(self):
        while not self.finished.wait(.1):
            try:stopped=self.stop_check()
            except Exception:stopped=True
            if stopped or time.monotonic()>=self.deadline:
                self.reason="Provider stream cancelled" if stopped else "Provider total timeout exceeded"
                sock=self.connection.sock or self.socket
                if sock is not None:
                    try:sock.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
                self.connection.close()
                return

    def close(self):
        # A transport's own deadline can close its pipe just before the watcher
        # wakes. Preserve that timeout instead of reporting an incomplete frame.
        if not self.reason and time.monotonic() >= self.deadline:
            self.reason="Provider total timeout exceeded"
        self.finished.set();self.thread.join(timeout=.3)


class OllamaStreamTransport:
    """Streaming Ollama adapter that never exposes partial output as a proposal.

    Chunks are accumulated under a byte cap and a chunk cap. A malformed chunk, a response without a
    terminal ``done`` marker, an oversized reply, or a cancellation request raises instead of returning
    text, so an incomplete stream can never become an approved proposal. `on_chunk` receives byte
    counts only, for progress UI and tests. `on_text` is the display-only channel used by chat: the
    returned text, not the deltas, is the only value any caller validates.
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS, max_bytes: int = MAX_PROVIDER_RESPONSE_BYTES,
                 max_chunks: int = MAX_STREAM_CHUNKS, *, connection_factory=None, headers=None):
        self.timeout, self.max_bytes, self.max_chunks = timeout, max_bytes, max_chunks
        self.connection_factory, self.headers = connection_factory, dict(headers or {})

    def __call__(self, request: dict) -> dict:
        started, first_text, terminal = time.monotonic(), None, {}
        endpoint = request.get("endpoint")
        parts, host, port = _endpoint(endpoint)
        if host not in LOOPBACK_HOSTS and not request.get("cloud_allowed") and self.connection_factory is None:
            raise ProviderTransportError("Non-cloud provider transport refuses a non-loopback endpoint")
        stop_check = request.get("stop_check") or (lambda: False)
        on_chunk = request.get("on_chunk") or (lambda count: None)
        on_text = request.get("on_text") or (lambda text: None)
        path = OllamaTransport(timeout=self.timeout).path(endpoint)
        payload = _ollama_payload(request, stream=True)
        timeout = OFFLINE_TIMEOUT_SECONDS if network_policy.workstation_mode() and request.get('kind') != 'jarvis' else self.timeout
        body = json.dumps(payload).encode("utf-8")
        connection_class = HTTPSConnection if parts.scheme == "https" else HTTPConnection
        connection = (self.connection_factory(host, port, timeout) if self.connection_factory
                      else connection_class(host, port, timeout=timeout))
        pieces, total, chunks, done = [], 0, 0, False
        guard=_StreamGuard(connection,stop_check,timeout)
        response=None
        try:
            connection.request("POST", path, body=body,
                               headers={"Content-Type": "application/json", "Accept": "application/x-ndjson",
                                        "Connection": "close", **self.headers})
            guard.socket=connection.sock
            if guard.reason:raise ProviderTransportError(guard.reason)
            response = connection.getresponse()
            if 300 <= response.status < 400:
                raise ProviderTransportError("Provider redirects are not permitted")
            if response.status != 200:
                raise ProviderTransportError(_safe_error(response.status, response.read(MAX_ERROR_TEXT)))
            while chunks < self.max_chunks:
                if stop_check():
                    raise ProviderTransportError("provider stream cancelled before completion")
                line = response.readline(self.max_bytes + 1)
                if not line:
                    break
                if len(line) > self.max_bytes:
                    raise ProviderTransportError("Provider streaming chunk exceeded the size limit")
                total += len(line)
                if total > self.max_bytes:
                    raise ProviderTransportError("Provider streamed response exceeded the size limit")
                chunks += 1
                try:
                    entry = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise ProviderTransportError("Provider returned a malformed streaming chunk")
                if not isinstance(entry, dict):
                    raise ProviderTransportError("Provider returned an unexpected streaming chunk")
                if entry.get("error"):
                    raise ProviderTransportError("Ollama reported an error during streaming")
                if network_policy.workstation_mode() and (entry.get("remote_model") or entry.get("remote_host")):
                    raise ProviderTransportError("Ollama returned an upstream model response")
                if entry.get("done") is True:
                    done = True
                    terminal = entry
                message = entry.get("message")
                text = _assistant_text(message.get("content") if isinstance(message, dict) else entry.get("response"))
                if text:
                    if first_text is None:
                        first_text = time.monotonic()
                    pieces.append(text)
                    on_text(text)
                on_chunk(total)
                if done:break
        except (OSError, TimeoutError, HTTPException) as error:
            raise ProviderTransportError(guard.reason or f"Provider streaming failed: {type(error).__name__}")
        finally:
            guard.close()
            if response is not None:response.close()
            connection.close()
        if guard.reason:raise ProviderTransportError(guard.reason)
        if not done:
            raise ProviderTransportError("Provider stream ended before the completion marker")
        if request.get("json_output") and terminal.get("done_reason") == "length":
            raise ProviderTransportError("Structured response reached its token limit; emit one small file change per proposal")
        text = "".join(pieces)
        if not text.strip():
            raise ProviderTransportError("Provider stream did not contain assistant text")
        return {"text": text, "model": request.get("model"), "streamed": True,
                "metrics": model_observations.completed(started, first_text, model_observations.reported_usage(terminal))}


class OpenAIStreamTransport:
    """Streaming OpenAI-compatible adapter (SSE `data:` frames) with the same safety rules.

    Only a stream that ends with `[DONE]` produces text. Incomplete streams, malformed frames, provider
    error objects, oversized output and cancellation all raise, so partial output is never validated.
    """

    def __init__(self, secret_ref: str = "", *, secret_reader=None, timeout: float = DEFAULT_TIMEOUT_SECONDS,
                 max_bytes: int = MAX_PROVIDER_RESPONSE_BYTES, max_chunks: int = MAX_STREAM_CHUNKS, connection_factory=None):
        self.secret_ref, self.secret_reader, self.timeout = secret_ref, secret_reader, timeout
        self.max_bytes, self.max_chunks = max_bytes, max_chunks
        self.connection_factory = connection_factory

    def __call__(self, request: dict) -> dict:
        started, first_text, usage = time.monotonic(), None, {}
        endpoint = request.get("endpoint")
        parts, host, port = _endpoint(endpoint)
        if host not in LOOPBACK_HOSTS and not request.get("cloud_allowed"):
            raise ProviderTransportError("Non-cloud provider transport refuses a non-loopback endpoint")
        stop_check = request.get("stop_check") or (lambda: False)
        on_chunk = request.get("on_chunk") or (lambda count: None)
        on_text = request.get("on_text") or (lambda text: None)
        base = parts.path.rstrip("/")
        if base.endswith("/chat/completions"):
            path = base
        else:
            path = f"{base}/chat/completions"
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream", "Connection": "close"}
        secret = self._secret()
        if secret:
            headers["Authorization"] = f"Bearer {secret}"
        payload = {"model": request.get("model"), "messages": [{"role": "user", "content": request.get("prompt")}],
                   "stream": True}
        if request.get('kind') == 'jarvis':
            payload.update(max_tokens=384,temperature=0.2,stream_options={'include_usage':True})
        body = json.dumps(payload).encode("utf-8")
        connection_class = HTTPSConnection if parts.scheme == "https" else HTTPConnection
        connection = (self.connection_factory(host,port,self.timeout) if self.connection_factory
                      else connection_class(host, port, timeout=self.timeout))
        pieces, total, chunks, done = [], 0, 0, False
        guard=_StreamGuard(connection,stop_check,self.timeout)
        response=None
        try:
            connection.request("POST", path, body=body, headers=headers)
            guard.socket=connection.sock
            if guard.reason:raise ProviderTransportError(guard.reason)
            response = connection.getresponse()
            if 300 <= response.status < 400:
                raise ProviderTransportError("Provider redirects are not permitted")
            if response.status != 200:
                raise ProviderTransportError(_safe_error(response.status, response.read(MAX_ERROR_TEXT)))
            while chunks < self.max_chunks:
                if stop_check():
                    raise ProviderTransportError("provider stream cancelled before completion")
                line = response.readline(self.max_bytes + 1)
                if not line:
                    break
                total += len(line)
                if total > self.max_bytes:
                    raise ProviderTransportError("Provider streamed response exceeded the size limit")
                stripped = line.strip()
                if not stripped or not stripped.startswith(b"data:"):
                    continue
                chunks += 1
                data = stripped[len(b"data:"):].strip()
                if data == b"[DONE]":
                    done = True
                    break
                try:
                    entry = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise ProviderTransportError("Provider returned a malformed streaming frame")
                if not isinstance(entry, dict):
                    raise ProviderTransportError("Provider returned an unexpected streaming frame")
                if entry.get("error"):
                    raise ProviderTransportError("Provider reported an error during streaming")
                if isinstance(entry.get("usage"), dict):
                    usage.update(model_observations.reported_usage(entry["usage"], kind="openai"))
                if request.get('kind') == 'jarvis' and isinstance(entry.get('timings'),dict):
                    timings=entry['timings']
                    duration=model_observations.number(timings.get('predicted_ms'),86_400_000)
                    count=model_observations.number(timings.get('predicted_n'),10**9,integer=True)
                    if duration is not None and count is not None:
                        usage.update(model_observations.reported_usage({'eval_count':count,'eval_duration':int(duration*1_000_000)}))
                text = ""
                for choice in entry.get("choices") or []:
                    delta = choice.get("delta") if isinstance(choice, dict) else None
                    if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                        text += delta["content"]
                if text:
                    if first_text is None:
                        first_text = time.monotonic()
                    pieces.append(text)
                    on_text(text)
                on_chunk(total)
                if done:break
        except ProviderTransportError:
            if guard.reason:raise ProviderTransportError(guard.reason) from None
            raise
        except (OSError, TimeoutError, HTTPException) as error:
            raise ProviderTransportError(guard.reason or f"Provider streaming failed: {type(error).__name__}")
        finally:
            guard.close()
            if response is not None:response.close()
            connection.close()
        if guard.reason:raise ProviderTransportError(guard.reason)
        if not done:
            raise ProviderTransportError("Provider stream ended before the termination frame")
        text = "".join(pieces)
        if not text.strip():
            raise ProviderTransportError("Provider stream did not contain assistant text")
        return {"text": text, "model": request.get("model"), "streamed": True,
                "metrics": model_observations.completed(started, first_text, usage)}

    def _secret(self) -> str:
        if not self.secret_ref:
            return ""
        reader = self.secret_reader or os.environ.get
        try:
            value = reader(self.secret_ref) or ""
        except Exception:
            raise ProviderTransportError("Provider credential could not be resolved")
        if not value:
            raise ProviderTransportError("Provider credential is not available in the environment")
        return str(value)


ERROR_CLASSES = (
    ("tls", ("sslcertverificationerror", "certificate verify failed", "tls identity verification failed")),
    ("unauthorised", ("ssh authentication failed", "ssh host identity verification failed", "ssh forwarding not authorised")),
    ("unreachable", ("connection failed", "connectionrefused", "name or service", "remotedisconnected", "connectionreseterror", "brokenpipeerror")),
    ("timeout", ("timed out", "timeout")),
    ("redirect", ("redirect",)),
    ("oversized", ("size limit",)),
    ("malformed", ("malformed", "unexpected response", "unexpected streaming")),
    ("unauthorised", ("http 401", "http 403")),
    ("server-error", ("http 5",)),
    ("rejected", ("ollama reported an error", "provider reported an error", "refuses")),
)


def classify_provider_error(error) -> str:
    """Map a provider failure to a stable class so callers can decide whether a retry is safe."""
    text = str(error).lower()
    for name, needles in ERROR_CLASSES:
        if any(needle in text for needle in needles):
            return name
    return "provider-error"


def discover_models_retrying(endpoint: str, *, timeout: float = 5.0, cloud_allowed: bool = False,
                             attempts: int = 2) -> list[str]:
    """Read-only discovery may retry once on a connection failure; nothing is mutated by a listing."""
    last = None
    for _ in range(max(1, min(3, attempts))):
        try:
            return discover_models(endpoint, timeout=timeout, cloud_allowed=cloud_allowed)
        except ProviderTransportError as error:
            last = error
            if classify_provider_error(error) != "unreachable":
                raise
    raise last
