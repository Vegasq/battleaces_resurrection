"""Isolated Windows publisher and download checks. No network or real release key."""
import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uuid

from tools import build_client_installer as builder


@unittest.skipUnless(os.name == 'nt', 'Windows launcher and key store')
class UpdateTests(unittest.TestCase):
    def test_publisher_and_download(self):
        repo = builder.ROOT
        local = repo/'local'
        local.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=local) as folder:
            root = Path(folder)
            for source in builder.SOURCES:
                if source.endswith('UpdateKey.txt'):
                    continue
                (root/source).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(repo/source, root/source)
            container = 'BattleAcesUpdateTest.' + uuid.uuid4().hex
            tool = 'tools/sign_launcher_update.ps1'
            original = (repo/tool).read_text()
            self.assertEqual(original.count('BattleAcesResurrection.Launcher.Release.v1'), 1)
            (root/tool).write_text(original.replace('BattleAcesResurrection.Launcher.Release.v1', container))
            exe = root/'BattleAces-Launcher-1.2.3.exe'
            exe.write_bytes(b'signed download fixture')
            setup = dict(file=exe.name, bytes=exe.stat().st_size, sha256=hashlib.sha256(exe.read_bytes()).hexdigest())
            manifest = dict(schema=1, version='1.2.3', product='combined', source=dict(dirty=False),
                            artifacts=dict(setup=setup))
            (root/'release-manifest.json').write_text(json.dumps(manifest))

            def run(*args, check=True):
                result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', *args],
                                        cwd=root, capture_output=True, text=True, timeout=40)
                if check:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result
            try:
                run(root/tool, '-Initialize')
                run(root/tool, '-ReleaseDirectory', root)
                out = root/'local/build'
                with patch.object(builder, 'ROOT', root):
                    builder.build(out)
                test = run(repo/'tests/launcher_update.ps1', root, check=False)
                self.assertEqual(test.returncode, 0, test.stdout + test.stderr)
                exe.write_bytes(b'unverified replacement')
                self.assertNotEqual(run(root/tool, '-ReleaseDirectory', root, check=False).returncode, 0)
            finally:
                run(repo/'tests/launcher_update.ps1', root, '-RemoveContainer', container)
