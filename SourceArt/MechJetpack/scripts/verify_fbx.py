"""Re-import the exported FBX files, check them, and write mesh-space socket transforms (Unreal units) to sockets.json."""
import sys, json, math
sys.path.insert(0, '/home/user/work/jp')
import bpy
from mathutils import Matrix, Vector
from pipeline import F, mat_to_rotator, OUT

info = json.load(open(f'{OUT}/sockets.json'))
info['static_mesh_sockets'] = {}
for name in ('SM_MechJetpack_Back', 'SM_MechJetpack_Foot_L', 'SM_MechJetpack_Foot_R'):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=f'{OUT}/Export/{name}.fbx')
    meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    socks = [o for o in bpy.data.objects if o.name.startswith('SOCKET_')]
    me = meshes[0]
    bb = [me.matrix_world @ Vector(c) for c in me.bound_box]
    lo = [min(v[i] for v in bb) * 100 for i in range(3)]
    hi = [max(v[i] for v in bb) * 100 for i in range(3)]
    print(name, 'mesh', me.name, 'scale', tuple(round(s, 4) for s in me.matrix_world.to_scale()),
          'slots', [m.name for m in me.data.materials], 'tris', sum(len(p.vertices) - 2 for p in me.data.polygons))
    print('   bbox cm (blender axes)', [round(v, 1) for v in lo], [round(v, 1) for v in hi])
    out = {}
    for s in socks:
        Mw = me.matrix_world.inverted() @ s.matrix_world
        loc = Mw.translation
        R = Mw.to_3x3().normalized()
        Rue = F @ R @ F
        p, y, r = mat_to_rotator(Rue)
        out[s.name[len('SOCKET_'):]] = {'location': [round(loc.x * 100, 3), round(-loc.y * 100, 3), round(loc.z * 100, 3)],
                                        'rotation_PYR': [round(p, 3), round(y, 3), round(r, 3)]}
        xa = Rue.col[0]
        print('   socket', s.name, out[s.name[len('SOCKET_'):]], 'exhaust dir (UE)', [round(v, 3) for v in xa])
    info['static_mesh_sockets'][name] = out
json.dump(info, open(f'{OUT}/sockets.json', 'w'), indent=1)
