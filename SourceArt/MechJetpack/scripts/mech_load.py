"""Load the SKM_Mech geometry (extracted from the .uasset) into Blender.
UE component space (cm, X fwd, Y right, Z up) -> Blender (m): (x, -y, z) * 0.01"""
import bpy, numpy as np, json, bmesh

def ue2bl(p):
    p = np.asarray(p, dtype=np.float64)
    return np.stack([p[..., 0], -p[..., 1], p[..., 2]], -1) * 0.01

def load_mech(npz='/home/user/work/mech_raw.npz', secjson='/home/user/work/sections.json', name='SKM_Mech'):
    r = np.load(npz); secs = json.load(open(secjson))
    P = ue2bl(r['pos']).astype(np.float32)
    tri = r['idx'].reshape(-1, 3)[:, ::-1].copy()   # flip winding (mirror)
    me = bpy.data.meshes.new(name)
    nv = len(P); nt = len(tri)
    me.vertices.add(nv); me.vertices.foreach_set('co', P.ravel())
    me.loops.add(nt*3); me.loops.foreach_set('vertex_index', tri.ravel().astype(np.int32))
    me.polygons.add(nt)
    me.polygons.foreach_set('loop_start', np.arange(0, nt*3, 3, dtype=np.int32))
    # material per section
    matidx = np.zeros(nt, np.int32)
    for k, s in enumerate(secs):
        t0 = s['base_index']//3; matidx[t0:t0+s['num_tri']] = k
    me.polygons.foreach_set('material_index', matidx)
    uv = me.uv_layers.new(name='UVMap')
    U = r['uv'][tri.ravel()].astype(np.float32).copy(); U[:, 1] = 1-U[:, 1]
    uv.data.foreach_set('uv', U.ravel())
    me.update(calc_edges=True)
    # bone per vertex -> vertex attribute for masking
    att = me.attributes.new('bone', 'INT', 'POINT'); att.data.foreach_set('value', r['bone'].astype(np.int32))
    me.polygons.foreach_set('use_smooth', np.ones(nt, bool))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, secs

def bones_bl():
    """global bone transforms in Blender space (position m, axes)"""
    g = json.load(open('/home/user/work/bones_global.json'))
    out = {}
    for n, b in g.items():
        out[n] = dict(t=ue2bl(b['t']), x=ue2bl(b['x'])*100, y=ue2bl(b['y'])*100, z=ue2bl(b['z'])*100)
    return out
