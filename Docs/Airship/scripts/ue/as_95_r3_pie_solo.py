# as_95_r3_pie_solo.py - round 3 solo PIE run (EDITOR_STAGE_R3.md 4.1: points 1, 2, 4 (collision part) and 5 while flying),
# ONE standalone PIE session on L_AirshipTest. It reuses as_59_pie_round2.py's run class (exec'd from that file, unchanged)
# and adds phases for the round 3 ship:
#   * the as_59 regression subset (cannons, turrets, traces / bullets, helm, walking on the planks) in as_59's own order,
#     with two small glue phases where the full as_59 run had phases this subset leaves out: r3_exit (the pilot leaves the
#     helm, as t9_rest did, before t5_cannon's "Mount with no pilot") and r3_dismount (the turret gunner leaves the
#     station, as t6_destroy's ejection did, before t3_bullets / t8_helm teleport him);
#   * r3_stairs      the parked ship: the player walks from the main deck (hull x 2.2 m) up flight 1, the landing and flight
#                    2 onto the turret deck (hull x 12 m) and back down with the player's own move input (IA_Move + the
#                    control rotation, nothing teleported on the way); then a jump on flight 1, the hand rails on the
#                    landing and on flight 1, and the two guard rails at the platform's aft edge;
#   * r3_stairs_fly  the same walk up and down while the ship flies (Classic, Aura.Airship.Input 1 0, from 30 m/s on);
#   * r3_fanback     Visibility lines from 30 m behind each fan along the ship's axis: the first hit is the Turbine
#                    body of PA_Airship at its aft face (the open fan backs are mesh only); a test bullet from behind
#                    registers on the ship (-3);
#   * r3_flyperf     the player at the helm, the ship's own chase camera, flying at throttle 1: csvprofile (GPU stats)
#                    10 s solo and 10 s with 3 more ships in formation, the fixed frame rate off for those windows (the
#                    baseline as_94 views ran without it), the HUD widgets removed as the baseline did; xgrab requests.
# Run (L_AirshipTest open, no PIE; xgrab_loop.sh Saved/Airship/round3_pie/xgrab in the background):
#   a wrapper that sets AS59_SCHEME = 3, AS59_AIM_SCHEME = 0, AS59_DRIFT_SCHEMES = (3, 1, 0), AS59_ONLY = () and
#   AS95_ONLY = () (phase names for a re-run of failing checks: settle / spawn2 / board always run) and execs this file
#   Docs/Airship/scripts/harness/inbox.sh 59 <wrapper> 120
#   status: inbox.sh 59s Docs/Airship/scripts/ue/as_59s_status.py 60     stop: inbox.sh 59x Docs/Airship/scripts/ue/as_59x_stop.py 60
# Results: Saved/Airship/round3_pie/ (as_59's file names: r2_result.json, r2_report.txt, r2_log.txt, r2_status.txt;
#   perf.json for _AirshipWork_logs/scratch/r3ue/csvsum.py), captures Saved/Airship/captures/round3_pie/.
# In memory only, restored at the end (as_59): fixed frame rate 30, Standalone / 1 player, UBurrowerSettings.bEnabled
# off, the UAirshipSettings values. TEMP_AS59_* actors are removed after PIE; nothing is saved, the map is never saved.
# Runs 2026-11-29 (_AirshipWork_logs/scratch/r3ue/run_r3_pie_solo.sh, results Docs/Airship/round3/r3_pie_solo.json):
#  1. full: 32 PASS / 6 FAIL / 4 INFO. T3.3 failed on the harness (the subset left the player riding the ship when
#     t3_bullets teleported it: r3_dismount now puts him on the start platform first); R3.8 on the hit bone read; R3.1/2/6/7
#     on the hull-frame feet height (wrong on a pitched deck: the CMC's CurrentFloor is used now) and on one real snap.
#  2. re-run (r3_dismount, t3_bullets, r3_stairs, r3_stairs_fly, r3_fanback): T3.3 PASS; the floor component read None.
#  3. re-run (r3_dismount, r3_stairs, r3_stairs_fly, r3_fanback): R3.6 / R3.7 PASS; R3.1 / R3.2 FAIL on a real 11 cm lip
#     (Stairs_TopStep's aft edge at x 1035 stands 10.9 cm above Stairs_Ramp2's top face: a 24-25 cm z step in one frame,
#     the ramp gives 14.6); R3.8 FAIL on the bone label only (impact = the Turbine nacelle box face, 0.0 cm).
#  4. 2026-11-29 after the stairs lip fix (stairs_collision.json: Stairs_TopStep x 1050-1065, Stairs_Landing from x 660;
#     as_92 re-run): AS95_ONLY = r3_dismount r3_stairs r3_stairs_fly r3_fanback (Docs/Airship/round3/r3_pie_solo.json).
import glob, json, math, os, time, traceback  # unreal = inbox namespace

AS95_W = os.path.abspath(unreal.Paths.project_dir())
AS95_AS59 = os.path.join(AS95_W, 'Docs/Airship/scripts/ue/as_59_pie_round2.py')
_as95_src = open(AS95_AS59).read()
exec(compile(_as95_src[:_as95_src.index('\n_old59 = globals()')], AS95_AS59, 'exec'), globals())   # R2Run and helpers
exec(compile(open(os.path.join(AS95_W, 'Docs/Airship/scripts/ue/as_9x_r3lib.py')).read(), 'as_9x_r3lib.py', 'exec'), globals())

AS95_VERSION = 'as_95_r3_pie_solo 2026-11-29 r3 (CMC floor, dismount off the ship, hit bone by position)'
R2DIR = os.path.join(OUT, 'round3_pie')                 # as_59's output folder, for this run
CAPS2 = os.path.join(OUT, 'captures', 'round3_pie')
AS95_XGRAB = os.path.join(R2DIR, 'xgrab')
AS95_CSV = os.path.join(os.path.abspath(unreal.Paths.project_saved_dir()), 'Profiling', 'CSV')
# T10.1 counts only the commands this run sends (the full as_59 list would report Set / TurretDamage as 'not run')
CMDS_T10 = ['Aura.Airship.Mount', 'Aura.Airship.Dismount', 'Aura.Airship.TurretFire', 'Aura.Airship.StationFire',
            'Aura.Airship.Telemetry', 'Aura.MechSentinel.TestBullet']
