# as_96_r3_pie_mp.py - round 3 LISTEN-SERVER PIE run (Docs/Airship/round3/EDITOR_STAGE_R3.md 4.2), ONE session:
# Play As Listen Server with 2 players in one process (set_play_mode.sh listen 2 with the editor closed), L_AirshipTest,
# ship 1 (the map's) + ship 2 (Aura.Airship.Spawn), fixed 30 fps game time. It reuses as_60_pie_mp_round2.py's run class
# (exec'd from that file, unchanged: R60 and its helpers, the client acting only through its own injected input) and runs:
#   * as_60's g1_ subset: the host flies ship 1, the CLIENT mans cannon L1 by F (T5.1 / T5.14 / fix 6.1), aims it (T5.3),
#     fires it (T5.4 / T5.10), leaves it (T5.8), mans turret L by F and fires a burst (T5.6, turret aim T5.3);
#   * r3_cannongrab / r3_gungrab: X grabs of both windows while the client gunner fires cannon L1 / turret L;
#   * r3_look: both machines, both ships: every mesh component (SK_Airship and its 3 R3 slots, the HullDetail Nanite
#     component, the turret meshes) with the same mesh, materials, visibility, LOD set-up and bounds on the server and on
#     the client, none on an engine default material (R3L.1); PA_Airship's boxes on the client's copy of ship 1 (Mesh
#     line traces at the stairs, the decks, the hull side and the fan backs) where they are on the server (R3L.2); X grabs
#     of both windows with ship 1 50 m and 120 m from the client (who stands on ship 2's deck): plain, with
#     ShowFlag.LODColoration 1 (the LOD in use on each machine), and once with stat unit on both windows (4.2.5);
#   * r3_stairs_fly: the host flies ship 1 (Classic, throttle 1); from 30 m/s the CLIENT walks with its own IA_Move from
#     the main deck up flight 1, the landing and flight 2 onto the turret deck, rides there while the host turns, walks
#     back down and rides on the main deck through a turn the other way (R3L.3 - R3L.7); p.NetShowCorrections 1 (as_60's
#     settle) logs every correction; X grabs of both windows during both turns;
#   * as_60's g4_ subset: the client flies ship 2, the host's GA_GunShoot from ship 1's deck hits ship 2's bow (PA boxes,
#     crew share, both machines) and a sentinel test bullet hits ship 2's hull side (-3).
# Run (L_AirshipTest open, no PIE, the clone C++ built, the round 3 assets imported, the ini in listen mode;
#   harness/xgrab_mp.sh Saved/Airship/round3_mp/xgrab in the background):
#   a wrapper that sets AS60_SCHEME = 3, AS60_AIM_SCHEME = 0, AS60_LAG_MS = 100.0, AS60_ONLY = () and AS96_ONLY = ()
#   (phase names for a re-run of failing checks: settle / spawn2 always run, and g1_board / g4_setup with their groups)
#   and execs this file:  Docs/Airship/scripts/harness/inbox.sh 60 <wrapper> 180
#   status: inbox.sh 60s Docs/Airship/scripts/ue/as_60s_status.py 60     stop: inbox.sh 60x Docs/Airship/scripts/ue/as_60x_stop.py 60
#   (the run object is AS60_RUN, so as_60's status / stop scripts work; an active as_60 run is never replaced)
# Results: Saved/Airship/round3_mp/ (as_60's file names: r2mp_result.json, r2mp_report.txt, r2mp_log.txt,
#   r2mp_status.txt; xgrab/ the window grabs), scene captures Saved/Airship/captures/round3_mp/.
# In memory only, restored at the end (as_60): fixed frame rate 30, UBurrowerSettings.bEnabled off, p.NetShowCorrections,
# the UAirshipSettings values; ShowFlag.LODColoration back to 2 (no override), stat unit off. The PIE worlds' line
# batchers (MyPlayerController2's debug arrow, the correction capsules) are hidden for the grabs. TEMP_AS60_Capture is
# removed after PIE; nothing is saved, the map is never saved.
# Runs 2026-11-29 (_AirshipWork_logs/scratch/r3ue/run_r3_pie_mp.sh, results Docs/Airship/round3/r3_pie_mp.json):
#  1. full, stopped in r3_look on a harness bug (its record key D['rec'] is the one as_60's rec_update reads every tick).
#  2. full: 15 PASS / 5 FAIL / 3 INFO. R3L.1 failed only on the editor-only CameraProxyMeshComponents; R3L.4-6 on the route
#     (ship 1 flew into AS_CannonWall_Stbd at 61 m/s during the walk down, later into ship 2); R3L.3 on the server copy's
#     stand drift (it still replayed the walk's last 20 cm); ship 2 at the old LOOK2 overlapped the starboard wall.
#  3. fix round (r3_look, r3_stairs_fly): 8 PASS / 1 FAIL / 2 INFO; R3L.6 FAIL on one 1.76 cm correction on flight 1.
import json, math, os, time, traceback  # unreal = inbox namespace

AS96_W = os.path.abspath(unreal.Paths.project_dir())
AS96_AS60 = os.path.join(AS96_W, 'Docs/Airship/scripts/ue/as_60_pie_mp_round2.py')
_as96_src = open(AS96_AS60).read()
exec(compile(_as96_src[:_as96_src.index('\n_old60 = globals()')], AS96_AS60, 'exec'), globals())   # R60 and helpers

AS96_VERSION = 'as_96_r3_pie_mp 2026-11-29 r3 (fix round: route clear of the walls, 90 deg turns, editor-only camera meshes skipped)'
MP2 = os.path.join(OUT, 'round3_mp')                    # as_60's output folder, for this run
CAPS60 = os.path.join(OUT, 'captures', 'round3_mp')
AS96_XGRAB = os.path.join(MP2, 'xgrab')
AS96_D = '/Game/Assets/MyShip/Drivable'
AS96_SK = AS96_D + '/SK_Airship'
AS96_HD = AS96_D + '/SM_AirshipR3_HullDetail'
AS96_MI = {'hull': AS96_D + '/Materials/MI_AirshipR3_Hull', 'props': AS96_D + '/Materials/MI_AirshipR3_Props',
           'moving': AS96_D + '/Materials/MI_AirshipR3_Moving', 'hulldetail': AS96_D + '/Materials/MI_AirshipR3_HullDetail'}
# the ink look (SourceArt/AirshipInk/ue_airship_ink.py) puts its own instances on the same slots
AS96_MI_INK = {'hull': AS96_D + '/Materials/MI_AirshipInk_Hull', 'props': AS96_D + '/Materials/MI_AirshipInk_Props',
               'moving': AS96_D + '/Materials/MI_AirshipInk_Moving', 'hulldetail': AS96_D + '/Materials/MI_AirshipInk_Detail'}
AS96_TURRET_SM = [AS96_D + '/Turret/SM_AirshipTurret_Base', AS96_D + '/Turret/SM_AirshipTurret_Gun']
# hull-space (cm) points of the stairs walk (as as_95, Docs/Airship/round3/stairs_collision.json)
ST_Y = -63.0
ST_MAIN = (220.0, ST_Y)            # main deck, aft of flight 1
ST_TOP = (1200.0, ST_Y)            # turret deck (Hull_Platform_00_0, top z 653)
LOOK2 = (-15000.0, 6000.0, 1600.0)  # r3_look: ship 2 here (the client on its deck), ship 1 50 / 120 m to its port. Run 2 had
                                    # (0, 14000): ship 2 overlapped AS_CannonWall_Stbd (x -3000..3000, y 14300..14700),
                                    # was pushed 3 m up and tilted; -X of the walls L_AirshipTest is empty
LOOK_DISTS = (50.0, 120.0)         # m, ship 1 <-> ship 2 centres in r3_look (LOD1 30-80 m, LOD2 beyond)
STEER = 0.7                        # r3_stairs_fly: the host's steer in the two turns
TURN_S = 4.0                       # game s of each turn (longer while its grab runs)
TURN_CAP_DEG = 90.0                # r3_stairs_fly: steer back to 0 once the ship turned this far (run 2: a 134 deg turn,
                                   # stretched by the window grab, took ship 1 into AS_CannonWall_Stbd at 61 m/s)
