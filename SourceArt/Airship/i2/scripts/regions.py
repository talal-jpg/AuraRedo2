"""Iteration 2: the jetpack kit on the parts that are not the curved hull: the bow block (sides, chamfers, bottom,
front and aft faces), the keel block, the gantry's side beams and raised platform, the transom, the rudder and the two
fan housings. Flat-ish parts use ProjMap (projected frame), round ones a section chart round an axis (SecChart, like the
hull's flank chart). Every part is filled with zone 1's course machinery (filler.py) and the same pieces."""
import math, random, time
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
import bmesh
import ship_scene as S
import ship_chart as C
from ship_kit import ShipKit
from projmap import ProjMap, frame_from_normal
from hullmap2 import HullMap2
from filler import Filler, pack
import ship_v2 as V2
from flank_side import fin_bank


# ---------------------------------------------------------------------------------------------- geometry sets
class Ship:
    def __init__(self, objs):
        self.objs = objs
        self.sm = objs['SM_Airship']
        me = self.sm.data
        self.pal = S.face_palette(me)
        self.fb = np.array(S.face_bone(self.sm))
        self.cent = S.face_centers(me)
        n = np.zeros(len(me.polygons) * 3); me.polygons.foreach_get('normal', n)
        self.nrm = n.reshape(-1, 3)
        vs = np.zeros(len(me.vertices) * 3); me.vertices.foreach_get('co', vs)
        self.V = [Vector(v) for v in vs.reshape(-1, 3)]
        self.polys = [tuple(p.vertices) for p in me.polygons]
        self.others = [o for o in objs.values() if o is not self.sm and len(o.data.polygons)]

    def bvh(self, mask):
        return BVHTree.FromPolygons(self.V, [self.polys[i] for i in np.nonzero(mask)[0]])

    def obst(self, skin_mask):
        return C.bvh_from([self.sm] + self.others, [~skin_mask] + [None] * len(self.others))


class SecChart:
    """rays in the (y, z) plane round an axis line (axis_fn(x) -> (y, z)), d = (0, cos phi, sin phi), cast from far
    outside inward onto the skin; obstacles within `clear` of the skin cover it (ship_chart.Chart with a moving axis)"""
    def __init__(self, skin, obst, xs, phis, axis_fn, clear=0.3, far=12.0):
        self.xs = np.asarray(xs, float); self.phd = np.asarray(phis, float)
        nx, nj = len(self.xs), len(self.phd)
        self.P = np.full((nx, nj, 3), np.nan); self.N = np.full((nx, nj, 3), np.nan)
        self.hit = np.zeros((nx, nj), bool); self.cov = np.zeros((nx, nj), bool)
        for i, x in enumerate(self.xs):
            ay, az = axis_fn(x)
            ax = Vector((x, ay, az))
            for j, p in enumerate(np.radians(self.phd)):
                d = Vector((0.0, math.cos(p), math.sin(p)))
                o = ax + d * far
                loc, nrm, idx, dist = skin.ray_cast(o, -d, far)
                if loc is None:
                    continue
                if nrm.dot(d) < 0:
                    nrm = -nrm
                self.hit[i, j] = True; self.P[i, j] = loc; self.N[i, j] = nrm
                lo, no, io, do = obst.ray_cast(o, -d, far)
                if lo is not None and do < dist + 0.002 and dist - do < clear:
                    self.cov[i, j] = True
                l2, n2, i2, d2 = obst.ray_cast(loc + nrm * 0.005, nrm, clear)
                if l2 is not None:
                    self.cov[i, j] = True

    def free(self):
        return self.hit & ~self.cov


# ---------------------------------------------------------------------------------------------- generic dressing
RUST_MATS = (('rust2', 0.42), ('rust', 0.36), ('mach', 0.14), ('paint2', 0.08))


def rows(F, u0, u1, s0, s1, row_h, widths, mats, band='R', min_h=0.4, gap=0.06, cuts=None, tess=None, first=None):
    """fill s0..s1 with courses of about row_h; returns the row limits"""
    n = max(1, int(round((s1 - s0) / row_h)))
    lims = []
    for k in range(n):
        lo = s0 + (s1 - s0) * k / n + (gap / 2 if k else 0)
        hi = s0 + (s1 - s0) * (k + 1) / n - (gap / 2 if k < n - 1 else 0)
        F.course(f'{band}{k}', u0, u1, (lo + hi) / 2, lo, hi, widths, min_h=min(min_h, (hi - lo) * 0.8), mats=mats,
                 cuts=cuts, first=first)
        lims.append((lo, hi))
    return lims


