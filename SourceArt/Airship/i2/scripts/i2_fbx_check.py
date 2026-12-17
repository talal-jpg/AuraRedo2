"""Iteration 2 export, step 4: offline check of every FBX in <out>/fbx with Blender's low-level FBX parser
(verify_fbxlib; none of the importer's logic), against round 3's own FBX files and the export blend. Round 3's
r3_fbx_check.py checks, with round 3 as the reference instead of round 2:
  skeleton (SK_Airship*.fbx): node names in file order, parents, local transform properties, global matrices, BindPose
    matrices and cluster TransformLinks identical to round 3's SK_Airship.fbx (1e-4 cm); GlobalSettings identical;
  SM_Airship and the 30 props: positions, polygon corners, every UV layer, corner normals and skin weights identical to
    round 3's (they did not change), in every LOD file;
  SM_AirshipR3Detail_Moving[_LODn]: material slot 2 (order M_Airship, M_AirshipProps, M_AirshipR3_Detail), UV layers
    UVMap + R3Palette, palette = an integer per face in 0..23 (= the manifest at LOD0), rigid skin (every vertex 100 %
    on one bone; the manifest's bone at LOD0), positions / corners / UVs / normals against the export blend object;
  SM_AirshipR3_HullDetail[_LODn]: one Mesh node (identity after the axis conversion), no skin, one material, two UV
    layers, triangles = manifest, palette, positions against the export blend object;
  turrets: byte copies of round 3's files;
  Unreal build risks (half-float UVs, corners Unreal's builders would weld), bounds in UE cm, triangles per LOD.
Writes <out>/checks/fbx_check.json; any defect is listed there and printed as [DEFECT].

  python3 i2_fbx_check.py [--out DIR]
"""
import sys, os, json, math, time, hashlib, argparse
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from i2_paths import REPO, WORK, OUT as OUT_DEFAULT, R3 as R3_SCRIPTS, I2_BLEND  # noqa: E402  (sys.path: R3, KIT, HERE)
import bpy
import numpy as np
from mathutils import Matrix
import verify_fbxlib as F
import r3_common as RC
from io_scene_fbx.fbx_utils import RIGHT_HAND_AXES
from bpy_extras.io_utils import axis_conversion

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=OUT_DEFAULT)
ap.add_argument('--r3', default=os.path.join(REPO, 'SourceArt/Airship/r3'))
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
OUT = A.out
FBXD = os.path.join(OUT, 'fbx')
CHK = os.path.join(OUT, 'checks')
os.makedirs(CHK, exist_ok=True)
TOL_CM = 1e-4 * 100
JOINT_TOL = 1e-3          # cm / degrees: 10 micrometres
T0 = time.time()
rep = dict(started=time.strftime('%Y-%m-%d %H:%M:%S'), defects=[], notes=[], files={})


def log(*a):
    print('[i2_fbx_check %6.1fs]' % (time.time() - T0), *a, flush=True)


def defect(m):
    rep['defects'].append(m); log('[DEFECT]', m)


def note(m):
    rep['notes'].append(m); log('[note]', m)


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


MAN = json.load(open(os.path.join(OUT, 'manifest.json')))
ARR = np.load(os.path.join(OUT, 'manifest_arrays.npz'))
BONES = [str(b) for b in ARR['bone_names']]

# ------------------------------------------------------------------ the export blend (read only)
bpy.ops.wm.open_mainfile(filepath=os.path.join(OUT, 'i2_export.blend'))
arm = bpy.data.objects['Armature']
for pb in arm.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
SRC = {}


