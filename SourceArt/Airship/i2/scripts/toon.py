"""Round 3's toon look (SourceArt/Airship/scripts/detail_render.py: toon_material, ink_lines, toon_world) for the
iteration 2 sample renders, so before (round 3) and after line up. EEVEE runs on Mesa: EGL_PLATFORM=surfaceless.
Rivets and bolts get no ink, as in round 3: small loose islands carry a Freestyle face mark."""
import bpy, math
import numpy as np
from mathutils import Vector
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

INK = (0.075, 0.085, 0.12)
BG = (0.62, 0.66, 0.74)

SHOTS = {   # round 3's shots (detail_render.SHOTS): camera, target, lens mm or ('ortho', scale), resolution
    'side': ((6.0, 70.0, 2.0), (6.0, 0.0, 2.0), ('ortho', 58.0), (2560, 1100)),
    'q34': ((12.25, 25.75, -9.85), (-1.5, 7.0, -0.6), 35.0, (1920, 1080)),
    'close_flank': ((-0.6, 13.8, -1.6), (-2.6, 8.3, -0.5), 28.0, (1920, 1080)),
    'close_pod': ((7.6, 9.7, -4.6), (3.9, 5.5, -2.5), 28.0, (1920, 1080)),
    'pocket': ((9.5, 12.5, -0.8), (3.9, 4.9, 0.6), 30.0, (1920, 1080)),
    'below': ((-1.5, 10.5, -10.0), (-1.5, 6.0, -1.5), 32.0, (1920, 1080)),
    'pod_low': ((7.2, 9.8, -8.6), (3.7, 5.0, -4.2), 30.0, (1920, 1080)),
}


def toon_material(name, col):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    dif = nt.nodes.new('ShaderNodeBsdfDiffuse')
    dif.inputs['Color'].default_value = (1, 1, 1, 1)
    s2r = nt.nodes.new('ShaderNodeShaderToRGB')
    bw = nt.nodes.new('ShaderNodeRGBToBW')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.interpolation = 'CONSTANT'
    el = ramp.color_ramp.elements
    el[0].position = 0.0; el[0].color = (0.40, 0.40, 0.46, 1)
    el[1].position = 0.12; el[1].color = (0.70, 0.70, 0.74, 1)
    e3 = el.new(0.45); e3.color = (1.0, 1.0, 1.0, 1)
    mix = nt.nodes.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.inputs['Factor'].default_value = 1.0
    mix.inputs[6].default_value = tuple(col) + (1.0,)
    em = nt.nodes.new('ShaderNodeEmission')
    nt.links.new(dif.outputs[0], s2r.inputs[0])
    nt.links.new(s2r.outputs['Color'], bw.inputs[0])
    nt.links.new(bw.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs['Color'], mix.inputs[7])
    nt.links.new(mix.outputs[2], em.inputs['Color'])
    nt.links.new(em.outputs[0], out.inputs['Surface'])
    m.diffuse_color = tuple(col) + (1.0,)
    return m


