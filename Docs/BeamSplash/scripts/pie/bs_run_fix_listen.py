# bs_run_fix_listen.py - listen server, 2 players in one process (set_play_mode.sh listen 2 before the editor starts):
# the arcs' positions in both worlds and the charge preview on sentinels on a client (which has no collision hash).
#   shot 0: the CLIENT holds 2 s at a sentinel ABOVE its camera (the sky behind it): the preview on it in the client's
#           world only; the arcs in both worlds from the hit sentinel to the sentinels around it.
#   shot 1: the CLIENT holds 3 s at a sentinel below its camera with 2 or more around it: the arcs in both worlds.
#   shot 2: the HOST holds 2 s at a sentinel above its camera: the preview on it (the host reads the hash).
import os
BS_RUN = globals().get('BS_RUN_NAME') or 'fix_listen'
BS_MODE = 'listen'
BS_PLAN = [{'shooter': 'client', 'hold': 2.0, 'prefer': 'above', 'min_nb': 1, 'no_cast_impact': True},
           {'shooter': 'client', 'hold': 3.0, 'min_nb': 2, 'no_cast_impact': True},
           {'shooter': 'server', 'hold': 2.0, 'prefer': 'above', 'min_nb': 1, 'no_cast_impact': True}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
