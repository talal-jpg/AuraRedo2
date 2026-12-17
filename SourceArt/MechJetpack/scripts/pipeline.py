"""Build -> UV -> bake -> outline hull -> socket-space FBX export for the mech jetpacks.
Run:  python3 pipeline.py [--fast]"""
import sys, os, math, json, time
sys.path.insert(0, '/home/user/work/jp')
import bpy, bmesh
import numpy as np
from mathutils import Vector, Matrix, Quaternion
import kit, build_back, build_foot, materials, scene

FAST = '--fast' in sys.argv
OUT = '/home/user/work/out'
os.makedirs(OUT + '/Textures', exist_ok=True)
os.makedirs(OUT + '/Export', exist_ok=True)
F = Matrix(((1, 0, 0), (0, -1, 0), (0, 0, 1)))           # UE <-> Blender handedness flip


def ue_q_to_mat(q):
    x, y, z, w = q
    return Matrix(((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
                   (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
                   (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y))))


def rotator_to_mat(p, yw, r):
    """UE FRotationMatrix(FRotator(P,Y,R)) as a column-axis 3x3 (columns = X,Y,Z axes)."""
    P, Y, R = math.radians(p), math.radians(yw), math.radians(r)
    SP, CP, SY, CY, SR, CR = math.sin(P), math.cos(P), math.sin(Y), math.cos(Y), math.sin(R), math.cos(R)
    X = Vector((CP * CY, CP * SY, SP))
    Yv = Vector((SR * SP * CY - CR * SY, SR * SP * SY + CR * CY, -SR * CP))
    Z = Vector((-(CR * SP * CY + SR * SY), CY * SR - CR * SP * SY, CR * CP))
    return Matrix((X, Yv, Z)).transposed()


def mat_to_rotator(m):
    X, Yv, Z = m.col[0], m.col[1], m.col[2]
    pitch = math.degrees(math.atan2(X.z, math.sqrt(X.x ** 2 + X.y ** 2)))
    yaw = math.degrees(math.atan2(X.y, X.x))
    SY = rotator_to_mat(pitch, yaw, 0).col[1]
    roll = math.degrees(math.atan2(Z.dot(SY), Yv.dot(SY)))
    return pitch, yaw, roll


BONES = json.load(open('/home/user/work/bones_global.json'))


def bone_ue(name):
    b = BONES[name]
    return Vector(b['t']), ue_q_to_mat(b['q'])


def socket_world_bl(bone, rel_loc, rel_rot):
    """UE socket (relative to bone) -> Blender world 4x4."""
    T, R = bone_ue(bone)
    Rs = R @ rotator_to_mat(*rel_rot)
    P = T + R @ Vector(rel_loc)
    M = (F @ Rs @ F).to_4x4()
    M.translation = Vector((P.x, -P.y, P.z)) * 0.01
    return M


def socket_rel_from_world_bl(bone, Mw):
    """Blender world 4x4 -> UE socket relative location / rotator on the bone."""
    T, R = bone_ue(bone)
    Rw = F @ Mw.to_3x3() @ F
    Pw = Vector((Mw.translation.x, -Mw.translation.y, Mw.translation.z)) * 100
    rel_R = R.transposed() @ Rw
    rel_L = R.transposed() @ (Pw - T)
    return tuple(round(v, 3) for v in rel_L), tuple(round(v, 3) for v in mat_to_rotator(rel_R))


# ---------------------------------------------------------------- socket frames
JETPACK_SOCKET = ((20.04, 20.00, 11.48), (-14.89, -135.59, 1.74))   # read from SK_Mech.uasset (chest)
S_BACK = socket_world_bl('chest', *JETPACK_SOCKET)
FOOT_PIVOT_L = Vector((-0.190, build_foot.FY, 0.150))
S_FOOT_L = Matrix.Translation(FOOT_PIVOT_L)                      # component-aligned in the ref pose
S_FOOT_R = Matrix.Translation((FOOT_PIVOT_L.x, -FOOT_PIVOT_L.y, FOOT_PIVOT_L.z))


def check_rotator_roundtrip():
    m = rotator_to_mat(*JETPACK_SOCKET[1])
    r = mat_to_rotator(m)
    assert all(abs(a - b) < 1e-6 for a, b in zip(r, JETPACK_SOCKET[1])), r


# ----------------------------------------------------------------------- helpers
def select_only(ob):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def unwrap(ob, margin):
    select_only(ob)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(58), island_margin=margin, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin=margin, rotate=True)
    bpy.ops.object.mode_set(mode='OBJECT')


