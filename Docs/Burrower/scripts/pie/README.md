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
| `bw_pie_config_orbit.json` + `bw_pie_run_orbit.py` | Variant: the Burrower circles a still player and the airship (parked, at 14 and 48 m/s, deck rider), stops when the player leaves, a bridge it touches (deck, or a stone one from below through its rock) collapses whole, no rebuild after a forced planner batch; checks p, q, r, s, t (section "Orbit variant"; q's windows open at the steady state since 2026-11-29d). Listen server + client, or solo with `BW_ORBIT_SOLO`. |
| `bw_pie_config_orbit_player.json` + `bw_pie_run_orbit_player.py` | Orbit re-run 2026-11-29b: parts player + ship (no bridges), player diagnostics and keep-alive on, MP drives with the spawned ship moved clear first; since 2026-11-29c also u (the circling Burrower's server pose, MP only) and v (a ship-borne player's new Burrower behind the ship): checks p, r, u, q, v, t (solo p, r, q, v, t); since 2026-11-29d q's windows open at the steady state (ship speed, circle height, d / R). Solo with `BW_ORBIT_SOLO`, the team-match session for t with `BW_ORBIT_MATCH` (no u / v there) (sections "Orbit variant", "Player diagnostics and keep-alive", "Match case", "Circle pose and ship spawn"). |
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
* **Re-run of the player + ship parts (2026-11-29b)**: `bw_pie_config_orbit_player.json` through
  `bw_pie_run_orbit_player.py` (run name `pie_orbit_player`; parts `player`, `ship`; player diagnostics and keep-alive on;
  the drives in MP too; since 2026-11-29c `orbit.circle_pose` and `orbit.spawn_ship` on: checks p, r, u, q, v, t, solo
  p, r, q, v, t, section "Circle pose and ship spawn"). Multiplayer: `$H/inbox.sh pie $P/bw_pie_run_orbit_player.py 120`, then `$P/bw_pie_wait.sh 3600`.
  Solo (`pie_orbit_player_solo`):
  `printf 'BW_ORBIT_SOLO = True\nexec(compile(open("%s").read(), "bw_pie_run_orbit_player.py", "exec"), globals())\n' $P/bw_pie_run_orbit_player.py > $W/Saved/Burrower/bw_orbit_player_solo.py && $H/inbox.sh pie $W/Saved/Burrower/bw_orbit_player_solo.py 120`.
  The team-match session for t (`pie_orbit_match`, solo practice, section "Match case"; u and v stay off there):
  `printf 'BW_ORBIT_MATCH = True\nexec(compile(open("%s").read(), "bw_pie_run_orbit_player.py", "exec"), globals())\n' $P/bw_pie_run_orbit_player.py > $W/Saved/Burrower/bw_orbit_match.py && $H/inbox.sh pie $W/Saved/Burrower/bw_orbit_match.py 120`.
  Run them one after the other (one run at a time); each writes
  `pie_result.json` and a copy `pie_result_<run>_<stamp>.json`.
* Results: **`bw_pie_report.py` lists only a..i** (b..i say "pending" here: not in this run). Read p..v with
  `python3 -c "import json; d=json.load(open('/mnt/new_partition/UnrealProjects/_BurrowerWork/Saved/Burrower/pie_result.json')); [print(k, c['status'], c['summary']) for k, c in d['checks'].items()]"`
  or `grep -E '(PASS|FAIL|WARN): [pqrstuv]_' $W/Saved/Burrower/pie_log.txt | tail -7`; the deaths with
  `grep -E 'died|death at|player diagnostics' $W/Saved/Burrower/pie_log.txt | tail`. Numbers per Burrower / bridge in
  `checks.<key>.data`; the bridge-check timing series in `series.bridge_check`.

Timeline (game seconds, defaults; setup and a as in the main run, o from the log):

| Phase | Players | What happens |
|---|---|---|
| `wait_pawns`, `warmup` 14 s, `spawn` | hold | As the main run: `Aura.Burrower.SpawnNow` per player, check (a) (solo: no client copy expected). The SERVER Burrowers keep their class-default `VisibilityBasedAnimTickOption` (`orbit.server_default_tick`); only the client copies get AlwaysTickPoseAndRefreshBones (`force_refresh_bones`). From the warmup to the end: player diagnostics and keep-alive (section "Player diagnostics and keep-alive"). |
| `orbit_approach` 12 s (`orbit.approach_s`) | fly the lane (900 cm/s, 5 m above the path) | Out over the hex platforms; the Burrowers chase. `Aura.Burrower.DebugOrbit 1` (server world) from here to the end of the ship part. Check e's tile tracking (now with the Burrower each cut belongs to) runs from the spawn to the end of `orbit_leave`. |
| `orbit` up to 60 s (typ. 20-30 s) | hover 140 cm above a clear tile ~6 m ahead (the cut phase's `choose_hover_points`) | Per server Burrower every 0.1 s: OrbitMode, OrbitCentre, OrbitRadius, OrbitDirection, location, velocity, its target, the server mesh's tick option and WasRecentlyRendered, and the client copy of the same player's Burrower at that frame. Window: capture (first OrbitMode 1, or 15 s); settle at least 4 s, until the distance stayed inside R x (1 -+ 0.15) for 2 s (at most 14 s after the capture: `settled` false); then measured until it swept 360 deg and >= 8 s, or 26 s. The tiles under the ring are listed at the window start. |
| `orbit_leave` 8 s | fly the lane at 2500 cm/s (`orbit.leave_speed`) | p is evaluated at 2.5 s (rotor cuts replicated), r at the end. |
| `ship_spawn` ~1-3 s | hold | A free placed AAirshipPawn, else `Aura.Airship.Spawn` in the server world (60 m ahead of and 15 m above player 0's pawn). **A spawned ship is moved clear first (`ship_clear_place`)**: its hull's world box + 3 m against WorldStatic / WorldDynamic actors (`SystemLibrary.box_overlap_actors`; the ship, its attached actors, the players and the Burrowers ignored), raised 15 m at a time (up to 90 m) until nothing overlaps, teleported there (pitch / roll 0, hull velocities 0, as the airship thread's `tship`), braked 0.3 s (the brake edge re-latches the altitude hold there), then cleared. A ship that still moves > 2 m by itself before boarding: WARN line. Then `Aura.Airship.Board 0` (player controller 0 of the server world = the host). No ship / no pilot within 3 s: q is WARN with the reason. |
| `ship_pilot` up to 55 s (typ. 20-25 s) | the pilot is no longer steered (its pawn is the ship) | Parked ship. Window for the Burrower whose TargetPlayer belongs to that player: capture (OrbitMode 2, or 25 s), settle (>= 4 s; **since 2026-11-29d at the steady state**: ship still, the Burrower at circle height, d / R settled; at most 20 s after the capture, see q), measure 10 s. Hull geometry every sample. |
| `ship_drive_slow` ~20 s, `ship_drive_fast` ~20 s (each at most capture 6 / 8 s + steady state 20 s + measure 12 s) | | The ship is switched to Galleon (`set_control_scheme(AirshipControlScheme.GALLEON)` on the server ship, else `Aura.Airship.Scheme 1`), then `DebugSetInput(0.34, 0, 0, 0)` = SLOW (14 m/s, held by the ship), then `DebugSetInput(1, ...)` = FULL (48 m/s). Each is a judged circle window round the MOVING hull's centre (settle >= 3 / 5 s, **since 2026-11-29d until the steady state**: the ship at the drive's speed and steady, the Burrower at circle height, d / R settled since then; measure 12 s). 3 s into each: under 1 m/s forward = a WARN line with the flight telemetry (`get_flight_telemetry`: shaped throttle, Galleon order, pilot, ground clearance, pilot health, dead) and a diagnosis; a shaped throttle ~0 (the order did not reach the controls) gets one retry through the console `Aura.Airship.Input <throttle> 0` (server world, every ship; `Aura.Airship.InputClear` before the brake). `orbit.ship_drive_solo_only` true skips the drives when there is a client world (said in q's summary). |
| `ship_brake` 4 s | | `DebugSetInput(0, ..., brake)`, then `DebugClearInput` and the scheme back to what it was. |
| `ship_exit` up to ~10 s, `ship_rider` up to 55 s (typ. 12 s) | the rider is not steered (no MOVE_Flying forced; a character still flying at the exit is set falling) | `Aura.Airship.Exit 0`: the pilot stands on the planks behind the wheel, walking with the ship as its base = a deck rider. **The rider window opens only once he is on the deck**: in `AAirshipPawn::GetPassengers()` (= IsPassengerCandidate; IsRiding is not exposed to Python) and based on the ship or inside the hull's box, without a break for 1 s (`ship_rider_deck_hold_s`), waited 5 s (`ship_rider_deck_wait_s`; at once if he falls 5 m under the hull); else put on the deck 1.5 m behind the wheel (a line trace on the deck component: the Mesh's physics asset when `is_deck_on_physics_asset`, else HullCollision; else the hull's local bounds top) and waited 2.5 s more; still not: q's rider is WARN 'not on deck', mode 2 never judged. Window: settle >= 3 s (since 2026-11-29d at the steady state: the braked ship still, as the pilot's), measure 8 s; q evaluated, then v, then t. |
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
* **All orbit windows (p, q, r, series) since 2026-11-29b**: OrbitRadius 0 means no target (the C++'s ResetOrbit: OrbitCentre
  is then (0, 0, 0)). Such a sample, and every one after it until the radius is back and (p, q) OrbitMode is the window's
  again and the distance re-settled (R x (1 -+ settle_band_frac) for settle_hold_s), is 'target lost': in no metric (band,
  mean, spread, swept angle per run of samples with a target, minimum scaled to the time with a target, height, centre,
  client band, ring). The spans are reported apart (`target_lost`: start, duration, last / new target, and the death on
  record that explains them, from 6 s before to 1 s after the start) with a WARN; the series column `target_lost`. A
  window whose player died (not by a Burrower) has its failures turned into a WARN carrying them ("not judged as
  asked"); a Burrower kill is p's FAIL (`BURROWER KILLED ITS PLAYER: <evidence>`; q's when the run has no player part).
* **Server tick option while circling (p, q; `orbit.tick_expect`)**: the C++ of 2026-11-29 switches the server mesh to
  AlwaysTickPoseAndRefreshBones only while a live bridge's pieces are within reach of the head (IsLiveBridgeNear:
  BridgeBodyLength x mesh scale + BridgeTouchPadding + speed x (max(BridgeCheckInterval, frame) + 0.1 s)) and for 1 s
  after, then puts back the option it had at the switch-on (and yields to anyone else's change). Per sample the head's
  distance to every live AMyHexBridge's actor bounds (all components, so the box holds GetPiecesBounds; re-listed every
  1 s, collapsing bridges left out); BridgeBodyLength is not a UPROPERTY: `tick_body_length_cm` 2140 (PA_Burrower capsules +
  rotor box; the log says 2136). 'far' = beyond reach + 10 m and nothing that close for 1.5 s: must read the class
  default (`tick_far_mismatch_max_frac` 5 %, else **FAIL**); 'near' = within reach - 3 m for 0.2 s: must read
  AlwaysTickPoseAndRefreshBones (`tick_near_mismatch_max_frac` 25 %, else WARN); in between not judged. Not judged when
  the harness forced the option (`server_default_tick` false), the class default refreshes anyway or
  bRefreshBonesOnServer is on. `tick_option` in each window's data: far / near counts and shares, the mismatch times,
  the bridges near. s keeps its own expectation (refresh within 2 s of the teleport onto the bridge, WARN otherwise) and
  now also reports `back_to_default_after_s`.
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
  Each window carries `ship_telemetry` (medians of the shaped throttle, Galleon order, speeds, pilot share, lowest
  ground clearance and pilot health); a slow-ship WARN says why (no pilot / the order did not reach the controls /
  blocked). The data has `clear_place`, `pre_board_drift_cm`, `rider_deck` (how and when he was on the deck, teleport)
  and the deaths of the ship part.
  **Window opening at the steady state (2026-11-29d, `ship_steady`, default true; the limits above are unchanged)**: each
  q window (pilot, each drive, rider; also in `bw_pie_config_orbit.json`, the same code) opens, from its `settle_s` after
  the capture, only once all of these hold at one sample: (a) **the ship's speed is steady**: the hull bounds centre's
  horizontal speed (over `ship_speed_base_s` 0.5 s) is within max(`ship_steady_speed_frac` 10 % x the case's speed,
  `ship_steady_speed_abs_ms` 1 m/s) of it (pilot and rider: 0, the parked / braked ship; drives: `speed_ms`) in every
  sample of the last `ship_steady_lookback_s` 1.5 s and varies there by at most `ship_steady_rate_ms_s` 0.5 m/s per
  second (max - min <= 0.75 m/s); (b) **the Burrower is at circle height**: |z - (hull centre z + ShipOrbitHeightOffset)|
  (the judged height) <= `ship_settle_z_tol_cm` (None = `z_tol_mean_cm`, 150 cm) for `ship_settle_z_hold_s` 1.5 s; (c)
  **d / R settled**: inside 1 -+ `ship_settle_band_frac` (0.10; None = `settle_band_frac` 0.15) for `settle_hold_s` 2 s
  counted from when (a) began (a hold under an accelerating ship does not count). The window keeps its length (pilot
  10 s, drives 12 s, rider 8 s); the phase waits longer (cap: `ship_steady_max_s` 20 s after the capture, which replaces a
  shorter `settle_max_s` / `ship_drive_settle_max_s`; `drive_max_s` and `ship_phase_max_s` 55 s still fit it). Not steady
  by then: the window opens at the cap and the case **FAILs 'never steady'** with what was missing and the numbers at the
  cap (`never_steady`: ship speed / wanted / tol / why, z - goal, d / R and how long each held); a drive whose ship stayed
  under 60 % of its speed still becomes the slow-ship WARN carrying it. Why the band is 0.10 for q: the d / R excursion
  follows the ship's run-up by ~2 s (2026-11-29 08:29: the ship at 14 m/s 1.8 s into the drive and steady by 3.3 s, d / R
  above 1.10 from 3.7 to 5.2 s, peak 1.148), so (a) + the 0.15 band would open at 5.3 s, on the tail of it (replayed: d / R
  up to 1.098 in the window, spread 0.046); with 0.10 it opens 2 s after d / R is back under 1.10 (7.3 s, spread 0.005).
  **Reported, not judged** (each window's `pre_window` and the summary line): when it opened (window s and after the
  capture), the ship's run-up (`ship`: speed at the start, first at speed, first steady, at the opening), d / R from the
  capture to the opening (`d_over_R`: peak, min, seconds above 1 + `ship_transient_dr` (1.10), first / last such
  sample) and the climb (`climb`: z - goal at the start, the capture and the opening, first at circle height, overshoot
  past the goal on the far side; a case that started at height says so with its largest |z - goal|); the pilot's also
  `ship_raised_cm` (`clear_place`). `steady_rule` holds the rule used; q's window series gets two more columns
  (`ship_speed_ms`, `z_minus_goal`).
* **(t) t_match_ship** (last check of the ship part; `orbit.match_ship` false leaves it out): Burrowers circle ships in
  team matches too (UBurrowerSettings::bTargetShipBorneDuringMatch, default true, read in
  ABurrowerCharacter::IsLivingTarget). From q's pilot window: the match running (UMyTeamLibrary.IsMatchActive at the
  boarding or at the end) and a Burrower of the pilot's player that targets his pawn (the ship he possesses) or his
  character and reaches OrbitMode 2 within the capture timeout (25 s): PASS, else FAIL (flag false: PASS when none
  circles him). The flag is read from the UBurrowerSettings CDO (the harness's settings route) and logged. A session
  without a team match: **WARN 'not exercised'** (section "Match case").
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
`ship_rider_settle_s`, `ship_rider_measure_s`, `ship_rider_zone_cm`, `ship_rider_deck_wait_s`, `ship_rider_tp_wait_s`,
`ship_rider_tp_back_cm`, `ship_rider_deck_hold_s`, `ship_drive_solo_only`, `ship_clear_place`, `ship_clear_pad_cm`,
`ship_clear_step_cm`, `ship_clear_steps`, `ship_clear_brake_s`, `ship_drive_stall_check_s`, `ship_drive_stall_ms`,
`ship_drive_console_retry`, the q window opening `ship_steady`, `ship_steady_speed_frac`, `ship_steady_speed_abs_ms`,
`ship_steady_rate_ms_s`, `ship_steady_lookback_s`, `ship_speed_base_s`, `ship_settle_z_tol_cm`, `ship_settle_z_hold_s`,
`ship_settle_band_frac`, `ship_steady_max_s`, `ship_transient_dr`), `match_ship`, `server_default_tick`, the tick expectation (`tick_expect`,
`tick_body_length_cm`, `tick_near_margin_cm`, `tick_far_margin_cm`, `tick_hold_s`, `tick_near_min_s`,
`tick_far_mismatch_max_frac`, `tick_near_mismatch_max_frac`, `tick_bridge_list_dt`), the player diagnostics and
keep-alive (`player_diag`, `player_diag_dt`, `player_diag_series_max`, `diag_log_ge`, `diag_rotor_window_s`,
`diag_rotor_pad_cm`, `diag_body_window_s`, `diag_body_pad_cm`, `diag_body_check_cm`, `diag_sentinel_radius_cm`,
`diag_fall_drop_cm`, `diag_fall_killz_margin_cm`, `diag_drop_lines_max`, `diag_log_window_s`, `keep_alive`,
`keep_alive_dt`, `keep_alive_low_frac`, `keep_alive_ge`), the bridges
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
`hull_collision`, enum `unreal.AirshipControlScheme`. 2026-11-29b adds: AAirshipPawn `get_flight_telemetry()`
(`throttle`, `throttle_order`, `steer`, `lift`, `forward_speed_ms`, `speed_ms`, `ground_clearance_m`, `hold_altitude_m`,
`pilot_health`, `health`, `has_pilot`, `is_dead`, `braking`), `get_passengers()`, `is_deck_on_physics_asset()`,
`get_pilot_seat_location()`, `mesh`, `get_attached_actors()`; the player characters' `is_dead()` (IMyCombatInterface),
`get_level()`, `vital_attributes_effect`, `last_hit_by`, `capsule_component`, `character_movement`.`movement_mode`;
`AbilitySystemLibrary.get_ability_system_component`, `get_gameplay_effect_from_active_effect_handle`,
`get_active_gameplay_effect_start_time`; the ASC's `get_gameplay_attribute_value`, `get_active_effects`,
`apply_gameplay_effect_to_self`, `make_effect_context`, `has_matching_gameplay_tag`; `MechSentinelCombatLibrary.find_sentinels_in_capsule`
(returns `(count, [MechSentinelHit])`, `impact_point`); `WorldSettings.kill_z`; `SystemLibrary.get_frame_count`,
`box_overlap_actors`, `get_component_bounds`; `MyTeamLibrary.is_match_active`, `MyGameState.get_match_phase()`; the
UBurrowerSettings CDO's `bTargetShipBorneDuringMatch` (C++ name: an unexported class). The stub was regenerated
2026-11-29 04:50 and has the airship, match and Aura classes, so `stub_lint.py` checks these (all its new findings are
the harness's own helpers and `calendar.timegm`); names passed as strings to `bw_get` / `bw_call` were checked against
the stub separately (every one exists, or is the C++ fallback of one that does). Not reachable from Python (hence the
log lines and the geometry): an instant damage effect's spec after it ran, AbilityAsync_WaitGameplayEffectApplied /
WaitAttributeChanged (BlueprintInternalUseOnly), the ASC's OnGameplayEffectAppliedDelegateToSelf and the death
delegate (native), AMyHexPlatform's activated / collapsing tiles, `IsRiding` / `IsPassengerCandidate` (no UFUNCTION),
`ABurrowerCharacter::IsLivingTarget` (static, no UFUNCTION), `AMyGameState::MatchPhase` (no CPF_Edit: neither
`set_editor_property` nor the toolset setter writes it), `BridgeBodyLength`, `AMyHexBridge::GetPiecesBounds` /
`GetLiveBridges`. The bridge-check timing UPROPERTYs are added by the C++ of this round: until that build they read as
missing (s says so, WARN).

What changed 2026-11-29 (why the old checks could not fail, and the new measure):

| # | Old | New |
|---|---|---|
| 6 | "No rebuild for 10 s" never saw a planner batch (batches only run from RegisterPlatform; everybody held) | ExtendPath forces one; judged per end edge only after a batch; no batch = WARN "not exercised" |
| 7 | the client copy passed on the server's destroy (start from the replicated bWholeCollapse, "gone" credited at destroy) | started = its own first removal; >= 50 % own removals; own front in both end quarters; order from own removals |
| 8 | the driven ship was only a WARN (6 s at throttle 0.35, mode share) | two judged 12 s windows (Galleon SLOW 14 m/s, FULL 48 m/s) round the moving hull: band, mean, spread, height, swept, mode share = FAIL |
| 9 | only the +-25 % band | + mean d / R within 8 %, p5..p95 spread <= 0.10 (the window starts once the distance settled) |
| 10 | any rotor cut in the band from the capture on | only this Burrower's, after the settle, covering >= 180 deg |
| 11 | no touch through NoCollision pieces; bones always force-refreshed | `stone_below` through the rock layers; server copies keep the default tick option, the switch is recorded; BridgeCheck* cost |

What changed 2026-11-29b (the 2026-11-29 run: the hovering player died in p, r failed with it, the MP ship never moved,
the MP deck rider was never on the deck, a_spawn failed solo):

| # | Finding | Change |
|---|---|---|
| 1 | p: the hovering player's Burrower had no target for ~5 s (PlayerRespawnGrace), then circled him 110 m away; the editor log shows the mech death FX and a new HUD (respawn) then, no damage line (LogGameplayEffects is at Display); in the ship part the host took a stream of `crew damage ... 0.8 (0.25 of 3.0)` (hull hits shared to the crew) and was respawned before Aura.Airship.Exit ("not flying") | player diagnostics in every phase, a verdict per death, a Burrower kill = p FAIL (section "Player diagnostics and keep-alive") |
| 2 | the deaths spoil p, r and q | keep-alive: Health back to MaxHealth every 1 s, drops logged first, the dead never revived |
| 3 | OrbitRadius 0 (no target) put OrbitCentre (0, 0, 0) into the metrics (d up to 145 m) | 'target lost' samples in no metric, spans reported apart, deaths explain them |
| 4 | MP: the ship flew 0.0 m/s under DebugSetInput with the host at the helm (solo 14 / 48 m/s). The airship thread drives a host-piloted ship the same way (as_60 g2_cruise: `Aura.Airship.Board 0` in the server world, `debug_set_input` on the server copy; `GatherLocalInput` puts the debug controls in place of the keys on the host). The MP ship had dropped 5.5 m and slid 3.5 m in the 0.5 s between spawn and boarding (solo: 2 cm) and was at 3.7 m/s at the boarding: pushed out of the platforms it spawned in | the spawned ship is moved clear (box overlap, raised in 15 m steps) and braked there before boarding; each drive's stall is diagnosed from the flight telemetry with one console `Aura.Airship.Input` retry; `ship_drive_solo_only` (default false) keeps the drives to the solo run if MP still fails |
| 5 | MP rider: in the hull box at the exit, then 300 m off (never on the deck) | the rider window needs 1 s as a passenger; else teleport onto the deck; else WARN 'not on deck' |
| 6 | a_spawn solo expected a client copy | no client world: none expected |
| 7 | the server mesh refreshed its bones in 70-100 % of the circle (the old C++ switched while circling) | judged: the class default far from live bridges (FAIL), refreshing near one (WARN) |
| 8 | Talal: Burrowers circle ships in matches too (bTargetShipBorneDuringMatch) | t_match_ship (section "Match case") |

Offline checks (no editor; fake `unreal` module, scratch only): the helpers, the adaptive settle on a simulated
straight-in entry (the old fixed 4 s settle puts the 9 s entry spiral into the window: spread 0.55 = FAIL; the new
one starts at 9.9 s: spread 0.003), p's mean / spread / ring attribution / coverage verdicts, q's drive windows (pass,
trailing Burrower = FAIL, slow ship = WARN), s's client verdicts (own collapse, popped ends with DestroyDelay 0 / 1,
no own collapse), the stone_below placement (J2 6 m under the deck in the rock, walk clearance 320 cm), the rebuild
verdicts (no batch, far, near, edge hit, same tile other side) and the whole q + s state machine; every other config
merges and orders its checks exactly as before. 2026-11-29b (scratch scripts, fake `unreal`): the target-lost span
bookkeeping (5 s without a target, then a new circle 110 m away: one span 13 -> 21 s, the samples before the re-settle
out), the swept angle per segment, the tick classes and verdicts on a far / near / far path (new C++ = PASS, refreshing
everywhere = FAIL, never switching near a bridge = WARN), the death verdicts (sentinel effect, fall after a rotor cut),
the log matching of a damage frame (the Health line's trailing full stop: fixed), t_match_ship (no match = WARN, match +
capture = PASS, no capture = FAIL, flag off = PASS), the deck hold (a break at the exit, then 1.4 s: window; never:
teleport at 5 s, WARN at 7.7 s), the drive stall retry and the clear placement (overlap at 0 and 15 m, clear at 30 m:
raised 30 m, pitch / roll 0); the three wrapper variants merge as described and every other config orders its checks
as before.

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
`Aura.Burrower.DebugOrbit 0` (debug drawing only); a ship switched to Galleon goes away with PIE. Not verified either
(2026-11-29b): that the moved-clear ship then drives in MP (if it still stalls, the telemetry WARN says why;
`ship_drive_solo_only` true keeps the drives solo), that the vital attributes effect refills Health to MaxHealth (a refill
that does not: one WARN, `keep_alive.not_effective`), how many log lines LogGameplayEffects at Log writes with the swarm
running, and the whole match session (practice countdown, the team ship free for `Aura.Airship.Board 0`). After a crashed
run also type `log LogGameplayEffects Display` (the run's own restore does it; `bw_pie_cleanup.py` does not).

What changed 2026-11-29d (the 2026-11-29 08:29 MP / 08:32 solo `pie_orbit_player` runs: q FAILed only on two transients
at window starts, the circling itself was fine; decision: the limits stay, each q window opens at the steady state):

| # | Finding | Change |
|---|---|---|
| 1 | pilot: height off the goal mean 162 / p95 733 cm (solo 122 / 555). The spawned ship had been raised 30 m (`clear_place`) before boarding; the window opened 4.5 s after the capture (the settle judged d / R only) while the Burrower still climbed: z - goal about -4825 cm at the boarding, about -1000 at the opening, at height after ~9 s | (b) the window waits until the Burrower held the circle height (|z - goal| <= 150 cm) for 1.5 s, and (a) the ship is still |
| 2 | drive_slow: d / R spread 0.124 (solo 0.141). The ship ran up from rest (14 m/s 1.8 s into the drive, steady by ~3.3 s) and the Burrower fell out to 1.148 R (solo 1.169), above 1.10 from 3.7 to 5.2 s (solo 3.6 to 5.4 s); the window had opened at 3.0 s | (a) the ship's speed steady at the drive's speed, (c) d / R inside 1 -+ 0.10 for 2 s counted from (a) |
| 3 | the transients showed only in the series | per case `pre_window` and a summary clause (not judged): the ship's run-up, d / R peak / min / time above 1.10, the climb (start, at height, overshoot), the ship raise |
| 4 | a ship that never reached its speed had its window judged as it came (only < 60 % made it a WARN) | not steady 20 s after the capture: FAIL 'never steady' with the numbers (inside the slow-ship WARN when that applies) |

Offline checks 2026-11-29d (scratch only, nothing of it in the repo: the real harness exec'd with `BW_NO_MAIN` and a fake
`unreal`, its `ship_window_par`, `ow_start`, `orbit_sample` and `eval_orbit_ship` fed every 1/30 s with each run's
recorded trajectories: the q windows' series (d, z - target z, mode, radius; 0.5 s, interpolated), the ship from the 1 s
samples (`R['samples']`, extrapolated past its phase at its last speed); after a series ends its last values are held,
i.e. steady circling): `ship_steady` false reproduces the runs' verdicts (MP pilot 168 / 746 cm, drive_slow spread 0.120;
solo 118 / 512, 0.137) and the original harness gives identical numbers on the same replay. With the rule the windows
open at MP pilot 10.5 s (8.9 s after the capture), drive_slow 7.3, drive_fast 8.1, rider 4.0 (were 5.9, 3.0, 5.0, 3.0);
solo 10.2, 7.5, 8.1, 4.0. Judged then (MP; solo within 0.002 / 1 cm): pilot d / R spread 0.000, height 9 / 39 cm;
drive_slow spread 0.005 (p5..p95 1.017..1.021), height 0.6 / 1.5; drive_fast spread 0.070 (was 0.075); rider 0.000:
**q PASS in both**. The drives' windows extend past the recorded data (MP drive_slow by 4.3 s, drive_fast by 3.1 s:
held values there); fed only the recorded data the drive_slow window is cut at 7.7 s (swept 96 deg < 100: the cut, not
the circle). With the 0.15 band instead of 0.10: MP drive_slow opens at 5.3 s (spread 0.046), solo 6.9 s (0.010).
Synthetic: the drives' ship at 80 % of the recorded speed: both FAIL 'never steady' at 20 s (11.2 m/s vs 14 -+ 1.4;
38.3 vs 48 -+ 4.8); at 40 %: the slow-ship WARN carrying it. Every config and the orbit wrappers' solo / match variants
merge exactly as before apart from the new `orbit` keys (11 compared); p, r, s, t, u, v are untouched (their windows
have no steady rule). `stub_lint.py`: the only new findings are the harness's own `ship_window_par` / `ship_steady_step`.

Not verified (needs the editor): the hull centre's speed at the real 0.1 s sampling (the replay had the ship every 1 s,
so its run-up is smoothed; a noisier speed delays the opening, at worst to the cap = 'never steady'); that the match
session's placed team ship stays under 1 m/s parked; that a drive run on the PointFly fallback (`pf_throttle`, the
Galleon switch failed) holds the wanted speed within 10 % (else 'never steady' instead of a judged window). The run gets
about 13 s of game time longer (pilot +4.6 s, the drives +4.3 / +3.1 s, rider +1 s).

