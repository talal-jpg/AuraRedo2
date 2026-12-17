"""Where the iteration 2 scripts read and write (imported by every script in this folder).

REPO  the project (AIRSHIP_REPO, else the folder above SourceArt/ that holds this script, else the cloud session's clone)
WORK  scratch for blends, charts, renders and the export's out/ folder (I2_WORK, else <REPO>/Saved/AirshipI2 when the
      scripts run from the repo, else the folder above this one, as in the cloud session: /home/user/work)
KIT   the jetpack kit scripts the ship kit builds on (SourceArt/MechJetpack/scripts, the same kit.py as the jetpacks)
R3    round 3's scripts (r3_common.py, r3_raster.py, r3_sdf.py, verify_fbxlib.py, ...): SourceArt/Airship/scripts
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _repo():
    r = os.environ.get('AIRSHIP_REPO')
    if r:
        return os.path.abspath(r)
    d = HERE
    while os.path.dirname(d) != d:
        if os.path.isdir(os.path.join(d, 'SourceArt', 'Airship', 'r3')):
            return d
        d = os.path.dirname(d)
    return '/home/user/redo3'


REPO = _repo()
IN_REPO = HERE.startswith(REPO + os.sep)
WORK = os.path.abspath(os.environ.get('I2_WORK') or (os.path.join(REPO, 'Saved', 'AirshipI2') if IN_REPO else os.path.dirname(HERE)))
KIT = os.path.join(REPO, 'SourceArt', 'MechJetpack', 'scripts')
R3 = os.path.join(REPO, 'SourceArt', 'Airship', 'scripts')
OUT = os.path.join(WORK, 'export', 'out')               # i2_prep / i2_bake / i2_export / i2_fbx_check / i2_preview
# the iteration 2 ship (round 3's ship cleaned + the I2_* kit objects): build_all.py writes WORK/ship2/ship_i2.blend;
# readers take that one when it exists, else the committed copy SourceArt/Airship/i2/source/ship_i2.blend
I2_BLEND = os.environ.get('I2_BLEND') or next(
    (p for p in (os.path.join(WORK, 'ship2', 'ship_i2.blend'), os.path.join(REPO, 'SourceArt', 'Airship', 'i2', 'source', 'ship_i2.blend'))
     if os.path.exists(p)), os.path.join(WORK, 'ship2', 'ship_i2.blend'))
for _d in ('ship', 'ship2', os.path.join('ship2', 'renders'), OUT):
    os.makedirs(os.path.join(WORK, _d), exist_ok=True)
# the cloud session kept the scripts in three folders (WORK/ship = zone 1 + ShipKit, WORK/ship2 = the whole ship,
# WORK/export = the Unreal export); the repo keeps them flat in SourceArt/Airship/i2/scripts
_CLOUD = [] if IN_REPO else [os.path.join(WORK, 'ship'), os.path.join(WORK, 'ship2')]
for _p in [R3, KIT] + _CLOUD + [HERE]:                   # HERE first: the iteration 2 modules win over same-named ones
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)
