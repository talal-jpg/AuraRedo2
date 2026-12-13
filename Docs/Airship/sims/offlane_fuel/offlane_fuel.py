"""Off-lane fuel: an offline check of the lane state machine's fuel rules (UAirshipLaneComponent, CPP_NOTES 19).

A port of the parts of UAirshipLaneComponent::UpdateLane that the fuel touches: the transitions, then
UpdateOffLaneFuel, then the frame's work (who flies the ship). The ship is reduced to its sideways distance from its lane
(m): the pilot's script moves it while the pilot has the helm, the lane brings it home at RETURN_MS while the lane flies.
The zone hysteresis (enter 20 m, exit 40 m) and the settings are the C++ defaults.

Also the replicated byte (OffLaneFuelQ, rounded up) and the HUD's FUEL row text (UAirshipHUDWidget::RefreshLaneValues).

Run from this folder:  python3 -B offlane_fuel.py    (writes offlane_fuel.json, exits 1 on a failed check)
"""
import json
import math
import sys

# ---- UMyMatchSettings defaults ----
OFF_LANE_FUEL = True
FUEL_SECONDS = 45.0
REFILL_SECONDS = 15.0
LOW_SHARE = 0.25
ZONE_ENTER_M = 20.0
ZONE_EXIT_M = 40.0
LANE_PARK_SPEED_MS = 8.0
SHIP_RECALL = True
SHIP_RECALL_DELAY = 20.0
LANE_ASSIST = True
LANE_ASSIST_DELAY = 1.0

# The lane's way home in this model (m/s sideways); the real recall flies at up to ShipRecallSpeed under the ship's
# own limits (slower with the Point & Fly pace)
RETURN_MS = 6.0
DT = 1.0 / 60.0

IN_PROGRESS, COUNTDOWN = 'InProgress', 'Countdown'


def ceil_q(fuel):
    """SetOffLaneFuel's replicated byte: rounded up, 0 only when the tank is empty."""
    return max(0, min(255, math.ceil(fuel * 255.0)))


