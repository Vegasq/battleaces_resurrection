# Battle Aces Resurrection

Play Battle Aces against AI, find a match on the community server, or host games with friends. This unofficial project provides a reversible Windows patch and a game server in one launcher.

**[Download and install](https://battleaces.c0ffee.dev/#install)** · [Latest Windows release](https://github.com/Vegasq/battleaces_resurrection/releases/latest) · [Game updates](https://battleaces.c0ffee.dev/updates/) · [Host a game](#host-a-game)

<a href="https://discord.gg/WXCjxf4TXa"><img src="docs/media/discord-server.webp" alt="Discord" width="28" height="28"></a> [Join the Battle Aces Resurrection Discord](https://discord.gg/WXCjxf4TXa) to find players, arrange matches and get help.

## Install and play

You need **Windows x64** and your own copy of **Battle Aces build 37822**. The launcher includes the client patch, server and runtime. It does not include the game files. Keep an untouched backup of the game.

1. Close the game. Under **Assets** on the [latest release](https://github.com/Vegasq/battleaces_resurrection/releases/latest), download `BattleAces-Launcher-<version>.exe`. Earlier releases call it `BattleAces-Installer-<version>.exe`.
2. Open the launcher and keep **Client** selected. Choose a writable folder containing `Battle Aces.exe` and `GameAssembly.dll`.
3. Enter your player name. For online play, choose **`be.sendsignal.cc`** from the **Server Address** dropdown. Leave the field blank for offline play.
4. Select **Install** for a new patch or **Update** for an older installation. Verification can take a few minutes. When **Play** appears, select it to launch.

**Upgrading from a playtest?** Download the stable launcher and update your existing game folder. Early 0.7.0 builds display the same version and won’t trigger an automatic update. Update your server separately.

For signed updates from the stable 0.6.0 launcher, open **Battle Aces Resurrection** from your desktop and select **Update To** in the banner. Close the game and stop any server running in that launcher first. The launcher verifies the download, applies the client patch and restarts. You can cancel while it downloads. Update dedicated servers separately.

Once verified, **Client → Play** shows your current league, MMR and earned Warpath progress. Type a server address or use the dropdown to switch between the community server and recent LAN addresses. Choose **Save Changes** after editing your name or server. Online play requires matching client and server versions. If **Check** shows **Mismatch**, install the same release on all PCs and the host, then check again. **Play Offline** starts one session with your saved player settings even if the server is down.

**Settings** has AI and Proving Grounds options. **Progression** holds the Battle Pass and rating reset. **Install** holds the game folder, deck reset, reinstall and uninstall. **Changelog** has the release notes.

![Client Play tab showing a sample Emerald profile, Warpath progress, server activity and Play Offline](docs/media/updates/play-060.webp)

Starting with **0.6.0**, the **Battle Aces Resurrection** desktop shortcut opens the resizable launcher stored with your game. You can move or delete the original download. Choose **Play** or **Play Offline**. To skip the launcher, run `Start Battle Aces.cmd` in the game folder. You can close the launcher while playing unless it is also hosting your LAN game.

<details>
<summary>How to check your game build if verification fails</summary>

Run this in PowerShell with your own game path.

```powershell
(Get-FileHash -Algorithm SHA256 -LiteralPath 'D:\BattleAces\GameAssembly.dll').Hash
```

The original build 37822 DLL has SHA-256 `e59d08c01479b27404778048d7e13546dbf3771f6b3912744c7c2bdf80c4e758`. If you already installed the patch, check `.battleaces-resurrection/original/GameAssembly.dll` in the game folder. The active DLL changes during patching.

The installer also checks the other game files. If any are missing or from a different build, restore a complete working copy from your backup.

</details>

## Choose a match

Starting in **0.6.0**, new profiles enter **Proving Grounds**. Select **1v1** to face the next bot immediately. Team modes unlock after five wins. Try Deck and Custom remain available.

Outside Proving Grounds, use **Play Offline** beside **Play** to skip the search and start a solo match from the 1v1, 2v2 or 2vAI button. The next regular **Play** uses your saved server again.

| Mode | What to expect |
| --- | --- |
| **Try Deck vs AI** | Start immediately on your PC. In **Edit Deck**, choose Platform 17, Test Grid, Desert or a local practice map. |
| **1v1 or 2v2** | Search for players for up to 30 seconds. AI fills remaining seats. |
| **2vAI** | A second player can join as your teammate during the same search window. |
| **Custom** | Invite players on the same server for 1v1, 2v2 or two players vs AI. |

### Team play in 0.7.0

Online play requires the same release on the server and every PC. Use **Check** in the launcher to compare versions.

- **Custom** — The host selects **Game Mode**. Choose **2v2** for four human players or **2 vs AI** for two teammates against bots. Choose **Beginner** for a gentle first game or **Matched** for individual opponents. Invite the remaining players and start once the human seats are full.
- **Public matchmaking** — After both teammates unlock team modes, open **Friends** and invite a player for 2v2 or 2vAI. Once they accept, the leader selects **Play**. You stay on the same team through bot fill.
- **If a start fails** — After the server accepts both players, a failed start returns you to the menu. Wait for the error, then retry **Play**. If you lost the connection, reconnect first.

In public **2 vs AI** and Custom **2 vs AI – Matched**, each teammate sets one opposing bot’s difficulty. Use **Client → Settings** to choose Auto or a fixed AI rating and select **Save AI Settings**. For example, 1,000 and 100 give you one Normal and one Easy10p opponent. Both enemies can attack either teammate.

In **Client → Progression**, select **Add War Credits** to cover your unowned blueprints. Buy the units you want in Collection. This leaves your Proving Grounds and pass progress unchanged.

You can keep the community address saved for solo play. By default, matches with only one human run locally and stay out of server match history. Matches with other players run on the host.

### Make a practice map in 0.6.0

1. In the launcher, select **Map Editor**, then **Open Map Editor**. Paint on the empty grass field, choose **New map** to set a size, or open a saved map with **Ctrl+O**.
2. Click a terrain tile and drag. Trees block ground units. Grass and dunes are walkable. Choose **Off** under **Symmetry** to paint only one spot. Hold Shift while painting to restore the original terrain.
3. Choose **Bases & workers**. Drag a numbered base or any worker to move the whole group. Press **R** to rotate it. To add an expansion, select **+ Player 1** or **+ Player 2** and click the map.
4. To duplicate an existing half, choose **Copy half**, select the side to keep and review the preview. Check **Include bases and workers** to rotate them too. **Apply rotation** replaces the other side. **Undo** restores it.
5. Use **Movement** to check paths. If a base or worker gets cut off, **Show problem** takes you there. **Save** updates the open file. **Save As** keeps a new JSON project even if paths are blocked.
6. Choose **Save for Try Deck**. The editor writes a playable `.bamap` directly to **Documents / Battle Aces / Maps**. **Open Maps folder** shows the saved files.
7. Open **Edit Deck** and use the dropdown above **Try Deck**. Choose **Local /** followed by your filename. The list refreshes between matches while the dropdown is closed. Reopen either file in the editor to continue editing.

Local practice maps use simplified scenery, one starting base per player and up to four expansions each. **Custom 1v1** uses Platform 17. Your saved maps stay local to Try Deck, which also works offline.

### Player profile, Aces and daily rewards in 0.6.0

The experimental profile screen is off by default. With the game closed, check **Client → Settings → Enable player profile**. That choice saves immediately and takes effect on the next launch, including from the desktop shortcut. Turning it off hides Match History and Ace selection. The game keeps recording results and granting daily rewards.

With the screen enabled, select your portrait in the upper left of the main menu. **Summary** shows your selected deck, shared rating, wins, completed matches and Warpath levels. **Match History** shows the five most recent results with both teams’ decks. Counts and history start with this update and stay on this PC.

Select any of the seven Aces to preview their portrait, banner and signature deck. **Equip Ace** applies the portrait, banner and army paint together. **Use Deck** separately replaces your selected deck. A required pass level or **Deck Locked** means you still need cosmetics or units. Select the same Ace again to return to your own loadout.

On each of your first seven login days you earn one cosmetic automatically. The day changes at midnight UTC. Missed days don’t break the track. Select **Daily Rewards** on your profile to review the items, then equip them in **Cosmetics**.

### Season One Battle Pass in 0.6.0

Select **Warpath** below your portrait to open the original Battle Pass screen. Use the arrows to browse all 20 rewards and select a tile to preview it. Completed matches earn 90 XP a minute, up to 900 XP per match. Every 5,500 XP earns a cosmetic you can equip in **Cosmetics**. Both original tracks are available in one local season. Select **Continue** on Match Results to see the XP you earned and your progress toward the next reward. Check **Contracts** on the right of the main menu for today’s goals.

To use all the cosmetics immediately, close the game and choose **Client → Progression → Unlock All** in the launcher. XP keeps accumulating. Choose **Use Earned** to keep your progress, or **Reset Pass → Confirm Reset** to start at zero and lock all 20 rewards again. Your MMR and Proving Grounds progress stay intact. [Battle Pass details](docs/battle-pass.txt)

### Daily and Seasonal Contracts

Everyone gets the same two daily tasks at **00:00 UTC**. A new seasonal task appears each Monday. You have until the end of the four-week season to finish them. Goals include playing or winning matches, building units and destroying enemy units. Both online and offline matches count. Try Deck and replays do not.

Select **Continue** on Match Results to see your progress. Contracts award Warpath XP and War Credits. Each daily task pays 100 credits. Seasonal tasks pay 640 or 900. [Contract rules and calendar](docs/battle-pass.txt)

### War Credits

Your local wallet starts with **300 War Credits**. Completed matches pay 5 credits per minute of game time for up to 10 minutes, plus 10 for a win after at least one minute. Check your balance beside the blue credit symbol on the main menu.

Select a locked unit in **Unit Blueprints** on the right of the main menu, or choose a slot in **Unit Deck** and select a locked unit there. Press the credit price to review the blueprint. Confirm its price to buy it permanently or choose **Close** to go back. A Gunbot costs 300, for example. Proving Grounds rewards remain separate. Your previous unlocks, purchases and balance stay with your local profile when you reset the cosmetic pass or change servers.

### Leagues, MMR and Proving Grounds in 0.6.0

Open **Client → Play** in the launcher to see your league and MMR. New profiles start at **1,000 MMR**. Your play buttons show your rating. Match results show both sides and how many points you gained or lost.

Open **Proving Grounds** below your portrait to preview rewards. Use **Back** to return to the menu. New profiles enter automatically. To replay on a returning profile, choose **Client → Settings → Automatic AI rating → Proving Grounds → Save AI Settings** in the launcher. Your MMR stays the same.

Choose **1v1** from either **Play** or **Play Offline**. Your next Proving Grounds opponent loads on your PC without a player search. The first four wins unlock **Guardian Shield**, **Airship**, **Bulwark** and **Recall** in order. Your fifth win opens **2v2** and **2vAI** and restores normal matchmaking. Players who already graduated before Contracts keep their full roster. The launcher’s **Unlock All** applies to cosmetics. To leave the series early, clear **Proving Grounds** in **Client → Settings** and select **Save AI Settings**.

During the series you play with a temporary deck. Shade and Stinger are in free rotation to fill the two remaining slots alongside the six free units. You can edit the deck for this session. When the series ends, Shade and Stinger stay available. Your previous deck returns if all its units are unlocked.

Solo 1v1, 2v2 and 2vAI on Auto share your rating with all-human 1v1, Custom 1v1 and 2v2. Online scoring requires an updated host and all players on updated clients. Each PC saves its own rating and reports it on the honor system. The host relays these scores. Matchmaking still uses the existing queue.

- For unranked practice, clear **Automatic AI rating**, enter **0–2,000** and select **Save AI Settings**. To return to the ladder, check **Automatic AI rating** and save again.
- **Client → Progression → Reset Rating** sets the shared rating to zero, restarts Proving Grounds at 0/5 and turns Auto back on. Fixed AI practice leaves human matchmaking rated.
- **Try Deck** keeps its own difficulty in **Settings → General**. Try Deck, replays, server-hosted bots and aborted games never change your rating.

**Check** in the launcher shows reachability, version and ping on supported servers. In the game, open **Settings** to see your installed build and current connection. **Local AI** means the match is running on your PC.

![Crabs moving into formation during local practice](docs/media/crabs-2026.gif)

## Host a game

Everyone needs a patched client. Only the host needs to install a server.

Open **Server** in the same launcher. Choose your build 37822 game folder and a **separate empty folder** for the server, then select **Install Server**. Setup imports data from a temporary copy. Allow space for roughly one extra copy of the game. Installation leaves the source game untouched and the server stopped.

### Play on the same network

Updating the launcher leaves existing server folders unchanged. Use a server installed by this build, or choose an empty folder and select **Install Server**. Keep your old folder as a backup. Replace early 0.7.0 playtest builds on all PCs, including the host.

![Server tab with a sample Ethernet adapter, game port and room limit](docs/media/updates/lan-060.webp)

1. In **Server**, select the Ethernet or Wi-Fi address shared with the other PCs. **This PC only** is for testing on one machine.
2. Choose the game port and **Max Rooms**. The default is TCP `47623`. If it is busy, the launcher suggests another port.
3. Select **Start Server**. When it shows **Online**, choose **Copy Address** and send the address to the other players.
4. On each joining PC, paste the whole address into **Client → Play → Server Address**. To enter a custom port here, use launcher 0.6.0 or later. On the host, **Use on This PC** fills in the address for you.
5. Choose **Save Changes** to save the address, then **Play**. Keep the hosting launcher open or minimized. Choose **Stop Server** when finished.

LAN sessions disable UPnP and the dashboard. The launcher leaves existing firewall and router rules unchanged. To return to the community server, save `be.sendsignal.cc` on the Client tab again.

### Run a standalone server

Use the **Battle Aces Server** desktop shortcut or `Start Server.exe` in the server folder. On first start the host creates its configuration and certificate. Press **Ctrl+C** in its console to stop it.

The standalone host uses `config/host.json`. New open-access hosts can request temporary UPnP forwarding for the game port. The default is TCP `47623`. Anyone who can reach an open-access host can join. See the [Windows host guide](docs/windows-server-quickstart.txt) for network settings, backups and invite-only hosting.

<details>
<summary>Standalone server dashboard</summary>

Open [the local dashboard](http://127.0.0.1:47624) on the host to see players, games and match history. Keep this separate port private. The dashboard has no login.

![Server dashboard showing sample matches and players](docs/screenshots/server-dashboard.png)

</details>

## Updates, replays and recovery

Starting in **0.6.0**, choose **Replays** below **Friends** on the main menu. Browse your saved matches by date, teams, mode and duration. Select **Watch**, then **Options → Leave Replay** to return and watch another match. **Load Replay File** opens a local recording from another folder.

You can also open the launcher's **Replays** tab, select a match and choose **Watch**. This starts the game offline for that session. The launcher uses the selected client's local profile. Unreadable and empty recordings are disabled. Neither route requires the experimental player profile.

For diagnostics, scroll down in **Client → Settings** and check **Enable developer menu** with the game closed. The next launch adds **Developer** below **Replays**. It shows client and game builds, profile, replay count, connection status, FPS and frame time. This optional panel uses the game's controls and restores local replay loading. It does not enable the original development build's full toolset.

![Replays tab with five sample recordings, match details and the Watch button](docs/media/updates/replay-library-060.webp)

- **Update To** installs a newer signed release from the launcher banner. If the launcher offers a browser download, open the downloaded launcher and choose the same game folder. Use **Reinstall** to apply a matching patch again.
- **Watch a replay on 0.5.0** by closing the game and opening `Watch Replay.cmd` in the game folder. Choose a local `.rep` file. This shortcut also works in 0.6.0.
- **Reset Selected Deck** restores the Starter deck with Crab and King Crab. Your saved decks stay intact.
- **Uninstall Patch** restores the original game files and keeps your saves. It cannot restore the original online services.

Back up the entire `.battleaces-resurrection/` folder privately before moving the game. It contains your profiles, settings, identity files and recovery data. The server address, port and local profile select your identity. If your progress seems missing, check those three values first.

<details>
<summary>Windowed mode and solo AI hosting</summary>

Close the game and edit `.battleaces-resurrection/client-config.json` in the game folder. Set `"fullscreen": false` to start in a window. Set `"solo_ai_host": "server"` to keep solo queue matches on the host, or use `"local"` for the default. Try Deck always runs locally.

</details>

For hosts, keep `config/` including its private keys, `data/` and `assets/` together. Use a new folder for a fresh install.

## Guides and project status

- [Windows client](docs/windows-client-quickstart.txt) · [Windows server](docs/windows-server-quickstart.txt) · [Combined launcher](docs/combined-installer.txt)
- [Dashboard](docs/server-dashboard175.txt) · [Experimental Linux and Wine hosting](docs/linux-server-quickstart.txt)
- [Offline AI ratings](docs/offline-ai-ladder.txt) · [Local map editor preview](docs/map-editor-preview.txt) · [Map engineering notes](docs/map-engineering.md)
- [Developer setup](README.txt) · [Documentation index](docs/INDEX.txt) · [Release acceptance](docs/RELEASE_ACCEPTANCE.txt)

Online latency and recovery from connection interruptions are still under evaluation. The [roadmap](docs/REMAINING_DELIVERY_PLAN.txt) tracks outstanding compatibility and privacy checks.

[Battle Aces](https://store.steampowered.com/app/2682180/Battle_Aces/) artwork and logo by Uncapped Games.
