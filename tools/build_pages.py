"""Build the public landing page from reviewed sources and a stable GitHub release."""
from datetime import date
from html import escape
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.request import urlopen

from tools.audit_repository import DOC_MEDIA, inspect_content
from tools.build_client_installer import GAME_ICON_SHA256, icon_group

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'deploy/pages'
REPO = 'https://github.com/Vegasq/battleaces_resurrection'
RELEASES = REPO + '/releases'
# The README in the 0.5.0 tag still points to 0.4.0 downloads and a retired host.
LEGACY_GUIDE = '462f7e976bb6f8761371e2b9f9ddcd0317a18ec0'
STEAM = 'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/2682180/'
# Steam Store Art filenames and original sources from the local press kit MANIFEST.csv.
ART = {
    'battle.jpg': ('library_hero_2x.jpg', 'library_hero_2x.jpg',
                   '2ffb63e4e53e33abf0d691cab27cc266fbfb5c8d685e67d9326efd77b72df82e'),
    'logo.png': ('logo.png', 'logo.png',
                 '078be2bd63c2325257541136dc03d83e315f271864c57610f2eb7a788f54fced'),
    'arena.jpg': ('03_ss_979cf55f56920250e25f3e332d55adc73966d756.1920x1080.jpg',
                  '979cf55f56920250e25f3e332d55adc73966d756/ss_979cf55f56920250e25f3e332d55adc73966d756.1920x1080.jpg',
                  'dcabcd17b62c741ef0fbef4ca177bdb5d056cb3170cf166096e18b90b8671721'),
}


def stable_installer(release):
    tag = release['tag_name']
    if (release['draft'] is not False or release['prerelease'] is not False or
            not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag)):
        raise ValueError('A public stable release is required')
    name = f'BattleAces-Launcher-{tag[1:]}.exe'
    if not any(asset['name'] == name for asset in release['assets']):
        name = f'BattleAces-Installer-{tag[1:]}.exe'  # Older stable releases.
    url = f'{RELEASES}/download/{tag}/{name}'
    files = [asset for asset in release['assets'] if asset['name'] == name]
    if (len(files) != 1 or files[0]['state'] != 'uploaded' or
            files[0]['browser_download_url'] != url or
            type(files[0]['size']) is not int or files[0]['size'] < 1):
        raise ValueError('Missing or invalid Windows installer')
    return files[0]


UPDATE_CREDIT = 'Resurrection community · Original game by Uncapped Games'


VIEWER = """  <dialog aria-labelledby="shot-title">
    <div class="viewer">
      <div class="tools"><div aria-live="polite"><strong id="shot-title"></strong><small id="shot-credit"></small></div>
        <button type="button" id="close" aria-label="Close image" autofocus>×</button></div>
      <img id="full" referrerpolicy="no-referrer" alt="">
      <div class="tools">
        <button type="button" id="prev" aria-label="Previous image">←</button>
        <a id="original">Full size ↗</a>
        <button type="button" id="next" aria-label="Next image">→</button>
      </div>
    </div>
  </dialog>"""


def page(content, title, description, *, route='', image='battle.jpg', preview=False):
    root = '../' * route.count('/')
    if route:
        extras = f'  <link rel="stylesheet" href="{root}updates.css">'
        if route == 'timeline/players/':
            extras += f'\n  <link rel="stylesheet" href="{root}players.css">'
            extras += f'\n  <script defer src="{root}players.js"></script>'
        if route.startswith('archive/') or route == 'timeline/':
            section = route.split('/')[0]
            extras += f'\n  <link rel="stylesheet" href="{root}{section}.css">'
            script = 'archive/collections.js' if section == 'archive' else 'timeline.js'
            extras += f'\n  <script defer src="{root}{script}"></script>'
            if section == 'archive':
                extras += '\n  <link rel="stylesheet" href="reader.css">'
                extras += '\n  <script defer src="reader.js"></script>'
        if 'data-gallery' in content:
            extras += f'\n  <script defer src="{root}gallery.js"></script>'
    else:
        extras = ('  <link rel="preload" href="battle.jpg" as="image" fetchpriority="high">\n'
                  '  <script defer src="site.js"></script>')
    if preview:
        extras += '\n  <meta name="robots" content="noindex">'
    layout = (SOURCE / 'layout.html').read_text(encoding='utf-8')
    fields = dict(TITLE=escape(title), DESCRIPTION=escape(description), ROUTE=route,
                  IMAGE=image, ROOT=root, HOME=root+'index.html' if route else '',
                  TOP=root+'index.html' if route else '#top',
                  EXTRAS=extras, ACTIVE=' aria-current="page"' if route.startswith('updates/') else '',
                  ARCHIVE=' aria-current="page"' if route.startswith('archive/') else '',
                  TIMELINE=' aria-current="page"' if route.startswith('timeline/') else '',
                  CONTENT=content.rstrip())
    return re.sub(r'@@([A-Z]+)@@', lambda m: fields[m[1]], layout)