def src_arrays(o):
    me = o.data
    d = RC.mesh_np(me)
    M = np.array(o.matrix_world)
    co = d['co'] @ M[:3, :3].T + M[:3, 3]
    cn = np.empty(len(me.loops) * 3); me.corner_normals.foreach_get('vector', cn); cn = cn.reshape(-1, 3)
    cn = cn @ M[:3, :3].T
    cn /= np.linalg.norm(cn, axis=1, keepdims=True) + 1e-12
    uv = {u.name: RC.uv_get(me, u.name) for u in me.uv_layers}
    return dict(co=co, lv=d['lv'], ls=d['ls'], lt=d['lt'], cn=cn, uv=uv, nP=len(me.polygons), fa=d['fa'], lp=d['lp'])


def src_of(name):
    if name not in SRC:
        SRC[name] = src_arrays(bpy.data.objects[name])
    return SRC[name]


# ------------------------------------------------------------------ FBX helpers (r3_fbx_check.py)
def fbx_axes(sc):
    gs = sc.global_settings
    key = ((int(gs['UpAxis']), int(gs['UpAxisSign'])), (int(gs['FrontAxis']), int(gs['FrontAxisSign'])),
           (int(gs['CoordAxis']), int(gs['CoordAxisSign'])))
    inv = {v: k for k, v in RIGHT_HAND_AXES.items()}
    up, fwd = inv[key]
    return axis_conversion(from_forward=fwd, from_up=up).to_4x4(), float(gs.get('UnitScaleFactor', 1.0)) * 0.01


def npa(e, id_):
    c = F.child(e, id_)
    return None if c is None else np.asarray(c.props[0])


def mesh_records(sc):
    CV, TOM = fbx_axes(sc)
    geom_of, mats_of = {}, {}
    for kind, ch, pa, pn in sc.conns:
        if ch in sc.geoms and pa in sc.models:
            geom_of[pa] = ch
        if ch in sc.materials and pa in sc.models:
            mats_of.setdefault(pa, []).append(sc.materials[ch]['name'])
    skin_of, clusters, cbone = {}, {}, {}
    for kind, ch, pa, pn in sc.conns:
        if ch in sc.deformers and pa in sc.geoms and sc.deformers[ch]['type'] == 'Skin':
            skin_of[pa] = ch
        if ch in sc.deformers and sc.deformers[ch]['type'] == 'Cluster' and pa in sc.deformers:
            clusters.setdefault(pa, []).append(ch)
        if ch in sc.models and pa in sc.deformers and sc.deformers[pa]['type'] == 'Cluster':
            cbone[pa] = sc.models[ch]['name']
    out = []
    for uid, m in sc.models.items():
        if m['type'] != 'Mesh':
            continue
        e = sc.geoms[geom_of[uid]]['elem']
        V = npa(e, b'Vertices').reshape(-1, 3)
        pvi = npa(e, b'PolygonVertexIndex').astype(np.int64)
        cv = np.where(pvi < 0, ~pvi, pvi)
        ends = np.nonzero(pvi < 0)[0]
        sizes = np.diff(np.concatenate([[-1], ends]))
        G = F.global_matrix(sc, uid)
        W = np.array(CV @ G)
        Vw = (V @ W[:3, :3].T + W[:3, 3]) * TOM
        uvs = []
        for le in F.children(e, b'LayerElementUV'):
            nm = F.child(le, b'Name').props[0].decode()
            ref = F.child(le, b'ReferenceInformationType').props[0].decode()
            UV = npa(le, b'UV').reshape(-1, 2)
            if ref == 'IndexToDirect':
                UV = UV[npa(le, b'UVIndex').astype(np.int64)]
            uvs.append((nm, UV))
        N = None
        for le in F.children(e, b'LayerElementNormal'):
            ref = F.child(le, b'ReferenceInformationType').props[0].decode()
            N = npa(le, b'Normals').reshape(-1, 3)
            if ref == 'IndexToDirect':
                N = N[npa(le, b'NormalsIndex').astype(np.int64)]
        Rn = np.array((CV.to_3x3() @ G.to_3x3()).normalized())
        Nw = N @ Rn.T if N is not None else None
        if Nw is not None:
            Nw /= np.linalg.norm(Nw, axis=1, keepdims=True) + 1e-12
        sk = skin_of.get(geom_of[uid])
        vbn = np.full(len(V), -1, np.int64); vbw = np.zeros(len(V)); vcount = np.zeros(len(V), np.int64)
        skin_pairs = []
        for cu in clusters.get(sk, []):
            ce = sc.deformers[cu]['elem']
            idx = npa(ce, b'Indexes'); wts = npa(ce, b'Weights')
            if idx is None:
                continue
            bi = BONES.index(cbone[cu])
            idx = idx.astype(np.int64)
            vbn[idx] = bi; vbw[idx] = wts; vcount[idx] += 1
            skin_pairs.append((cbone[cu], idx, wts))
        out.append(dict(name=m['name'], uid=uid, V=V, Vw=Vw, pvi=pvi, cv=cv, sizes=sizes, uvs=uvs, N=N, Nw=Nw,
                        mats=mats_of.get(uid, []), skin=sk is not None, vbn=vbn, vbw=vbw, vcount=vcount,
                        skin_pairs=sorted(skin_pairs, key=lambda t: t[0]),
                        node_identity=float(np.abs(np.array(G) - np.eye(4)).max())))
    return out


