# as_94_r3_views.py - round 3 PIE view runner (EDITOR_STAGE_R3.md 1.3, 4.1.5, 4.1.8, 5): fixed camera views of the airship
# for the frame-time numbers (csvprofile), the look tuning (MI_AirshipR3_Look scalars, live) and the window grabs
# (xgrab_loop.sh). Armed from the inbox like the round 2 harnesses: it places a TEMP_R3V_Cam CameraActor in the editor
# level, starts PIE (the play mode set by set_play_mode.sh: standalone), makes that camera the view target and walks the
# step list one Slate tick at a time; the inbox call returns at once.
# Run (clone editor, the map open, no PIE; xgrab_loop.sh <R3V_XGRAB> running in the background for 'grab' steps):
#   R3V_CFG = {'run': '<name>', 'steps': [...], ...} in the inbox namespace (a small .py that sets it and execs this file)
#   Docs/Airship/scripts/harness/inbox.sh 94 <that .py> 60
# Status: Saved/Airship/r3views/<run>/status.txt; report Saved/Airship/r3views/<run>/report.json; abort: touch
# Saved/Airship/r3views/<run>/abort (PIE ends, TEMP actors removed).
# Steps (tuples): ('view', label, spec) camera for the main ship, kept relative to it every tick; spec =
#   {'target': [x,y,z] hull cm, 'az': deg (0 = bow, 180 = stern, -90 = port), 'el': deg, 'dist': cm, 'fov': deg} or
#   {'cam': [x,y,z], 'look': [x,y,z], 'fov': deg}; fov = the horizontal FOV of the CENTRAL 16:9 crop of the PIE viewport
#   (the camera gets the wider FOV that gives it), 'ship': index into the ship list (0 = main);
#   ('wait', s) wall seconds; ('grab', label) one xgrab_loop.sh request (+2.5 s); ('perf', label, s) csvprofile for s
#   seconds (r.GPUCsvStatsEnabled 1); ('fleet', [[x,y,z,dyaw], ...]) Aura.Airship.Spawn per entry, each ship teleported to
#   the main ship's hull-space point; ('mi', {scalar: value}) MI_AirshipR3_Look scalars in memory (live in PIE; the
#   caller saves the MI on purpose, this script never saves); ('cmd', text) a console command in the PIE world.
#   2026-11-29 (4.1.3 chase flight): ('board',) Aura.Airship.Board 0 and waits up to 3 s until the player's pawn is an
#   AirshipPawn (that ship becomes ship 0); ('chase',) the player's own camera (the ship's chase camera) instead of the TEMP
#   camera; ('zoom', cm) the chase camera's arm target by IA_AirshipZoom injections (the mouse wheel: CameraZoomStep per
#   unit, clamped to CameraArmMin..Max by the ship); every grab / perf then records the camera's distance to ship 0, its
#   FOV, the boom's arm length and ship 0's speed.
# Config: 'main_near' [x,y,z] picks the ship nearest that point (default: the first AirshipPawn); 'spawn_main' True spawns
#   one (Aura.Airship.Spawn) when there is none; 'main_at' {'loc': [x,y,z] or 'player+': [dx,dy,dz], 'yaw': deg or
#   'moon'} teleports the main ship ('moon' = bow toward the brightest directional light's source); 'warm' s after PIE
#   starts (default 8); 'clear_widgets' True removes the UMG widgets (the HUD) every 2 s for clean pictures;
#   'hide_pawn' True hides the player's pawn where it stands (no collision, no movement); 'hide_debug_lines' True hides
#   the PIE world's line batchers every 2 s (the player controller draws a yellow debug arrow from the pawn to the
#   crosshair hit every frame, MyPlayerController2.cpp DrawDebugArrow); 'pin_main' True keeps the main ship at its
#   'main_at' transform every tick, velocities zeroed (StartupMap: an unpiloted ship joins the lane and cruises off).
#   2026-11-29 (editor-stage fixes L3 / L4 / L5): ('mi', {name: value}) also takes [r, g, b] lists (vector parameters, e.g.
#   the palette 'Pal_13_deck'); ('mifile', path, timeout s) waits for a JSON {name: value | [r, g, b]} file written from
#   outside (an interactive tuning round inside one PIE session), applies it like 'mi' and renames it to <path>.applied;
#   ('idpass', label) palette ID grabs of the current view (MI_AirshipR3_Look in memory: LitMix 0, ShadeLift 1, LiftSat 1,
#   Specular 0, InkOpacity 0; the 24 palette colours set black / white / by the bits 0-4 of their slot index; 7 grabs
#   <label>_id_b, _id_w, _id_0 .. _id_4; every touched value restored after): _AirshipWork_logs/scratch/r3fix/idsplit.py
#   decodes them into a per-pixel slot map; ('comp', name, {prop: value}) sets properties on that component of every ship
#   live ('_visible': set_visibility; the render state is re-created by a visibility toggle); config 'cam_in_pie' True
#   spawns the TEMP camera in the PIE world (EnableCheats + summon CameraActor) so the editor level is not modified.
# Runtime only: nothing is saved, the map is never saved (the TEMP camera is removed after PIE).
import json, math, os, time, glob, traceback  # unreal = inbox namespace

