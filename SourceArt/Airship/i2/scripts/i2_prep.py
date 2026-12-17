"""Iteration 2 export, step 1: the export .blend (Blender world metres) with the new detail meshes, their atlas and
palette UVs, face kinds and LOD variants. The iteration 2 counterpart of round 3's r3_prep.py (sections 5-8), with
round 3's own FBX files as the source of everything that does not change.

  python3 i2_prep.py [--out DIR] [--i2-blend ship_i2.blend] [--r3 DIR] [--tex-h 4096] [--tex-m 4096]

Reads (never writes):
  <r3>/SK_Airship.fbx, <r3>/SM_AirshipR3_HullDetail.fbx   round 3's exports (the armature, SM_Airship and the 30 props
                                                          are taken over unchanged; round 3's detail is cleaned by
                                                          i2_clean.clean_r3: what Talal asked to keep stays)
  ship_i2.blend                                           the iteration 2 kit pieces (I2_*; object property 'bone')
Writes <out>/i2_export.blend and <out>/manifest.json:
  Armature (118 bones, round 3's rest pose: every bone +Z, roll 0; world metres)
  SM_Airship + 30 props          round 3's meshes (UVs, palette, normals, weights) in world metres, parented, skinned
  SM_AirshipR3Detail_Moving      kept round 3 moving detail + the I2 pieces on moving bones (pods, nozzles, rudder,
                                 fan housings), rigid skin, + _LOD1 / _LOD2
  SM_AirshipR3_HullDetail        kept round 3 static detail + the I2 pieces on the Hull bone, + _LOD1 / _LOD2
  every detail mesh: UV0 'UVMap' = its page atlas, UV1 'R3Palette' = palette index, one material M_AirshipR3_Detail,
  face attributes r3_pal, r3_kind (0 atlas, 1 rivet, 2 hidden, 3 thin, 4 ink side), r3_cap, r3_src.
"""
import sys, os, json, math, time, argparse
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from i2_paths import REPO, WORK, OUT as OUT_DEFAULT, R3 as R3_SCRIPTS, I2_BLEND  # noqa: E402  (sys.path: R3, KIT, HERE)
import bpy, bmesh
import numpy as np
from mathutils import Vector as V, Matrix
from mathutils.bvhtree import BVHTree
import r3_common as RC
import r3_sdf as S
import ship_scene as SS
import i2_clean

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=OUT_DEFAULT)
ap.add_argument('--i2-blend', default=I2_BLEND)
ap.add_argument('--r3', default=os.path.join(REPO, 'SourceArt/Airship/r3'))
ap.add_argument('--tex-h', type=int, default=4096)
ap.add_argument('--tex-m', type=int, default=4096)
ap.add_argument('--pack-px', type=float, default=4.0)
ap.add_argument('--shape', default='CONCAVE')
ap.add_argument('--min-w', type=float, default=0.025)
ap.add_argument('--cull', type=float, default=0.02)
ap.add_argument('--cap-deg', type=float, default=30.0)
ap.add_argument('--deck-scale', type=float, default=1.5)
ap.add_argument('--angle', type=float, default=60.0)
ap.add_argument('--box-deg', type=float, default=60.0)
ap.add_argument('--lod1', type=float, default=0.15)
ap.add_argument('--lod2', type=float, default=0.6)
ap.add_argument('--rivet-diag', type=float, default=0.09)
ap.add_argument('--seg', type=float, default=2.0)       # long islands are cut into pieces of this length (m)
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
TEX = {'H': A.tex_h, 'M': A.tex_m}
SEG_M = A.seg
OUT = A.out
os.makedirs(OUT, exist_ok=True)
T0 = time.time()


def log(*a):
    print('[i2_prep %6.1fs]' % (time.time() - T0), *a, flush=True)


def dump(obj, p):
    with open(p, 'w') as f:
        json.dump(obj, f, indent=1, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o))


rep = dict(started=time.strftime('%Y-%m-%d %H:%M:%S'), knobs=vars(A))

# kit material (ship_kit.SHIP_MATS order) -> palette slot; the renders' mapping (render_i2.KIT), glow on slot 20
SHIP_MATS = ['paint', 'paint2', 'rust', 'metal', 'dark', 'brass', 'copper', 'glow', 'glass', 'rust2', 'mach']
KIT_SLOT = {'paint': 'paint_yellow', 'paint2': 'paint_ochre', 'rust': 'rust_red', 'metal': 'steel',
            'dark': 'dark_metal', 'brass': 'brass', 'copper': 'copper', 'glass': 'glass', 'rust2': 'rust_dark',
            'mach': 'machinery', 'glow': 'spare_20'}
