# as_15a_rig_physics_dump.py - dumps every physics component of CR_Airship (solvers, bodies, joints) as the rig holds them
# after Construction, on a throw-away rig instance (as_13's route: no PIE, no world), and with AS15A_TAG = 'after' diffs
# them against the 'before' dump. It is the check that moving the bodies into PA_Airship (as_15 + as_12 BODIES_FROM_PA)
# kept the rig the same: shapes, mass, damping, movement and collision type, CCD, joint limits, drives, no-collision pairs.
#
#   AS15A_TAG = 'before'   run on the OLD CR_Airship (before as_12 is re-run): writes Saved/Airship/rig_physics_before.json.
#                          as_15 copies the old joints' limits from it (exact, no unit conversion to guess).
#   AS15A_TAG = 'after'    run on the NEW CR_Airship: writes rig_physics_after.json and compares. Differences that the
#                          move makes on purpose are INFO (see EXPECTED below); any other difference is a FAIL.
# Component content is read with URigHierarchy's component-content getter (tried by name; the report lists the
# hierarchy's component methods when none is found, then the dump has keys only and the diff compares names and counts).
# Changes nothing on disk except the two JSON files and the report (the test instance dirties CR_Airship in memory only,
# as with as_13: do not save the rig afterwards in this editor session).
# Run:  (set the tag in a one-line wrapper or prepend it)  AS15A_TAG = 'before'
#   Docs/Airship/scripts/harness/inbox.sh 15a Docs/Airship/scripts/ue/as_15a_rig_physics_dump.py 300
# Burrower: the same script works on CR_Burrower with AS15A_RIG = '/Game/Assets/Enemies/Burrower/CR_Burrower' and
# AS15A_PREFIX = 'burrower_' (the EXPECTED rules below are the airship's: pass AS15A_EXPECTED = [] there).
import importlib, json, os, re, sys, time, traceback  # unreal = inbox namespace


