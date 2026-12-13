# as_15_pa_rig_bodies.py - puts CR_Airship's physics bodies and alive joints INTO PA_Airship (Talal 2026-12-13: "make the
# bodies as the physics asset and then import in control rig"; his pick: everything in PA_Airship). The table is
# as_rig_bodies.py (shared with as_12's BODIES_FROM_PA mode, which then imports PA_Airship instead of spawning bodies).
#
# What changes in PA_Airship (nothing else does: Hull with its 119 deck / prop / stairs boxes, Helm, Helm_Wheel, ChainFwd
# and the winches are left exactly as they are and checked unchanged):
#   * the 21 rig part bodies are rebuilt with the rig's boxes (part AABBs from Saved/Airship/part_bounds.json, no pad):
#     Thruster_* = pod + nozzle (the Thruster_*_Nozzle body is merged in), SearchLight_* = post + head (SearchLight_*_Head
#     merged in), Turbine_* nacelle, Turbine_*_Rod, Rudder, Cannon_* carriage, Cannon_*_Barrel. A box that would start
#     inside a Hull box (the Wreck now collides with the real deck) is trimmed out of it by up to AS15_TRIM_MAX_CM / _FRAC;
#     past that it is left whole and flagged 'ignore_hull' (as_12 adds Disable Collision Between Hull and that part in
#     the Wreck). Every body stays KINEMATIC (SK_Airship's physics asset: the C++ never simulates the mesh); the rig makes
#     the parts Simulated. Mass override, damping and CCD = the Wreck's values (the Fx solver overrides its own);
#     CollisionReponse Enabled (Wreck: PhysicsOnly; game: deck and hit traces as before), CollisionTraceFlag
#     UseSimpleAsComplex as as_11.
#   * 21 constraints = the Fx solver's joints (child -> parent): frames at the child bone (bw_03 / FConstraintInstance
#     SnapTransformsToDefault), limits from the old rig's own joint data (Saved/Airship/rig_physics_before.json, written
#     by as_15a BEFORE as_12 is re-run) or, without that file, from the strength formula in as_rig_bodies (flagged WARN:
#     the conversion inside Make Articulation Joint Data is unconfirmed). Drives stay off in the asset: the rig sets them.
#     They do nothing for the game (the mesh never simulates).
#   * PA_Airship: 35 bodies / 159 shapes / 119 on Hull / 0 constraints -> 27 / 159 / 119 / 21.
# Writes Saved/Airship/pa_rig_bodies.json (final boxes, centres of mass, trims, ignore_hull, joint limits and their
# source) for as_12 and as_13, and Saved/Airship/as_15_pa_rig_bodies.json (the report).
#
# Route (all verified on PA_Burrower / PA_Airship before): PhysicsToolsets.PhysicsAssetToolset through ToolsetRegistry
# (RemoveConstraint, RemoveBody, AddBody, SetBox, SetBodyPhysicsMode, AddConstraint, GetBodyShapes, GetConstraints) and
# ToolsetLibrary.set_object_properties on the new SkeletalBodySetup / PhysicsConstraintTemplate objects (bw_03: it keeps
# the template's DefaultProfile in sync, which is what is saved and what Instantiate From Physics Asset reads).
# Backup of PA_Airship first (Saved/Airship/backup_r3/<stamp>_as_15); saves PA_Airship only; nothing on a FAIL.
#
# Order on the PC (Docs/Airship/RIG_PHYSICS_ASSET.md):
#   as_15a (AS15A_TAG 'before', old rig) -> as_15 (this) -> as_12_reuse (BODIES_FROM_PA) -> as_15a ('after': diff)
#   -> as_13 -> as_93. After any as_11 (+ as_92) rebuild of PA_Airship, run this again.
# Run:  Docs/Airship/scripts/harness/inbox.sh 15 Docs/Airship/scripts/ue/as_15_pa_rig_bodies.py 600
import importlib, json, math, os, sys, time, traceback  # unreal = inbox namespace

exec(open(os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'Docs/Airship/scripts/ue/as_9x_r3lib.py')).read())