def plates_by_size(F, bands=None):
    out = []
    for (b, pp, m) in F.PLATES:
        if bands and not any(b.startswith(x) for x in bands):
            continue
        a = np.asarray(pp)
        out.append(((a[:, 0].max() - a[:, 0].min()) * (a[:, 1].max() - a[:, 1].min()), a, b, m))
    out.sort(key=lambda t: -t[0])
    return out


def decorate(F, W, rng, n_xbrace=0, n_vents=0, n_jbox=0, n_fins=0, n_boss=0, n_markers=0, bands=None, h=0.06,
             hose=False):
    """kit features on the biggest plates of a filler, each plate used once"""
    cands = plates_by_size(F, bands)
    used = set()
    def take(min_w, min_h):
        for k, (ar, a, b, m) in enumerate(cands):
            if k in used:
                continue
            w = a[:, 0].max() - a[:, 0].min(); hh = a[:, 1].max() - a[:, 1].min()
            if w >= min_w and hh >= min_h:
                used.add(k)
                return a
        return None
    for _ in range(n_xbrace):
        a = take(1.3, 0.8)
        if a is None:
            break
        pu0, pu1, ps0, ps1 = a[:, 0].min(), a[:, 0].max(), a[:, 1].min(), a[:, 1].max()
        uc, sc = (pu0 + pu1) / 2, (ps0 + ps1) / 2
        bw, bh = min(1.45, pu1 - pu0 - 0.4), min(0.95, ps1 - ps0 - 0.3)
        F.put(lambda k: V2.xbrace_bay(k, uc - bw / 2, sc - bh / 2, uc + bw / 2, sc + bh / 2, h))
    for _ in range(n_fins):
        a = take(1.0, 0.7)
        if a is None:
            break
        pu0, pu1, ps0, ps1 = a[:, 0].min(), a[:, 0].max(), a[:, 1].min(), a[:, 1].max()
        uc, sc = (pu0 + pu1) / 2, (ps0 + ps1) / 2
        w, hh = min(1.3, pu1 - pu0 - 0.35), min(0.8, ps1 - ps0 - 0.3)
        F.put(lambda k: fin_bank(k, uc - w / 2, sc - hh / 2, uc + w / 2, sc + hh / 2, h))
    for _ in range(n_vents):
        a = take(0.9, 0.55)
        if a is None:
            break
        pu0, pu1, ps0, ps1 = a[:, 0].min(), a[:, 0].max(), a[:, 1].min(), a[:, 1].max()
        sc = (ps0 + ps1) / 2
        hgt = min(0.55, ps1 - ps0 - 0.3)
        n = max(1, min(3, int((pu1 - pu0 - 0.3) / 0.43)))
        ua = (pu0 + pu1) / 2 - (n - 1) * 0.43 / 2
        for q in range(n):
            F.put(lambda k, uu=ua + q * 0.43: V2.vent(k, uu, sc, h, 0.32, hgt, 6), tess=None)
    for _ in range(n_jbox):
        a = take(0.8, 0.6)
        if a is None:
            break
        uc = (a[:, 0].min() + a[:, 0].max()) / 2; sc = (a[:, 1].min() + a[:, 1].max()) / 2
        F.put(lambda k: V2.junction_box(k, uc, sc, h), tess=None)
        if hose:
            d = rng.choice((-1, 1))
            pts = [(uc + d * 0.18, sc - 0.24, 0.10), (uc + d * 0.6, sc - 0.36, 0.13), (uc + d * 1.3, sc - 0.4, 0.14),
                   (uc + d * 2.0, sc - 0.3, 0.12)]
            P, N = F.m.at([p[0] for p in pts], [p[1] for p in pts])
            if not np.isnan(P).any():
                world = [Vector(P[k] + N[k] * pts[k][2]) for k in range(len(pts))]
                W.hose(world, 0.05, 'dark', ferrule='brass', ribs=0.12)
    for _ in range(n_boss):
        a = take(0.6, 0.5)
        if a is None:
            break
        uc = (a[:, 0].min() + a[:, 0].max()) / 2; sc = (a[:, 1].min() + a[:, 1].max()) / 2
        F.put(lambda k: V2.boss(k, uc, sc, h, R=0.2, mat='paint2', rot=rng.uniform(0, 1)), tess=None)
    for _ in range(n_markers):
        a = take(0.5, 0.4)
        if a is None:
            break
        F.put(lambda k, u=a[:, 0].max() - 0.15, s=a[:, 1].max() - 0.15: V2.marker(k, u, s, h, r=0.07), tess=None)