def render(release, *, preview=False):
    asset = stable_installer(release)
    tag = release['tag_name']
    launcher = asset['name'].startswith('BattleAces-Launcher-')
    guide = tag if launcher else LEGACY_GUIDE
    posts = updates_for(tag, preview, release.get('published_at'))
    latest = 'updates/index.html'
    if posts:
        key = posts[0]['version']
        base = base_version(key)
        if key != base and any(p['version'] == base for p in posts):
            latest = f'updates/{base}/index.html#patch-{key}'
        else:
            latest = f'updates/{key}/index.html'
    html = (SOURCE / 'index.html').read_text(encoding='utf-8')
    # Only ship the instructions for the executable behind the download button.
    sections = {'launcher': launcher, 'installer': not launcher, 'highlight': launcher and posts}
    sections['teams'] = (launcher and tuple(map(int, tag[1:].split('.'))) >= (0, 7, 0)
                         and any(p['version'] == '0.7.0' and 'date' in p for p in posts))
    sections['classic'] = not sections['teams']
    html = re.sub(r'<!-- (launcher|installer|highlight|teams|classic) -->(.*?)<!-- end -->',
                  lambda m: m[2] if sections[m[1]] else '', html, flags=re.S)
    if sections['highlight']:
        lead = posts[0]['features'][0]
        html = (html.replace('@@STORY_VERSION@@', posts[0]['version'])
                .replace('@@COVER@@', lead['image'])
                .replace('@@HEADLINE@@', escape(lead['title']))
                .replace('@@SUMMARY@@', escape(lead['description'])))
    content = (html.replace('@@DOWNLOAD@@', asset['browser_download_url'])
               .replace('@@VERSION@@', tag)
               .replace('@@GUIDE@@', f'{REPO}/blob/{guide}/README.md')
               .replace('@@RELEASE@@', f'{RELEASES}/tag/{tag}')
               .replace('@@LATEST_STORY@@', latest)
               .replace('@@SIZE@@', f"{asset['size'] / 1e6:.1f} MB"))
    return page(content, 'Battle Aces Resurrection — Community patch for Windows',
                'Download the Battle Aces community patch, install it on Windows, and find '
                'players on Discord. Requires your copy of Battle Aces build 37822.', preview=preview)


def updates_for(tag, preview, published_at=None, *, include_unlisted=False):
    """Return the listed stories, optionally including direct-link previews."""
    def version(value):
        if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', value):
            raise ValueError('Invalid update version')
        return tuple(map(int, value.split('.')))

    current = version(tag[1:])
    notes = {}
    for post in json.loads((SOURCE / 'updates.json').read_text(encoding='utf-8')):
        key = post['version']
        number = version(key)
        # An undated article is staged. Only an exact public stable tag
        # supplies its publication date and adds it to public navigation.
        if 'date' not in post and tag == 'v'+key and published_at:
            post = dict(post, date=date.fromisoformat(published_at[:10]).isoformat())
        if not preview:
            if 'date' not in post:
                if not (include_unlisted and post.get('unlisted') is True):
                    continue
            elif number > current:
                continue
        if key in notes or not post['features']:
            raise ValueError('Each release needs one article with at least one feature')
        seen, anchors = set(), set()
        for feature in post['features']:
            name = feature['image']
            anchor = feature.get('anchor', name)
            if (not all(re.fullmatch('[a-z0-9]+(?:-[a-z0-9]+)*', value) for value in (name, anchor))
                    or name in seen or anchor in anchors or
                    not all(feature[k].strip() for k in ('title', 'alt', 'description'))):
                raise ValueError('Each feature needs a unique screenshot, title, description and alt text')
            seen.add(name)
            anchors.add(anchor)
        notes[key] = post
    return sorted(notes.values(), key=lambda p: version(p['version']), reverse=True)


