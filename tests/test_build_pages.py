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

    def test_art_verification_and_isolated_output(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'image').write_bytes(b'example')
            (root / 'private.txt').write_text('keep out')
            digest = hashlib.sha256(b'example').hexdigest()
            output = root / 'website'
            with patch.object(site, 'ART', {'logo.png': ('image', 'unused', digest)}):
                site.build(current(), output, root)
                self.assertEqual({p.name for p in output.iterdir()},
                                 {'index.html', 'mark.svg', 'logo.png', 'site.css', 'site.js'})
                with self.assertRaises(ValueError):
                    site.build(current(), output, root)
                (root / 'image').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'artwork'):
                    site.build(current(), root / 'bad', root)
                self.assertFalse((root / 'bad').exists())

    def test_source_audit_allows_only_reviewed_site_paths(self):
        for name in ['index.html', 'site.css', 'site.js', 'mark.svg']:
            path = 'deploy/pages/' + name
            self.assertFalse(inspect_content(path, (site.SOURCE / name).read_bytes()))
            self.assertTrue(inspect_content(path, b'MZbinary'))
            self.assertTrue(inspect_content(path, b'ghp_' + b'a'*30))
        for name in ['private.html', 'private.js', 'logo.png', 'nested/site.css']:
            self.assertTrue(inspect_content('deploy/pages/' + name, b'example'))
