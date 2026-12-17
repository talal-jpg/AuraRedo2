"""Iteration 2: one side of the hull (flank and belly half) in the jetpack kit, zone 1's language carried over the
whole length (transom to the forward pod pocket) and down to the keel.
Flank map (zone 1's): s anchored at the chart line phi 15, s = 0 at phi 0 on x -1. Guide lines from the chart:
G1 = the lower strake's lower edge, G2 = just above the belly tab row (phi -44), G3 = just below it (phi -67).
  band A    upper wall above the strake: portholes on picture plates (port only, zone 1's), plates elsewhere
  band B    the narrow slope just above the strake: rust / ochre plates, vents, marker lights
  C1 / C2   the lower flank, G1 .. G2, split by a bolted belt rail; butt straps on the seams, bosses at the rail
Belly map: s measured from the keel centre line up. Keel strip (built from the port side), three courses with seams on
shared stations (the same on both sides), straps over every seam from the keel to the tab row, bosses on the keel."""
import math, time
import numpy as np
from mathutils import Vector
import charts as CH
from hullmap2 import HullMap2, keel_anchor
from filler import Filler
import ship_v2 as V2


def smooth(v, k=9):
    v = np.asarray(v, float).copy()
    ok = ~np.isnan(v)
    if ok.sum() < 2:
        return v
    idx = np.arange(len(v))
    v = np.interp(idx, idx[ok], v[ok])
    pad = np.pad(v, k, mode='edge')
    med = np.array([np.median(pad[i:i + 2 * k + 1]) for i in range(len(v))])
    pad = np.pad(med, k, mode='edge')
    return np.convolve(pad, np.ones(2 * k + 1) / (2 * k + 1), mode='valid')


def strake_line(ch, hm, phi_rng=(-17.0, 0.0)):
    """s of the lower strake's lower edge per station"""
    js = np.nonzero((ch.phd <= phi_rng[1]) & (ch.phd >= phi_rng[0]))[0]
    jw = np.nonzero((ch.phd <= 0.0) & (ch.phd >= -20.0))[0]
    out = np.full(len(ch.xs), np.nan)
    for i in range(len(ch.xs)):
        if ch.hit[i, jw].mean() < 0.85:          # a pod pocket: no strake here, bridge it from the neighbours
            continue
        c = ch.hit[i, js] & ch.cov[i, js]
        if c.any():
            j = js[np.nonzero(c)[0].max()]
            out[i] = hm.S[i, min(j + 1, len(ch.phd) - 1)]
    return smooth(out)


