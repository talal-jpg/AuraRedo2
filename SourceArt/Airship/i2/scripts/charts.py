"""Iteration 2 hull charts for both flanks over the whole hull (transom to the bow block), cached to npz.
Skin = SM_Airship 'Hull' faces in hull paint (slot 12). Obstacles = every other face of the cleaned ship (pipes, strakes,
belly tabs, pods, props, kept round 3 detail)."""
import sys, os, time
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # noqa: E702
from i2_paths import WORK, REPO, I2_BLEND  # noqa: E402,F401  (sys.path: R3, KIT, this folder)
import numpy as np
import ship_scene as S, ship_chart as C

XS = np.arange(-16.5, 7.31, 0.05)
PH = np.arange(34.0, -115.01, -0.25)
CACHE = WORK + '/ship2/chart_{}.npz'


def skin_and_obstacles(objs):
    sm = objs['SM_Airship']
    pal = S.face_palette(sm.data)
    fb = S.face_bone(sm)
    skin_mask = (pal == 12) & np.array([b == 'Hull' for b in fb])
    others = [o for o in objs.values() if o is not sm and len(o.data.polygons)]
    skin = C.bvh_from([sm], [skin_mask])
    obst = C.bvh_from([sm] + others, [~skin_mask] + [None] * len(others))
    return skin, obst, skin_mask


class CachedChart:
    """a ship_chart.Chart rebuilt from the cache (P, N, hit, cov) plus the BVHs for exact queries"""
    def __init__(self, d, skin, obst, side):
        self.xs, self.phd = d['xs'], d['phd']
        self.ph = np.radians(self.phd)
        self.P, self.N, self.hit, self.cov = d['P'], d['N'], d['hit'], d['cov']
        self.skin, self.obst, self.side = skin, obst, side

    free = C.Chart.free
    at = C.Chart.at
    exact = C.Chart.exact


def chart(objs, side, clear=0.40, rebuild=False, tag=''):
    skin, obst, _ = skin_and_obstacles(objs)
    path = CACHE.format(('L' if side > 0 else 'R') + tag)
    if os.path.exists(path) and not rebuild:
        return CachedChart(np.load(path), skin, obst, side)
    t = time.time()
    ch = C.Chart(skin, obst, XS, PH, side=side, clear=clear)
    np.savez(path, xs=ch.xs, phd=ch.phd, P=ch.P, N=ch.N, hit=ch.hit, cov=ch.cov)
    print('chart', side, round(time.time() - t, 1), 's')
    return ch