# hull-space (cm) points of the stairs walk (Docs/Airship/round3/stairs_collision.json: flight 1 x 355-672, landing
# 660-815 at z 458 (655 before the 2026-11-29 lip fix), flight 2 775-1062, top step 1050-1065 (1035 before the fix: 10.9 cm
# above the ramp there) and the turret deck platform from x 1055 at z 653; treads
# between the hand rails' inner faces y -137 .. 11, centre line y -63)
ST_Y = -63.0
ST_MAIN = (220.0, ST_Y)            # main deck, aft of flight 1 (deck boxes' top z ~237)
ST_TOP = (1200.0, ST_Y)            # turret deck (Hull_Platform_00_0, top z 653)
ST_LANDING = (735.0, ST_Y)
ST_FLIGHT1 = (513.4, ST_Y)         # the middle of flight 1 (Stairs_Ramp1's centre)
RAIL_IN_STBD, RAIL_IN_PORT = 11.0, -137.0      # inner faces of the R / L hand rails (flights and landing)
GUARD_AFT_X = 1066.0                           # aft guard rails' forward face (x 1054..1066, y 17..305 and -305..-143)
GUARDS = {'stbd': (1180.0, 161.0), 'port': (1180.0, -224.0)}
FAN_BONES = {'L': ('Turbine_L', 'Turbine_L_Rotor', 'Turbine_L_Rod'), 'R': ('Turbine_R', 'Turbine_R_Rotor', 'Turbine_R_Rod')}
FLEET95 = [[2500.0, -3000.0, 0.0], [2500.0, 3000.0, 0.0], [6000.0, 0.0, 1500.0]]   # views_common.FLEET (as_94 baseline)


def _hit_full(res):
    """(blocking, impact, actor, component, hit bone name) of a line trace result"""
    hit = res
    if isinstance(res, tuple):
        hit = next((x for x in res if isinstance(x, unreal.HitResult)), None)
    if hit is None:
        return False, None, None, None, None
    ok, imp, act, comp = hit_info(hit)
    return ok, imp, act, comp, _hit_bone(hit)


AS95_BREAK_TYPES = []


def _hit_bone(hit):
    """the hit's bone name. 2026-11-29 runs 1-3: GameplayStatics has no break_hit_result in UE 5.8 Python (as_59's hit_info
    falls back to HitResult.to_tuple() for the actor / component), and get_editor_property('bone_name') gave nothing; this
    version reads the unreal.Name items of to_tuple() (FHitResult declares BoneName before MyBoneName); ran 2026-11-29, R3.8 PASS."""
    try:
        t = tuple(hit.to_tuple())
        if not AS95_BREAK_TYPES:
            AS95_BREAK_TYPES.extend('%d:%s=%s' % (i, type(x).__name__, str(x)[:40]) for i, x in enumerate(t))
        for x in t:
            if isinstance(x, (unreal.Name, str)) and str(x) not in ('', 'None'):
                return str(x)
    except Exception:  # noqa: BLE001
        pass
    for n in ('bone_name', 'my_bone_name'):
        try:
            b = str(hit.get_editor_property(n))
            if b and b != 'None':
                return b
        except Exception:  # noqa: BLE001
            pass
    return None


def _ray_box(p0, p1, tr, ext):
    """entry fraction (0..1) of the segment p0 -> p1 into the box of full size ext centred at the origin of transform tr
    (world), or None"""
    a = v3(unreal.MathLibrary.inverse_transform_location(tr, unreal.Vector(*p0)))
    b = v3(unreal.MathLibrary.inverse_transform_location(tr, unreal.Vector(*p1)))
    t0, t1 = 0.0, 1.0
    for i in range(3):
        h = ext[i] / 2.0
        d = b[i] - a[i]
        if abs(d) < 1e-9:
            if a[i] < -h or a[i] > h:
                return None
            continue
        u, w = (-h - a[i]) / d, (h - a[i]) / d
        if u > w:
            u, w = w, u
        t0, t1 = max(t0, u), min(t1, w)
        if t0 > t1:
            return None
    return t0


