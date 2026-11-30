"""Conversation persistence and genuine streamed assistant output.

Provider replies come from a deterministic injected transport, so no model is required and no
vendor endpoint is contacted. The HTTP tests exercise the real control plane on a loopback
listener -- SSE token delivery, resumption and stop -- and one test deliberately points
provider discovery at a refused loopback port to prove it fails closed.
"""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import app.server as server
from app import conversations, providers


def streaming_transport(pieces=("Hello", " world"), delay=0.0):
    """Fake adapter that leaks deltas through on_text exactly like a real streaming adapter."""
    def transport(request):
        request["on_text"]("")  # empty deltas must be ignored, not stored
        for piece in pieces:
            if delay:
                time.sleep(delay)
            if request["stop_check"]():
                raise providers.ProviderTransportError("provider stream cancelled before completion")
            request["on_text"](piece)
        return {"text": "".join(pieces), "model": request.get("model"), "streamed": True}
    return transport


def unreachable_loopback_endpoint():
    """A loopback endpoint that is deterministic rather than environmental.

    The port is bound but never listened on, so a connection attempt is refused
    immediately and discovery must fail closed as "unreachable" whatever the host
    happens to be running on the default Ollama port 11434.
    """
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    return f"http://127.0.0.1:{blocker.getsockname()[1]}", blocker


def slow_transport():
    """Adapter that keeps streaming until stopped, so a stop request has a window to land."""
    def transport(request):
        for _ in range(200):
            if request["stop_check"]():
                raise providers.ProviderTransportError("provider stream cancelled before completion")
            request["on_text"]("chunk ")
            time.sleep(0.02)
        return {"text": "never", "streamed": True}
    return transport


