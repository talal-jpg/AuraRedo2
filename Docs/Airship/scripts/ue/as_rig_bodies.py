# as_rig_bodies.py - ONE table for the airship rig's physics bodies and joints, shared by
#   as_15_pa_rig_bodies.py  (writes them into PA_Airship, the mesh's physics asset) and
#   as_12_control_rig.py    (CR_Airship imports PA_Airship with Instantiate From Physics Asset, BODIES_FROM_PA mode)
#   as_15a_rig_physics_dump.py / as_13_cr_eval.py (checks).
# Plain Python: no `unreal` import, so it can be tested offline (python3 -B Docs/Airship/scripts/ue/test_as_rig_bodies.py).
#
# Decided 2026-12-13 (Talal: "everything in PA_Airship"): the rig's bodies live in PA_Airship next to the deck / hit boxes.
#  * PA_Airship is SK_Airship's physics asset (the walkable deck and the hit boxes; C++ AAirshipPawn keeps the mesh
#    QueryOnly and never simulates it), so every body stays Physics Type KINEMATIC there. The rig switches the parts to
#    Simulated itself (Set Physics Body Movement Mode), as the Burrower rig does with PA_Burrower.
#  * One body per bone, so the rig's two solvers share them:
#      Wreck (death, owner Hull): imports the bodies WITHOUT joints (bEnableJoints False), keeps PA_Airship's mass,
#        damping, CCD and collision (CollisionReponse Enabled -> PhysicsOnly); its 10 limp joints stay Spawn Physics
#        Joint nodes in the rig (a physics asset holds one joint per bone pair, and those pairs carry the alive joints).
#        Its Hull body is now the real deck (the 119 hull + stairs boxes) instead of the cannon pads + deck slabs.
#      Fx (alive wobble, owner root): imports bodies AND the 21 joints of this file (limits from PA_Airship), then the rig
#        sets NoCollision, its own damping / mass, and the joint drives (Set Physics Joint Drive Properties, from the
#        rig's drive makers: Instantiate turns "use skeletal animation" off when it imports drives, and these drives must
#        follow the animated control pose).
#  * Bodies that the rig had as one box over two bones become one PA body with two boxes: Thruster_* = pod + nozzle
#    (the Thruster_*_Nozzle body is merged into it), SearchLight_* = post + head (SearchLight_*_Head merged). Part boxes
#    use the rig's sizes (part AABBs, no pad; as_11 padded them by 2 cm). Boxes that start inside the deck are trimmed
#    out of it (trim_out_of) or, when that would cut too much, the Wreck stops that part colliding with the Hull body.
# Values below are the ones as_12 used until 2026-12-13 (sessions 1-3 + validation): change them HERE only.
import math

PODS = ['FL', 'FR', 'RL', 'RR']
FANS = ['L', 'R']
CANNONS = ['L1', 'L2', 'R1', 'R2']
LIGHTS = ['AftL', 'MidL', 'MidR', 'FwdC']

# kind -> (movement in the solver, mass kg, linear damping 1/s, angular damping 1/s)
WRECK_KIND = {'hull': ('Kinematic', 1.0, 0.0, 0.0), 'thruster': ('Simulated', 4.0, 0.05, 0.3),
              'turbine': ('Simulated', 6.0, 0.05, 0.3), 'rudder': ('Simulated', 3.0, 0.05, 0.3),
              'rod': ('Simulated', 1.0, 0.05, 0.3),
              'carriage': ('Simulated', 3.0, 0.1, 0.5), 'barrel': ('Simulated', 2.0, 0.1, 0.5),
              'light': ('Simulated', 1.0, 0.05, 0.3)}
FX_KIND = {'hull': ('Kinematic', 1.0, 0.0, 0.0), 'thruster': ('Simulated', 4.0, 0.0, 0.5),
           'turbine': ('Simulated', 6.0, 0.0, 0.5), 'rod': ('Simulated', 1.0, 0.0, 0.3),
           'rudder': ('Simulated', 3.0, 0.0, 0.5), 'carriage': ('Simulated', 5.0, 0.0, 0.5),
           'barrel': ('Simulated', 3.0, 0.0, 0.3), 'light': ('Simulated', 1.0, 0.1, 0.3)}
