# bs_pie.py - beam splash PIE test (Docs/BeamSplash/PIE_RESULTS.md). Exec'd in the clone editor's inbox (pt_boot.py);
# it arms a Slate post-tick state machine, starts PIE on the open map and ends PIE when done. Nothing is saved.
#
# Globals set before exec (bs_pie_<mode>.py wrappers):
#   BS_RUN   label of the run (results in Saved/BeamSplash/pie/<BS_RUN>/)
#   BS_MODE  'standalone' | 'listen' (only checked: the play mode comes from the ini, set_play_mode.sh)
#   BS_PLAN  [{'shooter': 'server'|'client', 'hold': seconds, 'grabs': bool}, ...]; standalone = 'server'
#            optional per shot: 'aim' ('sentinel' default, 'ground', 'swing'), 'min_nb' (sentinels around the target),
#            'prefer' ('below' default: a target below the camera, the crosshair trace hits the ground behind it;
#            'above': above the camera, the sky behind it), 'grab_at' (preview grab, seconds of the hold),
#            'no_cast_impact' (the caster's impact frames off for the shot), 'zone_grab_at' (zone grab, seconds after
#            the relay, default 0.2: later lets every arc's particles be sampled before the pause)
#
# Per shot: aim the shooter's crosshair at a sentinel with others around it (server positions, camera feedback loop
# on the control rotation), wait for the beam to be ready, hold IA_RMB (Enhanced Input injection on the shooter's
# local player) for `hold` game seconds, release, then watch every PIE world for 3 s: AMyBeamSplashSphere (charge
# preview = IsFollowing, zone = not), AMyBeamSplashCueRelay (Radius, Center, ArcTargets) and NS_BeamSplashArc
# components (owned by the world settings; the first frames' BlueElectricBeam particle positions are kept, to check
# where each arc runs). Grabs (X window, Docs/BeamSplash/scripts/harness/xgrab_loop.sh) pause the
# game for the frame: one at 1.5 s of the hold (preview), one 0.2 s after the relay (zone + arcs).
# Keep-alive: players' Health back to max every 1 s (BP_VitalAttributesEffect). Game time is fixed at 30 fps.
import json, os, time, math, traceback

BS_DIR = os.path.join(os.path.abspath(unreal.Paths.project_saved_dir()), 'BeamSplash', 'pie', BS_RUN)
BS_GRAB = os.path.join(BS_DIR, 'xgrab')
os.makedirs(BS_GRAB, exist_ok=True)
BS_TL = unreal.ToolsetLibrary
BS_ENGINE = unreal.find_object(None, '/Engine/Transient.UnrealEdEngine_0')
BS_ORIG = json.loads(BS_TL.get_object_properties(BS_ENGINE, ['bUseFixedFrameRate', 'FixedFrameRate']))
BS_IA = unreal.load_asset('/Game/Level/PlayerInput/IA_RMB')
BS_ARC_NS = unreal.load_asset('/Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/NS_BeamSplashArc')
BS_VITAL = unreal.load_class(None, '/Game/Level/GAS/GameplayEffects/AttributeEffects/BP_VitalAttributesEffect.BP_VitalAttributesEffect_C')
BS_HEALTH = unreal.GameplayAttribute()
BS_HEALTH.import_text('(AttributeName="Health",Attribute=/Script/Aura.MyAttributeSet:Health,AttributeOwner="/Script/CoreUObject.Class\'/Script/Aura.MyAttributeSet\'")')
BS_MAXHEALTH = unreal.GameplayAttribute()
BS_MAXHEALTH.import_text('(AttributeName="MaxHealth",Attribute=/Script/Aura.MyAttributeSet:MaxHealth,AttributeOwner="/Script/CoreUObject.Class\'/Script/Aura.MyAttributeSet\'")')
BS_COOLDOWN = unreal.GameplayTag()
BS_COOLDOWN.import_text('(TagName="Ability.Cooldown.Beam")')
BS_POST_S = 3.0          # game seconds watched after the release
BS_SWING = 0.45          # game seconds before the release the aim moves from the ground onto the sentinel
BS_AIM_S = 0.6           # game seconds of aiming before the press
BS_FULL = 2.5            # UGA_Beam FullChargeTime
BS_R = 600.0             # Splash.Radius
BS_MIN = 0.1             # MinChargeSplashScale