class Lane:
    def __init__(self):
        self.state = 'NoLane'
        self.fuel = 1.0
        self.q = 255
        self.in_zone = False
        self.lateral = 0.0
        self.speed = 0.0
        self.parked_since = None
        self.log = []
        self.t = 0.0
        self.last_drive = -1e9
        self.state_enter = 0.0

    # ---- helpers as in the C++ ----
    def set_state(self, s, why):
        if s != self.state:
            self.log.append((round(self.t, 2), self.state, s, why, round(self.fuel, 3)))
            self.state = s
            self.state_enter = self.t

    def set_fuel(self, f):
        self.fuel = min(1.0, max(0.0, f))
        self.q = ceil_q(self.fuel)

    def measure(self):
        a = abs(self.lateral)
        self.in_zone = a <= ZONE_EXIT_M if self.in_zone else a <= ZONE_ENTER_M

    def enter_follow(self, s, why):
        self.set_state(s, why)

    def enter_parked(self, why):
        self.set_state('Parked', why)
        self.parked_since = self.t

    def enter_piloted(self, from_follow, why):
        if not self.in_zone:
            self.set_state('OutOfLane', why)
        elif not from_follow or not LANE_ASSIST:
            self.set_state('PilotedInLane', why)
        elif self.state in ('Returning', 'FuelReturn'):
            self.enter_follow('Assist', why)
        else:
            self.set_state('Assist', why)

    def handle_pilot_exit(self, why):
        if self.state == 'FuelReturn' and not self.in_zone:
            self.set_state('Returning', why)
            return
        if self.in_zone and self.speed <= LANE_PARK_SPEED_MS:
            self.enter_follow('Cruising', why)
        else:
            self.enter_parked(why)

    def enter_returning(self, why, fuel_return=False):
        self.set_state('FuelReturn' if fuel_return else 'Returning', why)

    # ---- UpdateOffLaneFuel ----
    def update_fuel(self, dt, phase):
        if not OFF_LANE_FUEL:
            self.set_fuel(1.0)
            return
        if self.state == 'OutOfLane' and phase == IN_PROGRESS:
            self.set_fuel(self.fuel - dt / max(FUEL_SECONDS, 1.0))
        elif self.in_zone and self.state in ('Cruising', 'Waiting', 'Assist', 'PilotedInLane'):
            self.set_fuel(self.fuel + dt / max(REFILL_SECONDS, 0.1))

    # ---- UpdateLane: transitions, fuel, work ----
    def tick(self, inp):
        self.t += DT
        phase = inp.get('phase', IN_PROGRESS)
        piloted = inp.get('piloted', True)
        debug = inp.get('debug', False)
        drive = inp.get('drive', 0.0)  # the pilot's wanted sideways speed (m/s), 0 = no drive key
        drive_input = drive != 0.0 or (piloted and debug)
        self.measure()
        if drive_input:
            self.last_drive = self.t

        s = self.state
        if s == 'NoLane':
            if piloted:
                self.enter_piloted(False, 'team ship, piloted')
            elif self.in_zone and not debug:
                self.enter_follow('Cruising', 'team ship on its lane')
            else:
                self.enter_parked('team ship outside its lane')
        elif s in ('Cruising', 'Waiting'):
            if piloted:
                self.enter_piloted(True, 'pilot boarded')
            elif debug:
                self.enter_parked('debug input')
        elif s == 'Returning':
            if piloted:
                self.enter_piloted(True, 'pilot boarded')
            elif debug:
                self.enter_parked('debug input')
            elif phase != IN_PROGRESS or not SHIP_RECALL:
                self.enter_parked('recall off or match not in progress')
            elif self.in_zone:
                self.enter_follow('Cruising', 'back in its lane')
        elif s == 'Assist':
            if not piloted:
                self.handle_pilot_exit('pilot left')
            elif not self.in_zone:
                self.set_state('OutOfLane', 'left the lane zone')
            elif not LANE_ASSIST:
                self.set_state('PilotedInLane', 'lane assist off')
            elif drive_input:
                self.set_state('PilotedInLane', 'drive input')
        elif s == 'PilotedInLane':
            if not piloted:
                self.handle_pilot_exit('pilot left')
            elif not self.in_zone:
                self.set_state('OutOfLane', 'left the lane zone')
            elif LANE_ASSIST and not drive_input and self.t - max(self.last_drive, self.state_enter) >= LANE_ASSIST_DELAY:
                self.enter_follow('Assist', 'no drive input')
        elif s == 'OutOfLane':
            if not piloted:
                self.handle_pilot_exit('pilot left')
            elif self.in_zone:
                self.set_state('PilotedInLane', 'entered the lane zone')
            elif OFF_LANE_FUEL and self.fuel <= 0.0 and phase == IN_PROGRESS and not debug:
                self.enter_returning('out of off-lane fuel', True)
        elif s == 'FuelReturn':
            if not piloted:
                self.handle_pilot_exit('pilot left')
            elif self.in_zone:
                self.enter_piloted(True, 'back in its lane')
            elif phase != IN_PROGRESS or debug or not OFF_LANE_FUEL:
                self.set_state('OutOfLane', 'fuel return off')
        elif s == 'Parked':
            if piloted:
                self.enter_piloted(False, 'pilot boarded')

        self.update_fuel(DT, phase)

        # ---- The frame's work: who moves the ship ----
        s = self.state
        lane_flies = s in ('Cruising', 'Waiting', 'Assist', 'Returning', 'FuelReturn')
        if s == 'Parked':
            v = 0.0
            if SHIP_RECALL and phase == IN_PROGRESS and not debug and self.t - self.parked_since >= SHIP_RECALL_DELAY:
                self.enter_returning('parked too long (recall)')
        elif lane_flies:
            # The pilot's drive is cleared (Assist, FuelReturn); the lane steers home
            v = -math.copysign(min(RETURN_MS, abs(self.lateral) / DT), self.lateral) if self.lateral else 0.0
        else:
            v = drive
        self.speed = abs(v)
        self.lateral += v * DT