class R3Run(R2Run):
    def __init__(self):
        R2Run.__init__(self)
        self.R['version'] = AS95_VERSION
        self.R['r3'] = {}
        self.R['perf'] = {}
        self.fan_shapes = {}
        self.fixed_off = False

    # ---------------------------------------------------------------- setup
    def build_phases(self):
        ph = [('settle', 3.0), ('spawn2', 3.0), ('board', 2.5), ('t1_port', 5.0), ('r3_exit', 1.5), ('t5_cannon', 5.5),
              ('t6_hit', 4.0), ('t6_turret', 3.0), ('t6_own', 3.5), ('t5_turret', 10.0), ('r3_dismount', 2.5), ('t3_bullets', 7.0),
              ('t8_helm', 8.0), ('t8_walk', 15.0), ('r3_stairs', 70.0), ('r3_stairs_fly', 50.0), ('r3_fanback', 6.0),
              ('r3_flyperf', 120.0)]
        only = tuple(globals().get('AS95_ONLY') or ())
        if only:
            keep = set(['settle', 'spawn2', 'board'] + list(only))
            ph = [p for p in ph if p[0] in keep]
        return ph

    def arm(self):
        os.makedirs(R2DIR, exist_ok=True)
        os.makedirs(AS95_XGRAB, exist_ok=True)
        try:
            for side, bones in FAN_BONES.items():
                for b in (bones[0], bones[2]):
                    self.fan_shapes[b] = r3_body_shapes(b)
            self.R['r3']['fan_shapes'] = self.fan_shapes
        except Exception:  # noqa: BLE001
            self.R['r3']['fan_shapes_error'] = traceback.format_exc()[-600:]
        try:
            p11 = os.path.join(OUT, 'as_11_physics_asset.json')
            self.R['r3']['fan_shapes_round2'] = dict((b, json.load(open(p11))['bodies'].get(b))
                                                     for bs in FAN_BONES.values() for b in (bs[0], bs[2]))
        except Exception:  # noqa: BLE001
            self.R['r3']['fan_shapes_round2'] = None
        ok = R2Run.arm(self)
        self.line('INFO', '%s: %d phases %s; fan body shapes read %s' % (AS95_VERSION, len(self.phases), [p[0] for p in self.phases],
                                                                         sorted(self.fan_shapes)))
        return ok

    def write_skips(self):
        pass       # the round 2 listen-server SKIP rows do not belong to this run

    def sample(self):
        if self.phase == 'r3_flyperf':
            return     # keep the game thread light while the frame time is measured
        R2Run.sample(self)

    def scan_user_play(self):
        if self.phase == 'r3_flyperf':
            return     # it re-reads the whole log every 0.5 s: not while the frame time is measured
        R2Run.scan_user_play(self)

    def write(self, force=False):
        if not force and self.phase == 'r3_flyperf' and time.time() - self.last_write < 10.0:
            return
        R2Run.write(self, force)

    def restore(self):
        R2Run.restore(self)

    # ---------------------------------------------------------------- generator plumbing
    def run_gen(self, mk):
        if 'gen' not in self.D:
            self.D['gen'] = mk()
        try:
            next(self.D['gen'])
        except StopIteration:
            self.D['phase_done'] = True
        except Exception:  # noqa: BLE001
            self.err('gen_' + self.phase)
            self.D['phase_done'] = True

    def g_wait(self, s, rec=None):
        t0 = self.now
        while self.now - t0 < s:
            if rec is not None:
                self.r3_sample(rec)
            yield

    def to_foot(self):
        """generator: the player on foot and free (not the pilot, not a gunner)"""
        if same(self.pawn(), self.ship):
            self.cmd('Aura.Airship.Exit 0')
            yield from self.g_wait(0.3)
        if valid(self.char) and self.char.get_attach_parent_actor() is not None:
            self.cmd('Aura.Airship.Dismount 0')
            yield from self.g_wait(0.3)

    # ---------------------------------------------------------------- walking
    def cmc(self):
        return gp(self.char, 'character_movement', 'CharacterMovement')

    def walk_cfg(self):
        cm, caps = self.cmc(), gp(self.char, 'capsule_component', 'CapsuleComponent')
        d = {}
        for k, n in (('max_walk', 'max_walk_speed'), ('max_step', 'max_step_height'), ('floor_deg', 'walkable_floor_angle'),
                     ('max_accel', 'max_acceleration')):
            try:
                d[k] = r(float(cm.get_editor_property(n)), 2)
            except Exception:  # noqa: BLE001
                d[k] = None
        try:
            d['radius'] = r(float(caps.get_scaled_capsule_radius()), 2)
            d['half_height'] = r(float(caps.get_scaled_capsule_half_height()), 2)
        except Exception:  # noqa: BLE001
            pass
        return d

    def r3_sample(self, rec):
        try:
            rel = self.char_rel()
            fod, top = self.feet_over_deck(rel)
            mode = en(self.cmc().get_editor_property('movement_mode')).replace('MOVE_', '')
            vs = v3(self.ship.get_velocity())
            rec.setdefault('track', []).append([r(self.now, 3), r(rel, 1), mode, fod, top, self.char_base(),
                                                r(math.hypot(vs[0], vs[1]) / 100.0, 2), self.floor_info()])
        except Exception:  # noqa: BLE001
            self.err('r3_sample')

    def floor_info(self):
        """the CMC's CurrentFloor: [walkable, floor distance cm, floor component, floor bone] (the engine's own 'feet on the
        floor' test; it holds for an upright capsule on a pitched deck, where the hull-frame feet height does not)"""
        try:
            f = gp(self.cmc(), 'current_floor', 'CurrentFloor')
            hr = f.get_editor_property('hit_result')
            c = hit_info(hr)[3]      # the HitResult's component property reads None from Python (run 2): the break route
            comp = c.get_name() if c else None
            bone = _hit_bone(hr)
            return [bool(f.get_editor_property('walkable_floor')), r(float(f.get_editor_property('floor_dist')), 2), comp, bone]
        except Exception:  # noqa: BLE001
            self.err('floor_info')
            return None

    def look_hull(self, hx, hy):
        rel = self.char_rel()
        self.look_to(self.world_of(self.ship, [hx, hy, rel[2]]), 0.0)

    def g_walk(self, rec, goal, max_s, push=False):
        """walk toward the hull-space point goal (x, y) with IA_Move (forward) and the control rotation toward it, one
        injection per frame; ends within 25 cm of it along the line (arrived) or after max_s (push=True: always max_s)"""
        t0 = self.now
        st = self.char_rel()
        d = [goal[0] - st[0], goal[1] - st[1]]
        L = math.hypot(d[0], d[1]) or 1.0
        u = [d[0] / L, d[1] / L]
        rec.update({'goal': list(goal), 'start': r(st, 1), 'len_cm': r(L, 1), 'arrived': False, 't0': r(t0, 3)})
        while True:
            rel = self.char_rel()
            along = (rel[0] - st[0]) * u[0] + (rel[1] - st[1]) * u[1]
            if not push and along >= L - 25.0:
                rec['arrived'] = True
                break
            if self.now - t0 >= max_s:
                break
            self.look_hull(goal[0], goal[1])
            self.inject('IA_Move', 1.0)
            self.r3_sample(rec)
            yield
        rec['t'] = r(self.now - t0, 2)
        rec['end'] = r(self.char_rel(), 1)

    def tp_hull(self, hx, hy, face_x=True):
        loc, traced = self.deck_point(self.ship, hx, hy)
        yaw = self.ship.get_actor_rotation().yaw + (0.0 if face_x else 180.0)
        self.tp_char(loc, yaw)
        return traced

    def walk_eval(self, rec, cfg, kind):
        """the per-frame track of one walk -> numbers + ok. kind 'up' / 'down' (arrival height vs rec['want_z'])"""
        trk = rec.get('track') or []
        dt = 1.0 / FIXED_FPS
        vw = (cfg.get('max_walk') or 600.0) * dt
        rad = cfg.get('radius') or 40.0
        modes = sorted(set(x[2] for x in trk))
        fall = [x[0] for x in trk if x[2] != 'WALKING']
        fods = [x[3] for x in trk if x[3] is not None]
        nodeck = sum(1 for x in trk if x[3] is None)
        bases = sorted(set(str(x[5]) for x in trk))
        dz = [abs(trk[i][1][2] - trk[i - 1][1][2]) for i in range(1, len(trk))]
        dxy = [math.hypot(trk[i][1][0] - trk[i - 1][1][0], trk[i][1][1] - trk[i - 1][1][1]) for i in range(1, len(trk))]
        dz_lim = 1.2 * math.tan(math.radians(36.1)) * vw + 5.0
        dxy_lim = 2.0 * vw + 5.0
        snaps = [(trk[i][0], r(dz[i - 1], 1), r(dxy[i - 1], 1)) for i in range(1, len(trk)) if dz[i - 1] > dz_lim or dxy[i - 1] > dxy_lim]
        # stuck: less than a quarter of the walking speed over any 0.6 s window (after the first 0.5 s)
        st = rec.get('start') or (trk[0][1] if trk else [0, 0, 0])
        g = rec.get('goal') or [0, 0]
        L = math.hypot(g[0] - st[0], g[1] - st[1]) or 1.0
        u = [(g[0] - st[0]) / L, (g[1] - st[1]) / L]
        al = [(x[0], (x[1][0] - st[0]) * u[0] + (x[1][1] - st[1]) * u[1]) for x in trk]
        n6 = int(round(0.6 / dt))
        stuck = []
        for i in range(n6, len(al)):
            if al[i][0] - (trk[0][0] if trk else 0.0) < 0.5:
                continue
            if al[i][1] - al[i - n6][1] < 0.25 * vw * n6:
                stuck.append(r(al[i][0], 2))
        zs = [x[1][2] for x in trk]
        top = max(zs) if zs else None
        # 2026-11-29 run 1: the feet-over-deck height measured in the hull frame (capsule centre - half height - the box
        # under it, hull z) reads 16.5 cm on the ramps of a ship pitched 12.5 deg nose down (10.2 parked): the capsule
        # stays upright in world space, so its lowest point is not straight below its centre in the hull frame. Its upper
        # bound (0.3 x radius + 8) only holds on a level deck. 'On the treads' is now the CMC's own CurrentFloor every
        # frame (a walkable floor, FloorDist <= 5 cm, on ship 1's Mesh); the hull-frame height keeps its lower bound
        # (-6: sinking into the boxes) and is reported.
        fl = [x[7] for x in trk if len(x) > 7]
        badfl = [(x[0], x[7]) for x in trk if len(x) > 7 and not (x[7] and x[7][0] and x[7][1] <= 5.0 and x[7][2] == 'Mesh')]
        fds = [x[1] for x in fl if x]
        fbones = sorted(set(str(x[3]) for x in fl if x))
        ok = (rec.get('arrived') and not fall and nodeck == 0 and fods and min(fods) >= -6.0 and len(fl) == len(trk) and not badfl
              and not snaps and not stuck and bases == [self.ship.get_name()])
        return ok, {'arrived': rec.get('arrived'), 't_s': rec.get('t'), 'frames': len(trk), 'modes': modes, 'not_walking_frames': len(fall),
                    'not_walking_at': fall[:6], 'cmc_floor_bad_frames': len(badfl), 'cmc_floor_bad': badfl[:4],
                    'cmc_floor_dist': [min(fds), max(fds)] if fds else None, 'cmc_floor_bones': fbones,
                    'fod_min': min(fods) if fods else None, 'fod_max': max(fods) if fods else None, 'fod_min_limit': -6.0,
                    'no_deck_frames': nodeck, 'bases': bases, 'snaps': snaps[:6],
                    'snap_limits_cm_per_frame': {'dz': r(dz_lim, 1), 'dxy': r(dxy_lim, 1)}, 'max_dz_frame': r(max(dz), 1) if dz else None,
                    'max_dxy_frame': r(max(dxy), 1) if dxy else None, 'stuck_at': stuck[:6], 'z_range': [r(min(zs), 1) if zs else None, r(top, 1)],
                    'start': rec.get('start'), 'end': rec.get('end'),
                    'ship_speed_ms': [min(x[6] for x in trk), max(x[6] for x in trk)] if trk else None}

    def settle_eval(self, rec, want_top_z):
        """the idle frames after a walk: feet on the deck surface at want_top_z (hull), walking, not sliding"""
        trk = rec.get('track') or []
        if not trk:
            return False, {'frames': 0}
        last = trk[-1]
        fod, top = last[3], last[4]
        drift = max(math.hypot(x[1][0] - trk[0][1][0], x[1][1] - trk[0][1][1]) for x in trk)
        ok = (last[2] == 'WALKING' and fod is not None and -6.0 <= fod <= 12.0 and top is not None and abs(top - want_top_z) <= 6.0
              and last[5] == self.ship.get_name() and drift <= 30.0)
        return ok, {'mode': last[2], 'feet_over_deck': fod, 'deck_top_z': top, 'want_top_z': r(want_top_z, 1), 'hull': last[1],
                    'base': last[5], 'drift_cm': r(drift, 1)}

    # ---------------------------------------------------------------- glue phases (the subset's left-out phases)
    def start_r3_exit(self):
        self.set_scheme(self.ship, self.cfg['scheme'])
        if same(self.pawn(), self.ship):
            self.cmd('Aura.Airship.Exit 0')

    def end_r3_exit(self):
        self.line('INFO', 'r3_exit: on foot %s, %s' % (same(self.pawn(), self.char), self.char_info(self.char, self.ship)))

    def ph_r3_dismount(self, el):
        self.run_gen(self.g_dismount)

    def g_dismount(self):
        # 2026-11-29 run 1: a rider left on the deck when t3_bullets teleports the ship 375 m is carried off by the base's
        # move (it fell through the world at x -566, y -9228 and T3.3's bullet missed): off the ship to the start platform
        # first, while the ship stands still
        yield from self.to_foot()
        yield from self.g_wait(0.3)
        self.tp_char(CHAR_FOOT, 0.0)
        yield from self.g_wait(1.2)

    def end_r3_dismount(self):
        self.line('INFO', 'r3_dismount: %s' % self.char_info(self.char, self.ship))

    # ---------------------------------------------------------------- r3_stairs (parked)
    def start_r3_stairs(self):
        self.D['rec'] = {}

    def ph_r3_stairs(self, el):
        self.run_gen(self.g_stairs)

    def g_stairs(self):
        R = self.D['rec']
        yield from self.to_foot()
        self.teleport(self.ship, SPAWN, 0.0)
        yield from self.g_wait(0.4)
        cfg = self.walk_cfg()
        R['cfg'] = cfg
        top_hit = self.deck_hit(self.ship, ST_TOP[0], ST_TOP[1])
        main_hit = self.deck_hit(self.ship, ST_MAIN[0], ST_MAIN[1])
        R['deck_z'] = {'top': r(self.rel(self.ship, top_hit)[2], 1) if top_hit else None,
                       'main': r(self.rel(self.ship, main_hit)[2], 1) if main_hit else None}
        self.line('INFO', 'r3_stairs: walk %s, deck tops %s' % (cfg, R['deck_z']))
        R['traced0'] = self.tp_hull(ST_MAIN[0], ST_MAIN[1])
        R['s0'] = {}
        yield from self.g_wait(1.0, R['s0'])
        R['up'] = {}
        yield from self.g_walk(R['up'], ST_TOP, 10.0)
        R['top'] = {}
        yield from self.g_wait(0.8, R['top'])
        self.capture('r3_stairs_top', 'player')
        R['down'] = {}
        yield from self.g_walk(R['down'], ST_MAIN, 10.0)
        R['bottom'] = {}
        yield from self.g_wait(0.8, R['bottom'])
        # a jump on flight 1
        R['jump_tp'] = self.tp_hull(ST_FLIGHT1[0], ST_FLIGHT1[1])
        R['jump_pre'] = {}
        yield from self.g_wait(0.8, R['jump_pre'])
        R['jump'] = {}
        try:
            self.char.jump()
        except Exception:  # noqa: BLE001
            self.err('r3_jump')
        t0 = self.now
        landed = None
        while self.now - t0 < 2.5:
            self.r3_sample(R['jump'])
            if self.now - t0 >= 0.15 and 'stop' not in R['jump']:
                R['jump']['stop'] = True
                try:
                    self.char.stop_jumping()
                except Exception:  # noqa: BLE001
                    self.err('r3_stop_jumping')
            trk = R['jump'].get('track') or []
            if self.now - t0 > 0.3 and any(x[2] != 'WALKING' for x in trk) and trk[-1][2] == 'WALKING':
                landed = self.now
                break
            yield
        R['jump']['landed_after_s'] = r(landed - t0, 2) if landed else None
        R['jump_post'] = {}
        yield from self.g_wait(1.0, R['jump_post'])
        # the hand rails: on the landing to starboard and to port, on flight 1 to starboard
        for key, start, goal in (('rail_land_stbd', ST_LANDING, (ST_LANDING[0], 260.0)), ('rail_land_port', ST_LANDING, (ST_LANDING[0], -360.0)),
                                 ('rail_f1_stbd', ST_FLIGHT1, (ST_FLIGHT1[0], 260.0))):
            self.tp_hull(start[0], start[1])
            yield from self.g_wait(0.6)
            R[key] = {}
            yield from self.g_walk(R[key], goal, 1.2, push=True)
        # the aft guard rails of the turret deck platform: walk aft (-x) toward the 4 m drop to the main deck
        for side, (gx, gy) in GUARDS.items():
            self.tp_hull(gx, gy, face_x=False)
            yield from self.g_wait(0.6)
            key = 'guard_' + side
            R[key] = {}
            yield from self.g_walk(R[key], (700.0, gy), 1.5, push=True)
            R[key + '_after'] = {}
            yield from self.g_wait(0.5, R[key + '_after'])
        self.tp_char(CHAR_FOOT, 0.0)

    def end_r3_stairs(self):
        R = self.D.get('rec') or {}
        self.R['r3']['stairs'] = dict((k, v) for k, v in R.items() if k not in ('up', 'down'))
        self.R['r3']['stairs_tracks'] = {'up': (R.get('up') or {}).get('track'), 'down': (R.get('down') or {}).get('track')}
        cfg, dz = R.get('cfg') or {}, R.get('deck_z') or {}
        rad = cfg.get('radius') or 40.0
        self.stairs_checks(R, 'parked', 'R3.1_stairs_up_parked', 'R3.2_stairs_down_parked')
        # jump on flight 1
        j, pre, post = R.get('jump') or {}, R.get('jump_pre') or {}, R.get('jump_post') or {}
        jt = j.get('track') or []
        z0 = (pre.get('track') or [[0, [0, 0, 0]]])[-1][1][2]
        rise = max((x[1][2] for x in jt), default=None)
        pt = post.get('track') or []
        slide = max((math.hypot(x[1][0] - pt[0][1][0], x[1][1] - pt[0][1][1]) for x in pt), default=None)
        fod_end = pt[-1][3] if pt else None
        ok = (j.get('landed_after_s') is not None and rise is not None and rise - z0 >= 40.0 and pt and pt[-1][2] == 'WALKING'
              and fod_end is not None and -6.0 <= fod_end <= 0.3 * rad + 8.0 and slide is not None and slide <= 15.0
              and pt[-1][5] == self.ship.get_name())
        self.check('R3.3_stairs_jump_on_ramp', 'PASS' if ok else 'FAIL', 'a jump (ACharacter::Jump) standing on flight 1 at hull %s: up %s cm (want >= 40), '
                   'back on the treads (walking) after %s s; 1 s later: %s, feet %s cm over the ramp box, moved %s cm in the hull\'s xy (want <= 15: '
                   'no slide down the 36 deg ramp), base %s' % (
                       pre.get('track', [[0, None]])[-1][1] if pre.get('track') else None, r(rise - z0, 1) if rise is not None else None,
                       j.get('landed_after_s'), pt[-1][2] if pt else None, fod_end, r(slide, 1) if slide is not None else None,
                       pt[-1][5] if pt else None), {'jump': jt[::2], 'post': pt[::5]})
        # hand rails
        res, ok_all = {}, True
        for key, lim, sgn in (('rail_land_stbd', RAIL_IN_STBD - rad, 1), ('rail_land_port', RAIL_IN_PORT + rad, -1), ('rail_f1_stbd', RAIL_IN_STBD - rad, 1)):
            t = (R.get(key) or {}).get('track') or []
            ys = [x[1][1] for x in t]
            ext = (max(ys) if sgn > 0 else min(ys)) if ys else None
            fall = sum(1 for x in t if x[2] != 'WALKING')
            fods = [x[3] for x in t if x[3] is not None]
            ok = ext is not None and (ext <= lim + 3.0 if sgn > 0 else ext >= lim - 3.0) and fall == 0 and fods and max(fods) <= 0.3 * rad + 8.0
            res[key] = {'y_reached': r(ext, 1) if ext is not None else None, 'y_limit': r(lim, 1), 'not_walking_frames': fall,
                        'fod_max': max(fods) if fods else None, 'ok': bool(ok)}
            ok_all = ok_all and bool(ok)
        self.check('R3.4_stairs_hand_rails_block', 'PASS' if ok_all else 'FAIL', 'pushing sideways for 1.2 s (capsule radius %s cm): %s (the capsule '
                   'centre stops at the rail\'s inner face minus the radius, +-3 cm; walking, not lifted onto the rail)' % (rad, res), res)
        res, ok_all = {}, True
        for side in GUARDS:
            t = (R.get('guard_' + side) or {}).get('track') or []
            a = (R.get('guard_' + side + '_after') or {}).get('track') or []
            xs = [x[1][0] for x in t]
            ext = min(xs) if xs else None
            lim = GUARD_AFT_X + rad
            fall = sum(1 for x in t + a if x[2] != 'WALKING')
            last = a[-1] if a else (t[-1] if t else None)
            ok = (ext is not None and ext >= lim - 3.0 and fall == 0 and last is not None and last[4] is not None and dz.get('top') is not None
                  and abs(last[4] - dz['top']) <= 6.0)
            res[side] = {'x_reached': r(ext, 1) if ext is not None else None, 'x_limit': r(lim, 1), 'not_walking_frames': fall,
                         'deck_top_z_at_end': last[4] if last else None, 'ok': bool(ok)}
            ok_all = ok_all and bool(ok)
        self.check('R3.5_platform_guard_rails_block', 'PASS' if ok_all else 'FAIL', 'walking aft for 1.5 s on the turret deck toward its aft edge '
                   '(4.2 m above the main deck) beside the stairs: %s (want stopped at the guard rail x %s + radius, still walking on the '
                   'platform, top z %s)' % (res, GUARD_AFT_X, dz.get('top')), res)

    def stairs_checks(self, R, what, k_up, k_down):
        cfg, dz = R.get('cfg') or {}, R.get('deck_z') or {}
        ok_u, du = self.walk_eval(R.get('up') or {}, cfg, 'up')
        ok_t, dt_ = self.settle_eval(R.get('top') or {}, dz.get('top') if dz.get('top') is not None else 653.0)
        self.check(k_up, 'PASS' if ok_u and ok_t else 'FAIL', '%s ship: the player walks (IA_Move, nothing teleported) from the main deck at '
                   'hull %s up flight 1, the landing and flight 2 toward %s: %s; then 0.8 s standing: %s (want arrived, walking every frame, feet '
                   'on the boxes every frame, no per-frame jump in z or xy over the limits, never under a quarter of the walking speed for '
                   '0.6 s, based on the ship; at the end on the turret deck top z %s +-6). Walk settings %s' % (
                       what, ST_MAIN, ST_TOP, du, dt_, dz.get('top'), cfg), {'walk': du, 'top': dt_})
        ok_d, dd = self.walk_eval(R.get('down') or {}, cfg, 'down')
        ok_b, db = self.settle_eval(R.get('bottom') or {}, dz.get('main') if dz.get('main') is not None else 237.0)
        self.check(k_down, 'PASS' if ok_d and ok_b else 'FAIL', '%s ship: back down from the turret deck to %s: %s; then 0.8 s standing: %s (want '
                   'the same as on the way up; at the end on the main deck top z %s +-6)' % (what, ST_MAIN, dd, db, dz.get('main')),
                   {'walk': dd, 'bottom': db})

    # ---------------------------------------------------------------- r3_stairs_fly
    def start_r3_stairs_fly(self):
        self.D['rec'] = {}

    def ph_r3_stairs_fly(self, el):
        self.run_gen(self.g_stairs_fly)

    def g_stairs_fly(self):
        R = self.D['rec']
        yield from self.to_foot()
        self.set_scheme(self.ship, self.cfg['aim_scheme'])       # Classic, as t8_walk
        self.teleport(self.ship, SPAWN, 0.0)
        yield from self.g_wait(0.4)
        R['cfg'] = self.walk_cfg()
        top_hit = self.deck_hit(self.ship, ST_TOP[0], ST_TOP[1])
        main_hit = self.deck_hit(self.ship, ST_MAIN[0], ST_MAIN[1])
        R['deck_z'] = {'top': r(self.rel(self.ship, top_hit)[2], 1) if top_hit else None,
                       'main': r(self.rel(self.ship, main_hit)[2], 1) if main_hit else None}
        self.tp_hull(ST_MAIN[0], ST_MAIN[1])
        yield from self.g_wait(1.0)
        self.fly_all(1, 0)
        t0 = self.now
        R['spin'] = {}
        while self.now - t0 < 8.0:
            self.r3_sample(R['spin'])
            if math.hypot(*(v3(self.ship.get_velocity())[:2])) >= 3000.0:
                break
            yield
        R['fly_start'] = {'t_s': r(self.now - t0, 2), 'speed_ms': r(math.hypot(*(v3(self.ship.get_velocity())[:2])) / 100.0, 2),
                          'tele': dict((k, self.tele(self.ship).get(k)) for k in ('SpeedMS', 'PitchDeg', 'RollDeg', 'Throttle', 'Scheme'))}
        R['up'] = {}
        yield from self.g_walk(R['up'], ST_TOP, 10.0)
        R['top'] = {}
        yield from self.g_wait(0.6, R['top'])
        R['tele_top'] = dict((k, self.tele(self.ship).get(k)) for k in ('SpeedMS', 'PitchDeg', 'RollDeg'))
        R['down'] = {}
        yield from self.g_walk(R['down'], ST_MAIN, 10.0)
        R['bottom'] = {}
        yield from self.g_wait(0.6, R['bottom'])
        R['tele_end'] = dict((k, self.tele(self.ship).get(k)) for k in ('SpeedMS', 'PitchDeg', 'RollDeg'))
        self.cmd('Aura.Airship.InputClear')

    def end_r3_stairs_fly(self):
        try:
            self.ship.debug_clear_input()
        except Exception:  # noqa: BLE001
            pass
        R = self.D.get('rec') or {}
        self.R['r3']['stairs_fly'] = dict((k, v) for k, v in R.items() if k not in ('up', 'down'))
        self.R['r3']['stairs_fly_tracks'] = {'up': (R.get('up') or {}).get('track'), 'down': (R.get('down') or {}).get('track')}
        self.line('INFO', 'r3_stairs_fly: start %s, top %s, end %s' % (R.get('fly_start'), R.get('tele_top'), R.get('tele_end')))
        self.stairs_checks(R, 'flying (Classic, throttle 1, from %s m/s)' % (R.get('fly_start') or {}).get('speed_ms'),
                           'R3.6_stairs_up_flying', 'R3.7_stairs_down_flying')
        self.set_scheme(self.ship, self.cfg['scheme'])
        self.tp_char(CHAR_FOOT, 0.0)
        self.teleport(self.ship, SPAWN, 0.0)

    # ---------------------------------------------------------------- r3_fanback
    def start_r3_fanback(self):
        self.D['rec'] = {}

    def ph_r3_fanback(self, el):
        self.run_gen(self.g_fanback)

    def fan_expect(self, p0, p1, bones):
        """the first PA box of bones the segment p0 -> p1 enters: (bone, fraction, world point)"""
        m = self.ship.get_editor_property('Mesh')
        best = None
        for b in bones:
            try:
                btr = m.get_socket_transform(b, unreal.RelativeTransformSpace.RTS_WORLD)
            except Exception:  # noqa: BLE001
                continue
            for sn, s in (self.fan_shapes.get(b) or {}).items():
                if 'box' not in s.get('type', '').lower():
                    continue
                str_ = unreal.Transform(location=unreal.Vector(*s['center']),
                                        rotation=unreal.Rotator(roll=s['rot'][2], pitch=s['rot'][0], yaw=s['rot'][1]),
                                        scale=unreal.Vector(1.0, 1.0, 1.0))
                wtr = unreal.MathLibrary.compose_transforms(str_, btr)
                t = _ray_box(p0, p1, wtr, s['ext'])
                if t is not None and (best is None or t < best[1]):
                    best = (b, t, [p0[i] + t * (p1[i] - p0[i]) for i in range(3)], sn)
        return best

    def g_fanback(self):
        R = self.D['rec']
        yield from self.to_foot()
        self.tp_char(CHAR_FOOT, 0.0)
        self.teleport(self.ship, SPAWN, 0.0)
        yield from self.g_wait(0.6)
        m = self.ship.get_editor_property('Mesh')
        fw = v3(self.ship.get_actor_forward_vector())
        for side, (body, rotor, rod) in FAN_BONES.items():
            try:
                c = v3(m.get_socket_location(rotor))
            except Exception:  # noqa: BLE001
                self.err('fan_rotor')
                continue
            p0 = [c[i] - fw[i] * 3000.0 for i in range(3)]
            p1 = [c[i] + fw[i] * 100.0 for i in range(3)]
            res = unreal.SystemLibrary.line_trace_single(self.w, unreal.Vector(*p0), unreal.Vector(*p1), unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
                                                         False, [], unreal.DrawDebugTrace.NONE, True)
            ok, imp, act, comp, bone = _hit_full(res)
            exp = self.fan_expect(p0, p1, (body, rod))
            R[side] = {'rotor_world': r(c, 1), 'rotor_hull': r(self.rel(self.ship, c), 1), 'from': r(p0, 0), 'hit': ok, 'at': r(imp, 1) if imp else None,
                       'actor': act.get_name() if act else None, 'comp': comp.get_name() if comp else None, 'bone': bone,
                       'expect': {'bone': exp[0], 'shape': exp[3], 'at': r(exp[2], 1)} if exp else None,
                       'off_cm': r(dist(imp, exp[2]), 2) if imp and exp else None}
            # a test bullet from behind along the same line
            h0 = self.tele(self.ship).get('Health')
            self.cmd('Aura.MechSentinel.TestBullet %.0f %.0f %.0f %.0f %.0f %.0f 3' % (tuple(p0) + tuple(c)))
            yield from self.g_wait(1.2)
            R[side]['bullet'] = {'health': [h0, self.tele(self.ship).get('Health')]}

    def end_r3_fanback(self):
        R = self.D.get('rec') or {}
        self.R['r3']['fanback'] = R
        ok_all, ok_b = True, True
        for side in FAN_BONES:
            d = R.get(side) or {}
            exp = d.get('expect') or {}
            ok = (d.get('hit') and d.get('actor') == self.ship.get_name() and d.get('comp') == 'Mesh' and exp.get('bone') is not None
                  and d.get('bone') == exp.get('bone') and d.get('off_cm') is not None and d['off_cm'] <= 3.0)
            d['ok'] = bool(ok)
            ok_all = ok_all and bool(ok)
            h = (d.get('bullet') or {}).get('health') or [None, None]
            okb = h[0] is not None and h[1] is not None and abs((h[0] - h[1]) - 3.0) < 0.05
            ok_b = ok_b and okb
        r2 = self.R['r3'].get('fan_shapes_round2')
        self.R['r3']['break_hit_result_types'] = list(AS95_BREAK_TYPES)
        self.check('R3.8_fan_back_collision', 'PASS' if ok_all else 'FAIL', 'Visibility lines from 30 m behind each fan rotor along the ship\'s axis '
                   '(the open fan backs are mesh only): %s (want ship 1\'s Mesh, the PA body the line enters first, at its box face within 3 cm). '
                   'PA_Airship Turbine bodies now %s; round 2 (as_11) %s' % (
                       dict((s, dict((k, (R.get(s) or {}).get(k)) for k in ('rotor_hull', 'bone', 'at', 'expect', 'off_cm'))) for s in FAN_BONES),
                       self.R['r3'].get('fan_shapes'), r2), R)
        self.check('R3.9_fan_back_bullet', 'PASS' if ok_b else 'FAIL', 'Aura.MechSentinel.TestBullet from 30 m behind each fan at its rotor: ship health '
                   '%s (want -3 each)' % dict((s, (R.get(s) or {}).get('bullet')) for s in FAN_BONES))

    # ---------------------------------------------------------------- r3_flyperf
    def start_r3_flyperf(self):
        self.D['rec'] = {}

    def ph_r3_flyperf(self, el):
        self.run_gen(self.g_flyperf)

    def fixed_fps(self, on):
        try:
            eng = unreal.find_object(None, '/Engine/Transient.UnrealEdEngine_0')
            tl_set(eng, {'bUseFixedFrameRate': bool(on), 'FixedFrameRate': FIXED_FPS})
            self.fixed_off = not on
            self.line('INFO', 'fixed frame rate %s' % ('on (30)' if on else 'off for the perf window'))
        except Exception:  # noqa: BLE001
            self.err('fixed_fps_toggle')

    def clear_hud(self):
        if time.time() - self.D.get('_hud', 0.0) < 2.0:
            return
        self.D['_hud'] = time.time()
        try:
            unreal.WidgetLayoutLibrary.remove_all_widgets(self.w)
        except Exception:  # noqa: BLE001
            self.err('remove_all_widgets')

    def xgrab(self, label):
        lab = 'r3pie_' + label
        try:
            with open(os.path.join(AS95_XGRAB, lab + '.req'), 'w') as f:
                f.write(lab + '\n')
            self.R.setdefault('grabs', []).append({'label': label, 'file': os.path.join(AS95_XGRAB, 'x_%s_1.png' % lab), 't': r(self.now),
                                                   'cam_dist_m': self.cam_dist(), 'speed_ms': r(math.hypot(*(v3(self.ship.get_velocity())[:2])) / 100.0, 2)})
            self.line('INFO', 'xgrab %s' % lab)
        except Exception:  # noqa: BLE001
            self.err('xgrab')
        return lab

    def g_grab_wait(self, lab, s=30.0):
        t1 = time.time()
        while time.time() - t1 < s:
            self.clear_hud()
            try:
                if ('-> x_%s_1.png' % lab) in open(os.path.join(AS95_XGRAB, 'log.txt')).read():
                    break
            except Exception:  # noqa: BLE001
                pass
            yield
        t2 = time.time()
        while time.time() - t2 < 1.0:
            yield

    def cam_dist(self):
        try:
            loc, rot = self.cam()
            return r(dist(v3(loc), v3(self.ship.get_actor_location())) / 100.0, 1)
        except Exception:  # noqa: BLE001
            return None

    def g_perf(self, label, secs, ships):
        R = self.D['rec']
        self.cmd('r.GPUCsvStatsEnabled 1')
        before = set(glob.glob(os.path.join(AS95_CSV, '*.csv')))
        info0 = {'cam_dist_m': self.cam_dist(), 'fov': None, 'speed_ms': r(math.hypot(*(v3(self.ship.get_velocity())[:2])) / 100.0, 2)}
        try:
            info0['fov'] = r(float(unreal.GameplayStatics.get_player_camera_manager(self.w, 0).get_fov_angle()), 1)
        except Exception:  # noqa: BLE001
            pass
        self.cmd('csvprofile start')
        t0 = time.time()
        while time.time() - t0 < secs:
            self.clear_hud()
            yield
        self.cmd('csvprofile stop')
        new = []
        t1 = time.time()
        while time.time() - t1 < 30.0:
            new = sorted(set(glob.glob(os.path.join(AS95_CSV, '*.csv'))) - before)
            if new:
                break
            yield
        t2 = time.time()
        while time.time() - t2 < 1.5:
            yield
        try:
            vp = unreal.WidgetLayoutLibrary.get_viewport_size(self.w)
            vp = [float(vp.x), float(vp.y)]
        except Exception:  # noqa: BLE001
            vp = None
        info1 = {'cam_dist_m': self.cam_dist(), 'speed_ms': r(math.hypot(*(v3(self.ship.get_velocity())[:2])) / 100.0, 2)}
        self.R['perf'][label] = {'files': new, 'view': 'chase_flying', 'ships': ships, 'viewport': vp,
                                 'screen_percentage': unreal.SystemLibrary.get_console_variable_float_value('r.ScreenPercentage'),
                                 'nanite': unreal.SystemLibrary.get_console_variable_int_value('r.Nanite'), 'start': info0, 'end': info1}
        R[label] = self.R['perf'][label]
        self.line('INFO' if new else 'WARN', 'perf %s: %s %s -> %s' % (label, new, info0, info1))
        try:
            with open(os.path.join(R2DIR, 'perf.json'), 'w') as f:
                json.dump({'perf': self.R['perf']}, f, indent=1)
        except Exception:  # noqa: BLE001
            self.err('perf_json')

    def g_flyperf(self):
        R = self.D['rec']
        yield from self.to_foot()
        self.tp_char(CHAR_FOOT, 0.0)
        self.teleport(self.ship, SPAWN, 0.0)
        yield from self.g_wait(0.5)
        self.cmd('Aura.Airship.Board 0')
        yield from self.g_wait(1.0)
        R['boarded'] = same(self.pawn(), self.ship)
        if not R['boarded']:
            self.line('FAIL', 'r3_flyperf: Board 0 did not put the player at ship 1\'s helm')
            return
        self.set_scheme(self.ship, self.cfg['aim_scheme'])
        self.teleport(self.ship, SPAWN, 0.0)
        self.fixed_fps(False)
        self.clear_hud()
        self.fly_all(1, 0)
        t0 = time.time()
        while time.time() - t0 < 6.0:
            self.clear_hud()
            yield
        yield from self.g_perf('fly_chase_solo', 10.0, 1)
        lab = self.xgrab('fly_chase_solo')
        yield from self.g_grab_wait(lab)
        # 3 more ships in formation (as_94's FLEET offsets ahead of the main ship), all flown by the same input from rest
        self.cmd('Aura.Airship.InputClear')
        self.teleport(self.ship, SPAWN, 0.0)
        fleet = []
        for k, off in enumerate(FLEET95):
            before = set(s.get_name() for s in self.ships_now())
            self.cmd('Aura.Airship.Spawn')
            t1 = time.time()
            while time.time() - t1 < 1.5:
                yield
            new = [s for s in self.ships_now() if s.get_name() not in before]
            if not new:
                self.line('WARN', 'r3_flyperf: fleet ship %d not spawned' % (k + 1))
                continue
            s = new[0]
            self.wind_off(s)
            self.set_scheme(s, self.cfg['aim_scheme'])
            # to its slot at once: the next Spawn comes out at the same place (60 m ahead of the pawn, 15 m up)
            self.teleport(self.ship, SPAWN, 0.0)
            self.teleport(s, self.world_of(self.ship, off), self.ship.get_actor_rotation().yaw)
            fleet.append(s)
        self.teleport(self.ship, SPAWN, 0.0)
        for k, s in enumerate(fleet):
            self.teleport(s, self.world_of(self.ship, FLEET95[k]), self.ship.get_actor_rotation().yaw)
        R['fleet'] = [s.get_name() for s in fleet]
        t1 = time.time()
        while time.time() - t1 < 2.0:
            self.clear_hud()
            yield
        self.cmd('Aura.Airship.Input 1 0')
        try:
            if valid(self.ship2):
                self.ship2.debug_clear_input()
        except Exception:  # noqa: BLE001
            self.err('ship2_clear')
        t0 = time.time()
        while time.time() - t0 < 6.0:
            self.clear_hud()
            yield
        R['fleet_offsets_hull'] = [r(self.rel(self.ship, v3(s.get_actor_location())), 0) for s in fleet if valid(s)]
        yield from self.g_perf('fly_chase_fleet4', 10.0, 1 + len(fleet))
        R['fleet_offsets_hull_end'] = [r(self.rel(self.ship, v3(s.get_actor_location())), 0) for s in fleet if valid(s)]
        lab = self.xgrab('fly_chase_fleet4')
        yield from self.g_grab_wait(lab)
        self.cmd('Aura.Airship.InputClear')
        self.fixed_fps(True)
        for s in fleet:
            try:
                if valid(s):
                    s.destroy_actor()
            except Exception:  # noqa: BLE001
                self.err('fleet_destroy')

    def end_r3_flyperf(self):
        if self.fixed_off:
            self.fixed_fps(True)
        R = self.D.get('rec') or {}
        self.R['r3']['flyperf'] = R
        got = dict((k, (R.get(k) or {}).get('files')) for k in ('fly_chase_solo', 'fly_chase_fleet4'))
        ok = R.get('boarded') and all(got.values())
        self.check('R3.10_fly_perf_capture', 'INFO' if ok else 'WARN', 'flying chase-camera perf windows (csvprofile, GPU stats; summarised offline '
                   'with csvsum.py against the as_94 baseline): %s; camera / speed %s; fleet %s, offsets in ship 1\'s hull space %s -> %s' % (
                       got, dict((k, ((R.get(k) or {}).get('start'), (R.get(k) or {}).get('end'))) for k in got), R.get('fleet'),
                       R.get('fleet_offsets_hull'), R.get('fleet_offsets_hull_end')), R)


_old59 = globals().get('AS59_RUN')
if _old59 is not None and _old59.phase not in ('finished',):
    print('an as_59 / as_95 run is active (phase %s): stop it first (as_59x_stop.py)' % _old59.phase)
else:
    AS59_RUN = R3Run()
    _ok95 = AS59_RUN.arm()
    for _l in AS59_RUN.R['lines']:
        print(_l)
    print('RESULT: %s' % ('ARMED (poll as_59s_status.py; results in Saved/Airship/round3_pie/)' if _ok95 else 'FAIL: not armed'))