BS = {'run': BS_RUN, 'mode': BS_MODE, 'plan': BS_PLAN, 'errors': [], 'events': [], 'shots': [], 'started': False,
      'done': False, 'requested': time.time(), 'phase': 'wait_pie', 'shot': -1, 'orig_engine': BS_ORIG,
      'keepalive': 0, 'restarts': [], 'grabs': []}
BS_S = {'seen': {}, 'next_ka': 0.0, 'shot': None, 'pause': None, 'last_t': None, 'warm': None}


def bs_err(where):
    if len(BS['errors']) < 80:
        BS['errors'].append('%s @%s: %s' % (where, BS.get('phase'), traceback.format_exc()[-700:]))


def bs_write():
    with open(os.path.join(BS_DIR, 'result.json.tmp'), 'w') as f:
        json.dump(BS, f, default=str, indent=1)
    os.replace(os.path.join(BS_DIR, 'result.json.tmp'), os.path.join(BS_DIR, 'result.json'))


def bs_v(v):
    return [round(v.x, 1), round(v.y, 1), round(v.z, 1)]


def bs_role(w):
    try:
        if unreal.SystemLibrary.is_standalone(w):
            return 'standalone'
        return 'server' if unreal.SystemLibrary.is_server(w) else 'client'
    except Exception:
        return '?'


def bs_worlds():
    try:
        return list(unreal.EditorLevelLibrary.get_pie_worlds(False))
    except Exception:
        return []


def bs_world_of(ws, who):
    for w in ws:
        r = bs_role(w)
        if who == 'server' and r in ('server', 'standalone'):
            return w
        if who == 'client' and r == 'client':
            return w
    return None


def bs_local_pc(w):
    try:
        for pc in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.PlayerController):
            if pc.is_local_controller():
                return pc
    except Exception:
        bs_err('local_pc')
    return None


def bs_subsystem(w):
    for s in unreal.ObjectIterator(unreal.EnhancedInputLocalPlayerSubsystem):
        try:
            lp = s.get_outer()
            if lp and lp.get_world() == w:
                return s
        except Exception:
            pass
    return None


def bs_ability(w, local=True):
    """A UGA_Beam instance in world w (instanced per actor) whose avatar's controller is local (local=True: the
    shooter's own machine) or remote (local=False: a client's copy on the server)."""
    for a in unreal.ObjectIterator(unreal.GA_Beam):
        try:
            if a.get_name().startswith('Default__') or a.get_world() != w:
                continue
            av = a.get_avatar_actor_from_actor_info()
            pc = av.get_controller() if av else None
            if pc and bool(pc.is_local_controller()) == local:
                return a
        except Exception:
            pass
    return None


def bs_asc(pawn):
    try:
        return unreal.AbilitySystemLibrary.get_ability_system_component(pawn)
    except Exception:
        return None


def bs_attr(asc, attr):
    try:
        r = asc.get_gameplay_attribute_value(attr)
        return float(r[0] if isinstance(r, tuple) else r)
    except Exception:
        return None


def bs_has_cooldown(ab):
    """The beam's cooldown (GE_BeamCooldown) still runs on the shooter's ability."""
    try:
        return float(ab.get_cooldown_time_remaining()) > 0.0
    except Exception:
        bs_err('cooldown')
        return False


def bs_sentinels(w, around):
    """[(key, point)] of the living sentinels (point = closest point on its capsule axis to `around`)."""
    try:
        r = unreal.MechSentinelCombatLibrary.find_sentinels_in_capsule(w, around, unreal.Rotator(0, 0, 0), 1.0e6, 1.0e6)
        hits = r[1] if isinstance(r, tuple) else []
        out = []
        for h in hits or []:
            out.append((h.get_editor_property('sentinel').export_text(), h.get_editor_property('impact_point'), h.get_editor_property('sentinel')))
        return out
    except Exception:
        bs_err('sentinels')
        return []


def bs_wrap(a):
    while a > 180.0:
        a -= 360.0
    while a < -180.0:
        a += 360.0
    return a


