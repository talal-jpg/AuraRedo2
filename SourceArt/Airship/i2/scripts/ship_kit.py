"""Airship additions to the mech jetpack detail kit (jp/kit.py).

ShipKit is the jetpack Kit with the airship's material slots. Jetpack pieces are reused at ship scale with
`scaled()`: the piece is built at jetpack size in a sub-kit and merged through a frame with a scale.
New pieces for the airship (all sizes in metres, Blender axes: +X bow, +Y port, +Z up):
  hull_plate    armour plate that wraps the curved hull (chart patch x0..x1, phi0..phi1), chamfered, panel groove
  hull_rib      raised frame strip down the hull with bolt rows (a narrow hull_plate)
  plate_bolts   hex bolts round a plate's border band
  porthole      round window: flange, bolt ring, recessed glass, two bars
  hatch         access hatch: plate, piano hinge, two dog latches, grab handle
  marker_light  small housing with a glow dome
  hose          ribbed hose with brass ferrules (jetpack style)
  clamp_band    pipe clamp: band + foot + two bolts
"""
import bmesh, math, random
from mathutils import Vector, Matrix
from kit import Kit, frame, look, TAU

SHIP_MATS = ['paint', 'paint2', 'rust', 'metal', 'dark', 'brass', 'copper', 'glow', 'glass', 'rust2', 'mach']


