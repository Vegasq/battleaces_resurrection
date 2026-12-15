"""Prepare release notes from the same changelog shown in Windows setup."""
import argparse
from pathlib import Path

from server.client_compatibility import PACKAGE_VERSION
from tools.build_client_installer import ROOT, current_changes


def release_notes():
    path = ROOT / 'client_patch/installer/CHANGELOG.txt'
    changes = current_changes(path.read_text(encoding='utf-8'), PACKAGE_VERSION)
    return f"""## Play on Windows

Download **BattleAces-Launcher-{PACKAGE_VERSION}.exe** from Assets below. You need Windows x64 and your own copy of Battle Aces build 37822. The game files are not included.

### For players

Close the game, open the launcher and keep **Client** selected. Choose the folder containing `Battle Aces.exe` and select **Install / Update**. Updating the same folder preserves saves and player identity. Choose **Play** once the launcher verifies the patch. The **Battle Aces Resurrection** desktop shortcut opens the copy installed with your game.

Use `be.sendsignal.cc` to play on the community server. Leave the address blank for offline play.

### For hosts

1. Open **Server**. Choose an empty folder outside the game directory and select **Install Server**, or browse to an existing 0.5.0 server folder.
2. Choose the Ethernet or Wi-Fi address on your shared network, check the port and room limit, then select **Start Server**.
3. When the status reads **Online**, use **Copy Address**. Other players on the same network can paste it into **Server Address** on the Client tab. To join from the host, select **Use on This PC**. Save the address with **Install / Update**, then choose **Play**.
4. Leave the launcher open or minimized while playing. Select **Stop Server** when everyone is done.

LAN sessions leave your router and firewall settings unchanged. To return to the community server, save `be.sendsignal.cc` on the Client tab.

## What's changed

{changes}

## Files and verification

The stable changelog is in `CHANGELOG.txt`. Use `SHA256SUMS.txt` to verify the download. The release manifest identifies the source commit and both embedded packages.

Unofficial community project. [Battle Aces](https://store.steampowered.com/app/2682180/Battle_Aces/) artwork and logo by Uncapped Games.
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.parse_args().output.write_text(release_notes(), encoding='utf-8', newline='\n')
