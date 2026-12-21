"""Prepare release notes from the same changelog shown in Windows setup."""
import argparse
from pathlib import Path

from server.client_compatibility import PACKAGE_VERSION
from tools.build_client_installer import ROOT, current_changes
from tools.build_pages import base_version


def release_notes():
    path = ROOT / 'client_patch/installer/CHANGELOG.txt'
    changes = current_changes(path.read_text(encoding='utf-8'), PACKAGE_VERSION)
    base = base_version(PACKAGE_VERSION)
    story = base + '/' + (f'#patch-{PACKAGE_VERSION}' if base != PACKAGE_VERSION else '')
    return f"""## Play on Windows

[See what’s new in {PACKAGE_VERSION}](https://battleaces.c0ffee.dev/updates/{story}) · [Installation guide](https://battleaces.c0ffee.dev/#install) · [Join Discord](https://discord.gg/WXCjxf4TXa)

Download **BattleAces-Launcher-{PACKAGE_VERSION}.exe** from Assets below. You need Windows x64 and your own copy of Battle Aces build 37822. The download includes the patch and server. It doesn’t include the game files.

### For players

1. Close the game, open the launcher and keep **Client** selected. Choose the folder containing `Battle Aces.exe`. Use your existing folder to keep your saves and player identity.
2. Enter your player name and choose `be.sendsignal.cc` for the community server. Select **Install** for a new patch or **Update** for an existing one.
3. After verification, choose **Play** or **Play Offline**. The **Battle Aces Resurrection** desktop shortcut opens the launcher next time.

In **Client → Play**, check your ping and see how many players and matches are active on supported servers. After changing your name or server, select **Save Changes**.

If you used 0.5.0 or an early 0.6.0 test build, download the new launcher once. For future signed releases, close the game, stop any server running in the launcher and select **Update To** in the banner. Update dedicated servers separately.

### For hosts

1. Open **Server**. Select the server installed by this launcher or choose a new empty folder outside the game directory and select **Install Server**. Keep any older installation as a backup.
2. Choose the Ethernet or Wi-Fi address on your shared network, check the port and room limit, then select **Start Server**.
3. When the status reads **Online**, use **Copy Address**. Other players on the same network can paste it into **Client → Play → Server Address**. To join from the host, select **Use on This PC**. Select **Save Changes**, then **Play**.
4. Leave the launcher open or minimized while playing. Select **Stop Server** when everyone is done.

To return to the community server, choose `be.sendsignal.cc` from the server dropdown and select **Save Changes**.

## What's changed

{changes}

## Files and verification

The full changelog is in `CHANGELOG.txt`. Use `SHA256SUMS.txt` to verify the download. The launcher uses `release-manifest.json` and its detached signature, `release-manifest.json.sig`, to verify signed updates.

Unofficial community project. [Battle Aces](https://store.steampowered.com/app/2682180/Battle_Aces/) artwork and logo by Uncapped Games.
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.parse_args().output.write_text(release_notes(), encoding='utf-8', newline='\n')
