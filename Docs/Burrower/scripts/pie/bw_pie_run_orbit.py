# bw_pie_run_orbit.py - inbox script: the PIE test with bw_pie_config_orbit.json (the Burrower circles a still player and the airship, stops when the player leaves, a bridge it touches collapses whole: checks p, q, r, s). Listen server + 1 client.
# Solo (PIE_Standalone, 1 player, run name pie_orbit_solo, same config): put BW_ORBIT_SOLO = True in the inbox namespace first (README.md "Orbit variant").
BW_CONFIG = '/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/pie/bw_pie_config_orbit.json'
if globals().pop('BW_ORBIT_SOLO', False):
    BW_CONFIG_OVERRIDE = {'run_name': 'pie_orbit_solo', 'play': {'net_mode': 'PIE_Standalone', 'num_clients': 1}}
exec(compile(open('/mnt/new_partition/UnrealProjects/_BurrowerWork/Docs/Burrower/scripts/pie/bw_pie_test.py').read(), 'bw_pie_test.py', 'exec'), globals())
