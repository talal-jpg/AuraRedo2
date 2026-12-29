# Mech Sentinel source art - detail kit: a fast numpy mesh builder and the hard-surface / biomechanical pieces the
# high-poly head is made of (lofts, lathes, tubes with fibres or ribs, boxes, prisms, hex bolts, teeth, fangs,
# louvre grilles, body-conforming shells with thickness and bevels).
#
# The approach follows the project's Burrower build (Burrower/source): many small grids accumulated into one mesh
# per part, then thickness / bevel modifiers where a part needs them, then everything joined.

import math

import bmesh
import bpy
import numpy as np

import mech_sentinel_common as C

TAU = 2.0 * math.pi
MAT_BODY = 0
MAT_EYES = 1


# ---------------------------------------------------------------------------------------------------------------------
# Small vector helpers (numpy)

def nz(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def perp_basis(a):
    a = nz(a)
    ref = np.array([0.0, 0.0, 1.0]) if abs(a[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = nz(np.cross(a, ref))
    e2 = np.cross(a, e1)
    return e1, e2


def smoothstep(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def spindle(t, p=0.6):
    """0 at both ends, 1 in the middle (muscle belly)."""
    return np.maximum(0.0, np.sin(math.pi * np.clip(t, 0.0, 1.0))) ** p


def fibres(k=18, amp=0.08):
    """radial(t, phi) for tubes: k longitudinal fibre ridges."""
    return lambda t, phi: 1.0 + amp * (np.abs(np.sin(phi * k / 2.0)) - 0.5) + 0.0 * t


def ribs(count=40, amp=0.12, sharp=3.0):
    """radial(t, phi) for corrugated hoses: `count` ribs along the length."""
    return lambda t, phi: 1.0 + amp * (np.abs(np.sin(math.pi * count * t)) ** (1.0 / sharp) - 0.5) + 0.0 * phi


def catmull_rom(points, n, samples=48):
    """Uniform Catmull-Rom through 3D points, resampled to n points evenly spaced by arc length (n, 3)."""
    pts = [np.array(p, dtype=float) for p in points]
    ext = [pts[0] * 2.0 - pts[1]] + pts + [pts[-1] * 2.0 - pts[-2]]
    dense = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(samples):
            t = k / samples
            t2, t3 = t * t, t * t * t
            dense.append(0.5 * ((2.0 * p1) + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3))
    dense.append(pts[-1])
    dense = np.array(dense)
    cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(dense, axis=0), axis=1))])
    target = np.linspace(0.0, cum[-1], n)
    return np.stack([np.interp(target, cum, dense[:, c]) for c in range(3)], axis=1)


# ---------------------------------------------------------------------------------------------------------------------
# Mesh builder: accumulates grids (quads) and loose polygons into one mesh

def grid_faces(nu, nv, base=0, close_u=False, close_v=False):
    idx = np.arange(nu * nv).reshape(nu, nv) + base
    if close_v:
        idx = np.concatenate([idx, idx[:, :1]], 1)
    if close_u:
        idx = np.concatenate([idx, idx[:1, :]], 0)
    a = idx[:-1, :-1]
    b = idx[1:, :-1]
    c = idx[1:, 1:]
    d = idx[:-1, 1:]
    return np.stack([a, b, c, d], -1).reshape(-1, 4).tolist()


class MB:
    """Accumulates many grids into one mesh. Each grid can carry its own material index."""

    def __init__(self):
        self.V = []
        self.F = []
        self.M = []
        self.n = 0

    def grid(self, P, close_u=False, close_v=False, caps=False, mat=MAT_BODY):
        P = np.asarray(P, float)
        nu, nv = P.shape[:2]
        f = grid_faces(nu, nv, self.n, close_u, close_v)
        if caps:
            f.append(list(range(self.n, self.n + nv))[::-1])
            f.append(list(range(self.n + (nu - 1) * nv, self.n + nu * nv)))
        self.V.append(P.reshape(-1, 3))
        self.F.extend(f)
        self.M.extend([mat] * len(f))
        self.n += nu * nv

    def poly(self, P, mat=MAT_BODY):
        P = np.asarray(P, float)
        self.V.append(P)
        self.F.append(list(range(self.n, self.n + len(P))))
        self.M.append(mat)
        self.n += len(P)

    def empty(self):
        return self.n == 0

    def obj(self, name, smooth=True, fix_normals=True, weld=False):
        me = bpy.data.meshes.new(name)
        me.from_pydata(np.concatenate(self.V).tolist(), [], self.F)
        me.validate(clean_customdata=False)
        me.update()
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        me.materials.append(C.get_body_material())
        me.materials.append(C.get_eyes_material())
        me.polygons.foreach_set("material_index", self.M)
        if weld or fix_normals:
            bm = bmesh.new()
            bm.from_mesh(me)
            if weld:
                bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
            if fix_normals:
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            bm.to_mesh(me)
            bm.free()
        if smooth:
            me.shade_smooth()
        me.update()
        return ob


