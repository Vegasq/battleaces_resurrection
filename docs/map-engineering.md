# Battle Aces map engineering notes

Updated 2026-12-14 for game build **37822**. These notes cover five exports, the native Test Grid path test, Turtle Rock and TempleMap on `release/0.5.1`. Section 5 covers the Turtle Rock variants and section 6 covers TempleMap. Recheck these observations before applying them to another game build.

**Start with the symptom.** A map has several representations. An edit can be correct in one and missing in another.

| Symptom | First check | Evidence to collect |
| --- | --- | --- |
| Same terrain, wrong bases or teams | Scene key, mode and initial actions | Layout fingerprint and ordered list of owners |
| A unit walks through a visible cliff | The simulation's cell bytes and blocker entities | A path across the changed cells and one unaffected control |
| An expansion belongs to the wrong player | Owner and expansion order in both the spawn and the Unity marker | One unique marker per active slot and order |
| Workers stand beside the ore | World positions of worker points, marker transforms and visible mesh bounds | Separate distances for marker to mesh and workers to mesh |
| Icons extend past the minimap | World extents, cell size and pathfinding texture dimensions | Compare an off-center HQ, its expansion and a moving unit |
| A preview looks right but clicks miss | Camera projection and screen-to-world conversion | A physical click, its resolved world point and the unit's destination |

For [normal Try Deck selection](try-deck-maps.txt), the client uses installed scenes. The [standalone editor](map-editor-preview.txt) works with private exports and optional Turtle Rock and TempleMap templates. In-game verification used a disposable client with custom scene data. Both maps remain outside the normal map picker.

## 1. Identify the layout before editing

The [template reader](../tools/map_template.py) opens a gzip-compressed `GameData` protobuf. The table counts starting entities in the exports before the client fixes developer-map ownership. The last column counts unequal **pairs** after a half turn.

| Export | Cells | CRC32 | Cores | Expansions | Air / ground blockers | Unequal pairs |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `map-1v1.pb.gz` | 542 x 540 | `7bbeb40a` | 2 | 8 | 0 / 0 | 771 |
| `map-2v2.pb.gz` | 542 x 540 | `7bbeb40a` | 4 | 16 | 2 / 8 | 771 |
| `map-2vai.pb.gz` | 542 x 540 | `7bbeb40a` | 4 | 16 | 2 / 8 | 771 |
| `map-1v1-test-grid.pb.gz` | 240 x 240 | `2b4df867` | 2 | 2 | 0 / 0 | 4 |
| `map-2v2-desert.pb.gz` | 586 x 552 | `0edb3a23` | 4 | 16 | 2 / 8 | 15 |

The three standard exports share identical cell bytes. Even the scene key is shared by 2v2 and 2vAI, whose exported mode numbers are 2 and 5. The editor's SHA-256 fingerprint includes the mode, scene, name, dimensions, header, cell body and ordered create actions. Player details are excluded. See `MapTemplate.metadata()` for the exact serialization.

### Wire fields used by the reader

Numbers below are protobuf field numbers relative to the containing message. A dot descends into a submessage.

| Message | Fields observed |
| --- | --- |
| `GameData` | 1 game configuration, 2 repeated initial actions |
| Game configuration | 4 map, 36 game mode |
| Map | 1 scene key, 2 display name, 3 checksum, 5 cell data |
| Initial action | 2 create entity, when present |
| Create entity | 1 type, 2 army, 3 position, 4 rotation, 5 repeated setup messages |
| Setup | 1.1 expansion order, 3.1 repeated worker points |
| Worker point | 1 position, 2 rotation |

Known entity types are 3 for cores, 19 for dormant expansions, 88 for air blockers and 89 for ground blockers. Preserve other types, unknown fields, action order and setup data. Missing zero-valued scalars are normal in these protobufs. Decode position components 1 and 3 as X and Z. Interpret each scalar as signed 64-bit fixed point divided by `2^32`. The experiment used the same representation for quaternion components X, Y, Z, W.

### Terrain bytes and revision files

| Byte offset within cell data | Meaning |
| --- | --- |
| 0 through 3 | Width, unsigned 32-bit little-endian |
| 4 through 7 | Height, unsigned 32-bit little-endian |
| 8 through 15 | Uninterpreted bytes preserved from the source |
| 16 onward | One byte per cell, row-major, body index `row * width + column` |

Require `16 + width * height` bytes. Compute CRC32 over the complete cell data, including its header. Store it in map field 3. The private preview's `tr-terrain.bin` adds a four-byte checksum prefix for transport. **Strip that prefix** before supplying cell data to the game. A 448 x 448 grid has 200,704 cells, 200,720 bytes of cell data and a 200,724-byte private file.

The original [version 1 project reader](../tools/map_project.py) applies terrain edits to the same fixed-size template. Runs are sorted `[body index, count, value]` triples contained in one row. Linked edits store the smallest index in each rotation group once. The reader rejects duplicates, overlaps, border edits, mismatched fingerprints and values outside 0 and 2. An unchanged export keeps its original gzip bytes. An edited export preserves starting actions and updates the cell data and CRC. Version 1 cannot express the resize and relocated objects in the private preview.