def straps_on_seams(F, W, bands, mat='paint2', w=0.17):
    """butt straps over each seam of the given bands (the full height of the course at that seam)"""
    seen = []
    n = 0
    for (b, pp, m) in list(F.PLATES):
        if b not in bands:
            continue
        a = np.asarray(pp)
        for u in (a[:, 0].min() - F.GAP / 2, a[:, 0].max() + F.GAP / 2):
            if any(abs(u - x) < 0.1 and bb == b for (x, bb) in seen):
                continue
            # a seam: another plate of the band within a gap on the other side
            other = [np.asarray(q) for (b2, q, m2) in F.PLATES if b2 == b and q is not pp]
            if not any(abs(np.asarray(o)[:, 0].min() - u) < F.GAP or abs(np.asarray(o)[:, 0].max() - u) < F.GAP
                       for o in other):
                continue
            seen.append((u, b))
            ext = F.course_extent(b, u)
            if ext and ext[1] - ext[0] > 0.4 and F.strap(u, ext[0] + 0.03, ext[1] - 0.03, w=w, mat=mat):
                n += 1
    return n


# ---------------------------------------------------------------------------------------------- the parts
def proj_filler(ship, W, rng, skin_mask, n, prefer_u, centre, half_u, half_s, clear=0.30, max_tilt=20.0,
                max_step=0.03, d0=0.6, step=0.025, erode=2, bolt_sp=0.42, tess=None):
    U, Vv, N = frame_from_normal(n, prefer_u)
    surf = ship.bvh(skin_mask)
    obst = ship.obst(skin_mask)
    m = ProjMap(np.asarray(centre, float), U, Vv, N, (-half_u, half_u), (-half_s, half_s), surf, obst, d0=d0,
                step=step, clear=clear, max_tilt=max_tilt, max_step=max_step, erode=erode)
    F = Filler(m, W, rng, s_range=(-half_s, half_s), bolt_sp=bolt_sp, tess=tess)
    return F, m


def bow_block(ship, W, rng, log):
    """the rust block under the gantry: sides, lower chamfers, bottom, front and aft faces"""
    pal, fb, c = ship.pal, ship.fb, ship.cent
    blk = (pal == 3) & (fb == 'Hull') & (c[:, 0] >= 15.4) & (c[:, 2] < 4.25)
    out = []
    for side in (1, -1):
        # side wall (two planes, y 3.0..3.4)
        F, m = proj_filler(ship, W, rng, blk, (0.035, side, 0.0), (1, 0, 0), (21.3, side * 3.3, 2.4), 6.0, 1.6)
        if m.extent():
            pack(F, (1.3, 2.0), 1.45, 0.6, 0.45, RUST_MATS, band='S')
            decorate(F, W, rng, n_xbrace=1, n_vents=1, n_jbox=1, n_boss=1, hose=True)
        out.append(F)
        # lower chamfer
        F, m = proj_filler(ship, W, rng, blk, (0.10, side * 0.92, -0.38), (1, 0, 0), (19.0, side * 3.05, 0.2), 4.2, 0.9)
        ext = m.extent()
        if ext:
            rows(F, ext[0], ext[1], ext[2], ext[3], 0.7, (1.2, 1.8), RUST_MATS, band='K', min_h=0.35)
        out.append(F)
    # bottom (three planes)
    F, m = proj_filler(ship, W, rng, blk, (0.25, 0.0, -0.97), (1, 0, 0), (21.2, 0.0, 0.3), 5.9, 2.9, max_tilt=12.0)
    ext = m.extent()
    if ext:
        rows(F, ext[0], ext[1], ext[2], ext[3], 1.25, (1.5, 2.2), RUST_MATS, band='B')
        straps_on_seams(F, W, [f'B{k}' for k in range(5)], mat='rust')
        decorate(F, W, rng, n_fins=1, n_vents=2, n_markers=2)
    out.append(F)
    # front (x 27) and aft (x 15.5) faces
    for (n, cen, hu, hs) in (((1, 0, 0), (27.0, 0.0, 3.0), 3.1, 1.3), ((-1, 0, 0), (15.5, 0.0, 1.55), 3.4, 2.8)):
        F, m = proj_filler(ship, W, rng, blk, n, (0, 1, 0), cen, hu, hs)
        if m.extent():
            pack(F, (1.2, 1.9), 1.4, 0.6, 0.45, RUST_MATS, band='F')
            decorate(F, W, rng, n_vents=1, n_boss=1)
        out.append(F)
    log('bow block plates', sum(len(F.PLATES) for F in out))
    return out