def failing_transport(message="Provider connection failed: ConnectionRefusedError"):
    def transport(request):
        raise providers.ProviderTransportError(message)
    return transport


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_data, self.old_db, self.old_store = server.DATA, server.DB_PATH, server.STORE
        server.DATA = Path(self.tmp.name) / "data"
        server.DB_PATH = server.DATA / "test.db"
        server.STORE = server.Store()
        self.store = server.STORE
        self.old_transport = conversations.TRANSPORT
        conversations.TRANSPORT = streaming_transport()
        self.project = self.store.one("SELECT * FROM projects LIMIT 1")
        if not self.project:
            pid = "project-fixture"
            self.store.write("INSERT INTO projects VALUES (?,?,?,?)", (pid, "Fixture", self.tmp.name, server.now()))
            self.project = self.store.one("SELECT * FROM projects WHERE id=?", (pid,))
        pid = "provider-fixture"
        self.store.write("INSERT INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", (pid, "ollama", "http://127.0.0.1:11434", "fixture:1b", "", 0, 1, server.now()))
        self.provider_id = pid

    def tearDown(self):
        conversations.TRANSPORT = self.old_transport
        server.STORE.close()
        server.DATA, server.DB_PATH, server.STORE = self.old_data, self.old_db, self.old_store
        self.tmp.cleanup()

    def conversation(self, **extra):
        return conversations.create_conversation(self.store, project_id=self.project["id"], provider_id=self.provider_id, **extra)

    def test_conversation_lifecycle_and_listing(self):
        row = self.conversation()
        self.assertEqual(row["title"], "New conversation")
        self.assertFalse(row["pinned"])
        renamed = conversations.update_conversation(self.store, row["id"], {"title": "  Fix   the  parser ", "pinned": True})
        self.assertEqual(renamed["title"], "Fix the parser")
        self.assertTrue(renamed["pinned"])
        listed = conversations.list_conversations(self.store)
        self.assertEqual(listed[0]["id"], row["id"])
        self.assertTrue(listed[0]["pinned"])
        conversations.update_conversation(self.store, row["id"], {"archived": True})
        self.assertEqual(conversations.list_conversations(self.store), [])
        self.assertEqual(len(conversations.list_conversations(self.store, archived=True)), 1)
        deleted = conversations.delete_conversation(self.store, row["id"])
        self.assertEqual(deleted["status"], "deleted")
        self.assertTrue(deleted["recoverable"])
        self.assertIsNone(conversations.conversation_detail(self.store, row["id"]))
        self.assertEqual(conversations.list_conversations(self.store, archived=True), [])

    def test_invalid_conversation_updates_are_rejected(self):
        row = self.conversation()
        with self.assertRaises(ValueError):
            conversations.update_conversation(self.store, row["id"], {"title": "   "})
        with self.assertRaises(ValueError):
            conversations.update_conversation(self.store, row["id"], {"pinned": "yes"})
        with self.assertRaises(LookupError):
            conversations.create_conversation(self.store, provider_id="missing")
        with self.assertRaises(LookupError):
            conversations.update_conversation(self.store, row["id"], {"project_id": "missing"})

    def test_message_persists_across_a_restart(self):
        row = self.conversation()
        conversations.new_message(self.store, row["id"], "user", "remember this line")
        self.store.close()
        server.STORE = server.Store()
        self.store = server.STORE
        detail = conversations.conversation_detail(self.store, row["id"])
        self.assertEqual(detail["messages"][0]["content"], "remember this line")

    def test_prompt_is_bounded_and_excludes_incomplete_turns(self):
        row = self.conversation()
        conversations.new_message(self.store, row["id"], "user", "u" * 15_000)
        conversations.new_message(self.store, row["id"], "assistant", "a" * 15_000)
        conversations.new_message(self.store, row["id"], "assistant", "partial", status="streaming")
        prompt = conversations.build_prompt(conversations.message_history(self.store, row["id"]))
        self.assertLessEqual(len(prompt), conversations.MAX_PROMPT_CHARS + conversations.MAX_CHUNK_CHARS * 2 + 400)
        self.assertNotIn("partial", prompt)
        self.assertTrue(prompt.rstrip().endswith("ASSISTANT:"))

    def test_oversized_and_empty_messages_are_rejected(self):
        row = self.conversation()
        with self.assertRaises(ValueError):
            conversations.new_message(self.store, row["id"], "user", "x" * (conversations.MAX_MESSAGE_CHARS + 1))
        with self.assertRaises(ValueError):
            conversations.start_turn(self.store, row, "   ", provider=self.store.one("SELECT * FROM providers WHERE id=?", (self.provider_id,)))
        with self.assertRaises(ValueError):
            conversations.new_message(self.store, row["id"], "tool", "x")

    def test_a_turn_streams_tokens_and_completes_with_authoritative_text(self):
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "What is the parser bug?")
        final = conversations.wait_for_message(self.store, result["assistant_message_id"])
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["content"], "Hello world")
        self.assertGreaterEqual(final["latency_ms"], 0)
        chunks = self.store.rows("SELECT seq,text FROM message_chunks WHERE message_id=? ORDER BY seq", (final["id"],))
        self.assertEqual([chunk["text"] for chunk in chunks], ["Hello", " world"])
        detail = conversations.conversation_detail(self.store, row["id"])
        self.assertEqual([m["role"] for m in detail["messages"]], ["user", "assistant"])
        self.assertEqual(detail["title"], "What is the parser bug?")

    def test_regenerating_does_not_feed_the_old_answer_back_as_context(self):
        row = self.conversation()
        prompts = []

        def transport(request):
            prompts.append(request["prompt"])
            request["on_text"]("OLD-ANSWER-MARKER")
            return {"text": "OLD-ANSWER-MARKER", "streamed": True}

        conversations.TRANSPORT = transport
        first = conversations.start_turn(self.store, row, "Explain the parser")
        conversations.wait_for_message(self.store, first["assistant_message_id"])
        again = self.store.one("SELECT * FROM conversations WHERE id=?", (row["id"],))
        second = conversations.start_turn(self.store, again, "", regenerate=True)
        conversations.wait_for_message(self.store, second["assistant_message_id"])
        self.assertEqual(len(prompts), 2)
        self.assertIn("Explain the parser", prompts[1])
        # The replaced answer must not appear as if it were earlier context to continue.
        self.assertNotIn("OLD-ANSWER-MARKER", prompts[1])

    def test_stream_resumes_after_a_sequence_number_without_duplicates(self):
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "stream please")
        mid = result["assistant_message_id"]
        conversations.wait_for_message(self.store, mid)
        events = list(conversations.stream_events(self.store, row["id"], mid))
        tokens = [payload for event, payload in events if event == "token"]
        self.assertEqual([token["text"] for token in tokens], ["Hello", " world"])
        resumed = list(conversations.stream_events(self.store, row["id"], mid, tokens[0]["seq"]))
        self.assertEqual([payload["text"] for event, payload in resumed if event == "token"], [" world"])
        self.assertEqual([event for event, _ in resumed][-1], "done")

    def test_stop_records_a_partial_answer_as_stopped(self):
        conversations.TRANSPORT = slow_transport()
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "long answer")
        mid = result["assistant_message_id"]
        deadline = time.time() + 5
        while time.time() < deadline and not self.store.one("SELECT 1 FROM message_chunks WHERE message_id=? LIMIT 1", (mid,)):
            time.sleep(0.02)
        conversations.request_stop(mid)
        final = conversations.wait_for_message(self.store, mid)
        self.assertEqual(final["status"], "stopped")
        self.assertIn("Stopped by operator", final["error"])
        self.assertTrue(final["content"].startswith("chunk"))
        self.assertNotEqual(final["content"], "never")

    def test_a_second_message_is_refused_while_the_answer_is_still_streaming(self):
        # Neither guard below had a test: two sends could both claim one conversation, and the
        # local concurrency limit could be exceeded, with the suite still green.
        conversations.TRANSPORT = slow_transport()
        row = self.conversation()
        first = conversations.start_turn(self.store, row, "first question")
        try:
            with self.assertRaises(ValueError) as refused:
                conversations.start_turn(self.store, row, "second question")
            self.assertIn("already has an active answer", str(refused.exception))
            self.assertFalse(self.store.one("SELECT 1 FROM messages WHERE conversation_id=? AND content='second question'",
                                            (row["id"],)))
        finally:
            conversations.request_stop(first["assistant_message_id"])
            final = conversations.wait_for_message(self.store, first["assistant_message_id"])
        self.assertEqual(final["status"], "stopped")
        self.assertNotIn(first["assistant_message_id"], conversations.GENERATIONS)

    def test_the_local_answer_limit_refuses_a_third_conversation(self):
        conversations.TRANSPORT = slow_transport()
        rows = [self.conversation() for _ in range(3)]
        started = []
        try:
            for row in rows[:2]:
                started.append(conversations.start_turn(self.store, row, "long answer"))
            self.assertEqual(len(conversations.GENERATIONS), 2)
            with self.assertRaises(ValueError) as refused:
                conversations.start_turn(self.store, rows[2], "third answer")
            self.assertIn("concurrency limit", str(refused.exception))
            self.assertFalse(self.store.one("SELECT 1 FROM messages WHERE content='third answer'"))
        finally:
            for turn in started:
                conversations.request_stop(turn["assistant_message_id"])
            for turn in started:
                conversations.wait_for_message(self.store, turn["assistant_message_id"])
        for turn in started:
            self.assertNotIn(turn["assistant_message_id"], conversations.GENERATIONS)

    def test_provider_failure_is_recorded_without_taking_the_server_down(self):
        conversations.TRANSPORT = failing_transport()
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "hello")
        final = conversations.wait_for_message(self.store, result["assistant_message_id"])
        self.assertEqual(final["status"], "error")
        self.assertIn("ConnectionRefusedError", final["error"])

    def test_deleting_a_conversation_stops_a_running_answer(self):
        conversations.TRANSPORT = slow_transport()
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "stop me")
        deleted = conversations.delete_conversation(self.store, row["id"])
        self.assertEqual(deleted["stopped_messages"], 1)
        final = conversations.wait_for_message(self.store, result["assistant_message_id"])
        self.assertEqual(final["status"], "stopped")

    def test_search_matches_messages_only_in_live_conversations(self):
        row = self.conversation()
        conversations.new_message(self.store, row["id"], "user", "traceback in parser.py line 40")
        hits = conversations.search_messages(self.store, "traceback")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["conversation_id"], row["id"])
        with self.assertRaises(ValueError):
            conversations.search_messages(self.store, "   ")
        conversations.delete_conversation(self.store, row["id"])
        self.assertEqual(conversations.search_messages(self.store, "traceback"), [])
        # LIKE wildcards are escaped, so a literal % is not a match-everything query.
        self.assertEqual(conversations.search_messages(self.store, "%"), [])

    def test_regenerate_reuses_the_last_user_turn(self):
        row = self.conversation()
        first = conversations.start_turn(self.store, row, "explain the bug")
        conversations.wait_for_message(self.store, first["assistant_message_id"])
        provider = self.store.one("SELECT * FROM providers WHERE id=?", (self.provider_id,))
        second = conversations.start_turn(self.store, row, "", provider=provider, regenerate=True)
        conversations.wait_for_message(self.store, second["assistant_message_id"])
        self.assertTrue(second["regenerated"])
        self.assertIsNone(second["user_message"])
        detail = conversations.conversation_detail(self.store, row["id"])
        self.assertEqual([m["role"] for m in detail["messages"]], ["user", "assistant", "assistant"])

    def test_restart_closes_interrupted_answers_as_terminal(self):
        row = self.conversation()
        streamed = conversations.new_message(self.store, row["id"], "assistant", "half an answer", status="streaming")
        queued = conversations.new_message(self.store, row["id"], "assistant", "", status="queued")
        self.assertTrue(conversations.conversation_report(self.store, row["id"])["streaming"])
        # A restart drops every worker thread; sqlite is the only state that survives.
        self.store.close()
        server.STORE = server.Store()
        self.store = server.STORE
        for message_id in (streamed["id"], queued["id"]):
            recovered = self.store.one("SELECT * FROM messages WHERE id=?", (message_id,))
            self.assertEqual(recovered["status"], "stopped")
            self.assertIn("restarted before this answer finished", recovered["error"])
        report = conversations.conversation_report(self.store, row["id"])
        self.assertFalse(report["streaming"])
        self.assertEqual(report["active_messages"], [])
        # Partial text is display-only and must not reach the next model prompt.
        prompt = conversations.build_prompt(conversations.message_history(self.store, row["id"]))
        self.assertNotIn("half an answer", prompt)
        # An SSE client receives a terminal event instead of waiting for a worker that is gone.
        events = list(conversations.stream_events(self.store, row["id"], streamed["id"]))
        self.assertEqual(events[-1][0], "done")
        self.assertEqual(events[-1][1]["status"], "stopped")
        self.assertIn("restarted", events[-1][1]["error"])

    def test_selected_model_is_verified_against_local_discovery(self):
        from unittest.mock import patch
        row=self.conversation()
        row["model"]="installed-alternative"
        with patch.object(conversations.providers,'discover_models',return_value=['installed-alternative']):
            selected=conversations.resolve_provider(self.store,row,None)
            self.assertEqual(selected['model'],'installed-alternative')
        with patch.object(conversations.providers,'discover_models',return_value=['other-model']):
            with self.assertRaisesRegex(ValueError,'not installed'):
                conversations.resolve_provider(self.store,row,None)

    def test_explicit_provider_switch_does_not_reuse_the_old_models_override(self):
        row = self.conversation(model="fixture:1b")
        self.store.write("INSERT INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", ("new-local-model", "ollama", "http://127.0.0.1:11434", "fixture:2b", "", 0, 1, server.now()))
        with patch.object(conversations.network_policy, 'offline_only', return_value=True), \
             patch.object(conversations.network_policy, 'require_provider'):
            selected = conversations.resolve_provider(self.store, row, "new-local-model")
            self.assertEqual(selected['model'], 'fixture:2b')
            with self.assertRaisesRegex(ValueError, 'Switch models'):
                conversations.resolve_provider(self.store, {**row, 'model':'not-approved'}, self.provider_id)

    def test_cloud_chat_cannot_create_its_own_network_approval(self):
        row = self.conversation()
        provider = self.store.one("SELECT * FROM providers WHERE id=?", (self.provider_id,))
        provider["cloud_allowed"] = 1
        with self.assertRaisesRegex(ValueError, "Cloud chat is disabled"):
            conversations.start_turn(self.store, row, "private text", provider=provider)
        self.assertEqual(self.store.rows("SELECT * FROM approvals"), [])
        self.assertEqual(conversations.message_history(self.store, row["id"]), [])

    def test_history_keeps_the_newest_messages_and_resume_cursor(self):
        row = self.conversation()
        for n in range(5):
            message = conversations.new_message(self.store, row["id"], "assistant", str(n))
        seq = conversations.append_chunk(self.store, row["id"], message["id"], " delta")
        history = conversations.message_history(self.store, row["id"], limit=2)
        self.assertEqual([m["content"] for m in history], ["3", "4 delta"])
        self.assertEqual(history[-1]["last_seq"], seq)

    def test_duplicate_turn_is_rejected_without_persisting_a_second_user(self):
        conversations.TRANSPORT = slow_transport()
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "first")
        try:
            with self.assertRaisesRegex(ValueError, "active answer"):
                conversations.start_turn(self.store, row, "second")
            users = self.store.rows("SELECT content FROM messages WHERE role='user'")
            self.assertEqual([m["content"] for m in users], ["first"])
        finally:
            conversations.request_stop(result["assistant_message_id"])
            conversations.wait_for_message(self.store, result["assistant_message_id"])

    def test_a_missing_provider_is_refused_rather_than_guessed(self):
        row = conversations.create_conversation(self.store)
        with self.assertRaises(ValueError):
            conversations.resolve_provider(self.store, row, None)
        self.store.write("UPDATE providers SET enabled=0 WHERE id=?", (self.provider_id,))
        with self.assertRaises(ValueError):
            conversations.resolve_provider(self.store, row, self.provider_id)

    def test_terminal_chunks_can_be_pruned_without_losing_the_answer(self):
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "Hello")
        message = conversations.wait_for_message(self.store, result["assistant_message_id"], 5)
        self.assertEqual(message["status"], "complete")
        before = self.store.one("SELECT COUNT(*) AS n FROM message_chunks")["n"]
        self.assertGreater(before, 0)
        pruned = conversations.prune_terminal_chunks(self.store)
        self.assertEqual(pruned["deleted"], before)
        self.assertEqual(pruned["remaining"], 0)
        # The answer survives: content is authoritative and a reader still gets a terminal event.
        self.assertEqual(self.store.one("SELECT content FROM messages WHERE id=?", (message["id"],))["content"], "Hello world")
        events = list(conversations.stream_events(self.store, row["id"], message["id"]))
        self.assertEqual(events[-1][0], "done")
        self.assertEqual(events[-1][1]["bytes"], len("Hello world"))

    def test_pruning_keeps_deltas_for_an_answer_that_is_still_arriving(self):
        # Restore in a finally: addCleanup runs after tearDown and would re-install this fake
        # transport for every later test in the process.
        original = conversations.TRANSPORT
        conversations.TRANSPORT = slow_transport()
        try:
            self._assert_pruning_keeps_live_deltas()
        finally:
            conversations.TRANSPORT = original

    def _assert_pruning_keeps_live_deltas(self):
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "Hello")
        deadline = time.time() + 5
        while time.time() < deadline and not self.store.one("SELECT COUNT(*) AS n FROM message_chunks")["n"]:
            time.sleep(0.02)
        self.assertGreater(self.store.one("SELECT COUNT(*) AS n FROM message_chunks")["n"], 0)
        self.assertEqual(conversations.prune_terminal_chunks(self.store)["deleted"], 0)
        self.assertGreater(self.store.one("SELECT COUNT(*) AS n FROM message_chunks")["n"], 0)
        conversations.request_stop(result["assistant_message_id"])
        self.assertEqual(conversations.wait_for_message(self.store, result["assistant_message_id"], 5)["status"], "stopped")