def base_version(version):
    return version.rsplit('.', 1)[0] + '.0'


def release_groups(posts, preview):
    """Attach visible patches to their release in descending version order."""
    versions = {post['version'] for post in posts}
    groups = {}
    for post in posts:
        key = post['version']
        base = base_version(key)
        if key != base and base in versions:
            # An unlisted patch cannot be private on a published parent page.
            if preview or 'date' in post:
                groups.setdefault(base, []).append(post)
    return [dict(post, patches=groups.get(post['version'], [])) for post in posts
            if post['version'] == base_version(post['version']) or base_version(post['version']) not in versions]


def update_label(post):
    if 'date' not in post:
        return f'<span>Version {post["version"]}</span> Preview'
    day = date.fromisoformat(post['date'])
    return (f'<span>Version {post["version"]}</span> '
            f'<time datetime="{day}">{day.strftime("%B")} {day.day}, {day.year}</time>')


def patch_links(post):
    if not post['patches']:
        return ''
    links = ''.join(f'<a href="{post["version"]}/index.html#patch-{patch["version"]}">{patch["version"]}</a>'
                    for patch in post['patches'])
    return f'<nav class="patch-links" aria-label="Patches for {post["version"]}">Patches {links}</nav>'


def update_index(posts, preview):
    items = []
    for post in posts:
        first = post['features'][0]
        items.append(f"""
    <li><a class="story" href="{post['version']}/index.html">
      <img src="media/{first['image']}.webp" alt="">
      <div>
        <p class="edition">{update_label(post)}</p>
        <h2>{escape(first['title'])}</h2>
        <p class="summary">{escape(first['description'])}</p>
        <small class="byline">{UPDATE_CREDIT}</small>
        <span class="read">Read update <span aria-hidden="true">→</span></span>
      </div>
    </a>{patch_links(post)}</li>""")
    content = f"""  <main id="main" class="wrap archive">
    <h1>Game updates</h1>
    <ol>{''.join(items)}</ol>
    <a class="history" href="{RELEASES}">All releases on GitHub ↗</a>
  </main>"""
    return page(content, 'Game updates — Battle Aces Resurrection',
                'Explore the changes in each Battle Aces Resurrection release with screenshots and short guides.',
                route='updates/', preview=preview)


def patch_section(patches):
    if not patches:
        return ''
    entries = []
    for patch in patches:
        version = patch['version']
        notes = []
        for item in patch['features']:
            image = item['image']
            text = escape(item['title'])
            anchor = item.get('anchor', image)
            notes.append(f'''
          <li id="patch-{version}-{anchor}">
            <a class="still" data-shot data-credit="{UPDATE_CREDIT}" href="../media/{image}.webp" aria-label="Enlarge screenshot for {text}">
              <img loading="lazy" src="../media/{image}.webp" alt="{escape(item['alt'])}">
              <span aria-hidden="true">⛶</span>
            </a>
            <div><h3>{text}</h3><p class="summary">{escape(item['description'])}</p></div>
          </li>''')
        link = (f'<a href="{RELEASES}/tag/v{version}">GitHub release ↗</a>' if 'date' in patch else '')
        entries.append(f'''
      <section class="patch" id="patch-{version}" aria-label="Patch {version}">
        <div class="patch-heading"><p class="edition">{update_label(patch)}</p>{link}</div>
        <ul>{"".join(notes)}</ul>
      </section>''')
    return f'''<section class="patches" id="patches" aria-labelledby="patches-title">
      <h2 id="patches-title">Patches</h2>{"".join(entries)}
      <small class="byline">{UPDATE_CREDIT}</small>
    </section>'''