# ---------------------------------------------------------------------------------------------------------------------
# Primitives written into a builder

def tangents(pts):
    pts = np.asarray(pts, float)
    T = np.zeros_like(pts)
    T[1:-1] = pts[2:] - pts[:-2]
    T[0] = pts[1] - pts[0]
    T[-1] = pts[-1] - pts[-2]
    return nz(T)


def loft_rows(pts, ups, secs):
    """pts (n,3); ups (n,3) or (3,); secs (n,m,2) section coordinates along (N, B) -> (n,m,3)."""
    pts = np.asarray(pts, float)
    T = tangents(pts)
    ups = np.broadcast_to(np.asarray(ups, float), pts.shape)
    N = nz(ups - T * np.sum(ups * T, -1, keepdims=True))
    B = np.cross(T, N)
    secs = np.broadcast_to(np.asarray(secs, float), (len(pts),) + np.asarray(secs, float).shape[-2:])
    return pts[:, None, :] + secs[..., 0:1] * N[:, None, :] + secs[..., 1:2] * B[:, None, :]


def tube_into(mb, pts, ups, rad, sides=12, wscale=1.0, radial=None, caps=True, mat=MAT_BODY):
    """Tube along pts with per-point radius; the section's first axis leans toward ups; radial(t, phi) modulation."""
    pts = np.asarray(pts, float)
    n = len(pts)
    rad = np.broadcast_to(np.asarray(rad, float), (n,))
    phi = -np.arange(sides) * TAU / sides
    t = np.linspace(0.0, 1.0, n)
    mod = radial(t[:, None], phi[None, :]) if radial else np.ones((n, sides))
    rr = rad[:, None] * mod
    secs = np.stack([rr * np.cos(phi)[None], rr * wscale * np.sin(phi)[None]], -1)
    mb.grid(loft_rows(pts, ups, secs), close_v=True, caps=caps, mat=mat)


def lathe_into(mb, prof, origin, axis, steps=32, e1=None, radial=None, caps=False, mat=MAT_BODY, mats=None):
    """Revolves [(r, h), ...] (bottom -> top) about axis. radial(phi, h) multiplies r. mats: per profile band."""
    o = np.asarray(origin, float)
    ax = nz(axis)
    if e1 is None:
        e1, e2 = perp_basis(ax)
    else:
        e1 = nz(np.asarray(e1, float) - ax * np.dot(e1, ax))
        e2 = np.cross(ax, e1)
    ph = np.arange(steps) * (TAU / steps)
    pr = np.asarray(prof, float)
    R = pr[:, 0][:, None] * np.ones((1, steps))
    H = pr[:, 1][:, None] * np.ones((1, steps))
    if radial is not None:
        R = R * radial(ph[None, :], H)
    P = o + ax * H[..., None] + (e1 * np.cos(ph)[None, :, None] + e2 * np.sin(ph)[None, :, None]) * R[..., None]
    if mats is None:
        mb.grid(P, close_v=True, caps=caps, mat=mat)
        return
    # one grid per band so each band keeps its material (bands share their boundary rings: weld afterwards)
    for k in range(len(pr) - 1):
        mb.grid(P[k:k + 2], close_v=True, mat=mats[k])
    if caps:
        mb.poly(P[0][::-1], mat=mats[0])
        mb.poly(P[-1], mat=mats[-1])


def box_into(mb, c, ex, ey, ez, sx, sy, sz, taper=1.0, mat=MAT_BODY):
    c = np.asarray(c, float)
    ex, ey, ez = nz(ex), nz(ey), nz(ez)
    rows = []
    for h, k in ((-sz / 2.0, 1.0), (sz / 2.0, taper)):
        rows.append([c + ez * h + ex * a * k + ey * b * k for a, b in
                     ((sx / 2, sy / 2), (-sx / 2, sy / 2), (-sx / 2, -sy / 2), (sx / 2, -sy / 2))])
    mb.grid(np.array(rows), close_v=True, caps=True, mat=mat)


