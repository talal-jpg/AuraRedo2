# bs_run_fix_standalone.py - standalone (1 player): the arcs' positions and the charge preview on sentinels.
#   shot 0: 2 s at a sentinel ABOVE the camera (the sky behind it): the preview on the sentinel the whole hold, grabbed
#           at 1.5 s; the arcs from it to the sentinels around it.
#   shot 1: 3 s at a sentinel below the camera with 2 or more around it, the caster's impact frames off: the arcs run
#           from the hit sentinel to each splash target (ribbon particles), the zone grabbed.
#   shot 2: 3 s at open ground: the preview at the crosshair hit (unchanged).
import os
BS_RUN = globals().get('BS_RUN_NAME') or 'fix_standalone'
BS_MODE = 'standalone'
BS_PLAN = [{'shooter': 'server', 'hold': 2.0, 'prefer': 'above', 'min_nb': 1, 'grabs': True, 'grab_at': 1.5, 'no_cast_impact': True},
           {'shooter': 'server', 'hold': 3.0, 'min_nb': 2, 'grabs': True, 'no_cast_impact': True},
           {'shooter': 'server', 'hold': 3.0, 'aim': 'ground'}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