R3V_VERSION = 'as_94_r3_views 2026-11-29 fixes (vector mi, mifile, idpass, comp, cam_in_pie)'
R3V_SAVED = os.path.abspath(unreal.Paths.project_saved_dir())
R3V_ROOT = os.path.join(R3V_SAVED, 'Airship', 'r3views')
R3V_XGRAB = os.path.join(R3V_ROOT, 'xgrab')
R3V_CSV = os.path.join(R3V_SAVED, 'Profiling', 'CSV')
R3V_TEMP = 'TEMP_R3V_'
R3V_LOOK = '/Game/Assets/MyShip/Drivable/Materials/MI_AirshipR3_Look'
R3V_PAL = ['paint_yellow', 'paint_ochre', 'paint_orange', 'rust_red', 'rust_dark', 'dark_metal', 'machinery', 'steel', 'copper',
           'brass', 'bolt', 'wood', 'hull_paint', 'deck', 'recess', 'glass', 'keel_block', 'prop_wood', 'prop_metal', 'prop_gun',
           'spare_20', 'spare_21', 'spare_22', 'spare_23']
R3V_PAL_NAMES = ['Pal_%02d_%s' % (i, n) for i, n in enumerate(R3V_PAL)]


def _r3v_v(v):
    return [round(float(v.x), 1), round(float(v.y), 1), round(float(v.z), 1)]


