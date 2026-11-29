# bs_run_fix_listen.py - listen server, 2 players in one process (set_play_mode.sh listen 2 before the editor starts):
# the arcs' positions in both worlds and the charge preview on sentinels on a client (which has no collision hash).
#   shot 0: the CLIENT holds 2 s at a sentinel ABOVE its camera (the sky behind it): the preview on it in the client's
#           world only; the arcs in both worlds from the hit sentinel to the sentinels around it.
#   shot 1: the CLIENT holds 3 s at a sentinel below its camera with 2 or more around it: the arcs in both worlds.
#   shot 2: the HOST holds 2 s at a sentinel above its camera: the preview on it (the host reads the hash).
# Grabs (shots 0 and 1) are of the client's own window: run xgrab_loop.sh with WIN_RE='NetMode: Client'. The zone grab
# waits 0.45 s after the relay so every arc's particles are sampled before the pause.
import os
BS_RUN = globals().get('BS_RUN_NAME') or 'fix_listen'
BS_MODE = 'listen'
BS_PLAN = [{'shooter': 'client', 'hold': 2.0, 'prefer': 'above', 'min_nb': 1, 'no_cast_impact': True,
            'grabs': True, 'grab_at': 1.5, 'zone_grab_at': 0.45},
           {'shooter': 'client', 'hold': 3.0, 'min_nb': 2, 'no_cast_impact': True, 'grabs': True, 'zone_grab_at': 0.45},
           {'shooter': 'server', 'hold': 2.0, 'prefer': 'above', 'min_nb': 1, 'no_cast_impact': True}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
