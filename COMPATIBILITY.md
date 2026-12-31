# Live compatibility — Rivals of Aether II

Windows x64 Steam app 2217000, build 27514424, game 1.8.2 (12-18-2026),
UE 5.8, UE4SS 4.0.0 `30afe5ff`. Tested 2026-12-29 with ReplayAutoPlay
also enabled. Repeat these checks after a game or loader update.

## What the probe established

`LoopInGameThreadAfterFrames(1, ...)` actually runs throughout local versus.
`HookEngineTick` and `HookUObjectProcessEvent` were enabled. No change to
the loader settings, no dependency on BeginPlay, EndPlay, LoadMap, actor tick,
InitGameState, or any specific `RegisterHook` event. The loader's warnings for
disabled hooks do not demonstrate an incompatibility. Nothing here certifies
those unused hooks.

- `RivalsUIManagerSubsystem:GetCurrentMenuState()` showed 1 main menu,
  2 character select, 3 stage select, 4 versus/loading, 5 HUD. Game instance
  `IsLocalSession()` was true and `IsOnlineSession()` false during local
  versus. `IsSinglesSession()` returned **false** even with two CPU players;
  do not use it to detect a 1v1. Check the active slots instead.
- `RivalsGameInstance.CurrentStageSkinName` was `CSS Training Room` during
  selection and `Wall Run` on the versus screen and in battle. Read it only
  for the current match. Replays also use HUD state 5; check `IsReplayMode()`.
- `CurrentScreen.WBP_PlayerSlot_1` through `_4` were inactive placeholders
  with index -1. Use children of `HorizontalBox_ActivePlayerSlots` instead.
  Their `PlayerIndex` is zero-based. The HUD showed Fleet 42% and Forsburn
  41%, three stocks each, matching `CharacterName`, `Damage`, `StockCount`.
- `RivalsGameBlueprintFunctionLibrary:GetPlayerEntityForSlot(screen, PlayerIndex + 1)`
  returned the matching `RivalsPlayerEntity` (slot 0 returned null). Tags from
  `PlayerTagName.Value` were `Player1`, `Player2`, both `bIsCpu.Value` true.
  `SkinDefinition` matched `GetSkin()` (`Default__Skin_Fle_Default_C`,
  `Default__Skin_For_Default_C`); `SelectedPalette.Value` distinguished
  the color variants. Do not join by character, skin, name or array order.
- `WBP_HUD_MatchTimer.BP_MinutesText`, `BP_SecondsText` and `BP_FramesText`
  read 7, 34, 24 on the paused screen, unchanged across samples with
  `IsPaused()` true. That's 27,264 frames at 60 Hz, not centiseconds.
  At gameplay frames 851 and 973 the HUD changed from 7:47.49 to 7:45.47,
  exactly 122 frames. Gameplay frame zero is not the start of the clock.
- First KO: P2 went from 3 to 2 stocks at 6:31.48. Next KO: P1 went from
  3 to 2 at 6:23.28. `StocksRemaining.Value` agreed with both HUD updates.
  Damage reset after the stock transition, not necessarily on that frame.
- Final KO: `GameplaySession.MatchEndFrame.Value` changed from -1 to 19586.
  Fleet had one stock at 57%, Forsburn zero at 127%. Menu 6 appeared
  before session state 5, where the gameplay clock was already reset.
  `GetActivePlayerSlots()` returned 0 and 1. `GetPlayerRank` returned 0
  and 1 respectively; `GetMvpPlayerSlot()` was 0 and the screen said
  **FLEET WINS**. Use only the returned slot indices. The previous winner
  index was already zero at the start of the game, so it isn't evidence.
- Next round: 6 → 2 → 3 → 4 → 5. The VS screen on Aetherian Forest
  retained 1–0 stocks from Wall Run. The HUD reset to 3–3, 0% each, 8:00.00.
  Pause → Quit at 7:52.52 went straight from 5 to 2, not through results.

## Integrated stream and performance

- Native lifecycle smoke test: UE4SS loaded the C++ mod before Lua, the
  `R2Publish` handshake succeeded, and the game closed normally. ReplayAutoPlay
  still loaded alongside the exporter.
- Same-PC test over the Ethernet adapter, not loopback: the receiver
  discovered the UDP 6500 beacon, connected on TCP 4343, and measured
  20.06, 20.00, 20.06 and 20.12 Hz over 100 intervals in four windows.
  A second client was deliberately not reading. The separate loopback
  stress test delivered 400 complete ~15 KB frames to a reader while
  another was blocked, then verified stale disconnect and reconnect.
  No second physical PC was used; remote Windows Firewall behavior is unverified.
