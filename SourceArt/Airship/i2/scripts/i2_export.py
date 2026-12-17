"""Iteration 2 export, step 3: the FBX files, with round 3's FBX settings and transforms (rig_export.py --round3 and
r3_export_static.py), from <out>/i2_export.blend (i2_prep.py; never saved).

  python3 i2_export.py [--out DIR]

Writes <out>/fbx/:
  SK_Airship.fbx, SK_Airship_LOD1.fbx, SK_Airship_LOD2.fbx   Armature + SM_Airship + 30 props + SM_AirshipR3Detail_Moving
        (the LOD files carry the object SM_AirshipR3Detail_Moving_LOD1 / _LOD2 instead, as round 3's did), centimetres,
        Y-up file with the data pre-rotated so the Armature and mesh nodes are the identity, primary bone axis Z,
        secondary X, no leaf bones
  SM_AirshipR3_HullDetail.fbx, _LOD1.fbx, _LOD2.fbx        the Hull-bone detail, no armature, no skin: vertices at UE
        (100x, -100y, 100z) of Blender metres, in the SK component's space (socket Hull)
  SM_AirshipTurret_Base.fbx, SM_AirshipTurret_Gun.fbx      round 3's files, copied (the turrets did not change)
"""
import sys, os, json, math, time, hashlib, shutil, argparse
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from i2_paths import REPO, WORK, OUT as OUT_DEFAULT, R3 as R3_SCRIPTS, I2_BLEND  # noqa: E402  (sys.path: R3, KIT, HERE)
import bpy
import numpy as np
from mathutils import Matrix
import r3_common as RC

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=OUT_DEFAULT)
ap.add_argument('--r3', default=os.path.join(REPO, 'SourceArt/Airship/r3'))
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
OUT = A.out
FBXD = os.path.join(OUT, 'fbx')
os.makedirs(FBXD, exist_ok=True)
EXPORT_BLEND = os.path.join(OUT, 'i2_export.blend')
T0 = time.time()


def log(*a):
    print('[i2_export %6.1fs]' % (time.time() - T0), *a, flush=True)


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


S_ = Matrix.Scale(100.0, 4)
RX = Matrix.Rotation(math.radians(90), 4, 'X')
rep = dict(started=time.strftime('%Y-%m-%d %H:%M:%S'), export_blend=EXPORT_BLEND, export_blend_md5=md5(EXPORT_BLEND), files={})


def corner_normals(me):
    cn = np.empty(len(me.loops) * 3); me.corner_normals.foreach_get('vector', cn)
    return cn.reshape(-1, 3)


def set_normals(me, cn, M):
    """Mesh.transform re-encodes custom normals against the moved geometry: on the kit's narrow bevel strips that
    turned some corner normals by up to 7 degrees. Set them again from the source's corner normals, rotated"""
    R = np.array(M.to_3x3().normalized())
    n = cn @ R.T
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    me.normals_split_custom_set(n.tolist())


def tris(me):
    return int(sum(len(p.vertices) - 2 for p in me.polygons))


def export_sk(lod):
    """rig_export.py --round3 [--lod N], on the iteration 2 export blend"""
    bpy.ops.wm.open_mainfile(filepath=EXPORT_BLEND)
    sc = bpy.context.scene
    arm = bpy.data.objects['Armature']
    names = sorted([o.name for o in bpy.data.objects if o.type == 'MESH' and
                    (o.name == RC.HULL_OBJ or o.name.startswith(RC.PROP_PREFIX))]) + [RC.MOVING + ('_LOD%d' % lod if lod else '')]
    meshes = [bpy.data.objects[n] for n in names]
    for o in meshes:
        assert o.parent == arm and any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers), o.name
    assert len(meshes) == 32, len(meshes)
    assert [o.name for o in meshes] == sorted(o.name for o in meshes)
    assert meshes[0].name == RC.HULL_OBJ and meshes[-1].name.startswith(RC.MOVING)
    assert [m.name for m in meshes[0].data.materials] == [RC.MAT_HULL]
    assert all([m.name for m in o.data.materials] == [RC.MAT_PROPS] for o in meshes[1:-1])
    assert [m.name for m in meshes[-1].data.materials] == [RC.MAT_DETAIL], [m.name for m in meshes[-1].data.materials]
    assert [u.name for u in meshes[0].data.uv_layers] == [RC.UV_INK, RC.UV_PAL, RC.UV_HULL_INK]
    assert all([u.name for u in o.data.uv_layers] == [RC.UV_INK, RC.UV_PAL] for o in meshes[1:])
    bpy.context.view_layer.objects.active = arm
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in [arm] + meshes:
        o.hide_set(False); o.hide_viewport = False; o.select_set(True)
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    if arm.animation_data:
        arm.animation_data_clear()
    mesh_world = {o.name: o.matrix_world.copy() for o in meshes}
    arm.data.transform(RX.inverted() @ S_ @ arm.matrix_world)
    arm.matrix_world = RX
    for o in meshes:
        cn = corner_normals(o.data) if o is meshes[-1] else None
        o.data.transform(RX.inverted() @ S_ @ mesh_world[o.name])
        if cn is not None:
            set_normals(o.data, cn, RX.inverted() @ mesh_world[o.name])
        o.parent = arm; o.matrix_parent_inverse.identity(); o.matrix_world = RX
    sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 0.01
    arm.name = 'Armature'; arm.data.name = 'Armature'
    bpy.context.view_layer.update()
    path = os.path.join(FBXD, 'SK_Airship.fbx' if lod == 0 else 'SK_Airship_LOD%d.fbx' % lod)
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={'ARMATURE', 'MESH'},
        global_scale=1.0, apply_unit_scale=True, apply_scale_options='FBX_SCALE_UNITS',
        use_space_transform=True, bake_space_transform=False, axis_forward='-Z', axis_up='Y',
        use_mesh_modifiers=True, mesh_smooth_type='FACE', use_tspace=False, use_triangles=False,
        use_custom_props=False, add_leaf_bones=False, primary_bone_axis='Z', secondary_bone_axis='X',
        use_armature_deform_only=False, armature_nodetype='NULL', path_mode='STRIP', embed_textures=False,
        bake_anim=False)
    r = dict(path=path, bytes=os.path.getsize(path), md5=md5(path), meshes=len(meshes),
             tris=sum(tris(o.data) for o in meshes), moving_tris=tris(meshes[-1].data), moving_object=meshes[-1].name)
    log('exported', os.path.basename(path), {k: r[k] for k in ('bytes', 'tris', 'moving_tris')})
    return r


