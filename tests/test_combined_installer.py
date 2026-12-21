"""Exercise the two-product installer without running setup or connecting to a game."""
import hashlib
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zipfile
import zlib
from unittest import mock

from tools import build_client_installer as builder


class CombinedSetupTests(unittest.TestCase):
    def test_blueprint_prices_match_native_bit_order(self):
        native = (builder.ROOT/'client_patch/src/contracts.hpp').read_text(encoding='utf-8')
        launcher = (builder.ROOT/'client_patch/installer/AiProfile.cs').read_text(encoding='utf-8')
        rows = native.split('constexpr Unit units[]={')[1].split('};')[0]
        prices = launcher.split('BlueprintPrices = {')[1].split('};')[0]
        self.assertEqual(re.findall(r'"[,]([0-9]+)}', rows), re.findall(r'[0-9]+', prices))

    def setUp(self):
        local = builder.ROOT / 'local'
        local.mkdir(exist_ok=True)
        workspace = tempfile.TemporaryDirectory(dir=local)
        self.addCleanup(workspace.cleanup)
        self.folder = Path(workspace.name)
        self.client = self.archive('client')
        self.server = self.archive('server')

    def archive(self, product, version='1.2-test'):
        path = self.folder / (product+'.zip')
        metadata = dict(product=product, versions=dict(package=version), source=dict(revision='0'*40, dirty=False))
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(f'battleaces-{product}-win64/package-manifest.json', json.dumps(metadata))
        return path

    def test_changelog_matches_package_and_excludes_previous_entries_from_release_body(self):
        from server.client_compatibility import PACKAGE_VERSION
        from tools.release_notes import release_notes
        body = release_notes()
        self.assertIn('BattleAces-Launcher-' + PACKAGE_VERSION + '.exe', body)
        base = PACKAGE_VERSION.rsplit('.', 1)[0]+'.0'
        fragment = '' if base == PACKAGE_VERSION else '#patch-'+PACKAGE_VERSION
        self.assertIn(f'https://battleaces.c0ffee.dev/updates/{base}/{fragment})', body)
        self.assertIn('https://discord.gg/WXCjxf4TXa', body)
        self.assertIn('**Save Changes**', body)
        self.assertIn('Online play requires the same release', body)
        self.assertNotIn('existing 0.5.0 or 0.6.0 server folder', body)
        self.assertIn('release-manifest.json.sig', body)
        self.assertNotIn('Install / Update', body)
        self.assertIn('### Since ', body)
        text = '## 1.2\n\n### Since 1.1\n\n- **Play** Click Play.\n\n## 1.1\nOld change'
        self.assertNotIn('Old change', builder.current_changes(text, '1.2'))
        self.assertEqual(builder.current_changes(text, '1.2-rc1'), builder.current_changes(text, '1.2'))
        with self.assertRaisesRegex(ValueError, 'stable releases'):
            builder.current_changes(text.replace('Since 1.1', 'Since 1.2-rc1'), '1.2')
        with self.assertRaisesRegex(ValueError, 'stable releases'):
            builder.current_changes(text.replace('## 1.1', '## 1.1-rc2'), '1.2')
        with self.assertRaisesRegex(ValueError, 'CHANGELOG'):
            builder.current_changes(text, '1.3')
        with self.assertRaisesRegex(ValueError, 'previous'):
            builder.current_changes('## 1.2\n- **Play** Click Play.', '1.2')
        with self.assertRaisesRegex(ValueError, 'bold'):
            builder.current_changes('## 1.2\n### Since 1.1\n- Play', '1.2')

    def test_pair_rejects_mixed_versions_or_product(self):
        with self.assertRaisesRegex(ValueError, 'same version'):
            builder.build(self.folder/'wrong', self.client, server_payload=self.archive('server','1.1'))
        with self.assertRaisesRegex(ValueError, 'layout'):
            builder.build(self.folder/'duplicate', self.client, server_payload=self.client)
        with self.assertRaisesRegex(ValueError, 'requires separate'):
            builder.build(self.folder/'single', server_payload=self.server)

    @unittest.skipUnless(os.name == 'nt', 'Windows icon resources')
    def test_installer_embeds_all_reviewed_icon_sizes(self):
        # Authored solid-color test icons. The game is not needed on CI.
        directory = bytearray(struct.pack('<HHH', 0, 1, 2))
        pixels = bytearray()
        for size in (16, 32):
            bitmap = struct.pack('<IiiHH6I', 40, size, size*2, 1, 32, 0, 0, 0, 0, 0, 0)
            bitmap += bytes([32, 64, 192, 255]) * (size*size) + bytes(size*4)
            directory += struct.pack('<4BHHII', size, size, 0, 0, 1, 32, len(bitmap), 38+len(pixels))
            pixels += bitmap
        icon = bytes(directory + pixels)
        digest = hashlib.sha256(icon).hexdigest()
        original_reader = builder.icon_group
        def read(path, group):
            return icon if group == 103 else original_reader(path, group)
        with mock.patch.object(builder, 'icon_group', side_effect=read):
            with self.assertRaisesRegex(ValueError, 'original Battle Aces'):
                builder.build(self.folder/'wrong-icon', game_exe='fixture')
            with mock.patch.object(builder, 'GAME_ICON_SHA256', digest):
                output = self.folder/'branded'
                receipt = builder.build(output, self.client, server_payload=self.server, game_exe='fixture')
        self.assertEqual(receipt['icon_sha256'], digest)
        self.assertEqual(original_reader(output/'Battle Aces Launcher.exe', 32512), icon)
        self.assertFalse((output/'setup.ico').exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows Forms')
    def test_update_button_and_complete_github_changes(self):
        from tools.release_notes import release_notes
        notes = release_notes().split("## What's changed\n\n", 1)[1].split('\n\n## Files and verification', 1)[0]
        expected = self.folder/'changes.txt'
        expected.write_bytes(notes.encode('utf-8'))
        output = self.folder/'combined'
        builder.build(output, self.client, server_payload=self.server)
        program = self.folder/'releases.exe'
        csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([csc, '/nologo', '/target:exe', '/reference:System.Windows.Forms.dll',
                        '/reference:System.Drawing.dll', '/out:'+str(program),
                        Path(__file__).with_name('installer_releases.cs')], check=True, timeout=35)
        subprocess.run([program, output/'Battle Aces Launcher.exe', expected], check=True, timeout=30)

    @unittest.skipUnless(os.name == 'nt', 'Windows Forms')
    def test_one_launcher_across_renamed_copies_and_early_second_launch(self):
        output = self.folder/'single-launcher'
        builder.build(output, self.client, server_payload=self.server)
        program = self.folder/'instance.exe'
        csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([csc, '/nologo', '/target:exe', '/reference:System.Windows.Forms.dll',
                        '/out:'+str(program), Path(__file__).with_name('installer_instance.cs')],
                       check=True, timeout=35)
        subprocess.run([program, output/'Battle Aces Launcher.exe'], check=True, timeout=30)

    @unittest.skipUnless(os.name == 'nt', 'Windows Forms')
    def test_launcher_copy_survives_download_removal_and_reinstall(self):
        output = self.folder/'download'
        builder.build(output, self.client, server_payload=self.server)
        source = output/'Battle Aces Launcher.exe'
        program = self.folder/'check.exe'
        csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([csc, '/nologo', '/target:exe', '/reference:Microsoft.CSharp.dll',
                        '/out:'+str(program), Path(__file__).with_name('launcher_location.cs')],
                       check=True, timeout=35)
        game = self.folder/'Game copy'
        subprocess.run([program, source, game], check=True, timeout=30)
        target = Path((game/'installed.txt').read_text(encoding='utf-8-sig'))
        self.assertEqual(target.read_bytes(), source.read_bytes())
        source.unlink()
        subprocess.run([program, target, game, 'reinstall'], check=True, timeout=30)

    @unittest.skipUnless(os.name == 'nt', 'Windows Forms')
    def test_combined_tabs_defaults_and_values(self):
        output = self.folder/'combined'
        receipt = builder.build(output, self.client, server_payload=self.server)
        self.assertEqual(receipt['product'], 'combined')
        self.assertEqual(receipt['editor_sdk_sha256'], builder.WEBVIEW_SHA256)
        self.assertNotEqual(receipt['payload_sha256'], receipt['server_payload_sha256'])
        program = self.folder/'tabs.exe'
        csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([csc,'/nologo','/target:exe','/reference:System.Windows.Forms.dll',
                        '/reference:System.Drawing.dll','/out:'+str(program),
                        Path(__file__).with_name('installer_tabs.cs')], check=True, timeout=35)
        result = subprocess.run([program,output/'Battle Aces Launcher.exe','1.2-test'],
                                timeout=25, check=True, capture_output=True)
        self.assertIn(b'PASS Client default', result.stdout)

    @unittest.skipUnless(os.name == 'nt', 'Windows Forms')
    def test_play_only_launches_matching_active_install(self):
        from tools.game_installer import launcher_bytes
        csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        program = self.folder/'play.exe'
        subprocess.run([csc, '/nologo', '/target:exe', '/reference:System.Windows.Forms.dll',
                        '/reference:System.Drawing.dll', '/out:'+str(program),
                        Path(__file__).with_name('installer_play.cs')], check=True, timeout=35)
        files = {'program/runtime/python.exe': program.read_bytes(),
                 'program/app/tools/package_client.py': b'fixture',
                 'program/client-helper/BattleAcesOffline.dll': b'fixture'}
        metadata = dict(product='client', versions=dict(package='1.2-test'),
                        source=dict(revision='0'*40, dirty=False),
                        files={k: dict(bytes=len(v),sha256=hashlib.sha256(v).hexdigest()) for k,v in files.items()})
        manifest = json.dumps(metadata).encode()
        with zipfile.ZipFile(self.client, 'w') as archive:
            archive.writestr('battleaces-client-win64/package-manifest.json', manifest)
        output = self.folder/'combined'
        builder.build(output, self.client, server_payload=self.server)
        game = self.folder/'Test Game'
        state = game/'.battleaces-resurrection'
        identity = hashlib.sha256(manifest).hexdigest()[:20]
        runtime = state/'client-runtime'/identity
        for key, value in files.items():
            (runtime/key).parent.mkdir(parents=True,exist_ok=True)
            (runtime/key).write_bytes(value)
        (runtime/'package-manifest.json').write_bytes(manifest)
        config = state/'client-config.json'
        config.write_text(json.dumps(dict(schema=4,game_directory=str(game),display_name='Player',
                                         room='community',fullscreen=True,solo_ai_host='local',
                                         server_host='play.invalid',server_port=47625,local_profile='offline_test')))
        digest = hashlib.sha256(b'fixture').hexdigest()
        parts = {name:dict(installed_sha256=digest) for name in ('GameAssembly.dll','UnityPlayer.dll')}
        (state/'patch-manifest.json').write_text(json.dumps(dict(helper_sha256=digest,components=parts)))
        for key in (*parts,'Battle Aces.exe','BattleAcesOffline.dll','play-test.fixture'):
            (game/key).write_bytes(b'fixture')
        (game/'Start Battle Aces.cmd').write_bytes(launcher_bytes(runtime.relative_to(game).as_posix()))
        # Authored wire fixtures. Never run a game or use a real recording.
        from server.protobuf_wire import field_bytes as blob, field_uint as number
        def recording(version):
            config = b''
            for i, name in enumerate(('A', 'B', 'C', 'D')):
                player = blob(1, blob(2, name.encode()))
                config += blob(2, number(1, i) + blob(2, player) + number(4, i % 2))
            config += blob(4, blob(2, b'RGame2v2.unity')) + blob(33, blob(1, version)) + number(36, 5)
            frames = b''.join(blob(2, number(1, i)) for i in range(1300))
            data = blob(1, blob(1, config) + blob(2, b'setup')) + frames
            compressor = zlib.compressobj(wbits=-15)
            return compressor.compress(data) + compressor.flush()
        library = state/'profiles/offline_test/AutoSaveReplays'
        library.mkdir(parents=True)
        (library/'incomplete.rep').write_bytes(b'\x07')
        (library/'other build.rep').write_bytes(recording(b'37700'))
        selected = library/'A & C vs B and D.rep'
        selected.write_bytes(recording(b'37822'))
        (library/'notes.txt').write_bytes(b'unrelated')
        other = state/'profiles/default/AutoSaveReplays'
        other.mkdir(parents=True)
        (other/'wrong profile.rep').write_bytes(selected.read_bytes())
        subprocess.run([program,output/'Battle Aces Launcher.exe',game], timeout=35,check=True)
        self.assertEqual(selected.read_bytes(), recording(b'37822'))
        self.assertEqual((game/'started.txt').read_text().splitlines(),
                         ['-I','-B','-m','tools.package_client','start','--config',str(config)])