def bs_aim(w, target):
    """One step of the aim loop: the camera's view direction onto target (control rotation += the camera's error)."""
    pc = bs_local_pc(w)
    cam = unreal.GameplayStatics.get_player_camera_manager(w, 0)
    if not pc or not cam:
        return None
    cl = cam.get_camera_location()
    cr = cam.get_camera_rotation()
    want = unreal.MathLibrary.find_look_at_rotation(cl, target)
    ctrl = pc.get_control_rotation()
    dy = bs_wrap(want.yaw - cr.yaw)
    dp = bs_wrap(want.pitch - cr.pitch)
    # the camera manager keeps the control pitch in [0, 360): 340 is 20 degrees down
    pc.set_control_rotation(unreal.Rotator(roll=0.0, pitch=max(-80.0, min(80.0, bs_wrap(ctrl.pitch) + dp)), yaw=bs_wrap(ctrl.yaw + dy)))
    return math.hypot(dy, dp), want.pitch


def bs_pick_target(ws, shooter_w, radius, prefer='below'):
    """A sentinel 8..35 m from the shooter with the most other sentinels within `radius` (0.8 x the splash radius
    the planned hold gets), below the camera preferred (the crosshair trace then hits the ground behind it), or above
    it with prefer='above' (the sky behind it)."""
    sw = bs_world_of(ws, 'server')
    cam = unreal.GameplayStatics.get_player_camera_manager(shooter_w, 0)
    if not sw or not cam:
        return None
    cl = cam.get_camera_location()
    sents = bs_sentinels(sw, cl)
    best = None
    for key, p, h in sents:
        d = (p - cl).length()
        if d < 800.0 or d > 3500.0:
            continue
        # the camera's pitch range (the camera manager limits it): skip sentinels far above or below the view
        el = math.degrees(math.atan2(p.z - cl.z, max(1.0, math.hypot(p.x - cl.x, p.y - cl.y))))
        if el > 22.0 or el < -40.0:
            continue
        n = sum(1 for k2, p2, h2 in sents if k2 != key and (p2 - p).length() < max(radius, 150.0))
        below = (p.z < cl.z - 80.0)
        above = el > 4.0
        if prefer == 'above' and not above:
            continue
        score = n + (3 if (above if prefer == 'above' else below) else 0) - d / 3000.0
        if best is None or score > best[0]:
            best = (score, key, p, n, below, d, above)
    if best is None:
        return None
    return {'key': best[1], 'point': best[2], 'neighbours': best[3], 'below': best[4], 'dist': round(best[5]), 'above': best[6]}


def bs_target_point(ws, key, shooter_w):
    sw = bs_world_of(ws, 'server')
    cam = unreal.GameplayStatics.get_player_camera_manager(shooter_w, 0)
    if not sw or not cam:
        return None
    for k, p, h in bs_sentinels(sw, cam.get_camera_location()):
        if k == key:
            return p
    return None


def bs_near(w, center, radius):
    """Living sentinels whose capsule axis is within radius of center (the splash query's own sphere)."""
    try:
        r = unreal.MechSentinelCombatLibrary.find_sentinels_in_capsule(w, center, unreal.Rotator(0, 0, 0), radius, 0.0)
        hits = r[1] if isinstance(r, tuple) else []
        return [round((h.get_editor_property('impact_point') - center).length(), 1) for h in hits or []]
    except Exception:
        bs_err('near')
        return None


BS_ARC_EMITTER = 'BlueElectricBeam'
BS_ARC_ERRS = set()


def bs_arc_err(kind, msg):
    # one error per kind: a missing API would otherwise fill the error list every frame
    if kind not in BS_ARC_ERRS:
        BS_ARC_ERRS.add(kind)
        BS['errors'].append('arc %s: %s' % (kind, msg))


