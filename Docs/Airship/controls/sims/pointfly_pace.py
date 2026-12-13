"""Point & Fly pace (UAirshipSettings::PointFlyPace, AAirshipPawn::ApplyPointFlyPace): the tuned preset against the three
slower versions (Talal 2026-12-13: "too fast ... 10 x slower, or 5 x slower"; turning slower too, "but may be not as
much as move speed"). The versions are registered by scheme_pointfly.py (PACES) as pointfly_5 / pointfly_7_5 /
pointfly_10: moving 5 / 7.5 / 10x slower, turning 2.2 / 2.7 / 3.2x slower (about the square root).

    python3 -B pointfly_pace.py            -> tables, writes pointfly_pace.json (about 2 min, one process)
    python3 -B pointfly_pace.py pointfly_5 -> one version

Moving (host, no latency, from hover 60 m up or from cruise = 20 s of W):
  cruise / boost / reverse top speed, time to 80 % of cruise, brake from cruise (stop = under 1 % of cruise: time,
  distance), coast to half speed, climb / sink rate, climb 3 s then let go (overshoot, settled), sidestep speed and t90.
Turning (the camera is the steering: a camera snap = a heading step):
  heading steps of 10 / 90 / 179 deg at hover (pivot, PFParkSpeed 0 as in pointfly_checks.py steps) and at cruise:
  settled within 0.5 deg, overshoot, peak turn rate; the full turn at cruise (camera held 90 deg ahead): turn rate,
  U-turn time and diameter; a camera swept at 10 deg/s at cruise: how far the hull lags; the brake-drift (M9).
"""
import json
import math
import os
import sys

from airship_sim import Sim, Command, RawInput, run_commands, run_raw, load_scheme, wrap180, DT, D2R, R2D
import metrics
import scheme_pointfly as PF

HERE = os.path.dirname(os.path.abspath(__file__))
KEYS = ('pointfly', 'pointfly_5', 'pointfly_7_5', 'pointfly_10')


def rnd(x, n=2):
    return None if x is None else round(x, n)


def mean(v):
    return sum(v) / len(v) if v else None


def hover(key, **kw):
    s = Sim(load_scheme(key), latency_ms=0.0, alt_agl=60, seed=1, **kw)
    run_commands(s, lambda t, x: Command(), 4.0)
    return s


def cruise(key, **kw):
    s = hover(key, **kw)
    run_commands(s, lambda t, x: Command(thrust=1.0), 20.0)
    return s


def first(log, fn):
    return next((round((i + 1) * DT, 2) for i, r in enumerate(log) if fn(r)), None)


def settle_time(err, tol):
    return next((round(i * DT, 2) for i in range(len(err)) if all(abs(e) < tol for e in err[i:])), None)