GLOW_SLOT, GLOW_LIN = 20, (1.0, 0.70, 0.28)
KIT_IDX = np.array([RC.SLOT[KIT_SLOT[m]] for m in SHIP_MATS], np.int32)

# ------------------------------------------------------------------ 1. round 3's SK + HullDetail, in world metres
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
for f in ('SK_Airship.fbx', 'SM_AirshipR3_HullDetail.fbx'):
    bpy.ops.import_scene.fbx(filepath=os.path.join(A.r3, f), automatic_bone_orientation=False,
                             primary_bone_axis='Z', secondary_bone_axis='X', use_custom_normals=True)
arm = bpy.data.objects['Armature']
MW = arm.matrix_world.copy()
skinned = sorted([o for o in bpy.data.objects if o.type == 'MESH' and o.parent == arm], key=lambda o: o.name)
assert len(skinned) == 32, len(skinned)
for o in bpy.data.objects:
    if o.type != 'MESH':
        continue
    mw = o.matrix_world.copy()
    o.parent = None
    o.data.transform(mw)
    o.matrix_world = Matrix.Identity(4)
    for m in list(o.modifiers):
        o.modifiers.remove(m)
# the armature to world metres, every bone +Z with roll 0 (round 3's contract; checked again against the FBX later)
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
arm.data.transform(MW)
arm.matrix_world = Matrix.Identity(4)
# bone heads from round 3's file in double precision (its LimbNode global matrices, file cm Y-up -> Blender metres):
# Blender keeps float32, and these are the float32 values round 3's rig had, so the export writes round 3's numbers
import verify_fbxlib as VF
from io_scene_fbx.fbx_utils import RIGHT_HAND_AXES
from bpy_extras.io_utils import axis_conversion
_sc = VF.load(os.path.join(A.r3, 'SK_Airship.fbx'))
_gs = _sc.global_settings
_key = ((int(_gs['UpAxis']), int(_gs['UpAxisSign'])), (int(_gs['FrontAxis']), int(_gs['FrontAxisSign'])),
        (int(_gs['CoordAxis']), int(_gs['CoordAxisSign'])))
_up, _fwd = {v: k for k, v in RIGHT_HAND_AXES.items()}[_key]
_CV = np.array(axis_conversion(from_forward=_fwd, from_up=_up).to_4x4(), np.float64)
_tom = float(_gs.get('UnitScaleFactor', 1.0)) * 0.01
HEAD = {}
for _uid, _m in _sc.models.items():
    if _m['type'] == 'LimbNode':
        _G = np.array(VF.global_matrix(_sc, _uid), np.float64)
        HEAD[_m['name']] = (_CV @ _G)[:3, 3] * _tom
bpy.ops.object.mode_set(mode='EDIT')
for eb in arm.data.edit_bones:
    eb.use_connect = False
_dh = 0.0
for eb in arm.data.edit_bones:
    h = HEAD[eb.name]
    _dh = max(_dh, float(np.abs(np.array(eb.head) - h).max()))
    eb.head = V(h.tolist())
    eb.tail = V((h + np.array((0.0, 0.0, 0.5))).tolist())
    eb.roll = 0.0
bpy.ops.object.mode_set(mode='OBJECT')
rep['bone_heads_from_fbx_max_shift_m'] = _dh
BONES = [b.name for b in arm.data.bones]
log('round 3 loaded: %d bones, %d skinned meshes' % (len(BONES), len(skinned)))
hd_name = [o.name for o in bpy.data.objects if o.name.startswith(RC.HULLDET)]
assert len(hd_name) == 1, hd_name
hd = bpy.data.objects[hd_name[0]]
hd.name = RC.HULLDET + '_r3'
mv = bpy.data.objects[RC.MOVING]
mv.name = RC.MOVING + '_r3'
objs = {RC.HULLDET: hd, RC.MOVING: mv}
rep['r3_clean'] = i2_clean.clean_r3(objs)
log('round 3 detail cleaned:', rep['r3_clean'])
sob = bpy.data.objects[RC.HULL_OBJ]
props = sorted([o for o in bpy.data.objects if o.type == 'MESH' and o.name.startswith(RC.PROP_PREFIX)], key=lambda o: o.name)
assert len(props) == 30
# materials: exact names, one each
for o, want in [(sob, RC.MAT_HULL)] + [(p, RC.MAT_PROPS) for p in props]:
    assert len(o.data.materials) == 1, (o.name, [m.name for m in o.data.materials])
    m = o.data.materials[0]
    if m.name != want:
        ex = bpy.data.materials.get(want)
        o.data.materials[0] = ex if ex is not None else m
        if ex is None:
            m.name = want
