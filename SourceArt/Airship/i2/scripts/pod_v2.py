"""Iteration 2: jetpack-kit detail for a thruster pod (the jetpack engine's language at pod scale).
Pod frame: origin POD_T0, local x = outboard (e1), y = e2 (bow for port pods), z = the pod axis, pointing down
(h). Pieces on the pod body go to kit KP (bone Thruster_<pod>), pieces on the nozzle to KN (Thruster_<pod>_Nozzle).
  fin stack     heat-sink fins + tie ribs round the free sectors of the lower drum (jetpack engine fins)
  band bolts    hex bolts round Talal's drum bands where nothing covers them
  drum vents    louvres between the bands on the free side
  box vents     louvres on the side boxes' big faces
  nozzle        actuator pistons outside the nozzle, glowing exhaust core with stator vanes inside"""
import math
import numpy as np
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from kit import Kit, frame, look, TAU
import ship_scene as S


def pod_frame(pod):
    T0 = Vector(S.POD_T0[pod]); A = Vector(S.POD_AXIS).normalized()
    side = 1.0 if pod.endswith('L') else -1.0
    e1 = Vector((0, side, 0)); e1 = (e1 - A * e1.dot(A)).normalized()
    e2 = A.cross(e1)
    M = Matrix((e1, e2, A)).transposed().to_4x4()
    M.translation = T0
    return M