class Side:
    def __init__(self, objs, side, W, rng, log=print):
        self.side, self.W, self.rng, self.log = side, W, rng, log
        ch = CH.chart(objs, side)
        self.ch = ch
        self.free = ch.free().copy()
        self.hm = HullMap2(ch, self.free)
        self.ka = keel_anchor(ch, side)
        self.bm = HullMap2(ch, self.free, anchor_j=self.ka)
        self.F = Filler(self.hm, W, rng)
        self.B = Filler(self.bm, W, rng, s_range=(-1.0, 8.0), tess=(0.45, 0.35))
        xs = ch.xs
        self.g1 = strake_line(ch, self.hm)
        self.G1 = lambda u: float(np.interp(u, xs, self.g1))
        self.G2 = self.hm.u_line(-44.0)
        self.G3b = self.bm.u_line(-67.0)              # in belly s
        self.xs = xs

    # ------------------------------------------------------------------ flank
    def flank(self, U_AFT=-16.0, U_FWD=6.9, port_u=(), feats=None):
        F, G1, G2, rng = self.F, self.G1, self.G2, self.rng
        t0 = time.time()
        # band A: upper wall; picture plates with portholes at port_u
        def porthole_plate(q):
            (u0, b0), (u1, b1), (_, t1), (_, t0_) = q
            F.build_plate('A', q, 'paint2', clips=(0.16, 0.16, 0.16, 0.16), bolts=False)
            uc = (u0 + u1) / 2
            sc = (min(t0_, t1) + max(b0, b1)) / 2
            hgt = min(t0_, t1) - max(b0, b1)
            r = min(0.30, hgt / 2 / 1.45 - 0.04)
            F.put(lambda k: V2.porthole_flat(k, uc, sc, 0.06, r=r), tess=None)

            def cb(k):
                hu, hs = (u1 - u0) / 2, hgt / 2
                for du in (-1, 1):
                    for ds in (-1, 1):
                        k.bolt(Vector((uc + du * (hu - 0.27), sc + ds * (hs - 0.08), 0.06)), (0, 0, 1), 0.026, 0.018)
                        k.bolt(Vector((uc + du * (hu - 0.08), sc + ds * (hs - 0.27), 0.06)), (0, 0, 1), 0.026, 0.018)
            F.put(cb, tess=None)
        fixedA = [(u - 0.58, u + 0.58, porthole_plate) for u in port_u]
        A_ref = lambda u: G1(u) + 2.6
        F.course('A', U_AFT, U_FWD, A_ref, lambda u: G1(u) + 1.5, lambda u: G1(u) + 3.6, (1.05, 1.5), min_h=0.55,
                 fixed=fixedA, mats=(('paint', 0.75), ('rust', 0.25)))
        # what A left (narrow strips between the climbing pipes aft, short runs): narrow plates
        for ref in (3.2, 2.0):
            F.course('A2', U_AFT, U_FWD, lambda u, r=ref: G1(u) + r, lambda u: G1(u) + 1.3, lambda u: G1(u) + 3.8,
                     (0.9, 1.3), min_h=0.36, mats=(('paint', 0.7), ('rust', 0.3)))
        nA = len(F.PLATES)
        # band B: just above the strake
        seamsB = F.course('B', U_AFT, U_FWD, lambda u: G1(u) + 1.0, lambda u: G1(u) + 0.02, lambda u: G1(u) + 1.87,
                          (1.0, 1.6), min_h=0.28, mats=(('rust', 0.7), ('paint2', 0.3)), first=0.9)
        nB = len(F.PLATES)
        # lower flank: C1, rail, C2 between G1 and G2
        frac = 0.56
        RAIL_H = 0.20
        g2 = np.array([float(G2(x)) for x in self.xs])
        rail_line = smooth(self.g1 - frac * (self.g1 - g2), k=30)
        S_RAIL = lambda u: float(np.interp(u, self.xs, rail_line))
        rail_runs = F.rail(S_RAIL, RAIL_H, 0.085, 'paint2', U_AFT, U_FWD)
        seamsC1 = F.course('C1', U_AFT, U_FWD, lambda u: (G1(u) + S_RAIL(u)) / 2, lambda u: S_RAIL(u) + RAIL_H / 2 + 0.04,
                           lambda u: G1(u) - 0.04, (1.7, 2.4), min_h=0.5, first=1.2, mats=(('paint', 0.8), ('rust', 0.2)))
        seamsC2 = F.course('C2', U_AFT, U_FWD, lambda u: (S_RAIL(u) + G2(u)) / 2, G2,
                           lambda u: S_RAIL(u) - RAIL_H / 2 - 0.04, (1.7, 2.4), min_h=0.5, first=2.2,
                           mats=(('paint', 0.85), ('rust', 0.15)))
        G3 = self.hm.u_line(-67.0)
        nC = len(F.PLATES)
        F.course('T', U_AFT, U_FWD, lambda u: (G2(u) + G3(u)) / 2, lambda u: G3(u) + 0.02, lambda u: G2(u) - 0.05,
                 (0.7, 1.4), min_h=0.5, mats=(('paint', 0.6), ('paint2', 0.4)))
        self.log(f'  tab row plates {len(F.PLATES) - nC}')
        self.log(f'side {self.side} flank plates A {nA} B {nB - nA} C {len(F.PLATES) - nB} rail runs {len(rail_runs)} '
                 f'{time.time() - t0:.1f}s')
        # butt straps over the C seams, bosses where they meet the rail
        nstrap = 0
        for band, seams in (('C1', seamsC1), ('C2', seamsC2)):
            for u in seams:
                ext = F.course_extent(band, u)
                if not ext:
                    continue
                s0, s1 = ext[0] + 0.03, ext[1] - 0.03
                if band == 'C1':
                    s0 = S_RAIL(u) + RAIL_H / 2 - 0.02
                else:
                    s1 = S_RAIL(u) - RAIL_H / 2 + 0.02
                if s1 - s0 > 0.4 and F.strap(u, s0, s1):
                    nstrap += 1
                    if any(a + 0.2 < u < b - 0.2 for a, b in rail_runs):
                        F.put(lambda k: V2.boss(k, u, S_RAIL(u), 0.085, R=0.2, mat='paint2', rot=rng.uniform(0, 1)),
                              tess=None)
        self.S_RAIL, self.seamsB, self.rail_runs = S_RAIL, seamsB, rail_runs
        self.log(f'  straps {nstrap}')
        return F

    # ------------------------------------------------------------------ belly
    def belly(self, cuts, U_AFT=-15.9, U_FWD=4.7, keel=True):
        B, rng = self.B, self.rng
        top = lambda u: float(self.G3b(u))
        n_c = 3
        KH = 0.13
        lo0 = KH + 0.05
        def lims(k):
            lo = lambda u: lo0 + (top(u) - lo0) * k / n_c + (0.03 if k else 0.0)
            hi = lambda u: lo0 + (top(u) - lo0) * (k + 1) / n_c - (0.03 if k < n_c - 1 else 0.0)
            return lo, hi
        if keel:
            B.rail(0.0, 2 * KH, 0.10, 'paint2', U_AFT, U_FWD, bolt_sp=0.34, seg=(2.0, 2.6), band='keel')
        for k in range(n_c):
            lo, hi = lims(k)
            B.course(f'D{k}', U_AFT, U_FWD, lambda u, lo=lo, hi=hi: (lo(u) + hi(u)) / 2, lo, hi, (1.6, 2.6), min_h=0.45,
                     cuts=cuts, mats=(('paint', 0.82), ('rust', 0.18)))
        # straps over the shared seams, keel to the top course
        nst = 0
        for u in cuts:
            ext = None
            for k in range(n_c):
                e = B.course_extent(f'D{k}', u)
                if e:
                    ext = e if ext is None else (min(ext[0], e[0]), max(ext[1], e[1]))
            if not ext:
                continue
            s0, s1 = KH - 0.02, ext[1] - 0.03
            if s1 - s0 > 0.5 and B.strap(u, s0, s1, w=0.19):
                nst += 1
        self.log(f'side {self.side} belly plates {len(B.PLATES)} straps {nst}')
        return B

    # ------------------------------------------------------------------ features on the built plates
    def features(self, P):
        """P: dict of feature lists. Keys: hatch [(band, u)], xbrace [(band, u)], ventbank [(band, u0, u1)],
        jbox [(band, u, hose_dir)], finbank [(band, u)], keel_lights [u], b_vents (bool)"""
        F, B, rng, side = self.F, self.B, self.rng, self.side
        used = []
        def filler_of(band):
            return B if band.startswith('D') else F
        for (band, u) in P.get('hatch', ()):
            X = filler_of(band)
            arr = X.plate_near(band, u, 1.25, used)
            if arr is None:
                continue
            pu0, pu1 = arr[:, 0].min(), arr[:, 0].max(); ps0, ps1 = arr[:, 1].min(), arr[:, 1].max()
            hw = min(1.0, pu1 - pu0 - 0.36); uc = (pu0 + pu1) / 2
            hs1 = ps1 - 0.16; hs0 = max(ps0 + 0.16, hs1 - 1.1)
            X.put(lambda k: V2.hatch_flat(k, uc - hw / 2, hs0, uc + hw / 2, hs1, 0.06, mat='rust'))
            used.append(uc)
        for (band, u) in P.get('xbrace', ()):
            X = filler_of(band)
            arr = X.plate_near(band, u, 1.4, used)
            if arr is None:
                continue
            pu0, pu1 = arr[:, 0].min(), arr[:, 0].max(); ps0, ps1 = arr[:, 1].min(), arr[:, 1].max()
            uc, sc = (pu0 + pu1) / 2, (ps0 + ps1) / 2
            bw, bh = min(1.45, pu1 - pu0 - 0.4), min(0.95, ps1 - ps0 - 0.3)
            if bw > 0.7 and bh > 0.45:
                X.put(lambda k: V2.xbrace_bay(k, uc - bw / 2, sc - bh / 2, uc + bw / 2, sc + bh / 2, 0.06))
                used.append(uc)
        for (band, u0, u1) in P.get('ventbank', ()):
            X = filler_of(band)
            arr = X.plate_near(band, (u0 + u1) / 2, (u1 - u0) + 0.3, used)
            if arr is None:
                continue
            pu0, pu1 = arr[:, 0].min(), arr[:, 0].max()
            sc = (arr[:, 1].min() + arr[:, 1].max()) / 2
            hgt = min(0.55, arr[:, 1].max() - arr[:, 1].min() - 0.3)
            n = max(2, min(4, int((pu1 - pu0 - 0.3) / 0.43)))
            ua = (pu0 + pu1) / 2 - (n - 1) * 0.43 / 2
            for q in range(n):
                X.put(lambda k, uu=ua + q * 0.43: V2.vent(k, uu, sc, 0.06, 0.32, hgt, 6), tess=None)
            used.append((pu0 + pu1) / 2)
        for (band, u) in P.get('finbank', ()):
            X = filler_of(band)
            arr = X.plate_near(band, u, 1.3, used)
            if arr is None:
                continue
            pu0, pu1 = arr[:, 0].min(), arr[:, 0].max(); ps0, ps1 = arr[:, 1].min(), arr[:, 1].max()
            uc, sc = (pu0 + pu1) / 2, (ps0 + ps1) / 2
            w, h = min(1.3, pu1 - pu0 - 0.35), min(0.8, ps1 - ps0 - 0.3)
            if w > 0.6 and h > 0.4:
                X.put(lambda k: fin_bank(k, uc - w / 2, sc - h / 2, uc + w / 2, sc + h / 2, 0.06), tess=(0.3, 0.25))
                used.append(uc)
        for (band, u, hose) in P.get('jbox', ()):
            X = filler_of(band)
            arr = X.plate_near(band, u, 1.0, used)
            if arr is None:
                continue
            uc = (arr[:, 0].min() + arr[:, 0].max()) / 2
            sjb = (arr[:, 1].min() + arr[:, 1].max()) / 2 + 0.1
            X.put(lambda k: V2.junction_box(k, uc, sjb, 0.06), tess=None)
            used.append(uc)
            if hose:
                d = hose
                pts = [(uc + d * 0.18, sjb - 0.24, 0.10), (uc + d * 0.6, sjb - 0.36, 0.13), (uc + d * 1.4, sjb - 0.42, 0.14),
                       (uc + d * 2.2, sjb - 0.38, 0.14), (uc + d * 2.85, sjb - 0.26, 0.12)]
                Pp, Nn = X.m.at([p[0] for p in pts], [p[1] for p in pts])
                if not np.isnan(Pp).any():
                    world = [Vector(Pp[k] + Nn[k] * pts[k][2]) for k in range(len(pts))]
                    self.W.hose(world, 0.05, 'dark', ferrule='brass', ribs=0.12)
                    for k2 in (1, 3):
                        ax = (world[k2 + 1] - world[k2 - 1]).normalized()
                        self.W.clamp_band(world[k2], ax, 0.05, Vector(Nn[k2]))
        if P.get('b_vents', True):
            for i, (b, pp, m) in enumerate(F.PLATES):
                if b != 'B':
                    continue
                arr = np.asarray(pp)
                w = arr[:, 0].max() - arr[:, 0].min(); hgt = arr[:, 1].max() - arr[:, 1].min()
                if w > 1.0 and i % 2 == 0:
                    uc = (arr[:, 0].min() + arr[:, 0].max()) / 2; sc = (arr[:, 1].min() + arr[:, 1].max()) / 2
                    F.put(lambda k: V2.vent(k, uc, sc, 0.06, min(0.6, w * 0.4), max(0.18, hgt - 0.3), 5), tess=None)
            for u in self.seamsB[1::3]:
                ext = F.course_extent('B', u)
                if ext:
                    F.put(lambda k: V2.marker(k, u, (ext[0] + ext[1]) / 2, 0.0, r=0.07), tess=None)
        for u in P.get('keel_lights', ()):
            B.put(lambda k: V2.marker(k, u, 0.0, 0.10, r=0.08), tess=None)
        for u in P.get('keel_bosses', ()):
            B.put(lambda k: V2.boss(k, u, 0.0, 0.10, R=0.2, mat='paint2', rot=rng.uniform(0, 1)), tess=None)