for m in list(bpy.data.materials):
    if m.users == 0:
        bpy.data.materials.remove(m)
assert [u.name for u in sob.data.uv_layers] == [RC.UV_INK, RC.UV_PAL, RC.UV_HULL_INK], [u.name for u in sob.data.uv_layers]

# ------------------------------------------------------------------ 2. the I2 pieces
with bpy.data.libraries.load(A.i2_blend, link=False) as (src, dst):
    dst.objects = sorted(n for n in src.objects if n.startswith('I2_'))
icoll = bpy.data.collections.new('I2_Pieces')
sc.collection.children.link(icoll)
i2 = sorted([o for o in dst.objects], key=lambda o: o.name)
for o in i2:
    icoll.objects.link(o)
    assert np.allclose(np.array(o.matrix_world), np.eye(4)), o.name
    assert o.get('bone') in BONES, (o.name, o.get('bone'))
    me = o.data
    mi = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi)
    assert [m.name for m in me.materials] == ['KIT_' + m for m in SHIP_MATS], [m.name for m in me.materials]
    RC.face_attr_set(me, 'r3_pal', KIT_IDX[mi])
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
    o.vertex_groups.clear()
    g = o.vertex_groups.new(name=o['bone'])
    g.add(list(range(len(me.vertices))), 1.0, 'REPLACE')
log('I2 pieces: %d objects, %d tris' % (len(i2), sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in i2)))
for o in (hd, mv):
    me = o.data
    RC.face_attr_set(me, 'r3_pal', SS.face_palette(me))
    while me.uv_layers:
        me.uv_layers.remove(me.uv_layers[0])
hd.vertex_groups.clear()
g = hd.vertex_groups.new(name='Hull')
g.add(list(range(len(hd.data.vertices))), 1.0, 'REPLACE')

# ------------------------------------------------------------------ 3. merge: HullDetail (Hull bone) and Moving
GROUPS = {'H': [hd] + [o for o in i2 if o['bone'] == 'Hull'], 'M': [mv] + [o for o in i2 if o['bone'] != 'Hull']}
SRC_NAMES = []
for g_, L in GROUPS.items():
    for o in L:
        RC.face_attr_set(o.data, 'r3_src', np.full(len(o.data.polygons), len(SRC_NAMES)))
        SRC_NAMES.append(o.name)
for m in list(bpy.data.materials):          # round 3's imported detail materials: out of the way of the exact name
    if m.name.startswith(RC.MAT_DETAIL):
        m.name = '_r3_' + m.name
dm = bpy.data.materials.new(RC.MAT_DETAIL)
assert dm.name == RC.MAT_DETAIL, dm.name


def join(objs_, name):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs_:
        o.data.materials.clear()
        o.data.materials.append(dm)
        o.hide_set(False); o.select_set(True)
    bpy.context.view_layer.objects.active = objs_[0]
    bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = name; o.data.name = name
    o.data.polygons.foreach_set('material_index', np.zeros(len(o.data.polygons), np.int32))
    return o


tris_before = {g_: sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in L) for g_, L in GROUPS.items()}
OBJ = {'H': join(GROUPS['H'], RC.HULLDET), 'M': join(GROUPS['M'], RC.MOVING)}
for g_, o in OBJ.items():
    t = sum(len(p.vertices) - 2 for p in o.data.polygons)
    assert t == tris_before[g_], (g_, t, tris_before[g_])
    assert np.allclose(np.array(o.matrix_world), np.eye(4))
assert sorted({g.name for g in OBJ['H'].vertex_groups}) == ['Hull']


def split_long_edges(o, max_len):
    """edges longer than 1.25 x max_len get evenly spaced cuts (the long faces of round 3's gantry rails and tubes, up to
    17 m: no seam can cut a single face, and the packer can only fit such a face diagonally across the page)"""
    bm = bmesh.new(); bm.from_mesh(o.data)
    groups = {}
    for e in bm.edges:
        L_ = e.calc_length()
        if L_ > max_len * 1.25:
            groups.setdefault(int(math.ceil(L_ / max_len)) - 1, []).append(e)
    n = 0
    for k, es in sorted(groups.items()):
        es = [e for e in es if e.is_valid]
        if es:
            bmesh.ops.subdivide_edges(bm, edges=es, cuts=k, use_grid_fill=True)
            n += len(es)
    bm.to_mesh(o.data); bm.free()
    return n


rep['long_edges_split'] = {g_: split_long_edges(o, SEG_M) for g_, o in OBJ.items()}
log('long edges split:', rep['long_edges_split'])
log('merged: H %d tris, M %d tris; M bones %s' % (tris_before['H'], tris_before['M'],
                                                    sorted({g.name for g in OBJ['M'].vertex_groups})))