def bake(ob, mats, res, prefix, samples):
    select_only(ob)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.render.bake.margin = 12
    sc.render.bake.margin_type = 'EXTEND'
    out = {}
    for which, tag, cs in (('color', 'Diff', 'sRGB'), ('metal', 'M', 'Non-Color'), ('rough', 'R', 'Non-Color'),
                           ('ao', 'AO', 'Non-Color'), ('normal', 'N', 'Non-Color')):
        t = time.time()
        img = bpy.data.images.new(f'T_{prefix}_{tag}', res, res, alpha=False)
        img.colorspace_settings.name = cs
        materials.set_pass(mats, which, img)
        sc.cycles.samples = samples if which in ('color', 'ao', 'normal') else max(4, samples // 2)
        if which == 'normal':
            bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT')
        else:
            bpy.ops.object.bake(type='EMIT')
        path = f'{OUT}/Textures/T_{prefix}_{tag}.png'
        img.filepath_raw = path
        img.file_format = 'PNG'
        img.save()
        out[tag] = img
        print(f'  baked {prefix} {tag} {res}px in {time.time() - t:.1f}s', flush=True)
    materials.set_pass(mats, 'shade', out['Diff'])
    return out


def to_directx_normal(path_in, path_out):
    from PIL import Image
    im = np.array(Image.open(path_in).convert('RGB'))
    im[..., 1] = 255 - im[..., 1]
    Image.fromarray(im).save(path_out)


def outline_hull(ob, voxel, offset, ratio):
    tmp = ob.copy()
    tmp.data = ob.data.copy()
    bpy.context.scene.collection.objects.link(tmp)
    rm = tmp.modifiers.new('rm', 'REMESH'); rm.mode = 'VOXEL'; rm.voxel_size = voxel; rm.adaptivity = 0.0
    sm = tmp.modifiers.new('sm', 'SMOOTH'); sm.factor = 0.6; sm.iterations = 4
    dc = tmp.modifiers.new('dc', 'DECIMATE'); dc.ratio = ratio
    ds = tmp.modifiers.new('ds', 'DISPLACE'); ds.mid_level = 0.0; ds.strength = offset
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp)
    bm = bmesh.new(); bm.from_mesh(me)
    for f in bm.faces:
        f.normal_flip()
        f.smooth = True
    bm.to_mesh(me); bm.free()
    return me


def assemble(ob, hull_me, final_mats):
    """Collapse the 6 kit slots to Body/Glow, append the flipped outline hull as slot 2."""
    me = ob.data
    glow_i = kit.MATS.index('glow')
    idx = np.zeros(len(me.polygons), np.int32)
    me.polygons.foreach_get('material_index', idx)
    me.materials.clear()
    for m in final_mats:
        me.materials.append(m)
    me.polygons.foreach_set('material_index', np.where(idx == glow_i, 1, 0).astype(np.int32))
    me.update()
    bm = bmesh.new(); bm.from_mesh(me)
    n_before = len(bm.faces)
    bm.from_mesh(hull_me)
    bm.faces.ensure_lookup_table()
    for f in bm.faces[n_before:]:
        f.material_index = 2
    bm.to_mesh(me); bm.free()
    bpy.data.meshes.remove(hull_me)
    try:
        me.set_sharp_from_angle(angle=math.radians(35))
    except Exception:
        pass


