#!/usr/bin/env python3
# run_pending.py - does all the Unreal work that waits for the desktop PC, in one run. Guide: README.md (same folder).
#
#   python3 run_pending.py --start      start it in the background; from then on it needs nobody
#   python3 run_pending.py --status     where it is now
#   python3 run_pending.py --stop       stop after the step that is running        (--stop-now: stop at once)
#   python3 run_pending.py --check      only look at the PC and say if the run can start (changes nothing)
#   running --start again goes on where the last run stopped; jobs that are done are skipped
#
# What a run does:
#   1. waits until no Unreal runs and takes the shared Unreal lock; keeps the PC awake while it works
#   2. picks a separate work copy of the project (never AuraRedo3: that one is only read)
#   3. merges every open pull request of ours into redo3 there and builds the editor; a pull request that does not merge
#      or compile is left out and reported, the others go on
#   4. runs the editor jobs the pull requests left for the PC, each in fresh editor sessions; a job is committed and
#      pushed when all its checks pass and undone when one fails
#   5. runs the automated play-tests and writes the report
# Everything is pushed to one branch (CFG 'branch'). redo3 is never pushed to and no pull request is merged.
#
# Plain Python 3 (3.8 or newer), nothing to install.
import argparse
import concurrent.futures
import contextlib
import gzip
import hashlib
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request

CFG = {
    'root': '/mnt/new_partition/UnrealProjects',
    'engine': '/mnt/new_partition/5.8',
    'main_copy': 'AuraRedo3',                 # Talal's own copy: read, never written
    'copies': ['_PendingWork', '_AirshipWork', '_BurrowerWork', '_BeamSplashWork'],   # work copies, best first
    'run_dir': '',                            # '' = <root>/_PendingRun
    'project': 'Aura',
    'repo': 'talal-jpg/AuraRedo2',
    'repo_match': 'auraredo2',                # a work copy counts when its origin address contains this
    'clone_url': 'https://github.com/talal-jpg/AuraRedo2.git',
    'api': 'https://api.github.com',
    'author': 'talal-jpg',                    # pull requests of anybody else, or from forks, are never built
    'base': 'redo3',
    'branch': 'claude/project-thread-7wq1l2',
    # merge order; pull requests that are not listed come after these, by number
    'known_prs': {'26': 'claude/project-thread-78otz4', '27': 'claude/project-thread-rp0g31',
                  '28': 'claude/project-thread-wan0b9', '29': 'claude/project-thread-owodkt',
                  '30': 'claude/project-thread-wgv7a9', '31': 'claude/project-thread-gbtweb',
                  '32': 'claude/project-thread-35huv2', '33': 'claude/project-thread-ltu7n4'},
    'skip_prs': [],
    'display': '', 'xauthority': '',          # '' = found by itself
    # only when a measurement of the ship's parts is not on the PC any more: made again from the rig file (never saved)
    'airship_blend': '/mnt/new_partition/BlenderProjects/StylizedAirship/rig/AirshipRig.blend',
    'blender': ['/mnt/new_partition/OldDownloads/blender-4.5.3-linux-x64/blender', '~/.local/bin/blender', 'blender'],
    'mem_high': '12G', 'mem_max': '13G',      # the editor's memory cap: over it only the editor is closed, not the desktop
    'min_ram_gb': 9.0,                        # free memory wanted before an editor starts
    'work_gb': 6.0,                           # disk the build, the imports and the shader cache need
    'min_free_gb': 2.0,                       # no new step starts below this
    'new_copy_gb': 14.0,                      # disk a new work copy needs
    'wait_hours': 12.0,                       # how long to wait for your own Unreal to close / the lock to be free
    'build_jobs': 4,
    'time_factor': 1.0,                       # multiplies every time limit
    'mounts': '/proc/mounts',                 # where the disks of this PC hang
    'poll': 0.3, 'tick': 1.0,                 # seconds between looks (the offline test makes them small)
    'idle_s': 10,                             # shader compilers quiet this long = ready
    'play_poll': 30.0,
    'use_systemd': True,
}

UE_NAMES = ('UnrealEditor', 'UnrealBuildTool', 'CrashReportClientEditor', 'CrashReportClient')
HELPER_H = 'Source/Aura/Public/PendingEditorHelper.h'
HELPER_CPP = 'Source/Aura/Private/PendingEditorHelper.cpp'
DISK = '/mnt/new_partition'       # where the scripts in the repo expect the disk
SCRIPT_DIRS = ('Docs/Airship/scripts', 'Docs/Burrower/scripts', 'Docs/BeamSplash/scripts')
COPY_NAMES = re.compile(r'(?:_AirshipWork|_BurrowerWork|_BeamSplashWork)(?![A-Za-z0-9_])')
LFS_HEAD = b'version https://git-lfs.github.com/spec/v1'
GB = 1024.0 ** 3


class Stopped(Exception):
    """somebody asked the run to stop"""


class Blocked(Exception):
    """nothing can go on until a person does something"""


class StepFailed(Exception):
    """a step of a job failed: the job is undone, the run goes on"""


class EditorGone(StepFailed):
    """the editor crashed, closed or did not start: worth one more try"""


class Skip(StepFailed):
    """a job finds out that it must not run: no failure, the reason goes into the report"""


# ---------------------------------------------------------------------------------------------------- small helpers
def utc(t=None):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))


def stamp(t=None):
    return time.strftime('%Y%m%d_%H%M%S', time.localtime(t))