def keel_block(ship, W, rng, log):
    """the keel block under the bow (Underside_Front, rust): a section chart round its length, plates in courses
    from the bottom centre line, wrap straps on shared stations"""
    pal, fb = ship.pal, ship.fb
    skin_mask = (pal == 16) & (fb == 'Hull')
    skin = ship.bvh(skin_mask)
    obst = ship.obst(skin_mask)
    # axis inside the block: from the hull bottom down to the keel line (block bottom z -4.67 at x 6.7 .. -1.1 at 14)
    def axis(x):
        zb = np.interp(x, [6.7, 14.0], [-4.6, -1.15])
        return 0.0, zb + 0.9
    xs = np.arange(6.75, 14.0, 0.05)
    phis = np.arange(-5.0, -175.01, -0.5)
    ch = SecChart(skin, obst, xs, phis, axis, clear=0.3)
    free = ch.free().copy()
    jb = float(np.argmin(abs(phis + 90.0)))
    hm = HullMap2(ch, free, anchor_j=np.full(len(xs), jb))
    F = Filler(hm, W, rng, s_range=(-4.0, 4.0))
    cuts = list(np.arange(7.6, 14.0, 1.55))
    F.course('K0', 6.8, 13.9, 0.0, -0.55, 0.55, (1.4, 1.8), min_h=0.4, mats=RUST_MATS, cuts=cuts)
    for sgn in (1, -1):
        for k, (a, b) in enumerate(((0.62, 1.75), (1.82, 3.0))):
            lo, hi = (a, b) if sgn > 0 else (-b, -a)
            F.course(f'K{k + 1}{"p" if sgn > 0 else "s"}', 6.8, 13.9, (lo + hi) / 2, lo, hi, (1.4, 1.8), min_h=0.4,
                     mats=RUST_MATS, cuts=cuts)
    nst = 0
    for u in cuts:
        exts = [F.course_extent(b, u) for b in ('K0', 'K1p', 'K2p', 'K1s', 'K2s')]
        exts = [e for e in exts if e]
        if not exts:
            continue
        s0 = min(e[0] for e in exts) + 0.03; s1 = max(e[1] for e in exts) - 0.03
        if s1 - s0 > 0.6 and F.strap(u, s0, s1, w=0.2, mat='rust'):
            nst += 1
    decorate(F, W, rng, n_vents=1, n_markers=1)
    log('keel block plates', len(F.PLATES), 'straps', nst)
    return [F]