def export(ob, S, sockets, path):
    """Move the mesh into the socket's frame (pivot = socket), add SOCKET_ empties, write FBX."""
    inv = S.inverted()
    me = ob.data.copy()
    me.transform(inv)
    exp = bpy.data.objects.new(ob.name, me)
    bpy.context.scene.collection.objects.link(exp)
    empties = []
    for name, (pos, d) in sockets.items():
        e = bpy.data.objects.new('SOCKET_' + name, None)
        e.empty_display_type = 'ARROWS'
        e.empty_display_size = 0.05
        bpy.context.scene.collection.objects.link(e)
        Mw = kit.frame(pos, d, (0, 0, 1)) @ Matrix(((0, 0, -1, 0), (0, 1, 0, 0), (1, 0, 0, 0), (0, 0, 0, 1)))
        e.parent = exp
        e.matrix_parent_inverse = Matrix.Identity(4)
        e.matrix_basis = inv @ Mw          # socket +X = exhaust direction
        empties.append(e)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    exp.select_set(True)
    for e in empties:
        e.select_set(True)
    bpy.context.view_layer.objects.active = exp
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={'MESH', 'EMPTY'},
                             mesh_smooth_type='FACE', use_tspace=True, add_leaf_bones=False,
                             apply_unit_scale=True, apply_scale_options='FBX_SCALE_NONE', bake_anim=False,
                             path_mode='STRIP', axis_forward='-Z', axis_up='Y')
    for e in empties:
        bpy.data.objects.remove(e)
    bpy.data.objects.remove(exp)
    bpy.data.meshes.remove(me)


def mirror_y(ob, name):
    me = ob.data.copy()
    me.transform(Matrix.Scale(-1, 4, (0, 1, 0)))
    bm = bmesh.new(); bm.from_mesh(me)
    for f in bm.faces:
        f.normal_flip()
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def preview_materials(tex, prefix):
    """Image-textured preview of what Unreal gets (Diff/M/R/N/AO)."""
    m = bpy.data.materials.new('MI_' + prefix)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    b = N['Principled BSDF']
    def tx(tag):
        n = N.new('ShaderNodeTexImage'); n.image = tex[tag]; return n
    d, mt, r, ao, nn = tx('Diff'), tx('M'), tx('R'), tx('AO'), tx('N')
    mul = N.new('ShaderNodeMixRGB'); mul.blend_type = 'MULTIPLY'; mul.inputs['Fac'].default_value = 0.6
    L.new(d.outputs['Color'], mul.inputs[1]); L.new(ao.outputs['Color'], mul.inputs[2])
    L.new(mul.outputs[0], b.inputs['Base Color'])
    L.new(mt.outputs['Color'], b.inputs['Metallic'])
    L.new(r.outputs['Color'], b.inputs['Roughness'])
    nm = N.new('ShaderNodeNormalMap')
    L.new(nn.outputs['Color'], nm.inputs['Color']); L.new(nm.outputs['Normal'], b.inputs['Normal'])
    return m


def glow_material():
    m = bpy.data.materials.get('M_Emissive_preview') or bpy.data.materials.new('M_Emissive_preview')
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = scene.lin(scene.PAL['glow'])
    b.inputs['Emission Color'].default_value = scene.lin(scene.PAL['glow'])
    b.inputs['Emission Strength'].default_value = 14.0
    return m


def outline_material():
    m = bpy.data.materials.get('M_Outline_preview') or bpy.data.materials.new('M_Outline_preview')
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    for n in list(N):
        if n.type != 'OUTPUT_MATERIAL':
            N.remove(n)
    geo = N.new('ShaderNodeNewGeometry')
    tr = N.new('ShaderNodeBsdfTransparent')
    ink = N.new('ShaderNodeEmission'); ink.inputs['Color'].default_value = (0.004, 0.005, 0.006, 1)
    mix = N.new('ShaderNodeMixShader')
    L.new(geo.outputs['Backfacing'], mix.inputs['Fac'])
    L.new(ink.outputs[0], mix.inputs[1]); L.new(tr.outputs[0], mix.inputs[2])
    # Only camera rays see the ink; light/shadow/AO rays pass through (in Unreal: section Cast Shadow off).
    lp = N.new('ShaderNodeLightPath')
    tr2 = N.new('ShaderNodeBsdfTransparent')
    mix2 = N.new('ShaderNodeMixShader')
    L.new(lp.outputs['Is Camera Ray'], mix2.inputs['Fac'])
    L.new(tr2.outputs[0], mix2.inputs[1]); L.new(mix.outputs[0], mix2.inputs[2])
    L.new(mix2.outputs[0], N['Material Output'].inputs['Surface'])
    m.blend_method = 'HASHED' if hasattr(m, 'blend_method') else None
    return m