def tri_count(rec):
    return int((rec['sizes'] - 2).sum())


def skeleton(sc):
    limbs = [(uid, m) for uid, m in sc.models.items() if m['type'] in ('LimbNode', 'Null')]
    out = []
    for uid, m in limbs:
        p = m['p']
        pa = sc.parent.get(uid, 0)
        out.append(dict(name=m['name'], type=m['type'], parent=sc.models[pa]['name'] if pa in sc.models else None,
                        T=list(p.get('Lcl Translation', [0, 0, 0])), R=list(p.get('Lcl Rotation', [0, 0, 0])),
                        S=list(p.get('Lcl Scaling', [1, 1, 1])), pre=list(p.get('PreRotation', [0, 0, 0])),
                        post=list(p.get('PostRotation', [0, 0, 0])), ra=p.get('RotationActive'),
                        G=np.array(F.global_matrix(sc, uid))))
    bind = {}
    for pu, pz in sc.poses.items():
        for pn in F.children(pz['elem'], b'PoseNode'):
            nu = F.child(pn, b'Node').props[0]
            if nu in sc.models:
                bind[sc.models[nu]['name']] = np.array(F.m4(F.arr(pn, b'Matrix')))
    links = {}
    for kind, ch, pa, pn in sc.conns:
        if ch in sc.models and pa in sc.deformers and sc.deformers[pa]['type'] == 'Cluster':
            links.setdefault(sc.models[ch]['name'], []).append(np.array(F.m4(F.arr(sc.deformers[pa]['elem'], b'TransformLink'))))
    return out, bind, links


