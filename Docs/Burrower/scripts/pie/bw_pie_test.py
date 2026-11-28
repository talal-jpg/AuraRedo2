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
# only) and the run records whether the C++ switches it near bridges / while circling; BridgeCheckLastMs / MaxMs / Count.
# BW_CONFIG_OVERRIDE (optional global, popped): a dict merged over the config (the orbit wrapper's solo run).
import json, os, time, math, traceback, glob, shutil, re

BW_SCRIPT_VERSION = 'bw_pie_test 2026-11-29'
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
              # server Burrowers keep their class-default VisibilityBasedAnimTickOption (force_refresh_bones only on the
              # client copies): the bridge touch then uses the server's own pose, as in the game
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
              'bridge_check_warn_ms': 2.0},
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
BW_ORBIT_CHECKS = {'player': ['p_orbit_player', 'r_orbit_leave'], 'ship': ['q_orbit_ship'], 'bridges': ['s_bridge_collapse']}
BW_ORBIT_PHASES = {'orbit_approach': 'ph_orbit_approach', 'orbit': 'ph_orbit', 'orbit_leave': 'ph_orbit_leave',
                   'ship_spawn': 'ph_ship_spawn', 'ship_pilot': 'ph_ship_pilot', 'ship_drive': 'ph_ship_drive',
                   'ship_brake': 'ph_ship_brake', 'ship_exit': 'ph_ship_exit', 'ship_rider': 'ph_ship_rider',
                   'bridge_wood': 'ph_bridge', 'bridge_stone': 'ph_bridge', 'bridge_stone_below': 'ph_bridge',
                   'bridge_rebuild': 'ph_bridge_rebuild', 'bridge_watch': 'ph_bridge_watch'}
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


def bw_ratio_stats(d, R):
    """Distances d over the radius R: mean, p5, p95, spread (p95 - p5), min, max; None without samples or radius."""
    if not d or not R:
        return None
    x = [v / float(R) for v in d]
    p5, p95 = bw_quantile(x, 0.05), bw_quantile(x, 0.95)
    return {'mean': sum(x) / len(x), 'p5': p5, 'p95': p95, 'spread': p95 - p5, 'min': min(x), 'max': max(x)}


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


