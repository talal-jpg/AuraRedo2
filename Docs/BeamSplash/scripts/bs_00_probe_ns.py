# bs_00_probe_ns.py - read-only probe of NS_BeamSplashArc (the copy of NS_ElectricBeam) through the Niagara toolset:
# user variables, per emitter local space / sim target / renderers, Emitter State and System State loop settings.
# Writes Saved/BeamSplash/ns_probe.json and logs a short summary. Saves nothing. Headless:
#   UnrealEditor-Cmd <clone>/Aura.uproject -run=pythonscript -script=<this file> -unattended -nosplash -nullrhi
import json, os
import unreal

S = '/Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/NS_BeamSplashArc.NS_BeamSplashArc'
TS = 'NiagaraToolsets.NiagaraToolset_System'
OUT = os.path.join(os.path.abspath(unreal.Paths.project_saved_dir()), 'BeamSplash', 'ns_probe.json')


def nt(tool, **args):
    res = unreal.ToolsetRegistry.execute_tool(TS, tool, json.dumps(args))
    err = str(res.get_editor_property('error') or '')
    if err:
        raise RuntimeError('%s -> %s' % (tool, err))
    raw = str(res.get_editor_property('value') or '')
    d = json.loads(raw) if raw else None
    return d.get('returnValue', d) if isinstance(d, dict) else d


def ref(emitter='None', script='None'):
    return {'system': {'refPath': S}, 'emitterName': emitter, 'scriptName': script, 'moduleName': 'None',
            'rendererIndex': -1, 'inputNameStack': []}


def log(m):
    unreal.log('[BS00] ' + m)


KEYS = ('Loop Behavior', 'Loop Duration', 'Loop Duration Mode', 'Loop Delay', 'Loop Count', 'Life Cycle Mode',
        'Inactive Response', 'Spawn Count', 'Spawn Rate', 'Lifetime', 'Lifetime Min', 'Lifetime Max', 'Beam Start',
        'Beam End', 'Start', 'End')
probe = {}
summ = nt('GetSystemSummary', system={'refPath': S})
probe['summary'] = summ
uv = nt('GetUserVariables', system={'refPath': S})
probe['user'] = uv
log('user variables: %s' % [(u.get('name'), (u.get('defaultValue') or {}).get('value')) for u in (uv or {}).get('userVariables', [])])
try:
    sysvals = nt('GetScriptStackInputValues', scriptRef=ref(script='SystemUpdateScript'))
    probe['system_update'] = sysvals
    for m in sysvals or []:
        vals = {i.get('inputName') or i.get('name'): i.get('value') for i in (m.get('inputs') or m.get('inputValues') or [])}
        log('system %s: %s' % (m.get('moduleName'), {k: v for k, v in vals.items() if any(x in str(k) for x in KEYS)}))
except Exception as e:
    log('system update values failed: %r' % e)
probe['emitters'] = {}
for e in (summ or {}).get('emitters', []):
    name = e.get('emitterName')
    d = {'summary': e}
    try:
        data = nt('GetEmitterData', emitterRef=ref(name))
        pv = data.get('propertyValues') if isinstance(data, dict) else None
        blob = json.loads(pv) if isinstance(pv, str) else pv
        d['data'] = blob
        loc = None
        if isinstance(blob, dict):
            loc = blob.get('bLocalSpace', blob.get('LocalSpace'))
        d['local_space'] = loc
    except Exception as ex:
        d['data_error'] = repr(ex)
    try:
        vals = nt('GetEmitterInputValues', emitterRef=ref(name))
        d['inputs'] = vals
        brief = {}
        for m in vals or []:
            mi = m.get('inputs') or m.get('inputValues') or []
            for i in mi:
                k = i.get('inputName') or i.get('name')
                if any(x == str(k).split('.')[-1] for x in KEYS):
                    brief['%s.%s' % (m.get('moduleName'), k)] = i.get('value')
        d['brief'] = brief
    except Exception as ex:
        d['inputs_error'] = repr(ex)
    probe['emitters'][name] = d
    log('emitter %s: enabled %s, sim %s, local space %s, renderers %s, %s' % (name, e.get('bEnabled', e.get('enabled')), e.get('simTarget'),
        d.get('local_space'), e.get('rendererClasses'), d.get('brief', d.get('inputs_error'))))
with open(OUT, 'w') as f:
    json.dump(probe, f, indent=1, default=str)
log('wrote ' + OUT)