def bs_arc_particles(c, w):
    """The arc's BlueElectricBeam particle positions this frame, in world space. UE 5.8 has no
    UNiagaraComponent::GetNiagaraParticlePositions_DebugOnly any more, so this captures the component's current frame
    into a transient sim cache (UNiagaraSimCacheFunctionLibrary::CaptureNiagaraSimCacheImmediate, no advance) and reads
    its Position attribute. Rebasing off: a world-space emitter's positions stay world positions."""
    try:
        lib = unreal.NiagaraSimCacheFunctionLibrary
        sc = lib.create_niagara_sim_cache(w)
        params = unreal.NiagaraSimCacheCreateParameters()
        params.set_editor_property('allow_rebasing', False)
        # Python returns the captured cache, or None when the bool return is false (not running yet, or finished)
        r = lib.capture_niagara_sim_cache_immediate(sc, params, c)
        if isinstance(r, tuple):
            r = r[-1] if r[0] else None
        if not isinstance(r, unreal.NiagaraSimCache):
            return []
        sc = r
        names = [str(n) for n in sc.get_emitter_names()]
        em = BS_ARC_EMITTER if BS_ARC_EMITTER in names else next((n for n in names if BS_ARC_EMITTER in n), None)
        if em is None:
            bs_arc_err('emitter', 'no %s in the sim cache emitters %s' % (BS_ARC_EMITTER, names))
            return []
        return list(sc.read_position_attribute('Position', em, True, 0) or [])
    except Exception:
        bs_arc_err('capture', traceback.format_exc()[-600:])
        return []


def bs_arc_params(c):
    out = {}
    for n in ('Beam Start', 'Beam End'):
        for name in ('User.' + n, n):
            try:
                r = c.get_variable_vec3(name)
                v, valid = (r[0], r[1]) if isinstance(r, tuple) else (r, True)
                if valid:
                    out[n] = bs_v(v)
                    break
            except Exception:
                bs_arc_err('params', traceback.format_exc()[-400:])
    return out


def bs_scan(ws, t, rec):
    """Every splash object in every world this frame; first/last seen, extremes and samples go into rec['objs']."""
    objs = rec['objs']
    for w in ws:
        role = bs_role(w)
        try:
            for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.MyBeamSplashSphere) or []:
                k = '%s:%s' % (role, a.get_name())
                o = objs.get(k)
                fol = bool(a.is_following())
                rad = float(a.get_radius())
                op = float(a.get_opacity())
                if o is None:
                    o = objs[k] = {'kind': 'preview' if fol else 'zone', 'world': role, 'first': t, 'loc0': bs_v(a.get_actor_location()),
                                   'max_radius': 0.0, 'samples': []}
                o['last'] = t
                o['following'] = fol
                o['max_radius'] = max(o['max_radius'], rad)
                o['loc'] = bs_v(a.get_actor_location())
                if len(o['samples']) < 400:
                    o['samples'].append([round(t, 3), round(rad, 1), round(op, 4)])
            for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.MyBeamSplashCueRelay) or []:
                k = '%s:%s' % (role, a.get_name())
                o = objs.get(k)
                if o is None:
                    tg = a.get_editor_property('arc_targets')
                    inst = a.get_editor_property('cue_instigator')
                    o = objs[k] = {'kind': 'relay', 'world': role, 'first': t,
                                   'radius': round(float(a.get_editor_property('radius')), 2),
                                   'center': bs_v(a.get_editor_property('center')),
                                   'arc_targets': [bs_v(x) for x in tg],
                                   'cue_tag': a.get_editor_property('cue_tag').export_text(),
                                   'instigator': inst.get_name() if inst else None}
                    if role in ('server', 'standalone'):
                        o['sentinels_near_at_relay'] = bs_near(w, a.get_editor_property('center'), float(a.get_editor_property('radius')))
                o['last'] = t
            # UNiagaraFunctionLibrary::SpawnSystemAtLocation makes the component in the world settings actor
            comps = []
            for ws_actor in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.WorldSettings) or []:
                comps += list(ws_actor.get_components_by_class(unreal.NiagaraComponent) or [])
            for c in comps:
                try:
                    if c.get_asset() != BS_ARC_NS:
                        continue
                except Exception:
                    continue
                k = '%s:%s' % (role, c.get_name())
                o = objs.get(k)
                if o is None:
                    o = objs[k] = {'kind': 'arc', 'world': role, 'first': t, 'loc0': bs_v(c.get_world_location())}
                o['last'] = t
                o['active_last'] = bool(c.is_active())
                # the user parameters the cue gave it (Beam Start / Beam End, as stored on the component)
                if 'params' not in o:
                    o['params'] = bs_arc_params(c)
                # where the arc runs: its main ribbon's particles (world space), on its first frames that have some
                parts = o.setdefault('particles', [])
                if len(parts) < 3:
                    pts = bs_arc_particles(c, w)
                    if pts:
                        parts.append([round(t, 3), [bs_v(x) for x in pts[:240]]])
        except Exception:
            bs_err('scan')
    # gone = not seen this frame
    for k, o in objs.items():
        if o.get('last') != t and 'gone' not in o:
            o['gone'] = t


