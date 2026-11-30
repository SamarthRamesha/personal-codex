"""Existing model services must never become launcher-owned implicitly."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock,patch
spec=importlib.util.spec_from_file_location('offline_launcher',Path(__file__).resolve().parents[1]/'scripts/offline_workstation.py')
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)

class LauncherOwnershipTests(unittest.TestCase):
    def test_inventory_prefers_vetted_models_and_excludes_cloud_entries(self):
        with patch.object(launcher, 'get_json', return_value={'models': [
            {'name': 'llama3.2:3b'}, {'name': 'qwen3.5:9b'}, {'name': 'gemma3:1b'},
            {'name': 'model:cloud'}, {'name': 'remote:latest', 'remote_host': 'fixture'},
            {'name': 'bad tag'},
        ]}):
            self.assertEqual(launcher.installed_models(), ['qwen3.5:9b', 'llama3.2:3b', 'gemma3:1b'])

    def test_reuse_skips_only_the_model_port_and_keeps_backend_conflict_check(self):
        with patch.object(launcher.socket,'create_connection',side_effect=ConnectionRefusedError) as connect:
            launcher.require_free_ports(reuse_ollama=True)
        self.assertEqual([call.args[0][1] for call in connect.call_args_list],[launcher.BACKEND_PORT]*2)
        with patch.object(launcher.socket,'create_connection',return_value=MagicMock()):
            with self.assertRaisesRegex(ValueError,'in use'):launcher.require_free_ports(reuse_ollama=True)

    def test_auto_reuse_never_spawns_or_stops_the_existing_ollama(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder);(data/'owner.token').write_text('synthetic-launcher-token-00000000000')
            backend=MagicMock();backend.poll.return_value=0
            with patch.dict(launcher.os.environ,{'SSL_CERT_FILE':'/synthetic/trust/ca.pem','HTTPS_PROXY':'http://synthetic.invalid'}),patch.object(launcher.sys,'platform','darwin'),patch.object(launcher.sys,'argv',['launcher','--auto-ollama','--backend-only','--data-dir',folder]),patch.object(launcher.shutil,'which',return_value='/trusted/ollama'),patch.object(launcher,'listening',return_value=True),patch.object(launcher,'require_free_ports'),patch.object(launcher,'wait_ready'),patch.object(launcher,'get_json',side_effect=[{'version':'synthetic'},{'models':[{'name':'qwen3.5:9b'}]}]),patch.object(launcher.subprocess,'Popen',return_value=backend) as start:
                with self.assertRaisesRegex(RuntimeError,'exited'):launcher.main()
            self.assertEqual(start.call_count,1)
            self.assertTrue(start.call_args.args[0][-1].endswith('app/server.py'))
            self.assertIn('-B', start.call_args.args[0])
            self.assertEqual(start.call_args.kwargs['env'].get('SSL_CERT_FILE'),'/synthetic/trust/ca.pem')
            self.assertNotIn('HTTPS_PROXY',start.call_args.kwargs['env'])
            backend.terminate.assert_not_called();backend.kill.assert_not_called()

    def test_named_unvetted_model_reaches_the_backend_with_its_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder);(data/'owner.token').write_text('synthetic-launcher-token-00000000000')
            backend=MagicMock();backend.poll.return_value=0
            argv=['launcher','--reuse-ollama','--backend-only','--model','llama3.2:3b','--data-dir',folder,'--backend-port','18791']
            with patch.object(launcher.sys,'platform','darwin'),patch.object(launcher.sys,'argv',argv), \
                 patch.object(launcher.shutil,'which',return_value='/trusted/ollama'), \
                 patch.object(launcher,'require_free_ports'),patch.object(launcher,'wait_ready'), \
                 patch.object(launcher,'get_json',side_effect=[{'version':'synthetic'},{'models':[{'name':'llama3.2:3b'}]}]), \
                 patch.object(launcher.subprocess,'Popen',return_value=backend) as start:
                with self.assertRaisesRegex(RuntimeError,'exited'):launcher.main()
            env=start.call_args.kwargs['env']
            self.assertEqual(env['PERSONAL_CODEX_PORT'],'18791')
            self.assertEqual(env['PERSONAL_CODEX_OFFLINE_MODEL'],'llama3.2:3b')
            self.assertEqual(env['PERSONAL_CODEX_INSTALLED_OFFLINE_MODELS'],'llama3.2:3b')
            self.assertEqual(env['PERSONAL_CODEX_OFFLINE_MODELS'],'llama3.2:3b')

    def test_daily_parent_death_stops_owned_backend_without_stopping_existing_ollama(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder);(data/'owner.token').write_text('synthetic-parent-test-token-000000000')
            backend=MagicMock();backend.poll.return_value=None
            argv=['launcher','--reuse-ollama','--backend-only','--parent-pid','101','--data-dir',folder]
            with patch.object(launcher.sys,'platform','darwin'),patch.object(launcher.sys,'argv',argv), \
                 patch.object(launcher.shutil,'which',return_value='/trusted/ollama'), \
                 patch.object(launcher,'require_free_ports'),patch.object(launcher,'wait_ready'), \
                 patch.object(launcher.os,'getppid',side_effect=[101,1]), \
                 patch.object(launcher,'get_json',side_effect=[{'version':'synthetic'},{'models':[{'name':'qwen3.5:9b'}]}]), \
                 patch.object(launcher.subprocess,'Popen',return_value=backend) as start:
                with self.assertRaisesRegex(RuntimeError,'Daily launcher exited'):launcher.main()
            self.assertEqual(start.call_count,1)
            backend.terminate.assert_called_once()
            backend.wait.assert_called_once()


if __name__=='__main__':unittest.main()