## 2. Convert coordinates and test movement

Use zero-based columns and rows. The measured Test Grid results support the following cell-center convention with two cells per world unit. The editor's second axis corresponds to world Z. Unity Y is height.

```text
X = (column + 0.5 - width  / 2) * 0.5
Z = (row    + 0.5 - height / 2) * 0.5

column = floor(2 * X + width  / 2)
row    = floor(2 * Z + height / 2)
```

The inverse is a working convention for inspection. Exact native rounding at cell boundaries and projection on other scenes remain open. Check bounds before indexing. Keep camera direction separate from grid storage.

For a half turn, use `(width - 1 - column, height - 1 - row)`. One clockwise quarter turn in a square editor grid uses `(width - 1 - row, column)`. [The symmetry helpers](../tools/map_symmetry.py) retain unique cells on seams. Preserve measured asymmetries unless a deliberate edit replaces them.

**Native movement evidence.** On Test Grid, changing columns 126 through 135 and rows 150 through 161 from 2 to 0, plus their half-turn partners, made the tested ground units detour. The first patch spans X from 3 to 8 and Z from 15 to 21 under the convention above. Its opposite covers columns 104 through 113 and rows 78 through 89.

As a quick check, cell (126, 150) has body index 36,126, byte offset 36,142 including the header, and world center (3.25, 15.25). Its opposite, (113, 89), has world center (-3.25, -15.25).

The [path test](../tools/verify_map_pathing.py) sent one army from (34, 18) to (-32, 18) and the other along the half-turned route. The largest separation from the stock track was 4.5692 world units on each side. Both arrived within tolerance at sample frame 672. Control routes at Z = 7 and -7 showed zero change. Stock repeats matched. This supports 2 as traversable and 0 as blocking for that ground movement test. Air movement, sight and building placement need separate tests.

## 3. Move a base and its workers together

The installed developer maps have two sets of bindings. [Practice setup](../client_patch/src/practice_maps.cpp) checks the selected scene and original starting actions, then assigns armies and expansion orders. [Scene initialization](../client_patch/src/practice_map_markers.cpp) sets the corresponding `MapBaseFund` marker fields before `Map.Init`. Standard Try Deck leaves its normal configuration in place.

On Test Grid both exported expansions have owner 0. After correction the four actions belong to armies 0, 1, 0, 1 in order, with one expansion of order 0 per army. The four scene markers must agree. Desert has 20 base markers for 30 create actions because ten entities are blockers. Match by scene, army, HQ flag and expansion order. A correct count alone can conceal two swapped owners.

**Worker positions are absolute in the tested Test Grid actions.** For example, the core at (28, 28) has a worker point near (28.786, 47.433). The private relocation kept each point's displacement from its old base. For a yaw change around world Y, use the same rotation for the core and its worker points.

```text
dx = oldWorkerX - oldBaseX
dz = oldWorkerZ - oldBaseZ
newWorkerX = newBaseX + cos(yaw) * dx + sin(yaw) * dz
newWorkerZ = newBaseZ - sin(yaw) * dx + cos(yaw) * dz
newRotation = yawQuaternion * oldRotation
```

Use radians for the trigonometric functions. Keep heights and resource setup intact. Rotate the original orientation once. In the preview both HQs turned -90 degrees and both expansions kept their facing. Move the matching Unity markers as well.

For the example above, moving the HQ to C at (-33, 67) and turning it -90 degrees puts the first worker at (-52.433, 67.786). This matches the recorded point. A mirrored X result is a useful first sign that the yaw convention differs.

### Why workers appeared beside their platforms

In the enlarged preview, seven of eight HQ ore renderers stayed 80 to 96 world units from their moved markers. One followed correctly. Checking only `Transform.position` missed the error. Compare each active renderer's world-space `bounds.center` with its marker in the XZ plane.

The private experiment reused the correctly moving HQ's local-space mesh on a child of each affected marker, kept the original shared material and disabled the displaced renderer after checking the new bounds. The smaller expansion platforms already followed their markers. The result is consistent with baked geometry. The exact batching mechanism remains unconfirmed.

| Measurement in both final runs | Result |
| --- | ---: |
| HQ renderer center to marker, 8 platforms | 0.0034 world units |
| Expansion renderer center to marker, 8 platforms | 0.0525 world units |
| Maximum worker-group center to visible platform center | 0.181 world units |

Each HQ has four groups of eight points and each expansion has four groups of four. The check grouped consecutive points, averaged each group's X and Z, then matched the nearest unused rendered platform of the same kind. It covered all 96 configured points and 16 platforms. It measures group centers. Individual harvesting behavior, alignment through construction and the ordering on other maps still need testing.

### Worker borders are separate scenery

Platform 17 draws the ore, the empty pad and the metal frame separately. The first custom previews moved the ore and checked its bounds. They missed two other placements.