def bs_keep_alive(ws, t):
    if t < BS_S['next_ka']:
        return
    BS_S['next_ka'] = t + 1.0
    sw = bs_world_of(ws, 'server')
    if not sw:
        return
    try:
        for pc in unreal.GameplayStatics.get_all_actors_of_class(sw, unreal.PlayerController):
            p = pc.get_controlled_pawn()
            asc = bs_asc(p) if p else None
            if not asc:
                continue
            h, m = bs_attr(asc, BS_HEALTH), bs_attr(asc, BS_MAXHEALTH)
            if h is not None and m and h < m - 0.5 and h > 0.0:
                asc.apply_gameplay_effect_to_self(BS_VITAL, 1.0, asc.make_effect_context())
                BS['keepalive'] += 1
    except Exception:
        bs_err('keep_alive')


def bs_restart_missing(ws, t):
    """Listen: a client controller left without a pawn is restarted next to the host's pawn (once)."""
    if BS_MODE != 'listen' or t < 4.0:
        return
    sw = bs_world_of(ws, 'server')
    try:
        host = bs_local_pc(sw)
        hp = host.get_controlled_pawn() if host else None
        for pc in unreal.GameplayStatics.get_all_actors_of_class(sw, unreal.PlayerController):
            key = 'restart:' + pc.get_name()
            if hp and not pc.get_controlled_pawn() and key not in BS_S['seen']:
                BS_S['seen'][key] = True
                gm = unreal.GameplayStatics.get_game_mode(sw)
                loc = hp.get_actor_location() + unreal.Vector(0, 400, 200)
                gm.restart_player_at_transform(pc, unreal.Transform(location=loc, rotation=unreal.Rotator(0, 0, 0)))
                BS['restarts'].append([round(t, 2), pc.get_name(), bs_v(loc)])
    except Exception:
        bs_err('restart')


def bs_grab(label, w):
    """Pause the game, ask xgrab_loop.sh for a grab of the editor windows, unpause once it is written (or 8 s)."""
    try:
        unreal.GameplayStatics.set_game_paused(w, True)
    except Exception:
        bs_err('pause')
    with open(os.path.join(BS_GRAB, label + '.req'), 'w') as f:
        f.write('grab\n')
    BS_S['pause'] = {'label': label, 'world': w, 'since': time.time()}


def bs_pause_step():
    P = BS_S['pause']
    if P is None:
        return False
    done = any(n.startswith('x_%s_' % P['label']) for n in os.listdir(BS_GRAB))
    if done or time.time() - P['since'] > 8.0:
        time.sleep(0.3)
        try:
            unreal.GameplayStatics.set_game_paused(P['world'], False)
        except Exception:
            bs_err('unpause')
        BS['grabs'].append([P['label'], done, round(time.time() - P['since'], 2)])
        BS_S['pause'] = None
        return False
    return True


def bs_expected(hold):
    return BS_R * (BS_MIN + (1.0 - BS_MIN) * min(max(hold, 0.0) / BS_FULL, 1.0))