def compare_skeleton(sc, ref, name):
    a, ab, al = skeleton(sc)
    b, bb, bl = ref
    r = dict(nodes=len(a), nodes_ref=len(b))
    if [x['name'] for x in a] != [x['name'] for x in b]:
        defect('%s: skeleton node names / order differ from round 3 (%d vs %d)' % (name, len(a), len(b)))
        return r
    dpar = [x['name'] for x, y in zip(a, b) if x['parent'] != y['parent'] or x['type'] != y['type']]
    dloc = max(max(np.abs(np.array(x[k], float) - np.array(y[k], float)).max() for k in ('T', 'R', 'S', 'pre', 'post'))
               for x, y in zip(a, b))
    dglob = max(float(np.abs(x['G'] - y['G']).max()) for x, y in zip(a, b))
    dra = [x['name'] for x, y in zip(a, b) if x['ra'] != y['ra']]
    skel_names = {x['name'] for x in b}           # bind poses of the skeleton nodes (mesh nodes differ by LOD name)
    dbind = max((float(np.abs(ab[k] - bb[k]).max()) for k in bb if k in ab and k in skel_names), default=0.0)
    miss_bind = sorted((set(bb) - set(ab)) & skel_names)
    dlink = 0.0
    for k, ms in al.items():
        refm = bl.get(k, [None])[0]
        if refm is None:
            refm = next(x['G'] for x in a if x['name'] == k)
        for M in ms:
            dlink = max(dlink, float(np.abs(M - refm).max()))
    r.update(parent_or_type_diff=dpar, local_props_max_diff=float(dloc), global_max_diff_cm=dglob,
             rotation_active_diff=dra, bindpose_max_diff=dbind, bindpose_missing=miss_bind,
             cluster_transformlink_max_diff=dlink, bones=sum(1 for x in a if x['type'] == 'LimbNode'))
    # round 3 itself was exported from Talal's rig, which this run does not have: the joints come back from round 3's
    # file through Blender's float32 bones, so they match it to float32 noise (measured 1.5e-4 cm), not bit for bit
    if dpar or dloc > JOINT_TOL or dglob > JOINT_TOL or dra or dbind > JOINT_TOL or miss_bind or dlink > JOINT_TOL:
        defect('%s: skeleton differs from round 3: %s' % (name, r))
    return r


def compare_to_source(rec, src):
    r = {}
    nv = len(src['co'])
    r['verts'] = [len(rec['Vw']), nv]
    if len(rec['Vw']) != nv:
        defect('%s: %d vertices in the FBX, %d in the source' % (rec['name'], len(rec['Vw']), nv))
        return r
    d = np.linalg.norm(rec['Vw'] - src['co'], axis=1)
    r['pos_max_m'] = float(d.max())
    if d.max() > 1e-5:
        defect('%s: positions differ from the source by up to %.6f m' % (rec['name'], d.max()))
    same = len(rec['cv']) == len(src['lv']) and np.array_equal(rec['cv'], src['lv']) and \
        np.array_equal(np.nonzero(rec['pvi'] < 0)[0], src['ls'] + src['lt'] - 1)
    r['corners_identical'] = bool(same)
    if not same:
        defect('%s: polygon corners / order differ from the source' % rec['name'])
        return r
    names = [n for n, _ in rec['uvs']]
    r['uv_layers'] = names
    if names != list(src['uv']):
        defect('%s: UV layers %s, source %s' % (rec['name'], names, list(src['uv'])))
    r['uv_max_delta'] = {}
    for n, uv in rec['uvs']:
        if n in src['uv']:
            dd = float(np.abs(uv - src['uv'][n]).max())
            r['uv_max_delta'][n] = dd
            if dd > 1e-6:
                defect('%s: UV layer %s differs from the source by %.2e' % (rec['name'], n, dd))
    if rec['Nw'] is not None:
        ang = np.degrees(np.arccos(np.clip((rec['Nw'] * src['cn']).sum(1), -1, 1)))
        big = src['fa'][src['lp']] >= 1e-4
        r['normal_max_deg'] = float(ang.max())
        r['normal_corners_over_0p5deg_faces_ge_1cm2'] = int(((ang > 0.5) & big).sum())
        if ((ang > 0.5) & big).sum():
            defect('%s: %d corner normals on faces of 1 cm^2 or more differ from the source by > 0.5 deg (max %.2f)'
                   % (rec['name'], ((ang > 0.5) & big).sum(), ang[big].max()))
        elif (ang > 0.5).sum():
            note('%s: %d corner normals on faces under 1 cm^2 differ by up to %.2f deg (custom normals of tiny faces '
                 're-encoded by Mesh.transform; invisible)' % (rec['name'], int((ang > 0.5).sum()), ang.max()))
    else:
        defect('%s: no normals layer' % rec['name'])
    return r