## Player diagnostics and keep-alive (orbit variant, 2026-11-29b)

Server world, from the warmup to the end of the run (`orbit.player_diag`, `orbit.keep_alive`, both on by default for the
orbit variant; every other config never reads them).

* Per frame, per player: his character (a pilot's: his ship's `get_pilot()`), alive (`is_dead()`, else the State.Dead
  tag on his ASC), Health / MaxHealth (his ASC, UMyAttributeSet, the same attribute read as the Burrower's), the pawn
  changing or going, and the closest Burrower body capsule (J0..J4 world positions, PA_Burrower radii) for 2 s back.
* Every 0.5 s (`player_diag_dt`) a row in `series.player_diag`: t, phase, pid, pawn, alive, Health, MaxHealth, z, movement
  mode, the tile under him (platform + key: the nearest HexPillarsISM top within 1.2 hex radii), sentinels within 60 m
  (`MechSentinelCombatLibrary.find_sentinels_in_capsule`) and the nearest one, the margin to the nearest recorded rotor
  box, the body gap, the ship he pilots.
* A Health drop: `player_health_drops` (before any refill) with the evidence of that frame: the rotor boxes the harness
  recorded in the last 2 s against his capsule (`rotor`: hit = box centre within its flat half diagonal + capsule radius
  + 50 cm horizontally and its half height + capsule half height + 50 cm vertically), the body gap (`body`: contact <= 1
  m), the tile under him (still there? if not: a rotor box over it in the last 2 s = 'rotor', else check e's class of
  that removal, else 'other'; activated tiles are not readable from Python), sentinels near, his active effects (names,
  those started in the last 3 s), `last_hit_by`, the Burrowers (target, mode, radius, distance). 1.5 s later the editor
  log lines of that frame: LogGameplayEffects is set to Log for the run (put back to Display at the end) so the damage
  frame has `[ROLE_Authority] InternalUpdateNumericalAttribute Health OldValue = a NewValue = b.` and `Executed: <GE>`
  (GameplayEffect.cpp:3948 / 998), matched by frame (GFrameCounter % 1000) and the two values; also the ship's `crew damage`
  lines and the match's `fall death of` line. The source: sentinel (a MechSentinel effect), airship (the crew share of hull
  hits), gun, ... (`bw_ge_source`).