def update_article(post):
    key = post['version']
    features = post['features']
    draft = 'date' not in post
    label = 'v'+key+(' Preview' if draft else '')
    title = features[0]['title']+' — Battle Aces Resurrection '+label
    patches = post['patches']
    jump = f'<a class="back patch-jump" href="#patches">Patches · {patches[0]["version"]} ↓</a>' if patches else ''
    sections = []
    for index, feature in enumerate(features):
        image, heading = feature['image'], 'h2' if index else 'h1'
        anchor = feature.get('anchor', image)
        priority = 'loading="lazy"' if index else 'fetchpriority="high"'
        text = escape(feature['title'])
        sections.append(f"""
      <section id="{anchor}" aria-labelledby="{anchor}-title" class="{'feature' if index else 'lead'}">
        <a class="still" data-shot data-credit="{UPDATE_CREDIT}" href="../media/{image}.webp" aria-label="Enlarge screenshot for {text}">
          <img src="../media/{image}.webp" alt="{escape(feature['alt'])}" {priority}>
          <span aria-hidden="true">⛶</span>
        </a>
        <div>
          {'' if index else '<p class="edition">'+update_label(post)+'</p>'}
          <{heading} id="{anchor}-title">{text}</{heading}>
          <p class="summary">{escape(feature['description'])}</p>
          <small class="byline">{UPDATE_CREDIT}</small>
        </div>
      </section>""")
    action = ('<a href="https://discord.gg/WXCjxf4TXa">Discuss on Discord ↗</a>' if draft else
              f'<a href="{RELEASES}/tag/v{key}">Full release notes on GitHub ↗</a>')
    primary = '<a class="button gold" href="../../index.html#install">Get the stable patch</a>'
    if draft and post.get('prerelease') is True:
        primary = (f'<a class="button gold" href="{RELEASES}/tag/v{key}">View {key} prerelease ↗</a>'
                   '<p class="summary">These screenshots show work in progress. The downloadable build may differ.</p>')
    content = f"""  <main id="main" class="wrap article">
    <a class="back" href="../index.html">← All updates</a>{jump}
    <article data-gallery>
      {sections[0]}
      <div class="features">{''.join(sections[1:])}</div>
      {patch_section(patches)}
    </article>
    <div class="finish">
      {primary}
      {action}
    </div>
  </main>
{VIEWER}"""
    return page(content, title, features[0]['description'], route=f'updates/{key}/',
                image=f'updates/media/{features[0]["image"]}.webp', preview=draft)


def update_files(tag, preview, published_at=None):
    posts = updates_for(tag, preview, published_at, include_unlisted=True)
    groups = release_groups(posts, preview)
    listed = [post for post in groups if preview or 'date' in post]
    files = {'updates/index.html': update_index(listed, preview).encode('utf-8')}
    for post in groups:
        files[f'updates/{post["version"]}/index.html'] = update_article(post).encode('utf-8')
        for feature in (item for entry in [post, *post['patches']] for item in entry['features']):
            name = feature['image']+'.webp'
            path = 'docs/media/updates/'+name
            if path not in DOC_MEDIA or (ROOT / path).is_symlink():
                raise ValueError('Unreviewed screenshot '+name)
            content = (ROOT / path).read_bytes()
            if inspect_content(path, content):
                raise ValueError('Screenshot changed after review: '+name)
            files['updates/media/'+name] = content
    return files


def archive_card(item, gallery):
    title, credit, url = (escape(item[key]) for key in ('title', 'credit', 'url'))
    if not url.startswith('https://') or not item.get('image', url).startswith('https://'):
        raise ValueError('Archive links require HTTPS')
    image = ''
    if 'image' in item:
        image = (f'<img loading="lazy" referrerpolicy="no-referrer" '
                 f'src="{escape(item["image"])}" alt="">')
    shot = f' data-shot data-credit="{credit}"' if gallery else ''
    return (f'<li><a href="{url}"{shot}>{image}<div><h3>{title}</h3>'
            f'<span>{credit}</span></div></a></li>')


