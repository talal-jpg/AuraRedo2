# bw_pie_run_orbit_player.py - inbox script: the PIE test with bw_pie_config_orbit_player.json (orbit variant, parts player + ship, player diagnostics + keep-alive: checks p, r, u, q, v, t). Listen server + 1 client.
# Solo (PIE_Standalone, 1 player, run name pie_orbit_player_solo): put BW_ORBIT_SOLO = True in the inbox namespace first (checks p, r, q, v, t: u needs the client world).
# Match session (t_match_ship: Burrowers circle ships in team matches too): BW_ORBIT_MATCH = True instead: solo practice with Aura.Match.Enable 1 for the run (read at InitGame), the ship part only, the team ship piloted, no drives, no deck rider, so no u / v either (README.md "Match case").
BW_CONFIG = '/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/pie/bw_pie_config_orbit_player.json'
_bw_solo = globals().pop('BW_ORBIT_SOLO', False)
if globals().pop('BW_ORBIT_MATCH', False):
    BW_CONFIG_OVERRIDE = {'run_name': 'pie_orbit_match', 'match_enable': 1, 'play': {'net_mode': 'PIE_Standalone', 'num_clients': 1},
                          'orbit': {'parts': ['ship'], 'ship_drives': [], 'ship_rider': False, 'circle_pose': False, 'spawn_ship': False,
                                    'ship_steady_parked_any_speed': True}}
elif _bw_solo:
    BW_CONFIG_OVERRIDE = {'run_name': 'pie_orbit_player_solo', 'play': {'net_mode': 'PIE_Standalone', 'num_clients': 1}}
del _bw_solo
exec(compile(open('/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/pie/bw_pie_test.py').read(), 'bw_pie_test.py', 'exec'), globals())
