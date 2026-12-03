#!/usr/bin/env python3
"""Personal Codex local control plane. Standard-library only by design for v0."""
from __future__ import annotations

import hashlib, json, os, re, resource, shlex, signal, sqlite3, stat, subprocess, sys, tempfile, threading, time, uuid
from dataclasses import asdict, dataclass
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

try:
    import context, conversations, environment, gateway, providers, tools, security, maintenance, inference, runtime, network_policy, native_projects, local_runner, project_agent, attachments, project_review, full_task, task_backend, documents, dependencies, previews, jarvis  # script execution puts app/ on sys.path
    from providers import ProviderTransportError
    from providers import openai_transport, OllamaTransport, transport_for  # noqa: F401 (re-exported for tests)
except ImportError:  # imported as app.server
    from app import context, conversations, environment, gateway, providers, tools, security, maintenance, inference, runtime, network_policy, native_projects, local_runner, project_agent, attachments, project_review, full_task, task_backend, documents, dependencies, previews, jarvis
    from app.providers import ProviderTransportError
    from app.providers import openai_transport, OllamaTransport, transport_for  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("PERSONAL_CODEX_DATA", str(ROOT / "data"))).expanduser().resolve()
DB_PATH = DATA / "personal_codex.db"
WEB = ROOT / "web"
SECRET_NAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "credentials.json"}
ALLOWED_COMMANDS = {"git", "python", "python3", "pytest", "npm", "node", "cargo", "rustc", "go", "make"}
MAX_TIMEOUT_SECONDS = 300
MAX_OUTPUT_BYTES = 200_000
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_MEMORY_BYTES = 768 * 1024 * 1024
def env_int(name: str, default: int, low: int, high: int) -> int:
    """Conservative, clamped configuration; a malformed value falls back instead of failing startup."""
    try:
        value = int(os.getenv(name, str(default)) or default)
    except ValueError:
        value = default
    return max(low, min(high, value))