def _as15a_module():
    import importlib, json, os, re, sys, time, traceback
    g = globals()
    W = os.path.abspath(unreal.Paths.project_dir())
    d = os.path.join(W, 'Docs/Airship/scripts/ue')
    if d not in sys.path:
        sys.path.insert(0, d)
    import as_cr_helpers as H
    importlib.reload(H)
    import as_rig_bodies as RB
    importlib.reload(RB)

    TAG = g.pop('AS15A_TAG', 'before')
    RIG = g.pop('AS15A_RIG', H.RIG_PATH)
    PREFIX = g.pop('AS15A_PREFIX', 'rig_physics_')
    SAVED = os.path.join(os.path.abspath(unreal.Paths.project_saved_dir()), 'Airship')
    os.makedirs(SAVED, exist_ok=True)
    # (component key regex, field path regex, why) - differences the move to PA_Airship makes on purpose
    lights_thr = '(Thruster_(FL|FR|RL|RR)|SearchLight_(AftL|MidL|MidR|FwdC))'
    EXPECTED = g.pop('AS15A_EXPECTED', [
        (r'^Hull/PhysicsBody$', r'(?i)collision', 'Wreck Hull = the real deck (119 PA_Airship boxes), not the pads + slabs'),
        (r'^Hull/PhysicsBody_2$', r'(?i)collision', 'Fx Hull: PA_Airship\'s deck boxes instead of a 50 cm sphere '
                                                    '(kinematic, NoCollision: no effect)'),
        (r'^%s/PhysicsBody(_2)?$' % lights_thr, r'(?i)collision\.(boxes|spheres|capsules)', 'pod + nozzle / post + head: '
                                                                                         'two boxes instead of one'),
        (r'/PhysicsBody(_2)?$', r'(?i)collision\.boxes\[\d+\]\.name', 'shape names are PA_Airship\'s'),
        (r'/PhysicsBody(_2)?$', r'(?i)collision\.(boxes|spheres|capsules)\[\d+\]\.(tm|extents)', 'boxes trimmed out of the '
                                                                                              'deck (pa_rig_bodies.json cuts)'),
        (r'/PhysicsBody_2$', r'(?i)(benableccd|bodydata\.benableccd)', 'Fx bodies inherit the Wreck\'s CCD flag from the PA '
                                                                       '(the Fx solver does not allow CCD)'),
        (r'/PhysicsJoint(_2)?$', r'(?i)(parentoffset|childoffset|bautocalculate|extraparentoffset|extrachildoffset)',
         'joint frames come from the PA constraint frames (child bone origin) instead of auto offsets'),
        (r'/PhysicsBody$', r'(?i)nocollisionbodies', 'Wreck: Disable Collision Between Hull and parts listed ignore_hull '
                                                     'in pa_rig_bodies.json'),
        (r'/PhysicsBody(_2)?$', r'(?i)(material|friction|restitution)', 'PA default physical material'),
    ])

    R = {'name': 'as_15a_rig_physics_dump_' + TAG, 'lines': [], 'counts': {'PASS': 0, 'FAIL': 0, 'WARN': 0, 'INFO': 0},
         'data': {}}

    def o(tag, msg):
        R['counts'][tag] = R['counts'].get(tag, 0) + 1
        R['lines'].append('%s: %s' % (tag, msg))
        print('%s: %s' % (tag, msg))

    def content_getter(h):
        for nm in ('get_component_content', 'get_component_content_as_string', 'get_component_content_as_text',
                   'get_component_as_string', 'export_component'):
            fn = getattr(h, nm, None)
            if fn is not None:
                return nm, fn
        return None, None

    def dump():
        if H.pie_running():
            o('FAIL', 'PIE running')
            return None
        rig = unreal.EditorAssetLibrary.load_asset(RIG)
        if rig is None:
            o('FAIL', '%s not found' % RIG)
            return None
        inst = H.make_test_instance(rig)
        inst.set_absolute_and_delta_time(0.0, 1.0 / 60.0)
        if not inst.execute(H.EV_CONSTRUCTION):
            o('FAIL', 'Construction returned False')
        h = inst.get_hierarchy()
        nm, fn = content_getter(h)
        if fn is None:
            meths = sorted(m for m in dir(h) if 'component' in m.lower())
            o('WARN', 'no component-content getter on RigHierarchy; component methods: %s. Keys only (add the right name '
                      'to content_getter())' % meths)
            R['data']['hierarchy_component_methods'] = meths
        else:
            o('INFO', 'component content via RigHierarchy.%s' % nm)
        comps = {}
        for ck in h.get_all_component_keys():
            ek = ck.get_editor_property('element_key')
            key = '%s/%s' % (str(ek.get_editor_property('name')), str(ck.get_editor_property('name')))
            rec = {}
            if fn is not None:
                try:
                    raw = fn(ck)
                    raw = raw if isinstance(raw, str) else str(raw)
                    rec['raw'] = raw
                    rec['parsed'] = RB.parse_ue_text(raw) if raw.strip().startswith('(') else raw
                except Exception as e:  # noqa: BLE001
                    rec['error'] = repr(e)
            comps[key] = rec
        kinds = {}
        for k in comps:
            c = k.split('/', 1)[1]
            kinds[c] = kinds.get(c, 0) + 1
        o('INFO', '%d components after Construction: %s' % (len(comps), sorted(kinds.items())))
        errs = [k for k, v in comps.items() if 'error' in v]
        if errs:
            o('WARN', 'content read failed on %d components, e.g. %s: %s' % (len(errs), errs[0], comps[errs[0]]['error']))
        out = {'tag': TAG, 'rig': RIG, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'content_api': nm, 'components': comps}
        with open(os.path.join(SAVED, PREFIX + TAG + '.json'), 'w') as f:
            json.dump(out, f, indent=1)
        o('PASS', 'wrote Saved/Airship/%s%s.json' % (PREFIX, TAG))
        return out

    def expected_why(key, path):
        for kre, pre, why in EXPECTED:
            if re.search(kre, key) and re.search(pre, path):
                return why
        return None

    def compare(a, b):
        ka, kb = set(a['components']), set(b['components'])
        o('PASS' if ka == kb else 'FAIL', 'component keys: %d before, %d after%s' % (
            len(ka), len(kb), '' if ka == kb else '; only before %s; only after %s' % (sorted(ka - kb)[:12], sorted(kb - ka)[:12])))
        if not a.get('content_api') or not b.get('content_api'):
            o('WARN', 'no component content in one of the dumps: keys compared only; as_13 is the behaviour check')
            return
        n_exp, n_bad = 0, 0
        report = {}
        for k in sorted(ka & kb):
            pa_, pb_ = a['components'][k].get('parsed'), b['components'][k].get('parsed')
            if pa_ is None or pb_ is None:
                continue
            diffs = RB.diff_flat(RB.flatten(pa_), RB.flatten(pb_))
            if not diffs:
                continue
            bad, exp = [], []
            for path, va, vb in diffs:
                why = expected_why(k, path)
                (exp if why else bad).append((path, va, vb, why))
            n_exp += len(exp)
            n_bad += len(bad)
            report[k] = {'unexpected': bad[:40], 'expected': exp[:40]}
            if bad:
                o('FAIL', '%s: %d unexpected difference(s), e.g. %s' % (k, len(bad), ['%s: %s -> %s' % x[:3] for x in bad[:4]]))
            if exp:
                o('INFO', '%s: %d expected difference(s) (%s)' % (k, len(exp), sorted(set(x[3] for x in exp))))
        R['data']['diff'] = report
        o('PASS' if not n_bad else 'FAIL', 'rig physics after vs before: %d unexpected, %d expected differences' % (n_bad, n_exp))
        if RIG == H.RIG_PATH:
            nocoll_check(a, b)

    def nocoll_refs(dump_):
        """{component key: set of bone names its no-collision fields name} for the Wreck bodies (plain PhysicsBody)"""
        out = {}
        for k, v in dump_['components'].items():
            if not k.endswith('/PhysicsBody') or not isinstance(v.get('parsed'), dict):
                continue
            out[k] = set(str(x) for path, x in RB.flatten(v['parsed']).items()
                         if re.search(r'(?i)nocollision', path) and re.search(r'(?i)elementkey\.name$', path))
        return out

    def nocoll_check(a, b):
        """The Wreck may only gain Hull <-> ignore_hull pairs. Anything else is PA_Airship's collision-disable table
        (written for its 21 constraints) leaking into the Wreck through Instantiate: then a searchlight or nacelle
        would fall through the deck after death. Fix: clear those pairs in the PA editor (Collision > Enable Collision
        on each pair) or make as_12 re-enable them; see RIG_PHYSICS_ASSET.md open check 4."""
        try:
            ign = set(b_ for b_, v in json.load(open(os.path.join(SAVED, 'pa_rig_bodies.json')))['bodies'].items()
                      if v.get('ignore_hull'))
        except Exception as e:  # noqa: BLE001
            o('WARN', 'Wreck no-collision check skipped: pa_rig_bodies.json unreadable (%s)' % e)
            return
        ra, rb = nocoll_refs(a), nocoll_refs(b)
        bad = []
        for k in sorted(rb):
            bone_ = k.split('/', 1)[0]
            for added in sorted(rb[k] - ra.get(k, set())):
                pair = {bone_, added}
                if not ('Hull' in pair and (pair - {'Hull'}) <= ign):
                    bad.append('%s -> %s' % (bone_, added))
        R['data']['wreck_nocollision_added'] = {k: sorted(rb[k] - ra.get(k, set())) for k in rb if rb[k] - ra.get(k, set())}
        if bad:
            o('FAIL', 'Wreck bodies gained no-collision pairs that are not Hull <-> ignore_hull: %s (PA_Airship\'s '
                      'collision-disable table leaks into the Wreck: RIG_PHYSICS_ASSET.md open check 4)' % bad[:12])
        else:
            o('PASS', 'Wreck no-collision pairs: only Hull <-> ignore_hull added (%s)' % (sorted(ign) or 'none'))

    def main():
        cur = dump()
        if cur is None or TAG != 'after':
            return
        p = os.path.join(SAVED, PREFIX + 'before.json')
        if not os.path.exists(p):
            o('FAIL', '%s missing: the before dump must be taken on the OLD rig' % p)
            return
        compare(json.load(open(p)), cur)

    def run():
        try:
            main()
        except Exception:  # noqa: BLE001
            o('FAIL', 'as_15a crashed: %s' % traceback.format_exc())
        with open(os.path.join(SAVED, R['name'] + '.json'), 'w') as f:
            json.dump(R, f, indent=1, default=str)
        print('RESULT: %s %s' % ('PASS' if not R['counts'].get('FAIL') else 'FAIL', R['counts']))
    return run


_as15a_module()()
