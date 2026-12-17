"""Plate courses on any surface map (HullMap2, PlaneMap): zone 1's course machinery (build_z1b.py) made reusable.
A map gives at(u, s), wrap(bm, tess), free_pts(u, s) and mark_used(poly). Band limits may be numbers or functions of u.
Built plates are recorded with their band and taken out of the map's free mask, so later pieces keep clear."""
import math
import numpy as np
from mathutils import Vector
from ship_kit import ShipKit
from hullmap import clip_poly
import ship_v2 as V2

CLIPS = [(0, 0, 0.14, 0.14), (0.14, 0.14, 0, 0), (0.12, 0, 0.12, 0), (0, 0.12, 0, 0.12), (0.1, 0.1, 0.1, 0.1),
         (0, 0, 0, 0.2), (0, 0, 0.2, 0), (0.16, 0, 0, 0), (0, 0.16, 0, 0)]


def _f(v, u):
    return float(v(u)) if callable(v) else float(v)


class Put:
    """wraps flat pieces with a map and merges them into a shared world kit W"""
    def __init__(self, m, W):
        self.m, self.W = m, W
        self.n_ok = self.n_fail = 0

    def __call__(self, fn, tess=(0.3, 0.25)):
        k = ShipKit()
        fn(k)
        if not k.bm.verts:
            k.bm.free()
            return False
        if self.m.wrap(k.bm, tess):
            self.W.merge(k, __import__('mathutils').Matrix.Identity(4))
            self.n_ok += 1
            return True
        k.bm.free()
        self.n_fail += 1
        return False