def _as15_module():
    import importlib, json, math, os, sys, time, traceback  # local: the inbox namespace is shared between scripts
    g = globals()
    W = os.path.abspath(unreal.Paths.project_dir())
    d = os.path.join(W, 'Docs/Airship/scripts/ue')
    if d not in sys.path:
        sys.path.insert(0, d)
    import as_rig_bodies as RB
    importlib.reload(RB)

    SOFT_LIMITS = g.pop('AS15_SOFT_LIMITS', 'auto')      # 'auto': the dump if present, else the formula (WARN);
                                                         # 'dump': FAIL without it; 'formula': ignore the dump
    TRIM_CLEARANCE_CM = g.pop('AS15_TRIM_CLEARANCE_CM', 0.5)
    TRIM_MAX_CM = g.pop('AS15_TRIM_MAX_CM', 10.0)
    TRIM_MAX_FRAC = g.pop('AS15_TRIM_MAX_FRAC', 0.25)
    # parts that must keep colliding with the deck in the Wreck (limp cannons rest on it, posts stand on the gantry):
    # never 'ignore_hull' for these, a FAIL instead when they cannot be trimmed clear
    MUST_REST_KINDS = g.pop('AS15_MUST_REST_KINDS', ('carriage', 'barrel', 'light'))
    PA_OBJ = R3_PA + '.PA_Airship'
    R = r3_report('as_15_pa_rig_bodies')
    TOL = 0.05

    def o(tag, msg):
        r3_o(R, tag, msg)

    def tool(fn, **kw):
        return r3_tool(fn, PhysicsAsset=PA_OBJ, **kw)

    def children(pa, cls_path):
        cls = unreal.load_class(None, cls_path)
        pp, out = pa.get_path_name(), {}
        for ob in unreal.ObjectIterator(cls):
            try:
                ou = ob.get_outer()
                if ou is not None and ou.get_path_name() == pp:
                    out[ob.get_path_name()] = ob
            except Exception:  # noqa: BLE001
                pass
        return out

    def getp(ob, names):
        raw = unreal.ToolsetLibrary.get_object_properties(ob, names)
        return json.loads(raw) if raw else {}

    def setp(ob, dct):
        return bool(unreal.ToolsetLibrary.set_object_properties(ob, json.dumps(dct)))

    def enum_is(v, num, word):
        if isinstance(v, bool) or v is None:
            return False
        if isinstance(v, (int, float)):
            return int(v) == num
        return word.lower() in str(v).lower()

    def main():
        if r3_pie():
            o('FAIL', 'PIE is running: nothing done')
            return
        eal = unreal.EditorAssetLibrary
        sk = eal.load_asset(R3_SK)
        pa = eal.load_asset(R3_PA)
        if pa is None or sk is None or r3_pth(sk.get_editor_property('physics_asset')) != PA_OBJ:
            o('FAIL', 'PA_Airship missing or not SK_Airship\'s physics asset')
            return
        pb_path = os.path.join(R3_SAVED, 'part_bounds.json')
        try:
            pb = json.load(open(pb_path))['bones']
        except Exception as e:  # noqa: BLE001
            o('FAIL', '%s not readable (%r): run as_09_part_bounds_blender.py (headless Blender) first' % (pb_path, e))
            return
        plan = RB.part_box_plan(pb, 0.0)
        miss = sorted(set(b for v in plan.values() for s in v for b in s[3] if b not in pb) |
                      set(b for b, _ in RB.rig_parts() if b not in plan))
        o('PASS' if not miss else 'FAIL', '21 rig parts planned from part_bounds.json%s' % ('' if not miss else '; missing %s' % miss))
        if miss:
            return

        # rest pose: every rig bone world-aligned (a component-space box = a bone-local box moved by the bone position)
        pose = unreal.AnimPoseExtensions.get_reference_pose(sk.get_editor_property('skeleton'))
        G = {}
        bad = []
        for b, _ in RB.rig_bodies():
            t = unreal.AnimPoseExtensions.get_ref_bone_pose(pose, b, unreal.AnimPoseSpaces.WORLD)
            G[b] = (t.translation.x, t.translation.y, t.translation.z)
            if abs(abs(t.rotation.w) - 1.0) > 1e-5:
                bad.append(b)
        o('PASS' if not bad else 'FAIL', 'rig bones world-aligned at rest%s' % ('' if not bad else ': NOT %s' % bad))
        if bad:
            return

        # soft limits: the old rig's own joint data if as_15a dumped it
        dump_path = os.path.join(R3_SAVED, 'rig_physics_before.json')
        dump = None
        if SOFT_LIMITS != 'formula' and os.path.exists(dump_path):
            try:
                dump = json.load(open(dump_path))
            except Exception as e:  # noqa: BLE001
                o('WARN', '%s unreadable: %r' % (dump_path, e))
        limits = {}
        n_dump = 0
        for child, parent, maker, drive, lin in RB.fx_joints():
            lim = None
            if dump:
                key = '%s/%s' % (child, RB.fx_joint_component_name(child))
                parsed = ((dump.get('components') or {}).get(key) or {}).get('parsed')
                lim = RB.profile_limits_from_jointdata(RB.lookup(parsed, 'JointData'))
                if lim is not None:
                    n_dump += 1
            if lim is None:
                lim = RB.profile_limits(maker, lin)
            limits[child] = lim
        if n_dump == 21:
            o('PASS', 'joint limits: all 21 copied from the old rig\'s joint data (%s)' % dump_path)
        elif SOFT_LIMITS == 'dump':
            o('FAIL', 'joint limits: only %d of 21 in %s (AS15_SOFT_LIMITS dump): run as_15a with AS15A_TAG before on the '
                      'OLD CR_Airship first' % (n_dump, dump_path))
            return
        else:
            o('WARN', 'joint limits: %d of 21 from the old rig, the rest from the strength formula (stiffness (2 pi f)^2, '
                      'damping 2 zeta 2 pi f): UNCONFIRMED for soft limits; as_15a after / as_13 will show the difference' % n_dump)

        names0 = sorted(str(n) for n in (tool('GetBodyNames') or []))
        if 'Hull' not in names0:
            o('FAIL', 'PA_Airship has no Hull body (%s): run as_11 + as_92 first' % names0)
            return
        before = dict((b, r3_body_shapes(b)) for b in names0)
        cons0 = tool('GetConstraints') or []
        o('INFO', 'before: %d bodies, %d shapes, %d on Hull, %d constraints' % (
            len(names0), sum(len(v) for v in before.values()), len(before['Hull']), len(cons0)))
        keep = ['Hull'] + [b for b in RB.GAMEPLAY_ONLY if b in names0]
        R['data']['before'] = {'bodies': names0, 'constraints': len(cons0)}

        # Hull boxes as obstacles (Hull bone at the origin, world-aligned: body space = component space)
        hb = G['Hull']
        if max(abs(x) for x in hb) > 0.01:
            o('FAIL', 'Hull bone rest %s is not at the origin' % [round(x, 3) for x in hb])
            return
        nonbox = sorted(n for n, s in before['Hull'].items() if 'box' not in s['type'].lower())
        if nonbox:
            o('WARN', 'Hull shapes that are not boxes are not used as trim obstacles: %s' % nonbox)
        obst = [RB.obb([s['center'][i] + hb[i] for i in range(3)], s['ext'], s['rot']) for s in before['Hull'].values()
                if 'box' in s['type'].lower()]
        final = {}
        for bone, kind in RB.rig_parts():
            ignore = False
            cut_log = {}
            trimmed = []
            for name, mn, mx, members in plan[bone]:
                pen = max([RB.aabb_obb_penetration(mn, mx, ob) for ob in obst] or [0.0])
                if pen <= 1e-4:
                    trimmed.append((name, mn, mx, members))
                    continue
                tmn, tmx, cuts, ok = RB.trim_out_of(mn, mx, obst, TRIM_CLEARANCE_CM, TRIM_MAX_CM, TRIM_MAX_FRAC)
                cut_log[name] = {'penetration_cm': round(pen, 2), 'cuts_cm': dict((k, round(v, 2)) for k, v in cuts.items()),
                                 'trimmed': ok}
                if ok:
                    trimmed.append((name, tmn, tmx, members))
                else:
                    trimmed.append((name, mn, mx, members))
                    ignore = True
            if ignore and kind in MUST_REST_KINDS:
                o('FAIL', '%s (%s) starts inside the deck and cannot be trimmed clear within %.0f cm / %.0f %%: %s. It must keep '
                          'colliding with the deck in the Wreck; raise AS15_TRIM_MAX_CM or fix by hand' % (
                              bone, kind, TRIM_MAX_CM, 100 * TRIM_MAX_FRAC, cut_log))
            elif cut_log:
                o('INFO', '%s: %s%s' % (bone, cut_log, '; the Wreck will ignore its collision with the Hull body' if ignore else ''))
            final[bone] = {'kind': kind, 'ignore_hull': ignore, 'cuts': cut_log,
                           'boxes': [{'name': n, 'min': [round(x, 3) for x in a], 'max': [round(x, 3) for x in b_],
                                      'members': m} for n, a, b_, m in trimmed],
                           'com': [round(x, 3) for x in RB.boxes_com(trimmed)]}
        if R['counts'].get('FAIL'):
            return

        talal0 = r3_talal_state()
        r3_close_editors([R3_PA, R3_SK, R3_CR])
        if r3_backup(R, [R3_PA], 'as_15') is None:
            return

        # clear: every constraint, the merged bodies, the 21 part bodies (rebuilt below)
        for c in cons0:
            tool('RemoveConstraint', Bone1Name=r3_kget(c, 'Bone1Name'), Bone2Name=r3_kget(c, 'Bone2Name'))
        rm = [b for b in RB.MERGED_BODIES + [p for p, _ in RB.rig_parts()] if b in names0]
        for b in rm:
            tool('RemoveBody', BoneName=b)
        left = tool('GetConstraints') or []
        o('PASS' if not left else 'FAIL', 'removed %d constraints and %d bodies (%d merged), %d constraints left' % (
            len(cons0), len(rm), len([b for b in RB.MERGED_BODIES if b in names0]), len(left)))
        if left:
            return

        # bodies
        bset0 = children(pa, '/Script/Engine.SkeletalBodySetup')
        for bone, kind in RB.rig_parts():
            tool('AddBody', BoneName=bone)
            bp_ = G[bone]
            for bx in final[bone]['boxes']:
                mn, mx = bx['min'], bx['max']
                c = [0.5 * (mn[i] + mx[i]) - bp_[i] for i in range(3)]
                e = [mx[i] - mn[i] for i in range(3)]
                tool('SetBox', BoneName=bone, ShapeName=bx['name'], Center={'X': c[0], 'Y': c[1], 'Z': c[2]},
                     Rotation={'Pitch': 0.0, 'Yaw': 0.0, 'Roll': 0.0}, ExtentX=e[0], ExtentY=e[1], ExtentZ=e[2])
                bx['centre_local'] = [round(x, 3) for x in c]
                bx['size'] = [round(x, 3) for x in e]
        new_b = dict((k, v) for k, v in children(pa, '/Script/Engine.SkeletalBodySetup').items() if k not in bset0)
        bobj = {}
        for ob in new_b.values():
            bn = str(r3_kget(getp(ob, ['BoneName']), 'BoneName'))
            bobj[bn] = ob
        props = {}
        for bone, kind in RB.rig_parts():
            mv, mass, ld, ad = RB.WRECK_KIND[kind]
            want = {'CollisionTraceFlag': RB.CTF_USE_SIMPLE_AS_COMPLEX, 'CollisionReponse': RB.BODY_COLLISION_ENABLED,
                    'PhysicsType': RB.PHYS_KINEMATIC,
                    'DefaultInstance': {'bOverrideMass': True, 'MassInKgOverride': mass, 'LinearDamping': ld,
                                        'AngularDamping': ad, 'bUseCCD': kind in RB.WRECK_CCD_KINDS}}
            props[bone] = want
            ob = bobj.get(bone)
            if ob is None:
                o('FAIL', 'new body object for %s not found (%d new objects)' % (bone, len(new_b)))
                continue
            if not setp(ob, want):
                o('FAIL', 'set_object_properties on body %s returned False' % bone)
        for bone, _ in RB.rig_parts():          # last toolset edit per body: Kinematic + the asset refresh (bw_03)
            tool('SetBodyPhysicsMode', BoneName=bone, Mode=RB.PHYS_KINEMATIC)

        # constraints (child = Bone1, parent = Bone2), frames at the child bone; all bones world-aligned
        cset0 = children(pa, '/Script/Engine.PhysicsConstraintTemplate')
        for child, parent, maker, drive, lin in RB.fx_joints():
            tool('AddConstraint', Bone1Name=child, Bone2Name=parent)
        new_c = dict((k, v) for k, v in children(pa, '/Script/Engine.PhysicsConstraintTemplate').items() if k not in cset0)
        cobj = {}
        for ob in new_c.values():
            di = r3_kget(getp(ob, ['DefaultInstance']), 'DefaultInstance') or {}
            cobj[(str(r3_kget(di, 'ConstraintBone1')), str(r3_kget(di, 'ConstraintBone2')))] = ob
        jrec = {}
        for child, parent, maker, drive, lin in RB.fx_joints():
            ob = cobj.get((child, parent))
            if ob is None:
                o('FAIL', 'new constraint %s -> %s not found (%d new objects)' % (child, parent, len(new_c)))
                continue
            lim = limits[child]
            pos2 = [G[child][i] - G[parent][i] for i in range(3)]
            prof = {'bDisableCollision': True}
            prof.update(RB.to_json_enums({k: v for k, v in lim.items() if k != 'source'}))
            dct = {'DefaultInstance': {
                'JointName': child, 'ConstraintBone1': child, 'ConstraintBone2': parent,
                'Pos1': {'X': 0.0, 'Y': 0.0, 'Z': 0.0}, 'PriAxis1': {'X': 1.0, 'Y': 0.0, 'Z': 0.0},
                'SecAxis1': {'X': 0.0, 'Y': 1.0, 'Z': 0.0},
                'Pos2': {'X': pos2[0], 'Y': pos2[1], 'Z': pos2[2]}, 'PriAxis2': {'X': 1.0, 'Y': 0.0, 'Z': 0.0},
                'SecAxis2': {'X': 0.0, 'Y': 1.0, 'Z': 0.0},
                'AngularRotationOffset': {'Pitch': 0.0, 'Yaw': 0.0, 'Roll': 0.0},
                'ProfileInstance': prof}}
            if not setp(ob, dct):
                o('FAIL', 'set_object_properties on constraint %s -> %s returned False' % (child, parent))
            jrec[child] = {'parent': parent, 'maker': maker, 'drive_in_rig': drive, 'linear_limit_cm': lin,
                           'profile': prof, 'source': lim.get('source'), 'pos2': [round(x, 3) for x in pos2]}

        # ---------------------------------------------------------------------------------- verify
        names1 = sorted(str(n) for n in (tool('GetBodyNames') or []))
        after = dict((b, r3_body_shapes(b)) for b in names1)
        want_names = sorted(set(names0) - set(RB.MERGED_BODIES))
        o('PASS' if names1 == want_names else 'FAIL', '%d bodies%s' % (len(names1), '' if names1 == want_names else
                                                                     ' (want %s)' % want_names))
        changed = [b for b in keep if after.get(b) != before.get(b)]
        o('PASS' if not changed else 'FAIL', 'Hull (%d shapes, stairs included) and %s unchanged%s' % (
            len(after.get('Hull', {})), [b for b in keep if b != 'Hull'], '' if not changed else ': CHANGED %s' % changed))
        worst = 0.0
        for bone, _ in RB.rig_parts():
            got = after.get(bone, {})
            for bx in final[bone]['boxes']:
                s = got.get(bx['name'])
                if s is None:
                    worst = 1e9
                    o('FAIL', '%s: box %s missing (has %s)' % (bone, bx['name'], sorted(got)))
                    continue
                dv = max([abs(s['center'][i] - bx['centre_local'][i]) for i in range(3)] +
                         [abs(s['ext'][i] - bx['size'][i]) for i in range(3)] + [abs(x) for x in s['rot']])
                worst = max(worst, dv)
            if len(got) != len(final[bone]['boxes']):
                o('FAIL', '%s has %d shapes (want %d)' % (bone, len(got), len(final[bone]['boxes'])))
        o('PASS' if worst <= TOL else 'FAIL', 'rig part boxes read back within %.3f cm (tol %.2f)' % (worst, TOL))
        modes = {}
        for b in names1:
            m = str(tool('GetBodyPhysicsMode', BoneName=b))
            modes[m] = modes.get(m, 0) + 1
        o('PASS' if all('kinematic' in k.lower() or k == '1' for k in modes) else 'FAIL',
          'physics modes %s (want all Kinematic: the mesh never simulates; the rig makes the parts Simulated)' % modes)
        bad_p = []
        for bone, want in props.items():
            ob = bobj.get(bone)
            if ob is None:
                continue
            got = getp(ob, ['CollisionReponse', 'PhysicsType', 'DefaultInstance'])
            di = r3_kget(got, 'DefaultInstance') or {}
            wd = want['DefaultInstance']
            ok = (enum_is(r3_kget(got, 'CollisionReponse'), 0, 'enabled') and enum_is(r3_kget(got, 'PhysicsType'), 1, 'kinematic')
                  and r3_kget(di, 'bOverrideMass') is True and RB.same_scalar(r3_kget(di, 'MassInKgOverride'), wd['MassInKgOverride'])
                  and RB.same_scalar(r3_kget(di, 'LinearDamping'), wd['LinearDamping'])
                  and RB.same_scalar(r3_kget(di, 'AngularDamping'), wd['AngularDamping'])
                  and bool(r3_kget(di, 'bUseCCD')) == wd['bUseCCD'])
            if not ok:
                bad_p.append((bone, {k: r3_kget(di, k) for k in ('bOverrideMass', 'MassInKgOverride', 'LinearDamping',
                                                                   'AngularDamping', 'bUseCCD')},
                              r3_kget(got, 'CollisionReponse'), r3_kget(got, 'PhysicsType')))
        o('PASS' if not bad_p else 'FAIL', 'body settings read back (mass override, damping, CCD, collision Enabled, '
          'Kinematic) on %d of 21%s' % (21 - len(bad_p), '' if not bad_p else ': %s' % bad_p[:4]))
        cons = tool('GetConstraints') or []
        pairs = sorted((str(r3_kget(c, 'Bone1Name')), str(r3_kget(c, 'Bone2Name'))) for c in cons)
        wantp = sorted((c, p) for c, p, _, _, _ in RB.fx_joints())
        o('PASS' if pairs == wantp else 'FAIL', '%d constraints%s' % (len(pairs), '' if pairs == wantp else
                                                                    ' (want %s)' % wantp))
        bad_c = []
        for child, rec in jrec.items():
            ob = cobj.get((child, rec['parent']))
            di = r3_kget(getp(ob, ['DefaultInstance']), 'DefaultInstance') or {}
            pi = r3_kget(di, 'ProfileInstance') or {}
            p2 = r3_kget(di, 'Pos2') or {}
            errs = []
            if max(abs(float(r3_kget(p2, k, 0.0)) - rec['pos2'][i]) for i, k in enumerate('XYZ')) > TOL:
                errs.append('Pos2 %s' % p2)
            if r3_kget(pi, 'bDisableCollision') is not True:
                errs.append('bDisableCollision %s' % r3_kget(pi, 'bDisableCollision'))
            for grp in ('ConeLimit', 'TwistLimit', 'LinearLimit'):
                gw, gg = rec['profile'].get(grp, {}), r3_kget(pi, grp) or {}
                for k, v in gw.items():
                    gv = r3_kget(gg, k)
                    if isinstance(v, bool):
                        good = gv is v
                    elif isinstance(v, int) and not isinstance(v, bool) and k.endswith('Motion'):
                        good = enum_is(gv, v, {0: 'free', 1: 'limited', 2: 'locked'}[v])
                    else:
                        good = RB.same_scalar(gv, v)
                    if not good:
                        errs.append('%s.%s %s (want %s)' % (grp, k, gv, v))
            if errs:
                bad_c.append((child, errs[:4]))
        o('PASS' if not bad_c else 'FAIL', 'constraint frames and limits read back on %d of 21%s' % (
            21 - len(bad_c), '' if not bad_c else ': %s' % bad_c[:3]))
        nsh = sum(len(v) for v in after.values())
        counts = (len(names1), nsh, len(after.get('Hull', {})), len(pairs))
        o('PASS' if counts == RB.PA_RIG else 'WARN', 'PA_Airship now %d bodies / %d shapes / %d on Hull / %d constraints '
          '(want %s; other numbers mean PA_Airship was not the round 3 one)' % (counts + (RB.PA_RIG,)))
        ign = [b for b, v in final.items() if v['ignore_hull']]
        o('INFO', 'Wreck will ignore Hull collision for %s; trimmed: %s' % (ign or 'no part', dict(
            (b, v['cuts']) for b, v in final.items() if v['cuts'] and not v['ignore_hull']) or 'none'))
        R['data'].update({'bodies': final, 'joints': jrec, 'counts': counts})
        if R['counts'].get('FAIL'):
            o('WARN', '%d FAIL: NOT saved (restart the editor without saving before a re-run)' % R['counts']['FAIL'])
            return
        with open(os.path.join(R3_SAVED, 'pa_rig_bodies.json'), 'w') as f:
            json.dump({'written': time.strftime('%Y-%m-%d %H:%M:%S'), 'bodies': final, 'joints': jrec,
                       'pa_counts': counts, 'soft_limits_from_dump': n_dump}, f, indent=1)
        o('PASS', 'wrote Saved/Airship/pa_rig_bodies.json (as_12 and as_13 read it)')
        r3_save(R, [R3_PA])
        r3_check_talal(R, talal0)
        o('INFO', 'NEXT: as_12_reuse.py (BODIES_FROM_PA), then as_15a with AS15A_TAG = "after", then as_13 and as_93')

    def run():
        try:
            main()
        except Exception:  # noqa: BLE001
            o('FAIL', 'as_15 crashed: %s' % traceback.format_exc())
        r3_finish(R)
    return run


_as15_module()()
