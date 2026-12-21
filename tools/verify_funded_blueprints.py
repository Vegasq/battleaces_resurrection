"""Windows-only purchase/restart check for disposable installations under local/."""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import time

from tools.verify_tutorial_privacy_entry import owned_windows


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def run_client(game, folder, buy, *, warnings=False, picker=False):
    profile = folder.name
    command = [str(game/'Battle Aces.exe'), '-unified-client', '-play-offline',
               '-local-cosmetics-experimental', '-public-queue-experimental',
               '-secure-transport-version=2', '-secure-transport-socket=unused',
               '-noaudio', '-local-profile='+profile, '-player-name=CreditCheck',
               '-screen-fullscreen', '0', '-screen-width', '1280', '-screen-height', '720',
               '-logFile', str(folder/('purchase.log' if buy else 'restart.log'))]
    if buy or warnings:
        command.extend(['-practice-ai-smoke', '-practice-ai-smoke-delay-ms=60000', '-ladder-proof', '-credit-proof'])
        if not picker:
            command.extend(['-credit-collection', '-credit-buy-wasp', '-credit-topup-proof'])
        if warnings:
            command.append('-deck-warning-proof')
            if not buy:
                command.append('-deck-warning-restart')
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    marker = 'CREDITS PROOF done' if buy or warnings else 'RGameMainMenuState'
    since = ctypes.windll.kernel32.GetTickCount64
    since.restype = ctypes.c_uint64
    tick = since()
    process = subprocess.Popen(command, cwd=game, startupinfo=startup,
                               creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    try:
        log = game/'investigation/runtime'/f'dedicated-native-{process.pid}.log'
        deadline = time.monotonic()+150
        while time.monotonic() < deadline:
            require(process.poll() is None, 'client exited unexpectedly')
            if log.exists():
                lines = log.read_bytes().decode(errors='replace').splitlines()
                current = [line for line in lines if line.startswith('[') and
                           line[1:].partition(']')[0].isdigit() and int(line[1:].partition(']')[0]) >= tick]
                for line in current:
                    if 'CREDITS PROOF failed' in line or 'War Credits view unavailable' in line:
                        raise RuntimeError(line)
                if any(marker in line for line in current):
                    if warnings:
                        expected = [0] if not buy else ([0, 4, 8, 9, 11] if picker else [0, 23, 25])
                        for stage in expected:
                            require(any(f'DECKCHECK stage={stage} ' in line for line in current),
                                    f'missing deck check at stage {stage}')
                    break
            time.sleep(.5)
        else:
            raise RuntimeError('missing native milestone '+marker)
    finally:
        if process.poll() is None:
            windows = [row for row in owned_windows(process.pid) if row['class_name'] == 'UnityWndClass']
            if len(windows) == 1:
                ctypes.windll.user32.PostMessageW(ctypes.c_void_p(windows[0]['hwnd']), 16, 0, 0)
            try:
                process.wait(timeout=45)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)
                raise
        require(process.returncode == 0, 'client did not exit normally')


def verify(game, launcher, *, warnings=False):
    root = Path(__file__).resolve().parents[1]/'local'
    state = game/'.battleaces-resurrection'
    require(game.is_relative_to(root) and launcher.is_relative_to(root), 'use private copies under local/')
    require((state/'profiles').resolve().is_relative_to(game), 'profile directory outside private copy')
    manifest = json.loads((state/'patch-manifest.json').read_bytes())
    for file, key in [('GameAssembly.dll', 'patched_sha256'), ('BattleAcesOffline.dll', 'helper_sha256')]:
        with (game/file).open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha256').hexdigest() == manifest[key], 'unexpected '+file)
    # A fresh package omits the development log tree. The diagnostic
    # helper only opens its PID-specific file if the directory exists.
    runtime = game/'investigation/runtime'
    require(runtime.resolve().is_relative_to(game), 'log directory outside private copy')
    runtime.mkdir(parents=True, exist_ok=True)
    for upgraded in (False, True):
        folder = state/'profiles'/('nativestest_cash07'+secrets.token_hex(5))
        folder.mkdir(parents=True)
        (folder/'gameconfig-localuser.toml').write_bytes(b'[account]\nPlayIntroCinematic = false\n')
        wallet = folder/'contracts-1.txt'
        if upgraded:
            (folder/'ai-ladder.txt').write_bytes(b'1150 -1\n')
            if warnings:
                # Buy Gunbot with the starting balance, then fund the second
                # purchase. This exercises a real unlock across two sessions.
                wallet.write_bytes(f'WC1 300 0 {int(time.time()//86400)} 0 0 0 0 0 0 0 0 -\n'.encode())
                run_client(game, folder, True, picker=True)
                require(wallet.read_bytes().split()[1:3] == [b'0', b'2'], 'initial Gunbot purchase failed')
            else:
                wallet.write_bytes(f'WC1 250 2 {int(time.time()//86400)} 0 0 0 0 0 0 0 0 -\n'.encode())
        fund = ['powershell.exe', '-NoProfile', '-NonInteractive', '-File',
                str(Path(__file__).with_suffix('.ps1')), str(launcher), str(state), folder.name]
        subprocess.run(fund, check=True, timeout=15)
        opening = 22600 if upgraded else 22900
        require(int(wallet.read_bytes().split()[1]) == opening, 'wrong funding amount')
        run_client(game, folder, True, warnings=warnings, picker=warnings and upgraded)
        after = wallet.read_bytes()
        require(list(map(int, after.split()[1:3])) == [opening-400, 3 if upgraded else 1],
                'purchase changed other ownership or balance')
        run_client(game, folder, False, warnings=warnings, picker=warnings and upgraded)
        require(wallet.read_bytes() == after, 'restart changed wallet')
        subprocess.run(fund, check=True, timeout=15)
        require(wallet.read_bytes() == after, 'repeat funding changed wallet')
        print('PASS', folder.name, 'upgraded' if upgraded else 'fresh', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True, type=Path)
    parser.add_argument('--launcher', required=True, type=Path)
    parser.add_argument('--deck-warnings', action='store_true',
                        help='check native warnings during a Collection purchase, a picker replacement and both restarts')
    args = parser.parse_args()
    verify(args.game.resolve(), args.launcher.resolve(), warnings=args.deck_warnings)