- Real Ranno mirror match on Wall Run, same skin and palette. Paused HUD
  at 6:19.21 matched the stream: 22,761 frames, P1 27% / two stocks,
  P2 93% / three stocks. A transient 0–0 stock initialization frame led
  to the `loading` guard. The stream went `game_end` → `results` with no
  winner yet → `results` with `winner_slot: 2`. The victory cards confirmed
  P2 in first place. A new subscriber still received the same 0–2 stocks,
  151% / 152% damage and 10,904 remaining frames. The final loading guard
  and empty-clock fix were validated offline after this run.
  The offline suite covers initialization and an empty timer
  component, mirror matches, swapped slots, a simulated timeout, missing
  and tied results, stale resets and mode filters.
- Four alternating 10-second windows each in the same CPU match, counting
  game-thread intervals over 12.5 ms: **91/4694 off (1.94%)** and
  **128/4659 on (2.75%)**, maxima 21 and 26 ms. Off bypassed the collector,
  not the entire loader. Individual windows varied from 0 to 79 late frames.
  A 60-second follow-up found 78/1200 late on publishing frames, 62/1201
  immediately after, 100/4492 otherwise. Long frames themselves make a
  time-based sampler more likely to fire. This is not a causal test.
- Timing 300 reads against a paused HUD with a no-op network sink yielded
  ~0.31 ms mean and 2 ms maximum (coarse `os.clock`). Caching tag/skin
  strings measured ~0.34 ms in a repeat, so that change was discarded.
  No global object searches in the steady-state match path. **Zero frame
  impact is not established.** Recheck on the intended tournament machine.

## Replays

Same game and loader build, tested 2026-12-31 with ReplayAutoPlay enabled.

- Replays fill the normal HUD (menu state 5, session state 4), and
  `IsLocalSession()` is true, so the live reader works unchanged. There is
  no menu state 6. `MatchEndFrame` is set at the KO, as in a live match.
- **`IsReplayMode()` is not reliable.** When a replay whose match was quit
  ends and the next one starts, it stays false for that whole replay. This
  happened both times it was tried. The previous collector exported it as a
  live match. `bLocalSessionStartedFromMainMenu` was false there and true in
  local versus.
- `GetReplayFilename()` alone proves nothing. It keeps the last replay's name
  after leaving it, is empty when a live match starts, and later holds the
  full path of the match being recorded. The path is never exported.
- When one replay starts from inside another, the filename changes first and
  the HUD keeps the previous match for a moment (once, for the whole replay).
  Data waits until stocks and skins agree with the new player entities.
- Putting the HUD back on screen mid-replay briefly reads 0-0 stocks. The
  collector repeats the previous sample instead.
- Checked over TCP: eight different replays, with tags, characters, stage,
  clock and stocks, seven KO winners, pausing, seeking both ways, and hops
  between replays on the same and on different stages. A CPU match exported
  live and then from its own replay ended identically (clock 11341, 1 stock
  at 99%, 0 at 120%, winner slot 1). `SeekReplay` takes whole milliseconds.
  Calling it from a script after the KO made the game leave the replay.
  Not tested:
  the on-screen timeline controls, timeouts, teams and replays with more
  than two players.
- Live CPU match, seven 4-second windows each, alternating: on 3020 frames,
  mean 8.333 ms, max 10 ms, 0 over 12.5 ms; off 3017 frames, mean 8.337 ms,
  max 16 ms, 1 over 12.5 ms. Off bypassed the collector, not the loader.
  The replay check itself takes about 0.004 ms per sample.

## Recheck procedure

With the game closed, run `python tools/deploy.py probe` from this checkout.
This replaces only this mod's Lua entry point with a developer probe. It runs
the trusted local `tools/sample.lua` on the game thread and logs `[Probe]`
lines to UE4SS.log. **Never distribute the probe.** Use Local → Versus,
add two CPUs, start and select a stage, pause/resume and play to results.
Check a rematch and a quit. Save the log before restarting the game; the
loader replaces it. Restore the release with `python tools/deploy.py install`.

For the integrated test, first build the DLL, then use
`python tools/deploy.py test --versus`. This development mode opens Local
Versus from the main menu, adds two CPUs and selects a stage after you press
Start. Run `python tests/live.py` once the server starts. The test deliberately
interrupts the feed for alternating 10-second profiling intervals and saves
an example to `example.json`. Use only with a CPU match. Close the game and
restore the release after testing.