* At an HQ, four individual surrounds belong to the player-base environment. The active Test Grid markers supply the ore sheets. Load the installed `Env1v1_Resource_Main_LP` model and `Env1v1_Resource_Main_Mat` through the game's asset registry. The four measured stock transforms put the origin about 0.028 units across and 3.646 forward from each ore sheet, in its yaw-aligned axes. Subtract 4.23 from its world Y and 89.9° from its yaw. Use uniform scale 1.645. The ore uses Y scale 0.2. Preserve the new object's world scale and parent it outside the ore's switchable On child.
* Each expansion uses one `Resource_Small` model for all four surrounds. Keep its local mesh when it already follows the marker. On the displaced expansion, the transform moved but the combined renderer stayed near (37.93, -37.07). Bind the installed `Env1v1_SmallResource_LP` mesh to a child with the original material instance. Disable the displaced renderer only after validating the replacement. Project the four stock socket positions through this expansion's yaw when comparing them with the worker groups.

The [private preview helper](../tools/map_preview/worker_borders.hpp) uses the 37822 addressable models directly. The disposable Test Grid client includes it after the native table loader and polls `ba_map_borders::ready()` on the Unity thread after relocating the markers. Stop polling on success or exception. It assumes one match per private process. A new scene in the same process would need a new installation state. The regular client does not include this helper.

The [scenery helper](../tools/map_preview/worker_clearance.py) computes distance from every cell center to the active worker positions. Keep large details 5.65 units away and palms 7.4 units away so the rails remain visible. Call `add_mounts(starts, quad)` before writing the scenery to put a shallow plate beneath each HQ frame's rear tabs at exposed shorelines. These plates and the foliage changes leave the collision grid and create actions intact.

For a captured layout, run the [frame check](../tools/verify_map_borders.py) against its own unmodified revision and native log. It requires 8 HQ frames, 2 expansion assemblies, 16 visible pads and all 96 worker positions. Each group must match a unique pad and frame socket within 0.3 world units. It also checks model scale, height and world bounds independently.

```powershell
python -m tools.verify_map_borders local/preview/revision.pb.gz local/preview/native.log
```

Private evidence lives under `local/cartography/ingame/`. The first hidden stock capture in `rimStock01/` produced black images. Use `rimStock02/` for the stock comparison. The first TempleMap pass in `rimBD01/` revealed leaves covering the expansion edges. The next runs in `rimBD02/` and `rimRockAC01/` cleared the foliage and exposed detached rear tabs at the coast. The final scenery files are `mounted-scenery.bin` under each assignment in `temple/` and `dec14/`. The paired Turtle Rock directories use a trailing 2.

The final muted runs used helper SHA-256 prefix `5752c559be92266e`. See `mountRock01/` (Turtle Rock paired AC, CRC `a2d6db05`) and `mountTemple01/` (TempleMap BD, CRC `c6c8bb1a`). Both installed the surrounds at frame 8. In each, all 16 worker groups matched a pad and a socket. The largest worker-group offset was 0.181 units to a pad and 0.180 to a socket, rounded. The largest horizontal renderer-center error against the model projection was 0.0096 units. The tops were at Y 0.462 for HQ and 0.387 for expansion frames. This covers two starting orders in the client. The other ten orders have generated scenery only for this change. Destruction, rebuilding and same-process map changes still need separate checks.

## 4. Original Turtle Rock experiment, 2026-12-13

The [editor plan, section E2](map-editor-plan.txt) records the supplied Turtle Reef image and 17 measured landmarks. Its 240-cell editor overlay and the 448-cell private scene use different scales. The original two-base scenery trial only tested movement and alignment. The following observations apply to the larger island.

For source pixel (u, v) measured from the upper left of the 447 x 447 image, the private layout used `X = (228.5 - u) * 0.4` and `Z = (v - 229.5) * 0.4`. In the preview camera positive X points left and positive Z points down. These signs describe the chosen view. They do not change the cell indexing formula.

| Start | Source pixel | World X, Z | Role in this run | Expansion X, Z |
| --- | --- | --- | --- | --- |
| A, northwest | 153, 64 | 30.2, -66.2 | AI, army 1 | 0.6, -34.2 |
| B, east | 403, 291 | -69.8, 24.6 | Reserve | Inactive |
| C, southeast | 311, 397 | -33.0, 67.0 | Controlled, army 0 | -0.6, 35.8 |
| D, west | 47, 166 | 72.6, -25.4 | Reserve | Inactive |

A half turn pairs A with C and B with D. Retain the measured offsets when comparing against the image. The island uses 20 authored route sketches because colors alone cannot establish traversability. The six unused gold clusters and three beacons have blocked footprints in this experiment. They affect movement and provide no income or neutral-building mechanics. Revisit these footprints before measuring balance.

The private terrain CRC is `1e025971`. A connected-component check after requiring 2.5 world units of terrain clearance placed all four starts and both active expansion centers in one component. All 17 landmark centers were within 5.5 world units of that component. This calculation excludes dynamic units and buildings. Only the C versus A assignment ran in the client.

### Why the minimap icons were outside the island

The first enlarged run replaced the cell data, world extents and minimap artwork. HQ icons still fell outside the minimap. In the successful runs, the scene metadata also received a resized `PathfindTexture` built from the inner cells. The icons then appeared at the correct bases.

