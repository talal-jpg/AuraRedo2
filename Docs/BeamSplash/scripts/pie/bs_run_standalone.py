# bs_run_standalone.py - standalone (1 player) beam splash PIE.
#   shots 0-2: aimed at a sentinel the whole hold (~0 s, 1.25 s, 3 s): relay radius, zone, arcs, log line. Shot 2 waits
#              for sentinels around its target and grabs the zone with the caster's impact frames off (they cover the
#              zone on the shooter's screen for their 0.15 s).
#   shot 3:    3 s aimed at the ground under a sentinel: the charge preview grows at the crosshair hit (no splash: the
#              beam hits no enemy), grabbed at 1.6 s.
import os
BS_RUN = globals().get('BS_RUN_NAME') or 'standalone'
BS_MODE = 'standalone'
BS_PLAN = [{'shooter': 'server', 'hold': 0.0},
           {'shooter': 'server', 'hold': 1.25, 'min_nb': 1},
           {'shooter': 'server', 'hold': 3.0, 'min_nb': 2, 'grabs': True, 'no_cast_impact': True},
           {'shooter': 'server', 'hold': 3.0, 'aim': 'ground', 'grabs': True}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