def main():
    check_rotator_roundtrip()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = materials.bake_mats()
    t0 = time.time()
    kb = kit.Kit(); sock_back = build_back.build(kb); back = kb.finalize('SM_MechJetpack_Back', mats)
    kf = kit.Kit(); sock_foot = build_foot.build(kf); foot = kf.finalize('SM_MechJetpack_Foot_L', mats)
    print('built in', round(time.time() - t0, 1), 's', flush=True)
    unwrap(back, 0.004)
    unwrap(foot, 0.006)
    print('unwrapped', flush=True)
    res_b, res_f, smp = (1024, 512, 4) if FAST else (2048, 1024, 12)
    tex_b = bake(back, mats, res_b, 'MechJetpack_Back', smp)
    tex_f = bake(foot, mats, res_f, 'MechJetpack_Foot', smp)
    for p in ('MechJetpack_Back', 'MechJetpack_Foot'):
        to_directx_normal(f'{OUT}/Textures/T_{p}_N.png', f'{OUT}/Textures/T_{p}_N_DX.png')
    hull_b = outline_hull(back, 0.006, 0.006, 0.18)
    hull_f = outline_hull(foot, 0.004, 0.004, 0.25)
    gm, om = glow_material(), outline_material()
    assemble(back, hull_b, [preview_materials(tex_b, 'MechJetpack_Back'), gm, om])
    assemble(foot, hull_f, [preview_materials(tex_f, 'MechJetpack_Foot'), gm, om])
    foot_r = mirror_y(foot, 'SM_MechJetpack_Foot_R')
    sock_r = {'Nozzle': (Vector((sock_foot['Nozzle'][0].x, -sock_foot['Nozzle'][0].y, sock_foot['Nozzle'][0].z)),
                         Vector((sock_foot['Nozzle'][1].x, -sock_foot['Nozzle'][1].y, sock_foot['Nozzle'][1].z)))}
    export(back, S_BACK, sock_back, f'{OUT}/Export/SM_MechJetpack_Back.fbx')
    export(foot, S_FOOT_L, sock_foot, f'{OUT}/Export/SM_MechJetpack_Foot_L.fbx')
    export(foot_r, S_FOOT_R, sock_r, f'{OUT}/Export/SM_MechJetpack_Foot_R.fbx')
    # socket values for Unreal
    info = {'JetPackSocket (existing, chest)': {'bone': 'chest', 'location': JETPACK_SOCKET[0],
                                                'rotation_PYR': JETPACK_SOCKET[1]}}
    for nm, bone, S in (('FootJetSocket_L', 'LF_point_3', S_FOOT_L), ('FootJetSocket_R', 'RF_point_3', S_FOOT_R)):
        loc, rot = socket_rel_from_world_bl(bone, S)
        info[nm] = {'bone': bone, 'location': loc, 'rotation_PYR': rot}
    stats = {}
    for o in (back, foot, foot_r):
        me = o.data
        mi = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi)
        nv = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('loop_total', nv)
        tris = nv - 2
        stats[o.name] = {'tris_total': int(tris.sum()), 'tris_body': int(tris[mi == 0].sum()),
                         'tris_glow': int(tris[mi == 1].sum()), 'tris_outline': int(tris[mi == 2].sum())}
    info['stats'] = stats
    json.dump(info, open(f'{OUT}/sockets.json', 'w'), indent=1)
    print(json.dumps(info, indent=1))
    # keep only the assets + world-space copies in the blend
    for o in (back, foot, foot_r):
        o['ue_socket'] = {'SM_MechJetpack_Back': 'JetPackSocket', 'SM_MechJetpack_Foot_L': 'FootJetSocket_L',
                          'SM_MechJetpack_Foot_R': 'FootJetSocket_R'}[o.name]
    for img in bpy.data.images:
        if img.filepath_raw.startswith(OUT):
            img.filepath = img.filepath_raw
    bpy.ops.wm.save_as_mainfile(filepath=f'{OUT}/MechJetpack.blend')
    print('done in', round(time.time() - t0, 1), 's')


if __name__ == '__main__':
    main()
