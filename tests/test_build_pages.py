import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import build_pages as site
from tools.audit_repository import inspect_content


def current():
    name = 'BattleAces-Installer-1.2.3.exe'
    return dict(tag_name='v1.2.3', draft=False, prerelease=False, assets=[
        dict(name=name, state='uploaded', size=29137920,
             browser_download_url=site.RELEASES + '/download/v1.2.3/' + name)])


class PagesTests(unittest.TestCase):
    def test_static_links_work_without_javascript(self):
        release = current()
        html = site.render(release)
        self.assertNotIn('@@', html)
        self.assertIn('29.1 MB', html)
        self.assertEqual(html.count(release['assets'][0]['browser_download_url']), 3)
        self.assertIn('be.sendsignal.cc', html)
        self.assertIn('build 37822', html)
        self.assertIn('https://discord.gg/WXCjxf4TXa', html)

    def test_prefer_launcher_and_keep_legacy_downloads(self):
        release = current()
        legacy = release['assets'][0]
        launcher = dict(legacy, name=legacy['name'].replace('Installer', 'Launcher'),
                        browser_download_url=legacy['browser_download_url'].replace('Installer', 'Launcher'))
        release['assets'].append(launcher)
        self.assertIs(site.stable_installer(release), launcher)
        self.assertEqual(site.render(release).count(launcher['browser_download_url']), 3)
        launcher['state'] = 'new'
        with self.assertRaises(ValueError):
            site.render(release)

    def test_reject_unreleased_versions_and_unexpected_assets(self):
        for change in [dict(draft=True), dict(prerelease=True), dict(tag_name='v1.2.3-rc1'),
                       dict(assets=[]), dict(assets=current()['assets'] * 2)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                site.render(dict(current(), **change))
        for change in [dict(browser_download_url='https://example.org/installer'),
                       dict(name='other.exe'), dict(size=0), dict(state='new')]:
            release = current()
            release['assets'][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                site.render(release)

    def test_only_verified_installer_and_game_icon(self):
        with TemporaryDirectory() as folder, patch.object(site, 'icon_group') as read_icon:
            path = Path(folder) / 'setup.exe'
            path.write_bytes(b'example')
            release = current()
            with self.assertRaisesRegex(ValueError, 'Installer'):
                site.game_icon(path, release)
            read_icon.assert_not_called()
            release['assets'][0].update(size=7, digest='sha256:' + hashlib.sha256(b'example').hexdigest())
            read_icon.return_value = b'other'
            with self.assertRaisesRegex(ValueError, 'icon'):
                site.game_icon(path, release)
            read_icon.assert_called_once_with(path, 32512)

    @patch.object(site, 'game_icon', return_value=b'game icon')
    def test_art_verification_and_isolated_output(self, _icon):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'image').write_bytes(b'example')
            (root / 'private.txt').write_text('keep out')
            digest = hashlib.sha256(b'example').hexdigest()
            output = root / 'website'
            with patch.object(site, 'ART', {'logo.png': ('image', 'unused', digest)}):
                site.build(current(), output, root/'setup.exe', root)
                self.assertEqual({p.name for p in output.iterdir()},
                                 {'index.html', 'battle-aces.ico', 'logo.png', 'site.css', 'site.js'})
                self.assertEqual((output / 'index.html').read_text(encoding='utf-8').count('battle-aces.ico'), 2)
                with self.assertRaises(ValueError):
                    site.build(current(), output, root/'setup.exe', root)
                (root / 'image').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'artwork'):
                    site.build(current(), root / 'bad', root/'setup.exe', root)
                self.assertFalse((root / 'bad').exists())

    def test_source_audit_allows_only_reviewed_site_paths(self):
        for name in ['index.html', 'site.css', 'site.js']:
            path = 'deploy/pages/' + name
            self.assertFalse(inspect_content(path, (site.SOURCE / name).read_bytes()))
            self.assertTrue(inspect_content(path, b'MZbinary'))
            self.assertTrue(inspect_content(path, b'ghp_' + b'a'*30))
        for name in ['private.html', 'private.js', 'logo.png', 'battle-aces.ico', 'mark.svg', 'nested/site.css']:
            self.assertTrue(inspect_content('deploy/pages/' + name, b'example'))
