"""Focused checks for the transient unified-client offline launch switch."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import package_client
from client_patch.transport import client


class OfflineClientTests(unittest.TestCase):
    def test_offline_skips_saved_server_resolution_and_status_without_mutating_settings(self):
        saved = dict(schema=4, game_directory='C:/game', display_name='Player', local_profile='keep_me',
                     fullscreen=False, solo_ai_host='server', server_host='example.invalid',
                     server_port=47623, server_name='example.invalid', ca_bundle='ca.pem',
                     credential_file='identity.json', room='friends')
        with tempfile.TemporaryDirectory() as temp:
            config_path = Path(temp) / 'client.json'
            observed = {}

            async def capture(config, remote, options):
                observed.update(config=config, remote=remote, options=options)
                with self.assertRaises(client.RemoteUnavailable):
                    await remote()
                return 0

            with mock.patch.object(client, 'prepare_settings', return_value=dict(saved)), \
                 mock.patch('client_patch.transport.rc_setup.Resolver', side_effect=AssertionError('resolver used')) as resolver, \
                 mock.patch.object(client.launcher, 'read_json', side_effect=AssertionError('server config reread')), \
                 mock.patch.object(client.launcher, 'launch', side_effect=capture):
                self.assertEqual(client.main(['--config', str(config_path), '--offline', '--replay', 'saved.rep']), 0)

            resolver.assert_not_called()
            self.assertEqual(saved['solo_ai_host'], 'server')
            self.assertEqual(observed['config']['local_profile'], 'keep_me')
            self.assertFalse(observed['config']['fullscreen'])
            self.assertEqual(observed['config']['solo_ai_host'], 'local')
            self.assertFalse(observed['options'].client_status)
            self.assertEqual(observed['options'].client_server_label, '')
            self.assertTrue(observed['options'].offline)
            with mock.patch('client_patch.transport.launcher.native_storage_preflight', return_value='keep_me'), \
                 mock.patch('client_patch.transport.launcher.verify_game'):
                from client_patch.transport import launcher
                game_config = dict(observed['config'], game_directory=Path('C:/game'))
                argv = launcher.game_arguments(game_config, None, 77, observed['options'])
                self.assertIn('-play-offline', argv)
                self.assertIn('-local-profile=keep_me', argv)
                self.assertIn('-screen-fullscreen', argv)
                self.assertIn('0', argv)
                self.assertIn('-local-cosmetics-experimental', argv)
                self.assertIn('-public-queue-experimental', argv)
                self.assertIn('-replay-file=' + str(Path('saved.rep').resolve()), argv)
            self.assertFalse(config_path.exists())

    def test_next_normal_launch_uses_saved_server_resolver(self):
        saved = dict(schema=4, game_directory='C:/game', display_name='Player', local_profile='keep_me',
                     fullscreen=True, solo_ai_host='server', server_host='example.invalid',
                     server_port=47623, server_name='example.invalid', ca_bundle='ca.pem',
                     credential_file='identity.json', room='friends')
        with tempfile.TemporaryDirectory() as temp:
            config_path = Path(temp) / 'client.json'
            resolver = object()
            observed = {}

            async def capture(config, remote, options):
                observed.update(config=config, remote=remote, options=options)
                return 0

            with mock.patch.object(client, 'prepare_settings', return_value=dict(saved)), \
                 mock.patch('client_patch.transport.rc_setup.Resolver', return_value=resolver) as make_resolver, \
                 mock.patch.object(client.launcher, 'read_json', return_value=saved), \
                 mock.patch.object(client.launcher, 'launch', side_effect=capture):
                self.assertEqual(client.main(['--config', str(config_path)]), 0)

            make_resolver.assert_called_once()
            self.assertIs(observed['remote'], resolver)
            self.assertEqual(observed['config']['solo_ai_host'], 'server')
            self.assertTrue(observed['options'].client_status)
            self.assertFalse(observed['options'].offline)

    def test_package_start_forwards_offline_only_when_requested(self):
        with mock.patch.object(package_client, 'verify', return_value={}):
            with mock.patch('client_patch.transport.client.main', return_value=0) as start:
                self.assertEqual(package_client.main(['start', '--config', 'settings.json', '--game', 'C:/game', '--offline']), 0)
                self.assertIn('--offline', start.call_args.args[0])
                self.assertEqual(package_client.main(['start', '--config', 'settings.json', '--game', 'C:/game']), 0)
                self.assertNotIn('--offline', start.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