* A death (`is_dead` turns true, or the character goes / is replaced without being seen dead): `player_deaths` with
  all of the above plus the fall test (within 5 m of the world's KillZ, or down 15 m in 3 s while falling; the project's
  own fall death, AMyGameMode::UpdateFallDeaths, runs only in a team match) and a verdict (`bw_diag_verdict`):
  **burrower_rotor** (a rotor box over him, or he fell after a rotor cut the tile under him), **burrower_body** (a body
  capsule touching him), **sentinel** (a sentinel effect in the damage frame; or crew damage / no effect logged with
  sentinels near: "probable"), **fall**, **other**; a damage effect named in the log wins over the geometry when Health
  reached 0 (the Burrower C++ applies no effect to players). One log line per death (`FAIL:` level for a Burrower cause,
  else `WARN:`), one more if the log evidence changes the verdict. A Burrower cause makes p FAIL: `BURROWER KILLED ITS
  PLAYER: player <pid> (<pawn>) at g=<t> in <phase>, <cause> by <Burrower> (its own Burrower | that Burrower targets
  player <pid>): <evidence>` (q when the run has no player part). The end of the run prints the counts by cause and source
  (`player_diag_summary`).
* Keep-alive: every 1 s (`keep_alive_dt`), and at once under 50 % (`keep_alive_low_frac`), a living player below
  MaxHealth gets his pawn's VitalAttributesEffect (AMyCharPlayer: the effect a respawn refills Health and Mana with;
  `keep_alive_ge` if unreadable) applied to his own ASC at his level, after the drop is on record. A dead player is never
  revived: a death with keep-alive on whose Health did not reach 0 is recorded as a non-damage death
  (`non_damage_death`). `keep_alive` in the result: refills, the first 20 (each with the `level` used and whether he had a
  `player_state`), drops, non-damage deaths, `not_effective`, `refills_without_player_state`.