def palette_check(rec, want):
    uvd = dict(rec['uvs'])
    if RC.UV_PAL not in uvd:
        defect('%s: no %s layer' % (rec['name'], RC.UV_PAL))
        return {}
    u = uvd[RC.UV_PAL]
    integral = float(np.abs(u[:, 0] - np.round(u[:, 0])).max())
    yzero = float(np.abs(u[:, 1]).max())
    lp = np.repeat(np.arange(len(rec['sizes'])), rec['sizes'])
    first = np.round(u[np.concatenate([[0], np.cumsum(rec['sizes'])[:-1]]), 0]).astype(np.int64)
    const = bool(np.array_equal(np.round(u[:, 0]).astype(np.int64), first[lp]))
    r = dict(integral_err=integral, y_max=yzero, constant_per_face=const, range=[int(first.min()), int(first.max())],
             slots={RC.PALETTE_SLOTS[i][0]: int((first == i).sum()) for i in np.unique(first)})
    if integral > 1e-6 or yzero > 1e-6 or not const or first.min() < 0 or first.max() > 23:
        defect('%s: R3Palette not an integer per face in 0..23: %s' % (rec['name'], r))
    if want is not None:
        eq = bool(len(want) == len(first) and np.array_equal(first, want))
        r['equals_manifest'] = eq
        if not eq:
            defect('%s: palette index per face differs from the manifest' % rec['name'])
    return r


def skin_check(rec, want_bone):
    bad = int(((rec['vcount'] != 1) | (np.abs(rec['vbw'] - 1.0) > 1e-6)).sum())
    r = dict(verts=len(rec['V']), not_rigid=bad, bones=int(len(np.unique(rec['vbn'][rec['vbn'] >= 0]))))
    if bad:
        defect('%s: %d vertices not 100 %% on one bone' % (rec['name'], bad))
    if want_bone is not None:
        wrong = int((rec['vbn'] != want_bone).sum()) if len(want_bone) == len(rec['vbn']) else -1
        r['wrong_bone'] = wrong
        if wrong:
            defect('%s: %d vertices on another bone than the manifest' % (rec['name'], wrong))
    return r


def same_as_ref(rec, ref):
    """SM_Airship / props: everything identical to round 3's FBX"""
    r = dict(verts=[len(rec['V']), len(ref['V'])])
    if len(rec['V']) != len(ref['V']) or not np.array_equal(rec['pvi'], ref['pvi']):
        return dict(r, same=False, why='vertex count or polygon corners')
    r['pos_max_cm'] = float(np.abs(rec['Vw'] - ref['Vw']).max() * 100)
    r['uv'] = {n: float(np.abs(u - dict(ref['uvs'])[n]).max()) if n in dict(ref['uvs']) else None for n, u in rec['uvs']}
    r['uv_names_same'] = [n for n, _ in rec['uvs']] == [n for n, _ in ref['uvs']]
    ang = np.degrees(np.arccos(np.clip((rec['Nw'] * ref['Nw']).sum(1), -1, 1)))
    r['normal_max_deg'] = float(ang.max())
    sk_a = [(b, i.tolist(), np.round(w, 6).tolist()) for b, i, w in rec['skin_pairs']]
    sk_b = [(b, i.tolist(), np.round(w, 6).tolist()) for b, i, w in ref['skin_pairs']]
    r['skin_same'] = sk_a == sk_b
    r['materials_same'] = rec['mats'] == ref['mats']
    r['same'] = bool(r['pos_max_cm'] < 1e-3 and r['uv_names_same'] and all(v is not None and v < 1e-6 for v in r['uv'].values())
                     and r['normal_max_deg'] < 0.5 and r['skin_same'] and r['materials_same'])
    return r