def gantry(ship, W, rng, log):
    """the gantry's side beams (x 10.5 .. 27.5, z 5.85 .. 6.35) and the raised bow platform's sides: one course of
    narrow plates, vents and marker lights"""
    pal, fb, c = ship.pal, ship.fb, ship.cent
    out = []
    for side in (1, -1):
        beam = (pal == 5) & (fb == 'Hull') & (c[:, 0] > 10.4) & (c[:, 0] < 27.6) & (c[:, 2] > 5.8) & (c[:, 2] < 6.6) & \
               (side * c[:, 1] > 2.85)
        F, m = proj_filler(ship, W, rng, beam, (0.018, side, 0.0), (1, 0, 0), (19.0, side * 3.15, 6.1), 8.6, 0.35,
                           clear=0.12, erode=1, bolt_sp=0.34)
        ext = m.extent()
        if ext:
            F.course('G', ext[0], ext[1], (ext[2] + ext[3]) / 2, ext[2], ext[3], (1.3, 1.9), min_h=0.25,
                     mats=(('paint', 0.55), ('rust', 0.3), ('paint2', 0.15)))
            for k, (ar, a, b, mm) in enumerate(plates_by_size(F)):
                if k % 3 == 1:
                    uc = (a[:, 0].min() + a[:, 0].max()) / 2; sc = (a[:, 1].min() + a[:, 1].max()) / 2
                    F.put(lambda q, uc=uc, sc=sc: V2.vent(q, uc, sc, 0.06, 0.4, max(0.14, a[:, 1].max() - a[:, 1].min() - 0.16), 4), tess=None)
        out.append(F)
        plat = (fb == 'Hull') & (c[:, 0] > 23.6) & (c[:, 2] > 6.5) & (c[:, 2] < 7.4) & (side * c[:, 1] > 2.3) & \
               (np.abs(ship.nrm[:, 1]) > 0.9)
        if plat.sum():
            F, m = proj_filler(ship, W, rng, plat, (0.0, side, 0.0), (1, 0, 0), (27.5, side * 2.5, 6.95), 3.8, 0.45,
                               clear=0.15, erode=1, bolt_sp=0.34)
            ext = m.extent()
            if ext:
                F.course('P', ext[0], ext[1], (ext[2] + ext[3]) / 2, ext[2], ext[3], (1.2, 1.7), min_h=0.3,
                         mats=(('paint', 0.5), ('rust', 0.35), ('paint2', 0.15)))
                decorate(F, W, rng, n_vents=1, n_markers=1)
            out.append(F)
    log('gantry plates', sum(len(F.PLATES) for F in out))
    return out


def transom(ship, W, rng, log):
    """the flat stern (x -16.18, looking aft): rows of plates, each side its own random stream; a pipe header on
    the port side under the deck edge, a vent bank low on the starboard side (no pair of dark bays: round 3 found
    they read as eyes)"""
    pal, fb, c = ship.pal, ship.fb, ship.cent
    tr = (pal == 12) & (fb == 'Hull') & (c[:, 0] < -15.9) & (ship.nrm[:, 0] < -0.9)
    out = []
    for side in (1, -1):
        r2 = random.Random(rng.random())
        F, m = proj_filler(ship, W, r2, tr, (-1, 0, 0), (0, 1, 0), (-16.18, side * 1.95, 0.15), 1.75, 2.75,
                           clear=0.35)
        if m.extent():
            pack(F, (0.9, 1.6), 1.4, 0.55, 0.5, (('paint', 0.7), ('rust', 0.15), ('paint2', 0.15)), band='T')
            if side > 0:
                decorate(F, W, r2, n_jbox=1, n_boss=1, hose=True)
            else:
                decorate(F, W, r2, n_vents=1, n_markers=1)
        out.append(F)
    log('transom plates', sum(len(F.PLATES) for F in out))
    return out


def rudder(ship, W, rng, log):
    """both faces of the rudder (bone Rudder): a riveted edge band, few big plates, a strap pair, a boss at the
    tiller"""
    pal, fb, c = ship.pal, ship.fb, ship.cent
    rd = (fb == 'Rudder') & (np.abs(ship.nrm[:, 1]) > 0.95)
    out = []
    for side in (1, -1):
        F, m = proj_filler(ship, W, rng, rd, (0, side, 0), (1, 0, 0), (-18.0, side * 0.22, 0.75), 2.5, 5.1,
                           clear=0.25)
        ext = m.extent()
        if ext:
            u0, u1, s0, s1 = ext
            F.rail(s0 + 0.12, 0.2, 0.07, 'rust2', u0, u1, band='edge')
            F.rail(s1 - 0.12, 0.2, 0.07, 'rust2', u0, u1, band='edge')
            rows(F, u0 + 0.05, u1 - 0.05, s0 + 0.28, s1 - 0.28, 2.1, (1.9, 2.5), (('rust', 0.5), ('rust2', 0.35),
                 ('mach', 0.15)), band='R', min_h=0.8)
            straps_on_seams(F, W, [f'R{k}' for k in range(6)], mat='rust2', w=0.2)
            decorate(F, W, rng, n_xbrace=1, n_boss=1)
        out.append(F)
    log('rudder plates', sum(len(F.PLATES) for F in out))
    return out