def run(script, seconds, lane=None):
    """script(t) -> the frame's input dict."""
    lane = lane or Lane()
    trace = []
    steps = int(round(seconds / DT))
    for i in range(steps):
        inp = script(lane.t)
        lane.tick(inp)
        if i % 60 == 0:
            trace.append((round(lane.t, 1), lane.state, round(lane.fuel, 3), round(lane.lateral, 1)))
    return lane, trace


def first(lane, to_state, after=0.0):
    for t, a, b, why, fuel in lane.log:
        if b == to_state and t >= after:
            return t, fuel, why
    return None


def hud_fuel_text(state, fuel_client, low=LOW_SHARE):
    """UAirshipHUDWidget::RefreshLaneValues, the FUEL row's value and warning."""
    pct = math.floor(fuel_client * 100.0)
    out = state == 'OutOfLane'
    empty = state == 'FuelReturn' or fuel_client <= 0.0
    refill_state = state in ('Cruising', 'Waiting', 'Assist', 'PilotedInLane')
    if empty:
        text = 'EMPTY'
    elif out:
        text = '%d s LEFT' % math.ceil(fuel_client * FUEL_SECONDS)
    elif pct >= 100:
        text = 'FULL'
    else:
        text = ('REFILL %d%%' % pct) if refill_state else ('%d%%' % pct)
    warn = empty or (out and fuel_client < low)
    return text, warn