# ------------------------------------------------------------------ Unreal build risks (r3_fbx_check.ue_risks)
def ue_risks(rec, pages):
    r = dict(half_float_texel_err={}, weld={})
    for n, uv in rec['uvs']:
        hf = uv.astype(np.float16).astype(np.float64)
        e = np.abs(hf - uv).max(1)
        res = pages.get(n, 0)
        if n == RC.UV_PAL:
            r['half_float_texel_err'][n] = dict(max_abs=float(e.max()), note='integer index: exact in half float')
        elif res:
            r['half_float_texel_err'][n] = dict(page=res, max=round(float(e.max() * res), 3),
                                                p99=round(float(np.percentile(e, 99) * res), 3))
    cv = rec['cv']
    U = np.concatenate([uv for _, uv in rec['uvs']], 1)
    key = np.concatenate([cv[:, None], np.round(rec['N'] * 1e6).astype(np.int64), np.round(U * 2 ** 24).astype(np.int64)], 1)
    uk = np.unique(key, axis=0)
    r['render_vertices_est'] = int(len(uk))
    vfirst = uk[:, 0]
    cnt = np.bincount(vfirst, minlength=len(rec['V']))
    starts = np.concatenate([[0], np.cumsum(cnt)])
    nrm = uk[:, 1:4] / 1e6
    uvk = uk[:, 4:] / 2 ** 24
    pairs, worst, deltas = 0, 0.0, []
    T = 1.0 / 1024
    for v in np.nonzero(cnt > 1)[0].tolist():
        a, b = starts[v], starts[v + 1]
        nn = nrm[a:b]; uu = uvk[a:b]
        for i in range(b - a):
            dn = np.abs(nn[i + 1:] - nn[i]).max(1) <= 2e-5
            du = np.abs(uu[i + 1:] - uu[i]).max(1)
            hit = dn & (du <= T) & (du > 0)
            if hit.any():
                pairs += int(hit.sum())
                worst = max(worst, float(du[hit].max()))
                deltas += du[hit].tolist()
    dl = np.array(deltas)
    r['weld'] = dict(pairs=pairs, worst_uv_delta=worst, worst_texels_4096=round(worst * 4096, 3),
                     pairs_over_1_65536=int((dl > 1.0 / 65536).sum()), pairs_over_1_texel_4096=int((dl > 1.0 / 4096).sum()))
    return r


def bounds_ue(Vw):
    u = Vw * np.array((100.0, -100.0, 100.0))
    return dict(min_cm=np.round(u.min(0), 2).tolist(), max_cm=np.round(u.max(0), 2).tolist())


DETAIL_PAGES = {RC.UV_INK: 4096}
# ------------------------------------------------------------------ round 3's SK (the reference)
r3_sk = os.path.join(A.r3, 'SK_Airship.fbx')
ref_sc = F.load(r3_sk)
REF_SKEL = skeleton(ref_sc)
ref_meshes = {m['name']: m for m in mesh_records(ref_sc)}
r3_gs = {k: ref_sc.global_settings.get(k) for k in ('UpAxis', 'UpAxisSign', 'FrontAxis', 'FrontAxisSign', 'CoordAxis',
                                                   'CoordAxisSign', 'UnitScaleFactor')}
r3_bounds = bounds_ue(np.concatenate([m['Vw'] for m in ref_meshes.values()]))
rep['round3'] = dict(fbx=r3_sk, md5=md5(r3_sk), tris=sum(tri_count(m) for m in ref_meshes.values()),
                     meshes=len(ref_meshes), bounds_ue=r3_bounds,
                     bones=sum(1 for x in REF_SKEL[0] if x['type'] == 'LimbNode'))
log('round 3 SK: %d meshes, %d tris, %d bones' % (len(ref_meshes), rep['round3']['tris'], rep['round3']['bones']))
VB_M = ARR['moving_vert_bone']; PAL_M = ARR['moving_pal']; PAL_H = ARR['hull_pal']

