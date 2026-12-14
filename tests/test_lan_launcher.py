"""The launcher's host session only controls its own foreground server."""
import asyncio
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from client_patch.installer import HostSession as lan
from server.configuration import ConfigurationError


class LanSessionTests(unittest.TestCase):
    def test_addresses_and_limits(self):
        for address in ('10.0.1.2', '172.31.1.1', '192.168.1.7', '127.0.0.1'):
            options = lan.options(address, 47625, 3)
            self.assertEqual(options['listen_host'], address)
            self.assertFalse(options['upnp_port_mapping'])
            self.assertEqual(options['dashboard_port'], 0)
        for address in ('0.0.0.0', '172.32.0.1', 'example.test', '203.0.113.18'):
            with self.assertRaises(ValueError):
                lan.options(address, 47623, 4)
        for port, limit in ((0, 4), (65536, 1), (47623, 0), (47625, 65)):
            with self.assertRaises(ConfigurationError):
                lan.options('127.0.0.1', port, limit)

    def test_first_run_uses_lan_defaults_and_reuse_never_overwrites_settings(self):
        def initialize(path, assets):
            value = dict(schema=2, access_mode='rc-open', listen_host='0.0.0.0',
                         listen_port=47623, upnp_port_mapping=True, assets_directory='../assets',
                         data_directory='../data', certificate_file='private/server.pem',
                         private_key_file='private/server.key', credential_directory=None,
                         max_rooms=4, input_window=6, diagnostic_audit=False, log_max_bytes=8388608,
                         log_backups=4, allow_insecure_loopback=False)
            path.write_text(json.dumps(value))

        with tempfile.TemporaryDirectory() as folder, patch.object(lan.rc_host, 'initialize', side_effect=initialize) as init:
            root = Path(folder)
            (root/'config').mkdir()
            path = root/'config/host.json'
            settings = lan.options('192.168.1.8', 47625, 3)
            first = lan.configuration(root, settings)
            self.assertEqual(first.listen_port, 47625)
            self.assertFalse(first.upnp_port_mapping)
            self.assertEqual(json.loads(path.read_bytes())['listen_host'], '192.168.1.8')
            custom = dict(json.loads(path.read_bytes()), upnp_port_mapping=True, dashboard_port=47624)
            path.write_text(json.dumps(custom))
            original = path.read_bytes()
            second = lan.configuration(root, lan.options('127.0.0.1', 48000, 2))
            self.assertEqual((second.listen_host, second.listen_port, second.max_rooms), ('127.0.0.1', 48000, 2))
            self.assertFalse(second.upnp_port_mapping)
            self.assertEqual(second.private_key_file, first.private_key_file)
            self.assertEqual(original, path.read_bytes())
            init.assert_called_once()
            path.write_text(json.dumps(dict(custom, access_mode='invite', credential_directory='private/credentials')))
            with self.assertRaisesRegex(ConfigurationError, 'invite-only'):
                lan.configuration(root, settings)

    def test_control_pipe_closure_awaits_server_cleanup(self):
        started, stopped = threading.Event(), threading.Event()

        async def run(config, *, on_ready, package_version):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                stopped.set()

        with patch.object(lan.host, 'run', run):
            asyncio.run(asyncio.wait_for(lan.serve(None, 'test', lambda: started.wait(2)), 4))
        self.assertTrue(stopped.is_set())