| Layer | Stock Test Grid | Private island |
| --- | --- | --- |
| Terrain grid at 0.5 world units per cell | 240 x 240 | 448 x 448 |
| Full world span from the grid | 120 x 120 | 224 x 224 |
| `MapMeta._cellData` with header | 57,616 bytes | 200,720 bytes |
| `MinimapImage` | 1024 x 1024 | 448 x 448, also used for `MinimapBGImage` |
| `PathfindTexture` | 200 x 200 | 408 x 408 |

The private code set `Map._mapWidth` and `_mapDepth` before initialization. It generated a chart in cell order and removed 20 cells from each edge for the inner pathfinding texture. The 20-cell margin came from Test Grid's dimensions. Its meaning on other maps is unknown.

Unity rendered the island as separate 3D meshes over the Test Grid scene. An early overhead shot showed sky past the water mesh, so the water surface was extended beyond the camera view without changing collision. A different failure left the entire scene blue with the interface visible. Returning the orthographic camera to a distance of 400 world units from 165 restored the terrain. Adjusting orthographic size then controlled framing.

The overview used a diagnostic camera with visual fog hidden in an isolated AI match. The movement clip used scripted world destinations. Neither exercise verified normal camera constraints, live fog, minimap click conversion or cursor targeting.

## 5. Four starts and the paired layout, 2026-12-14

This revision replaces the two-start experiment above for editor work. It still uses a private Try Deck helper for game capture. [Build the editor and save a revision](map-editor-preview.txt) to inspect the actual 448 x 448 terrain. The read-only Test Grid guides remain available separately.

**Two choices for each pairing.** The reference layout keeps the measured locations. The paired layout splits the rotation error equally between each pair of cores and each pair of inner expansions. Only the paired layout clears a lane of radius 4.5 world units from B and D to their respective expansions. This opened 320 cells. The rest of the island retains its measured asymmetry. Each version supports AC, CA, BD and DB, with the first letter controlled. The roster determines ownership. The player is always army 0.

| Start | Paired core X, Z | Paired expansion X, Z | Core / expansion yaw change for army 0 |
| --- | --- | --- | --- |
| A | 31.6, -66.6 | 0.6, -35.0 | 90 / 180 degrees |
| B | -71.2, 25.0 | -38.0, -2.4 | -90 / -90 degrees |
| C | -31.6, 66.6 | -0.6, 35.0 | -90 / 0 degrees |
| D | 71.2, -25.0 | 38.0, 2.4 | 90 / 90 degrees |

The second Test Grid army already faces the opposite way. Subtract 180 degrees from the yaw change for its assigned letter. Derive worker poses from the original, absolute positions. Never apply a second rotation to a previously compiled action. The [compiler](../tools/map_turtle.py) verifies the base layout fingerprint, retains all four actions in order and preserves the rest of the protobuf. The eight resulting fingerprints distinguish assignment and terrain even when a project is renamed.

The [terrain generator](../tools/map_turtle_terrain.py) reserves space for all four economies before selecting two. Unused starting areas and unused resource guides remain open. The extra gold piles and their collision were removed. Three beacons still occupy blocked areas. Editor X counts from the right in the island view to match the in-game camera. Serialize the original column index. For the reference overlay, multiply pixel displacement from the measured pivot by 0.8 cells per pixel. Align the centers of pixels and cells, including the half-pixel image boundary.

### What changed the expansion timing

The [native route probe](../tools/verify_turtle_routes.py) runs each trip in a fresh world with seed 162. It builds one ground unit (observed type 75) at frame 140 and moves it at frame 200. The first sample within 1.25 world units counts as arrival. The expansion target is 7.5 units short of the expansion toward home. The opponent target is 11.5 units short of the other HQ. The center targets are (0, -5) and (0, 5). A and B use the northeast pocket as their nearer destination. C and D use the southwest.

| Route | Reference A / C | Paired A / C | Reference B / D | Paired B / D |
| --- | ---: | ---: | ---: | ---: |
| Expansion approach | 60 / 62 | 60 / 60 | 52 / 76 | 58 / 58 |
| Center approach | 126 / 132 | 128 / 128 | 136 / 142 | 140 / 138 |
| Opponent approach | 272 / 270 | 270 / 270 | 278 / 278 | 278 / 278 |
| Near pocket | 190 / 186 | 192 / 184 | 186 / 178 | 186 / 178 |
| Far pocket | 294 / 292 | 294 / 290 | 292 / 302 | 294 / 298 |

Values are frames after the order at 20 Hz, sampled every two frames. Swapping armies reproduced these results by starting letter. A 24-frame difference at B/D fell to 14 after pairing positions alone and to zero after opening the lanes. Equal samples mean agreement to the test's 0.1-second resolution. The largest remaining paired pocket difference was eight frames. A simultaneous two-unit trial produced different crossing times when the units met. Keep that separate from solo comparisons. These results cover one unit type before expanding. They do not establish balance for armies or full matches.

### Fog size and private scene checks

