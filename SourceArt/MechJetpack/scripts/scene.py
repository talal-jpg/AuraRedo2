"""Preview scene: mech + jetpacks, clay or colour, Cycles."""
import sys
sys.path.insert(0, '/home/user/work/jp')
import bpy, math, importlib
from mathutils import Vector

PAL = {  # sRGB 0-255, sampled from the mech kit textures
    'paint': (44, 57, 54), 'paint2': (31, 41, 43), 'metal': (96, 102, 104), 'dark': (15, 19, 20),
    'brass': (160, 122, 58), 'glow': (40, 120, 255),
}


def lin(c):
    def f(x):
        x = x / 255
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return (f(c[0]), f(c[1]), f(c[2]), 1)


def clay_mat():
    m = bpy.data.materials.get('clay') or bpy.data.materials.new('clay')
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.5, 0.5, 0.5, 1)
    b.inputs['Roughness'].default_value = 0.55
    return m


def pbr_mats():
    out = {}
    spec = {'paint': (0.35, 0.55), 'paint2': (0.5, 0.5), 'metal': (0.9, 0.35), 'dark': (0.1, 0.7),
            'brass': (1.0, 0.32), 'glow': (0, 0.4)}
    for k, c in PAL.items():
        m = bpy.data.materials.new('JP_' + k)
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes['Principled BSDF']
        b.inputs['Base Color'].default_value = lin(c)
        b.inputs['Metallic'].default_value = spec[k][0]
        b.inputs['Roughness'].default_value = spec[k][1]
        if k == 'glow':
            b.inputs['Emission Color'].default_value = lin(c)
            b.inputs['Emission Strength'].default_value = 12.0
        out[k] = m
    return out


def setup_render(res=(1200, 1200), samples=32):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.device = 'CPU'
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Medium High Contrast'
    w = bpy.data.worlds.get('w') or bpy.data.worlds.new('w')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs[0].default_value = (0.30, 0.33, 0.37, 1)
    bg.inputs[1].default_value = 0.7
    for n in [o for o in bpy.data.objects if o.type == 'LIGHT']:
        bpy.data.objects.remove(n)
    for name, rot, e, col in (('key', (40, 10, -35), 3.8, (1, 0.97, 0.92)), ('rim', (60, 0, 160), 2.5, (0.75, 0.85, 1.0)),
                              ('fill', (75, 0, 60), 0.8, (1, 1, 1))):
        L = bpy.data.lights.new(name, 'SUN')
        L.energy = e
        L.color = col
        L.angle = math.radians(3)
        o = bpy.data.objects.new(name, L)
        sc.collection.objects.link(o)
        o.rotation_euler = [math.radians(a) for a in rot]
    if not sc.camera:
        cam = bpy.data.cameras.new('cam')
        co = bpy.data.objects.new('cam', cam)
        sc.collection.objects.link(co)
        sc.camera = co
    return sc


def shoot(path, target, az, el, dist, lens=50, ortho=None):
    sc = bpy.context.scene
    co = sc.camera
    co.data.lens = lens
    co.data.type = 'ORTHO' if ortho else 'PERSP'
    if ortho:
        co.data.ortho_scale = ortho
    d = Vector((math.cos(math.radians(el)) * math.cos(math.radians(az)),
                math.cos(math.radians(el)) * math.sin(math.radians(az)), math.sin(math.radians(el))))
    co.location = Vector(target) + d * dist
    co.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    co.data.clip_start = 0.01
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