def prism_into(mb, c, ex, ey, ez, poly, depth, taper=1.0, mat=MAT_BODY):
    """Extrudes a 2D outline poly [(a, b)] in the (ex, ey) plane by depth along ez (centred)."""
    c = np.asarray(c, float)
    ex, ey, ez = nz(ex), nz(ey), nz(ez)
    rows = []
    for h, k in ((-depth / 2.0, 1.0), (depth / 2.0, taper)):
        rows.append([c + ez * h + ex * a * k + ey * b * k for a, b in poly])
    mb.grid(np.array(rows), close_v=True, caps=True, mat=mat)


def bolts_into(mb, P, N, r=0.008, h=0.007, sides=6, e1=None):
    """Hex-head bolts with washers at points P (k,3) with normals N (k,3)."""
    P = np.atleast_2d(np.asarray(P, float))
    N = nz(np.atleast_2d(np.asarray(N, float)))
    phi = np.arange(sides) * TAU / sides
    hexr = math.cos(math.pi / 6.0) / np.cos(((phi + 1e-6) % (math.pi / 3.0)) - math.pi / 6.0)
    rows = [(np.full(sides, 1.45 * r), -0.003), (np.full(sides, 1.45 * r), 0.2 * h),
            (np.full(sides, 1.22 * r), 0.28 * h), (hexr * r, 0.28 * h), (hexr * r, 0.82 * h),
            (hexr * r * 0.8, h)]
    for p, n in zip(P, N):
        a, b = perp_basis(n)
        if e1 is not None:
            a = nz(np.asarray(e1) - n * np.dot(e1, n))
            b = np.cross(n, a)
        G = np.array([[p + n * hh + (a * math.cos(f) + b * math.sin(f)) * rr[j] for j, f in enumerate(phi)]
                      for rr, hh in rows])
        mb.grid(G, close_v=True, caps=True)


def oct_sec(hw, ht, c=0.28):
    return [(hw, ht * (1 - c)), (hw * (1 - c), ht), (-hw * (1 - c), ht), (-hw, ht * (1 - c)),
            (-hw, -ht * (1 - c)), (-hw * (1 - c), -ht), (hw * (1 - c), -ht), (hw, -ht * (1 - c))]


def tooth_into(mb, base, d, up, length, w, t, hook=0.25, chisel=0.08):
    """Chisel tooth: octagonal shank, collar step, chisel tip; up = width axis, hooks toward d x up."""
    d = nz(d)
    base = np.asarray(base, float)
    rows = [(-0.10, 1.0, 1.0), (0.0, 1.0, 1.0), (0.42, 0.97, 0.95), (0.44, 0.84, 0.84),
            (0.72, 0.74, 0.62), (0.9, 0.62, 0.3), (1.0, 0.56, chisel)]
    up_ = nz(np.asarray(up, float) - d * np.dot(up, d))
    side = np.cross(d, up_)
    pts, secs = [], []
    for s, kw, kt in rows:
        pts.append(base + d * length * s + side * (hook * t * max(s, 0.0) ** 2))
        secs.append(oct_sec(w / 2 * kw, t / 2 * kt))
    mb.grid(loft_rows(pts, up_, secs), close_v=True, caps=True)


def fang_into(mb, base, d, up, length, w, t, curl=0.3, mat=MAT_BODY):
    """Curved conical fang / blade: octagonal root collar tapering to a point, tip curled toward -(d x up)."""
    d = nz(d)
    base = np.asarray(base, float)
    up_ = nz(np.asarray(up, float) - d * np.dot(up, d))
    side = np.cross(d, up_)
    rows = [(-0.12, 1.0, 1.0), (0.0, 1.0, 1.0), (0.1, 1.06, 1.06), (0.16, 0.92, 0.94), (0.36, 0.76, 0.8),
            (0.56, 0.58, 0.62), (0.74, 0.4, 0.44), (0.88, 0.22, 0.26), (1.0, 0.04, 0.05)]
    pts, secs = [], []
    for s, kw, kt in rows:
        pts.append(base + d * length * s + side * (curl * length * max(s, 0.0) ** 2))
        secs.append(oct_sec(w / 2 * kw, t / 2 * kt, 0.34))
    mb.grid(loft_rows(pts, up_, secs), close_v=True, caps=True, mat=mat)