# rigid skin check on Moving: every vertex in exactly one group, weight 1
def vert_bone(o):
    me = o.data
    names = {g.index: g.name for g in o.vertex_groups}
    vb = np.full(len(me.vertices), -1, np.int64)
    for v in me.vertices:
        gs = [(g.group, g.weight) for g in v.groups if g.weight > 0]
        assert len(gs) == 1 and abs(gs[0][1] - 1.0) < 1e-6, (o.name, v.index, gs)
        vb[v.index] = BONES.index(names[gs[0][0]])
    return vb


VB = {g_: vert_bone(o) for g_, o in OBJ.items()}

# ------------------------------------------------------------------ 4. face kinds (r3_prep section 6)
def small_marks(me, max_diag):
    d = RC.mesh_np(me)
    piece = S.pieces(len(d['co']), d['ls'], d['lt'], d['lv'])
    vpiece = np.zeros(len(d['co']), np.int64); vpiece[d['lv']] = piece[d['lp']]
    _, inv = np.unique(vpiece, return_inverse=True)
    lo = np.full((inv.max() + 1, 3), np.inf); hi = np.full((inv.max() + 1, 3), -np.inf)
    np.minimum.at(lo, inv, d['co']); np.maximum.at(hi, inv, d['co'])
    diag = np.linalg.norm(hi - lo, axis=1)
    return diag[inv[d['lv'][d['ls']]]] < max_diag


sme = sob.data
H_ = RC.mesh_np(sme)
D_ = {g_: RC.mesh_np(o.data) for g_, o in OBJ.items()}
mark = {g_: small_marks(o.data, A.rivet_diag) for g_, o in OBJ.items()}
_, htv, htp = RC.tri_arrays(sme)
allco, alltri, off = [H_['co']], [htv], len(H_['co'])
for g_ in ('H', 'M'):
    _, tv_, tp_ = RC.tri_arrays(OBJ[g_].data)
    allco.append(D_[g_]['co'])
    alltri.append(tv_[~mark[g_][tp_]] + off)
    off += len(D_[g_]['co'])
cbvh = BVHTree.FromPolygons(np.vstack(allco).tolist(), np.vstack(alltri).tolist(), all_triangles=True)
hbvh = BVHTree.FromPolygons(H_['co'].tolist(), htv.tolist(), all_triangles=True)
del alltri
KIND, CAP = {}, {}
rep['faces'] = {}
for g_, o in OBJ.items():
    d = D_[g_]
    nP = len(d['ls'])
    nxt = np.arange(len(d['lv'])) + 1
    nxt[d['ls'] + d['lt'] - 1] = d['ls']
    elen = np.linalg.norm(d['co'][d['lv']] - d['co'][d['lv'][nxt]], axis=1)
    width = d['fa'] / np.maximum(np.maximum.reduceat(elen, d['ls']), 1e-9)
    thin = width < A.min_w
    hidden = np.zeros(nP, bool)
    t = time.time()
    for q in np.nonzero(~mark[g_] & ~thin)[0].tolist():
        pc, pn = d['fc'][q], d['fn'][q]
        if cbvh.ray_cast(V(pc + pn * 0.002), V(pn), A.cull)[0] is not None:
            hidden[q] = True
            continue
        hp_, hn_, _, _ = hbvh.find_nearest(V(pc), 0.25)
        if hp_ is not None and np.dot(pn, hn_) < -0.5 and np.dot(pc - np.array(hp_), hn_) < 0.005:
            hidden[q] = True
    log('%s: hidden-face test %.1fs' % (g_, time.time() - t))
    blank = mark[g_] | thin | hidden

    def hull_out(fi, d=d):
        hit = hbvh.find_nearest(V(d['fc'][fi]))
        return np.array(hit[1]) if hit[0] is not None else np.array((0.0, 0.0, 1.0))
    piece = S.pieces(len(d['co']), d['ls'], d['lt'], d['lv'])
    cap, n_weak = S.cap_faces(piece, d['fn'], d['fa'], (~blank).astype(np.float64), hull_out, cap_deg=A.cap_deg,
                              cap_deg_weak=A.cap_deg)
    pairs = S.edge_pairs(d['ls'], d['lt'], d['lv'])
    inks = S.grow(~blank & (cap == 1), blank & ~mark[g_] & ~hidden & (cap == 0), pairs, 2)
    kind = np.full(nP, RC.K_ATLAS, np.int32)
    kind[thin] = RC.K_THIN
    kind[hidden] = RC.K_HIDDEN
    kind[inks] = RC.K_INKSIDE
    kind[mark[g_]] = RC.K_RIVET
    KIND[g_], CAP[g_] = kind, cap
    RC.face_attr_set(o.data, 'r3_kind', kind)
    RC.face_attr_set(o.data, 'r3_cap', np.where(kind == RC.K_RIVET, -1, cap))
    rep['faces'][g_] = dict(total=int(nP), pieces=int(len(np.unique(piece))), front_from_hull_normal=n_weak,
                            **{n: int((kind == k).sum()) for k, n in RC.KIND_NAMES.items()},
                            **{'area_' + n: round(float(d['fa'][kind == k].sum()), 2) for k, n in RC.KIND_NAMES.items()})
    log('%s kinds: %s' % (g_, {n: int((kind == k).sum()) for k, n in RC.KIND_NAMES.items()}))
