#!/usr/bin/env python3
"""bs_report.py - offline checks of bs_pie.py runs (plain python3, no editor).

usage: bs_report.py <run dir> [<run dir> ...]   (Saved/BeamSplash/pie/<run>, each with result.json)
       optional --log <Saved/Logs/Aura.log copy> to match the "splash of N cm" LogBeam lines (in shot order per run)

Per shot: hold, the server's charge, the relay radius against 600 x (0.1 + 0.9 x min(t / 2.5, 1)), ArcTargets vs the
log's splash counts, the zone (max radius, grow / fade, life), the arcs (count, spread, life, and where they run: each
arc's ribbon particles must reach from the relay's centre, the first enemy hit, to one of its ArcTargets, each target
getting one arc), the preview (radius vs the charge, gone at the release; aimed at a sentinel: on that sentinel, against
the sky too; aimed at the ground: at the crosshair hit) and, in listen runs, the client's relay replica and which
worlds held previews and zones.
"""
import itertools
import json
import re
import sys

R, MIN, FULL = 600.0, 0.1, 2.5
# Arc ends: how close (cm) the ribbon's particles must come to the centre and to the target (the beam's own noise and
# width), and how far any particle may stray from the straight line between them
ARC_END_TOL, ARC_LINE_TOL = 100.0, 300.0
# Preview on a sentinel: how far (cm) the sphere's centre may lie from the target sentinel's server position (the
# point on its capsule axis; a client shows sentinels a little behind the server)
PREVIEW_SENTINEL_TOL = 300.0
# The beam's reach against a sentinel: UGA_Beam BeamSentinelRadius 40 + FMechSentinelParameters CapsuleRadius 70 (cm),
# and the band under it where the harness's aim line and the crosshair trace's line may disagree (see shot_report)
BEAM_REACH, EDGE_TOL = 110.0, 25.0


def expected(t):
    return R * (MIN + (1.0 - MIN) * min(max(t, 0.0) / FULL, 1.0))


def dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def seg_dist(p, a, b):
    ab = [y - x for x, y in zip(a, b)]
    ap = [y - x for x, y in zip(a, p)]
    l2 = sum(x * x for x in ab)
    t = 0.0 if l2 < 1e-6 else max(0.0, min(1.0, sum(x * y for x, y in zip(ab, ap)) / l2))
    return dist(p, [x + t * y for x, y in zip(a, ab)])


def arc_runs(arcs, center, targets):
    """[(arc, n particles, cm to the centre, target index, cm to it, max cm off the line)] from each arc's sampled
    ribbon particles. Arcs and targets are paired one to one by the best overall fit: the cost of arc i on target j
    is the worse of (its particles' nearest approach to j / ARC_END_TOL) and (its farthest particle from the centre-j
    line / ARC_LINE_TOL), so a short arc to a near target does not also claim a far target on the same line. The
    pairing is exact up to 7 arcs, greedy above."""
    pts = [[p for frame in o.get('particles', []) for p in frame[1]] for o in arcs]
    if not targets:
        return [(o, len(pp), None, None, None, None) for o, pp in zip(arcs, pts)]
    fit = {}
    for i, pp in enumerate(pts):
        for j, tg in enumerate(targets):
            if pp:
                end = min(dist(p, tg) for p in pp)
                line = max(seg_dist(p, center, tg) for p in pp)
                fit[i, j] = (max(end / ARC_END_TOL, line / ARC_LINE_TOL), end, line)
            else:
                fit[i, j] = (float('inf'), None, None)
    n, m = len(arcs), len(targets)
    match = {}
    if n <= 7 and m <= 7:
        best = None
        for perm in itertools.permutations(range(m), min(n, m)):
            cost = sum(fit[i, j][0] for i, j in enumerate(perm))
            if best is None or cost < best[0]:
                best = (cost, perm)
        match = dict(enumerate(best[1])) if best else {}
    else:
        free = set(range(m))
        for i, j in sorted(fit, key=lambda k: fit[k][0]):
            if i not in match and j in free:
                match[i] = j
                free.discard(j)
    out = []
    for i, (o, pp) in enumerate(zip(arcs, pts)):
        j = match.get(i)
        if not pp or j is None:
            out.append((o, len(pp), None, j, None, None))
            continue
        out.append((o, len(pp), min(dist(p, center) for p in pp), j, fit[i, j][1], fit[i, j][2]))
    return out


