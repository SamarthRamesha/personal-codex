"""Small inference-only loopback service for an approved private HTTPS proxy.

No database, command execution, file browsing, downloads or administration API.
Run only after the owner approves the dedicated service and existing proxy mapping.
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import network_policy, providers, security, runtime

MAX_BODY = 100_000


def handler(auth, models, adapter=None, discover=None):
    gate = threading.BoundedSemaphore(1)
    adapter = adapter or providers.OllamaStreamTransport(timeout=120)
    discover = discover or (lambda: providers.discover_models(network_policy.OLLAMA_ENDPOINT, timeout=3))

    class Handler(BaseHTTPRequestHandler):
        # Close framing avoids an unbounded persistent connection or chunk decoder.
        protocol_version = "HTTP/1.0"

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, *args):
            pass  # No tokens, prompts, URLs or response text in service logs.

        def reply(self, data, status=200):
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def authorized(self):
            # Bearer only; no cookies, CORS, browser login or proxy identity headers.
            values = self.headers.get_all("Authorization", [])
            if (len(values) != 1 or not values[0].startswith("Bearer ")
                    or not auth.valid_token(values[0][7:])):
                self.reply({"error": "Inference credential required"}, 401)
                return False
            return True

        def do_GET(self):
            if not self.authorized(): return
            if self.path != "/api/tags": return self.reply({"error": "Not found"}, 404)
            try:
                installed = set(discover())
                self.reply({"service": "personal-codex-inference", "models": [
                    {"name": name} for name in models if name in installed]})
            except (ValueError, OSError): self.reply({"error": "Local inference unavailable"}, 503)

        def do_POST(self):
            if not self.authorized(): return
            if self.path != "/api/chat": return self.reply({"error": "Not found"}, 404)
            if (self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1
                    or self.headers.get_content_type() != "application/json"):
                return self.reply({"error": "Invalid request framing"}, 400)
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= MAX_BODY: raise ValueError()
                body = json.loads(self.rfile.read(length), object_pairs_hook=security.unique_json_object)
                if not isinstance(body, dict) or set(body) - {"model", "messages", "stream", "options"}: raise ValueError()
                if body.get("stream") is not True or body.get("model") not in models: raise ValueError()
                messages = body.get("messages")
                if (not isinstance(messages, list) or len(messages) != 1 or not isinstance(messages[0], dict)
                        or set(messages[0]) != {"role", "content"} or messages[0]["role"] != "user"
                        or not isinstance(messages[0]["content"], str) or not 0 < len(messages[0]["content"]) <= 40_000):
                    raise ValueError()
                options = body.get("options", {})
                if not isinstance(options, dict) or set(options) - {"num_ctx", "num_predict", "temperature"}: raise ValueError()
                # Fixed server limits take precedence; clients cannot request unbounded inference.
            except (ValueError, TypeError, KeyError, UnicodeDecodeError):
                return self.reply({"error": "Invalid or oversized inference request"}, 400)
            if not gate.acquire(blocking=False): return self.reply({"error": "JARVIS is busy"}, 429)
            try:
                if body["model"] not in discover():
                    return self.reply({"error": "The approved model is not installed"}, 409)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                stopped = threading.Event()

                def emit(value):
                    self.wfile.write(json.dumps(value).encode() + b"\n")
                    self.wfile.flush()

                result = adapter({"kind":"ollama", "endpoint": network_policy.OLLAMA_ENDPOINT, "model": body["model"],
                    "prompt": messages[0]["content"], "bounded_options": True,
                    "stop_check": stopped.is_set, "on_text": lambda text: emit({"message": {"content": text}, "done": False})})
                usage = result.get("metrics", {}).get("provider_reported", {})
                emit({"message": {"content": ""}, "done": True, "model": body["model"],
                      "eval_count": usage.get("output_tokens"), "eval_duration": usage.get("generation_ns")})
            except (ValueError, OSError):
                # An error marker never becomes a successfully completed response.
                try: emit({"error": "JARVIS inference failed; no automatic retry"})
                except (OSError, UnboundLocalError): pass
            finally:
                gate.release()

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-file", required=True)
    parser.add_argument("--models", nargs="+", required=True, help="Explicit approved, already-installed small model tags")
    parser.add_argument("--port", type=int, default=8792)
    args = parser.parse_args(argv)
    from .mac_worker import read_token
    credential = security.OwnerAuth(read_token(args.token_file))
    models = tuple(dict.fromkeys(network_policy.model_tag(value) for value in args.models))
    if len(models) > 8 or not 1024 <= args.port <= 65535: parser.error("Use at most eight models and an unprivileged port")
    server = runtime.ControlServer(("127.0.0.1", args.port), handler(credential, models), max_clients=4)
    server.daemon_threads = True
    print("Personal Codex inference service: loopback only; private HTTPS proxy still required", flush=True)
    try: server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt: pass
    finally: server.server_close()
    return 0


if __name__ == "__main__": raise SystemExit(main())