del cbvh

# ------------------------------------------------------------------ 5. atlas UVs per page (r3_prep section 7)
PAL_OF = {g_: RC.face_attr_get(o.data, 'r3_pal') for g_, o in OBJ.items()}
sc.tool_settings.mesh_select_mode = (False, False, True)
PACK = {}
n_r3 = {'H': 1, 'M': 1}       # the first source object of each group is round 3's kept detail


def add_palette_uv(me, pal):
    while len(me.uv_layers) > 1:
        me.uv_layers.remove(me.uv_layers[-1])
    me.uv_layers.new(name=RC.UV_PAL, do_init=False)
    lt = np.empty(len(me.polygons), np.int64); me.polygons.foreach_get('loop_total', lt)
    uv = np.zeros((len(me.loops), 2)); uv[:, 0] = np.repeat(np.asarray(pal, np.float64), lt)
    RC.uv_set(me, RC.UV_PAL, uv)
    me.uv_layers.active = me.uv_layers[RC.UV_INK]
    me.uv_layers[RC.UV_INK].active_render = True


for g_, o in OBJ.items():
    me = o.data
    d = D_[g_]
    tex = TEX[g_]
    kind = KIND[g_]
    atlas = kind == RC.K_ATLAS
    src = RC.face_attr_get(me, 'r3_src')
    # the deck view (r3: Z7 stairs, rails, gantry, chains at 1.5x): round 3's kept detail on deck-level bones
    fb = VB[g_][d['lv'][d['ls']]]
    r3_src_id = [i for i, n in enumerate(SRC_NAMES) if n.endswith('_r3')]
    is_r3 = np.isin(src, r3_src_id)
    deck_bone = np.array([not BONES[b].startswith('Turbine') for b in range(len(BONES))])
    z7 = is_r3 & deck_bone[fb]
    for u in list(me.uv_layers):
        me.uv_layers.remove(u)
    me.uv_layers.new(name=RC.UV_INK, do_init=False)
    RC.uv_set(me, RC.UV_INK, np.zeros((len(me.loops), 2)))
    me.uv_layers.active = me.uv_layers[RC.UV_INK]
    for ob_ in bpy.context.view_layer.objects:
        ob_.select_set(ob_ is o)
    bpy.context.view_layer.objects.active = o
    me.polygons.foreach_set('select', atlas)
    vsel = np.zeros(len(me.vertices), bool); vsel[d['lv'][atlas[d['lp']]]] = True
    me.vertices.foreach_set('select', vsel)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.hide(unselected=True)
    t = time.time()
    bpy.ops.uv.smart_project(angle_limit=math.radians(A.angle), island_margin=0.0, area_weight=0.0, correct_aspect=True,
                             scale_to_bounds=False)
    # every edge the bake draws a line on is an island border too (r3_prep --seams features)
    bpy.ops.object.mode_set(mode='OBJECT')
    uvs = RC.uv_get(me, RC.UV_INK)
    _, fsv, _ = S.feature_segments(d['co'], d['ls'], d['lt'], d['lv'], None, d['fn'], PAL_OF[g_].astype(np.int64),
                                   crease_deg=A.box_deg, cap=CAP[g_].astype(np.int64), faces_ok=kind != RC.K_RIVET)
    nv = len(d['co']) + 1
    ev = np.empty(len(me.edges) * 2, np.int64); me.edges.foreach_get('vertices', ev); ev = ev.reshape(-1, 2)
    ekey = np.minimum(ev[:, 0], ev[:, 1]) * nv + np.maximum(ev[:, 0], ev[:, 1])
    fk = np.minimum(fsv[:, 0], fsv[:, 1]) * nv + np.maximum(fsv[:, 0], fsv[:, 1])
    seam = np.isin(ekey, fk)
    n_feat = int(seam.sum())
    nxt = np.arange(len(d['lv'])) + 1
    nxt[d['ls'] + d['lt'] - 1] = d['ls']
    lk = np.minimum(d['lv'], d['lv'][nxt]) * nv + np.maximum(d['lv'], d['lv'][nxt])
    la = atlas[d['lp']]
    oo = np.argsort(lk, kind='stable'); ks = lk[oo]
    st = np.nonzero(np.r_[True, ks[1:] != ks[:-1]])[0]
    cnt = np.diff(np.r_[st, len(ks)])
    two = st[cnt == 2]
    i_, j_ = oo[two], oo[two + 1]
    same_dir = d['lv'][i_] == d['lv'][j_]
    uj0 = np.where(same_dir[:, None], uvs[j_], uvs[nxt[j_]]); uj1 = np.where(same_dir[:, None], uvs[nxt[j_]], uvs[j_])
    cutb = (np.abs(uvs[i_] - uj0).max(1) > 1e-6) | (np.abs(uvs[nxt[i_]] - uj1).max(1) > 1e-6) | (la[i_] != la[j_])
    seam |= np.isin(ekey, lk[i_[cutb]])
    me.edges.foreach_set('use_seam', seam)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.unwrap(method='ANGLE_BASED', fill_holes=False, correct_aspect=True, margin=0.0)
    log('%s: smart project + seams (%d feature edges) + unwrap %.1fs' % (g_, n_feat, time.time() - t))
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    # sparse islands: long bent strips (the gantry truss's V braces, curved rails) put a big bounding box round little
    # UV area, and the packer leaves that box empty. Cut them where their faces turn (> 1 degree: flat strips stay
    # whole) and unwrap those faces again; what is still sparse after that (flat rings, smooth arcs) is cut into its faces
    lp = d['lp']
    fa_pairs, fb_pairs = d['lp'][i_], d['lp'][j_]
    ang = np.degrees(np.arccos(np.clip((d['fn'][fa_pairs] * d['fn'][fb_pairs]).sum(1), -1, 1)))
    n_sparse = []
    tl0, tv0, tp0 = RC.tri_arrays(me)
    for rnd in range(3):
        uvs = RC.uv_get(me, RC.UV_INK)
        isl = RC.uv_islands(d['ls'], d['lt'], d['lv'], uvs, faces=atlas)
        x_, y_ = uvs[:, 0], uvs[:, 1]
        cr = x_ * y_[nxt] - x_[nxt] * y_
        fuv = 0.5 * np.abs(np.add.reduceat(cr, d['ls']))
        ia = np.where(atlas, isl, -1)
        ids, inv_i = np.unique(ia[atlas], return_inverse=True)
        k_ = np.nonzero(atlas)[0]
        iarea = np.zeros(len(ids)); np.add.at(iarea, inv_i, fuv[k_])
        nf_i = np.bincount(inv_i, minlength=len(ids))
        lo_ = np.full((len(ids), 2), np.inf); hi_ = np.full((len(ids), 2), -np.inf)
        li = np.searchsorted(ids, ia[lp])
        lsel = atlas[lp]
        np.minimum.at(lo_, li[lsel], uvs[lsel]); np.maximum.at(hi_, li[lsel], uvs[lsel])
        bbox = np.prod(hi_ - lo_, axis=1)
        dens1, _a = RC.texel_density(uvs, d['co'], tl0, tv0, atlas[tp0], 1.0)
        upm = float(np.median(dens1))                    # UV units per metre
        sparse = (iarea < 0.25 * bbox) & (bbox / upm ** 2 > 0.5) & (nf_i >= 3)
        # long islands (rails, beams, the stair strings: up to 20 m): the packer can only fit them diagonally, so
        # they are cut into pieces of at most SEG_M along their main axis
        flo = np.full((len(ids), 3), np.inf); fhi = np.full((len(ids), 3), -np.inf)
        np.minimum.at(flo, inv_i, d['fc'][k_]); np.maximum.at(fhi, inv_i, d['fc'][k_])
        long_ = np.linalg.norm(fhi - flo, axis=1) > 1.5 * SEG_M
        seg = np.zeros(len(kind), np.int64)
        for ii in np.nonzero(long_)[0].tolist():
            fq = k_[inv_i == ii]
            P = d['fc'][fq] - d['fc'][fq].mean(0)
            ax = np.linalg.svd(P, full_matrices=False)[2][0]
            pr = P @ ax
            seg[fq] = np.floor((pr - pr.min()) / SEG_M).astype(np.int64)
        n_sparse.append((int(sparse.sum()), int(long_.sum())))
        if not sparse.any() and not long_.any():
            break
        flag_face = np.zeros(len(kind), bool)
        flag_face[k_[(sparse | long_)[inv_i]]] = True
        sp_face = np.zeros(len(kind), bool)
        sp_face[k_[sparse[inv_i]]] = True
        same_isl = (ia[fa_pairs] == ia[fb_pairs]) & flag_face[fa_pairs]
        # round 1: what is still sparse after the angle cut (flat rings, smooth arcs) falls apart into its faces
        cut_e = same_isl & ((sp_face[fa_pairs] & ((ang > 1.0) | (rnd >= 1))) | (seg[fa_pairs] != seg[fb_pairs]))
        seam_now = np.zeros(len(me.edges), bool); me.edges.foreach_get('use_seam', seam_now)
        seam_now |= np.isin(ekey, lk[i_[cut_e]])
        me.edges.foreach_set('use_seam', seam_now)
        me.polygons.foreach_set('select', flag_face)
        vsel = np.zeros(len(me.vertices), bool); vsel[d['lv'][flag_face[lp]]] = True
        me.vertices.foreach_set('select', vsel)
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.uv.select_all(action='SELECT')
        bpy.ops.uv.unwrap(method='ANGLE_BASED', fill_holes=False, correct_aspect=True, margin=0.0)
        bpy.ops.object.mode_set(mode='OBJECT')
    me.polygons.foreach_set('select', atlas)
    vsel = np.zeros(len(me.vertices), bool); vsel[d['lv'][atlas[lp]]] = True
    me.vertices.foreach_set('select', vsel)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    log('%s: sparse islands cut per round %s' % (g_, n_sparse))
    t_sp = time.time() - t
    uv = RC.uv_get(me, RC.UV_INK)
    lp = d['lp']
    tl, tv, tp = RC.tri_arrays(me)
    dens, a3 = RC.texel_density(uv, d['co'], tl, tv, atlas[tp], 1.0)
    d0 = float(np.median(dens))
    uv[atlas[lp]] /= d0
    uv[(atlas & z7)[lp]] *= A.deck_scale
    RC.uv_set(me, RC.UV_INK, uv)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.select_all(action='SELECT')
    t = time.time()
    usable = (tex - RC.BAND) / tex
    bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method='FRACTION',
                            margin=A.pack_px / (tex - RC.BAND), shape_method=A.shape)
    t_pack = time.time() - t
    bpy.ops.mesh.reveal(select=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    uv = RC.uv_get(me, RC.UV_INK)
    uv[atlas[lp]] *= usable
    ua = uv[atlas[lp]]
    blank_c = (1.0 - RC.BLOCK * 0.5 / tex, 1.0 - RC.BLOCK * 0.5 / tex)
    ink_c = (RC.BLOCK * 0.5 / tex, 1.0 - RC.BLOCK * 0.5 / tex)
    uv[np.isin(kind, (RC.K_RIVET, RC.K_HIDDEN, RC.K_THIN))[lp]] = blank_c
    uv[(kind == RC.K_INKSIDE)[lp]] = ink_c
    RC.uv_set(me, RC.UV_INK, uv)
    dens, a3 = RC.texel_density(uv, d['co'], tl, tv, atlas[tp], tex)
    dz7, az7 = RC.texel_density(uv, d['co'], tl, tv, (atlas & z7)[tp], tex)
    dno, ano = RC.texel_density(uv, d['co'], tl, tv, (atlas & ~z7)[tp], tex)
    e1 = uv[tl[:, 1]] - uv[tl[:, 0]]; e2 = uv[tl[:, 2]] - uv[tl[:, 0]]
    used = float(np.sum(0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])[atlas[tp]]))
    PACK[g_] = dict(tex=tex, shape=A.shape, margin_px=A.pack_px, unwrap_s=round(t_sp, 1), pack_s=round(t_pack, 1),
                    density_all=RC.weighted_pct(dens, a3), density_deck=RC.weighted_pct(dz7, az7),
                    density_other=RC.weighted_pct(dno, ano), uv_area_used=round(used, 4),
                    packing_efficiency=round(used / usable ** 2, 3), extent=np.round(ua.max(0), 4).tolist(),
                    area_atlas_m2=round(float(a3.sum()), 1), feature_seams=n_feat)
    log('%s packed: %s' % (g_, PACK[g_]))
    add_palette_uv(me, PAL_OF[g_])
    me.update()
