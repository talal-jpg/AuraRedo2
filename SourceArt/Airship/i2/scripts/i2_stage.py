"""Iteration 2 export, step 6: stage the files the Unreal scripts read (Docs/Airship/scripts/ue/as_90 .. as_93) into the
repo, as SourceArt/Airship/scripts/r3_unreal_inputs.py did for round 3.

  python3 -B i2_stage.py [--out DIR]

Copies (byte copies, md5 checked after the copy):
  <out>/fbx/SK_Airship[_LOD1/_LOD2].fbx, SM_AirshipR3_HullDetail[_LOD1/_LOD2].fbx -> SourceArt/Airship/i2/
  <out>/textures/T_AirshipR3_*.png (all five, the two unchanged ones too)          -> SourceArt/Airship/textures/i2/
The two turrets are round 3's files (i2_fbx_check: byte-identical): the json lists them as r3/<name>.fbx and the Unreal
scripts keep them in SourceArt/Airship/r3 (as_9x_r3lib R3_TURRET_SRC), so as_91c need not run again.
Writes SourceArt/Airship/i2/i2_unreal_inputs.json in r3_unreal_inputs.json's schema (as_9x_r3lib.r3_inputs reads either):
per file its md5 and bytes, and what the Unreal scripts check against (from <out>/checks/fbx_check.json, manifest.json
and bake_report.json): triangles per LOD, material slot order, UV channels, bounds in UE cm, the palette (24 linear
colours, slot 20 = the kit's glow), the ink decode, the LOD screen-size inputs; the look and the turrets are round 3's.
Refuses to stage when fbx_check.json has defects, is older than an FBX, or an FBX changed after it.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i2_paths import REPO, OUT as OUT_DEFAULT, WORK  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=OUT_DEFAULT)
A = ap.parse_args()
X = A.out
SA = os.path.join(REPO, 'SourceArt', 'Airship')
OUT_FBX = os.path.join(SA, 'i2')
OUT_TEX = os.path.join(SA, 'textures', 'i2')
FBX = ['SK_Airship.fbx', 'SK_Airship_LOD1.fbx', 'SK_Airship_LOD2.fbx', 'SM_AirshipR3_HullDetail.fbx',
       'SM_AirshipR3_HullDetail_LOD1.fbx', 'SM_AirshipR3_HullDetail_LOD2.fbx']
TURRETS = ['SM_AirshipTurret_Base', 'SM_AirshipTurret_Gun']
TEX = ['T_AirshipR3_HullInk.png', 'T_AirshipR3_DetailInk_H.png', 'T_AirshipR3_DetailInk_M.png', 'T_AirshipR3_PropsInk.png',
       'T_AirshipR3_HullComicMask.png']
R3_JSON = os.path.join(SA, 'r3', 'r3_unreal_inputs.json')


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def load(p):
    with open(p) as f:
        return json.load(f)


def rel_work(p):
    p = os.path.abspath(p)
    return os.path.relpath(p, WORK) if p.startswith(WORK + os.sep) else p


chk = load(os.path.join(X, 'checks', 'fbx_check.json'))
if chk['defects']:
    sys.exit('fbx_check.json has %d defects: not staged' % len(chk['defects']))
newest = max(os.path.getmtime(os.path.join(X, 'fbx', f)) for f in FBX)
if os.path.getmtime(os.path.join(X, 'checks', 'fbx_check.json')) < newest:
    sys.exit('fbx_check.json is older than an FBX: run i2_fbx_check.py first')
for f in FBX:
    if chk['files'][f]['md5'] != md5(os.path.join(X, 'fbx', f)):
        sys.exit('%s changed after fbx_check.json: run i2_fbx_check.py again' % f)
r3 = load(R3_JSON)
for n in TURRETS:
    f = n + '.fbx'
    if not chk['files'][f].get('same_bytes_as_round3'):
        sys.exit('%s is not round 3\'s file: stage it into i2/ and point R3_TURRET_SRC there' % f)
    if md5(os.path.join(SA, 'r3', f)) != r3['files']['r3/' + f]['md5']:
        sys.exit('SourceArt/Airship/r3/%s is not the file r3_unreal_inputs.json staged' % f)
man = load(os.path.join(X, 'manifest.json'))
bake = load(os.path.join(X, 'bake_report.json'))
os.makedirs(OUT_FBX, exist_ok=True)
os.makedirs(OUT_TEX, exist_ok=True)
files = {}
for f in FBX:
    src, dst = os.path.join(X, 'fbx', f), os.path.join(OUT_FBX, f)
    shutil.copyfile(src, dst)
    files['i2/' + f] = dict(source=rel_work(src), md5=md5(dst), bytes=os.path.getsize(dst))
    assert files['i2/' + f]['md5'] == md5(src)
for n in TURRETS:
    files['r3/%s.fbx' % n] = dict(r3['files']['r3/%s.fbx' % n], note='round 3\'s file, unchanged (R3_TURRET_SRC)')
for f in TEX:
    src, dst = os.path.join(X, 'textures', f), os.path.join(OUT_TEX, f)
    shutil.copyfile(src, dst)
    files['textures/i2/' + f] = dict(source=rel_work(src), md5=md5(dst), bytes=os.path.getsize(dst))
    assert files['textures/i2/' + f]['md5'] == md5(src)
    old = r3['files'].get('textures/r3/' + f)
    files['textures/i2/' + f]['same_as_round3'] = bool(old and old['md5'] == files['textures/i2/' + f]['md5'])
F = chk['files']
sk = {str(l): F['SK_Airship.fbx' if l == 0 else 'SK_Airship_LOD%d.fbx' % l] for l in (0, 1, 2)}
hd = {str(l): F['SM_AirshipR3_HullDetail.fbx' if l == 0 else 'SM_AirshipR3_HullDetail_LOD%d.fbx' % l] for l in (0, 1, 2)}
sm_ue = sk['0']['sm_airship_ue']
mv_ue = sk['0']['moving']['ue']
pal = man['palette']
assert len(pal) == 24 and [p['slot'] for p in pal] == [p['slot'] for p in r3['palette']], 'palette slots differ from round 3'
changed = [p['slot'] for p, q in zip(pal, r3['palette']) if max(abs(a - b) for a, b in zip(p['linear'], q['linear'])) > 1e-6]
weld_rule = r3['ue_build']['sk_weld_pairs_at_default'].get('rule')
summary = dict(
    about='Iteration 2 inputs (the jetpack detail kit on the whole ship, round 3\'s shape and rig) for the Unreal scripts '
          'as_90 .. as_93, staged by SourceArt/Airship/i2/scripts/i2_stage.py from the export checked by i2_fbx_check.py '
          '(SourceArt/Airship/i2/README.md). Same schema as r3/r3_unreal_inputs.json; as_9x_r3lib reads this file when '
          'it exists (R3_SET i2; AIRSHIP_SET = \'r3\' goes back to round 3).',
    set='i2', staged=time.strftime('%Y-%m-%d %H:%M:%S'), files=files,
    sk=dict(tris={l: v['tris'] for l, v in sk.items()}, material_slots=sk['0']['material_slot_order'],
            uv_channels=3, bones=sk['0']['skeleton']['bones'], bounds_ue_cm=sk['0']['bounds_ue'],
            render_vertices_est_lod0=sm_ue['render_vertices_est'] + mv_ue['render_vertices_est'],
            round3_tris=r3['sk']['tris']),
    hull_detail=dict(tris={l: v['tris'] for l, v in hd.items()}, material_slots=hd['0']['materials'], uv_channels=2,
                     bounds_ue_cm=hd['0']['bounds_ue'], render_vertices_est_lod0=hd['0']['ue']['render_vertices_est'],
                     round3_tris=r3['hull_detail']['tris']),
    turrets=r3['turrets'],
    palette=pal,
    palette_changed_vs_round3=changed,
    ink=dict(InkDistMax_cm=round(100 * bake['knobs']['dmax'], 4), InkDistNeg_cm=round(100 * bake['knobs']['dneg'], 4),
             encoding='R = (d + InkDistNeg) / (InkDistMax + InkDistNeg), d in cm; G = rivet dot; B = 0',
             ink_hex=r3['ink']['ink_hex'], side_d_cm=round(100 * bake['knobs']['side_d'], 4)),
    textures={f: dict(size=bake['pages'][p]['size'] if p in bake['pages'] else None, uv=uv)
              for f, p, uv in (('T_AirshipR3_HullInk', 'hull', 'UV2 R3Ink'), ('T_AirshipR3_DetailInk_H', 'H', 'UV0'),
                               ('T_AirshipR3_DetailInk_M', 'M', 'UV0'), ('T_AirshipR3_PropsInk', 'P', 'UV0'),
                               ('T_AirshipR3_HullComicMask', None, 'UV0 (Talal\'s UVs)'))},
    ue_build=dict(full_precision_uvs=r3['ue_build']['full_precision_uvs'], sk_threshold_uv=1.0 / 65536,
                  sk_weld_pairs_at_default=dict(sm_ue['weld'], rule=weld_rule),
                  sk_moving_weld_pairs_at_default=dict(mv_ue['weld'], rule=weld_rule),
                  hull_detail_weld_pairs=dict(hd['0']['ue']['weld'], rule=weld_rule)),
    lod=dict(sk_screen_size_inputs=r3['lod']['sk_screen_size_inputs'], manifest=man['lods']),
    look=r3['look'],
    bake_knobs=dict(dot_r_cm=round(100 * bake['knobs']['dot_r'], 3),
                    dot_r_hull_cm=round(100 * bake['knobs'].get('dot_r_hull', bake['knobs']['dot_r']), 3)))
assert summary['textures']['T_AirshipR3_PropsInk']['size'] == r3['textures']['T_AirshipR3_PropsInk']['size']
assert summary['ink']['InkDistMax_cm'] == r3['ink']['InkDistMax_cm'] and summary['ink']['InkDistNeg_cm'] == r3['ink']['InkDistNeg_cm']
with open(os.path.join(OUT_FBX, 'i2_unreal_inputs.json'), 'w') as f:
    json.dump(summary, f, indent=1)
print('staged %d FBX + %d PNG into %s and %s (turrets: round 3\'s); palette changed vs round 3: %s; summary %s' % (
    len(FBX), len(TEX), OUT_FBX, OUT_TEX, changed, os.path.join(OUT_FBX, 'i2_unreal_inputs.json')))
