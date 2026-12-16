"""Render the jetpacks on the mech: colour (with the mech's ink outline) and clay.
python3 render_final.py <mode: color|clay> <view,...|all> [res_scale] [samples]"""
import sys, math
sys.path.insert(0, '/home/user/work/jp')
import bpy
from mathutils import Vector
import scene
from scene import PAL, lin

mode = sys.argv[1] if len(sys.argv) > 1 else 'color'
views = sys.argv[2].split(',') if len(sys.argv) > 2 else ['all']
rs = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
samples = int(sys.argv[4]) if len(sys.argv) > 4 else 48
OUTDIR = '/home/user/work/out/Previews'
import os
os.makedirs(OUTDIR, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath='/home/user/work/mech_only.blend')
mech = bpy.data.objects['SKM_Mech']
mech.data.flip_normals()    # mech_only.blend was saved with inward-facing winding; the ink shell needs it right
import numpy as np
_sec = np.zeros(len(mech.data.polygons), np.int32)
mech.data.polygons.foreach_get('material_index', _sec)    # section ids; materials.clear() resets them


def restore_sections():
    mech.data.polygons.foreach_set('material_index', _sec)
    mech.data.update()
with bpy.data.libraries.load('/home/user/work/out/MechJetpack.blend') as (src, dst):
    dst.objects = [n for n in src.objects if n.startswith('SM_MechJetpack')]
jp = []
for o in dst.objects:
    bpy.context.scene.collection.objects.link(o)
    jp.append(o)


def mech_mats():
    spec = {'paint': (0.30, 0.55), 'paint2': (0.45, 0.5), 'metal': (0.85, 0.38)}
    out = {}
    for k, (mt, rg) in spec.items():
        m = bpy.data.materials.new('MECH_' + k)
        m.use_nodes = True
        N, L = m.node_tree.nodes, m.node_tree.links
        b = N['Principled BSDF']
        tc = N.new('ShaderNodeTexCoord')
        nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 9.0
        L.new(tc.outputs['Object'], nz.inputs['Vector'])
        mr = N.new('ShaderNodeMapRange'); mr.inputs['To Min'].default_value = 0.8; mr.inputs['To Max'].default_value = 1.15
        L.new(nz.outputs['Fac'], mr.inputs['Value'])
        mul = N.new('ShaderNodeMixRGB'); mul.blend_type = 'MULTIPLY'; mul.inputs['Fac'].default_value = 1
        mul.inputs[1].default_value = lin(PAL[k])
        L.new(mr.outputs['Result'], mul.inputs[2])
        L.new(mul.outputs[0], b.inputs['Base Color'])
        b.inputs['Metallic'].default_value = mt
        b.inputs['Roughness'].default_value = rg
        out[k] = m
    return out


if mode == 'clay':
    c = scene.clay_mat()
    mech.data.materials.clear(); mech.data.materials.append(c)
    restore_sections()
    import bmesh
    # drop the outline shell for clay
    bm = bmesh.new(); bm.from_mesh(mech.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index == 19], context='FACES')
    bm.to_mesh(mech.data); bm.free()
    for o in jp:
        me = o.data
        # hide outline faces by giving them a transparent material
        ink = bpy.data.materials.new('none'); ink.use_nodes = True
        nt = ink.node_tree
        nt.nodes.remove(nt.nodes['Principled BSDF'])
        tr = nt.nodes.new('ShaderNodeBsdfTransparent')
        nt.links.new(tr.outputs[0], nt.nodes['Material Output'].inputs['Surface'])
        me.materials[0] = c
        me.materials[1] = c
        me.materials[2] = ink
    mech.data.polygons.foreach_set('material_index', np.zeros(len(mech.data.polygons), np.int32))
else:
    mm = mech_mats()
    outline = bpy.data.materials['M_Outline_preview'] if 'M_Outline_preview' in bpy.data.materials else None
    mech.data.materials.clear()
    order = ['paint', 'paint2', 'paint', 'paint2', 'metal', 'paint2', 'paint', 'metal', 'paint', 'paint2',
             'metal', 'paint', 'metal', 'paint2', 'paint2', 'metal', 'metal', 'paint', 'metal']
    for k in order:
        mech.data.materials.append(mm[k])
    mech.data.materials.append(jp[0].data.materials[2])     # the outline shell gets the ink outline too
    restore_sections()

sc = scene.setup_render((int(1920 * rs), int(1080 * rs)), samples)
sc.cycles.transparent_max_bounces = 16
sc.view_settings.exposure = 0.35

V = {  # name: target, azimuth, elevation, distance, lens, aspect
    'hero_back34': ((-0.15, 0.0, 0.76), 212, 12, 3.9, 50, 'wide'),
    'hero_rear': ((-0.2, 0.0, 0.76), 180, 6, 3.9, 50, 'wide'),
    'hero_side': ((-0.12, 0.0, 0.76), 270, 4, 3.9, 50, 'wide'),
    'hero_front34': ((0.0, 0.0, 0.76), 35, 10, 4.0, 50, 'wide'),
    'close_back': ((-0.37, 0.0, 1.09), 200, 20, 1.25, 50, 'wide'),
    'close_engine': ((-0.43, -0.25, 1.10), 235, 10, 0.95, 50, 'wide'),
    'close_nozzles': ((-0.42, 0.0, 0.95), 190, -28, 1.2, 50, 'wide'),
    'close_foot_l': ((-0.17, 0.262, 0.13), 150, 14, 0.75, 50, 'wide'),
    'close_foot_r': ((-0.17, -0.262, 0.13), 215, 18, 0.75, 50, 'wide'),
    'top_back': ((-0.33, 0.0, 1.05), 185, 62, 1.6, 50, 'wide'),
}
for name, (tgt, az, el, dist, lens, asp) in V.items():
    if views != ['all'] and name not in views:
        continue
    scene.shoot(f'{OUTDIR}/{name}_{mode}.png', tgt, az, el, dist, lens)
