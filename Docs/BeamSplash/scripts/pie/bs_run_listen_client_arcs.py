# bs_run_listen_client_arcs.py - listen server: one CLIENT 3 s hold at a sentinel with another one near it (client-fired arcs).
import os
BS_RUN = 'listen2'
BS_MODE = 'listen'
BS_PLAN = [{'shooter': 'client', 'hold': 3.0, 'min_nb': 1}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