The enlarged map had a vertical fog band across B and D. Scaling the fog object's transform did not move the band. All three parameter objects on the Test Grid fog volume had `RenderSizes = (128, 64, 128)`. The paired preview set X and Z to 232 before map initialization on the active, high and low presets. This keeps the original eight-unit difference between world span and render span. The band disappeared in the ordinary camera view with fog enabled. Only the later wide capture used the separate diagnostic camera and hidden visual fog. Do not infer visibility accuracy at every boundary from this check.

The reference and paired CRCs are `3004bfa4` and `a2d6db05`. Private evidence is under `local/cartography/ingame/`. The `dec14/` directory holds the reference terrain, survey, placement tables and `verified-routes/` reports. `islandBD01` and `islandDB01` show the original band. The four `island*02` folders archive the paired helper (SHA-256 prefix `6512d1c4bf2adae2`), runtime logs and screenshots. See `alignment-34096.json`, `alignment-25788.json`, `alignment-30484.json` and `alignment-22556.json` for BD, DB, CA and AC respectively. The short matches used scripted movement and concession. Human clicks, expanded armies, real victories and restoring stock terrain in the same process still need checks.

## 6. TempleMap, 2026-12-14

The [generator](../tools/map_temple.py) traces the supplied 512 x 512 plan with a four-way stone crossing, five shrines, four inlets and paths around the center. The 21 guides include four starts, twelve gold sites and five buildings. The colored crosses set the cores. Each active player gets one expansion at the next gold site along the perimeter. The four corner sites and the marks beside the cores are guides only. The five shrines have blocked footprints. Keep paths clear around them.

| Start | Source pixel | World X, Z | Expansion pixel | Core and expansion turns from army 0 |
| --- | --- | --- | --- | --- |
| A cyan | 235, 46 | 6.97, -71.23 | 399, 26 | 90°, -90° |
| B purple | 478, 190 | -75.65, -22.27 | 482, 343 | 180°, 0° |
| C red | 294, 470 | -13.09, 72.93 | 133, 489 | -90°, 90° |
| D blue | 35, 337 | 74.97, 27.71 | 32, 178 | 0°, 180° |

Use `X = (255.5 - u) * 0.34` and `Z = (v - 255.5) * 0.34`. An image pixel spans 0.68 cells. The JPEG overlay is optional and verified by size and SHA-256. Every assignment shares one terrain grid. Swapping armies changes the create actions and the project fingerprint. Reserve the expansion's worker sector one clockwise quarter-turn beyond its core's sector. Reusing the core sector blocked workers in the first draft.

### Check world creation separately from connectivity

The initial fine contours passed the worker and connectivity checks but build 37822 failed in `SimCreateWorld`. Reducing the scale from 0.36 to 0.34 kept open ground outside the 20-cell border and still failed. In the smaller layout, sampling two-cell squares failed and three-cell squares succeeded. The exact native constraint is unknown. The final terrain samples the center of each 3 x 3 block with two cells of padding on every side. It preserves the 448 x 448 grid. All 73,089 open cells are connected. Terrain CRC32 is `c6c8bb1a`. Recheck native creation after changing the terrain, even if the editor shows connected bases.

### Native travel and scene checks

The same single-unit method as section 5 tested AC, CA, BD and DB. Each center target stops beside the shrine on its home side. Targets in A, B, C, D order are (0, -8), (-6, 0), (0, 5) and (8, 0). Each row gives elapsed simulation frames from the order to arrival. Swapping slots reproduced every value.

| Start | Expansion | Center | Opposing HQ approach | Northeast | Southwest |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 102 | 116 | 266 | 260 | 354 |
| B | 88 | 138 | 346 | 210 | 398 |
| C | 98 | 128 | 266 | 350 | 286 |
| D | 94 | 152 | 314 | 422 | 182 |

All 40 trips arrived. The B to D approach took 32 frames longer than D to B. This first layout preserves the offset starts. The measurements do not establish competitive balance.

Private evidence under `local/cartography/` includes the combined editor in `temple01/` and the compiled BD edit in `temple-compiled01/`. Under `ingame/temple/`, see `probe01.txt`, `probe02.txt`, `probe-two.txt`, `probe-three.txt`, `probe05.txt` and `routes02/`. The private scenery scripts and terrain inputs stay there. The standalone compiler changes collision only. See section 7 for local Try Deck scenery.

Two muted practice runs used a disposable client, scripted orders and a scripted concession. The AC capture in `ingame/templeAC01/` used helper SHA-256 prefix `ce2082c9ed69c557`. Its foliage stopped short at the north and south edges. Matching the two foliage spacing values fixed those strips for BD in `ingame/templeBD01/` with helper prefix `ecc424eb0645ef82`. See `ingame/alignment-23744.json` and `ingame/alignment-26828.json`. Both checks covered all 96 worker points in 16 groups. Maximum group-center offset from the corresponding platform was 0.181 world units rounded. The wide camera and hidden interface were for capture. Physical controls, same-process stock restoration and normal Try Deck selection remain unverified.

## 7. Retiring the two bundled maps, 2026-12-14

Custom 1v1 uses Platform 17. The server package omits both layout files
and the host ignores any left behind by older installations. Try Deck
starts with Platform 17, Test Grid and Desert. All later playable rows
are local files. The community rating handshake stays at revision 4
independently of local map support.