FLY_YAW = 180.0                    # r3_stairs_fly: ship 1 starts at SPAWN heading -X, away from both cannon walls
                                   # (x -3000..3000) and from ship 2 at PARK2; L_AirshipTest has nothing else at -X
# Mesh line traces on ship 1 (hull space from -> to), both machines: the stairs and decks (down), the port hull side,
# the hand rail on the landing (from starboard), the fan backs (from 30 m behind each Turbine bone, set at arm)
AS96_PROBES = [('main_deck', (220.0, ST_Y, 1600.0), (220.0, ST_Y, -200.0)), ('flight1', (513.4, ST_Y, 1600.0), (513.4, ST_Y, -200.0)),
               ('landing', (735.0, ST_Y, 1600.0), (735.0, ST_Y, -200.0)), ('flight2', (900.0, ST_Y, 1600.0), (900.0, ST_Y, -200.0)),
               ('top_step', (1050.0, ST_Y, 1600.0), (1050.0, ST_Y, -200.0)), ('turret_deck', (1200.0, ST_Y, 1600.0), (1200.0, ST_Y, -200.0)),
               ('bow_deck', (2850.0, 0.0, 1600.0), (2850.0, 0.0, -200.0)), ('helm_deck', (-890.0, 0.0, 1600.0), (-890.0, 0.0, -200.0)),
               ('hull_side_port', (0.0, -3700.0, 100.0), (0.0, 0.0, 100.0)), ('rail_landing_stbd', (735.0, 400.0, 520.0), (735.0, ST_Y, 520.0))]
FAN_BONES96 = ('Turbine_L', 'Turbine_R')


def _as96_pkg(o):
    try:
        return o.get_path_name().split('.')[0] if o is not None else None
    except Exception:  # noqa: BLE001
        return str(o)


def _as96_mat(m):
    """a material slot as (package, parent package for a MID)"""
    if m is None:
        return (None, None)
    par = None
    try:
        if isinstance(m, unreal.MaterialInstanceDynamic):
            par = _as96_pkg(m.get_editor_property('parent'))
    except Exception:  # noqa: BLE001
        par = '?'
    return (_as96_pkg(m), par)


def _as96_trace_comp(comp, a, b):
    """(hit world point, bone name) of a line trace on that component alone, or (None, None)"""
    try:
        res = comp.line_trace_component(unreal.Vector(*a), unreal.Vector(*b), False, False, False)
    except Exception:  # noqa: BLE001
        return None, None
    if not res:
        return None, None
    if isinstance(res, tuple):
        if isinstance(res[0], bool) and not res[0]:
            return None, None
        loc = next((v3(x) for x in res if isinstance(x, unreal.Vector)), None)
        bone = next((str(x) for x in res if isinstance(x, (unreal.Name, str)) and str(x) not in ('', 'None')), None)
        return loc, bone
    return None, None