WRECK_CCD_KINDS = ('thruster', 'turbine', 'rod', 'rudder', 'light')   # as_12 V2: fast break-off parts

# Make Articulation Joint Data makers: name -> (AngularLimit deg (X twist, Y swing1, Z swing2; <0 free, 0 locked),
#                                              SoftStrength Hz, SoftDampingRatio)
JOINT_MAKERS = {
    'C_WLimpCarriage': ((30, 20, 20), (3, 3, 3), (0.8, 0.8, 0.8)),
    'C_WLimpBarrel': ((30, 30, 30), (3, 3, 3), (0.8, 0.8, 0.8)),
    'C_FJThruster': ((1, 1, 1), (6, 6, 6), (1, 1, 1)),          # R7 (was 3)
    'C_FJTurbine': ((3, 12, 3), (10, 10, 10), (1, 1, 1)),       # R1: Y = swing1 = the yaw stop
    'C_FJPost': ((4, 4, 4), (6, 6, 6), (1, 1, 1)),
    'C_FJRod': ((10, 10, 10), (4, 4, 4), (0.7, 0.7, 0.7)),
}
CARRIAGE_LINEAR_LIMIT_CM = 80.0     # Fx carriage joint: linear X/Y/Z Limited, 80 cm sphere (recoil slide)

# enum values (PhysicsCore ChaosEngineInterface.h; EngineTypes / BodySetupEnums)
ACM = {'ACM_Free': 0, 'ACM_Limited': 1, 'ACM_Locked': 2}
LCM = {'LCM_Free': 0, 'LCM_Limited': 1, 'LCM_Locked': 2}
PHYS_DEFAULT, PHYS_KINEMATIC, PHYS_SIMULATED = 0, 1, 2
BODY_COLLISION_ENABLED, BODY_COLLISION_DISABLED = 0, 1
CTF_USE_SIMPLE_AS_COMPLEX = 2

# PA_Airship after as_11 + as_92 (round 3): 35 bodies / 159 shapes / 119 on Hull / 0 constraints.
# After as_15 (the 4 nozzle and 4 head bodies merged into their parents, same boxes): 27 / 159 / 119 / 21.
PA_ROUND3 = (35, 159, 119, 0)
PA_RIG = (27, 159, 119, 21)
MERGED_BODIES = ['Thruster_%s_Nozzle' % p for p in PODS] + ['SearchLight_%s_Head' % L for L in LIGHTS]
GAMEPLAY_ONLY = ['Helm', 'Helm_Wheel', 'ChainFwd', 'Winch_Aft', 'Winch_Fwd']   # in PA_Airship, not in the rig


def rig_bodies():
    """[(bone, kind)] of the 22 rig bodies, in as_12's spawn order (both solvers use the same bones)."""
    out = [('Hull', 'hull')]
    out += [('Thruster_' + p, 'thruster') for p in PODS]
    for s in FANS:
        out += [('Turbine_' + s, 'turbine'), ('Turbine_%s_Rod' % s, 'rod')]
    out.append(('Rudder', 'rudder'))
    for c in CANNONS:
        out += [('Cannon_' + c, 'carriage'), ('Cannon_%s_Barrel' % c, 'barrel')]
    out += [('SearchLight_' + L, 'light') for L in LIGHTS]
    return out


def rig_parts():
    """the 21 simulated rig bodies (everything but the kinematic Hull)"""
    return [b for b in rig_bodies() if b[1] != 'hull']


def wreck_joints():
    """[(child, parent, maker)] the Wreck's limp joints, spawned by the rig (not in PA_Airship). Carriage joints keep
    collision with the Hull body (as_12 deviation 11): the rig sets their JointData.bDisableCollision False."""
    out = []
    for c in CANNONS:
        cb = 'Cannon_' + c
        out += [(cb, 'Hull', 'C_WLimpCarriage'), (cb + '_Barrel', cb, 'C_WLimpBarrel')]
    for s in FANS:
        out.append(('Turbine_%s_Rod' % s, 'Turbine_' + s, 'C_WLimpBarrel'))
    return out


