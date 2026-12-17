"""Foot jet: compact vectoring thruster clamped behind the heel of the LEFT foot.
Blender metres, mech component space. The right foot is the mirror (y -> -y)."""
import math
import bmesh
from mathutils import Vector, Matrix
from kit import Kit, frame, look, TAU

FY = 0.262                     # foot centre line (left foot, Blender +Y)
TOP = Vector((-0.200, FY, 0.212))
DIR = Vector((-0.45, 0.0, -0.89)).normalized()
LEN = 0.162


def thruster(k: Kit, M):
    S = 36
    k.lathe([(0.0, 0.0), (0.026, 0.0), (0.038, 0.004), (0.044, 0.012), (0.045, 0.020), (0.045, 0.032),
             (0.0485, 0.034), (0.0485, 0.042), (0.045, 0.044), (0.045, 0.066), (0.0485, 0.068), (0.0485, 0.076),
             (0.045, 0.078), (0.045, 0.086), (0.041, 0.090), (0.041, 0.116), (0.047, 0.118), (0.047, 0.126),
             (0.043, 0.128), (0.034, 0.130), (0.026, 0.133), (0.0, 0.133)], 'paint2', M, seg=S)
    for i in range(4):   # heat fins
        z = 0.093 + i * 0.0058
        k.ring([(0.041, z), (0.0545, z + 0.0006), (0.0545, z + 0.0022), (0.041, z + 0.0028)], 'metal', M, seg=S)
    for i in range(6):
        a = TAU * i / 6 + 0.25
        k.box((0.010, 0.004, 0.026), 'paint2', M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((0.048, 0, 0.103)),
              bevel=0.0008)
    for z in (0.038, 0.072, 0.122):
        for i in range(10):
            a = TAU * (i + 0.5) / 10
            r = 0.0485 if z < 0.1 else 0.047
            k.bolt(M @ Vector((r * math.cos(a), r * math.sin(a), z)),
                   (M.to_3x3() @ Vector((math.cos(a), math.sin(a), 0))).normalized(), 0.0018, 0.0014)
    # nozzle petals
    npet = 10
    for i in range(npet):
        a = TAU * i / npet
        off = 0.001 if i % 2 else 0.0
        w = TAU / npet * 0.62
        t = bmesh.new()
        rows = []
        for z, r in ((0.124, 0.0445 + off), (0.146, 0.0415 + off), (0.168, 0.0365 + off)):
            angs = [a - w + 2 * w * j / 3 for j in range(4)]
            rows.append(([t.verts.new(((r + 0.0022) * math.cos(q), (r + 0.0022) * math.sin(q), z)) for q in angs],
                         [t.verts.new((r * math.cos(q), r * math.sin(q), z)) for q in angs]))
        for q in range(len(rows) - 1):
            (o0, i0), (o1, i1) = rows[q], rows[q + 1]
            for j in range(3):
                t.faces.new([o0[j], o0[j + 1], o1[j + 1], o1[j]])
                t.faces.new([i0[j + 1], i0[j], i1[j], i1[j + 1]])
            t.faces.new([o0[0], o1[0], i1[0], i0[0]])
            t.faces.new([o1[-1], o0[-1], i0[-1], i1[-1]])
        (o0, i0), (o1, i1) = rows[0], rows[-1]
        for j in range(3):
            t.faces.new([o0[j + 1], o0[j], i0[j], i0[j + 1]])
            t.faces.new([o1[j], o1[j + 1], i1[j + 1], i1[j]])
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        k.add(t, 'metal', M, bevel=0.0004, angle=50)
    k.ring([(0.012, 0.1335), (0.032, 0.1335), (0.032, 0.1365), (0.012, 0.1365)], 'glow', M, seg=S)
    k.lathe([(0.0, 0.132), (0.013, 0.132), (0.013, 0.138), (0.008, 0.150), (0.002, 0.158), (0.0, 0.158)], 'dark', M,
            seg=24)
    for i in range(8):
        a = TAU * i / 8
        k.box((0.020, 0.0012, 0.006), 'dark', M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((0.023, 0, 0.139)) @
              Matrix.Rotation(math.radians(25), 4, 'X'), bevel=0, seg=1)