For a full editor build, pass the same verified private input directory
to `client_patch/build.ps1 -CustomMaps` and to the combined
`tools.build_client_installer --legacy-projects` step. The game helper
keeps only the grid headers, poses, starting actions, worker points and
site models for previously saved files. The selected .bamap provides
the terrain. The helper generates the minimap and scenery from that file.
Earlier JSON projects contain edits relative to the old grids, so the
editor resolves those imports by fingerprint, separately from the blank
starting canvas. Keep the numeric placement IDs 1, 2 and 3 stable.

The earlier pack workflow and test results below document the retired
implementation. Use the build steps above for the current launcher.

### Historical Custom 1v1 network experiment

The Custom Game host can select Platform 17 (default), TempleMap AC or Turtle Rock paired AC. Both sides see the confirmed map. It persists through results and can be changed before the next Start. New lobbies start on Platform 17. Public queues and Try Deck retain their existing maps.

The helper advertises client revision 3 only with both embedded resources. The version-2 community greeting stays compatible with earlier hosts. A map-enabled server appends bytes 0x4d and the map ID to each ordinary or full-loadout lobby snapshot only when everyone has the pack. IDs 0, 1, 2 mean Platform 17, TempleMap and Turtle Rock. An older guest joining the open lobby resets an earlier choice to 0. Command 80 contains the request ID, lobby key, revision and one-byte map ID. Validate the host, open state, revision, roster and ID before publishing. Match creation takes the template from that lobby without changing public templates. The client checks the scene GUID, four starts, terrain CRC32 and exact cell bytes in the received bootstrap. It leaves the server simulation data intact.

### Historical paired map pack build

Use a fresh ignored staging directory. The private render inputs and authoring exports stay outside Git. From the release worktree run the following with absolute paths for the three inputs.

```powershell
python -m tools.prepare_custom_maps --previews $previews --assets $exports --output $pack
./client_patch/build.ps1 -CustomMaps $pack -OutputDirectory $helper
python -m tools.verify_custom_match --unified --rc-open --custom-maps $pack --game $ownedGame --assets $exports --output local/custom-map-proof
```

Use the verified helper in the owned copy for the third command. Pass the same pack directory as --custom-maps to tools.build_windows_packages with the usual release inputs. The combined installer takes both ZIPs as usual. It builds its offline editor from the two approved layout fragments and a blank drawing surface. The editor uses the same fingerprints as the matching full layouts. Save and Open project operate on JSON. Saving does not replace server layouts.

The preview input tree contains temple/terrain.bin and dec14/even.bin. Within temple/AC and dec14/AC2 use revision.pb.gz, tr-pose.bin, tr-chart.bin and mounted-scenery.bin. Pins in the staging tool and build script bind those inputs to the map IDs. The server package contains the authored collision grid and four relocated starts per layout. It reconstructs full GameData from its own imported 1v1 template. Never distribute the private exported templates. The helper carries the terrain, poses, minimap and scenery as two Windows resources. Only scenery vertex coordinates use 1/64 m quantization before delta coding and LZMS compression. Gameplay, markers and minimap stay lossless.

### Rematch behavior and evidence

A successful match result alone misses a scene bug. On the first pair in local/cartography/nettest02 both matches completed, but the second load bypassed Map.Init. Build 37822 kept the Test Grid scene alive for the next layout. Restore the original markers, visible renderers, metadata, fog sizes and dimensions at teardown. Destroy the generated objects, textures, meshes and materials. Reapply the layout if the same scene is still loaded, then verify worker surrounds once it becomes active.

In local/cartography/nettest06 and nettest07 the helper from netbuild07 ran two muted native clients on one PC with a private TLS server. Both retained the lobby and connection across TempleMap (c6c8bb1a), Continue, Turtle Rock (a2d6db05) and Continue. Both clients reported scene setup for each layout. The second run used RC-open admission. The hidden first run produced black captures, so use the second run's rendered checks. Its host and guest PIDs were 33832 and 26816. See ingame/game/investigation/runtime/custom-map-*.png under local/cartography. The scripted pointer test exercises the TMP raycaster and option toggles. The matches end by scripted concession. This covers neither manual play over a WAN nor arbitrary editor project loading.

### Local terrain workflow in the 0.5.1 map pack

The combined editor keeps the original 448 by 448 layout IDs and fingerprints. Version 1 JSON stored movement only. Version 2 stores a material ID in each row run and adds `brushOrder` for the next stroke. IDs 0 through 10 mean Water, Trees, Walls, Shrine, Path, Paving, Grass, Dunes, Rocks, Blocked and Open. The last two represent older movement-only cells. IDs 4, 5, 6, 7 and 10 are walkable. See `tools/map_project.py` for the shared table and validator. Changing symmetry never rewrites previous strokes. If an orbit can no longer be represented by one index, save individual cells with order 1 and retain the brush setting. Compilation of JSON still uses the original, full-resolution project cells.