def fx_joints():
    """[(child, parent, joint maker or None = default joint data, drive maker, linear limit cm or None)], as_12's order.
    Default joint data (FRigPhysicsJointData()): angular free on all three axes, linear locked, collision off."""
    out = []
    for p in PODS:
        out.append(('Thruster_' + p, 'Hull', 'C_FJThruster', 'C_FDrvThruster', None))
    for s in FANS:
        out.append(('Turbine_' + s, 'Hull', 'C_FJTurbine', 'C_FDrvTurbine', None))
        out.append(('Turbine_%s_Rod' % s, 'Turbine_' + s, 'C_FJRod', 'C_FDrvRod', None))
    out.append(('Rudder', 'Hull', None, 'C_FDrvRudder', None))
    for c in CANNONS:
        out.append(('Cannon_' + c, 'Hull', None, 'C_FDrvCarriage', CARRIAGE_LINEAR_LIMIT_CM))
        out.append(('Cannon_%s_Barrel' % c, 'Cannon_' + c, None, 'C_FDrvBarrel', None))
    for L in LIGHTS:
        out.append(('SearchLight_' + L, 'Hull', 'C_FJPost', 'C_FDrvPost', None))
    return out


def fx_joint_component_name(child, overrides=None):
    """Name of the Fx joint component on `child` after Construction: the Wreck spawns its limp joints first, so a second
    joint on the same bone is PhysicsJoint_2 (RigHierarchy FName(Name, 3); as_13 t_components saw 21 PhysicsJoint +
    10 PhysicsJoint_2 with the old graph). overrides: {child: name} if the PC check finds other names."""
    if overrides and child in overrides:
        return overrides[child]
    return 'PhysicsJoint_2' if child in set(j[0] for j in wreck_joints()) else 'PhysicsJoint'


# ------------------------------------------------------------------------------------------------- boxes
def aabb(pb, bones, pad=0.0):
    """union AABB (component space cm) of part_bounds.json bones, padded on every side"""
    mn, mx = [1e9] * 3, [-1e9] * 3
    for b in bones:
        for i in range(3):
            mn[i] = min(mn[i], pb[b]['min'][i])
            mx[i] = max(mx[i], pb[b]['max'][i])
    return [x - pad for x in mn], [x + pad for x in mx]


def part_box_plan(pb, pad=0.0):
    """{bone: [(shape name, min_cs, max_cs, [part_bounds bones])]} for the 21 rig parts. Shape names are as_11's.
    Old rig boxes for comparison: Fx thruster = AABB(pod + nozzle bone), Wreck thruster = AABB(pod), searchlight =
    AABB(post + head), the rest one AABB each as below."""
    plan = {}

    def box(name, bones):
        mn, mx = aabb(pb, bones, pad)
        return (name, mn, mx, list(bones))

    for p in PODS:
        t = 'Thruster_' + p
        nz = [t + '_Nozzle'] + ['%s_Petal%02d' % (t, k) for k in range(12)]
        plan[t] = [box(t + '_Pod', [t]), box(t + '_NozzleBox', [b for b in nz if b in pb])]
    for s in FANS:
        t = 'Turbine_' + s
        plan[t] = [box(t + '_Nacelle', [t, t + '_Rotor'])]
        plan[t + '_Rod'] = [box(t + '_Rod_Box', [t + '_Rod'])]
    plan['Rudder'] = [box('Rudder_Blade', ['Rudder'])]
    for c in CANNONS:
        b = 'Cannon_' + c
        plan[b] = [box(b + '_Carriage', [b, b + '_Quoin', b + '_Wheel_FL', b + '_Wheel_FR', b + '_Wheel_BL',
                                         b + '_Wheel_BR'])]
        plan[b + '_Barrel'] = [box(b + '_BarrelBox', [b + '_Barrel'])]
    for L in LIGHTS:
        b = 'SearchLight_' + L
        plan[b] = [box(b + '_Post', [b]), box(b + '_HeadBox', [b + '_Head'])]
    return plan


def box_volume(mn, mx):
    return max(0.0, mx[0] - mn[0]) * max(0.0, mx[1] - mn[1]) * max(0.0, mx[2] - mn[2])


def boxes_com(boxes):
    """volume-weighted centre of [(name, mn, mx, ...)] axis-aligned boxes = the body's centre of mass (uniform density,
    which is how the solver spreads MassOverride over the shapes)"""
    vt, c = 0.0, [0.0, 0.0, 0.0]
    for b in boxes:
        v = box_volume(b[1], b[2])
        vt += v
        for i in range(3):
            c[i] += v * 0.5 * (b[1][i] + b[2][i])
    return [x / vt for x in c] if vt > 0 else [0.0, 0.0, 0.0]


