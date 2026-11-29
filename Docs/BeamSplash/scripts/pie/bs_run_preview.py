# bs_run_preview.py - one 3 s hold aimed at open ground 15 m out (the charge preview at the crosshair hit), grabbed at 2 s.
import os
BS_RUN = globals().get('BS_RUN_NAME') or 'preview'
BS_MODE = 'standalone'
BS_PLAN = [{'shooter': 'server', 'hold': 3.0, 'aim': 'ground', 'grabs': True, 'grab_at': 2.0}]
exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/BeamSplash/scripts/pie/bs_pie.py')).read())
