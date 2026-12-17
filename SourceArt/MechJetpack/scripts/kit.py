"""Hard-surface detail kit for the mech jetpacks (bmesh based).

Everything is written into one Kit (a bmesh with a material index per face).
Units: metres, Blender axes (X forward, Y left, Z up), mech component space.
"""
import bmesh, math
from mathutils import Vector, Matrix

MATS = ['paint', 'paint2', 'metal', 'dark', 'brass', 'glow']
TAU = math.tau


def V(*a):
    return Vector(a if len(a) == 3 else a[0])


def frame(origin, zaxis, xhint=(1, 0, 0)):
    """Matrix whose local Z points along zaxis, located at origin."""
    z = Vector(zaxis).normalized()
    xh = Vector(xhint)
    if abs(xh.normalized().dot(z)) > 0.95:
        xh = Vector((0, 1, 0)) if abs(z.y) < 0.9 else Vector((1, 0, 0))
    x = (xh - z * xh.dot(z)).normalized()
    y = z.cross(x)
    m = Matrix((x, y, z)).transposed().to_4x4()
    m.translation = Vector(origin)
    return m


def look(origin, target, xhint=(1, 0, 0)):
    return frame(origin, Vector(target) - Vector(origin), xhint)


class Kit:
    def __init__(self):
        self.bm = bmesh.new()
        self.mi = {m: i for i, m in enumerate(MATS)}

    # ---------------------------------------------------------------- merge
    def add(self, t, mat, M=None, bevel=0.0, seg=2, angle=35.0, smooth=True):
        if bevel > 0:
            edges = [e for e in t.edges if e.is_manifold and e.calc_face_angle(0) > math.radians(angle)]
            if edges:
                bmesh.ops.bevel(t, geom=edges, offset=bevel, segments=seg, profile=0.5,
                                affect='EDGES', clamp_overlap=True)
        if M is not None:
            bmesh.ops.transform(t, matrix=M, verts=t.verts)
        mi = self.mi[mat]
        vmap = {}
        bv = self.bm.verts
        for v in t.verts:
            vmap[v] = bv.new(v.co)
        for f in t.faces:
            try:
                nf = self.bm.faces.new([vmap[v] for v in f.verts])
            except ValueError:
                continue
            nf.material_index = mi
            nf.smooth = smooth
        t.free()

    # ----------------------------------------------------------- primitives
    @staticmethod
    def lathe_bm(profile, seg=32, a0=0.0, a1=TAU, cap0=True, cap1=True):
        """profile: list of (r, z). Revolve around local Z. Returns bmesh."""
        t = bmesh.new()
        full = abs((a1 - a0) - TAU) < 1e-6
        n = seg if full else seg + 1
        rings = []
        for (r, z) in profile:
            ring = []
            for i in range(n):
                a = a0 + (a1 - a0) * i / seg
                ring.append(t.verts.new((r * math.cos(a), r * math.sin(a), z)))
            rings.append(ring)
        for k in range(len(rings) - 1):
            A, B = rings[k], rings[k + 1]
            for i in range(seg):
                j = (i + 1) % n
                if profile[k][0] < 1e-7 and profile[k + 1][0] < 1e-7:
                    continue
                if profile[k][0] < 1e-7:
                    q = [A[i], B[j], B[i]]
                elif profile[k + 1][0] < 1e-7:
                    q = [A[i], A[j], B[i]]
                else:
                    q = [A[i], A[j], B[j], B[i]]
                try:
                    t.faces.new(q)
                except ValueError:
                    pass
        if full:
            if cap0 and profile[0][0] > 1e-7:
                t.faces.new(list(reversed(rings[0])))
            if cap1 and profile[-1][0] > 1e-7:
                t.faces.new(rings[-1])
        bmesh.ops.remove_doubles(t, verts=t.verts, dist=1e-7)
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        return t

    @staticmethod
    def loft_bm(sections, cap0=True, cap1=True):
        """sections: list of point lists (same count, CCW seen from +Z / along loft)."""
        t = bmesh.new()
        rings = [[t.verts.new(p) for p in sec] for sec in sections]
        n = len(sections[0])
        for k in range(len(rings) - 1):
            A, B = rings[k], rings[k + 1]
            for i in range(n):
                j = (i + 1) % n
                t.faces.new([A[i], A[j], B[j], B[i]])
        if cap0:
            t.faces.new(list(reversed(rings[0])))
        if cap1:
            t.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        return t

    @staticmethod
    def sector_bm(profile, a0, a1, seg):
        """Closed solid: closed 2D profile (r,z) loop revolved over [a0,a1], with end caps."""
        t = bmesh.new()
        n = len(profile)
        rings = []
        for i in range(seg + 1):
            a = a0 + (a1 - a0) * i / seg
            rings.append([t.verts.new((r * math.cos(a), r * math.sin(a), z)) for r, z in profile])
        for i in range(seg):
            A, B = rings[i], rings[i + 1]
            for k in range(n):
                kk = (k + 1) % n
                t.faces.new([A[k], A[kk], B[kk], B[k]])
        t.faces.new(rings[0])
        t.faces.new(list(reversed(rings[-1])))
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        return t

    def lathe(self, profile, mat, M, seg=32, bevel=0.0, **kw):
        self.add(self.lathe_bm(profile, seg, **kw), mat, M, bevel=bevel)

    def ring(self, profile, mat, M, seg=32, bevel=0.0, angle=35.0):
        """Closed profile loop (r,z) revolved 360 deg: a solid ring/torus, no caps."""
        prof = list(profile) + [profile[0]]
        self.add(self.lathe_bm(prof, seg, cap0=False, cap1=False), mat, M, bevel=bevel, angle=angle)

    @staticmethod
    def box_bm(sx, sy, sz):
        t = bmesh.new()
        bmesh.ops.create_cube(t, size=1.0)
        bmesh.ops.scale(t, vec=(sx, sy, sz), verts=t.verts)
        return t

    def box(self, size, mat, M, bevel=0.002, seg=2):
        self.add(self.box_bm(*size), mat, M, bevel=bevel, seg=seg)

    @staticmethod
    def prism_bm(poly, z0, z1):
        """2D polygon (list of (x,y), CCW) extruded from z0 to z1."""
        t = bmesh.new()
        bot = [t.verts.new((x, y, z0)) for x, y in poly]
        top = [t.verts.new((x, y, z1)) for x, y in poly]
        t.faces.new(list(reversed(bot)))
        t.faces.new(top)
        n = len(poly)
        for i in range(n):
            j = (i + 1) % n
            t.faces.new([bot[i], bot[j], top[j], top[i]])
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        return t

    def plate(self, poly, thick, mat, M, bevel=0.003, groove=True, gw=0.004, gd=0.0015, border=0.012,
              chamfer=0.0):
        """Armour plate: extruded polygon with optional chamfered top and a panel groove."""
        t = self.prism_bm(poly, 0.0, thick)
        top = [f for f in t.faces if f.normal.z > 0.9][0]
        if chamfer > 0:
            r = bmesh.ops.inset_region(t, faces=[top], thickness=chamfer, depth=0.0)
            for v in top.verts:
                pass
            # lower outer ring of the top a bit -> chamfered look
            inner = set(top.verts)
            for f in r['faces']:
                for v in f.verts:
                    if v not in inner:
                        v.co.z -= chamfer * 0.8
        if groove and border > 0:
            r1 = bmesh.ops.inset_region(t, faces=[top], thickness=border, depth=0.0)
            r2 = bmesh.ops.inset_region(t, faces=[top], thickness=gw, depth=-gd)
            r3 = bmesh.ops.inset_region(t, faces=[top], thickness=0.0005, depth=gd)
        self.add(t, mat, M, bevel=bevel, seg=2, angle=40)

    def cyl(self, p0, p1, r, mat, seg=24, bevel=0.0015, xhint=(1, 0, 0)):
        p0, p1 = Vector(p0), Vector(p1)
        L = (p1 - p0).length
        self.lathe([(r, 0), (r, L)], mat, look(p0, p1, xhint), seg=seg, bevel=bevel)

    def tube(self, pts, r, mat, seg=12, ribs=0.0, pitch=0.012, rfun=None, closed_caps=True, samples=None):
        """Tube along a Catmull-Rom spline through pts. ribs: relative corrugation."""
        P = [Vector(p) for p in pts]
        if len(P) == 2:
            P = [P[0], P[0].lerp(P[1], 0.5), P[1]]

        def cr(p0, p1, p2, p3, s):
            return 0.5 * ((2 * p1) + (-p0 + p2) * s + (2 * p0 - 5 * p1 + 4 * p2 - p3) * s * s +
                          (-p0 + 3 * p1 - 3 * p2 + p3) * s * s * s)
        ext = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
        dense = []
        for i in range(1, len(ext) - 2):
            for k in range(12):
                dense.append(cr(ext[i - 1], ext[i], ext[i + 1], ext[i + 2], k / 12))
        dense.append(P[-1])
        # resample by length
        L = [0.0]
        for i in range(1, len(dense)):
            L.append(L[-1] + (dense[i] - dense[i - 1]).length)
        total = L[-1]
        step = pitch / 4 if ribs > 0 else max(r * 1.5, 0.004)
        n = max(3, int(total / step) + 1) if samples is None else samples
        pts2 = []
        j = 0
        for k in range(n):
            s = total * k / (n - 1)
            while j < len(L) - 2 and L[j + 1] < s:
                j += 1
            f = (s - L[j]) / max(L[j + 1] - L[j], 1e-9)
            pts2.append((dense[j].lerp(dense[j + 1], f), s))
        t = bmesh.new()
        rings = []
        tan0 = (pts2[1][0] - pts2[0][0]).normalized()
        nrm = tan0.orthogonal().normalized()
        prev_t = tan0
        for k, (p, s) in enumerate(pts2):
            if k < len(pts2) - 1:
                tg = (pts2[k + 1][0] - p).normalized()
            else:
                tg = prev_t
            # parallel transport
            axis = prev_t.cross(tg)
            if axis.length > 1e-8:
                ang = prev_t.angle(tg)
                nrm = Matrix.Rotation(ang, 3, axis.normalized()) @ nrm
            prev_t = tg
            b = tg.cross(nrm).normalized()
            rr = r
            if ribs > 0:
                rr = r * (1 + ribs * max(0.0, math.sin(TAU * s / pitch)) ** 0.6)
            if rfun:
                rr = rfun(s / total, rr)
            ring = [t.verts.new(p + (nrm * math.cos(TAU * i / seg) + b * math.sin(TAU * i / seg)) * rr)
                    for i in range(seg)]
            rings.append(ring)
        for k in range(len(rings) - 1):
            A, B = rings[k], rings[k + 1]
            for i in range(seg):
                jn = (i + 1) % seg
                t.faces.new([A[i], A[jn], B[jn], B[i]])
        if closed_caps:
            t.faces.new(list(reversed(rings[0])))
            t.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        self.add(t, mat, None)

    # -------------------------------------------------------------- details
    def bolt(self, pos, normal, r=0.004, h=0.003, mat='metal', seg=6):
        prof = [(0, 0), (r, 0), (r, h * 0.75), (r * 0.75, h), (0, h)]
        self.lathe(prof, mat, frame(pos, normal), seg=seg)

    def bolt_ring(self, M, radius, n, r=0.003, h=0.0025, mat='metal', phase=0.0, z=0.0):
        for i in range(n):
            a = phase + TAU * i / n
            p = M @ Vector((radius * math.cos(a), radius * math.sin(a), z))
            nn = (M.to_3x3() @ Vector((0, 0, 1))).normalized()
            self.bolt(p, nn, r, h, mat)

    def bolt_row(self, p0, p1, n, normal, r=0.003, h=0.0025, mat='metal'):
        p0, p1 = Vector(p0), Vector(p1)
        for i in range(n):
            self.bolt(p0.lerp(p1, (i + 0.5) / n), normal, r, h, mat)

    def boss_plate(self, M, R=0.045, mat='paint2', thick=0.008):
        """The mech's signature round plate with three raised bosses (like its back truss)."""
        self.lathe([(0, 0), (R, 0), (R, thick * 0.6), (R * 0.93, thick), (0, thick)], mat, M, seg=40)
        for i in range(3):
            a = TAU * i / 3 + math.pi / 2
            c = M @ Vector((R * 0.5 * math.cos(a), R * 0.5 * math.sin(a), thick))
            n = (M.to_3x3() @ Vector((0, 0, 1))).normalized()
            Mb = frame(c, n)
            rb = R * 0.32
            self.lathe([(0, 0), (rb, 0), (rb, 0.008), (rb * 0.85, 0.011), (rb * 0.5, 0.011),
                        (rb * 0.45, 0.007), (0, 0.007)], mat, Mb, seg=28)
            self.bolt(Mb @ Vector((0, 0, 0.007)), n, rb * 0.3, 0.004, 'metal', seg=6)

    def louvre(self, M, w, h, n, depth=0.012, mat_frame='metal', mat_slat='dark', tilt=35):
        """Vent: frame + n slanted slats. Local plane XY, facing +Z."""
        fw = 0.004
        self.box((w + 2 * fw, fw, depth), mat_frame, M @ Matrix.Translation((0, h / 2 + fw / 2, -depth / 2)), bevel=0.0008)
        self.box((w + 2 * fw, fw, depth), mat_frame, M @ Matrix.Translation((0, -h / 2 - fw / 2, -depth / 2)), bevel=0.0008)
        self.box((fw, h, depth), mat_frame, M @ Matrix.Translation((w / 2 + fw / 2, 0, -depth / 2)), bevel=0.0008)
        self.box((fw, h, depth), mat_frame, M @ Matrix.Translation((-w / 2 - fw / 2, 0, -depth / 2)), bevel=0.0008)
        self.box((w, h, 0.002), 'dark', M @ Matrix.Translation((0, 0, -depth + 0.001)), bevel=0)
        for i in range(n):
            y = -h / 2 + h * (i + 0.5) / n
            Ms = M @ Matrix.Translation((0, y, -depth * 0.45)) @ Matrix.Rotation(math.radians(tilt), 4, 'X')
            self.box((w, h / n * 1.1, 0.0018), mat_slat, Ms, bevel=0.0004, seg=1)

    def piston(self, p0, p1, r, mat_body='metal', mat_rod='metal', xhint=(1, 0, 0)):
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        L = d.length
        M = look(p0, p1, xhint)
        body = L * 0.55
        self.lathe([(0, 0), (r * 0.9, 0), (r, r * 0.3), (r, body - r * 0.4), (r * 1.15, body - r * 0.35),
                    (r * 1.15, body), (r * 0.55, body), (r * 0.55, L - r * 0.8), (0, L - r * 0.8)],
                   mat_body, M, seg=16)
        # chrome rod highlight band
        self.lathe([(r * 0.56, body + 0.002), (r * 0.56, L - r * 0.9)], 'brass' if mat_rod == 'brass' else 'metal',
                   M, seg=16, cap0=False, cap1=False)
        for p, z in ((p0, 0.0), (p1, L)):
            side = M.to_3x3() @ Vector((0, 1, 0))
            c = M @ Vector((0, 0, z))
            self.cyl(c - side * r * 0.9, c + side * r * 0.9, r * 0.9, mat_body, seg=14)
            self.cyl(c - side * r * 1.05, c + side * r * 1.05, r * 0.35, 'metal', seg=8)

    def strut(self, p0, p1, w, mat='paint2', lug=True):
        """Square truss strut with end lugs."""
        p0, p1 = Vector(p0), Vector(p1)
        L = (p1 - p0).length
        M = look(p0, p1)
        t = self.box_bm(w, w * 0.8, L * 0.86)
        bmesh.ops.translate(t, vec=(0, 0, L / 2), verts=t.verts)
        # lightening slot: inset the two wide faces
        for f in list(t.faces):
            if abs(f.normal.x) > 0.9:
                bmesh.ops.inset_region(t, faces=[f], thickness=w * 0.22, depth=-w * 0.18)
        self.add(t, mat, M, bevel=w * 0.08, seg=1)
        if lug:
            for z in (0.0, L):
                c = M @ Vector((0, 0, z))
                side = M.to_3x3() @ Vector((0, 1, 0))
                self.cyl(c - side * w * 0.55, c + side * w * 0.55, w * 0.75, mat, seg=16)
                self.cyl(c - side * w * 0.7, c + side * w * 0.7, w * 0.3, 'metal', seg=8)

    def finalize(self, name, mats):
        import bpy
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=1e-6)
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in MATS:
            me.materials.append(mats[m])
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        try:
            me.set_sharp_from_angle(angle=math.radians(35))
        except Exception:
            pass
        return ob