class Filler:
    def __init__(self, m, W, rng, s_range=(-12.0, 4.0), ds=0.025, gap=0.06, bolt_sp=0.42, tess=(0.3, 0.25)):
        self.m, self.rng = m, rng
        self.tess = tess
        self.put = Put(m, W)
        self.SS = np.arange(s_range[0], s_range[1], ds)
        self.GAP = gap
        self.bolt_sp = bolt_sp
        self.PLATES = []        # (band, poly, mat)

    # -------------------------------------------------------------- free envelope of a band
    def run_at(self, u, s_ref, lo_lim, hi_lim):
        SS = self.SS
        s_ref, lo_lim, hi_lim = _f(s_ref, u), _f(lo_lim, u), _f(hi_lim, u)
        fr = self.m.free_pts(np.full(len(SS), u), SS)
        fr &= (SS >= lo_lim) & (SS <= hi_lim)
        j = int(np.argmin(abs(SS - s_ref)))
        if not fr[j]:
            cand = [jj for jj in range(max(0, j - 8), min(len(SS), j + 9)) if fr[jj]]
            if not cand:
                return None
            j = min(cand, key=lambda jj: abs(jj - j))
        a = b = j
        while a > 0 and fr[a - 1]:
            a -= 1
        while b < len(SS) - 1 and fr[b + 1]:
            b += 1
        return SS[a], SS[b]

    def envelope(self, u0, u1, s_ref, lo_lim, hi_lim, du=0.05):
        n = max(2, int(math.ceil((u1 - u0) / du)) + 1)
        us = np.linspace(u0, u1, n)
        lo = np.full(n, np.nan); hi = np.full(n, np.nan)
        for k, u in enumerate(us):
            r = self.run_at(u, s_ref, lo_lim, hi_lim)
            if r:
                lo[k], hi[k] = r
        return us, lo, hi

    @staticmethod
    def fit(us, lo, hi, margin=0.035):
        if np.isnan(lo).any():
            return None
        f = (us - us[0]) / (us[-1] - us[0])
        top = hi[0] + (hi[-1] - hi[0]) * f
        top -= max(0.0, float((top - hi).max())) + margin
        bot = lo[0] + (lo[-1] - lo[0]) * f
        bot += max(0.0, float((lo - bot).max())) + margin
        return (bot[0], bot[-1]), (top[0], top[-1])

    def quad(self, u0, u1, s_ref, lo_lim, hi_lim, min_h):
        us, lo, hi = self.envelope(u0, u1, s_ref, lo_lim, hi_lim)
        r = self.fit(us, lo, hi)
        if r is None:
            return None
        (b0, b1), (t0, t1) = r
        if min(t0 - b0, t1 - b1) < min_h:
            return None
        return [(u0, b0), (u1, b1), (u1, t1), (u0, t0)]

    def usable_runs(self, u_lo, u_hi, s_ref, lo_lim, hi_lim, min_h, du=0.05, min_len=0.45):
        us = np.arange(u_lo, u_hi + 1e-9, du)
        ok = []
        for u in us:
            r = self.run_at(u, s_ref, lo_lim, hi_lim)
            ok.append(bool(r) and r[1] - r[0] >= min_h + 0.08)
        runs, j = [], 0
        while j < len(us):
            if ok[j]:
                k = j
                while k + 1 < len(us) and ok[k + 1]:
                    k += 1
                runs.append((us[j] + du / 2 if j else us[j], us[k] - du / 2 if k < len(us) - 1 else us[k]))
                j = k + 1
            else:
                j += 1
        return [(a, b) for a, b in runs if b - a > min_len]

    def split(self, a, b, widths, first=None, cuts=None):
        """seams for a run: random widths (first plate `first` wide), no sliver at the end; or at the given cuts"""
        L = b - a
        if cuts is not None:
            cs = [a] + [c for c in cuts if a + widths[0] * 0.5 < c < b - widths[0] * 0.5] + [b]
            return list(zip(cs[:-1], cs[1:]))
        rng = self.rng
        if L <= widths[1]:
            return [(a, b)]
        cs = [a]
        x = a + (first if first else rng.uniform(*widths))
        while x < b - widths[0] * 0.6:
            cs.append(x)
            x += rng.uniform(*widths)
        cs.append(b)
        if len(cs) > 2 and cs[-1] - cs[-2] < widths[0] * 0.6:
            cs.pop(-2)
        if len(cs) == 2:
            n = max(2, int(round(L / (0.5 * (widths[0] + widths[1])))))
            cs = [a + L * q / n + (rng.uniform(-0.1, 0.1) if 0 < q < n else 0) for q in range(n + 1)]
        return list(zip(cs[:-1], cs[1:]))

    # -------------------------------------------------------------- pieces
    def build_plate(self, band, poly, mat, thick=0.06, bolts=True, clips=None, border=0.10):
        cl = clips if clips is not None else self.rng.choice(CLIPS)
        pp = clip_poly(poly, cl)
        ok = self.put(lambda k: V2.plate_flat(k, pp, thick, mat, border=border), tess=self.tess)
        if ok and bolts:
            self.put(lambda k: V2.edge_bolts(k, pp, thick, inset=0.07, spacing=self.bolt_sp, r=0.028), tess=None)
        if ok:
            self.PLATES.append((band, pp, mat))
            self.m.mark_used(pp, pad=self.GAP * 0.5)
        return ok

    def pick_mat(self, mats):
        r = self.rng.random(); acc = 0.0
        for m, p in mats:
            acc += p
            if r < acc:
                return m
        return mats[-1][0]

    def course(self, band, u_lo, u_hi, s_ref, lo_lim, hi_lim, widths, min_h=0.35,
               mats=(('paint', 0.8), ('rust', 0.2)), first=None, fixed=(), thick=0.06, cuts=None, bolts=True):
        """fill a band with plates; fixed = [(ua, ub, builder)] intervals built by their own builder"""
        seams = []
        GAP = self.GAP
        for (ra, rb) in self.usable_runs(u_lo, u_hi, s_ref, lo_lim, hi_lim, min_h):
            parts, cur = [], ra
            for (fa, fbb, fn) in sorted(fixed, key=lambda t: t[0]):
                if fbb <= ra or fa >= rb:
                    continue
                if fa - GAP / 2 - cur > 0.45:
                    parts.append((cur, fa - GAP / 2))
                q = self.quad(max(fa, ra), min(fbb, rb), s_ref, lo_lim, hi_lim, min_h)
                if q:
                    fn(q)
                    seams += [fa, fbb]
                cur = fbb + GAP / 2
            if rb - cur > 0.45:
                parts.append((cur, rb))
            for (pa, pb) in parts:
                for (a, b) in self.split(pa, pb, widths, first, cuts):
                    a2, b2 = a + (GAP / 2 if a > pa else 0), b - (GAP / 2 if b < pb else 0)
                    q = self.quad(a2, b2, s_ref, lo_lim, hi_lim, min_h)
                    if q is None:
                        # the envelope narrows somewhere along it: try two halves
                        if cuts is None and b2 - a2 > widths[0] * 1.4:
                            m = (a2 + b2) / 2
                            for (c, d) in ((a2, m - GAP / 2), (m + GAP / 2, b2)):
                                q2 = self.quad(c, d, s_ref, lo_lim, hi_lim, min_h)
                                if q2 is not None and self.build_plate(band, q2, self.pick_mat(mats), thick=thick,
                                                                       bolts=bolts):
                                    seams.append(d if d < b2 else b)
                        continue
                    if self.build_plate(band, q, self.pick_mat(mats), thick=thick, bolts=bolts):
                        if b < pb:
                            seams.append(b)
        return seams

    def rail(self, s_c, h_w, thick, mat, u_lo, u_hi, bolt_sp=0.36, min_len=0.6, seg=(1.6, 2.2), band='rail'):
        """raised strip with a bolt row along s_c (number or function of u), built in segments with 8 mm joints, split
        where the skin is not free"""
        us = np.arange(u_lo, u_hi + 1e-9, 0.05)
        ok = [bool(self.m.free_pts(np.full(5, u), np.linspace(_f(s_c, u) - h_w / 2, _f(s_c, u) + h_w / 2, 5)).all())
              for u in us]
        runs, j = [], 0
        while j < len(us):
            if ok[j]:
                k = j
                while k + 1 < len(us) and ok[k + 1]:
                    k += 1
                if us[k] - us[j] > min_len:
                    runs.append((us[j] + 0.05, us[k] - 0.05))
                j = k + 1
            else:
                j += 1
        for (a, b) in runs:
            n = max(1, int(round((b - a) / (0.5 * (seg[0] + seg[1])))))
            cs = np.linspace(a, b, n + 1)
            for q in range(n):
                ua, ub = cs[q] + (0.004 if q else 0), cs[q + 1] - (0.004 if q < n - 1 else 0)
                quad = [(ua, _f(s_c, ua) - h_w / 2), (ub, _f(s_c, ub) - h_w / 2), (ub, _f(s_c, ub) + h_w / 2),
                        (ua, _f(s_c, ua) + h_w / 2)]
                cl = (0.06 if q == 0 else 0, 0.06 if q == n - 1 else 0, 0.06 if q == n - 1 else 0, 0.06 if q == 0 else 0)
                pp = clip_poly(quad, cl)
                if self.put(lambda k: V2.plate_flat(k, pp, thick, mat, chamfer=0.02, groove=False, bevel=0.008),
                            tess=self.tess):
                    self.PLATES.append((band, pp, mat))
                self.m.mark_used(pp, pad=0.03)

                def bb(k, ua=ua, ub=ub):
                    nb = max(1, int((ub - ua - 0.2) / bolt_sp))
                    for t in range(nb + 1):
                        u = ua + 0.1 + (ub - ua - 0.2) * t / max(nb, 1)
                        k.bolt(Vector((u, _f(s_c, u), thick)), (0, 0, 1), 0.028, 0.02)
                self.put(bb, tess=None)
        return runs

    def strap(self, u, s0, s1, w=0.17, thick=0.085, mat='paint2', bolt_sp=0.26):
        poly = clip_poly([(u - w / 2, s0), (u + w / 2, s0), (u + w / 2, s1), (u - w / 2, s1)], (0.04, 0.04, 0.04, 0.04))
        if not self.put(lambda k: V2.plate_flat(k, poly, thick, mat, chamfer=0.018, groove=False, bevel=0.007),
                        tess=self.tess):
            return False

        def bb(k):
            n = max(1, int((s1 - s0 - 0.12) / bolt_sp))
            for q in range(n + 1):
                ss = s0 + 0.06 + (s1 - s0 - 0.12) * q / max(n, 1)
                for du in (-0.045, 0.045):
                    k.bolt(Vector((u + du, ss, thick)), (0, 0, 1), 0.022, 0.016)
        self.put(bb, tess=None)
        return True

    # -------------------------------------------------------------- queries on built plates
    def course_extent(self, band, u):
        best = None
        for (b, pp, m) in self.PLATES:
            if b != band:
                continue
            arr = np.asarray(pp)
            if arr[:, 0].min() - 0.1 <= u <= arr[:, 0].max() + 0.1:
                lo, hi = arr[:, 1].min(), arr[:, 1].max()
                best = (lo, hi) if best is None else (min(best[0], lo), max(best[1], hi))
        return best

    def feature_on(self, band, u0, u1):
        for (b, pp, m) in self.PLATES:
            arr = np.asarray(pp)
            if b == band and arr[:, 0].min() < u0 and arr[:, 0].max() > u1:
                return arr
        return None

    def plate_near(self, band, u, min_w=1.1, used=()):
        best = None
        for (b, pp, m) in self.PLATES:
            arr = np.asarray(pp)
            if b != band or arr[:, 0].max() - arr[:, 0].min() < min_w:
                continue
            c = (arr[:, 0].min() + arr[:, 0].max()) / 2
            if any(abs(c - x) < 0.05 for x in used):
                continue
            d = abs(c - u)
            if best is None or d < best[0]:
                best = (d, arr)
        return None if best is None else best[1]




