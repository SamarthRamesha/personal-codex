#!/usr/bin/env python3
"""Exercise the production launcher with a scripted Ollama inventory on a disposable Mac runner."""

import argparse
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

import offline_workstation as launcher


def request(path, token=None, *, body=None, raw=False):
    connection = HTTPConnection("127.0.0.1", launcher.BACKEND_PORT, timeout=10)
    try:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request("GET" if body is None else "POST", path,
                           None if body is None else json.dumps(body), headers)
        response = connection.getresponse()
        return response.status, response.read().decode() if raw else json.load(response)
    finally:
        connection.close()


def exercise_chat(token, provider_id):
    code, chat = request("/api/conversations", token, body={"provider_id": provider_id})
    assert code == 201, code
    base = f"/api/conversations/{chat['id']}"
    code, turn = request(f"{base}/messages", token, body={"content": "Explain the Nyquist rate."})
    assert code == 202, code
    message_id = turn["assistant_message_id"]
    code, frames = request(f"{base}/messages/{message_id}/stream", token, raw=True)
    assert code == 200 and "event: token" in frames and "event: done" in frames
    assert '"status": "complete"' in frames
    return message_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", type=Path, help="verify a staged or extracted Daily app with its bundled runtime")
    args = parser.parse_args()
    runtime = (args.daily.resolve(strict=True) / "Contents/Resources/runtime") if args.daily else launcher.ROOT
    script = runtime / "scripts/offline_workstation.py"
    if not script.is_file() or not (runtime / "app/server.py").is_file():
        raise ValueError("The selected runtime does not include the launcher and backend")
    if sys.platform != "darwin":
        raise SystemExit("Launcher acceptance requires macOS")
    launcher.require_free_ports()
    with tempfile.TemporaryDirectory(prefix="personal-codex-launcher-") as temporary:
        root = Path(temporary)
        fake = root / "ollama"
        fake.write_text(f"#!{sys.executable}\n" + """
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
import json

class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        routes = {
            "/api/version": {"version": "fixture"},
            "/api/tags": {"models": [{"name": "qwen2.5-coder:14b"}]},
        }
        value = routes.get(self.path)
        self.send_response(200 if value is not None else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/show" and payload.get("model") == "qwen2.5-coder:14b":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"capabilities":["completion"]}')
            return
        if self.path != "/api/chat":
            self.send_error(404)
            return
        conversation = json.dumps(payload["messages"])
        if not payload["stream"] or payload["model"] != "qwen2.5-coder:14b" or "Nyquist rate" not in conversation:
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for entry in [
            {"message": {"content": "Sample at "}, "done": False},
            {"message": {"content": "twice the signal bandwidth."}, "done": False},
            {"done": True},
        ]:
            self.wfile.write((json.dumps(entry) + chr(10)).encode())
            self.wfile.flush()

class LoopbackFixture(ThreadingHTTPServer):
    def server_bind(self):
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

server = LoopbackFixture(("127.0.0.1", 11434), Fixture)
print("Scripted Ollama fixture bound to IPv4 loopback", flush=True)
server.serve_forever()
""")
        fake.chmod(0o700)
        profile = root / "profile"
        with (root / "launcher.log").open("w+b") as log:
            process = subprocess.Popen(
                [sys.executable, "-I", "-B", str(script),
                 "--backend-only", "--auto-ollama", "--data-dir", str(profile)],
                env={**os.environ, "PATH": f"{root}{os.pathsep}{os.environ['PATH']}"},
                cwd=root, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 55
                while True:
                    if process.poll() is not None:
                        raise RuntimeError(f"Launcher exited during startup with status {process.returncode}")
                    try:
                        launcher.get_json(launcher.BACKEND_PORT, "/api/health")
                        break
                    except (OSError, ValueError) as error:
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Fixture backend did not become ready") from error
                        time.sleep(0.2)
                assert request("/api/providers")[0] == 401
                token = (profile / "owner.token").read_text().strip()
                status, providers = request("/api/providers", token)
                assert status == 200 and [row["model"] for row in providers] == ["qwen2.5-coder:14b"]
                answer_id = exercise_chat(token, providers[0]["id"])
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=28)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                log.seek(0)
                output = log.read().decode(errors="replace")
                print(output, end="")
                if sys.exc_info()[0] is not None:
                    for path in sorted(profile.glob("session-*/*.log")):
                        output += f"\n{path.name}: {path.read_text(errors='replace')[-1200:]}"
                    print("::error title=Launcher fixture startup::" + output[-3500:].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))
        assert process.returncode == 130
        with sqlite3.connect(profile / "personal_codex.db") as database:
            saved = database.execute("SELECT status, content FROM messages WHERE id=?", (answer_id,)).fetchone()
            assert saved == ("complete", "Sample at twice the signal bandwidth."), saved
        for port in (launcher.BACKEND_PORT, launcher.OLLAMA_PORT):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=2):
                    raise AssertionError(f"Owned listener on port {port} did not stop")
            except ConnectionRefusedError:
                pass
    if args.daily:
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(args.daily)], check=True)
        assert not list(runtime.rglob("__pycache__")), "Packaged runtime wrote bytecode into its signed bundle"
    print(f"Runtime under test: {'bundled Daily' if args.daily else 'source'}")
    print("Offline launcher started the private backend, streamed and persisted a scripted answer, and stopped both listeners.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"::error title=Offline launcher fixture::{type(error).__name__}: {error}")
        raise
