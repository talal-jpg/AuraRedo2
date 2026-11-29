#!/usr/bin/env python3
"""bs_report.py - offline checks of bs_pie.py runs (plain python3, no editor).

usage: bs_report.py <run dir> [<run dir> ...]   (Saved/BeamSplash/pie/<run>, each with result.json)
       optional --log <Saved/Logs/Aura.log copy> to match the "splash of N cm" LogBeam lines (in shot order per run)

Per shot: hold, the server's charge, the relay radius against 600 x (0.1 + 0.9 x min(t / 2.5, 1)), ArcTargets vs the
log's splash counts, the zone (max radius, grow / fade, life), the arcs (count, spread, life), the preview (follows the
crosshair hit, radius vs the charge, gone at the release) and, in listen runs, the client's relay replica and which
worlds held previews and zones.
"""
import json
import re
import sys

R, MIN, FULL = 600.0, 0.1, 2.5


def expected(t):
    return R * (MIN + (1.0 - MIN) * min(max(t, 0.0) / FULL, 1.0))


def dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def shot_report(s, log_line):
    out = []
    ok = True
    objs = s['objs']
    by = lambda kind: {k: o for k, o in objs.items() if o['kind'] == kind}
    relays, zones, arcs, previews = by('relay'), by('zone'), by('arc'), by('preview')
    server_relays = [o for o in relays.values() if o['world'] in ('server', 'standalone')]
    client_relays = [o for o in relays.values() if o['world'] == 'client']
    held = s.get('held') or 0.0
    charge = s.get('charge_server')
    exp = expected(charge if charge is not None else held)
    out.append('shot %d: %s holds %.3f s (server charge %s) -> expected radius %.1f cm' % (
        s['index'], s['shooter'], held, '%.3f s' % charge if charge is not None else '?', exp))
    if s.get('aim_mode') == 'ground' or not server_relays:
        out.append('  no relay (aimed at the ground: no enemy hit)' if not server_relays else '')
    for rl in server_relays:
        d = abs(rl['radius'] - exp)
        good = d < 0.5
        ok &= good
        out.append('  relay (%s): radius %.1f (%s, diff %.2f), centre %s, %d arc target(s), alive %.2f s, sentinels within the radius at its first frame (cm from centre): %s' % (
            rl['world'], rl['radius'], 'PASS' if good else 'FAIL', d, rl['center'], len(rl['arc_targets']),
            rl['gone'] - rl['first'] if 'gone' in rl else -1, rl.get('sentinels_near_at_relay')))
        if log_line:
            m = re.search(r'splash of (\d+) cm: (\d+) character\(s\) and (\d+) sentinel\(s\)', log_line)
            if m:
                n = int(m.group(2)) + int(m.group(3))
                good = (int(m.group(1)) == round(rl['radius'])) and (len(rl['arc_targets']) == min(n, 24))
                ok &= good
                out.append('  log: "%s" -> radius %s cm, %d enemies; ArcTargets %d: %s' % (
                    m.group(0), m.group(1), n, len(rl['arc_targets']), 'PASS' if good else 'FAIL'))
        for cr in client_relays:
            good = abs(cr['radius'] - rl['radius']) < 0.01 and dist(cr['center'], rl['center']) < 1.0 and len(cr['arc_targets']) == len(rl['arc_targets']) \
                and all(dist(a, b) < 1.0 for a, b in zip(cr['arc_targets'], rl['arc_targets']))
            ok &= good
            out.append('  client replica: radius %.1f, centre %s (%.2f cm off), %d arc targets (max %.2f cm off), alive %.2f s: %s' % (
                cr['radius'], cr['center'], dist(cr['center'], rl['center']), len(cr['arc_targets']),
                max([dist(a, b) for a, b in zip(cr['arc_targets'], rl['arc_targets'])] or [0.0]),
                cr['gone'] - cr['first'] if 'gone' in cr else -1, 'PASS' if good else 'FAIL'))
    for z in zones.values():
        smp = z.get('samples') or []
        grow = next((x[0] for x in smp if x[1] >= z['max_radius'] - 0.05), None)
        rl = next((r for r in relays.values() if r['world'] == z['world']), None)
        good = rl is not None and abs(z['max_radius'] - rl['radius']) < 0.5 and 'gone' in z and smp and smp[-1][2] < 0.02
        ok &= bool(good)
        out.append('  zone (%s): max radius %.1f (relay %.1f), full at +%.2f s, opacity %.3f -> %.3f, destroyed +%.2f s after it appeared: %s' % (
            z['world'], z['max_radius'], rl['radius'] if rl else -1, (grow - z['first']) if grow is not None else -1,
            smp[0][2] if smp else -1, smp[-1][2] if smp else -1, z['gone'] - z['first'] if 'gone' in z else -1, 'PASS' if good else 'FAIL'))
    for world in sorted(set(o['world'] for o in zones.values())):
        n = sum(1 for o in zones.values() if o['world'] == world)
        ok &= n == 1
        out.append('  zones in the %s world: %d (%s)' % (world, n, 'PASS' if n == 1 else 'FAIL: more than one'))
    if server_relays:
        rl = server_relays[0]
        for world in sorted(set(o['world'] for o in list(relays.values()))):
            a = sorted((o for o in arcs.values() if o['world'] == world), key=lambda o: o['first'])
            good = len(a) == len(rl['arc_targets']) and all('gone' in o for o in a)
            ok &= good
            if a:
                out.append('  arcs (%s): %d spawned (ArcTargets %d), from %s, first +%.3f / last +%.3f s after the relay, each gone after %s s: %s' % (
                    world, len(a), len(rl['arc_targets']), a[0]['loc0'], a[0]['first'] - rl['first'], a[-1]['first'] - rl['first'],
                    [round(o['gone'] - o['first'], 2) for o in a], 'PASS' if good else 'FAIL'))
            else:
                out.append('  arcs (%s): none (ArcTargets %d): %s' % (world, len(rl['arc_targets']), 'PASS' if good else 'FAIL'))
    for p in previews.values():
        rel = s.get('t_release')
        out.append('  preview (%s): from +%.2f s after the press, max radius %.1f, last seen %.3f, gone %.3f (release frame %.3f): %s' % (
            p['world'], p['first'] - (s.get('t_press') or 0), p['max_radius'], p.get('last', -1), p.get('gone', -1), rel or -1,
            'PASS' if p.get('gone') is not None and rel is not None and p['gone'] - rel <= 0.07 else 'FAIL (not gone at the release)'))
        ok &= p.get('gone') is not None and rel is not None and p['gone'] - rel <= 0.07
    prev_worlds = sorted(set(o['world'] for o in previews.values()))
    if s['shooter'] == 'client' or 'server' in prev_worlds:
        good = prev_worlds in ([], ['client'] if s['shooter'] == 'client' else ['server'])
        ok &= good
        out.append('  preview worlds: %s (%s)' % (prev_worlds, 'PASS' if good else 'FAIL: the preview is not only on the shooter\'s machine'))
    # following preview vs the crosshair hit and the charge
    rows = [r for r in s.get('preview', []) if r[2] and r[3]]
    vis = [(r[0], r[1], r[2][0][1], r[2][0][2], r[3]) for r in rows if r[2][0][1] > 0.0]
    if vis:
        off = max(dist(v[3], v[4]) for v in vis)
        rerr = max(abs(v[2] - expected(v[1])) for v in vis if v[1] is not None)
        good = off < 1.0 and rerr < 0.5
        ok &= good
        first = vis[0]
        at25 = next((v for v in vis if v[1] is not None and v[1] >= 2.5), None)
        out.append('  preview shown on %d frames: at the crosshair hit (max %.2f cm off), radius = 600 x (0.1 + 0.9 t/2.5) of the charge (max %.2f cm off); first %.1f cm at charge %.3f s, %s: %s' % (
            len(vis), off, rerr, first[2], first[1] or 0.0,
            ('%.1f cm at charge %.3f s' % (at25[2], at25[1])) if at25 else 'never reached 2.5 s while shown', 'PASS' if good else 'FAIL'))
    elif previews:
        out.append('  preview hidden while held (the crosshair trace had no hit: sky behind the sentinel)')
    return ok, [l for l in out if l]