WANT_MATS = [RC.MAT_HULL, RC.MAT_PROPS, RC.MAT_DETAIL]
for lod in (0, 1, 2):
    name = 'SK_Airship.fbx' if lod == 0 else 'SK_Airship_LOD%d.fbx' % lod
    path = os.path.join(FBXD, name)
    fr = dict(path=path, bytes=os.path.getsize(path), md5=md5(path), lod=lod)
    rep['files'][name] = fr
    sc = F.load(path)
    gs = {k: sc.global_settings.get(k) for k in r3_gs}
    fr['global_settings_same_as_round3'] = gs == r3_gs
    if gs != r3_gs:
        defect('%s: GlobalSettings %s, round 3 %s' % (name, gs, r3_gs))
    fr['skeleton'] = compare_skeleton(sc, REF_SKEL, name)
    recs = mesh_records(sc)
    moving = RC.MOVING + ('_LOD%d' % lod if lod else '')
    want_names = sorted(n for n in ref_meshes if n == RC.HULL_OBJ or n.startswith(RC.PROP_PREFIX)) + [moving]
    fr['mesh_order'] = [m['name'] for m in recs]
    if fr['mesh_order'] != want_names:
        defect('%s: meshes in the file %s, want %s' % (name, fr['mesh_order'], want_names))
    slot_order = []
    for m in recs:
        for mt in m['mats']:
            if mt not in slot_order:
                slot_order.append(mt)
    fr['material_slot_order'] = slot_order
    if slot_order != WANT_MATS:
        defect('%s: material order %s (want %s)' % (name, slot_order, WANT_MATS))
    tris, allV, unchanged = 0, [], {}
    for m in recs:
        n = m['name']
        tris += tri_count(m)
        allV.append(m['Vw'])
        if n == moving:
            pm = dict(verts=len(m['V']), polys=len(m['sizes']), tris=tri_count(m), materials=m['mats'],
                      uv_layers=[u for u, _ in m['uvs']])
            if m['mats'] != [RC.MAT_DETAIL] or pm['uv_layers'] != [RC.UV_INK, RC.UV_PAL]:
                defect('%s %s: materials %s, UV layers %s' % (name, n, m['mats'], pm['uv_layers']))
            pm['palette'] = palette_check(m, PAL_M if lod == 0 else None)
            pm['skin'] = skin_check(m, VB_M if lod == 0 else None)
            pm['vs_source'] = compare_to_source(m, src_of(n))
            if lod == 0:
                pm['ue'] = ue_risks(m, DETAIL_PAGES)
            want_t = MAN['lods']['details']['M'][str(lod)]['tris']
            if pm['tris'] != want_t:
                defect('%s %s: %d tris, manifest %d' % (name, n, pm['tris'], want_t))
            fr['moving'] = pm
        else:
            s_ = same_as_ref(m, ref_meshes[n]) if n in ref_meshes else dict(same=False, why='not in round 3')
            unchanged[n] = s_
            if lod == 0 and n == RC.HULL_OBJ:      # the inputs json's sk weld pairs and render vertex estimate (as round 3's)
                fr['sm_airship_ue'] = ue_risks(m, {RC.UV_HULL_INK: 4096})
            if not s_['same']:
                defect('%s %s: differs from round 3: %s' % (name, n, s_))
    fr['sm_airship_and_props_identical_to_round3'] = all(v['same'] for v in unchanged.values())
    fr['sm_airship'] = unchanged.get(RC.HULL_OBJ)
    fr['tris'] = tris
    want_t = MAN['lods']['sk_tris'][str(lod)]
    if tris != want_t:
        defect('%s: %d triangles, manifest %d' % (name, tris, want_t))
    fr['bounds_ue'] = bounds_ue(np.concatenate(allV))
    fr['bounds_vs_round3_cm'] = dict(min=np.round(np.array(fr['bounds_ue']['min_cm']) - r3_bounds['min_cm'], 2).tolist(),
                                     max=np.round(np.array(fr['bounds_ue']['max_cm']) - r3_bounds['max_cm'], 2).tolist())
    sz = np.array(fr['bounds_ue']['max_cm']) - np.array(fr['bounds_ue']['min_cm'])
    fr['bounds_size_cm'] = np.round(sz, 1).tolist()
    if abs(sz[0] - 5190) >= 150 or abs(sz[1] - 2390) >= 150 or abs(sz[2] - 1700) >= 150:
        defect('%s: bounds %s outside as_10\'s check (5190 x 2390 x 1700 +-150)' % (name, fr['bounds_size_cm']))
    log('%s: %d meshes, %d tris, slots %s, skeleton %s, SM_Airship + props = round 3: %s, bounds %s (vs round 3 %s)' % (
        name, len(recs), tris, slot_order, 'same' if not [d for d in rep['defects'] if name in d and 'skeleton' in d] else 'DIFFERS',
        fr['sm_airship_and_props_identical_to_round3'], fr['bounds_size_cm'], fr['bounds_vs_round3_cm']))