def lore_editions():
    return {p.stem: json.loads(p.read_text(encoding='utf-8'))
                for p in sorted((SOURCE / 'lore').glob('*.json'))}


def lore_files():
    editions = lore_editions()
    roster = editions['en-US']['units']
    route = 'archive/lore/'
    files = {'archive/reader.' + ext: (SOURCE / ('lore.' + ext)).read_bytes() for ext in ('js', 'css')}
    for slug in roster:
        if not re.fullmatch('[a-z0-9-]+', slug):
            raise ValueError('Invalid unit slug')
        path = f'docs/media/lore/{slug}.webp'
        data = (ROOT / path).read_bytes()
        if path not in DOC_MEDIA or (ROOT / path).is_symlink() or inspect_content(path, data):
            raise ValueError(f'Unverified portrait {slug}')
        files[route + slug + '.webp'] = data

    files['archive/collections.js'] = (SOURCE / 'archive.js').read_bytes()
    for code, edition in editions.items():
        if edition['units'].keys() != roster.keys():
            raise ValueError(f'Incomplete roster for {code}')
        filename = lore_filename(code)
        if code != 'en-US':
            files['archive/' + filename] = archive_page(code, editions).encode('utf-8')
        # Preserve previously published catalog and story bookmarks.
        files[route + filename] = f"""<!doctype html><meta charset="utf-8">
<title>Battle Aces | Unit lore</title>
<a href="../{filename}#units">Unit lore</a>
<script>
const unit = location.hash.slice(1);
location.replace("../{filename}#units" + (/^[a-z0-9-]+$/.test(unit) ? "-" + unit : ""));
</script>""".encode()
    return files


def lore_filename(code):
    return 'index.html' if code == 'en-US' else code + '.html'


def archive_page(code='en-US', editions=None):
    editions = editions or lore_editions()
    edition = editions[code]
    roster = editions['en-US']['units']
    labels = {key: escape(value) for key, value in edition.items() if key != 'units'}
    options = ''.join(f'<option lang="{lang}" value="{lore_filename(lang)}"'
                      f'{" selected" if lang == code else ""}>{escape(item["language"])}</option>'
                      for lang, item in editions.items())
    language = f'<select class="language" aria-label="{labels["select"]}">{options}</select>'
    units = []
    for slug, original in roster.items():
        unit = edition['units'][slug]
        paragraphs = ''.join(f'<p>{escape(text)}</p>' for text in unit['paragraphs'])
        units.append(f"""<li data-unit="{slug}" data-english="{escape(original['name'])}">
          <a href="#units-{slug}"><img loading="lazy" src="lore/{slug}.webp" alt="">
            <div><h3>{escape(unit['name'])}</h3><span>{escape(unit['paragraphs'][0])}</span></div></a>
          <div class="story-text" hidden>{paragraphs}</div>
        </li>""")
    reader = f"""<div class="lore" lang="{code}">
    <dialog aria-labelledby="unit-name">
      <div class="toolbar">{language}
        <button class="close" autofocus aria-label="{labels['close']}">×</button></div>
      <div class="reading"><div class="portrait"><img alt=""></div>
        <div class="copy"><h2 id="unit-name"></h2><div class="prose"></div></div>
      </div>
      <div class="steps"><a rel="prev">← {labels['previous']}</a>
        <span></span><a rel="next">{labels['next']} →</a></div>
    </dialog>
  </div>"""
    groups = json.loads((SOURCE / 'archive.json').read_text(encoding='utf-8'))
    sections = {}
    links, panels = [], []
    for group in groups:
        key = group['id']
        if not re.fullmatch('[a-z][a-z0-9-]*', key) or key in sections:
            raise ValueError('Invalid or duplicate archive ID')
        section, label = escape(group['section']), escape(group['label'])
        if section not in sections.values():
            links.append(f'<a href="#{key}" data-section="{section}">{section}</a>')
        sections[key] = section
        gallery = group.get('gallery', False)
        cards = ''.join(archive_card(item, gallery) for item in group['items'])
        marker = ' data-gallery' if gallery else ''
        panels.append(f'<section id="{key}" data-section="{section}"{marker}>'
                      f'<h2>{label}</h2><ul>{cards}</ul></section>')
    filters = ''.join(f'<a href="#{g["id"]}" data-section="{sections[g["id"]]}">'
                      f'{escape(g["label"])} <span>{len(g["items"])}</span></a>' for g in groups)
    links.append('<a href="#units" data-section="Unit lore">Unit lore</a>')
    filters += (f'<a href="#units" data-section="Unit lore" lang="{code}">'
                f'{labels["title"]} <span>{len(roster)}</span></a>')
    panels.append(f'<section id="units" data-section="Unit lore" lang="{code}">'
                  f'<h2>{labels["title"]}</h2><ul>{"".join(units)}</ul></section>')
    content = f"""  <main id="main" class="collection">
    <div class="mast"><div class="wrap">
      <p class="edition"><span>Battle Aces</span> 2024 – 2025</p>
      <h1>Archive</h1>
      <a class="byline" href="../credits/index.html">Artists and credits →</a>
    </div></div>
    <div class="wrap">
      <div class="shelf">
        <nav aria-label="Collections">{''.join(links)}</nav>
        <input type="search" aria-label="Search the archive" placeholder="Search the archive" hidden>
      </div>
      <nav class="filters" aria-label="Categories">{filters}{language}</nav>
      <p role="status" hidden></p>
      {''.join(panels)}
    </div>
  </main>
{VIEWER}
{reader}"""
    return page(content, 'Archive | Battle Aces Resurrection',
                'Explore Battle Aces artwork, unit lore, developer posts, press coverage and videos.',
                route='archive/' if code == 'en-US' else 'archive/' + lore_filename(code))