# ------------------------------------------------------------------------------------------------- oriented boxes


def rot_axes(pitch, yaw, roll):
    """X, Y, Z axes of an FRotator (rows of FRotationTranslationMatrix, bw_03 _rot_axes)"""
    sp, cp = math.sin(math.radians(pitch)), math.cos(math.radians(pitch))
    sy, cy = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    sr, cr = math.sin(math.radians(roll)), math.cos(math.radians(roll))
    return ((cp * cy, cp * sy, sp),
            (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
            (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))


def obb(center, ext_full, rot=(0.0, 0.0, 0.0)):
    """(centre, half extents, axes) from a PA box (centre, full extents, (pitch, yaw, roll))"""
    return (list(center), [0.5 * e for e in ext_full], rot_axes(*rot))


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def obb_interval(o, axis):
    c, h, ax = o
    m = _dot(c, axis)
    r = sum(h[i] * abs(_dot(ax[i], axis)) for i in range(3))
    return m - r, m + r


def aabb_obb_penetration(mn, mx, o):
    """SAT: 0.0 when the AABB and the OBB do not overlap, else the smallest overlap depth over the 15 axes (cm)"""
    a = obb([0.5 * (mn[i] + mx[i]) for i in range(3)], [mx[i] - mn[i] for i in range(3)])
    axes = [list(x) for x in a[2]] + [list(x) for x in o[2]]
    for i in range(3):
        for j in range(3):
            c = _cross(a[2][i], o[2][j])
            n = math.sqrt(_dot(c, c))
            if n > 1e-6:
                axes.append([x / n for x in c])
    best = 1e18
    for ax in axes:
        a0, a1 = obb_interval(a, ax)
        b0, b1 = obb_interval(o, ax)
        ov = min(a1, b1) - max(a0, b0)
        if ov <= 0.0:
            return 0.0
        best = min(best, ov)
    return best


def trim_out_of(mn, mx, obstacles, clearance=0.5, max_cut_cm=10.0, max_cut_frac=0.25, iterations=64):
    """Shrinks the axis-aligned box (mn, mx) until it overlaps none of the obstacle OBBs (+clearance), cutting each time
    the face along the world axis with the smallest projected overlap (a projection gap on one axis separates the two
    boxes). Returns (mn, mx, cuts, ok): cuts = {'x-': cm, ...}; ok False when a cut would pass max_cut_cm and
    max_cut_frac of that side (then the caller keeps the box as it was and lets the part ignore the obstacle body)."""
    mn, mx = list(mn), list(mx)
    size0 = [mx[i] - mn[i] for i in range(3)]
    cuts = {}
    names = ('x', 'y', 'z')
    for _ in range(iterations):
        hit = None
        for o in obstacles:
            if aabb_obb_penetration(mn, mx, o) > 1e-4:
                hit = o
                break
        if hit is None:
            return mn, mx, cuts, True
        best = None
        for i in range(3):
            axis = [0.0, 0.0, 0.0]
            axis[i] = 1.0
            b0, b1 = obb_interval(hit, axis)
            # cut from below (raise mn) so that mn >= b1 + clearance, or from above (lower mx) so that mx <= b0 - clearance
            up = b1 + clearance - mn[i]
            down = mx[i] - (b0 - clearance)
            for amt, side in ((up, '-'), (down, '+')):
                if amt > 0 and (best is None or amt < best[0]):
                    best = (amt, i, side)
        if best is None:
            return mn, mx, cuts, False
        amt, i, side = best
        key = names[i] + side
        total = cuts.get(key, 0.0) + amt
        if total > max(max_cut_cm, max_cut_frac * size0[i]) or amt >= (mx[i] - mn[i]) - 1.0:
            return mn, mx, cuts, False
        cuts[key] = total
        if side == '-':
            mn[i] += amt
        else:
            mx[i] -= amt
    return mn, mx, cuts, False


# ------------------------------------------------------------------------------------------------- joint limits
def _motion(deg):
    return 'ACM_Free' if deg < 0 else ('ACM_Locked' if deg == 0 else 'ACM_Limited')


def strength_to_spring(strength_hz, damping_ratio, extra_damping=0.0):
    """PhysicsControl strength -> (stiffness, damping): omega = 2 pi f, stiffness = omega^2, damping = 2 zeta omega + extra
    (PhysicsControlHelpers.h:58-68, as research_control_rig.md reads it for the drives). UNCONFIRMED for the soft LIMITS
    of Make Articulation Joint Data (RigPhysicsJointExecution.cpp:202-337): as_15 uses the values the old rig really had
    (rig_physics_before.json from as_15a) whenever that file has them, and this formula only as a fallback."""
    w = 2.0 * math.pi * float(strength_hz)
    return w * w, 2.0 * float(damping_ratio) * w + float(extra_damping)


def profile_limits(maker, linear_limit_cm=None):
    """PA ConstraintProfile limits for one joint, from a Make Articulation Joint Data maker (or None = default joint
    data: angular free, linear locked). Returns {'ConeLimit': {...}, 'TwistLimit': {...}, 'LinearLimit': {...}} with
    enum NAMES (ACM_*/LCM_*) and 'source'."""
    if maker is None:
        cone = {'Swing1Motion': 'ACM_Free', 'Swing2Motion': 'ACM_Free'}
        twist = {'TwistMotion': 'ACM_Free'}
    else:
        lim, soft, ratio = JOINT_MAKERS[maker]
        k_t, d_t = strength_to_spring(soft[0], ratio[0])
        k_s, d_s = strength_to_spring(max(soft[1], soft[2]), max(ratio[1], ratio[2]))
        cone = {'Swing1Motion': _motion(lim[1]), 'Swing2Motion': _motion(lim[2]),
                'Swing1LimitDegrees': float(max(lim[1], 0)), 'Swing2LimitDegrees': float(max(lim[2], 0)),
                'bSoftConstraint': soft[1] > 0 or soft[2] > 0, 'Stiffness': k_s, 'Damping': d_s}
        twist = {'TwistMotion': _motion(lim[0]), 'TwistLimitDegrees': float(max(lim[0], 0)),
                 'bSoftConstraint': soft[0] > 0, 'Stiffness': k_t, 'Damping': d_t}
    if linear_limit_cm:
        lin = {'XMotion': 'LCM_Limited', 'YMotion': 'LCM_Limited', 'ZMotion': 'LCM_Limited', 'Limit': float(linear_limit_cm)}
    else:
        lin = {'XMotion': 'LCM_Locked', 'YMotion': 'LCM_Locked', 'ZMotion': 'LCM_Locked', 'Limit': 0.0}
    return {'ConeLimit': cone, 'TwistLimit': twist, 'LinearLimit': lin, 'source': 'formula' if maker else 'default'}


CONE_FIELDS = ('Swing1Motion', 'Swing2Motion', 'Swing1LimitDegrees', 'Swing2LimitDegrees', 'bSoftConstraint', 'Stiffness',
               'Damping', 'Restitution', 'ContactDistance', 'bMaintainProjection')
TWIST_FIELDS = ('TwistMotion', 'TwistLimitDegrees', 'bSoftConstraint', 'Stiffness', 'Damping', 'Restitution',
                'ContactDistance')
LINEAR_FIELDS = ('XMotion', 'YMotion', 'ZMotion', 'Limit', 'bSoftConstraint', 'Stiffness', 'Damping', 'Restitution',
                 'ContactDistance')


def profile_limits_from_jointdata(jd):
    """The old rig's own FRigPhysicsJointData (parsed from as_15a's dump: keys as in the export text) -> the same limit
    dicts as profile_limits(); FConeConstraint / FTwistConstraint / FLinearConstraint are the engine types the PA uses too,
    so the fields copy 1:1. Returns None if the dump lacks them."""
    if not isinstance(jd, dict):
        return None
    g = lambda d, k: lookup(d, k)  # noqa: E731
    cone, twist, lin = g(jd, 'ConeConstraint'), g(jd, 'TwistConstraint'), g(jd, 'LinearConstraint')
    if not all(isinstance(x, dict) for x in (cone, twist, lin)):
        return None

    def pick(src, fields):
        out = {}
        for f in fields:
            v = lookup(src, f)
            if v is None:
                continue
            out[f] = v
        return out
    return {'ConeLimit': pick(cone, CONE_FIELDS), 'TwistLimit': pick(twist, TWIST_FIELDS),
            'LinearLimit': pick(lin, LINEAR_FIELDS), 'source': 'old rig (as_15a dump)'}


def to_json_enums(d):
    """enum names -> the ints set_object_properties takes (as bw_03 does); bool / float strings -> values"""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out[k] = to_json_enums(v)
        elif isinstance(v, str) and v in ACM:
            out[k] = ACM[v]
        elif isinstance(v, str) and v in LCM:
            out[k] = LCM[v]
        elif isinstance(v, str) and v in ('True', 'False'):
            out[k] = v == 'True'
        elif isinstance(v, str):
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
        else:
            out[k] = v
    return out


# ------------------------------------------------------------------------------------------------- UE text
def parse_ue_text(s):
    """Unreal ExportText -> Python: '(A=1.0,B=(C=True),D=((X=1),(X=2)),E="s")' -> dict / list / str. Leaves scalars as
    strings (numbers, True/False, enum names); quoted strings lose their quotes."""
    s = s.strip()
    pos = [0]

    def ws():
        while pos[0] < len(s) and s[pos[0]] in ' \t\r\n':
            pos[0] += 1

    def scalar():
        ws()
        if pos[0] < len(s) and s[pos[0]] == '"':
            pos[0] += 1
            out = []
            while pos[0] < len(s) and s[pos[0]] != '"':
                if s[pos[0]] == '\\' and pos[0] + 1 < len(s):
                    pos[0] += 1
                out.append(s[pos[0]])
                pos[0] += 1
            pos[0] += 1
            return ''.join(out)
        start = pos[0]
        depth = 0
        while pos[0] < len(s):
            ch = s[pos[0]]
            if ch == '(':
                depth += 1
            elif ch == ')':
                if depth == 0:
                    break
                depth -= 1
            elif ch == ',' and depth == 0:
                break
            pos[0] += 1
        return s[start:pos[0]].strip()

    def value():
        ws()
        if pos[0] < len(s) and s[pos[0]] == '(':
            return group()
        return scalar()

    def group():
        pos[0] += 1  # (
        items = []
        is_dict = None
        while True:
            ws()
            if pos[0] >= len(s):
                break
            if s[pos[0]] == ')':
                pos[0] += 1
                break
            # key=value or a bare value
            j = pos[0]
            key = None
            while j < len(s) and (s[j].isalnum() or s[j] in '_[]'):
                j += 1
            if j < len(s) and s[j] == '=' and j > pos[0]:
                key = s[pos[0]:j]
                pos[0] = j + 1
            v = value()
            if is_dict is None:
                is_dict = key is not None
            items.append((key, v))
            ws()
            if pos[0] < len(s) and s[pos[0]] == ',':
                pos[0] += 1
        if is_dict:
            return dict((k if k is not None else '_%d' % i, v) for i, (k, v) in enumerate(items))
        return [v for _, v in items]

    return value()


def lookup(d, name, default=None):
    """case-insensitive key lookup in a parsed dict"""
    if not isinstance(d, dict):
        return default
    if name in d:
        return d[name]
    low = name.lower()
    for k, v in d.items():
        if str(k).lower() == low:
            return v
    return default


def flatten(v, path='', out=None):
    """nested dict / list -> {path: scalar string}"""
    if out is None:
        out = {}
    if isinstance(v, dict):
        for k in sorted(v):
            flatten(v[k], '%s.%s' % (path, k) if path else str(k), out)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            flatten(x, '%s[%d]' % (path, i), out)
    else:
        out[path] = v
    return out


def same_scalar(a, b, rel=1e-3, abs_=1e-3):
    if a == b:
        return True
    try:
        fa, fb = float(a), float(b)
        return abs(fa - fb) <= max(abs_, rel * max(abs(fa), abs(fb)))
    except (TypeError, ValueError):
        return str(a).strip('"').lower() == str(b).strip('"').lower()


def diff_flat(a, b):
    """[(path, a value or None, b value or None)] for every path whose values differ"""
    out = []
    for k in sorted(set(a) | set(b)):
        va, vb = a.get(k), b.get(k)
        if va is None or vb is None or not same_scalar(va, vb):
            out.append((k, va, vb))
    return out
