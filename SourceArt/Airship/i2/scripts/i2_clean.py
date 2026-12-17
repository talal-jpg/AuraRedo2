"""Iteration 2: take round 3's detail off everything the jetpack kit re-details, keep what Talal asked for or approved
in round 3 and the parts the kit does not touch:
  kept, HullDetail (static): the stairs and their hand rails, the turret deck's aft guard rails, the deck-rail fittings
    above the main deck's sheer, the gantry truss, top platform and rails (all but the side beams' fascia plates)
  kept, Moving (skinned): fan rotor collars and tip caps (Turbine_X_Rotor), the open fan backs' exhaust (stator, bearing,
    liner, rim: Turbine_X faces inside the fan-back volume), hanging rods, search lights, winches, chains
  removed: flanks, belly, pockets, transom, bow block, keel block, wedge, gantry beam fascia, pods (all Thruster bones),
    rudder, the fan housings' outside."""
import numpy as np
import bmesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
import ship_scene as S

STAIRS = ((2.4, 10.8), (-0.6, 1.9), (2.3, 7.2))
FAN_AXIS_Y, FAN_AXIS_Z, FAN_BACK_X, FAN_BACK_R = 7.6, 1.4, (-20.2, -16.85), 2.95


def islands(me):
    nv = len(me.vertices)
    ev = np.zeros(len(me.edges) * 2, np.int64); me.edges.foreach_get('vertices', ev); ev = ev.reshape(-1, 2)
    g = coo_matrix((np.ones(len(ev)), (ev[:, 0], ev[:, 1])), shape=(nv, nv))
    n, lab = connected_components(g, directed=False)
    co = np.zeros(nv * 3); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3)
    lo = np.full((n, 3), np.inf); hi = np.full((n, 3), -np.inf)
    np.minimum.at(lo, lab, co); np.maximum.at(hi, lab, co)
    ls = np.zeros(len(me.polygons), np.int64); me.polygons.foreach_get('loop_start', ls)
    lv = np.zeros(len(me.loops), np.int64); me.loops.foreach_get('vertex_index', lv)
    flab = lab[lv[ls]]
    return flab, lo, hi


def _in(c, box):
    return all(box[k][0] <= c[k] <= box[k][1] for k in range(3))


def keep_static(lo, hi):
    """per island: keep round 3's static detail?"""
    c = (lo + hi) / 2
    keep = np.zeros(len(c), bool)
    for i in range(len(c)):
        x, y, z = c[i]
        if _in(c[i], STAIRS):
            keep[i] = True                                   # stairs, hand rails, landing
        elif 10.2 <= x <= 11.1 and z >= 6.4:
            keep[i] = True                                   # turret deck aft guard rails
        elif x < 10.4 and z > 2.95:
            keep[i] = True                                   # deck rail fittings above the sheer
        elif x >= 10.2:
            if x > 23.5 and 6.45 < z < 7.45 and (abs(y) > 2.3 or x > 31.0):
                keep[i] = False                              # raised bow platform's side and front fascia
            elif z < 4.25 and x < 27.3:
                keep[i] = False                              # bow block (sides, bottom, aft and front faces)
            elif 5.75 < z < 6.6 and abs(y) > 2.8 and x < 27.8:
                keep[i] = False                              # gantry side beam fascia
            elif z < 1.9:
                keep[i] = False
            else:
                keep[i] = True                               # truss, top platform, rails, winch area
    return keep


def keep_moving(bone, cent):
    if bone.startswith(('SearchLight', 'Winch', 'Chain')) or bone.endswith(('_Rotor', '_Rod')):
        return True
    if bone in ('Turbine_L', 'Turbine_R'):
        side = 1 if bone.endswith('L') else -1
        r = np.hypot(cent[1] - side * FAN_AXIS_Y, cent[2] - FAN_AXIS_Z)
        return FAN_BACK_X[0] <= cent[0] <= FAN_BACK_X[1] and r <= FAN_BACK_R
    return False


def clean_r3(objs, verbose=True):
    out = {}
    hd = objs.get('SM_AirshipR3_HullDetail')
    if hd is not None:
        flab, lo, hi = islands(hd.data)
        k = keep_static(lo, hi)
        dele = ~k[flab]
        S.delete_faces(hd, dele)
        out['static_removed'] = int(dele.sum()); out['static_kept'] = int((~dele).sum())
    mv = objs.get('SM_AirshipR3Detail_Moving')
    if mv is not None:
        fb = S.face_bone(mv)
        cent = S.face_centers(mv.data)
        dele = np.array([not keep_moving(b, c) for b, c in zip(fb, cent)])
        S.delete_faces(mv, dele)
        out['moving_removed'] = int(dele.sum()); out['moving_kept'] = int((~dele).sum())
    if verbose:
        print('r3 clean', out)
    return out