def glow_material(name, col, strength=1.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = tuple(col) + (1.0,)
    em.inputs['Strength'].default_value = strength
    nt.links.new(em.outputs[0], out.inputs['Surface'])
    return m


def ink_lines(scene, heavy, fine, color=INK, material_boundary=True):
    """heavy = silhouettes, outer contours and open borders; fine = creases and material boundaries; both skip
    faces with a Freestyle mark (rivets)"""
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = 'ABSOLUTE'
    scene.render.line_thickness = 1.0
    vl = scene.view_layers[0]
    vl.use_freestyle = True
    fs = vl.freestyle_settings
    fs.crease_angle = math.radians(138)
    fs.use_culling = True
    while len(fs.linesets):
        fs.linesets.remove(fs.linesets[0])
    for name, th, kinds in (('InkHeavy', heavy, ('silhouette', 'border', 'external_contour')),
                            ('InkFine', fine, ('crease',) + (('material_boundary',) if material_boundary else ()))):
        ls = fs.linesets.new(name)
        ls.select_by_visibility = True
        ls.visibility = 'VISIBLE'
        ls.select_by_edge_types = True
        for a in ('silhouette', 'border', 'crease', 'external_contour', 'material_boundary', 'contour'):
            setattr(ls, 'select_' + a, a in kinds)
        ls.select_by_face_marks = True
        ls.face_mark_negation = 'EXCLUSIVE'
        ls.face_mark_condition = 'ONE'
        st = ls.linestyle or bpy.data.linestyles.new(name)
        ls.linestyle = st
        st.color = color
        st.thickness = th
        st.thickness_position = 'CENTER'


def toon_world(scene, samples=16):
    sun = bpy.data.lights.get('PreviewSunToon') or bpy.data.lights.new('PreviewSunToon', 'SUN')
    sun.energy = 4.0
    sun.angle = math.radians(0.5)
    so = bpy.data.objects.get('PreviewSunToon') or bpy.data.objects.new('PreviewSunToon', sun)
    if so.name not in scene.collection.objects:
        scene.collection.objects.link(so)
    so.rotation_euler = (math.radians(50), math.radians(-12), math.radians(150))
    world = scene.world or bpy.data.worlds.new('W')
    scene.world = world
    world.use_nodes = True
    wt = world.node_tree
    wt.nodes.clear()
    wout = wt.nodes.new('ShaderNodeOutputWorld')
    lp = wt.nodes.new('ShaderNodeLightPath')
    amb = wt.nodes.new('ShaderNodeBackground'); amb.inputs['Color'].default_value = BG + (1.0,)
    amb.inputs['Strength'].default_value = 0.35
    cam = wt.nodes.new('ShaderNodeBackground'); cam.inputs['Color'].default_value = BG + (1.0,)
    cam.inputs['Strength'].default_value = 1.0
    mx = wt.nodes.new('ShaderNodeMixShader')
    wt.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0])
    wt.links.new(amb.outputs[0], mx.inputs[1]); wt.links.new(cam.outputs[0], mx.inputs[2])
    wt.links.new(mx.outputs[0], wout.inputs['Surface'])
    scene.render.engine = 'BLENDER_EEVEE'
    try:
        scene.eevee.taa_render_samples = samples
    except Exception:
        pass
    scene.view_settings.view_transform = 'Standard'
    scene.view_settings.look = 'None'


def mark_small_islands(ob, max_diag=0.09):
    """Freestyle face mark on loose parts smaller than max_diag (rivets, bolts): round 3 inks no rivets"""
    me = ob.data
    nv = len(me.vertices)
    if nv == 0:
        return 0
    ev = np.zeros(len(me.edges) * 2, np.int64); me.edges.foreach_get('vertices', ev); ev = ev.reshape(-1, 2)
    g = coo_matrix((np.ones(len(ev)), (ev[:, 0], ev[:, 1])), shape=(nv, nv))
    n, lab = connected_components(g, directed=False)
    co = np.zeros(nv * 3); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3)
    lo = np.full((n, 3), np.inf); hi = np.full((n, 3), -np.inf)
    np.minimum.at(lo, lab, co); np.maximum.at(hi, lab, co)
    small = np.linalg.norm(hi - lo, axis=1) < max_diag
    ls = np.zeros(len(me.polygons), np.int64); me.polygons.foreach_get('loop_start', ls)
    lv = np.zeros(len(me.loops), np.int64); me.loops.foreach_get('vertex_index', lv)
    fm = small[lab[lv[ls]]]
    a = me.attributes.get('freestyle_face') or me.attributes.new('freestyle_face', 'BOOLEAN', 'FACE')
    a.data.foreach_set('value', fm)
    return int(fm.sum())


def camera(scene):
    cam = bpy.data.objects.get('ToonCam')
    if cam is None:
        cam = bpy.data.objects.new('ToonCam', bpy.data.cameras.new('ToonCam'))
        scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_start = 0.1
    cam.data.clip_end = 400.0
    return cam


def set_shot(scene, name, scale=1.0, shots=None):
    loc, tgt, lens, res = (shots or SHOTS)[name]
    cam = camera(scene)
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    if isinstance(lens, tuple):
        cam.data.type = 'ORTHO'; cam.data.ortho_scale = lens[1]
    else:
        cam.data.type = 'PERSP'; cam.data.lens = lens
    scene.render.resolution_x = int(res[0] * scale)
    scene.render.resolution_y = int(res[1] * scale)
    scene.render.resolution_percentage = 100