rep['pack'] = PACK


# ------------------------------------------------------------------ 6. LOD variants (r3_prep section 8)
def lod_copy(o, cut, suffix):
    me = o.data
    d = RC.mesh_np(me)
    kind = RC.face_attr_get(me, 'r3_kind')
    piece = S.pieces(len(d['co']), d['ls'], d['lt'], d['lv'])
    vpiece = np.zeros(len(d['co']), np.int64); vpiece[d['lv']] = piece[d['lp']]
    _, inv = np.unique(vpiece, return_inverse=True)
    lo = np.full((inv.max() + 1, 3), np.inf); hi = np.full((inv.max() + 1, 3), -np.inf)
    np.minimum.at(lo, inv, d['co']); np.maximum.at(hi, inv, d['co'])
    diag = np.linalg.norm(hi - lo, axis=1)
    fdiag = diag[inv[d['lv'][d['ls']]]]
    kill = (kind == RC.K_RIVET) | (fdiag < cut)
    n = o.copy()
    n.data = me.copy()
    n.name = o.name + suffix; n.data.name = n.name
    for c in o.users_collection:
        c.objects.link(n)
    bm = bmesh.new(); bm.from_mesh(n.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.nonzero(kill)[0].tolist()], context='FACES_ONLY')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context='EDGES')
    bm.to_mesh(n.data); bm.free()
    tri = lambda m: int(sum(len(p.vertices) - 2 for p in m.polygons))
    return n, dict(tris=tri(n.data), faces=len(n.data.polygons),
                   rivet_tris_dropped=int(np.sum((d['lt'] - 2)[kind == RC.K_RIVET])),
                   small_tris_dropped=int(np.sum((d['lt'] - 2)[(kind != RC.K_RIVET) & (fdiag < cut)])), cut_m=cut)


