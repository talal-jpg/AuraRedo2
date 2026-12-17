"""Iteration 2 export, step 2: the ink textures (round 3's r3_bake.py method, EXPORT_R3.md section 3).

  python3 i2_bake.py [--out DIR] [--pages H,M,hull,P] [--compare REPORT.json]

Opens <out>/i2_export.blend (i2_prep.py; never saved) and writes <out>/textures/:
  T_AirshipR3_DetailInk_H.png  4096  SM_AirshipR3_HullDetail's atlas (new)
  T_AirshipR3_DetailInk_M.png  4096  SM_AirshipR3Detail_Moving's atlas (new)
  T_AirshipR3_HullInk.png      4096  round 3's file with G (rivet dots on the bare hull) stamped again from the
                                     iteration 2 rivets: SM_Airship and its R3Ink UVs are unchanged, so R is round 3's
                                     byte for byte, but round 3's dots sat under round 3's rivets, most of them gone now
  T_AirshipR3_PropsInk.png     2048  round 3's file, unchanged (the props did not change)
  T_AirshipR3_HullComicMask.png      round 3's file, unchanged
R = (d + dneg) / (dmax + dneg), d = signed distance to the nearest ink line in metres (0..1 = -2..12 cm); G = rivet
dots; B = 0. Reserved blocks: BLANK top right (d = dmax), plate sides top left (d = side_d).
PNG rows: the file's first row is v = 1 (the top), as Blender writes it.
"""
import sys, os, json, math, time, hashlib, shutil, argparse
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from i2_paths import REPO, WORK, OUT as OUT_DEFAULT, R3 as R3_SCRIPTS, I2_BLEND  # noqa: E402  (sys.path: R3, KIT, HERE)
import bpy
import numpy as np
from PIL import Image
from mathutils import Vector as V, Matrix
from mathutils.bvhtree import BVHTree
import r3_common as RC
import r3_sdf as S
import r3_raster as RR

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=OUT_DEFAULT)
ap.add_argument('--r3-tex', default=os.path.join(REPO, 'SourceArt/Airship/textures/r3'))
ap.add_argument('--pages', default='H,M,hull,P')
ap.add_argument('--dmax', type=float, default=0.12)
ap.add_argument('--dneg', type=float, default=0.02)
ap.add_argument('--dot-r', type=float, default=0.018)
ap.add_argument('--dot-r-hull', type=float, default=0.012)
ap.add_argument('--side-d', type=float, default=0.015)
ap.add_argument('--margin-px', type=int, default=8)
ap.add_argument('--behind', type=float, default=0.7)
ap.add_argument('--box-deg', type=float, default=60.0)
ap.add_argument('--tex-dir', default='')
ap.add_argument('--compare', default='')
A = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
OUT = A.out
TEXD = A.tex_dir or os.path.join(OUT, 'textures')
os.makedirs(TEXD, exist_ok=True)
PAGES = A.pages.split(',')
DMAX, DNEG, SIDE_D = A.dmax, A.dneg, A.side_d
T0 = time.time()
EXPORT_BLEND = os.path.join(OUT, 'i2_export.blend')


def log(*a):
    print('[i2_bake %6.1fs]' % (time.time() - T0), *a, flush=True)


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


rep = dict(started=time.strftime('%Y-%m-%d %H:%M:%S'), export_blend=EXPORT_BLEND, export_blend_md5=md5(EXPORT_BLEND),
           knobs=dict(dmax=DMAX, dneg=DNEG, side_d=SIDE_D, dot_r=A.dot_r, dot_r_hull=A.dot_r_hull, crease=A.box_deg,
                      margin_px=A.margin_px, lists='piece', behind=A.behind,
                      encoding='R = (d + dneg) / (dmax + dneg), d in metres (negative beyond a feature edge)'),
           pages={})
