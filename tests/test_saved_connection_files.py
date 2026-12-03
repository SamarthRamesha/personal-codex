"""Saved private configuration must reject aliases and special files without blocking."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app.server as server


class SavedConnectionFileTests(unittest.TestCase):
    def test_a_file_growing_after_metadata_check_still_has_a_read_budget(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server,'DATA',Path(folder)):
            value={'endpoint':'https://server.fixture.ts.net','token':'synthetic-'+'x'*40,'confirm':True}
            config=Path(folder)/'jarvis-connection.json';config.write_bytes(b' ' * 3000 + json.dumps(value).encode());config.chmod(0o600)
            info=config.stat();stale=SimpleNamespace(st_mode=info.st_mode,st_uid=info.st_uid,st_nlink=1,st_size=0)
            with patch.object(server.os,'fstat',return_value=stale),self.assertRaisesRegex(ValueError,'Invalid private connection file'):
                server.saved_jarvis_connection()

    def test_regular_private_file_remains_compatible_and_hardlink_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(server,'DATA',Path(folder)):
            config=Path(folder)/'jarvis-connection.json'
            value={'endpoint':'https://server.fixture.ts.net','token':'synthetic-'+'x'*40,'confirm':True}
            config.write_text(json.dumps(value));config.chmod(0o600)
            self.assertEqual(server.saved_jarvis_connection(),value)
            os.link(config,Path(folder)/'alias.json')
            with self.assertRaisesRegex(ValueError,'Invalid private connection file'):server.saved_jarvis_connection()

    @unittest.skipUnless(hasattr(os,'mkfifo'),'POSIX special-file boundary')
    def test_fifo_is_refused_without_waiting_for_a_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            os.mkfifo(Path(folder)/'jarvis-connection.json',0o600)
            code="""from app.server import saved_jarvis_connection
try: saved_jarvis_connection()
except ValueError: raise SystemExit(0)
raise SystemExit(1)
"""
            result=subprocess.run([sys.executable,'-B','-c',code],env={**os.environ,'PERSONAL_CODEX_DATA':folder},
                                  capture_output=True,timeout=5)
            self.assertEqual(result.returncode,0)