* **The level, and the 2026-11-29 match-session crash (fixed 2026-11-29c)**: the editor died with SIGSEGV in
  `AMyCharPlayer::GetLevel_Implementation` (MyPlayerState.h:54, read from a null PlayerState), called from the keep-alive's
  `get_level` on the PILOT's character: his controller possesses the ship, and APawn::UnPossessed clears the character's
  PlayerState, while every IMyPlayerInterface function of AMyCharPlayer (`get_level`, `get_xp`, `add_to_xp`,
  `add_to_level`, `get_attrib_points`, `add_to_attrib_points`, `get_spell_points`, `add_to_spell_points`, `level_up`;
  MyCharPlayer.cpp:440-495) reads `GetPlayerState<AMyPlayerState>()` without a check. A null dereference in C++ is no
  Python exception, so `bw_call`'s try/except could not catch it. Now `bw_call` never calls one of those names
  (`BW_PLAYER_STATE_FNS`) on a pawn whose `player_state` is not an AMyPlayerState (`bw_has_my_player_state`): it returns the
  default instead, and the refill uses level 1 for such a character (the vital effect sets Health = MaxHealth whatever the
  level). The non-match runs never refilled a pilot (no Health drop while piloting there), so it only showed in the match
  session (sentinel crew damage at the helm 2.5 s after boarding). The harness has no other call of those functions; the
  rest it calls on a pilot (`is_dead`: AMyCharBase's bIsDead; the ASC: the character's cached pointer) does not read the
  PlayerState.