LODS = {}
for g_, o in OBJ.items():
    LODS[g_] = {'0': dict(tris=int(sum(len(p.vertices) - 2 for p in o.data.polygons)))}
    for lvl, cut in (('1', A.lod1), ('2', A.lod2)):
        n, r = lod_copy(o, cut, '_LOD' + lvl)
        LODS[g_][lvl] = r
sk_base = sum(len(p.vertices) - 2 for o in [sob] + props for p in o.data.polygons)
rep['lods'] = dict(details=LODS, sk_base_tris=int(sk_base),
                   sk_tris={lvl: int(sk_base + LODS['M'][lvl]['tris']) for lvl in ('0', '1', '2')},
                   hull_detail_tris={lvl: LODS['H'][lvl]['tris'] for lvl in ('0', '1', '2')})
log('LODs:', rep['lods']['sk_tris'], rep['lods']['hull_detail_tris'])

# ------------------------------------------------------------------ 7. skin + parenting (the export's state)
for o in [sob] + props + [x for x in bpy.data.objects if x.type == 'MESH' and x.name.startswith(RC.MOVING)]:
    o.parent = arm
    o.matrix_parent_inverse.identity()
    o.matrix_world = Matrix.Identity(4)
    if not any(m.type == 'ARMATURE' for m in o.modifiers):
        m = o.modifiers.new('Armature', 'ARMATURE')
        m.object = arm