# ---------------------------------------------------------------------------------------------- rectangle packer
def largest_rect(free, max_h):
    """largest all-free axis rectangle (columns i along u, rows j along s) no taller than max_h rows:
    returns (area, i0, i1, j0, j1) inclusive, or None"""
    nu, ns = free.shape
    heights = np.zeros(nu, int)
    best = None
    for j in range(ns):
        col = free[:, j]
        heights = np.where(col, heights + 1, 0)
        h = np.minimum(heights, max_h)
        stack = []
        for i in range(nu + 1):
            hi = h[i] if i < nu else 0
            start = i
            while stack and stack[-1][1] >= hi:
                si, sh = stack.pop()
                area = sh * (i - si)
                if sh > 0 and (best is None or area > best[0]):
                    best = (area, si, i - 1, j - sh + 1, j)
                start = si
            stack.append((start, hi))
    return best


def pack(F, widths=(1.3, 2.0), max_h=1.5, min_w=0.6, min_h=0.45, mats=(('rust', 1.0),), band='P', max_plates=60,
         thick=0.06):
    """fill a ProjMap filler's free mask with plates: take the largest free rectangle (no taller than max_h), cut it
    into plates along u, place them, repeat until nothing of min_w x min_h is left"""
    m = F.m
    st = m.step
    n = 0
    while n < max_plates:
        r = largest_rect(m.free_mask, max(2, int(max_h / st)))
        if r is None:
            break
        area, i0, i1, j0, j1 = r
        w = (i1 - i0 + 1) * st; h = (j1 - j0 + 1) * st
        if w < min_w or h < min_h:
            # try the tallest-limited search failing on width: take it out and look again
            if w * h < min_w * min_h:
                break
            m.free_mask[i0:i1 + 1, j0:j1 + 1] = False
            continue
        u0, u1 = m.us[i0] + st * 0.5, m.us[i1] - st * 0.5
        s0, s1 = m.ss[j0] + st * 0.5, m.ss[j1] - st * 0.5
        segs = F.split(u0, u1, widths) if u1 - u0 > widths[1] else [(u0, u1)]
        placed = False
        for k, (a, b) in enumerate(segs):
            a2 = a + (F.GAP / 2 if k else 0); b2 = b - (F.GAP / 2 if k < len(segs) - 1 else 0)
            if b2 - a2 < min_w * 0.8:
                continue
            q = [(a2, s0), (b2, s0), (b2, s1), (a2, s1)]
            if F.build_plate(band, q, F.pick_mat(mats), thick=thick):
                n += 1; placed = True
        m.free_mask[i0:i1 + 1, j0:j1 + 1] = False
        if not placed:
            continue
    return n