class R3ViewRunner:
    def __init__(self, cfg):
        self.cfg = cfg
        self.run = cfg['run']
        self.out = os.path.join(R3V_ROOT, self.run)
        os.makedirs(self.out, exist_ok=True)
        os.makedirs(R3V_XGRAB, exist_ok=True)
        for f in ('abort', 'done'):
            if os.path.exists(os.path.join(self.out, f)):
                os.remove(os.path.join(self.out, f))
        self.R = {'version': R3V_VERSION, 'run': self.run, 'cfg': cfg, 'lines': [], 'perf': {}, 'grabs': [], 'views': {},
                  'mi': [], 'ships': [], 'status': 'armed', 'errors': []}
        self.les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        self.ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        self.eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        self.w = None
        self.pc = None
        self.cam = None
        self.pin = None
        self.ships = []
        self.view = None
        self.vp = None
        self.last_clear = 0.0
        self.chase = False
        self.zoom_target = None
        self.wait_until = 0.0
        self.finished = False
        self.gen = self.main()
        self.handle = unreal.register_slate_post_tick_callback(self.tick)

    # ------------------------------------------------------------------ bookkeeping
    def line(self, tag, msg):
        self.R['lines'].append('%s %s: %s' % (time.strftime('%H:%M:%S', time.gmtime()), tag, msg))
        self.write()

    def write(self):
        try:
            with open(os.path.join(self.out, 'report.json'), 'w') as f:
                json.dump(self.R, f, indent=1, default=str)
            with open(os.path.join(self.out, 'status.txt'), 'w') as f:
                f.write('%s\n%s\n' % (self.R['status'], self.R['lines'][-1] if self.R['lines'] else ''))
        except Exception:  # noqa: BLE001
            pass

    def err(self, where):
        self.R['errors'].append([where, traceback.format_exc()[-1500:]])
        self.write()

    def cmd(self, c):
        unreal.SystemLibrary.execute_console_command(self.w or self.ues.get_editor_world(), c)
        self.line('INFO', 'console: %s' % c)

    # ------------------------------------------------------------------ geometry
    def ship_tr(self, i=0):
        return self.ships[i].get_actor_transform()

    def hull_pt(self, p, i=0):
        return unreal.MathLibrary.transform_location(self.ship_tr(i), unreal.Vector(*[float(x) for x in p]))

    def fov_full(self, fov169):
        """horizontal FOV of the whole viewport whose central 16:9 crop has fov169"""
        try:
            vp = unreal.WidgetLayoutLibrary.get_viewport_size(self.w)
            vw, vh = float(vp.x), float(vp.y)
        except Exception:  # noqa: BLE001
            vw, vh = 16.0, 9.0
        if vw <= 0 or vh <= 0:
            vw, vh = 16.0, 9.0
        self.vp = [vw, vh]
        cw = min(vw, vh * 16.0 / 9.0)
        return math.degrees(2.0 * math.atan(math.tan(math.radians(fov169) / 2.0) * vw / cw))

    def apply_view(self):
        if self.view is None or self.cam is None or not self.ships:
            return
        try:
            spec = self.view[1]
            i = int(spec.get('ship', 0))
            if 'cam' in spec:
                c = self.hull_pt(spec['cam'], i)
                t = self.hull_pt(spec['look'], i)
            else:
                az, el, d = math.radians(spec['az']), math.radians(spec['el']), float(spec['dist'])
                tl = spec['target']
                off = [d * math.cos(el) * math.cos(az), d * math.cos(el) * math.sin(az), d * math.sin(el)]
                c = self.hull_pt([tl[0] + off[0], tl[1] + off[1], tl[2] + off[2]], i)
                t = self.hull_pt(tl, i)
            rot = unreal.MathLibrary.find_look_at_rotation(c, t)
            self.cam.set_actor_location_and_rotation(c, rot, False, True)
            if self.pc is not None and self.pc.get_view_target() != self.cam:
                self.pc.set_view_target_with_blend(self.cam, 0.0)
        except Exception:  # noqa: BLE001
            self.err('apply_view')
            self.view = None

    def set_view(self, label, spec):
        self.view = (label, spec)
        fov = self.fov_full(float(spec.get('fov', 85.0)))
        try:
            self.cam.camera_component.set_field_of_view(fov)
            self.cam.camera_component.set_editor_property('constrain_aspect_ratio', False)
        except Exception:  # noqa: BLE001
            self.err('fov')
        self.apply_view()
        cl = self.cam.get_actor_location()
        sl = self.ships[int(spec.get('ship', 0))].get_actor_location()
        self.R['views'][label] = {'spec': spec, 'fov_full': round(fov, 2), 'viewport': self.vp, 'cam': _r3v_v(cl),
                                  'ship': _r3v_v(sl), 'dist_m': round((cl - sl).length() / 100.0, 1)}
        self.line('INFO', 'view %s: %s' % (label, self.R['views'][label]))

    # ------------------------------------------------------------------ steps
    def find_ships(self):
        return list(unreal.GameplayStatics.get_all_actors_of_class(self.w, unreal.AirshipPawn))

    def teleport(self, ship, loc, yaw):
        ship.set_actor_location_and_rotation(loc, unreal.Rotator(0.0, 0.0, float(yaw)), False, True)
        h = ship.get_editor_property('HullCollision')
        h.set_physics_linear_velocity(unreal.Vector(0.0, 0.0, 0.0), False, 'None')
        h.set_physics_angular_velocity_in_degrees(unreal.Vector(0.0, 0.0, 0.0), False, 'None')

    def moon_yaw(self):
        best = None
        for a in unreal.GameplayStatics.get_all_actors_of_class(self.w, unreal.DirectionalLight):
            try:
                lc = a.get_component_by_class(unreal.DirectionalLightComponent)
                inten = float(lc.get_editor_property('intensity')) if lc else 0.0
                if lc is not None and not lc.is_visible():
                    continue
                if best is None or inten > best[0]:
                    best = (inten, a)
            except Exception:  # noqa: BLE001
                self.err('moon')
        if best is None:
            return 0.0, None
        f = best[1].get_actor_forward_vector()
        # the light travels along f: its source is at -f; bow toward the source
        yaw = math.degrees(math.atan2(-f.y, -f.x))
        return yaw, {'light': best[1].get_actor_label(), 'intensity': best[0], 'forward': _r3v_v(f * 100.0),
                     'source_elevation_deg': round(math.degrees(math.asin(max(-1.0, min(1.0, -f.z)))), 1)}

    def clear_widgets(self):
        if self.pin is not None and self.ships:
            try:
                self.teleport(self.ships[0], self.pin[0], self.pin[1])
            except Exception:  # noqa: BLE001
                self.err('pin')
                self.pin = None
        if time.time() - self.last_clear < 2.0:
            return
        self.last_clear = time.time()
        if self.cfg.get('clear_widgets', True):
            try:
                unreal.WidgetLayoutLibrary.remove_all_widgets(self.w)
            except Exception:  # noqa: BLE001
                self.err('clear_widgets')
        if self.cfg.get('hide_debug_lines'):
            try:
                n = 0
                for lb in unreal.ObjectIterator(unreal.LineBatchComponent):
                    if lb.get_world() == self.w and lb.is_visible():
                        lb.set_visibility(False, False)
                        n += 1
                if n and not self.R.get('line_batchers_hidden'):
                    self.R['line_batchers_hidden'] = n
                    self.line('INFO', 'hid %d line batcher(s) of the PIE world' % n)
            except Exception:  # noqa: BLE001
                self.err('hide_debug_lines')
                self.cfg['hide_debug_lines'] = False

    def cam_info(self):
        d = {}
        try:
            cm = unreal.GameplayStatics.get_player_camera_manager(self.w, 0)
            loc = cm.get_camera_location()
            d['cam'] = _r3v_v(loc)
            d['fov'] = round(float(cm.get_fov_angle()), 1)
            if self.ships:
                s = self.ships[0]
                d['dist_m'] = round((loc - s.get_actor_location()).length() / 100.0, 1)
                v = s.get_velocity()
                d['speed_ms'] = round(math.hypot(float(v.x), float(v.y)) / 100.0, 2)
                try:
                    d['arm_cm'] = round(float(s.get_editor_property('CameraBoom').get_editor_property('target_arm_length')), 0)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    t = s.get_flight_telemetry()
                    d['pitch'] = round(float(t.get_editor_property('pitch_deg')), 1)
                    d['roll'] = round(float(t.get_editor_property('roll_deg')), 1)
                    d['health'] = round(float(t.get_editor_property('health')), 1)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            self.err('cam_info')
        return d

    def input_sub(self):
        for sb in unreal.ObjectIterator(unreal.EnhancedInputLocalPlayerSubsystem):
            try:
                lp = sb.get_outer()
                if lp.get_class().get_name() == 'LocalPlayer' and lp.get_world() == self.w:
                    return sb
            except Exception:  # noqa: BLE001
                pass
        return None

    def mi_apply(self, vals):
        """MI_AirshipR3_Look in memory: scalars (numbers) and vectors ([r, g, b]); returns what reads back"""
        look = unreal.load_asset(R3V_LOOK)
        MEL = unreal.MaterialEditingLibrary
        got = {}
        for n, v in vals.items():
            if isinstance(v, (list, tuple)):
                MEL.set_material_instance_vector_parameter_value(look, n, unreal.LinearColor(float(v[0]), float(v[1]), float(v[2]), 1.0))
            else:
                MEL.set_material_instance_scalar_parameter_value(look, n, float(v))
        MEL.update_material_instance(look)
        for n, v in vals.items():
            if isinstance(v, (list, tuple)):
                c = MEL.get_material_instance_vector_parameter_value(look, n)
                got[n] = [round(c.r, 4), round(c.g, 4), round(c.b, 4)]
            else:
                got[n] = round(MEL.get_material_instance_scalar_parameter_value(look, n), 4)
        return got

    def mi_read(self, names):
        look = unreal.load_asset(R3V_LOOK)
        MEL = unreal.MaterialEditingLibrary
        out = {}
        for n in names:
            if n.startswith('Pal_') or n == 'InkColor':
                c = MEL.get_material_instance_vector_parameter_value(look, n)
                out[n] = [c.r, c.g, c.b]
            else:
                out[n] = MEL.get_material_instance_scalar_parameter_value(look, n)
        return out

    def g_grab(self, label):
        lab = '%s_%s' % (self.run, label)
        with open(os.path.join(R3V_XGRAB, lab + '.req'), 'w') as f:
            f.write('%s\n' % lab)
        self.R['grabs'].append({'label': label, 'file': os.path.join(R3V_XGRAB, 'x_%s_1.png' % lab),
                                'view': self.view[0] if self.view else ('chase' if self.chase else None),
                                't': time.strftime('%H:%M:%S', time.gmtime()), 'cam': self.cam_info() if self.chase else None})
        self.line('INFO', 'grab %s' % lab)
        t1 = time.time()
        while time.time() - t1 < 30:
            yield 1.0
            try:
                if ('-> x_%s_1.png' % lab) in open(os.path.join(R3V_XGRAB, 'log.txt')).read():
                    break
            except Exception:  # noqa: BLE001
                pass
        yield 1.0

    def spawn_cam_pie(self):
        """a CameraActor in the PIE world (the editor level stays unmodified); None when no route works"""
        # UE 5.8 Python has no GameplayStatics deferred spawn: the cheat manager's Summon spawns a CameraActor in the
        # PIE world (PIE allows cheats)
        try:
            before = set(a.get_name() for a in unreal.GameplayStatics.get_all_actors_of_class(self.w, unreal.CameraActor))
            for c in ('EnableCheats', 'summon CameraActor'):
                unreal.SystemLibrary.execute_console_command(self.w, c, self.pc)
            new = [a for a in unreal.GameplayStatics.get_all_actors_of_class(self.w, unreal.CameraActor) if a.get_name() not in before]
            if new:
                self.line('INFO', 'TEMP camera summoned in the PIE world: %s' % new[0].get_name())
                return new[0]
            self.line('WARN', 'summon CameraActor made no camera in the PIE world')
        except Exception:  # noqa: BLE001
            self.err('spawn_cam_pie')
        return None

    def csv_files(self):
        return set(glob.glob(os.path.join(R3V_CSV, '*.csv')))

    def main(self):
        self.R['status'] = 'starting'
        if self.les.is_in_play_in_editor():
            self.line('FAIL', 'PIE is running: not started')
            return
        ew = self.ues.get_editor_world()
        self.R['map'] = ew.get_name()
        for a in self.eas.get_all_level_actors():
            if a.get_actor_label().startswith(R3V_TEMP):
                self.eas.destroy_actor(a)
        if not self.cfg.get('cam_in_pie'):
            cam = self.eas.spawn_actor_from_class(unreal.CameraActor, unreal.Vector(0.0, 0.0, 5000.0), unreal.Rotator(0.0, 0.0, 0.0))
            cam.set_actor_label(R3V_TEMP + 'Cam')
            self.line('INFO', 'placed %sCam in %s' % (R3V_TEMP, self.R['map']))
        self.les.editor_request_begin_play()
        t0 = time.time()
        while self.ues.get_game_world() is None:
            if time.time() - t0 > 180:
                self.line('FAIL', 'PIE did not start in 180 s')
                return
            yield 0.5
        self.w = self.ues.get_game_world()
        self.line('INFO', 'PIE world %s' % self.w.get_name())
        yield float(self.cfg.get('warm', 8.0))
        self.pc = unreal.GameplayStatics.get_player_controller(self.w, 0)
        if self.cfg.get('cam_in_pie'):
            c = self.spawn_cam_pie()
            cams = [c] if c is not None else []
        else:
            cams = [a for a in unreal.GameplayStatics.get_all_actors_of_class(self.w, unreal.CameraActor)
                    if a.get_actor_label().startswith(R3V_TEMP)]
        if not cams:
            self.line('FAIL', 'no %sCam in the PIE world' % R3V_TEMP)
            return
        self.cam = cams[0]
        if self.cfg.get('hide_pawn'):
            try:
                pw = unreal.GameplayStatics.get_player_pawn(self.w, 0)
                pw.set_actor_hidden_in_game(True)
                pw.set_actor_enable_collision(False)
                cm = pw.get_component_by_class(unreal.CharacterMovementComponent)
                if cm is not None:
                    cm.disable_movement()
                self.line('INFO', 'player pawn %s hidden, no collision, no movement' % pw.get_name())
            except Exception:  # noqa: BLE001
                self.err('hide_pawn')
        ships = self.find_ships()
        if not ships and self.cfg.get('spawn_main'):
            self.cmd('Aura.Airship.Spawn')
            yield 2.0
            ships = self.find_ships()
        if not ships:
            self.line('FAIL', 'no AirshipPawn in the PIE world')
            return
        near = self.cfg.get('main_near')
        if near:
            ships.sort(key=lambda s: (s.get_actor_location() - unreal.Vector(*near)).length())
        self.ships = [ships[0]]
        self.line('INFO', 'main ship %s at %s (%d ships in the world)' % (ships[0].get_name(), _r3v_v(ships[0].get_actor_location()), len(ships)))
        mat = self.cfg.get('main_at')
        if mat:
            yaw = mat.get('yaw', 0.0)
            if yaw == 'moon':
                yaw, info = self.moon_yaw()
                self.R['moon'] = info
                self.line('INFO', 'bow toward the light source: yaw %.1f %s' % (yaw, info))
            if 'player+' in mat:
                pw = unreal.GameplayStatics.get_player_pawn(self.w, 0)
                loc = pw.get_actor_location() + unreal.Vector(*mat['player+'])
            else:
                loc = unreal.Vector(*mat['loc'])
            self.teleport(self.ships[0], loc, yaw)
            self.line('INFO', 'main ship teleported to %s yaw %.1f' % (_r3v_v(loc), yaw))
            if self.cfg.get('pin_main'):
                self.pin = (loc, float(yaw))
            yield 3.0
        self.R['status'] = 'running'
        for st in self.cfg['steps']:
            if os.path.exists(os.path.join(self.out, 'abort')):
                self.line('WARN', 'abort file')
                break
            kind = st[0]
            self.R['status'] = 'running %s' % (st[:2],)
            self.write()
            try:
                if kind == 'view':
                    self.set_view(st[1], st[2])
                    yield 0.2
                elif kind == 'wait':
                    yield float(st[1])
                elif kind == 'grab':
                    # waits for xgrab_loop.sh's line (the X grab of the 5094 px window takes ~8 s and loads the machine:
                    # a perf step must not overlap it)
                    yield from self.g_grab(st[1])
                elif kind == 'perf':
                    self.cmd('r.GPUCsvStatsEnabled 1')
                    before = self.csv_files()
                    c0 = self.cam_info() if self.chase else None
                    self.cmd('csvprofile start')
                    yield float(st[2])
                    self.cmd('csvprofile stop')
                    new = []
                    t1 = time.time()
                    while time.time() - t1 < 30:
                        yield 1.0
                        new = sorted(self.csv_files() - before)
                        if new:
                            break
                    yield 1.0
                    self.R['perf'][st[1]] = {'files': new, 'view': self.view[0] if self.view else ('chase' if self.chase else None),
                                             'cam_start': c0, 'cam_end': self.cam_info() if self.chase else None,
                                             'ships': len(self.find_ships()), 'viewport': self.vp,
                                             'screen_percentage': unreal.SystemLibrary.get_console_variable_float_value('r.ScreenPercentage'),
                                             'nanite': unreal.SystemLibrary.get_console_variable_int_value('r.Nanite')}
                    self.line('INFO' if new else 'WARN', 'perf %s: %s' % (st[1], new))
                elif kind == 'fleet':
                    main = self.ships[0]
                    yaw0 = main.get_actor_rotation().yaw
                    for k, e in enumerate(st[1]):
                        before = set(s.get_name() for s in self.find_ships())
                        self.cmd('Aura.Airship.Spawn')
                        yield 1.5
                        new = [s for s in self.find_ships() if s.get_name() not in before]
                        if not new:
                            self.line('WARN', 'fleet ship %d: Spawn made no ship' % (k + 1))
                            continue
                        loc = self.hull_pt(e[:3])
                        self.teleport(new[0], loc, yaw0 + float(e[3]))
                        self.ships.append(new[0])
                        self.line('INFO', 'fleet ship %d %s at %s' % (k + 1, new[0].get_name(), _r3v_v(loc)))
                    yield 2.0
                elif kind == 'mi':
                    got = self.mi_apply(st[1])
                    self.R['mi'].append({'set': st[1], 'got': got, 'view': self.view[0] if self.view else None})
                    self.line('INFO', 'MI_AirshipR3_Look (memory) %s' % got)
                    yield 0.5
                elif kind == 'mifile':
                    path, t1 = st[1], time.time()
                    self.R['status'] = 'waiting for %s' % path
                    self.write()
                    while not os.path.exists(path) and time.time() - t1 < float(st[2]):
                        if os.path.exists(os.path.join(self.out, 'abort')):
                            break
                        yield 1.0
                    if os.path.exists(path):
                        vals = json.load(open(path))
                        got = self.mi_apply(vals)
                        os.replace(path, path + '.applied')
                        self.R['mi'].append({'set': vals, 'got': got, 'file': path})
                        self.line('INFO', 'mifile %s applied: %d values' % (os.path.basename(path), len(got)))
                    else:
                        self.line('WARN', 'mifile %s: none after %s s' % (path, st[2]))
                    yield 1.0
                elif kind == 'idpass':
                    lab = st[1]
                    keep_n = R3V_PAL_NAMES + ['LitMix', 'ShadeLift', 'LiftSat', 'Specular', 'InkOpacity']
                    keep = self.mi_read(keep_n)
                    try:
                        self.mi_apply({'LitMix': 0.0, 'ShadeLift': 1.0, 'LiftSat': 1.0, 'Specular': 0.0, 'InkOpacity': 0.0})
                        hi = float(self.cfg.get('id_white', 2.0))
                        for tag, fn in (('b', lambda i: 0), ('w', lambda i: 1)) + tuple(
                                (str(b), (lambda bb: (lambda i: (i >> bb) & 1))(b)) for b in range(5)):
                            self.mi_apply(dict((n, [hi * fn(i)] * 3) for i, n in enumerate(R3V_PAL_NAMES)))
                            yield float(self.cfg.get('id_settle', 1.5))
                            yield from self.g_grab('%s_id_%s' % (lab, tag))
                    finally:
                        self.mi_apply(keep)
                    self.line('INFO', 'idpass %s done, MI values restored' % lab)
                    yield 1.0
                elif kind == 'comp':
                    n_set = []
                    for s in self.find_ships():
                        for c in s.get_components_by_class(unreal.PrimitiveComponent):
                            if c.get_name() != st[1]:
                                continue
                            for k, v in st[2].items():
                                if k == '_visible':
                                    c.set_visibility(bool(v), False)
                                else:
                                    c.set_editor_property(k, v)
                            if '_visible' not in st[2]:
                                vis = c.is_visible()
                                c.set_visibility(not vis, False)
                                c.set_visibility(vis, False)
                            n_set.append(s.get_name())
                    self.R.setdefault('comp', []).append({'comp': st[1], 'set': dict((k, str(v)) for k, v in st[2].items()), 'ships': n_set})
                    self.line('INFO' if n_set else 'WARN', 'comp %s %s on %s' % (st[1], st[2], n_set))
                    yield 1.0
                elif kind == 'cmd':
                    self.cmd(st[1])
                    yield 0.5
                elif kind == 'board':
                    self.cmd('Aura.Airship.Board 0')
                    t1 = time.time()
                    pw = None
                    while time.time() - t1 < 3.0:
                        yield 0.2
                        pw = unreal.GameplayStatics.get_player_pawn(self.w, 0)
                        if isinstance(pw, unreal.AirshipPawn):
                            break
                    if isinstance(pw, unreal.AirshipPawn):
                        self.ships = [pw] + [x for x in self.ships if x != pw]
                        self.zoom_target = float(pw.get_editor_property('CameraArmLength'))
                        self.line('INFO', 'boarded %s at %s (arm %s cm, zoom step %s, arm min/max %s / %s)' % (
                            pw.get_name(), _r3v_v(pw.get_actor_location()), self.zoom_target, pw.get_editor_property('CameraZoomStep'),
                            pw.get_editor_property('CameraArmMin'), pw.get_editor_property('CameraArmMax')))
                    else:
                        self.line('FAIL', 'Board 0: the player is not at a helm (pawn %s)' % (pw.get_name() if pw else None))
                elif kind == 'chase':
                    self.view = None
                    self.chase = True
                    pw = unreal.GameplayStatics.get_player_pawn(self.w, 0)
                    self.pc.set_view_target_with_blend(pw, 0.0)
                    try:
                        vp = unreal.WidgetLayoutLibrary.get_viewport_size(self.w)
                        self.vp = [float(vp.x), float(vp.y)]
                    except Exception:  # noqa: BLE001
                        pass
                    yield 0.5
                    self.line('INFO', 'chase camera of %s: %s' % (pw.get_name() if pw else None, self.cam_info()))
                elif kind == 'zoom':
                    pw = self.ships[0] if self.ships else None
                    sub = self.input_sub()
                    ia = unreal.load_asset('/Game/Assets/MyShip/Drivable/Input/IA_AirshipZoom')
                    step = float(pw.get_editor_property('CameraZoomStep')) if pw else 800.0
                    cur = self.zoom_target if self.zoom_target is not None else 6500.0
                    val = (cur - float(st[1])) / step         # wheel up (+) = closer
                    if sub is not None and ia is not None and abs(val) > 1e-3:
                        sub.inject_input_vector_for_action(ia, unreal.Vector(val, 0.0, 0.0), [], [])
                        self.zoom_target = float(st[1])
                    self.line('INFO' if sub is not None and ia is not None else 'WARN', 'zoom %s -> %s cm (IA_AirshipZoom %.3f)' % (cur, st[1], val))
                    yield 0.3
                elif kind == 'shaders':
                    # wait until no ShaderCompileWorker has run for 8 s (the new materials compile on first sight)
                    t1, quiet = time.time(), 0
                    while time.time() - t1 < float(st[1]) and quiet < 8:
                        busy = False
                        for pid in os.listdir('/proc'):
                            if pid.isdigit():
                                try:
                                    if open('/proc/%s/comm' % pid).read().startswith('ShaderCompileWo'):
                                        busy = True
                                        break
                                except Exception:  # noqa: BLE001
                                    pass
                        quiet = 0 if busy else quiet + 1
                        yield 1.0
                    self.line('INFO' if quiet >= 8 else 'WARN', 'shader compiles idle after %.0f s (quiet %d s)' % (time.time() - t1, quiet))
                else:
                    self.line('WARN', 'unknown step %s' % (st,))
            except Exception:  # noqa: BLE001
                self.err('step %s' % (st[:2],))
        self.R['ships'] = [[s.get_name(), _r3v_v(s.get_actor_location()), round(s.get_actor_rotation().yaw, 1)] for s in self.ships
                           if unreal.SystemLibrary.is_valid(s)]

    def cleanup(self, why):
        self.view = None
        try:
            if self.les.is_in_play_in_editor():
                self.les.editor_request_end_play()
        except Exception:  # noqa: BLE001
            self.err('end_play')
        self.R['status'] = 'ending: %s' % why
        self.write()

    def remove_temp(self):
        try:
            for a in self.eas.get_all_level_actors():
                if a.get_actor_label().startswith(R3V_TEMP):
                    self.eas.destroy_actor(a)
        except Exception:  # noqa: BLE001
            self.err('remove_temp')

    def tick(self, dt):
        if self.finished:
            return
        try:
            if self.w is not None and self.ues.get_game_world() is not None:
                self.apply_view()
                self.clear_widgets()
            if self.R['status'].startswith('ending'):
                if self.ues.get_game_world() is None:
                    self.remove_temp()
                    self.R['status'] = 'done'
                    self.line('INFO', 'done (%s)' % self.R['status'])
                    open(os.path.join(self.out, 'done'), 'w').write(time.strftime('%H:%M:%S', time.gmtime()))
                    self.finished = True
                    unreal.unregister_slate_post_tick_callback(self.handle)
                return
            if os.path.exists(os.path.join(self.out, 'abort')):
                self.cleanup('abort file')
                return
            if time.time() < self.wait_until:
                return
            v = next(self.gen)
            self.wait_until = time.time() + float(v or 0.0)
        except StopIteration:
            self.cleanup('steps done')
        except Exception:  # noqa: BLE001
            self.err('tick')
            self.cleanup('script error')


try:
    _old = globals().get('R3V_RUNNER')
    if _old is not None and not _old.finished:
        print('a previous R3ViewRunner (%s) is still running: not started' % _old.run)
    else:
        R3V_RUNNER = R3ViewRunner(globals().pop('R3V_CFG'))
        print('armed %s: %s' % (R3V_VERSION, R3V_RUNNER.run))
except Exception:  # noqa: BLE001
    print(traceback.format_exc())