class Pod:
    def __init__(self, sm, pod='FL'):
        self.pod = pod
        self.M = pod_frame(pod)
        self.Mi = self.M.inverted()
        me = sm.data
        fb = S.face_bone(sm)
        pal = S.face_palette(me)
        vs = np.zeros(len(me.vertices) * 3); me.vertices.foreach_get('co', vs); vs = vs.reshape(-1, 3)
        # pod-local vertices
        R = np.array(self.Mi.to_3x3()); t = np.array(self.Mi.translation)
        loc = vs @ R.T + t
        self.loc = loc
        polys, drum, nozzle = [], [], []
        name = 'Thruster_' + pod
        for i, p in enumerate(me.polygons):
            b = fb[i]
            if not b.startswith(name):
                continue
            pv = list(p.vertices)
            c = loc[pv].mean(0)
            r = math.hypot(c[0], c[1])
            if b == name and pal[i] in (5, 6) and r < 1.99:
                drum.append(pv)
            elif b == name:
                polys.append(pv)
            else:
                nozzle.append(pv)
        V = [Vector(v) for v in loc]
        self.obst = BVHTree.FromPolygons(V, polys)        # flaps, boxes, pipes, bolts, skirt (no drum, no nozzle)
        self.G = self._occ_grid(loc, polys)
        self.drum = BVHTree.FromPolygons(V, drum)
        self.noz = BVHTree.FromPolygons(V, nozzle)
        self.allb = BVHTree.FromPolygons(V, polys + drum + nozzle)
        self.pal, self.fb = pal, fb
        self.sm = sm
        # drum bands: dark faces just outside the drum radius, clustered by h
        hs = []
        for pv in drum:
            c = loc[pv].mean(0)
            if 1.89 < math.hypot(c[0], c[1]) < 1.99:
                hs.append(c[2])
        hs = np.sort(np.array(hs))
        bands, cur = [], [hs[0]] if len(hs) else []
        for h in hs[1:]:
            if h - cur[0] < 0.13:
                cur.append(h)
            else:
                bands.append(float(np.mean(cur))); cur = [h]
        if cur:
            bands.append(float(np.mean(cur)))
        self.bands = bands
        self.r_drum = 1.85

    @staticmethod
    def _islands(loc, polys):
        """cylindrical bounding boxes (theta0, span, h0, h1, rmin) of the obstacle parts (connected pieces)"""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        vids = sorted(set(v for pv in polys for v in pv))
        idx = {v: k for k, v in enumerate(vids)}
        rows, cols = [], []
        for pv in polys:
            for a, b in zip(pv, pv[1:] + pv[:1]):
                rows.append(idx[a]); cols.append(idx[b])
        n = len(vids)
        g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
        nc, lab = connected_components(g, directed=False)
        P = loc[vids]
        th = np.arctan2(P[:, 1], P[:, 0]); r = np.hypot(P[:, 0], P[:, 1]); h = P[:, 2]
        out = []
        for c in range(nc):
            m = lab == c
            t = np.sort(th[m])
            gaps = np.diff(np.concatenate([t, [t[0] + TAU]]))
            k = int(np.argmax(gaps))
            t0 = t[(k + 1) % len(t)]
            span = TAU - gaps[k]
            out.append((float(t0), float(span), float(h[m].min()), float(h[m].max()), float(r[m].min())))
        return out

    DTH, DH, H0 = math.radians(2.0), 0.04, -2.5

    def _occ_grid(self, loc, polys):
        """innermost radius of any obstacle surface per (theta, h) cell, from points sampled every ~3 cm"""
        nth = int(round(TAU / self.DTH)); nh = int(6.5 / self.DH)
        G = np.full((nth, nh), 9.0)
        for pv in polys:
            P = loc[pv]
            for k in range(1, len(pv) - 1):
                a, b, c = P[0], P[k], P[k + 1]
                L = max(np.linalg.norm(b - a), np.linalg.norm(c - a), np.linalg.norm(c - b))
                n = int(L / 0.03) + 1
                ii, jj = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
                m = (ii + jj) <= n
                ii, jj = ii[m] / n, jj[m] / n
                pts = a + np.outer(ii, b - a) + np.outer(jj, c - a)
                th = np.arctan2(pts[:, 1], pts[:, 0]) % TAU
                r = np.hypot(pts[:, 0], pts[:, 1])
                ti = (th / self.DTH).astype(int) % nth
                hi = np.clip(((pts[:, 2] - self.H0) / self.DH).astype(int), 0, nh - 1)
                np.minimum.at(G, (ti, hi), r)
        return G

    def r_hit(self, th, h, r0=1.80, r1=3.4):
        """innermost obstacle radius in the (theta, h) cell (and its neighbours); r1 when clear"""
        nth, nh = self.G.shape
        ti = int((th % TAU) / self.DTH) % nth
        hi = int(np.clip((h - self.H0) / self.DH, 0, nh - 1))
        blk = self.G[[(ti - 1) % nth, ti, (ti + 1) % nth]][:, max(0, hi - 1):hi + 2]
        return float(min(r1, blk.min()))

    def free_sectors(self, h0, h1, rmax, step_deg=2.0, min_deg=16.0):
        ths = np.radians(np.arange(0, 360, step_deg))
        hs = np.linspace(h0, h1, 6)
        ok = np.array([all(self.r_hit(t, h) > rmax for h in hs) for t in ths])
        if ok.all():
            return [(0.0, TAU)]
        # rotate so the list starts at a blocked sample
        k0 = int(np.argmin(ok))
        out, j, n = [], 0, len(ths)
        while j < n:
            k = (k0 + j) % n
            if ok[k]:
                a = j
                while j + 1 < n and ok[(k0 + j + 1) % n]:
                    j += 1
                t0 = ths[(k0 + a) % n]; span = (j - a) * math.radians(step_deg)
                if math.degrees(span) >= min_deg:
                    out.append((t0 + math.radians(step_deg) * 0.5, t0 + span - math.radians(step_deg) * 0.5))
            j += 1
        return out

    # ------------------------------------------------------------------ pieces (pod-local, then M)
    def fins(self, KP, h0, h1, n=4, r_in=1.84, r_out=2.08, thick=0.024):
        secs = self.free_sectors(h0 - 0.03, h1 + 0.03, r_out + 0.07)
        for (a0, a1) in secs:
            seg = max(4, int(math.degrees(a1 - a0) / 4))
            for q in range(n):
                h = h0 + (h1 - h0) * q / (n - 1)
                prof = [(r_in, h - thick / 2), (r_out - 0.01, h - thick / 2 + 0.004), (r_out, h),
                        (r_out - 0.01, h + thick / 2 - 0.004), (r_in, h + thick / 2)]
                KP.add(Kit.sector_bm(prof, a0, a1, seg), 'metal', self.M, bevel=0.0)
            # tie ribs through the fins
            nr = max(2, int(math.degrees(a1 - a0) / 24) + 1)
            for q in range(nr):
                a = a0 + math.radians(3) + (a1 - a0 - math.radians(6)) * q / (nr - 1)
                Mb = self.M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation(((r_in + r_out) / 2 + 0.03, 0,
                                                                                 (h0 + h1) / 2))
                KP.box((r_out - r_in + 0.02, 0.05, h1 - h0 + 0.12), 'dark', Mb, bevel=0.008)
        return secs

    def band_bolts(self, KP, every_deg=12.0, r=0.032):
        n = 0
        for h in self.bands:
            for a in np.radians(np.arange(0, 360, every_deg)):
                if self.r_hit(a, h) < 2.15:
                    continue
                d = Vector((math.cos(a), math.sin(a), 0.0))
                # find the band's outer surface along the radial ray (from outside, inward)
                o = Vector((0, 0, h)) + d * 2.4
                loc, nn, i, dist = self.drum.ray_cast(o, -d, 0.7)
                if loc is None:
                    continue
                p = self.M @ loc
                nw = (self.M.to_3x3() @ d).normalized()
                KP.bolt(p, nw, r, r * 0.7, 'metal', seg=6)
                n += 1
        return n

    def drum_vents(self, KP, h_mid, a_mid, w=0.5, hgt=0.36, n=5):
        """louvre on the drum surface (flat, tangent) at angle a_mid, height h_mid"""
        d = Vector((math.cos(a_mid), math.sin(a_mid), 0.0))
        tang = Vector((-math.sin(a_mid), math.cos(a_mid), 0.0))
        c = Vector((0, 0, h_mid)) + d * (self.r_drum + 0.012)
        # local frame: Z out of the drum, X round it, Y up the pod (-axis)
        Ml = Matrix((tang, Vector((0, 0, -1)), d)).transposed().to_4x4(); Ml.translation = c
        Mw = self.M @ Ml
        KP.box((w + 0.12, hgt + 0.12, 0.05), 'paint2', Mw @ Matrix.Translation((0, 0, 0.0)), bevel=0.012)
        sc = 10.0
        Mv = Mw @ Matrix.Translation((0, 0, 0.025 + 0.009 * sc))
        k = KP.__class__()
        k.louvre(Matrix.Identity(4), w / sc, hgt / sc, n, depth=0.009)
        KP.merge(k, Mv @ Matrix.Scale(sc, 4))
        for sx in (-1, 1):
            for sy in (-1, 1):
                KP.bolt(Mw @ Vector((sx * (w / 2 + 0.035), sy * (hgt / 2 + 0.035), 0.025)),
                        (Mw.to_3x3() @ Vector((0, 0, 1))).normalized(), 0.022, 0.016)

    def box_vents(self, KP, me, min_area=0.12, max_n=3):
        """louvres on the side boxes' big side faces (machinery faces of the pod body)"""
        cands = []
        for i, p in enumerate(me.polygons):
            if self.fb[i] != 'Thruster_' + self.pod or self.pal[i] != 6 or p.area < min_area:
                continue
            c = self.M.inverted() @ p.center
            nl = (self.Mi.to_3x3() @ p.normal).normalized()
            if abs(nl.z) > 0.3 or math.hypot(c.x, c.y) < 2.0:
                continue
            cands.append((p.area, i))
        cands.sort(reverse=True)
        n = 0
        for area, i in cands[:max_n]:
            p = me.polygons[i]
            vs = [me.vertices[v].co for v in p.vertices]
            nw = p.normal.normalized()
            up = (self.M.to_3x3() @ Vector((0, 0, -1))).normalized()
            xh = up.cross(nw)
            span_x = max(abs((v - p.center).dot(xh)) for v in vs)
            span_y = max(abs((v - p.center).dot(up)) for v in vs)
            w, hgt = span_x * 1.2, span_y * 1.1
            if w < 0.2 or hgt < 0.2:
                continue
            Mw = frame(p.center + nw * 0.004, nw, xh)
            sc = 10.0
            k = KP.__class__()
            k.louvre(Matrix.Identity(4), w / sc, hgt / sc, max(3, int(hgt / 0.09)), depth=0.006)
            KP.merge(k, Mw @ Matrix.Translation((0, 0, 0.006 * sc)) @ Matrix.Scale(sc, 4))
            n += 1
        return n

    def nozzle(self, KN, n_pist=6, a_off=15.0):
        """actuator pistons outside the nozzle shell + glowing exhaust core inside"""
        # outer shell radius at a few heights (rays from outside inward)
        def shell_r(a, h):
            d = Vector((math.cos(a), math.sin(a), 0.0))
            loc, nn, i, dist = self.noz.ray_cast(Vector((0, 0, h)) + d * 2.6, -d, 2.6)
            return None if loc is None else 2.6 - dist
        for q in range(n_pist):
            a = math.radians(a_off) + TAU * q / n_pist
            r_top = shell_r(a, 2.62); r_bot = shell_r(a, 3.82)
            if r_top is None or r_bot is None:
                continue
            d = Vector((math.cos(a), math.sin(a), 0.0))
            p0 = self.M @ (Vector((0, 0, 2.62)) + d * (r_top + 0.10))
            p1 = self.M @ (Vector((0, 0, 3.86)) + d * (max(r_bot, 1.45) + 0.10))
            KN.piston(p0, p1, 0.06, xhint=self.M.to_3x3() @ d)
            for p, hh in ((p0, 2.62), (p1, 3.86)):     # lug blocks on the shell
                Mb = self.M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation(((r_top if hh < 3 else max(r_bot, 1.45)) + 0.05, 0, hh))
                KN.box((0.12, 0.16, 0.14), 'dark', Mb, bevel=0.012)
        # exhaust core: deepest visible interior surface, from below
        hs = []
        for rr in (0.0, 0.4, 0.8):
            loc, nn, i, dist = self.noz.ray_cast(Vector((rr, 0, 6.0)), Vector((0, 0, -1)), 6.0)
            if loc is not None:
                hs.append(loc.z)
        if not hs:
            return
        h_in = max(hs) + 0.03          # just below the interior roof (h grows downward)
        # throat radius at that height
        rt = None
        for a in (0.0, 1.0, 2.0):
            d = Vector((math.cos(a), math.sin(a), 0.0))
            loc, nn, i, dist = self.noz.ray_cast(Vector((0, 0, h_in + 0.05)), d, 2.0)
            if loc is not None:
                rt = dist if rt is None else min(rt, dist)
        rt = (rt or 1.1) - 0.04
        KN.ring([(rt * 0.42, h_in), (rt * 0.92, h_in), (rt * 0.92, h_in + 0.03), (rt * 0.42, h_in + 0.03)], 'glow',
                self.M, seg=48)
        KN.lathe([(0.0, h_in - 0.02), (rt * 0.40, h_in - 0.02), (rt * 0.40, h_in + 0.06), (rt * 0.26, h_in + 0.30),
                  (rt * 0.08, h_in + 0.48), (0.0, h_in + 0.5)], 'dark', self.M, seg=32)
        for q in range(12):
            a = TAU * q / 12
            Mv = self.M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((rt * 0.66, 0, h_in + 0.07)) @ \
                Matrix.Rotation(math.radians(25), 4, 'X')
            KN.box((rt * 0.52, 0.03, 0.10), 'dark', Mv, bevel=0.0)
        return h_in, rt

    def flap_detail(self, KP, me, min_area=0.45, boss_on_largest=True):
        """kit dressing on Talal's armour flaps: a raised, clipped inner panel with a groove and a bolt row along the
        bottom edge; a three-bolt boss plate on the largest flap"""
        from hullmap import clip_poly
        cands = []
        for i, p in enumerate(me.polygons):
            if self.fb[i] != 'Thruster_' + self.pod or self.pal[i] not in (3, 8) or p.area < min_area:
                continue
            c = self.Mi @ p.center
            nl = (self.Mi.to_3x3() @ p.normal).normalized()
            rad = Vector((c.x, c.y, 0)).normalized()
            if abs(nl.z) > 0.5 or nl.dot(rad) < 0.4:
                continue
            cands.append((p.area, i))
        cands.sort(reverse=True)
        done = []
        for area, i in cands:
            p = me.polygons[i]
            if any((p.center - q).length < 0.3 for q in done):
                continue
            done.append(p.center.copy())
            nw = p.normal.normalized()
            up = (self.M.to_3x3() @ Vector((0, 0, -1)))
            up = (up - nw * up.dot(nw)).normalized()
            xh = up.cross(nw)
            Mf = frame(p.center + nw * 0.001, nw, xh)
            Mfi = Mf.inverted()
            pts = [Mfi @ me.vertices[v].co for v in p.vertices]
            xs = [q.x for q in pts]; ys = [q.y for q in pts]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            w, h = x1 - x0, y1 - y0
            if w < 0.5 or h < 0.5:
                continue
            m = 0.14
            poly = clip_poly([(x0 + m, y0 + m), (x1 - m, y0 + m), (x1 - m, y1 - m * 1.6), (x0 + m, y1 - m * 1.6)],
                             (0.1, 0.1, 0.1, 0.1))
            KP.plate(poly, 0.035, 'rust', Mf, bevel=0.006, groove=True, gw=0.022, gd=0.01, border=0.07,
                     chamfer=0.012)
            nb = max(2, int((w - 0.24) / 0.34))
            for q in range(nb + 1):
                KP.bolt(Mf @ Vector((x0 + 0.12 + (w - 0.24) * q / nb, y0 + 0.075, 0.0)), nw, 0.04, 0.03)
            if boss_on_largest and len(done) == 1:
                sc = 0.2 / 0.045
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + 0.05
                k = KP.__class__()
                k.boss_plate(Matrix.Identity(4), R=0.045, mat='rust', thick=0.008)
                KP.merge(k, Mf @ Matrix.Translation((cx, cy, 0.035)) @ Matrix.Scale(sc, 4))
        return len(done)
