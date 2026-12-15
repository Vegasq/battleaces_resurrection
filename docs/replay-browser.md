# Replays and developer tools in 0.5.1

Open **Replays** below **Friends** on the main menu. The newest five recordings appear first. Click a match or **Watch**. Choose **Options → Leave Replay** to return to the menu and pick another match. **Load Replay File** opens the original file selection route for recordings stored elsewhere.

The Windows launcher also has a **Replays** tab. Its **Watch** button starts the installed game offline with the selected file and leaves the launcher open. Use **Refresh** after copying a file into the active profile's AutoSaveReplays folder. The launcher checks the active installation and profile again before starting the game.

To show **Developer** under **Replays**, close the game and scroll to **Enable developer menu** in **Client → Settings**. The setting persists per local profile and starts off. This panel shows the client and game builds, active profile, recording count, connection status, average menu FPS and frame time. It also offers **Load Replay File**. The performance numbers measure rendered Unity frames while this panel is open. They do not measure simulation cost or network delay.

## What survives in the retail build

The build 37822 asset catalog and the serialized UI objects still describe development screens. Comparing their script references with the compiled type table explains which routes can run. An inactive prefab alone cannot handle a click.

| Original surface | Evidence in the shipped files | Current behavior |
| --- | --- | --- |
| In-game replay player | UIInGameReplayController and the original replay loader survive. | The original game provides playback, speed, camera and perspective controls and Leave Replay. |
| Debug menu | UIDebugContent references map and mode lists, game creation, joining, spectating and speed controls. Its class and the draggable panel script are absent. | The optional Developer panel uses the main menu's existing controls. |
| Debug replay panel | UIDebugReplayController is absent. The original Load button has no serialized click action. See replay-failure-recovery.txt, follow-up 226. | The new browser sends a selected file to the working native loader. |
| AI and unit tools | Prefabs describe local AI setup, deck and script selection, pausing AI, and unit placement. Their UI controllers are absent. | These controls remain unavailable. |
| Performance, audio and cosmetics | The original performance, audio options and cosmetic swap scripts are absent. | Developer reads frame count and connection information from the running client. |
| Debug inventory | DebugInventoryServiceUIController survives with inventory and Steam service calls. The panel also references missing UI support. | No inventory service calls are enabled. |

## Implementation and verification

Both browsers use profile-local .rep files. They read team membership from army alliances and compute duration from recorded input batches at 20 Hz. Dates use the file's local modification time. A recording doesn't supply a verified winner. Match History and the profile opt-in are independent.

The in-game list uses the original menu's Doozy buttons with independent unbound IDs. It decodes one visible row per menu poll. Playback reopens and validates the file under a pinned handle before calling LoadReplayFromFile. Leave releases ownership after the world is idle. A second selection in the same process starts a new replay session. A command-line replay is consumed only once.

The muted offline check with two complete 1v1 recordings entered through Watch and then a row click. Both reached playback and returned to the original menu. It used the original ReplayEndGame callback to leave. The check also covered paging, a four-player recording, an empty recording, and developer mode on and off. The launcher fixture in tests/installer_play.cs verifies arguments with a stand-in process, checks a removed file and confirms the profile lock. These checks do not cover every imported recording or physical input in the Windows file chooser.
