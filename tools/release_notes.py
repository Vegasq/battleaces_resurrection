"""Prepare release notes from the same changelog shown in Windows setup."""
import argparse
from pathlib import Path

from server.client_compatibility import PACKAGE_VERSION
from tools.build_client_installer import ROOT, current_changes


def release_notes():
    path = ROOT / 'client_patch/installer/CHANGELOG.txt'
    changes = current_changes(path.read_text(encoding='utf-8'), PACKAGE_VERSION)
    return f"""## Play on Windows

Download **BattleAces-Installer-{PACKAGE_VERSION}.exe** from Assets below. You need Windows x64 and your own copy of Battle Aces build 37822. The game files are not included.

**Players** â€” Close the game, open the installer and keep **Client** selected. Choose the folder containing `Battle Aces.exe` and select **Install / Update**. Updating the same folder preserves saves and player identity. Choose **Play** once setup verifies the patch.

Use `be.sendsignal.cc` to play on the community server. Leave the address blank for offline play.

**Hosts** â€” Select **Server** and choose an empty folder outside the game directory. This sets up a new host and leaves existing hosts untouched.

## What's changed

{changes}

## Files and verification

The full release history is in `CHANGELOG.txt`. Use `SHA256SUMS.txt` to verify the download. The release manifest identifies the source commit and both embedded packages.

Unofficial community project. [Battle Aces](https://store.steampowered.com/app/2682180/Battle_Aces/) artwork and logo by Uncapped Games.
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.parse_args().output.write_text(release_notes(), encoding='utf-8', newline='\n')
