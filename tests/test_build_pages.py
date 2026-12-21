import hashlib
import json
from pathlib import Path
import re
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


def published(version, kind):
    tag = 'v' + version
    name = f'BattleAces-{kind}-{version}.exe'
    return dict(tag_name=tag, draft=False, prerelease=False, published_at='2026-12-15T17:00:00Z',
                assets=[dict(name=name, state='uploaded', size=31208960,
                             browser_download_url=f'{site.RELEASES}/download/{tag}/{name}')])


class PagesTests(unittest.TestCase):
    def test_timeline_sources_and_navigation(self):
        html = site.timeline_page()
        self.assertIn('href="../timeline/index.html" aria-current="page"', html)
        dates = re.findall(r'<time datetime="([^"]+)"', html)
        self.assertEqual(sorted(set(dates)), dates)
        self.assertEqual(dates[-1], '2025-05-23')
        self.assertEqual(len(dates), html.count('View original source'))
        self.assertEqual(len(dates), html.count('<article id="event-'))
        self.assertIn('timeline.js', html)
        self.assertNotIn('<select', html)
        self.assertNotIn('class="transport"', html)
        self.assertTrue({'2024-04-18', '2024-06-07', '2024-11-13', '2024-12-23',
                         '2025-04-28'}.issubset(dates))
        peaks = re.findall(r'<article id="event-([0-9-]+)">(?:(?!</article>).)*?'
                           r'class="steam-peak" href="https://steambase.io/games/battle-aces-beta/steam-charts">'
                           r'<strong>([0-9,]+)</strong>', html, re.S)
        self.assertEqual(peaks, [('2024-06-25', '637'), ('2024-11-07', '441'), ('2025-04-16', '598')])

    def test_artwork_credits(self):
        html = site.timeline_page()
        self.assertEqual(html.count('<figcaption><a href="https://'), len(site.timeline_events()))
        for event in site.timeline_events():
            self.assertIn(site.escape(event['image_credit']), html)
            self.assertIn(f'href="{site.escape(event["image_source"])}"', html)
        self.assertIn('href="../credits/index.html"', html)
        archive = site.archive_page()
        self.assertEqual(archive.count('Luke Mancini · Concept'), 13)
        self.assertEqual(archive.count('David Harrington · Concept'), 5)
        self.assertEqual(archive.count('Kevin Spangler ·'), 18)
        self.assertIn('Nic Reid · Legs', archive)
        self.assertIn('Ben Bickle · Base', archive)
        self.assertEqual(archive.count('data-credit="Luke Mancini"'), 5)
        self.assertEqual(archive.count('data-credit="Uncapped Games"'), 16)
        self.assertEqual(archive.count('· Battle Aces channel'), 15)

    def test_player_report(self):
        report = site.player_report(site.timeline_events())
        self.assertIn('href="players/index.html"', site.timeline_page())
        self.assertNotIn('timeline.js', report)
        self.assertIn('src="../../players.js"', report)
        self.assertIn('id="daily"', report)
        self.assertEqual(re.findall(r'</i>([0-9]+)</div>', report),
                         ['406', '637', '281', '443', '238', '441', '288', '598'])
        self.assertEqual(report.count('<small>Beta 1</small>'), 2)
        self.assertIn('width:100.00%', report)

    def test_daily_steamdb_series(self):
        script = (site.SOURCE / 'players.js').read_text(encoding='utf-8')
        peaks, averages = ([json.loads(row) for row in re.findall(key + r': (\[[0-9, ]+\])', script)]
                           for key in ('peaks', 'averages'))
        self.assertEqual([len(row) for row in peaks], [21, 12, 12])
        self.assertEqual([len(row) for row in averages], [21, 12, 12])
        for highs, means in zip(peaks, averages):
            self.assertTrue(all(0 < avg <= peak for avg, peak in zip(means, highs)))
        self.assertEqual([round(100 * (1 - row[6] / row[0])) for row in peaks], [28, 15, 65])
        self.assertEqual([round(100 * (1 - row[10] / row[1])) for row in peaks], [40, 40, 51])
        self.assertEqual([round(100 * (1 - row[10] / row[1])) for row in averages], [51, 43, 54])

    def test_unit_lore(self):
        self.assertIn('href="#units" data-section="Unit lore"', site.archive_page())
        files = site.lore_files()
        files['archive/index.html'] = site.archive_page().encode()
        pages = [name for name in files if name.endswith('.html') and name.count('/') == 1]
        self.assertEqual(len(pages), 9)
        portraits = {name.split('/')[-1][:-5] for name in files if name.endswith('.webp')}
        self.assertEqual(len(portraits), 52)
        for name in pages:
            html = files[name].decode()
            self.assertEqual(set(re.findall(r'data-unit="([^"]+)"', html)), portraits)
            self.assertEqual(html.count('<div class="story-text" hidden><p>'), 52)
            self.assertEqual(html.count('<option lang='), 18)
            self.assertIn('href="../archive/index.html" aria-current="page"', html)

    def test_archive_navigation_and_content(self):
        html = site.archive_page()
        self.assertIn('href="../archive/index.html" aria-current="page"', html)
        self.assertNotIn('href="../updates/index.html" aria-current', html)
        groups = json.loads((site.SOURCE / 'archive.json').read_text(encoding='utf-8'))
        for group in groups:
            key = group['id']
            self.assertIn(f'href="#{key}"', html)
            self.assertEqual(html.count(f'<section id="{key}"'), 1)
            self.assertTrue(group['items'])
            if group.get('gallery'):
                for item in group['items']:
                    self.assertEqual(item['url'], item['image'])
        self.assertEqual(html.count('<li>'), sum(len(g['items']) for g in groups))
        self.assertIn('collections.js', html)
        self.assertIn('gallery.js', html)

    def test_archive_card_escapes_text_and_requires_https(self):
        item = dict(title='<test>', credit='A & B', url='https://example.org/')
        self.assertIn('&lt;test&gt;', site.archive_card(item, False))
        with self.assertRaises(ValueError):
            site.archive_card(dict(item, image='file:///private'), False)

    def test_install_guide_and_links_match_the_public_executable(self):
        legacy = site.render(published('0.5.0', 'Installer'))
        self.assertIn('Install / Update', legacy)
        self.assertIn('BattleAces-Installer-0.5.0.exe', legacy)
        self.assertIn(f'/blob/{site.LEGACY_GUIDE}/README.md#host-a-game', legacy)
        self.assertIn('/releases/tag/v0.5.0', legacy)
        self.assertIn('updates/0.5.0/index.html', legacy)
        for text in ['0.6.0', 'id="activity"', 'Play Offline', 'Update To', '@@', '<!-- launcher -->']:
            self.assertNotIn(text, legacy)

        release = published('0.6.0', 'Launcher')
        home = site.render(release)
        self.assertEqual(home.count(release['assets'][0]['browser_download_url']), 3)
        for text in ['id="activity"', 'Play Offline', 'Update To', '/releases/tag/v0.6.0',
                     '/blob/v0.6.0/README.md#install-and-play', '/blob/v0.6.0/README.md#host-a-game',
                     'updates/0.6.0/index.html', 'What’s new in 0.6.0']:
            self.assertIn(text, home)
        for text in ['Install / Update', 'BattleAces-Installer', '@@', '<!-- installer -->']:
            self.assertNotIn(text, home)
        files = site.update_files(release['tag_name'], False, release['published_at'])
        for ref in re.findall(r'(?:href|src)="(updates/[^"]+)"', home):
            self.assertIn(ref, files)

    def test_team_homepage_and_update_ship_with_the_matching_launcher(self):
        previous = published('0.6.0', 'Launcher')
        for preview in (False, True):
            home = site.render(previous, preview=preview)
            self.assertNotIn('play-paths', home)
            self.assertNotIn('2 vs AI – Matched', home)
        release = published('0.7.0', 'Launcher')
        home = site.render(release)
        pages = site.update_files('v0.7.0', False, release['published_at'])
        article = pages['updates/0.7.0/index.html'].decode()
        self.assertIn(b'0.7.0/index.html', pages['updates/index.html'])
        self.assertNotIn('noindex', article)
        self.assertIn('What’s new in 0.7.0', home)
        self.assertIn('BattleAces-Launcher-0.7.0.exe', home)
        self.assertIn('2 vs AI – Matched', home)
        self.assertIn('2 vs AI – Matched', article)
        self.assertIn('beginner-070.webp', article)
        for anchor in ('team-play', 'difficulty', 'versions'):
            self.assertIn('href="updates/0.7.0/index.html#'+anchor+'"', home)
            self.assertIn('<section id="'+anchor+'"', article)
        for marker in ('@@', '<!-- teams -->', '<!-- classic -->'):
            self.assertNotIn(marker, home)

    def test_player_mmr_update_waits_for_matching_release(self):
        old = published('0.7.0', 'Launcher')
        new = published('0.7.1', 'Launcher')
        path = 'updates/0.7.1/index.html'
        self.assertNotIn(path, site.update_files(old['tag_name'], False, old['published_at']))
        self.assertNotIn('player-mmr-071', site.render(old))
        pages = site.update_files(new['tag_name'], False, new['published_at'])
        self.assertIn('What’s new in 0.7.1', site.render(new))
        self.assertNotIn(path, pages)
        parent = 'updates/0.7.0/index.html'
        self.assertNotIn(b'patch-0.7.1', site.update_files(old['tag_name'], False, old['published_at'])[parent])
        self.assertIn(parent+'#patch-0.7.1', site.render(new))
        self.assertIn(b'0.7.0/index.html#patch-0.7.1', pages['updates/index.html'])
        self.assertIn(b'id="patches"', pages[parent])
        self.assertIn(b'Save MMR', pages[parent])
        self.assertIn(b'id="patch-0.7.1-unit-deck"', pages[parent])
        self.assertIn(b'/releases/tag/v0.7.1', pages[parent])
        self.assertIn('updates/media/player-mmr-071.webp', pages)

    def test_server_report_stays_on_base_page_after_release(self):
        parent = 'updates/0.7.0/index.html'
        old = site.update_files('v0.7.1', False)
        self.assertNotIn(b'server-report-072', old[parent])
        new = site.update_files('v0.7.2', False, '2026-12-21T00:00:00Z')
        self.assertNotIn('updates/0.7.2/index.html', new)
        self.assertIn('updates/media/server-report-072.webp', new)
        self.assertLess(new[parent].index(b'id="patch-0.7.2"'), new[parent].index(b'id="patch-0.7.1"'))

    def test_multiple_patches_are_newest_first_with_unique_anchors(self):
        base = site.updates_for('v0.7.0', False)[0]
        patches = [dict(base, version='0.7.'+n) for n in ('2', '10')]
        with patch.object(site.json, 'loads', return_value=[*patches, base]):
            pages = site.update_files('v0.7.10', False)
        article = pages['updates/0.7.0/index.html'].decode()
        self.assertLess(article.index('id="patch-0.7.10"'), article.index('id="patch-0.7.2"'))
        ids = re.findall(r' id="([^"]+)"', article)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(pages['updates/index.html'].count(b'class="story"'), 1)

    def test_prerelease_links_and_feature_bookmarks_survive_publication(self):
        # Exercise the same transitions after the real catalog has been dated.
        catalog = json.loads((site.SOURCE / 'updates.json').read_text(encoding='utf-8'))
        story = next(p for p in catalog if p['version'] == '0.6.0')
        staged = dict(story, unlisted=True, prerelease=True)
        staged.pop('date', None)
        path = 'updates/0.6.0/index.html'
        with patch.object(site.json, 'loads', return_value=[staged]):
            preview = site.update_files('v0.5.0', False)[path].decode()
            public = site.update_files('v0.6.0', False, '2026-12-15T17:00:00Z')[path].decode()
        archived = dict(version='0.6.0', features=story['features'], date='2026-12-15')
        with patch.object(site.json, 'loads', return_value=[archived]):
            self.assertNotIn(path, site.update_files('v0.5.0', False))
            self.assertEqual(site.update_files('v0.6.1', False)[path].decode(), public)
        self.assertIn('View 0.6.0 prerelease', preview)
        self.assertNotIn('prerelease', public)
        self.assertIn('Get the stable patch', public)
        for article in (preview, public):
            self.assertIn('/releases/tag/v0.6.0', article)
            for anchor in ['progression', 'contracts', 'replays-060', 'hosting-060', 'play-060']:
                self.assertIn(f'<section id="{anchor}"', article)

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
            with patch.object(site, 'ART', {name: ('image', 'unused', digest) for name in site.ART}):
                site.build(current(), output, root/'setup.exe', root)
                self.assertEqual({p.name for p in output.iterdir()},
                                 {'index.html', 'battle-aces.ico', 'logo.png', 'arena.jpg', 'battle.jpg', 'site.css', 'site.js',
                                  'updates', 'updates.css', 'gallery.js', 'archive', 'archive.css', 'archive.js',
                                    'credits', 'timeline', 'timeline.css', 'timeline.js', 'players.css', 'players.js'})
                self.assertEqual((output / 'index.html').read_text(encoding='utf-8').count('battle-aces.ico'), 2)
                for page in output.rglob('*.html'):
                    html = page.read_text(encoding='utf-8')
                    self.assertNotIn('@@', html)
                    self.assertNotIn('/next/', html)
                    for ref in re.findall(r'(?:href|src)="([^"#]+)', html):
                        if not ref.startswith('https://'):
                            self.assertTrue((page.parent / ref).is_file(), (page, ref))
                with self.assertRaises(ValueError):
                    site.build(current(), output, root/'setup.exe', root)
                (root / 'image').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'artwork'):
                    site.build(current(), root / 'bad', root/'setup.exe', root)
                self.assertFalse((root / 'bad').exists())

    def test_public_archive_only_contains_published_features_and_screenshots(self):
        public = site.update_files('v0.5.0', False)
        self.assertIn('updates/0.5.0/index.html', public)
        self.assertIn(b'/releases/tag/v0.5.0', public['updates/0.5.0/index.html'])
        self.assertEqual(set(re.findall(rb'href="(\d+\.\d+\.\d+)/index\.html"', public['updates/index.html'])),
                         {b'0.4.0', b'0.5.0'})
        earlier = site.update_files('v0.4.0', False)
        self.assertIn('updates/0.4.0/index.html', earlier)
        self.assertNotIn('updates/0.5.0/index.html', earlier)
        self.assertNotIn('updates/media/desert.webp', earlier)

    def test_unlisted_preview_is_direct_only_until_stable(self):
        first, second = site.updates_for('v0.5.0', False)
        staged = dict(first, version='1.2.3', unlisted=True)
        del staged['date']
        path = 'updates/1.2.3/index.html'
        stamp = '2027-01-08T04:30:00Z'
        with patch.object(site.json, 'loads', return_value=[second, staged]):
            pages = site.update_files('v0.5.0', False, stamp)
            self.assertIn(b'Version 1.2.3</span> Preview', pages[path])
            self.assertIn(b'noindex', pages[path])
            self.assertIn('updates/media/setup.webp', pages)
            self.assertNotIn(b'1.2.3/', pages['updates/index.html'])
            self.assertNotIn(path, site.render(current()))
            self.assertIn(path, site.render(current(), preview=True))
            released = site.update_files('v1.2.3', False, stamp)
            self.assertNotIn(b'noindex', released[path])
            self.assertIn(b'1.2.3/index.html', released['updates/index.html'])
            self.assertIn(path, site.render(dict(current(), published_at=stamp)))

    def test_staged_article_requires_exact_stable_tag_and_publication_time(self):
        first, second = site.updates_for('v0.5.0', False)
        staged = dict(first, version='1.2.3')
        del staged['date']
        stamp = '2027-01-08T04:30:00Z'
        with patch.object(site.json, 'loads', return_value=[second, staged]):
            self.assertIn('href="updates/1.2.3/index.html"', site.render(current(), preview=True))
            self.assertNotIn('updates/1.2.3/', site.render(current()))
            for tag in ['v0.5.0', 'v1.2.4']:
                hidden = site.update_files(tag, False, stamp)
                self.assertNotIn(b'1.2.3', hidden['updates/index.html'])
                self.assertNotIn('updates/1.2.3/index.html', hidden)
                self.assertNotIn('updates/media/setup.webp', hidden)
            live = site.update_files('v1.2.3', False, stamp)
            self.assertIn(b'2027-01-08', live['updates/1.2.3/index.html'])
            self.assertIn('updates/media/setup.webp', live)
            self.assertIn('updates/1.2.3/index.html', site.render(dict(current(), published_at=stamp)))
            for flag in ['draft', 'prerelease']:
                with self.assertRaises(ValueError):
                    site.render(dict(current(), published_at=stamp, **{flag: True}))

    def test_local_preview_gallery_and_reviewed_images(self):
        pages = site.update_files('v999.999.999', True)
        catalog = json.loads((site.SOURCE/'updates.json').read_text(encoding='utf-8'))
        for item in catalog:
            key = item['version']
            base = site.base_version(key)
            html = pages['updates/'+base+'/index.html'].decode()
            self.assertIn((base+'/index.html').encode(), pages['updates/index.html'])
            count = sum(len(p['features']) for p in catalog if site.base_version(p['version']) == base)
            self.assertEqual(html.count(f'data-credit="{site.UPDATE_CREDIT}"'), count)
            self.assertEqual(html.count('data-shot '), count)
            if key == base:
                self.assertEqual('noindex' in html, 'date' not in item)
            else:
                self.assertIn('id="patch-'+key+'"', html)
            for feature in item['features']:
                name = feature['image']+'.webp'
                self.assertIn('href="../media/'+name+'"', html)
                self.assertIn('alt="'+site.escape(feature['alt'])+'"', html)
                webp = pages['updates/media/'+name]
                self.assertEqual(webp[8:12], b'WEBP')
                self.assertTrue(inspect_content('docs/media/updates/'+name, webp+b'x'))

    def test_untrusted_images_and_duplicate_releases_rejected(self):
        post = site.updates_for('v0.5.0', False)[0]
        with patch.object(site.json, 'loads', return_value=[post, post]):
            with self.assertRaisesRegex(ValueError, 'one article'):
                site.update_files('v0.5.0', False)
        with patch.object(site.json, 'loads', return_value=[post]):
            for invalid in ['" bad', post['features'][1]['image']]:
                post['features'][0]['anchor'] = invalid
                with self.assertRaisesRegex(ValueError, 'unique screenshot'):
                    site.update_files('v0.5.0', False)
            del post['features'][0]['anchor']
            post['features'][0]['image'] = '../private'
            with self.assertRaisesRegex(ValueError, 'unique screenshot'):
                site.update_files('v0.5.0', False)
            post['features'][0]['image'] = 'unreviewed'
            with self.assertRaisesRegex(ValueError, 'Unreviewed screenshot'):
                site.update_files('v0.5.0', False)

    def test_source_audit_allows_only_reviewed_site_paths(self):
        for name in ['index.html', 'layout.html', 'site.css', 'site.js', 'updates.css', 'gallery.js', 'updates.json']:
            path = 'deploy/pages/' + name
            self.assertFalse(inspect_content(path, (site.SOURCE / name).read_bytes()))
            self.assertTrue(inspect_content(path, b'MZbinary'))
            self.assertTrue(inspect_content(path, b'ghp_' + b'a'*30))
        for name in ['private.html', 'private.js', 'logo.png', 'battle-aces.ico', 'mark.svg', 'nested/site.css']:
            self.assertTrue(inspect_content('deploy/pages/' + name, b'example'))