# palette table (slot 20: the kit's lamp glow; the material parameter keeps the name Pal_20_spare_20)
pal = [dict(index=i, slot=n, linear=[round(float(x), 4) for x in c]) for i, (n, c) in enumerate(RC.PALETTE_SLOTS)]
pal[GLOW_SLOT]['linear'] = list(GLOW_LIN)
pal[GLOW_SLOT]['note'] = 'iteration 2: the kit lamps (glow); name kept so M_AirshipR3 needs no rebuild'
used = {}
for g_, o in OBJ.items():
    p_ = RC.face_attr_get(o.data, 'r3_pal')
    used[g_] = {RC.PALETTE_SLOTS[i][0]: int((p_ == i).sum()) for i in np.unique(p_)}
man = dict(palette=pal, palette_use=used, bones=BONES, sources=SRC_NAMES, lods=rep['lods'], pack=PACK,
           objects={o.name: dict(verts=len(o.data.vertices), faces=len(o.data.polygons),
                                 tris=int(sum(len(p.vertices) - 2 for p in o.data.polygons)))
                    for o in bpy.data.objects if o.type == 'MESH'})
dump(man, os.path.join(OUT, 'manifest.json'))
np.savez_compressed(os.path.join(OUT, 'manifest_arrays.npz'), bone_names=np.array(BONES),
                    moving_vert_bone=VB['M'], hull_vert_bone=VB['H'],
                    moving_pal=PAL_OF['M'], hull_pal=PAL_OF['H'])
rep['seconds'] = round(time.time() - T0, 1)
dump(rep, os.path.join(OUT, 'prep_report.json'))
for o in list(bpy.data.objects):
    if o.name.startswith('I2_'):
        bpy.data.objects.remove(o)
bpy.ops.outliner.orphans_purge(do_recursive=True) if hasattr(bpy.ops.outliner, 'orphans_purge') else None
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, 'i2_export.blend'), compress=True)
log('saved', os.path.join(OUT, 'i2_export.blend'))
sys.stdout.flush()
os._exit(0)
