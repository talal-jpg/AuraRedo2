# Beam splash: build, assets and PIE results (2026-11-29)

Branch `claude/project-thread-3mmyku` at 8ed9ef3 (C++ unchanged by this test), work clone
`/mnt/new_partition/UnrealProjects/_BeamSplashWork`, UE 5.8. Map `/Game/MechSentinel/Demo/L_MechSentinelDemo`
(BP_MechSentinelDemoGameMode, one sentinel wave spawner, 8 sentinels at the start). Game time fixed at 30 fps during PIE,
so every time below is game time in 1/30 s steps.

**Result: every check passed. No C++ change was needed.** One fix went into the asset script (section 2).

## 1. Build

| What | Result |
|---|---|
| AuraEditor Linux Development, full build (`-MaxParallelActions=4 -NoHotReload -WaitMutex`) | Succeeded, 107 s |
| The 5 changed .cpp files outside unity (adaptive build: GA_Beam, MyGameplayTags, GCN_BeamSplash, MyBeamSplashSphere, MyBeamSplashCueRelay) | Succeeded, 31 s |
| Warnings or errors in the changed files | none |

The only warnings were ones that were already there: `MainMenu.cpp:24` and `MainMenu2.cpp:38` (`bIsFocusable` deprecated),
plus the DarkerNodes and ElectronicNodes plugins (`OnPostEngineInit`, `SetMousePosition`, `LocalMousePosition`).

## 2. Assets (`scripts/bs_01_assets.py`, headless `UnrealEditor-Cmd -run=pythonscript`)

First run, from scratch:

```
[BS01] copied /Game/Assets/Effects/Shock/NS_ElectricBeam -> /Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/NS_BeamSplashArc
[BS01] user parameters in the copy: ['Beam End', 'Beam Start']; emitters in local space: {'BlueElectricBeam': False, 'BlackElectricBeam': False, 'Sparks': False, 'WhiteElectricBeam': False, 'Sparks001': False}
[BS01] created /Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/M_BeamSplashZone
[BS01] material saved, 8 expressions
[BS01] created /Game/Level/GAS/GameplayCues/GC_BeamSplash
[BS01] cue tag (TagName="GameplayCue.BeamSplash"), registry GameplayCueName GameplayCue.BeamSplash, arc .../SplashBeam/NS_BeamSplashArc.NS_BeamSplashArc, zone material .../SplashBeam/M_BeamSplashZone.M_BeamSplashZone, parameters Beam Start / Beam End
[BS01] done
```

As expected, the run logged `CDO Constructor (MyBeamSplashSphere): Failed to find .../M_BeamSplashZone` before the
material existed. A second run keeps both assets and only re-applies the cue's settings. The output assets are
byte-identical.

**Script fix.** The script as given crashed the editor on its second run:
`Assertion failed: !IsRooted()` in `UMaterialEditingLibrary::DeleteAllMaterialExpressions`. The cause is that
`AMyBeamSplashSphere` hard-loads M_BeamSplashZone through ConstructorHelpers at startup, so that loaded material's
expressions cannot be deleted. The script now builds the material only when it is missing. To rebuild it, close the
editors and delete the .uasset file first. Two other fixes:
- The old printout guessed "an emitter in local space: True" from the package's name table, which was wrong. It now
  reads the user parameters and each emitter's space through the Niagara toolset.
- It prints the cue tag and the cue's asset-registry `GameplayCueName`.

## 3. Niagara: NS_ElectricBeam, copied as NS_BeamSplashArc (`scripts/bs_00_probe_ns.py`)

- **User parameters.** The system has `User.Beam Start` (Vector3f, default 0,0,0) and `User.Beam End` (Vector3f,
  default 200,0,0). These match GC_BeamSplash's `Beam Start` / `Beam End` and `SetVariableVec3`.
- **Emitters.** There are 5: BlueElectricBeam (ribbon + light), BlackElectricBeam (ribbon), WhiteElectricBeam
  (ribbon + light), Sparks and Sparks001 (sprite + light). All are CPU and all are in **world space**
  (`bLocalSpace` false), so the world-space arc ends are right.
- **Looping.** The system does not end by itself. System State has Loop Behavior Infinite (5 s loop) and Inactive
  Response Complete. Every emitter also loops forever (loop durations 0.01, 0.1, 0.1, 2 and 2 s). The beam emitters
  burst 60, 60 or 120 particles, which live 0.1 to 0.35 s.