class ShipKit(Kit):
    def __init__(self):
        self.bm = bmesh.new()
        self.mi = {m: i for i, m in enumerate(SHIP_MATS)}

    # ------------------------------------------------------------ jetpack pieces at ship scale
    def merge(self, k, M):
        bmesh.ops.transform(k.bm, matrix=M, verts=k.bm.verts)
        vmap = {v: self.bm.verts.new(v.co) for v in k.bm.verts}
        for f in k.bm.faces:
            try:
                nf = self.bm.faces.new([vmap[v] for v in f.verts])
            except ValueError:
                continue
            nf.material_index = f.material_index
            nf.smooth = f.smooth
        k.bm.free()

    def scaled(self, M, s, fn):
        """fn(subkit) builds a jetpack-size piece at the origin; it lands at frame M, scaled by s."""
        k = ShipKit()
        fn(k)
        self.merge(k, M @ Matrix.Scale(s, 4))

    def finalize(self, name, mats):
        import bpy
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=1e-5)
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in SHIP_MATS:
            me.materials.append(mats[m])
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        try:
            me.set_sharp_from_angle(angle=math.radians(35))
        except Exception:
            pass
        return ob

    # ------------------------------------------------------------ hull-conforming pieces
    @staticmethod
    def patch(chart, x0, x1, p0, p1, du=0.3, dphi=1.0):
        nu = max(2, int(math.ceil(abs(x1 - x0) / du)) + 1)
        nv = max(2, int(math.ceil(abs(p1 - p0) / dphi)) + 1)
        grid = []
        for i in range(nu):
            x = x0 + (x1 - x0) * i / (nu - 1)
            row = []
            for j in range(nv):
                ph = p0 + (p1 - p0) * j / (nv - 1)
                P, N = chart.exact(x, ph)
                if P is None:
                    return None
                row.append((P, N))
            grid.append(row)
        # reject patches that jump (a crease into a pocket, a lip): neighbour distance must stay sane
        for i in range(nu):
            for j in range(nv - 1):
                if (grid[i][j][0] - grid[i][j + 1][0]).length > 3.0 * max(0.05, abs(p1 - p0) / (nv - 1) * 0.16):
                    return None
        return grid

    def hull_plate(self, chart, x0, x1, p0, p1, thick, mat, chamfer=0.02, border=0.09, gw=0.022, gd=0.012,
                   sink=0.04, du=0.3, dphi=1.0, bevel=0.008, groove=True):
        grid = self.patch(chart, x0, x1, p0, p1, du, dphi)
        if grid is None:
            return False
        nu, nv = len(grid), len(grid[0])
        t = bmesh.new()
        top = [[t.verts.new(P + N * thick) for (P, N) in row] for row in grid]
        bot = [[t.verts.new(P - N * sink) for (P, N) in row] for row in grid]
        nrm = {}
        for i in range(nu):
            for j in range(nv):
                nrm[top[i][j]] = grid[i][j][1]
        topf = []
        for i in range(nu - 1):
            for j in range(nv - 1):
                topf.append(t.faces.new([top[i][j], top[i + 1][j], top[i + 1][j + 1], top[i][j + 1]]))
                t.faces.new([bot[i][j], bot[i][j + 1], bot[i + 1][j + 1], bot[i + 1][j]])
        loop = [(i, 0) for i in range(nu)] + [(nu - 1, j) for j in range(1, nv)] + \
               [(i, nv - 1) for i in range(nu - 2, -1, -1)] + [(0, j) for j in range(nv - 2, 0, -1)]
        for a in range(len(loop)):
            (i0, j0), (i1, j1) = loop[a], loop[(a + 1) % len(loop)]
            t.faces.new([top[i0][j0], top[i1][j1], bot[i1][j1], bot[i0][j0]])
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        # make sure the top faces face outward (along the hull normal)
        f0 = topf[0]
        if f0.normal.dot(nrm[f0.verts[0]]) < 0:
            bmesh.ops.reverse_faces(t, faces=t.faces)
        topset = set(topf)
        if chamfer > 0:
            ring = set(v for f in topf for v in f.verts if not all(ff in topset for ff in v.link_faces))
            bmesh.ops.inset_region(t, faces=topf, thickness=chamfer, depth=0.0)
            for v in ring:
                v.co -= nrm.get(v, Vector((0, 0, 0))) * chamfer * 0.8
        if groove and border > 0:
            bmesh.ops.inset_region(t, faces=topf, thickness=border, depth=0.0)
            bmesh.ops.inset_region(t, faces=topf, thickness=gw, depth=-gd)
            bmesh.ops.inset_region(t, faces=topf, thickness=0.004, depth=gd)
        self.add(t, mat, None, bevel=bevel, seg=1, angle=40)
        return True

    def hull_rib(self, chart, x, p0, p1, w, thick, mat='dark', bolt_r=0.028, spacing=0.32):
        ok = self.hull_plate(chart, x - w / 2, x + w / 2, p0, p1, thick, mat, chamfer=0.012, groove=False,
                             du=w, dphi=1.0, bevel=0.006)
        if not ok:
            return False
        # bolt rows on the rib
        self.bolt_line(chart, x, x, p0, p1, thick, spacing, bolt_r, inset_m=0.12)
        return True

    def arc_per_deg(self, chart, x, ph):
        a, _ = chart.exact(x, ph + 0.5)
        b, _ = chart.exact(x, ph - 0.5)
        if a is None or b is None:
            return 0.1
        return (a - b).length

    def bolt_line(self, chart, x0, x1, p0, p1, lift, spacing, r, inset_m=0.0, mat='metal'):
        """bolts along the chart line (x0, p0) -> (x1, p1), on top of a plate `lift` high"""
        P0, _ = chart.exact(x0, p0)
        P1, _ = chart.exact(x1, p1)
        if P0 is None or P1 is None:
            return
        L = (P1 - P0).length
        n = max(1, int((L - 2 * inset_m) / spacing) + 1)
        for k in range(n):
            f = 0.5 if n == 1 else k / (n - 1)
            fl = (inset_m + f * max(0.0, L - 2 * inset_m)) / max(L, 1e-6)
            P, N = chart.exact(x0 + (x1 - x0) * fl, p0 + (p1 - p0) * fl)
            if P is not None:
                self.bolt(P + N * lift, N, r, r * 0.7, mat, seg=6)

    def plate_bolts(self, chart, x0, x1, p0, p1, lift, inset, spacing, r, mat='metal'):
        apd = self.arc_per_deg(chart, (x0 + x1) / 2, (p0 + p1) / 2)
        dp = inset / apd * (1 if p1 > p0 else -1)
        xa, xb = x0 + inset, x1 - inset
        pa, pb = p0 + dp, p1 - dp
        self.bolt_line(chart, xa, xb, pa, pa, lift, spacing, r, mat=mat)
        self.bolt_line(chart, xa, xb, pb, pb, lift, spacing, r, mat=mat)
        self.bolt_line(chart, xa, xa, pa, pb, lift, spacing, r, inset_m=spacing, mat=mat)
        self.bolt_line(chart, xb, xb, pa, pb, lift, spacing, r, inset_m=spacing, mat=mat)

    # ------------------------------------------------------------ fittings
    def porthole(self, M, r=0.26, mat='dark'):
        """M: frame on the hull, +Z out of the hull."""
        R = r * 1.45
        self.lathe([(r * 0.92, -0.03), (R, -0.03), (R, 0.035), (R * 0.95, 0.06), (r * 1.08, 0.06), (r, 0.03),
                    (r * 0.92, 0.03)], mat, M, seg=40, bevel=0.0)
        self.lathe([(0, -0.01), (r * 0.95, -0.01), (r * 0.95, 0.0), (0, 0.0)], 'glass', M, seg=32)
        self.bolt_ring(M, (R + r * 1.08) / 2, 10, r=0.022, h=0.016, mat='metal', z=0.06)
        for a in (0.0, math.pi / 2):
            ax = Vector((math.cos(a), math.sin(a), 0))
            self.cyl(M @ (ax * -r * 0.98 + Vector((0, 0, 0.012))), M @ (ax * r * 0.98 + Vector((0, 0, 0.012))),
                     0.018, 'metal', seg=8, xhint=(0, 0, 1))

    def hatch(self, chart, x0, x1, p0, p1, mat='paint2'):
        if not self.hull_plate(chart, x0, x1, p0, p1, 0.045, mat, chamfer=0.015, border=0.05, gw=0.02,
                               gd=0.01, du=0.25, dphi=0.8):
            return False
        # piano hinge along the top edge, two dog latches at the bottom, grab handle in the middle
        apd = self.arc_per_deg(chart, (x0 + x1) / 2, (p0 + p1) / 2)
        ph_top = max(p0, p1) - 0.04 / apd
        A, NA = chart.exact(x0 + 0.08, ph_top)
        B, NB = chart.exact(x1 - 0.08, ph_top)
        if A is not None and B is not None:
            self.cyl(A + NA * 0.065, B + NB * 0.065, 0.028, 'metal', seg=10, xhint=NA)
            for f in (0.0, 0.5, 1.0):
                P = A.lerp(B, f); N = NA.lerp(NB, f).normalized()
                self.box((0.12, 0.08, 0.05), 'dark', frame(P + N * 0.05, N, B - A), bevel=0.008)
        ph_bot = min(p0, p1) + 0.12 / apd
        for xf in (0.25, 0.75):
            P, N = chart.exact(x0 + (x1 - x0) * xf, ph_bot)
            if P is not None:
                Mf = frame(P + N * 0.07, N, (1, 0, 0))
                self.box((0.10, 0.16, 0.05), 'dark', Mf, bevel=0.008)
                self.cyl(Mf @ Vector((0, -0.05, 0.03)), Mf @ Vector((0, 0.05, 0.03)), 0.02, 'metal', seg=8,
                         xhint=(1, 0, 0))
        P, N = chart.exact((x0 + x1) / 2, (p0 + p1) / 2)
        if P is not None:
            Mh = frame(P + N * 0.045, N, (1, 0, 0))
            pts = [Mh @ Vector((-0.22, 0, 0)), Mh @ Vector((-0.2, 0, 0.09)), Mh @ Vector((0.2, 0, 0.09)),
                   Mh @ Vector((0.22, 0, 0))]
            self.tube(pts, 0.018, 'metal', seg=8)
        return True

    def marker_light(self, M, r=0.07, glow='glow'):
        self.lathe([(0, 0), (r * 1.5, 0), (r * 1.5, r * 0.5), (r * 1.25, r * 0.8), (0, r * 0.8)], 'dark', M, seg=20)
        prof = [(r * math.cos(a), r * 0.8 + r * 0.9 * math.sin(a)) for a in [i * math.pi / 2 / 6 for i in range(7)]]
        self.lathe([(0, r * 0.8)] + prof[:-1] + [(0, r * 1.7)], glow, M, seg=20)
        for a in range(3):
            aa = a * TAU / 3
            self.cyl(M @ Vector((0, 0, r * 0.8)), M @ Vector((r * 1.05 * math.cos(aa), r * 1.05 * math.sin(aa), r * 1.65)),
                     0.008, 'metal', seg=6)

    def hose(self, pts, r, mat='dark', ferrule='brass', ribs=0.10):
        self.tube(pts, r, mat, seg=12, ribs=ribs, pitch=r * 1.6)
        for p, q in ((pts[0], pts[1]), (pts[-1], pts[-2])):
            p, q = Vector(p), Vector(q)
            d = (q - p).normalized()
            self.lathe([(r * 1.35, 0), (r * 1.35, r * 1.4), (r * 1.2, r * 1.6), (r * 1.2, r * 2.4)], ferrule,
                       look(p, p + d), seg=14, cap0=True, cap1=True)

    def clamp_band(self, c, axis, r, normal, mat='dark'):
        """pipe clamp at c around a pipe of radius r along axis, foot toward -normal"""
        axis = Vector(axis).normalized()
        M = look(c - axis * 0.05, c + axis * 0.05, normal)
        self.lathe([(r * 1.02, 0), (r * 1.18, 0), (r * 1.18, 0.1), (r * 1.02, 0.1)], mat, M, seg=20, cap0=False,
                   cap1=False)
        n = Vector(normal).normalized()
        foot = c - n * (r * 1.1)
        self.box((r * 1.6, 0.1, r * 0.5), mat, frame(foot, n, axis), bevel=0.006)
