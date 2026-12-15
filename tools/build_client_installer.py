"""Build the Windows setup UI or a single tabbed client and server installer."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ('client_patch/installer/Installer.cs', 'client_patch/installer/PlayerName.cs',
           'client_patch/installer/WindowLayout.cs', 'client_patch/installer/LauncherFrame.cs',
           'client_patch/installer/Theme.cs', 'client_patch/installer/ServerCheck.cs',
           'client_patch/installer/CHANGELOG.txt', 'client_patch/installer/ClientPlay.cs', 'client_patch/installer/ClientSettings.cs',
           'client_patch/installer/StableRelease.cs', 'client_patch/installer/ReleaseLog.cs',
           'client_patch/installer/LauncherUpdate.cs', 'client_patch/installer/UpdateDownload.cs',
           'client_patch/installer/UpdateKey.txt',
           'client_patch/installer/ClientHome.cs', 'client_patch/installer/LeagueIcon.cs',
           'client_patch/installer/AiProfile.cs', 'client_patch/installer/MapEditor.cs',
           'client_patch/installer/ReplayInfo.cs', 'client_patch/installer/Replays.cs',
           'client_patch/installer/EditorWindow.cs', 'tools/map_ui/desktop.js',
           'tools/map_editor.py', 'tools/map_template.py', 'tools/map_turtle.py', 'tools/map_temple.py',
           'tools/map_project.py', 'tools/map_ui/terrain.js', 'tools/map_ui/placement.js', 'tools/map_ui/rotation.js',
           'tools/map_ui/index.html', 'tools/map_ui/editor.css', 'tools/map_ui/editor.js', 'tools/map_ui/tracing.js', 'server/custom_maps.py',
           'client_patch/installer/ClientLauncher.cs', 'client_patch/installer/DesktopShortcut.cs', 'client_patch/installer/HostLauncher.cs',
           'client_patch/installer/HostSession.py', 'tools/build_client_installer.py')
ART = {
    'library_hero.jpg': '690044b7e88a079bee04fb984eb35f21e885c6db21f104401ded93a7af70d60b',
    'logo.png': '078be2bd63c2325257541136dc03d83e315f271864c57610f2eb7a788f54fced',
}
GAME_ICON_SHA256 = 'c29226abcb942488901519395bb12515194cd3d35ad51a8092377a48fcb5f4a8'


def icon_group(executable, group_id):
    """Read a Windows icon group as an ICO without executing the program."""
    import ctypes as ct
    import struct
    from ctypes import wintypes as win

    kernel = ct.WinDLL('kernel32', use_last_error=True)
    ptr = ct.c_void_p

    def api(name, result, *args):
        func = getattr(kernel, name)
        func.argtypes, func.restype = args, result
        return func

    load = api('LoadLibraryExW', ptr, win.LPCWSTR, ptr, win.DWORD)
    free = api('FreeLibrary', win.BOOL, ptr)
    find = api('FindResourceW', ptr, ptr, ptr, ptr)
    size = api('SizeofResource', win.DWORD, ptr, ptr)
    read = api('LoadResource', ptr, ptr, ptr)
    lock = api('LockResource', ptr, ptr)
    # LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE
    module = load(str(Path(executable).resolve(strict=True)), None, 0x02 | 0x20)
    if not module:
        raise ct.WinError(ct.get_last_error())

    def resource(kind, identifier):
        item = find(module, identifier, kind)
        length = size(module, item) if item else 0
        handle = read(module, item) if 0 < length <= 1024 * 1024 else None
        address = lock(handle) if handle else None
        if not address:
            raise ValueError('Expected Battle Aces build 37822 icon resources')
        return ct.string_at(address, length)

    try:
        group = resource(14, group_id)  # RT_GROUP_ICON
        if len(group) < 6:
            raise ValueError('Missing icon directory')
        reserved, kind, count = struct.unpack_from('<HHH', group)
        if reserved or kind != 1 or not 1 <= count <= 32 or len(group) < 6 + count * 14:
            raise ValueError('Unexpected game icon directory')
        # Group entries have 16-bit resource IDs where an ICO needs 32-bit offsets.
        directory, images = bytearray(group[:6]), bytearray()
        for i in range(count):
            start = 6 + 14 * i
            length, identifier = struct.unpack_from('<IH', group, start + 8)
            image = resource(3, identifier)  # RT_ICON
            if length != len(image) or len(images) + length > 1024 * 1024:
                raise ValueError('Invalid game icon size')
            directory += group[start:start+12] + struct.pack('<I', 6 + count * 16 + len(images))
            images += image
        return bytes(directory + images)
    finally:
        free(module)


def current_changes(text, version):
    """Only the first release goes into the GitHub body. Setup displays this exact section."""
    stable = version.partition('-')[0]
    heading, sep, rest = text.strip().partition('\n')
    if not sep or heading != '## ' + stable:
        raise ValueError('Update client_patch/installer/CHANGELOG.txt for ' + stable)
    if re.search(r'(?m)^#{2,3} .*-rc', text, re.I):
        raise ValueError('Use stable releases only in CHANGELOG.txt')
    current = rest.partition('\n## ')[0].strip()
    lines = [line for line in current.splitlines() if line.strip()]
    if not lines or not re.fullmatch(r'### Since \d+(?:\.\d+){1,2}', lines[0]):
        raise ValueError('Identify the previous stable GitHub release with ### Since')
    if len(lines) < 2 or any(not re.fullmatch(r'- \*\*[^*]+\*\* .+', line) for line in lines[1:]):
        raise ValueError('Use a short bold title for each changelog bullet')
    return current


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


# The editor hosts its existing offline page in the Windows WebView2 runtime.
# Only the three x64/.NET bindings and their notices ship in combined builds.
WEBVIEW_VERSION = '1.0.3537.50'
WEBVIEW_SHA256 = '5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa'


def editor_bindings(output, arguments):
    import io
    import urllib.request

    cache = ROOT / 'local' / 'webview2' / ('microsoft.web.webview2.' + WEBVIEW_VERSION + '.nupkg')
    if cache.exists():
        package = cache.read_bytes()
    else:
        url = f'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{WEBVIEW_VERSION}/{cache.name}'
        with urllib.request.urlopen(url, timeout=45) as response:
            package = response.read(32 * 1024 * 1024)
    if hashlib.sha256(package).hexdigest() != WEBVIEW_SHA256:
        raise ValueError('Expected the pinned Microsoft WebView2 SDK archive at ' + str(cache))
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(package)
    arguments.append('/define:EDITOR_DESKTOP')
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        for member in ('lib/net462/Microsoft.Web.WebView2.Core.dll',
                       'lib/net462/Microsoft.Web.WebView2.WinForms.dll',
                       'runtimes/win-x64/native/WebView2Loader.dll', 'LICENSE.txt', 'NOTICE.txt'):
            dst = output / Path(member).name
            dst.write_bytes(archive.read(member))
            if member.startswith('lib/'):
                arguments.append('/reference:' + str(dst))
            arguments.append('/resource:' + str(dst) + ',BattleAces.WebView.' + dst.name)


def build(output, payload=None, *, server=False, art_dir=None, server_payload=None, game_exe=None, legacy_projects=None):
    if __package__:
        from server.client_compatibility import PACKAGE_VERSION
    else:
        import sys
        sys.path.insert(0, str(ROOT))
        from server.client_compatibility import PACKAGE_VERSION
    changes = current_changes((ROOT/'client_patch/installer/CHANGELOG.txt').read_text(encoding='utf-8'), PACKAGE_VERSION)
    output = Path(output).resolve()
    if not any(output.is_relative_to(ROOT/name) for name in ('build', 'local', 'dist')):
        raise ValueError('Installer output must be under build/, local/ or dist/')
    output.mkdir(parents=True, exist_ok=False)
    framework = Path(os.environ.get('SystemRoot', r'C:\Windows'))/'Microsoft.NET/Framework64/v4.0.30319'
    compiler = framework/'csc.exe'
    target = output/('Install Battle Aces Server.exe' if server else 'Battle Aces Launcher.exe')
    source_hashes = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in SOURCES}
    arguments = [str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/optimize+',
                 '/warnaserror+', '/out:'+str(target)]
    if server: arguments.append('/define:SERVER_INSTALLER')
    if server or server_payload is not None:
        arguments.append('/resource:'+str(ROOT/'client_patch/installer/HostSession.py')+',BattleAces.HostSession')
    note_file = output/'release-changes.txt'
    arguments.append('/resource:'+str(note_file)+',BattleAces.Changes')
    def art_inputs():
        if art_dir is None:
            return {}
        hashes = {key: hashlib.sha256((Path(art_dir)/key).read_bytes()).hexdigest() for key in ART}
        if hashes != ART:
            raise ValueError('Expected the reviewed Battle Aces press kit Steam Store Art files')
        return hashes
    artwork = art_inputs()
    arguments.append('/resource:'+str(ROOT/'client_patch/installer/UpdateKey.txt')+',BattleAces.UpdateKey')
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
        from tools.map_editor import launcher_editor
        page = launcher_editor(legacy_projects).encode('utf-8')
        arguments.append('/resource:'+str(output/'editor.html')+',BattleAces.MapEditor')
    arguments.extend(str(ROOT/name) for name in SOURCES if name.endswith('.cs'))
    icon = output/'setup.ico'
    if game_exe is not None:
        original = icon_group(game_exe, 103)  # build 37822
        if hashlib.sha256(original).hexdigest() != GAME_ICON_SHA256:
            raise ValueError('Expected the original Battle Aces build 37822 icon')
        icon.write_bytes(original)
        arguments[1:1] = ['/win32icon:'+str(icon), '/define:GAME_ICON']
    try:
        if server_payload is not None: (output/'editor.html').write_bytes(page)
        note_file.write_text(changes, encoding='utf-8', newline='\n')
        with tempfile.TemporaryDirectory(dir=output) as temporary:
            if server_payload is not None:
                editor_bindings(Path(temporary), arguments)
            result = subprocess.run(arguments, capture_output=True, text=True, timeout=60)
    finally:
        note_file.unlink(missing_ok=True)
        if server_payload is not None: (output/'editor.html').unlink(missing_ok=True)
        if game_exe is not None:
            icon.unlink(missing_ok=True)
    if result.returncode: raise ValueError('Installer compilation failed: '+result.stdout+result.stderr)
    if artwork != art_inputs() or source_hashes != {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in SOURCES}:
        raise ValueError('Installer source changed during compilation')
    if any(hashlib.sha256(path.read_bytes()).hexdigest() != expected for path, expected in payloads.items()):
        raise ValueError('Installer payload changed during compilation')
    receipt = dict(schema=1, installer_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                   product='combined' if server_payload else 'server' if server else 'client',
                   source_sha256=source_hashes, artwork_sha256=artwork, powershell_required=False,
                   payload_sha256=payloads.get(payload), server_payload_sha256=payloads.get(server_payload))
    if server_payload is not None:
        receipt['editor_sha256'] = hashlib.sha256(page).hexdigest()
        receipt['editor_sdk_sha256'] = WEBVIEW_SHA256
    if game_exe is not None:
        # The .NET Framework C# compiler uses IDI_APPLICATION for /win32icon.
        if icon_group(target, 32512) != original:
            raise ValueError('Compiled setup icon differs from the game')
        receipt['icon_sha256'] = GAME_ICON_SHA256
    (output/'installer-build.json').write_text(json.dumps(receipt, indent=2)+'\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--payload', type=Path)
    parser.add_argument('--server-payload', type=Path, help='Embed the matching server ZIP on a separate Server tab')
    parser.add_argument('--server', action='store_true')
    parser.add_argument('--art-dir', type=Path, help='Local press kit Steam Store Art folder')
    parser.add_argument('--legacy-projects', type=Path, help='Pinned import bases for local editor files')
    parser.add_argument('--game-exe', type=Path, help='Read the original icon from Battle Aces.exe (build 37822)')
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.payload, server=args.server, art_dir=args.art_dir,
                           server_payload=args.server_payload, game_exe=args.game_exe, legacy_projects=args.legacy_projects), indent=2))
