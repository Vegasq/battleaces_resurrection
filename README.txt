BATTLE ACES RESURRECTION
Developer reference for the Windows x64 client patch and game server.
For installation, play, hosting and recovery, see README.md.

START HERE
  Stable builds       https://github.com/Vegasq/battleaces_resurrection/releases/latest
  Community           https://discord.gg/WXCjxf4TXa
  Player website      https://battleaces.c0ffee.dev/
  Work queue          docs/REMAINING_DELIVERY_PLAN.txt
  Release gates       docs/RELEASE_ACCEPTANCE.txt
  Evidence            docs/STATUS.txt
  Topic index         docs/INDEX.txt
  Private worksheet   DEV.txt in the primary checkout

RELEASES AND COMPATIBILITY
  Use the published release manifest and SHA256SUMS.txt to identify a
  distribution. A branch, local build or draft can be ahead of the public
  release. The manifest names the exact source commit and package hashes.
  The build 37822 game files must come from the player's own installation.

  The Windows launcher bundles Client and Server. Version 0.5.1 adds LAN
  hosting controls and custom client ports to the 0.5.0 launcher. The
  0.5.1 client can still join the 0.5.0 community server. See
  docs/combined-installer.txt and client_patch/installer/CHANGELOG.txt.
  The default endpoint is be.sendsignal.cc on TCP 47623.

  Keep runtime evidence separate from release availability. RUNTIME_VALIDATED
  remains false. The roadmap tracks open privacy, deployment, compatibility
  and multiplayer qualification work. Historical package identities and
  acceptance results remain in their dated evidence files.

PLAY AND HOSTING REFERENCES
  docs/windows-client-quickstart.txt   Install, launch, update and recover
  docs/try-deck-maps.txt              Local practice maps and test scope
  docs/windows-server-quickstart.txt   Standalone hosting and configuration
  docs/server-dashboard175.txt        Dashboard access and match history
  docs/linux-server-quickstart.txt     Experimental Wine hosting and relocation
  docs/linux-client-quickstart.txt     Experimental Wine client setup
  docs/map-editor-plan.txt            Deferred editor and Turtle Rock example

  A launcher LAN session uses the selected local address, disables UPnP
  and the dashboard, and ends with the launcher. Start Server.exe uses
  config/host.json independently. The open-access host allows reachable
  players to join. See the host guide for invite-only deployment.

SOURCE LAYOUT
  server/                  Coordinator, protocol, simulation workers and host
  client_patch/installer/  Windows launcher, LAN session and changelog
  client_patch/src/        Native game integration
  client_patch/patcher/    Build verification, patch and restore
  client_patch/launcher/   Client configuration and launchers
  client_patch/transport/  Connection and match transport
  rust/snapshot-decoder/   Native server state decoder
  tools/                   Asset import, packaging, diagnostics and audit
  tests/                   Source tests and gated integration cases
  deploy/pages/            Player website source
  docs/                    Guides, plans and historical evidence
  local/, build/, dist/    Ignored inputs, artifacts and retained evidence

DEVELOPER CHECKS AND BUILDS
Read AGENTS.md before project work. Source validation runs on Python 3.12
and 3.14.8. Check .github/workflows/ for the full test and Rust commands.

  python -m unittest discover -s tests -v
  python -m tools.audit_repository --history

The audit checks the Git index and history. Stage the intended files before
running it. Record skips and report native checks separately.

Use Visual Studio x64 C++ tools and the Windows SDK for native builds.

  powershell -File client_patch/build.ps1
  powershell -File server/build_launcher.ps1

See docs/combined-installer.txt for Windows packaging and release notes.
Keep original assets, generated packages and private data outside Git.

For patch development, close the game and use a disposable working copy.
Replace <game> with that folder. Keep the untouched recovery copy separate.

  python -m client_patch.patcher.patch_client --game-dir "<game>" --dry-run
  python -m client_patch.patcher.patch_client --game-dir "<game>"
  python -m client_patch.patcher.patch_client --game-dir "<game>" --restore

PLAYER WEBSITE
  .github/workflows/pages.yml builds an isolated GitHub Pages artifact
  on website changes to release/0.5.1 and main. The build verifies the
  three images against the press kit. It reads the game icon from the
  verified public launcher as data. Only the icon and a download link
  go onto the website. Browser updates accept stable releases only.

  For a Windows PowerShell 7 preview, use an empty output folder from the
  repository root. Append --art-dir "<Steam Store Art folder>" to the
  build command to use the same images from the local press kit.

  New-Item -ItemType Directory -Force -Path dist
  gh api repos/Vegasq/battleaces_resurrection/releases/latest > dist/stable.json
  $release = Get-Content -Raw dist/stable.json | ConvertFrom-Json
  $name = "BattleAces-Launcher-$($release.tag_name.Substring(1)).exe"
  if ($release.assets.name -cnotcontains $name) { $name = "BattleAces-Installer-$($release.tag_name.Substring(1)).exe" }
  gh release download $release.tag_name -p $name -O dist/setup.exe
  python -m tools.build_pages --release dist/stable.json --installer dist/setup.exe --output dist/pages
  python -m http.server 8000 --bind 127.0.0.1 --directory dist/pages

DOCUMENTATION HISTORY
  docs/history/2026-10-24/ preserves the original checkpoint records.
  Use the current roadmap for open work and docs/INDEX.txt for navigation.