def build(k: Kit):
    M = look(TOP, TOP + DIR, (-1, 0, 0))    # local +X points backwards (away from the heel)
    thruster(k, M)
    exit_c = M @ Vector((0, 0, 0.168))
    # armoured cowl over the back of the thruster (faceted, 4 facets over 200 deg)
    prof = [(0.0465, 0.004), (0.054, 0.004), (0.058, 0.010), (0.058, 0.044), (0.0555, 0.047), (0.0555, 0.051),
            (0.058, 0.054), (0.058, 0.080), (0.053, 0.088), (0.0465, 0.088)]
    half = math.radians(100)
    k.add(Kit.sector_bm(prof, -half, half, 4), 'paint', M, bevel=0.0012, angle=20)
    for i in range(4):
        a = -half + (i + 0.5) * (2 * half / 4)
        rr = 0.058 * math.cos(math.radians(25)) + 0.0004
        n = (M.to_3x3() @ Vector((math.cos(a), math.sin(a), 0))).normalized()
        for z in (0.016, 0.075):
            k.bolt(M @ Vector((rr * math.cos(a), rr * math.sin(a), z)), n, 0.0022, 0.0016)
        if i in (1, 2):
            c = M @ Vector((rr * math.cos(a), rr * math.sin(a), 0.0285))
            up = (M.to_3x3() @ Vector((0, 0, -1))).normalized()
            k.louvre(frame(c + n * 0.0008, n, up.cross(n)), 0.020, 0.028, 4, depth=0.006)
    # spur fin on the back of the cowl
    Mf = M @ Matrix(((1, 0, 0, 0), (0, 0, -1, 0.003), (0, 1, 0, 0), (0, 0, 0, 1)))
    k.plate([(0.056, 0.012), (0.082, 0.004), (0.092, 0.012), (0.068, 0.060), (0.056, 0.078)], 0.006, 'paint', Mf,
            border=0.005, gw=0.002, gd=0.0008)
    # clamp yoke: two cheek plates either side of the heel + a cross bar behind the ankle
    for s in (1, -1):
        y = FY + 0.076 * s
        Mc = frame((-0.168, y, 0.150), (0, s, 0), (1, 0, 0))
        poly = [(-0.050, -0.052), (0.030, -0.052), (0.046, -0.020), (0.046, 0.034), (0.020, 0.058), (-0.050, 0.058),
                (-0.062, 0.030), (-0.062, -0.030)]
        k.plate(poly, 0.010, 'paint2', Mc, border=0.007, gw=0.0025, chamfer=0.002)
        if s > 0:
            k.boss_plate(frame((-0.172, y + 0.010, 0.152), (0, 1, 0), (0, 0, 1)), R=0.030, mat='paint', thick=0.006)
        else:
            k.bolt_row((-0.205, y - 0.010, 0.120), (-0.205, y - 0.010, 0.185), 3, (0, -1, 0), 0.0028, 0.002)
        # arm from cheek to thruster clamp band
        p0 = Vector((-0.212, y, 0.150))
        p1 = M @ Vector((0.0, 0.050 * s, 0.040))
        k.strut(p0, p1, 0.012)
    k.ring([(0.0455, 0.030), (0.0505, 0.031), (0.0505, 0.047), (0.0455, 0.048)], 'metal', M, seg=36)
    k.box((0.014, 0.150, 0.012), 'paint2', Matrix.Translation((-0.150, FY, 0.104)), bevel=0.002)
    for y in (FY - 0.05, FY + 0.05):
        k.bolt((-0.157, y, 0.104), (-1, 0, 0), 0.003, 0.0022)
    # fuel canister on the outer cheek + ribbed feed hose into the thruster cap
    cy = FY + 0.096
    Mt = frame((-0.120, cy, 0.112), (-0.55, 0, 0.62))
    k.lathe([(0.0, 0.0), (0.010, 0.0), (0.014, 0.004), (0.016, 0.010), (0.016, 0.060), (0.014, 0.066), (0.010, 0.070),
             (0.0, 0.070)], 'paint', Mt, seg=24)
    for z in (0.018, 0.035, 0.052):
        k.ring([(0.0158, z - 0.003), (0.0175, z - 0.002), (0.0175, z + 0.002), (0.0158, z + 0.003)], 'dark', Mt, seg=24)
    k.lathe([(0.0, 0.068), (0.007, 0.068), (0.007, 0.078), (0.0, 0.078)], 'brass', Mt, seg=12)
    tip = Mt @ Vector((0, 0, 0.078))
    cap = M @ Vector((0.0, 0.020, 0.004))
    k.tube([tip, tip + Vector((-0.012, 0.0, 0.012)), cap + Vector((0.01, 0.01, 0.02)), cap], 0.0055, 'dark', seg=10,
           ribs=0.18, pitch=0.008)
    k.lathe([(0, 0), (0.008, 0), (0.008, 0.007), (0, 0.007)], 'brass', frame(cap, (M.to_3x3() @ Vector((0, 0, -1)))),
            seg=10)
    # gimbal actuator from the inner cheek to the nozzle ring
    k.piston((-0.205, FY - 0.072, 0.118), M @ Vector((-0.010, -0.046, 0.115)), 0.0042, xhint=(0, 0, 1))
    k.piston((-0.205, FY + 0.072, 0.118), M @ Vector((-0.010, 0.046, 0.115)), 0.0042, xhint=(0, 0, 1))
    # status light on the cowl top
    k.lathe([(0, 0), (0.005, 0), (0.005, 0.003), (0.0035, 0.005), (0, 0.0055)], 'glow',
            frame(M @ Vector((0.03, 0.0, -0.001)), M.to_3x3() @ Vector((0, 0, -1))), seg=12)
    return {'Nozzle': (exit_c, DIR.copy())}