def dur(s):
    s = int(max(0, s))
    if s < 60:
        return '%d s' % s
    return '%d min' % (s // 60) if s < 3600 else '%d h %02d min' % (s // 3600, s % 3600 // 60)


def read(path, default=''):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return default


def write(path, text):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = '%s.%d.%d.tmp' % (path, os.getpid(), threading.get_ident() % 100000)
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def free_gb(path):
    while path and not os.path.exists(path):
        path = os.path.dirname(path)
    return shutil.disk_usage(path or '/').free / GB


def has_projects(cfg, root=None):
    return any(os.path.isdir(os.path.join(root or cfg['root'], n)) for n in [cfg['main_copy']] + cfg['copies'])


def find_disk(cfg):
    """The disk with the projects can hang somewhere else than before (a new system, or opened in the Files app): the settings
    are changed to that place then. Returns a line about it, or ''."""
    old, name = os.path.split(cfg['root'])
    if has_projects(cfg):
        return ''
    for new in [l.split(' ')[1].replace('\\040', ' ') for l in read(cfg['mounts']).split('\n') if l.startswith('/')] + [os.path.expanduser('~')]:
        if has_projects(cfg, os.path.join(new, name)):
            def there(v):
                return [there(x) for x in v] if isinstance(v, list) else os.path.join(new, v[len(old) + 1:]) if str(v).startswith(old + '/') else v
            cfg.update((k, there(v)) for k, v in list(cfg.items()))
            return 'The disk with the projects hangs at %s now, not at %s: I use it there' % (new, old)
    return ''


def ram_gb():
    m = re.search(r'MemAvailable:\s+(\d+)', read('/proc/meminfo'))
    return int(m.group(1)) / 1048576.0 if m else 99.0


def boot_time():
    m = re.search(r'^btime (\d+)', read('/proc/stat'), re.M)
    return int(m.group(1)) if m else 0


def procs(names):
    """[(pid, command line)] of the running programs with these names (the kernel keeps 15 letters of a name)"""
    want = set(n[:15] for n in names)
    out = []
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            with open('/proc/%s/comm' % p) as f:
                name = f.read().strip()
            with open('/proc/%s/cmdline' % p, 'rb') as f:
                cmd = f.read().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
            with open('/proc/%s/stat' % p) as f:
                state = f.read().rsplit(')', 1)[1].split()[0]
        except (OSError, IndexError):
            continue
        if state == 'Z':
            continue
        if name in want or (name == 'dotnet' and 'UnrealBuildTool' in cmd and 'UnrealBuildTool' in names):
            out.append((int(p), cmd))
    return out


def alive(pid):
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except (OSError, IndexError):
        return False


def parse_status(out):
    """[(two letters, path)] from git status --porcelain=v1 -z"""
    res, items, i = [], out.split('\0'), 0
    while i < len(items):
        x = items[i]
        i += 1
        if x:
            i += x[0] in 'RC'          # a rename is followed by the old name
            res.append((x[:2], x[3:]))
    return res


def sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
    except OSError:
        return None
    return h.hexdigest()


def desktop_env(cfg):
    """the environment of a program that has to show windows on the desktop"""
    e = dict(os.environ)
    uid = os.getuid()
    rt = '/run/user/%d' % uid
    if os.path.isdir(rt):
        e.setdefault('XDG_RUNTIME_DIR', rt)
        if os.path.exists(rt + '/bus'):
            e.setdefault('DBUS_SESSION_BUS_ADDRESS', 'unix:path=%s/bus' % rt)
    d = cfg['display'] or e.get('DISPLAY', '')
    if not d:
        try:
            xs = sorted(n for n in os.listdir('/tmp/.X11-unix') if re.match(r'X\d+$', n))
        except OSError:
            xs = []
        d = ':' + xs[0][1:] if xs else ':0'
    e['DISPLAY'] = d
    if cfg['xauthority']:
        e['XAUTHORITY'] = cfg['xauthority']
    elif not os.path.exists(e.get('XAUTHORITY') or '/nonexistent'):
        for x in (os.path.expanduser('~/.Xauthority'), rt + '/gdm/Xauthority'):
            if os.path.exists(x):
                e['XAUTHORITY'] = x
                break
    return e


# ---------------------------------------------------------------------------------------------------- texts
JOB_ORDER = ['burrower', 'airship_look', 'airship_rig', 'airship_ink', 'ink', 'jetpack', 'jetpack_bp']
RETRY = ('airship_look',)        # its size checks can fail while textures still load, so a second try is worth it

HELPER_H_TEXT = '''// Made by Tools/PCPending/run_pending.py for one run, removed at its end. Never commit it.
#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "PendingEditorHelper.generated.h"

class UBlueprint;

UCLASS()
class AURA_API UPendingEditorHelper : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Editor only: the Parent Socket of a component that was added in a Blueprint. Compile the Blueprint afterwards. */
	UFUNCTION(BlueprintCallable, Category = "Pending")
	static bool SetParentSocket(UBlueprint* Blueprint, FName ComponentName, FName SocketName);
};
'''
HELPER_CPP_TEXT = '''// Made by Tools/PCPending/run_pending.py for one run, removed at its end. Never commit it.
#include "PendingEditorHelper.h"

#include "Engine/Blueprint.h"
#include "Engine/SCS_Node.h"
#include "Engine/SimpleConstructionScript.h"

bool UPendingEditorHelper::SetParentSocket(UBlueprint* Blueprint, FName ComponentName, FName SocketName)
{
#if WITH_EDITOR
	if (Blueprint && Blueprint->SimpleConstructionScript)
	{
		if (USCS_Node* Node = Blueprint->SimpleConstructionScript->FindSCSNode(ComponentName))
		{
			Node->Modify();
			Node->AttachToName = SocketName;
			return true;
		}
	}
#endif
	return false;
}
'''

# .... Python that runs inside the editor. All of it runs in one shared namespace, so names start with pend_ / PEND_.
QUIT = r'''
import unreal
def pend_quit():
    # an animation Blueprint editor that is open while the editor closes crashed UE 5.8 here: close them first
    aes = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
    for root in ('/Game/Assets/MyShip', '/Game/Assets/Enemies', '/Game/MechSentinel', '/Game/Level/MechChar', '/Game/Assets/Characters/Mech'):
        for p in unreal.EditorAssetLibrary.list_assets(root, recursive=True, include_folder=False):
            d = unreal.EditorAssetLibrary.find_asset_data(p)
            if d.is_valid() and d.is_asset_loaded():
                aes.close_all_editors_for_asset(d.get_asset())
try:
    pend_quit()
except Exception as e:
    print('closing asset editors: %r' % e)
pend_e = unreal.EditorLoadingAndSavingUtils
print('dirty', [str(p.get_name()) for p in pend_e.get_dirty_content_packages()], [str(p.get_name()) for p in pend_e.get_dirty_map_packages()])
unreal.SystemLibrary.quit_editor()
'''

WARM_TEXTURES = r'''
import unreal
PEND_KEEP = [unreal.load_asset(p.split('.')[0]) for p in unreal.EditorAssetLibrary.list_assets('/Game/Assets/MyShip/Drivable/Textures', recursive=True)]
PEND_KEEP += [unreal.load_asset('/Game/Assets/MyShip/Drivable/SK_Airship'), unreal.load_asset('/Game/Assets/MyShip/Drivable/SM_AirshipR3_HullDetail')]
print('INFO: %d ship assets loaded' % len([a for a in PEND_KEEP if a]))
'''

INK = r'''
import importlib.util, os, sys, unreal
def pend_ink(name, folder, **k):
    p = os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'SourceArt', folder, name + '.py')
    spec = importlib.util.spec_from_file_location(name, p)       # not run as a script: main() is called below
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    print('RESULT: %s' % ('PASS' if m.main(**k) else 'FAIL, the reason is in the log'))
'''
ENEMY_INK = INK + "pend_ink('ue_enemy_ink', 'EnemyInk', sentinel=True, burrower=True)\n"
SHIP_INK = INK + "pend_ink('ue_airship_ink', 'AirshipInk')\n"

TENTACLES = r'''
import unreal
def pend_tentacles():
    path = '/Game/MechSentinel/Data/DA_MechSentinelConfig'
    asset = unreal.load_asset(path)
    traits = [t for t in asset.get_editor_property('config').get_editor_property('traits') if t and t.get_class().get_name() == 'MechSentinelTentacleTrait']
    if not traits:
        print('FAIL: no tentacle trait in %s' % path)
        return
    changed = 0
    for t in traits:
        s = t.get_editor_property('tentacles')
        n = s.get_editor_property('points_per_tentacle')
        if n == 12:          # the old number of points, saved in the asset; any other number is somebody's own choice
            s.set_editor_property('points_per_tentacle', 23)
            t.modify()
            t.set_editor_property('tentacles', s)
            changed += 1
        now = t.get_editor_property('tentacles').get_editor_property('points_per_tentacle')
        print('%s: points per tentacle %s (was %s)' % ('PASS' if now == 23 or n != 12 else 'FAIL', now, n))
    if changed:
        asset.modify()
        print('%s: %s saved' % ('PASS' if unreal.EditorAssetLibrary.save_loaded_asset(asset, False) else 'FAIL', path))
pend_tentacles()
'''

JETPACK_IMPORT = r'''
import importlib.util, os, sys, unreal
def pend_say(ok, text):
    print('%s: %s' % ('PASS' if ok else 'FAIL', text))
def pend_name(o):
    return o.get_path_name().split('.')[0] if o else None
def pend_jetpack():
    p = os.path.join(os.path.abspath(unreal.Paths.project_dir()), 'SourceArt/MechJetpack/ue_import_mech_jetpack.py')
    spec = importlib.util.spec_from_file_location('ue_import_mech_jetpack', p)
    m = importlib.util.module_from_spec(spec)
    sys.modules['ue_import_mech_jetpack'] = m
    spec.loader.exec_module(m)
    m.main()
    root = '/Game/Level/MechChar/JetPack'
    for part, inst, nozzles in (('Back', 'Back', ('Nozzle_L', 'Nozzle_R')), ('Foot_L', 'Foot', ('Nozzle',)), ('Foot_R', 'Foot', ('Nozzle',))):
        mesh = unreal.load_asset('%s/Meshes/SM_MechJetpack_%s' % (root, part))
        pend_say(mesh is not None, 'SM_MechJetpack_%s imported' % part)
        if not mesh:
            continue
        got = dict((str(s.get_editor_property('material_slot_name')), pend_name(s.get_editor_property('material_interface'))) for s in mesh.get_editor_property('static_materials'))
        want = {'Body': '%s/Materials/MI_MechJetpack_%s' % (root, inst), 'Glow': '/Game/Level/MechChar/Mats/Texs/M_Emissive', 'Outline': '/Game/Level/MechChar/Mats/M_Outline'}
        pend_say(got == want, 'SM_MechJetpack_%s materials %s' % (part, got))
        pend_say(all(mesh.find_socket(n) for n in nozzles), 'SM_MechJetpack_%s has its nozzle sockets' % part)
    mech = unreal.load_asset('/Game/Assets/Characters/Mech/SKM_mech/SKM_Mech')
    for n in ('JetPackSocket', 'FootJetSocket_L', 'FootJetSocket_R'):
        pend_say(bool(mech and mech.find_socket(n)), 'the mech has the socket %s' % n)
    dirty = [str(x.get_name()) for x in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()]
    pend_say(not [d for d in dirty if 'JetPack' in d or '/Characters/Mech/' in d], 'everything is saved (%s)' % dirty)
pend_jetpack()
'''

JETPACK_BP = r'''
import unreal
PEND_FAILS = []
def pend_say(ok, text):
    if not ok:
        PEND_FAILS.append(text)
    print('%s: %s' % ('PASS' if ok else 'FAIL', text))
    return bool(ok)
def pend_path(o):
    return o.get_path_name().split('.')[0] if o else None
def pend_spawned(bp):
    """what a mech placed in a level looks like: {component: (parent, socket, mesh, world location, world scale)}"""
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    a = eas.spawn_actor_from_object(bp, unreal.Vector(0.0, 0.0, 5000.0), unreal.Rotator(0.0, 0.0, 0.0))
    out = {}
    for c in a.get_components_by_class(unreal.SceneComponent):
        p = c.get_attach_parent()
        mesh = c.get_editor_property('static_mesh') if isinstance(c, unreal.StaticMeshComponent) else None
        t = c.get_world_transform()
        out[str(c.get_name())] = {'parent': str(p.get_name()) if p else None, 'socket': str(c.get_attach_socket_name()), 'mesh': pend_path(mesh),
                                  'at': t.translation, 'rot': t.rotation, 'scale': t.scale3d}
    mesh = a.get_editor_property('mesh')
    out['_sockets'] = dict((n, mesh.get_socket_location(n)) for n in ('JetPackSocket', 'FootJetSocket_L', 'FootJetSocket_R'))
    eas.destroy_actor(a)
    return out
def pend_bp():
    eal, ml = unreal.EditorAssetLibrary, unreal.MathLibrary
    lib = unreal.SubobjectDataBlueprintFunctionLibrary
    sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    bp = eal.load_asset('/Game/Level/MechChar/BP_MyCharMech')
    new = dict((k, eal.load_asset('/Game/Level/MechChar/JetPack/Meshes/SM_MechJetpack_' + k)) for k in ('Back', 'Foot_L', 'Foot_R'))
    if not pend_say(bp is not None and all(new.values()), 'the Blueprint and the three jetpack meshes load'):
        return
    before = pend_spawned(bp)
    def parts():
        d = {}
        for h in sds.k2_gather_subobject_data_for_blueprint(bp):
            x = lib.get_data(h)
            d[str(lib.get_variable_name(x))] = (h, x)
        return d
    def template(x):
        return (lib.get_object_for_blueprint(x, bp) if hasattr(lib, 'get_object_for_blueprint') else None) or lib.get_object(x)
    P = parts()
    if not pend_say('JetPackMeshComponent' in P and 'Mesh' in P, 'BP_MyCharMech has Mesh and JetPackMeshComponent'):
        return
    back = template(P['JetPackMeshComponent'][1])
    print('INFO: the old pack: %s, parts hanging on it: %s' % (before.get('JetPackMeshComponent'), [k for k, v in before.items() if isinstance(v, dict) and v.get('parent') == 'JetPackMeshComponent']))
    # what hangs on the pack (the flames) stays where it is in the world while the pack itself moves onto its socket
    old = ml.make_transform(back.get_editor_property('relative_location'), back.get_editor_property('relative_rotation'), back.get_editor_property('relative_scale3d'))
    for name, (h, x) in P.items():
        if name != 'JetPackMeshComponent' and lib.is_attached_to(x, P['JetPackMeshComponent'][0]) and before.get(name, {}).get('parent') == 'JetPackMeshComponent':
            c = template(x)
            t = ml.compose_transforms(ml.make_transform(c.get_editor_property('relative_location'), c.get_editor_property('relative_rotation'), c.get_editor_property('relative_scale3d')), old)
            c.modify()
            c.set_editor_property('relative_location', t.translation)
            c.set_editor_property('relative_rotation', t.rotation.rotator())
            c.set_editor_property('relative_scale3d', t.scale3d)
    def put(c, mesh):
        c.modify()
        c.set_editor_property('static_mesh', mesh)
        c.set_editor_property('override_materials', [])
        c.set_editor_property('relative_location', unreal.Vector(0.0, 0.0, 0.0))
        c.set_editor_property('relative_rotation', unreal.Rotator(0.0, 0.0, 0.0))
        c.set_editor_property('relative_scale3d', unreal.Vector(1.0, 1.0, 1.0))
    put(back, new['Back'])
    for name, (h, x) in P.items():          # an old pack mesh on another component would show inside the new one
        c = template(x)
        if name != 'JetPackMeshComponent' and isinstance(c, unreal.StaticMeshComponent) and (pend_path(c.get_editor_property('static_mesh')) or '').endswith('/JetPackScaled'):
            c.modify()
            c.set_editor_property('visible', False)
            print('INFO: hid the old pack mesh on %s' % name)
    helper = getattr(unreal, 'PendingEditorHelper', None)
    feet = (('FootJetL', 'Foot_L', 'FootJetSocket_L'), ('FootJetR', 'Foot_R', 'FootJetSocket_R'))
    if helper is None:
        print('WARN: the foot jets need their Parent Socket set by hand (README of SourceArt/MechJetpack), so they are not added')
        feet = ()
    for name, key, socket in feet:
        if name not in P:
            a = unreal.AddNewSubobjectParams()
            a.set_editor_property('parent_handle', P['Mesh'][0])
            a.set_editor_property('new_class', unreal.StaticMeshComponent)
            a.set_editor_property('blueprint_context', bp)
            r = sds.add_new_subobject(a)
            h = r[0] if isinstance(r, tuple) else r
            if not pend_say(lib.is_handle_valid(h) and sds.rename_subobject(h, unreal.Text(name)), 'added %s under Mesh' % name):
                return
            P = parts()
        c = template(P[name][1])
        put(c, new[key])
        c.set_editor_property('generate_overlap_events', False)
        c.set_editor_property('can_ever_affect_navigation', False)
        c.set_collision_profile_name('NoCollision')
        pend_say(helper.set_parent_socket(bp, name, socket), '%s hangs on %s' % (name, socket))
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    S = unreal.BlueprintStatus
    pend_say(bp.get_editor_property('status') in (S.BS_UP_TO_DATE, S.BS_UP_TO_DATE_WITH_WARNINGS), 'BP_MyCharMech compiles')
    now = pend_spawned(bp)
    for name, key, socket in (('JetPackMeshComponent', 'Back', 'JetPackSocket'),) + tuple(feet):
        c = now.get(name) or {}
        far = (c['at'] - now['_sockets'][socket]).length() if c else 1e9
        pend_say(bool(c) and c['mesh'] == pend_path(new[key]) and c['socket'] == socket and far < 1.0, 'on a placed mech %s shows %s at %s (%.2f cm off)' % (name, c.get('mesh'), c.get('socket'), far))
    moved = [k for k, v in before.items() if isinstance(v, dict) and 'at' in v and k in now and k != 'JetPackMeshComponent' and ((v['at'] - now[k]['at']).length() > 0.5 or (v['scale'] - now[k]['scale']).length() > 0.01)]
    pend_say(not moved, 'nothing else on the mech moved (%s)' % (moved or 'all in place'))
    pend_say(not [k for k in before if k not in now], 'no component got lost')
    if not PEND_FAILS:
        pend_say(eal.save_loaded_asset(bp, False), 'BP_MyCharMech saved')
try:
    pend_bp()
except Exception:
    import traceback
    PEND_FAILS.append('error')
    print('FAIL: ' + traceback.format_exc())
print('RESULT: ' + ('FAIL' if PEND_FAILS else 'PASS'))
'''

BP_LIST = r'''
import unreal
def pend_list():
    t = unreal.TopLevelAssetPath
    f = unreal.ARFilter(class_paths=[t('/Script/Engine', 'Blueprint'), t('/Script/Engine', 'AnimBlueprint'), t('/Script/UMGEditor', 'WidgetBlueprint')],
                        package_paths=['/Game'], recursive_paths=True)
    out = []
    for d in unreal.AssetRegistryHelpers.get_asset_registry().get_assets(f) or []:
        if '/Script/Aura.' in str(d.get_tag_value('NativeParentClass') or ''):
            out.append(str(d.package_name))
    return sorted(out)
PEND_BPS = pend_list()
print('INFO: %d Blueprints of our C++ classes: %s' % (len(PEND_BPS), PEND_BPS))
'''
BP_LOAD = r'''
import time, unreal
pend_t = time.time()
while PEND_BPS and time.time() - pend_t < 15.0:
    pend_p = PEND_BPS.pop(0)
    pend_b = unreal.load_asset(pend_p)
    if pend_b is None or pend_b.get_editor_property('status') == unreal.BlueprintStatus.BS_ERROR:
        print('FAIL: %s %s' % (pend_p, 'does not load' if pend_b is None else 'has compile errors'))
    else:
        print('PASS: ' + pend_p)
print('LEFT %d' % len(PEND_BPS))
'''
PLAY_BEGIN = "unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()\n"
PLAY_END = "unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_end_play()\n"
PLAY_WORLDS = r'''
import json, unreal
def pend_worlds():
    """[(is it the server, world)], the server first"""
    w = [(unreal.GameplayStatics.get_game_mode(x) is not None, x) for x in unreal.EditorLevelLibrary.get_pie_worlds(False)]
    return sorted(w, key=lambda t: not t[0])
'''
PLAY_STATE = PLAY_WORLDS + r'''
def pend_state():
    out = []
    for srv, w in pend_worlds():
        pc = unreal.GameplayStatics.get_player_controller(w, 0)
        pawn = pc.get_controlled_pawn() if pc else None
        out.append({'server': srv, 'pawn': str(pawn.get_class().get_name()) if pawn else None})
    print('JSON ' + json.dumps({'worlds': out}))
pend_state()
'''
PLAY_CMD = PLAY_WORLDS + r'''
for pend_s, pend_w in pend_worlds():
    if pend_s:
        unreal.SystemLibrary.execute_console_command(pend_w, %r)
'''
PLAY_CAVE = PLAY_WORLDS + r'''
def pend_cave():
    """one more piece of path on the server; tells whether there is a cave by now"""
    w = [x for s, x in pend_worlds() if s]
    sp = list(unreal.GameplayStatics.get_all_actors_of_class(w[0], unreal.MyHexPathSpawner)) if w else []
    if not sp:
        return {'error': 'no path spawner in the map'}
    n = len(sp[0].get_segments())
    if [i for i in range(n) if sp[0].is_cave_segment(i)]:
        return {'cave': True, 'segments': n}
    sp[0].extend_path()
    return {'segments': n + 1}
print('JSON ' + json.dumps(pend_cave()))
'''
PLAY_CAVE_COUNT = PLAY_WORLDS + r'''
def pend_count():
    out = []
    for srv, w in pend_worlds():
        c = []
        for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.MyHexCaveSegment):
            c.append(dict((str(x.get_name()), x.get_instance_count()) for x in a.get_components_by_class(unreal.InstancedStaticMeshComponent) if str(x.get_name()) in ('WallISM', 'TrackISM')))
        out.append({'server': srv, 'counts': sorted(c, key=str)})
    print('JSON ' + json.dumps({'worlds': out}))
pend_count()
'''

PHOTO_SET = r'''
import math, os, unreal
def pend_moon(actors):
    """where the brightest directional light of the map shines from, as a yaw; None when there is none"""
    best = None
    for a in actors:
        c = a.get_component_by_class(unreal.DirectionalLightComponent) if isinstance(a, unreal.DirectionalLight) else None
        if c and c.is_visible() and (best is None or c.get_editor_property('intensity') > best[0]):
            f = a.get_actor_forward_vector()
            best = (c.get_editor_property('intensity'), math.degrees(math.atan2(-f.y, -f.x)))
    return best[1] if best else None
def pend_photo_set():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    there = list(eas.get_all_level_actors())
    moon = pend_moon(there)
    for a in there:
        if a.get_actor_label().startswith('TEMP_PEND_'):
            eas.destroy_actor(a)
    up = 60000.0          # 600 m above the map: nothing is in the way, and the map's own moon, sky and colour grading light it
    lo, hi, x, placed = None, None, 0.0, []
    for i, p in enumerate(PH['assets']):
        o = unreal.load_asset(p)
        if o is None:
            print('FAIL: %s is not there' % p)
            return
        a = eas.spawn_actor_from_object(o, unreal.Vector(0.0, 0.0, up), unreal.Rotator(0.0, 0.0, 0.0))
        a.set_actor_label('TEMP_PEND_%d' % i)
        placed.append(a)
        c, e = a.get_actor_bounds(False)
        a.set_actor_location(unreal.Vector(0.0, x + e.y - c.y if i else 0.0, 2.0 * up - (c.z - e.z)), False, True)
        c, e = a.get_actor_bounds(False)
        x = c.y + e.y * 1.25
        lo = [min(l, v) for l, v in zip(lo or [1e12] * 3, (c.x - e.x, c.y - e.y, c.z - e.z))]
        hi = [max(h, v) for h, v in zip(hi or [-1e12] * 3, (c.x + e.x, c.y + e.y, c.z + e.z))]
    f = PH.get('focus', (0.5, 0.5, 0.5))
    at = unreal.Vector(*[l + (h - l) * k for l, h, k in zip(lo, hi, f)])
    size = max(hi[1] - lo[1], hi[2] - lo[2], (hi[0] - lo[0]) * 0.7) * PH.get('zoom', 1.0)
    fov, yaw, pitch = PH.get('fov', 40.0), math.radians(PH.get('yaw', 30.0)), math.radians(PH.get('pitch', 12.0))
    d = 0.62 * size / math.tan(math.radians(fov) / 2.0) + 50.0
    frm = unreal.Vector(at.x + d * math.cos(yaw) * math.cos(pitch), at.y + d * math.sin(yaw) * math.cos(pitch), at.z + d * math.sin(pitch))
    # everything turns together until the moon stands this far to the side of the camera: 35 = light from the front, 150 = from behind
    turn = 0.0 if moon is None else moon - PH.get('side', 35.0) - PH.get('yaw', 30.0)
    def spin(v):
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        return unreal.Vector(v.x * c - v.y * s, v.x * s + v.y * c, v.z)
    for a in placed:
        a.set_actor_location_and_rotation(spin(a.get_actor_location()), unreal.Rotator(0.0, 0.0, turn), False, True)
    at, frm = spin(at), spin(frm)
    cap = eas.spawn_actor_from_class(unreal.SceneCapture2D, frm, unreal.MathLibrary.find_look_at_rotation(frm, at))
    cap.set_actor_label('TEMP_PEND_camera')
    rt = unreal.RenderingLibrary.create_render_target2d(w, 1600, 900, unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cc = cap.capture_component2d
    for k, v in (('texture_target', rt), ('capture_source', unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR), ('always_persist_rendering_state', True), ('fov_angle', float(fov))):
        cc.set_editor_property(k, v)
    try:                  # a capture leaves Lumen out unless it is told to use it
        pp = cc.get_editor_property('post_process_settings')
        for k, v in (('override_dynamic_global_illumination_method', True), ('dynamic_global_illumination_method', unreal.DynamicGlobalIlluminationMethod.LUMEN),
                     ('override_reflection_method', True), ('reflection_method', unreal.ReflectionMethod.LUMEN)):
            pp.set_editor_property(k, v)
        cc.set_editor_property('post_process_settings', pp)
    except Exception as e:
        print('INFO: pictures without Lumen: %r' % e)
    cc.capture_scene()
    globals()['PEND_CAM'] = (w, cc, rt)
    print('PASS: set up %s, the moon at yaw %s' % (PH['name'], moon))
pend_photo_set()
'''
PHOTO_TAKE = r'''
def pend_photo_take():
    w, cc, rt = PEND_CAM
    for _ in range(12):          # exposure and anti-aliasing build up over a few pictures
        cc.capture_scene()
    f = os.path.join(PH['out'], PH['name'] + '.png')
    unreal.RenderingLibrary.export_render_target(w, rt, PH['out'], PH['name'] + '.png')
    ok = os.path.exists(f) and os.path.getsize(f) > 5000
    print('%s: %s' % ('PASS' if ok else 'FAIL', f))
pend_photo_take()
'''
PEND_MECH, PEND_SM, PEND_SHIP = '/Game/Level/MechChar/BP_MyCharMech', '/Game/MechSentinel/Meshes/SM_MechSentinel_', '/Game/Assets/MyShip/Drivable/BP_AirshipPawn'
PHOTOS = [
    ('mech_back', {'assets': [PEND_MECH], 'yaw': 200.0, 'pitch': 12.0, 'zoom': 0.75, 'focus': (0.5, 0.5, 0.6)}),
    ('mech_front', {'assets': [PEND_MECH], 'yaw': 25.0, 'pitch': 8.0}),
    ('mech_feet', {'assets': [PEND_MECH], 'yaw': 215.0, 'pitch': 14.0, 'zoom': 0.35, 'focus': (0.5, 0.5, 0.12)}),
    ('sentinel', {'assets': [PEND_SM + 'Head', PEND_SM + 'Far'], 'yaw': 25.0}),
    ('sentinel_close', {'assets': [PEND_SM + 'Head'], 'yaw': 10.0, 'pitch': 5.0, 'zoom': 0.6}),
    ('burrower', {'assets': ['/Game/Assets/Enemies/Burrower/SK_Burrower'], 'yaw': 40.0, 'pitch': 18.0}),
    ('burrower_head', {'assets': ['/Game/Assets/Enemies/Burrower/SK_Burrower'], 'yaw': 25.0, 'zoom': 0.4, 'focus': (0.92, 0.5, 0.5)}),
    ('airship_side', {'assets': [PEND_SHIP], 'yaw': 90.0, 'pitch': 6.0}),
    ('airship_front', {'assets': [PEND_SHIP], 'yaw': 35.0, 'pitch': 14.0}),
    ('airship_plates', {'assets': [PEND_SHIP], 'yaw': 80.0, 'pitch': 4.0, 'zoom': 0.3, 'focus': (0.45, 0.5, 0.4)}),
    ('airship_deck', {'assets': [PEND_SHIP], 'yaw': 150.0, 'pitch': 35.0, 'zoom': 0.6}),
    ('airship_below', {'assets': [PEND_SHIP], 'yaw': 60.0, 'pitch': -22.0}),
    ('airship_shade', {'assets': [PEND_SHIP], 'yaw': 90.0, 'pitch': 6.0, 'side': 150.0}),
    ('airship_far', {'assets': [PEND_SHIP], 'yaw': 60.0, 'pitch': 5.0, 'zoom': 6.0}),
]

# .... the play-tests that other threads wrote, in the order in which they tell most
_START, _SHIP = '/Game/Maps/StartupMap', '/Game/Assets/MyShip/Drivable/Maps/L_AirshipTest'
_AS, _BW, _BS = 'Docs/Airship/scripts/ue/', 'Docs/Burrower/scripts/pie/', 'Docs/BeamSplash/scripts/pie/'
_BWT = dict(map=_START, listen=True, result='Saved/Burrower/pie_result.json', stop=_BW + 'bw_pie_cleanup.py', stop_sets={'BW_CLEANUP_STOP_PIE': True}, minutes=50,
            grab=['Docs/Burrower/scripts/pie/xgrab_loop.sh'])
_BSP = dict(map='/Game/MechSentinel/Demo/L_MechSentinelDemo', status=_BS + 'bs_status.py', done='done True', stop=_BS + 'bs_stop.py', minutes=25)
PLAYS = [
    dict(key='smoke', title='All together: Blueprints, caves, network, a ship', map=_START, listen=True, fn='play_smoke'),
    dict(key='photos', title='Pictures of the new looks', map=_START, fn='play_photos'),
    dict(_BWT, key='burrower', title='Burrower: chase, hoses, damage, death, respawn', arm=_BW + 'bw_pie_test.py'),
    dict(key='airship_solo', title='Airship alone: guns, turrets, stairs, flying', map=_SHIP, arm=_AS + 'as_95_r3_pie_solo.py', armed=('RESULT: ARMED',),
         sets={'AS59_ONLY': (), 'AS59_SCHEME': 3, 'AS59_AIM_SCHEME': 0, 'AS59_DRIFT_SCHEMES': (3, 1, 0), 'AS95_ONLY': ()}, status=_AS + 'as_59s_status.py',
         done='phase finished', stop=_AS + 'as_59x_stop.py', minutes=50, result='Saved/Airship/round3_pie/r2_result.json',
         baseline='Docs/Airship/round3/r3_pie_solo.json', grab=['Docs/Airship/scripts/harness/xgrab_loop.sh', 'Saved/Airship/round3_pie/xgrab']),
    dict(key='airship_mp', title='Airship with two players: guns, turrets, death, walking on deck', map=_SHIP, listen=True, arm=_AS + 'as_96_r3_pie_mp.py', armed=('RESULT: ARMED',),
         sets={'AS60_ONLY': (), 'AS60_LAG_MS': 100.0, 'AS60_SCHEME': 3, 'AS60_AIM_SCHEME': 0, 'AS60_CRUISE_THROTTLE': 1.0, 'AS96_ONLY': (), 'AS96_NO_GRABS': False},
         status=_AS + 'as_60s_status.py', done='phase finished', stop=_AS + 'as_60x_stop.py', minutes=70, result='Saved/Airship/round3_mp/r2mp_result.json',
         baseline='Docs/Airship/round3/r3_pie_mp.json', grab=['Docs/Airship/scripts/harness/xgrab_mp.sh', 'Saved/Airship/round3_mp/xgrab']),
    dict(key='swarm', title='Ships against the sentinel swarm', map=_SHIP, arm=_AS + 'as_62_pie_swarm.py', armed=('RESULT: ARMED',), status=_AS + 'as_62s_status.py',
         done='phase finished', stop=_AS + 'as_62x_stop.py', minutes=45, result='Saved/Airship/round2_swarm/sw_result.json'),
    dict(_BWT, key='burrower_death', title='Burrower: death through the Control Rig', arm=_BW + 'bw_pie_run_crragdoll.py'),
    dict(_BWT, key='burrower_orbit', title='Burrower: circling a player and a ship, bridge collapse', arm=_BW + 'bw_pie_run_orbit.py'),
    dict(key='lanes', title='Ship lanes: fuel, curves, lane edges', map=_START, arm=_AS + 'as_74_pie_match.py', armed=('RESULT: ARMED',),
         sets={'AS74_MAP': 'StartupMap', 'AS74_PASS': 'main', 'AS74_ONLY': ('T2.1', 'T2.4', 'T2.7', 'T2.10'), 'AS74_SCHEME': 3, 'AS74_CURVE_YAW': 60.0},
         status=_AS + 'as_74s_status.py', done='phase finished', stop=_AS + 'as_74x_stop.py', minutes=50, result='Saved/Match/b74_main/b74_result.json'),
    dict(_BSP, key='beam_solo', title='Beam splash, one player', arm=_BS + 'bs_run_standalone.py', sets={'BS_RUN_NAME': 'pending_solo'}, result='Saved/BeamSplash/pie/pending_solo/result.json',
         report=[_BS + 'bs_report.py', '<wc>/Saved/BeamSplash/pie/pending_solo', '--log', '<wc>/Saved/Logs/Aura.log'], report_ok='ALL PASS'),
    dict(_BSP, key='beam_mp', title='Beam splash, two players', listen=True, arm=_BS + 'bs_run_listen.py', sets={'BS_RUN_NAME': 'pending_mp'}, result='Saved/BeamSplash/pie/pending_mp/result.json',
         report=[_BS + 'bs_report.py', '<wc>/Saved/BeamSplash/pie/pending_mp', '--log', '<wc>/Saved/Logs/Aura.log'], report_ok='ALL PASS'),
    dict(key='match_mp', title='Versus match with two players', map=_START, listen=True, arm=_AS + 'as_75_pie_match_mp.py', armed=('RESULT: ARMED',),
         sets={'AS75_PLAYERS': 2, 'AS75_SCENARIOS': ('versus',), 'AS75_ONLY': (), 'AS75_SCHEME': 3}, status=_AS + 'as_75s_status.py', done='phase finished',
         stop=_AS + 'as_75x_stop.py', minutes=60, result='Saved/Match/b75_2p/b75_result.json'),
]

HANDS = {
    '26': ['Burrower: the upper hoses swing with the body and both ends stay attached; bullets still hurt the body.',
           '`Aura.Burrower.KillAll`: it dies and falls like before. Open PA_Burrower: the hose bodies show.'],
    '27': ['Fly, shoot from the turrets while turning the gunner all the way round, die at the helm (you are thrown out and respawn).',
           'A hit on the hull does not hurt the crew, a hit on the body does.',
           '`Aura.Airship.PFPace 0`, `1`, `2`, `3` while flying with Point & Fly: pick the pace you like. `Aura.Lane.Fuel 0` switches the off-lane fuel off.'],
    '28': ['L_MechSentinelDemo with `log LogGunShoot Verbose` and `log LogMySplashDamage Verbose`: bounced bullets do less damage each time (28, 19.6, 13.7).'],
    '29': ['Fly a ship along the path in StartupMap: the path grows ahead of it (the log says "grows the path").'],
    '30': ['The look of the sentinels and the Burrower from near and far in StartupMap, the frame time with a full swarm, how the longer tentacles move.',
           'The ship in its new paint in StartupMap: from the ice, from the deck and from far away, and `stat gpu` next to it. Two more looks are in the project: '
           'pick another Parent in `MI_AirshipInk_Look`. `LOOK = "today"` in `SourceArt/AirshipInk/ue_airship_ink.py` puts the old paint back.',
           '`mech.Swarm.NetBudgetLog 1` with a client: compare with `net.DisableBandwithThrottling 1`.'],
    '31': ['Run and fly through a cave (one comes after 3 to 6 pieces of path): both tracks reach the other end, camera and grapple work inside.'],
    '32': ['The jetpacks on the mech: size, place, look. The flames still sit where the old pack had them: hang them on the sockets `Nozzle_L`, `Nozzle_R` and `Nozzle`.',
           'The new plates, pipes and rivets on the airship, near and far.'],
    '33': ['In the air, aim at a floor more than 1 m below you and press the grapple: it pulls you down and you land. Less than 1 m below, level or above: it swings like before.',
           'Let go or jump in the middle of the pull: you keep the speed. Untick `bPullInLowerTargets` to compare.'],
}


# ---------------------------------------------------------------------------------------------------- the run
class Run:
    """state, log, status and outside programs of one run"""

    count = itertools.count(1)

    def __init__(self, cfg, args=None):
        self.cfg = cfg
        self.args = args
        self.moved = find_disk(cfg)
        self.root = cfg['root']
        self.dir = cfg['run_dir'] or os.path.join(self.root, '_PendingRun')
        self.main = os.path.join(self.root, cfg['main_copy'])
        self.lock_dir = os.path.join(self.root, '.ue_lock')
        self.lock_log = os.path.join(self.root, '.ue_lock_log')
        self.started = time.time()
        self.stamp = stamp()
        self.stop_flag = None
        self.children = {}
        self.activity = ''
        self.activity_t = time.time()
        self.phase = ''
        self.wc = None
        self.have_lock = False
        self.awake = None
        self.steps_out = []
        self.mutex = threading.RLock()
        self.st = read_json(os.path.join(self.dir, 'state.json')) or {}
        self.st.setdefault('jobs', {})
        self.st.setdefault('plays', {})
        self.rep = os.path.join(self.dir, 'reports', self.stamp)
        self.log_path = os.path.join(self.dir, 'run.log')

    # .... log and status
    def path(self, *p):
        return os.path.join(self.dir, *p)

    def log(self, text):
        line = '%s %s' % (time.strftime('%m-%d %H:%M:%S'), text)
        print(line, flush=True)
        with self.mutex:
            os.makedirs(self.dir, exist_ok=True)
            with open(self.log_path, 'a', encoding='utf-8') as f:
                f.write(line + '\n')

    def save(self):
        with self.mutex:
            write(self.path('state.json'), json.dumps(self.st, indent=1, sort_keys=True, default=str))
            self.write_status()

    def set_phase(self, title):
        self.check()
        self.phase = title
        self.log('== ' + title)
        self.now(title)

    def now(self, text):
        self.activity, self.activity_t = text, time.time()
        self.write_status()

    def problem(self, text):
        self.log('PROBLEM: ' + text)
        self.st.setdefault('problems', []).append(text)
        self.save()

    def note(self, text):
        self.log('note: ' + text)
        self.st.setdefault('notes', []).append(text)
        self.save()

    def write_status(self):
        fin = self.st.get('finished')
        L = []
        if fin:
            L.append('%s (%s, after %s): %s' % (fin['result'].upper(), fin['local'], dur(fin['took']), fin['text']))
        else:
            L.append('RUNNING since %s (%s so far). %s' % (time.strftime('%H:%M', time.localtime(self.started)),
                                                       dur(time.time() - self.started), self.phase))
            if self.activity and self.activity != self.phase:
                L.append('Now: %s (%s)' % (self.activity, dur(time.time() - self.activity_t)))
        prs = self.st.get('prs') or []
        if prs:
            L.append('Pull requests in the build: %s' % (', '.join('#%s' % p['number'] for p in prs if p.get('state') == 'in') or 'none yet'))
            for p in prs:
                if p.get('state') in ('conflict', 'dropped'):
                    L.append('  left out #%s: %s' % (p['number'], p.get('why', '')[:300]))
        for title, d in (('Editor jobs', self.st['jobs']), ('Play-tests', self.st['plays'])):
            if d:
                L.append('%s:' % title)
                for k in sorted(d, key=lambda k: d[k].get('order', 99)):
                    j = d[k]
                    L.append('  %-8s %s%s' % (j.get('status', '?'), j.get('title', k), (': ' + j['note'][:400]) if j.get('note') else ''))
        if self.st.get('problems'):
            L.append('Problems:')
            L += ['  - ' + p[:600] for p in self.st['problems'][-12:]]
        if fin and self.st.get('report'):
            L.append('Report: ' + self.st['report'])
        write(self.path('status.txt'), '\n'.join(L) + '\n')

    def beat(self):
        """a thread: shows that the run is alive, and notices a stop request"""
        while True:
            try:
                write(self.path('heartbeat.json'), json.dumps({'pid': os.getpid(), 't': time.time(), 'now': self.activity,
                                                              'since': self.activity_t, 'phase': self.phase}))
                s = read(self.path('STOP')).strip()
                if s and self.stop_flag != 'now':
                    self.stop_flag = 'now' if s == 'now' else 'soft'
                if not self.st.get('finished'):
                    self.write_status()
            except Exception:  # noqa: BLE001  (never let the status thread end the run)
                pass
            time.sleep(min(5.0, self.cfg['tick'] * 5))

    # .... stopping and waiting
    def check(self, soft=True):
        if self.stop_flag == 'now' or (soft and self.stop_flag):
            raise Stopped('asked to stop')

    def sleep(self, s, soft=True):
        end = time.time() + s
        while True:
            self.check(soft)
            left = end - time.time()
            if left <= 0:
                return
            time.sleep(min(left, 0.5))

    def limit(self, s):
        return s * self.cfg['time_factor']

    # .... outside programs
    def run(self, args, cwd=None, timeout=600, env=None, log=None, soft=False):
        """runs a program to its end; returns (exit code, output). Exit code 124 = took too long."""
        logs = self.path('logs') if os.path.isdir(self.dir) else tempfile.gettempdir()      # --check makes no folder of its own
        path = log or os.path.join(logs, 'pending_cmd_%d_%d.tmp' % (os.getpid(), next(self.count)))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            try:
                p = subprocess.Popen(args, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     start_new_session=True)
            except OSError as e:
                if not log:
                    os.unlink(path)
                return 127, str(e)
        self.children[p.pid] = p
        end = time.time() + self.limit(timeout)
        rc = None
        try:
            while True:
                rc = p.poll()
                if rc is not None:
                    break
                self.check(soft)
                if time.time() > end:
                    self.kill_group(p)
                    rc = 124
                    break
                time.sleep(min(self.cfg['poll'], 0.2))
        except Stopped:
            self.kill_group(p)
            raise
        finally:
            self.children.pop(p.pid, None)
            out = read(path)
            if not log:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        return rc, out

    @staticmethod
    def kill_group(p):
        for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
            try:
                os.killpg(p.pid, sig)
            except OSError:
                pass
            end = time.time() + wait
            while time.time() < end:
                if p.poll() is not None:
                    return
                time.sleep(0.1)

    # .... git
    def git_env(self, more=None):
        e = desktop_env(self.cfg)
        e.update({'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'never', 'GIT_EDITOR': 'true', 'LC_ALL': 'C'})
        e.update(more or {})
        return e

    def git(self, *args, **kw):
        """git in the work copy; raises when the exit code is not in ok"""
        ok = kw.pop('ok', (0,))
        copy = kw.pop('copy', None) or self.wc
        timeout = kw.pop('timeout', 900)
        rc, out = self.run(['git', '-C', copy, '-c', 'core.quotepath=off', '-c', 'gc.auto=0'] + self.git_who(copy) + list(args),
                           timeout=timeout, env=self.git_env(kw.pop('env', None)), log=kw.pop('log', None))
        if ok is not None and rc not in ok:
            raise RuntimeError('git %s: exit %d: %s' % (' '.join(args[:4]), rc, out.strip()[-600:]))
        return (rc, out) if ok is None else out

    def git_who(self, copy):
        """the PC's own git name when it has one (as the earlier threads' commits from here), else a neutral one"""
        if not hasattr(self, '_who'):
            rc, out = self.run(['git', '-C', copy, 'config', 'user.email'], timeout=30)
            self._who = [] if rc == 0 and out.strip() else ['-c', 'user.name=Claude', '-c', 'user.email=noreply@anthropic.com']
        return self._who

    def git_look(self, copy, *args, **kw):
        """git that only reads: takes no lock and refreshes no index (used on AuraRedo3 and on copies not chosen)"""
        return self.run(['git', '--no-optional-locks', '-C', copy, '-c', 'core.quotepath=off'] + list(args),
                        timeout=kw.get('timeout', 60), env=self.git_env({'GIT_OPTIONAL_LOCKS': '0'}))

    def head(self, ref='HEAD', copy=None):
        rc, out = self.git_look(copy or self.wc, 'rev-parse', '--verify', '-q', ref + '^{commit}')
        return out.strip() if rc == 0 else None

    def is_in(self, sha, ref='HEAD', copy=None):
        return self.git_look(copy or self.wc, 'merge-base', '--is-ancestor', sha, ref)[0] == 0

    def exists(self, rel):
        return os.path.exists(os.path.join(self.wc, rel))


    # ------------------------------------------------------------------------------------------------ looking at the PC
    def unreal_running(self, ours=None):
        """running Unreal programs; ours=False: only those that do not belong to the work copy"""
        out = []
        for pid, cmd in procs(UE_NAMES):
            mine = bool(self.wc) and (self.wc + '/') in cmd
            if ours is None or ours == mine:
                out.append((pid, cmd))
        return out

    def our_repo(self, p):
        if not os.path.exists(os.path.join(p, '.git')):
            return False
        rc, out = self.git_look(p, 'remote', 'get-url', 'origin')
        return rc == 0 and self.cfg['repo_match'].lower() in out.lower()

    def copy_state(self, p, timeout=900):
        """how usable a work copy is: {'ok', 'why', 'branch', 'head', 'built', 'mine'}"""
        d = {'path': p, 'ok': False, 'why': '', 'built': False, 'mine': False}
        if not self.our_repo(p):
            d['why'] = 'not a copy of the project'
            return d
        d['branch'] = self.git_look(p, 'rev-parse', '--abbrev-ref', 'HEAD')[1].strip()
        d['head'] = (self.head('HEAD', p) or '')[:10]
        d['built'] = os.path.exists(os.path.join(p, 'Binaries/Linux/libUnrealEditor-%s.so' % self.cfg['project']))
        d['mine'] = p == self.st.get('copy') and d['branch'] == self.cfg['branch']
        gd = self.git_look(p, 'rev-parse', '--absolute-git-dir')[1].strip()
        busy = [n for n in ('MERGE_HEAD', 'rebase-merge', 'rebase-apply', 'CHERRY_PICK_HEAD', 'REVERT_HEAD') if os.path.exists(os.path.join(gd, n))]
        lk = os.path.join(gd, 'index.lock')
        if os.path.exists(lk) and os.path.getmtime(lk) > boot_time() and not d['mine']:
            busy.append('index.lock')
        rc, out = self.git_look(p, 'status', '--porcelain=v1', '-z', timeout=timeout)
        if rc != 0:
            d['why'] = 'git status took too long' if rc == 124 else 'git status failed: %s' % out.strip()[-200:]
            return d
        rows = parse_status(out)
        changed = [f for s, f in rows if s != '??']
        if d['mine']:         # what the last run left when it was cut off is put in order by prepare(); anything else is somebody's
            local, allow = set(self.st.get('localized') or []), tuple((self.st.get('open_job') or {}).get('allow') or ())
            changed = [f for f in changed if f not in local and not (allow and f.startswith(allow))]
            if self.st.get('unverified'):
                busy, changed = [], []
        if busy or changed:
            d['why'] = 'has unfinished work of somebody (%s%s)' % (', '.join((busy + changed)[:4]), ' and %d more' % (len(changed) - 4) if len(changed) > 4 else '')
        else:
            d['ok'] = True
            d['why'] = 'mine from the last run' if d['mine'] else 'clean' + (', %d files git does not know' % (len(rows) - len(changed)) if len(rows) > len(changed) else '')
        return d

    def copies(self, timeout=900):
        """[(state)] of the existing work copies, the one to use first; the ones that cannot be used last"""
        names = [os.path.basename(self.args.copy.rstrip('/'))] if getattr(self.args, 'copy', None) else list(self.cfg['copies'])
        paths = [os.path.join(self.root, n) for n in names]
        if any(os.path.realpath(p) == os.path.realpath(self.main) for p in paths):
            raise Blocked('%s is your own copy; this script never works in it' % self.cfg['main_copy'])
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            L = list(ex.map(lambda p: self.copy_state(p, timeout), [p for p in paths if os.path.isdir(p)]))
        return sorted(L, key=lambda d: (not d['ok'], not d['mine'], not d['built'], paths.index(d['path'])))

    def look(self, quick=False):
        """everything that decides whether a run can start; changes nothing. Returns (lines, reasons it can not start)"""
        L, bad = [], []
        c = self.cfg
        with open(os.path.abspath(__file__), 'rb') as f:       # the number GitHub shows for the file, to tell versions apart
            raw = f.read()
        L.append('This script: %s' % hashlib.sha1(b'blob %d\0' % len(raw) + raw).hexdigest()[:10])
        L.append('PC on for %s; free memory %.1f GB; free disk on %s: %.1f GB, on the home disk: %.1f GB'
                 % (dur(time.time() - boot_time()), ram_gb(), self.root, free_gb(self.root), free_gb(os.path.expanduser('~'))))
        if self.moved:
            L.append(self.moved)
        if ram_gb() < c['min_ram_gb']:
            L.append('  the editor starts when %.0f GB of memory are free: closing the browser helps' % c['min_ram_gb'])
        if free_gb(os.path.expanduser('~')) < 2:
            L.append('  the home disk is almost full: Unreal keeps its shader cache there')
        ed = os.path.join(c['engine'], 'Engine/Binaries/Linux/UnrealEditor')
        if not has_projects(c):
            bad.append('the project is not in %s%s' % (self.root, self.closed_disks()))
        elif not os.access(self.root, os.W_OK):
            bad.append('%s belongs to another user of this PC: nothing can be written there' % self.root)
        for p, what in ((ed, 'the Unreal editor'), (self.build_sh(), 'the Unreal build script')):
            if not os.path.exists(p):
                bad.append('%s is missing: %s' % (what, p))
        for t, need in (('git', 1), ('git-lfs', 1), ('systemd-inhibit', 0), ('systemd-run', 0), ('xwininfo', 0), ('import', 0)):
            if not shutil.which(t):
                (bad if need else L).append('%s is not installed%s' % (t, '' if need else ' (not needed, only nicer)'))
        d = desktop_env(c)
        sock = '/tmp/.X11-unix/X' + d['DISPLAY'].split(':')[-1].split('.')[0]
        if not c['display'] and not os.path.exists(sock):
            bad.append('no desktop is logged in (no screen %s): log in to the desktop first' % d['DISPLAY'])
        ue = self.unreal_running()
        L.append('Unreal running: ' + ('; '.join('%d %s' % (p, cmd[:140]) for p, cmd in ue) or 'no'))
        o = read(os.path.join(self.lock_dir, 'owner')).strip()
        L.append('Unreal lock: ' + ((o or 'taken, no name') if os.path.isdir(self.lock_dir) else 'free'))
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            copies = ex.submit(self.copies, 30 if quick else 900)
            found = ex.submit(self.find_prs, True)
            hub = ex.submit(self.git_look, self.main, 'ls-remote', 'origin', 'refs/heads/' + c['base'], timeout=30)
            # asks GitHub whether this PC may push; a dry run without hooks sends nothing
            may = ex.submit(self.git_look, self.main, 'push', '--dry-run', '--no-verify', 'origin',
                            'HEAD:refs/heads/claude/may-this-pc-push', timeout=30)
            copies, (prs, how), (rc, out), (prc, pout) = copies.result(), found.result(), hub.result(), may.result()
        for s in copies:
            L.append('Work copy %s: %s, %s, on %s %s' % (os.path.basename(s['path']), s['why'], 'built' if s['built'] else 'not built', s.get('branch'), s.get('head')))
        best = copies[0]['path'] if copies and copies[0]['ok'] else None
        need = c['work_gb'] if best else c['new_copy_gb']
        L.append('Would use: %s; needs about %.0f GB of free disk' % (best or 'a new work copy _PendingWork', need))
        if free_gb(self.root) < need:
            bad.append('only %.1f GB free on %s, this needs about %.0f GB' % (free_gb(self.root), self.root, need))
        L.append('Pull requests (%s): %s' % (how, ', '.join('#%s' % p['number'] for p in prs) or 'none'))
        if not prs:
            bad.append('no pull requests found (is the PC online?)')
        L.append('GitHub from this PC: ' + ('reachable' if rc == 0 else 'NOT reachable'))
        if rc != 0:
            bad.append('git cannot reach GitHub: %s' % out.strip()[-200:])
        else:
            L.append('Pushing from this PC: ' + ('works' if prc == 0 else 'does NOT work, the results would stay on the PC: %s' % pout.strip()[-200:]))
        return L, bad

    def closed_disks(self):
        """names the disks of this PC that hang nowhere: the project may be on one of them"""
        rows = [l.split(' ') for l in self.run(['lsblk', '-rnpo', 'NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT'], timeout=10)[1].split('\n')]
        shut = [' '.join(x for x in r[:4] if x) for r in rows if len(r) == 5 and not r[4] and r[2] not in ('', 'swap', 'crypto_LUKS', 'LVM2_member')]
        return '. These disks are not open: %s. Click the one with the project in the Files app once' % ', '.join(shut) if shut else ''

    def disk_list(self, timeout=300, total=1800):
        """what takes the space, for a person to choose from; nothing is deleted by this script"""
        end, tops, here = time.time() + total, [self.root], os.path.realpath(self.root)
        m = here
        while not os.path.ismount(m):
            m = os.path.dirname(m)
        if m not in ('/', here):
            tops.append(m)                      # the other folders on the same disk
        dirs = []
        for top in tops:
            try:
                dirs += [p for p in (os.path.join(top, n) for n in sorted(os.listdir(top))) if os.path.isdir(p) and not os.path.islink(p)
                         and not (here + '/').startswith(os.path.realpath(p) + '/')]
            except OSError:
                pass

        def size(p):
            rc, out = self.run(['du', '-xB1M', '--max-depth=1', p], timeout=max(1.0, min(timeout, end - time.time())))
            rows = dict((b, int(a) / 1024.0) for a, b in re.findall(r'^(\d+)\t(.*)$', out, re.M))
            if rc == 124 or p not in rows:
                return (-1.0, p, '')
            parts = sorted(((g, os.path.basename(b)) for b, g in rows.items() if b != p and g >= 1.0), reverse=True)[:5]
            return (rows[p], p, ', '.join('%s %.1f' % (b, g) for g, b in parts))
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            L = sorted(ex.map(size, dirs), reverse=True)
        return (['%7.1f GB  %s%s' % (g, p, ' (%s)' % w if w else '') for g, p, w in L if g >= 0][:18]
                + ['      ? GB  %s (took too long to measure)' % p for g, p, w in L if g < 0])

    def recon(self):
        """a read-only look at AuraRedo3 and at things other threads left open. Stays on this PC (the repo is public)."""
        L = ['Read-only look at the PC, %s' % utc(), '']
        L += self.look()[0]
        L += ['', '-- What takes the disk'] + self.disk_list()
        m = self.main
        if os.path.isdir(m):
            L += ['', '-- %s (read only)' % m]
            L.append('branch %s at %s' % (self.git_look(m, 'rev-parse', '--abbrev-ref', 'HEAD')[1].strip(), (self.head('HEAD', m) or '')[:10]))
            rc, out = self.git_look(m, 'status', '--porcelain=v1', '-z', timeout=300)
            items = [x for x in out.split('\0') if x]
            self.st['main_changed'] = sorted(x[3:] for x in items)
            L.append('%d local changes:' % len(items))
            L += ['  ' + x for x in items[:200]]
            for rel in ('Saved/ClaudeBackups/MainMenu3_RESUME.md',):
                if os.path.exists(os.path.join(m, rel)):
                    L += ['', '-- ' + rel, read(os.path.join(m, rel))[:4000]]
            menu = os.path.join(m, 'Content')
            hits = []
            for dp, dn, fn in os.walk(menu):
                hits += [os.path.relpath(os.path.join(dp, f), m) for f in fn if 'menu3' in f.lower() or 'mainmenu' in f.lower()]
            L += ['', '-- Menu assets'] + ['  ' + h for h in sorted(hits)[:60]]
            ga = os.path.join(m, 'Content/Level/GAS/GameplayAbilities/GA_Beam/GA_BeamBP.uasset')
            try:
                with open(ga, 'rb') as f:
                    raw = f.read()
                L += ['', '-- GA_BeamBP calls: ' + ', '.join('%s %s' % (n, 'yes' if (n.encode() in raw or n.encode('utf-16-le') in raw) else 'NO')
                                                          for n in ('PlayBeamCastImpact', 'PlayBeamHitImpact'))]
            except OSError as e:
                L += ['', '-- GA_BeamBP not readable: %s' % e]
        L += ['', '-- Sleep blockers', self.run(['systemd-inhibit', '--list', '--no-pager'], timeout=10)[1][:2000]]
        write(self.path('local', 'pc_look.txt'), '\n'.join(L) + '\n')
        # The Burrower checklist asks to read five places in the engine source: copied here, never into the repo
        pl = os.path.join(self.cfg['engine'], 'Engine/Plugins/Experimental/ControlRigPhysics/Source/ControlRigPhysics/Private')
        E = []
        for f, a, b, why in (
                (pl + '/RigPhysicsJointExecution.cpp', 60, 300, 'soft limits (step 0.1) and the joint drive setter (0.3)'),
                (pl + '/RigPhysicsExecution.cpp', 165, 575, 'Instantiate From Physics Asset (0.2)')):
            t = read(f).split('\n')
            E += ['', '######## %s:%d-%d  %s' % (f, a, b, why)] + ['%5d %s' % (i + 1, t[i]) for i in range(a - 1, min(b, len(t)))]
        for f, pat, why in (
                (self.cfg['engine'] + '/Engine/Source/Runtime/Engine/Private/PhysicsEngine/BodyInstance.cpp', r'BodyCollision_Disabled|BodyCollisionResponse',
                 'disabled bodies on the mesh (0.4)'),
                (self.cfg['engine'] + '/Engine/Source/Runtime/Engine/Private/PhysicsEngine/PhysAnim.cpp', r'PerformBlendPhysicsBones|IsInstanceSimulatingPhysics',
                 'kinematic bodies on a simulating mesh (0.5)')):
            t = read(f).split('\n')
            E += ['', '######## %s  %s' % (f, why)]
            for i, l in enumerate(t):
                if re.search(pat, l):
                    E += ['%5d %s' % (j + 1, t[j]) for j in range(max(0, i - 4), min(len(t), i + 12))] + ['      ...']
        write(self.path('local', 'engine_reads.txt'), '\n'.join(E) + '\n')
        self.log('looked at the PC: %s' % self.path('local', 'pc_look.txt'))

    # ------------------------------------------------------------------------------------------------ the shared lock
    def take_lock(self):
        end = time.time() + self.cfg['wait_hours'] * 3600
        said = ''
        while True:
            self.check()
            why = ''
            if os.path.isdir(self.lock_dir):
                own = os.path.join(self.lock_dir, 'owner')
                o = read(own).strip()
                try:
                    t = os.path.getmtime(own if os.path.exists(own) else self.lock_dir)
                except OSError:
                    continue
                if o.startswith('pending '):          # only one run works at a time (pid.json), so this is an old one of ours
                    self.unlock_dir('left by an earlier run of this script')
                    continue
                if t < boot_time():
                    self.log('the Unreal lock is from before the PC was started, so nobody holds it any more: %s' % o)
                    self.unlock_dir('from before the PC was started: %s' % o)
                    continue
                why = 'waiting for another Claude thread to finish with Unreal (%s)' % (o or 'no name')
            ue = self.unreal_running()
            if ue:
                main = [p for p, cmd in ue if self.main + '/' in cmd]
                why = why or ('waiting for your Unreal editor to be closed' if main else 'waiting for the Unreal that is running to close (%s)' % ue[0][1][:100])
            if not why:
                try:
                    os.mkdir(self.lock_dir)
                except FileExistsError:
                    continue
                what = 'pending %s all the work that waited for the PC' % utc()
                write(os.path.join(self.lock_dir, 'owner'), what + '\n')
                self.lock_note('pending took all the work that waited for the PC')
                self.have_lock = True
                self.log('took the Unreal lock')
                return
            if why != said:
                self.log(why)
                self.now(why)
                said = why
            if time.time() > end:
                raise Blocked('waited %d hours: %s' % (self.cfg['wait_hours'], why))
            self.sleep(15 * self.cfg['tick'])

    def lock_note(self, text):
        try:
            with open(self.lock_log, 'a', encoding='utf-8') as f:
                f.write('%s %s\n' % (utc(), text))
        except OSError:
            pass

    def unlock_dir(self, why):
        """moves an old lock aside (kept, not deleted)"""
        to = self.path('old_locks', '%s_%d' % (stamp(), time.time() * 1000 % 1000))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        try:
            shutil.move(self.lock_dir, to)
            self.lock_note('pending moved the old lock aside (%s)' % why)
        except OSError as e:
            raise Blocked('the old Unreal lock %s cannot be moved: %s' % (self.lock_dir, e))

    def free_lock(self):
        if not self.have_lock:
            return
        if self.unreal_running(ours=True):
            self.log('the lock is kept: our Unreal still runs')
            return
        if read(os.path.join(self.lock_dir, 'owner')).startswith('pending '):
            shutil.rmtree(self.lock_dir, ignore_errors=True)
            self.lock_note('pending released')
            self.log('released the Unreal lock')
        self.have_lock = False

    def keep_awake(self, on):
        if on and shutil.which('systemd-inhibit') and self.cfg['use_systemd']:
            try:
                self.awake = subprocess.Popen(['systemd-inhibit', '--what=sleep:idle:handle-lid-switch', '--who=run_pending', '--why=Unreal work is running',
                                               '--mode=block', 'sleep', 'infinity'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, start_new_session=True, env=desktop_env(self.cfg))
            except OSError:
                self.awake = None
        elif not on and self.awake:
            self.kill_group(self.awake)
            self.awake = None

    # ------------------------------------------------------------------------------------------------ pull requests
    def find_prs(self, quiet=False):
        """open pull requests of ours into the base branch, in merge order. Never one from a fork or of another author:
        the repo is public and building a pull request runs its code on this PC."""
        c = self.cfg
        first = [int(k) for k in c['known_prs']]
        out, how = [], 'from GitHub'
        try:
            for page in range(1, 6):
                url = '%s/repos/%s/pulls?state=open&base=%s&per_page=100&page=%d' % (c['api'], c['repo'], c['base'], page)
                rq = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'run-pending'})
                with urllib.request.urlopen(rq, timeout=20) as r:
                    data = json.load(r)
                for p in data:
                    h = p.get('head') or {}
                    who = (p.get('user') or {}).get('login', '')
                    if h.get('ref') == c['branch'] or p['number'] in c['skip_prs']:
                        continue
                    if ((h.get('repo') or {}).get('full_name') or '').lower() != c['repo'].lower() or who.lower() != c['author'].lower():
                        if not quiet:
                            self.note('pull request #%d is by %s from %s: not ours, left alone' % (p['number'], who, h.get('label')))
                        continue
                    out.append({'number': p['number'], 'ref': h['ref'], 'sha': h['sha'], 'title': p.get('title', '')})
                if len(data) < 100:
                    break
        except Exception as e:  # noqa: BLE001
            how = 'the known list, GitHub did not answer: %s' % e
            out = [{'number': int(k), 'ref': v, 'sha': None, 'title': v} for k, v in c['known_prs'].items() if int(k) not in c['skip_prs']]
        out.sort(key=lambda p: (first.index(p['number']) if p['number'] in first else 999, p['number']))
        return out, how

    # ------------------------------------------------------------------------------------------------ the work copy
    def build_sh(self):
        return os.path.join(self.cfg['engine'], 'Engine/Build/BatchFiles/Linux/Build.sh')

    def choose_copy(self):
        """takes the best existing work copy, else makes one. Copies with somebody's unfinished work are never used."""
        self.set_phase('Choosing the work copy')
        c = self.cfg
        L = self.copies()
        seen = '; '.join('%s %s' % (os.path.basename(s['path']), s['why']) for s in L) or 'none yet'
        self.log('work copies: ' + seen)
        if L and L[0]['ok']:
            s = L[0]
            self.take_copy(s['path'], {'branch': s['branch'], 'head': self.head('HEAD', s['path'])})
            self.log('working in %s (was on %s %s)' % (self.wc, s['branch'], s['head']))
            self.disk(self.limit_gb('work_gb'), 'the build and the imports')
            return
        new = os.path.join(self.root, os.path.basename((getattr(self.args, 'copy', None) or c['copies'][0]).rstrip('/')))
        if os.path.exists(new):
            raise Blocked('no usable work copy: ' + seen)
        self.disk(self.limit_gb('new_copy_gb'), 'a new work copy (%s)' % seen)
        self.now('making a new work copy (%s)' % new)
        src = next((p for p in [self.main] + [os.path.join(self.root, n) for n in c['copies']] if self.our_repo(p)), None)
        url = self.git_look(src, 'remote', 'get-url', 'origin')[1].strip() if src else c['clone_url']
        tmp = new + '.new'
        shutil.rmtree(tmp, ignore_errors=True)
        # from a copy on this disk git makes hard links to its data: fast, and it takes no space. The other copy's files stay
        # as they are (git may renew the time stamp of a shared data file, nothing else)
        rc, out = self.run(['git', 'clone', '--no-checkout', '--no-tags', src or url, tmp], timeout=7200, env=self.git_env())
        if rc != 0:
            raise Blocked('could not make a new work copy: %s' % out.strip()[-500:])
        self.git('remote', 'set-url', 'origin', url, copy=tmp)
        os.rename(tmp, new)
        self.take_copy(new, None)

    def take_copy(self, path, was):
        if self.st.get('copy') != path:           # everything that is known about the last copy does not hold for this one
            for k in ('localized', 'open_job', 'built', 'unverified', 'warm', 'unpushed', 'editor_pids'):
                self.st.pop(k, None)
            self.st.update(copy=path, copy_was=was, jobs={}, plays={})
        self.wc = path
        self.save()

    def limit_gb(self, key):
        return float(self.cfg[key])

    def disk(self, need, what):
        f = free_gb(self.root)
        if f < need:
            big = self.disk_list()
            write(self.path('local', 'disk.txt'), '\n'.join(big) + '\n')
            raise Blocked('only %.1f GB free on %s and %s needs about %.0f GB. The biggest folders: %s'
                          % (f, self.root, what, need, '; '.join(x.strip() for x in big[:6])))

    def git_dir(self, copy=None):
        p = self.git_look(copy or self.wc, 'rev-parse', '--git-common-dir')[1].strip()
        return os.path.normpath(os.path.join(copy or self.wc, p))

    # .... files this script changes only for the run
    def restore_local(self):
        """puts back the tracked files that were changed only for the run (folder names, build helper)"""
        for rel in (HELPER_H, HELPER_CPP):
            p = os.path.join(self.wc, rel)
            if os.path.exists(p) and self.git_look(self.wc, 'ls-files', '--error-unmatch', rel)[0] != 0:
                os.unlink(p)
        L = self.st.get('localized') or []
        for i in range(0, len(L), 200):
            self.git('checkout', 'HEAD', '--', *L[i:i + 200], ok=None)
        if L:
            self.st['localized'] = []
            self.save()

    def localize(self):
        """the scripts name the work copies of the threads that wrote them: point them at this copy (never committed)"""
        name = os.path.basename(self.wc)
        disk = [(a, b) for a, b in ((DISK + '/UnrealProjects', self.root), (DISK + '/5.8', self.cfg['engine']), (DISK, os.path.dirname(self.root))) if a != b]
        done = []
        for rel in self.git('ls-files', '-z', '--', *SCRIPT_DIRS).split('\0'):
            p = os.path.join(self.wc, rel)
            if not rel or not os.path.isfile(p) or os.path.islink(p) or os.path.getsize(p) > 3 << 20:
                continue
            with open(p, 'rb') as f:
                raw = f.read()
            if b'\0' in raw[:4096]:
                continue
            t = raw.decode('utf-8', 'surrogateescape')
            n = COPY_NAMES.sub(name, t)
            for a, b in disk:
                n = n.replace(a + '/', b + '/')
            if n != t:
                done.append(rel)
                self.st['localized'] = done
                self.save_quiet()
                with open(p, 'wb') as f:
                    f.write(n.encode('utf-8', 'surrogateescape'))
        self.log('%d script files point at %s now (only in the work copy, not committed)' % (len(done), name))
        self.save()

    def save_quiet(self):
        write(self.path('state.json'), json.dumps(self.st, indent=1, sort_keys=True, default=str))

    def seed_saved(self):
        """measurements that need Blender to make again and are not in the repo: copied from the copies that have them"""
        for sub, src in (('Airship', '_AirshipWork'), ('Burrower', '_BurrowerWork')):
            a, b = os.path.join(self.root, src, 'Saved', sub), os.path.join(self.wc, 'Saved', sub)
            os.makedirs(b, exist_ok=True)
            if os.path.isdir(a) and os.path.realpath(a) != os.path.realpath(b):
                for n in os.listdir(a):
                    if n.endswith('.json') and not os.path.exists(os.path.join(b, n)) and os.path.getsize(os.path.join(a, n)) < 50 << 20:
                        shutil.copy2(os.path.join(a, n), os.path.join(b, n))

    # .... merging
    def fetch(self, *refs):
        """fetches branches by name; tries again when the network drops"""
        for i in range(5):
            rc, out = self.git('fetch', '--no-tags', 'origin', *['+refs/heads/%s:refs/remotes/origin/%s' % (r, r) for r in refs],
                               ok=None, timeout=3600, env={'GIT_LFS_SKIP_SMUDGE': '1'})
            if rc == 0:
                return ''
            if "couldn't find remote ref" in out:
                return out.strip()[-300:]
            self.log('git fetch failed (%s), trying again' % out.strip()[-200:])
            self.sleep((5, 15, 45, 90, 0)[i] * self.cfg['tick'])
        return out.strip()[-300:]

    def move_blockers(self, out):
        """git refuses to overwrite files it does not know: they are moved into the run folder, not deleted"""
        m = re.search(r'untracked working tree files would be (?:overwritten|removed) by \w+:\n((?:\t.*\n)+)', out)
        if not m:
            return False
        for rel in [x.strip() for x in m.group(1).split('\n') if x.strip()]:
            self.move_aside(rel, 'moved')
        return True

    def move_aside(self, rel, where):
        a, b = os.path.join(self.wc, rel), self.path(where, self.stamp, rel)
        if os.path.exists(a):
            os.makedirs(os.path.dirname(b), exist_ok=True)
            shutil.move(a, b)
            self.log('moved %s to %s' % (rel, b))

    def merge(self, sha, title):
        """merges one commit; returns '' or why it did not work (then nothing is changed)"""
        if self.is_in(sha):
            return ''
        for _ in range(2):
            rc, out = self.git('merge', '--no-ff', '-m', title + '\n\n' + self.trailers(), sha, ok=None, timeout=1800,
                               env={'GIT_LFS_SKIP_SMUDGE': '1'})
            if rc == 0:
                return ''
            files = self.git('diff', '--name-only', '--diff-filter=U', ok=None)[1].split('\n')
            self.git('merge', '--abort', ok=None)
            if not self.move_blockers(out):
                break
        files = [f for f in files if f.strip()]
        return ('conflicts in ' + ', '.join(files[:6])) if files else out.strip()[-300:]

    def trailers(self):
        """the attribution lines of the commit that added this script, so that the commits made here carry the same ones"""
        if not hasattr(self, '_trail'):
            t = self.git('log', '-1', '--format=%b', 'origin/' + self.cfg['branch'], '--', 'Tools/PCPending', ok=None)[1]
            self._trail = '\n'.join(l for l in t.split('\n') if re.match(r'(Co-Authored-By|Claude-Session): ', l))
        return self._trail

    def prepare(self):
        """work copy on our branch = redo3 + every open pull request that merges"""
        self.set_phase('Merging the pull requests')
        c = self.cfg
        b = c['branch']
        cur = self.git_look(self.wc, 'rev-parse', '--abbrev-ref', 'HEAD')[1].strip()
        self.tidy(cur == b)
        if cur != b and self.head():
            self.git('update-ref', 'refs/pending/before-' + self.stamp, 'HEAD')       # what was checked out stays findable
        if 'lfs' not in self.git('config', 'filter.lfs.clean', ok=None)[1]:       # else git would store whole assets in its history
            self.git('lfs', 'install', '--local')
        self.now('getting the pull requests from GitHub')
        why = self.fetch(c['base'], b)
        if why:
            raise Blocked('cannot get the branches from GitHub: ' + why)
        prs, how = self.find_prs()
        self.log('pull requests %s: %s' % (how, ', '.join('#%s' % p['number'] for p in prs)))
        for p in prs:
            why = self.fetch(p['ref'])
            tip = self.head('refs/remotes/origin/' + p['ref'])
            p['sha'] = tip or p['sha']
            if why or not tip:
                p.update(state='conflict', why='its branch could not be read: ' + why)
        self.trailers()
        # onto our branch: what is on GitHub, plus commits of the last run that did not get pushed
        if cur == b and self.is_in('refs/remotes/origin/' + b, 'HEAD'):
            pass
        elif cur == b:
            why = self.merge(self.head('refs/remotes/origin/' + b), 'Merge the newest %s' % b)
            if why:
                raise Blocked('the branch %s changed on GitHub in a way that does not merge: %s' % (b, why))
        else:
            for _ in range(2):
                rc, out = self.git('checkout', '-B', b, 'refs/remotes/origin/' + b, ok=None, timeout=3600, env={'GIT_LFS_SKIP_SMUDGE': '1'})
                if rc == 0 or not self.move_blockers(out):
                    break
            if rc != 0:
                raise Blocked('cannot switch the work copy to %s: %s' % (b, out.strip()[-400:]))
            self.git('config', 'branch.%s.remote' % b, 'origin')
            self.git('config', 'branch.%s.merge' % b, 'refs/heads/' + b)
        why = self.merge(self.head('refs/remotes/origin/' + c['base']), 'Merge %s' % c['base'])
        if why:
            raise Blocked('%s does not merge into %s: %s' % (c['base'], b, why))
        # a set of pull requests that did not compile last time does not get better by building it again
        key = hashlib.sha1(json.dumps([self.head('refs/remotes/origin/' + c['base']), [p['sha'] for p in prs],
                                       self.git_look(self.wc, 'rev-parse', '-q', '--verify', 'HEAD:Tools/PCPending/fixups')[1].strip()]).encode()).hexdigest()
        if (self.st.get('bad') or {}).get('key') != key:
            self.st['bad'] = {'key': key, 'prs': {}}
        for p in prs:
            if str(p['number']) in self.st['bad']['prs']:
                p.update(state='dropped', why=self.st['bad']['prs'][str(p['number'])])
                self.problem('pull request #%s is still left out: %s' % (p['number'], p['why']))
        self.st['prs'] = prs
        self.st['before_prs'] = self.st['unverified'] = self.head()        # until the build works, nothing after this is pushed
        self.merge_prs()

    def tidy(self, on_branch):
        """what a run that was cut off (power, kill) left in the work copy"""
        lk = os.path.join(self.git_look(self.wc, 'rev-parse', '--absolute-git-dir')[1].strip(), 'index.lock')
        if os.path.exists(lk) and (on_branch or os.path.getmtime(lk) < boot_time()):
            os.replace(lk, self.path('logs', 'index.lock.' + self.stamp))
        self.restore_local()
        self.undo(self.st.get('open_job'), 'left by the last run')
        back = self.st.get('unverified')
        if on_branch and back and self.head(back):
            self.git('merge', '--abort', ok=None)
            self.git('reset', '-q', '--hard', back, env={'GIT_LFS_SKIP_SMUDGE': '1'})
            self.st['unverified'] = ''
            self.save()

    def merge_prs(self):
        for p in self.st['prs']:
            if p.get('state') in ('conflict', 'dropped'):
                continue
            self.now('merging pull request #%s' % p['number'])
            why = self.merge(p['sha'], 'Merge pull request #%s (%s)' % (p['number'], p['title']))
            p['state'], p['why'] = ('conflict', why) if why else ('in', '')
            if why:
                self.problem('pull request #%s does not merge with the others and is left out: %s' % (p['number'], why))
                continue
            self.fixups(p)
        self.save()

    def fixups(self, p):
        """small patches for a pull request that wait in Tools/PCPending/fixups (named pr<number>-*.patch)"""
        d = os.path.join(self.wc, 'Tools/PCPending/fixups')
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not re.match(r'pr%s-.*\.patch$' % p['number'], n):
                continue
            f = os.path.join(d, n)
            if self.git('apply', '--reverse', '--check', f, ok=None)[0] == 0:
                continue                                    # already in
            for way in (['--index'], ['--3way']):       # the second one also works when other pull requests changed the lines around it
                rc, out = self.git('apply', *way + [f], ok=None)
                if rc == 0:
                    break
                self.git('reset', '-q', '--hard', 'HEAD', env={'GIT_LFS_SKIP_SMUDGE': '1'})
            if rc == 0:
                self.commit([], 'Fix pull request #%s for the build: %s' % (p['number'], n), staged=True)
                self.log('applied ' + n)
            else:
                self.note('the fix %s does not apply any more: %s' % (n, out.strip()[-200:]))

    def commit(self, paths, msg, staged=False):
        """commits only these paths; returns the new commit or None when nothing changed"""
        if paths:
            self.git('add', '--', *paths, timeout=1800)
        if self.git('diff', '--cached', '--quiet', ok=None)[0] == 0:
            return None
        self.git('commit', '--no-verify', '-q', '-m', msg + '\n\n' + self.trailers(), timeout=1800)
        return self.head()

    def push(self):
        """pushes our branch; a refused push is merged and tried again, never forced"""
        if getattr(self.args, 'no_push', False):
            return
        b, waits = self.cfg['branch'], (4, 15, 45, 120, 0)
        for i, w in enumerate(waits):
            self.now('pushing to GitHub')
            hook = self.git_look(self.wc, 'rev-parse', '--git-path', 'hooks/pre-push')[1].strip()
            if 'lfs' not in read(os.path.join(self.wc, hook)):       # without git-lfs's own hook the big files would stay behind
                self.git('lfs', 'push', 'origin', 'HEAD', ok=None, timeout=7200)
            rc, out = self.git('push', 'origin', 'HEAD:refs/heads/' + b, ok=None, timeout=7200)
            if rc == 0:
                self.st['unpushed'] = False
                self.log('pushed %s' % (self.head() or '')[:10])
                self.save()
                return
            if 'non-fast-forward' in out or 'fetch first' in out:
                if self.fetch(b) == '':
                    why = self.merge(self.head('refs/remotes/origin/' + b), 'Merge the newest %s' % b)
                    if why:
                        break
                    continue
            self.log('push failed (%s)' % out.strip()[-300:])
            if re.search(r'Authentication failed|could not read Username|Permission to|403', out):
                break
            self.sleep(w * self.cfg['tick'], soft=False)
        if not self.st.get('unpushed'):
            self.problem('the commits are in %s but could not be pushed to GitHub: %s' % (self.wc, out.strip()[-300:]))
        self.st['unpushed'] = True
        self.save()

    # .... big files
    def lfs_rows(self):
        """[(id, '*' = there or '-' = only the pointer, path, GB)] of the big files, as git lfs lists them"""
        rc, out = self.git('lfs', 'ls-files', '--long', '--size', ok=None, timeout=900)
        if rc != 0:
            raise Blocked('git lfs does not work in %s: %s' % (self.wc, out.strip()[-300:]))
        unit = {'B': 1e-9, 'KB': 1e-6, 'MB': 1e-3, 'GB': 1.0}
        return [(a, b, c, float(n) * unit[u]) for a, b, c, n, u in re.findall(r'^([0-9a-f]{64}) ([*-]) (.*) \(([\d.]+) (B|KB|MB|GB)\)$', out, re.M)]

    def pointers(self):
        """looks into the files themselves: (the ones that are still only pointers, how many files there are)"""
        out, n = [], 0
        for top in ('Content', 'SourceArt'):
            for dp, _, fn in os.walk(os.path.join(self.wc, top)):
                for f in fn:
                    p = os.path.join(dp, f)
                    n += 1
                    try:
                        if os.path.getsize(p) < 1024:
                            with open(p, 'rb') as h:
                                if h.read(len(LFS_HEAD)) == LFS_HEAD:
                                    out.append(os.path.relpath(p, self.wc))
                    except OSError:
                        pass
        return out, n

    def fill_lfs(self):
        """real files in place of LFS pointers. Objects another copy on this disk has are hard-linked: no download, no space."""
        self.set_phase('Getting the big files')
        rows, (left, n) = self.lfs_rows(), self.pointers()
        todo = [r for r in rows if r[1] == '-']
        self.log('%d big files, %d to fill in' % (len(rows), max(len(todo), len(left))))
        if not todo and not left:
            return
        mine = os.path.join(self.git_dir(), 'lfs/objects')
        others = [os.path.join(self.git_dir(p), 'lfs/objects') for p in
                  [self.main] + [os.path.join(self.root, x) for x in self.cfg['copies']] if p != self.wc and self.our_repo(p)]
        linked, gb, dl = 0, 0.0, 0.0
        for oid, _, rel, size in todo:
            gb += size
            to = os.path.join(mine, oid[:2], oid[2:4], oid)
            if os.path.exists(to):
                continue
            src = next((p for p in (os.path.join(o, oid[:2], oid[2:4], oid) for o in others) if os.path.exists(p)), None)
            if not src:
                dl += size
                continue
            os.makedirs(os.path.dirname(to), exist_ok=True)
            try:
                os.link(src, to)
            except OSError:
                shutil.copyfile(src, to)
            linked += 1
        self.log('%.1f GB to write, %d objects linked from the other copies, %.2f GB to download' % (gb, linked, dl))
        self.disk(gb + dl + self.limit_gb('work_gb'), 'writing the big files and the build')
        self.now('filling in %d big files (%.1f GB, %.2f GB of it a download)' % (max(len(todo), len(left)), gb, dl))
        for w in (10, 60, 0):
            rc, out = self.git('lfs', 'pull', ok=None, timeout=4 * 3600)
            left, n = self.pointers()
            if not left:
                return
            self.log('git lfs pull: exit %d, %d files still missing: %s' % (rc, len(left), out.strip()[-300:]))
            self.sleep(w * self.cfg['tick'])
        self.problem('%d big files could not be downloaded, for example %s' % (len(left), ', '.join(left[:3])))
        if len(left) > 0.2 * n:
            raise Blocked('most big files are missing, GitHub does not hand them out: ' + out.strip()[-300:])

    # .... building
    def write_helper(self):
        """a small editor-only function: Python cannot set a component's Parent Socket in a Blueprint. Never committed."""
        write(os.path.join(self.wc, HELPER_H), HELPER_H_TEXT)
        write(os.path.join(self.wc, HELPER_CPP), HELPER_CPP_TEXT)
        ex = os.path.join(self.git_dir(), 'info/exclude')
        t = read(ex)
        if HELPER_H not in t:
            write(ex, t.rstrip('\n') + '\n# made and removed by Tools/PCPending/run_pending.py\n/%s\n/%s\n' % (HELPER_H, HELPER_CPP))

    def build_once(self, n):
        self.disk(self.cfg['min_free_gb'], 'the build')
        log = self.path('logs', 'build_%s_%d.log' % (self.stamp, n))
        self.now('building the editor (try %d)' % n)
        t = time.time()
        rc, out = self.run([self.build_sh(), self.cfg['project'] + 'Editor', 'Linux', 'Development',
                            '-Project=%s/%s.uproject' % (self.wc, self.cfg['project']), '-MaxParallelActions=%d' % self.cfg['build_jobs'],
                            '-NoHotReload', '-WaitMutex'], cwd=self.wc, timeout=3 * 3600, log=log, env=desktop_env(self.cfg))
        self.log('build %d: exit %d after %s' % (n, rc, dur(time.time() - t)))
        return rc, out, self.build_errors(out) if rc else []

    def build_errors(self, out):
        """[(file in the project or '', line, text)]"""
        E, seen = [], set()
        for l in out.split('\n'):
            m = (re.search(r'((?:/|\.\./)[^\s:()]+\.(?:h|cpp|inl|cs))[:(](\d+)(?::\d+)?\)?: (?:fatal )?[Ee]rror:? (.*)', l)
                 or re.search(r'()()((?:ld\.lld|clang\S*): error: .*)', l) or re.search(r'()()(ERROR: .*)', l))
            if m:
                f = m.group(1)
                if f.startswith('..'):
                    f = os.path.normpath(os.path.join(self.cfg['engine'], 'Engine/Source', f))
                f = os.path.relpath(f, self.wc) if f.startswith(self.wc + '/') else f
                k = (f, m.group(2), m.group(3)[:200])
                if k not in seen:
                    seen.add(k)
                    E.append([f, int(m.group(2) or 0), m.group(3).strip()[:400]])
            m = re.search(r'>>> (?:referenced|defined) (?:by|in|at) ([^\s:()]+\.(?:h|cpp))(?::(\d+))?', l)
            if m and E:
                f = os.path.basename(m.group(1))
                rc, o = self.git_look(self.wc, 'ls-files', '--', '*/' + f)
                if o.strip():
                    E.append([o.strip().split('\n')[0], int(m.group(2) or 0), 'needed by the error above'])
        return E

    def blame(self, errors):
        """the pull requests in the build whose lines (else files) the errors are in, as {number: [texts]}"""
        prs = [p for p in self.st['prs'] if p.get('state') == 'in']
        base = 'refs/remotes/origin/' + self.cfg['base']
        out = {}
        for f, line, text in errors:
            if not f or f.startswith('/') or f in (HELPER_H, HELPER_CPP):
                continue
            hit = []
            if line:
                rc, o = self.git_look(self.wc, 'blame', '--porcelain', '-L', '%d,%d' % (line, line), 'HEAD', '--', f)
                sha = o.split(' ')[0].strip() if rc == 0 else ''
                if sha and not self.is_in(sha, base):
                    hit = [p for p in prs if self.is_in(sha, p['sha'])]
            if not hit:
                hit = [p for p in prs if self.git_look(self.wc, 'diff', '--quiet', '%s...%s' % (base, p['sha']), '--', f)[0] == 1]
            for p in hit[:1] if line else hit:
                out.setdefault(p['number'], []).append('%s:%d: %s' % (f, line, text))
        return out

    def build(self):
        """builds; a pull request that does not compile is left out and the rest is built again"""
        self.set_phase('Building the editor')
        self.write_helper()
        key = self.build_key()
        if self.st.get('built') == key and os.path.exists(os.path.join(self.wc, 'Binaries/Linux/libUnrealEditor-%s.so' % self.cfg['project'])):
            self.log('already built, nothing changed since')
            return
        self.st['built'] = ''
        for n in range(1, 8):
            rc, out, err = self.build_once(n)
            if rc == 0:
                self.st['built'] = self.build_key()
                self.save()
                return
            for f, line, text in err[:12]:
                self.log('  %s:%s: %s' % (f, line, text))
            if not err and n == 1:
                self.log('the build failed without an error in the code, trying once more: ' + out.strip()[-400:])
                continue
            if self.exists(HELPER_CPP) and any('PendingEditorHelper' in e[0] + e[2] for e in err):
                self.note('the build helper does not compile (%s): the foot jets get no socket, that part stays for hands' % err[0][2])
                for rel in (HELPER_H, HELPER_CPP):
                    os.unlink(os.path.join(self.wc, rel))
                self.st['no_helper'] = True
                continue
            bad = self.blame(err)
            if not bad:          # not to be pinned on one: keep only those without code
                base = 'refs/remotes/origin/' + self.cfg['base']
                txt = '; '.join('%s:%s %s' % tuple(e) for e in err[:3]) or out.strip()[-300:]
                bad = {p['number']: [txt] for p in self.st['prs'] if p.get('state') == 'in'
                       and self.git_look(self.wc, 'diff', '--quiet', '%s...%s' % (base, p['sha']), '--', 'Source', 'Plugins')[0] == 1}
            if not bad:
                raise Blocked('%s itself does not build: %s' % (self.cfg['base'], '; '.join('%s:%s %s' % tuple(e) for e in err[:3]) or out.strip()[-500:]))
            self.drop(bad)
        raise Blocked('the editor does not build, see %s' % self.path('logs'))

    def drop(self, bad):
        """takes pull requests out again: back to the commit before the merges (nothing of them is pushed yet), then the rest"""
        for p in self.st['prs']:
            if p['number'] in bad:
                p['state'], p['why'] = 'dropped', 'does not compile: ' + ' | '.join(bad[p['number']][:4])
                self.st['bad']['prs'][str(p['number'])] = p['why']
                self.problem('pull request #%s does not compile and is left out: %s' % (p['number'], ' | '.join(bad[p['number']][:4])))
        if any(self.is_in(p['sha'], self.st['before_prs']) for p in self.st['prs'] if p.get('state') == 'dropped'):
            raise Blocked('the build broke in a pull request that is already on %s from an earlier run: %s'
                          % (self.cfg['branch'], json.dumps(bad)[:600]))
        self.git('reset', '-q', '--hard', self.st['before_prs'], env={'GIT_LFS_SKIP_SMUDGE': '1'})
        self.merge_prs()

    def build_key(self):
        """changes when anything that is compiled changes"""
        t = ' '.join(self.git_look(self.wc, 'rev-parse', '-q', '--verify', 'HEAD:' + d)[1].strip()
                     for d in ('Source', 'Plugins', 'Config', self.cfg['project'] + '.uproject'))
        return hashlib.sha1((t + str(self.exists(HELPER_CPP))).encode()).hexdigest()

    # ------------------------------------------------------------------------------------------------ the editor
    MAP0 = '/Engine/Maps/Templates/Template_Default'

    def play_mode(self, listen):
        """how Play starts (1 player alone, or a listen server with a client). Only possible while the editor is closed."""
        ini = os.path.join(self.wc, 'Saved/Config/LinuxEditor/EditorPerProjectUserSettings.ini')
        sec = '[/Script/UnrealEd.LevelEditorPlaySettings]'
        want = {'PlayNetMode': 'PIE_ListenServer' if listen else 'PIE_Standalone', 'PlayNumberOfClients': '2' if listen else '1',
                'RunUnderOneProcess': 'True'}
        try:
            with open(ini, 'rb') as f:
                raw = f.read()
        except OSError:
            raw = b''
        enc = 'utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8'
        lines = raw.decode(enc, 'surrogateescape' if enc == 'utf-8' else 'strict').replace('\r\n', '\n').split('\n')
        if sec not in [l.strip() for l in lines]:
            lines = [l for l in lines] + ['', sec, '']
        i = [l.strip() for l in lines].index(sec) + 1
        end = next((k for k in range(i, len(lines)) if lines[k].strip().startswith('[')), len(lines))
        body = [l for l in lines[i:end] if l.split('=')[0].strip() not in want]
        new = '\n'.join(lines[:i] + ['%s=%s' % kv for kv in want.items()] + body + lines[end:])
        os.makedirs(os.path.dirname(ini), exist_ok=True)
        with open(ini, 'wb') as f:
            f.write(new.encode(enc, 'surrogateescape' if enc == 'utf-8' else 'strict'))

    def wait_quiet(self):
        """before an editor starts: nobody else's Unreal runs and enough memory is free"""
        end, said = time.time() + self.cfg['wait_hours'] * 3600, ''
        while True:
            self.check(soft=False)
            other = self.unreal_running(ours=False)
            why = ''
            if other:
                why = 'waiting for the other Unreal to close (%s)' % other[0][1][:120]
            elif ram_gb() < self.cfg['min_ram_gb']:
                why = 'waiting for free memory: %.1f GB of %.1f GB. Closing the browser or other big programs helps' % (ram_gb(), self.cfg['min_ram_gb'])
            if not why:
                return
            if why.split(':')[0] != said:
                said = why.split(':')[0]
                self.log(why)
            self.now(why)
            if time.time() > end:
                raise Blocked('waited %d hours: %s' % (self.cfg['wait_hours'], why))
            self.sleep(10 * self.cfg['tick'])

    def crashes(self):
        try:
            return set(os.listdir(os.path.join(self.wc, 'Saved/Crashes')))
        except OSError:
            return set()

    def editor_open(self, map_='', listen=False):
        self.disk(self.cfg['min_free_gb'], 'the next editor session')
        self.wait_quiet()
        self.close_leftover()
        self.play_mode(listen)
        inbox = os.path.join(self.wc, 'Saved/ClaudeInbox')
        os.makedirs(inbox, exist_ok=True)
        for n in os.listdir(inbox):              # a request that was left behind would run in the new editor
            if n.endswith('.py'):
                os.replace(os.path.join(inbox, n), os.path.join(inbox, n + '.stale'))
        restore = os.path.join(self.wc, 'Saved/Autosaves/PackageRestoreData.json')
        if os.path.exists(restore):              # after a crash this opens a "Restore Packages" window that blocks everything
            os.replace(restore, restore + '.' + stamp())
        self.st['n_ed'] = self.st.get('n_ed', 0) + 1
        self.crash0 = self.crashes()
        bindir = os.path.join(self.cfg['engine'], 'Engine/Binaries/Linux')
        args = ['./UnrealEditor', '%s/%s.uproject' % (self.wc, self.cfg['project']), map_ or self.MAP0, '-norelativemousemode',
                '-ExecCmds=py %s/Docs/Airship/scripts/harness/pt_boot.py' % self.wc]
        cap = ['systemd-run', '--user', '--scope', '--collect', '--quiet', '--unit=pending-ue-%d-%d' % (os.getpid(), self.st['n_ed']),
               '-p', 'MemoryHigh=' + self.cfg['mem_high'], '-p', 'MemoryMax=' + self.cfg['mem_max'], '-p', 'MemorySwapMax=0']
        ways = ([cap + args] if self.cfg['use_systemd'] and shutil.which('systemd-run') else []) + [args]
        self.now('starting the editor (%s%s)' % ((map_ or self.MAP0).rsplit('/', 1)[1], ', listen server' if listen else ''))
        t = time.time()
        for n, a in enumerate(ways):
            with open(self.path('logs', 'editor_stdout.log'), 'ab') as f:
                self.ed = subprocess.Popen(a, cwd=bindir, env=desktop_env(self.cfg), stdin=subprocess.DEVNULL, stdout=f,
                                           stderr=subprocess.STDOUT, start_new_session=True)
            self.children[self.ed.pid] = self.ed
            for _ in range(100):
                if self.unreal_running(ours=True) or self.ed.poll() is not None:
                    break
                time.sleep(0.1)
            if self.unreal_running(ours=True) or n == len(ways) - 1:
                break
            self.log('systemd-run did not start the editor (exit %s), starting it without the memory cap' % self.ed.poll())
        self.st['editor_pids'] = [p for p, _ in self.unreal_running(ours=True)]
        self.save()
        first = not self.st.get('warm')
        try:
            out = self.ask("print('alive')", 3600 if first else 1500)
        except StepFailed as e:
            raise EditorGone('the editor did not start: %s' % e)
        if 'alive' not in out:
            raise EditorGone('the editor answered: ' + out[:200])
        self.now('waiting for the editor to finish compiling shaders')
        done = self.shaders(5400 if first else 1800, self.cfg['idle_s'])         # the first start of a new build compiles for long
        self.st['warm'] = True
        self.log('editor ready after %s%s' % (dur(time.time() - t), '' if done else ' (still compiling shaders)'))

    def shaders(self, limit, ticks):
        """waits until no shader compiler ran for this many looks; False when they still run at the end"""
        end, quiet = time.time() + self.limit(limit), 0
        while time.time() < end and quiet < ticks:
            self.check(soft=False)
            self.ed_ok()
            quiet = 0 if procs(('ShaderCompileWorker',)) else quiet + 1
            time.sleep(self.cfg['tick'])
        return quiet >= ticks

    def ed_ok(self):
        for n in sorted(self.crashes() - self.crash0):
            d = os.path.join(self.wc, 'Saved/Crashes', n, 'CrashContext.runtime-xml')
            end = time.time() + 10
            while not os.path.exists(d) and time.time() < end:
                time.sleep(0.2)
            x = read(d)
            if re.search(r'<IsEnsure>(1|true)|<CrashType>Ensure', x):        # an alarm the editor survives
                self.crash0.add(n)
                m = re.search(r'<ErrorMessage>([^<]*)', x)
                self.log('the engine raised an alarm: %s' % (m.group(1).strip()[:300] if m else n))
                continue
            raise EditorGone('the editor crashed (%s)' % n)
        if not self.unreal_running(ours=True) and self.ed.poll() is not None:
            raise EditorGone('the editor closed by itself (exit code %s)' % self.ed.poll())

    def ask(self, code, timeout=60, quiet=False):
        """runs Python in the open editor and returns what it printed"""
        self.n_ask = getattr(self, 'n_ask', 0) + 1
        end_mark = '<<PENDING_END %d>>' % self.n_ask
        name = 'pend_%05d' % self.n_ask
        src = ('try:\n    exec(compile(%r, %r, "exec"), globals())\n'
               'except BaseException:\n    import traceback as _pend_tb\n    print(_pend_tb.format_exc())\n'
               'print(%r)\n' % (code, name, end_mark))
        inbox = os.path.join(self.wc, 'Saved/ClaudeInbox')
        base = os.path.join(inbox, name)
        for x in ('.out', '.py.taken'):
            if os.path.exists(base + x):
                os.unlink(base + x)
        with open(base + '.tmp', 'w', encoding='utf-8') as f:
            f.write(src)
        os.replace(base + '.tmp', base + '.py')
        end = time.time() + self.limit(timeout)
        while True:
            out = read(base + '.out', None)
            if out is not None and end_mark in out:
                return out.split(end_mark)[0]
            try:
                self.ed_ok()
                if not quiet:
                    self.check(soft=False)
                if time.time() > end:
                    raise StepFailed('no answer from the editor within %s' % dur(self.limit(timeout)))
            except Exception:
                if os.path.exists(base + '.py'):
                    os.unlink(base + '.py')
                raise
            time.sleep(self.cfg['poll'])

    def editor_close(self):
        """closes the editor; nothing is saved here. Never raises."""
        try:
            if self.unreal_running(ours=True):
                self.now('closing the editor')
                try:
                    out = self.ask(QUIT, 60, quiet=True)
                    d = re.search(r'dirty (.*)', out)
                    if d and d.group(1) != '[] []':
                        self.log('not saved when the editor closed: ' + d.group(1)[:300])
                except StepFailed as e:
                    self.log('the editor did not answer the quit request: %s' % e)
                self.end_ours(180)
            ulog = os.path.join(self.wc, 'Saved/Logs/%s.log' % self.cfg['project'])
            if os.path.exists(ulog):
                with open(ulog, 'rb') as a, gzip.open(self.path('logs', 'editor_%s_%02d.log.gz' % (self.stamp, self.st.get('n_ed', 0))), 'wb') as b:
                    shutil.copyfileobj(a, b)
        except Exception as e:  # noqa: BLE001
            self.log('closing the editor: %r' % e)
        self.children.pop(getattr(getattr(self, 'ed', None), 'pid', None), None)
        self.st['editor_pids'] = []
        self.save()

    def end_ours(self, wait):
        """waits for the editor of the work copy to end; ends it by its process id when it hangs"""
        for sig, w in ((None, wait), (signal.SIGTERM, 20), (signal.SIGKILL, 10)):
            left = self.unreal_running(ours=True)
            if sig and left:
                self.log('the editor hangs, sending %s to %s' % (sig.name, [p for p, _ in left]))
                for p, _ in left:
                    try:
                        os.kill(p, sig)
                    except OSError:
                        pass
            end = time.time() + self.limit(w)
            while time.time() < end and self.unreal_running(ours=True):
                time.sleep(self.cfg['poll'])

    def close_leftover(self):
        """an editor of the work copy that an earlier run (which died) has left open"""
        ours = self.unreal_running(ours=True)
        if not ours:
            return
        if not set(p for p, _ in ours) & set(self.st.get('editor_pids') or []):
            raise Blocked('an Unreal editor is open in the work copy that this script did not start: close it first (%s)' % ours[0][1][:160])
        self.log('closing the editor that the last run left open')
        self.end_ours(5)

    @contextlib.contextmanager
    def editor(self, map_='', listen=False):
        try:
            self.editor_open(map_, listen)
            yield
        finally:
            self.editor_close()

    def ulog(self, start=0):
        """the editor's own log from a position on; returns (text, new position)"""
        p = os.path.join(self.wc, 'Saved/Logs/%s.log' % self.cfg['project'])
        try:
            with open(p, 'rb') as f:
                f.seek(start)
                raw = f.read()
        except OSError:
            return '', start
        return raw.decode('utf-8', 'replace'), start + len(raw)

    # ------------------------------------------------------------------------------------------------ steps of a job
    @staticmethod
    def judge(out, need=()):
        """what went wrong in the output of an editor script; '' = nothing"""
        bad = [l.strip() for l in out.split('\n') if re.match(r'\s*(FAIL\b|RESULT:\s*FAIL)', l)]
        if 'Traceback (most recent call last)' in out:
            tail = [l for l in out.split('Traceback (most recent call last)')[-1].split('\n') if l.strip() and not l.startswith(' ')]
            bad.append('Python error: ' + (tail[1] if len(tail) > 1 else tail[0] if tail else '?'))
        bad += ['"%s" is missing in the output' % n for n in need if n not in out]
        return ' | '.join(b[:300] for b in bad[:6]) + (' | and %d more' % (len(bad) - 6) if len(bad) > 6 else '')

    def step(self, title, script=None, code=None, sets=None, timeout=600, gate=True, need=()):
        """runs one of the repo's editor scripts (or code of this file) in the open editor and judges its PASS/FAIL lines"""
        self.check(soft=False)
        self.now(title)
        t = time.time()
        pre = ''.join('%s = %r\n' % kv for kv in (sets or {}).items())
        if script:
            p = os.path.join(self.wc, script)
            code = 'exec(compile(open(%r, encoding="utf-8").read(), %r, "exec"), globals())\n' % (p, p)
        out = self.ask(pre + code, timeout * 2)
        bad = self.judge(out, need)
        self.keep(title, out)
        n = len(re.findall(r'^\s*PASS\b', out, re.M))
        self.log('%s: %s (%d PASS, %s)' % (title, 'FAILED: ' + bad if bad else 'ok', n, dur(time.time() - t)))
        if bad and gate:
            raise StepFailed('%s: %s' % (title, bad))
        if bad:
            self.cur.setdefault('hints', []).append('%s: %s' % (title, bad))
        return out

    def logged(self, title, code, timeout, words, need=()):
        """a step whose script reports in the editor's log: those lines go into the report folder, its errors into the status"""
        pos = self.ulog()[1]
        try:
            self.step(title, code=code, timeout=timeout, need=need)
        except StepFailed as e:
            time.sleep(2 * self.cfg['tick'])              # the editor writes its log a moment later
            why = re.findall(r'LogPython: Error: (.*)', self.ulog(pos)[0])
            raise type(e)('%s%s' % (e, ' (%s)' % ' | '.join(w.strip()[:300] for w in why[:3]) if why else ''))
        finally:
            self.keep(title + ': log', '\n'.join(l for l in self.ulog(pos)[0].split('\n') if any(w in l for w in words)))

    def keep(self, title, text, ext='txt'):
        """puts an output into the report folder"""
        self.n_keep = getattr(self, 'n_keep', 0) + 1
        n = '%02d_%s.%s' % (self.n_keep, re.sub(r'[^A-Za-z0-9]+', '_', title).strip('_').lower()[:60], ext)
        write(os.path.join(self.rep, 'steps', n), text if len(text) < 400000 else text[:200000] + '\n[...]\n' + text[-200000:])
        return n

    # ------------------------------------------------------------------------------------------------ jobs: all or nothing
    def changed(self):
        """[(status, path)] of what git sees changed in the work copy, without the files changed only for the run"""
        local = set(self.st.get('localized') or [])
        rc, out = self.git_look(self.wc, 'status', '--porcelain=v1', '-z', '--untracked-files=all', timeout=1200)
        if rc != 0:
            raise RuntimeError('git status: exit %d: %s' % (rc, out[-300:]))
        return [x for x in parse_status(out) if x[1] not in local]

    def undo(self, job, why):
        """back to the last commit: what the job changed is moved into the run folder, nothing is lost"""
        if not job:
            return
        allow, before = tuple(job.get('allow') or ()), set(job.get('untracked') or ())
        n = 0
        for s, rel in self.changed():
            if s == '??' and (rel in before or not rel.startswith(allow)):
                continue
            a, b = os.path.join(self.wc, rel), self.path('failed', '%s_%s' % (self.stamp, job['key']), rel)
            if os.path.exists(a):
                os.makedirs(os.path.dirname(b), exist_ok=True)
                if s == '??':
                    shutil.move(a, b)
                else:
                    shutil.copy2(a, b)
            if s != '??':
                self.git('reset', '-q', 'HEAD', '--', rel, ok=None)
                self.git('checkout', 'HEAD', '--', rel, ok=None)
            n += 1
        self.st['open_job'] = None
        self.save()
        if n:
            self.log('undone %s (%s): %d files put back, their changed versions are in %s' % (job['key'], why, n, self.path('failed')))

    def job(self, key, title, fn, marker, allow, inputs, msg, after=None, follow=False):
        """runs one editor job. All its checks pass: commit and push. One fails: everything it changed is put back.
        after: only when that other job is done; follow: and again each time that one ran again"""
        J = self.st['jobs'].setdefault(key, {})
        J.update(title=title, order=JOB_ORDER.index(key))
        only = getattr(self.args, 'only', None)
        if only and key not in only:
            return False
        if not self.exists(marker):
            J.update(status='skipped', note='its pull request is not in the build')
            return False
        first = self.st['jobs'].get(after) or {}
        if after and first.get('status') != 'done':
            if J.get('status') != 'done':
                J.update(status='skipped', note='it builds on "%s", which is not done' % first.get('title', after))
            return False
        sig = hashlib.sha1((' '.join(self.git_look(self.wc, 'rev-parse', '-q', '--verify', 'HEAD:' + p)[1].strip() for p in inputs)
                            + ' %s' % (first.get('at') if follow else '')).encode()).hexdigest()
        if J.get('status') == 'done' and J.get('sig') == sig and key not in (getattr(self.args, 'redo', None) or []):
            self.log('%s: already done' % title)
            return False
        self.set_phase(title)
        self.cur = J
        for tries in (1, 2):
            J.update(status='running', note='', hints=[])
            self.st['open_job'] = {'key': key, 'allow': list(allow),
                                   'untracked': [r for s, r in self.changed() if s == '??' and r.startswith(tuple(allow))]}
            self.save()
            t = time.time()
            try:
                fn()
                done = self.finish_job(key, title, allow, msg)
                J.update(status='done', sig=sig, note=done, took=int(time.time() - t), at='%.2f' % time.time())
                self.save()
                return True
            except Stopped:
                J.update(status='stopped', note='')
                self.undo(self.st['open_job'], 'stopped')
                raise
            except Blocked:
                J.update(status='waiting')
                self.undo(self.st['open_job'], 'blocked')
                raise
            except EditorGone as e:
                self.undo(self.st['open_job'], 'the editor was gone')
                J.update(status='failed', note='%s' % e)
                if tries == 1:
                    self.log('%s: %s. Trying the whole job once more' % (title, e))
                    continue
            except Skip as e:
                self.undo(self.st['open_job'], 'skipped')
                J.update(status='skipped', note='%s' % e)
                self.note('%s: %s' % (title, e))
                return False
            except StepFailed as e:
                self.undo(self.st['open_job'], 'a check failed')
                J.update(status='failed', note='%s' % e)
                if key in RETRY and tries == 1:
                    self.log('%s: %s. Trying the whole job once more' % (title, e))
                    continue
            break
        self.problem('%s failed and was undone: %s' % (title, J['note']))
        return False

    def finish_job(self, key, title, allow, msg):
        """commits exactly the files the job may change"""
        mine, odd = [], []
        before = set(self.st['open_job']['untracked'])
        for s, rel in self.changed():
            if rel.startswith(tuple(allow)):
                if s != '??' or rel not in before:
                    mine.append(rel)
            elif s != '??':
                odd.append(rel)
        for rel in odd:                 # for example a config file the editor writes when it starts
            b = self.path('failed', '%s_%s_other' % (self.stamp, key), rel)
            if os.path.exists(os.path.join(self.wc, rel)):
                os.makedirs(os.path.dirname(b), exist_ok=True)
                shutil.copy2(os.path.join(self.wc, rel), b)
            self.git('checkout', 'HEAD', '--', rel, ok=None)
        if odd:
            self.log('the editor also changed %s: put back, not committed' % ', '.join(odd[:6]))
        for i in range(0, len(mine), 100):
            self.git('add', '-A', '--', *mine[i:i + 100], timeout=1800)
        sha = self.commit([], msg, staged=True)
        self.st['open_job'] = None
        self.save()
        if not sha:
            return 'all checks pass, no file changed'
        both = sorted(set(mine) & set(self.st.get('main_changed') or []))
        if both:
            self.note('%s: you have your own uncommitted version of %d of the changed files in %s; look at them before you take the new ones (list: %s)'
                      % (title, len(both), self.cfg['main_copy'], self.path('local', 'overlap.txt')))
            write(self.path('local', 'overlap.txt'), read(self.path('local', 'overlap.txt')) + title + '\n' + '\n'.join('  ' + b for b in both) + '\n')
        self.push()
        return '%d files changed, commit %s' % (len(mine), sha[:10])

    # .... the Burrower's hose bodies (pull request 26)
    def job_burrower(self):
        U, dump = 'Docs/Burrower/scripts/', 'Docs/Airship/scripts/ue/as_15a_rig_physics_dump.py'
        rig = {'AS15A_RIG': '/Game/Assets/Enemies/Burrower/CR_Burrower', 'AS15A_PREFIX': 'burrower_', 'AS15A_EXPECTED': []}
        sav = os.path.join(self.wc, 'Saved/Burrower')
        yard, kept = os.path.join(sav, 'bw04b_hose_motion_rig.json'), self.path('local', 'bw04b_hose_motion_rig.json')
        os.makedirs(sav, exist_ok=True)
        stub = os.path.join(self.wc, 'Intermediate/PythonStub/unreal.py')
        lint = U + 'tools/stub_lint.py'
        if os.path.exists(stub) and self.exists(lint):
            rc, out = self.run([sys.executable, '-B', lint] + [U + n for n in ('bw_03_physics_asset.py', 'bw_04_control_rig.py', 'bw_04b_cr_check.py',
                                                                             'bw_03b_sim_test.py')], cwd=self.wc, timeout=300)
            self.keep('Burrower scripts against the engine', 'exit %d\n%s' % (rc, out))
        # the hoses of the old rig are the yardstick for the new one. A probed rig must not be saved, so: an extra session
        with self.editor():
            self.step('Burrower, old rig: how the hoses move', U + 'bw_04b_cr_check.py', gate=False)
            if self.exists(dump):
                self.step('Burrower, old rig: physics settings', dump, sets=dict(rig, AS15A_TAG='before'), timeout=300, gate=False)
        J = self.cur
        J['hints'] = [h for h in J.get('hints', []) if 'old rig' not in h]        # the old rig is expected to miss the new parts
        if os.path.exists(yard) and not os.path.exists(kept):
            os.makedirs(os.path.dirname(kept), exist_ok=True)
            shutil.copy2(yard, kept)
        elif os.path.exists(kept):
            shutil.copy2(kept, yard)
        with self.editor():
            self.step('Burrower: hose bodies in PA_Burrower', U + 'bw_03_physics_asset.py', timeout=300, need=('PA_Burrower built',))
            for t in (1, 2):
                sim = os.path.join(sav, 'pa_sim.json')
                if os.path.exists(sim):
                    os.unlink(sim)
                self.step('Burrower: drop test', U + 'bw_03b_sim_test.py', timeout=120, gate=False)
                d, end = {}, time.time() + self.limit(900)
                while time.time() < end and d.get('status') not in ('done', 'error'):
                    self.check(soft=False)
                    self.ed_ok()
                    time.sleep(self.cfg['tick'])
                    d = read_json(sim, {})
                out = self.step('Burrower: drop test result', U + 'bw_03c_sim_result.py', timeout=60, gate=d.get('status') == 'done')
                if d.get('status') == 'done':
                    break
            else:
                self.note('the Burrower drop test gave no result twice (%s); the physics asset was checked by its numbers only' % (self.judge(out) or d.get('status')))
            self.step('Burrower: CR_Burrower from the physics asset', U + 'bw_04_control_rig.py', need=('RESULT:',))
            self.step('Burrower: hoses move like before', U + 'bw_04b_cr_check.py', need=('RESULT:',))
            if self.exists(dump):
                self.step('Burrower, new rig: physics settings', dump, sets=dict(rig, AS15A_TAG='after'), timeout=300, gate=False)

    # .... the ship's second round of plates and pipes (pull request 32)
    def job_airship_look(self):
        U = 'Docs/Airship/scripts/ue/'
        with self.editor():
            # textures report 32x32 for about a minute after the editor starts, and the script checks their size
            self.step('Ship: loading the old textures', code=WARM_TEXTURES, timeout=300, gate=False)
            self.sleep(75 * self.cfg['tick'], soft=False)
            self.step('Ship: textures and material', U + 'as_90_r3_textures_material.py', need=('RESULT:',))
            self.step('Ship: SK_Airship with its LODs', U + 'as_91_r3_reimport.py', timeout=1200, need=('RESULT:',))
            self.step('Ship: hull detail and BP_AirshipPawn', U + 'as_91b_r3_hull_detail.py', timeout=900, need=('RESULT:',))

    # .... the ship's physics bodies (pull request 27)
    def part_bounds(self):
        """the sizes of the ship's parts, which three of the scripts read: a measurement of the rig file that is not in the repo"""
        f, tool = os.path.join(self.wc, 'Saved/Airship/part_bounds.json'), 'Docs/Airship/scripts/ue/as_09_part_bounds_blender.py'
        if (read_json(f) or {}).get('bones'):
            return
        exe = next((x for x in (shutil.which(os.path.expanduser(b)) for b in self.cfg['blender']) if x), None)
        if not exe or not os.path.exists(self.cfg['airship_blend']):
            raise StepFailed('the sizes of the ship parts (Saved/Airship/part_bounds.json) are in no work copy, and %s to measure them again'
                             % ('there is no Blender' if not exe else '%s is not there' % self.cfg['airship_blend']))
        self.now('measuring the ship parts in Blender')
        rc, out = self.run([exe, '--factory-startup', '-b', self.cfg['airship_blend'], '--python', tool], cwd=self.wc, timeout=900, env=desktop_env(self.cfg))
        self.keep('Ship: sizes of the parts from Blender', 'exit %d\n%s' % (rc, out[-20000:]))
        if not (read_json(f) or {}).get('bones'):
            raise StepFailed('Blender did not measure the ship parts (exit %d): %s' % (rc, out.strip()[-300:]))
        self.log('measured the ship parts again in Blender')

    def job_airship_rig(self):
        U = 'Docs/Airship/scripts/ue/'
        self.part_bounds()
        with self.editor():
            self.step('Ship, old rig: physics settings', U + 'as_15a_rig_physics_dump.py', sets={'AS15A_TAG': 'before'}, timeout=300, gate=False)
        with self.editor():
            self.step('Ship: bodies and joints in PA_Airship', U + 'as_15_pa_rig_bodies.py', need=('RESULT:',))
            self.step('Ship: CR_Airship from the physics asset', U + 'as_12_control_rig.py', timeout=900, need=('RESULT:',))
            self.step('Ship, new rig: physics settings', U + 'as_15a_rig_physics_dump.py', sets={'AS15A_TAG': 'after'}, timeout=300, need=('RESULT:',))
            self.step('Ship: the rig moves right', U + 'as_13_cr_eval.py', timeout=900, need=('RESULT:',))

    # .... comic look of the ship and of the enemies (pull request 30)
    def job_airship_ink(self):
        with self.editor():
            self.logged('Ship: comic look', SHIP_INK, 2400, ('AirshipInk', 'LogPython: Error', 'LogMaterial: '), ('RESULT: PASS',))

    def job_ink(self):
        with self.editor():
            self.logged('Enemies: comic look on the sentinels and the Burrower', ENEMY_INK, 2400, ('EnemyInk', 'LogPython: Error', 'LogMaterial: '), ('RESULT: PASS',))
            self.step('Enemies: 23 points per tentacle', code=TENTACLES, timeout=120)

    # .... the mech's jetpacks (pull request 32)
    def job_jetpack(self):
        with self.editor():
            self.logged('Jetpacks: meshes, textures, materials, foot sockets', JETPACK_IMPORT, 1200, ('Jetpack', 'M_MasterMech', 'LogPython: '))

    def job_jetpack_bp(self):
        rel = 'Content/Level/MechChar/BP_MyCharMech.uasset'
        a = os.path.join(self.main, rel)
        if os.path.exists(a):
            head = self.git_look(self.wc, 'show', 'HEAD:' + rel)[1]
            m = re.search(r'oid sha256:([0-9a-f]{64})', head)
            if m and sha256(a) != m.group(1):
                raise Skip('you have your own changes in BP_MyCharMech in %s, so I did not touch it: the packs are imported, hanging them '
                                 'on the mech is left for the version you want to keep' % self.cfg['main_copy'])
        with self.editor():
            self.step('Jetpacks: on BP_MyCharMech', code=JETPACK_BP, timeout=600, need=('RESULT: PASS',))

    def jobs(self):
        E, S, L = 'Content/Assets/Enemies/', 'Content/Assets/MyShip/Drivable/', 'Content/Level/MechChar/'
        self.job('burrower', 'Burrower hoses from the physics asset (#26)', self.job_burrower, 'Docs/Burrower/HOSES_FROM_PA_PC_CHECKS.md',
                 [E + 'Burrower/'], ['Docs/Burrower/scripts'], 'Burrower: hose bodies and joints in PA_Burrower, CR_Burrower imports them')
        self.job('airship_look', 'Airship: second round of plates and pipes (#32)', self.job_airship_look, 'SourceArt/Airship/i2/README.md',
                 [S], ['SourceArt/Airship/i2', 'SourceArt/Airship/textures', 'Docs/Airship/scripts/ue/as_91_r3_reimport.py',
                       'Docs/Airship/scripts/ue/as_91b_r3_hull_detail.py', 'Docs/Airship/scripts/ue/as_90_r3_textures_material.py'],
                 'Airship: import the second round of plates, pipes and rivets')
        self.job('airship_rig', 'Airship bodies from the physics asset (#27)', self.job_airship_rig, 'Docs/Airship/RIG_PHYSICS_ASSET.md',
                 [S], ['Docs/Airship/scripts/ue/as_12_control_rig.py', 'Docs/Airship/scripts/ue/as_15_pa_rig_bodies.py',
                       'Docs/Airship/scripts/ue/as_rig_bodies.py', 'Docs/Airship/scripts/ue/as_15a_rig_physics_dump.py'],
                 'Airship: rig bodies and joints in PA_Airship, CR_Airship imports them')
        self.job('airship_ink', 'Comic look for the airship (#30)', self.job_airship_ink, 'SourceArt/AirshipInk/ue_airship_ink.py',
                 [S], ['SourceArt/AirshipInk', 'SourceArt/EnemyInk/ue_ink.py'], 'Airship: comic look, yellow and rust painted like the mech',
                 after='airship_look', follow=True)          # the ship import puts the old materials back on
        self.job('ink', 'Comic look for the sentinels and the Burrower (#30)', self.job_ink, 'SourceArt/EnemyInk/ue_enemy_ink.py',
                 [E + 'EnemyInk/', E + 'Burrower/', 'Content/MechSentinel/'], ['SourceArt/EnemyInk', 'SourceArt/MechSentinel', 'SourceArt/Burrower'],
                 'Enemies: high-poly sentinel and comic look for the sentinels and the Burrower')
        self.job('jetpack', 'Jetpack meshes and foot sockets (#32)', self.job_jetpack, 'SourceArt/MechJetpack/ue_import_mech_jetpack.py',
                 [L + 'JetPack/', 'Content/Assets/Characters/Mech/'], ['SourceArt/MechJetpack'], 'Mech: import the back and foot jetpacks')
        self.job('jetpack_bp', 'Jetpacks on BP_MyCharMech (#32)', self.job_jetpack_bp, 'SourceArt/MechJetpack/ue_import_mech_jetpack.py',
                 [L + 'BP_MyCharMech.uasset'], ['SourceArt/MechJetpack'], 'BP_MyCharMech: new back pack and the two foot jets', after='jetpack')
        if self.exists('Docs/Airship/scripts/ue/as_93_r3_verify.py') and 'done' in [self.st['jobs'].get(k, {}).get('status') for k in ('airship_look', 'airship_rig')]:
            self.verify_airship()

    def verify_airship(self):
        """the ship thread's own read-only check of everything; compares with the last commit, so it runs after the jobs"""
        P = self.st['plays'].setdefault('verify_airship', {})
        P.update(title='Airship: check of every asset', order=0)
        sig = ' '.join(self.git_look(self.wc, 'rev-parse', 'HEAD:' + p)[1].strip() for p in ('Content/Assets/MyShip', 'Docs/Airship/scripts/ue'))
        if P.get('status') in ('passed', 'has fails') and P.get('sig') == sig:
            return
        self.set_phase('Checking every airship asset')
        self.cur = P
        P.update(status='running', note='', hints=[])
        try:
            for t in (1, 2):
                with self.editor():
                    self.step('Ship: loading the textures', code=WARM_TEXTURES, timeout=300, gate=False)
                    self.sleep(90 * self.cfg['tick'], soft=False)
                    out = self.step('Ship: check of every asset', 'Docs/Airship/scripts/ue/as_93_r3_verify.py', gate=False)
                bad = self.judge(out)
                if not bad:
                    break
            P.update(status='has fails' if bad else 'passed', note=bad or '%d checks pass' % len(re.findall(r'^PASS', out, re.M)), sig=sig)
        except StepFailed as e:
            P.update(status='no result', note=str(e))
        except Stopped:
            P.update(status='stopped')
            raise
        finally:
            self.save()

    # ------------------------------------------------------------------------------------------------ play-tests
    def plays(self):
        """the automated play-tests that exist in the repo, one editor session each. They change nothing in the project."""
        if getattr(self.args, 'no_play', False):
            return
        for i, p in enumerate(PLAYS):
            P = self.st['plays'].setdefault(p['key'], {})
            P.update(title=p['title'], order=i + 1)
        self.save()
        for p in PLAYS:
            P = self.st['plays'][p['key']]
            only, redo = getattr(self.args, 'only', None), getattr(self.args, 'redo', None) or []
            if only and p['key'] not in only:
                continue
            if p.get('arm') and not self.exists(p['arm']):
                P.update(status='skipped', note='its script is not in the build')
                continue
            sig = hashlib.sha1((self.build_key() + self.git_look(self.wc, 'rev-parse', 'HEAD:Content')[1]).encode()).hexdigest()
            if P.get('status') in ('passed', 'has fails') and P.get('sig') == sig and p['key'] not in redo:
                continue
            self.set_phase('Play-test: ' + p['title'])
            self.cur = P
            t = time.time()
            for tries in (1, 2):
                P.update(status='running', note='', hints=[])
                self.save()
                try:
                    with self.editor(p['map'], p.get('listen', False)):
                        status, note = getattr(self, p['fn'])(p) if p.get('fn') else self.play(p)
                    P.update(status=status, note=note, sig=sig, took=int(time.time() - t))
                except Stopped:
                    P.update(status='stopped', note='')
                    self.save()
                    raise
                except EditorGone as e:
                    P.update(status='crashed', note='%s' % e)
                    if tries == 1:
                        self.log('%s: %s. Trying once more' % (p['title'], e))
                        continue
                except StepFailed as e:
                    P.update(status='no result', note='%s' % e)
                break
            self.log('%s: %s %s' % (p['title'], P['status'], P['note'][:600]))
            self.save()

    def play(self, p):
        """starts one of the repo's play-tests, waits for its own end and reads its result file"""
        res = os.path.join(self.wc, p['result'])
        if os.path.exists(res):
            os.replace(res, res + '.before')
        os.makedirs(os.path.dirname(res), exist_ok=True)
        loop = None
        if p.get('grab') and self.exists(p['grab'][0]) and shutil.which('xwininfo') and shutil.which('import'):
            # copies the game window for each picture the test asks for; ends by itself when the editor is gone
            loop = subprocess.Popen(['bash', os.path.join(self.wc, p['grab'][0])] + [os.path.join(self.wc, x) for x in p['grab'][1:]],
                                    env=desktop_env(self.cfg), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    start_new_session=True)
            self.children[loop.pid] = loop
        try:
            self.step(p['title'] + ': start', p['arm'], sets=p.get('sets'), timeout=180, need=p.get('armed', ()))
            end, last, miss = time.time() + self.limit(p['minutes'] * 60), '', 0
            done = False
            try:
                while time.time() < end and not done:
                    self.sleep(self.cfg['play_poll'])
                    if p.get('status'):
                        try:
                            last = self.ask(self.source(p['status']), 240)
                            miss = 0
                        except EditorGone:
                            raise
                        except StepFailed:
                            miss += 1
                            if miss > 4:
                                raise
                        done = p['done'] in last.split('\n')[0]
                        line = last.strip().split('\n')[0][:200] if last.strip() else ''
                    else:
                        self.ed_ok()
                        d = read_json(res, {})
                        done = bool(d.get('done'))
                        line = 'phase %s, game time %s s' % (d.get('phase'), d.get('game_t'))
                    self.now('%s: %s' % (p['title'], line))
            finally:
                if not done:
                    try:
                        out = self.ask(''.join('%s = %r\n' % kv for kv in p.get('stop_sets', {}).items()) + self.source(p['stop']), 180, quiet=True)
                        self.keep(p['title'] + ': stopped', out)
                        time.sleep(min(15, 15 * self.cfg['tick']))      # the test puts its settings back and ends play
                    except StepFailed:
                        pass
            if done:
                self.sleep(8 * self.cfg['tick'], soft=False)
            self.keep(p['title'] + ': last status', last or json.dumps(read_json(res, {}).get('checks', {}), indent=1, default=str)[:200000])
        finally:
            if loop:
                self.kill_group(loop)
                self.children.pop(loop.pid, None)
        status, note = self.read_result(p, res)
        return (status, note) if done else ('has fails' if status == 'has fails' else 'not finished', 'stopped after %d min; %s' % (p['minutes'], note))

    def source(self, rel):
        p = os.path.join(self.wc, rel)
        return 'exec(compile(open(%r, encoding="utf-8").read(), %r, "exec"), globals())\n' % (p, p)

    def read_result(self, p, res):
        d = read_json(res)
        if os.path.exists(res):
            os.makedirs(self.path('results'), exist_ok=True)
            shutil.copy2(res, self.path('results', '%s_%s.json' % (self.stamp, p['key'])))
        if p.get('report'):
            rc, out = self.run([sys.executable, '-B', os.path.join(self.wc, p['report'][0])] + [x.replace('<wc>', self.wc) for x in p['report'][1:]],
                               cwd=self.wc, timeout=300)
            self.keep(p['title'] + ': report', out)
            if p['report_ok']:
                bad = [l.strip() for l in out.split('\n') if re.search(r'\bFAIL\b', l) and 'SOME FAIL' not in l]
                return ('passed', 'all checks pass') if p['report_ok'] in out else ('has fails', ' | '.join(b[:250] for b in bad[:6]) or out.strip()[-300:])
        if not d:
            return 'no result', 'it wrote no result file'
        C = d.get('checks') or d.get('final') or {}
        st = dict((k, (v.get('status') if isinstance(v, dict) else v)) for k, v in C.items())
        base = {}
        if p.get('baseline'):
            b = read_json(os.path.join(self.wc, p['baseline']), {}).get('checks') or {}
            base = dict((k, (v.get('status') if isinstance(v, dict) else v)) for k, v in b.items())
        n = dict((s, sum(1 for x in st.values() if x == s)) for s in sorted(set(str(x) for x in st.values())))
        bad = [k for k, s in st.items() if s in ('FAIL', 'ERROR')]
        txt = ', '.join('%d %s' % (v, k) for k, v in n.items()) or 'no checks in the result'
        if bad:
            why = []
            for k in bad[:8]:
                v = C[k]
                s = str(v.get('summary') or v.get('detail') or v.get('msg') or '') if isinstance(v, dict) else ''
                why.append('%s%s%s' % (k, ' (passed before)' if base.get(k) == 'PASS' else ' (failed before too)' if base.get(k) == 'FAIL' else '',
                                       ': ' + s[:220] if s else ''))
            txt += '. Failing: ' + ' | '.join(why)
        self.keep(p['title'] + ': checks', '\n'.join('%s %s: %s' % (s, k, str(C[k].get('summary', ''))[:600] if isinstance(C[k], dict) else '')
                                                    for k, s in st.items()))
        return ('has fails' if bad else 'passed' if st else 'no result'), txt

    def play_smoke(self, p):
        """our own short round through the parts no other test covers: Blueprints compile, caves, networking, no errors"""
        good, bad, info = [], [], []

        def put(ok, t):
            (good if ok else bad).append(t)
        self.step('Blueprints of our C++ classes', code=BP_LIST, timeout=300)
        end = time.time() + self.limit(900)
        nbp = 0
        while time.time() < end:
            out = self.ask(BP_LOAD, 300)
            nbp += len(re.findall(r'^PASS:', out, re.M))
            for l in re.findall(r'^FAIL: (.*)', out, re.M):
                put(False, l)
            if 'LEFT 0' in out or 'Traceback' in out:
                break
            self.now('loading Blueprints (%d so far)' % nbp)
        put(nbp > 0, '%d Blueprints of our classes load and compile' % nbp)
        pos = self.ulog()[1]
        self.ask(PLAY_BEGIN, 300)
        end, st = time.time() + self.limit(600), {}
        while time.time() < end:
            self.sleep(3 * self.cfg['tick'], soft=False)
            st = self.asked_json(PLAY_STATE)
            if len(st.get('worlds', [])) == 2 and all(w['pawn'] for w in st['worlds']):
                break
        put(len(st.get('worlds', [])) == 2 and all(w['pawn'] for w in st['worlds']), 'host and client both have a mech (%s)' % json.dumps(st)[:300])
        self.ask(PLAY_CMD % 'mech.Swarm.NetBudgetLog 1', 120)
        cave = {}
        for i in range(12):
            cave = self.asked_json(PLAY_CAVE)
            if cave.get('cave') or cave.get('error'):
                break
            self.sleep(6 * self.cfg['tick'], soft=False)
        if self.exists('Source/Aura/Public/Actors/MyHexCaveSegment.h'):
            put(bool(cave.get('cave')), 'a cave comes after %s segments' % cave.get('segments'))
            if cave.get('cave'):
                same = {}
                for i in range(20):
                    self.sleep(4 * self.cfg['tick'], soft=False)
                    same = self.asked_json(PLAY_CAVE_COUNT)
                    w = same.get('worlds') or []
                    if len(w) == 2 and w[0]['counts'] and w[0]['counts'] == w[1]['counts'] and min(w[0]['counts'][0].values()) > 0:
                        break
                w = same.get('worlds') or []
                put(len(w) == 2 and bool(w[0]['counts']) and w[0]['counts'] == w[1]['counts'], 'host and client have the same cave tiles (%s)' % json.dumps(w)[:300])
        self.ask(PLAY_CMD % 'Aura.Airship.Spawn', 120)
        self.sleep(60 * self.cfg['tick'], soft=False)
        st = self.asked_json(PLAY_STATE)
        put(len(st.get('worlds', [])) == 2, 'still playing after a minute')
        self.ask(PLAY_END, 120)
        self.sleep(10 * self.cfg['tick'], soft=False)
        log = self.ulog(pos)[0]
        kb = [float(x) for x in re.findall(r'sent ([\d.]+) KB/s', log)]
        if kb:
            info.append('swarm network use: %.1f KB/s on average, %.1f at most' % (sum(kb) / len(kb), max(kb)))
        ens = re.findall(r'(Ensure condition failed[^\n]{0,200}|Fatal error[^\n]{0,200})', log)
        put(not ens, 'no engine alarms in the log' + (': ' + ens[0] if ens else ''))
        errs = {}
        for l in log.split('\n'):
            m = re.match(r'\[[^\]]*\]\[[^\]]*\](Log\w+: Error: .*)', l) or re.match(r'\[[^\]]*\]\[[^\]]*\](LogScript: Warning: .*)', l)
            if m:
                k = re.sub(r'\d+', '#', m.group(1))[:240]
                errs[k] = errs.get(k, 0) + 1
        self.keep('Smoke test errors in the log', '\n'.join('%5d x %s' % (n, k) for k, n in sorted(errs.items(), key=lambda x: -x[1])[:60]) or 'none')
        if errs:
            info.append('%d different error lines in the log' % len(errs))
        self.keep('Smoke test', '\n'.join(['PASS: ' + g for g in good] + ['FAIL: ' + b for b in bad] + ['INFO: ' + x for x in info]))
        txt = '%d of %d checks pass' % (len(good), len(good) + len(bad)) + (''.join('; ' + x for x in info))
        return ('has fails' if bad else 'passed'), txt + ('. Failing: ' + ' | '.join(b[:250] for b in bad[:6]) if bad else '')

    def asked_json(self, code):
        out = self.ask(code, 240)
        m = re.search(r'^JSON (.*)$', out, re.M)
        return json.loads(m.group(1)) if m else {'error': out.strip()[-300:]}

    def play_photos(self, p):
        """pictures of the new looks in the light of StartupMap, for which they are made. The map is never saved."""
        to = self.path('photos', self.stamp)
        os.makedirs(to, exist_ok=True)
        got, bad = [], []
        for name, sets in PHOTOS:
            self.check()
            self.now('taking a picture: ' + name)
            out = self.ask('PH = %r\n' % dict(sets, name=name, out=to) + PHOTO_SET, 600)
            if self.judge(out):
                bad.append('%s: %s' % (name, self.judge(out)))
                continue
            self.shaders(900, 4)                                    # a material that is drawn for the first time compiles first
            self.sleep(12 * self.cfg['tick'], soft=False)           # textures stream in, exposure settles
            out = self.ask(PHOTO_TAKE, 300)
            if self.judge(out):
                bad.append('%s: %s' % (name, self.judge(out)))
            else:
                got.append(name)
        self.keep('Photos', '\n'.join(['taken: ' + g for g in got] + ['not taken: ' + b for b in bad]))
        self.st['photos'] = to
        return ('passed' if got else 'no result'), '%d pictures in %s%s' % (len(got), to, '; not taken: ' + ' | '.join(b[:160] for b in bad) if bad else '')

    # ------------------------------------------------------------------------------------------------ the report
    def report(self, how, text):
        J, P = self.st['jobs'], self.st['plays']
        L = ['# PC run %s' % time.strftime('%Y-%m-%d %H:%M', time.localtime(self.started)), '',
             '%s after %s. %s' % (how, dur(time.time() - self.started), text), '',
             'Everything below was done in the work copy `%s`, on branch `%s`. `%s` was only read.' % (os.path.basename(self.wc or '-'), self.cfg['branch'], self.cfg['main_copy']),
             '', '## Pull requests in the build', '', '| Pull request | In the build | |', '|---|---|---|']
        for p in self.st.get('prs') or []:
            L.append('| #%s %s | %s | %s |' % (p['number'], p['title'].replace('|', '/'), {'in': 'yes'}.get(p.get('state'), 'no'), (p.get('why') or '').replace('|', '/')[:500]))
        for title, d in (('Editor jobs', J), ('Play-tests and checks', P)):
            if d:
                L += ['', '## ' + title, '', '| | Result | |', '|---|---|---|']
                for k in sorted(d, key=lambda k: d[k].get('order', 99)):
                    L.append('| %s | %s | %s |' % (d[k].get('title', k), d[k].get('status', 'not run'), (d[k].get('note') or '').replace('|', '/').replace('\n', ' ')[:900]))
                for k in d:
                    for h in d[k].get('hints') or []:
                        L.append('* %s, not a stopper: %s' % (d[k].get('title', k), h.replace('\n', ' ')[:500]))
        for title, k in (('Problems', 'problems'), ('Notes', 'notes')):
            if self.st.get(k):
                L += ['', '## ' + title, ''] + ['* ' + x.replace('\n', ' ')[:900] for x in self.st[k]]
        prs = dict((str(p['number']), p.get('state')) for p in self.st.get('prs') or [])
        hands = [(k + ('' if k in prs else ' (not open any more; this counts if it was merged)'), v) for k, v in HANDS.items() if prs.get(k, 'in') == 'in'] if prs else []
        if hands:
            L += ['', '## Left for eyes and hands', '', 'No script can judge these. Open `%s/%s.uproject`: it is built with everything above.' % (self.wc, self.cfg['project']), '']
            for n, items in hands:
                L += ['**#%s**' % n, ''] + ['* ' + x for x in items] + ['']
        L += ['', 'The outputs of all steps are in `steps/`. Logs, pictures and the look at the PC stay on the PC in `%s`.' % self.dir, '']
        write(os.path.join(self.rep, 'REPORT.md'), '\n'.join(L))
        self.st['report'] = os.path.join(self.rep, 'REPORT.md')

    def push_report(self):
        """the report goes to our branch too, so that it can be read without the PC"""
        if not self.wc or self.head() is None or self.git_look(self.wc, 'rev-parse', '--abbrev-ref', 'HEAD')[1].strip() != self.cfg['branch']:
            return
        if self.st.get('unverified'):
            return                      # merges that never built are not pushed
        rel = 'Docs/PCPending/runs/' + self.stamp
        shutil.copytree(self.rep, os.path.join(self.wc, rel), dirs_exist_ok=True)
        if self.commit([rel], 'PC run %s: report' % self.stamp) or self.st.get('unpushed'):
            self.push()

    # ------------------------------------------------------------------------------------------------ from start to end
    def go(self):
        for k in ('finished', 'problems', 'notes'):
            self.st.pop(k, None)
        for d in (self.st['jobs'], self.st['plays']):
            for j in d.values():
                if j.get('status') in ('running', 'waiting'):
                    j['status'] = 'stopped'
        os.makedirs(self.path('logs'), exist_ok=True)
        try:
            os.unlink(self.path('STOP'))
        except OSError:
            pass
        threading.Thread(target=self.beat, daemon=True).start()
        how, text = 'Failed', ''
        try:
            self.set_phase('Looking at the PC')
            if self.moved:
                self.note(self.moved)
            missing = [t for t in ('git', 'git-lfs') if not shutil.which(t)]
            if missing or not os.path.exists(self.build_sh()):
                raise Blocked('missing on this PC: %s' % ', '.join(missing or [self.build_sh()]))
            if self.st.get('copy') and os.path.isdir(self.st['copy']):
                self.wc = self.st['copy']
                self.close_leftover()
                self.wc = None
            self.take_lock()
            self.keep_awake(True)
            self.recon()
            self.choose_copy()
            self.prepare()
            self.fill_lfs()
            self.build()
            self.fill_lfs()
            self.st['unverified'] = ''
            self.save()
            self.push()
            self.localize()
            self.seed_saved()
            self.jobs()
            self.plays()
            how, text = 'Finished', self.summary()
        except Stopped:
            how, text = 'Stopped', 'Start it again to go on from here.'
        except Blocked as e:
            how, text = 'Blocked', 'It needs a person: %s' % e
        except Exception as e:  # noqa: BLE001
            how, text = 'Failed', '%s: %s' % (type(e).__name__, e)
            self.log(traceback.format_exc())
        self.end(how, text)
        return {'Finished': 0, 'Stopped': 3, 'Blocked': 4}.get(how, 1)

    def summary(self):
        J, P = self.st['jobs'], self.st['plays']
        n = lambda d, *s: sum(1 for j in d.values() if j.get('status') in s)  # noqa: E731
        prs = self.st.get('prs') or []
        out = [p for p in prs if p.get('state') != 'in']
        t = '%d of %d pull requests are in the build, %d of %d editor jobs are done, %d of %d play-tests pass.' % (
            len(prs) - len(out), len(prs), n(J, 'done'), len(J), n(P, 'passed'), len(P))
        if out:
            t += ' Left out: %s.' % ', '.join('#%s' % p['number'] for p in out)
        return t

    def end(self, how, text):
        """whatever happened: close our editor, write the report, put the work copy in order, release the lock"""
        self.stop_flag = None
        self.phase = 'Finishing'
        self.log('%s: %s' % (how.upper(), text))
        try:
            os.unlink(self.path('STOP'))
        except OSError:
            pass
        for what, fn in (('editor', lambda: self.editor_close() if self.wc and set(p for p, _ in self.unreal_running(ours=True)) & set(self.st.get('editor_pids') or []) else None),
                         ('play mode', lambda: self.play_mode(False) if self.wc and self.exists('Saved/Config') and not self.unreal_running(ours=True) else None),
                         ('open job', lambda: self.undo(self.st.get('open_job'), 'the run ended') if self.wc and self.st.get('open_job') else None),
                         ('local changes', lambda: self.restore_local() if self.wc and self.st.get('copy') == self.wc else None),
                         ('report', lambda: self.report(how, text)),
                         ('report to GitHub', self.push_report),
                         ('lock', self.free_lock), ('keep awake', lambda: self.keep_awake(False))):
            try:
                fn()
            except BaseException as e:  # noqa: BLE001
                self.log('at the end, %s: %r' % (what, e))
        self.st['finished'] = {'result': how, 'text': text, 'utc': utc(), 'local': time.strftime('%H:%M'), 'took': int(time.time() - self.started)}
        self.save()
        self.log('done. Report: %s' % self.st.get('report'))


# ---------------------------------------------------------------------------------------------------- command line
def pid_info(run):
    d = read_json(run.path('pid.json'), {})
    if d and alive(d['pid']) and d.get('ticks') == start_ticks(d['pid']):
        return d
    return None


def start_ticks(pid):
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def cmd_start(run, a, argv):
    if pid_info(run):
        print('It is running already.\n')
        print(read(run.path('status.txt')))
        return 0
    os.makedirs(run.path('logs'), exist_ok=True)
    me = os.path.abspath(__file__)
    args = [sys.executable, '-B', me, '--run'] + [x for x in argv if x not in ('--start', '--plain')]
    env = desktop_env(run.cfg)
    keep = ('PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'DISPLAY', 'XAUTHORITY', 'SSH_AUTH_SOCK', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS')
    out = open(run.path('logs', 'output.log'), 'ab')
    before = (read_json(run.path('pid.json')) or {}).get('pid')
    how = ''
    if run.cfg['use_systemd'] and shutil.which('systemd-run') and not a.plain:
        # a service of its own: it goes on when the program that started it ends, and a killed compiler does not end it
        r = subprocess.run(['systemd-run', '--user', '--collect', '--quiet', '--unit=pending-run-' + stamp(), '-p', 'OOMPolicy=continue',
                            '-p', 'StandardOutput=append:' + run.path('logs', 'output.log'), '-p', 'StandardError=append:' + run.path('logs', 'output.log'),
                            '--working-directory=' + run.dir] + ['--setenv=%s=%s' % (k, env[k]) for k in keep if env.get(k)] + args,
                           env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        how = 'as a user service' if r.returncode == 0 else ''
    if not how:
        subprocess.Popen(args, env=env, cwd=run.dir, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
        how = 'in the background'
    end = time.time() + 15
    while time.time() < end:
        d = pid_info(run)
        if d and d['pid'] != before:
            print('Started %s (process %d). Status: python3 %s --status' % (how, d['pid'], me))
            return 0
        if (read_json(run.path('state.json')) or {}).get('finished', {}).get('utc', '') > utc(end - 16):
            break
        time.sleep(0.2)
    print('It did not stay running. The end of its output:\n' + read(run.path('logs', 'output.log'))[-1500:])
    print(read(run.path('status.txt')))
    return 1


def cmd_status(run, a):
    p = pid_info(run)
    st = read_json(run.path('state.json'), {})
    if a.json:
        print(json.dumps({'running': bool(p), 'heartbeat': read_json(run.path('heartbeat.json')), 'state': st}, indent=1))
        return 0
    if not st and not p:
        print('Nothing has run yet.')
        return 0
    if not p and not st.get('finished'):
        print('NOT RUNNING: the last run ended without finishing (the PC was switched off, or the run was killed). '
              'Start it again to go on from there. Its last status:\n')
    h = read_json(run.path('heartbeat.json'), {})
    if p and h and time.time() - h.get('t', 0) > 120:
        print('It has given no sign of life for %s.\n' % dur(time.time() - h['t']))
    print(read(run.path('status.txt')))
    print('Last lines of the log:')
    print('\n'.join('  ' + l[:300] for l in read(run.log_path).strip().split('\n')[-8:]))
    return 0


def cmd_stop(run, how):
    if not pid_info(run):
        print('It is not running.')
        return 0
    write(run.path('STOP'), how + '\n')
    print('It stops now, a job in progress is undone.' if how == 'now' else 'It stops when the job that is running is finished. A play-test stops at once.')
    return 0


def cmd_check(run):
    L, bad = run.look(quick=True)
    p = pid_info(run)
    if p:
        L.insert(0, 'A run is going on (process %d).' % p['pid'])
    print('\n'.join(L))
    print()
    print('CAN START' if not bad else 'CANNOT START:\n' + '\n'.join('  - ' + b for b in bad))
    if any('GB free' in b for b in bad):
        print('What takes the space:\n' + '\n'.join(run.disk_list(timeout=15, total=40)))
    return 0 if not bad else 4


def main(argv):
    ap = argparse.ArgumentParser(description='Does all the Unreal work that waits for the desktop PC. See README.md.')
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--start', action='store_true', help='start in the background (or go on after a stop)')
    g.add_argument('--status', action='store_true', help='where it is')
    g.add_argument('--stop', action='store_true', help='stop after the job that is running')
    g.add_argument('--stop-now', action='store_true', help='stop at once; the job in progress is undone')
    g.add_argument('--check', action='store_true', help='look if it can start; changes nothing')
    g.add_argument('--run', action='store_true', help='run in this window')
    ap.add_argument('--json', action='store_true', help='with --status: everything, for programs')
    ap.add_argument('--no-push', action='store_true', help='commit in the work copy only')
    ap.add_argument('--no-play', action='store_true', help='without the play-tests')
    ap.add_argument('--only', action='append', metavar='JOB', help='only this job or play-test (can be given more than once): %s'
                    % ', '.join(JOB_ORDER + [p['key'] for p in PLAYS]))
    ap.add_argument('--redo', action='append', metavar='JOB', help='run this one again even if it is done')
    ap.add_argument('--copy', help='use this work copy (a folder in the projects folder)')
    ap.add_argument('--config', help='a json file whose values replace those in CFG')
    ap.add_argument('--plain', action='store_true', help='with --start: without systemd')
    a = ap.parse_args(argv)
    cfg = dict(CFG)
    if a.config:
        cfg.update(read_json(a.config) or sys.exit('cannot read ' + a.config))
    run = Run(cfg, a)
    if (a.start or a.run) and not has_projects(cfg):      # the disk is not there: say so, and make no folders where it belongs
        return cmd_check(run)
    if a.start:
        return cmd_start(run, a, argv)
    if a.status:
        return cmd_status(run, a)
    if a.stop or a.stop_now:
        return cmd_stop(run, 'now' if a.stop_now else 'soft')
    if a.check:
        return cmd_check(run)
    if pid_info(run):
        sys.exit('It is running already.')
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, lambda *_: setattr(run, 'stop_flag', 'now'))
    write(run.path('pid.json'), json.dumps({'pid': os.getpid(), 'ticks': start_ticks(os.getpid()), 'started': utc()}))
    return run.go()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
