import threading
import unittest
from unittest.mock import Mock,patch

from app import jarvis,providers

ADDRESS='https://jarvis.fixture.ts.net'
DATA={'endpoint':ADDRESS,'token':'synthetic-'+'x'*40,'confirm':True,'auto_fallback':True}


class AutoConnectionTests(unittest.TestCase):
    def setUp(self):
        self.stop=threading.Event();self.register=Mock()
        self.manager=jarvis.AutoConnection(lambda:dict(DATA),self.register,self.stop,interval=60)

    def tearDown(self):self.manager.close()

    def test_offline_start_recovers_with_metadata_only(self):
        with patch.object(jarvis,'catalogue',side_effect=[providers.ProviderTransportError('Provider connection failed: ConnectionRefusedError'),['fixture:1b']]) as discover:
            self.manager.refresh_once()
            self.assertEqual(self.manager.snapshot()['status'],'offline');self.register.assert_not_called()
            self.assertTrue(jarvis.fallback_enabled({'endpoint':ADDRESS}))
            self.manager.refresh_once()
            self.assertEqual(self.manager.snapshot()['status'],'available')
            self.assertEqual(discover.call_count,2);self.register.assert_called_once()
        self.assertNotIn(DATA['token'],str(self.manager.snapshot()))

    def test_explicit_disconnect_prevents_reconnection(self):
        self.manager.pause()
        with patch.object(jarvis,'catalogue') as discover:self.manager.refresh_once();discover.assert_not_called()
        self.assertEqual(self.manager.snapshot()['status'],'paused')
        self.assertFalse(jarvis.fallback_enabled({'endpoint':ADDRESS}))

    def test_saved_identity_is_passed_to_discovery_without_public_status_exposure(self):
        identity='/synthetic/home/.ssh/private-key'
        self.manager.load=lambda:{**DATA,'ssh_identity':identity}
        with patch.object(jarvis,'catalogue',return_value=['fixture:1b']) as discover:
            self.manager.refresh_once()
        self.assertEqual(discover.call_args.kwargs['ssh_identity'],identity)
        self.assertEqual(self.register.call_args.args[0]['ssh_identity'],identity)
        self.assertNotIn(identity,str(self.manager.snapshot()))

    def test_disconnected_during_discovery_cannot_publish_stale_result(self):
        def discover(*args,**kwargs):
            self.manager.pause()
            self.assertTrue(kwargs['stop_check']())
            return ['fixture:1b']
        with patch.object(jarvis,'catalogue',side_effect=discover):self.manager.refresh_once()
        self.register.assert_not_called();self.assertEqual(self.manager.snapshot()['status'],'paused')

    def test_missing_or_disabled_configuration_never_connects(self):
        for load,status in ((Mock(side_effect=FileNotFoundError()),'unconfigured'),
                            (lambda:{**DATA,'auto_connect':False},'disabled')):
            manager=jarvis.AutoConnection(load,self.register,self.stop)
            with patch.object(jarvis,'catalogue') as discover:manager.refresh_once();discover.assert_not_called()
            self.assertEqual(manager.snapshot()['status'],status)

    def test_authentication_and_tls_failures_do_not_silently_enable_fallback(self):
        for message in ('JARVIS discovery failed (HTTP 401)','JARVIS TLS identity verification failed'):
            with patch.object(jarvis,'catalogue',side_effect=providers.ProviderTransportError(message)):
                self.manager.refresh_once()
            self.assertFalse(jarvis.fallback_enabled({'endpoint':ADDRESS}))

    def test_manual_fallback_choice_survives_background_refresh(self):
        self.manager.manual(['fixture:1b'],saved=True,auto_fallback=False)
        with patch.object(jarvis,'catalogue',return_value=['fixture:1b']):self.manager.refresh_once()
        self.assertFalse(self.register.call_args.args[0]['auto_fallback'])

    def test_owned_thread_stops_without_an_extra_connection(self):
        completed=threading.Event()
        def discover(*args,**kwargs):completed.set();return ['fixture:1b']
        with patch.object(jarvis,'catalogue',side_effect=discover) as discovery:
            self.manager.start();self.assertTrue(completed.wait(2))
            self.assertTrue(self.manager.close());self.assertEqual(discovery.call_count,1)

    def test_shutting_down_during_discovery_does_not_touch_closed_storage(self):
        def discover(*args,**kwargs):self.stop.set();return ['fixture:1b']
        with patch.object(jarvis,'catalogue',side_effect=discover):self.manager.refresh_once()
        self.register.assert_not_called()

