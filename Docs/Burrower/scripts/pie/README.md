# Burrower PIE test (EDITOR_SESSION.md step 8)

A listen server + 1 client PIE run on `/Game/Maps/StartupMap` that checks, with numbers, everything step 8 asks for:
spawn behind each player, follow, body wave, rotor spin, tile cutting (server and client), pipes attached, damage,
death + ragdoll, respawn after `SpawnInterval`. It is a frame-by-frame state machine (Slate post-tick callback) armed
through the clone editor's inbox, so the world keeps ticking while it runs. Nothing is saved.

Built on the Mech Sentinel harness (`_MechSentinelCaptures/harness/v2_20261121/pie_t.py`, `pie_gun.py`): same fixed
frame rate trick, missing-pawn restart, server-spline steering, gun injection, TEMP scene capture, X window grabs.

## Files

| File | What |
|---|---|
| `bw_pie_test.py` | The test. Inbox script: preflight, in-memory setup, starts PIE, registers the state machine, returns at once. |
| `bw_pie_config.json` | Main config (SpawnNow per player index). Merged over `BW_DEFAULTS` in the script. |
| `bw_pie_config_auto.json` + `bw_pie_run_auto.py` | Variant: the first Burrower comes from the spawner itself (`FirstSpawnDelay`). |
| `bw_pie_config_turns.json` + `bw_pie_run_turns.py` | Variant: players weave up/down and left/right, head path recorded, `KillAll` at speed; checks j, k, l, m (section "Turns variant"). |
| `bw_pie_config_orbit.json` + `bw_pie_run_orbit.py` | Variant: the Burrower circles a still player and the airship (parked, at 14 and 48 m/s, deck rider), stops when the player leaves, a bridge it touches (deck, or a stone one from below through its rock) collapses whole, no rebuild after a forced planner batch; checks p, q, r, s (section "Orbit variant"). Listen server + client, or solo with `BW_ORBIT_SOLO`. |
| `bw_pie_preflight.py` | Inbox script: only the read-only checks (changes nothing, no PIE). |
| `bw_pie_report.py` | Prints the result as `PASS:/FAIL:/WARN:/INFO:` lines. Plain `python3` (or inbox). `--full` adds the data. |
| `bw_pie_wait.sh` | Waits for the run to finish (or a crash / editor exit), progress every 30 s, then the report. |
| `bw_pie_cleanup.py` | Inbox script: ends an active run, or restores from `pie_restore.json`, removes `TEMP_BW_` actors. |
| `bw_quit_clean.py` | Inbox script: quits the editor without saving (refuses during PIE, an active run, or unsaved Burrower assets). |
| `bw_ini_playmode.sh` | `set` / `restore` / `show` the PIE net mode keys in the clone's ini. The clone's editor must be closed (an editor of another project may run). |
| `xgrab_loop.sh` | Background loop: grabs the clone editor's own editor/PIE X windows (never another editor's) whenever the test asks (one request per shot). |

Outputs (all under `/mnt/new_partition/UnrealProjects/_BurrowerWork/Saved/Burrower/`):

* `pie_result.json`: checks a..i (status, one-line summary, numbers), setup, preflight lines, events, 1 Hz samples,
  script errors, editor-log scan, restore record. `"done": true` at the end. A copy `pie_result_<run>_<stamp>.json`.
* `pie_log.txt`: one line per event/check (appended across runs, `==== ... armed` separates runs).
* `pie_shots/<run_name>/<label>_<kind>_<server|client>.png`: scene captures; `x_<run>_<label>_<n>_<window>.png`: X grabs.
* `pie_restore.json` while a run is active (the originals of every in-memory change); renamed `.restored` after.
* `xgrab/*.req` (consumed by `xgrab_loop.sh`), `xgrab/log.txt`.

## How to run (step by step)

Paths: `H=/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/harness`,
`P=/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/pie`.

0. Before: EDITOR_SESSION steps 1-7 are done in the clone (C++ built, `SK_Burrower`, `PA_Burrower`, `CR_Burrower`,
   `ABP_Burrower`, `BP_Burrower` saved). Check memory (`free -g`: available >= 3 GB; the PC froze below that) and that no
   UnrealEditor runs that someone else is using. Block sleep if the run is long
   (`setsid nohup systemd-inhibit --what=sleep:idle:handle-lid-switch --mode=block sleep 7200 &`).
1. Editor closed: `bash $P/bw_ini_playmode.sh set`
   Backs up `Saved/Config/LinuxEditor/EditorPerProjectUserSettings.ini` once (`<ini>.bw_pie_backup` + the 3 original
   lines in `<ini>.bw_pie_keys`) and sets, in `[/Script/UnrealEd.LevelEditorPlaySettings]`:
   `PlayNetMode=PIE_ListenServer`, `PlayNumberOfClients=2` (instance 0 is the listen server, instance 1 the client),
   `RunUnderOneProcess=True`. (The test also sets the same three in memory through ToolsetLibrary, `play.force_in_memory`;
   that alone worked for the Mech Sentinel runs but is not written to the ini.)
2. Launch on the map: `$H/launch.sh /Game/Maps/StartupMap` (waits for the inbox and for shader compiles; log in
   `Saved/Burrower/editor_stdout.log`). The editor jumps to workspace 2 by itself. If it ends up on a hidden i3 workspace,
   PIE drops to ~3 fps: the test locks game time (fixed frame rate 30), so results stay valid, the run just takes longer.
3. Optional, for X window grabs: `setsid nohup $P/xgrab_loop.sh > /dev/null 2>&1 &` (ends with the editor).
4. Preflight: `$H/inbox.sh pre $P/bw_pie_preflight.py 120`. Fix every `FAIL:` line before going on. Typical:
   wrong map (relaunch with the map), `BurrowerCharacter` missing (C++ not built), `BP_Burrower` has no mesh. No anim
   class is only a `WARN` (the run goes on, but c, d and f will fail).
   A missing Project Settings `Burrower Class` is only a `WARN`: the run sets it in memory to
   `/Game/Assets/Enemies/Burrower/BP_Burrower.BP_Burrower_C`.
5. Arm: `$H/inbox.sh pie $P/bw_pie_test.py 120` (or `bw_pie_run_auto.py` for the auto-spawn variant). The `.out` shows
   the preflight lines and `INFO: armed ...`. Do not touch the PIE windows during the run if you can help it (focus on the
   client window lowered the fps before; mouse/keyboard in the windows changes the camera and aim).
6. Wait: `$P/bw_pie_wait.sh 2700` (prints progress, then the report). Or look any time: `python3 -B $P/bw_pie_report.py`.
   A full run is about 75 s of game time (2-3 min wall at ~15 fps, ~12 min on a hidden workspace).
   At the end the test restores everything, stops its PIE session (only its own) and removes `TEMP_BW_Capture`.
7. If anything went wrong or you stop early: `$H/inbox.sh clean $P/bw_pie_cleanup.py 60` (twice if it says PIE is still
   running). It never stops a PIE session it did not start unless you put `BW_CLEANUP_STOP_PIE = True` at its top.