def main(argv):
    log = None
    runs = []
    i = 0
    while i < len(argv):
        if argv[i] == '--log':
            log = open(argv[i + 1], errors='replace').read()
            i += 2
            continue
        runs.append(argv[i])
        i += 1
    all_ok = True
    for run in runs:
        d = json.load(open(run.rstrip('/') + '/result.json'))
        lines = []
        if log:
            # LogBeam lines between this run's "[BSPIE] arm <run>" and its "[BSPIE] finished"
            a = log.find('[BSPIE] arm %s ' % d['run'])
            b = log.find('[BSPIE] finished', a) if a >= 0 else -1
            seg = log[a:b] if a >= 0 and b >= 0 else ''
            for m in re.finditer(r'\[BSPIE\] shot (\d+) release[^\n]*\n(.*?)(?=\[BSPIE\]|\Z)', seg, re.S):
                hit = re.search(r'LogBeam: Verbose: [^\n]*', m.group(2))
                lines.append((int(m.group(1)), hit.group(0) if hit else None))
        print('== run %s (%s, worlds %s): %s, %d harness error(s), keep-alive refills %d' % (
            d['run'], d['mode'], d.get('roles'), d.get('reason'), len(d['errors']), d.get('keepalive', 0)))
        for s in d['shots']:
            s['aim_mode'] = d['plan'][s['index']].get('aim', 'sentinel')
            ll = next((l for n, l in lines if n == s['index']), None)
            ok, out = shot_report(s, ll)
            all_ok &= ok
            print('\n'.join(out))
            print('  => %s' % ('PASS' if ok else 'FAIL'))
    print('ALL PASS' if all_ok else 'SOME FAIL')
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