def piston_into(mb, pa, pb, up, r0=0.016, r1=0.009, split=0.55, sides=14):
    """Hydraulic actuator from pa to pb: cylinder with end cap and gland, chromed rod, clevis eyes at both ends."""
    pa = np.asarray(pa, float)
    pb = np.asarray(pb, float)
    d = pb - pa
    length = float(np.linalg.norm(d))
    d = d / max(length, 1e-9)
    up_ = nz(np.asarray(up, float) - d * np.dot(up, d))
    cyl = length * split
    lathe_into(mb, [(0.0, 0.0), (r0 * 0.8, 0.0), (r0, r0 * 0.4), (r0, cyl * 0.18), (r0 * 1.12, cyl * 0.2),
                    (r0 * 1.12, cyl * 0.27), (r0, cyl * 0.29), (r0, cyl * 0.86), (r0 * 1.15, cyl * 0.88),
                    (r0 * 1.15, cyl), (r1 * 1.3, cyl + r0 * 0.2), (0.0, cyl + r0 * 0.2)],
               pa, d, steps=sides, e1=up_)
    lathe_into(mb, [(0.0, cyl - r0), (r1, cyl - r0), (r1, length - r1 * 2.2), (r1 * 1.4, length - r1 * 2.0),
                    (r1 * 1.4, length - r1 * 0.6), (0.0, length - r1 * 0.6)], pa, d, steps=sides, e1=up_)
    side = np.cross(d, up_)
    for p, sgn in ((pa, -1.0), (pb, 1.0)):
        lathe_into(mb, [(0.0, -r0 * 0.55), (r0 * 1.05, -r0 * 0.55), (r0 * 1.05, r0 * 0.55), (0.0, r0 * 0.55)],
                   p, side, steps=12, caps=False)


def grille_into(mb, P0, ex, ey, n, w, h, slats=7, frame=0.008, depth=0.012, tilt=35.0, mat=MAT_BODY,
                glow=False):
    """Louvred vent: a frame (w x h in the ex, ey plane at P0, normal n) with `slats` tilted slats across it, and an
    optional glowing back panel (eyes material) under the slats."""
    P0 = np.asarray(P0, float)
    ex, ey, n = nz(ex), nz(ey), nz(n)
    # frame: four bars
    for (cx, cy, sx, sy) in ((0.0, h / 2 - frame / 2, w, frame), (0.0, -h / 2 + frame / 2, w, frame),
                             (w / 2 - frame / 2, 0.0, frame, h), (-w / 2 + frame / 2, 0.0, frame, h)):
        box_into(mb, P0 + ex * cx + ey * cy + n * (depth * 0.5), ex, ey, n, sx, sy, depth, mat=mat)
    # slats along ex, tilted about ex
    a = math.radians(tilt)
    sl_ey = ey * math.cos(a) + n * math.sin(a)
    sl_n = np.cross(ex, sl_ey)
    inner_h = h - 2 * frame
    pitch = inner_h / slats
    for k in range(slats):
        cy = -inner_h / 2 + pitch * (k + 0.5)
        box_into(mb, P0 + ey * cy + n * (depth * 0.45), ex, sl_ey, sl_n, w - 2 * frame, pitch * 1.05, 0.0025, mat=mat)
    if glow:
        box_into(mb, P0 + n * 0.001, ex, ey, n, w - 2 * frame, inner_h, 0.002, mat=MAT_EYES)
    else:
        box_into(mb, P0 + n * 0.001, ex, ey, n, w - 2 * frame, inner_h, 0.002, mat=mat)


# ---------------------------------------------------------------------------------------------------------------------
# Object level

def apply_mods(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev)
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)
    return ob


def solidify(ob, thick, offset=-1.0, rim=True):
    m = ob.modifiers.new("solid", 'SOLIDIFY')
    m.thickness = thick
    m.offset = offset
    m.use_rim = rim
    m.use_even_offset = True
    return apply_mods(ob)


def bevel_mod(ob, width=0.004, segments=2, angle=30.0):
    m = ob.modifiers.new("bevel", 'BEVEL')
    m.width = width
    m.segments = segments
    m.limit_method = 'ANGLE'
    m.angle_limit = math.radians(angle)
    m.use_clamp_overlap = True
    m.harden_normals = False
    return apply_mods(ob)


def mirror_y(ob):
    """Adds the mirror image (y -> -y) of the geometry to the same object."""
    m = ob.modifiers.new("mirror", 'MIRROR')
    m.use_axis[0] = False
    m.use_axis[1] = True
    m.use_axis[2] = False
    m.use_mirror_merge = False
    return apply_mods(ob)


def join(objs, name):
    objs = [o for o in objs if o is not None]
    base = objs[0]
    if len(objs) > 1:
        with bpy.context.temp_override(active_object=base, object=base, selected_editable_objects=objs,
                                       selected_objects=objs):
            bpy.ops.object.join()
    base.name = name
    base.data.name = name
    return base


def tri_count(ob):
    ob.data.calc_loop_triangles()
    return len(ob.data.loop_triangles)