def player_report(events):
    months = [(index, month) for index, event in enumerate(
        (e for e in events if 'steam_months' in e), 1) for month in event['steam_months']]
    maximum = max(month['peak'] for _, month in months)
    rows = []
    for beta, month in months:
        when = date.fromisoformat(month['month'] + '-01')
        average, peak = month['average'], month['peak']
        if type(average) is not int or type(peak) is not int or not 0 <= average <= peak or peak < 1:
            raise ValueError('Invalid Steam concurrency')
        cells = ''.join(f'<td><div><i aria-hidden="true" style="width:{100*n/maximum:.2f}%"></i>'
                        f'{n:,}</div></td>' for n in (average, peak))
        rows.append(f'            <tr><th scope="row">{when:%b %Y}<small>Beta {beta}</small></th>{cells}</tr>')
    template = (SOURCE / 'players.html').read_text(encoding='utf-8')
    return page(template.replace('@@ROWS@@', '\n'.join(rows)),
                'Why did Battle Aces end? | Battle Aces Resurrection',
                'Compare average and peak Steam activity across the three betas with feedback and the studio’s decision.',
                route='timeline/players/', image='arena.jpg')


def timeline_events():
    return json.loads((SOURCE / 'timeline.json').read_text(encoding='utf-8'))


def timeline_page():
    events = timeline_events()
    scenes = []
    previous = date.min
    for index, event in enumerate(events):
        when = date.fromisoformat(event['date'])
        if when <= previous or not all(event[key].startswith('https://') for key in ('source', 'image')):
            raise ValueError('Expected chronological timeline events with HTTPS links')
        previous = when
        title, body, source, image, alt = (escape(event[key]) for key in
                                           ('title', 'body', 'source', 'image', 'alt'))
        label = f'{when:%B} {when.day}, {when.year}'
        loading = 'fetchpriority="high"' if index == 0 else 'loading="lazy"'
        stat = ''
        if 'steam_months' in event:
            peak = max(month['peak'] for month in event['steam_months'])
            if type(peak) is not int or peak < 1:
                raise ValueError('Expected a positive Steam player count')
            stat = ('<a class="steam-peak" href="https://steambase.io/games/battle-aces-beta/steam-charts">'
                    f'<strong>{peak:,}</strong> peak concurrent Steam players ↗</a>')
        if not event['image_credit'].strip() or not event['image_source'].startswith('https://'):
            raise ValueError('Timeline artwork needs a credit and an HTTPS source')
        scenes.append(f"""      <article id="event-{when}">
        <figure class="frame">
          <div><img src="{image}" alt="{alt}" referrerpolicy="no-referrer" {loading}></div>
          <figcaption><a href="{escape(event['image_source'])}">{escape(event['image_credit'])} ↗</a></figcaption>
        </figure>
        <div class="account">
          <time datetime="{when}">{label}</time>
          <h2>{title}</h2>
          <p>{body}</p>{stat}
          <a href="{source}">View original source ↗</a>
        </div>
      </article>""")
    content = f"""  <main id="main" class="journey">
    <div class="stage wrap">
      <div class="chapter">
        <h1 class="edition"><span>Battle Aces</span> Timeline</h1>
        <a class="analysis-link" href="players/index.html">Beta analysis →</a>
      </div>
      <div class="moments">
{chr(10).join(scenes)}
      </div>
    </div>
  </main>"""
    return page(content, 'Battle Aces timeline | Resurrection',
                'From the first public documentary to the last beta and cancellation, explore the history of Battle Aces.',
                route='timeline/')