**Save for Try Deck** writes a separate local file. For unchanged starts the exact 200,714 bytes are ASCII `BAMAP001`, one start-layout byte (1 TempleMap, 2 paired Turtle Rock, 3 blank with TempleMap starts), one brush order byte (1, 2 or 4) and 200,704 row-major terrain bytes in game orientation. The editor can reopen this raster without losing detail. To play it, the client derives movement in 3 by 3 blocks sampled at coordinates 21, 24, ... 426 on both axes. The 20-cell outer guard stays closed. The editor's Movement view uses this same projection. The guard and sampling avoid the fine-contour failure described in section 6 on the layouts tested. The 12,000-edge limit bounds fragmented experiments, and is a local policy. The native engine's actual limit is unknown.

The client checks Documents / Battle Aces / Maps on entering Edit Deck and about every 1.5 seconds while the list is closed. It considers up to 32 recent .bamap files with recognized lengths and pages local entries three at a time. Reparse points, invalid material IDs and unsupported headers are skipped. The reader checks every base and worker point for walkability and connectivity. The standard four sites have 96 worker points. It cannot prove unit clearance, AI behavior or playability for every sketch.

Try Deck first verifies the shipped mode 4 Test Grid actions. The build extracts the four replacement actions and required tile indices from each pinned .layout. For the original format those internal resources supply all starts. Files with placements select a bounded set of sites and quarter turns from the same trusted models. The client clones the stock map, derives the CRC, minimap, mask and simplified terrain meshes, then mounts the practice scene for that match ID. Release restores the previous markers, metadata, fog bounds and hidden meshes. Network bootstraps retain the original server checks. A local file can never add a lobby choice.

**Private evidence** lives in local/cartography/ingame. The muted try01 selected TempleMap and then Test Grid but timed out during the stock match because the test quit gate expected only one match. The two-match probe in try02 finished both Turtle Rock and Test Grid, returned to the menu twice and exited normally. The editor-created blank-grid test in try03 used CRC 91075053. Its reused profile already had a quit trace. After the menu return a normal window close ended that test. The new private profile in try04 ran Painted Ridge (CRC 28e83443), released its scene and completed the stock Test Grid match before quitting. The checks used the native dropdown via scripted pointer events, the local AI and scripted concession. They did not test physical mouse targeting or competitive balance.

Browser checks in local/cartography/ux-browser.cjs exercised the terrain buttons, shapes, picker, mixed rotations, undo, redo, original comparison, route failures, and JSON and .bamap reopening. The standalone page in ux-full01 switched all 17 layouts between Movement and Terrain. The version 2 paired obstacle demo in ux-gridcheck01 reproduced the original 978fe411db213c71b690c2cc89d23b99ddb8f7bf1c53934f89ca794761b6e7c8 revision. The first six-sided tree cones in try05 showed only part of each crown from above. Reversing the ring order in practice_scenery.hpp fixed the missing faces in try06. See custom-map-23632-play-1.png in that run for the same saved trees and dunes beside the starting base.

### Tracing new maps and painting TempleMap scenery in 0.5.1

The desktop New map action starts a blank practice layout with two opposing
spawns and one expansion per player. It uses a centered playable rectangle
inside the same 448-square game grid. Side lengths 192 through 408 in steps
of six keep both edges on the 3-cell block boundary. This changes the area
available to ground units. Camera bounds and the game minimap stay full size.
Quarter-turn strokes require a square. Undo and Copy half include the
inactive material as well as the visible one.

Editor JSON v4 stores the blank fingerprint, playable width and height, brush
order, name, sites and two base64 material rasters in game order. Each raster
is 448 × 448 bytes. Inside the rectangle, grid has uniform movement per 3 × 3
block and reserve holds the opposite movement class for each cell. The closed
margin uses water with grass in reserve. The brush paints the selected
material directly. Movement comes from that material. The editor retains
reserve for compatibility with earlier v4 projects. The optional local
reference is a WebP data URL with a maximum
side of 1536 pixels, with alpha, stretch and visible controls. There is no
source path. The desktop JSON limit remains 2 MiB. Only the active material
raster and placement records go into BAMAP002. The desktop editor reads v4.
The standalone Python compiler handles only v1 and v2.

IDs 11–22 are Temple, Palms, Jungle, Pillars, Ruins, Flagstone, Reef, Basalt,
Crystals, Ferns, Coral and Moss. Only 16 and 20 are open. IDs 0–10 retain their
old meanings. Clients predating these new IDs will skip a map containing them.
The game builds scenery from material IDs in practice_scenery.hpp. It samples
3 × 3 centers for details and groups connected shrine, temple and pillar centers
into monuments. Each monument anchors to the painted sample nearest its
centroid, with spacing checks. Tall palms avoid worker groups. The offline
palette illustrates these materials. Bundled scenery remains authored separately.

### Moving worker groups and copying a half in 0.5.1

The launcher editor writes JSON version 3 when positions change. This adds `sites` to version 2. Each record is `[owner, turn, column, row]`. Earlier projects open with the original sites. The standalone Python terrain compiler still accepts versions 1 and 2 only. Use the launcher editor for placement projects and playable copies.

