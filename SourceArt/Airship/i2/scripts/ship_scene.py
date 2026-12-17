"""Load the round 3 airship (SK + hull detail) in world metres, colour it from its palette, cut round 3's zone 1 detail.
Blender world metres: +X bow, +Y port, +Z up (UE cm = 100x, -100y, 100z)."""
import bpy, bmesh, math, json
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

from i2_paths import REPO  # noqa: E402
R3 = REPO + '/SourceArt/Airship/r3/'
PALETTE_SLOTS = [
    ('paint_yellow', (0.95, 0.68, 0.21)), ('paint_ochre', (0.83, 0.54, 0.15)), ('paint_orange', (0.85, 0.38, 0.12)),
    ('rust_red', (0.50, 0.20, 0.12)), ('rust_dark', (0.34, 0.14, 0.09)), ('dark_metal', (0.17, 0.16, 0.16)),
    ('machinery', (0.28, 0.29, 0.31)), ('steel', (0.50, 0.52, 0.55)), ('copper', (0.70, 0.36, 0.17)),
    ('brass', (0.76, 0.58, 0.24)), ('bolt', (0.33, 0.30, 0.27)), ('wood', (0.45, 0.30, 0.18)),
    ('hull_paint', (0.90, 0.60, 0.17)), ('deck', (0.52, 0.46, 0.38)), ('recess', (0.20, 0.17, 0.16)),
    ('glass', (0.85, 0.85, 0.70)), ('keel_block', (0.50, 0.20, 0.12)), ('prop_wood', (0.45, 0.30, 0.18)),
    ('prop_metal', (0.17, 0.16, 0.16)), ('prop_gun', (0.28, 0.29, 0.31)),
    ('spare_20', (1, 0, 1)), ('spare_21', (1, 0, 1)), ('spare_22', (1, 0, 1)), ('spare_23', (1, 0, 1))]

# zone 1 (round 3 rules, detail_zones.py): port flank x -11.55 .. 6.95, chart angle above -56 deg, + pod FL
X_AFT, X_FWD, BILGE_PHI = -11.55, 6.95, -56.0
CHART_AY, CHART_AZ = 1.5, 0.3
POD_T0 = {'FL': (3.83303, 4.65572, -1.33381), 'FR': (3.83303, -4.91791, -1.52989),
          'RL': (-7.16697, 5.13032, -1.60362), 'RR': (-7.16697, -5.76756, -1.63902)}
POD_AXIS = (-0.139173, 0.0, -0.990268)
POCKET_R = 2.85


def chart_phi(p, side=1):
    return math.degrees(math.atan2(p[2] - CHART_AZ, side * (p[1] - side * CHART_AY)))


def load_ship(hull_detail=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=R3 + 'SK_Airship.fbx')
    if hull_detail:
        bpy.ops.import_scene.fbx(filepath=R3 + 'SM_AirshipR3_HullDetail.fbx')
    for o in list(bpy.data.objects):
        if o.type == 'MESH':
            mw = o.matrix_world.copy()
            if o.data.users > 1:
                o.data = o.data.copy()
            o.parent = None
            o.data.transform(mw)
            o.matrix_world = Matrix.Identity(4)
            for m in list(o.modifiers):
                o.modifiers.remove(m)
    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            bpy.data.objects.remove(o)
    return {o.name: o for o in bpy.data.objects}


def face_palette(me):
    """palette slot per face from the R3Palette UV (u = slot index)"""
    uv = me.uv_layers.get('R3Palette')
    n = len(me.polygons)
    if uv is None:
        return np.zeros(n, np.int32)
    lu = np.zeros(len(me.loops) * 2)
    uv.data.foreach_get('uv', lu)
    ls = np.zeros(n, np.int32)
    me.polygons.foreach_get('loop_start', ls)
    u = lu.reshape(-1, 2)[ls, 0]
    return np.clip(np.rint(u).astype(np.int32), 0, 23)       # u = palette index, v = 0


def face_bone(ob):
    """dominant vertex group name per face (rigid skin)"""
    me = ob.data
    names = {g.index: g.name for g in ob.vertex_groups}
    vg = np.full(len(me.vertices), -1, np.int32)
    for v in me.vertices:
        if v.groups:
            vg[v.index] = max(v.groups, key=lambda g: g.weight).group
    ls = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get('loop_start', ls)
    lv = np.zeros(len(me.loops), np.int32)
    me.loops.foreach_get('vertex_index', lv)
    fg = vg[lv[ls]]
    return [names.get(i, '') for i in fg]


def face_centers(me):
    c = np.zeros(len(me.polygons) * 3)
    me.polygons.foreach_get('center', c)
    return c.reshape(-1, 3)


def pod_coords(p, pod):
    t0 = np.array(POD_T0[pod]); a = np.array(POD_AXIS)
    d = p - t0
    h = d @ a
    r = np.linalg.norm(d - np.outer(h, a), axis=1)
    return h, r


def in_zone1(cent, bones=None):
    """round 3 zone 1 membership for detail faces (centroids, metres)"""
    x, y, z = cent[:, 0], cent[:, 1], cent[:, 2]
    phi = np.degrees(np.arctan2(z - CHART_AZ, y - CHART_AY))
    flank = (y > 1.0) & (x > X_AFT) & (x < X_FWD) & (phi > BILGE_PHI) & (z < 2.9)
    h, r = pod_coords(cent, 'FL')
    pocket = (r < POCKET_R + 0.3) & (h > -3.2) & (h < 6.0)
    m = flank | pocket
    if bones is not None:
        b = np.array([n.startswith('Thruster_FL') for n in bones])
        m = m | b
    return m


def delete_faces(ob, mask):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.nonzero(mask)[0]], context='FACES')
    bm.to_mesh(ob.data); bm.free()


def cut_r3_zone1(objs):
    n = 0
    for name in ('SM_AirshipR3_HullDetail', 'SM_AirshipR3Detail_Moving'):
        ob = objs.get(name)
        if not ob:
            continue
        cent = face_centers(ob.data)
        bones = face_bone(ob) if ob.vertex_groups else None
        m = in_zone1(cent, bones)
        delete_faces(ob, m)
        n += int(m.sum())
    return n


def palette_materials(prefix, colours=None):
    mats = []
    for i, (name, c) in enumerate(PALETTE_SLOTS):
        m = bpy.data.materials.new(f'{prefix}{i:02d}_{name}')
        m.use_nodes = True
        b = m.node_tree.nodes['Principled BSDF']
        col = (colours or {}).get(name, c)
        b.inputs['Base Color'].default_value = (*col, 1)
        b.inputs['Roughness'].default_value = 0.6
        mats.append(m)
    return mats


def apply_palette(ob, mats):
    idx = face_palette(ob.data)
    ob.data.materials.clear()
    for m in mats:
        ob.data.materials.append(m)
    ob.data.polygons.foreach_set('material_index', idx)
    ob.data.update()


def hull_bvh(objs, bone_filter=('Hull',)):
    """BVH of SM_Airship faces skinned to the given bones (the skin the details sit on)."""
    ob = objs['SM_Airship']
    me = ob.data
    fb = face_bone(ob)
    keep = np.array([b in bone_filter for b in fb])
    vs = np.zeros(len(me.vertices) * 3); me.vertices.foreach_get('co', vs); vs = vs.reshape(-1, 3)
    polys = [tuple(p.vertices) for i, p in enumerate(me.polygons) if keep[i]]
    return BVHTree.FromPolygons([Vector(v) for v in vs], polys), keep