8. Quit: `$H/inbox.sh quit $P/bw_quit_clean.py 30`, wait until `ps -C UnrealEditor` is empty.
   The StartupMap shows as modified (the TEMP actor was added and removed): it is discarded, never saved.
9. Editor closed: `bash $P/bw_ini_playmode.sh restore` (puts the 3 keys back, keeps other changes the editor wrote,
   keeps the full backup as `<ini>.bw_pie_backup.<stamp>`).
10. Results: `python3 -B $P/bw_pie_report.py --full`, screenshots in `Saved/Burrower/pie_shots/<run_name>/`.

## What the run does (timeline, game seconds)

| Phase | Players | What happens |
|---|---|---|
| `wait_pie` | | PIE requested; waits up to 180 s wall for the worlds. |
| `wait_pawns` | hold | Needs 2 worlds (server, client) and 2 player pawns. A player controller without a pawn after 3 s (StartupMap's "NO PLAYERSTART with positive rating") is restarted with `GameMode.restart_player_at_transform` next to the host. Check `setup`. |
| `warmup` 14 s | hold (flying) | Path / platforms / bridges build. Then `Aura.Burrower.DebugRotorBox 1` in the server world. |
| `spawn` 1.5 s | hold | `Aura.Burrower.SpawnNow <i>` in the server world for every GameState PlayerArray index; the spawn geometry is read in the same frame. Check (a) after the replication wait. |
| `follow` 16 s | fly the lane at 900 cm/s, 500 cm above the path | Distances, poses at 10 Hz, rotor every frame from 6 to 8 s. Checks (b), (c), (d), (f) at the end. |
| `cut` 12 s + 2.5 s | hover 140 cm above a clear tile ~6 m ahead | The Burrower dives under its player; tiles are tracked per platform on both machines. Check (e). |
| `damage` 8 s | hover, look at own Burrower | The server player fires `GA_GunShoot` (IA_LMB injected, control rotation aimed at `J2_Midbody`), stops after 3 health. No drop: the project's damage GE is applied from Python instead. Check (g). |
| `kill` 4 s | hover, look | `bEnabled = True` (memory), `Aura.Burrower.KillAll` in the server world, bones sampled every 0.2 s. Check (h). |
| `respawn` | hover, look | Waits for a new Burrower per player (up to SpawnInterval + 8.5 s). Check (i). Then 2.5 s more for the last shot, then finish. |

Players fly (`MOVE_Flying`, max fly speed 900, braking 2000) the whole time so they never fall through cut tiles. Client
pawns are steered in the client world (movement input, so prediction and the server agree) along the SERVER world's path
spline (a client's spline has only the level's points). Burrowers are never touched except `VisibilityBasedAnimTickOption =
AlwaysTickPoseAndRefreshBones` on their meshes (so the bones are evaluated even where the Burrower is off screen or the
editor does not render; set without PostEditChange, PIE only).

## The checks and how they are measured

All positions in cm. "component space" = the Burrower mesh component (`get_bone_transform(bone, RTS_COMPONENT)`).

* **setup**: worlds, player pawns, restarts, `DebugDieAfterBeginPlaySeconds` of the pawns (> 0 kills players every few
  seconds and pauses the spawner: WARN), the GameMode's `DA_MyEnemyCharacterClassInfo` (missing: spawns are refused).
* **(a) a_spawn**: per player exactly one living Burrower whose `TargetPlayer` is that player, on the server and on the
  client. Spawn geometry against the player at that frame: horizontal distance = `SpawnDistanceBehind` +-10 % + 50,
  height offset = `SpawnHeightOffset` +-80, direction: dot with "behind" (against velocity above
  `MinSpeedForVelocityDirection`, else against facing) >= 0.9. Client copy within 400 cm of the server's.
  Auto variant: the spawn also has to come `FirstSpawnDelay` (-0.5/+1.5 s) after that player's pawn appeared.
* **(b) b_follow** (server): distance actor (head) to its player from spawn to the end of `follow`. PASS when the mean of
  the last 2 s is 200 cm under the start or <= 2500 cm, the max stays <= start + 600, and it travelled >= 1000 cm.
  (C++ steady state at 900 cm/s is about 1100-1300 cm: the throttle ramps over `SlowdownDistance` 1500.)
* **(c) c_wave** (server and client): sideways offset `J4_Tail.y - J0_Head.y` (component space) sampled at 10 Hz over
  `follow`. PASS: peak-to-peak >= 15 cm and >= 2 crossings of its mean (20 % hysteresis). Also: `J2` series, the lag
  J2 -> J4 in samples (> 0 = the wave travels head to tail), the anim instance's `WaveAmplitudeDeg` / `WaveTime` range
  (if those move but the bones do not, the Control Rig node's pins are not wired / exposed).
* **(d) d_rotor** (server and client): `Rotor` in component space every frame for 2 s. The rotation relative to the first
  sample is split into twist about +X and swing; PASS: unwrapped twist >= 90 deg, swing <= 3 deg, location within 3 cm of
  its reference-pose place (from the mesh ref pose; the config's `(977.9, 0, 180.5)` is compared for information).
  Reports deg/s against `RotorSpinSpeed` (720) and the anim instance's `RotorAngleDeg` turn. At 30 fps fixed, 720 deg/s is
  24 deg per frame; steps above 150 deg are flagged as possible aliasing.
* **(e) e_tiles**: `AMyHexPlatform.ActivatedTiles` / `IsTileCollapsed` are not readable from Python (no Blueprint/Edit
  flags, not UFUNCTIONs), so tiles are read from `HexPillarsISM` (readable): instance world positions (pillar top) per
  platform. Platforms within 60 m of a rotor box are tracked; when a count drops, the missing tiles are found and each is
  classed `rotor` if a rotor box centre of the last moments was within `hypot(box extent X, Y) + 1.2 * HexRadius + 100`
  horizontally and the box bottom reached the tile top (+50), else `other` (the platform's own collapse chains). PASS: >= 1
  rotor cut on the server, every one of them gone on the client too (no client tile within 30 cm), and equal tile counts
  per tracked platform (a mismatch with all rotor cuts matched is a WARN: other collapses still replicating).
  `cut_diag` in the data has rotor centre / extent vs the hover point and the tile top when nothing is cut.
* **(f) f_pipes** (server and client): for each of the 8 chains of `Burrower_rig_info.json`: distance of `_01` and `_end`
  to `J1_Forequarters` (component space) vs the reference pose; PASS within 5 cm for every chain. Middle bones (1/3 and
  2/3 along) in J1's local frame: std >= 0.5 cm in at least one chain (none: FAIL "dynamics not running"; some chains
  still: WARN). Also the anchors' drift in J1's local frame.
* **(g) g_damage**: `Health` / `MaxHealth` of each Burrower's ASC (`UMyAttributeSet`) on server and client before and
  after; PASS when it dropped >= 0.5 on both via the gun; WARN when only the Python GE fallback
  (`GE_GunShootDamage`, SetByCaller `SetDamageByCaller`, from the target player's ASC) lowered it; FAIL otherwise. Also:
  injected shots, `HitActor: ...Burrower...` lines in the log (GA_GunShoot.cpp:267 prints them), health bar percent (first
  UMG ProgressBar inside the Burrower's `HealthBar` widget; `None` = not readable, information only).
* **(h) h_death** (server and client): after `KillAll`: `IsBurrowerDead()` true within 1 s (server) / 2.5 s (client);
  max displacement of `J0..J4` world positions >= 30 cm within 4 s (ragdoll moves the body); actor location moves <= 50 cm.
  Also the anim instance `bIsDead` delay and the mean bone drop. Notes `bUseMeshRagdollFallback` (C++ ragdoll vs rig).
* **(i) i_respawn**: per player a new Burrower (not seen before the kill) on the server `SpawnInterval` (-0.5/+2.5 s) after
  `KillAll`, and seen on the client.

## Config keys (bw_pie_config.json)

* `spawn_mode`: `spawnnow` (main: `bEnabled` off so only `SpawnNow` spawns; `FirstSpawnDelay` 4 <= `SpawnInterval` 8, so
  the respawn countdown after the kill is exactly SpawnInterval: the C++ re-arms with `max(Countdown, SpawnInterval)`,
  BurrowerSpawnSubsystem.cpp:147, 288, 421) or `auto` (variant). `spawn_indices`: `all` or a list of PlayerArray indexes.
* `settings`: values put on the `UBurrowerSettings` CDO in memory for the run (`bEnabled`, `FirstSpawnDelay`,
  `SpawnInterval`); `burrower_class_if_unset`; `allow_map_if_filtered` (adds the map to a non-empty `AllowedMaps`).
  `enable_before_kill`: sets `bEnabled` true right before `KillAll` so the respawn countdown runs.
* `timeline`: phase lengths (game s) and wall-clock limits (`*_wall_s`). In auto mode keep `warmup_s` < `FirstSpawnDelay`.
* `move`: player flight speed, heights (`follow_z` above the path, `cut_hover_z` above a tile top), `cut_ahead`.
* `sampling`: rates; `rotor_window_start` / `rotor_window_s` inside `follow`; `tile_track_radius`.
* `thresholds`: every PASS limit named above.
* `damage`: `fire_roles` (`["server"]`, add `"client"` to also fire from the client), aim bone, input action, fallback GE.
* `shots.plan`: `{phase, at, label, kinds}`; kinds `side` (body from the side), `rotor` (rotor close-up), `top`
  (rotor from above, for tiles), `player` (the player camera, which is turned toward its Burrower 1 s before).
  One render target per world, made once; a failed capture setup is not retried (leaked render targets crashed Vulkan
  before). `max_captures` caps the total. Scene captures are written as `<label>_<kind>_<role>.png`.
* `fixed_frame_rate`: 30 (UnrealEdEngine `bUseFixedFrameRate`/`FixedFrameRate`, restored after). `force_refresh_bones`.
* `match_enable`: 0 = CVar `Aura.Match.Enable 0` for the run (restored after, also by `bw_pie_cleanup.py`). The airship
  round 2 team match is on for StartupMap by default; with it a listen PIE waits for players, starts everyone on ship
  decks and the Burrower skips ship-borne players, so this test turns it off. `None` leaves the CVar alone.

## Turns variant (bw_pie_config_turns.json): path-follow bend and death momentum

For the 2026-11-22 fixes (the tail traces the head's path in yaw and pitch; the corpse keeps its velocity and turn).
Arm with `$H/inbox.sh pie $P/bw_pie_run_turns.py 120`, wait with `$P/bw_pie_wait.sh 2700`. Every switch below is off
in `BW_DEFAULTS`, so the main / auto / gun / crragdoll runs behave exactly as before (same phases, same checks a..i;
the only addition there is `o_no_attach_warning`, evaluated from the editor log in every config).

**`bw_pie_report.py` only lists a..i** (its order list is fixed): read j..m from the log or the JSON:
`grep -E '(PASS|FAIL|WARN): [jklm]_' /mnt/new_partition/UnrealProjects/_BurrowerWork/Saved/Burrower/pie_log.txt | tail -4`, or
`python3 -c "import json; d=json.load(open('/mnt/new_partition/UnrealProjects/_BurrowerWork/Saved/Burrower/pie_result.json')); [print(k, c['status'], c['summary']) for k, c in d['checks'].items()]"`.
`bw_pie_wait.sh` progress lines show every check's status. `e_tiles` / `g_damage` say `OFF` (not run; INFO, not a WARN).

Timeline: wait_pawns, warmup 14 s, spawn, **follow 18 s weaving**, then at the follow's end (b, c, d, f, j, k evaluated)
straight to **kill** (`KillAll` while the Burrowers fly at ~900-1400 cm/s; h, l, m, n after `ragdoll_s`, 5.5 s in this config), respawn (i).
No cut / damage phases. About 45 s of game time after the warmup.

Switches and keys (all in `BW_DEFAULTS`):

* `move.weave_y_amp` / `weave_y_period` (1500 cm / 9 s), `move.weave_z_amp` / `weave_z_period` (700 cm / 6 s): during
  follow each pawn flies along its lane's spline (the server's, as before) at `move.speed`, with the side offset
  `A sin(2 pi t / P)` from the spline (horizontal normal) and the height `centre + A sin(2 pi t / P)` above it; the pawn's
  wanted velocity is the offsets' rates plus `weave_gain` (1.5 /s) times their errors (so it really flies the weave, not
  a lagged copy of a moving carrot). `centre = max(follow_z, weave_z_floor + weave_z_amp)` (`weave_z_floor` 500 cm, the
  old safe lane height: the lowest point stays 5 m above the path, i.e. the lane runs 5..19 m above the path). The side
  part is capped so the speed stays within `weave_max_speed` (0 = auto: 1.15 x sqrt(speed^2 + peak side rate^2 + peak
  height rate^2), ~1800 cm/s); every copy of every player pawn gets that `MaxFlySpeed` during follow and `move.speed`
  again after (the analog input size sets the actual speed). `series.weave` in the JSON has wanted vs flown offsets at 2 Hz.
* `record_head_path`: every `sampling.path_dt` (0.03 = every frame at 30 fps) in spawn + follow, and every frame for
  `sampling.kill_track_s` (2.5 s) after `KillAll`: per Burrower on server and client, `J0..J4` world positions, actor
  location / velocity, mesh component world transform, the anim instance's `FollowYawDeg1..4`, `FollowPitchDeg1..4`,
  `DeathVelocity`, `DeathAngularVelocity`, `bIsDead`. Written to `Saved/Burrower/pie_headpath_<run>.json` (`columns` +
  one row per sample) at the kill evaluation and at the end. The frame a machine first sees a Burrower dead is its death
  frame (`death_t`, `death_base`).
* `kill_during_follow`: `KillAll` at the end of follow, no cut / damage. (h) then measures bones and actor from each
  machine's death frame (a client copy flies on until the death reaches it). Implies the recording.
* Property names: the anim instance values are read as `follow_yaw_deg1` (UE keeps a trailing digit on the word:
  CamelCaseBreakIterator.cpp:125-133), falling back to `follow_yaw_deg_1` and the C++ name `FollowYawDeg1` (an unmapped
  name falls through as the C++ name, PyWrapperObject.cpp:1223-1240). Missing (old C++): logged once, the dependent
  check reports WARN with its would-be verdict, never a crash. The character's `PathFollow*`, `bInheritVelocityOnDeath`,
  `DeathVelocityScale`, `bInheritTurnOnDeath` are read the same way (missing: the fixed-interface defaults are used).

The checks (server and client, every Burrower; numbers in `checks.<key>.data`):

* **(j) j_climb_dive**: eval samples every `path_eval_dt` 0.1 s of the follow with |pitch rate| > `j_pitch_rate_min` 8
  deg/s (rates from the MESH rotation over +-0.15 s, so client mesh smoothing is included). Head path = the recorded
  `J0_Head` positions back to the tail tip's arc length + `path_trail_margin_cm` 200 (~2.5 s at 900 cm/s; samples whose
  path is shorter than J4's arc length + 50 cm are skipped). For the bent `J4_Tail` and for a RIGID J4 (the mesh's current
  transform applied to J4's reference position) the offset from the nearest path point is split along the path
  normals; j uses the vertical part (k the sideways part), so a yaw bend cannot hide a rigid pitch. Metric
  `path_ratio_metric` `signed` (default): mean of the bent offset measured toward the side the rigid tail lies on,
  divided by the mean |rigid offset| (the body wave swings both ways and cancels; `abs` = mean |bent| / mean |rigid|, the
  literal reading, and `3d` are reported too and selectable). PASS per Burrower: ratio < `path_ratio_max` 0.6, and
  `FollowPitchDeg1..4` nonzero (max >= `follow_min_deg` 0.5) with the sign the trail prescribes in >= 70 %
  (`follow_sign_agree_min`) of the joint samples where that expected angle is >= `follow_sign_min_deg` 2. WARN when
  fewer than 10 turning samples (`path_min_samples`) or the rigid error is < 25 cm (`path_min_rigid_cm`: turns too
  gentle to judge), or only one machine had data.
  The expected angles are the fixed-interface formula run on the harness's own trail (`bw_follow_expected`: targets at
  the ref-pose arc lengths 340 / 740 / 1260 / 1560 / 2017 cm, segment directions in component space, global yaw / pitch
  vs the rest directions, local = difference to the previous segment, head segment = 0, x strength, clamped). Sign rule
  this gives (offline-tested): pitch rate > 0 (nose rising) -> the path behind lies ABOVE the backward head line ->
  `FollowPitchDeg` > 0 (tail lifted toward +Z); a right turn (yaw rate > 0, toward +Y) -> `FollowYawDeg` < 0. Also
  reported: per-joint mean |anim - expected|, joint 1's sign vs the rate, and `expected_straight_flight_deg`: the literal
  formula gives pitch about -1.0 / +1.0 / -0.4 / 0 deg in straight level flight (the reference chain is not straight).
* **(k) k_yaw_turn**: the same with |yaw rate| > `k_yaw_rate_min` 10 deg/s, the sideways part of the path error and
  `FollowYawDeg1..4`.
* **(l) l_death_momentum**: pre-death velocity = actor displacement over the last `death_pre_window_s` 0.3 s before
  `KillAll` (+ mean `GetVelocity()` for information); J2_Midbody's displacement over `death_window_s` 1.0 s from the
  machine's death frame. PASS: horizontal carry along the pre-death horizontal direction >= `death_carry_frac` 0.5 x
  |v_h| x 1 s, and the anim `DeathVelocity` (first nonzero value after death) within `death_vel_tol_frac` 25 % (vector
  error / |expected|) of `DeathVelocityScale` x the measured velocity, or of `DeathVelocityScale` x that machine's last
  `GetVelocity()` above 10 cm/s before its own death frame (what the C++ captures there: a client dies later and has
  turned meanwhile); zero expected when `bInheritVelocityOnDeath` is off. WARN: |v_h| < 300 cm/s (`death_min_speed`, not "at speed"). Reported: drop, sideways drift, angle and speed ratio
  of `DeathVelocity`, `DeathAngularVelocity` vs the measured rates (expected `(0, 0, yaw rate) - right x pitch rate`:
  a nose-up pitch rate is a NEGATIVE rotation about the actor's right axis, FRotator pitch +p = FQuat(+Y, -p),
  UnrealMath.cpp:532-535; a wrong sign is a WARN), and the corpse heading change (J0 - J4 horizontal) over the window
  vs `DeathAngularVelocity.z` x 1 s (opposite sign with >= 3 deg expected: WARN "does not keep curving"), and the
  Follow* values 1..2 s after death (should have faded to 0).
* **(m) m_stable**: no NaN / inf in any recorded sample (bones, transforms, anim values, also the ragdoll); max bone
  speed while alive < `stable_max_bone_speed` 6000 cm/s (from consecutive samples, the first 0.5 s after a Burrower
  appeared and gaps > 0.5 s skipped); server vs client `FollowYawDeg` / `FollowPitchDeg` (same player's Burrower, same
  frames, the client shifted by 0..`stable_sc_max_lag_s` 0.3 s, best lag reported): mean abs difference over the 8
  values < `stable_sc_max_diff_deg` 3 deg. Missing anim values: WARN (not compared); NaN or speed: FAIL.

Not verified (needs the editor): that the pawns really fly the weave near the hex path (`series.weave`; if they get
stuck on tall props raise `weave_z_floor`), how far the Burrowers lag a weaving player (b may fail in this variant;
it is not what this run is for), and the client mesh smoothing lag in m.

## Orbit variant (bw_pie_config_orbit.json): circling the player / the airship, whole-bridge collapse on touch

For the 2026-11-28 C++ (Talal: the Burrower circles the player once near, and the ship with a bigger circle when he
drives it or stands on it; a bridge it overlaps anywhere collapses whole). ONE multiplayer run covers p, q, r, s; the
same config runs solo. `orbit.enabled` is false in `BW_DEFAULTS`, so every other config runs exactly as before
(checked offline: same merged config and check order for all six). 2026-11-29: the checks were tightened so each one
can fail (see "What changed 2026-11-29" at the end of this section).

* Multiplayer (listen server + 1 client, the ini set as in step 1): `$H/inbox.sh pie $P/bw_pie_run_orbit.py 120`, then
  `$P/bw_pie_wait.sh 3600`.
* Solo (PIE_Standalone, 1 player, run name `pie_orbit_solo`; set in memory only, the ini stays):
  `printf 'BW_ORBIT_SOLO = True\nexec(compile(open("%s").read(), "bw_pie_run_orbit.py", "exec"), globals())\n' $P/bw_pie_run_orbit.py > $W/Saved/Burrower/bw_orbit_solo.py && $H/inbox.sh pie $W/Saved/Burrower/bw_orbit_solo.py 120`
  (`W=/mnt/new_partition/UnrealProjects/_BurrowerWork`). The wrapper then sets `BW_CONFIG_OVERRIDE = {'run_name':
  'pie_orbit_solo', 'play': {'net_mode': 'PIE_Standalone', 'num_clients': 1}}`, which `bw_main` merges over the config
  and pops (so it never sticks in the inbox namespace). The client halves of p, q, s are skipped (no client world).
* Results: **`bw_pie_report.py` lists only a..i** (b..i say "pending" here: not in this run). Read p..s with
  `python3 -c "import json; d=json.load(open('/mnt/new_partition/UnrealProjects/_BurrowerWork/Saved/Burrower/pie_result.json')); [print(k, c['status'], c['summary']) for k, c in d['checks'].items()]"`
  or `grep -E '(PASS|FAIL|WARN): [pqrs]_' $W/Saved/Burrower/pie_log.txt | tail -4`. Numbers per Burrower / bridge in
  `checks.<key>.data`; the bridge-check timing series in `series.bridge_check`.

Timeline (game seconds, defaults; setup and a as in the main run, o from the log):

| Phase | Players | What happens |
|---|---|---|
| `wait_pawns`, `warmup` 14 s, `spawn` | hold | As the main run: `Aura.Burrower.SpawnNow` per player, check (a). The SERVER Burrowers keep their class-default `VisibilityBasedAnimTickOption` (`orbit.server_default_tick`); only the client copies get AlwaysTickPoseAndRefreshBones (`force_refresh_bones`). |
| `orbit_approach` 12 s (`orbit.approach_s`) | fly the lane (900 cm/s, 5 m above the path) | Out over the hex platforms; the Burrowers chase. `Aura.Burrower.DebugOrbit 1` (server world) from here to the end of the ship part. Check e's tile tracking (now with the Burrower each cut belongs to) runs from the spawn to the end of `orbit_leave`. |
| `orbit` up to 60 s (typ. 20-30 s) | hover 140 cm above a clear tile ~6 m ahead (the cut phase's `choose_hover_points`) | Per server Burrower every 0.1 s: OrbitMode, OrbitCentre, OrbitRadius, OrbitDirection, location, velocity, its target, the server mesh's tick option and WasRecentlyRendered, and the client copy of the same player's Burrower at that frame. Window: capture (first OrbitMode 1, or 15 s); settle at least 4 s, until the distance stayed inside R x (1 -+ 0.15) for 2 s (at most 14 s after the capture: `settled` false); then measured until it swept 360 deg and >= 8 s, or 26 s. The tiles under the ring are listed at the window start. |
| `orbit_leave` 8 s | fly the lane at 2500 cm/s (`orbit.leave_speed`) | p is evaluated at 2.5 s (rotor cuts replicated), r at the end. |
| `ship_spawn` ~1-3 s | hold | A free placed AAirshipPawn, else `Aura.Airship.Spawn` in the server world (60 m ahead of and 15 m above player 0's pawn). Then `Aura.Airship.Board 0` (player controller 0 of the server world = the host). No ship / no pilot within 3 s: q is WARN with the reason. |
| `ship_pilot` up to 55 s (typ. 18-25 s) | the pilot is no longer steered (its pawn is the ship) | Parked ship. Window for the Burrower whose TargetPlayer belongs to that player: capture (OrbitMode 2, or 25 s), settle (>= 4 s, as above), measure 10 s. Hull geometry every sample. |
| `ship_drive_slow` ~16 s, `ship_drive_fast` ~17 s (each at most capture 3 s + settle 10 s + measure 12 s) | | The ship is switched to Galleon (`set_control_scheme(AirshipControlScheme.GALLEON)` on the server ship, else `Aura.Airship.Scheme 1`), then `DebugSetInput(0.34, 0, 0, 0)` = SLOW (14 m/s, held by the ship), then `DebugSetInput(1, ...)` = FULL (48 m/s). Each is a judged circle window round the MOVING hull's centre (settle >= 3 / 5 s, measure 12 s). |
| `ship_brake` 4 s | | `DebugSetInput(0, ..., brake)`, then `DebugClearInput` and the scheme back to what it was. |
| `ship_exit` up to 4 s, `ship_rider` up to 55 s (typ. 12 s) | the rider is not steered (no MOVE_Flying forced) | `Aura.Airship.Exit 0`: the pilot stands on the planks behind the wheel, walking with the ship as its base = a deck rider. Window: settle >= 3 s, measure 8 s; q evaluated. |
| `bridge_wood`, `bridge_stone`, `bridge_stone_below` up to 8 s each | hold | DebugOrbit back to its old value. Pick, snapshot both copies, teleport a server Burrower onto / under the bridge; every frame: pieces on both machines, flags, and on the server the moved Burrower's tick option, rendered flag, J2 height and bridge-check timing. |
| `bridge_rebuild` up to 25 s (typ. 2-6 s) | hold (`fly`: fly the lane) | `AMyHexPathSpawner::ExtendPath()` on the server spawner whose path end is nearest the tested bridges (`bridge_rebuild` `extend`), then wait for the planner's `LogHexBridgeSubsystem: Bridged ...` line (the editor log, read every 0.5 s here). |
| `bridge_watch` | hold | Until 10 s after the last collapse started and 3 s after the batch (new bridges listed every 0.5 s); s evaluated, finish. |

About 3.5 min of game time after the warmup (7-8 min wall at ~15 fps). `timeline.max_game_s` is 480 in this config.

The checks (thresholds are `orbit.*` in `BW_DEFAULTS`; "R" = the Burrower's OrbitRadius, median over the window; d =
horizontal distance actor (head) -> the judging centre):

* **(p) p_orbit_player** (every server Burrower + its client copy): OrbitMode == 1 in >= 90 % of the window
  (`mode_frac_min`; never 1 within 15 s: FAIL); OrbitRadius within 5 % of OrbitRadiusPlayer (`radius_tol_frac`); d
  (to OrbitCentre) inside R x (1 -+ 0.25) (`band_frac`) in >= 95 % of the samples (`band_outlier_frac` 0.05);
  **|mean(d) / R - 1| <= 0.08 (`radius_mean_tol`) and p95 - p5 of d / R <= 0.10 (`radius_spread_max`)**; swept angle
  round the centre >= 300 deg (`min_progress_deg`; ~11.2 s at the expected 1400 cm/s = min(OrbitSpeed, 0.9 x TurnRate
  x R)); height: |actor z - (player z + FollowHeightOffset)| mean <= 150 cm and p95 <= 300 (`z_tol_mean_cm`,
  `z_tol_p95_cm`); OrbitCentre within 400 cm (median, horizontal) of the player (`centre_tol_cm`); the client copy inside
  the band in >= 90 % of its samples (`client_band_frac_min`). The ring: check e's rotor-class removals **whose nearest
  rotor box was this Burrower's (`rotor_by`), stamped after the settle (window start)** up to the window end + 0.6 s,
  whose tile lies R x (1 -+ 0.25) -+ 250 cm (`ring_pad_cm`) from the mean centre: >= 1 (`ring_min_tiles`; none while
  tiles were under the band: FAIL, no tile under it: WARN), every one gone on the client (no client tile within 30 cm),
  and **their angles round the centre cover >= 180 deg (`ring_cover_min_deg`: 360 minus the largest gap)**: FAIL when the
  tiles under the ring at the window start (within the rotor's reach = rotor half diagonal + 1.2 hex radii + 100 cm of
  the radius it flew) cover >= 180 deg, else WARN "coverage not judged". Reported: the settle (time, d/R range during
  it), cuts not counted (before the settle / the other Burrower's / outside the band), the server mesh's tick option
  share (`refresh_bones_frac`: how much of the circle the C++ refreshed the server bones). OrbitDirection's sign vs the
  swept angle: WARN when they disagree.
* **(r) r_orbit_leave** (every server Burrower): unchanged. It was circling at the end of p's window (else WARN, not
  judged); OrbitMode 0 within 5 s after the players start leaving (`leave_max_s`); then, over the mode-0 samples, mean
  cos(horizontal velocity, direction to its player) >= 0.5 (`chase_cos_min`) and mean horizontal speed >= 0.7 x
  FollowSpeed (`chase_speed_frac`).
* **(q) q_orbit_ship** (the pilot's Burrower: parked, then each drive, then the same player's as a deck rider; server +
  client copy): OrbitMode == 2 in >= 90 %; OrbitRadius within 15 % (`ship_radius_tol_frac`) of the hull's flat half
  diagonal + ShipOrbitMargin (local bounds x scale ~28.5 m, or its world box); OrbitCentre within 500 cm (median) of the
  hull bounds centre (`ship_centre_tol_cm`); the band, mean d / R and spread as in p; the client band as in p; swept >=
  90 deg (`ship_min_progress_deg`); height = hull bounds centre z + ShipOrbitHeightOffset within the z tolerances.
  **Drives** (`ship_drives`: `drive_slow` 14 m/s, `drive_fast` 48 m/s): the same window, but d, the swept angle and the
  client band are measured round **the moving hull's bounds centre at each sample** (d against OrbitCentre is reported
  as `d_over_R_vs_orbit_centre`: a gap between the two is the frame lag of the hull), swept >= 100 deg in 12 s
  (`ship_drive_min_progress_deg`; expected ~160 deg at SLOW, ~220 at FULL); every failure is a FAIL. Only when the ship
  itself stayed under 60 % of the wanted speed (`ship_drive_speed_frac_min`, median of the hull centre's speed over the
  window) is the window a WARN carrying its would-be failures. Rider: on the ship in >= 50 % of the window, else its
  failures become a WARN. No AAirshipPawn class / no ship / boarding failed: WARN with the reason; a drive not run: WARN.
* **(s) s_bridge_collapse** (one wooden = `is_bottom_bridge` false, one stone = true touched on its deck, and a second
  stone one touched **from below**; server + client copy): the pick is an untested intact bridge (not collapsing, end
  tiles up, PCG pieces on both machines, >= 600 cm long), preferably with a client copy, >= 60 m from every other server
  Burrower and its circle, >= 25 m from the moved one, **within 300 m of a path end (`bridge_front_cm`: the forced batch
  then lands next to it), nearest that end**. The client copy is the bridge whose spline end points match within 300 cm.
  Snapshot of each copy: every ISM's count, collision, visibility and mesh (`isms_info`, `noncolliding_pieces`), and for
  the colliding ISMs (all if none collides) every instance position with its arc length along the spline. Teleport
  (server, `set_actor_location_and_rotation` with teleport, movement stopped, facing ACROSS the bridge): `wood` /
  `stone`: J2_Midbody's PA capsule centre 30 cm above the deck point halfway along the spline (snapped to the nearest
  tracked piece if > 300 cm away). **`stone_below`**: J2's capsule centre 6 m under that deck point (`bridge_below_depth_cm`),
  raised no higher than leaves its padded body top (highest PA capsule top above J2 = 180 cm, + BridgeTouchPadding)
  100 cm under the lowest walk collider within 12 m (`bridge_below_walk_margin_cm`, `bridge_below_search_cm`; instance
  boxes from `get_instances_overlapping_box` + the static mesh's bounding box), between 3 and 10 m deep
  (`bridge_below_min_cm`, `_max_cm`), and only where J2's padded capsule overlaps a NoCollision piece (the rock layers);
  otherwise the next candidate (up to 4), else WARN for that kind. Every frame: which tracked pieces went when **by
  this copy's own ISMs** (re-read only when an ISM's count changes) and which only went with the actor (destroyed: the
  rest is "credited at destroy"); IsCollapsingOrCollapsed / bWholeCollapse / WholeCollapseOrigin as flags.
  PASS per copy: **started = its first own removal** within 2 s of the touch (client + 1 s); all pieces gone (own or
  destroyed) by start + max(s, L - s) / CollapseSpeed + CollapseJitter + 1 s; the order from the **own removals**: the
  touch band (15 % of the length) no later (median) than either end quarter (+ 0.05 s) = `touch_first`, an end first
  = `end_first` = FAIL, spread < 0.1 s = WARN; each end quarter: server >= 90 % gone (its destroy only follows its own
  last frame, so its credited pieces count), **client: >= 1 own removal there (its front reached that end itself) and
  >= 90 % own (FAIL with a DestroyDelay > 0; with DestroyDelay 0 a WARN: the server destroys the bridge when its own
  front is through and the client is a little behind)**; **client: >= 50 % of all tracked pieces by its own collapse
  (`bridge_client_own_min_frac`), else FAIL "most pieces only went with the actor"**; flags set but no own removal:
  FAIL. IsCollapsingOrCollapsed / bWholeCollapse never true while the pieces went: FAIL. Server extras: the moved
  Burrower's tick option from the teleport for 2 s (`bridge_pose_track_s`): **never AlwaysTickPoseAndRefreshBones
  while the harness did not force it: WARN** ("the capsules used a pose the server did not refresh"; the rendered share
  is reported, a rendered mesh refreshes anyway); the bridge-check timing during the case; `stone_below`: the padded
  body clear of the walk colliders when the collapse started (else WARN "not a clean from-below touch") and
  WholeCollapseOrigin under the walk colliders (else WARN). A from-below touch that does not collapse the bridge (the
  2026-11-28 overlap-only check) is a FAIL ("no collapse"). **No rebuild**: no NEW AMyHexBridge (not there when the
  bridges part began), on either machine, with an end on one of the collapsed bridge's end EDGES (same platform + tile
  and its Location within 60 cm, `bridge_edge_tol_cm`; the same tile on another side is reported, allowed) until the
  watch ends: FAIL. Judged only when a planner batch ran after that collapse (a `Bridged ...` line read after the
  teleport; without an editor log, new server bridges after the forcing): **no batch: WARN "not exercised"**; a batch
  whose new platforms all stayed farther than 150 m (`bridge_rebuild_near_gap_cm`, centre distance minus both flat
  bounds radii) from the collapsed bridge's end platforms: WARN "not in reach". **Bridge-check cost**:
  BridgeCheckLastMs (the whole pass incl. the geometric part) sampled every second on every server Burrower and every
  frame on the moved one: mean, p95, max, BridgeCheckMaxMs, checks per second, in the summary; p95 over 2 ms
  (`bridge_check_warn_ms`): WARN; not readable: WARN.
* A build without the new properties (OrbitMode etc., `bCollapseBridgesOnTouch`, `IsCollapsingOrCollapsed`): the
  preflight lists what is missing; the dependent check is a WARN with its would-be verdict, never a crash. The preflight
  also lists the BridgeCheck* properties, the mesh's default tick option, `set_control_scheme` / `AirshipControlScheme`
  and `AMyHexPathSpawner.extend_path`.

Config keys (`orbit`, all in `BW_DEFAULTS`): `parts` (`player`, `ship`, `bridges`, in that order; leave one out to skip
it), `debug_orbit` (1; None leaves the CVar alone), `dt` (0.1 s sampling), `approach_s`, the p / r windows and
thresholds above (`capture_timeout_s`, `settle_s`, `settle_band_frac` (None = the old fixed settle), `settle_hold_s`,
`settle_max_s`, `measure_min_s`, `measure_max_s`, `full_deg`, `phase_max_s`, `radius_mean_tol`, `radius_spread_max`
(None = off), `ring_min_tiles`, `ring_pad_cm`, `ring_cover_min_deg` (0 = off), ..., `leave_speed`, `leave_s`), the ship
(`ship_use_placed`, `ship_spawn_cmd`, `ship_board_index`, `ship_board_wait_s`, `ship_capture_timeout_s`,
`ship_settle_s`, `ship_measure_s`, `ship_drive_scheme` (`GALLEON`; None keeps the ship's scheme), `ship_drives` (list of
`label`, `speed_ms`, `throttle`, `pf_throttle` (used when the scheme could not be switched), `settle_s`, `measure_s`;
[] = no drive), `ship_drive_min_progress_deg`, `ship_drive_speed_frac_min`, `ship_drive_settle_max_s`,
`ship_drive_capture_slack_s`, `ship_brake_s`, `ship_rider` false = no deck rider, `ship_exit_wait_s`,
`ship_rider_settle_s`, `ship_rider_measure_s`, `ship_rider_zone_cm`), `server_default_tick`, the bridges
(`bridge_kinds` (`wood`, `stone`, `stone_below`), `bridge_place`, `bridge_body_dz`, `bridge_snap_cm`,
`bridge_min_len_cm`, `bridge_clear_cm`, `bridge_min_jump_cm`, `bridge_front_cm`, `bridge_match_cm`, `bridge_start_s`,
`bridge_client_extra_s`, `bridge_gone_margin_s`, `bridge_observe_max_s`, `bridge_watch_s`, `bridge_end_frac`,
`bridge_touch_frac`, `bridge_end_gone_frac`, `bridge_client_own_min_frac`, `bridge_order_tol_s`,
`bridge_order_min_spread_s`, `bridge_max_read`, `bridge_edge_tol_cm`, `bridge_below_depth_cm`, `bridge_below_min_cm`,
`bridge_below_max_cm`, `bridge_below_walk_margin_cm`, `bridge_below_search_cm`, `bridge_pose_track_s`,
`bridge_rebuild` (`extend`, `fly`, None), `bridge_rebuild_fly_speed`, `bridge_rebuild_fly_max_s`,
`bridge_rebuild_extend_fallback`, `bridge_rebuild_wait_s`, `bridge_rebuild_after_s`, `bridge_rebuild_near_gap_cm`,
`bridge_check_warn_ms` (None = report only)). Shot kinds of this variant: `orbit` (straight down over the player's
latest circle centre, the whole circle in view; round the hull during the drives) and `bridge` (the bridge under test
from the side).

Property names read (Python: UE drops a bool's `b`, CamelCase -> snake_case; the C++ name is tried as well):
`orbit_mode`, `orbit_centre`, `orbit_radius`, `orbit_direction` (VisibleInstanceOnly, so `get_editor_property` reads
them on the server copy; not replicated, so the client copy is judged against the server's centre), `orbit_enabled`,
`orbit_radius_player`, `orbit_capture_margin`, `orbit_lead_angle_deg`, `orbit_speed`, `orbit_turn_speed_fraction`,
`ship_orbit_margin`, `ship_orbit_height_offset`, `ship_chase_speed`, `ship_chase_acceleration`,
`collapse_bridges_on_touch`, `bridge_check_interval`, `bridge_touch_padding`, `turn_rate`, `follow_speed`,
`catch_up_speed`, `follow_height_offset`, **`bridge_check_last_ms`, `bridge_check_max_ms`, `bridge_check_count`**
(fixed interface 2026-11-29), the mesh's `visibility_based_anim_tick_option` and `was_recently_rendered()`;
AMyHexBridge `is_collapsing_or_collapsed()`, `whole_collapse`, **`whole_collapse_origin`**, `get_ends()`,
`has_end_tile_collapsed()`, `is_bottom_bridge`, `bridge_spline`, `collapse_speed`, `collapse_jitter`, `destroy_delay`,
its ISMs' `static_mesh` (`get_bounding_box()`), `get_instances_overlapping_box()`, `get_collision_enabled()`,
`is_visible()`; AMyHexPathSpawner `get_path_spline()`, **`extend_path()`**; AAirshipPawn `get_pilot()`, `has_pilot()`,
`is_airship_dead()`, `debug_set_input()`, `debug_clear_input()`, **`set_control_scheme()`, `get_control_scheme()`**,
`hull_collision`, enum `unreal.AirshipControlScheme`. The generated stub (2026-11-22) predates the airship and the new
C++, so `stub_lint.py` cannot check those names (its only new non-local finding is `set_control_scheme`): they come from
the headers (BurrowerCharacter.h / MyHexBridge.h as of 2026-11-29, AirshipPawn.h, AirshipTypes.h). The bridge-check
timing UPROPERTYs are added by the C++ of this round: until that build they read as missing (s says so, WARN).

What changed 2026-11-29 (why the old checks could not fail, and the new measure):

| # | Old | New |
|---|---|---|
| 6 | "No rebuild for 10 s" never saw a planner batch (batches only run from RegisterPlatform; everybody held) | ExtendPath forces one; judged per end edge only after a batch; no batch = WARN "not exercised" |
| 7 | the client copy passed on the server's destroy (start from the replicated bWholeCollapse, "gone" credited at destroy) | started = its own first removal; >= 50 % own removals; own front in both end quarters; order from own removals |
| 8 | the driven ship was only a WARN (6 s at throttle 0.35, mode share) | two judged 12 s windows (Galleon SLOW 14 m/s, FULL 48 m/s) round the moving hull: band, mean, spread, height, swept, mode share = FAIL |
| 9 | only the +-25 % band | + mean d / R within 8 %, p5..p95 spread <= 0.10 (the window starts once the distance settled) |
| 10 | any rotor cut in the band from the capture on | only this Burrower's, after the settle, covering >= 180 deg |
| 11 | no touch through NoCollision pieces; bones always force-refreshed | `stone_below` through the rock layers; server copies keep the default tick option, the switch is recorded; BridgeCheck* cost |

Offline checks (no editor; fake `unreal` module, scratch only): the helpers, the adaptive settle on a simulated
straight-in entry (the old fixed 4 s settle puts the 9 s entry spiral into the window: spread 0.55 = FAIL; the new
one starts at 9.9 s: spread 0.003), p's mean / spread / ring attribution / coverage verdicts, q's drive windows (pass,
trailing Burrower = FAIL, slow ship = WARN), s's client verdicts (own collapse, popped ends with DestroyDelay 0 / 1,
no own collapse), the stone_below placement (J2 6 m under the deck in the rock, walk clearance 320 cm), the rebuild
verdicts (no batch, far, near, edge hit, same tile other side) and the whole q + s state machine; every other config
merges and orders its checks exactly as before.

Not verified (needs the editor and the new build): where `Aura.Airship.Spawn` puts the ship on StartupMap, that the
Galleon switch and DebugSetInput orders reach 14 / 48 m/s straight ahead without hitting props (a slow ship turns the
drive window into a WARN), that `Aura.Airship.Exit` leaves the character on the deck as a rider, whether there are
tiles under a 25 m ring round the hover point (else p's ring part is a WARN), where the stone walk colliders and rock
layers sit (the below case reads them; no room = WARN for that kind), that ExtendPath's new segment lands within 150 m
of the picked bridges (else "not in reach" WARN) and may start a sentinel wave there, and that the C++ of this round
switches the server mesh to AlwaysTickPoseAndRefreshBones near bridges (if it refreshes another way the WARN is
information). The batch lines are stamped with the game time of the log scan (up to ~1 s late); their order against
the touches comes from the log position, not the stamp. `bw_pie_cleanup.py` restores DebugRotorBox and Match.Enable
from `pie_restore.json` but not `Aura.Burrower.DebugOrbit` (the run's own restore does): after a crashed run type
`Aura.Burrower.DebugOrbit 0` (debug drawing only); a ship switched to Galleon goes away with PIE.

## Safety and cleanup

* Nothing is saved. In-memory only: `UBurrowerSettings` CDO (set with `PropertyAccessChangeNotifyMode.NEVER`, so no
  PostEditChange and no settings-section save), LevelEditorPlaySettings (net mode), UnrealEdEngine fixed frame rate, CVar
  `Aura.Burrower.DebugRotorBox`. All restored at the end; `pie_restore.json` lets `bw_pie_cleanup.py` restore after a crash
  of the script. The ini is changed only by `bw_ini_playmode.sh` with the editor closed.
* The level gets one `TEMP_BW_Capture` (SceneCapture2D) before Play (Python cannot spawn into a PIE world); it is removed
  when PIE has ended. Other `TEMP_` actors are listed, never touched.
* The user may press Play himself: the arm refuses if PIE already runs; the run watches the editor log for
  `Repeating last play command` (logged only by the toolbar's RepeatLastPlay, DebuggerCommands.cpp:1350; the test's own
  `editor_request_begin_play` does not log it) and for a restarted session (world real time going back). In both cases it
  finishes without stopping PIE.
* PIE ended by someone else: the run finishes (`PIE ended before the test finished`), unreached checks are `SKIP` (WARN).
* Never more than one run: arming again while a run is active prints `FAIL` and does nothing.

## When a check fails: first things to look at

* setup FAIL: only one world -> the ini / in-memory play settings did not apply (`bw_ini_playmode.sh show`, the `setup`
  data has `play_settings`); no second pawn even after the restart -> see `events` `restart_player_at_transform`.
* a FAIL with 0 Burrowers: log lines `LogBurrowerSpawn` in the report (class not set / not loading, "No Burrower spawns
  here: the GameMode is not an AMyGameMode with DA_MyEnemyCharacterClassInfo set", "run it on the server").
* c / d / f FAIL with the anim instance values moving: the Control Rig node in ABP_Burrower does not get the variables
  (pins not exposed / not bound: AnimBP task) or CR_Burrower's forwards solve misses a step. Bones missing are listed as
  `WARN ... bones missing on the mesh` when the Burrower is first seen.
* e FAIL with no rotor cut: `cut_diag` (`box_bottom_minus_tile_top` > 0 means the box stays above the tiles: lower
  `move.cut_hover_z`, check `FollowHeightOffset` on BP_Burrower); platforms not bridged yet (`bBridgesReady` gate) -> longer `warmup_s`.
* g WARN (fallback only): the gun did not hit: check `HitActor` lines, the Burrower mesh's Visibility response
  (BP_Burrower must keep the C++ collision), the aim bone. g FAIL: the GE did not apply either (ASC / attribute set).
* h FAIL bones did not move: `bUseMeshRagdollFallback` false and the rig ragdoll is not wired, or the mesh has no
  physics asset; actor moved: movement not stopped on death.
* i FAIL: `bRespawnAfterDeath` false, `bEnabled` not true at the kill (`settings_at_kill` in the data), class info missing.

## Not verified (could not be checked without running the editor)

* That `editor_request_begin_play()` picks up the in-memory net mode when the ini says otherwise (worked for the Mech
  Sentinel runs on this PC, `t_t2c_listen*.json`); the ini step makes it moot.
* That `PlayerState.get_pawn()` is set on the client for the other player's pawn (Pawn.cpp:647-665 says it is set in
  `OnRep_PlayerState`); the script also falls back to characters whose `player_state` is set.
* The camera aim reaching the Burrower's body through the 3rd-person boom (the old harness converged this way on
  sentinels); the aim bone is `J2_Midbody`. The GE fallback covers a miss.
* Vertical relation of the path spline to the tile tops: the hover point is taken from the tile instance positions
  (pillar pivot = top, hex_api.md 3), not from the spline, so this should not matter.
* That a SceneCapture2D's capture shows the debug rotor box lines (scene captures usually render line batchers).
* The HealthBar percent read (UMG ProgressBar found by walking outers); information only.
* `comp_xf` fallback (if `unreal.RelativeTransformSpace` were missing) keeps world rotations: the rotor twist would then
  be wrong. The clone's generated stub has `RelativeTransformSpace.RTS_COMPONENT`, so the fallback should never run.