class ConversationContextReportTests(unittest.TestCase):
    """The context report describes stored sources and the prompt bound, never what was used."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_data, self.old_db, self.old_store = server.DATA, server.DB_PATH, server.STORE
        server.DATA = Path(self.tmp.name) / "data"
        server.DB_PATH = server.DATA / "test.db"
        server.STORE = server.Store()
        self.store = server.STORE
        self.old_transport = conversations.TRANSPORT
        conversations.TRANSPORT = streaming_transport()
        self.project = self.store.one("SELECT * FROM projects LIMIT 1")
        if not self.project:
            pid = "project-fixture"
            self.store.write("INSERT INTO projects VALUES (?,?,?,?)", (pid, "Fixture", self.tmp.name, server.now()))
            self.project = self.store.one("SELECT * FROM projects WHERE id=?", (pid,))
        pid = "provider-fixture"
        self.store.write("INSERT INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?)", (pid, "ollama", "http://127.0.0.1:11434", "fixture:1b", "", 0, 1, server.now()))
        self.provider_id = pid

    def tearDown(self):
        conversations.TRANSPORT = self.old_transport
        server.STORE.close()
        server.DATA, server.DB_PATH, server.STORE = self.old_data, self.old_db, self.old_store
        self.tmp.cleanup()

    def conversation(self, **extra):
        return conversations.create_conversation(self.store, project_id=self.project["id"], provider_id=self.provider_id, **extra)

    def test_personal_study_excerpt_stays_in_its_chat_after_reopen(self):
        study = conversations.create_conversation(self.store, provider_id=self.provider_id)
        other = conversations.create_conversation(self.store, provider_id=self.provider_id)
        self.store.write("INSERT INTO conversation_attachments VALUES (?,?,?,?,?,?)",
                         ("study", study["id"], "networks.pptx", "local text extraction",
                          "[Slide 15]\nPropagation delay equals distance divided by speed.", server.now()))
        seen = []

        def transport(request):
            seen.append(request["prompt"])
            return streaming_transport(("Distance divided by speed. [networks.pptx, Slide 15]",))(request)

        conversations.TRANSPORT = transport
        with patch.dict(os.environ, {"PERSONAL_CODEX_INFERENCE_POLICY": "offline",
                                     "PERSONAL_CODEX_OFFLINE_MODEL": "fixture:1b",
                                     "PERSONAL_CODEX_OFFLINE_MODELS": "fixture:1b"}):
            for chat in (study, other):
                answer = conversations.start_turn(self.store, chat, "Explain the formula on slide 15")
                self.assertEqual(conversations.wait_for_message(self.store, answer["assistant_message_id"], 5)["status"],
                                 "complete")
        self.assertIn("[networks.pptx | local text extraction | Slide 15]", seen[0])
        self.assertNotIn("networks.pptx", seen[1])
        reopened = server.Store()
        try:
            self.assertIn("Slide 15", conversations.conversation_detail(reopened, study["id"])["messages"][-1]["content"])
            self.assertEqual(reopened.one("SELECT name FROM conversation_attachments WHERE conversation_id=?",
                                          (study["id"],))["name"], "networks.pptx")
        finally:
            reopened.close()

    def test_the_report_counts_the_prompt_bound_and_the_project_sources(self):
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "Which convention applies?")
        conversations.wait_for_message(self.store, result["assistant_message_id"], 5)
        self.store.write("INSERT INTO memory (id,project_id,kind,content,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                         ("m1", self.project["id"], "convention", "Use tabs for indentation", server.now(), server.now()))
        self.store.write("INSERT INTO project_attachments VALUES (?,?,?,?,?,?)",
                         ("a1", self.project["id"], "spec.md", "finder-selection", "excerpt", server.now()))
        report = server.conversation_context_report(row["id"])
        self.assertFalse(report["executed"])
        self.assertEqual(report["history"]["stored"], 2)
        self.assertEqual(report["history"]["prompt_input"], 2)
        self.assertEqual(report["history"]["excluded"], 0)
        self.assertGreater(report["history"]["prompt_chars"], 0)
        self.assertEqual(report["project"]["id"], self.project["id"])
        self.assertEqual(report["memory"]["stored"], 1)
        self.assertEqual(report["memory"]["included"], 1)
        self.assertEqual(report["attachments"]["names"], ["spec.md"])
        self.assertEqual(report["documents"]["indexed_sources"], 0)
        self.assertTrue(any("not what a given model used" in note for note in report["notes"]))

    def test_a_stopped_answer_is_counted_as_excluded_from_the_prompt(self):
        conversations.TRANSPORT = slow_transport()
        row = self.conversation()
        result = conversations.start_turn(self.store, row, "Long answer please")
        self.assertTrue(conversations.request_stop(result["assistant_message_id"]))
        self.assertEqual(conversations.wait_for_message(self.store, result["assistant_message_id"], 5)["status"], "stopped")
        report = server.conversation_context_report(row["id"])
        self.assertEqual(report["history"]["stored"], 2)
        self.assertEqual(report["history"]["prompt_input"], 1)
        self.assertEqual(report["history"]["excluded"], 1)

    def test_a_conversation_without_a_project_says_no_project_context_is_used(self):
        row = conversations.create_conversation(self.store)
        report = server.conversation_context_report(row["id"])
        self.assertIsNone(report["memory"])
        self.assertIsNone(report["attachments"])
        self.assertIn("no project", report["notes"][0].lower())

    def test_an_unknown_conversation_has_no_report(self):
        self.assertIsNone(server.conversation_context_report("absent"))


@unittest.skipUnless(os.getenv("PERSONAL_CODEX_HTTP_TESTS") == "1", "requires an explicitly enabled loopback listener")
class ConversationHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.old_data, self.old_db, self.old_store = server.DATA, server.DB_PATH, server.STORE
        server.DATA = base / "data"; server.DB_PATH = server.DATA / "test.db"; server.STORE = server.Store()
        self.old_transport = conversations.TRANSPORT
        conversations.TRANSPORT = streaming_transport()
        self.repo = base / "repo"; self.repo.mkdir()
        (self.repo / "README.md").write_text("# fixture\n")
        import subprocess
        for args in (["git", "init"], ["git", "config", "user.email", "t@example.invalid"],
                     ["git", "config", "user.name", "T"], ["git", "add", "README.md"], ["git", "commit", "-m", "fixture"]):
            subprocess.run(args, cwd=self.repo, check=True, capture_output=True)
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.App)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True); self.thread.start()
        self.base = f"http://127.0.0.1:{self.http.server_port}"
        self.project = self.post("/api/projects", {"path": str(self.repo), "name": "Fixture"})
        self.provider_endpoint, self.endpoint_blocker = unreachable_loopback_endpoint()
        self.addCleanup(self.endpoint_blocker.close)
        self.provider = self.post("/api/providers", {"kind": "ollama", "endpoint": self.provider_endpoint, "model": "fixture:1b"})

    def tearDown(self):
        conversations.TRANSPORT = self.old_transport
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        server.STORE.close()
        server.DATA, server.DB_PATH, server.STORE = self.old_data, self.old_db, self.old_store
        self.tmp.cleanup()

    def request(self, method, path, payload=None, headers=None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(self.base + path, data=body, method=method,
                                         headers={"Content-Type": "application/json", **(headers or {})})
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read() or b"{}")

    def post(self, path, payload=None):
        return self.request("POST", path, payload if payload is not None else {})

    def get(self, path):
        return self.request("GET", path)

    def test_http_context_report_describes_sources_without_reading_files(self):
        conversation = self.post("/api/conversations", {"project_id": self.project["id"], "provider_id": self.provider["id"]})
        self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "hello"})
        report = self.get(f"/api/conversations/{conversation['id']}/context")
        self.assertFalse(report["executed"])
        self.assertGreaterEqual(report["history"]["stored"], 2)
        self.assertEqual(report["project"]["id"], self.project["id"])
        self.assertEqual(report["memory"]["stored"], 0)
        self.assertTrue(any("No project file context is read" in note for note in report["notes"]))
        self.assertEqual(set(report) - {"conversation_id", "executed", "history", "project",
                                       "memory", "attachments", "documents", "notes"}, set())

    def test_http_chat_turns_into_a_planned_task_that_still_needs_approval(self):
        # The bridge between a conversation and the coding flow had no test at all: a broken plan,
        # a lost link or an unnoticed execution grant would have gone unnoticed.
        conversation = self.post("/api/conversations", {"project_id": self.project["id"], "provider_id": self.provider["id"]})
        self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "Please add a subtract helper"})
        task = self.post(f"/api/conversations/{conversation['id']}/task", {})
        self.assertEqual(task["status"], "planned")
        self.assertTrue(task["approval_required"])
        self.assertEqual([step["agent"] for step in task["plan"]], ["planner", "developer", "testing", "reviewer"])
        # The conversation records the link, and the prompt fell back to the newest user turn.
        linked = self.get(f"/api/conversations/{conversation['id']}")["conversation"]["tasks"]
        self.assertEqual([row["id"] for row in linked], [task["id"]])
        self.assertEqual(linked[0]["prompt"], "Please add a subtract helper")
        # Chat created a plan, not work: no run exists and nothing was executed.
        self.assertFalse(server.STORE.one("SELECT 1 FROM autonomous_runs WHERE task_id=?", (task["id"],)))
        self.assertEqual(self.get(f"/api/tasks/{task['id']}/executions"), [])
        self.assertTrue(any("conversation" in event["message"].lower()
                            for event in self.get(f"/api/tasks/{task['id']}/events")))
        # The report for a real task must not answer "not found" just because the offline runner is
        # off; it now names the actual reason, matching the start and stop routes.
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.get(f"/api/tasks/{task['id']}/autonomous")
        self.assertEqual(refused.exception.code, 403)
        self.assertIn("offline", json.loads(refused.exception.read())["error"])
        # The 200 path needs authenticated offline mode, which this fixture does not run; it is
        # covered by test_task_backend, where inspect_task reports "idle" for a task with no run.

    def test_http_compaction_frees_terminal_chunks_and_keeps_the_answer(self):
        conversation = self.post("/api/conversations", {"project_id": self.project["id"], "provider_id": self.provider["id"]})
        started = self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "Hello"})
        conversations.wait_for_message(server.STORE, started["assistant_message_id"], 5)
        counts = self.get("/api/diagnostics")["conversation_rows"]
        self.assertGreater(counts["chunks"], 0)
        self.assertEqual(counts["prunable_chunks"], counts["chunks"])
        self.assertEqual(counts["active_messages"], 0)
        result = self.post("/api/maintenance/compact")
        self.assertGreater(result["deleted"], 0)
        after = self.get("/api/diagnostics")["conversation_rows"]
        self.assertEqual(after["chunks"], 0)
        self.assertEqual(after["prunable_chunks"], 0)
        self.assertEqual(after["messages"], counts["messages"])
        detail = self.get(f"/api/conversations/{conversation['id']}")
        answer = [m for m in detail["conversation"]["messages"] if m["role"] == "assistant"][0]
        self.assertEqual(answer["content"], "Hello world")
        self.assertEqual(answer["status"], "complete")

    def test_http_conversation_stream_stop_and_delete(self):
        conversation = self.post("/api/conversations", {"project_id": self.project["id"], "provider_id": self.provider["id"]})
        self.assertEqual(conversation["title"], "New conversation")
        sent = self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "hello there"})
        self.assertEqual(sent["status"], "queued")
        mid = sent["assistant_message_id"]
        with urllib.request.urlopen(f"{self.base}/api/conversations/{conversation['id']}/messages/{mid}/stream") as response:
            self.assertEqual(response.headers["Content-Type"], "text/event-stream; charset=utf-8")
            body = response.read().decode()
        self.assertIn("event: token", body)
        self.assertIn("event: done", body)
        self.assertIn('"status": "complete"', body)
        detail = self.get(f"/api/conversations/{conversation['id']}")
        self.assertEqual(detail["conversation"]["messages"][-1]["content"], "Hello world")
        self.assertEqual(detail["streaming"], False)
        renamed = self.request("PATCH", f"/api/conversations/{conversation['id']}", {"title": "Renamed", "pinned": True})
        self.assertEqual(renamed["title"], "Renamed")
        self.assertTrue(renamed["pinned"])
        listing = self.get("/api/conversations")
        self.assertEqual(listing["conversations"][0]["title"], "Renamed")
        self.assertEqual(self.get("/api/conversations/search?q=hello")["results"][0]["conversation_id"], conversation["id"])
        alternate = self.post("/api/providers", {
            "kind": "ollama", "endpoint": "http://127.0.0.1:11434", "model": "alternate-fixture",
        })
        regenerated = self.post(f"/api/conversations/{conversation['id']}/regenerate", {"provider_id": alternate["id"]})
        self.assertTrue(regenerated["regenerated"])
        self.assertEqual(regenerated["model"], "alternate-fixture")
        conversations.wait_for_message(server.STORE, regenerated["assistant_message_id"])
        updated = self.get(f"/api/conversations/{conversation['id']}")["conversation"]
        self.assertEqual((updated["provider_id"], updated["model"]), (alternate["id"], "alternate-fixture"))
        self.assertEqual([row["content"] for row in updated["messages"] if row["role"] == "user"], ["hello there"])
        task = self.post(f"/api/conversations/{conversation['id']}/task", {})
        self.assertEqual(task["conversation_id"], conversation["id"])
        self.assertEqual(task["status"], "planned")
        deleted = self.request("DELETE", f"/api/conversations/{conversation['id']}")
        self.assertEqual(deleted["status"], "deleted")
        self.assertEqual(self.get("/api/conversations")["conversations"], [])

    def test_http_stream_can_be_resumed_and_stop_is_reported(self):
        conversations.TRANSPORT = slow_transport()
        conversation = self.post("/api/conversations", {"project_id": self.project["id"], "provider_id": self.provider["id"]})
        sent = self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "keep going"})
        mid = sent["assistant_message_id"]
        with urllib.request.urlopen(f"{self.base}/api/conversations/{conversation['id']}/messages/{mid}/stream") as response:
            lines = []
            for _ in range(6):
                line = response.readline().decode()
                if not line:
                    break
                lines.append(line)
        self.assertTrue(any(line.startswith("event: token") for line in lines))
        stopped = self.post(f"/api/conversations/{conversation['id']}/messages/{mid}/stop", {})
        self.assertTrue(stopped["stopped"])
        final = conversations.wait_for_message(server.STORE, mid)
        self.assertEqual(final["status"], "stopped")
        inactive = self.post(f"/api/conversations/{conversation['id']}/messages/{mid}/stop", {})
        self.assertFalse(inactive["stopped"])

    def test_http_stop_reports_when_no_generation_is_running(self):
        conversation = self.post("/api/conversations", {"project_id": self.project["id"], "provider_id": self.provider["id"]})
        # A row left mid-stream with no worker behind it, as a crash between write and recovery would leave.
        mid = conversations.new_message(server.STORE, conversation["id"], "assistant", "orphan", status="streaming")["id"]
        orphaned = self.post(f"/api/conversations/{conversation['id']}/messages/{mid}/stop", {})
        self.assertFalse(orphaned["stopped"])
        self.assertEqual(orphaned["status"], "streaming")
        self.assertIn("no running generation", orphaned["reason"])
        server.STORE.write("UPDATE messages SET status='stopped' WHERE id=?", (mid,))
        inactive = self.post(f"/api/conversations/{conversation['id']}/messages/{mid}/stop", {})
        self.assertFalse(inactive["stopped"])
        self.assertEqual(inactive["reason"], "message is not active")

    def test_http_validation_and_missing_resources(self):
        with self.assertRaises(urllib.error.HTTPError) as missing:
            self.get("/api/conversations/00000000-0000-0000-0000-000000000000")
        self.assertEqual(missing.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as unknown_provider:
            self.post("/api/conversations", {"provider_id": "nope"})
        self.assertEqual(unknown_provider.exception.code, 404)
        conversation = self.post("/api/conversations", {"project_id": self.project["id"]})
        with self.assertRaises(urllib.error.HTTPError) as no_provider:
            self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "hi"})
        self.assertEqual(no_provider.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as empty:
            self.post(f"/api/conversations/{conversation['id']}/messages", {"content": "  ", "provider_id": self.provider["id"]})
        self.assertEqual(empty.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as bad_title:
            self.request("PATCH", f"/api/conversations/{conversation['id']}", {"title": ""})
        self.assertEqual(bad_title.exception.code, 400)

    def test_http_models_are_listed_without_an_invented_model(self):
        listing = self.get("/api/models")
        self.assertEqual(len(listing["providers"]), 1)
        self.assertEqual(listing["providers"][0]["model"], "fixture:1b")
        # The fixture endpoint is bound but not listening, so live discovery must fail closed
        # with a class, not a fake list -- independent of anything running on 11434.
        with self.assertRaises(urllib.error.HTTPError) as unreachable:
            self.get(f"/api/providers/{self.provider['id']}/models")
        self.assertEqual(unreachable.exception.code, 502)
        body = json.loads(unreachable.exception.read())
        self.assertEqual(body["models"], [])
        self.assertEqual(body["failure_class"], "unreachable")


class TurnStartFailureTests(unittest.TestCase):
    """A turn that cannot start must not leave the conversation claiming an active answer."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.old = (server.DATA, server.DB_PATH, server.STORE)
        server.DATA, server.DB_PATH = base / "data", base / "data" / "test.db"
        server.STORE = server.Store()
        self.store = server.STORE
        self.addCleanup(self.cleanup)

    def cleanup(self):
        server.STORE.close()
        server.DATA, server.DB_PATH, server.STORE = self.old
        self.tmp.cleanup()

    def test_a_turn_that_cannot_start_does_not_wedge_the_conversation(self):
        pid = "provider-fixture-turn"
        self.store.write("INSERT INTO providers (id,kind,endpoint,model,secret_ref,cloud_allowed,enabled,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         (pid, "ollama", "http://127.0.0.1:11434", "fixture:1b", "", 0, 1, server.now()))
        conversation = conversations.create_conversation(self.store, title="fixture", provider_id=pid)
        original_transport = conversations.TRANSPORT
        conversations.TRANSPORT = streaming_transport()
        try:
            self._assert_a_failed_start_does_not_wedge(conversation)
        finally:
            conversations.TRANSPORT = original_transport

    def _assert_a_failed_start_does_not_wedge(self, conversation):
        class Refusing:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                raise RuntimeError("can't start new thread")

        original = conversations.threading.Thread
        conversations.threading.Thread = Refusing
        try:
            with self.assertRaises(ValueError):
                conversations.start_turn(self.store, conversation, "Hello")
        finally:
            conversations.threading.Thread = original
        # The claim, the inference slot and the queued message are all released here, not at a restart.
        self.assertEqual(conversations.GENERATIONS, {})
        self.assertFalse(self.store.one(
            "SELECT id FROM messages WHERE conversation_id=? AND status IN ('queued','streaming') LIMIT 1",
            (conversation["id"],)))
        row = self.store.one("SELECT status,error FROM messages WHERE conversation_id=? AND role='assistant'",
                             (conversation["id"],))
        self.assertEqual(row["status"], "error")
        self.assertIn("could not start", row["error"])
        # The conversation is usable again rather than refusing every later turn.
        result = conversations.start_turn(self.store, conversation, "Hello again")
        self.assertEqual(conversations.wait_for_message(self.store, result["assistant_message_id"], 5)["status"], "complete")

    def test_a_transient_write_failure_releases_the_slot_and_the_message(self):
        conversation = conversations.create_conversation(self.store, title="fixture")
        message = conversations.new_message(self.store, conversation["id"], "assistant", "", status="queued")
        original, state = self.store.write, {"failed": False}

        def flaky(sql, args=()):
            if not state["failed"] and sql.startswith("UPDATE messages SET status='streaming'"):
                state["failed"] = True
                raise RuntimeError("synthetic transient storage failure")
            return original(sql, args)

        self.store.write = flaky
        conversations._run_turn(self.store, conversation, message["id"], {}, "prompt", threading.Event())
        row = self.store.one("SELECT status,error FROM messages WHERE id=?", (message["id"],))
        self.assertEqual(row["status"], "error")
        self.assertNotIn(message["id"], conversations.GENERATIONS)
        # The conversation is usable again rather than stuck behind a phantom active answer.
        self.assertFalse(self.store.one("SELECT id FROM messages WHERE conversation_id=? AND status IN ('queued','streaming') LIMIT 1",
                                        (conversation["id"],)))


if __name__ == "__main__":
    unittest.main()


class ProjectMemoryContextTests(unittest.TestCase):
    """A project chat must see the project's approved memory, and never a credential-shaped row."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "project"
        self.root.mkdir()
        (self.root / "login.py").write_text("def login(user):\n    return user\n")
        self.old = (server.DATA, server.DB_PATH, server.STORE)
        server.DATA, server.DB_PATH = base / "data", base / "data" / "test.db"
        server.STORE = server.Store()
        self.store = server.STORE
        self.addCleanup(self.cleanup)
        self.project = server.uid()
        self.store.write("INSERT INTO projects VALUES (?,?,?,?)",
                         (self.project, "Fixture", str(self.root), server.now()))

    def cleanup(self):
        server.STORE.close()
        server.DATA, server.DB_PATH, server.STORE = self.old
        self.tmp.cleanup()

    def remember(self, kind, content):
        self.store.write("INSERT INTO memory (id,project_id,kind,content,source,created_at,updated_at) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (server.uid(), self.project, kind, content, "manual-edit", server.now(), server.now()))

    def test_approved_memory_reaches_the_chat_prompt_with_its_provenance(self):
        self.remember("convention", "Login is implemented in login.py, never in the web layer")
        block = server.conversation_project_context(self.project, "how does the login flow work")
        self.assertIn("Project memory", block)
        self.assertIn("Login is implemented in login.py", block)
        self.assertIn("user-provided, verify against the files", block)

    def test_a_credential_shaped_memory_row_is_not_copied_into_the_prompt(self):
        self.remember("summary", "api_key = sk-live-0123456789abcdef")
        block = server.conversation_project_context(self.project, "how does the login flow work")
        self.assertNotIn("sk-live-0123456789abcdef", block)
        self.assertNotIn("Project memory", block)
