"""Iteration 2, whole ship: the jetpack detail kit on every part round 3 detailed (round 3's stairs, fan exhaust,
rotor caps, lights, winches, chains and truss gussets kept). Output ship_i2.blend: the cleaned ship + I2_* objects,
one object per bone (I2_Hull_*, I2_Thruster_XX, I2_Thruster_XX_Nozzle, I2_Rudder, I2_Turbine_L/R).
  python3 build_all.py [-- parts]   parts: comma list of flanks,pods,bow,stern,turbines,gantry (default all)"""
import sys, time, random, json
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # noqa: E702
from i2_paths import WORK, REPO, I2_BLEND  # noqa: E402,F401  (sys.path: R3, KIT, this folder)
import bpy, numpy as np
from ship_kit import ShipKit, SHIP_MATS
import flank_side as FS
import pod_v2 as PD

T0 = time.time()
parts = (sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv and not sys.argv[sys.argv.index('--') + 1].startswith('-') else 'flanks,pods,bow,stern,turbines,gantry').split(',')
import os
OUT = WORK + '/ship2/ship_i2.blend'
PREFIX = {'flanks': ('I2_Hull_Flank',), 'pods': ('I2_Thruster_',), 'bow': ('I2_Hull_Bow',), 'gantry': ('I2_Hull_Gantry',),
          'stern': ('I2_Hull_Transom', 'I2_Rudder'), 'turbines': ('I2_Turbine_',)}
keep = '--keep' in sys.argv and os.path.exists(OUT)
bpy.ops.wm.open_mainfile(filepath=OUT if keep else WORK + '/ship2/base_clean.blend')
if keep:
    for ob in list(bpy.data.objects):
        if any(ob.name.startswith(p) for part in parts for p in PREFIX.get(part, ())):
            bpy.data.objects.remove(ob)
    try:
        REPORT_OLD = json.load(open(WORK + '/ship2/build_report.json'))
    except Exception:
        REPORT_OLD = {}
objs = {o.name: o for o in bpy.data.objects if o.type == 'MESH'}
sm = objs['SM_Airship']
MATS = {m: bpy.data.materials.get('KIT_' + m) or bpy.data.materials.new('KIT_' + m) for m in SHIP_MATS}
REPORT = {}


def log(*a):
    print(*a, flush=True)


def tris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def finalize(W, name, bone):
    ob = W.finalize(name, MATS)
    ob['bone'] = bone
    REPORT[name] = tris(ob)
    log(name, 'tris', REPORT[name])
    return ob


CUTS = list(np.round(np.cumsum([-15.6] + [2.1] * 10), 3))
FEAT = {
    1: dict(port_u=[-7.0, -3.6, -0.2, 2.55], seed=11,
            hatch=[('C1', -2.0)], xbrace=[('C1', -3.0), ('C1', -13.5), ('D1', -8.2), ('D1', 2.2)],
            ventbank=[('C2', -4.3, -3.0), ('C2', -14.6, -13.3), ('D0', -11.0, -9.6)],
            jbox=[('C2', 0.0, -1), ('D1', -4.0, 1)], finbank=[('D2', -6.0), ('D0', -1.0)],
            keel_lights=[-14.6, -6.2, 2.25], keel_bosses=[c for c in CUTS if -15.5 < c < 4.6]),
    -1: dict(port_u=[-10.4, -3.6, -0.2, 2.55], seed=23,
             xbrace=[('C1', -1.0), ('C1', -13.2), ('D1', -3.0)],
             ventbank=[('C2', -2.4, -1.1), ('C2', -14.5, -13.2), ('D0', -7.5, -6.1)],
             jbox=[('C2', -3.8, 1), ('D1', -10.5, 1)], finbank=[('D2', -1.5), ('D0', 2.0)]),
}

if 'flanks' in parts:
    for side in (1, -1):
        W = ShipKit()
        P = FEAT[side]
        sd = FS.Side(objs, side, W, random.Random(P['seed']), log=log)
        sd.flank(port_u=P['port_u'])
        sd.belly(CUTS, keel=side > 0)
        sd.features(P)
        finalize(W, 'I2_Hull_Flank' + ('L' if side > 0 else 'R'), 'Hull')
    log('flanks', round(time.time() - T0, 1))

if 'pods' in parts:
    for pod in ('FL', 'FR', 'RL', 'RR'):
        p = PD.Pod(sm, pod)
        KP, KN = ShipKit(), ShipKit()
        secs = p.fins(KP, 1.10, 1.55, n=5)
        nb = p.band_bolts(KP); nv = p.box_vents(KP, sm.data); nf = p.flap_detail(KP, sm.data); p.nozzle(KN)
        log('pod', pod, 'fin sectors', len(secs), 'bolts', nb, 'box vents', nv, 'flaps', nf)
        finalize(KP, f'I2_Thruster_{pod}', f'Thruster_{pod}')
        finalize(KN, f'I2_Thruster_{pod}_Nozzle', f'Thruster_{pod}_Nozzle')
    log('pods', round(time.time() - T0, 1))

if 'bow' in parts or 'stern' in parts or 'turbines' in parts or 'gantry' in parts:
    import regions as RG
    RG.build(objs, parts, MATS, finalize, log)

if keep:
    REPORT = {**{k: v for k, v in REPORT_OLD.items() if k in bpy.data.objects}, **REPORT}
json.dump(REPORT, open(WORK + '/ship2/build_report.json', 'w'), indent=1)
bpy.ops.wm.save_as_mainfile(filepath=WORK + '/ship2/ship_i2.blend')
log('saved, total', round(time.time() - T0, 1), 's, tris', sum(REPORT.values()))
