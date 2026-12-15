"""Build the public landing page from reviewed sources and a stable GitHub release."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.request import urlopen

from tools.build_client_installer import GAME_ICON_SHA256, icon_group

SOURCE = Path(__file__).resolve().parents[1] / 'deploy/pages'
RELEASES = 'https://github.com/Vegasq/battleaces_resurrection/releases'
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


def render(release):
    asset = stable_installer(release)
    html = (SOURCE / 'index.html').read_text(encoding='utf-8')
    return (html.replace('@@DOWNLOAD@@', asset['browser_download_url'])
            .replace('@@VERSION@@', release['tag_name'])
            .replace('@@SIZE@@', f"{asset['size'] / 1e6:.1f} MB"))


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


def build(release, output, installer, folder=None):
    html = render(release)
    # Never upload the checkout, press kit, release JSON or unrelated local files.
    if output.exists() and any(output.iterdir()):
        raise ValueError('Choose an empty output directory')
    images = {'battle-aces.ico': game_icon(installer, release)}
    images.update({name: artwork(*item, folder) for name, item in ART.items()})
    output.mkdir(parents=True, exist_ok=True)
    for name, data in images.items():
        (output / name).write_bytes(data)
    for name in ('site.css', 'site.js'):
        shutil.copyfile(SOURCE / name, output / name)
    (output / 'index.html').write_text(html, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', required=True, type=Path, help='GitHub releases/latest API JSON')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--installer', required=True, type=Path, help='Stable setup containing the game icon')
    parser.add_argument('--art-dir', type=Path, help='Use the local Steam Store Art folder instead of the CDN')
    args = parser.parse_args()
    build(json.loads(args.release.read_text(encoding='utf-8-sig')), args.output, args.installer, args.art_dir)
