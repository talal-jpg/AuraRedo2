import sys
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # noqa: E702
from i2_paths import WORK, REPO, I2_BLEND  # noqa: E402,F401  (sys.path: R3, KIT, this folder)
import bpy, numpy as np
import i2_clean as CL, charts as CH
bpy.ops.wm.open_mainfile(filepath=WORK + '/ship2/base_full.blend')
objs = {o.name: o for o in bpy.data.objects if o.type == 'MESH'}
CL.clean_r3(objs)
bpy.ops.wm.save_as_mainfile(filepath=WORK + '/ship2/base_clean.blend')
for side in (1, -1):
    ch = CH.chart(objs, side, rebuild=True)
    print('hit', ch.hit.mean().round(3), 'free', ch.free().mean().round(3))
