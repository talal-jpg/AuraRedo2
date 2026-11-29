# bw_pie_test.py - Burrower PIE test for Docs/Burrower/EDITOR_SESSION.md step 8 (listen server + 1 client, StartupMap).
#
# Run it through the clone editor's inbox:  Docs/Burrower/scripts/harness/inbox.sh pie <this file> 120
# It checks the setup, places one TEMP_BW_Capture actor in the editor level, lowers the Burrower settings in memory,
# starts PIE and registers a Slate post-tick state machine, then returns at once (the world does not tick while an
# inbox script runs). Everything after that happens frame by frame in BwRun.tick(). Results:
#   <out_dir>/pie_result.json  (checks a..i, the variants' j..n, o, with numbers, PASS/FAIL, events, errors; "done": true at the end)
#   <out_dir>/pie_log.txt      (one line per event / check, lines start with PASS:/FAIL:/WARN:/INFO:)
#   <out_dir>/pie_shots/<run_name>/*.png  (scene captures), <out_dir>/xgrab/*.req (X window grab requests)
# Read the result with bw_pie_report.py (plain python3, or through the inbox).
#
# Globals read before exec (all optional): BW_CONFIG (config JSON path), BW_PREFLIGHT_ONLY (True: checks only, no
# PIE, nothing changed), BW_NO_MAIN (True: only define the functions, for offline tests).
#
# Nothing is saved: no asset, no level, no config. In-memory changes (UBurrowerSettings CDO, LevelEditorPlaySettings,
# UnrealEdEngine fixed frame rate, CVars Aura.Burrower.DebugRotorBox and Aura.Match.Enable, 0 for the run so StartupMap
# plays the race without the airship team match) are restored when the run ends; the originals are
# also written to <out_dir>/pie_restore.json for bw_pie_cleanup.py. The TEMP_BW_ actor is removed after PIE ends.
#
# Engine facts this relies on (checked in UE 5.8 source / the clone's generated Python stub, see README.md):
#  * SystemLibrary.execute_console_command(world, cmd) runs cmd through IConsoleManager with that world
#    (KismetSystemLibrary.cpp:571-591), so Aura.Burrower.SpawnNow/KillAll (FAutoConsoleCommandWithWorld*) act on the
#    server world when it is passed.
#  * LevelEditorSubsystem.editor_request_begin_play() calls RequestPlaySession with the CDO play settings
#    (LevelEditorSubsystem.cpp:265-278); PlayNumberOfClients=2 + PIE_ListenServer = 1 listen server + 1 client
#    (PlayLevel.cpp:2887-2918).
#  * The user's own Play button goes through RepeatLastPlay, which logs "Repeating last play command"
#    (DebuggerCommands.cpp:1350); our start does not, so that line in the log means the user pressed Play.
#  * get/set_editor_property need CPF_Edit or BlueprintVisible (PropertyAccessUtil.cpp:425, 723); unexported classes
#    (UBurrowerSettings, LevelEditorPlaySettings) are reached with their C++ property names.
#  * A Python property name that the class does not map falls through as the C++ name (PyWrapperObject.cpp:1223-1240),
#    so 'FollowYawDeg1' works as a fallback for 'follow_yaw_deg1'. UE snake-cases a trailing digit onto the word before
#    it (CamelCaseBreakIterator.cpp:125-133: "Deg1" stays one part), e.g. Vector4.normal3, capture_component2d.
#
# Turn / death-momentum variant (bw_pie_config_turns.json, all switches off by default, so other configs run unchanged):
#  move.weave_*: the players' lane side offset and height oscillate during follow; record_head_path: J0..J4, mesh
#  transform and the anim instance path-follow / death values of every Burrower every sample on both machines
#  (<out_dir>/pie_headpath_<run>.json); kill_during_follow: KillAll at the end of follow at speed, no cut/damage phases.
#  Extra checks: j_climb_dive, k_yaw_turn, l_death_momentum, m_stable (README.md "Turns variant"), n_death_landing
#  (landing_check, on with kill_during_follow: corpses that start over intact hex tiles must come to rest on them).
#  o_no_attach_warning runs in every config (the editor log since arming has no "cannot attach" line for BP_Burrower).
#  Sign facts used (UE 5.8): FQuat(+Z, +a) turns +X toward +Y, FQuat(+Y, +a) turns +X toward -Z; FRotator pitch +p is
#  FQuat(+Y, -p) (UnrealMath.cpp:532-535), so a nose-up pitch rate is a NEGATIVE angular velocity about the actor's
#  right (+Y) axis; Chaos integrates q += 0.5 (w, 0) q dt (ChaosCore Rotation.cpp:158-162), the same convention.
#
# Orbit variant (bw_pie_config_orbit.json + bw_pie_run_orbit.py, orbit.enabled; off by default, so every other config runs
# unchanged): after a_spawn, orbit.parts 'player' (lane approach, hover still: p_orbit_player; fly off fast:
# r_orbit_leave), 'ship' (an AAirshipPawn from Aura.Airship.Spawn boarded with Aura.Airship.Board, parked, driven,
# braked, left with Aura.Airship.Exit: q_orbit_ship), 'bridges' (a server Burrower teleported across a wooden and a stone
# AMyHexBridge: s_bridge_collapse). Reads the server Burrower's OrbitMode / OrbitCentre / OrbitRadius / OrbitDirection
# (fixed interface 2026-11-28); a build without them gives WARN, never a crash. README.md "Orbit variant".
# 2026-11-29 (checks that can fail): circle windows start once the distance has settled and judge mean d/R and its
# p5..p95 spread; the ring counts only this Burrower's cuts after the settle, with >= 180 deg coverage; the driven ship
# is two judged windows (Galleon SLOW ~14 m/s and FULL ~48 m/s, band vs the moving hull); the client bridge copy is
# judged on its own ISM removals (not the server's destroy); a stone bridge touched from below through the rock layers;
# a forced planner batch (ExtendPath) for the no-rebuild check, judged per end edge (no batch: WARN "not exercised");
# server Burrowers keep their class-default VisibilityBasedAnimTickOption (the harness forces it on the client copies
# only) and the run records whether the C++ switches it near bridges (judged while circling since 2026-11-29b: the
# switch is on only near a live bridge); BridgeCheckLastMs / MaxMs / Count.
# BW_CONFIG_OVERRIDE (optional global, popped): a dict merged over the config (the orbit wrapper's solo run).
# 2026-11-29b (the hovering player died in p): player diagnostics in every orbit phase (server world, per frame + every
# 0.5 s: pawn, alive, Health, z, tile under him, rotor boxes / Burrower bones near him, sentinels near him, active
# effects, the LogGameplayEffects "Executed:" / Health lines of the damage frame) -> R['player_deaths'] with a verdict
# (burrower_rotor / burrower_body / sentinel / fall / other; a Burrower kill makes p FAIL); keep-alive (orbit.keep_alive:
# the pawn's VitalAttributesEffect every 1 s, drops logged first, the dead never revived); OrbitRadius 0 = no target:
# OrbitCentre is None in every orbit metric, 'target lost' spans reported apart; orbit.ship_drive_solo_only; a spawned
# ship is moved clear of the level before boarding (ship_clear_place) and a stalled drive is diagnosed from the flight
# telemetry (one console Aura.Airship.Input retry); the deck rider must stay a passenger of the ship for 1 s (else
# teleported onto the deck, else WARN 'not on deck'); a_spawn without a client world expects no client copy; the server
# tick option while circling is judged against the 2026-11-29 C++ (class default far from live bridges, refreshing near
# one: orbit.tick_expect); t_match_ship (last check of the ship part: Burrowers circle ships in team matches too,
# UBurrowerSettings::bTargetShipBorneDuringMatch; needs a session started with the match on, else WARN). README.md
# "Orbit variant", "Player diagnostics and keep-alive", "Match case".
# 2026-11-29c: the keep-alive crashed the match session's editor (SIGSEGV in AMyCharPlayer::GetLevel_Implementation: the
# pilot's controller possesses the ship, so his character has no PlayerState and every IMyPlayerInterface getter
# dereferences null): bw_call never calls a PlayerState-backed function (BW_PLAYER_STATE_FNS) on a pawn without an
# AMyPlayerState, the refill then uses level 1. Two checks, off by default (orbit.circle_pose, orbit.spawn_ship):
# u_circle_pose (MP, part 'player': the server refreshes the circling Burrower's bones ~10 a second so its physics asset
# hit bodies follow the bend: counters, tail bone vs the circle and vs the client copy, a Visibility trace probe) and
# v_spawn_ship (part 'ship': a ship-borne player's new Burrower spawns behind the SHIP, out past its circle; as a deck
# rider and as a gunner on the moving ship). README.md "Circle pose and ship spawn".
# 2026-11-29d: q's windows (pilot, drives, rider) open at the steady state (orbit.ship_steady): the ship's speed steady
# at the case's speed, the Burrower at circle height, d / R settled since the ship is steady; else 'never steady' (FAIL)
# at the cap; the transient before each window is reported, not judged. README.md "Orbit variant" (q).
import json, os, time, math, traceback, glob, shutil, re, calendar

BW_SCRIPT_VERSION = 'bw_pie_test 2026-11-29d'
BW_DEFAULT_CONFIG = '/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/pie/bw_pie_config.json'

# Defaults; the config JSON is merged over this (so it may be partial). README.md documents every key.
BW_DEFAULTS = {
    'run_name': 'pie_main',
    'map': '/Game/Maps/StartupMap',
    'expected_project_dir_contains': '_BurrowerWork',
    'out_dir': '/mnt/new_partition/UnrealProjects/_BurrowerWork/Saved/Burrower',
    'rig_info_json': '/mnt/new_partition/UnrealProjects/_BurrowerWork/SourceArt/Burrower/Burrower_rig_info.json',
    'player_bp_class': '/Game/Level/MechChar/BP_MyCharMech.BP_MyCharMech_C',
    'play': {'net_mode': 'PIE_ListenServer', 'num_clients': 2, 'run_under_one_process': True, 'force_in_memory': True},
    'fixed_frame_rate': 30.0,
    'match_enable': 0,               # CVar Aura.Match.Enable for the run (0: no team match on StartupMap); None = leave it
    'settings': {'bEnabled': False, 'FirstSpawnDelay': 4.0, 'SpawnInterval': 8.0,
                 'burrower_class_if_unset': '/Game/Assets/Enemies/Burrower/BP_Burrower.BP_Burrower_C',
                 'allow_map_if_filtered': True},
    'spawn_mode': 'spawnnow',
    'spawn_indices': 'all',
    'enable_before_kill': True,
    'debug_rotor_box': True,
    'force_refresh_bones': True,
    # turns variant switches (off: the run is exactly the old one)
    'record_head_path': False,
    'kill_during_follow': False,
    'landing_check': None,           # n_death_landing; None = on with kill_during_follow (needs timeline.ragdoll_s >= ~5)
    'timeline': {'pie_start_timeout_wall_s': 180.0, 'pawn_timeout_s': 40.0, 'restart_missing_pawn_after_s': 3.0,
                 'warmup_s': 14.0, 'replication_wait_s': 1.5, 'auto_spawn_timeout_s': 20.0, 'follow_s': 16.0,
                 'cut_s': 12.0, 'damage_s': 8.0, 'ragdoll_s': 4.0, 'respawn_margin_s': 6.0,
                 'respawned_extra_s': 2.5, 'max_game_s': 300.0, 'max_wall_s': 2700.0, 'post_end_wall_s': 120.0},
    'move': {'speed': 900.0, 'follow_z': 500.0, 'ahead': 2500.0, 'cut_hover_z': 140.0, 'cut_ahead': 600.0,
             'braking_flying': 2000.0, 'hold_radius': 15.0, 'clear_radius': 120.0, 'lane_pitch': -12.0,
             'weave_z_amp': 0.0, 'weave_z_period': 6.0, 'weave_y_amp': 0.0, 'weave_y_period': 9.0,
             'weave_z_floor': 500.0, 'weave_gain': 1.5, 'weave_max_speed': 0.0},
    'sampling': {'dist_dt': 0.5, 'pose_dt': 0.1, 'tile_dt': 0.5, 'health_dt': 0.25, 'summary_dt': 1.0,
                 'ragdoll_dt': 0.2, 'rotor_window_start': 6.0, 'rotor_window_s': 2.0, 'tile_track_radius': 6000.0,
                 'log_scan_wall_s': 2.0, 'write_wall_s': 1.0,
                 'path_dt': 0.05, 'path_eval_dt': 0.1, 'rate_window_s': 0.3, 'kill_track_s': 2.5, 'weave_diag_dt': 0.5,
                 'landing_dt': 0.0, 'landing_series_dt': 0.25, 'landing_snap_radius_cm': 6000.0},
    'thresholds': {'spawn_dist_tol_frac': 0.1, 'spawn_z_tol_cm': 80.0, 'spawn_behind_dot_min': 0.9,
                   'client_pos_tol_cm': 400.0, 'follow_end_max_cm': 2500.0, 'follow_bound_extra_cm': 600.0,
                   'follow_min_travel_cm': 1000.0, 'wave_min_p2p_cm': 15.0, 'wave_min_crossings': 2,
                   'rotor_min_turn_deg': 90.0, 'rotor_loc_tol_cm': 3.0, 'rotor_axis_tol_deg': 3.0,
                   'rotor_alias_deg_per_sample': 150.0, 'pipe_anchor_tol_cm': 5.0, 'pipe_mid_min_std_cm': 0.5,
                   'tile_cut_extra_cm': 100.0, 'tiles_min_cut': 1, 'health_min_drop': 0.5,
                   'ragdoll_min_bone_move_cm': 30.0, 'ragdoll_max_actor_move_cm': 50.0, 'dead_wait_server_s': 1.0,
                   'dead_wait_client_s': 2.5, 'respawn_tol_early_s': 0.5, 'respawn_tol_late_s': 2.5,
                   # j / k (path follow)
                   'j_pitch_rate_min': 8.0, 'k_yaw_rate_min': 10.0, 'path_ratio_max': 0.6, 'path_ratio_metric': 'signed',
                   'path_min_rigid_cm': 25.0, 'path_min_samples': 10, 'path_trail_margin_cm': 200.0,
                   'follow_min_deg': 0.5, 'follow_sign_min_deg': 2.0, 'follow_sign_agree_min': 0.7,
                   # l (death momentum)
                   'death_window_s': 1.0, 'death_pre_window_s': 0.3, 'death_carry_frac': 0.5, 'death_min_speed': 300.0,
                   'death_carry_frac_ground': 0.35, 'death_ground_drop_cm': 150.0,
                   'death_vel_tol_frac': 0.25, 'death_ang_min_deg_s': 1.0, 'death_heading_min_deg': 3.0,
                   # m (stability)
                   'stable_max_bone_speed': 6000.0, 'stable_skip_first_s': 0.5, 'stable_sc_max_diff_deg': 3.0,
                   'stable_sc_max_lag_s': 0.3,
                   # n (death landing)
                   'landing_after_s': 4.0, 'landing_rest_tol_cm': 30.0, 'landing_tunnel_tol_cm': 50.0,
                   'landing_ceiling_margin_cm': 100.0},
    'damage': {'fire_roles': ['server'], 'aim_bone': 'J2_Midbody', 'input_action': '/Game/Level/PlayerInput/IA_LMB',
               'stop_after_drop': 3.0, 'fallback_ge': '/Game/Level/GAS/GameplayEffects/GE_GunShootDamage.GE_GunShootDamage_C',
               'fallback_damage': 5.0, 'set_by_caller_tag': 'SetDamageByCaller', 'fallback_wait_s': 2.0},
    'bones': {'body': ['J0_Head', 'J1_Forequarters', 'J2_Midbody', 'J3_Hindbody', 'J4_Tail'], 'rotor': 'Rotor',
              'pipe_anchor': 'J1_Forequarters', 'rotor_rest_cm': [977.9, 0.0, 180.5], 'j1_rest_cm': [660.0, 0.0, 193.0],
              # PA_Burrower capsules (bw_03_physics_asset.py BODIES): component-space centre x, y, z, radius, core length
              # along component X, all cm; check n measures each body's lowest point with them
              'capsules': {'J0_Head': [830.0, 0.0, 187.0, 160.0, 40.0], 'J1_Forequarters': [460.0, 0.0, 195.0, 185.0, 30.0],
                           'J2_Midbody': [0.0, 0.0, 200.0, 175.0, 170.0], 'J3_Hindbody': [-410.0, 0.0, 210.0, 125.0, 50.0],
                           'J4_Tail': [-785.0, 0.0, 205.0, 85.0, 290.0]}},
    'shots': {'enabled': True, 'xgrab': True, 'width': 1280, 'height': 720, 'max_captures': 48, 'look_lead_s': 1.0,
              'plan': [
                  {'phase': 'spawn', 'at': 1.0, 'label': 'a_spawn', 'kinds': ['side', 'player']},
                  {'phase': 'follow', 'at': 7.0, 'label': 'd_rotor', 'kinds': ['rotor']},
                  {'phase': 'follow', 'at': 10.0, 'label': 'bcf_follow', 'kinds': ['side', 'player']},
                  {'phase': 'cut', 'at': 6.0, 'label': 'e_cut', 'kinds': ['top', 'player']},
                  {'phase': 'cut', 'at': 11.0, 'label': 'e_cut_end', 'kinds': ['top']},
                  {'phase': 'damage', 'at': 4.0, 'label': 'g_damage', 'kinds': ['player', 'side']},
                  {'phase': 'kill', 'at': 1.5, 'label': 'h_ragdoll', 'kinds': ['side', 'player']},
                  {'phase': 'kill', 'at': 3.5, 'label': 'h_ragdoll2', 'kinds': ['side']},
                  {'phase': 'respawned', 'at': 1.5, 'label': 'i_respawn', 'kinds': ['side', 'player']}]},
    # orbit / ship / bridge variant (bw_pie_config_orbit.json, README "Orbit variant"). enabled False: the run is exactly
    # the old one (none of these keys is read).
    'orbit': {'enabled': False, 'parts': ['player', 'ship', 'bridges'], 'debug_orbit': 1, 'dt': 0.1, 'approach_s': 12.0,
              # p: players hover still over a tile; r: they fly off along the lane
              'capture_timeout_s': 15.0, 'settle_s': 4.0, 'measure_min_s': 8.0, 'measure_max_s': 26.0, 'full_deg': 360.0,
              'phase_max_s': 60.0, 'min_progress_deg': 300.0, 'band_frac': 0.25, 'band_outlier_frac': 0.05,
              'mode_frac_min': 0.9, 'radius_tol_frac': 0.05, 'z_tol_mean_cm': 150.0, 'z_tol_p95_cm': 300.0,
              'centre_tol_cm': 400.0, 'client_band_frac_min': 0.9, 'ring_min_tiles': 1, 'ring_pad_cm': 250.0,
              'leave_speed': 2500.0, 'leave_s': 8.0, 'leave_max_s': 5.0, 'chase_cos_min': 0.5, 'chase_speed_frac': 0.7,
              # every circle window (p, q): measured from settle_s after the capture once the distance stayed inside
              # R x (1 -+ settle_band_frac) for settle_hold_s (at the latest settle_max_s after the capture: 'settled'
              # false); judged: |mean(d) / R - 1| <= radius_mean_tol, p95 - p5 of d / R <= radius_spread_max
              'settle_band_frac': 0.15, 'settle_hold_s': 2.0, 'settle_max_s': 14.0,
              'radius_mean_tol': 0.08, 'radius_spread_max': 0.10,
              # p's ring: only this Burrower's cuts after the settle, covering >= ring_cover_min_deg round the centre
              'ring_cover_min_deg': 180.0,
              # q: an airship (placed, else ship_spawn_cmd) boarded by ship_board_index, parked, driven, braked, left
              'ship_use_placed': True, 'ship_spawn_cmd': 'Aura.Airship.Spawn', 'ship_board_index': 0, 'ship_board_wait_s': 3.0,
              'ship_capture_timeout_s': 25.0, 'ship_settle_s': 4.0, 'ship_measure_s': 10.0, 'ship_min_progress_deg': 90.0,
              'ship_centre_tol_cm': 500.0, 'ship_radius_tol_frac': 0.15, 'ship_phase_max_s': 55.0,
              # the drives: judged circle windows round the moving hull (DebugSetInput; Galleon holds the ordered speed:
              # throttle 0.34 = SLOW 14 m/s, 1 = FULL 48 m/s; pf_throttle if the scheme cannot be switched). A drive whose
              # ship stays under ship_drive_speed_frac_min x speed_ms is a WARN with its would-be verdict.
              'ship_drive_scheme': 'GALLEON',
              'ship_drives': [{'label': 'drive_slow', 'speed_ms': 14.0, 'throttle': 0.34, 'pf_throttle': 0.3, 'settle_s': 3.0, 'measure_s': 12.0},
                              {'label': 'drive_fast', 'speed_ms': 48.0, 'throttle': 1.0, 'pf_throttle': 1.0, 'settle_s': 5.0, 'measure_s': 12.0}],
              'ship_drive_min_progress_deg': 100.0, 'ship_drive_speed_frac_min': 0.6, 'ship_drive_settle_max_s': 10.0,
              'ship_drive_capture_slack_s': 3.0, 'ship_brake_s': 4.0,
              'ship_rider': True, 'ship_exit_wait_s': 4.0, 'ship_rider_settle_s': 3.0, 'ship_rider_measure_s': 8.0,
              'ship_rider_zone_cm': 400.0,
              # the rider window opens only once the character is a passenger of the ship (AAirshipPawn::GetPassengers =
              # IsPassengerCandidate) inside its hull box: waited for ship_rider_deck_wait_s, then the character is put on
              # the deck behind the wheel (deck trace) and waited for ship_rider_tp_wait_s; never: rider WARN 'not on deck'
              'ship_rider_deck_wait_s': 5.0, 'ship_rider_tp_wait_s': 2.5, 'ship_rider_tp_back_cm': 150.0,
              # ... and it must stay a passenger that long without a break (at Aura.Airship.Exit an airborne character is
              # one for a frame: the 2026-11-29 MP rider drifted 300 m off)
              'ship_rider_deck_hold_s': 1.0,
              # True: the drives run only without a client world (solo); a multiplayer run skips them (said in q's summary)
              'ship_drive_solo_only': False,
              # A ship from ship_spawn_cmd is put where its hull's world box (+ pad) overlaps no WorldStatic / WorldDynamic
              # actor (other than itself, the players, the Burrowers), raised in ship_clear_step_cm steps up to
              # ship_clear_steps times, pitch / roll 0, velocities 0, then braked for ship_clear_brake_s (the brake edge
              # re-latches the altitude hold there) before boarding. 2026-11-29 MP: the spawned hull dropped 5.5 m and slid
              # 3.5 m in 0.5 s (pushed out of the platforms) and never moved under DebugSetInput.
              'ship_clear_place': True, 'ship_clear_pad_cm': 300.0, 'ship_clear_step_cm': 1500.0, 'ship_clear_steps': 6,
              'ship_clear_brake_s': 0.3,
              # each drive: ship_drive_stall_check_s in, a forward speed under ship_drive_stall_ms is logged with the flight
              # telemetry; when the shaped throttle is ~0 (the order did not reach the controls) the same order goes once more
              # through the console Aura.Airship.Input (the airship thread's as_74 route) when ship_drive_console_retry
              'ship_drive_stall_check_s': 3.0, 'ship_drive_stall_ms': 1.0, 'ship_drive_console_retry': True,
              # q's windows open at the steady state (2026-11-29d; the 2026-11-29 08:29 / 08:32 pie_orbit_player runs, MP and solo,
              # failed q only on two transients at window starts: the climb after the ship was raised 30 m, the fall-out while
              # the ship ran up to SLOW).
              # Each q window (pilot, drives, rider) opens once, from its settle_s after the capture: (a) the ship's speed
              # is steady: the hull bounds centre's horizontal speed (over ship_speed_base_s) within
              # max(ship_steady_speed_frac x the case's speed, ship_steady_speed_abs_ms) of it (parked cases: 0) in every
              # sample of the last ship_steady_lookback_s, varying by at most ship_steady_rate_ms_s per second there
              # (max - min); (b) the Burrower at circle height: |z - (hull centre z + ShipOrbitHeightOffset)| <=
              # ship_settle_z_tol_cm (None = z_tol_mean_cm) for ship_settle_z_hold_s; (c) d / R inside
              # 1 -+ ship_settle_band_frac (None = settle_band_frac) for settle_hold_s counted from when (a) began. At the
              # latest ship_steady_max_s after the capture the window opens anyway and the case FAILs 'never steady'.
              # The window keeps its length (the phase waits longer). The transient before it (d / R peak, time above
              # 1 + ship_transient_dr, the ship's run-up, the climb) is reported, not judged. False: the old opening.
              'ship_steady': True, 'ship_steady_speed_frac': 0.10, 'ship_steady_speed_abs_ms': 1.0,
              'ship_steady_rate_ms_s': 0.5, 'ship_steady_lookback_s': 1.5, 'ship_speed_base_s': 0.5,
              'ship_settle_z_tol_cm': None, 'ship_settle_z_hold_s': 1.5, 'ship_settle_band_frac': 0.10,
              'ship_steady_max_s': 20.0, 'ship_transient_dr': 0.10,
              # parked cases: any held speed counts as steady (the match session's team ship cruises its lane on its own)
              'ship_steady_parked_any_speed': False,
              # t_match_ship (last check of the 'ship' part; False: not in the check order): needs a PIE session started
              # with the team match on (match_enable 1 at InitGame: bw_pie_run_orbit_player.py's BW_ORBIT_MATCH), else WARN
              # 'not exercised'
              'match_ship': True,
              # server tick option while circling (C++ 2026-11-29: AlwaysTickPoseAndRefreshBones only while a live bridge's
              # pieces are within reach of the head = BridgeBodyLength x mesh scale + BridgeTouchPadding + speed x
              # (max(BridgeCheckInterval, frame) + 0.1 s), and 1 s after; then the option of the switch-on back). Per p / q
              # sample the head's distance to every live AMyHexBridge's actor bounds: 'near' within reach - near margin
              # (must read AlwaysTickPoseAndRefreshBones after 0.2 s: else WARN above tick_near_mismatch_max_frac), 'far'
              # beyond reach + far margin and no bridge within reach + far margin for tick_hold_s + 0.5 s (must keep the
              # class default: else FAIL above tick_far_mismatch_max_frac); in between not judged. BridgeBodyLength is not
              # a UPROPERTY: tick_body_length_cm (PA_Burrower capsules + rotor box, ~21.4 m)
              'tick_expect': True, 'tick_body_length_cm': 2140.0, 'tick_near_margin_cm': 300.0, 'tick_far_margin_cm': 1000.0,
              'tick_hold_s': 1.0, 'tick_near_min_s': 0.2, 'tick_far_mismatch_max_frac': 0.05, 'tick_near_mismatch_max_frac': 0.25,
              'tick_bridge_list_dt': 1.0,
              # ---- player diagnostics + keep-alive (2026-11-29b; every orbit phase, server world)
              # player_diag: per frame alive / Health / pawn change, every player_diag_dt a full sample (tile under him,
              # rotor boxes and Burrower bones near him, sentinels within diag_sentinel_radius_cm); a death or a Health drop
              # gets the evidence of that frame and the LogGameplayEffects lines of it (diag_log_ge: 'log LogGameplayEffects
              # Log' for the run, put back to Display at the end) -> R['player_deaths'], R['player_health_drops']
              'player_diag': True, 'player_diag_dt': 0.5, 'player_diag_series_max': 1500, 'diag_log_ge': True,
              'diag_rotor_window_s': 2.0, 'diag_rotor_pad_cm': 50.0, 'diag_body_window_s': 2.0, 'diag_body_pad_cm': 100.0,
              'diag_body_check_cm': 2400.0, 'diag_sentinel_radius_cm': 6000.0, 'diag_fall_drop_cm': 1500.0,
              'diag_fall_killz_margin_cm': 500.0, 'diag_drop_lines_max': 80, 'diag_log_window_s': 3.0,
              # keep_alive: every keep_alive_dt (and at once below keep_alive_low_frac x MaxHealth) a living player's
              # Health goes back to MaxHealth: his pawn's VitalAttributesEffect (keep_alive_ge if unreadable) applied to his
              # ASC on the server, after the drop was logged; a dead player is never revived
              'keep_alive': True, 'keep_alive_dt': 1.0, 'keep_alive_low_frac': 0.5,
              'keep_alive_ge': '/Game/Level/GAS/GameplayEffects/AttributeEffects/BP_VitalAttributesEffect.BP_VitalAttributesEffect_C',
              # server Burrowers keep their class-default VisibilityBasedAnimTickOption (force_refresh_bones only on the
              # client copies): the bridge touch then uses the server's own pose, as in the game, and the C++ switch is
              # judged (tick_expect: default while circling far from live bridges, refreshing near one)
              'server_default_tick': True,
              # s: a server Burrower teleported onto one bridge of each kind ('stone_below': under a stone deck, through
              # its NoCollision rock layers, bridge_below_* deep, clear of the walk colliders)
              'bridge_kinds': ['wood', 'stone', 'stone_below'], 'bridge_place': 'across', 'bridge_body_dz': 30.0, 'bridge_snap_cm': 300.0,
              'bridge_min_len_cm': 600.0, 'bridge_clear_cm': 6000.0, 'bridge_min_jump_cm': 2500.0, 'bridge_match_cm': 300.0,
              'bridge_start_s': 2.0, 'bridge_client_extra_s': 1.0, 'bridge_gone_margin_s': 1.0, 'bridge_observe_max_s': 8.0,
              'bridge_watch_s': 10.0, 'bridge_end_frac': 0.25, 'bridge_touch_frac': 0.15, 'bridge_end_gone_frac': 0.9,
              'bridge_order_tol_s': 0.05, 'bridge_order_min_spread_s': 0.1, 'bridge_max_read': 6000,
              'bridge_front_cm': 30000.0, 'bridge_client_own_min_frac': 0.5, 'bridge_edge_tol_cm': 60.0,
              'bridge_below_depth_cm': 600.0, 'bridge_below_min_cm': 300.0, 'bridge_below_max_cm': 1000.0,
              'bridge_below_walk_margin_cm': 100.0, 'bridge_below_search_cm': 1200.0, 'bridge_pose_track_s': 2.0,
              # the no-rebuild check needs a planner batch after the collapse: 'extend' = AMyHexPathSpawner::ExtendPath on
              # the lane whose end is nearest the tested bridges, 'fly' = the steered players fly their lane until a path
              # grows (then ExtendPath if bridge_rebuild_extend_fallback), None = no forcing (WARN "not exercised")
              'bridge_rebuild': 'extend', 'bridge_rebuild_fly_speed': 2500.0, 'bridge_rebuild_fly_max_s': 15.0,
              'bridge_rebuild_extend_fallback': True, 'bridge_rebuild_wait_s': 25.0, 'bridge_rebuild_after_s': 3.0,
              'bridge_rebuild_near_gap_cm': 15000.0,
              # BridgeCheckLastMs (whole bridge pass incl. the geometric part): WARN above this p95 (None: report only)
              'bridge_check_warn_ms': 2.0,
              # ---- u_circle_pose (2026-11-29c; circle_pose False: not in the check order; MP only, after r): while p's
              # window measures, the server copy of the Burrower circling the CLIENT player (out of the listen host's
              # view) is sampled every orbit.dt (its circle_pose_refresh_* counters, tick option, rendered flag) and every
              # u_j4_dt (its tail bone, the client copy's, a Visibility trace down through the tail's PA capsule). Only
              # samples where the server mesh was not rendered and read its class default ALWAYS_TICK_POSE count.
              # (a) refreshes per game second within u_rate_min..u_rate_max, the stale counter never grows; (b) the tail
              # bone's horizontal distance to OrbitCentre within R -+ u_tail_band_cm (except u_tail_outlier_frac), server
              # vs client tail within u_sc_median_cm (median) / u_sc_p95_cm (p95); (c) the probe from u_probe_up_cm above
              # the capsule centre hits the Burrower's mesh in >= u_probe_hit_frac_min of the samples. Fewer than
              # u_min_counted_s of counted counter time or u_min_j4_samples counted tail samples: WARN 'not exercised'.
              'circle_pose': False, 'u_tail_bone': 'J4_Tail', 'u_head_bone': 'J0_Head', 'u_j4_dt': 0.5,
              'u_rate_min': 7.0, 'u_rate_max': 13.0, 'u_tail_band_cm': 400.0, 'u_tail_outlier_frac': 0.05,
              'u_sc_median_cm': 300.0, 'u_sc_p95_cm': 600.0, 'u_probe_up_cm': 300.0, 'u_probe_hit_frac_min': 0.8,
              'u_min_counted_s': 3.0, 'u_min_j4_samples': 4,
              # ---- v_spawn_ship (2026-11-29c; spawn_ship False: not in the check order; after q, before t): q's deck
              # rider on the ship driven at v_drive_label's order (unpiloted: the server copy's DebugSetInput flies it),
              # then as a gunner (Aura.Airship.Mount <ship_board_index> v_gunner_station; v_gunner False: rider only).
              # Each case: KillAll, the corpse, Aura.Burrower.SpawnNow for him; the new Burrower's spawn point must lie
              # >= max(hull half diagonal + ShipOrbitMargin + OrbitCaptureMargin, SpawnDistanceBehind) - v_dist_slack_cm
              # from the hull bounds centre (horizontal), dot(direction, -ship velocity_2d, or -forward_2d when slower
              # than MinSpeedForVelocityDirection) >= v_dir_dot_min, outside the hull box + v_hull_pad_cm.
              'spawn_ship': False, 'v_drive_label': 'drive_slow', 'v_drive_wait_s': 12.0, 'v_speed_hold_s': 1.0,
              'v_deck_hold_s': 0.5, 'v_deck_wait_s': 3.0, 'v_kill_wait_s': 3.0, 'v_corpse_s': 0.5, 'v_spawn_wait_s': 2.0,
              'v_gunner': True, 'v_gunner_station': 0, 'v_mount_wait_s': 1.5, 'v_dismount_wait_s': 0.5,
              'v_dist_slack_cm': 100.0, 'v_dir_dot_min': 0.7, 'v_hull_pad_cm': 300.0},
}

BW_CHECK_ORDER = ['setup', 'a_spawn', 'b_follow', 'c_wave', 'd_rotor', 'e_tiles', 'f_pipes', 'g_damage', 'h_death',
                  'i_respawn']
BW_PATH_CHECKS = ['j_climb_dive', 'k_yaw_turn']   # with record_head_path (or kill_during_follow)
BW_DEATH_CHECKS = ['l_death_momentum']            # with kill_during_follow
BW_STABLE_CHECKS = ['m_stable']                   # with record_head_path (or kill_during_follow)
BW_LANDING_CHECKS = ['n_death_landing']           # with landing_check (default: with kill_during_follow)
BW_LOG_CHECKS = ['o_no_attach_warning']           # every config (evaluated from the editor log when the run finishes)
# UBurrowerAnimInstance properties read by the turns checks: logical key -> names tried (Python, other snake case, C++)
BW_PF_PROPS = {}
for _i in range(1, 5):
    BW_PF_PROPS['fy%d' % _i] = ['follow_yaw_deg%d' % _i, 'follow_yaw_deg_%d' % _i, 'FollowYawDeg%d' % _i]
    BW_PF_PROPS['fp%d' % _i] = ['follow_pitch_deg%d' % _i, 'follow_pitch_deg_%d' % _i, 'FollowPitchDeg%d' % _i]
del _i
BW_PF_PROPS['dv'] = ['death_velocity', 'DeathVelocity']
BW_PF_PROPS['dw'] = ['death_angular_velocity', 'DeathAngularVelocity']
# ABurrowerCharacter settings read for the report: key -> (names tried, fallback = the fixed-interface default)
BW_PF_CFG = {'strength': (['path_follow_strength', 'PathFollowStrength'], 1.0),
             'max_yaw': (['path_follow_max_yaw_deg', 'PathFollowMaxYawDeg'], 14.0),
             'max_pitch': (['path_follow_max_pitch_deg', 'PathFollowMaxPitchDeg'], 10.0),
             'spacing': (['path_follow_sample_spacing', 'PathFollowSampleSpacing'], 40.0),
             'tail_len': (['path_follow_tail_length', 'PathFollowTailLength'], 457.0),
             'interp': (['path_follow_interp_speed', 'PathFollowInterpSpeed'], 12.0),
             'inherit_vel': (['inherit_velocity_on_death', 'bInheritVelocityOnDeath'], True),
             'vel_scale': (['death_velocity_scale', 'DeathVelocityScale'], 1.0),
             'inherit_turn': (['inherit_turn_on_death', 'bInheritTurnOnDeath'], True),
             'wave_amp': (['body_wave_amplitude_deg', 'BodyWaveAmplitudeDeg'], None),
             'wave_pitch_amp': (['body_wave_pitch_amplitude_deg', 'BodyWavePitchAmplitudeDeg'], None),
             'mesh_ragdoll': (['use_mesh_ragdoll_fallback', 'bUseMeshRagdollFallback'], None)}
# Reference pose (component space) when the mesh cannot give it: J0..J4 (design facts)
BW_REST_BODY = [(1000.0, 0.0, 180.0), (660.0, 0.0, 193.0), (260.0, 0.0, 200.0), (-260.0, 0.0, 200.0), (-560.0, 0.0, 202.0)]
BW_TEMP_LABEL = 'TEMP_BW_Capture'
BW_SETTINGS_CLASS = '/Script/Aura.BurrowerSettings'
BW_SETTINGS_KEYS = ['bEnabled', 'FirstSpawnDelay', 'SpawnInterval', 'PlayerRespawnGrace', 'SpawnDistanceBehind',
                    'SpawnHeightOffset', 'MinSpeedForVelocityDirection', 'MaxAlivePerPlayer', 'bRespawnAfterDeath',
                    'DespawnDistance', 'bOnlyCombatPawns', 'PollInterval', 'AllowedMaps']
# Orbit variant (orbit.enabled): checks per part, the phases it runs, the ABurrowerCharacter properties it reads.
BW_ORBIT_CHECKS = {'player': ['p_orbit_player', 'r_orbit_leave'], 'ship': ['q_orbit_ship', 't_match_ship'], 'bridges': ['s_bridge_collapse']}
BW_ORBIT_PHASES = {'orbit_approach': 'ph_orbit_approach', 'orbit': 'ph_orbit', 'orbit_leave': 'ph_orbit_leave',
                   'ship_spawn': 'ph_ship_spawn', 'ship_pilot': 'ph_ship_pilot', 'ship_drive': 'ph_ship_drive',
                   'ship_brake': 'ph_ship_brake', 'ship_exit': 'ph_ship_exit', 'ship_rider': 'ph_ship_rider',
                   'ship_v': 'ph_ship_v',
                   'bridge_wood': 'ph_bridge', 'bridge_stone': 'ph_bridge', 'bridge_stone_below': 'ph_bridge',
                   'bridge_rebuild': 'ph_bridge_rebuild', 'bridge_watch': 'ph_bridge_watch'}
# Checks of the orbit variant that a config switches on (2026-11-29c): (check, orbit.<switch>, the check it follows,
# needs a client world). Off by default, so every config without the switch orders its checks as before.
BW_ORBIT_EXTRA = (('u_circle_pose', 'circle_pose', 'r_orbit_leave', True),
                  ('v_spawn_ship', 'spawn_ship', 'q_orbit_ship', False))
# ABurrowerCharacter circling pose refresh counters (2026-11-29c C++, server): refreshes after which the mesh's bone
# revision moved, those that needed a second RefreshBoneTransforms, those whose revision stayed after two calls
BW_CIRCLE_POSE = {'count': ['circle_pose_refresh_count', 'CirclePoseRefreshCount'],
                  'retry': ['circle_pose_refresh_retry_count', 'CirclePoseRefreshRetryCount'],
                  'stale': ['circle_pose_refresh_stale_count', 'CirclePoseRefreshStaleCount']}
BW_TICK_POSE = 'ALWAYS_TICK_POSE'
# IMyPlayerInterface functions (Python names) whose AMyCharPlayer implementations read GetPlayerState<AMyPlayerState>()
# without a null check (MyCharPlayer.cpp:440-495): on a character without one (a pilot: his controller possesses the
# ship) the call is a SIGSEGV in the editor (2026-11-29 match session, MyPlayerState.h:54). bw_call refuses them there.
BW_PLAYER_STATE_FNS = ('get_level', 'get_xp', 'add_to_xp', 'add_to_level', 'add_to_attrib_points', 'get_attrib_points',
                       'add_to_spell_points', 'get_spell_points', 'level_up')
# every drive of orbit.ship_drives runs as phase 'ship_<label>' (e.g. ship_drive_slow) through ph_ship_drive
BW_ORBIT_PHASE_PREFIXES = (('ship_drive', 'ph_ship_drive'),)
BW_ORBIT_TILE_PHASES = ('orbit_approach', 'orbit', 'orbit_leave')
# ABurrowerCharacter bridge-check timing (fixed interface 2026-11-29, Transient VisibleInstanceOnly BlueprintReadOnly,
# server): the whole bridge-touch pass incl. the geometric part
BW_BRIDGE_COST = {'last_ms': ['bridge_check_last_ms', 'BridgeCheckLastMs'], 'max_ms': ['bridge_check_max_ms', 'BridgeCheckMaxMs'],
                  'count': ['bridge_check_count', 'BridgeCheckCount']}
BW_REFRESH_BONES = 'ALWAYS_TICK_POSE_AND_REFRESH_BONES'
BW_PATH_SPAWNER_CLASS = '/Script/Aura.MyHexPathSpawner'
# 'Bridged N new platforms (T total), burst B (+R re-planned), ... | ... route R rescue S | kept K, spawned S, destroyed D/V'
BW_BATCH_RE = re.compile(r'Bridged (\d+) new platforms \((\d+) total\), burst (\d+) \(\+(\d+) re-planned\).*?route (\d+) bypass (\d+) '
                         r'branch (\d+) fallback (\d+) rescue (\d+) \| kept (\d+), spawned (\d+), destroyed (\d+)/(\d+)')
# Server orbit state (fixed interface 2026-11-28: VisibleInstanceOnly BlueprintReadOnly Transient, read with
# get_editor_property): OrbitMode uint8 0 none / 1 player / 2 ship, OrbitCentre, OrbitRadius, OrbitDirection +1/-1.
BW_ORBIT_STATE = {'mode': ['orbit_mode', 'OrbitMode'], 'centre': ['orbit_centre', 'OrbitCentre', 'orbit_center', 'OrbitCenter'],
                  'radius': ['orbit_radius', 'OrbitRadius'], 'dir': ['orbit_direction', 'OrbitDirection']}
# Settings: key -> (names tried: Python (UE drops a bool's b), C++; fallback = the fixed-interface default)
BW_ORBIT_CFG = {'enabled': (['orbit_enabled', 'bOrbitEnabled'], True),
                'radius_player': (['orbit_radius_player', 'OrbitRadiusPlayer'], 2500.0),
                'capture_margin': (['orbit_capture_margin', 'OrbitCaptureMargin'], 800.0),
                'lead_deg': (['orbit_lead_angle_deg', 'OrbitLeadAngleDeg'], 30.0),
                'speed': (['orbit_speed', 'OrbitSpeed'], 1400.0),
                'turn_frac': (['orbit_turn_speed_fraction', 'OrbitTurnSpeedFraction'], 0.9),
                'ship_margin': (['ship_orbit_margin', 'ShipOrbitMargin'], 1500.0),
                'ship_dz': (['ship_orbit_height_offset', 'ShipOrbitHeightOffset'], 0.0),
                'ship_chase_speed': (['ship_chase_speed', 'ShipChaseSpeed'], 6000.0),
                'ship_chase_accel': (['ship_chase_acceleration', 'ShipChaseAcceleration'], 8000.0),
                'bridges_on': (['collapse_bridges_on_touch', 'bCollapseBridgesOnTouch'], True),
                'bridge_dt': (['bridge_check_interval', 'BridgeCheckInterval'], 0.1),
                'bridge_pad': (['bridge_touch_padding', 'BridgeTouchPadding'], 50.0),
                'turn_rate': (['turn_rate', 'TurnRate'], 40.0),
                'follow_speed': (['follow_speed', 'FollowSpeed'], 1400.0),
                'catchup_speed': (['catch_up_speed', 'CatchUpSpeed'], 3200.0),
                'follow_dz': (['follow_height_offset', 'FollowHeightOffset'], -150.0)}
BW_ORBIT_NEW_CFG = ('enabled', 'radius_player', 'capture_margin', 'lead_deg', 'speed', 'turn_frac', 'ship_margin', 'ship_dz',
                    'ship_chase_speed', 'ship_chase_accel', 'bridges_on', 'bridge_dt', 'bridge_pad')
BW_BRIDGE_CLASS = '/Script/Aura.MyHexBridge'
BW_AIRSHIP_CLASS = '/Script/Aura.AirshipPawn'
# UBurrowerSettings::bTargetShipBorneDuringMatch (2026-11-29, Config EditAnywhere, default true; read in
# ABurrowerCharacter::IsLivingTarget): names tried on the CDO (unexported class: the C++ name first)
BW_MATCH_FLAG = ['bTargetShipBorneDuringMatch', 'target_ship_borne_during_match']
# Player diagnostics (orbit variant): the death verdicts that make p FAIL, and the editor log lines read for a damage
# frame. UE log prefix: [YYYY.MM.DD-HH.MM.SS:mmm][GFrameCounter % 1000]Category: text (UTC). LogGameplayEffects at Log:
# "Executed: <GE def>" (UGameplayEffect::OnExecuted, GameplayEffect.cpp:998) and "[ROLE_x] InternalUpdateNumericalAttribute
# Health OldValue = a  NewValue = b." (GameplayEffect.cpp:3948), neither names the owner: matched by frame and values.
BW_BURROWER_CAUSES = ('burrower_rotor', 'burrower_body')
BW_LOG_STAMP_RE = re.compile(r'^\[(\d{4})\.(\d{2})\.(\d{2})-(\d{2})\.(\d{2})\.(\d{2}):(\d{3})\]\[\s*(\d+)\](\w+): (.*)$')
# (the line ends "NewValue = 38.00." : the number must not take the sentence's full stop)
BW_ATTR_LINE_RE = re.compile(r'\[(\w+)\] InternalUpdateNumericalAttribute (\w+) OldValue = (-?\d+(?:\.\d+)?)\s+NewValue = (-?\d+(?:\.\d+)?)')
BW_EXEC_LINE_RE = re.compile(r'Executed: (\S+)')
BW_CREW_LINE_RE = re.compile(r'crew damage (\S+) ([\d.]+) \(([\d.]+) of ([\d.]+)\)')
BW_FALL_LINE_RE = re.compile(r'fall death of (.+?) at z')


# =====================================================================================================================
# Small helpers (pure Python, testable offline)
# =====================================================================================================================

def bw_merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = bw_merge(out[k], v)
        else:
            out[k] = v
    return out


def bw_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def bw_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def bw_mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def bw_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def bw_len(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def bw_len2d(a):
    return math.hypot(a[0], a[1])


def bw_norm(a):
    n = bw_len(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-9 else (0.0, 0.0, 0.0)


def bw_r(v, n=1):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return round(v, n)
    return [round(x, n) for x in v]


def bw_qmul(a, b):
    """Hamilton product a*b of quaternions (x, y, z, w), the same convention as FQuat::operator*."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def bw_qconj(q):
    return (-q[0], -q[1], -q[2], q[3])


def bw_qrot(q, v):
    """Rotates vector v by unit quaternion q."""
    r = bw_qmul(bw_qmul(q, (v[0], v[1], v[2], 0.0)), bw_qconj(q))
    return (r[0], r[1], r[2])


def bw_wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def bw_twist_swing_x(q):
    """Twist about +X (deg, -180..180) and the remaining swing angle (deg) of rotation q (x, y, z, w)."""
    x, y, z, w = q
    n = math.hypot(x, w)
    if n < 1e-9:
        return 180.0, 180.0
    tq = (x / n, 0.0, 0.0, w / n)
    twist = math.degrees(2.0 * math.atan2(tq[0], tq[3]))
    s = bw_qmul(q, bw_qconj(tq))
    swing = math.degrees(2.0 * math.acos(min(1.0, abs(s[3]))))
    return bw_wrap180(twist), swing


def bw_osc_stats(vals):
    """Oscillation stats of a series: peak to peak, std, mean crossings with 20 % hysteresis."""
    vals = [v for v in vals if v is not None]
    if len(vals) < 5:
        return None
    mean = sum(vals) / len(vals)
    p2p = max(vals) - min(vals)
    std = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))
    hyst = 0.1 * p2p
    state = 0
    crossings = 0
    for v in vals:
        d = v - mean
        if d > hyst:
            s = 1
        elif d < -hyst:
            s = -1
        else:
            continue
        if state != 0 and s != state:
            crossings += 1
        state = s
    return {'n': len(vals), 'mean': round(mean, 2), 'p2p': round(p2p, 2), 'std': round(std, 2), 'crossings': crossings}


def bw_lag(a, b, max_lag):
    """Lag (samples) of series b behind a with the best correlation; > 0 = b follows a."""
    n = min(len(a), len(b))
    if n < 10:
        return None
    a = a[:n]
    b = b[:n]
    ma = sum(a) / n
    mb = sum(b) / n
    best = None
    for lag in range(-max_lag, max_lag + 1):
        s = 0.0
        cnt = 0
        for i in range(n):
            j = i + lag
            if 0 <= j < n:
                s += (a[i] - ma) * (b[j] - mb)
                cnt += 1
        if cnt > n // 2:
            c = s / cnt
            if best is None or c > best[1]:
                best = (lag, c)
    return best[0] if best else None


class BwStat(object):
    """Running mean / std of 3D points (Welford)."""

    def __init__(self):
        self.n = 0
        self.mean = [0.0, 0.0, 0.0]
        self.m2 = [0.0, 0.0, 0.0]

    def add(self, p):
        self.n += 1
        for i in range(3):
            d = p[i] - self.mean[i]
            self.mean[i] += d / self.n
            self.m2[i] += d * (p[i] - self.mean[i])

    def std(self):
        if self.n < 2:
            return 0.0
        return math.sqrt(sum(self.m2) / self.n)


def bw_status_word(s):
    return {'PASS': 'PASS', 'FAIL': 'FAIL', 'WARN': 'WARN', 'SKIP': 'WARN'}.get(s, 'INFO')


# ---------------------------------------------------------------------------------------------------- turns variant
# Head path / body bend geometry. Points are (x, y, z) tuples, quaternions (x, y, z, w) in FQuat's convention.

def bw_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def bw_lerp(a, b, u):
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


def bw_finite(*vals):
    """True when every number in vals (numbers, tuples/lists of numbers, None ignored) is finite."""
    for v in vals:
        if v is None:
            continue
        if isinstance(v, (int, float)):
            if not math.isfinite(v):
                return False
        else:
            for x in v:
                if x is not None and not math.isfinite(x):
                    return False
    return True


def bw_sign(v):
    return 1.0 if v > 0 else (-1.0 if v < 0 else 0.0)


def bw_clamp(v, lim):
    return max(-lim, min(lim, v)) if lim is not None and lim > 0 else v


def bw_xf_point(t, q, s, p):
    """World position of component-space point p under a component transform (translation t, rotation q, scale s)."""
    return bw_add(t, bw_qrot(q, (p[0] * s[0], p[1] * s[1], p[2] * s[2])))


def bw_fwd_yaw_pitch(q):
    """FRotator-style yaw and pitch (deg) of the +X axis of rotation q (pitch > 0 = nose up)."""
    f = bw_qrot(q, (1.0, 0.0, 0.0))
    return math.degrees(math.atan2(f[1], f[0])), math.degrees(math.atan2(f[2], math.hypot(f[0], f[1])))


def bw_body_rest(rest_pts, tail_len):
    """From the component-space reference positions of J0..J4: arc lengths s[0..5] behind J0 (J0..J4, tail tip),
    the rest directions r[0..3] of the segments J1->J2, J2->J3, J3->J4, J4->tip, and the tip (J4 + tail_len along
    J3->J4)."""
    s = [0.0]
    for i in range(4):
        s.append(s[-1] + bw_len(bw_sub(rest_pts[i + 1], rest_pts[i])))
    back = bw_norm(bw_sub(rest_pts[4], rest_pts[3]))
    if bw_len(back) < 0.5:
        back = (-1.0, 0.0, 0.0)
    tip = bw_add(rest_pts[4], bw_mul(back, tail_len))
    s.append(s[4] + tail_len)
    pts = list(rest_pts) + [tip]
    r = [bw_norm(bw_sub(pts[k + 1], pts[k])) for k in range(1, 5)]
    return s, r, tip


def bw_trail_cum(pts):
    """Cumulative arc length along pts (newest first)."""
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + bw_len(bw_sub(pts[i], pts[i - 1])))
    return cum


def bw_at_arc(pts, cum, s, back_dir):
    """Point at arc length s behind pts[0] along the polyline pts (newest first); past the oldest point the line goes
    straight on along back_dir (the head's backward direction), as the C++ trail does when it is too short."""
    if s <= 0.0 or len(pts) == 1:
        return pts[0] if s <= 0.0 else bw_add(pts[0], bw_mul(back_dir, s))
    for i in range(1, len(pts)):
        if cum[i] >= s:
            seg = cum[i] - cum[i - 1]
            u = (s - cum[i - 1]) / seg if seg > 1e-6 else 0.0
            return bw_lerp(pts[i - 1], pts[i], u)
    return bw_add(pts[-1], bw_mul(back_dir, s - cum[-1]))


def bw_follow_expected(pts, cum, back_dir, q_mesh, s, r, strength, max_yaw, max_pitch):
    """The path-follow joint angles the C++ should produce (fixed interface): targets T1..T5 on the head trail at arc
    lengths s[1..5]; segment k direction d_k = T_{k+1} - T_k in component space (inverse mesh rotation); global yaw =
    wrap(atan2(d.y, d.x) - atan2(r.y, r.x)), global pitch = elev(d) - elev(r); local = global_k - global_{k-1}
    (global_0 = 0: the head stays aligned with travel), times strength, clamped. Returns ([yaw1..4], [pitch1..4]) deg.
    Signs: a right turn (yaw rate > 0) gives yaw < 0 (+ swings the tail toward -Y), a rising nose (pitch rate > 0)
    gives pitch > 0 (+ lifts the tail toward +Z)."""
    T = [bw_at_arc(pts, cum, s[k], back_dir) for k in range(1, 6)]
    qi = bw_qconj(q_mesh)
    gy_prev = 0.0
    gp_prev = 0.0
    out_y = []
    out_p = []
    for k in range(4):
        d = bw_qrot(qi, bw_sub(T[k + 1], T[k]))
        rr = r[k]
        if bw_len(d) < 1e-3:
            gy, gp = gy_prev, gp_prev
        else:
            gy = bw_wrap180(math.degrees(math.atan2(d[1], d[0])) - math.degrees(math.atan2(rr[1], rr[0])))
            gp = math.degrees(math.atan2(d[2], math.hypot(d[0], d[1]))) - math.degrees(math.atan2(rr[2], math.hypot(rr[0], rr[1])))
        out_y.append(bw_clamp(strength * bw_wrap180(gy - gy_prev), max_yaw))
        out_p.append(bw_clamp(strength * (gp - gp_prev), max_pitch))
        gy_prev, gp_prev = gy, gp
    return out_y, out_p


def bw_closest_on_poly(pts, p):
    """(distance, closest point, unit tangent old->new) of p to the polyline pts (newest first); None if < 2 points."""
    best = None
    for i in range(len(pts) - 1):
        b, a = pts[i], pts[i + 1]
        ab = bw_sub(b, a)
        l2 = bw_dot(ab, ab)
        u = max(0.0, min(1.0, bw_dot(bw_sub(p, a), ab) / l2)) if l2 > 1e-9 else 0.0
        c = bw_add(a, bw_mul(ab, u))
        d = bw_len(bw_sub(p, c))
        if l2 > 1e-9 and (best is None or d < best[0]):
            best = (d, c, ab)
    if best is None:
        return None
    return best[0], best[1], bw_norm(best[2])


def bw_err_parts(p, c, tan):
    """Offset of p from its closest path point c split into (vertical, sideways, 3D length): vertical along the path
    normal nearest world up, sideways along the horizontal normal (tan x Z)."""
    e = bw_sub(p, c)
    up = bw_norm(bw_sub((0.0, 0.0, 1.0), bw_mul(tan, tan[2])))
    side = bw_norm(bw_cross(tan, (0.0, 0.0, 1.0)))
    return bw_dot(e, up), bw_dot(e, side), bw_len(e)


def bw_rates(times, yaws, pitches, win):
    """Yaw / pitch rates (deg/s) per sample: difference over +-win/2 (one-sided at the ends)."""
    n = len(times)
    out = []
    lo = 0
    hi = 0
    for i in range(n):
        while lo < i and times[lo] < times[i] - 0.5 * win:
            lo += 1
        if hi < i:
            hi = i
        while hi + 1 < n and times[hi + 1] <= times[i] + 0.5 * win:
            hi += 1
        a, b = lo, hi
        if b == a:
            a, b = max(0, i - 1), min(n - 1, i + 1)
        dt = times[b] - times[a]
        if b == a or dt <= 1e-6:
            out.append((0.0, 0.0))
            continue
        out.append((bw_wrap180(yaws[b] - yaws[a]) / dt, (pitches[b] - pitches[a]) / dt))
    return out


def bw_interp_at(samples, t, get):
    """Linear interpolation of get(sample) (a 3-tuple) at time t over samples (time ordered dicts with 't')."""
    prev = None
    for s in samples:
        v = get(s)
        if v is None:
            continue
        if s['t'] >= t:
            if prev is None:
                return v if abs(s['t'] - t) < 1e-3 else None
            pt, pv = prev
            span = s['t'] - pt
            u = (t - pt) / span if span > 1e-9 else 1.0
            return bw_lerp(pv, v, u)
        prev = (s['t'], v)
    return None


def bw_mean(vals):
    vals = [v for v in vals if v is not None and math.isfinite(v)]
    return sum(vals) / len(vals) if vals else None


# ---------------------------------------------------------------------------------------------------- landing (n)
# Hex tiles: AMyHexPlatform lays HexPillarsISM out in its component's local XY with HexToWorld (pointy top:
# X = R sqrt(3) (q + r / 2), Y = 1.5 R r, Z = 0; MyHexPlatform.cpp HexToWorld / BuildHexGrid), so every tile of a platform
# has its top face (HexPillar / HexPillarBottom collision box from local z -200 / -370 up to 0) at the instance origin.

def bw_inv_xf_point(t, q, s, p):
    """Local position of world point p under a transform (translation t, rotation q, scale s), like
    FTransform::InverseTransformPosition: UnrotateVector(p - t) / scale."""
    lp = bw_qrot(bw_qconj(q), bw_sub(p, t))
    return tuple(lp[i] / s[i] if abs(s[i]) > 1e-8 else 0.0 for i in range(3))


def bw_world_to_hex(x, y, R):
    """Axial (q, r) of the hex cell that contains the platform-local point (x, y): HexToWorld inverted and cube-rounded
    like AMyHexPlatform's WorldToHex (MyHexPlatform.cpp)."""
    rr = y / (1.5 * R)
    qq = x / (math.sqrt(3.0) * R) - rr * 0.5
    ss = -qq - rr
    rq, rr2, rs = float(round(qq)), float(round(rr)), float(round(ss))
    dq, dr, ds = abs(rq - qq), abs(rr2 - rr), abs(rs - ss)
    if dq > dr and dq > ds:
        rq = -rr2 - rs
    elif dr > ds:
        rr2 = -rq - rs
    return int(rq), int(rr2)


def bw_hex_ring(c):
    """Hex ring (cube distance from the centre cell) of axial cell c."""
    return max(abs(c[0]), abs(c[1]), abs(c[0] + c[1]))


def bw_capsule_local(rest_t, rest_q, centre_cs):
    """Bone-local centre offset and unit core axis of a PA capsule given in component space (centre, axis +X) from the
    bone's component-space reference transform (rest_t, rest_q)."""
    qi = bw_qconj(rest_q)
    return bw_qrot(qi, bw_sub(centre_cs, rest_t)), bw_norm(bw_qrot(qi, (1.0, 0.0, 0.0)))


def bw_capsule_spheres(t, q, s, off, axis, radius, core):
    """Three world spheres (centre, radius) along a PA capsule, at its core start, centre and core end, from the bone's
    world transform (t, q, s) and the capsule's bone-local centre / unit axis (bw_capsule_local). A capsule is the sphere
    swept along its core, so 'centre z - radius' of these spheres is the body's lowest point at each of the three places;
    each one is judged against the tile under its own xy (an end hanging into a hole does not count as tunnelling)."""
    sc = max(abs(s[0]), abs(s[1]), abs(s[2]))
    c = bw_xf_point(t, q, s, off)
    a = bw_qrot(q, axis)
    h = 0.5 * core * sc
    return [(bw_add(c, bw_mul(a, -h)), radius * sc), (c, radius * sc), (bw_add(c, bw_mul(a, h)), radius * sc)]


def bw_land_lookup(snaps, p, ceiling):
    """What lies under world point p in the tile snapshots of check n: ('intact', tile top z, platform) for the highest
    intact tile whose hex cell contains p's xy and whose top is <= ceiling; otherwise the best of 'hole_rotor' (the cell's
    tile was cut by a rotor while check e tracked the platform), 'hole_after_death' (removed after the corpse died),
    'hole' (another tracked removal, or a cell within the platform's GridSize rings without a tile) or 'void', with
    top None. snaps: [{'name', 't', 'q', 's', 'R', 'cells': {(q, r): top z}, 'removed': {(q, r): cls}, 'grid'}]."""
    rank = {'void': 0, 'hole': 1, 'hole_after_death': 2, 'hole_rotor': 3}
    best = None
    state, where = 'void', None
    for sn in snaps:
        lp = bw_inv_xf_point(sn['t'], sn['q'], sn['s'], p)
        c = bw_world_to_hex(lp[0], lp[1], sn['R'])
        top = sn['cells'].get(c)
        if top is not None:
            if top <= ceiling and (best is None or top > best[0]):
                best = (top, sn['name'])
            continue
        cls = sn['removed'].get(c)
        if cls:
            st = 'hole_rotor' if cls == 'rotor' else ('hole_after_death' if cls == 'after_death' else 'hole')
        else:
            st = 'hole' if sn.get('grid') is not None and bw_hex_ring(c) <= sn['grid'] else 'void'
        if rank[st] > rank[state]:
            state, where = st, sn['name']
    if best is not None:
        return 'intact', best[0], best[1]
    return state, None, where


# ---------------------------------------------------------------------------------------------------- orbit variant
# Circles around a player / an airship (p, q, r) and the whole-bridge collapse order (s).

def bw_quantile(vals, q):
    """Linear-interpolated quantile q (0..1) of the finite numbers in vals; None if there are none."""
    v = sorted(x for x in vals if x is not None and isinstance(x, (int, float)) and math.isfinite(x))
    if not v:
        return None
    pos = q * (len(v) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def bw_median(vals):
    return bw_quantile(vals, 0.5)


def bw_dist_h(a, b):
    """Horizontal distance of two points."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def bw_orbit_progress(offsets):
    """Signed angle (deg) swept by horizontal offsets (dx, dy) from their centre, unwrapped sample to sample (> 0 = from
    +X toward +Y, i.e. clockwise seen from above in UE's frame). Offsets shorter than 1 cm are skipped."""
    total = 0.0
    prev = None
    for dx, dy in offsets:
        if math.hypot(dx, dy) < 1.0:
            continue
        a = math.degrees(math.atan2(dy, dx))
        if prev is not None:
            total += bw_wrap180(a - prev)
        prev = a
    return total


def bw_orbit_period(radius, speed, turn_frac, turn_rate_deg):
    """Expected circling speed (cm/s) and period (s): speed capped at turn_frac x TurnRate (rad/s) x radius."""
    if not radius or radius <= 0.0:
        return None, None
    cap = float(turn_frac) * math.radians(float(turn_rate_deg)) * float(radius)
    v = min(float(speed), cap) if speed else cap
    return v, (2.0 * math.pi * float(radius) / v) if v > 1e-6 else None


def bw_rotz(yaw_deg, v):
    """v turned by yaw_deg about +Z (FRotator yaw: +X toward +Y)."""
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def bw_pts_match(a, b, tol):
    """Two segments (p0, p1) with the same end points within tol cm, in either order."""
    if not a or not b:
        return False
    same = bw_len(bw_sub(a[0], b[0])) <= tol and bw_len(bw_sub(a[1], b[1])) <= tol
    swap = bw_len(bw_sub(a[0], b[1])) <= tol and bw_len(bw_sub(a[1], b[0])) <= tol
    return same or swap


def bw_bridge_order(pieces0, removed, length, s_touch, end_frac, touch_frac, tol_s, min_spread_s):
    """Collapse order of one bridge copy. pieces0: arc lengths s (cm along its spline) of the tracked pieces before the
    touch; removed: [(s, t)] of the pieces seen going (t = s after the teleport). Bands: 'start' s <= end_frac x length,
    'end' s >= (1 - end_frac) x length, 'touch' |s - s_touch| <= touch_frac x length. Per band: pieces before, gone,
    fraction gone and the median / first / last time they went. 'order': 'touch_first' (the touch band's median time is
    no later than either end band's + tol_s: the front started at the touch point and spread both ways),
    'end_first' (an end band went before the touch band: a front from that end, the old end-tile collapse),
    'not_judged' (a band has no piece gone, or every piece went within min_spread_s)."""
    def bands(s):
        out = []
        if s <= end_frac * length:
            out.append('start')
        if s >= (1.0 - end_frac) * length:
            out.append('end')
        if abs(s - s_touch) <= touch_frac * length:
            out.append('touch')
        return out
    acc = {b: {'n0': 0, 'gone': 0, 'times': []} for b in ('start', 'end', 'touch')}
    for s in pieces0:
        for b in bands(s):
            acc[b]['n0'] += 1
    for s, t in removed:
        for b in bands(s):
            acc[b]['gone'] += 1
            acc[b]['times'].append(t)
    out = {}
    for b, v in acc.items():
        out[b] = {'n0': v['n0'], 'gone': v['gone'], 'frac': round(min(1.0, v['gone'] / float(v['n0'])), 3) if v['n0'] else None,
                  'median_t': bw_r(bw_median(v['times']), 3), 'first_t': bw_r(min(v['times']), 3) if v['times'] else None,
                  'last_t': bw_r(max(v['times']), 3) if v['times'] else None}
    ts = [t for s, t in removed]
    spread = (max(ts) - min(ts)) if ts else 0.0
    mt = dict((b, out[b]['median_t']) for b in ('start', 'end', 'touch'))
    if None in mt.values() or spread < min_spread_s:
        order = 'not_judged'
    elif mt['touch'] <= min(mt['start'], mt['end']) + tol_s:
        order = 'touch_first'
    else:
        order = 'end_first'
    out['order'] = order
    out['spread_s'] = round(spread, 3)
    return out


def bw_arc_cover(angles_deg):
    """Degrees of the circle covered by points at these angles (deg): 360 minus the largest gap between angular
    neighbours; 0 for fewer than 2 points."""
    a = sorted(float(x) % 360.0 for x in angles_deg)
    if len(a) < 2:
        return 0.0
    gaps = [a[i + 1] - a[i] for i in range(len(a) - 1)] + [a[0] + 360.0 - a[-1]]
    return 360.0 - max(gaps)


def bw_orbit_progress_segments(seq):
    """bw_orbit_progress summed over the runs of offsets (dx, dy) between None separators (a target-lost span: the
    angle before and after it belongs to different circles, so no step across it is counted)."""
    total = 0.0
    run = []
    for x in list(seq) + [None]:
        if x is None:
            if run:
                total += bw_orbit_progress(run)
            run = []
        else:
            run.append(x)
    return total


def bw_log_stamp(ln):
    """One editor log line -> {'epoch' (UTC seconds), 'frame' (GFrameCounter % 1000), 'cat', 'text'}; None if it has
    no UE time stamp."""
    m = BW_LOG_STAMP_RE.match(ln)
    if not m:
        return None
    try:
        g = [int(x) for x in m.groups()[:8]]
        epoch = calendar.timegm((g[0], g[1], g[2], g[3], g[4], g[5], 0, 0, 0)) + g[6] / 1000.0
    except Exception:
        return None
    return {'epoch': epoch, 'frame': g[7], 'cat': m.group(9), 'text': m.group(10)}


def bw_frame_near(frame, f0, back=4, fwd=1):
    """frame (mod 1000, a log line's) within back frames before or fwd after f0 (mod 1000, the harness's)."""
    k = (int(f0) - int(frame)) % 1000
    return k <= back or k >= 1000 - fwd


def bw_ge_source(name):
    """Short source class of a gameplay effect name from the log ('Default__MechSentinelAttackEffect', 'GE_Fire_C')."""
    n = str(name or '')
    if 'Sentinel' in n:
        return 'sentinel'
    if 'Airship' in n:
        return 'airship'
    if 'Vital' in n:
        return 'keep_alive_refill'
    if 'GunShoot' in n:
        return 'gun'
    if 'Projectile' in n:
        return 'projectile'
    if 'Burrower' in n:
        return 'burrower'
    return n.replace('Default__', '') or None


def bw_log_damage_match(lines, frame, wall, h_before, h_after, pawn_name, window_s=3.0, tol=0.06):
    """The log evidence of one Health drop / death: lines = bw_log_stamp dicts in file order (LogGameplayEffects,
    crew damage, fall death); frame / wall = the harness's GFrameCounter and time.time() at the drop. Returns
    {'health_line', 'ge' (the GE executed right after the matching authority Health line in that frame), 'ge_candidates'
    (every 'Executed:' name of those frames), 'crew' (this pawn's crew damage lines), 'match_fall', 'n_lines'}."""
    near = [x for x in lines if abs(x['epoch'] - wall) <= window_s]
    fr = [x for x in near if bw_frame_near(x['frame'], frame)]
    out = {'health_line': None, 'ge': None, 'ge_candidates': [], 'crew': [], 'match_fall': None, 'n_lines': len(fr)}
    for i, x in enumerate(fr):
        m = BW_ATTR_LINE_RE.search(x['text'])
        if not m or m.group(2) != 'Health' or 'Authority' not in m.group(1):
            continue
        old, new = float(m.group(3)), float(m.group(4))
        if h_before is not None and h_after is not None and (abs(old - h_before) > tol or abs(new - h_after) > tol):
            continue
        if new >= old:
            continue
        out['health_line'] = x['text'][:200]
        for y in fr[i + 1:i + 30]:
            if y['frame'] != x['frame']:
                continue
            e = BW_EXEC_LINE_RE.search(y['text'])
            if e:
                out['ge'] = e.group(1)
                break
        break
    cand = {}
    for x in fr:
        e = BW_EXEC_LINE_RE.search(x['text'])
        if e and 'Vital' not in e.group(1):
            cand[e.group(1)] = cand.get(e.group(1), 0) + 1
    out['ge_candidates'] = sorted(cand.items(), key=lambda kv: -kv[1])[:8]
    for x in near:
        c = BW_CREW_LINE_RE.search(x['text'])
        if c and pawn_name and c.group(1) == pawn_name:
            out['crew'].append({'damage': float(c.group(2)), 'hull_loss': float(c.group(4)), 'dt': round(x['epoch'] - wall, 2)})
        f = BW_FALL_LINE_RE.search(x['text'])
        if f and out['match_fall'] is None:
            out['match_fall'] = x['text'][:200]
    return out


def bw_diag_verdict(d):
    """Cause of a player death (or the source of a Health drop): d = the record (evidence of that frame in d['ev'], the
    resolved log evidence in d['log'], d['damage_death']: Health reached 0). Returns (cause, [evidence lines]) with cause
    burrower_rotor (a rotor box over him, or the tile under him cut by a rotor before he fell), burrower_body (a
    Burrower's body capsule touching him), sentinel (a sentinel attack effect in the damage frame, the ship's crew share
    of hull hits with sentinels near, or no effect logged and sentinels near: 'probable'), fall (KillZ / a long drop) or
    other. A damage effect named in the log wins over the geometry when Health reached 0 (the Burrower C++ applies no
    effect to players)."""
    ev = d.get('ev') or {}
    lg = d.get('log') or {}
    rot = ev.get('rotor') or {}
    body = ev.get('body') or {}
    fall = ev.get('fall') or {}
    tile = ev.get('tile') or {}
    sen = ev.get('sentinels') or {}
    why = []
    ge = lg.get('ge')
    cands = [n for n, _c in (lg.get('ge_candidates') or [])]
    names = [ge] if ge else cands
    src = [bw_ge_source(n) for n in names]
    if rot.get('hit'):
        why.append('rotor box of %s %.0f cm from him (reach %.0f), %.1f s before' % (rot.get('burrower'), rot.get('d_h') or 0.0,
                                                                                    rot.get('reach') or 0.0, rot.get('ago_s') or 0.0))
    if body.get('contact'):
        why.append('body of %s %.0f cm from his capsule (%s), %.1f s before' % (body.get('burrower'), body.get('gap_cm') or 0.0,
                                                                              body.get('bone'), body.get('ago_s') or 0.0))
    if fall.get('fell'):
        why.append('fell: %s' % fall.get('why'))
    if tile.get('exists') is False:
        why.append('the tile under him (%s %s) is gone (%s)' % (tile.get('platform'), tile.get('key'), tile.get('cut_by')))
    if names:
        why.append('damage effect %s%s' % (', '.join(str(n) for n in names[:3]), ' (matched to his Health line)' if ge else ' (frame)'))
    if lg.get('crew'):
        why.append('%d crew damage lines (ship hull hits shared to him)' % len(lg['crew']))
    if lg.get('match_fall'):
        why.append(lg['match_fall'])
    if sen.get('n'):
        why.append('%d sentinels within %.0f m (nearest %.0f m)' % (sen['n'], (sen.get('radius_cm') or 0.0) / 100.0, (sen.get('nearest_cm') or 0.0) / 100.0))
    if d.get('damage_death') and names:
        if 'sentinel' in src:
            return 'sentinel', why
        if rot.get('hit'):
            return 'burrower_rotor', why
        if body.get('contact'):
            return 'burrower_body', why
        if 'airship' in src and sen.get('n'):
            return 'sentinel', why + ['(the ship\'s crew share of hull hits, sentinels near: probable)']
        return 'other', why
    if rot.get('hit'):
        return 'burrower_rotor', why
    if body.get('contact'):
        return 'burrower_body', why
    if fall.get('fell'):
        if tile.get('exists') is False and tile.get('cut_by') == 'rotor':
            return 'burrower_rotor', why + ['(he fell after a rotor cut the tile under him)']
        return 'fall', why
    if 'sentinel' in src:
        return 'sentinel', why
    if lg.get('crew') and sen.get('n'):
        return 'sentinel', why + ['(the ship\'s crew share of hull hits, sentinels near: probable)']
    if sen.get('n') and not names and d.get('damage_death') is not False:
        return 'sentinel', why + ['(no damage effect in the log: probable)']
    return 'other', why or ['no evidence (not near a rotor, a Burrower body, sentinels; no fall)']


def bw_ratio_stats(d, R):
    """Distances d over the radius R: mean, p5, p95, spread (p95 - p5), min, max; None without samples or radius."""
    if not d or not R:
        return None
    x = [v / float(R) for v in d]
    p5, p95 = bw_quantile(x, 0.05), bw_quantile(x, 0.95)
    return {'mean': sum(x) / len(x), 'p5': p5, 'p95': p95, 'spread': p95 - p5, 'min': min(x), 'max': max(x)}


# ---- q's steady-state window opening (orbit.ship_steady, 2026-11-29d)

def bw_speed_h(hist, base_s):
    """Horizontal speed (m/s) of a tracked point at the newest entry of hist [(game t, (x, y, z) cm)] (oldest first):
    over the newest entry at least base_s older; None without one."""
    if not hist:
        return None
    tn, cn = hist[-1]
    for tp, cp in reversed(hist[:-1]):
        if tn - tp >= base_s - 1e-6:
            return bw_dist_h(cn, cp) / (tn - tp) / 100.0
    return None


def bw_speed_steady(vh, target_ms, tol_ms, rate_ms_s, lookback_s):
    """Is the speed steady at the newest entry of vh [(window t, speed m/s or None)] (oldest first): every entry of the
    last lookback_s has a speed within tol_ms of target_ms, they differ by at most rate_ms_s x lookback_s (max - min)
    and vh reaches back that far (its oldest entry in that span at most 0.15 s after its start). (ok, why not)."""
    if not vh or vh[-1][1] is None:
        return False, 'no speed yet'
    t0 = vh[-1][0] - float(lookback_s)
    win = [(t, v) for t, v in vh if t >= t0 - 1e-6]
    if win[0][0] > t0 + 0.15:
        return False, 'less than %.1f s of speed' % float(lookback_s)
    vs = [v for t, v in win]
    if any(v is None for v in vs):
        return False, 'less than %.1f s of speed' % float(lookback_s)
    # target_ms None: any speed, only held (orbit.ship_steady_parked_any_speed: the match session's team ship cruises
    # its lane at its own pace while 'parked' for the harness)
    off = max(abs(v - target_ms) for v in vs) if target_ms is not None else 0.0
    if off > tol_ms:
        return False, 'speed %.2f m/s (%.2f..%.2f over %.1f s), %.2f off the wanted %.1f (tol %.2f)' % (
            vs[-1], min(vs), max(vs), float(lookback_s), off, target_ms, tol_ms)
    rng = max(vs) - min(vs)
    if rng > float(rate_ms_s) * float(lookback_s):
        return False, 'speed %.2f m/s still changing: %.2f m/s in %.1f s (max %.2f per s)' % (vs[-1], rng, float(lookback_s), float(rate_ms_s))
    return True, None


def bw_steady_gate(G, rel, cap_t, dn, dz, ship_ok, ship_since, P):
    """One sample of a q window's opening rule: the window opens once (from settle_s after the capture) the ship's speed
    is steady (ship_ok, steady since window second ship_since: bw_speed_steady), the Burrower has been at circle height
    (|dz| = |z - goal| <= z_tol_cm) for z_hold_s, and its horizontal d / R inside 1 -+ band_frac for hold_s counted from
    the later of the two starts (a hold under an accelerating ship does not count); at the latest max_s after the
    capture ('cap' = never steady). G: the record's state (h_since, z_since in window seconds, tracked from the capture).
    Returns None (not yet), 'steady' or 'cap'."""
    if cap_t is None:
        return None
    h = dn is not None and abs(dn - 1.0) <= float(P['band_frac'])
    z = dz is not None and abs(dz) <= float(P['z_tol_cm'])
    G['h_since'] = (G['h_since'] if G.get('h_since') is not None else rel) if h else None
    G['z_since'] = (G['z_since'] if G.get('z_since') is not None else rel) if z else None
    if rel < cap_t + float(P['settle_s']) - 1e-6:
        return None
    if (ship_ok and ship_since is not None and h and z and rel - max(G['h_since'], ship_since) >= float(P['hold_s']) - 1e-6
            and rel - G['z_since'] >= float(P['z_hold_s']) - 1e-6):
        return 'steady'
    if rel >= cap_t + float(P['max_s']) - 1e-6:
        return 'cap'
    return None


def bw_q_transient(pre, win_dz, cap_t, ws, P):
    """The transient before a q window opened (reported, not judged). pre: [(window t, d / R, z - goal cm, ship speed
    m/s, ship steady, mode)] of the samples before the window; win_dz: [(window t, z - goal)] of the window's samples;
    P: the window's steady rule (speed_ms, speed_tol_ms, z_tol_cm, transient_dr). Returns the ship's run-up (speed at
    the start, first at speed, first steady, at the opening), d / R after the capture (peak, min, time above
    1 + transient_dr) and the climb (z - goal at the start, the capture and the opening, first at circle height,
    overshoot past the goal on the far side)."""
    out = {'window_opened_s': bw_r(ws, 2), 'after_capture_s': bw_r(ws - cap_t, 2) if (ws is not None and cap_t is not None) else None}
    if not pre:
        return out
    want, tol = P.get('speed_ms'), float(P.get('speed_tol_ms') or 0.0)
    want = float(want) if want is not None else None
    vs = [(t, v) for t, dn, dz, v, ok, m in pre if v is not None]
    out['ship'] = {'wanted_ms': want, 'tol_ms': round(tol, 2), 'speed_at_start_ms': bw_r(vs[0][1], 2) if vs else None,
                   'at_speed_after_s': next((t for t, v in vs if abs(v - want) <= tol), None) if want is not None else None,
                   'steady_after_s': next((t for t, dn, dz, v, ok, m in pre if ok), None),
                   'speed_at_open_ms': bw_r(vs[-1][1], 2) if vs else None}
    thr = 1.0 + float(P.get('transient_dr') or 0.10)
    after = [x for x in pre if cap_t is not None and x[0] >= cap_t - 1e-6]
    drs = [x[1] for x in after if x[1] is not None]
    above, first, last = 0.0, None, None
    for a, b in zip(after, after[1:] + [None]):
        if a[1] is not None and a[1] > thr:
            dt = (b[0] - a[0]) if b is not None else ((ws - a[0]) if ws is not None else 0.1)
            above += max(0.0, dt)
            first = a[0] if first is None else first
            last = a[0]
    out['d_over_R'] = {'from_capture': True, 'peak': bw_r(max(drs), 3) if drs else None, 'min': bw_r(min(drs), 3) if drs else None,
                       'threshold': round(thr, 3), 'above_s': round(above, 2), 'above_from_s': first, 'above_last_s': last}
    zs = [(t, dz) for t, dn, dz, v, ok, m in pre if dz is not None]
    allz = zs + [(t, dz) for t, dz in (win_dz or []) if dz is not None]
    zt = float(P.get('z_tol_cm') or 150.0)
    zc = [abs(dz) for t, dz in zs if cap_t is not None and t >= cap_t - 1e-6]
    c = {'z_tol_cm': zt, 'dz_start_cm': bw_r(zs[0][1]) if zs else None,
         'dz_at_capture_cm': bw_r(next((dz for t, dz in zs if cap_t is not None and t >= cap_t - 1e-6), None)),
         'dz_at_open_cm': bw_r(zs[-1][1]) if zs else None, 'dz_max_abs_after_capture_cm': bw_r(max(zc)) if zc else None,
         'started_at_height': bool(zs) and abs(zs[0][1]) <= zt, 'at_height_after_s': None, 'overshoot_cm': None}
    i_at = next((i for i, (t, dz) in enumerate(allz) if abs(dz) <= zt), None)
    if i_at is not None:
        c['at_height_after_s'] = allz[i_at][0]
        if not c['started_at_height']:
            # a climb (or descent) to the circle height: how far it went past the goal on the far side, window included
            sgn = 1.0 if allz[0][1] >= 0.0 else -1.0
            c['overshoot_cm'] = bw_r(max(0.0, max(-sgn * dz for t, dz in allz[i_at:])))
    out['climb'] = c
    return out


def bw_enum_name(v):
    """Short name of a UE Python enum value (e.g. 'ALWAYS_TICK_POSE'); None for None."""
    if v is None:
        return None
    n = getattr(v, 'name', None)
    if isinstance(n, str) and n:
        return n
    s = str(v).strip('<>').split(':')[0]
    return s.split('.')[-1]


def bw_edge_hits(ends, old_ends, tol):
    """End edges of a new bridge that sit on a collapsed bridge's end edges. ends / old_ends: [(platform path, (q, r, s),
    (x, y, z) = the end's Location, the edge midpoint)]. Same platform + tile + location within tol cm = the same edge
    ('edge': blocked by NotifyBridgeCollapsing); same platform + tile on another side ('tile': allowed)."""
    out = []
    for e in ends or []:
        for o in old_ends or []:
            if e[0] is None or e[0] != o[0] or tuple(e[1]) != tuple(o[1]):
                continue
            d = bw_len(bw_sub(e[2], o[2])) if (e[2] is not None and o[2] is not None) else None
            out.append({'kind': 'edge' if (d is not None and d <= tol) else 'tile', 'platform': e[0], 'tile': list(e[1]),
                        'dist_cm': round(d, 1) if d is not None else None})
    return out


def bw_below_depth(deck_z, walk_bottom, body_top_extra, pad, margin, depth, dmin, dmax):
    """J2 capsule centre z for the stone-from-below touch: depth cm under the deck point, but its padded top (centre +
    body_top_extra + pad) at least margin under the lowest walk collider near it (walk_bottom; None = none near), and
    between dmin and dmax under the deck. Returns (z, None) or (None, why)."""
    z = deck_z - float(depth)
    if walk_bottom is not None:
        z = min(z, walk_bottom - body_top_extra - pad - margin)
    if z < deck_z - float(dmax):
        return None, 'the walk colliders reach %.0f cm under the deck point: the body would have to be %.0f cm deep (max %.0f)' % (
            deck_z - (walk_bottom if walk_bottom is not None else deck_z), deck_z - z, float(dmax))
    return min(z, deck_z - float(dmin)), None


def bw_behind_dir(vel, fwd, min_speed):
    """ABurrowerCharacter::GetBehindDirection: against the horizontal velocity when faster than min_speed, else against
    the horizontal facing (-X without one). Returns (unit vector (x, y, 0), 'velocity' | 'facing')."""
    v2 = (vel[0], vel[1], 0.0)
    if bw_len2d(v2) > max(float(min_speed), 1.0):
        return bw_mul(bw_norm(v2), -1.0), 'velocity'
    f2 = bw_norm((fwd[0], fwd[1], 0.0))
    return (bw_mul(f2, -1.0) if bw_len(f2) > 0.0 else (-1.0, 0.0, 0.0)), 'facing'


def bw_in_box(lp, mn, mx, pad, s):
    """Is the local point lp inside the local box mn..mx grown by pad world cm (pad / |scale| per axis)?"""
    for i in range(3):
        p = float(pad) / abs(s[i]) if abs(s[i]) > 1e-8 else float(pad)
        if not (mn[i] - p <= lp[i] <= mx[i] + p):
            return False
    return True


def bw_spawn_ship_judge(loc, ship, pawn, c):
    """v: a ship-borne player's new Burrower's spawn point loc against his ship, for the 2026-11-29c C++ rule (behind the
    SHIP, out past its circle). ship: 'c' hull bounds centre, 'half' its flat half diagonal, 'xf' (t, q, s) and 'box'
    (mn, mx) of the hull's local bounds, 'vel', 'fwd'; pawn: 'loc', 'vel', 'fwd' (the old rule: behind the player by his
    own velocity / facing); c: ship_margin, capture_margin, sdb (SpawnDistanceBehind), sho (SpawnHeightOffset),
    min_speed (MinSpeedForVelocityDirection), slack, dot_min, pad. Judged: horizontal distance to the hull centre >=
    max(half + ship_margin + capture_margin, sdb) - slack, dot(direction from the centre, behind the ship) >= dot_min,
    outside the hull box + pad. Returns (data, fails)."""
    need = max(float(ship['half']) + float(c['ship_margin']) + float(c['capture_margin']), float(c['sdb'])) - float(c['slack'])
    back, frm = bw_behind_dir(ship['vel'], ship['fwd'], c['min_speed'])
    off = bw_sub(loc, ship['c'])
    d_h = bw_len2d(off)
    dirv = bw_norm((off[0], off[1], 0.0))
    dot = bw_dot(dirv, back) if d_h > 1.0 else 0.0
    t, q, s = ship['xf']
    mn, mx = ship['box']
    lp = bw_inv_xf_point(t, q, s, loc)
    inside = bw_in_box(lp, mn, mx, c['pad'], s)
    # the old rule (2026-11-28 C++): behind the player himself
    pb, pfrm = bw_behind_dir(pawn['vel'], pawn['fwd'], c['min_speed'])
    old = bw_add(pawn['loc'], (pb[0] * float(c['sdb']), pb[1] * float(c['sdb']), float(c['sho'])))
    ooff = bw_sub(old, ship['c'])
    o_dh = bw_len2d(ooff)
    o_dot = bw_dot(bw_norm((ooff[0], ooff[1], 0.0)), back) if o_dh > 1.0 else 0.0
    o_in = bw_in_box(bw_inv_xf_point(t, q, s, old), mn, mx, c['pad'], s)
    vs_old = bw_len(bw_sub(loc, old))
    d = {'spawn': bw_r(loc), 'hull_centre': bw_r(ship['c']), 'dist_h_cm': round(d_h, 1), 'need_dist_h_cm': round(need, 1),
         'need_from': {'half_diag_cm': round(float(ship['half']), 1), 'ship_orbit_margin': c['ship_margin'],
                       'orbit_capture_margin': c['capture_margin'], 'spawn_distance_behind': c['sdb'], 'slack_cm': c['slack']},
         'behind_from': frm, 'ship_speed2d_cm_s': round(bw_len2d(ship['vel']), 1), 'behind_dot': round(dot, 3),
         'dz_to_hull_centre_cm': round(off[2], 1), 'hull_local': bw_r(lp), 'inside_hull_box_padded': inside, 'pad_cm': c['pad'],
         'old_rule': {'spawn': bw_r(old), 'behind_from': pfrm, 'pawn_speed2d_cm_s': round(bw_len2d(pawn['vel']), 1),
                      'dist_h_to_hull_centre_cm': round(o_dh, 1), 'behind_ship_dot': round(o_dot, 3), 'inside_hull_box_padded': o_in,
                      'would_pass': bool(o_dh >= need and o_dot >= float(c['dot_min']) and not o_in)},
         'spawn_vs_old_rule_cm': round(vs_old, 1), 'matches_old_rule': vs_old <= 100.0}
    fails = []
    if d_h < need:
        fails.append('%.0f cm from the hull centre (min %.0f = max(half diagonal %.0f + ShipOrbitMargin %.0f + OrbitCaptureMargin %.0f, '
                     'SpawnDistanceBehind %.0f) - %.0f)' % (d_h, need, float(ship['half']), float(c['ship_margin']), float(c['capture_margin']),
                                                             float(c['sdb']), float(c['slack'])))
    if dot < float(c['dot_min']):
        fails.append('direction from the hull centre . behind the ship (by its %s) %.2f (min %.2f)' % (frm, dot, float(c['dot_min'])))
    if inside:
        fails.append('inside the hull box + %.0f cm (hull local %s)' % (float(c['pad']), bw_r(lp, 0)))
    return d, fails


def bw_hit_info(res):
    """(blocking, impact point, actor, component, bone name) of a SystemLibrary trace result (a HitResult, a tuple holding
    one, or None = no hit). HitResult.to_tuple() (UE 5.8 Python has no GameplayStatics.break_hit_result; the airship
    harness's hit_info) gives BreakHitResult's order: blocking_hit, initial_overlap, time, distance, location,
    impact_point, normal, impact_normal, phys_mat, hit_actor, hit_component, hit_bone_name, ...; by type if it is shorter."""
    if res is None:
        return False, None, None, None, None
    hit = res
    if isinstance(res, tuple):
        hit = next((x for x in res if isinstance(x, unreal.HitResult)), None)
        if hit is None:
            return False, None, None, None, None
    t = tuple(hit.to_tuple())
    if len(t) >= 12:
        act, comp = t[9], t[10]
        if act is None and comp is not None:
            act = comp.get_owner()
        return bool(t[0]), bw_vec(t[5]) if t[5] is not None else None, act, comp, str(t[11])
    act = next((x for x in t if isinstance(x, unreal.Actor)), None)
    comp = next((x for x in t if isinstance(x, unreal.PrimitiveComponent)), None)
    vecs = [x for x in t if isinstance(x, unreal.Vector)]
    if act is None and comp is not None:
        act = comp.get_owner()
    return bool(t[0]) if t and isinstance(t[0], bool) else False, (bw_vec(vecs[1]) if len(vecs) > 1 else None), act, comp, None


# =====================================================================================================================
# Unreal helpers
# =====================================================================================================================

def bw_vec(v):
    return (float(v.x), float(v.y), float(v.z))


def bw_quat(q):
    return (float(q.x), float(q.y), float(q.z), float(q.w))


def bw_uvec(t):
    return unreal.Vector(float(t[0]), float(t[1]), float(t[2]))


def bw_get(obj, *names, **kw):
    for n in names:
        try:
            return obj.get_editor_property(n)
        except Exception:
            continue
    return kw.get('default')


def bw_set(obj, name, value):
    """set_editor_property without PostEditChange (no re-registration of PIE components, no settings save)."""
    obj.set_editor_property(name, value, unreal.PropertyAccessChangeNotifyMode.NEVER)


def bw_valid(a):
    try:
        return a is not None and unreal.SystemLibrary.is_valid(a)
    except Exception:
        return False


def bw_role(w):
    try:
        if unreal.SystemLibrary.is_standalone(w):
            return 'standalone'
        return 'server' if unreal.SystemLibrary.is_server(w) else 'client'
    except Exception:
        return '?'


def bw_rts_component():
    try:
        return unreal.RelativeTransformSpace.RTS_COMPONENT
    except Exception:
        return None


def bw_burrower_class():
    c = getattr(unreal, 'BurrowerCharacter', None)
    if c is None:
        c = unreal.load_class(None, '/Script/Aura.BurrowerCharacter')
    return c


def bw_obj_types():
    ot = unreal.ObjectTypeQuery
    st = getattr(ot, 'ECC_WORLD_STATIC', None) or getattr(ot, 'OBJECT_TYPE_QUERY1')
    dy = getattr(ot, 'ECC_WORLD_DYNAMIC', None) or getattr(ot, 'OBJECT_TYPE_QUERY2')
    return [st, dy]


def bw_engine():
    return unreal.find_object(None, '/Engine/Transient.UnrealEdEngine_0')


def bw_play_settings():
    return unreal.get_default_object(unreal.load_class(None, '/Script/UnrealEd.LevelEditorPlaySettings'))


def bw_settings_cdo():
    cls = unreal.load_class(None, BW_SETTINGS_CLASS)
    return unreal.get_default_object(cls) if cls else None


def bw_tl_get(obj, names):
    return json.loads(unreal.ToolsetLibrary.get_object_properties(obj, names))


def bw_tl_set(obj, values):
    return unreal.ToolsetLibrary.set_object_properties(obj, json.dumps(values))


def bw_class_path(c):
    try:
        return c.get_path_name() if c is not None else None
    except Exception:
        return str(c)


def bw_read_settings(cdo):
    out = {}
    for k in BW_SETTINGS_KEYS:
        try:
            v = cdo.get_editor_property(k)
            if k == 'AllowedMaps':
                v = [str(x) for x in v]
            out[k] = v
        except Exception as e:
            out[k] = 'ERROR %r' % e
    try:
        out['BurrowerClass'] = bw_class_path(cdo.get_editor_property('BurrowerClass'))
    except Exception as e:
        out['BurrowerClass'] = 'ERROR %r' % e
    return out


def bw_restore_settings(cdo, orig):
    """Puts the UBurrowerSettings CDO values back (in memory, never saved)."""
    done = []
    for k, v in orig.items():
        if isinstance(v, str) and v.startswith('ERROR'):
            continue
        try:
            if k == 'BurrowerClass':
                cls = unreal.load_class(None, v) if v else None
                bw_set(cdo, 'BurrowerClass', cls)
            elif k == 'AllowedMaps':
                bw_set(cdo, 'AllowedMaps', list(v))
            else:
                bw_set(cdo, k, v)
            done.append(k)
        except Exception as e:
            done.append('%s FAILED %r' % (k, e))
    return done


def bw_local_pc(w):
    try:
        pc = unreal.GameplayStatics.get_player_controller(w, 0)
        if pc and pc.is_local_controller():
            return pc
    except Exception:
        pass
    return None


def bw_pid_of_pawn(p):
    try:
        ps = bw_get(p, 'player_state')
        if ps is None:
            return None
        return int(bw_get(ps, 'player_id', 'PlayerId'))
    except Exception:
        return None


def bw_ism_tiles(ism):
    """{(round(x/10), round(y/10)): (x, y, z)} of every instance (world space, z = pillar top)."""
    out = {}
    try:
        n = ism.get_instance_count()
    except Exception:
        return None
    for i in range(n):
        try:
            r = ism.get_instance_transform(i, True)
        except Exception:
            continue
        xf = r[1] if isinstance(r, tuple) else r
        if xf is None:
            continue
        p = bw_vec(xf.translation)
        out[(int(round(p[0] / 10.0)), int(round(p[1] / 10.0)))] = p
    return out


def bw_near_tile(tiles, pos, tol):
    """True if a tile of tiles ({key: (x, y, z)}) lies within tol cm (horizontal) of pos."""
    kx, ky = int(round(pos[0] / 10.0)), int(round(pos[1] / 10.0))
    r = int(math.ceil(tol / 10.0))
    for dx in range(-r, r + 1):
        for dy in range(-r, r + 1):
            q = tiles.get((kx + dx, ky + dy))
            if q is not None and math.hypot(q[0] - pos[0], q[1] - pos[1]) <= tol:
                return True
    return False


def bw_match_actor(actors, loc, tol):
    """The actor of {key: actor} whose location is nearest to loc, within tol cm (replicated locations may be quantized)."""
    best = None
    for a in actors.values():
        try:
            d = bw_len(bw_sub(bw_vec(a.get_actor_location()), loc))
        except Exception:
            continue
        if d <= tol and (best is None or d < best[0]):
            best = (d, a)
    return best[1] if best else None


def bw_meminfo_gb():
    try:
        with open('/proc/meminfo') as f:
            for line in f:
                if line.startswith('MemAvailable:'):
                    return round(int(line.split()[1]) / 1048576.0, 1)
    except Exception:
        pass
    return None


def bw_find_log():
    try:
        d = os.path.abspath(unreal.Paths.project_log_dir())
    except Exception:
        return None
    p = os.path.join(d, 'Aura.log')
    if os.path.isfile(p):
        return p
    logs = [x for x in glob.glob(os.path.join(d, '*.log')) if 'backup' not in os.path.basename(x)]
    return max(logs, key=os.path.getmtime) if logs else None


def bw_has(obj, name):
    try:
        return obj is not None and callable(getattr(obj, name, None))
    except Exception:
        return False


def bw_has_my_player_state(pawn):
    """True when pawn's PlayerState is an AMyPlayerState (what AMyCharPlayer's IMyPlayerInterface functions read). A
    character whose controller possesses something else (the pilot: the ship) has none: APawn::UnPossessed clears it.
    Without the MyPlayerState Python class any PlayerState counts (the property read itself is safe)."""
    try:
        ps = bw_get(pawn, 'player_state') if pawn is not None else None
    except Exception:
        return False
    if ps is None:
        return False
    cls = getattr(unreal, 'MyPlayerState', None)
    return bw_is_a(ps, cls) if cls is not None else True


def bw_call(obj, name, *args, **kw):
    """obj.name(*args); kw 'default' when obj has no such method (an older build, the airship C++ missing) or it raises.
    A PlayerState-backed IMyPlayerInterface function (BW_PLAYER_STATE_FNS) is never called on a pawn without an
    AMyPlayerState: the C++ dereferences null there and the editor crashes (no Python exception to catch)."""
    if name in BW_PLAYER_STATE_FNS and not bw_has_my_player_state(obj):
        return kw.get('default')
    try:
        f = getattr(obj, name, None) if obj is not None else None
    except Exception:
        f = None
    if f is None:
        return kw.get('default')
    try:
        return f(*args)
    except Exception:
        return kw.get('default')


def bw_load_cls(attr, path):
    c = getattr(unreal, attr, None)
    if c is None:
        try:
            c = unreal.load_class(None, path)
        except Exception:
            c = None
    return c


def bw_is_a(a, cls):
    if a is None or cls is None:
        return False
    try:
        return isinstance(a, cls) if isinstance(cls, type) else unreal.MathLibrary.class_is_child_of(a.get_class(), cls)
    except Exception:
        return False


# =====================================================================================================================
# The run
# =====================================================================================================================

class BwRun(object):

    def __init__(self, cfg):
        self.cfg = cfg
        self.T = cfg['timeline']
        self.M = cfg['move']
        self.S = cfg['sampling']
        self.TH = cfg['thresholds']
        self.D = cfg['damage']
        self.B = cfg['bones']
        self.out_dir = cfg['out_dir']
        self.result_path = os.path.join(self.out_dir, 'pie_result.json')
        self.log_path = os.path.join(self.out_dir, 'pie_log.txt')
        self.restore_path = os.path.join(self.out_dir, 'pie_restore.json')
        self.shot_dir = os.path.join(self.out_dir, 'pie_shots', cfg['run_name'])
        self.xgrab_dir = os.path.join(self.out_dir, 'xgrab')
        self.R = {'script': BW_SCRIPT_VERSION, 'run_name': cfg['run_name'], 'config': cfg, 'armed_wall': time.time(),
                  'armed_utc': time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime()), 'done': False, 'reason': None,
                  'phase': 'arming', 'checks': {}, 'events': [], 'errors': [], 'samples': [], 'shots': [],
                  'restore': {}, 'log_scan': {}, 'series': {}, 'players': {}, 'preflight': []}
        self.done = False
        self.ended = False
        self.handle = None
        self.phase = 'arming'
        self.phase_t0 = 0.0
        self.now = 0.0
        self.started = False
        self.session_real = None
        self.last_write = 0.0
        self.last_log_scan = 0.0
        self.log_file = None
        self.log_offset = 0
        self.user_play = False
        self.err_count = 0
        self.captures = 0
        self.cap_res = {}
        self.cap_dead = set()
        self.shot_done = set()
        self.orig = {}
        self.bcls = None
        self.ia = None
        self.health_attr = None
        self.maxhealth_attr = None
        self.rts_comp = None
        self.rig = None
        self.paths = []
        self.players = {}          # pid -> {'lane', 'hold', 'hover', 'first_pawn_t'}
        self.flying = set()
        self.burrowers = {'server': {}, 'client': {}}   # role -> path -> rec
        self.rotor_hist = {'server': [], 'client': []}
        self.platforms = {'server': {}, 'client': {}}   # role -> key -> rec
        self.platform_list_t = {'server': -99.0, 'client': -99.0}
        self.platform_actors = {'server': {}, 'client': {}}
        self.next = {}
        self.wall_last = None
        self.game_last = None
        self.fps = None
        self.spawn = {}
        self.kill = {}
        self.respawn = {}
        self.damage = {}
        self.tile_eval_pending = False
        self.missing_restarted = set()
        self.ws = []
        self.sw = None
        self.cw = None
        # turns variant (all off by default)
        self.kill_in_follow = bool(cfg.get('kill_during_follow'))
        self.recording = bool(cfg.get('record_head_path')) or self.kill_in_follow
        self.check_order = list(BW_CHECK_ORDER)
        if self.recording:
            self.check_order += BW_PATH_CHECKS
        if self.kill_in_follow:
            self.check_order += BW_DEATH_CHECKS
        if self.recording:
            self.check_order += BW_STABLE_CHECKS
        lc = cfg.get('landing_check')
        self.landing_on = self.kill_in_follow if lc is None else bool(lc)
        if self.landing_on:
            self.check_order += BW_LANDING_CHECKS
        self.check_order += BW_LOG_CHECKS
        # orbit variant (off by default): setup, a, then p, r / q / s per orbit.parts, o; no follow / cut / damage / kill
        self.O = cfg.get('orbit') or {}
        self.orbit_on = bool(self.O.get('enabled'))
        self.extra_off = {}        # orbit variant: switched-on extra checks left out of this run, and why
        if self.orbit_on:
            parts = [p for p in (self.O.get('parts') or []) if p in BW_ORBIT_CHECKS]
            skip = set() if self.O.get('match_ship', True) else {'t_match_ship'}
            order = [k for p in parts for k in BW_ORBIT_CHECKS[p] if k not in skip]
            # u / v (2026-11-29c) right after the check they follow, when their switch is on; u needs a client world
            # (the server copy circling the client player, out of the listen host's view): a solo run leaves it out
            pl = cfg.get('play') or {}
            solo = pl.get('net_mode') == 'PIE_Standalone' or int(pl.get('num_clients') or 1) < 2
            for key, flag, after, need_client in BW_ORBIT_EXTRA:
                if not self.O.get(flag):
                    continue
                if need_client and solo:
                    self.extra_off[key] = 'no client world (solo run): skipped'
                elif after not in order:
                    self.extra_off[key] = '%s is not in this run (orbit.parts %s)' % (after, parts)
                else:
                    order.insert(order.index(after) + 1, key)
            self.check_order = ['setup', 'a_spawn'] + order + BW_LOG_CHECKS
            self.R['orbit_extra_off'] = self.extra_off
        self.ow = None             # the active orbit sampling window (orbit_sample)
        self.orbit_names = None    # BW_ORBIT_STATE key -> resolved property name or False
        self.orbit_last = {}       # pid -> (centre, radius) of its Burrower's last server sample (shots)
        self.orbit_parts = []
        self.free_pids = set()     # players the harness no longer steers (the pilot, then the deck rider)
        self.P = {}
        self.Q = {}
        self.SB = {}
        self.batches = []          # orbit variant: UMyHexBridgeSubsystem batch log lines ('Bridged N new platforms ...')
        self.DG = None             # orbit variant: player diagnostics + keep-alive state (diag_tick), None until started
        self.U = {}                # u_circle_pose: the client player's Burrower in p's window (u_step)
        self.V = {}                # v_spawn_ship: the ship-borne spawn cases (ph_ship_v)
        self.TB = {'t': -1e9, 'cls': None, 'list': [], 'bounds': {}}   # orbit variant: live bridges for the tick expectation
        if self.orbit_on:
            self.R['player_deaths'] = []
            self.R['player_health_drops'] = []
            self.R['keep_alive'] = {}
        self.bcost_names = None    # BW_BRIDGE_COST key -> resolved property name or False
        self.R['check_order'] = self.check_order
        self.fly_speed = {}        # pawn path -> max_fly_speed set by ensure_flying
        self.pf_names = None       # BW_PF_PROPS key -> resolved property name or False (missing), resolved once
        self.headpath_written = None
        self.path_evals = {}       # rec key -> path_eval_rec output (j, k)

    # ------------------------------------------------------------------ output

    def line(self, level, msg):
        txt = '%s: %s' % (level, msg)
        stamp = '[%s g=%.1f %s]' % (time.strftime('%H:%M:%S'), self.now, self.phase)
        try:
            with open(self.log_path, 'a') as f:
                f.write(stamp + ' ' + txt + '\n')
        except Exception:
            pass
        if self.phase in ('arming', 'preflight'):
            print(txt)
        return txt

    def event(self, kind, **data):
        e = {'t': round(self.now, 2), 'phase': self.phase, 'kind': kind}
        e.update(data)
        if len(self.R['events']) < 600:
            self.R['events'].append(e)
        return e

    def err(self, where):
        self.err_count += 1
        if len(self.R['errors']) < 80:
            self.R['errors'].append('g=%.2f %s %s: %s' % (self.now, self.phase, where, traceback.format_exc()[-700:]))

    def check(self, key, status, summary, data=None):
        self.R['checks'][key] = {'status': status, 'summary': summary, 'data': data or {}, 't': round(self.now, 2)}
        self.line(bw_status_word(status), '%s %s' % (key, summary))
        self.write(force=True)

    def write(self, force=False):
        if not force and time.time() - self.last_write < self.S['write_wall_s']:
            return
        self.last_write = time.time()
        self.R['phase'] = self.phase
        self.R['game_t'] = round(self.now, 2)
        self.R['fps_est'] = self.fps
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            with open(self.result_path + '.tmp', 'w') as f:
                json.dump(self.R, f, default=str, indent=1)
            os.replace(self.result_path + '.tmp', self.result_path)
        except Exception:
            pass

    # ------------------------------------------------------------------ arming

    def preflight(self, arm):
        """Read-only checks. Returns False when the run must not start. With arm=True it also changes the in-memory
        settings it needs (recorded in self.orig)."""
        P = self.R['preflight']
        ok = True

        def note(level, msg):
            P.append(self.line(level, msg))

        os.makedirs(self.out_dir, exist_ok=True)
        # project and PIE
        try:
            pdir = os.path.abspath(unreal.Paths.project_dir())
        except Exception:
            pdir = '?'
        if self.cfg['expected_project_dir_contains'] not in pdir:
            note('FAIL', 'the editor runs project %s, not the Burrower clone (%s); refusing to run' % (pdir, self.cfg['expected_project_dir_contains']))
            return False
        note('INFO', 'project %s' % pdir)
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if les.is_in_play_in_editor():
            note('FAIL', 'PIE is already running (maybe the user plays): stop it first, then arm again')
            return False
        try:
            ew = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
            wpath = ew.get_path_name() if ew else '?'
        except Exception:
            wpath = '?'
        mapname = self.cfg['map'].split('/')[-1]
        if not wpath.startswith(self.cfg['map'] + '.'):
            note('FAIL', 'the editor world is %s, not %s: relaunch with harness/launch.sh %s' % (wpath, self.cfg['map'], self.cfg['map']))
            ok = False
        else:
            note('PASS', 'editor map %s' % wpath)
        # C++ classes
        try:
            self.bcls = bw_burrower_class()
            note('PASS' if self.bcls else 'FAIL', 'class BurrowerCharacter %s' % ('found' if self.bcls else 'missing (C++ not built?)'))
            ok = ok and bool(self.bcls)
        except Exception as e:
            note('FAIL', 'BurrowerCharacter class: %r (build AuraEditor first)' % e)
            ok = False
        try:
            self.rts_comp = bw_rts_component()
            if self.rts_comp is None:
                note('WARN', 'unreal.RelativeTransformSpace missing: component space is computed from world space')
        except Exception:
            pass
        # settings
        cdo = None
        try:
            cdo = bw_settings_cdo()
        except Exception as e:
            note('FAIL', 'UBurrowerSettings CDO: %r' % e)
        if cdo is None:
            note('FAIL', 'UBurrowerSettings not found (/Script/Aura.BurrowerSettings)')
            return False
        sett = bw_read_settings(cdo)
        self.R['settings_before'] = sett
        note('INFO', 'BurrowerSettings %s' % json.dumps(sett, default=str))
        cls_path = sett.get('BurrowerClass')
        use_cls = None
        if not cls_path or str(cls_path).startswith('ERROR'):
            alt = self.cfg['settings'].get('burrower_class_if_unset')
            try:
                use_cls = unreal.load_class(None, alt) if alt else None
            except Exception:
                use_cls = None
            if use_cls:
                note('WARN', 'Burrower Class is not set in Project Settings > Game > Burrower (EDITOR_SESSION step 7); this run sets it in memory to %s' % alt)
            else:
                note('FAIL', 'Burrower Class is not set and %s does not load: create BP_Burrower first (step 6/7)' % alt)
                ok = False
        else:
            try:
                use_cls = unreal.load_class(None, cls_path)
            except Exception:
                use_cls = None
            note('PASS' if use_cls else 'FAIL', 'Burrower Class %s %s' % (cls_path, 'loads' if use_cls else 'does not load'))
            ok = ok and bool(use_cls)
        # BP_Burrower defaults
        if use_cls:
            try:
                bcdo = unreal.get_default_object(use_cls)
                mesh = bw_get(bcdo, 'mesh')
                sk = None
                anim = None
                try:
                    sk = mesh.get_skeletal_mesh_asset()
                except Exception:
                    sk = bw_get(mesh, 'skeletal_mesh_asset')
                anim = bw_get(mesh, 'anim_class')
                info = {'mesh': bw_class_path(sk), 'anim_class': bw_class_path(anim),
                        'use_mesh_ragdoll_fallback': bw_get(bcdo, 'use_mesh_ragdoll_fallback'),
                        'refresh_bones_on_server': bw_get(bcdo, 'refresh_bones_on_server'),
                        'rotor_spin_speed': bw_get(bcdo, 'rotor_spin_speed'), 'life_span': bw_get(bcdo, 'life_span'),
                        'character_class': str(bw_get(bcdo, 'character_class'))}
                try:
                    hbc = bw_get(bcdo, 'health_bar_widget_component')
                    try:
                        wc = hbc.get_widget_class() if hbc else None
                    except Exception:
                        wc = bw_get(hbc, 'widget_class')
                    info['health_bar_widget'] = bw_class_path(wc)
                except Exception:
                    info['health_bar_widget'] = '?'
                self.R['burrower_bp'] = info
                note('PASS' if sk else 'FAIL', 'BP_Burrower mesh %s' % info['mesh'])
                note('PASS' if anim else 'WARN', 'BP_Burrower anim class %s%s' % (info['anim_class'], '' if anim else ' (no ABP: wave/rotor/pipes checks will fail)'))
                note('INFO', 'BP_Burrower defaults %s' % json.dumps(info, default=str))
                ok = ok and bool(sk)
            except Exception as e:
                note('WARN', 'could not read the BP_Burrower defaults: %r' % e)
        # GameMode class info (spawns need it)
        try:
            ew = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
            gm_cls = bw_get(ew.get_world_settings(), 'default_game_mode')
            gm_cdo = unreal.get_default_object(gm_cls) if gm_cls else None
            dai = bw_get(gm_cdo, 'da_my_enemy_character_class_info', 'DA_MyEnemyCharacterClassInfo') if gm_cdo else None
            if gm_cls is None:
                note('INFO', 'the map has no GameMode override (the project default is used); the class info is checked again in PIE')
            else:
                note('PASS' if dai else 'WARN', 'map GameMode %s, DA_MyEnemyCharacterClassInfo %s%s' % (bw_class_path(gm_cls), bw_class_path(dai), '' if dai else ' (spawns are refused without it)'))
        except Exception as e:
            note('WARN', 'could not read the map GameMode: %r' % e)
        # player BP debug death
        try:
            pcls = unreal.load_class(None, self.cfg['player_bp_class'])
            dd = bw_get(unreal.get_default_object(pcls), 'debug_die_after_begin_play_seconds', 'DebugDieAfterBeginPlaySeconds')
            note('PASS' if not dd else 'WARN', '%s DebugDieAfterBeginPlaySeconds = %s%s' % (self.cfg['player_bp_class'], dd, '' if not dd else ' (players die after that many seconds: the spawner pauses; set it to 0 in BP_MyCharMech)'))
        except Exception as e:
            note('WARN', 'could not read the player BP: %r' % e)
        # assets the test uses
        try:
            self.ia = unreal.load_asset(self.D['input_action'])
            note('PASS' if self.ia else 'WARN', 'input action %s %s' % (self.D['input_action'], 'loads' if self.ia else 'missing (no gunfire, GE fallback only)'))
        except Exception as e:
            note('WARN', 'input action: %r' % e)
        try:
            ge = unreal.load_class(None, self.D['fallback_ge'])
            note('PASS' if ge else 'WARN', 'fallback damage GE %s %s' % (self.D['fallback_ge'], 'loads' if ge else 'missing'))
        except Exception as e:
            note('WARN', 'fallback GE: %r' % e)
        try:
            self.health_attr = unreal.GameplayAttribute()
            self.health_attr.import_text('(AttributeName="Health",Attribute=/Script/Aura.MyAttributeSet:Health,AttributeOwner="/Script/CoreUObject.Class\'/Script/Aura.MyAttributeSet\'")')
            self.maxhealth_attr = unreal.GameplayAttribute()
            self.maxhealth_attr.import_text('(AttributeName="MaxHealth",Attribute=/Script/Aura.MyAttributeSet:MaxHealth,AttributeOwner="/Script/CoreUObject.Class\'/Script/Aura.MyAttributeSet\'")')
        except Exception as e:
            note('WARN', 'GameplayAttribute import: %r' % e)
        # rig info
        try:
            with open(self.cfg['rig_info_json']) as f:
                self.rig = json.load(f)
            note('PASS', 'rig info: %d pipe chains' % len(self.rig.get('chains', [])))
        except Exception as e:
            self.rig = {'chains': []}
            note('WARN', 'rig info %s not readable (%r): pipe check skipped' % (self.cfg['rig_info_json'], e))
        # play settings
        try:
            ps = bw_tl_get(bw_play_settings(), ['PlayNetMode', 'PlayNumberOfClients', 'RunUnderOneProcess'])
            self.R['play_settings_before'] = ps
            want = self.cfg['play']
            good = (str(ps.get('PlayNetMode')).endswith(want['net_mode']) and int(ps.get('PlayNumberOfClients', 0)) == int(want['num_clients'])
                    and bool(ps.get('RunUnderOneProcess')) == bool(want['run_under_one_process']))
            note('PASS' if good else 'WARN', 'play settings %s%s' % (ps, '' if good else ' (expected %s/%s/%s: run bw_ini_playmode.sh set with the editor closed%s)' % (
                want['net_mode'], want['num_clients'], want['run_under_one_process'], '; this run sets them in memory' if want['force_in_memory'] else '')))
        except Exception as e:
            note('WARN', 'play settings unreadable: %r' % e)
        # engine, memory, level, log
        try:
            self.R['engine_before'] = bw_tl_get(bw_engine(), ['bUseFixedFrameRate', 'FixedFrameRate'])
        except Exception as e:
            note('WARN', 'UnrealEdEngine_0 fixed frame rate unreadable: %r' % e)
        mem = bw_meminfo_gb()
        note('PASS' if (mem is None or mem >= 3.0) else 'WARN', 'MemAvailable %s GB%s' % (mem, '' if (mem is None or mem >= 3.0) else ' (low: the PC froze before at < 3 GB)'))
        try:
            eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
            temps = [a.get_actor_label() for a in eas.get_all_level_actors() if 'TEMP_' in a.get_actor_label()]
            note('INFO' if not temps else 'WARN', 'TEMP_ actors in the level: %s' % temps)
        except Exception as e:
            note('WARN', 'level actors: %r' % e)
        self.log_file = bw_find_log()
        note('PASS' if self.log_file else 'WARN', 'editor log %s' % self.log_file)
        if self.orbit_on:
            self.orbit_preflight(note, use_cls)
        if not arm or not ok:
            return ok

        # ---- in-memory changes (recorded for the restore)
        self.orig = {'settings': sett, 'armed_wall': time.time(), 'log_file': self.log_file}
        try:
            changes = {}
            for k in ('bEnabled', 'FirstSpawnDelay', 'SpawnInterval'):
                if k in self.cfg['settings']:
                    bw_set(cdo, k, self.cfg['settings'][k])
                    changes[k] = self.cfg['settings'][k]
            if (not cls_path or str(cls_path).startswith('ERROR')) and use_cls:
                bw_set(cdo, 'BurrowerClass', use_cls)
                changes['BurrowerClass'] = bw_class_path(use_cls)
            amaps = sett.get('AllowedMaps') or []
            if amaps and isinstance(amaps, list) and mapname not in amaps and self.cfg['settings'].get('allow_map_if_filtered'):
                bw_set(cdo, 'AllowedMaps', list(amaps) + [mapname])
                changes['AllowedMaps'] = list(amaps) + [mapname]
            self.R['settings_changes'] = changes
            self.R['settings_during'] = bw_read_settings(cdo)
            note('INFO', 'BurrowerSettings (memory only) %s' % json.dumps(changes, default=str))
        except Exception as e:
            note('FAIL', 'could not change UBurrowerSettings in memory: %r' % e)
            return False
        try:
            want = self.cfg['play']
            if want.get('force_in_memory'):
                self.orig['play'] = self.R.get('play_settings_before')
                bw_tl_set(bw_play_settings(), {'PlayNetMode': want['net_mode'], 'PlayNumberOfClients': int(want['num_clients']),
                                               'RunUnderOneProcess': bool(want['run_under_one_process'])})
                self.R['play_settings_during'] = bw_tl_get(bw_play_settings(), ['PlayNetMode', 'PlayNumberOfClients', 'RunUnderOneProcess'])
                note('INFO', 'play settings in memory %s' % self.R['play_settings_during'])
        except Exception as e:
            note('WARN', 'could not set the play settings in memory: %r' % e)
        try:
            self.orig['engine'] = self.R.get('engine_before')
            if self.cfg.get('fixed_frame_rate'):
                bw_tl_set(bw_engine(), {'bUseFixedFrameRate': True, 'FixedFrameRate': float(self.cfg['fixed_frame_rate'])})
                note('INFO', 'fixed frame rate %s (game time locked even when the editor is on a hidden workspace)' % self.cfg['fixed_frame_rate'])
        except Exception as e:
            note('WARN', 'could not set the fixed frame rate: %r' % e)
        try:
            self.orig['cvar_debug_rotor_box'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Burrower.DebugRotorBox')
        except Exception:
            self.orig['cvar_debug_rotor_box'] = 0
        if self.orbit_on:
            # Aura.Burrower.DebugOrbit is set during the orbit parts (orbit.debug_orbit) and put back at the end
            try:
                self.orig['cvar_debug_orbit'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Burrower.DebugOrbit')
            except Exception:
                self.orig['cvar_debug_orbit'] = 0
        # The airship round 2 team match runs on StartupMap by default (UMyMatchSettings::MatchMaps): listen PIE would
        # wait for players, start both on ship decks and the Burrower would skip them (ship-borne). This test is about the
        # race, so the match is off for the run (read at InitGame); 'match_enable' None leaves it alone. On a build
        # without the CVar the command does nothing and the read gives 0.
        if self.cfg.get('match_enable') is not None:
            try:
                self.orig['cvar_match_enable'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Match.Enable')
                unreal.SystemLibrary.execute_console_command(None, 'Aura.Match.Enable %d' % int(self.cfg['match_enable']))
                note('INFO', 'Aura.Match.Enable %d for the run (was %s)' % (int(self.cfg['match_enable']), self.orig['cvar_match_enable']))
            except Exception as e:
                note('WARN', 'could not set Aura.Match.Enable: %r' % e)
        if self.log_file:
            try:
                self.log_offset = os.path.getsize(self.log_file)
            except Exception:
                self.log_offset = 0
        self.orig['log_offset'] = self.log_offset
        try:
            with open(self.restore_path, 'w') as f:
                json.dump(self.orig, f, default=str, indent=1)
        except Exception as e:
            note('WARN', 'could not write %s: %r' % (self.restore_path, e))
        # TEMP capture actor (copied into both PIE worlds; removed after PIE)
        try:
            eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
            for a in eas.get_all_level_actors():
                if a.get_actor_label().startswith('TEMP_BW_'):
                    eas.destroy_actor(a)
            if self.cfg['shots']['enabled']:
                cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, unreal.Vector(0, -3000, 400))
                cap.set_actor_label(BW_TEMP_LABEL)
                cap.capture_component2d.set_editor_property('capture_every_frame', False)
                cap.capture_component2d.set_editor_property('capture_on_movement', False)
                note('INFO', 'placed %s in the editor level (never saved, removed after PIE)' % BW_TEMP_LABEL)
        except Exception as e:
            note('WARN', 'TEMP capture actor: %r (no scene captures)' % e)
            self.cfg['shots']['enabled'] = False
        os.makedirs(self.shot_dir, exist_ok=True)
        os.makedirs(self.xgrab_dir, exist_ok=True)
        return True

    def arm(self):
        self.phase = 'arming'
        try:
            with open(self.log_path, 'a') as f:
                f.write('\n==== %s %s armed %s\n' % (BW_SCRIPT_VERSION, self.cfg['run_name'], self.R['armed_utc']))
        except Exception:
            pass
        if not self.preflight(arm=True):
            self.check('setup', 'FAIL', 'preflight failed, PIE not started (see preflight lines)')
            self.restore_all()
            self.R['done'] = True
            self.R['reason'] = 'preflight failed'
            self.write(force=True)
            return False
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
        self.phase = 'wait_pie'
        self.R['phase'] = self.phase
        # the run's own bound method: a callback left from an older run can only ever tick that (ended) run
        self.handle = unreal.register_slate_post_tick_callback(self.tick)
        self.write(force=True)
        print('INFO: armed %s; PIE requested; results -> %s (bw_pie_report.py reads it)' % (self.cfg['run_name'], self.result_path))
        return True

    # ------------------------------------------------------------------ restore / finish

    def restore_all(self):
        rs = self.R['restore']
        try:
            unreal.SystemLibrary.execute_console_command(None, 'Aura.Burrower.DebugRotorBox %d' % int(self.orig.get('cvar_debug_rotor_box', 0) or 0))
            rs['cvar'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Burrower.DebugRotorBox')
        except Exception as e:
            rs['cvar'] = 'ERROR %r' % e
        if 'cvar_match_enable' in self.orig:
            try:
                unreal.SystemLibrary.execute_console_command(None, 'Aura.Match.Enable %d' % int(self.orig['cvar_match_enable']))
                rs['cvar_match_enable'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Match.Enable')
            except Exception as e:
                rs['cvar_match_enable'] = 'ERROR %r' % e
        if 'cvar_debug_orbit' in self.orig:
            try:
                unreal.SystemLibrary.execute_console_command(None, 'Aura.Burrower.DebugOrbit %d' % int(self.orig['cvar_debug_orbit'] or 0))
                rs['cvar_debug_orbit'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Burrower.DebugOrbit')
            except Exception as e:
                rs['cvar_debug_orbit'] = 'ERROR %r' % e
        if self.orig.get('log_gameplay_effects'):
            # player diagnostics raised LogGameplayEffects to Log; its compile-time default is Display (no [Core.Log] override)
            try:
                unreal.SystemLibrary.execute_console_command(None, 'log LogGameplayEffects %s' % self.orig['log_gameplay_effects'])
                rs['log_gameplay_effects'] = self.orig['log_gameplay_effects']
                self.orig['log_gameplay_effects'] = None
            except Exception as e:
                rs['log_gameplay_effects'] = 'ERROR %r' % e
        if self.orbit_on and self.Q.get('console_input'):
            try:
                self.console_input_clear()
                rs['airship_console_input_cleared'] = True
            except Exception:
                pass
        if self.orbit_on and self.Q.get('input_set'):
            try:
                bw_call(self.Q.get('ship'), 'debug_clear_input')
                rs['airship_input_cleared'] = True
            except Exception:
                pass
        if self.orbit_on and self.Q.get('scheme_set'):
            rs['airship_scheme_restored'] = self.ship_scheme_restore()
        try:
            if self.orig.get('settings'):
                rs['settings'] = bw_restore_settings(bw_settings_cdo(), self.orig['settings'])
                rs['settings_after'] = bw_read_settings(bw_settings_cdo())
        except Exception as e:
            rs['settings'] = 'ERROR %r' % e
        try:
            eng = self.orig.get('engine')
            if eng:
                bw_tl_set(bw_engine(), {'bUseFixedFrameRate': bool(eng.get('bUseFixedFrameRate', False)), 'FixedFrameRate': float(eng.get('FixedFrameRate', 30.0))})
                rs['engine'] = bw_tl_get(bw_engine(), ['bUseFixedFrameRate', 'FixedFrameRate'])
        except Exception as e:
            rs['engine'] = 'ERROR %r' % e
        try:
            pl = self.orig.get('play')
            if pl:
                bw_tl_set(bw_play_settings(), {'PlayNetMode': str(pl.get('PlayNetMode')), 'PlayNumberOfClients': int(pl.get('PlayNumberOfClients', 1)),
                                               'RunUnderOneProcess': bool(pl.get('RunUnderOneProcess', True))})
                rs['play'] = bw_tl_get(bw_play_settings(), ['PlayNetMode', 'PlayNumberOfClients', 'RunUnderOneProcess'])
        except Exception as e:
            rs['play'] = 'ERROR %r' % e
        try:
            os.replace(self.restore_path, self.restore_path + '.restored')
        except Exception:
            pass

    def finish(self, reason, stop=True):
        if self.done:
            return
        self.done = True
        self.R['reason'] = reason
        self.line('INFO', 'finishing: %s' % reason)
        try:
            self.scan_log(final=True)
        except Exception:
            self.err('scan_log')
        if 'o_no_attach_warning' in self.check_order and 'o_no_attach_warning' not in self.R['checks']:
            self.safe_eval('o_no_attach_warning', self.eval_attach_warning)
        if self.orbit_on:
            try:
                self.diag_finish()
            except Exception:
                self.err('diag_finish')
        for k in self.check_order:
            if k not in self.R['checks']:
                self.R['checks'][k] = {'status': 'SKIP', 'summary': 'not reached (%s)' % reason, 'data': {}, 't': round(self.now, 2)}
                self.line('WARN', '%s skipped: not reached (%s)' % (k, reason))
        if self.recording:
            try:
                self.write_headpath()
            except Exception:
                self.err('write_headpath')
        self.restore_all()
        stopped = False
        if stop:
            try:
                same = True
                if self.sw is not None and self.session_real is not None:
                    try:
                        same = unreal.GameplayStatics.get_real_time_seconds(self.sw) >= self.session_real - 0.5
                    except Exception:
                        same = False
                les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
                if les.is_in_play_in_editor():
                    if self.user_play or not same:
                        self.line('WARN', 'not stopping PIE: the log shows "Repeating last play command" or a new session (the user plays)')
                    else:
                        les.editor_request_end_play()
                        stopped = True
            except Exception:
                self.err('endplay')
        self.R['pie_stop_requested'] = stopped
        self.R['done'] = True
        self.R['finished_wall'] = time.time()
        summary = ['%s %s' % (bw_status_word(self.R['checks'][k]['status']), k) for k in self.check_order]
        self.line('INFO', 'summary: ' + ', '.join(summary))
        self.phase = 'post_end'
        self.post_end_wall = time.time()
        self.write(force=True)
        try:
            shutil.copyfile(self.result_path, os.path.join(self.out_dir, 'pie_result_%s_%s.json' % (self.cfg['run_name'], time.strftime('%Y%m%dT%H%M%S'))))
        except Exception:
            pass

    def post_end(self):
        """After finish: wait for PIE to go, then remove the TEMP_BW_ actor and unregister."""
        try:
            running = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).is_in_play_in_editor()
        except Exception:
            running = False
        if running and time.time() - self.post_end_wall < self.T['post_end_wall_s']:
            return
        removed = []
        if not running:
            try:
                eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
                for a in eas.get_all_level_actors():
                    if a.get_actor_label().startswith('TEMP_BW_'):
                        removed.append(a.get_actor_label())
                        eas.destroy_actor(a)
            except Exception:
                self.err('temp_remove')
            self.line('INFO', 'PIE ended; removed %s from the editor level (the level shows as modified: do not save it)' % removed)
        else:
            self.line('WARN', 'PIE still running %.0f s after the end (user session?): TEMP_BW_ actor left, run bw_pie_cleanup.py later' % self.T['post_end_wall_s'])
        self.R['temp_removed'] = removed
        self.ended = True
        self.write(force=True)
        try:
            unreal.unregister_slate_post_tick_callback(self.handle)
        except Exception:
            pass

    # ------------------------------------------------------------------ log

    def scan_log(self, final=False):
        if not self.log_file:
            return
        if not final and time.time() - self.last_log_scan < self.S['log_scan_wall_s']:
            return
        self.last_log_scan = time.time()
        try:
            size = os.path.getsize(self.log_file)
            if size < self.log_offset:
                self.log_offset = 0
            with open(self.log_file, 'rb') as f:
                f.seek(self.log_offset)
                data = f.read(min(size - self.log_offset, 64 * 1024 * 1024))
            # keep a partial last line for next time
            cut = data.rfind(b'\n')
            if cut < 0:
                return
            self.log_offset += cut + 1
            text = data[:cut].decode('utf-8', 'replace')
        except Exception:
            self.err('log_read')
            return
        L = self.R['log_scan']
        if self.orbit_on:
            # planner batches (server only; stamped with the game time of this scan, up to log_scan_wall_s late) and the
            # Burrower's touch lines, for s
            for ln in text.splitlines():
                if 'LogHexBridgeSubsystem' in ln and 'Bridged' in ln:
                    m = BW_BATCH_RE.search(ln)
                    b = {'t_scan': round(self.now, 2), 'phase': self.phase, 'line': ln[:400]}
                    if m:
                        v = [int(x) for x in m.groups()]
                        b.update({'new': v[0], 'total': v[1], 'burst': v[2], 'replanned': v[3], 'route': v[4], 'bypass': v[5],
                                  'branch': v[6], 'fallback': v[7], 'rescue': v[8], 'kept': v[9], 'spawned': v[10],
                                  'destroyed_replan': v[11], 'destroyed_revalidate': v[12]})
                    if len(self.batches) < 200:
                        self.batches.append(b)
                elif 'the whole bridge collapses' in ln and 'touched' in ln:
                    e = L.setdefault('bridge_touch', {'count': 0, 'lines': []})
                    e['count'] += 1
                    if len(e['lines']) < 20:
                        e['lines'].append(ln[:300])
        pats = {'user_play': 'Repeating last play command', 'burrower_spawn': 'LogBurrowerSpawn', 'burrower': 'LogBurrower:',
                'hit_actor': 'HitActor:', 'bridged': 'Bridged', 'no_playerstart': 'NO PLAYERSTART', 'ensure': 'Ensure condition failed',
                'assert': 'Assertion failed', 'control_rig': 'LogControlRig', 'error': 'Error:', 'python_error': 'LogPython: Error',
                'cannot_attach': 'cannot attach'}
        for ln in text.splitlines():
            for k, p in pats.items():
                if p in ln:
                    e = L.setdefault(k, {'count': 0, 'lines': []})
                    e['count'] += 1
                    if k == 'hit_actor' and 'Burrower' in ln:
                        L.setdefault('hit_burrower', {'count': 0, 'lines': []})
                        L['hit_burrower']['count'] += 1
                        if len(L['hit_burrower']['lines']) < 10:
                            L['hit_burrower']['lines'].append(ln[:300])
                    if k == 'cannot_attach' and 'BP_Burrower' in ln:   # check o
                        L.setdefault('cannot_attach_burrower', {'count': 0, 'lines': []})
                        L['cannot_attach_burrower']['count'] += 1
                        if len(L['cannot_attach_burrower']['lines']) < 10:
                            L['cannot_attach_burrower']['lines'].append(ln[:400])
                    if len(e['lines']) < 12:
                        e['lines'].append(ln[:300])
                    if k == 'user_play' and not self.user_play:
                        self.user_play = True
                        self.line('WARN', 'the log shows "Repeating last play command": the user pressed Play; this run will not stop PIE')

    # ------------------------------------------------------------------ world state

    def players_in(self, w):
        """{pid: pawn} for the player pawns in world w (PlayerArray, then any non-Burrower character with a PlayerState)."""
        out = {}
        try:
            gs = unreal.GameplayStatics.get_game_state(w)
            for ps in list(bw_get(gs, 'player_array', default=[]) or []):
                try:
                    p = ps.get_pawn()
                    if p is not None and not self.is_burrower(p):
                        out[int(bw_get(ps, 'player_id', 'PlayerId'))] = p
                except Exception:
                    continue
        except Exception:
            pass
        try:
            for c in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Character):
                if c is None or self.is_burrower(c):
                    continue
                pid = bw_pid_of_pawn(c)
                if pid is not None and pid not in out:
                    out[pid] = c
        except Exception:
            pass
        return out

    def is_burrower(self, a):
        try:
            return isinstance(a, self.bcls) if isinstance(self.bcls, type) else unreal.MathLibrary.class_is_child_of(a.get_class(), self.bcls)
        except Exception:
            return False

    def world_burrowers(self, role, w):
        """Registers new Burrowers of world w, drops gone ones; returns {path: rec} (alive or dead)."""
        recs = self.burrowers[role]
        seen = set()
        try:
            actors = list(unreal.GameplayStatics.get_all_actors_of_class(w, self.bcls))
        except Exception:
            actors = []
        for b in actors:
            try:
                key = b.get_path_name()
            except Exception:
                continue
            seen.add(key)
            if key not in recs:
                recs[key] = self.register_burrower(role, b, key)
            recs[key]['actor'] = b
        for key, rec in recs.items():
            if key not in seen and not rec.get('gone'):
                rec['gone'] = True
                rec['gone_t'] = self.now
                self.event('burrower_gone', role=role, name=rec['name'])
        return recs

    def register_burrower(self, role, b, key):
        rec = {'name': b.get_name(), 'key': key, 'actor': b, 'first_t': self.now, 'role': role, 'missing_bones': [],
               'rest': {}, 'lateral': [], 'rotor': [], 'pipes': {}, 'dist': [], 'health': [], 'dead_t': None}
        try:
            mesh = bw_get(b, 'mesh')
            rec['mesh'] = mesh
            # orbit variant: the server copies keep the class default (the C++ decides when the server refreshes bones)
            keep = self.orbit_on and role == 'server' and bool(self.O.get('server_default_tick'))
            if keep and mesh is not None:
                rec['tick_option_before'] = bw_enum_name(bw_get(mesh, 'visibility_based_anim_tick_option'))
                rec['tick_forced'] = False
            elif self.cfg['force_refresh_bones'] and mesh is not None:
                rec['tick_option_before'] = str(bw_get(mesh, 'visibility_based_anim_tick_option'))
                bw_set(mesh, 'visibility_based_anim_tick_option', unreal.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)
                rec['tick_forced'] = True
        except Exception:
            self.err('register_mesh')
        try:
            rb = bw_get(b, 'rotor_box')
            rec['rotor_box'] = rb
            rec['rotor_extent'] = bw_vec(rb.get_scaled_box_extent()) if rb else (106.0, 156.0, 156.0)
        except Exception:
            rec['rotor_box'] = None
            rec['rotor_extent'] = (106.0, 156.0, 156.0)
        names = list(self.B['body']) + [self.B['rotor']]
        for ch in (self.rig or {}).get('chains', []):
            names += [ch['bones'][0], ch['end_bone']] + self.pipe_mids(ch)
        rec['bones'] = []
        mesh = rec.get('mesh')
        cache = {}
        for n in names:
            try:
                if mesh is not None and mesh.get_bone_index(n) >= 0:
                    rec['bones'].append(n)
                    g = self.ref_global(mesh, n, cache)
                    if g is not None:
                        rec['rest'][n] = (bw_vec(g.translation), bw_quat(g.rotation))
                else:
                    rec['missing_bones'].append(n)
            except Exception:
                rec['missing_bones'].append(n)
        if rec['missing_bones']:
            self.line('WARN', '%s %s: bones missing on the mesh: %s' % (role, rec['name'], rec['missing_bones'][:12]))
        try:
            rec['target_pid'] = self.target_pid(b)
        except Exception:
            rec['target_pid'] = None
        if self.recording:
            rec['path'] = []
            rec['death_t'] = None
            rec['death_base'] = None
            cfgv = {}
            missing = []
            for k, (names, dflt) in BW_PF_CFG.items():
                v = bw_get(b, *names)
                if v is None:
                    missing.append(names[0])
                    v = dflt
                cfgv[k] = v
            rec['pf_cfg'] = cfgv
            rec['pf_cfg_missing'] = missing
            if missing:
                self.line('WARN', '%s %s: ABurrowerCharacter has no %s (old C++?): the fixed-interface defaults are used for the expected values' % (role, rec['name'], missing))
        self.event('burrower_seen', role=role, name=rec['name'], target_pid=rec['target_pid'],
                   loc=bw_r(bw_vec(b.get_actor_location())), rest_rotor=bw_r(rec['rest'].get(self.B['rotor'], (None,))[0]) if rec['rest'].get(self.B['rotor']) else None)
        return rec

    def ref_global(self, mesh, name, cache):
        """Component-space reference pose transform of a bone (local ref transforms composed up the parents)."""
        if name in cache:
            return cache[name]
        cache[name] = None
        idx = mesh.get_bone_index(name)
        if idx is None or idx < 0:
            return None
        local = mesh.get_ref_pose_transform(idx)
        parent = str(mesh.get_parent_bone(name))
        g = local
        if parent and parent != 'None':
            pg = self.ref_global(mesh, parent, cache)
            if pg is not None:
                g = local.multiply(pg)
        cache[name] = g
        return g

    @staticmethod
    def pipe_mids(ch):
        bones = ch['bones']
        if len(bones) < 3:
            return list(bones[1:])
        return list(dict.fromkeys([bones[len(bones) // 3], bones[(2 * len(bones)) // 3]]))

    def target_pid(self, b):
        tp = None
        try:
            tp = b.get_target_player()
        except Exception:
            tp = bw_get(b, 'target_player')
        return bw_pid_of_pawn(tp) if tp is not None else None

    def alive_burrowers(self, role):
        out = []
        for rec in self.burrowers[role].values():
            b = rec.get('actor')
            if rec.get('gone') or not bw_valid(b):
                continue
            try:
                if b.is_burrower_dead():
                    continue
            except Exception:
                pass
            out.append(rec)
        return out

    def own_burrower(self, role, pid):
        """The living Burrower that follows player pid in this world, else any living one, else (after KillAll) a dead
        one that still exists, preferring the one that followed pid."""
        al = self.alive_burrowers(role)
        for rec in al:
            try:
                rec['target_pid'] = self.target_pid(rec['actor'])
            except Exception:
                pass
            if rec.get('target_pid') == pid:
                return rec
        if al:
            return al[0]
        dead = [r for r in self.burrowers[role].values() if not r.get('gone') and bw_valid(r.get('actor'))]
        for rec in dead:
            if rec.get('target_pid') == pid:
                return rec
        return dead[0] if dead else None

    def bone_world(self, rec, name):
        try:
            return bw_vec(rec['mesh'].get_bone_transform(name).translation)
        except Exception:
            return None

    def comp_xf(self, rec, name):
        """(t, q) of a bone in component space."""
        mesh = rec['mesh']
        if self.rts_comp is not None:
            x = mesh.get_bone_transform(name, self.rts_comp)
            return bw_vec(x.translation), bw_quat(x.rotation)
        w = mesh.get_bone_transform(name)
        c = mesh.get_world_transform()
        return bw_vec(c.inverse_transform_location(w.translation)), bw_quat(w.rotation)  # UNVERIFIED fallback: rotation stays world

    def health(self, b):
        try:
            asc = unreal.AbilitySystemLibrary.get_ability_system_component(b)
            if asc is None:
                return None, None
            r = asc.get_gameplay_attribute_value(self.health_attr)
            h = r[0] if isinstance(r, tuple) else r
            r2 = asc.get_gameplay_attribute_value(self.maxhealth_attr)
            m = r2[0] if isinstance(r2, tuple) else r2
            return round(float(h), 2), round(float(m), 2)
        except Exception:
            return None, None

    def health_bar_percent(self, b):
        """Percent of the first UMG ProgressBar inside the Burrower's HealthBar widget (None if unreadable)."""
        try:
            hb = bw_get(b, 'health_bar')
            if hb is None:
                return None
            for pb in unreal.ObjectIterator(unreal.ProgressBar):
                o = pb
                for _ in range(5):
                    o = o.get_outer()
                    if o is None:
                        break
                    if o == hb:
                        return round(float(bw_get(pb, 'percent')), 3)
        except Exception:
            self.err('health_bar')
        return None

    def platforms_in(self, role, w):
        if self.now - self.platform_list_t[role] > 2.0:
            self.platform_list_t[role] = self.now
            d = {}
            try:
                for p in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.MyHexPlatform):
                    try:
                        l = bw_vec(p.get_actor_location())
                        d[(int(round(l[0] / 50.0)), int(round(l[1] / 50.0)), int(round(l[2] / 50.0)))] = p
                    except Exception:
                        continue
            except Exception:
                self.err('platforms')
            self.platform_actors[role] = d
        return self.platform_actors[role]

    # ------------------------------------------------------------------ the tick

    def tick(self, dt):
        if self.ended:
            return
        if self.done:
            self.post_end()
            return
        try:
            if time.time() - self.R['armed_wall'] > self.T['max_wall_s']:
                self.finish('wall-clock timeout %.0f s' % self.T['max_wall_s'])
                return
            try:
                ws = list(unreal.EditorLevelLibrary.get_pie_worlds(False))
            except Exception:
                ws = []
            if not ws:
                if self.started:
                    self.finish('PIE ended before the test finished (stopped by the user or a crash in the game)', stop=False)
                elif time.time() - self.R['armed_wall'] > self.T['pie_start_timeout_wall_s']:
                    self.finish('PIE did not start within %.0f s (no active level viewport?)' % self.T['pie_start_timeout_wall_s'], stop=False)
                return
            roles = {}
            for w in ws:
                roles.setdefault(bw_role(w), w)
            sw = roles.get('server') or roles.get('standalone') or ws[0]
            cw = roles.get('client')
            self.ws, self.sw, self.cw = ws, sw, cw
            self.now = float(unreal.GameplayStatics.get_time_seconds(sw))
            real = float(unreal.GameplayStatics.get_real_time_seconds(sw))
            if self.session_real is not None and real < self.session_real - 1.0:
                self.finish('a new PIE session started (not ours)', stop=False)
                return
            self.session_real = real
            if not self.started:
                self.started = True
                self.event('pie_started', worlds=[bw_role(w) for w in ws])
                self.line('INFO', 'PIE started: %s' % [bw_role(w) for w in ws])
                self.set_phase('wait_pawns')
            if self.now > self.T['max_game_s']:
                self.finish('game-time limit %.0f s' % self.T['max_game_s'])
                return
            self.fps_update()
            self.scan_log()
            for role, w in (('server', sw), ('client', cw)):
                if w is not None:
                    try:
                        self.world_burrowers(role, w)
                        self.rotor_track(role)
                    except Exception:
                        self.err('burrowers_' + role)
            if self.orbit_on:
                # player diagnostics + keep-alive (before the phase logic: a death is on record when the windows sample)
                try:
                    self.diag_tick()
                except Exception:
                    self.diag_err('diag_tick')
            self.step_phase()
            if self.done:
                return
            for role, w in (('server', sw), ('client', cw)):
                if w is not None:
                    try:
                        self.steer(role, w)
                    except Exception:
                        self.err('steer_' + role)
            self.sample()
            self.shots_step()
            self.write()
        except Exception:
            self.err('tick')
            self.write(force=True)
            if self.err_count > 60:
                self.finish('too many errors (see errors)')

    def fps_update(self):
        wall = time.time()
        if self.wall_last is None or wall - self.wall_last >= 2.0:
            if self.wall_last is not None and wall > self.wall_last:
                rate = float(self.cfg.get('fixed_frame_rate') or 30.0)
                self.fps = round(rate * (self.now - self.game_last) / (wall - self.wall_last), 1)
            self.wall_last, self.game_last = wall, self.now

    def set_phase(self, name):
        self.phase = name
        self.phase_t0 = self.now
        self.R['phase'] = name
        self.event('phase', name=name)
        self.write(force=True)

    def pt(self):
        return self.now - self.phase_t0

    def due(self, key, dt):
        if self.now >= self.next.get(key, -1e9):
            self.next[key] = self.now + dt
            return True
        return False

    def console(self, cmd, w=None):
        w = w or self.sw
        unreal.SystemLibrary.execute_console_command(w, cmd)
        self.event('console', cmd=cmd, world=bw_role(w))
        self.line('INFO', 'console (%s world): %s' % (bw_role(w), cmd))

    # ------------------------------------------------------------------ phases

    def step_phase(self):
        ph = self.phase
        if self.orbit_on:
            fn = BW_ORBIT_PHASES.get(ph) or next((f for p, f in BW_ORBIT_PHASE_PREFIXES if ph.startswith(p)), None)
            if fn:
                getattr(self, fn)()
                return
        if ph == 'wait_pawns':
            self.ph_wait_pawns()
        elif ph == 'warmup':
            self.ph_warmup()
        elif ph == 'spawn':
            self.ph_spawn()
        elif ph == 'follow':
            # kill_when_over_tiles: KillAll as soon as a Burrower flies at speed over intact tiles (J0, J2 and J4 each
            # above an intact tile on the server), so check n can judge a landing; timeout -> kill anyway
            over = self.kill_in_follow and bool(self.cfg.get('kill_when_over_tiles'))
            if over and self.pt() >= float(self.cfg.get('kill_over_tiles_min_s', 6.0)):
                timeout = self.pt() >= float(self.cfg.get('kill_over_tiles_timeout_s', 40.0))
                if timeout or (self.due('over_tiles', 0.2) and self.over_intact_tiles()):
                    if timeout:
                        self.line('WARN', 'kill_when_over_tiles: no Burrower over intact tiles at speed within the timeout; killing anyway')
                    self.eval_follow()
                    if self.recording:
                        self.safe_eval('j_climb_dive', self.eval_paths, also=['k_yaw_turn'])
                    for k in ('e_tiles', 'g_damage'):
                        self.check(k, 'OFF', 'not run in this config (kill_during_follow: KillAll during follow)')
                    self.kill_begin()
                    return
            if not over and self.pt() >= self.T['follow_s']:
                self.eval_follow()
                if self.recording:
                    self.safe_eval('j_climb_dive', self.eval_paths, also=['k_yaw_turn'])
                if self.kill_in_follow:
                    # straight from the follow (the Burrowers fly at speed) to the kill: no cut / damage phases
                    for k in ('e_tiles', 'g_damage'):
                        self.check(k, 'OFF', 'not run in this config (kill_during_follow: KillAll at the end of follow)')
                    self.kill_begin()
                    return
                self.choose_hover_points()
                self.set_phase('cut')
        elif ph == 'cut':
            if self.pt() >= self.T['cut_s']:
                self.set_phase('cut_settle')
        elif ph == 'cut_settle':
            if self.pt() >= self.T['replication_wait_s'] + 1.0:
                self.eval_tiles()
                self.set_phase('damage')
                self.damage_begin()
        elif ph == 'damage':
            self.ph_damage()
        elif ph == 'kill':
            self.ph_kill()
        elif ph == 'respawn':
            self.ph_respawn()
        elif ph == 'respawned':
            if self.pt() >= self.T['respawned_extra_s']:
                self.finish('ok')

    def ph_wait_pawns(self):
        want_worlds = 2 if self.cfg['play']['net_mode'] == 'PIE_ListenServer' and int(self.cfg['play']['num_clients']) >= 2 else 1
        want_players = max(int(self.cfg['play']['num_clients']), 1)
        sp = self.players_in(self.sw)
        # per player: when its pawn first appeared (the spawner's FirstSpawnDelay counts from there)
        for pid, pawn in sp.items():
            if pid not in self.players:
                self.players[pid] = {'first_pawn_t': self.now, 'name': pawn.get_name()}
                self.event('pawn_seen', pid=pid, pawn=pawn.get_name())
        # a player controller left without a pawn (StartupMap's PlayerStart rejected) is restarted next to the host
        if self.pt() > self.T['restart_missing_pawn_after_s']:
            try:
                host = bw_local_pc(self.sw)
                host_pawn = host.get_controlled_pawn() if host else None
                if host_pawn:
                    for pc in unreal.GameplayStatics.get_all_actors_of_class(self.sw, unreal.PlayerController):
                        key = pc.get_name()
                        if pc.get_controlled_pawn() is None and key not in self.missing_restarted:
                            self.missing_restarted.add(key)
                            loc = bw_add(bw_vec(host_pawn.get_actor_location()), (0.0, 400.0, 300.0))
                            gm = unreal.GameplayStatics.get_game_mode(self.sw)
                            gm.restart_player_at_transform(pc, unreal.Transform(location=bw_uvec(loc), rotation=unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0)))
                            p = pc.get_controlled_pawn()
                            self.event('restart_player_at_transform', pc=key, loc=bw_r(loc), pawn=p.get_name() if p else None)
                            self.line('WARN', 'player controller %s had no pawn (StartupMap PlayerStart issue): restarted next to the host -> %s' % (key, p.get_name() if p else None))
            except Exception:
                self.err('restart_player')
        if len(self.ws) >= want_worlds and len(sp) >= want_players:
            dd = {}
            for pid, pawn in sp.items():
                dd[pid] = bw_get(pawn, 'debug_die_after_begin_play_seconds')
            self.R['players'] = {str(k): {'pawn': v.get_name(), 'loc': bw_r(bw_vec(v.get_actor_location())), 'debug_die_s': dd.get(k)} for k, v in sp.items()}
            data = {'worlds': [bw_role(w) for w in self.ws], 'players': self.R['players'], 'restarted': sorted(self.missing_restarted),
                    'play_settings': self.R.get('play_settings_during') or self.R.get('play_settings_before')}
            bad_dd = [k for k, v in dd.items() if v]
            try:
                gm = unreal.GameplayStatics.get_game_mode(self.sw)
                data['game_mode'] = gm.get_class().get_path_name() if gm else None
                data['class_info'] = bw_class_path(bw_get(gm, 'da_my_enemy_character_class_info', 'DA_MyEnemyCharacterClassInfo')) if gm else None
            except Exception:
                data['class_info'] = '?'
            no_ci = data.get('class_info') in (None, 'None')
            self.check('setup', 'WARN' if (bad_dd or self.missing_restarted or no_ci) else 'PASS',
                       'worlds %s, %d players with pawns%s%s%s' % (data['worlds'], len(sp),
                                                                  ', restarted %s' % sorted(self.missing_restarted) if self.missing_restarted else '',
                                                                  ', DebugDieAfterBeginPlaySeconds>0 on %s' % bad_dd if bad_dd else '',
                                                                  ', GameMode %s has no DA_MyEnemyCharacterClassInfo (spawns refused)' % data.get('game_mode') if no_ci else ''), data)
            self.spawn = {'t0': None, 'by_pid': {}, 'fallback_done': False, 'cmd_t': None}
            self.set_phase('warmup')
            return
        if self.pt() > self.T['pawn_timeout_s']:
            self.check('setup', 'FAIL', 'after %.0f s: %d worlds (want %d), %d player pawns (want %d). Listen server + client not running? Check the ini (bw_ini_playmode.sh) / PlayNumberOfClients=2' % (
                self.T['pawn_timeout_s'], len(self.ws), want_worlds, len(sp), want_players), {'worlds': [bw_role(w) for w in self.ws], 'pawns': list(sp.keys())})
            self.finish('setup failed')

    def ph_warmup(self):
        if self.cfg['spawn_mode'] != 'spawnnow':
            self.auto_record()
        if self.pt() < self.T['warmup_s']:
            return
        if not self.platforms_in('server', self.sw) and self.pt() < self.T['warmup_s'] + 20.0:
            if self.due('warmup_note', 5.0):
                self.line('INFO', 'no AMyHexPlatform in the server world yet, waiting')
            return
        try:
            self.paths = list(unreal.GameplayStatics.get_all_actors_of_class(self.sw, unreal.MyHexPathSpawner))
        except Exception:
            self.paths = []
        if self.cfg['debug_rotor_box']:
            try:
                self.console('Aura.Burrower.DebugRotorBox 1')
                self.R['cvar_debug_rotor_box'] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Burrower.DebugRotorBox')
            except Exception:
                self.err('cvar')
        self.spawn['t0'] = self.now
        self.set_phase('spawn')
        if self.cfg['spawn_mode'] == 'spawnnow':
            self.spawn_now_all()

    def spawn_now_all(self, only_pids=None):
        try:
            gs = unreal.GameplayStatics.get_game_state(self.sw)
            arr = list(bw_get(gs, 'player_array', default=[]) or [])
        except Exception:
            arr = []
        idxs = range(len(arr)) if self.cfg['spawn_indices'] == 'all' else list(self.cfg['spawn_indices'])
        before = set(self.burrowers['server'].keys())
        self.spawn['cmd_t'] = self.now
        for i in idxs:
            try:
                pid = int(bw_get(arr[i], 'player_id', 'PlayerId')) if i < len(arr) else None
            except Exception:
                pid = None
            if only_pids is not None and pid not in only_pids:
                continue
            pawn = None
            try:
                pawn = arr[i].get_pawn()
            except Exception:
                pass
            pre = self.pawn_state(pawn)
            self.console('Aura.Burrower.SpawnNow %d' % i)
            recs = self.world_burrowers('server', self.sw)
            for key, rec in recs.items():
                if key in before:
                    continue
                before.add(key)
                self.spawn_record(rec, pre)

    def pawn_state(self, pawn):
        if pawn is None:
            return None
        try:
            loc = bw_vec(pawn.get_actor_location())
            vel = bw_vec(pawn.get_velocity())
            fwd = bw_vec(pawn.get_actor_forward_vector())
            return {'pid': bw_pid_of_pawn(pawn), 'loc': loc, 'vel': vel, 'fwd': fwd}
        except Exception:
            return None

    def spawn_record(self, rec, pre):
        """Geometry of a new Burrower against its player at spawn (server)."""
        b = rec['actor']
        try:
            pid = self.target_pid(b)
            rec['target_pid'] = pid
            if pre is None or pre.get('pid') != pid:
                pawn = self.players_in(self.sw).get(pid)
                pre = self.pawn_state(pawn)
            if pre is None:
                return
            sett = self.R.get('settings_during') or {}
            sdb = float(sett.get('SpawnDistanceBehind', 3000.0))
            sho = float(sett.get('SpawnHeightOffset', -150.0))
            minv = float(sett.get('MinSpeedForVelocityDirection', 150.0))
            loc = bw_vec(b.get_actor_location())
            rel = bw_sub(loc, pre['loc'])
            v2 = (pre['vel'][0], pre['vel'][1], 0.0)
            if bw_len2d(v2) > max(minv, 1.0):
                behind = bw_mul(bw_norm(v2), -1.0)
                frm = 'velocity'
            else:
                f2 = bw_norm((pre['fwd'][0], pre['fwd'][1], 0.0))
                behind = bw_mul(f2, -1.0) if bw_len(f2) > 0 else (-1.0, 0.0, 0.0)
                frm = 'facing'
            rel2 = (rel[0], rel[1], 0.0)
            dot = bw_dot(bw_norm(rel2), behind) if bw_len2d(rel2) > 1 else 0.0
            d = {'burrower': rec['name'], 'pid': pid, 't': round(self.now, 2), 'dist_h': round(bw_len2d(rel), 1), 'dz': round(rel[2], 1),
                 'behind_dot': round(dot, 3), 'behind_from': frm, 'expected_dist': sdb, 'expected_dz': sho,
                 'pawn_speed2d': round(bw_len2d(v2), 1), 'loc': bw_r(loc), 'pawn_loc': bw_r(pre['loc'])}
            d['ok'] = (abs(d['dist_h'] - sdb) <= self.TH['spawn_dist_tol_frac'] * sdb + 50.0 and abs(d['dz'] - sho) <= self.TH['spawn_z_tol_cm']
                       and dot >= self.TH['spawn_behind_dot_min'])
            if pid in self.players:
                d['since_first_pawn_s'] = round(self.now - self.players[pid]['first_pawn_t'], 2)
            self.spawn['by_pid'].setdefault(pid, []).append(d)
            self.event('spawned', **d)
        except Exception:
            self.err('spawn_record')

    def auto_record(self):
        """Auto mode: the spawn geometry of every Burrower the spawner made, the frame it is first seen."""
        known = set()
        for v in self.spawn['by_pid'].values():
            known |= set(x['burrower'] for x in v)
        for rec in self.alive_burrowers('server'):
            if rec['name'] not in known:
                self.spawn_record(rec, None)

    def ph_spawn(self):
        pids = list(self.players.keys())
        # auto mode: record spawns as they appear
        if self.cfg['spawn_mode'] != 'spawnnow':
            self.auto_record()
            missing = [p for p in pids if p not in self.spawn['by_pid']]
            if missing and self.pt() > self.T['auto_spawn_timeout_s'] and not self.spawn['fallback_done']:
                self.spawn['fallback_done'] = True
                self.line('WARN', 'no automatic spawn for players %s after %.0f s: running Aura.Burrower.SpawnNow for them' % (missing, self.pt()))
                self.spawn_now_all(only_pids=set(missing))
            if missing and not self.spawn['fallback_done']:
                return
            if self.spawn.get('all_t') is None:
                self.spawn['all_t'] = self.now
        else:
            if self.spawn.get('all_t') is None:
                self.spawn['all_t'] = self.now
        if self.now - self.spawn['all_t'] < self.T['replication_wait_s']:
            return
        self.eval_spawn()
        if not self.alive_burrowers('server'):
            self.finish('no Burrower spawned')
            return
        if self.orbit_on:
            self.orbit_begin()
            return
        self.set_phase('follow')

    # ------------------------------------------------------------------ checks a, b, c, d, f

    def eval_spawn(self):
        pids = list(self.players.keys())
        sv = {}
        for rec in self.alive_burrowers('server'):
            pid = self.target_pid(rec['actor'])
            sv.setdefault(pid, []).append(rec)
        cl = {}
        for rec in self.alive_burrowers('client'):
            pid = self.target_pid(rec['actor'])
            cl.setdefault(pid, []).append(rec)
        # no client world (solo, PIE_Standalone): no client copy is expected
        need_client = self.cw is not None
        data = {'mode': self.cfg['spawn_mode'], 'spawns': self.spawn['by_pid'], 'server': {}, 'client': {}, 'client_world': need_client}
        ok = True
        notes = []
        sett = self.R.get('settings_during') or {}
        for pid in pids:
            s = sv.get(pid, [])
            c = cl.get(pid, [])
            data['server'][pid] = [r['name'] for r in s]
            data['client'][pid] = [r['name'] for r in c]
            sp = self.spawn['by_pid'].get(pid, [])
            geo_ok = bool(sp) and all(x['ok'] for x in sp)
            pos_err = None
            if s and c:
                try:
                    pos_err = round(bw_len(bw_sub(bw_vec(s[0]['actor'].get_actor_location()), bw_vec(c[0]['actor'].get_actor_location()))), 1)
                except Exception:
                    pass
            data.setdefault('client_pos_err', {})[pid] = pos_err
            good = len(s) == 1 and (len(c) == 1 or not need_client) and geo_ok and (pos_err is None or pos_err <= self.TH['client_pos_tol_cm'])
            if self.cfg['spawn_mode'] != 'spawnnow' and sp and 'since_first_pawn_s' in sp[0]:
                fsd = float(sett.get('FirstSpawnDelay', 0))
                late = sp[0]['since_first_pawn_s']
                data.setdefault('auto_delay', {})[pid] = {'since_first_pawn_s': late, 'FirstSpawnDelay': fsd}
                if not (fsd - 0.5 <= late <= fsd + 1.5):
                    notes.append('player %s auto spawn after %.1f s (FirstSpawnDelay %.1f)' % (pid, late, fsd))
                    good = False
            if not good:
                ok = False
                notes.append('player %s: server %d, client %d, geometry %s, client pos err %s' % (
                    pid, len(s), len(c), [(x['dist_h'], x['dz'], x['behind_dot']) for x in sp], pos_err))
        if self.cfg['spawn_mode'] != 'spawnnow' and self.spawn.get('fallback_done'):
            ok = False
            notes.append('automatic spawn missing, SpawnNow fallback used')
        geo = ['p%s %s cm behind (dz %s, dot %s, by %s)' % (pid, x['dist_h'], x['dz'], x['behind_dot'], x['behind_from'])
               for pid, v in self.spawn['by_pid'].items() for x in v[:1]]
        where = 'on server and client' if need_client else 'on the server (no client world: no client copy expected)'
        self.check('a_spawn', 'PASS' if ok else 'FAIL', ('one Burrower per player %s; ' % where + '; '.join(geo)) if ok else '; '.join(notes), data)

    def eval_follow(self):
        # b: distance to the target over the follow window (server), and on the client for information
        res = {'server': {}, 'client': {}}
        ok = True
        notes = []
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                ds = rec['dist']
                if len(ds) < 4:
                    continue
                d0 = ds[0][1]
                tail = [d for t, d, tr in ds if t >= ds[-1][0] - 2.0]
                d_end = sum(tail) / len(tail)
                d_max = max(d for t, d, tr in ds)
                travel = ds[-1][2]
                r = {'pid': rec.get('target_pid'), 'd0': round(d0, 1), 'd_end': round(d_end, 1), 'd_max': round(d_max, 1), 'travel': round(travel, 1),
                     'n': len(ds), 'series': [[round(t, 1), round(d, 0)] for t, d, tr in ds[::2]]}
                if role == 'server':
                    r['ok'] = ((d_end < d0 - 200.0 or d_end <= self.TH['follow_end_max_cm']) and d_max <= d0 + self.TH['follow_bound_extra_cm']
                               and travel >= self.TH['follow_min_travel_cm'])
                    if not r['ok']:
                        ok = False
                        notes.append('%s: d0 %.0f -> end %.0f (max %.0f), travelled %.0f cm' % (rec['name'], d0, d_end, d_max, travel))
                res[role][rec['name']] = r
        if not res['server']:
            self.check('b_follow', 'FAIL', 'no distance samples', res)
        else:
            s = ['%s: %.0f -> %.0f cm (max %.0f, travel %.0f)' % (k, v['d0'], v['d_end'], v['d_max'], v['travel']) for k, v in res['server'].items()]
            self.check('b_follow', 'PASS' if ok else 'FAIL', '; '.join(s if ok else notes), res)
        self.eval_wave()
        self.eval_rotor()
        self.eval_pipes()

    def eval_wave(self):
        res = {}
        ok = True
        any_data = False
        notes = []
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                lat = rec['lateral']
                if len(lat) < 10:
                    continue
                any_data = True
                st4 = bw_osc_stats([x[3] for x in lat])
                st2 = bw_osc_stats([x[1] for x in lat])
                both = [x for x in lat if x[1] is not None and x[3] is not None]
                lag = bw_lag([x[1] for x in both], [x[3] for x in both], int(1.0 / max(self.S['pose_dt'], 0.01)))
                amp = [x[4] for x in lat if x[4] is not None]
                wt = [x[5] for x in lat if x[5] is not None]
                r = {'j4_rel_j0_y': st4, 'j2_rel_j0_y': st2, 'lag_j2_to_j4_samples': lag,
                     'anim_wave_amp_deg': [bw_r(min(amp), 2), bw_r(max(amp), 2)] if amp else None,
                     'anim_wave_time_range': [bw_r(min(wt), 3), bw_r(max(wt), 3)] if wt else None,
                     'series_j4': [[round(x[0], 2), round(x[3], 1)] for x in lat[::2]]}
                good = bool(st4) and st4['p2p'] >= self.TH['wave_min_p2p_cm'] and st4['crossings'] >= self.TH['wave_min_crossings']
                r['ok'] = good
                if not good:
                    ok = False
                    notes.append('%s %s: J4 sideways p2p %s cm, %s crossings, anim amplitude %s' % (role, rec['name'], st4 and st4['p2p'], st4 and st4['crossings'], r['anim_wave_amp_deg']))
                res['%s:%s' % (role, rec['name'])] = r
        if not any_data:
            self.check('c_wave', 'FAIL', 'no pose samples (mesh/bones missing?)', res)
            return
        s = ['%s p2p %.0f cm, %d crossings, lag %s' % (k, v['j4_rel_j0_y']['p2p'], v['j4_rel_j0_y']['crossings'], v['lag_j2_to_j4_samples']) for k, v in res.items() if v.get('j4_rel_j0_y')]
        self.check('c_wave', 'PASS' if ok else 'FAIL', '; '.join(s) if ok else '; '.join(notes) + ' (wave pins on the Control Rig node wired?)', res)

    def eval_rotor(self):
        res = {}
        ok = True
        notes = []
        any_data = False
        rest_cfg = tuple(self.B['rotor_rest_cm'])
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                smp = rec['rotor']
                if len(smp) < 5:
                    continue
                any_data = True
                rest = rec['rest'].get(self.B['rotor'])
                rest_loc = rest[0] if rest else rest_cfg
                q0 = smp[0][2]
                total = 0.0
                prev = None
                max_step = 0.0
                swing_max = 0.0
                drift_max = 0.0
                for t, loc, q, anim in smp:
                    tw, sg = bw_twist_swing_x(bw_qmul(q, bw_qconj(q0)))
                    if prev is not None:
                        step = bw_wrap180(tw - prev)
                        total += step
                        max_step = max(max_step, abs(step))
                    prev = tw
                    swing_max = max(swing_max, sg)
                    drift_max = max(drift_max, bw_len(bw_sub(loc, rest_loc)))
                dur = smp[-1][0] - smp[0][0]
                anim_a = [x[3] for x in smp if x[3] is not None]
                anim_turn = None
                if len(anim_a) >= 2:
                    anim_turn = 0.0
                    for i in range(1, len(anim_a)):
                        anim_turn += bw_wrap180(anim_a[i] - anim_a[i - 1])
                r = {'samples': len(smp), 'duration_s': round(dur, 2), 'bone_turn_deg': round(total, 1), 'bone_rate_deg_s': round(total / dur, 1) if dur > 0 else None,
                     'anim_turn_deg': bw_r(anim_turn), 'max_step_deg': round(max_step, 1), 'axis_swing_max_deg': round(swing_max, 2),
                     'loc_drift_max_cm': round(drift_max, 2), 'rest_loc': bw_r(rest_loc), 'rest_cfg': list(rest_cfg),
                     'rest_vs_cfg_cm': round(bw_len(bw_sub(rest_loc, rest_cfg)), 1)}
                good = abs(total) >= self.TH['rotor_min_turn_deg'] and drift_max <= self.TH['rotor_loc_tol_cm'] and swing_max <= self.TH['rotor_axis_tol_deg']
                if max_step > self.TH['rotor_alias_deg_per_sample']:
                    r['warning'] = 'steps up to %.0f deg per sample: the unwrapped angle may alias (frame rate too low?)' % max_step
                r['ok'] = good
                if not good:
                    ok = False
                    notes.append('%s %s: bone turned %.0f deg (anim %s), drift %.1f cm, axis swing %.1f deg' % (role, rec['name'], total, bw_r(anim_turn), drift_max, swing_max))
                res['%s:%s' % (role, rec['name'])] = r
        if not any_data:
            self.check('d_rotor', 'FAIL', 'no rotor samples', res)
            return
        s = ['%s %.0f deg in %.1f s (%.0f deg/s), drift %.2f cm, swing %.2f deg' % (k, v['bone_turn_deg'], v['duration_s'], v['bone_rate_deg_s'] or 0, v['loc_drift_max_cm'], v['axis_swing_max_deg']) for k, v in res.items()]
        self.check('d_rotor', 'PASS' if ok else 'FAIL', '; '.join(s) if ok else '; '.join(notes), res)

    def eval_pipes(self):
        chains = (self.rig or {}).get('chains', [])
        if not chains:
            self.check('f_pipes', 'SKIP', 'no rig info chains')
            return
        res = {}
        status = 'PASS'
        notes = []
        any_data = False
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                if not rec['pipes']:
                    continue
                any_data = True
                per = {}
                still = []
                for ch in chains:
                    p = rec['pipes'].get(ch['name'])
                    if not p:
                        continue
                    mids = {k: round(v.std(), 2) for k, v in p['mid'].items()}
                    per[ch['name']] = {'type': ch.get('type'), 'rest_d01': bw_r(p['rest01']), 'rest_dend': bw_r(p['restend']),
                                       'drift01_max': round(p['drift01'], 2), 'driftend_max': round(p['driftend'], 2),
                                       'local01_max': round(p['loc01'], 2), 'localend_max': round(p['locend'], 2), 'mid_std_cm': mids,
                                       'n': p['n']}
                    if p['drift01'] > self.TH['pipe_anchor_tol_cm'] or p['driftend'] > self.TH['pipe_anchor_tol_cm']:
                        status = 'FAIL'
                        notes.append('%s %s %s: anchor drift _01 %.1f / _end %.1f cm' % (role, rec['name'], ch['name'], p['drift01'], p['driftend']))
                    if not mids or max(mids.values()) < self.TH['pipe_mid_min_std_cm']:
                        still.append(ch['name'])
                if still and len(still) == len(per):
                    status = 'FAIL'
                    notes.append('%s %s: no middle bone moved relative to J1 (dynamics not running?)' % (role, rec['name']))
                elif still and status == 'PASS':
                    status = 'WARN'
                    notes.append('%s %s: still chains %s' % (role, rec['name'], still))
                res['%s:%s' % (role, rec['name'])] = per
        if not any_data:
            self.check('f_pipes', 'FAIL', 'no pipe samples (pipe bones missing?)', res)
            return
        drifts = [max(c['drift01_max'], c['driftend_max']) for per in res.values() for c in per.values()]
        worst = max(drifts) if drifts else -1.0
        self.check('f_pipes', status, ('anchors within %.2f cm of rest, middle bones move (J1-local std up to %.1f cm)' % (
            worst, max([m for per in res.values() for c in per.values() for m in c['mid_std_cm'].values()] or [0.0]))) if status == 'PASS' else '; '.join(notes), res)

    # ------------------------------------------------------------------ check e (tiles)

    def rotor_track(self, role):
        h = self.rotor_hist[role]
        for rec in self.alive_burrowers(role):
            rb = rec.get('rotor_box')
            if rb is None:
                continue
            try:
                # (time, box centre, extent, which Burrower: p's ring counts only its own cuts)
                h.append((self.now, bw_vec(rb.get_world_location()), rec['rotor_extent'], rec['key']))
            except Exception:
                continue
        while h and h[0][0] < self.now - 3.0:
            h.pop(0)

    def tiles_step(self, role, w):
        plats = self.platforms_in(role, w)
        rot = self.rotor_hist[role]
        if not rot and not self.platforms[role]:
            return
        rad = self.S['tile_track_radius']
        recs = self.platforms[role]
        for key, p in plats.items():
            if key in recs:
                continue
            try:
                o, e = p.get_actor_bounds(False)
                o = bw_vec(o)
                e = bw_vec(e)
                near = any(bw_len2d(bw_sub(c, o)) - math.hypot(e[0], e[1]) < rad for t, c, ex, _k in rot[-6:])
                if not near:
                    continue
                ism = bw_get(p, 'hex_pillars_ism')
                tiles = bw_ism_tiles(ism)
                if tiles is None:
                    continue
                hr = float(bw_get(p, 'hex_radius', default=100.0) or 100.0)
                sc = bw_vec(p.get_actor_scale3d())
                recs[key] = {'actor': p, 'ism': ism, 'tiles': tiles, 'count': len(tiles), 'start_count': len(tiles), 'name': p.get_name(),
                             'bottom': bool(bw_get(p, 'is_bottom_platform', default=False)), 'hex_r': hr * max(abs(sc[0]), abs(sc[1])),
                             'removed': [], 'last_t': self.now}
                self.event('platform_tracked', role=role, name=p.get_name(), tiles=len(tiles))
            except Exception:
                self.err('track_platform')
        for key, r in list(recs.items()):
            try:
                if not bw_valid(r['actor']):
                    r['gone'] = True
                    continue
                n = r['ism'].get_instance_count()
                if n == r['count']:
                    r['last_t'] = self.now
                    continue
                tiles = bw_ism_tiles(r['ism'])
                if tiles is None:
                    continue
                gone = [k for k in r['tiles'] if k not in tiles]
                for k in gone:
                    pos = r['tiles'][k]
                    best = None
                    for t, c, ex, bkey in rot:
                        if t < r['last_t'] - 0.2:
                            continue
                        d = bw_len2d(bw_sub(pos, c))
                        if best is None or d < best[0]:
                            best = (d, c, ex, bkey)
                    cls = 'other'
                    thr = None
                    if best is not None:
                        ex = best[2]
                        thr = math.hypot(ex[0], ex[1]) + 1.2 * r['hex_r'] + self.TH['tile_cut_extra_cm']
                        if best[0] <= thr and best[1][2] - ex[2] <= pos[2] + 50.0:
                            cls = 'rotor'
                    x = {'t': round(self.now, 2), 'key': list(k), 'pos': bw_r(pos), 'cls': cls,
                         'rotor_d': bw_r(best[0]) if best else None, 'thr': bw_r(thr), 'rotor_z': bw_r(best[1][2]) if best else None}
                    if self.orbit_on:
                        x['rotor_by'] = best[3] if (best is not None and cls == 'rotor') else None
                    r['removed'].append(x)
                r['tiles'] = tiles
                r['count'] = len(tiles)
                r['last_t'] = self.now
            except Exception:
                self.err('tiles_' + role)

    def eval_tiles(self):
        # fresh client snapshot of every platform the server tracked
        cplats = self.platforms_in('client', self.cw) if self.cw is not None else {}
        res = {'platforms': {}, 'server_rotor_cuts': 0, 'server_other': 0, 'client_rotor_cuts': 0, 'still_standing_on_client': [],
               'count_mismatch': []}
        for key, r in self.platforms['server'].items():
            if r.get('gone'):
                continue
            try:
                stiles = bw_ism_tiles(r['ism']) or r['tiles']
            except Exception:
                stiles = r['tiles']
            ctiles = None
            ca = cplats.get(key)
            if ca is None:
                try:
                    ca = bw_match_actor(cplats, bw_vec(r['actor'].get_actor_location()), 200.0)
                except Exception:
                    ca = None
            if ca is not None:
                try:
                    ctiles = bw_ism_tiles(bw_get(ca, 'hex_pillars_ism'))
                except Exception:
                    ctiles = None
            rotor = [x for x in r['removed'] if x['cls'] == 'rotor']
            other = [x for x in r['removed'] if x['cls'] != 'rotor']
            standing = [x['key'] for x in rotor if ctiles is not None and bw_near_tile(ctiles, x['pos'], 30.0)]
            crec = self.platforms['client'].get(key)
            pr = {'name': r['name'], 'bottom': r['bottom'], 'start': r['start_count'], 'server_now': len(stiles),
                  'client_now': len(ctiles) if ctiles is not None else None, 'rotor_cuts': len(rotor), 'other': len(other),
                  'rotor_detail': rotor[:12], 'client_rotor_cuts': len([x for x in crec['removed'] if x['cls'] == 'rotor']) if crec else None}
            res['platforms'][r['name']] = pr
            res['server_rotor_cuts'] += len(rotor)
            res['server_other'] += len(other)
            res['client_rotor_cuts'] += pr['client_rotor_cuts'] or 0
            res['still_standing_on_client'] += [[r['name']] + list(k) for k in standing]
            if ctiles is not None and len(ctiles) != len(stiles):
                res['count_mismatch'].append([r['name'], len(stiles), len(ctiles)])
            if ctiles is None and rotor:
                res['count_mismatch'].append([r['name'], len(stiles), 'client platform not found'])
        res['cut_diag'] = self.R['series'].get('cut_diag', [])[-12:]
        n = res['server_rotor_cuts']
        if n < self.TH['tiles_min_cut']:
            st = 'FAIL'
            msg = 'no tile collapsed near a rotor box on the server (%d other collapses); see cut_diag (rotor vs tile height)' % res['server_other']
        elif res['still_standing_on_client']:
            st = 'FAIL'
            msg = '%d rotor cuts on the server, but %d of them still stand on the client' % (n, len(res['still_standing_on_client']))
        elif res['count_mismatch']:
            st = 'WARN'
            msg = '%d rotor cuts, all gone on the client too; tile counts differ on %s (other collapses in flight?)' % (n, res['count_mismatch'])
        else:
            st = 'PASS'
            msg = '%d tiles collapsed at the rotor on the server (%d on the client by its own rotor track), counts match on %d tracked platforms' % (
                n, res['client_rotor_cuts'], len(res['platforms']))
        self.check('e_tiles', st, msg, res)

    # ------------------------------------------------------------------ steering

    def lane_target(self, pid, loc):
        pl = self.players.setdefault(pid, {'first_pawn_t': self.now}) if pid is not None else {}
        if not self.paths:
            return None
        names = [p.get_path_name() for p in self.paths if bw_valid(p)]
        lane = pl.get('lane')
        if lane is None or lane not in names:
            best = None
            for p in self.paths:
                try:
                    sp = p.get_path_spline()
                    k = sp.find_input_key_closest_to_world_location(bw_uvec(loc))
                    d = bw_len(bw_sub(bw_vec(sp.get_location_at_spline_input_key(k, unreal.SplineCoordinateSpace.WORLD)), loc))
                    if best is None or d < best[0]:
                        best = (d, p.get_path_name())
                except Exception:
                    continue
            if best is None:
                return None
            lane = best[1]
            pl['lane'] = lane
        path = [p for p in self.paths if p.get_path_name() == lane][0]
        sp = path.get_path_spline()
        k = sp.find_input_key_closest_to_world_location(bw_uvec(loc))
        d = sp.get_distance_along_spline_at_spline_input_key(k)
        tgt = bw_vec(sp.get_location_at_distance_along_spline(min(d + self.M['ahead'], sp.get_spline_length()), unreal.SplineCoordinateSpace.WORLD))
        return bw_add(tgt, (0.0, 0.0, self.M['follow_z']))

    def choose_hover_points(self):
        """Cut phase: each player hovers cut_hover_z above a standing tile near the point cut_ahead along its lane."""
        sp = self.players_in(self.sw)
        plats = self.platforms_in('server', self.sw)
        for pid, pawn in sp.items():
            try:
                loc = bw_vec(pawn.get_actor_location())
                ahead = self.lane_target(pid, loc)
                aim = loc
                if ahead is not None:
                    dirv = bw_norm((ahead[0] - loc[0], ahead[1] - loc[1], 0.0))
                    aim = bw_add(loc, bw_mul(dirv, self.M['cut_ahead']))
                cands = []
                for key, p in plats.items():
                    try:
                        o, e = p.get_actor_bounds(False)
                        if bw_len2d(bw_sub(bw_vec(o), aim)) - math.hypot(e.x, e.y) > 3000.0:
                            continue
                        r = self.platforms['server'].get(key)
                        tiles = r['tiles'] if r else bw_ism_tiles(bw_get(p, 'hex_pillars_ism'))
                        for k, pos in (tiles or {}).items():
                            cands.append((bw_len2d(bw_sub(pos, aim)), pos, p.get_name()))
                    except Exception:
                        continue
                cands.sort(key=lambda c: c[0])
                chosen = None
                for d, pos, pname in cands[:25]:
                    pt = bw_add(pos, (0.0, 0.0, self.M['cut_hover_z']))
                    try:
                        hits = unreal.SystemLibrary.sphere_overlap_components(self.sw, bw_uvec(pt), self.M['clear_radius'], bw_obj_types(), None, [pawn])
                    except Exception:
                        hits = None
                    if not hits:
                        chosen = (pt, pos, pname, d)
                        break
                if chosen is None and cands:
                    d, pos, pname = cands[0]
                    chosen = (bw_add(pos, (0.0, 0.0, self.M['cut_hover_z'])), pos, pname, d)
                pl = self.players.setdefault(pid, {'first_pawn_t': self.now})
                if chosen:
                    pl['hover'] = chosen[0]
                    self.event('hover_point', pid=pid, point=bw_r(chosen[0]), tile_top=bw_r(chosen[1]), platform=chosen[2], dist_from_aim=bw_r(chosen[3]))
                else:
                    pl['hover'] = loc
                    self.line('WARN', 'player %s: no tile near its path to hover over; it holds where it is' % pid)
            except Exception:
                self.err('hover_point')

    def ensure_flying(self, pawn):
        try:
            cmc = pawn.get_component_by_class(unreal.CharacterMovementComponent)
            if not cmc:
                return
            key = pawn.get_path_name()
            want = self.wanted_fly_speed()
            if key not in self.flying or bw_get(cmc, 'movement_mode') != unreal.MovementMode.MOVE_FLYING:
                bw_set(cmc, 'max_fly_speed', want)
                bw_set(cmc, 'braking_deceleration_flying', float(self.M['braking_flying']))
                cmc.set_movement_mode(unreal.MovementMode.MOVE_FLYING)
                self.flying.add(key)
                self.fly_speed[key] = want
            elif self.fly_speed.get(key) != want:
                # weave on / off (every copy of every player pawn, so the server and the client agree)
                bw_set(cmc, 'max_fly_speed', want)
                self.fly_speed[key] = want
        except Exception:
            self.err('flying')

    # ---- weave (turns variant): the lane's side offset and height oscillate during follow

    def weave_enabled(self):
        return float(self.M.get('weave_z_amp') or 0.0) > 0.0 or float(self.M.get('weave_y_amp') or 0.0) > 0.0

    def weave_on(self):
        return self.phase == 'follow' and self.weave_enabled()

    def weave_terms(self, t):
        """(side offset, its rate, height offset, its rate) in cm and cm/s at follow time t."""
        out = []
        for ak, pk in (('weave_y_amp', 'weave_y_period'), ('weave_z_amp', 'weave_z_period')):
            a = float(self.M.get(ak) or 0.0)
            p = float(self.M.get(pk) or 0.0)
            if a <= 0.0 or p <= 0.0:
                out += [0.0, 0.0]
                continue
            w = 2.0 * math.pi / p
            out += [a * math.sin(w * t), a * w * math.cos(w * t)]
        return out

    def weave_centre_z(self):
        """Height of the weave's centre above the path: follow_z, raised so the lowest point stays weave_z_floor up."""
        az = float(self.M.get('weave_z_amp') or 0.0)
        fz = float(self.M['follow_z'])
        if az <= 0.0:
            return fz
        return max(fz, float(self.M.get('weave_z_floor') or 0.0) + az)

    def weave_max_speed(self):
        vm = float(self.M.get('weave_max_speed') or 0.0)
        sp = float(self.M['speed'])
        if vm > 0.0:
            return max(vm, sp)
        pk = sp * sp
        for ak, pk_ in (('weave_y_amp', 'weave_y_period'), ('weave_z_amp', 'weave_z_period')):
            a = float(self.M.get(ak) or 0.0)
            p = float(self.M.get(pk_) or 0.0)
            if a > 0.0 and p > 0.0:
                pk += (a * 2.0 * math.pi / p) ** 2
        return round(1.15 * math.sqrt(pk), 1)

    def wanted_fly_speed(self):
        if self.orbit_on and self.phase == 'orbit_leave':
            return float(self.O.get('leave_speed') or self.M['speed'])
        if self.orbit_on and self.rebuild_flying():
            return float(self.O.get('bridge_rebuild_fly_speed') or self.M['speed'])
        return self.weave_max_speed() if self.weave_on() else float(self.M['speed'])

    def weave_velocity(self, role, pid, loc):
        """Wanted world velocity (cm/s): move.speed along the lane's spline (server spline, as lane_target) plus the side
        and height offsets' rates, with feedback weave_gain on their errors; the side part is capped so the total
        stays within weave_max_speed."""
        if self.lane_target(pid, loc) is None:      # picks / keeps the player's lane
            return None
        lane = (self.players.get(pid) or {}).get('lane')
        path = [p for p in self.paths if bw_valid(p) and p.get_path_name() == lane]
        if not path:
            return None
        sp = path[0].get_path_spline()
        k = sp.find_input_key_closest_to_world_location(bw_uvec(loc))
        base = bw_vec(sp.get_location_at_spline_input_key(k, unreal.SplineCoordinateSpace.WORLD))
        tan = bw_vec(sp.get_direction_at_spline_input_key(k, unreal.SplineCoordinateSpace.WORLD))
        fwd_dir = bw_norm((tan[0], tan[1], 0.0))
        if bw_len(fwd_dir) < 0.5:
            return None
        right = (-fwd_dir[1], fwd_dir[0], 0.0)
        oy, doy, oz, doz = self.weave_terms(self.pt())
        rel = bw_sub(loc, base)
        cy = bw_dot(rel, right)
        cz = rel[2] - self.weave_centre_z()
        g = float(self.M.get('weave_gain') or 0.0)
        vy = doy + g * (oy - cy)
        vz = doz + g * (oz - cz)
        fwd = float(self.M['speed'])
        if sp.get_distance_along_spline_at_spline_input_key(k) >= sp.get_spline_length() - 50.0:
            fwd = 0.0      # end of the lane: only the offsets
        vmax = self.weave_max_speed()
        side_max = math.sqrt(max(vmax * vmax - fwd * fwd, 0.0))
        side = math.hypot(vy, vz)
        if side > side_max > 0.0:
            vy *= side_max / side
            vz *= side_max / side
        v = bw_add(bw_add(bw_mul(fwd_dir, fwd), bw_mul(right, vy)), (0.0, 0.0, vz))
        if self.due('weave_%s_%s' % (role, pid), self.S['weave_diag_dt']):
            wd = self.R['series'].setdefault('weave', [])
            if len(wd) < 400:
                wd.append({'t': round(self.pt(), 2), 'role': role, 'pid': pid, 'want_side': round(oy, 0), 'side': round(cy, 0),
                           'want_up': round(oz, 0), 'up': round(cz, 0), 'speed_cmd': round(bw_len(v), 0)})
        return v

    def look_active(self):
        if self.phase in ('damage', 'kill', 'respawned'):
            return True
        plan = self.cfg['shots']['plan'] if self.cfg['shots']['enabled'] else []
        lead = self.cfg['shots']['look_lead_s']
        for s in plan:
            if s['phase'] == self.phase and 'player' in s['kinds'] and s['at'] - lead <= self.pt() <= s['at'] + 0.3:
                return True
        return False

    def steer(self, role, w):
        for pid, p in self.players_in(w).items():
            if self.orbit_on and pid in self.free_pids:
                continue
            self.ensure_flying(p)
        pc = bw_local_pc(w)
        pawn = pc.get_controlled_pawn() if pc else None
        if pawn is None:
            return
        pid = bw_pid_of_pawn(pawn)
        if pid is None:
            return
        if self.orbit_on and (pid in self.free_pids or not bw_is_a(pawn, unreal.Character)):
            return      # orbit variant: the pilot (its pawn is the ship) and then the deck rider are left alone
        pl = self.players.setdefault(pid, {'first_pawn_t': self.now})
        loc = bw_vec(pawn.get_actor_location())
        ph = self.phase
        if self.orbit_on:
            mode = {'orbit_approach': 'lane', 'orbit_leave': 'lane', 'orbit': 'hover'}.get(ph, 'hold')
            if self.rebuild_flying():
                mode = 'lane'       # s: bridge_rebuild 'fly' until a path grows
        elif ph == 'follow':
            mode = 'lane'
        elif ph in ('cut', 'cut_settle', 'damage', 'kill', 'respawn', 'respawned'):
            mode = 'hover'
        else:
            mode = 'hold'
        target = None
        wv = None
        if mode == 'lane':
            if self.weave_on():
                wv = self.weave_velocity(role, pid, loc)
            else:
                target = self.lane_target(pid, loc)
            pl['hold'] = None
        elif mode == 'hover':
            target = pl.get('hover') or pl.get('hold') or loc
        else:
            if pl.get('hold') is None:
                pl['hold'] = loc
            target = pl['hold']
        v = bw_sub(target, loc) if target else None
        if wv is not None:
            # weave: the input's size sets the speed (analog input scales the max fly speed)
            n = bw_len(wv)
            if n > 1.0:
                pawn.add_movement_input(bw_uvec(bw_norm(wv)), min(1.0, n / max(self.wanted_fly_speed(), 1.0)), True)
            v = wv
        elif v is not None:
            d = bw_len(v)
            if mode == 'lane':
                if d > 1.0:
                    pawn.add_movement_input(bw_uvec(bw_norm(v)), 1.0, True)
            elif d > self.M['hold_radius']:
                pawn.add_movement_input(bw_uvec(bw_norm(v)), max(0.15, min(1.0, d / 300.0)), True)
        if self.look_active():
            rec = self.own_burrower(role, pid)
            if rec is not None:
                aim = self.bone_world(rec, self.D['aim_bone']) or bw_vec(rec['actor'].get_actor_location())
                cam = unreal.GameplayStatics.get_player_camera_manager(w, 0)
                if cam:
                    pc.set_control_rotation(unreal.MathLibrary.find_look_at_rotation(cam.get_camera_location(), bw_uvec(aim)))
                if self.phase == 'damage' and role in self.D['fire_roles'] and self.damage.get('firing'):
                    self.fire(w, role)
        elif mode == 'lane' and v is not None and bw_len2d(v) > 1.0:
            yaw = math.degrees(math.atan2(v[1], v[0]))
            pc.set_control_rotation(unreal.Rotator(roll=0.0, pitch=float(self.M['lane_pitch']), yaw=yaw))

    def fire(self, w, role):
        if self.ia is None:
            return
        sub = None
        for s in unreal.ObjectIterator(unreal.EnhancedInputLocalPlayerSubsystem):
            try:
                lp = s.get_outer()
                if lp.get_class().get_name() == 'LocalPlayer' and lp.get_world() == w:
                    sub = s
                    break
            except Exception:
                continue
        if sub is None:
            if self.due('nosub_' + role, 5.0):
                self.line('WARN', 'no EnhancedInputLocalPlayerSubsystem for the %s world: cannot fire' % role)
            return
        sub.inject_input_vector_for_action(self.ia, unreal.Vector(1, 0, 0), [], [])
        self.damage['shots_injected'] = self.damage.get('shots_injected', 0) + 1

    # ------------------------------------------------------------------ check g (damage)

    def damage_begin(self):
        self.damage = {'t0': self.now, 'firing': bool(self.D['fire_roles']), 'start': {}, 'samples': [], 'method': 'gun', 'fallback_t': None,
                       'bar_start': {}, 'shots_injected': 0}
        for role in ('server', 'client'):
            for rec in self.alive_burrowers(role):
                h, m = self.health(rec['actor'])
                self.damage['start']['%s:%s' % (role, rec['name'])] = {'health': h, 'max': m, 'pid': rec.get('target_pid')}
                self.damage['bar_start']['%s:%s' % (role, rec['name'])] = self.health_bar_percent(rec['actor'])
        self.line('INFO', 'damage: start health %s; firing roles %s' % (self.damage['start'], self.D['fire_roles']))

    def ph_damage(self):
        D = self.damage
        # stop firing once the server health dropped enough (so the gun does not kill it before KillAll)
        drops = self.health_drops('server')
        if D['firing'] and drops and max(drops.values()) >= self.D['stop_after_drop']:
            D['firing'] = False
            self.event('stop_firing', drops=drops)
        if self.pt() < self.T['damage_s']:
            return
        if D['fallback_t'] is None:
            if not drops or max(drops.values()) < self.TH['health_min_drop']:
                D['method'] = 'ge_fallback'
                D['firing'] = False
                D['fallback_t'] = self.now
                self.apply_fallback_damage()
                return
            D['fallback_t'] = -1.0
        if D['fallback_t'] > 0 and self.now - D['fallback_t'] < self.D['fallback_wait_s']:
            return
        self.eval_damage()
        self.kill_begin()

    def health_drops(self, role):
        out = {}
        for rec in self.alive_burrowers(role):
            k = '%s:%s' % (role, rec['name'])
            s = self.damage['start'].get(k)
            if not s or s['health'] is None:
                continue
            h, m = self.health(rec['actor'])
            if h is not None:
                out[k] = round(s['health'] - h, 2)
        return out

    def apply_fallback_damage(self):
        """No drop from the gun: the project's damage GE with SetByCaller, from the target player's ASC (server)."""
        try:
            ge = unreal.load_class(None, self.D['fallback_ge'])
            tag = unreal.GameplayTag()
            tag.import_text('(TagName="%s")' % self.D['set_by_caller_tag'])
            sp = self.players_in(self.sw)
            for rec in self.alive_burrowers('server'):
                b = rec['actor']
                h, m = self.health(b)
                dmg = float(self.D['fallback_damage'])
                if h is not None:
                    dmg = max(0.0, min(dmg, h - 1.0))
                src_pawn = sp.get(rec.get('target_pid')) or (list(sp.values())[0] if sp else None)
                src = unreal.AbilitySystemLibrary.get_ability_system_component(src_pawn) if src_pawn else None
                dst = unreal.AbilitySystemLibrary.get_ability_system_component(b)
                if src is None or dst is None or ge is None:
                    self.line('WARN', 'fallback damage: missing source ASC %s / target ASC %s / GE %s' % (src, dst, ge))
                    continue
                ctx = src.make_effect_context()
                spec = src.make_outgoing_spec(ge, 1.0, ctx)
                spec = unreal.AbilitySystemLibrary.assign_tag_set_by_caller_magnitude(spec, tag, dmg)
                src.apply_gameplay_effect_spec_to_target(spec, dst)
                self.event('fallback_damage', burrower=rec['name'], damage=dmg, health_before=h)
                self.line('WARN', 'no health drop from the gun after %.0f s: applied %s (%.1f) to %s from Python' % (self.T['damage_s'], self.D['fallback_ge'], dmg, rec['name']))
        except Exception:
            self.err('fallback_damage')

    def eval_damage(self):
        D = self.damage
        res = {'method': D['method'], 'shots_injected': D.get('shots_injected', 0), 'start': D['start'], 'end': {}, 'bar_start': D['bar_start'], 'bar_end': {},
               'gun_hits_in_log': (self.R['log_scan'].get('hit_burrower') or {}).get('count', 0), 'series': D['samples'][-40:]}
        for role in ('server', 'client'):
            for rec in self.alive_burrowers(role):
                k = '%s:%s' % (role, rec['name'])
                h, m = self.health(rec['actor'])
                res['end'][k] = {'health': h, 'max': m}
                res['bar_end'][k] = self.health_bar_percent(rec['actor'])
        sd = {k: round((D['start'][k]['health'] or 0) - (v['health'] or 0), 2) for k, v in res['end'].items() if k in D['start'] and D['start'][k]['health'] is not None and v['health'] is not None}
        res['drop'] = sd
        sdrop = [v for k, v in sd.items() if k.startswith('server:')]
        cdrop = [v for k, v in sd.items() if k.startswith('client:')]
        ok_s = bool(sdrop) and max(sdrop) >= self.TH['health_min_drop']
        ok_c = bool(cdrop) and max(cdrop) >= self.TH['health_min_drop']
        bars = ['%s %s->%s' % (k, res['bar_start'].get(k), v) for k, v in res['bar_end'].items()]
        if ok_s and ok_c:
            st = 'PASS' if D['method'] == 'gun' else 'WARN'
            msg = 'health dropped by %s on the server and %s on the client via %s%s; health bars %s' % (
                max(sdrop), max(cdrop), D['method'], '' if D['method'] == 'gun' else ' (THE GUN DID NOT HIT: aim/collision?)', bars)
        else:
            st = 'FAIL'
            msg = 'health drop server %s, client %s (method %s, %d gun hits in the log); start %s end %s' % (sdrop, cdrop, D['method'], res['gun_hits_in_log'], D['start'], res['end'])
        self.check('g_damage', st, msg, res)

    # ------------------------------------------------------------------ check h (death)

    def over_intact_tiles(self):
        """kill_when_over_tiles: True when a server Burrower moves faster than kill_over_tiles_min_speed (cm/s) with
        J0_Head, J2_Midbody and J4_Tail each above an intact tile (bw_land_lookup on platform snapshots kept in
        self.pre_snaps, re-read when a platform's tile count changes). Records the choice in R['kill_over_tiles']."""
        if self.sw is None:
            return False
        cache = getattr(self, 'pre_snaps', None)
        if cache is None:
            cache = self.pre_snaps = {}
        min_speed = float(self.cfg.get('kill_over_tiles_min_speed', 500.0))
        rad = float(self.S.get('landing_snap_radius_cm', 6000.0))
        for rec in self.alive_burrowers('server'):
            try:
                b = rec['actor']
                v = bw_vec(b.get_velocity())
                if math.hypot(v[0], v[1]) < min_speed:
                    continue
                pts = [self.bone_world(rec, n) for n in ('J0_Head', 'J2_Midbody', 'J4_Tail')]
                if any(p is None for p in pts):
                    continue
                for key, p in self.platforms_in('server', self.sw).items():
                    sn = cache.get(key)
                    if sn is not None:
                        try:
                            if bw_valid(sn['actor']) and sn['ism'].get_instance_count() == sn['count']:
                                continue
                        except Exception:
                            pass
                    o, e = p.get_actor_bounds(False)
                    o, e = bw_vec(o), bw_vec(e)
                    if bw_len2d(bw_sub(pts[1], o)) - math.hypot(e[0], e[1]) > rad:
                        continue
                    sn = self.land_read_platform('server', p)
                    if sn is not None:
                        cache[key] = sn
                snaps = [sn for sn in cache.values() if sn.get('cells')]
                res = [bw_land_lookup(snaps, p, p[2]) for p in pts]
                if all(r[0] == 'intact' for r in res):
                    self.R['kill_over_tiles'] = {'t_follow': round(self.pt(), 2), 'burrower': rec['name'], 'speed_h': round(math.hypot(v[0], v[1]), 1),
                                                 'height_above_tiles_cm': [round(p[2] - r[1], 1) for p, r in zip(pts, res)], 'platforms': [r[2] for r in res]}
                    self.line('INFO', 'kill_when_over_tiles: %s at %.0f cm/s over intact tiles (%s), heights %s' % (
                        rec['name'], math.hypot(v[0], v[1]), sorted(set(r[2] for r in res)), self.R['kill_over_tiles']['height_above_tiles_cm']))
                    return True
            except Exception:
                self.err('over_intact_tiles')
        return False

    def kill_begin(self):
        if self.cfg['spawn_mode'] == 'spawnnow' and self.cfg['enable_before_kill']:
            try:
                bw_set(bw_settings_cdo(), 'bEnabled', True)
                self.R['settings_at_kill'] = bw_read_settings(bw_settings_cdo())
                self.line('INFO', 'BurrowerSettings.bEnabled = True (memory) so the respawn countdown runs')
            except Exception:
                self.err('enable')
        self.kill = {'t0': self.now, 'recs': {}, 'old': {'server': set(self.burrowers['server'].keys()), 'client': set(self.burrowers['client'].keys())},
                     'land': {}, 'land_snaps': {'server': {}, 'client': {}}}
        for role in ('server', 'client'):
            for rec in self.alive_burrowers(role):
                b = rec['actor']
                try:
                    base = {n: self.bone_world(rec, n) for n in self.B['body']}
                    self.kill['recs']['%s:%s' % (role, rec['name'])] = {'rec': rec, 'role': role, 'pid': rec.get('target_pid'), 'actor0': bw_vec(b.get_actor_location()),
                                                                         'bones0': base, 'dead_t': None, 'anim_dead_t': None, 'max_bone_move': 0.0,
                                                                         'max_actor_move': 0.0, 'z_drop': 0.0, 'n': 0, 'last_bones': base}
                    if self.recording:
                        # the state right before KillAll (the pre-death window ends here)
                        x = rec['mesh'].get_world_transform()
                        self.kill['recs']['%s:%s' % (role, rec['name'])]['pre'] = {
                            't': self.now, 'loc': bw_vec(b.get_actor_location()), 'vel': bw_vec(b.get_velocity()), 'mq': bw_quat(x.rotation)}
                except Exception:
                    self.err('kill_base')
        self.set_phase('kill')
        self.console('Aura.Burrower.KillAll')

    def ph_kill(self):
        K = self.kill
        if self.landing_on:
            try:
                self.landing_step()
            except Exception:
                self.err('landing_step')
        if self.due('ragdoll', self.S['ragdoll_dt']):
            for k, e in K['recs'].items():
                rec = e['rec']
                b = rec.get('actor')
                if not bw_valid(b):
                    continue
                try:
                    if e['dead_t'] is None and b.is_burrower_dead():
                        e['dead_t'] = self.now - K['t0']
                    ai = rec['mesh'].get_anim_instance() if rec.get('mesh') else None
                    if e['anim_dead_t'] is None and ai is not None and bw_get(ai, 'is_dead'):
                        e['anim_dead_t'] = self.now - K['t0']
                    if self.kill_in_follow:
                        # killed at speed: a client copy flies on until the death reaches it, so (h) measures from the
                        # frame this machine first saw it dead (path sampling sets death_base)
                        db = rec.get('death_base')
                        if db is None:
                            continue
                        if not e.get('rebased'):
                            e['rebased'] = True
                            e['actor0'] = db['actor']
                            e['bones0'] = {n: p for n, p in db['bones'].items() if p is not None}
                    e['max_actor_move'] = max(e['max_actor_move'], bw_len(bw_sub(bw_vec(b.get_actor_location()), e['actor0'])))
                    zs = []
                    for n, p0 in e['bones0'].items():
                        p = self.bone_world(rec, n)
                        if p is None or p0 is None:
                            continue
                        e['max_bone_move'] = max(e['max_bone_move'], bw_len(bw_sub(p, p0)))
                        zs.append(p0[2] - p[2])
                    if zs:
                        e['z_drop'] = round(sum(zs) / len(zs), 1)
                    e['n'] += 1
                except Exception:
                    self.err('ragdoll_sample')
        if self.pt() >= self.T['ragdoll_s']:
            self.eval_death()
            if self.kill_in_follow:
                self.safe_eval('l_death_momentum', self.eval_death_momentum)
            if self.landing_on:
                self.safe_eval('n_death_landing', self.eval_death_landing)
            if self.recording:
                self.safe_eval('m_stable', self.eval_stable)
                try:
                    self.write_headpath()
                except Exception:
                    self.err('write_headpath')
            self.respawn = {'t0': K['t0'], 'by_pid': {}, 'client_seen': {}}
            self.set_phase('respawn')

    def eval_death(self):
        res = {}
        ok = True
        notes = []
        for k, e in self.kill['recs'].items():
            role = e['role']
            wait = self.TH['dead_wait_server_s'] if role == 'server' else self.TH['dead_wait_client_s']
            r = {'pid': e['pid'], 'dead_after_s': bw_r(e['dead_t'], 2), 'anim_dead_after_s': bw_r(e['anim_dead_t'], 2),
                 'max_bone_move_cm': round(e['max_bone_move'], 1), 'max_actor_move_cm': round(e['max_actor_move'], 1), 'mean_bone_z_drop_cm': e['z_drop'], 'samples': e['n']}
            if self.kill_in_follow:
                r['baseline'] = 'death frame on this machine' if e.get('rebased') else 'never seen dead by the path sampling'
            good = (e['dead_t'] is not None and e['dead_t'] <= wait and e['max_bone_move'] >= self.TH['ragdoll_min_bone_move_cm']
                    and e['max_actor_move'] <= self.TH['ragdoll_max_actor_move_cm'])
            r['ok'] = good
            if not good:
                ok = False
                notes.append('%s: dead after %s s, bones moved %.0f cm, actor moved %.0f cm, anim bIsDead after %s s' % (k, r['dead_after_s'], e['max_bone_move'], e['max_actor_move'], r['anim_dead_after_s']))
            res[k] = r
        try:
            res['use_mesh_ragdoll_fallback'] = (self.R.get('burrower_bp') or {}).get('use_mesh_ragdoll_fallback')
        except Exception:
            pass
        if not self.kill['recs']:
            self.check('h_death', 'FAIL', 'no living Burrower to kill', res)
            return
        s = ['%s dead %.2f s, bones %.0f cm, actor %.0f cm' % (k, v['dead_after_s'] or -1, v['max_bone_move_cm'], v['max_actor_move_cm']) for k, v in res.items() if isinstance(v, dict)]
        self.check('h_death', 'PASS' if ok else 'FAIL', '; '.join(s) if ok else '; '.join(notes), res)

    # ------------------------------------------------------------------ checks j, k (path follow), turns variant

    def safe_eval(self, key, fn, also=()):
        """Runs a turns-variant evaluation; a script error becomes a FAIL of its checks (the phase still moves on)."""
        try:
            fn()
        except Exception:
            self.err('eval_' + key)
            for k in [key] + list(also):
                if k not in self.R['checks']:
                    self.check(k, 'FAIL', 'evaluation raised a script error (see errors): %s' % traceback.format_exc().strip().splitlines()[-1][:200])

    def path_eval_rec(self, rec, follow_t0):
        """Per-sample geometry of one Burrower's follow phase, every path_eval_dt: yaw / pitch rate of the mesh, J4 (bent)
        and the rigid J4 (mesh transform applied to J4's reference position) against the recorded J0 path, and the
        path-follow angles the fixed interface prescribes for that trail (bw_follow_expected)."""
        P = [s for s in (rec.get('path') or []) if s['alive'] and s['ph'] in ('spawn', 'follow') and s['b'][0] is not None
             and bw_finite(s['b'][0], s['mq'], s['mt'])]
        if len(P) < 5:
            return []
        times = [s['t'] for s in P]
        yp = [bw_fwd_yaw_pitch(s['mq']) for s in P]
        rates = bw_rates(times, [a[0] for a in yp], [a[1] for a in yp], float(self.S['rate_window_s']))
        cfgv = rec.get('pf_cfg') or {k: v[1] for k, v in BW_PF_CFG.items()}
        rest = self.rest_body(rec)
        s_arc, r_dirs, tip = bw_body_rest(rest, float(cfgv.get('tail_len') or 457.0))
        need = s_arc[4] + 50.0
        keep = s_arc[5] + float(self.TH['path_trail_margin_cm'])
        strength = float(cfgv.get('strength') if cfgv.get('strength') is not None else 1.0)
        mx_y = float(cfgv.get('max_yaw') or 0.0)
        mx_p = float(cfgv.get('max_pitch') or 0.0)
        out = []
        next_t = -1e9
        for i, s in enumerate(P):
            if s['ph'] != 'follow' or s['t'] < next_t:
                continue
            next_t = s['t'] + float(self.S['path_eval_dt'])
            pts = [s['b'][0]]
            total = 0.0
            j = i - 1
            while j >= 0 and total < keep:
                q = P[j]['b'][0]
                total += bw_len(bw_sub(pts[-1], q))
                pts.append(q)
                j -= 1
            cum = bw_trail_cum(pts)
            back = bw_qrot(s['mq'], (-1.0, 0.0, 0.0))
            ey, ep = bw_follow_expected(pts, cum, back, s['mq'], s_arc, r_dirs, strength, mx_y, mx_p)
            e = {'t': s['t'], 'pt': round(s['t'] - follow_t0, 3), 'yr': rates[i][0], 'pr': rates[i][1], 'yaw': yp[i][0], 'pitch': yp[i][1],
                 'trail_cm': round(total, 1), 'geo': False, 'ey': ey, 'ep': ep, 'fy': s['fy'], 'fp': s['fp']}
            j4 = s['b'][4]
            if total >= need and j4 is not None and bw_finite(j4) and len(pts) >= 2:
                rig = bw_xf_point(s['mt'], s['mq'], s['ms'], rest[4])
                cb = bw_closest_on_poly(pts, j4)
                cr = bw_closest_on_poly(pts, rig)
                if cb and cr:
                    e['ben'] = bw_err_parts(j4, cb[1], cb[2])
                    e['rig'] = bw_err_parts(rig, cr[1], cr[2])
                    e['geo'] = True
            out.append(e)
        return out

    def eval_paths(self):
        follow_t0 = self.phase_t0 if self.phase == 'follow' else (self.R.get('follow_t0') or 0.0)
        self.R['follow_t0'] = follow_t0
        self.path_evals = {}
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                try:
                    self.path_evals[rec['key']] = self.path_eval_rec(rec, follow_t0)
                except Exception:
                    self.err('path_eval')
        self.path_check('j_climb_dive', 'pitch')
        self.path_check('k_yaw_turn', 'yaw')

    def path_check(self, key, axis):
        """j (axis pitch): samples with |pitch rate| > j_pitch_rate_min, the vertical part of the tail's path error.
        k (axis yaw): |yaw rate| > k_yaw_rate_min, the sideways part. Error = offset of J4 from the nearest point of the
        head path (recorded J0 positions back to the tail tip's arc length + path_trail_margin_cm), split along the path
        normals. 'signed' metric: the bent tail's offset measured toward the side the rigid tail lies on, averaged (the
        symmetric body wave cancels); 'abs': mean |offset|; '3d': mean 3D distance. PASS: ratio bent / rigid <
        path_ratio_max and the anim instance's Follow<Axis>Deg1..4 nonzero with the sign the trail prescribes."""
        TH = self.TH
        if axis == 'pitch':
            rk, ci, thr, ak, ek, proxy, aname = 'pr', 0, float(TH['j_pitch_rate_min']), 'fp', 'ep', 1.0, 'FollowPitchDeg'
        else:
            rk, ci, thr, ak, ek, proxy, aname = 'yr', 1, float(TH['k_yaw_rate_min']), 'fy', 'ey', -1.0, 'FollowYawDeg'
        metric = TH.get('path_ratio_metric', 'signed')
        res = {'axis': axis, 'rate_min_deg_s': thr, 'metric': metric, 'ratio_max': TH['path_ratio_max'],
               'sign_rule': ('pitch rate > 0 (nose rising) -> the head path behind lies above the backward head line -> FollowPitchDeg > 0 (tail lifted toward +Z)'
                             if axis == 'pitch' else 'yaw rate > 0 (turning toward +Y, right) -> the path behind lies on the +Y side -> FollowYawDeg < 0 (+ swings toward -Y)'),
               'recs': {}}
        try:
            # what the literal formula gives in straight level flight: the reference chain is not straight (J0 z 180 ..
            # J4 z 202), so elev(r_k) != 0 and the "bend" flattens it by about a degree (a C++ that zeroes this differs)
            s_arc, r_dirs, tip = bw_body_rest(BW_REST_BODY, 457.0)
            line = [(-100.0 * i, 0.0, 0.0) for i in range(30)]
            by, bp = bw_follow_expected(line, bw_trail_cum(line), (-1.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), s_arc, r_dirs, 1.0, 0.0, 0.0)
            res['expected_straight_flight_deg'] = {'yaw': bw_r(by, 2), 'pitch': bw_r(bp, 2)}
        except Exception:
            self.err('straight_bias')
        summ = []
        fails = []
        weak = []
        anim_missing = []
        roles_seen = set()
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                E = (getattr(self, 'path_evals', {}) or {}).get(rec['key'])
                if not E:
                    continue
                roles_seen.add(role)
                name = '%s:%s' % (role, rec['name'])
                sel = [e for e in E if abs(e[rk]) > thr]
                geo = [e for e in sel if e['geo']]
                r = {'pid': rec.get('target_pid'), 'eval_samples': len(E), 'turning_samples': len(sel), 'with_path': len(geo),
                     'max_rate_deg_s': bw_r(max([abs(e[rk]) for e in E] or [0.0]), 1), 'pf_cfg': rec.get('pf_cfg'),
                     'pf_cfg_missing': rec.get('pf_cfg_missing')}
                ok_geo = None
                ratio = None
                if geo:
                    rig = [abs(e['rig'][ci]) for e in geo]
                    ben_s = [bw_sign(e['rig'][ci]) * e['ben'][ci] for e in geo]
                    ben_a = [abs(e['ben'][ci]) for e in geo]
                    rig3 = [e['rig'][2] for e in geo]
                    ben3 = [e['ben'][2] for e in geo]
                    m_rig = bw_mean(rig) or 0.0
                    m_bs = bw_mean(ben_s) or 0.0
                    m_ba = bw_mean(ben_a) or 0.0
                    m_r3 = bw_mean(rig3) or 0.0
                    m_b3 = bw_mean(ben3) or 0.0
                    ratios = {'signed': abs(m_bs) / m_rig if m_rig > 1e-6 else None, 'abs': m_ba / m_rig if m_rig > 1e-6 else None,
                              '3d': m_b3 / m_r3 if m_r3 > 1e-6 else None}
                    ratio = ratios.get(metric, ratios['signed'])
                    r.update({'rigid_mean_cm': bw_r(m_rig), 'bent_signed_mean_cm': bw_r(m_bs), 'bent_abs_mean_cm': bw_r(m_ba),
                              'rigid_3d_mean_cm': bw_r(m_r3), 'bent_3d_mean_cm': bw_r(m_b3),
                              'ratio_signed': bw_r(ratios['signed'], 3), 'ratio_abs': bw_r(ratios['abs'], 3), 'ratio_3d': bw_r(ratios['3d'], 3)})
                    if len(geo) < int(TH['path_min_samples']):
                        weak.append('%s only %d turning samples with a full head path' % (name, len(geo)))
                    elif m_rig < float(TH['path_min_rigid_cm']):
                        weak.append('%s turns too gentle (rigid error %.0f cm < %.0f)' % (name, m_rig, float(TH['path_min_rigid_cm'])))
                    else:
                        ok_geo = ratio is not None and ratio < float(TH['path_ratio_max'])
                else:
                    weak.append('%s no turning samples (|%s rate| > %.0f deg/s) with a full head path' % (name, axis, thr))
                r['geometry_ok'] = ok_geo
                # anim instance values
                av = [e for e in sel if e[ak] is not None]
                ok_anim = None
                if not av:
                    if not any(e[ak] is not None for e in E):
                        anim_missing.append(name)
                    r['anim'] = None
                else:
                    mx = [max([abs(e[ak][j]) for e in av if e[ak][j] is not None] or [0.0]) for j in range(4)]
                    n_cmp = 0
                    n_ok = 0
                    diffs = [[] for _ in range(4)]
                    for e in av:
                        for j in range(4):
                            a = e[ak][j]
                            x = e[ek][j]
                            if a is None:
                                continue
                            diffs[j].append(abs(a - x))
                            if abs(x) >= float(TH['follow_sign_min_deg']):
                                n_cmp += 1
                                if a * x > 0:
                                    n_ok += 1
                    p_ok = [1 for e in av if e[ak][0] is not None and abs(e[ak][0]) >= 0.2 and e[ak][0] * proxy * e[rk] > 0]
                    p_n = [1 for e in av if e[ak][0] is not None and abs(e[ak][0]) >= 0.2]
                    x_ok = [1 for e in sel if abs(e[ek][0]) >= 0.2 and e[ek][0] * proxy * e[rk] > 0]
                    x_n = [1 for e in sel if abs(e[ek][0]) >= 0.2]
                    agree = n_ok / float(n_cmp) if n_cmp else None
                    nonzero = max(mx) >= float(TH['follow_min_deg'])
                    ok_anim = nonzero and (n_cmp < 5 or agree >= float(TH['follow_sign_agree_min']))
                    r['anim'] = {'max_abs_deg': bw_r(mx, 2), 'sign_agree_vs_trail': bw_r(agree, 3), 'sign_compared': n_cmp,
                                 'mean_abs_diff_vs_trail_deg': [bw_r(bw_mean(d), 2) for d in diffs],
                                 'j1_sign_vs_rate_agree': bw_r(len(p_ok) / float(len(p_n)), 3) if p_n else None,
                                 'harness_expected_j1_vs_rate_agree': bw_r(len(x_ok) / float(len(x_n)), 3) if x_n else None,
                                 'nonzero': nonzero, 'ok': ok_anim}
                r['ok'] = (ok_geo is not False) and (ok_anim is not False)
                step = max(1, len(sel) // 80)
                r['series'] = [[bw_r(e['pt'], 2), bw_r(e[rk], 1), bw_r(e['rig'][ci], 0) if e['geo'] else None, bw_r(e['ben'][ci], 0) if e['geo'] else None,
                                bw_r(e[ak][0], 2) if e[ak] else None, bw_r(e[ek][0], 2)] for e in sel[::step]]
                r['series_cols'] = ['follow_t', '%s_rate' % axis, 'rigid_err', 'bent_err', '%s1' % aname, 'expected1']
                res['recs'][name] = r
                if ok_geo is False:
                    fails.append('%s tail path error %s x rigid (%s; max %.2f)' % (name, bw_r(ratio, 2), metric, float(TH['path_ratio_max'])))
                if ok_anim is False:
                    fails.append('%s %s1..4 max %s deg, sign agree %s (min %.2f)' % (name, aname, r['anim']['max_abs_deg'], r['anim']['sign_agree_vs_trail'], float(TH['follow_sign_agree_min'])))
                if geo:
                    summ.append('%s n %d: rigid %.0f cm, bent %.0f signed / %.0f abs -> ratio %s %s (signed %s, abs %s, 3D %s)%s' % (
                        name, len(geo), r['rigid_mean_cm'], r['bent_signed_mean_cm'], r['bent_abs_mean_cm'], metric, bw_r(ratio, 3),
                        r['ratio_signed'], r['ratio_abs'], r['ratio_3d'],
                        (', %s1..4 max %s deg, sign agree %s' % (aname, r['anim']['max_abs_deg'], r['anim']['sign_agree_vs_trail'])) if r.get('anim') else ''))
        res['weak'] = weak
        if not res['recs']:
            self.check(key, 'FAIL', 'no head path samples (no Burrower followed?)', res)
            return
        txt = '; '.join(summ) or '; '.join(weak)
        if anim_missing:
            verdict = 'would FAIL: ' + '; '.join(fails) if fails else ('geometry %s' % ('ok' if summ else 'not judged'))
            self.check(key, 'WARN', 'anim instance has no %s1..4 on %s (old C++?); %s; %s' % (aname, anim_missing, verdict, txt), res)
        elif fails:
            self.check(key, 'FAIL', '; '.join(fails) + ' | ' + txt, res)
        elif not summ or len(weak) >= len(res['recs']):
            self.check(key, 'WARN', 'not enough turning to judge: %s' % '; '.join(weak), res)
        elif 'client' not in roles_seen or 'server' not in roles_seen:
            self.check(key, 'WARN', 'only %s had data; %s' % (sorted(roles_seen), txt), res)
        else:
            self.check(key, 'PASS', txt + ((' (weak: %s)' % '; '.join(weak)) if weak else ''), res)

    # ------------------------------------------------------------------ check l (death momentum), turns variant

    def eval_death_momentum(self):
        """l: Burrowers killed at speed. Pre-death velocity = actor displacement over the last death_pre_window_s before
        KillAll (mean get_velocity() for information); carry = J2_Midbody's horizontal displacement along that direction
        over death_window_s from the frame this machine first saw it dead. PASS: carry >= death_carry_frac x |v_h| x
        window, and the anim DeathVelocity within death_vel_tol_frac of DeathVelocityScale x the measured velocity.
        Corpse heading (J0 - J4 horizontal) change vs DeathAngularVelocity.z x window is reported."""
        K = self.kill
        TH = self.TH
        t_kill = K.get('t0')
        W = float(TH['death_window_s'])
        pw = float(TH['death_pre_window_s'])
        res = {'kill_t': t_kill, 'window_s': W, 'pre_window_s': pw, 'recs': {}}
        fails = []
        warns = []
        summ = []
        props_missing = []
        body = self.B['body']
        for k, e in (K.get('recs') or {}).items():
            rec = e['rec']
            role = e['role']
            S = rec.get('path') or []
            r = {'pid': e['pid']}
            res['recs'][k] = r
            pre = [(s['t'], s['loc'], s['vel'], s['mq']) for s in S if s['alive'] and t_kill - pw - 1e-6 <= s['t'] < t_kill]
            snap = e.get('pre')
            if snap:
                pre.append((snap['t'], snap['loc'], snap['vel'], snap['mq']))
            if len(pre) < 2 or pre[-1][0] - pre[0][0] < 0.05:
                fails.append('%s: no pre-death samples' % k)
                continue
            dt = pre[-1][0] - pre[0][0]
            v = bw_mul(bw_sub(pre[-1][1], pre[0][1]), 1.0 / dt)
            v_cmc = (bw_mean([p[2][0] for p in pre]), bw_mean([p[2][1] for p in pre]), bw_mean([p[2][2] for p in pre]))
            y0, p0 = bw_fwd_yaw_pitch(pre[0][3])
            y1, p1 = bw_fwd_yaw_pitch(pre[-1][3])
            yaw_rate = bw_wrap180(y1 - y0) / dt
            pitch_rate = (p1 - p0) / dt
            vh = (v[0], v[1], 0.0)
            sh = bw_len(vh)
            r.update({'pre_velocity': bw_r(v), 'pre_speed': bw_r(bw_len(v)), 'pre_speed_h': bw_r(sh), 'pre_velocity_cmc_mean': bw_r(v_cmc),
                      'pre_yaw_rate_deg_s': bw_r(yaw_rate, 2), 'pre_pitch_rate_deg_s': bw_r(pitch_rate, 2)})
            td = rec.get('death_t')
            db = rec.get('death_base')
            if td is None or db is None:
                fails.append('%s: never seen dead within %.1f s of KillAll' % (k, float(self.S['kill_track_s'])))
                continue
            r['death_after_kill_s'] = bw_r(td - t_kill, 3)
            j2n = body[2]
            j2a = db['bones'].get(j2n)
            j2b = bw_interp_at([s for s in S if s['t'] >= td], td + W, lambda s: s['b'][2])
            if j2a is None or j2b is None:
                fails.append('%s: no %s samples up to %.1f s after death (kill_track_s %.1f)' % (k, j2n, W, float(self.S['kill_track_s'])))
                continue
            disp = bw_sub(j2b, j2a)
            dirh = bw_norm(vh)
            carry = bw_dot((disp[0], disp[1], 0.0), dirh)
            # A corpse that lands on tiles right away skids (default friction ~0.7 g: about v*t - 0.34*g*t^2), so it
            # carries less than a free-flying one: judged against death_carry_frac_ground when it dropped < 150 cm
            grounded = -disp[2] < float(TH.get('death_ground_drop_cm', 150.0))
            frac = float(TH.get('death_carry_frac_ground', 0.35)) if grounded else float(TH['death_carry_frac'])
            need = frac * sh * W
            r['grounded_skid'] = grounded
            side = bw_dot((disp[0], disp[1], 0.0), (-dirh[1], dirh[0], 0.0))
            r.update({'j2_disp': bw_r(disp), 'carry_cm': bw_r(carry), 'need_cm': bw_r(need), 'side_cm': bw_r(side), 'drop_cm': bw_r(-disp[2]),
                      'carry_frac_of_v': bw_r(carry / (sh * W), 3) if sh > 1e-6 else None})
            at_speed = sh >= float(TH['death_min_speed'])
            ok_carry = carry >= need
            # anim instance DeathVelocity / DeathAngularVelocity (first nonzero after death)
            post = [s for s in S if td - 1e-6 <= s['t'] <= td + W]
            dvs = [s['dv'] for s in post if s['dv'] is not None]
            dws = [s['dw'] for s in post if s['dw'] is not None]
            if not dvs and not any(s['dv'] is not None for s in S):
                props_missing.append(k)
            dv = next((x for x in dvs if bw_len(x) > 1.0), dvs[-1] if dvs else None)
            dw = next((x for x in dws if bw_len(x) > 0.01), dws[-1] if dws else None)
            cfgv = rec.get('pf_cfg') or {}
            scale = float(cfgv.get('vel_scale') if cfgv.get('vel_scale') is not None else 1.0)
            inherit = cfgv.get('inherit_vel')
            want = bw_mul(v, scale) if inherit is not False else (0.0, 0.0, 0.0)
            # What the C++ captured on THIS machine: its last GetVelocity() above 10 cm/s while alive (a client dies up
            # to ~0.3 s after KillAll and keeps turning meanwhile, so the pre-KillAll window alone can miss by > 25 %)
            own = [s for s in S if s['alive'] and s['t'] < td and s.get('vel') is not None and bw_len(s['vel']) > 10.0]
            want_own = bw_mul(own[-1]['vel'], scale) if own and inherit is not False else None
            ok_dv = None
            if dv is not None:
                err = bw_len(bw_sub(dv, want))
                rel = err / bw_len(want) if bw_len(want) > 1e-6 else None
                rel_own = bw_len(bw_sub(dv, want_own)) / bw_len(want_own) if want_own is not None and bw_len(want_own) > 1e-6 else None
                tol = float(TH['death_vel_tol_frac'])
                if inherit is False:
                    ok_dv = bw_len(dv) <= 1.0          # bInheritVelocityOnDeath off: DeathVelocity must stay 0
                else:
                    ok_dv = bw_len(dv) > 1.0 and ((rel is not None and rel <= tol) or (rel_own is not None and rel_own <= tol))
                r.update({'expected_death_velocity_own_machine': bw_r(want_own) if want_own is not None else None,
                          'anim_vs_own_machine_rel_err': bw_r(rel_own, 3)})
                cosang = bw_dot(bw_norm(dv), bw_norm(want)) if bw_len(want) > 1e-6 and bw_len(dv) > 1e-6 else None
                r.update({'anim_death_velocity': bw_r(dv), 'expected_death_velocity': bw_r(want), 'death_velocity_scale': scale,
                          'inherit_velocity_on_death': inherit, 'anim_vs_expected_rel_err': bw_r(rel, 3),
                          'anim_vs_expected_angle_deg': bw_r(math.degrees(math.acos(max(-1.0, min(1.0, cosang)))), 1) if cosang is not None else None,
                          'anim_speed_ratio': bw_r(bw_len(dv) / bw_len(want), 3) if bw_len(want) > 1e-6 else None})
            # turn share: DeathAngularVelocity vs the measured rates; corpse heading over the window
            right = bw_qrot(pre[-1][3], (0.0, 1.0, 0.0))
            exp_dw = bw_add((0.0, 0.0, yaw_rate), bw_mul(right, -pitch_rate))   # nose-up pitch = negative about +Y (right)
            r['expected_angular_velocity_deg_s'] = bw_r(exp_dw, 2)
            j0a, j4a = db['bones'].get(body[0]), db['bones'].get(body[4])
            j0b = bw_interp_at([s for s in S if s['t'] >= td], td + W, lambda s: s['b'][0])
            j4b = bw_interp_at([s for s in S if s['t'] >= td], td + W, lambda s: s['b'][4])
            head_chg = None
            if None not in (j0a, j4a, j0b, j4b):
                ha = math.degrees(math.atan2(j0a[1] - j4a[1], j0a[0] - j4a[0]))
                hb = math.degrees(math.atan2(j0b[1] - j4b[1], j0b[0] - j4b[0]))
                head_chg = bw_wrap180(hb - ha)
            r['corpse_heading_change_deg'] = bw_r(head_chg, 1)
            if dw is not None:
                r['anim_death_angular_velocity'] = bw_r(dw, 2)
                r['anim_yaw_part_deg_s'] = bw_r(dw[2], 2)
                r['anim_right_axis_part_deg_s'] = bw_r(bw_dot(dw, right), 2)
                r['expected_corpse_heading_change_deg'] = bw_r(dw[2] * W, 1)
                if abs(dw[2]) >= float(TH['death_ang_min_deg_s']) and abs(dw[2] * W) >= float(TH['death_heading_min_deg']) and head_chg is not None:
                    r['keeps_curving'] = head_chg * dw[2] > 0
                    if not r['keeps_curving']:
                        warns.append('%s corpse heading turned %.1f deg, DeathAngularVelocity.z %.1f deg/s expects %+.1f' % (k, head_chg, dw[2], dw[2] * W))
                if abs(pitch_rate) >= 5.0 and abs(bw_dot(dw, right)) >= 1.0 and bw_dot(dw, right) * (-pitch_rate) < 0:
                    warns.append('%s DeathAngularVelocity about the right axis %.1f deg/s has the sign of +pitch rate %.1f: a nose-up pitch rate is a NEGATIVE rotation about +Y (FRotator pitch +p = FQuat(+Y, -p))' % (k, bw_dot(dw, right), pitch_rate))
                if abs(yaw_rate) >= 5.0 and abs(dw[2]) >= 1.0 and dw[2] * yaw_rate < 0:
                    warns.append('%s DeathAngularVelocity.z %.1f deg/s has the opposite sign of the yaw rate %.1f' % (k, dw[2], yaw_rate))
            # path-follow fade after death (information)
            late = [s for s in S if td + W <= s['t'] <= td + 2.0 * W]
            r['follow_abs_max_after_window_deg'] = bw_r(max([abs(x) for s in late for x in ((s['fy'] or []) + (s['fp'] or [])) if x is not None] or [0.0]), 2) if late else None
            r['at_speed'] = at_speed
            r['carry_ok'] = ok_carry
            r['death_velocity_ok'] = ok_dv
            if not at_speed:
                warns.append('%s not killed at speed (|v_h| %.0f < %.0f cm/s)' % (k, sh, float(TH['death_min_speed'])))
            if not ok_carry:
                fails.append('%s carried %.0f cm along its %.0f cm/s heading in %.1f s (need %.0f)' % (k, carry, sh, W, need))
            if ok_dv is False:
                fails.append('%s anim DeathVelocity %s vs expected %s (rel err %s, max %.2f)' % (k, r.get('anim_death_velocity'), r.get('expected_death_velocity'),
                                                                                                r.get('anim_vs_expected_rel_err'), float(TH['death_vel_tol_frac'])))
            elif ok_dv is None and k not in props_missing:
                fails.append('%s anim DeathVelocity never read after death' % k)
            summ.append('%s v_h %.0f cm/s -> J2 carry %.0f cm in %.1f s (need %.0f), drop %.0f, DeathVelocity %s (rel err %s), heading %s deg (DeathAngularVelocity.z %s)' % (
                k, sh, carry, W, need, -disp[2], r.get('anim_death_velocity'), r.get('anim_vs_expected_rel_err'), r['corpse_heading_change_deg'],
                r.get('anim_yaw_part_deg_s')))
        res['warnings'] = warns
        if not res['recs']:
            self.check('l_death_momentum', 'FAIL', 'no living Burrower at KillAll', res)
            return
        txt = '; '.join(summ)
        if props_missing:
            self.check('l_death_momentum', 'WARN', 'anim instance has no DeathVelocity on %s (old C++?); %s; %s' % (
                props_missing, ('would FAIL: ' + '; '.join(fails)) if fails else 'carry ok', txt), res)
        elif fails:
            self.check('l_death_momentum', 'FAIL', '; '.join(fails) + ' | ' + txt, res)
        elif warns:
            self.check('l_death_momentum', 'WARN', '; '.join(warns) + ' | ' + txt, res)
        else:
            self.check('l_death_momentum', 'PASS', txt, res)

    # ------------------------------------------------------------------ check n (death landing)

    def land_capsules(self, rec):
        """[(body, bone-local centre, unit core axis, radius, core length)] of the PA_Burrower capsules (bones.capsules,
        component space) for one Burrower, from its mesh's reference pose (rec['rest']); without one the bone is taken at
        BW_REST_BODY with the component's rotation."""
        caps = rec.get('land_caps')
        if caps is not None:
            return caps
        caps = []
        C = self.B.get('capsules') or {}
        for i, n in enumerate(self.B['body']):
            c = C.get(n)
            if not c or n not in rec.get('bones', []):
                continue
            rest = rec.get('rest', {}).get(n)
            if rest:
                rt, rq = tuple(rest[0]), tuple(rest[1])
            else:
                rt, rq = (BW_REST_BODY[i] if i < len(BW_REST_BODY) else (0.0, 0.0, 0.0)), (0.0, 0.0, 0.0, 1.0)
            off, axis = bw_capsule_local(rt, rq, (float(c[0]), float(c[1]), float(c[2])))
            caps.append((n, off, axis, float(c[3]), float(c[4])))
        rec['land_caps'] = caps
        return caps

    def land_body_spheres(self, rec):
        """({body: [(centre, radius) x 3]}, {body: bone world position}) of one Burrower now (a bone that fails is left out)."""
        out, bones = {}, {}
        mesh = rec['mesh']
        for n, off, axis, r, core in self.land_capsules(rec):
            try:
                x = mesh.get_bone_transform(n)     # SkinnedMeshComponent: RTS_WORLD by default
                t, q, s = bw_vec(x.translation), bw_quat(x.rotation), bw_vec(x.scale3d)
            except Exception:
                continue
            bones[n] = t
            out[n] = bw_capsule_spheres(t, q, s, off, axis, r, core)
        return out, bones

    def land_cells(self, sn, tiles):
        """{(q, r): top z} of a platform snapshot from bw_ism_tiles positions (world, z = pillar top)."""
        cells = {}
        for pos in tiles.values():
            lp = bw_inv_xf_point(sn['t'], sn['q'], sn['s'], pos)
            cells[bw_world_to_hex(lp[0], lp[1], sn['R'])] = pos[2]
        return cells

    def land_read_platform(self, role, p):
        """Tile snapshot of one platform for bw_land_lookup: the HexPillarsISM instance positions (read like check e,
        bw_ism_tiles) keyed by their hex cell in the ISM component's local frame; the cells check e saw lose their tile
        while it tracked this platform (tiles_step 'removed') are holes with their class (rotor / other)."""
        ism = bw_get(p, 'hex_pillars_ism')
        if ism is None:
            return None
        tiles = bw_ism_tiles(ism)
        if tiles is None:
            return None
        xf = ism.get_world_transform()
        sn = {'actor': p, 'ism': ism, 'name': p.get_name(), 't': bw_vec(xf.translation), 'q': bw_quat(xf.rotation),
              's': bw_vec(xf.scale3d), 'R': float(bw_get(p, 'hex_radius', default=100.0) or 100.0), 'grid': None,
              'removed': {}, 'read_t': round(self.now, 3), 'changed': 0}
        try:
            sn['grid'] = int(bw_get(p, 'grid_size'))
        except Exception:
            pass
        sn['cells'] = self.land_cells(sn, tiles)
        sn['count'] = ism.get_instance_count()
        sn['start_cells'] = len(sn['cells'])
        try:
            path = p.get_path_name()
            for tr in self.platforms[role].values():
                try:
                    if tr.get('actor') is None or tr['actor'].get_path_name() != path:
                        continue
                except Exception:
                    continue
                for gone in tr.get('removed', []):
                    lp = bw_inv_xf_point(sn['t'], sn['q'], sn['s'], tuple(gone['pos']))
                    c = bw_world_to_hex(lp[0], lp[1], sn['R'])
                    if c not in sn['cells']:
                        sn['removed'][c] = gone.get('cls') or 'other'
        except Exception:
            self.err('land_removed')
        return sn

    def land_snaps(self, role, centre):
        """Snapshots of every platform of this machine whose bounds come within sampling.landing_snap_radius_cm of
        centre (read once per kill and platform; land_refresh re-reads one whose tile count changes)."""
        cache = self.kill['land_snaps'][role]
        w = self.sw if role == 'server' else self.cw
        if w is not None:
            rad = float(self.S.get('landing_snap_radius_cm', 6000.0))
            for key, p in self.platforms_in(role, w).items():
                if key in cache:
                    continue
                try:
                    o, e = p.get_actor_bounds(False)
                    o, e = bw_vec(o), bw_vec(e)
                    if bw_len2d(bw_sub(centre, o)) - math.hypot(e[0], e[1]) > rad:
                        continue
                    sn = self.land_read_platform(role, p)
                    if sn is not None:
                        cache[key] = sn
                except Exception:
                    self.err('land_snap')
        return [sn for sn in cache.values() if sn.get('cells') is not None]

    def land_refresh(self, role):
        """Once per frame and machine: re-read a snapshotted platform whose instance count changed; the cells that lost
        their tile become 'hole_after_death' (a body over them is no longer judged)."""
        for sn in self.kill['land_snaps'][role].values():
            try:
                if not bw_valid(sn['actor']):
                    sn['cells'] = {}
                    continue
                n = sn['ism'].get_instance_count()
                if n == sn['count']:
                    continue
                tiles = bw_ism_tiles(sn['ism'])
                if tiles is None:
                    continue
                cells = self.land_cells(sn, tiles)
                for c in sn['cells']:
                    if c not in cells:
                        sn['removed'][c] = 'after_death'
                sn['cells'] = cells
                sn['count'] = n
                sn['changed'] += 1
            except Exception:
                self.err('land_refresh')

    def landing_step(self):
        """n, every frame of the kill phase (sampling.landing_dt, 0 = every frame): per killed Burrower and machine, from
        the frame this machine first sees it dead (its own is_burrower_dead) until landing_after_s + 0.5 s later."""
        K = self.kill
        LD = K['land']
        after = float(self.TH['landing_after_s'])
        dtl = float(self.S.get('landing_dt') or 0.0)
        refreshed = set()
        for k, e in (K.get('recs') or {}).items():
            st = LD.get(k)
            if st is None:
                st = LD[k] = {'role': e['role'], 'pid': e.get('pid'), 'name': e['rec'].get('name'), 't_dead': None, 'done': False,
                              'n': 0, 'nan': 0, 'next_t': -1e9, 'next_series_t': -1e9, 'series': [], 'worst': None,
                              'worst_bone': None, 'final': None, 'last_t': None, 'last_judged': None, 'judged_samples': 0}
            if st['done']:
                continue
            rec = e['rec']
            b = rec.get('actor')
            if rec.get('gone') or not bw_valid(b) or rec.get('mesh') is None:
                st['gone_after_kill_s'] = round(self.now - K['t0'], 3)
                st['done'] = True
                continue
            if st['t_dead'] is None:
                try:
                    if not b.is_burrower_dead():
                        continue
                except Exception:
                    continue
                st['t_dead'] = self.now
                if not self.land_start(st, rec):
                    st['done'] = True
                    continue
            if self.now < st['next_t']:
                continue
            st['next_t'] = self.now + dtl
            if st['role'] not in refreshed:
                refreshed.add(st['role'])
                self.land_refresh(st['role'])
            self.land_sample(st, rec)
            if self.now - st['t_dead'] >= after + 0.5:
                st['done'] = True

    def land_start(self, st, rec):
        """Death frame on this machine: J2_Midbody's start, the ceiling (highest body top + landing_ceiling_margin_cm:
        a tile above it cannot be under the corpse), the tile snapshots and what lies under J2's xy."""
        sph, bones = self.land_body_spheres(rec)
        j2 = bones.get(self.B['body'][2])
        if not sph or j2 is None or not bw_finite(j2):
            st['error'] = 'no bone transforms at death (got %s)' % sorted(bones)
            return False
        st['t_dead_after_kill_s'] = round(self.now - self.kill['t0'], 3)
        st['j2_start'] = bw_r(j2)
        st['ceiling'] = round(max(c[2] + r for v in sph.values() for c, r in v) + float(self.TH['landing_ceiling_margin_cm']), 1)
        st['start_bottom_z'] = bw_r(min(c[2] - r for v in sph.values() for c, r in v))
        snaps = self.land_snaps(st['role'], j2)
        st['platforms'] = sorted(sn['name'] for sn in snaps)
        state, top, where = bw_land_lookup(snaps, j2, st['ceiling'])
        st['start_state'], st['start_tile_top'], st['start_platform'] = state, bw_r(top), where
        self.event('land_start', role=st['role'], name=rec.get('name'), state=state, tile_top=bw_r(top), platform=where,
                   j2=st['j2_start'], platforms=len(snaps))
        return True

    def land_sample(self, st, rec):
        """One sample: every capsule's three spheres judged against the intact tile under their own xy (margin = sphere
        bottom - tile top), plus the literal 'bone z - capsule radius' under the bone's xy for the report."""
        sph, bones = self.land_body_spheres(rec)
        snaps = [sn for sn in self.kill['land_snaps'][st['role']].values() if sn.get('cells') is not None]
        trel = self.now - st['t_dead']
        ceil = st['ceiling']
        low = None          # (margin, body, tile top, bottom z) of the lowest judged sphere
        judged = 0
        lowest_z = None
        nan = False
        for n, spheres in sph.items():
            for c, r in spheres:
                if not bw_finite(c):
                    nan = True
                    continue
                bz = c[2] - r
                lowest_z = bz if lowest_z is None else min(lowest_z, bz)
                state, top, where = bw_land_lookup(snaps, c, ceil)
                if state != 'intact':
                    continue
                judged += 1
                if low is None or bz - top < low[0]:
                    low = (bz - top, n, top, bz)
        lowb = None
        C = self.B.get('capsules') or {}
        for n, p in bones.items():
            if n not in C or not bw_finite(p):
                continue
            state, top, where = bw_land_lookup(snaps, p, ceil)
            if state == 'intact' and (lowb is None or p[2] - float(C[n][3]) - top < lowb[0]):
                lowb = (p[2] - float(C[n][3]) - top, n)
        if nan:
            st['nan'] += 1
        st['n'] += 1
        st['last_t'] = self.now
        j2 = bones.get(self.B['body'][2])
        if j2 is not None and not bw_finite(j2):
            j2 = None
        if low is not None:
            st['judged_samples'] += 1
            cur = {'margin_cm': round(low[0], 1), 't_after_death_s': round(trel, 3), 'body': low[1], 'tile_top': round(low[2], 1),
                   'bottom_z': round(low[3], 1)}
            st['last_judged'] = cur
            if st['worst'] is None or low[0] < st['worst']['margin_cm']:
                st['worst'] = cur
        if lowb is not None and (st['worst_bone'] is None or lowb[0] < st['worst_bone']['margin_cm']):
            st['worst_bone'] = {'margin_cm': round(lowb[0], 1), 't_after_death_s': round(trel, 3), 'body': lowb[1]}
        if st['final'] is None and trel >= float(self.TH['landing_after_s']) - 1e-6:
            st['final'] = {'t_after_death_s': round(trel, 3), 'judged_spheres': judged,
                           'margin_cm': round(low[0], 1) if low else None, 'body': low[1] if low else None,
                           'tile_top': round(low[2], 1) if low else None,
                           'bone_margin_cm': round(lowb[0], 1) if lowb else None, 'bone_body': lowb[1] if lowb else None,
                           'lowest_bottom_z': round(lowest_z, 1) if lowest_z is not None else None,
                           'j2': bw_r(j2), 'j2_drop_cm': round(st['j2_start'][2] - j2[2], 1) if j2 else None,
                           'j2_state': bw_land_lookup(snaps, j2, ceil)[0] if j2 else None}
        if self.now >= st['next_series_t'] and len(st['series']) < 60:
            st['next_series_t'] = self.now + float(self.S.get('landing_series_dt', 0.25))
            # [s after death, lowest judged margin, judged spheres, lowest sphere bottom z, J2 z]
            st['series'].append([round(trel, 2), round(low[0], 1) if low else None, judged,
                                 round(lowest_z, 1) if lowest_z is not None else None, round(j2[2], 1) if j2 else None])

    def eval_death_landing(self):
        """n: killed Burrowers whose corpse starts over INTACT hex tiles (the hex cell under J2_Midbody's start xy has a
        tile, on this machine) come to rest on them: landing_after_s after the death frame the lowest judged sphere is
        >= its tile top - landing_rest_tol_cm, and no judged sphere was ever more than landing_tunnel_tol_cm below its
        tile top (tunnelling). Judged = a sphere (core start / centre / end of a PA capsule) whose own xy is over an
        intact tile, so an end hanging into a hole or over the edge is not counted. Over a hole (a rotor cut, another
        removal, a cell without a tile) or the void, falling is expected: INFO. Server and client."""
        TH = self.TH
        after = float(TH['landing_after_s'])
        rest_tol = float(TH['landing_rest_tol_cm'])
        tun_tol = float(TH['landing_tunnel_tol_cm'])
        LD = self.kill.get('land') or {}
        res = {'after_s': after, 'rest_tol_cm': rest_tol, 'tunnel_tol_cm': tun_tol, 'recs': {},
               'use_mesh_ragdoll_fallback': (self.R.get('burrower_bp') or {}).get('use_mesh_ragdoll_fallback'),
               'platform_snaps': dict((role, dict((sn['name'], {'cells_at_read': sn['start_cells'], 'cells_now': len(sn['cells'] or {}),
                                                                'R': sn['R'], 'grid': sn['grid'], 'top_z': round(sn['t'][2], 1),
                                                                'holes_tracked': len(sn['removed']), 'changed': sn['changed']})
                                                  for sn in (self.kill.get('land_snaps') or {}).get(role, {}).values()))
                                      for role in ('server', 'client'))}
        fails, warns, infos, summ = [], [], [], []
        judged = {'server': 0, 'client': 0}
        keys = sorted(set(list((self.kill.get('recs') or {}).keys()) + list(LD.keys())))
        for k in keys:
            st = LD.get(k)
            r = {}
            res['recs'][k] = r
            if st is None or st.get('t_dead') is None:
                warns.append('%s never seen dead in the kill phase' % k)
                r['verdict'] = 'WARN'
                continue
            for kk in ('role', 'pid', 't_dead_after_kill_s', 'j2_start', 'start_state', 'start_tile_top', 'start_platform',
                       'platforms', 'ceiling', 'start_bottom_z', 'worst', 'worst_bone', 'final', 'last_judged', 'judged_samples',
                       'n', 'nan', 'series', 'error', 'gone_after_kill_s'):
                r[kk] = st.get(kk)
            r['observed_s'] = round(st['last_t'] - st['t_dead'], 3) if st.get('last_t') is not None else 0.0
            if st.get('error'):
                fails.append('%s: %s' % (k, st['error']))
                r['verdict'] = 'FAIL'
                continue
            fin = st.get('final') or {}
            drop = fin.get('j2_drop_cm')
            bad = False
            if st['nan']:
                fails.append('%s: %d samples with NaN body positions' % (k, st['nan']))
                bad = True
            if st.get('start_state') != 'intact':
                r['verdict'] = 'FAIL' if bad else 'INFO'
                infos.append('%s started over %s (%s): falling expected, J2 dropped %s cm in %s s' % (
                    k, st.get('start_state'), st.get('start_platform') or 'no platform', drop, fin.get('t_after_death_s', r['observed_s'])))
                continue
            top = st.get('start_tile_top')
            w = st.get('worst')
            if w is not None and w['margin_cm'] < -tun_tol:
                fails.append('%s (over intact %s, tile top %s): %s was %.0f cm below its tile top %.2f s after death (max %.0f: '
                             'tunnelled)' % (k, st['start_platform'], top, w['body'], -w['margin_cm'], w['t_after_death_s'], tun_tol))
                bad = True
            if not st.get('final'):
                warns.append('%s observed only %.2f s after its death (< %.1f s): raise timeline.ragdoll_s' % (k, r['observed_s'], after))
                r['verdict'] = 'FAIL' if bad else 'WARN'
                continue
            if fin.get('margin_cm') is None:
                infos.append('%s left the intact tiles within %.1f s (no body over one then; last judged %s): slid off an '
                             'edge or into a hole' % (k, after, st.get('last_judged')))
                r['verdict'] = 'FAIL' if bad else 'INFO'
                continue
            if fin['margin_cm'] < -rest_tol:
                fails.append('%s (over intact %s, tile top %s): after %.1f s the lowest body (%s) is %.0f cm below its tile top '
                             '(max %.0f), J2 dropped %s cm' % (k, st['start_platform'], top, fin['t_after_death_s'], fin['body'],
                                                              -fin['margin_cm'], rest_tol, drop))
                bad = True
            r['verdict'] = 'FAIL' if bad else 'PASS'
            judged[st['role']] = judged.get(st['role'], 0) + 1      # came to rest over intact tiles: really judged
            summ.append('%s rests %+.0f cm vs its tile top after %.1f s (lowest %s; worst %+.0f cm at %.2f s), J2 drop %s cm' % (
                k, fin['margin_cm'], fin['t_after_death_s'], fin['body'], w['margin_cm'] if w else 0.0,
                w['t_after_death_s'] if w else 0.0, drop))
        res['judged_per_role'] = judged
        res['infos'] = infos
        res['warnings'] = warns
        for ln in infos:
            self.line('INFO', 'n_death_landing: ' + ln)
        roles = ['server'] + (['client'] if self.cw is not None else [])
        unjudged = [role for role in roles if not judged.get(role)]
        txt = '; '.join(summ + infos)
        if not keys:
            self.check('n_death_landing', 'FAIL', 'no living Burrower at KillAll', res)
        elif fails:
            self.check('n_death_landing', 'FAIL', '; '.join(fails) + ' | ' + txt, res)
        elif warns:
            self.check('n_death_landing', 'WARN', '; '.join(warns) + ' | ' + txt, res)
        elif unjudged:
            self.check('n_death_landing', 'WARN', 'no corpse started and stayed over intact tiles on %s: no landing judged there | %s' % (
                ' / '.join(unjudged), txt), res)
        else:
            self.check('n_death_landing', 'PASS', txt, res)

    # ------------------------------------------------------------------ check o (attach warning)

    def eval_attach_warning(self):
        """o: no 'cannot attach' line for BP_Burrower in the editor log since arming. USceneComponent::AttachToComponent
        refuses a Static component under a movable parent and logs "AttachTo: '<parent>' is not static (in blueprint
        "BP_Burrower"), cannot attach '<child>' which is static to it. Aborting." (SceneComponent.cpp, 5.8);
        BeamSplineMeshComponent was Static before bcaf45d, which logged it for every Burrower on both machines."""
        L = self.R.get('log_scan') or {}
        b = L.get('cannot_attach_burrower') or {'count': 0, 'lines': []}
        a = L.get('cannot_attach') or {'count': 0, 'lines': []}
        seen = sum(len(v) for v in self.burrowers.values())
        res = {'log_file': self.log_file, 'log_offset_at_arm': (self.orig or {}).get('log_offset'), 'burrowers_seen': seen,
               'burrower_lines': b['count'], 'burrower_examples': b['lines'][:5], 'all_cannot_attach_lines': a['count'],
               'other_examples': [x for x in a['lines'] if 'BP_Burrower' not in x][:5]}
        if not self.log_file:
            self.check('o_no_attach_warning', 'WARN', 'no editor log found: nothing scanned', res)
        elif b['count']:
            self.check('o_no_attach_warning', 'FAIL', '%d "cannot attach" lines for BP_Burrower since arming (BeamSplineMeshComponent '
                       'still Static, C++ not rebuilt?): %s' % (b['count'], b['lines'][0][:300] if b['lines'] else ''), res)
        elif not seen:
            self.check('o_no_attach_warning', 'WARN', 'no Burrower was spawned: nothing to judge (%d other "cannot attach" lines)' % a['count'], res)
        else:
            self.check('o_no_attach_warning', 'PASS', 'no "cannot attach" line for BP_Burrower since arming (%d Burrower copies seen, '
                       '%d other "cannot attach" lines)' % (seen, a['count']), res)

    # ------------------------------------------------------------------ check m (stability), turns variant

    def eval_stable(self):
        """m: no NaN / inf in any head-path sample (bones, transforms, anim values); max bone speed while alive (skipping
        the first stable_skip_first_s after a Burrower appeared, and sampling gaps > 0.5 s) < stable_max_bone_speed;
        server vs client FollowYaw / FollowPitch (same player's Burrower, same frames, client lag 0..stable_sc_max_lag_s)
        mean abs difference < stable_sc_max_diff_deg."""
        TH = self.TH
        res = {'recs': {}, 'pairs': {}}
        nonfinite = 0
        first_bad = None
        max_speed = 0.0
        max_where = None
        body = self.B['body']
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                S = rec.get('path') or []
                if not S:
                    continue
                name = '%s:%s' % (role, rec['name'])
                rmax = 0.0
                rbad = 0
                prev = None
                for s in S:
                    vals = [s['loc'], s['vel'], s['mq'], s['mt'], s['fy'], s['fp'], s['dv'], s['dw']] + [p for p in s['b'] if p is not None]
                    if not bw_finite(*vals):
                        rbad += 1
                        if first_bad is None:
                            first_bad = {'rec': name, 't': round(s['t'], 3), 'phase': s['ph']}
                    if (prev is not None and prev['alive'] and s['alive'] and s['t'] - rec.get('first_t', 0.0) >= float(TH['stable_skip_first_s'])
                            and 1e-4 < s['t'] - prev['t'] <= 0.5):
                        dt = s['t'] - prev['t']
                        for j in range(5):
                            a, b = prev['b'][j], s['b'][j]
                            if a is None or b is None or not bw_finite(a, b):
                                continue
                            sp = bw_len(bw_sub(b, a)) / dt
                            if sp > rmax:
                                rmax = sp
                                if sp > max_speed:
                                    max_speed = sp
                                    max_where = {'rec': name, 'bone': body[j], 't': round(s['t'], 3), 'phase': s['ph'], 'speed': round(sp, 0)}
                    prev = s
                nonfinite += rbad
                res['recs'][name] = {'samples': len(S), 'nonfinite_samples': rbad, 'max_bone_speed_alive': bw_r(rmax, 0)}
        res['nonfinite_samples'] = nonfinite
        res['first_nonfinite'] = first_bad
        res['max_bone_speed_alive'] = bw_r(max_speed, 0)
        res['max_bone_speed_at'] = max_where
        # server vs client follow values
        anim_missing = False
        diffs = []
        cl = [r for r in self.burrowers['client'].values() if r.get('path')]
        for srec in self.burrowers['server'].values():
            SS = [s for s in (srec.get('path') or []) if s['alive'] and s['ph'] == 'follow' and s['fy'] is not None and s['fp'] is not None]
            if not srec.get('path'):
                continue
            if not SS:
                anim_missing = anim_missing or not any(s['fy'] is not None for s in srec['path'])
                continue
            cands = [r for r in cl if r.get('target_pid') == srec.get('target_pid')] or cl
            best = None
            for crec in cands:
                CS = [s for s in crec['path'] if s['alive'] and s['ph'] == 'follow' and s['fy'] is not None and s['fp'] is not None]
                if not CS:
                    continue
                d = bw_len(bw_sub(CS[0]['loc'], next((s['loc'] for s in SS if s['t'] >= CS[0]['t']), SS[-1]['loc'])))
                if best is None or d < best[0]:
                    best = (d, crec, CS)
            if best is None:
                continue
            crec, CS = best[1], best[2]
            ct = [s['t'] for s in CS]
            gaps = sorted(ct[i + 1] - ct[i] for i in range(len(ct) - 1)) or [1.0 / 30.0]
            step = max(gaps[len(gaps) // 2], 1e-3)
            pair = {'server': srec['name'], 'client': crec['name'], 'pid': srec.get('target_pid'), 'lags': []}
            lag = 0.0
            best_lag = None
            while lag <= float(TH['stable_sc_max_lag_s']) + 1e-6:
                tot = []
                per = [[] for _ in range(8)]
                ci = 0
                for s in SS:
                    want = s['t'] + lag
                    while ci + 1 < len(ct) and ct[ci + 1] <= want + 1e-6:
                        ci += 1
                    c = None
                    for cj in (ci, ci + 1):
                        if 0 <= cj < len(ct) and abs(ct[cj] - want) <= 0.5 * step + 1e-6:
                            c = CS[cj]
                            break
                    if c is None:
                        continue
                    va = list(s['fy']) + list(s['fp'])
                    vb = list(c['fy']) + list(c['fp'])
                    ds = [abs(a - b) for a, b in zip(va, vb) if a is not None and b is not None]
                    for j, (a, b) in enumerate(zip(va, vb)):
                        if a is not None and b is not None:
                            per[j].append(abs(a - b))
                    if ds:
                        tot.append(sum(ds) / len(ds))
                m = bw_mean(tot)
                pair['lags'].append([round(lag, 3), bw_r(m, 3), len(tot)])
                if m is not None and (best_lag is None or m < best_lag[1]):
                    best_lag = (lag, m, [bw_r(bw_mean(p), 2) for p in per], len(tot))
                lag += step
            if best_lag is not None:
                pair['zero_lag_mean_abs_diff_deg'] = pair['lags'][0][1]
                pair['best_lag_s'] = round(best_lag[0], 3)
                pair['best_mean_abs_diff_deg'] = bw_r(best_lag[1], 3)
                pair['best_per_value_deg'] = best_lag[2]
                pair['best_n'] = best_lag[3]
                diffs.append(best_lag[1])
            res['pairs']['%s~%s' % (srec['name'], crec['name'])] = pair
        bad = []
        if nonfinite:
            bad.append('%d samples with NaN/inf (first %s)' % (nonfinite, first_bad))
        if max_speed >= float(TH['stable_max_bone_speed']):
            bad.append('bone speed %.0f cm/s >= %.0f while alive (%s)' % (max_speed, float(TH['stable_max_bone_speed']), max_where))
        if diffs and max(diffs) >= float(TH['stable_sc_max_diff_deg']):
            bad.append('server vs client Follow* mean abs diff %.2f deg >= %.1f (best lag within %.2f s)' % (max(diffs), float(TH['stable_sc_max_diff_deg']), float(TH['stable_sc_max_lag_s'])))
        pairs_txt = ['%s: %s deg at lag 0, %s deg at lag %s s' % (k, p.get('zero_lag_mean_abs_diff_deg'), p.get('best_mean_abs_diff_deg'), p.get('best_lag_s'))
                     for k, p in res['pairs'].items() if 'best_lag_s' in p]
        txt = '%d NaN/inf samples of %d, max bone speed alive %.0f cm/s (%s)%s' % (
            nonfinite, sum(v['samples'] for v in res['recs'].values()), max_speed, (max_where or {}).get('bone'),
            ('; server vs client Follow* mean abs diff ' + '; '.join(pairs_txt)) if pairs_txt else '')
        if not res['recs']:
            self.check('m_stable', 'FAIL', 'no head path samples', res)
        elif bad:
            self.check('m_stable', 'FAIL', '; '.join(bad) + ' | ' + txt, res)
        elif anim_missing:
            self.check('m_stable', 'WARN', 'anim instance has no FollowYawDeg/FollowPitchDeg (old C++?): server vs client not compared; ' + txt, res)
        elif not diffs:
            self.check('m_stable', 'WARN', 'server vs client Follow* not compared (no client Burrower samples with values); ' + txt, res)
        else:
            self.check('m_stable', 'PASS', txt, res)

    # ------------------------------------------------------------------ check i (respawn)

    def ph_respawn(self):
        RS = self.respawn
        si = float((self.R.get('settings_during') or {}).get('SpawnInterval', 8.0))
        for role in ('server', 'client'):
            for rec in self.alive_burrowers(role):
                if rec['key'] in self.kill['old'][role]:
                    continue
                pid = self.target_pid(rec['actor'])
                if role == 'server' and pid not in RS['by_pid']:
                    RS['by_pid'][pid] = {'burrower': rec['name'], 'after_kill_s': round(self.now - RS['t0'], 2)}
                    self.event('respawned', pid=pid, burrower=rec['name'], after_kill_s=RS['by_pid'][pid]['after_kill_s'])
                    self.line('INFO', 'new Burrower %s for player %s, %.2f s after KillAll' % (rec['name'], pid, self.now - RS['t0']))
                elif role == 'client' and pid not in RS['client_seen']:
                    RS['client_seen'][pid] = round(self.now - RS['t0'], 2)
        pids = list(self.players.keys())
        all_s = all(p in RS['by_pid'] for p in pids)
        all_c = all(p in RS['client_seen'] for p in pids) or self.cw is None
        late = self.now - RS['t0'] > si + self.TH['respawn_tol_late_s'] + self.T['respawn_margin_s']
        if (all_s and all_c and self.now - RS['t0'] > si) or late:
            res = {'SpawnInterval': si, 'server': RS['by_pid'], 'client_seen_after_s': RS['client_seen'],
                   'settings_at_kill': self.R.get('settings_at_kill')}
            ok = all_s and all_c
            notes = []
            for p in pids:
                e = RS['by_pid'].get(p)
                if not e:
                    notes.append('player %s: no new Burrower within %.0f s' % (p, self.now - RS['t0']))
                    ok = False
                    continue
                if not (si - self.TH['respawn_tol_early_s'] <= e['after_kill_s'] <= si + self.TH['respawn_tol_late_s']):
                    notes.append('player %s: new one after %.2f s (SpawnInterval %.1f)' % (p, e['after_kill_s'], si))
                    ok = False
            if not all_c:
                notes.append('client did not see all new Burrowers: %s' % RS['client_seen'])
            s = ['p%s after %.2f s' % (p, e['after_kill_s']) for p, e in RS['by_pid'].items()]
            self.check('i_respawn', 'PASS' if ok else 'FAIL', ('new Burrower per player after SpawnInterval %.1f s: %s' % (si, ', '.join(s))) if ok else '; '.join(notes), res)
            if RS['by_pid']:
                self.set_phase('respawned')
            else:
                self.finish('ok (no respawn)')

    # ------------------------------------------------------------------ sampling

    def sample(self):
        ph = self.phase
        roles = [('server', self.sw)] + ([('client', self.cw)] if self.cw is not None else [])
        # distances (b): from the spawn to the end of the follow phase
        if ph in ('spawn', 'follow') and self.due('dist', self.S['dist_dt']):
            for role, w in roles:
                pawns = self.players_in(w)
                for rec in self.alive_burrowers(role):
                    try:
                        b = rec['actor']
                        pid = self.target_pid(b)
                        rec['target_pid'] = pid
                        p = pawns.get(pid)
                        if p is None:
                            continue
                        bl = bw_vec(b.get_actor_location())
                        d = bw_len(bw_sub(bl, bw_vec(p.get_actor_location())))
                        tr = rec['dist'][-1][2] if rec['dist'] else 0.0
                        if rec.get('last_loc') is not None:
                            tr += bw_len(bw_sub(bl, rec['last_loc']))
                        rec['last_loc'] = bl
                        rec['dist'].append((self.now, d, tr))
                    except Exception:
                        self.err('dist')
        # poses (c, f) during the follow phase; rotor (d) every frame inside its window
        if ph == 'follow':
            rw0 = self.S['rotor_window_start']
            in_rotor = rw0 <= self.pt() <= rw0 + self.S['rotor_window_s']
            pose_due = self.due('pose', self.S['pose_dt'])
            for role, w in roles:
                for rec in self.alive_burrowers(role):
                    if rec.get('mesh') is None:
                        continue
                    try:
                        if in_rotor and self.B['rotor'] in rec['bones']:
                            t, q = self.comp_xf(rec, self.B['rotor'])
                            ai = rec['mesh'].get_anim_instance()
                            ang = float(bw_get(ai, 'rotor_angle_deg')) if ai is not None and bw_get(ai, 'rotor_angle_deg') is not None else None
                            rec['rotor'].append((self.now, t, q, ang))
                        if pose_due:
                            self.sample_pose(rec)
                    except Exception:
                        self.err('pose')
        # head path (turns variant): living Burrowers in spawn + follow every path_dt; after KillAll every frame for
        # kill_track_s (the dead ones too: death frame, ragdoll carry, NaN watch)
        if self.recording:
            if ph in ('spawn', 'follow') and self.due('path', self.S['path_dt']):
                for role, w in roles:
                    for rec in self.alive_burrowers(role):
                        self.path_sample(rec)
            elif ph == 'kill' and self.pt() <= self.S['kill_track_s']:
                killed = set(e['rec']['key'] for e in self.kill.get('recs', {}).values())
                for role, w in roles:
                    for rec in self.burrowers[role].values():
                        if rec['key'] in killed and not rec.get('gone') and bw_valid(rec.get('actor')):
                            self.path_sample(rec)
        # tiles (e) from the spawn until the damage phase (orbit variant: until the players leave, for p's ring)
        if ((ph in ('spawn', 'follow', 'cut', 'cut_settle') or (self.orbit_on and ph in BW_ORBIT_TILE_PHASES))
                and self.due('tiles', self.S['tile_dt'])):
            for role, w in roles:
                self.tiles_step(role, w)
            if ph == 'cut':
                self.cut_diag()
        # orbit variant: the active circling window (p, q, r) and the bridges under test (s)
        if self.orbit_on:
            try:
                self.orbit_sample()
            except Exception:
                self.err('orbit_sample')
            try:
                self.bridge_tick()
            except Exception:
                self.err('bridge_tick')
            if self.due('bridge_cost', 1.0):
                try:
                    self.bridge_cost_sample()
                except Exception:
                    self.err('bridge_cost')
        # health (g)
        if ph == 'damage' and self.due('health', self.S['health_dt']):
            row = {'t': round(self.pt(), 2)}
            for role, w in roles:
                for rec in self.alive_burrowers(role):
                    row['%s:%s' % (role, rec['name'])] = self.health(rec['actor'])[0]
            self.damage['samples'].append(row)
        if self.due('summary', self.S['summary_dt']):
            self.summary(roles)

    def sample_pose(self, rec):
        names = rec['bones']
        X = {}
        for n in names:
            X[n] = self.comp_xf(rec, n)
        body = self.B['body']
        ai = rec['mesh'].get_anim_instance()
        amp = bw_get(ai, 'wave_amplitude_deg') if ai is not None else None
        wt = bw_get(ai, 'wave_time') if ai is not None else None
        if body[0] in X and body[4] in X:
            j0 = X[body[0]][0]
            rec['lateral'].append((self.now, X[body[2]][0][1] - j0[1] if body[2] in X else None,
                                   X[body[3]][0][1] - j0[1] if body[3] in X else None, X[body[4]][0][1] - j0[1],
                                   float(amp) if amp is not None else None, float(wt) if wt is not None else None))
        anc = self.B['pipe_anchor']
        if anc not in X:
            return
        ta, qa = X[anc]
        qai = bw_qconj(qa)
        rest_a = rec['rest'].get(anc)
        for ch in (self.rig or {}).get('chains', []):
            b01, bend = ch['bones'][0], ch['end_bone']
            if b01 not in X or bend not in X:
                continue
            p = rec['pipes'].get(ch['name'])
            if p is None:
                r01 = rec['rest'].get(b01)
                rend = rec['rest'].get(bend)
                if rest_a and r01 and rend:
                    rest01 = bw_len(bw_sub(r01[0], rest_a[0]))
                    restend = bw_len(bw_sub(rend[0], rest_a[0]))
                    qri = bw_qconj(rest_a[1])
                    l01 = bw_qrot(qri, bw_sub(r01[0], rest_a[0]))
                    lend = bw_qrot(qri, bw_sub(rend[0], rest_a[0]))
                else:   # no ref pose: the first live sample is the rest
                    rest01 = bw_len(bw_sub(X[b01][0], ta))
                    restend = bw_len(bw_sub(X[bend][0], ta))
                    l01 = bw_qrot(qai, bw_sub(X[b01][0], ta))
                    lend = bw_qrot(qai, bw_sub(X[bend][0], ta))
                p = {'rest01': rest01, 'restend': restend, 'l01': l01, 'lend': lend, 'drift01': 0.0, 'driftend': 0.0, 'loc01': 0.0, 'locend': 0.0,
                     'mid': {m: BwStat() for m in self.pipe_mids(ch) if m in X}, 'n': 0}
                rec['pipes'][ch['name']] = p
            p['n'] += 1
            p['drift01'] = max(p['drift01'], abs(bw_len(bw_sub(X[b01][0], ta)) - p['rest01']))
            p['driftend'] = max(p['driftend'], abs(bw_len(bw_sub(X[bend][0], ta)) - p['restend']))
            p['loc01'] = max(p['loc01'], bw_len(bw_sub(bw_qrot(qai, bw_sub(X[b01][0], ta)), p['l01'])))
            p['locend'] = max(p['locend'], bw_len(bw_sub(bw_qrot(qai, bw_sub(X[bend][0], ta)), p['lend'])))
            for m, stat in p['mid'].items():
                if m in X:
                    stat.add(bw_qrot(qai, bw_sub(X[m][0], ta)))

    def resolve_pf_names(self, ai):
        """Which BW_PF_PROPS names this anim instance has (once per run; old C++ -> False entries)."""
        names = {}
        for k, cands in BW_PF_PROPS.items():
            names[k] = False
            for n in cands:
                try:
                    ai.get_editor_property(n)
                    names[k] = n
                    break
                except Exception:
                    continue
        self.pf_names = names
        missing = sorted(k for k, v in names.items() if not v)
        self.R['anim_pf_props'] = {k: v for k, v in names.items()}
        self.line('INFO' if not missing else 'WARN', 'anim instance path-follow / death properties: %s%s' % (
            {k: v for k, v in names.items() if v}, (' MISSING %s (old C++ / not rebuilt?): j, k, l, m report WARN for those parts' % missing) if missing else ''))

    def anim_follow(self, ai):
        """([FollowYawDeg1..4], [FollowPitchDeg1..4], DeathVelocity, DeathAngularVelocity, bIsDead) of the anim instance;
        None for what it does not have."""
        if ai is None:
            return None, None, None, None, None
        if self.pf_names is None:
            self.resolve_pf_names(ai)
        N = self.pf_names

        def num(k):
            n = N.get(k)
            if not n:
                return None
            try:
                return float(ai.get_editor_property(n))
            except Exception:
                return None

        def vec(k):
            n = N.get(k)
            if not n:
                return None
            try:
                return bw_vec(ai.get_editor_property(n))
            except Exception:
                return None
        fy = [num('fy%d' % i) for i in range(1, 5)]
        fp = [num('fp%d' % i) for i in range(1, 5)]
        dead = bw_get(ai, 'is_dead')
        return (fy if any(v is not None for v in fy) else None, fp if any(v is not None for v in fp) else None,
                vec('dv'), vec('dw'), bool(dead) if dead is not None else None)

    def path_sample(self, rec):
        """One head-path sample of a Burrower: actor, mesh transform, J0..J4 world, anim path-follow / death values."""
        b = rec.get('actor')
        mesh = rec.get('mesh')
        if mesh is None or not bw_valid(b):
            return
        P = rec.setdefault('path', [])
        if len(P) >= 6000:
            return
        try:
            dead = bool(b.is_burrower_dead())
        except Exception:
            dead = False
        try:
            x = mesh.get_world_transform()
            s = {'t': self.now, 'ph': self.phase, 'alive': not dead, 'loc': bw_vec(b.get_actor_location()), 'vel': bw_vec(b.get_velocity()),
                 'mt': bw_vec(x.translation), 'mq': bw_quat(x.rotation), 'ms': bw_vec(x.scale3d)}
        except Exception:
            self.err('path_xf')
            return
        s['b'] = [self.bone_world(rec, n) if n in rec.get('bones', []) else None for n in self.B['body']]
        try:
            ai = mesh.get_anim_instance()
        except Exception:
            ai = None
        s['fy'], s['fp'], s['dv'], s['dw'], s['ad'] = self.anim_follow(ai)
        P.append(s)
        if dead and rec.get('death_t') is None:
            rec['death_t'] = self.now
            rec['death_base'] = {'actor': s['loc'], 'bones': dict(zip(self.B['body'], s['b'])), 'mq': s['mq']}
            self.event('death_seen', role=rec['role'], name=rec['name'], after_kill_s=round(self.now - self.kill.get('t0', self.now), 3))

    def rest_body(self, rec):
        """Component-space reference positions of J0..J4 (mesh ref pose, else the design numbers)."""
        out = []
        for i, n in enumerate(self.B['body']):
            r = rec.get('rest', {}).get(n)
            out.append(tuple(r[0]) if r else BW_REST_BODY[i])
        return out

    def write_headpath(self):
        """<out_dir>/pie_headpath_<run>.json: every head-path sample of every Burrower on both machines."""
        cols = (['t', 'phase', 'alive'] + ['%s_%s' % (n, a) for n in self.B['body'] for a in 'xyz'] + ['actor_' + a for a in 'xyz'] +
                ['vel_' + a for a in 'xyz'] + ['mesh_q' + a for a in 'xyzw'] + ['mesh_' + a for a in 'xyz'] +
                ['FollowYawDeg%d' % i for i in range(1, 5)] + ['FollowPitchDeg%d' % i for i in range(1, 5)] +
                ['DeathVelocity_' + a for a in 'xyz'] + ['DeathAngularVelocity_' + a for a in 'xyz'] + ['anim_dead'])
        out = {'script': BW_SCRIPT_VERSION, 'run_name': self.cfg['run_name'], 'armed_utc': self.R['armed_utc'], 'columns': cols,
               'kill_t': self.kill.get('t0'), 'anim_props': self.pf_names, 'roles': {}}
        n_all = 0
        for role in ('server', 'client'):
            for rec in self.burrowers[role].values():
                P = rec.get('path')
                if not P:
                    continue
                rows = []
                for s in P:
                    row = [round(s['t'], 4), s['ph'], s['alive']]
                    for p in s['b']:
                        row += list(bw_r(p, 1)) if p is not None else [None, None, None]
                    row += bw_r(s['loc'], 1) + bw_r(s['vel'], 1) + bw_r(s['mq'], 6) + bw_r(s['mt'], 1)
                    row += [bw_r(v, 3) for v in (s['fy'] or [None] * 4)] + [bw_r(v, 3) for v in (s['fp'] or [None] * 4)]
                    row += (bw_r(s['dv'], 1) if s['dv'] else [None] * 3) + (bw_r(s['dw'], 2) if s['dw'] else [None] * 3) + [s['ad']]
                    rows.append(row)
                n_all += len(rows)
                out['roles'].setdefault(role, {})[rec['name']] = {'target_pid': rec.get('target_pid'), 'first_t': rec.get('first_t'),
                                                                   'death_t': rec.get('death_t'), 'rest_body': self.rest_body(rec),
                                                                   'pf_cfg': rec.get('pf_cfg'), 'samples': rows}
        if not n_all:
            return
        path = os.path.join(self.out_dir, 'pie_headpath_%s.json' % self.cfg['run_name'])
        with open(path + '.tmp', 'w') as f:
            json.dump(out, f, default=str)
        os.replace(path + '.tmp', path)
        self.headpath_written = path
        self.R['headpath_file'] = path

    def cut_diag(self):
        """Cut phase geometry: rotor box vs the hover point and the tile tops under it (server)."""
        try:
            d = self.R['series'].setdefault('cut_diag', [])
            if len(d) > 60:
                return
            sp = self.players_in(self.sw)
            for rec in self.alive_burrowers('server'):
                rb = rec.get('rotor_box')
                if rb is None:
                    continue
                c = bw_vec(rb.get_world_location())
                pid = self.target_pid(rec['actor'])
                p = sp.get(pid)
                hv = self.players.get(pid, {}).get('hover')
                d.append({'t': round(self.pt(), 1), 'burrower': rec['name'], 'rotor': bw_r(c), 'extent': bw_r(rec['rotor_extent']),
                          'pawn': bw_r(bw_vec(p.get_actor_location())) if p else None, 'hover': bw_r(hv),
                          'rotor_to_hover_h': bw_r(bw_len2d(bw_sub(c, hv))) if hv else None,
                          'box_bottom_minus_tile_top': bw_r(c[2] - rec['rotor_extent'][2] - (hv[2] - self.M['cut_hover_z'])) if hv else None})
        except Exception:
            self.err('cut_diag')

    def summary(self, roles):
        s = {'t': round(self.now, 1), 'phase': self.phase, 'fps_est': self.fps, 'worlds': {}}
        for role, w in roles:
            info = {'burrowers': []}
            pawns = self.players_in(w)
            info['pawns'] = {str(k): bw_r(bw_vec(v.get_actor_location()), 0) for k, v in pawns.items() if bw_valid(v)}
            for rec in self.burrowers[role].values():
                b = rec.get('actor')
                if rec.get('gone') or not bw_valid(b):
                    continue
                try:
                    e = {'name': rec['name'], 'pid': rec.get('target_pid'), 'loc': bw_r(bw_vec(b.get_actor_location()), 0),
                         'speed': round(bw_len(bw_vec(b.get_velocity())), 0), 'dead': bool(b.is_burrower_dead()), 'health': self.health(b)[0]}
                    ai = rec['mesh'].get_anim_instance() if rec.get('mesh') else None
                    if ai is not None:
                        e['anim'] = {'rotor': bw_r(bw_get(ai, 'rotor_angle_deg')), 'spin': bw_r(bw_get(ai, 'rotor_spin_speed')),
                                     'wave_t': bw_r(bw_get(ai, 'wave_time'), 3), 'amp': bw_r(bw_get(ai, 'wave_amplitude_deg'), 2),
                                     'dead': bw_get(ai, 'is_dead')}
                    else:
                        e['anim'] = None
                    info['burrowers'].append(e)
                except Exception:
                    continue
            s['worlds'][role] = info
        if len(self.R['samples']) < 400:
            self.R['samples'].append(s)

    # ================================================================== orbit variant (p, q, r, s)
    # orbit.enabled (bw_pie_config_orbit.json). After the spawn (a) the parts in orbit.parts run in order:
    #  'player':  the players fly their lane for approach_s, then hover still over a tile (choose_hover_points): p;
    #             then they fly off along the lane at leave_speed: r.
    #  'ship':    an AAirshipPawn (a free placed one, else ship_spawn_cmd in the server world) is boarded by the player
    #             controller ship_board_index (Aura.Airship.Board), parked (q pilot), driven per ship_drives (Galleon
    #             orders through AAirshipPawn::DebugSetInput: judged circle windows round the moving hull), braked,
    #             left with Aura.Airship.Exit (the pilot then stands on the deck: q rider).
    #  'bridges': a server Burrower is teleported onto one wooden and one stone AMyHexBridge and under a second stone
    #             one (through its rock layers), then a planner batch is forced (ExtendPath) and watched: s.
    # The orbit state is read from the server Burrower (OrbitMode etc., not replicated); a build without it: WARN.

    def orbit_preflight(self, note, use_cls):
        """Read-only notes: the new ABurrowerCharacter properties on the BP CDO, AMyHexBridge's new functions, the
        airship class."""
        try:
            bcdo = unreal.get_default_object(use_cls) if use_cls else None
            if bcdo is not None:
                have = {}
                for k, cands in BW_ORBIT_STATE.items():
                    have[k] = next((n for n in cands if bw_get(bcdo, n) is not None), None)
                vals = {}
                miss = []
                for k in BW_ORBIT_NEW_CFG:
                    names, dflt = BW_ORBIT_CFG[k]
                    v = bw_get(bcdo, *names)
                    if v is None:
                        miss.append(names[0])
                    vals[k] = v
                self.R['orbit_bp'] = {'state': have, 'settings': vals, 'missing': miss}
                bad = sorted(k for k, v in have.items() if not v)
                note('PASS' if not bad and not miss else 'WARN', 'BP_Burrower orbit / bridge properties: state %s, settings %s%s' % (
                    have, json.dumps(vals, default=str), (' MISSING state %s settings %s (old build?): p, q, r, s report WARN for those parts' % (bad, miss)) if (bad or miss) else ''))
                # the bridge-check timing (2026-11-29) and the mesh's class-default tick option (kept on the server copies)
                cost = dict((k, next((n for n in cands if bw_get(bcdo, n) is not None), None)) for k, cands in BW_BRIDGE_COST.items())
                tick = bw_enum_name(bw_get(bw_get(bcdo, 'mesh'), 'visibility_based_anim_tick_option'))
                self.R['orbit_bp'].update({'bridge_cost_props': cost, 'mesh_tick_option_default': tick,
                                           'refresh_bones_on_server': bw_get(bcdo, 'refresh_bones_on_server')})
                note('PASS' if all(cost.values()) else 'WARN', 'BP_Burrower bridge-check timing properties %s%s; mesh VisibilityBasedAnimTickOption default %s, '
                     'bRefreshBonesOnServer %s (server copies keep it: orbit.server_default_tick %s; judged while circling: '
                     'orbit.tick_expect %s = the default far from live bridges, AlwaysTickPoseAndRefreshBones near one)' % (
                         cost, '' if all(cost.values()) else ' (old build: the bridge pass cost is not reported)', tick,
                         bw_get(bcdo, 'refresh_bones_on_server'), self.O.get('server_default_tick'), self.O.get('tick_expect')))
                # u_circle_pose: the circling pose refresh counters (2026-11-29c C++; the Python stub predates them)
                if 'u_circle_pose' in self.check_order:
                    cp = dict((k, next((n for n in cands if bw_get(bcdo, n) is not None), None)) for k, cands in BW_CIRCLE_POSE.items())
                    self.R['orbit_bp']['circle_pose_props'] = cp
                    note('PASS' if all(cp.values()) and tick == BW_TICK_POSE else 'WARN',
                         'u_circle_pose: BP_Burrower counters %s, mesh tick option default %s%s' % (
                             cp, tick, '' if all(cp.values()) else ' (old build: u reports WARN "u not exercised")'))
        except Exception as e:
            note('WARN', 'could not read the orbit properties on the BP_Burrower CDO: %r' % e)
        for key, why in sorted(self.extra_off.items()):
            note('INFO', '%s switched on but not in this run: %s' % (key, why))
        if 'v_spawn_ship' in self.check_order:
            O = self.O
            note('INFO' if O.get('ship_rider') else 'WARN', 'v_spawn_ship: deck rider%s on the ship at %s (DebugSetInput on the unpiloted '
                 'server copy), KillAll + Aura.Burrower.SpawnNow per case%s' % (
                     (' + gunner (Aura.Airship.Mount %d %d)' % (int(O.get('ship_board_index') or 0), int(O.get('v_gunner_station') or 0)))
                     if O.get('v_gunner', True) else ' only (orbit.v_gunner off)', O.get('v_drive_label'),
                     '' if O.get('ship_rider') else '; orbit.ship_rider is off: v will be WARN "not exercised"'))
        # t_match_ship: the 2026-11-29 settings flag, and whether this run's PIE session will have a team match
        flag, src = self.match_flag()
        self.R['match_flag'] = {'bTargetShipBorneDuringMatch': flag, 'read_as': src, 'match_enable_for_run': self.cfg.get('match_enable')}
        if 't_match_ship' in self.check_order:
            on = self.cfg.get('match_enable') is not None and int(self.cfg['match_enable']) == 1
            note('INFO' if flag is not None else 'WARN', 'UBurrowerSettings bTargetShipBorneDuringMatch %s (%s); t_match_ship %s' % (
                flag, src or 'not on the CDO: old build?',
                'runs in this session (match_enable 1: the team match starts at InitGame)' if on else
                'will be WARN "not exercised": match_enable %s for this run (a team match only starts at InitGame; '
                'bw_pie_run_orbit_player.py BW_ORBIT_MATCH runs the match session)' % self.cfg.get('match_enable')))
        bc = bw_load_cls('MyHexBridge', BW_BRIDGE_CLASS)
        fns = dict((n, bw_has(bc, n)) for n in ('collapse_whole_from', 'is_collapsing_or_collapsed', 'get_ends', 'has_end_tile_collapsed'))
        self.R['orbit_bridge_api'] = fns
        note('PASS' if bc and all(fns.values()) else 'WARN', 'AMyHexBridge %s, functions %s%s' % (
            'found' if bc else 'MISSING', fns, '' if bc and all(fns.values()) else ' (old build: s reports WARN)'))
        ac = bw_load_cls('AirshipPawn', BW_AIRSHIP_CLASS)
        afn = dict((n, bw_has(ac, n)) for n in ('get_pilot', 'has_pilot', 'is_airship_dead', 'debug_set_input', 'debug_clear_input',
                                                'set_control_scheme', 'get_control_scheme'))
        afn['AirshipControlScheme'] = getattr(unreal, 'AirshipControlScheme', None) is not None
        self.R['orbit_airship_api'] = afn
        note('PASS' if ac and all(afn.values()) else 'WARN', 'AAirshipPawn %s, functions %s%s' % (
            'found' if ac else 'MISSING', afn, '' if ac else ' (q reports WARN: no airship case)'))
        pc = bw_load_cls('MyHexPathSpawner', BW_PATH_SPAWNER_CLASS)
        self.R['orbit_path_api'] = {'class': bool(pc), 'extend_path': bw_has(pc, 'extend_path'), 'get_path_spline': bw_has(pc, 'get_path_spline')}
        note('PASS' if pc and bw_has(pc, 'extend_path') else 'WARN', 'AMyHexPathSpawner %s, extend_path %s (s forces a planner batch with it: orbit.bridge_rebuild %s)' % (
            'found' if pc else 'MISSING', bw_has(pc, 'extend_path'), self.O.get('bridge_rebuild')))

    def match_flag(self):
        """(UBurrowerSettings::bTargetShipBorneDuringMatch on the CDO, the name it was read as); (None, None) on a build
        without it. UBurrowerSettings is no Python type: the CDO from its class path, as the other Burrower settings."""
        try:
            cdo = bw_settings_cdo()
        except Exception:
            cdo = None
        if cdo is None:
            return None, None
        for n in BW_MATCH_FLAG:
            try:
                return bool(cdo.get_editor_property(n)), n
            except Exception:
                continue
        return None, None

    def match_state(self, w=None):
        """{'active': UMyTeamLibrary::IsMatchActive (game state phase != None), 'phase': AMyGameState::GetMatchPhase name}
        of world w (the server world); None values on a build without them."""
        w = w or self.sw
        out = {'active': None, 'phase': None}
        lib = getattr(unreal, 'MyTeamLibrary', None)
        if lib is not None and w is not None:
            try:
                out['active'] = bool(lib.is_match_active(w))
            except Exception:
                out['active'] = None
        try:
            gs = unreal.GameplayStatics.get_game_state(w)
            out['phase'] = bw_enum_name(bw_call(gs, 'get_match_phase'))
        except Exception:
            pass
        return out

    def orbit_debug(self, on):
        """Aura.Burrower.DebugOrbit orbit.debug_orbit during the orbit parts, the original value after (None: untouched)."""
        if self.O.get('debug_orbit') is None:
            return
        try:
            v = int(self.O['debug_orbit']) if on else int(self.orig.get('cvar_debug_orbit', 0) or 0)
            self.console('Aura.Burrower.DebugOrbit %d' % v)
            self.R['cvar_debug_orbit_%s' % ('on' if on else 'off')] = unreal.SystemLibrary.get_console_variable_int_value('Aura.Burrower.DebugOrbit')
        except Exception:
            self.err('cvar_debug_orbit')

    def orbit_begin(self):
        self.orbit_parts = [p for p in (self.O.get('parts') or []) if p in BW_ORBIT_CHECKS]
        self.R['orbit_parts'] = list(self.orbit_parts)
        if 'player' in self.orbit_parts or 'ship' in self.orbit_parts:
            self.orbit_debug(True)
        self.orbit_next_part()

    def orbit_next_part(self):
        self.ow = None
        if not self.orbit_parts:
            self.orbit_debug(False)
            self.finish('ok')
            return
        part = self.orbit_parts.pop(0)
        self.event('orbit_part', part=part)
        self.line('INFO', 'orbit variant: part %s' % part)
        if part == 'player':
            self.p_begin()
        elif part == 'ship':
            self.q_begin()
        else:
            self.s_begin()

    # ---- player diagnostics + keep-alive (2026-11-29b)
    # Server world, from the warmup to the end of the run. Per frame, for each player's character (a pilot's is his
    # ship's pilot): alive (IMyCombatInterface IsDead), Health / MaxHealth (his ASC, UMyAttributeSet), the pawn changing
    # or going; every player_diag_dt a full sample (R['series']['player_diag']). A Health drop or a death gets the
    # evidence of that frame (diag_evidence) and, >= 1.5 s later, the editor log lines of that frame (diag_resolve:
    # bw_log_damage_match); a death gets a verdict (bw_diag_verdict) and one log line. What Python cannot read: an instant
    # effect's spec after it ran (no active effect), AbilityAsync_WaitGameplayEffectApplied / WaitAttributeChanged (their
    # factories are BlueprintInternalUseOnly: not in the stub), OnGameplayEffectAppliedDelegateToSelf and OnDeathDelegate
    # (native, not UPROPERTY), AMyHexPlatform's activated / collapsed tiles (no Blueprint access): hence the log lines
    # (LogGameplayEffects at Log for the run), the ISM tile instances and the rotor boxes the harness records.

    def diag_err(self, where):
        """self.err for the diagnostics, at most 3 tracebacks per place (it runs every frame: a broken read must neither
        flood R['errors'] nor end the run); the rest are only counted in R['diag_errors']."""
        cnt = self.R.setdefault('diag_errors', {})
        cnt[where] = cnt.get(where, 0) + 1
        if cnt[where] <= 3:
            self.err('diag_' + where)

    def diag_begin(self):
        O = self.O
        DG = self.DG = {'p': {}, 'pending': [], 'drops_n': 0, 'drop_lines': 0, 'refills_n': 0, 'refills': [], 'log': [],
                        'log_off': None, 'log_read_wall': 0.0, 'tiles': {}, 'ka_warned': False, 'kill_z': None, 'dead_tag': None,
                        'ship_cls': bw_load_cls('AirshipPawn', BW_AIRSHIP_CLASS), 'diag': bool(O.get('player_diag', True)),
                        'ka': bool(O.get('keep_alive')), 't0': self.now,
                        'series': {'cols': ['t', 'phase', 'pid', 'pawn', 'alive', 'health', 'max', 'z', 'mode', 'tile_platform', 'tile',
                                            'sentinels', 'sentinel_nearest_cm', 'rotor_margin_cm', 'body_gap_cm', 'ship'], 'rows': []}}
        self.R['series']['player_diag'] = DG['series']
        try:
            DG['kill_z'] = bw_r(bw_get(self.sw.get_world_settings(), 'kill_z'), 1)
        except Exception:
            DG['kill_z'] = None
        try:
            t = unreal.GameplayTag()
            t.import_text('(TagName="State.Dead")')
            DG['dead_tag'] = t
        except Exception:
            DG['dead_tag'] = None
        if self.log_file:
            try:
                DG['log_off'] = os.path.getsize(self.log_file)
            except Exception:
                DG['log_off'] = None
        ge_log = None
        if DG['diag'] and O.get('diag_log_ge'):
            # "Executed: <GE>" and the Health update lines are LogGameplayEffects at Log; the category's default is Display
            try:
                unreal.SystemLibrary.execute_console_command(None, 'log LogGameplayEffects Log')
                self.orig['log_gameplay_effects'] = 'Display'
                ge_log = 'Log (Display after the run)'
            except Exception:
                self.diag_err('log_verbosity')
        self.R['keep_alive'] = {'on': DG['ka'], 'dt_s': O.get('keep_alive_dt'), 'low_frac': O.get('keep_alive_low_frac'),
                                'ge_fallback': O.get('keep_alive_ge'), 'refills': 0}
        self.R['player_diag_setup'] = {'started_t': round(self.now, 2), 'phase': self.phase, 'kill_z': DG['kill_z'],
                                       'log_gameplay_effects': ge_log, 'sentinel_lib': getattr(unreal, 'MechSentinelCombatLibrary', None) is not None}
        self.line('INFO', 'player diagnostics %s (every frame + every %.1f s; KillZ %s; LogGameplayEffects %s), keep-alive %s (every %.1f s, '
                  'at once under %.0f %% MaxHealth)' % ('on' if DG['diag'] else 'off', float(O.get('player_diag_dt') or 0.5), DG['kill_z'],
                                                        ge_log or 'unchanged', 'ON' if DG['ka'] else 'off', float(O.get('keep_alive_dt') or 1.0),
                                                        100.0 * float(O.get('keep_alive_low_frac') or 0.0)))

    def diag_chars(self):
        """{pid: (character or None, ship or None)} of the server world's players: a pilot's pawn is his ship, so his
        character is the ship's pilot (else the last character seen for him while it exists); a player known before
        whose pawn is gone: (None, None)."""
        DG = self.DG
        out = {}
        for pid, pawn in self.players_in(self.sw).items():
            ship = None
            ch = pawn
            if not bw_is_a(pawn, unreal.Character):
                ship = pawn if bw_is_a(pawn, DG.get('ship_cls')) else None
                ch = bw_call(pawn, 'get_pilot') if ship is not None else None
                if ch is None:
                    last = (DG['p'].get(pid) or {}).get('char')
                    ch = last if bw_valid(last) else None
            out[pid] = (ch, ship)
        for pid in DG['p']:
            if pid not in out:
                out[pid] = (None, None)
        return out

    def diag_tick(self):
        if self.DG is None:
            if self.sw is None or self.phase in ('arming', 'wait_pie', 'wait_pawns', 'post_end'):
                return
            if not (self.O.get('player_diag', True) or self.O.get('keep_alive')):
                self.DG = {'off': True}
                return
            self.diag_begin()
        DG = self.DG
        if DG.get('off') or self.done:
            return
        full = DG['diag'] and self.due('diag', float(self.O.get('player_diag_dt') or 0.5))
        for pid, (ch, ship) in self.diag_chars().items():
            try:
                self.diag_player(pid, ch, ship, full)
            except Exception:
                self.diag_err('player')
        if DG['diag'] and time.time() - DG['log_read_wall'] >= 2.0:
            DG['log_read_wall'] = time.time()
            self.diag_log_read()
        try:
            self.diag_resolve(False)
        except Exception:
            self.diag_err('resolve')

    def diag_player(self, pid, ch, ship, full):
        DG = self.DG
        O = self.O
        P = DG['p'].get(pid)
        if P is None:
            P = DG['p'][pid] = {'pid': pid, 'char': None, 'key': None, 'name': None, 'h': None, 'm': None, 'dead': False,
                                'hist': [], 'body': [], 'tile': None, 'last_loc': None, 'ka_next': -1e9, 'deaths': 0, 'ship': None,
                                'last_drop': None}
        key = ch.get_path_name() if bw_valid(ch) else None
        if key != P['key']:
            if P['key'] is not None and not P['dead']:
                # the character went (destroyed: KillZ, a respawn) or was replaced without being seen dead
                self.diag_death(pid, P, ship, 'disappeared' if key is None else 'replaced by %s' % ch.get_name())
            if P['key'] is not None or key is not None:
                self.event('player_pawn', pid=pid, old=P['name'], new=ch.get_name() if key else None)
            P.update({'char': ch if key else None, 'key': key, 'name': ch.get_name() if key else None, 'h': None, 'm': None,
                      'dead': False, 'hist': [], 'body': [], 'tile': None, 'last_drop': None})
        if key is None:
            return
        P['ship'] = ship.get_name() if ship is not None else None
        dead = self.diag_is_dead(ch)
        h, m = self.health(ch)
        loc = bw_vec(ch.get_actor_location())
        P['last_loc'] = loc
        P['hist'].append((self.now, loc[2], h))
        while P['hist'] and P['hist'][0][0] < self.now - 4.0:
            P['hist'].pop(0)
        if DG['diag']:
            self.diag_body_track(P, loc, ch)
        if h is not None and P['h'] is not None and h < P['h'] - 0.01:
            self.diag_drop(pid, P, ch, ship, P['h'], h, m)
        if h is not None:
            P['h'] = h
        if m is not None:
            P['m'] = m
        if dead and not P['dead']:
            self.diag_death(pid, P, ship, 'dead')
        if full:
            try:
                self.diag_sample(pid, P, ch, ship, h, m, dead, loc)
            except Exception:
                self.diag_err('sample')
        # keep-alive: only a living player, after the drop above is on record
        if DG['ka'] and not dead and not P['dead'] and h is not None and m and 0.0 < h < m - 0.01:
            if self.now >= P['ka_next'] or h < float(O.get('keep_alive_low_frac') or 0.0) * m:
                P['ka_next'] = self.now + float(O.get('keep_alive_dt') or 1.0)
                self.keep_alive_refill(pid, P, ch, h, m)

    def diag_is_dead(self, ch):
        """IMyCombatInterface::IsDead (AMyCharBase: bIsDead, set in the death multicast); else the State.Dead loose tag on
        his ASC (it stays on the PlayerState's ASC until the respawned pawn clears it)."""
        v = bw_call(ch, 'is_dead')
        if isinstance(v, bool):
            return v
        try:
            asc = unreal.AbilitySystemLibrary.get_ability_system_component(ch)
            if asc is not None and self.DG.get('dead_tag') is not None:
                return bool(asc.has_matching_gameplay_tag(self.DG['dead_tag']))
        except Exception:
            self.diag_err('is_dead')
        return False

    def diag_caps(self, ch):
        try:
            c = bw_get(ch, 'capsule_component')
            return float(c.get_scaled_capsule_radius()), float(c.get_scaled_capsule_half_height())
        except Exception:
            return 60.0, 90.0

    def diag_body_track(self, P, loc, ch):
        """Per frame: the nearest Burrower body capsule to him (J0..J4 world positions; each PA capsule as a sphere of its
        radius + half its core length, bones.capsules), only for Burrowers whose head is within diag_body_check_cm + its
        length; kept for diag_body_window_s."""
        O = self.O
        cap_r, _hh = self.diag_caps(ch)
        lim = float(O.get('diag_body_check_cm') or 2400.0) + 1500.0
        best = None
        for rec in self.alive_burrowers('server'):
            try:
                al = bw_vec(rec['actor'].get_actor_location())
            except Exception:
                continue
            if bw_len(bw_sub(al, loc)) > lim:
                continue
            for bone in self.B['body']:
                p = self.bone_world(rec, bone)
                if p is None:
                    continue
                cap = (self.B.get('capsules') or {}).get(bone)
                rad = (float(cap[3]) + 0.5 * float(cap[4])) if cap else 150.0
                gap = bw_len(bw_sub(p, loc)) - rad - cap_r
                if best is None or gap < best[0]:
                    best = (gap, rec['name'], bone, rec.get('target_pid'))
        if best is not None:
            P['body'].append((self.now, round(best[0], 1), best[1], best[2], best[3]))
        win = float(O.get('diag_body_window_s') or 2.0)
        while P['body'] and P['body'][0][0] < self.now - win:
            P['body'].pop(0)

    def diag_body_recent(self, P):
        """The closest a Burrower body came to him in the last diag_body_window_s: contact when the gap <= diag_body_pad_cm."""
        if not P.get('body'):
            return {'contact': False, 'gap_cm': None, 'note': 'no Burrower body within %.0f cm' % (float(self.O.get('diag_body_check_cm') or 2400.0) + 1500.0)}
        b = min(P['body'], key=lambda x: x[1])
        return {'contact': b[1] <= float(self.O.get('diag_body_pad_cm') or 100.0), 'gap_cm': b[1], 'burrower': b[2], 'bone': b[3],
                'burrower_target_pid': b[4], 'ago_s': round(self.now - b[0], 2)}

    def diag_rotor(self, loc, cap_r, cap_hh):
        """The harness's recorded server rotor boxes (rotor_hist: centre, extent, Burrower) of the last diag_rotor_window_s
        against his capsule: hit when a box centre is within its flat half diagonal + capsule radius + diag_rotor_pad_cm
        horizontally and its half height + the capsule half height + the pad vertically."""
        O = self.O
        win = float(O.get('diag_rotor_window_s') or 2.0)
        pad = float(O.get('diag_rotor_pad_cm') or 50.0)
        best = nearest = None
        for t, c, ex, bkey in self.rotor_hist['server']:
            if t < self.now - win:
                continue
            dh = bw_dist_h(c, loc)
            reach = math.hypot(ex[0], ex[1]) + cap_r + pad
            dz = abs(loc[2] - c[2])
            x = {'burrower': (self.burrowers['server'].get(bkey) or {}).get('name'), 'd_h': round(dh, 1), 'reach': round(reach, 1),
                 'dz': round(dz, 1), 'margin_cm': round(dh - reach, 1), 'ago_s': round(self.now - t, 2)}
            if nearest is None or x['margin_cm'] < nearest['margin_cm']:
                nearest = x
            if dh <= reach and dz <= ex[2] + cap_hh + pad and (best is None or x['margin_cm'] < best['margin_cm']):
                best = x
        out = dict(best or nearest or {})
        out['hit'] = best is not None
        out['window_s'] = win
        return out

    def diag_tiles_of(self, key, p):
        """(tiles, hex radius) of a server platform, cached while its ISM instance count stays."""
        ism = bw_get(p, 'hex_pillars_ism')
        n = ism.get_instance_count() if ism is not None else None
        c = self.DG['tiles'].get(key)
        if c is not None and c[0] == n:
            return c[1], c[2]
        tiles = bw_ism_tiles(ism) if ism is not None else None
        sc = bw_vec(p.get_actor_scale3d())
        hr = float(bw_get(p, 'hex_radius', default=100.0) or 100.0) * max(abs(sc[0]), abs(sc[1]))
        self.DG['tiles'][key] = (n, tiles, hr)
        return tiles, hr

    def diag_tile_under(self, loc):
        """The server tile under him: the nearest pillar top (HexPillarsISM instance) within 1.2 hex radii horizontally
        and not above his feet + 150 cm, of the platforms whose bounds hold his position."""
        best = None
        for key, p in self.platforms_in('server', self.sw).items():
            try:
                o, e = p.get_actor_bounds(False)
                o, e = bw_vec(o), bw_vec(e)
                if abs(loc[0] - o[0]) > e[0] + 300.0 or abs(loc[1] - o[1]) > e[1] + 300.0:
                    continue
                tiles, hr = self.diag_tiles_of(key, p)
                for k, pos in (tiles or {}).items():
                    d = bw_dist_h(pos, loc)
                    if d <= 1.2 * hr and pos[2] <= loc[2] + 150.0 and (best is None or d < best[0]):
                        best = (d, key, p.get_name(), k, pos, hr)
            except Exception:
                self.diag_err('tile_under')
        if best is None:
            return None
        return {'pkey': best[1], 'platform': best[2], 'key': list(best[3]), 'pos': bw_r(best[4]), 'hex_r': round(best[5], 1),
                'dist_h': round(best[0], 1), 't': round(self.now, 2)}

    def diag_tile_state(self, P, loc):
        """The tile under him (the last 0.5 s sample's, else now): does it still exist (a fresh read of that platform's
        ISM, an instance within 30 cm), and if not, did one of the recorded rotor boxes cover it in the last
        diag_rotor_window_s ('rotor', as check e classes cuts), else check e's own class of that removal, else 'other'.
        Activated / collapsing tiles are not readable from Python (AMyHexPlatform has no Blueprint access to them)."""
        t = P.get('tile') or (self.diag_tile_under(loc) if loc else None)
        if t is None:
            return {'platform': None, 'exists': None, 'note': 'no tile under him'}
        out = dict((k, v) for k, v in t.items() if k != 'pkey')
        out['activated'] = None
        p = self.platforms_in('server', self.sw).get(t['pkey'])
        if not bw_valid(p):
            out['exists'] = False
            out['cut_by'] = 'platform gone'
            return out
        try:
            tiles = bw_ism_tiles(bw_get(p, 'hex_pillars_ism')) or {}
        except Exception:
            tiles = {}
        out['exists'] = bw_near_tile(tiles, t['pos'], 30.0)
        if out['exists']:
            return out
        win = float(self.O.get('diag_rotor_window_s') or 2.0)
        for tt, c, ex, bkey in self.rotor_hist['server']:
            if tt < self.now - win:
                continue
            thr = math.hypot(ex[0], ex[1]) + 1.2 * float(t.get('hex_r') or 200.0) + float(self.TH['tile_cut_extra_cm'])
            if bw_dist_h(t['pos'], c) <= thr and c[2] - ex[2] <= t['pos'][2] + 50.0:
                out['cut_by'] = 'rotor'
                out['cut_by_burrower'] = (self.burrowers['server'].get(bkey) or {}).get('name')
                return out
        rec = self.platforms['server'].get(t['pkey'])
        x = next((x for x in reversed((rec or {}).get('removed') or []) if bw_dist_h(x['pos'], t['pos']) <= 30.0), None)
        out['cut_by'] = x['cls'] if x else 'other'
        if x:
            out['removed_t'] = x['t']
        return out

    def diag_sentinels(self, loc):
        """Sentinels within diag_sentinel_radius_cm of him (UMechSentinelCombatLibrary::FindSentinelsInCapsule, server):
        count and the nearest one's distance (its capsule axis point)."""
        lib = getattr(unreal, 'MechSentinelCombatLibrary', None)
        if lib is None or loc is None:
            return {'n': None, 'note': 'MechSentinelCombatLibrary not in this build'}
        rad = float(self.O.get('diag_sentinel_radius_cm') or 6000.0)
        try:
            r = lib.find_sentinels_in_capsule(self.sw, bw_uvec(loc), unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0), rad, rad)
        except Exception:
            self.diag_err('sentinels')
            return {'n': None, 'note': 'FindSentinelsInCapsule raised'}
        hits = []
        if isinstance(r, tuple):
            for x in r:
                if not isinstance(x, (int, float)):
                    hits = list(x or [])
        elif r is not None:
            hits = list(r)
        near = []
        for h in hits:
            try:
                near.append(bw_len(bw_sub(bw_vec(h.impact_point), loc)))
            except Exception:
                continue
        return {'n': len(hits), 'nearest_cm': bw_r(min(near)) if near else None, 'radius_cm': rad}

    def diag_effects(self, ch):
        """His ASC's active gameplay effects (duration / infinite ones only: an instant damage effect is never active):
        names, and those that started in the last 3 s (a hit react, a burn)."""
        try:
            asc = unreal.AbilitySystemLibrary.get_ability_system_component(ch)
            hs = list(asc.get_active_effects(unreal.GameplayEffectQuery()) or [])
        except Exception:
            self.diag_err('effects')
            return None
        out = []
        for h in hs[:40]:
            try:
                ge = unreal.AbilitySystemLibrary.get_gameplay_effect_from_active_effect_handle(h)
                st = unreal.AbilitySystemLibrary.get_active_gameplay_effect_start_time(h)
                out.append((ge.get_class().get_name() if ge is not None else None, round(float(st), 2)))
            except Exception:
                continue
        return {'active': len(hs), 'names': sorted(set(n for n, _t in out if n))[:20],
                'started_last_3s': [[n, t] for n, t in out if t >= self.now - 3.0][:10]}

    def diag_fall(self, P, loc):
        """Did he fall: within diag_fall_killz_margin_cm of the world's KillZ, or (falling / unknown mode) down more than
        diag_fall_drop_cm in the last 3 s. (The project's own fall death, AMyGameMode::UpdateFallDeaths, runs only in a
        team match: Aura.Match.Enable 0 for this run.)"""
        O = self.O
        kz = self.DG.get('kill_z')
        mode = None
        ch = P.get('char')
        if bw_valid(ch):
            cmc = bw_get(ch, 'character_movement')
            mode = bw_enum_name(bw_get(cmc, 'movement_mode')) if cmc is not None else None
        zs = [z for t, z, _h in P.get('hist') or [] if t >= self.now - 3.0]
        zmax = max(zs) if zs else None
        z = loc[2] if loc else None
        drop = (zmax - z) if (zmax is not None and z is not None) else None
        why = None
        if kz is not None and z is not None and z < float(kz) + float(O.get('diag_fall_killz_margin_cm') or 500.0):
            why = 'z %.0f within %.0f cm of KillZ %.0f' % (z, float(O.get('diag_fall_killz_margin_cm') or 500.0), float(kz))
        elif drop is not None and drop >= float(O.get('diag_fall_drop_cm') or 1500.0) and mode in (None, 'MOVE_FALLING'):
            why = 'down %.0f cm in 3 s (%s, z %.0f)' % (drop, mode, z)
        return {'fell': why is not None, 'why': why, 'z': bw_r(z), 'z_max_3s': bw_r(zmax), 'kill_z': kz, 'mode': mode}

    def diag_evidence(self, pid, P, ch, ship, kind):
        """Everything readable about him at a drop / death, each part on its own (a failing read leaves the others)."""
        valid = bw_valid(ch)
        loc = bw_vec(ch.get_actor_location()) if valid else P.get('last_loc')
        cap_r, cap_hh = self.diag_caps(ch) if valid else (60.0, 90.0)
        ev = {'loc': bw_r(loc), 'ship': P.get('ship'), 'kill_z': self.DG.get('kill_z')}
        parts = [('rotor', lambda: self.diag_rotor(loc, cap_r, cap_hh)), ('body', lambda: self.diag_body_recent(P)),
                 ('tile', lambda: self.diag_tile_state(P, loc)), ('sentinels', lambda: self.diag_sentinels(loc))]
        if valid:
            parts.append(('effects', lambda: self.diag_effects(ch)))
            parts.append(('last_hit_by', lambda: (lambda c: c.get_name() if c is not None else None)(bw_get(ch, 'last_hit_by'))))
        if kind == 'death':
            parts.append(('fall', lambda: self.diag_fall(P, loc)))
        for k, fn in parts:
            if loc is None and k in ('rotor', 'tile', 'sentinels'):
                continue
            try:
                ev[k] = fn()
            except Exception:
                self.diag_err('evidence_' + k)
                ev[k] = None
        bs = []
        for rec in self.alive_burrowers('server'):
            try:
                b = rec['actor']
                bs.append({'name': rec['name'], 'target_pid': self.target_pid(b), 'mode': self.oprop(b, 'mode'), 'R': bw_r(self.oprop(b, 'radius')),
                           'dist_cm': bw_r(bw_len(bw_sub(bw_vec(b.get_actor_location()), loc))) if loc else None})
            except Exception:
                continue
        ev['burrowers'] = bs
        return ev

    def diag_drop(self, pid, P, ch, ship, h0, h1, m):
        """A Health drop: on record (R['player_health_drops'], one log line) before any keep-alive refill."""
        DG = self.DG
        try:
            frame = int(unreal.SystemLibrary.get_frame_count())
        except Exception:
            frame = -1
        d = {'kind': 'drop', 't': round(self.now, 2), 'phase': self.phase, 'pid': pid, 'pawn': P['name'], 'health_before': h0,
             'health_after': h1, 'amount': round(h0 - h1, 2), 'max': m, 'frame': frame, 'wall': round(time.time(), 3), 'resolved': False}
        d['ev'] = self.diag_evidence(pid, P, ch, ship, 'drop') if DG['diag'] else {}
        d['source'], d['source_evidence'] = bw_diag_verdict(dict(d, damage_death=None))
        DG['drops_n'] += 1
        if len(self.R['player_health_drops']) < 400:
            self.R['player_health_drops'].append(d)
        DG['pending'].append(d)
        P['last_drop'] = d
        if DG['drop_lines'] < int(self.O.get('diag_drop_lines_max') or 80):
            DG['drop_lines'] += 1
            ev = d['ev']
            self.line('INFO', 'player %s %s: Health %.1f -> %.1f (-%.1f) of %s%s; source %s (log pending): %s' % (
                pid, P['name'], h0, h1, h0 - h1, m, (' [pilot of %s]' % P['ship']) if P.get('ship') else '', d['source'],
                '; '.join(d['source_evidence'][:4]) or 'rotor %s cm, body %s cm' % ((ev.get('rotor') or {}).get('margin_cm'), (ev.get('body') or {}).get('gap_cm'))))

    def diag_death(self, pid, P, ship, how):
        """A death (IsDead turned true), or the character gone / replaced without being seen dead: on record with the
        evidence of this frame and a verdict, one log line (FAIL level when a Burrower did it)."""
        DG = self.DG
        try:
            frame = int(unreal.SystemLibrary.get_frame_count())
        except Exception:
            frame = -1
        ch = P['char'] if bw_valid(P.get('char')) else None
        ld = P.get('last_drop')
        ld = ld if (ld is not None and self.now - ld['t'] <= 1.5) else None
        dmg = (P.get('h') is not None and P['h'] <= 0.01) or (ld is not None and ld['health_after'] <= 0.01)
        d = {'kind': 'death', 't': round(self.now, 2), 'phase': self.phase, 'pid': pid, 'pawn': P['name'], 'how': how,
             'health_last': P.get('h'), 'max': P.get('m'), 'damage_death': bool(dmg), 'keep_alive': DG['ka'],
             'non_damage_death': bool(DG['ka'] and not dmg), 'frame': frame, 'wall': round(time.time(), 3), 'resolved': False,
             'drop': ({'t': ld['t'], 'amount': ld['amount'], 'health_before': ld['health_before'], 'health_after': ld['health_after'],
                       'frame': ld['frame']} if ld else None),
             'drops_last_3s': [[x['t'], x['amount'], x.get('source')] for x in self.R['player_health_drops'][-60:]
                               if x['pid'] == pid and x['t'] >= self.now - 3.0][-10:]}
        d['ev'] = self.diag_evidence(pid, P, ch, ship, 'death')
        d['cause'], d['cause_evidence'] = bw_diag_verdict(d)
        d['cause_initial'] = d['cause']
        self.R['player_deaths'].append(d)
        DG['pending'].append(d)
        P['dead'] = True
        P['deaths'] += 1
        self.event('player_death', pid=pid, pawn=P['name'], how=how, cause=d['cause'])
        self.line('FAIL' if d['cause'] in BW_BURROWER_CAUSES else 'WARN', 'player %s (%s) died (%s) at g=%.1f in %s: cause %s%s; %s' % (
            pid, P['name'], how, self.now, self.phase, d['cause'],
            (' (non-damage death: keep-alive held Health at %s of %s)' % (P.get('h'), P.get('m'))) if d['non_damage_death'] else '',
            '; '.join(d['cause_evidence']) or 'no evidence'))

    def diag_sample(self, pid, P, ch, ship, h, m, dead, loc):
        DG = self.DG
        tile = self.diag_tile_under(loc)
        if tile is not None:
            P['tile'] = tile
        sen = self.diag_sentinels(loc)
        cap_r, cap_hh = self.diag_caps(ch)
        rot = self.diag_rotor(loc, cap_r, cap_hh)
        cmc = bw_get(ch, 'character_movement')
        mode = bw_enum_name(bw_get(cmc, 'movement_mode')) if cmc is not None else None
        body = P['body'][-1][1] if P.get('body') else None
        rows = DG['series']['rows']
        if len(rows) < int(self.O.get('player_diag_series_max') or 1500):
            rows.append([round(self.now, 1), self.phase, pid, P['name'], 0 if dead else 1, h, m, round(loc[2]), mode,
                         tile['platform'] if tile else None, tile['key'] if tile else None, (sen or {}).get('n'),
                         (sen or {}).get('nearest_cm'), rot.get('margin_cm'), body, P.get('ship')])

    def keep_alive_refill(self, pid, P, ch, h, m):
        """Health back to MaxHealth on the server: the pawn's VitalAttributesEffect (AMyCharPlayer: the effect a respawn
        applies to refill health and mana; orbit.keep_alive_ge if unreadable) applied to his own ASC at his level. A
        refill that leaves Health under MaxHealth is a WARN (once)."""
        DG = self.DG
        O = self.O
        ge = P.get('ka_ge')
        if ge is None:
            ge = bw_get(ch, 'vital_attributes_effect', 'VitalAttributesEffect')
            P['ka_how'] = 'the pawn\'s VitalAttributesEffect'
            if ge is None:
                try:
                    ge = unreal.load_class(None, O.get('keep_alive_ge'))
                except Exception:
                    ge = None
                P['ka_how'] = 'orbit.keep_alive_ge'
            P['ka_ge'] = ge
        if ge is None:
            if not DG['ka_warned']:
                DG['ka_warned'] = True
                self.line('WARN', 'keep-alive: no vital attributes effect for player %s (%s; %s does not load): Health not refilled' % (
                    pid, P['name'], O.get('keep_alive_ge')))
            return
        try:
            asc = unreal.AbilitySystemLibrary.get_ability_system_component(ch)
            # a pilot's character has no PlayerState (his controller possesses the ship): GetLevel would crash the editor
            # (2026-11-29 match session), so level 1 then (the vital effect sets Health = MaxHealth whatever the level)
            has_ps = bw_has_my_player_state(ch)
            lvl = bw_call(ch, 'get_level', default=1) if has_ps else 1
            try:
                lvl = float(lvl or 1)
            except Exception:
                lvl = 1.0
            if not has_ps:
                DG['refills_no_player_state'] = DG.get('refills_no_player_state', 0) + 1
            asc.apply_gameplay_effect_to_self(ge, lvl, asc.make_effect_context())
        except Exception:
            self.diag_err('keep_alive')
            return
        h2, m2 = self.health(ch)
        DG['refills_n'] += 1
        self.R['keep_alive']['refills'] = DG['refills_n']
        rec = {'t': round(self.now, 2), 'pid': pid, 'pawn': P['name'], 'before': h, 'after': h2, 'max': m2, 'how': P.get('ka_how'),
               'ge': bw_class_path(ge), 'level': lvl, 'player_state': has_ps}
        if len(DG['refills']) < 200:
            DG['refills'].append(rec)
        if h2 is not None:
            P['h'] = h2
        if h2 is None or (m2 and h2 < m2 - 0.5):
            self.R['keep_alive']['not_effective'] = rec
            if not DG['ka_warned']:
                DG['ka_warned'] = True
                self.line('WARN', 'keep-alive: %s did not refill player %s (%s): Health %s -> %s of %s' % (
                    bw_class_path(ge), pid, P['name'], h, h2, m2))

    def diag_log_read(self):
        """New editor log lines since the last read: the ones diag needs (LogGameplayEffects 'Executed:' and Health
        updates, crew damage, fall deaths), stamped (bw_log_stamp), the last 8000 kept."""
        DG = self.DG
        if not self.log_file:
            return
        try:
            size = os.path.getsize(self.log_file)
            if DG['log_off'] is None:
                DG['log_off'] = size
                return
            if size < DG['log_off']:
                DG['log_off'] = 0
            n = size - DG['log_off']
            if n <= 0:
                return
            with open(self.log_file, 'rb') as f:
                f.seek(DG['log_off'])
                data = f.read(min(n, 32 * 1024 * 1024))
            cut = data.rfind(b'\n')
            if cut < 0:
                return
            DG['log_off'] += cut + 1
            text = data[:cut].decode('utf-8', 'replace')
        except Exception:
            self.diag_err('log_read')
            return
        keep = DG['log']
        for ln in text.splitlines():
            if 'Executed: ' in ln or 'InternalUpdateNumericalAttribute Health' in ln or 'crew damage' in ln or 'fall death of' in ln:
                x = bw_log_stamp(ln)
                if x is not None:
                    keep.append(x)
        if len(keep) > 8000:
            del keep[:len(keep) - 8000]

    def diag_resolve(self, final):
        """Pending drops / deaths >= 1.5 s old (the log is written behind the game; all of them at the end): their log
        evidence (bw_log_damage_match) and the verdict again; a death whose cause changed gets one more log line."""
        DG = self.DG
        if not DG or DG.get('off') or not DG['pending']:
            return
        now_w = time.time()
        ready = [d for d in DG['pending'] if final or now_w - d['wall'] >= 1.5]
        if not ready:
            return
        if final or now_w - DG.get('resolve_read_wall', 0.0) >= 0.5:
            DG['resolve_read_wall'] = now_w
            self.diag_log_read()
        win = float(self.O.get('diag_log_window_s') or 3.0)
        for d in ready:
            DG['pending'].remove(d)
            d['resolved'] = True
            if d['kind'] == 'drop':
                d['log'] = bw_log_damage_match(DG['log'], d['frame'], d['wall'], d['health_before'], d['health_after'], d['pawn'], win)
                old = d.get('source')
                d['source'], d['source_evidence'] = bw_diag_verdict(dict(d, damage_death=None))
                if d['source'] != old and DG['drop_lines'] < int(self.O.get('diag_drop_lines_max') or 80):
                    DG['drop_lines'] += 1
                    self.line('INFO', 'player %s Health drop at g=%.1f (-%.1f): source %s (log: %s)' % (
                        d['pid'], d['t'], d['amount'], d['source'], d['log'].get('ge') or d['log'].get('ge_candidates') or d['log'].get('crew')))
                continue
            dr = d.get('drop') or {}
            d['log'] = bw_log_damage_match(DG['log'], dr.get('frame', d['frame']), d['wall'], dr.get('health_before'), dr.get('health_after'), d['pawn'], win)
            old = d['cause']
            d['cause'], d['cause_evidence'] = bw_diag_verdict(d)
            if d['cause'] != old:
                self.line('FAIL' if d['cause'] in BW_BURROWER_CAUSES else 'WARN', 'player %s (%s) death at g=%.1f: cause now %s (log evidence): %s' % (
                    d['pid'], d['pawn'], d['t'], d['cause'], '; '.join(d['cause_evidence'])))

    def diag_finish(self):
        """At the end: every pending record resolved, the summary line, and a Burrower kill makes p FAIL (also when p was
        evaluated before the verdict came, or not reached)."""
        DG = self.DG
        if not DG or DG.get('off'):
            return
        self.diag_resolve(True)
        deaths = self.R.get('player_deaths') or []
        drops = self.R.get('player_health_drops') or []
        by_cause, by_src = {}, {}
        for d in deaths:
            by_cause[d.get('cause')] = by_cause.get(d.get('cause'), 0) + 1
        for d in drops:
            by_src[d.get('source')] = by_src.get(d.get('source'), 0) + 1
        self.R['keep_alive'].update({'refills': DG['refills_n'], 'refills_first': DG['refills'][:20], 'drops': DG['drops_n'],
                                     'non_damage_deaths': sum(1 for d in deaths if d.get('non_damage_death')),
                                     'refills_without_player_state': DG.get('refills_no_player_state', 0)})
        self.R['player_diag_summary'] = {'deaths': len(deaths), 'deaths_by_cause': by_cause, 'drops': DG['drops_n'],
                                         'drops_by_source': by_src, 'refills': DG['refills_n'], 'errors': self.R.get('diag_errors')}
        self.line('INFO' if not deaths else 'WARN', 'player diagnostics: %d deaths %s, %d Health drops (sources %s), keep-alive %s: %d refills' % (
            len(deaths), by_cause, DG['drops_n'], by_src, 'on' if DG['ka'] else 'off', DG['refills_n']))
        kills = self.burrower_kills()
        # p carries a Burrower kill; a run without the player part puts it on q (the ship part's check)
        key = next((k for k in ('p_orbit_player', 'q_orbit_ship') if k in self.check_order), None)
        if kills and key:
            msg = self.burrower_kill_msg(kills)
            c = self.R['checks'].get(key)
            if c is None or not str(c.get('summary', '')).startswith(msg):
                self.check(key, 'FAIL', msg + ' | ' + (c['summary'] if c else '%s not evaluated before the end' % key[0]), (c or {}).get('data'))

    def deaths_in(self, pid, t0, t1):
        """Compact copies of R['player_deaths'] of player pid (None: all) between game times t0 and t1 (+- 0.5 s)."""
        out = []
        for d in self.R.get('player_deaths') or []:
            if pid is not None and d.get('pid') != pid:
                continue
            if (t0 is not None and d['t'] < t0 - 0.5) or (t1 is not None and d['t'] > t1 + 0.5):
                continue
            out.append({'t': d['t'], 'pid': d['pid'], 'pawn': d.get('pawn'), 'phase': d.get('phase'), 'how': d.get('how'),
                        'cause': d.get('cause'), 'non_damage_death': d.get('non_damage_death'), 'evidence': (d.get('cause_evidence') or [])[:5]})
        return out

    def burrower_kills(self):
        return [d for d in (self.R.get('player_deaths') or []) if d.get('cause') in BW_BURROWER_CAUSES]

    def burrower_kill_msg(self, kills):
        parts = []
        for d in kills[:3]:
            ev = d.get('ev') or {}
            who = (ev.get('rotor') or {}).get('burrower') if d['cause'] == 'burrower_rotor' else (ev.get('body') or {}).get('burrower')
            if not who:
                who = (ev.get('tile') or {}).get('cut_by_burrower')
            own = ''
            for b in ev.get('burrowers') or []:
                if b.get('name') == who:
                    own = ' (its own Burrower)' if b.get('target_pid') == d['pid'] else ' (that Burrower targets player %s)' % b.get('target_pid')
            parts.append('player %s (%s) at g=%.1f in %s, %s by %s%s: %s' % (d['pid'], d.get('pawn'), d['t'], d.get('phase'), d['cause'], who, own,
                                                                           '; '.join(d.get('cause_evidence') or [])[:400]))
        return 'BURROWER KILLED ITS PLAYER: ' + ' | '.join(parts)

    def death_demote(self, pid, t0, t1, tag, f, w, r):
        """A check's failures for one Burrower become a WARN carrying them when its player died between t0 and t1 of
        something else than a Burrower (the circle could not be measured as asked); a Burrower kill is p's FAIL."""
        ds = self.deaths_in(pid, t0, t1) if pid is not None else []
        if not ds:
            return f, w
        r['player_deaths'] = ds
        causes = ', '.join('g=%.1f %s%s' % (x['t'], x['cause'], ' (non-damage)' if x.get('non_damage_death') else '') for x in ds[:3])
        if any(x.get('cause') in BW_BURROWER_CAUSES for x in ds):
            return f, w
        note = '%s: its player died (%s): not judged as asked%s' % (tag, causes, ('; would have failed: ' + '; '.join(f)) if f else '')
        return [], [note] + w

    # ---- orbit state and sampling

    def oprop(self, b, key):
        """One orbit state value of a server Burrower (mode int, centre tuple, radius float, dir int), None when the
        build does not have it. Names resolved once per run (BW_ORBIT_STATE)."""
        N = self.orbit_names
        if N is None:
            if not bw_valid(b):
                return None
            N = self.orbit_names = {}
            for k, cands in BW_ORBIT_STATE.items():
                N[k] = False
                for n in cands:
                    try:
                        b.get_editor_property(n)
                        N[k] = n
                        break
                    except Exception:
                        continue
            missing = sorted(k for k, v in N.items() if not v)
            self.R['orbit_state_props'] = dict(N)
            self.line('INFO' if not missing else 'WARN', 'Burrower orbit state properties: %s%s' % (
                dict((k, v) for k, v in N.items() if v), (' MISSING %s (old build?): judged from the geometry only, WARN' % missing) if missing else ''))
        n = N.get(key)
        if not n:
            return None
        try:
            v = b.get_editor_property(n)
        except Exception:
            return None
        try:
            if key == 'centre':
                return bw_vec(v)
            if key == 'radius':
                return float(v)
            return int(v)
        except Exception:
            return None

    def orbit_old(self):
        """True when the Burrower has no OrbitMode (resolved on the first sample)."""
        return self.orbit_names is not None and not self.orbit_names.get('mode')

    def ocfg(self, rec):
        """BW_ORBIT_CFG values of one Burrower (once); a missing new setting takes the fixed-interface default."""
        c = rec.get('orbit_cfg')
        if c is not None:
            return c
        c, miss = {}, []
        b = rec.get('actor')
        for k, (names, dflt) in BW_ORBIT_CFG.items():
            v = bw_get(b, *names) if bw_valid(b) else None
            if v is None:
                v = dflt
                if k in BW_ORBIT_NEW_CFG:
                    miss.append(names[0])
            c[k] = v
        rec['orbit_cfg'] = c
        rec['orbit_cfg_missing'] = miss
        if miss:
            self.line('WARN', '%s %s: ABurrowerCharacter has no %s (old build?): the fixed-interface defaults are used' % (rec['role'], rec['name'], miss))
        return c

    def ow_start(self, label, kind, expect, pids, par):
        """A sampling window: kind 'orbit' (capture -> settle -> measure, for p and q) or 'track' (every sample, r).
        pids: only the Burrowers whose TargetPlayer belongs to these players (None = all). par: settle_s (minimum after
        the capture), min_s / max_s (measure), full_deg, capture_timeout_s, and settle_band_frac / settle_hold_s /
        settle_max_s (the measure starts once the distance stayed inside R x (1 -+ settle_band_frac) for settle_hold_s,
        at the latest settle_max_s after the capture). W['centre'] 'hull': distances and angles round the hull's bounds
        centre at that sample (the moving ship) instead of OrbitCentre. par['steady'] (q's windows, ship_window_par):
        the measure starts at the steady state instead (bw_steady_gate)."""
        self.ow = {'label': label, 'kind': kind, 'expect': expect, 'pids': set(pids) if pids is not None else None,
                   't0': self.now, 'recs': {}, 'par': par, 'closed': False, 'ship': None, 'rider': None, 'ring': False,
                   'centre': None}
        self.next['orbit'] = -1e9
        self.event('orbit_window', label=label, window_kind=kind, expect=expect, pids=sorted(pids) if pids is not None else None)
        return self.ow

    def settle_pars(self, settle_s, settle_max_s=None):
        """The adaptive settle of a circle window (orbit.settle_band_frac / settle_hold_s / settle_max_s)."""
        O = self.O
        return {'settle_s': float(settle_s), 'settle_band_frac': O.get('settle_band_frac'),
                'settle_hold_s': float(O.get('settle_hold_s') or 0.0),
                'settle_max_s': max(float(settle_s), float(settle_max_s if settle_max_s is not None else (O.get('settle_max_s') or settle_s)))}

    def tick_state(self, rec):
        """(VisibilityBasedAnimTickOption short name, WasRecentlyRendered) of a Burrower's mesh."""
        m = rec.get('mesh')
        if m is None:
            return None, None
        return bw_enum_name(bw_get(m, 'visibility_based_anim_tick_option')), bw_call(m, 'was_recently_rendered', 0.2)

    def tick_live_bridges(self):
        """[(box min, box max, name)] of the server world's live bridges (AMyHexBridge::IsCollapsingOrCollapsed false;
        a build without it: every bridge), each box its actor bounds over all components (the ISMs' instance boxes and
        the NoCollision rock layers too, so it holds AMyHexBridge::GetPiecesBounds), re-listed every
        orbit.tick_bridge_list_dt. A bridge without extent (graph not generated: GetLiveBridges skips it) is left out."""
        TB = self.TB
        if self.now - TB['t'] < float(self.O.get('tick_bridge_list_dt') or 1.0):
            return TB['list']
        TB['t'] = self.now
        if TB['cls'] is None:
            TB['cls'] = bw_load_cls('MyHexBridge', BW_BRIDGE_CLASS) or False
        out = []
        if TB['cls'] and self.sw is not None:
            try:
                brs = list(unreal.GameplayStatics.get_all_actors_of_class(self.sw, TB['cls']))
            except Exception:
                brs = []
            for br in brs:
                try:
                    if br is None or self.bridge_collapsing(br):
                        continue
                    o, e = br.get_actor_bounds(False)
                    o, e = bw_vec(o), bw_vec(e)
                    if max(e) <= 1.0:
                        continue
                    out.append((bw_sub(o, e), bw_add(o, e), br.get_name()))
                except Exception:
                    continue
        TB['list'] = out
        return out

    def tick_near_class(self, rec, cfgv, s):
        """The C++'s IsLiveBridgeNear as the harness can see it, for one server sample s of rec: the head's distance to
        the nearest live bridge box (tick_live_bridges), the reach (tick_body_length_cm x mesh scale + BridgeTouchPadding
        + speed x (max(BridgeCheckInterval, one frame) + 0.1 s)), and the class: 'near' (within reach - tick_near_margin_cm,
        bCollapseBridgesOnTouch on; s['near_for'] = how long), 'far' (beyond reach + tick_far_margin_cm and nothing that
        close for tick_hold_s + 0.5 s of tracked samples, or bCollapseBridgesOnTouch off), else 'edge' (not judged)."""
        O = self.O
        now = self.now
        p = s['loc']
        best, name = None, None
        for mn, mx, nm in self.tick_live_bridges():
            dx = max(mn[0] - p[0], 0.0, p[0] - mx[0])
            dy = max(mn[1] - p[1], 0.0, p[1] - mx[1])
            dz = max(mn[2] - p[2], 0.0, p[2] - mx[2])
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            if best is None or d < best:
                best, name = d, nm
        sc = rec.get('mesh_scale')
        if sc is None:
            try:
                v = bw_vec(rec['mesh'].get_world_transform().scale3d)
                sc = max(abs(v[0]), abs(v[1]), abs(v[2]))
            except Exception:
                sc = 1.0
            rec['mesh_scale'] = sc
        frame = 1.0 / float(self.cfg.get('fixed_frame_rate') or 30.0)
        reach = (float(O.get('tick_body_length_cm') or 2140.0) * sc + max(float(cfgv.get('bridge_pad') or 0.0), 0.0)
                 + bw_len(s['vel']) * (max(float(cfgv.get('bridge_dt') or 0.0), frame) + 0.1))
        # the samples come every orbit.dt while a window is open: a gap restarts the tracking (no 'far' before the hold)
        if now - rec.get('tick_seen_t', -1e9) > 0.35:
            rec['tick_track_since'] = now
            rec['tick_near_since'] = None
        rec['tick_seen_t'] = now
        on = bool(cfgv.get('bridges_on', True))
        far_m = float(O.get('tick_far_margin_cm') or 0.0)
        hold = float(O.get('tick_hold_s') or 1.0) + 0.5
        if best is not None and best <= reach + far_m:
            rec['tick_maybe_near_t'] = now
        if on and best is not None and best <= reach - float(O.get('tick_near_margin_cm') or 0.0):
            if rec.get('tick_near_since') is None:
                rec['tick_near_since'] = now
            cls = 'near'
        else:
            rec['tick_near_since'] = None
            quiet = now - rec.get('tick_maybe_near_t', -1e9) > hold and now - rec.get('tick_track_since', now) > hold
            cls = 'far' if (not on or quiet) else 'edge'
        s['bridge_d'] = bw_r(best) if best is not None else None
        s['bridge_reach'] = round(reach)
        s['bridge_name'] = name
        s['bridge_cls'] = cls
        s['near_for'] = round(now - rec['tick_near_since'], 2) if cls == 'near' else None

    def tick_judge(self, st, S, tag):
        """The server mesh's tick option against the C++ of 2026-11-29 over one circle window's samples S (with a
        target): 'far' samples must read the class default (else FAIL above tick_far_mismatch_max_frac), 'near' ones
        (after tick_near_min_s) AlwaysTickPoseAndRefreshBones (else WARN above tick_near_mismatch_max_frac). Not judged
        when the harness forced the option, the class default refreshes anyway or bRefreshBonesOnServer is on.
        Returns (data, fails, warns)."""
        O = self.O
        d, f, w = {}, [], []
        if not O.get('tick_expect', True):
            d['expectation'] = 'not judged (orbit.tick_expect off)'
            return d, f, w
        dflt = st.get('tick_default')
        rbs = (self.R.get('orbit_bp') or {}).get('refresh_bones_on_server')
        why = ('the harness forced it (orbit.server_default_tick off)' if st.get('tick_forced') else
               'class default unknown' if not dflt else
               'the class default %s refreshes anyway' % dflt if dflt == BW_REFRESH_BONES else
               'bRefreshBonesOnServer on' if rbs else None)
        if why:
            d['expectation'] = 'not judged (%s)' % why
            return d, f, w
        far = [s for s in S if s.get('bridge_cls') == 'far' and s.get('tick')]
        near = [s for s in S if s.get('bridge_cls') == 'near' and s.get('tick') and (s.get('near_for') or 0.0) >= float(O.get('tick_near_min_s') or 0.0)]
        far_bad = [s for s in far if s['tick'] != dflt]
        near_bad = [s for s in near if s['tick'] != BW_REFRESH_BONES]
        ds = [s['bridge_d'] for s in S if s.get('bridge_d') is not None]
        d.update({'expectation': 'the class default %s with no live bridge within reach, %s near one (and 1 s after)' % (dflt, BW_REFRESH_BONES),
                  'far_samples': len(far), 'far_default_frac': round(1.0 - len(far_bad) / float(len(far)), 3) if far else None,
                  'far_seen': sorted(set(s['tick'] for s in far)), 'far_mismatch_at_s': [round(s['rel'], 1) for s in far_bad[:8]],
                  'near_samples': len(near), 'near_refresh_frac': round(1.0 - len(near_bad) / float(len(near)), 3) if near else None,
                  'near_seen': sorted(set(s['tick'] for s in near)), 'near_mismatch_at_s': [round(s['rel'], 1) for s in near_bad[:8]],
                  'near_bridges': sorted(set(s.get('bridge_name') for s in near if s.get('bridge_name')))[:6],
                  'edge_samples': sum(1 for s in S if s.get('bridge_cls') == 'edge'),
                  'unclassified_samples': sum(1 for s in S if not s.get('bridge_cls')),
                  'nearest_live_bridge_cm_min': bw_r(min(ds)) if ds else None,
                  'reach_cm_median': bw_r(bw_median([s['bridge_reach'] for s in S if s.get('bridge_reach')]))})
        fm = float(O.get('tick_far_mismatch_max_frac') or 0.0)
        if far and len(far_bad) / float(len(far)) > fm:
            f.append('%s: the server mesh read %s in %.0f %% of its %d circle samples with no live bridge within reach (expected its class '
                     'default %s: the C++ refreshes the bones only near a live bridge; first at %s s)' % (
                         tag, sorted(set(s['tick'] for s in far_bad)), 100.0 * len(far_bad) / len(far), len(far), dflt, d['far_mismatch_at_s'][:3]))
        nm = float(O.get('tick_near_mismatch_max_frac') or 0.0)
        if near and len(near_bad) / float(len(near)) > nm:
            w.append('%s: within reach of a live bridge (%s) the server mesh read %s in %.0f %% of %d samples (expected %s)' % (
                tag, d['near_bridges'][:2], sorted(set(s['tick'] for s in near_bad)), 100.0 * len(near_bad) / len(near), len(near), BW_REFRESH_BONES))
        return d, f, w

    def orbit_sample(self):
        W = self.ow
        if W is None or W.get('closed') or not self.due('orbit', float(self.O.get('dt') or 0.1)):
            return
        par = W['par']
        rel = self.now - W['t0']
        cl = self.alive_burrowers('client') if self.cw is not None else []
        ship = W.get('ship')
        geom = self.ship_geom(ship) if ship is not None and bw_valid(ship) else None
        rider = W.get('rider')
        tele = self.ship_tele(ship) if geom is not None else None
        SP = par.get('steady')
        if SP is not None:
            # q's steady rule: the ship's horizontal speed and whether it is steady, once per sample for the window
            self.ship_steady_step(W, SP, geom, rel)
        for rec in self.alive_burrowers('server'):
            b = rec['actor']
            tp = bw_call(b, 'get_target_player')
            if tp is None:
                tp = bw_get(b, 'target_player')
            pid = bw_pid_of_pawn(tp) if tp is not None else None
            key = rec['key']
            st = W['recs'].get(key)
            # a Burrower of this window that lost its target (no pid) keeps being sampled: its target-lost span
            if W['pids'] is not None and pid not in W['pids'] and not (pid is None and st is not None):
                continue
            if st is None:
                cfgv = self.ocfg(rec)
                st = W['recs'][key] = {'name': rec['name'], 'key': key, 'pid': pid, 'cap_t': None, 'ws': None, 'we': None,
                                       'done': False, 'no_capture': False, 'win': [], 'client': [], 'series': [], 'prog': 0.0,
                                       'prev_a': None, 'cfg': cfgv, 'cfg_missing': rec.get('orbit_cfg_missing'), 'ring0': None,
                                       'capture_timeout_s': par.get('capture_timeout_s'), 'in_since': None, 'settled': None,
                                       'settle_used_s': None, 'settle_dr': None, 'rotor_extent': rec.get('rotor_extent'),
                                       'tick_default': rec.get('tick_option_before'), 'tick_forced': rec.get('tick_forced'),
                                       'lost_spans': [], 'lost_open': None, 'resettle_since': None,
                                       'steady': SP is not None, 'gate': {}, 'pre': [], 'never_steady': None}
            if pid is not None:
                st['pid'] = pid     # the last target it had (a lost target has no pid)
            s = {'t': self.now, 'rel': rel, 'mode': self.oprop(b, 'mode'), 'c': self.oprop(b, 'centre'), 'R': self.oprop(b, 'radius'),
                 'dir': self.oprop(b, 'dir'), 'loc': bw_vec(b.get_actor_location()), 'vel': bw_vec(b.get_velocity()),
                 'tgt': None, 'tgt_vel': None, 'tgt_kind': None}
            s['tick'], s['rendered'] = self.tick_state(rec)
            if self.O.get('tick_expect', True) and not rec.get('tick_forced'):
                # how near a live bridge the head is (the C++ switches the server bone refresh only there)
                try:
                    self.tick_near_class(rec, st['cfg'], s)
                except Exception:
                    self.diag_err('tick_near')
            if bw_valid(tp):
                try:
                    s['tgt'] = bw_vec(tp.get_actor_location())
                    s['tgt_vel'] = bw_vec(tp.get_velocity())
                    s['tgt_kind'] = tp.get_class().get_name()
                    s['tgt_name'] = tp.get_name()
                except Exception:
                    pass
            if geom is not None:
                s['hull'] = geom
                if tele is not None:
                    s['tele'] = tele
            if rider is not None:
                s['rider'] = self.rider_state(rider, ship)
            # OrbitRadius 0 = no target (the C++ clears the circle): OrbitCentre is then (0, 0, 0), never a centre. The
            # sample, and every sample until it circles again (and its distance re-settled), is 'lost': in no metric.
            lost = self.lost_step(W, st, s, rel)
            s['lost'] = lost
            if lost:
                s['c'] = None
            # the judging centre: OrbitCentre (else the target), or the moving hull's centre in a 'hull' window
            c = None if lost else (s['c'] or s['tgt'])
            if not lost and W.get('centre') == 'hull' and geom is not None:
                c = geom['c']
            s['cj'] = c
            Rn = s['R']
            if not Rn:
                Rn = (geom['half'] + float(st['cfg'].get('ship_margin') or 1500.0)) if (W['expect'] == 2 and geom) else float(st['cfg'].get('radius_player') or 2500.0)
            if pid is not None and c is not None:
                self.orbit_last[pid] = (c, Rn)
            if SP is not None:
                # q's steady rule: the ship's speed at this sample and the height off the circle's goal (as ow_judge's z_ref)
                s['ship_v'] = W.get('ship_v')
                s['dz_goal'] = (s['loc'][2] - (geom['c'][2] + float(st['cfg'].get('ship_dz') or 0.0))) if (geom is not None and not lost) else None
            if len(st['series']) < 600 and (not st['series'] or rel - st['series'][-1][0] >= 0.5):
                # [s in window, mode, horizontal distance to the centre, z - target z, OrbitRadius, tick option, target lost]
                # (+ q's steady rule: ship speed m/s, z - circle goal)
                row = [round(rel, 1), s['mode'], round(bw_dist_h(s['loc'], c), 0) if c else None,
                       round(s['loc'][2] - s['tgt'][2], 0) if (s['tgt'] and not lost) else None, bw_r(s['R'], 0), s['tick'],
                       1 if lost else 0]
                if SP is not None:
                    row += [bw_r(s['ship_v'], 2), bw_r(s['dz_goal'], 0)]
                st['series'].append(row)
            if W['kind'] == 'track':
                st['win'].append(s)
                self.orbit_client_sample(st, s, pid, cl, c)
                continue
            if st['done']:
                continue
            if st['cap_t'] is None and s['mode'] is not None and s['mode'] == W['expect']:
                st['cap_t'] = rel
                st['cap_tgt'] = s.get('tgt_name')
                st['cap_tgt_kind'] = s.get('tgt_kind')
                if W.get('match'):
                    st['cap_match'] = self.match_state()
                self.event('orbit_capture', label=W['label'], burrower=rec['name'], pid=pid, after_s=round(rel, 2),
                           radius=bw_r(s['R']), dist_h=bw_r(bw_dist_h(s['loc'], c)) if c else None)
            if st['ws'] is None:
                dn = (bw_dist_h(s['loc'], c) / Rn) if (c is not None and Rn) else None
                if SP is not None and len(st['pre']) < 600:
                    # the samples before a q window (its transient, reported by eval_orbit_ship: bw_q_transient)
                    st['pre'].append((round(rel, 2), bw_r(dn, 4), bw_r(s.get('dz_goal'), 1), bw_r(s.get('ship_v'), 3),
                                      bool(W.get('ship_ok')), s['mode']))
                if st['cap_t'] is not None and SP is not None:
                    # q (orbit.ship_steady): ship speed steady, at circle height, d / R settled since the ship is steady
                    if dn is not None:
                        lo_hi = st['settle_dr'] or [dn, dn]
                        st['settle_dr'] = [min(lo_hi[0], dn), max(lo_hi[1], dn)]
                    g = bw_steady_gate(st['gate'], rel, st['cap_t'], dn, s.get('dz_goal'), bool(W.get('ship_ok')), W.get('steady_since'), SP)
                    if g:
                        st['ws'] = rel
                        st['settled'] = g == 'steady'
                        st['settle_used_s'] = round(rel - st['cap_t'], 2)
                        if g == 'cap':
                            G = st['gate']
                            st['never_steady'] = {
                                'after_capture_s': st['settle_used_s'], 'max_s': SP['max_s'],
                                'ship_steady': bool(W.get('ship_ok')), 'ship_why': W.get('ship_why'), 'ship_speed_ms': bw_r(W.get('ship_v'), 2),
                                'ship_wanted_ms': SP['speed_ms'], 'ship_tol_ms': round(SP['speed_tol_ms'], 2),
                                'ship_steady_for_s': bw_r(rel - W['steady_since'], 2) if W.get('steady_since') is not None else None,
                                'dz_goal_cm': bw_r(s.get('dz_goal')), 'z_tol_cm': SP['z_tol_cm'],
                                'at_height_for_s': bw_r(rel - G['z_since'], 2) if G.get('z_since') is not None else None,
                                'd_over_R': bw_r(dn, 3), 'band_frac': SP['band_frac'],
                                'in_band_for_s': bw_r(rel - G['h_since'], 2) if G.get('h_since') is not None else None}
                            self.line('WARN', 'q %s %s: never steady within %.0f s after the capture: %s' % (
                                W['label'], rec['name'], SP['max_s'], st['never_steady']))
                        self.event('orbit_settled', label=W['label'], burrower=rec['name'], after_capture_s=st['settle_used_s'],
                                   settled=st['settled'], d_over_R_during_settle=[bw_r(x, 3) for x in (st['settle_dr'] or [])],
                                   rule='steady', ship_speed_ms=bw_r(W.get('ship_v'), 2), dz_goal_cm=bw_r(s.get('dz_goal')))
                elif st['cap_t'] is not None:
                    sb = par.get('settle_band_frac')
                    if dn is not None:
                        lo_hi = st['settle_dr'] or [dn, dn]
                        st['settle_dr'] = [min(lo_hi[0], dn), max(lo_hi[1], dn)]
                    if sb is None:
                        held = True     # fixed settle
                    else:
                        if dn is not None and abs(dn - 1.0) <= float(sb):
                            if st['in_since'] is None:
                                st['in_since'] = rel
                        else:
                            st['in_since'] = None
                        held = st['in_since'] is not None and rel - st['in_since'] >= float(par.get('settle_hold_s') or 0.0)
                    smax = float(par.get('settle_max_s') or par['settle_s'])
                    if rel >= st['cap_t'] + float(par['settle_s']) and (held or rel >= st['cap_t'] + smax):
                        st['ws'] = rel
                        st['settled'] = bool(held)
                        st['settle_used_s'] = round(rel - st['cap_t'], 2)
                        self.event('orbit_settled', label=W['label'], burrower=rec['name'], after_capture_s=st['settle_used_s'],
                                   settled=st['settled'], d_over_R_during_settle=[bw_r(x, 3) for x in (st['settle_dr'] or [])])
                elif rel >= float(par['capture_timeout_s']):
                    st['ws'] = rel
                    st['no_capture'] = True
                if st['ws'] is not None and W.get('ring') and c is not None:
                    fdz = float(st['cfg'].get('follow_dz') or -150.0)
                    st['ring0'] = self.ring_tiles(c, Rn, (s['tgt'][2] + fdz) if s['tgt'] else c[2])
            if st['ws'] is None:
                continue
            st['win'].append(s)
            self.orbit_client_sample(st, s, pid, cl, c)
            if c is not None:
                a = math.degrees(math.atan2(s['loc'][1] - c[1], s['loc'][0] - c[0]))
                if st['prev_a'] is not None:
                    st['prog'] += bw_wrap180(a - st['prev_a'])
                st['prev_a'] = a
            else:
                st['prev_a'] = None     # no step across a target-lost span (another circle after it)
            el = rel - st['ws']
            if (abs(st['prog']) >= float(par['full_deg']) and el >= float(par['min_s'])) or el >= float(par['max_s']):
                st['done'] = True
                st['we'] = rel
                self.event('orbit_window_done', label=W['label'], burrower=rec['name'], swept_deg=round(st['prog'], 1), window_s=round(el, 2))

    def lost_step(self, W, st, s, rel):
        """Target-lost bookkeeping of one window sample. OrbitRadius 0 = no target (the C++ clears the circle; OrbitCentre
        is then (0, 0, 0)). A span opens at the first such sample and lasts until the radius is back and, in an 'orbit'
        window, OrbitMode is the window's again and the distance to the centre stayed inside R x (1 -+ settle_band_frac)
        for settle_hold_s (the circle round the new target settled); in a 'track' window (r) until the radius is back.
        Every sample of a span is lost (in no metric). Returns True for a lost sample; the spans are st['lost_spans']."""
        R = s.get('R')
        no_target = R is not None and R <= 0.0
        sp = st.get('lost_open')
        if no_target:
            if sp is None:
                sp = {'start': round(rel, 2), 'start_g': round(self.now, 2), 'phase': self.phase, 'pid': st.get('pid'),
                      'last_target': st.get('last_tgt_name'), 'no_target_until': None, 'target_back_at': None, 'new_target': None,
                      'end': None, 'end_g': None, 'duration_s': None}
                st['lost_open'] = sp
                st['lost_spans'].append(sp)
                self.event('orbit_target_lost', label=W['label'], burrower=st['name'], pid=st.get('pid'), rel=round(rel, 2),
                           last_target=st.get('last_tgt_name'))
            sp['no_target_until'] = round(rel, 2)
            st['prev_a'] = None
            st['resettle_since'] = None
            return True
        if s.get('tgt_name'):
            st['last_tgt_name'] = s['tgt_name']
        if sp is None:
            return False
        if sp.get('target_back_at') is None:
            sp['target_back_at'] = round(rel, 2)
            sp['new_target'] = s.get('tgt_name')
        done = True
        if W['kind'] != 'track' and W.get('expect') is not None and s.get('mode') is not None:
            if int(s['mode']) != int(W['expect']):
                st['resettle_since'] = None
                done = False
            else:
                par = W.get('par') or {}
                sb = par.get('settle_band_frac')
                c = s.get('c') or s.get('tgt')
                if W.get('centre') == 'hull' and s.get('hull'):
                    c = s['hull']['c']
                dn = (bw_dist_h(s['loc'], c) / float(R)) if (c is not None and R) else None
                if sb is not None:
                    if dn is not None and abs(dn - 1.0) <= float(sb):
                        if st.get('resettle_since') is None:
                            st['resettle_since'] = rel
                        done = rel - st['resettle_since'] >= float(par.get('settle_hold_s') or 0.0)
                    else:
                        st['resettle_since'] = None
                        done = False
        if not done:
            return True
        sp['end'] = round(rel, 2)
        sp['end_g'] = round(self.now, 2)
        sp['duration_s'] = round(rel - sp['start'], 2)
        st['lost_open'] = None
        st['prev_a'] = None
        st['resettle_since'] = None
        self.event('orbit_target_back', label=W['label'], burrower=st['name'], pid=st.get('pid'), rel=round(rel, 2),
                   lost_s=sp['duration_s'], new_target=sp.get('new_target'))
        return False

    def lost_report(self, st, W, t0_rel=None, t1_rel=None):
        """The target-lost spans of one window record overlapping [t0_rel, t1_rel] (window seconds; None = open), each
        with the death on record that explains it (a death of its last target player from 6 s before the span to 1 s
        after its start: R['player_deaths'])."""
        out = []
        for sp in st.get('lost_spans') or []:
            end = sp['end'] if sp.get('end') is not None else (W.get('closed_t', self.now) - W['t0'])
            if t0_rel is not None and end < t0_rel:
                continue
            if t1_rel is not None and sp['start'] > t1_rel:
                continue
            x = dict(sp)
            x['open_at_end'] = sp.get('end') is None
            x['duration_s'] = sp.get('duration_s') if sp.get('duration_s') is not None else round(end - sp['start'], 2)
            g0 = sp.get('start_g') or 0.0
            ds = [d for d in (self.R.get('player_deaths') or []) if (sp.get('pid') is None or d.get('pid') == sp.get('pid'))
                  and g0 - 6.0 <= d.get('t', -1e9) <= g0 + 1.0]
            if ds:
                d = ds[-1]
                x['why'] = 'player %s (%s) died at g=%.1f: cause %s' % (d.get('pid'), d.get('pawn'), d.get('t'), d.get('cause'))
                x['death_cause'] = d.get('cause')
            else:
                x['why'] = None
            out.append(x)
        return out

    def orbit_client_sample(self, st, s, pid, cl, c):
        """The client copy of the same player's Burrower at this frame, against the server's centre and radius (not in
        a target-lost sample: the client copy has no target either)."""
        if s.get('lost'):
            return
        for crec in cl:
            try:
                if self.target_pid(crec['actor']) != pid:
                    continue
                st['client'].append({'t': self.now, 'loc': bw_vec(crec['actor'].get_actor_location()), 'c': c, 'R': s['R'], 'sloc': s['loc']})
                return
            except Exception:
                continue

    # ---- p (circling a still player), r (it flies off)

    def p_begin(self):
        self.P = {'t0': self.now, 'evaluated': False}
        if float(self.O.get('approach_s') or 0.0) > 0.0:
            self.set_phase('orbit_approach')
        else:
            self.p_hover_begin()

    def ph_orbit_approach(self):
        if self.pt() >= float(self.O['approach_s']):
            self.p_hover_begin()

    def p_hover_begin(self):
        O = self.O
        self.choose_hover_points()
        par = self.settle_pars(O['settle_s'])
        par.update({'min_s': float(O['measure_min_s']), 'max_s': float(O['measure_max_s']), 'full_deg': float(O['full_deg']),
                    'capture_timeout_s': float(O['capture_timeout_s'])})
        W = self.ow_start('player', 'orbit', 1, None, par)
        W['ring'] = True
        self.P['window'] = W
        self.P['hover'] = dict((str(pid), bw_r(pl.get('hover'))) for pid, pl in self.players.items())
        self.set_phase('orbit')

    def ph_orbit(self):
        W = self.ow
        if 'u_circle_pose' in self.check_order:
            try:
                self.u_step()
            except Exception:
                self.diag_err('u_step')
        recs = list(W['recs'].values())
        done = bool(recs) and all(st['done'] for st in recs)
        if done or self.pt() >= float(self.O['phase_max_s']):
            if not done:
                self.line('WARN', 'orbit phase: %d of %d Burrowers finished their window within %.0f s' % (
                    sum(1 for st in recs if st['done']), len(recs), float(self.O['phase_max_s'])))
            W['closed'] = True
            W['closed_t'] = self.now
            self.P['leave'] = self.ow_start('leave', 'track', None, None, {})
            self.set_phase('orbit_leave')

    def ph_orbit_leave(self):
        if not self.P.get('evaluated') and self.pt() >= self.T['replication_wait_s'] + 1.0:
            self.P['evaluated'] = True
            self.safe_eval('p_orbit_player', self.eval_orbit_player)
        if self.pt() >= float(self.O['leave_s']):
            if not self.P.get('evaluated'):
                self.P['evaluated'] = True
                self.safe_eval('p_orbit_player', self.eval_orbit_player)
            self.ow['closed'] = True
            self.safe_eval('r_orbit_leave', self.eval_orbit_leave)
            if 'u_circle_pose' in self.check_order:
                # from p's window (sampled by u_step while it measured)
                self.safe_eval('u_circle_pose', self.eval_circle_pose)
            self.orbit_next_part()

    def ring_tiles(self, c, R, z_goal):
        """Tiles of the server platforms under the circle at the start of the window (after the settle): horizontal
        distance to the centre within R x (1 -+ band_frac) -+ ring_pad_cm and top between z_goal - 210 and z_goal + 520
        (a rotor box at z_goal, about +-155 cm tall, meets a pillar there). Their positions (up to 3000) give the
        coverage the ring could reach (ring_eval)."""
        O = self.O
        band = float(O['band_frac'])
        pad = float(O['ring_pad_cm'])
        lo, hi = max(0.0, R * (1.0 - band) - pad), R * (1.0 + band) + pad
        n = 0
        names = []
        pts = []
        hex_r = 0.0
        for key, p in self.platforms_in('server', self.sw).items():
            try:
                o, e = p.get_actor_bounds(False)
                o, e = bw_vec(o), bw_vec(e)
                if bw_dist_h(o, c) - math.hypot(e[0], e[1]) > hi:
                    continue
                tiles = bw_ism_tiles(bw_get(p, 'hex_pillars_ism'))
                if not tiles:
                    continue
                sel = [pos for pos in tiles.values() if lo <= bw_dist_h(pos, c) <= hi and z_goal - 210.0 <= pos[2] <= z_goal + 520.0]
                if sel:
                    n += len(sel)
                    names.append(p.get_name())
                    pts += [[round(x[0]), round(x[1])] for x in sel[:max(0, 3000 - len(pts))]]
                    sc = bw_vec(p.get_actor_scale3d())
                    hex_r = max(hex_r, float(bw_get(p, 'hex_radius', default=100.0) or 100.0) * max(abs(sc[0]), abs(sc[1])))
            except Exception:
                self.err('ring_tiles')
        return {'tiles': n, 'platforms': names, 'band_cm': [round(lo), round(hi)], 'z_goal': round(z_goal, 1), 'centre': bw_r(c),
                'hex_r': round(hex_r, 1) if hex_r else None, 'pts': pts}

    def ring_eval(self, st, W):
        """This Burrower's rotor cuts (check e's tile tracking, class 'rotor', nearest rotor box = this one) after the
        settle (window start st['ws']) up to its end + 0.6 s, whose tile lies in the circle's band round the mean centre;
        their angular coverage round that centre and the coverage the tiles under the ring at the window start allow
        (those within the rotor's reach of the flown radius); whether each cut is gone on the client too."""
        O = self.O
        S = [s for s in st['win'] if not s.get('lost')]      # target-lost samples have no centre
        cs = [s['c'] or s['tgt'] for s in S if (s['c'] or s['tgt'])]
        if not cs:
            return {'verdict': 'no centre samples', 'server_ring_cuts': 0}
        c = (bw_mean([x[0] for x in cs]), bw_mean([x[1] for x in cs]), bw_mean([x[2] for x in cs]))
        R = bw_median([s['R'] for s in S if s.get('R')]) or float(st['cfg']['radius_player'])
        band = float(O['band_frac'])
        pad = float(O['ring_pad_cm'])
        lo, hi = max(0.0, R * (1.0 - band) - pad), R * (1.0 + band) + pad
        t0 = W['t0'] + (st['ws'] if st['ws'] is not None else 0.0)
        t1 = W['t0'] + (st['we'] if st['we'] is not None else (W.get('closed_t', self.now) - W['t0'])) + 0.6
        cuts = []
        per = {}
        others = {'before_settle': 0, 'other_burrower': 0, 'outside_band': 0}
        for pkey, pr in self.platforms['server'].items():
            for x in pr.get('removed', []):
                if x['cls'] != 'rotor' or x['t'] > t1:
                    continue
                d = bw_dist_h(x['pos'], c)
                if x['t'] < t0:
                    others['before_settle'] += 1 if lo <= d <= hi and x.get('rotor_by') == st['key'] else 0
                    continue
                if x.get('rotor_by') != st['key']:
                    others['other_burrower'] += 1
                    continue
                if lo <= d <= hi:
                    cuts.append(dict(x, platform=pr['name'], dist_from_centre=round(d),
                                     angle_deg=round(math.degrees(math.atan2(x['pos'][1] - c[1], x['pos'][0] - c[0])), 1)))
                    per.setdefault(pkey, []).append(x)
                else:
                    others['outside_band'] += 1
        cover = bw_arc_cover([x['angle_deg'] for x in cuts])
        # what the tiles under the ring allow: those within the rotor's reach of the radius it actually flew
        ring0 = st.get('ring0') or {}
        dm = bw_mean([bw_dist_h(s['loc'], s.get('cj') or s['c'] or s['tgt']) for s in S if (s.get('cj') or s['c'] or s['tgt'])]) or R
        ex = st.get('rotor_extent') or (106.0, 156.0, 156.0)
        reach = math.hypot(ex[0], ex[1]) + 1.2 * float(ring0.get('hex_r') or 200.0) + float(self.TH['tile_cut_extra_cm'])
        c0 = ring0.get('centre') or c
        avail = [math.degrees(math.atan2(q[1] - c0[1], q[0] - c0[0])) for q in (ring0.get('pts') or [])
                 if abs(math.hypot(q[0] - c0[0], q[1] - c0[1]) - dm) <= reach]
        cover_avail = bw_arc_cover(avail)
        standing = []
        checked = 0
        if self.cw is not None and cuts:
            cplats = self.platforms_in('client', self.cw)
            for pkey, xs in per.items():
                pr = self.platforms['server'][pkey]
                ca = cplats.get(pkey)
                if ca is None:
                    try:
                        ca = bw_match_actor(cplats, bw_vec(pr['actor'].get_actor_location()), 200.0)
                    except Exception:
                        ca = None
                ctiles = None
                if ca is not None:
                    try:
                        ctiles = bw_ism_tiles(bw_get(ca, 'hex_pillars_ism'))
                    except Exception:
                        ctiles = None
                if ctiles is None:
                    standing.append([pr['name'], 'client platform not found'])
                    continue
                for x in xs:
                    checked += 1
                    if bw_near_tile(ctiles, x['pos'], 30.0):
                        standing.append([pr['name']] + list(x['key']))
        u0 = dict((k, v) for k, v in ring0.items() if k != 'pts')
        u0['pts_kept'] = len(ring0.get('pts') or [])
        return {'centre': bw_r(c), 'radius': bw_r(R), 'band_cm': [round(lo), round(hi)], 'server_ring_cuts': len(cuts),
                'cuts': cuts[:12], 'platforms': sorted(set(x['platform'] for x in cuts)), 'counted_from_s': bw_r(t0 - W['t0'], 2),
                'not_counted': others, 'coverage_deg': round(cover, 1), 'coverage_available_deg': round(cover_avail, 1),
                'available_tiles': len(avail), 'flown_radius_cm': bw_r(dm), 'rotor_reach_cm': bw_r(reach),
                'under_ring_at_window_start': u0, 'client_checked': checked,
                'still_standing_on_client': standing[:12], 'n_standing': len(standing)}

    def ow_judge(self, st, expect, R_exps, R_tol, min_prog, z_ref, centre_ref, centre_tol, z_check, tag, W=None):
        """Common geometry of one window (p, q): OrbitMode == expect in >= mode_frac_min of it; OrbitRadius within
        R_tol of one of R_exps; horizontal distance d Burrower (actor = head) -> the judging centre (OrbitCentre, or the
        moving hull's centre in a 'hull' window) inside R x (1 -+ band_frac) except band_outlier_frac, its mean within
        radius_mean_tol of R and its p5..p95 spread over R <= radius_spread_max; swept angle >= min_prog; height vs
        z_ref (judged with z_check); OrbitCentre vs centre_ref median <= centre_tol; the client copy inside the band in
        >= client_band_frac_min of its samples; the server mesh's tick option (tick_judge: its class default far from
        live bridges = FAIL otherwise, AlwaysTickPoseAndRefreshBones near one = WARN otherwise). Also reported: how the
        window settled.
        Target-lost samples (OrbitRadius 0, then until it circles again: lost_step) are in no metric; their spans are
        reported (r['target_lost'], with the death that explains them) and a WARN says how long. Returns (data, fails,
        warns)."""
        O = self.O
        S_all = st['win']
        S = [s for s in S_all if not s.get('lost')]
        band = float(O['band_frac'])
        r = {'pid': st['pid'], 'captured_after_s': bw_r(st['cap_t'], 2), 'window_s': [bw_r(st['ws'], 2), bw_r(st['we'], 2)],
             'settled': st.get('settled'), 'settle_after_capture_s': st.get('settle_used_s'),
             'd_over_R_during_settle': [bw_r(x, 3) for x in (st.get('settle_dr') or [])],
             'samples': len(S_all), 'samples_with_target': len(S), 'expected_radius_cm': [bw_r(x) for x in R_exps if x],
             'settings_missing': st.get('cfg_missing'),
             'series_cols': ['t_window', 'mode', 'dist_h_to_centre', 'z_minus_target_z', 'OrbitRadius', 'tick_option', 'target_lost']
             + (['ship_speed_ms', 'z_minus_goal'] if st.get('steady') else []),
             'series': st['series'][:160]}
        fails, warns = [], []
        lost = self.lost_report(st, W, st.get('ws'), st.get('we')) if W is not None else []
        r['target_lost'] = lost
        lost_s = sum(1 for s in S_all if s.get('lost')) * float(self.O.get('dt') or 0.1)
        if lost:
            warns.append('%s: target lost %.1f s of its window (%s): judged on the %d samples with a target' % (
                tag, lost_s, '; '.join('from %.1f s for %.1f s%s, %s' % (x['start'], x['duration_s'] or 0.0, ' (to the end)' if x['open_at_end'] else '',
                                                                       x.get('why') or 'no death on record') for x in lost[:3]), len(S)))
        if not S:
            if S_all:
                warns.append('%s: target lost for its whole window: not judged' % tag)
            else:
                fails.append('%s: no samples in its window (no Burrower alive with that target?)' % tag)
            return r, fails, warns
        modes = [s['mode'] for s in S]
        have_mode = any(m is not None for m in modes)
        r['orbit_mode_readable'] = have_mode
        if have_mode:
            frac = sum(1 for m in modes if m == expect) / float(len(modes))
            r['mode_frac'] = round(frac, 3)
            r['modes_seen'] = sorted(set(int(m) for m in modes if m is not None))
            if frac < float(O['mode_frac_min']):
                fails.append('%s: OrbitMode %d in %.0f %% of the window (min %.0f %%; seen %s)' % (
                    tag, expect, 100.0 * frac, 100.0 * float(O['mode_frac_min']), r['modes_seen']))
        else:
            warns.append('%s: no OrbitMode on the Burrower (old build?): mode not judged' % tag)
        if st.get('no_capture'):
            (fails if have_mode else warns).append('%s: never OrbitMode %d within %.0f s' % (tag, expect, float(st.get('capture_timeout_s') or 0.0)))
        # the server mesh's VisibilityBasedAnimTickOption while it circled (judged by tick_judge against the 2026-11-29 C++)
        ticks = [s.get('tick') for s in S if s.get('tick')]
        if ticks:
            r['tick_option'] = {'class_default': st.get('tick_default'), 'forced_by_harness': st.get('tick_forced'),
                                'seen': sorted(set(ticks)), 'refresh_bones_frac': round(sum(1 for x in ticks if x == BW_REFRESH_BONES) / float(len(ticks)), 3),
                                'rendered_frac': round(sum(1 for s in S if s.get('rendered')) / float(len(S)), 3)}
            # 2026-11-29 C++: the default while circling far from live bridges, refreshing only near one
            td, tf, tw = self.tick_judge(st, S, tag)
            r['tick_option'].update(td)
            fails += tf
            warns += tw
        R_prop = bw_median([s['R'] for s in S if s.get('R')])
        r['orbit_radius_prop'] = bw_r(R_prop)
        R = R_prop or next((x for x in R_exps if x), None)
        exps = [x for x in R_exps if x]
        if R_prop and exps:
            errs = [abs(R_prop - x) / x for x in exps]
            r['radius_rel_err'] = [round(e, 3) for e in errs]
            if min(errs) > R_tol:
                fails.append('%s: OrbitRadius %.0f cm, expected %s (tol %.0f %%)' % (tag, R_prop, r['expected_radius_cm'], 100.0 * R_tol))
        if not R:
            fails.append('%s: no radius (no OrbitRadius, no expected one)' % tag)
            return r, fails, warns
        pairs = [(s, s.get('cj') or s['c'] or s['tgt']) for s in S]
        pairs = [(s, c) for s, c in pairs if c is not None]
        hull_c = any(s.get('cj') is not None and s.get('hull') and s.get('cj') == s['hull'].get('c') for s in S)
        r['centre_from'] = ('the moving hull\'s bounds centre' if hull_c else
                            ('OrbitCentre' if any(s.get('c') for s in S) else 'the target location (no OrbitCentre)'))
        d = [bw_dist_h(s['loc'], c) for s, c in pairs]
        lo, hi = R * (1.0 - band), R * (1.0 + band)
        n_out = sum(1 for x in d if not lo <= x <= hi)
        r.update({'band_cm': [round(lo), round(hi)], 'dist_h_min': bw_r(min(d)) if d else None, 'dist_h_max': bw_r(max(d)) if d else None,
                  'dist_h_mean': bw_r(bw_mean(d)), 'out_of_band_frac': round(n_out / float(len(d)), 3) if d else None})
        if not d:
            fails.append('%s: no centre to measure against' % tag)
        elif n_out / float(len(d)) > float(O['band_outlier_frac']):
            fails.append('%s: horizontal distance to the centre %.0f..%.0f cm, %.0f %% of the samples outside %.0f..%.0f (max %.0f %%)' % (
                tag, min(d), max(d), 100.0 * n_out / len(d), lo, hi, 100.0 * float(O['band_outlier_frac'])))
        rs = bw_ratio_stats(d, R)
        if rs:
            r['d_over_R'] = dict((k, round(v, 3)) for k, v in rs.items())
            mt, sm = O.get('radius_mean_tol'), O.get('radius_spread_max')
            if mt is not None and abs(rs['mean'] - 1.0) > float(mt):
                fails.append('%s: mean distance %.3f x R (R %.0f cm; max %.0f %% off)' % (tag, rs['mean'], R, 100.0 * float(mt)))
            if sm is not None and rs['spread'] > float(sm):
                fails.append('%s: d / R p5..p95 %.3f..%.3f, spread %.3f (max %.2f)' % (tag, rs['p5'], rs['p95'], rs['spread'], float(sm)))
        if hull_c:
            # the same against OrbitCentre (the C++'s own centre at its tick): a gap here is the frame lag of the hull
            d2 = [bw_dist_h(s['loc'], s['c']) for s in S if s.get('c')]
            r2 = bw_ratio_stats(d2, R)
            if r2:
                r['d_over_R_vs_orbit_centre'] = dict((k, round(v, 3)) for k, v in r2.items())
        # swept angle per run of samples with a target (no step across a target-lost span); with a lost span the minimum
        # is scaled by the share of the window it had a target
        cj = dict((id(s), c) for s, c in pairs)
        seq = [None if (s.get('lost') or cj.get(id(s)) is None) else (s['loc'][0] - cj[id(s)][0], s['loc'][1] - cj[id(s)][1]) for s in S_all]
        prog = bw_orbit_progress_segments(seq)
        span = (S_all[-1]['rel'] - S_all[0]['rel']) if len(S_all) > 1 else 0.0
        span_t = max(0.0, span - lost_s) if lost else span
        r.update({'swept_deg': round(prog, 1), 'window_len_s': round(span, 2), 'time_with_target_s': round(span_t, 2),
                  'angular_rate_deg_s': round(prog / span_t, 2) if span_t > 0 else None,
                  'turns_toward': '+Y (clockwise seen from above)' if prog > 0 else '-Y (counter-clockwise seen from above)'})
        dirs = [int(s['dir']) for s in S if s.get('dir') is not None]
        if dirs:
            r['orbit_direction'] = max(set(dirs), key=dirs.count)
            # +1: the angle round the centre grows as yaw does (C++ doc), the sign bw_orbit_progress gives
            if r['orbit_direction'] != 0 and abs(prog) >= 30.0 and (prog > 0) != (r['orbit_direction'] > 0):
                warns.append('%s: OrbitDirection %+d but it swept %.0f deg (the other way)' % (tag, r['orbit_direction'], prog))
        min_eff = min_prog * (span_t / span) if (lost and span > 0) else min_prog
        r['min_progress_deg_used'] = round(min_eff, 1)
        if abs(prog) < min_eff:
            fails.append('%s: swept %.0f deg around the centre in %.1f s%s (min %.0f)' % (
                tag, abs(prog), span_t, ' with a target' if lost else '', min_eff))
        dz = []
        for s in S:
            z = z_ref(s)
            if z is not None:
                dz.append(s['loc'][2] - z)
        if dz:
            ab = [abs(x) for x in dz]
            r.update({'dz_mean': bw_r(bw_mean(dz)), 'dz_mean_abs': bw_r(bw_mean(ab)), 'dz_p95_abs': bw_r(bw_quantile(ab, 0.95))})
            if z_check and (bw_mean(ab) > float(O['z_tol_mean_cm']) or bw_quantile(ab, 0.95) > float(O['z_tol_p95_cm'])):
                fails.append('%s: height off the goal by %.0f cm mean / %.0f p95 (max %.0f / %.0f)' % (
                    tag, bw_mean(ab), bw_quantile(ab, 0.95), float(O['z_tol_mean_cm']), float(O['z_tol_p95_cm'])))
        cd = []
        for s in S:
            oc = s['c'] or s['tgt']
            cr = centre_ref(s)
            if oc is not None and cr is not None:
                cd.append(bw_dist_h(oc, cr))
        if cd:
            r['centre_vs_ref_median_cm'] = bw_r(bw_median(cd))
            r['centre_vs_ref_max_cm'] = bw_r(max(cd))
            if bw_median(cd) > centre_tol:
                fails.append('%s: OrbitCentre %.0f cm (median) from where it should be (max %.0f)' % (tag, bw_median(cd), centre_tol))
        if self.cw is not None:
            C = st['client']
            if not C:
                warns.append('%s: no client copy samples (TargetPlayer not replicated yet?)' % tag)
            else:
                dc = [bw_dist_h(x['loc'], x['c']) for x in C if x['c']]
                n_in = sum(1 for x in dc if lo <= x <= hi)
                err = [bw_len(bw_sub(x['loc'], x['sloc'])) for x in C]
                r['client'] = {'samples': len(C), 'in_band_frac': round(n_in / float(len(dc)), 3) if dc else None,
                               'dist_h_min': bw_r(min(dc)) if dc else None, 'dist_h_max': bw_r(max(dc)) if dc else None,
                               'pos_err_vs_server_p95_cm': bw_r(bw_quantile(err, 0.95)), 'pos_err_max_cm': bw_r(max(err)) if err else None}
                if dc and n_in / float(len(dc)) < float(O['client_band_frac_min']):
                    fails.append('%s client copy: %.0f %% of its samples inside %.0f..%.0f cm (min %.0f %%), %.0f..%.0f cm' % (
                        tag, 100.0 * n_in / len(dc), lo, hi, 100.0 * float(O['client_band_frac_min']), min(dc), max(dc)))
        return r, fails, warns

    def orbit_status(self, key, fails, warns, summ, res, old, what):
        """PASS / FAIL / WARN of a check of this variant; a build without the orbit state is a WARN with the would-be verdict."""
        txt = '; '.join(summ)
        if old:
            verdict = ('would FAIL: ' + '; '.join(fails)) if fails else 'geometry ok'
            self.check(key, 'WARN', '%s (old build?): %s | %s' % (old, verdict, txt), res)
        elif fails:
            self.check(key, 'FAIL', '; '.join(fails) + ' | ' + txt, res)
        elif warns:
            self.check(key, 'WARN', '; '.join(warns) + ' | ' + txt, res)
        elif not summ:
            self.check(key, 'FAIL', 'nothing measured (%s)' % what, res)
        else:
            self.check(key, 'PASS', txt, res)

    def eval_orbit_player(self):
        """p: every server Burrower circles its still player: see ow_judge (mode 1, OrbitRadius = OrbitRadiusPlayer,
        band, mean d / R and its spread, >= min_progress_deg, height = player z + FollowHeightOffset, OrbitCentre at the
        player) plus the ring of tiles: >= ring_min_tiles of ITS rotor cuts in the circle's band after the settle (FAIL if
        there were tiles under it, WARN if none), covering >= ring_cover_min_deg round the centre (FAIL when the tiles
        under the ring allowed that much, WARN when they did not), every one gone on the client."""
        W = self.P.get('window') or {}
        O = self.O
        res = {'recs': {}, 'hover_points': self.P.get('hover'),
               'thresholds': dict((k, O.get(k)) for k in ('band_frac', 'band_outlier_frac', 'mode_frac_min', 'radius_tol_frac', 'min_progress_deg',
                                                          'z_tol_mean_cm', 'z_tol_p95_cm', 'centre_tol_cm', 'client_band_frac_min',
                                                          'ring_min_tiles', 'ring_pad_cm', 'ring_cover_min_deg', 'settle_s', 'settle_band_frac',
                                                          'settle_hold_s', 'settle_max_s', 'radius_mean_tol', 'radius_spread_max',
                                                          'measure_min_s', 'measure_max_s'))}
        fails, warns, summ = [], [], []
        cover_min = float(O.get('ring_cover_min_deg') or 0.0)
        p_t0 = self.P.get('t0', W.get('t0', 0.0))
        w_end = W.get('closed_t', self.now)
        res['player_deaths'] = self.deaths_in(None, p_t0, self.now)
        kills = self.burrower_kills()
        if kills:
            fails.append(self.burrower_kill_msg(kills))
        for key, st in (W.get('recs') or {}).items():
            cfgv = st['cfg']
            fdz = float(cfgv['follow_dz'])
            R_exp = float(cfgv['radius_player'])
            v, per = bw_orbit_period(R_exp, cfgv['speed'], cfgv['turn_frac'], cfgv['turn_rate'])
            tag = 'server %s (player %s)' % (st['name'], st['pid'])
            r, f, w = self.ow_judge(st, 1, [R_exp], float(O['radius_tol_frac']), float(O['min_progress_deg']),
                                    lambda s, fdz=fdz: (s['tgt'][2] + fdz) if s.get('tgt') else None, lambda s: s.get('tgt'),
                                    float(O['centre_tol_cm']), True, tag, W=W)
            r.update({'expected_speed_cm_s': bw_r(v), 'expected_period_s': bw_r(per, 2), 'follow_height_offset': fdz,
                      'orbit_enabled': cfgv.get('enabled')})
            ring = self.ring_eval(st, W)
            r['ring'] = ring
            under = (ring.get('under_ring_at_window_start') or {}).get('tiles')
            n_cut = ring.get('server_ring_cuts', 0)
            if n_cut < int(O['ring_min_tiles']):
                if under:
                    f.append('%s: %d of its tiles cut in the circle band %s cm after the settle although %d tiles were under it' % (
                        tag, n_cut, ring.get('band_cm'), under))
                else:
                    w.append('%s: no tile under the circle (band %s cm): ring cut not judged' % (tag, ring.get('band_cm')))
            else:
                if ring.get('n_standing'):
                    f.append('%s: %d of the ring tiles cut on the server still stand on the client (%s)' % (tag, ring['n_standing'], ring['still_standing_on_client'][:3]))
                if cover_min > 0.0 and (ring.get('coverage_deg') or 0.0) < cover_min:
                    if (ring.get('coverage_available_deg') or 0.0) >= cover_min:
                        f.append('%s: its ring cuts cover %.0f deg round the centre (min %.0f; the tiles under the ring cover %.0f)' % (
                            tag, ring.get('coverage_deg') or 0.0, cover_min, ring.get('coverage_available_deg') or 0.0))
                    else:
                        w.append('%s: ring coverage not judged: its %d cuts cover %.0f deg, the tiles under the ring only %.0f (min %.0f)' % (
                            tag, n_cut, ring.get('coverage_deg') or 0.0, ring.get('coverage_available_deg') or 0.0, cover_min))
            # its player died in this part (not by a Burrower: that is the FAIL above): the circle could not be measured
            # as asked, so its failures become a WARN carrying them
            f, w = self.death_demote(st.get('pid'), p_t0, w_end, tag, f, w, r)
            res['recs'][tag] = r
            fails += f
            warns += w
            dr = r.get('d_over_R') or {}
            summ.append('%s: mode1 %s, d %s..%s cm (R %s; d/R mean %s, p5..p95 spread %s; settled %s s after capture), swept %s deg in %s s, '
                        'dz %s cm, ring cuts %s covering %s of %s deg (client standing %s)%s%s' % (
                            tag, r.get('mode_frac'), r.get('dist_h_min'), r.get('dist_h_max'), r.get('orbit_radius_prop') or R_exp, dr.get('mean'),
                            dr.get('spread'), r.get('settle_after_capture_s'), r.get('swept_deg'), r.get('window_len_s'), r.get('dz_mean_abs'),
                            n_cut, ring.get('coverage_deg'), ring.get('coverage_available_deg'), ring.get('n_standing'),
                            (', client in band %s' % r['client']['in_band_frac']) if r.get('client') else '',
                            (', server mesh refreshes bones in %s of it (default kept far from live bridges %s of %s samples, refresh near one %s of %s)' % (
                                r['tick_option']['refresh_bones_frac'], r['tick_option'].get('far_default_frac'), r['tick_option'].get('far_samples'),
                                r['tick_option'].get('near_refresh_frac'), r['tick_option'].get('near_samples'))) if r.get('tick_option') else ''))
        if not (W.get('recs')):
            fails.append('no server Burrower sampled in the orbit phase')
        self.orbit_status('p_orbit_player', fails, warns, summ, res, 'no OrbitMode / OrbitCentre on the Burrower' if self.orbit_old() else None, 'p')

    def eval_orbit_leave(self):
        """r: the players fly off at leave_speed; per server Burrower: OrbitMode 0 within leave_max_s (it was 1 at the end
        of the orbit window), then it chases: mean cos(heading vs the direction to its player) >= chase_cos_min and mean
        horizontal speed >= chase_speed_frac x FollowSpeed."""
        W = self.P.get('leave') or {}
        O = self.O
        prevw = (self.P.get('window') or {}).get('recs') or {}
        res = {'recs': {}, 'leave_speed': O.get('leave_speed'), 'leave_s': O.get('leave_s'),
               'thresholds': dict((k, O.get(k)) for k in ('leave_max_s', 'chase_cos_min', 'chase_speed_frac'))}
        fails, warns, summ = [], [], []
        p_t0 = self.P.get('t0', W.get('t0', 0.0))
        for key, st in (W.get('recs') or {}).items():
            S_all = st['win']
            # target-lost samples (OrbitRadius 0) are in no metric (lost_step); the spans are reported
            S = [s for s in S_all if not s.get('lost')]
            tag = 'server %s (player %s)' % (st['name'], st['pid'])
            lost = self.lost_report(st, W)
            if lost:
                warns.append('%s: target lost while its player left (%s): judged on the %d samples with a target' % (
                    tag, '; '.join('from %.1f s for %.1f s, %s' % (x['start'], x['duration_s'] or 0.0, x.get('why') or 'no death on record')
                                   for x in lost[:3]), len(S)))
            if len(S) < 3:
                if len(S_all) >= 3:
                    warns.append('%s: %d samples with a target while its player left: not judged' % (tag, len(S)))
                    res['recs'][tag] = {'pid': st['pid'], 'target_lost': lost, 'samples': len(S_all), 'samples_with_target': len(S)}
                else:
                    fails.append('%s: %d samples while its player left' % (tag, len(S)))
                continue
            fs = float(st['cfg']['follow_speed'])
            pw = prevw.get(key)
            pws = [s for s in (pw or {}).get('win') or [] if not s.get('lost')]
            was = pws[-1]['mode'] if pws else None
            have_mode = any(s['mode'] is not None for s in S)
            exit_s = next((s['rel'] for s in S if s['mode'] is not None and int(s['mode']) == 0), None) if have_mode else None
            t_from = exit_s if exit_s is not None else (1.0 if not have_mode else None)
            # chasing = mode 0 after the exit (it may catch up and circle the moving player again: reported)
            chase = [s for s in S if t_from is not None and s['rel'] >= t_from and (not have_mode or s['mode'] is None or int(s['mode']) == 0)]
            cos, spd = [], []
            for s in chase:
                if s['tgt'] is None:
                    continue
                to = (s['tgt'][0] - s['loc'][0], s['tgt'][1] - s['loc'][1])
                vh = (s['vel'][0], s['vel'][1])
                if math.hypot(*vh) > 50.0 and math.hypot(*to) > 100.0:
                    cos.append((vh[0] * to[0] + vh[1] * to[1]) / (math.hypot(*vh) * math.hypot(*to)))
                spd.append(math.hypot(*vh))
            tsp = [math.hypot(s['tgt_vel'][0], s['tgt_vel'][1]) for s in S if s.get('tgt_vel')]
            reent = [round(s['rel'], 2) for s in S if exit_s is not None and s['rel'] > exit_s and s['mode'] is not None and int(s['mode']) != 0][:5]
            ex = next((s for s in S if exit_s is not None and s['rel'] >= exit_s), None)
            r = {'pid': st['pid'], 'mode_at_end_of_orbit': was, 'mode_at_leave_start': S[0]['mode'], 'mode_0_after_s': bw_r(exit_s, 2),
                 'dist_to_player_at_exit_cm': bw_r(bw_len(bw_sub(ex['tgt'], ex['loc']))) if ex and ex['tgt'] else None,
                 'chase_samples': len(chase), 'chase_cos_mean': bw_r(bw_mean(cos), 3), 'chase_speed_mean': bw_r(bw_mean(spd)),
                 'follow_speed': fs, 'player_speed_max': bw_r(max(tsp)) if tsp else None, 'modes_after_exit_not_0_at': reent,
                 'samples': len(S_all), 'samples_with_target': len(S), 'target_lost': lost,
                 'series_cols': ['t', 'mode', 'dist_h_to_centre', 'z_minus_target_z', 'OrbitRadius', 'tick_option', 'target_lost'],
                 'series': st['series'][:40]}
            res['recs'][tag] = r
            f = []
            if have_mode and was is not None and int(was) != 1 and (S[0]['mode'] is None or int(S[0]['mode']) != 1):
                warns.append('%s: not circling when its player left (mode %s at the end of the orbit window): exit not judged' % (tag, was))
            elif have_mode:
                if exit_s is None:
                    f.append('%s: OrbitMode never 0 in the %.0f s its player flew off (last %s)' % (tag, float(O['leave_s']), S[-1]['mode']))
                elif exit_s > float(O['leave_max_s']):
                    f.append('%s: OrbitMode 0 only %.1f s after its player left (max %.1f)' % (tag, exit_s, float(O['leave_max_s'])))
            if not chase:
                f.append('%s: no chase samples' % tag)
            else:
                if cos and bw_mean(cos) < float(O['chase_cos_min']):
                    f.append('%s: heads %.2f (mean cos) toward its player, min %.2f' % (tag, bw_mean(cos), float(O['chase_cos_min'])))
                if spd and bw_mean(spd) < float(O['chase_speed_frac']) * fs:
                    f.append('%s: chases at %.0f cm/s, min %.0f' % (tag, bw_mean(spd), float(O['chase_speed_frac']) * fs))
            if tsp and max(tsp) < 0.5 * float(O['leave_speed']):
                warns.append('%s: its player flew only %.0f cm/s (leave_speed %.0f): not really leaving' % (tag, max(tsp), float(O['leave_speed'])))
            # its player died since the player part began (a respawned player starts from elsewhere): not judged
            f, warns_d = self.death_demote(st.get('pid'), p_t0, self.now, tag, f, [], r)
            warns += warns_d
            fails += f
            summ.append('%s: mode %s -> 0 after %s s (dist %s cm), chase cos %s, %s cm/s (player %s cm/s)' % (
                tag, was, r['mode_0_after_s'], r['dist_to_player_at_exit_cm'], r['chase_cos_mean'], r['chase_speed_mean'], r['player_speed_max']))
        if not W.get('recs'):
            fails.append('no server Burrower sampled while the players left')
        self.orbit_status('r_orbit_leave', fails, warns, summ, res, 'no OrbitMode on the Burrower' if self.orbit_old() else None, 'r')

    # ---- u (2026-11-29c: the circling Burrower's server pose)
    # While it circles, the C++ refreshes the server mesh's bones itself about 10 times a second (once they haven't
    # moved for 0.1 s) without touching the tick option, so its physics asset hit bodies (the turrets' Visibility traces,
    # projectile overlaps, splash) follow the bent body. That only shows on a server copy nobody renders: a listen host
    # that sees it refreshes the bones every frame anyway (AlwaysTickPose), and then the counter stands. Hence the
    # Burrower circling the CLIENT player, and only its samples where the server mesh was not rendered and read its class
    # default ALWAYS_TICK_POSE count.

    def u_client_pid(self):
        """The client player's pid: the PlayerState of the client world's local controller; else (not replicated yet) the
        one player whose pawn the server world's local controller does not drive."""
        if self.U.get('client_pid') is not None:
            return self.U['client_pid']
        pid = None
        try:
            pc = bw_local_pc(self.cw) if self.cw is not None else None
            ps = bw_get(pc, 'player_state') if pc is not None else None
            if ps is not None:
                pid = int(bw_get(ps, 'player_id', 'PlayerId'))
        except Exception:
            pid = None
        how = 'the client world\'s local controller'
        if pid is None:
            host = bw_local_pc(self.sw)
            hp = bw_pid_of_pawn(host.get_controlled_pawn()) if host is not None else None
            others = [p for p in self.players if p != hp]
            pid = others[0] if (hp is not None and len(others) == 1) else None
            how = 'not the listen host\'s pawn'
        if pid is not None:
            self.U['client_pid'] = pid
            self.U['client_pid_from'] = how
        return pid

    def u_names(self, b):
        """BW_CIRCLE_POSE key -> the property name this build has (False: missing), resolved once on a server Burrower."""
        N = self.U.get('names')
        if N is None:
            N = self.U['names'] = dict((k, next((n for n in cands if bw_get(b, n) is not None), False)) for k, cands in BW_CIRCLE_POSE.items())
            miss = sorted(BW_CIRCLE_POSE[k][0] for k, v in N.items() if not v)
            self.line('INFO' if not miss else 'WARN', 'u_circle_pose: counters %s%s' % (
                dict((k, v) for k, v in N.items() if v), (' MISSING %s (old build?): u will be WARN "u not exercised"' % miss) if miss else ''))
        return N

    def u_body(self, rec):
        """Rest-pose horizontal lengths for u's straight-body prediction (once per Burrower, at the mesh's scale): head
        bone -> tail bone, and head bone -> the far end of the tail's PA capsule (bones.capsules: core along component
        -X, then its radius)."""
        x = rec.get('u_body')
        if x is not None:
            return x
        O = self.O
        head, tail = O.get('u_head_bone') or 'J0_Head', O.get('u_tail_bone') or 'J4_Tail'
        rest = rec.get('rest') or {}
        sc = 1.0
        try:
            sc = max(abs(v) for v in bw_vec(rec['mesh'].get_world_transform().scale3d))
        except Exception:
            pass
        hp = tuple(rest[head][0]) if rest.get(head) else BW_REST_BODY[0]
        tp = tuple(rest[tail][0]) if rest.get(tail) else BW_REST_BODY[-1]
        cap = (self.B.get('capsules') or {}).get(tail)
        tip = (float(cap[0]) - 0.5 * float(cap[4]) - float(cap[3]), float(cap[1]), float(cap[2])) if cap else tp
        x = rec['u_body'] = {'head_to_tail_bone_cm': round(bw_dist_h(hp, tp) * sc, 1), 'head_to_tail_tip_cm': round(bw_dist_h(hp, tip) * sc, 1),
                             'mesh_scale': round(sc, 3), 'from': 'the mesh reference pose' if rest.get(head) and rest.get(tail) else 'BW_REST_BODY'}
        return x

    def u_step(self):
        """u, every frame of p's 'orbit' phase: for the server Burrower circling the client player, while its p window
        measures (settled, not done) and it circles (OrbitMode 1 with a radius): every orbit.dt its circle_pose_refresh_*
        counters, tick option and rendered flag; every u_j4_dt its tail (u_tail_sample)."""
        W = self.ow
        if W is None or W.get('label') != 'player' or W.get('closed') or self.cw is None:
            return
        O = self.O
        U = self.U
        pid = self.u_client_pid()
        if pid is None:
            return
        cnt_due = self.due('u_cnt', float(O.get('dt') or 0.1))
        j4_due = self.due('u_j4', float(O.get('u_j4_dt') or 0.5))
        if not (cnt_due or j4_due):
            return
        head, tail = O.get('u_head_bone') or 'J0_Head', O.get('u_tail_bone') or 'J4_Tail'
        for key, st in list(W['recs'].items()):
            if st.get('pid') != pid or st.get('ws') is None or st.get('done'):
                continue
            rec = self.burrowers['server'].get(key)
            if rec is None or rec.get('gone') or not bw_valid(rec.get('actor')) or rec.get('mesh') is None:
                continue
            b = rec['actor']
            UR = U.setdefault('recs', {}).get(key)
            if UR is None:
                UR = U['recs'][key] = {'name': rec['name'], 'pid': pid, 'cnt': [], 'j4': [], 'class_default': rec.get('tick_option_before'),
                                       'tick_forced': rec.get('tick_forced'), 'skipped_no_circle': 0, 'body': self.u_body(rec),
                                       'missing_bones': [n for n in (head, tail) if n not in (rec.get('bones') or [])]}
            N = self.u_names(b)
            mode, R, c = self.oprop(b, 'mode'), self.oprop(b, 'radius'), self.oprop(b, 'centre')
            if not R or R <= 0.0 or c is None or (mode is not None and int(mode) != 1):
                UR['skipped_no_circle'] += 1    # no target / not circling him: in no metric (as p's target-lost samples)
                continue
            tick, rendered = self.tick_state(rec)
            counted = (UR['class_default'] == BW_TICK_POSE and tick == BW_TICK_POSE and rendered is False and not rec.get('tick_forced'))
            rel = self.now - W['t0']
            if cnt_due and len(UR['cnt']) < 3000:
                row = {'t': self.now, 'rel': round(rel, 2), 'tick': tick, 'rendered': rendered, 'q': counted}
                for k in BW_CIRCLE_POSE:
                    v = bw_get(b, N[k]) if N.get(k) else None
                    row[k] = int(v) if isinstance(v, (int, float)) else None
                UR['cnt'].append(row)
            if j4_due and len(UR['j4']) < 400:
                UR['j4'].append(self.u_tail_sample(rec, pid, c, R, tick, rendered, counted, rel, head, tail))

    def u_tail_sample(self, rec, pid, c, R, tick, rendered, counted, rel, head, tail):
        """One tail sample of u: the server tail bone and its PA capsule centre (land_body_spheres: the capsule from the
        reference pose, moved with the bone) against OrbitCentre, the head bone's distance (for the straight-body
        prediction), the client copy's tail bone (the copy whose TargetPlayer is the same player; its bones are refreshed
        every frame: force_refresh_bones) and the hit probe through the capsule centre (u_probe)."""
        out = {'t': round(self.now, 2), 'rel': round(rel, 2), 'q': counted, 'tick': tick, 'rendered': rendered, 'R': round(float(R), 1), 'c': bw_r(c)}
        j4 = self.bone_world(rec, tail)
        j0 = self.bone_world(rec, head)
        spheres = {}
        try:
            spheres, _bones = self.land_body_spheres(rec)
        except Exception:
            self.diag_err('u_spheres')
        cap = (spheres.get(tail) or [None, None, None])[1]
        out.update({'j4': bw_r(j4), 'd_cm': bw_r(bw_dist_h(j4, c)) if j4 else None, 'head_d_cm': bw_r(bw_dist_h(j0, c)) if j0 else None,
                    'cap_c': bw_r(cap[0]) if cap else None, 'cap_d_cm': bw_r(bw_dist_h(cap[0], c)) if cap else None})
        for crec in self.alive_burrowers('client'):
            try:
                if crec.get('mesh') is None or self.target_pid(crec['actor']) != pid:
                    continue
                cj = self.bone_world(crec, tail)
                if cj is not None and j4 is not None:
                    out['client_j4'] = bw_r(cj)
                    out['sc_cm'] = round(bw_len(bw_sub(cj, j4)), 1)
                break
            except Exception:
                continue
        if cap:
            out['probe'] = self.u_probe(rec, cap[0], cap[1])
        if j4 is not None:
            # the same trace through the bone pivot itself: information only (it grazes the capsule's front cap)
            out['probe_bone'] = self.u_probe(rec, j4, cap[1] if cap else 85.0)
        return out

    def u_probe(self, rec, p, radius):
        """u's hit-body probe: a line trace in the SERVER world on Visibility (the channel AAirshipTurret::TraceShotLine
        shoots on) from u_probe_up_cm above the tail's PA capsule centre p straight down to its bottom + 50 cm, the
        players' pawns ignored. 'ok' = it hit this Burrower's mesh first (its physics asset body is where the bones say).
        Through the capsule centre, not the bone: J4_Tail's pivot sits at the capsule's front cap (rest x -560 vs the
        capsule -1015..-555), where a vertical line only grazes it."""
        up = float(self.O.get('u_probe_up_cm') or 300.0)
        a = (p[0], p[1], p[2] + up)
        z = (p[0], p[1], p[2] - float(radius) - 50.0)
        ignore = [x for x in self.players_in(self.sw).values() if x is not None]
        # The other Burrowers too: two players hovering close put two circles over each other, and a vertical line
        # through this tail then often meets the other Burrower's body first (78598a7 run: 7 of 13 probes)
        try:
            ignore += [b for b in unreal.GameplayStatics.get_all_actors_of_class(self.sw, self.bcls) if b is not None and b != rec['actor']]
        except Exception:
            self.diag_err('u_probe_ignore')
        chan = getattr(unreal.TraceTypeQuery, 'ECC_VISIBILITY', None)
        if chan is None:
            chan = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
        try:
            res = unreal.SystemLibrary.line_trace_single(self.sw, bw_uvec(a), bw_uvec(z), chan, False, ignore, unreal.DrawDebugTrace.NONE, True)
            ok, imp, act, comp, bone = bw_hit_info(res)
        except Exception:
            self.diag_err('u_probe')
            return {'hit': None}
        mine = bool(ok) and act is not None and act == rec['actor'] and comp is not None and comp == rec['mesh']
        return {'hit': bool(ok), 'ok': mine, 'actor': act.get_name() if act is not None else None,
                'comp': comp.get_name() if comp is not None else None, 'bone': bone, 'at': bw_r(imp)}

    def u_judge(self, UR, tag, miss):
        """One Burrower of u. Returns (data, fails of (a), fails of (b) + (c), warns, not-exercised reasons)."""
        O = self.O
        C, J = UR['cnt'], UR['j4']
        r = {'pid': UR['pid'], 'class_default': UR['class_default'], 'tick_forced': UR['tick_forced'], 'counter_samples': len(C),
             'tail_samples': len(J), 'skipped_not_circling': UR['skipped_no_circle'], 'missing_bones': UR['missing_bones'], 'body': UR['body']}
        fa, fbc, w, ne = [], [], [], []
        if C:
            r.update({'rendered_frac': round(sum(1 for x in C if x['rendered']) / float(len(C)), 3),
                      'ticks_seen': sorted(set(str(x['tick']) for x in C)), 'counted_frac': round(sum(1 for x in C if x['q']) / float(len(C)), 3)})
        if UR['tick_forced']:
            ne.append('the harness forced the server tick option (orbit.server_default_tick off)')
        elif UR['class_default'] != BW_TICK_POSE:
            ne.append('the mesh class default is %s, not %s (the bones refresh anyway)' % (UR['class_default'], BW_TICK_POSE))
        # (a) the counters over the counted intervals (both ends not rendered, at ALWAYS_TICK_POSE; 0.1 s apart, so a
        # render in between shows at the later end: was_recently_rendered looks 0.2 s back)
        pairs = [(a, b) for a, b in zip(C, C[1:]) if 0.0 < b['t'] - a['t'] <= 0.35]
        qp = [(a, b) for a, b in pairs if a['q'] and b['q']]
        op = [(a, b) for a, b in pairs if not (a['q'] and b['q'])]
        counted_s = sum(b['t'] - a['t'] for a, b in qp)
        other_s = sum(b['t'] - a['t'] for a, b in op)
        r['counted_s'] = round(counted_s, 2)

        def grow(k, ps):
            return sum(b[k] - a[k] for a, b in ps if a.get(k) is not None and b.get(k) is not None)
        rmin, rmax = float(O.get('u_rate_min') or 7.0), float(O.get('u_rate_max') or 13.0)
        if miss:
            ne.append('ABurrowerCharacter has no %s (old build?)' % miss)
        elif counted_s < float(O.get('u_min_counted_s') or 3.0):
            ne.append('only %.1f s of the window counted (server mesh rendered in %.0f %% of the samples, tick options %s): its bones '
                      'refreshed anyway' % (counted_s, 100.0 * (r.get('rendered_frac') or 0.0), r.get('ticks_seen')))
        if C and not miss:
            dn, dr, ds = grow('count', qp), grow('retry', qp), grow('stale', pairs)
            first = next((x for x in C if x.get('stale') is not None), {})
            last = next((x for x in reversed(C) if x.get('stale') is not None), {})
            rate = dn / counted_s if counted_s > 0.0 else None
            r['a'] = {'refreshes_counted': dn, 'rate_per_s': bw_r(rate, 2), 'want_per_s': [rmin, rmax], 'retries_counted': dr,
                      'retry_frac': round(dr / float(dn), 3) if dn > 0 else None,
                      'rate_while_rendered_or_switched_per_s': round(grow('count', op) / other_s, 2) if other_s > 0.5 else None,
                      'stale_growth': ds, 'stale_at_start': first.get('stale'), 'stale_at_end': last.get('stale'),
                      'count_at_start': first.get('count'), 'count_at_end': last.get('count')}
            if rate is not None and counted_s >= float(O.get('u_min_counted_s') or 3.0) and not (rmin <= rate <= rmax):
                fa.append('%s: circle_pose_refresh_count grew %.1f per game second over the %.1f s the server mesh was not rendered at %s '
                          '(want %.0f..%.0f)' % (tag, rate, counted_s, BW_TICK_POSE, rmin, rmax))
            if ds > 0:
                fa.append('%s: circle_pose_refresh_stale_count grew by %d in the window (the bone revision did not move after two '
                          'RefreshBoneTransforms)' % (tag, ds))
            elif (first.get('stale') or 0) > 0:
                w.append('%s: circle_pose_refresh_stale_count was %s before the window (did not grow in it)' % (tag, first.get('stale')))
        # (b) the tail, (c) the probe: the counted tail samples
        Jq = [x for x in J if x['q']]
        r['tail_samples_counted'] = len(Jq)
        body = UR['body'] or {}
        band = float(O.get('u_tail_band_cm') or 400.0)
        off = [x['d_cm'] - x['R'] for x in Jq if x.get('d_cm') is not None]
        cap_off = [x['cap_d_cm'] - x['R'] for x in Jq if x.get('cap_d_cm') is not None]
        hd = [(x['head_d_cm'], x['R']) for x in Jq if x.get('head_d_cm') is not None]
        pb = [math.hypot(h, float(body.get('head_to_tail_bone_cm') or 0.0)) - R for h, R in hd]
        pt = [math.hypot(h, float(body.get('head_to_tail_tip_cm') or 0.0)) - R for h, R in hd]
        sc = [x['sc_cm'] for x in Jq if x.get('sc_cm') is not None]
        out = [v for v in off if abs(v) > band]
        r['b'] = {'band_cm': band, 'tail_bone_minus_R_cm': {'median': bw_r(bw_median(off)), 'min': bw_r(min(off)) if off else None,
                                                            'max': bw_r(max(off)) if off else None, 'outside': len(out), 'n': len(off)},
                  'tail_capsule_minus_R_cm_median': bw_r(bw_median(cap_off)),
                  'straight_body_prediction': {'tail_bone_minus_R_cm_median': bw_r(bw_median(pb)), 'tail_tip_minus_R_cm_median': bw_r(bw_median(pt)),
                                               'how': 'a straight body tangent to the circle at the head bone: hypot(head distance, rest length) - R'},
                  'server_vs_client_tail_cm': {'n': len(sc), 'median': bw_r(bw_median(sc)), 'p95': bw_r(bw_quantile(sc, 0.95)),
                                               'max': bw_r(max(sc)) if sc else None,
                                               'want': [O.get('u_sc_median_cm'), O.get('u_sc_p95_cm')]}}
        pr = [x['probe'] for x in Jq if x.get('probe') and x['probe'].get('hit') is not None]
        okn = sum(1 for p in pr if p.get('ok'))
        pbn = [x['probe_bone'] for x in Jq if x.get('probe_bone') and x['probe_bone'].get('hit') is not None]
        r['c'] = {'probes': len(pr), 'hit_its_mesh': okn, 'frac': round(okn / float(len(pr)), 3) if pr else None,
                  'through_bone_pivot_frac': round(sum(1 for p in pbn if p.get('ok')) / float(len(pbn)), 3) if pbn else None,
                  'want_frac': O.get('u_probe_hit_frac_min'), 'bodies_hit': sorted(set(p.get('bone') for p in pr if p.get('ok') and p.get('bone'))),
                  'no_hit': sum(1 for p in pr if not p.get('hit')),
                  'other_hits': [dict((k, p.get(k)) for k in ('actor', 'comp', 'bone', 'at')) for p in pr if p.get('hit') and not p.get('ok')][:5]}
        r['series_cols'] = ['t_window', 'counted', 'tick', 'rendered', 'tail_minus_R_cm', 'server_vs_client_cm', 'probe_on_mesh']
        r['series'] = [[x['rel'], 1 if x['q'] else 0, x.get('tick'), x.get('rendered'), bw_r(x['d_cm'] - x['R']) if x.get('d_cm') is not None else None,
                        x.get('sc_cm'), (x.get('probe') or {}).get('ok')] for x in J[:120]]
        if len(Jq) < int(O.get('u_min_j4_samples') or 4):
            if not ne:
                ne.append('%d counted tail samples (min %d)' % (len(Jq), int(O.get('u_min_j4_samples') or 4)))
            return r, fa, fbc, w, ne
        if UR['missing_bones']:
            w.append('%s: bones missing on the mesh %s: tail not judged' % (tag, UR['missing_bones']))
        elif off and pb and bw_median(off) >= bw_median(pb):
            # The visible body's own tail is not on the circle (the trail and the swim wave put it +80..+420 cm out on
            # the client too, 67ba819 run), so R -+ band is information; the bend is judged against the straight pose
            # here and against the client copy below
            fbc.append('%s: the server tail bone is no closer to the circle than a straight body (median %+.0f cm off R, straight %+.0f, '
                       'its tail tip %+.0f): its hit bodies do not follow the bend' % (tag, bw_median(off), bw_median(pb), bw_median(pt) or 0.0))
        elif off and len(out) / float(len(off)) > float(O.get('u_tail_outlier_frac') or 0.0):
            w.append('%s: the server tail bone %.0f..%.0f cm off R (median %+.0f; %d of %d counted samples beyond -+%.0f cm; a straight body '
                     '%+.0f, its tail tip %+.0f): not judged, the client copy is the reference' % (
                         tag, min(off), max(off), bw_median(off), len(out), len(off), band, bw_median(pb) or 0.0, bw_median(pt) or 0.0))
        if sc:
            mmed, mp95 = float(O.get('u_sc_median_cm') or 300.0), float(O.get('u_sc_p95_cm') or 600.0)
            if bw_median(sc) > mmed or bw_quantile(sc, 0.95) > mp95:
                fbc.append('%s: server vs client tail bone %.0f cm median / %.0f p95 (max %.0f / %.0f)' % (
                    tag, bw_median(sc), bw_quantile(sc, 0.95), mmed, mp95))
        else:
            w.append('%s: no client copy tail samples: server vs client not judged' % tag)
        if pr:
            fmin = float(O.get('u_probe_hit_frac_min') or 0.8)
            if okn / float(len(pr)) < fmin:
                fbc.append('%s: the Visibility probe down through the tail capsule hit its mesh in %d of %d samples (min %.0f %%; no hit %d, '
                           'other %s)' % (tag, okn, len(pr), 100.0 * fmin, r['c']['no_hit'], r['c']['other_hits'][:2]))
        else:
            w.append('%s: no hit probe ran (the tail capsule was not readable)' % tag)
        return r, fa, fbc, w, ne

    def eval_circle_pose(self):
        """u (MP; README "Circle pose and ship spawn"): the server copy of the Burrower circling the client player over p's
        measured window, counted only while its server mesh was not rendered and read its class default ALWAYS_TICK_POSE:
        (a) circle_pose_refresh_count grows u_rate_min..u_rate_max per game second, circle_pose_refresh_stale_count never
        grows (the retry share reported); (b) the tail bone within R -+ u_tail_band_cm of OrbitCentre (the straight-body
        prediction reported) and within u_sc_median_cm / u_sc_p95_cm (median / p95) of the client copy's; (c) the
        Visibility probe hits its mesh in >= u_probe_hit_frac_min. Counters missing (old build), the class default
        another option, too little counted time: WARN 'u not exercised' with the would-be verdict."""
        O = self.O
        U = self.U or {}
        W = self.P.get('window') or {}
        pid = U.get('client_pid')
        N = U.get('names') or {}
        miss = [BW_CIRCLE_POSE[k][0] for k in BW_CIRCLE_POSE if not N.get(k)] if N else []
        res = {'client_pid': pid, 'client_pid_from': U.get('client_pid_from'), 'counter_props': N, 'recs': {},
               'thresholds': dict((k, O.get(k)) for k in ('u_rate_min', 'u_rate_max', 'u_tail_band_cm', 'u_tail_outlier_frac', 'u_sc_median_cm',
                                                          'u_sc_p95_cm', 'u_probe_up_cm', 'u_probe_hit_frac_min', 'u_min_counted_s',
                                                          'u_min_j4_samples', 'u_j4_dt', 'dt'))}
        recs = U.get('recs') or {}
        if not recs:
            why = ('no client world' if self.cw is None else 'the client player is unknown' if pid is None else
                   'no server Burrower circled the client player (player %s) while p\'s window measured' % pid)
            self.check('u_circle_pose', 'WARN', 'u not exercised: %s' % why, res)
            return
        fails, warns, summ, nes = [], [], [], []
        p_t0 = self.P.get('t0', W.get('t0', 0.0))
        w_end = W.get('closed_t', self.now)
        for key, UR in recs.items():
            tag = 'server %s (player %s)' % (UR['name'], UR['pid'])
            r, fa, fbc, w, ne = self.u_judge(UR, tag, miss)
            if ne:
                # not exercised: the would-be verdict rides along (a WARN, never a FAIL)
                nes.append('%s: %s%s' % (tag, '; '.join(ne), ('; would fail: ' + '; '.join(fa + fbc)) if (fa or fbc) else ''))
                f = []
            else:
                f = fa + fbc
            # the client player died in p (not by a Burrower: p carries that FAIL): not judged as asked
            f, w = self.death_demote(UR['pid'], p_t0, w_end, tag, f, w, r)
            res['recs'][tag] = r
            fails += f
            warns += w
            a, b, c = r.get('a') or {}, r.get('b') or {}, r.get('c') or {}
            sv = b.get('server_vs_client_tail_cm') or {}
            summ.append('%s: %s over %s s counted (rendered %s of the window), tail bone %s cm off R '
                        '(median; a straight body %s, its tip %s), server vs client tail %s / %s cm (median / p95), probe on its mesh %s of %s' % (
                            tag, ('%s refreshes/s (retry %s, stale +%s)' % (a.get('rate_per_s'), a.get('retry_frac'), a.get('stale_growth'))) if a else 'no counters',
                            r.get('counted_s'), r.get('rendered_frac'),
                            (b.get('tail_bone_minus_R_cm') or {}).get('median'),
                            (b.get('straight_body_prediction') or {}).get('tail_bone_minus_R_cm_median'),
                            (b.get('straight_body_prediction') or {}).get('tail_tip_minus_R_cm_median'), sv.get('median'), sv.get('p95'),
                            c.get('hit_its_mesh'), c.get('probes')))
        txt = '; '.join(summ)
        if fails:
            self.check('u_circle_pose', 'FAIL', '; '.join(fails) + ' | ' + txt, res)
        elif nes:
            self.check('u_circle_pose', 'WARN', 'u not exercised: ' + ' | '.join(nes) + (' | ' + '; '.join(warns) if warns else '') + ' | ' + txt, res)
        elif warns:
            self.check('u_circle_pose', 'WARN', '; '.join(warns) + ' | ' + txt, res)
        else:
            self.check('u_circle_pose', 'PASS', txt, res)

    # ---- q (the airship)

    def airships(self, w):
        cls = self.Q.get('cls')
        if cls is None or w is None:
            return []
        try:
            return [a for a in unreal.GameplayStatics.get_all_actors_of_class(w, cls) if a is not None]
        except Exception:
            self.err('airships')
            return []

    def ship_geom(self, ship):
        """Hull geometry: 'c' = centre of HullCollision's local bounds in world space, 'half' = their flat half diagonal
        (scaled, turn-proof), 'aabb_c' / 'aabb_half' = the same of the world bounding box; the actor bounds without a hull."""
        try:
            hull = bw_get(ship, 'hull_collision', 'HullCollision')
            if hull is not None:
                mn, mx = hull.get_local_bounds()
                xf = hull.get_world_transform()
                sc = bw_vec(xf.scale3d)
                cl = unreal.Vector((mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, (mn.z + mx.z) * 0.5)
                c = bw_vec(xf.transform_location(cl))
                half = math.hypot((mx.x - mn.x) * 0.5 * abs(sc[0]), (mx.y - mn.y) * 0.5 * abs(sc[1]))
                o, e, _sr = unreal.SystemLibrary.get_component_bounds(hull)
                return {'c': c, 'half': half, 'aabb_c': bw_vec(o), 'aabb_half': math.hypot(e.x, e.y), 'src': 'HullCollision'}
        except Exception:
            self.err('ship_geom')
        try:
            o, e = ship.get_actor_bounds(True)
            return {'c': bw_vec(o), 'half': math.hypot(e.x, e.y), 'aabb_c': bw_vec(o), 'aabb_half': math.hypot(e.x, e.y), 'src': 'actor bounds'}
        except Exception:
            return None

    def rider_state(self, ch, ship):
        """Is the character on the ship: its movement base's owner (or that owner's attach parent) is the ship, or it is
        inside the hull's local box up to ship_rider_zone_cm above it."""
        out = {'base': None, 'on_ship': False, 'in_box': None}
        try:
            base = bw_call(ch, 'get_movement_base')
            owner = base.get_owner() if base is not None else None
            out['base'] = owner.get_name() if owner is not None else None
            if owner is not None and ship is not None:
                out['on_ship'] = bool(owner == ship) or bool(bw_call(owner, 'get_attach_parent_actor') == ship)
            hull = bw_get(ship, 'hull_collision', 'HullCollision')
            if hull is not None:
                mn, mx = hull.get_local_bounds()
                lp = hull.get_world_transform().inverse_transform_location(ch.get_actor_location())
                zone = float(self.O.get('ship_rider_zone_cm') or 400.0)
                out['in_box'] = bool(mn.x <= lp.x <= mx.x and mn.y <= lp.y <= mx.y and mn.z - 50.0 <= lp.z <= mx.z + zone)
        except Exception:
            self.err('rider_state')
        return out

    def ship_tele(self, ship):
        """AAirshipPawn::GetFlightTelemetry (server values on the server): the shaped controls the flight used this frame,
        the Galleon order, pilot, speeds, ground clearance, pilot health. None without it (older build)."""
        t = bw_call(ship, 'get_flight_telemetry')
        if t is None:
            return None
        out = {}
        for k in ('throttle', 'throttle_order', 'steer', 'lift', 'forward_speed_ms', 'speed_ms', 'ground_clearance_m',
                  'hold_altitude_m', 'pilot_health', 'health', 'has_pilot', 'is_dead', 'braking'):
            v = bw_get(t, k)
            if isinstance(v, bool) or v is None:
                out[k] = v
            else:
                try:
                    out[k] = round(float(v), 3)
                except Exception:
                    out[k] = str(v)
        return out

    def ship_window_par(self, settle_s, settle_max_s, measure_s, capture_timeout_s, speed_ms):
        """par of a q circle window (pilot, a drive, the rider): settle_pars, the measure length and the capture timeout,
        and with orbit.ship_steady the steady rule par['steady'] (bw_steady_gate, bw_speed_steady): the case's speed
        speed_ms (parked: 0) within max(ship_steady_speed_frac x it, ship_steady_speed_abs_ms), the height and d / R
        tolerances, and its cap ship_steady_max_s after the capture, which replaces a shorter settle_max_s (the window
        keeps its length; the phase waits longer: ship_phase_max_s, drive_max_s)."""
        O = self.O

        def g(k, d):
            v = O.get(k)
            return float(v) if v is not None else float(d)
        par = self.settle_pars(settle_s, settle_max_s)
        par.update({'min_s': float(measure_s), 'max_s': float(measure_s), 'full_deg': 1e9, 'capture_timeout_s': float(capture_timeout_s)})
        if O.get('ship_steady'):
            want = max(0.0, float(speed_ms or 0.0))
            mx = max(float(par['settle_max_s']), g('ship_steady_max_s', 20.0))
            par['settle_max_s'] = mx
            tol = max(g('ship_steady_speed_frac', 0.10) * want, g('ship_steady_speed_abs_ms', 1.0))
            if not speed_ms and O.get('ship_steady_parked_any_speed'):
                want = None  # a parked case on a ship that moves on its own (the match's team ship): any speed, held
            par['steady'] = {'speed_ms': want, 'speed_tol_ms': tol,
                             'rate_ms_s': g('ship_steady_rate_ms_s', 0.5), 'lookback_s': g('ship_steady_lookback_s', 1.5),
                             'base_s': g('ship_speed_base_s', 0.5), 'z_tol_cm': g('ship_settle_z_tol_cm', g('z_tol_mean_cm', 150.0)),
                             'z_hold_s': g('ship_settle_z_hold_s', 1.5), 'band_frac': g('ship_settle_band_frac', g('settle_band_frac', 0.15)),
                             'hold_s': float(par['settle_hold_s']), 'settle_s': float(par['settle_s']), 'max_s': mx,
                             'transient_dr': g('ship_transient_dr', 0.10)}
        return par

    def ship_steady_step(self, W, SP, geom, rel):
        """q's steady rule, once per window sample: the hull bounds centre's horizontal speed (bw_speed_h over
        SP base_s) -> W['ship_v'] (m/s), steady or not (bw_speed_steady over SP lookback_s) -> W['ship_ok'] /
        W['ship_why'], and since when (window seconds) -> W['steady_since'] (None while not)."""
        H = W.setdefault('ship_hist', [])
        VH = W.setdefault('v_hist', [])
        v = None
        if geom is not None:
            H.append((self.now, geom['c']))
            while len(H) > 2 and self.now - H[1][0] >= SP['base_s'] + 0.5:
                H.pop(0)
            v = bw_speed_h(H, SP['base_s'])
        VH.append((rel, v))
        while len(VH) > 2 and rel - VH[1][0] >= SP['lookback_s'] + 0.5:
            VH.pop(0)
        ok, why = bw_speed_steady(VH, SP['speed_ms'], SP['speed_tol_ms'], SP['rate_ms_s'], SP['lookback_s'])
        W['ship_v'], W['ship_ok'], W['ship_why'] = v, ok, why
        if ok:
            if W.get('steady_since') is None:
                W['steady_since'] = rel
        else:
            W['steady_since'] = None

    def tele_summary(self, S):
        """Telemetry over a window's samples: medians of the controls the flight used and of the speed, the pilot share,
        the lowest ground clearance and pilot health."""
        T = [s['tele'] for s in S if s.get('tele')]
        if not T:
            return None

        def med(k):
            return bw_r(bw_median([x.get(k) for x in T if isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool)]), 3)
        gc = [x.get('ground_clearance_m') for x in T if isinstance(x.get('ground_clearance_m'), (int, float)) and x.get('ground_clearance_m') >= 0.0]
        ph = [x.get('pilot_health') for x in T if isinstance(x.get('pilot_health'), (int, float)) and x.get('pilot_health') >= 0.0]
        return {'samples': len(T), 'throttle_used_median': med('throttle'), 'throttle_order_median': med('throttle_order'),
                'forward_speed_ms_median': med('forward_speed_ms'), 'speed_ms_median': med('speed_ms'),
                'has_pilot_frac': round(sum(1 for x in T if x.get('has_pilot')) / float(len(T)), 3),
                'ground_clearance_m_min': bw_r(min(gc), 2) if gc else None, 'pilot_health_min': bw_r(min(ph), 1) if ph else None,
                'braking_frac': round(sum(1 for x in T if x.get('braking')) / float(len(T)), 3)}

    @staticmethod
    def tele_diagnosis(ts, want_ms):
        """Why a driven ship stayed slow, from tele_summary: no pilot, the input not used (shaped throttle ~0), or the
        flight used the throttle but the hull did not move (blocked: ground clearance)."""
        if not ts:
            return 'no flight telemetry'
        if (ts.get('has_pilot_frac') or 0.0) < 0.5:
            return 'no pilot at the helm in %.0f %% of it' % (100.0 * (1.0 - (ts.get('has_pilot_frac') or 0.0)))
        thr = ts.get('throttle_used_median')
        if thr is not None and abs(thr) < 0.05:
            return 'the flight used throttle %.2f (order %s): DebugSetInput did not reach the controls' % (thr, ts.get('throttle_order_median'))
        return 'the flight used throttle %s (order %s) but the hull did not move: blocked? (ground clearance min %s m, pilot health min %s)' % (
            thr, ts.get('throttle_order_median'), ts.get('ground_clearance_m_min'), ts.get('pilot_health_min'))

    def board_pc(self):
        """The player controller Aura.Airship.Board <i> uses: UGameplayStatics::GetPlayerController walks the same
        player controller iterator."""
        try:
            return unreal.GameplayStatics.get_player_controller(self.sw, int(self.O.get('ship_board_index') or 0))
        except Exception:
            return None

    def ship_clear_place(self, ship):
        """A spawned ship's hull world box (+ ship_clear_pad_cm) against WorldStatic / WorldDynamic actors
        (SystemLibrary.box_overlap_actors; the ship, what is attached to it, the players' pawns and characters and the
        Burrowers ignored), raised by ship_clear_step_cm until nothing overlaps (at most ship_clear_steps times); moved
        there by teleport (pitch / roll 0, the hull's linear and angular velocity 0, as the airship thread's tship).
        Returns {'steps': [[dz, n overlapping, names]], 'moved_cm', 'clear'}."""
        O = self.O
        out = {'steps': [], 'moved_cm': 0.0, 'clear': None}
        hull = bw_get(ship, 'hull_collision', 'HullCollision')
        try:
            if hull is not None:
                o, e, _sr = unreal.SystemLibrary.get_component_bounds(hull)
            else:
                o, e = ship.get_actor_bounds(True)
            o, e = bw_vec(o), bw_vec(e)
        except Exception:
            self.err('ship_clear_bounds')
            out['error'] = 'no hull bounds'
            return out
        pad = float(O.get('ship_clear_pad_cm') or 0.0)
        ext = bw_uvec((e[0] + pad, e[1] + pad, e[2] + pad))
        ignore = [ship]
        try:
            ignore += [a for a in ship.get_attached_actors() if a is not None]
        except Exception:
            pass
        ignore += [p for p in self.players_in(self.sw).values() if p is not None]
        ignore += [r['actor'] for r in self.burrowers['server'].values() if bw_valid(r.get('actor'))]
        step = float(O.get('ship_clear_step_cm') or 1500.0)
        for i in range(int(O.get('ship_clear_steps') or 0) + 1):
            dz = i * step
            c = bw_uvec((o[0], o[1], o[2] + dz))
            hits = None
            try:
                hits = unreal.SystemLibrary.box_overlap_actors(self.sw, c, ext, bw_obj_types(), None, ignore)
            except Exception:
                try:
                    hits = unreal.SystemLibrary.box_overlap_actors(self.sw, c, ext, bw_obj_types(), unreal.Actor.static_class(), ignore)
                except Exception:
                    self.err('ship_clear_overlap')
                    out['error'] = 'box_overlap_actors raised'
                    return out
            names = []
            for a in list(hits or []):
                try:
                    if a is None or self.is_burrower(a) or bw_is_a(a, unreal.Character):
                        continue
                    names.append(a.get_name())
                except Exception:
                    continue
            out['steps'].append([round(dz), len(names), names[:6]])
            if names:
                continue
            out['clear'] = True
            out['moved_cm'] = dz
            if dz > 0.0:
                try:
                    loc = bw_vec(ship.get_actor_location())
                    yaw = float(ship.get_actor_rotation().yaw)
                    ship.set_actor_location_and_rotation(bw_uvec((loc[0], loc[1], loc[2] + dz)), unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaw), False, True)
                    if hull is not None:
                        hull.set_physics_linear_velocity(unreal.Vector(0.0, 0.0, 0.0), False, 'None')
                        hull.set_physics_angular_velocity_in_degrees(unreal.Vector(0.0, 0.0, 0.0), False, 'None')
                    out['to'] = bw_r(bw_vec(ship.get_actor_location()))
                except Exception:
                    self.err('ship_clear_teleport')
                    out['error'] = 'teleport raised'
                    out['moved_cm'] = 0.0
            break
        if out['clear'] is None:
            out['clear'] = False
        self.event('ship_clear_place', ship=ship.get_name(), **dict((k, v) for k, v in out.items() if k != 'steps'))
        self.line('INFO' if out['clear'] and not out['moved_cm'] else 'WARN', 'ship %s: hull box %s (%s)' % (
            ship.get_name(), 'clear where it spawned' if (out['clear'] and not out['moved_cm']) else
            ('overlapped the level: raised %.0f cm to %s' % (out['moved_cm'], out.get('to')) if out['clear'] else 'still overlapping after the last step: left where it was'),
            '; '.join('dz %d: %d %s' % (x[0], x[1], x[2][:3]) for x in out['steps'])))
        return out

    def drive_stall_check(self, W):
        """ship_drive_stall_check_s into a drive: a forward speed under ship_drive_stall_ms is logged with the flight
        telemetry and tele_diagnosis; when the flight's shaped throttle is ~0 (the order did not reach the controls) the
        same order goes once more through the console Aura.Airship.Input (server world, every ship: the airship thread's
        as_74 route; cleared with Aura.Airship.InputClear before the brake)."""
        Q = self.Q
        O = self.O
        info = Q['drive_info'].setdefault(W['label'], {})
        if info.get('stall_checked') or self.pt() < float(O.get('ship_drive_stall_check_s') or 3.0):
            return
        info['stall_checked'] = True
        t = self.ship_tele(Q.get('ship')) or {}
        info['at_check'] = dict(t, after_s=round(self.pt(), 2))
        fwd = t.get('forward_speed_ms')
        if not isinstance(fwd, (int, float)) or abs(fwd) >= float(O.get('ship_drive_stall_ms') or 1.0):
            return
        thr = t.get('throttle')
        ts = {'has_pilot_frac': 1.0 if t.get('has_pilot') else 0.0, 'throttle_used_median': thr if isinstance(thr, (int, float)) else None,
              'throttle_order_median': t.get('throttle_order'), 'ground_clearance_m_min': t.get('ground_clearance_m'),
              'pilot_health_min': t.get('pilot_health')}
        diag = self.tele_diagnosis(ts, None)
        if t.get('is_dead'):
            diag = 'the ship is dead (flight off)'
        info['stall'] = {'forward_speed_ms': fwd, 'diagnosis': diag}
        self.line('WARN', 'ship %s: %.1f m/s forward %.1f s after DebugSetInput: %s; telemetry %s' % (W['label'], fwd, self.pt(), diag, t))
        if O.get('ship_drive_console_retry', True) and not t.get('is_dead') and (not isinstance(thr, (int, float)) or abs(thr) < 0.05):
            d = W.get('drive') or {}
            self.console('Aura.Airship.Input %.2f 0' % float(d.get('throttle_used') or 0.0))
            info['console_retry'] = True
            Q['console_input'] = True

    def console_input_clear(self):
        """Aura.Airship.InputClear after a console retry of a drive (that command set every ship's debug input)."""
        if self.Q.get('console_input'):
            self.Q['console_input'] = False
            try:
                self.console('Aura.Airship.InputClear')
            except Exception:
                self.err('console_input_clear')

    def q_begin(self):
        cls = bw_load_cls('AirshipPawn', BW_AIRSHIP_CLASS)
        self.Q = {'t0': self.now, 'cls': cls, 'ship': None, 'source': None, 'reason': None, 'pilot_pid': None, 'board_t': None,
                  'spawn_t': None, 'before': None, 'ready_t': None, 'wins': {}, 'input_set': False, 'rider': None, 'rider_reason': None,
                  'drives': [], 'drive_order': [], 'drive_info': {}, 'scheme_set': False, 'scheme_orig': None, 'scheme_note': None}
        if cls is None:
            self.q_done('the AAirshipPawn class is not in this build (%s)' % BW_AIRSHIP_CLASS)
            return
        self.set_phase('ship_spawn')

    def q_done(self, reason=None):
        if reason and not self.Q.get('reason'):
            self.Q['reason'] = reason
            self.line('WARN', 'q_orbit_ship: %s' % reason)
        if self.ow is not None:
            self.ow['closed'] = True
        self.console_input_clear()
        if self.Q.get('input_set'):
            bw_call(self.Q.get('ship'), 'debug_clear_input')
            self.Q['input_set'] = False
        if self.Q.get('scheme_set'):
            self.Q['scheme_restored'] = self.ship_scheme_restore()
        self.safe_eval('q_orbit_ship', self.eval_orbit_ship)
        if 'v_spawn_ship' in self.check_order:
            # v: q's deck rider (then gunner) on the moving ship gets a new Burrower; v_done then runs q_tail
            try:
                self.v_begin()
            except Exception:
                self.err('v_begin')
                self.V['reason'] = 'v_begin raised a script error (see errors)'
                self.v_done()
            return
        self.q_tail()

    def q_tail(self):
        if 't_match_ship' in self.check_order:
            # the last check of the ship part: from the pilot window (the team match, if this session has one)
            self.safe_eval('t_match_ship', self.eval_match_ship)
        self.orbit_next_part()

    def ph_ship_spawn(self):
        Q = self.Q
        O = self.O
        if Q['ship'] is None:
            if Q['spawn_t'] is None and Q['before'] is None:
                ships = self.airships(self.sw)
                free = [s for s in ships if bw_valid(s) and not bw_call(s, 'is_airship_dead', default=False) and not bw_call(s, 'has_pilot', default=False)]
                if free and O.get('ship_use_placed', True):
                    pc = self.board_pc()
                    pawn = pc.get_controlled_pawn() if pc else None
                    hl = bw_vec(pawn.get_actor_location()) if pawn else (0.0, 0.0, 0.0)
                    free.sort(key=lambda s: bw_len(bw_sub(bw_vec(s.get_actor_location()), hl)))
                    Q['ship'] = free[0]
                    Q['source'] = 'placed in the level'
                    Q['ready_t'] = self.now
                    self.event('ship_found', ship=free[0].get_name(), loc=bw_r(bw_vec(free[0].get_actor_location())))
                    return
                Q['before'] = set(s.get_path_name() for s in ships)
                Q['spawn_t'] = self.now
                Q['source'] = str(O.get('ship_spawn_cmd') or 'Aura.Airship.Spawn')
                self.console(Q['source'])
            new = [s for s in self.airships(self.sw) if bw_valid(s) and s.get_path_name() not in (Q['before'] or set())]
            if new:
                Q['ship'] = new[0]
                Q['ready_t'] = self.now
                Q['spawned'] = True
                Q['spawn_loc'] = bw_r(bw_vec(new[0].get_actor_location()))
                self.event('ship_spawned', ship=new[0].get_name(), loc=bw_r(bw_vec(new[0].get_actor_location())))
                self.line('INFO', 'airship %s spawned at %s' % (new[0].get_name(), bw_r(bw_vec(new[0].get_actor_location()), 0)))
            elif self.pt() > 2.0:
                self.q_done('%s made no AAirshipPawn in the server world (AirshipClass unset / not loading, or the command is not in this build: see LogAirship in the editor log)' % Q['source'])
            return
        ship = Q['ship']
        if not bw_valid(ship):
            self.q_done('the airship went away before boarding')
            return
        if Q['board_t'] is None:
            if not Q.get('place_done'):
                # a spawned ship may sit in the platforms (2026-11-29 MP: pushed out 5.5 m down, 3.5 m aside, then stuck):
                # put it where its hull is clear, brake there (re-latches the altitude hold), then board
                Q['place_done'] = True
                if Q.get('spawned') and O.get('ship_clear_place', True):
                    Q['clear_place'] = self.ship_clear_place(ship)
                    if (Q['clear_place'] or {}).get('moved_cm'):
                        bw_call(ship, 'debug_set_input', 0.0, 0.0, 0.0, 0.0, False, True)
                        Q['input_set'] = True
                        Q['place_brake_t'] = self.now
                Q['ready_t'] = self.now
                Q['loc_ready'] = bw_r(bw_vec(ship.get_actor_location()))
                return
            if Q.get('place_brake_t') is not None and Q.get('input_set'):
                if self.now - Q['place_brake_t'] >= float(O.get('ship_clear_brake_s') or 0.3):
                    bw_call(ship, 'debug_clear_input')
                    Q['input_set'] = False
                    Q['ready_t'] = self.now
                    Q['loc_ready'] = bw_r(bw_vec(ship.get_actor_location()))
                return
            if self.now - (Q['ready_t'] or self.now) >= 0.5:
                # how far the ship moved by itself since it was ready (pushed out of geometry, sinking)
                try:
                    Q['pre_board_drift_cm'] = bw_r(bw_len(bw_sub(bw_vec(ship.get_actor_location()), Q['loc_ready'])))
                except Exception:
                    Q['pre_board_drift_cm'] = None
                if (Q.get('pre_board_drift_cm') or 0.0) > 200.0:
                    self.line('WARN', 'ship %s moved %.0f cm by itself in the %.1f s before boarding (pushed out of geometry? clear place %s)' % (
                        ship.get_name(), Q['pre_board_drift_cm'], self.now - Q['ready_t'], Q.get('clear_place')))
                self.console('Aura.Airship.Board %d' % int(O.get('ship_board_index') or 0))
                Q['board_t'] = self.now
            return
        pilot = bw_call(ship, 'get_pilot')
        if pilot is not None:
            pid = bw_pid_of_pawn(ship)
            if pid is None:
                pc = self.board_pc()
                try:
                    pid = int(bw_get(bw_get(pc, 'player_state'), 'player_id', 'PlayerId'))
                except Exception:
                    pid = None
            Q['pilot_pid'] = pid
            Q['pilot_name'] = pilot.get_name()
            if pid is None:
                self.q_done('%s has pilot %s but no PlayerState: which player boarded is unknown' % (ship.get_name(), pilot.get_name()))
                return
            self.free_pids.add(pid)
            g = self.ship_geom(ship)
            Q['geom0'] = {'centre': bw_r(g['c']), 'half_diag_cm': bw_r(g['half']), 'aabb_half_diag_cm': bw_r(g['aabb_half']), 'src': g['src']} if g else None
            Q['ship_loc0'] = bw_r(bw_vec(ship.get_actor_location()))
            Q['match_at_board'] = self.match_state()
            if Q['match_at_board'].get('active') and not Q.get('spawned'):
                Q['source'] = '%s (match phase %s: the team ship)' % (Q.get('source'), Q['match_at_board'].get('phase'))
            self.event('ship_boarded', ship=ship.get_name(), pilot=pilot.get_name(), pid=pid, after_s=round(self.now - Q['board_t'], 2), geom=Q['geom0'],
                       match=Q['match_at_board'], pre_board_drift_cm=Q.get('pre_board_drift_cm'))
            self.line('INFO', 'player %s at the helm of %s; hull %s; team match %s' % (pid, ship.get_name(), Q['geom0'], Q['match_at_board']))
            # parked: the steady rule's speed is 0 (orbit.ship_steady)
            par = self.ship_window_par(O['ship_settle_s'], None, O['ship_measure_s'], O['ship_capture_timeout_s'], 0.0)
            W = self.ow_start('pilot', 'orbit', 2, [pid], par)
            W['ship'] = ship
            W['match'] = 't_match_ship' in self.check_order    # the match state at each capture (t_match_ship)
            Q['wins']['pilot'] = W
            self.set_phase('ship_pilot')
            return
        if self.now - Q['board_t'] > float(O['ship_board_wait_s']):
            self.q_done('Aura.Airship.Board %d put nobody at the helm of %s within %.0f s (dead player, ship not free, or the command is not in this build)' % (
                int(O.get('ship_board_index') or 0), ship.get_name(), float(O['ship_board_wait_s'])))

    def ph_ship_pilot(self):
        W = self.ow
        recs = list(W['recs'].values())
        done = bool(recs) and all(st['done'] for st in recs)
        if done or self.pt() >= float(self.O['ship_phase_max_s']):
            W['closed'] = True
            if not recs:
                self.line('WARN', 'ship: no living server Burrower targets the pilot (player %s)' % self.Q.get('pilot_pid'))
            Q = self.Q
            Q['drives'] = [dict(d) for d in (self.O.get('ship_drives') or [])]
            if Q['drives'] and self.O.get('ship_drive_solo_only') and self.cw is not None:
                # 2026-11-29: with the listen host at the helm the MP ship did not move under DebugSetInput (the airship
                # thread's own host route: Aura.Airship.Board 0 in the server world + DebugSetInput on the server copy)
                Q['drive_solo_only'] = ('orbit.ship_drive_solo_only: the drives run in the solo run only (BW_ORBIT_SOLO), '
                                        'this multiplayer run skips them')
                Q['drives'] = []
                self.line('INFO', 'ship: %s' % Q['drive_solo_only'])
            if Q['drives'] and not bw_has(Q['ship'], 'debug_set_input'):
                Q['drive_skipped'] = 'the ship has no DebugSetInput'
                Q['drives'] = []
            if Q['drives']:
                self.ship_scheme_set()
            self.ship_drive_next()

    def ship_scheme_set(self):
        """orbit.ship_drive_scheme on the server ship (SetControlScheme, else the console Aura.Airship.Scheme <n>), so the
        throttle is an engine order the ship holds (Galleon: 0.34 SLOW 14 m/s, 1 FULL 48 m/s)."""
        Q = self.Q
        want = self.O.get('ship_drive_scheme')
        ship = Q.get('ship')
        if not want or not bw_valid(ship):
            return
        en = getattr(unreal, 'AirshipControlScheme', None)
        Q['scheme_orig'] = bw_call(ship, 'get_control_scheme')
        val = getattr(en, str(want), None) if en is not None else None
        how = None
        if val is not None and bw_has(ship, 'set_control_scheme'):
            try:
                ship.set_control_scheme(val)
                how = 'SetControlScheme'
            except Exception:
                self.err('set_control_scheme')
        if how is None:
            ids = {'CLASSIC': 0, 'GALLEON': 1, 'SKY_RACER': 2, 'POINT_FLY': 3}
            if str(want) in ids:
                self.console('Aura.Airship.Scheme %d' % ids[str(want)])
                how = 'console Aura.Airship.Scheme %d' % ids[str(want)]
        Q['scheme_set'] = how is not None
        Q['scheme_how'] = how
        Q['scheme_now'] = bw_enum_name(bw_call(ship, 'get_control_scheme'))
        Q['scheme_galleon'] = Q['scheme_now'] == str(want) or (Q['scheme_now'] is None and how is not None)
        self.event('ship_scheme', want=want, how=how, now=Q['scheme_now'], orig=bw_enum_name(Q['scheme_orig']))
        self.line('INFO', 'ship drives: control scheme %s via %s (now %s, was %s)' % (want, how, Q['scheme_now'], bw_enum_name(Q['scheme_orig'])))

    def ship_scheme_restore(self):
        Q = self.Q
        ship = Q.get('ship')
        Q['scheme_set'] = False
        orig = Q.get('scheme_orig')
        if not bw_valid(ship):
            return 'ship gone'
        try:
            if orig is not None and bw_has(ship, 'set_control_scheme'):
                ship.set_control_scheme(orig)
                return 'SetControlScheme %s' % bw_enum_name(orig)
            n = {'CLASSIC': 0, 'GALLEON': 1, 'SKY_RACER': 2, 'POINT_FLY': 3}.get(bw_enum_name(orig) or 'POINT_FLY', 3)
            self.console('Aura.Airship.Scheme %d' % n)
            return 'console Aura.Airship.Scheme %d' % n
        except Exception:
            self.err('scheme_restore')
            return 'failed'

    def ship_drive_next(self):
        """The next drive of orbit.ship_drives: DebugSetInput(throttle) and a judged circle window round the moving hull
        (phase 'ship_<label>'); none left: brake (or straight to the exit when nothing was driven)."""
        Q = self.Q
        O = self.O
        if not Q['drives']:
            self.console_input_clear()      # a console retry's input on every ship ends before our ship brakes
            if Q.get('input_set'):
                bw_call(Q['ship'], 'debug_set_input', 0.0, 0.0, 0.0, 0.0, False, True)     # brake: hover here
                self.set_phase('ship_brake')
            else:
                self.ship_exit_begin()
            return
        d = Q['drives'].pop(0)
        label = str(d.get('label') or ('drive_%d' % (len(Q['drive_order']) + 1)))
        thr = float(d['throttle'] if Q.get('scheme_galleon') else d.get('pf_throttle', d['throttle']))
        bw_call(Q['ship'], 'debug_set_input', thr, 0.0, 0.0, 0.0, False, False)
        Q['input_set'] = True
        settle = float(d.get('settle_s') or O['ship_settle_s'])
        # the steady rule's speed: the drive's speed_ms (orbit.ship_steady)
        par = self.ship_window_par(settle, O.get('ship_drive_settle_max_s'), d.get('measure_s') or 12.0,
                                   settle + float(O.get('ship_drive_capture_slack_s') or 3.0), d.get('speed_ms'))
        W = self.ow_start(label, 'orbit', 2, [Q['pilot_pid']], par)
        W['ship'] = Q['ship']
        W['centre'] = 'hull'
        W['drive'] = dict(d, label=label, throttle_used=thr, scheme=Q.get('scheme_now'))
        Q['wins'][label] = W
        Q['drive_order'].append(label)
        Q['drive_t0'] = self.now
        Q['drive_max_s'] = par['capture_timeout_s'] + par['settle_max_s'] + par['max_s'] + 1.0
        self.line('INFO', 'ship %s: DebugSetInput throttle %.2f (%s), wanted %.0f m/s, window settle >= %.0f s, measure %.0f s' % (
            label, thr, Q.get('scheme_now'), float(d.get('speed_ms') or 0.0), settle, par['max_s']))
        self.set_phase('ship_' + label)

    def ph_ship_drive(self):
        W = self.ow
        try:
            self.drive_stall_check(W)
        except Exception:
            self.err('drive_stall_check')
        recs = list(W['recs'].values())
        done = bool(recs) and all(st['done'] for st in recs)
        if done or self.pt() >= float(self.Q.get('drive_max_s') or 30.0):
            W['closed'] = True
            if not done:
                self.line('WARN', 'ship %s: window not complete after %.0f s (%d of %d Burrowers)' % (
                    W['label'], self.pt(), sum(1 for st in recs if st['done']), len(recs)))
            self.ship_drive_next()

    def ph_ship_brake(self):
        if self.pt() >= float(self.O['ship_brake_s']):
            bw_call(self.Q['ship'], 'debug_clear_input')
            self.Q['input_set'] = False
            if self.Q.get('scheme_set'):
                self.Q['scheme_restored'] = self.ship_scheme_restore()
            self.ship_exit_begin()

    def ship_exit_begin(self):
        if not self.O.get('ship_rider'):
            self.q_done()
            return
        self.console('Aura.Airship.Exit %d' % int(self.O.get('ship_board_index') or 0))
        self.Q['exit_t'] = self.now
        self.set_phase('ship_exit')

    def ph_ship_exit(self):
        """After Aura.Airship.Exit: the character back on its player must stand on the deck before the rider window opens
        (on_deck: a passenger of the ship, AAirshipPawn::GetPassengers = IsPassengerCandidate, inside the hull's box or
        based on it) without a break for ship_rider_deck_hold_s (at the exit an airborne character counts for a frame).
        Waited ship_rider_deck_wait_s; then put on the deck behind the wheel (rider_teleport) and waited
        ship_rider_tp_wait_s; still not: the rider case is a WARN 'not on deck' (mode 2 never judged). A character the
        harness left in MOVE_Flying (it flew before boarding) is set falling at the exit, so it lands on the planks."""
        Q = self.Q
        O = self.O
        ship = Q['ship']
        if Q.get('exit_char') is None:
            pc = self.board_pc()
            pawn = pc.get_controlled_pawn() if pc else None
            if bw_valid(ship) and bw_call(ship, 'get_pilot') is None and pawn is not None and bw_is_a(pawn, unreal.Character):
                Q['exit_char'] = pawn
                Q['exit_left_t'] = self.now
                Q['rider_state0'] = self.rider_state(pawn, ship)
                Q['rider_deck'] = {'left_helm_after_s': round(self.now - Q['exit_t'], 2), 'teleport': None, 'on_deck_after_s': None, 'how': None,
                                   'on_since': None, 'mode_at_exit': None, 'set_falling': False}
                try:
                    cmc = bw_get(pawn, 'character_movement')
                    mode = bw_get(cmc, 'movement_mode') if cmc is not None else None
                    Q['rider_deck']['mode_at_exit'] = bw_enum_name(mode)
                    if mode == unreal.MovementMode.MOVE_FLYING:
                        cmc.set_movement_mode(unreal.MovementMode.MOVE_FALLING)
                        self.flying.discard(pawn.get_path_name())
                        Q['rider_deck']['set_falling'] = True
                except Exception:
                    self.err('rider_exit_mode')
                self.event('ship_left_helm', pawn=pawn.get_name(), after_s=round(self.now - Q['exit_t'], 2), state=Q['rider_state0'],
                           mode=Q['rider_deck']['mode_at_exit'], set_falling=Q['rider_deck']['set_falling'])
            elif self.pt() > float(O['ship_exit_wait_s']):
                Q['rider_reason'] = 'Aura.Airship.Exit %d: no character back on player %s within %.0f s (still at the helm?)' % (
                    int(O.get('ship_board_index') or 0), Q.get('pilot_pid'), float(O['ship_exit_wait_s']))
                self.q_done()
                return
            else:
                return
        ch = Q['exit_char']
        D = Q['rider_deck']
        if not bw_valid(ch) or not bw_valid(ship):
            Q['rider_reason'] = 'not on deck: the character or the ship went away after Aura.Airship.Exit (rider window not opened)'
            self.line('WARN', 'q_orbit_ship rider: %s' % Q['rider_reason'])
            self.q_done()
            return
        on, info = self.on_deck(ch, ship)
        D['last'] = info
        hold = float(O.get('ship_rider_deck_hold_s') or 0.0)
        if on:
            if D.get('on_since') is None:
                D['on_since'] = self.now
        else:
            if D.get('on_since') is not None:
                D['breaks'] = D.get('breaks', 0) + 1
            D['on_since'] = None
        holding = D.get('on_since') is not None
        if holding and self.now - D['on_since'] >= hold:
            D['on_deck_after_s'] = round(self.now - Q['exit_left_t'], 2)
            D['how'] = 'teleported onto the deck' if D.get('teleport') else 'Aura.Airship.Exit'
            D['state'] = info
            self.event('ship_rider_on_deck', pawn=ch.get_name(), after_s=D['on_deck_after_s'], how=D['how'], state=info)
            self.line('INFO', 'ship rider %s on the deck %.1f s after leaving the helm (%s): %s' % (ch.get_name(), D['on_deck_after_s'], D['how'], info))
            # the braked ship: the steady rule's speed is 0 (orbit.ship_steady)
            par = self.ship_window_par(O['ship_rider_settle_s'], None, O['ship_rider_measure_s'], O['ship_capture_timeout_s'], 0.0)
            W = self.ow_start('rider', 'orbit', 2, [Q['pilot_pid']], par)
            W['ship'] = ship
            W['rider'] = ch
            Q['rider'] = ch
            Q['wins']['rider'] = W
            self.set_phase('ship_rider')
            return
        if D.get('teleport') is None:
            # falling off (5 m under the hull's bottom): no waiting, it would reach KillZ first; a hold under way gets
            # its full ship_rider_deck_hold_s
            falling_off = (info.get('below_hull_cm') or -1.0) > 500.0
            waited = self.now - Q['exit_left_t']
            wait = float(O.get('ship_rider_deck_wait_s') or 5.0)
            if falling_off or (waited >= wait and (not holding or waited >= wait + hold)):
                D['state_before_teleport'] = info
                D['falling_off'] = falling_off
                D['teleport'] = self.rider_teleport(ch, ship)
                D['teleport_t'] = self.now
                D['on_since'] = None
                self.line('WARN', 'ship rider %s not on the deck %.1f s after Aura.Airship.Exit (%s): put on the deck %s' % (
                    ch.get_name(), waited, info, D['teleport']))
            return
        after = self.now - D['teleport_t']
        tpw = float(O.get('ship_rider_tp_wait_s') or 2.5)
        if after >= tpw and (not holding or after >= tpw + hold):
            Q['rider_reason'] = ('not on deck: %s was no passenger of %s on its deck %.1f s after Aura.Airship.Exit nor %.1f s after the '
                                 'teleport onto the deck (%s); last %s: mode 2 not judged' % (
                                     ch.get_name(), ship.get_name(), D['teleport_t'] - Q['exit_left_t'], self.now - D['teleport_t'],
                                     D['teleport'], info))
            self.line('WARN', 'q_orbit_ship rider: %s' % Q['rider_reason'])
            self.q_done()

    def on_deck(self, ch, ship):
        """(on the deck, info): ch is a passenger of ship (GetPassengers: IsPassengerCandidate; IsRiding is not exposed
        to Python) and, as IsRiding asks, its movement base is the ship or it is inside the hull's box up to
        ship_rider_zone_cm above it (rider_state). Without GetPassengers only the second half counts."""
        pas = bw_call(ship, 'get_passengers', default=None)
        is_pas = None
        if pas is not None:
            try:
                is_pas = any(p == ch for p in list(pas))
            except Exception:
                is_pas = None
        rs = self.rider_state(ch, ship)
        info = dict(rs)
        info['passenger'] = is_pas
        try:
            info['z'] = round(float(ch.get_actor_location().z), 1)
            cmc = bw_get(ch, 'character_movement')
            info['mode'] = bw_enum_name(bw_get(cmc, 'movement_mode')) if cmc is not None else None
            o, e, _sr = unreal.SystemLibrary.get_component_bounds(bw_get(ship, 'hull_collision'))
            info['below_hull_cm'] = round(float(o.z - e.z) - info['z'], 1)
        except Exception:
            pass
        on = bool(rs.get('on_ship') or rs.get('in_box')) and is_pas is not False
        return on, info

    def rider_teleport(self, ch, ship):
        """Puts ch on the deck ship_rider_tp_back_cm behind the pilot seat (hull space, as the airship thread's as_60
        deck_point): a line trace on the deck component alone (the Mesh's physics asset when IsDeckOnPhysicsAsset, else
        the hull's collision), else the hull's local bounds top there; feet at the hit + capsule half height + 30 cm.
        A flying character is set falling so it lands on the planks. Returns what was done."""
        try:
            tr = ship.get_actor_transform()
            helm = bw_vec(unreal.MathLibrary.inverse_transform_location(tr, ship.get_pilot_seat_location()))
            hx, hy = helm[0] - float(self.O.get('ship_rider_tp_back_cm') or 150.0), helm[1]
            top = unreal.MathLibrary.transform_location(tr, unreal.Vector(hx, hy, 1600.0))
            bot = unreal.MathLibrary.transform_location(tr, unreal.Vector(hx, hy, -200.0))
            deck = bw_get(ship, 'mesh') if bw_call(ship, 'is_deck_on_physics_asset', default=False) else bw_get(ship, 'hull_collision')
            hit = None
            try:
                res = deck.line_trace_component(top, bot, False, False, False) if deck is not None else None
                if res and isinstance(res, tuple):
                    hit = bw_vec(res[0])
            except Exception:
                hit = None
            src = 'deck trace'
            if hit is None:
                src = 'hull bounds top'
                hull = bw_get(ship, 'hull_collision')
                mn, mx = hull.get_local_bounds()
                hit = bw_vec(unreal.MathLibrary.transform_location(hull.get_world_transform(), unreal.Vector(hx, hy, mx.z)))
            caps = bw_get(ch, 'capsule_component')
            hh = float(caps.get_scaled_capsule_half_height()) if caps is not None else 90.0
            loc = (hit[0], hit[1], hit[2] + hh + 30.0)
            cmc = bw_get(ch, 'character_movement')
            if cmc is not None and bw_get(cmc, 'movement_mode') == unreal.MovementMode.MOVE_FLYING:
                cmc.set_movement_mode(unreal.MovementMode.MOVE_FALLING)
            ch.set_actor_location_and_rotation(bw_uvec(loc), unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(ship.get_actor_rotation().yaw)), False, True)
            if cmc is not None:
                cmc.stop_movement_immediately()
            out = {'loc': bw_r(loc), 'from': src, 'hull_xy': [round(hx), round(hy)]}
            self.event('ship_rider_teleport', pawn=ch.get_name(), **out)
            return out
        except Exception:
            self.err('rider_teleport')
            return {'failed': True}

    def ph_ship_rider(self):
        W = self.ow
        recs = list(W['recs'].values())
        done = bool(recs) and all(st['done'] for st in recs)
        if done or self.pt() >= float(self.O['ship_phase_max_s']):
            W['closed'] = True
            self.q_done()

    def eval_orbit_ship(self):
        """q: the Burrower of the pilot (parked ship), then while the ship drives (one window per orbit.ship_drives, round
        the MOVING hull's centre), then of the same player standing on the deck: ow_judge with mode 2, radius = hull flat
        half diagonal + ShipOrbitMargin (local bounds or world box, within ship_radius_tol_frac), OrbitCentre at the hull
        bounds centre (median <= ship_centre_tol_cm), band / mean d / R / spread, swept >= ship_min_progress_deg (drives:
        ship_drive_min_progress_deg), height = hull bounds centre z + ShipOrbitHeightOffset (z_tol_*). A drive whose ship
        stayed under ship_drive_speed_frac_min x its speed_ms is a WARN (its would-be FAILs in the text); a rider off the
        ship the same. orbit.ship_steady: every window opened at the steady state (ship_window_par, bw_steady_gate); one
        that did not come within ship_steady_max_s after the capture is a FAIL 'never steady' (with the numbers at the
        cap); the transient before each window (bw_q_transient) is in r['pre_window'] and the summary, not judged."""
        Q = self.Q
        O = self.O
        ship = Q.get('ship')
        res = {'source': Q.get('source'), 'ship': ship.get_name() if bw_valid(ship) else None, 'pilot_pid': Q.get('pilot_pid'),
               'pilot': Q.get('pilot_name'), 'reason': Q.get('reason'), 'hull_at_board': Q.get('geom0'), 'ship_loc_at_board': Q.get('ship_loc0'),
               'rider_reason': Q.get('rider_reason'), 'rider_state_at_exit': Q.get('rider_state0'), 'drive_skipped': Q.get('drive_skipped'),
               'drive_solo_only': Q.get('drive_solo_only'), 'rider_deck': Q.get('rider_deck'), 'player_deaths': self.deaths_in(None, Q.get('t0', 0.0), self.now),
               'drive_scheme': {'want': O.get('ship_drive_scheme'), 'how': Q.get('scheme_how'), 'now': Q.get('scheme_now'),
                                'orig': bw_enum_name(Q.get('scheme_orig')), 'restored': Q.get('scheme_restored')},
               'clear_place': Q.get('clear_place'), 'pre_board_drift_cm': Q.get('pre_board_drift_cm'),
               'windows': {}, 'thresholds': dict((k, O.get(k)) for k in ('ship_radius_tol_frac', 'ship_centre_tol_cm', 'ship_min_progress_deg',
                                                                          'ship_drive_min_progress_deg', 'ship_drive_speed_frac_min',
                                                                          'band_frac', 'band_outlier_frac', 'mode_frac_min', 'radius_mean_tol',
                                                                          'radius_spread_max', 'settle_band_frac', 'settle_hold_s',
                                                                          'z_tol_mean_cm', 'z_tol_p95_cm', 'ship_steady', 'ship_steady_speed_frac',
                                                                          'ship_steady_speed_abs_ms', 'ship_steady_rate_ms_s', 'ship_steady_lookback_s',
                                                                          'ship_speed_base_s', 'ship_settle_z_tol_cm', 'ship_settle_z_hold_s',
                                                                          'ship_settle_band_frac', 'ship_steady_max_s', 'ship_transient_dr'))}
        if 'pilot' not in Q.get('wins', {}):
            self.check('q_orbit_ship', 'WARN', 'airship case not run: %s' % (Q.get('reason') or 'no ship'), res)
            return
        fails, warns, summ = [], [], []
        labels = ['pilot'] + list(Q.get('drive_order') or []) + ['rider']
        for wanted in (O.get('ship_drives') or []):
            lb = str(wanted.get('label'))
            if lb not in labels and not Q.get('drive_skipped') and not Q.get('drive_solo_only'):
                warns.append('%s: not driven (%s)' % (lb, Q.get('reason') or 'the q part ended before it'))
        if Q.get('drive_skipped') and O.get('ship_drives'):
            warns.append('drives not run: %s' % Q['drive_skipped'])
        if Q.get('drive_solo_only') and O.get('ship_drives'):
            # by configuration, not a finding: said in the summary
            summ.append('drives %s not run here: %s' % ([str(d.get('label')) for d in O['ship_drives']], Q['drive_solo_only']))
        for label in labels:
            W = Q['wins'].get(label)
            if W is None:
                if label == 'rider' and O.get('ship_rider'):
                    warns.append('rider: %s' % (Q.get('rider_reason') or 'not run'))
                continue
            drive = W.get('drive')
            if not W['recs']:
                fails.append('%s: no living server Burrower targets player %s' % (label, Q.get('pilot_pid')))
                continue
            for key, st in W['recs'].items():
                cfgv = st['cfg']
                m = float(cfgv['ship_margin'])
                sdz = float(cfgv['ship_dz'])
                halves = [s['hull']['half'] for s in st['win'] if s.get('hull')]
                ahs = [s['hull']['aabb_half'] for s in st['win'] if s.get('hull')]
                R_exps = [(bw_median(halves) + m) if halves else None, (bw_median(ahs) + m) if ahs else None]
                tag = '%s %s (player %s)' % (label, st['name'], st['pid'])
                min_prog = float(O['ship_drive_min_progress_deg'] if drive else O['ship_min_progress_deg'])
                r, f, w = self.ow_judge(st, 2, R_exps, float(O['ship_radius_tol_frac']), min_prog,
                                        lambda s, sdz=sdz: (s['hull']['c'][2] + sdz) if s.get('hull') else None,
                                        lambda s: (s.get('hull') or {}).get('c'), float(O['ship_centre_tol_cm']), True, tag, W=W)
                r['ship_telemetry'] = self.tele_summary(st['win'])
                hz = [s['loc'][2] - s['hull']['c'][2] for s in st['win'] if s.get('hull')]
                r.update({'ship_orbit_margin': m, 'ship_orbit_height_offset': sdz, 'hull_half_diag_cm': bw_r(bw_median(halves)),
                          'hull_aabb_half_diag_cm': bw_r(bw_median(ahs)), 'z_minus_hull_centre_mean_cm': bw_r(bw_mean(hz)),
                          'target_kinds': sorted(set(s['tgt_kind'] for s in st['win'] if s.get('tgt_kind')))})
                # the ship's own speed over the window (hull centre, sample to sample)
                S = st['win']
                sp = [bw_dist_h(b['hull']['c'], a['hull']['c']) / (b['t'] - a['t']) for a, b in zip(S, S[1:])
                      if a.get('hull') and b.get('hull') and b['t'] > a['t']]
                r['ship_speed_ms'] = {'median': bw_r(bw_median(sp) / 100.0, 2) if sp else None,
                                      'min': bw_r(min(sp) / 100.0, 2) if sp else None, 'max': bw_r(max(sp) / 100.0, 2) if sp else None}
                SP = (W.get('par') or {}).get('steady')
                pre_txt = ''
                if SP is not None:
                    # orbit.ship_steady: the window opened at the steady state; the transient before it is reported, not judged
                    r['steady_rule'] = dict(SP)
                    tr = bw_q_transient(st.get('pre') or [], [(s['rel'], s.get('dz_goal')) for s in st['win']], st.get('cap_t'), st.get('ws'), SP)
                    if label == 'pilot':
                        tr['ship_raised_cm'] = (Q.get('clear_place') or {}).get('moved_cm')
                    r['pre_window'] = tr
                    ns = st.get('never_steady')
                    r['never_steady'] = ns
                    if ns:
                        miss = [x for x, ok in (('ship speed not steady (%s)' % ns.get('ship_why'), ns.get('ship_steady')),
                                                ('not at circle height (z - goal %s cm, tol %s)' % (ns.get('dz_goal_cm'), ns.get('z_tol_cm')),
                                                 ns.get('at_height_for_s') is not None and ns['at_height_for_s'] >= float(SP['z_hold_s']) - 1e-6),
                                                ('d / R %s not settled inside 1 -+ %s (in band for %s s)' % (ns.get('d_over_R'), ns.get('band_frac'), ns.get('in_band_for_s')),
                                                 ns.get('in_band_for_s') is not None and ns['in_band_for_s'] >= float(SP['hold_s']) - 1e-6)) if not ok]
                        f.append('%s: never steady within %.0f s after the capture: %s (ship %s m/s, wanted %s -+ %s); the window opened at the cap and was '
                                 'judged as it came' % (tag, float(SP['max_s']), '; '.join(miss) or 'the hold did not complete', ns.get('ship_speed_ms'),
                                                        ns.get('ship_wanted_ms'), ns.get('ship_tol_ms')))
                    ts, td, tc = tr.get('ship') or {}, tr.get('d_over_R') or {}, tr.get('climb') or {}
                    if tc.get('started_at_height'):
                        ztxt = 'at height from the start (|z - goal| max %s cm after capture)' % tc.get('dz_max_abs_after_capture_cm')
                    else:
                        ztxt = 'climb %s cm at start -> at height after %s s, overshoot %s cm' % (
                            tc.get('dz_start_cm'), tc.get('at_height_after_s'), tc.get('overshoot_cm'))
                    pre_txt = (', pre-window (not judged): opened %s s (%s after capture%s), ship %s -> %s m/s steady after %s s, d/R peak %s min %s, '
                               '%s s above %s, %s%s' % (
                                   tr.get('window_opened_s'), tr.get('after_capture_s'), '' if st.get('settled') else ', NEVER STEADY',
                                   ts.get('speed_at_start_ms'), ts.get('speed_at_open_ms'), ts.get('steady_after_s'), td.get('peak'), td.get('min'),
                                   td.get('above_s'), td.get('threshold'), ztxt,
                                   (', ship raised %s cm before boarding' % tr['ship_raised_cm']) if tr.get('ship_raised_cm') else ''))
                if drive:
                    r['drive'] = dict((k, v) for k, v in drive.items())
                    want = float(drive.get('speed_ms') or 0.0)
                    got = (bw_median(sp) / 100.0) if sp else 0.0
                    if want > 0.0 and got < float(O['ship_drive_speed_frac_min']) * want:
                        w = ['%s: the ship flew only %.1f m/s (median; wanted %.0f, min %.0f %%; %s): not judged%s' % (
                            tag, got, want, 100.0 * float(O['ship_drive_speed_frac_min']), self.tele_diagnosis(r['ship_telemetry'], want),
                            ('; would have failed: ' + '; '.join(f)) if f else '')] + w
                        f = []
                if label == 'rider':
                    rs = [s['rider'] for s in st['win'] if s.get('rider')]
                    on = [x for x in rs if x.get('on_ship') or x.get('in_box')]
                    r['rider_on_ship_frac'] = round(len(on) / float(len(rs)), 3) if rs else None
                    r['rider_last'] = rs[-1] if rs else None
                    if rs and len(on) < 0.5 * len(rs):
                        w = ['%s: the rider was on the ship in only %.0f %% of the window (last %s): mode 2 not expected%s' % (
                            tag, 100.0 * len(on) / len(rs), rs[-1], ('; would have failed: ' + '; '.join(f)) if f else '')] + w
                        f = []
                # the pilot / rider died in the ship part (not by a Burrower: p carries that FAIL): not judged
                f, w = self.death_demote(st.get('pid'), Q.get('t0', 0.0), W.get('closed_t', self.now), tag, f, w, r)
                res['windows'][tag] = r
                fails += f
                warns += w
                dr = r.get('d_over_R') or {}
                to = r.get('tick_option') or {}
                summ.append('%s: mode2 %s, OrbitRadius %s (expected %s), d %s..%s cm (d/R mean %s, spread %s), centre %s cm off the hull, '
                            'swept %s deg in %s s, ship %s m/s%s, server tick default far from bridges %s of %s, refresh near %s of %s%s' % (
                                tag, r.get('mode_frac'), r.get('orbit_radius_prop'), r.get('expected_radius_cm'), r.get('dist_h_min'),
                                r.get('dist_h_max'), dr.get('mean'), dr.get('spread'), r.get('centre_vs_ref_median_cm'), r.get('swept_deg'),
                                r.get('window_len_s'), r['ship_speed_ms']['median'],
                                (', rider on ship %s' % r.get('rider_on_ship_frac')) if label == 'rider' else '',
                                to.get('far_default_frac'), to.get('far_samples'), to.get('near_refresh_frac'), to.get('near_samples'), pre_txt))
        self.orbit_status('q_orbit_ship', fails, warns, summ, res, 'no OrbitMode / OrbitCentre on the Burrower' if self.orbit_old() else None, 'q')

    def eval_match_ship(self):
        """t: Burrowers circle ships in team matches too (UBurrowerSettings::bTargetShipBorneDuringMatch, default true,
        read in ABurrowerCharacter::IsLivingTarget). From q's pilot window: with the match running (UMyTeamLibrary
        IsMatchActive at the boarding or now), PASS when a Burrower of the pilot's player targets his pawn (the ship he
        possesses) or his character and reaches OrbitMode 2 within the window's capture timeout (flag true; flag false:
        PASS when none circles him). A session without a team match: WARN 'not exercised' (the match is decided at
        InitGame; AMyGameState::MatchPhase has no CPF_Edit, so Python cannot set it, and IsLivingTarget is static C++
        without UFUNCTION, so Python cannot call it). The harness never ends the match (Aura.Match.End goes to Ended and
        restarts the map after its delay, which would end the PIE session): this is the ship part's last check, and the
        match session runs the ship part only."""
        Q = self.Q
        flag, src = self.match_flag()
        W = (Q.get('wins') or {}).get('pilot')
        m0 = Q.get('match_at_board') or {}
        m1 = self.match_state()
        ship = Q.get('ship')
        pid = Q.get('pilot_pid')
        res = {'bTargetShipBorneDuringMatch': flag, 'flag_read_as': src, 'match_enable_for_run': self.cfg.get('match_enable'),
               'match_at_board': m0, 'match_at_end': m1, 'ship': ship.get_name() if bw_valid(ship) else None, 'ship_source': Q.get('source'),
               'pilot_pid': pid, 'pilot': Q.get('pilot_name'), 'board': 'Aura.Airship.Board %d (server world)' % int(self.O.get('ship_board_index') or 0)}
        active = bool(m0.get('active')) or bool(m1.get('active'))
        if not active:
            why = ('no team match in this PIE session (IsMatchActive false, phase %s; match_enable %s for the run): a match starts only '
                   'at InitGame (AMyGameMode reads Aura.Match.Enable when the map loads), AMyGameState::MatchPhase is not settable from '
                   'Python (no CPF_Edit) and ABurrowerCharacter::IsLivingTarget is static C++ without UFUNCTION (not callable from Python), '
                   'so the flag could not be exercised here; the match session: BW_ORBIT_MATCH = True with bw_pie_run_orbit_player.py' % (
                       m1.get('phase') or m0.get('phase'), self.cfg.get('match_enable')))
            res['how'] = 'not exercised'
            self.check('t_match_ship', 'WARN', 'not exercised: %s; bTargetShipBorneDuringMatch = %s (%s)' % (why, flag, src or 'not on the CDO'), res)
            return
        res['how'] = ('a team match from InitGame (match_enable %s, phase %s at the boarding), the player piloting %s from %s' % (
            self.cfg.get('match_enable'), m0.get('phase'), res['ship'], Q.get('source')))
        if W is None or pid is None:
            self.check('t_match_ship', 'WARN', 'match running (phase %s) but nobody piloted a ship: %s; bTargetShipBorneDuringMatch = %s' % (
                m1.get('phase'), Q.get('reason') or 'no pilot window', flag), res)
            return
        good = set(n for n in (res['ship'], Q.get('pilot_name')) if n)
        rows = []
        for st in W['recs'].values():
            if st.get('pid') != pid:
                continue
            rows.append({'burrower': st['name'], 'orbit_mode_2_after_s': bw_r(st.get('cap_t'), 2), 'target_at_capture': st.get('cap_tgt'),
                         'target_kind_at_capture': st.get('cap_tgt_kind'), 'match_at_capture': st.get('cap_match'), 'no_capture': st.get('no_capture'),
                         'targets_seen': sorted(set(s.get('tgt_name') for s in st['win'] if s.get('tgt_name')))[:4]})
        res['burrowers'] = rows
        tmo = float((W.get('par') or {}).get('capture_timeout_s') or 0.0)
        res['capture_timeout_s'] = tmo
        if flag is False:
            circ = [x for x in rows if x['orbit_mode_2_after_s'] is not None]
            ok = not circ
            txt = ('bTargetShipBorneDuringMatch false: %s' % (
                'no Burrower circled the ship-borne player (%d targeted him)' % len(rows) if ok else
                '%s circled him anyway (OrbitMode 2 after %s s)' % (circ[0]['burrower'], circ[0]['orbit_mode_2_after_s'])))
        else:
            hit = [x for x in rows if x['orbit_mode_2_after_s'] is not None and x['orbit_mode_2_after_s'] <= tmo
                   and x['target_at_capture'] in good and (x.get('match_at_capture') or {}).get('active') is not False]
            ok = bool(hit)
            if ok:
                txt = '%s targets %s (%s) and circles it: OrbitMode 2 after %s s (window %.0f s)' % (
                    hit[0]['burrower'], hit[0]['target_at_capture'], hit[0]['target_kind_at_capture'], hit[0]['orbit_mode_2_after_s'], tmo)
            elif not rows:
                txt = 'no living server Burrower targeted player %s (his pawn %s) while he piloted it' % (pid, res['ship'])
            else:
                x = rows[0]
                txt = '%s: OrbitMode 2 %s, target at capture %s (want one of %s), targets seen %s' % (
                    x['burrower'], ('after %s s' % x['orbit_mode_2_after_s']) if x['orbit_mode_2_after_s'] is not None else 'never within %.0f s' % tmo,
                    x['target_at_capture'], sorted(good), x['targets_seen'])
            txt = 'bTargetShipBorneDuringMatch %s: %s' % (flag, txt)
        self.check('t_match_ship', 'PASS' if ok else 'FAIL', 'team match running (phase %s at the boarding, %s now): %s | %s' % (
            m0.get('phase'), m1.get('phase'), txt, res['how']), res)

    # ---- v (2026-11-29c: a ship-borne player's new Burrower spawns behind the SHIP, out past its circle)
    # The C++ spawns the Burrower of a player a ship carries (UAirshipSubsystem::FindShipCarrying: at the helm, a gunner,
    # on its deck) behind the ship (against its velocity, its facing when slow) and beyond the ship circle, instead of
    # SpawnDistanceBehind behind the player himself (which can put it inside or right next to the hull). After q: q's
    # deck rider on the ship driven at the SLOW order (nobody at the helm: the server copy's debug controls fly it,
    # UAirshipFlightComponent's controls of an unpiloted ship), then the same player at a gunner station
    # (Aura.Airship.Mount <player index> <station>, the airship thread's console route). Each case: KillAll (no XP; in MP
    # the other player's Burrower dies too), the corpse, Aura.Burrower.SpawnNow for him, judged at that frame.

    def player_index(self, pid):
        """GameState PlayerArray index of player pid (Aura.Burrower.SpawnNow's argument), None if he is not in it."""
        try:
            arr = list(bw_get(unreal.GameplayStatics.get_game_state(self.sw), 'player_array', default=[]) or [])
        except Exception:
            return None
        for i, ps in enumerate(arr):
            try:
                if int(bw_get(ps, 'player_id', 'PlayerId')) == pid:
                    return i
            except Exception:
                continue
        return None

    def v_begin(self):
        """v after q: q's deck rider, the ship ordered to orbit.v_drive_label's throttle (the Galleon scheme as for the
        drives), then the cases (phase 'ship_v'). Nothing to ride: WARN 'not exercised' at once (v_done)."""
        O = self.O
        Q = self.Q
        self.V = V = {'t0': self.now, 'cases': {}, 'todo': [], 'step': None, 'step_t': self.now, 'step_init': False, 'reason': None,
                      'done': False, 'drive': None, 'drive_reached': None, 'mounted': False}
        ship, ch, pid = Q.get('ship'), Q.get('rider'), Q.get('pilot_pid')
        if not O.get('ship_rider'):
            V['reason'] = 'orbit.ship_rider is off (v needs q\'s deck rider)'
        elif not bw_valid(ship) or not bw_valid(ch) or pid is None:
            V['reason'] = 'no deck rider on a ship after q: %s' % (Q.get('rider_reason') or Q.get('reason') or 'the rider window did not open')
        elif bw_call(ship, 'is_airship_dead', default=False):
            V['reason'] = 'the ship is dead'
        if V['reason']:
            self.v_done()
            return
        V.update({'ship': ship, 'char': ch, 'pid': pid, 'pawn': ch.get_name(), 'ship_name': ship.get_name(), 'index': self.player_index(pid)})
        d = next((x for x in (O.get('ship_drives') or []) if str(x.get('label')) == str(O.get('v_drive_label'))), None)
        d = dict(d or {'label': str(O.get('v_drive_label') or 'drive_slow'), 'speed_ms': 14.0, 'throttle': 0.34, 'pf_throttle': 0.3})
        if bw_has(ship, 'debug_set_input'):
            if O.get('ship_drive_scheme') and not Q.get('scheme_set'):
                self.ship_scheme_set()
            thr = float(d['throttle'] if Q.get('scheme_galleon') else d.get('pf_throttle', d['throttle']))
            bw_call(ship, 'debug_set_input', thr, 0.0, 0.0, 0.0, False, False)
            Q['input_set'] = True
            d.update({'throttle_used': thr, 'scheme': Q.get('scheme_now')})
        else:
            d['skipped'] = 'the ship has no DebugSetInput: the parked ship (behind it by its facing)'
        V['drive'] = d
        V['todo'] = ['rider'] + (['gunner'] if O.get('v_gunner', True) else [])
        self.event('v_begin', pid=pid, pawn=V['pawn'], ship=V['ship_name'], drive=d, cases=list(V['todo']))
        self.line('INFO', 'v_spawn_ship: player %s (%s) on %s, %s; cases %s' % (
            pid, V['pawn'], V['ship_name'], ('DebugSetInput throttle %.2f (%s) for %s m/s' % (d['throttle_used'], d.get('scheme'), d.get('speed_ms')))
            if 'throttle_used' in d else d['skipped'], V['todo']))
        self.v_step('drive')
        self.set_phase('ship_v')

    def v_step(self, step):
        self.V['step'] = step
        self.V['step_t'] = self.now
        self.V['step_init'] = False

    def ph_ship_v(self):
        try:
            self.v_tick()
        except Exception:
            self.err('ph_ship_v')
            self.V['reason'] = self.V.get('reason') or 'script error in step %s (see errors)' % self.V.get('step')
            self.v_done()

    def v_tick(self):
        """v's steps: 'drive' (until the ship holds >= ship_drive_speed_frac_min of the order's speed for v_speed_hold_s,
        at most v_drive_wait_s), per case 'deck' (rider: a passenger on the deck for v_deck_hold_s, else put on it once) or
        'mount' (gunner: Aura.Airship.Mount, attached to the ship), 'kill' (KillAll, his Burrowers dead + v_corpse_s),
        'spawn' (SpawnNow for him, the new Burrower against the ship of that frame), 'dismount' (gunner), then 'brake'
        when another part follows, v_done."""
        V, O = self.V, self.O
        ship, ch = V['ship'], V['char']
        if V['done']:
            return
        if not bw_valid(ship) or not bw_valid(ch):
            V['reason'] = 'the ship or %s went away in step %s' % (V.get('pawn'), V['step'])
            self.v_done()
            return
        dt = self.now - V['step_t']
        st = V['step']
        C = V['cases'].get(V.get('case')) if V.get('case') else None
        if st == 'drive':
            sp = bw_len2d(bw_vec(ship.get_velocity()))
            want = float(V['drive'].get('speed_ms') or 0.0) * 100.0 if 'throttle_used' in V['drive'] else 0.0
            if want <= 0.0 or sp >= float(O.get('ship_drive_speed_frac_min') or 0.6) * want:
                if V.get('fast_since') is None:
                    V['fast_since'] = self.now
            else:
                V['fast_since'] = None
            held = V.get('fast_since') is not None and self.now - V['fast_since'] >= float(O.get('v_speed_hold_s') or 1.0)
            if held or dt >= float(O.get('v_drive_wait_s') or 12.0):
                V['drive_reached'] = {'after_s': round(dt, 2), 'speed_ms': round(sp / 100.0, 2), 'reached': bool(held)}
                if not held:
                    self.line('WARN', 'v_spawn_ship: the ship flies %.1f m/s %.0f s after the order (wanted %.0f m/s, telemetry %s): '
                              'the cases run anyway' % (sp / 100.0, dt, want / 100.0, self.ship_tele(ship)))
                self.v_next_case()
            return
        if st == 'deck':
            on, info = self.on_deck(ch, ship)
            C['deck_last'] = info
            if on:
                if V.get('on_since') is None:
                    V['on_since'] = self.now
            else:
                V['on_since'] = None
            if V.get('on_since') is not None and self.now - V['on_since'] >= float(O.get('v_deck_hold_s') or 0.5):
                C['on_deck'] = info
                V['on_since'] = None
                self.v_step('kill')
                return
            if dt >= float(O.get('v_deck_wait_s') or 3.0):
                if not C.get('teleport'):
                    C['teleport'] = self.rider_teleport(ch, ship)
                    V['on_since'] = None
                    self.line('WARN', 'v_spawn_ship rider: %s not on the deck of the moving ship (%s): put on it %s' % (V['pawn'], info, C['teleport']))
                    self.v_step('deck')
                else:
                    C['reason'] = 'not on deck: %s was no passenger of the moving %s, also after the teleport onto its deck (last %s)' % (
                        V['pawn'], V['ship_name'], info)
                    self.line('WARN', 'v_spawn_ship rider: %s' % C['reason'])
                    self.v_next_case()
            return
        if st == 'mount':
            if not V['step_init']:
                V['step_init'] = True
                C['cmd'] = 'Aura.Airship.Mount %d %d' % (int(O.get('ship_board_index') or 0), int(O.get('v_gunner_station') or 0))
                C['attach_before'] = (lambda a: a.get_name() if a is not None else None)(bw_call(ch, 'get_attach_parent_actor'))
                self.console(C['cmd'])
            par = bw_call(ch, 'get_attach_parent_actor')
            if par is not None and par == ship:
                C['mounted_after_s'] = round(dt, 2)
                V['mounted'] = True
                self.v_step('kill')
                return
            if dt >= float(O.get('v_mount_wait_s') or 1.5):
                C['reason'] = '%s did not seat %s within %.1f s (attached to %s; the editor log has LogAirship "Aura.Airship.Mount: station ...")' % (
                    C['cmd'], V['pawn'], dt, par.get_name() if par is not None else None)
                self.line('WARN', 'v_spawn_ship gunner: %s' % C['reason'])
                self.v_next_case()
            return
        if st == 'kill':
            if not V['step_init']:
                V['step_init'] = True
                al = self.alive_burrowers('server')
                mine = [r for r in al if self.target_pid(r['actor']) == V['pid']]
                keys = set(r['key'] for r in mine)
                C['killed'] = [r['name'] for r in mine]
                C['killed_others'] = [r['name'] for r in al if r['key'] not in keys]
                V['kill_keys'] = keys
                V['dead_t'] = None
                self.console('Aura.Burrower.KillAll')
                return
            left = [r for r in self.alive_burrowers('server') if r['key'] in V['kill_keys'] or self.target_pid(r['actor']) == V['pid']]
            if left:
                if dt >= float(O.get('v_kill_wait_s') or 3.0):
                    # SpawnNow ignores MaxAlivePerPlayer: the new one still comes; said in the data
                    C['kill_note'] = '%s still alive %.1f s after KillAll' % ([r['name'] for r in left], dt)
                    self.v_step('spawn')
                return
            if V.get('dead_t') is None:
                V['dead_t'] = self.now
                C['dead_after_s'] = round(dt, 2)
            if self.now - V['dead_t'] >= float(O.get('v_corpse_s') or 0.5):
                self.v_step('spawn')
            return
        if st == 'spawn':
            if not V['step_init']:
                V['step_init'] = True
                V['before'] = set(self.burrowers['server'].keys())
                C['snapshot'] = self.v_snapshot(ship, ch)
                if V.get('index') is None:
                    V['index'] = self.player_index(V['pid'])
                if V['index'] is None:
                    C['reason'] = 'player %s is not in the GameState PlayerArray: no SpawnNow' % V['pid']
                    self.v_case_end()
                    return
                C['cmd'] = 'Aura.Burrower.SpawnNow %d' % V['index']
                V['spawn_cmd_t'] = self.now
                self.console(C['cmd'])
                self.world_burrowers('server', self.sw)
            new = [r for k, r in self.burrowers['server'].items() if k not in V['before'] and not r.get('gone') and bw_valid(r.get('actor'))]
            if new:
                mine = [r for r in new if self.target_pid(r['actor']) == V['pid']]
                rec = (mine or new)[0]
                if self.now > V['spawn_cmd_t']:
                    # it appeared after the command's frame (a countdown spawn?): the ship and the player of this frame
                    C['snapshot'] = self.v_snapshot(ship, ch)
                    C['snapshot_late_s'] = round(self.now - V['spawn_cmd_t'], 2)
                self.v_record(C, rec)
                self.v_case_end()
                return
            if dt >= float(O.get('v_spawn_wait_s') or 2.0):
                C['reason_fail'] = '%s made no Burrower for player %s within %.1f s (LogBurrowerSpawn in the editor log)' % (C.get('cmd'), V['pid'], dt)
                self.line('FAIL', 'v_spawn_ship %s: %s' % (V['case'], C['reason_fail']))
                self.v_case_end()
            return
        if st == 'dismount':
            if not V['step_init']:
                V['step_init'] = True
                self.console('Aura.Airship.Dismount %d' % int(O.get('ship_board_index') or 0))
                V['mounted'] = False
            if dt >= float(O.get('v_dismount_wait_s') or 0.5):
                par = bw_call(ch, 'get_attach_parent_actor')
                V['cases']['gunner']['after_dismount_attached_to'] = par.get_name() if par is not None else None
                self.v_next_case()
            return
        if st == 'brake':
            if not V['step_init']:
                V['step_init'] = True
                bw_call(ship, 'debug_set_input', 0.0, 0.0, 0.0, 0.0, False, True)
            if dt >= float(O.get('ship_brake_s') or 4.0):
                self.v_done()
            return

    def v_next_case(self):
        V = self.V
        if not V['todo']:
            V['case'] = None
            # another part follows (bridges): brake first, as q does; else straight on (the run ends with the ship part)
            if self.orbit_parts and self.Q.get('input_set'):
                self.v_step('brake')
            else:
                self.v_done()
            return
        case = V['todo'].pop(0)
        V['case'] = case
        V['cases'][case] = {'case': case, 't0': round(self.now, 2), 'reason': None}
        self.v_step('deck' if case == 'rider' else 'mount')

    def v_case_end(self):
        if self.V.get('case') == 'gunner' and self.V.get('mounted'):
            self.v_step('dismount')
            return
        self.v_next_case()

    def v_snapshot(self, ship, ch):
        """The ship and the player at a spawn: the hull bounds centre and flat half diagonal (ship_geom, as q's
        hull_at_board), the hull's world transform and local box, the ship's velocity (Actor GetVelocity: the simulating
        hull's) and facing; the player's location, velocity, facing and movement mode, and whether the ship carries him
        (deck: on_deck; gunner: attached to it)."""
        g = self.ship_geom(ship) or {}
        out = {'t': round(self.now, 2), 'geom': g, 'vel': bw_vec(ship.get_velocity()), 'fwd': bw_vec(ship.get_actor_forward_vector())}
        hull = bw_get(ship, 'hull_collision', 'HullCollision')
        try:
            xf = hull.get_world_transform()
            mn, mx = hull.get_local_bounds()
            out['xf'] = (bw_vec(xf.translation), bw_quat(xf.rotation), bw_vec(xf.scale3d))
            out['box'] = (bw_vec(mn), bw_vec(mx))
        except Exception:
            # no hull: the actor's world box round its centre (unrotated)
            o, e = ship.get_actor_bounds(True)
            o, e = bw_vec(o), bw_vec(e)
            out['xf'] = (o, (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))
            out['box'] = ((-e[0], -e[1], -e[2]), e)
            out['box_from'] = 'actor bounds'
        cmc = bw_get(ch, 'character_movement')
        out['pawn'] = {'loc': bw_vec(ch.get_actor_location()), 'vel': bw_vec(ch.get_velocity()), 'fwd': bw_vec(ch.get_actor_forward_vector()),
                       'mode': bw_enum_name(bw_get(cmc, 'movement_mode')) if cmc is not None else None}
        par = bw_call(ch, 'get_attach_parent_actor')
        on, info = self.on_deck(ch, ship)
        out['carried'] = {'on_deck': on, 'deck': info, 'attached_to': par.get_name() if par is not None else None,
                          'attached_to_ship': bool(par is not None and par == ship)}
        return out

    def v_record(self, C, rec):
        """The new Burrower's spawn point against the ship of the snapshot (bw_spawn_ship_judge): its ShipOrbitMargin /
        OrbitCaptureMargin (the Burrower's own, as q reads them), SpawnDistanceBehind / SpawnHeightOffset /
        MinSpeedForVelocityDirection from BurrowerSettings (settings_during)."""
        O = self.O
        b = rec['actor']
        sn = C['snapshot']
        loc = bw_vec(b.get_actor_location())
        cfgv = self.ocfg(rec)
        sett = self.R.get('settings_during') or {}
        c = {'ship_margin': float(cfgv.get('ship_margin') or 0.0), 'capture_margin': float(cfgv.get('capture_margin') or 0.0),
             'sdb': float(sett.get('SpawnDistanceBehind', 3000.0)), 'sho': float(sett.get('SpawnHeightOffset', -150.0)),
             'min_speed': float(sett.get('MinSpeedForVelocityDirection', 150.0)), 'slack': float(O.get('v_dist_slack_cm') or 0.0),
             'dot_min': float(O.get('v_dir_dot_min') or 0.7), 'pad': float(O.get('v_hull_pad_cm') or 0.0)}
        geom = sn.get('geom') or {}
        if not geom.get('c'):
            C['reason'] = 'no hull geometry at the spawn'
            return
        ship = {'c': geom['c'], 'half': geom['half'], 'xf': sn['xf'], 'box': sn['box'], 'vel': sn['vel'], 'fwd': sn['fwd']}
        d, fails = bw_spawn_ship_judge(loc, ship, sn['pawn'], c)
        d.update({'burrower': rec['name'], 'target_pid': self.target_pid(b), 'yaw': round(float(b.get_actor_rotation().yaw), 1),
                  'cfg_missing': rec.get('orbit_cfg_missing'), 'cfg': c})
        C['spawn'] = d
        C['fails'] = fails
        self.event('v_spawn', case=C['case'], burrower=rec['name'], dist_h=d['dist_h_cm'], need=d['need_dist_h_cm'], dot=d['behind_dot'],
                   inside=d['inside_hull_box_padded'], old_rule_cm=d['spawn_vs_old_rule_cm'])
        self.line('INFO', 'v_spawn_ship %s: %s spawned %.0f cm from the hull centre (min %.0f), dot %.2f behind the ship (by its %s), %s the hull box; '
                  '%.0f cm from the old-rule point%s' % (C['case'], rec['name'], d['dist_h_cm'], d['need_dist_h_cm'], d['behind_dot'], d['behind_from'],
                                                         'inside' if d['inside_hull_box_padded'] else 'outside', d['spawn_vs_old_rule_cm'],
                                                         ' (= the old rule)' if d['matches_old_rule'] else ''))

    def v_done(self):
        """End of v: the gunner off his station, the debug controls cleared and the scheme back, v evaluated, then q_tail
        (t, the next part)."""
        V = self.V
        if V.get('done'):
            return
        V['done'] = True
        Q = self.Q
        if V.get('mounted'):
            try:
                self.console('Aura.Airship.Dismount %d' % int(self.O.get('ship_board_index') or 0))
            except Exception:
                self.err('v_dismount')
            V['mounted'] = False
        self.console_input_clear()
        if Q.get('input_set'):
            bw_call(Q.get('ship'), 'debug_clear_input')
            Q['input_set'] = False
        if Q.get('scheme_set'):
            V['scheme_restored'] = self.ship_scheme_restore()
        self.safe_eval('v_spawn_ship', self.eval_spawn_ship)
        self.q_tail()

    def eval_spawn_ship(self):
        """v: per case (deck rider, gunner) the new Burrower's spawn point (bw_spawn_ship_judge): >= max(half diagonal +
        ShipOrbitMargin + OrbitCaptureMargin, SpawnDistanceBehind) - v_dist_slack_cm from the hull bounds centre, behind
        the ship (dot >= v_dir_dot_min against its velocity, its facing when slow), outside the hull box + v_hull_pad_cm;
        the old rule's point reported next to it. A case whose player the ship did not carry at the spawn (the C++ then
        uses the old rule) is a WARN carrying its would-be verdict; a case not run (mount refused, not on deck) a WARN;
        no rider at all: WARN 'not exercised'."""
        V = self.V or {}
        O = self.O
        res = {'reason': V.get('reason'), 'pid': V.get('pid'), 'pawn': V.get('pawn'), 'ship': V.get('ship_name'), 'drive': V.get('drive'),
               'drive_reached': V.get('drive_reached'), 'scheme_restored': V.get('scheme_restored'), 'cases': V.get('cases') or {},
               'gunner_how': 'Aura.Airship.Mount <ship_board_index> <v_gunner_station> (server world)' if O.get('v_gunner', True) else 'off (orbit.v_gunner)',
               'thresholds': dict((k, O.get(k)) for k in ('v_dist_slack_cm', 'v_dir_dot_min', 'v_hull_pad_cm', 'v_drive_label', 'v_gunner_station')),
               'player_deaths': self.deaths_in(V.get('pid'), V.get('t0'), self.now) if V.get('pid') is not None else []}
        if not V.get('cases'):
            self.check('v_spawn_ship', 'WARN', 'v not exercised: %s' % (V.get('reason') or 'no case ran'), res)
            return
        fails, warns, summ = [], [], []
        dr = V.get('drive_reached') or {}
        slow = bool(V.get('drive_reached')) and not dr.get('reached')
        for name in ('rider', 'gunner'):
            C = V['cases'].get(name)
            if C is None:
                if name == 'gunner' and not O.get('v_gunner', True):
                    summ.append('gunner case off (orbit.v_gunner)')
                else:
                    warns.append('%s: not run (%s)' % (name, V.get('reason') or 'v ended before it'))
                continue
            tag = '%s %s' % (name, V.get('pawn'))
            if C.get('reason'):
                warns.append('%s: not judged: %s' % (tag, C['reason']))
                continue
            if C.get('reason_fail'):
                fails.append('%s: %s' % (tag, C['reason_fail']))
                continue
            sp = C.get('spawn')
            if not sp:
                warns.append('%s: no spawn recorded' % tag)
                continue
            carried = (C.get('snapshot') or {}).get('carried') or {}
            borne = carried.get('attached_to_ship') if name == 'gunner' else carried.get('on_deck')
            f = ['%s: the new Burrower %s %s' % (tag, sp['burrower'], x) for x in (C.get('fails') or [])]
            w = []
            if sp.get('target_pid') != V.get('pid'):
                w.append('%s: the new Burrower %s targets player %s, not %s' % (tag, sp['burrower'], sp.get('target_pid'), V.get('pid')))
            if not borne:
                w = ['%s: the ship did not carry him at the spawn (%s): the C++ takes the old rule then; would %s' % (
                    tag, dict((k, v) for k, v in carried.items() if k != 'deck'), ('fail: ' + '; '.join(f)) if f else 'pass')] + w
                f = []
            if slow:
                w.append('%s: the ship flew only %s m/s (wanted %s): behind it by its %s' % (
                    tag, dr.get('speed_ms'), (V.get('drive') or {}).get('speed_ms'), sp.get('behind_from')))
            # his death in v (not by a Burrower): not judged as asked
            f, w = self.death_demote(V.get('pid'), C.get('t0'), self.now, tag, f, w, C)
            fails += f
            warns += w
            o = sp.get('old_rule') or {}
            summ.append('%s: %s %.0f cm from the hull centre (min %.0f), dot %.2f behind the ship (by its %s, %.1f m/s), %s the hull box + %.0f; '
                        'old rule (behind him by his %s): %.0f cm, dot %.2f, %s the box (would %s); spawn %.0f cm from the old-rule point' % (
                            tag, sp['burrower'], sp['dist_h_cm'], sp['need_dist_h_cm'], sp['behind_dot'], sp['behind_from'],
                            sp['ship_speed2d_cm_s'] / 100.0, 'inside' if sp['inside_hull_box_padded'] else 'outside', sp['pad_cm'],
                            o.get('behind_from'), o.get('dist_h_to_hull_centre_cm') or 0.0, o.get('behind_ship_dot') or 0.0,
                            'inside' if o.get('inside_hull_box_padded') else 'outside', 'pass' if o.get('would_pass') else 'fail',
                            sp['spawn_vs_old_rule_cm']))
        others = sorted(set(n for C in V['cases'].values() for n in (C.get('killed_others') or [])))
        if others:
            res['killall_also_killed'] = others
        txt = (' | ' + '; '.join(summ)) if summ else ''
        if fails:
            self.check('v_spawn_ship', 'FAIL', '; '.join(fails) + txt, res)
        elif warns:
            self.check('v_spawn_ship', 'WARN', '; '.join(warns) + txt, res)
        elif not summ:
            self.check('v_spawn_ship', 'FAIL', 'nothing measured (v)', res)
        else:
            self.check('v_spawn_ship', 'PASS', '; '.join(summ), res)

    # ---- s (whole-bridge collapse on touch)

    def world_bridges(self, w):
        cls = self.SB.get('cls')
        if cls is None or w is None:
            return []
        try:
            return [b for b in unreal.GameplayStatics.get_all_actors_of_class(w, cls) if b is not None]
        except Exception:
            self.err('world_bridges')
            return []

    def bridge_collapsing(self, br):
        """AMyHexBridge::IsCollapsingOrCollapsed, None on a build without it."""
        if not bw_has(br, 'is_collapsing_or_collapsed'):
            return None
        try:
            return bool(br.is_collapsing_or_collapsed())
        except Exception:
            return None

    def bridge_isms(self, br):
        try:
            return [c for c in br.get_components_by_class(unreal.InstancedStaticMeshComponent) if c is not None]
        except Exception:
            return []

    @staticmethod
    def ism_count(c):
        try:
            return int(c.get_instance_count()) if bw_valid(c) else 0
        except Exception:
            return 0

    @staticmethod
    def bridge_keys(ism, idx):
        """{(ism index, x/5, y/5, z/5 rounded): [count, world position]} of the instances of one bridge ISM."""
        out = {}
        try:
            n = ism.get_instance_count()
        except Exception:
            return None
        for j in range(n):
            try:
                r = ism.get_instance_transform(j, True)
            except Exception:
                continue
            xf = r[1] if isinstance(r, tuple) else r
            if xf is None:
                continue
            p = bw_vec(xf.translation)
            k = (idx, int(round(p[0] / 5.0)), int(round(p[1] / 5.0)), int(round(p[2] / 5.0)))
            e = out.get(k)
            if e:
                e[0] += 1
            else:
                out[k] = [1, p]
        return out

    @staticmethod
    def spline_s(sp, pos):
        k = sp.find_input_key_closest_to_world_location(bw_uvec(pos))
        return float(sp.get_distance_along_spline_at_spline_input_key(k))

    def bridge_snapshot(self, br, sp):
        """One bridge copy before the touch: every ISM's count (for 'all gone'), its collision / visibility / mesh (the
        report lists the NoCollision pieces) and, for the colliding ISMs (all ISMs if none collides), every instance's
        position and arc length along the spline (for 'both ends went' and the order)."""
        isms = self.bridge_isms(br)
        counts = [self.ism_count(c) for c in isms]
        use = []
        info = []
        for i, c in enumerate(isms):
            coll = None
            noc = None
            try:
                ce = c.get_collision_enabled()
                coll = bw_enum_name(ce)
                noc = ce == unreal.CollisionEnabled.NO_COLLISION
                if not noc:
                    use.append(i)
            except Exception:
                pass
            mesh = bw_get(c, 'static_mesh')
            try:
                mname = mesh.get_name() if mesh is not None else None
            except Exception:
                mname = None
            info.append({'i': i, 'name': c.get_name(), 'mesh': mname, 'collision': coll, 'no_collision': noc, 'visible': bw_call(c, 'is_visible'), 'n': counts[i]})
        coll = bool(use)
        if not use:
            use = list(range(len(isms)))
        st = {'actor': br, 'sp': sp, 'isms': isms, 'counts': counts, 'total0': sum(counts), 'total': sum(counts), 'use_colliding': coll,
              'n_isms': len(isms), 'n_tracked_isms': 0, 'keys': {}, 's_of': {}, 'pieces0': [], 'removed': [], 'start_t': None,
              'flag_t': None, 'coc_t': None, 'whole_t': None, 'gone_t': None, 'destroyed_t': None, 'coc_avail': False, 'whole_avail': False,
              'series': [], 'read_capped': False, 'L': float(sp.get_spline_length()), 's_touch': None,
              'has_end_collapsed0': bw_call(br, 'has_end_tile_collapsed'), 'isms_info': info,
              'noncolliding_pieces': sum(x['n'] for x in info if x['no_collision']),
              'first_real_t': None, 'refresh_t': None, 'pose': [], 'body': [], 'cost': [], 'origin': None}
        budget = int(self.O.get('bridge_max_read') or 6000)
        for i in use:
            if counts[i] > budget:
                st['read_capped'] = True
                continue
            keys = self.bridge_keys(isms[i], i)
            if keys is None:
                continue
            budget -= counts[i]
            st['keys'][i] = keys
            st['n_tracked_isms'] += 1
            for k, (cnt, pos) in keys.items():
                s = self.spline_s(sp, pos)
                st['s_of'][k] = s
                st['pieces0'] += [s] * cnt
        st['n_tracked0'] = len(st['pieces0'])
        return st

    def piece_boxes(self, br, centre, half_xy, z_lo, z_hi):
        """World AABBs (instance transform x the static mesh's local box) of the bridge's ISM instances that overlap a
        world box round centre: [(colliding, min, max, ism index)]. GetInstancesOverlappingBox narrows the instances
        (else all of an ISM up to bridge_max_read)."""
        out = []
        q = unreal.Box(bw_uvec((centre[0] - half_xy, centre[1] - half_xy, z_lo)), bw_uvec((centre[0] + half_xy, centre[1] + half_xy, z_hi)))
        try:
            q.is_valid = True
        except Exception:
            pass
        budget = int(self.O.get('bridge_max_read') or 6000)
        for i, c in enumerate(self.bridge_isms(br)):
            mesh = bw_get(c, 'static_mesh')
            if mesh is None:
                continue
            try:
                bb = mesh.get_bounding_box()
                lmin, lmax = bw_vec(bb.min), bw_vec(bb.max)
                coll = c.get_collision_enabled() != unreal.CollisionEnabled.NO_COLLISION
            except Exception:
                continue
            try:
                idx = list(c.get_instances_overlapping_box(q, True))
            except Exception:
                n = self.ism_count(c)
                idx = list(range(n)) if n <= budget else []
            for j in idx[:3000]:
                try:
                    r = c.get_instance_transform(j, True)
                    xf = r[1] if isinstance(r, tuple) else r
                    pts = [bw_vec(xf.transform_location(unreal.Vector(x, y, z))) for x in (lmin[0], lmax[0])
                           for y in (lmin[1], lmax[1]) for z in (lmin[2], lmax[2])]
                except Exception:
                    continue
                mn = tuple(min(p[k] for p in pts) for k in range(3))
                mx = tuple(max(p[k] for p in pts) for k in range(3))
                if mx[0] < centre[0] - half_xy or mn[0] > centre[0] + half_xy or mx[1] < centre[1] - half_xy or mn[1] > centre[1] + half_xy \
                        or mx[2] < z_lo or mn[2] > z_hi:
                    continue
                out.append((coll, mn, mx, i))
        return out

    def body_top_extra(self, rec):
        """How far the highest PA capsule reaches above J2's capsule centre (bones.capsules: centre z + radius, at the
        mesh's scale), without the padding; and J2's radius."""
        caps = self.B.get('capsules') or {}
        j2 = caps.get('J2_Midbody') or [0.0, 0.0, 200.0, 175.0, 170.0]
        sc = 1.0
        try:
            sc = max(abs(x) for x in bw_vec(rec['mesh'].get_world_transform().scale3d))
        except Exception:
            pass
        top = max((c[2] - j2[2] + c[3]) for c in caps.values()) if caps else 185.0
        return top * sc, j2[3] * sc

    def bridge_below_geom(self, br, sp, s_touch, rec):
        """stone_below: the deck point at s_touch, the walk colliders (colliding pieces) and the rock layers
        (NoCollision pieces) within bridge_below_search_cm of it; J2's capsule centre z from bw_below_depth (depth under
        the deck, padded body top >= bridge_below_walk_margin_cm under the lowest walk collider), and that J2's padded
        capsule overlaps a NoCollision piece there."""
        O = self.O
        P = bw_vec(sp.get_location_at_distance_along_spline(s_touch, unreal.SplineCoordinateSpace.WORLD))
        half = float(O['bridge_below_search_cm'])
        boxes = self.piece_boxes(br, P, half, P[2] - 2500.0, P[2] + 600.0)
        walk = [b for b in boxes if b[0]]
        rock = [b for b in boxes if b[0] is False]
        walk_bottom = min(b[1][2] for b in walk) if walk else None
        top, r2 = self.body_top_extra(rec)
        pad = float(self.ocfg(rec).get('bridge_pad') or 50.0)
        g = {'deck': bw_r(P), 'deck_z': round(P[2], 1), 'walk_pieces_near': len(walk), 'rock_pieces_near': len(rock),
             'walk_bottom_z': bw_r(walk_bottom), 'walk_bottom_under_deck_cm': bw_r(P[2] - walk_bottom) if walk_bottom is not None else None,
             'rock_z': [bw_r(min(b[1][2] for b in rock)), bw_r(max(b[2][2] for b in rock))] if rock else None,
             'body_top_extra_cm': bw_r(top), 'j2_radius_cm': bw_r(r2), 'padding_cm': pad, 'reason': None}
        if not rock:
            g['reason'] = 'no NoCollision piece within %.0f cm of the deck point %s (no rock layers to pass through)' % (half, bw_r(P, 0))
            return g
        z, why = bw_below_depth(P[2], walk_bottom, top, pad, float(O['bridge_below_walk_margin_cm']), float(O['bridge_below_depth_cm']),
                                float(O['bridge_below_min_cm']), float(O['bridge_below_max_cm']))
        if z is None:
            g['reason'] = why
            return g
        rr = r2 + pad
        hits = [b for b in rock if b[1][2] - rr <= z <= b[2][2] + rr and b[1][0] - rr <= P[0] <= b[2][0] + rr and b[1][1] - rr <= P[1] <= b[2][1] + rr]
        g.update({'j2_z': round(z, 1), 'depth_under_deck_cm': round(P[2] - z, 1), 'body_top_padded_z': round(z + top + pad, 1),
                  'walk_clearance_cm': bw_r(walk_bottom - (z + top + pad)) if walk_bottom is not None else None, 'rock_at_j2': len(hits)})
        if not hits:
            g['reason'] = 'no NoCollision piece at J2 (%.0f cm under the deck): the rock layers are at z %s' % (P[2] - z, g['rock_z'])
        return g

    def bridge_ends_key(self, br):
        """(sorted ((platform path, (q, r, s)) x 2) or None, (spline start, spline end) or None) of a bridge."""
        key = None
        pts = None
        try:
            e = br.get_ends()
            parts = []
            for nm in ('start', 'end'):
                end = getattr(e, nm, None)
                if end is None:
                    end = e.get_editor_property(nm)
                pl = end.platform
                t = end.tile
                parts.append((pl.get_path_name() if pl is not None else None, (int(t.x), int(t.y), int(t.z))))
            if all(p[0] for p in parts):
                key = tuple(sorted(parts))
        except Exception:
            pass
        try:
            sp = bw_get(br, 'bridge_spline')
            n = sp.get_number_of_spline_points()
            pts = (bw_vec(sp.get_location_at_spline_point(0, unreal.SplineCoordinateSpace.WORLD)),
                   bw_vec(sp.get_location_at_spline_point(n - 1, unreal.SplineCoordinateSpace.WORLD)))
        except Exception:
            pass
        return key, pts

    def bridge_end_tiles(self, br):
        """Per end: its platform, tile and whether a tile still stands within 1.3 hex radii of the end point."""
        out = []
        try:
            e = br.get_ends()
            for end in (e.start, e.end):
                pl = end.platform
                loc = bw_vec(end.location)
                if pl is None or not bw_valid(pl):
                    out.append({'platform': None, 'intact': None})
                    continue
                tiles = bw_ism_tiles(bw_get(pl, 'hex_pillars_ism'))
                sc = bw_vec(pl.get_actor_scale3d())
                hr = float(bw_get(pl, 'hex_radius', default=100.0) or 100.0) * max(abs(sc[0]), abs(sc[1]))
                out.append({'platform': pl.get_name(), 'tile': [int(end.tile.x), int(end.tile.y), int(end.tile.z)],
                            'intact': bw_near_tile(tiles, loc, 1.3 * hr) if tiles is not None else None})
        except Exception:
            pass
        return out

    def bridge_burrower(self):
        """The server Burrower to move: one whose player the harness still steers (MP: the client's), else any."""
        al = self.alive_burrowers('server')
        for rec in al:
            if self.target_pid(rec['actor']) not in self.free_pids and rec.get('mesh') is not None:
                return rec
        return al[0] if al else None

    def j2_offset(self, rec):
        """J2_Midbody's PA capsule centre (bones.capsules, component space) in the actor's local frame."""
        cs = tuple((self.B.get('capsules') or {}).get('J2_Midbody', [0.0, 0.0, 200.0])[:3])
        try:
            wpt = rec['mesh'].get_world_transform().transform_location(bw_uvec(cs))
            return bw_vec(rec['actor'].get_actor_transform().inverse_transform_location(wpt))
        except Exception:
            return (-830.0, 0.0, 13.0)

    def bridge_end_edges(self, br):
        """Both ends of a bridge as [(platform path, (q, r, s), Location = the edge midpoint)] from get_ends(); [] when
        unreadable."""
        out = []
        try:
            e = br.get_ends()
            for nm in ('start', 'end'):
                end = getattr(e, nm, None)
                if end is None:
                    end = e.get_editor_property(nm)
                pl, t, loc = end.platform, end.tile, end.location
                out.append((pl.get_path_name() if pl is not None else None, (int(t.x), int(t.y), int(t.z)),
                            bw_vec(loc) if loc is not None else None))
        except Exception:
            return []
        return out

    def server_platform_paths(self):
        """{path name: actor} of every AMyHexPlatform in the server world now (no cache)."""
        out = {}
        try:
            for p in unreal.GameplayStatics.get_all_actors_of_class(self.sw, unreal.MyHexPlatform):
                try:
                    out[p.get_path_name()] = p
                except Exception:
                    continue
        except Exception:
            self.err('server_platforms')
        return out

    def path_ends(self):
        """[(spawner, end point, spline length)] of the server world's path spawners."""
        out = []
        for p in self.paths:
            try:
                if not bw_valid(p):
                    continue
                sp = p.get_path_spline()
                n = sp.get_number_of_spline_points()
                out.append((p, bw_vec(sp.get_location_at_spline_point(n - 1, unreal.SplineCoordinateSpace.WORLD)), float(sp.get_spline_length())))
            except Exception:
                continue
        return out

    def bcost(self, b):
        """{'last_ms', 'max_ms', 'count'} of a server Burrower's bridge-check timing (None each on a build without them);
        names resolved once."""
        N = self.bcost_names
        if N is None:
            if not bw_valid(b):
                return {'last_ms': None, 'max_ms': None, 'count': None}
            N = self.bcost_names = {}
            for k, cands in BW_BRIDGE_COST.items():
                N[k] = next((n for n in cands if bw_get(b, n) is not None), False)
            self.R['bridge_cost_props'] = dict(N)
        out = {}
        for k, n in N.items():
            v = bw_get(b, n) if n else None
            try:
                out[k] = float(v) if v is not None else None
            except Exception:
                out[k] = None
        return out

    def bridge_cost_sample(self):
        """Orbit variant, every second: each server Burrower's BridgeCheckLastMs / MaxMs / Count when the count moved
        (series 'bridge_check': [t, name, last_ms, max_ms, count, phase])."""
        ser = self.R['series'].setdefault('bridge_check', [])
        for rec in self.alive_burrowers('server'):
            try:
                v = self.bcost(rec['actor'])
            except Exception:
                continue
            if v.get('count') is None or v['count'] == rec.get('bc_count'):
                continue
            rec['bc_count'] = v['count']
            if len(ser) < 600:
                ser.append([round(self.now, 2), rec['name'], bw_r(v['last_ms'], 4), bw_r(v['max_ms'], 4), int(v['count']), self.phase])

    def s_begin(self):
        self.orbit_debug(False)
        cls = bw_load_cls('MyHexBridge', BW_BRIDGE_CLASS)
        self.SB = {'t0': self.now, 'cls': cls, 'kinds': list(self.O.get('bridge_kinds') or []), 'tests': [], 'cur': None,
                   'pre': {'server': set(), 'client': set()}, 'new': [], 'new_by': {}, 'reason': None, 'evaluated': False,
                   'pre_platforms': set(), 'rebuild': {}}
        if cls is None:
            self.SB['reason'] = 'the AMyHexBridge class is not in this build (%s)' % BW_BRIDGE_CLASS
            self.safe_eval('s_bridge_collapse', self.eval_bridges)
            self.orbit_next_part()
            return
        for role, w in (('server', self.sw), ('client', self.cw)):
            if w is not None:
                self.SB['pre'][role] = set(b.get_path_name() for b in self.world_bridges(w))
        self.SB['pre_counts'] = dict((k, len(v)) for k, v in self.SB['pre'].items())
        self.SB['pre_platforms'] = set(self.server_platform_paths().keys())
        self.s_next_kind()

    def s_next_kind(self):
        SB = self.SB
        if not SB['kinds']:
            SB['cur'] = None
            self.s_rebuild_begin()
            return
        kind = SB['kinds'].pop(0)
        try:
            T = self.bridge_pick(kind)
            if not T.get('reason'):
                self.bridge_teleport(T)
        except Exception:
            self.err('bridge_pick')
            T = {'kind': kind, 'reason': 'script error while picking / teleporting (see errors): %s' % traceback.format_exc().strip().splitlines()[-1][:200]}
        SB['tests'].append(T)
        SB['cur'] = T
        if T.get('reason'):
            self.line('WARN', 's_bridge_collapse %s: %s' % (kind, T['reason']))
        self.set_phase('bridge_' + kind)

    def bridge_pick(self, kind):
        """An intact bridge of the kind ('stone' / 'stone_below' = bIsBottomBridge), not tested yet: not collapsing, end
        tiles up, PCG pieces on the server (and on its client copy, matched by the spline end points within
        bridge_match_cm), at least bridge_min_len_cm long; preferred in this order: a client copy, >= bridge_clear_cm
        from every other server Burrower (and its circle), >= bridge_min_jump_cm from the Burrower that is moved (the anim
        trail restarts on a jump > 20 m), within bridge_front_cm of a path end (the forced planner batch then lands next to
        it), nearest that end. stone_below: the first of those (up to 4) with rock layers under its deck and room under the
        walk colliders (bridge_below_geom)."""
        O = self.O
        want_bottom = kind in ('stone', 'stone_below')
        T = {'kind': kind, 'want_bottom': want_bottom, 'reason': None}
        rec = self.bridge_burrower()
        if rec is None:
            T['reason'] = 'no living server Burrower to move'
            return T
        b = rec['actor']
        bl = bw_vec(b.get_actor_location())
        tested = set(x.get('name') for x in self.SB.get('tests', []) if x.get('name'))
        others = []
        for o in self.alive_burrowers('server'):
            if o['key'] == rec['key']:
                continue
            try:
                ol = bw_vec(o['actor'].get_actor_location())
                m = self.oprop(o['actor'], 'mode')
                others.append((ol, self.oprop(o['actor'], 'centre') if m else None, self.oprop(o['actor'], 'radius') if m else None))
            except Exception:
                continue
        cl = []
        for cb in (self.world_bridges(self.cw) if self.cw is not None else []):
            try:
                cl.append((cb, self.bridge_ends_key(cb)[1]))
            except Exception:
                continue
        ends = self.path_ends()
        tol = float(O['bridge_match_cm'])
        cands = []
        n_kind = 0
        for br in self.world_bridges(self.sw):
            try:
                if not bw_valid(br) or bool(bw_get(br, 'is_bottom_bridge', default=False)) != want_bottom:
                    continue
                n_kind += 1
                if br.get_name() in tested or self.bridge_collapsing(br) or bw_call(br, 'has_end_tile_collapsed', default=False):
                    continue
                sp = bw_get(br, 'bridge_spline')
                L = float(sp.get_spline_length())
                if L < float(O['bridge_min_len_cm']):
                    continue
                total = sum(self.ism_count(c) for c in self.bridge_isms(br))
                if total <= 0:
                    continue
                mid = bw_vec(sp.get_location_at_distance_along_spline(0.5 * L, unreal.SplineCoordinateSpace.WORLD))
                clear = 1e9
                for ol, c, R in others:
                    clear = min(clear, bw_len(bw_sub(mid, ol)))
                    if c is not None and R:
                        clear = min(clear, abs(bw_dist_h(mid, c) - R))
                key, pts = self.bridge_ends_key(br)
                cb = None
                if self.cw is not None:
                    for x, xp in cl:
                        if bw_pts_match(pts, xp, tol):
                            cb = x
                            break
                c_total = sum(self.ism_count(c) for c in self.bridge_isms(cb)) if cb is not None else None
                ok_client = self.cw is None or (cb is not None and c_total > 0)
                jump = bw_len(bw_sub(mid, bl))
                dend = min([bw_dist_h(mid, e[1]) for e in ends] or [1e9])
                cands.append({'ok_client': ok_client, 'ok_clear': clear >= float(O['bridge_clear_cm']), 'ok_jump': jump >= float(O['bridge_min_jump_cm']),
                              'ok_front': dend <= float(O['bridge_front_cm']), 'dend': dend,
                              'clear': clear, 'br': br, 'sp': sp, 'L': L, 'mid': mid, 'total': total, 'key': key, 'pts': pts, 'cb': cb,
                              'c_total': c_total, 'jump': jump})
            except Exception:
                self.err('bridge_candidate')
        if not cands:
            T['reason'] = 'no untested intact %s bridge (is_bottom_bridge %s) in the server world: %d of that kind, all tested, collapsing / collapsed, shorter than %.0f cm or without PCG pieces' % (
                kind, want_bottom, n_kind, float(O['bridge_min_len_cm']))
            return T
        cands.sort(key=lambda c: (c['ok_client'], c['ok_clear'], c['ok_jump'], c['ok_front'], -c['dend']), reverse=True)
        c = cands[0]
        if kind == 'stone_below':
            tried = []
            c = None
            for x in cands[:4]:
                g = self.bridge_below_geom(x['br'], x['sp'], 0.5 * x['L'], rec)
                tried.append([x['br'].get_name(), g.get('reason') or 'ok'])
                if not g.get('reason'):
                    c = x
                    T['below_pick'] = g
                    break
            T['below_tried'] = tried
            if c is None:
                T['reason'] = 'no stone bridge with rock layers under its deck and room under its walk colliders: %s' % tried
                return T
        br = c['br']
        T.update({'name': br.get_name(), 'is_bottom': want_bottom, 'L': round(c['L'], 1), 'mid': bw_r(c['mid']), 'pieces_server': c['total'],
                  'pieces_client': c['c_total'], 'client_found': c['cb'] is not None, 'clearance_cm': bw_r(min(c['clear'], 1e9)),
                  'jump_cm': bw_r(c['jump']), 'path_end_dist_cm': bw_r(c['dend']), 'candidates': len(cands), 'of_kind': n_kind,
                  'burrower': rec['name'], 'burrower_pid': self.target_pid(b), 'collapse_mode': str(bw_get(br, 'collapse_mode')),
                  'collapse_speed': float(bw_get(br, 'collapse_speed', default=1500.0) or 1500.0),
                  'jitter': float(bw_get(br, 'collapse_jitter', default=0.15) or 0.0),
                  'destroy_delay': bw_get(br, 'destroy_delay'),
                  'ends': {'server': [repr(c['key']), bw_r(c['pts'][0]) if c['pts'] else None, bw_r(c['pts'][1]) if c['pts'] else None]},
                  'warn_pick': [x for x, ok in (('no client copy with pieces', c['ok_client']), ('another Burrower within %.0f cm' % float(O['bridge_clear_cm']), c['ok_clear']),
                                                ('jump under %.0f cm' % float(O['bridge_min_jump_cm']), c['ok_jump']),
                                                ('%.0f cm from the nearest path end (bridge_front_cm %.0f)' % (c['dend'], float(O['bridge_front_cm'])), c['ok_front'])) if not ok]})
        T['_actor'] = br
        T['_sp'] = c['sp']
        T['_cactor'] = c['cb']
        T['_rec'] = rec
        T['_ends'] = {'server': (c['key'], c['pts'])}
        T['_edges'] = {'server': self.bridge_end_edges(br)}
        T['_end_platforms'] = []
        try:
            e = br.get_ends()
            T['_end_platforms'] = [x for x in (e.start.platform, e.end.platform) if x is not None]
        except Exception:
            pass
        if c['cb'] is not None:
            T['_ends']['client'] = self.bridge_ends_key(c['cb'])
            T['_edges']['client'] = self.bridge_end_edges(c['cb'])
        return T

    def bridge_teleport(self, T):
        """Snapshot both copies, then teleport the Burrower (server) so its J2_Midbody capsule centre sits bridge_body_dz
        above the deck point halfway along the spline (snapped to the nearest tracked piece when that is more than
        bridge_snap_cm away) - stone_below: bridge_below_geom's depth under it, inside the rock layers and clear of the
        walk colliders - the body across the deck (bridge_place 'across': facing the horizontal normal, so the head and
        the rotor hang 8 m out to the side, far from the end tiles; 'along': facing the bridge), pitch 0, movement
        stopped. The server mesh's tick option is left as it is (orbit.server_default_tick)."""
        O = self.O
        br, sp, L = T['_actor'], T['_sp'], float(T['L'])
        rec = T['_rec']
        b = rec['actor']
        s_touch = 0.5 * L
        P = bw_vec(sp.get_location_at_distance_along_spline(s_touch, unreal.SplineCoordinateSpace.WORLD))
        tan = bw_vec(sp.get_direction_at_distance_along_spline(s_touch, unreal.SplineCoordinateSpace.WORLD))
        st_s = self.bridge_snapshot(br, sp)
        near = None
        for i, keys in st_s['keys'].items():
            for k, (cnt, pos) in keys.items():
                d = bw_len(bw_sub(pos, P))
                if near is None or d < near[0]:
                    near = (d, pos)
        T['nearest_piece_cm'] = bw_r(near[0]) if near else None
        if near is not None and near[0] > float(O['bridge_snap_cm']):
            P = near[1]
            s_touch = self.spline_s(sp, P)
            T['snapped_to_piece'] = True
        th = bw_norm((tan[0], tan[1], 0.0))
        if bw_len(th) < 0.5:
            th = (1.0, 0.0, 0.0)
        nrm = (-th[1], th[0], 0.0)
        if T['kind'] == 'stone_below':
            g = self.bridge_below_geom(br, sp, s_touch, rec)
            T['below'] = g
            if g.get('reason'):
                T['reason'] = 'stone_below at %.0f cm along %s: %s' % (s_touch, T['name'], g['reason'])
                return
            Pz = (P[0], P[1], float(g['j2_z']))
        else:
            Pz = bw_add(P, (0.0, 0.0, float(O['bridge_body_dz'])))
        face = th if O.get('bridge_place') == 'along' else nrm
        yaw = math.degrees(math.atan2(face[1], face[0]))
        off = self.j2_offset(rec)
        loc = bw_sub(Pz, bw_rotz(yaw, off))
        st_s['s_touch'] = s_touch
        T['roles'] = {'server': st_s}
        cb = T.get('_cactor')
        if cb is not None and bw_valid(cb):
            try:
                csp = bw_get(cb, 'bridge_spline')
                st_c = self.bridge_snapshot(cb, csp)
                st_c['s_touch'] = self.spline_s(csp, P)
                T['roles']['client'] = st_c
            except Exception:
                self.err('bridge_client_snapshot')
        T['end_tiles_before'] = self.bridge_end_tiles(br)
        T.update({'s_touch': round(s_touch, 1), 'P': Pz, 'deck_point': bw_r(P), 'tangent': th, 'normal': nrm, 'yaw': round(yaw, 1), 'place': O.get('bridge_place'),
                  'j2_local_offset': bw_r(off), 'tp_from': bw_r(bw_vec(b.get_actor_location())), 'tp_loc': bw_r(loc)})
        T['_j2_off'] = off
        T['tick_before_tp'], T['rendered_before_tp'] = self.tick_state(rec)
        T['tick_forced_by_harness'] = rec.get('tick_forced')
        T['tick_class_default'] = rec.get('tick_option_before')
        T['cost_before'] = self.bcost(b)
        # batches seen so far (the log read now), so s knows which ran after this collapse
        try:
            self.scan_log(final=True)
        except Exception:
            self.err('scan_log')
        T['batches_before'] = len(self.batches)
        b.set_actor_location_and_rotation(bw_uvec(loc), unreal.Rotator(roll=0.0, pitch=0.0, yaw=yaw), False, True)
        try:
            cmc = b.get_component_by_class(unreal.CharacterMovementComponent)
            if cmc:
                cmc.stop_movement_immediately()
        except Exception:
            self.err('bridge_stop')
        T['tp_t'] = self.now
        T['j2_after_tp'] = bw_r(self.bone_world(rec, 'J2_Midbody'))
        T['actor_after_tp'] = bw_r(bw_vec(b.get_actor_location()))
        self.event('bridge_teleport', bridge_kind=T['kind'], bridge=T['name'], burrower=rec['name'], loc=T['tp_loc'], yaw=T['yaw'],
                   deck=bw_r(P), body=bw_r(Pz), length=T['L'], s_touch=T['s_touch'], pieces=st_s['total0'], tracked=st_s['n_tracked0'],
                   noncolliding=st_s['noncolliding_pieces'], client=('client' in T['roles']), tick=T['tick_before_tp'])
        self.line('INFO', 's_bridge_collapse %s: %s (%.0f cm, %d pieces, %d tracked, %d NoCollision) touched by %s, J2 at %s (deck %s; yaw %.0f, from %s, %s cm away; server mesh %s)' % (
            T['kind'], T['name'], L, st_s['total0'], st_s['n_tracked0'], st_s['noncolliding_pieces'], rec['name'], bw_r(Pz, 0), bw_r(P, 0), yaw,
            T['tp_from'], T['jump_cm'], T['tick_before_tp']))

    def bridge_track(self, role, T):
        """Every frame: which tracked pieces went when, by this copy's own ISMs (re-read only when an ISM's count changes)
        or only with the actor (destroyed: the rest is credited then, flagged); the first own removal (the judged start);
        IsCollapsingOrCollapsed / bWholeCollapse (flags, reported); all gone. Server: the moved Burrower's tick option,
        WasRecentlyRendered, its J2 height and the bridge-check timing for bridge_pose_track_s, WholeCollapseOrigin."""
        st = T['roles'].get(role)
        if not st:
            return
        rel = self.now - T['tp_t']
        br = st['actor']
        if role == 'server':
            self.bridge_track_body(T, st, rel)
        if not bw_valid(br):
            if st['gone_t'] is None:
                st['gone_t'] = rel
                st['destroyed_t'] = rel
                for i, keys in st['keys'].items():
                    for k, (cnt, pos) in keys.items():
                        st['removed'] += [(st['s_of'][k], rel, True)] * cnt
                    st['keys'][i] = {}
                if st['flag_t'] is None:
                    st['flag_t'] = rel
                st['total'] = 0
            return
        coc = self.bridge_collapsing(br)
        if coc is not None:
            st['coc_avail'] = True
            if coc and st['coc_t'] is None:
                st['coc_t'] = rel
        wh = bw_get(br, 'whole_collapse', 'bWholeCollapse')
        if wh is not None:
            st['whole_avail'] = True
            if wh and st['whole_t'] is None:
                st['whole_t'] = rel
        if (coc or wh) and st['origin'] is None:
            o = bw_get(br, 'whole_collapse_origin', 'WholeCollapseOrigin')
            if o is not None:
                try:
                    st['origin'] = bw_r(bw_vec(o))
                except Exception:
                    pass
        total = 0
        for i, c in enumerate(st['isms']):
            n = self.ism_count(c)
            total += n
            if n != st['counts'][i] and i in st['keys']:
                new = (self.bridge_keys(c, i) if n > 0 else {}) or {}
                for k, (cnt, pos) in st['keys'][i].items():
                    left = new.get(k, [0])[0]
                    if cnt > left:
                        st['removed'] += [(st['s_of'][k], rel, False)] * (cnt - left)
                        if st['first_real_t'] is None:
                            st['first_real_t'] = rel
                st['keys'][i] = dict((k, v) for k, v in new.items() if k in st['s_of'])
            st['counts'][i] = n
        if total < st['total0'] and st['first_real_t'] is None:
            st['first_real_t'] = rel        # an untracked ISM lost pieces first
        if st['flag_t'] is None and (coc or wh):
            st['flag_t'] = rel
        st['start_t'] = st['first_real_t']
        if total == 0 and st['gone_t'] is None:
            st['gone_t'] = rel
        st['total'] = total
        if len(st['series']) < 120 and (not st['series'] or rel - st['series'][-1][0] >= 0.1 or total != st['series'][-1][1]):
            st['series'].append([round(rel, 2), total, bool(coc) if coc is not None else None, bool(wh) if wh is not None else None])

    def bridge_track_body(self, T, st, rel):
        """Server, the moved Burrower: tick option / rendered / J2 capsule centre z (actor transform x the J2 offset: what
        the pose would be without the wave) every frame for bridge_pose_track_s (or until 0.5 s after the start), and the
        bridge-check timing whenever its count moves."""
        rec = T.get('_rec') or {}
        b = rec.get('actor')
        if not bw_valid(b):
            return
        lim = max(float(self.O.get('bridge_pose_track_s') or 2.0), (st['first_real_t'] + 0.5) if st['first_real_t'] is not None else 0.0)
        if rel <= lim and len(st['pose']) < 200:
            tick, rendered = self.tick_state(rec)
            try:
                j2 = bw_vec(b.get_actor_transform().transform_location(bw_uvec(T.get('_j2_off') or (-830.0, 0.0, 13.0))))
            except Exception:
                j2 = None
            st['pose'].append([round(rel, 3), tick, rendered, bw_r(j2[2]) if j2 else None])
            if tick == BW_REFRESH_BONES and st['refresh_t'] is None:
                st['refresh_t'] = rel
            elif (st['refresh_t'] is not None and st.get('back_t') is None and tick and tick != BW_REFRESH_BONES
                  and tick == T.get('tick_class_default')):
                # the C++ switch off (the touched bridge is no longer live; 1 s hold): the option of the switch-on back
                st['back_t'] = rel
        v = self.bcost(b)
        if v.get('count') is not None and (not st['cost'] or st['cost'][-1][2] != v['count']) and len(st['cost']) < 200:
            st['cost'].append([round(rel, 3), v['last_ms'], v['count'], v['max_ms']])

    def bridge_tick(self):
        SB = self.SB
        if not SB or SB.get('evaluated') or SB.get('reason'):
            return
        for T in SB['tests']:
            if T.get('reason') or 'roles' not in T:
                continue
            for role in list(T['roles'].keys()):
                try:
                    self.bridge_track(role, T)
                except Exception:
                    self.err('bridge_track')
        if self.due('bridge_new', 0.5):
            self.bridge_new_scan()

    def bridge_new_scan(self):
        """AMyHexBridge actors that were not there when the bridges part began; per tested kind, the new bridge's ends
        that sit on the collapsed one's end edges (same platform + tile + Location within bridge_edge_tol_cm: 'edge',
        what NotifyBridgeCollapsing blocks) or only on the same tile ('tile', another side: allowed); without readable
        ends, both spline end points within bridge_edge_tol_cm of the collapsed one's."""
        SB = self.SB
        tol = float(self.O['bridge_edge_tol_cm'])
        RB = SB.get('rebuild') or {}
        for role, w in (('server', self.sw), ('client', self.cw)):
            if w is None:
                continue
            for br in self.world_bridges(w):
                try:
                    p = br.get_path_name()
                except Exception:
                    continue
                if p in SB['pre'][role]:
                    continue
                ent = SB['new_by'].get((role, p))
                if ent is None:
                    ent = SB['new_by'][(role, p)] = {'role': role, 'name': br.get_name(), 'first_seen_s': round(self.now - SB['t0'], 2),
                                                     'first_seen_t': round(self.now, 2), 'phase': self.phase,
                                                     'after_rebuild_start': bool(RB.get('t0') is not None and self.now >= RB['t0']),
                                                     'is_bottom': bw_get(br, 'is_bottom_bridge'), 'matches': [], 'edge_hits': {}, 'tile_hits': {}}
                    SB['new'].append(ent)
                try:
                    key, pts = self.bridge_ends_key(br)
                    edges = self.bridge_end_edges(br)
                    ent['ends'] = [[e[0], list(e[1]), bw_r(e[2])] for e in edges] or [repr(key), bw_r(pts[0]) if pts else None, bw_r(pts[1]) if pts else None]
                    m = set(ent['matches'])
                    for T in SB['tests']:
                        old = (T.get('_edges') or {}).get(role)
                        hits = bw_edge_hits(edges, old, tol) if (edges and old) else []
                        if not edges or not old:
                            te = (T.get('_ends') or {}).get(role)
                            if te and pts and te[1] and any(bw_len(bw_sub(a, c)) <= tol for a in pts for c in te[1]):
                                hits = [{'kind': 'edge', 'platform': None, 'tile': None, 'dist_cm': None, 'by': 'spline end points'}]
                        eh = [h for h in hits if h['kind'] == 'edge']
                        th = [h for h in hits if h['kind'] == 'tile']
                        if eh:
                            m.add(T['kind'])
                            ent['edge_hits'][T['kind']] = eh
                        if th:
                            ent['tile_hits'][T['kind']] = th
                    if m and not ent['matches']:
                        self.line('WARN', 's_bridge_collapse: a new %s bridge %s on an end edge of the collapsed %s one' % (role, ent['name'], sorted(m)))
                    ent['matches'] = sorted(m)
                except Exception:
                    self.err('bridge_new')

    def ph_bridge(self):
        T = self.SB.get('cur')
        if T is None or T.get('reason') or 'roles' not in T:
            self.s_next_kind()
            return
        O = self.O
        rel = self.now - T['tp_t']
        gone = all(st.get('gone_t') is not None for st in T['roles'].values())
        started = T['roles']['server'].get('start_t')
        if ((gone and rel >= 0.5) or rel >= float(O['bridge_observe_max_s'])
                or (started is None and rel >= float(O['bridge_start_s']) + float(O['bridge_client_extra_s']) + 1.0)):
            self.s_next_kind()

    # ---- the forced planner batch (no-rebuild check)

    def s_rebuild_begin(self):
        """After the last bridge case: force a planner batch (orbit.bridge_rebuild 'extend' / 'fly'), so 'no new bridge on
        the collapsed bridges' end edges' has something to judge; batches = the LogHexBridgeSubsystem 'Bridged ...' lines
        read after this point."""
        SB = self.SB
        O = self.O
        try:
            self.scan_log(final=True)
        except Exception:
            self.err('scan_log')
        RB = SB['rebuild'] = {'mode': O.get('bridge_rebuild'), 't0': self.now, 'batches_before': len(self.batches), 'extended_t': None,
                              'method': None, 'spawner': None, 'path_len0': {}, 'batch_t': None, 'batch': None, 'reason': None,
                              'force_t': None}
        tested = [T for T in SB['tests'] if not T.get('reason') and 'tp_t' in T]
        if not RB['mode'] or not tested:
            RB['reason'] = 'not forced (orbit.bridge_rebuild %s)' % RB['mode'] if not RB['mode'] else 'no bridge was touched'
            self.set_phase('bridge_watch')
            return
        for p, e, L in self.path_ends():
            RB['path_len0'][p.get_path_name()] = L
        if RB['mode'] == 'fly':
            RB['fly_t0'] = self.now
            self.line('INFO', 's: the steered players fly their lane at %.0f cm/s until a path grows (max %.0f s)' % (
                float(O['bridge_rebuild_fly_speed']), float(O['bridge_rebuild_fly_max_s'])))
        else:
            self.rebuild_extend('extend')
        self.set_phase('bridge_rebuild')

    def rebuild_flying(self):
        RB = (self.SB or {}).get('rebuild') or {}
        return self.phase == 'bridge_rebuild' and RB.get('mode') == 'fly' and RB.get('method') is None

    def rebuild_extend(self, why):
        """AMyHexPathSpawner::ExtendPath on the spawner whose path end is nearest the tested bridges."""
        RB = self.SB['rebuild']
        mids = [T['mid'] for T in self.SB['tests'] if not T.get('reason') and T.get('mid')]
        best = None
        for p, e, L in self.path_ends():
            d = min([bw_dist_h(e, m) for m in mids] or [0.0])
            if best is None or d < best[0]:
                best = (d, p)
        RB['force_t'] = self.now
        if best is None or not bw_has(best[1], 'extend_path'):
            RB['reason'] = 'no AMyHexPathSpawner with ExtendPath in the server world'
            RB['method'] = 'none'
            return False
        try:
            best[1].extend_path()
        except Exception:
            self.err('extend_path')
            RB['reason'] = 'ExtendPath raised (see errors)'
            RB['method'] = 'none'
            return False
        RB['method'] = 'ExtendPath (%s)' % why
        RB['spawner'] = best[1].get_name()
        RB['spawner_end_to_bridges_cm'] = bw_r(best[0])
        self.event('path_extend', spawner=RB['spawner'], why=why, end_to_bridges_cm=RB['spawner_end_to_bridges_cm'])
        self.line('INFO', 's: ExtendPath on %s (its end %.0f cm from the nearest tested bridge; %s) to make the planner run a batch' % (
            RB['spawner'], best[0], why))
        return True

    def ph_bridge_rebuild(self):
        SB = self.SB
        RB = SB['rebuild']
        O = self.O
        if self.due('rebuild_scan', 0.5):
            try:
                self.scan_log(final=True)
            except Exception:
                self.err('scan_log')
        if RB['extended_t'] is None:
            for p, e, L in self.path_ends():
                L0 = RB['path_len0'].get(p.get_path_name())
                if L0 is not None and L > L0 + 1.0:
                    RB['extended_t'] = self.now
                    RB['extended_by'] = p.get_name()
                    RB['path_growth_cm'] = round(L - L0)
                    self.event('path_grew', spawner=p.get_name(), growth_cm=RB['path_growth_cm'])
                    break
        if RB['mode'] == 'fly' and RB['method'] is None:
            if RB['extended_t'] is not None:
                RB['method'] = 'fly'
                RB['force_t'] = self.now
            elif self.pt() >= float(O['bridge_rebuild_fly_max_s']):
                if O.get('bridge_rebuild_extend_fallback'):
                    self.rebuild_extend('no path grew in %.0f s of flying' % float(O['bridge_rebuild_fly_max_s']))
                else:
                    RB['method'] = 'none'
                    RB['reason'] = 'the players flew %.0f s and no path grew' % float(O['bridge_rebuild_fly_max_s'])
            if RB['method'] is None:
                return
        new = self.batches[RB['batches_before']:]
        if new and RB['batch_t'] is None:
            RB['batch_t'] = self.now
            RB['batch'] = new[0]
            self.event('planner_batch', batch=new[0])
            self.line('INFO', 's: planner batch after the collapses: %s' % (new[0].get('line') or '')[:220])
        if RB['batch_t'] is None and not self.log_file:
            fresh = [e for e in SB['new'] if e.get('after_rebuild_start') and e['role'] == 'server']
            if fresh:
                RB['batch_t'] = self.now
                RB['batch'] = {'inferred_from_new_bridges': len(fresh)}
        if RB['batch_t'] is not None or RB.get('reason') or self.now - (RB['force_t'] or RB['t0']) >= float(O['bridge_rebuild_wait_s']):
            if RB['batch_t'] is None and not RB.get('reason'):
                RB['reason'] = 'no planner batch within %.0f s of %s' % (float(O['bridge_rebuild_wait_s']), RB['method'])
            self.set_phase('bridge_watch')

    def ph_bridge_watch(self):
        ends = []
        for T in self.SB['tests']:
            if T.get('reason') or 'tp_t' not in T:
                continue
            st = T['roles']['server'].get('start_t')
            ends.append(T['tp_t'] + (st if st is not None else 0.0) + float(self.O['bridge_watch_s']))
        RB = self.SB.get('rebuild') or {}
        if RB.get('batch_t') is not None:
            ends.append(RB['batch_t'] + float(self.O.get('bridge_rebuild_after_s') or 0.0))
        if not ends or self.now >= max(ends):
            self.safe_eval('s_bridge_collapse', self.eval_bridges)
            self.orbit_next_part()

    # ---- s judgement

    def bridge_judge(self, T, role):
        """One bridge copy, judged on its OWN collapse (pieces its ISMs removed; pieces that only went with the actor are
        'credited at destroy'): started = the first own removal within bridge_start_s of the touch (+ bridge_client_extra_s
        on the client); every piece gone (own or destroyed) by start + the front's reach (farther end / CollapseSpeed +
        CollapseJitter) + bridge_gone_margin_s; the order (bw_bridge_order on the own removals: the touch band no later than
        the end bands); each end band: server >= bridge_end_gone_frac gone (its destroy only follows its own last frame),
        client >= 1 own removal (the front reached that end itself) and >= bridge_end_gone_frac own (FAIL with a
        DestroyDelay > 0, else WARN: the server destroys it when its own front is through); client: >=
        bridge_client_own_min_frac of all tracked pieces by its own collapse, else FAIL (most only went with the actor);
        IsCollapsingOrCollapsed / bWholeCollapse true when this build has them (reported times are flags only)."""
        O = self.O
        st = T['roles'][role]
        L = st['L']
        s_touch = st['s_touch'] if st.get('s_touch') is not None else 0.5 * L
        real = [(s, t) for s, t, d in st['removed'] if not d]
        n_dest = sum(1 for x in st['removed'] if x[2])
        n0 = st['n_tracked0']
        own_frac = (len(real) / float(n0)) if n0 else None
        args = (L, s_touch, float(O['bridge_end_frac']), float(O['bridge_touch_frac']), float(O['bridge_order_tol_s']), float(O['bridge_order_min_spread_s']))
        order = bw_bridge_order(st['pieces0'], real, *args)
        order_all = bw_bridge_order(st['pieces0'], [(s, t) for s, t, d in st['removed']], *args)
        reach = max(s_touch, L - s_touch) / max(float(T.get('collapse_speed') or 1500.0), 1.0) + float(T.get('jitter') or 0.0)
        start_lim = float(O['bridge_start_s']) + (float(O['bridge_client_extra_s']) if role == 'client' else 0.0)
        start = st['first_real_t']
        r = {'pieces_total0': st['total0'], 'pieces_left': st['total'], 'tracked0': n0, 'tracked_isms': st['n_tracked_isms'],
             'isms': st['n_isms'], 'tracked_colliding_only': st['use_colliding'], 'read_capped': st['read_capped'],
             'noncolliding_pieces': st.get('noncolliding_pieces'), 'isms_info': st.get('isms_info'),
             'started_after_s': bw_r(start, 3), 'flag_after_s': bw_r(st['flag_t'], 3), 'is_collapsing_after_s': bw_r(st['coc_t'], 3),
             'whole_collapse_after_s': bw_r(st['whole_t'], 3), 'gone_after_s': bw_r(st['gone_t'], 3), 'destroyed_after_s': bw_r(st['destroyed_t'], 3),
             'own_removed': len(real), 'credited_at_destroy': n_dest, 'own_frac': bw_r(own_frac, 3),
             'is_collapsing_available': st['coc_avail'], 'whole_collapse_readable': st['whole_avail'], 'front_reach_s': round(reach, 3),
             'length_cm': round(L), 's_touch_cm': round(s_touch), 'start_limit_s': start_lim, 'order': order, 'order_incl_destroy': order_all,
             'whole_collapse_origin': st.get('origin'), 'has_end_tile_collapsed_before': st.get('has_end_collapsed0'),
             'destroy_delay': T.get('destroy_delay'),
             'series_cols': ['t', 'pieces', 'IsCollapsingOrCollapsed', 'bWholeCollapse'], 'series': st['series'][:60]}
        f, w = [], []
        tag = '%s %s %s' % (T['kind'], role, T.get('name'))
        if not n0:
            w.append('%s: no tracked pieces (none read)' % tag)
        if start is None:
            if st['flag_t'] is not None or st['destroyed_t'] is not None:
                f.append('%s: none of its own pieces went (flags at %s s, actor destroyed at %s s): it did not collapse itself' % (
                    tag, bw_r(st['flag_t'], 2), bw_r(st['destroyed_t'], 2)))
            else:
                f.append('%s: no collapse in the %.1f s after the touch' % (tag, self.now - T['tp_t']))
        else:
            if start > start_lim:
                f.append('%s: its own collapse started %.2f s after the touch (max %.1f)' % (tag, start, start_lim))
            deadline = start + reach + float(O['bridge_gone_margin_s'])
            r['gone_deadline_s'] = round(deadline, 3)
            if st['gone_t'] is None:
                f.append('%s: %d of %d pieces still there %.1f s after the touch (the front needs %.2f s)' % (tag, st['total'], st['total0'], self.now - T['tp_t'], reach))
            elif st['gone_t'] > deadline:
                f.append('%s: the last piece went %.2f s after the touch (max %.2f)' % (tag, st['gone_t'], deadline))
        if role == 'client' and n0 and own_frac is not None and own_frac < float(O['bridge_client_own_min_frac']):
            f.append('%s: only %d of %d pieces went by its own collapse, %d only with the actor (destroyed %s s after the touch; min %.0f %% own)' % (
                tag, len(real), n0, n_dest, bw_r(st['destroyed_t'], 2), 100.0 * float(O['bridge_client_own_min_frac'])))
        dd = T.get('destroy_delay')
        for band in ('start', 'end'):
            ob = order[band]
            if not ob['n0']:
                continue
            if role == 'server':
                oa = order_all[band]
                if oa['frac'] is None or oa['frac'] < float(O['bridge_end_gone_frac']):
                    f.append('%s: only %s of the %d pieces at its %s end went' % (tag, oa['frac'], ob['n0'], band))
            elif ob['gone'] == 0:
                f.append('%s: its own front never reached the %s end (0 of %d own removals there; %d pieces went with the actor)' % (
                    tag, band, ob['n0'], n_dest))
            elif ob['frac'] < float(O['bridge_end_gone_frac']):
                msg = '%s: %s of the %d pieces at its %s end went by its own collapse before the destroy (min %s)' % (
                    tag, ob['frac'], ob['n0'], band, O['bridge_end_gone_frac'])
                try:
                    has_delay = dd is not None and float(dd) > 0.0
                except Exception:
                    has_delay = False
                if has_delay:
                    f.append(msg)
                else:
                    w.append(msg + ' (DestroyDelay %s: the server destroys the bridge when its own front is through, the client is a little behind)' % dd)
        if order['order'] == 'end_first':
            first = 'start' if (order['start']['median_t'] or 1e9) <= (order['end']['median_t'] or 1e9) else 'end'
            f.append('%s: its %s end went first (median %.2f s) before the touch point (%.2f s): a front from that end, not from the touch' % (
                tag, first, order[first]['median_t'], order['touch']['median_t']))
        elif order['order'] == 'not_judged' and start is not None:
            w.append('%s: collapse order not judged (own removals %s, spread %.2f s)' % (tag, dict((b, order[b]['gone']) for b in ('start', 'touch', 'end')), order['spread_s']))
        if st['coc_avail'] and start is not None and st['coc_t'] is None and st['destroyed_t'] is None:
            f.append('%s: IsCollapsingOrCollapsed stayed false while the pieces went' % tag)
        if st['whole_avail'] and start is not None and st['whole_t'] is None and st['destroyed_t'] is None:
            f.append('%s: bWholeCollapse never true (the collapse came from an end tile?)' % tag)
        if role == 'server':
            self.bridge_judge_server_extra(T, st, r, f, w, tag)
        return r, f, w

    def bridge_judge_server_extra(self, T, st, r, f, w, tag):
        """Server copy: the moved Burrower's mesh tick option near the bridge (default kept: did the C++ switch it to
        AlwaysTickPoseAndRefreshBones?), the bridge-check timing during the case and, for stone_below, that the touch
        came through the rock: the padded body clear of the walk colliders when the collapse started (else WARN) and
        WholeCollapseOrigin under the walk colliders (else WARN)."""
        pose = st.get('pose') or []
        ticks = [p[1] for p in pose if p[1]]
        r['server_pose'] = {'forced_by_harness': T.get('tick_forced_by_harness'), 'class_default': T.get('tick_class_default'),
                            'before_teleport': T.get('tick_before_tp'), 'rendered_before_teleport': T.get('rendered_before_tp'),
                            'refresh_bones_after_s': bw_r(st.get('refresh_t'), 3), 'seen': sorted(set(ticks)),
                            'back_to_default_after_s': bw_r(st.get('back_t'), 3),
                            'rendered_frac': round(sum(1 for p in pose if p[2]) / float(len(pose)), 3) if pose else None,
                            'samples_cols': ['t', 'tick_option', 'rendered', 'j2_z'], 'samples': pose[:40]}
        if not T.get('tick_forced_by_harness') and ticks and st.get('refresh_t') is None:
            w.append('%s: the server mesh stayed %s near the bridge (never %s within %.1f s; rendered in %s of it): the capsules used a pose the server did not refresh' % (
                tag, sorted(set(ticks)), BW_REFRESH_BONES, float(self.O.get('bridge_pose_track_s') or 2.0), r['server_pose']['rendered_frac']))
        cost = st.get('cost') or []
        cb = T.get('cost_before') or {}
        lasts = [c[1] for c in cost if c[1] is not None]
        r['bridge_check'] = {'checks_during_case': (int(cost[-1][2] - (cb.get('count') or cost[0][2])) if cost else None),
                             'last_ms_mean': bw_r(bw_mean(lasts), 4), 'last_ms_max': bw_r(max(lasts), 4) if lasts else None,
                             'cpp_max_ms': bw_r(cost[-1][3], 4) if cost else bw_r(cb.get('max_ms'), 4), 'samples': cost[:30]}
        if T['kind'] != 'stone_below':
            return
        g = T.get('below') or {}
        start = st.get('first_real_t')
        top_extra = float(g.get('body_top_extra_cm') or 180.0) + float(g.get('padding_cm') or 50.0)
        wb = g.get('walk_bottom_z')
        zs = [p for p in pose if p[3] is not None]
        at = None
        if start is not None and zs:
            at = min(zs, key=lambda p: abs(p[0] - start))
        clr = (wb - (at[3] + top_extra)) if (wb is not None and at is not None) else None
        o = st.get('origin')
        r['below'] = dict(g, j2_z_at_start=bw_r(at[3]) if at else None, walk_clearance_at_start_cm=bw_r(clr),
                          origin_under_walk_cm=bw_r(wb - o[2]) if (wb is not None and o) else None)
        if clr is not None and clr < 0.0:
            w.append('%s: the padded body was %.0f cm into the walk colliders\' reach when the collapse started: not a clean from-below touch' % (tag, -clr))
        if o and wb is not None and o[2] >= wb - 1.0:
            w.append('%s: WholeCollapseOrigin z %.0f is at the walk colliders (bottom %.0f): touched there, not through the rock' % (tag, o[2], wb))

    def bridge_rebuild_judge(self, T):
        """No rebuild on T's end edges: FAIL when a new bridge (either machine) uses one of them; else judged only if a
        planner batch ran after T's collapse (WARN 'not exercised' otherwise) and a platform new since the bridges part
        began lies within bridge_rebuild_near_gap_cm (centre distance minus both flat bounds radii) of an end platform
        (WARN: the batch was out of reach of those edges)."""
        SB = self.SB
        O = self.O
        RB = SB.get('rebuild') or {}
        m = [e for e in SB.get('new', []) if T['kind'] in e.get('matches', [])]
        after = list(self.batches[int(T.get('batches_before') or 0):])
        if not after and (RB.get('batch') or {}).get('inferred_from_new_bridges'):
            after = [dict(RB['batch'], line='(no editor log: inferred from %d new server bridges after the forcing)' % RB['batch']['inferred_from_new_bridges'])]
        out = {'new_on_end_edges': m, 'same_tile_other_side': [dict(role=e['role'], name=e['name'], hits=e['tile_hits'][T['kind']])
                                                               for e in SB.get('new', []) if T['kind'] in e.get('tile_hits', {})],
               'batches_after_collapse': len(after), 'batch_lines': [b.get('line', '')[:240] for b in after[:4]],
               'forced': {'mode': RB.get('mode'), 'method': RB.get('method'), 'spawner': RB.get('spawner'), 'reason': RB.get('reason'),
                          'path_growth_cm': RB.get('path_growth_cm'), 'batch_after_force_s': bw_r(RB['batch_t'] - (RB.get('force_t') or RB['t0']), 2)
                          if RB.get('batch_t') is not None else None}}
        f, w = [], []
        if m:
            f.append('%s: %d new AMyHexBridge on an end edge of the collapsed %s (%s)' % (
                T['kind'], len(m), T.get('name'), [(e['role'], e['name'], e['first_seen_s'], e['edge_hits'].get(T['kind'])) for e in m][:3]))
            return out, f, w
        if not after:
            w.append('%s: no-rebuild not exercised: no planner batch ran after its collapse (%s)' % (T['kind'], RB.get('reason') or RB.get('method') or 'not forced'))
            return out, f, w
        plats = self.server_platform_paths()
        newp = [a for p, a in plats.items() if p not in SB.get('pre_platforms', set())]
        best = None
        for ep in T.get('_end_platforms') or []:
            if not bw_valid(ep):
                continue
            try:
                eo, ee = ep.get_actor_bounds(False)
                eo, er = bw_vec(eo), math.hypot(ee.x, ee.y)
            except Exception:
                continue
            for a in newp:
                try:
                    no, ne = a.get_actor_bounds(False)
                    gap = bw_dist_h(eo, bw_vec(no)) - er - math.hypot(ne.x, ne.y)
                except Exception:
                    continue
                if best is None or gap < best[0]:
                    best = (gap, a.get_name(), ep.get_name())
        out.update({'new_platforms': len(newp), 'nearest_new_platform_gap_cm': bw_r(best[0]) if best else None,
                    'nearest_new_platform': best[1] if best else None, 'to_end_platform': best[2] if best else None})
        if best is None or best[0] > float(O['bridge_rebuild_near_gap_cm']):
            w.append('%s: a planner batch ran but no new platform came within %.0f cm of its end platforms (nearest %s): its end edges were not in reach' % (
                T['kind'], float(O['bridge_rebuild_near_gap_cm']), ('%.0f cm' % best[0]) if best else 'none'))
        return out, f, w

    def bridge_cost_summary(self, tests):
        """The bridge-check pass cost (BridgeCheckLastMs at the sampled checks, BridgeCheckMaxMs, BridgeCheckCount) over the
        run and during the bridge cases."""
        ser = self.R['series'].get('bridge_check', [])
        lasts = [x[2] for x in ser if x[2] is not None]
        for T in tests:
            for c in ((T.get('roles') or {}).get('server') or {}).get('cost', []):
                if c[1] is not None:
                    lasts.append(c[1])
        out = {'props': self.R.get('bridge_cost_props'), 'samples': len(lasts), 'last_ms_mean': bw_r(bw_mean(lasts), 4),
               'last_ms_p95': bw_r(bw_quantile(lasts, 0.95), 4), 'last_ms_max': bw_r(max(lasts), 4) if lasts else None, 'per_burrower': {}}
        for rec in self.alive_burrowers('server'):
            v = self.bcost(rec['actor'])
            out['per_burrower'][rec['name']] = {'cpp_max_ms': bw_r(v.get('max_ms'), 4), 'count': v.get('count'), 'last_ms': bw_r(v.get('last_ms'), 4),
                                                'checks_per_s': bw_r(v['count'] / max(self.now - float(rec.get('first_t') or 0.0), 1e-3), 2) if v.get('count') else None}
        return out

    def eval_bridges(self):
        """s: per tested kind, server and client copies (bridge_judge), no new AMyHexBridge on the collapsed one's end
        edges (bridge_rebuild_judge: judged only after a planner batch), the server pose and the bridge-check cost."""
        SB = self.SB
        if SB.get('evaluated'):
            return
        SB['evaluated'] = True
        if SB.get('cls') is not None:
            try:
                self.scan_log(final=True)
            except Exception:
                self.err('scan_log')
            try:
                self.bridge_new_scan()
            except Exception:
                self.err('bridge_new_scan')
        O = self.O
        bp = self.R.get('orbit_bp') or {}
        bur_missing = [n for n in (bp.get('missing') or []) if n in ('collapse_bridges_on_touch', 'bridge_check_interval', 'bridge_touch_padding')]
        api = self.R.get('orbit_bridge_api') or {}
        old = None
        if bur_missing or (api and not api.get('is_collapsing_or_collapsed')):
            old = 'the Burrower has no %s / AMyHexBridge has %s' % (bur_missing, api)
        RB = SB.get('rebuild') or {}
        res = {'reason': SB.get('reason'), 'tests': {}, 'new_bridges': SB.get('new', [])[:40], 'bridges_before': SB.get('pre_counts'),
               'rebuild': dict((k, v) for k, v in RB.items() if k != 'path_len0'),
               'batches_during_s': [b for b in self.batches if b.get('t_scan', 0.0) >= SB.get('t0', 0.0)][:20],
               'touch_log': (self.R['log_scan'].get('bridge_touch') or {}).get('lines', [])[:10],
               'thresholds': dict((k, O.get(k)) for k in ('bridge_start_s', 'bridge_client_extra_s', 'bridge_gone_margin_s', 'bridge_end_frac',
                                                          'bridge_touch_frac', 'bridge_end_gone_frac', 'bridge_order_tol_s', 'bridge_watch_s',
                                                          'bridge_match_cm', 'bridge_edge_tol_cm', 'bridge_place', 'bridge_body_dz',
                                                          'bridge_client_own_min_frac', 'bridge_rebuild', 'bridge_rebuild_near_gap_cm',
                                                          'bridge_below_depth_cm', 'bridge_below_min_cm', 'bridge_below_max_cm',
                                                          'bridge_below_walk_margin_cm', 'bridge_check_warn_ms', 'server_default_tick'))}
        if SB.get('reason'):
            self.check('s_bridge_collapse', 'WARN', 'bridge case not run: %s' % SB['reason'], res)
            return
        fails, warns, summ = [], [], []
        tested = 0
        for T in SB['tests']:
            kind = T['kind']
            if T.get('reason') or 'roles' not in T:
                warns.append('%s: %s' % (kind, T.get('reason') or 'not teleported'))
                res['tests'][kind] = dict((k, v) for k, v in T.items() if not k.startswith('_') and k != 'roles')
                continue
            tested += 1
            tr = dict((k, v) for k, v in T.items() if not k.startswith('_') and k != 'roles')
            for role in T['roles']:
                r, f, w = self.bridge_judge(T, role)
                tr[role] = r
                fails += f
                warns += w
            if self.cw is not None and 'client' not in T['roles']:
                warns.append('%s: no client copy of %s found (spline ends within %.0f cm): client not judged' % (kind, T.get('name'), float(O['bridge_match_cm'])))
            if T.get('warn_pick'):
                tr['pick_notes'] = T['warn_pick']
            rb, f, w = self.bridge_rebuild_judge(T)
            tr['rebuild'] = rb
            fails += f
            warns += w
            tr['end_tiles_after'] = self.bridge_end_tiles(T['_actor']) if bw_valid(T.get('_actor')) else 'bridge gone'
            res['tests'][kind] = tr
            sv = tr.get('server') or {}
            cv = tr.get('client') or {}
            sp = sv.get('server_pose') or {}
            summ.append('%s %s (%s cm, %s pieces, %s NoCollision): started %s s, gone %s s (reach %s s), ends gone %s/%s, order %s%s; '
                        'server mesh %s -> refresh %s s; batches after %s, new on its end edges %d%s' % (
                            kind, T.get('name'), T.get('L'), sv.get('pieces_total0'), sv.get('noncolliding_pieces'), sv.get('started_after_s'),
                            sv.get('gone_after_s'), sv.get('front_reach_s'), (sv.get('order_incl_destroy') or {}).get('start', {}).get('frac'),
                            (sv.get('order_incl_destroy') or {}).get('end', {}).get('frac'), (sv.get('order') or {}).get('order'),
                            ('; client own %s of %s (%s at destroy), started %s s, own ends %s/%s, order %s' % (
                                cv.get('own_removed'), cv.get('tracked0'), cv.get('credited_at_destroy'), cv.get('started_after_s'),
                                (cv.get('order') or {}).get('start', {}).get('frac'), (cv.get('order') or {}).get('end', {}).get('frac'),
                                (cv.get('order') or {}).get('order'))) if cv else '',
                            sp.get('before_teleport'), sp.get('refresh_bones_after_s'), rb.get('batches_after_collapse'), len(rb.get('new_on_end_edges') or []),
                            ('; below: J2 %s cm under the deck, walk clearance %s cm, origin %s cm under the walk colliders' % (
                                (sv.get('below') or {}).get('depth_under_deck_cm'), (sv.get('below') or {}).get('walk_clearance_at_start_cm'),
                                (sv.get('below') or {}).get('origin_under_walk_cm'))) if kind == 'stone_below' else ''))
        cost = self.bridge_cost_summary(SB['tests'])
        res['bridge_check_cost'] = cost
        if cost.get('samples'):
            summ.append('bridge check pass %s ms mean, %s p95, %s max over %d sampled checks (C++ max %s)' % (
                cost['last_ms_mean'], cost['last_ms_p95'], cost['last_ms_max'], cost['samples'],
                max([v['cpp_max_ms'] for v in cost['per_burrower'].values() if v.get('cpp_max_ms') is not None] or [None], key=lambda x: x or 0.0)))
            lim = O.get('bridge_check_warn_ms')
            if lim is not None and cost.get('last_ms_p95') is not None and cost['last_ms_p95'] > float(lim):
                warns.append('bridge check pass p95 %.3f ms (over %.1f ms)' % (cost['last_ms_p95'], float(lim)))
        else:
            warns.append('no BridgeCheckLastMs / Count readable (%s): the bridge pass cost is not reported' % self.R.get('bridge_cost_props'))
        if not tested:
            self.check('s_bridge_collapse', 'WARN', 'no bridge tested: %s' % '; '.join(warns), res)
            return
        self.orbit_status('s_bridge_collapse', fails, warns, summ, res, old, 's')

    # ---- shots of this variant

    def orbit_shot_view(self, kind, rec):
        """'orbit': straight down over the latest orbit centre of rec's player, the whole circle in view; 'bridge': the
        bridge under test from the side, above the touch point."""
        if kind == 'orbit':
            pid = rec.get('target_pid') if rec else None
            v = self.orbit_last.get(pid)
            if v is None and self.orbit_last:
                v = list(self.orbit_last.values())[0]
            if v is None:
                return None
            c, R = v
            R = float(R or 2500.0)
            fov = 80.0
            h = 1.3 * R / math.tan(math.radians(0.5 * fov))
            return (c[0] - 0.15 * R, c[1], c[2] + h), c, fov
        T = (self.SB or {}).get('cur')
        if not T or T.get('reason') or 'P' not in T:
            return None
        P, n, t = T['P'], T['normal'], T['tangent']
        frm = bw_add(bw_add(bw_add(P, bw_mul(n, 2600.0)), bw_mul(t, -900.0)), (0.0, 0.0, 1400.0))
        return frm, P, 75.0

    # ------------------------------------------------------------------ shots

    def shots_step(self):
        if not self.cfg['shots']['enabled']:
            return
        for i, s in enumerate(self.cfg['shots']['plan']):
            if i in self.shot_done or s['phase'] != self.phase or self.pt() < s['at']:
                continue
            self.shot_done.add(i)
            out = {'label': s['label'], 't': round(self.now, 2), 'phase': self.phase, 'files': []}
            for role, w in (('server', self.sw), ('client', self.cw)):
                if w is None:
                    continue
                pc = bw_local_pc(w)
                pawn = pc.get_controlled_pawn() if pc else None
                pid = bw_pid_of_pawn(pawn) if pawn else None
                rec = self.own_burrower(role, pid)
                if rec is None:
                    # after KillAll the dead one is the subject
                    for r in self.burrowers[role].values():
                        if not r.get('gone') and bw_valid(r.get('actor')):
                            rec = r
                            break
                for kind in s['kinds']:
                    try:
                        f = self.capture(role, w, kind, rec, '%s_%s_%s' % (s['label'], kind, role))
                        if f:
                            out['files'].append(f)
                    except Exception:
                        self.err('capture')
            if self.cfg['shots']['xgrab']:
                try:
                    with open(os.path.join(self.xgrab_dir, '%s_%s.req' % (self.cfg['run_name'], s['label'])), 'w') as f:
                        f.write(self.out_dir + '/pie_shots/' + self.cfg['run_name'] + '\n')
                    out['xgrab'] = True
                except Exception:
                    self.err('xgrab')
            self.R['shots'].append(out)
            self.line('INFO', 'shot %s: %s' % (s['label'], out['files']))

    def capture(self, role, w, kind, rec, name):
        if self.captures >= self.cfg['shots']['max_captures'] or role in self.cap_dead:
            return None
        frm = None
        to = None
        fov = 70.0
        if kind == 'player':
            cam = unreal.GameplayStatics.get_player_camera_manager(w, 0)
            if not cam:
                return None
            loc = cam.get_camera_location()
            rot = cam.get_camera_rotation()
            fov = cam.get_fov_angle()
        elif kind in ('orbit', 'bridge'):
            fv = self.orbit_shot_view(kind, rec)
            if fv is None:
                return None
            frm, to, fov = fv
            loc = bw_uvec(frm)
            rot = unreal.MathLibrary.find_look_at_rotation(loc, bw_uvec(to))
        else:
            if rec is None or not bw_valid(rec.get('actor')):
                return None
            b = rec['actor']
            fwd = bw_vec(b.get_actor_forward_vector())
            right = bw_vec(b.get_actor_right_vector())
            rotor = bw_vec(rec['rotor_box'].get_world_location()) if rec.get('rotor_box') else bw_vec(b.get_actor_location())
            mid = self.bone_world(rec, 'J2_Midbody') or bw_add(bw_vec(b.get_actor_location()), bw_mul(fwd, -830.0))
            if kind == 'side':
                frm, to, fov = bw_add(bw_add(mid, bw_mul(right, 2800.0)), (0.0, 0.0, 900.0)), mid, 75.0
            elif kind == 'rotor':
                frm, to, fov = bw_add(bw_add(bw_add(rotor, bw_mul(fwd, 650.0)), bw_mul(right, 450.0)), (0.0, 0.0, 250.0)), rotor, 60.0
            elif kind == 'top':
                frm, to, fov = bw_add(bw_add(rotor, bw_mul(fwd, -300.0)), (0.0, 0.0, 2200.0)), bw_add(rotor, bw_mul(fwd, 200.0)), 70.0
            else:
                return None
            loc = bw_uvec(frm)
            rot = unreal.MathLibrary.find_look_at_rotation(loc, bw_uvec(to))
        key = w.get_path_name()
        if key not in self.cap_res:
            caps = [a for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.SceneCapture2D) if BW_TEMP_LABEL in a.get_actor_label()]
            if not caps:
                self.cap_dead.add(role)
                self.line('WARN', 'no %s actor in the %s world: scene captures off there' % (BW_TEMP_LABEL, role))
                return None
            try:
                rt = unreal.RenderingLibrary.create_render_target2d(w, int(self.cfg['shots']['width']), int(self.cfg['shots']['height']), unreal.TextureRenderTargetFormat.RTF_RGBA8)
                c = caps[0].capture_component2d
                c.set_editor_property('texture_target', rt)
                c.set_editor_property('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
                c.set_editor_property('capture_every_frame', False)
                c.set_editor_property('capture_on_movement', False)
                c.set_editor_property('always_persist_rendering_state', True)
                self.cap_res[key] = (caps[0], c, rt)
            except Exception:
                # never retry (leaked render targets crashed Vulkan before)
                self.cap_dead.add(role)
                self.err('capture_setup')
                return None
        a, c, rt = self.cap_res[key]
        c.set_editor_property('fov_angle', float(fov))
        a.set_actor_location_and_rotation(loc, rot, False, True)
        c.capture_scene()
        # ExportRenderTarget writes PNG data for RGBA8 but adds no extension (KismetRenderingLibrary.cpp:231-290)
        unreal.RenderingLibrary.export_render_target(w, rt, self.shot_dir, name + '.png')
        self.captures += 1
        return os.path.join(self.shot_dir, name + '.png')


# =====================================================================================================================
# Entry points
# =====================================================================================================================

def bw_load_config(path):
    cfg = BW_DEFAULTS
    if path and os.path.isfile(path):
        with open(path) as f:
            cfg = bw_merge(BW_DEFAULTS, json.load(f))
    return json.loads(json.dumps(cfg))


def bw_main():
    # popped, so a wrapper's choice does not stick in the inbox's shared namespace for the next run
    path = globals().pop('BW_CONFIG', None) or BW_DEFAULT_CONFIG
    preflight_only = bool(globals().pop('BW_PREFLIGHT_ONLY', False))
    # optional dict merged over the config (a wrapper's variant, e.g. bw_pie_run_orbit.py's solo run); popped too
    override = globals().pop('BW_CONFIG_OVERRIDE', None)
    if not os.path.isfile(path):
        print('WARN: config %s not found: built-in defaults (BW_DEFAULTS) are used' % path)
    try:
        cfg = bw_load_config(path)
        if override:
            cfg = json.loads(json.dumps(bw_merge(cfg, override)))
            print('INFO: config override %s' % json.dumps(override))
    except Exception as e:
        print('FAIL: config %s does not parse: %r' % (path, e))
        return
    prev = globals().get('BW_RUN')
    if prev is not None and not prev.ended:
        print('FAIL: a Burrower PIE run (%s) is still active (phase %s): wait for it or run bw_pie_cleanup.py first' % (prev.cfg['run_name'], prev.phase))
        return
    run = BwRun(cfg)
    if preflight_only:
        run.phase = 'preflight'
        ok = run.preflight(arm=False)
        print('%s: preflight %s (nothing changed, PIE not started)' % ('PASS' if ok else 'FAIL', 'ok' if ok else 'failed'))
        return
    print('INFO: config %s' % path)
    globals()['BW_RUN'] = run
    if not run.arm():
        run.ended = True


if not globals().get('BW_NO_MAIN'):
    bw_main()