def fan_housing(ship, W, rng, log, side):
    """the fan duct's outside (bone Turbine_L / _R): a section chart round the fan axis, courses of plates round the
    duct between its lips, bolt rings on the lips, a junction box and vents"""
    pal, fb = ship.pal, ship.fb
    bone = 'Turbine_L' if side > 0 else 'Turbine_R'
    cy, cz = side * 7.6, 1.4
    vs = np.array(ship.V)
    skin_mask = (fb == bone) & (pal == 2)
    # outer surface only: faces whose normal points away from the axis
    rad = ship.cent[:, 1:] - np.array([cy, cz])
    rn = np.einsum('ij,ij->i', rad, ship.nrm[:, 1:]) / np.maximum(np.linalg.norm(rad, axis=1), 1e-9)
    rr = np.linalg.norm(rad, axis=1)
    skin_mask &= (rn > 0.5) & (rr > 2.9) & (rr < 3.7)        # the duct body (the mount ring, rails, platform: obstacles)
    skin = ship.bvh(skin_mask)
    obst = ship.obst(skin_mask)
    xs = np.arange(-18.95, -15.85, 0.025)
    phis = np.arange(0.0, 360.0, 0.5)
    ch = SecChart(skin, obst, xs, phis, lambda x: (cy, cz), clear=1.0, far=6.0)
    free = ch.free().copy()
    # s from the bottom (phi -90 = 270)
    j0 = float(np.argmin(abs(phis - 270.0)))
    hm = HullMap2(ch, free, anchor_j=np.full(len(xs), j0))
    hit_u = xs[ch.hit.any(1)]
    ulo, uhi = hit_u.min() + 0.25, hit_u.max() - 0.25
    smin, smax = np.nanmin(hm.S), np.nanmax(hm.S)
    F = Filler(hm, W, rng, s_range=(smin - 0.5, smax + 0.5))
    n_rows = max(4, int((smax - smin) / 1.25))
    for k in range(n_rows):
        lo = smin + (smax - smin) * k / n_rows + 0.03; hi = smin + (smax - smin) * (k + 1) / n_rows - 0.03
        F.course(f'H{k}', ulo, uhi, (lo + hi) / 2, lo, hi, (1.0, 1.6), min_h=0.5,
                 mats=(('paint2', 0.35), ('rust', 0.45), ('rust2', 0.2)))
    decorate(F, W, rng, n_vents=2, n_jbox=1, n_markers=1)
    # bolt rings round the duct just inside both ends of the plated length
    nb = 0
    for ub in (ulo - 0.12, uhi + 0.12):
        ss = np.arange(smin + 0.15, smax - 0.15, 0.3)
        ok = F.m.free_pts(np.full(len(ss), ub), ss)
        def bring(k, ub=ub, ss=ss[ok]):
            for s in ss:
                k.bolt(Vector((ub, s, 0.0)), (0, 0, 1), 0.03, 0.022)
        if ok.any() and F.put(bring, tess=None):
            nb += int(ok.sum())
    log(bone, 'lip bolts', nb)
    log(bone, 'housing plates', len(F.PLATES), 'u', round(ulo, 2), round(uhi, 2), 's', round(smin, 2), round(smax, 2))
    return [F]


def build(objs, parts, MATS, finalize, log):
    t = time.time()
    ship = Ship(objs)
    rng = random.Random(7)
    if 'bow' in parts:
        W = ShipKit()
        bow_block(ship, W, rng, log)
        keel_block(ship, W, rng, log)
        finalize(W, 'I2_Hull_Bow', 'Hull')
    if 'gantry' in parts:
        W = ShipKit()
        gantry(ship, W, rng, log)
        finalize(W, 'I2_Hull_Gantry', 'Hull')
    if 'stern' in parts:
        W = ShipKit()
        transom(ship, W, rng, log)
        finalize(W, 'I2_Hull_Transom', 'Hull')
        W = ShipKit()
        rudder(ship, W, rng, log)
        finalize(W, 'I2_Rudder', 'Rudder')
    if 'turbines' in parts:
        for side in (1, -1):
            W = ShipKit()
            fan_housing(ship, W, rng, log, side)
            finalize(W, 'I2_Turbine_' + ('L' if side > 0 else 'R'), 'Turbine_' + ('L' if side > 0 else 'R'))
    log('regions', round(time.time() - t, 1), 's')
