"""Exercise the two-product installer without running setup or connecting to a game."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zipfile
from unittest import mock

from tools import build_client_installer as builder


class CombinedSetupTests(unittest.TestCase):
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
        self.assertEqual(original_reader(output/'Install Battle Aces.exe', 32512), icon)
        self.assertFalse((output/'setup.ico').exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows Forms')
    def test_combined_tabs_defaults_and_values(self):
        output = self.folder/'combined'
        receipt = builder.build(output, self.client, server_payload=self.server)
        self.assertEqual(receipt['product'], 'combined')
        self.assertNotEqual(receipt['payload_sha256'], receipt['server_payload_sha256'])
        program = self.folder/'tabs.exe'
        csc = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([csc,'/nologo','/target:exe','/reference:System.Windows.Forms.dll',
                        '/reference:System.Drawing.dll','/out:'+str(program),
                        Path(__file__).with_name('installer_tabs.cs')], check=True, timeout=35)
        result = subprocess.run([program,output/'Install Battle Aces.exe','1.2-test'],
                                timeout=25, check=True, capture_output=True)
        self.assertIn(b'PASS Client default', result.stdout)