- **How an arc ends.** GC_BeamSplash's `ArcLifetime` (0.5 s) calls Deactivate. The particles then finish and the
  auto-destroy component is gone 0.83 to 0.90 s after it spawned (measured below).

## 4. PIE

Harness: `scripts/pie/bs_pie.py`, run through the editor inbox (`scripts/harness/`). Each shot:
1. Aims the shooter's crosshair with a camera feedback loop on the control rotation.
2. Holds `IA_RMB`, the beam's input (GA_BeamBP `InputTag` is `Input.RMB`), using Enhanced Input injection on the
   shooter's own local player, for the planned game time.
3. Watches every PIE world for 3 s: AMyBeamSplashSphere (preview or zone), AMyBeamSplashCueRelay and
   NS_BeamSplashArc components.

`log LogBeam Verbose` was on throughout. Players' health was refilled each second (sentinels shoot them).
`scripts/pie/bs_report.py` makes the checks below from `Saved/BeamSplash/pie/<run>/result.json` and the editor log.

Expected radius = 600 × (0.1 + 0.9 × min(t / 2.5, 1)), where t is the server's charge time
(`UGA_Beam::GetChargeTime` after the release).

### 4.1 Standalone, 1 player (runs `standalone4` and `preview1`)

| Shot | Aim | Hold / server charge | Expected | Relay radius | LogBeam | ArcTargets | Zone | Arcs |
|---|---|---|---|---|---|---|---|---|
| 0 | sentinel | 0.033 s (1 frame) / 0.033 s | 67.2 | **67.2** | `splash of 67 cm: 0 character(s) and 0 sentinel(s)` | 0 | max 67.2, destroyed +0.87 s | none |
| 1 | sentinel | 1.267 s / 1.267 s | 333.6 | **333.6** | `splash of 334 cm: 0 character(s) and 2 sentinel(s)` | 2 | max 333.6, destroyed +0.87 s | 2, at +0.000 and +0.133 s (ArcSpreadTime), gone after 0.83 and 0.90 s |
| 2 | sentinel | 3.000 s / 3.000 s | 600.0 | **600.0** | `splash of 600 cm: 0 character(s) and 1 sentinel(s)` | 1 | max 600.0, destroyed +0.87 s | 1, gone after 0.87 s |
| 3 | open ground | 3.000 s / 3.000 s | (no enemy, no splash) | none | none | – | – | – |
| preview1 | open ground | 3.000 s | (no splash) | none | none | – | – | – |

- **While holding.** The following sphere (`IsFollowing` true) sat exactly at the crosshair hit, 0.00 cm from the
  controller's `TargetLocation` (the crosshair trace's ImpactPoint) on every frame it showed (89 frames in shots 3
  and preview1). `GetRadius()` was 60.0 cm at charge 0 and 600.0 cm at charge 2.5 s. It followed the formula within
  0.07 cm on every frame and stayed at 600 afterwards.
- **Aimed straight at a sentinel**, the crosshair trace sees sky behind it (sentinels hover 4 to 6 m up), so the
  preview stays hidden (radius 0, the `Hide` case). See note 2.
- **On release** the preview was gone one frame after the release frame in every shot.
- **Relay.** Its radius matched the formula exactly (difference 0.00) and it lived 2.00 s. Its ArcTargets count
  equalled the log's characters + sentinels each time. As a cross-check, a sentinel query at the relay's first frame
  found the same sentinels within the radius: shot 1 at 116.5 and 341.9 cm (the capsule radius counts), shot 2 at
  638.5 cm, plus the hit sentinel at 0.
- **Zone** (`IsFollowing` false). It reached the relay radius at +0.10 s (ZoneGrowTime 0.12 s at 30 fps), held
  opacity 0.150, faded to 0.001 and was destroyed 0.87 s after it appeared (0.12 + 0.25 + 0.5).

### 4.2 Listen server, 2 players in one process (runs `listen1`, `listen2` and `listen3`)