def export_static(lod):
    """r3_export_static.py --only hull --lod N"""
    bpy.ops.wm.open_mainfile(filepath=EXPORT_BLEND)
    sc = bpy.context.scene
    sc.unit_settings.system = 'METRIC'; sc.unit_settings.scale_length = 0.01
    name = RC.HULLDET + ('_LOD%d' % lod if lod else '')
    src = bpy.data.objects[name]
    assert np.allclose(np.array(src.matrix_world), np.eye(4)), src.name
    assert [m.name for m in src.data.materials] == [RC.MAT_DETAIL], [m.name for m in src.data.materials]
    assert [u.name for u in src.data.uv_layers] == [RC.UV_INK, RC.UV_PAL], [u.name for u in src.data.uv_layers]
    assert sorted({g.name for g in src.vertex_groups}) == ['Hull']
    src.name = name + '_src'
    me = src.data.copy()
    me.name = name
    cn = corner_normals(src.data)
    me.transform(RX.inverted() @ S_ @ src.matrix_world)
    set_normals(me, cn, RX.inverted() @ src.matrix_world)
    coll = bpy.data.collections.new('I2_StaticExport')
    sc.collection.children.link(coll)
    ex = bpy.data.objects.new(name, me)
    coll.objects.link(ex)
    ex.vertex_groups.clear()
    ex.matrix_world = RX
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ex.select_set(True)
    bpy.context.view_layer.objects.active = ex
    bpy.context.view_layer.update()
    assert ex.name == name
    path = os.path.join(FBXD, name + '.fbx')
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={'MESH'},
        global_scale=1.0, apply_unit_scale=True, apply_scale_options='FBX_SCALE_UNITS',
        use_space_transform=True, bake_space_transform=False, axis_forward='-Z', axis_up='Y',
        use_mesh_modifiers=True, mesh_smooth_type='FACE', use_tspace=False, use_triangles=False,
        use_custom_props=False, add_leaf_bones=False, path_mode='STRIP', embed_textures=False, bake_anim=False)
    r = dict(path=path, bytes=os.path.getsize(path), md5=md5(path), verts=len(me.vertices), faces=len(me.polygons),
             tris=tris(me), uv_layers=[u.name for u in me.uv_layers], materials=[m.name for m in me.materials])
    log('exported', os.path.basename(path), {k: r[k] for k in ('bytes', 'tris', 'uv_layers', 'materials')})
    return r


for lod in (0, 1, 2):
    rep['files'][os.path.basename('SK_Airship.fbx' if lod == 0 else 'SK_Airship_LOD%d.fbx' % lod)] = export_sk(lod)
for lod in (0, 1, 2):
    n = RC.HULLDET + ('_LOD%d' % lod if lod else '')
    rep['files'][n + '.fbx'] = export_static(lod)
for n in RC.TURRETS.values():
    s_, d_ = os.path.join(A.r3, n + '.fbx'), os.path.join(FBXD, n + '.fbx')
    shutil.copyfile(s_, d_)
    rep['files'][n + '.fbx'] = dict(path=d_, bytes=os.path.getsize(d_), md5=md5(d_), copied_from=s_)
rep['seconds'] = round(time.time() - T0, 1)
with open(os.path.join(OUT, 'export_report.json'), 'w') as f:
    json.dump(rep, f, indent=1)
log('done')
sys.stdout.flush()
os._exit(0)