def shot_report(s, log_line):
    out = []
    ok = True
    objs = s['objs']
    by = lambda kind: {k: o for k, o in objs.items() if o['kind'] == kind}
    relays, zones, arcs, previews = by('relay'), by('zone'), by('arc'), by('preview')
    server_relays = [o for o in relays.values() if o['world'] in ('server', 'standalone')]
    client_relays = [o for o in relays.values() if o['world'] == 'client']
    checked = {'arc_worlds': set(), 'sky_frames': 0, 'sentinel_preview': False}
    if s.get('phase') == 'skipped' or s.get('held') is None:
        return False, ['shot %d: SKIPPED (%s): FAIL' % (s['index'], s.get('why'))], checked
    held = s.get('held') or 0.0
    charge = s.get('charge_server')
    exp = expected(charge if charge is not None else held)
    out.append('shot %d: %s holds %.3f s (server charge %s) -> expected radius %.1f cm' % (
        s['index'], s['shooter'], held, '%.3f s' % charge if charge is not None else '?', exp))
    if s.get('fallback'):
        out.append('  note: no target had the planned sentinels around it in 25 s: took one with %s' % (s.get('target') or {}).get('neighbours'))
    if not server_relays:
        if s.get('aim_mode') == 'sentinel':
            ok = False
            out.append('  no relay: the beam aimed at a sentinel made no splash: FAIL')
        else:
            out.append('  no relay (aimed at the ground: no enemy hit)')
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
                # where they run: this world's relay (the client's replica on a client)
                wr = next((o for o in relays.values() if o['world'] == world), rl)
                runs = arc_runs(a, wr['center'], wr['arc_targets'])
                hit = sorted(r[3] for r in runs if r[3] is not None)
                good = all(r[1] > 0 and r[3] is not None and r[2] is not None and r[2] <= ARC_END_TOL and r[4] <= ARC_END_TOL
                           and r[5] <= ARC_LINE_TOL for r in runs) \
                    and hit == list(range(len(wr['arc_targets'])))
                ok &= good
                if runs and wr['arc_targets']:
                    checked['arc_worlds'].add(world)
                out.append('  arcs (%s) run from the centre %s to the targets: %s; every target gets one arc: %s -> %s' % (
                    world, wr['center'], '; '.join(
                        ('%d particles, %.0f cm from the centre, %.0f cm from target %d %s, at most %.0f cm off the line' % (
                            r[1], r[2], r[4], r[3], wr['arc_targets'][r[3]], r[5])) if r[2] is not None else '%d particles (none sampled or unmatched)' % r[1]
                        for r in runs), hit, 'PASS' if good else 'FAIL'))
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
    # following preview vs where it should be and the charge. Rows: [held, charge, [(world, radius, loc)], crosshair
    # hit (10 m out when it saw the sky), target sentinel (server), camera]
    rows = [r for r in s.get('preview', []) if r[3]]
    sentinel_aim = s.get('aim_mode') == 'sentinel'
    sky = [r for r in rows if len(r) > 5 and r[5] and abs(dist(r[3], r[5]) - 1000.0) < 25.0]
    shown = [r for r in rows if r[2] and r[2][0][1] > 0.0]
    if sentinel_aim and len(rows) >= 3:
        # Every frame from the second on (the first may come before the sentinels can be read): the preview on the
        # target sentinel or on the server's first sentinel along the aim (one in front of the target), within
        # PREVIEW_SENTINEL_TOL. A client sees the sentinels a little behind the server, whose positions the harness
        # aims at, so its beam may miss a moving one on some frames (the preview then hides or drops to the crosshair
        # hit): up to a quarter of the frames may miss there, none on the authority
        #
        # Frames where the aim itself was off every sentinel are not misses: the harness's aim loop lags a flying
        # sentinel for a moment after the press (seen 2026-11-29: up to 5.5 degrees, the target 110-161 cm from the aim
        # line, past the beam's reach of BeamSentinelRadius 40 + capsule radius 70). There the beam would hit nothing,
        # so with the sky behind it the preview must hide (the C++ Hide case). Whether the aim was on a sentinel is
        # row[6]: the server's first sentinel along this frame's aim line (camera through the crosshair, swept with the
        # beam's 40 cm), close to the line and radius UGA_Beam sweeps. It is only a proxy: it starts at the camera after
        # the frame (UGA_Beam's trace started at the one before), it is meaningless when the crosshair hit is near the
        # camera (an enemy character in front: the preview then sits on it, which is correct), and for a client shooter
        # it uses the server's sentinels while the client tests its own replicas. So per frame:
        #   on    : the preview within PREVIEW_SENTINEL_TOL of the target or of row[6]
        #   miss  : row[6] found a sentinel but the preview is not on one, or the preview shows with the sky behind it
        #           and no sentinel there
        #   off   : row[6] found none and the preview is hidden (sky behind) or at the crosshair hit (no sky): correct
        #   edge  : row[6] found a sentinel only at the edge of the reach (its capsule axis more than
        #           BEAM_REACH - EDGE_TOL from the harness's aim line) and the preview hid. The harness's line runs from
        #           the camera after the frame; the crosshair trace UGA_Beam uses ran from the camera before it (the
        #           controller's tick), and the two lines part by up to ~35 cm at 40 m while the aim loop turns the
        #           camera (seen 2026-11-29: 105 cm from the harness's line, 123 cm from the one through the previous
        #           frame's camera). Not counted as a miss, but printed
        late = rows[1:]

        def off(r):
            refs = [x for x in (r[4] if len(r) > 4 else None, r[6] if len(r) > 6 else None) if x]
            return min(dist(r[2][0][2], x) for x in refs) if refs and r[2] and r[2][0][1] > 0.0 else None

        def aim_gap(r):
            # the target sentinel's point from the camera's aim line (cm), for the printout
            if len(r) > 5 and r[4] and r[5]:
                return seg_dist(r[4], r[5], [c + 30.0 * (h - c) for c, h in zip(r[5], r[3])])
            return None

        def first_gap(r):
            # the harness's first sentinel on the aim line: its capsule axis point from that line (cm)
            if len(r) > 6 and r[6] and r[5]:
                return seg_dist(r[6], r[5], [c + 30.0 * (h - c) for c, h in zip(r[5], r[3])])
            return None

        def kind(r):
            o = off(r)
            if o is not None and o <= PREVIEW_SENTINEL_TOL:
                return 'on'
            first = r[6] if len(r) > 6 else None
            if first:
                g = first_gap(r)
                shown_here = bool(r[2] and r[2][0][1] > 0.0)
                return 'edge' if (not shown_here and g is not None and g > BEAM_REACH - EDGE_TOL) else 'miss'
            shown_here = bool(r[2] and r[2][0][1] > 0.0)
            is_sky = r in sky
            if not shown_here:
                return 'off' if is_sky else 'miss'
            return 'miss' if is_sky else ('off' if dist(r[2][0][2], r[3]) < 1.0 else 'miss')
        kinds = [kind(r) for r in late]
        hits = [off(r) for r, k in zip(late, kinds) if k == 'on']
        misses = [r for r, k in zip(late, kinds) if k == 'miss']
        offs_aim = [r for r, k in zip(late, kinds) if k == 'off']
        edges = [r for r, k in zip(late, kinds) if k == 'edge']
        raw_misses = len(late) - len(hits)
        allowed = len(late) // 4 if s['shooter'] == 'client' else 0
        good = len(misses) <= allowed and bool(hits)
        ok &= good
        checked['sentinel_preview'] = True
        checked['sky_frames'] = len([r for r, k in zip(late, kinds) if k == 'on' and r in sky])
        gaps_off = [g for g in (aim_gap(r) for r in offs_aim) if g is not None]
        gaps_on = [g for g in (aim_gap(r) for r, k in zip(late, kinds) if k == 'on') if g is not None]
        out.append('  preview aimed at a sentinel: on the sentinel on %d of %d frames after the first, %d of them with the sky behind it; centre from the sentinel: max %s cm, mean %s cm (limit %.0f)' % (
            len(hits), len(late), checked['sky_frames'], round(max(hits), 1) if hits else None,
            round(sum(hits) / len(hits), 1) if hits else None, PREVIEW_SENTINEL_TOL))
        out.append('    not on it: %d frame(s): %d with the aim off every sentinel (no sentinel on the aim line, the target %s cm from it; preview hidden or at the crosshair hit, as it should), %d at the edge of the reach (hidden; a sentinel %s cm from the harness\'s line, reach %.0f), %d miss(es), %d allowed; target from the aim line on the frames on it: %s cm: %s' % (
            raw_misses, len(offs_aim), ('%.0f-%.0f' % (min(gaps_off), max(gaps_off))) if gaps_off else '-', len(edges),
            ', '.join('%.0f' % first_gap(r) for r in edges) or '-', BEAM_REACH, len(misses), allowed,
            ('%.0f-%.0f' % (min(gaps_on), max(gaps_on))) if gaps_on else '-', 'PASS' if good else 'FAIL'))
        for r in misses[:5]:
            out.append('      miss at held %.3f: preview %s, aim %s, target %s, first on the aim line %s' % (r[0], r[2], r[3], r[4], r[6] if len(r) > 6 else None))
    vis = [(r[0], r[1], r[2][0][1], r[2][0][2], r[3]) for r in shown]
    if vis:
        rerr = max([abs(v[2] - expected(v[1])) for v in vis if v[1] is not None] or [0.0])
        off = max(dist(v[3], v[4]) for v in vis)
        good = rerr < 0.5 and (sentinel_aim or off < 1.0)
        ok &= good
        first = vis[0]
        at25 = next((v for v in vis if v[1] is not None and v[1] >= 2.5), None)
        out.append('  preview shown on %d frames: %s, radius = 600 x (0.1 + 0.9 t/2.5) of the charge (max %.2f cm off); first %.1f cm at charge %.3f s, %s: %s' % (
            len(vis), ('max %.1f cm from the crosshair hit (on the sentinel instead)' % off) if sentinel_aim else ('at the crosshair hit (max %.2f cm off)' % off),
            rerr, first[2], first[1] or 0.0,
            ('%.1f cm at charge %.3f s' % (at25[2], at25[1])) if at25 else 'never reached 2.5 s while shown', 'PASS' if good else 'FAIL'))
    elif previews:
        out.append('  preview hidden while held')
    return ok, [l for l in out if l], checked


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
        if d.get('reason') != 'all shots done' or len(d['shots']) != len(d['plan']):
            all_ok = False
            print('  run incomplete: %d of %d shots (%s): FAIL' % (len(d['shots']), len(d['plan']), d.get('reason')))
        worlds = set(r for r in (d.get('roles') or []))
        for s in d['shots']:
            spec = d['plan'][s['index']]
            s['aim_mode'] = spec.get('aim', 'sentinel')
            ll = next((l for n, l in lines if n == s['index']), None)
            ok, out, checked = shot_report(s, ll)
            # what the plan meant to exercise must have been checked: arc positions in every world for a shot with
            # sentinels around its target, the preview on a sentinel with the sky behind it for 'above'
            if spec.get('min_nb', 0) > 0:
                missing = sorted(worlds - checked['arc_worlds'])
                if missing:
                    ok = False
                    out.append('  arc positions not checked in %s: FAIL (not tested)' % missing)
            if spec.get('prefer') == 'above':
                good = bool(s.get('target', {}).get('above')) and checked['sky_frames'] > 0
                ok &= good
                out.append('  sky case: target above the camera %s, preview on the sentinel with the sky behind it on %d frames: %s' % (
                    s.get('target', {}).get('above'), checked['sky_frames'], 'PASS' if good else 'FAIL (not tested)'))
            all_ok &= ok
            print('\n'.join(out))
            print('  => %s' % ('PASS' if ok else 'FAIL'))
    print('ALL PASS' if all_ok else 'SOME FAIL')
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