| Shot | Shooter | Hold / server charge | Server relay | Client relay replica | Zones (server / client world) | Arcs (server / client) | Preview |
|---|---|---|---|---|---|---|---|
| listen1 #0 | client | 1.267 s / 1.267 s | 333.6, 0 targets | 333.6, centre 0.81 cm off (net quantize) | 1 / 1 | 0 / 0 | client world only |
| listen1 #1 | **host** | 3.000 s / 3.000 s | 600.0, 2 targets (1 character + 1 sentinel) | 600.0, centre 0.47 cm off, targets at most 0.60 cm off | **1 / 1** | 2 / 2 | host world only |
| listen1 #2 | client | 0.033 s / 0.033 s | 67.2 | 67.2 | 1 / 1 | 0 / 0 | (1-frame tap, not sampled) |
| listen2 #0 | client | 3.000 s / 3.000 s | 600.0, 0 targets | 600.0 | 1 / 1 | 0 / 0 | client world only |
| listen3 #0 | client | 1.267 s / 1.267 s | 333.6 | 333.6 | 1 / 1 | 0 / 0 | client world only |
| listen3 #1 | client | 2.000 s / 2.000 s | 492.0, 2 sentinels | 492.0, targets at most 0.57 cm off | 1 / 1 | 2 / 2 | client world only |