# ---------------------------------------------------------------------------------------------------------------------
def moving(key):
    out = {}
    s = hover(key)
    lg = run_commands(s, lambda t, x: Command(thrust=1.0), 20.0)
    v = [r['ForwardSpeedMS'] for r in lg]
    top = mean(v[int(17 / DT):])
    out['cruise_ms'] = rnd(top)
    out['t80_s'] = first(lg, lambda r: r['ForwardSpeedMS'] >= 0.8 * top)
    out['drive_pitch_min_deg'] = rnd(min(r['PitchDeg'] for r in lg))
    blog = run_commands(s, lambda t, x: Command(thrust=1.0, boost=True), 6.0)
    out['boost_peak_ms'] = rnd(max(r['ForwardSpeedMS'] for r in blog))

    s = hover(key)
    lg = run_commands(s, lambda t, x: Command(thrust=-1.0), 12.0)
    out['reverse_ms'] = rnd(-min(r['ForwardSpeedMS'] for r in lg))

    # brake from cruise
    s = cruise(key)
    t0 = s.tele()
    v0, p0, yaw0 = t0['ForwardSpeedMS'], t0['ActorLocCm'], t0['YawDeg'] * D2R
    lg = run_commands(s, lambda t, x: Command(brake=True), 10.0)
    k = next((i for i, r in enumerate(lg) if r['ForwardSpeedMS'] <= 0.01 * v0), None)
    if k is not None:
        p = lg[k]['ActorLocCm']
        out['brake_stop_s'] = rnd((k + 1) * DT)
        out['brake_stop_m'] = rnd(((p[0] - p0[0]) * math.cos(yaw0) + (p[1] - p0[1]) * math.sin(yaw0)) / 100.0, 1)
    else:
        out['brake_stop_s'] = out['brake_stop_m'] = None
    out['brake_flare_deg'] = rnd(max(r['PitchDeg'] for r in lg))

    # S from cruise (Point & Fly's firm slow-down, then the gentle reverse): time to a stop
    s = cruise(key)
    lg = run_commands(s, lambda t, x: Command(thrust=-1.0), 12.0)
    out['s_key_stop_s'] = first(lg, lambda r: r['ForwardSpeedMS'] <= 0.0)

    # coast
    s = cruise(key)
    c0 = s.tele()['ForwardSpeedMS']
    lg = run_commands(s, lambda t, x: Command(), 40.0)
    out['coast_half_s'] = first(lg, lambda r: r['ForwardSpeedMS'] <= 0.5 * c0)

    # vertical
    s = hover(key)
    lg = run_commands(s, lambda t, x: Command(lift=1.0), 5.0)
    out['climb_ms'] = rnd(max(r['VerticalSpeedMS'] for r in lg))
    s = hover(key)
    lg = run_commands(s, lambda t, x: Command(lift=-1.0), 5.0)
    out['sink_ms'] = rnd(-min(r['VerticalSpeedMS'] for r in lg))
    s = hover(key)
    run_commands(s, lambda t, x: Command(lift=1.0), 3.0)
    z_rel = s.tele()['AltitudeM']
    lg = run_commands(s, lambda t, x: Command(), 8.0)
    z = [r['AltitudeM'] for r in lg]
    z_end = mean(z[-30:])
    out['climb_release_overshoot_m'] = rnd(max(z) - z_rel)
    out['climb_release_settle_s'] = settle_time([zz - z_end for zz in z], 0.1)

    # sidestep
    s = hover(key)
    lg = run_commands(s, lambda t, x: Command(strafe=1.0), 5.0)
    final = mean([r['LateralSpeedMS'] for r in lg[int(4 / DT):]])
    out['strafe_ms'] = rnd(final)
    out['strafe_t90_s'] = first(lg, lambda r: r['LateralSpeedMS'] >= 0.9 * final)
    return out