def fin_bank(k, u0, s0, u1, s1, h):
    """the jetpack engine's heat-sink fins laid flat: a dark base, a row of steel fins across it, two tie bars,
    corner bolts"""
    from mathutils import Matrix
    from hullmap import clip_poly
    poly = clip_poly([(u0, s0), (u1, s0), (u1, s1), (u0, s1)], (0.05, 0.05, 0.05, 0.05))
    k.add(V2._raised(poly, h, 0.03, chamfer=0.0), 'dark', None)
    n = max(5, int((u1 - u0 - 0.12) / 0.075))
    fh, ft = 0.16, 0.022
    for q in range(n):
        uu = u0 + 0.06 + (u1 - u0 - 0.12) * q / (n - 1)
        k.box((ft, s1 - s0 - 0.12, fh), 'metal', Matrix.Translation((uu, (s0 + s1) / 2, h + 0.03 + fh / 2)), bevel=0.004)
    for ss in (s0 + 0.16, s1 - 0.16):
        k.cyl((u0 + 0.03, ss, h + 0.03 + fh * 0.6), (u1 - 0.03, ss, h + 0.03 + fh * 0.6), 0.018, 'dark', seg=8)
    for (cu, cs) in ((u0 + 0.05, s0 + 0.05), (u1 - 0.05, s0 + 0.05), (u1 - 0.05, s1 - 0.05), (u0 + 0.05, s1 - 0.05)):
        k.bolt(Vector((cu, cs, h + 0.03)), (0, 0, 1), 0.024, 0.017)
