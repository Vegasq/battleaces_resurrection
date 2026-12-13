"""Build the Windows setup UI or a single tabbed client and server installer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ('client_patch/installer/Installer.cs', 'client_patch/installer/PlayerName.cs',
           'client_patch/installer/Theme.cs', 'client_patch/installer/ServerCheck.cs',
           'client_patch/installer/CHANGELOG.txt',
           'client_patch/installer/DesktopShortcut.cs', 'tools/build_client_installer.py')
ART = {
    'library_hero.jpg': '690044b7e88a079bee04fb984eb35f21e885c6db21f104401ded93a7af70d60b',
    'logo.png': '078be2bd63c2325257541136dc03d83e315f271864c57610f2eb7a788f54fced',
}


def paired_version(archive, product):
    with zipfile.ZipFile(archive) as bundle:
        prefix = 'battleaces-' + product + '-win64/'
        entries = bundle.infolist()
        if not 1 <= len(entries) <= 2048 or any(not e.filename.startswith(prefix) for e in entries):
            raise ValueError('Unexpected ' + product + ' package layout')
        meta = bundle.getinfo(prefix+'package-manifest.json')
        if meta.file_size > 1024*1024:
            raise ValueError('Invalid package manifest size')
        data = json.loads(bundle.read(meta))
        if data.get('product') != product:
            raise ValueError('Expected the ' + product + ' package')
        return data['versions'], data['source']


def build(output, payload=None, *, server=False, art_dir=None, server_payload=None):
    output = Path(output).resolve()
    if not any(output.is_relative_to(ROOT/name) for name in ('build', 'local', 'dist')):
        raise ValueError('Installer output must be under build/, local/ or dist/')
    output.mkdir(parents=True, exist_ok=False)
    framework = Path(os.environ.get('SystemRoot', r'C:\Windows'))/'Microsoft.NET/Framework64/v4.0.30319'
    compiler = framework/'csc.exe'
    target = output/('Install Battle Aces Server.exe' if server else 'Install Battle Aces.exe')
    source_hashes = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in SOURCES}
    arguments = [str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
                 '/warnaserror+', '/out:'+str(target)]
    if server: arguments.append('/define:SERVER_INSTALLER')
    arguments.append('/resource:'+str(ROOT/'client_patch/installer/CHANGELOG.txt')+',BattleAces.Changes')
    def art_inputs():
        if art_dir is None:
            return {}
        hashes = {key: hashlib.sha256((Path(art_dir)/key).read_bytes()).hexdigest() for key in ART}
        if hashes != ART:
            raise ValueError('Expected the reviewed Battle Aces press kit Steam Store Art files')
        return hashes
    artwork = art_inputs()
    for key in artwork:
        arguments.append('/resource:'+str((Path(art_dir)/key).resolve())+',BattleAces.'+key)
    for name in ('System.Windows.Forms', 'System.Drawing', 'System.Web.Extensions',
                 'System.IO.Compression', 'System.IO.Compression.FileSystem'):
        arguments.append('/reference:'+str(framework/(name+'.dll')))
    payloads = {}
    if payload is not None:
        payload = Path(payload).resolve()
        if not payload.is_file() or payload.stat().st_size > 32*1024*1024: raise ValueError('Invalid client payload ZIP')
        arguments.append('/resource:'+str(payload)+',BattleAces.Payload.zip')
        payloads[payload] = hashlib.sha256(payload.read_bytes()).hexdigest()
    if server_payload is not None:
        server_payload = Path(server_payload).resolve()
        if server or not payload or not server_payload.is_file() or server_payload.stat().st_size > 32*1024*1024:
            raise ValueError('Combined setup requires separate client and server ZIPs')
        payloads[server_payload] = hashlib.sha256(server_payload.read_bytes()).hexdigest()
        if paired_version(payload,'client') != paired_version(server_payload,'server'):
            raise ValueError('Installer packages must use the same version and source')
        arguments.append('/resource:'+str(server_payload)+',BattleAces.Server.zip')
    arguments.extend(str(ROOT/name) for name in SOURCES if name.endswith('.cs'))
    result = subprocess.run(arguments, capture_output=True, text=True, timeout=60)
    if result.returncode: raise ValueError('Installer compilation failed: '+result.stdout+result.stderr)
    if artwork != art_inputs() or source_hashes != {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in SOURCES}:
        raise ValueError('Installer source changed during compilation')
    if any(hashlib.sha256(path.read_bytes()).hexdigest() != expected for path, expected in payloads.items()):
        raise ValueError('Installer payload changed during compilation')
    receipt = dict(schema=1, installer_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                   product='combined' if server_payload else 'server' if server else 'client',
                   source_sha256=source_hashes, artwork_sha256=artwork, powershell_required=False,
                   payload_sha256=payloads.get(payload), server_payload_sha256=payloads.get(server_payload))
    (output/'installer-build.json').write_text(json.dumps(receipt, indent=2)+'\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--payload', type=Path)
    parser.add_argument('--server-payload', type=Path, help='Embed the matching server ZIP on a separate Server tab')
    parser.add_argument('--server', action='store_true')
    parser.add_argument('--art-dir', type=Path, help='Local press kit Steam Store Art folder')
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.payload, server=args.server, art_dir=args.art_dir,
                           server_payload=args.server_payload), indent=2))