class R96(R60):
    def __init__(self):
        R60.__init__(self)
        self.R['version'] = AS96_VERSION
        self.R['r3'] = {'grabs': []}
        self.R['xgrabs'] = self.R['r3']['grabs']
        self.lod_override = False
        self.stat_on = set()
        self.xlog_pos = 0

    # ---------------------------------------------------------------- setup
    def build_phases(self):
        ph = [('settle', 4.0), ('spawn2', 3.0),
              ('g1_board', 3.0), ('g1_mount', 3.0), ('g1_aim', 3.0), ('g1_fire', 3.0), ('r3_cannongrab', 60.0), ('g1_exit', 4.0),
              ('g1_turret', 6.0), ('r3_gungrab', 60.0),
              ('r3_look', 300.0), ('r3_stairs_fly', 240.0),
              ('g4_setup', 3.5), ('g4_hull', 5.0), ('g4_bullet', 3.0)]
        only = tuple(globals().get('AS96_ONLY') or ())
        if only:
            keep = set(['settle', 'spawn2'] + list(only))
            if any(p.startswith('g1_') or p in ('r3_cannongrab', 'r3_gungrab') for p in only):
                keep.add('g1_board')
            if any(p.startswith('g4_') for p in only):
                keep.add('g4_setup')
            if 'r3_cannongrab' in only:
                keep.update(['g1_mount'])
            if 'r3_gungrab' in only:
                keep.update(['g1_turret'])
            ph = [p for p in ph if p[0] in keep]
        return ph

    def arm(self):
        os.makedirs(MP2, exist_ok=True)
        os.makedirs(AS96_XGRAB, exist_ok=True)
        self.R['cfg_r3'] = {'only': tuple(globals().get('AS96_ONLY') or ()), 'look2': LOOK2, 'look_dists_m': LOOK_DISTS, 'steer': STEER,
                            'turn_s': TURN_S}
        ok = R60.arm(self)
        self.line('INFO', '%s: %d phases %s' % (AS96_VERSION, len(self.phases), [p[0] for p in self.phases]))
        return ok

    def write_skips(self):
        pass       # the round 2 listen-server SKIP rows do not belong to this run

    def restore(self):
        R60.restore(self)
        self.lod_color(False)
        for which in list(self.stat_on):
            self.stat_unit(which, False)

    # ---------------------------------------------------------------- generator plumbing (as as_95)
    def run_gen(self, mk, el):
        if 'gen' not in self.D:
            self.D['gen'] = mk()
        try:
            next(self.D['gen'])
            return
        except StopIteration:
            pass
        except Exception:  # noqa: BLE001
            self.err('gen_' + self.phase)
            self.check(self.phase + '_script', 'FAIL', 'the phase script crashed: %s' % traceback.format_exc().strip().splitlines()[-1])
        self.phases[self.pi] = (self.phase, el)      # ends the phase in this tick

    def g_wait(self, s, rec=None, each=None):
        t0 = self.now
        while self.now - t0 < s:
            if each is not None:
                each()
            if rec is not None:
                self.sample96(rec)
            yield

    def g_until(self, cond, max_s, each=None):
        t0 = self.now
        while self.now - t0 < max_s:
            try:
                if cond():
                    return True
            except Exception:  # noqa: BLE001
                self.err('g_until')
            if each is not None:
                each()
            yield
        return False

    def g_roles(self, host, client):
        """as_60's ensure_roles, then wait until the client's own-input steps are done (max 8 s)"""
        self.ensure_roles(host, client)
        ok = yield from self.g_until(lambda: not self.croles or self.croles.get('done'), 8.0)
        yield from self.g_wait(0.3)
        return ok

    # ---------------------------------------------------------------- X grabs of both windows (xgrab_mp.sh)
    def hide_lines(self):
        n = 0
        try:
            for lb in unreal.ObjectIterator(unreal.LineBatchComponent):
                try:
                    w = lb.get_world()
                    if (same(w, self.sw) or same(w, self.cw)) and lb.is_visible():
                        lb.set_visibility(False, False)
                        n += 1
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            self.err('hide_lines')
        if n:
            self.R['r3']['line_batchers_hidden'] = self.R['r3'].get('line_batchers_hidden', 0) + n
        return n

    def cam_rec(self, w):
        try:
            cm = unreal.GameplayStatics.get_player_camera_manager(w, 0)
            loc = v3(cm.get_camera_location())
            out = {'cam': r(loc, 0), 'rot': r([float(cm.get_camera_rotation().pitch), float(cm.get_camera_rotation().yaw)], 1),
                   'fov': r(float(cm.get_fov_angle()), 1)}
            for key, ship in (('ship1', self.ship1_s if same(w, self.sw) else self.ship1_c), ('ship2', self.ship2_s if same(w, self.sw) else self.ship2_c)):
                if valid(ship):
                    out[key + '_m'] = r(dist(loc, self.loc(ship)) / 100.0, 1)
            return out
        except Exception:  # noqa: BLE001
            self.err('cam_rec')
            return None

    def g_grab(self, label, hold=None, max_wall=45.0):
        """asks xgrab_mp.sh for both windows (the host's = the editor's main window, the client's PIE window) and waits
        (frames go on; hold() runs every frame) until both PNGs are logged, or max_wall seconds"""
        if globals().get('AS96_NO_GRABS'):
            return
        self.hide_lines()
        rec = {'label': label, 'phase': self.phase, 't': r(self.now), 'wall_utc': time.strftime('%H:%M:%S', time.gmtime()),
               'host': self.cam_rec(self.sw), 'client': self.cam_rec(self.cw),
               'files': {'main': os.path.join(AS96_XGRAB, 'x_%s_main.png' % label), 'client': os.path.join(AS96_XGRAB, 'x_%s_client.png' % label)}}
        try:
            with open(os.path.join(AS96_XGRAB, label + '.req'), 'w') as f:
                f.write('both\n')
        except Exception:  # noqa: BLE001
            self.err('grab_req')
            return
        self.line('INFO', 'grab %s requested: host %s client %s' % (label, rec['host'], rec['client']))
        t0 = time.time()
        got = set()
        last = 0.0
        while time.time() - t0 < max_wall and len(got) < 2:
            if hold is not None:
                hold()
            if time.time() - last >= 0.4:
                last = time.time()
                try:
                    txt = open(os.path.join(AS96_XGRAB, 'log.txt')).read()
                    for k in ('main', 'client'):
                        if ('-> x_%s_%s.png' % (label, k)) in txt:
                            got.add(k)
                except Exception:  # noqa: BLE001
                    pass
            yield
        rec['got'] = sorted(got)
        rec['wall_s'] = r(time.time() - t0, 1)
        rec['t_end'] = r(self.now)
        self.R['r3']['grabs'].append(rec)
        self.line('INFO' if len(got) == 2 else 'WARN', 'grab %s: %s after %.1f s wall' % (label, sorted(got), time.time() - t0))

    def lod_color(self, on):
        """ShowFlag.LODColoration 1 / 2 (the global show-flag override, applied to every game view: both windows draw the
        LOD each of them picks). Run 2 used VIEWMODE through each machine's player controller: the client's PC has no
        cheat manager, so UGameViewportClient::HandleViewModeCommand ignored it there and only the host's window changed."""
        if not on and not self.lod_override:
            return
        try:
            w = self.sw
            if w is None:
                w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
            unreal.SystemLibrary.execute_console_command(w, 'ShowFlag.LODColoration %d' % (1 if on else 2))
        except Exception:  # noqa: BLE001
            self.err('lod_color')
        self.lod_override = bool(on)
        self.event('lod_coloration', on=bool(on))

    def stat_unit(self, which, on):
        """stat unit on that machine's own viewport (the command through its player controller); it toggles"""
        try:
            if bool(on) == (which in self.stat_on):
                return
            w, pc = (self.sw, self.hpc) if which == 'host' else (self.cw, self.cpc)
            unreal.SystemLibrary.execute_console_command(w, 'stat unit', pc)
            if on:
                self.stat_on.add(which)
            else:
                self.stat_on.discard(which)
            self.event('stat_unit', which=which, on=bool(on))
        except Exception:  # noqa: BLE001
            self.err('stat_unit_' + which)

    # ---------------------------------------------------------------- per-copy reads
    def cmc96(self, c):
        return gp(c, 'character_movement', 'CharacterMovement')

    def floor96(self, c):
        """the CMC's CurrentFloor: [walkable, floor distance cm, floor component name, bone]"""
        try:
            f = gp(self.cmc96(c), 'current_floor', 'CurrentFloor')
            hr = f.get_editor_property('hit_result')
            comp = hit_info(hr)[3]
            bone = None
            try:
                t = tuple(hr.to_tuple())
                bone = next((str(x) for x in t if isinstance(x, (unreal.Name, str)) and str(x) not in ('', 'None')), None)
            except Exception:  # noqa: BLE001
                pass
            return [bool(f.get_editor_property('walkable_floor')), r(float(f.get_editor_property('floor_dist')), 2),
                    comp.get_name() if comp else None, bone]
        except Exception:  # noqa: BLE001
            self.err('floor96')
            return None

    def base96(self, c):
        try:
            a = unreal.Pawn.get_movement_base_actor(c)
            return a.get_name() if a is not None else None
        except Exception:  # noqa: BLE001
            self.err('base96')
            return None

    def mode96(self, c):
        try:
            return en(self.cmc96(c).get_editor_property('movement_mode'))
        except Exception:  # noqa: BLE001
            return None

    def deck_hit96(self, ship, hx, hy, z_hi=1600.0, z_lo=-200.0):
        tr = ship.get_actor_transform()
        a = v3(unreal.MathLibrary.transform_location(tr, unreal.Vector(hx, hy, z_hi)))
        b = v3(unreal.MathLibrary.transform_location(tr, unreal.Vector(hx, hy, z_lo)))
        return _as96_trace_comp(self.deck_comp(ship), a, b)[0]

    def deck_z(self, ship, hx, hy):
        h = self.deck_hit96(ship, hx, hy)
        return r(self.rel(ship, h)[2], 1) if h else None

    def fod96(self, ship, c, rel):
        """(feet over the deck surface under the capsule, that surface's hull z): flat decks only (as as_95)"""
        feet = rel[2] - self.hh(c)
        h = self.deck_hit96(ship, rel[0], rel[1], feet + 60.0, feet - 200.0)
        if h is None:
            return None, None
        top = self.rel(ship, h)[2]
        return r(feet - top, 1), r(top, 1)

    def sample96(self, rec):
        """one row per frame: [t, server copy hull rel, client copy hull rel (in the client's ship copy), modes s/c, bases
        s/c, CMC floors s/c, ship speed m/s, ship yaw, roll, pitch]"""
        try:
            s, c = self.ship1_s, self.ship1_c
            rs, rc = self.rel(s, self.loc(self.cchar_s)), self.rel(c, self.loc(self.cchar_c))
            vs = v3(s.get_velocity())
            rot = s.get_actor_rotation()
            rec.setdefault('track', []).append([r(self.now, 3), r(rs, 1), r(rc, 1), self.mode96(self.cchar_s), self.mode96(self.cchar_c),
                                                self.base96(self.cchar_s), self.base96(self.cchar_c), self.floor96(self.cchar_s),
                                                self.floor96(self.cchar_c), r(math.hypot(vs[0], vs[1]) / 100.0, 2), r(float(rot.yaw), 2),
                                                r(float(rot.roll), 2), r(float(rot.pitch), 2)])
        except Exception:  # noqa: BLE001
            self.err('sample96')

    def walk_cfg(self, c):
        cm, caps = self.cmc96(c), gp(c, 'capsule_component', 'CapsuleComponent')
        d = {}
        for k, n in (('max_walk', 'max_walk_speed'), ('max_step', 'max_step_height'), ('floor_deg', 'walkable_floor_angle')):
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

    # ================================================================ r3_cannongrab / r3_gungrab
    def ph_r3_cannongrab(self, el):
        self.run_gen(self.g_cannongrab, el)

    def g_cannongrab(self):
        P = self.l1_target()
        ok = same(self.gunner(self.ship1_s, 0), self.cchar_s)
        self.D['m'] = ok
        if not ok:
            self.line('WARN', 'r3_cannongrab: the client does not man L1 (%s): grab only' % self.station_of(self.ship1_s, self.cchar_s))
        yield from self.g_wait(0.6, each=lambda: self.aim_pc('client', P))
        n0 = len(self.balls['server'])
        self.inject('client', 'IA_AirshipFire')
        self.D['t_fire'] = self.now
        yield
        yield from self.g_grab('gunner_cannon', hold=lambda: self.aim_pc('client', P))
        self.D['balls'] = len(self.balls['server']) - n0

    def end_r3_cannongrab(self):
        self.line('INFO', 'r3_cannongrab: client on L1 %s, new server balls since the press %s' % (self.D.get('m'), self.D.get('balls')))

    def ph_r3_gungrab(self, el):
        self.run_gen(self.g_gungrab, el)

    def g_gungrab(self):
        Q = self.turret_target()
        ts, tc = self.turret(self.ship1_s, 0), self.turret(self.ship1_c, 0)
        self.D['m'] = same(self.gunner(self.ship1_s, 4), self.cchar_s)
        yield from self.g_wait(1.0, each=lambda: self.aim_pc('client', Q))      # let the heat of g1_turret's burst drop
        s0 = (self.shots(ts), self.shots(tc))
        t0 = self.now

        def hold():
            self.aim_pc('client', Q)
            if self.now - t0 < 2.4:          # under the 3 s overheat
                self.inject('client', 'IA_AirshipFire')
        yield from self.g_grab('gunner_turret', hold=hold)
        while self.now - t0 < 2.6:
            hold()
            yield
        self.D['shots'] = (self.shots(ts) - s0[0], self.shots(tc) - s0[1])
        self.D['heat'] = self.tstate(ts).get('heat')

    def end_r3_gungrab(self):
        self.line('INFO', 'r3_gungrab: client on turret L %s, shots during the grab server / client tracers %s, heat %s' % (
            self.D.get('m'), self.D.get('shots'), self.D.get('heat')))

    # ================================================================ r3_look
    def mesh_comps(self, a, ship):
        """every Static / Skeletal mesh component of actor a (a ship, or one of its turrets): name -> its render set-up,
        places in ship's hull space (each machine's own copy)"""
        out = {}
        for cls in (unreal.SkeletalMeshComponent, unreal.StaticMeshComponent):
            try:
                comps = a.get_components_by_class(cls)
            except Exception:  # noqa: BLE001
                self.err('mesh_comps')
                continue
            for c in comps:
                try:
                    if c.get_class().get_name() == 'CameraProxyMeshComponent':
                        # the editor-only camera visualiser of a CameraComponent (hidden in game, never drawn in a game
                        # view; it sits where that machine's camera boom is): not part of the ship's look
                        self.R['r3'].setdefault('skipped_editor_only', {})[c.get_name()] = c.get_class().get_name()
                        continue
                    d = {'cls': c.get_class().get_name(), 'visible': bool(c.is_visible()), 'hidden_in_game': bool(gp(c, 'hidden_in_game', 'bHiddenInGame', default=False)),
                         'mats': [_as96_mat(c.get_material(i)) for i in range(c.get_num_materials())]}
                    par = c.get_attach_parent()
                    d['parent'] = par.get_name() if par else None
                    d['socket'] = str(c.get_attach_socket_name())
                    if isinstance(c, unreal.SkeletalMeshComponent):
                        d['mesh'] = _as96_pkg(c.get_skeletal_mesh_asset())
                        d['num_lods'] = int(c.get_num_lods())
                        d['forced_lod'] = int(c.get_forced_lod())
                        d['uro'] = gp(c, 'enable_update_rate_optimizations', 'bEnableUpdateRateOptimizations')
                        d['anim_tick'] = en(gp(c, 'visibility_based_anim_tick_option', 'VisibilityBasedAnimTickOption'))
                        d['pa'] = _as96_pkg(gp(c, 'physics_asset_override', 'PhysicsAssetOverride')) or None
                    else:
                        d['mesh'] = _as96_pkg(c.get_editor_property('static_mesh'))
                        d['forced_lod'] = gp(c, 'forced_lod_model', 'ForcedLodModel')
                        d['force_disable_nanite'] = gp(c, 'force_disable_nanite', 'bForceDisableNanite')
                    try:
                        b = unreal.SystemLibrary.get_component_bounds(c)
                        d['bounds_r'] = r(float(b[2]), 1)
                        d['bounds_o'] = r(self.rel(ship, v3(b[0])), 1)
                    except Exception:  # noqa: BLE001
                        self.err('bounds')
                    try:
                        d['hull_loc'] = r(self.rel(ship, v3(c.get_world_location())), 1)
                        rr = c.get_world_rotation()
                        ar = ship.get_actor_rotation()
                        d['rel_rot'] = r([wrap180(float(rr.pitch) - float(ar.pitch)), wrap180(float(rr.yaw) - float(ar.yaw)), wrap180(float(rr.roll) - float(ar.roll))], 2)
                    except Exception:  # noqa: BLE001
                        self.err('comp_loc')
                    out[c.get_name()] = d
                except Exception:  # noqa: BLE001
                    self.err('mesh_comp_one')
        return out

    def look_state(self):
        """both ships (and their turrets) on both machines"""
        st = {}
        for key, sv, cl in (('ship1', self.ship1_s, self.ship1_c), ('ship2', self.ship2_s, self.ship2_c)):
            if not (valid(sv) and valid(cl)):
                st[key] = None
                continue
            st[key] = {'server': self.mesh_comps(sv, sv), 'client': self.mesh_comps(cl, cl), 'turrets': {}}
            for i in (0, 1):
                ts, tc = self.turret(sv, i), self.turret(cl, i)
                st[key]['turrets'][i] = {'server': self.mesh_comps(ts, sv) if ts else None, 'client': self.mesh_comps(tc, cl) if tc else None}
        return st

    def look_eval(self, st):
        """R3L.1: (ok, problems, summary)"""
        probs, summ = [], {}
        try:
            sk = unreal.load_asset(AS96_SK)
            sk_slots = [_as96_pkg(m.get_editor_property('material_interface')) for m in sk.get_editor_property('materials')]
        except Exception:  # noqa: BLE001
            self.err('sk_slots')
            sk_slots = None
        summ['sk_asset_slots'] = sk_slots
        look = AS96_MI_INK if AS96_MI_INK['hull'] in (sk_slots or []) else AS96_MI        # what the hull wears, the whole ship has to
        if sk_slots is not None and sorted(sk_slots) != sorted([look['hull'], look['props'], look['moving']]):
            probs.append('SK_Airship slots %s are not the three MIs of the R3 look or of the ink look' % sk_slots)

        def mat_ok(m, want):
            return m[0] == want or m[1] == want

        def cmp_sets(where, a, b, tol_cm=1.0, places=True, tol_bounds=10.0):
            if a is None or b is None:
                probs.append('%s: missing on %s' % (where, 'server' if a is None else 'client'))
                return
            for n, d in a.items():
                e = b.get(n)
                if e is None:
                    probs.append('%s.%s: on the server, not on the client' % (where, n))
                    continue
                for k in ('cls', 'visible', 'hidden_in_game', 'mats', 'mesh', 'num_lods', 'forced_lod', 'uro', 'anim_tick', 'parent', 'socket', 'force_disable_nanite'):
                    if d.get(k) != e.get(k):
                        probs.append('%s.%s %s: server %s client %s' % (where, n, k, d.get(k), e.get(k)))
                for k, tol in (('hull_loc', tol_cm), ('bounds_o', tol_bounds)):
                    if places and d.get(k) is not None and e.get(k) is not None and dist(d[k], e[k]) > tol:
                        probs.append('%s.%s %s: server %s client %s (%.2f cm)' % (where, n, k, d[k], e[k], dist(d[k], e[k])))
                if places and d.get('bounds_r') is not None and e.get('bounds_r') is not None and abs(d['bounds_r'] - e['bounds_r']) > tol_bounds:
                    probs.append('%s.%s bounds radius: server %s client %s' % (where, n, d['bounds_r'], e['bounds_r']))
                for side, x in (('server', d), ('client', e)):
                    for m in x.get('mats') or []:
                        if m[0] is None or str(m[0]).startswith('/Engine/') or str(m[1] or '').startswith('/Engine/'):
                            probs.append('%s.%s on the %s: engine / missing material %s' % (where, n, side, m))
            extra = sorted(set(b) - set(a))
            if extra:
                summ.setdefault('client_only_components', {})[where] = extra
        for key in ('ship1', 'ship2'):
            S = (st or {}).get(key)
            if not S:
                probs.append('%s: not on both machines' % key)
                continue
            cmp_sets(key, S['server'], S['client'])
            for side in ('server', 'client'):
                comps = S[side]
                m = comps.get('Mesh') or next((v for v in comps.values() if v['cls'] == 'SkeletalMeshComponent'), None)
                hd = next((v for n, v in comps.items() if 'HullDetail' in n), None)
                if m is None or m.get('mesh') != AS96_SK or m.get('num_lods') != 3 or (sk_slots and [x[0] if x[1] is None else x[1] for x in m['mats']] != sk_slots) \
                        or not m.get('visible'):
                    probs.append('%s %s Mesh: %s' % (key, side, m))
                if hd is None or hd.get('mesh') != AS96_HD or not hd.get('visible') or hd.get('hidden_in_game') or \
                        [x[0] if x[1] is None else x[1] for x in hd.get('mats') or []] != [look['hulldetail']] or hd.get('parent') != 'Mesh':
                    probs.append('%s %s HullDetail: %s' % (key, side, hd))
                summ['%s_%s' % (key, side)] = {'mesh': {k: m.get(k) for k in ('mesh', 'num_lods', 'forced_lod', 'mats', 'bounds_r', 'uro', 'anim_tick')} if m else None,
                                               'hulldetail': {k: hd.get(k) for k in ('mesh', 'mats', 'visible', 'parent', 'socket', 'hull_loc', 'rel_rot', 'force_disable_nanite')} if hd else None,
                                               'n_mesh_comps': len(comps)}
            for i, T in (S.get('turrets') or {}).items():
                cmp_sets('%s.turret%d' % (key, i), T.get('server'), T.get('client'), places=False)
                for side in ('server', 'client'):
                    tm = [(n, v) for n, v in (T.get(side) or {}).items() if v.get('mesh') in AS96_TURRET_SM]
                    bad = [(n, v.get('mats')) for n, v in tm if not v.get('mats') or not all(mat_ok(x, look['props']) for x in v['mats']) or not v.get('visible')]
                    if len(tm) < 2 or bad:
                        probs.append('%s turret %d %s: meshes %s, wrong %s' % (key, i, side, [(n, v.get('mesh')) for n, v in tm], bad))
                    summ['%s_turret%d_%s' % (key, i, side)] = [(n, v.get('mesh').split('/')[-1], [x[0].split('/')[-1] if x[0] else None for x in v.get('mats') or []]) for n, v in tm]
        return not probs, probs, summ

    def pa_probes(self):
        """R3L.2: Mesh line traces on ship 1's server copy and the client's copy: hull-space hit points and bones"""
        out = {}
        probes = list(AS96_PROBES)
        try:
            for b in FAN_BONES96:
                p = self.rel(self.ship1_s, v3(self.ship1_s.get_editor_property('Mesh').get_socket_location(b)))
                probes.append(('fan_back_' + b[-1], (p[0] - 3000.0, p[1], p[2]), (p[0] + 300.0, p[1], p[2])))
        except Exception:  # noqa: BLE001
            self.err('fan_probe')
        for name, a, b in probes:
            row = {}
            for key, ship in (('server', self.ship1_s), ('client', self.ship1_c)):
                m = ship.get_editor_property('Mesh')
                hit, bone = _as96_trace_comp(m, self.world_of(ship, a), self.world_of(ship, b))
                row[key] = {'hull': r(self.rel(ship, hit), 2) if hit else None, 'bone': bone}
            hs, hc = row['server']['hull'], row['client']['hull']
            row['d_cm'] = r(dist(hs, hc), 3) if hs and hc else None
            out[name] = row
        return out

    def start_r3_look(self):
        self.D['r3rec'] = {}

    def ph_r3_look(self, el):
        self.run_gen(self.g_look, el)

    def g_look(self):
        R = self.D['r3rec']
        yield from self.g_roles('pilot1', 'foot')
        try:
            self.ship1_s.debug_clear_input()
        except Exception:  # noqa: BLE001
            self.err('clear_input')
        self.set_scheme(self.ship1_s, self.cfg['aim_scheme'])
        self.tp_client(CHAR_FOOT, 0.0)
        yield from self.g_wait(0.5)
        self.tship(self.ship2_s, LOOK2, 0.0)
        self.tship(self.ship1_s, [LOOK2[0], LOOK2[1] - LOOK_DISTS[0] * 100.0, LOOK2[2]], 0.0)
        yield from self.g_wait(1.5)
        p, traced = self.deck_point(self.ship2_s, ST_MAIN[0], ST_MAIN[1], self.cchar_s)
        self.tp_client(p, -90.0)
        R['client_on_ship2'] = {'hull': r(self.rel(self.ship2_s, p), 0), 'traced': traced}
        yield from self.g_wait(2.0)
        R['client_on_ship2']['after_2s'] = {'server': self.char_info(self.cchar_s, self.ship2_s), 'client': self.char_info(self.cchar_c, self.ship2_c)}
        R['state'] = self.look_state()
        R['probes'] = self.pa_probes()
        for d in LOOK_DISTS:
            self.tship(self.ship1_s, [LOOK2[0], LOOK2[1] - d * 100.0, LOOK2[2]], 0.0)

            def aim(d=d):
                self.aim_pc('client', self.loc(self.ship1_c))
                self.look('host', self.yaw(self.ship1_s) + (25.0 if d < 80.0 else 12.0), -10.0)
            yield from self.g_wait(2.5, each=aim)
            R.setdefault('dist', {})['%d' % d] = {'client_cam': self.cam_rec(self.cw), 'host_cam': self.cam_rec(self.sw),
                                                   'client': self.char_info(self.cchar_c, self.ship2_c)}
            tag = '%dm' % d
            yield from self.g_grab('look_' + tag, hold=aim)
            self.lod_color(True)
            yield from self.g_wait(0.5, each=aim)
            yield from self.g_grab('lodcolor_' + tag, hold=aim)
            self.lod_color(False)
            if d == LOOK_DISTS[0]:
                # stat unit sent once, through the host's player controller: STAT goes to GStatProcessingViewportClient,
                # not to the window of the controller that sends it (run 2: sent through both, it toggled twice and showed
                # nowhere; run 3: sent once, both windows showed it). One process draws both windows in the same frame, so
                # its numbers are both machines' together
                self.stat_unit('host', True)
                yield from self.g_wait(1.5, each=aim)
                yield from self.g_grab('statunit_' + tag, hold=aim)
                self.stat_unit('host', False)
        R['state_end'] = self.look_state()
        self.tp_client(CHAR_FOOT, 0.0)
        yield from self.g_wait(0.8)
        self.tship(self.ship2_s, PARK2, 0.0)
        self.tship(self.ship1_s, SPAWN, 0.0)
        yield from self.g_wait(0.5)

    def end_r3_look(self):
        R = self.D.get('r3rec') or {}
        self.lod_color(False)
        for which in list(self.stat_on):
            self.stat_unit(which, False)
        self.R['r3']['look'] = R
        ok, probs, summ = self.look_eval(R.get('state'))
        ok2, probs2, _ = self.look_eval(R.get('state_end'))
        self.check('R3L.1_same_ship_look_both_machines', 'PASS' if ok and ok2 else 'FAIL', 'both ships and their turrets, server copy vs the client\'s '
                   'copy, at the start of the look views and after them: every Static / Skeletal mesh component with the same mesh, materials, '
                   'visibility, LOD count / forced LOD, update-rate optimisation, attachment, hull-space place (1 cm; turrets: not compared, their '
                   'guns turn with the aim) and bounds (10 cm: the rotor bodies spin with each machine\'s own animation time); SK_Airship with '
                   '3 LODs on the slots %s, HullDetail = SM_AirshipR3_HullDetail under Mesh and both turret meshes, on the MIs of the same '
                   'look, nothing on an engine material. Problems: %s / %s; summary %s' % (
                       summ.get('sk_asset_slots'), probs[:12] or 'none', probs2[:6] or 'none', summ), {'problems': probs, 'problems_end': probs2, 'summary': summ})
        P = R.get('probes') or {}
        bad = dict((k, v) for k, v in P.items() if v.get('d_cm') is None or v['d_cm'] > 1.0 or v['server'].get('bone') != v['client'].get('bone'))
        dz = dict((k, (v['server']['hull'] or [None] * 3)[2]) for k, v in P.items() if k in ('main_deck', 'flight1', 'landing', 'flight2', 'top_step', 'turret_deck'))
        ok = bool(P) and not bad
        self.check('R3L.2_pa_boxes_on_the_client', 'PASS' if ok else 'FAIL', 'Mesh line traces (that component alone) on ship 1, the server copy and the '
                   'client\'s copy, %d probes (stairs and decks from above, port hull side, the landing\'s hand rail, both fan backs from 30 m behind): '
                   'want every probe hitting on both machines, hull-space hit points within 1 cm and the same body; failing %s; deck / tread tops '
                   '(server, hull z) %s; all %s' % (len(P), bad or 'none', dz, dict((k, (v['server']['hull'], v['server']['bone'], v['d_cm'])) for k, v in P.items())), P)
        gl = [g for g in self.R['r3']['grabs'] if g.get('phase') == 'r3_look']
        self.check('R3L.0_look_grabs', 'INFO', 'r3_look grabs (look at them: the same ship on both windows, LOD colours where the distances say): %s; '
                   'the client on ship 2\'s deck %s' % ([(g['label'], g.get('got'), (g.get('client') or {}).get('ship1_m'), (g.get('host') or {}).get('ship1_m'))
                                                         for g in gl], R.get('client_on_ship2')))

    # ================================================================ r3_stairs_fly
    def start_r3_stairs_fly(self):
        self.D['r3rec'] = {}

    def ph_r3_stairs_fly(self, el):
        self.run_gen(self.g_stairs_fly, el)

    def cwalk_dir(self, goal):
        """the client's control rotation toward the hull point goal (its own copy, its ship copy)"""
        try:
            rel = self.rel(self.ship1_c, self.loc(self.cchar_c))
            g = self.world_of(self.ship1_c, [goal[0], goal[1], rel[2]])
            rot = unreal.MathLibrary.find_look_at_rotation(self.cchar_c.get_actor_location(), unreal.Vector(*g))
            self.cpc.set_control_rotation(unreal.Rotator(roll=0.0, pitch=-12.0, yaw=float(rot.yaw)))
        except Exception:  # noqa: BLE001
            self.err('cwalk_dir')

    def views(self, cview=None):
        """the host's chase camera behind ship 1 (its control rotation at the ship's yaw); the client's view (yaw offset
        from its ship copy's yaw, pitch) when given"""
        try:
            self.look('host', self.yaw(self.ship1_s), -8.0)
            if cview is not None:
                self.cpc.set_control_rotation(unreal.Rotator(roll=0.0, pitch=float(cview[1]), yaw=float(self.yaw(self.ship1_c) + cview[0])))
        except Exception:  # noqa: BLE001
            self.err('views')

    def g_cwalk(self, rec, goal, max_s):
        """the client walks with its own IA_Move toward goal (hull x, y), one injection per frame; ends within 25 cm of it
        along the line (arrived) or after max_s"""
        t0 = self.now
        st = self.rel(self.ship1_c, self.loc(self.cchar_c))
        d = [goal[0] - st[0], goal[1] - st[1]]
        L = math.hypot(d[0], d[1]) or 1.0
        u = [d[0] / L, d[1] / L]
        rec.update({'goal': list(goal), 'start': r(st, 1), 'len_cm': r(L, 1), 'arrived': False, 't0': r(t0, 3)})
        while True:
            rel = self.rel(self.ship1_c, self.loc(self.cchar_c))
            along = (rel[0] - st[0]) * u[0] + (rel[1] - st[1]) * u[1]
            if along >= L - 25.0:
                rec['arrived'] = True
                break
            if self.now - t0 >= max_s:
                break
            self.look('host', self.yaw(self.ship1_s), -8.0)
            self.cwalk_dir(goal)
            self.inject('client', 'IA_Move', (1.0, 0.0, 0.0))
            self.sample96(rec)
            yield
        rec['t'] = r(self.now - t0, 2)
        rec['end'] = r(self.rel(self.ship1_c, self.loc(self.cchar_c)), 1)

    def g_turn(self, rec, steer, label, cview):
        """the host turns ship 1 (throttle 1, steer) for TURN_S game s and as long as the grab of both windows runs; the
        client stands (no move input), its view at cview (yaw offset from the ship, pitch)"""
        s = self.ship1_s
        s.debug_set_input(1.0, float(steer), 0.0, 0.0, False, False)
        self.event('host_input', input='throttle 1 steer %.2f' % steer)
        rec['yaw0'] = r(self.yaw(s), 2)
        t0 = self.now

        def frame():
            if 'capped_at' not in rec and abs(wrap180(self.yaw(s) - rec['yaw0'])) >= TURN_CAP_DEG:
                rec['capped_at'] = r(self.now - t0, 2)
                s.debug_set_input(1.0, 0.0, 0.0, 0.0, False, False)
                self.event('host_input', input='throttle 1 steer 0 (turned %.0f deg)' % TURN_CAP_DEG)
            self.views(cview)
            self.sample96(rec)
        yield from self.g_wait(1.5, each=frame)
        yield from self.g_grab(label, hold=frame)
        while self.now - t0 < TURN_S:
            frame()
            yield
        rec['yaw1'] = r(self.yaw(s), 2)
        rec['t'] = r(self.now - t0, 2)
        s.debug_set_input(1.0, 0.0, 0.0, 0.0, False, False)
        self.event('host_input', input='throttle 1 steer 0')

    def g_stairs_fly(self):
        R = self.D['r3rec']
        yield from self.g_roles('pilot1', 'foot')
        s = self.ship1_s
        try:
            s.debug_clear_input()
        except Exception:  # noqa: BLE001
            self.err('clear_input')
        self.set_scheme(s, self.cfg['aim_scheme'])          # Classic, as as_95 / g8_jump
        self.tship(s, SPAWN, FLY_YAW)
        yield from self.g_wait(1.0)
        R['hp0'] = {'ship1': self.ship_hp(s), 'ship2': self.ship_hp(self.ship2_s), 'ship1_loc': r(self.loc(s), 0), 'ship2_loc': r(self.loc(self.ship2_s), 0)}
        R['cfg'] = {'client': self.walk_cfg(self.cchar_c), 'server': self.walk_cfg(self.cchar_s)}
        R['deck_z'] = {'server': {'top': self.deck_z(s, *ST_TOP), 'main': self.deck_z(s, *ST_MAIN)},
                       'client': {'top': self.deck_z(self.ship1_c, *ST_TOP), 'main': self.deck_z(self.ship1_c, *ST_MAIN)}}
        p, traced = self.deck_point(s, ST_MAIN[0], ST_MAIN[1], self.cchar_s)
        self.tp_client(p, self.yaw(s))
        R['tp'] = {'hull': r(self.rel(s, p), 0), 'traced': traced}
        self.line('INFO', 'r3_stairs_fly: walk %s, deck tops %s, client onto the main deck %s' % (R['cfg'], R['deck_z'], R['tp']))
        R['s0'] = {}
        yield from self.g_wait(1.5, R['s0'])
        self.log_mark('r3_fly')
        self.look('host', self.yaw(s), -8.0)
        s.debug_set_input(1.0, 0.0, 0.0, 0.0, False, False)
        self.event('host_input', input='throttle 1.00')
        R['spin'] = {}
        t0 = self.now
        while self.now - t0 < 9.0:
            self.views()
            self.sample96(R['spin'])
            if fnum(self.tele(s).get('ForwardSpeedMS'), 0.0) >= 30.0:
                break
            yield
        R['fly_start'] = {'t_s': r(self.now - t0, 2), 'tele': dict((k, self.tele(s).get(k)) for k in ('ForwardSpeedMS', 'PitchDeg', 'RollDeg', 'Throttle', 'Scheme'))}
        self.log_mark('r3_up')
        R['up'] = {}
        yield from self.g_cwalk(R['up'], ST_TOP, 10.0)
        R['top'] = {}
        yield from self.g_wait(0.8, R['top'], each=lambda: self.views())
        self.log_mark('r3_turn_top')
        R['turn_top'] = {}
        yield from self.g_turn(R['turn_top'], STEER, 'ride_turret_deck', (180.0, -22.0))    # looking aft down the stairs
        R['straight1'] = {}
        yield from self.g_wait(1.0, R['straight1'], each=lambda: self.views((180.0, -22.0)))
        self.log_mark('r3_down')
        R['down'] = {}
        yield from self.g_cwalk(R['down'], ST_MAIN, 10.0)
        R['bottom'] = {}
        yield from self.g_wait(0.8, R['bottom'], each=lambda: self.views())
        self.log_mark('r3_turn_main')
        R['turn_main'] = {}
        yield from self.g_turn(R['turn_main'], -STEER, 'ride_main_deck', (0.0, -6.0))       # looking forward at the stairs
        R['straight2'] = {}
        yield from self.g_wait(0.6, R['straight2'], each=lambda: self.views((0.0, -6.0)))
        self.log_mark('r3_end')
        R['tele_end'] = dict((k, self.tele(s).get(k)) for k in ('ForwardSpeedMS', 'PitchDeg', 'RollDeg'))
        R['hp1'] = {'ship1': self.ship_hp(s), 'ship2': self.ship_hp(self.ship2_s), 'ship1_loc': r(self.loc(s), 0)}
        s.debug_set_input(*BRAKE)
        yield from self.g_wait(1.5)
        self.tp_client(CHAR_FOOT, 0.0)
        yield from self.g_wait(0.8)
        try:
            s.debug_clear_input()
        except Exception:  # noqa: BLE001
            self.err('clear_input')
        # the host leaves the helm and goes to the ground platform BEFORE g4_setup teleports ship 1: a character still
        # based on ship 1 would be moved by the teleport as well (as_60 g9 note)
        self.scmd('Aura.Airship.Exit 0')
        yield from self.g_wait(0.6)
        self.tp_host([CHAR_FOOT[0] + 300.0, CHAR_FOOT[1], CHAR_FOOT[2]], 0.0)
        yield from self.g_wait(1.0)
        self.tship(s, SPAWN, 0.0)
        yield from self.g_wait(0.5)

    def corr(self, a, b):
        seg = self.log_between(a, b) or ''
        return {'client': seg.count('*** Client: Error for'), 'server': seg.count('*** Server: Error for'),
                'client_lines': [l[:260] for l in seg.splitlines() if '*** Client: Error for' in l][:3]}

    def walk_eval96(self, rec, cfg, deck_top, ship_names):
        """one walk of the client: its own copy (as as_95's criteria) and the server copy -> (ok, data)"""
        trk = rec.get('track') or []
        dt = 1.0 / FIXED_FPS
        vw = (cfg.get('max_walk') or 600.0) * dt
        out = {'arrived': rec.get('arrived'), 't_s': rec.get('t'), 'frames': len(trk), 'start': rec.get('start'), 'end': rec.get('end')}
        ok = bool(rec.get('arrived')) and bool(trk)
        for who, ri, mi, bi, fi in (('client', 2, 4, 6, 8), ('server', 1, 3, 5, 7)):
            fall = [x[0] for x in trk if x[mi] != 'MOVE_WALKING']
            badfl = [(x[0], x[fi]) for x in trk if not (x[fi] and x[fi][0] and x[fi][1] <= 5.0 and x[fi][2] == 'Mesh')]
            bases = sorted(set(str(x[bi]) for x in trk))
            q = {'not_walking_frames': len(fall), 'not_walking_at': fall[:5], 'floor_bad_frames': len(badfl), 'floor_bad': badfl[:3],
                 'floor_dist': [min(x[fi][1] for x in trk if x[fi]), max(x[fi][1] for x in trk if x[fi])] if any(x[fi] for x in trk) else None,
                 'bases': bases}
            okw = not fall and not badfl and bases == [ship_names[who]]
            if who == 'client':
                dz = [abs(trk[i][ri][2] - trk[i - 1][ri][2]) for i in range(1, len(trk))]
                dxy = [math.hypot(trk[i][ri][0] - trk[i - 1][ri][0], trk[i][ri][1] - trk[i - 1][ri][1]) for i in range(1, len(trk))]
                dz_lim = 1.2 * math.tan(math.radians(36.1)) * vw + 5.0
                dxy_lim = 2.0 * vw + 5.0
                snaps = [(trk[i][0], r(dz[i - 1], 1), r(dxy[i - 1], 1), trk[i][ri]) for i in range(1, len(trk)) if dz[i - 1] > dz_lim or dxy[i - 1] > dxy_lim]
                st = rec.get('start') or (trk[0][ri] if trk else [0, 0, 0])
                g = rec.get('goal') or [0, 0]
                L = math.hypot(g[0] - st[0], g[1] - st[1]) or 1.0
                u = [(g[0] - st[0]) / L, (g[1] - st[1]) / L]
                al = [(x[0], (x[ri][0] - st[0]) * u[0] + (x[ri][1] - st[1]) * u[1]) for x in trk]
                n6 = int(round(0.6 / dt))
                stuck = [r(al[i][0], 2) for i in range(n6, len(al)) if al[i][0] - trk[0][0] >= 0.5 and al[i][1] - al[i - n6][1] < 0.25 * vw * n6]
                q.update({'snaps': snaps[:5], 'snap_limits_cm_per_frame': {'dz': r(dz_lim, 1), 'dxy': r(dxy_lim, 1)}, 'max_dz_frame': r(max(dz), 1) if dz else None,
                          'max_dxy_frame': r(max(dxy), 1) if dxy else None, 'stuck_at': stuck[:5]})
                okw = okw and not snaps and not stuck
            out[who] = q
            ok = ok and okw
        apart = [dist(x[1], x[2]) for x in trk]
        out['copies_apart_cm'] = stats(apart)
        out['copies_apart_limit_cm'] = 60.0
        ok = ok and bool(apart) and max(apart) <= 60.0
        out['ship_speed_ms'] = [min(x[9] for x in trk), max(x[9] for x in trk)] if trk else None
        return ok, out

    def rest_eval96(self, rec, want_top, ship_names, drift_lim=30.0, apart_lim=10.0, apart_from_s=0.0):
        """a stand (or a ride through a turn): both copies walking, on the ship, on a walkable Mesh floor every frame, feet
        on the deck at want_top (hull z +-6 cm, last frame), drift in hull xy <= drift_lim, the copies <= apart_lim apart
        from apart_from_s into it (a stand right after a walk: the server copy still plays the walk's last moves)"""
        trk = rec.get('track') or []
        if not trk:
            return False, {'frames': 0}
        out, ok = {'frames': len(trk)}, True
        for who, ri, mi, bi, fi, ship, c in (('client', 2, 4, 6, 8, self.ship1_c, self.cchar_c), ('server', 1, 3, 5, 7, self.ship1_s, self.cchar_s)):
            fall = sum(1 for x in trk if x[mi] != 'MOVE_WALKING')
            badfl = sum(1 for x in trk if not (x[fi] and x[fi][0] and x[fi][1] <= 5.0 and x[fi][2] == 'Mesh'))
            bases = sorted(set(str(x[bi]) for x in trk))
            # the client's own copy from the first frame (as as_95's settle); the server copy from apart_from_s on: before
            # that it is still replaying the walk's last moves (run 2: 20.8 cm behind at the first frame of the stand)
            dtrk = trk if who == 'client' else ([x for x in trk if x[0] - trk[0][0] >= apart_from_s] or trk)
            drift = max(math.hypot(x[ri][0] - dtrk[0][ri][0], x[ri][1] - dtrk[0][ri][1]) for x in dtrk)
            last = trk[-1][ri]
            fod, top = self.fod96(ship, c, last)
            okw = (fall == 0 and badfl == 0 and bases == [ship_names[who]] and drift <= drift_lim and fod is not None and -6.0 <= fod <= 12.0
                   and top is not None and want_top is not None and abs(top - want_top) <= 6.0)
            out[who] = {'not_walking_frames': fall, 'floor_bad_frames': badfl, 'bases': bases, 'drift_cm': r(drift, 1), 'last_hull': last,
                        'feet_over_deck_cm': fod, 'deck_top_z': top, 'want_top_z': want_top}
            ok = ok and okw
        apart = [dist(x[1], x[2]) for x in trk if x[0] - trk[0][0] >= apart_from_s]
        out['copies_apart_cm'] = stats(apart)
        out['copies_apart_all_cm'] = stats([dist(x[1], x[2]) for x in trk])
        ok = ok and bool(apart) and max(apart) <= apart_lim
        out['limits'] = {'drift_cm': drift_lim, 'copies_apart_cm': apart_lim, 'apart_from_s': apart_from_s, 'feet_over_deck_cm': [-6.0, 12.0], 'deck_top_cm': 6.0}
        return ok, out

    def end_r3_stairs_fly(self):
        try:
            self.ship1_s.debug_clear_input()
        except Exception:  # noqa: BLE001
            pass
        R = self.D.get('r3rec') or {}
        self.R['r3']['stairs_fly'] = dict((k, v) for k, v in R.items() if k not in ('up', 'down', 'turn_top', 'turn_main', 'spin', 's0', 'top', 'bottom', 'straight1', 'straight2'))
        self.R['r3']['stairs_fly_tracks'] = dict((k, (R.get(k) or {}).get('track')) for k in ('up', 'top', 'turn_top', 'down', 'bottom', 'turn_main'))
        cfg = (R.get('cfg') or {}).get('client') or {}
        dz = R.get('deck_z') or {}
        names = {'client': self.ship1_c.get_name(), 'server': self.ship1_s.get_name()}
        top_z = (dz.get('server') or {}).get('top')
        main_z = (dz.get('server') or {}).get('main')
        spd = (R.get('fly_start') or {}).get('tele', {}).get('ForwardSpeedMS')
        c_up, c_top, c_dn, c_tm = (self.corr('r3_up', 'r3_turn_top'), self.corr('r3_turn_top', 'r3_down'),
                                   self.corr('r3_down', 'r3_turn_main'), self.corr('r3_turn_main', 'r3_end'))
        ok_u, du = self.walk_eval96(R.get('up') or {}, cfg, top_z, names)
        ok_t, dtop = self.rest_eval96(R.get('top') or {}, top_z, names, apart_from_s=0.3)
        self.check('R3L.3_client_stairs_up_flying', 'PASS' if ok_u and ok_t else 'FAIL', 'the host flies ship 1 (Classic, throttle 1, from %s m/s); the '
                   'CLIENT walks with its own IA_Move (nothing teleported on the way) from the main deck %s up flight 1, the landing and flight 2 '
                   'toward %s: %s; then 0.8 s standing: %s. Want: arrived; on its own copy walking every frame, the CMC floor a walkable Mesh body '
                   'within 5 cm every frame, based on its ship copy, no per-frame jump over the limits (as as_95 R3.6), never stuck; the server '
                   'copy walking, on the floor and based on ship 1 every frame; the two copies <= 60 cm apart (hull space) while walking; standing '
                   'on the turret deck (top z %s +-6) with the copies <= 10 cm apart from 0.3 s on' % (spd, ST_MAIN, ST_TOP, du, dtop, top_z),
                   {'walk': du, 'top': dtop})
        ok_d, dd = self.walk_eval96(R.get('down') or {}, cfg, main_z, names)
        ok_b, dbot = self.rest_eval96(R.get('bottom') or {}, main_z, names, apart_from_s=0.3)
        self.check('R3L.4_client_stairs_down_flying', 'PASS' if ok_d and ok_b else 'FAIL', 'back down from the turret deck to %s (the ship still '
                   'flying, after the turn): %s; then 0.8 s standing: %s (want as on the way up; at the end on the main deck top z %s +-6)' % (
                       ST_MAIN, dd, dbot, main_z), {'walk': dd, 'bottom': dbot})
        res, okr = {}, True
        for key, want in (('turn_top', top_z), ('turn_main', main_z)):
            T = R.get(key) or {}
            okx, dx = self.rest_eval96(T, want, names)
            turned = abs(wrap180((T.get('yaw1') or 0.0) - (T.get('yaw0') or 0.0))) if T.get('yaw1') is not None else None
            trk = T.get('track') or []
            dx.update({'turned_deg': r(turned, 1) if turned is not None else None, 't_s': T.get('t'),
                       'speed_ms': [min(x[9] for x in trk), max(x[9] for x in trk)] if trk else None,
                       'roll_deg': [min(x[11] for x in trk), max(x[11] for x in trk)] if trk else None})
            okx = okx and turned is not None and turned >= 20.0
            res[key] = dx
            okr = okr and okx
        self.check('R3L.5_client_rides_through_turns', 'PASS' if okr else 'FAIL', 'the host turns ship 1 at throttle 1 (steer %+.1f on the turret deck, '
                   '%+.1f on the main deck, %s s each and as long as the window grab runs, steer back to 0 after %.0f deg); the client stands: turret deck %s; main deck %s (want '
                   'on both copies walking, on a walkable Mesh floor, based on the ship every frame, drift <= 30 cm in hull xy, feet on that deck, '
                   'the copies <= 10 cm apart, the ship turned >= 20 deg)' % (STEER, -STEER, TURN_S, TURN_CAP_DEG, res.get('turn_top'), res.get('turn_main')), res)
        cc = {'walk_up+stand': c_up, 'turn_top+straight': c_top, 'walk_down+stand': c_dn, 'turn_main': c_tm}
        tot = sum(v['client'] for v in cc.values())
        tos = sum(v['server'] for v in cc.values())
        pre = self.corr('r3_fly', 'r3_up')
        self.check('R3L.6_no_rubber_banding', 'PASS' if tot == 0 else 'FAIL', 'movement corrections logged (p.NetShowCorrections 1) from the client\'s '
                   'first step up to the end of the second turn: %s (want 0 client corrections: no rubber-banding); server-side error lines %s; '
                   'before the walk (the teleport onto the deck and the take-off, not judged) %s' % (
                       dict((k, v['client']) for k, v in cc.items()), tos, {'client': pre['client'], 'server': pre['server']}), {'segments': cc, 'before': pre})
        h0, h1 = R.get('hp0') or {}, R.get('hp1') or {}
        okh = h0.get('ship1') is not None and h1.get('ship1') is not None and abs(h1['ship1'] - h0['ship1']) < 0.01
        self.check('R3L.8_route_clear', 'PASS' if okh else 'FAIL', 'ship 1\'s health over the flight %s -> %s (want unchanged: the route '
                   'hit nothing, so R3L.3 - R3L.6 measure the ship, not a crash); ship 2 %s -> %s; ship 1 from %s to %s; turns %s' % (
                       h0.get('ship1'), h1.get('ship1'), h0.get('ship2'), h1.get('ship2'), h0.get('ship1_loc'), h1.get('ship1_loc'),
                       dict((k, {'capped_at_s': (R.get(k) or {}).get('capped_at'), 'yaw0': (R.get(k) or {}).get('yaw0'), 'yaw1': (R.get(k) or {}).get('yaw1')})
                            for k in ('turn_top', 'turn_main'))), {'hp0': h0, 'hp1': h1})
        gl = [g for g in self.R['r3']['grabs'] if g.get('phase') == 'r3_stairs_fly']
        self.check('R3L.7_ride_grabs', 'INFO', 'grabs during the turns: %s; take-off %s; end %s' % (
            [(g['label'], g.get('got'), g.get('wall_s')) for g in gl], R.get('fly_start'), R.get('tele_end')))


_old96 = globals().get('AS60_RUN')
if _old96 is not None and _old96.phase not in ('finished',):
    print('an as_60 / as_96 run is active (phase %s): stop it first (as_60x_stop.py)' % _old96.phase)
else:
    AS60_RUN = R96()
    _ok96 = AS60_RUN.arm()
    if not _ok96:
        AS60_RUN.restore()
        AS60_RUN.remove_temp()
        AS60_RUN.phase = 'finished'
    for _l in AS60_RUN.R['lines']:
        print(_l)
    print('RESULT: %s' % ('ARMED (poll as_60s_status.py; results in Saved/Airship/round3_mp/)' if _ok96 else 'FAIL: not armed'))