bpy.ops.wm.open_mainfile(filepath=EXPORT_BLEND)
arm = bpy.data.objects['Armature']
for pb in arm.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
bpy.context.view_layer.update()
OBJN = {'H': RC.HULLDET, 'M': RC.MOVING}
for n in list(OBJN.values()) + [RC.HULL_OBJ]:
    assert np.allclose(np.array(bpy.data.objects[n].matrix_world), np.eye(4)), n


def bilinear(img, uv):
    H, W = img.shape
    x = np.clip(uv[:, 0] * W - 0.5, 0, W - 1.001); y = np.clip(uv[:, 1] * H - 0.5, 0, H - 1.001)
    x0 = np.floor(x).astype(np.int64); y0 = np.floor(y).astype(np.int64)
    fx = x - x0; fy = y - y0
    a = img[y0, x0] * (1 - fx) + img[y0, x0 + 1] * fx
    b = img[y0 + 1, x0] * (1 - fx) + img[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


def seam_check(me, faces_ok, R, density, uvname):
    """distance continuity across UV seams between textured faces (metres), as r3_bake"""
    d = RC.mesh_np(me)
    uv = RC.uv_get(me, uvname)
    nxt = np.arange(len(d['lv'])) + 1
    nxt[d['ls'] + d['lt'] - 1] = d['ls']
    L = np.nonzero(faces_ok[d['lp']])[0]
    a, b = d['lv'][L], d['lv'][nxt[L]]
    key = np.minimum(a, b) * (len(d['co']) + 1) + np.maximum(a, b)
    o = np.argsort(key, kind='stable'); ks = key[o]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    i, j = L[o[same]], L[o[same + 1]]
    vi = d['lv'][i]
    sj = d['lv'][j] == vi
    uj_v = np.where(sj[:, None], uv[j], uv[nxt[j]]); uj_w = np.where(sj[:, None], uv[nxt[j]], uv[j])
    ui_v, ui_w = uv[i], uv[nxt[i]]
    seam = (np.abs(ui_v - uj_v).max(1) > 1e-6) | (np.abs(ui_w - uj_w).max(1) > 1e-6)
    out = dict(seam_edges=int(seam.sum()))
    if not seam.any():
        return out
    dif = []
    for t in (0.25, 0.5, 0.75):
        pa = ui_v[seam] * (1 - t) + ui_w[seam] * t
        pb = uj_v[seam] * (1 - t) + uj_w[seam] * t
        dif.append(np.stack([bilinear(R, pa), bilinear(R, pb)], 1))
    dd = np.concatenate(dif)
    ad = np.abs(dd[:, 0] - dd[:, 1]) * 100.0
    out.update(samples=int(len(dd)), abs_diff_cm={str(p): round(float(np.percentile(ad, p)), 3) for p in (50, 95, 99, 99.9)},
               max_cm=round(float(ad.max()), 2), over_1cm=int((ad > 1.0).sum()), over_2cm=int((ad > 2.0).sum()))
    tol = max(0.01, 1.5 / max(density, 1.0))
    out['tolerance_cm'] = round(tol * 100, 2)
    for w in (0.005, 0.02, 0.06):
        ink_a, ink_b = dd[:, 0] < w, dd[:, 1] < w
        mis = (ink_a & (dd[:, 1] > w + tol)) | (ink_b & (dd[:, 0] > w + tol))
        out['ink_mismatch_halfwidth_%gcm' % (w * 100)] = dict(samples=int(mis.sum()), share=round(float(mis.mean()), 5))
    return out


def stamp_dots(pos, cov, size, density, rivets, dot_r):
    dots = np.zeros(size * size, np.float32)
    if not rivets:
        return dots.reshape(size, size), 0
    P = pos[cov]
    idx = np.nonzero(cov.ravel())[0]
    CELL = 0.05
    key = np.floor(P / CELL).astype(np.int64)
    h = (key[:, 0] * 73856093) ^ (key[:, 1] * 19349663) ^ (key[:, 2] * 83492791)
    order = np.argsort(h, kind='stable'); hs = h[order]
    aa = 0.5 / max(density, 1.0)
    n_ok = 0
    for foot, n in rivets:
        kk = np.floor(foot / CELL).astype(np.int64)
        cand = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    hh = ((kk[0] + dx) * 73856093) ^ ((kk[1] + dy) * 19349663) ^ ((kk[2] + dz) * 83492791)
                    a0, a1 = np.searchsorted(hs, hh), np.searchsorted(hs, hh, side='right')
                    if a1 > a0:
                        cand.append(order[a0:a1])
        if not cand:
            continue
        cand = np.concatenate(cand)
        rel = P[cand] - foot
        along = rel @ n
        inpl = np.linalg.norm(rel - np.outer(along, n), axis=1)
        v = np.clip((dot_r + aa - inpl) / (2 * aa), 0, 1) * (np.abs(along) < 0.03)
        if v.max() > 0:
            n_ok += 1
        ii = idx[cand]
        dots[ii] = np.maximum(dots[ii], v)
    return dots.reshape(size, size), n_ok


def save_png(path, rgb):
    """rgb (size, size, 3) floats 0..1, row 0 = v 0 -> 8-bit RGB PNG, first file row = v 1"""
    b = np.clip(np.round(np.asarray(rgb, np.float64) * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(np.ascontiguousarray(np.flipud(b)), 'RGB').save(path, compress_level=6)


def load_png(path):
    """-> uint8 (size, size, 3), row 0 = v 0"""
    return np.ascontiguousarray(np.flipud(np.asarray(Image.open(path).convert('RGB'))))


# ------------------------------------------------------------------ hull faces on SM_Airship's own atlas (R3Ink)
sme = bpy.data.objects[RC.HULL_OBJ].data
H_ = RC.mesh_np(sme)
huv = RC.uv_get(sme, RC.UV_HULL_INK)
HS = 4096
blank_c = np.array((1.0 - RC.BLOCK * 0.5 / HS, 1.0 - RC.BLOCK * 0.5 / HS))
ink_c = np.array((RC.BLOCK * 0.5 / HS, 1.0 - RC.BLOCK * 0.5 / HS))
in_blank = np.all(np.abs(huv - blank_c) < 1e-6, 1)
in_ink = np.all(np.abs(huv - ink_c) < 1e-6, 1)
hk_blank = np.logical_and.reduceat(in_blank, H_['ls'])
hk_ink = np.logical_and.reduceat(in_ink, H_['ls'])
HULL_KIND = np.where(hk_blank, RC.K_THIN, np.where(hk_ink, RC.K_INKSIDE, RC.K_ATLAS)).astype(np.int32)
rep['hull_faces'] = dict(total=len(HULL_KIND), atlas=int((HULL_KIND == RC.K_ATLAS).sum()), blank=int(hk_blank.sum()),
                         ink_side=int(hk_ink.sum()), note='kinds read back from round 3\'s R3Ink UVs')
log('hull faces from R3Ink UVs:', rep['hull_faces'])

# ------------------------------------------------------------------ rivets: foot points and the page under them
t0 = time.time()
own_co, own_tri, own_page, own_face = [], [], [], []
off = 0
KINDS = {'hull': HULL_KIND}
for pg, name in (('hull', RC.HULL_OBJ), ('H', RC.HULLDET), ('M', RC.MOVING)):
    me = bpy.data.objects[name].data
    d = RC.mesh_np(me)
    kind = KINDS.get(pg)
    if kind is None:
        kind = KINDS[pg] = RC.face_attr_get(me, 'r3_kind')
    ok = kind != RC.K_RIVET
    _, tv_, tp_ = RC.tri_arrays(me)
    k_ = ok[tp_]
    own_co.append(d['co'])
    own_tri.append(tv_[k_] + off)
    own_page += [pg] * int(k_.sum()); own_face.append(tp_[k_])
    off += len(d['co'])
own_face = np.concatenate(own_face)
obvh = BVHTree.FromPolygons(np.vstack(own_co).tolist(), np.vstack(own_tri).tolist(), all_triangles=True)
del own_tri
RIVETS = {'hull': [], 'H': [], 'M': []}
rv_stat = dict(pieces=0, no_hit=0, on_textured_face=0, on_blank_face=0, by_page={})
for name in (RC.HULLDET, RC.MOVING):
    me = bpy.data.objects[name].data
    d = RC.mesh_np(me)
    kind = RC.face_attr_get(me, 'r3_kind')
    rf = np.nonzero(kind == RC.K_RIVET)[0]
    piece = S.pieces(len(d['co']), d['ls'], d['lt'], d['lv'])
    order = np.argsort(piece[rf], kind='stable')
    rfs = rf[order]; pcs = piece[rfs]
    cut = np.nonzero(np.diff(pcs))[0] + 1
    for faces in np.split(rfs, cut):
        rv_stat['pieces'] += 1
        vs = np.unique(np.concatenate([d['lv'][d['ls'][p]:d['ls'][p] + d['lt'][p]] for p in faces]))
        c = d['co'][vs].mean(0)
        # the surface under the head: the nearest point of any other piece (round 3 cast a ray along the head's largest
        # face; the kit's bolt heads are cylinders whose largest face is often a side, so that ray ran along the plate)
        hit, nrm, idx, dist_ = obvh.find_nearest(V(c), 0.06)
        best = None if hit is None else (hit, nrm, idx, dist_)
        if best is None:
            rv_stat['no_hit'] += 1
            continue
        pg, fq = own_page[best[2]], own_face[best[2]]
        textured = KINDS[pg][fq] == RC.K_ATLAS
        rv_stat['on_textured_face' if textured else 'on_blank_face'] += 1
        rv_stat['by_page'][pg] = rv_stat['by_page'].get(pg, 0) + 1
        if textured:
            RIVETS[pg].append((np.array(best[0]), np.array(best[1])))
rv_stat['seconds'] = round(time.time() - t0, 1)
rep['rivets'] = rv_stat
log('rivets', rv_stat)
del obvh


def page_density(uvl, co, tl, tv, keep, size):
    dens, a3 = RC.texel_density(uvl, co, tl, tv, keep, size)
    dmed = float(np.interp(0.5, np.cumsum(a3[np.argsort(dens)]) / a3.sum(), np.sort(dens))) if len(dens) else 0.0
    return dens, a3, dmed


# ------------------------------------------------------------------ detail pages H and M
for pg in [p for p in PAGES if p in ('H', 'M')]:
    t_page = time.time()
    size = 4096
    ob = bpy.data.objects[OBJN[pg]]
    me = ob.data
    d = RC.mesh_np(me)
    nP = len(d['ls'])
    kind = RC.face_attr_get(me, 'r3_kind')
    pal = RC.face_attr_get(me, 'r3_pal')
    cap = RC.face_attr_get(me, 'r3_cap')
    atlas = kind == RC.K_ATLAS
    t = time.time()
    tl, tv, tp = RC.tri_arrays(me)
    uvl = RC.uv_get(me, RC.UV_INK)
    kt = atlas[tp]
    t_uv, t_co, t_face, t_vv = uvl[tl[kt]], d['co'][tv[kt]], tp[kt], tv[kt]
    owner, inside, nedge = RR.raster(t_uv, size, A.margin_px)
    cov = owner >= 0
    pos = RR.positions(t_uv, t_co, owner, size)
    fid = np.where(cov, t_face[np.maximum(owner, 0)], -1)
    bake_s = round(time.time() - t, 1)
    log('%s: rasterised %d triangles (%s s), %d texels inside, %d in the margin' % (pg, kt.sum(), bake_s, inside.sum(),
                                                                                   (cov & ~inside).sum()))
    t = time.time()
    segs, sv, fcount = S.feature_segments(d['co'], d['ls'], d['lt'], d['lv'], None, d['fn'], pal.astype(np.int64),
                                          crease_deg=A.box_deg, cap=cap.astype(np.int64), faces_ok=kind != RC.K_RIVET)
    piece = S.pieces(len(d['co']), d['ls'], d['lt'], d['lv'])
    csr = S.face_lists_piece(d['co'], d['ls'], d['lt'], d['lv'], sv, piece, DMAX, faces_ok=atlas)
    dist = S.distance_map_n(fid, pos, cov, csr, segs, DMAX, d['fn'], faces_ok=atlas, behind=A.behind)
    nv = len(d['co']) + 1
    fkey = np.sort(np.minimum(sv[:, 0], sv[:, 1]) * nv + np.maximum(sv[:, 0], sv[:, 1]))
    oi = np.nonzero((cov & ~inside).ravel())[0]
    ot = owner.ravel()[oi]; oe = nedge.ravel()[oi].astype(np.int64)
    va = t_vv[ot, oe]; vb = t_vv[ot, (oe + 1) % 3]
    ek = np.minimum(va, vb) * nv + np.maximum(va, vb)
    j = np.clip(np.searchsorted(fkey, ek), 0, max(len(fkey) - 1, 0))
    isf = (fkey[j] == ek) if len(fkey) else np.zeros(len(ek), bool)
    Pp = pos.reshape(-1, 3)[oi[isf]]
    A_, B_ = d['co'][va[isf]], d['co'][vb[isf]]
    AB = B_ - A_
    tt = np.clip(((Pp - A_) * AB).sum(1) / np.maximum((AB * AB).sum(1), 1e-18), 0, 1)
    dneg = np.linalg.norm(Pp - (A_ + tt[:, None] * AB), axis=1)
    dist = dist.ravel()
    dist[oi[isf]] = -np.minimum(dneg, DNEG)
    dist = dist.reshape(size, size)
    t_sdf = round(time.time() - t, 1)
    dens, a3, dmed = page_density(uvl, d['co'], tl, tv, atlas[tp], size)
    dots, n_dot = stamp_dots(pos, cov, size, dmed, RIVETS[pg], A.dot_r)
    R = (np.clip(dist, -DNEG, DMAX) + DNEG) / (DMAX + DNEG)
    G = dots
    B = np.zeros((size, size), np.float32)
    bl = RC.BLOCK
    R[size - bl:, size - bl:] = 1.0; G[size - bl:, size - bl:] = 0.0
    R[size - bl:, :bl] = (SIDE_D + DNEG) / (DMAX + DNEG); G[size - bl:, :bl] = 0.0
    path = os.path.join(TEXD, 'T_AirshipR3_DetailInk_%s.png' % pg)
    save_png(path, np.stack([R, G, B], 2))
    seam = seam_check(me, atlas, dist, dmed, RC.UV_INK)
    near = inside & (dist < 0.01)
    rep['pages'][pg] = dict(
        texture=path, md5=md5(path), size=size, uv=RC.UV_INK, objects=[ob.name], faces=nP,
        atlas_faces=int(atlas.sum()), inside_texels=int(inside.sum()), margin_texels=int((cov & ~inside).sum()),
        signed_margin_texels=int(isf.sum()), coverage=round(float(inside.mean()), 4),
        density_median=round(dmed, 1), density=RC.weighted_pct(dens, a3), features=fcount,
        ink_texels_lt_1cm=int(near.sum()), ink_share_of_inside=round(float(near.sum() / max(inside.sum(), 1)), 4),
        rivets_dotted=n_dot, rivets_assigned=len(RIVETS[pg]), dot_texels=int((G > 0.5).sum()), seams=seam,
        seconds=dict(raster=bake_s, sdf=t_sdf, total=round(time.time() - t_page, 1)))
    log('%s: %s' % (pg, json.dumps({k: rep['pages'][pg][k] for k in ('density_median', 'features', 'rivets_dotted',
                                                                       'ink_share_of_inside', 'seams')})))
    del pos, fid, cov, dist, R, G, B, owner, inside, nedge, dots

# ------------------------------------------------------------------ hull page: round 3's R, the dots stamped again
if 'hull' in PAGES:
    t_page = time.time()
    src = os.path.join(A.r3_tex, 'T_AirshipR3_HullInk.png')
    img = load_png(src)
    assert img.shape == (HS, HS, 3), img.shape
    # orientation check: the BLANK block (top right of the page) holds R = 255
    assert img[HS - RC.BLOCK:, HS - RC.BLOCK:, 0].min() == 255, 'unexpected row order in %s' % src
    d = H_
    tl, tv, tp = RC.tri_arrays(sme)
    atlas = HULL_KIND == RC.K_ATLAS
    kt = atlas[tp]
    t_uv, t_co = huv[tl[kt]], d['co'][tv[kt]]
    owner, inside, nedge = RR.raster(t_uv, HS, A.margin_px)
    cov = owner >= 0
    pos = RR.positions(t_uv, t_co, owner, HS)
    dens, a3, dmed = page_density(huv, d['co'], tl, tv, atlas[tp], HS)
    dots, n_dot = stamp_dots(pos, cov, HS, dmed, RIVETS['hull'], A.dot_r_hull)
    old_dots = int((img[:, :, 1] > 127).sum())
    out = img.copy()
    out[:, :, 1] = np.clip(np.round(dots * 255.0), 0, 255).astype(np.uint8)
    bl = RC.BLOCK
    out[HS - bl:, HS - bl:, 1] = 0; out[HS - bl:, :bl, 1] = 0
    path = os.path.join(TEXD, 'T_AirshipR3_HullInk.png')
    Image.fromarray(np.ascontiguousarray(np.flipud(out)), 'RGB').save(path, compress_level=6)
    rep['pages']['hull'] = dict(texture=path, md5=md5(path), size=HS, uv=RC.UV_HULL_INK, source_r3=src, source_r3_md5=md5(src),
                                r_identical_to_r3=bool(np.array_equal(out[:, :, 0], img[:, :, 0])),
                                b_identical_to_r3=bool(np.array_equal(out[:, :, 2], img[:, :, 2])),
                                density_median=round(dmed, 1), r3_dot_texels=old_dots, rivets_assigned=len(RIVETS['hull']),
                                rivets_dotted=n_dot, dot_texels=int((out[:, :, 1] > 127).sum()),
                                seconds=round(time.time() - t_page, 1))
    log('hull: %s' % {k: rep['pages']['hull'][k] for k in ('r_identical_to_r3', 'r3_dot_texels', 'rivets_dotted', 'dot_texels')})
    del pos, cov, owner, inside, nedge, dots, out, img

# ------------------------------------------------------------------ unchanged pages
if 'P' in PAGES:
    for f in ('T_AirshipR3_PropsInk.png', 'T_AirshipR3_HullComicMask.png'):
        s_, d_ = os.path.join(A.r3_tex, f), os.path.join(TEXD, f)
        shutil.copyfile(s_, d_)
        rep['pages'][f[:-4]] = dict(texture=d_, md5=md5(d_), copied_from=s_, unchanged=md5(d_) == md5(s_))
    rep['pages']['P'] = dict(rep['pages']['T_AirshipR3_PropsInk'], size=2048)
if A.compare:
    old = json.load(open(A.compare))
    rep['compare'] = {pg: ('SAME' if old['pages'].get(pg, {}).get('md5') == v['md5'] else 'DIFF') for pg, v in rep['pages'].items()}
    log('compare', rep['compare'])
rep['seconds'] = round(time.time() - T0, 1)
rname = 'bake_report.json' if not A.tex_dir else 'bake_report_%s.json' % os.path.basename(TEXD.rstrip('/'))
with open(os.path.join(OUT, rname), 'w') as f:
    json.dump(rep, f, indent=1, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o))
log('done ->', TEXD)
sys.stdout.flush()
os._exit(0)
