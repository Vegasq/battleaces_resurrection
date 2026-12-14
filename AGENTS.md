# Battle Aces project instructions

## Original game UI

Reuse the original Battle Aces UI and interaction flow by default. This includes
screens, controls, icons, localized messages, disabled and locked states,
notifications, loading transitions and cancellation. Check the shipped views
and bindings before implementing UI. Use the existing presentation even when
the underlying match or data is local. Only substitute custom UI when Nick
explicitly requests it. Verify affected states in the running game.

## Start here

- Read `DEV.txt` first for Nick's latest answers and pending requests.
- Use `docs/REMAINING_DELIVERY_PLAN.txt` as the single current work queue.
- Use `docs/RELEASE_ACCEPTANCE.txt` for release gates, `docs/STATUS.txt` for
  the latest evidence summary, and `docs/INDEX.txt` to find topic references.
- Historical instructions/checkpoints through168 are preserved verbatim in
  `docs/history/2026-10-24/AGENTS.txt`. Consult the relevant focused record
  before changing native code or interpreting an old result. Historical
  next-step/pending labels do not override current answers or the current plan.

## Requests and answers with Nick

- Use repository-root `DEV.txt` for EVERY request needing Nick's action,
  information, testing, or decision. Read its answers and referenced public
  reports before continuing, waiting, or repeating a request.
- Write the request and matching answer fields there first, with a stable ID,
  status, concise steps, exact paths and required result. Prepare and verify
  actionable artifacts first. Chat may notify Nick and link the file.
- Preserve his wording and concurrent edits; reread before writing. Empty
  fields and elapsed time are not results. Do not duplicate pending requests.
- `DEV.txt` and its full prior snapshots are private, ignored, and excluded
  from Git/packages. Archive superseded instructions with their results.
- N1/startup and N3/console shutdown were already accepted. On2026-10-24 Nick
  closed N2/LAN, N5/download-install, N9/desktop pipe and N10/desktop recovery.
  Do not repeat these requests. N7 retains unreported portraits/host/save
  details; no repeat install merely to fill a field. N4/N6 are historical.
- N8/Tutorial2 is deferred. Nick's launches are visible; automated launches
  are background checks. Do not repeat visibility troubleshooting.

## Current source and artifacts

- Published557 is the clean paired engineering prerelease:version0.3.0-rc1.7,
  recipe47/176guards,source36fef3b. Exact downloads,hashes and scoped checks
  are in `docs/coherent-candidate557.txt`. Published174 remains the prior
  recipe23/128guards pair;preserve166/manual130,accepted startup71,earlier
  evidence and installed user copies. `RUNTIME_VALIDATED` remains false;
  D5 and final release acceptance stay OPEN.