def bw_call(obj, name, *args, **kw):
    """obj.name(*args); kw 'default' when obj has no such method (an older build, the airship C++ missing) or it raises."""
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
        if self.orbit_on:
            parts = [p for p in (self.O.get('parts') or []) if p in BW_ORBIT_CHECKS]
            self.check_order = ['setup', 'a_spawn'] + [k for p in parts for k in BW_ORBIT_CHECKS[p]] + BW_LOG_CHECKS
        self.ow = None             # the active orbit sampling window (orbit_sample)
        self.orbit_names = None    # BW_ORBIT_STATE key -> resolved property name or False
        self.orbit_last = {}       # pid -> (centre, radius) of its Burrower's last server sample (shots)
        self.orbit_parts = []
        self.free_pids = set()     # players the harness no longer steers (the pilot, then the deck rider)
        self.P = {}
        self.Q = {}
        self.SB = {}
        self.batches = []          # orbit variant: UMyHexBridgeSubsystem batch log lines ('Bridged N new platforms ...')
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
        data = {'mode': self.cfg['spawn_mode'], 'spawns': self.spawn['by_pid'], 'server': {}, 'client': {}}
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
            good = len(s) == 1 and len(c) == 1 and geo_ok and (pos_err is None or pos_err <= self.TH['client_pos_tol_cm'])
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
        self.check('a_spawn', 'PASS' if ok else 'FAIL', ('one Burrower per player on server and client; ' + '; '.join(geo)) if ok else '; '.join(notes), data)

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
                     'bRefreshBonesOnServer %s (server copies keep it: orbit.server_default_tick %s)' % (
                         cost, '' if all(cost.values()) else ' (old build: the bridge pass cost is not reported)', tick,
                         bw_get(bcdo, 'refresh_bones_on_server'), self.O.get('server_default_tick')))
        except Exception as e:
            note('WARN', 'could not read the orbit properties on the BP_Burrower CDO: %r' % e)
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
        centre at that sample (the moving ship) instead of OrbitCentre."""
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
        for rec in self.alive_burrowers('server'):
            b = rec['actor']
            tp = bw_call(b, 'get_target_player')
            if tp is None:
                tp = bw_get(b, 'target_player')
            pid = bw_pid_of_pawn(tp) if tp is not None else None
            if W['pids'] is not None and pid not in W['pids']:
                continue
            key = rec['key']
            st = W['recs'].get(key)
            if st is None:
                cfgv = self.ocfg(rec)
                st = W['recs'][key] = {'name': rec['name'], 'key': key, 'pid': pid, 'cap_t': None, 'ws': None, 'we': None,
                                       'done': False, 'no_capture': False, 'win': [], 'client': [], 'series': [], 'prog': 0.0,
                                       'prev_a': None, 'cfg': cfgv, 'cfg_missing': rec.get('orbit_cfg_missing'), 'ring0': None,
                                       'capture_timeout_s': par.get('capture_timeout_s'), 'in_since': None, 'settled': None,
                                       'settle_used_s': None, 'settle_dr': None, 'rotor_extent': rec.get('rotor_extent'),
                                       'tick_default': rec.get('tick_option_before'), 'tick_forced': rec.get('tick_forced')}
            st['pid'] = pid
            s = {'t': self.now, 'rel': rel, 'mode': self.oprop(b, 'mode'), 'c': self.oprop(b, 'centre'), 'R': self.oprop(b, 'radius'),
                 'dir': self.oprop(b, 'dir'), 'loc': bw_vec(b.get_actor_location()), 'vel': bw_vec(b.get_velocity()),
                 'tgt': None, 'tgt_vel': None, 'tgt_kind': None}
            s['tick'], s['rendered'] = self.tick_state(rec)
            if bw_valid(tp):
                try:
                    s['tgt'] = bw_vec(tp.get_actor_location())
                    s['tgt_vel'] = bw_vec(tp.get_velocity())
                    s['tgt_kind'] = tp.get_class().get_name()
                except Exception:
                    pass
            if geom is not None:
                s['hull'] = geom
            if rider is not None:
                s['rider'] = self.rider_state(rider, ship)
            # the judging centre: OrbitCentre (else the target), or the moving hull's centre in a 'hull' window
            c = s['c'] or s['tgt']
            if W.get('centre') == 'hull' and geom is not None:
                c = geom['c']
            s['cj'] = c
            Rn = s['R']
            if not Rn:
                Rn = (geom['half'] + float(st['cfg'].get('ship_margin') or 1500.0)) if (W['expect'] == 2 and geom) else float(st['cfg'].get('radius_player') or 2500.0)
            if pid is not None and c is not None:
                self.orbit_last[pid] = (c, Rn)
            if len(st['series']) < 600 and (not st['series'] or rel - st['series'][-1][0] >= 0.5):
                # [s in window, mode, horizontal distance to the centre, z - target z, OrbitRadius, tick option]
                st['series'].append([round(rel, 1), s['mode'], round(bw_dist_h(s['loc'], c), 0) if c else None,
                                     round(s['loc'][2] - s['tgt'][2], 0) if s['tgt'] else None, bw_r(s['R'], 0), s['tick']])
            if W['kind'] == 'track':
                st['win'].append(s)
                self.orbit_client_sample(st, s, pid, cl, c)
                continue
            if st['done']:
                continue
            if st['cap_t'] is None and s['mode'] is not None and s['mode'] == W['expect']:
                st['cap_t'] = rel
                self.event('orbit_capture', label=W['label'], burrower=rec['name'], pid=pid, after_s=round(rel, 2),
                           radius=bw_r(s['R']), dist_h=bw_r(bw_dist_h(s['loc'], c)) if c else None)
            if st['ws'] is None:
                dn = (bw_dist_h(s['loc'], c) / Rn) if (c is not None and Rn) else None
                if st['cap_t'] is not None:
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
            el = rel - st['ws']
            if (abs(st['prog']) >= float(par['full_deg']) and el >= float(par['min_s'])) or el >= float(par['max_s']):
                st['done'] = True
                st['we'] = rel
                self.event('orbit_window_done', label=W['label'], burrower=rec['name'], swept_deg=round(st['prog'], 1), window_s=round(el, 2))

    def orbit_client_sample(self, st, s, pid, cl, c):
        """The client copy of the same player's Burrower at this frame, against the server's centre and radius."""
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
        S = st['win']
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

    def ow_judge(self, st, expect, R_exps, R_tol, min_prog, z_ref, centre_ref, centre_tol, z_check, tag):
        """Common geometry of one window (p, q): OrbitMode == expect in >= mode_frac_min of it; OrbitRadius within
        R_tol of one of R_exps; horizontal distance d Burrower (actor = head) -> the judging centre (OrbitCentre, or the
        moving hull's centre in a 'hull' window) inside R x (1 -+ band_frac) except band_outlier_frac, its mean within
        radius_mean_tol of R and its p5..p95 spread over R <= radius_spread_max; swept angle >= min_prog; height vs
        z_ref (judged with z_check); OrbitCentre vs centre_ref median <= centre_tol; the client copy inside the band in
        >= client_band_frac_min of its samples. Also reported: how the window settled, the server mesh's tick option.
        Returns (data, fails, warns)."""
        O = self.O
        S = st['win']
        band = float(O['band_frac'])
        r = {'pid': st['pid'], 'captured_after_s': bw_r(st['cap_t'], 2), 'window_s': [bw_r(st['ws'], 2), bw_r(st['we'], 2)],
             'settled': st.get('settled'), 'settle_after_capture_s': st.get('settle_used_s'),
             'd_over_R_during_settle': [bw_r(x, 3) for x in (st.get('settle_dr') or [])],
             'samples': len(S), 'expected_radius_cm': [bw_r(x) for x in R_exps if x], 'settings_missing': st.get('cfg_missing'),
             'series_cols': ['t_window', 'mode', 'dist_h_to_centre', 'z_minus_target_z', 'OrbitRadius', 'tick_option'], 'series': st['series'][:160]}
        fails, warns = [], []
        if not S:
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
        # the server mesh's VisibilityBasedAnimTickOption while it circled (information: the C++ may switch it)
        ticks = [s.get('tick') for s in S if s.get('tick')]
        if ticks:
            r['tick_option'] = {'class_default': st.get('tick_default'), 'forced_by_harness': st.get('tick_forced'),
                                'seen': sorted(set(ticks)), 'refresh_bones_frac': round(sum(1 for x in ticks if x == BW_REFRESH_BONES) / float(len(ticks)), 3),
                                'rendered_frac': round(sum(1 for s in S if s.get('rendered')) / float(len(S)), 3)}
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
        prog = bw_orbit_progress([(s['loc'][0] - c[0], s['loc'][1] - c[1]) for s, c in pairs])
        span = (S[-1]['rel'] - S[0]['rel']) if len(S) > 1 else 0.0
        r.update({'swept_deg': round(prog, 1), 'window_len_s': round(span, 2), 'angular_rate_deg_s': round(prog / span, 2) if span > 0 else None,
                  'turns_toward': '+Y (clockwise seen from above)' if prog > 0 else '-Y (counter-clockwise seen from above)'})
        dirs = [int(s['dir']) for s in S if s.get('dir') is not None]
        if dirs:
            r['orbit_direction'] = max(set(dirs), key=dirs.count)
            # +1: the angle round the centre grows as yaw does (C++ doc), the sign bw_orbit_progress gives
            if r['orbit_direction'] != 0 and abs(prog) >= 30.0 and (prog > 0) != (r['orbit_direction'] > 0):
                warns.append('%s: OrbitDirection %+d but it swept %.0f deg (the other way)' % (tag, r['orbit_direction'], prog))
        if abs(prog) < min_prog:
            fails.append('%s: swept %.0f deg around the centre in %.1f s (min %.0f)' % (tag, abs(prog), span, min_prog))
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
        for key, st in (W.get('recs') or {}).items():
            cfgv = st['cfg']
            fdz = float(cfgv['follow_dz'])
            R_exp = float(cfgv['radius_player'])
            v, per = bw_orbit_period(R_exp, cfgv['speed'], cfgv['turn_frac'], cfgv['turn_rate'])
            tag = 'server %s (player %s)' % (st['name'], st['pid'])
            r, f, w = self.ow_judge(st, 1, [R_exp], float(O['radius_tol_frac']), float(O['min_progress_deg']),
                                    lambda s, fdz=fdz: (s['tgt'][2] + fdz) if s.get('tgt') else None, lambda s: s.get('tgt'),
                                    float(O['centre_tol_cm']), True, tag)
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
                            (', server mesh refreshes bones in %s of it' % r['tick_option']['refresh_bones_frac']) if r.get('tick_option') else ''))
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
        for key, st in (W.get('recs') or {}).items():
            S = st['win']
            tag = 'server %s (player %s)' % (st['name'], st['pid'])
            if len(S) < 3:
                fails.append('%s: %d samples while its player left' % (tag, len(S)))
                continue
            fs = float(st['cfg']['follow_speed'])
            pw = prevw.get(key)
            was = pw['win'][-1]['mode'] if pw and pw.get('win') else None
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
                 'series_cols': ['t', 'mode', 'dist_h_to_centre', 'z_minus_target_z', 'OrbitRadius'], 'series': st['series'][:40]}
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
            fails += f
            summ.append('%s: mode %s -> 0 after %s s (dist %s cm), chase cos %s, %s cm/s (player %s cm/s)' % (
                tag, was, r['mode_0_after_s'], r['dist_to_player_at_exit_cm'], r['chase_cos_mean'], r['chase_speed_mean'], r['player_speed_max']))
        if not W.get('recs'):
            fails.append('no server Burrower sampled while the players left')
        self.orbit_status('r_orbit_leave', fails, warns, summ, res, 'no OrbitMode on the Burrower' if self.orbit_old() else None, 'r')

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

    def board_pc(self):
        """The player controller Aura.Airship.Board <i> uses: UGameplayStatics::GetPlayerController walks the same
        player controller iterator."""
        try:
            return unreal.GameplayStatics.get_player_controller(self.sw, int(self.O.get('ship_board_index') or 0))
        except Exception:
            return None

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
        if self.Q.get('input_set'):
            bw_call(self.Q.get('ship'), 'debug_clear_input')
            self.Q['input_set'] = False
        if self.Q.get('scheme_set'):
            self.Q['scheme_restored'] = self.ship_scheme_restore()
        self.safe_eval('q_orbit_ship', self.eval_orbit_ship)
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
            if self.now - (Q['ready_t'] or self.now) >= 0.5:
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
            self.event('ship_boarded', ship=ship.get_name(), pilot=pilot.get_name(), pid=pid, after_s=round(self.now - Q['board_t'], 2), geom=Q['geom0'])
            self.line('INFO', 'player %s at the helm of %s; hull %s' % (pid, ship.get_name(), Q['geom0']))
            par = self.settle_pars(O['ship_settle_s'])
            par.update({'min_s': float(O['ship_measure_s']), 'max_s': float(O['ship_measure_s']), 'full_deg': 1e9,
                        'capture_timeout_s': float(O['ship_capture_timeout_s'])})
            W = self.ow_start('pilot', 'orbit', 2, [pid], par)
            W['ship'] = ship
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
        par = self.settle_pars(settle, O.get('ship_drive_settle_max_s'))
        par.update({'min_s': float(d.get('measure_s') or 12.0), 'max_s': float(d.get('measure_s') or 12.0), 'full_deg': 1e9,
                    'capture_timeout_s': settle + float(O.get('ship_drive_capture_slack_s') or 3.0)})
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
        Q = self.Q
        O = self.O
        ship = Q['ship']
        pc = self.board_pc()
        pawn = pc.get_controlled_pawn() if pc else None
        if bw_valid(ship) and bw_call(ship, 'get_pilot') is None and pawn is not None and bw_is_a(pawn, unreal.Character):
            Q['rider'] = pawn
            Q['rider_state0'] = self.rider_state(pawn, ship)
            self.event('ship_left_helm', pawn=pawn.get_name(), after_s=round(self.now - Q['exit_t'], 2), state=Q['rider_state0'])
            par = self.settle_pars(O['ship_rider_settle_s'])
            par.update({'min_s': float(O['ship_rider_measure_s']), 'max_s': float(O['ship_rider_measure_s']), 'full_deg': 1e9,
                        'capture_timeout_s': float(O['ship_capture_timeout_s'])})
            W = self.ow_start('rider', 'orbit', 2, [Q['pilot_pid']], par)
            W['ship'] = ship
            W['rider'] = pawn
            Q['wins']['rider'] = W
            self.set_phase('ship_rider')
            return
        if self.pt() > float(O['ship_exit_wait_s']):
            Q['rider_reason'] = 'Aura.Airship.Exit %d: no character back on player %s within %.0f s (still at the helm?)' % (
                int(O.get('ship_board_index') or 0), Q.get('pilot_pid'), float(O['ship_exit_wait_s']))
            self.q_done()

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
        ship the same."""
        Q = self.Q
        O = self.O
        ship = Q.get('ship')
        res = {'source': Q.get('source'), 'ship': ship.get_name() if bw_valid(ship) else None, 'pilot_pid': Q.get('pilot_pid'),
               'pilot': Q.get('pilot_name'), 'reason': Q.get('reason'), 'hull_at_board': Q.get('geom0'), 'ship_loc_at_board': Q.get('ship_loc0'),
               'rider_reason': Q.get('rider_reason'), 'rider_state_at_exit': Q.get('rider_state0'), 'drive_skipped': Q.get('drive_skipped'),
               'drive_scheme': {'want': O.get('ship_drive_scheme'), 'how': Q.get('scheme_how'), 'now': Q.get('scheme_now'),
                                'orig': bw_enum_name(Q.get('scheme_orig')), 'restored': Q.get('scheme_restored')},
               'windows': {}, 'thresholds': dict((k, O.get(k)) for k in ('ship_radius_tol_frac', 'ship_centre_tol_cm', 'ship_min_progress_deg',
                                                                          'ship_drive_min_progress_deg', 'ship_drive_speed_frac_min',
                                                                          'band_frac', 'band_outlier_frac', 'mode_frac_min', 'radius_mean_tol',
                                                                          'radius_spread_max', 'settle_band_frac', 'settle_hold_s'))}
        if 'pilot' not in Q.get('wins', {}):
            self.check('q_orbit_ship', 'WARN', 'airship case not run: %s' % (Q.get('reason') or 'no ship'), res)
            return
        fails, warns, summ = [], [], []
        labels = ['pilot'] + list(Q.get('drive_order') or []) + ['rider']
        for wanted in (O.get('ship_drives') or []):
            lb = str(wanted.get('label'))
            if lb not in labels and not Q.get('drive_skipped'):
                warns.append('%s: not driven (%s)' % (lb, Q.get('reason') or 'the q part ended before it'))
        if Q.get('drive_skipped') and O.get('ship_drives'):
            warns.append('drives not run: %s' % Q['drive_skipped'])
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
                                        lambda s: (s.get('hull') or {}).get('c'), float(O['ship_centre_tol_cm']), True, tag)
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
                if drive:
                    r['drive'] = dict((k, v) for k, v in drive.items())
                    want = float(drive.get('speed_ms') or 0.0)
                    got = (bw_median(sp) / 100.0) if sp else 0.0
                    if want > 0.0 and got < float(O['ship_drive_speed_frac_min']) * want:
                        w = ['%s: the ship flew only %.1f m/s (median; wanted %.0f, min %.0f %%): not judged%s' % (
                            tag, got, want, 100.0 * float(O['ship_drive_speed_frac_min']), ('; would have failed: ' + '; '.join(f)) if f else '')] + w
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
                res['windows'][tag] = r
                fails += f
                warns += w
                dr = r.get('d_over_R') or {}
                summ.append('%s: mode2 %s, OrbitRadius %s (expected %s), d %s..%s cm (d/R mean %s, spread %s), centre %s cm off the hull, '
                            'swept %s deg in %s s, ship %s m/s%s' % (
                                tag, r.get('mode_frac'), r.get('orbit_radius_prop'), r.get('expected_radius_cm'), r.get('dist_h_min'),
                                r.get('dist_h_max'), dr.get('mean'), dr.get('spread'), r.get('centre_vs_ref_median_cm'), r.get('swept_deg'),
                                r.get('window_len_s'), r['ship_speed_ms']['median'],
                                (', rider on ship %s' % r.get('rider_on_ship_frac')) if label == 'rider' else ''))
        self.orbit_status('q_orbit_ship', fails, warns, summ, res, 'no OrbitMode / OrbitCentre on the Burrower' if self.orbit_old() else None, 'q')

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