- **Client fires.** The server's relay radius equals the client's hold (charge from the activation RPC to the
  release's target data: equal to the hold to the frame in one-process PIE, which has no latency). The client's world
  gets the relay replica with the same radius, centre and arc targets, within the 1 cm FVector_NetQuantize rounding.
  It plays its own zone and, in listen3 #1, its own 2 arcs. The host's world plays them too. The charge preview
  existed only in the client's world.
- **Host fires.** The host's world held exactly one zone (not two), and the client's world held one. Both worlds
  showed the 2 arcs. The LogBeam lines match the ArcTargets counts in all six shots.

### 4.3 Screenshots (shooter's view, cropped from the editor window)

- `media/bs_charge_preview_2s.jpg`: the charge preview after 2.0 s of hold (radius 485 cm) on the ground 7 m out. It
  is opacity 0.08 with the material's brighter rim.
- `media/bs_zone_600cm_arc.jpg`: a full-charge zone (600 cm) around the hit sentinel, with one arc to a sentinel
  inside it (the game was paused for the grab 0.2 s after the relay). For this grab the caster's impact frames were
  turned off on that PIE instance only (`CastImpactMinInterval`, not saved), so the zone and arc can be judged.
- `media/bs_zone_under_cast_impact_frames.jpg`: the same moment as the shooter really sees it, with impact frames on.
  This is from an early run whose hold was cut at 1.5 s by the harness pause (see note 4).

## 5. Notes for Talal

1. **On the shooter's own screen, the caster's impact frames (M_PP_CastFrames, 0.15 s) cover the start of the zone.**
   The zone lives 0.87 s; see `media/bs_zone_under_cast_impact_frames.jpg`. Other players see it clearly.
   `ZoneHoldTime` could be lengthened if the shooter should see more of it.
2. **The charge preview only shows where the crosshair trace hits something.** Aimed at a sentinel with sky behind
   it, the preview is hidden. That is the C++ as designed (`Hide` without a blocking hit), but most beam shots at
   flying sentinels will show no preview. If the preview should show there too, it could fall back to a point along
   the aim, for example the first sentinel the beam's sweep would hit.
3. **The splash also hits other players.** In listen1 #1 the host's splash reached the client's mech
   (`1 character(s)`, with an arc to it). This comes from `Splash.bDamagePlayers = true` in GA_BeamBP (PR #18);
   friendly fire in team matches goes through the team rules.
4. **Pausing the game while holding the beam releases it.** The harness pause did this in the first run. Enhanced
   Input reports the press as completed while paused, so `InputReleased` fires. This is existing release behaviour,
   not part of this change, and likely also happens with the pause menu.
5. **Not covered:** latency. One-process PIE has no lag. Under real latency the server's charge runs from the
   activation RPC to the release's target data, and both are delayed by the same one-way trip.

## 6. Re-running

```
Docs/BeamSplash/scripts/harness/lock.sh take "<what>"        # shared Unreal lock
Docs/BeamSplash/scripts/harness/build.sh <label>
<engine>/Engine/Binaries/Linux/UnrealEditor-Cmd <clone>/Aura.uproject -run=pythonscript -script=<clone>/Docs/BeamSplash/scripts/bs_01_assets.py -unattended -nosplash -nullrhi
Docs/BeamSplash/scripts/harness/launch.sh /Game/MechSentinel/Demo/L_MechSentinelDemo
Docs/BeamSplash/scripts/harness/xgrab_loop.sh <clone>/Saved/BeamSplash/pie/<run>/xgrab &   # grabs, optional
# inbox: BS_RUN_NAME='<run>'; exec(open('<clone>/Docs/BeamSplash/scripts/pie/bs_run_standalone.py').read())
Docs/BeamSplash/scripts/harness/inbox.sh st Docs/BeamSplash/scripts/pie/bs_status.py 30   # until "done True"
python3 Docs/BeamSplash/scripts/pie/bs_report.py Saved/BeamSplash/pie/<run> --log Saved/Logs/Aura.log
Docs/BeamSplash/scripts/harness/quit_keep_lock.sh; Docs/BeamSplash/scripts/harness/set_play_mode.sh listen 2   # editor closed
# relaunch, then bs_run_listen.py / bs_run_listen_client_arcs.py; set_play_mode.sh standalone; quit_and_release.sh
```

## 7. Follow-up fix (arcs, sky preview), 2026-11-29

Talal saw two problems, solo and as a client: (1) the splash lightning did not run from the first enemy hit to the
splash targets; (2) the charge preview did not show when aiming at sentinels with the sky behind them. The fix is
a378f06 + ff6d075 (C++): `GCN_BeamSplash::SpawnArc` now gives NS_ElectricBeam's `Beam Start` relative to the system
(0,0,0, as GC_Beam does) and `Beam End` in the world (`bArcStartIsRelative` true, `bArcEndIsRelative` false); the
preview sweeps the beam's line against the sentinels (`QueryCapsule` on the authority, a Mass query of the replicated
sentinels on a client). Tested at ad79aa3 + the harness fixes below, same map and settings as sections 4.1 and 4.2.

**Result: both problems are fixed. No C++ change was needed, and no other start/end combination had to be tried.**

### 7.1 Build (ff6d075)

| What | Result |
|---|---|
| AuraEditor Linux Development, full build | Succeeded, 74 s |
| GA_Beam.cpp, GCN_BeamSplash.cpp, MyBeamSplashSphere.cpp outside unity (adaptive build) | Succeeded, 33 s |
| Warnings or errors in the changed files | none |

The only warnings were the old `MainMenu.cpp:24` and `MainMenu2.cpp:38` `bIsFocusable` deprecations.

### 7.2 Harness fixes

- **Arc particles (bs_pie.py).** UE 5.8 no longer has `UNiagaraComponent::GetNiagaraParticlePositions_DebugOnly`, so
  the first standalone run (`fix_standalone`) logged 80 AttributeErrors and checked no arc position. Each sample now
  captures the arc's current frame into a transient sim cache (`NiagaraSimCacheFunctionLibrary.
  capture_niagara_sim_cache_immediate`, rebasing off) and reads BlueElectricBeam's `Position`. It also records the
  `Beam Start` / `Beam End` user parameters the cue set.
- **Preview frames with the aim off the sentinel (bs_report.py).** Right after the press the harness's aim loop lags
  a flying sentinel for 0.1 to 0.6 s (up to 5.5 degrees). On those frames the target was 110 to 233 cm from the aim
  line, past the beam's reach (BeamSentinelRadius 40 + capsule radius 70 = 110 cm), and the harness's own 40 cm sweep
  along the line found no sentinel. The beam would hit nothing there, so the preview hides, which is correct. The
  report no longer counts these frames as misses but prints how many there were. A miss is now a frame where the
  harness's line touches a sentinel and the preview is not on it, or where the preview shows against the sky with no
  sentinel on the line. Three frames were at the very edge of the reach (a sentinel 104 to 110 cm from the harness's
  line). The crosshair trace runs from the camera before the frame and the harness's line from the camera after it.
  On those frames the preview hid; they are printed as "edge", not counted.
- **Independent check of that change.** Two reviewers re-read result.json against GA_Beam.cpp and the engine source,
  without my conclusions. They found no frame with a preview defect, but the "aim off" reason is only firm on the
  authority. Rebuilt against the line through the previous frame's camera (the one the crosshair trace really used),
  the target was 117 to 234 cm from the beam on the excluded authority frames of the decisive runs (fix_standalone2,
  both host shots). The one authority edge frame was 105 cm from the harness's line and 123 cm from the real one, and
  the preview moved onto that sentinel on the next frame. The harness's line and the real one are up to 34 cm apart
  at 40 m. On a client, the harness compares against the server's sentinels while the client tests its own replicas,
  so its excluded frames are not proven artefacts. They are within the client allowance (a quarter of the frames)
  even if all counted as misses. One client edge frame (fix_listen2 #1, held 0.5 s) was 99 cm from the real line, and
  the preview hid there, probably because of the client's lagging copy of the sentinel. Twelve fix_listen #1 frames
  had the Burrower at the crosshair: the preview sat on it, which is the intended behaviour. The first standalone
  run's two shot-0 frames are within 1 cm of the reach either way and cannot be decided. That run is not used for
  the verdict. The arc measurement was confirmed: rebasing off gives world positions, and the first captured frame
  is current. On all 9 measured arcs the particles cover the whole centre-to-target segment (both ends within 0.5 cm,
  every tenth of the line filled), and each pairs with the target in its own `Beam End`.
- **Listen grabs.** `xgrab_loop.sh` takes `WIN_RE='NetMode: Client'` to grab the PIE client's own window. The listen
  plan grabs the client's view, and its zone grab waits 0.45 s (`zone_grab_at`) so that every arc is sampled first.
- **Burrowers off for the listen rerun.** In the first listen run a Burrower (one follows every player since the
  Burrower work) got in front of the client's camera during shot 1. The preview moved onto it and the beam hit it
  (`hit BP_Burrower_C_0 ... splash of 600 cm: 0 character(s) and 0 sentinel(s)`), which is the right behaviour (an
  enemy character in front of the sentinel takes the hit), but no arc was left to check. For the rerun
  (`fix_listen2`), `UBurrowerSettings.bEnabled` was set false on the CDO in memory only (not saved).

### 7.3 Standalone (`fix_standalone2`, `bs_run_fix_standalone.py`): ALL PASS

```
shot 0: server holds 2.000 s (server charge 2.000 s) -> expected radius 492.0 cm
  relay (standalone): radius 492.0 (PASS, diff 0.00), centre [-372.8, -1197.3, 568.4], 1 arc target(s), alive 2.00 s
  log: "splash of 492 cm: 0 character(s) and 1 sentinel(s)" -> radius 492 cm, 1 enemies; ArcTargets 1: PASS
  arcs (standalone) run from the centre [-372.8, -1197.3, 568.4] to the targets: 300 particles, 0 cm from the centre, 0 cm from target 0 [-708.2, -1522.8, 873.6], at most 24 cm off the line; every target gets one arc: [0] -> PASS
  preview aimed at a sentinel: on the sentinel on 59 of 59 frames after the first, 59 of them with the sky behind it; centre from the sentinel: max 38.4 cm, mean 1.5 cm (limit 300)
  sky case: target above the camera True, preview on the sentinel with the sky behind it on 59 frames: PASS
  => PASS
shot 1: server holds 3.000 s (server charge 3.000 s) -> expected radius 600.0 cm
  relay (standalone): radius 600.0 (PASS, diff 0.00), centre [-641.3, -1570.2, 530.5], 2 arc target(s), alive 2.00 s
  arcs (standalone): 2 spawned (ArcTargets 2), first +0.000 / last +0.133 s after the relay, each gone after [0.9, 0.87] s: PASS
  arcs (standalone) run from the centre [-641.3, -1570.2, 530.5] to the targets: 300 particles, 0 cm from the centre, 0 cm from target 0 [-710.9, -1429.0, 618.5], at most 15 cm off the line; 300 particles, 0 cm from the centre, 0 cm from target 1 [-1113.9, -1876.5, 531.6], at most 23 cm off the line; every target gets one arc: [0, 1] -> PASS
  preview aimed at a sentinel: on the sentinel on 78 of 89 frames after the first, 78 of them with the sky behind it; centre from the sentinel: max 35.6 cm, mean 2.1 cm (limit 300)
    not on it: 11 frame(s): 10 with the aim off every sentinel (the target 137-233 cm from it), 1 at the edge of the reach (a sentinel 105 cm from the harness's line, reach 110), 0 miss(es): PASS
  => PASS
shot 2: server holds 3.000 s at open ground: no relay; preview shown on 89 frames at the crosshair hit (max 0.00 cm off), radius = 600 x (0.1 + 0.9 t/2.5) of the charge (max 0.07 cm off): PASS
ALL PASS
```

Each arc's component sits at the relay centre with `Beam Start` (0,0,0) and `Beam End` = its target's world
position. Its ribbon's particles reach from the centre to that target: bounding box from the centre to the target
in each case, nearest particle 0 cm from both ends.

The first standalone run (`fix_standalone`, before the harness fixes) matched this on everything it could measure.
Relay, zone, log and arc counts passed. The preview was on the sentinel on 57 of 59 and 79 of 89 frames, and every
other frame had the aim off the sentinel (target 110 to 161 cm from the line, nothing found by the harness's sweep).

### 7.4 Listen server, 2 players (`fix_listen`, then `fix_listen2` with Burrowers off)

| Run / shot | Shooter | Relay (server / client replica) | Arcs: where they run | Preview |
|---|---|---|---|---|
| fix_listen #0 | client, 2 s, sky | 492.0, 1 target / 0.60 cm off | **client world** and **server world**: 0 cm from the centre, 0 cm from the target, at most 17 and 20 cm off the line: PASS | client world only; on the sentinel 59 of 59 frames, all with the sky behind it (max 74.4, mean 25.9 cm): PASS |
| fix_listen #1 | client, 3 s | 600.0, 0 targets (hit the Burrower, see 7.2) | not tested | client world only; on the sentinel 75 of 89 frames, the 14 others with the aim off it or (from 2.6 s) on the Burrower in front of the camera |
| fix_listen #2 | host, 2 s, sky | 492.0, 0 targets (the neighbour had left the radius) | not tested | host world only; on the sentinel 51 of 59 frames, 8 with the aim off: PASS |
| fix_listen2 #0 | client, 2 s, sky | 492.0, 0 targets (the neighbour had left) | not tested | client world only; on the sentinel 54 of 59 frames, 5 with the aim off: PASS |
| fix_listen2 #1 | client, 3 s | 600.0, 2 targets / 0.14 cm, targets 0.57 cm off | **2 arcs in each world**, each 0 cm from the centre and its target, at most 21 / 21 cm (client) and 25 / 15 cm (server) off the line, one arc per target: PASS | client world only; on the sentinel 76 of 89 frames (11 with the aim off, 2 at the edge, 0 misses): PASS |
| fix_listen2 #2 | host, 2 s, sky | 492.0, 0 targets (the neighbour had left) | not tested | host world only; on the sentinel 53 of 59 frames, 6 with the aim off: PASS |

Every relay radius, client replica, zone (one per world) and LogBeam line passed in all six shots. The report marks
shots with no arc target as "FAIL (not tested)" for the arc positions. In these shots the sentinel next to the target
when it was picked had flown out of the 492 cm radius by the release; the C++ did nothing wrong there.

- **Arcs (problem 1):** the client-fired splash's arcs run from the first sentinel hit to each target in both worlds
  (1 arc in fix_listen #0, 2 in fix_listen2 #1). A host-fired splash's arc positions were not measured in a listen run
  (no neighbour stayed in range in either host shot). The client world plays them from the same replicated relay and
  the same cue code as for a client-fired splash. The authority's arcs are covered by section 7.3.
- **Preview on sentinels against the sky (problem 2):** on a client (no collision hash, the Mass query path) the
  preview sat on the sentinel on 59, 75 (until the Burrower), 54 and 76 frames, every one of them with the sky behind
  it. On the host it did so on 51 and 53 frames. It was never on the other player's machine.

### 7.5 Screenshots

- `media/bs_fix_preview_on_sentinel_sky.jpg`: standalone, 1.5 s into a 2 s hold at a sentinel above the camera. The
  preview (about 400 cm) sits on the sentinels against the sky.
- `media/bs_fix_arc_to_target.jpg`: standalone, the zone and the arc from the hit sentinel (at the crosshair) to the
  sentinel at the top right.
- `media/bs_fix_client_preview_on_sentinel_sky.jpg`: the listen client's own window (`NetMode: Client 1`) while it
  charges at a sentinel against the sky. The preview is on the sentinel.
- `media/bs_fix_client_two_arcs.jpg`: the listen client's window after a full-charge release, with the zone and the
  arcs from the hit sentinel to the sentinels around it.

Re-running: as in section 6, with `bs_run_fix_standalone.py` and `bs_run_fix_listen.py`. For the listen run, start the
grab loop as `WIN_RE='NetMode: Client' xgrab_loop.sh <run>/xgrab`. To keep Burrowers out of the way, set
`/Script/Aura.Default__BurrowerSettings` `bEnabled` false before arming the run (ToolsetLibrary.set_object_properties,
in memory).
