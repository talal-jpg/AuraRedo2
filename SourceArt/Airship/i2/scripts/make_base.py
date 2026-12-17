"""whole-ship base: the r3 SK + HullDetail in world metres with toon-ready palette materials P_xx (as look_all.py)"""
import sys
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # noqa: E702
from i2_paths import WORK, REPO, I2_BLEND  # noqa: E402,F401  (sys.path: R3, KIT, this folder)
import bpy, numpy as np, time
import ship_scene as S
t = time.time()
objs = S.load_ship()
mats = S.palette_materials('P_')
for o in objs.values():
    S.apply_palette(o, mats)
print({k: len(o.data.polygons) for k, o in objs.items()})
bpy.ops.wm.save_as_mainfile(filepath=WORK + '/ship2/base_full.blend')
print('saved', round(time.time() - t, 1))