MAX_ROUNDS = env_int("PERSONAL_CODEX_MAX_ROUNDS", 3, 1, 10)
MAX_TASK_SECONDS = env_int("PERSONAL_CODEX_MAX_TASK_SECONDS", 1800, 60, 86400)
MAX_PROMPT_BYTES = env_int("PERSONAL_CODEX_MAX_PROMPT_BYTES", 800_000, 10_000, 10_000_000)
MAX_RESPONSE_BYTES = env_int("PERSONAL_CODEX_MAX_RESPONSE_BYTES", 300_000, 10_000, 5_000_000)
MAX_TEST_OUTPUT_BYTES = env_int("PERSONAL_CODEX_MAX_TEST_OUTPUT_BYTES", 300_000, 10_000, 5_000_000)
MAX_CONTEXT_BYTES = env_int("PERSONAL_CODEX_MAX_CONTEXT_BYTES", 60_000, 2_000, 400_000)
MAX_INVOCATIONS = env_int("PERSONAL_CODEX_MAX_INVOCATIONS", 12, 1, 100)
USAGE_FIELDS = ("prompt_bytes", "response_bytes", "test_output_bytes", "context_bytes", "invocations")
ROUND_ACTIVE = {"awaiting-approval", "executing"}
PROVIDER_KINDS = {"ollama", "openai-compatible", gateway.GATEWAY_KIND, inference.KIND}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
ENV_REF_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS preview_jobs (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, proposal TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL, output TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS dependency_jobs (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, proposal TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL, output TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL UNIQUE, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS native_project_roots (path TEXT PRIMARY KEY, device INTEGER NOT NULL, inode INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, prompt TEXT NOT NULL, status TEXT NOT NULL, plan TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS approvals (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER);
CREATE TABLE IF NOT EXISTS providers (id TEXT PRIMARY KEY, kind TEXT NOT NULL, endpoint TEXT, model TEXT, secret_ref TEXT, cloud_allowed INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS workspaces (task_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, path TEXT NOT NULL UNIQUE, branch TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS executions (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, argv TEXT NOT NULL, exit_code INTEGER, output TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS invocations (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, provider_id TEXT NOT NULL, prompt_sha256 TEXT NOT NULL, response TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, workspace_branch TEXT NOT NULL, workspace_path TEXT NOT NULL, summary TEXT NOT NULL, operations TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL, results TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rounds (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, round_number INTEGER NOT NULL, provider_id TEXT NOT NULL, model TEXT NOT NULL, prompt_sha256 TEXT NOT NULL, proposal_id TEXT, proposal_digest TEXT, approval_id TEXT, status TEXT NOT NULL, summary TEXT, operations TEXT, results TEXT, test_result TEXT, error TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, round_id TEXT NOT NULL, round_number INTEGER NOT NULL, op_index INTEGER NOT NULL, tool TEXT NOT NULL, digest TEXT, status TEXT NOT NULL, started_at INTEGER, finished_at INTEGER, summary TEXT, error TEXT, applied INTEGER NOT NULL DEFAULT 0, file_hashes TEXT);
CREATE TABLE IF NOT EXISTS usage (task_id TEXT PRIMARY KEY, prompt_bytes INTEGER NOT NULL DEFAULT 0, response_bytes INTEGER NOT NULL DEFAULT 0, test_output_bytes INTEGER NOT NULL DEFAULT 0, context_bytes INTEGER NOT NULL DEFAULT 0, invocations INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS cancellations (task_id TEXT PRIMARY KEY, round_id TEXT, requested_at INTEGER NOT NULL, reason TEXT);
CREATE TABLE IF NOT EXISTS contexts (id TEXT PRIMARY KEY, task_id TEXT NOT NULL, round_id TEXT, round_number INTEGER NOT NULL, digest TEXT NOT NULL, bytes INTEGER NOT NULL, files TEXT NOT NULL, prompt TEXT, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS memory (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, content TEXT NOT NULL, source TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS memory_proposals (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT, round_id TEXT, kind TEXT NOT NULL, content TEXT NOT NULL, evidence TEXT, digest TEXT NOT NULL, status TEXT NOT NULL, reason TEXT, created_at INTEGER NOT NULL, decided_at INTEGER);
CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, project_id TEXT, provider_id TEXT, model TEXT NOT NULL DEFAULT '', pinned INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, deleted_at INTEGER);
CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL, provider_id TEXT, model TEXT, error TEXT, latency_ms INTEGER, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS message_chunks (seq INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT NOT NULL, conversation_id TEXT NOT NULL, text TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chunks_message ON message_chunks(message_id, seq);
CREATE INDEX IF NOT EXISTS idx_conversations_updated ON conversations(updated_at);
CREATE TABLE IF NOT EXISTS conversation_tasks (conversation_id TEXT NOT NULL, task_id TEXT NOT NULL, created_at INTEGER NOT NULL, PRIMARY KEY (conversation_id, task_id));
"""
SCHEMA += inference.SCHEMA + project_agent.SCHEMA + attachments.SCHEMA + full_task.SCHEMA
MIGRATIONS = {
    "approvals": {"expires_at": "INTEGER"},
    "providers": {"last_latency_ms": "INTEGER", "last_checked_at": "INTEGER"},
    "messages": {"inference_location": "TEXT", "inference_metrics": "TEXT", "fallback_from": "TEXT"},
    "memory": {"source_task_id": "TEXT", "source_round_id": "TEXT", "evidence": "TEXT", "digest": "TEXT"},
}

def now() -> int: return int(time.time())
def uid() -> str: return str(uuid.uuid4())
# One owner approval covers one action, and only while it is fresh: an approval left unused for
# longer than this no longer authorizes a command, a provider invocation or a file write.
APPROVAL_SECONDS = 600

class Store:
    def __init__(self):
        DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
        if DB_PATH.is_symlink():raise ValueError("Database must not be a symlink")
        new_database=not DB_PATH.exists()
        if not new_database:
            info=DB_PATH.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ValueError('Database must be a regular file without hardlink aliases')
            if maintenance.enforce_enabled() and (info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600):raise ValueError('Private database ownership/mode needs review')
        # One connection is shared by every HTTP thread and by streamed chat workers, so access is
        # serialized here: sqlite3 cannot start a transaction while another thread's commit is open.
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10.0)
        if new_database:DB_PATH.chmod(0o600)
        try:maintenance.limit_database(self.conn)
        except Exception:self.conn.close();raise
        self.conn.row_factory = sqlite3.Row
        # A streamed chat turn writes from a worker thread while HTTP threads read; wait instead of failing.
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.executescript(SCHEMA); self.conn.commit()
        documents.initialize(self.conn)
        self.migrate()
        self.recover_interrupted()
    def migrate(self):
        """Additive, idempotent column migrations for databases created by earlier milestones."""
        for table, columns in MIGRATIONS.items():
            existing = {row[1] for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, kind in columns.items():
                if name not in existing:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        # Approvals written before lifetimes existed get the same bounded lifetime, counted from when
        # the request was created (conservative: never longer than a fresh approval).
        self.conn.execute("UPDATE approvals SET expires_at=created_at+? WHERE expires_at IS NULL AND status='approved'",
                          (APPROVAL_SECONDS,))
        self.conn.commit()
    def recover_interrupted(self):
        """No round and no streamed answer may stay 'running' forever after a restart.

        An interrupted answer is closed as 'stopped' with its reason recorded: that is the existing
        terminal status for a generation that did not finish, so lists, prompt building and SSE all
        treat it as finished instead of waiting for a worker thread that no longer exists.
        """
        stamp = now()
        self.conn.execute("UPDATE preview_jobs SET status='interrupted',output=?,updated_at=? WHERE status IN ('starting','running')",
                          ("Backend restarted; preview is not automatically resumed. Review a new start.", stamp))
        self.conn.execute("UPDATE dependency_jobs SET status='interrupted',output=?,updated_at=? WHERE status='running'",
                          ("Backend restarted; installation is not replayed. Inspect staging and request a new review.", stamp))
        self.conn.execute("UPDATE autonomous_runs SET status='interrupted', summary=?, updated_at=? WHERE status='running'",
                          ("Service restarted. Review the workspace before explicitly resuming.", stamp))
        self.conn.execute("UPDATE tasks SET status='interrupted', updated_at=? WHERE status='running' "
                          "AND id IN (SELECT task_id FROM full_tasks)", (stamp,))
        recovered_messages = self.conn.execute(
            "UPDATE messages SET status='stopped', error=?, updated_at=? WHERE status IN ('queued','streaming')",
            ("service restarted before this answer finished; the partial text is display-only and will not be resumed",
             stamp)).rowcount
        interrupted_ops = self.conn.execute("UPDATE operations SET status='interrupted', finished_at=?, error=? WHERE status='running'",
                                            (stamp, "service restarted while this operation was running; it was not replayed")).rowcount
        stuck = [dict(x) for x in self.conn.execute("SELECT * FROM rounds WHERE status='executing'").fetchall()]
        for row in stuck:
            self.conn.execute("UPDATE rounds SET status='interrupted', error=?, updated_at=? WHERE id=?",
                              ("service restarted before this round finished; request a new round", stamp, row["id"]))
            if row["proposal_id"]:
                self.conn.execute("UPDATE proposals SET status='interrupted' WHERE id=? AND status='executing'", (row["proposal_id"],))
            event = f"Round {row['round_number']} was interrupted by a restart; it cannot be resumed and needs a new proposal."
            if interrupted_ops:
                event += f" {interrupted_ops} operation(s) were marked interrupted and will not be replayed."
            self.conn.execute("INSERT INTO events VALUES (?,?,?,?,?,?)",
                              (uid(), row["task_id"], "orchestrator", "warning", event, stamp))
            task = self.conn.execute("SELECT status FROM tasks WHERE id=?", (row["task_id"],)).fetchone()
            if task and task["status"] == "iterating":
                self.conn.execute("UPDATE tasks SET status='needs-another-round', updated_at=? WHERE id=?", (stamp, row["task_id"]))
        # The proposal-execution route claims a proposal without a round, so a restart during that
        # path left it "executing" forever: it could never be reviewed or executed again.
        self.conn.execute("UPDATE proposals SET status='interrupted' WHERE status='executing'")
        if recovered_messages:
            print(f"[personal-codex] recovered {recovered_messages} interrupted conversation answer(s)", file=sys.stderr)
        inference.recover(self.conn)
        self.conn.commit()
    def rows(self, sql, args=()):
        with self.lock:
            return [dict(x) for x in self.conn.execute(sql, args).fetchall()]
    def one(self, sql, args=()):
        with self.lock:
            row = self.conn.execute(sql, args).fetchone(); return dict(row) if row else None
    def write(self, sql, args=()):
        with self.lock:
            self.conn.execute(sql, args); self.conn.commit()
    def close(self):
        """Close the shared connection under the lock every reader and writer already takes.

        Worker and streamed-response threads can still be inside rows()/write(); closing the
        connection underneath one frees SQLite's handle mid-query and can crash the process.
        Taking this lock makes close wait for that query to finish instead.
        """
        with self.lock:
            self.conn.close()
    def decide_approval(self, approval_id: str, status: str) -> bool:
        with self.lock:
            if status == "approved":
                # The lifetime starts when the owner approves, not when the request was created.
                result=self.conn.execute("UPDATE approvals SET status=?,expires_at=? WHERE id=? AND status='pending'",
                                         (status,now()+APPROVAL_SECONDS,approval_id))
            else:
                result=self.conn.execute("UPDATE approvals SET status=? WHERE id=? AND status='pending'",(status,approval_id))
            self.conn.commit()
            return result.rowcount == 1
    def consume_approval(self, approval_id: str) -> bool:
        """Spend one approved approval atomically; a competing caller loses the race.

        The approval UI authorizes exactly one action. Reading ``status='approved'`` and acting
        afterwards lets one approval invoke a provider or run a command as often as the caller
        likes, so the spend itself has to be the compare-and-set that makes replay impossible.
        """
        with self.lock:
            stamp=now()
            result=self.conn.execute("UPDATE approvals SET status='consumed' WHERE id=? AND status='approved' "
                                     "AND (expires_at IS NULL OR expires_at>?)",(approval_id,stamp))
            if result.rowcount == 1:
                self.conn.commit()
                return True
            # A lapsed approval must not keep looking approved in the panel or be spendable later.
            self.conn.execute("UPDATE approvals SET status='expired' WHERE id=? AND status='approved' AND expires_at<=?",
                              (approval_id,stamp))
            self.conn.commit()
            return False
    def claim_execution(self, proposal_id: str, round_id: str | None = None, approval_id: str | None = None) -> str:
        """Take a pending proposal (and a round, when given) in one locked transaction.

        The connection is shared with streamed chat workers, so the claim and the round update are
        made under the same lock every other write uses; a lost claim rolls back only this attempt
        instead of discarding another thread's in-flight insert. A reviewed round can spend its
        approval as part of the same claim.
        """
        with self.lock:
            claim = self.conn.execute("UPDATE proposals SET status='executing' WHERE id=? AND status='pending'", (proposal_id,))
            if claim.rowcount != 1:
                self.conn.rollback()
                return "proposal"
            if round_id is None:
                self.conn.commit()
                return "ok"
            round_claim = self.conn.execute("UPDATE rounds SET status='executing', updated_at=? WHERE id=? AND status='awaiting-approval'",
                                            (now(), round_id))
            if round_claim.rowcount != 1:
                self.conn.rollback()
                return "round"
            if approval_id is not None:
                spend = self.conn.execute("UPDATE approvals SET status='consumed' WHERE id=? AND status='approved' "
                                          "AND (expires_at IS NULL OR expires_at>?)", (approval_id, now()))
                if spend.rowcount != 1:
                    self.conn.rollback()
                    return "approval"
            self.conn.commit()
            return "ok"

class LazyStore:
    """Delay all database startup/recovery until the process holds its instance lock."""
    def __init__(self):self.instance=None;self.lock=threading.RLock()
    def __getattr__(self,name):
        with self.lock:
            if self.instance is None:self.instance=Store()
            return getattr(self.instance,name)

STORE = LazyStore()
STOPPING = threading.Event()
JARVIS_AUTO = None
AUTH = security.OwnerAuth.from_env()
WORKER_AUTH = security.OwnerAuth.from_env("PERSONAL_CODEX_WORKER_TOKEN_FILE")
WORKER_AUTH_LOCK = threading.RLock()
conversations.WORKER_TRANSPORT = lambda request: inference.Broker(STORE).transport(request)

def reload_worker_credential():
    global WORKER_AUTH
    candidate=security.OwnerAuth.from_env('PERSONAL_CODEX_WORKER_TOKEN_FILE')
    if not candidate.enabled or not AUTH.enabled or candidate.digest==AUTH.digest:
        raise ValueError('Distinct configured worker and owner credentials required')
    with WORKER_AUTH_LOCK:
        if candidate.digest==WORKER_AUTH.digest:return {'rotated':False,'interrupted_jobs':0}
        count=inference.Broker(STORE).revoke_worker()
        WORKER_AUTH=candidate
        return {'rotated':True,'interrupted_jobs':count}


def safe_project_path(value: str) -> Path:
    if not isinstance(value,str) or not value.strip():raise ValueError("Project path is required")
    p = Path(value).expanduser().resolve()
    roots=os.getenv("PERSONAL_CODEX_PROJECT_ROOTS", "")
    if roots:
        permitted=[Path(root).expanduser().resolve() for root in roots.split(os.pathsep) if root]
        if not any(p == root or root in p.parents for root in permitted):
            if not network_policy.workstation_mode() or not native_projects.authorized(STORE, p):
                raise ValueError("Project is outside configured repository roots")
    if not p.exists() or not p.is_dir(): raise ValueError("Project path must be an existing directory")
    return p

def conversation_project_context(project_id, request):
    project = STORE.one("SELECT path FROM projects WHERE id=?", (project_id,))
    if not project:
        return ""
    try:
        root = safe_project_path(project["path"])
        references = documents.prompt_block(STORE, project_id, request, budget=1600)
        selection = context.select(root, request, max_bytes=max(1,4500-len(references.encode("utf-8"))), max_files=6)
    except (OSError, ValueError):
        return "The selected project could not be read under the current workspace authorization."
    # Approved project memory answers questions the files cannot (conventions, decisions, past
    # issues). memory_lines ranks it against the request, skips credential-like legacy rows, labels
    # each entry stale/manual/verified and keeps its own byte budget, so the file context above
    # keeps the budget it had.
    memory = memory_lines(project_id, request, [snippet["path"] for snippet in selection["files"]], limit=6, max_bytes=1200)
    return context.prompt_block(selection, memory=memory) + references


# The bounds a project chat's prompt actually applies. They are reported, not configurable here.
CONVERSATION_CONTEXT_LIMITS = {"memory_entries": 6, "memory_bytes": 1200,
                               "attachment_entries": 4, "attachment_bytes": 2200,
                               "document_reference_bytes": 1600}

def conversation_context_report(conversation_id: str):
    """What a project chat can draw on, and which bound applies to it.

    Descriptive and read-only: it counts stored sources, reuses the same ranked memory selection the
    prompt uses, and reports the prompt's own size bound. It reads no project file, calls no model
    and returns no source text beyond attachment names the panel already shows. A count describes
    what was available, never what a model used.
    """
    conversation = conversations.conversation_detail(STORE, conversation_id)
    if not conversation:
        return None
    history = conversations.message_history(STORE, conversation_id)
    complete = [m for m in history if m["role"] in ("user", "assistant")
                and m["status"] == "complete" and str(m["content"] or "").strip()]
    prompt = conversations.build_prompt(history)
    report = {"conversation_id": conversation_id, "executed": False,
              "history": {"stored": len(history), "prompt_input": len(complete),
                          "excluded": len(history) - len(complete), "prompt_chars": len(prompt),
                          "limits": {"messages": conversations.MAX_PROMPT_MESSAGES,
                                     "chars": conversations.MAX_PROMPT_CHARS}},
              "project": None, "memory": None, "attachments": None, "documents": None,
              "notes": []}
    personal = STORE.rows("SELECT name FROM conversation_attachments WHERE conversation_id=? "
                          "ORDER BY created_at DESC, rowid DESC LIMIT 4", (conversation_id,))
    personal_note = ("Offline chat can select excerpts from: " + ", ".join(row["name"] for row in personal)) if personal else None
    project_id = conversation.get("project_id")
    if not project_id:
        report["notes"] = ["This conversation has no project: no project memory, documents or "
                           "attachments are used."]
        if personal_note:
            report["notes"].append(personal_note)
        return report
    project = STORE.one("SELECT id,name FROM projects WHERE id=?", (project_id,))
    report["project"] = {"id": project_id, "name": project["name"] if project else None}
    request = next((str(m["content"] or "") for m in reversed(complete) if m["role"] == "user"), "")
    lines = memory_lines(project_id, request, (), limit=CONVERSATION_CONTEXT_LIMITS["memory_entries"],
                         max_bytes=CONVERSATION_CONTEXT_LIMITS["memory_bytes"])
    stored_memory = STORE.one("SELECT COUNT(*) AS n FROM memory WHERE project_id=?", (project_id,))["n"]
    report["memory"] = {"stored": int(stored_memory or 0), "included": len(lines),
                        "included_bytes": sum(len(line.encode("utf-8")) for line in lines),
                        "limits": {"entries": CONVERSATION_CONTEXT_LIMITS["memory_entries"],
                                   "bytes": CONVERSATION_CONTEXT_LIMITS["memory_bytes"]},
                        "note": "Ranked against the newest user message; a stored row that fails the "
                                "content policy is never included."}
    attachment_rows = STORE.rows("SELECT name,mechanism FROM project_attachments WHERE project_id=? "
                                 "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                                 (project_id, CONVERSATION_CONTEXT_LIMITS["attachment_entries"]))
    stored_attachments = STORE.one("SELECT COUNT(*) AS n FROM project_attachments WHERE project_id=?", (project_id,))["n"]
    report["attachments"] = {"stored": int(stored_attachments or 0), "included": len(attachment_rows),
                             "names": [row["name"] for row in attachment_rows],
                             "limits": {"entries": CONVERSATION_CONTEXT_LIMITS["attachment_entries"],
                                        "bytes": CONVERSATION_CONTEXT_LIMITS["attachment_bytes"]}}
    indexed = STORE.one("SELECT COUNT(*) AS n FROM project_documents WHERE project_id=?", (project_id,))["n"]
    report["documents"] = {"indexed_sources": int(indexed or 0),
                           "search_available": documents.available(STORE.conn),
                           "limits": {"reference_bytes": CONVERSATION_CONTEXT_LIMITS["document_reference_bytes"]}}
    report["notes"] = ["Only complete turns are prompt input; a stopped or failed partial answer is "
                       "display-only.",
                       "Counts describe stored and selected sources, not what a given model used.",
                       "No project file context is read for this report."]
    if personal_note:
        report["notes"].append(personal_note)
    return report

conversations.PROJECT_CONTEXT = conversation_project_context


def safe_workspace_path(workspace: dict) -> Path:
    root=Path(workspace['path']).resolve()
    if os.getenv('PERSONAL_CODEX_PROJECT_ROOTS'):
        base=(DATA/'workspaces').resolve()
        if base not in root.parents:raise ValueError('Stored workspace is outside the dedicated workspace root')
        project=STORE.one('SELECT path FROM projects WHERE id=?',(workspace.get('project_id'),))
        if not project:raise ValueError('Workspace project is unavailable')
        safe_project_path(project['path'])
    return root


def validate_provider_config(kind: str, endpoint: str, model: str, secret_ref: str, cloud_allowed: bool) -> dict:
    """Validate metadata only; this function never reads an environment secret or contacts a provider."""
    network_policy.require_provider({'kind':kind,'endpoint':endpoint,'model':model,'secret_ref':secret_ref,'cloud_allowed':cloud_allowed})
    if kind not in PROVIDER_KINDS: raise ValueError("Unsupported provider kind")
    if not model: raise ValueError("model is required")
    if kind == inference.KIND:
        if endpoint or secret_ref or cloud_allowed: raise ValueError("Mac worker providers accept no endpoint, secret reference or cloud flag")
        inference.model_names([model])
        return {"kind":kind,"endpoint":"","model":model,"secret_ref":"","cloud_allowed":0}
    if kind == gateway.GATEWAY_KIND:
        # The in-process gateway chooses its loopback port per process, so a provider record stores no
        # endpoint and no secret: the gateway resolves its own provider keys.
        if endpoint: raise ValueError("A respan-gateway provider resolves its loopback endpoint at call time; leave endpoint empty")
        if secret_ref: raise ValueError("A respan-gateway provider stores no secret reference; the gateway resolves its provider keys")
        if cloud_allowed: raise ValueError("A respan-gateway provider is loopback only and needs no cloud consent")
        return {"kind": kind, "endpoint": "", "model": model, "secret_ref": "", "cloud_allowed": 0}
    parsed = urlparse(endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Provider endpoint must be an absolute http(s) URL without embedded credentials")
    if not cloud_allowed and parsed.hostname.lower() not in LOOPBACK_HOSTS:
        raise ValueError("Non-cloud providers must use a loopback endpoint; cloud use requires explicit consent")
    if secret_ref and not ENV_REF_RE.fullmatch(secret_ref):
        raise ValueError("secret_ref must be an environment-variable name, never a secret value")
    return {"kind": kind, "endpoint": endpoint, "model": model, "secret_ref": secret_ref, "cloud_allowed": int(cloud_allowed)}

def provider_capabilities(provider: dict) -> dict:
    """Describe the adapter boundary without invoking a provider or reading a secret."""
    return {"id": provider["id"], "kind": provider["kind"], "endpoint": provider["endpoint"], "model": provider["model"], "cloud_allowed": bool(provider["cloud_allowed"]), "supports_streaming": True, "supports_tool_calls": False, "validated_json_proposals": True, "model_capabilities_verified": False, "external_routing_requires_opt_in": provider["kind"] == gateway.GATEWAY_KIND, "local_gateway": provider["kind"] == gateway.GATEWAY_KIND, "invocation_requires_approval": True}

def validate_provider_prompt(prompt) -> str:
    """Reject empty or oversized provider requests before any approval or transport use."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 20_000: raise ValueError("Provider prompt must contain 1–20000 characters")
    return prompt

def provider_invocation_detail(task_id: str, provider: dict, prompt: str) -> str:
    """Bind an approval to exact non-secret provider metadata and request bytes."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return approval_detail("provider-invoke", task_id, provider_id=provider["id"], endpoint=provider["endpoint"], model=provider["model"], prompt_sha256=digest, cloud_allowed=bool(provider["cloud_allowed"]))

def provider_approval_kind(provider: dict) -> str:
    """A cloud transmission needs its own network consent; a loopback call needs invocation approval only."""
    network_policy.require_provider(provider)
    return "network" if provider["cloud_allowed"] or provider.get("kind") == gateway.GATEWAY_KIND else "provider-invoke"

def unavailable_provider_transport(request: dict) -> dict:
    """Optional fail-closed transport for tests and hardened deployments."""
    raise ValueError("No approved provider transport is configured; real network invocation is not implemented")

# None means: use the built-in Ollama/OpenAI-compatible adapters in app/providers.py.
# Set to a callable to inject a deterministic transport (tests, offline deployments).
PROVIDER_TRANSPORT = None

def active_provider_transport(provider: dict):
    """Resolve the transport per invocation so credentials are read only at call time."""
    network_policy.require_provider(provider)
    if provider.get("kind") == gateway.GATEWAY_KIND and os.getenv("PERSONAL_CODEX_ENABLE_GATEWAY") != "1":
        raise ProviderTransportError("Optional gateway is disabled; enabling it requires explicit external-routing consent")
    if provider.get("kind") == inference.KIND:
        return lambda request: inference.Broker(STORE).transport(request)
    if PROVIDER_TRANSPORT is not None: return PROVIDER_TRANSPORT
    if provider.get("kind") == gateway.GATEWAY_KIND: return gateway.transport()
    return providers.transport_for(provider, provider.get("secret_ref") or "")

STREAM_PROVIDER = os.getenv("PERSONAL_CODEX_STREAM_PROVIDER", "1") == "1"

def round_transport(provider: dict, stop_check=None, on_chunk=None):
    """Pick the adapter for one approved round call. Streaming is opt-in and never changes the prompt."""
    network_policy.require_provider(provider)
    if provider.get("kind") == gateway.GATEWAY_KIND and os.getenv("PERSONAL_CODEX_ENABLE_GATEWAY") != "1":
        raise ProviderTransportError("Optional gateway is disabled; enabling it requires explicit external-routing consent")
    if provider.get("kind") == inference.KIND:
        return lambda request: inference.Broker(STORE).transport({**request,"stop_check":stop_check or (lambda:False)})
    if PROVIDER_TRANSPORT is not None: return PROVIDER_TRANSPORT
    if STREAM_PROVIDER:
        if provider.get("kind") == "ollama":
            streamer = providers.OllamaStreamTransport()
        elif provider.get("kind") == "openai-compatible":
            streamer = providers.OpenAIStreamTransport(provider.get("secret_ref") or "")
        elif provider.get("kind") == gateway.GATEWAY_KIND:
            streamer = gateway.stream_transport()
        else:
            streamer = None
        if streamer is not None:
            def transport(request):
                return streamer({**request, "stop_check": stop_check or (lambda: False),
                                 "on_chunk": on_chunk or (lambda count: None), "json_output": True})
            return transport
    adapter = providers.transport_for(provider, provider.get("secret_ref") or "")
    return lambda request: adapter({**request, "json_output": True})

def record_latency(provider_id: str, started: float) -> int:
    elapsed = int((time.time() - started) * 1000)
    STORE.write("UPDATE providers SET last_latency_ms=?, last_checked_at=? WHERE id=?", (elapsed, now(), provider_id))
    return elapsed

def provider_health(provider: dict) -> dict:
    """Describe a provider from stored state only: no network call and no credential read."""
    last = STORE.one("SELECT * FROM invocations WHERE provider_id=? ORDER BY created_at DESC LIMIT 1", (provider["id"],))
    issues = []
    if not provider.get("model"): issues.append("no model configured")
    if not provider.get("endpoint") and provider.get("kind") not in {gateway.GATEWAY_KIND,inference.KIND}: issues.append("no endpoint configured")
    if provider.get('kind')==inference.KIND:
        catalog=inference.Broker(STORE).catalog()
        if not WORKER_AUTH.enabled:issues.append('worker credential is not configured')
        if not catalog['online']:issues.append('Mac inference worker is offline')
        elif provider.get('model') not in catalog['models']:issues.append('model not reported installed by Mac worker')
    if not provider.get("enabled"): issues.append("provider is disabled")
    if provider.get('kind') == jarvis.KIND and not jarvis.connected(provider): issues.append('Reconnect JARVIS in Settings; credential is held only in memory')
    return {"id": provider["id"], "kind": provider["kind"], "model": provider.get("model"), "endpoint": provider.get("endpoint"),
            "cloud_allowed": bool(provider.get("cloud_allowed")), "last_latency_ms": provider.get("last_latency_ms"),
            "last_checked_at": provider.get("last_checked_at"), "last_invocation_at": last["created_at"] if last else None,
            "status": "ready" if not issues else "needs-attention", "issues": issues,
            "inference_location":jarvis.location(provider),
            "discovery": "run scripts/live_provider_check.py --discover-models for an explicit, local-only model list"}

def review_autonomous_changes(task_id):
    task = STORE.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    run = project_agent.report(STORE, task_id)
    workspace = STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'", (task_id,))
    if not task or not workspace or run["status"] != "complete":
        raise ValueError("A completed, validated coding task is required")
    project = STORE.one("SELECT path FROM projects WHERE id=?", (task["project_id"],))
    source = safe_project_path(project["path"])
    root = safe_workspace_path(workspace)
    enrolled = native_projects.authorized(STORE, source)
    if enrolled:
        head = project_review.git_read(source, None, ["ls-tree", "-r", "-z", "HEAD"])
        enrolled = head.returncode == 0 and not head.stdout
    return source, *project_review.review(run, source, root, enrolled)


def configured_providers():
    rows = STORE.rows("SELECT * FROM providers ORDER BY created_at DESC")
    if network_policy.workstation_mode():
        selection = network_policy.offline_models()
        rows = sorted((row for row in rows if network_policy.provider_allowed(row)),
                      key=lambda row: selection.index(row["model"]) if row["model"] in selection and row['kind']=='ollama' else len(selection))
    return [{key: value for key, value in row.items() if key != "secret_ref"} for row in rows]


def seed_offline_providers():
    for model in network_policy.offline_models():
        STORE.write(
            "INSERT OR IGNORE INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at)"
            " VALUES (?,?,?,?,?,0,1,?)",
            ("offline-ollama-" + model, "ollama", network_policy.OLLAMA_ENDPOINT, model, "", now()),
        )


def saved_jarvis_connection():
    fd=os.open(DATA/'jarvis-connection.json',os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(fd,'rb') as source:
        info=os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077 or info.st_size>2048:
            raise ValueError('Invalid private connection file')
        raw=source.read(2049)
        if len(raw)>2048:raise ValueError('Invalid private connection file')
        data=json.loads(raw,object_pairs_hook=security.unique_json_object)
    if (not isinstance(data,dict) or set(data)-{'endpoint','token','confirm','auto_fallback','auto_connect','ssh_identity'}
            or data.get('confirm') is not True or not isinstance(data.get('auto_fallback',True),bool)
            or not isinstance(data.get('auto_connect',True),bool)):
        raise ValueError('Invalid saved connection consent')
    jarvis.endpoint(data.get('endpoint'))
    if 'ssh_identity' in data:jarvis.validated_ssh_identity(data['ssh_identity'])
    if not isinstance(data.get('token'),str):raise ValueError('Invalid private inference credential')
    return data


def register_jarvis_models(data,models):
    address=jarvis.endpoint(data['endpoint'])
    jarvis.remember(address,data['token'],models,data.get('auto_fallback',True),data.get('ssh_identity'))
    for model in models:
        pid='jarvis-'+hashlib.sha256((address+'|'+model).encode()).hexdigest()[:24]
        STORE.write('INSERT OR IGNORE INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at) VALUES (?,?,?,?,?,0,1,?)',
                    (pid,jarvis.KIND,address,model,'',now()))


def provider_row(provider_id):
    return STORE.one("SELECT id,kind,endpoint,model,cloud_allowed,enabled,secret_ref FROM providers WHERE id=?",(provider_id,))

def build_agent_prompt(task: dict, workspace: dict, extra: str = "") -> str:
    """Deterministic agent instruction so an approval binds one exact prompt."""
    listing=[entry["path"] for entry in tools.list_files(safe_workspace_path(workspace), ".", 1, 60)["entries"] if entry["path"] != ".git"]
    prompt=tools.agent_instruction(listing)+f"\nTask: {str(task['prompt'])[:2000]}"
    if extra: prompt+=f"\nExtra instructions: {extra[:2000]}"
    prompt += documents.prompt_block(STORE, task["project_id"], task["prompt"], budget=min(2200,max(0,20_000-len(prompt))))
    return prompt

def task_rounds(task_id: str) -> list:
    return STORE.rows("SELECT * FROM rounds WHERE task_id=? ORDER BY round_number ASC", (task_id,))

def decoded_rounds(task_id: str) -> list:
    """Rounds with their JSON columns decoded for reporting and completion evidence."""
    result = []
    for row in task_rounds(task_id):
        entry = dict(row)
        for key in ("operations", "results", "test_result"):
            entry[key] = json.loads(entry[key]) if entry.get(key) else ([] if key != "test_result" else None)
        result.append(entry)
    return result

def round_history_text(rounds: list) -> str:
    """Deterministic, bounded evidence so a round approval binds the exact history."""
    if not rounds: return "No rounds executed yet."
    lines = []
    for entry in rounds:
        line = f"Round {entry['round_number']}: {entry['status']}"
        if entry["summary"]: line += f" — {entry['summary'][:300]}"
        test = entry["test_result"] if isinstance(entry.get("test_result"), dict) else None
        if test:
            line += f"; test={test.get('test_command')} exit={test.get('test_exit_code')}"
            if test.get("failed_tests"): line += f"; failures={'; '.join(test['failed_tests'][:5])}"
            if test.get("test_output"): line += f"; output={test['test_output'][-600:]}"
        if entry.get("error"): line += f"; error={entry['error'][:300]}"
        lines.append(line)
    return "\n".join(lines)

def build_round_prompt(task: dict, workspace: dict, extra: str = "", rounds: list = (), context_text: str = "") -> str:
    """Deterministic iterative instruction; history and selected context are part of the approved prompt bytes."""
    listing = [entry["path"] for entry in tools.list_files(safe_workspace_path(workspace), ".", 1, 60)["entries"] if entry["path"] != ".git"]
    prompt = tools.agent_instruction(listing)
    if context_text:
        prompt += "\n\n" + context_text
    prompt += ("\n\nRound protocol: reply with JSON only: "
               '{"summary":"one or two sentences","status":"continue|complete|blocked|failed","operations":[...]}'
               "\nUse 'continue' with 1-8 operations for the next change, 'complete' only when the task is finished and the recorded checks pass, "
               "'blocked' when a human decision or external dependency is required, and 'failed' when it cannot continue safely. "
               "A terminal status must not carry operations. Never repeat a change that already failed; react to the evidence below.")
    prompt += f"\nTask: {str(task['prompt'])[:2000]}"
    prompt += f"\nExecution history:\n{round_history_text(rounds)}"
    if extra: prompt += f"\nExtra instructions: {extra[:2000]}"
    prompt += documents.prompt_block(STORE, task["project_id"], task["prompt"], budget=min(2200,max(0,20_000-len(prompt))))
    return prompt

def round_invocation_detail(task_id: str, provider: dict, prompt: str, round_number: int) -> str:
    """A round approval binds the exact prompt bytes and the round they were produced for."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return approval_detail("provider-invoke", task_id, provider_id=provider["id"], endpoint=provider["endpoint"], model=provider["model"], prompt_sha256=digest, round=round_number, cloud_allowed=bool(provider["cloud_allowed"]))

def round_proposal_detail(task_id: str, round_number: int, workspace: dict, digest: str, prompt_sha256: str) -> str:
    return approval_detail("agent-round-proposal", task_id, round=round_number, workspace=workspace["branch"], workspace_path=workspace["path"], proposal=digest, prompt_sha256=prompt_sha256)

def round_limits(task_id: str) -> dict:
    rounds = task_rounds(task_id)
    used = len([r for r in rounds if r["status"] != "cancelled"])
    started = min([r["created_at"] for r in rounds], default=now())
    return {"max_rounds": MAX_ROUNDS, "rounds_used": used, "next_round": (max([r["round_number"] for r in rounds], default=0) + 1),
            "remaining": max(0, MAX_ROUNDS - used), "max_task_seconds": MAX_TASK_SECONDS, "elapsed_seconds": now() - started}

def round_budget_error(task_id: str) -> str | None:
    limits = round_limits(task_id)
    if limits["rounds_used"] >= MAX_ROUNDS: return f"round limit reached ({MAX_ROUNDS}); cancel or start a new task"
    if limits["elapsed_seconds"] > MAX_TASK_SECONDS: return f"task time limit reached ({MAX_TASK_SECONDS}s)"
    return None

# --- cumulative budgets, operation ledger, cancellation and context -------------------------------

def usage_row(task_id: str) -> dict:
    STORE.write("INSERT OR IGNORE INTO usage VALUES (?,0,0,0,0,0,?)", (task_id, now()))
    return STORE.one("SELECT * FROM usage WHERE task_id=?", (task_id,))

def add_usage(task_id: str, **deltas) -> dict:
    """Persist cumulative usage. Missing or unknown counters are ignored, never guessed."""
    current = usage_row(task_id)
    values = {name: (current[name] or 0) + max(0, int(deltas.get(name, 0))) for name in USAGE_FIELDS}
    STORE.write("UPDATE usage SET prompt_bytes=?,response_bytes=?,test_output_bytes=?,context_bytes=?,invocations=?,updated_at=? WHERE task_id=?",
                (values["prompt_bytes"], values["response_bytes"], values["test_output_bytes"], values["context_bytes"],
                 values["invocations"], now(), task_id))
    return values

def budget_state(task_id: str) -> dict:
    used = usage_row(task_id)
    limits = {"prompt_bytes": MAX_PROMPT_BYTES, "response_bytes": MAX_RESPONSE_BYTES, "test_output_bytes": MAX_TEST_OUTPUT_BYTES,
              "context_bytes": MAX_CONTEXT_BYTES, "invocations": MAX_INVOCATIONS}
    remaining = {name: max(0, limits[name] - (used[name] or 0)) for name in USAGE_FIELDS}
    exhausted = next((name for name in USAGE_FIELDS if remaining[name] <= 0), None)
    return {"limits": limits, "used": {name: used[name] or 0 for name in USAGE_FIELDS}, "remaining": remaining, "exhausted": exhausted}

def budget_error(task_id: str, prompt_bytes: int = 0) -> str | None:
    reason = round_budget_error(task_id)
    if reason: return reason
    state = budget_state(task_id)
    used, limits = state["used"], state["limits"]
    if used["prompt_bytes"] + max(0, prompt_bytes) > limits["prompt_bytes"]: return f"prompt budget exhausted ({limits['prompt_bytes']} bytes)"
    if used["invocations"] >= limits["invocations"]: return f"provider invocation budget exhausted ({limits['invocations']})"
    if used["response_bytes"] >= limits["response_bytes"]: return f"provider response budget exhausted ({limits['response_bytes']} bytes)"
    if used["test_output_bytes"] >= limits["test_output_bytes"]: return f"test output budget exhausted ({limits['test_output_bytes']} bytes)"
    if used["context_bytes"] >= limits["context_bytes"]: return f"context budget exhausted ({limits['context_bytes']} bytes)"
    return None

def reset_budget(task_id: str) -> dict:
    """Explicit, recorded budget reset; never automatic and never silent."""
    STORE.write("UPDATE usage SET prompt_bytes=0,response_bytes=0,test_output_bytes=0,context_bytes=0,invocations=0,updated_at=? WHERE task_id=?", (now(), task_id))
    task = STORE.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if task and task["status"] == "budget-exhausted":
        STORE.write("UPDATE tasks SET status='needs-another-round', updated_at=? WHERE id=?", (now(), task_id))
    task_event(task_id, "security", "warning", "Cumulative budget was reset explicitly by the user; a new round still requires fresh approvals.")
    return budget_state(task_id)

MEMORY_KINDS = {"convention", "decision", "issue", "solved", "relationship", "test-command", "summary"}

def validate_memory_content(kind: str, content: str) -> str:
    """Apply one admission policy to manual edits, internal proposals and promotion."""
    if kind not in MEMORY_KINDS:
        raise ValueError(f"memory kind must be one of: {', '.join(sorted(MEMORY_KINDS))}")
    if not isinstance(content, str) or not content.strip() or len(content.strip()) > 2000:
        raise ValueError("memory content must contain 1-2000 characters")
    if re.search(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S+", content):
        raise ValueError("memory must not contain credential-like values")
    return content.strip()


def memory_digest(kind: str, content: str, evidence: dict) -> str:
    return hashlib.sha256(json.dumps({"kind": kind, "content": content, "evidence": evidence},
                                     sort_keys=True).encode("utf-8")).hexdigest()


def require_memory_capacity(project_id: str) -> None:
    # Call inside the same locked transaction as the eventual insertion.
    if STORE.one("SELECT COUNT(*) AS count FROM memory WHERE project_id=?", (project_id,))["count"] >= 200:
        raise ValueError("project memory limit reached (200 entries)")


def record_manual_memory(project_id: str, kind: str, content: str, source: str) -> str:
    content = validate_memory_content(kind, content)
    mid, stamp = uid(), now()
    with STORE.lock, STORE.conn:
        STORE.conn.execute("BEGIN IMMEDIATE")
        require_memory_capacity(project_id)
        STORE.conn.execute("INSERT INTO memory (id,project_id,kind,content,source,created_at,updated_at) "
                           "VALUES (?,?,?,?,?,?,?)", (mid, project_id, kind, content, source[:200], stamp, stamp))
    return mid


def memory_rows(project_id: str, limit: int = 50) -> list:
    """Memory with computed provenance and staleness; stored text is never treated as authority."""
    rows = STORE.rows("SELECT * FROM memory WHERE project_id=? ORDER BY updated_at DESC LIMIT ?", (project_id, limit))
    for row in rows:
        has_proof = any(row.get(key) is not None for key in ("source_task_id", "source_round_id", "evidence", "digest"))
        valid = False
        if has_proof:
            task = STORE.one("SELECT status,project_id FROM tasks WHERE id=?", (row.get("source_task_id"),))
            try:
                proof = json.loads(row.get("evidence") or "null")
                valid = bool(task and task["project_id"] == project_id
                             and task["status"] in {"completed", "ready-to-complete"}
                             and row.get("source_round_id") and isinstance(proof, dict)
                             and proof.get("task_id") == row.get("source_task_id")
                             and type(proof.get("exit_code")) is int and proof["exit_code"] == 0
                             and row.get("digest") == memory_digest(row["kind"], row["content"], proof))
            except (ValueError, TypeError):
                valid = False
        row["stale"] = has_proof and not valid
        row["verification"] = "passing-round" if valid else "stale" if has_proof else "manual"
    return rows

def normalized_memory(content: str) -> str:
    return " ".join(str(content).lower().split())

def memory_duplicate(project_id: str, content: str, include_proposals: bool = True):
    """Refuse a record that duplicates approved memory (or an undecided proposal, when proposing)."""
    target = normalized_memory(content)
    for row in STORE.rows("SELECT * FROM memory WHERE project_id=?", (project_id,)):
        if normalized_memory(row["content"]) == target:
            return {"where": "memory", "id": row["id"]}
    if not include_proposals:
        return None
    for row in STORE.rows("SELECT * FROM memory_proposals WHERE project_id=? AND status='pending'", (project_id,)):
        if normalized_memory(row["content"]) == target:
            return {"where": "proposal", "id": row["id"]}
    return None

def memory_proposal_rows(project_id: str, limit: int = 50) -> list:
    return STORE.rows("SELECT * FROM memory_proposals WHERE project_id=? ORDER BY created_at DESC LIMIT ?", (project_id, limit))

def propose_memory(task: dict, kind: str, content: str, evidence: str = "") -> dict:
    """Queue a model-proposed memory entry. Nothing is trusted until a user approves it."""
    content = validate_memory_content(kind, content)
    rounds = decoded_rounds(task["id"])
    passing = [row for row in rounds if row["status"] == "passed"]
    if not passing:
        raise ValueError("memory can only be proposed after a round passed its checks")
    latest = passing[-1]
    tests = latest.get("test_result") or {}
    proof = {"task_id": task["id"], "round": latest["round_number"], "tests": tests.get("test_command"),
            "exit_code": tests.get("test_exit_code"), "changed_files": tests.get("changed_files") or [],
            "note": str(evidence or "")[:600]}
    digest = memory_digest(kind, content, proof)
    duplicate = memory_duplicate(task["project_id"], content)
    if duplicate:
        raise ValueError(f"an equivalent memory entry already exists ({duplicate['where']} {duplicate['id'][:8]})")
    pid = uid()
    STORE.write("INSERT INTO memory_proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, task["project_id"], task["id"], latest["id"], kind, content, json.dumps(proof), digest,
                 "pending", None, now(), None))
    task_event(task["id"], "reviewer", "warning", f"Memory proposal {pid[:8]} ({kind}) is pending explicit user approval.")
    return {"id": pid, "status": "pending", "kind": kind, "content": content, "evidence": proof, "digest": digest}

def auto_summary_proposal(task: dict) -> dict | None:
    """Queue an evidence-derived completion summary for review. Never stores it; approval is human."""
    rounds = decoded_rounds(task["id"])
    passing = [row for row in rounds if row["status"] == "passed"]
    if not passing:
        return None
    latest = passing[-1]; tests = latest.get("test_result") or {}
    files = ", ".join(tests.get("changed_files") or []) or "no files"
    content = (f"Task '{str(task['prompt'])[:120]}' completed with {files} and `{tests.get('test_command')}` "
               f"exiting {tests.get('test_exit_code')}.")
    try:
        return propose_memory(task, "summary", content[:2000], "auto-derived from the verified completion report")
    except ValueError:
        return None

def decide_memory(proposal_id: str, approve: bool, reason: str = "") -> dict:
    # The decision, capacity/duplicate checks and insert commit together. A failed
    # decision write must not leave approved memory or permit a second promotion.
    with STORE.lock, STORE.conn:
        STORE.conn.execute("BEGIN IMMEDIATE")
        row = STORE.one("SELECT * FROM memory_proposals WHERE id=?", (proposal_id,))
        if not row: raise LookupError("memory proposal not found")
        if row["status"] != "pending": raise ValueError(f"memory proposal is already {row['status']}")
        stamp = now()
        if not approve:
            STORE.conn.execute("UPDATE memory_proposals SET status='rejected', reason=?, decided_at=? WHERE id=?",
                               (str(reason or "rejected by user")[:300], stamp, proposal_id))
            return {"id": proposal_id, "status": "rejected"}
        validate_memory_content(row["kind"], row["content"])
        require_memory_capacity(row["project_id"])
        if memory_duplicate(row["project_id"], row["content"], include_proposals=False):
            raise ValueError("an equivalent memory entry appeared after this proposal was queued")
        evidence = json.loads(row["evidence"]) if row["evidence"] else {}
        if row["digest"] != memory_digest(row["kind"], row["content"], evidence):
            raise ValueError("memory proposal changed after review")
        mid = uid()
        STORE.conn.execute("INSERT INTO memory VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (mid, row["project_id"], row["kind"], row["content"], "round-promotion", stamp, stamp,
                            row["task_id"], row["round_id"], row["evidence"], row["digest"]))
        STORE.conn.execute("UPDATE memory_proposals SET status='approved', decided_at=? WHERE id=?", (stamp, proposal_id))
    return {"id": mid, "proposal_id": proposal_id, "status": "approved", "source_task_id": row["task_id"],
            "source_round_id": row["round_id"], "evidence": evidence}

def memory_lines(project_id: str, task: str = "", paths=(), limit: int = 6, max_bytes: int = 3000) -> list[str]:
    """Bounded, relevance-ranked memory. Stale records are labelled instead of trusted."""
    tokens = context.task_tokens(task or "", " ".join(list(paths)[:6]))
    scored = []
    for row in memory_rows(project_id, 200):
        try:
            validate_memory_content(row["kind"], row["content"])
        except ValueError:
            # Old records can predate the unified write policy. Never copy their
            # credential-like content into an inference prompt or alter them here.
            continue
        haystack = f"{row['kind']} {row['content']}".lower()
        score = sum(2 for token in tokens if token in haystack)
        if row.get("source_task_id") and row["source_task_id"] in tuple(paths):
            score += 1
        scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], item[1]["updated_at"]))
    lines, total = [], 0
    for score, row in scored:
        if len(lines) >= limit: break
        if score == 0 and len(scored) > limit: continue
        label = {"stale": "possibly stale, verify against the files",
                 "manual": "user-provided, verify against the files",
                 "passing-round": "verified against a passing round"}[row["verification"]]
        line = f"[{row['kind']}; {label}] {row['content'][:300]}"
        size = len(line.encode("utf-8"))
        if total + size > max_bytes: break
        total += size
        lines.append(line)
    return lines

def round_ledger(round_id: str) -> list:
    return STORE.rows("SELECT * FROM operations WHERE round_id=? ORDER BY op_index ASC", (round_id,))

def link_context(task_id: str, round_number: int, round_id: str) -> None:
    """Attach the selection made at request time to the round it produced."""
    STORE.write("UPDATE contexts SET round_id=? WHERE task_id=? AND round_number=? AND round_id IS NULL", (round_id, task_id, round_number))

def round_context(round_id: str):
    row = STORE.one("SELECT * FROM contexts WHERE round_id=? ORDER BY created_at DESC LIMIT 1", (round_id,))
    if not row: return None
    row["files"] = json.loads(row["files"])
    return row

def cancellation_row(task_id: str):
    return STORE.one("SELECT * FROM cancellations WHERE task_id=?", (task_id,))

def cancel_task(task_id: str, reason: str = "cancellation requested") -> dict:
    """Persist a cancellation. An executing round stops between operations; a pending one is closed now."""
    if _DEPENDENCIES is not None: _DEPENDENCIES.cancel(task_id)
    if _PREVIEWS is not None: _PREVIEWS.stop(task_id)
    active = STORE.one("SELECT * FROM rounds WHERE task_id=? AND status IN ('awaiting-approval','executing') ORDER BY round_number DESC LIMIT 1", (task_id,))
    STORE.write("INSERT OR REPLACE INTO cancellations VALUES (?,?,?,?)", (task_id, active["id"] if active else None, now(), reason[:200]))
    if active and active["status"] == "awaiting-approval":
        STORE.write("UPDATE rounds SET status='cancelled', error=?, updated_at=? WHERE id=?", (reason[:400], now(), active["id"]))
        STORE.write("UPDATE proposals SET status='cancelled' WHERE id=? AND status IN ('pending','executing')", (active["proposal_id"],))
    if active and active["approval_id"]:
        STORE.write("UPDATE approvals SET status='revoked' WHERE id=? AND status='approved'", (active["approval_id"],))
    STORE.write("UPDATE tasks SET status='cancelled', updated_at=? WHERE id=?", (now(), task_id))
    task_event(task_id, "orchestrator", "warning",
               f"Cancellation recorded for round {active['round_number']}; completed operations are preserved and no new operation will start." if active else "Cancellation recorded; no active round was running.")
    return {"task_id": task_id, "round": active["round_number"] if active else None,
            "round_status": active["status"] if active else None, "task_status": "cancelled"}

def op_summary(result: dict) -> str:
    keep = {key: result[key] for key in ("path", "bytes", "truncated", "sha256_before", "sha256_after", "exit_code") if key in result}
    if "entries" in result: keep["entries"] = len(result["entries"])
    return json.dumps(keep)[:1000]

def record_operation(task_id: str, round_row: dict, index: int, operation: dict, status: str,
                     result=None, op_id: str | None = None) -> str:
    """Insert or update one operation-ledger row; called before and after each tool runs."""
    stamp = now()
    if op_id is None:
        op_id = uid()
        STORE.write("INSERT INTO operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (op_id, task_id, round_row["id"], round_row["round_number"], index, operation["tool"],
                     round_row["proposal_digest"], status, stamp if status == "running" else None,
                     None if status == "running" else stamp, None, None, 0, None))
        return op_id
    applied = 1 if operation["tool"] in {"apply_patch", "create_file"} and status == "ok" else 0
    hashes = {key: result[key] for key in ("sha256_before", "sha256_after") if result and key in result}
    STORE.write("UPDATE operations SET status=?, finished_at=?, summary=?, error=?, applied=?, file_hashes=? WHERE id=?",
                (status, stamp, op_summary(result or {}), (result or {}).get("error"), applied,
                 json.dumps(hashes) if hashes else None, op_id))
    return op_id

def insert_round(task_id, number, provider, prompt_sha256, status, summary=None, proposal_id=None, proposal_digest=None,
                 approval_id=None, operations=None, results=None, test_result=None, error=None):
    rid = uid()
    stamp = now()
    STORE.write("INSERT INTO rounds VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rid, task_id, number, provider["id"], provider["model"], prompt_sha256, proposal_id, proposal_digest,
                 approval_id, status, summary, json.dumps(operations) if operations is not None else None,
                 json.dumps(results) if results is not None else None,
                 json.dumps(test_result) if test_result is not None else None, error, stamp, stamp))
    return rid

def task_report(task_id: str) -> dict:
    """Objective end-of-task summary built from recorded rounds, never from model prose."""
    task = STORE.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    rounds = decoded_rounds(task_id)
    changed, tests = [], []
    for entry in rounds:
        test = entry["test_result"] or {}
        changed.extend(test.get("changed_files") or [])
        if test.get("tests_ran"):
            tests.append({"round": entry["round_number"], "command": test.get("test_command"),
                          "exit_code": test.get("test_exit_code"), "failed": test.get("failed_tests") or []})
    workspace = STORE.one("SELECT * FROM workspaces WHERE task_id=?", (task_id,))
    diff_summary = ""
    if workspace and os.getenv("PERSONAL_CODEX_EXECUTION_MODE","development")!='disabled':
        diff_summary = redacted(git_output(workspace["path"], ["diff", "--stat", "HEAD"]).stdout)[:2000]
    latest = rounds[-1] if rounds else None
    return {"task_id": task_id, "status": task["status"] if task else "unknown", "rounds": len(rounds),
            "summary": latest["summary"] if latest else None, "changed_files": sorted({path for path in changed if path}),
            "tests": tests, "diff_summary": diff_summary, "limits": round_limits(task_id)}

def invoke_provider(provider: dict, prompt: str, transport) -> dict:
    """Adapter seam for approved callers; transport is injected so tests perform no I/O."""
    validate_provider_prompt(prompt)
    request = {"provider_id":provider["id"],"kind": provider["kind"], "endpoint": provider["endpoint"], "model": provider["model"], "prompt": prompt, "cloud_allowed": bool(provider.get("cloud_allowed"))}
    started = time.monotonic()
    response = transport(request)
    if not isinstance(response, dict) or not isinstance(response.get("text"), str): raise ValueError("Provider transport returned an invalid response")
    return {"text": response["text"][:MAX_OUTPUT_BYTES], "model": provider["model"], "provider_id": provider["id"],
            "metrics": providers.model_observations.invocation_metrics(response.get("metrics"), started)}

def visible_files(root: Path, cap=160):
    return context.walk(root)[:max(1,min(600,cap))]


def repository_summary(root: Path) -> dict:
    if os.getenv("PERSONAL_CODEX_PROJECT_ROOTS"):root=safe_project_path(str(root))
    files = visible_files(root)
    manifests = [x for x in files if Path(x).name in {"package.json","pyproject.toml","Cargo.toml","go.mod","requirements.txt","README.md"}]
    git = (root / ".git").exists()
    return {"path": str(root), "git": git, "file_count_sample": len(files), "files": files[:80], "manifests": manifests}

def plan_for(prompt: str, summary: dict) -> list[dict]:
    focus = summary["manifests"] or summary["files"][:5]
    return [
      {"agent":"planner", "action":"Inspect architecture and relevant files", "detail": ", ".join(focus[:6]) or "Repository is empty; establish a minimal foundation."},
      {"agent":"developer", "action":"Implement scoped change", "detail": prompt.strip()[:500]},
      {"agent":"testing", "action":"Run project-appropriate checks", "detail":"Commands require explicit execution approval before they run."},
      {"agent":"reviewer", "action":"Review diff and security boundaries", "detail":"Check secret redaction, unintended files, and regression risk."},
    ]

def task_event(task_id, agent, level, message):
    STORE.write("INSERT INTO events VALUES (?,?,?,?,?,?)", (uid(), task_id, agent, level, message, now()))

def parse_command(command: str) -> list[str]:
    """Parse an approved development command; shell syntax is deliberately forbidden."""
    argv = shlex.split(command)
    if not argv or argv[0] not in ALLOWED_COMMANDS: raise ValueError("Command is not in the controlled development allowlist")
    if any(x in {"|", ";", "&&", "||", ">", ">>"} or x.startswith("$") for x in argv):
        raise ValueError("Shell operators and substitutions are not permitted")
    return argv

def redacted(text: str) -> str:
    """Scrub unambiguous credential spans from output that is stored or shown.

    Only credential-prefixed shapes are matched. A blanket long-token rule would mangle the
    identifiers and fixtures the operator and the model still have to read, and header values
    such as ``Authorization: Bearer ...`` were previously left intact in stored test output.
    """
    text = re.sub(r'(?i)\b(authorization|proxy-authorization)\s*[:=]\s*\S+(?:\s+\S+)?', r'\1: [REDACTED]', text)
    text = re.sub(r'(?i)\bbearer\s+[A-Za-z0-9._~+/-]{12,}=*', 'Bearer [REDACTED]', text)
    text = re.sub(r'\b(?:sk|ghp|gho|ghu|github_pat|xox[baprs])[-_][A-Za-z0-9_-]{8,}', '[REDACTED]', text)
    text = re.sub(r'(?i)(api[_-]?key|token|password|secret)\s*[=:]\s*[^\s]+', r'\1=[REDACTED]', text)
    return text[:MAX_OUTPUT_BYTES]

def workspace_path(task_id: str) -> Path:
    return (DATA / "workspaces" / task_id).resolve()

class ExecutionDisabledError(ValueError):pass


def require_execution():
    if os.getenv("PERSONAL_CODEX_EXECUTION_MODE", "development") == "disabled":
        raise ExecutionDisabledError("Repository process execution is disabled until approved OS containment is available")


def create_task_workspace(task_id: str, project_path: str) -> dict:
    """Create an isolated branch. Caller must first satisfy a matching approval."""
    require_execution()
    root = Path(project_path).resolve(); target = workspace_path(task_id)
    if not (root / ".git").exists(): raise ValueError("A Git repository is required for isolated execution")
    if target.exists(): raise ValueError("Task workspace already exists")
    branch = f"personal-codex/task-{task_id[:8]}"
    if network_policy.workstation_mode() and os.getenv("PERSONAL_CODEX_NATIVE_GRANT"):
        local_runner.create_worktree(root, target, branch)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(["git", "-C", str(root), "worktree", "add", "-b", branch, str(target)], text=True, capture_output=True, timeout=45, check=False)
        if result.returncode != 0: raise ValueError(redacted(result.stderr or result.stdout or "worktree creation failed"))
    return {"path":str(target), "branch":branch}

def workspace_clean(path: str) -> bool:
    require_execution()
    result = subprocess.run(["git", "-C", path, "status", "--porcelain"], text=True, capture_output=True, timeout=20, check=False)
    if result.returncode != 0: raise ValueError(redacted(result.stderr or "Unable to inspect workspace status"))
    return not result.stdout.strip()

def release_task_workspace(project_path: str, path: str) -> None:
    """Remove only a clean worktree. Its branch remains as the recovery checkpoint."""
    root, target = Path(project_path).resolve(), Path(path).resolve()
    if DATA.resolve() not in target.parents: raise ValueError("Workspace is outside the controlled storage root")
    if not workspace_clean(str(target)): raise ValueError("Workspace has uncommitted changes; preserve or commit them before release")
    result = subprocess.run(["git", "-C", str(root), "worktree", "remove", str(target)], text=True, capture_output=True, timeout=45, check=False)
    if result.returncode != 0: raise ValueError(redacted(result.stderr or result.stdout or "worktree release failed"))

def git_output(root: str, args: list[str]) -> subprocess.CompletedProcess:
    require_execution()
    return subprocess.run(["git", "-C", root, *args], text=True, capture_output=True, timeout=45, check=False)

def current_branch(root: str) -> str:
    result=git_output(root,["symbolic-ref","--quiet","--short","HEAD"])
    if result.returncode != 0: raise ValueError("Detached HEAD is not a merge target")
    return result.stdout.strip()

def ref_oid(root: str, ref: str) -> str:
    result = git_output(root, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    if result.returncode != 0: raise ValueError(f"Git reference is unavailable: {ref}")
    return result.stdout.strip()

def approval_detail(action: str, task_id: str, **refs) -> str:
    """Canonical, immutable description of the exact Git state a user reviewed."""
    return json.dumps({"action": action, "refs": refs, "task_id": task_id}, sort_keys=True, separators=(",", ":"))

def approval_belongs_to_task(detail: str, task_id: str) -> bool:
    if detail in {f"workspace:{task_id}", f"release:{task_id}"} or detail.startswith(f"execute:{task_id}:"):
        return True
    try:
        value = json.loads(detail)
    except ValueError:
        return False
    return isinstance(value, dict) and value.get("task_id") == task_id

def approval_permits(project_id: str, kind: str, detail: str) -> dict | None:
    """The oldest approved approval for exactly this action that is still fresh.

    Setup routes (workspace, release, apply) are guarded by their own state rather than spending an
    approval, but a stale approval must not authorize work requested long after it was approved.
    """
    return STORE.one("SELECT * FROM approvals WHERE project_id=? AND kind=? AND detail=? AND status='approved' "
                     "AND (expires_at IS NULL OR expires_at>?) ORDER BY created_at, rowid LIMIT 1",
                     (project_id,kind,detail,now()))


def spend_approval(project_id: str, kind: str, detail: str) -> bool:
    """Spend the oldest fresh matching approval for one action; it is never presented again."""
    row=approval_permits(project_id,kind,detail)
    return bool(row) and STORE.consume_approval(row["id"])

def merge_preview(root: str, branch: str) -> dict:
    if not workspace_clean(root): raise ValueError("Project has uncommitted changes; merge is refused")
    target = current_branch(root)
    target_oid, branch_oid = ref_oid(root, target), ref_oid(root, branch)
    result=git_output(root,["merge-tree","--write-tree",target,branch])
    preview = {"target": target, "target_oid": target_oid, "branch": branch, "branch_oid": branch_oid}
    if result.returncode == 0: return {**preview, "can_merge":True,"detail":"Merge tree is conflict-free."}
    return {**preview, "can_merge":False,"detail":redacted(result.stdout or result.stderr or "Merge conflict detected.")}

def merge_recovery_branch(root: str, branch: str, target: str, branch_oid: str, target_oid: str) -> None:
    if current_branch(root) != target or ref_oid(root, target) != target_oid or ref_oid(root, branch) != branch_oid:
        raise ValueError("Reviewed Git state changed after approval; request a new preview and approval")
    preview = merge_preview(root, branch)
    if not preview["can_merge"]: raise ValueError("Merge conflicts detected; resolve them manually in a dedicated workspace")
    result=git_output(root,["merge","--no-ff","--no-edit",branch])
    if result.returncode != 0: raise ValueError(redacted(result.stderr or result.stdout or "Merge failed"))

def delete_merged_branch(root: str, branch: str, branch_oid: str) -> None:
    if ref_oid(root, branch) != branch_oid: raise ValueError("Recovery branch changed after approval; request a new deletion approval")
    target=current_branch(root)
    contained=git_output(root,["merge-base","--is-ancestor",branch,target])
    if contained.returncode != 0: raise ValueError("Recovery branch is not merged into the current target")
    result=git_output(root,["branch","-d",branch])
    if result.returncode != 0: raise ValueError(redacted(result.stderr or result.stdout or "Branch deletion failed"))

def child_limits(timeout: int, *, address_space=True):
    """Apply limits that the host OS accepts; unsupported limits remain documented."""
    def cap(limit, wanted):
        try:
            _, hard = resource.getrlimit(limit)
            ceiling = min(wanted, hard)
            resource.setrlimit(limit, (ceiling, ceiling))
        except (OSError, ValueError):
            pass
    cap(resource.RLIMIT_CPU, min(timeout + 5, MAX_TIMEOUT_SECONDS + 5))
    cap(resource.RLIMIT_FSIZE, MAX_FILE_BYTES)
    cap(resource.RLIMIT_NOFILE, 64)
    if address_space and hasattr(resource, "RLIMIT_AS"): cap(resource.RLIMIT_AS, MAX_MEMORY_BYTES)

CANCEL_EXIT_CODE = 130
CANCEL_GRACE_SECONDS = 1.5


def terminate_process_group(process, grace: float = CANCEL_GRACE_SECONDS) -> None:
    """Stop the owned group, including descendants whose leader exits before they do.

    Waiting for the leader alone is insufficient: a child can ignore SIGTERM and keep writing
    after the leader is reaped. Poll the group for the bounded grace period, then kill remaining
    members. Never retry the command or start another process as a cleanup workaround.
    """
    def group_exists():
        try:
            os.killpg(process.pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    deadline = time.monotonic() + max(0, grace)
    while True:
        process.poll()  # Reap an exited leader before checking whether descendants remain.
        if not group_exists() or time.monotonic() >= deadline:
            break
        time.sleep(min(.02, max(0, deadline - time.monotonic())))
    if group_exists():
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def execute_in_workspace(path: str, command: str, timeout=120, stop_check=None, *, contained=False) -> dict:
    """Run an allowlisted command, honouring cancellation while it is still running.

    Cancellation is polled every 200 ms so a long test command stops promptly instead of waiting
    for the next operation. Output written before the stop is preserved, and the exit code is 130
    so callers cannot mistake a cancelled run for a passing one.
    """
    require_execution()
    if STOPPING.is_set():raise ValueError("Service is stopping")
    try: timeout=int(timeout)
    except (TypeError, ValueError): raise ValueError("Timeout must be an integer")
    if not 1 <= timeout <= MAX_TIMEOUT_SECONDS: raise ValueError(f"Timeout must be between 1 and {MAX_TIMEOUT_SECONDS} seconds")
    argv=parse_command(command); root=Path(path).resolve()
    if not root.is_dir() or DATA.resolve() not in root.parents: raise ValueError("Execution must use a Personal Codex task workspace")
    env={"PATH":os.environ.get("PATH", ""), "HOME":str(root), "LANG":"C", "LC_ALL":"C"}
    runtime = DATA / "runtime"; runtime.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w+b", dir=runtime, delete=False) as output_file:
        output_path=Path(output_file.name)
    cancelled=False
    started = time.monotonic()
    process = None
    scratch_folder = None
    contained = contained or bool(network_policy.workstation_mode() and os.getenv("PERSONAL_CODEX_NATIVE_GRANT"))
    try:
        with output_path.open("ab") as output_file:
            launch = argv
            if contained:
                if argv[0] == "npm" and not tools.resolve_in_workspace(root, "package.json").is_file():
                    return {"argv": argv, "exit_code": 125, "output": "Create package.json in this workspace before running npm. Define the approved script there.",
                            "cancelled": False, "duration_ms": 0}
                scratch_folder = tempfile.TemporaryDirectory(prefix="command-", dir=runtime)
                scratch = Path(scratch_folder.name).resolve()
                env = {**local_runner.base_env(root), "TMPDIR": str(scratch),
                       "npm_config_cache": str(scratch), "npm_config_prefix": str(root),
                       "npm_config_offline": "true", "NODE_OPTIONS": "--max-old-space-size=768"}
                programs = (local_runner.trusted_program("node"),) if argv[0] in ("npm", "node") else ()
                writable = [scratch]
                if argv == ["npm", "run", "build"]:
                    dist = root / "dist"
                    dist.mkdir(mode=0o700, exist_ok=True)
                    if dist.is_symlink() or not dist.is_dir():
                        raise ValueError("The build output directory is unsafe")
                    writable.append(dist)
                launch = local_runner.sandboxed(argv, reads=(root, scratch), writes=writable, programs=programs)
            process=subprocess.Popen(launch, cwd=root, env=env, stdout=output_file, stderr=subprocess.STDOUT,
                                     preexec_fn=lambda: child_limits(timeout, address_space=not (contained and argv[0] in ("npm", "node"))),
                                     start_new_session=True)
            deadline=time.time()+timeout
            while True:
                remaining=deadline-time.time()
                try:
                    exit_code=process.wait(timeout=min(0.2, max(0.01, remaining)))
                    break
                except subprocess.TimeoutExpired:
                    pass
                if STOPPING.is_set() or (stop_check and stop_check()):
                    cancelled=True
                    terminate_process_group(process)
                    exit_code=CANCEL_EXIT_CODE
                    break
                if time.time() >= deadline:
                    os.killpg(process.pid, signal.SIGKILL); process.wait(); exit_code=124
                    break
        with output_path.open("rb") as file:
            output=file.read(MAX_OUTPUT_BYTES).decode("utf-8", errors="replace")
        if exit_code == 124: output += "\nTimed out."
        if cancelled: output += "\nCancelled by the operator; partial output preserved."
        return {"argv":argv,"exit_code":exit_code,"output":redacted(output),"cancelled":cancelled,
                "duration_ms": int((time.monotonic() - started) * 1000)}
    finally:
        if contained and process is not None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        output_path.unlink(missing_ok=True)
        if scratch_folder is not None:
            scratch_folder.cleanup()

def task_service() -> task_backend.TaskBackend:
    """Native lifecycle implementation; no dynamic plugins or new authority."""
    return task_backend.NativeTaskBackend(sys.modules[__name__])


_DEPENDENCIES = None
_PREVIEWS = None
_DEVELOPMENT_LOCK = threading.RLock()

def dependency_service():
    global _DEPENDENCIES
    with _DEVELOPMENT_LOCK:
        if _DEPENDENCIES is None or _DEPENDENCIES.store is not STORE:
            _DEPENDENCIES = dependencies.Installer(sys.modules[__name__])
        return _DEPENDENCIES

def preview_service():
    global _PREVIEWS
    with _DEVELOPMENT_LOCK:
        if _PREVIEWS is None or _PREVIEWS.store is not STORE:
            _PREVIEWS = previews.Previews(sys.modules[__name__])
        return _PREVIEWS

class App(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Do not log paths/query strings, headers, credentials or request bodies.
        print(f"[personal-codex] {self.command} {args[1] if len(args) > 1 else 'request'}")
    def parse_request(self):
        if not super().parse_request(): return False
        self.connection.settimeout(15)
        tls = isinstance(self.connection, __import__('ssl').SSLSocket)
        try:
            self.external_tls, error = security.request_boundary(
                self.headers, self.server.server_address[0], self.server.server_port,
                self.client_address[0], tls=tls, origin=os.getenv("PERSONAL_CODEX_PUBLIC_ORIGIN", ""))
        except ValueError:
            self.json({"error":"Invalid server proxy configuration"},503); return False
        if error:
            self.json({"error":error},403); return False
        if self.command in {"POST", "PATCH", "DELETE"}:
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") or len(lengths) > 1:
                self.json({"error":"Ambiguous request framing"},400); return False
            try: length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.json({"error":"Invalid Content-Length"},400); return False
            if length < 0 or length > security.MAX_BODY_BYTES:
                self.json({"error":"Request body exceeds limit"},413); return False
            if length and self.headers.get_content_type() != "application/json":
                self.json({"error":"Content-Type must be application/json"},415); return False
        if STOPPING.is_set() and self.command in {"POST","PATCH","DELETE"}:
            self.json({"error":"Service is stopping; request was not accepted"},503); return False
        public = self.command == "GET" and self.route() in {"/api/health", "/", "/app.js", "/style.css"}
        login = self.command == "POST" and self.route() == "/api/session"
        if self.route().startswith("/api/worker/"):
            bearer=self.headers.get("Authorization", "")
            if not WORKER_AUTH.enabled or not bearer.startswith("Bearer ") or not WORKER_AUTH.valid_token(bearer[7:]):
                self.json({"error":"Inference worker authentication required"},401); return False
            if self.command != "POST": self.json({"error":"Worker method not allowed"},405); return False
            return self.storage_admission()
        if WORKER_AUTH.enabled and self.headers.get("Authorization", "").startswith("Bearer ") and WORKER_AUTH.valid_token(self.headers.get("Authorization")[7:]):
            self.json({"error":"Worker credential has no owner authority"},403); return False
        if not public and not login and not AUTH.authorized(self.headers):
            self.json({"error":"Owner authentication required"},401); return False
        return self.storage_admission()
    def storage_admission(self):
        route=self.route()
        if self.command not in {"POST","PATCH","DELETE"}:return True
        if route in {"/api/session","/api/inference/reload-credential"} or route.endswith(("/stop","/cancel","/heartbeat")):return True
        try:maintenance.admit_writes(DATA)
        except (ValueError,OSError):
            self.json({"error":"Storage write admission closed; preserve reserve and review accounting"},503);return False
        return True
    def send_error(self,code,message=None,explain=None):
        self.json({"error":HTTPStatus(code).phrase if code in HTTPStatus._value2member_map_ else "Request failed"},code)
    def do_HEAD(self):
        self.json({"error":"Method not supported"},405)
    def do_OPTIONS(self):
        self.json({"error":"Cross-origin access is disabled"},405)
    def security_headers(self, api=False):
        """Loopback responses still get a restrictive policy; the UI needs no remote origins."""
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Cache-Control","no-store")
        if api:
            self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
        else:
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; "
                             "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    def json(self, payload, status=200):
        body=json.dumps(payload).encode(); self.send_response(status); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.security_headers(api=True); self.end_headers(); self.wfile.write(body)
    def body(self):
        length=int(self.headers.get("Content-Length",0))
        try: data=json.loads(self.rfile.read(length) or b"{}",object_pairs_hook=security.unique_json_object)
        except (json.JSONDecodeError, UnicodeDecodeError): raise ValueError("invalid JSON") from None
        if not isinstance(data, dict): raise ValueError("JSON body must be an object")
        return data
    def route(self): return urlparse(self.path).path
    def do_GET(self):
        try:return self.get_route()
        except ExecutionDisabledError as error:return self.json({"error":str(error)},403)
        except (ValueError,sqlite3.ProgrammingError):return self.json({"error":"Invalid request or disabled operation"},400)
        except (OSError,sqlite3.Error,subprocess.SubprocessError):return self.json({"error":"Local operation unavailable"},503)
        except (KeyError,IndexError,TypeError,AttributeError) as error:
            # An unexpected field must still produce bounded JSON: an uncaught error here resets the
            # connection, and the panel can only report "Backend returned an invalid response".
            print(f"[personal-codex] request failed ({type(error).__name__}); details withheld",file=sys.stderr)
            return self.json({"error":"Request failed; details withheld"},500)
    def get_route(self):
        if self.route() == '/api/jarvis/status':
            return self.json(JARVIS_AUTO.snapshot() if JARVIS_AUTO else {'status':'manual','revision':0,'models':[]})
        preview = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/preview", self.route())
        if preview:
            return self.json(preview_service().get(preview[1]))
        install = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/dependencies", self.route())
        if install:
            return self.json(dependency_service().get(install[1]))
        route=self.route()
        if route == "/api/health": return self.json({"ok":True,"version":"0.2.1","mode":"private-control-plane" if AUTH.enabled else "loopback-development"})
        if route == "/api/ready":
            checks={"database":False,"storage":False,"accepting_requests":not STOPPING.is_set()}
            try:
                checks['database']=STORE.one('SELECT 1 AS ok')['ok']==1
                disk=maintenance.diagnostics(DATA)['storage']
                if maintenance.enforce_enabled():
                    checks['write_admission']=False
                    maintenance.admit_writes(DATA);checks['write_admission']=True
                checks['storage']=disk['measurement_complete'] and disk['free_bytes']>=disk['reserve_bytes'] and disk['managed_bytes']<disk['budget_bytes']
                worker=inference.Broker(STORE).catalog()
                required_models={row["model"] for row in STORE.rows("SELECT model FROM providers WHERE kind=? AND enabled=1",(inference.KIND,))}
                checks['inference_worker']=not required_models or (WORKER_AUTH.enabled and worker['online'] and required_models.issubset(worker['models']))
            except (ValueError,OSError,sqlite3.Error):pass
            ready=all(checks.values())
            return self.json({"ready":ready,"checks":checks,"authenticated":AUTH.enabled,"api_version":1,
                              "execution_mode":os.getenv("PERSONAL_CODEX_EXECUTION_MODE","development")},200 if ready else 503)
        if route == "/api/inference/status": return self.json(inference.Broker(STORE).status())
        if route == "/api/diagnostics":
            try: return self.json({**maintenance.diagnostics(DATA),'network_policy':network_policy.status(),
                                   'conversation_rows':conversations.row_inventory(STORE)})
            except (OSError,ValueError): return self.json({"error":"Storage diagnostics unavailable; verify resource configuration"},503)
        if route == "/api/connection":
            return self.json({"ok":True,"authenticated":AUTH.enabled,"api_version":1,"session_ttl_seconds":AUTH.ttl,
                              "server_name":os.getenv("PERSONAL_CODEX_SERVER_NAME", "local"),
                              "public_origin":os.getenv("PERSONAL_CODEX_PUBLIC_ORIGIN", ""),
                              "secure_transport":self.external_tls,
                              "execution_mode":os.getenv("PERSONAL_CODEX_EXECUTION_MODE","development"),
                              "capabilities":{"repository_execution":os.getenv("PERSONAL_CODEX_EXECUTION_MODE","development")!='disabled',
                                              "mac_worker":WORKER_AUTH.enabled,"trusted_proxy":bool(os.getenv("PERSONAL_CODEX_PUBLIC_ORIGIN"))},
                              "inference":"explicit-provider-only","inference_policy":network_policy.inference_policy(),"cloud_fallback":False})
        attachment_route = re.fullmatch(r"/api/projects/([a-f0-9-]{36})/attachments", route)
        if attachment_route and network_policy.workstation_mode() and AUTH.enabled:
            project = STORE.one("SELECT path FROM projects WHERE id=?", (attachment_route[1],))
            if not project:
                return self.json({"error": "Project not found"}, 404)
            safe_project_path(project["path"])
            return self.json(STORE.rows("SELECT id, name, mechanism, excerpt FROM project_attachments "
                                        "WHERE project_id=? ORDER BY created_at DESC, rowid DESC LIMIT 12", (attachment_route[1],)))
        chat_attachments = re.fullmatch(r"/api/conversations/([a-f0-9-]{36})/attachments", route)
        if chat_attachments and network_policy.workstation_mode() and AUTH.enabled:
            return self.json(STORE.rows(
                "SELECT a.id, a.name, a.mechanism, a.excerpt FROM conversation_attachments a "
                "JOIN conversations c ON c.id=a.conversation_id WHERE c.id=? AND c.deleted_at IS NULL "
                "ORDER BY a.created_at DESC, a.rowid DESC LIMIT 24", (chat_attachments[1],)))
        if route == "/api/projects": return self.json(STORE.rows("SELECT * FROM projects ORDER BY created_at DESC"))
        review_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/autonomous/changes", route)
        if review_route and network_policy.workstation_mode() and AUTH.enabled:
            _, review, _ = review_autonomous_changes(review_route[1])
            return self.json(review)
        file_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/autonomous/file", route)
        if file_route and network_policy.workstation_mode() and AUTH.enabled:
            workspace = STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'", (file_route[1],))
            if not workspace:
                return self.json({"error": "No task workspace is available"}, 404)
            relative = parse_qs(urlparse(self.path).query).get("path", [""])[0]
            return self.json(tools.read_file(safe_workspace_path(workspace), relative, tools.MAX_READ_BYTES))
        open_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/full-destination", route)
        if open_route and network_policy.workstation_mode() and AUTH.enabled:
            task = STORE.one("SELECT project_id FROM tasks WHERE id=?", (open_route[1],))
            if not task or not full_task.fetch(STORE, open_route[1]):
                return self.json({"error": "Full task not found"}, 404)
            project = STORE.one("SELECT path FROM projects WHERE id=?", (task["project_id"],))
            return self.json({"path": str(safe_project_path(project["path"]))})
        agent_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/autonomous", route)
        if agent_route:
            # An existing task must not look missing just because the offline runner is off; the
            # start and stop routes already answer 403 for that case.
            try: return self.json(task_service().inspect_task(agent_route[1]))
            except LookupError as error: return self.json({"error": str(error)}, 404)
            except ExecutionDisabledError as error: return self.json({"error": str(error)}, 403)
        if route == "/api/tasks":
            # Read-only filter so a client can fetch one project's history without every other task.
            project_filter = parse_qs(urlparse(self.path).query).get("project_id", [""])[0]
            if project_filter:
                return self.json(STORE.rows("SELECT * FROM tasks WHERE project_id=? ORDER BY updated_at DESC", (project_filter,)))
            return self.json(STORE.rows("SELECT * FROM tasks ORDER BY updated_at DESC"))
        if route.startswith("/api/tasks/") and route.endswith("/events"):
            tid=route.split("/")[3]; return self.json(STORE.rows("SELECT * FROM events WHERE task_id=? ORDER BY created_at",(tid,)))
        if route == "/api/approvals":
            task_id = parse_qs(urlparse(self.path).query).get("task_id", [""])[0]
            if not task_id:
                return self.json(STORE.rows("SELECT * FROM approvals WHERE status='pending' ORDER BY created_at DESC"))
            task = STORE.one("SELECT project_id FROM tasks WHERE id=?", (task_id,))
            if not task:
                return self.json({"error": "task not found"}, 404)
            approvals = STORE.rows("SELECT * FROM approvals WHERE project_id=? AND status='pending' ORDER BY created_at DESC",
                                   (task["project_id"],))
            return self.json([{**row, "task_id": task_id} for row in approvals
                              if approval_belongs_to_task(row["detail"], task_id)])
        if route == "/api/conversations":
            params=parse_qs(urlparse(self.path).query)
            try: limit=int((params.get("limit") or ["100"])[0])
            except ValueError: return self.json({"error":"limit must be an integer"},400)
            archived=(params.get("archived") or ["0"])[0] in {"1","true","yes"}
            return self.json({"conversations":conversations.list_conversations(STORE,archived=archived,
                query=(params.get("q") or [""])[0],limit=limit)})
        if route == "/api/conversations/search":
            params=parse_qs(urlparse(self.path).query)
            try: limit=int((params.get("limit") or ["20"])[0])
            except ValueError: return self.json({"error":"limit must be an integer"},400)
            try: return self.json({"query":(params.get("q") or [""])[0],"results":conversations.search_messages(STORE,(params.get("q") or [""])[0],limit)})
            except ValueError as error: return self.json({"error":str(error)},400)
        if route == "/api/models":
            return self.json({"providers":[{key: row[key] for key in ("id","kind","endpoint","model","cloud_allowed","enabled")}
                                          for row in configured_providers()],
                              "note":"Per-provider installed models: GET /api/providers/{id}/models (read-only loopback discovery)."})
        if route.startswith("/api/providers/") and route.endswith("/models"):
            pid=route.split("/")[3]; provider=STORE.one("SELECT * FROM providers WHERE id=?",(pid,))
            if not provider: return self.json({"error":"provider not found"},404)
            network_policy.require_provider(provider)
            if provider['kind'] == jarvis.KIND:
                try: models=jarvis.refresh_catalogue(provider)
                except ValueError:
                    return self.json({'error':'JARVIS unavailable; reconnect in Settings or select a Mac provider','models':[],'live':False},502)
                return self.json({'provider_id':pid,'models':models,'live':True,'location':'jarvis'})
            if provider["kind"] == inference.KIND:
                catalog=inference.Broker(STORE).catalog()
                return self.json({"provider_id":pid,"models":catalog['models'],"live":catalog['online'],"location":"mac-local"})
            if provider["kind"] != "ollama":
                return self.json({"provider_id":pid,"models":[provider["model"]],"live":False,
                                  "note":"Only Ollama exposes a local model list; this provider's configured model is shown."})
            try:
                catalog=providers.discover_model_catalog(provider["endpoint"],timeout=5.0,cloud_allowed=bool(provider["cloud_allowed"]))
                models=[entry["name"] for entry in catalog]
            except providers.ProviderTransportError as error:
                return self.json({"provider_id":pid,"models":[],"live":False,"failure_class":providers.classify_provider_error(error),
                                  "error":providers.redact_provider_text(str(error))},502)
            if network_policy.workstation_mode():
                models = [model for model in network_policy.offline_models() if model in models]
                catalog = [entry for entry in catalog if entry["name"] in models]
            return self.json({"provider_id":pid,"models":models,"catalog":catalog,"live":True,
                              "selection_policy":"explicit-only","configured_context_length":8192 if network_policy.workstation_mode() else None})
        if route.startswith("/api/conversations/"):
            parts=route.split("/")
            if len(parts)==4:
                report=conversations.conversation_report(STORE,parts[3])
                return self.json(report) if report else self.json({"error":"conversation not found"},404)
            if len(parts)==5 and parts[4]=="context":
                report=conversation_context_report(parts[3])
                return self.json(report) if report else self.json({"error":"conversation not found"},404)
            if len(parts)==7 and parts[4]=="messages" and parts[6]=="stream":
                return self.stream_message(parts[3],parts[5],self.last_event_id())
            return self.json({"error":"not found"},404)
        if route == "/api/providers":
            return self.json([{**row,"health":provider_health(row)} for row in configured_providers()])
        if route.startswith("/api/providers/") and route.endswith("/health"):
            pid=route.split("/")[3]; provider=STORE.one("SELECT * FROM providers WHERE id=?",(pid,))
            return self.json(provider_health(provider)) if provider else self.json({"error":"provider not found"},404)
        if route.startswith("/api/providers/") and route.endswith("/capabilities"):
            pid=route.split("/")[3]; provider=STORE.one("SELECT id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at FROM providers WHERE id=?",(pid,))
            return self.json(provider_capabilities(provider)) if provider else self.json({"error":"provider not found"},404)
        if route.startswith("/api/tasks/") and route.endswith("/workspace"):
            tid=route.split("/")[3]; return self.json(STORE.one("SELECT * FROM workspaces WHERE task_id=?",(tid,)) or {"task_id":tid,"status":"absent"})
        if route.startswith("/api/tasks/") and route.endswith("/workspace-recovery"):
            tid=route.split("/")[3]; workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=?",(tid,))
            if not workspace: return self.json({"error":"workspace not found"},404)
            present=safe_workspace_path(workspace).is_dir()
            clean=workspace_clean(workspace["path"]) if present else None
            return self.json({**workspace,"present":present,"clean":clean,"branch_preserved":True})
        if route.startswith("/api/tasks/") and route.endswith("/merge-preview"):
            tid=route.split("/")[3]; workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='released'",(tid,))
            if not workspace: return self.json({"error":"released workspace not found"},404)
            project=STORE.one("SELECT * FROM projects WHERE id=?",(workspace["project_id"],)); return self.json(merge_preview(str(safe_project_path(project["path"])),workspace["branch"]))
        if route.startswith("/api/tasks/") and route.endswith("/executions"):
            tid=route.split("/")[3]; return self.json(STORE.rows("SELECT * FROM executions WHERE task_id=? ORDER BY created_at DESC",(tid,)))
        if route.startswith("/api/tasks/") and route.endswith("/invocations"):
            tid=route.split("/")[3]; return self.json(STORE.rows("SELECT id,task_id,provider_id,prompt_sha256,response,created_at FROM invocations WHERE task_id=? ORDER BY created_at DESC",(tid,)))
        if route.startswith("/api/tasks/") and route.endswith("/agent/rounds"):
            tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
            if not task: return self.json({"error":"task not found"},404)
            rounds=decoded_rounds(tid)
            for entry in rounds:
                entry["ledger"]=round_ledger(entry["id"])
                entry["context"]=round_context(entry["id"])
            cancel=cancellation_row(tid)
            return self.json({"task_id":tid,"status":task["status"],"limits":round_limits(tid),"budget":budget_state(tid),
                              "cancellation":({"requested_at":cancel["requested_at"],"reason":cancel["reason"],"round_id":cancel["round_id"]} if cancel else None),
                              "rounds":rounds})
        if route.startswith("/api/tasks/") and route.endswith("/agent/context"):
            tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
            if not task: return self.json({"error":"task not found"},404)
            rows=STORE.rows("SELECT * FROM contexts WHERE task_id=? ORDER BY created_at DESC LIMIT 12",(tid,))
            for row in rows: row["files"]=json.loads(row["files"])
            return self.json({"task_id":tid,"contexts":[{key:row[key] for key in ("id","round_id","round_number","digest","bytes","files","created_at")} for row in rows]})
        if route.startswith("/api/tasks/") and route.endswith("/agent/report"):
            tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
            if not task: return self.json({"error":"task not found"},404)
            report=task_report(tid)
            report["budget"]=budget_state(tid)
            report["operations"]=STORE.rows("SELECT * FROM operations WHERE task_id=? ORDER BY started_at ASC, op_index ASC",(tid,))
            return self.json(report)
        if route.startswith("/api/tasks/") and route.endswith("/agent"):
            tid=route.split("/")[3]; proposal=STORE.one("SELECT * FROM proposals WHERE task_id=? ORDER BY created_at DESC LIMIT 1",(tid,))
            if not proposal: return self.json({"task_id":tid,"status":"absent"})
            return self.json({**proposal,"operations":json.loads(proposal["operations"]),"results":json.loads(proposal["results"] or "[]")})
        if route.startswith("/api/projects/") and route.endswith(("/files", "/file")):
            pid=route.split("/")[3]; project=STORE.one("SELECT * FROM projects WHERE id=?",(pid,))
            if not project: return self.json({"error":"project not found"},404)
            root=safe_project_path(project["path"]); inventory=context.walk(root)
            if route.endswith("/files"): return self.json({"files":inventory,"limit":context.MAX_WALK_FILES})
            name=(parse_qs(urlparse(self.path).query).get("path") or [""])[0]
            if name not in inventory: return self.json({"error":"file is not in the permitted project inventory"},403)
            try: return self.json(tools.read_file(root,name,64_000))
            except (ValueError,OSError): return self.json({"error":"file unavailable"},404)
        task_environment = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/environment", route)
        if task_environment:
            workspace = STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'", (task_environment[1],))
            if not workspace:
                return self.json({"error": "Ready task worktree required"}, 404)
            try:
                path = safe_workspace_path(workspace)
                if (DATA / "workspaces").resolve() not in path.parents:
                    raise ValueError("Stored workspace is outside the dedicated workspace root")
                return self.json(environment.inspect(path))
            except (ValueError, OSError) as error:
                return self.json({"error": str(error)}, 400)
        if route.startswith("/api/projects/") and route.endswith("/environment"):
            # Read-only: this reports declared manifests, local dependency markers and the exact
            # install/run commands. It installs nothing and starts no server.
            pid=route.split("/")[3]; project=STORE.one("SELECT * FROM projects WHERE id=?",(pid,))
            if not project: return self.json({"error":"project not found"},404)
            try: return self.json(environment.inspect(safe_project_path(project["path"])))
            except (ValueError,OSError) as error: return self.json({"error":str(error)},400)
        if route.startswith("/api/projects/") and route.endswith("/summary"):
            pid=route.split("/")[3]; p=STORE.one("SELECT * FROM projects WHERE id=?",(pid,))
            return self.json(repository_summary(Path(p["path"]))) if p else self.json({"error":"not found"},404)
        if route.startswith("/api/projects/") and route.endswith("/memory/proposals"):
            pid=route.split("/")[3]
            if not STORE.one("SELECT id FROM projects WHERE id=?",(pid,)): return self.json({"error":"not found"},404)
            return self.json({"project_id":pid,"kinds":sorted(MEMORY_KINDS),"proposals":memory_proposal_rows(pid)})
        document_route = re.fullmatch(r"/api/projects/([a-f0-9-]{36})/documents(?:/(search))?", route)
        if document_route:
            if not AUTH.enabled:
                return self.json({"error":"Owner authentication is required for project document search"},403)
            pid, operation = document_route.groups()
            if not STORE.one("SELECT id FROM projects WHERE id=?", (pid,)):
                return self.json({"error":"Project not found"},404)
            if operation:
                params = parse_qs(urlparse(self.path).query)
                try:
                    limit = int((params.get("limit") or ["5"])[0])
                    hits = documents.search(STORE, pid, (params.get("q") or [""])[0], limit)
                except ValueError as error:
                    return self.json({"error":str(error)},400)
                return self.json({"project_id":pid,"hits":hits})
            return self.json(documents.listing(STORE, pid))
        if route.startswith("/api/projects/") and route.endswith("/memory"):
            pid=route.split("/")[3]
            if not STORE.one("SELECT id FROM projects WHERE id=?",(pid,)): return self.json({"error":"not found"},404)
            return self.json({"project_id":pid,"kinds":sorted(MEMORY_KINDS),"memory":memory_rows(pid)})
        if route.startswith("/api/projects/") and route.endswith("/search"):
            pid=route.split("/")[3]; project=STORE.one("SELECT * FROM projects WHERE id=?",(pid,))
            if not project: return self.json({"error":"not found"},404)
            params=parse_qs(urlparse(self.path).query)
            query=(params.get("q") or [""])[0]
            try: limit=int((params.get("limit") or ["25"])[0])
            except ValueError: return self.json({"error":"limit must be an integer"},400)
            try: result=context.search(str(safe_project_path(project["path"])), query, limit)
            except ValueError as error: return self.json({"error":str(error)},400)
            return self.json({"project_id":pid, **result})
        if route.startswith("/api/tasks/") and route.endswith("/events/stream"):
            tid=route.split("/")[3]
            if not STORE.one("SELECT id FROM tasks WHERE id=?",(tid,)): return self.json({"error":"task not found"},404)
            after=self.last_event_id()
            return self.stream_events(tid, after)
        if route.startswith("/api/tasks/") and route.endswith("/agent/diff"):
            tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
            if not task: return self.json({"error":"task not found"},404)
            proposal=STORE.one("SELECT * FROM proposals WHERE task_id=? AND status='pending' ORDER BY created_at DESC LIMIT 1",(tid,))
            if not proposal: return self.json({"error":"no pending proposal to review"},404)
            operations=json.loads(proposal["operations"])
            digest=tools.proposal_digest(tid, proposal["workspace_branch"], operations)
            review=tools.review_operations(Path(proposal["workspace_path"]), operations)
            round_row=STORE.one("SELECT id,round_number,status FROM rounds WHERE proposal_id=? ORDER BY round_number DESC LIMIT 1",(proposal["id"],))
            return self.json({**review,"proposal_id":proposal["id"],"summary":proposal["summary"],"status":proposal["status"],
                              "digest":digest,"digest_valid":digest==proposal["digest"],"workspace_branch":proposal["workspace_branch"],
                              "round":round_row["round_number"] if round_row else None,
                              "approval_required":True})
        return self.serve_static(route)
    def last_event_id(self) -> int:
        """Resume a stream from Last-Event-ID, falling back to the ?after= query parameter."""
        candidates=[self.headers.get("Last-Event-ID"), (parse_qs(urlparse(self.path).query).get("after") or [None])[0]]
        for value in candidates:
            try:
                if value is not None: return max(0, int(value))
            except (TypeError, ValueError):
                continue
        return 0
    def stream_message(self, conversation_id: str, message_id: str, after: int):
        """Stream one assistant reply as SSE, resuming after the last chunk sequence the client saw.

        Text arrives as persisted, incremental ``token`` events; ``done`` carries the final status so
        a stopped or failed answer is never mistaken for a completed one.
        """
        if not STORE.one("SELECT id FROM messages WHERE id=? AND conversation_id=?",(message_id,conversation_id)):
            return self.json({"error":"message not found"},404)
        try: events=conversations.stream_events(STORE,conversation_id,message_id,after)
        except LookupError: return self.json({"error":"message not found"},404)
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream; charset=utf-8")
        self.send_header("X-Accel-Buffering","no")
        self.security_headers(api=True)
        self.end_headers()
        deadline=time.time()+120; sent=0; last_seq=max(0,int(after or 0)); last_ping=time.time()
        try:
            self.wfile.write(b"retry: 1000\n\n"); self.wfile.flush()
            for event,payload in events:
                if event=="ping":
                    if time.time()-last_ping > 12:
                        self.wfile.write(b": keep-alive\n\n"); self.wfile.flush(); last_ping=time.time()
                    if time.time() >= deadline or sent >= 4000: break
                    continue
                prefix=""
                if event=="token" and isinstance(payload,dict) and payload.get("seq"):
                    # An SSE id makes the browser's own reconnect resume without re-sending tokens.
                    last_seq=payload["seq"]; prefix=f"id: {last_seq}\n"
                self.wfile.write(f"{prefix}event: {event}\ndata: {json.dumps(payload)}\n\n".encode()); self.wfile.flush()
                sent+=1; last_ping=time.time()
                if event=="done": return
                if time.time() >= deadline or sent >= 4000: break
            self.wfile.write(f"event: end\ndata: {json.dumps({'reason':'timeout','after':last_seq})}\n\n".encode()); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return
    def stream_events(self, task_id: str, after: int):
        """Tail persisted events as server-sent events, replaying anything the client missed.

        The stream is read-only, bounded by count and wall clock, and closes on a dead client. Event
        ids come from SQLite rowid, so EventSource reconnection resumes exactly where it stopped
        rather than replaying already-seen history.
        """
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Accel-Buffering","no")
        self.security_headers(api=True)
        self.end_headers()
        deadline=time.time()+120; sent=0; last_ping=time.time()
        try:
            self.wfile.write(b"retry: 2000\n\n"); self.wfile.flush()
            while time.time() < deadline and sent < 500 and not STOPPING.is_set():
                rows=STORE.rows("SELECT rowid AS seq, * FROM events WHERE task_id=? AND rowid>? ORDER BY rowid ASC LIMIT 50",(task_id,after))
                if rows:
                    for row in rows:
                        payload=json.dumps({"seq":row["seq"],"agent":row["agent"],"level":row["level"],
                                            "message":row["message"],"created_at":row["created_at"]})
                        self.wfile.write(f"id: {row['seq']}\nevent: activity\ndata: {payload}\n\n".encode())
                        after=row["seq"]; sent+=1
                    self.wfile.flush(); last_ping=time.time()
                elif time.time()-last_ping > 15:
                    self.wfile.write(b": keep-alive\n\n"); self.wfile.flush(); last_ping=time.time()
                else:
                    time.sleep(0.4)
            self.wfile.write(b"event: end\ndata: {}\n\n"); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return
    def serve_static(self, route):
        name="index.html" if route in {"/",""} else route.lstrip("/")
        candidate=(WEB/name).resolve()
        if WEB not in candidate.parents or not candidate.is_file(): self.send_error(404); return
        self.send_response(200); self.send_header("Content-Type", "text/css" if name.endswith(".css") else "application/javascript" if name.endswith(".js") else "text/html; charset=utf-8"); self.security_headers(api=False); self.end_headers(); self.wfile.write(candidate.read_bytes())
    def do_POST(self):
        try:
            route=self.route(); data=self.body()
            if route in {'/api/jarvis/connect','/api/jarvis/connect-saved','/api/jarvis/disconnect'}:
                if not (network_policy.inference_policy() == 'private-hybrid' and AUTH.enabled
                        and self.client_address[0] == '127.0.0.1'):
                    return self.json({'error':'JARVIS setup requires the authenticated local Daily workstation'},403)
                if route.endswith('/disconnect'):
                    if data: raise ValueError('Disconnect accepts no fields')
                    if JARVIS_AUTO:JARVIS_AUTO.pause()
                    else:jarvis.forget()
                    return self.json({'disconnected':True,'local_models_preserved':True})
                if route.endswith('/connect-saved'):
                    if (set(data)-{'confirm','auto_fallback'} or data.get('confirm') is not True
                            or not isinstance(data.get('auto_fallback',True),bool)):
                        raise ValueError('Confirm the saved private connection and fallback choice')
                    saved_fallback=data.get('auto_fallback')
                    try:
                        data=saved_jarvis_connection()
                        data.pop('auto_connect',None)
                        if saved_fallback is not None:data['auto_fallback']=saved_fallback
                    except (OSError,ValueError):
                        return self.json({'error':'No valid saved private JARVIS connection is available'},409)
                if (set(data)-{'endpoint','token','confirm','auto_fallback','ssh_identity'} or not {'endpoint','token','confirm'}.issubset(data)
                        or data['confirm'] is not True or not isinstance(data.get('auto_fallback',True),bool)):
                    raise ValueError('Confirm sending selected conversations to this private computer')
                address=jarvis.endpoint(data['endpoint'])
                identity={'ssh_identity':data['ssh_identity']} if 'ssh_identity' in data else {}
                try: models=jarvis.catalogue(address,data['token'],**identity)
                except ValueError:
                    return self.json({'error':'JARVIS connection failed; check the existing SSH identity or private HTTPS service and inference credential'},502)
                if not models: return self.json({'error':'JARVIS has no approved installed models'},409)
                register_jarvis_models(data,models)
                if JARVIS_AUTO:JARVIS_AUTO.manual(models,saved=route.endswith('/connect-saved'),auto_fallback=data.get('auto_fallback',True))
                return self.json({'connected':True,'location':'jarvis','models':models,'credential_storage':'owner-controlled private file' if route.endswith('/connect-saved') else 'memory only'})
            preview = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/preview/(propose|execute|stop)", route)
            if preview:
                tid, operation = preview.groups()
                service = preview_service()
                if operation == 'propose':
                    if set(data) != {'script','port'}: raise ValueError('Choose the declared script and loopback port')
                    return self.json(service.propose(tid,data['script'],data['port']),201)
                if operation == 'execute': return self.json(service.execute(tid,data),202)
                if data: raise ValueError('Stop accepts no fields')
                return self.json({'stop_requested':service.stop(tid)})
            install = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/dependencies/(propose|execute|cancel)", route)
            if install:
                task_id, operation = install.groups()
                service = dependency_service()
                if operation == 'propose':
                    if data: raise ValueError("Dependency review accepts no command or URL")
                    return self.json(service.propose(task_id), 201)
                if operation == 'execute':
                    return self.json(service.execute(task_id, data), 202)
                if data: raise ValueError("Cancel accepts no fields")
                return self.json({'cancel_requested': service.cancel(task_id)})
            task_mutation = re.match(r"/api/tasks/([a-f0-9-]{36})/", route)
            if task_mutation and STORE.one("SELECT id FROM dependency_jobs WHERE task_id=? AND status='running'", (task_mutation[1],)):
                if route.endswith('/cancel'):
                    dependency_service().cancel(task_mutation[1])
                else:
                    return self.json({'error': 'Wait for or cancel the dependency installation before changing this task'}, 409)
            document_route = re.fullmatch(r"/api/projects/([a-f0-9-]{36})/documents/(index|remove)", route)
            if document_route:
                if not AUTH.enabled:
                    return self.json({"error":"Owner authentication is required for project document search"},403)
                if set(data) != {"attachment_id","confirm"} or data["confirm"] is not True or not isinstance(data["attachment_id"],str):
                    return self.json({"error":"Confirm this exact imported document action"},400)
                pid, operation = document_route.groups()
                if not STORE.one("SELECT id FROM projects WHERE id=?", (pid,)):
                    return self.json({"error":"Project not found"},404)
                try:
                    result = (documents.index if operation == "index" else documents.remove)(STORE, pid, data["attachment_id"])
                except LookupError as error:
                    return self.json({"error":str(error)},404)
                except ValueError as error:
                    return self.json({"error":str(error)},400)
                return self.json(result)
            if route == "/api/full-tasks":
                backend = task_service()
                try: plan = backend.plan_task(data)
                except LookupError as error: return self.json({"error": str(error)}, 404)
                return self.json(backend.execute_task(plan, confirm=data.get("confirm")), 202)
            resume_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/full-resume", route)
            if resume_route:
                try: run = task_service().resume_task(resume_route[1], data)
                except LookupError as error: return self.json({"error": str(error)}, 404)
                return self.json(run, 202)
            publish_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/autonomous/apply", route)
            if publish_route and network_policy.workstation_mode() and AUTH.enabled:
                require_execution()
                if set(data) != {"digest", "confirm"} or data["confirm"] is not True:
                    raise ValueError("Authorize the exact reviewed file changes")
                if full_task.fetch(STORE, publish_route[1]):
                    raise ValueError("Full-task delivery is managed by its approved execution session")
                source, review, contents = review_autonomous_changes(publish_route[1])
                if not review["can_apply"] or review["digest"] != data["digest"]:
                    raise ValueError("Only this exact reviewed changeset can be applied to the new project")
                count = project_review.apply_new(source, contents)
                task_event(publish_route[1], "review", "info", f"Applied {count} reviewed files to the selected project.")
                return self.json({"path": str(source), "files": count})
            agent_route = re.fullmatch(r"/api/tasks/([a-f0-9-]{36})/autonomous/(start|stop)", route)
            if agent_route:
                if not network_policy.workstation_mode() or not AUTH.enabled:
                    return self.json({"error": "The autonomous runner requires authenticated offline mode"}, 403)
                require_execution()
                task_id, operation = agent_route.groups()
                task = STORE.one("SELECT * FROM tasks WHERE id=?", (task_id,))
                if not task:
                    return self.json({"error": "Task not found"}, 404)
                if operation == "stop":
                    return self.json({"stopping": project_agent.stop(task_id)})
                backend = task_service()
                try:
                    if project_agent.report(STORE, task_id)["status"] != "idle":
                        run = backend.resume_task(task_id, data)
                    else:
                        plan = backend.plan_task(data, task_id=task_id)
                        run = backend.execute_task(plan, confirm=data.get("confirm"))["run"]
                except LookupError as error: return self.json({"error": str(error)}, 404)
                return self.json(run, 202)
            if route.startswith("/api/tasks/") and project_agent.running(route.split("/")[3]):
                if route.endswith("/cancel"):
                    return self.json({"stopping": project_agent.stop(route.split("/")[3])}, 202)
                return self.json({"error": "Stop the autonomous run before making a manual workspace change"}, 409)
            if (os.getenv("PERSONAL_CODEX_EXECUTION_MODE","development")=='disabled' and route.startswith('/api/tasks/')
                    and route.endswith(('/workspace-request','/workspace','/workspace-release-request','/workspace-release',
                                        '/execution-request','/execute','/agent/request','/agent/plan','/agent/execute',
                                        '/agent/round/request','/agent/round/plan','/agent/round/execute','/merge-request','/merge','/branch-delete-request','/branch-delete'))):
                raise ExecutionDisabledError('Repository operations are disabled for this deployment; no approval/execution was created')
            if route.startswith("/api/worker/"):
                with WORKER_AUTH_LOCK:
                    bearer=self.headers.get('Authorization','')
                    if not bearer.startswith('Bearer ') or not WORKER_AUTH.enabled or not WORKER_AUTH.valid_token(bearer[7:]):
                        return self.json({'error':'Worker credential revoked before request acceptance'},401)
                    broker=inference.Broker(STORE)
                    try:
                        if route == "/api/worker/poll":
                            if set(data)!={"models"}: raise ValueError("poll accepts only installed models")
                            return self.json({"job":broker.poll(data["models"])})
                        match=re.fullmatch(r"/api/worker/jobs/([a-f0-9-]{36})/(heartbeat|chunks)",route)
                        if not match:return self.json({"error":"Unknown worker operation"},404)
                        jid,operation=match.groups()
                        if operation=="heartbeat":
                            if set(data)!={"lease"}:raise ValueError("heartbeat accepts only its lease")
                            return self.json(broker.heartbeat(jid,data["lease"]))
                        if set(data)-{"lease","seq","text","done","error"} or not {"lease","seq"}.issubset(data):
                            raise ValueError("Unknown/missing inference chunk fields")
                        return self.json(broker.append(jid,**data))
                    except PermissionError:return self.json({"error":"Invalid inference lease"},403)
                    except ValueError as error:return self.json({"error":str(error)},409)
            if route == '/api/inference/reload-credential':
                if set(data)!={'confirm'} or data['confirm'] is not True:return self.json({'error':'Explicit credential reload confirmation required'},400)
                try:result=reload_worker_credential()
                except (ValueError,OSError):return self.json({'error':'New distinct private worker credential is unavailable; active credential unchanged'},409)
                return self.json(result)
            if route == "/api/maintenance/backup":
                try: return self.json(maintenance.snapshot(STORE,DATA,DB_PATH),201)
                except (ValueError,OSError,sqlite3.Error) as error: return self.json({"error":str(error)},409)
            if route == "/api/maintenance/compact":
                # Bounded, explicit compaction: terminal answers keep their text, only resume cursors go.
                try: return self.json(conversations.prune_terminal_chunks(STORE))
                except sqlite3.Error as error: return self.json({"error":str(error)},409)
            if route == "/api/session":
                if not AUTH.enabled: return self.json({"error":"Owner authentication is not configured"},409)
                try: value=AUTH.login(str(data.get("token", "")), self.client_address[0])
                except PermissionError as error: return self.json({"error":str(error)},401)
                self.send_response(200)
                secure="; Secure" if self.external_tls else ""
                self.send_header("Set-Cookie",f"{security.COOKIE}={value}; HttpOnly; SameSite=Strict; Path=/; Max-Age={AUTH.ttl}{secure}")
                self.send_header("Content-Type","application/json")
                self.security_headers(api=True); self.end_headers(); self.wfile.write(b'{"authenticated":true}')
                return
            if route.startswith("/api/tasks/") and route.endswith("/agent/memory/propose"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                kind=str(data.get("kind") or ""); content=str(data.get("content") or "").strip()
                if kind not in MEMORY_KINDS: return self.json({"error":f"memory kind must be one of: {', '.join(sorted(MEMORY_KINDS))}"},400)
                if not content or len(content) > 2000: return self.json({"error":"memory content must contain 1-2000 characters"},400)
                if re.search(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S+", content):
                    return self.json({"error":"memory proposal must not contain credential-like values"},400)
                try:
                    return self.json(propose_memory(task,kind,content,str(data.get("evidence") or "")),201)
                except ValueError as error:
                    return self.json({"error":str(error)},409)
            if route.startswith("/api/memory-proposals/") and route.endswith("/decide"):
                proposal_id=route.split("/")[3]; status=str(data.get("status") or "")
                if status not in {"approved","rejected"}: return self.json({"error":"status must be 'approved' or 'rejected'"},400)
                try:
                    return self.json(decide_memory(proposal_id,status=="approved",str(data.get("reason") or "")))
                except LookupError as error:
                    return self.json({"error":str(error)},404)
                except ValueError as error:
                    return self.json({"error":str(error)},409)
            if route.startswith("/api/projects/") and route.endswith("/memory"):
                pid=route.split("/")[3]
                if not STORE.one("SELECT id FROM projects WHERE id=?",(pid,)): return self.json({"error":"not found"},404)
                kind=str(data.get("kind") or ""); content=str(data.get("content") or "").strip()
                try: content=validate_memory_content(kind, content)
                except ValueError as error: return self.json({"error":str(error)},400)
                try: mid=record_manual_memory(pid, kind, content, str(data.get("source") or "manual"))
                except ValueError as error: return self.json({"error":str(error)},409)
                return self.json({"id":mid,"kind":kind,"content":content,"status":"recorded"},201)
            if route.startswith("/api/projects/") and (route.endswith("/memory/delete") or route.endswith("/memory/update")):
                pid=route.split("/")[3]; mid=str(data.get("id") or ""); row=STORE.one("SELECT * FROM memory WHERE id=? AND project_id=?",(mid,pid))
                if not row: return self.json({"error":"memory entry not found"},404)
                if route.endswith("/memory/delete"):
                    STORE.write("DELETE FROM memory WHERE id=? AND project_id=?",(mid,pid))
                    return self.json({"id":mid,"status":"deleted"})
                content=str(data.get("content") or "").strip()
                try: content=validate_memory_content(row["kind"], content)
                except ValueError as error: return self.json({"error":str(error)},400)
                # The old round only verified the original bytes. Keep its proposal
                # audit intact, but edited content now has manual provenance.
                STORE.write("UPDATE memory SET content=?, updated_at=?, source='manual-edit', "
                            "source_task_id=NULL, source_round_id=NULL, evidence=NULL, digest=NULL "
                            "WHERE id=? AND project_id=?",(content,now(),mid,pid))
                return self.json({"id":mid,"status":"updated"})
            if route == "/api/conversations":
                try:
                    row=conversations.create_conversation(STORE,title=str(data.get("title") or ""),
                        project_id=data.get("project_id") or None,provider_id=data.get("provider_id") or None,model=str(data.get("model") or ""))
                except LookupError as error: return self.json({"error":str(error)},404)
                return self.json(row,201)
            if route.startswith("/api/conversations/") and route.endswith("/messages"):
                cid=route.split("/")[3]; conversation=conversations.conversation_detail(STORE,cid)
                if not conversation: return self.json({"error":"conversation not found"},404)
                try:
                    provider=conversations.resolve_provider(STORE,conversation,data.get("provider_id") or None)
                    result=conversations.start_turn(STORE,conversation,str(data.get("content") or ""),provider=provider)
                except LookupError as error: return self.json({"error":str(error)},404)
                except ValueError as error: return self.json({"error":str(error)},400)
                STORE.write("UPDATE conversations SET provider_id=?, model=?, updated_at=? WHERE id=?",(provider["id"],provider["model"],now(),cid))
                return self.json(result,202)
            if route.startswith("/api/conversations/") and route.endswith("/regenerate"):
                cid=route.split("/")[3]; conversation=conversations.conversation_detail(STORE,cid)
                if not conversation: return self.json({"error":"conversation not found"},404)
                selection=data.get("provider_id") or conversation.get("provider_id")
                model=data.get("model", conversation["model"] if selection == conversation.get("provider_id") else "")
                if not isinstance(model, str):
                    return self.json({"error":"model must be a string"},400)
                try:
                    provider=conversations.resolve_provider(STORE,{**conversation,"model":model},selection)
                    result=conversations.start_turn(STORE,conversation,"",provider=provider,regenerate=True)
                except LookupError as error: return self.json({"error":str(error)},404)
                except ValueError as error: return self.json({"error":str(error)},409)
                STORE.write("UPDATE conversations SET provider_id=?, model=?, updated_at=? WHERE id=?",(provider["id"],provider["model"],now(),cid))
                return self.json(result,202)
            if route.startswith("/api/conversations/") and route.endswith("/stop"):
                parts=route.split("/"); cid=parts[3]; mid=parts[5]
                row=STORE.one("SELECT * FROM messages WHERE id=? AND conversation_id=?",(mid,cid))
                if not row: return self.json({"error":"message not found"},404)
                if row["status"] not in conversations.ACTIVE_STATUSES:
                    return self.json({"id":mid,"status":row["status"],"stopped":False,"reason":"message is not active"})
                if not conversations.request_stop(mid):
                    current=STORE.one("SELECT status FROM messages WHERE id=?",(mid,)) or {}
                    return self.json({"id":mid,"status":current.get("status",row["status"]),"stopped":False,
                                      "reason":"no running generation to stop"})
                return self.json({"id":mid,"status":"stopping","stopped":True})
            if route.startswith("/api/conversations/") and route.endswith("/task"):
                cid=route.split("/")[3]; conversation=conversations.conversation_detail(STORE,cid)
                if not conversation: return self.json({"error":"conversation not found"},404)
                pid=data.get("project_id") or conversation.get("project_id")
                project=STORE.one("SELECT * FROM projects WHERE id=?",(pid,))
                if not project: return self.json({"error":"conversation has no project; supply project_id"},400)
                prompt=str(data.get("prompt") or "").strip()
                if not prompt:
                    last=STORE.one("SELECT content FROM messages WHERE conversation_id=? AND role='user' ORDER BY created_at DESC, rowid DESC LIMIT 1",(cid,))
                    prompt=str((last or {}).get("content") or "").strip()
                if not prompt: return self.json({"error":"task prompt is required"},400)
                plan=plan_for(prompt,repository_summary(safe_project_path(project["path"]))); tid=uid(); at=now()
                STORE.write("INSERT INTO tasks VALUES (?,?,?,?,?,?,?)",(tid,project["id"],prompt,"planned",json.dumps(plan),at,at))
                STORE.write("INSERT INTO conversation_tasks VALUES (?,?,?)",(cid,tid,at))
                task_event(tid,"planner","info",f"Task created from conversation {cid}; repository summary completed.")
                task_event(tid,"security","info","File changes still require an approved workspace and an approved round.")
                return self.json({"id":tid,"status":"planned","plan":plan,"conversation_id":cid,"approval_required":True},201)
            if route == "/api/native/attachments":
                if not (network_policy.workstation_mode() and AUTH.enabled and self.client_address[0] == "127.0.0.1"
                        and len(self.headers.get_all("X-Personal-Codex-Native", [])) == 1
                        and native_projects.allowed(self.headers.get("X-Personal-Codex-Native"))):
                    return self.json({"error": "An authenticated native file selection is required"}, 403)
                conversation = "conversation_id" in data
                table, key = attachments.scope_columns(conversation)
                scope_id = data.pop(key, None)

                def check_attachment_scope():
                    if not isinstance(scope_id, str):
                        raise ValueError("Select a conversation or project before attaching files")
                    if conversation:
                        if not STORE.one("SELECT id FROM conversations WHERE id=? AND deleted_at IS NULL", (scope_id,)):
                            raise ValueError("Conversation is unavailable")
                    else:
                        project = STORE.one("SELECT path FROM projects WHERE id=?", (scope_id,))
                        if not project:
                            raise ValueError("Project is unavailable")
                        safe_project_path(project["path"])
                    if STORE.one(f"SELECT COUNT(*) AS count FROM {table} WHERE {key}=?", (scope_id,))["count"] >= 24:
                        raise ValueError("This conversation or project has reached its attachment limit")

                check_attachment_scope()
                name, mechanism, excerpt = attachments.import_selected(data, DATA)
                item = {"id": uid(), "name": name, "mechanism": mechanism, "excerpt": excerpt}
                with STORE.lock:
                    check_attachment_scope()
                    STORE.write(f"INSERT INTO {table} VALUES (?,?,?,?,?,?)",
                                (item["id"], scope_id, name, mechanism, excerpt, now()))
                return self.json(item, 201)
            if route == "/api/native/projects":
                if not (network_policy.workstation_mode() and AUTH.enabled and
                        self.client_address[0] == "127.0.0.1" and
                        len(self.headers.get_all("X-Personal-Codex-Native", [])) == 1 and
                        native_projects.allowed(self.headers.get("X-Personal-Codex-Native"))):
                    return self.json({"error": "An authenticated native Finder selection is required"}, 403)
                require_execution()
                existing = data.pop("existing", False)
                if type(existing) is not bool:
                    raise ValueError("Invalid project selection mode")
                enroll = native_projects.register if existing else native_projects.create
                path, info = enroll(data, data=DATA, source=ROOT)
                project = {"id": uid(), "name": path.name, "path": str(path)}
                with STORE.lock, STORE.conn:
                    previous = STORE.one("SELECT id,name,path FROM projects WHERE path=?", (str(path),))
                    if previous and existing:
                        root = STORE.one("SELECT device,inode FROM native_project_roots WHERE path=?", (str(path),))
                        if root and (root["device"], root["inode"]) != (info.st_dev, info.st_ino):
                            raise ValueError("The registered project has a different directory identity")
                        if not root:
                            STORE.conn.execute("INSERT INTO native_project_roots VALUES (?,?,?)",
                                               (str(path), info.st_dev, info.st_ino))
                        return self.json(previous, 201)
                    STORE.conn.execute("INSERT INTO native_project_roots VALUES (?,?,?)",
                                       (str(path), info.st_dev, info.st_ino))
                    STORE.conn.execute("INSERT INTO projects VALUES (?,?,?,?)",
                                       (project["id"], project["name"], project["path"], now()))
                return self.json(project, 201)
            if route == "/api/projects":
                path=safe_project_path(data.get("path","")); pid=uid(); name=data.get("name") or path.name
                STORE.write("INSERT INTO projects VALUES (?,?,?,?)",(pid,name,str(path),now())); return self.json({"id":pid,"name":name,"path":str(path)},201)
            if route == "/api/tasks":
                project=STORE.one("SELECT * FROM projects WHERE id=?",(data.get("project_id"),))
                if not project: return self.json({"error":"project not found"},404)
                prompt=str(data.get("prompt","")).strip()
                if not prompt: return self.json({"error":"task prompt is required"},400)
                plan=plan_for(prompt, repository_summary(safe_project_path(project["path"]))); tid=uid(); t=now()
                STORE.write("INSERT INTO tasks (id,project_id,prompt,status,plan,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",(tid,project["id"],prompt,"planned",json.dumps(plan),t,t))
                task_event(tid,"planner","info","Repository summary completed; implementation plan created.")
                task_event(tid,"security","info","Secret-named files excluded from task context by default.")
                return self.json({"id":tid,"status":"planned","plan":plan},201)
            if route == "/api/approvals":
                project=STORE.one("SELECT * FROM projects WHERE id=?",(data.get("project_id"),))
                if not project: return self.json({"error":"project not found"},404)
                kind=str(data.get("kind","execute")); detail=str(data.get("detail",""))
                aid=uid(); STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,project["id"],kind,detail,"pending",now())); return self.json({"id":aid,"status":"pending"},201)
            if route == "/api/providers":
                kind=str(data.get("kind","openai-compatible")); endpoint=str(data.get("endpoint","")).strip(); model=str(data.get("model","")).strip(); ref=str(data.get("secret_ref","")).strip()
                config=validate_provider_config(kind,endpoint,model,ref,data.get("cloud_allowed") is True)
                pid=uid(); STORE.write("INSERT INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at) VALUES (?,?,?,?,?,?,?,?)",(pid,kind,endpoint,model,ref,config["cloud_allowed"],1,now()))
                return self.json({"id":pid,"capabilities":provider_capabilities({"id":pid,**config}),"note":"Only an environment-variable reference is stored; no secret value was accepted and no provider was contacted."},201)
            if route.startswith("/api/tasks/") and route.endswith("/workspace-request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                aid=uid(); detail=f"workspace:{tid}"
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],"modify",detail,"pending",now()))
                task_event(tid,"security","info","Workspace creation requires approval.")
                return self.json({"id":aid,"status":"pending","detail":detail},201)
            if route.startswith("/api/tasks/") and route.endswith("/workspace"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,));
                if not task: return self.json({"error":"task not found"},404)
                permitted=approval_permits(task["project_id"],"modify",f"workspace:{tid}")
                if not permitted: return self.json({"error":"approved workspace request required"},403)
                project=STORE.one("SELECT * FROM projects WHERE id=?",(task["project_id"],))
                workspace=create_task_workspace(tid,str(safe_project_path(project["path"])))
                STORE.write("INSERT INTO workspaces VALUES (?,?,?,?,?,?)",(tid,task["project_id"],workspace["path"],workspace["branch"],"ready",now()))
                task_event(tid,"orchestrator","info",f"Isolated workspace created on branch {workspace['branch']}.")
                return self.json(workspace,201)
            if route.startswith("/api/tasks/") and route.endswith("/workspace-release-request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not task or not workspace: return self.json({"error":"ready workspace not found"},404)
                aid=uid(); detail=f"release:{tid}"
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],"critical",detail,"pending",now()))
                task_event(tid,"security","warning","Clean worktree release requires critical-operation approval; branch will be retained.")
                return self.json({"id":aid,"status":"pending","detail":detail},201)
            if route.startswith("/api/tasks/") and route.endswith("/workspace-release"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not task or not workspace: return self.json({"error":"ready workspace not found"},404)
                permitted=approval_permits(task["project_id"],"critical",f"release:{tid}")
                if not permitted: return self.json({"error":"approved workspace release request required"},403)
                project=STORE.one("SELECT * FROM projects WHERE id=?",(task["project_id"],)); release_task_workspace(str(safe_project_path(project["path"])),workspace["path"])
                STORE.write("UPDATE workspaces SET status='released' WHERE task_id=?",(tid,)); task_event(tid,"orchestrator","info",f"Clean workspace released; recovery branch {workspace['branch']} was retained.")
                return self.json({"task_id":tid,"status":"released","branch":workspace["branch"],"branch_preserved":True})
            if route.startswith("/api/tasks/") and route.endswith("/merge-request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='released'",(tid,))
                if not task or not workspace: return self.json({"error":"released workspace not found"},404)
                project=STORE.one("SELECT * FROM projects WHERE id=?",(task["project_id"],)); preview=merge_preview(str(safe_project_path(project["path"])),workspace["branch"])
                if not preview["can_merge"]:
                    task_event(tid, "security", "warning", f"Merge preview reported a conflict for {workspace['branch']} into {preview['target']}: {preview['detail']}")
                    return self.json(preview,409)
                aid=uid(); detail=approval_detail("merge", tid, target=preview["target"], target_oid=preview["target_oid"], branch=workspace["branch"], branch_oid=preview["branch_oid"])
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],"critical",detail,"pending",now()))
                task_event(tid,"security","warning",f"Merge into {preview['target']} requires critical-operation approval.")
                return self.json({"id":aid,"status":"pending",**preview},201)
            if route.startswith("/api/tasks/") and route.endswith("/merge"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='released'",(tid,))
                if not task or not workspace: return self.json({"error":"released workspace not found"},404)
                project=STORE.one("SELECT * FROM projects WHERE id=?",(task["project_id"],)); preview=merge_preview(str(safe_project_path(project["path"])),workspace["branch"])
                detail=approval_detail("merge", tid, target=preview["target"], target_oid=preview["target_oid"], branch=workspace["branch"], branch_oid=preview["branch_oid"])
                permitted=approval_permits(task["project_id"],"critical",detail)
                if not permitted: return self.json({"error":"approved merge request for the current target required"},403)
                merge_recovery_branch(str(safe_project_path(project["path"])),workspace["branch"],preview["target"],preview["branch_oid"],preview["target_oid"])
                STORE.write("UPDATE workspaces SET status='merged' WHERE task_id=?",(tid,)); task_event(tid,"orchestrator","info",f"Recovery branch {workspace['branch']} merged into {preview['target']}; branch retained.")
                return self.json({"task_id":tid,"status":"merged","target":preview["target"],"branch":workspace["branch"],"branch_preserved":True})
            if route.startswith("/api/tasks/") and route.endswith("/branch-delete-request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='merged'",(tid,))
                if not task or not workspace: return self.json({"error":"merged recovery branch not found"},404)
                project=STORE.one("SELECT * FROM projects WHERE id=?",(task["project_id"],)); branch_oid=ref_oid(str(safe_project_path(project["path"])),workspace["branch"])
                aid=uid(); detail=approval_detail("branch-delete", tid, branch=workspace["branch"], branch_oid=branch_oid)
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],"critical",detail,"pending",now()))
                task_event(tid,"security","warning",f"Deleting recovery branch {workspace['branch']} requires critical-operation approval.")
                return self.json({"id":aid,"status":"pending","branch":workspace["branch"]},201)
            if route.startswith("/api/tasks/") and route.endswith("/branch-delete"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='merged'",(tid,))
                if not task or not workspace: return self.json({"error":"merged recovery branch not found"},404)
                project=STORE.one("SELECT * FROM projects WHERE id=?",(task["project_id"],)); branch_oid=ref_oid(str(safe_project_path(project["path"])),workspace["branch"])
                detail=approval_detail("branch-delete", tid, branch=workspace["branch"], branch_oid=branch_oid)
                permitted=approval_permits(task["project_id"],"critical",detail)
                if not permitted: return self.json({"error":"approved recovery-branch deletion request required"},403)
                delete_merged_branch(str(safe_project_path(project["path"])),workspace["branch"],branch_oid)
                STORE.write("UPDATE workspaces SET status='complete' WHERE task_id=?",(tid,)); task_event(tid,"orchestrator","info","Merged recovery branch deleted after critical approval.")
                return self.json({"task_id":tid,"status":"complete","branch_deleted":True})
            if route.startswith("/api/tasks/") and route.endswith("/agent/round/request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace: return self.json({"error":"ready task workspace required"},403)
                if task["status"]=="completed": return self.json({"error":"task is completed"},409)
                provider=provider_row(data.get("provider_id"))
                if not provider: return self.json({"error":"provider not found"},404)
                if not provider["enabled"]: return self.json({"error":"provider is disabled"},400)
                limits=round_limits(tid); number=limits["next_round"]
                rounds=decoded_rounds(tid)
                changed=[path for entry in rounds for path in ((entry.get("test_result") or {}).get("changed_files") or [])]
                failed=[name for entry in rounds for name in ((entry.get("test_result") or {}).get("failed_tests") or [])]
                selection=context.select(safe_workspace_path(workspace), str(task["prompt"]), str(data.get("prompt") or ""),
                                         changed_files=changed, failed_tests=failed, max_bytes=MAX_CONTEXT_BYTES)
                memory=memory_lines(task["project_id"], str(task["prompt"]), [snippet["path"] for snippet in selection["files"]])
                context_text=context.prompt_block(selection, memory)
                prompt=validate_provider_prompt(build_round_prompt(task,workspace,str(data.get("prompt") or ""),rounds,context_text))
                budget=budget_error(tid, prompt_bytes=len(prompt.encode("utf-8")))
                if budget:
                    if task["status"] not in {"budget-exhausted", "cancelled"}:
                        STORE.write("UPDATE tasks SET status='budget-exhausted', updated_at=? WHERE id=?",(now(),tid))
                    task_event(tid,"security","warning",f"Round {number} refused before any provider call: {budget}")
                    return self.json({"error":budget,"budget":budget_state(tid),"limits":limits},409)
                kind=provider_approval_kind(provider); detail=round_invocation_detail(tid,provider,prompt,number); aid=uid()
                if task["status"] == "cancelled":
                    with STORE.lock, STORE.conn:
                        if STORE.one("SELECT 1 FROM rounds WHERE task_id=? AND status='executing'", (tid,)):
                            return self.json({"error": "Wait for the cancelled round to stop"}, 409)
                        resumed = STORE.conn.execute("UPDATE tasks SET status='needs-another-round',updated_at=? "
                                                     "WHERE id=? AND status='cancelled'", (now(), tid))
                        if resumed.rowcount != 1:
                            return self.json({"error": "Task status changed; refresh before requesting a round"}, 409)
                        for approval in STORE.rows("SELECT id,detail FROM approvals WHERE project_id=? AND status IN ('approved','pending')",
                                                   (task["project_id"],)):
                            if approval_belongs_to_task(approval["detail"], tid):
                                STORE.conn.execute("UPDATE approvals SET status='revoked' WHERE id=?", (approval["id"],))
                        STORE.conn.execute("DELETE FROM cancellations WHERE task_id=?", (tid,))
                    task_event(tid,"orchestrator","info","Fresh round requested after cancellation. Previous approvals were revoked.")
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],kind,detail,"pending",now()))
                prompt_sha=json.loads(detail)["refs"]["prompt_sha256"]
                context_id=uid()
                STORE.write("INSERT INTO contexts VALUES (?,?,?,?,?,?,?,?,?)",(context_id,tid,None,number,selection["digest"],len(context_text.encode("utf-8")),json.dumps([{key: snippet[key] for key in ("path","reason","start_line","end_line","sha256")} for snippet in selection["files"]]),prompt,now()))
                add_usage(tid, prompt_bytes=len(prompt.encode("utf-8")), context_bytes=len(context_text.encode("utf-8")))
                task_event(tid,"security","warning",f"Round {number} provider request on {provider['model']} requires {kind} approval.")
                task_event(tid,"planner","info",f"Round {number} selected {len(selection['files'])} context file(s), {len(context_text.encode('utf-8'))} bytes, digest {selection['digest'][:12]}.")
                return self.json({"round":number,"approval_id":aid,"status":"pending","kind":kind,"provider_id":provider["id"],"prompt_sha256":prompt_sha,"limits":limits,"budget":budget_state(tid),"context":{"id":context_id,"digest":selection["digest"],"bytes":len(context_text.encode("utf-8")),"files":[{"path":snippet["path"],"reason":snippet["reason"],"lines":f"{snippet['start_line']}-{snippet['end_line']}"} for snippet in selection["files"]]}},201)
            if route.startswith("/api/tasks/") and route.endswith("/agent/round/plan"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace: return self.json({"error":"ready task workspace required"},403)
                if task["status"] in {"completed","cancelled"}: return self.json({"error":f"task is {task['status']}"},409)
                provider=provider_row(data.get("provider_id"))
                if not provider: return self.json({"error":"provider not found"},404)
                if not provider["enabled"]: return self.json({"error":"provider is disabled"},400)
                limits=round_limits(tid); number=limits["next_round"]
                context_row=STORE.one("SELECT * FROM contexts WHERE task_id=? AND round_number=? AND round_id IS NULL ORDER BY created_at DESC, rowid DESC LIMIT 1",(tid,number))
                if not context_row: return self.json({"error":f"request round {number} approval again; its approved prompt was not found"},409)
                prompt=validate_provider_prompt(context_row["prompt"] or "")
                kind=provider_approval_kind(provider); detail=round_invocation_detail(tid,provider,prompt,number)
                # One approval authorizes one invocation; a spent approval must be requested again.
                if not spend_approval(task["project_id"],kind,detail): return self.json({"error":f"approved {kind} request for this exact round {number} prompt required, and one approval covers one invocation"},403)
                budget=budget_error(tid)
                if budget: return self.json({"error":budget,"budget":budget_state(tid),"limits":limits},409)
                started=time.time()
                transport=round_transport(provider, stop_check=lambda: STOPPING.is_set() or cancellation_row(tid) is not None)
                result=invoke_provider(provider,prompt,transport)
                # Redaction is for display and storage only. Parsing the redacted text would
                # rewrite the work: a patch whose new text contains "token=value" would be
                # reviewed and executed as "token=[REDACTED]".
                raw=result["text"]; display=redacted(raw)
                record_latency(provider["id"],started)
                add_usage(tid, response_bytes=len(raw.encode("utf-8")), invocations=1)
                prompt_sha=json.loads(detail)["refs"]["prompt_sha256"]; iid=uid()
                repeated=STORE.one("SELECT id FROM invocations WHERE task_id=? AND response=? LIMIT 1",(tid,display))
                if repeated:
                    task_event(tid,"security","warning",f"Round {number} repeated an identical provider response; it was refused.")
                    return self.json({"error":"provider repeated an identical response; request a genuinely different next step","round":number},409)
                STORE.write("INSERT INTO invocations VALUES (?,?,?,?,?,?)",(iid,tid,provider["id"],prompt_sha,display,now()))
                if STOPPING.is_set() or cancellation_row(tid):
                    task_event(tid,"security","warning","Provider response arrived after cancellation; no proposal was published.")
                    return self.json({"error":"task was cancelled during planning; its response was retained but cannot execute"},409)
                parsed=tools.parse_round_proposal(raw)
                if parsed["status"]=="continue":
                    operations=tools.bind_hashes(safe_workspace_path(workspace), parsed["operations"])
                    digest=tools.proposal_digest(tid, workspace["branch"], operations)
                    if STORE.one("SELECT id FROM rounds WHERE task_id=? AND proposal_digest=? AND status!='cancelled'",(tid,digest)):
                        task_event(tid,"security","warning",f"Round {number} repeated an already-seen proposal; it was refused.")
                        return self.json({"error":"identical proposal already reviewed for this task; request a genuinely different change","digest":digest},409)
                    proposal_id=uid(); proposal_approval=uid()
                    STORE.write("INSERT INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?)",(proposal_id,tid,workspace["branch"],workspace["path"],parsed["summary"],json.dumps(operations),digest,"pending",None,now()))
                    STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(proposal_approval,task["project_id"],"modify",round_proposal_detail(tid,number,workspace,digest,prompt_sha),"pending",now()))
                    rid=insert_round(tid,number,provider,prompt_sha,"awaiting-approval",parsed["summary"],proposal_id,digest,proposal_approval,operations)
                    link_context(tid,number,rid)
                    STORE.write("UPDATE tasks SET status='iterating', updated_at=? WHERE id=?",(now(),tid))
                    task_event(tid,"planner","info",f"Round {number} proposes {len(operations)} operation(s); digest {digest[:12]}.")
                    task_event(tid,"security","warning",f"Round {number} changes require approval of this exact proposal digest.")
                    return self.json({"round_id":rid,"round":number,"status":"awaiting-approval","proposal_id":proposal_id,"digest":digest,"summary":parsed["summary"],"operations":operations,"approval_id":proposal_approval,"invocation_id":iid,"limits":limits},201)
                rounds=decoded_rounds(tid)
                if parsed["status"]=="complete":
                    proven,reason=tools.completion_evidence(rounds)
                    if not proven:
                        rid=insert_round(tid,number,provider,prompt_sha,"rejected-completion",parsed["summary"],error=reason)
                        link_context(tid,number,rid)
                        task_event(tid,"reviewer","warning",f"Round {number} claimed completion without evidence: {reason}.")
                        return self.json({"error":f"completion rejected: {reason}","round_id":rid,"round":number,"status":"rejected-completion","limits":round_limits(tid)},409)
                    rid=insert_round(tid,number,provider,prompt_sha,"complete",parsed["summary"])
                    link_context(tid,number,rid)
                    STORE.write("UPDATE tasks SET status='completed', updated_at=? WHERE id=?",(now(),tid))
                    auto_summary_proposal(task)
                    task_event(tid,"reviewer","info",f"Round {number} completed the task with verified evidence: {reason}.")
                    return self.json({"round_id":rid,"round":number,"status":"complete","summary":parsed["summary"],"evidence":reason,"report":task_report(tid)},201)
                rid=insert_round(tid,number,provider,prompt_sha,parsed["status"],parsed["summary"])
                link_context(tid,number,rid)
                STORE.write("UPDATE tasks SET status=?, updated_at=? WHERE id=?",(parsed["status"],now(),tid))
                task_event(tid,"orchestrator","warning",f"Round {number} is {parsed['status']}: {parsed['summary'][:300]}")
                return self.json({"round_id":rid,"round":number,"status":parsed["status"],"summary":parsed["summary"],"limits":round_limits(tid)},201)
            if route.startswith("/api/tasks/") and route.endswith("/agent/round/discard"):
                tid = route.split("/")[3]
                if not isinstance(data.get("proposal_id"), str):
                    return self.json({"error": "Supply the exact proposal ID"}, 400)
                with STORE.lock, STORE.conn:
                    round_row = STORE.one("SELECT r.id,r.round_number,r.proposal_id,r.approval_id FROM rounds r "
                                          "JOIN proposals p ON p.id=r.proposal_id AND p.task_id=r.task_id "
                                          "WHERE r.task_id=? AND p.id=? AND r.status='awaiting-approval' AND p.status='pending'",
                                          (tid, data["proposal_id"]))
                    if not round_row:
                        return self.json({"error": "That proposal is no longer awaiting review"}, 409)
                    STORE.conn.execute("UPDATE rounds SET status='discarded',updated_at=? WHERE id=?", (now(), round_row["id"]))
                    STORE.conn.execute("UPDATE proposals SET status='discarded' WHERE id=?", (round_row["proposal_id"],))
                    STORE.conn.execute("UPDATE approvals SET status='revoked' WHERE id=? AND status IN ('approved','pending')",
                                       (round_row["approval_id"],))
                    STORE.conn.execute("UPDATE tasks SET status='needs-another-round',updated_at=? WHERE id=? AND status='iterating'",
                                       (now(), tid))
                task_event(tid, "reviewer", "info", f"Round {round_row['round_number']} was discarded without execution.")
                return self.json({"status": "discarded", "round_id": round_row["id"]})
            if route.startswith("/api/tasks/") and route.endswith("/agent/round/execute"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                round_row=STORE.one("SELECT * FROM rounds WHERE task_id=? AND status='awaiting-approval' ORDER BY round_number DESC LIMIT 1",(tid,))
                if not round_row: return self.json({"error":"no round awaiting approval"},404)
                if "proposal_id" in data and data["proposal_id"] != round_row["proposal_id"]:
                    return self.json({"error":"The reviewed proposal changed. Refresh and review the current proposal."},409)
                proposal=STORE.one("SELECT * FROM proposals WHERE id=? AND status='pending'",(round_row["proposal_id"],))
                if not proposal: return self.json({"error":"round proposal is not pending"},409)
                operations=json.loads(proposal["operations"]); digest=tools.proposal_digest(tid, proposal["workspace_branch"], operations)
                if digest != proposal["digest"] or digest != round_row["proposal_digest"]:
                    return self.json({"error":"Stored proposal was modified after review; request a new round"},409)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace or workspace["branch"] != proposal["workspace_branch"] or workspace["path"] != proposal["workspace_path"]:
                    return self.json({"error":"Workspace changed since approval; request a new round"},409)
                detail=round_proposal_detail(tid, round_row["round_number"], workspace, digest, round_row["prompt_sha256"])
                permitted=approval_permits(task["project_id"],"modify",detail)
                if not permitted: return self.json({"error":"approved round proposal for this exact digest and workspace required"},403)
                pending_cancel=cancellation_row(tid)
                if pending_cancel and pending_cancel["round_id"]==round_row["id"]:
                    STORE.write("UPDATE rounds SET status='cancelled', error=?, updated_at=? WHERE id=? AND status='awaiting-approval'",("cancelled before execution started",now(),round_row["id"]))
                    STORE.write("UPDATE proposals SET status='cancelled' WHERE id=? AND status='pending'",(proposal["id"],))
                    task_event(tid,"orchestrator","warning",f"Round {round_row['round_number']} was cancelled before it started; nothing ran.")
                    return self.json({"round_id":round_row["id"],"round":round_row["round_number"],"status":"cancelled","ok":False,"results":[],"task_status":"cancelled","ledger":round_ledger(round_row["id"])},409)
                claimed=STORE.claim_execution(proposal["id"],round_row["id"],permitted["id"])
                if claimed=="approval":
                    return self.json({"error":"Proposal approval is no longer valid"},403)
                if claimed!="ok":
                    return self.json({"error":"Proposal is already being executed" if claimed=="proposal" else "Round is already being executed"},409)
                op_ids={}
                def on_event(kind,index,operation,result):
                    """Persist each operation before and after it runs, so a crash leaves a real ledger."""
                    if kind=="start":
                        op_ids[index]=record_operation(tid,round_row,index,operation,"running")
                        return
                    op_id=op_ids.get(index) or record_operation(tid,round_row,index,operation,"running")
                    record_operation(tid,round_row,index,operation,(result or {}).get("status","error"),result,op_id)
                def stop_check():
                    row=cancellation_row(tid)
                    return bool(row and row["round_id"] in (None,round_row["id"]))
                outcome=tools.execute_operations(safe_workspace_path(workspace), operations, runner=lambda command,timeout: execute_in_workspace(workspace["path"],command,timeout,stop_check=stop_check), stop_check=stop_check, on_event=on_event)
                feedback=tools.round_feedback(safe_workspace_path(workspace), operations, outcome["operations"], redact=redacted)
                add_usage(tid, test_output_bytes=len(str(feedback.get("test_output") or "").encode("utf-8")))
                hard_failures=[r for r in outcome["operations"] if r["status"]=="error" and r["tool"]!="run_tests"]
                cancel_row=cancellation_row(tid)
                was_cancelled=bool(outcome.get("cancelled") or (cancel_row and cancel_row["round_id"]==round_row["id"]))
                cancelled_index=next((r["index"] for r in outcome["operations"] if r["status"]=="cancelled"),None)
                if was_cancelled:
                    final="cancelled"; error=f"cancelled before operation {cancelled_index+1}" if cancelled_index is not None else "cancelled"
                    feedback["cancelled"]=True
                    feedback["cancelled_at_index"]=cancelled_index
                    STORE.write("UPDATE proposals SET status='cancelled', results=? WHERE id=?",(json.dumps(outcome["operations"]),proposal["id"]))
                elif hard_failures:
                    final="failed"; error="; ".join(feedback["errors"])[:400] or "operation failed"
                elif feedback["tests_ran"] and feedback["test_exit_code"]==0 and outcome["ok"]:
                    final="passed"; error=None
                else:
                    final="failed-checks"; error="round ran no passing test command" if not feedback["tests_ran"] else f"test command exited {feedback['test_exit_code']}"
                if not was_cancelled:
                    STORE.write("UPDATE proposals SET status=?, results=? WHERE id=?",("executed" if outcome["ok"] else "failed",json.dumps(outcome["operations"]),proposal["id"]))
                STORE.write("UPDATE rounds SET status=?, results=?, test_result=?, error=?, updated_at=? WHERE id=?",(final,json.dumps(outcome["operations"]),json.dumps(feedback),error,now(),round_row["id"]))
                limits=round_limits(tid)
                if final=="cancelled":
                    task_status="cancelled"
                elif final=="passed":
                    task_status="ready-to-complete"
                else:
                    task_status="needs-another-round" if limits["remaining"]>0 else "exhausted"
                STORE.write("UPDATE tasks SET status=?, updated_at=? WHERE id=?",(task_status,now(),tid))
                for entry in outcome["operations"]:
                    task_event(tid,"executor","info" if entry["status"]=="ok" else "warning",f"Round {round_row['round_number']} tool {entry['tool']} #{entry['index']+1}: {entry['status']}{(' — '+entry['error']) if entry.get('error') else ''}.")
                if was_cancelled:
                    task_event(tid,"orchestrator","warning",f"Round {round_row['round_number']} stopped by cancellation; completed operations were preserved and the rest were not started.")
                task_event(tid,"testing","info" if final=="passed" else "warning",f"Round {round_row['round_number']} {final}.")
                return self.json({"round_id":round_row["id"],"round":round_row["round_number"],"status":final,"ok":outcome["ok"],"cancelled":was_cancelled,"results":outcome["operations"],"feedback":feedback,"task_status":task_status,"limits":limits,"ledger":round_ledger(round_row["id"]),"budget":budget_state(tid)})
            if route.startswith("/api/tasks/") and route.endswith("/agent/round/cancel"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                active=STORE.one("SELECT * FROM rounds WHERE task_id=? AND status IN ('awaiting-approval','executing') ORDER BY round_number DESC LIMIT 1",(tid,))
                if not active: return self.json({"error":"no active round to cancel"},404)
                result=cancel_task(tid, str(data.get("reason") or "round cancelled by user"))
                return self.json({**result,"status":"cancelled"})
            if route.startswith("/api/tasks/") and route.endswith("/cancel"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                # Cancelling a delivered task would overwrite the only durable record that it was delivered.
                if task["status"] in ("completed","complete"):
                    return self.json({"error":f"a {task['status']} task cannot be cancelled; the delivered work stands"},409)
                if task["status"]=="cancelled":
                    return self.json({"error":"this task is already cancelled"},409)
                return self.json(cancel_task(tid, str(data.get("reason") or "task cancelled by user")),202)
            if route.startswith("/api/tasks/") and route.endswith("/agent/budget/reset"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                if data.get("confirm") is not True: return self.json({"error":"budget reset must be confirmed explicitly with {\"confirm\": true}"},400)
                return self.json({"task_id":tid,"budget":reset_budget(tid),"limits":round_limits(tid)})
            if route.startswith("/api/tasks/") and route.endswith("/agent/request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace: return self.json({"error":"ready task workspace required"},403)
                provider=provider_row(data.get("provider_id"))
                if not provider: return self.json({"error":"provider not found"},404)
                if not provider["enabled"]: return self.json({"error":"provider is disabled"},400)
                prompt=validate_provider_prompt(build_agent_prompt(task, workspace, str(data.get("prompt") or "")))
                kind=provider_approval_kind(provider); detail=provider_invocation_detail(tid,provider,prompt); aid=uid()
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],kind,detail,"pending",now()))
                task_event(tid,"security","warning",f"Agent proposal generation on {provider['model']} requires {kind} approval.")
                return self.json({"approval_id":aid,"status":"pending","kind":kind,"provider_id":provider["id"],"cloud_allowed":bool(provider["cloud_allowed"]),"detail":json.loads(detail)},201)
            if route.startswith("/api/tasks/") and route.endswith("/agent/plan"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace: return self.json({"error":"ready task workspace required"},403)
                provider=provider_row(data.get("provider_id"))
                if not provider: return self.json({"error":"provider not found"},404)
                if not provider["enabled"]: return self.json({"error":"provider is disabled"},400)
                prompt=validate_provider_prompt(build_agent_prompt(task, workspace, str(data.get("prompt") or "")))
                kind=provider_approval_kind(provider); detail=provider_invocation_detail(tid,provider,prompt)
                if not spend_approval(task["project_id"],kind,detail): return self.json({"error":f"approved {kind} request for this exact workspace, provider, and prompt required, and one approval covers one invocation"},403)
                started=time.time(); result=invoke_provider(provider,prompt,active_provider_transport(provider)); record_latency(provider["id"],started)
                # Store and show the redacted form; parse the bytes the model actually produced.
                raw=result["text"]; display=redacted(raw)
                digest_prompt=json.loads(detail)["refs"]["prompt_sha256"]; iid=uid()
                STORE.write("INSERT INTO invocations VALUES (?,?,?,?,?,?)",(iid,tid,provider["id"],digest_prompt,display,now()))
                parsed=tools.parse_proposal(raw)
                operations=tools.bind_hashes(safe_workspace_path(workspace), parsed["operations"])
                digest=tools.proposal_digest(tid, workspace["branch"], operations); proposal_id=uid()
                STORE.write("INSERT INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?)",(proposal_id,tid,workspace["branch"],workspace["path"],parsed["summary"],json.dumps(operations),digest,"pending",None,now()))
                approval_detail_value=approval_detail("agent-proposal", tid, workspace=workspace["branch"], workspace_path=workspace["path"], proposal=digest)
                approval_id=uid(); STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(approval_id,task["project_id"],"modify",approval_detail_value,"pending",now()))
                task_event(tid,"planner","info",f"Agent proposal contains {len(operations)} operation(s); summary digest {digest[:12]}.")
                task_event(tid,"security","warning","Proposed file modifications and test commands require explicit approval before they run.")
                return self.json({"proposal_id":proposal_id,"digest":digest,"summary":parsed["summary"],"operations":operations,"approval_id":approval_id,"invocation_id":iid},201)
            if route.startswith("/api/tasks/") and route.endswith("/agent/execute"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                proposal=STORE.one("SELECT * FROM proposals WHERE task_id=? AND status='pending' ORDER BY created_at DESC LIMIT 1",(tid,))
                if not proposal: return self.json({"error":"pending agent proposal not found"},404)
                operations=json.loads(proposal["operations"]); digest=tools.proposal_digest(tid, proposal["workspace_branch"], operations)
                if digest != proposal["digest"]: return self.json({"error":"Stored proposal was modified after review; request a new proposal"},409)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace or workspace["branch"] != proposal["workspace_branch"] or workspace["path"] != proposal["workspace_path"]:
                    return self.json({"error":"Workspace changed since approval; request a new proposal"},409)
                detail=approval_detail("agent-proposal", tid, workspace=proposal["workspace_branch"], workspace_path=proposal["workspace_path"], proposal=digest)
                permitted=approval_permits(task["project_id"],"modify",detail)
                if not permitted: return self.json({"error":"approved agent proposal for this exact workspace and digest required"},403)
                if STORE.claim_execution(proposal["id"])!="ok": return self.json({"error":"Proposal is already being executed"},409)
                def stop_check():
                    return STOPPING.is_set() or bool(cancellation_row(tid))
                outcome=tools.execute_operations(safe_workspace_path(workspace), operations,
                    runner=lambda command,timeout: execute_in_workspace(workspace["path"],command,timeout,stop_check=stop_check),
                    stop_check=stop_check)
                final="cancelled" if outcome["cancelled"] else "executed" if outcome["ok"] else "failed"
                STORE.write("UPDATE proposals SET status=?, results=? WHERE id=?",(final,json.dumps(outcome["operations"]),proposal["id"]))
                for entry in outcome["operations"]:
                    task_event(tid,"executor","info" if entry["status"]=="ok" else "warning",f"Tool {entry['tool']} #{entry['index']+1}: {entry['status']}{(' — '+entry['error']) if entry.get('error') else ''}.")
                return self.json({"proposal_id":proposal["id"],"status":final,"ok":outcome["ok"],"cancelled":outcome["cancelled"],"results":outcome["operations"]})
            if route.startswith("/api/tasks/") and route.endswith("/provider-request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                provider=STORE.one("SELECT id,kind,endpoint,model,cloud_allowed,enabled FROM providers WHERE id=?",(data.get("provider_id"),))
                if not provider: return self.json({"error":"provider not found"},404)
                if not provider["enabled"]: return self.json({"error":"provider is disabled"},400)
                prompt=validate_provider_prompt(data.get("prompt"))
                kind=provider_approval_kind(provider); detail=provider_invocation_detail(tid,provider,prompt); aid=uid()
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],kind,detail,"pending",now()))
                transmission="cloud transmission" if provider["cloud_allowed"] else "loopback invocation"
                task_event(tid,"security","warning",f"Approved {transmission} on model {provider['model']} requires {kind} approval; prompt stays local until then.")
                return self.json({"id":aid,"status":"pending","kind":kind,"cloud_allowed":bool(provider["cloud_allowed"]),"detail":json.loads(detail)},201)
            if route.startswith("/api/tasks/") and route.endswith("/invoke"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,))
                if not task: return self.json({"error":"task not found"},404)
                provider=STORE.one("SELECT id,kind,endpoint,model,cloud_allowed,enabled,secret_ref FROM providers WHERE id=?",(data.get("provider_id"),))
                if not provider: return self.json({"error":"provider not found"},404)
                if not provider["enabled"]: return self.json({"error":"provider is disabled"},400)
                prompt=validate_provider_prompt(data.get("prompt")); kind=provider_approval_kind(provider)
                detail=provider_invocation_detail(tid,provider,prompt)
                if not spend_approval(task["project_id"],kind,detail): return self.json({"error":f"approved {kind} request for this exact provider, endpoint, model, and prompt required, and one approval covers one invocation"},403)
                started=time.time(); result=invoke_provider(provider,prompt,active_provider_transport(provider)); result["text"]=redacted(result["text"]); record_latency(provider["id"],started)
                digest=json.loads(detail)["refs"]["prompt_sha256"]; iid=uid()
                STORE.write("INSERT INTO invocations VALUES (?,?,?,?,?,?)",(iid,tid,provider["id"],digest,result["text"],now()))
                transmission="cloud" if provider["cloud_allowed"] else "loopback"
                task_event(tid,"provider","info",f"Approved {transmission} provider invocation completed on model {provider['model']} for prompt sha256 {digest[:12]}.")
                return self.json({"id":iid,"task_id":tid,"provider_id":provider["id"],"model":result["model"],"text":result["text"],"prompt_sha256":digest,"cloud_allowed":bool(provider["cloud_allowed"])})
            if route.startswith("/api/tasks/") and route.endswith("/execution-request"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); command=str(data.get("command","")).strip()
                if not task: return self.json({"error":"task not found"},404)
                parse_command(command); aid=uid(); detail=f"execute:{tid}:{command}"
                STORE.write("INSERT INTO approvals (id,project_id,kind,detail,status,created_at) VALUES (?,?,?,?,?,?)",(aid,task["project_id"],"execute",detail,"pending",now()))
                return self.json({"id":aid,"status":"pending","detail":detail},201)
            if route.startswith("/api/tasks/") and route.endswith("/execute"):
                tid=route.split("/")[3]; task=STORE.one("SELECT * FROM tasks WHERE id=?",(tid,)); command=str(data.get("command","")).strip()
                if not task: return self.json({"error":"task not found"},404)
                workspace=STORE.one("SELECT * FROM workspaces WHERE task_id=? AND status='ready'",(tid,))
                if not workspace: return self.json({"error":"ready task workspace required"},403)
                if not spend_approval(task["project_id"],"execute",f"execute:{tid}:{command}"): return self.json({"error":"approved exact command request required, and one approval covers one run"},403)
                result=execute_in_workspace(workspace["path"],command,data.get("timeout",120),stop_check=lambda: STOPPING.is_set() or bool(cancellation_row(tid))); eid=uid()
                STORE.write("INSERT INTO executions VALUES (?,?,?,?,?,?)",(eid,tid,json.dumps(result["argv"]),result["exit_code"],result["output"],now()))
                task_event(tid,"executor","info",f"Approved command completed with exit code {result['exit_code']}.")
                return self.json({"id":eid,**result})
            return self.json({"error":"not found"},404)
        except ExecutionDisabledError as error:return self.json({"error":str(error)},403)
        except (ValueError, sqlite3.IntegrityError) as e: return self.json({"error":str(e)},400)
        except json.JSONDecodeError: return self.json({"error":"invalid JSON"},400)
        except sqlite3.ProgrammingError:return self.json({"error":"Invalid request field types"},400)
        except (OSError,sqlite3.Error,subprocess.SubprocessError):return self.json({"error":"Local operation unavailable"},503)
    def do_DELETE(self):
        try:
            return self.delete_route()
        except (ValueError,sqlite3.ProgrammingError):return self.json({"error":"Invalid request or disabled operation"},400)
        except (OSError,sqlite3.Error,subprocess.SubprocessError):return self.json({"error":"Local operation unavailable"},503)
        except (KeyError,IndexError,TypeError,AttributeError) as error:
            print(f"[personal-codex] request failed ({type(error).__name__}); details withheld",file=sys.stderr)
            return self.json({"error":"Request failed; details withheld"},500)
    def delete_route(self):
        route=self.route()
        if route == "/api/session":
            AUTH.logout(self.headers)
            self.send_response(200); self.send_header("Set-Cookie",f"{security.COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
            self.security_headers(api=True); self.end_headers(); self.wfile.write(b'{"authenticated":false}'); return
        attachment = re.fullmatch(r"/api/conversations/([a-f0-9-]{36})/attachments/([a-f0-9-]{36})", route)
        if attachment and network_policy.workstation_mode() and AUTH.enabled:
            with STORE.lock, STORE.conn:
                removed = STORE.conn.execute(
                    "DELETE FROM conversation_attachments WHERE conversation_id=? AND id=? "
                    "AND EXISTS (SELECT 1 FROM conversations WHERE id=? AND deleted_at IS NULL)",
                    (attachment[1], attachment[2], attachment[1])).rowcount
            return self.json({"removed": True}) if removed else self.json({"error": "Attachment unavailable"}, 404)
        if route.startswith("/api/conversations/") and len(route.split("/"))==4:
            result=conversations.delete_conversation(STORE,route.split("/")[3])
            return self.json(result) if result else self.json({"error":"conversation not found"},404)
        return self.json({"error":"not found"},404)
    def do_PATCH(self):
        route=self.route()
        try: data=self.body()
        except ValueError as error: return self.json({"error":str(error)},400)
        if route.startswith("/api/conversations/") and len(route.split("/"))==4:
            cid=route.split("/")[3]
            try: row=conversations.update_conversation(STORE,cid,data)
            except LookupError as error: return self.json({"error":str(error)},404)
            except ValueError as error: return self.json({"error":str(error)},400)
            except json.JSONDecodeError: return self.json({"error":"invalid JSON"},400)
            except TypeError as error: return self.json({"error":"Invalid request field types"},400)
            return self.json(row) if row else self.json({"error":"conversation not found"},404)
        if route.startswith("/api/approvals/"):
            aid=route.split("/")[3]; status=data.get("status")
            if status not in {"approved","rejected"}: return self.json({"error":"status must be approved or rejected"},400)
            approval=STORE.one("SELECT * FROM approvals WHERE id=?",(aid,))
            if not approval: return self.json({"error":"approval not found"},404)
            if approval["status"] != "pending": return self.json({"error":"approval has already been decided"},409)
            if not STORE.decide_approval(aid,status): return self.json({"error":"approval has already been decided"},409)
            return self.json({"id":aid,"status":status})
        return self.json({"error":"not found"},404)

def main():
    global STORE,JARVIS_AUTO
    import ssl
    host=os.getenv("PERSONAL_CODEX_HOST","127.0.0.1"); port=int(os.getenv("PERSONAL_CODEX_PORT","8787"))
    cert=os.getenv("PERSONAL_CODEX_TLS_CERT", ""); key=os.getenv("PERSONAL_CODEX_TLS_KEY", "")
    if bool(cert) != bool(key): raise ValueError("TLS requires both certificate and private key")
    security.private_bind(host, AUTH.enabled, bool(cert and key))
    if WORKER_AUTH.enabled and (not AUTH.enabled or WORKER_AUTH.digest == AUTH.digest):
        raise ValueError("Worker authentication requires a distinct configured owner credential")
    origin=os.getenv("PERSONAL_CODEX_PUBLIC_ORIGIN", "")
    security.validate_proxy_config(host, AUTH.enabled, bool(cert and key), origin)
    mode=os.getenv("PERSONAL_CODEX_EXECUTION_MODE","development")
    if mode not in {"development","disabled"}:raise ValueError("Invalid execution mode")
    if (DATA/'RECOVERY_LOCKED.json').exists():
        if mode!='disabled':raise ValueError('Restored data requires disabled execution until reviewed recovery acceptance')
        if not (DATA/'RECOVERY_COMPLETE.json').is_file():raise ValueError('Incomplete recovery cannot start a backend')
    if origin and (mode!='disabled' or not os.getenv("PERSONAL_CODEX_PROJECT_ROOTS")):
        raise ValueError("Private Serve deployment requires disabled command execution and explicit repository roots")
    if origin and not maintenance.enforce_enabled():raise ValueError('Private Serve deployment requires fail-closed storage admission')
    tls=None
    if cert:
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.minimum_version=ssl.TLSVersion.TLSv1_2;tls.load_cert_chain(cert,key)
    network_policy.configure(host,mode,production=bool(origin))
    offline = network_policy.workstation_mode()
    if offline:
        if not AUTH.enabled or WORKER_AUTH.enabled or tls or origin:
            raise ValueError("Offline mode requires owner authentication and direct HTTP loopback without a worker")
        network_policy.offline_models()
    with runtime.InstanceLock(DATA):
        maintenance.admit_writes(DATA)
        if isinstance(STORE,LazyStore):STORE=Store()
        if offline:
            seed_offline_providers()
        STOPPING.clear()
        http=runtime.ControlServer((host,port),App,tls_context=tls)
        JARVIS_AUTO=jarvis.AutoConnection(saved_jarvis_connection,register_jarvis_models,STOPPING) if network_policy.inference_policy()=='private-hybrid' else None
        if JARVIS_AUTO:JARVIS_AUTO.start()
        def stop(*_):
            if STOPPING.is_set():return
            STOPPING.set();conversations.stop_all()
            STORE.write("UPDATE inference_jobs SET status='interrupted',prompt='',error=? WHERE status IN ('queued','running')",
                        ('Service stopped; request a fresh invocation',))
            threading.Thread(target=http.shutdown,name='http-stop',daemon=True).start()
        previous={}
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT,signal.SIGTERM):previous[sig]=signal.signal(sig,stop)
        print(f"Personal Codex control plane: {'https' if cert else 'http'}://{host}:{http.server_port}",flush=True)
        try:http.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:stop()
        finally:
            stop();http.server_close()
            drained=http.drain()
            chat_drained=conversations.drain(5)
            peer_drained=JARVIS_AUTO.close() if JARVIS_AUTO else True
            agent_drained=project_agent.stop_all()
            dependencies_drained = _DEPENDENCIES.close() if _DEPENDENCIES is not None else True
            previews_drained = _PREVIEWS.close() if _PREVIEWS is not None else True
            if drained and chat_drained and peer_drained and agent_drained and dependencies_drained and previews_drained:STORE.close()
            else:print('Some requests interrupted; startup recovery will reconcile them',file=sys.stderr)
            for sig,handler in previous.items():signal.signal(sig,handler)

if __name__ == "__main__":
    main()