def main():
    checks = []
    results = {}

    def check(name, ok, detail):
        checks.append({'check': name, 'ok': bool(ok), 'detail': detail})

    # 1. A pilot flies 60 m out (t = 5..12.5 s) and hovers there: 45 s of fuel, then the lane flies him back
    def s1(t):
        return {'drive': 8.0 if 5.0 <= t < 12.5 else 0.0}

    def s1_hold(t):
        # tries to drive outward the whole time (ignored while the drive is locked)
        return {'drive': 8.0 if t >= 5.0 else 0.0}

    lane, trace = run(s1, 110.0)
    out = first(lane, 'OutOfLane')
    empty = first(lane, 'FuelReturn')
    home = first(lane, 'Assist', after=empty[0] if empty else 0)
    full_at = None
    for t, st, f, lat in trace:
        if home and t > home[0] and f >= 0.999:
            full_at = t
            break
    results['1_fly_out_and_stay'] = {'left_lane_at': out, 'empty_at': empty, 'back_in_lane_at': home, 'full_again_at': full_at,
                                     'log': lane.log}
    burn = empty[0] - out[0] if (out and empty) else None
    check('1a full tank lasts OffLaneFuelSeconds outside the lane', burn is not None and abs(burn - FUEL_SECONDS) < 0.1,
          'burned for %.2f s' % (burn or -1))
    check('1b empty: the lane flies it back (FuelReturn), the pilot\'s outward drive is ignored', empty is not None and home is not None,
          'FuelReturn at %s, Assist at %s' % (empty and empty[0], home and home[0]))
    check('1c back in the lane the tank refills in about OffLaneFuelRefillSeconds',
          full_at is not None and abs(full_at - home[0] - REFILL_SECONDS) <= 1.1, 'full again %.1f s after the lane took it back' % ((full_at or 0) - (home[0] if home else 0)))
    # 1d: the drive key held outward the whole time: ignored on the way home; back in the lane the key takes the helm
    # (Assist -> PilotedInLane), but with an almost empty tank each trip out ends a moment later
    lane, trace = run(s1_hold, 200.0)
    results['1d_drive_key_held'] = {'log': lane.log}
    fr = first(lane, 'FuelReturn')
    home = first(lane, 'Assist', after=fr[0] if fr else 0)
    outs = [e for e in lane.log if e[2] == 'OutOfLane' and home and e[0] > home[0]]
    # Each re-exit carries what refilled while crossing the zone (20 m -> 40 m at 8 m/s = 2.5 s, / 15 s refill = 0.17):
    # 1 s in the lane buys FUEL / REFILL = 3 s outside. The share of time spent out of the lane after the first return:
    t0 = home[0] if home else 0.0
    t_out = 0.0
    prev_t, prev_state = t0, 'Assist'
    for t, a, b, why, fuel in lane.log:
        if t <= t0:
            continue
        if prev_state == 'OutOfLane':
            t_out += t - prev_t
        prev_t, prev_state = t, b
    if prev_state == 'OutOfLane':
        t_out += lane.t - prev_t
    share = t_out / max(lane.t - t0, 1e-6)
    results['1d_drive_key_held']['out_of_lane_share_after_return'] = round(share, 3)
    expected = 2.5 / REFILL_SECONDS
    check('1d drive key held: ignored on the way home; each later trip out carries only what refilled crossing the zone',
          fr is not None and home is not None and outs and all(abs(e[4] - expected) < 0.02 for e in outs),
          'FuelReturn %s, home %s, %d re-exits at fuel %s (zone crossing 2.5 s / refill %.0f s = %.2f); out of the lane %.0f %% of the time after'
          % (fr and fr[0], home and home[0], len(outs), [e[4] for e in outs[:4]], REFILL_SECONDS, expected, 100 * share))

    # 2. Partial use: 30 s out (1/3 left), 5 s in the lane (+1/3), out again: 30 s more
    def s2(t):
        if 5.0 <= t < 35.0:
            return {'drive': 8.0 if t < 12.0 else 0.0}
        if 35.0 <= t < 60.0:
            return {'drive': -8.0 if t < 42.0 else 0.0}
        if t >= 60.0:
            return {'drive': 8.0 if t < 67.0 else 0.0}
        return {}

    lane, trace = run(s2, 140.0)
    empty = first(lane, 'FuelReturn')
    results['2_partial_use'] = {'log': lane.log}
    back_in = first(lane, 'PilotedInLane', after=35.0)
    out2 = first(lane, 'OutOfLane', after=55.0)
    check('2 fuel carries over: what the lane refilled is what the next trip out gets', empty is not None and out2 is not None,
          'back in lane %s (fuel %.3f), out again %s (fuel %.3f), empty %s' % (back_in and back_in[0], back_in[1] if back_in else -1,
                                                                            out2 and out2[0], out2[1] if out2 else -1, empty and empty[0]))
    if out2 and empty:
        check('2b the second trip lasts fuel x OffLaneFuelSeconds', abs((empty[0] - out2[0]) - out2[1] * FUEL_SECONDS) < 0.15,
              'lasted %.2f s for fuel %.3f (= %.2f s)' % (empty[0] - out2[0], out2[1], out2[1] * FUEL_SECONDS))

    # 3. The pilot gets off on the way home: an unpiloted recall (Returning), then Cruising in the lane
    def s3(t):
        return {'drive': 8.0 if 5.0 <= t < 15.0 else 0.0, 'piloted': t < 60.0}

    lane, trace = run(s3, 90.0)
    results['3_pilot_leaves_on_the_way_home'] = {'log': lane.log}
    fr = first(lane, 'FuelReturn')
    ret = first(lane, 'Returning')
    cr = first(lane, 'Cruising', after=60.0)
    check('3 pilot leaves during FuelReturn: Returning, then Cruising in the lane (refilling)', fr and ret and cr and ret[0] >= 60.0 and fr[0] < 60.0,
          'FuelReturn %s, Returning %s, Cruising %s' % (fr and fr[0], ret and ret[0], cr and cr[0]))

    # 4. Debug input (the harness): it burns, but never takes the helm away
    def s4(t):
        return {'drive': 8.0 if 5.0 <= t < 15.0 else 0.0, 'debug': True}

    lane, trace = run(s4, 90.0)
    results['4_debug_input'] = {'log': lane.log, 'fuel_end': lane.fuel}
    check('4 debug input: no FuelReturn (harness tests keep flying)', first(lane, 'FuelReturn') is None,
          'end state %s, fuel %.2f' % (lane.state, lane.fuel))

    # 5. Before the match starts (countdown): no burn
    def s5(t):
        return {'drive': 8.0 if 5.0 <= t < 15.0 else 0.0, 'phase': COUNTDOWN}

    lane, trace = run(s5, 90.0)
    check('5 countdown: no burn out of the lane', lane.fuel == 1.0 and first(lane, 'FuelReturn') is None, 'fuel %.3f' % lane.fuel)

    # 6. The fuel turned off: never a fuel return, the tank reads full
    global OFF_LANE_FUEL
    OFF_LANE_FUEL = False
    lane, trace = run(s1_hold, 90.0)
    OFF_LANE_FUEL = True
    check('6 bOffLaneFuel off: no fuel return, the ship flies out as before', first(lane, 'FuelReturn') is None and lane.state == 'OutOfLane',
          'end state %s, fuel %.2f' % (lane.state, lane.fuel))

    # 7. Empty, piloted at the zone's edge (39 m), straight out: what refilled on the way to the edge is all he gets
    lane = Lane()
    lane.state, lane.in_zone, lane.lateral = 'PilotedInLane', True, 39.0
    lane.set_fuel(0.0)

    def s7(t):
        return {'drive': 8.0}

    lane, trace = run(s7, 20.0, lane)
    out = first(lane, 'OutOfLane')
    fr = first(lane, 'FuelReturn')
    check('7 empty tank: leaving the lane ends in FuelReturn within a second', out and fr and fr[0] - out[0] <= 1.0,
          'OutOfLane %s (fuel %.4f), FuelReturn %s' % (out and out[0], out[1] if out else -1, fr and fr[0]))

    # 8. The replicated byte: 0 only when the server's tank is empty; the HUD's row
    check('8a replicated byte rounds up (0 only when empty)', ceil_q(0.0) == 0 and ceil_q(1e-6) == 1 and ceil_q(1.0) == 255, '')
    rows = {
        'in lane, full': hud_fuel_text('Assist', 1.0),
        'in lane, refilling': hud_fuel_text('PilotedInLane', 0.4),
        'out of lane, 60 %': hud_fuel_text('OutOfLane', 0.6),
        'out of lane, 20 %': hud_fuel_text('OutOfLane', 0.2),
        'fuel return': hud_fuel_text('FuelReturn', 0.0),
        'parked out of lane, 30 %': hud_fuel_text('Parked', 0.3),
    }
    results['8_hud_rows'] = rows
    check('8b HUD row', rows['in lane, full'] == ('FULL', False) and rows['out of lane, 60 %'] == ('27 s LEFT', False)
          and rows['out of lane, 20 %'] == ('9 s LEFT', True) and rows['fuel return'] == ('EMPTY', True)
          and rows['in lane, refilling'] == ('REFILL 40%', False), json.dumps(rows))

    ok = all(c['ok'] for c in checks)
    out = {'settings': {'OffLaneFuelSeconds': FUEL_SECONDS, 'OffLaneFuelRefillSeconds': REFILL_SECONDS, 'OffLaneFuelLowShare': LOW_SHARE,
                        'zone_enter_m': ZONE_ENTER_M, 'zone_exit_m': ZONE_EXIT_M, 'model_return_ms': RETURN_MS},
           'checks': checks, 'results': results, 'pass': ok}
    with open('offlane_fuel.json', 'w') as f:
        json.dump(out, f, indent=1)
    for c in checks:
        print('%s  %s  %s' % ('PASS' if c['ok'] else 'FAIL', c['check'], c['detail']))
    print('ALL PASS' if ok else 'FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