The playable variant changes the magic to `BAMAP002`. After the same layout, symmetry and raster bytes, append one byte for the site count (4 through 10) and six bytes per site. Owner and clockwise quarter turns are unsigned bytes. Column and row are unsigned 16-bit little-endian integers. The first two sites are player 0 and 1 cores. The next two are their first expansions. The rest are expansions ordered per owner, with a four-expansion maximum per side. Neither the editor nor the client accepts raw worker offsets or extra action data from a map.

- Positions use game grid coordinates 20 through 427. Convert each to world units with `(coordinate - 223.5) / 2`. The screen column is `447 - column`. The pair (0, 0) keeps the template position at full precision. The pair (1, 1) negates the opposing template's exact position. A half turn exchanges these sentinels. It maps ordinary coordinates to (447 - column, 447 - row).
- Both templates have opposing worker offsets, so copying the half exchanges armies and keeps the relative turn. One clockwise step maps (dx, dz) to (dz, -dx). Dragging moves the entire group. Per group there are 32 core workers or 16 expansion workers. The minimum separation between different groups is 16 world units for two centers, 9 for a center and a worker and 4 for two workers. These are placement guardrails. They do not guarantee clearance for all unit types.
- Mirror bases uses the saved brush symmetry. Orders 2 and 4 both pair the two players by a half turn. Core and first expansion pairs have fixed slots. Extra expansions pair by existing opposite coordinates first, then by expansion order. Capture the partner at drag start to prevent swaps as fields cross. Each move, turn or addition updates both sides in one undo entry. Turning an existing pair keeps its centers. A missing partner is created on an edit. Selection never writes a position.
- Copy half rotates terrain using the reversed storage index, leaving the locked outer cells untouched. Including sites requires exactly one spawn and one to four expansions on the retained side. Preview and cancel leave the project untouched. Applying records one undo entry. The terrain brush symmetry setting remains independent.
- The build derives all position, rotation and setup models from the pinned layout actions. In Try Deck the helper builds local create actions and positions the matching scene markers before Map.Init. Extra markers are copies for the same army with distinct expansion orders. The worker border and ore checks count the resulting sites. Local forest cells use a grass ground surface, a separate canopy color on the minimap and blocked ground movement.

### Hover image and placement checks

The active HUD has a separate RawImage named MapImageHoverState under MinimapRenderer. On a local TempleMap run its texture still read rgameplane_minimap after the ordinary minimap had changed. Bind the active map chart to this image once the HUD is available. Restore its previous texture before destroying the scene's generated textures. Do not change cursor projection based on this stale image.

Private evidence in `local/cartography/ingame` includes try10 (two rotated starts plus four expansions), try11 (original hover texture), try12 (current hover texture on a legacy map) and try13 (editor-generated paired layout with two cores and eight expansions). The last run reached frame 1,200 with ten verified markers, an active hover image using the current chart and scene cleanup. These tests exercised Try Deck. They did not verify purchasing every expansion or pointer targeting on every screen size.

## 8. Reproduce and extend the evidence

From the repository root, run the synthetic map tests with no game assets.

```powershell
python -m unittest tests.test_map_template tests.test_map_project tests.test_map_symmetry tests.test_map_editor tests.test_map_pathing tests.test_map_turtle tests.test_map_temple tests.test_map_borders
```

With private build-matched exports, inspect the inventory first. The second command also needs the supported Windows simulation library, descriptors, unit catalog and Test Grid export. Use a fresh output directory for each run.

```powershell
python -m tools.map_editor --assets local/exports
python -m tools.verify_map_pathing --assets local/exports --output local/path01
```

The commands cover the reader and headless simulation. The private Unity capture used a separate test helper. Keep exports, imagery, binaries, raw logs and captures outside Git. Evidence paths below are relative to the original worktree and will be absent from a fresh checkout.

| Evidence under `local/cartography/` | What it answers |
| --- | --- |
| `verification02/verification.json` | Native stock, edited and repeated movement samples |
| `ingame/tr-layout.py`, `tr-layout.json` and `tr-audit.json` | Reference registration, chosen routes, active starts and clearance |
| `ingame/tr-scenery.py` and `ingame/TURTLE-ROCK-PREVIEW.txt` | Mesh construction and private reproduction notes |
| `ingame/turtle01/` and `ingame/turtle03/` | Original icon overflow and the closer camera that clipped the terrain |
| `ingame/turtle04/` and `ingame/turtle05/` | Muted movie and still runs, each with its own helper source and native log |
| `ingame/tr-padcheck.py`, `ingame/alignment-4012.json` and `ingame/alignment-27316.json` | Worker positions compared with rendered centers |

Both final runs used the same terrain CRC, reached Results after scripted concession and exited normally. The helper SHA-256 prefixes were `8202e68cd521bf24` for the movie and `579e6cd7dfaebe79` for the stills. These were single-match diagnostics based on commit `1c75a78`. No custom map was packaged.

**For each new map experiment**, update the relevant section here with the build, scene, template fingerprint or terrain CRC, change, control, measurement and remaining uncertainty. Keep the failure and the successful comparison together. Distinguish grid calculations, native simulation results, scripted Unity runs and physical input. Record the private evidence path while the experiment is still available. Track the next work in the [delivery plan](REMAINING_DELIVERY_PLAN.txt).