def bs_tick(dt):
    if BS['done']:
        return
    ws = bs_worlds()
    if not ws:
        if BS['started']:
            bs_finish('PIE ended')
        elif time.time() - BS['requested'] > 120:
            bs_finish('no PIE world')
        return
    if not BS['started']:
        BS['started'] = True
        BS['roles'] = [bs_role(w) for w in ws]
    try:
        if bs_pause_step():
            # paused for a grab: keep injecting a held press, nothing else
            S = BS_S['shot']
            if S and S['phase'] == 'hold':
                sub = bs_subsystem(S['w'])
                if sub:
                    sub.inject_input_vector_for_action(BS_IA, unreal.Vector(1, 0, 0), [], [])
            return
        sw = bs_world_of(ws, 'server')
        t = float(unreal.GameplayStatics.get_time_seconds(sw))
        if BS_S['last_t'] == t:
            return  # no new frame
        BS_S['last_t'] = t
        bs_keep_alive(ws, t)
        bs_restart_missing(ws, t)
        S = BS_S['shot']

        if BS['phase'] == 'wait_pie':
            # every player has a pawn and a beam ability, sentinels are up
            ok = True
            for who in (['server', 'client'] if BS_MODE == 'listen' else ['server']):
                w = bs_world_of(ws, who)
                pc = bs_local_pc(w) if w else None
                if not pc or not pc.get_controlled_pawn() or not bs_ability(w):
                    ok = False
            n = len(bs_sentinels(sw, unreal.Vector(0, 0, 0)))
            if ok and n >= 6 and t > 6.0:
                BS['events'].append([round(t, 2), 'ready', n])
                unreal.SystemLibrary.execute_console_command(sw, 'log LogBeam Verbose')
                BS['phase'] = 'next'
            elif t > 120.0:
                bs_finish('not ready after 120 s (players %s, sentinels %d)' % (ok, n))
            return

        if BS['phase'] == 'next':
            BS['shot'] += 1
            if BS['shot'] >= len(BS_PLAN):
                bs_finish('all shots done')
                return
            spec = BS_PLAN[BS['shot']]
            w = bs_world_of(ws, spec['shooter'])
            BS_S['shot'] = S = {'spec': spec, 'w': w, 'phase': 'ready', 't0': t, 'objs': {}, 'aim': [], 'preview': [],
                                'grabbed': set()}
            BS['phase'] = 'shot'
            return

        if BS['phase'] != 'shot' or S is None:
            return
        spec = S['spec']
        w = S['w']
        pc = bs_local_pc(w)
        pawn = pc.get_controlled_pawn() if pc else None
        ab = bs_ability(w, True)
        sab = bs_ability(sw, spec['shooter'] == 'server')
        if S['phase'] == 'ready':
            # the last shot's ability over, no cooldown, then pick a target
            if ab and not bs_has_cooldown(ab) and t - S['t0'] > 0.5:
                tg = bs_pick_target(ws, w, 0.8 * bs_expected(spec['hold']), spec.get('prefer', 'below'))
                # wait (up to 25 s) for a target with spec['min_nb'] sentinels around it, for the arcs
                if tg and tg['neighbours'] < spec.get('min_nb', 0) and t - S['t0'] < 25.0:
                    tg = None
                if tg:
                    # after 25 s a target with fewer neighbours is taken: the report flags it
                    S['fallback'] = tg['neighbours'] < spec.get('min_nb', 0)
                    S['target'] = tg
                    S['phase'] = 'aim'
                    S['t_aim'] = t
                    BS['events'].append([round(t, 2), 'shot %d target' % BS['shot'], tg['neighbours'], tg['below'], tg['dist']])
            if t - S['t0'] > 40.0:
                S['phase'] = 'skipped'
                S['why'] = 'no target / cooldown for 40 s'
                bs_shot_done(S, t)
            return
        if S['phase'] in ('aim', 'hold'):
            p = bs_target_point(ws, S['target']['key'], w)
            if p is None:
                if S['phase'] == 'aim':
                    S['phase'] = 'ready'  # target died: pick another
                    S['t0'] = t
                    return
            else:
                S['last_p'] = p
            p = S.get('last_p')
            if p is not None:
                # the ground under the target while charging (the crosshair trace hits it: the preview shows), the
                # sentinel itself for the last BS_SWING s, so the release's beam hits it
                # spec 'aim': 'sentinel' (default: the whole hold, the preview hides: the crosshair trace sees the sky
                # behind a sentinel), 'ground' (the whole hold: the preview shows, no splash), 'swing' (ground, then
                # the sentinel for the last BS_SWING s)
                how = spec.get('aim', 'sentinel')
                ground = how == 'ground'
                if how == 'swing':
                    ground = S['phase'] == 'aim' or (t - S['t_press']) < spec['hold'] - BS_SWING
                if ground and how == 'ground' and pawn:
                    # 'ground': 15 m out from the pawn towards the target, turned 60 degrees at a time until the
                    # crosshair trace hits the open ground (not a character next to the shooter)
                    pl = pawn.get_actor_location()
                    if 'gyaw' not in S:
                        S['gyaw'] = math.degrees(math.atan2(p.y - pl.y, p.x - pl.x))
                    a = math.radians(S['gyaw'])
                    p = unreal.Vector(pl.x + 1500.0 * math.cos(a), pl.y + 1500.0 * math.sin(a), pl.z - 250.0)
                elif ground:
                    pz = pawn.get_actor_location().z if pawn else p.z
                    p = unreal.Vector(p.x, p.y, pz - 250.0)
                r = bs_aim(w, p)
                if r:
                    S['aim'].append([round(t, 3), round(r[0], 2), round(r[1], 1), 'ground' if ground else 'sentinel'])
                    del S['aim'][:-400]
            if S['phase'] == 'aim':
                if spec.get('aim') == 'ground' and t - S['t_aim'] >= BS_AIM_S and pawn and pc:
                    try:
                        hit = pc.get_editor_property('target_location')
                        if (hit - pawn.get_actor_location()).length() < 1000.0 and S.get('turns', 0) < 6:
                            S['gyaw'] = S.get('gyaw', 0.0) + 60.0
                            S['turns'] = S.get('turns', 0) + 1
                            S['t_aim'] = t
                            return
                    except Exception:
                        bs_err('ground_turn')
                if t - S['t_aim'] >= BS_AIM_S and S['aim'] and S['aim'][-1][1] < 1.0:
                    S['phase'] = 'hold'
                    S['t_press'] = t
                    S['frames'] = 0
                    if spec.get('no_cast_impact') and ab:
                        # EditDefaultsOnly: set on this PIE instance through the toolset library (not saved)
                        S['cast_gate'] = json.loads(BS_TL.get_object_properties(ab, ['CastImpactMinInterval'])).get('CastImpactMinInterval')
                        BS_TL.set_object_properties(ab, json.dumps({'CastImpactMinInterval': 1.0e6}))
                        S['cast_gate_set'] = json.loads(BS_TL.get_object_properties(ab, ['CastImpactMinInterval']))
                    unreal.log('[BSPIE] shot %d press hold %.2f t=%.3f' % (BS['shot'], spec['hold'], t))
                elif t - S['t_aim'] > 6.0:
                    S['phase'] = 'ready'
                    S['t0'] = t
                    return
                else:
                    return
            # hold: inject until `hold` game seconds have passed since the press (at least one frame)
            held = t - S['t_press']
            if S['frames'] == 0 or held < spec['hold'] - 1e-4:
                sub = bs_subsystem(w)
                if sub:
                    sub.inject_input_vector_for_action(BS_IA, unreal.Vector(1, 0, 0), [], [])
                S['frames'] += 1
                # the preview this frame (shooter's world) and in the other world
                bs_scan(ws, t, S)
                prev = [o for k, o in S['objs'].items() if o['kind'] == 'preview' and o.get('last') == t]
                ct = ab.get_charge_time() if ab else None
                try:
                    aimloc = bs_v(pc.get_editor_property('target_location'))
                except Exception:
                    aimloc = None
                try:
                    cam = unreal.GameplayStatics.get_player_camera_manager(w, 0)
                    camloc = bs_v(cam.get_camera_location()) if cam else None
                except Exception:
                    camloc = None
                # the server's first sentinel along this frame's aim line (camera through the crosshair, to its hit
                # or 200 m on), past the shooter: the preview may sit on it rather than on the target
                first = None
                try:
                    if camloc and aimloc:
                        c0 = unreal.Vector(*camloc)
                        a0 = unreal.Vector(*aimloc)
                        d0 = (a0 - c0)
                        sky = abs(d0.length() - 1000.0) < 25.0
                        end = c0 + d0.normal() * 20000.0 if sky else a0
                        r = unreal.MechSentinelCombatLibrary.sweep_sentinels(sw, c0, end, 40.0)
                        hits = r[1] if isinstance(r, tuple) else []
                        skip = (pawn.get_actor_location() - c0).length() if pawn else 0.0
                        for h in hits or []:
                            if float(h.get_editor_property('distance')) > skip:
                                first = bs_v(h.get_editor_property('impact_point'))
                                break
                except Exception:
                    bs_err('first along aim')
                # [held, charge, [(world, radius, location)], crosshair hit (or 10 m out: sky), the target sentinel
                # (server), the camera, the server's first sentinel along the aim]
                S['preview'].append([round(held, 3), round(ct, 3) if ct is not None else None,
                                     [(o['world'], round(o['max_radius'] if not o['samples'] else o['samples'][-1][1], 1), o['loc']) for o in prev],
                                     aimloc, bs_v(S['last_p']) if S.get('last_p') is not None else None, camloc, first])
                if spec.get('grabs') and held >= spec.get('grab_at', 1.6) and 'preview' not in S['grabbed']:
                    # no pause here: while paused the injected press is not seen and the beam releases
                    S['grabbed'].add('preview')
                    with open(os.path.join(BS_GRAB, 's%d_preview.req' % BS['shot']), 'w') as f:
                        f.write('grab\n')
                    BS['grabs'].append(['s%d_preview' % BS['shot'], 'requested', round(held, 2)])
                return
            S['phase'] = 'post'
            S['t_release'] = t
            S['held'] = held
            S['charge_local'] = ab.get_charge_time() if ab else None
            unreal.log('[BSPIE] shot %d release held %.3f t=%.3f' % (BS['shot'], held, t))
            return
        if S['phase'] == 'post':
            bs_scan(ws, t, S)
            if 'charge_server' not in S and sab is not None and t - S['t_release'] > 0.15:
                S['charge_server'] = sab.get_charge_time()
            relays = [o for o in S['objs'].values() if o['kind'] == 'relay']
            if relays and spec.get('grabs') and 'zone' not in S['grabbed'] and t - min(o['first'] for o in relays) >= spec.get('zone_grab_at', 0.2):
                S['grabbed'].add('zone')
                bs_grab('s%d_zone' % BS['shot'], sw)
                return
            if t - S['t_release'] >= BS_POST_S:
                bs_shot_done(S, t)
            return
    except Exception:
        bs_err('tick')
        if len(BS['errors']) >= 40:
            bs_finish('too many errors')


