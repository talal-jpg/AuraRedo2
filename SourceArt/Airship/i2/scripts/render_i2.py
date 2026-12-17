"""Toon renders of iteration 2 (round 3's look, yellow and rust).
  EGL_PLATFORM=surfaceless python3 render_i2.py -- --blend ship_i2.blend --shots side,q34 --scale 0.5 --tag v1
  [--state after|before|bare]  before = round 3 as exported, bare = no detail"""
import sys, os, time, argparse
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # noqa: E702
from i2_paths import WORK, REPO, I2_BLEND  # noqa: E402,F401  (sys.path: R3, KIT, this folder)
import bpy
import ship_scene as S
import toon as T
import look_shots as LS
from ship_kit import SHIP_MATS

ap = argparse.ArgumentParser()
ap.add_argument('--blend', default=I2_BLEND)
ap.add_argument('--shots', default='side')
ap.add_argument('--scale', type=float, default=0.5)
ap.add_argument('--out', default=WORK + '/ship2/renders')
ap.add_argument('--tag', default='')
ap.add_argument('--samples', type=int, default=16)
ap.add_argument('--state', default='after')
ap.add_argument('--hide', default='')
o = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])

PAL = dict(S.PALETTE_SLOTS)
KIT = {'paint': 'paint_yellow', 'paint2': 'paint_ochre', 'rust': 'rust_red', 'metal': 'steel', 'dark': 'dark_metal',
       'brass': 'brass', 'copper': 'copper', 'glass': 'glass', 'rust2': 'rust_dark', 'mach': 'machinery'}
GLOW = (1.0, 0.70, 0.28)

T0 = time.time()
if o.state == 'before':
    objs = S.load_ship()
    mats = [T.toon_material(f'P_{i:02d}_{n}', c) for i, (n, c) in enumerate(S.PALETTE_SLOTS)]
    for ob in objs.values():
        S.apply_palette(ob, mats)
else:
    bpy.ops.wm.open_mainfile(filepath=o.blend)
    for i, (name, c) in enumerate(S.PALETTE_SLOTS):
        m = bpy.data.materials.get(f'P_{i:02d}_{name}')
        if m:
            T.toon_material(m.name, c)
sc = bpy.context.scene
for ob in bpy.data.objects:
    if ob.type != 'MESH':
        continue
    if ob.name.startswith('I2_'):
        if o.state == 'bare':
            ob.hide_render = True
            continue
        for k, m in enumerate(ob.data.materials):
            key = SHIP_MATS[k]
            ob.data.materials[k] = (T.glow_material('TK_glow', GLOW, 1.0) if key == 'glow'
                                    else T.toon_material(f'TK_{key}', PAL[KIT[key]]))
    if o.state == 'bare' and ob.name.startswith('SM_AirshipR3'):
        ob.hide_render = True
    if any(ob.name.startswith(h) for h in o.hide.split(',') if h):
        ob.hide_render = True
nm = sum(T.mark_small_islands(ob) for ob in bpy.data.objects if ob.type == 'MESH' and not ob.hide_render)
print('marked faces', nm, round(time.time() - T0, 1))
T.toon_world(sc, o.samples)
os.makedirs(o.out, exist_ok=True)
for shot in o.shots.split(','):
    T.set_shot(sc, shot, o.scale, shots=LS.SH)
    T.ink_lines(sc, 2.4 * o.scale, 1.2 * o.scale)
    sc.render.image_settings.file_format = 'JPEG'
    sc.render.image_settings.quality = 92
    sc.render.filepath = os.path.join(o.out, f'{shot}_{o.state}{"_" + o.tag if o.tag else ""}.jpg')
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print('rendered', shot, round(time.time() - t, 1), flush=True)
print('total', round(time.time() - T0, 1))