- Crash169 handoff defect is FIXED:closed temporary/no-replacement rename,
  exact Win32 open error logging,and prompt owner refusal detection. Clean02
  passes the original native exception exit without instrumentation or force
  (7.901s,job1/0/0). Prior clean01 remains failed before trigger. Details:
  `docs/native-crash-handoff169.txt`.170 closes clean/instrumented DbgHelp
  reconciliation,scoped crash file/network capture and original normal-Quit
  saved-mode restoration. See `docs/native-crash-qualification170.txt`.
  Full P7/D5 stays open.171 disables original Korean login/compliance per Nick;
  community/LAN remains.172 qualifies startup/survey applicability and owned
  startup lifetime;see docs/browser-activation172.txt.173 settles named report
  resumption applicability for fresh patched launches;report-resume173.txt.
  Requested paired installers/GitHub prerelease174 published and hash-verified.
  Recipe39 added a public advertising-request pre-queue cut at441;its private
  pair/menu audit pass. Recipe40 cuts AdsIdHandler static allocation at461;
  private owned menu/Quit and source-bound connected match/Continue/Quit pass
  at461/462;463's pre-resume connected callback trace is quiet at its selected
  entries.465 qualifies public1/2/5 and Custom match/rematch compatibility.
  Recipe41 adds a CacheManager.RemoveExpiredPayloads entry guard at476;
  owned installed/loaded-entry/menu Quit pass at that scoped path;477 passes
  a source-bound private connected pair. Recipe42 adds an SDK cache directory
  reader cut at478,with reversible probe and source review PASS.479/480
  owned installed helper and private connected pair pass;real SDK queue/wire
  remain open. Recipe43 cuts the direct cached JSON file reader at481;
  owned installed and private connected pair pass at483/484. The
  separate c307c0 producer remains open. Next:P9
  upstream c307c0/computed consumers and broader P1-P8 privacy
  attribution per current roadmap. Recipe38 owned menu audit passes at351;
  recipe38 private connected pair passes at352. 353 additionally passes current
  recipe38 ordinary fresh/existing menu idle
  and owned window-close shutdown without forced cleanup;P1 privacy attribution
  and in-game Quit remain open. 354 source review binds a separate periodic
  update registration to already-guarded Main.Start entries;P9 producer stays
  open. 357 repairs a stale SDK fixture recognition hash and passes current
  recipe38 genuine Client/error/isolated-cache/natural Quit;helper357 is now in
  the owned game. 358 rebuilds/runs a source-bound private pair with that
  helper;352 remains historical. 359 adds a current running fault/recovery
  with a prelaunch-through-exit SDK-root change watch and positive control;
  full P6/privacy remains open. 360/364 classify current packaged Python socket/
  process routes;363 passes current public5/public2 private-pair compatibility.
  365 proves an inert prelaunch observer gate;366 applies it to both owned native
  clients before main-thread resume with positive selected network hooks.
  367/368 validate a self-termination-entry sensor and cover the selected
  native API heartbeat-to-entry gap in the current pair. The200ms diagnostic
  hold/actual death,relative file roots,descendants/wire and full D5 remain open.
  370 binds selected pre-resume-to-self-exit native send/recv entries to both
  inherited private bridge sockets;other routes,queue/wire and full D5 stay open.
  371 resolves both clients' previously unknown relative file roots with an
  owned positive control. Its preexisting read-handle gap was then narrowed
  by372/373;other APIs/aliases,queue/wire and full D5 remain open.
  372/373 qualify pre-attach file-handle reads and classify the nine formerly
  unresolved file calls per client as failed invalid-handle writes. Other
  APIs/aliases/processes,queue/wire and full D5 remain open.
  374 binds current private public1/2/5 client Job totals to only driver+game
  under the unchanged no-breakaway policy;external brokers/other modes and
  full P8/D5 remain open.
  375 qualifies current private Custom rematch selected native file/socket
  routes from suspended prelaunch to self-termination entry;full D5 remains open.
  376 closes the external verifier's initial driver-to-Job assignment gap in
  one current private public1 run;external brokers and full P8/D5 remain open.
  377 observes endpoint-only CPython socket events in current private public1
  packaged host/client drivers;native/worker/wire and full D5 remain open.
  378 extends that bounded Python endpoint audit to current private public2,
  public5 and Custom;other paths and full D5 remain open.
  380 qualifies both current private public1 packaged simulation worker
  CPython socket journals after retained failed one-worker attempt379;
  native/OS/wire and full D5 remain open.
  Do not repeat qualified native/package subcases without a changed path or concern.
  Use the source-owned verifier/gate;historical private scripts remain evidence.
- N9's desktop pipe result passes; retained automation result is DENIED.
  This supports a context difference, not complete browser qualification.
- N10's protected backup/restore and40-frame restored native host check passes
  at151 scope. It does not close SCM, clean-host or completed-game gates.

## Evidence and implementation rules

- Start with one missing claim, one bounded check and a defined outcome.
  Reuse applicable prior evidence; do not repeat quiet AI, scans, constructors,
  package builds or soaks without a change or concrete unresolved concern.
- Preserve failed reports and original captures. Bind claims to the actual
  source/helper/recipe/runtime/installed files. Source, authored controls,
  instrumented runs, ordinary launches and physical input have distinct scopes.
- Keep normal launchers free of diagnostic automation. Forced cleanup is not
  natural Quit; missing counters/black screenshots/skips are not acceptance.
- Preserve native owner/thread/ABI/unwind/cleanup contracts. Use owned copies,
  profiles and retained process/job handles for diagnostics. Never modify or
  terminate user-owned gameplay or run unattended tests in reserved manual games.
- Never read, seed or clear real shared report queues to manufacture evidence.
  Do not weaken ACLs/tokens, restore reporting, change global WER policy or
  suppress useful local diagnostics to make a test pass. Never retry protected
  writes under a restricted token; use recorded desktop results as applicable.
- Keep original game files, assets, raw captures, credentials, private state,
  binaries and generated output out of Git. Use ignored local/build/dist paths.
- Do not replace or stop Nick's HTTP server or real host as part of housekeeping.

## Documentation maintenance

- Keep the current plan concise; add detailed results to focused evidence
  records. Update current status/acceptance when a result changes a gate.
- Preserve existing evidence paths and exact old bytes when reorganizing.
  `docs/history/2026-10-24/manifest.json` binds the pre-cleanup public snapshots.
- Do not append checkpoint history to this instruction file. The index and
  dated archive provide navigation without making every session reread it.