def bs_shot_done(S, t):
    spec = S['spec']
    if 'cast_gate' in S:
        try:
            ab = bs_ability(S['w'], True)
            BS_TL.set_object_properties(ab, json.dumps({'CastImpactMinInterval': S['cast_gate']}))
        except Exception:
            bs_err('cast_gate')
    objs = S['objs']
    rec = {'index': BS['shot'], 'shooter': spec['shooter'], 'hold_plan': spec['hold'], 'phase': S['phase'],
           'why': S.get('why'), 'target': {k: (bs_v(v) if hasattr(v, 'x') else v) for k, v in (S.get('target') or {}).items()},
           't_press': S.get('t_press'), 't_release': S.get('t_release'), 'held': S.get('held'), 'frames': S.get('frames'),
           'charge_local': S.get('charge_local'), 'charge_server': S.get('charge_server'),
           'expected_radius_held': round(bs_expected(S['held']), 2) if S.get('held') is not None else None,
           'objs': objs, 'preview': S['preview'], 'aim_last': S['aim'][-3:], 'aim': S['aim'],
           'cast_gate': [S.get('cast_gate'), S.get('cast_gate_set')], 'fallback': S.get('fallback', False)}
    BS['shots'].append(rec)
    BS_S['shot'] = None
    BS['phase'] = 'next'
    bs_write()


def bs_finish(reason):
    BS['done'] = True
    BS['reason'] = reason
    try:
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_end_play()
    except Exception:
        bs_err('endplay')
    try:
        BS_TL.set_object_properties(BS_ENGINE, json.dumps({'bUseFixedFrameRate': bool(BS_ORIG.get('bUseFixedFrameRate', False)),
                                                           'FixedFrameRate': BS_ORIG.get('FixedFrameRate', 30.0)}))
    except Exception:
        bs_err('restore')
    unreal.log('[BSPIE] finished: ' + reason)
    bs_write()
    try:
        unreal.unregister_slate_post_tick_callback(BS_HANDLE)
    except Exception:
        pass


BS_TL.set_object_properties(BS_ENGINE, json.dumps({'bUseFixedFrameRate': True, 'FixedFrameRate': 30.0}))
unreal.SystemLibrary.execute_console_command(None, 'log LogBeam Verbose')
unreal.log('[BSPIE] arm %s %s' % (BS_RUN, BS_MODE))
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()
BS_HANDLE = unreal.register_slate_post_tick_callback(bs_tick)
bs_write()
print('RESULT: ARMED', BS_RUN, BS_MODE, len(BS_PLAN), 'shots')