def game_icon(installer, release):
    """Read the original multi-size game icon as data, without running setup."""
    asset = stable_installer(release)
    with installer.open('rb') as stream:
        digest = 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()
    if digest != asset.get('digest') or installer.stat().st_size != asset['size']:
        raise ValueError('Installer does not match the public release')
    icon = icon_group(installer, 32512)
    if hashlib.sha256(icon).hexdigest() != GAME_ICON_SHA256:
        raise ValueError('Expected the original build 37822 game icon')
    return icon


def artwork(local, remote, digest, folder):
    if folder is None:
        with urlopen(f'{STEAM}{remote}?t=1767191153', timeout=30) as stream:
            data = stream.read(2 * 1024 * 1024)
    else:
        data = (folder / local).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Unexpected artwork content for ' + local)
    return data


def build(release, output, installer, folder=None, *, preview=False):
    html = render(release, preview=preview)
    # Never upload the checkout, press kit, release JSON or unrelated local files.
    if output.exists() and any(output.iterdir()):
        raise ValueError('Choose an empty output directory')
    images = {'battle-aces.ico': game_icon(installer, release)}
    images.update({name: artwork(*item, folder) for name, item in ART.items()})
    images['timeline/players/index.html'] = player_report(timeline_events()).encode('utf-8')
    images['timeline/index.html'] = timeline_page().encode('utf-8')
    images['credits/index.html'] = page(
        (SOURCE / 'credits.html').read_text(encoding='utf-8'),
        'Credits | Battle Aces Resurrection', 'Meet the artists behind Battle Aces and the Resurrection community.',
        route='credits/').encode('utf-8')
    images.update(lore_files())
    images['archive/index.html'] = archive_page().encode('utf-8')
    images.update(update_files(release['tag_name'], preview, release.get('published_at')))
    for name, data in images.items():
        (output / name).parent.mkdir(parents=True, exist_ok=True)
        (output / name).write_bytes(data)
    for name in ('site.css', 'site.js', 'updates.css', 'gallery.js', 'archive.css', 'archive.js',
                 'timeline.css', 'timeline.js', 'players.css', 'players.js'):
        shutil.copyfile(SOURCE / name, output / name)
    (output / 'index.html').write_text(html, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', required=True, type=Path, help='GitHub releases/latest API JSON')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--installer', required=True, type=Path, help='Stable setup containing the game icon')
    parser.add_argument('--art-dir', type=Path, help='Use the local Steam Store Art folder instead of the CDN')
    parser.add_argument('--preview', action='store_true', help='Include the unpublished next update locally')
    args = parser.parse_args()
    build(json.loads(args.release.read_text(encoding='utf-8-sig')), args.output, args.installer, args.art_dir, preview=args.preview)
