"""The launcher's host session only controls its own foreground server."""
import asyncio
import json
from pathlib import Path
import tempfile
import threading
import unittest
from types import SimpleNamespace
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

    def test_status_counts_only_authenticated_peers_and_never_exports_identifiers(self):
        status = lan.LiveStatus()
        server = SimpleNamespace(match_observer=None, peers=[
            SimpleNamespace(profile_id='private_name', closed=False),
            SimpleNamespace(profile_id='gone', closed=True),
            SimpleNamespace(profile_id=None, closed=False)],
            rooms={i: SimpleNamespace(state=state) for i, state in
                   enumerate(('lobby', 'preparing', 'loading', 'running', 'closed'))})
        status.attach(server)
        self.assertEqual(status.line(), 'BA_LAN_STATUS 1 1 2 -1 0')
        server.match_observer(None, 'worker_started', {'elapsed_ms': 1216, 'worker_pid': 12345})
        server.match_observer(None, 'match_aborted', {'reason': 'private_name'})
        self.assertEqual(status.line(), 'BA_LAN_STATUS 1 1 2 1216 6')
        server.match_observer(None, 'match_aborted', {'reason': 'public player disconnected'})
        self.assertEqual(status.line(), 'BA_LAN_STATUS 1 1 2 1216 5')
        server.match_observer(None, 'match_aborted', {'reason': 'world loading timeout'})
        self.assertEqual(status.line(), 'BA_LAN_STATUS 1 1 2 1216 2')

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

    def test_native_restart_on_same_port_with_two_players(self):
        import os
        import secrets
        import socket
        import ssl
        from server import admission, protocol as wire, community_protocol as community
        if os.environ.get('BA_RUN_NATIVE_WORKER_TESTS') != '1' or os.name != 'nt':
            self.skipTest('requires Windows and private worker assets')

        async def cycle(config):
            stop = threading.Event()
            status = lan.LiveStatus()
            writers = []
            with patch.object(lan, 'LiveStatus', return_value=status):
                task = asyncio.create_task(lan.serve(config, '0.7.0', lambda: stop.wait(60)))
                try:
                    async with asyncio.timeout(45):
                        while status.server is None:
                            if task.done():
                                await task
                                self.fail('host stopped before ready')
                            await asyncio.sleep(.05)
                        self.assertEqual(status.line(), 'BA_LAN_STATUS 0 0 0 -1 0')
                        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                        context.check_hostname = False  # Pin this disposable host's certificate.
                        context.load_verify_locations(cafile=str(config.certificate_file))
                        for i in range(2):
                            reader, writer = await asyncio.open_connection(
                                config.listen_host, config.listen_port, ssl=context)
                            writers.append(writer)
                            player = await admission.authenticate_client(
                                reader, writer, 'ba1_' + secrets.token_urlsafe(32), rc_open=True)
                            writer.write(wire.encode(community.HELLO, community.hello(player, f'Tester{i}')))
                            self.assertEqual((await wire.receive(reader))[0], community.WELCOME)
                        self.assertEqual(status.line(), 'BA_LAN_STATUS 2 0 0 -1 0')
                        await asyncio.sleep(1.1)
                finally:
                    stop.set()
                    try:
                        await asyncio.wait_for(task, 10)
                    finally:
                        for writer in writers:
                            writer.close()
                            await writer.wait_closed()
            with socket.socket() as probe:
                probe.bind((config.listen_host, config.listen_port))

        with tempfile.TemporaryDirectory() as folder, socket.socket() as reserve:
            root = Path(folder)
            path = root / 'config/host.json'
            lan.rc_host.initialize(path, Path(os.environ['BA_WORKER_TEST_ASSETS']))
            original = path.read_bytes()
            reserve.bind(('127.0.0.1', 0))
            settings = lan.options(*reserve.getsockname(), 4)
            reserve.close()
            for _ in range(2):
                asyncio.run(cycle(lan.configuration(root, settings)))
                self.assertEqual(path.read_bytes(), original)

    def test_managed_stop_requires_pause_current_session_and_confirmed_count(self):
        from server import host

        async def check(root):
            cleaned = asyncio.Event()
            peer = SimpleNamespace(profile_id='private', closed=False)

            async def run(config, *, on_server, package_version):
                on_server(SimpleNamespace(peers=[peer]))
                try:
                    await asyncio.Future()
                finally:
                    cleaned.set()

            status = root / 'community.status'
            with patch.object(host, 'run', run):
                task = asyncio.create_task(host.serve_managed(SimpleNamespace(listen_port=47623), '0.7.0', root))
                try:
                    async with asyncio.timeout(8):
                        while not status.exists():
                            await asyncio.sleep(.01)
                        ident, port, players = status.read_text().split()
                        self.assertEqual((port, players), ('47623', '1'))
                        self.assertEqual(len(ident), 32)
                        current = root / (ident + '.stop')
                        current.write_text('1')
                        await asyncio.sleep(1.1)
                        self.assertFalse(task.done())
                        current.write_text('0')
                        (root / 'disabled').touch()
                        (root / ('f'*32 + '.stop')).write_text('1')
                        await asyncio.sleep(1.1)
                        self.assertFalse(task.done())
                        current.write_text('1')
                        await task
                        self.assertTrue(cleaned.is_set())
                        self.assertFalse(status.exists())
                        self.assertTrue((root / 'disabled').exists())
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        with tempfile.TemporaryDirectory() as folder:
            asyncio.run(check(Path(folder)))
