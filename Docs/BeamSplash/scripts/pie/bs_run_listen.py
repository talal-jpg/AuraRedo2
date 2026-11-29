# bs_run_listen.py - listen server, 2 players in one process (set_play_mode.sh listen 2 before the editor starts).
#   shot 0: the CLIENT holds 1.25 s at a sentinel: the server's relay radius = the client's hold; the client's world gets
#           the relay replica (same radius, centre, arc targets) and its own zone + arcs; the preview only in its world.
#   shot 1: the HOST holds 3 s at a sentinel: one zone (not two) in the host's world, one in the client's.
#   shot 2: the CLIENT taps (~0 s): the server's charge across the activation / target data RPCs.
import os
BS_RUN = globals().get('BS_RUN_NAME') or 'listen'
BS_MODE = 'listen'
BS_PLAN = [{'shooter': 'client', 'hold': 1.25, 'min_nb': 1},
           {'shooter': 'server', 'hold': 3.0, 'min_nb': 1},
           {'shooter': 'client', 'hold': 0.0}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