## Match case (t_match_ship)

Talal's decision (2026-11-29): Burrowers circle ships in matches too; the C++ flag UBurrowerSettings::
bTargetShipBorneDuringMatch (default true) is read in ABurrowerCharacter::IsLivingTarget (with it off, a ship-borne
player is no target while a match runs). How a team match starts in PIE (the airship thread's as_74 / as_70_matchlib):
`Aura.Match.Enable 1` before PIE starts; AMyGameMode::InitGame reads it when the map loads, and one player is a solo
practice (countdown 5 s, then InProgress, the player aboard team 0's ship). It cannot be started inside a running
session (`Aura.Match.Start` / `Rules` / `Restart` need the match on from InitGame; `ServerTravel ?Match=1` would reload the
world under the run), the phase cannot be forced (AMyGameState::MatchPhase has no CPF_Edit) and IsLivingTarget is not
callable from Python (static, no UFUNCTION). So t needs a session of its own: `BW_ORBIT_MATCH = True` with
`bw_pie_run_orbit_player.py` (run name `pie_orbit_match`): solo (PIE_Standalone), `match_enable` 1 for the run (put back
at the end), parts `ship` only, no drives, no deck rider. The ship part then takes the free team ship (`ship_use_placed`),
`Aura.Airship.Board 0` puts the player at its helm, q's pilot window runs, and t reads the match state at the boarding,
at each capture and at the end. In every other session (match_enable 0) t is WARN 'not exercised' with that reason and
the flag value. The harness never ends the match (`Aura.Match.End` goes to Ended and reloads the map after its restart
delay, which would end the session the run watches): t is the ship part's last check and the match session has no
part after it; stopping PIE ends the match. The match override also sets `circle_pose` and `spawn_ship` false, so the
session runs q and t exactly as before (the 2026-11-29 session crashed in q's pilot window: see the keep-alive's level
above; nothing else changed for it).

## Circle pose and ship spawn (u_circle_pose, v_spawn_ship; 2026-11-29c)

Two checks of the orbit variant that a config switches on (`orbit.circle_pose`, `orbit.spawn_ship`, both false in
`BW_DEFAULTS`: every config without them merges and orders its checks exactly as before, checked offline for all eight;
`bw_pie_config_orbit_player.json` has both on). `BW_ORBIT_EXTRA` puts each right after the check it follows: u after r
(only with a client world: a solo run leaves it out and the preflight says so), v after q (t stays the ship part's last).

**Match session change 2026-11-29e**: the team ship of a running match cruises its lane by itself (6.0 m/s in the
67ba819 match run), so the pilot window there never got 'steady at 0 m/s' and opened at the 20 s cap ('never steady':
the circling itself was mode 2 for the whole window, d/R spread 0.01). `orbit.ship_steady_parked_any_speed` (default
false; true in the BW_ORBIT_MATCH override) makes a parked case accept any speed the ship holds (the rate rule only).

**u change 2026-11-29e** (after the 67ba819 MP run): the tail is no longer judged against R -+ 400 cm. The visible
body's own tail is not on the circle: the trail and the swim wave put the client copy's tail +80..+420 cm outside R too
(server vs client 49 cm median / 67 p95 in that run), so R -+ band is a WARN with the numbers, and (b) FAILs only when
the server tail is no closer to the circle than a straight body would put it, or when server vs client is beyond
300 / 600 cm. The probe ignores the other Burrowers (above).

**(u) u_circle_pose** (MP; part `player`): the C++ now refreshes the circling Burrower's server bones itself about 10
times a second (RefreshBoneTransforms once the mesh's bone revision has not moved for 0.1 s, the tick option untouched),
so its physics asset hit bodies (the turrets' Visibility traces, AAirshipTurret::TraceShotLine; the projectile and splash
tests) follow the bent body. That is only visible on a server copy nobody renders: a listen host that sees it refreshes
its bones every frame anyway (AlwaysTickPose), and the counter then stands still. So u follows the server copy of the
Burrower circling the CLIENT player (the client world's local controller's PlayerState; else the one player the host's
controller does not drive), while p's window measures (settled, not done) and it circles (OrbitMode 1 with a radius):

* every `orbit.dt` (0.1 s): `circle_pose_refresh_count`, `circle_pose_refresh_retry_count`,
  `circle_pose_refresh_stale_count` (ABurrowerCharacter UPROPERTYs of this round's C++; the Python stub predates them,
  so they are read with `bw_get` by name), the mesh's VisibilityBasedAnimTickOption and `was_recently_rendered(0.2)`. A
  sample counts when the mesh was not rendered and read its class default, which must be ALWAYS_TICK_POSE (u is
  not exercised otherwise, and also when the harness forced the option: `server_default_tick` off);
* every `u_j4_dt` (0.5 s): the tail bone `J4_Tail` (`u_tail_bone`, the harness's bone list) and its PA capsule centre
  (`land_body_spheres`: the capsule from the reference pose moved with the bone), the head bone's distance to
  OrbitCentre, the client copy's tail bone (the client copy with the same TargetPlayer; its bones are refreshed every
  frame by `force_refresh_bones`), and the hit probe: `SystemLibrary.line_trace_single` in the SERVER world on Visibility
  (`TraceTypeQuery.ECC_VISIBILITY`, the turrets' channel) from 300 cm above the tail capsule centre straight down to
  its bottom + 50 cm, the players' pawns and the other Burrowers ignored (2026-11-29e: with two players hovering close the
  two circles overlap, and 7 of 13 probes met the other Burrower's tail first). Judged through the capsule centre rather than the bone: J4_Tail's pivot
  sits at the capsule's front cap (rest x -560 vs the capsule's -1015..-555), where a vertical line only grazes it; the
  same trace through the pivot runs too and is reported (`c.through_bone_pivot_frac`, not judged).

Judged over the counted samples (pairs 0.1 s apart that both count; a render in between shows at the later end):

* (a) the count grows `u_rate_min`..`u_rate_max` (7..13) per second of game time (fixed 30 fps: one refresh per 3-4
  frames = 7.5..10 /s), and the stale counter never grows in the window (FAIL; already > 0 before it: WARN). Reported:
  the retry share (retries / refreshes), the rate while rendered or bridge-switched (should be ~0), start / end values.
* (b) the tail bone's horizontal distance to OrbitCentre within R -+ `u_tail_band_cm` (400) in all but
  `u_tail_outlier_frac` of the samples; the straight-body prediction is reported next to it (a straight body tangent to
  the circle at the head bone: hypot(head distance, rest length) - R, for the tail bone ~ +450 cm and for the tail tip
  ~ +700 cm at R 25 m); and server vs client tail bone within `u_sc_median_cm` (300) median and `u_sc_p95_cm` (600) p95.
* (c) the probe hits this Burrower's mesh (hit actor and component) in >= `u_probe_hit_frac_min` (80 %) of the samples;
  the bodies it hit and the first other hits are listed.

Less than `u_min_counted_s` (3 s) counted, fewer than `u_min_j4_samples` (4) counted tail samples, the counters
missing (an old build: "u not exercised" with the would-be verdict) or the class default not ALWAYS_TICK_POSE: WARN
'u not exercised'. The client player dying in p (not by a Burrower) turns the failures into a WARN as in p.

**(v) v_spawn_ship** (MP and solo; part `ship`, after q's rider case): the C++ now spawns the Burrower of a player a
ship carries (UAirshipSubsystem::FindShipCarrying: the helm, a gunner station, the deck) behind the SHIP (against its
velocity, its facing when slower than MinSpeedForVelocityDirection) and out past the ship circle, instead of
SpawnDistanceBehind behind the player himself (which can land inside or next to the hull). After q (its windows closed,
the debug controls cleared), phase `ship_v`:

1. `drive`: the Galleon scheme again (as the drives) and `DebugSetInput` with the throttle of `v_drive_label`
   (`drive_slow`, SLOW 14 m/s) on the server ship, which nobody pilots now (UAirshipFlightComponent: the debug controls
   fly an unpiloted server copy directly); until the ship holds >= `ship_drive_speed_frac_min` of that speed for
   `v_speed_hold_s`, at most `v_drive_wait_s` (12 s; still slow: WARN line, the cases run anyway and say so).
2. per case, `rider` (q's deck rider, `Q['rider']`): a passenger on the deck (`on_deck`) for `v_deck_hold_s`; else
   put on it once (`rider_teleport`) and waited again; never: the case is a WARN 'not on deck'. `gunner`
   (`v_gunner`, default on): `Aura.Airship.Mount <ship_board_index> <v_gunner_station>` (server world: the station on the
   nearest living ship where it is free, any distance; the airship thread's as_62 / as_75 route), seated = his attach
   parent is the ship within `v_mount_wait_s`; else the case is a WARN.
3. `kill`: `Aura.Burrower.KillAll` (no XP; in MP the other player's Burrower dies too, listed in
   `killall_also_killed`), until none of his is alive, + `v_corpse_s`.
4. `spawn`: the ship and the player at this frame (hull bounds centre and flat half diagonal from `ship_geom`, as q's
   `hull_at_board`; the hull's world transform and local box; ship velocity and facing; the player's location, velocity,
   facing, deck / attach state), then `Aura.Burrower.SpawnNow <his PlayerArray index>` and the new Burrower read in the
   same frame (a later one, e.g. from a countdown: the snapshot of the frame it shows). None within `v_spawn_wait_s`: FAIL.
5. gunner: `Aura.Airship.Dismount`; at the end the debug controls are cleared and the scheme put back (a part after
   the ship part: braked for `ship_brake_s` first).

Each spawn (`bw_spawn_ship_judge`): horizontal distance from the hull bounds centre >= max(half diagonal +
ShipOrbitMargin + OrbitCaptureMargin, SpawnDistanceBehind) - `v_dist_slack_cm` (100), the margins the new Burrower's own
(as q reads them), SpawnDistanceBehind from BurrowerSettings (~ 5056 cm for this hull: 2856 + 1500 + 800 - 100); the direction from the centre
dotted with "behind the ship" >= `v_dir_dot_min` (0.7); not inside the hull's local box grown by `v_hull_pad_cm` (300).
Reported with it: the old rule's point (the player's location + SpawnDistanceBehind behind him by his own velocity /
facing + SpawnHeightOffset; a deck rider and a seated gunner stand still, so by his facing), its distance, dot, box test
and would-be verdict, and the spawn's distance to it (`matches_old_rule` within 100 cm: the build has the old rule). A
case whose player the ship did not carry at the spawn frame is a WARN with its would-be verdict (the C++ takes the old
rule then). No deck rider after q (or `ship_rider` off): WARN 'v not exercised'.

Offline checks (scratch, fake `unreal`; nothing of it is in the repo): every config merges and orders its checks as
before (eight configs, the three orbit_player wrapper variants: MP p, r, u, q, v, t; solo p, r, q, v, t; match q, t);
the crash guard (no `get_level` call on a pawn without a PlayerState or with a PlayerState that is no AMyPlayerState,
still called with one; `is_dead` untouched); u on a simulated circle at 30 fps, rendered 30 % of the time: a bent body
with ~7.5 refreshes / s = PASS, a stale straight pose = FAIL (tail +447 cm, client gap 552 cm), probe misses / hits a
tile first = FAIL, stale growth = FAIL, 15 /s = FAIL, no counters / always rendered = WARN 'not exercised'; v's state
machine on a fake ship at 14 m/s: the new rule = PASS for rider and gunner, the old rule = FAIL (3162 cm, dot 0.32),
Mount refused / rider off the deck = WARN for that case, no rider = WARN 'not exercised', no spawn = FAIL; input cleared
and scheme back after it.

Not verified (needs the editor and this round's build): that the unpiloted ship holds SLOW under DebugSetInput with the
rider aboard (slow: WARN line, judged by its velocity / facing), that the rider stays a passenger while it accelerates
(else teleported), that `Aura.Airship.Mount 0 0` seats the listen host on the moving ship (MountGunner checks only the
station; the gunner's ClientMountChanged is local for the host), that the host's view leaves the client's Burrower
unrendered for at least 3 s of p's window (2026-11-29 run: its server mesh was rendered 41 % of the window; less than
3 s counted = WARN 'not exercised'), that the circling refresh lands at 3-4 frames (float accumulation of 1/30 s against
0.1 s: 10 or 7.5 a second; both inside 7..13, 7.5 is near the bottom), that the Visibility trace reaches the PA bodies a
frame behind at most (a kinematic body takes its new pose on the physics step; at 1400 cm/s that is ~47 cm along the
capsule's 290 cm core), and the C++ counters' exact semantics (read as cumulative counts).

## Safety and cleanup

* Nothing is saved. In-memory only: `UBurrowerSettings` CDO (set with `PropertyAccessChangeNotifyMode.NEVER`, so no
  PostEditChange and no settings-section save), LevelEditorPlaySettings (net mode), UnrealEdEngine fixed frame rate, CVar
  `Aura.Burrower.DebugRotorBox` (and `Aura.Match.Enable`, `Aura.Burrower.DebugOrbit`, the LogGameplayEffects verbosity in
  the orbit variant; a spawned airship's debug input and control scheme). All restored at the end; `pie_restore.json` lets `bw_pie_cleanup.py` restore after a crash
  of the script. The ini is changed only by `bw_ini_playmode.sh` with the editor closed.
* v (2026-11-29c) acts only inside the PIE world: KillAll / SpawnNow, a gunner station (`Aura.Airship.Mount`, left with
  `Aura.Airship.Dismount` at the end of the case or of v), the ship's debug controls and scheme (cleared and put back by
  v_done, and by the end-of-run restore when the run stops inside v). A run that crashes inside v leaves only things that
  go away with PIE.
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