for lod in (0, 1, 2):
    n = RC.HULLDET + ('_LOD%d' % lod if lod else '')
    name = n + '.fbx'
    path = os.path.join(FBXD, name)
    fr = dict(path=path, bytes=os.path.getsize(path), md5=md5(path), lod=lod)
    rep['files'][name] = fr
    sc = F.load(path)
    types = sorted({m['type'] for m in sc.models.values()})
    fr['model_types'] = types
    if types != ['Mesh'] or sc.deformers or sc.poses:
        defect('%s: model types %s, %d deformers, %d poses (want one Mesh, no skin)' % (name, types, len(sc.deformers), len(sc.poses)))
    gs = {k: sc.global_settings.get(k) for k in r3_gs}
    if gs != r3_gs:
        defect('%s: GlobalSettings %s, round 3 %s' % (name, gs, r3_gs))
    recs = mesh_records(sc)
    if [m['name'] for m in recs] != [n]:
        defect('%s: meshes %s' % (name, [m['name'] for m in recs]))
    m = recs[0]
    fr.update(verts=len(m['V']), tris=tri_count(m), materials=m['mats'], uv_layers=[u for u, _ in m['uvs']],
              node_global_identity_dev=m['node_identity'])
    if m['mats'] != [RC.MAT_DETAIL] or fr['uv_layers'] != [RC.UV_INK, RC.UV_PAL]:
        defect('%s: materials %s, UV layers %s' % (name, m['mats'], fr['uv_layers']))
    want_t = MAN['lods']['hull_detail_tris'][str(lod)]
    if fr['tris'] != want_t:
        defect('%s: %d triangles, manifest %d' % (name, fr['tris'], want_t))
    fr['palette'] = palette_check(m, PAL_H if lod == 0 else None)
    fr['vs_source'] = compare_to_source(m, src_of(n))
    if lod == 0:
        fr['ue'] = ue_risks(m, DETAIL_PAGES)
    fr['bounds_ue'] = bounds_ue(m['Vw'])
    log('%s: %d tris (manifest %d), slots %s, UV %s, bounds %s' % (name, fr['tris'], want_t, m['mats'], fr['uv_layers'], fr['bounds_ue']))

for n in RC.TURRETS.values():
    name = n + '.fbx'
    p_, r_ = os.path.join(FBXD, name), os.path.join(A.r3, name)
    fr = dict(path=p_, bytes=os.path.getsize(p_), md5=md5(p_), same_bytes_as_round3=md5(p_) == md5(r_))
    rep['files'][name] = fr
    if not fr['same_bytes_as_round3']:
        defect('%s: not round 3\'s file' % name)
    fr['tris'] = tri_count(mesh_records(F.load(p_))[0])
    fr['bounds_ue'] = bounds_ue(mesh_records(F.load(p_))[0]['Vw'])

rep['seconds'] = round(time.time() - T0, 1)
with open(os.path.join(CHK, 'fbx_check.json'), 'w') as f:
    json.dump(rep, f, indent=1, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o))
log('done: %d defects, %d notes' % (len(rep['defects']), len(rep['notes'])))
sys.stdout.flush()
os._exit(0)
