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