def turning(key):
    out = {}
    steps = []
    for where in ('hover', 'cruise'):
        for dh in (10.0, 90.0, 179.0):
            s = cruise(key) if where == 'cruise' else hover(key, pawn=dict(PFParkSpeed=0.0))
            y0 = s.tele()['YawDeg']
            tgt = wrap180(y0 + dh)
            thr = 1.0 if where == 'cruise' else 0.0
            lg = run_raw(s, lambda t, x: RawInput(throttle=thr, cam_yaw=tgt, look=True), 30.0)
            err = [wrap180(tgt - r['YawDeg']) for r in lg]
            steps.append(dict(where=where, step_deg=dh, settle_s=settle_time(err, 0.5), overshoot_deg=rnd(max(0.0, -min(err))),
                              peak_rate_degs=rnd(max(r['YawRateDegS'] for r in lg), 1), peak_bank_deg=rnd(max(r['RollDeg'] for r in lg), 1)))
    out['steps'] = steps

    # the full turn at cruise (M4 / M5: the camera held 90 deg ahead of the nose)
    s = cruise(key)
    t0 = s.tele()
    v0, p0, y0 = t0['ForwardSpeedMS'], t0['ActorLocCm'], t0['YawDeg']
    right0 = (-math.sin(y0 * D2R), math.cos(y0 * D2R))
    turned, prev, n, rec, rates = 0.0, y0, 0, None, []
    while turned < 180.0 and n < int(60 / DT):
        rec = s.step(s.scheme.command_raw(s, Command(thrust=1.0, steer=1.0)))
        turned += wrap180(rec['YawDeg'] - prev)
        prev = rec['YawDeg']
        rates.append(rec['YawRateDegS'])
        n += 1
    p = rec['ActorLocCm']
    out['uturn_s'] = rnd(n * DT) if turned >= 180.0 else None
    out['uturn_diameter_m'] = rnd(abs((p[0] - p0[0]) * right0[0] + (p[1] - p0[1]) * right0[1]) / 100.0, 1)
    out['uturn_speed_kept_pct'] = rnd(rec['SpeedMS'] / v0 * 100.0, 1)
    out['turn_rate_cruise_degs'] = rnd(max(rates), 1)

    # camera swept at 10 deg/s for 4 s at cruise: the hull's lag behind it (deg) at the end of the sweep
    s = cruise(key)
    y0 = s.tele()['YawDeg']
    T = 4.0
    lg = run_raw(s, lambda t, x: RawInput(throttle=1.0, cam_yaw=wrap180(y0 + 10.0 * min(t, T)), look=True), T + 6.0)
    lag = [wrap180(y0 + 10.0 * min((i + 1) * DT, T) - r['YawDeg']) for i, r in enumerate(lg)]
    k = int(T / DT)
    out['sweep10_lag_deg'] = rnd(mean(lag[k - 15:k]), 1)
    out['sweep10_settle_after_s'] = settle_time(lag[k:], 0.5)

    # the brake-drift (M9: 3 s of X + full turn at cruise, then let go)
    m9 = metrics.m9(key)
    out['drift'] = dict((k, m9[k]) for k in ('slip_1s_deg', 'slip_3s_deg', 'drift_frames_pct', 'yaw_rate_degs', 'speed_kept_pct', 'exit_kick_ms'))
    return out


def run(key):
    cls = load_scheme(key)
    ms, ts = getattr(cls, 'move_slow', 1.0), getattr(cls, 'turn_slow', 1.0)
    r = dict(scheme=key, move_slowdown=ms, turn_slowdown=ts)
    r.update(moving(key))
    r.update(turning(key))
    return r


def print_tables(rows):
    hdr = '%-26s' + ' %12s' * len(rows)
    print(hdr % (('',) + tuple('%gx / %gx' % (r['move_slowdown'], r['turn_slowdown']) for r in rows)))
    keys = ('cruise_ms', 'boost_peak_ms', 'reverse_ms', 't80_s', 'drive_pitch_min_deg', 'brake_stop_s', 'brake_stop_m', 'brake_flare_deg',
            's_key_stop_s', 'coast_half_s', 'climb_ms', 'sink_ms', 'climb_release_overshoot_m', 'climb_release_settle_s', 'strafe_ms',
            'strafe_t90_s', 'turn_rate_cruise_degs', 'uturn_s', 'uturn_diameter_m', 'uturn_speed_kept_pct', 'sweep10_lag_deg',
            'sweep10_settle_after_s')
    for k in keys:
        print(hdr % ((k,) + tuple(str(r.get(k)) for r in rows)))
    for i in range(len(rows[0]['steps'])):
        st = rows[0]['steps'][i]
        name = 'step %s %g deg' % (st['where'], st['step_deg'])
        print(hdr % ((name + ' settle s',) + tuple(str(r['steps'][i]['settle_s']) for r in rows)))
        print(hdr % ((name + ' over deg',) + tuple(str(r['steps'][i]['overshoot_deg']) for r in rows)))
        print(hdr % ((name + ' rate',) + tuple(str(r['steps'][i]['peak_rate_degs']) for r in rows)))
    for k in rows[0]['drift']:
        print(hdr % (('drift ' + k,) + tuple(str(r['drift'][k]) for r in rows)))


if __name__ == '__main__':
    keys = [a for a in sys.argv[1:] if not a.startswith('-')] or list(KEYS)
    rows = [run(k) for k in keys]
    print_tables(rows)
    if len(keys) == len(KEYS):
        with open(os.path.join(HERE, 'pointfly_pace.json'), 'w') as f:
            json.dump(rows, f, indent=1)
        print('wrote pointfly_pace.json')
